# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W149: nemik-wake --alarms lists alarms that fired in a window on open waypoints."""

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

import pytest
from rdflib import Graph, Literal

from nemik.adapter import NEMIK, queue_graph, waypoint_uri
from nemik.alarm import fired_alarms, main
from nemik.wake import Liveness, due_nudges, read_liveness, roster

if TYPE_CHECKING:
    from pathlib import Path


def _alarms(printed: str) -> list[str]:
    """Read the `alarms` of nemik-wake's printed JSON.

    Returns:
        Each alarm as text; empty when the document has none.

    """
    parsed: object = json.loads(printed)
    alarms = parsed.get("alarms") if isinstance(parsed, dict) else None
    return [str(a) for a in alarms] if isinstance(alarms, list) else []


def _graph(tmp_path: Path) -> Graph:
    q = tmp_path / "q.json"
    payload2: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 3,
        "residue": [],
        "waypoints": [
            {
                "symbol": "W9",
                "title": "cpr",
                "status": "ready",
                "due": "20261001T220000Z",
                "alarms": ["RELATED=END:-PT2H"],
            },
            {
                "symbol": "W30",
                "title": "drill",
                "status": "ready",
                "dtstart": "TZID=America/Detroit:20261005T180000",
                "rrule": "FREQ=WEEKLY;BYDAY=MO",
                "occurrences": {"TZID=America/Detroit:20261012T180000": "x"},
                "alarms": ["-PT15M"],
            },
            {
                "symbol": "W1",
                "title": "closed",
                "status": "done",
                "due": "20261001T220000Z",
                "alarms": ["RELATED=END:-PT2H"],
            },
        ],
    }
    q.write_text(json.dumps(payload2))
    return queue_graph("life", q)


def test_fired_alarms_in_a_window_with_owner_liveness(tmp_path: Path) -> None:
    """Fired alarms in a window with owner liveness."""
    g = _graph(tmp_path)
    live: Liveness = {"life": {"verdict": "ok"}}
    got = fired_alarms(
        g, datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 20, tzinfo=UTC), live
    )
    assert [(a["ref"], a["at"], a["recurrence_id"][-15:], a["state"]) for a in got] == [
        ("life:W9", "2026-10-01T20:00:00Z", "", "awake"),
        ("life:W30", "2026-10-05T21:45:00Z", "20261005T180000", "awake"),
        # 10-12 completed; 10-19 fires
        ("life:W30", "2026-10-19T21:45:00Z", "20261019T180000", "awake"),
    ]  # the done waypoint W1 never fires


def test_a_bad_alarm_is_reported_not_fatal(tmp_path: Path) -> None:
    """A bad alarm is reported not fatal."""
    g = _graph(tmp_path)

    g.add((waypoint_uri("life", "W9"), NEMIK.alarm, Literal("not-a-trigger")))
    got = fired_alarms(
        g, datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 2, tzinfo=UTC), {}
    )
    assert any(a.get("error") for a in got)
    assert any(a["at"] == "2026-10-01T20:00:00Z" for a in got)


def _recorded(state: Path) -> list[str]:
    """Read the names the nudges state file holds.

    Returns:
        The names, sorted.

    """
    held = cast("dict[str, float]", json.loads(state.read_text(encoding="utf-8")))
    return sorted(held)


def _life(root: Path) -> None:
    """Make a fleet of one repo, life, whose queue holds no card."""
    queue = root / "life" / ".claude" / "paths-forward.json"
    queue.parent.mkdir(parents=True)
    queue.write_text("{}", encoding="utf-8")


def test_a_firing_is_listed_until_it_is_recorded_as_sent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W167, W1226: a look changes nothing; --sent with the line's own key ends one firing."""
    _life(tmp_path)
    g, state = _graph(tmp_path), tmp_path / "nudges.json"
    kept = '{"life": 1.0}'  # a repo nudge already recorded there
    state.write_text(kept, encoding="utf-8")
    argv = [
        "--alarms",
        "--nudge",
        "--since",
        "2026-10-01T00:00:00+00:00",
        "--until",
        "2026-10-20T00:00:00+00:00",
        "--nudges-state",
        str(state),
        "--liveness",
        str(tmp_path / "none"),
    ]
    main([*argv, "--json"], g)
    first = _alarms(capsys.readouterr().out)
    main([*argv, "--json"], g)
    assert _alarms(capsys.readouterr().out) == first
    assert state.read_text(encoding="utf-8") == kept
    main(argv, g)
    asked = [ln for ln in capsys.readouterr().out.splitlines() if "once sent:" in ln]
    assert len(asked) == len(first)
    key = asked[0].split("'")[1]
    assert f"'key': '{key}'" in first[0]  # the JSON row carries it for a program
    main(["--sent", key, "--nudges-state", str(state), "--root", str(tmp_path)])
    capsys.readouterr()
    main([*argv, "--json"], g)
    assert _alarms(capsys.readouterr().out) == first[1:]
    assert _recorded(state) == sorted(["life", key])


def test_the_window_holds_its_first_second_and_not_its_last(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """life:W9 fires at 20:00:00Z, and a window given at another offset is the same instant."""
    g = _graph(tmp_path)
    words = ["--alarms", "--json", "--liveness", str(tmp_path / "none")]
    for since, until, count in (
        ("2026-10-01T20:00:00+00:00", "2026-10-01T20:00:01+00:00", 1),
        ("2026-10-01T19:59:00+00:00", "2026-10-01T20:00:00+00:00", 0),
        ("2026-10-01T16:00:00-04:00", "2026-10-01T16:00:01-04:00", 1),
    ):
        main([*words, "--since", since, "--until", until], g)
        printed = capsys.readouterr().out
        assert len(_alarms(printed)) == count
    assert '"since": "2026-10-01T20:00:00Z"' in printed
    assert '"until": "2026-10-01T20:00:01Z"' in printed


def test_without_since_the_window_is_the_fifteen_minutes_before_until(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The firing at 20:00:00Z is in the window that ends at 20:15, and not a second later."""
    g = _graph(tmp_path)
    words = ["--alarms", "--json", "--liveness", str(tmp_path / "none"), "--until"]
    for until, count in (("20:15:00", 1), ("20:15:01", 0)):
        main([*words, f"2026-10-01T{until}+00:00"], g)
        assert len(_alarms(capsys.readouterr().out)) == count


@pytest.mark.parametrize(
    "wrong",
    [
        "lief",
        "alarm|",
        "alarm|lief:W9||2026-10-01T20:00:00Z",
        "alarm|life:W9||soon",
        "alarm|life:W9|2026-10-01T20:00:00Z",
        "alarn|life:W9||2026-10-01T20:00:00Z",
    ],
)
def test_a_repo_is_recorded_as_sent_and_a_name_nobody_has_is_refused(
    wrong: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """With one unknown name nothing is recorded, so a typo cannot silence a row."""
    _life(tmp_path)
    state = tmp_path / "nudges.json"
    words = ["--root", str(tmp_path), "--nudges-state", str(state), "--sent", "life"]
    with pytest.raises(SystemExit):
        main([*words, "--sent", wrong])
    assert f"no such repo or alarm: {wrong}" in capsys.readouterr().err
    assert not state.exists()
    main(words)
    assert "recorded as sent: life" in capsys.readouterr().out
    assert _recorded(state) == ["life"]


def test_live_owner_gets_a_send_ready_line_and_a_sleeper_does_not(
    tmp_path: Path,
) -> None:
    """nemik:W168: the first line stands alone and cites the waypoint; asleep owners get none."""
    g = _graph(tmp_path)
    window = (datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 2, tzinfo=UTC))
    live = fired_alarms(g, *window, {"life": {"verdict": "ok"}})
    asleep = fired_alarms(g, *window, {"life": {"verdict": "dormant"}})
    first = live[0]["message"].splitlines()[0]
    assert first.startswith(
        "nemik → life: alarm on life:W9 fired at 2026-10-01T20:00:00Z"
    )
    assert all("message" not in a for a in asleep)


def test_a_sleeping_owner_of_a_fired_alarm_joins_the_wake_roster(
    tmp_path: Path,
) -> None:
    """nemik:W151: asleep owner -> roster row (then the usual nudge/wake); awake owner -> no row."""
    g = _graph(tmp_path)
    window = (datetime(2026, 10, 1, tzinfo=UTC), datetime(2026, 10, 2, tzinfo=UTC))
    asleep: Liveness = {"life": {"verdict": "dormant"}}
    rows = roster(g, asleep, alarms=fired_alarms(g, *window, asleep))
    (life,) = [r for r in rows if r["repo"] == "life"]
    assert life["state"] == "asleep"
    assert life["waiting"][0]["blocked"] == "life:W9"
    now = window[1].timestamp()
    assert due_nudges(rows, {}, now)
    assert due_nudges(rows, {"life": now}, now) == []  # backoff applies as for blockers
    awake: Liveness = {"life": {"verdict": "ok"}}
    assert not [
        r
        for r in roster(g, awake, alarms=fired_alarms(g, *window, awake))
        if r["repo"] == "life"
    ]


def test_a_liveness_checker_that_exits_nonzero_gives_no_liveness_and_says_unreadable(
    tmp_path: Path,
) -> None:
    """The checker run through luthen's venv; a nonzero exit is `{}` plus an unreadable source."""
    python = tmp_path / "luthen-observability" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/bin/sh\nexit 3\n", encoding="utf-8")
    python.chmod(0o755)
    live, source = read_liveness(tmp_path, None)
    assert live == {}
    assert source == "unreadable: checks.loop_liveness exited 3"
