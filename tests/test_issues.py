# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W366: the issue-tracker export reads back to the projected tasks, keeping every blocker."""

from pathlib import Path

import pytest
from rdflib import Graph

from nemik.adapter import queue_graph
from nemik.blocks import annotate
from nemik.issues import read, to_issues, write
from nemik.mspdi import project
from nemik.projection import decode
from nemik.queuefiles import QUEUE, workstream_files

FLEET = Path(__file__).parent / "fixtures" / "fleet"
GOOD = '{"cite": "a:W1", "title": "t", "state": "open", "blocked_by": ["b:W2"]}'


def _fleet() -> Graph:
    queues = workstream_files(FLEET, QUEUE)
    known = frozenset(r for r, _ in queues)
    g = Graph()
    for repo, path in queues:
        g += queue_graph(repo, path, known)
    annotate(g)
    return g


def test_issues_round_trip_to_the_projection() -> None:
    """Issues round trip to the projection."""
    tasks = project(_fleet())
    back = read(write(tasks))
    assert [(t.cite, t.name, t.done, t.preds) for t in back] == [
        (t.cite, t.name, t.done, t.preds) for t in tasks
    ]
    assert decode(back) == decode(tasks)


@pytest.mark.parametrize(
    ("old", "new", "said"),
    [
        ('"cite": "a:W1"', '"name": "a:W1"', "issue 2's cite is not a string"),
        ('"title": "t"', '"title": 3', "issue 2's title is not a string"),
        ('"open"', "null", "issue 2's state is not a string"),
        ('["b:W2"]', '"b:W2"', "issue 2's blocked_by is not a list"),
        ('["b:W2"]', "[2]", "issue 2's blocker is not a string"),
    ],
)
def test_an_issue_without_a_field_is_refused_by_name(
    old: str, new: str, said: str
) -> None:
    """nemik:W3200: a task read without its cite or its blockers would be imported wrong."""
    with pytest.raises(ValueError, match=said):
        read(f"[{GOOD}, {GOOD.replace(old, new)}]")
    assert [t.cite for t in read(f"[{GOOD}]")] == ["a:W1"]


def test_a_document_that_is_no_list_is_refused() -> None:
    """One issue by itself is not an export, and an empty list is an empty one."""
    with pytest.raises(ValueError, match="the document is not a list"):
        read(GOOD)
    assert read("[]") == []


def test_every_issue_names_its_card_and_repo() -> None:
    """Every issue names its card and repo."""
    for issue in to_issues(project(_fleet())):
        assert str(issue["cite"]) in str(issue["body"])
        assert issue["labels"] == [str(issue["cite"]).partition(":")[0]]
        assert issue["state"] in {"open", "closed"}
