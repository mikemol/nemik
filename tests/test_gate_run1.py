# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3223: the run before the gate ends with bazel's own status, and puts the worktree back.

The script runs for real in a throwaway repository with a second worktree. NOT EXERCISED: bazel and
its admission, which are one small script here that says what it was asked, the choice of tests, and
the image's solve, which are scripts of the throwaway commit.
"""

import fcntl
import os
import sys
from pathlib import Path

import pytest
from mikemol.procrun.proc import capture

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "gate_run1.sh"
INPUTS_FAILED = 70
IMAGE_FAILED = 71
NO_TARGETS = 72
CANNOT_RUN = 75
# Plays the admission and the bazel behind it: `query` or `test` is the word after /usr/bin/bazel
ADMIT = """#!/bin/sh
shift 2
echo "$*" >>"$CALLS"
cat file >>"$CALLS"
[ "$1" = query ] && exit "$QUERY"
for word in "$@"; do
	case "$word" in
	--build_event_json_file=*) echo "$TEST" >"${word#*=}" ;;
	esac
done
mkdir -p bazel-bin/gate_verdicts
echo "$VERDICT" >bazel-bin/gate_verdicts/named_inputs.json
exit "$TEST"
"""
# Plays the sender of what each test cost: it says what it was handed, and what the events file held
SENDER = """#!/bin/sh
echo "$1 $(cat "$2") $3" >>"$CALLS.sent"
exit "${SENDS:-0}"
"""
HELD = '{"problems": [], "state": "ok"}'


def _git(repo: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    done = capture(["git", "-C", str(repo), *who, *args])
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def _picks(name: str) -> str:
    return f'print("{name}\\tfile")\n'


class Fleet:
    """A repository at HEAD, a commit with another text in `file`, and the gate's worktree."""

    def __init__(self, tmp: Path) -> None:
        """Make them; the checkout's own files are then changed, as a session's may be."""
        self.tmp = tmp
        self.repo = tmp / "repo"
        self.gate = tmp / "gate"
        self.calls = tmp / "calls"
        self.only = ""  # what ONLY says
        self.labels = ["//:more"]
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        (self.repo / ".gitignore").write_text("/bazel-bin\n", encoding="utf-8")
        _script(self.repo / "tools/gate_facts.sh", "#!/bin/sh\nexit 0\n")
        _script(self.repo / "tools/image_solve.sh", '#!/bin/sh\nexit "$SOLVE"\n')
        stuck = 'os.path.exists(os.environ["CALLS"] + ".stuck")'
        server = f"import os\nraise SystemExit(int({stuck}))\n"
        _script(self.repo / "tools/own_server.py", server)
        self.first = self.commit("first's\n", "test_first")
        self.head = self.commit("main's\n", "test_main")
        self.target = self.commit("the commit's\n", "test_one")
        _git(self.repo, "reset", "-q", "--hard", self.head)
        _git(self.repo, "worktree", "add", "-q", "--detach", str(self.gate), self.first)
        _script(self.repo / "tools/affected_tests.py", _picks("test_on_disk"))
        _script(tmp / "pin/mikemol-bazel-admit", ADMIT)
        _script(tmp / "pin/mikemol-gate-targets", SENDER)
        (tmp / "pin/python3").symlink_to(sys.executable)

    def commit(self, text: str, picks: str, also: str = "") -> str:
        """Commit a text of `file` and a chooser that names one test.

        Args:
            text: What `file` says.
            picks: The test that the commit's tools/affected_tests.py names.
            also: One more file to add, by its name.

        Returns:
            The commit.

        """
        (self.repo / "file").write_text(text, encoding="utf-8")
        _script(self.repo / "tools/affected_tests.py", _picks(picks))
        if also:
            (self.repo / also).write_text("new\n", encoding="utf-8")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", text)
        return _git(self.repo, "rev-parse", "HEAD")

    def run(
        self, query: int = 0, test: int = 0, verdict: str = HELD, solve: int = 0
    ) -> tuple[int, str]:
        """Run the script on the commit.

        Args:
            query: What `bazel query` ends with.
            test: What `bazel test` ends with.
            verdict: The named inputs' verdict, a JSON text.
            solve: What the image's solve ends with.

        Returns:
            The script's status and the word of its last line.

        """
        told = {"QUERY": str(query), "TEST": str(test), "SOLVE": str(solve)}
        where = {"GATE_WT": str(self.gate), "GATE_PIN": str(self.tmp / "pin")}
        env = {**os.environ, **told, **where, "VERDICT": verdict}
        env |= {"CALLS": str(self.calls), "ONLY": self.only}
        argv = ["bash", str(SCRIPT), self.target, str(self.tmp / "log"), *self.labels]
        done = capture(argv, cwd=self.repo, env=env)
        last = done.stdout.splitlines()[-1].removeprefix("gate_run1: ")
        return done.returncode, last.partition(" (")[0]

    def asked(self) -> list[str]:
        """Read what bazel was asked, each time with the worktree's file as it then was.

        Returns:
            The lines; none when it was not called.

        """
        if not self.calls.exists():
            return []
        return self.calls.read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("only", ["", "1"])
@pytest.mark.parametrize("status", [0, 3])
def test_what_the_tests_cost_is_sent_from_here(
    tmp_path: Path, status: int, only: str
) -> None:
    """nemik:W3341: the gate after this finds them cached, and sends nothing for a cached test.

    MUTANT: sending after a pass alone loses what a red run spent. 15 gates sent nothing, with
    676 tests run here before the last of them.
    """
    fleet = Fleet(tmp_path)
    fleet.only = only
    assert fleet.run(test=status)[0] == status
    sent = (tmp_path / "calls.sent").read_text(encoding="utf-8")
    assert sent == f"nemik {status} {fleet.gate}/bazel-testlogs\n"
    assert not (tmp_path / "log.events").exists()


@pytest.mark.parametrize("sender", ["fails", "is missing"])
def test_a_cost_that_is_not_sent_changes_no_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sender: str
) -> None:
    """The measurement judges nothing; that it is missing is said in the output."""
    fleet = Fleet(tmp_path)
    if sender == "fails":
        monkeypatch.setenv("SENDS", "2")
    else:
        (tmp_path / "pin/mikemol-gate-targets").unlink()
    assert fleet.run() == (0, "BAZEL rc=0")
    assert fleet.run(test=3) == (3, "BAZEL rc=3")


@pytest.mark.parametrize("status", [0, 1, 2, 3])
def test_the_status_is_that_of_the_tests(tmp_path: Path, status: int) -> None:
    """A red run ended with 0 on 2026-12-26, bazel having said 3."""
    assert Fleet(tmp_path).run(test=status) == (status, f"BAZEL rc={status}")


@pytest.mark.parametrize(
    "verdict",
    [
        '{"state": "problems", "problems": ["x"]}',
        '{"problems": [{"state": "ok"}], "state": "problems"}',
        "",
    ],
)
def test_named_inputs_that_do_not_hold_have_their_own_code(
    tmp_path: Path, verdict: str
) -> None:
    """The action that writes it ends with 0. The field is read, not looked for in the text."""
    told = Fleet(tmp_path).run(verdict=verdict)
    assert told == (INPUTS_FAILED, "INPUTS-FAILED")


def test_an_unknown_target_starts_no_test(tmp_path: Path) -> None:
    """The query's failure is said at once, with a code that is not a build's."""
    fleet = Fleet(tmp_path)
    status, last = fleet.run(query=1)
    assert (status, last.partition(" ")[0]) == (NO_TARGETS, "NO-TARGETS")
    assert [line for line in fleet.asked() if line.startswith("test ")] == []


def test_an_image_that_does_not_solve_has_its_own_code(tmp_path: Path) -> None:
    """It is asked only when the commit changes what the image is built from."""
    fleet = Fleet(tmp_path)
    assert fleet.run(solve=1) == (0, "BAZEL rc=0")
    _git(fleet.repo, "checkout", "-q", "--", ".")
    fleet.target = fleet.commit("the image's\n", "test_one", also="Containerfile")
    _git(fleet.repo, "reset", "-q", "--hard", fleet.head)
    assert fleet.run(solve=1) == (IMAGE_FAILED, "IMAGE-FAILED")
    assert fleet.run(solve=0) == (0, "BAZEL rc=0")


def test_the_tests_and_their_choice_are_the_commit_s(tmp_path: Path) -> None:
    """The checkout's copy of the chooser names another test, and so does its HEAD's."""
    fleet = Fleet(tmp_path)
    fleet.run()
    query, seen, test, seen_again = fleet.asked()
    assert query.startswith("query ")
    wanted = "//:pre_gate //:gate_verdict_named_inputs //:more //:test_one "
    assert wanted in test
    assert [seen, seen_again] == ["the commit's"] * 2


def test_the_named_targets_run_alone_and_give_no_verdict(tmp_path: Path) -> None:
    """nemik:W3276: no choice of tests, no suite, and neither the inputs nor the image is judged."""
    fleet = Fleet(tmp_path)
    fleet.only = "1"
    fleet.labels = ["//:one", "//:two"]
    said = "BAZEL rc=0 for the named targets ALONE, no verdict on the commit"
    assert fleet.run(verdict="", solve=1) == (0, said)
    query, seen, test, _ = fleet.asked()
    assert "set(//:one //:two)" in query
    assert " //:one //:two --keep_going" in test
    assert "//:pre_gate" not in test
    assert "//:test_one" not in test
    assert seen == "the commit's"
    assert fleet.run(test=3) == (3, "BAZEL rc=3")


def test_the_named_mode_without_a_name_is_refused(tmp_path: Path) -> None:
    """An empty list would be a pass of nothing."""
    fleet = Fleet(tmp_path)
    fleet.only, fleet.labels = "1", []
    status, last = fleet.run()
    assert (status, last.partition(" ")[0]) == (NO_TARGETS, "NO-TARGETS")
    assert fleet.asked() == []


@pytest.mark.parametrize("only", ["", "1"])
@pytest.mark.parametrize("status", [0, 3])
def test_the_worktree_goes_back_to_where_it_was(
    tmp_path: Path, status: int, only: str
) -> None:
    """That is the first commit here, and neither the checkout's HEAD nor the commit judged."""
    fleet = Fleet(tmp_path)
    fleet.only = only
    fleet.run(test=status)
    assert _git(fleet.gate, "rev-parse", "HEAD") == fleet.first
    assert not _git(fleet.gate, "status", "--porcelain", "--untracked-files=no")
    assert (fleet.gate / "file").read_text(encoding="utf-8") == "first's\n"


def test_it_does_not_start_beside_the_gate(tmp_path: Path) -> None:
    """With the gate's lock held it leaves at once, and bazel is not called."""
    fleet = Fleet(tmp_path)
    with Path(f"{fleet.gate}.lock").open("w", encoding="utf-8") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        status, last = fleet.run()
    assert (status, last.partition(" ")[0]) == (CANNOT_RUN, "CANNOT-RUN")
    assert fleet.asked() == []


def test_it_does_not_start_beside_a_server_it_cannot_shut_down(tmp_path: Path) -> None:
    """nemik:W3228: tools/own_server.py is asked first, and here it says that it could not."""
    fleet = Fleet(tmp_path)
    (tmp_path / "calls.stuck").touch()
    status, last = fleet.run()
    assert (status, last.partition(" ")[0]) == (CANNOT_RUN, "CANNOT-RUN")
    assert fleet.asked() == []


def test_it_does_not_start_on_a_worktree_with_changes(tmp_path: Path) -> None:
    """What another left there is not thrown away."""
    fleet = Fleet(tmp_path)
    (fleet.gate / "file").write_text("another's\n", encoding="utf-8")
    assert fleet.run()[0] == CANNOT_RUN
    assert fleet.asked() == []
    assert (fleet.gate / "file").read_text(encoding="utf-8") == "another's\n"
