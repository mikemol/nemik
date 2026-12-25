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


STATUSES = ("ready", "working", "blocked", "working", "done")


def test_the_versions_share_the_cards_that_did_not_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """nemik:W3141: a copy of every card in every version held 4.8 GiB for the fleet.

    W2 changes in each of five commits and W1 in none. It is read from git, two blobs at a time,
    and again from the files kept under the cache directory. W1 is one object in all five versions,
    and W2 has in each the status it was committed with, one it had before included.
    """
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr("nemik.history.BLOB_BATCH", 2)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for day, status in enumerate(STATUSES, start=1):
        cards = [CARD, {"symbol": "W2", "status": status}]
        queue = {"waypoints": cards, "residue": [{"symbol": "W3"}]}
        _commit(repo, queue, f"2026-11-0{day}T12:00:00Z")
    for source in ("git", "the cache"):
        fresh: dict[str, history.QueueDoc] = {}
        monkeypatch.setattr("nemik.history._SLIM", fresh)
        queues = [queue for _, queue in history.snapshots(repo)]
        assert [q["waypoints"][1]["status"] for q in queues] == list(STATUSES), source
        assert len({id(q["waypoints"][0]) for q in queues}) == 1, source
        assert len({id(q["residue"][0]) for q in queues}) == 1, source
        # the second and the fourth commit hold the same queue, so they are one blob
        changed = {id(q["waypoints"][1]) for q in queues}
        assert len(changed) == len(set(STATUSES)), source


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
