# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W298: the waiting-on-operator view carries how much demand waits behind each ask."""

from __future__ import annotations

from rdflib import Graph, Literal, URIRef

from nemik.adapter import NEMIK, OPERATOR, OSLC_CM, STATE, waypoint_uri
from nemik.blocks import operator_asks, with_salience
from nemik.index import indexed
from nemik.metrics import operator_lines


def _card(g: Graph, repo: str, sym: str, status: str = "blocked") -> URIRef:
    node = waypoint_uri(repo, sym)
    g.add((node, OSLC_CM.state, STATE[status]))
    return node


def _ask(g: Graph, repo: str, sym: str, text: str) -> URIRef:
    node = _card(g, repo, sym)
    g.add((node, NEMIK.waitsFor, OPERATOR))
    g.add((node, NEMIK.blockedOn, Literal(f"operator: decide {text}")))
    return node


def test_an_ask_carries_the_demand_of_the_cards_waiting_behind_it() -> None:
    """An ask carries the demand of the cards waiting behind it."""
    g = Graph()
    heavy = _ask(g, "a", "W1", "the heavy one")
    light = _ask(g, "a", "W2", "the light one")
    for sym in ("W3", "W4", "W5"):
        g.add((_card(g, "a", sym), NEMIK.waitsFor, heavy))
    g.add((_card(g, "a", "W6"), NEMIK.waitsFor, light))
    found = {a.ref: a.salience for a in with_salience(g, operator_asks(g))}
    assert found == {"a:W1": 3.0, "a:W2": 1.0}


def test_weighing_one_callers_rows_leaves_the_shared_ones_unweighed() -> None:
    """Inside one build the rows are shared, and a row nobody weighed publishes no salience."""
    g = Graph()
    _ask(g, "a", "W1", "alone")
    with indexed():
        (weighed,) = with_salience(g, operator_asks(g))
        (plain,) = operator_asks(g)
    assert list(weighed.fields())[-1] == "salience"
    assert "salience" not in plain.fields()


def test_a_copied_row_publishes_what_the_row_does() -> None:
    """Every field set on a row, whatever its value, is on its copy."""
    g = Graph()
    _ask(g, "a", "W1", "alone")
    (row,) = with_salience(g, operator_asks(g))
    row.title = "t"
    row.apply_loop_cannot = row.sudo_shaped = True
    row.ticks_blocked, row.salience = 7, 2.5
    row.last_activity, row.dtstart, row.due, row.rrule = "a", "b", "c", "d"
    row.waiting, row.alarms, row.exdates, row.same_ask = ["e"], ["f"], ["g"], ["h"]
    assert all(row.fields().values())
    copied = row.copy()
    assert copied.fields() == row.fields()
    for held in (copied.waiting, copied.alarms, copied.exdates, copied.same_ask):
        held.append("z")
    mine = [row.waiting, row.alarms, row.exdates, row.same_ask]
    assert mine == [["e"], ["f"], ["g"], ["h"]]


def test_the_metrics_sum_each_repos_asks_and_count_them() -> None:
    """nemik:W300: two asks of repo a hold back 3 and 1; repo b has one with nothing behind it.

    Repo a sums to salience 4.00 over 2 asks; repo b is 0.00.
    """
    g = Graph()
    heavy = _ask(g, "a", "W1", "heavy")
    light = _ask(g, "a", "W2", "light")
    _ask(g, "b", "W1", "alone")
    for sym in ("W3", "W4", "W5"):
        g.add((_card(g, "a", sym), NEMIK.waitsFor, heavy))
    g.add((_card(g, "a", "W6"), NEMIK.waitsFor, light))
    lines = operator_lines(g)
    assert 'nemik_operator_salience{repo="a"} 4.00' in lines
    assert 'nemik_operator_asks{repo="a"} 2' in lines
    assert 'nemik_operator_salience{repo="b"} 0.00' in lines


def test_the_heaviest_ask_leads_its_category() -> None:
    """The heaviest ask leads its category."""
    g = Graph()
    old = _ask(g, "a", "W1", "old but light")
    g.add((old, NEMIK.ticksBlocked, Literal(50)))
    heavy = _ask(g, "a", "W2", "heavy")
    for sym in ("W3", "W4"):
        g.add((_card(g, "a", sym), NEMIK.waitsFor, heavy))
    first = with_salience(g, operator_asks(g))[0]
    assert first.ref == "a:W2"  # more demand behind it beats more ticks blocked
