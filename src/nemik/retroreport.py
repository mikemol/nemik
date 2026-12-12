# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W985: the G9 report: the queue's retros read into retrolayers' rows.

The layer a retro's measure lives at (`enforcement_layer`) and whether the failure came back
(`recurring`) sit on the RETRO, and a finding carries `finding_card` but no text of its own. So one
retro in the scaffold form (nemik.retroingest.in_scope: it carries a precommit) is one row: its root
cause as the text, its layer, its recurring flag, and the card its first finding cites, else the
retro's own card. A retro of the older free form is history and is not counted, as the shapes do not
judge it either. Strings, ints, bools and lists only, so the Codon census compiles it.
"""

from nemik.retroingest import in_scope
from nemik.retrolayers import BY_CARD, Row, layer_counts, recurring_classes
from nemik.tomlview import tables

TEXT_BASIS_NOTE = " (grouped by exact text; may split one class)"


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def cited_card(retro: dict[str, object]) -> str:
    """Name the card a retro's class is grouped by.

    Returns:
        The first finding's `finding_card` that is a non-empty text, else the retro's own `card`,
        else the empty text.

    """
    for finding in tables(retro.get("findings")):
        card = _text(finding.get("finding_card"))
        if card:
            return card
    return _text(retro.get("card"))


def rows_of(retros: list[dict[str, object]]) -> list[Row]:
    """Read the in-scope retros as retrolayers' rows.

    Returns:
        (root text, enforcement layer, recurring, cited card) per retro with a precommit.

    """
    return [
        (
            _text(retro.get("root")),
            _text(retro.get("enforcement_layer")),
            retro.get("recurring") is True,
            cited_card(retro),
        )
        for retro in retros
        if in_scope(retro)
    ]


def report(rows: list[Row]) -> list[str]:
    """Print-ready lines: the findings per layer, then the recurring classes.

    Returns:
        The lines; a class grouped by exact text says it may split one class, since a reworded
        class with no cited card reads as several.

    """
    lines = [f"retros in scope: {len(rows)}", "layer          retros"]
    lines.extend(f"{layer:<14} {count}" for layer, count in layer_counts(rows))
    classes = recurring_classes(rows)
    lines.append(f"recurring classes: {len(classes)}")
    for text, layer, count, basis in classes:
        note = "" if basis == BY_CARD else TEXT_BASIS_NOTE
        lines.append(f"{count}x {layer}{note}: {text}")
    return lines
