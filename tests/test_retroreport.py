# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W985: the G9 report over planted retros."""

from nemik.retroreport import cited_card, report, rows_of


def _retro(
    root: str, layer: str, *, recurring: bool = False, finding_card: str = ""
) -> dict[str, object]:
    """Plant a scaffold-form retro with a precommit, a root, a layer and one finding.

    Returns:
        The retro, its own card W1.

    """
    findings: list[object] = [{"finding_card": finding_card}] if finding_card else []
    return {
        "precommit": "expected",
        "root": root,
        "enforcement_layer": layer,
        "recurring": recurring,
        "card": "W1",
        "findings": findings,
    }


def test_cited_card_prefers_the_finding_then_the_retro() -> None:
    """The first finding's card names the class, else the retro's own card, else none."""
    assert cited_card(_retro("r", "gate", finding_card="W2")) == "W2"
    assert cited_card(_retro("r", "gate")) == "W1"
    bare = _retro("r", "gate")
    bare["card"] = ""
    assert not cited_card(bare)


def test_rows_of_skips_retros_without_a_precommit() -> None:
    """A retro of the older free form carries no precommit and is not counted."""
    kept = _retro("root of R1", "gate", recurring=True, finding_card="W7")
    old = _retro("old", "gate", recurring=True)
    old["precommit"] = ""
    assert rows_of([kept, old]) == [("root of R1", "gate", True, "W7")]


def test_report_counts_layers_and_names_the_recurring_classes() -> None:
    """Layers are counted in vocabulary order; recurring classes carry their grouping basis."""
    first = _retro("root of R1", "gate", recurring=True, finding_card="W7")
    again = _retro("root of R1 again", "gate", recurring=True, finding_card="W7")
    alone = _retro("same words", "memory", recurring=True)
    alone["card"] = ""
    retros = [
        first,
        again,
        _retro("one-off", "hook"),
        _retro("odd layer", "vibes"),
        alone,
    ]
    lines = report(rows_of(retros))
    assert lines[0] == "retros in scope: 5"
    assert "gate           2" in lines
    assert "trigger        0" in lines
    assert "unplaced       1" in lines
    assert "recurring classes: 2" in lines
    assert "2x gate: root of R1" in lines
    assert "1x memory (grouped by exact text; may split one class): same words" in lines
