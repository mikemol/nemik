# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2208: the tests whose bazel target is given only the modules that they can import.

Every other target takes the whole package through //:.venv, so a change of any module of
src/nemik runs it again. A narrow target takes a venv of the dependencies alone (//:.venv_deps)
and the files of its imports, read from the source here and named in bazel/narrow_tests.bzl.
nemik is not in that venv: a module that the list leaves out cannot be imported, so a list that
is too short fails the test and never reads another copy.

A test MAY be narrow when its imports are all it takes: `reasons` names what says otherwise.
wide-tests.json lists those that may be and are not yet. It is a registered ratchet, so it only
falls, and a new test that may be narrow is narrow from the start. A listed test that the rules
come to refuse stays listed, with the rule: only a test that is narrowed, or deleted, leaves.

    python3 tools/narrow_tests.py            check bazel/narrow_tests.bzl and wide-tests.json
    python3 tools/narrow_tests.py --write    regenerate both, taking no test out of the second
    python3 tools/narrow_tests.py --since SHA    and refuse a test that left it and is not narrow
"""

import argparse
import ast
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import TYPE_CHECKING, cast

from codon_walls import DYNAMIC, Facts, closure, read_facts, read_package, targets
from mikemol.procrun.proc import capture

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).resolve().parents[1]
CONES_FILE = "bazel/narrow_tests.bzl"
WIDE_FILE = "wide-tests.json"
# what wide-tests.json says of a test that may be narrow, and of one that may no longer
WHOLE = "takes the whole package"
REFUSED = "takes the whole package, and may no longer be narrow, file"
UNJUDGED = 7
ESCAPED = f"left {WIDE_FILE} and is not narrow: it stays listed, and counts"
HEADER = '''"""The files of src/nemik that each narrow test's target is given (nemik:W2208).

A test's import closure, read from the source. tools/narrow_tests.py --write regenerates this,
and tests/test_narrow_tests.py fails when it is stale.
"""

NARROW_TESTS = {
'''
# importlib reads the package's data files and what is installed; subprocess starts a program
TAKERS = re.compile(r"(?:from|import) (importlib|subprocess)\b")
# A name by which the env of the test targets gives a file or a program
GIVEN = re.compile(r'"(NEMIK_\w+)": "\$\(')
NAMED = re.compile(r"nemik\.([\w.]*\w)")


def _strings(code: ast.AST) -> str:
    # The texts of a file, one after another
    nodes = [n for n in ast.walk(code) if isinstance(n, ast.Constant)]
    return "\n".join(n.value for n in nodes if isinstance(n.value, str))


def more_than_imports(path: Path, facts: Facts, given: list[str]) -> list[str]:
    """Say what a file takes beside its imports.

    Args:
        path: The file.
        facts: What was read of it (`read_facts`).
        given: The names by which a target's env gives a file or a program.

    Returns:
        Each thing: an import by a computed name, the file's own path, the programs beside its
        interpreter, a name of `given`, or a library that reads files or starts programs.

    """
    code = ast.parse(path.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(code) if isinstance(n, ast.Name)}
    parts = {n.attr for n in ast.walk(code) if isinstance(n, ast.Attribute)}
    held = _strings(code)
    out = ["imports by a computed name"] if DYNAMIC in facts.constructs else []
    out += ["uses __file__"] if "__file__" in names else []
    out += ["uses sys.executable"] if "sys" in names and "executable" in parts else []
    out += [f"names {name}" for name in given if name in held]
    takers = {found.group(1) for line in facts.imports if (found := TAKERS.match(line))}
    return out + [f"imports {name}" for name in sorted(takers)]


class Tree:
    """What the rules read of a repository, each file once."""

    def __init__(self, root: Path) -> None:
        """Read the package, the build file and the names of the helpers."""
        self.root = root
        self.package = read_package(root / "src")
        self.build = (root / "BUILD.bazel").read_text(encoding="utf-8")
        self.given = sorted({found.group(1) for found in GIVEN.finditer(self.build)})
        helpers = [*root.glob("tests/*.py"), *root.glob("tools/*.py")]
        self.helpers = {path.stem for path in helpers}
        self.more = {
            module: more_than_imports(self.file(module), facts, self.given)
            for module, facts in self.package.items()
        }

    def file(self, module: str) -> Path:
        """Find the file of a module.

        Returns:
            Its path: the __init__.py of a package.

        """
        base = self.root / "src" / "nemik"
        at = base if module == "nemik" else base.joinpath(*module.split("."))
        return at / "__init__.py" if at.is_dir() else at.with_suffix(".py")

    def reach(self, facts: Facts) -> list[str]:
        """Name every module that a file's imports run.

        Returns:
            The dotted names, sorted; `nemik` is always one. What is imported under
            `if TYPE_CHECKING:` is not run, and is left out.

        """
        known = set(self.package)
        first = {m for ref in facts.nemik for m in targets(ref, known)}
        return sorted({"nemik"}.union(*(closure(m, self.package) for m in first)))


def reasons(tree: Tree, test: str) -> Iterator[str]:
    """Say why a test's target cannot be given its imports alone.

    Args:
        tree: The repository.
        test: The test's file, from the root.

    Yields:
        Each reason; none when it can.

    """
    path = tree.root / test
    facts = read_facts(path)
    if f'"{test}"' in tree.build:
        yield "BUILD.bazel names it"
    if not facts.nemik:
        yield "imports nothing of nemik"
    beside = {line.split()[1].split(".")[0] for line in facts.imports} & tree.helpers
    for helper in sorted(beside):
        yield f"imports {helper}"
    yield from more_than_imports(path, facts, tree.given)
    mods = tree.reach(facts)
    # monkeypatch takes a module by its name in a string
    held = _strings(ast.parse(path.read_text(encoding="utf-8")))
    spelled = {found.group(1) for found in NAMED.finditer(held)}
    for module in sorted((spelled & set(tree.package)) - set(mods)):
        yield f"names nemik.{module}, which it does not import"
    for module in mods:
        for more in tree.more[module]:
            yield f"nemik.{module} {more}"


def able(tree: Tree) -> dict[str, list[str]]:
    """Find the tests that can be narrow, each with the files it is to be given.

    Args:
        tree: The repository.

    Returns:
        {the test's file: the files of src/nemik, sorted}.

    """
    out: dict[str, list[str]] = {}
    for path in sorted(tree.root.glob("tests/test_*.py")):
        test = path.relative_to(tree.root).as_posix()
        if not any(reasons(tree, test)):
            mods = tree.reach(read_facts(path))
            files = {tree.file(m).relative_to(tree.root).as_posix() for m in mods}
            out[test] = sorted(files)
    return out


def parse_wide(text: str) -> dict[str, str]:
    """Read the text of a wide-tests.json.

    Returns:
        What it says of each test it lists.

    """
    parsed: object = json.loads(text)
    return cast("dict[str, str]", parsed)


def wide_at(root: Path, sha: str) -> dict[str, str]:
    """Read wide-tests.json as a commit holds it.

    Args:
        root: The repository, or a worktree of it.
        sha: The commit.

    Returns:
        Its content; nothing when the commit has no such file.

    Raises:
        RuntimeError: git could not say, so nothing can be compared.

    """
    git = ["git", "-C", str(root)]
    listed = capture([*git, "ls-tree", "--name-only", sha, "--", WIDE_FILE])
    if listed.returncode == 0 and not listed.stdout:
        return {}
    shown = capture([*git, "show", f"{sha}:{WIDE_FILE}"])
    if listed.returncode != 0 or shown.returncode != 0:
        msg = f"git could not read {WIDE_FILE} at {sha}: {shown.stderr.strip()}"
        raise RuntimeError(msg)
    return parse_wide(shown.stdout)


def renamed(root: Path, sha: str) -> dict[str, str]:
    """Ask git which files of tests/ were renamed since a commit.

    Args:
        root: The repository, or a worktree of it; a file that git does not track is not seen.
        sha: The commit.

    Returns:
        {the name then: the name now}. A file rewritten by more than half is a new one to git.

    Raises:
        RuntimeError: git could not say.

    """
    # -z: a name is given as it is, and not quoted for a tab or a letter beyond ASCII (nemik:W3387)
    words = ["diff", "-z", "--name-status", "--find-renames", "--diff-filter=R", sha]
    done = capture(["git", "-C", str(root), *words, "--", "tests"])
    if done.returncode != 0:
        msg = f"git could not compare with {sha}: {done.stderr.strip()}"
        raise RuntimeError(msg)
    fields = done.stdout.split("\0")  # score, old name, new name, and again
    return dict(zip(fields[1::3], fields[2::3], strict=True))


def settled(tree: Tree, wide: dict[str, str]) -> dict[str, str]:
    """Say of each listed test what the source says now, and drop none.

    A test that the rules came to refuse stays, with the file's sha256 when that was written and
    the rule: it is as wide as it was, and to take it out would count as a fall what narrowed
    nothing. What is written of it stands for as long as that rule refuses it.

    Args:
        tree: The repository.
        wide: What the file says.

    Returns:
        What it should say.

    """
    out: dict[str, str] = {}
    for test, said in wide.items():
        path = tree.root / test
        whys = list(reasons(tree, test)) if path.is_file() else []
        out[test] = said if whys else WHOLE
        if whys and not any(said.endswith(f": {why}") for why in whys):
            sha = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
            out[test] = f"{REFUSED} {sha}: {whys[0]}"
    return out


def escaped(tree: Tree, old: dict[str, str], new: dict[str, str]) -> list[str]:
    """Find the tests that left the list and are not narrow.

    Args:
        tree: The repository now.
        old: What the list held before.
        new: What it holds now.

    Returns:
        Their files. A test that is no longer in the tree has no target, and is not one of them.

    """
    left = sorted(test for test in old if test not in new)
    here = [test for test in left if (tree.root / test).is_file()]
    return [test for test in here if any(reasons(tree, test))]


def read_wide(root: Path) -> dict[str, str]:
    """Read the tests that count as wide.

    Args:
        root: The repository root.

    Returns:
        What the file says of each.

    """
    return parse_wide((root / WIDE_FILE).read_text(encoding="utf-8"))


def render(cones: dict[str, list[str]]) -> str:
    """Make the text of bazel/narrow_tests.bzl.

    Args:
        cones: The files of each narrow test.

    Returns:
        The text, tests sorted.

    """
    rows = [
        f'    "{test}": [\n' + "".join(f'        "{p}",\n' for p in files) + "    ],\n"
        for test, files in sorted(cones.items())
    ]
    return HEADER + "".join(rows) + "}\n"


def narrow(tree: Tree, wide: dict[str, str]) -> dict[str, list[str]]:
    """Give the narrow tests: those that can be, but for the listed ones.

    Args:
        tree: The repository.
        wide: The listed ones.

    Returns:
        The files of each.

    """
    return {test: files for test, files in able(tree).items() if test not in wide}


def problems(root: Path) -> list[str]:
    """Compare the two files with the source.

    Args:
        root: The repository root.

    Returns:
        What is wrong, one line each.

    """
    tree, wide = Tree(root), read_wide(root)
    out = [
        f"{WIDE_FILE} lists {test}, which is not there: take it out"
        for test in wide
        if not (root / test).is_file()
    ]
    held = (root / CONES_FILE).read_text(encoding="utf-8")
    stale = [CONES_FILE] if held != render(narrow(tree, wide)) else []
    stale += [WIDE_FILE] if wide != settled(tree, wide) else []
    out += [f"{name} is stale; run tools/narrow_tests.py --write" for name in stale]
    return out


def write(root: Path, moved: dict[str, str]) -> None:
    """Write both files from the source; no test leaves or joins wide-tests.json by it.

    Args:
        root: The repository root.
        moved: The renamed tests (`renamed`), whose lines go to their new names.

    """
    tree = Tree(root)
    wide = {moved.get(test, test): said for test, said in read_wide(root).items()}
    text = render(narrow(tree, wide))
    (root / CONES_FILE).write_text(text, encoding="utf-8")
    text = json.dumps(settled(tree, wide), indent=1) + "\n"
    (root / WIDE_FILE).write_text(text, encoding="utf-8")


class Options(argparse.Namespace):
    """The parsed command line of tools/narrow_tests.py."""

    root: Path
    write: bool
    since: str


def main(argv: list[str] | None = None) -> int:
    """Check the lists of the narrow and the wide tests, or write them first.

    A test renamed since the commit is the same test: its new name is looked for in the list.

    Args:
        argv: The command line.

    Returns:
        0, 1 when a file does not agree with the source or lost a test that is not narrow, or 7
        when git could not say what the file held before, and then nothing is written.

    """
    ap = argparse.ArgumentParser(description=(main.__doc__ or "").splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--write", action="store_true", help="regenerate both files")
    ap.add_argument("--since", default="", metavar="SHA", help="compare with a commit")
    args = ap.parse_args(argv, namespace=Options())
    try:
        held = wide_at(args.root, args.since) if args.since else {}
        moved = renamed(args.root, args.since) if args.since else {}
    except RuntimeError as err:
        sys.stdout.write(f"narrow_tests: could not judge: {err}\n")
        return UNJUDGED
    if args.write:
        write(args.root, moved)
    old = {moved.get(test, test): said for test, said in held.items()}
    gone = escaped(Tree(args.root), old, read_wide(args.root))
    wrong = problems(args.root) + [f"{test}: {ESCAPED}" for test in gone]
    sys.stdout.writelines(f"{line}\n" for line in wrong)
    return int(bool(wrong))


if __name__ == "__main__":
    raise SystemExit(main())
