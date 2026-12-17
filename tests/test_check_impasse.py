# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2852: nemik-check warns a ratchet impasse that only another repo can clear."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from rdflib import Graph

from nemik.check import add_impasse_warnings, survey
from nemik.pacecli import pace_gap

RATCHET = "walls.json"


def _queue(root: Path, repo: str, waypoints: list[dict[str, object]]) -> None:
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    body: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": len(waypoints),
        "residue": [],
        "waypoints": waypoints,
    }
    path.write_text(json.dumps(body), encoding="utf-8")


def _paydown(waits_on: list[str]) -> dict[str, object]:
    return {
        "symbol": "W1",
        "title": "pay the ratchet down",
        "status": "blocked" if waits_on else "ready",
        "blocked_on": waits_on,
        "touches": [f"file:{RATCHET}!w"],
        "next_bounded_step": "x",
    }


def _other() -> list[dict[str, object]]:
    return [
        {
            "symbol": "W1",
            "title": "the other repo's card",
            "status": "ready",
            "next_bounded_step": "x",
        }
    ]


def _behind(repo: str) -> list[str]:
    return [f"file:{RATCHET}"] if repo == "a" else []


def _warnings(waits_on: list[str]) -> list[str]:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        _queue(root, "a", [_paydown(waits_on)])
        _queue(root, "b", _other())
        merged = Graph()
        for _, graph, _ in survey(root, check=False, gate=""):
            if graph is not None:
                merged += graph
    by_repo: dict[str, list[tuple[str, str, str]]] = {}
    add_impasse_warnings(merged, by_repo, ["a", "b"], _behind)
    return [
        f"{repo}: {severity}: {message}"
        for repo, findings in by_repo.items()
        for severity, _, message in findings
    ]


def test_a_paydown_waiting_on_another_repo_is_warned() -> None:
    """Warn a, whose only paydown card waits on b."""
    found = _warnings(["b:W1"])
    assert len(found) == 1
    assert found[0].startswith("a: Warning: ")
    assert f"behind its paydown rate on {RATCHET}" in found[0]
    assert "b:W1" in found[0]


def test_a_paydown_the_repo_can_work_is_quiet() -> None:
    """MUTANT: warning every behind repo would file its own forcing function as weather."""
    assert _warnings([]) == []


def test_a_paydown_waiting_on_a_bare_repo_name_is_warned() -> None:
    """MUTANT: dropping a target with no state reads a wait on b itself as local."""
    found = _warnings(["b"])
    assert len(found) == 1
    assert "(b)" in found[0]


def test_a_paydown_waiting_on_the_operator_is_quiet() -> None:
    """MUTANT: the operator's node is not another repo."""
    assert _warnings(["operator: decide which"]) == []


def test_a_missing_pace_file_is_said() -> None:
    """Say the pace is unread, never nothing."""
    with tempfile.TemporaryDirectory() as tmp:
        assert "could not be read" in pace_gap(Path(tmp) / "none.json")


def test_a_pace_file_with_no_unknown_row_has_no_gap() -> None:
    """MUTANT: warning on every readable file would never go quiet."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "ratchet-pace.json"
        path.write_text(
            '{"as_of": "2026-12-17T00:00:00Z", "window": "10"}\n', encoding="utf-8"
        )
        assert not pace_gap(path)
