# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3320: the nodes that an edit reaches are judged as a full run does, and no others."""

from typing import TYPE_CHECKING

import pytest
from rdflib import RDF, RDFS, Graph, URIRef
from rdflib.namespace import SH

from nemik.check import shapes
from nemik.shaclinc import TARGETS, aimed, findings, shacl_results

if TYPE_CHECKING:
    from rdflib.term import Node

EACH_WAY = """
@prefix sh: <http://www.w3.org/ns/shacl#> . @prefix : <urn:t:> .
:ByName a sh:NodeShape ; sh:targetNode :n1, :n2 ; sh:nodeKind sh:Literal .
:ByClass a sh:NodeShape ; sh:targetClass :Kind ; sh:nodeKind sh:Literal .
:BySubject a sh:NodeShape ; sh:targetSubjectsOf :p ; sh:nodeKind sh:Literal .
:ByObject a sh:NodeShape ; sh:targetObjectsOf :p ; sh:nodeKind sh:Literal .
:Nested a sh:NodeShape ; sh:targetClass :Kind ;
    sh:property [ sh:path :p ; sh:class :Kind ; sh:not [ sh:class :Sub ] ] .
"""
LINKED = """
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix : <urn:t:> .
:Sub rdfs:subClassOf :Kind . :a a :Sub ; :p :b . :b a :Kind ; :p :a, :c . :n1 a :Other .
"""
FAR_RULE = """
@prefix sh: <http://www.w3.org/ns/shacl#> . @prefix : <urn:t:> .
:Bare a sh:NodeShape ; sh:targetClass :Kind ; sh:property [ sh:path :p ; sh:maxCount 0 ] .
"""
FAR = """
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> . @prefix : <urn:t:> .
:C1 rdfs:subClassOf :Kind . :C2 rdfs:subClassOf :C1 . :C3 rdfs:subClassOf :C2 .
:C4 rdfs:subClassOf :C3 . :C5 rdfs:subClassOf :C4 .
:x a :C5 ; :q :C5 . :other a :Other ; :p :x .
"""
HANDS_ON = (SH.node, SH.qualifiedValueShape)


def _t(name: str) -> URIRef:
    return URIRef(f"urn:t:{name}")


def test_no_shape_hands_a_value_to_another_shape() -> None:
    """Such a shape's result is on the value, which is live perhaps where the card is not."""
    sh = shapes()
    assert not [p for _, p, _ in sh if p in HANDS_ON]
    properties = set(sh.objects(None, SH.property))
    assert properties
    assert not [s for s in properties if (s, SH.property, None) in sh]


@pytest.mark.parametrize("wanted", [{"a"}, {"b"}, {"c"}, {"n1"}, {"a", "b", "c", "n1"}])
def test_a_shape_is_aimed_at_the_live_nodes_that_it_targets(wanted: set[str]) -> None:
    """The live nodes have the results of a run that judges all, and no other node has any.

    :Nested reads a value that is not live: `b` fails it by its value `a`, of the class it bars. The
    messages are the same to the letter, so the copy has the prefixes of the shapes.
    """
    rules = Graph().parse(data=EACH_WAY, format="turtle")
    data = Graph().parse(data=LINKED, format="turtle")
    live: set[Node] = {_t(name) for name in wanted}
    full = shacl_results(data, rules)
    got = shacl_results(data, aimed(rules, data, live))
    assert {n: sorted(rows) for n, rows in got.items()} == {
        n: sorted(rows) for n, rows in full.items() if n in live
    }
    assert set(got) == live


def test_an_edited_instance_of_a_far_subclass_has_its_finding() -> None:
    """A full run follows every subclass link, and so does the subgraph of an edit.

    The class is five links from the one that the shape targets, past any depth that the shapes
    read. MUTANT: with the links left to the neighbourhood, the instance is missed.
    """
    rules, data = Graph().parse(data=FAR_RULE), Graph().parse(data=FAR)
    assert findings("far", data, rules) == []
    data.add((_t("x"), _t("p"), _t("other")))
    got = findings("far", data, rules)
    assert [f for f, _, _ in got] == [_t("x")]
    assert got == findings("far-cold", data, rules)


def test_a_subclass_link_that_goes_or_comes_judges_its_instances_again() -> None:
    """No triple of the instance moves, and no shape names the link's predicate."""
    rules, data = Graph().parse(data=FAR_RULE), Graph().parse(data=FAR)
    data.add((_t("x"), _t("p"), _t("other")))
    link = (_t("C2"), RDFS.subClassOf, _t("C1"))
    with_it = findings("link", data, rules)
    assert [f for f, _, _ in with_it] == [_t("x")]
    data.remove(link)
    assert findings("link", data, rules) == []
    data.add(link)
    assert findings("link", data, rules) == with_it


def test_every_way_the_shapes_declare_a_target_is_one_that_is_aimed() -> None:
    """A shape that is a class targets its instances with no declaration, which aimed cannot see."""
    declared = {p for _, p, _ in shapes() if str(p).startswith(f"{SH}target")}
    assert declared
    assert declared <= set(TARGETS)
    kinds = {SH.NodeShape, SH.PropertyShape}
    shape_nodes = {s for kind in kinds for s in shapes().subjects(RDF.type, kind)}
    assert not {s for s in shape_nodes if (s, RDF.type, RDFS.Class) in shapes()}
