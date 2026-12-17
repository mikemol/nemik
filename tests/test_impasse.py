# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2851: a ratchet impasse is named only when every paydown card waits on another repo."""

from nemik.impasse import foreign_waits, impasses

BEHIND = [("a", "codon-baseline.json")]


def test_every_paydown_card_waiting_on_another_repo_is_an_impasse() -> None:
    """The one paydown card of a waits on b's card, so b clears the impasse."""
    found = impasses(BEHIND, {"a": ["a:W1"]}, {"a:W1": ["b:W9"]})
    assert found == [("a", "codon-baseline.json", ["b:W9"])]


def test_one_paydown_card_with_no_foreign_wait_makes_it_local() -> None:
    """A second paydown card of a is blocked by nothing, so a can act and there is no incident."""
    waits = {"a:W1": ["b:W9"], "a:W2": []}
    assert impasses(BEHIND, {"a": ["a:W1", "a:W2"]}, waits) == []


def test_a_repo_with_no_paydown_card_is_not_an_impasse() -> None:
    """Nothing is filed and nothing waits; another finding owns that gap."""
    assert impasses(BEHIND, {}, {}) == []


def test_waits_are_followed_through_the_repos_own_cards() -> None:
    """a:W1 waits on a:W2 which waits on b:W9: the closure ends on b's card."""
    waits = {"a:W1": ["a:W2"], "a:W2": ["b:W9"]}
    assert foreign_waits("a:W1", waits, "a") == ["b:W9"]


def test_a_foreign_card_ends_the_path() -> None:
    """What b:W9 waits on is b's own; a does not own that edge."""
    waits = {"a:W1": ["b:W9"], "b:W9": ["c:W3"]}
    assert foreign_waits("a:W1", waits, "a") == ["b:W9"]


def test_a_cycle_among_own_cards_terminates() -> None:
    """a:W1 and a:W2 wait on each other; the walk stops and finds no foreign card."""
    waits = {"a:W1": ["a:W2"], "a:W2": ["a:W1"]}
    assert foreign_waits("a:W1", waits, "a") == []


def test_the_cards_of_two_paydown_waits_are_both_named() -> None:
    """Two paydown cards wait on two different repos; both are named, sorted."""
    waits = {"a:W1": ["c:W3"], "a:W2": ["b:W9"]}
    found = impasses(BEHIND, {"a": ["a:W1", "a:W2"]}, waits)
    assert found == [("a", "codon-baseline.json", ["b:W9", "c:W3"])]
