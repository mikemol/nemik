# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W616, W617, W682: a stale working card is stalled, or its progress is invisible."""

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from mikemol.procrun.proc import capture

from nemik import history, stalled
from nemik.adapter import queue_graph
from nemik.stalled import FACTOR, findings, verdict

if TYPE_CHECKING:
    from pathlib import Path
    from types import ModuleType

    from rdflib import Graph


def _held(module: ModuleType, name: str) -> object:
    """Read what a module holds under a name.

    Returns:
        The object.

    """
    found: object = getattr(module, name)
    return found


def test_the_two_names_the_tests_replace_are_historys_own() -> None:
    """The tests below replace them on nemik.stalled, so this ties that name to the real reader."""
    assert _held(stalled, "land_interval") is history.land_interval
    assert _held(stalled, "cited_epochs") is history.cited_epochs


HOUR = 3600
INTERVAL = HOUR
NOW = 1_000_000_000


def test_a_fresh_card_is_ok() -> None:
    """Worked within FACTOR land intervals: nothing to say."""
    assert verdict(NOW, NOW - FACTOR * INTERVAL, [], INTERVAL) == "ok"


def test_stale_and_uncited_is_stalled() -> None:
    """Past the bound with no commit citing it since: it looks stalled."""
    worked = NOW - (FACTOR + 1) * INTERVAL
    assert verdict(NOW, worked, [worked - 5], INTERVAL) == "stalled"


def test_stale_with_commits_landing_is_invisible() -> None:
    """Past the bound, yet a commit citing it landed after its last activity."""
    worked = NOW - (FACTOR + 1) * INTERVAL
    assert verdict(NOW, worked, [worked + 60], INTERVAL) == "invisible"


def _queue(
    tmp_path: Path, stamp: str, vector: str = "WV:1/R:H", count: int = 1
) -> Graph:
    """Read a queue whose W1, and as many more as asked, are working since a stamp.

    Args:
        tmp_path: A scratch directory.
        stamp: Each card's last_worked time.
        vector: Each card's vector; empty for cards that carry none.
        count: How many cards there are, W1 first.

    Returns:
        The queue's graph.

    """
    residue: list[str] = []
    cards: list[dict[str, object]] = [
        {
            "symbol": f"W{at + 1}",
            "title": "t",
            "status": "working",
            "last_worked": stamp,
        }
        for at in range(count)
    ]
    if vector:
        for card in cards:
            card["vector"] = vector
    state: dict[str, object] = {
        "version": 1,
        "project_root": "/a",
        "counter": count,
        "residue": residue,
        "waypoints": cards,
    }
    path = tmp_path / "a.json"
    path.write_text(json.dumps(state), encoding="utf-8")
    return queue_graph("a", path)


def _interval(repo: Path) -> int | None:
    """Answer a land interval of one hour.

    Args:
        repo: The repo's directory, unused.

    Returns:
        One hour in seconds.

    """
    del repo
    return INTERVAL


def _uncited(repo: Path) -> history.Cited:
    """Answer a log that was read and cites no card.

    Args:
        repo: The repo's directory, unused.

    Returns:
        No commit of any card.

    """
    del repo
    return history.Cited({})


def _no_gate(repo: Path) -> set[str]:
    """Answer that no commit stack of the repo is queued or gating.

    Args:
        repo: The repo's directory, unused.

    Returns:
        An empty set.

    """
    del repo
    return set()


def _gating_w1(repo: Path) -> set[str]:
    """Answer that a commit stack carrying W1 is gating.

    Args:
        repo: The repo's directory, unused.

    Returns:
        {"W1"}.

    """
    del repo
    return {"W1"}


def test_the_finding_names_the_card_and_its_remedy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A card last worked ten hours before now, uncited, draws the stalled warning for repo a."""
    monkeypatch.setattr(stalled, "land_interval", _interval)
    monkeypatch.setattr(stalled, "cited_epochs", _uncited)
    monkeypatch.setattr(stalled, "in_gate", _no_gate)
    merged = _queue(tmp_path, "2026-10-17T00:00:00Z")
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    rows = findings(tmp_path, merged, now)
    assert [sym for sym, _ in rows["a"]] == ["W1"]
    assert "looks stalled" in rows["a"][0][1]


def _zero_interval(repo: Path) -> int:
    """Answer a learned land interval of zero: stacked commits that landed in one instant.

    Args:
        repo: The repo's directory, unused.

    Returns:
        0.

    """
    del repo
    return 0


def test_a_land_interval_under_the_floor_judges_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A zero interval would make every working card stale, so the shape skips the repo."""
    monkeypatch.setattr(stalled, "land_interval", _zero_interval)
    monkeypatch.setattr(stalled, "cited_epochs", _uncited)
    monkeypatch.setattr(stalled, "in_gate", _no_gate)
    merged = _queue(tmp_path, "2026-10-17T09:59:00Z")
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    assert findings(tmp_path, merged, now) == {}


def test_a_card_in_the_commit_gate_is_never_called_stalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The same stale card, with a gating stack that names it, draws nothing."""
    monkeypatch.setattr(stalled, "land_interval", _interval)
    monkeypatch.setattr(stalled, "cited_epochs", _uncited)
    monkeypatch.setattr(stalled, "in_gate", _gating_w1)
    merged = _queue(tmp_path, "2026-10-17T00:00:00Z")
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    assert findings(tmp_path, merged, now) == {}


def test_a_log_that_could_not_be_read_calls_no_card_stalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The interval is known and the real git log fails, there being no repo; the card is stale."""
    monkeypatch.setattr(stalled, "land_interval", _interval)
    monkeypatch.setattr(stalled, "in_gate", _no_gate)
    merged = _queue(tmp_path, "2026-10-17T00:00:00Z")
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    assert findings(tmp_path, merged, now) == {}


def test_a_repos_log_is_read_once_however_many_cards_are_working(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W2949: a read a card was 321 processes a check, and 19 s of waiting."""
    reads: list[Path] = []

    def counted(repo: Path) -> history.Cited:
        reads.append(repo)
        return history.Cited({})

    monkeypatch.setattr(stalled, "land_interval", _interval)
    monkeypatch.setattr(stalled, "cited_epochs", counted)
    monkeypatch.setattr(stalled, "in_gate", _no_gate)
    merged = _queue(tmp_path, "2026-10-17T00:00:00Z", count=3)
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    rows = findings(tmp_path, merged, now)
    assert sorted(symbol for symbol, _ in rows["a"]) == ["W1", "W2", "W3"]
    assert reads == [tmp_path / "a"]


def _commit(repo: Path, epoch: int, message: str) -> None:
    """Commit an empty change at a given time.

    Args:
        repo: The repository.
        epoch: The commit's time, in epoch seconds.
        message: The commit's message.

    """
    env = {
        "PATH": "/usr/bin:/bin",
        "GIT_COMMITTER_DATE": f"{epoch} +0000",
        "GIT_AUTHOR_DATE": f"{epoch} +0000",
    }
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    what = ["commit", "-q", "--allow-empty", "-m", message]
    assert capture(["git", "-C", str(repo), *who, *what], env=env).returncode == 0


def test_a_log_is_indexed_by_the_whole_lines_that_name_a_card(tmp_path: Path) -> None:
    """A commit counts once for each card it names; a mention inside a line names none."""
    assert capture(["git", "init", "-q", str(tmp_path)]).returncode == 0
    _commit(tmp_path, NOW, "one\n\nWaypoint: W1")
    _commit(tmp_path, NOW + 1, "both\n\nWaypoint: W1\nWaypoint: W2\nWaypoint: W1")
    _commit(tmp_path, NOW + 2, "a longer symbol\n\nWaypoint: W11\n\nand more text")
    _commit(tmp_path, NOW + 3, "a mention\n\nsee Waypoint: W1 above")
    log = history.cited_epochs(tmp_path)
    assert isinstance(log, history.Cited)
    assert log.epochs == {"W1": [NOW + 1, NOW], "W2": [NOW + 1], "W11": [NOW + 2]}


def test_a_log_that_cites_no_card_was_still_read(tmp_path: Path) -> None:
    """MUTANT: read as unread, a repo whose cards nobody cites would never be warned."""
    assert capture(["git", "init", "-q", str(tmp_path)]).returncode == 0
    _commit(tmp_path, NOW, "no card")
    log = history.cited_epochs(tmp_path)
    assert isinstance(log, history.Cited)
    assert log.epochs == {}


def test_a_directory_without_history_is_unread_and_says_so(tmp_path: Path) -> None:
    """No repository is no log: never an error, and never a log that cites no card."""
    log = history.cited_epochs(tmp_path / "absent")
    assert isinstance(log, history.HistoryUnread)
    assert str(tmp_path / "absent") in log.why


def test_a_working_card_with_no_vector_is_named(tmp_path: Path) -> None:
    """nemik:W2211: it ranks unscored, so the round check will refuse the stack that works it."""
    rows = stalled.unvectored(_queue(tmp_path, "2026-10-17T00:00:00Z", vector=""))
    assert [sym for sym, _ in rows["a"]] == ["--"]
    assert "no vector: W1." in rows["a"][0][1]


def test_a_working_card_with_a_vector_is_not_named(tmp_path: Path) -> None:
    """MUTANT: a check that named every working card would name this one too."""
    assert stalled.unvectored(_queue(tmp_path, "2026-10-17T00:00:00Z")) == {}


def test_the_survey_findings_carry_the_unvectored_card(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """findings() is what nemik-check files, so the unvectored card must be in it, once."""
    monkeypatch.setattr(stalled, "land_interval", _interval)
    monkeypatch.setattr(stalled, "cited_epochs", _uncited)
    monkeypatch.setattr(stalled, "in_gate", _no_gate)
    merged = _queue(tmp_path, "2026-10-17T09:59:00Z", vector="")
    now = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())
    rows = findings(tmp_path, merged, now)
    assert [sym for sym, _ in rows["a"]] == ["--"]
    assert "no vector: W1." in rows["a"][0][1]
