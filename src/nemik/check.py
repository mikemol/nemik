# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik-check: validate every workstream's queue against nemik's SHACL shapes.

Exit 0 when every queue under the root translates with no sh:Violation; exit 1 otherwise.
Every run first prints `provenance:` lines: nemik's own commit (with `+uncommitted` when its
tree is dirty), and per queue `committed`, `uncommitted` or `untracked-source`. The exit code
means only the verdict.
sh:Warning results (vocabulary divergence not yet agreed across repos, stale edges into residue)
are printed but do not fail the check: divergence is reported to summit's floor, not enforced.
This is the check summit registers the capability against.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

from mikemol.pathsforward.opa_eval import OpaUnavailableError
from mikemol.pathsforward.store import UnreadableStateError
from mikemol.pathsforward.timevalue import parse as parse_time
from mikemol.procrun.proc import capture
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS

from nemik import adoption, cachestore, hookread, warrantdebt
from nemik import stalled as stalled_rows
from nemik._typing import TYPE_CHECKING
from nemik.adapter import (
    BASE,
    NEMIK,
    OSLC_CM,
    SENTENCE_FLOOR,
    bind,
    ledger_rows,
    queue_graph,
    tick_notes,
    tick_outcomes,
    waypoint_uri,
    workstream_uri,
)
from nemik.blocks import (
    agent_blockers,
    annotate,
    dependency_cycles,
    lowered_ratchet,
    operator_asks,
    over_ratchet,
    ref,
    unmanifested_by_repo,
    workable,
)
from nemik.clock import utc_stamp
from nemik.collapse import disagreements
from nemik.collapse import lines as collapse_lines
from nemik.critical import chain_reading, cycles
from nemik.critical import parse_args as critical_args
from nemik.critical import report as critical_report
from nemik.digest import collapse, delta
from nemik.duepast import past_due, past_due_text
from nemik.floorasks import floor_asks, unresolved
from nemik.hostapply import EXPORT, HOST_REF, HostApply, is_stale, load_file
from nemik.idle import Newest, NoTick, prompt_lag
from nemik.idle import findings as idle_findings
from nemik.idle import stale_findings as stale_tick_findings
from nemik.impasse import impasses
from nemik.index import successors
from nemik.landings import read_document
from nemik.legacyretro import NOT_JUDGED, legacy_of, legacy_text
from nemik.letters import (
    APPLY,
    FOLD,
    NO_CUTOFF,
    PLAIN,
    current_day,
    fold_title,
    redeliveries,
    report,
    split_orphans,
)
from nemik.marks import MARKS, bad_instants, mark_source, marks_from_text
from nemik.pacecli import EXPORT_TREE, behind_files, export_dir, pace_gap
from nemik.pacepublish import PACE_FILE
from nemik.packaged import files
from nemik.paydownrank import paydown_cards
from nemik.queuefiles import LEDGER, QUEUE, default_root, workstream_files
from nemik.realize import policy_version, runtime_valid, verdicts
from nemik.realize import rows as realize_rows
from nemik.retrobaseline import (
    STALE,
    SUSTAIN_STALE,
    Row,
    demote,
    demote_thin,
    stale,
    sustain_retros,
    violators,
)
from nemik.rolling import bound as landing_bound
from nemik.rolling import counts as landing_counts
from nemik.rolling import message as rolling_message
from nemik.rolls import idle_run, stalled
from nemik.roundfile import no_fill_findings, round_sizes
from nemik.say import say, write_whole
from nemik.shaclinc import identified as shacl_identified
from nemik.shims.work_cli import in_gate
from nemik.tomlreader import loads as loads_toml
from nemik.tomlview import table
from nemik.workrows import NO_BOUND, ready_stamps, small_done_stamps, upper_quantile

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from datetime import date

    from rdflib.term import Node

LONG_SENTENCE = f"a sentence of {SENTENCE_FLOOR} characters or more"  # nemik:W2918


def live_repos(root: Path) -> tuple[set[str], str]:
    """Name the repos whose loop luthen's liveness export says is running, or why it cannot say.

    Reads only an exported `liveness.json` under the root (the file wake reads first): running
    luthen's own checker on every nemik-check is a subprocess. The answer is two parts, never a
    maybe: the repos with verdict `ok`, and the reason the export was not read (empty when it was).
    An empty set with an empty reason means no loop is live; an empty set WITH a reason means blind.

    Args:
        root: The directory holding the repos.

    Returns:
        (the repos with verdict `ok`, the reason the export could not be read or an empty string).

    """
    export = root / "liveness.json"
    if not export.exists():
        return set(), "there is no liveness.json under the root"
    try:
        document: object = json.loads(export.read_text(encoding="utf-8"))
    except OSError:
        return set(), "liveness.json cannot be read"
    except ValueError:
        return set(), "liveness.json is not JSON"
    repos = table(table(document).get("repos"))
    live = {
        name for name, record in repos.items() if table(record).get("verdict") == "ok"
    }
    return live, ""


def add_legacy_retro_infos(merged: Graph, by_repo: dict[str, list[Finding]]) -> None:
    """Tell a repo that it holds retros of the first form, which no shape judges (nemik:W2491).

    Args:
        merged: The merged queue graph, with the adapter's count on each workstream.
        by_repo: The findings per repo, added to in place.

    """
    for stream, _, count in merged.triples((None, NEMIK.legacyRetros, None)):
        repo = str(stream).removeprefix(BASE)
        found = (
            f"{count} retros are in the {NOT_JUDGED}: read them with "
            f"nemik-check --legacy-retros --repo {repo}"
        )
        by_repo.setdefault(repo, []).append(("Info", "--", found))


def legacy_retros_report(root: Path, repo: str | None) -> int:
    """Print the findings of the retros of the first form (nemik:W2491).

    Args:
        root: The directory holding the repos.
        repo: The one repo to print, or None for each that holds one.

    Returns:
        0.

    """
    for name, path in workstream_files(root, QUEUE):
        if repo is not None and name != repo:
            continue
        held: object = json.loads(path.read_text(encoding="utf-8"))
        retros = table(held).get("retros")
        if repo is not None or legacy_of(retros):
            sys.stdout.write(legacy_text(name, retros))
    return 0


def due_instant(due: str) -> int:
    """Read a stored due as the instant after which it is past (nemik:W2454).

    An all-day due holds until the day is over in the host's zone, the operator's, as nemik.alarm
    counts a day.

    Args:
        due: The RFC 5545 text as the queue stores it; one of another form is a ValueError.

    Returns:
        The instant, in unix seconds.

    """
    when = parse_time(due).when
    if isinstance(when, dt.datetime):
        return int(when.timestamp())
    after = when + dt.timedelta(days=1)
    return int(dt.datetime.combine(after, dt.time(0)).astimezone().timestamp())


def add_past_due_infos(
    merged: Graph, by_repo: dict[str, list[Finding]], now: int
) -> None:
    """Tell each repo how many of its open cards are past their due (nemik:W2454).

    A card that recurs is left out: its due is the first occurrence's. A due nobody can read is
    said on its card, since it would never be late.

    Args:
        merged: The merged queue graph.
        by_repo: The findings per repo, added to in place.
        now: The time to judge against, in unix seconds.

    """
    rows: dict[str, list[tuple[str, int]]] = {}
    for node, _, due in merged.triples((None, NEMIK.due, None)):
        states = set(merged.objects(node, OSLC_CM.state))
        if not states & {NEMIK.Ready, NEMIK.Working, NEMIK.Blocked}:
            continue
        if (node, NEMIK.rrule, None) in merged:
            continue
        repo, _, symbol = ref(node).partition(":")
        try:
            rows.setdefault(repo, []).append((symbol, due_instant(str(due))))
        except ValueError:
            found = "its due cannot be read, so it is never late: write it as RFC 5545"
            by_repo.setdefault(repo, []).append(("Info", symbol, found))
    for repo, dues in sorted(rows.items()):
        late = past_due(dues, now)
        if late:
            by_repo.setdefault(repo, []).append(("Info", "--", past_due_text(late)))


def committed_settings(repo: str, repo_dir: Path) -> hookread.Settings:
    """Read a repo's committed hook settings (nemik:W3328).

    The commit and not the working file: it is what every session of the repo starts with, and
    what its gate has passed. A directory with no commit (the host's own, which is no git
    repository) has only its working file, so that one is judged.

    Returns:
        The settings, HELD, ABSENT when there are none, or UNREAD when git gives no answer.

    """
    here, name = str(repo_dir), hookread.SETTINGS
    if _git(repo_dir, "rev-parse", "--verify", "--quiet", "HEAD") is None:
        return settings_on_disk(repo, here, repo_dir / name)
    listed = _git(repo_dir, "ls-tree", "--name-only", "HEAD", "--", name)
    if listed is None:
        return hookread.Settings(repo, here, hookread.UNREAD, "")
    if not listed:
        return hookread.Settings(repo, here, hookread.ABSENT, "")
    text = _git(repo_dir, "show", f"HEAD:{name}")
    if text is None:
        return hookread.Settings(repo, here, hookread.UNREAD, "")
    return hookread.Settings(repo, here, hookread.HELD, text)


def settings_on_disk(repo: str, project: str, path: Path) -> hookread.Settings:
    """Read a settings file that no commit holds: the user-level one, or that of such a directory.

    Returns:
        The settings, HELD, ABSENT when there is no file, or UNREAD when it cannot be read.

    """
    if not path.exists():
        return hookread.Settings(repo, project, hookread.ABSENT, "")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return hookread.Settings(repo, project, hookread.UNREAD, "")
    return hookread.Settings(repo, project, hookread.HELD, text)


def add_hook_findings(
    root: Path, home: Path, by_repo: dict[str, list[Finding]]
) -> None:
    """Name each repo whose session hooks run from where they may not (nemik:W3328).

    For the fleet's own root: another is a test's or a copy's, and its hooks are nobody's. An
    export of the queues (<repo>/paths-forward.json) holds no checkout, so nothing is judged there.
    """
    found = [
        committed_settings(repo, state.parent.parent)
        for repo, state in workstream_files(root, QUEUE)
        if state.parent.name == ".claude"
    ]
    if not found:
        return
    user_level = home / hookread.SETTINGS
    found.append(settings_on_disk(hookread.OWNER, hookread.ANY_PROJECT, user_level))
    rows = hookread.findings(found, home, root)
    for repo, said in rows.items():
        by_repo.setdefault(repo, []).extend((sev, "--", text) for sev, text in said)


WRITER = "mikemol-paths-forward --state"
STALL_RUN = 2
NEITHER_QUANTILE = 0.9  # the share of small cards that finished within the bound
NEITHER_SAMPLES = 10  # fewer finished small cards than this and no bound is learned
SECONDS_A_DAY = 86400
UMBRELLA_PREREQS = 2
RETRO_BASELINE = "retro-handoff-baseline.json"  # nemik:W2357
SUSTAIN_BASELINE = "retro-sustain-baseline.json"  # nemik:W2514
# what a baselined id that no longer breaks its rule says, per baseline (handoff, sustain)
STALE_TEXT = (STALE, SUSTAIN_STALE)
IDLE_STALE_MINUTES = 90  # nemik:W1838: the default bound on a live tick
IDLE_TICKS = 16  # the default idle run length that warns
IDLE_OUTCOMES = ["idle"]  # the default outcomes that mean idle


def _pace_path() -> Path:
    """Name the pace file the behind rows are read from, an input of the survey (nemik:W2852).

    Returns:
        The export tree's pace file.

    """
    return EXPORT_TREE / PACE_FILE


def _pace_gap_findings(root: Path, by_repo: dict[str, list[Finding]]) -> None:
    """Warn nemik when the fleet's pace cannot be read, so silence never means no impasse.

    Only the fleet root is judged: another root is a test's or a copy's, with no pace of its own.
    """
    if root.resolve() != default_root().resolve():
        return
    if gap := pace_gap(_pace_path()):
        by_repo.setdefault("nemik", []).append(("Warning", "--", gap))


def add_impasse_warnings(
    merged: Graph,
    by_repo: dict[str, list[Finding]],
    repos: list[str],
    behind_of: Callable[[str], list[str]] = behind_files,
) -> None:
    """Warn a repo behind a ratchet whose paydown only another repo can clear (nemik:W2852).

    The paydown cards are the repo's open cards touching a behind ratchet's file, and the waits
    are each card's waitsFor targets, except a done or dropped one and the operator. A target
    with no state, such as a repo named bare or an unread peer's card, is still a wait.
    `behind_of` names a repo's behind ratchets as `file:<path>` tags; by default it reads the
    pace file.
    """
    behind = [
        (repo, tag.removeprefix("file:")) for repo in repos for tag in behind_of(repo)
    ]
    open_states = (NEMIK.Ready, NEMIK.Working, NEMIK.Blocked)
    live = {
        card for state in open_states for card in merged.subjects(OSLC_CM.state, state)
    }
    closed = {
        *merged.subjects(OSLC_CM.state, NEMIK.Done),
        *merged.subjects(None, NEMIK.Dropped),
    }
    waits: dict[str, list[str]] = {}
    for waiter, _, target in merged.triples((None, NEMIK.waitsFor, None)):
        # a bare repo's workstream reads `b:`, and the operator's node `operator:`
        cite = ref(target).removesuffix(":")
        if target not in closed and cite != "operator":
            waits.setdefault(ref(waiter), []).append(cite)
    paydown: dict[str, list[str]] = {}
    for repo, _ in behind:
        touches = {
            ref(card): [str(tag) for tag in merged.objects(card, NEMIK.touches)]
            for card in live
            if ref(card).partition(":")[0] == repo
        }
        ratchets = [name for owner, name in behind if owner == repo]
        paydown[repo] = paydown_cards(touches, ratchets)
    for repo, ratchet, cleared_by in impasses(behind, paydown, waits):
        text = (
            f"is behind its paydown rate on {ratchet} and every open card paying a behind "
            f"ratchet waits on another repo ({', '.join(cleared_by)}): file a paydown card "
            "this repo can work, or tell those repos the ratchet waits on them"
        )
        by_repo.setdefault(repo, []).append(("Warning", "--", text))


def _no_fill_findings(
    round_text: str, merged: Graph, by_repo: dict[str, list[Finding]]
) -> None:
    """Warn a repo whose working cards meet or exceed its round's width (nemik:W2636).

    The widths are the card counts of the round file's text; no text, no finding.
    """
    working: dict[str, int] = {}
    for card in merged.subjects(OSLC_CM.state, NEMIK.Working):
        repo = ref(card).partition(":")[0]
        working[repo] = working.get(repo, 0) + 1
    stats = [
        (repo, size, working.get(repo, 0), 0)
        for repo, size in round_sizes(round_text).items()
    ]
    for repo, text in no_fill_findings(stats):
        by_repo.setdefault(repo, []).append(("Warning", "--", text))


def idle_declared(text: str) -> tuple[int, list[str]]:
    """nemik:W1838: read the declared idle run length and the outcomes that mean idle.

    Read here, not in nemik.idle, so idle needs no TOML reader and compiles under Codon.

    Args:
        text: The rank-weights TOML.

    Returns:
        The number of consecutive idle ticks that triggers the warning, and the idle outcomes.

    """
    document: dict[str, object] = loads_toml(text)
    section = document.get("idle")
    if not isinstance(section, dict):
        return IDLE_TICKS, IDLE_OUTCOMES
    ticks = section.get("ticks", IDLE_TICKS)
    outcomes = section.get("outcomes", IDLE_OUTCOMES)
    return (
        ticks if isinstance(ticks, int) else IDLE_TICKS,
        [str(o) for o in outcomes] if isinstance(outcomes, list) else IDLE_OUTCOMES,
    )


def idle_stale_minutes(text: str) -> int:
    """nemik:W1838: read the declared age, in minutes, past which a live loop's tick is stale.

    Args:
        text: The rank-weights TOML.

    Returns:
        `tick_stale_minutes` of [idle], or the default when it is absent or not a whole number.

    """
    document: dict[str, object] = loads_toml(text)
    minutes = table(document.get("idle")).get("tick_stale_minutes", IDLE_STALE_MINUTES)
    return minutes if isinstance(minutes, int) else IDLE_STALE_MINUTES


def idle_notes(
    root: Path, merged: Graph, repos: list[str], weights_toml: str
) -> dict[str, str]:
    """nemik:W1838: the idle-loop findings, with what idle judges read here, not in idle.

    A ledger is read only for a repo with no ready or working card (nemik:W2522).

    Returns:
        nemik.idle.findings' answer for the declared run and outcomes in `weights_toml`.

    """
    ledgers = {
        repo: root / repo / ".claude" / LEDGER
        for repo in repos
        if not workable(merged, repo)
    }
    outcomes = {
        repo: tick_outcomes(path) for repo, path in ledgers.items() if path.exists()
    }
    waits = {repo: agent_blockers(merged, repo) for repo in outcomes}
    lagging = prompt_lag(root, repos, time.time())
    return idle_findings(outcomes, waits, lagging, idle_declared(weights_toml))


def newest_tick(ledger: Path) -> Newest | NoTick:
    """Find a ledger's newest tick line.

    Args:
        ledger: The ledger file.

    Returns:
        The line's stamp, or NoTick when the ledger has no tick line.

    """
    rows = ledger_rows(ledger)
    ticks = [stamp for stamp, kind, _symbol, _cls in rows if kind == "tick"]
    return Newest(max(ticks)) if ticks else NoTick(str(ledger))


def stale_tick_notes(
    root: Path, repos: list[str], now: float, weights_toml: str
) -> dict[str, str]:
    """nemik:W1838: the stale-tick findings, with what idle judges read here, not in idle.

    Silence is UNKNOWN, not clean (github-cb 2026-11-16): with no readable liveness export every
    live loop is unjudged, so that is its own finding, not an empty answer.

    Returns:
        nemik.idle.stale_findings' answer for the bound in `weights_toml`; when the export cannot
        be read, one text saying tick staleness was not judged, on the host workstream (the
        root's own name) when it has a queue, else on the first repo.

    """
    live, blind = live_repos(root)
    if blind:
        host = root.resolve().name
        where = host if host in repos else (min(repos) if repos else "")
        unjudged = f"liveness export absent: tick staleness not judged ({blind})"
        return {where: unjudged} if where else {}
    ledgers = {repo: root / repo / ".claude" / LEDGER for repo in repos if repo in live}
    newest = {
        repo: newest_tick(path) for repo, path in ledgers.items() if path.exists()
    }
    return stale_tick_findings(newest, now, idle_stale_minutes(weights_toml))


def sustain_violators(root: Path) -> list[str]:
    """nemik:W2514: the retros the sustain shape judges thin today, fleet-wide.

    tools/retro_sustain_baseline.py intersects the committed baseline with this, so the baseline
    can only shrink.

    Returns:
        The sorted retro ids (`github:R12`).

    """
    graphs, _, merged = _read_queues(root, "")
    _prove_root(root, merged, set(graphs))
    annotate(merged)
    _mark_unresolved(root, merged)
    rows = repo_rows(_identified(root, merged), list(graphs))
    return sustain_retros([row for found in rows.values() for row in found])


def mark_gating(graph: Graph, repo: str, repo_dir: Path) -> None:
    """Mark the cards a queued or gating commit stack of the repo names (nemik:W633).

    A card in the commit gate is being worked: `nemik:inGate` makes the active-card rule count it
    as working, whatever status the queue holds for it. The list is mikemol-commit's own public
    mode; a repo with no such stack, or no tool to ask, marks nothing. A mark left by an earlier
    survey in this process is cleared first, since the graph may be a cached one.
    """
    graph.remove((None, NEMIK.inGate, None))
    for symbol in sorted(in_gate(repo_dir)):
        graph.add((waypoint_uri(repo, symbol), NEMIK.inGate, Literal("gate")))


def unseen(lines: list[str], since: Path) -> list[str]:
    """Keep what changed since the digest in `since`, and remember this one there (nemik:W766).

    The file is the caller's: a per-session hook names one file per session, so each session sees
    only what is new to it. A file that is absent or unreadable is a first sight, and an unwritable
    one only means the next call shows everything again.

    Returns:
        The changed lines and a count of the unchanged ones (nemik.digest.delta).

    """
    try:
        seen = since.read_text(encoding="utf-8").splitlines()
    except OSError:
        seen = []
    try:
        since.parent.mkdir(parents=True, exist_ok=True)
        tmp = since.with_name(f".{since.name}.{os.getpid()}")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.replace(since)
    except OSError:
        pass
    return delta(lines, seen)


def seconds_between(earlier: str, later: str) -> float | None:
    """Give the seconds from one ISO stamp to another.

    Args:
        earlier: The earlier stamp.
        later: The later stamp.

    Returns:
        The difference, or None when either is not an ISO time.

    """
    try:
        return (
            dt.datetime.fromisoformat(later) - dt.datetime.fromisoformat(earlier)
        ).total_seconds()
    except ValueError:
        return None


def ready_neither(
    root: Path, now: str
) -> tuple[float, dict[str, list[tuple[float, str]]]]:
    """nemik:W489: the ready cards left untouched past how long small cards take to finish.

    The bound is learned, not typed: the 90th percentile of the time from issue to completion of
    the done cards declared small, across every queue. A ready card whose last touch (issue or
    work) is older than that is neither being done nor atomized. No bound is learned from fewer
    than ten finished small cards.

    Args:
        root: The fleet root.
        now: The instant to age the cards against, as an ISO stamp.

    Returns:
        (the bound in seconds, or NO_BOUND; per repo the late cards as (age in seconds, symbol),
        oldest first).

    """
    texts = {
        repo: path.read_text(encoding="utf-8")
        for repo, path in workstream_files(root, QUEUE)
    }
    spans = [
        span
        for text in texts.values()
        for issued, completed in small_done_stamps(text)
        if (span := seconds_between(issued, completed)) is not None and span >= 0
    ]
    bound = (
        upper_quantile(spans, NEITHER_QUANTILE)
        if len(spans) >= NEITHER_SAMPLES
        else NO_BOUND
    )
    late: dict[str, list[tuple[float, str]]] = {}
    for repo, text in texts.items():
        for symbol, touched in ready_stamps(text):
            age = seconds_between(touched, now)
            if bound >= 0 and age is not None and age > bound:
                late.setdefault(repo, []).append((age, symbol))
    return bound, {repo: sorted(rows, reverse=True) for repo, rows in late.items()}


def add_ready_neither_infos(root: Path, by_repo: dict[str, list[Finding]]) -> None:
    """nemik:W489: one Info per repo counting its ready cards left untouched past the bound.

    One row per repo, not per card (the hook prints every row into every session); `nemik-check
    --ready-neither` lists the cards.

    Args:
        root: The fleet root.
        by_repo: The findings per repo, added to in place.

    """
    now = utc_stamp()
    bound, late = ready_neither(root, now)
    for repo, rows in sorted(late.items()):
        age, symbol = rows[0]
        found = (
            f"{len(rows)} ready cards untouched for longer than {bound / SECONDS_A_DAY:.1f} d, "
            f"how long 9 in 10 small cards took to finish (oldest {symbol}, "
            f"{age / SECONDS_A_DAY:.1f} d): do each or atomize it"
        )
        by_repo.setdefault(repo, []).append(("Warning", "--", found))


def add_roll_warnings(
    root: Path, merged: Graph, by_repo: dict[str, list[Finding]]
) -> None:
    """nemik:W683: warn on a repo whose last tick rolls all advanced nothing while cards are ready.

    mikemol-paths-forward --tick-roll ends its ledger note with `[rolled; advanced N]` (mtools:
    W1589). A run of rolls at advanced 0 beside ready cards is a session that keeps rolling
    without landing, which the roll would otherwise hide.

    Args:
        root: The directory holding the repos.
        merged: The merged queue graph.
        by_repo: The findings per repo, added to in place.

    """
    ready: dict[str, int] = {}
    for node in merged.subjects(OSLC_CM.state, NEMIK.Ready):
        repo = ref(node).partition(":")[0]
        ready[repo] = ready.get(repo, 0) + 1
    for repo, path in workstream_files(root, LEDGER):
        notes = tick_notes(path)
        if stalled(notes, ready.get(repo, 0), STALL_RUN):
            found = (
                f"the last {idle_run(notes)} tick rolls advanced 0 while "
                f"{ready.get(repo, 0)} cards are ready: the session rolls without landing; "
                "work a ready card, or block it on what it waits for"
            )
            by_repo.setdefault(repo, []).append(("Warning", "--", found))


def collapse_main(argv: list[str] | None = None) -> None:
    """nemik:W711: print the fleet's collapse umbrellas and the enables edges that escape them.

    Reads every queue without validating it (survey(check=False)), builds each open card's
    (waits, enables) row and prints nemik.collapse.lines. `--root DIR` names the fleet root.
    Nothing is applied.

    Args:
        argv: The arguments after the program name, or None for sys.argv.

    """
    args = sys.argv[1:] if argv is None else argv
    root = Path(args[args.index("--root") + 1]) if "--root" in args else default_root()
    whole = bind(Graph())
    for _, g, _ in survey(root, check=False):
        if g is not None:
            whole += g
    sys.stdout.write("\n".join(collapse_lines(blocked_rows(whole))) + "\n")


def manifest_ratchet() -> dict[str, int]:
    """nemik:W685: how many ready cards without a manifest each repo is declared to have.

    Measured, never typed as a cap: the [manifest_ratchet] table of rank-weights.toml (the file
    that already holds the other declared thresholds) holds each repo's count as
    `nemik-check --unmanifested` printed it, and it only falls.

    Returns:
        repo -> the count the ratchet allows; empty when the table is absent.

    """
    text = files("nemik.data").joinpath("rank-weights.toml").read_text(encoding="utf-8")
    document: dict[str, object] = loads_toml(text)
    table = document.get("manifest_ratchet")
    if not isinstance(table, dict):
        return {}
    return {str(repo): int(n) for repo, n in table.items()}


def manifest_findings(merged: Graph, declared: dict[str, int]) -> dict[str, str]:
    """nemik:W685: the repos whose ready cards without a manifest passed the ratchet.

    A ready card with no manifest looks pickable in the view and cannot be stacked, so a repo that
    lets the count grow past what was measured is told, as a Warning on the repo.

    Args:
        merged: The merged queue graph.
        declared: The ratchet, repo -> the count it allows.

    Returns:
        The warning text per repo over its ratchet.

    """
    over = over_ratchet(unmanifested_by_repo(merged), declared)
    return {
        repo: f"{n} ready cards have no manifest, over the {allowed} the ratchet allows: give each "
        "a manifest and size (--manifest ... --size ...) or block it on what it waits for"
        for repo, (n, allowed) in over.items()
    }


def add_manifest_warnings(merged: Graph, by_repo: dict[str, list[Finding]]) -> None:
    """nemik:W685: append each over-ratchet repo's Warning to its findings.

    Args:
        merged: The merged queue graph.
        by_repo: The findings per repo, added to in place.

    """
    for repo, found in sorted(manifest_findings(merged, manifest_ratchet()).items()):
        by_repo.setdefault(repo, []).append(("Warning", "--", found))


def add_repeat_warnings(
    merged: Graph, by_repo: dict[str, list[Finding]], repos: list[str]
) -> None:
    """nemik:W2918: warn each repo whose open cards keep the same long sentence.

    Args:
        merged: The merged queue graph, carrying the adapter's per-card counts.
        by_repo: The findings per repo, added to in place.
        repos: The repos surveyed.

    """
    for repo in repos:
        held = sorted(
            str(symbol)
            for node in merged.subjects(NEMIK.workstream, workstream_uri(repo))
            if merged.value(node, NEMIK.repeatedSentences) is not None
            for symbol in merged.objects(node, NEMIK.symbol)
        )
        if held:
            found = (
                f"{len(held)} open cards keep {LONG_SENTENCE} that "
                f"another open card also holds, for example {', '.join(held[:3])}: keep "
                "it in one card and cite that card from the others"
            )
            by_repo.setdefault(repo, []).append(("Warning", "--", found))


def ready_neither_text(root: Path, repo: str | None, now: str) -> str:
    """nemik:W489, W795: list the ready cards untouched past the learned bound, oldest first.

    The one wording: nemik-check --ready-neither prints it and nemik-serve serves it.

    Args:
        root: The directory holding the repos.
        repo: The one repo to list, or None for all.
        now: The instant to age the cards against, as an ISO stamp.

    Returns:
        The report's text.

    """
    bound, late = ready_neither(root, now)
    if bound < 0:
        return "no bound learned: fewer than ten finished small cards\n"
    out = [f"bound: {bound / SECONDS_A_DAY:.1f} d (p90 of finished small cards)\n"]
    for name, rows in sorted(late.items()):
        if repo is not None and name != repo:
            continue
        out.append(f"{name}: {len(rows)} ready cards untouched past the bound\n")
        out.extend(
            f"  {name}:{symbol}  {age / SECONDS_A_DAY:.1f} d\n" for age, symbol in rows
        )
    return "".join(out)


def ready_neither_report(root: Path, repo: str | None) -> int:
    """nemik:W489: print the ready-neither report.

    Args:
        root: The directory holding the repos.
        repo: The one repo to list, or None for all.

    Returns:
        0.

    """
    now = utc_stamp()
    sys.stdout.write(ready_neither_text(root, repo, now))
    return 0


def warnings_report(root: Path, repo: str | None) -> int:
    """nemik:W898: print only the Warning, Violation and Unreadable rows, for one repo or all.

    The fleet survey is 127 KB; a repo's own tick-open wants only its rows. The wording is the
    survey's own (finding_lines), so a row reads the same here and there.

    Args:
        root: The directory holding the repos.
        repo: The one repo to report on, or None for all.

    Returns:
        1 when a printed repo violates or is unreadable, else 0.

    """
    failed = 0
    for name, (lines, bad) in cached_warning_rows(root).items():
        if repo and name != repo:
            continue
        sys.stdout.write("\n".join(lines) + "\n")
        failed += bad
    return 1 if failed else 0


def report_mode(report: str | None, root: Path, repo: str | None) -> int | None:
    """nemik:W693, W685, W489: run the one report mode the arguments ask for, if any.

    Args:
        report: "integrity", "unmanifested", "ready-neither", "warnings", "legacy-retros", or None
            for none.
        root: The directory holding the repos.
        repo: The one repo to report on, or None for all.

    Returns:
        The report's exit status, or None when no report mode was asked for.

    """
    if report == "integrity":
        return integrity_report(root, repo)
    if report == "unmanifested":
        return unmanifested_report(root)
    if report == "ready-neither":
        return ready_neither_report(root, repo)
    if report == "warnings":
        return warnings_report(root, repo)
    if report == "legacy-retros":
        return legacy_retros_report(root, repo)
    return None


def unmanifested_text(whole: Graph) -> str:
    """nemik:W795: the ratchet as it should stand now: each repo's count, never above the declared.

    The one wording: nemik-check --unmanifested prints it and nemik-serve serves it, from the
    merged graph each already holds.

    Args:
        whole: The merged queue graph.

    Returns:
        The report's text, JSON.

    """
    lowered = lowered_ratchet(unmanifested_by_repo(whole), manifest_ratchet())
    return json.dumps(lowered, indent=1) + "\n"


def unmanifested_report(root: Path) -> int:
    """Print the unmanifested-ratchet report.

    Args:
        root: The directory holding the repos.

    Returns:
        0.

    """
    whole = bind(Graph())
    for _, g, _ in survey(root, check=False):
        if g is not None:
            whole += g
    sys.stdout.write(unmanifested_text(whole))
    return 0


def blocked_rows(merged: Graph) -> dict[str, tuple[list[str], list[str]]]:
    """nemik:W693: every open card with the cards it waits on and the cards it enables.

    Args:
        merged: The merged queue graph.

    Returns:
        card -> (waits, enables), as `repo:W<n>` references, over open cards only.

    """
    open_cards = {
        n
        for n in merged.subjects(OSLC_CM.state, None)
        if (n, OSLC_CM.state, NEMIK.Done) not in merged
    }
    return {
        ref(n): (
            sorted(
                {ref(t) for t in merged.objects(n, NEMIK.waitsFor) if t in open_cards}
            ),
            sorted(
                {ref(t) for t in merged.objects(n, NEMIK.enables) if t in open_cards}
            ),
        )
        for n in open_cards
    }


def integrity_commands(merged: Graph, root: Path) -> dict[str, list[str]]:
    """nemik:W693: for each integrity finding, the two ways to fix it, as commands (a dry run).

    A card that enables E says E cannot proceed without it, but where E does not wait on the card
    the enables and blocked_on edges disagree. Either E should wait on the card (add the
    blocked_on) or the card should not enable E (drop the enables edge). Which is right is the
    owning repo's call, so both are printed and nothing is applied.

    Args:
        merged: The merged queue graph.
        root: The directory holding the repos, for the state-file paths in the commands.

    Returns:
        The lines to print, by the repo that holds the card.

    """
    rows = blocked_rows(merged)
    out: dict[str, list[str]] = {}
    # nemik:W742: the state file of each repo as the fleet reader finds it, so the host repo
    # (github) prints its own queue at the root and not a directory that does not exist
    queues = dict(workstream_files(root, QUEUE))

    def state_of(repo: str) -> str:
        return f"{WRITER} {queues.get(repo, root / repo / '.claude' / QUEUE)}"

    for card, escaped in disagreements(rows):
        repo, _, sym = card.partition(":")
        erepo, _, esym = escaped.partition(":")
        keep = [r.removeprefix(f"{repo}:") for r in rows[card][1] if r != escaped]
        waiting = sorted(
            str(w) for w in merged.objects(waypoint_uri(erepo, esym), NEMIK.blockedOn)
        )
        drop = f"{state_of(repo)} --update {sym} --enables {' '.join(keep)}".rstrip()
        wait = " ".join([*waiting, sym if erepo == repo else card])
        add = f"{state_of(erepo)} --update {esym} --blocked-on {wait} --blocked-kind agent"
        out.setdefault(repo, []).extend(
            [
                f"{card}: enables {escaped}, which does not wait on it",
                f"    drop the enables edge: {drop}",
                f"    or add the blocked_on: {add}",
            ]
        )
    return out


def integrity_findings(merged: Graph) -> dict[str, list[tuple[str, str]]]:
    """nemik:W693: the enables edges whose target does not wait on the card that enables it.

    The operator (2026-10-18, 695f3e0a line 80516) called an enables edge into a card that is not
    transitively blocked behind its source a data-integrity problem: the enables and blocked_on
    edges disagree. A card that also has other blockers (a join) still waits on this one and is
    not named. This names each such edge so it is fixed where it is written.

    Args:
        merged: The merged queue graph.

    Returns:
        (symbol, message) pairs by repo, for each open card whose enables names a card that does
        not wait on it.

    """
    found: dict[str, list[tuple[str, str]]] = {}
    for card, escaped in disagreements(blocked_rows(merged)):
        repo, _, symbol = card.partition(":")
        said = (
            f"enables {escaped}, which does not wait on it: the enables and blocked_on edges "
            "disagree (add the blocked_on, or drop the enables edge)"
        )
        found.setdefault(repo, []).append((symbol, said))
    return found


def shapes() -> Graph:
    """Read the SHACL shapes shipped with nemik (data/shapes.ttl) into a graph.

    Returns:
        The parsed shapes graph the survey validates each queue against.

    """
    g = Graph()
    g.parse(
        data=files("nemik.data").joinpath("shapes.ttl").read_text(), format="turtle"
    )
    return g


Finding = tuple[str, str, str]  # (severity, focus symbol, message)


def unchecked(
    graphs: dict[str, Graph | None], refused: dict[str, str]
) -> Iterator[tuple[str, Graph | None, list[Finding]]]:
    """Yield each queue's graph with no findings, the refused ones marked Unreadable (nemik:W620).

    Args:
        graphs: Each repo's queue graph, or None when mtools refused the file.
        refused: The reason for each refused repo.

    Yields:
        (repo, graph, findings) as survey does, the findings empty for a graph.

    """
    for repo, g in graphs.items():
        yield repo, g, [] if g is not None else [("Unreadable", "--", refused[repo])]


def _unreadable(name: str, error: OSError | ValueError) -> str:
    """Word the adoption state of a repo whose pyproject is there and cannot be read.

    Args:
        name: The file, from the repo's root.
        error: What stopped the read; an OSError's own text holds the host's path, so only its
            reason is kept.

    Returns:
        `unreadable: <file>: <reason>`.

    """
    why = str(error.strerror) if isinstance(error, OSError) else str(error)
    return f"unreadable: {name}: {why}"


def adoption_state(queue_path: Path) -> str:
    """Say how the repo holding `queue_path` installs its queue writer (nemik:W1179).

    The file and TOML reads live here and the judgements on the parsed documents in nemik.adoption,
    a pure module the Codon census can compile. nemik:W3205: a file that is there and cannot be
    read is never told as one that lacks the dependency, whatever kept it from being read.

    Returns:
        One of declared, owner, missing, no-pyproject or unobservable (see nemik.adoption), or
        `unreadable: <file>: <reason>` when a file that could have said otherwise was not read.

    """
    if queue_path.parent.name != ".claude":
        return "unobservable"
    repo = queue_path.parents[1]
    refused: list[str] = []
    for sub in sorted(repo.glob("*/pyproject.toml")):
        try:
            owned: dict[str, object] = loads_toml(sub.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            refused.append(_unreadable(f"{sub.parent.name}/{sub.name}", error))
            continue
        if adoption.owns(owned):
            return "owner"
    py = repo / "pyproject.toml"
    if not py.exists():
        return refused[0] if refused else "no-pyproject"
    try:
        doc: dict[str, object] = loads_toml(py.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return _unreadable(py.name, error)
    if adoption.declares(doc):
        return "declared"
    return refused[0] if refused else "missing"


def _gate_mark(graph: Graph, repo: str, repo_dir: Path, gate: str) -> None:
    """Mark the cards a commit stack names, unless `gate` says not to (nemik:W783)."""
    if gate == "mark":
        mark_gating(graph, repo, repo_dir)


def _read_queues(
    root: Path, gate: str
) -> tuple[dict[str, Graph | None], dict[str, str], Graph]:
    """Parse every queue under `root` into one merged graph.

    Returns:
        each repo's graph (None when mtools refuses the file), the refusals by repo and the merge.

    """
    queues = workstream_files(root, QUEUE)
    known = frozenset(repo for repo, _ in queues)
    graphs: dict[str, Graph | None] = {}
    refused: dict[str, str] = {}
    merged = Graph()
    for repo, state_path in queues:
        try:
            qg = queue_graph(repo, state_path, known)
            qg.add(
                (
                    workstream_uri(repo),
                    NEMIK.pathsforwardAdoption,
                    Literal(adoption_state(state_path)),
                )
            )
            _gate_mark(qg, repo, state_path.parent.parent, gate)
            graphs[repo] = qg
            merged += qg
        except UnreadableStateError as exc:
            graphs[repo], refused[repo] = None, str(exc)
    _mark_unread(merged, set(refused))
    return graphs, refused, merged


# nemik:W3256: the edges whose shapes ask that the card they name exists
INFORMED_BY = URIRef("http://www.w3.org/ns/prov#wasInformedBy")
REFERENCES = (NEMIK.enables, INFORMED_BY)


class RootUnprovenError(RuntimeError):
    """The root does not hold the workstreams that its own queues name, so nothing is judged."""

    def __init__(self, message: str) -> None:
        """Hold what was looked for under the root and not found."""
        super().__init__(message)


def _prove_root(root: Path, merged: Graph, tried: set[str]) -> None:
    """Refuse to judge a root whose queues mostly name workstreams that have no queue there.

    nemik:W3256: an edge that names nothing is a finding only once the reader is known to find what
    is there. The control is the edges between workstreams: at least as many must lead to a queue
    that was tried as lead to none. It names no repo that a root must hold, so an export, a small
    fleet and a single repo whose cards name no other are all judged; and a few wrong prefixes in
    a whole fleet do not stop the check.

    Args:
        root: The root, for the message.
        merged: The merged queues.
        tried: The repos that have a queue under the root, one that was refused among them.

    Raises:
        RootUnprovenError: more edges lead to workstreams with no queue here than to ones with.

    """
    landed = 0
    missed: dict[str, int] = {}
    for edge in REFERENCES:
        for node, target in merged.subject_objects(edge):
            repo, _, _ = str(target).removeprefix(BASE).partition("/")
            if not str(target).startswith(BASE) or repo == ref(node).partition(":")[0]:
                continue
            if repo in tried:
                landed += 1
            else:
                missed[repo] = missed.get(repo, 0) + 1
    lost = sum(missed.values())
    if lost > landed:
        message = (
            f"{root} is not the fleet's root, or not all of it is here, so nothing is judged: of "
            f"the edges into other workstreams {lost} name one with no queue under it "
            f"({', '.join(sorted(missed))}) and {landed} one that has. The queues here are of "
            f"{', '.join(sorted(tried))}"
        )
        raise RootUnprovenError(message)


def _mark_unread(merged: Graph, refused: set[str]) -> None:
    """Mark each card that an edge names in a workstream whose queue was tried and refused.

    Nothing in the graph says whether such a card exists, so the two shapes that ask leave it out
    and `_unread_references` says that it is unknown. A workstream with no queue here is not
    marked: under a root that `_prove_root` lets pass, its name is a wrong prefix.

    Args:
        merged: The merged queues; the marks are added to it.
        refused: The repos whose queue could not be read.

    """
    for edge in REFERENCES:
        for target in set(merged.objects(None, edge)):
            repo, _, _ = str(target).removeprefix(BASE).partition("/")
            if str(target).startswith(BASE) and repo in refused:
                merged.add((target, NEMIK.ofUnreadQueue, Literal(repo)))


def _unread_references(merged: Graph, by_repo: dict[str, list[Finding]]) -> None:
    """Warn each repo of its edges into a workstream whose queue could not be read."""
    edges: dict[tuple[str, str], list[str]] = {}
    for edge in REFERENCES:
        for node, target in merged.subject_objects(edge):
            unread = merged.value(target, NEMIK.ofUnreadQueue)
            if unread is not None:
                repo, _, symbol = ref(node).partition(":")
                named = f"{symbol} names {ref(target)}"
                edges.setdefault((repo, str(unread)), []).append(named)
    for (repo, unread_repo), found in sorted(edges.items()):
        said = (
            f"{len(found)} enables or caused_by edge(s) here name cards of {unread_repo} "
            f"({min(found)}), whose queue could not be read: whether the cards exist is unknown"
        )
        by_repo.setdefault(repo, []).append(("Warning", "--", said))


class Unread:
    """A host-apply export that nobody could read, which is not one that holds no row."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold what stopped the read, as the end of a sentence about the export."""
        self.why = why


def host_export(root: Path) -> HostApply | Unread:
    """Read luthen's host-apply export for a root (nemik:W3163). It starts no process.

    Args:
        root: The fleet root.

    Returns:
        The export, or Unread when the file is missing, unreadable or malformed.

    """
    try:
        read = load_file(export_dir(root, EXPORT))
    except (OSError, ValueError) as error:
        return Unread(f"cannot be read ({type(error).__name__})")
    return read if isinstance(read, HostApply) else Unread("is missing")


def _is_old(export: HostApply) -> bool:
    return is_stale(export, utc_stamp())


def _host_citations(merged: Graph) -> list[tuple[Node, Node, str]]:
    # Each blocked card that cites a host-apply row: the card, the citation and the row's id.
    found: list[tuple[Node, Node, str]] = []
    for node, cited in merged.subject_objects(NEMIK.blockedOn):
        match = HOST_REF.fullmatch(str(cited).strip())
        if match and (node, OSLC_CM.state, NEMIK.Blocked) in merged:
            found.append((node, cited, match[1]))
    return found


def _mark_unresolved(root: Path, merged: Graph) -> None:
    """Mark a cited host-apply row the export does not hold (nemik:W256).

    An export that could not be read leaves the citation unmarked, and `_unchecked_citations` says
    so: unmarked would otherwise read as resolved (nemik:W3163).
    """
    cited = _host_citations(merged)
    if not cited:
        return
    export = host_export(root)
    if isinstance(export, Unread):
        return
    for node, text, row in cited:
        if row not in export.rows:
            merged.add((node, NEMIK.unresolvedBlocker, text))


def _unchecked_citations(
    root: Path, merged: Graph, by_repo: dict[str, list[Finding]]
) -> None:
    """Warn each repo whose host citations were held against no export, or against an old one."""
    counts: dict[str, int] = {}
    for node, _, _ in _host_citations(merged):
        repo = ref(node).partition(":")[0]
        counts[repo] = counts.get(repo, 0) + 1
    if not counts:
        return
    export = host_export(root)
    if isinstance(export, HostApply) and not _is_old(export):
        return
    why = export.why if isinstance(export, Unread) else "is over an hour old"
    for repo, count in counts.items():
        said = (
            f"{count} host:<row> citation(s) here, and luthen's {EXPORT} {why}: whether the row "
            "exists or is applied is unknown. luthen's nemik export writes the file; ask there "
            "why it did not"
        )
        by_repo.setdefault(repo, []).append(("Warning", "--", said))


def _host_key(root: Path) -> bytes:
    # What a survey takes from the export, for its cache key: the rows' ids and whether it could be
    # read or was old. Not the file's bytes: luthen stamps it anew every few minutes.
    export = host_export(root)
    if isinstance(export, Unread):
        return export.why.encode()
    return "\n".join([str(_is_old(export)), *sorted(export.rows)]).encode()


def parse_retro_baseline(text: str, name: str = RETRO_BASELINE) -> list[str]:
    """nemik:W2357: read a retro baseline's text (the handoff one by default; nemik:W2514).

    Args:
        text: The baseline file's text.
        name: The file's name, said in a refusal.

    Returns:
        The sorted baselined retro ids (`gcalculus:R12`).

    Raises:
        TypeError: the text is not a JSON list.
        ValueError: an item of the list is not a retro id's text. Either way nemik-check names
            the cause (exit 3, on stdout), as for any unreadable input, and never demotes nothing
            in silence.

    """
    parsed: object = json.loads(text)
    if not isinstance(parsed, list):
        msg = f"{name} is not a JSON list"
        raise TypeError(msg)
    ids = [str(item) for item in parsed if isinstance(item, str)]
    if len(ids) != len(parsed):
        msg = f"{name} holds an item that is not a retro id"
        raise ValueError(msg)
    return sorted(ids)


def retro_baseline() -> list[str]:
    """nemik:W2357: the retro handoff baseline that ships with the package.

    Returns:
        The sorted baselined retro ids (see parse_retro_baseline).

    """
    shipped = files("nemik.data").joinpath(RETRO_BASELINE)
    return parse_retro_baseline(shipped.read_text(encoding="utf-8"))


def sustain_baseline() -> list[str]:
    """nemik:W2514: the retro sustain baseline that ships with the package.

    Returns:
        The sorted baselined retro ids (see parse_retro_baseline).

    """
    shipped = files("nemik.data").joinpath(SUSTAIN_BASELINE)
    return parse_retro_baseline(shipped.read_text(encoding="utf-8"), SUSTAIN_BASELINE)


def _identified(root: Path, merged: Graph) -> list[tuple[Node, str, str, str]]:
    """Validate the merged graph once, each result with the shape that produced it.

    nemik:W400: a rebuild in the same process re-validates only the nodes its change touches.
    nemik:W625: and a fresh process starts from the last reader's caches (142 s CPU cold, 11 s
    warm), kept in the user's cache directory; only the real fleet root is kept, so a test's
    temporary root does not grow it.

    Returns:
        Every result's focus, severity IRI, message and source shape IRI.

    """
    kept = root.resolve() == default_root().resolve()
    if kept:
        cachestore.restore_user()
    results = shacl_identified(str(root.resolve()), merged, shapes())
    if kept:
        cachestore.persist_user()
    return results


def repo_rows(
    results: list[tuple[Node, str, str, str]], repos: list[str]
) -> dict[str, list[Row]]:
    """File each result under its focus node's repo, severity and shape as short texts.

    Returns:
        The rows by repo, an empty list for each repo in `repos`.

    """
    by_repo: dict[str, list[Row]] = {repo: [] for repo in repos}
    for focus, sev, msg, src in sorted(results):
        repo, _, sym = str(focus).removeprefix(BASE).partition("/")
        by_repo.setdefault(repo, []).append(
            (sev.rsplit("#", 1)[-1], sym or "--", msg, src)
        )
    return by_repo


def demoted(
    rows: dict[str, list[Row]],
    baseline: list[str],
    sustain: list[str],
) -> dict[str, list[Finding]]:
    """nemik:W2357, W2514: each repo's findings, the baselined retros read as Info.

    The self-probe rule's baselined retros (the handoff baseline) and the sustain rule's (the
    sustain baseline). The demotion keys on each result's shape and focus, never its message, and
    only a baselined retro is demoted: a retro that is thin and not in the baseline keeps its
    Violation. A baselined retro of a surveyed repo that no longer breaks its rule is an Info line
    on that repo, so a baseline cannot hold a dead entry silently.

    Args:
        rows: The results by repo, each with its source shape.
        baseline: The retro ids baselined for the handoff self-probe rule.
        sustain: The retro ids baselined for the sustain rule (empty when there are none).

    Returns:
        The findings by repo.

    """
    thin = sustain
    by_repo = {
        repo: demote(demote_thin(found, set(thin)), set(baseline))
        for repo, found in rows.items()
    }
    every = [row for found in rows.values() for row in found]
    lapsed = [
        (ident, f"retro/{ident}/handoff", STALE_TEXT[0])
        for ident in stale(baseline, violators(every))
    ] + [
        (ident, f"retro/{ident}", STALE_TEXT[1])
        for ident in stale(thin, sustain_retros(every))
    ]
    for ident, focus, text in lapsed:
        repo = ident.partition(":")[0]
        if repo in by_repo:
            by_repo[repo].append(("Info", focus, f"{ident} {text}"))
    return by_repo


def probe_violators(root: Path) -> list[str]:
    """nemik:W2357: the retros whose handoff breaks the self-probe rule today, fleet-wide.

    tools/retro_handoff_baseline.py intersects the committed baseline with this, so the baseline
    can only shrink.

    Returns:
        The sorted retro ids (`gcalculus:R12`).

    """
    graphs, _, merged = _read_queues(root, "")
    _prove_root(root, merged, set(graphs))
    annotate(merged)
    _mark_unresolved(root, merged)
    rows = repo_rows(_identified(root, merged), list(graphs))
    return violators([row for found in rows.values() for row in found])


def _shacl_by_repo(
    root: Path, merged: Graph, graphs: dict[str, Graph | None]
) -> dict[str, list[Finding]]:
    """Validate the merged graph once and file each finding under its focus node's repo.

    nemik:W2357, W2514: the self-probe and sustain rules' results on baselined retros read as
    Info (demoted); a thin retro outside the sustain baseline keeps its Violation.

    Returns:
        the findings by repo, an empty list for each repo in `graphs`.

    """
    rows = repo_rows(_identified(root, merged), list(graphs))
    return demoted(rows, retro_baseline(), sustain_baseline())


def _cycle_findings(merged: Graph, by_repo: dict[str, list[Finding]]) -> None:
    """Warn on every card of a dependency cycle the operator cannot break (nemik:W331).

    The cause is fixed where it is written (usually an umbrella that lists its children under
    `enables` and is blocked_on them). nemik.critical classifies the cycles. nemik:W484
    (mtools:W1134's ring of three): name the ring in order, "a:W1 -> a:W2 -> a:W1", as the
    fleet's shared walker finds it, rather than as an unordered set of members.
    """
    cause = (
        "none of them can become ready (an umbrella listing its children under "
        "enables while blocked_on them is the usual cause)"
    )
    rings = [[ref(n) for n in ring] for ring in dependency_cycles(merged)]
    for members, operator_can_break in cycles(merged):
        if operator_can_break:
            continue
        for member in members:
            mrepo, _, msym = member.partition(":")
            ring = next(
                (r for r in rings if member in r and set(r) <= set(members)), None
            )
            if ring:
                at = ring.index(member)
                turn = [*ring[at:], *ring[:at], member]
                found = f"on a dependency cycle {' -> '.join(turn)}: {cause}"
            else:
                others = ", ".join(m for m in members if m != member) or "itself"
                found = f"on a dependency cycle with {others}: {cause}"
            by_repo.setdefault(mrepo, []).append(("Warning", msym, found))


def _owed_asks(merged: Graph) -> dict[str, list[str]]:
    """Group the open needs-you operator asks by the repo that holds them.

    Returns:
        the asks' refs by repo.

    """
    owed: dict[str, list[str]] = {}
    for ask in operator_asks(merged):
        if ask.category == "needs-you":
            owed.setdefault(ask.ref.partition(":")[0], []).append(ask.ref)
    return owed


def _saturation_findings(
    merged: Graph, by_repo: dict[str, list[Finding]], cap: int
) -> None:
    """Warn on a repo holding more needs-you asks than the declared cap (nemik:W348).

    It has made the operator its bottleneck (the doc's "paralyzed waiting on too many parallel
    operator answers"). One Warning on the repo, with the count and the oldest ask, so the remedy
    (batch, withdraw, share) is local.
    """
    remedy = (
        "the operator is this repo's bottleneck; batch them into one ask, withdraw those another "
        "path answers, or cite a shared ask (same ask as <repo>:W<n>)"
    )
    for orepo, refs in sorted(_owed_asks(merged).items()):
        if len(refs) <= cap:
            continue
        stamps = sorted(
            str(merged.value(URIRef(BASE + r.replace(":", "/")), DCTERMS.created) or "")
            for r in refs
        )
        oldest = next((s[:10] for s in stamps if s), "unknown")
        found = (
            f"{len(refs)} needs-you operator asks are open "
            f"(cap {cap}, oldest issued {oldest}): {remedy}"
        )
        by_repo.setdefault(orepo, []).append(("Warning", "--", found))


def _sla_findings(merged: Graph, by_repo: dict[str, list[Finding]], sla: int) -> None:
    """Warn the blocker's repo when a card has waited on it longer than `sla` ticks (nemik:W356).

    An inter-workstream SLA: a card blocked on another repo's open card for longer than the
    declared number of loop ticks is a Warning on the BLOCKER's card, since that repo can act.
    """
    for waiter, _, target in merged.triples((None, NEMIK.waitsFor, None)):
        wcite, tcite = ref(waiter), ref(target)
        wrepo, trepo = wcite.partition(":")[0], tcite.partition(":")[0]
        if wrepo == trepo or (target, OSLC_CM.state, None) not in merged:
            continue
        if (target, OSLC_CM.state, NEMIK.Done) in merged:
            continue
        if (waiter, OSLC_CM.state, NEMIK.Blocked) not in merged:
            continue
        # a blocker that itself waits on the operator cannot act; W348 counts that load instead
        if str(merged.value(target, NEMIK.blockedKind) or "") == "human":
            continue
        ticks = int(str(merged.value(waiter, NEMIK.ticksBlocked) or 0))
        if ticks <= sla:
            continue
        late = (
            f"has kept {wcite} waiting {ticks} loop ticks (SLA {sla}): answer it, re-scope "
            f"it, or tell {wrepo} why it waits"
        )
        by_repo.setdefault(trepo, []).append(("Warning", tcite.partition(":")[2], late))


def _rolling_findings(
    root: Path, merged: Graph, by_repo: dict[str, list[Finding]], percent: int
) -> None:
    """Warn a card waiting on a blocker that keeps landing (nemik:W1997).

    The landings document is `root/landings.json` (the export layout's, written hourly by luthen);
    without it nothing is known of any landing, so nothing is filed. The bound is the declared
    percentile of landings per card over that document, not a typed number.
    """
    path = root / "landings.json"
    if not path.exists():
        return
    try:
        _, rows = read_document(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    landed = landing_counts([(row.repo, row.card) for row in rows])
    limit = landing_bound(landed, percent)
    for waiter, _, target in merged.triples((None, NEMIK.waitsFor, None)):
        if (target, OSLC_CM.state, None) not in merged:
            continue
        if (target, OSLC_CM.state, NEMIK.Done) in merged:
            continue
        blocker = ref(target)
        if landed.get(blocker, 0) <= limit:
            continue
        wcite = ref(waiter)
        text = rolling_message(blocker, landed[blocker], limit, percent)
        by_repo.setdefault(wcite.partition(":")[0], []).append(
            ("Warning", wcite.partition(":")[2], text)
        )


def _add_notes(by_repo: dict[str, list[Finding]], notes: dict[str, str]) -> None:
    """File one repo-level Warning per repo whose note is given."""
    for repo, text in notes.items():
        by_repo.setdefault(repo, []).append(("Warning", "--", text))


def _add_rows(
    by_repo: dict[str, list[Finding]],
    severity: str,
    rows_by_repo: dict[str, list[tuple[str, str]]],
) -> None:
    """File each (card, text) row of a repo under `severity`."""
    for repo, rows in rows_by_repo.items():
        by_repo.setdefault(repo, []).extend((severity, sym, said) for sym, said in rows)


def _is_umbrella(prereqs: dict[Node, set[Node]], n: Node) -> bool:
    return len(prereqs.get(n, ())) >= UMBRELLA_PREREQS


def _open_leaves(prereqs: dict[Node, set[Node]], target: Node) -> set[str]:
    """Descend an umbrella to the open steps that are not themselves umbrellas.

    Only umbrellas are descended (their work IS their children); a single step that waits on
    something is still the step you wait for, so the descent stops at the first non-umbrella.

    Returns:
        the refs of the open leaf steps under `target`.

    """
    seen, todo, leaves = {target}, [target], set()
    while todo:
        for p in prereqs.get(todo.pop(), ()):
            if p in seen:
                continue
            seen.add(p)
            if _is_umbrella(prereqs, p):
                todo.append(p)
            else:
                leaves.add(ref(p))
    return leaves


def _leaf_hint(waiter: Node, target: Node, leaves: set[str]) -> str:
    """Say which open step a waiter should cite instead, with the exact re-point command.

    Returns:
        the hint text.

    """
    wrepo, wsym = ref(waiter).partition(":")[0], ref(waiter).partition(":")[2]
    pf = f"mikemol-paths-forward --state {wrepo}/.claude/paths-forward.json"
    if len(leaves) == 1:
        (leaf,) = leaves
        # `--update=W<n>`: the same argument to argparse, and never read as a "repo W<n>" cite
        return (
            f"waits on {ref(target)}, whose open step is {leaf}: "
            f"{pf} --update={wsym} --blocked-on {leaf}"
        )
    return (
        f"waits on {ref(target)}, whose open steps are {', '.join(sorted(leaves))}: "
        f"cite the one that unblocks you ({pf} --update={wsym} --blocked-on <one of them>)"
    )


def _umbrella_hints(merged: Graph, by_repo: dict[str, list[Finding]]) -> None:
    """Hand a card waiting on another repo's umbrella the leaves to cite (nemik:W405).

    A card waiting on another repo's card that has open prerequisites of its own (an umbrella,
    or a card a peer has since atomized) gets the leaves to cite instead, with the exact re-point
    command, so the fix is one command rather than a hand search (three hand re-points of
    nemik:W392 in one day, W870 -> W872 -> W878). Info only: it never changes the verdict.
    """
    open_nodes = {
        n
        for n in merged.subjects(OSLC_CM.state, None)
        if (n, OSLC_CM.state, NEMIK.Done) not in merged
    }
    prereqs: dict[Node, set[Node]] = {}
    for n in open_nodes:
        for s in successors(merged, n):
            if s in open_nodes and s != n:
                prereqs.setdefault(s, set()).add(n)
    for waiter, _, target in merged.triples((None, NEMIK.waitsFor, None)):
        if not _is_umbrella(prereqs, target) or waiter not in open_nodes:
            continue
        wrepo, trepo = ref(waiter).partition(":")[0], ref(target).partition(":")[0]
        if wrepo == trepo:
            continue
        leaves = _open_leaves(prereqs, target)
        if leaves:
            hint = _leaf_hint(waiter, target, leaves)
            by_repo.setdefault(wrepo, []).append(
                ("Info", ref(waiter).partition(":")[2], hint)
            )


def _letter_findings(
    root: Path, merged: Graph, by_repo: dict[str, list[Finding]]
) -> None:
    """Warn on a cited letter that does not exist (nemik:W279).

    A letter a waypoint cites as evidence must exist (moved to inbox/archive counts). The export
    layout carries no inbox, so a root without any inbox directory is not asked.
    """
    if not any(root.glob("*/inbox")):
        return
    for node, _, cited in merged.triples((None, NEMIK.letter, None)):
        repo, _, sym = str(node).removeprefix(BASE).partition("/")
        rel = str(cited)
        path = root / (rel if "/inbox/" in rel else f"{repo}/{rel}")
        archived = path.parent / "archive" / path.name
        if not (path.exists() or archived.exists()):
            missing = (
                f"cites the letter {rel}, which is not under the root: fix the path"
            )
            by_repo.setdefault(repo, []).append(("Warning", sym, missing))


def _fleet_checks(
    root: Path,
    merged: Graph,
    by_repo: dict[str, list[Finding]],
    repos: list[str],
    round_text: str = "",
) -> None:
    """Run the fleet checks that read the merged graph and add their findings to `by_repo`."""
    _no_fill_findings(round_text, merged, by_repo)
    _cycle_findings(merged, by_repo)
    weights_toml = files("nemik.data").joinpath("rank-weights.toml").read_text()
    _saturation_findings(
        merged,
        by_repo,
        _declared_int(weights_toml, "saturation", "needs_you_per_repo", 10),
    )
    # nemik:W685: a repo whose ready cards without a manifest passed the declared ratchet.
    add_manifest_warnings(merged, by_repo)
    add_repeat_warnings(merged, by_repo, repos)
    add_past_due_infos(merged, by_repo, int(time.time()))
    add_legacy_retro_infos(merged, by_repo)
    add_roll_warnings(root, merged, by_repo)
    add_ready_neither_infos(root, by_repo)
    _sla_findings(
        merged, by_repo, _declared_int(weights_toml, "sla", "cross_repo_ticks", 48)
    )
    # nemik:W2852: a ratchet impasse only another repo can clear (W2616).
    add_impasse_warnings(merged, by_repo, repos)
    _pace_gap_findings(root, by_repo)
    # nemik:W577: a loop that ticks idle with nothing workable is told to disarm or name its wait.
    _add_notes(by_repo, idle_notes(root, merged, repos, weights_toml))
    # nemik:W3163: a host:<row> citation nobody could hold against luthen's export.
    _unchecked_citations(root, merged, by_repo)
    _unread_references(merged, by_repo)
    # nemik:W1997: a card waiting on a blocker that keeps landing, from the landings document.
    _rolling_findings(
        root, merged, by_repo, _declared_int(weights_toml, "rolling", "percentile", 90)
    )
    # nemik:W1094: a live loop whose ledger has no recent tick line runs none of the practice.
    _add_notes(by_repo, stale_tick_notes(root, repos, time.time(), weights_toml))
    # nemik:W2211: working cards that carry no vector, which the gate's round check refuses.
    _add_rows(by_repo, "Warning", stalled_rows.unvectored(merged))
    # nemik:W608: the warrant debt may only fall: a repo above its ceiling is told to warrant.
    _add_notes(by_repo, warrantdebt.findings(merged, warrantdebt.baseline()))
    # nemik:W693: an enables edge whose target does not wait on its source (the operator's
    # data-integrity rule, 695f3e0a line 80516): the enables and blocked_on edges disagree.
    # Staged at Info, as ManifestShape was: the first run found 274 across the fleet, and a
    # Warning is not cosmetic, so it rises on a declared ratchet from that count, not before.
    _add_rows(by_repo, "Info", integrity_findings(merged))
    _umbrella_hints(merged, by_repo)
    _letter_findings(root, merged, by_repo)


def survey(
    root: Path,
    phases: dict[str, float] | None = None,
    *,
    check: bool = True,
    gate: str = "mark",
    round_text: str = "",
) -> Iterator[tuple[str, Graph | None, list[Finding]]]:
    """Yield (repo, graph, findings) per queue; graph is None when mtools refuses the file.

    Validation runs ONCE over the merged graph, so an `enables` edge into another workstream
    (`repo:W<n>`, legal since mtools 9236d5e) resolves against that workstream's waypoints.
    Each finding is attributed to the workstream of its focus node.

    nemik:W399: when `phases` is given, the CPU seconds of each phase (parse, annotate, shacl,
    fleet_checks) are written into it, so a caller can see which part of a rebuild dominates.

    nemik:W620: with `check` false the graphs are read and no finding is computed, which is most of
    the cost (SHACL and the fleet checks); for a caller that wants a family built from the graphs.

    nemik:W783: `gate` is "mark" to ask mikemol-commit which cards a commit stack names (a spawn,
    for the CLIs that run beside the committer) and anything else to skip it: nemik-serve never
    starts a process, so it passes "". Such a survey leaves out the stalled rule (nemik:W3135),
    which reads git and would call a card in the gate stalled.

    nemik:W3135: with `check` false nothing asks either, since only the findings and the page's
    stage read the marks. Each ask is one process a repo, 18 of them and about 10 s of waiting on
    2026-12-25, which every command that only reads the graphs paid.

    nemik:W2636: `round_text` is the round file's text; a repo whose working cards fill its round
    is warned, and "" warns nobody.

    Yields:
        One (repo, graph, findings) row per queue.

    """
    laps = Laps({} if phases is None else phases)
    fleet = Fleet(root, gate if check else "", laps)
    if check:
        judge(root, fleet, gate, round_text)
    yield from fleet.rows()


class Laps:
    """The CPU seconds of each phase of a survey, added up by name (nemik:W399)."""

    def __init__(self, phases: dict[str, float]) -> None:
        """Start the clock; the seconds are written into `phases`."""
        self.phases = phases
        self.mark = time.process_time()

    def lap(self, name: str) -> None:
        """Give the time since the last lap to the phase `name`."""
        now = time.process_time()
        self.phases[name] = self.phases.get(name, 0.0) + now - self.mark
        self.mark = now


class Fleet:
    """Every queue under a root, read once: each repo's graph, and all of them merged.

    nemik:W3381: a caller that needs one graph of the fleet takes `merged` from here. To merge the
    repos' graphs again cost 4 to 5 CPU-seconds of nemik-check's 46 on 2026-12-31.
    """

    def __init__(self, root: Path, gate: str, laps: Laps) -> None:
        """Read and annotate the queues; `gate` is "mark" or "" as survey takes it."""
        self.laps = laps
        self.graphs, self.refused, self.merged = _read_queues(root, gate)
        self.by_repo: dict[str, list[Finding]] = {}
        laps.lap("parse")
        annotate(self.merged)
        laps.lap("annotate")
        _mark_unresolved(root, self.merged)

    def rows(self) -> Iterator[tuple[str, Graph | None, list[Finding]]]:
        """Yield each queue as survey does, with no findings for a fleet that was not judged.

        Yields:
            One (repo, graph, findings) row per queue.

        """
        for repo, g, unread in unchecked(self.graphs, self.refused):
            yield repo, g, unread or sorted(self.by_repo.get(repo, []))

    def plain(self) -> Graph:
        """Merge the repos' own graphs, without what a survey derives, for `--dump`.

        Returns:
            A new graph.

        """
        out = bind(Graph())
        for g in self.graphs.values():
            if g is not None:
                out += g
        return self.with_reasons(out)

    def with_reasons(self, graph: Graph) -> Graph:
        """Say in `graph` why each queue that could not be read was not (nemik:W3206).

        Returns:
            The same graph.

        """
        for repo, why in self.refused.items():
            graph.add((workstream_uri(repo), NEMIK.queueUnreadable, Literal(why)))
        return graph


def judge(root: Path, fleet: Fleet, gate: str, round_text: str) -> None:
    """Find what is wrong in each queue of a fleet that was read, and keep it in `by_repo`."""
    graphs, merged = fleet.graphs, fleet.merged
    _prove_root(root, merged, set(graphs))
    fleet.by_repo = _shacl_by_repo(root, merged, graphs)
    fleet.laps.lap("shacl")
    _fleet_checks(root, merged, fleet.by_repo, list(graphs), round_text)
    if gate == "mark":
        # nemik:W616, W617: a working card that looks stalled, or whose progress is invisible. Only
        # in a graph that was marked: in any other, a card in the gate reads as stalled (W3135).
        late = stalled_rows.findings(root, merged, int(time.time()))
        _add_rows(fleet.by_repo, "Warning", late)
        # nemik:W3328: on the host alone too, as a pod has none of the programs' paths
        if root.resolve() == default_root().resolve():
            add_hook_findings(root, Path.home(), fleet.by_repo)
    fleet.laps.lap("fleet_checks")


def _declared_int(text: str, section: str, key: str, default: int) -> int:
    """Read one integer a TOML section declares.

    Returns:
        The declared integer, or `default` when the section or key is absent or not an integer.

    """
    parsed: object = loads_toml(text)
    value = table(table(parsed).get(section)).get(key, default)
    return value if isinstance(value, int) and not isinstance(value, bool) else default


def _git(cwd: Path, *argv: str) -> str | None:
    try:
        out = capture(["git", "-C", str(cwd), *argv])
    except OSError:
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def exported_commit(queue_dir: Path) -> tuple[str, str] | None:
    """Read `commit.json` beside an exported queue (nemik:W7): {"sha": str, "dirty": bool}.

    luthen's nemik_export.py writes this so the pod can report real provenance instead of a
    blanket `untracked-source` for every repo (the export tree has no .git of its own to read).
    Returns (state, sha) or None if the file is absent, unreadable, or malformed -- callers then
    fall back to the untracked-source reading.

    Returns:
        (state, sha), the state `uncommitted` when the file says dirty, else
        `committed`; None when the file is absent, unreadable or malformed.

    """
    try:
        parsed: object = json.loads((queue_dir / "commit.json").read_text())
        data = table(parsed)
        sha = str(data["sha"])
        return ("uncommitted" if data["dirty"] else "committed", sha)
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


def provenance(root: Path) -> list[str]:
    """State what this verdict rests on: nemik's own commit and each queue's committed state.

    One line per fact, prefixed `provenance:`, so a reader can grep them. A queue outside any git
    tree (luthen's export) reads `untracked-source`, unless the exporter also wrote `commit.json`
    beside it (nemik:W7), in which case the real state and sha are reported, suffixed `@<sha>`.

    Returns:
        The `provenance:` lines: nemik's own commit, then one per queue naming its state.

    """
    here = Path(__file__).resolve().parent
    sha = _git(here, "rev-parse", "--short=12", "HEAD")
    dirty = _git(here, "status", "--porcelain", "--", ".")
    lines = [f"provenance: nemik {sha or 'unknown'}{' +uncommitted' if dirty else ''}"]
    for repo, path in workstream_files(root, QUEUE):
        top = _git(path.parent, "rev-parse", "--show-toplevel")
        if top is None:
            exported = exported_commit(path.parent)
            state = f"{exported[0]}@{exported[1]}" if exported else "untracked-source"
        else:
            changed = _git(
                path.parent,
                "status",
                "--porcelain",
                "--",
                str(path),
                str(path.with_name(LEDGER)),
            )
            state = "uncommitted" if changed else "committed"
        lines.append(f"provenance: queue {repo} {state}")
    return lines


def _realizability(root: Path) -> int:
    """Print every live waypoint's realizability coordinate and residue (nemik:W247).

    Exit 0 when every waypoint is runtime-valid, 1 when any carries residue, 2 when a queue could
    not be judged (no pinned opa, an unreadable queue): not checked never reads as clean.

    Returns:
        0 when every waypoint is runtime-valid, 1 when any carries residue, 2 when a
        queue could not be judged.

    """
    now, residue, unjudged = utc_stamp(), 0, 0
    version = policy_version()
    # nemik:W236: the clock is the policy's input, so the verdicts below are a function of it;
    # say which.
    say(f"as_of {now}  policy {version[:12]}")
    for repo, path in workstream_files(root, QUEUE):
        try:
            found = verdicts(repo, path, root, now)
        except (OpaUnavailableError, UnreadableStateError) as exc:
            say(f"NOT JUDGED {repo}: {exc}")
            unjudged += 1
            continue
        # nemik:W234: the writer's persisted marks are read, not re-derived; a stale one is named.
        marks_path = path.parent / MARKS
        marks_text = (
            marks_path.read_text(encoding="utf-8") if marks_path.is_file() else ""
        )
        marks, unreadable = marks_from_text(marks_text)
        say(f"{repo}: {len(found)} waypoint(s), {unreadable} unreadable mark line(s)")
        # nemik:W1719: a mark whose as_of nemik cannot read reads stale; say so, not only stale.
        unread_as_of = bad_instants(marks)
        if unread_as_of:
            say(
                f"{repo}: {unread_as_of} mark(s) with an as_of that is not a UTC instant"
            )
        for verdict in found:
            residue += not runtime_valid(verdict)
            symbol = str(verdict.get("ref")).rsplit(":", 1)[-1]
            source = mark_source(marks, symbol, now, version)
            for line in realize_rows(verdict, source):
                say(f"  {line}")
    return 2 if unjudged else int(residue > 0)


def apply_fold(
    root: Path,
    scope: tuple[str | None, int | None] = (None, None),
    *,
    today: date | None = None,
    writer: str | None = None,
    env: dict[str, str] | None = None,
) -> list[str]:
    """nemik:W301 (substrate): run what `--fold` prints, so the act does not stall at the plan.

    Each live orphan gets its `--add` through this venv's mikemol-paths-forward (the one writer of a
    queue; `writer` and `env` override it, for a sandbox), and each stale one is moved into its
    inbox's `archive/`. Idempotent: a letter a waypoint now cites is no longer an orphan, so a
    second run finds nothing. It lives here and not in nemik.letters (nemik:W1300) because it
    spawns the writer and moves files, which the pure side must not.

    Returns:
        one line per letter: the symbol minted, mtools' refusal, or the archive move.

    """
    repo, older_than = scope
    writer = writer or str(Path(sys.executable).parent / "mikemol-paths-forward")
    cutoff = NO_CUTOFF if older_than is None else older_than
    live, stale = split_orphans(root, repo or "", cutoff, today or current_day())
    done: list[str] = []
    for owner, path in live:
        state = root / owner / ".claude" / "paths-forward.json"
        cmd = [writer, "--state", str(state), "--add", fold_title(path)[:140]]
        run = capture([*cmd, "--caused-by", f"inbox/{path.name}"], env=env)
        done.append(f"{owner}: {(run.stdout or run.stderr).strip()}")
    for owner, path in stale:
        (path.parent / "archive").mkdir(exist_ok=True)
        path.rename(path.parent / "archive" / path.name)
        done.append(f"{owner}: archived {path.name}")
    return done


PERMISSION_BITS = 0o7777  # the mode bits of st_mode, without the file type


def copy_letter(src: Path, dst: Path) -> None:
    """Copy a letter's bytes, permission bits and times, as shutil.copy2 does for a file.

    nemik:W2164 (codon paydown): shutil is a Codon wall and this was its one use in check.py.
    The copy is ATOMIC, which copy2 is not: the bytes go to a sibling name in dst's directory, get
    their mode and times, and os.replace puts the whole file onto dst, so a crash midway leaves the
    older dst (or none) and never a truncated letter. A temp file left by a failure is removed.
    Extended attributes and file flags, which copy2's copystat also copies, are not carried: a
    letter has neither.
    """
    stat = src.stat()
    part = dst.with_name(f".{dst.name}.{os.getpid()}.part")
    try:
        part.write_bytes(src.read_bytes())
        part.chmod(stat.st_mode & PERMISSION_BITS)
        os.utime(part, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        part.replace(dst)
    finally:
        if part.exists():
            part.unlink()


def letters_report(
    root: Path,
    workstreams: set[str],
    *,
    fold: bool = False,
    scope: tuple[str | None, int | None] = (None, None),
    apply: bool = False,
) -> tuple[list[str], int]:
    """Printable lines and the exit code of `nemik-check --letters`: 0 clean, 5 when misdelivered.

    The reading is nemik.letters.report; with `fold` and `apply` the copies of misdelivered
    letters are made FIRST (nemik:W310), so the verdict and the exit code are the after state, and
    the fold is carried out (apply_fold) instead of listed.

    Returns:
        The lines to print and the exit code.

    """
    repo, older_than = scope
    cutoff = NO_CUTOFF if older_than is None else older_than
    if not (fold and apply):
        return report(root, workstreams, FOLD if fold else PLAIN, repo or "", cutoff)
    delivery: list[str] = []
    for src, dst in redeliveries(root, workstreams, repo or ""):
        copy_letter(src, dst)
        delivery.append(f"delivered {dst}")
    lines, code = report(root, workstreams, APPLY, repo or "", cutoff)
    return lines + delivery + apply_fold(root, scope), code


def committed_verdict(root: Path, named: set[str]) -> int:
    """Print the queue provenance lines and say whether a named repo's queue is not committed.

    Args:
        root: The directory holding the repos.
        named: The repos to hold to the verdict; none named means every repo.

    Returns:
        4 when any named repo is read from an uncommitted or untracked queue, otherwise 0.

    """
    lines = provenance(root)
    sys.stdout.write("".join(f"{line}\n" for line in lines))
    stale = [
        line
        for line in lines
        if line.startswith("provenance: queue ")
        and line.split()[3].split("@")[0] != "committed"
        and (not named or line.split()[2] in named)
    ]
    return 4 if stale else 0


def integrity_text(whole: Graph, root: Path, only: str | None = None) -> str:
    """nemik:W796: the integrity findings per repo with the fixes as commands, applying nothing.

    The one wording: nemik-check --integrity prints it and nemik-serve serves it, from the merged
    graph each already holds.

    Args:
        whole: The merged queue graph.
        root: The directory holding the repos.
        only: A repo to report on; None reports every repo. Each repo's session works its own.

    Returns:
        The report's text.

    """
    out: list[str] = []
    for repo, said in sorted(integrity_commands(whole, root).items()):
        if only is None or only == repo:
            out.extend(
                [
                    f"{repo}: {len(said) // 3} finding(s)\n",
                    "".join(f"{line}\n" for line in said),
                ]
            )
    return "".join(out)


def integrity_report(root: Path, only: str | None = None) -> int:
    """Print the integrity findings per repo with the fixes as commands, and apply nothing.

    Args:
        root: The directory holding the repos.
        only: A repo to report on; None reports every repo. Each repo's session works its own.

    Returns:
        0.

    """
    whole = bind(Graph())
    for _, g, _ in survey(root, check=False):
        if g is not None:
            whole += g
    sys.stdout.write(integrity_text(whole, root, only))
    return 0


DIGEST_FILE = "fleet-survey.json"
WARNINGS_FILE = "fleet-warnings.json"  # nemik:W2511: each repo's warning rows
CODE_SUFFIXES = frozenset({".py", ".ttl", ".toml", ".json"})
# what a survey reads outside the queues, by path: the root's loop prompt (idle.prompt_lag), and in
# each repo the loop prompt it last acknowledged and the pyproject nemik.adoption reads. The
# host-apply export is a part of its own (_host_key)
ROOT_READS = (".claude/loop-prompt.md",)
REPO_READS = (".git/mtools/loop-prompt.seen", "pyproject.toml", hookread.SETTINGS)
# nemik:W3328: and in the home the user-level hooks, and which tools are installed
HOME_READS = (hookread.SETTINGS, f"{hookread.INSTALL}/{hookread.MANIFEST}")
# seconds: findings about "how long ago" change with the clock, in these steps
CLOCK_BUCKET = 600


def _content_of(path: Path) -> bytes:
    """Read a file's bytes for a cache key; a file that is absent or unreadable is empty.

    Returns:
        The bytes, or nothing.

    """
    try:
        return path.read_bytes()
    except OSError:
        return b""


def survey_inputs(root: Path, *, digest: bool, round_text: str = "") -> list[bytes]:
    """Name what a fleet survey's answer rests on (nemik:W763, W765).

    The answer is a function of nemik's own code and data, each queue file and its ledger, the
    commits the history checks read, the files the survey reads outside the queues (ROOT_READS,
    REPO_READS, each repo's other pyproject.toml), the names in each inbox, and the clock; each is
    a part here, by content. A file that cannot be read counts as empty, so a vanished file changes
    the key. The clock is named by its bucket: some findings (a stalled card, an old ready card, an
    idle run, the prompt's age) are functions of the time, so no content can name them.

    Returns:
        The parts, for cachestore.content_key.

    """
    here = Path(__file__).resolve().parent
    parts = [b"digest" if digest else b"full", round_text.encode(), _host_key(root)]
    parts.extend(
        path.read_bytes()
        for path in sorted(here.rglob("*"))
        if path.suffix in CODE_SUFFIXES and path.is_file()
    )
    outside = [_pace_path(), *(root / name for name in ROOT_READS)]
    # nemik:W3328: a repo's committed hooks are a part by its HEAD, below
    outside.extend(Path.home() / name for name in HOME_READS)
    for repo, state in workstream_files(root, QUEUE):
        parts.append(repo.encode())
        parts.extend(_content_of(kept) for kept in (state, state.with_name(LEDGER)))
        parts.append((_git(state.parent, "rev-parse", "HEAD") or "").encode())
        repo_dir = state.parent.parent
        outside.extend(repo_dir / name for name in REPO_READS)
        outside.extend(repo_dir.glob("*/pyproject.toml"))
    parts.extend(_content_of(path) for path in sorted(set(outside)))
    inboxes = sorted(str(p.relative_to(root)) for p in root.glob("*/inbox/**/*"))
    clock = str(int(time.time()) // CLOCK_BUCKET)
    parts.extend([("\n".join(inboxes)).encode(), clock.encode()])
    return parts


def finding_lines(
    repo: str, findings: list[Finding], *, digest: bool
) -> tuple[list[str], int]:
    """Word one repo's survey result as print-ready lines (nemik:W784).

    The one wording of the survey: nemik-check prints it and nemik-serve serves it, from the
    findings each already holds. A repo whose queue could not be read carries one finding of
    severity Unreadable.

    Returns:
        (lines, 1 when the repo violates or is unreadable, else 0).

    """
    if findings and findings[0][0] == "Unreadable":
        return [f"UNREADABLE {repo}: {findings[0][2]}"], 1
    violates = any(sev == "Violation" for sev, _, _ in findings)
    lines = [f"{'VIOLATES  ' if violates else 'OK        '}{repo}"]
    lines.extend(
        f"  {sev:9} {focus:6} {msg}"
        for sev, focus, msg in (collapse(findings) if digest else findings)
    )
    return lines, int(violates)


def survey_lines(
    root: Path, *, digest: bool, round_text: str = ""
) -> tuple[list[str], int, Graph]:
    """Run the fleet survey and print-ready lines for it.

    Returns:
        (lines, how many queues violate or are unreadable, the merged graph the survey judged, with
        what it derived). In the graph the workstream of a queue that could not be read says why
        (nemik:W3206).

    """
    fleet = judged_fleet(root, round_text)
    lines, failed = fleet_lines(fleet, digest=digest)
    return lines, failed, fleet.with_reasons(fleet.merged)


def judged_fleet(root: Path, round_text: str) -> Fleet:
    """Read the fleet and judge it, with the cards in a commit gate marked.

    Returns:
        The fleet with its findings.

    """
    fleet = Fleet(root, "mark", Laps({}))
    judge(root, fleet, "mark", round_text)
    return fleet


def fleet_lines(fleet: Fleet, *, digest: bool) -> tuple[list[str], int]:
    """Word a judged fleet's findings, repo by repo.

    Returns:
        (lines, how many queues violate or are unreadable).

    """
    lines: list[str] = []
    failed = 0
    for repo, _, findings in fleet.rows():
        said, bad = finding_lines(repo, findings, digest=digest)
        lines.extend(said)
        failed += bad
    return lines, failed


def cached_survey(
    root: Path, *, digest: bool, round_text: str = ""
) -> tuple[list[str], int, dict[str, object]]:
    """Answer the fleet survey from the last run when none of its inputs changed (nemik:W763).

    Only the real fleet root is kept, as survey does for its caches. The answer is held with the
    content key of survey_inputs, which names every input of the survey (nemik:W765): a hit needs
    the same key, so freshness comes from content and the clock's bucket, not from an age check.
    The hook that runs this on every prompt then costs a hash.

    Returns:
        (lines, failed) as survey_lines gives them, and the chains of the same graph (nemik:W3206).
        Those take a second beside a survey, so they are always read, and kept with the answer.

    """
    if root.resolve() != default_root().resolve():
        lines, failed, merged = survey_lines(root, digest=digest, round_text=round_text)
        return lines, failed, chain_reading(merged)
    key = cachestore.content_key(
        survey_inputs(root, digest=digest, round_text=round_text)
    )
    path = cachestore.user_dir() / DIGEST_FILE
    try:
        held: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = None
    doc = table(held)
    if doc.get("key") == key:
        said, bad, read = doc.get("lines"), doc.get("failed"), table(doc.get("chains"))
        if isinstance(said, list) and isinstance(bad, int) and read:
            return [str(line) for line in said], bad, read
    lines, failed, merged = survey_lines(root, digest=digest, round_text=round_text)
    chains = chain_reading(merged)
    payload: dict[str, object] = {
        "key": key,
        "lines": lines,
        "failed": failed,
        "chains": chains,
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write_whole(str(path), json.dumps(payload))
    except OSError:
        return lines, failed, chains
    return lines, failed, chains


def warning_rows(root: Path) -> dict[str, tuple[list[str], int]]:
    """Give each repo's Warning, Violation and Unreadable rows, as the survey words them.

    Args:
        root: The directory holding the repos.

    Returns:
        repo -> (its print-ready rows, how many of them violate or are unreadable).

    """
    rows: dict[str, tuple[list[str], int]] = {}
    for name, _, findings in survey(root):
        kept = [f for f in findings if f[0] in {"Warning", "Violation", "Unreadable"}]
        lines, bad = finding_lines(name, kept, digest=False)
        rows[name] = (lines, bad)
    return rows


def cached_warning_rows(root: Path) -> dict[str, tuple[list[str], int]]:
    """Answer warning_rows from the last run when none of the survey's inputs changed (nemik:W2511).

    `--repo X --warnings` took 328 CPU-s because it ran the whole fleet survey to print one repo's
    rows (--repo scoped the output, not the work), and its caller, the SessionStart hook, has a 60 s
    wall budget. The rows of every repo are held under the content key of survey_inputs, as
    cached_survey holds the full survey, so an unchanged fleet costs a hash. Only the real fleet
    root is kept. This is the fleet-keyed step; a per-queue key that follows each repo's own cone is
    the card's next.

    Returns:
        warning_rows' answer, from the cache when the key matches.

    """
    if root.resolve() != default_root().resolve():
        return warning_rows(root)
    key = cachestore.content_key(survey_inputs(root, digest=False))
    path = cachestore.user_dir() / WARNINGS_FILE
    try:
        held: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        held = None
    doc = table(held)
    repos = table(doc.get("repos"))
    if doc.get("key") == key and repos:
        out: dict[str, tuple[list[str], int]] = {}
        for name, entry in repos.items():
            body = table(entry)
            said, bad = body.get("lines"), body.get("bad")
            if not isinstance(said, list) or not isinstance(bad, int):
                break
            out[name] = ([str(line) for line in said], bad)
        else:
            return out
    rows = warning_rows(root)
    kept = {name: {"lines": lines, "bad": bad} for name, (lines, bad) in rows.items()}
    payload: dict[str, object] = {"key": key, "repos": kept}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{WARNINGS_FILE}.{os.getpid()}")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        return rows
    return rows


def summary_line(found: list[str], failed: int) -> str:
    """Word the one line a reader parses to learn why the exit code is what it is (nemik:W1031).

    Args:
        found: The survey's print-ready lines, before any `--since` filtering.
        failed: How many queues violate or are unreadable.

    Returns:
        `NEMIK-CHECK exit=N violating=V unreadable=U`: N is 1 when failed is above zero, else 0; V
        counts the VIOLATES lines and U the UNREADABLE ones, so a nonzero exit names its cause.

    """
    violating = sum(1 for line in found if line.startswith("VIOLATES "))
    unreadable = sum(1 for line in found if line.startswith("UNREADABLE "))
    return (
        f"NEMIK-CHECK exit={1 if failed else 0} "
        f"violating={violating} unreadable={unreadable}"
    )


class Options(argparse.Namespace):
    """The parsed command line of nemik-check, typed so no read of it is an Any (nemik:W1187)."""

    root: Path
    dump: Path | None
    realizability: bool
    committed: list[str] | None
    letters: bool
    fold: bool
    repo: str | None
    older_than: int | None
    apply: bool
    report: str | None
    round_file: Path | None
    digest: bool
    since: str | None
    critical_out: list[Path]


def write_chains(path: Path, read: dict[str, object], as_of: str) -> None:
    """Write the chains of a survey to a file, whole or not at all (nemik:W3206).

    Args:
        path: The file; its directory exists.
        read: What nemik.critical.chain_reading gave.
        as_of: When the run that writes it began to read the queues.

    """
    doc: dict[str, object] = {"version": 1, "as_of": as_of}
    doc.update(read)
    write_whole(str(path), json.dumps(doc))


def answer_survey(args: Options, round_text: str) -> int:
    """Print the provenance and the fleet survey, and give the failure count (nemik:W763, W766).

    An unchanged fleet answers from the last run; `--dump` needs the merged graph, so it always
    surveys. With `--since`, only what changed since the digest saved in that file is printed, then
    a count of the rest (the file is kept current, one per reader).

    Args:
        args: The command line.
        round_text: What the round file holds, "" with none.

    Returns:
        How many queues violate or are unreadable; main turns it into the exit code.

    """
    as_of = utc_stamp()
    digest = args.digest
    lines = list(provenance(args.root))
    if args.dump:
        fleet = judged_fleet(args.root, round_text)
        found, failed = fleet_lines(fleet, digest=digest)
        merged = fleet.plain()
        merged.serialize(destination=args.dump, format="turtle")
        chains = chain_reading(merged) if args.critical_out else {}
    else:
        found, failed, chains = cached_survey(
            args.root, digest=digest, round_text=round_text
        )
    for path in args.critical_out:
        write_chains(path, chains, as_of)
    lines.extend(found)
    if args.since:
        lines = unseen(lines, Path(args.since))
    for line in lines:
        say(line)
    sys.stdout.write(summary_line(found, failed) + "\n")
    return failed


def floorasks_main(argv: list[str] | None = None) -> None:
    """Report the floor asks that point at nothing.

    Raises:
        SystemExit: always; 1 when an ask does not resolve, else 0.

    """
    ap = argparse.ArgumentParser(
        description="Witness that summit floor asks point at live waypoints (nemik:W42)."
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=default_root(),
        help="~/github, or the export layout root",
    )
    ap.add_argument("--floor", type=Path, help="default: <root>/summit/floor")
    args = ap.parse_args(argv)
    root: Path = args.root
    given: Path | None = args.floor
    floor = given or root / "summit" / "floor"
    n = len(floor_asks(floor))
    bad = unresolved(root, floor)
    for key, ptr, why in bad:
        say(f"floor-asks: {key}: {ptr}: {why}")
    say(f"floor-asks: {n - len(bad)} of {n} waypoint pointers resolve")
    raise SystemExit(1 if bad else 0)


def critical_main(argv: list[str] | None = None, g: Graph | None = None) -> None:
    """nemik-critical: the longest chain of open work across the fleet, and what has slack."""
    args = critical_args(argv, default_root())
    if g is None:
        g = Graph()
        for _, qg, _ in survey(args.root, check=False):
            if qg is not None:
                g += qg
    critical_report(g, args)


def raised_at(error: BaseException) -> str:
    """Name the line that raised an error.

    Args:
        error: One that was caught.

    Returns:
        `<file>.py:<line>` of the last frame, or `no line` for an error that was never raised.

    """
    place = "no line"
    step = error.__traceback__
    while step is not None:
        place = f"{Path(step.tb_frame.f_code.co_filename).name}:{step.tb_lineno}"
        step = step.tb_next
    return place


def not_judged(why: str) -> int:
    """Say on stdout and on stderr why nothing was judged (nemik:W3275).

    luthen's parser reads the line on stdout (nemik:W1031). mtools' refresh keeps only the last
    lines of stderr, so with stdout alone each session's prompt said `exited 3` and no reason.

    Args:
        why: The reason; a break in it is written as a space, so that it stays one line.

    Returns:
        The exit code of a run that judged nothing, 3.

    """
    line = f"NEMIK-CHECK error: {' '.join(why.split())}\n"
    sys.stdout.write(line)
    sys.stderr.write(line)
    return 3


def main(argv: list[str] | None = None) -> None:
    """Survey every queue under --root and print its findings, or run one of the modes.

    --realizability, --letters, --committed and --report each print their own report and exit with
    its code. With none of them the survey runs and the process exits 0 when no queue fails, 1 when
    one does, and 3 when the survey crashed, with the cause named (not_judged).

    Args:
        argv: The command line; None reads sys.argv.

    """
    ap = argparse.ArgumentParser(
        prog="nemik-check", description=(__doc__ or "").splitlines()[0]
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=default_root(),
        help="~/github, or the export layout root",
    )
    ap.add_argument("--dump", type=Path, help="write the merged graph as Turtle")
    ap.add_argument(
        "--realizability",
        action="store_true",
        help="print each live waypoint's realizability coordinate and residue ledger "
        "(mtools' policy under the pinned opa); exit 2 when a queue could not be judged",
    )
    ap.add_argument(
        "--committed",
        nargs="*",
        metavar="REPO",
        help="print the queue provenance lines and exit 4 when any named repo (none named: every "
        "repo) is read from an uncommitted or untracked queue: a claim about a peer reaches only "
        "as far as its last commit (nemik:W272, gcalculus:W224). Validates nothing.",
    )
    ap.add_argument(
        "--letters",
        action="store_true",
        help="check every letter under <repo>/inbox is addressed to that repo (its first line "
        "`from → to:`); exit 5 when one is misdelivered. Reads the receiving side only; validates "
        "nothing else (nemik:W271, gcalculus:W224)",
    )
    ap.add_argument(
        "--fold",
        action="store_true",
        help="with --letters: also list, as --add commands, every letter no waypoint of its repo "
        "cites (a letter is a waypoint's evidence in file form; nemik:W277). Applies nothing.",
    )
    ap.add_argument(
        "--repo",
        metavar="REPO",
        help="with --letters --fold, or --integrity: only this repo's inbox or findings (each repo "
        "works its own; "
        "nemik:W282)",
    )
    ap.add_argument(
        "--older-than",
        type=int,
        metavar="DAYS",
        help="with --letters --fold: an uncited letter whose file name is dated more than DAYS "
        "days ago is stale (listed as an archive `mv`), not live",
    )
    ap.add_argument(
        "--apply",
        action="store_true",
        help="with --letters --fold: carry out the plan: mint each live letter's waypoint through "
        "mikemol-paths-forward and move each stale letter into its inbox's archive/ (nemik:W301)",
    )
    ap.add_argument(
        "--integrity",
        dest="report",
        action="store_const",
        const="integrity",
        help="dry run: for each enables edge that leaves the subtree its card waits behind "
        "(nemik:W693), print the count per repo and the two fixes as commands, drop the edge or "
        "add the blocked_on; applies nothing. Each repo's session chooses",
    )
    ap.add_argument(
        "--unmanifested",
        dest="report",
        action="store_const",
        const="unmanifested",
        help="print the manifest ratchet as it should stand now (nemik:W685): each repo's ready "
        "cards with no manifest, never above what rank-weights.toml [manifest_ratchet] "
        "declares; applies nothing, the table is lowered by writing this output there",
    )
    ap.add_argument(
        "--ready-neither",
        dest="report",
        action="store_const",
        const="ready-neither",
        help="list the ready cards untouched for longer than 9 in 10 finished small cards took "
        "(nemik:W489), the bound learned from every queue; --repo REPO limits it to one repo",
    )
    ap.add_argument(
        "--legacy-retros",
        dest="report",
        action="store_const",
        const="legacy-retros",
        help="print the findings of the retros of November 2026's form, which the writer's "
        "--retros names by id alone and no shape judges (nemik:W2491); --repo REPO limits it",
    )
    ap.add_argument(
        "--warnings",
        dest="report",
        action="store_const",
        const="warnings",
        help="print only the Warning, Violation and Unreadable rows (nemik:W898); --repo REPO "
        "limits it to one repo, so its tick-open reads its own rows, not the fleet's",
    )
    ap.add_argument(
        "--digest",
        action="store_true",
        help="print each Info message several cards share once, with the count (the "
        "per-prompt hook digest, nemik:W641); Warnings and Violations stay in full. "
        "Without it, one row per card",
    )
    ap.add_argument(
        "--since",
        metavar="FILE",
        help="print only what changed since the digest saved in FILE, then a count of the "
        "unchanged lines, and save this digest there; one file per reader (nemik:W766)",
    )
    ap.add_argument(
        "--round-file",
        type=Path,
        metavar="PATH",
        help="the round file nemik-rank wrote; a repo whose working cards meet or exceed its "
        "round's width is warned (nemik:W2636). Without it, no such warning",
    )
    ap.add_argument(
        "--critical-out",
        type=Path,
        action="append",
        default=list[Path](),
        metavar="FILE",
        help="with the survey, also write each repo's critical chain to FILE as JSON, whole or not "
        "at all (nemik:W3206): version, as_of (when this run began to read), repos and cycles. A "
        "repo has length, chain (every card of slack 0), outside (the open cards of other repos "
        "that the chain's first cards wait for) and ready: [cite, slack] pairs, least slack first, "
        "then lowest rank, then cite. Slack is how many cards longer the card's own path could "
        "grow before the repo's chain does: 0 is on the critical chain, 1 or 2 is near it. TWO "
        "TRAPS: a chain counts its own repo's cards only, so its first card may wait on another "
        "repo, the operator or a condition, and only the first of these is in outside; and a cycle "
        "([cards, true when the operator can break it]) never clears by working one of its cards. "
        "A queue that could not be read has only unreadable, the reason; a repo with no entry has "
        "no queue under the root",
    )
    args = ap.parse_args(argv, namespace=Options())
    if args.realizability:
        sys.exit(_realizability(args.root))
    if args.letters:
        said, code = letters_report(
            args.root,
            {repo for repo, _ in workstream_files(args.root, QUEUE)},
            fold=args.fold,
            scope=(args.repo, args.older_than),
            apply=args.apply,
        )
        say("\n".join(said))
        sys.exit(code)
    if args.committed is not None:
        sys.exit(committed_verdict(args.root, set(args.committed)))
    if not workstream_files(args.root, QUEUE):
        # nemik:W3271: no queue is no verdict. It passed as clean, and a hook started in a worktree
        # kept that for the fleet's result. The view and the gauges read an empty root as they did.
        why = f"{args.root} holds no workstream's queue, so nothing is judged"
        sys.exit(not_judged(why))
    dry = report_mode(args.report, args.root, args.repo)
    if dry is not None:
        sys.exit(dry)

    try:
        drawn = args.round_file.read_text(encoding="utf-8") if args.round_file else ""
        failed = answer_survey(args, drawn)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
        # nemik:W1031: a crash is a cause too
        why = f"{type(error).__name__}: {error} (at {raised_at(error)})"
        sys.exit(not_judged(why))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
