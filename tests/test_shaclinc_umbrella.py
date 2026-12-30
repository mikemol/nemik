# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W625: a kid's change must re-judge the umbrella and the waiter two hops away."""

from typing import TYPE_CHECKING

from rdflib import RDF, Graph

from nemik import shaclinc
from nemik.adapter import NEMIK, OSLC_CM, waypoint_uri, workstream_uri
from nemik.blocks import annotate
from nemik.check import shapes
from nemik.shaclinc import findings

if TYPE_CHECKING:
    import pytest
    from rdflib.term import Node


def test_an_edit_of_a_neighbour_alone_flips_the_verdict_of_a_card_that_reads_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """nemik:W3320: the umbrella and the waiter are judged again, though no triple of theirs moved.

    Only the kid's state is edited. The umbrella reads it through the kid's edge, and the waiter,
    two hops off, through the umbrella; each loses a finding, as in a run that starts cold.
    """
    g, top, one, _, waiter = _world()
    sh = shapes()
    annotate(g)
    before = findings("neighbour", g, sh)
    old = set(g)
    judged: list[set[Node]] = []
    real = shaclinc.aimed

    def seen(rules: Graph, data: Graph, live: set[Node]) -> Graph:
        judged.append(live)
        return real(rules, data, live)

    monkeypatch.setattr(shaclinc, "aimed", seen)
    _close(g, one)
    after = findings("neighbour", g, sh)
    assert {s for s, _, _ in old ^ set(g)} == {one}
    [live] = judged
    assert {top, waiter} <= live
    for card in (top, waiter):
        lost = {m for f, _, m in before if f == card}
        assert lost > {m for f, _, m in after if f == card}
    assert sorted(after) == sorted(findings("neighbour-cold", g, sh))


def _card(g: Graph, repo: str, symbol: str, state: Node) -> Node:
    """Add a card in a state to a repo.

    Args:
        g: The graph to add to.
        repo: The repo's name.
        symbol: The card's symbol.
        state: Its OSLC state.

    Returns:
        The card's node.

    """
    node = waypoint_uri(repo, symbol)
    g.add((node, RDF.type, OSLC_CM.ChangeRequest))
    g.add((node, OSLC_CM.state, state))
    g.add((node, NEMIK.workstream, workstream_uri(repo)))
    return node


def _world() -> tuple[Graph, Node, Node, Node, Node]:
    """Build an umbrella U with two open kids in repo b, and a waiter in repo a blocked on U.

    Returns:
        The graph, the umbrella, the two kids and the waiter.

    """
    g = Graph()
    top = _card(g, "b", "W1", NEMIK.Ready)
    one = _card(g, "b", "W2", NEMIK.Ready)
    two = _card(g, "b", "W3", NEMIK.Ready)
    waiter = _card(g, "a", "W9", NEMIK.Blocked)
    g.add((one, NEMIK.enables, top))
    g.add((two, NEMIK.enables, top))
    g.add((waiter, NEMIK.waitsFor, top))
    return g, top, one, two, waiter


def _close(g: Graph, node: Node) -> None:
    """Mark a card done.

    Args:
        g: The graph.
        node: The card.

    """
    g.remove((node, OSLC_CM.state, None))
    g.add((node, OSLC_CM.state, NEMIK.Done))


def test_closing_the_kids_changes_the_umbrella_and_the_waiters_verdicts() -> None:
    """After both kids are done the incremental run must equal a full one (no stale umbrella)."""
    g, _, one, two, _ = _world()
    sh = shapes()
    annotate(g)
    findings("umbrella-two-hop", g, sh)
    _close(g, one)
    _close(g, two)
    annotate(g)
    inc = sorted(findings("umbrella-two-hop", g, sh))
    full = sorted(findings("umbrella-two-hop-fresh", g, sh))  # a new key is a full run
    assert inc == full
