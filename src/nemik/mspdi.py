# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W365: cards as MS Project XML (MSPDI), read by MS Project, ProjectLibre and GanttProject.

A serializer over nemik.projection (W413), nothing more: each Task becomes a <Task>, each
predecessor a <PredecessorLink> of Type 1 (finish-to-start, Microsoft's schema reference: 0 FF, 1
FS, 2 SF, 3 SS). A predecessor inside the file is named by its PredecessorUID; one outside it
(another repo, when one repo is exported) is a cross-project link, CrossProject 1 with
CrossProjectName its repo, and its cite in the link's own text is kept so nemik.importer's `read`
gives back exactly what was written.

nemik has no durations or dates, so none are invented: a task carries only its UID, ID, name, the
cite (as a text field), and PercentComplete 100 when the card is done.

nemik:W1633, W2525: the XML is written as lines of text, with no parser and no tree; the reader and
the tree it needs are nemik.importer's.
"""

from __future__ import annotations

import sys
from pathlib import Path

from rdflib import Graph

from nemik import issues
from nemik.adapter import queue_graph
from nemik.blocks import annotate
from nemik.flags import command_line, parse_flags
from nemik.index import cards
from nemik.projection import Task, project_cards
from nemik.queuefiles import QUEUE, default_root, workstream_files
from nemik.say import say, warn


def project(g: Graph, repos: set[str] | None = None) -> list[Task]:
    """Give the cards of `repos` (every repo when None) as tasks, in cite order.

    Here and not in nemik.projection, which the pinned Codon compiles and which reads no graph.

    Returns:
        One Task per card of the chosen repos, in cite order.

    """
    by_cite = cards(g)
    every = {card.repo for card in by_cite.values()}
    return project_cards(by_cite, every if repos is None else repos)


VALUED = ["--root", "--repo", "--format", "--against"]
FORMATS = ["mspdi", "issues"]
USAGE = (
    "usage: nemik-export [--root ROOT] [--repo REPO] [--format {mspdi,issues}] "
    "[--against AGAINST]\n"
    "  --repo REPO      export only this repo (repeatable)\n"
    "  --format FORMAT  mspdi: MS Project XML; issues: issue-tracker JSON (W366)\n"
    "  --against FILE   with --format issues: a tracker's issues as JSON (GitHub or Forgejo); "
    "print the calls a mirror would make against them instead of the issues (W958)"
)
BAD_USAGE = 2  # argparse's exit status for a command line it could not read


class Command:
    """The parsed command line (nemik:W958, W1856: read with nemik.flags, not argparse)."""

    root: Path
    repo: list[str]
    format: str
    against: Path | None

    def __init__(
        self, root: Path, repo: list[str], fmt: str, against: Path | None
    ) -> None:
        """Hold the four options."""
        self.root = root
        self.repo = repo
        self.format = fmt
        self.against = against


def read_options(argv: list[str] | None) -> Command:
    """Read nemik-export's command line, printing usage or errors and exiting like argparse.

    Args:
        argv: The command line; None reads the process's own.

    Returns:
        The options, each defaulted as the argparse form defaulted it.

    Raises:
        SystemExit: 0 after --help, 2 for an unrecognized argument, a flag with no value or a
            format that is neither mspdi nor issues.

    """
    words = command_line() if argv is None else argv
    flags = parse_flags(words, VALUED, ["--help"])
    if flags.has("--help") or "-h" in flags.rest:
        say(USAGE)
        raise SystemExit(0)
    fmt = flags.first("--format", "mspdi")
    errors = [*flags.errors, *(f"unrecognized argument: {w}" for w in flags.rest)]
    if fmt not in FORMATS:
        errors.append(
            f"argument --format: invalid choice: {fmt!r} (choose from mspdi, issues)"
        )
    if errors:
        warn(USAGE)
        warn("nemik-export: error: " + "; ".join(errors))
        raise SystemExit(BAD_USAGE)
    against = flags.first("--against", "")
    return Command(
        Path(flags.first("--root", str(default_root()))),
        flags.every("--repo"),
        fmt,
        Path(against) if against else None,
    )


NS = "http://schemas.microsoft.com/project"
FS = "1"  # PredecessorLink Type: finish-to-start
# Text1, the task field the cite rides in: "the FieldID 188743731 matches the pjCustomTaskText1
# value" (Microsoft Learn, FieldID Element, fetched 2026-10-12).
CITE_FIELD = "188743731"
DECLARATION = "<?xml version='1.0' encoding='utf-8'?>"
INDENT = "  "


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _leaf(tag: str, text: str) -> str:
    # an element that holds text alone
    return f"<{tag}>{_escape(text)}</{tag}>" if text else f"<{tag} />"


def _group(tag: str, inside: list[str], attributes: str = "") -> list[str]:
    # an element that holds elements, given as their lines
    if not inside:
        return [f"<{tag}{attributes} />"]
    return [f"<{tag}{attributes}>", *(INDENT + line for line in inside), f"</{tag}>"]


def _link(cite: str, uid: dict[str, int]) -> list[str]:
    # a predecessor in the file is named by its number, one outside it by its repo and cite
    if cite in uid:
        named = [_leaf("PredecessorUID", str(uid[cite]))]
    else:
        other = f"{cite.partition(':')[0]}\\{cite}"
        named = [_leaf("CrossProject", "1"), _leaf("CrossProjectName", other)]
    return _group("PredecessorLink", [*named, _leaf("Type", FS)])


def _task(task: Task, uid: dict[str, int]) -> list[str]:
    inside = [
        _leaf("UID", str(task.uid)),
        _leaf("ID", str(task.uid)),
        _leaf("Name", task.name),
        _leaf("PercentComplete", "100" if task.done else "0"),
        *(line for cite in task.preds for line in _link(cite, uid)),
        *_group(
            "ExtendedAttribute",
            [_leaf("FieldID", CITE_FIELD), _leaf("Value", task.cite)],
        ),
    ]
    return _group("Task", inside)


def write(tasks: list[Task], name: str = "nemik") -> str:
    """Build the MSPDI document for `tasks`.

    Returns:
        The XML text, with a declaration, one Task per task, its predecessor links, and its cite
        in an extended attribute.

    """
    uid = {t.cite: t.uid for t in tasks}
    field = [
        _leaf("FieldID", CITE_FIELD),
        _leaf("FieldName", "Text1"),
        _leaf("Alias", "nemik cite"),
    ]
    inside = [
        _leaf("Name", name),
        *_group("ExtendedAttributes", _group("ExtendedAttribute", field)),
        *_group("Tasks", [line for t in tasks for line in _task(t, uid)]),
    ]
    return "\n".join([DECLARATION, *_group("Project", inside, f' xmlns="{NS}"')])


def main(argv: list[str] | None = None) -> None:
    """nemik-export: the fleet's cards (or one repo's) as MSPDI on stdout, read-only."""
    args = read_options(argv)
    queues = workstream_files(args.root, QUEUE)
    known = frozenset(r for r, _ in queues)
    g = Graph()
    for repo, path in queues:
        g += queue_graph(repo, path, known)
    annotate(g)
    tasks = project(g, set(args.repo) if args.repo else None)
    if args.format == "issues":
        if args.against is not None:
            sys.stdout.write(
                issues.plan_text(tasks, args.against.read_text(encoding="utf-8"))
            )
            return
        sys.stdout.write(issues.write(tasks))
        return
    sys.stdout.write(write(tasks, ",".join(args.repo) if args.repo else "nemik"))
