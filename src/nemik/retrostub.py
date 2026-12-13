# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2429 (of W984): the stub of a retro for a card that was reopened from done.

Pure: card events in, a stub out; reading the queue at the card's mint commit is the caller's (the
events carry only the LENGTH of a card's next step and evidence, not their text, so the mint-time
precommit cannot come from events: the caller passes the card as it stood when it was minted).

    reopenings(card, events) -> the status events that took the card out of done
    stub(event, mint)        -> a Stub for one of them

The stub is a seed for the reviewer's retro, not a retro: the root, the delta and the findings are
left empty because only a reader of the work can fill them.
"""

# No `from __future__ import annotations`: Codon's as-written census cannot import it.
# station, time, field, from, to, commit
Event = tuple[str, str, str, str, str, str]
STATUS = "status"
DONE = "done"
NO_NEXT = "no next step was recorded when the card was minted"
NO_WITNESS = "no witness was recorded when the card was minted"


class Stub:
    """A retro seeded for a reopened card: what it expected at mint and what reopened it."""

    card: str
    trigger: str
    precommit: str
    reopened_at: str
    reopened_commit: str

    def __init__(self, card: str, trigger: str, precommit: str) -> None:
        """Hold the three seeded fields; the stamp and commit are set after, from the event."""
        self.card = card
        self.trigger = trigger
        self.precommit = precommit
        self.reopened_at = ""
        self.reopened_commit = ""


def reopenings(card: str, events: list[Event]) -> list[Event]:
    """List the events that took a card out of done, in the order they happened.

    Args:
        card: The card as `<repo>:W<n>`.
        events: The card events (nemik.cardevents), any cards, in time order.

    Returns:
        The status events of this card whose from-state is done and whose to-state is not.

    """
    out: list[Event] = []
    for event in events:
        station, _, field, was, now, _ = event
        if station == card and field == STATUS and was == DONE and now != DONE:
            out.append(event)
    return out


def stub(event: Event, mint: dict[str, str]) -> Stub:
    """Build the retro stub for one reopening.

    Args:
        event: One event from `reopenings`.
        mint: The card as it stood at its mint commit: its `title`, `next_bounded_step` and
            `witness` (a missing or empty one is named in the precommit, never left blank).

    Returns:
        The stub: the card, a trigger naming when and to what it was reopened, and the precommit
        reconstructed from the mint-time next step and witness.

    """
    station, stamp, _, _, now, commit = event
    next_step = mint.get("next_bounded_step", "") or NO_NEXT
    witness = mint.get("witness", "") or NO_WITNESS
    made = Stub(
        station,
        f"{station} was reopened from done to {now} at {stamp} (commit {commit})",
        f"reconstructed from the card as minted ({mint.get('title', '')}): next step: {next_step}; "
        f"witness: {witness}",
    )
    made.reopened_at = stamp
    made.reopened_commit = commit
    return made


# alert name, time, from-state, to-state
AlertEvent = tuple[str, str, str, str]
FIRING = "firing"
CLEARED = "cleared"
NO_EXPECTATION = "no expectation was recorded before the trigger"


def clearings(alert: str, events: list[AlertEvent]) -> list[AlertEvent]:
    """List the events that took an alert from firing to cleared, in the order they happened.

    Args:
        alert: The alert's name.
        events: The alert events, any alerts, in time order.

    Returns:
        The events of this alert whose from-state is firing and whose to-state is cleared.

    """
    out: list[AlertEvent] = []
    for event in events:
        name, _, was, now = event
        if name == alert and was == FIRING and now == CLEARED:
            out.append(event)
    return out


def alert_stub(event: AlertEvent, expected: str) -> Stub:
    """Build the retro stub for one alert that cleared.

    Args:
        event: One event from `clearings`.
        expected: What the session expected of the alert before it cleared (empty if nothing was
            recorded, which the precommit then says rather than leaving blank).

    Returns:
        The stub: the alert as the card, a trigger naming when it cleared, and the precommit.

    """
    name, stamp, _, _ = event
    made = Stub(
        name,
        f"alert {name} cleared at {stamp}",
        f"as expected before the clearing: {expected or NO_EXPECTATION}",
    )
    made.reopened_at = stamp
    return made


def ruling_stub(source: str, stamp: str, ruling: str, expected: str) -> Stub:
    """Build the retro stub for a ruling that corrects what a session had done or expected.

    Args:
        source: Where the ruling is recorded (a transcript line and uuid), so a reader can find it.
        stamp: When it was given.
        ruling: What it ruled.
        expected: What the session had expected or done before it (empty if nothing was
            recorded, which the precommit then says rather than leaving blank).

    Returns:
        The stub: the ruling's source as the card, a trigger quoting the ruling, and the precommit.

    """
    made = Stub(
        source,
        f"a ruling corrected the session at {stamp}: {ruling}",
        f"as expected before the ruling: {expected or NO_EXPECTATION}",
    )
    made.reopened_at = stamp
    return made
