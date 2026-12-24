# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2088: a registered ratchet may RISE only with a declared rebaseline, checked at the gate.

`mikemol-pycheck --ratchet` compares ruff and mypy findings with the tree's own baseline file, and
the Codon census test compares with the tree's own file too, so a change that adds a finding
together with the matching baseline entry passed. `mikemol-ratchet rebaselines` compares the staged
tree with HEAD and is the judge. This tool only hands it what git knows (nemik:W3089): HEAD
extracted to a directory, and the list of files each tree tracks, HEAD's from its tree object and
the staged one's from the index of the worktree that holds it.

ALL OF HEAD IS EXTRACTED, not only its ratchet files: the judge counts exemptions against the
listing, so a pyproject.toml in the listing and not in the directory would read as one HEAD did not
have.

It fails closed: a git failure or a judge that did not run is 7, never a pass. The judge itself
refuses a ratchet that is no longer declared, answers 7 for a staged value it cannot read, and
reads an empty baseline as 0 (mtools:W2373, W2374, W2295), so the copies of those three rules that
stood here are gone.

    python3 tools/rebaselines_gate.py --root REAL_ROOT --head SHA --tree STAGED_WORKTREE
"""

import argparse
import io
import sys
import tarfile
import tempfile
from pathlib import Path

from mikemol.procrun.proc import capture, capture_bytes

ADMITTED = 0
REFUSED = 1
UNJUDGED = 7


class Options(argparse.Namespace):
    """The parsed command line of tools/rebaselines_gate.py."""

    root: Path
    head: str
    tree: Path


def _git(repo: Path, *args: str) -> bytes:
    """Ask git one question about a repository.

    Returns:
        What git printed.

    Raises:
        RuntimeError: git refused, so nothing can be compared.

    """
    done = capture_bytes(["git", "-C", str(repo), *args])
    if done.returncode != 0:
        msg = f"git {args[0]} failed: {done.stderr.decode(errors='replace').strip()}"
        raise RuntimeError(msg)
    return done.stdout


def judge(options: Options, scratch: Path) -> int:
    """Run `mikemol-ratchet rebaselines` on the staged tree against HEAD, and print what it says.

    Args:
        options: The command line.
        scratch: An empty directory, for HEAD's files and the two listings.

    Returns:
        The judge's status: 0 admitted, 1 refused, 7 when it did not reach a verdict.

    """
    before = scratch / "before"
    before_files = scratch / "before-files"
    tree_files = scratch / "tree-files"
    before_files.write_bytes(
        _git(options.root, "ls-tree", "-r", "--name-only", "-z", options.head)
    )
    tree_files.write_bytes(_git(options.tree, "ls-files", "-z"))
    archived = _git(options.root, "archive", "--format=tar", options.head)
    with tarfile.open(fileobj=io.BytesIO(archived)) as archive:
        archive.extractall(before, filter="data")
    check = [sys.executable, "-m", "mikemol.ratchet.cli", "rebaselines"]
    check += ["--repo", str(options.tree), "--repo-files", str(tree_files)]
    check += ["--before", str(before), "--before-files", str(before_files)]
    done = capture(check)
    sys.stdout.write(done.stdout + done.stderr)
    # a crash of the interpreter is status 1 as well, and it is not a verdict
    crashed = "Traceback (most recent call last)" in done.stderr
    if done.returncode in {ADMITTED, REFUSED} and not crashed:
        return done.returncode
    sys.stdout.write(
        "rebaselines_gate: could not judge: the check reached no verdict\n"
    )
    return UNJUDGED


def main(argv: list[str] | None = None) -> int:
    """Check that the staged tree's ratchets rose only with declared rebaselines.

    Args:
        argv: The command line.

    Returns:
        0 when every rise is declared, 1 on a refusal, 7 when the check could not be made.

    """
    ap = argparse.ArgumentParser(description=(main.__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--tree", type=Path, required=True)
    options = ap.parse_args(argv, namespace=Options())
    with tempfile.TemporaryDirectory() as tmp:
        try:
            return judge(options, Path(tmp))
        except RuntimeError as err:
            sys.stdout.write(f"rebaselines_gate: could not judge: {err}\n")
            return UNJUDGED


if __name__ == "__main__":
    raise SystemExit(main())
