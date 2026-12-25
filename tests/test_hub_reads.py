# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2225: the predicates a hub-level shape reads are named from the shapes, not hard-coded."""

from __future__ import annotations

from rdflib import RDF, Graph, Literal
from rdflib.namespace import SH

from nemik.adapter import NEMIK, OSLC_CM, waypoint_uri
from nemik.check import shapes
from nemik.shaclinc import hub_reads, shacl_results


def test_a_blocked_card_that_does_not_say_on_what_is_named() -> None:
    """The rule reads a typed card; a card kept for its workstream has a state and no type."""
    graph = Graph()
    silent, stated, kept = (waypoint_uri("a", name) for name in ("W1", "W2", "W3"))
    for card in (silent, stated):
        graph.add((card, RDF.type, OSLC_CM.ChangeRequest))
    for card in (silent, stated, kept):
        graph.add((card, OSLC_CM.state, NEMIK.Blocked))
    graph.add((stated, NEMIK.blockedOn, Literal("b:W1")))
    graph.add((stated, NEMIK.blockedKind, Literal("agent")))
    named = {
        focus
        for focus, rows in shacl_results(graph, shapes()).items()
        for _, _, source in rows
        if source.endswith("#BlockedShape")
    }
    assert named == {silent}


def test_no_rule_picks_the_cards_kept_only_for_their_workstream() -> None:
    """nemik:W3134: they keep what hub_reads names, so a rule aimed at that judges them all."""
    kept = hub_reads(shapes())
    aimed = {
        str(target).rsplit("#", 1)[-1]
        for target in shapes().objects(None, SH.targetSubjectsOf)
    }
    assert aimed, "no rule has such a target, so this test reads nothing"
    assert not aimed & kept


SHAPES = """
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
ex:HubShape a sh:NodeShape ;
    sh:targetClass ex:Workstream ;
    sh:sparql [ sh:select \"\"\"SELECT $this WHERE { ?c <http://example.org/inRepo> $this ;
        <http://example.org/flag> ?f }\"\"\" ] ;
    sh:property [ sh:path ex:size ] .
ex:CardShape a sh:NodeShape ;
    sh:targetClass ex:Card ;
    sh:sparql [ sh:select \"\"\"SELECT $this WHERE { $this <http://example.org/other> ?o }\"\"\" ] .
"""


def test_only_hub_shapes_count() -> None:
    """A card shape's predicate is not read off a hub's neighbours; a hub shape's are."""
    graph = Graph()
    graph.parse(data=SHAPES, format="turtle")
    assert hub_reads(graph) == {"workstream", "inRepo", "flag", "size"}


def test_the_shipped_hub_shapes_read_the_state_and_the_workstream() -> None:
    """The real shapes' hub rules read each card's state and its workstream edge."""
    reads = hub_reads(shapes())
    assert {"workstream", "state"} <= reads
    assert "type" not in reads
