# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Cross-repo downstream weight for ranking a queue's ready items (nemik:W34).

mtools' own ordering (mtools:W51 `model.leverage`) counts one queue's immediate edges. This module
adds the layer only nemik can see: the transitive closure across every workstream, with each
downstream waypoint weighted by `data/rank-weights.toml`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import NamedTuple, TypedDict

from mikemol.frontier.walk import frontier as walk
from mikemol.procrun.proc import capture
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, PROV

from nemik import tiers
from nemik._typing import TYPE_CHECKING
from nemik.adapter import BASE, NEMIK, OSLC_CM, workstream_uri
from nemik.check import survey
from nemik.critical import assume_done
from nemik.exact import Rat
from nemik.index import downstream_weight, open_card, ref_of, repo_of, successors
from nemik.pacecli import behind_files, pace_exit
from nemik.packaged import files
from nemik.queuefiles import QUEUE, default_root, workstream_files
from nemik.realize import residue_gaps
from nemik.roundcli import NO_LANDINGS, show_round, write_round_file
from nemik.rounddigest import inside, queue_digest, remember, unchanged
from nemik.salience import (
    AuditOptions,
    ask_effect,
    audit,
    load_gate_weights,
    load_wait_weight,
    salience_of,
    show,
)
from nemik.say import say
from nemik.score import (
    Weights,
    band,
    load_bands,
    load_guarantees,
    load_weights,
    tagged_band,
)
from nemik.shims.work_cli import slot_labels
from nemik.spawn import private_directory, temp_root
from nemik.stackable import manifest
from nemik.tomlreader import loads as loads_toml

if TYPE_CHECKING:
    from typing import NotRequired

    from rdflib.term import Node

    from nemik.score import Bands, Guarantees


# nemik:W600: `tier` is the repo's burn-down tier (rank-weights.toml [tiers]), higher for a more
# urgent repo. One value per repo: in a per-repo ranking it ties every row and changes nothing, and
# in the fleet pool it orders the repos. It is a tier of the composition only when [order] names it.
# nemik:W2039: `gate` is 1 for a card in a band bands.toml lists under `gate` (a gate repair),
# else 0: a first tier of its own, so within a repo such a card outranks every other whatever the
# weights and the band step. The fleet pool still puts the repo's burn-down tier ahead of it
# (rounds are per repo).
OBJECTIVES = ("operator", "band", "weight", "tier", "gate")


def _parsed(value: float) -> Rat:
    """Hold a weight that was loaded as a float at that float's own value (nemik:W1884).

    Returns:
        the value as a Rat.

    """
    numerator, denominator = value.as_integer_ratio()
    return Rat(numerator, denominator)


def load_tiers(text: str | None = None) -> dict[str, str]:
    """Read each repo's tier from rank-weights.toml (nemik:W600).

    Args:
        text: The rank-weights TOML, or None for the one that ships with the package.

    Returns:
        The tier name by repo; empty when the table is absent.

    """
    if text is None:
        text = (
            files("nemik.data")
            .joinpath("rank-weights.toml")
            .read_text(encoding="utf-8")
        )
    document: dict[str, object] = loads_toml(text)
    return tiers.parse(document)


TIERS = load_tiers()


WEIGHT_MODELS = ("flow", "downstream")


class Composition:
    """How the objectives compose into one order: tiers, scalarization and weight model."""

    tiers: tuple[tuple[str, ...], ...]
    scalarize: dict[str, float]
    weight_model: str

    def __init__(
        self,
        tiers: tuple[tuple[str, ...], ...],
        scalarize: dict[str, float],
        weight_model: str = "downstream",
    ) -> None:
        """Hold the tiers, the weight of each objective in a tier, and the weight model."""
        self.tiers = tiers
        self.scalarize = scalarize
        self.weight_model = weight_model


def load_composition(text: str | None = None) -> Composition:
    """Read [order] from the weights file (nemik:W132); `text` overrides it (for tests).

    `weight` names the model behind the `weight` objective (nemik:W241): `flow`, the per-source
    nodal current-flow salience (nemik.flow, audited in W240), or `downstream`, the old transitive
    sum. A text that names neither keeps the old sum, so a caller that predates the switch is
    unchanged; the packaged file declares `flow`.

    Returns:
        The tiers of objectives, the scalarize weights and the weight model.

    Raises:
        ValueError: the [order] table names an objective nemik does not know, or a weight model
            outside WEIGHT_MODELS.

    """
    if text is None:
        text = files("nemik.data").joinpath("rank-weights.toml").read_text()
    document: dict[str, object] = loads_toml(text)
    o = _toml_table(document.get("order"))
    raw_tiers = o.get("tiers", [["weight"]])
    rows: list[object] = raw_tiers if isinstance(raw_tiers, list) else []
    tiers = tuple(_names(t) for t in rows)
    unknown = {x for t in tiers for x in t} - set(OBJECTIVES)
    if unknown:
        msg = f"rank-weights.toml [order]: unknown objectives {sorted(unknown)}"
        raise ValueError(msg)
    model = str(o.get("weight", "downstream"))
    if model not in WEIGHT_MODELS:
        msg = f"rank-weights.toml [order]: weight must be one of {WEIGHT_MODELS}"
        raise ValueError(msg)
    scalarize = _toml_table(o.get("scalarize"))
    return Composition(tiers, {k: float(str(v)) for k, v in scalarize.items()}, model)


def _names(value: object) -> tuple[str, ...]:
    """Read one tier of objectives as the names it holds (nemik:W1657).

    Returns:
        The elements of a list as text, the characters of a string (so a tier written as a bare
        string fails the unknown-objective check as before), and nothing for any other value.

    """
    if isinstance(value, list):
        items: list[object] = value
        return tuple(str(x) for x in items)
    return tuple(value) if isinstance(value, str) else ()


def _toml_table(value: object) -> dict[str, object]:
    """Read a TOML value as a table, or as an empty one when it is anything else (nemik:W1253).

    Returns:
        The table's entries, keyed by string, or {} when the value is not a table.

    """
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


class FruitRow(TypedDict):
    """The one virtual row `fruit` makes of a repo's low-hanging fruit."""

    symbol: str
    title: str
    members: list[str]
    class_weight: int


# nemik:W3100: a key that may be absent is NotRequired, not `total=False` on the class: the pinned
# Codon cannot parse a class keyword argument.
class RankRow(TypedDict):
    """One ranked card: its identity, its objectives and where the order put it."""

    symbol: NotRequired[str]
    title: NotRequired[str]
    state: NotRequired[str]
    manifest: NotRequired[list[str]]
    operator: NotRequired[int]
    tier: NotRequired[int]
    gate: NotRequired[int]
    band: NotRequired[int]
    band_name: NotRequired[str]
    band_why: NotRequired[str]
    weight: NotRequired[int | Rat]
    downstream: NotRequired[int]
    salience: NotRequired[float | None]
    key: NotRequired[tuple[object, ...]]
    fruit: NotRequired[FruitRow]
    repo: NotRequired[str]
    cite: NotRequired[str]


def _objective(row: RankRow, name: str) -> Rat:
    """Read one objective of a row as an exact number, so every pair compares.

    Returns:
        The objective's value.

    """
    value = _stored(row, name)
    return value if isinstance(value, Rat) else Rat(value)


def _stored(row: RankRow, name: str) -> int | Rat:
    """Read one objective of a row by its name.

    Returns:
        The objective's value as the row holds it.

    """
    if name == "operator":
        return row["operator"]
    if name == "tier":
        return row["tier"]
    if name == "gate":
        return row.get("gate", 0)
    if name == "band":
        return row["band"]
    return row["weight"]


def _compare(a: RankRow, b: RankRow, name: str) -> int:
    """Order two rows on one objective, leaving a pair of ints as ints (nemik:W2800).

    This runs for every pair of ready cards in the fleet, so a rational is built only when one of
    the two values is already rational.

    Returns:
        1 when `a` has the larger value, -1 when `b` has, 0 when they are equal.

    """
    x, y = _stored(a, name), _stored(b, name)
    if isinstance(x, int) and isinstance(y, int):
        return int(x > y) - int(x < y)
    left, right = _objective(a, name), _objective(b, name)
    return int(left > right) - int(left < right)


def _dominates(a: RankRow, b: RankRow, objs: tuple[str, ...]) -> bool:
    better = False
    for name in objs:
        sign = _compare(a, b, name)
        if sign < 0:
            return False
        better = better or sign > 0
    return better


def compose(rows: list[RankRow], comp: Composition) -> list[RankRow]:
    """Order rows by the declared composition; each row gets `key` (equal keys are true ties).

    Across tiers: lexicographic. Within a tier: Pareto fronts (non-dominated sorting), then the
    tier's weighted sum inside a front, then the next tier on what is still tied. The sum is exact
    (`Rat`): an exact flow salience must not lose a near-tie to a float (nemik:W241).

    Returns:
        The rows in the declared order, each with its `key` set.

    """

    def go(
        items: list[RankRow],
        tiers: tuple[tuple[str, ...], ...],
        prefix: tuple[object, ...],
    ) -> list[RankRow]:
        if not tiers:
            for r in items:
                r["key"] = prefix
            return sorted(items, key=_symbol_number)
        objs, rest, out = tiers[0], tiers[1:], []
        remaining, front_no = list(items), 0
        while remaining:
            front = [
                a
                for a in remaining
                if not any(_dominates(b, a, objs) for b in remaining)
            ]
            remaining = [a for a in remaining if a not in front]
            scal = {
                id(a): sum(
                    (
                        _parsed(comp.scalarize.get(o, 1.0)) * _objective(a, o)
                        for o in objs
                    ),
                    Rat(),
                )
                for a in front
            }
            for v in sorted({scal[id(a)] for a in front}, reverse=True):
                out += go(
                    [a for a in front if scal[id(a)] == v],
                    rest,
                    (*prefix, front_no, Rat() - v),
                )
            front_no += 1
        return out

    return go(list(rows), comp.tiers, ())


def gate_chain(g: Graph, bands: Bands) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """Name the open cards a gate-repair card waits on, with the repairs they are on the chain of.

    A gate repair that waits behind the work the gate carries cannot land (nemik:W2039), and
    neither can one that waits behind a card ranked below the gate tier: the cards on its
    blocked_on chain take the gate band by a declared rule, not by a tag each owner must
    remember. The gate tags are the ones bands.toml's [tag] table maps to a gate band. Each card
    keeps the refs of EVERY root it is reached from, so an audit sees the path (nemik:W2212).

    Returns:
        (`repo:W<n>`, root refs) for every open card reached from an open gate-repair card by
        waitsFor, sorted; the gate-repair cards themselves are not in it.

    """
    gate_tags = {tag for band_name, tag in bands.tags if band_name in bands.gate}
    roots = {
        n
        for tag in gate_tags
        for n in g.subjects(NEMIK.touches, Literal(tag))
        if open_card(g, n)
    }
    reached: dict[str, set[str]] = {}
    for root in roots:
        seen: set[Node] = set()
        todo = [root]
        while todo:
            for target in g.objects(todo.pop(), NEMIK.waitsFor):
                if target not in seen and target not in roots and open_card(g, target):
                    seen.add(target)
                    todo.append(target)
        for n in seen:
            reached.setdefault(ref_of(n), set()).add(ref_of(root))
    return tuple(sorted((ref, tuple(sorted(r))) for ref, r in reached.items()))


def placed(g: Graph, n: Node, bands: Bands) -> tuple[str, str]:
    """Give the band of a card and why: its vector, its owner's tag, or the gate chain it is on.

    Returns:
        (band, why); a card on the chain of a gate-repair card takes the first gate band, and its
        why names the repair card(s), e.g. "on the chain of mtools:W2544 (gate-repair)".

    """
    b, why = band(str(g.value(n, NEMIK.vector) or "") or None, bands)
    touches = {str(t) for t in g.objects(n, NEMIK.touches)}
    b, why = tagged_band(b, why, touches, bands.behind, bands.tags)
    roots = dict(bands.chain).get(ref_of(n))
    if roots and bands.gate:
        name = bands.gate[0]
        return name, f"on the chain of {', '.join(roots)} ({name})"
    return b, why


def objectives(
    g: Graph,
    n: Node,
    weights: Weights,
    bands: Bands,
    salience: dict[str, Rat] | None = None,
) -> RankRow:
    """One ready card's objectives.

    `salience` (nemik.salience, the flow model) replaces the `weight` objective when given; the old
    transitive sum stays in `downstream` either way (nemik:W241). `bands.behind` holds the
    `file:<ratchet>` tags of the ratchets the card's repo is behind on, whose paydown cards take
    the velocity band (nemik:W993).

    Returns:
        The card's operator, tier, band (with its name and why), weight, downstream
        and salience values.

    """
    cause = str(g.value(n, PROV.wasInformedBy) or "").strip().lower()
    b, why = placed(g, n, bands)
    down = downstream_weight(g, n, weights)
    return {
        "operator": int(cause == "operator" or cause.startswith("operator:")),
        "tier": -tiers.rank(TIERS.get(repo_of(n), tiers.UNLISTED)),
        "gate": int(b in bands.gate),
        "band": -bands.rank(b),
        "band_name": b,
        "band_why": why,
        "weight": down if salience is None else salience.get(ref_of(n), 0),
        "downstream": down,
        "salience": None if salience is None else float(salience.get(ref_of(n), 0)),
    }


def _symbol_number(row: RankRow) -> int:
    """Give a ranked row's card number, for ordering rows by card.

    Returns:
        The integer after the W of the row's symbol.

    """
    return int(row["symbol"].lstrip("W"))


def _goal_order(row: GoalRow) -> tuple[int, int]:
    """Order goal rows by weight, heaviest first, then by card number.

    Returns:
        The sort key.

    """
    return (-row["weight"], int(row["goal"].lstrip("W")))


def _downstream_order(row: RankRow) -> tuple[int, int]:
    """Order ranked rows by downstream weight, heaviest first, then by card number.

    Returns:
        The sort key.

    """
    return (-row["downstream"], int(row["symbol"].lstrip("W")))


def _pair_order(pair: tuple[str, str, str, list[str]]) -> tuple[int, int, str]:
    """Order policy pairs by the two card numbers, then the class.

    Returns:
        The sort key.

    """
    return (int(pair[0].lstrip("W")), int(pair[1].lstrip("W")), pair[2])


def names_own_card(n: Node, blocker: str) -> bool:
    """Say whether a blocker names a card of the waiting card's own repo.

    Args:
        n: The waiting card.
        blocker: One entry of its blocked_on.

    Returns:
        True for `W5`, and for `nemik:W5` on a card of nemik.

    """
    name = blocker.strip().removeprefix(f"{repo_of(n)}:")
    return re.fullmatch(r"W\d+", name) is not None


def frontier(g: Graph, goal: Node) -> tuple[set[Node], set[str]]:
    """(dG, ddG) for a goal (nemik:W71, W73).

    dG: the open leaves under `goal` within its repo, found by walking back through what enables
    it and what it waits on. A leaf is an open waypoint that nothing open in the repo feeds. The
    goal is its own frontier when nothing feeds it.
    ddG: what those leaves wait on from outside the repo. That is each leaf's blocked_on entries
    that are not local symbols, plus open enablers from another repo. The path to `goal` is clear
    exactly when ddG is empty: every remaining obstacle is work this repo can do itself.

    nemik:W483: which of the walked cards are leaves is decided by the fleet's shared walker
    (mikemol.frontier.walk, mtools:W1127) with `realized` = the stored state is done, over the
    goal's local cone as plain nodes and edges (a feeder must be realized before what it feeds).

    Returns:
        The leaves dG, and ddG: what they wait on from outside the repo.

    """
    repo = repo_of(goal)
    seen, stack, outside = {goal}, [goal], set()
    nodes, edges = {goal}, set()
    while stack:
        n = stack.pop()
        feeders = set(g.subjects(NEMIK.enables, n)) | {
            t
            for t in g.objects(n, NEMIK.waitsFor)
            if str(t).startswith(BASE) and "/" in str(t)[len(BASE) :]
        }
        for f in feeders:
            if repo_of(f) != repo:
                if open_card(g, f):
                    outside.add(ref_of(f))
                continue
            if (f, OSLC_CM.state, None) in g:  # a card, open or done
                nodes.add(f)
                edges.add((str(f), str(n)))
            if open_card(g, f) and f not in seen:
                seen.add(f)
                stack.append(f)
    verdict = walk(
        sorted(str(x) for x in nodes),
        sorted(edges),
        lambda s: (URIRef(s), OSLC_CM.state, NEMIK.Done) in g,
    )
    leaves: set[Node] = {URIRef(s) for s in verdict.ready}
    for n in leaves:
        for lit in g.objects(n, NEMIK.blockedOn):
            if not names_own_card(n, str(lit)):
                outside.add(str(lit))
    return leaves, outside


class GoalRow(TypedDict):
    """One goal of a repo, as `goals` gives it."""

    goal: str
    title: str
    weight: int
    frontier: list[str]
    on_deck: str | None
    outside: list[str]
    clear: bool


def goals(g: Graph, repo: str, weights: Weights) -> list[GoalRow]:
    """nemik:W79 (first half of W71): `repo`'s goals, heaviest cross-repo weight first.

    A goal G is an open waypoint that nothing open in its own repo is waiting to follow: its
    purpose lies outside the repo, or it is an end in itself. For each goal: its frontier dG, the
    on-deck leaf (the heaviest ready leaf), and ddG, what the leaves wait on from outside. The path
    to G is clear exactly when ddG is empty.

    Returns:
        One row per goal (symbol, title, weight, frontier, on-deck leaf, outside
        waits and whether the path is clear), heaviest first.

    """
    ws = workstream_uri(repo)
    out: list[GoalRow] = []
    for n in g.subjects(NEMIK.workstream, ws):
        if not open_card(g, n):
            continue
        if any(repo_of(s) == repo and open_card(g, s) for s in successors(g, n)):
            continue
        leaves, outside = frontier(g, n)

        def ready_key(x: Node) -> tuple[int, str]:
            return (-downstream_weight(g, x, weights), str(g.value(x, NEMIK.symbol)))

        ready = sorted(
            (x for x in leaves if (x, OSLC_CM.state, NEMIK.Ready) in g), key=ready_key
        )
        out.append(
            {
                "goal": str(g.value(n, NEMIK.symbol)),
                "title": str(g.value(n, DCTERMS.title) or ""),
                "weight": downstream_weight(g, n, weights),
                "frontier": sorted(ref_of(x) for x in leaves),
                "on_deck": ref_of(ready[0]) if ready else None,
                "outside": sorted(outside),
                "clear": not outside,
            }
        )
    return sorted(out, key=_goal_order)


def children(g: Graph, n: Node) -> set[Node]:
    """List the open waypoints in n's repo that feed it directly (enable it, or it waits for them).

    Returns:
        The open waypoints in the repo that enable `n` or that it waits for.

    """
    feeders = set(g.subjects(NEMIK.enables, n)) | set(g.objects(n, NEMIK.waitsFor))
    return {f for f in feeders if repo_of(f) == repo_of(n) and open_card(g, f)}


def stuck(g: Graph, c: Node) -> bool:
    """Say whether an open card cannot move without someone else (nemik:W2574).

    Returns:
        True when `c` is blocked on a human, or on anything but a card of its own repo (a card of
        another repo, an outside condition).

    """
    if str(g.value(c, NEMIK.blockedKind) or "") == "human":
        return True
    return any(not names_own_card(c, str(lit)) for lit in g.objects(c, NEMIK.blockedOn))


def is_umbrella(g: Graph, n: Node) -> bool:
    """Find a ready item with open work under it (nemik:W74): its frontier is not itself.

    nemik:W2574: an item whose open children are all stuck has no work under it that anyone here
    can do, so it ranks as itself, and `stuck_umbrellas` names it.

    Returns:
        True when the frontier of `n` is anything but `n` itself and some child is not stuck.

    """
    kids = children(g, n)
    if kids and all(stuck(g, c) for c in kids):
        return False
    return frontier(g, n)[0] != {n}


def stuck_umbrellas(g: Graph, repo: str) -> list[tuple[Node, list[Node]]]:
    """Find a repo's ready items whose open children are all stuck (nemik:W2574).

    Returns:
        Each such item with its children, items in symbol order.

    """
    ws = workstream_uri(repo)
    found: list[tuple[Node, list[Node]]] = []
    for n in sorted(g.subjects(NEMIK.workstream, ws), key=str):
        kids = children(g, n)
        if (
            (n, OSLC_CM.state, NEMIK.Ready) in g
            and kids
            and all(stuck(g, c) for c in kids)
        ):
            found.append((n, sorted(kids, key=str)))
    return found


def umbrellas(g: Graph, repo: str) -> list[Node]:
    """Find a repo's umbrellas.

    Returns:
        The repo's ready items that have open work under them.

    """
    ws = workstream_uri(repo)
    return sorted(
        (
            n
            for n in g.subjects(NEMIK.workstream, ws)
            if (n, OSLC_CM.state, NEMIK.Ready) in g and is_umbrella(g, n)
        ),
        key=str,
    )


def _state_name(g: Graph, n: Node) -> str:
    """Name a waypoint's state without its namespace.

    Returns:
        The state's local name (`ready`, `blocked`, ...), or "" when the node has none.

    """
    return str(g.value(n, OSLC_CM.state) or "").rsplit("/", 1)[-1].rsplit("#", 1)[-1]


class NotRankedError(Exception):
    """A waypoint is not in `rank`'s list; the message says why (nemik:W2321)."""


def require_ranked(g: Graph, n: Node, options: RankOptions) -> None:
    """Return when `rank` lists the waypoint, and raise when it does not (nemik:W2321).

    It applies the tests `_rows` applies, so a reader of `--item` need not chase the weights: a card
    is listed when it is ready and is not an umbrella, or when it is being worked and that is asked.
    tests/test_rank_item.py checks this against `rank` for every card of a fixture.

    Raises:
        NotRankedError: the card is not listed. The message gives the reason, naming for an
            umbrella the open cards that feed it and the leaves ranked in its place.

    """
    if options.with_working and (n, OSLC_CM.state, NEMIK.Working) in g:
        return
    if (n, OSLC_CM.state, NEMIK.Ready) not in g:
        state = _state_name(g, n).lower() or "stateless"
        msg = f"it is {state}, and only ready cards are ranked"
        raise NotRankedError(msg)
    if is_umbrella(g, n):
        feeders = ", ".join(sorted(ref_of(x) for x in children(g, n)))
        leaves = ", ".join(sorted(ref_of(x) for x in frontier(g, n)[0]))
        msg = (
            "it is an umbrella, ready with open work under it, so not a frontier leaf: "
            f"{feeders} feed it, and the leaves ranked in its place are {leaves}"
        )
        raise NotRankedError(msg)


def _rows(
    g: Graph,
    repo: str,
    weights: Weights,
    comp: Composition | None,
    options: RankOptions,
) -> list[RankRow]:
    """`repo`'s ready leaves as objective rows, before any ordering (for `rank`, `rank_fleet`).

    `toward` (`repo:W<n>`, nemik:W316) ranks by the demand of that one milestone card alone.
    `with_working` (nemik:W1059) adds the cards in state working, each by its own salience: a
    round holds the work in progress, so a card being worked is never outside it for that.

    Umbrellas are left out: their open children are what can be worked (nemik:W74). One in state
    working is not, when the working are asked for: someone is on it, whatever is open under it, and
    leaving it out makes its landing read as off-round (nemik:W3142). When the
    composition declares `weight = "flow"` (nemik:W241), the `weight` objective is the flow model's
    exact salience for this repo, solved once for all its ready cards.

    Returns:
        One row per ready leaf (and per working card when asked): symbol, title,
        state, manifest and the objectives, with the fruit stand-in's weight and
        class set when it applies.

    """
    fruit_row, toward, with_working = options
    ws = workstream_uri(repo)
    ready = sorted(
        (
            n
            for n in g.subjects(NEMIK.workstream, ws)
            if (with_working and (n, OSLC_CM.state, NEMIK.Working) in g)
            or ((n, OSLC_CM.state, NEMIK.Ready) in g and not is_umbrella(g, n))
        ),
        key=str,
    )
    bands = load_bands().watching(frozenset(behind_files(repo)))
    bands = bands.chained(gate_chain(g, bands))
    flow = (comp or load_composition()).weight_model == "flow"
    salience = (
        salience_of(
            g,
            repo,
            weights,
            toward=toward,
        )
        if flow
        else None
    )
    rows: list[RankRow] = []
    for n in ready:
        row: RankRow = {
            "symbol": str(g.value(n, NEMIK.symbol)),
            "title": str(g.value(n, DCTERMS.title) or ""),
            # nemik:W1082: the round's width is the most cards that can stack, from their manifests
            "state": "working" if (n, OSLC_CM.state, NEMIK.Working) in g else "ready",
            "manifest": manifest(g, repo, str(g.value(n, NEMIK.symbol))),
        }
        row.update(objectives(g, n, weights, bands, salience))
        rows.append(row)
    # nemik:W178: the fruit class competes as one row. Its heaviest member stands in for it with
    # the class weight, so it is worked first exactly when the pile outweighs the deepest item.
    # While a fruit member is the working card, the class's slot is taken: no stand-in is promoted,
    # or the next member would inherit the class weight and read as DRIFT against the queue
    # (luthen-observability, 2026-10-02: W52 working, W56 suddenly "carries 13").
    # nemik:W2407: when the working cards are ranked too (a round), the class is formed over the
    # READY rows only and no working card can take its slot: a card's state must never reorder the
    # others (luthen-observability:W2894: W916 the stand-in for 259 cards came and went as W941
    # flipped, and the ready cards filling the round changed with it).
    ready_rows = [r for r in rows if r["state"] == "ready"]
    working = [
        n
        for n in g.subjects(NEMIK.workstream, ws)
        if (n, OSLC_CM.state, NEMIK.Working) in g
    ]
    fruit_busy = not with_working and any(
        downstream_weight(g, n, weights) == 0
        or (n, NEMIK.touches, Literal(FRUIT_TAG)) in g
        for n in working
    )
    if (
        fruit_row
        and not fruit_busy
        and (f := fruit(g, repo, ready_rows, weights))
        and len(f["members"]) > 1
    ):
        rep = min(
            (r for r in ready_rows if r["symbol"] in f["members"]),
            key=_downstream_order,
        )
        rep["weight"], rep["fruit"] = f["class_weight"], f
    return rows


def _printable(part: object) -> int | float:
    """Turn one part of a row's key into a number a reader can print.

    Returns:
        The part as an int, or as a float when it is an exact fraction.

    Raises:
        TypeError: the part is neither an int nor a fraction (a defect).

    """
    if isinstance(part, int):
        return part
    if isinstance(part, Rat):
        return float(part)
    msg = f"a rank key holds only ints and fractions, got {part!r}"
    raise TypeError(msg)


def _position(rows: list[RankRow], comp: Composition | None) -> list[RankRow]:
    """Order `rows` by the declared composition; write each row's `weight` and `key`.

    Returns:
        The rows in composed order: `weight` is the 1-based position, highest
        first, and `key` is printable.

    """
    out = compose(rows, comp or load_composition())
    # mtools sorts a queue by stored `weight` (--weights-from), so `weight` carries the COMPOSED
    # order: highest first, distinct unless two rows truly tie. The raw sum stays in `downstream`.
    keys = sorted({tuple(r["key"]) for r in out}, reverse=True)
    for r in out:
        r["weight"] = keys.index(tuple(r["key"])) + 1
        # The order was decided on exact values; the printed key is for reading (and JSON).
        r["key"] = tuple(_printable(x) for x in r["key"])
    return out


class RankOptions(NamedTuple):
    """What rank may be asked besides the graph: the fruit row, a milestone, the cards at work."""

    fruit_row: bool = True
    toward: str = ""
    with_working: bool = False


PLAIN_RANK = RankOptions()


def rank(
    g: Graph,
    repo: str,
    weights: Weights,
    comp: Composition | None = None,
    options: RankOptions = PLAIN_RANK,
) -> list[RankRow]:
    """Every ready leaf in `repo`, in the declared composed order (nemik:W132; lower symbol first).

    Umbrellas are left out: their open children are what can be worked (nemik:W74). With `toward`
    (a milestone `repo:W<n>`, nemik:W316) the order is by that card's demand alone. With
    `with_working` (nemik:W1059) the cards in progress are ranked among the ready ones.

    Returns:
        The ready leaves as rows in composed order, each with its `weight` position
        and `key`.

    """
    return _position(_rows(g, repo, weights, comp=comp, options=options), comp)


def fleet_repos(g: Graph) -> list[str]:
    """Every workstream with a ready waypoint, by directory name, sorted.

    Returns:
        The repo names, sorted.

    """
    return sorted({repo_of(n) for n in g.subjects(OSLC_CM.state, NEMIK.Ready)})


def _fleet_composition(comp: Composition | None) -> Composition:
    """Put the burn-down tier ahead of the declared composition, for the fleet pool (nemik:W600).

    Args:
        comp: The declared composition, or None for the packaged one.

    Returns:
        The same composition with the `tier` objective as its first tier, so a more urgent repo's
        cards come first. Inside a repo tier the gate comes first (nemik:W2039: a gate repair
        outranks every other card of its repo), and band and weight decide after it.

    """
    base = comp or load_composition()
    return Composition((("tier",), *base.tiers), base.scalarize, base.weight_model)


def rank_fleet(
    g: Graph, weights: Weights, comp: Composition | None = None
) -> list[RankRow]:
    """Every workstream's ready leaves in ONE composed order (nemik:W202).

    `rank` positions are per repo, so its `weight` and `key` cannot be compared across repos. Here
    every repo's rows (`_rows`, fruit stand-ins included) are pooled and composed once, so fronts,
    weighted sums and the resulting position are drawn from one pool. Each row carries its `repo`
    and its `cite` (`<repo>:W<n>`, the nemik skill's rule 1). Ties break by symbol number, then by
    repo name, so one graph always yields one order.

    Returns:
        Every repo's rows in one composed order, each with `repo` and `cite` added.

    """
    rows: list[RankRow] = []
    for repo in fleet_repos(g):
        for r in _rows(g, repo, weights, comp=comp, options=PLAIN_RANK):
            r["repo"], r["cite"] = repo, f"{repo}:{r['symbol']}"
            rows.append(r)
    return _position(rows, _fleet_composition(comp))


FRUIT_TAG = "fruit"


def fruit(
    g: Graph, repo: str, rows: list[RankRow], weights: Weights | None = None
) -> FruitRow | None:
    """nemik:W178: the low-hanging fruit of `repo` as ONE virtual row, weighed against the rest.

    Each member counts `local` (rank-weights.toml, the weight of one waypoint in this repo) for
    the attention it costs, plus what it moves, so the class is in the same units as downstream.
    A member is a ranked ready leaf that moves nothing else (raw downstream 0) or that its repo tags
    `touches: fruit`. Each member carries the attention it costs to keep on the queue (1) plus what
    it moves; the class weighs their sum, so it outranks a deep item exactly when the pile does, and
    lightens as members land (operator 2026-10-01: no time box, the weightiest row wins).

    Returns:
        The FRUIT row (symbol, title, members and class_weight), or None when no
        member qualifies.

    """
    tagged = {
        str(g.value(n, NEMIK.symbol))
        for n in g.subjects(NEMIK.touches, Literal(FRUIT_TAG))
        if (n, NEMIK.workstream, workstream_uri(repo)) in g
    }
    members = [r for r in rows if r["downstream"] == 0 or r["symbol"] in tagged]
    if not members:
        return None
    return {
        "symbol": "FRUIT",
        "title": f"low-hanging fruit ({len(members)})",
        "members": [r["symbol"] for r in members],
        "class_weight": sum(
            (weights.local if weights else 1) + r["downstream"] for r in members
        ),
    }


def _write_round(g: Graph, landings: Path, round_file: Path, weights: Weights) -> None:
    """Write every repo's round to the round file, then stop (nemik:W1025)."""
    # nemik:W1059: a round holds the work in progress, so a repo with only that has one
    busy = {repo_of(n) for n in g.subjects(OSLC_CM.state, NEMIK.Working)}
    by_repo = {
        repo: [
            dict(r)
            for r in rank(g, repo, weights, options=RankOptions(with_working=True))
        ]
        for repo in sorted({*fleet_repos(g), *busy})
    }
    write_round_file(by_repo, landings, round_file)  # W1025


def _report_all(g: Graph, args: Options, weights: Weights) -> None:
    """Print every workstream's ready items in one cross-repo order."""
    fleet = rank_fleet(g, weights)
    if args.json:
        say(json.dumps(fleet, indent=2))
        return
    for entry in fleet:
        head = f"{entry['weight']:4} {entry['cite']:32} {entry['band_name']:11}"
        say(
            f"{head} op={entry['operator']} down={entry['downstream']:<4} "
            f"{str(entry['title'])[:60]}"
        )


CONTRIBUTORS = 3  # of a card's salience, told by --item


def _largest_first(part: tuple[str, Rat]) -> tuple[Rat, str]:
    return Rat() - part[1], part[0]


def salience_lines(g: Graph, card: str, weights: Weights) -> list[str]:
    """Say a card's salience and the cards whose demand makes the most of it (nemik:W2222).

    It is the solve that the ranking weighs a card by (`salience.salience_of`), on the cards that a
    worker can pick up now. So a blocked card absorbs nothing, and is told so.

    Args:
        g: The merged queue graph.
        card: The card, as `repo:W<n>`.
        weights: The class weights of rank-weights.toml.

    Returns:
        The lines: the salience, and then the largest contributors, or that there is none.

    """
    options = AuditOptions(workable=True)
    flow = audit(g, card.partition(":")[0], weights, options).flow
    parts = sorted(flow.fibre.get(card, {}).items(), key=_largest_first)
    if not parts:
        return [f"rank: {card} salience 0: no waiting card's demand reaches it"]
    more = len(parts) - CONTRIBUTORS
    return [
        f"rank: {card} salience {show(flow.salience.get(card, Rat()))}, from {len(parts)} card(s)",
        *[
            f"rank:   {show(part)} from {'its own demand' if source == card else source}"
            for source, part in parts[:CONTRIBUTORS]
        ],
        *([f"rank:   and {more} more"] if more > 0 else []),
    ]


def _report_item(g: Graph, args: Options) -> None:
    """Print the band and the salience of one waypoint, whatever its status.

    Raises:
        SystemExit: with code 2, when the card is not a waypoint of any workstream.

    """
    repo_, _, sym = args.item.partition(":")
    n = URIRef(f"{BASE}{repo_}/{sym}")
    if (n, NEMIK.symbol, None) not in g:
        say(f"rank: {args.item} is not a waypoint in any workstream")
        raise SystemExit(2)
    vec = str(g.value(n, NEMIK.vector) or "") or None
    # nemik:W2658: the same bands `_rows` ranks with, so a paydown card reports velocity here too.
    bands = load_bands().watching(frozenset(behind_files(repo_)))
    b, why = placed(g, n, bands.chained(gate_chain(g, bands)))
    say(f"{args.item}  {_state_name(g, n)}  {b}  ({why})  {vec or 'no vector'}")
    # nemik:W2321: the band says where a card would sit; whether it is in the list at all is a
    # separate question, so a reader does not chase the weights for a card the list leaves out.
    try:
        require_ranked(g, n, PLAIN_RANK)
    except NotRankedError as gone:
        say(f"rank: {args.item} is not in the ranked list: {gone}")
    else:
        say(f"rank: {args.item} is in the ranked list")
    for line in salience_lines(g, args.item, load_weights()):
        say(line)


def _report_check(g: Graph, args: Options, weights: Weights) -> None:
    """Print the drift, inversion and policy findings, then exit 1 if there was any.

    Raises:
        SystemExit: with code 1 when any finding was printed, else 0.

    """
    failed = False
    for u in umbrellas(g, args.repo):
        # nemik:W112: DECOMPOSE puts the DIRECT open children in blocked_on; the frontier is the
        # transitive leaves beneath them (paperkit read the leaves as children and found 2 of 5
        # "wrong": W59 <- W60 <- W132, W78 listed W132, W78, not W60).
        say(
            f"rank: UMBRELLA {ref_of(u)} is ready with open work under it: "
            f"children {', '.join(sorted(ref_of(x) for x in children(g, u)))}; "
            f"leaves {', '.join(sorted(ref_of(x) for x in frontier(g, u)[0]))}"
        )
        failed = True
    for u, kids in stuck_umbrellas(g, args.repo):
        say(
            f"rank: STUCK {ref_of(u)} is ready but every open child is blocked on a human "
            f"or on another repo: {', '.join(ref_of(x) for x in kids)}"
        )
        failed = True
    rows = rank(g, args.repo, weights)
    if d := drift(g, args.repo, weights, rows):
        nxt, top = d
        say(
            f"rank: DRIFT {args.repo}: next is {nxt['symbol']} ({nxt['weight']}) "
            f"but {top['symbol']} carries {top['weight']}"
        )
        failed = True
    # nemik:W133: the declared guarantees (bands.toml), each naming the rule and the pair.

    bands = load_bands()
    guar = load_guarantees(bands=bands)
    if inv := inversion(g, args.repo, rows, bands, guar):
        nxt, top = inv
        say(
            f"rank: INVERSION {args.repo}: next is {nxt['symbol']} ({nxt['band_name']}) "
            f"while {top['symbol']} is ready at {top['band_name']} (floor {guar.floor})"
        )
        failed = True
    for dep, blocker, cls, surfaces in policy_blocks(g, args.repo, guar):
        say(
            f"rank: POLICY {args.repo}: {dep} is ready while {cls} {blocker} is open "
            f"on {', '.join(surfaces)}"
        )
        failed = True
    # A census, not a verdict (the letter's "count the unscored ones"): exit is unchanged.
    say(f"rank: UNSCORED {args.repo} {unscored(g, args.repo)}")
    if not failed:
        say(f"rank: OK {args.repo}: next ready item carries the top cross-repo weight")
    raise SystemExit(1 if failed else 0)


def _report_goals(g: Graph, args: Options, weights: Weights) -> None:
    """Print each goal with its frontier, on-deck leaf and outside waits."""
    gs = goals(g, args.repo, weights)
    if args.json:
        say(json.dumps(gs, indent=2))
        return
    for r in gs:
        path = "clear" if r["clear"] else "waits on " + ", ".join(r["outside"])
        say(
            f"{r['goal']:6} {r['weight']:4}  on deck {r['on_deck'] or '-'}; "
            f"path {path}  {r['title'][:60]}"
        )


def _report_ask(g: Graph, args: Options) -> None:
    """Print what one operator ask needs and which ready cards it pushes down.

    Raises:
        SystemExit: with code 2, when the ask is not a card of the repo's graph.

    """
    # nemik:W244: an ask lives inside the model. Show where its demand lands (what it needs)
    # and which of this repo's ready cards sit lower because of it (what it overrides), so the
    # operator's reply can refactor the graph.
    try:
        effect = ask_effect(g, args.repo, args.ask)
    except ValueError as err:
        say(f"rank: {err}")
        raise SystemExit(2) from err
    say(f"ask {effect.ref} in {args.repo}'s ranking")
    if effect.stranded:
        say("  needs: nothing on the ready frontier (stranded demand)")
    for card, current in effect.needs:
        say(f"  needs {card:28} carries {show(current)}")
    for card, without, with_ in effect.displaced:
        say(f"  overrides {card}: position {without} without the ask, {with_} with it")
    if not effect.displaced:
        say("  overrides: no ready card of this repo sits lower because of it")


def _report_flow(g: Graph, args: Options) -> None:
    """Print the flow salience beside the old weight, and the pairs they order differently."""
    # nemik:W240: the old downstream weight beside the flow model's salience (exact; shown
    # rounded), and every pair the two order differently. The model replaces the old order
    # only after this audit agrees (W241).
    # nemik:W251: --residue adds each recorded gap (the policy's residue) as demand at its card,
    # weighted by gate from rank-weights.toml [residue] (W253); off by default.
    gaps = (
        residue_gaps(workstream_files(args.root, QUEUE), args.root)
        if args.residue
        else None
    )
    # nemik:W712: the time a blocked card has waited adds demand at what it waits on, at the
    # per_tick measured in docs/wait-weight.md
    result = audit(
        g,
        args.repo,
        options=AuditOptions(
            residue=gaps,
            workable=args.workable,
            gate_weights=load_gate_weights(),
            wait_weight=load_wait_weight(),
        ),
    )
    old_pos = {c: i + 1 for i, c in enumerate(result.old_order())}
    new_pos = {c: i + 1 for i, c in enumerate(result.new_order())}
    say(
        f"flow {args.repo}: {len(result.rows)} ready, {result.sources} sources, "
        f"{len(result.flow.stranded)} stranded"
    )
    by_pos = {new_pos[r.ref]: r for r in result.rows}
    for row in (by_pos[p] for p in sorted(by_pos)):
        say(
            f"{row.ref:28} old={row.old:<5} flow={show(row.new):>10}  "
            f"old#{old_pos[row.ref]:<4} flow#{new_pos[row.ref]}"
        )
    pairs = result.disagreements()
    say(f"flow {args.repo}: {len(pairs)} pair(s) ordered differently")
    for above, below in pairs:
        say(f"  old puts {above} above {below}; flow puts {below} above {above}")
    # Why: the old weight counts a shared source in full for each card; the flow splits it.
    # Each card that the old arm put above another and the flow did not is explained by the
    # sources it shares with other ready cards.
    for card in sorted({above for above, _ in pairs}):
        shared = result.contested(card)
        say(f"  {card}: {len(shared)} contested source(s)")
        for source, demand, part, others in shared[:8]:
            say(
                f"    {source}: demand {show(demand)}, {card} absorbs {show(part)}, "
                f"shared with {', '.join(others[:4])}"
            )


def _report_rank(g: Graph, args: Options, weights: Weights) -> None:
    """Print the repo's ranked ready items: the round, the writer's input, JSON or lines."""
    options = RankOptions(toward=args.toward, with_working=args.round)
    rows = rank(g, args.repo, weights, options=options)
    if args.round:
        cards = [str(r["symbol"]) for r in rows]
        slots = slot_labels(args.repo, args.root, cards)
        show_round(args.repo, [dict(r) for r in rows], args.landings, slots)
        return
    if args.apply:
        apply_weights(args.apply, rows)
        return
    if args.json:
        say(json.dumps(rows, indent=2))
        return
    for listed in rows:
        say(
            f"{listed['symbol']:6} {listed['band_name']:11} op={listed['operator']} "
            f"down={listed['downstream']:<4} {listed['title'][:70]}"
        )


class Options(argparse.Namespace):
    """nemik-rank's parsed command line, typed so each option reads as its own type."""

    repo: str
    root: Path
    goals: bool
    json: bool
    apply: str
    check: bool
    band: str
    item: str
    all: bool
    flow: bool
    workable: bool
    residue: bool
    ask: str
    toward: str
    round: bool
    landings: Path
    round_file: Path | None
    digest_file: Path | None
    assume_done: list[str]
    pace: bool


def _parse(argv: list[str] | None, root: Path) -> Options:
    """Parse nemik-rank's command line, `root` being the default of --root.

    Returns:
        The parsed options.

    """
    ap = argparse.ArgumentParser(
        prog="nemik-rank", description=(main.__doc__ or "").splitlines()[0]
    )
    ap.add_argument(
        "repo", nargs="?", default="", help="the workstream whose ready items to rank"
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=root,
        help="~/github, or the export layout root",
    )
    ap.add_argument(
        "--goals",
        action="store_true",
        help="each goal with its frontier, on-deck leaf, and outside waits (path clear iff none)",
    )
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument(
        "--apply",
        default="",
        metavar="STATE",
        help="write the ranked weights into that queue through "
        "mikemol-paths-forward --weights-from "
        "(nemik:W427: one call instead of --json to a file and then --weights-from)",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the ready item mtools works next is outweighed by another (drift witness)",
    )
    ap.add_argument(
        "--band",
        default="",
        metavar="VECTOR",
        help="print the band a WV:1 vector falls in, and why",
    )
    ap.add_argument(
        "--item",
        default="",
        metavar="REPO:W<n>",
        help="print the band of that waypoint, whatever its status",
    )
    ap.add_argument(
        "--all",
        action="store_true",
        help="every workstream's ready items in one cross-repo order (nemik:W202)",
    )
    ap.add_argument(
        "--flow",
        action="store_true",
        help="the flow model's salience beside the old weight, and the pairs they order "
        "differently (nemik:W240, the audit before the model replaces the ranking)",
    )
    ap.add_argument(
        "--workable",
        action="store_true",
        help="with --flow: ground only the cards in state ready or working, so a card blocked on "
        "something outside the graph does not absorb demand (nemik:W252)",
    )
    ap.add_argument(
        "--residue",
        action="store_true",
        help="with --flow: add each recorded gap (realizability residue) as demand at its card "
        "(nemik:W251; needs the pinned opa)",
    )
    ap.add_argument(
        "--ask",
        default="",
        metavar="REPO:W<n>",
        help="what that waiting card (an operator ask) needs and which of REPO's ready "
        "cards it pushes down in the flow model (nemik:W244)",
    )
    ap.add_argument(
        "--toward",
        metavar="REPO:W<n>",
        default="",
        help="rank by the demand of that one milestone card alone, so the order reads as what "
        "moves it (nemik:W316; an umbrella is a milestone already)",
    )
    ap.add_argument(
        "--round",
        action="store_true",
        help="the next round: the top N ready cards by rank, N the median landed stack "
        "(nemik:W1024; operator 2026-10-25, host 695f3e0a line 95318). A card whose stack waits "
        "for the gate or is in it says so at the end of its line (nemik:W2438). A stack entry "
        "names one card, so one that was joined to another's entry says nothing: no label is no "
        "proof that a card is not queued",
    )
    ap.add_argument(
        "--landings",
        type=Path,
        default=NO_LANDINGS,
        metavar="FILE",
        help="with --round: the landing file nemik-hostroot --landings writes, for the stack sizes",
    )
    ap.add_argument(
        "--round-file",
        type=Path,
        default=None,
        metavar="FILE",
        help="write every repo's round to FILE as the round file (nemik:W1025), then stop; "
        "--landings gives the stack sizes",
    )
    ap.add_argument(
        "--digest-file",
        type=Path,
        default=None,
        metavar="FILE",
        help="with --round-file: keep a digest of what the round reads in FILE and rank only when "
        "it changed (nemik:W2217); FILE must be OUTSIDE the round file's directory, which the "
        "export serves",
    )
    ap.add_argument(
        "--assume-done",
        nargs="+",
        metavar="REPO:W<n>",
        default=list[str](),
        help="what-if: rank as if these cards were closed (nemik:W351)",
    )
    ap.add_argument(
        "--pace",
        action="store_true",
        help="print one line per behind or unknown ratchet from ratchet-pace.json in --root and "
        "exit 1 when any is, 0 when none, 2 when the file is unreadable (nemik:W1107)",
    )
    return ap.parse_args(argv, namespace=Options())


def _dispatch(g: Graph, args: Options, weights: Weights) -> bool:
    """Run the one mode the options name, and say whether there was one.

    Returns:
        True when a mode ran, False when the options name none.

    """
    handled = True
    if args.round_file is not None:
        _write_round(g, args.landings, args.round_file, weights)
    elif args.all:
        _report_all(g, args, weights)
    elif args.item:
        _report_item(g, args)
    elif args.check:
        _report_check(g, args, weights)
    elif args.goals:
        _report_goals(g, args, weights)
    elif args.ask:
        _report_ask(g, args)
    elif args.flow:
        _report_flow(g, args)
    else:
        handled = False
    return handled


def _round_digest(args: Options) -> str:
    """Digest what the round reads when --digest-file is asked (nemik:W2217).

    Returns:
        The digest, or an empty string when no digest file is asked.

    Raises:
        SystemExit: with code 2, when the digest file sits inside the round file's directory.

    """
    if args.round_file is None or args.digest_file is None:
        return ""
    if inside(str(args.round_file), str(args.digest_file)):
        say(
            f"rank: {args.digest_file} is inside the round file's directory: keep it outside"
        )
        raise SystemExit(2)
    return queue_digest(str(args.root), str(args.landings))


def main(argv: list[str] | None = None, g: Graph | None = None) -> None:
    """nemik-rank REPO: REPO's ready waypoints ordered by cross-repo downstream weight.

    Raises:
        SystemExit: with the exit code of the mode it ran, for the modes that report a verdict.

    """
    # --pace is read-only and fast: no survey, only the pace file (nemik:W1107)
    words = sys.argv[1:] if argv is None else argv
    if "--pace" in words:
        raise SystemExit(pace_exit(words))
    args = _parse(argv, default_root())
    if (
        args.band
    ):  # nemik:W152 (el-openglo:W176): check a vector's band before the item closes
        b, why = band(args.band, load_bands())
        say(f"{b}  ({why})")
        raise SystemExit(1 if why.startswith("invalid") else 0)
    # nemik:W2217: a round whose inputs did not change is not ranked again (about a minute of CPU)
    fresh = _round_digest(args)
    kept = str(args.digest_file) if args.digest_file is not None else ""
    if fresh and unchanged(fresh, kept):
        return
    if g is None:
        g = Graph()
        # nemik:W1043: ranking reads the graphs only; the findings (SHACL) go unused
        for _, qg, _ in survey(args.root, check=False):
            if qg is not None:
                g += qg
    weights = load_weights()
    if args.assume_done:
        g = assume_done(g, args.assume_done)
    if _dispatch(g, args, weights):
        if fresh:
            remember(fresh, kept)
        return
    _report_rank(g, args, weights)


def apply_weights(state: str, rows: list[RankRow]) -> None:
    """nemik:W427: hand the ranked rows to the queue's one writer, mikemol-paths-forward.

    It is the one installed beside this interpreter; nemik never writes a queue itself. Exits with
    its status.

    Raises:
        SystemExit: always, with the writer's exit status.

    """
    pf = Path(sys.executable).parent / "mikemol-paths-forward"
    scratch = private_directory(temp_root())
    ranked = scratch / "rows.json"
    try:
        ranked.write_text(json.dumps(rows), encoding="utf-8")
        done = capture([str(pf), "--state", str(state), "--weights-from", str(ranked)])
    finally:
        ranked.unlink(missing_ok=True)
        scratch.rmdir()
    sys.stdout.write(done.stdout or "")
    sys.stderr.write(done.stderr or "")
    if done.returncode:
        raise SystemExit(done.returncode)


def _next(g: Graph, repo: str, rows: list[RankRow]) -> RankRow:
    """Give the ready row mtools puts first: `nemik:queuePosition`, from `model.ordered`.

    Returns:
        The row whose card has the lowest queue position; a card without one sorts
        last.

    """
    ws = workstream_uri(repo)
    pos = {
        str(g.value(n, NEMIK.symbol)): int(str(g.value(n, NEMIK.queuePosition)))
        for n in g.subjects(NEMIK.workstream, ws)
        if g.value(n, NEMIK.queuePosition) is not None
    }

    def queue_pos(r: RankRow) -> int:
        return pos.get(r["symbol"], 1 << 30)

    return min(rows, key=queue_pos)


def drift(
    g: Graph, repo: str, weights: Weights, rows: list[RankRow] | None = None
) -> tuple[RankRow, RankRow] | None:
    """(next, heavier) when the ready item mtools puts first is outweighed by another ready item.

    ⚑ "Next" is mtools' own order (`nemik:queuePosition`, from `model.ordered`), not this
    module's: the witness compares what the session WILL work against what nemik-rank says it
    should, so it fails exactly when the two disagree on the top item.

    Returns:
        (next, heavier) when the top composed row outweighs mtools' next row, else
        None (also None when there are no rows).

    """
    rows = rank(g, repo, weights) if rows is None else rows
    if not rows:
        return None
    nxt = _next(g, repo, rows)
    return (
        (nxt, rows[0])
        if _objective(rows[0], "weight") > _objective(nxt, "weight")
        else None
    )  # composed order (W132)


def inversion(
    g: Graph, repo: str, rows: list[RankRow], bands: Bands, guar: Guarantees
) -> tuple[RankRow, RankRow] | None:
    """(next, urgent) when the next item sits below the declared floor band (nemik:W133).

    That holds while a ready item at the floor or above exists. `urgent` is the first such item in
    composed order.

    ⚑ A rule, not a weight: the composed order may itself put an item below the floor first (an
    operator ask outranks any band), and this is where that disagreement becomes visible.

    Returns:
        (next, urgent) when next sits below the floor band and an urgent row
        exists, else None.

    """
    if not rows or guar.floor is None:
        return None
    floor = bands.rank(guar.floor)
    nxt = _next(g, repo, rows)
    if bands.rank(nxt["band_name"]) <= floor:
        return None
    urgent = next((r for r in rows if bands.rank(r["band_name"]) <= floor), None)
    return (nxt, urgent) if urgent else None


def policy_blocks(
    g: Graph, repo: str, guar: Guarantees
) -> list[tuple[str, str, str, list[str]]]:
    """(ready, blocker, class, shared surfaces) for each policy pair in `repo` (nemik:W133).

    A ready waypoint is policy-blocked by an open member of a declared class (bands.toml
    [[policy]]) when their touches share a tag other than the class's own. Members are never
    blocked by one another. Touches tags are a repo's own vocabulary, so pairs stay in one repo.

    Returns:
        One (ready, blocker, class, shared tags) tuple per blocked pair, sorted by
        the two symbol numbers, then class.

    """
    ws = workstream_uri(repo)
    nodes = [n for n in g.subjects(NEMIK.workstream, ws) if open_card(g, n)]
    touches = {n: {str(t) for t in g.objects(n, NEMIK.touches)} for n in nodes}
    vector = {n: str(g.value(n, NEMIK.vector) or "") or None for n in nodes}
    sym = {n: str(g.value(n, NEMIK.symbol)) for n in nodes}
    out: list[tuple[str, str, str, list[str]]] = []
    for p in guar.policies:
        members = {n for n in nodes if p.member(vector[n], touches[n])}
        for dep in nodes:
            if (
                dep in members
                or (dep, OSLC_CM.state, NEMIK.Ready) not in g
                or not p.blocks(touches[dep])
            ):
                continue
            out.extend(
                (sym[dep], sym[b], p.name, shared)
                for b in members
                for shared in [sorted((touches[dep] & touches[b]) - {p.tag})]
                if shared
            )
    return sorted(out, key=_pair_order)


# nemik:W2309: the writer's stamp on a vector nobody read the card to set
DEFAULT_SOURCE = "default"


def is_unscored(g: Graph, n: Node) -> bool:
    """Say whether nobody scored a card: it has no vector, or the vector is the writer's default.

    A default-stamped vector is a placeholder, not a reading (the operator, 2026-11-17: scoring
    only the cards actually read is right), so the census counts it with the cards that have none.

    Returns:
        True when the card carries no vector or its vector_source is `default`.

    """
    if g.value(n, NEMIK.vector) is None:
        return True
    return str(g.value(n, NEMIK.vectorSource) or "") == DEFAULT_SOURCE


def unscored(g: Graph, repo: str) -> int:
    """How many open waypoints in `repo` nobody scored: no vector, or a default-stamped one.

    Returns:
        The count.

    """
    ws = workstream_uri(repo)
    return sum(
        1
        for n in g.subjects(NEMIK.workstream, ws)
        if open_card(g, n) and is_unscored(g, n)
    )
