# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3228: shut the worktree's bazel server down unless it lives where this process does.

bazel's server outlives the command that started it, and stays in that command's cgroup. On
2026-12-27 a proof ran in a systemd scope with a run time of 580 s and started the gate worktree's
server; the run before the gate then used it, and died with it when the scope's time was up
("Socket closed", bazel exit 37). The limit was a property of the unit, in no file of the process
or of its cgroup, so this looks for no limit. It asks where the server lives: in the caller's own
cgroup it is as safe as the caller, and its warm analysis is worth keeping. In any other, one below
the caller's included, or in one that cannot be read, it ends when somebody else's command does.

    python3 tools/own_server.py WORKTREE BAZEL..

BAZEL.. is how to call bazel, such as `mikemol-bazel-admit -- /usr/bin/bazel`. Starts no server.
Ends with 0 when no server is left but one of the caller's own, else with 1. NOT SEEN: a server of a
worktree without a bazel-out link, one that has only answered queries.

After a shutdown that ended with 0 it waits for the server's process to end, however long that
takes, and says so first. Nothing in here bounds the wait, and it spends no CPU, so a CPU bound on
the caller does not end it either: a server that never ends is seen as a gate that goes quiet.
"""

import ctypes
import errno
import os
import select
import sys
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple, cast

from mikemol.procrun.proc import capture

if TYPE_CHECKING:
    from collections.abc import Callable

PROC = Path("/proc")
PIDFD_OPEN = 434  # the system call's number on every architecture but alpha


class NoHandle(NamedTuple):
    """The kernel gave no pidfd, and the name of its reason, such as ESRCH: no such process."""

    reason: str


def open_handle(pid: int) -> int | NoHandle:
    """Open a pidfd: a handle that stays with one process, and can be read once it has ended.

    Asked of the kernel, since the python that bazel brings is built without os.pidfd_open.

    Args:
        pid: The process.

    Returns:
        The handle, for the caller to close, or why there is none.

    """
    libc = ctypes.CDLL(None, use_errno=True)
    call = cast("Callable[[int, int, int], int]", libc.syscall)
    handle = call(PIDFD_OPEN, pid, 0)
    if handle >= 0:
        return handle
    code = ctypes.get_errno()
    return NoHandle(errno.errorcode.get(code, str(code)))


class Cgroup(NamedTuple):
    """Where a process lives, as its cgroup file says it."""

    path: str


class Unreadable(NamedTuple):
    """A process whose cgroup file could not be read, and why."""

    why: str


class Server(NamedTuple):
    """A bazel server that runs, and where; the handle is a pidfd, for its finder to close."""

    pid: int
    handle: int
    place: Cgroup | Unreadable


class Kept(NamedTuple):
    """The server lives where the caller does."""

    cgroup: Cgroup


class ShutDown(NamedTuple):
    """The server lived elsewhere and is gone; the status is what `bazel shutdown` ended with."""

    cgroup: Cgroup | Unreadable
    status: int


class NoServer(NamedTuple):
    """There was none, and how that is known."""

    why: str


class Refused(NamedTuple):
    """A server that is not the caller's may still be there, and why."""

    why: str


type Outcome = Kept | ShutDown | NoServer | Refused


def place_of(process: Path) -> Cgroup | Unreadable:
    """Read where a process lives.

    Args:
        process: Its directory under /proc.

    Returns:
        Its cgroup, or why that cannot be told.

    """
    try:
        text = (process / "cgroup").read_text(encoding="utf-8").strip()
    except OSError as error:
        return Unreadable(str(error))
    return Cgroup(text) if text else Unreadable(f"{process}/cgroup is empty")


def has_ended(handle: int) -> bool:
    """Tell whether the process of a pidfd has ended, without waiting.

    Args:
        handle: The pidfd. It stays with the one process, whoever is given its pid later.

    Returns:
        True also when nobody has reaped it yet.

    """
    return bool(select.select([handle], [], [], 0)[0])


def pid_of(worktree: Path) -> int | NoServer | Refused:
    """Read the pid of a worktree's bazel server, without asking bazel, which would start one.

    Args:
        worktree: Its bazel-out link names the output base.

    Returns:
        The pid, of a process that may have ended; NoServer when the files name none; Refused when
        they do not say.

    """
    link = worktree / "bazel-out"
    if not link.is_symlink():
        return NoServer(f"{worktree} has no bazel-out link")
    base, execroot, _ = str(link.readlink()).partition("/execroot/")
    if not execroot:
        return Refused(f"{link} names no output base")
    held = Path(base) / "server" / "server.pid.txt"
    try:
        return int(held.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return NoServer(f"no {held}")
    except (OSError, ValueError) as error:
        return Refused(f"{held} names no process: {error}")


def server_of(worktree: Path, proc: Path) -> Server | NoServer | Refused:
    """Find the bazel server of a worktree.

    Args:
        worktree: The worktree.
        proc: Where the processes are listed.

    Returns:
        The server; NoServer when none runs; Refused when that cannot be told, or when the kernel
        gives no handle to watch it by, with the kernel's reason.

    """
    pid = pid_of(worktree)
    if not isinstance(pid, int):
        return pid
    handle = open_handle(pid)
    if isinstance(handle, NoHandle):
        if handle.reason == "ESRCH":
            return NoServer(f"server {pid} has ended")
        return Refused(f"server {pid} cannot be watched: {handle.reason}")
    place = place_of(proc / str(pid))
    # Asked after the read: still running, so the place is this process's and not a later one's
    if has_ended(handle):
        os.close(handle)
        return NoServer(f"server {pid} has ended")
    return Server(pid, handle, place)


def is_mine(server: Server, proc: Path) -> bool:
    """Tell whether a server lives where this process does.

    Args:
        server: The server.
        proc: Where the processes are listed.

    Returns:
        False too when either place cannot be read.

    """
    return isinstance(server.place, Cgroup) and server.place == place_of(proc / "self")


def shut_down(server: Server, worktree: Path, bazel: list[str]) -> ShutDown | Refused:
    """Ask bazel to shut the server down, and see it gone.

    Args:
        server: The server, its handle taken before the call.
        worktree: The worktree to call bazel in.
        bazel: How to call bazel.

    Returns:
        ShutDown when the process has ended, whatever the call's status; Refused when the call
        failed and the process is there. After a call that ended with 0 its end is waited for.

    """
    done = capture([*bazel, "shutdown"], cwd=worktree)
    if done.returncode == 0 and not has_ended(server.handle):
        sys.stderr.write(f"own_server: waiting for server {server.pid} to end\n")
        sys.stderr.flush()
        select.select([server.handle], [], [])
    if has_ended(server.handle):
        return ShutDown(server.place, done.returncode)
    said = f"bazel shutdown ended with {done.returncode}: {done.stderr.strip()}"
    return Refused(f"server {server.pid} is still there; {said}")


def settle(worktree: Path, bazel: list[str], proc: Path = PROC) -> Outcome:
    """Leave the worktree with no server but one of the caller's own.

    Args:
        worktree: The worktree.
        bazel: How to call bazel.
        proc: Where the processes are listed.

    Returns:
        What was found and done. A server that came in the place of the one that was shut down is
        judged as that one was.

    """
    found = server_of(worktree, proc)
    if not isinstance(found, Server):
        return found
    try:
        if isinstance(found.place, Cgroup) and is_mine(found, proc):
            return Kept(found.place)
        outcome = shut_down(found, worktree, bazel)
    finally:
        os.close(found.handle)
    if isinstance(outcome, Refused):
        return outcome
    after = server_of(worktree, proc)
    if isinstance(after, Server):
        os.close(after.handle)
        if not is_mine(after, proc):
            return Refused(f"server {after.pid} came in its place, not ours")
    return after if isinstance(after, Refused) else outcome


def main(argv: list[str]) -> int:
    """Settle the server of a worktree and say what was done, on stderr.

    Args:
        argv: The worktree, then how to call bazel.

    Returns:
        1 when a server that is not the caller's may still be there, 2 for a wrong call, else 0.

    """
    worktree, *bazel = argv or [""]
    if not worktree or not bazel:
        sys.stderr.write("usage: own_server.py WORKTREE BAZEL..\n")
        return 2
    outcome = settle(Path(worktree), bazel)
    sys.stderr.write(f"own_server: {outcome}\n")
    return int(isinstance(outcome, Refused))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
