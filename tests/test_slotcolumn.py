# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2438: the round's slot column is derived from the union of the repos' commit queues."""

from nemik.slotcolumn import (
    IN_GATE,
    INFLIGHT,
    QUEUED,
    QUEUED_FOR_SLOT,
    Entry,
    slot_label,
)

FLYING: Entry = ("mtools", "100", INFLIGHT, ["W3266"])
MINE: Entry = ("nemik", "300", QUEUED, ["W2438", "W2437"])
EARLIER: Entry = ("nemik", "200", QUEUED, ["W7"])
BARE: Entry = ("mtools", "50", INFLIGHT, [])
ODD_STATE: Entry = ("nemik", "400", "parked", ["W5"])
ODD_KEY: Entry = ("nemik", "abc", QUEUED, ["W8"])


def test_a_card_no_entry_names_has_no_label() -> None:
    """Nothing in a queue for it, and its repo was read: the column is empty."""
    assert not slot_label("nemik", "W1", [FLYING, MINE], [])


def test_a_card_whose_entry_is_in_flight_is_in_the_gate() -> None:
    """Its stack holds the slot now."""
    assert slot_label("mtools", "W3266", [FLYING, MINE], []) == IN_GATE


def test_a_queued_card_is_behind_the_run_in_flight_of_any_repo() -> None:
    """The capacity is the host's: another repo's gate run is what it waits behind."""
    got = slot_label("nemik", "W2437", [MINE, EARLIER, FLYING], [])
    assert got == "queued for slot (behind mtools:W3266)"


def test_with_nothing_in_flight_it_is_behind_the_earliest_queued_before_it() -> None:
    """No holder yet: the entry submitted first is next for the slot."""
    got = slot_label("nemik", "W2438", [MINE, EARLIER], [])
    assert got == "queued for slot (behind nemik:W7)"


def test_the_first_in_line_with_nothing_in_flight_is_behind_nothing() -> None:
    """It is next: no card is named ahead of it."""
    assert slot_label("nemik", "W7", [MINE, EARLIER], []) == QUEUED_FOR_SLOT


def test_a_card_of_a_repo_whose_queue_was_not_read_is_unknown_never_empty() -> None:
    """An unread queue is not an empty one, whatever the other repos show."""
    got = slot_label("skills", "W9", [FLYING], ["skills"])
    assert got == "slot unknown (skills's queue was not read)"


def test_a_queued_card_with_no_holder_in_sight_names_the_unread_repos() -> None:
    """The holder may be in a queue that was not read, so the label says where."""
    got = slot_label("nemik", "W7", [EARLIER], ["skills", "mtools"])
    assert got == "queued for slot; holder may be in mtools, skills, not read"


def test_an_entry_in_a_state_this_does_not_know_is_unknown() -> None:
    """A new state name from the committer is not read as queued."""
    assert slot_label("nemik", "W5", [ODD_STATE], []) == "slot unknown (state parked)"


def test_an_entry_that_names_no_card_is_named_by_its_key() -> None:
    """A stack with no waypoint still holds the slot, and is named so a reader can find it."""
    got = slot_label("nemik", "W7", [EARLIER, BARE], [])
    assert got == "queued for slot (behind mtools stack 50)"


def test_a_key_that_is_not_a_number_is_not_ordered() -> None:
    """It is never picked as the one ahead, and a card with only such a key is behind nothing."""
    assert slot_label("nemik", "W7", [EARLIER, ODD_KEY], []) == QUEUED_FOR_SLOT
    assert slot_label("nemik", "W8", [EARLIER, ODD_KEY], []) == QUEUED_FOR_SLOT


def test_a_superscript_digit_key_is_not_a_number_and_does_not_raise() -> None:
    """str.isdigit is true for a superscript two and int() then fails; isdecimal does not."""
    for key in ("²", "٣"):
        odd: Entry = ("nemik", key, QUEUED, ["W9"])
        assert slot_label("nemik", "W9", [EARLIER, odd], []) == QUEUED_FOR_SLOT


def test_an_in_flight_entry_with_an_odd_key_still_holds_the_slot() -> None:
    """A held gate is the holder whatever its key says: a queued card is behind it, not plain."""
    held: Entry = ("mtools", "abc", INFLIGHT, ["W3266"])
    got = slot_label("nemik", "W7", [EARLIER, held], [])
    assert got == "queued for slot (behind mtools:W3266)"
