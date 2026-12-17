# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2897: orphans() reads no dot-named directory's queue, so worktree copies cost nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nemik.letters import orphans
from nemik.tracker import parse_tree

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from nemik.tracker import Tree

COPIES = 5


def _queue(root: Path, directory: str, evidence: str) -> None:
    queue = root / directory / ".claude" / "paths-forward.json"
    queue.parent.mkdir(parents=True)
    queue.write_text(
        '{"version": 1, "project_root": "/x", "counter": 1, "residue": [],'
        ' "waypoints": [{"symbol": "W1", "title": "t", "status": "ready",'
        f' "evidence": "{evidence}"}}]}}'
    )


def _letters(root: Path) -> None:
    inbox = root / "nemik" / "inbox"
    inbox.mkdir()
    (inbox / "asked.md").write_text("life -> nemik: cited by a real peer\n")
    (inbox / "copied.md").write_text("life -> nemik: cited only in a worktree copy\n")


def test_a_citation_in_a_dot_named_worktree_copy_does_not_own_a_letter(
    tmp_path: Path,
) -> None:
    """A real repo's citation owns the letter; a worktree copy's citation does not."""
    _queue(tmp_path, "nemik", "")
    _queue(tmp_path, "life", "Letter: nemik/inbox/asked.md")
    _queue(tmp_path, ".nemik-w1-wt", "Letter: nemik/inbox/copied.md")
    _letters(tmp_path)
    assert [path.name for _, path, _ in orphans(tmp_path)] == ["copied.md"]


def test_no_dot_named_queue_is_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mutant guard: the parse count is the real repos' alone, however many copies exist."""
    _queue(tmp_path, "nemik", "")
    for number in range(COPIES):
        _queue(tmp_path, f".nemik-w{number}-wt", "")
    _letters(tmp_path)
    seen: list[str] = []

    def counting(path: Path) -> Tree:
        seen.append(path.parents[1].name)
        return parse_tree('{"waypoints": []}')

    monkeypatch.setattr("nemik.letters._load", counting)
    orphans(tmp_path)
    assert seen
    assert not [name for name in seen if name.startswith(".")]
