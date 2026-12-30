# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2454 (of W1258): the open cards whose structured due is past, the longest first.

A card's due is a field the writer stores (RFC 5545, mtools:W300) and the adapter carries as
NEMIK.due. A due that passes with the card still open is a broken promise nobody is told about.
This is the pure part: the cards and their dues as unix seconds in, the late ones out. Which cards
are open, and what instant a due text names, are for nemik.check to read: a card with no due is
no row here, and so never late.
"""

SECONDS_A_DAY = 86400


def past_due(rows: list[tuple[str, int]], now: int) -> list[tuple[str, int]]:
    """List the cards whose due is before now, with how late each is.

    Args:
        rows: (card, due in unix seconds) of each open card that has a due.
        now: The time to judge against, in unix seconds.

    Returns:
        (card, seconds past its due), the latest first and ties by card; a card due exactly now is
        not past.

    """
    late = [(due - now, card) for card, due in rows if due < now]
    return [(card, -by) for by, card in sorted(late)]


def past_due_text(late: list[tuple[str, int]]) -> str:
    """Say in one line how many cards are late, and which is the longest.

    Args:
        late: What `past_due` found, one card or more.

    Returns:
        The line, with what to do.

    """
    card, by = late[0]
    return (
        f"{len(late)} open cards are past their due, {card} the longest "
        f"({by / SECONDS_A_DAY:.1f} d): do each, or move its due and say why"
    )
