# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W589: the image replica script runs the stage the Containerfile defines, no other."""

import os
import shutil
from pathlib import Path

import installed
import pytest
from mikemol.procrun.proc import capture

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "image_replica.sh"
RUNNER = ROOT / "tools" / "image_replica_runner.sh"
CONTAINERFILE = ROOT / "Containerfile"
GIT = shutil.which("git") or "git"
IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@t")
UNRUN = 2
HOST = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")  # MemTotal, in bytes


def _pushed(tmp_path: Path, trailer: str) -> tuple[Path, str]:
    """Make a repository of one commit, whose message ends in a trailer.

    Args:
        tmp_path: A scratch directory.
        trailer: The message's last line; `{tree}` becomes the commit's own tree.

    Returns:
        The repository and the commit.

    """
    repo = tmp_path / "repo"
    repo.mkdir()
    installed.run(GIT, "init", "-q", "-b", "main", cwd=repo)
    (repo / "file").write_text("x")
    installed.run(GIT, "add", "file", cwd=repo)
    tree = installed.run(GIT, "write-tree", cwd=repo).stdout.strip()
    message = f"x\n\n{trailer.format(tree=tree)}"
    installed.run(GIT, *IDENTITY, "commit", "-q", "-m", message, cwd=repo)
    head = installed.run(GIT, "rev-parse", "HEAD", cwd=repo)
    return repo, head.stdout.strip()


def _buildctl(tmp_path: Path, status: int) -> dict[str, str]:
    """Put a buildctl on PATH that writes its arguments down and ends with a status.

    A systemctl beside it says that buildkit.slice has a memory limit, unless `limit` is rewritten.

    Args:
        tmp_path: A scratch directory.
        status: What it ends with.

    Returns:
        The environment to run the script in.

    """
    place = tmp_path / "bin"
    place.mkdir()
    stub = place / "buildctl"
    stub.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/built"\nexit {status}\n')
    stub.chmod(0o755)
    (tmp_path / "limit").write_text("268435456\n")  # less than any host's memory
    asked = place / "systemctl"
    asked.write_text(
        '#!/bin/sh\n[ "$*" = "show buildkit.slice --property=MemoryMax --value" ] || exit 9\n'
        f'cat "{tmp_path}/limit"\n'
    )
    asked.chmod(0o755)
    return {**os.environ, "PATH": f"{place}:{os.environ['PATH']}"}


@pytest.mark.parametrize(
    ("trailer", "stage"),
    [
        ("Gated-Tree: {tree}", "gated"),
        ("Gated-Tree: " + "0" * 40, "test"),
        ("No trailer: here", "test"),
    ],
)
def test_the_test_stage_is_the_one_the_forge_takes(
    trailer: str, stage: str, tmp_path: Path
) -> None:
    """nemik:W3168: gated when the gate judged this very tree, and the whole suite otherwise."""
    repo, sha = _pushed(tmp_path, trailer)
    done = capture([str(SCRIPT), sha], cwd=repo, env=_buildctl(tmp_path, 0))
    assert done.returncode == 0, done.stderr
    assert f"build-arg:TESTS={stage} " in (tmp_path / "built").read_text()
    assert f"image test stage: {stage} " in done.stdout


def test_a_failed_build_is_never_told_as_one_that_did_not_run(tmp_path: Path) -> None:
    """A buildctl that ends with 2 or 3 is a failed build; from the script they say none ran."""
    repo, sha = _pushed(tmp_path, "x: y")
    env = _buildctl(tmp_path, UNRUN)
    assert capture([str(SCRIPT), sha], cwd=repo, env=env).returncode == 1
    (tmp_path / "bin" / "buildctl").write_text("#!/bin/sh\nexit 3\n")
    assert capture([str(SCRIPT), sha], cwd=repo, env=env).returncode == 1


def test_a_push_never_starts_the_suite(tmp_path: Path) -> None:
    """The runner builds no tree that the gate did not judge, and records that by its status."""
    repo, sha = _pushed(tmp_path, "Gated-Tree: " + "0" * 40)
    words = [str(RUNNER), str(SCRIPT), "HEAD", "none"]
    done = capture(words, cwd=repo, env=_buildctl(tmp_path, 0))
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "built").exists()
    last = (repo / ".git" / "image-replica.last").read_text().split()
    assert last[:2] == [sha, "3"]


@pytest.mark.parametrize(
    "limit",
    ["infinity\n", "", "[not set]\n", f"{1 << 50}\n", f"{1 << 70}\n", f"{HOST}\n"],
)
def test_a_push_builds_only_once_the_steps_have_a_memory_limit(
    limit: str, tmp_path: Path
) -> None:
    """The limit is systemd's own answer; one that names no bytes is none. By hand it builds."""
    repo, sha = _pushed(tmp_path, "Gated-Tree: {tree}")
    env = _buildctl(tmp_path, 0)
    (tmp_path / "limit").write_text(limit)
    words = [str(RUNNER), str(SCRIPT), "HEAD", "none"]
    assert capture(words, cwd=repo, env=env).returncode == 0
    assert not (tmp_path / "built").exists()
    last = (repo / ".git" / "image-replica.last").read_text().split()
    assert last[:2] == [sha, "4"]
    assert capture([str(SCRIPT), sha], cwd=repo, env=env).returncode == 0
    assert (tmp_path / "built").exists()


def test_the_runner_builds_though_it_is_started_with_the_landers_git_variables(
    tmp_path: Path,
) -> None:
    """nemik:W3168: with GIT_WORK_TREE set, git clone died before a build, from 12-24 on."""
    repo, sha = _pushed(tmp_path, "Gated-Tree: {tree}")
    env = _buildctl(tmp_path, 0)
    env |= {"GIT_WORK_TREE": str(repo), "GIT_DIR": str(repo / ".git")}
    bare = capture([str(SCRIPT), sha], cwd=repo, env=env)
    assert (bare.returncode, (tmp_path / "built").exists()) == (UNRUN, False)
    words = [str(RUNNER), str(SCRIPT), "HEAD", "none"]
    done = capture(words, cwd=repo, env=env)
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "built").exists()
    last = (repo / ".git" / "image-replica.last").read_text().split()
    assert last[:2] == [sha, "0"]


def test_the_script_asks_for_what_the_forge_asks_for() -> None:
    """The same file, the same argument and the same condition as .forgejo/workflows/build.yml."""
    script = SCRIPT.read_text(encoding="utf-8")
    forge = (ROOT / ".forgejo" / "workflows" / "build.yml").read_text(encoding="utf-8")
    for text in (
        f"--opt filename={CONTAINERFILE.name}",
        'grep -qx "Gated-Tree: $tree"',
        "build-arg:TESTS=$",
    ):
        assert text in script
        assert text in forge
    assert "--opt target=" not in script + forge


def test_the_script_is_executable_with_a_bash_shebang() -> None:
    """The executable bit and the shebang are set so a hook can run it."""
    assert os.access(SCRIPT, os.X_OK)
    assert SCRIPT.read_text(encoding="utf-8").startswith("#!/usr/bin/env bash\n")


def test_the_scratch_clone_is_removed_on_every_exit() -> None:
    """The EXIT trap stays, and buildctl is not exec'd, since exec would skip the trap."""
    script = SCRIPT.read_text(encoding="utf-8")
    assert "trap 'rm -rf \"$scratch\"' EXIT" in script
    assert "exec buildctl" not in script


def test_post_commit_starts_the_runner_detached_after_the_push() -> None:
    """The runner starts after the push, detached with setsid and in the background."""
    hook = (ROOT / ".githooks" / "post-commit").read_text(encoding="utf-8")
    push = hook.index("git push")
    start = hook.index("tools/image_replica_runner.sh >/dev/null 2>&1 &")
    assert push < start
    assert "setsid nohup tools/image_replica_runner.sh" in hook
    assert hook.rstrip().endswith("exit 0")
