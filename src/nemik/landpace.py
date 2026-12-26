# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W616, W3037: how often a repo lands cited work, learned from the text of its git log.

A commit cites a card with a whole `Waypoint: <symbol>` line of its message. This reads the log's
text and runs nothing: nemik.stalled, which asks git for it, is the one that does. The two were in
nemik.history, so every module that asks whether a card is stalled took in all of what reads
history (nemik:W3191).
"""

CITES = "Waypoint: "  # how a message's line that names a card starts
# git's --format for `epochs_in`: a record separator, the commit's epoch seconds, its message
LOG_FORMAT = "%x1e%ct%n%B"
RECORD = "\x1e"
TOGETHER = 60  # seconds: commits closer than this landed in one stack
LANDINGS_READ = 50  # the newest landings, which the interval is learned from
MIN_LANDINGS = 3  # fewer landings than this teach no land interval


class Cited:
    """The commits that cite each card of a repo whose log was read."""

    epochs: dict[str, list[int]]

    def __init__(self, epochs: dict[str, list[int]]) -> None:
        """Hold each cited symbol's commit times, newest first."""
        self.epochs = epochs


class LandPace:
    """How often a repo lands cited work."""

    interval: int

    def __init__(self, interval: int) -> None:
        """Hold the usual gap between two landings, in seconds, never under TOGETHER."""
        self.interval = interval


class NoPace:
    """A repo whose log was read and holds too few landings to learn a pace from."""

    landings: int

    def __init__(self, landings: int) -> None:
        """Hold how many landings there are."""
        self.landings = landings


def epochs_in(log: str) -> dict[str, list[int]]:
    """Read which card each commit of a log cites, and when.

    Args:
        log: What `git log --format=LOG_FORMAT` printed, newest commit first.

    Returns:
        The times in epoch seconds, newest first, of the commits that cite each symbol. A commit
        counts once for a card however often it names it.

    """
    found: dict[str, list[int]] = {}
    for entry in log.split(RECORD)[1:]:
        lines = entry.split("\n")
        cited = {line[len(CITES) :] for line in lines[1:] if line.startswith(CITES)}
        for symbol in cited:
            if symbol not in found:
                found[symbol] = []
            found[symbol].append(int(lines[0]))
    return found


def landings_of(times: list[int]) -> list[int]:
    """Find when a repo landed, from its commits' times: a stack lands its commits together.

    Args:
        times: Commit times in epoch seconds, oldest first.

    Returns:
        The time of each landing's first commit. A commit less than TOGETHER seconds after the one
        before it is of the same landing.

    """
    return [at for i, at in enumerate(times) if i == 0 or at - times[i - 1] >= TOGETHER]


def middle(values: list[int]) -> int:
    """Give the median of some whole numbers, rounded down between the two middle ones.

    Args:
        values: One or more numbers, none under zero.

    Returns:
        The median.

    """
    ordered = sorted(values)
    half = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[half]
    return (ordered[half - 1] + ordered[half]) // 2


def land_pace(log: Cited) -> LandPace | NoPace:
    """Learn how often a repo lands cited work, from the commits that cite its cards.

    nemik:W3037: the gap is between landings, not commits. Between commits its median was 0 or 1 in
    the repos that land most in stacks, nemik, mtools and luthen-observability, which read as no
    pace, so none of their working cards was ever called stalled.

    Args:
        log: The repo's cited commits.

    Returns:
        LandPace, with the median gap between the newest LANDINGS_READ landings; NoPace when there
        are fewer than MIN_LANDINGS.

    """
    times = sorted({at for cited in log.epochs.values() for at in cited})
    landed = landings_of(times)[-LANDINGS_READ:]
    if len(landed) < MIN_LANDINGS:
        return NoPace(len(landed))
    return LandPace(middle([landed[i + 1] - landed[i] for i in range(len(landed) - 1)]))
