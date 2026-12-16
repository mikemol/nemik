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
    (0, '[{"key": "1", "state": "queued", "waypoints": ["W7", 7]}]'),
    (0, '[{"key": "1", "state": 3, "waypoints": []}]'),
    (0, '[{"key": "1", "state": "queued", "waypoints": "W7"}]'),
    (0, '[{"key": "1", "state": "queued", "waypoints": {"W7": 1}}]'),
    (0, '[{"key": "1", "state": "queued", "waypoints": []}, 5]'),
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


def test_fact_of_reads_a_table_of_facts_and_refuses_anything_else() -> None:
    """A table answers by key; a non-table is a named TypeError and a bad key a KeyError."""
    row: dict[str, object] = {"applied": True}
    held: dict[str, object] = {"apply": {"home": row}, "bad": "text", "worse": ["home"]}
    assert witnesses.fact_of(held, "apply", "home") == row
    for observer in ("bad", "worse"):
        with pytest.raises(TypeError, match="table of facts"):
            witnesses.fact_of(held, observer, "home")
    with pytest.raises(KeyError):
        witnesses.fact_of(held, "apply", "absent")


def _answer(values: list[object]) -> dict[str, object]:
    """Build the answer `opa eval --format json` prints, one result holding these values.

    Returns:
        The answer, whose first result holds one expression per value.

    """
    return {"result": [{"expressions": [{"value": value} for value in values]}]}


@pytest.mark.parametrize(
    ("parsed", "verdict"),
    [
        (_answer([True]), "true"),
        (_answer([True, True]), "true"),
        (_answer([True, False]), "false"),
        (_answer([False]), "false"),
        (_answer([]), "true"),
        ({}, "false"),
        ({"result": []}, "false"),
        ({"result": None}, "false"),
        ([], "undefined"),
        ("text", "undefined"),
        ({"result": "x"}, "undefined"),
        ({"result": ["x"]}, "undefined"),
        ({"result": [{"expressions": "x"}]}, "undefined"),
        ({"result": [{"expressions": ["x"]}]}, "undefined"),
        ({"result": [{"expressions": [{"text": 1}]}]}, "undefined"),
        # only the False singleton is false: a falsy value of another type is not
        (_answer([0]), "true"),
        (_answer([None]), "true"),
        (_answer([""]), "true"),
        (_answer([{}]), "true"),
        # each guard stopped by a shape only that guard stops
        ({"result": {"a": 1}}, "undefined"),
        ({"result": 5}, "undefined"),
        ({"result": [{}]}, "undefined"),
        ({"result": [{"expressions": None}]}, "undefined"),
        ({"result": [{"expressions": {}}]}, "undefined"),
        ({"result": [{"expressions": ""}]}, "undefined"),
        ({"result": [{"expressions": ["value"]}]}, "undefined"),
        ({"result": [{"expressions": [["value"]]}]}, "undefined"),
        # the first result alone is read, and every expression of it is
        ({"result": [{"expressions": [{"value": True}]}, "x"]}, "true"),
        ({"result": [{"expressions": [{"value": True}]}, _answer([False])]}, "true"),
        (_answer([False, True]), "false"),
        # a False followed by an unreadable expression is unreadable, where it once read false
        ({"result": [{"expressions": [{"value": False}, 7]}]}, "undefined"),
    ],
)
def test_an_opa_answer_is_read_by_its_shape(parsed: object, verdict: str) -> None:
    """An answer is true, false or undefined by what it holds; another shape is undefined."""
    assert witnesses.verdict_of(parsed) == verdict
