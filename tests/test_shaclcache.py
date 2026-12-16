# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W254: a SPARQL constraint is translated once per survey, giving the same answers."""

from __future__ import annotations

import threading
from types import MappingProxyType
from typing import TYPE_CHECKING

import pytest
from rdflib import Graph, Literal, Namespace, URIRef, Variable
from rdflib.plugins.sparql import processor

from nemik.shaclcache import cached_sparql_parse

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

EX = Namespace("urn:t:")
QUERY = "SELECT ?v WHERE { ?this <urn:t:p> ?v }"
PREFIXED = "SELECT ?v WHERE { ?this ex:p ?v }"
V = Variable("v")
LOCK_WAIT_SECONDS = 5.0
TWO = 2


def _get(name: str) -> object:
    """Read one slot of rdflib's SPARQL processor module.

    Returns:
        Whatever the module holds under that name.

    """
    value: object = getattr(processor, name)
    return value


def _fn(name: str) -> Callable[[object, object, object], object]:
    """Read one function slot of rdflib's SPARQL processor module.

    Returns:
        The function under that name.

    """
    fn: Callable[[object, object, object], object] = getattr(processor, name)
    return fn


def _put(name: str, value: object) -> None:
    """Replace one slot of rdflib's SPARQL processor module."""
    setattr(processor, name, value)


def _graph() -> Graph:
    g = Graph()
    g.add((EX.a, EX.p, Literal("first")))
    g.add((EX.b, EX.p, Literal("second")))
    return g


def _values(g: Graph, this: URIRef) -> list[str]:
    result = g.query(QUERY, initBindings={"this": this})
    return [str(row[V]) for row in result.bindings]


def _prefixed(g: Graph, this: URIRef, prefixes: Mapping[str, Namespace]) -> list[str]:
    result = g.query(PREFIXED, initBindings={"this": this}, initNs=prefixes)
    return [str(row[V]) for row in result.bindings]


def _another_thread_can_enter_a_block() -> bool:
    """Say whether a second thread gets into the survey block, that is, the lock is free.

    Returns:
        True when the other thread entered the block within the wait.

    """
    done = threading.Event()

    def attempt() -> None:
        with cached_sparql_parse():
            done.set()

    worker = threading.Thread(target=attempt, daemon=True)
    worker.start()
    entered = done.wait(timeout=LOCK_WAIT_SECONDS)
    worker.join(timeout=LOCK_WAIT_SECONDS)
    return entered


def test_one_translated_query_answers_correctly_for_different_bindings() -> None:
    """One translated query answers correctly for different bindings."""
    g = _graph()
    with cached_sparql_parse():
        first = _values(g, EX.a)
        second = _values(g, EX.b)
        again = _values(g, EX.a)
    assert first == ["first"]
    assert second == ["second"]
    assert again == first


def test_the_text_is_translated_once_however_often_it_is_asked() -> None:
    """The text is translated once however often it is asked."""
    g = _graph()
    translated: list[str] = []
    original = _fn("translateQuery")

    def spy(tree: object, base: object = None, init_ns: object = None) -> object:
        translated.append(type(tree).__name__)
        return original(tree, base, init_ns)

    _put("translateQuery", spy)
    try:
        with cached_sparql_parse():
            for _ in range(5):
                _values(g, EX.a)
    finally:
        _put("translateQuery", original)
    assert len(translated) == 1


def test_the_originals_are_back_after_the_block() -> None:
    """The originals are back after the block."""
    before = _get("parseQuery"), _get("translateQuery")
    with cached_sparql_parse():
        assert _get("parseQuery") is not before[0]
    after = _get("parseQuery"), _get("translateQuery")
    assert after == before


def test_a_query_outside_the_block_parses_as_always() -> None:
    """A query outside the block parses as always."""
    assert _values(_graph(), EX.b) == ["second"]


def test_the_same_text_under_two_namespace_bindings_is_two_translations() -> None:
    """The same text under two namespace bindings is translated twice, each answering its own."""
    g = _graph()
    with cached_sparql_parse():
        bound = _prefixed(g, EX.a, {"ex": Namespace("urn:t:")})
        elsewhere = _prefixed(g, EX.a, {"ex": Namespace("urn:u:")})
        bound_again = _prefixed(g, EX.a, {"ex": Namespace("urn:t:")})
    assert bound == ["first"]
    assert elsewhere == []
    assert bound_again == bound


def test_a_non_dict_namespace_mapping_is_never_shared_between_bindings() -> None:
    """Two non-dict namespace mappings for one text each get their own translation."""
    g = _graph()
    translated: list[str] = []
    original = _fn("translateQuery")

    def spy(tree: object, base: object = None, init_ns: object = None) -> object:
        translated.append(type(tree).__name__)
        return original(tree, base, init_ns)

    here = MappingProxyType({"ex": Namespace("urn:t:")})
    elsewhere = MappingProxyType({"ex": Namespace("urn:u:")})
    _put("translateQuery", spy)
    try:
        with cached_sparql_parse():
            bound = _prefixed(g, EX.a, here)
            other = _prefixed(g, EX.a, elsewhere)
    finally:
        _put("translateQuery", original)
    assert bound == ["first"]
    assert other == []
    assert len(translated) == TWO


def test_a_non_dict_namespace_mapping_asked_twice_is_translated_twice() -> None:
    """A non-dict namespace mapping asked twice is translated twice: it goes without the cache."""
    g = _graph()
    translated: list[str] = []
    original = _fn("translateQuery")

    def spy(tree: object, base: object = None, init_ns: object = None) -> object:
        translated.append(type(tree).__name__)
        return original(tree, base, init_ns)

    here = MappingProxyType({"ex": Namespace("urn:t:")})
    _put("translateQuery", spy)
    try:
        with cached_sparql_parse():
            first = _prefixed(g, EX.a, here)
            again = _prefixed(g, EX.a, here)
    finally:
        _put("translateQuery", original)
    assert first == ["first"]
    assert again == first
    assert len(translated) == TWO


@pytest.mark.parametrize("slot", ["parseQuery", "translateQuery"])
def test_a_slot_that_is_not_callable_is_a_type_error_naming_it(slot: str) -> None:
    """A slot that is not callable is a TypeError naming it, and the lock is left free."""
    originals = _get("parseQuery"), _get("translateQuery")
    _put(slot, "not a function")
    before = _get("parseQuery"), _get("translateQuery")
    try:
        with pytest.raises(TypeError, match=slot) as caught, cached_sparql_parse():
            pass
        assert "parseQuery" in str(caught.value)
        assert "translateQuery" in str(caught.value)
        after = _get("parseQuery"), _get("translateQuery")
        assert after[0] is before[0]
        assert after[1] is before[1]
    finally:
        _put("parseQuery", originals[0])
        _put("translateQuery", originals[1])
    assert _another_thread_can_enter_a_block()
