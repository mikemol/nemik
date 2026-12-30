#!/bin/sh
# nemik:W2242: bazel run //:shellcheck_file -- PATH [PATH ...]: the shell verdict on named files.
# The built //:.venv's own mikemol-shellcheck runs --check-file on each (as pycheck_file.sh runs
# mikemol-pycheck), from the workspace, so PATHs are written relative to it. Exit 0 means every file is
# clean (or not shell), 1 means findings, 2 means the file could not be looked at (never read as clean:
# the console script's own rule); the last nonzero status is returned. It runs the console script, not
# a `python -m` form of the module, which can print nothing and exit 0 (the false pass found on W2055).
set -eu
venv="${RUNFILES_DIR:-$0.runfiles}/_main/.venv"
[ -x "$venv/bin/mikemol-shellcheck" ] || { echo "shellcheck_file: $venv/bin/mikemol-shellcheck not staged" >&2; exit 1; }
PYTHONHOME="${RUNFILES_DIR:-$0.runfiles}/$(cat "$venv/pythonhome.runfiles")"
export PYTHONHOME
cd "${BUILD_WORKSPACE_DIRECTORY:-.}" || exit 1
status=0
for path in "$@"; do
    "$venv/bin/mikemol-shellcheck" --check-file "$path" || status=$?
done
exit "$status"
