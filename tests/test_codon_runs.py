# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: codon-runs.json says which public functions the pinned Codon refuses.

These tests need no compiler: they hold how a call is written, what the file may say, how it is
counted, and that an entry leaves it only by compiling. The compiler's part is one program a
module, //:codon_runs_<module>.
"""

import ast
from pathlib import Path

import pytest
from codon_runs import (
    NUMS,
    SCALARS,
    UNJUDGED,
    Counts,
    Plan,
    Runs,
    UnwritableError,
    accepted_calls,
    arguments,
    counts,
    escaped,
    main,
    off_baseline,
    plan,
    program,
    read_runs,
    unknown,
)
from mikemol.procrun.proc import capture

ROOT = Path(__file__).resolve().parents[1]
GATE = ROOT / "tools" / "gate_staged.sh"
OWED: Runs = {"m": {"bad": "an error"}}
PLAN = Plan(
    {"m": {"good": "1", "bad": '"a"'}, "n": {"only": ""}},
    {"m": {"far": "Tree"}, "n": {}},
)
LISTED = '{"held": {"owed": "an error"}}'
CALLABLE = "def owed(a: str) -> str:\n    return a\n"
UNWRITABLE = "def owed(a: object) -> object:\n    return a\n"


def _function(text: str) -> ast.FunctionDef:
    node = ast.parse(text).body[0]
    assert isinstance(node, ast.FunctionDef)
    return node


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
    signature: str, words: str
) -> None:
    """The literal follows the annotation; a default is left to the function."""
    assert arguments(_function(f"def f({signature}): ..."), SCALARS) == words


@pytest.mark.parametrize(
    "text",
    [
        "def f(a: Tree): ...",
        "def f(a: list[object]): ...",
        "def f(a: str | None): ...",
        "def f(a): ...",
        "def f[T](a: str): ...",
    ],
)
def test_a_call_nobody_can_write_is_said_and_not_guessed(text: str) -> None:
    """One parameter with no literal makes the function unmeasured, never accepted."""
    with pytest.raises(UnwritableError):
        arguments(_function(text), SCALARS)


def test_a_module_with_a_codon_side_is_given_its_own_integers() -> None:
    """num.codon takes Num: a plain 1 is refused there, and the refusal was the probe's own."""
    words = arguments(_function("def f(a: int): ..."), NUMS)
    assert words == "Num(1)"
    assert "from nemik.num import Num" in program("num", {"f": words}).splitlines()


def test_a_program_calls_every_function_and_only_when_asked() -> None:
    """The calls sit under a test of the word count, so that nothing runs if the program does."""
    lines = program("core.text", {"b": "1", "a": '"x"'}).splitlines()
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
    assert capsys.readouterr().out == "accepted 0, refused 0, unmeasured 1\n"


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
