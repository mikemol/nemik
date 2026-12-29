# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W326: a ready card overtaken by newer ones past the declared age is starved."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from nemik.adapter import queue_graph
from nemik.starved import Starved, days_limit, starved

if TYPE_CHECKING:
    from pathlib import Path

    from rdflib import Graph

BORN = "2026-10-01T00:00:00Z"
DAY_15 = int(datetime(2026, 10, 16, tzinfo=UTC).timestamp())  # 15 whole days after BORN
DECLARED_DAYS = 3  # the days a test's [starvation] table declares
DEFAULT_DAYS = 14  # the days the age limit takes when none is declared


def _card(
    symbol: str, issued: str, enables: list[str], blocked_on: list[str]
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "title": symbol,
        "status": "blocked" if blocked_on else "ready",
        "enables": enables,
        "blocked_on": blocked_on,
        "blocked_kind": "agent" if blocked_on else None,
        "next_bounded_step": "x",
        "issued_at": issued,
    }


def _fleet(root: Path, old: str, new: str) -> Graph:
    # W1 is bare; W2 has work behind it, so W2 ranks above W1 whatever their ages
    path = root / "a.json"
    body: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 3,
        "residue": [],
        "waypoints": [
            _card("W1", old, [], []),
            _card("W2", new, ["W3"], []),
            _card("W3", new, [], ["W2"]),
        ],
    }
    path.write_text(json.dumps(body), encoding="utf-8")
    return queue_graph("a", path, frozenset({"a"}))


def test_declared_age_is_read() -> None:
    """Declared age is read."""
    assert days_limit("[starvation]\ndays = 3\n") == DECLARED_DAYS
    assert days_limit("") == DEFAULT_DAYS


def test_an_old_card_under_a_newer_one_is_starved(tmp_path: Path) -> None:
    """MUTANT: a reader that finds no card at all passed the test that stood here before."""
    g = _fleet(tmp_path, BORN, "2026-10-10T00:00:00Z")
    assert starved(g, "a", DAY_15, DEFAULT_DAYS) == [Starved("a:W1", 15.0, 1)]


def test_the_limit_is_of_whole_days(tmp_path: Path) -> None:
    """A second short of 15 days shows as 15.0, and is still not over 14."""
    g = _fleet(tmp_path, BORN, "2026-10-10T00:00:00Z")
    assert starved(g, "a", DAY_15 - 1, DEFAULT_DAYS) == []


def test_an_older_card_ahead_overtakes_nobody(tmp_path: Path) -> None:
    """The card ranked first was issued first, or in the same second: nobody was passed."""
    for first in ("2026-09-01T00:00:00Z", BORN):
        g = _fleet(tmp_path, BORN, first)
        assert starved(g, "a", DAY_15, DEFAULT_DAYS) == []


def test_a_stamp_that_cannot_be_read_is_no_wait_and_no_crash(tmp_path: Path) -> None:
    """Real queues hold stamps such as 21:4x: such a card is neither starved nor passes one."""
    unread = "2026-09-22T21:4xZ"
    assert starved(_fleet(tmp_path, unread, BORN), "a", DAY_15, DEFAULT_DAYS) == []
    assert starved(_fleet(tmp_path, BORN, unread), "a", DAY_15, DEFAULT_DAYS) == []
