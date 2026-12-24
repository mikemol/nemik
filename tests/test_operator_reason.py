# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3090: an operator ask names why only the operator can answer it (github:W452).

github:W440 asked the operator to choose between two built mechanisms. The ask was well phrased and
was never the operator's: a standing ruling had put the choice with the host. The rule under test
reads a reason token after `decide` or `act`, from a closed set, and warns when there is none.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from nemik.adapter import NEMIK, queue_graph, waypoint_uri
from nemik.blocks import annotate, lacks_reason, operator_asks
from nemik.check import shapes
from nemik.shaclinc import findings

if TYPE_CHECKING:
    from pathlib import Path

SAID = "no reason only the operator can move it"
UUID = "87dbbcbf-f648-4d37-97e0-987c942f8284"
# shaped like github:W440's ask: two named, built mechanisms and a choice between them
CHOICE = "lift the hold with option 1, the symlinks, or option 2, the manifest"
W440 = f"operator: decide {CHOICE}"


def _queue(path: Path, blocked_on: list[str]) -> Path:
    """Write a queue file holding one card blocked on the operator.

    Returns:
        The path written.

    """
    card = {
        "symbol": "W1",
        "title": "Lift the hold",
        "status": "blocked",
        "blocked_on": blocked_on,
        "blocked_kind": "human",
        "evidence": "",
    }
    state = {
        "version": 1,
        "project_root": str(path.parent),
        "counter": 1,
        "residue": [],
        "waypoints": [card],
    }
    path.write_text(json.dumps(state), encoding="utf-8")
    return path


def _said(tmp_path: Path, blocked_on: list[str], repo: str = "a") -> bool:
    """Judge one operator-blocked card, read from a queue file on disk.

    Args:
        tmp_path: The test's own directory, which also keys the findings cache.
        blocked_on: The card's blocked_on texts.
        repo: The workstream that holds the card.

    Returns:
        True when the check warns that the card names no reason.

    """
    g = queue_graph(repo, _queue(tmp_path / "paths-forward.json", blocked_on))
    annotate(g)
    node = waypoint_uri(repo, "W1")
    rows = findings(f"reason-{repo}-{tmp_path}", g, shapes())
    said = [severity for focus, severity, m in rows if focus == node and SAID in m]
    assert all(severity.endswith("#Warning") for severity in said)
    assert bool(said) == ((node, NEMIK.askNoReason, None) in g)
    return bool(said)


def test_a_w440_shaped_choice_is_warned(tmp_path: Path) -> None:
    """The witness: a design choice between two mechanisms, with no reason token."""
    assert _said(tmp_path, [W440])


def test_the_same_choice_citing_the_ruling_it_contradicts_is_not(
    tmp_path: Path,
) -> None:
    """The witness's other half: the same card carrying [ruling-conflict] and a uuid."""
    ask = f"operator: decide [ruling-conflict] {UUID} {CHOICE}"
    assert not _said(tmp_path, [ask])


@pytest.mark.parametrize(
    "ask",
    [
        "operator: act [credential] create a read-only token for the exporter",
        "operator: act [sudo] sudo /usr/local/bin/apply-host",
        "operator: act [physical] reseat the drive in bay 3",
        "operator: decide [ruling-conflict] feedback-no-cloudflare.md allow the tunnel?",
        "operator: decide [sign-off] publish, outside the 2026-10-29 review grant",
        "Operator: Decide [Credential] which account holds the key",
    ],
)
def test_each_reason_in_the_closed_set_is_accepted(ask: str) -> None:
    """Every reason passes once it carries what it has to name."""
    assert not lacks_reason([ask])


@pytest.mark.parametrize(
    "ask",
    [
        W440,
        "operator: decide [design] which mechanism",
        "operator: decide [ruling-conflict] it contradicts a ruling",
        "operator: decide [ruling-conflict] 87dbbcbf the short id is not the record",
        "operator: decide [sign-off] publish the page",
        "operator: act [credential]",
        "operator: decide which token to rotate [credential]",
        "the operator's approval of the layout",
    ],
)
def test_a_reason_that_names_nothing_is_not_a_reason(ask: str) -> None:
    """A token outside the set, out of place, or without what it must cite does not count."""
    assert lacks_reason([ask])


def test_every_ask_on_a_card_owes_its_own_reason(tmp_path: Path) -> None:
    """One reasoned ask does not carry a second, unreasoned one."""
    assert _said(tmp_path, ["operator: act [physical] reseat the drive", W440])


def test_a_cited_card_beside_a_reasoned_ask_owes_nothing(tmp_path: Path) -> None:
    """Only asks are judged: a waypoint citation on the same card is no ask."""
    asks = ["operator: act [physical] reseat the drive", "github:W9"]
    assert not _said(tmp_path, asks)


@pytest.mark.parametrize(
    "blocked_on", ["operator", "operator approved the plan", "once the tree is green"]
)
def test_a_block_that_states_no_ask_is_left_to_its_own_finding(
    tmp_path: Path, blocked_on: str
) -> None:
    """Unstated and answered blocks have a warning already, and a condition asks for nothing."""
    assert not _said(tmp_path, [blocked_on])


def test_an_act_in_an_errand_repo_owes_no_reason_and_a_decision_does(
    tmp_path: Path,
) -> None:
    """An errand repo's acts are the operator's own (nemik:W460); a choice there is still asked."""
    assert not _said(tmp_path, ["operator: act put the glasses in the bag"], "life")
    assert _said(tmp_path, ["operator: act put the glasses in the bag"], "a")
    assert _said(tmp_path, ["operator: decide which gate the repo gets"], "life")


def test_the_reason_does_not_split_one_ask_into_two(tmp_path: Path) -> None:
    """Two repos asking the same thing still group when only one has added its reason."""
    plain = "operator: decide which store holds the tokens"
    reasoned = "operator: decide [credential] which store holds the tokens"
    both = queue_graph("a", _queue(tmp_path / "a.json", [plain]))
    both += queue_graph("b", _queue(tmp_path / "b.json", [reasoned]))
    same = {row["ref"]: row["same_ask"] for row in operator_asks(both)}
    assert same == {"a:W1": ["b:W1"], "b:W1": ["a:W1"]}
