# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Tests for waitemit.emit_logs: the shell that posts waitlog's requests (nemik:W2567)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mikemol.otlp.sender import Post, SendError

from nemik.waitemit import emit_logs
from nemik.waitlog import ENDPOINT, Oldest

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_700_000_000_000_000_000
OK = 200
REFUSED = 400
OLDEST: list[Oldest] = [
    ("beta", "alpha", 7, "beta:W5", "alpha:W1"),
    ("gamma", "alpha", 2, "gamma:W9", "alpha:W3"),
]
LOGS_URL = "http://host:9428/insert/opentelemetry/v1/logs"


def _endpoints(tmp_path: Path, url: str) -> dict[str, str]:
    path = tmp_path / "endpoints.json"
    path.write_text(f'{{"{ENDPOINT}": "{url}"}}', encoding="utf-8")
    return {"MIKEMOL_ENDPOINTS": str(path)}


def _answer(status: int) -> Post:
    def poster(url: str, body: bytes) -> int:
        del url, body
        return status

    return poster


def test_nothing_waiting_sends_nothing() -> None:
    """No pair means no request and no endpoint lookup."""
    assert emit_logs([], NOW, {}, _answer(OK)) == 0


def test_one_request_per_record_to_the_logs_path(tmp_path: Path) -> None:
    """Each record goes to luthen's logs path and the cites are in the payload."""
    seen: list[tuple[str, bytes]] = []

    def poster(url: str, body: bytes) -> int:
        seen.append((url, body))
        return OK

    environ = _endpoints(tmp_path, "http://host:9428/")
    assert emit_logs(OLDEST, NOW, environ, poster) == len(OLDEST)
    assert [url for url, _ in seen] == [LOGS_URL, LOGS_URL]
    assert b"beta:W5" in seen[0][1]
    assert b"gamma:W9" in seen[1][1]


def test_unnamed_endpoint_and_refused_send_are_failures(tmp_path: Path) -> None:
    """No guessed address, and a 400 is reported."""
    missing = {"MIKEMOL_ENDPOINTS": str(tmp_path / "missing.json")}
    assert emit_logs(OLDEST, NOW, missing, _answer(OK)) == -1
    named = _endpoints(tmp_path, "http://host:9428")
    assert emit_logs(OLDEST, NOW, named, _answer(REFUSED)) == -1


def test_an_unreachable_store_is_a_failure(tmp_path: Path) -> None:
    """A send error is reported, not raised."""

    def poster(url: str, body: bytes) -> int:
        del body
        raise SendError(url)

    named = _endpoints(tmp_path, "http://host:9428")
    assert emit_logs(OLDEST, NOW, named, poster) == -1
