# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2454: the open cards whose structured due is past, the longest first."""

from nemik.duepast import SECONDS_A_DAY, past_due, past_due_text

NOW = 1_000_000
ROWS = [
    ("W1", NOW - 3 * SECONDS_A_DAY),
    ("W2", NOW - 10 * SECONDS_A_DAY),
    ("W3", NOW - 1),
    ("W4", NOW),
    ("W5", NOW + SECONDS_A_DAY),
]


def test_a_card_due_before_now_is_late_and_the_latest_is_first() -> None:
    """The due instant itself is still on time, and each card says how late it is."""
    assert past_due(ROWS, NOW) == [
        ("W2", 10 * SECONDS_A_DAY),
        ("W1", 3 * SECONDS_A_DAY),
        ("W3", 1),
    ]
    assert past_due([], NOW) == []


def test_cards_equally_late_are_ordered_by_card() -> None:
    """A tie reads the same every run."""
    assert past_due([("W9", 5), ("W2", 5)], NOW) == [("W2", NOW - 5), ("W9", NOW - 5)]


def test_the_line_counts_them_and_names_the_longest() -> None:
    """One line a repo, whatever the count."""
    text = past_due_text(past_due(ROWS, NOW))
    assert text.startswith("3 open cards are past their due, W2 the longest (10.0 d)")
