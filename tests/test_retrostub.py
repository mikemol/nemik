# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2429: a card reopened from done gets a retro stub seeded with its mint-time precommit."""

from nemik.retrostub import (
    NO_EXPECTATION,
    NO_NEXT,
    NO_WITNESS,
    AlertEvent,
    Event,
    Stub,
    alert_stub,
    clearings,
    reopenings,
    ruling_stub,
    stub,
)

CARD = "nemik:W7"
SHA = "abc1234"
MINT = {
    "title": "Pay the D103 family",
    "next_bounded_step": "Edit one module and run its test",
    "witness": "test_x passes",
}


STAMP = "2026-11-20T10:00:00Z"


def _event(
    card: str, was: str, now: str, field: str = "status", stamp: str = STAMP
) -> Event:
    return (card, stamp, field, was, now, SHA)


def _alert(name: str, was: str, now: str, stamp: str = STAMP) -> AlertEvent:
    return (name, stamp, was, now)


def _same(one: Stub, two: Stub) -> bool:
    return (
        one.card == two.card
        and one.trigger == two.trigger
        and one.precommit == two.precommit
        and one.reopened_at == two.reopened_at
        and one.reopened_commit == two.reopened_commit
    )


def test_a_status_event_out_of_done_is_a_reopening() -> None:
    """A move from done to ready is a reopening; the event is returned whole."""
    events = [_event(CARD, "ready", "done"), _event(CARD, "done", "ready")]
    assert reopenings(CARD, events) == [events[1]]


def test_other_moves_and_other_cards_are_not_reopenings() -> None:
    """Ready to blocked, done to done, another field and another card are all left out."""
    events = [
        _event(CARD, "ready", "blocked"),
        _event(CARD, "done", "done"),
        _event(CARD, "done", "ready", field="blocked_on"),
        _event("nemik:W8", "done", "ready"),
    ]
    assert reopenings(CARD, events) == []


def test_two_reopenings_give_two_in_time_order() -> None:
    """A card reopened twice is two events, the earlier first."""
    first = _event(CARD, "done", "ready", stamp="2026-11-20T10:00:00Z")
    second = _event(CARD, "done", "blocked", stamp="2026-11-22T10:00:00Z")
    assert reopenings(CARD, [first, _event(CARD, "ready", "done"), second]) == [
        first,
        second,
    ]


def test_the_stub_is_seeded_from_the_mint_time_card_and_the_reopening() -> None:
    """The trigger names when and to what it reopened; the precommit holds the mint-time step."""
    made = stub(_event(CARD, "done", "ready"), MINT)
    assert made.card == CARD
    assert (
        "reopened from done to ready at 2026-11-20T10:00:00Z (commit abc1234)"
        in made.trigger
    )
    assert "next step: Edit one module and run its test" in made.precommit
    assert "witness: test_x passes" in made.precommit
    assert (made.reopened_at, made.reopened_commit) == ("2026-11-20T10:00:00Z", SHA)


def test_a_missing_next_step_or_witness_is_named_and_never_left_blank() -> None:
    """Nothing recorded at mint reads as a sentence saying so, never a blank precommit."""
    made = stub(_event(CARD, "done", "ready"), {"title": "t"})
    assert NO_NEXT in made.precommit
    assert NO_WITNESS in made.precommit
    empty = stub(
        _event(CARD, "done", "ready"), {"next_bounded_step": "", "witness": ""}
    )
    assert NO_NEXT in empty.precommit
    assert NO_WITNESS in empty.precommit


def test_the_same_inputs_give_the_same_stub() -> None:
    """Pure: no clock and no state, so two calls agree field for field."""
    one = stub(_event(CARD, "done", "ready"), MINT)
    two = stub(_event(CARD, "done", "ready"), MINT)
    assert _same(one, two)


def test_only_a_firing_to_cleared_event_of_the_alert_is_a_clearing() -> None:
    """Firing to cleared of this alert counts; pending to firing and other alerts do not."""
    cleared = _alert("DiskFull", "firing", "cleared")
    events = [
        _alert("DiskFull", "pending", "firing"),
        cleared,
        _alert("CpuHot", "firing", "cleared"),
        _alert("DiskFull", "cleared", "firing"),
    ]
    assert clearings("DiskFull", events) == [cleared]


def test_the_alert_stub_names_the_clearing_and_the_expectation() -> None:
    """The trigger says when the alert cleared; the precommit holds what was expected."""
    made = alert_stub(_alert("DiskFull", "firing", "cleared"), "the cleanup drops it")
    assert made.card == "DiskFull"
    assert made.trigger == "alert DiskFull cleared at 2026-11-20T10:00:00Z"
    assert "the cleanup drops it" in made.precommit
    assert made.reopened_at == STAMP


def test_an_alert_with_no_recorded_expectation_says_so() -> None:
    """The precommit never claims an expectation that was not recorded."""
    made = alert_stub(_alert("DiskFull", "firing", "cleared"), "")
    assert NO_EXPECTATION in made.precommit


def test_the_ruling_stub_quotes_the_ruling_and_where_it_is() -> None:
    """The card slot holds the ruling's source, the trigger its text, the precommit the plan."""
    made = ruling_stub("host L273709", STAMP, "get rid of that pause", "park W2633")
    assert made.card == "host L273709"
    assert made.trigger == (
        "a ruling corrected the session at 2026-11-20T10:00:00Z: get rid of that pause"
    )
    assert "park W2633" in made.precommit


def test_a_ruling_with_no_recorded_expectation_says_so() -> None:
    """The precommit never claims an expectation that was not recorded."""
    assert NO_EXPECTATION in ruling_stub("L1", STAMP, "r", "").precommit
