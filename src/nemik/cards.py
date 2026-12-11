# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W425: the queue's cards as plain data, the pure input the typed-subset modules read.

nemik:W422's plan moves modules into a portable Python subset that transpiles to TypeScript (mtools:
W1070-W1073). rdflib cannot cross that line, so the graph is read once, in nemik.index, into records
of strings and lists; projection, critical and health can then be written against `Card` alone.

nemik:W2602: this module holds the record and nothing else. It has no future import, no
TYPE_CHECKING and no rdflib, so the pinned Codon compiles it as written and stripped, and
codon-baseline.json no longer lists it. The reader (`cards`) moved to nemik.index, which already
holds the graph vocabulary. The link fields are lists, not tuples of unknown length, because Codon
does not accept `tuple[str, ...]` in a signature.
"""


class Card:
    """One card: its cite, state word, title and its links, as cites.

    The links are sorted, so equal cards compare equal. A plain class with an explicit `__init__`,
    `__eq__` and `__hash__`, as nemik.exact.Rat is, since the Codon census cannot compile a class
    decorator. Treat a card as read-only: the hash reads every field.
    """

    cite: str
    # ready, working, blocked, done, ... (the local name of its oslc_cm:state)
    state: str
    title: str
    # the cards it waits for (annotate's resolved waitsFor)
    waits_for: list[str]
    # the cards that enable it
    enabled_by: list[str]
    # loop ticks it has spent blocked (health's oldest-block signal, W454)
    ticks_blocked: int

    def __init__(
        self,
        cite: str,
        state: str,
        title: str,
        waits_for: list[str],
        enabled_by: list[str],
    ) -> None:
        """Hold the card's fields as given, with no ticks spent blocked."""
        self.cite = cite
        self.state = state
        self.title = title
        self.waits_for = waits_for
        self.enabled_by = enabled_by
        self.ticks_blocked = 0

    def set_ticks(self, ticks_blocked: int) -> None:
        """Record the loop ticks the card has spent blocked, while it is still being built.

        Five parameters is the house limit (PLR0913), so the sixth field is set here, not in
        `__init__`.
        """
        self.ticks_blocked = ticks_blocked

    def __eq__[T](self, other: T) -> bool:
        """Say whether two cards carry the same fields.

        Returns:
            True when `other` is a Card and every field is equal.

        """
        return (
            isinstance(other, Card)
            and self.cite == other.cite
            and self.state == other.state
            and self.title == other.title
            and self.waits_for == other.waits_for
            and self.enabled_by == other.enabled_by
            and self.ticks_blocked == other.ticks_blocked
        )

    def __ne__[T](self, other: T) -> bool:
        """Say whether two cards differ, which Codon does not derive from equality.

        Returns:
            True unless `other` is a Card with every field equal.

        """
        return not self == other

    def __hash__(self) -> int:
        """Hash every field, so equal cards hash alike.

        Returns:
            The hash of the fields joined into one string.

        """
        return hash(
            self.cite
            + "|"
            + self.state
            + "|"
            + self.title
            + "|"
            + ",".join(self.waits_for)
            + "|"
            + ",".join(self.enabled_by)
            + "|"
            + str(self.ticks_blocked)
        )

    @property
    def repo(self) -> str:
        """The repo the card lives in."""
        return self.cite.partition(":")[0]

    @property
    def done(self) -> bool:
        """Whether the card is done."""
        return self.state == "done"
