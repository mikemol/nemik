# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""ratchet_atomizer: the plan of cards for any ratchet's debt rows (nemik:W1994).

The design is in docs/ratchet-atomizer.md. A row is (ratchet, key, file, rule). The plan is one
umbrella card per ratchet and one leaf card per KEY of it (a file, or a module); the rules or modes
the key owes are listed in the leaf, not made leaves of their own, because one file is one edit
cone (a dry run of the codon baseline gave 122 rows for 61 modules, two leaves sharing each manifest
file). An umbrella waits on its leaves. A spec carries its ratchet and key, by which a second run
finds the card again. This module only plans: it reads no file, writes no queue, and imports only
the standard library. Its input is what `mikemol-ratchet census --entries` prints, read by
rows_from_entries.
"""

import json
from typing import TYPE_CHECKING, NamedTuple, cast

if TYPE_CHECKING:
    from collections.abc import Collection, Iterable, Mapping

UNKNOWN = "unknown"
TITLE_LIMIT = 150


class Row(NamedTuple):
    """One debt entry of one ratchet, as the census lists it."""

    ratchet: str
    key: str
    file: str
    rule: str


def rows_from_entries(
    lines: Iterable[str], modules: Mapping[str, str], left_out: Collection[str]
) -> list[Row]:
    """Read the lines `mikemol-ratchet census --entries` prints, one JSON object each.

    The census keys an entry by its file AND rule, so a row takes the file as its key where there is
    one: a leaf is then one file, however many rules it owes.

    Args:
        lines: The printed lines; a blank one is skipped.
        modules: For a ratchet whose `file` is a module name, the directory that holds its modules.
        left_out: Ratchets that get no card at all. One whose entries can never be paid down (a list
            of write-once records) belongs here, and so does one whose entries are cards already.

    Returns:
        The rows, in the order printed.

    """
    rows: list[Row] = []
    for line in lines:
        if not line.strip():
            continue
        entry = cast("dict[str, str | None]", json.loads(line))
        ratchet, file = entry["ratchet"] or "", entry["file"] or ""
        if ratchet in left_out:
            continue
        key = file or entry["key"] or ""
        if file and ratchet in modules:
            file = f"{modules[ratchet]}/{file.replace('.', '/')}.py"
        rows.append(Row(ratchet, key, file, entry["rule"] or ""))
    return rows


class Spec(NamedTuple):
    """One card to write: its title, manifest, the titles of the cards it waits on, its identity.

    The ratchet and the key say which card this is. The title does not: it lists the rules still
    owed, and it is cut at the writer's limit. An umbrella has no key.
    """

    title: str
    manifest: tuple[str, ...]
    waits_on: tuple[str, ...]
    ratchet: str
    key: str


class Held(NamedTuple):
    """One leaf card the queue holds: its symbol, the ratchet and key it pays, whether it closed."""

    symbol: str
    ratchet: str
    key: str
    closed: bool


class Settled(NamedTuple):
    """What the census says of the leaf cards: which to close, and which closed too soon."""

    close: tuple[str, ...]
    closed_early: tuple[str, ...]


def settle(rows: list[Row], read: Collection[str], held: list[Held]) -> Settled:
    """Derive which leaf cards close from the census, never from a hand (nemik:W1995).

    A leaf is matched by its ratchet and key, never by its title: a key that has paid one of its two
    rules still owes the other, and its card stays open.

    Args:
        rows: The census rows, as plan reads them.
        read: The ratchets the census did read. One it could not read has no rows either, and its
            silence closes nothing; nor does a ratchet with a row of an unknown value.
        held: The leaf cards of the queue, in any state.

    Returns:
        The open cards whose key has left a ratchet that was read, and the closed cards whose key is
        still in the census, each in the order held.

    """
    unknown = {row.ratchet for row in rows if row.key == UNKNOWN}
    owed = {(row.ratchet, row.key) for row in rows if row.key != UNKNOWN}
    close: list[str] = []
    early: list[str] = []
    for card in held:
        owes = (card.ratchet, card.key) in owed
        known = card.ratchet in read and card.ratchet not in unknown
        if card.closed and owes:
            early.append(card.symbol)
        elif not card.closed and not owes and known:
            close.append(card.symbol)
    return Settled(tuple(close), tuple(early))


def leaf_title(ratchet: str, key: str, rules: tuple[str, ...]) -> str:
    """Give a leaf card its title, from the ratchet, the key and the rules it owes alone.

    Returns:
        The title; the rules are part of it when the key has any, and it is cut to the writer's
        limit.

    """
    what = f"{key} ({', '.join(rules)})" if rules else key
    title = f"Ratchet {ratchet}: remove the entries of {what}"
    return title[:TITLE_LIMIT]


def umbrella_title(ratchet: str) -> str:
    """Give a ratchet's umbrella card its title.

    Returns:
        The title, stable across runs.

    """
    return f"Ratchet {ratchet}: every debt entry removed"[:TITLE_LIMIT]


def reached(imports: Mapping[str, Collection[str]], start: str) -> set[str]:
    """Follow a file's imports to every file they reach.

    Returns:
        The files, with `start` itself only when an import loop leads back to it.

    """
    seen: set[str] = set()
    todo = list(imports.get(start, ()))
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(imports.get(name, ()))
    return seen


def nearest(
    imports: Mapping[str, Collection[str]], carded: Collection[str], start: str
) -> list[str]:
    """Name the files with a card that a file waits on: the nearest it imports (nemik:W1996).

    An import of a file with no card still counts, so the search goes on past it to the next file
    that has one. Files that import each other in a loop do not wait on each other, or each card
    would wait for the other for ever: a waits on b only when b does not lead back to a, which no
    ring of cards can satisfy.

    Args:
        imports: Each file's direct imports. A missing file imports nothing known.
        carded: The files that have a card.
        start: The file.

    Returns:
        The files, sorted.

    """
    near: set[str] = set()
    seen = {start}
    todo = list(imports.get(start, ()))
    while todo:
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in carded and start not in reached(imports, name):
            near.add(name)
        else:
            todo.extend(imports.get(name, ()))
    return sorted(near)


def grouped(specs: list[Spec], imports: Mapping[str, Collection[str]]) -> list[Spec]:
    """Make each leaf wait on the leaves, of the same ratchet, of the files it imports.

    The flow of demand through the queue then finds the modules that free the most others.

    Args:
        specs: The plan, as plan gives it.
        imports: Each file's direct imports, by path.

    Returns:
        The same cards in the same order; a leaf with no file, and an umbrella, are unchanged.

    """
    file_of = {s.title: s.manifest[0] for s in specs if s.manifest}
    order: dict[str, tuple[str, ...]] = {}
    for umbrella in specs:
        leaves = {file_of[t]: t for t in umbrella.waits_on if t in file_of}
        for file, title in leaves.items():
            order[title] = tuple(leaves[f] for f in nearest(imports, leaves, file))
    return [s._replace(waits_on=order.get(s.title, s.waits_on)) for s in specs]


def plan(rows: list[Row]) -> list[Spec]:
    """Plan one leaf card per key and, after them, one umbrella per ratchet.

    Args:
        rows: The census rows, in any order; a row of an unknown value (its key is "unknown") is
            skipped, not planned. Rows of one key become one leaf, their rules listed sorted.

    Returns:
        The leaves in first-seen key order, then each umbrella in ratchet order with the titles
        of its leaves.

    Raises:
        ValueError: two keys of a ratchet get one title once it is cut, so an umbrella could not say
            which of the two it waits on.

    """
    files: dict[tuple[str, str], str] = {}
    rules: dict[tuple[str, str], set[str]] = {}
    for row in rows:
        if row.key == UNKNOWN:
            continue
        which = (row.ratchet, row.key)
        files[which] = files.get(which) or row.file
        rules.setdefault(which, set())
        if row.rule:
            rules[which].add(row.rule)
    leaves: list[Spec] = []
    under: dict[str, list[str]] = {}
    for which, file in files.items():
        title = leaf_title(which[0], which[1], tuple(sorted(rules[which])))
        if title in under.setdefault(which[0], []):
            msg = f"two keys of {which[0]} share the title {title!r}"
            raise ValueError(msg)
        leaves.append(Spec(title, (file,) if file else (), (), *which))
        under[which[0]].append(title)
    umbrellas = [
        Spec(umbrella_title(ratchet), (ratchet,), tuple(titles), ratchet, "")
        for ratchet, titles in sorted(under.items())
    ]
    return leaves + umbrellas
