# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1040: a tombstoned ratchet leaves the pace, a silent one stays unknown.

nemik:W3227: what a renamed one owed goes to its successor, which would else start at the floor. A
debt that nothing remembers, or a tombstone that cannot be read, is told and never read as paid.
"""

from pathlib import Path

import pytest

from nemik import hostroot_cli
from nemik.pacepublish import read_pace
from nemik.pacerun import (
    forgotten,
    inherited,
    pace_document_floored,
    rename_faults,
    retired_of,
    tombstones_of,
    with_history,
)
from nemik.ratchetseries import renamed_series

ENDED = (
    '{"metric":{"repo":"r","ratchet":"x.json","guessed":"false"},'
    '"values":[3,3],"timestamps":[1000,2000]}\n'
)
GOING = (
    '{"metric":{"repo":"r","ratchet":"y.json","guessed":"false"},'
    '"values":[2,2,2,2],"timestamps":[1000,2000,300000,400000]}\n'
)
LISTED = (
    '{"metric":{"repo":"r","ratchet":"x.json","reason":"paid-to-zero-and-removed"},'
    '"values":[1,1],"timestamps":[300000,400000]}\n'
)
LAPSED = LISTED.replace("[1,1]", "[1,0]")
STAMP = "2026-10-27T02:00:00Z"
KEY = "r\nx.json"
NEW = "r\ny.json"
RENAME = LISTED.replace("paid-to-zero-and-removed", 'renamed-to","to":"y.json')
NO_LABEL = RENAME.replace(',"to":"y.json"', "")
LACKS = "r x.json is renamed and its tombstone lacks a name"
NOT_REMEMBERED = "r y.json was x.json, whose requirement is not remembered"
OWED = (
    '{"metric":{"repo":"r","ratchet":"x.json"},'
    '"values":[2,5],"timestamps":[1000,2000]}\n'
)


def _at(*values: int) -> str:
    # y.json's series with these values, beside x.json's, which ended
    return ENDED + GOING.replace("[2,2,2,2]", str(list(values)))


def test_a_tombstone_names_the_ratchet_while_its_newest_sample_is_set() -> None:
    """The store lists a tombstone as 1 on every run; a sample of 0 is no tombstone."""
    assert retired_of(LISTED) == [KEY]
    assert retired_of(LAPSED) == []
    assert retired_of("") == []


def test_an_ended_series_with_a_tombstone_leaves_the_pace() -> None:
    """The ratchet that ended and is listed retired has no row; the one still written keeps its."""
    stones = tombstones_of(LISTED)
    text = pace_document_floored(ENDED + GOING, "", STAMP, {}, stones)
    assert "x.json" not in text
    assert "y.json" in text


def test_an_ended_series_without_a_tombstone_stays_unknown() -> None:
    """Silence alone is not a retirement: the row stays, and reads unknown."""
    text = pace_document_floored(ENDED + GOING, "", STAMP, {})
    assert "x.json" in text
    assert "unknown" in text


def test_a_tombstone_does_not_drop_a_series_that_is_still_written() -> None:
    """A path that reappears after its tombstone is a new ratchet, judged again."""
    stones = tombstones_of(LISTED.replace("x.json", "y.json"))
    assert stones.retired == [NEW]
    assert "y.json" in pace_document_floored(GOING, "", STAMP, {}, stones)


@pytest.mark.parametrize(
    ("text", "want", "faults"),
    [
        (RENAME, {KEY: NEW}, []),
        (RENAME.replace("[1,1]", "[1,0]"), {}, []),
        (LISTED, {}, []),
        (NO_LABEL, {}, [LACKS]),
        (RENAME.replace('"to":"y.json"', '"to":""'), {}, [LACKS]),
        (
            "\nnot JSON\n" + RENAME,
            {KEY: NEW},
            ["line 2 of the tombstones cannot be read"],
        ),
    ],
)
def test_a_rename_is_followed_or_told(
    text: str, want: dict[str, str], faults: list[str]
) -> None:
    """Only a tombstone of another reason has no successor to name; a blank line is no line."""
    assert renamed_series(text) == (want, faults)


@pytest.mark.parametrize(
    ("priors", "renames", "want"),
    [
        ({"a": 5}, {"a": "b"}, 5),
        ({"a": 5, "b": 7}, {"a": "b"}, 7),
        ({"a": 5, "b": 5}, {"a": "b"}, 5),
        ({"a": 5, "c": 3}, {"a": "b", "c": "b"}, 8),
    ],
)
def test_the_successor_owes_what_its_predecessors_did(
    priors: dict[str, int], renames: dict[str, str], want: int
) -> None:
    """The sum of several, and once it has inherited they are not added a second time."""
    assert inherited(priors, renames)["b"] == want


@pytest.mark.parametrize("priors", [{"a": 5}, {"a": 5, "b": 5}])
def test_a_chain_of_renames_is_followed_once(priors: dict[str, int]) -> None:
    """Before b has inherited and after: c owes a's 5, and not 10."""
    out = inherited(priors, {"a": "b", "b": "c"})
    assert out == {"a": 5, "b": 5, "c": 5}


def test_a_loop_of_renames_ends() -> None:
    """Two tombstones that name each other are a mistake, not a hang."""
    loop = {"a": "b", "b": "a"}
    assert inherited({"a": 5}, loop) == {"a": 5, "b": 5}
    assert forgotten({"a": 5}, loop) == {"a": ["b"]}


def test_a_requirement_of_nothing_is_remembered_and_a_missing_one_is_not() -> None:
    """Down a chain too: c rests on b and on a, and only what is missing is named."""
    chain = {"a": "b", "b": "c"}
    assert forgotten({"a": 0, "b": 0}, chain) == {}
    assert forgotten({"b": 0}, chain) == {"b": ["a"], "c": ["a"]}
    assert forgotten({}, {"a": "c", "b": "c"}) == {"c": ["a", "b"]}


@pytest.mark.parametrize(
    ("values", "floors", "want"),
    [
        ((8, 8, 8, 8), {KEY: 5}, ("behind", 0, 5)),
        ((8, 8, 8, 3), {KEY: 5}, ("ok", 5, 3)),
        ((8, 8, 8, 3), {}, ("unknown", 5, 1)),
        ((8, 8, 8, 3), {KEY: 0}, ("ok", 5, 1)),
        ((8, 8, 8, 8), {}, ("behind", 0, 1)),
        ((3, 3, 3, 0), {}, ("ok", 3, 0)),
    ],
)
def test_a_forgotten_debt_never_reads_as_a_paid_one(
    values: tuple[int, ...], floors: dict[str, int], want: tuple[str, int, int]
) -> None:
    """x.json became y.json. Ok on what is known is unknown while x.json's debt is not.

    Behind on what is known stays behind, as a forgotten debt can only add to it, and at zero
    nothing is owed whatever it was.
    """
    stones = tombstones_of(RENAME)
    text = pace_document_floored(_at(*values), "", STAMP, floors, stones)
    assert read_pace(text)[2] == [("r", "y.json", *want)]
    told = [] if KEY in floors else [NOT_REMEMBERED]
    assert rename_faults("", floors, stones) == told


@pytest.mark.parametrize(
    ("renames", "cut", "want"),
    [
        ({}, [], [5, 4]),
        ({"a": "c"}, [], [7, 5, 5, 4]),
        ({"b": "c"}, [], [9, 5, 5, 4]),
        ({"a": "b", "b": "c"}, [], [11, 9, 9, 5, 5, 4]),
        ({"a": "none", "none": "c"}, [], [7, 5, 5, 4]),
        ({"a": "c", "b": "c"}, [], [5, 4]),
        ({"a": "b", "b": "c"}, ["b"], [9, 5, 5, 4]),
        ({"a": "b", "b": "c"}, ["c"], [5, 4]),
        ({"a": "c", "c": "a"}, [], [7, 5, 5, 4]),
    ],
)
def test_a_successor_has_the_history_of_what_it_was(
    renames: dict[str, str], cut: list[str], want: list[int]
) -> None:
    """nemik:W2248: the older falls stand, and the step at the rename is none.

    Two renamed to one have no history that is the sum's, and nothing goes before a re-baseline.
    """
    held = {"a": [30, 28], "b": [24, 20], "c": [5, 4]}
    assert with_history("c", held, renames, cut) == want


@pytest.mark.parametrize(
    ("listed", "state", "seen"),
    [(RENAME, "ok", 4), (LISTED, "behind", 0)],
)
def test_a_new_name_alone_does_not_make_a_ratchet_behind(
    listed: str, state: str, seen: int
) -> None:
    """nemik:W2248: x.json fell the 4 it owes, then became y.json, which counts otherwise.

    The 9 to 20 at the rename is no rise. Without the link y.json has fallen by nothing. The old
    path has no row and is not read as ended (nemik:W2249).
    """
    export = _at(20, 20, 20, 20).replace("[3,3]", "[13,9]")
    stones = tombstones_of(listed)
    text = pace_document_floored(export, "", STAMP, {KEY: 4, NEW: 4}, stones)
    assert read_pace(text)[2] == [("r", "y.json", state, seen, 4)]
    assert '"value": "20"' in text


def test_a_name_that_no_run_ever_sent_does_not_break_the_chain() -> None:
    """nemik:W2248: x.json became z.json and then y.json between two gate runs."""
    first = RENAME.replace('"to":"y.json"', '"to":"z.json"')
    second = RENAME.replace('"ratchet":"x.json"', '"ratchet":"z.json"')
    export = _at(2, 2, 2, 2).replace("[3,3]", "[13,9]")
    stones = tombstones_of(first + second)
    known = {KEY: 0, "r\nz.json": 0}
    text = pace_document_floored(export, "", STAMP, known, stones)
    assert read_pace(text)[2] == [("r", "y.json", "ok", 4, 1)]


def test_nothing_goes_before_a_declared_rebaseline() -> None:
    """nemik:W2248: codon-baseline.json has one, 264 to 168. It starts there after a rename too."""
    name = "codon-baseline.json"
    export = _at(264, 264, 168, 168).replace("[3,3]", "[290,264]")
    stones = tombstones_of(RENAME.replace("y.json", name).replace('"r"', '"nemik"'))
    text = pace_document_floored(
        export.replace("y.json", name).replace('"r"', '"nemik"'),
        "",
        STAMP,
        {"nemik\nx.json": 0},
        stones,
    )
    assert read_pace(text)[2] == [("nemik", name, "behind", 0, 1)]


def test_a_ratchet_that_is_still_written_keeps_its_history_to_itself() -> None:
    """nemik:W2248: its fall is not credited twice, once to it and once to its successor."""
    going = GOING.replace("y.json", "x.json").replace("[2,2,2,2]", "[13,13,13,9]")
    stones = tombstones_of(RENAME)
    text = pace_document_floored(going + GOING, "", STAMP, {KEY: 0}, stones)
    rows = [("r", "x.json", "ok", 4, 1), ("r", "y.json", "behind", 0, 1)]
    assert read_pace(text)[2] == rows


def _exported(selector: str, _root: Path, since: str) -> str:
    # The store: x.json's requirement is older than the short window
    asked = selector.partition("ratchet=~")[2]
    return OWED if since == "30d" and asked.startswith('"x') else ""


def test_a_renamed_ratchet_is_asked_of_the_store_over_the_long_window() -> None:
    """Without a rename it is not asked, and what the store lacks is left out, not put at 0."""
    ask = hostroot_cli.required_floors
    assert ask(Path(), _exported, {KEY: NEW}) == {KEY: 5}
    assert ask(Path(), _exported, {}) == {}


def test_the_debt_is_kept_when_the_store_has_forgotten_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The second run has nemik's own copy alone. The published file has no row of x.json."""
    monkeypatch.setattr(hostroot_cli, "PRIOR_DIR", tmp_path / "own")
    out, stones = tmp_path / "pace.json", tombstones_of(RENAME)
    known: dict[str, int] = {KEY: 5}
    for at in (8, 3):
        judged = hostroot_cli.judge_pace(_at(8, 8, 8, at), out, STAMP, known, stones)
        assert judged == 0
        assert "x.json" not in out.read_text(encoding="utf-8")
        known = {}
    row = ("r", "y.json", "ok", 5, 3)
    assert read_pace(out.read_text(encoding="utf-8"))[2] == [row]
    assert "not followed" not in capsys.readouterr().err


def test_what_cannot_be_followed_is_counted_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A tombstone that cannot be read, and a debt that nothing remembers, in one run."""
    monkeypatch.setattr(hostroot_cli, "PRIOR_DIR", tmp_path / "own")
    stones = tombstones_of("not JSON\n" + RENAME)
    out = tmp_path / "pace.json"
    assert hostroot_cli.judge_pace(_at(8, 8, 8, 3), out, STAMP, {}, stones) == 0
    told = capsys.readouterr().err
    unread = "line 1 of the tombstones cannot be read"
    assert f"rename 1 of 2 not followed: {unread}" in told
    assert f"rename 2 of 2 not followed: {NOT_REMEMBERED}" in told
