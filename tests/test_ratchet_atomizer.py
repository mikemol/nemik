# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1994: tools/ratchet_atomizer.py plans a leaf per key and an umbrella per ratchet."""

import json

import pytest
from ratchet_atomizer import (
    TITLE_LIMIT,
    Held,
    Row,
    Settled,
    grouped,
    leaf_title,
    plan,
    rows_from_entries,
    settle,
    umbrella_title,
)

CODON = "codon-baseline.json"
RETROS = "retro-baseline.json"


def _waiting(imports: dict[str, list[str]], carded: str) -> dict[str, str]:
    """Plan a card for each letter of `carded` and group them by the imports.

    Returns:
        For each letter, the letters its card waits on.

    """
    planned = plan([Row(CODON, name, name, "") for name in carded])
    *leaves, umbrella = grouped(planned, imports)
    assert umbrella == planned[-1]
    key = {s.title: s.key for s in leaves}
    return {s.key: "".join(key[t] for t in s.waits_on) for s in leaves}


def test_a_leaf_waits_on_the_nearest_leaves_its_file_imports() -> None:
    """A reaches c only through b, so it waits on b; it reaches d through x, which has no card."""
    imports = {"a": ["b", "x"], "b": ["c"], "x": ["d"]}
    assert _waiting(imports, "abcd") == {"a": "bd", "b": "c", "c": "", "d": ""}
    assert _waiting({}, "ab") == {"a": "", "b": ""}


def test_files_that_import_each_other_do_not_wait_on_each_other() -> None:
    """MUTANT: an edge per import would deadlock a and b; both still wait on c, past the loop."""
    imports = {"a": ["b"], "b": ["a", "c"], "c": ["c"]}
    assert _waiting(imports, "abc") == {"a": "c", "b": "c", "c": ""}


def test_leaves_of_two_ratchets_do_not_wait_on_each_other() -> None:
    """Each ratchet is its own group: a card in one says nothing of the other's debt."""
    rows = [Row(CODON, "a", "a", ""), Row("other.json", "b", "b", "")]
    assert grouped(plan(rows), {"a": ["b"]}) == plan(rows)


def _held(symbol: str, key: str, *, closed: bool = False) -> Held:
    return Held(symbol, CODON, key, closed)


def test_a_leaf_closes_only_when_its_key_has_left_the_census() -> None:
    """W1 may have paid one rule of two and stays; W2 is gone; W4 only starts like W3."""
    rows = [Row(CODON, "ask", "", "stripped"), Row(CODON, "wake", "", "stripped")]
    cards = [
        _held("W1", "ask"),
        _held("W2", "trs"),
        _held("W3", "wake"),
        _held("W4", "wake_cli"),
        Held("W5", "other.json", "ask", closed=False),
    ]
    assert settle(rows, [CODON, "other.json"], cards) == Settled(("W2", "W4", "W5"), ())


def test_two_keys_whose_titles_are_cut_alike_are_told_apart() -> None:
    """MUTANT: matched by title, W2 stayed open for W1's debt. The plan refuses such a pair."""
    one, two = "k" * 400 + "1", "k" * 400 + "2"
    assert leaf_title(CODON, one, ()) == leaf_title(CODON, two, ())
    rows = [Row(CODON, one, "", ""), Row(CODON, two, "", "")]
    cards = [_held("W1", one), _held("W2", two), _held("W3", two, closed=True)]
    assert settle(rows[:1], [CODON], cards) == Settled(("W2",), ())
    assert len(plan(rows[:1])) == len(plan(rows[1:])) == len(rows)
    with pytest.raises(ValueError, match="share the title"):
        plan(rows)


def test_a_plan_says_which_ratchet_and_key_each_card_pays() -> None:
    """What the apply step records on a card, so that settle can be given it back."""
    leaf, umbrella = plan([Row(CODON, "ask", "src/nemik/ask.py", "stripped")])
    assert (leaf.ratchet, leaf.key) == (CODON, "ask")
    assert (umbrella.ratchet, umbrella.key) == (CODON, "")


def test_a_ratchet_that_was_not_read_closes_nothing() -> None:
    """No rows means paid down only for a ratchet the census read and gave a value for."""
    cards = [_held("W1", "ask")]
    assert settle([], [CODON], cards).close == ("W1",)
    assert settle([], [], cards).close == ()
    assert settle([Row(CODON, "unknown", "", "")], [CODON], cards).close == ()


def test_a_card_closed_while_its_key_is_owed_is_named() -> None:
    """MUTANT: trusting the hand would let a card claim a fall the ratchet does not show."""
    cards = [_held("W1", "ask", closed=True), _held("W2", "trs", closed=True)]
    rows = [Row(CODON, "ask", "", "stripped")]
    assert settle(rows, [CODON], cards) == Settled((), ("W1",))


def _printed(ratchet: str, key: str, file: str | None, rule: str | None) -> str:
    """Spell one entry as the census prints it.

    Returns:
        The JSON line.

    """
    entry: dict[str, str | None] = {
        "file": file,
        "key": key,
        "kind": "baseline",
        "ratchet": ratchet,
        "rule": rule,
    }
    return json.dumps(entry)


PRINTED = [
    _printed(CODON, "ask_cli/as_written", "ask_cli", "as_written"),
    _printed(CODON, "ask_cli/stripped", "ask_cli", "stripped"),
    _printed("pyproject.toml", "tests/a.py/S101", "tests/a.py", "S101"),
    _printed("list.txt", "a line", None, None),
    _printed(RETROS, "0", None, None),
    "",
]


def test_printed_entries_are_keyed_by_file_and_a_module_gets_its_path() -> None:
    """MUTANT: the census key holds the rule, so keeping it would plan two cards for ask_cli."""
    assert rows_from_entries(PRINTED, {CODON: "src/nemik"}, {RETROS}) == [
        Row(CODON, "ask_cli", "src/nemik/ask_cli.py", "as_written"),
        Row(CODON, "ask_cli", "src/nemik/ask_cli.py", "stripped"),
        Row("pyproject.toml", "tests/a.py", "tests/a.py", "S101"),
        Row("list.txt", "a line", "", ""),
    ]


def test_a_ratchet_left_out_gets_neither_leaf_nor_umbrella() -> None:
    """The control names it: not left out, the write-once list does get its two cards."""
    kept = [s.title for s in plan(rows_from_entries(PRINTED, {}, ()))]
    left = [s.title for s in plan(rows_from_entries(PRINTED, {}, {RETROS}))]
    assert [t for t in kept if t not in left] == [
        leaf_title(RETROS, "0", ()),
        umbrella_title(RETROS),
    ]


ROWS = [
    Row("hooks/pyproject.toml", "src/a.py", "src/a.py", "E501"),
    Row("hooks/pyproject.toml", "src/a.py", "src/a.py", "D103"),
    Row("hooks/pyproject.toml", "src/b.py", "src/b.py", "E501"),
    Row("codon-baseline.json", "ask_cli", "src/nemik/ask_cli.py", "as_written"),
    Row("codon-baseline.json", "ask_cli", "src/nemik/ask_cli.py", "stripped"),
]
LEAVES = 3
UMBRELLAS = 2


def test_a_leaf_per_key_and_an_umbrella_per_ratchet() -> None:
    """Five rows of three keys are three leaves and two umbrellas, each waiting on its leaves."""
    specs = plan(ROWS)
    titles = [s.title for s in specs]
    assert len(specs) == LEAVES + UMBRELLAS
    assert titles[-2:] == [
        umbrella_title("codon-baseline.json"),
        umbrella_title("hooks/pyproject.toml"),
    ]
    hooks = next(s for s in specs if s.title == umbrella_title("hooks/pyproject.toml"))
    assert hooks.waits_on == (
        leaf_title("hooks/pyproject.toml", "src/a.py", ("D103", "E501")),
        leaf_title("hooks/pyproject.toml", "src/b.py", ("E501",)),
    )
    assert all(not s.waits_on for s in specs[:LEAVES])


def test_the_rules_of_a_key_are_listed_in_its_leaf_sorted() -> None:
    """MUTANT: one leaf per entry would plan two cards for src/a.py and two for ask_cli."""
    titles = [s.title for s in plan(ROWS)]
    assert (
        "Ratchet hooks/pyproject.toml: remove the entries of src/a.py (D103, E501)"
        in titles
    )
    assert (
        "Ratchet codon-baseline.json: remove the entries of ask_cli (as_written, stripped)"
        in titles
    )
    assert sum("src/a.py" in t for t in titles) == 1


def test_a_leaf_carries_the_keys_file_as_its_manifest() -> None:
    """The two modes of one module share one manifest file, so they are one leaf."""
    spec = next(s for s in plan(ROWS) if "ask_cli" in s.title and not s.waits_on)
    assert spec.manifest == ("src/nemik/ask_cli.py",)


def test_a_title_depends_on_the_key_and_its_rules_alone() -> None:
    """The same rows plan to the same titles, in any row order for the leaves' set."""
    again = plan(list(reversed(ROWS)))
    assert {s.title for s in plan(ROWS)} == {s.title for s in again}
    assert leaf_title("r", "k", ("A",)) != leaf_title("r", "k", ("A", "B"))


def test_an_unknown_row_and_a_repeated_row_are_planned_once_or_not_at_all() -> None:
    """MUTANT: planning the unknown row or a duplicate would add a card the census lacks."""
    rows = [*ROWS, Row("x", "unknown", "", ""), ROWS[0]]
    assert len(plan(rows)) == len(plan(ROWS))


def test_a_title_stays_within_the_writers_limit() -> None:
    """A long key is cut, so the writer does not refuse the title."""
    assert len(leaf_title("r", "k" * 400, ("E501",))) <= TITLE_LIMIT
