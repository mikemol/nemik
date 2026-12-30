# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1031: every nemik-check exit names its cause on a line a parser can read.

nemik:W3275: and on stderr too when nothing was judged, as mtools' refresh keeps only that.
"""

import json
import re
from typing import TYPE_CHECKING

import pytest

from nemik import check
from nemik.check import main, not_judged, raised_at, summary_line

if TYPE_CHECKING:
    from pathlib import Path

FAILED = 2
NOT_RUN = 3


def test_a_clean_survey_says_exit_zero_with_no_cause() -> None:
    """Nothing violates or is unreadable."""
    lines = ["OK        a", "OK        b"]
    assert summary_line(lines, 0) == "NEMIK-CHECK exit=0 violating=0 unreadable=0"


def test_an_unreadable_queue_is_named_not_left_to_a_missing_violates_line() -> None:
    """The case of 05:57Z-06:22Z: exit 1 with an UNREADABLE row and no VIOLATES row."""
    lines = ["OK        a", "UNREADABLE b: not json"]
    assert summary_line(lines, 1) == "NEMIK-CHECK exit=1 violating=0 unreadable=1"


def test_violations_and_unreadable_queues_are_counted_apart() -> None:
    """One of each gives exit 1 with both counts."""
    lines = ["VIOLATES  a", "  Violation W1 x", "UNREADABLE b: gone"]
    assert summary_line(lines, FAILED) == "NEMIK-CHECK exit=1 violating=1 unreadable=1"


def _queue(root: Path) -> None:
    """Write one repo's queue with one card."""
    path = root / "a" / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    card = {"symbol": "W1", "title": "t", "status": "ready"}
    doc: dict[str, object] = {
        "version": 1,
        "project_root": str(root / "a"),
        "counter": 1,
        "residue": [],
        "waypoints": [card],
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


def test_a_crash_names_its_cause_and_its_line_on_both_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The case of 2026-12-30: a refresh stored `exited 3` and no reason."""
    _queue(tmp_path)

    def broken(args: check.Options, round_text: str) -> int:
        """Fail as a survey does whose file went away.

        Raises:
            FileNotFoundError: always.

        """
        msg = f"{args.root} went\naway{round_text}"
        raise FileNotFoundError(msg)

    monkeypatch.setattr(check, "answer_survey", broken)
    with pytest.raises(SystemExit) as stopped:
        main(["--root", str(tmp_path)])
    assert stopped.value.code == NOT_RUN
    said = capsys.readouterr()
    cause = re.escape(f"FileNotFoundError: {tmp_path} went away")
    line = rf"NEMIK-CHECK error: {cause} \(at test_check_summary\.py:\d+\)\n"
    assert re.fullmatch(line, said.err)
    assert said.out == said.err


def test_a_root_with_no_queue_says_so_on_stderr_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The other way to judge nothing."""
    with pytest.raises(SystemExit) as stopped:
        main(["--root", str(tmp_path)])
    assert stopped.value.code == NOT_RUN
    said = capsys.readouterr()
    assert "holds no workstream's queue, so nothing is judged" in said.err
    assert said.out == said.err


def test_an_error_that_was_never_raised_has_no_line() -> None:
    """A reader is told that, and no line of another file."""
    assert raised_at(ValueError("x")) == "no line"


def test_the_code_of_a_run_that_judged_nothing_is_three() -> None:
    """What mtools' refresh stores as a failure, and never as findings."""
    assert not_judged("x") == NOT_RUN
