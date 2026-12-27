# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W240: the flow model beside the old downstream weight, on a fleet solvable by hand."""

from __future__ import annotations

from typing import TYPE_CHECKING

import installed
import pytest
from mikemol.procrun.proc import TimeoutExpired, capture
from rdflib import Graph

from nemik.check import survey
from nemik.exact import Rat
from nemik.flow import Flow
from nemik.salience import AskEffect, AuditOptions, ask_effect, audit, cone_of, show
from nemik.score import load_weights

if TYPE_CHECKING:
    from pathlib import Path


def test_an_effect_is_stranded_when_the_solve_found_no_ready_card() -> None:
    """nemik:W3200: whether the demand lands is given when the effect is made."""
    flow = Flow({}, {}, {"a:W1": Rat(1)}, {}, {})
    assert AskEffect("a:W1", [], [], cone_of("a:W1", flow)).stranded
    assert not AskEffect("a:W2", [], [], cone_of("a:W2", flow)).stranded


def _pf(state: Path, *args: str) -> None:
    cmd = [*installed.script("mikemol-paths-forward"), "--state", str(state), *args]
    # W1244: a gate run once stalled here for 300 s with no output; bound the call and name it
    try:
        done = capture(cmd, timeout=120)
    except TimeoutExpired as e:
        stalled = f"the writer stalled 120 s on {args}: {e.stderr!r}"
        raise AssertionError(stalled) from e
    assert done.returncode == 0, done.stderr


def _wait(state: Path, card: str, on: list[str]) -> None:
    _pf(
        state,
        "--update",
        card,
        "--status",
        "blocked",
        "--blocked-kind",
        "agent",
        "--blocked-on",
        *on,
    )


def _queue(tmp_path: Path, titles: tuple[str, ...]) -> Path:
    (tmp_path / "a" / ".claude").mkdir(parents=True)
    state = tmp_path / "a" / ".claude" / "paths-forward.json"
    _pf(state, "--init")
    for title in titles:
        _pf(state, "--add", title, "--next", "do it")
    return state


def _fleet(tmp_path: Path) -> Path:
    # W1, W2 ready. W3 needs both (a conjunctive split). W4 needs W1 only.
    state = _queue(tmp_path, ("one", "two", "three", "four"))
    _wait(state, "W3", ["W1", "W2"])
    _wait(state, "W4", ["W1"])
    return tmp_path


def _ask_fleet(tmp_path: Path) -> Path:
    # W1, W2 ready. W3 needs W1, W4 needs W2: a tie, so W1 first. The ask W5 needs W2 as well.
    state = _queue(tmp_path, ("one", "two", "three", "four", "the ask"))
    for card, on in (("W3", "W1"), ("W4", "W2"), ("W5", "W2")):
        _wait(state, card, [on])
    return tmp_path


def _graph(root: Path) -> Graph:
    g = Graph()
    for _, qg, _ in survey(root):
        if qg is not None:
            g += qg
    return g


def test_a_conjunctive_card_splits_its_demand_and_a_sole_dependent_does_not(
    tmp_path: Path,
) -> None:
    """A conjunctive card splits its demand and a sole dependent does not."""
    result = audit(_graph(_fleet(tmp_path)), "a")
    local = Rat(load_weights().local)
    by_ref = {r.ref: r for r in result.rows}
    assert Rat(by_ref["a:W1"].old) == Rat(2) * local
    assert Rat(by_ref["a:W2"].old) == local
    assert by_ref["a:W1"].new == local * Rat(3, 2)
    assert by_ref["a:W2"].new == local / Rat(2)
    assert result.flow.stranded == {}


def test_both_arms_agree_when_the_split_does_not_change_the_order(
    tmp_path: Path,
) -> None:
    """Both arms agree when the split does not change the order."""
    result = audit(_graph(_fleet(tmp_path)), "a")
    assert result.old_order() == result.new_order() == ["a:W1", "a:W2"]
    assert result.disagreements() == []


def test_the_gap_between_the_arms_is_the_contested_sources(tmp_path: Path) -> None:
    """The gap between the arms is the contested sources."""
    result = audit(_graph(_fleet(tmp_path)), "a")
    local = Rat(load_weights().local)
    # W1 is reached by W3 (shared with W2) and W4 (W1 alone): only W3 is contested.
    assert result.contested("a:W1") == [("a:W3", local, local / Rat(2), ["a:W2"])]
    row = {r.ref: r for r in result.rows}["a:W1"]
    lost = sum(
        (demand - part for _, demand, part, _ in result.contested("a:W1")), Rat(0)
    )
    assert Rat(row.old) - lost == row.new


def test_a_recorded_gap_on_a_waiting_card_adds_demand_that_flows_to_its_cone(
    tmp_path: Path,
) -> None:
    """W3 needs W1 and W2; one gap on W3 adds 1 of demand, split between them."""
    gap: dict[str, object] = {"gate": "constructible"}
    result = audit(
        _graph(_fleet(tmp_path)), "a", options=AuditOptions(residue={"a:W3": [gap]})
    )
    local = Rat(load_weights().local)
    assert result.rows[0].new == local * Rat(3, 2) + Rat(1, 2)
    assert result.rows[1].new == local / Rat(2) + Rat(1, 2)


def test_a_gap_that_names_the_card_that_closes_it_pulls_that_card_up(
    tmp_path: Path,
) -> None:
    """W4 needs only W1.

    Its gap names a:W2 as the closer, so W2 becomes a prerequisite of W4: W2's score rises and
    nothing is stranded.
    """
    graph = _graph(_fleet(tmp_path))
    plain = audit(graph, "a", options=AuditOptions(residue={"a:W4": [{"gate": "g"}]}))
    closer = audit(
        graph,
        "a",
        options=AuditOptions(residue={"a:W4": [{"gate": "g", "closes_ref": "a:W2"}]}),
    )
    plain_w2, closer_w2 = plain.rows[1].new, closer.rows[1].new
    assert closer_w2 > plain_w2
    assert closer.flow.stranded == {}


def test_a_gap_on_a_card_that_is_not_open_is_ignored(tmp_path: Path) -> None:
    """A gap on a card that is not open is ignored."""
    graph = _graph(_fleet(tmp_path))
    gaps: dict[str, list[dict[str, object]]] = {"a:W99": [{"gate": "g"}]}
    assert (
        audit(graph, "a", options=AuditOptions(residue=gaps)).rows
        == audit(graph, "a").rows
    )


def test_display_rounds_but_the_value_stays_exact() -> None:
    """Display rounds but the value stays exact."""
    value = Rat(1, 3)
    assert show(value) == "0.3333"
    assert value * Rat(3) == Rat(1)


def test_nemik_rank_flow_prints_both_arms(tmp_path: Path) -> None:
    """Nemik rank flow prints both arms."""
    done = installed.run("nemik-rank", "a", "--flow", "--root", str(_fleet(tmp_path)))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "flow a: 2 ready" in done.stdout
    assert "0 pair(s) ordered differently" in done.stdout


def test_an_ask_shows_what_it_needs_and_whom_it_displaces(tmp_path: Path) -> None:
    """An ask shows what it needs and whom it displaces."""
    effect = ask_effect(_graph(_ask_fleet(tmp_path)), "a", "a:W5")
    local = Rat(load_weights().local)
    assert effect.needs == [("a:W2", local)]
    assert effect.displaced == [("a:W1", 1, 2)]
    assert not effect.stranded


def test_an_ask_outside_the_ranking_is_refused(tmp_path: Path) -> None:
    """An ask outside the ranking is refused."""
    with pytest.raises(ValueError, match="injects no demand"):
        ask_effect(_graph(_ask_fleet(tmp_path)), "a", "a:W99")


def test_nemik_rank_ask_prints_needs_and_overrides(tmp_path: Path) -> None:
    """Nemik rank ask prints needs and overrides."""
    done = installed.run(
        "nemik-rank", "a", "--ask", "a:W5", "--root", str(_ask_fleet(tmp_path))
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "needs a:W2" in done.stdout
    assert "overrides a:W1: position 1 without the ask, 2 with it" in done.stdout
