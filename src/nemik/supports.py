# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3203: what supports what under a goal: the goal, its findings, and each one's supporters.

The Goals panel gives a goal one flat list of what its path waits on, across repos, and says nothing
of which finding each card supports. The rows here keep the levels, so web/goal.html can draw them.

A SUPPORTER of a card is a card it waits for, or one that enables it. Both are read, because the
queue writer takes a finished card out of `blocked_on` and leaves its `enables`: read from one side,
a card would vanish as it is done. A FINDING is a supporter of the goal in the goal's own repo; its
supporters are of any repo. A GOAL is an open card that no open card of its repo waits for, with two
findings or more, one of them supported; finished findings count, so a goal does not leave the page
as it comes near its end. A dropped card is on no level.

Strings, lists and dicts over nemik.cards.Card, so the pinned Codon compiles it.
"""

from nemik._typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nemik.cards import Card

DROPPED = "dropped"
# the kinds of row, as data/field-manifest.json names their sections
GOAL, FINDING, SUPPORTER = "goal", "finding", "supporter"


def supporters(cards: dict[str, Card], cite: str) -> list[str]:
    """Name the cards that support one, done ones too.

    Args:
        cards: Every card, by cite.
        cite: The supported card.

    Returns:
        The cites in order, each once, without the card itself and without dropped cards.

    """
    card = cards[cite]
    named = set(card.waits_for) | set(card.enabled_by)
    return sorted(
        name
        for name in named
        if name != cite and name in cards and cards[name].state != DROPPED
    )


def findings(cards: dict[str, Card], goal: str) -> list[str]:
    """Name a goal's findings: its supporters in its own repo.

    Args:
        cards: Every card, by cite.
        goal: The goal's cite.

    Returns:
        The cites in order.

    """
    repo = cards[goal].repo
    return [name for name in supporters(cards, goal) if cards[name].repo == repo]


def goals(cards: dict[str, Card], repo: str) -> list[str]:
    """Name a repo's goals that have a tree to show.

    Args:
        cards: Every card, by cite.
        repo: The goals' repo.

    Returns:
        The cites in order.

    """
    found = {
        cite: findings(cards, cite)
        for cite, card in cards.items()
        if card.repo == repo and not card.done and card.state != DROPPED
    }
    # a card that supports an open card of its own repo is a step, not a goal
    steps = {name for names in found.values() for name in names}
    return [
        cite
        for cite, names in sorted(found.items())
        if cite not in steps
        and len(names) > 1
        and any(len(supporters(cards, name)) > 0 for name in names)
    ]


def supporters_under(cards: dict[str, Card], goal: str, finding: str) -> list[str]:
    """Name a finding's supporters as they stand under a goal, so without the goal itself.

    Args:
        cards: Every card, by cite.
        goal: The goal's cite.
        finding: The finding's cite.

    Returns:
        The cites in order.

    """
    return [name for name in supporters(cards, finding) if name != goal]


def finding_counts(
    cards: dict[str, Card], goal: str
) -> dict[tuple[str, str], tuple[int, int]]:
    """Count the cards that support each finding of a goal, by their repo (nemik:W3204).

    A finding is counted under its own repo even when no card of that repo supports it, so a
    finding that nothing supports reads as zero and not as absent.

    Args:
        cards: Every card, by cite.
        goal: The goal's cite; one that is not among the cards has no counts.

    Returns:
        For each finding and repo, how many supporters are open and how many are done.

    """
    counts: dict[tuple[str, str], tuple[int, int]] = {}
    if goal not in cards:
        return counts
    for finding in findings(cards, goal):
        counts[finding, cards[finding].repo] = (0, 0)
        for name in supporters_under(cards, goal, finding):
            key = (finding, cards[name].repo)
            still, done = counts.get(key, (0, 0))
            counts[key] = (still, done + 1) if cards[name].done else (still + 1, done)
    return counts


def goal_row(card: Card) -> dict[str, str]:
    """Write a goal's row, which stands under nothing.

    Returns:
        Its kind, and the card's own cite, repo, state and title.

    """
    return {
        "kind": GOAL,
        "card": card.cite,
        "repo": card.repo,
        "state": card.state,
        "title": card.title,
    }


def finding_row(card: Card, goal: str) -> dict[str, str]:
    """Write a finding's row, which stands under its goal.

    Returns:
        The card's fields as goal_row gives them, its own kind and the goal.

    """
    row = goal_row(card)
    row["kind"] = FINDING
    row["goal"] = goal
    return row


def supporter_row(card: Card, goal: str, finding: str) -> dict[str, str]:
    """Write a supporter's row, which stands under a finding of a goal.

    Returns:
        The card's fields as finding_row gives them, its own kind and the finding.

    """
    row = finding_row(card, goal)
    row["kind"] = SUPPORTER
    row["finding"] = finding
    return row


def support_rows(cards: dict[str, Card], repo: str) -> list[dict[str, str]]:
    """List the trees of a repo's goals, one row a place, a parent before what stands under it.

    Each row says in `kind` what it is, and has the fields of that kind and no other: the field
    manifest declares the three. A card that supports two findings has a row under each.

    Args:
        cards: Every card, by cite; a supporter may be of any repo.
        repo: The goals' repo.

    Returns:
        The rows, the goals in cite order.

    """
    rows: list[dict[str, str]] = []
    for goal in goals(cards, repo):
        rows.append(goal_row(cards[goal]))
        for finding in findings(cards, goal):
            rows.append(finding_row(cards[finding], goal))
            rows.extend(
                supporter_row(cards[name], goal, finding)
                for name in supporters_under(cards, goal, finding)
            )
    return rows
