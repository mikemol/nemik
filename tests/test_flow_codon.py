# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2804: a Codon build of nemik.flow solves what CPython solves, past 64 bits."""

import os
from pathlib import Path

import installed
import pytest
from codon_census import stage
from flow_smoke import lines

ROOT = Path(__file__).resolve().parents[1]
_STAGED = os.environ.get("NEMIK_CODON")
if not _STAGED:
    pytest.skip(
        "the pinned Codon comes from bazel (MODULE.bazel @codon, W566)",
        allow_module_level=True,
    )
CODON = Path(_STAGED).resolve()
# a machine int holds at most this many decimal digits
MACHINE_DIGITS = 19


def test_a_codon_build_solves_the_flow_as_cpython_does(tmp_path: Path) -> None:
    """The problems are made in each runtime from one seed; the reports must be equal bytes."""
    stage(ROOT / "src", tmp_path, strip=False)
    for name in ("flow_replay.py", "flow_smoke.py"):
        text = (ROOT / "tools" / name).read_text(encoding="utf-8")
        (tmp_path / name).write_text(text, encoding="utf-8")
    program = tmp_path / "main.py"
    program.write_text(
        "from flow_smoke import lines\n\nfor line in lines():\n    print(line)\n",
        encoding="utf-8",
    )
    run = installed.run(str(CODON), "run", "--release", str(program), cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    expected = lines()
    assert run.stdout.splitlines() == expected
    # a test whose numbers fit a machine int would pass with no bigint at all
    widest = max(
        len(term)
        for line in expected
        if line != "."
        for term in line.rsplit("\t", 1)[1].split("/")
    )
    assert widest > MACHINE_DIGITS
