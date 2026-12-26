# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2379: the gate's core.wasm check names Codon by label and never skips."""

import hashlib
import os
from pathlib import Path
from typing import NamedTuple

from mikemol.procrun.proc import capture

ROOT = Path(__file__).resolve().parents[1]
GATE_WASM = ROOT / "tools" / "gate_wasm.sh"
BUILD_WASM = ROOT / "tools" / "build_wasm.sh"
GATE = ROOT / "tools" / "gate_staged.sh"
PLANTED = "external/planted+codon/bin/codon"
WASM = "wasm"
GOOD_SHA = hashlib.sha256(WASM.encode()).hexdigest()
CANNOT_RUN = 7
USAGE = 2


class Plan(NamedTuple):
    """What the stub world says: bazel's answers, the Codon's mode, the build's status, the hash."""

    cquery: str = PLANTED
    cquery_rc: int = 0
    codon_mode: int = 0o755
    build_rc: int = 0
    sha: str = GOOD_SHA


DEFAULT = Plan()


def _script(path: Path, *lines: str) -> Path:
    path.write_text("#!/bin/sh\n" + "\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _world(tmp: Path, plan: Plan = DEFAULT) -> tuple[list[str], Path, Path]:
    """Build a stub bazel, a stub output base with a planted Codon, and a worktree.

    The stub answers `info output_base` and nothing else: asking for another info key is a failure.

    Returns:
        The bazel command words, the worktree, and the output base.

    """
    exec_root = tmp / "execroot"
    codon = exec_root / PLANTED
    codon.parent.mkdir(parents=True)
    _script(codon, "exit 0")
    codon.chmod(plan.codon_mode)
    bazel = _script(
        tmp / "bazel",
        'case "$1" in',
        f"cquery) printf '%s' '{plan.cquery}'; exit {plan.cquery_rc} ;;",
        f"info) [ \"$2\" = output_base ] || exit 9; printf '%s' '{exec_root}' ;;",
        "esac",
    )
    wt = tmp / "wt"
    (wt / "tools").mkdir(parents=True)
    (wt / "src" / "nemik" / "web").mkdir(parents=True)
    (wt / "src" / "nemik" / "web" / "core.wasm.sha256").write_text(
        f"{plan.sha}  core.wasm\n", encoding="utf-8"
    )
    rc = plan.build_rc
    _script(
        wt / "tools" / "build_wasm.sh",
        'printf "%s" "$CODON" > "$(dirname "$0")/codon.seen"',
        f'[ {rc} -eq 0 ] || echo "build_wasm: a tool is not available" >&2',
        f'[ {rc} -ne 0 ] || printf {WASM} > "$1"',
        f"exit {rc}",
    )
    return [str(bazel)], wt, exec_root


def _run(words: list[str], wt: Path) -> tuple[int, str]:
    argv = ["sh", str(GATE_WASM), "run", str(wt), *words]
    done = capture(argv)
    return done.returncode, done.stderr


def _seen(wt: Path) -> str | None:
    path = wt / "tools" / "codon.seen"
    return path.read_text(encoding="utf-8") if path.exists() else None


def test_the_codon_given_to_the_build_is_the_one_bazel_names(tmp_path: Path) -> None:
    """A planted cquery answer reaches the build as CODON: the path is bazel's, no literal."""
    words, wt, exec_root = _world(tmp_path)
    status, err = _run(words, wt)
    assert (status, err) == (0, "")
    assert _seen(wt) == f"{exec_root}/{PLANTED}"


def test_bazel_is_asked_in_the_gates_worktree_with_its_facts(tmp_path: Path) -> None:
    """nemik:W3194: another directory is another output base, and no facts a new analysis.

    MUTANT: asked where the script was started, the stub says that directory.
    """
    words, wt, exec_root = _world(tmp_path)
    facts = wt / ".gate-facts"
    facts.mkdir()
    seen = tmp_path / "seen"
    asked = _script(
        tmp_path / "asked", f'echo "$PWD $*" >> "{seen}"', f'exec {words[0]} "$@"'
    )
    assert _run([str(asked)], wt) == (0, "")
    inject = f"--inject_repository=gate_facts={facts}"
    assert seen.read_text(encoding="utf-8").splitlines() == [
        f"{wt} cquery {inject} --output=files @codon//:bin/codon",
        f"{wt} info output_base",
    ]
    assert _seen(wt) == f"{exec_root}/{PLANTED}"


# the one constant of the script: the tests build under another, and what is built holds it
FIXED = "\nfixed=/var/lib/luthen/ephemeral/bazel/ns/nemik/wasm\n"
PIN = "ab" * 32
PINNED = f'    sha256 = "{PIN}",\n'
MODULE = f"""http_archive(
    name = "temurin_jre",
    sha256 = "{"cd" * 32}",
)
http_archive(
    name = "codon",
    url = "https://example.org/codon.tar.gz",
{PINNED})
"""


def _tree(tmp: Path, module: str = MODULE) -> Path:
    """Build a source tree with the real build script, and stubs for the LLVM tools.

    Returns:
        The tree.

    """
    tree = tmp / "tree"
    for name in ("tools", "wasm", "src/nemik/core"):
        (tree / name).mkdir(parents=True)
    script = BUILD_WASM.read_text(encoding="utf-8")
    assert script.count(FIXED) == 1
    ours = script.replace(FIXED, f"\nfixed={tmp}/fixed\n")
    (tree / "tools" / "build_wasm.sh").write_text(ours, encoding="utf-8")
    (tree / "MODULE.bazel").write_text(module, encoding="utf-8")
    (tree / "wasm" / "core_entry.codon").write_text("", encoding="utf-8")
    (tree / "src/nemik/core/a.py").write_text("", encoding="utf-8")
    for tool in ("llc", "wasm-ld"):
        _script(tree / tool, 'while [ "$1" != -o ]; do shift; done; cp "$3" "$2"')
    return tree


def _codon(home: Path, *more: str) -> Path:
    """Plant a Codon whose output is the paths it runs from and builds in.

    Returns:
        Its executable.

    """
    (home / "bin").mkdir(parents=True)
    lines = ['readlink -f "$0" > core_entry.ll', "pwd >> core_entry.ll", *more]
    return _script(home / "bin" / "codon", *lines)


def _asks(lock: Path, seen: Path) -> str:
    """Write the shell line of a reaper that asks for a lock and does not wait.

    Returns:
        The line, which adds `held` or `free` to a file.

    """
    return f'if flock -n "{lock}" true; then echo free; else echo held; fi >> "{seen}"'


def _build(
    tmp: Path, codon: Path, tmpdir: Path, path: str = os.environ["PATH"]
) -> tuple[int, str]:
    """Run the build with no HOME: the script stops at a variable that is not set, so it reads none.

    Returns:
        The status, and the module when it is 0, else standard error.

    """
    out = tmp / "out.wasm"
    env = {"PATH": path}
    env |= {"CODON": str(codon), "LLVM_BIN": str(tmp / "tree"), "TMPDIR": str(tmpdir)}
    done = capture(["sh", str(tmp / "tree/tools/build_wasm.sh"), str(out)], env=env)
    if done.returncode != 0:
        return done.returncode, done.stderr
    return 0, out.read_text(encoding="utf-8")


def test_the_module_is_the_same_from_any_base_and_with_any_tmpdir(
    tmp_path: Path,
) -> None:
    """nemik:W3194: a module holds the paths of its Codon and of its build directory.

    MUTANTS: Codon run in place gives each base's path; a work directory in TMPDIR gives that one's.
    """
    _tree(tmp_path)
    fixed = tmp_path / "fixed"
    want = f"{fixed}/codon/{PIN}/bin/codon\n{fixed}/build\n"
    for base in ("one", "two"):
        codon = _codon(tmp_path / base / "codon")
        for tmpdir in (tmp_path / "a", tmp_path / "b"):
            assert _build(tmp_path, codon, tmpdir) == (0, want)
    assert not (fixed / "build").exists()


def test_a_host_without_the_fixed_directory_cannot_run(tmp_path: Path) -> None:
    """Built anywhere else the module would have another hash, so it is not built at all."""
    _tree(tmp_path)
    (tmp_path / "fixed").write_text("a file is in the way", encoding="utf-8")
    status, said = _build(tmp_path, _codon(tmp_path / "one"), tmp_path)
    assert status == CANNOT_RUN
    assert "cannot be made" in said


def test_codon_is_copied_once_for_a_pin(tmp_path: Path) -> None:
    """The second build reads the same copy, and a new pin has one of its own.

    MUTANT: copied each time, the directory is another one.
    """
    tree = _tree(tmp_path)
    codon = _codon(tmp_path / "one")
    kept = tmp_path / "fixed/codon"
    assert _build(tmp_path, codon, tmp_path)[0] == 0
    first = (kept / PIN).stat()
    assert _build(tmp_path, codon, tmp_path)[0] == 0
    again = (kept / PIN).stat()
    assert (again.st_ino, again.st_ctime_ns) == (first.st_ino, first.st_ctime_ns)
    assert [path.name for path in kept.iterdir()] == [PIN]
    other = "ef" * 32
    (tree / "MODULE.bazel").write_text(MODULE.replace(PIN, other), encoding="utf-8")
    assert _build(tmp_path, codon, tmp_path)[0] == 0
    assert {path.name for path in kept.iterdir()} == {PIN, other}


def test_a_kept_codon_that_is_not_the_one_given_cannot_run(tmp_path: Path) -> None:
    """Changed after it was made, or made from another Codon under this pin: never used.

    MUTANT: uncompared, the first case builds with the changed copy.
    """
    _tree(tmp_path)
    codon = _codon(tmp_path / "one")
    assert _build(tmp_path, codon, tmp_path)[0] == 0
    kept = tmp_path / "fixed/codon" / PIN / "bin/codon"
    text = kept.read_text(encoding="utf-8")
    kept.write_text(f"{text}# changed\n", encoding="utf-8")
    status, said = _build(tmp_path, codon, tmp_path)
    assert (status, "is not the Codon at" in said) == (CANNOT_RUN, True)
    kept.write_text(text, encoding="utf-8")
    assert _build(tmp_path, codon, tmp_path)[0] == 0
    another = _codon(tmp_path / "two", "# another")
    assert _build(tmp_path, another, tmp_path)[0] == CANNOT_RUN


def test_the_lock_is_held_through_the_copy_the_compare_and_the_build(
    tmp_path: Path,
) -> None:
    """A reaper that asks for the lock is refused at each step, and has it once the build is over.

    MUTANTS: without the lock each step says free; taken after the copy, the first one does.
    """
    _tree(tmp_path)
    lock, seen = tmp_path / "fixed/lock", tmp_path / "seen"
    ask = _asks(lock, seen)
    (tmp_path / "bin").mkdir()
    for tool in ("cp", "diff"):
        _script(tmp_path / "bin" / tool, ask, 'PATH="${PATH#*:}"', f'exec {tool} "$@"')
    codon = _codon(tmp_path / "one", ask)
    path = f"{tmp_path / 'bin'}:{os.environ['PATH']}"
    assert _build(tmp_path, codon, tmp_path, path)[0] == 0
    # the copy of Codon, the compare, two copies of sources, Codon, and the stubs of llc and wasm-ld
    steps = ["copy", "compare", "core", "entry", "codon", "llc", "wasm-ld"]
    assert seen.read_text(encoding="utf-8").split() == ["held" for _ in steps]
    assert capture(["flock", "-n", str(lock), "true"]).returncode == 0


def test_a_build_that_waited_for_a_reaper_takes_the_lock_again(tmp_path: Path) -> None:
    """The directory goes after the build opens the lock file and before it has the lock.

    That is what a reaper leaves to a build that waited. The build's first `flock` does it here, so
    nothing runs beside the build and nothing is waited for.

    MUTANT: unchecked, the build holds a lock on a file that is gone, and another can lock its
    directory.
    """
    _tree(tmp_path)
    fixed, seen, gone = tmp_path / "fixed", tmp_path / "seen", tmp_path / "gone"
    codon = _codon(tmp_path / "one", _asks(fixed / "lock", seen))
    (tmp_path / "bin").mkdir()
    _script(
        tmp_path / "bin" / "flock",
        f'if [ ! -e "{gone}" ]; then mv "{fixed}" "{gone}"; fi',
        'PATH="${PATH#*:}"',
        'exec flock "$@"',
    )
    path = f"{tmp_path / 'bin'}:{os.environ['PATH']}"
    status, said = _build(tmp_path, codon, tmp_path, path)
    assert status == 0, said
    assert [item.name for item in gone.iterdir()] == ["lock"]
    assert seen.read_text(encoding="utf-8").split() == ["held"]


def test_a_module_file_without_the_pin_cannot_run(tmp_path: Path) -> None:
    """No hash for codon is no name for the copy; another archive's hash is not taken for it."""
    _tree(tmp_path, MODULE.replace(PINNED, ""))
    status, said = _build(tmp_path, _codon(tmp_path / "one"), tmp_path)
    assert status == CANNOT_RUN
    assert "names no sha256 for codon" in said


def test_a_cquery_that_fails_or_names_nothing_cannot_run(tmp_path: Path) -> None:
    """No path from bazel: exit 7 with the reason, and the build never starts."""
    for answer, rc in ((PLANTED, 1), ("", 0)):
        words, wt, _ = _world(tmp_path / f"w{rc}", Plan(cquery=answer, cquery_rc=rc))
        status, err = _run(words, wt)
        assert status == CANNOT_RUN
        assert "did not name @codon//:bin/codon" in err
        assert _seen(wt) is None


def test_a_codon_that_is_not_an_executable_file_cannot_run(tmp_path: Path) -> None:
    """The path bazel names must be executable, or the step cannot run."""
    words, wt, _ = _world(tmp_path, Plan(codon_mode=0o644))
    status, err = _run(words, wt)
    assert status == CANNOT_RUN
    assert "is not an executable file" in err
    assert _seen(wt) is None


def test_a_missing_tool_in_the_build_is_cannot_run_not_a_skip(tmp_path: Path) -> None:
    """build_wasm.sh's exit 7 is the gate step's exit 7 with its reason: never a pass."""
    words, wt, _ = _world(tmp_path, Plan(build_rc=CANNOT_RUN))
    status, err = _run(words, wt)
    assert status == CANNOT_RUN
    assert "a tool is not available" in err


def test_any_other_build_failure_or_a_different_hash_refuses(tmp_path: Path) -> None:
    """A failed build and a module that is not what the core builds are exit 1."""
    words, wt, _ = _world(tmp_path / "a", Plan(build_rc=5))
    assert _run(words, wt)[0] == 1
    words, wt, _ = _world(tmp_path / "b", Plan(sha="0" * 64))
    status, err = _run(words, wt)
    assert status == 1
    assert "is not what src/nemik/core builds" in err


def test_the_codon_mode_prints_the_path_or_cannot_run(tmp_path: Path) -> None:
    """The mode a hand run of build_wasm.sh uses."""
    words, _, exec_root = _world(tmp_path / "a")
    ok = capture(["sh", str(GATE_WASM), "codon", *words])
    assert (ok.returncode, ok.stdout) == (0, f"{exec_root}/{PLANTED}\n")
    words, _, _ = _world(tmp_path / "b", Plan(cquery_rc=1))
    assert capture(["sh", str(GATE_WASM), "codon", *words]).returncode == CANNOT_RUN


def test_a_call_without_a_mode_is_a_usage_error() -> None:
    """The script says how it is called."""
    assert capture(["sh", str(GATE_WASM)]).returncode == USAGE


def test_build_wasm_names_which_tool_is_absent_and_exits_seven(tmp_path: Path) -> None:
    """The pinned Codon and the host's LLVM are both CANNOT_RUN, each saying which."""
    path = os.environ["PATH"]
    gone = tmp_path / "nowhere"
    codon = _script(tmp_path / "codon", "exit 0")
    lost = capture(["sh", str(BUILD_WASM)], env={"PATH": path, "CODON": str(gone)})
    assert lost.returncode == CANNOT_RUN
    assert "the pinned Codon" in lost.stderr
    llvm = capture(
        ["sh", str(BUILD_WASM)],
        env={"PATH": path, "CODON": str(codon), "LLVM_BIN": str(gone)},
    )
    assert llvm.returncode == CANNOT_RUN
    assert "the host's LLVM tool" in llvm.stderr


def test_the_gate_script_calls_the_step_and_refuses_on_any_status() -> None:
    """One whole code line calls it; any nonzero status exits with it."""
    lines = GATE.read_text(encoding="utf-8").splitlines()
    code = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    call = (
        'sh tools/gate_wasm.sh run "$wt" "$admit" -- /usr/bin/bazel || wasm_status=$?'
    )
    assert code.count(call) == 1
    assert code.index(call) < code.index('exit "$wasm_status"')
    assert not [ln for ln in code if "-eq 3" in ln and "wasm" in ln]
