# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3170: the tests a change reaches are read from the tree.

The two refusals of 2026-12-26 are two of the cases: each was a test that a list made by hand left
out of the run before the gate. A change is followed through other modules, since a test that is not
picked reads as one that the change does not touch.
"""

from pathlib import Path

import pytest
from affected_tests import FormError, affected, owned

ROOT = Path(__file__).resolve().parents[1]
WHOLE = "tests/test_own_network.py"
# the tests that are given all of tests/, which any test's change is to pick
READS_TESTS = [
    "tests/test_mypy_ratchet.py",
    "tests/test_narrow_tests.py",
    "tests/test_no_plain_threading_server.py",
    "tests/test_no_waivers.py",
    "tests/test_order_sensitive_picks.py",
    "tests/test_pages_are_watched.py",
    "tests/test_ruff_ratchet.py",
    "tests/test_test_inputs.py",
]


def test_build_bazel_as_it_stands_is_read() -> None:
    """A form that the tool does not know shows here, and not in the middle of a landing."""
    lists = [
        (ROOT / "bazel" / f"nemik_{name}.bzl").read_text(encoding="utf-8")
        for name in ("src", "tests", "shell")
    ]
    files = [name for text in lists for name in text.split('"') if name.endswith(".py")]
    own = owned((ROOT / "BUILD.bazel").read_text(encoding="utf-8"), lists, files)
    assert sorted(test for test, given in own.items() if WHOLE in given) == READS_TESTS


BUILD = """
SOME = ["tests/test_a.py"]
OTHER = [f"{x}" for x in SOME]
[
    sh_test(
        name = src,
        data = [src, "BUILD.bazel"] + glob(["corpus/**"])
            + (["one.txt"] + SRC if src == "tests/test_a.py" else [])
            + (glob(["src/*.py", "stubs/**"], exclude = ["src/b.py"], allow_empty = True)
               if src in ("tests/test_a.py", "tests/test_b.py") else [])
            + ([f for f in ALL if f not in (src, "x") and not f.startswith("tests/fixtures/")]
               if src == "tests/test_c.py" else [])
            + ([f for f in ALL if f.startswith("tests/test_") and f != src]
               if src == "tests/test_b.py" else [])
            + (["live.txt"] if src not in SOME else []),
    )
    for src in glob(["tests/test_*.py"])
]
sh_test(name = "one", data = ["other.txt"])
"""
LISTS = [
    'SRC = ["src/n.py"]\n',
    'ALL = ["x", "y", "tests/test_b.py", "tests/test_c.py", "tests/fixtures/f"]\n',
]
FILES = [
    "corpus/deep/c.txt",
    "src/a.py",
    "src/b.py",
    "src/in/d.py",
    "stubs/s/t.pyi",
    "tests/test_a.py",
    "tests/test_b.py",
    "tests/test_c.py",
]


def test_the_own_clauses_of_a_test_are_evaluated() -> None:
    """nemik:W3267: each form that BUILD.bazel's data uses, and what every test gets left out."""
    assert owned(BUILD, LISTS, FILES) == {
        "tests/test_a.py": ["one.txt", "src/n.py", "src/a.py", "stubs/s/t.pyi"],
        "tests/test_b.py": ["src/a.py", "stubs/s/t.pyi", "tests/test_c.py", "live.txt"],
        "tests/test_c.py": ["y", "tests/test_b.py", "live.txt"],
    }


@pytest.mark.parametrize(
    ("was", "now"),
    [
        ('["one.txt"] + SRC', '["one.txt"] + UNKNOWN'),
        ('["one.txt"] + SRC', "OTHER"),
        ('["one.txt"] + SRC', "select({})"),
        ('["one.txt"] + SRC', "[f + f for f in SRC]"),
        ("allow_empty = True", "exclude_directories = 0"),
        ('src == "tests/test_a.py"', 'src.endswith("a.py")'),
        ('src == "tests/test_a.py"', 'src == "a" or src == "tests/test_a.py"'),
        ('src == "tests/test_a.py"', 'src > "a"'),
    ],
)
def test_a_form_that_is_not_read_is_refused(was: str, now: str) -> None:
    """A clause that is passed over would be a test that is not picked, and nobody told."""
    assert was in BUILD
    with pytest.raises(FormError):
        owned(BUILD.replace(was, now), LISTS, FILES)


def test_a_second_data_expression_by_src_is_refused() -> None:
    """There is one macro of tests here; which of two is a test's is not known."""
    with pytest.raises(ValueError, match="2 data expressions"):
        owned(BUILD + BUILD, LISTS, FILES)


def test_a_test_is_picked_by_the_data_it_is_given() -> None:
    """The run c1486da8 of 2026-12-28 was red on a test that reads tests/ and names no file of it.

    A file that goes is in the data from before the change, and in no other.
    """
    texts = {f"tests/test_{x}.py": "import pathlib\n" for x in "ab"}
    before = {"tests/test_a.py": ["tests/gone.py"]}
    after = {"tests/test_b.py": ["docs/x.md"]}
    for changed, picked in [("tests/gone.py", "a"), ("docs/x.md", "b")]:
        found = affected([changed], texts, texts, PYPROJECT, before, after)
        assert found == {f"tests/test_{picked}.py": changed}


PYPROJECT = """
[project]
name = "x"
[project.scripts]
x-report = "nemik.report:main"
x-other = "nemik.wake:other"
"""
WAKE = """
LIMIT = 3


def look(rows):
    return rows[:LIMIT]


def other():
    return 1
"""
REPORT = """
from nemik import wake


def lines(rows):
    return wake.look(rows)


def title():
    return "x"


def main():
    print(lines([]))


if __name__ == "__main__":
    main()
"""
PACKAGE = {"src/nemik/wake.py": WAKE, "src/nemik/report.py": REPORT}


def _picked(change: dict[str, str], tests: dict[str, str]) -> dict[str, str]:
    """Pick the tests that some files' new texts reach.

    Returns:
        What `affected` finds, by the test's own name.

    """
    old = {**PACKAGE, **{f"tests/{name}.py": text for name, text in tests.items()}}
    new = {**old, **{path: text for path, text in change.items() if ".py" in path}}
    found = affected(sorted(change), old, new, PYPROJECT)
    return {path.removeprefix("tests/"): why for path, why in found.items()}


LIMIT = {"src/nemik/wake.py": WAKE.replace("LIMIT = 3", "LIMIT = 4")}
OTHER = {"src/nemik/wake.py": WAKE.replace("return 1", "return 2")}


def test_a_change_is_followed_through_a_module_the_test_does_not_import() -> None:
    """The constant changes, wake.look uses it, report.lines uses that; the test knows report only.

    MUTANT: with the change followed inside its own module alone, nothing is picked.
    """
    tests = {
        "test_through": "from nemik.report import lines\n",
        "test_beside": "from nemik.report import title\n",
        "test_away": "from nemik.wake import other\n",
    }
    assert _picked(LIMIT, tests) == {"test_through.py": "src/nemik/wake.py"}
    assert _picked(OTHER, tests) == {"test_away.py": "src/nemik/wake.py"}


@pytest.mark.parametrize(
    ("text", "picked"),
    [
        ("from nemik.wake import look\n", True),
        ("from nemik.wake import look as see\n\nsee([])\n", True),
        ("from nemik import wake\n\nwake.look([])\n", True),
        ("import nemik.wake\n\nnemik.wake.look([])\n", True),
        ('from nemik import wake\n\nPATCH = (wake, "look")\n', True),
        ("from nemik.wake import other\n\nother()\n", False),
        ("def look():\n    pass\n", False),
    ],
)
def test_each_way_to_name_a_changed_function_is_read(
    text: str, *, picked: bool
) -> None:
    """test_alarm_delivery called wake.undelivered. A module used as a value is taken whole."""
    assert bool(_picked(LIMIT, {"test_it": text})) is picked


@pytest.mark.parametrize(
    ("text", "picked"),
    [
        ('RUN = ["x-report"]\n', True),
        ('RUN = ["x-other"]\n', False),
        ('RUN = ["x-report-all"]\n', False),
        ('RUN = ["-m", "nemik.report"]\n', True),
        ('RUN = "from nemik.report import title"\n', True),
        ('"""What nemik.report says."""\n', False),
    ],
)
def test_a_test_that_runs_a_reached_command_is_picked(
    text: str, *, picked: bool
) -> None:
    """The command's entry point is reached through two modules; a started module counts whole."""
    assert bool(_picked(LIMIT, {"test_runs": text})) is picked


def test_a_changed_data_file_is_followed_by_its_name() -> None:
    """test_codon_wall_calibration read codon-baseline.json, itself or through a tool."""
    tests = {
        "test_reads": 'NAME = "codon-baseline.json"\n',
        "test_longer": 'NAME = "my-codon-baseline.json"\n',
        "test_tool": "from census import base\n",
        "census": 'FILE = "codon-baseline.json"\n\n\ndef base():\n    return FILE\n',
    }
    found = _picked({"codon-baseline.json": ""}, tests)
    assert sorted(found) == ["census.py", "test_reads.py", "test_tool.py"]


def test_a_comment_changes_nothing_and_a_loose_statement_the_whole_file() -> None:
    """A statement outside every definition may do anything when the module is imported."""
    tests = {"test_it": "from nemik.wake import other\n"}
    said = {"src/nemik/wake.py": WAKE.replace("return 1", "return 1  # one")}
    assert _picked(said, tests) == {}
    loose = {"src/nemik/wake.py": f"{WAKE}\nprint(LIMIT)\n"}
    assert _picked(loose, tests) == {"test_it.py": "src/nemik/wake.py"}


def test_a_removed_name_and_a_moved_import_are_changes() -> None:
    """The user of a name that is gone, or that now comes from elsewhere, is reached."""
    gone = {"src/nemik/wake.py": WAKE.replace("def other():\n    return 1\n", "")}
    assert _picked(gone, {"test_it": "from nemik.wake import other\n"})
    text = "from nemik.report import {}\n"
    elsewhere = REPORT.replace("import wake", "import wakes as wake")
    moved = {"src/nemik/report.py": elsewhere}
    assert _picked(moved, {"test_it": text.format("lines")})
    assert not _picked(moved, {"test_it": text.format("title")})


@pytest.mark.parametrize(
    ("before", "after"),
    [("size = LIMIT", "size = LIMIT + 1"), ("LIMIT = 3", "LIMIT = 4")],
)
def test_a_changed_class_changes_its_whole_module(before: str, after: str) -> None:
    """nemik:W3184: an object can reach a test that names neither its class nor its maker.

    So the class's module is taken whole, whether its own source changed or a name that it uses.
    """
    path = "src/nemik/held.py"
    held = "LIMIT = 3\n\n\nclass Row:\n    size = LIMIT\n\n\ndef far():\n    return 1\n"
    texts = {
        path: held,
        "tests/test_far.py": "from nemik.held import far\n",
        "tests/test_away.py": "X = 1\n",
    }
    new = {**texts, path: held.replace(before, after)}
    assert affected([path], texts, new, PYPROJECT) == {"tests/test_far.py": path}


def test_a_change_that_reaches_the_conftest_picks_every_test() -> None:
    """Every test runs under conftest.py, whether it names anything or not."""
    tests = {
        "conftest": "from nemik.report import lines\n",
        "test_one": "X = 1\n",
        "test_two": "Y = 2\n",
        "helper": "Z = 3\n",
    }
    found = _picked(LIMIT, tests)
    assert sorted(found) == ["conftest.py", "test_one.py", "test_two.py"]
    assert set(found.values()) == {"src/nemik/wake.py"}
    assert _picked(OTHER, tests) == {}


@pytest.mark.parametrize(
    "path",
    [
        ".bazelignore",
        ".bazelrc",
        ".bazelversion",
        "MODULE.bazel",
        "MODULE.bazel.lock",
        "bazel/nemik_src.bzl",
        "patches/a-rule-set.patch",
        "some/new/rules.bzl",
        "uv.lock",
    ],
)
def test_a_file_that_sets_up_every_run_picks_every_test(path: str) -> None:
    """nemik:W3216: for .bazelrc it picked 158 of 645, the ones that wrote a changed name.

    A file of rules is known by its shape, so one that no list names picks them all too.
    """
    tests = {"test_one": "X = 1\n", "test_two": f'Y = "{path}"\n', "helper": "Z = 3\n"}
    found = _picked({path: ""}, tests)
    assert found == {"test_one.py": path, "test_two.py": path}


@pytest.mark.parametrize(
    "path", ["docs/uv.lock", "bazel/nemik_tests.bzl", "BUILD.bazel", "docs/a.patch"]
)
def test_a_file_that_does_not_picks_the_tests_that_name_it(path: str) -> None:
    """The list of the tests grows with each new one, and a line of it changes no other."""
    name = path.rpartition("/")[2]
    tests = {"test_one": "X = 1\n", "test_two": f'Y = "{name}"\n'}
    assert _picked({path: ""}, tests) == {"test_two.py": path}


@pytest.mark.parametrize(
    "call",
    [
        "importlib.import_module(name)",
        "importlib.util.spec_from_file_location(name, name)",
        "runpy.run_path(name)",
    ],
)
def test_a_module_loaded_by_a_computed_name_may_be_the_changed_one(call: str) -> None:
    """The name cannot be read, so any changed name reaches it; with none changed, nothing does."""
    text = f"import importlib\nimport runpy\n\n\ndef go(name):\n    {call}\n"
    assert list(_picked(OTHER, {"test_loads": text})) == ["test_loads.py"]
    assert _picked({"notes.md": ""}, {"test_loads": text}) == {}


def test_a_changed_test_a_helper_and_a_tool_are_followed() -> None:
    """A changed test is picked; a helper passes the change on; a tool also by its file name."""
    tests = {
        "test_own": "X = 1\n",
        "helper": "from nemik.wake import look\n\n\ndef see():\n    return look([])\n",
        "test_uses": "from helper import see\n",
        "test_alone": "X = 2\n",
    }
    found = _picked({**LIMIT, "tests/test_own.py": "X = 3\n"}, tests)
    assert sorted(found) == ["helper.py", "test_own.py", "test_uses.py"]
    tool = {"tools/gauge.py": "def read():\n    return 1\n"}
    names = {"test_names": 'TOOL = "gauge.py"\n', "test_none": "X = 2\n"}
    assert sorted(_picked(tool, names)) == ["test_names.py"]
