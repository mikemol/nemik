# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3269: UTC instants as text and as epoch seconds, by hand and with no calendar library.

The pinned Codon has no datetime.UTC and no time.strftime, and its datetime.fromisoformat rejects
any offset (nemik:W1719). There were three readers of such a text here, and they did not agree:
one took a time at +02:00 for one at Z, and two gave a number for a 30th of February.

A text that is no such instant raises UnreadableInstantError. It is never a number that stands for
none, which a caller can compare with a time and not notice: what an unreadable stamp means is
each caller's to say.
"""

import time

EPOCH_YEAR = 1970
DAYS_PER_400_YEARS = 146097
DAYS_0000_TO_EPOCH = 719468  # from 0000-03-01, as each year starts in March here
MONTHS = 12
MARCH = 3
FEBRUARY = 2
WRAP = 10  # the March-based index of January, which belongs to the next civil year
DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
INSTANT_LENGTH = 19
# (start, end) of year, month, day, hour, minute, second in `YYYY-MM-DDTHH:MM:SS`
FIELD_SPANS = [(0, 4), (5, 7), (8, 10), (11, 13), (14, 16), (17, 19)]
SEPARATORS = [(4, "-"), (7, "-"), (10, "T"), (13, ":"), (16, ":")]
HOURS = 24
MINUTES = 60
SECONDS = 60
SECONDS_PER_DAY = 86400
OFFSET = len("+HH:MM")


class UnreadableInstantError(ValueError):
    """A text is not a UTC instant that nemik reads."""

    def __init__(self, text: str, why: str) -> None:
        """Say which text, and what is wrong with it."""
        super().__init__(f"not a UTC stamp: {text} ({why})")


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _fields(text: str, body: str) -> list[int]:
    # The six numbers of `YYYY-MM-DDTHH:MM:SS`; `text` is the whole stamp, for the error
    shaped = len(body) == INSTANT_LENGTH
    if not shaped or any(body[at] != sep for at, sep in SEPARATORS):
        raise UnreadableInstantError(text, "not YYYY-MM-DDTHH:MM:SS")
    numbers: list[int] = []
    for start, end in FIELD_SPANS:
        value = 0
        for char in body[start:end]:
            if char < "0" or char > "9":
                raise UnreadableInstantError(text, "not all digits 0 to 9")
            value = value * 10 + (ord(char) - ord("0"))
        numbers.append(value)
    return numbers


def _days(text: str, year: int, month: int, day: int) -> int:
    # Days from 1970-01-01 to a date that the calendar has
    if year < EPOCH_YEAR:
        raise UnreadableInstantError(text, "before 1970")
    if month < 1 or month > MONTHS:
        raise UnreadableInstantError(text, "no such month")
    leap = 1 if month == FEBRUARY and _is_leap(year) else 0
    if day < 1 or day > DAYS_IN_MONTH[month - 1] + leap:
        raise UnreadableInstantError(text, "no such day")
    # days from civil (Howard Hinnant), the year starting in March
    shifted = year - (1 if month < MARCH else 0)
    era = shifted // 400
    year_of_era = shifted - era * 400
    day_of_year = (153 * (month + (-3 if month >= MARCH else 9)) + 2) // 5 + day - 1
    day_of_era = year_of_era * 365 + year_of_era // 4 - year_of_era // 100 + day_of_year
    return era * DAYS_PER_400_YEARS + day_of_era - DAYS_0000_TO_EPOCH


def epoch_seconds(text: str) -> int:
    """Read a UTC instant `YYYY-MM-DDTHH:MM:SS` ending in `Z` or `+00:00` as epoch seconds.

    Returns:
        Seconds since 1970-01-01T00:00:00Z.

    Raises:
        UnreadableInstantError: For anything else: another offset, a fraction, a naive time, a
            date or an hour that there is not, or a year before 1970.

    """
    if text.endswith("Z"):
        body = text[:-1]
    elif text.endswith("+00:00"):
        body = text[:-6]
    else:
        raise UnreadableInstantError(text, "it does not end in Z or +00:00")
    year, month, day, hour, minute, second = _fields(text, body)
    if hour >= HOURS or minute >= MINUTES or second >= SECONDS:
        raise UnreadableInstantError(text, "no such time of day")
    days = _days(text, year, month, day)
    return days * SECONDS_PER_DAY + hour * 3600 + minute * 60 + second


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
    """Read a stamp of any offset as epoch seconds; one that names no offset is in UTC.

    It takes YYYY-MM-DDTHH:MM:SS, with a fraction or none, and `Z`, an offset or neither: what git
    and datetime.isoformat write. `epoch_seconds` is the strict reader, for a stamp of nemik's own.
    A text that is no such stamp raises UnreadableInstantError.

    Returns:
        Seconds since 1970-01-01T00:00:00Z, with the fraction.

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


def iso_of(epoch: int) -> str:
    """Write epoch seconds as an ISO UTC stamp (`YYYY-MM-DDTHH:MM:SSZ`).

    Returns:
        The stamp.

    """
    days, rest = divmod(epoch, SECONDS_PER_DAY)
    z = days + DAYS_0000_TO_EPOCH
    era = z // DAYS_PER_400_YEARS
    doe = z - era * DAYS_PER_400_YEARS
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    day = doy - (153 * mp + 2) // 5 + 1
    month = mp + (3 if mp < WRAP else -9)
    year = yoe + era * 400 + (1 if month < MARCH else 0)
    hour, rest = divmod(rest, 3600)
    minute, second = divmod(rest, 60)
    return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}Z"


def utc_stamp() -> str:
    """Write the current time as a run's stamp.

    Returns:
        The UTC time to the second, YYYY-MM-DDTHH:MM:SSZ.

    """
    return iso_of(int(time.time()))
