# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3256: a baseline that only shrinks is not shrunk from a root that is not the fleet's.

Both tools keep the ids that the check still refuses. Under a wrong root the check sees no retro of
the other repos, so --write would have dropped every id of theirs and said that it was done.
"""

import json
from typing import TYPE_CHECKING

import pytest
import retro_handoff_baseline
import retro_sustain_baseline

from nemik.check import RootUnprovenError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

HELD = '["b:R1", "c:R2"]\n'
TOOLS = [
    (retro_handoff_baseline, retro_handoff_baseline.main),
    (retro_sustain_baseline, retro_sustain_baseline.main),
]


def _queue(root: Path, repo: str, enables: list[str]) -> None:
    """Write a queue of one card that enables these."""
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    card: dict[str, object] = {"symbol": "W1", "title": "t", "status": "ready"}
    card["enables"] = enables
    doc: dict[str, object] = {
        "version": 1,
        "project_root": str(root / repo),
        "counter": 9,
        "residue": [],
        "waypoints": [card],
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


@pytest.mark.parametrize(("tool", "main"), TOOLS)
def test_a_wrong_root_drops_no_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: object,
    main: Callable[[list[str]], int],
) -> None:
    """Repo a names b, which has no queue there: refused, and the file is as it was."""
    root, kept = tmp_path / "root", tmp_path / "baseline.json"
    kept.write_text(HELD, encoding="utf-8")
    monkeypatch.setattr(tool, "FILE", kept)
    _queue(root, "a", ["b:W1"])
    with pytest.raises(RootUnprovenError):
        main(["--root", str(root), "--write"])
    assert kept.read_text(encoding="utf-8") == HELD


@pytest.mark.parametrize(("tool", "main"), TOOLS)
def test_a_root_that_is_proven_is_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tool: object,
    main: Callable[[list[str]], int],
) -> None:
    """With b's queue there and no retro refused, both ids go: the refusal is of the root alone."""
    root, kept = tmp_path / "root", tmp_path / "baseline.json"
    kept.write_text(HELD, encoding="utf-8")
    monkeypatch.setattr(tool, "FILE", kept)
    _queue(root, "a", ["b:W1"])
    _queue(root, "b", [])
    assert main(["--root", str(root), "--write"]) == 0
    assert kept.read_text(encoding="utf-8") == "[]\n"
