# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2871: the typed ruling phrases equal the ones rank-weights.toml declares."""

import tomllib

from nemik import packaged
from nemik.rulingwords import WORDS


def test_the_typed_phrases_equal_the_declared_toml_table() -> None:
    """Edit [rulings].words in rank-weights.toml and src/nemik/rulingwords.py together."""
    document: dict[str, object] = tomllib.loads(packaged.text("rank-weights.toml"))
    table = document["rulings"]
    assert isinstance(table, dict)
    declared = table["words"]
    assert isinstance(declared, list)
    assert declared == WORDS
