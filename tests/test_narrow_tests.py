# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2208: which tests are given their imports alone, by rule, and what each is given.

Whether bazel then leaves a target cached is seen in bazel and not here.
"""

import json
from pathlib import Path

import pytest
from mikemol.procrun.proc import capture
from narrow_tests import (
    CONES_FILE,
    REFUSED,
    UNJUDGED,
    WHOLE,
    WIDE_FILE,
    Tree,
    able,
    main,
    problems,
    read_wide,
    reasons,
    renamed,
)

from nemik.tomlview import table, tables


def test_a_rename_is_read_whole_whatever_the_name(tmp_path: Path) -> None:
    r"""nemik:W3387: git quotes a name with a tab or an accent, and \t parts its fields.

    MUTANT: the lines of --name-status without -z give the quoted names, or too many fields.
    """
    root = _tree(tmp_path, test_a=PLAIN, test_b=f"{PLAIN}\n\nMORE = 1\n")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    base = _git(root, "rev-parse", "HEAD")
    assert renamed(root, base) == {}
    _git(root, "mv", "tests/test_a.py", "tests/test_\ta.py")
    _git(root, "mv", "tests/test_b.py", "tests/test_é.py")
    want = {"tests/test_a.py": "tests/test_\ta.py"}
    want["tests/test_b.py"] = "tests/test_é.py"
    assert renamed(root, base) == want


def _git(root: Path, *args: str) -> str:
    """Run git in a repository of the test's own.

    Returns:
        What it printed.

    """
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    done = capture(["git", "-C", str(root), *ident, *args])
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _listed(tmp_path: Path) -> tuple[Path, str]:
    """Commit a repository whose one test is listed as wide.

    Returns:
        Its root and the commit.

    """
    root = _tree(tmp_path, test_top=PLAIN)
    wide = f'{{"tests/test_top.py": "{WHOLE}"}}'
    (root / WIDE_FILE).write_text(wide, encoding="utf-8")
    assert main(["--root", str(root), "--write"]) == 0
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "base")
    return root, _git(root, "rev-parse", "HEAD")


def test_a_listed_test_that_the_rules_come_to_refuse_still_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The host's case: the count may not fall by a change that narrows nothing.

    MUTANT: with `escaped` finding nothing, a list without the test passes.
    """
    root, base = _listed(tmp_path)
    argv = ["--root", str(root), "--since", base]
    top = root / "tests" / "test_top.py"
    top.write_text(f"HERE = __file__\n{PLAIN}", encoding="utf-8")
    assert main(argv) == 1
    assert f"{WIDE_FILE} is stale" in capsys.readouterr().out
    assert main([*argv, "--write"]) == 0
    [said] = read_wide(root).values()
    assert said.startswith(REFUSED)
    assert said.endswith(": uses __file__")
    (root / WIDE_FILE).write_text("{}", encoding="utf-8")
    assert main([*argv, "--write"]) == 1
    assert "tests/test_top.py: left wide-tests.json" in capsys.readouterr().out


def test_what_is_said_of_a_refused_test_stands_until_the_rule_does_not(
    tmp_path: Path,
) -> None:
    """An edit that leaves the cause rewrites nothing; without the cause it may be narrow again."""
    root, base = _listed(tmp_path)
    argv = ["--root", str(root), "--since", base, "--write"]
    top = root / "tests" / "test_top.py"
    top.write_text(f"HERE = __file__\n{PLAIN}", encoding="utf-8")
    assert main(argv) == 0
    before = read_wide(root)
    top.write_text(f"HERE = __file__\nMORE = 1\n{PLAIN}", encoding="utf-8")
    assert main(argv) == 0
    assert read_wide(root) == before
    top.write_text(PLAIN, encoding="utf-8")
    assert main(argv) == 0
    assert read_wide(root) == {"tests/test_top.py": WHOLE}


def test_a_renamed_test_keeps_its_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The host's second case: renamed and refused, it may not leave as if it were deleted.

    MUTANT: with `renamed` finding nothing, the list without it passes.
    """
    root, base = _listed(tmp_path)
    argv = ["--root", str(root), "--since", base]
    _git(root, "mv", "tests/test_top.py", "tests/test_moved.py")
    moved = root / "tests" / "test_moved.py"
    moved.write_text(f"{PLAIN}\n\nHERE = __file__\n", encoding="utf-8")
    listed = (root / WIDE_FILE).read_text(encoding="utf-8")
    (root / WIDE_FILE).write_text("{}", encoding="utf-8")
    assert main([*argv, "--write"]) == 1
    assert "tests/test_moved.py: left wide-tests.json" in capsys.readouterr().out
    (root / WIDE_FILE).write_text(listed, encoding="utf-8")
    assert main([*argv, "--write"]) == 0
    [(name, said)] = read_wide(root).items()
    assert name == "tests/test_moved.py"
    assert said.startswith(REFUSED)
    moved.write_text(PLAIN, encoding="utf-8")
    (root / WIDE_FILE).write_text("{}", encoding="utf-8")
    assert main([*argv, "--write"]) == 0
    assert "tests/test_moved.py" in (root / CONES_FILE).read_text(encoding="utf-8")


def test_a_test_leaves_the_list_narrowed_or_deleted(tmp_path: Path) -> None:
    """Either way no target takes the whole package for it any more."""
    root, base = _listed(tmp_path)
    argv = ["--root", str(root), "--since", base]
    (root / WIDE_FILE).write_text("{}", encoding="utf-8")
    assert main([*argv, "--write"]) == 0
    assert "tests/test_top.py" in (root / CONES_FILE).read_text(encoding="utf-8")
    (root / "tests" / "test_top.py").unlink()
    assert main([*argv, "--write"]) == 0


def test_a_commit_without_the_list_held_nothing_and_an_unknown_one_is_not_judged(
    tmp_path: Path,
) -> None:
    """The landing that brings the list has nothing to compare with."""
    root, _ = _listed(tmp_path)
    _git(root, "rm", "-q", "--cached", WIDE_FILE)
    _git(root, "commit", "-q", "-m", "without")
    without = _git(root, "rev-parse", "HEAD")
    assert main(["--root", str(root), "--since", without]) == 0
    assert main(["--root", str(root), "--since", "0" * 40]) == UNJUDGED


def test_the_gate_compares_the_list_with_heads() -> None:
    """Taking the step out of tools/gate_staged.sh, or its refusal, fails here."""
    text = (ROOT / "tools" / "gate_staged.sh").read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    step = (
        "if ! out=$(.venv/bin/python3 tools/narrow_tests.py "
        '--root "$wt" --since "$head_sha" 2>&1); then'
    )
    assert lines.count(step) == 1
    assert "exit 1" in lines[lines.index(step) : lines.index(step) + 4]


ROOT = Path(__file__).resolve().parents[1]
BORN_AT = 157
PLAIN = "from nemik.top import top\n\n\ndef test_top() -> None:\n    assert top()\n"
PACKAGE = {
    "__init__.py": '"""The package."""\n',
    "low.py": "LOW = 1\n",
    "kind.py": "KIND = 1\n",
    "top.py": "from nemik._typing import TYPE_CHECKING\nfrom nemik.low import LOW\n\n"
    "if TYPE_CHECKING:\n    from nemik.kind import KIND\n\n\n"
    "def top() -> int:\n    return LOW\n",
    "_typing.py": "TYPE_CHECKING = False\n",
    "data.py": '"""sys.executable"""\n\nHERE = __file__\n',
    "over.py": "from nemik import data\n\nHELD = data\n",
    "sub/__init__.py": "",
    "sub/deep.py": "from nemik.low import LOW\n\nDEEP = LOW\n",
}
BUILD = 'env = {\n    "NEMIK_OPA": "$(rootpath x)",\n}\nx = ["tests/test_named.py"]\n'


def _tree(root: Path, **tests: str) -> Path:
    """Write a small repository: a package, a build file, a helper and the tests given.

    Returns:
        Its root.

    """
    for name, text in PACKAGE.items():
        path = root / "src" / "nemik" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for name in ("tests", "tools", "bazel"):
        (root / name).mkdir()
    (root / "tools" / "helper.py").write_text("", encoding="utf-8")
    (root / "BUILD.bazel").write_text(BUILD, encoding="utf-8")
    (root / WIDE_FILE).write_text("{}", encoding="utf-8")
    for name, text in tests.items():
        (root / "tests" / f"{name}.py").write_text(text, encoding="utf-8")
    return root


def test_a_test_is_given_what_its_imports_reach_and_no_more(tmp_path: Path) -> None:
    """Each package's __init__ with it, and not what is imported for its types alone."""
    deep = "from nemik.sub.deep import DEEP\n\nD = DEEP\n"
    found = able(Tree(_tree(tmp_path, test_top=PLAIN, test_deep=deep)))
    names = ["__init__.py", "_typing.py", "low.py", "top.py"]
    assert found["tests/test_top.py"] == [f"src/nemik/{name}" for name in names]
    names = ["__init__.py", "low.py", "sub/__init__.py", "sub/deep.py"]
    assert found["tests/test_deep.py"] == [f"src/nemik/{name}" for name in names]


@pytest.mark.parametrize(
    ("more", "why"),
    [
        ("import helper\n", "imports helper"),
        ("import subprocess\n", "imports subprocess"),
        ("from importlib import resources\n", "imports importlib"),
        ("HERE = __file__\n", "uses __file__"),
        ("import sys\n\nPYTHON = sys.executable\n", "uses sys.executable"),
        ('OPA = "NEMIK_OPA"\n', "names NEMIK_OPA"),
        ('AT = "nemik.sub.deep.DEEP"\n', ""),
        ('AT = "nemik.sub.deep"\n', "names nemik.sub.deep, which it does not import"),
        ('M = __import__("os")\n', "imports by a computed name"),
        ("from nemik import over\n", "nemik.data uses __file__"),
        ('CACHE = "NEMIK_CACHE_DIR"\n', ""),
    ],
)
def test_a_test_that_takes_more_is_refused_by_what_it_takes(
    tmp_path: Path, more: str, why: str
) -> None:
    """Each is a rule; a word in a docstring, or a name that no target gives, is none of them."""
    root = _tree(tmp_path, test_top=more + PLAIN)
    assert list(reasons(Tree(root), "tests/test_top.py")) == ([why] if why else [])


def test_a_test_of_its_own_clause_or_without_nemik_is_refused(tmp_path: Path) -> None:
    """BUILD.bazel gives the first files of its own; the second gains nothing."""
    root = _tree(tmp_path, test_named=PLAIN, test_bare="A = 1\n")
    tree = Tree(root)
    assert list(reasons(tree, "tests/test_named.py")) == ["BUILD.bazel names it"]
    assert list(reasons(tree, "tests/test_bare.py")) == ["imports nothing of nemik"]


def test_a_new_import_makes_the_list_stale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is compared with the source, and a rewrite settles it."""
    root = _tree(tmp_path, test_top=PLAIN)
    argv = ["--root", str(root)]
    assert main([*argv, "--write"]) == 0
    assert main(argv) == 0
    low = root / "src" / "nemik" / "low.py"
    low.write_text("from nemik import sub\n\nLOW = sub\n", encoding="utf-8")
    assert main(argv) == 1
    assert "narrow_tests.py --write" in capsys.readouterr().out
    assert main([*argv, "--write"]) == 0
    assert "sub/__init__.py" in (root / CONES_FILE).read_text(encoding="utf-8")


def test_a_test_not_listed_as_wide_is_narrow(tmp_path: Path) -> None:
    """So a new test starts narrow; one that is listed and is not there is named."""
    root = _tree(tmp_path, test_top=PLAIN, test_new=PLAIN)
    wide = {"tests/test_top.py": WHOLE, "tests/test_gone.py": WHOLE}
    (root / WIDE_FILE).write_text(json.dumps(wide), encoding="utf-8")
    assert main(["--root", str(root), "--write"]) == 1
    held = (root / CONES_FILE).read_text(encoding="utf-8")
    assert "tests/test_new.py" in held
    assert "tests/test_top.py" not in held
    [said] = problems(root)
    assert said.startswith(f"{WIDE_FILE} lists tests/test_gone.py")


def test_the_recorded_files_are_the_sources() -> None:
    """bazel/narrow_tests.bzl is what the tool writes, and wide-tests.json lists what it may."""
    assert problems(ROOT) == []


def _rows(name: str, key: str, column: str) -> list[dict[str, object]]:
    """Read the rows of a declaration file that name wide-tests.json.

    Returns:
        The rows of the list under `key` whose `column` is that file.

    """
    parsed: object = json.loads((ROOT / name).read_text(encoding="utf-8"))
    rows = tables(table(parsed).get(key))
    return [row for row in rows if row.get(column) == WIDE_FILE]


def test_the_wide_tests_are_a_ratchet_declared_only_at_its_birth() -> None:
    """A second declaration would be a rise, and the count is held to the first."""
    registered = _rows("ratchets.json", "ratchets", "path")
    assert [row.get("kind") for row in registered] == ["baseline"]
    [born] = _rows("rebaselines.json", "rebaselines", "ratchet")
    assert (born.get("old"), born.get("new")) == (0, BORN_AT)
    assert len(read_wide(ROOT)) <= BORN_AT
