# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2785: nemik.exact.Rat answers as fractions.Fraction does, operator by operator."""

from fractions import Fraction
from itertools import product

import pytest

from nemik.exact import Rat

TERMS = (-7, -6, -2, -1, 0, 1, 2, 3, 6, 35)
VALUES = sorted({Fraction(n, d) for n, d in product(TERMS, TERMS) if d})


def _rat(value: Fraction) -> Rat:
    return Rat(value.numerator, value.denominator)


def test_a_rat_is_reduced_with_a_positive_denominator() -> None:
    """Every spelling of a number gives the terms Fraction gives."""
    for n, d in product(TERMS, TERMS):
        if d:
            got, want = Rat(n, d), Fraction(n, d)
            assert (got.numerator, got.denominator) == (
                want.numerator,
                want.denominator,
            )
            assert str(got) == str(want)
            assert repr(float(got)) == repr(float(want))
            assert bool(got) == bool(want)


def test_the_arithmetic_agrees_with_fraction() -> None:
    """Sums, differences, products and quotients of every pair agree."""
    for a, b in product(VALUES, VALUES):
        left, right = _rat(a), _rat(b)
        assert left + right == _rat(a + b)
        assert left - right == _rat(a - b)
        assert left * right == _rat(a * b)
        if b:
            assert left / right == _rat(a / b)


def test_the_order_and_equality_agree_with_fraction() -> None:
    """Every comparison of every pair agrees, and equal numbers hash alike."""
    for a, b in product(VALUES, VALUES):
        left, right = _rat(a), _rat(b)
        assert (left < right) == (a < b)
        assert (left <= right) == (a <= b)
        assert (left > right) == (a > b)
        assert (left >= right) == (a >= b)
        assert (left == right) == (a == b)
        assert (left != right) == (a != b)
        if a == b:
            assert hash(left) == hash(right)


def test_a_zero_denominator_is_refused() -> None:
    """Both a literal zero denominator and a division by zero raise."""
    with pytest.raises(ZeroDivisionError):
        Rat(1, 0)
    with pytest.raises(ZeroDivisionError):
        Rat(1) / Rat(0)


def test_a_rat_never_equals_a_bare_int() -> None:
    """Unlike Fraction, a Rat compares equal only to a Rat: callers wrap their ints."""
    assert Rat(1) != 1
    assert Rat(0) != 0
