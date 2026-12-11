# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W454: repo health computed from plain Cards and ask rows alone, no graph."""

from typing import TYPE_CHECKING

import pytest

from nemik.cards import Card
from nemik.health import health_cards

if TYPE_CHECKING:
    from nemik.blocks import AskRow

OLDEST_BLOCK_TICKS = 9
TWO_REASONS = 2


def _card(cite: str, state: str, ticks_blocked: int = 0) -> Card:
    made = Card(cite, state, "", [], [])
    made.set_ticks(ticks_blocked)
    return made


def test_signals_from_cards_alone() -> None:
    """Signals from cards alone."""
    cards = {
        "r:W1": _card("r:W1", "blocked", 9),
        "r:W2": _card("r:W2", "ready"),
        "r:W3": _card("r:W3", "done"),
        "s:W1": _card("s:W1", "blocked", 99),
    }
    asks: list[AskRow] = [
        {"category": "needs-you", "ref": "r:W1"},
        {"category": "fyi", "ref": "r:W2"},
        {"category": "needs-you", "ref": "s:W1"},
    ]
    limits = {
        "blocked_share": (0.4, 0.9),
        "oldest_block_ticks": (8, 16),
        "asks_owed": (2, 5),
    }
    found = health_cards(cards, asks, "r", limits)
    assert found.blocked_share == pytest.approx(0.5, rel=0, abs=0)
    assert found.oldest_block_ticks == OLDEST_BLOCK_TICKS
    assert found.asks_owed == 1
    assert found.status == "amber"
    assert len(found.reasons) == TWO_REASONS
