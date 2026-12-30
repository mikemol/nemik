# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W970b1 (W2419): two umbrellas are planted in the published page's data and read back.

The umbrellas are not a fixture document: nemik-serve builds umbrellas.json from the graph's
blocked_on structure (serve.umbrella_docs), one row per member card, ids and cards qualified by the
repo (`umb:W1`). So the fixture is a queue (tests/fixtures/umbrellas/umb): W1 to W3 blocked on W9
and W4 and W5 blocked on W8, which collapse into two umbrellas, three members and two. The live
server does not route umbrellas.json (the page turns that 404 into no rows), so the test reads the
file `build_static` writes, which is what the static page fetches; the drawing (nemik:W2420) and
its WCAG oracle (W2406) read the same planted data.
"""

import json
from pathlib import Path

from nemik.serve import build_static

PLANTED = Path(__file__).parent / "fixtures" / "umbrellas"
QUEUE = PLANTED / "umb" / "paths-forward.json"
EXPECTED = {
    "umb:W1_umb:W9_u": ["umb:W1", "umb:W2", "umb:W3"],
    "umb:W4_umb:W8_u": ["umb:W4", "umb:W5"],
}


def _umbrellas(out: Path) -> list[dict[str, object]]:
    """Publish the planted queue as a static page and read the umbrellas file it carries.

    Returns:
        The rows of umbrellas.json, as the static page fetches them.

    """
    build_static(PLANTED, out, None, private=True)
    text = (out / "umbrellas.json").read_text(encoding="utf-8")
    rows: list[dict[str, object]] = json.loads(text)
    return rows


def test_the_static_page_holds_two_umbrellas_with_their_members(tmp_path: Path) -> None:
    """Two umbrellas, three and two members, each row naming its umbrella and card.

    MUTANT: a fixture whose blocked cards do not collapse publishes no umbrellas.
    """
    rows = _umbrellas(tmp_path)
    members: dict[str, list[str]] = {}
    for row in rows:
        members.setdefault(str(row["id"]), []).append(str(row["card"]))
    assert {name: sorted(cards) for name, cards in members.items()} == EXPECTED
    assert len(rows) == sum(len(cards) for cards in EXPECTED.values())


def test_each_row_names_the_blocker_it_collapses_under(tmp_path: Path) -> None:
    """The rows carry the blockers the drawing will label: W9 for the first, W8 for the second."""
    under = {str(row["id"]): row["blockers"] for row in _umbrellas(tmp_path)}
    assert under == {"umb:W1_umb:W9_u": ["umb:W9"], "umb:W4_umb:W8_u": ["umb:W8"]}


def test_the_fixture_json_names_the_seven_cards_the_umbrellas_need() -> None:
    """The planted queue file holds version 1 and exactly the seven cards the umbrellas collapse."""
    queue: dict[str, object] = json.loads(QUEUE.read_text(encoding="utf-8"))
    waypoints = queue["waypoints"]
    assert queue["version"] == 1
    assert isinstance(waypoints, list)
    cards: list[dict[str, object]] = waypoints
    symbols = [str(w["symbol"]) for w in cards]
    assert sorted(symbols) == ["W1", "W2", "W3", "W4", "W5", "W8", "W9"]
