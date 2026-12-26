# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2552, W2563: a superseded retro leaves the judged set through a graph edge.

The sustain and handoff-probe clauses once matched the superseded retro by the TEXT of an IRI
(STRENDS) against a literal `supersedes`. No edge linked the superseder to the retro it retired, so
the incremental SHACL run (nemik.shaclinc, which re-judges only the neighbourhood of a changed
triple) never reached the retro again: a verdict cached before the superseder existed outlived it
(nemik:R22 and nemik:R497, 2026-11-26: a fresh run said clear, the cached one said refused). These
tests plant that pair for each write-once shape that honours supersession and check the join itself,
not a string.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from rdflib import RDF, Graph
from rdflib.namespace import SH

from nemik.adapter import BASE, NEMIK, queue_graph
from nemik.check import shapes
from nemik.shaclinc import findings
from nemik.shapedepth import radius

if TYPE_CHECKING:
    from pathlib import Path

PROBE = "another operator with no self probe"
FILLER = 12
SUSTAIN_RADIUS = 1
PROBE_RADIUS = 2
CLEAN_HANDOFF = {
    "instrument": "mikemol-commit",
    "channel": "a card",
    "operator": "self",
}

# nemik:W2552, W2563: each flaw is the record fields that cause it and the message that names it
FLAWS: dict[str, tuple[dict[str, object], str]] = {
    "thin": ({"sustain": []}, "thin: no sustain"),
    "unprobed": (
        {"handoff": {**CLEAN_HANDOFF, "operator": "other"}},
        PROBE,
    ),
    "unnamed": (
        {"handoff": {"channel": "a card", "operator": "self"}},
        "must name its instrument",
    ),
    "no-delta": ({"delta": ""}, "non-empty computed delta"),
    "no-root": ({"root": ""}, "must name its trigger and its root"),
    "root-is-trigger": (
        {"root": "the gate refused a stack"},
        "the root equals the trigger",
    ),
    "bad-layer": ({"enforcement_layer": "wish"}, "enforcement layer must be one of"),
    "recurring-below-hook": (
        {"enforcement_layer": "memory"},
        "below the hook layer",
    ),
    "recurring-and-silent": (
        {"enforcement_layer": ""},
        "nothing said of what stops it",
    ),
    "unresolved-ruling": (
        {"retired_by": "b:W9", "recurring": False},
        "a ruling that resolves to nothing",
    ),
    "retired-and-recurring": (
        {"retired_by": "W1"},
        "does not also call it recurring",
    ),
    "unexplained-one-off": ({"one_off": True}, "a one-off with no reason"),
    "blameful-root": (
        {"root": "someone forgot to run the registry targets"},
        "the root reads as blame",
    ),
    "no-timeline": ({"frozen_timeline": ""}, "no frozen timeline"),
    "orphan-finding": (
        {"findings": [{"finding_owner": "me"}]},
        "must reference a card (findingCard)",
    ),
    "unowned-finding": (
        {"findings": [{"finding_card": "W3"}]},
        "needs an owner (findingOwner)",
    ),
}


def _retro(ident: str, *, supersedes: str = "", flaw: str = "") -> dict[str, object]:
    """Build a scaffold-form retro the shapes judge clean unless told otherwise.

    Args:
        ident: The retro's id.
        supersedes: The id of the retro it supersedes, or none.
        flaw: A key of FLAWS, whose record fields replace the clean ones, or none.

    Returns:
        The retro record, as a queue's `retros` list holds it.

    """
    retro: dict[str, object] = {
        "id": ident,
        "card": "W1",
        "trigger": "the gate refused a stack",
        "root": "nothing checked the registry targets with the stack's own",
        "contributing": ["a rushed submit"],
        "precommit": "run the registry targets with the stack",
        "frozen_timeline": "sha256:abc",
        "delta": "two registry targets failed that the stack's own did not run",
        "enforcement_layer": "gate",
        "recurring": True,
        "one_off": False,
        "sustain": ["the event-ordered wait"],
        "findings": [{"certify_change": "W3 ready to done"}],
        "handoff": CLEAN_HANDOFF,
    }
    if supersedes:
        retro["supersedes"] = supersedes
    if flaw:
        retro.update(FLAWS[flaw][0])
    return retro


def _graph(folder: Path, repo: str, retros: list[dict[str, object]]) -> Graph:
    """Write a repo's queue with these retros and read it as the survey does.

    Returns:
        The repo's queue graph.

    """
    folder.mkdir(parents=True, exist_ok=True)
    waypoint: dict[str, object] = {
        "symbol": "W1",
        "title": "t",
        "status": "ready",
        "blocked_on": [],
        "enables": [],
        "evidence": "",
    }
    state: dict[str, object] = {
        "version": 1,
        "project_root": str(folder),
        "counter": 1,
        "residue": [],
        "waypoints": [waypoint],
        "retros": retros,
    }
    path = folder / "paths-forward.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    return queue_graph(repo, path)


def _filler(repo: str) -> list[dict[str, object]]:
    """Make retros that pass every shape, so the graph is wider than one neighbourhood.

    Returns:
        FILLER clean retros of the repo.

    """
    return [_retro(f"{repo}:R{100 + n}") for n in range(FILLER)]


def _refused(key: str, g: Graph, needle: str) -> list[str]:
    """Judge a graph and name the retros whose result carries the needle.

    Returns:
        The sorted retro ids (a handoff result names its retro).

    """
    ids: list[str] = []
    for focus, _, message in findings(key, g, shapes()):
        if needle in message:
            ids.append(str(focus).split("/retro/", 1)[1].split("/", 1)[0])
    return sorted(ids)


def _after_a_superseder(
    folder: Path, key: str, flaw: str
) -> tuple[list[str], list[str]]:
    """Judge a queue before R2 supersedes the flawed R1, again after, and once fresh.

    Args:
        folder: A scratch folder.
        key: A cache key unique to the case.
        flaw: The key of FLAWS that R1 carries.

    Returns:
        The refused ids of the incremental run (same key, after) and of a fresh run (new key).

    """
    needle = FLAWS[flaw][1]
    failing = _retro("a:R1", flaw=flaw)
    older = _graph(folder / "x", "a", [failing, *_filler("a")])
    fixer = _retro("a:R2", supersedes="a:R1")
    newer = _graph(folder / "y", "a", [failing, fixer, *_filler("a")])
    assert _refused(key, older, needle) == ["a:R1"]
    return _refused(key, newer, needle), _refused(f"{key}-fresh", newer, needle)


@pytest.mark.parametrize("flaw", sorted(FLAWS))
def test_the_verdict_after_a_superseder_equals_a_fresh_run(
    tmp_path: Path, flaw: str
) -> None:
    """MUTANT: without the clause the cached verdict outlives the superseder of its retro."""
    incremental, fresh = _after_a_superseder(tmp_path, f"incr-{flaw}", flaw)
    assert fresh == []
    assert incremental == fresh


@pytest.mark.parametrize("flaw", sorted(FLAWS))
def test_a_superseder_with_the_same_flaw_is_judged_on_its_own(
    tmp_path: Path, flaw: str
) -> None:
    """Supersession retires the old row only: a superseder failing the shape is a live violation."""
    first = _retro("a:R1", flaw=flaw)
    second = _retro("a:R2", supersedes="a:R1", flaw=flaw)
    g = _graph(tmp_path, "a", [first, second, *_filler("a")])
    assert _refused(f"own-{flaw}", g, FLAWS[flaw][1]) == ["a:R2"]


def test_the_supersedes_object_is_the_superseded_retros_own_node(
    tmp_path: Path,
) -> None:
    """The edge is a graph join: R2's supersedes reaches the node that holds R1's own fields."""
    retros = [_retro("a:R1", flaw="thin"), _retro("a:R2", supersedes="a:R1")]
    g = _graph(tmp_path, "a", retros)
    pairs = [
        (str(other), str(retro))
        for other, _, retro in g.triples((None, NEMIK.supersedes, None))
        if (retro, RDF.type, NEMIK.Retro) in g
        and g.value(g.value(retro, NEMIK.handoff), NEMIK.handoffOperator) is not None
    ]
    assert pairs == [(f"{BASE}a/retro/a:R2", f"{BASE}a/retro/a:R1")]


def test_two_repos_each_holding_an_r1_are_kept_apart(tmp_path: Path) -> None:
    """Repo b's supersedes reaches only b's own R1; naming a's id from b retires nothing of a's."""
    a = _graph(tmp_path / "a", "a", [_retro("a:R1", flaw="unprobed")])
    b = _graph(
        tmp_path / "b",
        "b",
        [
            _retro("b:R1", flaw="unprobed"),
            _retro("b:R2", supersedes="b:R1"),
            _retro("b:R3", supersedes="a:R1"),
        ],
    )
    merged = Graph()
    merged += a
    merged += b
    assert _refused("two-repos", merged, PROBE) == ["a:R1"]


def test_each_supersession_clause_reads_its_superseder_within_the_radius() -> None:
    """The clauses are edge patterns the walker follows: one hop for sustain, two for the others."""
    texts = [str(t) for t in shapes().objects(None, SH.select)]
    clauses = [t for t in texts if "supersedes" in t]
    sustain = [t for t in clauses if "ns#sustain>" in t]
    probe = [t for t in clauses if "ns#selfProbe>" in t]
    named = [t for t in clauses if "ns#handoffInstrument>" in t]
    assert len(sustain) == 1
    assert len(probe) == 1
    assert len(named) == 1
    assert radius(sustain) == SUSTAIN_RADIUS
    assert radius(probe) == PROBE_RADIUS
    assert radius(named) == PROBE_RADIUS
    assert all(radius([t]) <= PROBE_RADIUS for t in clauses)
