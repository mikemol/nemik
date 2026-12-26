# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W256: a waypoint blocked on `host:<id>` is held against luthen's host-apply export."""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import installed
from mikemol.procrun.proc import capture

from nemik.check import survey, survey_inputs

if TYPE_CHECKING:
    from pathlib import Path

OLD = "2026-10-09T06:00:00Z"
FIVE_MINUTES_LATER = "2026-10-09T06:05:00Z"


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _publish(root: Path, as_of: str = OLD, row: str = "home-mount") -> None:
    """Write an export of an instant that holds one row, not applied."""
    (root / "host-apply.json").write_text(
        f'{{"version": 1, "as_of": "{as_of}",'
        ' "kinds": {"reload": {"effect": "reload", "restarts": []}},'
        f' "rows": [{{"id": "{row}", "activate": "reload", "after": [],'
        ' "applied": null}]}',
        encoding="utf-8",
    )


def _fleet(tmp_path: Path, cited: str) -> Path:
    (tmp_path / "a" / ".claude").mkdir(parents=True)
    state = tmp_path / "a" / ".claude" / "paths-forward.json"
    pf = [*installed.script("mikemol-paths-forward"), "--state", str(state)]
    steps = (
        ["--init"],
        ["--add", "wait for the mount", "--next", "do it"],
        [
            "--update",
            "W1",
            "--status",
            "blocked",
            "--blocked-kind",
            "agent",
            "--blocked-on",
            cited,
        ],
    )
    for args in steps:
        done = capture(pf + args)
        assert done.returncode == 0, done.stderr
    return tmp_path


def _messages(root: Path) -> list[str]:
    return [msg for _, _, findings in survey(root) for _, _, msg in findings]


def _unresolved(root: Path) -> list[str]:
    return [m for m in _messages(root) if "no resolvable party" in m]


def _unchecked(root: Path) -> list[str]:
    return [m for m in _messages(root) if "host:<row> citation(s)" in m]


def test_a_cited_row_the_export_holds_is_resolved(tmp_path: Path) -> None:
    """A cited row the export holds is resolved."""
    root = _fleet(tmp_path, "host:home-mount")
    _publish(root)
    assert _unresolved(root) == []


def test_a_cited_row_the_export_does_not_hold_is_unresolved(tmp_path: Path) -> None:
    """A cited row the export does not hold is unresolved."""
    root = _fleet(tmp_path, "host:home-mount-typo")
    _publish(root)
    assert len(_unresolved(root)) == 1


def test_without_an_export_the_citation_is_unknown_and_that_is_said(
    tmp_path: Path,
) -> None:
    """MUTANT: said nowhere, a row that does not exist reads as resolved (nemik:W3163)."""
    root = _fleet(tmp_path, "host:home-mount")
    assert _unresolved(root) == []
    [said] = _unchecked(root)
    assert said.startswith("1 host:<row> citation(s) here")
    assert "is missing" in said


def test_an_unreadable_export_is_said_and_does_not_break_the_survey(
    tmp_path: Path,
) -> None:
    """The text is not JSON: the row is neither resolved nor unresolved."""
    root = _fleet(tmp_path, "host:home-mount")
    (root / "host-apply.json").write_text("{not json", encoding="utf-8")
    assert _unresolved(root) == []
    [said] = _unchecked(root)
    assert "cannot be read (ValueError)" in said


def test_an_old_export_is_said_and_a_fresh_one_is_not(tmp_path: Path) -> None:
    """The export of 2026-10-09 is old whenever this runs; the control is stamped now."""
    root = _fleet(tmp_path, "host:home-mount")
    _publish(root)
    [said] = _unchecked(root)
    assert "over an hour old" in said
    _publish(root, _now())
    assert _unchecked(root) == []


def test_a_fleet_that_cites_no_row_is_not_told_of_the_export(tmp_path: Path) -> None:
    """The control: the card waits on something else, and there is no export at all."""
    assert _unchecked(_fleet(tmp_path, "nemik-witnesses")) == []


def test_the_cache_key_moves_with_the_rows_and_not_with_the_stamp(
    tmp_path: Path,
) -> None:
    """MUTANT: keyed by the file's bytes, no survey was kept longer than luthen's next export."""

    def key(as_of: str, row: str) -> list[bytes]:
        _publish(tmp_path, as_of, row)
        return survey_inputs(tmp_path, digest=True)[:3]

    first = key(OLD, "home-mount")
    assert key(FIVE_MINUTES_LATER, "home-mount") == first
    assert key(FIVE_MINUTES_LATER, "another") != first
    assert key(_now(), "home-mount") != first
