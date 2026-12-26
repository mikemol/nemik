# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W616, W617, W682: a working card that looks stalled, or whose progress is invisible.

el-openglo:W558 sat `working` for a day with no children while about twenty commits landed under
it (operator 2026-10-17: "it looks stalled, and I'm not seeing any predictive power").
Two readings of the same two facts, a card's last_worked time and the commits that cite it with a
`Waypoint:` trailer:
- STALLED: its last activity is older than the repo's learned land interval (the median gap between
  its landings of cited commits, times FACTOR) and no commit has cited it since;
- PROGRESS INVISIBLE: the same staleness, yet commits citing it keep landing: the work moves but the
  card does not show it, so atomize it into children that do.
A card that a queued or gating commit stack names (mikemol-commit --in-gate) is never either: it is
in the gate, whatever the gate's length.

nemik:W3037: a repo that cannot be judged says so and why, since silence reads as no stalled card.
A repo with more than ROWS_AT_MOST stale cards gets one row for them all.
"""

from datetime import datetime

from mikemol.procrun.proc import capture_bytes

from nemik._typing import TYPE_CHECKING
from nemik.adapter import NEMIK, OSLC_CM
from nemik.blocks import ref
from nemik.landpace import CITES, LOG_FORMAT, Cited, NoPace, epochs_in, land_pace

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from rdflib import Graph

    Asks = Callable[[Path], set[str]]  # names the cards of a repo that are in the gate

FAMILIES = ("nemik_working_stale", "nemik_working_unjudged")


class HistoryUnread:
    """A repo whose log git could not give, which is not a repo where no commit cites a card."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold what stopped the read."""
        self.why = why


def cited_epochs(repo: Path) -> Cited | HistoryUnread:
    """List when commits cited each card of a repo, from one read of its log (nemik:W616, W2949).

    One `git log` a card cost nemik-check 321 processes and 19 s of wall time on 2026-12-25, which
    its own CPU time did not show; one a repo costs 8 and 1.4 s.

    Args:
        repo: The repo's working directory.

    Returns:
        Cited, by symbol, from the commits whose message names one in a whole line; HistoryUnread
        when git gave no log. No git at all is no log too: the pod's image has none (nemik:W572).

    """
    log = ["log", "-E", f"--grep=^{CITES}", f"--format={LOG_FORMAT}"]
    try:
        done = capture_bytes(["git", "-C", str(repo), *log])
    except OSError as err:
        return HistoryUnread(f"git did not start for {repo}: {err}")
    if done.returncode != 0:
        return HistoryUnread(f"git gave no log for {repo}")
    return Cited(epochs_in(done.stdout.decode()))


# A card is stale after this many land intervals without activity: one interval alone would flag
# every card worked an hour ago in a repo that lands every twenty minutes.
FACTOR = 4
ROWS_AT_MOST = 10  # stale cards told of one by one; more get one row between them
OLDEST_SHOWN = 5  # how many of them that row names
HOUR = 3600
DAY = 86400


class Stale:
    """A working card that has been quiet too long for its repo's pace."""

    symbol: str
    idle: int
    said: str

    def __init__(self, symbol: str, idle: int, said: str) -> None:
        """Hold the card, the seconds since it was last worked, and `stalled` or `invisible`."""
        self.symbol = symbol
        self.idle = idle
        self.said = said


class Judged:
    """A repo whose working cards were judged, though it may have no stale one."""

    interval: int
    stale: list[Stale]

    def __init__(self, interval: int, stale: list[Stale]) -> None:
        """Hold the repo's land interval in seconds and its stale cards."""
        self.interval = interval
        self.stale = stale


class NotJudged:
    """A repo whose working cards could not be judged, which is not a repo with none stale."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold what was missing."""
        self.why = why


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
    hours = idle // HOUR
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


def many(judged: Judged) -> str:
    """Word the one warning of a repo with many stale cards.

    Returns:
        How many there are, the longest quiet of them, and the command that lists them.

    """
    quiet = [(card.idle, card.symbol) for card in judged.stale]
    oldest = sorted(quiet, reverse=True)[:OLDEST_SHOWN]
    named = ", ".join(f"{symbol} ({idle // HOUR} h)" for idle, symbol in oldest)
    invisible = len([card for card in judged.stale if card.said == "invisible"])
    days = f"{FACTOR * judged.interval / DAY:.3f}"
    cited = f" ({invisible} still cited by commits: atomize those)"
    return (
        f"{len(quiet)} working cards look stalled{cited if invisible else ''}, each quiet for "
        f"over {FACTOR} land intervals of {judged.interval // 60} min; the longest are {named}. "
        "Work each, return it to ready, or block it on what it waits for; mikemol-paths-forward "
        f"--state .claude/paths-forward.json --working-stale {days} lists them"
    )


def judge(root: Path, merged: Graph, now: int) -> dict[str, Judged | NotJudged]:
    """Judge the working cards of every repo that has one outside the commit gate.

    Args:
        root: The directory holding the repos.
        merged: The merged queue graph. A card marked nemik:inGate is left out; in a graph nobody
            marked, a card in the gate reads as stalled (nemik:W3135).
        now: The current time in epoch seconds.

    Returns:
        Judged or NotJudged by repo; a repo with no such card has no entry.

    """
    cards: dict[str, list[tuple[str, int]]] = {}
    for node in merged.subjects(OSLC_CM.state, NEMIK.Working):
        stamp = merged.value(node, NEMIK.lastWorked)
        if stamp is None or merged.value(node, NEMIK.inGate) is not None:
            continue
        repo, _, symbol = ref(node).partition(":")
        worked = int(datetime.fromisoformat(str(stamp)).timestamp())
        cards.setdefault(repo, []).append((symbol, worked))
    return {
        repo: _judge_repo(root / repo, working, now) for repo, working in cards.items()
    }


def _judge_repo(
    repo: Path, working: list[tuple[str, int]], now: int
) -> Judged | NotJudged:
    log = cited_epochs(repo)
    if isinstance(log, HistoryUnread):
        return NotJudged("git gives no history for the repo")
    pace = land_pace(log)
    if isinstance(pace, NoPace):
        return NotJudged(
            f"its history holds {pace.landings} landing(s) that cite a card, too few for a pace"
        )
    stale: list[Stale] = []
    for symbol, worked in working:
        said = verdict(now, worked, log.epochs.get(symbol, []), pace.interval)
        if said != "ok":
            stale.append(Stale(symbol, now - worked, said))
    return Judged(pace.interval, stale)


def findings(root: Path, merged: Graph, now: int) -> dict[str, list[tuple[str, str]]]:
    """Write what `judge` finds as warnings.

    Args:
        root: The directory holding the repos.
        merged: The merged queue graph, in which the survey has marked the cards that a queued or
            gating commit stack names; check.survey does not call this for one it did not mark.
        now: The current time in epoch seconds.

    Returns:
        (symbol, warning text) pairs by repo: a row for each stale card, or one row, of symbol
        "--", for more than ROWS_AT_MOST of them or for a repo that could not be judged.

    """
    found: dict[str, list[tuple[str, str]]] = {}
    for repo, seen in judge(root, merged, now).items():
        if isinstance(seen, NotJudged):
            said = f"no working card here is judged for stalling: {seen.why}"
            found[repo] = [("--", said)]
        elif len(seen.stale) > ROWS_AT_MOST:
            found[repo] = [("--", many(seen))]
        elif seen.stale:
            found[repo] = [
                (card.symbol, text(card.said, card.idle, seen.interval))
                for card in seen.stale
            ]
    return found


def lines(root: Path, merged: Graph, now: int, asks: Asks) -> list[str]:
    """Print how many working cards of each repo are stale, as Prometheus text (nemik:W3037).

    It costs one git log a repo, and one question to the commit gate for a repo with a stale card.

    Args:
        root: The directory holding the repos.
        merged: The merged queue graph, which need not be marked.
        now: The current time in epoch seconds.
        asks: Names the cards of a repo that a queued or gating commit stack carries.

    Returns:
        The lines of both FAMILIES. A repo that could not be judged has a nemik_working_unjudged
        of 1 and no nemik_working_stale, since a 0 would read as a repo with none.

    """
    seen = judge(root, merged, now)
    counts = ["# TYPE nemik_working_stale gauge"]
    unjudged = ["# TYPE nemik_working_unjudged gauge"]
    repos = {ref(node).partition(":")[0] for node in merged.subjects(OSLC_CM.state)}
    for repo in sorted(repos):
        found = seen.get(repo, Judged(0, []))
        tag = f'{{repo="{repo}"}}'
        if isinstance(found, NotJudged):
            unjudged.append(f"nemik_working_unjudged{tag} 1")
            continue
        gating = asks(root / repo) if found.stale else set[str]()
        late = [card for card in found.stale if card.symbol not in gating]
        counts.append(f"nemik_working_stale{tag} {len(late)}")
        unjudged.append(f"nemik_working_unjudged{tag} 0")
    return counts + unjudged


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
