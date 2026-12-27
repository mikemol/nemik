# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3228: a bazel server that lives in another's cgroup is shut down, and one's own is kept.

The server is a real process, which ends only after the bazel that shut it down has returned. NOT
EXERCISED: bazel, which is a script here that records what it was asked and then does what the case
says, and a systemd scope, which is a planted /proc.
"""

import os
from typing import TYPE_CHECKING, Self

import pytest
from mikemol.procrun.proc import spawn
from own_server import (
    PROC,
    Cgroup,
    Kept,
    NoServer,
    Outcome,
    Refused,
    ShutDown,
    Unreadable,
    main,
    settle,
)

if TYPE_CHECKING:
    from pathlib import Path

HERE = "0::/user.slice/app.slice/session.scope"
SCOPE = "0::/user.slice/app.slice/run-p1-i1.scope"
UNDER = f"{HERE}/run-p1-i1.scope"
STATUS = 9
# The server: it reads the pid of the bazel that asks it to end, and ends when that one is gone
SERVER = 'read -r asker <"$0"; exec tail --pid="$asker" -f /dev/null'
# What the planted bazel does when it is asked to shut down
ENDS = 'echo $$ >"$PLANTED/ask"'
STAYS = ":"
# This test's own process plays the server that comes in the first one's place
REPLACED = f'echo {os.getpid()} >"$PLANTED/base/server/server.pid.txt"; {ENDS}'


class Planted:
    """A worktree, its output base with a running server's pid, a /proc, and a bazel."""

    def __init__(self, tmp: Path, does: str = ENDS, status: int = 0) -> None:
        """Make them, with this process's cgroup and none for the server yet."""
        self.worktree, self.proc = tmp / "wt", tmp / "proc"
        self.pid, self.calls = tmp / "base/server/server.pid.txt", tmp / "calls"
        os.mkfifo(tmp / "ask")
        self.server = spawn(["sh", "-c", SERVER, str(tmp / "ask")])
        self.pid.parent.mkdir(parents=True)
        self.pid.write_text(f"{self.server.pid}\n", encoding="utf-8")
        self.worktree.mkdir()
        link = self.worktree / "bazel-out"
        link.symlink_to(tmp / "base/execroot/_main/bazel-out")
        self.lives("self", HERE)
        self.bazel = tmp / "bazel"
        lines = [
            "#!/bin/sh",
            f'PLANTED="{tmp}"',
            "[ -L bazel-out ] || exit 1",
            f'echo "$*" >>"{self.calls}"',
            does,
            f"exit {status}",
        ]
        self.bazel.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.bazel.chmod(0o755)

    def __enter__(self) -> Self:
        """Enter the context: the server already runs.

        Returns:
            These.

        """
        return self

    def __exit__(self, *_: object) -> None:
        """End the server, whatever the case left of it."""
        self.end()

    def end(self) -> None:
        """End the server and reap it, so that its pid names no process."""
        self.server.kill()
        self.server.wait()

    def lives(self, process: str, cgroup: str) -> None:
        """Plant what a process's cgroup file says."""
        (self.proc / process).mkdir(parents=True, exist_ok=True)
        path = self.proc / process / "cgroup"
        path.write_text(f"{cgroup}\n", encoding="utf-8")

    def settle(self, cgroup: str) -> Outcome:
        """Settle the worktree's server, which lives in `cgroup`.

        Returns:
            What was found and done.

        """
        self.lives(str(self.server.pid), cgroup)
        return settle(self.worktree, [str(self.bazel)], self.proc)

    def asked(self) -> str:
        """Read what bazel was asked.

        Returns:
            Its arguments, a line for each call; nothing when it was not called.

        """
        return self.calls.read_text(encoding="utf-8") if self.calls.exists() else ""


def test_a_server_in_the_callers_own_cgroup_is_kept(tmp_path: Path) -> None:
    """Its warm analysis is worth keeping, and it ends no sooner than the caller."""
    with Planted(tmp_path) as planted:
        assert planted.settle(HERE) == Kept(Cgroup(HERE))
        assert not planted.asked()
        assert planted.server.poll() is None


@pytest.mark.parametrize("cgroup", [SCOPE, UNDER])
def test_a_server_in_another_cgroup_is_shut_down(tmp_path: Path, cgroup: str) -> None:
    """One in a scope below the caller's may end with it too. It ends after bazel returned."""
    with Planted(tmp_path) as planted:
        assert planted.settle(cgroup) == ShutDown(Cgroup(cgroup), 0)
        assert planted.asked() == "shutdown\n"
        assert planted.server.poll() == 0


def test_a_place_that_cannot_be_read_is_not_the_callers(tmp_path: Path) -> None:
    """The planted server has no cgroup file, and the reason is told."""
    with Planted(tmp_path) as planted:
        told = settle(planted.worktree, [str(planted.bazel)], planted.proc)
        assert isinstance(told, ShutDown)
        assert isinstance(told.cgroup, Unreadable)
        assert planted.asked() == "shutdown\n"


def test_two_empty_places_are_not_the_same_one(tmp_path: Path) -> None:
    """The caller's cannot be told and neither can the server's, by the same empty text."""
    with Planted(tmp_path) as planted:
        planted.lives("self", "")
        assert isinstance(planted.settle(""), ShutDown)


def test_a_failed_call_beside_a_running_server_is_refused(tmp_path: Path) -> None:
    """It may never have reached the server, so there is no end to wait for."""
    with Planted(tmp_path, STAYS, STATUS) as planted:
        told = planted.settle(SCOPE)
        assert isinstance(told, Refused)
        assert f"server {planted.server.pid} is still there" in told.why
        assert f"ended with {STATUS}" in told.why


def test_a_failed_call_that_left_no_server_says_its_status(tmp_path: Path) -> None:
    """The effect is what the caller needs; the status is told beside it."""
    gone = 'read -r pid <"$PLANTED/base/server/server.pid.txt"; kill -9 "$pid"; '
    # It returns once the process has ended; as this test's child it is then still listed, as Z
    gone += 'until grep -q "^State:.Z" "/proc/$pid/status"; do :; done'
    with Planted(tmp_path, gone, STATUS) as planted:
        assert planted.settle(SCOPE) == ShutDown(Cgroup(SCOPE), STATUS)


def test_one_of_ours_that_came_in_its_place_is_welcome(tmp_path: Path) -> None:
    """Another client can start a server as soon as the first is gone."""
    with Planted(tmp_path, REPLACED) as planted:
        planted.lives(str(os.getpid()), HERE)
        assert planted.settle(SCOPE) == ShutDown(Cgroup(SCOPE), 0)


def test_one_of_anothers_that_came_in_its_place_is_refused(tmp_path: Path) -> None:
    """It can end in the middle of the caller's run, as the first could."""
    with Planted(tmp_path, REPLACED) as planted:
        planted.lives(str(os.getpid()), SCOPE)
        assert isinstance(planted.settle(SCOPE), Refused)


def test_no_server_is_nothing_to_do(tmp_path: Path) -> None:
    """A pid whose process is gone, no pid file, and a worktree that was never built in."""
    with Planted(tmp_path) as planted:
        planted.end()
        assert isinstance(planted.settle(SCOPE), NoServer)
        planted.pid.unlink()
        assert isinstance(planted.settle(SCOPE), NoServer)
        (planted.worktree / "bazel-out").unlink()
        assert isinstance(planted.settle(SCOPE), NoServer)
        assert not planted.asked()


def test_files_that_do_not_say_are_no_absence(tmp_path: Path) -> None:
    """A pid file with no number or an impossible one, and a link that names no output base."""
    with Planted(tmp_path) as planted:
        for text in ("", "-1"):
            planted.pid.write_text(text, encoding="utf-8")
            assert isinstance(planted.settle(SCOPE), Refused)
        link = planted.worktree / "bazel-out"
        link.unlink()
        link.symlink_to(tmp_path)
        assert isinstance(planted.settle(SCOPE), Refused)
        assert not planted.asked()


def test_a_kernel_that_gives_no_handle_is_refused_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A system call that no kernel has: the real one answers ENOSYS, and bazel is not called."""
    monkeypatch.setattr("own_server.PIDFD_OPEN", 100_000)
    with Planted(tmp_path) as planted:
        told = planted.settle(SCOPE)
        assert isinstance(told, Refused)
        assert "ENOSYS" in told.why
        assert not planted.asked()


def test_the_command_reads_the_real_proc_and_ends_with_what_it_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The planted server is this test's child, so it is kept; no number in the file ends with 1."""
    assert (PROC / "self/cgroup").is_file()
    with Planted(tmp_path) as planted:
        call = [str(planted.worktree), str(planted.bazel)]
        assert main(call) == 0
        assert "own_server: Kept(" in capsys.readouterr().err
        planted.pid.write_text("x", encoding="utf-8")
        assert main(call) == 1
        assert not planted.asked()


def test_a_call_with_no_bazel_is_refused(tmp_path: Path) -> None:
    """Nothing was judged, so it does not end with 0."""
    assert main([str(tmp_path)]) != 0
    assert main([]) != 0
