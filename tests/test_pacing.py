# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W327: arrival pacing as a token bucket over each repo's new cards."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from rdflib import Graph, Literal
from rdflib.namespace import DCTERMS

from nemik.adapter import waypoint_uri
from nemik.pacing import Pace, bucket, limits, paces

START = int(datetime(2026, 10, 1, tzinfo=UTC).timestamp())
MINUTE = 60
HOUR = 3600
DAY = 86400
BURST = 10
OVERDRAFT_FLOOR = 19


def test_within_the_burst_the_bucket_never_goes_over() -> None:
    """Within the burst the bucket never goes over."""
    stamps = [START + i * HOUR for i in range(10)]
    overdraft, level = bucket(
        stamps, rate=5, burst=10, start=START, now=START + 10 * HOUR
    )
    assert overdraft == pytest.approx(0.0, rel=0, abs=0)
    assert 0 < level <= BURST


def test_a_flood_past_the_burst_is_an_overdraft_that_refills_at_the_rate() -> None:
    """A flood past the burst is an overdraft that refills at the rate."""
    flood = [START + i * MINUTE for i in range(30)]  # 30 cards in half an hour
    overdraft, _ = bucket(flood, rate=10, burst=10, start=START, now=START + HOUR)
    assert overdraft > OVERDRAFT_FLOOR  # 30 taken from a bucket of 10, barely refilled
    later = bucket(flood, rate=10, burst=10, start=START, now=START + 3 * DAY)[1]
    assert later == pytest.approx(10.0)  # three days at 10 a day refill it to the burst


def test_the_window_is_of_days_and_a_stamp_that_cannot_be_read_is_left_out() -> None:
    """The first second of the window counts and the one before does not, nor does 21:4x."""
    g = Graph()
    stamps = [
        "2026-10-01T00:00:00Z",
        "2026-09-30T23:59:59Z",
        "2026-10-02T00:00:00+00:00",
        "2026-10-02T21:4xZ",
        "2026-10-03T00:00:01Z",
    ]
    for n, stamp in enumerate(stamps):
        g.add((waypoint_uri("a", f"W{n}"), DCTERMS.created, Literal(stamp)))
    assert paces(g, START + 2 * DAY, 1.0, 5.0, 2) == [Pace("a", 2, 0.0, 5.0)]


def test_the_declared_table_is_read_and_defaults_otherwise() -> None:
    """The declared table is read and defaults otherwise."""
    assert limits("[pacing]\nrate = 3\nburst = 7\nwindow_days = 2\n") == (3.0, 7.0, 2)
    assert limits("") == (50.0, 150.0, 14)
