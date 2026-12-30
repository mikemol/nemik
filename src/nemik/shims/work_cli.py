# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""The CPython entry of nemik-work, and the callers' view of its tool lookups (nemik:W2125).

nemik.work compiles under the pinned Codon, which has no sys.executable, so it takes an Env: the
directory the mikemol tools are installed in. Here that is where it always was: beside the running
interpreter (the venv's bin), never a PATH lookup, which could find a tool that is not the pinned
one. `cli` is the nemik-work console script; `run_writer` and `in_gate` are the two calls that
nemik-ask, nemik-witnesses, nemik-check and the stalled report make, with the Env filled in.
"""

import sys
from pathlib import Path

from nemik import work
from nemik.commitqueue import Entry, entries_of
from nemik.queuefiles import QUEUE, workstream_files
from nemik.slotcolumn import slot_label


def env() -> work.Env:
    """Build the Env of this process: its interpreter's directory.

    Returns:
        The Env nemik.work takes.

    """
    return work.Env(str(Path(sys.executable).parent))


def run_writer(argv: list[str]) -> tuple[int, str]:
    """Run the one writer, mikemol-paths-forward, from the interpreter's directory.

    Returns:
        The writer's exit status and its output (stderr when it failed, else stdout).

    """
    return work.run_writer(argv, env())


def in_gate(repo_dir: Path) -> set[str]:
    """Name the waypoints a queued or gating commit stack of this repo carries.

    Returns:
        The waypoint symbols of the live stacks.

    """
    return work.in_gate(repo_dir, env())


def commit_queue_answer(repo_dir: Path) -> tuple[int, str]:
    """Ask mikemol-commit for the repo's live commit queue, unread (nemik:W2437).

    `in_gate` reads a failure as no waypoints, which is right for a check and wrong for a witness:
    a witness must tell an empty queue from one it could not read, so this returns the answer whole.

    Returns:
        The exit status and standard output of `mikemol-commit REPO --in-gate --json`.

    """
    return work.run_committer([str(repo_dir), "--in-gate", "--json"], env())


def _queues(clones: list[tuple[str, Path]]) -> tuple[list[Entry], list[str]]:
    """Ask each clone for its commit queue.

    Returns:
        The entries of those that answered, and the repos whose answer could not be read.

    """
    entries: list[Entry] = []
    unread: list[str] = []
    for repo, clone in clones:
        code, out = commit_queue_answer(clone)
        try:
            entries += entries_of(repo, code, out)
        except ValueError:
            unread.append(repo)
    return entries, unread


def is_clone(folder: Path) -> bool:
    """Say whether a folder is a git checkout, so that it can have a commit queue.

    The fleet's own folder has a `.git` that holds only the state of mtools' tools. Asked for its
    queue, the committer refuses it, and each card of the host then read `slot unknown`.

    Returns:
        True for a clone, whose `.git` holds a HEAD, and for a worktree, whose `.git` is a file.

    """
    git = folder / ".git"
    return git.is_file() or (git / "HEAD").is_file()


def slot_labels(repo: str, root: Path, symbols: list[str]) -> dict[str, str]:
    """Say where each card of a repo stands in the commit queues (nemik:W2438).

    The repo is asked first. When it has nothing queued no card of it has a label, so the other
    repos, a process each, are asked only when it has something, or did not answer.

    Args:
        repo: The cards' repo.
        root: The directory that holds the clones; one with none (an export) gives no label.
        symbols: The cards, `W<n>` each.

    Returns:
        nemik.slotcolumn's label by symbol, for each card that has one.

    """
    clones = [
        (name, path.parents[1])
        for name, path in workstream_files(root, QUEUE)
        if path.parent.name == ".claude" and is_clone(path.parents[1])
    ]
    entries, unread = _queues([clone for clone in clones if clone[0] == repo])
    if not entries and not unread:
        return {}
    others, missed = _queues([clone for clone in clones if clone[0] != repo])
    labels = {
        symbol: slot_label(repo, symbol, entries + others, unread + missed)
        for symbol in symbols
    }
    return {symbol: label for symbol, label in labels.items() if label}


def cli() -> int:
    """Run nemik-work: main over the process's own arguments and this process's Env.

    Returns:
        What nemik.work.main returns for the command line.

    """
    return work.main(sys.argv[1:], env())


if __name__ == "__main__":
    raise SystemExit(cli())
