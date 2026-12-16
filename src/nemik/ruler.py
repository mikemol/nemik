# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2557: the ruler motif generator, written for Codon.

The in-tree twin of the two generator functions in mikemol.rulerseq.ruler: `emit_f` writes the
self-similar dot/dash motif of a binary tuple, `morse_motif` the order-k motif. The package's
render forms stay in the package; tests/test_ruler.py holds this copy equal to it. Any nonzero
entry reads as a set bit, as in the package. One divergence: the package recurses once per index,
whatever the bits are, so a tuple of about 1000 or more entries raises RecursionError there (the
exact length depends on the caller's stack depth; measured on all zeros, on [1] followed by zeros
and on [1, 1, 1] followed by zeros); this copy loops and
returns the motif of the set bits, so all zeros give the empty string and [1] followed by 1100
zeros gives one dot.
"""

DOT = "·"
DASH = "-"


def emit_f(bits: list[int]) -> str:
    """Emit F over a binary tuple, least significant bit first.

    Bit i that is 1 contributes the current symbol repeated 2^i times and then swaps the symbol;
    a 0 bit contributes nothing. len(F(B)) == value(B) and F is injective.

    Returns:
        The motif string for the tuple.

    """
    out = ""
    symbol = DOT
    for i in range(len(bits)):
        if bits[i] != 0:
            out += symbol * (1 << i)
            symbol = DASH if symbol == DOT else DOT
    return out


def morse_motif(k: int) -> str:
    """Give the order-k motif: F over the all-ones tuple up to bit k, with no cap on k.

    Returns:
        The self-similar dot/dash string; order k is a prefix of order k+1.

    """
    return emit_f([1] * (k + 1))
