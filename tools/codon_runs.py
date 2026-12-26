# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: which public functions of src/nemik the pinned Codon refuses once they are called.

codon-baseline.json counts modules that Codon will import, and Codon checks a function's body only
when something calls it, so a module can leave that file while its functions fail (nemik:W3166).
This measures the second thing. For each module off codon-baseline.json, a public function whose
required parameters all have types a literal can be written for is called in a small program, and
the program is compiled. It is never run: accepted says that Codon compiles the call, not that the
answer is right.

codon-runs.json holds {module: {function: first error}} for the refused functions, so its count is
what nemik's own code owes. A callable function it does not hold is accepted, and
tools/codon_compile.py holds it to that. A function no call can be written for is UNMEASURED: read
from the source each time and printed, never stored, since a new and correct function can be one.

AN ENTRY LEAVES THE FILE ONLY BY COMPILING. Were its function given a parameter no literal can be
written for, the entry would be dropped and nothing paid, so --since refuses that, comparing with
the file of a commit, and --write keeps the entry. A function that is gone takes its entry with it:
one renamed AND made unmeasured at once is not seen, and shows as a rise of the unmeasured.

    python3 tools/codon_runs.py --write CODON     probe every function, write codon-runs.json
    python3 tools/codon_runs.py                   print the three counts, check the file's names
    python3 tools/codon_runs.py --since SHA       the same, and that no entry left uncompiled
"""

import argparse
import ast
import json
import os
import resource
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple, cast

from codon_census import first_error, modules, stage
from mikemol.procrun.proc import capture

ROOT = Path(__file__).resolve().parents[1]
RUNS_FILE = "codon-runs.json"
BASELINE = "codon-baseline.json"
UNJUDGED = 7
GONE = "listed, and there is no such function"
ESCAPED = "refused before, and no call can be written for it now: it stays listed"
WORKERS = 2
# a program calls its functions only when given more words than this, and nobody runs it at all
NEVER = 9
SCALARS = {
    "str": '"a"',
    "int": "1",
    "float": "1.0",
    "bool": "True",
    "Path": 'Path("x")',
}
# nemik.num's Codon side is num.codon, whose integers are Num (nemik:W2803)
NUMS = {**SCALARS, "int": "Num(1)"}
OPEN = {"list": "[", "set": "{", "dict": "{", "tuple": "("}
CLOSE = {"list": "]", "set": "}", "dict": "}", "tuple": ",)"}

Build = Callable[[Path, Path], tuple[int, str]]
Runs = dict[str, dict[str, str]]


class UnwritableError(Exception):
    """No literal of a type can be written; the message is the type."""

    def __init__(self, message: str) -> None:
        """Hold the type as the source spells it."""
        super().__init__(message)


class Plan(NamedTuple):
    """What can be called, {module: {function: arguments}}, and what cannot, {.. : why}."""

    calls: Runs
    unmeasured: Runs


class Counts(NamedTuple):
    """The three counts of a package's public functions."""

    accepted: int
    refused: int
    unmeasured: int


def literal(kind: ast.expr, scalars: dict[str, str]) -> str:
    """Write a value of an annotated type.

    Args:
        kind: The annotation.
        scalars: The literal of each plain type.

    Returns:
        The literal's source.

    Raises:
        UnwritableError: the type is not a scalar here, nor a list, set, dict or tuple of them.

    """
    if isinstance(kind, ast.Name) and kind.id in scalars:
        return scalars[kind.id]
    if not (isinstance(kind, ast.Subscript) and isinstance(kind.value, ast.Name)):
        raise UnwritableError(ast.unparse(kind))
    outer = kind.value.id
    if outer not in OPEN:
        raise UnwritableError(ast.unparse(kind))
    inner = kind.slice.elts if isinstance(kind.slice, ast.Tuple) else [kind.slice]
    joint = ": " if outer == "dict" else ", "
    return OPEN[outer] + joint.join(literal(i, scalars) for i in inner) + CLOSE[outer]


def arguments(function: ast.FunctionDef, scalars: dict[str, str]) -> str:
    """Write the arguments a call needs: one for each parameter with no default.

    Args:
        function: The function.
        scalars: The literal of each plain type.

    Returns:
        The arguments' source, joined.

    Raises:
        UnwritableError: a parameter's type has no literal, or the function is generic.

    """
    if function.type_params:
        msg = "a generic function"
        raise UnwritableError(msg)
    given = function.args
    needed = given.args[: len(given.args) - len(given.defaults)]
    named = [
        arg
        for arg, default in zip(given.kwonlyargs, given.kw_defaults, strict=True)
        if default is None
    ]
    words: list[str] = []
    for arg in [*needed, *named]:
        if arg.annotation is None:
            msg = f"{arg.arg} has no annotation"
            raise UnwritableError(msg)
        prefix = f"{arg.arg}=" if arg in named else ""
        words.append(prefix + literal(arg.annotation, scalars))
    return ", ".join(words)


def plan(src: Path, names: list[str]) -> Plan:
    """Say how each public top-level function of some modules can be called.

    Args:
        src: The directory holding the nemik package.
        names: The modules, by dotted name.

    Returns:
        The calls, and the functions no call can be written for.

    """
    calls: Runs = {name: {} for name in names}
    unmeasured: Runs = {name: {} for name in names}
    for name in names:
        path = src / "nemik" / (name.replace(".", "/") + ".py")
        scalars = NUMS if path.with_suffix(".codon").exists() else SCALARS
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                try:
                    calls[name][node.name] = arguments(node, scalars)
                except UnwritableError as why:
                    unmeasured[name][node.name] = str(why)
    return Plan(calls, unmeasured)


def program(module: str, calls: dict[str, str]) -> str:
    """Write a program that calls functions of one module, to be compiled and not run.

    Args:
        module: The module, by dotted name.
        calls: The arguments of each call, by function.

    Returns:
        The program's source.

    """
    wanted = sorted(calls)
    if any("Num(" in words for words in calls.values()):
        wanted.append("Num")
    lines = [
        "import sys",
        "from pathlib import Path",
        *[f"from nemik.{module} import {name}" for name in wanted],
        f"if len(sys.argv) > {NEVER}:",
        *[f"    {name}({words})" for name, words in sorted(calls.items())],
    ]
    return "\n".join(lines) + "\n"


def compiles(build: Build, tree: Path, module: str, calls: dict[str, str]) -> str:
    """Compile one program over a staged tree.

    Args:
        build: Runs the compiler on a program, writing to an output path.
        tree: The staged tree (codon_census.stage, stripped).
        module: The module, by dotted name.
        calls: The arguments of each call, by function.

    Returns:
        "" when it compiles, otherwise Codon's first error.

    """
    stem = "_".join(["call", *module.split("."), *(calls if len(calls) == 1 else ())])
    path = tree / f"{stem}.py"
    path.write_text(program(module, calls), encoding="utf-8")
    out = tree / stem
    status, stderr = build(path, out)
    out.unlink(missing_ok=True)
    return "" if status == 0 else first_error(stderr)


def measure(src: Path, tree: Path, build: Build, planned: Plan) -> Runs:
    """Probe every callable function of a plan, one program each.

    Args:
        src: The directory holding the nemik package.
        tree: An empty scratch directory.
        build: Runs the compiler on a program, writing to an output path.
        planned: The plan of the package.

    Returns:
        The refused functions, each with its first error.

    """
    stage(src, tree, strip=True)
    jobs = [
        (module, name, words)
        for module, calls in planned.calls.items()
        for name, words in calls.items()
    ]

    def probe(job: tuple[str, str, str]) -> str:
        module, name, words = job
        return compiles(build, tree, module, {name: words})

    out: Runs = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for (module, name, _), error in zip(jobs, pool.map(probe, jobs), strict=True):
            if error:
                out.setdefault(module, {})[name] = error
    return out


def escaped(old: Runs, new: Runs, planned: Plan) -> Runs:
    """Find the entries that left the file while their functions can no longer be called.

    Args:
        old: The content of codon-runs.json before.
        new: Its content now.
        planned: The plan of the package now.

    Returns:
        Those entries, as they were.

    """
    out: Runs = {}
    for module, found in old.items():
        unmeasured = planned.unmeasured.get(module, {})
        for name, error in found.items():
            if name in unmeasured and name not in new.get(module, {}):
                out.setdefault(module, {})[name] = error
    return out


def accepted_calls(planned: Plan, runs: Runs, module: str) -> dict[str, str]:
    """Give the calls of a module that the file says Codon accepts: those it does not list.

    Args:
        planned: The plan of the package.
        runs: The content of codon-runs.json.
        module: The module, by dotted name.

    Returns:
        The arguments of each accepted call, by function.

    """
    owed = runs.get(module, {})
    calls = planned.calls[module]
    return {name: words for name, words in calls.items() if name not in owed}


def unknown(planned: Plan, runs: Runs) -> list[str]:
    """Name the entries of the file that are no public function of a planned module.

    Args:
        planned: The plan of the package.
        runs: The content of codon-runs.json.

    Returns:
        `module.function`, sorted.

    """
    return sorted(
        f"{module}.{name}"
        for module, found in runs.items()
        for name in found
        if name not in planned.calls.get(module, {})
        and name not in planned.unmeasured.get(module, {})
    )


def counts(planned: Plan, runs: Runs) -> Counts:
    """Count the public functions three ways.

    Args:
        planned: The plan of the package.
        runs: The content of codon-runs.json.

    Returns:
        Accepted, refused and unmeasured; together, every public function planned. A refused one
        that can no longer be called stays refused.

    """
    refused = sum(len(found) for found in runs.values())
    accepted = sum(len(accepted_calls(planned, runs, m)) for m in planned.calls)
    unmeasured = sum(
        name not in runs.get(module, {})
        for module, found in planned.unmeasured.items()
        for name in found
    )
    return Counts(accepted, refused, unmeasured)


def off_baseline(root: Path) -> list[str]:
    """List the modules that Codon imports: those codon-baseline.json does not hold.

    Args:
        root: The repository root.

    Returns:
        The modules, by dotted name.

    """
    held: object = json.loads((root / BASELINE).read_text(encoding="utf-8"))
    base = cast("dict[str, object]", held)
    return [name for name in modules(root / "src") if name not in base]


def parse_runs(text: str) -> Runs:
    """Read the text of a codon-runs.json.

    Args:
        text: The text.

    Returns:
        Its content.

    """
    held: object = json.loads(text)
    return cast("Runs", held)


def read_runs(root: Path) -> Runs:
    """Read codon-runs.json.

    Args:
        root: The repository root.

    Returns:
        Its content.

    """
    return parse_runs((root / RUNS_FILE).read_text(encoding="utf-8"))


def runs_at(root: Path, sha: str) -> Runs:
    """Read codon-runs.json as a commit holds it.

    Args:
        root: The repository, or a worktree of it.
        sha: The commit.

    Returns:
        Its content; nothing when the commit has no such file.

    Raises:
        RuntimeError: git could not say, so nothing can be compared.

    """
    git = ["git", "-C", str(root)]
    listed = capture([*git, "ls-tree", "--name-only", sha, "--", RUNS_FILE])
    if listed.returncode == 0 and not listed.stdout:
        return {}
    shown = capture([*git, "show", f"{sha}:{RUNS_FILE}"])
    if listed.returncode != 0 or shown.returncode != 0:
        msg = f"git could not read {RUNS_FILE} at {sha}: {shown.stderr.strip()}"
        raise RuntimeError(msg)
    return parse_runs(shown.stdout)


def write_runs(root: Path, codon: Path, planned: Plan) -> None:
    """Probe the package and write codon-runs.json, keeping the entries that may not leave it.

    Args:
        root: The repository root.
        codon: The pinned compiler.
        planned: The plan of the package.

    """
    # nemik:W762, W962: Codon aborts on some programs, and an abort must leave no core file
    resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
    os.environ["OPENBLAS_NUM_THREADS"] = "1"

    def build(path: Path, out: Path) -> tuple[int, str]:
        words = [str(codon), "build", "-o", str(out), str(path)]
        done = capture(words, cwd=path.parent)
        return done.returncode, done.stderr

    with tempfile.TemporaryDirectory() as tmp:
        found = measure(root / "src", Path(tmp), build, planned)
    for module, kept in escaped(read_runs(root), found, planned).items():
        found.setdefault(module, {}).update(kept)
    text = json.dumps(found, indent=1, sort_keys=True) + "\n"
    (root / RUNS_FILE).write_text(text, encoding="utf-8")


class Options(argparse.Namespace):
    """The parsed command line of tools/codon_runs.py."""

    root: Path
    write: Path | None
    since: str


def main(argv: list[str] | None = None) -> int:
    """Print the counts of codon-runs.json and check it, or measure and write it first.

    Args:
        argv: The command line.

    Returns:
        0, 1 when the file names no function or lost an entry that did not compile, or 7 when git
        could not say what the file held before.

    """
    ap = argparse.ArgumentParser(description=(main.__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--write", type=Path, metavar="CODON", help="the pinned compiler")
    ap.add_argument("--since", default="", metavar="SHA", help="compare with a commit")
    args = ap.parse_args(argv, namespace=Options())
    planned = plan(args.root / "src", off_baseline(args.root))
    if args.write is not None:
        write_runs(args.root, args.write, planned)
    runs = read_runs(args.root)
    got = counts(planned, runs)
    sys.stdout.write(
        f"accepted {got.accepted}, refused {got.refused}, unmeasured {got.unmeasured}\n"
    )
    try:
        old = runs_at(args.root, args.since) if args.since else {}
    except RuntimeError as err:
        sys.stdout.write(f"codon_runs: could not judge: {err}\n")
        return UNJUDGED
    said = [f"{name}: {GONE}\n" for name in unknown(planned, runs)]
    for module, found in escaped(old, runs, planned).items():
        said += [f"{module}.{name}: {ESCAPED}\n" for name in found]
    sys.stdout.writelines(said)
    return 1 if said else 0


if __name__ == "__main__":
    raise SystemExit(main())
