# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3091: five yes-or-no rules say what they mean, at a cost that follows the fleet's size.

ActiveCardShape and the four umbrella rules were 593 of the 778 CPU seconds of a cold validation of
the fleet (2026-12-24): each paired every card of a repo, or every child of an umbrella, with every
other. They are written as nested EXISTS now. Two things are pinned here: each rule against its
meaning in plain Python, over seeded random fleets, and the function calls each query makes when
the fleet doubles, which a rule that pairs cards again would quadruple.
"""

from __future__ import annotations

import cProfile
import hashlib
from typing import TYPE_CHECKING, NamedTuple

import pytest
from rdflib import RDF, Graph, Literal
from rdflib.namespace import SH

from nemik.adapter import NEMIK, OSLC_CM, waypoint_uri, workstream_uri
from nemik.check import shapes
from nemik.shaclinc import shacl_results

if TYPE_CHECKING:
    from rdflib import URIRef
    from rdflib.term import Node

RULES = (
    "ActiveCardShape",
    "ReadyUmbrellaShape",
    "UmbrellaBlockShape",
    "UmbrellaCompleteShape",
    "UmbrellaOwnWorkShape",
)
REPOS = ("a", "b", "c")
# a dropped card has no state triple: _graph leaves this one out, and no rule may read it as open
NO_STATE = NEMIK.TestNoState
STATES = (NEMIK.Ready, NEMIK.Working, NEMIK.Blocked, NEMIK.Done, NO_STATE)
CLOSED = {NO_STATE, NEMIK.Done}
FLEETS = 40
FIRES = 5  # a rule that fires on fewer of the fleets than this is hardly tested
CARDS = 16
EDGES = 22
TWO = 2
SMALL = 60
GROWTH = 2.5  # calls may double with the fleet, and must not grow with its square


class Card(NamedTuple):
    """One card of a drawn fleet, as the rules see it."""

    node: Node
    repo: str
    state: Node
    next_step: bool
    planned: bool
    gated: bool


class Fleet(NamedTuple):
    """A drawn fleet: its cards and its two kinds of edge, by position in `cards`."""

    cards: list[Card]
    enables: set[tuple[int, int]]
    waits: set[tuple[int, int]]


def _draw(seed: int, what: str, below: int) -> int:
    """Draw a number for one named choice of one fleet, from a hash: the same on every run.

    Returns:
        A number from 0 up to, and not including, `below`.

    """
    digest = hashlib.sha256(f"{seed} {what}".encode()).digest()
    return int.from_bytes(digest[:8]) % below


def _fleet(seed: int) -> Fleet:
    """Draw a fleet: some cards have no state, as a dropped card has none.

    Returns:
        The fleet for this seed, the same one each time.

    """
    cards: list[Card] = []
    for at in range(CARDS):
        repo = REPOS[_draw(seed, f"repo {at}", len(REPOS))]
        cards.append(
            Card(
                waypoint_uri(repo, f"W{at}"),
                repo,
                STATES[_draw(seed, f"state {at}", len(STATES))],
                _draw(seed, f"next step {at}", 4) == 0,
                _draw(seed, f"planned {at}", 2) == 0,
                _draw(seed, f"gated {at}", 12) == 0,
            )
        )
    # every other fleet has few heads and many waits, so umbrellas of several open children are
    # common and waited on; the rest spread their edges, so an umbrella with every child done is too
    crowded = seed % 2 == 0
    heads, waiting = (CARDS // 4, EDGES) if crowded else (CARDS, EDGES // 4)
    enables = {
        (_draw(seed, f"child {n}", CARDS), _draw(seed, f"head {n}", heads))
        for n in range(EDGES)
    }
    waits = {
        (_draw(seed, f"waiter {n}", CARDS), _draw(seed, f"blocker {n}", CARDS // 2))
        for n in range(waiting)
    }
    return Fleet(cards, enables, waits)


def _graph(fleet: Fleet) -> Graph:
    """Write a fleet as triples.

    Returns:
        The graph.

    """
    g = Graph()
    for card in fleet.cards:
        g.add((card.node, RDF.type, OSLC_CM.ChangeRequest))
        g.add((card.node, NEMIK.workstream, workstream_uri(card.repo)))
        if card.state != NO_STATE:
            g.add((card.node, OSLC_CM.state, card.state))
        if card.next_step:
            g.add((card.node, NEMIK.hasNextStep, Literal("yes")))
        if card.planned:
            g.add((card.node, NEMIK.plannedPath, Literal("src/x.py")))
        if card.gated:
            g.add((card.node, NEMIK.inGate, Literal("gate")))
    for source, target in fleet.enables:
        g.add((fleet.cards[source].node, NEMIK.enables, fleet.cards[target].node))
    for source, target in fleet.waits:
        g.add((fleet.cards[source].node, NEMIK.waitsFor, fleet.cards[target].node))
    return g


def _open_kids(fleet: Fleet, at: int) -> int:
    """Count a card's own repo's open cards that enable it.

    Returns:
        The count; a card with no state is not open.

    """
    kids = [fleet.cards[s] for s, t in fleet.enables if t == at]
    return sum(
        kid.repo == fleet.cards[at].repo and kid.state not in CLOSED for kid in kids
    )


def _realized(fleet: Fleet, at: int) -> bool:
    """Say whether a card is an open umbrella with every own child done and nothing else to do.

    Returns:
        True when it is open and not working, has a child in its own repo, has no open one, states
        no next step and waits on no other repo.

    """
    card = fleet.cards[at]
    return (
        card.state not in CLOSED | {NEMIK.Working}
        and any(t == at and fleet.cards[s].repo == card.repo for s, t in fleet.enables)
        and _open_kids(fleet, at) == 0
        and not card.next_step
        and all(fleet.cards[t].repo == card.repo for s, t in fleet.waits if s == at)
    )


def _foreign_umbrellas(fleet: Fleet, at: int) -> int:
    """Count the other repos' umbrellas, of two or more open children, that a card waits on.

    Returns:
        The count.

    """
    return sum(
        s == at
        and fleet.cards[t].repo != fleet.cards[at].repo
        and _open_kids(fleet, t) >= TWO
        for s, t in fleet.waits
    )


def _meant(fleet: Fleet) -> dict[str, dict[Node, int]]:
    """Work out what each rule should say, from its meaning.

    Returns:
        Each rule's results: the node it names and how many times.

    """
    out: dict[str, dict[Node, int]] = {rule: {} for rule in RULES}
    for repo in REPOS:
        mine = [c for c in fleet.cards if c.repo == repo]
        busy = any(c.state == NEMIK.Working or c.gated for c in mine)
        if not busy and any(c.state == NEMIK.Ready for c in mine):
            out["ActiveCardShape"][workstream_uri(repo)] = 1
    for at, card in enumerate(fleet.cards):
        if card.state in {NEMIK.Ready, NEMIK.Working} and _open_kids(fleet, at) >= TWO:
            out["ReadyUmbrellaShape"][card.node] = 1
        if _realized(fleet, at):
            rule = "UmbrellaOwnWorkShape" if card.planned else "UmbrellaCompleteShape"
            out[rule][card.node] = 1
        blocking = _foreign_umbrellas(fleet, at)
        if blocking and card.state not in CLOSED:
            out["UmbrellaBlockShape"][card.node] = blocking
    return out


def _said(g: Graph) -> dict[str, dict[Node, int]]:
    """Validate a graph and keep the five rules' results.

    Returns:
        Each rule's results: the node it names and how many times.

    """
    out: dict[str, dict[Node, int]] = {rule: {} for rule in RULES}
    for focus, rows in shacl_results(g, shapes()).items():
        for _, _, source in rows:
            rule = source.rsplit("#", 1)[-1]
            if rule in out:
                out[rule][focus] = out[rule].get(focus, 0) + 1
    return out


def test_each_rule_says_what_it_means_on_random_fleets() -> None:
    """The queries and the plain reading agree on every fleet, and every rule fires on several."""
    fired = dict.fromkeys(RULES, 0)
    for seed in range(FLEETS):
        fleet = _fleet(seed)
        meant = _meant(fleet)
        assert _said(_graph(fleet)) == meant, f"fleet {seed}"
        for rule, found in meant.items():
            fired[rule] += bool(found)
    assert min(fired.values()) >= FIRES, f"the fleets hardly test some rule: {fired}"


def _add(g: Graph, repo: str, symbol: str, state: URIRef) -> URIRef:
    """Add one card in a state to a repo.

    Returns:
        The card's node.

    """
    node = waypoint_uri(repo, symbol)
    g.add((node, NEMIK.workstream, workstream_uri(repo)))
    g.add((node, OSLC_CM.state, state))
    return node


def _crowd(size: int) -> tuple[Graph, dict[str, URIRef]]:
    """Build one repo of `size` ready cards and the umbrellas over them.

    Every ready card enables a ready umbrella, and as many done cards enable two blocked ones, one
    with a manifest and one without, so the rules that look for an open child find none to stop at.

    Returns:
        The graph, and the node each rule is asked about.

    """
    g = Graph()
    busy = _add(g, "a", "W1", NEMIK.Ready)
    bare = _add(g, "a", "W2", NEMIK.Blocked)
    planned = _add(g, "a", "W3", NEMIK.Blocked)
    waiter = _add(g, "b", "W4", NEMIK.Blocked)
    g.add((planned, NEMIK.plannedPath, Literal("src/x.py")))
    g.add((waiter, NEMIK.waitsFor, busy))
    for at in range(size):
        g.add((_add(g, "a", f"W1{at}", NEMIK.Ready), NEMIK.enables, busy))
        finished = _add(g, "a", f"W2{at}", NEMIK.Done)
        g.add((finished, NEMIK.enables, bare))
        g.add((finished, NEMIK.enables, planned))
    return g, {
        "ActiveCardShape": workstream_uri("a"),
        "ReadyUmbrellaShape": busy,
        "UmbrellaBlockShape": waiter,
        "UmbrellaCompleteShape": bare,
        "UmbrellaOwnWorkShape": planned,
    }


def _calls(rule: str, size: int) -> int:
    """Count the function calls one rule's query makes about one node.

    Returns:
        The calls, the same on every run; the query must report the node.

    """
    g, about = _crowd(size)
    held = shapes()
    text = next(
        str(t)
        for constraint in held.objects(NEMIK[rule], SH.sparql)
        for t in held.objects(constraint, SH.select)
    )
    profile = cProfile.Profile()
    rows = profile.runcall(
        lambda: list(g.query(text, initBindings={"this": about[rule]}))
    )
    assert len(rows) == 1, f"{rule} should report its node"
    return sum(entry.callcount for entry in profile.getstats())


@pytest.mark.parametrize("rule", RULES)
def test_a_fleet_twice_the_size_costs_about_twice_as_much(rule: str) -> None:
    """A rule that pairs cards with cards again would make about four times the calls."""
    assert _calls(rule, 2 * SMALL) < GROWTH * _calls(rule, SMALL)
