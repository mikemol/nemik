# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1222: orphans() parses each queue once, however many letters an inbox holds."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nemik.letters import orphans
from nemik.tracker import parse_tree

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from nemik.tracker import Tree

LETTERS_IN_ONE_INBOX = 6
PARSES_FOR_ONE_QUEUE = 2  # once in the fleet text, once for the owner


def test_each_queue_is_parsed_once_however_many_letters_the_inbox_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The profile found one parse of the owner's queue per letter, 260 in a tick-open."""
    queue = tmp_path / "nemik" / ".claude" / "paths-forward.json"
    queue.parent.mkdir(parents=True)
    queue.write_text(
        '{"version": 1, "project_root": "/x", "counter": 0,'
        ' "residue": [], "waypoints": []}'
    )
    inbox = tmp_path / "nemik" / "inbox"
    inbox.mkdir()
    for number in range(LETTERS_IN_ONE_INBOX):
        (inbox / f"loose{number}.md").write_text("life -> nemik: cited by nobody\n")
    parses: list[int] = []

    def counting(text: str) -> Tree:
        parses.append(len(text))
        return parse_tree(text)

    monkeypatch.setattr("nemik.letters.parse_tree", counting)
    found = orphans(tmp_path)
    assert len(found) == LETTERS_IN_ONE_INBOX
    assert len(parses) == PARSES_FOR_ONE_QUEUE
