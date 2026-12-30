# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2360: what a landing is forecast to cost, and how far each forecast was off.

A landing's cost is the CPU-seconds its repo's runs spent on targets (nemik.gatecost's series)
after the landing before it and up to its own. One gate runs at a time in a repo, so time joins the
two; a red run before a landing is thus part of its cost, which is what it cost to land.

The forecast is the plain median of the landings before it. A median over the landings that share
files was tried first and was no nearer (nemik 2093 CPU-seconds of median error against 1224, mtools
9581 against 9525, landings of December 2026), so the simpler one stands. The errors are one per
landing and not one per day: a session is not always awake, so throughput is the axis (operator
2026-11-22).

Plain functions over numbers: asking the store and the history is the caller's.
"""

FEWEST = 8  # landings before a forecast is made; with fewer, one landing moves the median too far


class Judged:
    """One landing, what was forecast for it and what it spent."""

    at: int
    forecast: float
    spent: float

    def __init__(self, at: int, forecast: float, spent: float) -> None:
        """Hold when it landed, its forecast and its cost, both in CPU-seconds."""
        self.at = at
        self.forecast = forecast
        self.spent = spent

    def error(self) -> float:
        """Say how far the forecast was off, above zero when the landing cost more.

        Returns:
            The cost less the forecast, in CPU-seconds.

        """
        return self.spent - self.forecast


def joined(
    landings: list[int], readings: list[tuple[int, float]], since: int
) -> list[tuple[int, float]]:
    """Give each landing the readings after the landing before it, up to and with its own time.

    Args:
        landings: When each landing was, in seconds, in any order.
        readings: (when, CPU-seconds) of each reading, in any order.
        since: Where the readings begin; the first landing takes those after it.

    Returns:
        (when, CPU-seconds) of each landing that has a reading, oldest first. One with none was
        not measured, which is not a cost of zero, so it is absent.

    """
    out: list[tuple[int, float]] = []
    before = since
    for at in sorted(landings):
        mine = [spent for when, spent in readings if before < when <= at]
        if mine:
            out.append((at, sum(mine)))
        before = at
    return out


def median(values: list[float]) -> float:
    """Find the middle value, or the mean of the two in the middle.

    Returns:
        The median.

    Raises:
        ValueError: when there is no value.

    """
    if not values:
        msg = "the median of no values"
        raise ValueError(msg)
    ordered = sorted(values)
    half = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[half]
    return (ordered[half - 1] + ordered[half]) / 2


def judged(costs: list[tuple[int, float]]) -> list[Judged]:
    """Forecast each landing from those before it, and hold it to what it spent.

    Args:
        costs: (when, CPU-seconds) of each measured landing, oldest first, as `joined` gives them.

    Returns:
        One row for each landing that has FEWEST or more before it.

    """
    spent = [cost for _, cost in costs]
    return [
        Judged(costs[i][0], median(spent[:i]), spent[i])
        for i in range(FEWEST, len(costs))
    ]


def typical_miss(rows: list[Judged]) -> float:
    """Say how far off a forecast typically is, whichever way.

    Returns:
        The median of the errors' sizes, in CPU-seconds; no row is a ValueError, as in `median`.

    """
    return median([abs(row.error()) for row in rows])
