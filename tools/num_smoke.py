# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2803: build numbers inside the running runtime and report every operation on them.

tests/test_num.py calls `lines()` under CPython, where nemik.num is int, and compiles the same
source with the pinned Codon, where it is num.codon. The values are made here from a seed rather
than passed in, so each runtime does its own arithmetic from the first digit.
"""

from math import frexp

from nemik.exact import Rat
from nemik.num import Num, gcd, ratio_float

SEED = 20261208
PAIRS = 1200
EDGES = (0, 1, -1, 2, -2, 1073741823, 1073741824, -1073741824, 1000000000)
WIDE_EDGES = (9223372036854775807, -9223372036854775807, 4611686018427387904)
LIMB = 1 << 30
SIGNIFICAND = 9007199254740992.0


class Source:
    """A linear congruential generator both runtimes compute alike."""

    state: int

    def __init__(self, seed: int) -> None:
        """Start from a seed."""
        self.state = seed

    def below(self, bound: int) -> int:
        """Draw the next number.

        Returns:
            A number from 0 to bound - 1.

        """
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state >> 8) % bound


def value(source: Source, limbs: int) -> Num:
    """Make a number of `limbs` 30-bit limbs, biased to the limb edges where division slips.

    Returns:
        The number, of either sign.

    """
    out = Num(0)
    special = [0, LIMB - 1, LIMB >> 1, 1]
    for _ in range(limbs):
        pick = source.below(8)
        if pick < len(special):
            limb = special[pick]
        else:
            limb = source.below(1 << 15) * (1 << 15) + source.below(1 << 15)
        out = out * Num(LIMB) + Num(limb)
    if source.below(2) == 1:
        out = Num(0) - out
    return out


def rounded(a: Num, b: Num) -> str:
    """Report the float of a/b as its significand and exponent, since the runtimes print apart.

    Returns:
        "<significand>e<exponent>", or "overflow" when no float can hold the quotient.

    """
    try:
        significand, exponent = frexp(ratio_float(a, b))
    except OverflowError:
        return "overflow"
    return str(int(significand * SIGNIFICAND)) + "e" + str(exponent)


def row(a: Num, b: Num) -> str:
    """Report every operation of nemik.num on one pair, and of Rat when it can be built.

    Returns:
        The results, space separated.

    """
    parts = [str(a), str(b), str(a + b), str(a - b), str(a * b), str(gcd(a, b))]
    flags = str(int(a < b)) + str(int(a <= b)) + str(int(a == b)) + str(int(a > b))
    parts.append(flags)
    if b != Num(0):
        parts.extend((str(a // b), str(a % b), rounded(a, b)))
        left = Rat()
        left.set_terms(a, b)
        right = Rat()
        right.set_terms(b, a + b if a + b != Num(0) else b)
        parts.extend((str(left + right), str(left - right), str(left * right)))
        if right:
            parts.append(str(left / right))
        parts.append(str(int(left < right)) + str(int(left == right)))
    return " ".join(parts)


def lines() -> list[str]:
    """Build the pairs and report each.

    Returns:
        One line per pair.

    """
    out = [row(Num(x), Num(y)) for x in EDGES for y in EDGES]
    out.extend(row(Num(x), Num(y)) for x in WIDE_EDGES for y in WIDE_EDGES)
    source = Source(SEED)
    for turn in range(PAIRS):
        a = value(source, 1 + source.below(6))
        b = value(source, 1 + source.below(6))
        out.append(row(a, b))
        if turn % 4 == 0:
            common = value(source, 1 + source.below(3))
            out.extend(
                (
                    row(a * common, b * common),
                    row(a * b + Num(source.below(3) - 1), b),
                )
            )
    for limbs in (40, 120, 480):
        a = value(source, limbs)
        b = value(source, limbs // 2 + 1)
        out.extend((row(a, b), row(a * b, b)))
    return out
