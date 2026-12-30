# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3340: a test that is told to end says what it was waiting on.

test_layout's shard 10 hung for bazel's whole hour (invocation 6fe29bcc) and its log was two dots.
Each test here forces the case: the process signals itself at the point where it waits.
"""

import os
import signal
import sys
from pathlib import Path

import conftest
import hangrecord
from mikemol.procrun.proc import capture

# as playwright's sync API has it: the loop runs on the thread's stack while the test's greenlet,
# which asked it for something, waits
TWO_GREENLETS = """
import os, signal, sys
import greenlet, hangrecord

def the_loop():
    os.kill(os.getpid(), signal.SIGTERM)

def the_test_waits_here():
    greenlet.greenlet(the_loop).switch()

hangrecord.install(os.dup(2))
the_test_waits_here()
"""
A_TEST_THAT_IS_ENDED = """
import os, signal

def test_it_waits():
    print("captured and lost")
    os.kill(os.getpid(), signal.SIGTERM)
"""


def _env() -> dict[str, str]:
    """Let a fresh interpreter import the helpers.

    Returns:
        This environment, with the helpers' directories on the path.

    """
    homes = [str(Path(str(m.__file__)).parent) for m in (hangrecord, conftest)]
    return {**os.environ, "PYTHONPATH": os.pathsep.join(homes)}


def test_the_waiting_greenlet_is_named_and_the_signal_still_ends_the_process() -> None:
    """MUTANT: the thread's own stack alone names the loop, and not the line of the test."""
    done = capture([sys.executable, "-c", TWO_GREENLETS], env=_env())
    assert done.returncode == -signal.SIGTERM, done.stderr
    running, waits = done.stderr.split("a greenlet that waits:", 1)
    assert "in the_loop" in running
    assert "in the_test_waits_here" not in running
    assert "in the_test_waits_here" in waits


def test_a_pytest_run_writes_the_record_past_its_capture(tmp_path: Path) -> None:
    """MUTANT: a record written to the captured descriptor is lost with the process."""
    held = tmp_path / "test_ended.py"
    held.write_text(A_TEST_THAT_IS_ENDED, encoding="utf-8")
    asked = [sys.executable, "-m", "pytest", "-q", "-p", "conftest", str(held)]
    done = capture(asked, env=_env(), cwd=tmp_path)
    assert done.returncode == -signal.SIGTERM, done.stdout + done.stderr
    assert "in test_it_waits" in done.stderr
    ours = done.stderr.split("its processes:")[1]
    assert f"| {Path(sys.executable).name} -m pytest" in ours


def test_a_long_path_does_not_hide_the_options_after_it() -> None:
    """MUTANT: the first 160 characters of a command in bazel's sandbox are a path and no more."""
    home = "/sandbox" * 40
    command = f"{home}/chrome-headless-shell --type=renderer {home}/cli.js run"
    shown = "chrome-headless-shell --type=renderer cli.js run"
    assert hangrecord.short(command) == shown


def _planted(proc: Path, pid: int, parent: int, name: str) -> None:
    """Write a process of two threads, the first asleep and the other running."""
    home = proc / str(pid)
    for thread, letter in ((pid, "S"), (pid + 100, "R")):
        (home / "task" / str(thread)).mkdir(parents=True)
        (home / "task" / str(thread) / "stat").write_text(
            f"{thread} ({name}) {letter} {parent} 0 0\n", encoding="utf-8"
        )
    (home / "stat").write_text(f"{pid} ({name}) S {parent} 0 0\n", encoding="utf-8")
    (home / "wchan").write_text("do_epoll_wait", encoding="utf-8")
    (home / "cmdline").write_text(f"{name}\0--flag\0", encoding="utf-8")


def test_the_processes_are_the_ones_it_started_and_theirs(tmp_path: Path) -> None:
    """MUTANT: children alone leaves out the browser, which playwright's driver starts."""
    _planted(tmp_path, 10, 1, "test")
    _planted(tmp_path, 9, 11, "browser (gpu) x")
    _planted(tmp_path, 11, 10, "driver")
    _planted(tmp_path, 12, 1, "another")
    (tmp_path / "self").mkdir()
    lines = hangrecord.processes(10, tmp_path)
    assert [line.split(" threads")[0] for line in lines] == [
        "pid 9 parent 11",
        "pid 10 parent 1",
        "pid 11 parent 10",
    ]
    assert lines[0].endswith(
        "threads R1 S1 wchan do_epoll_wait syscall ? | browser (gpu) x --flag"
    )
