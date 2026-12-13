# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: the wake-up decision in tree: a tick's age, and whether to nudge again.

A copy of mikemol.hooks.rewake (age_seconds, should_nudge, REWAKE_S), which mtools ported from
nemik's wake.py (nemik:W549, mtools:W1299) and wake.py imported back. The mikemol.* import is a
Codon wall; this copy removes it. The clock is an argument, never read here. A missing stamp is an
empty string and a missing nudge time is a negative number, so no Optional crosses the seam. A test
holds both equal to the library on a table. Codon has no `datetime.UTC`, so a stamp with no zone is
read as UTC by appending the zero offset to its text, and `parse` raises where the library returns
None, because Codon cannot form `datetime | None`.
"""

from datetime import datetime

REWAKE_S = 30 * 60
ZERO_OFFSET = "+00:00"


def parse(last_tick: str) -> datetime:
    """Read an ISO-8601 stamp as a UTC-aware time; empty or bad text is a ValueError.

    Returns:
        The time.

    """
    then = datetime.fromisoformat(last_tick)
    if then.tzinfo is None:
        then = datetime.fromisoformat(last_tick + ZERO_OFFSET)
    return then


def age_known(last_tick: str) -> bool:
    """Say whether `last_tick` reads as a timestamp, so age_seconds' answer is an age.

    Returns:
        True when the text parses.

    """
    try:
        parse(last_tick)
    except ValueError:
        return False
    return True


def age_seconds(last_tick: str, now: datetime) -> float:
    """Say how many seconds before `now` an ISO-8601 `last_tick` was.

    A stamp with no zone is read as UTC.

    Args:
        last_tick: The stamp, or an empty string.
        now: The moment to measure to.

    Returns:
        The age in seconds (negative for a stamp in the future), or -1.0 - and only then - when
        `last_tick` is empty or not a timestamp; use age_known to tell that from a real age.

    """
    try:
        seen = parse(last_tick)
    except ValueError:
        return -1.0
    return now.timestamp() - seen.timestamp()


def should_nudge(last_nudged: float, now: datetime, rewake_s: int = REWAKE_S) -> bool:
    """Say whether it is time to nudge again.

    Args:
        last_nudged: Unix seconds of the last nudge, or a negative number for never.
        now: The moment to measure to.
        rewake_s: The seconds between nudges.

    Returns:
        True when it was never nudged or at least `rewake_s` seconds have passed.

    """
    if last_nudged < 0:
        return True
    return now.timestamp() - last_nudged >= rewake_s
