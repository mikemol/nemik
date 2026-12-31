# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W502: the snapshot file server: types, validators, containment, readiness, no rdflib."""

from __future__ import annotations

import hashlib
import http.client
import json
import sys
import threading
from http import HTTPStatus
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlsplit

import pytest
from mikemol.procrun.proc import capture

from nemik.serve import PageServer
from nemik.staticserve import handler, path_of, resolve, snapshot, unescaped

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

# what a client may send: plain, escaped, escaped twice, not UTF-8, cut short, and whole addresses
PIECES = ["a", "é", "%", "%2", "%zz", "%2F", "%2e", "%252e", "%00", "%5C", "%C3%A9"]
PIECES += ["%E2%82%AC", "%e2%82", "%FF%41", "+", " ", ":", "@", "//", ";p", "\\", ".."]
ENDS = ["", "?q=/x", "#f/x", "?a#b", "#a?b"]


def test_a_target_is_read_as_urllib_reads_it() -> None:
    """nemik:W3385: urllib.parse is left, so its answer is asked for here, on every pair."""
    paths = [f"/{a}{b}{end}" for a in PIECES for b in PIECES for end in ENDS]
    # one that begins with two slashes is read otherwise on purpose: the next test
    paths = [f"/x{path}" for path in paths] + [p for p in paths if p[:2] != "//"]
    hosts = ["http://host", "https://host:80", "HTTP://u@host", "a+b-c.d://h"]
    for target in [*paths, *(h + p for h in hosts for p in paths), "", "/", *hosts]:
        want = urlsplit(target).path
        assert path_of(target) == want, target
        assert unescaped(path_of(target)) == unquote(want), target


def test_two_slashes_name_no_host(tmp_path: Path) -> None:
    """A target that begins with a slash is a path (RFC 9112, 3.2.1), where urllib sees a host."""
    base = tmp_path / "pub"
    (base / "a").mkdir(parents=True)
    (base / "a" / "b").write_text("in a", encoding="utf-8")
    (base / "b").write_text("at the top", encoding="utf-8")
    (tmp_path / "etc").write_text("outside", encoding="utf-8")
    assert urlsplit("//a/b").path == "/b"
    assert path_of("//a/b") == "//a/b"
    assert resolve(base, "//a/b") == (base / "a" / "b").resolve()
    for target in ("//../etc", "//%2e%2e/etc", "//a/../../etc"):
        assert resolve(base, target) is None, target


def _publish(root: Path) -> None:
    (root / "graph").mkdir(parents=True)
    (root / "index.html").write_text("<html>view</html>")
    payload2: dict[str, object] = {"nodes": []}
    piece = json.dumps(payload2)
    (root / "graph" / "r.json").write_text(piece)
    (root / "catalog.ttl").write_text("# turtle")
    digest = hashlib.sha256(piece.encode()).hexdigest()
    payload: dict[str, object] = {"graph/r.json": digest}
    (root / "hashes.json").write_text(json.dumps(payload))


@pytest.fixture()
def served(tmp_path: Path) -> Iterator[tuple[Path, int]]:
    """Serve a fresh published directory from a local HTTP server.

    Yields:
        The published directory and the port the server listens on.

    """
    root = tmp_path / "pub"
    root.mkdir()
    server = PageServer(("127.0.0.1", 0), handler(root))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield root, server.server_address[1]
    server.shutdown()


def _get(
    port: int, path: str, headers: dict[str, str] | None = None, method: str = "GET"
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=None)
    conn.request(method, path, headers=headers or {})
    resp = conn.getresponse()
    body = resp.read()
    out = (resp.status, {k.lower(): v for k, v in resp.getheaders()}, body)
    conn.close()
    return out


def test_files_are_served_with_their_types_and_published_validators(
    served: tuple[Path, int],
) -> None:
    """Files are served with their types and published validators."""
    root, port = served
    _publish(root)
    status, head, body = _get(port, "/graph/r.json")
    assert (status, head["content-type"], body) == (
        200,
        "application/json",
        b'{"nodes": []}',
    )
    digest = hashlib.sha256(body).hexdigest()
    assert head["etag"] == f'"{digest}"'
    assert _get(port, "/catalog.ttl")[1]["content-type"] == "text/turtle"
    assert _get(port, "/")[2] == b"<html>view</html>"


def test_a_matching_validator_is_answered_without_a_body(
    served: tuple[Path, int],
) -> None:
    """A matching validator is answered without a body."""
    root, port = served
    _publish(root)
    tag = _get(port, "/graph/r.json")[1]["etag"]
    status, _, body = _get(port, "/graph/r.json", {"If-None-Match": tag})
    assert (status, body) == (304, b"")
    assert _get(port, "/graph/r.json", {"If-None-Match": '"other"'})[0] == HTTPStatus.OK
    assert _get(port, "/graph/r.json", method="HEAD")[2] == b""


def test_a_path_cannot_leave_the_snapshot(served: tuple[Path, int]) -> None:
    """A path cannot leave the snapshot."""
    root, port = served
    _publish(root)
    (root.parent / "secret.txt").write_text("secret")
    (root / "link").symlink_to(root.parent / "secret.txt")
    for path in (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/graph/../../secret.txt",
        "/link",
    ):
        assert _get(port, path)[0] == HTTPStatus.NOT_FOUND, path
    assert resolve(root, "/graph/%00x") is None


def test_readiness_waits_for_a_snapshot_and_liveness_does_not(
    served: tuple[Path, int],
) -> None:
    """Readiness waits for a snapshot and liveness does not."""
    root, port = served
    assert _get(port, "/healthz")[0] == HTTPStatus.OK
    assert _get(port, "/metrics")[0] == HTTPStatus.SERVICE_UNAVAILABLE
    (root / "metrics").write_text("nemik_graph_nodes 3\n")
    status, head, body = _get(port, "/metrics")
    assert (status, body) == (200, b"nemik_graph_nodes 3\n")
    assert head["content-type"] == "text/plain; version=0.0.4"


def test_a_published_current_link_is_what_is_served(served: tuple[Path, int]) -> None:
    """A published current link is what is served."""
    root, port = served
    for name in ("snap-1", "snap-2"):
        (root / name).mkdir()
        (root / name / "index.html").write_text(name)
    (root / "current").symlink_to("snap-1")
    assert _get(port, "/")[2] == b"snap-1"
    (root / "next").symlink_to("snap-2")
    (root / "next").replace(root / "current")  # the atomic flip a publisher does
    assert _get(port, "/")[2] == b"snap-2"
    assert snapshot(root) == root / "current"


def test_the_live_servers_extensionless_paths_still_answer(
    served: tuple[Path, int],
) -> None:
    # W503: /wake, /operator, /inbound, /inbound/<repo> and /goals/<repo> were routes of the dynamic
    # server; the snapshot holds them as .json files and the file server maps the old spelling on.
    """The live servers extensionless paths still answer."""
    root, port = served
    (root / "inbound").mkdir()
    (root / "goals").mkdir()
    (root / "wake.json").write_text('{"roster": []}')
    (root / "inbound.json").write_text("[1]")
    (root / "inbound" / "r.json").write_text("[2]")
    (root / "goals" / "r.json").write_text("[3]")
    assert _get(port, "/wake")[2] == b'{"roster": []}'
    assert _get(port, "/inbound")[2] == b"[1]"
    assert _get(port, "/inbound/r")[2] == b"[2]"
    assert _get(port, "/goals/r")[2] == b"[3]"
    assert _get(port, "/inbound/none")[0] == HTTPStatus.NOT_FOUND


def test_the_server_never_imports_rdflib() -> None:
    """The server never imports rdflib."""
    probe = "import nemik.staticserve, sys; sys.exit('rdflib' in sys.modules)"
    run = capture([sys.executable, "-I", "-c", probe])
    assert run.returncode == 0, "nemik.staticserve pulled in rdflib"
