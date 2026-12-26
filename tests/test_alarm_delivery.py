# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W166: each alarm firing is delivered once, keyed (ref, RECURRENCE-ID, instant)."""

from nemik.wake import Alarm, alarm_key, undelivered

UNDELIVERED = 3


def _a(at: str, rid: str = "", ref: str = "life:W12") -> Alarm:
    return {"ref": ref, "recurrence_id": rid, "at": at, "trigger": "-PT15M"}


def test_a_firing_is_listed_until_it_is_recorded_across_overlapping_windows() -> None:
    """Listing a firing does not deliver it (nemik:W1226); recording its key does, once."""
    seen: dict[str, float] = {}
    firing = _a("2026-10-01T13:00:00Z")
    assert undelivered([firing], seen) == [firing]
    assert undelivered([firing], seen) == [firing]
    assert seen == {}
    seen[alarm_key(firing)] = 1.0
    assert undelivered([_a("2026-10-01T13:00:00Z")], seen) == []


def test_occurrences_and_instants_are_distinct() -> None:
    """Occurrences and instants are distinct."""
    seen: dict[str, float] = {}
    rows = [
        _a("2026-10-01T13:00:00Z", "20261001"),
        _a("2026-10-02T13:00:00Z", "20261002"),
        _a("2026-10-01T12:00:00Z", "20261001"),
    ]  # a second alarm on the same occurrence
    assert len(undelivered(rows, seen)) == UNDELIVERED


def test_errors_are_never_marked_delivered() -> None:
    """Errors are never marked delivered."""
    seen: dict[str, float] = {}
    bad: Alarm = {**_a(""), "error": "bad trigger"}
    assert undelivered([bad], seen) == [bad]
    assert undelivered([bad], seen) == [bad]
    assert seen == {}


def test_alarm_keys_cannot_collide_with_repo_keys() -> None:
    """Alarm keys cannot collide with repo keys."""
    assert "|" in alarm_key(_a("x"))
