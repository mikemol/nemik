# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""idlestop: ends a test that waits for something nobody is working on (nemik:W3340).

The CPU stop (tools/cpuline.py) ends a test that spins. One that waits spends no CPU, and only
bazel ended it, after an hour (test_layout, invocation 6fe29bcc). webpage.until ends a page that
shows no life by counting the page's own frames, so a page that draws none is not ended by it, and
page.goto, evaluate and close have no stop at all.

So a thread looks at the test from outside its wait. A look is IDLE when both hold:

- nothing reached the test since the look before: its main thread did not wake. A frame's answer, a
  response, a closed socket, a line of a child's output each wake it.
- nobody is working for it: no thread of its family of processes is runnable (R) or in the kernel's
  own wait for a disk or for memory (D). One that a loaded host keeps waiting for a CPU is runnable,
  so a slow host makes no look idle. Each thread is read: a process's own state is its first
  thread's, and a server's first thread sleeps while another works.

IDLE_LOOKS idle looks with no event between them end the test by SIGTERM, and tools/hangrecord.py
says what it was waiting on. A look at which somebody works is not counted, and forgives nothing: a
page that hangs while its browser still draws is seen at work now and then, and is ended too.

The looks are paced by a clock, and in the end that is a bound of time: five minutes in which each
look found nothing coming and nobody at work. That is a backstop and is meant as one. An idle family
uses no resource that could be counted instead. A test that polls wakes itself, and is not ended.
"""

import os
import signal
import threading
import time
from typing import TYPE_CHECKING, NamedTuple

import hangrecord

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

PAUSE = 5.0  # seconds between looks
# idle looks with no event between them that end a test: at least five minutes
IDLE_LOOKS = 60
WORKING = frozenset("RD")


class Look(NamedTuple):
    """What one look saw."""

    wakes: int  # how often the main thread has been switched away from
    at_work: bool  # whether a process of the family is runnable, or waits on a disk or for memory


def wakes(status: str) -> int:
    """Count how often a thread has been switched away from, out of its /proc status text.

    Returns:
        The voluntary and involuntary switches together: a thread that sleeps on adds none.

    """
    switches = [line for line in status.splitlines() if "ctxt_switches" in line]
    return sum(int(line.split()[1]) for line in switches)


def look_at(pid: int, proc: Path = hangrecord.PROC, looker: int = 0) -> Look:
    """Look at a process, its main thread and each thread of its family.

    Args:
        pid: The process.
        proc: Where the kernel lists the processes.
        looker: The thread that looks, which is running and works for nobody.

    Returns:
        What was seen.

    """
    status = proc / str(pid) / "task" / str(pid) / "status"
    letters = [
        letter
        for one in hangrecord.family(pid, proc)
        for thread, letter in hangrecord.threads(one, proc).items()
        if thread != looker
    ]
    return Look(
        wakes(status.read_text(encoding="utf-8")), not WORKING.isdisjoint(letters)
    )


class Idle:
    """The idle looks since the last event."""

    def __init__(self, limit: int) -> None:
        """Begin with none.

        Args:
            limit: How many of them end the test.

        """
        self.limit = limit
        self.count = 0
        self.wakes = -1

    def over(self, look: Look) -> bool:
        """Take one look into account.

        Returns:
            Whether the test is to be ended.

        """
        if look.wakes != self.wakes:
            self.wakes, self.count = look.wakes, 0
        elif not look.at_work:
            self.count += 1
        return self.count >= self.limit


def watch(idle: Idle, look: Callable[[], Look], pause: Callable[[], None]) -> None:
    """Look, and pause, until the test is idle past its limit."""
    while not idle.over(look()):
        pause()


def _until_idle() -> None:
    """Watch this process, and end it when it is idle."""
    main, looker = threading.main_thread().ident, threading.get_native_id()
    watch(
        Idle(IDLE_LOOKS),
        lambda: look_at(os.getpid(), looker=looker),
        lambda: time.sleep(PAUSE),
    )
    said = (
        f"idlestop: {IDLE_LOOKS} looks, {PAUSE} s apart, saw nothing reach the test and "
        "nobody at work for it\n"
    )
    os.write(hangrecord.OUT[0], said.encode())
    # to the main thread by name: the handler runs there, and the signal is what wakes it
    if main is not None:
        signal.pthread_kill(main, signal.SIGTERM)


def install() -> None:
    """Watch this process from a thread of its own; hangrecord must be installed before."""
    threading.Thread(target=_until_idle, name="idlestop", daemon=True).start()
