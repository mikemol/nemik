# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1958: nemik.rewakeage decides as mikemol.hooks.rewake does."""

from datetime import UTC, datetime

from mikemol.hooks import rewake

from nemik import rewakeage

NOW = datetime(2026, 12, 13, 16, 0, 0, tzinfo=UTC)
STAMPS = (
    "",
    "not a stamp",
    "2026-12-13T15:00:00Z",
    "2026-12-13T15:00:00+00:00",
    "2026-12-13T15:00:00",
    "2026-12-13T17:30:00+00:00",
    "2026-12-13T16:00:00+00:00",
    "2026-12-13T12:00:00-04:00",
)
NUDGED = (None, 0.0, 1.0, NOW.timestamp(), NOW.timestamp() - 1799.0)
NUDGED_EDGE = (NOW.timestamp() - 1800.0, NOW.timestamp() - 1801.0)


def test_the_constant_is_the_librarys() -> None:
    """Thirty minutes, as mtools states it."""
    assert rewakeage.REWAKE_S == rewake.REWAKE_S


def test_age_seconds_equals_the_library_and_a_bad_stamp_is_unknown() -> None:
    """Each stamp reads the same age; an empty or bad one is None there and unknown here."""
    for stamp in STAMPS:
        theirs = rewake.age_seconds(stamp, NOW)
        ours = rewakeage.age_seconds(stamp, NOW)
        assert rewakeage.age_known(stamp) == (theirs is not None)
        if theirs is None:
            assert ours < 0
        else:
            assert ours == theirs
    assert rewake.age_seconds(None, NOW) is None


def test_should_nudge_equals_the_library_at_every_edge() -> None:
    """Never nudged, long ago, just now and exactly the interval all agree."""
    for last in (*NUDGED, *NUDGED_EDGE):
        theirs = rewake.should_nudge(last, NOW)
        ours = rewakeage.should_nudge(-1.0 if last is None else last, NOW)
        assert ours == theirs
    assert rewakeage.should_nudge(NOW.timestamp() - 10.0, NOW, 5)
    assert not rewakeage.should_nudge(NOW.timestamp() - 10.0, NOW, 60)
