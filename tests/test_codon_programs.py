# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: each module's compile target is given its own files and its own program only.

Bazel reruns a target when an input's bytes change, so what these tests hold is which bytes change:
a program's when its own module's calls do, a cone's when an import does. No compiler is run here.
"""

from pathlib import Path

import pytest
from codon_compile import main as compile_one
from codon_cones import cones
from codon_programs import CONES_FILE, accepted, main, render

ROOT = Path(__file__).resolve().parents[1]
LOW = "def low(a: str) -> str:\n    return a\n"
PACKAGE = {
    "__init__.py": '"""The package."""\n',
    "low.py": LOW,
    "num.py": "def num(a: str) -> str:\n    return a\n",
    "num.codon": "def num(a: str) -> str:\n    return a\n",
    "mid.py": "from nemik.low import low\nfrom nemik.num import num\n\n\n"
    "def mid(a: str) -> str:\n    return low(num(a))\n",
    "top.py": "from nemik import mid\n\n\ndef top(a: str) -> str:\n    return mid.mid(a)\n",
    "bare.py": "LIMIT = 3\n",
}


def _tree(root: Path) -> Path:
    """Write a small package with nothing refused.

    Returns:
        The root that holds it.

    """
    base = root / "src" / "nemik"
    base.mkdir(parents=True)
    (root / "bazel").mkdir()
    for name, text in PACKAGE.items():
        (base / name).write_text(text, encoding="utf-8")
    for name in ("codon-baseline.json", "codon-runs.json"):
        (root / name).write_text("{}", encoding="utf-8")
    return root


def _programs(root: Path, where: str) -> dict[str, str]:
    """Write the programs of a tree.

    Returns:
        Their texts, by file name.

    """
    out = root / where
    assert main(["--root", str(root), "--programs", str(out)]) == 0
    return {path.name: path.read_text(encoding="utf-8") for path in out.iterdir()}


def test_a_cone_is_what_the_module_imports_and_no_more(tmp_path: Path) -> None:
    """Transitive, through both import forms, with the .codon file that stands in for a module."""
    tree = _tree(tmp_path)
    names = list(accepted(tree))
    assert names == ["low", "mid", "num", "top"]
    found = cones(tree, names)
    own = ["src/nemik/__init__.py", "src/nemik/low.py"]
    assert found["low"] == own
    num = ["src/nemik/num.codon", "src/nemik/num.py"]
    assert found["mid"] == [*own, "src/nemik/mid.py", *num]
    assert found["top"] == [*own, "src/nemik/mid.py", *num, "src/nemik/top.py"]


def test_a_cone_holds_what_is_imported_for_its_types_alone(tmp_path: Path) -> None:
    """nemik:W3200: Codon reads the guard's body, and failed on nemik.cards, which was not staged.

    What the guarded module itself imports comes with it.
    """
    tree = _tree(tmp_path)
    base = tree / "src" / "nemik"
    guard = "from nemik._typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n"
    guard += "    from collections.abc import Callable\n    from nemik.mid import mid\n"
    (base / "bare.py").write_text(f"{guard}\nLIMIT = 3\n", encoding="utf-8")
    (base / "_typing.py").write_text("TYPE_CHECKING = False\n", encoding="utf-8")
    names = ["__init__.py", "_typing.py", "bare.py", "low.py", "mid.py"]
    names += ["num.codon", "num.py"]
    assert cones(tree, ["bare"])["bare"] == [f"src/nemik/{name}" for name in names]


def test_another_modules_entry_leaves_a_program_as_it_was(tmp_path: Path) -> None:
    """codon-runs.json changes for one module, and only that module's program does."""
    tree = _tree(tmp_path)
    before = _programs(tree, "before")
    assert sorted(before) == ["low.py", "mid.py", "num.py", "top.py"]
    refused = '{"low": {"low": "an error"}}'
    (tree / "codon-runs.json").write_text(refused, encoding="utf-8")
    after = _programs(tree, "after")
    assert after == {name: text for name, text in before.items() if name != "low.py"}


def test_a_new_import_makes_the_list_stale(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The list is compared with the source, and a rewrite settles it."""
    tree = _tree(tmp_path)
    argv = ["--root", str(tree)]
    assert main([*argv, "--write"]) == 0
    assert main(argv) == 0
    low = tree / "src" / "nemik" / "low.py"
    low.write_text(f"import nemik.bare\n\n\n{LOW}", encoding="utf-8")
    assert main(argv) == 1
    assert "codon_programs.py --write" in capsys.readouterr().out
    assert main([*argv, "--write"]) == 0
    assert main(argv) == 0


@pytest.mark.parametrize("status", [0, 1])
def test_the_compilers_answer_is_the_targets(
    tmp_path: Path, status: int, capsys: pytest.CaptureFixture[str]
) -> None:
    """A refusal exits 1 with the first error; the compiler sees the program and the package."""
    tree = _tree(tmp_path)
    codon = tree / "codon"
    lines = ["#!/bin/sh", "test -f calls.py && test -f nemik/low.py || exit 9"]
    lines += ["echo 'x.py:1: error: no such thing' >&2", f"exit {status}"]
    codon.write_text("\n".join(lines) + "\n", encoding="utf-8")
    codon.chmod(0o755)
    program = tree / "p.py"
    program.write_text("import nemik.low\n", encoding="utf-8")
    assert compile_one([str(codon), str(program), str(tree / "src")]) == status
    said = f"{program}: Codon refuses it: no such thing\n" if status else ""
    assert capsys.readouterr().err == said


def test_a_compiler_that_spins_is_stopped_and_not_called_a_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The budget is CPU time of the compiler's own process, and the message says which it was."""
    tree = _tree(tmp_path)
    codon = tree / "codon"
    codon.write_text("#!/bin/sh\nwhile :; do :; done\n", encoding="utf-8")
    codon.chmod(0o755)
    program = tree / "p.py"
    program.write_text("import nemik.low\n", encoding="utf-8")
    argv = [str(codon), str(program), str(tree / "src")]
    assert compile_one(argv, budget=1) == 1
    said = f"{program}: Codon stopped after 1 CPU seconds\n"
    assert capsys.readouterr().err == said


def test_the_recorded_cones_are_the_sources() -> None:
    """bazel/codon_cones.bzl is what the tool writes for this tree."""
    text = (ROOT / CONES_FILE).read_text(encoding="utf-8")
    assert text == render(cones(ROOT, list(accepted(ROOT))))
