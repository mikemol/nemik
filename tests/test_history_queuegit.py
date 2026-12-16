# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: history reads a queue committed to git and its options without typing.cast."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from mikemol.procrun.proc import capture

from nemik import history

if TYPE_CHECKING:
    from pathlib import Path

EXIT_USAGE = 2  # nemik-history's exit status for an input it cannot read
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


def _fleet(tmp_path: Path, newest: object) -> Path:
    """Make a root holding repo `r`: a good queue committed, then `newest` on top.

    Returns:
        The root to hand to --root.

    """
    repo = tmp_path / "root" / "r"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    card = {**CARD, "issued_at": "2026-11-01T00:00:00Z"}
    _commit(repo, {"waypoints": [card], "residue": []}, "2026-11-01T12:00:00Z")
    _commit(repo, newest, "2026-12-01T12:00:00Z")
    return tmp_path / "root"


MODES = {
    "sweep": ["--baseline=-30d", "--sweep", "5"],
    "replay": ["--baseline=-30d", "--replay", "2026-12-10T00:00:00+00:00"],
    "by-cause": ["--baseline=-30d", "--by-cause"],
    "compact": ["--baseline=-30d", "--compact"],
}


@pytest.mark.parametrize("mode", list(MODES.values()), ids=list(MODES))
def test_a_wrong_shape_committed_queue_is_exit_2_with_a_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: list[str],
) -> None:
    """The baseline modes answer a wrong-shape committed queue with exit 2 and its reason."""
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    root = _fleet(tmp_path, {"waypoints": 5, "residue": []})
    code = history.main(["r", "--root", str(root), *mode])
    assert code == EXIT_USAGE
    assert "queue key waypoints is a int, not a list" in capsys.readouterr().err


@pytest.mark.parametrize("mode", [["--weekly"], ["--events"]])
def test_a_series_mode_reads_its_option_by_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: list[str],
) -> None:
    """The series dispatch finds the set option through _asked and runs that mode."""
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    second = {"symbol": "W2", "status": "ready"}
    root = _fleet(tmp_path, {"waypoints": [CARD, second], "residue": []})
    assert history.main(["r", "--root", str(root), *mode]) == 0
    assert capsys.readouterr().out.strip()
