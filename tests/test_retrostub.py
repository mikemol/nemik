# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W984: each episode of an alert that cleared gets a retro stub."""

import json

from nemik.clock import epoch_seconds
from nemik.retrostub import (
    NO_EXPECTATION,
    QUIET_S,
    alert_stub,
    clearings,
    firing_times,
)

START = epoch_seconds("2026-11-20T10:00:00Z")
ROUND = 60
NOW = START + 10 * QUIET_S


def _series(name: str, times: list[int], kind: str = "") -> str:
    row: dict[str, object] = {
        "metric": {"__name__": "ALERTS", "alertname": name, "stats_result": kind},
        "values": [1 for _ in times],
        "timestamps": [at * 1000 for at in times],
    }
    return json.dumps(row)


def test_an_alert_that_fired_and_stopped_is_one_episode() -> None:
    """From its first sample to its last, a missed round between them included."""
    end = START + 3 * ROUND
    export = _series("DiskFull", [START, START + ROUND, end])
    assert clearings(export, NOW) == [("DiskFull", START, end)]


def test_an_alert_that_still_fires_has_not_cleared() -> None:
    """Seen QUIET_S ago it still fires; one second more and it has cleared."""
    export = _series("DiskFull", [START])
    assert clearings(export, START + QUIET_S) == []
    assert clearings(export, START + QUIET_S + 1) == [("DiskFull", START, START)]


def test_each_episode_is_its_own_and_the_oldest_end_is_first() -> None:
    """An alert that cleared twice is two, and another alert's stands between them by its end."""
    again = START + 4 * QUIET_S
    between = START + 2 * QUIET_S
    twice = _series("DiskFull", [START, again, again + ROUND])
    export = "\n".join([twice, _series("CpuHot", [between])])
    assert clearings(export, NOW) == [
        ("DiskFull", START, START),
        ("CpuHot", between, between),
        ("DiskFull", again, again + ROUND),
    ]


def test_an_episode_that_goes_on_after_a_cleared_one_is_left_out() -> None:
    """The first has cleared, the second has not."""
    export = _series("DiskFull", [START, NOW - ROUND])
    assert clearings(export, NOW) == [("DiskFull", START, START)]


def test_the_series_of_one_alert_are_one_alert() -> None:
    """nemik_build_no_image has two series that differ in a label and fire together."""
    one = _series("NoImage", [START, START + ROUND], "pushes")
    two = _series("NoImage", [START, START + 2 * ROUND], "tasks")
    expected = [("NoImage", START, START + 2 * ROUND)]
    assert clearings(f"{one}\n{two}", NOW) == expected


def test_a_line_that_is_no_series_of_an_alert_is_skipped() -> None:
    """Torn text, another value, no name, and times that are no list."""
    lines = [
        "{",
        "[]",
        '{"metric": {}, "timestamps": [1000]}',
        '{"metric": {"alertname": "A"}, "timestamps": 1000}',
        _series("DiskFull", [START]),
    ]
    assert firing_times("\n".join(lines)) == {"DiskFull": [START]}


def test_the_alert_stub_names_the_episode_and_the_expectation() -> None:
    """The trigger says from when to when it fired; the precommit holds what was expected."""
    made = alert_stub(("DiskFull", START, START + ROUND), "the cleanup drops it")
    assert made.subject == "DiskFull"
    assert made.trigger == (
        "alert DiskFull cleared: "
        "it fired from 2026-11-20T10:00:00Z to 2026-11-20T10:01:00Z"
    )
    assert "the cleanup drops it" in made.precommit
    assert made.at == "2026-11-20T10:01:00Z"


def test_an_alert_with_no_recorded_expectation_says_so() -> None:
    """The precommit never claims an expectation that was not recorded."""
    made = alert_stub(("DiskFull", START, START), "")
    assert NO_EXPECTATION in made.precommit
