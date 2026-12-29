# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""queuerows: a repo's ready cards as a queue, in the order they will be worked (nemik:W931, W929).

The operator said (2026-10-23) that the page does not show a repo's queue as a queue: the same ready
cards stay ready for ages while new ones come ready. nemik-rank already gives the order (band, then
flow salience) and nemik-starved already counts, for a card that waited past a bar, how many newer
cards were ranked above it. This gives every ready card both, with no bar: its place, its weight
and band, how long it has waited since it was issued, and how many cards issued after it sit ahead
of it. A card ranked first with no newer card ahead is the head of an honest queue; one with a long
wait and a long list of newer cards ahead is what the operator described.
"""

from typing import NamedTuple

from rdflib.namespace import DCTERMS

from nemik._typing import TYPE_CHECKING
from nemik.adapter import waypoint_uri
from nemik.clock import UnreadableInstantError, epoch_seconds
from nemik.rank import fleet_repos, load_composition, rank
from nemik.score import load_weights

if TYPE_CHECKING:
    from rdflib import Graph

SECONDS_A_DAY = 86400
UNKNOWN = -1.0


class QueueRow(NamedTuple):
    """One card's place in its repo's queue."""

    place: int
    cite: str
    title: str
    weight: int
    band: str
    waited_days: float
    overtaken_by: int


def issued(g: Graph, repo: str, symbols: list[str]) -> dict[str, int]:
    """Read when each card was issued.

    Returns:
        symbol -> its `dcterms:created` instant, in epoch seconds. A card with none, or with one
        that nemik.clock cannot read, is left out: how long it waited is not known.

    """
    born: dict[str, int] = {}
    for symbol in symbols:
        stamp = g.value(waypoint_uri(repo, symbol), DCTERMS.created)
        try:
            born[symbol] = epoch_seconds(str(stamp or ""))
        except UnreadableInstantError:
            continue
    return born


def queue_rows(g: Graph, repo: str, now: int) -> list[QueueRow]:
    """List a repo's ready cards in work order, with how long each waited and who passed it.

    Args:
        g: The merged queue graph.
        repo: The repo.
        now: The instant waits are measured to, in epoch seconds.

    Returns:
        One row per ranked card, place 1 first; `waited_days` is UNKNOWN (-1) for a card with no
        issue stamp that can be read, and `overtaken_by` counts the cards above it that were
        issued after it.

    """
    order: list[dict[str, object]] = [
        dict(r) for r in rank(g, repo, load_weights(), load_composition())
    ]
    symbols = [str(row["symbol"]) for row in order]
    born = issued(g, repo, symbols)
    rows: list[QueueRow] = []
    for index, row in enumerate(order):
        symbol = symbols[index]
        waited, ahead = UNKNOWN, 0
        if symbol in born:
            when = born[symbol]
            waited = round((now - when) / SECONDS_A_DAY, 1)
            ahead = sum(1 for s in symbols[:index] if s in born and born[s] > when)
        rows.append(
            QueueRow(
                index + 1,
                f"{repo}:{symbol}",
                str(row["title"]),
                int(str(row["weight"])),
                str(row["band_name"]),
                waited,
                ahead,
            )
        )
    return rows


def fleet_queues(g: Graph, repos: list[str], now: int) -> dict[str, list[QueueRow]]:
    """Build every named repo's queue as of `now`, or every repo's when none is named.

    Returns:
        repo -> its queue rows, in work order.

    """
    return {repo: queue_rows(g, repo, now) for repo in repos or fleet_repos(g)}
