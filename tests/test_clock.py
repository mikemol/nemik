# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3269: a UTC stamp is read and written as datetime does, or refused with the reason."""

import time
from datetime import UTC, datetime

import pytest

from nemik.clock import (
    UnreadableInstantError,
    epoch_seconds,
    instant,
    iso_of,
    utc_stamp,
)


@pytest.mark.parametrize("ending", ["Z", "+00:00", "-04:00", "+05:30", "+23:59"])
@pytest.mark.parametrize("fraction", ["", ".5", ".250000", ".999999"])
def test_any_offset_is_read_as_datetime_reads_it(fraction: str, ending: str) -> None:
    """nemik:W3296: git writes the zone of its author, and isoformat a fraction."""
    text = f"2026-12-13T15:00:01{fraction}{ending}"
    assert instant(text) == pytest.approx(datetime.fromisoformat(text).timestamp())


def test_a_stamp_that_names_no_offset_is_in_utc() -> None:
    """It is what each caller did by hand to a naive datetime."""
    assert instant("2026-10-08T12:00:00") == epoch_seconds("2026-10-08T12:00:00Z")


@pytest.mark.parametrize(
    ("text", "why"),
    [
        ("2026-10-08T12:00:00+24:00", "no such offset"),
        ("2026-10-08T12:00:00+01:60", "no such offset"),
        ("2026-10-08T12:00:00+0x:00", "not all digits 0 to 9"),
        ("2026-10-08T12:00:00.Z", "not all digits 0 to 9"),
        ("2026-02-30T12:00:00-04:00", "no such day"),
        ("2026-10-08", "not YYYY-MM-DDTHH:MM:SS"),
        ("", "not YYYY-MM-DDTHH:MM:SS"),
    ],
)
def test_a_text_that_is_no_instant_is_refused_by_instant_too(
    text: str, why: str
) -> None:
    """A date alone names a day, and which of its instants is the caller's to say."""
    with pytest.raises(UnreadableInstantError, match=why):
        instant(text)


FORM = "%Y-%m-%dT%H:%M:%SZ"
# the epoch, the last second of a year, a leap day, a century that is no leap year, and a fraction
MOMENTS = [0.0, 1798761599.0, 1709164800.0, 4107542400.0, 1798447073.999]
INSTANTS = [
    "1970-01-01T00:00:00",
    "1999-12-31T23:59:59",
    "2000-02-29T00:00:00",
    "2023-02-28T23:59:59",
    "2024-02-29T12:30:45",
    "2026-10-08T12:00:00",
    "2026-12-31T23:59:59",
    "2100-03-01T00:00:00",
    "2400-02-29T06:07:08",
]
FULLWIDTH_YEAR = (
    "".join(chr(0xFF10 + digit) for digit in (2, 0, 2, 6)) + "-10-08T12:00:00Z"
)
ENDING = "does not end in Z or"
SHAPE = "not YYYY-MM-DDTHH:MM:SS"
REFUSED = [
    ("", ENDING),
    ("yesterday", ENDING),
    ("2026-10-08T12:00:00", ENDING),
    ("2026-10-08T12:00:00+01:00", ENDING),
    ("2026-10-08T12:00:00.5Z", SHAPE),
    ("2026-10-08 12:00:00Z", SHAPE),
    ("2026-10-08T12:00Z", SHAPE),
    ("2026-13-08T12:00:00Z", "no such month"),
    ("2026-00-08T12:00:00Z", "no such month"),
    ("2026-10-00T12:00:00Z", "no such day"),
    ("2026-02-29T12:00:00Z", "no such day"),
    ("2026-04-31T12:00:00Z", "no such day"),
    ("2026-10-08T24:00:00Z", "no such time of day"),
    ("2026-10-08T12:60:00Z", "no such time of day"),
    ("2026-10-08T12:00:60Z", "no such time of day"),
    ("1969-12-31T23:59:59Z", "before 1970"),
    ("2026-1x-08T12:00:00Z", "not all digits 0 to 9"),
    (FULLWIDTH_YEAR, "not all digits 0 to 9"),
]


@pytest.mark.parametrize("moment", MOMENTS)
def test_the_stamp_is_the_one_datetime_wrote(
    moment: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The oracle is datetime, which wrote the stamp before; a fraction is dropped, not rounded."""
    monkeypatch.setattr(time, "time", lambda: moment)
    assert utc_stamp() == datetime.fromtimestamp(moment, UTC).strftime(FORM)


@pytest.mark.parametrize("naive", INSTANTS)
def test_an_instant_is_read_as_datetime_reads_it_and_written_back(naive: str) -> None:
    """Both endings that a writer of UTC may use."""
    want = int(datetime.fromisoformat(naive).replace(tzinfo=UTC).timestamp())
    assert epoch_seconds(naive + "Z") == want
    assert epoch_seconds(naive + "+00:00") == want
    assert iso_of(want) == naive + "Z"


@pytest.mark.parametrize(("text", "why"), REFUSED)
def test_any_other_text_raises_and_says_why(text: str, why: str) -> None:
    """It is a ValueError too, for a reader that refuses a whole file by one."""
    with pytest.raises(UnreadableInstantError, match=why) as raised:
        epoch_seconds(text)
    assert isinstance(raised.value, ValueError)
    assert str(raised.value).startswith(f"not a UTC stamp: {text} (")
