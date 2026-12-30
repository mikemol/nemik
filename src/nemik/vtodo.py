# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W128: the operator's asks as iCalendar VTODOs (RFC 5545), one projection with two sinks.

`nemik-ics` writes the projection to a local .ics file that Akonadi (or any calendar) can subscribe
to (life:W23); nemik:W121 writes the same VTODOs into the Google Tasks collection. Only asks that
need the operator ("needs-you", nemik-operator's list) are projected.

Privacy (life:W23, operator 2026-09-28): queues carry personal text, so this runs host-side only,
never in nemik-serve or the export, and only for repos listed in the opt-in file
(~/.config/nemik/ics.toml: `repos = ["life", ...]`, or `["*"]` for all). No file: nothing is
written.

Decide/act comes from the blocked_on prefix `operator: decide|act`, the same rule nemik-operator
and mtools:W277 use, so the three never disagree. Time fields (DUE, VALARM, RRULE ...) pass through
DTSTART and DUE pass through from mtools:W300 (nemik:W134); VALARMs pass through from mtools:W279
(nemik:W129); RRULE follows mtools:W278.
"""

from __future__ import annotations

import argparse
import operator
import re
import sys
import time
from pathlib import Path

from mikemol.pathsforward.vtimezone import vtimezone
from mikemol.procrun.proc import capture_bytes
from rdflib import Graph

from nemik import cachestore
from nemik._typing import TYPE_CHECKING
from nemik.adapter import ledger_graph
from nemik.blocks import EXPLICIT, operator_asks, with_salience
from nemik.check import survey
from nemik.icswrite import escape, serialize
from nemik.packaged import files
from nemik.queuefiles import LEDGER, default_root, workstream_files
from nemik.say import say, say_raw, write_whole
from nemik.tomlreader import loads as loads_toml
from nemik.tomlview import strings, table

if TYPE_CHECKING:
    from nemik.blocks import AskRow

PRODID = "-//nemik//operator asks//EN"
DEFAULT_OPT_IN = Path.home() / ".config" / "nemik" / "ics.toml"
STAMP_DIGITS = 14


class _Every(set[str]):
    """`repos = ["*"]`: every repo (operator 2026-09-30: "All repos")."""

    def __contains__(self, _repo: object) -> bool:
        return True


def opted_in(path: Path) -> set[str]:
    """Repos whose asks may be projected. A missing file opts nobody in; "*" opts every repo in.

    Returns:
        The opted-in repos, or an object that contains every repo when the file lists "*".

    """
    if not path.exists():
        return set()
    parsed: object = loads_toml(path.read_text(encoding="utf-8"))
    repos = set(strings(table(parsed).get("repos")))
    return _Every() if "*" in repos else repos


def uid(ref: str) -> str:
    """Name a card's iCalendar UID: nemik: followed by its ref (nemik:W196 reads it back).

    Args:
        ref: The card's repo:W<n> reference.

    Returns:
        The UID nemik's own calendar writes carry, nemik:<repo>:W<n>.

    """
    return f"nemik:{ref}"


_TZID = re.compile(r";TZID=(?P<zone>[^:;]+):(?P<year>\d{4})")


def timezones(lines: list[str]) -> list[str]:
    """nemik:W528: one VTIMEZONE per TZID the content lines use (RFC 5545 3.2.19).

    Each is exact from a year before the zone's earliest value to two after its latest, as
    pathsforward's calendar writes it, so a recurrence's near future is covered too. The folding,
    escaping and the zone rules are pathsforward's (mikemol.pathsforward.ics and .vtimezone), not
    a copy here.

    Returns:
        The VTIMEZONE content lines, one block per zone used, zones in sorted order.

    """
    years: dict[str, list[int]] = {}
    for line in lines:
        for found in _TZID.finditer(line):
            years.setdefault(found["zone"], []).append(int(found["year"]))
    out: list[str] = []
    for zone, seen in sorted(years.items()):
        out += vtimezone(zone, min(seen) - 1, max(seen) + 2)
    return out


def _due_digits(line: str) -> str:
    """Order DUE and DTSTART lines by their date-time digits, whatever the value form.

    Returns:
        The line's value reduced to digits, padded to a full date-time.

    """
    return re.sub(r"[^0-9]", "", line.rpartition(":")[2]).ljust(15, "0")


def _stamp(iso: str) -> str:
    """Convert an ISO-8601 UTC ledger stamp to iCalendar DATE-TIME, the epoch when there is none.

    So the output depends only on the queues, never on when it ran (nemik:W119).

    Returns:
        The DATE-TIME text, YYYYMMDDTHHMMSSZ.

    """
    digits = re.sub(r"[^0-9]", "", iso)[:STAMP_DIGITS]
    return (
        f"{digits[:8]}T{digits[8:STAMP_DIGITS]}Z"
        if len(digits) == STAMP_DIGITS
        else "19700101T000000Z"
    )


def time_property(name: str, value: str) -> str:
    """Render an mtools:W300 value as an RFC 5545 property line (nemik:W134).

    The result is "" when there is none.

    mtools stores the value as written: DATE `20261001`, UTC `20261001T203000Z`, or
    `TZID=Zone/Name:20261001T163000` (floating times are refused at write, so none arrive here).

    Returns:
        The property line, or an empty string when the value is empty.

    """
    if not value:
        return ""
    if value.startswith("TZID="):
        tz, _, local = value.partition(":")
        return f"{name};{tz}:{local}"
    if re.fullmatch(r"\d{8}", value):
        return f"{name};VALUE=DATE:{value}"
    return f"{name}:{value}"


def stated_ask(ask: str) -> tuple[str, str]:
    """(verb, what) from an ask that may join several blocked_on values with ' | '.

    Returns:
        The verb and what is asked; (decide, the whole ask) when none is stated.

    """
    for part in ask.split(" | "):
        if m := EXPLICIT.match(part):
            return str(m[1]).lower(), part[m.end() :].strip(" :—-")
    return "decide", ask


def priority(salience: float, text: str | None = None) -> int:
    """nemik:W299: the RFC 5545 PRIORITY (1 highest .. 9 lowest) of an ask holding back `salience`.

    The steps are declared data (`[ask_priority]` in rank-weights.toml: a floor of salience and the
    level it earns, the highest floor reached wins); an ask below every floor is 9. `text` overrides
    the packaged file (for tests).

    Returns:
        The RFC 5545 PRIORITY, 1 to 9.

    """
    if text is None:
        text = files("nemik.data").joinpath("rank-weights.toml").read_text()
    parsed: object = loads_toml(text)
    steps = table(table(parsed).get("ask_priority"))
    for floor, level in sorted(
        ((float(k), int(str(v))) for k, v in steps.items()), reverse=True
    ):
        if salience >= floor:
            return level
    return 9


def vtodos(asks: list[AskRow], repos: set[str], link: str = "") -> list[list[str]]:
    """One VTODO (as property lines) per needs-you ask from an opted-in repo, in ref order.

    Returns:
        The property lines of each VTODO, in ref order.

    """
    out = []
    for a in sorted(asks, key=operator.itemgetter("ref")):
        repo = a["ref"].partition(":")[0]
        if a["category"] != "needs-you" or repo not in repos:
            continue
        verb, what = stated_ask(a["ask"])
        desc = [f"{a['ref']}: {a['title']}", f"operator: {verb} {what}"]
        if a.get("waiting"):
            desc.append("waiting behind this: " + ", ".join(a["waiting"]))
        if a.get("same_ask"):
            desc.append("same ask as: " + ", ".join(a["same_ask"]))
        lines = [
            "BEGIN:VTODO",
            f"UID:{uid(a['ref'])}",
            f"DTSTAMP:{_stamp(a.get('last_activity', ''))}",
            f"SUMMARY:{escape(f'{verb}: {what}')}",
            f"DESCRIPTION:{escape(chr(10).join(desc))}",
            "STATUS:NEEDS-ACTION",
            f"CATEGORIES:nemik,{escape(repo)}",
        ]
        # nemik:W299: the heavier the demand an ask holds back, the higher its PRIORITY.
        if a.get("salience") is not None:
            lines.append(f"PRIORITY:{priority(float(a['salience']))}")
        # The waypoints this ask releases, as RFC 5545 relations (RELTYPE=CHILD: they follow it).
        lines += [
            prop
            for name, value in (
                ("DTSTART", a.get("dtstart", "")),
                ("DUE", a.get("due", "")),
            )
            if (prop := time_property(name, value))
        ]
        # mtools:W309: recurrence rides along as stored (nemik:W145 expands it for firing).
        if a.get("rrule"):
            lines.append(f"RRULE:{a['rrule']}")
            lines += [time_property("EXDATE", x) for x in a.get("exdates", [])]
        lines += [f"RELATED-TO;RELTYPE=CHILD:{uid(w)}" for w in a.get("waiting", [])]
        if link:
            lines.append(f"URL:{link.rstrip('/')}/#{a['ref']}")
        # mtools:W279: each alarm as a display VALARM, its TRIGGER exactly as stored (nemik:W129).
        for trig in a.get("alarms", []):
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{escape(f'{verb}: {what}')}",
                f"TRIGGER;{trig}"
                if trig.startswith(("RELATED=", "VALUE="))
                else f"TRIGGER:{trig}",
                "END:VALARM",
            ]
        lines.append("END:VTODO")
        out.append(lines)
    return out


def grouped(todos: list[list[str]]) -> list[list[str]]:
    """nemik:W163 (W148): one parent VTODO per repo, each ask a subtask (RELATED-TO;RELTYPE=PARENT).

    The parent's UID is nemik:repo:<repo> (the Tasks helper keys it as ref `repo:<repo>`), its
    summary `<repo> (<n asks>)`, its DUE the earliest child DUE, as stored. Children keep their
    UIDs and dates, so an existing task is re-parented in place, not recreated. A repo whose last
    ask closes drops out of the feed and the helper completes its parent like any closed ask.

    Returns:
        The parent and child VTODOs, repos in sorted order, each parent before its subtasks.

    """
    by_repo: dict[str, list[list[str]]] = {}
    for t in todos:
        repo = next(line for line in t if line.startswith("CATEGORIES:")).split(",", 1)[
            1
        ]
        by_repo.setdefault(repo.replace("\\,", ","), []).append(t)
    out = []
    for repo, kids in sorted(by_repo.items()):
        dues = [line for k in kids for line in k if line.startswith("DUE")]
        parent = [
            "BEGIN:VTODO",
            f"UID:nemik:repo:{repo}",
            "DTSTAMP:19700101T000000Z",
            f"SUMMARY:{escape(f'{repo} ({len(kids)})')}",
            f"DESCRIPTION:{escape(f'nemik: asks from {repo}')}",
            "STATUS:NEEDS-ACTION",
            f"CATEGORIES:nemik,{escape(repo)}",
        ]
        # nemik:W1644: the earliest child due as a DATE, because Google keeps a parent's due all-day
        if dues:
            parent.append(
                f"DUE;VALUE=DATE:{_due_digits(min(dues, key=_due_digits))[:8]}"
            )
        out.append([*parent, "END:VTODO"])
        out += [
            [*k[:-1], f"RELATED-TO;RELTYPE=PARENT:nemik:repo:{repo}", k[-1]]
            for k in kids
        ]
    return out


def calendar(todos: list[list[str]]) -> str:
    """Wrap the VTODO blocks in one VCALENDAR named "nemik: needs you", with the timezones they use.

    Args:
        todos: the VTODO blocks, each a list of content lines.

    Returns:
        The serialized iCalendar text.

    """
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "X-WR-CALNAME:nemik: needs you",
    ]
    body = [line for t in todos for line in t]
    lines += timezones(body) + body
    lines.append("END:VCALENDAR")
    return serialize(lines)


def _todos(root: Path, opt_in: Path, link: str) -> list[list[str]]:
    """Read the asks that wait on the operator, of the repos that opted in.

    Returns:
        One VTODO for each ask, as property lines.

    """
    # nemik:W1647: the feed keeps only the graphs, so it asks survey for no SHACL run, no fleet
    # checks and no in-gate calls; survey restores the caches only inside its SHACL step, so the
    # feed restores them itself (the flow solves below are what it saves from them).
    kept = root.resolve() == default_root().resolve()
    if kept:
        cachestore.restore_user()
    g = Graph()
    for _, qg, _ in survey(root, check=False, gate=""):
        if qg is not None:
            g += qg
    for repo, path in workstream_files(root, LEDGER):
        g += ledger_graph(repo, path)[0]
    asks = with_salience(g, operator_asks(g))
    if kept:
        # nemik:W1646: survey persisted the caches before the flow solves existed
        cachestore.persist_user()
    return vtodos(asks, opted_in(opt_in), link)


def feed(root: Path, opt_in: Path, link: str = "") -> str:
    """Build the iCalendar text nemik-ics prints, in-process: one task for each ask.

    Returns:
        The iCalendar text.

    """
    return calendar(_todos(root, opt_in, link))


def grouped_feed(root: Path, opt_in: Path, link: str = "") -> str:
    """Build the iCalendar text nemik-tasks syncs: each ask below the task of its repo.

    Returns:
        The iCalendar text.

    """
    return calendar(grouped(_todos(root, opt_in, link)))


DEFAULT_HELPER = (
    Path.home() / "github" / "nemik" / "build" / "akonadi-tasks" / "nemik-akonadi-tasks"
)


def tasks_main(argv: list[str] | None = None) -> None:
    """nemik-tasks: sync the operator's needs-you asks into a Google Tasks list (via Akonadi).

    One entry point for luthen's timer (luthen-observability:W234: no authored shell, so no pipe in
    ExecStart). The feed is built in-process; the KF6 Akonadi helper (a host build, ./setup.sh) gets
    it on stdin. Its stdout (CREATE/UPDATE/COMPLETE/DONE-CLAIM lines) passes through, and its exit
    code is returned: 0 ok, 1 some writes failed, 2 no unique list or Akonadi unreachable. A missing
    helper or a failed feed is also 2.

    Raises:
        SystemExit: always, with the exit code described above.

    """

    class Options(argparse.Namespace):
        """The parsed command line of nemik-tasks (nemik:W1187)."""

        root: Path
        opt_in: Path
        link: str
        helper: Path
        tasks_list: str
        create_list: bool
        apply: bool
        only: list[str]
        flat: bool
        explain: bool
        retry_wait: int

    ap = argparse.ArgumentParser(
        prog="nemik-tasks", description=(tasks_main.__doc__ or "").splitlines()[0]
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=default_root(),
        help="~/github, or the export layout root",
    )
    ap.add_argument(
        "--opt-in", type=Path, default=DEFAULT_OPT_IN, help="TOML with repos = [...]"
    )
    ap.add_argument(
        "--link", default="", help="base URL of the nemik view, for each task's URL"
    )
    ap.add_argument(
        "--helper",
        type=Path,
        default=DEFAULT_HELPER,
        help="the nemik-akonadi-tasks binary",
    )
    ap.add_argument(
        "--list",
        dest="tasks_list",
        required=True,
        help="the Google Tasks list, by name",
    )
    ap.add_argument(
        "--create-list",
        action="store_true",
        help="create the list when none has that name",
    )
    ap.add_argument(
        "--apply", action="store_true", help="write; without it, only print the plan"
    )
    ap.add_argument(
        "--only",
        action="append",
        default=list[str](),
        metavar="REF",
        help="sync only this repo:W<n> (repeatable); other tasks are left untouched (nemik:W162)",
    )
    ap.add_argument(
        "--flat",
        action="store_true",
        help="one task per ask, no per-repo parent "
        "(default: a parent task per repo, nemik:W148/W163)",
    )
    ap.add_argument(
        "--explain",
        action="store_true",
        help="add DUPLICATE and per-field DIFF lines to the plan (nemik:W1643)",
    )
    ap.add_argument(
        "--retry-wait",
        type=int,
        default=25,
        metavar="SECONDS",
        help="with --apply, rerun while the helper defers a child's parent, "
        "waiting this long for the Google resource to sync (at most 3 reruns; nemik:W148)",
    )
    args = ap.parse_args(argv, namespace=Options())
    if not args.helper.exists():
        say(f"ERROR: {args.helper} is missing; build it with ./setup.sh")
        raise SystemExit(2)
    try:
        build = feed if args.flat else grouped_feed
        text = build(args.root, args.opt_in, args.link)
    except Exception as e:
        say(f"ERROR: feed: {e}")
        raise SystemExit(2) from e
    cmd = [str(args.helper), "--list", args.tasks_list]
    cmd += ["--create-list"] * args.create_list + ["--apply"] * args.apply
    cmd += ["--explain"] * args.explain
    for r in args.only:
        cmd += ["--only", r]
    sys.stdout.flush()
    # nemik:W148: a child can only name its parent by Google's own task id, which exists once the
    # Google resource has uploaded the parent. The first apply creates parents and the helper prints
    # DEFER-PARENT for children it could not attach yet; wait for the sync and rerun, so one
    # invocation converges (the timer would otherwise need two ticks).

    tries = 1 + (3 if args.apply and not args.flat else 0)
    for attempt in range(tries):
        run = capture_bytes(cmd, input_bytes=text.encode())
        sys.stdout.write(run.stdout.decode(errors="replace"))
        sys.stderr.write(run.stderr.decode(errors="replace"))
        sys.stdout.flush()
        if (
            run.returncode != 0
            or b"DEFER-PARENT" not in run.stdout
            or attempt == tries - 1
        ):
            break
        say(
            f"RETRY {attempt + 1}: parents are not on Google yet; "
            f"waiting {args.retry_wait}s for the resource to sync",
        )
        time.sleep(args.retry_wait)
    raise SystemExit(run.returncode)


def main(argv: list[str] | None = None) -> None:
    """nemik-ics: the operator's needs-you asks, from opted-in repos, as iCalendar VTODOs."""

    class Options(argparse.Namespace):
        """The parsed command line of nemik-ics (nemik:W1187)."""

        root: Path
        opt_in: Path
        link: str
        out: Path | None

    ap = argparse.ArgumentParser(
        prog="nemik-ics", description=(main.__doc__ or "").splitlines()[0]
    )
    ap.add_argument(
        "--root",
        type=Path,
        default=default_root(),
        help="~/github, or the export layout root",
    )
    ap.add_argument(
        "--opt-in", type=Path, default=DEFAULT_OPT_IN, help="TOML with repos = [...]"
    )
    ap.add_argument(
        "--link", default="", help="base URL of the nemik view, for each task's URL"
    )
    ap.add_argument(
        "--out", type=Path, help="write here (atomically) instead of stdout"
    )
    args = ap.parse_args(argv, namespace=Options())

    text = feed(args.root, args.opt_in, args.link)
    if args.out is None:
        say_raw(text)
        return
    write_whole(str(args.out), text)  # a subscriber never reads a half-written file
