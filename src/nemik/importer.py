# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W367: nemik-import: tasks from another tool as writer commands, printed, never run.

nemik never writes a queue (the one writer is mikemol-paths-forward); an import is a list of the
writer's own commands that the receiving repo's loop reviews and runs. Sources are the formats
nemik exports (nemik.mspdi for MS Project, ProjectLibre and GanttProject; nemik.issues for issue
trackers), read back through their own `read`, so a round trip through another tool comes home
the same way.

Each task's `caused_by` is its source id (`<format>:<file>#<uid>`). A task whose source id some
card already carries is not added again; links to it use that card's symbol. The symbols the new
cards will get are predicted from the queue's counter (the writer issues them in order), so a
blocker can be cited by symbol in the same printed batch: every `--add` first, then the
`--update` lines that set blockers.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from nemik._typing import TYPE_CHECKING
from nemik.flags import command_line, parse_flags
from nemik.issues import read as read_issues
from nemik.mspdi import read
from nemik.say import say, warn
from nemik.shellquote import quote
from nemik.tomlview import table, tables

if TYPE_CHECKING:
    from nemik.projection import Task


def _read(fmt: str, path: Path) -> list[Task]:
    text = path.read_text(encoding="utf-8")
    if fmt == "mspdi":
        return read(text)

    return read_issues(text)


def commands(
    tasks: list[Task], fmt: str, source: str, state: Path, writer: str
) -> list[list[str]]:
    """List the writer's argv lists that add `tasks` to the queue at `state`, then link them.

    Returns:
        The writer's --add argv lists for tasks not yet in the queue, then the
        --update lists that mark them done or blocked.

    Raises:
        TypeError: when the queue file holds a value that is not an object, or its
            waypoints is present and not an array: the importer decides which cards
            already exist, so a corrupt queue must not read as no cards.

    """
    raw: object = json.loads(state.read_text(encoding="utf-8"))
    if raw is not None and not isinstance(raw, dict):
        msg = f"{state}: expected a queue object, got {type(raw).__name__}"
        raise TypeError(msg)
    queue = table(raw)
    waypoints = queue.get("waypoints")
    if waypoints is not None and not isinstance(waypoints, list):
        msg = f"{state}: waypoints is {type(waypoints).__name__}, not an array"
        raise TypeError(msg)
    cards = tables(waypoints)
    existing = {
        str(c.get("caused_by")): str(c["symbol"]) for c in cards if c.get("caused_by")
    }
    counter = int(str(queue.get("counter", 0)))
    sid = {t.cite: f"{fmt}:{source}#{t.uid}" for t in tasks}
    symbol: dict[str, str] = {}
    base = [writer, "--state", str(state)]
    adds: list[list[str]] = []
    for t in tasks:
        if sid[t.cite] in existing:
            symbol[t.cite] = existing[sid[t.cite]]
            continue
        counter += 1
        symbol[t.cite] = f"W{counter}"
        adds.append([*base, "--add", t.name or t.cite, "--caused-by", sid[t.cite]])
    updates: list[list[str]] = []
    for t in tasks:
        if sid[t.cite] in existing:
            continue
        me = symbol[t.cite]
        if t.done:
            updates.append([*base, "--update", me, "--status", "done"])
            continue
        blockers = [symbol[link.cite] for link in t.preds if link.cite in symbol]
        outside = [link.cite for link in t.preds if link.cite not in symbol]
        if blockers or outside:
            updates.append(
                [
                    *base,
                    "--update",
                    me,
                    "--status",
                    "blocked",
                    "--blocked-on",
                    *blockers,
                    *outside,
                    "--blocked-kind",
                    "agent",
                ]
            )
    return adds + updates


FORMATS = ["mspdi", "issues"]
USAGE = "usage: nemik-import --from {mspdi,issues} [--state PATH] file"
BAD_USAGE = 2


class Options:
    """The parsed command line: the format, the exported file and the receiving queue."""

    fmt: str
    file: Path
    state: Path
    errors: list[str]

    def __init__(self, fmt: str, file: Path, state: Path, errors: list[str]) -> None:
        """Hold the three values and whatever the command line got wrong."""
        self.fmt = fmt
        self.file = file
        self.state = state
        self.errors = errors


def read_options(argv: list[str] | None = None) -> Options:
    """Read the command line with nemik.flags (nemik:W1839: argparse is a Codon wall).

    A missing or unknown --from, a missing file and an unrecognized word are named in `errors`,
    as argparse refused them; main prints them and exits 2.

    Args:
        argv: the command line, or None for sys.argv.

    Returns:
        The options: --from, the file, --state (default .claude/paths-forward.json), the errors.

    Raises:
        SystemExit: 0, after printing the usage, for --help or -h.

    """
    words = command_line() if argv is None else argv
    flags = parse_flags(words, ["--from", "--state"], ["--help"])
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    errors = list(flags.errors)
    fmt = flags.first("--from", "")
    if not fmt:
        errors.append("the following arguments are required: --from")
    elif fmt not in FORMATS:
        errors.append(f"argument --from: invalid choice: {fmt!r}")
    if not flags.rest:
        errors.append("the following arguments are required: file")
    errors.extend(f"unrecognized arguments: {word}" for word in flags.rest[1:])
    return Options(
        fmt,
        Path(flags.rest[0] if flags.rest else ""),
        Path(flags.first("--state", ".claude/paths-forward.json")),
        errors,
    )


def main(argv: list[str] | None = None) -> int:
    """nemik-import: print the commands that bring another tool's tasks into a queue.

    Returns:
        0, after printing one shell-quoted command per line; 2 when the command line was wrong.

    """
    args = read_options(argv)
    if args.errors:
        warn(USAGE)
        warn("nemik-import: error: " + "; ".join(args.errors))
        return BAD_USAGE
    writer = str(Path(sys.executable).parent / "mikemol-paths-forward")
    for cmd in commands(
        _read(args.fmt, args.file), args.fmt, args.file.name, args.state, writer
    ):
        say(" ".join(quote(word) for word in cmd))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
