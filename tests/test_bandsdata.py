# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2870: the typed band constants equal the data/bands.toml they stand in for."""

import tomllib

from nemik import bandsdata, packaged
from nemik.score import load_bands


def _table(value: object) -> dict[str, object]:
    """Read a TOML value as a table, or an empty one when it is anything else.

    Returns:
        The table's entries, keyed by string.

    """
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def _tables(value: object) -> list[dict[str, object]]:
    """Read a TOML value as an array of tables, or an empty list when it is anything else.

    Returns:
        One table per element.

    """
    return [_table(v) for v in value] if isinstance(value, list) else []


def _document() -> dict[str, object]:
    """Parse the packaged bands.toml.

    Returns:
        The document, keyed by top-level table.

    """
    parsed: object = tomllib.loads(packaged.text("bands.toml"))
    return _table(parsed)


def test_the_order_fallbacks_and_gate_equal_the_toml() -> None:
    """Edit bands.toml and src/nemik/bandsdata.py together."""
    document = _document()
    assert document["order"] == bandsdata.ORDER
    assert document["unscored"] == bandsdata.UNSCORED
    assert document["unmatched"] == bandsdata.UNMATCHED
    assert document["gate"] == bandsdata.GATE
    assert document["tag"] == bandsdata.TAG


def test_every_band_rule_equals_the_toml() -> None:
    """Each band's rules, in order, are the toml's [[band.<name>]] tables."""
    assert _table(_document()["band"]) == bandsdata.RULES


def test_the_guarantee_and_the_policy_equal_the_toml() -> None:
    """The floor and the one policy class are the toml's [guarantee] and [[policy]]."""
    document = _document()
    assert _table(document["guarantee"])["floor"] == bandsdata.GUARANTEE_FLOOR
    policies = _tables(document["policy"])
    assert len(policies) == 1
    assert policies[0]["class"] == bandsdata.POLICY_CLASS
    assert policies[0]["tag"] == bandsdata.POLICY_TAG
    assert policies[0]["vector"] == bandsdata.POLICY_VECTOR


def test_load_bands_without_text_equals_load_bands_of_the_toml() -> None:
    """The packaged read from bandsdata gives the bands the TOML parse gives."""
    assert load_bands() == load_bands(packaged.text("bands.toml"))
