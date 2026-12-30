# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W157: calendars exported by the helper, read through mikemol-ics, temp files removed."""

import json
import os
import stat
from datetime import date
from pathlib import Path

import installed
import pytest
from rdflib import Graph, Literal

from nemik.adapter import NEMIK, OSLC_CM, STATE, waypoint_uri
from nemik.calendars import (
    Calendar,
    CalendarError,
    Occurrence,
    Reading,
    days_main,
    dedupe,
    event_graph,
    load_calendars,
    load_collections,
    occurrences,
    venv_ics,
)

TWO_EVENTS = 2
EXIT_REFUSED = 2

ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n"
    "BEGIN:VEVENT\r\nUID:a@t\r\nDTSTAMP:20261001T000000Z\r\n"
    "DTSTART:20261003T150000Z\r\nDTEND:20261003T160000Z\r\n"
    "SUMMARY:dentist\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
)


def _helper(tmp_path: Path, *, fail: bool = False, text: str = ICS) -> Path:
    """Stand in for nemik-akonadi-tasks --export-calendar NAME --out FILE.

    Returns:
        The path of the executable stand-in helper.

    """
    src = tmp_path / "src.ics"
    src.write_text(text, newline="")
    h = tmp_path / "helper"
    h.write_text(
        f'#!/bin/sh\n{"exit 2" if fail else ""}\ncp {src} "$4"\necho "$4" >> {tmp_path}/seen\n'
    )
    h.chmod(h.stat().st_mode | stat.S_IXUSR)
    return h


@pytest.fixture()
def ics(monkeypatch: pytest.MonkeyPatch) -> str:
    """Give the venv's mikemol-ics, with the environment it needs under bazel (PYTHONHOME).

    Returns:
        The command that runs the venv's mikemol-ics.

    """
    for k, v in installed.bin_env()[1].items():
        monkeypatch.setenv(k, v)
    return installed.script("mikemol-ics")[0]


def test_occurrences_are_read_and_the_export_is_deleted(
    tmp_path: Path, ics: str
) -> None:
    """The helper's export is read into occurrences, and no copy of the calendar is left."""
    got = occurrences(
        {"home": "Personal"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path),
            ics=ics,
        ),
    )
    assert [(r.label, r.uid, r.summary) for r in got] == [("home", "a@t", "dentist")]
    exported = Path((tmp_path / "seen").read_text().strip())
    assert not exported.exists()
    assert not exported.parent.exists()


def test_a_failed_export_raises_rather_than_reading_as_a_free_day(
    tmp_path: Path, ics: str
) -> None:
    """A helper that fails raises, so a failed export never reads as a free day."""
    with pytest.raises(CalendarError):
        occurrences(
            {"home": "Personal"},
            start="2026-10-01",
            reading=Reading(
                helper=_helper(tmp_path, fail=True),
                ics=ics,
            ),
        )


def test_config_opts_calendars_in(tmp_path: Path) -> None:
    """A missing config is no calendars, a table lists them, and a bad entry is refused."""
    assert load_collections(tmp_path / "missing.toml") == {}
    p = tmp_path / "calendars.toml"
    p.write_text('[calendars]\nhome = "Personal"\nwork = "Shift schedule"\n')
    assert load_collections(p) == {"home": "Personal", "work": "Shift schedule"}
    p.write_text('[calendars]\n"Home Cal" = "Personal"\n')
    with pytest.raises(ValueError, match="bad entry"):
        load_collections(p)


def _row(
    label: str, start: str, summary: str, waiting: tuple[str, ...] | list[str] = ()
) -> Occurrence:
    """Make the row of an event that has no end.

    Returns:
        The row, its waiters in the order given.

    """
    row = Occurrence(label, start, summary)
    row.uid = "u"
    row.all_day = False
    row.recurrence_id = start
    row.waiting = list(waiting)
    return row


def test_events_become_nodes_and_cal_refs_wait_on_the_next_occurrence() -> None:
    """Each occurrence becomes an event node, and a cal: reference waits on the next one."""
    occs = [
        _row("home", "2026-10-03T15:00:00+00:00", "dentist"),
        _row("home", "2026-10-10T15:00:00+00:00", "dentist"),
    ]
    q = Graph()
    w = waypoint_uri("life", "W9")
    q.add((w, OSLC_CM.state, STATE["blocked"]))
    q.add((w, NEMIK.blockedOn, Literal("cal:home/u")))
    g = event_graph(occs, q)
    assert len(set(g.subjects(None, NEMIK.Event))) == TWO_EVENTS
    assert [str(t) for t in g.objects(w, NEMIK.waitsFor)] == [
        "urn:nemik:cal:home/u/2026-10-03T15:00:00+00:00"
    ]


def test_an_event_with_no_recurrence_id_is_named_by_its_start() -> None:
    """The reader leaves the id out of an event that does not recur."""
    row = Occurrence("home", "2026-10-03", None)
    row.uid = "a@t"
    assert row.event() == "urn:nemik:cal:home/a@t/2026-10-03"


@pytest.mark.usefixtures("ics")
def test_operator_lists_the_next_days_with_waiters(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """nemik:W160/W161: nemik-days N, from opted-in calendars only."""
    monkeypatch.setattr("nemik.calendars.today", lambda: date(2026, 10, 1))
    monkeypatch.setenv("PATH", str(installed.bin_env()[0]) + ":" + os.environ["PATH"])
    g = Graph()
    w = waypoint_uri("life", "W9")
    g.add((w, OSLC_CM.state, STATE["blocked"]))
    g.add((w, NEMIK.blockedOn, Literal("cal:home/a@t")))
    cfg = tmp_path / "calendars.toml"
    days_main(["14", "--calendars", str(cfg), "--helper", str(_helper(tmp_path))], g)
    assert "no calendar opted in" in capsys.readouterr().out
    cfg.write_text('[calendars]\nhome = "Personal"\n')
    days_main(["14", "--calendars", str(cfg), "--helper", str(_helper(tmp_path))], g)
    out = capsys.readouterr().out
    assert "dentist" in out
    assert "<- life:W9" in out


def test_the_reader_is_found_in_nemiks_own_venv_not_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """life-82, 2026-10-02: .venv/bin/nemik-days run without the venv on PATH could not find ics.

    It could not find mikemol-ics. The default is the venv's own copy; a missing reader is a stated
    refusal.
    """
    for k, v in installed.bin_env()[1].items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("PATH", "/usr/bin:/bin")  # the venv is not on PATH
    got = occurrences(
        {"home": "Personal"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path),
        ),
    )
    assert [r.uid for r in got] == ["a@t"]
    assert venv_ics().endswith("/mikemol-ics")
    with pytest.raises(FileNotFoundError, match="calendar reader"):
        occurrences(
            {"home": "Personal"},
            start="2026-10-01",
            reading=Reading(
                helper=_helper(tmp_path),
                ics=str(tmp_path / "nope"),
            ),
        )


@pytest.mark.usefixtures("ics")
def test_a_refusing_helper_is_reported_not_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W193: the Akonadi helper refuses when Akonadi is down; nemik-days says so, exit 2."""
    h = tmp_path / "helper"
    h.write_text(
        "#!/bin/sh\n"
        "echo 'ERROR: akonadi is not running on this session bus; refusing to start it from here'\n"
        "exit 2\n"
    )
    h.chmod(0o755)
    cfg = tmp_path / "calendars.toml"
    cfg.write_text('[calendars]\nhome = "Personal"\n')
    with pytest.raises(SystemExit) as e:
        days_main(
            ["3", "--calendars", str(cfg), "--helper", str(h)],
            Graph(),
        )
    assert e.value.code == EXIT_REFUSED
    out = capsys.readouterr().out
    assert "refusing to start it" in out
    assert "Traceback" not in out


CHORES = "\r\n".join(
    ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//t//EN"]
    + [
        line
        for i, summary in enumerate(
            ["Trash: Mike", "Dishes: Pascal", "Supper: Pascal", "Lunch: Sam"]
        )
        for line in (
            "BEGIN:VEVENT",
            f"UID:c{i}@t",
            "DTSTAMP:20261001T000000Z",
            f"DTSTART:2026100{3 + i}T150000Z",
            f"DTEND:2026100{3 + i}T160000Z",
            f"SUMMARY:{summary}",
            "END:VEVENT",
        )
    ]
    + ["END:VCALENDAR", ""]
)


def test_calendar_entries_take_a_name_or_a_table_and_a_typo_fails(
    tmp_path: Path,
) -> None:
    """nemik:W190 (life:W31): `label = "Name"` still works; `{ name, include }` adds the filter.

    An unknown key (a typo'd `includes` would silently mean "no filter") and a bad include fail.
    """
    p = tmp_path / "calendars.toml"
    p.write_text(
        '[calendars]\nhome = "Personal"\n'
        'chores = { name = "Chores", include = ["Mike", "Supper: Pascal"] }\n'
    )
    assert load_calendars(p) == {
        "chores": Calendar("Chores", ("Mike", "Supper: Pascal")),
        "home": Calendar("Personal"),
    }
    assert load_collections(p) == {"chores": "Chores", "home": "Personal"}
    for bad in (
        'chores = { name = "Chores", includes = ["Mike"] }',
        'chores = { name = "Chores", include = "Mike" }',
        'chores = { name = "Chores", include = [""] }',
        'chores = { include = ["Mike"] }',
    ):
        p.write_text(f"[calendars]\n{bad}\n")
        with pytest.raises(ValueError, match="bad entry"):
            load_calendars(p)


def test_include_keeps_case_sensitive_substring_matches_and_counts_both_ways(
    tmp_path: Path, ics: str
) -> None:
    """An include list keeps case-sensitive substring matches and counts matched and all."""
    got_all: dict[str, tuple[int, int]] = {}
    occurrences(
        {"chores": "Chores"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path, text=CHORES),
            ics=ics,
            stats=got_all,
        ),
    )
    assert got_all == {"chores": (4, 4)}  # no include: everything
    stats: dict[str, tuple[int, int]] = {}
    got = occurrences(
        {"chores": "Chores"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path, text=CHORES),
            ics=ics,
            includes={"chores": ("Mike", "Supper: Pascal")},
            stats=stats,
        ),
    )
    assert [r.summary for r in got] == [
        "Trash: Mike",
        "Supper: Pascal",
    ]
    assert stats == {"chores": (2, 4)}
    none: dict[str, tuple[int, int]] = {}
    assert not occurrences(
        {"chores": "Chores"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path, text=CHORES),
            ics=ics,
            includes={"chores": ("mike",)},
            stats=none,
        ),
    )  # case-sensitive: "mike" is not "Mike"
    assert none == {"chores": (0, 4)}


@pytest.mark.usefixtures("ics")
def test_a_filter_that_matches_nothing_is_reported_not_read_as_a_free_day(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A filter that matches nothing is reported in the output, never read as a free day."""
    # The window starts today: pin it so the fixture dates stay inside it.
    monkeypatch.setattr("nemik.calendars.today", lambda: date(2026, 10, 1))

    cfg = tmp_path / "calendars.toml"
    cfg.write_text('[calendars]\nchores = { name = "Chores", include = ["Nobody"] }\n')
    days_main(
        [
            "14",
            "--calendars",
            str(cfg),
            "--helper",
            str(_helper(tmp_path, text=CHORES)),
        ],
        Graph(),
    )
    out = capsys.readouterr().out
    assert "next 14 days (0)" in out
    assert "filter chores: 0 of 4 matched" in out
    assert "not a free day" in out


def test_dedupe_merges_across_calendars_never_within_one() -> None:
    """nemik:W191: the same entry in two calendars is one row naming the other.

    Two identical entries in one calendar are two real events; waiters from both copies are kept.
    """
    rows = [
        _row("household", "2026-10-05T09:00", "Trash: Mike", ["life:W9"]),
        _row("main", "2026-10-05T09:00", "Trash: Mike", ["life:W10"]),
        _row(
            "main", "2026-10-05T09:00", "Trash: Mike"
        ),  # a third copy, in a calendar already represented
        _row("main", "2026-10-05T09:00", "Dishes: Pascal"),
        _row("main", "2026-10-06T09:00", "Dishes: Pascal"),
        _row("chores", "2026-10-06T09:00", "Dishes: Pascal"),
        _row("chores", "2026-10-06T09:00", "Dishes: Pascal"),
    ]  # two real events in ONE calendar
    got = dedupe(rows)
    assert [(r.label, r.summary, r.also) for r in got] == [
        ("household", "Trash: Mike", ["main"]),
        ("main", "Trash: Mike", []),
        ("main", "Dishes: Pascal", []),
        ("main", "Dishes: Pascal", ["chores"]),
        ("chores", "Dishes: Pascal", []),
    ]
    assert got[0].waiting == ["life:W10", "life:W9"]  # both copies' waiters
    assert rows[0].also == []  # the input is not mutated
    assert rows[0].waiting == ["life:W9"]


@pytest.mark.usefixtures("ics")
def test_days_dedupes_across_calendars_and_no_dedupe_shows_all(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The days list merges the same entry across calendars, and --no-dedupe shows all."""
    monkeypatch.setattr("nemik.calendars.today", lambda: date(2026, 10, 1))
    cfg = tmp_path / "calendars.toml"
    cfg.write_text(
        '[calendars]\nhousehold = "A"\nmain = "B"\n'
    )  # the stand-in exports the same ICS for both
    base = [
        "14",
        "--calendars",
        str(cfg),
        "--helper",
        str(_helper(tmp_path, text=CHORES)),
    ]
    g = Graph()
    days_main(base, g)
    out = capsys.readouterr().out
    assert "next 14 days (4)" in out
    assert "[also: main]" in out
    days_main([*base, "--no-dedupe"], g)
    assert "next 14 days (8)" in capsys.readouterr().out


@pytest.mark.usefixtures("ics")
def test_the_json_rows_keep_their_keys_and_their_order(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """nemik:W3352: a field that the event leaves out is null, and `also` is there only when set."""
    monkeypatch.setattr("nemik.calendars.today", lambda: date(2026, 10, 1))
    cfg = tmp_path / "calendars.toml"
    cfg.write_text('[calendars]\nhousehold = "A"\nmain = "B"\n')
    untitled = ICS.replace("SUMMARY:dentist\r\n", "")
    helper = str(_helper(tmp_path, text=untitled))
    base = ["14", "--json", "--calendars", str(cfg), "--helper", helper]
    row: dict[str, str | bool | list[str] | None] = {
        "label": "household",
        "uid": "a@t",
        "start": "2026-10-03T15:00:00+00:00",
        "end": "2026-10-03T16:00:00+00:00",
        "all_day": False,
        "summary": None,
        "recurrence_id": "2026-10-03T15:00:00+00:00",
        "waiting": [],
    }
    other = row.copy()
    other["label"] = "main"
    both = [row, other]
    days_main([*base, "--no-dedupe"], Graph())
    assert capsys.readouterr().out == json.dumps(both, indent=2) + "\n"
    row["also"] = ["main"]
    merged = [row]
    days_main(base, Graph())
    assert capsys.readouterr().out == json.dumps(merged, indent=2) + "\n"


def test_writing_is_opt_in_twice_and_a_calendar_is_read_only_by_default(
    tmp_path: Path,
) -> None:
    """nemik:W196 (life's ask): `write = true` AND `mirror = [repos]`; either alone is refused."""
    cfg = tmp_path / "calendars.toml"
    cfg.write_text(
        '[calendars]\nplain = "Chores"\n'
        'shared = { name = "Family", write = true, mirror = ["life", "mtools"] }\n'
    )
    got = load_calendars(cfg)
    assert got["plain"] == Calendar("Chores")  # read-only, nothing mirrored
    assert got["plain"].write is False
    assert got["plain"].mirror == ()
    assert got["shared"] == Calendar(
        "Family", (), write=True, mirror=("life", "mtools")
    )
    for entry, why in (
        ('{ name = "F", write = true }', "needs `mirror"),
        ('{ name = "F", mirror = ["life"] }', "needs `write = true`"),
        ('{ name = "F", write = true, mirror = [] }', "needs `mirror"),
        ('{ name = "F", write = true, mirror = ["a b"] }', "list of repo names"),
        ('{ name = "F", write = true, mirrors = ["life"] }', "only `name`"),
    ):
        cfg.write_text(f"[calendars]\nshared = {entry}\n")
        with pytest.raises(ValueError, match=why):
            load_calendars(cfg)
    cfg.write_text(
        '[calendars]\nshared = { name = "F", write = "yes", mirror = ["l"] }\n'
    )
    with pytest.raises(TypeError, match="true or false"):
        load_calendars(cfg)


def test_events_nemik_mirrored_are_not_read_back_as_the_operators_own(
    tmp_path: Path, ics: str
) -> None:
    """nemik:W196: a UID of nemik:<repo>:W<n> is nemik's own write.

    Reading it back would list each dated waypoint twice, so nemik-days skips it (and does not
    count it).
    """
    mixed = ICS.replace("END:VCALENDAR\r\n", "").replace(
        "UID:a@t", "UID:nemik:life:W9"
    ) + ICS.replace("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n", "")
    stats: dict[str, tuple[int, int]] = {}
    got = occurrences(
        {"home": "Personal"},
        start="2026-10-01",
        reading=Reading(
            helper=_helper(tmp_path, text=mixed),
            ics=ics,
            stats=stats,
        ),
    )
    assert [r.uid for r in got] == ["a@t"]
    assert stats == {"home": (1, 1)}
