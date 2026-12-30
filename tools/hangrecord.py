# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""hangrecord: what a test was waiting on when it was told to end (nemik:W3340).

A test that idles spends no CPU, so the CPU stop (tools/cpuline.py) never ends it, and bazel does,
after an hour, with SIGTERM. The log of such a test was its dots and nothing else. tests/conftest.py
installs this handler: at the signal it writes where the test stood and what each process of the
test was doing, and then lets the signal end the process as it would have.

A dump of the thread's stack is not enough. Playwright's sync API runs its event loop in a greenlet
of its own and the test in another, so a test that waits on a page has the loop on the thread's
stack, and its own line is in the greenlet that is not running. So each greenlet is written.

This names a wait and ends none.
"""

import gc
import os
import signal
import traceback
from pathlib import Path
from types import FrameType

PROC = Path("/proc")
# what is read of each process: the state letter is the third field of stat, after the name
FACTS = ("wchan", "syscall")
OUT: list[int] = []


def _text(path: Path) -> str:
    """Read a file of /proc whose process may be gone, or be another's.

    Returns:
        Its text with NUL bytes as spaces, or `?` when it cannot be read.

    """
    try:
        return path.read_text(encoding="utf-8", errors="replace").replace("\0", " ")
    except OSError:
        return "?"


def _parent_and_state(stat: Path) -> tuple[int, str]:
    """Read the parent and the state letter out of the stat file of a process or a thread.

    Returns:
        The parent's pid and the letter, or (0, "?") for one that is gone.

    """
    # the name, in brackets, may hold spaces and brackets of its own
    fields = _text(stat).rpartition(")")[2].split()
    return (int(fields[1]), fields[0]) if len(fields) > 1 else (0, "?")


def threads(pid: int, proc: Path = PROC) -> dict[int, str]:
    """Read the state letter of each thread of a process; its own state is its first thread's.

    Args:
        pid: The process.
        proc: Where the kernel lists the processes.

    Returns:
        The letters by thread, none for a process that is gone.

    """
    return {
        int(one.name): _parent_and_state(one / "stat")[1]
        for one in (proc / str(pid)).glob("task/*")
    }


def family(root: int, proc: Path = PROC) -> dict[int, tuple[int, str]]:
    """Find a process and everything it started, that is still there.

    Args:
        root: The pid to begin at.
        proc: Where the kernel lists the processes.

    Returns:
        The parent and the state letter of each, by pid.

    """
    known = {
        int(p.name): _parent_and_state(p / "stat")
        for p in proc.iterdir()
        if p.name.isdecimal()
    }
    ours, grew = {root}, True
    while grew:
        more = {pid for pid, (parent, _) in known.items() if parent in ours} - ours
        ours |= more
        grew = bool(more)
    return {pid: known[pid] for pid in sorted(ours & known.keys())}


def processes(root: int, proc: Path = PROC) -> list[str]:
    """Describe a process and everything it started, that is still there.

    Args:
        root: The pid to begin at.
        proc: Where the kernel lists the processes.

    Returns:
        One line per process, by pid: its threads by state, its command, and what its first thread
        waits in (wait channel and system call).

    """
    lines: list[str] = []
    for pid, (parent, _) in family(root, proc).items():
        letters = list(threads(pid, proc).values())
        state = " ".join(f"{s}{letters.count(s)}" for s in sorted(set(letters)))
        facts = [f"{f} {_text(proc / str(pid) / f).strip()[:60]}" for f in FACTS]
        command = short(_text(proc / str(pid) / "cmdline"))
        lines.append(
            f"pid {pid} parent {parent} threads {state} {' '.join(facts)} | {command}"
        )
    return lines


def short(command: str) -> str:
    """Show each path of a command by its last name.

    In bazel's sandbox a program's path alone is longer than a line, and what tells one process of
    a browser from another is an option after it.

    Returns:
        The command, at most 200 characters of it.

    """
    words = [Path(w).name if w.startswith("/") else w for w in command.split()]
    return " ".join(words)[:200]


def _is_greenlet(thing: object) -> bool:
    return any(kind.__name__ == "greenlet" for kind in type(thing).__mro__)


def stacks(running: FrameType | None) -> list[str]:
    """Write out the running stack, and that of each greenlet that is not running.

    Args:
        running: The frame the signal interrupted.

    Returns:
        Lines, a heading before each stack.

    """
    lines = ["running:", *traceback.format_stack(running)]
    things: list[object] = gc.get_objects()
    for thing in things:
        if not _is_greenlet(thing):
            continue
        frame: object = getattr(thing, "gr_frame", None)
        if isinstance(frame, FrameType):
            lines += ["a greenlet that waits:", *traceback.format_stack(frame)]
    return lines


def record(running: FrameType | None) -> str:
    """Say where the test stood and what its processes were doing.

    Returns:
        The text, ending in a new line.

    """
    lines = [
        "== hangrecord: the test was told to end; this is what it was waiting on ==",
        *(line.rstrip("\n") for line in stacks(running)),
        "its processes:",
        *processes(os.getpid()),
        "== end of hangrecord ==",
    ]
    return "\n".join(lines) + "\n"


def _told_to_end(signum: int, frame: FrameType | None) -> None:
    """Write the record, then let the signal do what it does when nobody handles it."""
    signal.signal(signum, signal.SIG_DFL)
    os.write(OUT[0], record(frame).encode())
    os.kill(os.getpid(), signum)


def install(out: int) -> None:
    """Have SIGTERM write the record before it ends this process.

    Args:
        out: A descriptor that reaches the log, past a test runner's capture.

    """
    OUT[:] = [out]
    signal.signal(signal.SIGTERM, _told_to_end)
