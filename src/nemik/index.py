# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W412: one pass over a graph into plain dicts, read by the hot loops for one build.

A rebuild asked rdflib 3.3 M triple patterns (17 s of 27) for the same few facts per card:
its
state, what it enables, what waits for it. Inside `indexed()` the first asker of a graph builds
those maps once and every later asker reads them. Outside the scope nothing is cached, so a caller
that mutates a graph between questions never reads a stale answer; inside it, an entry is checked
against the graph's token and size, which catches the additions a build makes (assume_done
copies).

nemik:W1842, W1843, W1844: this module no longer imports collections.abc, contextlib or dataclasses,
nor nemik.adapter. The scope is a class with __enter__ and __exit__, the index a plain class, and
the few rdflib terms it asks for are built here from nemik.vocab's strings.

nemik:W2990: it no longer imports weakref. The scope holds no reference to a graph or an index
(nemik:W518: a strong one kept every copy a build made alive to the end of the scope, +140 MB at
the peak of a publish): the index is kept on the graph itself, in vars(g), with the scope's own
generation object and the graph's size. It dies with its graph, so a graph the build drops frees its
index at once (a scope-keyed dict kept it to the scope's exit: measured 2.39 MB per copy of 9000
triples). The price, said plainly: when the scope exits, a graph still alive keeps its stale index
until it is freed or asked again inside a later scope; outside a scope index() answers None and
reads nothing of it. That is one index for each live graph and never more: 7,325,280 bytes for the
fleet's merged graph (381,975 triples, 2026-12-17), which nemik-serve holds until its next rebuild.
tests/test_index_retention.py pins the limit (nemik:W2995).
"""

from __future__ import annotations

from rdflib import Namespace, URIRef
from rdflib.namespace import DCTERMS

from nemik._typing import TYPE_CHECKING
from nemik.cards import Card
from nemik.vocab import BASE, NEMIK_BASE, OSLC_BASE, OSLC_CM_BASE

if TYPE_CHECKING:
    from rdflib import Graph
    from rdflib.term import Node

    from nemik.blocks import AskRow
    from nemik.score import Weights


class _Terms(Namespace):
    """A Namespace that keeps each term once made (nemik:W411).

    rdflib builds a fresh URIRef on every `NEMIK.x`; the hot loops asked 1.48 M times in one rebuild
    (5.2 s of 36). The term lands in the instance dict, so the next lookup never reaches
    __getattr__.
    """

    def __getattr__(self, name: str) -> URIRef:
        term = super().__getattr__(name)
        setattr(self, name, term)
        return term


# nemik:W3263: the terms and addresses that a reader of the graph names. They stand here and not in
# nemik.adapter, whose hashlib, importlib.metadata and mikemol.pathsforward every module that took
# only these from it had to load. This module needs rdflib alone. The adapter offers them still.
OSLC_CM = _Terms(OSLC_CM_BASE)
OSLC = _Terms(OSLC_BASE)
NEMIK = _Terms(NEMIK_BASE)
OPERATOR = URIRef(f"{BASE}operator")


def workstream_uri(repo: str) -> URIRef:
    """Name a repo's workstream.

    Returns:
        The workstream's IRI.

    """
    return URIRef(f"{BASE}{repo}")


def waypoint_uri(repo: str, symbol: str) -> URIRef:
    """Name a card.

    Returns:
        The card's IRI under its repo's workstream.

    """
    return URIRef(f"{BASE}{repo}/{symbol}")


STATE = URIRef(OSLC_CM_BASE + "state")
ENABLES = URIRef(NEMIK_BASE + "enables")
WAITS_FOR = URIRef(NEMIK_BASE + "waitsFor")
TICKS_BLOCKED = URIRef(NEMIK_BASE + "ticksBlocked")
DONE = URIRef(NEMIK_BASE + "Done")
BLOCKED = URIRef(NEMIK_BASE + "Blocked")
KEPT = "_nemik_index"


def cards(g: Graph) -> dict[str, Card]:
    """Read every card in `g` into plain data, by cite: the card layer's one use of rdflib.

    nemik:W518: inside one build's `indexed()` scope it is read once per graph and shared (the
    dict is copied), where health and critical each asked for it again. nemik:W2602: it lives here,
    not in nemik.cards, so that the record module compiles under Codon.

    Returns:
        The cards by cite; inside a scope, a copy of the shared read.

    """
    ix = index(g)
    if ix is None:
        return _read(g)
    if ix.cards is None:
        ix.cards = _read(g)
    return dict(ix.cards)


def _read(g: Graph) -> dict[str, Card]:
    nodes = set(g.subjects(STATE, None))
    out: dict[str, Card] = {}
    for n in nodes:
        state = str(g.value(n, STATE) or "").rsplit("#", 1)[-1].lower()
        card = Card(
            cite=ref_of(n),
            state=state,
            title=str(g.value(n, DCTERMS.title) or ""),
            waits_for=sorted(ref_of(o) for o in g.objects(n, WAITS_FOR) if o in nodes),
            enabled_by=sorted(ref_of(s) for s in g.subjects(ENABLES, n) if s in nodes),
        )
        card.set_ticks(int(str(g.value(n, TICKS_BLOCKED) or 0)))
        out[card.cite] = card
    return dict(sorted(out.items()))


class Index:
    """The facts per card that the hot loops ask for."""

    state: dict[Node, set[Node]]
    enables: dict[Node, set[Node]]
    waited_by: dict[Node, set[Node]]
    # a whole-graph answer asked more than once per build (once per repo's health)
    operator_asks: list[AskRow] | None
    # nemik:W518: every card as plain data, read from the graph once (health and critical asked
    # for it 31 times in one build, 10 s of a warm publish)
    cards: dict[str, Card] | None

    def __init__(self) -> None:
        """Start with no facts, no operator asks and no cards read."""
        self.state = {}
        self.enables = {}
        self.waited_by = {}
        self.operator_asks = None
        self.cards = None

    def successors(self, node: Node) -> set[Node]:
        """Find the cards that wait on this one.

        Returns:
            The cards it enables and the cards blocked on it.

        """
        return self.enables.get(node, set()) | self.waited_by.get(node, set())

    def open(self, node: Node) -> bool:
        """Judge whether a card is open.

        Returns:
            True when the card has a state and is not done.

        """
        s = self.state.get(node, set())
        return bool(s) and DONE not in s

    def has_state(self, node: Node, state: Node) -> bool:
        """Judge whether a card is in a state.

        Returns:
            True when the card carries the state.

        """
        return state in self.state.get(node, ())


class Generation:
    """One outermost `indexed()` block: it has no fields, since only which one it is matters."""


_SCOPE: list[Generation | None] = [None]


class Scope:
    """Keep each graph's index for the duration of a block (one build): `with indexed():`."""

    outer: Generation | None

    def __init__(self) -> None:
        """Start with no enclosing scope remembered."""
        self.outer = None

    def __enter__(self) -> None:
        """Open the scope, or join the one already open."""
        self.outer = _SCOPE[0]
        _SCOPE[0] = Generation() if self.outer is None else self.outer

    def __exit__(self, kind: object, error: object, trace: object) -> None:
        """Close the scope, restoring the enclosing one (or none)."""
        _SCOPE[0] = self.outer


indexed = Scope


class Kept:
    """What a graph carries: the scope it was indexed in, its size then, and the index."""

    scope: Generation
    size: int
    index: Index

    def __init__(self, scope: Generation, size: int, index: Index) -> None:
        """Hold the scope generation, the graph's size and its index."""
        self.scope = scope
        self.size = size
        self.index = index


def index(g: Graph) -> Index | None:
    """Give the graph's index inside `indexed()`, else None (the caller asks the graph).

    Returns:
        The graph's index inside an `indexed()` scope, built on first use and built
        again when the graph's size changed or a later scope asks; None outside a scope.

    """
    scope = _SCOPE[0]
    if scope is None:
        return None
    # rdflib's own instance dict, so its values are anything: only a Kept is read out of it
    attrs: dict[str, object] = vars(g)
    hit = attrs.get(KEPT)
    if isinstance(hit, Kept) and hit.scope is scope and hit.size == len(g):
        return hit.index
    ix = Index()
    for s, o in g.subject_objects(STATE):
        ix.state.setdefault(s, set()).add(o)
    for s, o in g.subject_objects(ENABLES):
        ix.enables.setdefault(s, set()).add(o)
    for s, o in g.subject_objects(WAITS_FOR):
        ix.waited_by.setdefault(o, set()).add(s)
    attrs[KEPT] = Kept(scope, len(g), ix)
    return ix


def repo_of(node: Node) -> str:
    """Name the workstream a waypoint belongs to.

    Returns:
        The repo segment of the node's IRI.

    """
    return str(node).removeprefix(BASE).partition("/")[0]


def successors(g: Graph, node: Node) -> set[Node]:
    """Give what this waypoint moves: what it `enables`, and every waypoint that `waitsFor` it.

    Returns:
        The waypoints it enables and those that wait for it.

    """
    ix = index(g)
    if ix is not None:
        return ix.successors(node)
    return set(g.objects(node, ENABLES)) | set(g.subjects(WAITS_FOR, node))


def downstream_weight(g: Graph, node: Node, weights: Weights) -> int:
    """Sum of weights over the transitive downstream closure of `node`, each waypoint counted once.

    ⚑ A `done` waypoint contributes nothing and is not traversed through: finished work is not
    waiting on anything. A cycle terminates on the visited set; `node` itself never counts.

    Returns:
        The total weight: `local` for each successor in the node's repo,
        `peer_blocked` for a blocked one elsewhere, else `peer`.

    """
    origin = repo_of(node)
    seen: set[Node] = {node}
    stack = [node]
    total = 0
    while stack:
        for nxt in successors(g, stack.pop()):
            if nxt in seen or (nxt, STATE, DONE) in g:
                continue
            seen.add(nxt)
            stack.append(nxt)
            if repo_of(nxt) == origin:
                total += weights.local
            elif (nxt, STATE, BLOCKED) in g:
                total += weights.peer_blocked
            else:
                total += weights.peer
    return total


def open_card(g: Graph, n: Node) -> bool:
    """Say whether a card is not done.

    Returns:
        True when the card has a state and it is not Done.

    """
    ix = index(g)
    if ix is not None:
        return ix.open(n)
    return (n, STATE, DONE) not in g and (n, STATE, None) in g


def ref_of(node: Node) -> str:
    """Name a card node by its citation.

    Returns:
        The card as `<repo>:W<n>`.

    """
    r, _, sym = str(node).removeprefix(BASE).partition("/")
    return f"{r}:{sym}"
