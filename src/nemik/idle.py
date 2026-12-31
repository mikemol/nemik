# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W577: an idle loop, a repo that ticks and advances nothing while it has no workable card.

linux-sources ticked "no change" every half hour for days while its one open card waited on a
cycle nobody could see (nemik:W576). A loop with nothing ready and nothing working that keeps
reporting idle is paying for a clock: it should disarm, or name what it waits for in a blocked
card so a peer can see the edge. The count N (in ticks) and the outcomes that mean "idle" are
declared in rank-weights.toml under [idle]; this module holds only the reading of them.

nemik:W676 adds the other way a loop drifts: a session that has not acknowledged a change to the
canonical loop prompt. mtools keeps each repo's last acknowledged reading beside its git directory
(`.git/mtools/loop-prompt.seen`, written by --prompt-ack) and the prompt lives at
`~/github/.claude/loop-prompt.md`; a repo whose reading differs from the prompt is behind.

nemik:W2522: plain facts in, texts out. What the graph, the ledgers and the liveness export say is
read by the caller (check.idle_notes, check.stale_tick_notes), so this module takes no graph, no
adapter and no JSON.
"""

from pathlib import Path

from nemik.clock import iso_of

STAMP_CHARS = 19  # YYYY-MM-DDTHH:MM:SS
PROMPT = Path(".claude") / "loop-prompt.md"
SEEN = Path(".git") / "mtools" / "loop-prompt.seen"
SECONDS_PER_HOUR = 3600


class Newest:
    """The newest tick line of a ledger."""

    stamp: str

    def __init__(self, stamp: str) -> None:
        """Hold the line's stamp."""
        self.stamp = stamp


class NoTick:
    """A ledger that has no tick line at all."""

    ledger: str

    def __init__(self, ledger: str) -> None:
        """Hold the ledger's path."""
        self.ledger = ledger


def idle_run(outcomes: list[str], idle: list[str]) -> int:
    """Count the trailing ticks whose outcome means idle.

    Args:
        outcomes: A repo's tick outcomes, oldest first.
        idle: The outcomes that mean nothing advanced.

    Returns:
        How many of the newest outcomes in a row are idle.

    """
    run = 0
    for outcome in reversed(outcomes):
        if outcome not in idle:
            break
        run += 1
    return run


def prompt_lag(root: Path, repos: list[str], now: float) -> dict[str, str]:
    """Name each repo whose last acknowledged loop prompt differs from the current one (nemik:W676).

    A repo with no `loop-prompt.seen` has not ticked since mtools began recording it, and a repo
    whose git directory is a worktree's pointer file keeps its record elsewhere; neither is named,
    since a notice about something that cannot be read would train the reader to skip notices. A
    fleet with no canonical prompt names nothing.

    Args:
        root: The directory holding the repos; the prompt is `<root>/.claude/loop-prompt.md`.
        repos: The repos with a queue.
        now: The current time in epoch seconds, for the prompt's age.

    Returns:
        The warning text per lagging repo, naming how long ago the prompt changed.

    """
    prompt = root / PROMPT
    if not prompt.is_file():
        return {}
    current = prompt.read_text(encoding="utf-8")
    hours = int((now - prompt.stat().st_mtime) // SECONDS_PER_HOUR)
    found: dict[str, str] = {}
    for repo in repos:
        seen = root / repo / SEEN
        if seen.is_file() and seen.read_text(encoding="utf-8") != current:
            found[repo] = (
                f"has not acknowledged the loop prompt, which changed {hours} h ago: run "
                "--tick-open, read the changed lines, then --prompt-ack"
            )
    return found


def tick_since(newest: Newest | NoTick, cutoff: str) -> tuple[bool, str]:
    """Judge one ledger's newest tick line against the oldest stamp that is still recent.

    Args:
        newest: The newest tick line, or that there is none.
        cutoff: The stamp a recent tick is not older than.

    Returns:
        Whether it is stale, and since when, in words.

    """
    if isinstance(newest, Newest):
        return newest.stamp[:STAMP_CHARS] < cutoff, f"since {newest.stamp}"
    return True, "at all"


def stale_findings(
    newest: dict[str, Newest | NoTick], now: float, minutes: int
) -> dict[str, str]:
    """Name each repo whose loop is live but whose ledger has no recent tick line (nemik:W1094).

    A session can work, commit and land with no tick open, and then none of the practice that hangs
    on a tick runs: no precommit, no G1, no landed-needs-witness check. The signal is a live loop
    (luthen's export) with a stale newest tick, not a stale tick alone: most repos are dormant on
    purpose.

    Args:
        newest: The newest tick line, or that there is none, of each repo whose loop is live and
            that has a ledger.
        now: The instant the age is read at, in seconds since the epoch.
        minutes: The declared bound (check.idle_stale_minutes, nemik:W1838).

    Returns:
        The warning text per repo whose newest tick line is older than the declared bound, or that
        has none.

    """
    cutoff = iso_of(int(now) - minutes * 60)[:STAMP_CHARS]
    found: dict[str, str] = {}
    for repo, last in newest.items():
        stale, since = tick_since(last, cutoff)
        if stale:
            found[repo] = (
                f"its loop is live but its ledger has no tick line {since} (bound {minutes} "
                "minutes): work with no tick open runs no G0, no G1 and no landed-needs-witness "
                "check; open a tick, or say why the loop is live and not ticking"
            )
    return found


def findings(
    outcomes: dict[str, list[str]],
    waits: dict[str, list[str]],
    lagging: dict[str, str],
    declared_run: tuple[int, list[str]],
) -> dict[str, str]:
    """Name each repo that ticks idle for the declared run, or is behind on the loop prompt.

    Args:
        outcomes: The tick outcomes, oldest first, of each repo that has a ledger and no ready or
            working card.
        waits: What the agent-blocked cards of such a repo wait on; a repo with none is absent.
        lagging: `prompt_lag`'s text by repo.
        declared_run: The declared run length and idle outcomes (check.idle_declared, nemik:W1838).

    Returns:
        The warning text per repo: idle while it has no workable card (nemik:W577), and behind on
        the canonical loop prompt (nemik:W676), joined when both hold.

    """
    limit, idle = declared_run
    found: dict[str, str] = {}
    for repo, said in outcomes.items():
        run = idle_run(said, idle)
        if run >= limit:
            named = waits.get(repo, [])
            remedy = (
                "every open card waits on an agent, so do not disarm: nudge on backoff "
                + ", ".join(named)
                if named
                else "disarm the loop, or block a card on what it waits for"
            )
            found[repo] = (
                f"its last {run} ticks advanced nothing and no card is ready or working "
                f"(declared run {limit}): {remedy}"
            )
    for repo, text in lagging.items():
        found[repo] = f"{found[repo]}; and it {text}" if repo in found else text
    return found
