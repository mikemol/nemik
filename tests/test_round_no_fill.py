# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2636: a repo whose working set meets or exceeds the round width has no ready fill."""

from nemik.roundfile import no_fill_findings, round_sizes, round_text


def test_round_sizes_counts_the_cards_round_text_wrote() -> None:
    """The size of a repo's round is the number of cards written for it, per repo."""
    text = round_text(
        "2026-12-11T00:00:00Z",
        [("a", [("W1", 1, "1.0"), ("W2", 2, "0.5")]), ("b", [("W7", 1, "2.0")])],
    )
    assert round_sizes(text) == {"a": 2, "b": 1}


def test_round_sizes_of_a_head_only_file_is_empty() -> None:
    """A round file with only its as_of line names no repo."""
    assert round_sizes(round_text("2026-12-11T00:00:00Z", [])) == {}


def test_working_equal_to_the_width_has_no_fill() -> None:
    """Three working cards in a round of three: the round is all pinned, nothing fills it."""
    found = no_fill_findings([("a", 3, 3, 0)])
    assert len(found) == 1
    repo, text = found[0]
    assert repo == "a"
    assert "3 working" in text
    assert "width 3" in text


def test_working_beyond_the_width_names_both_counts() -> None:
    """Ten working cards against a width of three are named with both numbers."""
    ((repo, text),) = no_fill_findings([("luthen", 3, 10, 7)])
    assert repo == "luthen"
    assert "10 working" in text
    assert "width 3" in text


def test_working_below_the_width_is_quiet() -> None:
    """Two working cards leave one ready slot, so nothing is said."""
    assert no_fill_findings([("a", 3, 2, 0)]) == []


def test_no_working_card_is_quiet_even_at_width_zero() -> None:
    """A repo working nothing has a round of ready cards, whatever the width reads."""
    assert no_fill_findings([("a", 0, 0, 0)]) == []


def test_each_repo_is_judged_alone_in_the_order_given() -> None:
    """Two repos over the width are both named, in the order the stats came."""
    stats = [("b", 2, 5, 3), ("a", 4, 1, 0), ("c", 1, 1, 0)]
    assert [repo for repo, _ in no_fill_findings(stats)] == ["b", "c"]
