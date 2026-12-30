# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W970a (W2405): collapse.js `marks(umbrellas)` is a pure function, tested on plain rows.

The file is read and run in the page's own engine, in an empty page with no server behind it: it
touches no DOM and needs no script of the page. The rows are as umbrellas.json carries them: ONE ROW
PER MEMBER CARD, the umbrella's id shared by its members (serve.umbrella_docs). So the test sees
what the button will say before W2406 draws it.
"""

import json
import os
from importlib.resources import files
from pathlib import Path

from playwright.sync_api import sync_playwright
from webpage import evaluate_text, watch

SOURCE = (Path(str(files("nemik.web"))) / "collapse.js").read_text(encoding="utf-8")


def _member(umbrella: str, blockers: list[str], card: str) -> dict[str, object]:
    """Make one umbrellas.json row: a member card of an umbrella.

    Returns:
        The row as serve.umbrella_docs writes it.

    """
    return {
        "id": umbrella,
        "blockers": blockers,
        "enables": [],
        "card": card,
        "address": f"{umbrella}/{card}",
    }


THREE = [_member("W1_W9_u", ["W9"], f"W{n}") for n in (1, 2, 3)]
TWO = [_member("W4_W8_u", ["W8"], f"W{n}") for n in (4, 5)]


def _marks(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Run marks on plain rows in the page's engine.

    Returns:
        The mark rows, parsed from the JSON the page wrote.

    """
    expression = f"() => {{ {SOURCE}\n return marks({json.dumps(rows)}); }}"
    exe = os.environ.get("NEMIK_CHROMIUM")
    path = str(Path(exe).absolute()) if exe else None
    with sync_playwright() as p, p.chromium.launch(executable_path=path) as browser:
        page = browser.new_page()
        watch(page)
        text = evaluate_text(page, expression)
    parsed: list[dict[str, object]] = json.loads(text)
    return parsed


def test_one_mark_per_umbrella_not_per_member_starting_closed() -> None:
    """Five member rows of two umbrellas give two marks, each closed, each counting its members.

    MUTANT: deduping by id and card (one mark per member) gives five marks.
    """
    got = _marks([*THREE, *TWO])
    assert [(m["id"], m["label"], m["expanded"]) for m in got] == [
        ("W1_W9_u", "W9 (3)", False),
        ("W4_W8_u", "W8 (2)", False),
    ]
    assert [m["cards"] for m in got] == [["W1", "W2", "W3"], ["W4", "W5"]]


def test_the_name_holds_the_visible_label() -> None:
    """WCAG 2.5.3, label in name: the accessible name contains the text a sighted reader sees.

    MUTANT: a name that drops or rewords the label fails here.
    """
    for mark in _marks([*THREE, *TWO]):
        assert str(mark["label"]) in str(mark["name"])


def test_a_member_row_repeated_counts_once() -> None:
    """The same id and card twice is one member, as panels.js combines the sources' rows."""
    got = _marks([*THREE, THREE[0], *TWO])
    assert [m["label"] for m in got] == ["W9 (3)", "W8 (2)"]


def test_members_of_one_umbrella_apart_still_make_one_mark() -> None:
    """Rows of one umbrella need not be adjacent: the mark is by id, not by run."""
    got = _marks([THREE[0], *TWO, *THREE[1:]])
    assert [m["id"] for m in got] == ["W1_W9_u", "W4_W8_u"]
    assert got[0]["cards"] == ["W1", "W2", "W3"]


def test_no_umbrellas_no_marks_and_no_blockers_names_nothing() -> None:
    """An empty list gives none; an umbrella with no blockers is labelled as under nothing."""
    assert _marks([]) == []
    bare: dict[str, object] = {"id": "u3", "card": "W7"}
    assert [m["label"] for m in _marks([bare])] == ["nothing (1)"]
