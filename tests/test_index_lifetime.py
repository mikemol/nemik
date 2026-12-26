# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W518: an index lives and dies with its graph, and the scope holds neither."""

from __future__ import annotations

import gc
import weakref

from rdflib import Graph

from nemik.adapter import NEMIK, OSLC_CM, waypoint_uri
from nemik.index import index, indexed

COPIES = 3


def _graph() -> Graph:
    g = Graph()
    g.add((waypoint_uri("r", "W1"), OSLC_CM.state, NEMIK.Ready))
    return g


def test_a_graph_is_freed_while_the_scope_is_open() -> None:
    """A graph the build drops is freed before the scope closes (W518: +140 MB at the peak)."""
    with indexed():
        g = _graph()
        assert index(g) is not None
        ref = weakref.ref(g)
        del g
        gc.collect()
        assert ref() is None


def test_freeing_one_graph_of_three_frees_exactly_its_index() -> None:
    """Free one of three graphs inside the scope: one index freed, two live; free all: none."""
    graphs = [_graph() for _ in range(COPIES)]
    with indexed():
        refs = []
        for g in graphs:
            ix = index(g)
            assert ix is not None
            refs.append(weakref.ref(ix))
        del ix, g
        gc.collect()
        assert [r() is not None for r in refs] == [True, True, True]
        del graphs[0]
        gc.collect()
        assert [r() is not None for r in refs] == [False, True, True]
        graphs.clear()
        gc.collect()
        assert [r() is not None for r in refs] == [False, False, False]


def test_a_graph_asked_again_in_one_scope_reads_the_same_index() -> None:
    """Inside one scope a graph's index is built once and read again."""
    g = _graph()
    with indexed():
        assert index(g) is index(g)


def test_a_later_scope_does_not_read_an_earlier_scopes_index() -> None:
    """A graph kept across two scopes is indexed afresh in the second (a stale index misses)."""
    g = _graph()
    with indexed():
        first = index(g)
    with indexed():
        second = index(g)
    assert first is not None
    assert second is not None
    assert second is not first
    assert index(g) is None
