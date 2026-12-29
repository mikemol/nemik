# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2239: nemik-history --forecast and --score take --where over the events they read.

--events already narrowed its rows with a filter over the event fields (nemik:W1128); the two modes
that read the same events through backfill now read them through the same filter, so a forecast or a
score can be run over one repo, one kind of change or a window of age. The filter is the input of
the mode, not a filter of its output: the modes judge what is left. Driven through main over a fake
fleet with a faked backfill, as test_history_events_publish does (the walk over git history is
tested where it lives).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nemik.history import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from nemik.cardevents import Event

SHA = "abc123"
USAGE = 2
DAY = "2026-10-%02dT00:00:00+00:00"
EVENTS: list[Event] = [
    ("alpha:W1", DAY % 1, "card", "", "minted", SHA),
    ("alpha:W1", DAY % 3, "status", "ready", "done", SHA),
    ("alpha:W2", DAY % 3, "card", "", "minted", SHA),
    ("alpha:W2", DAY % 3, "status", "", "ready", SHA),
]


def _fake_backfill(
    _repo: str, _repo_dir: Path, _since: str | None = None
) -> list[Event]:
    """Stand for the walk over a repo's committed queue.

    Returns:
        The fixed events.

    """
    return list(EVENTS)


def _fleet(root: Path) -> None:
    """Make one workstream, `alpha`, with a queue file."""
    state = root / "alpha" / ".claude" / "paths-forward.json"
    state.parent.mkdir(parents=True)
    state.write_text("{}", encoding="utf-8")


def _argv(root: Path, *more: str) -> list[str]:
    """Build the command line over the fake fleet.

    Returns:
        The arguments for main.

    """
    return ["alpha", "--root", str(root), "--from", "2026-10-01", *more]


def _cards(output: str) -> set[str]:
    """Name the cards a forecast printed rows for.

    Returns:
        The second column of each tab-separated row.

    """
    return {line.split("\t")[1] for line in output.splitlines()}


def test_where_narrows_the_events_the_forecast_reads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The forecast is made over the events the filter keeps, so it names different cards.

    Unfiltered, alpha:W1 is done and only alpha:W2 is open. Keeping only the card events drops W1's
    done event, so W1 reads as open and gains rows: the filter acts on the input.
    """
    monkeypatch.setattr("nemik.history.backfill", _fake_backfill)
    _fleet(tmp_path)
    assert main(_argv(tmp_path, "--forecast")) == 0
    assert _cards(capsys.readouterr().out) == {"alpha:W2"}
    assert main(_argv(tmp_path, "--forecast", "--where", "field=card")) == 0
    assert _cards(capsys.readouterr().out) == {"alpha:W1", "alpha:W2"}


def test_a_malformed_where_is_a_usage_error_for_the_forecast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An expression that is not well formed returns 2 and says so on stderr."""
    monkeypatch.setattr("nemik.history.backfill", _fake_backfill)
    _fleet(tmp_path)
    assert main(_argv(tmp_path, "--forecast", "--where", "field=")) == USAGE
    assert "--where" in capsys.readouterr().err


def test_a_malformed_where_is_a_usage_error_for_the_score(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The score mode answers the same way, over a stored shingle."""
    monkeypatch.setattr("nemik.history.backfill", _fake_backfill)
    _fleet(tmp_path)
    shingle = tmp_path / "shingle.tsv"
    shingle.write_text("", encoding="utf-8")
    argv = _argv(tmp_path, "--score", str(shingle), "--where", "field=")
    assert main(argv) == USAGE
    assert "--where" in capsys.readouterr().err
