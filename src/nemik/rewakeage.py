# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: the wake-up decision in tree: a tick's age, and whether to nudge again.

A copy of mikemol.hooks.rewake (age_seconds, should_nudge, REWAKE_S), which mtools ported from
nemik's wake.py (nemik:W549, mtools:W1299) and wake.py imported back. The mikemol.* import is a
Codon wall; this copy removes it. The clock is an argument, never read here. A test holds both equal
to the library on a table.

nemik:W3165: where the library gives or takes None, a class of its own says what is absent: a text
that is no stamp is NoStamp, and a repo nobody nudged is NeverNudged. Codon has no `datetime.UTC`,
so a stamp with no zone is read as UTC by appending the zero offset to its text.
"""

from datetime import datetime

REWAKE_S = 30 * 60
ZERO_OFFSET = "+00:00"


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


def parse(last_tick: str) -> datetime:
    """Read an ISO-8601 stamp as a UTC-aware time; empty or bad text is a ValueError.

    Returns:
        The time.

    """
    then = datetime.fromisoformat(last_tick)
    if then.tzinfo is None:
        then = datetime.fromisoformat(last_tick + ZERO_OFFSET)
    return then


def age_of(last_tick: str, now: datetime) -> Age | NoStamp:
    """Say how long before `now` an ISO-8601 `last_tick` was.

    A stamp with no zone is read as UTC.

    Args:
        last_tick: The stamp.
        now: The moment to measure to.

    Returns:
        The age, or NoStamp when `last_tick` is empty or not a timestamp.

    """
    try:
        seen = parse(last_tick)
    except ValueError:
        return NoStamp(last_tick)
    return Age(now.timestamp() - seen.timestamp())


def should_nudge(
    last: Nudged | NeverNudged, now: datetime, rewake_s: int = REWAKE_S
) -> bool:
    """Say whether it is time to nudge again.

    Args:
        last: The last nudge.
        now: The moment to measure to.
        rewake_s: The seconds between nudges.

    Returns:
        True when it was never nudged or at least `rewake_s` seconds have passed.

    """
    if isinstance(last, Nudged):
        return now.timestamp() - last.at >= rewake_s
    return True
