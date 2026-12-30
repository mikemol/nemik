# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2242: the shell and Codon checks of ONE file are bazel targets that cannot pass silently.

Beside //:pycheck_file (nemik:W2055): //:shellcheck_file runs the built venv's mikemol-shellcheck on
each path, and //:codon_probe_file compiles and runs each file with the pinned @codon. The witnesses
are a file each check refuses and one it admits, and the scripts' own shape (the console script and
never a module form, no fetch of a compiler, an execute bit).
"""

import os
from pathlib import Path

import installed
import pytest
from mikemol.procrun.proc import capture

HERE = Path(__file__).parent.parent
SHELL = HERE / "tools" / "shellcheck_file.sh"
CODON = HERE / "tools" / "codon_probe_file.sh"
BAD_SHELL = "#!/bin/sh\necho $1\n"
GOOD_SHELL = '#!/bin/sh\necho "$1"\n'
FINDINGS = 1
GOOD_PYTHON = "print(2 + 3)\n"
BAD_PYTHON = "def f(:\n    pass\n"
WAIT = 600


def _code(path: Path) -> list[str]:
    """Give a script's lines that are not comments.

    Returns:
        The command lines.

    """
    return [
        line
        for line in path.read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    ]


def test_both_targets_are_declared_over_their_scripts() -> None:
    """The BUILD file names each target, its script and what it runs on."""
    build = (HERE / "BUILD.bazel").read_text(encoding="utf-8")
    shell = build[build.index('name = "shellcheck_file"') :]
    assert 'srcs = ["tools/shellcheck_file.sh"]' in shell
    assert '":.venv"' in shell
    probe = build[build.index('name = "codon_probe_file"') :]
    assert 'srcs = ["tools/codon_probe_file.sh"]' in probe
    assert "@codon//:bin/codon" in probe
    assert "rlocationpath" in probe


def test_the_shell_script_runs_the_console_script_on_each_path() -> None:
    """It calls mikemol-shellcheck --check-file per path and returns a nonzero status."""
    text = SHELL.read_text(encoding="utf-8")
    assert '"$venv/bin/mikemol-shellcheck" --check-file "$path"' in text
    assert "status=$?" in text
    assert 'exit "$status"' in text
    assert not any("-m mikemol.hooks" in line for line in _code(SHELL))


def test_the_codon_script_runs_the_pinned_compiler_and_fetches_nothing() -> None:
    """It runs the staged binary, never mikemol-codon-probe (a download and a sibling checkout)."""
    commands = _code(CODON)
    assert any('"$codon" run "$path"' in line for line in commands)
    assert not any("mikemol-codon-probe" in line for line in commands)
    assert not any("curl" in line or "wget" in line for line in commands)


def test_both_scripts_are_executable() -> None:
    """A bazel run executes the script directly, so each carries an execute bit."""
    assert SHELL.stat().st_mode & 0o111
    assert CODON.stat().st_mode & 0o111


def test_the_shell_check_refuses_a_file_with_a_finding_and_admits_a_clean_one(
    tmp_path: Path,
) -> None:
    """Hold that the console script the wrapper runs refuses a finding and admits a clean file.

    This runs the console script and not the wrapper: the wrapper's status loop and venv wiring are
    read as text above and were run as `bazel run //:shellcheck_file` (nemik:W2242 R1). A wrapper
    that ignored the status would NOT fail this test.
    """
    bad, good = tmp_path / "bad.sh", tmp_path / "good.sh"
    bad.write_text(BAD_SHELL, encoding="utf-8")
    good.write_text(GOOD_SHELL, encoding="utf-8")
    script, env = installed.script("mikemol-shellcheck"), installed.bin_env()[1]
    refused = capture([*script, "--check-file", str(bad)], env=env, timeout=WAIT)
    assert refused.returncode == FINDINGS, refused.stdout + refused.stderr
    admitted = capture([*script, "--check-file", str(good)], env=env, timeout=WAIT)
    assert admitted.returncode == 0, admitted.stdout + admitted.stderr


def test_the_codon_script_refuses_a_rejected_file_and_admits_a_program(
    tmp_path: Path,
) -> None:
    """The wrapper, given the staged compiler, exits nonzero for a syntax error and 0 for a run."""
    staged = os.environ.get("NEMIK_CODON")
    if not staged:
        pytest.skip("the pinned Codon comes from bazel (@codon, nemik:W2242)")
    bad, good = tmp_path / "bad.py", tmp_path / "good.py"
    bad.write_text(BAD_PYTHON, encoding="utf-8")
    good.write_text(GOOD_PYTHON, encoding="utf-8")
    # RUNFILES_DIR is "/", so the script's runfiles path, given absolute here, becomes "//<path>"
    env = {
        **os.environ,
        "RUNFILES_DIR": "/",
        "BUILD_WORKSPACE_DIRECTORY": str(tmp_path),
    }
    codon = str(Path(staged).resolve())
    admitted = capture([str(CODON), codon, str(good)], env=env, timeout=WAIT)
    assert admitted.returncode == 0, admitted.stderr
    assert admitted.stdout.strip() == "5"
    refused = capture([str(CODON), codon, str(bad)], env=env, timeout=WAIT)
    assert refused.returncode != 0
