# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2343: the commit hook's git-fed checks, as pure functions over a facts text.

The hook judged three things in shell, from git. Every python file under src/nemik and tests, every
git hook and every shell file of tools is named in its list, bazel/nemik_src.bzl, nemik_tests.bzl or
nemik_shell.bzl (nemik:W2087, W2157, the operator's ruling that inputs are named from
`git ls-files`). Every wheel the pyproject.toml names is tracked (nemik:W276). And
code or tests changed while the queue has ready cards and no working one (nemik:W319).

A bazel test is hermetic and cannot run git, so git's answers arrive as DATA: the gate writes
them into facts files from the STAGED tree, and each check here is judged by its own cached
bazel test that declares those files as inputs (the operator, host transcript 695f3e0a line
190734: work with bazel's cache, never around it).

Both facts files carry BOTH stamps, the tree and the HEAD the gate is committing on (nemik:W2345,
the no-maybe-results ruling: a verdict that may or may not carry a head is a result that may or may
not be there). The tracked paths are a function of the tree alone, and the HEAD is the gate's
context: `facts tracked`, then `tree <40 hex>`, then `head <40 hex>`, then one NUL-ended path each
(nemik:W2347). The
changed paths are a function of the tree AND the HEAD it was diffed against (nemik:W2344's cold
review: one tree, two HEADs, one stamp, two bodies): `facts changed`, then `tree <40 hex>`, then
`head <40 hex>`, then one NUL-ended path each. The first line names the KIND of
file, so a text handed to the wrong parser is refused, not read as paths (nemik:W2350, the same
review's N4: a changed-paths text read as tracked paths passed, its head line becoming a path). The
stamps are how a stale file is caught: `require_tree` and `require_diff` refuse facts that describe
another tree or HEAD than the one the caller says it is judging, so facts cannot silently lie.
Every check returns its problems as a list, empty when there are none; a malformed, misplaced or
stale facts text is an exception, never an empty list.
"""

import re
from typing import NamedTuple

from nemik_src import SPECS, check

STAMP_FIELDS = 2
HEADER_LINES = 3
TRACKED = "facts tracked"
CHANGED = "facts changed"
ORDINALS = ("first", "second", "third")
SHA = re.compile(r"[0-9a-f]{40}")
WHEEL = re.compile(r'vendor/wheels/[^"]*\.whl')
CODE_TREES = ("src/", "tests/")
READY = '"status": "ready"'
WORKING = '"status": "working"'
NO_WORKING_CARD = (
    "code or tests changed, the queue has ready cards, and none is marked working: "
    "mark the card you are doing with nemik-work W<n>"
)


class FactsError(ValueError):
    """A facts text is malformed or stale; the message names its source."""


class Facts(NamedTuple):
    """What a tracked-paths file says: the tree, the HEAD, and the paths git reported."""

    tree: str
    head: str
    paths: list[str]


class Diff(NamedTuple):
    """What a changed-paths file says: the tree, the HEAD it was diffed against, the paths."""

    tree: str
    head: str
    paths: list[str]


def _kind(lines: list[str], expected: str, source: str) -> None:
    """Refuse a text whose first line does not name the kind of file being read.

    Raises:
        FactsError: the first line is not `expected`, so the text is another facts file's.

    """
    got = lines[0] if lines else ""
    if got != expected:
        msg = (
            f"{source}: the first line is not '{expected}' ({got!r}), so this text "
            "is not that facts file"
        )
        raise FactsError(msg)


def _stamp(lines: list[str], at: int, key: str, source: str) -> str:
    """Read the sha of a stamp line.

    Returns:
        The 40 hex sha after `key` on line `at`.

    Raises:
        FactsError: that line is missing or is not `<key> <40 hex>`.

    """
    parts = lines[at].split(" ") if at < len(lines) else []
    if len(parts) != STAMP_FIELDS or parts[0] != key or not SHA.fullmatch(parts[1]):
        msg = f"{source}: the {ORDINALS[at]} line is not '{key} <40 hex>'"
        raise FactsError(msg)
    return parts[1]


def _split(text: str) -> tuple[list[str], list[str]]:
    """Split a facts text into its header lines and its paths.

    The header is the first three lines (kind, tree, head), each ended by a newline. What follows
    is the paths, each ended by a NUL (nemik:W2347): git writes them raw under `-z`, so a name with
    a newline, a tab, a quote or a non-ASCII character is one path exactly as git holds it, never
    C-quoted and never split across lines. An empty segment is not a path.

    Returns:
        The header lines (fewer when the text is short) and the paths.

    """
    parts = text.split("\n", HEADER_LINES)
    body = parts[HEADER_LINES] if len(parts) > HEADER_LINES else ""
    return parts[:HEADER_LINES], [path for path in body.split("\0") if path]


def parse(text: str, source: str) -> Facts:
    """Read a tracked-paths text.

    Args:
        text: The facts file's text.
        source: Where it came from, for the error message.

    Returns:
        The two stamps and the paths.

    """
    lines, paths = _split(text)
    _kind(lines, TRACKED, source)
    tree = _stamp(lines, 1, "tree", source)
    return Facts(tree, _stamp(lines, 2, "head", source), paths)


def parse_diff(text: str, source: str) -> Diff:
    """Read a changed-paths text.

    Args:
        text: The facts file's text.
        source: Where it came from, for the error message.

    Returns:
        The two stamps and the paths.

    """
    lines, paths = _split(text)
    _kind(lines, CHANGED, source)
    tree = _stamp(lines, 1, "tree", source)
    return Diff(tree, _stamp(lines, 2, "head", source), paths)


def _require_sha(value: str, what: str, source: str) -> None:
    if not SHA.fullmatch(value):
        msg = f"{source}: the {what} to judge against is not a 40 hex sha ({value!r})"
        raise FactsError(msg)


def require_tree(facts: Facts, expected: str, source: str) -> None:
    """Refuse facts that do not describe the tree being judged.

    Args:
        facts: The parsed facts.
        expected: The staged tree's sha, as the caller learned it apart from the facts file.
        source: Where the facts came from, for the error message.

    Raises:
        FactsError: `expected` is not a sha (the caller did not say which tree), or the facts
            were written for another tree.

    """
    _require_sha(expected, "tree", source)
    if facts.tree != expected:
        msg = (
            f"{source}: the facts describe tree {facts.tree} and the staged tree is "
            f"{expected}: the facts are stale"
        )
        raise FactsError(msg)


def require_diff(diff: Diff, tree: str, head: str, source: str) -> None:
    """Refuse changed paths that were not diffed for this tree against this HEAD.

    Args:
        diff: The parsed changed-paths facts.
        tree: The staged tree's sha, as the caller learned it apart from the facts file.
        head: HEAD's sha, likewise.
        source: Where the facts came from, for the error message.

    Raises:
        FactsError: the caller did not say which tree or HEAD, or the facts are for another.

    """
    _require_sha(tree, "tree", source)
    _require_sha(head, "head", source)
    if (diff.tree, diff.head) != (tree, head):
        msg = (
            f"{source}: the facts diff tree {diff.tree} against head {diff.head} and the "
            f"commit is tree {tree} against head {head}: the facts are stale"
        )
        raise FactsError(msg)


def named_inputs_problems(tracked: Facts, lists: list[str]) -> list[str]:
    """Compare the named-inputs lists with the tracked paths.

    Args:
        tracked: The tracked paths of the staged tree.
        lists: The text of each list file, in the order of nemik_src's SPECS.

    Returns:
        One problem per list that is not exactly what `tools/nemik_src.py --write` renders.

    """
    return [
        problem
        for text, spec in zip(lists, SPECS, strict=True)
        for problem in check(text, tracked.paths, spec)
    ]


def wheel_problems(tracked: Facts, pyproject: str) -> list[str]:
    """Name each wheel the pyproject.toml lists that the staged tree does not track.

    Args:
        tracked: The tracked paths of the staged tree.
        pyproject: The text of pyproject.toml.

    Returns:
        One problem per wheel named and not tracked (a rebuilt wheel is hidden by .gitignore).

    """
    have = set(tracked.paths)
    named = sorted({str(match.group(0)) for match in WHEEL.finditer(pyproject)})
    return [
        f"not tracked (git add -f): {wheel}" for wheel in named if wheel not in have
    ]


def working_card_problems(queue: str, changed: Diff) -> list[str]:
    """Apply the working-card rule.

    A commit that changes code or tests while the queue has ready cards and NO working card is
    refused; a queue-only commit and a queue with nothing ready are exempt. The queue text is
    matched as the hook matched it, on the writer's canonical `"status": "ready"` spelling.

    Args:
        queue: The staged .claude/paths-forward.json text.
        changed: The paths the commit changes against HEAD.

    Returns:
        The refusal, or nothing.

    """
    code = [path for path in changed.paths if path.startswith(CODE_TREES)]
    if code and READY in queue and WORKING not in queue:
        return [NO_WORKING_CARD]
    return []
