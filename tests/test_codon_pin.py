# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W566: the staged Codon compiler is the pinned 0.20.3 and rejects what nemik must remove.

MODULE.bazel pins Codon as a hashed input (the operator aims all Python at Codon compatibility,
nemik:W561). This holds the pin to what it was measured to do: report 0.20.3, run a typed program,
and refuse `from __future__ import annotations`, the line that blocks most modules (nemik:W562).
"""

import os
import re
from pathlib import Path

import installed
import pytest

ANSI = re.compile(r"\x1b\[[0-9;]*m")
_STAGED = os.environ.get("NEMIK_CODON")
if not _STAGED:
    pytest.skip(
        "the pinned Codon comes from bazel (MODULE.bazel @codon, W566)",
        allow_module_level=True,
    )
CODON = Path(_STAGED).resolve()
TYPED = "def add(a: int, b: int) -> int:\n    return a + b\n\nprint(add(2, 3))\n"


def test_the_staged_compiler_is_the_pinned_version() -> None:
    """The binary reports the version MODULE.bazel pins."""
    assert installed.run(str(CODON), "--version").stdout.strip() == "0.20.3"


def test_a_typed_program_runs(tmp_path: Path) -> None:
    """A small typed program compiles and prints its result."""
    program = tmp_path / "typed.py"
    program.write_text(TYPED)
    run = installed.run(str(CODON), "run", str(program))
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "5"


def test_the_future_import_is_rejected_by_name(tmp_path: Path) -> None:
    """Codon refuses the annotations future, and says which module it could not find."""
    program = tmp_path / "future.py"
    program.write_text("from __future__ import annotations\n\nprint(1)\n")
    run = installed.run(str(CODON), "run", str(program))
    assert run.returncode != 0
    assert "__future__" in run.stderr


KWONLY = "def f(a: int, *, flag: bool = False) -> int:\n    return a\n\nprint(f(1))\n"
OPTIONS = (
    "class Options:\n"
    "    flag: bool\n\n"
    "    def __init__(self, flag: bool = False) -> None:\n"
    "        self.flag = flag\n\n\n"
    "def h(a: int, options: Options) -> int:\n"
    "    return a + (1 if options.flag else 0)\n\n\n"
    "def g(a: int, flag: bool = False) -> int:\n"
    "    return a + (1 if flag else 0)\n\n"
    "print(h(1, Options(flag=True)), g(1, True))\n"
)
OPTIONS_OUTPUT = "2 2"


def test_a_bare_star_keyword_only_marker_is_a_syntax_error(tmp_path: Path) -> None:
    """The pin still refuses `*,`, so a boolean positional is fixed by an options object.

    nemik:W2609 (mtools:W2752): ruff's FBT001 and FBT002 want a star in front of a boolean; the
    pinned Codon rejects it at the comma. MUTANT: a Codon pin that accepts it fails this test, and
    the answer is then to tell mtools:W2752 and drop tools/codon_walls.py's BARE_STAR row with a
    declared rebaseline (a fall by a better measurement), not to adopt the star by hand.
    """
    program = tmp_path / "kwonly.py"
    # nemik:W2927: any slip in the program is a syntax error too, so the error must be the one at
    # the comma after the star, and move with it
    for text in (KWONLY, KWONLY.replace("a: int,", "a: int, more: int = 0,")):
        program.write_text(text)
        run = installed.run(str(CODON), "run", str(program))
        assert run.returncode != 0, "Codon accepts a bare star: see nemik:W2609"
        comma = text.index("*,") + 2
        said = ANSI.sub("", run.stderr)
        assert f"kwonly.py:1 ({comma}): error: syntax error, unexpected ','" in said


def test_an_options_object_and_a_boolean_positional_compile(tmp_path: Path) -> None:
    """The options-object form (RankOptions) and a plain boolean positional both run."""
    program = tmp_path / "options.py"
    program.write_text(OPTIONS)
    run = installed.run(str(CODON), "run", str(program))
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == OPTIONS_OUTPUT
