# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: codon-runs.json says which public functions the pinned Codon refuses.

These tests need no compiler: they hold how a call is written, what the file may say, how it is
counted, and that an entry leaves it only by compiling. The compiler's part is one program a
module, //:codon_runs_<module>.
"""

import ast
import json
from pathlib import Path

import pytest
from codon_runs import (
    RUNS_FILE,
    UNJUDGED,
    Counts,
    Plan,
    Runs,
    accepted_calls,
    counts,
    escaped,
    main,
    off_baseline,
    plan,
    program,
    read_runs,
    unknown,
)
from codon_values import Package, UnwritableError, Writer
from mikemol.procrun.proc import capture

from nemik.tomlview import table, tables

ROOT = Path(__file__).resolve().parents[1]
BORN_AT = 65


def _rows(name: str, key: str, column: str) -> list[dict[str, object]]:
    """Read the rows of a declaration file that name codon-runs.json.

    Returns:
        The rows of the list under `key` whose `column` is that file.

    """
    parsed: object = json.loads((ROOT / name).read_text(encoding="utf-8"))
    rows = tables(table(parsed).get(key))
    return [row for row in rows if row.get(column) == RUNS_FILE]


def test_the_file_is_a_ratchet_declared_only_at_its_birth() -> None:
    """nemik:W3179: a second declaration would be a rise, and the count is held to the first."""
    registered = _rows("ratchets.json", "ratchets", "path")
    assert [row.get("kind") for row in registered] == ["baseline"]
    [born] = _rows("rebaselines.json", "rebaselines", "ratchet")
    assert (born.get("old"), born.get("new")) == (0, BORN_AT)
    assert sum(len(refused) for refused in read_runs(ROOT).values()) <= BORN_AT


GATE = ROOT / "tools" / "gate_staged.sh"
OWED: Runs = {"m": {"bad": "an error"}}
PLAN = Plan(
    {"m": {"good": "1", "bad": '"a"'}, "n": {"only": ""}},
    {"m": {"far": "Tree"}, "n": {}},
    {},
)
LISTED = '{"held": {"owed": "an error"}}'
CALLABLE = "def owed(a: str) -> str:\n    return a\n"
UNWRITABLE = "def owed(a: object) -> object:\n    return a\n"
# nemik's own types: m uses what low defines, and mid only hands it on
TYPES = {
    "low.py": "from typing import NamedTuple\n\n"
    "Pair = tuple[str, int]\ntype Pairs = list[Pair]\n\n\n"
    "class Row:\n    def __init__(self, a: Pair, *, b: int = 2) -> None: ...\n\n\n"
    "class Cell(NamedTuple):\n    at: int\n    row: Row\n    note: str = ''\n\n\n"
    "class Loop:\n    def __init__(self, inner: Loop) -> None: ...\n\n\n"
    "class Bare:\n    a: int\n\n\n"
    "Choice = int | str\nChoices = list[Choice]\n\n\n"
    "class Chosen:\n    def __init__(self, a: Choice) -> None: ...\n",
    "mid.py": "from nemik.low import Cell as Square\n",
    "num.codon": "",
    "num.py": "class Rat:\n    def __init__(self, over: int) -> None: ...\n",
    "m.py": "from nemik.low import Bare, Choice, Choices, Chosen, Loop\n"
    "from nemik.low import Pair, Pairs, Row\n"
    "from nemik.num import Rat\nfrom nemik._typing import TYPE_CHECKING\n\n"
    "if TYPE_CHECKING:\n    from nemik.mid import Square\n",
}


def _writer(root: Path) -> Writer:
    """Write the package of TYPES and give a writer of values over it.

    Returns:
        The writer.

    """
    base = root / "nemik"
    base.mkdir()
    for name, text in TYPES.items():
        (base / name).write_text(text, encoding="utf-8")
    return Writer(Package(root))


def _function(text: str) -> ast.FunctionDef:
    node = ast.parse(text).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


def _answer(writer: Writer, signature: str) -> str:
    """Ask for the arguments of a function of m's.

    Returns:
        The arguments, or `no value of` the type that has none, or `no end` for a type that is
        followed into itself: an answer to assert on, whichever it is.

    """
    try:
        return writer.arguments(_function(f"def f({signature}): ..."), "m")
    except UnwritableError as why:
        return f"no value of {why}"
    except RecursionError:
        return "no end"


@pytest.mark.parametrize(
    ("kind", "words"),
    [
        ("Pair", '("a", 1,)'),
        ("Pairs", '[("a", 1,)]'),
        ("Row", 'low_Row(("a", 1,))'),
        ("Square", 'low_Cell(1, low_Row(("a", 1,)))'),
        ("dict[str, Row]", '{"a": low_Row(("a", 1,))}'),
        ("Rat", "num_Rat(Num(1))"),
        ("'Row'", 'low_Row(("a", 1,))'),
        ("str | None", '"a"'),
        ("None | str", "None"),
        ("Choice", "1"),
        ("list[Chosen]", "[low_Chosen(1)]"),
    ],
)
def test_a_type_of_nemiks_own_is_followed_to_what_it_is(
    tmp_path: Path, kind: str, words: str
) -> None:
    """nemik:W3241: an alias, a class by its constructor and a NamedTuple by its fields.

    Through an import that renames it and one that is there for the types alone; an integer of
    nemik.num's is its own. Of a union it is the first member, for a parameter of a class that is
    itself in a list too, and never for what the list holds.
    """
    assert _answer(_writer(tmp_path), f"a: {kind}") == words


def test_a_program_imports_the_classes_its_own_calls_build(tmp_path: Path) -> None:
    """nemik:W3241: by a name that says their module, and none that another module's calls build."""
    writer = _writer(tmp_path)
    words = _answer(writer, "a: Rat, b: Row")
    assert _answer(writer, "a: Square") == 'low_Cell(1, low_Row(("a", 1,)))'
    assert sorted(writer.imports) == ["low_Cell", "low_Row", "num_Rat"]
    assert program("m", {"f": words}, writer.imports).splitlines()[2:6] == [
        "from nemik.m import f",
        "from nemik.num import Num",
        "from nemik.low import Row as low_Row",
        "from nemik.num import Rat as num_Rat",
    ]


@pytest.mark.parametrize("kind", ["Loop", "Bare", "Missing", "bytes"])
def test_a_class_that_cannot_be_built_is_said(tmp_path: Path, kind: str) -> None:
    """One that holds itself, one that does not say what it is built from, and one not nemik's."""
    answer = _answer(_writer(tmp_path), f"a: list[{kind}]")
    assert answer == f"no value of {kind}"


@pytest.mark.parametrize("held", ["list[int | str]", "Choices", "dict[str, Choice]"])
def test_a_union_in_a_container_is_unmeasured(tmp_path: Path, held: str) -> None:
    """nemik:W3241: Codon reads [1] as a list of int, and refuses it for a list of int | str.

    That is the literal's fault, so such a function is not counted as one nemik owes.
    """
    assert _answer(_writer(tmp_path), f"a: {held}") == "no value of int | str"


@pytest.mark.parametrize(
    ("signature", "words"),
    [
        ("a: str, b: int", '"a", 1'),
        ("a: list[str]", '["a"]'),
        ("a: dict[str, set[int]]", '{"a": {1}}'),
        ("a: tuple[str, float]", '("a", 1.0,)'),
        ("a: Path, b: bool = True", 'Path("x")'),
        ("a: int, *, b: str, c: int = 2", '1, b="a"'),
        ("", ""),
    ],
)
def test_a_call_gives_each_parameter_that_has_no_default(
    tmp_path: Path, signature: str, words: str
) -> None:
    """The literal follows the annotation; a default is left to the function."""
    function = _function(f"def f({signature}): ...")
    assert _writer(tmp_path).arguments(function, "m") == words


@pytest.mark.parametrize(
    "text",
    [
        "def f(a: Tree): ...",
        "def f(a: list[object]): ...",
        "def f(a: object | str): ...",
        "def f(a): ...",
        "def f[T](a: str): ...",
    ],
)
def test_a_call_nobody_can_write_is_said_and_not_guessed(
    tmp_path: Path, text: str
) -> None:
    """One parameter with no value makes the function unmeasured, never accepted."""
    writer = _writer(tmp_path)
    with pytest.raises(UnwritableError):
        writer.arguments(_function(text), "m")


def test_a_module_with_a_codon_side_is_given_its_own_integers(tmp_path: Path) -> None:
    """num.codon takes Num: a plain 1 is refused there, and the refusal was the probe's own."""
    words = _writer(tmp_path).arguments(_function("def f(a: int): ..."), "num")
    assert words == "Num(1)"
    lines = program("num", {"f": words}, {}).splitlines()
    assert "from nemik.num import Num" in lines


def test_a_program_calls_every_function_and_only_when_asked() -> None:
    """The calls sit under a test of the word count, so that nothing runs if the program does."""
    lines = program("core.text", {"b": "1", "a": '"x"'}, {}).splitlines()
    assert lines[2:4] == [
        "from nemik.core.text import a",
        "from nemik.core.text import b",
    ]
    assert lines[4].startswith("if len(sys.argv) > ")
    assert lines[5:] == ['    a("x")', "    b(1)"]


def test_the_counts_put_every_function_in_one_place() -> None:
    """An unmeasured function is its own count, and a listed one is refused whichever it is."""
    assert counts(PLAN, OWED) == Counts(accepted=2, refused=1, unmeasured=1)
    assert accepted_calls(PLAN, OWED, "m") == {"good": "1"}
    both: Runs = {"m": {"bad": "an error", "far": "an error"}}
    assert counts(PLAN, both) == Counts(accepted=2, refused=2, unmeasured=0)


def test_an_entry_that_names_no_function_is_said() -> None:
    """A function that is gone cannot be owed; one that cannot be called still can."""
    runs: Runs = {"m": {"bad": "x", "far": "x", "gone": "x"}, "old": {"f": "x"}}
    assert unknown(PLAN, runs) == ["m.gone", "old.f"]


def test_only_a_function_that_cannot_be_called_escapes() -> None:
    """One that can is compiled by its module's target, so its entry may go."""
    old: Runs = {"m": {"bad": "x", "far": "y", "gone": "z"}, "old": {"f": "x"}}
    assert escaped(old, {}, PLAN) == {"m": {"far": "y"}}
    assert escaped(old, {"m": {"far": "y"}}, PLAN) == {}


def _git(repo: Path, *args: str) -> str:
    """Run git in `repo` as a fixed author and fail the test on an error.

    Returns:
        git's standard output.

    """
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    done = capture(["git", "-C", str(repo), *ident, *args])
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _write(repo: Path, held: str, listed: str) -> None:
    (repo / "src" / "nemik").mkdir(parents=True, exist_ok=True)
    (repo / "src" / "nemik" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "src" / "nemik" / "held.py").write_text(held, encoding="utf-8")
    (repo / "codon-baseline.json").write_text("{}", encoding="utf-8")
    (repo / "codon-runs.json").write_text(listed, encoding="utf-8")


def _commit(repo: Path, held: str, listed: str) -> str:
    """Commit a package of one module and its codon-runs.json.

    Returns:
        The commit.

    """
    _git(repo, "init", "-q")
    _write(repo, held, listed)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    return _git(repo, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    ("held", "listed", "status"),
    [
        (UNWRITABLE, "{}", 1),
        (UNWRITABLE, LISTED, 0),
        (CALLABLE, "{}", 0),
        ("LIMIT = 1\n", "{}", 0),
        ("LIMIT = 1\n", LISTED, 1),
    ],
)
def test_a_refused_function_leaves_the_file_only_by_compiling(
    tmp_path: Path,
    held: str,
    listed: str,
    status: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The planted case: its parameter becomes one no call can be written for, and it is dropped.

    MUTANT: with `escaped` finding nothing, the first case passes.
    """
    base = _commit(tmp_path, CALLABLE, LISTED)
    _write(tmp_path, held, listed)
    assert main(["--root", str(tmp_path), "--since", base]) == status
    assert ("held.owed: " in capsys.readouterr().out) is (status == 1)


def test_a_new_function_nobody_can_call_is_counted_and_not_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Unmeasured from its birth: it never was in the file, so nothing escaped."""
    base = _commit(tmp_path, "LIMIT = 1\n", "{}")
    _write(tmp_path, UNWRITABLE, "{}")
    assert main(["--root", str(tmp_path), "--since", base]) == 0
    assert capsys.readouterr().out.endswith(", 0 refused, 1 unmeasured\n")


def test_the_counts_say_whether_anything_was_compiled(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W3361: only a run with the compiler may say that a function is accepted.

    MUTANT: one wording for both, as when "accepted 515" of a count was read as a compile.
    """
    _write(tmp_path, CALLABLE, "{}")
    assert main(["--root", str(tmp_path)]) == 0
    counted = capsys.readouterr().out
    assert counted.startswith("NOTHING COMPILED: 1 ")
    assert "accepted" not in counted
    codon = tmp_path / "codon"
    codon.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    codon.chmod(0o755)
    assert main(["--root", str(tmp_path), "--write", str(codon)]) == 0
    assert capsys.readouterr().out.startswith("compiled: 1 functions accepted,")


def test_a_commit_without_the_file_held_nothing_and_an_unknown_one_is_not_judged(
    tmp_path: Path,
) -> None:
    """The first landing has nothing to compare with; a sha git does not know is no pass."""
    base = _commit(tmp_path, CALLABLE, "{}")
    _git(tmp_path, "rm", "-q", "--cached", "codon-runs.json")
    _git(tmp_path, "commit", "-q", "-m", "without")
    without = _git(tmp_path, "rev-parse", "HEAD")
    assert without != base
    assert main(["--root", str(tmp_path), "--since", without]) == 0
    assert main(["--root", str(tmp_path), "--since", "0" * 40]) == UNJUDGED


def test_a_rewrite_keeps_what_it_can_no_longer_measure(tmp_path: Path) -> None:
    """--write probes what can be called, and carries over the entry that it cannot probe."""
    _write(tmp_path, UNWRITABLE, LISTED)
    codon = tmp_path / "codon"
    codon.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    codon.chmod(0o755)
    argv = ["--root", str(tmp_path), "--write", str(codon)]
    assert main(argv) == 0
    assert read_runs(tmp_path) == {"held": {"owed": "an error"}}
    _write(tmp_path, CALLABLE, LISTED)
    assert main(argv) == 0
    assert read_runs(tmp_path) == {}


def test_a_rewrite_compiles_over_the_modules_own_files(tmp_path: Path) -> None:
    """nemik:W3241: --write stages what the module's target is given: its cone, and no more.

    The compiler here refuses a tree that lacks what held imports, or has what it does not.
    """
    _write(tmp_path, f"from nemik.used import LIMIT\n\n\n{CALLABLE}", "{}")
    for name in ("used.py", "other.py"):
        file = tmp_path / "src" / "nemik" / name
        file.write_text("LIMIT = 1\n", encoding="utf-8")
    codon = tmp_path / "codon"
    lines = ["#!/bin/sh", "test -f nemik/used.py || echo 'x: error: lacks one' >&2"]
    lines += ["test ! -f nemik/other.py || echo 'x: error: one too many' >&2"]
    lines += ["test -f nemik/used.py && test ! -f nemik/other.py"]
    codon.write_text("\n".join(lines) + "\n", encoding="utf-8")
    codon.chmod(0o755)
    assert main(["--root", str(tmp_path), "--write", str(codon)]) == 0
    assert read_runs(tmp_path) == {}


def test_the_gate_compares_the_file_with_heads() -> None:
    """Taking the step out of tools/gate_staged.sh, or its refusal, fails here."""
    lines = [line.strip() for line in GATE.read_text(encoding="utf-8").splitlines()]
    step = (
        "if ! out=$(.venv/bin/python3 tools/codon_runs.py "
        '--root "$wt" --since "$head_sha" 2>&1); then'
    )
    assert lines.count(step) == 1
    assert "exit 1" in lines[lines.index(step) : lines.index(step) + 4]


def test_the_recorded_file_names_functions_that_are_there() -> None:
    """Every listed function is a public one of a module that Codon imports."""
    planned = plan(ROOT / "src", off_baseline(ROOT))
    runs = read_runs(ROOT)
    assert unknown(planned, runs) == []
    assert min(counts(planned, runs)) > 0
