# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2636: nemik-check warns a repo whose working cards fill its round."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from nemik.check import survey, survey_inputs
from nemik.roundfile import round_text

STAMP = "2026-12-17T00:00:00Z"


def _root(tmp_path: Path, working: int) -> Path:
    queue = tmp_path / "a" / ".claude" / "paths-forward.json"
    queue.parent.mkdir(parents=True)
    waypoints: list[dict[str, object]] = [
        {
            "symbol": f"W{number}",
            "title": f"card {number}",
            "status": "working" if number <= working else "ready",
            "next_bounded_step": "x",
        }
        for number in (1, 2, 3)
    ]
    body: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 3,
        "residue": [],
        "waypoints": waypoints,
    }
    queue.write_text(json.dumps(body))
    return tmp_path


def _drawn(width: int) -> str:
    cards = [(f"W{number}", number, "1") for number in range(1, width + 1)]
    return round_text(STAMP, [("a", cards)])


def _fill_warnings(root: Path, drawn: str) -> list[str]:
    return [
        msg
        for _, _, findings in survey(root, gate="", round_text=drawn)
        for sev, _, msg in findings
        if sev == "Warning" and "ready fill" in msg
    ]


def test_a_round_that_is_all_working_cards_is_warned() -> None:
    """Three working cards at width three leave no ready fill."""
    with tempfile.TemporaryDirectory() as tmp:
        found = _fill_warnings(_root(Path(tmp), 3), _drawn(3))
    assert len(found) == 1
    assert "3 working card(s) against a round width 3" in found[0]


def test_a_round_with_a_ready_card_is_quiet() -> None:
    """Two working cards at width three leave one slot to fill."""
    with tempfile.TemporaryDirectory() as tmp:
        assert _fill_warnings(_root(Path(tmp), 2), _drawn(3)) == []


def test_no_round_file_warns_nobody() -> None:
    """Without a round the width is unknown, so nothing is claimed."""
    with tempfile.TemporaryDirectory() as tmp:
        assert _fill_warnings(_root(Path(tmp), 3), "") == []


def test_a_redrawn_round_changes_the_survey_key() -> None:
    """MUTANT: a key without the round text would answer a new round from the old cache."""
    with tempfile.TemporaryDirectory() as tmp:
        root = _root(Path(tmp), 3)
        narrow = survey_inputs(root, digest=True, round_text=_drawn(2))
        wide = survey_inputs(root, digest=True, round_text=_drawn(3))
    assert narrow[1] != wide[1]
