# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W157/W113: the operator's calendars, read host-side as event occurrences.

For each configured collection the KF6 Akonadi helper (W147) exports one .ics into a private temp
directory (0700, the file 0600); mtools' `mikemol-ics` (W157 step 1, lossless) expands it to
per-occurrence records over a window; the file is deleted before returning. The Google credential
never leaves KWallet, the event text never goes to the export, metrics or nemik-serve (operator
2026-09-28), and nothing here prints an event.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

from mikemol.procrun.proc import capture
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, RDF

from nemik.adapter import NEMIK, OSLC_CM
from nemik.blocks import ref
from nemik.check import survey
from nemik.queuefiles import default_root
from nemik.say import say, warn
from nemik.spawn import private_directory, temp_root
from nemik.tomlreader import loads as loads_toml
from nemik.tomlview import table
from nemik.vtodo import DEFAULT_HELPER

DEFAULT_CONFIG = Path.home() / ".config" / "nemik" / "calendars.toml"
_LABEL = re.compile(r"[a-z][a-z0-9-]{0,31}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def today() -> date:
    """Say the operator's local calendar date: where a reading window starts (a test seam).

    Returns:
        The local date.

    """
    return datetime.now().astimezone().date()


class Calendar(NamedTuple):
    """One opted-in calendar: its Akonadi collection and an optional summary filter (nemik:W190).

    It may also name the repos whose dated waypoints nemik writes INTO it (nemik:W196, life's ask).
    """

    name: str
    include: tuple[str, ...] = ()
    write: bool = False
    mirror: tuple[str, ...] = ()


def _calendar_entry(path: Path, label: str, raw: object) -> Calendar:
    """One [calendars] entry, checked: a label, and a name or a table of known keys.

    Returns:
        The entry as a Calendar.

    Raises:
        TypeError: an entry's `write` is not true or false.
        ValueError: the entry has a bad label, an unknown key, or a bad `name`, `include` or
            `mirror`, or `write` and `mirror` do not come together.

    """
    bad = f"{path}: bad entry {label!r}: "
    if not _LABEL.fullmatch(label):
        raise ValueError(bad + "labels are [a-z][a-z0-9-]*")
    spec = {"name": raw} if isinstance(raw, str) else raw
    allowed = {"name", "include", "write", "mirror"}
    if not isinstance(spec, dict) or set(table(spec)) - allowed:
        raise ValueError(
            bad + "a name string, or a table with only `name`, `include`, "
            "`write` and `mirror`"
        )
    fields = table(spec)
    name = fields.get("name")
    include: object = fields.get("include", [])
    write = fields.get("write", False)
    mirror: object = fields.get("mirror", [])
    if not isinstance(name, str) or not name:
        raise ValueError(bad + "`name` must be a non-empty string")
    if not isinstance(include, list) or not all(
        isinstance(x, str) and x for x in include
    ):
        raise ValueError(bad + "`include` must be a list of non-empty strings")
    if not isinstance(write, bool):
        raise TypeError(bad + "`write` must be true or false")
    if not isinstance(mirror, list) or not all(
        isinstance(x, str) and _REPO.fullmatch(x) for x in mirror
    ):
        raise ValueError(bad + "`mirror` must be a list of repo names")
    # Writing is opt-in twice over and never implicit: the calendar says
    # `write = true` AND names which repos land on it. Either alone is a
    # half-configured entry, refused rather than guessed at.
    if write and not mirror:
        raise ValueError(
            bad + "`write = true` needs `mirror = [repos]`: nothing is "
            "mirrored implicitly"
        )
    if mirror and not write:
        raise ValueError(
            bad + "`mirror` needs `write = true`: a calendar is read-only "
            "unless it says so"
        )
    return Calendar(name, tuple(include), write, tuple(mirror))


def load_calendars(path: Path = DEFAULT_CONFIG) -> dict[str, Calendar]:
    """nemik:W158/W190: which calendars nemik may read, as {label: Calendar}.

    ~/.config/nemik/calendars.toml:

        [calendars]
        home = "Personal"          # label = what a waypoint cites as cal:home/<uid>
        chores = { name = "Chores", include = ["Mike", "Supper: Pascal"] }

    `include` (life:W31, operator 2026-10-02) keeps only events whose SUMMARY contains one of the
    patterns: case-sensitive substrings, any pattern matching. Absent or empty means everything.
    No file reads no calendar: the operator opts each one in, as with ics.toml. A label must be
    short lowercase (it appears in refs). A bad entry or an unknown key fails rather than being
    skipped: a typo'd `includes` would otherwise silently mean "no filter".

    Returns:
        The calendars by label, in sorted order.

    Raises:
        TypeError: [calendars] is not a table.

    An entry that is bad fails in _calendar_entry, which raises ValueError, or TypeError for a
    `write` that is not true or false.

    """
    if not path.exists():
        return {}
    parsed: object = loads_toml(path.read_text(encoding="utf-8"))
    cals: object = table(parsed).get("calendars", {})
    if not isinstance(cals, dict):
        msg = f'{path}: [calendars] must be a table of label = "collection name"'
        raise TypeError(msg)
    out: dict[str, Calendar] = {}
    for label, raw in table(cals).items():
        out[label] = _calendar_entry(path, label, raw)
    return dict(sorted(out.items()))


def load_collections(path: Path = DEFAULT_CONFIG) -> dict[str, str]:
    """{label: Akonadi collection name}: load_calendars without the filters (nemik:W158).

    Returns:
        The Akonadi collection name by label.

    """
    return {label: c.name for label, c in load_calendars(path).items()}


class Occurrence:
    """One calendar row: an event occurrence, then what days_main and dedupe add to it.

    nemik:W3352: a plain class and no TypedDict, which the pinned Codon does not have. What the
    reader's line leaves out is None, as it is published.
    """

    label: str
    uid: str | None
    start: str | None
    end: str | None
    all_day: bool | None
    summary: str | None
    recurrence_id: str | None
    waiting: list[str]
    also: list[str]

    def __init__(self, label: str, start: str | None, summary: str | None) -> None:
        """Hold the calendar's label, when it starts and what it is called."""
        self.label = label
        self.uid = None
        self.start = start
        self.end = None
        self.all_day = None
        self.summary = summary
        self.recurrence_id = None
        self.waiting = []
        self.also = []

    def copy(self) -> Occurrence:
        """Make a row of its own, so that a change to it leaves this one as it is.

        Returns:
            The copy, its lists copied too.

        """
        made = Occurrence(self.label, self.start, self.summary)
        made.uid = self.uid
        made.end = self.end
        made.all_day = self.all_day
        made.recurrence_id = self.recurrence_id
        made.waiting = list(self.waiting)
        made.also = list(self.also)
        return made

    def event(self) -> str:
        """Name the occurrence as a node of the event graph.

        Returns:
            Its IRI: the calendar, the event and which occurrence of it.

        """
        which = self.recurrence_id or self.start
        return f"urn:nemik:cal:{self.label}/{self.uid}/{which}"

    def fields(self) -> dict[str, str | bool | list[str] | None]:
        """Write the row as nemik-days --json publishes it.

        Returns:
            Each field by its name, in the published order; `also` only when another calendar has
            the entry too.

        """
        said: dict[str, str | bool | list[str] | None] = {
            "label": self.label,
            "uid": self.uid,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "summary": self.summary,
            "recurrence_id": self.recurrence_id,
            "waiting": self.waiting,
        }
        if self.also:
            said["also"] = self.also
        return said


def _text(value: object) -> str | None:
    # a string field of the helper's JSON line, or None when it is absent or not a string
    return value if isinstance(value, str) else None


def _flag(value: object) -> bool | None:
    # a boolean field of the helper's JSON line, or None when it is absent or not a boolean
    return value if isinstance(value, bool) else None


def venv_ics() -> str:
    """Locate mikemol-ics in nemik's own venv (it is vendored there, nemik:W157), not on PATH.

    A host caller runs .venv/bin/nemik-days without activating the venv (life-82, 2026-10-02).

    Returns:
        The path of the venv's mikemol-ics.

    """
    return str(Path(sys.executable).parent / "mikemol-ics")


class CalendarError(RuntimeError):
    """A calendar helper or reader exited nonzero; carries what it printed."""

    def __init__(self, returncode: int, stdout: str, stderr: str) -> None:
        """Keep the exit status and both streams the command printed."""
        super().__init__(f"exit {returncode}")
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _run(argv: list[str]) -> str:
    """Run one calendar command and return what it printed.

    Returns:
        The command's standard output.

    Raises:
        CalendarError: The command exited nonzero.

    """
    done = capture(argv)
    if done.returncode:
        raise CalendarError(done.returncode, done.stdout, done.stderr)
    return done.stdout


class Reading(NamedTuple):
    """How the collections are read: the export helper, the ics reader, the filters, the counts."""

    helper: Path = DEFAULT_HELPER
    ics: str | None = None
    includes: dict[str, tuple[str, ...]] | None = None
    stats: dict[str, tuple[int, int]] | None = None


def occurrences(
    collections: dict[str, str],
    start: str,
    window: str = "14d",
    reading: Reading | None = None,
) -> list[Occurrence]:
    """Read every collection's occurrences in the window, by start.

    `collections` maps a short label (what waypoints cite as cal:<label>/<uid>) to the Akonadi
    collection name. A collection that fails to export or parse raises: a silent gap would read as
    a free day. `includes` filters a label's events to those whose summary contains a pattern
    (nemik:W190); `stats`, when given, is filled with {label: (matched, total)} for every label, so
    a filter that matches nothing is reported as "0 of N", never as a free day.

    Returns:
        The occurrence rows for every collection, sorted by start.

    Raises:
        FileNotFoundError: the calendar reader is not installed.

    """
    helper, ics, includes, stats = reading or Reading()
    ics = ics or venv_ics()
    if not Path(ics).exists() and not on_path(ics):
        msg = f"the calendar reader {ics} is missing: rebuild nemik's venv (bazel build //:.venv)"
        raise FileNotFoundError(msg)
    tmp = private_directory(temp_root())
    try:
        out: list[Occurrence] = []
        for label, name in sorted(collections.items()):
            f = tmp / f"{label}.ics"
            _run([str(helper), "--export-calendar", name, "--out", str(f)])
            text = _run([ics, "--from", start, "--window", window, "--json", str(f)])
            pats = (includes or {}).get(label, ())
            total = matched = 0
            for line in text.splitlines():
                rec: dict[str, object] = json.loads(line)
                if rec.get("kind") != "occurrence":
                    continue
                # Events nemik itself mirrored into a calendar (nemik:W196) are not the operator's
                # own entries: reading them back would list each dated waypoint twice.
                if str(rec.get("uid") or "").startswith("nemik:"):
                    continue
                total += 1
                summary = _text(rec.get("summary"))
                if pats and not any(p in (summary or "") for p in pats):
                    continue
                matched += 1
                row = Occurrence(label, _text(rec.get("start")), summary)
                row.uid = _text(rec.get("uid"))
                row.end = _text(rec.get("end"))
                row.all_day = _flag(rec.get("all_day"))
                row.recurrence_id = _text(rec.get("recurrence_id"))
                out.append(row)
            if stats is not None:
                stats[label] = (matched, total)
            f.unlink()
        return sorted(out, key=_by_start)
    finally:
        remove_scratch(tmp)


def on_path(name: str) -> bool:
    """Say whether an executable of this name sits in a directory of PATH (nemik:W2179).

    nemik:W2179 (codon paydown): shutil is a Codon wall and shutil.which was one of its two uses
    here. An empty PATH entry means the current directory, as it does for shutil.which.

    Args:
        name: The command name.

    Returns:
        True when a file of that name in a PATH directory is executable.

    """
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        found = Path(folder or ".") / name
        if found.is_file() and os.access(found, os.X_OK):
            return True
    return False


def remove_scratch(tmp: Path) -> None:
    """Remove the flat scratch directory the exports went to, ignoring any failure (nemik:W2179).

    nemik:W2179 (codon paydown): the other of shutil's two uses here, shutil.rmtree. The directory
    holds only the .ics files of this run, so its files are unlinked and then it is removed; a
    failure leaves the rest to the system's temp cleaner, as rmtree(ignore_errors=True) did.

    Args:
        tmp: The scratch directory.

    """
    try:
        for child in tmp.iterdir():
            child.unlink(missing_ok=True)
        tmp.rmdir()
    except OSError:
        return


def _by_start(r: Occurrence) -> tuple[str, str, str]:
    return (r.start or "", r.label, r.uid or "")


def dedupe(rows: list[Occurrence]) -> list[Occurrence]:
    """nemik:W191 (life-82): one row per (start, summary) across DIFFERENT calendars.

    The household and main calendars repeat some entries (same chore, same instant). The first
    calendar's row stays and names the others in `also`; their waiters are merged in, so a waypoint
    citing either copy still shows. Two identical entries inside ONE calendar are two real events
    and both stay: only a calendar not yet represented under that key is merged. Display only: the
    event graph keeps every occurrence, so cal:<label>/<uid> refs still resolve to their own copy.

    Returns:
        The rows with duplicates across different calendars merged.

    """
    out: list[Occurrence] = []
    first: dict[tuple[str | None, str | None], Occurrence] = {}
    for r in rows:
        k = (r.start, r.summary)
        p = first.get(k)
        if p is None:
            fresh = r.copy()
            first[k] = fresh
            out.append(fresh)
        elif r.label != p.label and r.label not in p.also:
            p.also.append(r.label)
            p.waiting = sorted({*p.waiting, *r.waiting})
        else:
            out.append(
                r.copy()
            )  # a second event in a calendar already represented: a real one
    return out


CAL_REF = re.compile(r"cal:([a-z][a-z0-9-]{0,31})/(\S+)")


def event_graph(occs: list[Occurrence], queues: Graph) -> Graph:
    """nemik:W159: occurrences as nemik:Event nodes, with the waypoints waiting for each next one.

    Every open waypoint whose blocked_on cites `cal:<label>/<uid>` waits for that event's next
    occurrence (nemik:waitsFor).

    HOST-SIDE ONLY: the result carries event text, so it is merged into a graph for nemik-operator
    on the host, never into nemik-serve, the export or metrics (operator 2026-09-28).

    Returns:
        The graph of events, with the waits on their next occurrence.

    """
    g = Graph()
    nxt: dict[tuple[str, str | None], URIRef] = {}
    for o in (
        occs
    ):  # sorted by start, so the first seen per (label, uid) is the next occurrence
        ev = URIRef(o.event())
        g.add((ev, RDF.type, NEMIK.Event))
        g.add((ev, DCTERMS.title, Literal(o.summary or "")))
        g.add((ev, NEMIK.dtstart, Literal(o.start or "")))
        nxt.setdefault((o.label, o.uid), ev)
    for n, _, text in queues.triples((None, NEMIK.blockedOn, None)):
        if (n, OSLC_CM.state, NEMIK.Done) in queues:
            continue
        if (m := CAL_REF.fullmatch(str(text).strip())) and (
            found := nxt.get((m[1], m[2]))
        ):
            g.add((n, NEMIK.waitsFor, found))
    return g


def _export(
    days: int, helper: Path, cols: dict[str, str], cals: dict[str, Calendar]
) -> tuple[list[Occurrence], dict[str, tuple[int, int]]]:
    """Export the next `days` days of the opted-in calendars with each filter's counts.

    Returns:
        (the occurrences by start, {label: (matched, seen)} for each filtered calendar).

    Raises:
        SystemExit: with code 2, when the calendar reader is missing or the Akonadi export fails.

    """
    try:
        stats: dict[str, tuple[int, int]] = {}
        occs = occurrences(
            cols,
            start=today().isoformat(),
            window=f"{days}d",
            reading=Reading(
                helper=helper,
                includes={label: c.include for label, c in cals.items() if c.include},
                stats=stats,
            ),
        )
    except FileNotFoundError as e:
        say(f"ERROR: {e}")
        raise SystemExit(2) from e
    except CalendarError as e:
        # The helper refuses (nemik:W193) when Akonadi is not running; say what it said, not a
        # traceback.
        why = e.stdout.strip() or e.stderr.strip() or f"exit {e.returncode}"
        say(f"ERROR: the calendar export failed: {why.splitlines()[-1]}")
        raise SystemExit(2) from e
    return occs, stats


def _with_waiters(occs: list[Occurrence], eg: Graph) -> list[Occurrence]:
    """Each occurrence with the cards waiting on it, as sorted refs in `waiting`.

    Returns:
        The occurrences in order, each a copy that carries its waiters.

    """
    rows: list[Occurrence] = []
    for o in occs:
        ev = o.event()
        row = o.copy()
        row.waiting = sorted(
            ref(n)
            for n, _, t in eg.triples((None, NEMIK.waitsFor, None))
            if str(t) == ev
        )
        rows.append(row)
    return rows


def days_main(argv: list[str] | None = None, g: Graph | None = None) -> None:
    """nemik-days: the next N days of the operator's opted-in calendars, each with its waiters.

    A separate command, not a flag on nemik-operator (nemik:W161): nemik-serve runs nemik-operator
    for its Tools panel, so anything nemik-operator can reach is on the served path. This module is
    reachable from no served module (tests/test_calendar_boundary.py).

    A missing calendar reader or a failed Akonadi export exits with code 2 (_export raises it).

    """

    class Options(argparse.Namespace):
        """The parsed command line of nemik-days (nemik:W1187)."""

        days: int
        root: Path
        calendars: Path
        helper: Path
        json: bool
        no_dedupe: bool

    ap = argparse.ArgumentParser(
        prog="nemik-days", description=(days_main.__doc__ or "").splitlines()[0]
    )
    ap.add_argument(
        "days", type=int, nargs="?", default=7, help="how many days ahead (default 7)"
    )
    ap.add_argument("--root", type=Path, default=default_root(), help="~/github")
    ap.add_argument(
        "--calendars", type=Path, default=DEFAULT_CONFIG, help="calendars.toml"
    )
    ap.add_argument(
        "--helper",
        type=Path,
        default=DEFAULT_HELPER,
        help="the nemik-akonadi-tasks binary",
    )
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--no-dedupe",
        action="store_true",
        help="list every calendar's copy of an entry that repeats across calendars (nemik:W191)",
    )
    args = ap.parse_args(argv, namespace=Options())
    cals = load_calendars(args.calendars)
    cols = {label: c.name for label, c in cals.items()}
    if not cols:
        say(f"no calendar opted in ({args.calendars})")
        return
    if g is None:
        g = Graph()
        for _, qg, _ in survey(args.root, check=False):
            if qg is not None:
                g += qg
    occs, stats = _export(args.days, args.helper, cols, cals)
    rows = _with_waiters(occs, event_graph(occs, g))
    if not args.no_dedupe:
        rows = dedupe(rows)
    # nemik:W190: a filtered calendar reports what its filter kept. "0 of N matched" says the filter
    # ate the day, not that the day is free.
    report = [
        f"filter {label}: {stats[label][0]} of {stats[label][1]} matched"
        + (
            " (nothing matched: that is the filter, not a free day)"
            if stats[label][0] == 0 and stats[label][1]
            else ""
        )
        for label, c in cals.items()
        if c.include and label in stats
    ]
    if args.json:
        published = [d.fields() for d in rows]
        say(json.dumps(published, indent=2))  # unchanged for existing readers
        for line in report:
            warn(line)
        return
    say(f"next {args.days} days ({len(rows)})")
    for d in rows:
        waits = f"  <- {', '.join(d.waiting)}" if d.waiting else ""
        also = f"  [also: {', '.join(d.also)}]" if d.also else ""
        say(
            f"  {(d.start or '')[:16]:16} {d.label:10} "
            f"{(d.summary or '')[:60]}{also}{waits}"
        )
    for line in report:
        say(f"  {line}")
