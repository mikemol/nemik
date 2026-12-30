#!/bin/bash
# nemik:W2242: bazel run //:codon_probe_file -- FILE [FILE ...]: compile and run each file with the PINNED
# Codon (the @codon archive in MODULE.bazel, staged as data), and say what it said. The first argument of
# this script is the Codon binary's runfiles path, given by the target's args, so no position in MODULE.bazel
# is named here. It does not run mikemol-codon-probe: that tool downloads a Codon on first use and reads the
# pin from a sibling checkout's MODULE.bazel, two things this repository's builds do not do (a pin is an
# input, never a fetch, and no path names a peer's tree). The compiler's exit status for the last failing
# file is returned, so 0 means every file compiled and ran. A core file is limited to one byte (a rejected
# construct can abort the compiler, and a core handler pages a host watcher; 0 would still invoke it).
set -eu
codon="${RUNFILES_DIR:-$0.runfiles}/$1"
shift
[ -x "$codon" ] || { echo "codon_probe_file: the pinned Codon is not staged at $codon" >&2; exit 1; }
cd "${BUILD_WORKSPACE_DIRECTORY:-.}" || exit 1
ulimit -Sc 1 2>/dev/null || true
status=0
for path in "$@"; do
    "$codon" run "$path" || status=$?
done
exit "$status"
