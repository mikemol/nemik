# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2346: what the pre-commit hook does itself, run for real in a throwaway repository.

The hook once made three checks in shell: the named-inputs lists, the working card and the untracked
wheels. They are the gate's (nemik:W2345), and tests/test_hook_facts.py, test_gate_facts.py and
test_gate_verdict.py hold them. What stays is what must run before bazel can: find the checkout
(MIKEMOL_REAL_ROOT, else `git rev-parse`, refusing when git cannot say), hand it to
tools/gate_staged.sh, and carry that script's verdict to `git commit`. The gate script here is a
stand-in that says it was reached and exits as told. NOT EXERCISED: the real bazel, the real gate.
"""

import os
import shlex
import shutil
from pathlib import Path

from mikemol.procrun.proc import capture

HOOK = Path(__file__).parent.parent / ".githooks" / "pre-commit"
REFUSED = 1
REACHED = "gate reached for "
IDENTITY = ["-c", "user.name=t", "-c", "user.email=t@t"]


def _git(repo: Path, *args: str) -> str:
    done = capture(["git", "-C", str(repo), *args])
    assert done.returncode == 0, done.stderr
    return done.stdout


def _gate(root: Path, name: str, status: int) -> None:
    """Write a stand-in gate script that says its name and the checkout it was handed.

    It leaves a file of its name in that checkout too, for who cannot read what it says.
    """
    (root / "tools").mkdir(parents=True)
    gate = root / "tools" / "gate_staged.sh"
    said = f'echo "{name}: {REACHED}$MIKEMOL_REAL_ROOT" >&2'
    left = f': >"$MIKEMOL_REAL_ROOT/{name}.reached"'
    gate.write_text(f"#!/bin/sh\n{said}\n{left}\nexit {status}\n", encoding="utf-8")
    gate.chmod(0o755)


def _repo(tmp: Path, gate_exit: int = 0) -> Path:
    """Make a repository with a staged file, whose gate exits as told.

    Returns:
        The repository.

    """
    repo = tmp / "repo"
    _gate(repo, "checkout", gate_exit)
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-A")
    return repo


def _env(tmp: Path) -> dict[str, str]:
    """Build the hook's environment, with a stand-in bazel first on PATH.

    Returns:
        The environment, with no MIKEMOL_REAL_ROOT and no hook snapshot.

    """
    bindir = tmp / "bin"
    bindir.mkdir()
    bazel = bindir / "bazel"
    bazel.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    bazel.chmod(0o755)
    env = dict(os.environ, PATH=f"{bindir}:{os.environ['PATH']}")
    for name in ("NEMIK_HOOK_SNAPSHOT", "MIKEMOL_REAL_ROOT"):
        env.pop(name, None)
    return env


def _install(tmp: Path) -> Path:
    """Copy the hook, executable, to a directory of its own, as `core.hooksPath` reads it.

    Returns:
        The hooks directory.

    """
    hooks = tmp / "hooks"
    hooks.mkdir()
    installed = hooks / "pre-commit"
    shutil.copy(HOOK, installed)
    installed.chmod(0o755)
    return hooks


def _commit(repo: Path, hooks: Path, env: dict[str, str]) -> int:
    """Run `git commit` with the hook installed where git looks for it.

    Returns:
        The commit's exit status.

    """
    path = ["-c", f"core.hooksPath={hooks}"]
    argv = ["git", "-C", str(repo), *IDENTITY, *path, "commit", "-q", "-m", "x"]
    return capture(argv, env=env).returncode


def test_the_hook_finds_the_checkout_and_hands_it_to_the_gate(tmp_path: Path) -> None:
    """With no MIKEMOL_REAL_ROOT the checkout is git's top level."""
    repo = _repo(tmp_path)
    done = capture(["sh", str(HOOK)], cwd=repo, env=_env(tmp_path))
    assert done.returncode == 0, done.stderr
    assert f"{REACHED}{repo.resolve()}\n" in done.stderr


def test_the_snapshots_gate_is_handed_the_checkout_and_not_the_snapshot(
    tmp_path: Path,
) -> None:
    """Under mikemol-commit the cwd is a snapshot, and MIKEMOL_REAL_ROOT names the checkout.

    That the snapshot's gate is the one that runs is test_precommit_gate's to hold (nemik:W2090).
    MUTANT: handing on the cwd gives the gate a directory with no index to judge.
    """
    repo = _repo(tmp_path)
    plain = tmp_path / "plain"
    _gate(plain, "snapshot", 0)
    env = _env(tmp_path)
    env["MIKEMOL_REAL_ROOT"] = str(repo)
    done = capture(["sh", str(HOOK)], cwd=plain, env=env)
    assert done.returncode == 0, done.stderr
    assert done.stderr == f"snapshot: {REACHED}{repo}\n"


def test_a_failing_rev_parse_refuses_naming_the_cause(tmp_path: Path) -> None:
    """MUTANT: without the refusal the gate runs against a path that is not the checkout."""
    repo = _repo(tmp_path)
    env = _env(tmp_path)
    shim = tmp_path / "bin" / "git"
    fails = 'for a in "$@"; do [ "$a" = rev-parse ] && exit 128; done'
    real = shlex.quote(str(shutil.which("git")))
    shim.write_text(f'#!/bin/sh\n{fails}\nexec {real} "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
    done = capture(["sh", str(HOOK)], cwd=repo, env=env)
    assert done.returncode == REFUSED
    assert "the checkout cannot be found" in done.stderr
    assert REACHED not in done.stderr


def test_git_makes_no_commit_when_the_gate_refuses(tmp_path: Path) -> None:
    """nemik:W2332: through `git commit` itself, with the hook where git looks for hooks.

    MUTANTS: a hook that goes on after the gate loses the gate's status; one that dies before it
    refuses as well, and the gate was never asked.
    """
    repo = _repo(tmp_path, gate_exit=1)
    assert _commit(repo, _install(tmp_path), _env(tmp_path)) != 0
    assert (repo / "checkout.reached").exists()
    head = capture(["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"])
    assert head.returncode != 0


def test_git_makes_the_commit_when_the_gate_passes(tmp_path: Path) -> None:
    """The control of the case above: the same repository, with a gate that exits 0."""
    repo = _repo(tmp_path)
    assert _commit(repo, _install(tmp_path), _env(tmp_path)) == 0
    assert _git(repo, "log", "--format=%s").strip() == "x"
