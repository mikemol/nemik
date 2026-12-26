# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3146, W2752: what lets a superseding retro clear an older one's enforcement violation.

A retro is written once, so a weak one is cleared by a retro that supersedes it. The newer one has
to speak of the enforcement itself: by a layer, or by the ruling that ended the failure's standing
as one. A newer retro that says neither would hide the older one with nothing fixed.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from nemik.adapter import queue_graph
from nemik.check import shapes
from nemik.shaclinc import findings

if TYPE_CHECKING:
    from pathlib import Path

WEAK = "below the hook layer"
BAD = "enforcement layer must be one of"
SILENT = "nothing said of what stops it"
UNRESOLVED = "a ruling that resolves to nothing"
NO_REASON = "a one-off with no reason"
RECORD = "urn:claude:transcript:-home-someone/5e55-10#0a1b"
OLD: dict[str, object] = {"enforcement_layer": "memory", "recurring": True}
WISH: dict[str, object] = {"enforcement_layer": "a wish", "recurring": True}
GATE: dict[str, object] = {"enforcement_layer": "gate", "recurring": True}
# a retro that breaks each rule on the layer, and the words of that rule
EVERY_RULE = [(OLD, WEAK), (WISH, BAD), ({"recurring": True}, SILENT)]


def _retro(ident: str, **fields: object) -> dict[str, object]:
    """Build a retro that says nothing of its enforcement unless told to.

    Returns:
        The record, as a queue's `retros` list holds it.

    """
    return {
        "id": ident,
        "trigger": "the gate stood empty",
        "root": "no next stack was built while the last one ran",
        "precommit": "a gap under ten minutes",
        "frozen_timeline": "sha256:abc",
        "delta": "the gap was two hours",
        "sustain": ["the census ran once"],
        "findings": [{"certify_change": "W1 ready to done"}],
        "handoff": {"instrument": "a gate", "channel": "a card", "operator": "self"},
        **fields,
    }


def _card(symbol: str) -> dict[str, object]:
    """Build a card; W2 carries a warrant for RECORD, as mtools' writer stores one.

    Returns:
        The card record.

    """
    card: dict[str, object] = {
        "symbol": symbol,
        "title": "t",
        "status": "ready",
        "blocked_on": [],
        "enables": [],
        "evidence": "",
    }
    if symbol == "W2":
        card["warrants"] = [
            {
                "@context": {"prov": "http://www.w3.org/ns/prov#"},
                "@id": "urn:nemik:a/W2",
                "prov:wasDerivedFrom": {"@id": RECORD, "@type": "prov:Entity"},
            }
        ]
    return card


def _said(folder: Path, key: str, *retros: dict[str, object]) -> list[tuple[str, str]]:
    """Judge a queue that holds these retros, two cards and one dropped card.

    Returns:
        (retro id, message) of each finding on a retro, sorted.

    """
    folder.mkdir(parents=True, exist_ok=True)
    state: dict[str, object] = {
        "version": 1,
        "project_root": str(folder),
        "counter": 3,
        "residue": [{"symbol": "W3", "title": "t", "reason": "retired"}],
        "waypoints": [_card("W1"), _card("W2")],
        "retros": list(retros),
    }
    path = folder / "paths-forward.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    rows = findings(f"retired-{key}", queue_graph("a", path), shapes())
    return sorted(
        (str(focus).split("/retro/", 1)[1], message)
        for focus, _, message in rows
        if "/retro/" in str(focus)
    )


def _named(rows: list[tuple[str, str]], needle: str) -> list[str]:
    """Keep the retros whose finding carries the needle.

    Returns:
        Their ids.

    """
    return [ident for ident, message in rows if needle in message]


@pytest.mark.parametrize(("old", "needle"), EVERY_RULE)
@pytest.mark.parametrize("recurring", [False, True])
def test_a_one_off_superseder_clears_only_with_its_reason(
    tmp_path: Path, old: dict[str, object], needle: str, *, recurring: bool
) -> None:
    """Calling it a one-off answers what stops it; with no reason given it answers nothing."""
    first = _retro("a:R1", **old)
    once: dict[str, object] = {"one_off": True, "recurring": recurring}
    bare = _retro("a:R2", supersedes="a:R1", **once)
    told = _retro("a:R2", supersedes="a:R1", one_off_reason="the tool is gone", **once)
    key = f"{recurring}-{needle}"
    left = _said(tmp_path / "bare", f"bare-{key}", first, bare)
    assert _named(left, needle) == ["a:R1"]
    cleared = _said(tmp_path / "told", f"told-{key}", first, told)
    assert _named(cleared, needle) == []


@pytest.mark.parametrize(("old", "needle"), EVERY_RULE)
def test_a_superseder_silent_on_enforcement_clears_nothing(
    tmp_path: Path, old: dict[str, object], needle: str
) -> None:
    """The older row stays; a superseder that names a layer clears it."""
    first = _retro("a:R1", **old)
    silent = _retro("a:R2", supersedes="a:R1")
    named = _retro("a:R2", supersedes="a:R1", **GATE)
    left = _said(tmp_path / "silent", f"silent-{needle}", first, silent)
    assert _named(left, needle) == ["a:R1"]
    cleared = _said(tmp_path / "named", f"named-{needle}", first, named)
    assert _named(cleared, needle) == []


@pytest.mark.parametrize("cite", ["W1", "a:W1", "W3", RECORD])
def test_a_ruling_that_resolves_stands_in_place_of_a_layer(
    tmp_path: Path, cite: str
) -> None:
    """A card, a dropped card, or a record that a card's warrant carries: no finding is left."""
    ended = _retro("a:R2", supersedes="a:R1", retired_by=cite, recurring=False)
    assert _said(tmp_path, f"ruled-{cite}", _retro("a:R1", **OLD), ended) == []


@pytest.mark.parametrize(
    "cite", ["W9", "b:W1", "the host said so", f"{RECORD}ff", "a:R1"]
)
def test_a_ruling_that_resolves_to_nothing_is_named(tmp_path: Path, cite: str) -> None:
    """No such card, no such record, or no citation at all."""
    ended = _retro("a:R2", supersedes="a:R1", retired_by=cite, recurring=False)
    rows = _said(tmp_path, f"unruled-{cite}", _retro("a:R1", **OLD), ended)
    assert _named(rows, UNRESOLVED) == ["a:R2"]


def test_a_one_off_with_its_reason_is_not_named(tmp_path: Path) -> None:
    """The reason is what the finding asks for."""
    bare = _retro("a:R1", enforcement_layer="memory", one_off=True)
    told = _retro(
        "a:R2",
        enforcement_layer="memory",
        one_off=True,
        one_off_reason="the tool that did it is gone",
    )
    assert _named(_said(tmp_path, "one-off", bare, told), NO_REASON) == ["a:R1"]
