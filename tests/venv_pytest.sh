#!/bin/sh
# nemik:W103: every test runs under the built //:.venv's own interpreter (operator: "bazel builds
# the .venv ... That .venv is then a build input for everything subsequent"), so what is tested is
# what is installed, not a py_test's per-target import path. mtools' mutate_check.sh pattern:
# invoke the venv through its bin/ path (that is what sets sys.prefix), and name the staged
# toolchain with PYTHONHOME, since bazel resolves the interpreter symlink at staging.
set -eu
# nemik:W1044: a target that Bazel runs in shards must say it can (tests/conftest.py keeps its share)
if [ -n "${TEST_SHARD_STATUS_FILE:-}" ]; then touch "$TEST_SHARD_STATUS_FILE"; fi
# nemik:W2208: a narrow test names the venv without nemik, and imports nemik from the files it was given
venv="${RUNFILES_DIR:-$TEST_SRCDIR}/_main/${TEST_VENV:-.venv}"
[ -x "$venv/bin/python3" ] || { echo "venv_pytest: $venv/bin/python3 not staged" >&2; exit 1; }
if [ -n "${TEST_VENV:-}" ]; then
    export PYTHONPATH="${RUNFILES_DIR:-$TEST_SRCDIR}/_main/src"
fi
PYTHONHOME="${RUNFILES_DIR:-$TEST_SRCDIR}/$(cat "$venv/pythonhome.runfiles")"
export PYTHONHOME
# nemik:W3297: nemik takes its scratch directory from TMPDIR and guesses none; TEST_TMPDIR is bazel's own
export TMPDIR="${TMPDIR:-$TEST_TMPDIR}"
exec "$venv/bin/python3" -m pytest -p no:cacheprovider -q "$@"
