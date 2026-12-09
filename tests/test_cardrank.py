# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W713: the plain-edge downstream weight equals the rdflib one on a fixture fleet."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import TYPE_CHECKING

import pytest
from rdflib import Graph

from nemik.adapter import NEMIK, OSLC_CM, queue_graph
from nemik.cardrank import (
    cone,
    downstream_weight,
    grounded,
    parse_weights,
    salience,
    unknowns,
)
from nemik.exact import Rat
from nemik.flow import solve
from nemik.index import downstream_weight as graph_weight
from nemik.index import ref_of, successors
from nemik.score import Weights, load_weights

if TYPE_CHECKING:
    from pathlib import Path

LOCAL, PEER, PEER_BLOCKED = 5, 3, 2
CYCLE_LEN = 2
WEIGHTS = Weights(local=LOCAL, peer=PEER, peer_blocked=PEER_BLOCKED, operator=0)
TOLERANCE = 1e-9
CHAIN_RESISTANCE = 2.0


def _card(
    symbol: str, status: str, enables: list[str], waits: list[str]
) -> dict[str, object]:
    """Build one queue entry.

    Args:
        symbol: Its symbol.
        status: Its state.
        enables: The cards it enables.
        waits: The cards it is blocked on.

    Returns:
        The entry.

    """
    return {
        "symbol": symbol,
        "title": f"card {symbol}",
        "status": status,
        "enables": enables,
        "blocked_on": waits,
        "blocked_kind": "agent" if waits else None,
    }


def _fleet(root: Path) -> Graph:
    """Two repos with local and cross-repo edges, a done card and a blocked peer.

    Args:
        root: A scratch directory.

    Returns:
        The merged graph.

    """
    queues: dict[str, list[dict[str, object]]] = {
        "alpha": [
            _card("W1", "ready", ["W2", "beta:W5"], []),
            _card("W2", "ready", ["W3", "W4"], []),
            _card("W3", "done", ["W4"], []),
            _card("W4", "blocked", [], ["W2"]),
        ],
        "beta": [
            _card("W5", "blocked", ["W6"], ["alpha:W1"]),
            _card("W6", "ready", [], []),
        ],
    }
    merged = Graph()
    known = frozenset(queues)
    for repo, cards in queues.items():
        path = root / f"{repo}.json"
        body: dict[str, object] = {
            "version": 1,
            "counter": 9,
            "project_root": f"/fixture/{repo}",
            "residue": [],
            "waypoints": cards,
        }
        path.write_text(json.dumps(body))
        merged += queue_graph(repo, path, known)
    return merged


def _edges(
    needs: dict[str, list[str]], front: set[str], nodes: list[str]
) -> list[tuple[str, str, float]]:
    """List a cone's dependencies as unit-conductance edges, as flow.solve builds them.

    Args:
        needs: card -> the cards it waits on.
        front: The ready cards.
        nodes: The cone's cards.

    Returns:
        (card, prerequisite, 1.0) for each dependency of a card that is not ready.

    """
    return [(u, p, 1.0) for u in nodes if u not in front for p in needs.get(u, [])]


def test_every_card_weighs_the_same_both_ways(tmp_path: Path) -> None:
    """For each card in the fleet the plain-edge weight equals the graph weight."""
    g = _fleet(tmp_path)
    nodes = sorted(set(g.subjects(OSLC_CM.state, None)), key=str)
    succ = {ref_of(n): sorted(ref_of(s) for s in successors(g, n)) for n in nodes}
    done = {ref_of(n) for n in nodes if (n, OSLC_CM.state, NEMIK.Done) in g}
    blocked = {ref_of(n) for n in nodes if (n, OSLC_CM.state, NEMIK.Blocked) in g}
    weights = (LOCAL, PEER, PEER_BLOCKED)
    assert nodes
    for n in nodes:
        plain = downstream_weight(succ, done, blocked, ref_of(n), weights)
        assert plain == graph_weight(g, n, WEIGHTS)


def test_a_card_with_nothing_downstream_weighs_nothing() -> None:
    """A card nothing waits on has no weight."""
    assert downstream_weight({"a:W1": []}, set(), set(), "a:W1", (1, 1, 1)) == 0


def test_a_done_card_is_not_traversed() -> None:
    """Weight stops at a done card, and a cycle ends on the visited set."""
    succ = {"a:W1": ["a:W2"], "a:W2": ["a:W3"], "a:W3": ["a:W1"]}
    assert downstream_weight(succ, {"a:W2"}, set(), "a:W1", (1, 0, 0)) == 0
    assert downstream_weight(succ, set(), set(), "a:W1", (1, 0, 0)) == CYCLE_LEN


def test_the_weights_read_from_text_equal_rank_load_weights() -> None:
    """On the packaged file, parse_weights returns what rank.load_weights does (nemik:W868)."""
    text = files("nemik.data").joinpath("rank-weights.toml").read_text()
    want = load_weights(text)
    assert parse_weights(text) == (
        want.local,
        want.peer,
        want.peer_blocked,
        want.operator,
    )


def test_an_unnamed_operator_weight_is_zero_and_a_table_is_not_read() -> None:
    """A text without `operator` weighs an ask nothing; a later table's key is not top level."""
    text = "local = 1\npeer = 2  # a comment\npeer_blocked = 8\n[order]\nlocal = 99\n"
    assert parse_weights(text) == (1, 2, 8, 0)
    assert load_weights(text).operator == 0


def test_a_missing_required_weight_is_a_key_error_in_both_readers() -> None:
    """The top level must name local, peer and peer_blocked; a missing one raises KeyError."""
    text = "local = 1\npeer = 2\n"
    with pytest.raises(KeyError, match="peer_blocked"):
        parse_weights(text)
    with pytest.raises(KeyError, match="peer_blocked"):
        load_weights(text)


def test_a_cone_holds_the_source_and_everything_it_needs_sorted() -> None:
    """A diamond: the source, both branches and the shared prerequisite, once each (nemik:W870)."""
    needs = {"a": ["c", "b"], "b": ["d"], "c": ["d"], "d": []}
    assert cone(needs, {"d"}, "a") == ["a", "b", "c", "d"]
    assert unknowns(cone(needs, {"d"}, "a"), {"d"}) == ["a", "b", "c"]


def test_a_ready_card_ends_the_walk_and_a_cycle_ends_on_the_visited_set() -> None:
    """The frontier has no prerequisites to follow; a loop does not run away."""
    assert cone({"a": ["b"], "b": ["c"], "c": []}, {"b"}, "a") == ["a", "b"]
    assert cone({"a": ["b"], "b": ["a"]}, set(), "a") == ["a", "b"]
    assert cone({"a": ["b"]}, {"a"}, "a") == ["a"]


def test_a_card_nothing_needs_has_a_cone_of_itself() -> None:
    """A source with no prerequisites is its own cone, and with no front every card is unknown."""
    assert cone({}, set(), "a") == ["a"]
    assert unknowns(["a", "b"], set()) == ["a", "b"]


def test_a_chain_has_the_series_resistance_and_all_the_demand_arrives() -> None:
    """A chain a-b-d (d ready): unit edges in series, 2 at the source, all of 1 into d."""
    needs = {"a": ["b"], "b": ["d"], "d": []}
    front = {"d"}
    nodes = cone(needs, front, "a")
    into, potential = grounded(_edges(needs, front, nodes), front, nodes, "a", 1.0)
    assert abs(potential["a"] - CHAIN_RESISTANCE) < TOLERANCE
    assert abs(into["d"] - 1.0) < TOLERANCE


def test_the_float_solve_matches_the_exact_one_on_a_shared_prerequisite() -> None:
    """Branches sharing a prerequisite compete for it; floats agree with flow.solve."""
    needs = {"a": ["b", "c"], "b": ["d", "e"], "c": ["e"], "d": [], "e": []}
    front = {"d", "e"}
    nodes = cone(needs, front, "a")
    into, potential = grounded(_edges(needs, front, nodes), front, nodes, "a", 1.0)
    exact = solve({"a": Rat(1)}, needs, front)
    for card in sorted(front):
        want = float(exact.fibre.get(card, {}).get("a", Rat(0)))
        assert abs(into.get(card, 0.0) - want) < TOLERANCE
    assert abs(potential["a"] - float(exact.potential["a"])) < TOLERANCE
    assert abs(sum(into.values()) - 1.0) < TOLERANCE


def test_a_component_with_no_ground_raises() -> None:
    """Without a ready card in the cone no pivot can be non-zero at the end."""
    needs = {"a": ["b"], "b": []}
    nodes = cone(needs, set(), "a")
    with pytest.raises(ZeroDivisionError):
        grounded(_edges(needs, set(), nodes), set(), nodes, "a", 1.0)


NEEDS = {
    "a": ["b", "c"],
    "b": ["d", "e"],
    "c": ["e"],
    "d": [],
    "e": [],
    "x": ["y"],
    "y": ["x"],
}
FRONT = {"d", "e"}
DEMAND = {"a": 1.0, "b": 2.0, "x": 3.0, "d": 0.5}


def test_the_float_salience_matches_flow_solve_on_a_fleet_with_every_case() -> None:
    """Shared prerequisites, a ready source and one with no ground: salience and stranded agree."""
    got, stranded = salience(DEMAND, NEEDS, FRONT)
    exact = solve(
        {k: Rat(*v.as_integer_ratio()) for k, v in DEMAND.items()}, NEEDS, FRONT
    )
    assert sorted(got) == sorted(exact.salience)
    for card in got:
        assert abs(got[card] - float(exact.salience[card])) < TOLERANCE
    assert stranded == {k: float(v) for k, v in exact.stranded.items()}
    assert sorted(stranded) == ["x"]


def test_the_demand_is_all_accounted_for() -> None:
    """What reaches the ready cards plus what is stranded is what was injected."""
    got, stranded = salience(DEMAND, NEEDS, FRONT)
    total = sum(got.values()) + sum(stranded.values())
    assert abs(total - sum(DEMAND.values())) < TOLERANCE


def test_no_demand_gives_no_salience() -> None:
    """A source with nothing injected is skipped, and an empty demand answers nothing."""
    assert salience({"a": 0.0}, NEEDS, FRONT) == ({}, {})
    assert salience({}, NEEDS, FRONT) == ({}, {})
