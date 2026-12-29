# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2574: a ready item whose open children are all stuck is flagged, not an umbrella."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from rdflib import RDF, Graph, Literal

from nemik.adapter import NEMIK, OSLC_CM, waypoint_uri, workstream_uri
from nemik.rank import frontier, is_umbrella, stuck, stuck_umbrellas

if TYPE_CHECKING:
    from rdflib.term import Node

REPO = "r"
ONE_STUCK = 1


def _card(g: Graph, symbol: str, state: Node) -> Node:
    """Add a card in a state to the repo.

    Returns:
        The card's node.

    """
    node = waypoint_uri(REPO, symbol)
    g.add((node, RDF.type, OSLC_CM.ChangeRequest))
    g.add((node, OSLC_CM.state, state))
    g.add((node, NEMIK.workstream, workstream_uri(REPO)))
    return node


def _umbrella(kind: str, blocked_on: str) -> tuple[Graph, Node, Node]:
    """Build a ready W1 whose one open child W2 is blocked as given.

    Returns:
        The graph, the umbrella and the child.

    """
    g = Graph()
    top = _card(g, "W1", NEMIK.Ready)
    child = _card(g, "W2", NEMIK.Blocked)
    g.add((child, NEMIK.enables, top))
    g.add((child, NEMIK.blockedKind, Literal(kind)))
    g.add((child, NEMIK.blockedOn, Literal(blocked_on)))
    return g, top, child


def test_a_child_blocked_on_a_human_is_stuck() -> None:
    """Flag the umbrella: its only open child waits for the operator."""
    g, top, child = _umbrella("human", "operator: decide the shape")
    assert stuck(g, child)
    assert not is_umbrella(g, top)
    assert stuck_umbrellas(g, REPO) == [(top, [child])]


def test_a_child_blocked_on_another_repo_is_stuck() -> None:
    """Flag the umbrella: its only open child waits on a card of another repo."""
    g, top, child = _umbrella("agent", "mtools:W9")
    assert stuck(g, child)
    assert frontier(g, child) == ({child}, {"mtools:W9"})
    assert not is_umbrella(g, top)
    assert len(stuck_umbrellas(g, REPO)) == ONE_STUCK


@pytest.mark.parametrize("blocker", ["W5", "r:W5"])
def test_a_child_blocked_on_a_local_card_keeps_the_umbrella(blocker: str) -> None:
    """Leave it an umbrella: the child waits on work this repo can do, by either name."""
    g, top, child = _umbrella("agent", blocker)
    assert frontier(g, child) == ({child}, set())
    local = _card(g, "W5", NEMIK.Ready)
    g.add((local, NEMIK.enables, child))
    assert not stuck(g, child)
    assert is_umbrella(g, top)
    assert stuck_umbrellas(g, REPO) == []


def test_one_workable_child_keeps_the_umbrella() -> None:
    """Leave it an umbrella: one of two children can move."""
    g, top, _ = _umbrella("human", "operator: decide")
    free = _card(g, "W3", NEMIK.Ready)
    g.add((free, NEMIK.enables, top))
    assert is_umbrella(g, top)
    assert stuck_umbrellas(g, REPO) == []
