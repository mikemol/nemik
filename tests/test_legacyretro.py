# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2491: the first retros, which hold their findings one level down, can be read again."""

import json
from typing import TYPE_CHECKING

from nemik.adapter import NEMIK, queue_graph, workstream_uri
from nemik.check import Finding, add_legacy_retro_infos, legacy_retros_report
from nemik.legacyretro import legacy_of, legacy_text

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

# the shape of nemik:R2 as it is stored, with other words
WRAPPER: dict[str, object] = {
    "id": "a:R2",
    "fixpoint": False,
    "subtracted_set": ["R1-F1", "R1-F2"],
    "retros": [
        {
            "id": "R2-F1",
            "card": "W7",
            "layer": "gate",
            "owner": "a",
            "due": "2026-11-30",
            "trigger": "a red gate",
            "root": "nothing compared\n  the two",
            "witness": "the check runs",
        },
        {"id": "R2-C1", "layer": "gate", "certify_change": "the claim is withdrawn"},
    ],
}
FLAT: dict[str, object] = {"id": "a:R22", "precommit": "p", "findings": []}
UNREADABLE: list[object] = [[], "text", None]


def test_a_wrapper_is_laid_out_and_says_that_nothing_judges_it() -> None:
    """Every field a finding gives is there, each on one line, and an absent one is not named."""
    assert legacy_text("a", [WRAPPER, FLAT]).splitlines() == [
        "a: 1 retros in the legacy form, not held to the retro shapes",
        "a:R2  (legacy form, not held to the retro shapes; fixpoint no, 2 subtracted)",
        "  R2-F1  card W7, layer gate, owner a, due 2026-11-30",
        "    trigger: a red gate",
        "    root: nothing compared the two",
        "    witness: the check runs",
        "  R2-C1  layer gate",
        "    certify_change: the claim is withdrawn",
    ]


def test_an_entry_that_cannot_be_read_is_said_and_hides_no_other() -> None:
    """A stored entry of another shape is a line of its own; the readable ones stay."""
    bad = {**WRAPPER, "retros": ["text", {"card": "W1"}, {"id": "R2-F9"}]}
    lines = legacy_text("a", [bad]).splitlines()
    assert lines[2:] == [
        "  entry 1 cannot be read: it is no object",
        "  entry 2 cannot be read: it has no id",
        "  R2-F9",
    ]
    for value in UNREADABLE:
        held = legacy_text("a", [{**WRAPPER, "retros": value}]).splitlines()
        assert held[2:] == ["  no entry that can be read"]


def test_only_wrappers_are_legacy() -> None:
    """A flat retro, a value that is no retro and a queue with none are not."""
    assert legacy_of([WRAPPER, FLAT, "text"]) == [WRAPPER]
    assert legacy_of(None) == []


def _queue(root: Path, repo: str, retros: list[dict[str, object]]) -> Path:
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    state: dict[str, object] = {"version": 1, "project_root": "/x", "counter": 1}
    state.update({"residue": [], "waypoints": [], "retros": retros})
    path.write_text(json.dumps(state), encoding="utf-8")
    return path


def test_the_repo_is_told_how_many_and_how_to_read_them(tmp_path: Path) -> None:
    """The count alone enters the graph, on the workstream; a repo with none hears nothing."""
    g = queue_graph("a", _queue(tmp_path, "a", [WRAPPER, FLAT]))
    g += queue_graph("b", _queue(tmp_path, "b", [FLAT]))
    assert str(g.value(workstream_uri("a"), NEMIK.legacyRetros)) == "1"
    by_repo: dict[str, list[Finding]] = {}
    add_legacy_retro_infos(g, by_repo)
    assert list(by_repo) == ["a"]
    [(level, focus, text)] = by_repo["a"]
    assert (level, focus) == ("Info", "--")
    assert "nemik-check --legacy-retros --repo a" in text


def test_the_mode_prints_the_repos_that_hold_some_or_the_one_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unnamed, a repo with none is left out; named, it says that it has none."""
    _queue(tmp_path, "a", [WRAPPER])
    _queue(tmp_path, "b", [FLAT])
    assert legacy_retros_report(tmp_path, None) == 0
    assert capsys.readouterr().out == legacy_text("a", [WRAPPER])
    assert legacy_retros_report(tmp_path, "b") == 0
    assert capsys.readouterr().out.startswith("b: 0 retros in the legacy form")
