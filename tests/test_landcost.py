# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2360: a landing's forecast is the median of those before it, and its error is kept."""

import pytest

from nemik.landcost import FEWEST, joined, judged, median, typical_miss


def test_a_landing_takes_the_readings_since_the_one_before_it() -> None:
    """A reading at a landing's own second is its own, and one after the last is nobody's yet."""
    readings = [(1, 5.0), (10, 7.0), (11, 1.0), (20, 2.0), (21, 100.0)]
    assert joined([20, 10], readings, 0) == [(10, 12.0), (20, 3.0)]
    assert joined([10], readings, 1) == [(10, 7.0)]


def test_a_landing_with_no_reading_is_absent_and_not_free() -> None:
    """The gates of late December sent nothing; read as zero, they would forecast free landings."""
    assert joined([10, 20, 30], [(5, 4.0), (25, 6.0)], 0) == [(10, 4.0), (30, 6.0)]
    assert joined([10], [(5, 0.0)], 0) == [(10, 0.0)]


def test_the_median_is_the_middle_or_the_mean_of_two() -> None:
    """The order given does not matter, and no value has no median."""
    assert median([9.0, 1.0, 4.0]) == pytest.approx(4.0)
    assert median([9.0, 1.0, 4.0, 2.0]) == pytest.approx(3.0)
    with pytest.raises(ValueError, match="no values"):
        median([])


def test_a_forecast_reads_only_what_landed_before() -> None:
    """MUTANT: a median that takes the landing itself in is moved by its cost, and fails here."""
    costs = [(at, float(at)) for at in range(1, FEWEST + 1)]
    assert judged(costs) == []
    first, second = judged([*costs, (9, 1000.0), (10, 3.0)])
    assert (first.at, first.forecast, first.spent) == (9, 4.5, 1000.0)
    assert (second.at, second.forecast, second.spent) == (10, 5.0, 3.0)
    assert first.error() == pytest.approx(995.5)
    assert second.error() == pytest.approx(-2.0)


def test_a_miss_counts_the_same_either_way() -> None:
    """An error below zero and one above do not cancel out."""
    costs = [(at, 10.0) for at in range(FEWEST)]
    rows = judged([*costs, (8, 14.0), (9, 6.0)])
    assert typical_miss(rows) == pytest.approx(4.0)
    with pytest.raises(ValueError, match="no values"):
        typical_miss([])
