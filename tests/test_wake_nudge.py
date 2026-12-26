# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W18 (luthen W117): age_seconds and due_nudges own the nudge decision.

They answer "is it time to nudge, and have I already nudged recently", so a caller does not
reinvent the backoff's bookkeeping; nemik.rewakeage holds the rule itself.
"""

from datetime import UTC, datetime, timedelta

import pytest

from nemik.wake import WakeRow, age_seconds, due_nudges

NOW = datetime(2026, 9, 26, 12, 0, 0, tzinfo=UTC)


def test_age_seconds_computes_from_iso_last_tick() -> None:
    """Age seconds computes from iso last tick."""
    then = (NOW - timedelta(hours=1)).isoformat()
    assert age_seconds(then, NOW) == pytest.approx(3600.0, rel=0, abs=0)


def test_age_seconds_none_for_empty_or_unparsable() -> None:
    """Age seconds none for empty or unparsable."""
    assert age_seconds("", NOW) is None
    assert age_seconds("not-a-date", NOW) is None


def test_due_nudges_backs_off_for_thirty_minutes() -> None:
    """Ten minutes after a nudge a repo is not due; 31 minutes after, it is."""
    rows: list[WakeRow] = [
        {"repo": "alpha", "state": "asleep", "waiting": [{"blocked": "x"}]}
    ]
    assert due_nudges(rows, {"alpha": NOW.timestamp() - 10 * 60}, NOW) == []
    assert due_nudges(rows, {"alpha": NOW.timestamp() - 31 * 60}, NOW) == rows


def test_due_nudges_filters_state_waiting_and_backoff_then_records_seen() -> None:
    """Due nudges filters state waiting and backoff then records seen."""
    rows: list[WakeRow] = [
        {"repo": "alpha", "state": "asleep", "waiting": [{"blocked": "x"}]},
        {
            "repo": "beta",
            "state": "awake",
            "waiting": [{"blocked": "y"}],
        },  # awake: excluded
        {"repo": "gamma", "state": "idle", "waiting": []},  # nothing waiting: excluded
        {
            "repo": "delta",
            "state": "idle",
            "waiting": [{"blocked": "z"}],
        },  # recently nudged
    ]
    seen = {"delta": NOW.timestamp() - 60}
    due = due_nudges(rows, seen, NOW)
    assert [r["repo"] for r in due] == ["alpha"]
    assert seen["alpha"] == NOW.timestamp()  # recorded for next call's backoff
    assert seen["delta"] == NOW.timestamp() - 60  # untouched: it wasn't due
