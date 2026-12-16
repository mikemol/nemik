# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: history reads a committed queue and its options without typing.cast."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nemik import history

REPO = Path()
CARD = {"symbol": "W1", "status": "ready", "weight": 3, "blocked_kind": None}
BOTH_EMPTY: history.QueueDoc = {"waypoints": [], "residue": []}


def _read(doc: object) -> history.QueueDoc:
    return history.queue_at(REPO, "rev", known=json.dumps(doc))


def test_the_waypoints_and_the_residue_are_kept_as_read() -> None:
    """The two lists the history readers use come back with every card as written."""
    doc = {"waypoints": [CARD], "residue": [{"symbol": "W0"}]}
    assert _read(doc) == doc


def test_every_other_key_is_left_out_whatever_its_shape() -> None:
    """A scalar, an object or a list of strings under another key is ignored, not an error."""
    got = _read(
        {
            "version": 1,
            "lock": {"holder": "claude"},
            "job_ids": ["a", "b"],
            "retros": 5,
            "waypoints": [CARD],
        }
    )
    assert got == {"waypoints": [CARD], "residue": []}


def test_an_empty_list_is_kept() -> None:
    """An empty residue is still a list of objects."""
    assert _read({"residue": []}) == BOTH_EMPTY


def test_a_queue_with_neither_key_is_not_the_empty_dict() -> None:
    """The empty dict means no queue at a revision; a queue with neither key reads as both empty."""
    assert _read({"version": 1}) == BOTH_EMPTY


@pytest.mark.parametrize("doc", [[], "queue", 5, None, True])
def test_a_document_that_is_not_an_object_raises(doc: object) -> None:
    """A committed file that parses to a non-object is a TypeError naming it."""
    with pytest.raises(TypeError, match="not an object"):
        _read(doc)
