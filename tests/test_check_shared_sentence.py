# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2918: a long sentence kept in two open cards of one repo is warned."""

from rdflib import Graph, Literal

from nemik.adapter import (
    NEMIK,
    SENTENCE_FLOOR,
    repeated_sentences,
    waypoint_uri,
    workstream_uri,
)
from nemik.check import Finding, add_repeat_warnings

LONG = "The relay reads the queue through the pinned writer and never by hand here"
SHORT = "x" * (SENTENCE_FLOOR - 1)


def test_two_open_cards_keeping_one_long_sentence_are_counted() -> None:
    """The shared sentence counts on both cards, whatever field and case it sits in."""
    counts = repeated_sentences(
        [
            {"symbol": "W1", "status": "ready", "title": f"first. {LONG}."},
            {"symbol": "W2", "status": "blocked", "next_bounded_step": LONG.upper()},
        ]
    )
    assert counts == {"W1": 1, "W2": 1}


def test_a_sentence_under_the_floor_is_not_counted() -> None:
    """A line one character short of the floor repeats freely."""
    cards: list[dict[str, object]] = [
        {"symbol": "W1", "status": "ready", "title": SHORT},
        {"symbol": "W2", "status": "ready", "title": SHORT},
    ]
    assert not repeated_sentences(cards)


def test_a_done_card_holds_no_copy() -> None:
    """A finished card's text is history, so it neither counts nor makes a pair."""
    cards: list[dict[str, object]] = [
        {"symbol": "W1", "status": "done", "title": LONG},
        {"symbol": "W2", "status": "ready", "title": LONG},
    ]
    assert not repeated_sentences(cards)


def test_one_card_saying_a_sentence_twice_is_not_counted() -> None:
    """The rule is about two cards, so a card may quote itself."""
    cards: list[dict[str, object]] = [
        {"symbol": "W1", "status": "ready", "title": f"{LONG}. {LONG}"}
    ]
    assert not repeated_sentences(cards)


def test_a_note_stamped_on_two_cards_evidence_is_not_counted() -> None:
    """Evidence is an append-only log, so a stamp both cards carry is history."""
    stamp = f"2026-12-13T20:58:24Z: 2026-12-13 {LONG}"
    cards: list[dict[str, object]] = [
        {"symbol": "W1", "status": "ready", "evidence": stamp},
        {"symbol": "W2", "status": "ready", "evidence": stamp},
    ]
    assert not repeated_sentences(cards)


def test_the_repo_is_warned_once_and_names_the_cards() -> None:
    """One Warning per repo names the cards that hold a repeated sentence."""
    g = Graph()
    for symbol in ("W1", "W2"):
        node = waypoint_uri("r", symbol)
        g.add((node, NEMIK.workstream, workstream_uri("r")))
        g.add((node, NEMIK.symbol, Literal(symbol)))
        g.add((node, NEMIK.repeatedSentences, Literal(1)))
    by_repo: dict[str, list[Finding]] = {}
    add_repeat_warnings(g, by_repo, ["r", "quiet"])
    assert list(by_repo) == ["r"]
    [(level, focus, text)] = by_repo["r"]
    assert (level, focus) == ("Warning", "--")
    assert text.startswith("2 open cards keep a sentence")
    assert "W1, W2" in text
