# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W233: read luthen's host-apply export, the marks the host leaves on itself.

luthen-observability EXPORTS `host-apply.json` (luthen-observability:W665, `python -m
checks.host_apply_export`); nemik READS it and never writes or executes anything from it:

    {version: 1, as_of, kinds: {<kind>: {effect, restarts: [{unit, verb}]}},
     rows: [{id, activate: <kind>, after: [row ids], applied: {at, digest} | null}]}

- A row points at its kind, so "what replacing var-lib-rancher.mount restarts" is a walk: row, kind,
  units. The export carries no argv: those are root commands nemik never runs.
- `after` is EMPTY today because files.json states no ordering. An empty `after` is read as ordering
  UNKNOWN, never as independent, unless the export says otherwise (`ordering`): absent is not clean.
- `applied` is null when the live file does not equal its declared source, and also when the row
  could not be observed. Null is never read as applied.
- The export is a mark with an `as_of`: older than `MAX_AGE_SECONDS` it is stale, and a stale
  export proves nothing (the same decay as every other fact, nemik:W236).

A malformed export is reported in `problems`, not repaired and not silently partial.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from mikemol.procrun.proc import Completed, TimeoutExpired, capture

from nemik.marks import MAX_AGE_SECONDS

EXPORT = "host-apply.json"
# A waypoint cites a row as `host:<id>` (nemik:W256); the id is the row's key in the export.
HOST_REF = re.compile(r"host:([A-Za-z0-9][A-Za-z0-9._@-]*)")
EFFECTS = frozenset(
    {
        "install",
        "reload",
        "restart",
        "enable-timer",
        "start-heavy",
        "next-boot",
        "package",
        "tmpfiles",
        "other",
    }
)
VERBS = frozenset({"restart", "try-restart", "start", "enable-now", "reload"})
LUTHEN = "luthen-observability"
EXPORTER = "checks.host_apply_export"
EXPORTER_TIMEOUT_S = 60


# nemik:W2185 (codon paydown, option A of nemik:W567): the three records below were frozen
# dataclasses. dataclasses, field and a decorator with arguments are three Codon walls, and the
# decorator generated __init__, __eq__ and __hash__: they are written out here as a plain annotated
# class with an explicit __init__ and __eq__ and __hash__ over the same fields. The records are
# built once by `parse` and only read after, so they are treated as immutable by convention (the
# dataclass raised on assignment; nothing here assigns).


class Kind:
    """What activating one kind does: its effect class and the units it touches, in order."""

    effect: str
    restarts: tuple[tuple[str, str], ...]

    def __init__(self, effect: str, restarts: tuple[tuple[str, str], ...]) -> None:
        """Hold the effect class and the restart units in order."""
        self.effect = effect
        self.restarts = restarts

    def __eq__(self, other: object) -> bool:
        """Say whether another Kind has the same effect and restarts.

        Returns:
            True when `other` is a Kind with equal effect and restarts.

        """
        return (
            isinstance(other, Kind)
            and self.effect == other.effect
            and self.restarts == other.restarts
        )

    def __hash__(self) -> int:
        """Hash the fields that __eq__ compares.

        Returns:
            The hash of the effect and the restarts.

        """
        return hash((self.effect, self.restarts))


class Row:
    """One declared host file: its kind, what it must follow, and whether the live file matches."""

    id: str
    activate: str
    after: tuple[str, ...]
    applied: tuple[str, str] | None
    unobservable: bool

    def __init__(
        self,
        row_id: str,
        activate: str,
        after: tuple[str, ...],
        applied: tuple[str, str] | None,
    ) -> None:
        """Hold one row's id, kind, ordering and applied stamp; observable until marked not."""
        self.id = row_id
        self.activate = activate
        self.after = after
        self.applied = applied
        self.unobservable = False

    def __eq__(self, other: object) -> bool:
        """Say whether another Row has the same fields.

        Returns:
            True when `other` is a Row with equal fields.

        """
        return (
            isinstance(other, Row)
            and self.id == other.id
            and self.activate == other.activate
            and self.after == other.after
            and self.applied == other.applied
            and self.unobservable == other.unobservable
        )

    def __hash__(self) -> int:
        """Hash the fields that __eq__ compares.

        Returns:
            The hash of the row's fields.

        """
        return hash(
            (self.id, self.activate, self.after, self.applied, self.unobservable)
        )


class HostApply:
    """A parsed export. `problems` names everything that was malformed or inconsistent."""

    as_of: str
    kinds: dict[str, Kind]
    rows: dict[str, Row]
    ordering: str
    problems: tuple[str, ...]

    def __init__(
        self,
        as_of: str,
        kinds: dict[str, Kind],
        rows: dict[str, Row],
        ordering: str,
        problems: tuple[str, ...] = (),
    ) -> None:
        """Hold the parsed export: its stamp, kinds, rows, ordering and problems."""
        self.as_of = as_of
        self.kinds = kinds
        self.rows = rows
        self.ordering = ordering
        self.problems = problems

    def __eq__(self, other: object) -> bool:
        """Say whether another HostApply has the same fields.

        Returns:
            True when `other` is a HostApply with equal fields.

        """
        return (
            isinstance(other, HostApply)
            and self.as_of == other.as_of
            and self.kinds == other.kinds
            and self.rows == other.rows
            and self.ordering == other.ordering
            and self.problems == other.problems
        )

    def __hash__(self) -> int:
        """Hash the scalar fields; equal exports have equal hashes (the dict fields are left out).

        Returns:
            The hash of the stamp, the ordering and the problems.

        """
        return hash((self.as_of, self.ordering, self.problems))


def _dict(value: object) -> dict[str, object]:
    return {str(k): v for k, v in value.items()} if isinstance(value, dict) else {}


def _loads(text: str) -> object:
    value: object = json.loads(text)
    return value


def _list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _kind(name: str, raw: object, problems: list[str]) -> Kind:
    body = _dict(raw)
    effect = str(body.get("effect"))
    if effect not in EFFECTS:
        problems.append(f"kind {name}: unknown effect {effect!r}")
    restarts: list[tuple[str, str]] = []
    for item in _list(body.get("restarts")):
        step = _dict(item)
        unit, verb = str(step.get("unit")), str(step.get("verb"))
        if verb not in VERBS:
            problems.append(f"kind {name}: unit {unit} has unknown verb {verb!r}")
        restarts.append((unit, verb))
    return Kind(effect, tuple(restarts))


def _row(raw: object, kinds: dict[str, Kind], problems: list[str]) -> Row | None:
    body = _dict(raw)
    ident = body.get("id")
    if not isinstance(ident, str) or not ident:
        problems.append("a row has no id")
        return None
    activate = str(body.get("activate"))
    if activate not in kinds:
        problems.append(f"row {ident}: activates unknown kind {activate!r}")
    applied = _dict(body.get("applied"))
    stamp = (str(applied.get("at")), str(applied.get("digest"))) if applied else None
    after = tuple(str(x) for x in _list(body.get("after")))
    # An absent flag (an export older than luthen's W680) reads as observable, the old behaviour.
    made = Row(ident, activate, after, stamp)
    made.unobservable = body.get("unobservable") is True
    return made


def parse(doc: object) -> HostApply:
    """Parse an export document.

    Returns:
        the export, with every malformed part named in `problems`.

    Raises:
        ValueError: when the document is not a version 1 export at all.

    """
    body = _dict(doc)
    if body.get("version") != 1:
        msg = f"not a host-apply export v1 (version {body.get('version')!r})"
        raise ValueError(msg)
    problems: list[str] = []
    kinds = {
        name: _kind(name, raw, problems)
        for name, raw in _dict(body.get("kinds")).items()
    }
    rows: dict[str, Row] = {}
    parsed: list[Row] = []
    for raw in _list(body.get("rows")):
        row = _row(raw, kinds, problems)
        if row is None:
            continue
        if row.id in rows:
            problems.append(f"row {row.id}: duplicate id")
        rows[row.id] = row
        parsed.append(row)
    for row in parsed:
        problems.extend(
            f"row {row.id}: after names unknown row {a}"
            for a in row.after
            if a not in rows
        )
    stated = body.get("ordering") != "none" and any(r.after for r in rows.values())
    return HostApply(
        str(body.get("as_of")),
        kinds,
        rows,
        "stated" if stated else "none",
        tuple(problems),
    )


def load_file(root: Path) -> HostApply | None:
    """Read `<root>/host-apply.json` and nothing else.

    A survey runs on every command and must not start a subprocess, so it reads this way.

    Returns:
        the export, or None when there is no file.

    Raises:
        ValueError: when what was read is not a version 1 export.

    """
    path = Path(root) / EXPORT
    try:
        if not path.exists():
            return None
        return parse(_loads(path.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"host-apply export unreadable: {exc}"
        raise ValueError(msg) from exc


def load(root: Path) -> HostApply | None:
    """Read `<root>/host-apply.json`, else run luthen's exporter from its venv.

    The same two sources, in the same order, as nemik's liveness read (`nemik.wake.read_liveness`).

    Returns:
        the export, or None when there is neither a file nor a runnable exporter.

    Raises:
        ValueError: when what was read is not a version 1 export.

    """
    read = load_file(root)
    if read is not None:
        return read
    done: Completed | None = None
    try:
        done = _run_exporter(root)
        if done is not None and done.returncode == 0:
            return parse(_loads(done.stdout))
    except (OSError, json.JSONDecodeError, TimeoutExpired) as exc:
        msg = f"host-apply export unreadable: {exc}"
        raise ValueError(msg) from exc
    if done is not None:
        msg = f"host-apply export unreadable: exporter exited {done.returncode}"
        raise ValueError(msg)
    return None


def _run_exporter(root: Path) -> Completed | None:
    """Run luthen's exporter from its venv, when it is installed.

    Returns:
        The finished process, or None when the exporter has no venv.

    """
    luthen = root / LUTHEN
    python = luthen / ".venv" / "bin" / "python"
    if not python.exists():
        return None
    return capture(
        [str(python), "-m", EXPORTER], cwd=luthen, timeout=EXPORTER_TIMEOUT_S
    )


def restarts_of(export: HostApply, row_id: str) -> list[tuple[str, str]]:
    """Walk row, kind, units: what activating this row touches.

    Returns:
        (unit, verb) in the export's order; empty for an unknown row or a kind that touches none.

    """
    row = export.rows.get(row_id)
    kind = export.kinds.get(row.activate) if row else None
    return list(kind.restarts) if kind else []


def effect_of(export: HostApply, row_id: str) -> str | None:
    """Name the effect class of a row's kind (`start-heavy` is what a hold must refuse).

    Returns:
        the effect, or None for an unknown row or kind.

    """
    row = export.rows.get(row_id)
    kind = export.kinds.get(row.activate) if row else None
    return kind.effect if kind else None


def fact(export: HostApply, row_id: str, now: str) -> dict[str, object] | None:
    """Give the witness fact for a row: `input.apply[<id>]` (nemik:W233).

    `applied` is true only when the row carries an applied mark AND the export is fresh AND
    well-formed; a null mark, an unknown kind or a stale export never read as applied. A row the
    exporter could not read (`unobservable`, luthen's W680: its path is root-only to the
    unprivileged exporter) is neither applied nor pending: it is UNKNOWN, and the witness observer
    reports it as such (nemik:W259).

    Returns:
        {applied, unobservable, at, digest, as_of, stale}, or None when the row does not exist (an
        unresolved citation, never a pass).

    """
    row = export.rows.get(row_id)
    if row is None:
        return None
    try:
        age = (
            datetime.fromisoformat(now) - datetime.fromisoformat(export.as_of)
        ).total_seconds()
    except (ValueError, TypeError):
        age = float("inf")
    stale = age > MAX_AGE_SECONDS
    at, digest = row.applied or (None, None)
    return {
        "applied": row.applied is not None and not stale and not export.problems,
        "unobservable": row.unobservable,
        "at": at,
        "digest": digest,
        "as_of": export.as_of,
        "stale": stale,
    }
