# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W598: a card claims an operator ruling in prose: the claim phrases and the check.

The operator's rulings are provenance (2026-10-16: "that's why we call them warrants"). mtools:W1384
writes each as a JSON-LD object on the card (`mikemol-paths-forward --warrant`). A card that
claims a ruling in its prose, with no such object, is the finding nemik:W597 names. Reading a
card's warrants into the graph is nemik.adapter's (it holds the rdflib graph, which Codon cannot
import); this module is typed so the pinned Codon compiles it (nemik:W2871), so the phrases come
from nemik.rulingwords, a typed copy of rank-weights.toml [rulings].words.
"""

from nemik.rulingwords import WORDS


def ruling_words() -> list[str]:
    """Return the phrases that claim an operator ruling (rank-weights.toml [rulings]).

    Returns:
        The lowercase phrases, a copy.

    """
    return [word.lower() for word in WORDS]


def cites_transcript(prose: str) -> bool:
    """Say whether lowercase prose cites an operator utterance by transcript line and uuid.

    Estate writes `operator warrant for W3 verified (host 695f3e0a line 89984, uuid f6a6e6af...)`:
    no claim phrase from the declared list, yet a ruling cited by its record, which belongs in a
    `warrants` list (nemik:W896).

    Args:
        prose: A card's title, evidence and next step, lowercased.

    Returns:
        True when the prose names the operator, a `line` and a `uuid`.

    """
    return "operator" in prose and "line " in prose and "uuid" in prose


def claims_ruling(waypoint: dict[str, object]) -> bool:
    """Say whether an open card claims an operator ruling in prose and carries no warrant.

    Args:
        waypoint: The waypoint as its queue stores it.

    Returns:
        True for an open card whose title, evidence or next step uses a claim phrase while its
        `warrants` list is empty.

    """
    if waypoint.get("status") == "done" or waypoint.get("warrants"):
        return False
    prose = " ".join(
        str(waypoint.get(key, "")) for key in ("title", "evidence", "next_bounded_step")
    ).lower()
    if cites_transcript(prose):
        return True
    return any(word in prose for word in ruling_words())
