# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W616, W617, W682: a working card that looks stalled, or whose progress is invisible.

el-openglo:W558 sat `working` for a day with no children while about twenty commits landed under
it (operator 2026-10-17: "it looks stalled, and I'm not seeing any predictive power").
Two readings of the same two facts, a card's last_worked time and the commits that cite it with a
`Waypoint:` trailer:
- STALLED: its last activity is older than the repo's learned land interval (the median gap between
  its cited commits, times FACTOR) and no commit has cited it since;
- PROGRESS INVISIBLE: the same staleness, yet commits citing it keep landing: the work moves but the
  card does not show it, so atomize it into children that do.
A card that a queued or gating commit stack names (mikemol-commit --in-gate) is never either: it is
in the gate, whatever the gate's length.
"""

from datetime import datetime

from nemik._typing import TYPE_CHECKING
from nemik.adapter import NEMIK, OSLC_CM
from nemik.blocks import ref
from nemik.history import Cited, HistoryUnread, cited_epochs, land_interval

if TYPE_CHECKING:
    from pathlib import Path

    from rdflib import Graph

# A card is stale after this many land intervals without activity: one interval alone would flag
# every card worked an hour ago in a repo that lands every twenty minutes.
FACTOR = 4
# A land interval under this is no pace to judge by: commits stacked in one gate land seconds
# apart, so the median gap can read 0 and would make every working card look stalled
# (github-8f 2026-10-20, mtools:W1485 "0 h since last worked against a land interval of 0 min").
MIN_INTERVAL = 60


def verdict(now: int, worked: int, cites: list[int], interval: int) -> str:
    """Judge a working card from its last activity and the commits that cite it.

    Args:
        now: The current time in epoch seconds.
        worked: When the card was last worked, epoch seconds.
        cites: The epoch seconds of the commits that cite the card.
        interval: The repo's learned land interval, in seconds.

    Returns:
        "ok" while the card is fresh, "stalled" when stale and uncited since, "invisible" when stale
        yet commits citing it have landed since its last activity.

    """
    if now - worked <= FACTOR * interval:
        return "ok"
    return "invisible" if [c for c in cites if c > worked] else "stalled"


def text(said: str, idle: int, interval: int) -> str:
    """Word a warning.

    Args:
        said: "stalled" or "invisible".
        idle: Seconds since the card's last activity.
        interval: The repo's land interval, in seconds.

    Returns:
        The warning text, with the remedy.

    """
    hours = idle // 3600
    pace = f"{hours} h since it was last worked, against a land interval of {interval // 60} min"
    if said == "invisible":
        return (
            f"working, but {pace}, while commits citing it keep landing: progress is invisible; "
            "atomize it into child cards that show each slice (--add ... --enables)"
        )
    return (
        f"working, but {pace}, and no commit cites it since: it looks stalled; work it, "
        "return it to ready, or block it on what it waits for"
    )


def findings(root: Path, merged: Graph, now: int) -> dict[str, list[tuple[str, str]]]:
    """Judge every working card in every repo whose history is readable.

    Args:
        root: The directory holding the repos.
        merged: The merged queue graph, in which the survey has marked the cards that a queued or
            gating commit stack names (nemik:inGate; nemik:W3135). In a graph nobody marked, a card
            in the gate would read as stalled, so check.survey does not call this for one.
        now: The current time in epoch seconds.

    Returns:
        (symbol, warning text) pairs by repo; a repo without git history or without a learned land
        interval yields none, and a card in the commit gate is left out.

    """
    found: dict[str, list[tuple[str, str]]] = {}
    intervals: dict[str, int | None] = {}
    logs: dict[str, Cited | HistoryUnread] = {}
    for node in merged.subjects(OSLC_CM.state, NEMIK.Working):
        stamp = merged.value(node, NEMIK.lastWorked)
        repo, _, symbol = ref(node).partition(":")
        if stamp is None or merged.value(node, NEMIK.inGate) is not None:
            continue
        if repo not in intervals:
            intervals[repo] = land_interval(root / repo)
            logs[repo] = cited_epochs(root / repo)
        log = logs[repo]
        if isinstance(log, HistoryUnread):
            continue
        interval = intervals[repo]
        if interval is None or interval < MIN_INTERVAL:
            continue
        worked = int(datetime.fromisoformat(str(stamp)).timestamp())
        said = verdict(now, worked, log.epochs.get(symbol, []), interval)
        if said != "ok":
            found.setdefault(repo, []).append(
                (symbol, text(said, now - worked, interval))
            )
    return found


UNVECTORED = (
    "working card(s) with no vector: {cards}. Each ranks unscored, so a round of the top N "
    "leaves it out and the commit gate's round check refuses a stack that works it; give "
    "each a vector (--vector WV:1/...)"
)


def unvectored(merged: Graph) -> dict[str, list[tuple[str, str]]]:
    """Name the working cards of each repo that carry no vector (nemik:W2211).

    A card without a vector ranks unscored, so a round of the top N leaves it out, and the commit
    gate's round check then refuses any stack that works it (mtools:W2531, github-cb 2026-11-15).
    Marking it working does not change that; the vector does. One repo-level note names every
    such card (symbol "--", as a note does), so the page's per-card warning badges and their
    layout do not move for a card the check merely names.

    Args:
        merged: The merged queue graph.

    Returns:
        ("--", warning text) pairs by repo; a repo with no such card has none.

    """
    names: dict[str, list[str]] = {}
    for node in merged.subjects(OSLC_CM.state, NEMIK.Working):
        if merged.value(node, NEMIK.vector) is None:
            repo, _, symbol = ref(node).partition(":")
            names.setdefault(repo, []).append(symbol)
    return {
        repo: [
            (
                "--",
                UNVECTORED.format(cards=", ".join(sorted(symbols, key=_number))),
            )
        ]
        for repo, symbols in names.items()
    }


def _number(symbol: str) -> int:
    """Give the number of a symbol like W2531, so cards sort in number order.

    Returns:
        The integer after the W, or 0 when there is none.

    """
    digits = symbol.lstrip("W")
    return int(digits) if digits.isdigit() else 0
