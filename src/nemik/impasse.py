# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2851: a repo's ratchet impasse that only another repo can clear (W2616, W2177 design).

The operator's ruling, relayed in docs/design/weather-incidents (the resolved section on ratchet
impasses): a repo painted into a corner by its ratchets is weather only across repos. Repo-local it
is the ratchet's forcing function and no incident. Here the impasse is a repo that is behind a
ratchet and whose every open paydown card waits, through the closure of its open waits, on a card
of another repo. Plain strings, lists and dicts only, no import, so the Codon census compiles it.
"""


def foreign_waits(card: str, waits: dict[str, list[str]], repo: str) -> list[str]:
    """Follow a card's open waits and name the other repos' cards it ends up waiting on.

    Args:
        card: The paydown card, as `<repo>:W<n>`.
        waits: Each open card's open waits, as `<repo>:W<n>` strings.
        repo: The repo whose impasse is judged.

    Returns:
        The reachable cards of another repo, sorted, each reached through own-repo cards only
        (the first foreign card on a path ends it: what that repo waits on is its own).

    """
    seen: set[str] = {card}
    todo: list[str] = [card]
    found: set[str] = set()
    while todo:
        here = todo.pop()
        for wait in waits.get(here, []):
            if wait in seen:
                continue
            seen.add(wait)
            if wait.partition(":")[0] == repo:
                todo.append(wait)
            else:
                found.add(wait)
    return sorted(found)


def impasses(
    behind: list[tuple[str, str]],
    paydown: dict[str, list[str]],
    waits: dict[str, list[str]],
) -> list[tuple[str, str, list[str]]]:
    """Name each behind ratchet whose paydown can only be cleared by another repo.

    Args:
        behind: The (repo, ratchet) pairs the pace says are behind.
        paydown: Each behind repo's open paydown cards, as `<repo>:W<n>`, keyed by repo.
        waits: Each open card's open waits, as `<repo>:W<n>` strings.

    Returns:
        (repo, ratchet, the other repos' cards it waits on) for each impasse, in the order of
        `behind`. A repo with no paydown card at all is not an impasse: nothing waits, nothing
        was filed, which is another finding's. One paydown card that does not wait on another
        repo makes the repo's impasse local.

    """
    out: list[tuple[str, str, list[str]]] = []
    for repo, ratchet in behind:
        cards = paydown.get(repo, [])
        if not cards:
            continue
        cleared_by: set[str] = set()
        local = False
        for card in cards:
            foreign = foreign_waits(card, waits, repo)
            if not foreign:
                local = True
                break
            cleared_by.update(foreign)
        if not local:
            out.append((repo, ratchet, sorted(cleared_by)))
    return out
