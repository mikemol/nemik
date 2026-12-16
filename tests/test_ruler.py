# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2557: the in-tree motif generator equals mikemol.rulerseq.ruler on 0..1023."""

from mikemol.rulerseq import ruler as package

from nemik import ruler

WIDTH = 10
VALUES = 1024
ORDERS = 14
LONG_ZEROS = 1100


def bits_of(value: int) -> list[int]:
    """Spell a value as WIDTH bits, least significant first.

    Returns:
        The bits, lowest first.

    """
    return [(value >> shift) & 1 for shift in range(WIDTH)]


def test_emit_f_equals_package_on_every_value() -> None:
    """Match the package's emit_f for every value from 0 to 1023."""
    for value in range(VALUES):
        bits = bits_of(value)
        assert ruler.emit_f(bits) == package.emit_f(bits)


def test_emit_f_length_is_the_value() -> None:
    """Make the motif as long as the value its bits spell."""
    for value in range(VALUES):
        assert len(ruler.emit_f(bits_of(value))) == value


def test_morse_motif_equals_package_and_prefixes() -> None:
    """Match the package per order, each order a prefix of the next."""
    for order in range(ORDERS):
        assert ruler.morse_motif(order) == package.morse_motif(order)
        assert ruler.morse_motif(order + 1) == package.morse_motif(order + 1)
        assert ruler.morse_motif(order + 1).startswith(ruler.morse_motif(order))


def test_symbols_match_the_package() -> None:
    """Use the package's dot and dash."""
    assert (ruler.DOT, ruler.DASH) == (package.DOT, package.DASH)


def test_emit_f_reads_any_nonzero_entry_as_a_set_bit() -> None:
    """Treat every nonzero entry, negative or above 1, as a 1, as the package does."""
    tuples = ([2, 0, -1, 3], [-5], [0, 7, 0, 0, -2, 1], [1] * 12 + [9])
    for bits in tuples:
        assert ruler.emit_f(bits) == package.emit_f(bits)
        assert ruler.emit_f(bits) == ruler.emit_f([1 if bit else 0 for bit in bits])


def test_emit_f_of_a_long_tuple_reads_only_its_set_bits() -> None:
    """Give the empty motif for 1100 zeros and one dot for a 1 followed by 1100 zeros.

    The package recurses once per index whatever the bits are, so a tuple of about 1000 or more
    entries raises RecursionError there (the exact length depends on the caller's stack depth);
    this copy loops and answers from the set bits alone.
    """
    zeros = ruler.emit_f([0] * LONG_ZEROS)
    assert isinstance(zeros, str)
    assert len(zeros) == 0
    assert ruler.emit_f([1] + [0] * LONG_ZEROS) == ruler.DOT
