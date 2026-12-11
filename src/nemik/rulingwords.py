# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2871: the phrases that claim an operator ruling, as a typed constant Codon compiles.

rank-weights.toml [rulings].words is the declared data. The pinned Codon has no tomllib, so the
words are copied here as a list literal, and tests/test_rulingwords.py holds this list equal to the
TOML's: edit the TOML, and that test names the list to update.
"""

WORDS: list[str] = [
    "operator ruling",
    "operator ruled",
    "operator said",
    "operator decided",
    "per the operator",
    "operator approved",
    "operator via",
]
