# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3340: a test that waits for something nobody is working on is ended, and says so.

The rule is held on planted looks, with no clock in it. The two runs at the end wait on a socket
that nobody will ever answer, so nothing but the stop can end them.
"""

import os
import signal
import sys
from pathlib import Path

import conftest
import idlestop
import pytest
from idlestop import Idle, Look
from mikemol.procrun.proc import capture

LIMIT = 3
ASLEEP = Look(7, at_work=False)
AT_WORK = Look(7, at_work=True)
WAITS_FOR_EVER = """
import os, socket
import hangrecord, idlestop

def nobody_answers():
    ours, theirs = socket.socketpair()
    ours.recv(1)

idlestop.IDLE_LOOKS, idlestop.PAUSE = 3, 0.01
hangrecord.install(os.dup(2))
idlestop.install()
nobody_answers()
"""
A_TEST_THAT_WAITS = """
import socket

def test_nobody_answers():
    ours, theirs = socket.socketpair()
    ours.recv(1)
"""


def _ended_at(looks: list[Look]) -> int:
    """Feed looks to the rule.

    Returns:
        The number of the look that ends the test, from 1; 0 when none does.

    """
    idle = Idle(LIMIT)
    return next((n for n, look in enumerate(looks, 1) if idle.over(look)), 0)


def test_only_looks_that_see_nothing_and_nobody_end_a_test() -> None:
    """The first look sees the main thread for the first time, so the limit is counted after it."""
    assert _ended_at([ASLEEP] * 9) == 1 + LIMIT


def test_a_family_kept_waiting_for_a_cpu_is_never_idle() -> None:
    """MUTANT: counting looks alone ends a test that a loaded host starves."""
    assert _ended_at([AT_WORK] * 99) == 0


def test_an_event_begins_the_count_again() -> None:
    """MUTANT: a count that events do not clear ends a test that is slowly getting answers."""
    answered = [Look(n // LIMIT, at_work=False) for n in range(99)]
    assert _ended_at(answered) == 0


def test_a_look_at_work_forgives_nothing() -> None:
    """MUTANT: clearing the count there spares a hung page whose browser draws now and then."""
    one_at_work = 1
    ended = _ended_at([ASLEEP, ASLEEP, AT_WORK] * 9)
    assert ended == 1 + LIMIT + one_at_work


@pytest.mark.parametrize(("state", "at_work"), [("R", True), ("D", True), ("S", False)])
def test_a_look_reads_the_main_thread_and_the_family(
    tmp_path: Path, state: str, *, at_work: bool
) -> None:
    """A grandchild's second thread is in `state`, and every process's own state is S.

    MUTANTS: reading each process's state misses that thread; counting the looker, thread 13, which
    is always running, finds somebody at work at every look.
    """
    plant = ((10, 10, 1, "S"), (10, 13, 1, "R"), (12, 12, 10, "S"), (12, 14, 10, state))
    for pid, thread, parent, letter in plant:
        home = tmp_path / str(pid) / "task" / str(thread)
        home.mkdir(parents=True)
        for stat in (home / "stat", tmp_path / str(pid) / "stat"):
            if stat.parent == home or pid == thread:
                stat.write_text(f"{pid} (x) {letter} {parent} 0\n", encoding="utf-8")
    (tmp_path / "10/task/10/status").write_text(
        "Name:\tx\nvoluntary_ctxt_switches:\t40\nnonvoluntary_ctxt_switches:\t2\n",
        encoding="utf-8",
    )
    seen = idlestop.look_at(10, tmp_path, looker=13)
    assert seen == Look(42, at_work=at_work)


def _env(*more: Path) -> dict[str, str]:
    """Let a fresh interpreter import the helpers.

    Returns:
        This environment, with the helpers' directories and `more` on the path.

    """
    homes = [Path(str(m.__file__)).parent for m in (idlestop, conftest)]
    return {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, [*homes, *more]))}


def test_a_wait_that_nobody_answers_ends_and_names_its_line() -> None:
    """MUTANT: with no stop this does not end at all."""
    done = capture([sys.executable, "-c", WAITS_FOR_EVER], env=_env())
    assert done.returncode == -signal.SIGTERM, done.stderr
    assert "idlestop: 3 looks" in done.stderr
    assert "in nobody_answers" in done.stderr


def test_a_pytest_run_has_the_stop(tmp_path: Path) -> None:
    """MUTANT: tests/conftest.py that does not install it leaves the wait to bazel's hour."""
    held = tmp_path / "test_waits.py"
    held.write_text(A_TEST_THAT_WAITS, encoding="utf-8")
    (tmp_path / "quick.py").write_text(
        "import idlestop\nidlestop.IDLE_LOOKS, idlestop.PAUSE = 3, 0.01\n",
        encoding="utf-8",
    )
    asked = [sys.executable, "-m", "pytest", "-p", "quick", "-p", "conftest", str(held)]
    done = capture(asked, env=_env(tmp_path), cwd=tmp_path)
    assert done.returncode == -signal.SIGTERM, done.stdout + done.stderr
    assert "in test_nobody_answers" in done.stderr
