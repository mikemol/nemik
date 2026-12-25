# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1155: a row that reads behind though its own series fell what it owed is named."""

from nemik.pacerun import pace_contradictions
from nemik.pacewrite import contradictions

WINDOW = 10
FELL = [18, 18, 18, 13, 12, 11, 9, 5, 2]
FLAT = [7, 7, 7, 7]
STAMPS = ",".join(str(1000 + n) for n in range(len(FELL)))
EXPORT = (
    '{"metric":{"repo":"r","ratchet":"x.tsv"},"values":'
    f"{FELL},"
    f'"timestamps":[{STAMPS}]}}\n'
)


def test_a_behind_row_whose_series_fell_what_it_owes_is_named() -> None:
    """The planted disagreement: behind with observed 0 though the series fell 16 against 1."""
    series = [("r", "x.tsv", FELL)]
    rows = [("r", "x.tsv", "behind", 0, 1)]
    assert contradictions(series, WINDOW, rows) == [
        "r x.tsv reads behind (owes 1) but fell 16 over its last 8 landings"
    ]


def test_a_behind_row_that_really_fell_short_is_not_named() -> None:
    """A flat series owes one and fell none: behind is right, so nothing to say."""
    assert not contradictions([("r", "x", FLAT)], WINDOW, [("r", "x", "behind", 0, 1)])


def test_an_ok_row_and_a_row_that_owes_nothing_are_left_alone() -> None:
    """The check looks only at behind rows with something owed."""
    series = [("r", "a", FELL), ("r", "b", FELL)]
    rows = [("r", "a", "ok", 16, 1), ("r", "b", "behind", 0, 0)]
    assert not contradictions(series, WINDOW, rows)


def test_a_requirement_above_the_best_window_the_series_ever_made_is_named() -> None:
    """Forty samples falling one a landing owe 109: the best ten-landing window fell 10."""
    steady = list(range(100, 60, -1))
    rows = [("r", "x", "behind", 3, 109)]
    assert contradictions([("r", "x", steady)], WINDOW, rows) == [
        "r x owes 109 but its best 10-landing window fell 10"
    ]


def test_a_long_flat_series_is_named_only_when_it_owes_more_than_one() -> None:
    """nemik:W2895: every ratchet above zero owes one, so that is no contradiction; two would be.

    MUTANT: skipping every series that never fell would hide a requirement no window supports.
    """
    flat = [("r", "x", [7] * 40)]
    assert not contradictions(flat, WINDOW, [("r", "x", "behind", 0, 1)])
    assert contradictions(flat, WINDOW, [("r", "x", "behind", 0, 2)]) == [
        "r x owes 2 but its best 10-landing window fell 0"
    ]
    slow = [("r", "x", [43, 42, 41] + [40] * 40)]
    assert contradictions(slow, WINDOW, [("r", "x", "behind", 0, 109)]) == [
        "r x owes 109 but its best 10-landing window fell 3"
    ]


def test_a_requirement_the_series_has_met_or_a_short_history_is_left_alone() -> None:
    """Owing no more than the best window, or too little history to bound, says nothing."""
    steady = list(range(100, 60, -1))
    assert not contradictions([("r", "x", steady)], WINDOW, [("r", "x", "ok", 10, 10)])
    assert not contradictions([("r", "x", FELL)], WINDOW, [("r", "x", "ok", 16, 109)])


def test_the_real_pipeline_agrees_with_itself_on_the_letter_quotes_shape() -> None:
    """After the W1155 fix the verdict reads ok for that series, so the self-check finds nothing."""
    assert not pace_contradictions(EXPORT, "", {})
