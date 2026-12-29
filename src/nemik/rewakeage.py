# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: the wake-up decision in tree: a tick's age, and whether to nudge again.

A copy of mikemol.hooks.rewake (age_seconds, should_nudge, REWAKE_S), which mtools ported from
nemik's wake.py (nemik:W549, mtools:W1299) and wake.py imported back. The mikemol.* import is a
Codon wall; this copy removes it. The clock is an argument, never read here. A test holds both equal
to the library on a table.

nemik:W3165: where the library gives or takes None, a class of its own says what is absent: a text
that is no stamp is NoStamp, and a repo nobody nudged is NeverNudged.

nemik:W1957: a stamp is read by nemik.clock.instant. The pinned Codon's datetime has no zone and
refuses a text with an offset, so a reader made of it compiled there and failed when it was called.
The library takes every form that datetime.fromisoformat does, such as a date alone: that is NoStamp
here. No tick has it: each is a datetime's isoformat, by luthen's loop_liveness.
"""

from nemik.clock import UnreadableInstantError, instant

REWAKE_S = 30 * 60


class Age:
    """How long ago a stamp was."""

    seconds: float

    def __init__(self, seconds: float) -> None:
        """Hold the seconds, negative for a stamp in the future."""
        self.seconds = seconds


class NoStamp:
    """A text that is not a timestamp, so it has no age."""

    text: str

    def __init__(self, text: str) -> None:
        """Hold the text."""
        self.text = text


class Nudged:
    """When a repo was last nudged."""

    at: float

    def __init__(self, at: float) -> None:
        """Hold the unix seconds."""
        self.at = at


class NeverNudged:
    """A repo nobody has nudged."""

    repo: str

    def __init__(self, repo: str) -> None:
        """Hold the repo's name."""
        self.repo = repo


def age_of(last_tick: str, now: float) -> Age | NoStamp:
    """Say how long before `now` an ISO-8601 `last_tick` was.

    A stamp with no zone is read as UTC.

    Args:
        last_tick: The stamp.
        now: The moment to measure to, in epoch seconds.

    Returns:
        The age, or NoStamp when `last_tick` is empty or not a timestamp.

    """
    try:
        return Age(now - instant(last_tick))
    except UnreadableInstantError:
        return NoStamp(last_tick)


def should_nudge(
    last: Nudged | NeverNudged, now: float, rewake_s: int = REWAKE_S
) -> bool:
    """Say whether it is time to nudge again.

    Args:
        last: The last nudge.
        now: The moment to measure to, in epoch seconds.
        rewake_s: The seconds between nudges.

    Returns:
        True when it was never nudged or at least `rewake_s` seconds have passed.

    """
    if isinstance(last, Nudged):
        return now - last.at >= rewake_s
    return True
