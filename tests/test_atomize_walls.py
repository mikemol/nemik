# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1678: tools/atomize_walls.py turns a blocker closure into wall cards and row cards.

nemik:W2590: the walls are the ones tools/codon_walls.py measures, so the tests build facts and
measures as codon_walls gives them and no longer parse source text of their own.
"""

from atomize_walls import (
    minted,
    needs_of,
    parse_queue,
    plan,
    row_title,
    sites_of,
    size_of,
    wall_title,
    wave_note,
    waves,
)
from codon_walls import Facts, measure, walls_of

DATACLASS = "dataclasses.dataclass"
OWN: dict[str, set[str]] = {
    "leaf": set(),
    "cli": {"argparse"},
    "data": {DATACLASS},
    "top": {"argparse"},
}
MEASURED: dict[str, list[str]] = {
    "leaf": [],
    "cli": ["argparse"],
    "data": [DATACLASS],
    "top": ["argparse", DATACLASS],
}
LISTED = ["cli", "data", "top"]


def test_a_wall_lists_each_module_that_carries_it_once() -> None:
    """The sites of a wall are the modules whose own text carries it, sorted."""
    assert sites_of(OWN)[DATACLASS] == ["data"]
    assert sites_of(OWN)["argparse"] == ["cli", "top"]


def test_a_row_needs_the_walls_of_its_whole_closure() -> None:
    """`top` reaches the dataclass wall through `data` and argparse through itself and `cli`."""
    assert needs_of(MEASURED, LISTED) == {
        "cli": ["argparse"],
        "data": [DATACLASS],
        "top": ["argparse", DATACLASS],
    }


def test_a_module_the_measure_does_not_know_needs_nothing() -> None:
    """A listed module with no row in the measure has no walls, not a crash."""
    assert needs_of(MEASURED, ["absent"]) == {"absent": []}


def test_the_plan_has_one_wall_per_kind_and_one_row_per_module() -> None:
    """Walls carry the modules that use the kind as manifest and wait on nothing."""
    needs = needs_of(MEASURED, LISTED)
    walls, rows = plan(needs, sites_of(OWN), LISTED)
    assert [w.title for w in walls] == [
        wall_title("argparse"),
        wall_title(DATACLASS),
    ]
    assert walls[0].manifest == ("src/nemik/cli.py", "src/nemik/top.py")
    assert walls[0].size == "small"
    assert all(w.waits_on == () for w in walls)
    assert [r.title for r in rows] == [row_title(n) for n in LISTED]
    assert rows[2].waits_on == ("argparse", DATACLASS)


def test_a_wall_title_names_the_table_label_it_has_no_phrase_for() -> None:
    """An unlisted label stands for itself, so a new wall never needs a table edit to be carded."""
    assert wall_title("tomllib") == (
        "Codon wall: make the modules that use tomllib compile without it"
    )


def test_the_walls_follow_the_compiler_table() -> None:
    """An import line the table accepts is no wall; one it does not list is."""
    none: frozenset[str] = frozenset()
    facts = Facts(frozenset({"import argparse"}), frozenset(), none, frozenset())
    assert measure({"cli": facts}, frozenset()) == {"cli": ["argparse"]}
    assert measure({"cli": facts}, frozenset({"import argparse"})) == {"cli": []}
    assert walls_of(facts, frozenset()) == {"argparse"}


def test_the_sizes_follow_the_number_of_modules() -> None:
    """Up to 3 modules is small, up to 12 medium, more is large."""
    assert [size_of(n) for n in (1, 3, 4, 12, 13)] == [
        "small",
        "small",
        "medium",
        "medium",
        "large",
    ]


def test_a_card_is_found_again_by_its_exact_title() -> None:
    """The queue listing is read into {title: symbol}, so a second run reuses the card."""
    listing = (
        f" 1. W7 ready    {wall_title('argparse')}  — enables W9\n"
        f" 2. W8 blocked  {row_title('cli')}\n"
        "not a card line\n"
    )
    assert parse_queue(listing) == {
        wall_title("argparse"): "W7",
        row_title("cli"): "W8",
    }


def test_the_writer_answer_is_read_for_the_new_symbol() -> None:
    """`W12 added; ...` gives W12; anything else gives nothing."""
    assert minted("W12 added; state_hash=v2:abc\n") == "W12"
    assert not minted("REFUSED: nope")


def test_the_waves_take_the_wall_that_brings_most_rows_close_per_module() -> None:
    """Not the cheapest wall: `wide` scores 2.0 over 3 modules, `cheap` 0.5 over 1."""
    needs = {"a": ["cheap", "wide"], "b": ["wide"], "c": ["wide", "dear"]}
    sites = {
        "cheap": ["m1"],
        "wide": ["m1", "m2", "m3"],
        "dear": ["m1", "m2", "m3", "m4"],
    }
    order = waves(needs, sites)
    assert [kind for kind, _free, _cost in order] == ["wide", "cheap", "dear"]
    assert [free for _kind, free, _cost in order] == [1, 2, 3]
    assert [cost for _kind, _free, cost in order] == [3, 1, 4]


def test_a_near_tie_is_ordered_by_the_name_never_by_rounding() -> None:
    """`A` scores ten rows of a tenth, exactly 1, and `B` one whole row, exactly 1: a tie.

    MUTANT: the float score sums ten tenths to 0.9999999999999999, so `B` would win by rounding.
    """
    needs = {f"r{i}": ["A", *(f"z{i}_{j}" for j in range(9))] for i in range(10)}
    needs["single"] = ["B"]
    order = waves(needs, {})
    assert order[0][0] == "A"
    assert order[1][0] == "B"


def test_a_wave_note_says_the_wave_the_cost_and_the_rows_freed() -> None:
    """The card's next step names its place in the order."""
    note = wave_note(2, 19, 5, 3)
    assert note.startswith("Wave 2 of 19: change 3 module(s); 5 rows compile")
