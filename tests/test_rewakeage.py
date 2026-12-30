# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: nemik.rewakeage decides as mikemol.hooks.rewake does."""

from datetime import UTC, datetime

from mikemol.hooks import rewake

from nemik import rewakeage
from nemik.rewakeage import Age, NeverNudged, NoStamp, Nudged

LIBRARY_NOW = datetime(2026, 12, 13, 16, 0, 0, tzinfo=UTC)
NOW = LIBRARY_NOW.timestamp()  # ours takes unix seconds, the library a datetime
STAMPS = (
    "2026-12-13T15:00:00Z",
    "2026-12-13T15:00:00+00:00",
    "2026-12-13T15:00:00",
    "2026-12-13T17:30:00+00:00",
    "2026-12-13T16:00:00+00:00",
    "2026-12-13T12:00:00-04:00",
    "2026-12-13T16:00:01+00:00",
    "2026-12-13T15:59:59.5+00:00",
    "2026-12-13T15:00:00.250000Z",
    "2026-12-13T21:30:00.75+05:30",
    "2026-12-14T01:00:00+23:59",
)
NO_STAMPS = (
    "",
    "not a stamp",
    "2026-02-30T00:00:00Z",
    "2026-12-13T15:00:00+24:00",
    "2026-12-13T15:00:00+0x:00",
    "2026-12-13T15:00:00.1x",
)
# what the library reads and this reader does not, by choice: no tick is written so
NARROWER = (
    "2026-12-13",
    "2026-12-13T15:00",
    "20261213T150000Z",
    "2026-12-13 15:00:00",
)
# a dot with no digit: CPython 3.14.4 reads it and 3.14.7 does not, so only our answer is held
DOT_ALONE = "2026-12-13T15:00:00.Z"
NUDGED = (0.0, 1.0, NOW, NOW - 1799.0)
NUDGED_EDGE = (NOW - 1800.0, NOW - 1801.0)


def test_the_constant_is_the_librarys() -> None:
    """Thirty minutes, as mtools states it."""
    assert rewakeage.REWAKE_S == rewake.REWAKE_S


def test_the_age_of_a_stamp_equals_the_librarys() -> None:
    """The last stamp is one second ahead: its age is -1, which once meant there was none."""
    for stamp in STAMPS:
        ours = rewakeage.age_of(stamp, NOW)
        assert isinstance(ours, Age)
        assert ours.seconds == rewake.age_seconds(stamp, LIBRARY_NOW)


def test_a_text_that_is_no_stamp_has_no_age() -> None:
    """Where the library answers None, the class says so and keeps the text."""
    for text in NO_STAMPS:
        assert rewake.age_seconds(text, LIBRARY_NOW) is None
        ours = rewakeage.age_of(text, NOW)
        assert isinstance(ours, NoStamp)
        assert ours.text == text


def test_a_form_that_no_tick_has_is_no_stamp_here() -> None:
    """The library reads each of these; a repo that sent one would have no age, and be seen so."""
    for text in NARROWER:
        assert rewake.age_seconds(text, LIBRARY_NOW) is not None
        assert isinstance(rewakeage.age_of(text, NOW), NoStamp)
    assert isinstance(rewakeage.age_of(DOT_ALONE, NOW), NoStamp)


def test_should_nudge_equals_the_library_at_every_edge() -> None:
    """Never nudged, long ago, just now and exactly the interval all agree."""
    assert rewake.should_nudge(None, LIBRARY_NOW)
    assert rewakeage.should_nudge(NeverNudged("a"), NOW)
    for last in (*NUDGED, *NUDGED_EDGE):
        ours = rewakeage.should_nudge(Nudged(last), NOW)
        assert ours == rewake.should_nudge(last, LIBRARY_NOW)
    assert rewakeage.should_nudge(Nudged(NOW - 10.0), NOW, 5)
    assert not rewakeage.should_nudge(Nudged(NOW - 10.0), NOW, 60)
