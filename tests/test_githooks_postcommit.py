# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W819: a landing that adds or removes a module rebuilds the venv the fleet check runs from.

The Bazel-built .venv symlinks each src/nemik file, so an edit is seen at once but a new file is not
there until it is rebuilt. nemik:W818 added nemik/core and the stale venv made nemik-check crash on
import, which luthen's nemik_check gate read as unexpected_red (2026-10-20).

nemik:W3215: mikemol-commit moves HEAD over a whole stack and runs the hook once, so the hook is run
here for real, in a throwaway repository, after such a move. NOT EXERCISED: the real bazel (one that
records its arguments is on PATH) and the push (the repository has no upstream).
"""

import os
from pathlib import Path

from mikemol.procrun.proc import capture

HOOK = Path(__file__).resolve().parents[1] / ".githooks" / "post-commit"
# The hook leaves its build in the background; this waits for it, so no build means none started.
WAITED = 'trap wait EXIT; . "$1"'
BUILT = "build //:.venv --show_result=0 --noshow_progress\n"


def _code() -> list[str]:
    """Read the hook's lines without comments.

    Returns:
        The non-comment, non-blank lines, stripped.

    """
    lines = [line.strip() for line in HOOK.read_text().splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def _git(repo: Path, *args: str) -> str:
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    done = capture(["git", "-C", str(repo), *who, *args])
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _commit(repo: Path, name: str, text: str) -> str:
    """Commit one file with the given text.

    Returns:
        The commit's hash.

    """
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", name)
    return _git(repo, "rev-parse", "HEAD")


def _repo(tmp: Path) -> Path:
    repo = tmp / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    return repo


def _land(repo: Path, start: str) -> None:
    """Move HEAD from `start` to where it is in one step, as mikemol-commit lands a stack."""
    tip = _git(repo, "rev-parse", "HEAD")
    _git(repo, "update-ref", "HEAD", start)
    _git(repo, "update-ref", "-m", "mikemol-commit stack", "HEAD", tip, start)


def _built(tmp: Path, repo: Path) -> str:
    """Run the hook with a bazel that only records its arguments.

    Returns:
        The arguments of each bazel call, a line each; nothing when it was not called.

    """
    bindir = tmp / "bin"
    bindir.mkdir()
    calls = tmp / "calls"
    calls.write_text("", encoding="utf-8")
    fake = bindir / "bazel"
    fake.write_text('#!/bin/sh\necho "$*" >>"$CALLS"\n', encoding="utf-8")
    fake.chmod(0o755)
    path = f"{bindir}:{os.environ['PATH']}"
    env = dict(os.environ, PATH=path, CALLS=str(calls))
    done = capture(["sh", "-c", WAITED, "sh", str(HOOK)], cwd=repo, env=env)
    assert done.returncode == 0, done.stderr
    return calls.read_text(encoding="utf-8")


def test_a_module_added_by_an_earlier_commit_of_a_stack_is_built(
    tmp_path: Path,
) -> None:
    """The stack's first commit adds a module and its last one does not (2026-12-26)."""
    repo = _repo(tmp_path)
    start = _commit(repo, "src/nemik/a.py", "X = 1\n")
    _commit(repo, "src/nemik/b.py", "Y = 1\n")
    _commit(repo, "src/nemik/a.py", "X = 2\n")
    _land(repo, start)
    assert _built(tmp_path, repo) == BUILT


def test_a_module_removed_by_one_commit_is_built(tmp_path: Path) -> None:
    """A plain commit, with no stack, that deletes a module."""
    repo = _repo(tmp_path)
    _commit(repo, "src/nemik/a.py", "X = 1\n")
    _commit(repo, "src/nemik/b.py", "Y = 1\n")
    (repo / "src" / "nemik" / "b.py").unlink()
    _commit(repo, "README", "gone\n")
    assert _built(tmp_path, repo) == BUILT


def test_a_repository_s_first_commit_is_built(tmp_path: Path) -> None:
    """HEAD has no earlier place, so every module is a new one."""
    repo = _repo(tmp_path)
    _commit(repo, "src/nemik/a.py", "X = 1\n")
    assert _built(tmp_path, repo) == BUILT


def test_a_stack_of_edits_builds_nothing(tmp_path: Path) -> None:
    """An edit is seen through the symlink, and a new file elsewhere is not a module."""
    repo = _repo(tmp_path)
    _commit(repo, "src/nemik/b.py", "Y = 1\n")
    start = _commit(repo, "src/nemik/a.py", "X = 1\n")
    _commit(repo, "src/nemik/a.py", "X = 2\n")
    _commit(repo, "docs/new.md", "new\n")
    _land(repo, start)
    assert not _built(tmp_path, repo)


def test_the_rebuild_is_detached_and_does_not_hold_the_commit() -> None:
    """The commit returns at once: the build runs in its own session in the background."""
    build = next(line for line in _code() if "bazel build //:.venv" in line)
    assert build.startswith("setsid nohup")
    assert build.endswith("&")


def test_the_hook_builds_no_image_beside_the_forge() -> None:
    """nemik:W3359: the forge builds what is pushed; the hook starts no builder and no script."""
    words = [word.strip('"') for line in _code() for word in line.split()]
    assert "push" in words
    assert not {"buildctl", "docker", "podman"} & set(words)
    assert [word for word in words if word.startswith(("tools/", "./tools/"))] == []


def test_the_rebuild_comes_before_the_push_exits_for_want_of_an_upstream() -> None:
    """A commit with nowhere to push still rebuilds: the step precedes the upstream check."""
    code = "\n".join(_code())
    assert code.index("bazel build //:.venv") < code.index("@{upstream}")
