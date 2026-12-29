# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W625: the readers keep the SHACL and flow caches in the user's cache directory."""

import json
import os
import shutil
from pathlib import Path

import pytest

from nemik import cachestore
from nemik.check import survey

FLEET = Path(__file__).parent / "fixtures" / "fleet"


def test_the_directory_follows_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """NEMIK_CACHE_DIR wins, then XDG_CACHE_HOME/nemik."""
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "named"))
    assert cachestore.user_dir() == tmp_path / "named"
    monkeypatch.delenv("NEMIK_CACHE_DIR")
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "xdg"))
    assert cachestore.user_dir() == tmp_path / "xdg" / "nemik"


def test_a_survey_of_the_real_root_keeps_its_caches_and_a_later_process_loads_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With the fixture fleet as the root, one survey writes the file; a fresh restore loads it."""
    monkeypatch.setenv("NEMIK_ROOT", str(FLEET))
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path))
    cachestore.RESTORED[0] = False
    assert not (tmp_path / cachestore.user_name()).exists()
    assert sum(1 for _ in survey(FLEET)) > 0
    assert (tmp_path / cachestore.user_name()).exists()
    cachestore.RESTORED[0] = False
    assert cachestore.restore_user()


def test_two_builds_keep_their_own_files(tmp_path: Path) -> None:
    """A file from another build's stamp stays when this build persists (nemik:W630).

    github-8f saw the relay's pushed build and the dev tree read cold every run: one shared name
    meant each overwrote the other's cache.
    """
    other = tmp_path / "build-caches-0123456789abcdef.json"
    other.write_bytes(b"another build's cache")
    cachestore.save(tmp_path, cachestore.user_name())
    assert other.read_bytes() == b"another build's cache"
    assert (tmp_path / cachestore.user_name()).exists()


def test_old_builds_are_pruned_beyond_the_keep_limit(tmp_path: Path) -> None:
    """Only KEEP per-build files stay, the newest."""
    for i in range(cachestore.KEEP + 3):
        old = tmp_path / f"build-caches-{i:016x}.json"
        old.write_bytes(b"x")
        os.utime(old, (1_000_000 + i, 1_000_000 + i))
    cachestore.prune(tmp_path)
    left = sorted(p.name for p in tmp_path.glob("build-caches-*.json"))
    assert len(left) == cachestore.KEEP
    assert left[0] == f"build-caches-{3:016x}.json"


def _verdicts(root: Path) -> list[tuple[str, str, str, str]]:
    """Collect every finding a survey of the root reports.

    Args:
        root: The fleet root.

    Returns:
        (repo, severity, symbol, message) rows, sorted.

    """
    return sorted(
        (repo, sev, sym, msg)
        for repo, _, found in survey(root)
        for sev, sym, msg in found
    )


def test_an_edit_between_two_runs_shows_in_the_second(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A queue edit never returns last run's verdict (github-8f's check).

    After nemik's queue is replaced between two runs, the warm second run reports exactly what a
    cold full run of an identical copy of the edited tree reports, and differs from the first run.

    nemik:W3286: only the fleet root is warned of a pace that cannot be judged, and the copy is no
    fleet root. So the pace file is the test's, with no row, and not luthen's live one.
    """
    fleet = tmp_path / "fleet"
    shutil.copytree(FLEET, fleet)
    pace = '{"as_of": "2026-10-24T19:00:00Z", "window": "10", "rows": [\n]}\n'
    (tmp_path / "ratchet-pace.json").write_text(pace, encoding="utf-8")
    for reader in ("check", "pacecli"):
        monkeypatch.setattr(f"nemik.{reader}.EXPORT_TREE", tmp_path)
    monkeypatch.setenv("NEMIK_ROOT", str(fleet))
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    cachestore.RESTORED[0] = False
    first = _verdicts(fleet)
    residue: list[str] = []
    card: dict[str, object] = {
        "symbol": "W1",
        "title": "t",
        "status": "ready",
        "next_bounded_step": "x",
    }
    state: dict[str, object] = {
        "version": 1,
        "project_root": "/nemik",
        "counter": 1,
        "residue": residue,
        "waypoints": [card],
    }
    (fleet / "nemik" / "paths-forward.json").write_text(
        json.dumps(state), encoding="utf-8"
    )
    second = _verdicts(fleet)
    twin = tmp_path / "twin"
    shutil.copytree(fleet, twin)
    assert second == _verdicts(twin)
    assert second != first


def test_a_survey_of_another_root_leaves_the_directory_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A temporary root is not the fleet: it must not grow the user's cache."""
    monkeypatch.setenv("NEMIK_ROOT", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    assert sum(1 for _ in survey(FLEET)) > 0
    assert not (tmp_path / "cache").exists()
