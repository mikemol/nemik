# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik-hostroot: write luthen's host-root frontier as one JSON document (nemik:W779, W461).

The stream (VictoriaLogs, stream host_root_frontier, luthen-observability:W1468) is reachable only
from the host: nemik's pod has no luthen checkout. This runs on the host, reads the newest row of
each resource, and writes {as_of, rows} to a file that nemik-serve reads with a freshness check
(nemik:W780), as it reads luthen-series.json.

With --landings it writes the commit landings instead (nemik:W751): mikemol-commit's records
(service mikemol-commit) as nemik.landings reads them, to landings.json beside the other file.

With --log-activities it writes the wait activities nemik's own log records carry (nemik:W948,
docs/federation-log.md): service nemik-waits, read by nemik.logactivities, to log-activities.json
as one flat JSON object per line (a header, then an activity per line) for the outbox. The
server never spawns, so the log is read here, on the host.

With --landing-cost it writes no file: it prints what each repo's next landing is forecast to cost
(nemik:W2360, nemik.costseries), as Prometheus text for the host's relay. It is here and not in
nemik-metrics, since the metrics store is read here already.

With --cleared-alerts REPO it writes no file either: it prints a retro stub for each alert of the
repo that fired and cleared, and that no retro in its queue quotes (nemik:W984, nemik.retrostub).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from nemik._typing import TYPE_CHECKING
from nemik.clock import epoch_seconds, utc_stamp
from nemik.commitmentpace import LANDED, RATCHET_FAMILY
from nemik.costseries import cost_lines
from nemik.endpoint import EXPORT_SINCE, vlogs_lines, vm_export, vm_series
from nemik.flags import command_line, parse_flags
from nemik.gatecost import SERIES as COST_SERIES
from nemik.hostroot import HostRow, latest, records
from nemik.landings import document as landings_document
from nemik.landings import records as landings_records
from nemik.logactivities import activities, repos
from nemik.pacerun import (
    NO_TOMBSTONES,
    Tombstones,
    floors_of,
    pace_contradictions,
    pace_document_floored,
    rename_faults,
    tombstones_of,
    with_memory,
)
from nemik.pacewiden import (
    fleet_selector,
    known_from,
    short_by_repo,
    strays,
    widened_selector,
)
from nemik.queuefiles import QUEUE, workstream_files
from nemik.ratchetpace import WINDOW
from nemik.retrostub import alert_stub, clearings
from nemik.say import say, warn, write_whole

if TYPE_CHECKING:
    from collections.abc import Callable


def cleared_alerts(repo: str, root: Path, stamp: str) -> int:
    """Print a retro stub for each episode of a repo's alerts that has cleared (nemik:W984).

    An alert names its owner by the label repo or peer. One of severity info is left out: it is a
    note of practice, as a watchdog that is not armed, and no incident. An episode whose trigger
    stands in the repo's queue has its retro already and is left out too.

    Args:
        repo: The repo, by its directory's name.
        root: The directory holding the repos, luthen-observability's checkout among them.
        stamp: The time now, as utc_stamp gives it.

    Returns:
        0 when read, with a line that says so when there is none; 1, with nothing printed, when
        the repo has no queue here or the store cannot be read.

    """
    now = epoch_seconds(stamp)
    paths = [path for name, path in workstream_files(root, QUEUE) if name == repo]
    if not paths:
        warn(f"nemik-hostroot: no queue of a repo named {repo} under {root}")
        return 1
    try:
        queue = paths[0].read_text(encoding="utf-8")
        found = [
            vm_export(
                f'ALERTS{{alertstate="firing",severity!="info",{label}="{repo}"}}', root
            )
            for label in ("repo", "peer")
        ]
    except OSError as error:
        warn(f"nemik-hostroot: the alerts of {repo} are not read: {error}")
        return 1
    stubs = [alert_stub(episode, "") for episode in clearings("\n".join(found), now)]
    owed = [stub for stub in stubs if stub.trigger not in queue]
    done = len(stubs) - len(owed)
    say(
        f"{repo}: {len(owed)} cleared alerts with no retro, {done} with one, "
        f"in the last {EXPORT_SINCE}"
    )
    for stub in owed:
        say(f"RETRO STUB {stub.at} {stub.subject}")
        say(f"  trigger: {stub.trigger}")
        say(f"  precommit: {stub.precommit}")
    return 0


def landing_cost(root: Path) -> int:
    """Print the landing forecast of each repo, from the metrics store (nemik:W2360).

    Args:
        root: The directory holding the luthen-observability checkout, which names the store.

    Returns:
        0 when printed; 1, with nothing printed, when the store cannot be reached or holds no
        cost: an unread cost is not a cost of zero.

    """
    clock = f'{{__name__="{RATCHET_FAMILY}",stage="{LANDED}"}}'
    try:
        landed = vm_export(clock, root)
        spent = vm_export(f'{{__name__="{COST_SERIES}"}}', root)
    except OSError as error:
        warn(f"nemik-hostroot: the landing costs are not read: {error}")
        return 1
    lines = cost_lines(landed, spent)
    if not lines:
        warn("nemik-hostroot: the store holds no cost of any repo's runs")
        return 1
    say("\n".join(lines))
    return 0


QUERY = "stream:host_root_frontier"
LANDINGS_QUERY = "service.name:mikemol-commit"
LOG_QUERY = "service.name:nemik-waits"
# one record per landing, so a few thousand reach back days; the series wants the recent ones
LANDINGS_LIMIT = 2000
LOG_LIMIT = 2000
CACHE = Path.home() / ".cache" / "nemik"
DEFAULT_OUT = CACHE / "host-root.json"
LANDINGS_OUT = CACHE / "landings.json"
LOG_OUT = CACHE / "log-activities.json"
PACE_OUT = CACHE / "ratchet-pace.json"
# nemik's own copy of the last pace file written, which the requirement reads back as its prior:
# the export beside luthen's egress gate can be deleted by it (nemik:W1126, W1119), and a cache
# directory is deletable by definition, so this is XDG state (github-8f, 2026-10-26)
PRIOR_DIR = Path.home() / ".local" / "state" / "nemik" / "ratchet-priors"
RATCHET_SELECTOR = '{__name__="mikemol.ratchet.value"}'
# the required fall nemik publishes per ratchet; its highest sample is a floor no file loss can take
REQUIRED_SELECTOR = '{__name__="nemik_ratchet_fall_required"}'
# the tombstones mtools writes for a retired ratchet (mtools:W1964): 1 on every run while listed
RETIRED_SELECTOR = '{__name__="mikemol.ratchet.retired"}'
# nemik:W1197: what the pace file's header says when the install records no commit. luthen's egress
# gate (luthen-observability:W1711) accepts a 40-hex lower-case sha or exactly this word, and
# removes the file for anything else, so a short, upper-case or guessed value is never written.
UNKNOWN_BUILD = "unknown"
SHA_LENGTH = 40
HEX_DIGITS = frozenset("0123456789abcdef")
SITE = Path(__file__).parent.parent  # what holds this package: site-packages, or src


def _quoted(text: str) -> str:
    """Quote a string for JSON.

    Returns:
        The JSON string literal for `text`.

    """
    return json.dumps(text)


def build_sha(site: Path = SITE) -> str:
    """Read the commit the installed nemik was built from (nemik:W1197).

    The install's direct_url.json (PEP 610) records it under vcs_info for a git install; an
    editable or a directory install records none, and nothing is guessed. The file is read by its
    path, beside the package, and not by importlib.metadata, which Codon lacks (nemik:W1835). So a
    tree that runs before an install of nemik on sys.path no longer takes that install's commit.

    Args:
        site: The directory that holds the nemik package.

    Returns:
        The 40-hex lower-case commit sha, or UNKNOWN_BUILD when the install records none.

    """
    found = list(site.glob("nemik-*.dist-info"))
    # none, or the remains of another install, where which one is ours would be a guess
    if len(found) != 1:
        return UNKNOWN_BUILD
    try:
        text = (found[0] / "direct_url.json").read_text(encoding="utf-8")
        loaded: object = json.loads(text)
    except OSError:
        return UNKNOWN_BUILD
    except ValueError:
        return UNKNOWN_BUILD
    info = loaded.get("vcs_info") if isinstance(loaded, dict) else None
    commit = info.get("commit_id") if isinstance(info, dict) else None
    if (
        isinstance(commit, str)
        and len(commit) == SHA_LENGTH
        and set(commit) <= HEX_DIGITS
    ):
        return commit
    return UNKNOWN_BUILD


def with_build(text: str, build: str) -> str:
    """Add the build to a pace file's header line (nemik:W1197).

    Args:
        text: A pace file whose first line is {"as_of": ..., "window": ...}.
        build: The commit sha, or UNKNOWN_BUILD.

    Returns:
        The same file with `"build": "<build>"` as the header's third key.

    """
    head, newline, rest = text.partition("\n")
    # nemik:W3100: the brace is taken off outside the f-string, whose braces the pinned Codon counts
    shorter = head.removesuffix("}")
    return f'{shorter}, "build": "{build}"}}{newline}{rest}'


class _Options:
    """The command line, typed; parse_args fills it."""

    root: Path
    out: Path | None
    landings: bool
    log_activities: bool
    answer: Path | None
    pace: bool
    landing_cost: bool
    cleared_alerts: str


def row_json(row: HostRow) -> str:
    """Write one row as a JSON object.

    Returns:
        The object, keys in a fixed order.

    """
    waits = ", ".join(_quoted(item) for item in row.waits_for)
    return (
        f'{{"id": {_quoted(row.ident)}, "state": {_quoted(row.state)}, '
        f'"waitsFor": [{waits}], "gate": {_quoted(row.gate)}, '
        f'"reading": {_quoted(row.reading)}, "as_of": {_quoted(row.as_of)}}}'
    )


def document(rows: list[HostRow], as_of: str) -> str:
    """Write the document nemik-serve reads.

    Args:
        rows: The newest row of each resource.
        as_of: When this document was read, an ISO stamp.

    Returns:
        {"as_of": ..., "rows": [...]} as JSON text.

    """
    body = ",\n  ".join(row_json(row) for row in rows)
    return f'{{"as_of": {_quoted(as_of)}, "rows": [\n  {body}\n]}}\n'


def activity_json(activity: dict[str, str]) -> str:
    """Write one activity as a JSON object.

    Returns:
        The object, its fields in the order they were read.

    """
    pairs = ", ".join(f"{_quoted(k)}: {_quoted(v)}" for k, v in activity.items())
    return "{" + pairs + "}"


def log_document(lines: list[str], as_of: str) -> str:
    """Write the document of log activities nemik-serve reads (nemik:W948).

    Args:
        lines: The JSON records of a VictoriaLogs answer.
        as_of: When the lines were read, an ISO stamp.

    Returns:
        One flat JSON object per line (nemik:W950): the first is {"as_of": ...}, then one
        line per activity, the repos sorted and each repo's activities oldest first, so the
        same lines give the same bytes. Flat lines are what logactivities.read_log reads.

    """
    header = f'{{"as_of": {_quoted(as_of)}}}'
    rows = [activity_json(a) for repo in repos(lines) for a in activities(lines, repo)]
    return "\n".join([header, *rows]) + "\n"


def _write(path: Path, text: str) -> None:
    """Write a file whole or not at all, so the server never reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_whole(str(path), text)


def landings(options: _Options, stamp: str) -> int:
    """Read mikemol-commit's landing records and write the landings document.

    Returns:
        0 when written; 1 when luthen's tool could not answer or the answer held no landing.

    """
    try:
        rows = landings_records(
            vlogs_lines(LANDINGS_QUERY, options.root, LANDINGS_LIMIT)
        )
    except OSError as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    if not rows:
        sys.stderr.write("nemik-hostroot: the stream answered with no landing record\n")
        return 1
    _write(options.out or LANDINGS_OUT, landings_document(rows, stamp))
    return 0


def pace_file(source: Path, target: Path | None, stamp: str) -> int:
    """Judge the ratchet series of a stored store answer and write the pace file (nemik:W1030).

    Args:
        source: The stored range-query answer over mikemol.ratchet.value.
        target: Where to write the pace file, or None for the cache directory's.
        stamp: When this run reads the store, a UTC stamp.

    Returns:
        0 when written; 1 when the answer cannot be read or is not a successful matrix.

    """
    try:
        answer = source.read_text(encoding="utf-8")
    except OSError as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    return judge_pace(answer, target or PACE_OUT, stamp)


# nemik:W2042: the first ask. Three raw exports over 30 days took the pace unit's whole 120 s of
# CPU (luthen-nemik-pace.service, killed on every run since 2026-11-13). A few days hold the
# samples the pace reads for a busy ratchet; only a quiet one is asked again over the long window.
NARROW_SINCE = "3d"


def fleet_of(root: Path) -> list[str]:
    """Name the workstreams under the root, the repos whose ratchets have a pace (nemik:W3201).

    Returns:
        The names, sorted.

    Raises:
        OSError: when there is none: the pace of no repo would replace a good file.

    """
    fleet = [repo for repo, _ in workstream_files(root, QUEUE)]
    if not fleet:
        message = f"no workstream under {root}, so no repo to ask the store for"
        raise OSError(message)
    return fleet


def ratchet_export(
    root: Path,
    fleet: list[str],
    export: Callable[[str, Path, str], str],
    series: Callable[[str, Path], str],
) -> str:
    """Read the fleet's ratchet values: a short window, and the long one for those short of it.

    The repos the store holds that are no workstream are not asked for, and are named on stderr.

    Args:
        root: The directory holding the luthen-observability checkout, which names the store.
        fleet: The workstreams, by name (fleet_of).
        export: Reads the store's raw export of a selector over a relative window (vm_export).
        series: Reads the store's series list of a selector (vm_series).

    Returns:
        The export's lines: the long-window lines of the quiet ratchets, then the short window's.
        Their samples repeat, and the series reader merges them by sample time.

    """
    short = export(fleet_selector(RATCHET_SELECTOR, fleet), root, NARROW_SINCE)
    held = known_from(series(RATCHET_SELECTOR, root))
    left = strays(held, fleet)
    if left:
        sys.stderr.write(
            f"nemik-hostroot: {len(left)} repo(s) in the store are no workstream and have no "
            f"pace: {', '.join(left)}\n"
        )
    known = [(repo, ratchet) for repo, ratchet in held if repo in fleet]
    wide = ""
    for repo, names in short_by_repo(short, WINDOW, known).items():
        selector = widened_selector(RATCHET_SELECTOR, repo, names)
        wide += export(selector, root, EXPORT_SINCE)
    return wide + short


def required_floors(
    root: Path, export: Callable[[str, Path, str], str], renames: dict[str, str]
) -> dict[str, int]:
    """Read the requirements the store remembers.

    Args:
        root: The directory holding the luthen-observability checkout, which names the store.
        export: Reads the store's raw export of a selector over a relative window (vm_export).
        renames: {a retired ratchet: its successor}, each the repo and the path.

    Returns:
        The largest requirement of each ratchet over the short window, and of a renamed one over
        the long window (nemik:W3227): it is no longer sent, so the short one forgets it in days.
        One the store does not hold is left out, which is not a requirement of 0.

    """
    text = export(REQUIRED_SELECTOR, root, NARROW_SINCE)
    names: dict[str, list[str]] = {}
    for key in sorted(renames):
        repo, _, ratchet = key.partition("\n")
        names.setdefault(repo, []).append(ratchet)
    for repo, ratchets in names.items():
        selector = widened_selector(REQUIRED_SELECTOR, repo, ratchets)
        text += "\n" + export(selector, root, EXPORT_SINCE)
    return floors_of(text)


def pace_fetch(root: Path, target: Path | None, stamp: str) -> int:
    """Read the ratchet series from the metric store and write the pace file (nemik:W1032).

    Args:
        root: The directory holding the luthen-observability checkout, which names the store.
        target: Where to write the pace file, or None for the cache directory's.
        stamp: When this run reads the store, a UTC stamp.

    Returns:
        0 when written; 1 when the store cannot be reached or holds no ratchet series of the fleet,
        or there is no fleet under the root, the old file kept.

    """
    try:
        answer = ratchet_export(root, fleet_of(root), vm_export, vm_series)
        stones = tombstones_of(vm_export(RETIRED_SELECTOR, root, NARROW_SINCE))
        floors = required_floors(root, vm_export, stones.renames)
    except OSError as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    return judge_pace(answer, target or PACE_OUT, stamp, floors, stones)


def pace_run(options: _Options, stamp: str) -> int:
    """Write the pace file from a stored answer when one is named, else from the store.

    Returns:
        0 when written; 1 when it could not be.

    """
    if options.answer is not None:
        return pace_file(options.answer, options.out, stamp)
    return pace_fetch(options.root, options.out, stamp)


def _last(kept: Path, out: Path) -> str:
    """Read the last pace file.

    The requirement only rises, so its prior is nemik's own copy first: the export can be deleted
    by the egress gate downstream, and a missing prior re-seeds (nemik:W1126).

    Returns:
        The text of nemik's own copy, else of the file it publishes, else nothing.

    """
    for path in (kept, out):
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return ""


def judge_pace(
    answer: str,
    out: Path,
    stamp: str,
    floors: dict[str, int] | None = None,
    stones: Tombstones = NO_TOMBSTONES,
) -> int:
    """Judge an answer against the last pace file and replace it whole.

    Args:
        answer: The ratchet series, as a range-query answer or the store's raw export.
        out: Where the pace file goes.
        stamp: When this run reads the store, a UTC stamp.
        floors: The requirements the store remembers, or None when it was not asked.
        stones: The ratchets with a tombstone in the store (nemik:W1040).

    Returns:
        0 when written; 1 when the answer is not a readable set of series.

    """
    kept, known = PRIOR_DIR / out.name, floors or {}
    try:
        previous = _last(kept, out)
        judged = pace_document_floored(answer, previous, stamp, known, stones)
        text = with_build(judged, build_sha())
        memory = with_memory(text, previous, known, stones)
    except (OSError, TypeError, ValueError) as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    # nemik:W1155: an alert and never a gate, for a row that reads behind though its series fell
    for line in pace_contradictions(answer, previous, known, stones):
        sys.stderr.write(f"nemik-hostroot: pace self-check: {line}\n")
    # nemik:W3227: a rename whose debt cannot be followed is told, with how many there are
    faults = rename_faults(previous, known, stones)
    for at, line in enumerate(faults):
        told = f"rename {at + 1} of {len(faults)} not followed: {line}"
        sys.stderr.write(f"nemik-hostroot: {told}\n")
    _write(kept, memory)
    _write(out, text)
    return 0


def log_activities(options: _Options, stamp: str) -> int:
    """Read nemik's own wait records and write the log activities document.

    Returns:
        0 when written; 1 when luthen's tool could not answer or the answer held no wait activity.

    """
    try:
        lines = vlogs_lines(LOG_QUERY, options.root, LOG_LIMIT)
    except OSError as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    if not repos(lines):
        sys.stderr.write("nemik-hostroot: the stream answered with no wait activity\n")
        return 1
    _write(options.out or LOG_OUT, log_document(lines, stamp))
    return 0


VALUED = ["--root", "--out", "--answer", "--cleared-alerts"]
SWITCHES = ["--landings", "--log-activities", "--pace", "--landing-cost"]
BAD_USAGE = 2  # argparse's exit status for a command line it could not read
USAGE = (
    "usage: nemik-hostroot [--root ROOT] [--out OUT] [--landings] [--log-activities]\n"
    "                      [--answer ANSWER] [--pace] [--landing-cost]\n"
    "                      [--cleared-alerts REPO]\n"
    "Write the newest row of each host-root resource, from luthen's log.\n"
    "  --root            the folder that holds the repos (~/github)\n"
    "  --out             the file to write, in place of the mode's own under ~/.cache/nemik\n"
    "  --landings        write mikemol-commit's landing records (landings.json) instead\n"
    "  --log-activities  write nemik's wait activities from the log (log-activities.json)\n"
    "  --answer          write the ratchet pace file from this stored range-query answer\n"
    "  --pace            read the ratchet series from the metric store, and write that file\n"
    "  --landing-cost    print what each repo's next landing is forecast to cost, as\n"
    "                    Prometheus text; it writes no file\n"
    "  --cleared-alerts  print a retro stub for each alert of this repo that cleared and that\n"
    "                    no retro in its queue quotes; it writes no file"
)


def parse_args(argv: list[str] | None) -> _Options:
    """Read the command line with nemik.flags, exiting 2 as argparse did when it cannot (W1833).

    Args:
        argv: the command line, or None for sys.argv.

    Returns:
        The options.

    Raises:
        SystemExit: 0, after printing the usage, for --help or -h; 2, after naming each error, when
            the command line could not be read.

    """
    words = command_line() if argv is None else argv
    flags = parse_flags(words, VALUED, [*SWITCHES, "--help"])
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    errors = [*flags.errors, *(f"unrecognized arguments: {w}" for w in flags.rest)]
    if errors:
        warn(USAGE)
        warn("nemik-hostroot: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    options = _Options()
    options.root = Path(flags.first("--root", str(Path.home() / "github")))
    out, answer = flags.every("--out"), flags.every("--answer")
    options.out = Path(out[-1]) if out else None
    options.answer = Path(answer[-1]) if answer else None
    options.landings = flags.has("--landings")
    options.log_activities = flags.has("--log-activities")
    options.pace = flags.has("--pace")
    options.landing_cost = flags.has("--landing-cost")
    options.cleared_alerts = flags.first("--cleared-alerts", "")
    return options


def main(argv: list[str] | None = None) -> int:
    """Do what the command line asks for: with no switch, write the host-root document.

    Returns:
        What the mode answers: 0 when it wrote or printed, 1 when it could not.

    """
    options = parse_args(argv)
    if options.landing_cost:
        return landing_cost(options.root)
    stamp = utc_stamp()
    if options.cleared_alerts:
        return cleared_alerts(options.cleared_alerts, options.root, stamp)
    if options.pace or options.answer is not None:
        return pace_run(options, stamp)
    if options.landings:
        return landings(options, stamp)
    if options.log_activities:
        return log_activities(options, stamp)
    return frontier(options, stamp)


def frontier(options: _Options, stamp: str) -> int:
    """Read the stream and write the host-root document.

    Returns:
        0 when written; 1 when luthen's tool could not answer or the answer held no row.

    """
    try:
        rows = latest(records(vlogs_lines(QUERY, options.root)))
    except OSError as error:
        sys.stderr.write(f"nemik-hostroot: {error}\n")
        return 1
    if not rows:
        sys.stderr.write("nemik-hostroot: the stream answered with no readable row\n")
        return 1
    _write(options.out or DEFAULT_OUT, document(rows, stamp))
    return 0


if __name__ == "__main__":
    sys.exit(main())
