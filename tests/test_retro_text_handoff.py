# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3236: a retro's handoff written as a text is refused, and one that is not there is not.

The queue's reader took a handoff only from a block, so a text was read as none and no shape saw
it: 10 of github's retros, the newest of them among those, on 2026-12-27.
"""

import json
from typing import TYPE_CHECKING

import pytest

from nemik.adapter import queue_graph
from nemik.check import shapes
from nemik.shaclinc import findings

if TYPE_CHECKING:
    from pathlib import Path

SLOTS = "a retro handoff must name its instrument, its channel and its operator"


def _refusals(tmp: Path, handoff: object) -> list[str]:
    """Judge a retro that is complete but for its handoff, read from a queue file.

    Returns:
        What the shapes refuse about it.

    """
    retro: dict[str, object] = {
        "id": "a:R1",
        "card": "W1",
        "trigger": "the gate refused a stack",
        "root": "nothing ran the registry targets with the stack's own",
        "precommit": "run them together",
        "frozen_timeline": "sha256:abc",
        "delta": "two of them failed",
        "sustain": ["the event-ordered wait"],
        "enforcement_layer": "gate",
        "handoff": handoff,
    }
    card = {"symbol": "W1", "title": "t", "status": "ready", "evidence": ""}
    state: dict[str, object] = {"version": 1, "counter": 1, "project_root": str(tmp)}
    state.update({"residue": [], "waypoints": [card], "retros": [retro]})
    path = tmp / "paths-forward.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    # A key of its own for each case, so that each is judged whole
    judged = findings(f"{tmp} {handoff}", queue_graph("a", path), shapes())
    return [text for _, severity, text in judged if str(severity).endswith("Violation")]


@pytest.mark.parametrize("prose", ["a letter to mtools", ["a letter", "mtools"]])
def test_a_handoff_written_as_a_text_is_refused(tmp_path: Path, prose: object) -> None:
    """It names no slot, however much it says."""
    assert [SLOTS in said for said in _refusals(tmp_path, prose)] == [True]


@pytest.mark.parametrize("nothing", [None, "", "  ", {}, []])
def test_a_retro_that_hands_nothing_over_is_not(
    tmp_path: Path, nothing: object
) -> None:
    """The field is not required, and an empty one is how a writer leaves it out."""
    assert _refusals(tmp_path, nothing) == []


def test_a_block_is_judged_as_before(tmp_path: Path) -> None:
    """All three slots pass, and a missing one is refused."""
    whole = {"instrument": "a letter", "channel": "its inbox", "operator": "self"}
    assert _refusals(tmp_path, whole) == []
    del whole["channel"]
    assert [SLOTS in said for said in _refusals(tmp_path, whole)] == [True]
