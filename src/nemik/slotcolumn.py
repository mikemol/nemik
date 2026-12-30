# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2438 (of W2436): what the round says about a card whose stack is in a commit queue.

docs/gate-slots.md, point 3: for a card whose stack is queued or in flight the round shows
`queued for slot (behind W<n>)` or `in the gate`, derived on every read and never stored. A card
waiting for the slot is not blocked and gets no blocked_on edge, because the round already says it.

The capacity is the host's and each repo's queue is its own, so the holder is looked for in the
UNION of the repos' queues (point 2 of the doc): a card queued behind another repo's gate run is
behind that run. A repo whose queue could not be read is passed as unread, and the label says so
where it matters: a card of an unread repo is `slot unknown`, and a queued card with no holder in
sight while some repo is unread says the holder may be there.

Pure: the entries come from the commit_queue witness fact (nemik:W2437), a card's own queue is
read by nobody here. Strings, ints and lists only, and no import, so the Codon census compiles it.
"""

# the committer's entry states (mtools commit_counts.QUEUED and INFLIGHT, read at 4048d08f)
QUEUED = "queued"
INFLIGHT = "inflight"
IN_GATE = "in the gate"
QUEUED_FOR_SLOT = "queued for slot"
NO_ORDER = -1  # a key that is not a number is not ordered

# repo, key (the submission time in nanoseconds, as text), state, the waypoints it names
Entry = tuple[str, str, str, list[str]]


def order_of(key: str) -> int:
    """Read an entry's key as its place in the order of submission.

    Returns:
        The key as a number (a smaller one was submitted earlier), or NO_ORDER when it is not one.

    """
    return int(key) if key.isascii() and key.isdecimal() else NO_ORDER


def named(entry: Entry) -> str:
    """Name an entry by the first card it carries, repo-qualified.

    Returns:
        `<repo>:W<n>` for its first waypoint, or `<repo> stack <key>` when it names none.

    """
    repo, key, _, waypoints = entry
    return f"{repo}:{waypoints[0]}" if waypoints else f"{repo} stack {key}"


def _earliest(entries: list[Entry]) -> list[Entry]:
    """Pick the entry submitted first among those with an ordered key.

    Returns:
        A one-item list holding it, or an empty list when none has an ordered key.

    """
    best: list[Entry] = []
    for entry in entries:
        at = order_of(entry[1])
        if at != NO_ORDER and (not best or at < order_of(best[0][1])):
            best = [entry]
    return best


def _ahead(mine: Entry, entries: list[Entry]) -> list[Entry]:
    """Find what a queued entry waits behind: the run in flight, else the queued entry before it.

    Returns:
        A one-item list: the earliest in-flight entry of any repo (the first one listed when none
        has an ordered key, since a held gate is the holder whatever its key), else the earliest
        queued entry submitted before this one; an empty list when nothing is seen ahead.

    """
    flying = [entry for entry in entries if entry[2] == INFLIGHT]
    if flying:
        return _earliest(flying) or flying[:1]
    at = order_of(mine[1])
    if at == NO_ORDER:
        return []
    return _earliest(
        [
            entry
            for entry in entries
            if entry[2] == QUEUED and NO_ORDER < order_of(entry[1]) < at
        ]
    )


def _queued_label(mine: list[Entry], entries: list[Entry], unread: list[str]) -> str:
    """Say what a card whose entries are all queued waits behind.

    Returns:
        `queued for slot (behind <repo>:W<n>)`, or `queued for slot` alone when nothing is seen
        ahead, with `; holder may be in <repos>, not read` added when a repo is unread.

    """
    first = _earliest(mine)
    ahead = _ahead(first[0] if first else mine[0], entries)
    if ahead:
        return f"{QUEUED_FOR_SLOT} (behind {named(ahead[0])})"
    if unread:
        repos = ", ".join(sorted(unread))
        return f"{QUEUED_FOR_SLOT}; holder may be in {repos}, not read"
    return QUEUED_FOR_SLOT


def slot_label(repo: str, symbol: str, entries: list[Entry], unread: list[str]) -> str:
    """Say where a card stands in the commit queues, for the round's derived column.

    Args:
        repo: The card's repo.
        symbol: The card's symbol, `W<n>`.
        entries: Every readable repo's queue entries, as the commit_queue fact lists them.
        unread: The repos whose queue could not be read.

    Returns:
        `slot unknown (<repo>'s queue was not read)` for a card of an unread repo; an empty text
        for a card no entry names; `in the gate` when an entry naming it is in flight;
        `slot unknown (state <state>)` when its entry is in a state this does not know; else
        `queued for slot (behind <repo>:W<n>)`, or `queued for slot` alone when nothing is seen
        ahead, with `; holder may be in <repos>, not read` added when a repo is unread.

    """
    if repo in unread:
        return f"slot unknown ({repo}'s queue was not read)"
    mine = [entry for entry in entries if entry[0] == repo and symbol in entry[3]]
    if not mine:
        return ""
    if any(entry[2] == INFLIGHT for entry in mine):
        return IN_GATE
    strange = [entry[2] for entry in mine if entry[2] != QUEUED]
    if strange:
        return f"slot unknown (state {strange[0]})"
    return _queued_label(mine, entries, unread)
