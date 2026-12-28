# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1140, W3181: a test's stop is the CPU it spends, never wall time, and names itself."""

import resource
import signal
import sys
from pathlib import Path

import cpuline
import pytest
from mikemol.procrun.proc import capture

SPIN = """
import cpuline

cpuline.bound_cpu(1)
try:
    while True:
        pass
except cpuline.CpuBudgetError as stopped:
    print("STOPPED", stopped)
"""
# the limits asked for are printed, not set: a child cannot go over the hard limit it has from the
# session that runs this file, which is a medium one
LIMITS = """
import sys

import cpuline

cpuline.resource.setrlimit = lambda _which, limits: print(*limits)
for _ in range(2):
    cpuline.bound_cpu(cpuline.budget_for(sys.argv[1]))
"""
BURN = """
import time


def burn(seconds):
    end = time.process_time() + seconds
    while time.process_time() < end:
        pass
"""
# three tests that together spend more than one test may, one that never ends, and one after it
SUITE = f"""{BURN}

def test_a():
    burn(0.9)


def test_b():
    burn(0.9)


def test_c():
    burn(0.9)


def test_spins():
    burn(1000)


def test_z():
    burn(0.9)
"""
SWALLOWS = f"""{BURN}

def test_swallows():
    while True:
        try:
            burn(1000)
        except Exception:
            pass
"""
# the real conftest.py after sizes small enough to wait for, in CPU seconds
SMALL, KILL_AFTER = 2, 1
SIZES = f"""
import cpuline

cpuline.ONE_TEST = {SMALL}
cpuline.KILL_AFTER = {KILL_AFTER}
cpuline.CPU_BY_SIZE.update(small={SMALL}, enormous=20)
"""
START_UP = 5  # CPU seconds that python and pytest may spend beside the tests


def run(script: Path, source: str, *words: str) -> tuple[int, str, str]:
    """Run `source` in a fresh interpreter that can import cpuline.

    Returns:
        Its exit status, stdout and stderr.

    """
    script.write_text(source, encoding="utf-8")
    here = str(Path(cpuline.__file__).parent)
    done = capture([sys.executable, str(script), *words], env={"PYTHONPATH": here})
    return done.returncode, done.stdout, done.stderr


def suite(where: Path, source: str, size: str) -> tuple[int, str]:
    """Run tests under the real conftest.py, in a session of a size.

    Returns:
        pytest's exit status and output.

    """
    real = Path(__file__).with_name("conftest.py").read_text(encoding="utf-8")
    (where / "conftest.py").write_text(f"{SIZES}\n{real}", encoding="utf-8")
    (where / "test_it.py").write_text(source, encoding="utf-8")
    env = {"PYTHONPATH": str(Path(cpuline.__file__).parent), "TEST_SIZE": size}
    words = ["-m", "pytest", "-q", "-p", "no:cacheprovider", str(where / "test_it.py")]
    done = capture([sys.executable, *words], env=env)
    return done.returncode, done.stdout + done.stderr


def test_a_spinning_process_fails_naming_its_cpu_budget(tmp_path: Path) -> None:
    """One CPU second of spinning raises CpuBudgetError, whatever the wall clock did."""
    code, out, err = run(tmp_path / "spin.py", SPIN)
    assert code == 0, err
    assert "STOPPED the test spent its CPU budget (1 CPU seconds)" in out


@pytest.mark.parametrize(
    ("size", "limits"),
    [
        ("small", "120 180"),
        ("medium", "600 660"),
        ("large", "1800 1860"),
        ("enormous", "1800 7260"),
    ],
)
def test_a_session_ends_by_its_size_and_a_test_by_no_more_than_the_large_one(
    size: str, limits: str, tmp_path: Path
) -> None:
    """The limits of the first test and of the second; only an enormous session has two budgets."""
    code, out, err = run(tmp_path / "limits.py", LIMITS, size)
    assert code == 0, err
    assert out.splitlines() == [limits, limits]


def test_each_test_of_a_long_session_has_its_own_budget(tmp_path: Path) -> None:
    """nemik:W3181: only the test that spins fails, and the one after it runs.

    MUTANT: with the budget given once for the session, test_b fails too: it does not spin, and is
    only the one that was running when the CPU ran out.
    """
    _, out = suite(tmp_path, SUITE, "enormous")
    assert "1 failed, 4 passed" in out, out
    (failed,) = [line for line in out.splitlines() if line.startswith("FAILED")]
    assert "::test_spins" in failed
    assert "CpuBudgetError: the test spent its CPU budget (2 CPU seconds)" in out


def children_cpu() -> float:
    """Read the CPU seconds of the finished children, as RLIMIT_CPU counts them.

    Returns:
        User and system seconds: a third of what the swallowing test spends is system time.

    """
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def test_a_test_that_swallows_its_stop_ends_near_its_sessions_size(
    tmp_path: Path,
) -> None:
    """The kernel ends the process: the hard limit follows the size, not the longest session."""
    before = children_cpu()
    code, out = suite(tmp_path, SWALLOWS, "small")
    spent = children_cpu() - before
    assert code == -signal.SIGKILL, out
    assert SMALL < spent < SMALL + KILL_AFTER + START_UP


def test_the_handler_names_the_budget_it_was_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SIGXCPU's handler raises the named error and reads the budget that was set."""
    monkeypatch.setattr(cpuline, "CPU_SET", [7])
    with pytest.raises(cpuline.CpuBudgetError, match="7 CPU seconds"):
        cpuline.over(24, None)


def test_a_size_gives_twice_its_wall_seconds_and_unknown_reads_as_medium() -> None:
    """The budget follows the target's size; a size bazel does not name is medium."""
    assert cpuline.budget_for("small") == 2 * 60
    assert cpuline.budget_for("medium") == 2 * 300
    assert cpuline.budget_for("large") == 2 * 900
    assert cpuline.budget_for("enormous") == 2 * 3600
    assert cpuline.budget_for("") == cpuline.budget_for("medium")
