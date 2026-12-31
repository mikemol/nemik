# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""witnesses.witness: Rego witnesses over the file, git_ref, alert and promql observers."""

from __future__ import annotations

import json
import os
import re
import shutil
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

import installed
import pytest
from mikemol.procrun.proc import capture

from nemik.clock import epoch_seconds
from nemik.serve import PageServer
from nemik.witnesses import UNKNOWN, poller, witness

if TYPE_CHECKING:
    from collections.abc import Callable

# nemik:W98: Bazel hands the test a pinned opa as $NEMIK_OPA; the host falls back to PATH.
# nemik:W603: a skip is not a gate. When NEMIK_OPA is NAMED (Bazel and the image stage always name
# it) the opa must exist, so its absence fails below instead of skipping; only a bare host run with
# no NEMIK_OPA and no opa on PATH skips.
NAMED = os.environ.get("NEMIK_OPA")
pytestmark = pytest.mark.skipif(
    NAMED is None and shutil.which("opa") is None, reason="opa not installed"
)


def test_a_named_opa_exists() -> None:
    """When the environment names the pinned opa, it must be there: no silent skip."""
    if NAMED is not None:
        assert shutil.which(NAMED) is not None, (
            f"NEMIK_OPA={NAMED} is not an executable"
        )


def test_file_witness_true_false(tmp_path: Path) -> None:
    """File witness true false."""
    p = tmp_path / "flag"
    q = f'input.file["{p}"].exists'
    assert witness(q)[0] == "false"
    p.write_text("")
    verdict, doc, _ = witness(q)
    assert verdict == "true"
    assert doc["file"] == {str(p): {"exists": True}}


def test_pid_witness_sees_live_and_gone() -> None:
    """Pid witness sees live and gone."""
    live = f'not input.pid["localhost/{os.getpid()}"].alive'
    assert witness(live)[0] == "false"
    assert witness('not input.pid["localhost/999999999"].alive')[0] == "true"


def test_pid_reuse_guard_treats_other_starttime_as_gone() -> None:
    """Pid reuse guard treats other starttime as gone."""
    assert witness(f'not input.pid["localhost/{os.getpid()}@1"].alive')[0] == "true"


def test_unobservable_fact_is_undefined_not_false() -> None:
    """Unobservable fact is undefined not false."""
    verdict, _, missing = witness('not input.pid["otherhost/1"].alive')
    assert verdict == "undefined"
    assert missing == ['pid["otherhost/1"]']
    assert witness('input.nosuch["x"].ok')[0] == "undefined"


@pytest.mark.parametrize(
    "query",
    [
        'time.parse_rfc3339_ns(input.now) >= time.parse_rfc3339_ns("2026-10-01T00:00:00Z")',
        'input.now >= "2026-10-01T00:00:00Z"',
        'input.now >= "2026-10-01T00:00:00"',
    ],
)
def test_time_witness_holds_from_its_own_second_on(query: str) -> None:
    """The three forms cards use: a fraction in the text read as before the Z of its second."""
    assert witness(query, clock=lambda: "2026-09-30T23:59:59Z")[0] == "false"
    assert witness(query, clock=lambda: "2026-10-01T00:00:00Z")[0] == "true"


def test_the_real_now_is_a_stamp_that_nemik_reads() -> None:
    """With no clock given, a witness says when it was judged, as nemik.clock writes it."""
    verdict, doc, _ = witness('input.now >= "2026"')
    assert verdict == "true"
    assert epoch_seconds(str(doc["now"])) > 0


def _git(*args: str) -> None:
    """Run git with the given arguments and fail the test on a nonzero exit."""
    ran = capture(["git", *args])
    assert ran.returncode == 0, ran.stderr


def test_git_ref_witness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Git ref witness."""
    repo = tmp_path / "r"
    _git("init", "-q", "-b", "main", str(repo))
    _git(
        "-C",
        str(repo),
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    monkeypatch.setenv("NEMIK_ROOT", str(tmp_path))
    assert witness('input.git_ref["r@main"].exists')[0] == "true"
    assert witness('input.git_ref["r@nope"].exists')[0] == "false"
    assert witness('input.git_ref["absent@main"].exists')[0] == "undefined"
    assert witness('input.git_ref["r@--output=x"].exists')[0] == "undefined"
    assert witness('input.git_ref["../r@main"].exists')[0] == "undefined"


def test_runner_applies_only_holding_witnesses(tmp_path: Path) -> None:
    """Runner applies only holding witnesses."""
    flag = tmp_path / "flag"
    flag.write_text("")
    q = tmp_path / "r" / ".claude"
    q.mkdir(parents=True)
    state = q / "paths-forward.json"
    wps = [
        {
            "symbol": "W1",
            "title": "flag exists",
            "status": "blocked",
            "blocked_on": ["nemik-witnesses"],
            "blocked_kind": "agent",
            "witness": f'input.file["{flag}"].exists',
        },
        {
            "symbol": "W2",
            "title": "never",
            "status": "blocked",
            "blocked_on": ["nemik-witnesses"],
            "blocked_kind": "agent",
            "witness": f'input.file["{tmp_path}/nope"].exists',
        },
    ]
    payload2: dict[str, object] = {
        "version": 1,
        "project_root": str(tmp_path / "r"),
        "counter": 2,
        "waypoints": wps,
        "residue": [],
    }
    state.write_text(json.dumps(payload2))

    r = installed.run("nemik-witnesses", "--root", str(tmp_path), "--apply")
    assert r.returncode == 0, r.stderr
    assert "APPLY FAILED" not in r.stderr, r.stderr
    out = r.stdout
    assert "WITNESS r:W1 true" in out
    assert "WITNESS r:W2 false" in out
    doc: dict[str, list[dict[str, str]]] = json.loads(state.read_text())
    after = {w["symbol"]: w for w in doc["waypoints"]}
    assert after["W1"]["status"] == "done"
    assert "witness held" in after["W1"]["evidence"]
    assert after["W2"]["status"] == "blocked"


def _serve(
    monkeypatch: pytest.MonkeyPatch,
    routes: dict[str, Callable[[dict[str, list[str]]], object]],
) -> None:

    class H(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            u = urlparse(self.path)
            body = routes[u.path](parse_qs(u.query))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def log_message(self, *a: object) -> None:
            pass

    srv = PageServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    monkeypatch.setenv("NEMIK_VMALERT_URL", base)
    monkeypatch.setenv("NEMIK_VM_URL", base)


def test_alert_and_promql_witnesses(monkeypatch: pytest.MonkeyPatch) -> None:
    """Alert and promql witnesses."""
    alerts = [
        {"name": "Trace", "state": "firing", "labels": {"repo": "a"}},
        {"name": "Trace", "state": "pending", "labels": {"repo": "b"}},
    ]
    _serve(
        monkeypatch,
        {
            "/api/v1/alerts": lambda _q: {
                "status": "success",
                "data": {"alerts": alerts},
            },
            "/api/v1/query": lambda q: {
                "status": "success",
                "data": {
                    "result": (
                        [{"value": [0, "3"]}]
                        if q["query"] == ['kube_job_status_succeeded{job_name="t"}']
                        else []
                    )
                },
            },
        },
    )
    assert witness('input.alert["Trace{repo=\\"a\\"}"].state == "firing"')[0] == "true"
    assert witness('input.alert["Trace{repo=\\"b\\"}"].state == "firing"')[0] == "false"
    assert witness('input.alert["Other"].state == "inactive"')[0] == "true"
    assert (
        witness(
            'input.promql["kube_job_status_succeeded{job_name=\\"t\\"}"].values[0] > 0'
        )[0]
        == "true"
    )
    assert witness('input.promql["absent_metric"].empty')[0] == "true"


@pytest.mark.parametrize(
    "answer",
    [
        ["success"],
        {"status": "success"},
        {"status": "success", "data": []},
        {"status": "success", "data": {}},
        {"status": "success", "data": {"alerts": {}, "result": {}}},
        {"status": "success", "data": {"alerts": ["Trace"], "result": ["3"]}},
        {
            "status": "success",
            "data": {
                "alerts": [{"name": "Trace", "labels": {}}],
                "result": [{"metric": {}}],
            },
        },
    ],
)
def test_an_answer_of_another_shape_is_undefined(
    monkeypatch: pytest.MonkeyPatch, answer: object
) -> None:
    """nemik:W3368: it is never read as no alert, or as an empty result."""
    _serve(
        monkeypatch,
        {"/api/v1/alerts": lambda _q: answer, "/api/v1/query": lambda _q: answer},
    )
    assert witness('input.alert["Trace"].state == "inactive"')[0] == "undefined"
    assert witness('input.promql["up"].empty')[0] == "undefined"
    assert witness("up == 0")[0] == "undefined"
    assert poller("up == 0")()[0] == UNKNOWN


@pytest.mark.parametrize("pair", ["3", [0], [0, "3", "4"], [0, "three"], [0, None]])
def test_a_series_whose_value_is_no_number_is_undefined(
    monkeypatch: pytest.MonkeyPatch, pair: object
) -> None:
    """nemik:W3368: a series is there, so the condition is neither met nor unmet."""
    answer = {"status": "success", "data": {"result": [{"value": pair}]}}
    _serve(monkeypatch, {"/api/v1/query": lambda _q: answer})
    assert witness("up")[0] == "undefined"
    assert poller("up")()[0] == UNKNOWN


def test_unset_endpoint_is_undefined(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unset endpoint is undefined."""
    monkeypatch.delenv("NEMIK_VM_URL", raising=False)
    assert witness('input.promql["up"].empty')[0] == "undefined"


def test_apply_writes_letters_to_waiting_repos(tmp_path: Path) -> None:
    """Apply writes letters to waiting repos."""
    flag = tmp_path / "flag"
    flag.write_text("")

    def queue(repo: str, wps: list[dict[str, object]]) -> None:
        d = tmp_path / repo / ".claude"
        d.mkdir(parents=True)
        (tmp_path / repo / "inbox").mkdir()
        payload: dict[str, object] = {
            "version": 1,
            "project_root": str(tmp_path / repo),
            "counter": 9,
            "waypoints": wps,
            "residue": [],
        }
        (d / "paths-forward.json").write_text(json.dumps(payload))

    queue(
        "a",
        [
            {
                "symbol": "W1",
                "title": "flag",
                "status": "blocked",
                "blocked_on": ["nemik-witnesses"],
                "blocked_kind": "agent",
                "witness": f'input.file["{flag}"].exists',
            },
            {
                "symbol": "W2",
                "title": "local waiter",
                "status": "blocked",
                "blocked_on": ["W1"],
                "blocked_kind": "agent",
            },
        ],
    )
    queue(
        "b",
        [
            {
                "symbol": "W5",
                "title": "foreign waiter",
                "status": "blocked",
                "blocked_on": ["a:W1"],
                "blocked_kind": "agent",
            }
        ],
    )
    queue("c", [{"symbol": "W7", "title": "unrelated", "status": "ready"}])

    r = installed.run("nemik-witnesses", "--root", str(tmp_path), "--apply")
    assert r.returncode == 0, r.stderr
    assert "APPLY FAILED" not in r.stderr, r.stderr
    out = r.stdout
    # mtools:W1215: the writer prunes a done card from its local dependents at once, so W2 is
    # already free and only the foreign waiter needs a letter.
    assert out.count("WOKE ") == 1
    (lb,) = list((tmp_path / "b" / "inbox").iterdir())
    assert "a:W1" in lb.read_text()
    assert "W5" in lb.read_text()
    assert not list((tmp_path / "a" / "inbox").iterdir())
    assert not list((tmp_path / "c" / "inbox").iterdir())
    freed: dict[str, list[dict[str, str]]] = json.loads(
        (tmp_path / "a" / ".claude" / "paths-forward.json").read_text()
    )
    states = {w["symbol"]: w["status"] for w in freed["waypoints"]}
    assert states["W2"] == "ready"


def test_the_skills_weather_examples_are_valid_witnesses() -> None:
    """nemik:W173: the witness examples SKILL.md teaches evaluate against the observers' shapes.

    A first draft compared input.alert[...] to a string, missing `.state`.
    """
    text = (Path(__file__).parents[1] / "skills" / "nemik" / "SKILL.md").read_text()
    section = text.split("## Waiting on an outage (weather)")[1].split("\n## ")[0]
    found: list[str] = re.findall(r"`(input\.[^`]+)`", section)
    examples = [q.replace('\\\\"', '\\"') for q in found if "==" in q]
    assert examples
    for q in examples:
        assert ".state" in q or ".values" in q, q
