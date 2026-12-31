# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W984: the stub of a retro for each episode of an alert that has cleared.

Pure: the store's export of ALERTS in, stubs out; asking the store is the caller's.

    clearings(export, now)          -> the episodes that ended, oldest end first
    alert_stub(episode, expected)   -> a Stub for one of them

The stub is a seed for the reviewer's retro, not a retro: the root, the delta and the findings are
left empty because only a reader of the work can fill them.

An alert that fired and cleared twice is two stubs. A gate refusal has its stub from the queue's
writer (--retro-scaffold). A card reopened from done has none, since the writer's --regressions
refuses that, and neither has a ruling that corrects a session: where one is recorded is the
writer's --warrant (mtools:W1384), and a warrant does not say that it corrects.
"""

# No `from __future__ import annotations`: Codon's as-written census cannot import it.
from nemik.clock import iso_of
from nemik.tracker import DICT, INT, LIST, parse_tree

# alert name, first and last time it was seen firing, in epoch seconds
Episode = tuple[str, int, int]
MS = 1000  # the store's timestamps are in milliseconds
# vmalert writes a firing alert each 60 s, and a missed round leaves 120. Of nemik's own alerts in
# the 30 days to 2026-12-31 no gap was between that and 900 s
QUIET_S = 300
NO_EXPECTATION = "no expectation was recorded before the trigger"


class Stub:
    """A retro seeded for one event: what it is of, what set it off and what was expected."""

    subject: str
    trigger: str
    precommit: str
    at: str

    def __init__(self, subject: str, trigger: str, precommit: str, at: str) -> None:
        """Hold the seeded fields; `at` is the time of the event."""
        self.subject = subject
        self.trigger = trigger
        self.precommit = precommit
        self.at = at


def firing_times(export: str) -> dict[str, list[int]]:
    """Read when each alert was seen firing.

    Args:
        export: One JSON object per line, {"metric": {...}, "values": [...], "timestamps": [...]},
            of ALERTS with alertstate="firing".

    Returns:
        alert name -> epoch seconds, in order. The series of one alert that differ in another
        label are one alert here; a line that is no series of an alert is skipped.

    """
    out: dict[str, list[int]] = {}
    for line in export.splitlines():
        try:
            tree = parse_tree(line)
        except ValueError:
            continue
        metric = tree.get(tree.root, "metric")
        stamps = tree.get(tree.root, "timestamps")
        if tree.kinds[metric] != DICT or tree.kinds[stamps] != LIST:
            continue
        name = tree.string(metric, "alertname")
        if name:
            mine = out.setdefault(name, [])
            for at in tree.kids[stamps]:
                if tree.kinds[at] == INT:
                    mine.append(tree.wholes[at] // MS)
    return {name: sorted(times) for name, times in out.items()}


def clearings(export: str, now: int) -> list[Episode]:
    """List the episodes that have ended: the alert was firing, and then was not for QUIET_S.

    Args:
        export: As for `firing_times`.
        now: The time of the export, in epoch seconds; an alert seen within QUIET_S of it still
            fires.

    Returns:
        The ended episodes, the oldest end first.

    """
    ended: list[tuple[int, str, int]] = []
    for name, times in firing_times(export).items():
        if not times:
            continue
        first = last = times[0]
        for at in [*times[1:], now]:
            if at - last > QUIET_S:
                ended.append((last, name, first))
                first = at
            last = at
    return [(name, first, last) for last, name, first in sorted(ended)]


def alert_stub(episode: Episode, expected: str) -> Stub:
    """Build the retro stub for one episode of an alert.

    Args:
        episode: One of `clearings`.
        expected: What the session expected of the alert before it cleared (empty if nothing was
            recorded, which the precommit then says rather than leaving blank).

    Returns:
        The stub: the alert as the subject, a trigger naming the episode, and the precommit.

    """
    name, first, last = episode
    return Stub(
        name,
        f"alert {name} cleared: it fired from {iso_of(first)} to {iso_of(last)}",
        f"as expected before the clearing: {expected or NO_EXPECTATION}",
        iso_of(last),
    )
