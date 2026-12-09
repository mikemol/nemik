# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2803: num.codon computes what CPython's int computes."""

import os
import sys
from pathlib import Path

import installed
import pytest
from codon_census import stage
from num_smoke import lines

ROOT = Path(__file__).resolve().parents[1]
_STAGED = os.environ.get("NEMIK_CODON")
if not _STAGED:
    pytest.skip(
        "the pinned Codon comes from bazel (MODULE.bazel @codon, W566)",
        allow_module_level=True,
    )
CODON = Path(_STAGED).resolve()


def test_the_codon_bigint_agrees_with_cpython_int_on_every_operation(
    tmp_path: Path,
) -> None:
    """Both runtimes build the same numbers from a seed; their reports must be equal bytes."""
    stage(ROOT / "src", tmp_path, strip=False)
    (tmp_path / "num_smoke.py").write_text(
        (ROOT / "tools" / "num_smoke.py").read_text(encoding="utf-8"), encoding="utf-8"
    )
    program = tmp_path / "main.py"
    program.write_text(
        "from num_smoke import lines\n\nfor line in lines():\n    print(line)\n",
        encoding="utf-8",
    )
    run = installed.run(str(CODON), "run", "--release", str(program), cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    # The widest products pass CPython's default limit on printing an int. Codon has no limit.
    limit = sys.get_int_max_str_digits()
    sys.set_int_max_str_digits(0)
    try:
        expected = lines()
    finally:
        sys.set_int_max_str_digits(limit)
    assert run.stdout.splitlines() == expected
