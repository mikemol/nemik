# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3189, W2988: history keeps the slim queue of each git blob, and reads a bad file again."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from mikemol.procrun.proc import capture

from nemik import history

if TYPE_CHECKING:
    from pathlib import Path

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


def _repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make an empty repo, and a cache directory of its own for the test.

    Returns:
        The repo.

    """
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _new_process(monkeypatch: pytest.MonkeyPatch) -> None:
    """Forget what this process has read, as a process that starts has read nothing."""
    slim: dict[str, history.QueueDoc] = {}
    read: set[str] = set()
    latest: dict[tuple[str, str], history.Waypoint] = {}
    monkeypatch.setattr("nemik.history._SLIM", slim)
    monkeypatch.setattr("nemik.history._SLIM_READ", read)
    monkeypatch.setattr("nemik.history._LATEST", latest)


def _refuse(_repo: Path, oids: list[str]) -> list[str]:
    """Stand in for the read of blobs from git, where none may be read.

    Returns:
        Nothing, for no blob.

    Raises:
        AssertionError: a blob was asked for.

    """
    if oids:
        msg = f"read from git, not from the cache: {oids}"
        raise AssertionError(msg)
    return []


STATUSES = ("ready", "working", "blocked", "working", "done")


def test_the_versions_share_the_cards_that_did_not_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """nemik:W3141: a copy of every card in every version held 4.8 GiB for the fleet.

    W2 changes in each of five commits and W1 in none. It is read from git, two blobs at a time,
    and again from the file kept under the cache directory. W1 is one object in all five versions,
    and W2 has in each the status it was committed with, one it had before included.
    """
    repo = _repo(tmp_path, monkeypatch)
    monkeypatch.setattr("nemik.history.BLOB_BATCH", 2)
    for day, status in enumerate(STATUSES, start=1):
        cards = [CARD, {"symbol": "W2", "status": status}]
        queue = {"waypoints": cards, "residue": [{"symbol": "W3"}]}
        _commit(repo, queue, f"2026-11-0{day}T12:00:00Z")
    for source in ("git", "the cache"):
        _new_process(monkeypatch)
        queues = [queue for _, queue in history.snapshots(repo)]
        assert [q["waypoints"][1]["status"] for q in queues] == list(STATUSES), source
        assert len({id(q["waypoints"][0]) for q in queues}) == 1, source
        assert len({id(q["residue"][0]) for q in queues}) == 1, source
        # the second and the fourth commit hold the same queue, so they are one blob
        changed = {id(q["waypoints"][1]) for q in queues}
        assert len(changed) == len(set(STATUSES)), source
        monkeypatch.setattr("nemik.history._read_blobs", _refuse)
    [kept] = (tmp_path / "cache" / "slim3").iterdir()
    # W1 and W3 once, and W2 once for each status it had
    assert kept.read_text(encoding="utf-8").count('"symbol"') == len(set(STATUSES)) + 2


def test_each_run_adds_a_file_and_many_files_become_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """nemik:W3189: at SLIM_FILES files a run writes all that it knows as one.

    After each run a new process has every version so far with nothing read from git.
    """
    repo = _repo(tmp_path, monkeypatch)
    monkeypatch.setattr("nemik.history.SLIM_FILES", 3)
    files: list[int] = []
    for day in range(1, 6):
        card = {"symbol": "W2", "status": "blocked", "blocked_on": [f"W{day}"]}
        _commit(repo, {"waypoints": [CARD, card]}, f"2026-11-0{day}T12:00:00Z")
        _new_process(monkeypatch)
        read = history.snapshots(repo)
        files.append(len(list((tmp_path / "cache" / "slim3").iterdir())))
        with monkeypatch.context() as patch:
            _new_process(patch)
            patch.setattr("nemik.history._read_blobs", _refuse)
            assert history.snapshots(repo) == read
        waits = [queue["waypoints"][1]["blocked_on"] for _, queue in read]
        assert waits == [[f"W{n}"] for n in range(1, day + 1)]
    assert files == [1, 2, 3, 1, 2]


@pytest.mark.parametrize(
    "wrong",
    [
        "{",
        "[]",
        '{"waypoints": 5}',
        '{"entries": [5], "queues": {}}',
        '{"entries": [{}], "queues": {"OID": {"waypoints": [1]}}}',
        '{"entries": [{}], "queues": {"OID": {"waypoints": [-1]}}}',
        '{"entries": [{}], "queues": {"OID": {"waypoints": 5}}}',
        '{"entries": [{}], "queues": {"OID": 5}}',
    ],
)
def test_a_cache_file_of_the_wrong_shape_is_a_miss_read_again_from_git(
    wrong: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file that does not parse, or parses and is not the cache's, is read again, not raised."""
    repo = _repo(tmp_path, monkeypatch)
    _commit(repo, {"waypoints": [CARD], "residue": []}, "2026-11-01T12:00:00Z")
    _new_process(monkeypatch)
    first = history.snapshots(repo)
    assert [queue["waypoints"][0]["symbol"] for _, queue in first] == ["W1"]
    [kept] = (tmp_path / "cache" / "slim3").iterdir()
    kept.write_text(wrong.replace("OID", kept.stem), encoding="utf-8")
    _new_process(monkeypatch)
    assert history.snapshots(repo) == first
