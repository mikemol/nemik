# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3256: a card that was not found is absent, or unknown, or was looked for elsewhere.

On 2026-12-27 a hook ran the check over a root that held one queue. Every edge into another repo
read as naming nothing, 181 of them as Violations. Three things look the same in the graph:

- a workstream whose queue was tried and refused: whether the card exists is unknown;
- a prefix that no workstream has, under a root that is proven: it is wrong, a Violation;
- a root that is not the fleet's: nothing is judged there, and no row is printed.
"""

import json
from typing import TYPE_CHECKING

import pytest

from nemik.check import (
    RootUnprovenError,
    main,
    probe_violators,
    survey,
    sustain_violators,
)

if TYPE_CHECKING:
    from pathlib import Path

ABSENT = "neither a waypoint nor residue"
UNKNOWN = "whether the cards exist is unknown"
NOT_RUN = 3  # the exit that mtools' hook stores as a failure, and never as findings
Row = tuple[str, str, str]


def _queue(root: Path, repo: str, enables: list[str]) -> None:
    """Write a queue of cards W1 and W2, the first of which enables these."""
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    cards: list[dict[str, object]] = [
        {"symbol": "W1", "title": "t", "status": "ready", "enables": enables},
        {"symbol": "W2", "title": "u", "status": "ready"},
    ]
    doc: dict[str, object] = {
        "version": 1,
        "project_root": str(root / repo),
        "counter": 9,
        "residue": [],
        "waypoints": cards,
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


def _refused(root: Path, repo: str) -> None:
    """Write a queue that no reader takes."""
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    path.write_text("{ not json", encoding="utf-8")


def _found(root: Path) -> list[Row]:
    """Survey a root.

    Returns:
        (severity, symbol, message) of what is said of repo a.

    """
    return next(found for repo, _, found in survey(root) if repo == "a")


def _absent(found: list[Row]) -> list[tuple[str, str]]:
    """Keep what is called absent.

    Returns:
        (severity, the card that the row says is named), sorted.

    """
    return sorted(
        (severity, said.split(" names ")[1].split(",")[0])
        for severity, _, said in found
        if ABSENT in said
    )


def test_a_card_of_a_queue_that_was_refused_is_unknown(tmp_path: Path) -> None:
    """One Warning counts the edges and names the first; no row says that a card is absent."""
    _queue(tmp_path, "a", ["b:W7", "b:W8", "c:W1"])
    _refused(tmp_path, "b")
    _queue(tmp_path, "c", [])
    found = _found(tmp_path)
    assert _absent(found) == []
    told = [(severity, said) for severity, _, said in found if UNKNOWN in said]
    assert [severity for severity, _ in told] == ["Warning"]
    assert "2 enables or caused_by edge(s) here name cards of b (W1 names" in told[0][1]


def test_a_prefix_that_no_workstream_has_is_wrong(tmp_path: Path) -> None:
    """The root holds what the other edge names, so luthen is a typo: a Violation, as before."""
    _queue(tmp_path, "a", ["luthen:W5", "c:W1"])
    _queue(tmp_path, "c", [])
    found = _found(tmp_path)
    assert _absent(found) == [("Violation", "luthen:W5")]
    assert not [said for _, _, said in found if UNKNOWN in said]


def test_a_card_that_a_read_queue_does_not_hold_is_absent(tmp_path: Path) -> None:
    """The prefix is right and the symbol is not."""
    _queue(tmp_path, "a", ["c:W1", "c:W77"])
    _queue(tmp_path, "c", [])
    assert _absent(_found(tmp_path)) == [("Violation", "c:W77")]


def test_a_root_without_the_workstreams_its_queues_name_is_not_judged(
    tmp_path: Path,
) -> None:
    """The incident: one queue, whose edges name others. No reader of findings answers there."""
    _queue(tmp_path, "a", ["b:W1", "c:W1"])
    with pytest.raises(RootUnprovenError, match=r"2 name one .*\(b, c\) and 0 one"):
        list(survey(tmp_path))
    for reader in (probe_violators, sustain_violators):
        with pytest.raises(RootUnprovenError):
            reader(tmp_path)


def test_the_command_says_why_it_did_not_judge_and_prints_no_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The reason is the whole answer."""
    _queue(tmp_path, "a", ["b:W1"])
    with pytest.raises(SystemExit) as stopped:
        main(["--root", str(tmp_path)])
    assert stopped.value.code == NOT_RUN
    out = capsys.readouterr().out
    assert out.startswith("NEMIK-CHECK error: RootUnprovenError: ")
    assert "VIOLATES" not in out
    assert "Warning" not in out


@pytest.mark.parametrize("words", [[], ["--digest"], ["--warnings"], ["--integrity"]])
def test_a_root_with_no_queue_is_not_clean(
    tmp_path: Path, words: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W3271: nothing to judge is no pass, and one line says so in each mode that judges."""
    (tmp_path / "a" / "src").mkdir(parents=True)
    with pytest.raises(SystemExit) as stopped:
        main(["--root", str(tmp_path), *words])
    assert stopped.value.code == NOT_RUN
    out = capsys.readouterr().out
    assert out.startswith("NEMIK-CHECK error: ")
    assert "holds no workstream's queue, so nothing is judged" in out
    assert len(out.splitlines()) == 1
    assert list(survey(tmp_path)) == []


@pytest.mark.parametrize("enables", [[], ["W2"], ["b:W1", "c:W1"]])
def test_a_root_is_judged_when_its_edges_do_not_speak_against_it(
    tmp_path: Path, enables: list[str]
) -> None:
    """A lone repo that names no other is judged, and as many edges landed as lost is enough."""
    _queue(tmp_path, "a", enables)
    if enables[1:]:
        _queue(tmp_path, "c", [])
    absent = [("Violation", "b:W1")] if enables[1:] else []
    assert _absent(_found(tmp_path)) == absent


def test_the_graphs_are_read_under_any_root(tmp_path: Path) -> None:
    """Only a judgment needs the proof: a caller that takes the queues alone still gets them."""
    _queue(tmp_path, "a", ["b:W1"])
    assert [repo for repo, _, _ in survey(tmp_path, check=False)] == ["a"]
