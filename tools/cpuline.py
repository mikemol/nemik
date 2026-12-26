# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""cpuline: the line a test run prints so the gate can read its CPU (nemik:W928, W923).

mtools' mutants runner and rules_py/pytest_main print `shard cpu=S children=K idle_wall=W`, and the
gate's per-target series reads it (mtools:W1873, W1798): wall seconds move with host load, CPU does
not, so a test's cost, and what to split it into, is measured from CPU. tests/conftest.py prints it
when a pytest session ends.

nemik:W1140: and the same reasoning gives a test its stop. A wall deadline fails a test the host
merely starved (eight bazel size timeouts in one gate, one of them a test that had passed), so a
test's stop is the CPU it spends: bound_cpu sets the process's RLIMIT_CPU and makes it raise a named
error. A test that idles spends no CPU and is not ended by this; bazel's own timeout is then only
the outermost guard.
"""

import resource
import signal
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from types import FrameType

# CPU seconds a test process may spend, by the size its target declares: twice the wall seconds the
# size has always meant (small 60, medium 300, large 900, enormous 3600), so a test that spends its
# whole wall budget in CPU alone, on one core, still has room
CPU_BY_SIZE = {"small": 120, "medium": 600, "large": 1800, "enormous": 7200}
# The most that one test may have, whatever its session's size: enormous is a size for a session of
# many tests (the image's one run of the suite), and a test that spins would have all of it
ONE_TEST = CPU_BY_SIZE["large"]
# CPU seconds after the session's end that the kernel ends a process ignoring its stop
KILL_AFTER = 60
# the budget the running test was given, once one has been
CPU_SET: list[int] = []
# the CPU second of this process at which its session's budget is spent, once it has one
SESSION_END: list[int] = []


class CpuBudgetError(RuntimeError):
    """The test process spent its whole CPU budget: it is spinning, not starved."""


def budget_for(size: str) -> int:
    """Give the CPU seconds a test of this bazel size may spend.

    Args:
        size: The target's size (bazel's TEST_SIZE); anything unknown reads as medium.

    Returns:
        The CPU budget in seconds.

    """
    return CPU_BY_SIZE.get(size, CPU_BY_SIZE["medium"])


def over(_signum: int, _frame: FrameType | None) -> None:
    """Fail the running test, naming the CPU budget it spent (nemik:W1140).

    Raises:
        CpuBudgetError: Always.

    """
    message = (
        f"the test spent its CPU budget ({CPU_SET[0]} CPU seconds): it is spinning"
    )
    raise CpuBudgetError(message)


def bound_cpu(budget: int) -> None:
    """Limit the CPU the next test may spend, and make the limit raise a named error.

    The soft limit raises SIGXCPU, which `over` turns into CpuBudgetError in the test's own thread.
    A process may move its soft limit anywhere under its hard one, so each call starts a test's
    budget again, and tests/conftest.py calls this before every test (nemik:W3181: in the image's
    one run of the suite a healthy test was failed for the sum of those before it).

    The first call also bounds the session, by the same budget, and no later call moves that. The
    soft limit never passes the session's end, and the hard limit, KILL_AFTER seconds later, ends a
    process that swallowed the error. So a target whose size is ONE_TEST or less is bounded as it
    always was, and a larger session gives each of its tests ONE_TEST. A child process (a browser)
    inherits a limit of its own, and a busy host moves none of this: CPU time is not wall time.

    Args:
        budget: CPU seconds of the session's size, the most that all of its tests may spend.

    """
    spent = resource.getrusage(resource.RUSAGE_SELF)
    used = int(spent.ru_utime + spent.ru_stime)
    if not SESSION_END:
        SESSION_END.append(used + budget)
        signal.signal(signal.SIGXCPU, over)
    end, own = SESSION_END[0], min(budget, ONE_TEST)
    resource.setrlimit(resource.RLIMIT_CPU, (min(used + own, end), end + KILL_AFTER))
    CPU_SET[:] = [own]


def cpu_line(wall_s: float) -> str:
    """Say how much CPU this run used, in the shape the gate's per-target emit reads.

    Args:
        wall_s: How long the run took, in seconds.

    Returns:
        `shard cpu=S children=1 idle_wall=W`; CPU is this process plus its waited-for children.

    """
    own = resource.getrusage(resource.RUSAGE_SELF)
    kids = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = own.ru_utime + own.ru_stime + kids.ru_utime + kids.ru_stime
    return f"shard cpu={cpu:.1f}s children=1 idle_wall={wall_s:.1f}s"
