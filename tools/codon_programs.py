# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: the inputs of the targets that compile each module's accepted calls.

A target a module compiles one program that calls every function codon-runs.json accepts
(tools/codon_compile.py). It is rerun when its inputs change, so each has only its own: the files
of the module's import cone, named in bazel/codon_cones.bzl, and its own program. One build action
writes all the programs from the whole package and codon-runs.json. It is cheap and runs often, and
a program whose text comes out the same leaves its target cached.

    python3 tools/codon_programs.py --write           regenerate bazel/codon_cones.bzl
    python3 tools/codon_programs.py --programs DIR    write DIR/<module>.py for each module
"""

import argparse
import sys
from pathlib import Path

from codon_runs import Runs, accepted_calls, off_baseline, plan, program, read_runs
from codon_walls import closure, module_name, read_package

ROOT = Path(__file__).resolve().parents[1]
CONES_FILE = "bazel/codon_cones.bzl"
STALE = f"{CONES_FILE} is stale; run tools/codon_programs.py --write\n"
HEADER = '''"""The files each module's accepted calls need to compile under Codon (nemik:W3177).

A module's import cone, read from the source. tools/codon_programs.py --write regenerates this,
and tests/test_codon_programs.py fails when it is stale.
"""

CODON_CONES = {
'''


def accepted(root: Path) -> Runs:
    """Give the accepted calls of each module that has one.

    Args:
        root: The repository root.

    Returns:
        {module: {function: arguments}}.

    """
    names = off_baseline(root)
    planned, runs = plan(root / "src", names), read_runs(root)
    calls = {name: accepted_calls(planned, runs, name) for name in names}
    return {name: found for name, found in calls.items() if found}


def cones(root: Path, names: list[str]) -> dict[str, list[str]]:
    """Name the files of each module's import cone.

    Args:
        root: The repository root.
        names: The modules, by dotted name.

    Returns:
        {module: paths from the root, sorted}. A `.codon` file is named beside the module it
        stands for, and the package's own __init__.py is in every cone. An import under
        `if TYPE_CHECKING:` counts: Codon reads it and refuses a file that is not there.

    """
    src = root / "src"
    package = {
        name: facts._replace(nemik=facts.nemik | facts.guarded)
        for name, facts in read_package(src).items()
    }
    files: dict[str, list[str]] = {}
    for path in sorted((src / "nemik").rglob("*.py")):
        module = module_name(path.relative_to(src / "nemik"))
        both = [path, path.with_suffix(".codon")]
        files[module] = [p.relative_to(root).as_posix() for p in both if p.exists()]
    return {
        name: sorted(
            path
            for module in {"nemik", *closure(name, package)}
            for path in files[module]
        )
        for name in names
    }


def render(found: dict[str, list[str]]) -> str:
    """Make the text of bazel/codon_cones.bzl.

    Args:
        found: The files of each module (`cones`).

    Returns:
        The text, modules sorted.

    """
    rows = [
        f'    "{name}": [\n' + "".join(f'        "{p}",\n' for p in paths) + "    ],\n"
        for name, paths in sorted(found.items())
    ]
    return HEADER + "".join(rows) + "}\n"


class Options(argparse.Namespace):
    """The parsed command line of tools/codon_programs.py."""

    root: Path
    write: bool
    programs: Path | None


def main(argv: list[str] | None = None) -> int:
    """Write the list of cones, or the programs, or both.

    Args:
        argv: The command line.

    Returns:
        0, or 1 when asked for neither and the list is stale.

    """
    ap = argparse.ArgumentParser(description=(main.__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--write", action="store_true", help=f"regenerate {CONES_FILE}")
    ap.add_argument("--programs", type=Path, metavar="DIR", help="write the programs")
    args = ap.parse_args(argv, namespace=Options())
    calls = accepted(args.root)
    if args.programs is not None:
        args.programs.mkdir(parents=True, exist_ok=True)
        for name, found in calls.items():
            text = program(name, found)
            (args.programs / f"{name}.py").write_text(text, encoding="utf-8")
    text = render(cones(args.root, list(calls)))
    target = args.root / CONES_FILE
    if args.write:
        target.write_text(text, encoding="utf-8")
    if args.write or args.programs is not None:
        return 0
    stale = target.read_text(encoding="utf-8") != text
    if stale:
        sys.stdout.write(STALE)
    return int(stale)


if __name__ == "__main__":
    raise SystemExit(main())
