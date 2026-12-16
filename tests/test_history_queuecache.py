# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: history re-reads a cached queue of the wrong shape from git."""

from __future__ import annotations

import json
import zlib
from typing import TYPE_CHECKING

from mikemol.procrun.proc import capture

from nemik import history

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

CARD = {"symbol": "W1", "status": "ready", "weight": 3, "blocked_kind": None}
_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "PATH": "/usr/bin:/bin",
}


def _git(repo: Path, *args: str, when: str = "") -> None:
    env = dict(_ENV)
    if when:
        env["GIT_AUTHOR_DATE"] = when
        env["GIT_COMMITTER_DATE"] = when
    done = capture(["git", "-C", str(repo), *args], env=env)
    assert done.returncode == 0, done.stderr


def _commit(repo: Path, queue: object, when: str) -> None:
    path = repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(queue))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "q", when=when)


def test_a_cached_queue_of_the_wrong_shape_is_a_miss_read_again_from_git(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A slim cache file that parses but is not a queue is read again from git, not raised."""
    cache = tmp_path / "cache"
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(cache))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _commit(repo, {"waypoints": [CARD], "residue": []}, "2026-11-01T12:00:00Z")
    first = history.snapshots(repo)
    assert first
    files = list((cache / "slim2").glob("*.z"))
    assert len(files) == 1
    wrong: dict[str, object] = {"waypoints": 5}
    files[0].write_bytes(zlib.compress(json.dumps(wrong).encode()))
    fresh: dict[str, history.QueueDoc] = {}
    monkeypatch.setattr("nemik.history._SLIM", fresh)
    assert history.snapshots(repo) == first
