# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W521: the commit gate is one bazel target, and the hook refuses when it cannot run.

The operator's rule (2026-10-06): a pre-commit should be a bazel build with the gate logic in a
BUILD file, so
BuildBuddy captures its logs. nemik's gate ran `bazel test //...` from a script; it is now
`//:precommit`, a
test_suite over every test (the lint, type, shell and warrant stages join it as they land). And
mtools'
principle holds: a gate refuses when it cannot run, never skips, so a missing bazel is a refused
commit that
says why.
"""

from pathlib import Path

from mikemol.procrun.proc import capture

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".githooks" / "pre-commit"
SCRIPT = ROOT / "tools" / "gate_staged.sh"
TESTS_GLOB = 'glob(["tests/test_*.py"])'


def _code(path: Path) -> list[str]:
    """Give the non-comment lines of a shell file.

    Returns:
        The stripped lines that are neither blank nor comments.

    """
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def test_the_gate_is_the_precommit_suite() -> None:
    """The gate is the precommit suite."""
    assert "bazel test //:precommit" in "\n".join(_code(SCRIPT))
    assert not [line for line in _code(SCRIPT) if "bazel test //..." in line], (
        "the gate went back to //..., which is no named target"
    )


def test_the_gate_is_rid_of_anothers_server_before_it_calls_bazel() -> None:
    """nemik:W3228: a server in another's cgroup ends with it; the gate refuses beside one."""
    code = _code(SCRIPT)
    (at,) = [i for i, line in enumerate(code) if "tools/own_server.py" in line]
    calls = [i for i, line in enumerate(code) if line.startswith("bazel ")]
    assert at < min(calls)
    assert "|| {" in code[at]
    assert "exit 1" in code[at]


def test_the_gate_replays_the_images_environment_before_the_suite() -> None:
    """W571: a clean-environment collection and an editable-style mypy run precede the suite."""
    code = "\n".join(_code(SCRIPT))
    clean = code.index("env -i PATH")
    editable = code.index('PYTHONPATH="$wt/src"')
    suite = code.index("bazel test //:precommit")
    assert clean < editable < suite
    assert "--collect-only" in code
    assert "mikemol-pycheck --ratchet" in code


def test_the_gate_rebuilds_the_wasm_and_compares_its_hash_before_the_suite() -> None:
    """W821: core.wasm is rebuilt from the staged core; a different hash refuses the commit."""
    code = "\n".join(_code(SCRIPT))
    rebuild = code.index("tools/gate_wasm.sh run")
    suite = code.index("bazel test //:precommit")
    assert rebuild < suite
    assert "-eq 3" not in code[rebuild : rebuild + 400], (
        "an absent tool is exit 7 and refuses (nemik:W2379), it never skips"
    )


def test_the_gate_checks_shell_files_and_stray_code() -> None:
    """W526: shell files and stray code under .claude/ are checked ahead of the suite."""
    code = "\n".join(_code(SCRIPT))
    shell = code.index('mikemol-shellcheck" --check-file')
    stray = code.index("ls-files --others --exclude-standard -- .claude")
    suite = code.index("bazel test //:precommit")
    assert shell < stray < suite
    assert "git ls-files" in code


# stands in for tools/gate_facts.sh, called with the gate's worktree: it says how it finds the
# lock and whether it sees the gate's marker, starts a process that only the test ends, and stops
FACTS = """#!/bin/sh
flock -n "$1.lock" true && echo free > "$1.during" || echo held > "$1.during"
echo "${GATE_LOCKED-unset}" > "$1.marker"
setsid --fork sh -c 'echo $$ > "$0.child"; exec sleep infinity' "$1" > /dev/null 2>&1
until [ -s "$1.child" ]; do sleep 0.05; done
exit 1
"""


def test_the_gates_lock_ends_with_the_gate_whatever_it_started(tmp_path: Path) -> None:
    """nemik:W3144: bazel's server outlives the gate, and one that held the lock stalled the next.

    The real script runs over a small repo whose tools/gate_facts.sh is FACTS. The process it starts
    lives until the check of the lock is done, so no load on the host changes the answer.
    MUTANTS: a lock on a descriptor of the script's own is still held after it; and a marker that a
    gate's children see would let a gate started by one of them skip the lock.
    """
    repo, wt = tmp_path / "repo", tmp_path / "wt"
    (repo / "tools").mkdir(parents=True)
    (repo / "tools" / "gate_facts.sh").write_text(FACTS, encoding="utf-8")
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q"], ["add", "-A"], [*who, "commit", "-q", "-m", "x"]):
        assert capture(["git", "-C", str(repo), *args]).returncode == 0
    env = {"PATH": "/usr/bin:/bin", "MIKEMOL_REAL_ROOT": str(repo), "GATE_WT": str(wt)}
    run = capture(["bash", str(SCRIPT)], env=env, cwd=repo)
    child = tmp_path / "wt.child"
    assert child.is_file(), run.stderr
    pid = child.read_text(encoding="utf-8").strip()
    try:
        alive = capture(["kill", "-0", pid])
        after = capture(["flock", "-n", str(tmp_path / "wt.lock"), "true"])
    finally:
        ended = capture(["kill", pid])
    assert run.returncode == 1, run.stderr
    assert (alive.returncode, ended.returncode) == (0, 0), "nothing outlived the gate"
    assert after.returncode == 0, "a process the gate started still holds its lock"
    assert (tmp_path / "wt.during").read_text(encoding="utf-8") == "held\n"
    assert (tmp_path / "wt.marker").read_text(encoding="utf-8") == "unset\n"


# stands in for tools/gate_facts.sh: it keeps what the gate had in its worktree, leaves an untracked
# file there as the real one does, and refuses with a status the gate turns into its own
SEEN = """#!/bin/sh
cat "$1/kept.txt" "$1/new.txt" > "$1.seen"
ls "$1/gone.txt" >> "$1.seen" 2>/dev/null
echo facts > "$1/.gate-facts"
exit 3
"""


def test_a_refused_gate_puts_its_worktree_back_and_names_the_tree(
    tmp_path: Path,
) -> None:
    """nemik:W3172: a refused stack stayed staged in the gate's worktree for the next run to find.

    The stack here changes a file, adds one and deletes one, and all three are undone.
    MUTANT: with no EXIT trap the worktree still holds the three changes.
    """
    repo, wt = tmp_path / "repo", tmp_path / "wt"
    (repo / "tools").mkdir(parents=True)
    (repo / "tools" / "gate_facts.sh").write_text(SEEN, encoding="utf-8")
    (repo / "kept.txt").write_text("old\n", encoding="utf-8")
    (repo / "gone.txt").write_text("x\n", encoding="utf-8")
    who = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q"], ["add", "-A"], [*who, "commit", "-q", "-m", "x"]):
        assert capture(["git", "-C", str(repo), *args]).returncode == 0
    (repo / "kept.txt").write_text("staged\n", encoding="utf-8")
    (repo / "new.txt").write_text("added\n", encoding="utf-8")
    (repo / "gone.txt").unlink()
    assert capture(["git", "-C", str(repo), "add", "-A"]).returncode == 0
    staged = capture(["git", "-C", str(repo), "write-tree"]).stdout.strip()
    env = {"PATH": "/usr/bin:/bin", "MIKEMOL_REAL_ROOT": str(repo), "GATE_WT": str(wt)}
    run = capture(["bash", str(SCRIPT)], env=env, cwd=repo)
    assert run.returncode == 1, run.stderr
    seen = (tmp_path / "wt.seen").read_text(encoding="utf-8")
    assert seen == "staged\nadded\n", "the gate did not judge the staged tree"
    left = capture(["git", "-C", str(wt), "status", "--porcelain"]).stdout.splitlines()
    assert left == ["?? .gate-facts"]
    assert (wt / "kept.txt").read_text(encoding="utf-8") == "old\n"
    assert f"the gate judged tree {staged}" in run.stderr


def test_the_suite_covers_every_test_target() -> None:
    """The suite covers every test target."""
    build = (ROOT / "BUILD.bazel").read_text()
    suite = build[build.index("test_suite(") :]
    suite = suite[: suite.index(")\n")]
    assert 'name = "precommit"' in suite
    # the suite and the macro that makes the tests take their targets from the same list, which is
    # built from the one glob of test modules (nemik:W2214: a module may be several named targets)
    assert "for src, item in TARGETS" in suite
    assert "for src, item in TARGETS" in build[: build.index("test_suite(")]
    assert TESTS_GLOB in build[: build.index("sh_test(")]


def test_the_hook_refuses_when_bazel_is_absent(tmp_path: Path) -> None:
    """The hook refuses when bazel is absent."""
    empty = tmp_path / "empty"
    empty.mkdir()
    run = capture(["/bin/sh", str(HOOK)], env={"PATH": str(empty)}, cwd=tmp_path)
    assert run.returncode == 1
    assert "bazel is not on PATH" in run.stderr
    assert "commit refused" in run.stderr


def test_the_hook_names_bazel_in_code_not_only_comments() -> None:
    """The hook names bazel in code not only comments."""
    assert any("bazel" in line for line in _code(HOOK))


GATE_SCRIPT = "tools/gate_staged.sh"


def _script(path: Path, word: str) -> None:
    """Write a gate script that says one word and succeeds, executable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/sh\necho {word}\n", encoding="utf-8")
    path.chmod(0o755)


def test_the_gate_that_runs_is_the_snapshots_not_the_real_roots(tmp_path: Path) -> None:
    """nemik:W2090: the commit that adds a gate step is gated WITH that step.

    mikemol-commit runs the hook in a snapshot of the staged tree while MIKEMOL_REAL_ROOT names the
    checkout, which holds HEAD's files. The hook exec'd the real root's gate script, so a stack
    that changed tools/gate_staged.sh was gated by the OLD one and the new step first ran on the
    next commit (it failed open for one commit: nemik:W2115). The real root here carries an old
    gate script and the snapshot a new one; the new one must be the one that runs.

    MUTANT: `exec "$real_root/tools/gate_staged.sh"` ran the real root's, printing OLD.
    """
    real = tmp_path / "real"
    snapshot = tmp_path / "snapshot"
    _script(real / GATE_SCRIPT, "OLD")
    _script(snapshot / GATE_SCRIPT, "NEW")
    (real / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    (real / ".claude").mkdir()
    (real / ".claude" / "paths-forward.json").write_text("{}\n", encoding="utf-8")
    ident = ["-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-q"], ["add", "-A"], [*ident, "commit", "-q", "-m", "x"]):
        done = capture(["git", "-C", str(real), *args])
        assert done.returncode == 0, done.stderr
    fake = tmp_path / "bin"
    _script(fake / "bazel", "bazel")
    env = {
        "PATH": f"{fake}:/usr/bin:/bin",
        "MIKEMOL_REAL_ROOT": str(real),
        "TMPDIR": str(tmp_path),
    }
    run = capture(["/bin/sh", str(HOOK)], env=env, cwd=snapshot)
    assert run.returncode == 0, run.stderr
    assert run.stdout.split() == ["NEW"]
