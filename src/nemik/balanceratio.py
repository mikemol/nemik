# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""The balance ratio of a deviation, as integers, and which side of balance it lies on.

A deviation between a supply `t` and a demand `f`, both positive conductances, is the ratio
r = t / f against 1 (nemik:W2936; gcalculus main gcalc/families/network/laws.py, 'no-wall': the
balanced Wheatstone bridge has t / f == 1, computed with add, mul and one-div only, no
subtraction). The ratio is held as the pair (t, f), never divided, so no float and no Fraction
enter and the module has nothing for the Codon census to refuse. Inversion r -> 1 / r swaps the
pair and fixes only the balanced point.
"""


def orientation(t: int, f: int) -> int:
    """Say which side of balance t / f lies on.

    Args:
        t: the supply conductance, positive.
        f: the demand conductance, positive.

    Returns:
        1 when t / f is above 1, -1 when below, 0 at balance. Compared as t against f, so no
        division happens.

    """
    if t > f:
        return 1
    if t < f:
        return -1
    return 0


def inverted(t: int, f: int) -> tuple[int, int]:
    """Give the pair for the reciprocal ratio.

    Args:
        t: the supply conductance, positive.
        f: the demand conductance, positive.

    Returns:
        The pair (f, t), whose ratio is 1 / (t / f).

    """
    return (f, t)


def demand(t: int, f: int) -> tuple[int, int]:
    """Give r + 1 / r for r = t / f as a numerator and denominator (nemik:W2937).

    r + 1 / r is at least 2 and equals 2 only at balance, and it orders deviations exactly as
    |log r| does, so a larger value is a larger deviation on either side. It needs only add, mul
    and one division, which here is left undone.

    Args:
        t: the supply conductance, positive.
        f: the demand conductance, positive.

    Returns:
        The pair (t*t + f*f, t*f), whose quotient is r + 1 / r.

    """
    return (t * t + f * f, t * f)


def rails(t: int, f: int, low: int, high: int) -> int:
    """Say what the two rails together mean, so unknown and contradicted stay apart (W2938).

    A ratio alone cannot tell two evidence-poor rails from two evidence-rich ones: 1 / 1 and
    1000 / 1000 both balance. The weight of the pair tells them apart.

    Args:
        t: the evidence for, positive.
        f: the evidence against, positive.
        low: a weight below which a rail counts as thin.
        high: a weight at or above which a rail counts as heavy.

    Returns:
        1 (unknown) when both rails are below `low`, 2 (contradicted) when both are at or above
        `high`, else 0 (settled enough to read by ratio alone).

    """
    if t < low and f < low:
        return 1
    if t >= high and f >= high:
        return 2
    return 0


def more_demanding(a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Say whether the deviation (t, f) of `a` is larger than that of `b`.

    Args:
        a: a (t, f) pair, both positive.
        b: another (t, f) pair, both positive.

    Returns:
        True when demand(a) > demand(b), compared by cross-multiplication.

    """
    na, da = demand(a[0], a[1])
    nb, db = demand(b[0], b[1])
    return na * db > nb * da
