# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3203: a goal's rows say which card supports which finding, across repos, done ones too."""

import json

import jsonschema
import pytest
from rdflib import RDF, Graph

from nemik.adapter import NEMIK, OSLC_CM, STATE, waypoint_uri
from nemik.apischema import schemas_text, unmanifested
from nemik.cards import Card
from nemik.metrics import counted_goals, finding_lines
from nemik.packaged import text
from nemik.supports import findings, goals, support_rows, supporters

HOST = "host"
GOAL, FAST, SLOW = "host:W1", "host:W2", "host:W3"
# (cite, state, waits for, enabled by)
Planted = tuple[str, str, list[str], list[str]]
# three repos: b:W1 is done, so the writer has taken it out of W2's blockers and only its own
# enables edge is left; a:W1 supports both findings
FLEET: list[Planted] = [
    (GOAL, "blocked", [FAST, SLOW], []),
    (FAST, "blocked", ["a:W1"], ["a:W1", "b:W1"]),
    (SLOW, "blocked", ["a:W1"], []),
    ("a:W1", "ready", [], []),
    ("b:W1", "done", [], []),
]
PAGE = "supports/host.json"
GOAL_LINE = "# TYPE nemik_finding_goal_unresolved gauge"
TYPE_LINE = "# TYPE nemik_finding_cards gauge"


def _graph(planted: list[Planted]) -> Graph:
    """Plant the cards as a graph, and a dropped card, host:W8.

    Returns:
        The graph.

    """
    g = Graph()
    g.add((waypoint_uri(HOST, "W8"), RDF.type, NEMIK.Dropped))
    node = {cite: waypoint_uri(*cite.split(":")) for cite, _, _, _ in planted}
    for cite, state, waits, enabled in planted:
        g.add((node[cite], OSLC_CM.state, STATE[state]))
        for blocker in waits:
            g.add((node[cite], NEMIK.waitsFor, node[blocker]))
        for source in enabled:
            g.add((node[source], NEMIK.enables, node[cite]))
    return g


def test_the_gauge_counts_each_findings_open_and_done_cards_by_repo() -> None:
    """nemik:W3204: a finished card still counts; a finding nothing supports is two zeros."""
    bare: Planted = ("host:W4", "ready", [], [])
    goal: Planted = (GOAL, "blocked", [FAST, SLOW, "host:W4"], [])
    lines = finding_lines(_graph([goal, *FLEET[1:], bare]), [GOAL])
    assert lines == [
        GOAL_LINE,
        'nemik_finding_goal_unresolved{goal="host:W1"} 0',
        TYPE_LINE,
        'nemik_finding_cards{finding="host:W2",repo="a",state="open"} 1',
        'nemik_finding_cards{finding="host:W2",repo="a",state="done"} 0',
        'nemik_finding_cards{finding="host:W2",repo="b",state="open"} 0',
        'nemik_finding_cards{finding="host:W2",repo="b",state="done"} 1',
        'nemik_finding_cards{finding="host:W2",repo="host",state="open"} 0',
        'nemik_finding_cards{finding="host:W2",repo="host",state="done"} 0',
        'nemik_finding_cards{finding="host:W3",repo="a",state="open"} 1',
        'nemik_finding_cards{finding="host:W3",repo="a",state="done"} 0',
        'nemik_finding_cards{finding="host:W3",repo="host",state="open"} 0',
        'nemik_finding_cards{finding="host:W3",repo="host",state="done"} 0',
        'nemik_finding_cards{finding="host:W4",repo="host",state="open"} 0',
        'nemik_finding_cards{finding="host:W4",repo="host",state="done"} 0',
    ]


def test_a_goal_that_is_no_card_is_told_and_has_no_counts() -> None:
    """A zero would say that nothing supports it, and silence would not say why it is empty.

    W9 is mistyped, and W8 was dropped: a dropped card has no state, so it is no card here.
    """
    assert finding_lines(_graph(FLEET), ["host:W9", "host:W8"]) == [
        GOAL_LINE,
        'nemik_finding_goal_unresolved{goal="host:W9"} 1',
        'nemik_finding_goal_unresolved{goal="host:W8"} 1',
        TYPE_LINE,
    ]


def test_the_counted_goals_are_the_declared_ones() -> None:
    """No list declares none; the one that ships names github's goal and nothing else."""
    declared = '[finding_goals]\ncards = ["x:W2", "x:W1"]\n'
    assert counted_goals(declared) == ["x:W2", "x:W1"]
    assert counted_goals("local = 1\n") == []
    assert counted_goals(text("rank-weights.toml")) == ["github:W484"]


def _cards(planted: list[Planted]) -> dict[str, Card]:
    return {
        cite: Card(cite, state, f"title of {cite}", waits, enabled)
        for cite, state, waits, enabled in planted
    }


def _places(planted: list[Planted]) -> list[str]:
    """Read where each card stands.

    Returns:
        Each row's kind, then the goal and the finding that its kind has, then its card.

    """
    names = ("kind", "goal", "finding", "card")
    rows = support_rows(_cards(planted), HOST)
    return [" ".join(row[name] for name in names if name in row) for row in rows]


def test_each_supporter_stands_under_the_finding_it_supports() -> None:
    """The levels are kept, a parent first, and a card that supports two findings is under both.

    MUTANTS: read from blocked_on alone, the done card is lost; from enables alone, SLOW has none.
    """
    assert _places(FLEET) == [
        f"goal {GOAL}",
        f"finding {GOAL} {FAST}",
        f"supporter {GOAL} {FAST} a:W1",
        f"supporter {GOAL} {FAST} b:W1",
        f"finding {GOAL} {SLOW}",
        f"supporter {GOAL} {SLOW} a:W1",
    ]


def test_a_row_says_what_the_card_is() -> None:
    """Its repo, state and title, so that the page asks for nothing else."""
    (row,) = [r for r in support_rows(_cards(FLEET), HOST) if r["card"] == "b:W1"]
    assert (row["repo"], row["state"], row["title"]) == ("b", "done", "title of b:W1")


def _judge() -> jsonschema.Draft202012Validator:
    """Read the published schema of the rows.

    Returns:
        Its validator.

    """
    schema: dict[str, object] = json.loads(schemas_text()["supports/<repo>.json"])
    return jsonschema.Draft202012Validator(schema)


def test_every_row_has_the_fields_of_its_kind_and_no_other() -> None:
    """The rows as they are made, by the publish check and by the schema a reader is given."""
    rows = support_rows(_cards(FLEET), HOST)
    own = {"kind", "card", "repo", "state", "title"}
    supporter = ("supporter", ["finding", "goal"])
    assert [(row.get("kind"), sorted(set(row) - own)) for row in rows] == [
        ("goal", []),
        ("finding", ["goal"]),
        supporter,
        supporter,
        ("finding", ["goal"]),
        supporter,
    ]
    assert unmanifested(PAGE, rows) == []
    assert _judge().is_valid(rows)


GOOD = {"kind": "goal", "card": "h:W1", "repo": "h", "state": "ready", "title": "t"}


@pytest.mark.parametrize(
    ("kind", "more", "said"),
    [
        ("goal", {"goal": "h:W1"}, f"{PAGE} goal.goal"),
        ("finding", {"goal": "h:W1", "finding": "h:W1"}, f"{PAGE} finding.finding"),
        ("finding", {}, f"{PAGE} finding lacks goal"),
        ("supporter", {"goal": "h:W1"}, f"{PAGE} supporter lacks finding"),
        ("umbrella", {}, f"{PAGE}: no kind of row is umbrella"),
    ],
)
def test_a_row_whose_kind_and_fields_disagree_is_refused(
    kind: str, more: dict[str, str], said: str
) -> None:
    """In both places; the rows are written here, so that no fault of the maker can hide one."""
    row = {**GOOD, "kind": kind, **more}
    assert unmanifested(PAGE, [row]) == [said]
    assert not _judge().is_valid([row])
    assert _judge().is_valid([GOOD])


def test_a_row_with_no_kind_is_refused() -> None:
    """Its fields alone are not read as a kind, though they are those of a goal."""
    row = {name: text for name, text in GOOD.items() if name != "kind"}
    assert unmanifested(PAGE, [row]) == [f"{PAGE}: no kind of row is None"]
    assert not _judge().is_valid([row])


def test_a_finding_that_nothing_supports_yet_is_still_shown() -> None:
    """It is work nobody has carded, which is what the reader looks for."""
    bare: Planted = ("host:W4", "ready", [], [])
    goal: Planted = (GOAL, "blocked", [FAST, SLOW, "host:W4"], [])
    assert _places([goal, *FLEET[1:], bare])[-1] == f"finding {GOAL} host:W4"


def test_a_dropped_card_is_on_no_level() -> None:
    """Neither as a supporter nor as a finding nor as a goal."""
    gone: Planted = ("a:W1", "dropped", [], [])
    left = _cards([*FLEET[:3], gone, FLEET[4]])
    assert supporters(left, FAST) == ["b:W1"]
    lost: Planted = (SLOW, "dropped", ["a:W1"], [])
    assert findings(_cards([*FLEET[:2], lost, *FLEET[3:]]), GOAL) == [FAST]
    over: Planted = (GOAL, "dropped", [FAST, SLOW], [])
    assert goals(_cards([over, *FLEET[1:]]), HOST) == []


def test_only_the_top_open_card_of_the_repo_is_a_goal() -> None:
    """A step of a goal is not one, nor a finished goal, nor a goal of another repo."""
    assert goals(_cards(FLEET), HOST) == [GOAL]
    assert goals(_cards(FLEET), "a") == []
    peer: Planted = ("a:W9", "blocked", [GOAL], [])
    assert goals(_cards([peer, *FLEET]), HOST) == [GOAL]
    above: Planted = ("host:W9", "blocked", [GOAL, SLOW], [])
    assert goals(_cards([above, *FLEET]), HOST) == ["host:W9"]
    finished: Planted = (GOAL, "done", [FAST, SLOW], [])
    assert goals(_cards([finished, *FLEET[1:]]), HOST) == []


def test_a_goal_has_two_findings_and_keeps_its_place_as_they_are_done() -> None:
    """With one finding it is a step and its work; with both finished it is still to be closed."""
    alone: Planted = (GOAL, "blocked", [FAST], [])
    assert goals(_cards([alone, FLEET[1], *FLEET[3:]]), HOST) == []
    ends: list[Planted] = [
        (GOAL, "blocked", [], [FAST, SLOW]),
        (FAST, "done", [], ["b:W1"]),
        (SLOW, "done", [], []),
        FLEET[4],
    ]
    assert goals(_cards(ends), HOST) == [GOAL]


def test_a_goal_is_not_shown_under_a_finding_it_once_enabled() -> None:
    """The finding is done, so the goal is no step of it, and the old edge is still there."""
    ends: list[Planted] = [
        (GOAL, "blocked", [SLOW], [FAST]),
        (FAST, "done", [], [GOAL]),
        *FLEET[2:4],
    ]
    assert _places(ends) == [
        f"goal {GOAL}",
        f"finding {GOAL} {FAST}",
        f"finding {GOAL} {SLOW}",
        f"supporter {GOAL} {SLOW} a:W1",
    ]


def test_cards_that_wait_on_each_other_end_the_walk() -> None:
    """Two levels are read and no more, so a cycle is not followed; no card supports itself."""
    knot: list[Planted] = [
        (GOAL, "blocked", [GOAL, FAST, SLOW], []),
        (FAST, "blocked", [FAST, "a:W1"], []),
        (SLOW, "blocked", [], []),
        ("a:W1", "blocked", [FAST, GOAL], []),
    ]
    assert _places(knot) == [
        f"goal {GOAL}",
        f"finding {GOAL} {FAST}",
        f"supporter {GOAL} {FAST} a:W1",
        f"finding {GOAL} {SLOW}",
    ]
