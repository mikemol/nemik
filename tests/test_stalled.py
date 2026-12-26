# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W616, W617, W682: a stale working card is stalled, or its progress is invisible.

What stale means is learned from how often the repo lands (nemik.landpace), tested first.
"""

import json
import statistics
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest
from mikemol.procrun.proc import capture

from nemik import landpace, metrics, stalled
from nemik.adapter import queue_graph
from nemik.check import mark_gating
from nemik.landpace import Cited, land_pace
from nemik.stalled import FACTOR, OLDEST_SHOWN, ROWS_AT_MOST, findings, verdict

if TYPE_CHECKING:
    from pathlib import Path

    from rdflib import Graph

HOUR = 3600
INTERVAL = HOUR
NOW = 1_000_000_000
MIDNIGHT = "2026-10-17T00:00:00Z"
TEN = int(datetime(2026, 10, 17, 10, tzinfo=UTC).timestamp())  # ten hours later


def test_commits_that_land_together_are_one_landing() -> None:
    """nemik:W3037: three stacks of four commits, two hours apart, land every two hours.

    MUTANT: by the gap between commits the interval is 1 s, and every working card is stale.
    """
    times = [stack * 2 * HOUR + at for stack in range(3) for at in range(4)]
    assert landpace.landings_of(times) == [0, 2 * HOUR, 4 * HOUR]
    near, far = landpace.TOGETHER - 1, 2 * landpace.TOGETHER - 1
    assert landpace.landings_of([0, near, far]) == [0, far]
    pace = land_pace(Cited({"W1": times[::-1]}))
    assert isinstance(pace, landpace.LandPace)
    assert pace.interval == 2 * HOUR


def test_a_commit_that_names_two_cards_is_one_commit() -> None:
    """MUTANT: counted once a card, it would be a second landing no time after the first."""
    both = [2 * HOUR, HOUR, 0]
    pace = land_pace(Cited({"W1": both, "W2": both}))
    assert isinstance(pace, landpace.LandPace)
    assert pace.interval == HOUR


def test_too_few_landings_teach_no_interval() -> None:
    """Two landings hold eight commits, which are not eight landings."""
    pace = land_pace(Cited({"W1": [HOUR + 3, HOUR + 2, HOUR + 1, HOUR, 3, 2, 1, 0]}))
    assert isinstance(pace, landpace.NoPace)
    assert pace.landings == landpace.MIN_LANDINGS - 1


@pytest.mark.parametrize(
    "values", [[5], [9, 1], [1, 2], [3, 1, 2], [7, 1, 5, 2], [0, 0, 7, 9, 9, 100]]
)
def test_the_median_is_the_standard_librarys_rounded_down(values: list[int]) -> None:
    """It replaces int(statistics.median()), and Codon has its own, so it is held to CPython's."""
    assert landpace.middle(values) == int(statistics.median(values))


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


def _hourly(repo: Path) -> Cited:
    """Answer a log of a repo that lands every hour and cites none of the cards under test.

    Args:
        repo: The repo's directory, unused.

    Returns:
        Three landings, all of W99.

    """
    del repo
    return Cited({"W99": [2 * HOUR, HOUR, 0]})


def _two_landings(repo: Path) -> Cited:
    """Answer a log with eight commits in two landings.

    Args:
        repo: The repo's directory, unused.

    Returns:
        The commits.

    """
    del repo
    return Cited({"W1": [HOUR + 3, HOUR + 2, HOUR + 1, HOUR, 3, 2, 1, 0]})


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
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    rows = findings(tmp_path, _queue(tmp_path, MIDNIGHT), TEN)
    assert [sym for sym, _ in rows["a"]] == ["W1"]
    assert "looks stalled" in rows["a"][0][1]


def test_one_stale_card_more_than_the_most_makes_one_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W3037: one repo had 172 stale cards, whose rows would fill a session's first prompt.

    The one row says how many there are, names a few, and gives the command that lists them all.
    """
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    most = _queue(tmp_path, MIDNIGHT, count=ROWS_AT_MOST)
    apart = [symbol for symbol, _ in findings(tmp_path, most, TEN)["a"]]
    assert "--" not in apart
    assert len(apart) == ROWS_AT_MOST
    more = _queue(tmp_path, MIDNIGHT, count=ROWS_AT_MOST + 1)
    [(symbol, said)] = findings(tmp_path, more, TEN)["a"]
    assert symbol == "--"
    assert said.startswith(f"{ROWS_AT_MOST + 1} working cards look stalled")
    assert said.count("(10 h)") == OLDEST_SHOWN
    assert "--working-stale 0.167" in said


def test_the_one_row_names_the_longest_quiet_cards() -> None:
    """MUTANT: the first five in the queue's order would leave out W7, which is the oldest."""
    stale = [stalled.Stale(f"W{at}", at * HOUR, "stalled") for at in range(1, 8)]
    said = stalled.many(stalled.Judged(HOUR, stale))
    assert "W7 (7 h), W6 (6 h), W5 (5 h), W4 (4 h), W3 (3 h)." in said
    assert "atomize" not in said


def test_the_one_row_counts_the_cards_that_commits_still_cite() -> None:
    """Their remedy is another one, so the row says how many they are."""
    stale = [stalled.Stale("W1", HOUR, "invisible"), stalled.Stale("W2", 0, "stalled")]
    said = stalled.many(stalled.Judged(HOUR, stale))
    assert "2 working cards look stalled (1 still cited by commits: atomize" in said


def test_a_repo_with_no_pace_says_that_it_was_not_judged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MUTANT: skipped, it would read as a repo with no stalled card."""
    monkeypatch.setattr(stalled, "cited_epochs", _two_landings)
    [(symbol, said)] = findings(tmp_path, _queue(tmp_path, MIDNIGHT), TEN)["a"]
    assert symbol == "--"
    assert "no working card here is judged" in said
    assert "2 landing(s)" in said


def test_a_repo_with_no_history_says_that_it_was_not_judged(tmp_path: Path) -> None:
    """The real git log fails, there being no repo; the card is stale, and is not called so."""
    [(symbol, said)] = findings(tmp_path, _queue(tmp_path, MIDNIGHT), TEN)["a"]
    assert symbol == "--"
    assert "git gives no history" in said


def test_a_card_in_the_commit_gate_is_never_called_stalled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Of two stale cards, the one a gating stack names, as the survey marks it, draws nothing."""
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    monkeypatch.setattr("nemik.check.in_gate", _gating_w1)
    merged = _queue(tmp_path, MIDNIGHT, count=2)
    mark_gating(merged, "a", tmp_path / "a")
    rows = findings(tmp_path, merged, TEN)
    assert [symbol for symbol, _ in rows["a"]] == ["W2"]


def test_the_gauge_counts_the_stale_cards_that_are_not_in_the_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Of three stale cards a gating stack names one, though nobody marked the graph."""
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    unmarked = _queue(tmp_path, MIDNIGHT, count=3)
    assert stalled.lines(tmp_path, unmarked, TEN, _gating_w1) == [
        "# TYPE nemik_working_stale gauge",
        'nemik_working_stale{repo="a"} 2',
        "# TYPE nemik_working_unjudged gauge",
        'nemik_working_unjudged{repo="a"} 0',
    ]


def test_the_gauge_of_a_repo_that_was_not_judged_is_never_a_zero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """It has no count at all, and a flag that says there is none."""
    monkeypatch.setattr(stalled, "cited_epochs", _two_landings)
    unmarked = _queue(tmp_path, MIDNIGHT)
    assert stalled.lines(tmp_path, unmarked, TEN, _gating_w1) == [
        "# TYPE nemik_working_stale gauge",
        "# TYPE nemik_working_unjudged gauge",
        'nemik_working_unjudged{repo="a"} 1',
    ]


def test_the_metrics_command_prints_the_gauge_when_it_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """MUTANT: a family that history_lines does not know prints nothing, as a fleet of no repos."""
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    claude = tmp_path / "a" / ".claude"
    claude.mkdir(parents=True)
    _queue(claude, MIDNIGHT)
    (claude / "a.json").rename(claude / "paths-forward.json")
    metrics.main(["--root", str(tmp_path), "--family", "nemik_working_stale"])
    assert 'nemik_working_stale{repo="a"} 1' in capsys.readouterr().out


def test_a_repos_log_is_read_once_however_many_cards_are_working(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W2949: a read a card was 321 processes a check, and 19 s of waiting."""
    reads: list[Path] = []

    def counted(repo: Path) -> Cited:
        reads.append(repo)
        return _hourly(repo)

    monkeypatch.setattr(stalled, "cited_epochs", counted)
    rows = findings(tmp_path, _queue(tmp_path, MIDNIGHT, count=3), TEN)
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
    """The log is git's own: a commit counts once for each card it names, a mention for none."""
    assert capture(["git", "init", "-q", str(tmp_path)]).returncode == 0
    _commit(tmp_path, NOW, "one\n\nWaypoint: W1")
    _commit(tmp_path, NOW + 1, "both\n\nWaypoint: W1\nWaypoint: W2\nWaypoint: W1")
    _commit(tmp_path, NOW + 2, "a longer symbol\n\nWaypoint: W11\n\nand more text")
    _commit(tmp_path, NOW + 3, "a mention\n\nsee Waypoint: W1 above")
    log = stalled.cited_epochs(tmp_path)
    assert isinstance(log, Cited)
    assert log.epochs == {"W1": [NOW + 1, NOW], "W2": [NOW + 1], "W11": [NOW + 2]}


def test_a_log_that_cites_no_card_was_still_read(tmp_path: Path) -> None:
    """MUTANT: read as unread, the repo would be told that git gives no history."""
    assert capture(["git", "init", "-q", str(tmp_path)]).returncode == 0
    _commit(tmp_path, NOW, "no card")
    log = stalled.cited_epochs(tmp_path)
    assert isinstance(log, Cited)
    assert log.epochs == {}


def test_a_directory_without_history_is_unread_and_says_so(tmp_path: Path) -> None:
    """No repository is no log: never an error, and never a log that cites no card."""
    log = stalled.cited_epochs(tmp_path / "absent")
    assert isinstance(log, stalled.HistoryUnread)
    assert str(tmp_path / "absent") in log.why


def test_a_host_without_git_is_unread_too(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W572: the pod's image has no git, and its build must go on."""
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    log = stalled.cited_epochs(tmp_path)
    assert isinstance(log, stalled.HistoryUnread)
    assert "git did not start" in log.why


def test_a_working_card_with_no_vector_is_named(tmp_path: Path) -> None:
    """nemik:W2211: it ranks unscored, so the round check will refuse the stack that works it."""
    rows = stalled.unvectored(_queue(tmp_path, MIDNIGHT, vector=""))
    assert [sym for sym, _ in rows["a"]] == ["--"]
    assert "no vector: W1." in rows["a"][0][1]


def test_a_working_card_with_a_vector_is_not_named(tmp_path: Path) -> None:
    """MUTANT: a check that named every working card would name this one too."""
    assert stalled.unvectored(_queue(tmp_path, MIDNIGHT)) == {}


def test_the_stalled_rule_does_not_speak_for_the_vector_rule(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The survey runs the two apart (tests/test_survey_unchecked.py), so neither says both."""
    monkeypatch.setattr(stalled, "cited_epochs", _hourly)
    merged = _queue(tmp_path, "2026-10-17T09:59:00Z", vector="")
    assert findings(tmp_path, merged, TEN) == {}
