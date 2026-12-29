# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W129: when a waypoint's alarm fires, as one UTC instant, and the command that tells of it.

mtools stores each alarm as an RFC 5545 TRIGGER (mtools:W279), next to the times it counts from
(dtstart, due; mtools:W300). mtools also resolves a trigger to its instant (timevalue.fires_at,
mtools:W308), so nemik does no time arithmetic of its own (nemik:W146). This module fixes nemik's
one choice: an all-day DATE anchor counts from local midnight in the host's zone, which is the
operator's zone and matches how a calendar shows an all-day item.
Recurrence (RRULE, mtools:W309/W310) is expanded here (fires_between, nemik:W145).

nemik:W3265: nemik-wake's entry point stands here too, over nemik.wake, which reports the roster and
the alarms. It is the one command that needs both, and the modules that take the roster from
nemik.wake (the view, the gauges, the history) do not load the calendar libraries with it.
"""

from __future__ import annotations

import operator
import re
from datetime import UTC, date, datetime, time, timedelta

from dateutil.rrule import rrulestr
from mikemol.pathsforward.timevalue import duration, parse
from mikemol.pathsforward.timevalue import fires_at as _fires_at
from rdflib import Graph
from rdflib.namespace import DCTERMS

from nemik._typing import TYPE_CHECKING
from nemik.check import survey
from nemik.index import NEMIK, OSLC_CM
from nemik.schedule import Schedule
from nemik.vocab import BASE
from nemik.wake import AWAKE, parse_args, report

if TYPE_CHECKING:
    from rdflib.term import Node

    from nemik.wake import Alarm, Liveness

__all__ = ["duration", "fired_alarms", "fires_at", "fires_between", "recurrence_id"]


def fires_at(trigger: str, dtstart: str = "", due: str = "") -> datetime | None:
    """Give the UTC instant `trigger` fires, or None when its anchor is unset.

    Returns:
        The instant in UTC, or None when the DTSTART or DUE the trigger counts from is unset.

    """
    # An aware datetime always has a tzinfo; the fallback only satisfies the type.
    host_zone = datetime.now().astimezone().tzinfo or UTC
    return _fires_at(trigger, dtstart, due, day_zone=host_zone)


def _datetime(when: datetime | date) -> datetime:
    """Return an occurrence as a datetime, the form a zoned or instant DTSTART needs.

    Returns:
        `when`, unchanged.

    Raises:
        TypeError: when `when` is a bare date.

    """
    if not isinstance(when, datetime):
        msg = f"a zoned or instant DTSTART needs a datetime occurrence, not {when!r}"
        raise TypeError(msg)
    return when


def recurrence_id(when: datetime | date, dtstart: str) -> str:
    """Give an occurrence's RECURRENCE-ID in DTSTART's own form, the key mtools:W310 uses.

    Returns:
        TZID=<zone>:<local time> for a zoned DTSTART, a bare date for a date DTSTART, else the
        UTC instant with a trailing Z.

    """
    if dtstart.startswith("TZID="):
        zone = dtstart.removeprefix("TZID=").partition(":")[0]
        return f"TZID={zone}:{_datetime(when).strftime('%Y%m%dT%H%M%S')}"
    if re.fullmatch(r"\d{8}", dtstart):
        return when.strftime("%Y%m%d")
    return _datetime(when).astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def fires_between(
    trigger: str,
    start: datetime,
    end: datetime,
    schedule: Schedule | None = None,
    done: dict[str, str] | None = None,
) -> list[tuple[datetime, str]]:
    """Every (UTC instant, RECURRENCE-ID) in [start, end) at which `trigger` fires (nemik:W145).

    Without a rule: the one instant, RECURRENCE-ID "". With one (mtools:W309): each occurrence of
    the rule from DTSTART shifts the trigger by its distance from DTSTART (a DUE-relative trigger
    too, since an occurrence's DUE moves with its start), except occurrences that are EXDATEs or
    completed (`done`, mtools:W310's {RECURRENCE-ID: COMPLETED}). An absolute trigger fires once.

    Returns:
        The (UTC instant, RECURRENCE-ID) pairs in [start, end), empty when the trigger has no
        anchor to count from.

    """
    plan = schedule or Schedule()
    dtstart, rrule = plan.dtstart, plan.rrule
    base = fires_at(trigger, dtstart, plan.due)
    if base is None:
        return []
    if not rrule or trigger.startswith("VALUE=DATE-TIME:"):
        return [(base, "")] if start <= base < end else []

    first = parse(dtstart).when
    anchor = (
        first
        if isinstance(first, datetime)
        else datetime.combine(first, time(0)).astimezone()
    )
    offset = base - anchor  # where the trigger sits relative to each occurrence's start
    skip_at = {
        (
            w
            if isinstance(w := parse(x).when, datetime)
            else datetime.combine(w, time(0)).astimezone()
        )
        for x in plan.exdates
    }
    out = []
    # Occurrences whose firing can fall in the window: shift the window back by the offset.
    for occ in rrulestr(rrule, dtstart=anchor).between(
        start - offset - timedelta(seconds=1), end - offset, inc=True
    ):
        rid = recurrence_id(occ if isinstance(first, datetime) else occ.date(), dtstart)
        if occ in skip_at or rid in (done or {}):
            continue
        at = (occ + offset).astimezone(UTC)
        if start <= at < end:
            out.append((at, rid))
    return out


def fired_alarms(
    g: Graph, start: datetime, end: datetime, liveness: Liveness
) -> list[Alarm]:
    """Every alarm that fired in [start, end) on an open waypoint, oldest first (nemik:W149).

    Alarms live on waypoints (mtools:W279), with their anchors (W300) and recurrence (W309/W310);
    fires_between resolves each to its instants. The owner's liveness says who can act on it now.

    Returns:
        The fired alarms, oldest first; a bad alarm is an error row.

    """

    def val(n: Node, p: Node) -> str:
        return str(g.value(n, p) or "")

    out: list[Alarm] = []
    for n in sorted(set(g.subjects(NEMIK.alarm, None)), key=str):
        if (n, OSLC_CM.state, NEMIK.Done) in g:
            continue
        repo, _, sym = str(n).removeprefix(BASE).partition("/")
        rec = liveness.get(repo)
        state = "unknown" if rec is None else AWAKE.get(rec.get("verdict", ""), "idle")
        for trig in sorted(str(t) for t in g.objects(n, NEMIK.alarm)):
            try:
                hits = fires_between(
                    trig,
                    start,
                    end,
                    schedule=Schedule(
                        dtstart=val(n, NEMIK.dtstart),
                        due=val(n, NEMIK.due),
                        rrule=val(n, NEMIK.rrule),
                        exdates=sorted(str(x) for x in g.objects(n, NEMIK.exdate)),
                    ),
                    done={str(r): "" for r in g.objects(n, NEMIK.occurrenceDone)},
                )
            # One bad alarm (a hand-edited queue) must not hide the rest. What a bad one raises: the
            # RFC 5545 and RRULE parsers' ValueError, a naive-versus-aware TypeError, a year out of
            # range.
            except (ValueError, TypeError, OverflowError) as e:
                out.append(
                    {
                        "ref": f"{repo}:{sym}",
                        "repo": repo,
                        "trigger": trig,
                        "error": str(e),
                        "state": state,
                        "at": "",
                        "recurrence_id": "",
                        "title": val(n, DCTERMS.title),
                    }
                )
                continue
            out += [
                {
                    "ref": f"{repo}:{sym}",
                    "repo": repo,
                    "trigger": trig,
                    "at": at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "recurrence_id": rid,
                    "state": state,
                    "title": val(n, DCTERMS.title),
                }
                for at, rid in hits
            ]
    # nemik:W168: an owner with a live session (awake or idle) gets a line ready to send as is: the
    # first line stands alone (the recipient previews only it) and cites the waypoint. An asleep or
    # unknown owner gets none; waking it is the roster's job (nemik:W151).
    for a in out:
        if a["state"] in {"awake", "idle"} and not a.get("error"):
            occ = f" (occurrence {a['recurrence_id']})" if a["recurrence_id"] else ""
            a["message"] = (
                f"nemik → {a['repo']}: alarm on {a['ref']} fired at {a['at']}{occ}: {a['title']}\n"
                f"Trigger {a['trigger']}, as stored on the waypoint. Act on it, or move the alarm."
            )
    return sorted(out, key=operator.itemgetter("at", "ref", "trigger"))


def fired_within(g: Graph, start: float, end: float, liveness: Liveness) -> list[Alarm]:
    """Find what fired_alarms finds, for a window in unix seconds, as nemik.wake gives it.

    Returns:
        The alarms that fired in [start, end), oldest first.

    """
    since, until = (datetime.fromtimestamp(at, UTC) for at in (start, end))
    return fired_alarms(g, since, until, liveness)


def main(argv: list[str] | None = None, g: Graph | None = None) -> None:
    """Run nemik-wake: print the roster of workstreams, or with --alarms the alarms that fired.

    Args:
        argv: the command line, or None for sys.argv.
        g: a graph to read instead of surveying the root.

    """
    args = parse_args(argv)
    if g is None:
        g = Graph()
        if not args.series_only and not args.sent:
            for _, qg, _ in survey(args.root, check=False):
                if qg is not None:
                    g += qg
    report(args, g, fired_within)
