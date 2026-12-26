# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2995: the stated limit of the graph-held index, pinned: one per live graph, none after."""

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


def test_a_live_graph_keeps_exactly_its_own_index_after_the_scope_exits() -> None:
    """The limit: a graph alive past the scope holds its one index, and the indexes are distinct."""
    graphs = [_graph() for _ in range(COPIES)]
    with indexed():
        refs = []
        for g in graphs:
            ix = index(g)
            assert ix is not None
            refs.append(weakref.ref(ix))
        del ix, g
    gc.collect()
    live = [r() for r in refs]
    assert all(x is not None for x in live)
    assert len({id(x) for x in live}) == COPIES


def test_the_index_dies_with_its_graph_after_the_scope_exits() -> None:
    """Zero after the graph dies: nothing but the graph holds the index once the scope is gone."""
    g = _graph()
    with indexed():
        ix = index(g)
        assert ix is not None
        ref = weakref.ref(ix)
        del ix
    gc.collect()
    assert ref() is not None
    del g
    gc.collect()
    assert ref() is None


def test_a_stale_index_is_not_visible_to_a_later_scope_or_outside() -> None:
    """The stale index kept on a live graph is never served: outside a scope index() is None."""
    g = _graph()
    with indexed():
        assert index(g) is not None
    assert index(g) is None
    with indexed():
        assert index(g) is not None
