# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W317: repo health, red / amber / green, from declared thresholds.

Three signals per repo, each read live from the graph: the share of its open cards that are
blocked, how many loop ticks its longest-blocked card has waited (`ticks_blocked`), and how many
needs-you operator asks it holds. `[health]` in rank-weights.toml declares an `[amber, red]` pair
for each; a repo is as unhealthy as its worst signal, and the verdict names every signal that
crossed a threshold.
"""

from __future__ import annotations

from typing import NamedTuple

from nemik._typing import TYPE_CHECKING
from nemik.blocks import operator_asks
from nemik.index import cards
from nemik.packaged import files
from nemik.tomlreader import loads as loads_toml
from nemik.tomlview import table

if TYPE_CHECKING:
    from rdflib import Graph

    from nemik.blocks import AskRow
    from nemik.cards import Card

STATUSES = ("green", "amber", "red")
SIGNALS = ("blocked_share", "oldest_block_ticks", "asks_owed")
RED_LEVEL = 2


class Health(NamedTuple):
    """One repo's verdict, the signals behind it and the reasons it is not green."""

    status: str
    blocked_share: float
    oldest_block_ticks: int
    asks_owed: int
    reasons: list[str]


def _floors(value: object) -> tuple[float, float]:
    """Read one declared (amber, red) pair.

    Returns:
        The two floors as floats.

    Raises:
        TypeError: when the value is not a list; a string, a number, a boolean and a table are
            all refused. A string such as "12" was read as (1.0, 2.0) before and is now refused.
            A list that is too short still raises IndexError, and an element that is not a
            number still raises ValueError or TypeError from float(): only the container is
            checked here.

    """
    if not isinstance(value, list):
        msg = f"a floor pair is declared as a list, got {value!r}"
        raise TypeError(msg)
    return float(value[0]), float(value[1])


def thresholds(text: str | None = None) -> dict[str, tuple[float, float]]:
    """Read the declared `[health]` table: for each signal, its (amber, red) floor.

    Returns:
        The (amber, red) floor for each declared signal.

    """
    if text is None:
        text = files("nemik.data").joinpath("rank-weights.toml").read_text()
    parsed: object = loads_toml(text)
    declared = table(table(parsed).get("health"))
    return {s: _floors(declared[s]) for s in SIGNALS if s in declared}


def health(g: Graph, repo: str, limits: dict[str, tuple[float, float]]) -> Health:
    """`repo`'s verdict: the worst of its signals against `limits`, with a reason per crossing.

    Returns:
        The repo's Health: its status, signals and the reasons it is not green.

    """
    return health_cards(cards(g), operator_asks(g), repo, limits)


def health_cards(
    by_cite: dict[str, Card],
    asks: list[AskRow],
    repo: str,
    limits: dict[str, tuple[float, float]],
) -> Health:
    """nemik:W454: `health` over plain Cards and the asks as plain rows: the portable core.

    Returns:
        The same Health, computed from plain Cards and ask rows.

    """
    open_cards = [c for c in by_cite.values() if not c.done and c.repo == repo]
    blocked = [c for c in open_cards if c.state == "blocked"]
    share = len(blocked) / len(open_cards) if open_cards else 0.0
    ticks = max((c.ticks_blocked for c in blocked), default=0)
    owed = sum(
        1
        for ask in asks
        if ask["category"] == "needs-you" and str(ask["ref"]).partition(":")[0] == repo
    )
    seen = {"blocked_share": share, "oldest_block_ticks": ticks, "asks_owed": owed}
    worst, reasons = 0, []
    for signal, value in seen.items():
        amber, red = limits.get(signal, (float("inf"), float("inf")))
        level = 2 if value >= red else 1 if value >= amber else 0
        if level:
            floor = red if level == RED_LEVEL else amber
            reasons.append(f"{signal} {value:g} (>= {floor:g}: {STATUSES[level]})")
        worst = max(worst, level)
    return Health(STATUSES[worst], round(share, 3), ticks, owed, reasons)
