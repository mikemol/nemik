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

nemik:W1713: this module compiles under the pinned Codon, so it reads JSON through nemik.tracker
and instants through nemik.marks. It runs nothing: luthen publishes the file, and
nemik.pacecli.export_dir says where it is for a root (nemik:W3162).
"""

import re

from nemik._typing import TYPE_CHECKING
from nemik.marks import MAX_AGE_SECONDS, UNREADABLE, epoch_seconds
from nemik.tracker import DICT, INT, LIST, STR, Tree, parse_tree

if TYPE_CHECKING:
    from pathlib import Path

EXPORT = "host-apply.json"
# A waypoint cites a row as `host:<id>` (nemik:W256); the id is the row's key in the export.
HOST_REF = re.compile(r"host:([A-Za-z0-9][A-Za-z0-9._@-]*)")
EFFECTS = [
    "install",
    "reload",
    "restart",
    "enable-timer",
    "start-heavy",
    "next-boot",
    "package",
    "tmpfiles",
    "other",
]
VERBS = ["restart", "try-restart", "start", "enable-now", "reload"]


class Kind:
    """What activating one kind does: its effect class and the units it touches, in order."""

    effect: str
    restarts: list[tuple[str, str]]

    def __init__(self, effect: str, restarts: list[tuple[str, str]]) -> None:
        """Hold the effect class and the (unit, verb) pairs in order."""
        self.effect = effect
        self.restarts = restarts


class Applied:
    """The mark of a row whose live file equals its declared source."""

    at: str
    digest: str

    def __init__(self, at: str, digest: str) -> None:
        """Hold when the row was applied and the digest of what was."""
        self.at = at
        self.digest = digest


class NotApplied:
    """A row with no applied mark."""

    why: str

    def __init__(self, why: str) -> None:
        """Hold PENDING, or UNOBSERVABLE when the exporter could not read the live file."""
        self.why = why


PENDING = "pending"
UNOBSERVABLE = "unobservable"


class Row:
    """One declared host file: its kind, what it must follow, and whether the live file matches."""

    name: str
    activate: str
    after: list[str]
    applied: Applied | NotApplied

    def __init__(
        self,
        name: str,
        activate: str,
        after: list[str],
        applied: Applied | NotApplied,
    ) -> None:
        """Hold one row's id, kind, ordering and applied mark."""
        self.name = name
        self.activate = activate
        self.after = after
        self.applied = applied


class HostApply:
    """A parsed export. `problems` names everything that was malformed or inconsistent."""

    as_of: str
    kinds: dict[str, Kind]
    rows: dict[str, Row]
    ordering: str
    problems: list[str]

    def __init__(self, as_of: str) -> None:
        """Start an export of an instant, with nothing read into it yet."""
        self.as_of = as_of
        self.kinds = {}
        self.rows = {}
        self.ordering = "none"
        self.problems = []


class NoExport:
    """There is no export to read, which is not an export that holds no row."""

    root: str

    def __init__(self, root: str) -> None:
        """Hold the directory that has none."""
        self.root = root


class Fact:
    """What the export says of one row, as a witness may use it."""

    row: Row
    as_of: str
    stale: bool
    holds: bool

    def __init__(self, row: Row, as_of: str) -> None:
        """Hold the row and the export's instant; stale and not holding until `fact` says so."""
        self.row = row
        self.as_of = as_of
        self.stale = True
        self.holds = False


class NoSuchRow:
    """A cited row the export does not hold: an unresolved citation, never a pass."""

    name: str

    def __init__(self, name: str) -> None:
        """Hold the id that was cited."""
        self.name = name


def _items(tree: Tree, at: int, key: str) -> list[int]:
    member = tree.get(at, key)
    if tree.kinds[member] != LIST:
        return []
    return tree.kids[member]


def _read_kinds(tree: Tree, export: HostApply) -> None:
    kinds = tree.get(tree.root, "kinds")
    for place in range(len(tree.names[kinds])):
        name = tree.names[kinds][place]
        raw = tree.kids[kinds][place]
        effect = tree.string(raw, "effect")
        if effect not in EFFECTS:
            export.problems.append(f"kind {name}: unknown effect '{effect}'")
        restarts: list[tuple[str, str]] = []
        for step in _items(tree, raw, "restarts"):
            unit = tree.string(step, "unit")
            verb = tree.string(step, "verb")
            if verb not in VERBS:
                said = f"kind {name}: unit {unit} has unknown verb '{verb}'"
                export.problems.append(said)
            restarts.append((unit, verb))
        export.kinds[name] = Kind(effect, restarts)


def _mark(tree: Tree, row: int) -> Applied | NotApplied:
    applied = tree.get(row, "applied")
    if tree.kinds[applied] == DICT:
        return Applied(tree.string(applied, "at"), tree.string(applied, "digest"))
    # An absent flag (an export older than luthen's W680) reads as observable, the old behaviour.
    if tree.flags[tree.get(row, "unobservable")]:
        return NotApplied(UNOBSERVABLE)
    return NotApplied(PENDING)


def _read_rows(tree: Tree, export: HostApply) -> list[Row]:
    """Read the rows into the export, the last of two with one id.

    Returns:
        Every row read, a repeated one too.

    """
    read: list[Row] = []
    for raw in _items(tree, tree.root, "rows"):
        name = tree.string(raw, "id")
        if not name:
            export.problems.append("a row has no id")
            continue
        activate = tree.string(raw, "activate")
        if activate not in export.kinds:
            export.problems.append(f"row {name}: activates unknown kind '{activate}'")
        if name in export.rows:
            export.problems.append(f"row {name}: duplicate id")
        after = [
            tree.texts[at] for at in _items(tree, raw, "after") if tree.kinds[at] == STR
        ]
        row = Row(name, activate, after, _mark(tree, raw))
        export.rows[name] = row
        read.append(row)
    return read


def parse(text: str) -> HostApply:
    """Parse an export document.

    Args:
        text: The document, as JSON text.

    Returns:
        The export, with every malformed part named in `problems`. Text that is not JSON raises
        ValueError too.

    Raises:
        ValueError: when the document is not a version 1 export at all.

    """
    tree = parse_tree(text)
    version = tree.get(tree.root, "version")
    if tree.kinds[version] != INT or tree.wholes[version] != 1:
        message = "not a host-apply export v1"
        raise ValueError(message)
    export = HostApply(tree.string(tree.root, "as_of"))
    _read_kinds(tree, export)
    read = _read_rows(tree, export)
    declared_none = tree.string(tree.root, "ordering") == "none"
    for row in read:
        if export.rows[row.name].after and not declared_none:
            export.ordering = "stated"
        for earlier in row.after:
            if earlier not in export.rows:
                said = f"row {row.name}: after names unknown row {earlier}"
                export.problems.append(said)
    return export


def load_file(root: Path) -> HostApply | NoExport:
    """Read `<root>/host-apply.json` and nothing else.

    A survey runs on every command and must not start a subprocess, so it reads this way.

    Args:
        root: The directory the export is in.

    Returns:
        The export, or NoExport when there is no file. A file that is not a version 1 export
        raises ValueError, and one that cannot be read OSError.

    """
    path = root / EXPORT
    if not path.exists():
        return NoExport(str(root))
    return parse(path.read_text())


def fact(export: HostApply, name: str, now: str) -> Fact | NoSuchRow:
    """Give the witness fact for a row: `input.apply[<id>]` (nemik:W233).

    It holds only when the row carries an applied mark AND the export is fresh AND well-formed; a
    null mark, an unknown kind or a stale export never reads as applied. A row the exporter could
    not read (luthen's W680: its path is root-only to the unprivileged exporter) is neither applied
    nor pending: it is UNKNOWN, and the witness observer reports it as such (nemik:W259).

    Args:
        export: The export.
        name: The row's id.
        now: The current instant, as `YYYY-MM-DDTHH:MM:SS` ending in `Z` or `+00:00`.

    Returns:
        The fact, or NoSuchRow when the export does not hold the row.

    """
    if name not in export.rows:
        return NoSuchRow(name)
    seen = Fact(export.rows[name], export.as_of)
    seen.stale = is_stale(export, now)
    marked = isinstance(seen.row.applied, Applied)
    seen.holds = marked and not seen.stale and not export.problems
    return seen


def is_stale(export: HostApply, now: str) -> bool:
    """Say whether an export is too old to prove anything, or its age cannot be read.

    Args:
        export: The export.
        now: The current instant, as `YYYY-MM-DDTHH:MM:SS` ending in `Z` or `+00:00`.

    Returns:
        True when it is older than MAX_AGE_SECONDS, or when either instant is unreadable.

    """
    then = epoch_seconds(export.as_of)
    current = epoch_seconds(now)
    return UNREADABLE in {then, current} or current - then > MAX_AGE_SECONDS
