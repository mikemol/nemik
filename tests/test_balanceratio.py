# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Hold the balance ratio's three properties on rationals (nemik:W2936)."""

import math
from fractions import Fraction

from nemik.balanceratio import demand, inverted, more_demanding, orientation, rails

PAIRS = [(1, 1), (2, 3), (3, 2), (7, 7), (1, 9), (9, 1), (4, 6), (6, 4)]
ABOVE = 1
BELOW = -1
BALANCED = 0
TWO = 2
LOW = 3
HIGH = 100
SETTLED = 0
UNKNOWN = 1
CONTRADICTED = 2


def test_a_balanced_pair_reads_unknown_or_contradicted_by_its_weight() -> None:
    """Balance alone is not a verdict: thin rails are unknown, heavy rails are contradicted."""
    assert orientation(1, 1) == BALANCED
    assert orientation(1000, 1000) == BALANCED
    assert rails(1, 1, LOW, HIGH) == UNKNOWN
    assert rails(1000, 1000, LOW, HIGH) == CONTRADICTED


def test_one_heavy_rail_alone_is_settled_by_the_ratio() -> None:
    """A pair with one thin and one heavy rail is neither unknown nor contradicted."""
    assert rails(1000, 1, LOW, HIGH) == SETTLED
    assert rails(1, 1000, LOW, HIGH) == SETTLED
    assert rails(10, 10, LOW, HIGH) == SETTLED


def test_demand_is_two_only_at_balance() -> None:
    """Demand r + 1/r is exactly two at balance and above two elsewhere."""
    for t, f in PAIRS:
        n, d = demand(t, f)
        assert (Fraction(n, d) == TWO) == (t == f), (t, f)
        assert Fraction(n, d) >= TWO, (t, f)


def test_demand_orders_as_the_absolute_log_ratio() -> None:
    """A pair is more demanding than another exactly when its |log r| is larger."""
    for a in PAIRS:
        for b in PAIRS:
            la = abs(math.log(a[0] / a[1]))
            lb = abs(math.log(b[0] / b[1]))
            if math.isclose(la, lb):
                assert not more_demanding(a, b), (a, b)
            else:
                assert more_demanding(a, b) == (la > lb), (a, b)


def test_a_ratio_times_its_inverse_is_one() -> None:
    """The reciprocal pair multiplies with the pair to exactly one."""
    for t, f in PAIRS:
        a, b = inverted(t, f)
        assert Fraction(t, f) * Fraction(a, b) == 1, (t, f)


def test_orientation_flips_under_inversion() -> None:
    """Inverting swaps the side of balance, and balance stays balance."""
    for t, f in PAIRS:
        a, b = inverted(t, f)
        assert orientation(a, b) == -orientation(t, f), (t, f)


def test_only_the_equal_pair_is_balanced() -> None:
    """A pair is balanced when its ratio is one, and the side matches the Fraction."""
    for t, f in PAIRS:
        ratio = Fraction(t, f)
        want = ABOVE if ratio > 1 else BELOW if ratio < 1 else BALANCED
        assert orientation(t, f) == want, (t, f)
