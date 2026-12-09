# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2803: the integer nemik.exact is written over, CPython's half.

CPython's int is unbounded, so Num is int. The pinned Codon's int is 64 bits, and the flow solve's
results run to thousands of bits (nemik:W2800), so Codon imports num.codon, beside this file, in
place of it. The two are held equal by tests/test_num.py, which is the only check num.codon has:
neither ruff nor mypy reads it.
"""

from math import gcd

Num = int
__all__ = ["Num", "gcd", "ratio_float"]


def ratio_float(numerator: int, denominator: int) -> float:
    """Give the float nearest to numerator / denominator, for terms of any size.

    Returns:
        numerator / denominator, correctly rounded.

    """
    return numerator / denominator
