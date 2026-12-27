# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3237: the incremental check sees a change of what a filter's groups read.

It judges a card again when a triple changes whose predicate a shape names, and it did not see those
named inside FILTER(NOT EXISTS { ... } || NOT EXISTS { ... }): five of them, all of retros.
"""

import json
import re
from typing import TYPE_CHECKING

import pytest
from rdflib.namespace import SH

from nemik.adapter import queue_graph
from nemik.check import shapes
from nemik.shaclinc import findings, watched_predicates
from nemik.shapedepth import UNBOUNDED, depth, predicates

if TYPE_CHECKING:
    from pathlib import Path

A = "<https://example.org/a>"
B = "<https://example.org/b>"
C = "<https://example.org/c>"
PROPERTY = re.compile(r"<[^>]*/nemik/ns#([a-z]\w*)>\s")
FINDING = {
    "finding_card": "W1",
    "finding_owner": "the session",
    "due": "2026-12-31",
    "finding_witness": "a query",
}
HANDOFF = {"instrument": "a letter", "channel": "its inbox", "operator": "self"}


def _judge(tmp: Path, key: str, part: str, without: str) -> list[tuple[str, str]]:
    """Judge a complete retro with one field of its finding or its handoff left out.

    Args:
        tmp: Where the queue file goes.
        key: The run whose last verdicts are kept.
        part: `findings` or `handoff`.
        without: The field to leave out; empty for none.

    Returns:
        (card, message) for each finding, sorted.

    """
    left = {
        name: {k: v for k, v in fields.items() if (name, k) != (part, without)}
        for name, fields in (("findings", FINDING), ("handoff", HANDOFF))
    }
    retro: dict[str, object] = {
        "id": "a:R1",
        "card": "W1",
        "trigger": "the gate refused a stack",
        "root": "nothing ran the registry targets with the stack's own",
        "precommit": "run them together",
        "frozen_timeline": "sha256:abc",
        "delta": "two of them failed",
        "sustain": ["the event-ordered wait"],
        "enforcement_layer": "gate",
        "findings": [left["findings"]],
        "handoff": left["handoff"],
    }
    card = {"symbol": "W1", "title": "t", "status": "ready", "evidence": ""}
    state: dict[str, object] = {"version": 1, "counter": 1, "project_root": "x"}
    state.update({"residue": [], "waypoints": [card], "retros": [retro]})
    path = tmp / "paths-forward.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    judged = findings(key, queue_graph("a", path), shapes())
    return sorted((str(node), text) for node, _, text in judged)


@pytest.mark.parametrize(
    ("part", "field"),
    [
        ("handoff", "instrument"),
        ("handoff", "channel"),
        ("findings", "finding_owner"),
        ("findings", "due"),
        ("findings", "finding_witness"),
    ],
)
def test_a_field_that_goes_and_comes_back_changes_the_verdict_each_time(
    tmp_path: Path, part: str, field: str
) -> None:
    """The kept run says what a run with nothing kept says, after either edit."""
    kept = f"{tmp_path} kept"
    whole = _judge(tmp_path, kept, part, "")
    short = _judge(tmp_path, kept, part, field)
    assert short == _judge(tmp_path, f"{tmp_path} fresh", part, field)
    assert len(short) == len(whole) + 1
    assert _judge(tmp_path, kept, part, "") == whole


def test_every_property_of_nemik_that_a_shape_reads_is_watched() -> None:
    """Over the shapes that ship, so a query written another way later is held to it too."""
    graph = shapes()
    texts = [str(text) for text in graph.objects(None, SH.select)]
    named: list[str] = PROPERTY.findall("\n".join(texts))
    assert "handoffChannel" in named
    assert set(named) - watched_predicates(graph, texts) == set()


def test_a_filters_groups_are_patterns_and_its_comparisons_are_not() -> None:
    """The one read before, FILTER NOT EXISTS { ... }, and the two joined by an `or`."""
    first = f"NOT EXISTS {{ $this {A} ?x . FILTER(STRLEN(STR(?x)) > 0) }}"
    query = f"SELECT $this WHERE {{ $this {C} ?z FILTER({first} || ?z = {B}) }}"
    assert predicates(query) == [C, A]


@pytest.mark.parametrize(
    "beside",
    [
        f'REGEX(?x, "{{?y {B} ?z}}")',
        '?x = "a ) b"',
        f"?x > 1 # it's {{?y {B} ?z}} and a (\n",
    ],
)
def test_what_a_quoted_text_or_a_comment_holds_is_not_the_querys(beside: str) -> None:
    """A brace would be a group, and a parenthesis would end the filter or keep it open."""
    query = f"SELECT $this WHERE {{ $this {A} ?x FILTER({beside}) }}"
    assert predicates(query) == [A]
    assert depth([query]) == 1


@pytest.mark.parametrize(
    "form",
    [
        "?x = 'a'",
        '?x = """a"""',
        r'?x = "a\"{ b"',
        '?x = "a',
        "?x = <https://example.org/a(b>",
    ],
)
def test_a_form_the_reader_does_not_know_is_never_guessed_at(form: str) -> None:
    """Any predicate may be read then, and at any distance: the run after it is a full one."""
    query = f"SELECT $this WHERE {{ $this {A} ?x FILTER({form}) }}"
    assert predicates(query) == ["?"]
    assert depth([query]) == UNBOUNDED


def test_no_shape_that_ships_has_such_a_form() -> None:
    """One that had would be judged right and slowly, so it is refused here, by its text."""
    texts = [str(text) for text in shapes().objects(None, SH.select)]
    assert [text for text in texts if "?" in predicates(text)] == []
    assert [text for text in texts if depth([text]) == UNBOUNDED] == []


def test_a_chain_inside_a_filters_group_counts_for_the_radius() -> None:
    """Were it left out, a change two hops off would not reach the card that reads it."""
    inner = f"NOT EXISTS {{ $this {A} ?x . ?x {B} ?y }}"
    query = f"SELECT $this WHERE {{ $this {C} ?z FILTER({inner} || {inner}) }}"
    assert depth([query]) == len("xy")
