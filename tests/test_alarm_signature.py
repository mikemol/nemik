# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2519: fires_between has no keyword-only marker, which the pinned Codon cannot parse."""

from datetime import UTC, datetime

from nemik.alarm import fires_between
from nemik.schedule import Schedule

START = datetime(2026, 1, 1, tzinfo=UTC)
END = datetime(2026, 1, 8, tzinfo=UTC)
TRIGGER = "-PT1H"


def test_no_parameter_of_fires_between_is_keyword_only() -> None:
    """A bare '*,' is a syntax error in the pinned Codon; the census counts it as a wall."""
    assert fires_between.__code__.co_kwonlyargcount == 0


def test_the_schedule_and_the_done_map_are_still_passed_by_name() -> None:
    """Callers name both, as before: the change retires the marker, not the call sites."""
    schedule = Schedule(dtstart="20260101T000000Z", rrule="FREQ=DAILY;COUNT=3")
    got = fires_between(
        TRIGGER, START, END, schedule=schedule, done={"20260102T000000Z": "x"}
    )
    assert all(isinstance(at, datetime) for at, _ in got)
    assert len(got) == len(fires_between(TRIGGER, START, END, schedule=schedule)) - 1
