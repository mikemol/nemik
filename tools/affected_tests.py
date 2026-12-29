# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3170: the tests a change reaches, read from the tree and not remembered.

A run before the gate names some tests, and a list made by hand twice left out the one the gate then
failed on (2026-12-26: test_codon_wall_calibration reads codon-baseline.json, test_alarm_delivery
calls nemik.wake.undelivered). Bazel cannot say which: every test takes the whole package through
//:.venv, so its reverse dependencies are all of them.

The unit is a top-level name of a python file of src/nemik, tools, checks or tests. A name is
changed when its source is, and then every name that uses it is, in its own file or through an
import, until nothing is added. A changed file that is not python changes the names that write its
file name. What cannot be told apart is taken whole: a module used as a value changes its user when
anything in it does, and a statement outside every definition changes its whole file.

A call that loads a module by a computed name uses every name there is.

A test is picked when it changed; when it uses a changed name; when it runs a command that ends in
one (pyproject.toml's scripts) or starts a module that has one; when it writes the name of a
changed data file or tool; or when BUILD.bazel gives it a changed file by a clause of its own
(nemik:W3267), as it does for the tests that read a whole tree as text.

tests/conftest.py is part of every test, so a change that reaches it
picks them all. A changed class of src/nemik changes its whole module (nemik:W3184): a test can be
handed an object of it and name neither the class nor what made the object. A change of a file that
sets up every bazel run picks them all (nemik:W3216). NOT SEEN: a test that is handed
such an object and names nothing else of that module, nor anything that uses it; and how a changed
BUILD.bazel runs a test that does not write its name.

    python3 tools/affected_tests.py BASE [REF]     print the names, each with the change it follows
"""

import argparse
import ast
import io
import re
import sys
import tarfile
import tomllib
from pathlib import Path
from typing import NamedTuple, cast

from mikemol.procrun.proc import capture_bytes

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = "src/nemik/"
TREES = ("tools/", "checks/", "tests/")
CONFTEST = "tests/conftest.py"
PYPROJECT = "pyproject.toml"
# nemik:W3216: what bazel, its rules or its locked packages are, for every test there is
SETTINGS = {
    ".bazelignore",
    ".bazelrc",
    ".bazelversion",
    "MODULE.bazel",
    "MODULE.bazel.lock",
    "uv.lock",
}
# The one *.bzl that is not of them: the names of the test files. A line of it is a target of its
# own and changes no other, and every stack that adds a test changes it
NAMES = "bazel/nemik_tests.bzl"
ANY = ""  # the name of a use that could be of anything in the module


class Use(NamedTuple):
    """A top-level name of a module, or ANY of them."""

    module: str
    name: str


# what a call that loads a module by a computed name uses: any name of any module
EVERYTHING = Use("", ANY)
LOADERS = {
    "import_module",
    "__import__",
    "spec_from_file_location",
    "run_path",
    "run_module",
}


class File(NamedTuple):
    """One python file: what each top-level name's source is and uses, and the same of the rest."""

    module: str
    sources: dict[str, str]
    uses: dict[str, frozenset[Use]]
    rest: str
    rest_uses: frozenset[Use]


class Hint(NamedTuple):
    """A text that ties whoever writes it to a change, and the changed file it follows."""

    text: re.Pattern[str]
    why: str


def sets_up_every_run(path: str) -> bool:
    """Tell a file that every bazel run is set up from.

    Args:
        path: The file, from the root of the repository.

    Returns:
        Whether it is one of SETTINGS, a patch of a rule set, or a file of rules (*.bzl, by its
        shape, so that a new one counts) other than the list of the tests.

    """
    if path in SETTINGS or path.startswith("patches/"):
        return True
    return path.endswith(".bzl") and path != NAMES


def module_of(path: str) -> str:
    """Name the module a python file is imported as.

    Args:
        path: The file, from the root of the repository.

    Returns:
        `nemik.x` under src/nemik, the file's own name in tools, checks and tests, else "".

    """
    if path.startswith(PACKAGE) and path.endswith(".py"):
        inner = path.removeprefix(PACKAGE).removesuffix(".py").replace("/", ".")
        return f"nemik.{inner}".removesuffix(".__init__")
    if path.startswith(TREES) and path.endswith(".py") and path.count("/") == 1:
        return path.rpartition("/")[2].removesuffix(".py")
    return ""


def _bound(tree: ast.Module) -> dict[str, str]:
    # What each imported name stands for, as a dotted path
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                first = alias.name.partition(".")[0]
                out[alias.asname or first] = alias.name if alias.asname else first
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for alias in node.names:
                out[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return out


def _defined(node: ast.stmt) -> list[str]:
    # The names a top-level statement binds; an import's are read by _bound
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return [node.name]
    if isinstance(node, ast.ClassDef):
        return [node.name]
    targets: list[ast.expr] = []
    if isinstance(node, ast.Assign):
        targets = node.targets
    elif isinstance(node, ast.AnnAssign | ast.AugAssign):
        targets = [node.target]
    return [n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)]


def _is_quiet(node: ast.stmt) -> bool:
    # Statements that do nothing when the file is imported: imports, texts, the __main__ guard
    if isinstance(node, ast.Import | ast.ImportFrom):
        return True
    if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
        return True
    return isinstance(node, ast.If) and "__name__" in ast.unparse(node.test)


def _chain(node: ast.AST) -> list[str]:
    # The parts of `a.b.c`; none for anything else
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    return [node.id, *reversed(parts)] if isinstance(node, ast.Name) else []


class Reader:
    """Reads one python file into what its names use, given which modules there are."""

    known: frozenset[str]
    module: str
    bound: dict[str, str]
    names: frozenset[str]

    def __init__(self, known: frozenset[str], module: str, tree: ast.Module) -> None:
        """Hold what the file's imports can mean, and the names it defines."""
        self.known = known
        self.module = module
        self.bound = _bound(tree)
        self.names = frozenset(name for node in tree.body for name in _defined(node))

    def resolve(self, dotted: str) -> set[Use]:
        """Find the module and the name that a dotted path means.

        Returns:
            The use, ANY when the path is the module itself; none for a module that is not ours.

        """
        parts = dotted.split(".")
        for cut in range(len(parts), 0, -1):
            module = ".".join(parts[:cut])
            if module in self.known:
                return {Use(module, parts[cut] if cut < len(parts) else ANY)}
        return set()

    def uses(self, node: ast.AST) -> set[Use]:
        """Collect what a piece of the file uses.

        Returns:
            The uses, of the file's own names and of its import lines included.

        """
        chain = _chain(node)
        if not chain:
            out = {u for c in ast.iter_child_nodes(node) for u in self.uses(c)}
            if isinstance(node, ast.Call) and LOADERS & {*_chain(node.func)[-1:]}:
                out.add(EVERYTHING)
            return out
        first = chain[0]
        if first in self.bound:
            line = Use(self.module, _line(first))
            return {line, *self.resolve(".".join([self.bound[first], *chain[1:]]))}
        return {Use(self.module, first)} if first in self.names else set()


def _line(name: str) -> str:
    # The import that binds a name, apart from the name: the name changes with what it stands for,
    # and the line only when it is written another way
    return f"import {name}"


def read(path: str, text: str, known: frozenset[str]) -> File:
    """Read one python file.

    Args:
        path: The file, from the root of the repository.
        text: Its source.
        known: Every module there is (`module_of`).

    Returns:
        Its names. An imported name is one of them, and uses what it stands for.

    """
    tree = ast.parse(text)
    reader = Reader(known, module_of(path), tree)
    sources = {name: f"import {what}\n" for name, what in reader.bound.items()}
    sources.update({_line(name): text for name, text in sources.items()})
    uses = {name: reader.resolve(what) for name, what in reader.bound.items()}
    rest: list[str] = []
    rest_uses: set[Use] = set()
    for node in tree.body:
        found, defined = reader.uses(node), _defined(node)
        for name in defined:
            sources[name] = sources.get(name, "") + ast.unparse(node) + "\n"
            uses.setdefault(name, set()).update(found)
        if not defined and not _is_quiet(node):
            rest.append(ast.unparse(node))
            rest_uses |= found
    # An object of a class can reach a test that names neither the class nor what made the object,
    # so in the package every name uses the classes beside it
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    if path.startswith(PACKAGE):
        for found in uses.values():
            found.update(Use(reader.module, node.name) for node in classes)
    frozen = {name: frozenset(found) for name, found in uses.items()}
    return File(reader.module, sources, frozen, "\n".join(rest), frozenset(rest_uses))


def _word(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![\w-]){re.escape(name)}(?![\w-])")


def _moved(was: File, now: File) -> set[str]:
    # The names of one file whose own source differs; all of them when the rest of the file does
    names = {*was.sources, *now.sources}
    if was.rest != now.rest:
        return names
    return {name for name in names if was.sources.get(name) != now.sources.get(name)}


def seeds(
    changed: list[str], old: dict[str, File], new: dict[str, File]
) -> dict[Use, str]:
    """Name what changed by its own source, or by writing a changed data file's name.

    Args:
        changed: The changed paths, from the root of the repository.
        old: The changed python files before, by path.
        new: Every python file after.

    Returns:
        {a changed name: the changed file it follows}.

    """
    out: dict[Use, str] = {}
    for path in changed:
        module = module_of(path)
        if module:
            blank = File(module, {}, {}, "", frozenset())
            for name in _moved(old.get(path, blank), new.get(path, blank)):
                out[Use(module, name)] = path
            continue
        word = _word(path.rpartition("/")[2])
        for file in new.values():
            for name, source in file.sources.items():
                if word.search(source):
                    out.setdefault(Use(file.module, name), path)
    return out


def spread(start: dict[Use, str], files: list[File]) -> dict[Use, str]:
    """Follow changed names to every name that uses them, until none is added.

    Args:
        start: The changed names, each with the changed file it follows.
        files: Every python file.

    Returns:
        The start and what it reaches. A changed name is also a change of ANY in its module.

    """
    users: dict[Use, list[Use]] = {}
    for file in files:
        for name, used in file.uses.items():
            for use in used:
                users.setdefault(use, []).append(Use(file.module, name))
        for use in file.rest_uses:
            whole = [Use(file.module, name) for name in file.sources]
            users.setdefault(use, []).extend(whole)
    out = dict(start)
    todo = list(start)
    while todo:
        at = todo.pop()
        some = Use(at.module, ANY)
        for reached in [EVERYTHING, some, *users.get(at, []), *users.get(some, [])]:
            if reached not in out:
                out[reached] = out[at]
                todo.append(reached)
    return out


def hints(
    changed: list[str], paths: list[str], reached: dict[Use, str], pyproject: str
) -> list[Hint]:
    """List the texts by which a test follows a change without importing it.

    Args:
        changed: The changed paths.
        paths: Every python file.
        reached: The changed names (`spread`).
        pyproject: The text of pyproject.toml.

    Returns:
        The commands whose entry point is reached, and the file names of changed data files and of
        reached tools.

    """
    parsed: object = tomllib.loads(pyproject)
    project = cast("dict[str, dict[str, dict[str, str]]]", parsed)["project"]
    out: list[Hint] = []
    for command, entry in project.get("scripts", {}).items():
        module, _, function = entry.partition(":")
        if Use(module, function) in reached:
            out.append(Hint(_word(command), reached[Use(module, function)]))
    data = [path for path in changed if not module_of(path)]
    out += [Hint(_word(path.rpartition("/")[2]), path) for path in data]
    for path in paths:
        whole = Use(module_of(path), ANY)
        if path.startswith(("tools/", "checks/")) and whole in reached:
            out.append(Hint(_word(path.rpartition("/")[2]), reached[whole]))
    return out


def _starts(reached: dict[Use, str]) -> list[Hint]:
    # What a string of a test holds when the test runs a module that has a reached name: the name by
    # itself, as after "-m" in a list of words, or a line of code
    names = {re.escape(use.module): why for use, why in reached.items() if use.module}
    return [
        Hint(re.compile(rf"^{name}$|(?:-m|import|from) +{name}\b", re.MULTILINE), why)
        for name, why in names.items()
    ]


class FormError(ValueError):
    """BUILD.bazel holds a form that is not read here, so what a test is given is not known."""

    def __init__(self, node: ast.AST) -> None:
        """Say which form it is."""
        super().__init__(f"BUILD.bazel: a form that is not read: {ast.unparse(node)}")


def _pattern(glob: str) -> re.Pattern[str]:
    # A glob of bazel: ** stands for any folders, * for a part of one name. The NUL holds the place
    # of a star of the pattern, so that the last replacement does not take it for one of the glob
    text = re.escape(glob).replace(r"\*\*/", "(?:.\0/)?").replace(r"\*\*", ".\0")
    return re.compile(text.replace(r"\*", "[^/]\0").replace("\0", "*"))


class Clauses:
    """Reads the data expression of BUILD.bazel's test targets for one test (nemik:W3267).

    It knows the forms that stand there and raises on any other, so that a clause of a new form is
    not passed over in silence. A text is a list of one.
    """

    names: dict[str, list[str]]
    files: list[str]

    def __init__(self, names: dict[str, list[str]], files: list[str]) -> None:
        """Hold what each name means, `src` included, and the files there are."""
        self.names = names
        self.files = files

    def texts(self, node: ast.expr) -> list[str]:
        """Evaluate an expression that gives a list, or one text; FormError for another form.

        Returns:
            The texts.

        """
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.List | ast.Tuple):
            return [text for part in node.elts for text in self.texts(part)]
        if isinstance(node, ast.Name) and node.id in self.names:
            return self.names[node.id]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self.texts(node.left) + self.texts(node.right)
        if isinstance(node, ast.IfExp):
            return self.texts(node.body if self.holds(node.test) else node.orelse)
        return self._picked(node)

    def _picked(self, node: ast.expr) -> list[str]:
        # The two forms that choose from a longer list
        if isinstance(node, ast.ListComp):
            return self._kept(node)
        if isinstance(node, ast.Call) and _chain(node.func) == ["glob"]:
            return self._found(node)
        raise FormError(node)

    def _kept(self, node: ast.ListComp) -> list[str]:
        # [f for f in A_LIST if ..]
        rule = node.generators[0]
        name = ast.unparse(rule.target)
        if len(node.generators) > 1 or ast.unparse(node.elt) != name:
            raise FormError(node)
        out: list[str] = []
        for text in self.texts(rule.iter):
            each = Clauses({**self.names, name: [text]}, self.files)
            if all(each.holds(test) for test in rule.ifs):
                out.append(text)
        return out

    def _found(self, node: ast.Call) -> list[str]:
        # glob([..], exclude = [..]); allow_empty says nothing of what is found
        words = {word.arg: word.value for word in node.keywords}
        if len(node.args) != 1 or not {*words} <= {"exclude", "allow_empty"}:
            raise FormError(node)
        out = self._matching(self.texts(node.args[0]))
        if "exclude" in words:
            left_out = {*self._matching(self.texts(words["exclude"]))}
            out = [path for path in out if path not in left_out]
        return out

    def _matching(self, globs: list[str]) -> list[str]:
        patterns = [_pattern(glob) for glob in globs]
        return [f for f in self.files if any(p.fullmatch(f) for p in patterns)]

    def holds(self, node: ast.expr) -> bool:
        """Evaluate a condition.

        Returns:
            Whether it holds.

        Raises:
            FormError: For a form that is not read here.

        """
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            return all(self.holds(part) for part in node.values)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not self.holds(node.operand)
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            return self._compares(node)
        if isinstance(node, ast.Call) and _chain(node.func)[1:] == ["startswith"]:
            whole = self.names[_chain(node.func)[0]][0]
            return whole.startswith(self.texts(node.args[0])[0])
        raise FormError(node)

    def _compares(self, node: ast.Compare) -> bool:
        left, right = self.texts(node.left), self.texts(node.comparators[0])
        if isinstance(node.ops[0], ast.Eq):
            return left == right
        if isinstance(node.ops[0], ast.NotEq):
            return left != right
        if isinstance(node.ops[0], ast.In):
            return left[0] in right
        if isinstance(node.ops[0], ast.NotIn):
            return left[0] not in right
        raise FormError(node)


def _terms(node: ast.expr) -> list[ast.expr]:
    # The parts of `a + b + c`
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return [*_terms(node.left), *_terms(node.right)]
    return [node]


def _lists(text: str) -> dict[str, list[str]]:
    # The names that a file sets to a plain list of texts at its top; no other is one here
    out: dict[str, list[str]] = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.List):
            texts = [n.value for n in node.value.elts if isinstance(n, ast.Constant)]
            plain = [value for value in texts if isinstance(value, str)]
            if len(plain) == len(node.value.elts):
                out.update(dict.fromkeys(_defined(node), plain))
    return out


def _names_src(node: ast.expr) -> bool:
    return any(isinstance(n, ast.Name) and n.id == "src" for n in ast.walk(node))


def owned(build: str, lists: list[str], files: list[str]) -> dict[str, list[str]]:
    """Read which files BUILD.bazel gives a test of its own (nemik:W3267).

    Those are the clauses that stand under a condition. What every test is given stays out: it is
    BUILD.bazel itself among others, and a change of it would pick every test.

    Args:
        build: The text of BUILD.bazel.
        lists: The texts of the *.bzl files that it loads lists of files from.
        files: Every file of the commit.

    Returns:
        {the file of a test: the files and labels}, for each tests/test_*.py.

    Raises:
        ValueError: When there is not one data expression by the test's own file.

    """
    named: dict[str, list[str]] = {}
    for text in [*lists, build]:
        named.update(_lists(text))
    words = [n for n in ast.walk(ast.parse(build)) if isinstance(n, ast.keyword)]
    given = [n.value for n in words if n.arg == "data" and _names_src(n.value)]
    if len(given) != 1:
        message = f"BUILD.bazel: {len(given)} data expressions name src, not one"
        raise ValueError(message)
    clauses = [term for term in _terms(given[0]) if isinstance(term, ast.IfExp)]
    out: dict[str, list[str]] = {}
    for src in files:
        if re.fullmatch(r"tests/test_\w+\.py", src):
            reader = Clauses({**named, "src": [src]}, files)
            out[src] = [text for clause in clauses for text in reader.texts(clause)]
    return out


def _strings(text: str) -> str:
    # The string constants of a file, one after another
    nodes = [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.Constant)]
    return "\n".join(n.value for n in nodes if isinstance(n.value, str))


def affected(
    changed: list[str],
    old: dict[str, str],
    new: dict[str, str],
    pyproject: str,
    *own: dict[str, list[str]],
) -> dict[str, str]:
    """Find the files of tests/ that a change reaches.

    Args:
        changed: The changed paths, from the root of the repository.
        old: The python files before, by path.
        new: The python files after.
        pyproject: The text of pyproject.toml after.
        own: The files that BUILD.bazel gives each test of its own (`owned`), before and after: a
            file that goes is given to its tests before the change alone.

    Returns:
        {the file of tests/: the changed path it follows}, helpers included.

    """
    known = frozenset(module_of(path) for path in {*old, *new})
    was = {path: read(path, old[path], known) for path in changed if path in old}
    now = {path: read(path, text, known) for path, text in new.items()}
    reached = spread(seeds(changed, was, now), list(now.values()))
    ties, starts = hints(changed, list(new), reached, pyproject), _starts(reached)
    out: dict[str, str] = {}
    for path, file in now.items():
        if path.startswith("tests/"):
            used = {use for found in file.uses.values() for use in found}
            held = _strings(new[path])
            whys = [path] if path in changed else []
            whys += sorted(reached[u] for u in used | file.rest_uses if u in reached)
            whys += [hint.why for hint in ties if hint.text.search(new[path])]
            whys += [hint.why for hint in starts if hint.text.search(held)]
            given = {text for each in own for text in each.get(path, [])}
            whys += [text for text in changed if text in given]
            if whys:
                out[path] = whys[0]
    whole = [out[CONFTEST]] if CONFTEST in out else []
    whole += [path for path in changed if sets_up_every_run(path)]
    for path in now:
        if whole and path.startswith("tests/test_"):
            out.setdefault(path, whole[0])
    return out


def _git(root: Path, *args: str) -> bytes:
    done = capture_bytes(["git", "-C", str(root), *args])
    if done.returncode != 0:
        said = done.stderr.decode(errors="replace").strip()
        msg = f"git {args[0]} failed: {said}"
        raise RuntimeError(msg)
    return done.stdout


def tree_of(root: Path, ref: str) -> dict[str, str]:
    """Read the python files of a commit that are modules here, and pyproject.toml.

    Args:
        root: The repository.
        ref: The commit.

    Returns:
        Their texts by path.

    """
    where = ["src/nemik", "tools", "checks", "tests", PYPROJECT]
    packed = _git(root, "archive", "--format=tar", ref, "--", *where)
    out: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(packed)) as tar:
        for member in tar:
            if module_of(member.name) or member.name == PYPROJECT:
                held = tar.extractfile(member)
                out[member.name] = held.read().decode() if held is not None else ""
    return out


def owned_at(root: Path, ref: str) -> dict[str, list[str]]:
    """Read which files the BUILD.bazel of a commit gives each test of its own.

    Args:
        root: The repository.
        ref: The commit.

    Returns:
        What `owned` finds.

    """
    files = _git(root, "ls-tree", "-r", "--name-only", ref).decode().splitlines()
    lists = [f for f in files if f.startswith("bazel/") and f.endswith(".bzl")]
    texts = [_git(root, "show", f"{ref}:{path}").decode() for path in lists]
    return owned(_git(root, "show", f"{ref}:BUILD.bazel").decode(), texts, files)


class Options(argparse.Namespace):
    """The parsed command line of tools/affected_tests.py."""

    root: Path
    base: str
    ref: str


def main(argv: list[str] | None = None) -> int:
    """Print the tests that the changes from BASE to REF reach.

    Args:
        argv: The command line.

    Returns:
        0.

    """
    ap = argparse.ArgumentParser(description=(main.__doc__ or "").splitlines()[0])
    ap.add_argument("base")
    ap.add_argument("ref", nargs="?", default="HEAD")
    ap.add_argument("--root", type=Path, default=ROOT)
    args = ap.parse_args(argv, namespace=Options())
    diff = _git(args.root, "diff", "--name-only", "--no-renames", args.base, args.ref)
    old, new = tree_of(args.root, args.base), tree_of(args.root, args.ref)
    del old[PYPROJECT]
    changed, pyproject = diff.decode().splitlines(), new.pop(PYPROJECT)
    own = [owned_at(args.root, ref) for ref in (args.base, args.ref)]
    found = affected(changed, old, new, pyproject, *own)
    if CONFTEST in found:
        sys.stderr.write(
            f"every test: {CONFTEST} is part of each, and {found[CONFTEST]} reaches it\n"
        )
    for path in filter(sets_up_every_run, changed):
        sys.stderr.write(f"every test: {path} sets up each bazel run\n")
    for path, why in sorted(found.items()):
        if path.startswith("tests/test_"):
            name = path.removeprefix("tests/").removesuffix(".py")
            sys.stdout.write(f"{name}\t{why}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
