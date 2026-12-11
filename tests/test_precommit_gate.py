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
