# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W566: no module of src/nemik gets further from Codon than the recorded baseline.

The operator aims all Python at Codon compatibility (nemik:W561). tools/codon_census.py compiles an
import of every module with the pinned compiler (MODULE.bazel @codon), as written and with the
annotations future stripped. A module that compiled must keep compiling and a new module must not
start out failing; codon-baseline.json holds what each module hits first today.

On the host, `NEMIK_CODON_WRITE=1` rewrites the baseline from the current census, and only when
nothing is worse, so the file records progress and nothing else.

Idioms Codon refused here (nemik:W631): a return annotated `X | None` ("unsupported operand type(s)
for |: type[int] and Optional[T.8]", also for `list[list[str]] | None`). Use Optional[X] instead
(mtools probed Optional[int] on Codon 0.20.3 and it compiles on both paths; nemik has not yet),
a sentinel of the same type (shapedepth.UNBOUNDED = -1), or raise and let the caller catch.
"""

import json
import os
import resource
import shutil
from pathlib import Path

import installed
import pytest
from codon_census import (
    Census,
    census,
    failing,
    first_error,
    modules,
    only_failing,
    regressions,
    stage,
    stale,
)
from core_smoke import lines

ROOT = Path(__file__).resolve().parents[1]
_STAGED = os.environ.get("NEMIK_CODON")
if not _STAGED:
    pytest.skip(
        "the pinned Codon comes from bazel (MODULE.bazel @codon, W566)",
        allow_module_level=True,
    )
CODON = Path(_STAGED).resolve()
# The baseline holds modules on which Codon aborts (an assertion, SIGABRT), and each abort
# would write a 116 MB core file through systemd-coredump and drkonqi, ten per census run, on
# a host whose gates already time out under load. A census wants the compiler's message, not its
# core, so the processes it starts may not dump one (nemik:W762).
# nemik:W962: a limit of 0 stops the file but the kernel still runs the core_pattern handler,
# and systemd-coredump logs "terminated abnormally without generating a coredump" for each
# abort, which the host's coredump alert counts. A limit of exactly 1 makes the kernel skip the
# handler ("RLIMIT_CORE is set to 1, aborting core" in the journal). A hard limit of 0 cannot
# be raised to 1.
_CORE_HARD = resource.getrlimit(resource.RLIMIT_CORE)[1]
_CORE = (0, 0) if _CORE_HARD == 0 else (1, 1)
resource.setrlimit(resource.RLIMIT_CORE, _CORE)
# and one BLAS thread, not one per core, in each probe (mtools-ad saw twenty started by each)
os.environ["OPENBLAS_NUM_THREADS"] = "1"
BASELINE = ROOT / "codon-baseline.json"


def _build(program: Path, out: Path) -> tuple[int, str]:
    """Run the pinned compiler on one probe file.

    Returns:
        The exit status and the compiler's standard error.

    """
    run = installed.run(
        str(CODON), "build", "-o", str(out), str(program), cwd=program.parent
    )
    return run.returncode, run.stderr


def _baseline() -> Census:
    """Read the recorded census.

    Returns:
        {module: {mode: first error or ""}}, empty when no baseline exists yet.

    """
    if not BASELINE.exists():
        return {}
    raw: object = json.loads(BASELINE.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    return {
        str(name): {str(mode): str(verdict) for mode, verdict in modes.items()}
        for name, modes in raw.items()
        if isinstance(modes, dict)
    }


# nemik:W2203: the census compiled every module in one test (about 400 s alone, 915 s under the
# gate's load against a 900 s limit). Each part measures every PARTS-th module, so Bazel shards the
# target (BUILD.bazel shard_count) and no shard holds the whole census.
PARTS = 8


@pytest.mark.parametrize("part", range(PARTS))
def test_no_module_of_a_part_is_further_from_codon_than_the_baseline(
    part: int, tmp_path: Path
) -> None:
    """A module that compiled stops compiling, or a new one fails to, and the gate refuses.

    nemik:W3370: so does a module that the baseline records with an error Codon no longer gives.
    """
    names = modules(ROOT / "src")[part::PARTS]
    now = census(ROOT / "src", tmp_path, _build, names)
    base = _baseline()
    worse = regressions(now, {n: base[n] for n in names if n in base}) if base else []
    assert worse == [], "\n".join(worse)
    old = stale(now, base)
    assert old == [], "\n".join(["codon-baseline.json is out of date:", *old])


def test_the_parts_together_measure_every_module() -> None:
    """MUTANT: a part count that skipped a module would leave it outside the ratchet."""
    names = modules(ROOT / "src")
    covered = [name for part in range(PARTS) for name in names[part::PARTS]]
    assert sorted(covered) == names


def test_the_baseline_is_rewritten_when_asked_and_nothing_is_worse(
    tmp_path: Path,
) -> None:
    """On the host `NEMIK_CODON_WRITE=1` records the whole census, only when nothing is worse."""
    if not os.environ.get("NEMIK_CODON_WRITE"):
        pytest.skip("set NEMIK_CODON_WRITE=1 to rewrite codon-baseline.json")
    now = census(ROOT / "src", tmp_path, _build)
    base = _baseline()
    assert (regressions(now, base) if base else []) == []
    BASELINE.write_text(json.dumps(only_failing(now), indent=1, sort_keys=True) + "\n")


def test_the_baseline_names_only_modules_that_exist() -> None:
    """A baseline entry for a deleted or renamed module would hide a rise under the old name."""
    assert set(_baseline()) <= set(modules(ROOT / "src"))


def test_a_module_that_stops_compiling_or_starts_failing_is_a_regression() -> None:
    """The ratchet's rule: compiled-before and fails-now, or new and failing."""
    base: Census = {
        "a": {"as_written": "", "stripped": ""},
        "b": {"as_written": "x", "stripped": "y"},
    }
    now: Census = {
        "a": {"as_written": "no module named 'x'", "stripped": ""},
        "b": {"as_written": "z", "stripped": "y"},
        "c": {"as_written": "", "stripped": "q"},
    }
    assert regressions(now, base) == [
        "a (as_written): no module named 'x'",
        "c (stripped): q",
    ]


def test_an_error_that_codon_no_longer_gives_is_stale() -> None:
    """nemik:W3370: recorded with another error, or as failing when it compiles."""
    base: Census = {
        "same": {"as_written": "x", "stripped": "y"},
        "moved": {"as_written": "x", "stripped": "a ',' too many"},
        "mended": {"as_written": "x"},
        "of_another_part": {"as_written": "z"},
    }
    now: Census = {
        "same": {"as_written": "x", "stripped": "y"},
        "moved": {"as_written": "x", "stripped": "no TypedDict"},
        "mended": {"as_written": "", "stripped": ""},
        "worse": {"as_written": "new", "stripped": ""},
    }
    assert stale(now, base) == [
        "moved (stripped): recorded \"a ',' too many\", now 'no TypedDict'",
        "mended (as_written): recorded 'x', now ''",
    ]
    assert stale(now, only_failing(now)) == []


def test_only_the_failing_modes_of_failing_modules_are_recorded() -> None:
    """A compiling module and a compiling mode drop out, and dropping them changes no verdict."""
    seen: Census = {
        "a": {"as_written": "", "stripped": ""},
        "b": {"as_written": "boom", "stripped": ""},
    }
    kept = only_failing(seen)
    assert kept == {"b": {"as_written": "boom"}}
    worse: Census = {**seen, "a": {"as_written": "now fails", "stripped": ""}}
    assert regressions(worse, kept) == ["a (as_written): now fails"]
    assert regressions(seen, kept) == []


def test_first_error_reads_the_first_error_line() -> None:
    """Colour codes go, and the text after the first 'error:' is the verdict."""
    stderr = "\x1b[1mfoo.py:1\x1b[0m: \x1b[31merror:\x1b[0m no module named 'x'\nnext"
    assert first_error(stderr) == "no module named 'x'"


def test_failing_counts_per_mode() -> None:
    """A mode's count is the number of modules with a first error."""
    counted: Census = {
        "a": {"as_written": "e", "stripped": ""},
        "b": {"as_written": "e", "stripped": "e"},
    }
    assert failing(counted) == {"as_written": 2, "stripped": 1}


def test_the_core_runs_under_release_as_it_does_under_cpython(tmp_path: Path) -> None:
    """The wasm module is built with --release, which has an optimizer bug a plain run hides (W824).

    tools/core_smoke.py calls every pure core function on a small input and prints ints and
    strings; the pinned compiler runs it with --release and the lines must be CPython's.
    """
    stage(ROOT / "src", tmp_path, strip=False)
    shutil.copy(ROOT / "tools" / "core_smoke.py", tmp_path / "core_smoke.py")
    program = tmp_path / "main.py"
    program.write_text(
        "from core_smoke import lines\n\nfor line in lines():\n    print(line)\n",
        encoding="utf-8",
    )
    run = installed.run(str(CODON), "run", "--release", str(program), cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == lines()
