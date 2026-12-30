# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2454: nemik-check tells a repo which of its open cards are past their due."""

from datetime import UTC, datetime, timedelta

import pytest
from rdflib import Graph, Literal

from nemik.adapter import NEMIK, OSLC_CM, STATE, waypoint_uri
from nemik.check import Finding, add_past_due_infos, due_instant

NOW = int(datetime(2026, 12, 30, 12, tzinfo=UTC).timestamp())
PAST = "20261220T120000Z"
LATER = "20270101T120000Z"


def _card(g: Graph, cite: str, state: str, due: str) -> None:
    repo, _, symbol = cite.partition(":")
    node = waypoint_uri(repo, symbol)
    g.add((node, OSLC_CM.state, STATE[state]))
    g.add((node, NEMIK.due, Literal(due)))


def _said(g: Graph) -> dict[str, list[Finding]]:
    by_repo: dict[str, list[Finding]] = {}
    add_past_due_infos(g, by_repo, NOW)
    return by_repo


def test_a_repo_is_told_once_of_its_open_cards_past_their_due() -> None:
    """Every open state counts; a done card, a due to come and another repo's cards do not."""
    g = Graph()
    _card(g, "a:W1", "ready", "20261229T120000Z")
    _card(g, "a:W2", "blocked", PAST)
    _card(g, "a:W3", "working", "TZID=America/Detroit:20261230T065959")
    _card(g, "a:W4", "done", PAST)
    _card(g, "a:W5", "ready", LATER)
    _card(g, "b:W1", "ready", LATER)
    said = _said(g)
    assert list(said) == ["a"]
    [(level, focus, text)] = said["a"]
    assert (level, focus) == ("Info", "--")
    assert text.startswith("3 open cards are past their due, W2 the longest (10.0 d)")


def test_a_card_that_recurs_is_not_late_by_its_first_due() -> None:
    """A weekly card's due is the first week's, so it says nothing of this one."""
    g = Graph()
    _card(g, "a:W1", "ready", PAST)
    g.add((waypoint_uri("a", "W1"), NEMIK.rrule, Literal("FREQ=WEEKLY")))
    assert _said(g) == {}


def test_a_due_that_cannot_be_read_is_said_on_its_card() -> None:
    """A floating time names no instant; unsaid, the card could never be late."""
    g = Graph()
    _card(g, "a:W1", "ready", "20261220T120000")
    _card(g, "a:W2", "ready", PAST)
    [(level, focus, unread), (_, _, late)] = _said(g)["a"]
    assert (level, focus) == ("Info", "W1")
    assert "never late" in unread
    assert late.startswith("1 open cards are past their due, W2")


def test_an_all_day_due_holds_until_the_day_is_over() -> None:
    """The last second of the day in the host's zone is on time, and the next day is not."""
    midnight = datetime(2026, 12, 30).astimezone() + timedelta(days=1)
    assert due_instant("20261230") == int(midnight.timestamp())
    assert due_instant(PAST) == int(datetime(2026, 12, 20, 12, tzinfo=UTC).timestamp())
    with pytest.raises(ValueError, match="floating"):
        due_instant("20261220T120000")
