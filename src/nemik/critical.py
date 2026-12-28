# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W313: the critical path through the open dependency graph, and each card's slack.

Every open card counts one step. `up` is the length of the longest chain of open prerequisites
ending at the card, `down` the longest chain of open dependents starting at it; the longest path
through the whole graph is the critical path (length L), and a card's slack is L minus the longest
path through that card: how far it can slip before it lengthens the whole. A zero-slack card is on a
longest chain. A cycle is cut where the walk meets itself, as the rest of nemik does.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import NamedTuple

from rdflib import Graph, Literal

from nemik._typing import TYPE_CHECKING
from nemik.blocks import bare_wait_edges, ref
from nemik.core.chains import longest_chains
from nemik.flags import command_line, parse_flags, spread
from nemik.index import NEMIK, OSLC_CM, cards, index, successors
from nemik.say import say, warn
from nemik.vocab import BASE

if TYPE_CHECKING:
    from rdflib.term import Node

    from nemik.cards import Card

# nemik:W818: the algorithm is the shared core's, over plain data; this module adapts rdflib-built
# Cards to it and back (the page runs the same core, compiled to wasm)
CHAINS = longest_chains
PLANNED_SHOWN = 8
ASSUME_DONE = "--assume-done"
VALUED = ["--root", "--repo", "--card", ASSUME_DONE]
SWITCHES = ["--json", "--fires"]
BAD_USAGE = 2  # argparse's exit status for a command line it could not read
USAGE = (
    "usage: nemik-critical [--root ROOT] [--json] [--repo REPO] [--card REPO:W<n>]\n"
    "                      [--assume-done REPO:W<n> [REPO:W<n> ...]] [--fires]\n"
    "The longest chain of open work, and what has slack.\n"
    "  --root         the folder that holds the repos (~/github)\n"
    "  --repo         the longest chain within this repo only (W333)\n"
    "  --card         the longest chain through this card's cone\n"
    "  --assume-done  what-if: the path and slack as if these cards were closed (W351)\n"
    "  --fires        each open interrupt card that holds up planned work, and how much longer\n"
    "                 the critical path is while it stays open (W347)\n"
    "  --json         the answer as JSON"
)


class Critical(NamedTuple):
    """A scope's critical path: its length, its chain, each card's slack and each card's height."""

    length: int
    chain: list[
        str
    ]  # every card on some longest chain, by (rank, cite): a display order, not a ranking
    slack: dict[str, int]
    rank: dict[
        str, int
    ]  # the height of each open card: the longest chain of prerequisites ending at it
    paths: dict[
        str, int
    ]  # longest chains through each critical card (ways in x ways out)


def open_nodes(g: Graph) -> set[Node]:
    """Give the cards that are not done.

    Returns:
        Every waypoint node with a state other than Done.

    """
    ix = index(g)
    if ix is not None:
        return {n for n in ix.state if ix.open(n)}
    return {
        n
        for n in g.subjects(OSLC_CM.state, None)
        if (n, OSLC_CM.state, NEMIK.Done) not in g
    }


def repo_scope(g: Graph, repo: str) -> set[str]:
    """nemik:W333: the open cards of one repo, as cites: the scope of that repo's own critical path.

    Returns:
        The cites of the repo's open cards.

    """
    return {c for c in (ref(n) for n in open_nodes(g)) if c.partition(":")[0] == repo}


def cone(g: Graph, card: str) -> set[str]:
    """nemik:W333: `card` with all it transitively waits on and all that transitively waits on it.

    Open cards only: the scope of the selected card's longest chain.

    Returns:
        The cites in the cone, empty when the card is not open.

    """
    nodes = open_nodes(g)
    start = next((n for n in nodes if ref(n) == card), None)
    if start is None:
        return set()
    succ = {n: {s for s in successors(g, n) if s in nodes} for n in nodes}
    pred: dict[Node, set[Node]] = {n: set() for n in nodes}
    for n, outs in succ.items():
        for s in outs:
            pred[s].add(n)
    seen = {start}
    for edges in (succ, pred):
        todo = [start]
        while todo:
            for nxt in edges[todo.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
    return {ref(n) for n in seen}


def critical(g: Graph, scope: set[str] | None = None) -> Critical:
    """Give the critical path of the open graph: its length, zero-slack cards and each card's slack.

    The zero-slack cards come in dependency order. With `scope` (a set of cites, W333) only those
    cards count, so the path and slack are the longest within a repo, a visible set, or one card's
    cone.

    Returns:
        The critical path: its length, the zero-slack chain and each card's slack.

    """
    return critical_cards(cards(g), scope)


def _key(cite: str) -> str:
    # the order the graph version visited cards in (their URIs), so cycle-breaking, which depends on
    # visiting order, gives the same answer: "a:W1" and "a0:W1" sort differently as cites than as
    # URIs
    return BASE + cite.replace(":", "/", 1)


def critical_cards(by_cite: dict[str, Card], scope: set[str] | None = None) -> Critical:
    """nemik:W453: `critical` over plain `Card`s, no rdflib: the portable core (W422, W425).

    A card's successors are what it enables and what waits for it, so `y` follows `x` when `x` is in
    `y.enabled_by` or `y.waits_for`. Open means not done, as the graph version counted it.

    Returns:
        The same Critical, computed from plain Cards.

    """
    nodes = {c for c, card in by_cite.items() if not card.done}
    if scope is not None:
        nodes = {c for c in nodes if c in scope}
    order = sorted(nodes, key=_key)
    deps = [
        (x, y)
        for y in order
        for x in (*by_cite[y].enabled_by, *by_cite[y].waits_for)
        if x in nodes and x != y
    ]
    found = CHAINS(order, deps)
    through = {n: found.up[n] + found.down[n] - 1 for n in nodes}

    # nemik:W344: the dependency order is a poset, so tied longest chains are alternatives, not a
    # ranking: the critical object is EVERY card on some longest chain (zero slack), graded by its
    # rank (`up`), and by how many longest chains run through it (ways in x ways out). Nothing here
    # depends on sort order except the order the list is displayed in: (rank, cite).
    def by_rank(n: str) -> tuple[int, str]:
        return (found.up[n], _key(n))

    chain = sorted(found.paths, key=by_rank)
    return Critical(
        found.length,
        chain,
        {n: found.length - through[n] for n in nodes},
        {n: found.up[n] for n in nodes},
        found.paths,
    )


def repo_chain(by_cite: dict[str, Card], repo: str) -> dict[str, object]:
    """Give one repo's critical chain and its ready cards, nearest the chain first (nemik:W3206).

    Only the repo's own open cards count, so a card that waits for another repo is a first card
    here; `outside` names what the chain's first cards wait for elsewhere, one step away.

    Returns:
        length: how many cards deep the chain is. chain: its cards, every one of slack 0. outside:
        the open cards of other repos that its first cards wait for. ready: each ready card with
        its slack, by slack, then rank, then cite.

    """
    scope = {c for c, card in by_cite.items() if card.repo == repo and not card.done}
    found = critical_cards(by_cite, scope)
    first = [by_cite[c] for c in found.chain if found.rank[c] == 1]
    outside = {
        name
        for card in first
        for name in (*card.waits_for, *card.enabled_by)
        if name in by_cite and not by_cite[name].done and by_cite[name].repo != repo
    }

    def nearest(cite: str) -> tuple[int, int, str]:
        return (found.slack[cite], found.rank[cite], cite)

    ready = sorted((c for c in scope if by_cite[c].state == "ready"), key=nearest)
    return {
        "length": found.length,
        "chain": found.chain,
        "outside": sorted(outside),
        "ready": [[c, found.slack[c]] for c in ready],
    }


def chain_reading(g: Graph) -> dict[str, object]:
    """Read every repo's chain and the fleet's cycles, for `nemik-check --critical-out`.

    Args:
        g: The merged queue graph, annotated.

    Returns:
        repos: by repo, repo_chain for each queue that was read, one with no cards too, and only
        `unreadable`, the reason, for each that was not; so a repo with no entry is not in the
        fleet. cycles: cards that wait for each other, each group with whether the operator can
        break it.

    """
    plain = cards(g)
    read = {card.repo for card in plain.values()}
    read |= {_workstream(n) for n in g.subjects(NEMIK.pathsforwardAdoption, None)}
    repos = {repo: repo_chain(plain, repo) for repo in sorted(read)}
    for node, _, why in g.triples((None, NEMIK.queueUnreadable, None)):
        repos[_workstream(node)] = {"unreadable": str(why)}
    return {"repos": repos, "cycles": cycles(g)}


def _workstream(node: Node) -> str:
    """Give the repo a workstream's node stands for.

    Returns:
        Its name.

    """
    return str(node).removeprefix(BASE)


def _pop_group(stack: list[Node], on_stack: set[Node], root: Node) -> list[Node]:
    """Pop the cards of one strongly connected component off Tarjan's stack, down to its root.

    Returns:
        The component's cards, last pushed first.

    """
    group: list[Node] = []
    while True:
        w = stack.pop()
        on_stack.discard(w)
        group.append(w)
        if w == root:
            break
    return group


def _open_successors(g: Graph) -> dict[Node, list[Node]]:
    """Map each open card to the open cards that wait on it or that it enables, sorted.

    Returns:
        {card: its open successors, sorted by name}, with the bare-repo-name waits added.

    """
    nodes = {
        n
        for n in g.subjects(OSLC_CM.state, None)
        if (n, OSLC_CM.state, NEMIK.Done) not in g
    }
    succ = {
        n: sorted((s for s in successors(g, n) if s in nodes), key=str) for n in nodes
    }
    # nemik:W576: a wait on a bare repo name is an edge from each card that claims it
    for claim, waiter in bare_wait_edges(g):
        if claim in nodes and waiter in nodes and waiter not in succ[claim]:
            succ[claim] = sorted([*succ[claim], waiter], key=str)
    return succ


def cycles(g: Graph) -> list[tuple[list[str], bool]]:
    """nemik:W324: the dependency cycles among open cards, each with its operator-breakable flag.

    Each is (its sorted cards, operator breakable): a strongly connected component of more than one
    card, or a card that waits on itself. Every card in one waits on another, so it cannot clear by
    itself. It IS breakable when a member is blocked on the operator (blocked_kind human): the
    `same ask as` convention makes two repos' asks cite each other on purpose, and the operator's
    answer ends it. Any other cycle is a true deadlock. Tarjan's algorithm; depth is bounded by a
    simple path.

    Returns:
        Each cycle as (its sorted cards, operator breakable), sorted.

    """
    succ = _open_successors(g)
    index: dict[Node, int] = {}
    low: dict[Node, int] = {}
    on_stack: set[Node] = set()
    stack: list[Node] = []
    found: list[tuple[list[str], bool]] = []

    def visit(v: Node) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on_stack.add(v)
        for w in succ[v]:
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            group = _pop_group(stack, on_stack, v)
            if len(group) > 1 or v in succ[v]:
                human = any(
                    (n, NEMIK.blockedKind, Literal("human")) in g for n in group
                )
                found.append((sorted(ref(n) for n in group), human))

    for n in sorted(succ, key=str):
        if n not in index:
            visit(n)
    return sorted(found)


def assume_done(g: Graph, cites: list[str]) -> Graph:
    """nemik:W351: a copy of `g` in which each named card (`repo:W<n>`) is closed. `g` is untouched.

    Returns:
        A copy of the graph with the named cards closed.

    """
    out = Graph()
    out += g
    wanted = set(cites)
    for node in list(out.subjects(OSLC_CM.state, None)):
        if ref(node) in wanted:
            out.remove((node, OSLC_CM.state, None))
            out.add((node, OSLC_CM.state, NEMIK.Done))
    return out


class Fire(NamedTuple):
    """An open interrupt card, the planned work it holds up and the delay it adds."""

    cite: str
    planned: list[str]  # open forecast (tick-minted) cards downstream of it
    delay: int  # how many cards longer the scope's critical path is because it is open


def fires(g: Graph, scope: set[str] | None = None) -> list[Fire]:
    """nemik:W347: fire ripple: each interrupt-minted open card and the planned work it holds up.

    That work is the open tick-minted cards downstream of it, and how much longer the scope's
    critical path is while it stays open (its length now, minus the length if it were done). Only
    fires that hold up planned work are listed, heaviest delay first.

    Returns:
        The fires that hold up planned work, heaviest delay first.

    """
    nodes = open_nodes(g)
    if scope is not None:
        nodes = {n for n in nodes if ref(n) in scope}
    succ = {n: {s for s in successors(g, n) if s in nodes} for n in nodes}

    def minted(n: Node) -> str:
        return str(g.value(n, NEMIK.mintedDuring) or "")

    base = critical(g, scope).length
    out: list[Fire] = []
    for n in sorted(nodes, key=str):
        if minted(n) != "interrupt":
            continue
        seen, todo = {n}, [n]
        while todo:
            for nxt in succ[todo.pop()]:
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        planned = sorted(ref(x) for x in seen - {n} if minted(x) == "tick")
        if not planned:
            continue
        delay = base - critical(assume_done(g, [ref(n)]), scope).length
        out.append(Fire(ref(n), planned, delay))

    def by_cost(f: Fire) -> tuple[int, int, str]:
        return (-f.delay, -len(f.planned), f.cite)

    return sorted(out, key=by_cost)


def what_if(before: Critical, after: Critical, cites: list[str]) -> str:
    """Give the delta a what-if makes: path length, chain changes and slack changes.

    It covers the cards that leave or join a longest chain and the open cards whose slack changed
    (the closed ones themselves are not counted).

    Returns:
        The delta as printed lines, joined by newlines.

    """
    left = sorted(set(before.chain) - set(after.chain) - set(cites))
    joined = sorted(set(after.chain) - set(before.chain))
    moved = sorted(
        c
        for c in after.slack
        if c in before.slack and after.slack[c] != before.slack[c]
    )
    lines = [
        f"assume done: {', '.join(cites)}",
        f"  critical path: {before.length} -> {after.length} open cards deep",
        f"  leave a longest chain: {', '.join(left) or 'none'}",
        f"  join a longest chain: {', '.join(joined) or 'none'}",
        f"  slack changed on {len(moved)} open card(s)",
    ]
    return "\n".join(lines)


def _extended(base: dict[str, object], key: str, value: object) -> dict[str, object]:
    """Copy a dict with one key added, as `{**base, key: value}` does (Codon cannot parse that).

    Returns:
        A new dict; `base` is not changed.

    """
    out = dict(base)
    out[key] = value
    return out


def critical_doc(g: Graph, scope: set[str] | None = None) -> dict[str, object]:
    """Give the longest chain and the dependency cycles as the --json answer holds them.

    Returns:
        The Critical fields (length, chain, slack, rank, paths) and the cycles, each as a pair of
        its cards and whether the operator can break it.

    """
    return _extended(critical(g, scope)._asdict(), "cycles", cycles(g))


class Options:
    """nemik-critical's command line (nemik:W1809: read with nemik.flags, not argparse)."""

    root: Path
    json: bool
    repo: str  # "" for the whole fleet
    card: str  # "" for every card
    assume_done: list[str]
    fires: bool
    help: bool
    errors: list[str]

    def __init__(self, words: list[str], root: Path) -> None:
        """Read the options out of the words after the program name.

        Args:
            words: the command line.
            root: the folder --root names when it is not given.

        """
        flags = parse_flags(spread(words, ASSUME_DONE), VALUED, [*SWITCHES, "--help"])
        self.help = flags.has("--help") or "-h" in flags.rest
        self.errors = list(flags.errors)
        self.errors.extend(f"unrecognized arguments: {word}" for word in flags.rest)
        self.root = Path(flags.first("--root", str(root)))
        self.json = flags.has("--json")
        self.repo = flags.first("--repo", "")
        self.card = flags.first("--card", "")
        self.assume_done = flags.every(ASSUME_DONE)
        self.fires = flags.has("--fires")


def parse_args(argv: list[str] | None, root: Path) -> Options:
    """Parse nemik-critical's command line, exiting 2 as argparse did when it cannot be read.

    Args:
        argv: the command line, or None for sys.argv.
        root: the folder --root names when it is not given.

    Returns:
        The parsed options.

    Raises:
        SystemExit: 0, after printing the usage, for --help or -h; 2, after naming each error, when
            the command line could not be read.

    """
    options = Options(command_line() if argv is None else argv, root)
    if options.help:
        say(USAGE)
        raise SystemExit(0)
    if options.errors:
        warn(USAGE)
        warn("nemik-critical: error: " + "; ".join(options.errors))
        raise SystemExit(BAD_USAGE)
    return options


def _scope(g: Graph, args: Options) -> set[str] | None:
    """Return the cards --repo and --card confine the answer to, or None for the whole graph.

    Returns:
        The repo's cards, the card's cone, or their intersection when both are given.

    """
    scope: set[str] | None = None
    if args.repo:
        scope = repo_scope(g, args.repo)
    if args.card:
        around = cone(g, args.card)
        scope = around if scope is None else scope & around
    return scope


def _plain(row: tuple[object, ...], fields: tuple[str, ...]) -> dict[str, object]:
    """Name a NamedTuple row's fields, as a dict for JSON.

    Returns:
        The row's values keyed by its field names.

    """
    return dict(zip(fields, row, strict=True))


def _report_fires(found_fires: list[Fire], args: Options) -> None:
    """Print the interrupt cards that hold up planned work, as JSON or one line each."""
    if args.json:
        fires: list[dict[str, object]] = [_plain(f, f._fields) for f in found_fires]
        say(json.dumps(fires, indent=1))
        return
    say(f"fires holding up planned work: {len(found_fires)}")
    for f in found_fires:
        say(
            f"  {f.cite}  delays the path {f.delay}, holds up {len(f.planned)} planned: "
            + ", ".join(f.planned[:PLANNED_SHOWN])
            + (" ..." if len(f.planned) > PLANNED_SHOWN else "")
        )


def _report_what_if(g: Graph, scope: set[str] | None, args: Options) -> None:
    """Print the path and slack as if --assume-done's cards were closed, against today's."""
    # nemik:W351: what-if. The same scope, on a copy where the named cards are closed.
    before = critical(g, scope)
    after = critical(assume_done(g, args.assume_done), scope)
    if args.json:
        both: dict[str, dict[str, object]] = {
            "before": _plain(before, before._fields),
            "after": _plain(after, after._fields),
        }
        say(json.dumps(both))
        return
    say(what_if(before, after, args.assume_done))


def _report_cycles(loops: list[tuple[list[str], bool]]) -> None:
    """Print the dependency cycles, how many are true deadlocks, and each one's cards."""
    # nemik:W324: a cycle never clears; a cross-repo one spans workstreams that cannot see it alone.
    deadlocks = [c for c, human in loops if not human]
    say(
        f"dependency cycles: {len(loops)}, "
        f"{len(deadlocks)} true deadlocks, {len(loops) - len(deadlocks)} the operator can break"
    )
    for members, human in loops:
        repos = {c.partition(":")[0] for c in members}
        mark = " [cross-repo]" if len(repos) > 1 else ""
        kind = "operator can break" if human else "DEADLOCK"
        say(f"  {kind}: {', '.join(members)}{mark}")


def _report_path(g: Graph, scope: set[str] | None) -> None:
    """Print the critical path, one line per rank, then the slack count and the cycles."""
    found = critical(g, scope)
    loops = cycles(g)
    say(f"critical path: {found.length} open cards deep")
    # nemik:W344: one line per rank; cards sharing a rank are tied alternatives (an antichain),
    # joined by |
    levels: dict[int, list[str]] = {}
    for card in found.chain:
        levels.setdefault(found.rank[card], []).append(card)
    say(
        "  "
        + " -> ".join(
            "|".join(tied) + (f" (x{len(tied)} tied)" if len(tied) > 1 else "")
            for _, tied in sorted(levels.items())
        )
    )
    loose = sum(1 for s in found.slack.values() if s > 0)
    say(f"  {len(found.slack) - loose} cards at zero slack, {loose} with slack")
    _report_cycles(loops)


def report(g: Graph, args: Options) -> None:
    """Print what nemik-critical was asked for over `g`: the longest chain and what has slack."""
    scope = _scope(g, args)
    if args.fires:
        _report_fires(fires(g, scope), args)
        return
    if args.assume_done:
        _report_what_if(g, scope, args)
        return
    if args.json:
        say(json.dumps(critical_doc(g, scope), indent=1))
        return
    _report_path(g, scope)
