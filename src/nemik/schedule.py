# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1769: the fields that place a card in time, as the queue stores them.

A module of its own, which loads no calendar library: nemik.alarm resolves the fields to instants
with them, and nemik.calwrite writes the fields into an event as they stand. A class and no
NamedTuple, which the pinned Codon does not compile.
"""

NO_DATES: list[str] = []


class Schedule:
    """When a card starts, is due and repeats: each an RFC 5545 value, or empty with none."""

    dtstart: str
    due: str
    rrule: str
    exdates: list[str]

    def __init__(
        self,
        dtstart: str = "",
        due: str = "",
        rrule: str = "",
        exdates: list[str] = NO_DATES,
    ) -> None:
        """Hold the fields, and a copy of the dates that the rule leaves out."""
        self.dtstart = dtstart
        self.due = due
        self.rrule = rrule
        self.exdates = list(exdates)
