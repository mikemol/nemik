# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: the wake-up decision in tree: a tick's age, and whether to nudge again.

A copy of mikemol.hooks.rewake (age_seconds, should_nudge, REWAKE_S), which mtools ported from
nemik's wake.py (nemik:W549, mtools:W1299) and wake.py imported back. The mikemol.* import is a
Codon wall; this copy removes it. The clock is an argument, never read here. A test holds both equal
to the library on a table.

nemik:W3165: where the library gives or takes None, a class of its own says what is absent: a text
that is no stamp is NoStamp, and a repo nobody nudged is NeverNudged.

nemik:W1957: a stamp is read by nemik.clock. The pinned Codon's datetime has no zone and refuses a
text with an offset, so a reader made of it compiled there and failed when it was called. This one
takes YYYY-MM-DDTHH:MM:SS, with a fraction or none, and Z, an offset or neither, which is UTC. The
library takes every form that datetime.fromisoformat does, such as a date alone: that is NoStamp
here. No tick has it: each is a datetime's isoformat, by luthen's loop_liveness.
"""

from nemik.clock import UnreadableInstantError, epoch_seconds

REWAKE_S = 30 * 60
OFFSET = len("+HH:MM")
HOURS = 24
MINUTES = 60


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


def _number(text: str, digits: str) -> int:
    # The whole number that `digits`, a part of the stamp `text`, writes
    if len(digits) == 0 or any(char < "0" or char > "9" for char in digits):
        raise UnreadableInstantError(text, "not all digits 0 to 9")
    return int(digits)


def _offset_seconds(text: str, offset: str) -> int:
    # The seconds that `offset`, the end +HH:MM or -HH:MM of the stamp `text`, is east of UTC
    hours, minutes = _number(text, offset[1:3]), _number(text, offset[4:])
    if hours >= HOURS or minutes >= MINUTES:
        raise UnreadableInstantError(text, "no such offset")
    seconds = hours * 3600 + minutes * 60
    return -seconds if offset[0] == "-" else seconds


def instant(text: str) -> float:
    """Read a stamp as unix seconds; one that names no offset is in UTC.

    A text that is no such stamp raises nemik.clock's UnreadableInstantError.

    Returns:
        The seconds.

    """
    body, east = text, 0
    end = text[-OFFSET:]
    if text.endswith("Z"):
        body = text[:-1]
    elif len(end) == OFFSET and end[0] in "+-" and end[3] == ":":
        body, east = text[:-OFFSET], _offset_seconds(text, end)
    whole, point, fraction = body.partition(".")
    seconds = float(epoch_seconds(whole + "Z") - east)
    if point:
        seconds += _number(text, fraction) / 10.0 ** len(fraction)
    return seconds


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
