# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2437: the commit_queue observer reads a repo's live commit queue, or says it cannot."""

import pytest

from nemik import witnesses
from nemik.witnesses import commit_queue_fact

GATING = "1764400000000000000"
QUEUED = "1764400001000000000"
# the committer's own shape and state names (mtools commit_counts.live_text, read at 4048d08f)
PLANTED = (
    f'[{{"key": "{GATING}", "state": "inflight", "waypoints": ["W7", "W9"], '
    f'"began_ns": 1764400000500000000}}, '
    f'{{"key": "{QUEUED}", "state": "queued", "waypoints": ["W7"], "began_ns": null}}]'
)
NOT_READ = [
    (1, "[]"),
    (124, ""),
    (0, ""),
    (0, "not json"),
    (0, '{"key": "1"}'),
    (0, '["W7"]'),
    (0, '[{"key": 1, "state": "queued", "waypoints": []}]'),
    (0, '[{"key": "1", "state": "queued"}]'),
    (0, '[{"key": "1", "state": "queued", "waypoints": [7]}]'),
]
NO_SUCH_REPO = "no-such-repo-w2437"


def test_a_planted_entry_is_read_with_its_state_and_waypoints() -> None:
    """Two entries: both listed in the committer's order, the symbols named once and sorted."""
    assert commit_queue_fact(0, PLANTED) == {
        "entries": [
            {"key": GATING, "state": "inflight", "waypoints": ["W7", "W9"]},
            {"key": QUEUED, "state": "queued", "waypoints": ["W7"]},
        ],
        "empty": False,
        "waypoints": ["W7", "W9"],
    }


def test_an_empty_queue_is_a_fact_and_not_unknown() -> None:
    """The committer answering with no entry is observed: empty is true."""
    assert commit_queue_fact(0, "[]") == {"entries": [], "empty": True, "waypoints": []}


@pytest.mark.parametrize(("code", "out"), NOT_READ)
def test_an_answer_that_cannot_be_read_is_unknown_never_empty(
    code: int, out: str
) -> None:
    """A failed run, a non-list, or one entry of another shape gives no fact at all."""
    assert commit_queue_fact(code, out) is None


@pytest.mark.parametrize("key", [NO_SUCH_REPO, "..", "a/b", "-x y", ""])
def test_a_key_that_names_no_clone_is_unknown(key: str) -> None:
    """A repo that is not a clone under the root, or a key that is no repo name, is not observed."""
    assert witnesses.OBSERVERS["commit_queue"](key) is None


def test_a_witness_over_an_unreadable_repo_is_undefined() -> None:
    """The reference is reported missing, so the witness is undefined and never done."""
    query = f'input.commit_queue["{NO_SUCH_REPO}"].empty'
    doc, missing = witnesses.facts(query)
    assert missing == [f'commit_queue["{NO_SUCH_REPO}"]']
    assert "commit_queue" not in doc
