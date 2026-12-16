# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: history refuses a committed queue of the wrong shape without typing.cast."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from nemik import history

REPO = Path()
CARD = {"symbol": "W1", "status": "ready", "weight": 3, "blocked_kind": None}


def _read(doc: object) -> history.QueueDoc:
    return history.queue_at(REPO, "rev", known=json.dumps(doc))


BAD: dict[str, dict[str, object]] = {
    "waypoints is a number": {"waypoints": 5},
    "waypoints is an object": {"waypoints": {"W1": CARD}},
    "waypoints is an empty object": {"waypoints": {}},
    "waypoints is null": {"waypoints": None},
    "residue is a string": {"waypoints": [CARD], "residue": "none"},
    "residue is an empty string": {"residue": ""},
    "residue is true": {"residue": True},
    "a waypoint is a string": {"waypoints": ["W1"]},
    "the first item is a card and the second is not": {"waypoints": [CARD, 5]},
    "the first item is not a card and the second is": {"residue": [5, CARD]},
    "a card among strings is the one the key keeps": {"waypoints": ["a", CARD, "b"]},
}


@pytest.mark.parametrize("doc", list(BAD.values()), ids=list(BAD))
def test_a_waypoints_or_residue_that_is_not_a_list_of_objects_raises(
    doc: dict[str, object],
) -> None:
    """A malformed waypoints or residue is not dropped: it raises, as main did not hide it."""
    with pytest.raises(TypeError, match="queue key"):
        _read(doc)


def test_no_revision_is_an_empty_queue() -> None:
    """No revision stays the empty queue it was."""
    assert history.queue_at(REPO, None) == {}


def test_a_live_queue_of_the_wrong_shape_reads_as_the_committed_one(
    tmp_path: Path,
) -> None:
    """live_queue falls back to the committed queue when the file on disk is malformed."""
    path = tmp_path / ".claude" / "paths-forward.json"
    path.parent.mkdir()
    wrong: dict[str, object] = {"waypoints": 5}
    path.write_text(json.dumps(wrong))
    committed: history.QueueDoc = {"waypoints": [{"symbol": "W9"}]}
    assert history.live_queue(tmp_path, committed) == committed
