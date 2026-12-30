# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Tests for pendingdeliver: letters for cards the writer closed (nemik:W889)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nemik.pendingdeliver import BAD_USAGE, announce, read_options, since_day, sweep
from nemik.witnesses import RECORD

TODAY = int(datetime(2026, 10, 23, tzinfo=UTC).timestamp())
LAST_SECOND = 86399  # of a day, from its midnight


def test_the_timer_names_no_option_and_gets_the_fleet_and_three_days() -> None:
    """The unit of luthen runs it bare. The last of a repeated flag counts, as in argparse."""
    bare = read_options([])
    assert (bare.root, bare.days) == (Path.home() / "github", 3)
    given = read_options(["--root", "/a", "--days", "7", "--root=/b", "--days=0"])
    assert (given.root, given.days) == (Path("/b"), 0)


@pytest.mark.parametrize(
    ("words", "named"),
    [
        (["--days", "three"], "three"),
        (["--days", "-1"], "-1"),
        (["--days", "\u00b3"], "\u00b3"),
        (["--days"], "--days: expected one argument"),
        (["--dyas", "3"], "--dyas"),
        (["stray"], "stray"),
    ],
)
def test_a_bad_command_line_is_refused_and_writes_no_letter(
    words: list[str],
    named: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A letter cannot be called back, so the whole line is read before the first is written."""
    _fleet(tmp_path, "20991231T010101Z")
    with pytest.raises(SystemExit) as left:
        announce(["--root", str(tmp_path), *words])
    assert left.value.code == BAD_USAGE
    assert named in capsys.readouterr().err
    assert not (tmp_path / RECORD).exists()
    assert list((tmp_path / "b/inbox").iterdir()) == []


def test_each_letter_is_printed_and_help_writes_none(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The unit's journal is where a letter that went out is seen."""
    _fleet(tmp_path, "20991231T010101Z")
    with pytest.raises(SystemExit) as left:
        announce(["--root", str(tmp_path), "--help"])
    assert not left.value.code
    assert "--days DAYS" in capsys.readouterr().out
    assert announce(["--root", str(tmp_path)]) == 0
    [letter] = list((tmp_path / "b/inbox").iterdir())
    assert capsys.readouterr().out == f"LETTER {letter}\n"


def _queue(root: Path, repo: str, waypoints: list[dict[str, object]]) -> None:
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    (root / repo / "inbox").mkdir()
    body: dict[str, object] = {
        "version": 1,
        "counter": 20,
        "project_root": f"/fixture/{repo}",
        "residue": [],
        "waypoints": waypoints,
    }
    path.write_text(json.dumps(body), encoding="utf-8")


def _fleet(root: Path, completed: str) -> None:
    _queue(
        root,
        "a",
        [{"symbol": "W1", "title": "t", "status": "done", "completed": completed}],
    )
    _queue(
        root,
        "b",
        [
            {
                "symbol": "W2",
                "title": "waits",
                "status": "blocked",
                "blocked_on": ["a:W1"],
                "blocked_kind": "agent",
            }
        ],
    )


def test_since_day_counts_back_from_today() -> None:
    """Three days before the 23rd is the 20th, from its first second to its last."""
    assert since_day(TODAY, 3) == "20261020"
    assert since_day(TODAY + LAST_SECOND, 3) == "20261020"
    assert since_day(TODAY, 23) == "20260930"


def test_a_recently_closed_card_writes_one_letter_once(tmp_path: Path) -> None:
    """The waiter's inbox gets a letter, the record names the edge, a rerun writes nothing."""
    _fleet(tmp_path, "20261022T010101Z")
    first = sweep(tmp_path, TODAY)
    assert len(first) == 1
    assert first[0].parent == tmp_path / "b" / "inbox"
    assert first[0].name.startswith("2026-10-23-")
    assert "a:W1" in (tmp_path / RECORD).read_text(encoding="utf-8")
    assert sweep(tmp_path, TODAY) == []


def test_an_old_closed_card_writes_nothing(tmp_path: Path) -> None:
    """A card closed before the cutoff is not announced."""
    _fleet(tmp_path, "20261001T010101Z")
    assert sweep(tmp_path, TODAY) == []
