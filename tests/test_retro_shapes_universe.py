# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2564: every retro constraint has a flaw case in the incremental-equals-fresh table.

tests/test_supersedes_incremental.py plants one flawed retro per FLAWS entry and holds the
incremental verdict equal to a fresh one. A new constraint on a retro shape that no entry covers
would escape that table without a sound, so this walks the universe: every constraint message of
every NodeShape that targets Retro, RetroFinding, RetroHandoff or RetroPass must contain a flaw
needle, or be named here with the reason it has no case. NEEDLES is that table's message column;
the table is not read at run time (its file is not among this target's inputs), so a new FLAWS
entry is added here by hand, and a message nobody added fails this test first.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rdflib.namespace import SH

from nemik.check import shapes

if TYPE_CHECKING:
    from rdflib import Graph
    from rdflib.term import Node

TARGETS = ("Retro", "RetroFinding", "RetroHandoff", "RetroPass")
NEEDLES = (
    "thin: no sustain",
    "another operator with no self probe",
    "must name its instrument",
    "non-empty computed delta",
    "must name its trigger and its root",
    "the root equals the trigger",
    "enforcement layer must be one of",
    "below the hook layer",
    "nothing said of what stops it",
    "a ruling that resolves to nothing",
    "does not also call it recurring",
    "a one-off with no reason",
    "the root reads as blame",
    "no frozen timeline",
    "must reference a card (findingCard)",
    "needs an owner (findingOwner)",
)
# constraints with no flawed-retro case, each with why
WHY_NOT = {
    "narrative only: this retro records no precommit": "reads the card's mint-time step",
    "this pass re-finds a finding of an earlier pass": "a pass is no record the table plants",
    "a fixpoint is exhausted from inside": "the pass shapes' own tests plant fixpoints",
    "this retro labels a fixpoint, but its last pass": "the pass shapes' own tests plant it",
}


def _local_name(term: Node) -> str:
    """Cut the last segment of an IRI, after any slash, hash or colon.

    Args:
        term: The class node.

    Returns:
        The segment.

    """
    return str(term).replace("#", "/").replace(":", "/").rsplit("/", 1)[-1]


def _messages(g: Graph, node: Node, seen: set[Node]) -> list[str]:
    """Collect the sh:message texts under a shape.

    Args:
        g: The shapes graph.
        node: The shape or constraint node to read.
        seen: The nodes already read, so a cycle ends.

    Returns:
        The message texts, depth first.

    """
    if node in seen:
        return []
    seen.add(node)
    found = [str(m) for m in g.objects(node, SH.message)]
    for link in (SH.property, SH.sparql, SH.node):
        for child in g.objects(node, link):
            found.extend(_messages(g, child, seen))
    return found


def _retro_messages() -> list[str]:
    """Read every constraint message of every shape that targets a retro class.

    Returns:
        The messages, one per constraint.

    """
    g = shapes()
    found: list[str] = []
    for shape, target in g.subject_objects(SH.targetClass):
        if _local_name(target) in TARGETS:
            found.extend(_messages(g, shape, set()))
    return found


def test_the_universe_is_not_empty() -> None:
    """Find the retro constraints, so a renamed class cannot empty the check silently."""
    assert len(_retro_messages()) > len(NEEDLES)


def test_every_retro_constraint_has_a_flaw_case_or_a_reason() -> None:
    """Name each constraint whose message carries no needle and no recorded why-not."""
    uncovered = [
        m
        for m in _retro_messages()
        if not any(n in m for n in NEEDLES) and not any(w in m for w in WHY_NOT)
    ]
    assert uncovered == []


def test_every_reason_names_a_live_constraint() -> None:
    """Drop a why-not when its constraint is gone: each must match some message."""
    messages = _retro_messages()
    assert [w for w in WHY_NOT if not any(w in m for m in messages)] == []


def test_every_needle_names_a_live_constraint() -> None:
    """Drop a needle when its constraint is gone: each must match some message."""
    messages = _retro_messages()
    assert [n for n in NEEDLES if not any(n in m for m in messages)] == []
