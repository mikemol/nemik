# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: compile one program over the package files staged beside it, with the pinned Codon.

The test of each //:codon_runs_<module> target. What it stages is the module's import cone and no
more, so a file the cone does not name is not found. The program is never run.

The compiler has a budget of CPU seconds, set on the compiler's process: bazel's server starts the
tests, so a limit on whoever ran bazel would not reach it, and bazel's timeout counts wall time.
NOT BOUNDED: the sum. A helper the compiler starts inherits the budget and counts from zero.

    python3 tools/codon_compile.py CODON PROGRAM [SRC]
"""

import resource
import signal
import sys
import tempfile
from pathlib import Path

from codon_census import first_error, stage
from mikemol.procrun.proc import capture

# a program took 7 to 16 s of wall time beside a gate (2026-12-26), most of it Codon's own start
CPU_SECONDS = 180
LIMITED = 'ulimit -S -t "$0" && exec "$@"'


def main(argv: list[str] | None = None, budget: int = CPU_SECONDS) -> int:
    """Compile the program.

    Args:
        argv: The compiler, the program, and the directory holding the nemik package (src).
        budget: The CPU seconds the compiler may use.

    Returns:
        0 when Codon accepts it, else 1 with its first error on standard error, or with the budget
        when it was stopped for that.

    """
    codon, program, *rest = sys.argv[1:] if argv is None else argv
    # nemik:W762, W962: Codon aborts on some programs, and an abort must leave no core file
    resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp) / "tree"
        stage(Path(rest[0] if rest else "src"), tree, strip=True)
        copy, out = tree / "calls.py", tree / "out"
        copy.write_bytes(Path(program).read_bytes())
        build = [str(Path(codon).absolute()), "build", "-o", str(out), str(copy)]
        done = capture(["/bin/sh", "-c", LIMITED, str(budget), *build], cwd=tree)
    if done.returncode == -signal.SIGXCPU:
        sys.stderr.write(f"{program}: Codon stopped after {budget} CPU seconds\n")
    elif done.returncode != 0:
        sys.stderr.write(f"{program}: Codon refuses it: {first_error(done.stderr)}\n")
    return int(done.returncode != 0)


if __name__ == "__main__":
    raise SystemExit(main())
