# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W400: validating only what a change touches gives exactly the full run's findings.

This file has no target of its own: each test is one, by its name in BUILD.bazel's SHACLINC_ITEMS
(nemik:W2214). A test that is not there runs in no gate, so the last test here names it.
"""

from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from rdflib import Graph, Literal

from nemik.adapter import NEMIK, OSLC_CM, queue_graph
from nemik.blocks import annotate
from nemik.check import shapes
from nemik.queuefiles import QUEUE, workstream_files
from nemik.shaclinc import findings, shacl_results

if TYPE_CHECKING:
    from collections.abc import Callable

    from rdflib.term import Node

FLEET = Path(__file__).parent / "fixtures" / "fleet"


def _fleet() -> Graph:
    queues = workstream_files(FLEET, QUEUE)
    known = frozenset(r for r, _ in queues)
    g = Graph()
    for repo, path in queues:
        g += queue_graph(repo, path, known)
    annotate(g)
    return g


def _cards(g: Graph) -> list[Node]:
    return sorted(set(g.subjects(OSLC_CM.state, None)), key=str)


def _done(g: Graph) -> None:
    n = _cards(g)[0]
    g.remove((n, OSLC_CM.state, None))
    g.add((n, OSLC_CM.state, NEMIK.Done))


def _blocked(g: Graph) -> None:
    n = _cards(g)[-1]
    g.remove((n, OSLC_CM.state, None))
    g.add((n, OSLC_CM.state, NEMIK.Blocked))


def _bad_blocker(g: Graph) -> None:
    g.add((_cards(g)[1], NEMIK.blockedOn, Literal("operator")))


def _untitled(g: Graph) -> None:
    g.remove((_cards(g)[2], NEMIK.title, None))


EDITS: list[Callable[[Graph], None]] = [_done, _blocked, _bad_blocker, _untitled]


@pytest.mark.parametrize(
    "edit", EDITS, ids=["_done", "_blocked", "_bad_blocker", "_untitled"]
)
def test_incremental_equals_full_after_an_edit(edit: Callable[[Graph], None]) -> None:
    """Incremental equals full after an edit."""
    g, sh = _fleet(), shapes()
    key = f"test-{edit.__name__}"
    findings(key, g, sh)
    edit(g)
    inc = sorted(findings(key, g, sh))
    full = sorted(
        (f, s, m) for f, rows in shacl_results(g, sh).items() for s, m, _ in rows
    )
    assert inc == full


def test_edits_in_sequence_stay_equal() -> None:
    """Edits in sequence stay equal."""
    g, sh = _fleet(), shapes()
    findings("test-sequence", g, sh)
    for edit in EDITS:
        edit(g)
        inc = sorted(findings("test-sequence", g, sh))
        full = sorted(
            (f, s, m) for f, rows in shacl_results(g, sh).items() for s, m, _ in rows
        )
        assert inc == full, edit.__name__


def test_every_test_of_this_file_is_an_item_of_the_build() -> None:
    """nemik:W3337: five tests were added here that no target ran, and a green gate did not say so.

    It is an item itself. The edits are an item each; any other test is one by its bare name, which
    runs every case that it has.
    """
    build = (Path(__file__).parents[1] / "BUILD.bazel").read_text(encoding="utf-8")
    rest = build.partition("\nSHACLINC_ITEMS = {\n")[2].partition("\n}\n")[0]
    held = [line.partition('": "')[2].removesuffix('",') for line in rest.splitlines()]
    source = Path(__file__).read_text(encoding="utf-8").splitlines()
    tests = [line for line in source if line.startswith("def test_")]
    here = {line.removeprefix("def ").partition("(")[0] for line in tests}
    by_case = "test_incremental_equals_full_after_an_edit"
    here = (here - {by_case}) | {f"{by_case}[{edit.__name__}]" for edit in EDITS}
    assert sorted(held) == sorted(here)
