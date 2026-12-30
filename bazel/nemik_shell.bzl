"""The git hooks and the shell files of tools, named (nemik:W2157, the same ruling).

Names come from `git ls-files .githooks tools`, the hooks and tools' .sh files. Adding or removing a
file is a reviewed edit of this list. tools/nemik_src.py --write regenerates it and
a run without it fails when the list is stale (nemik:W2087).
"""

SHELL_FILES = [
    ".githooks/commit-msg",
    ".githooks/post-commit",
    ".githooks/pre-commit",
    ".githooks/pre-push",
    "tools/build_wasm.sh",
    "tools/codon_probe_file.sh",
    "tools/gate_facts.sh",
    "tools/gate_run1.sh",
    "tools/gate_staged.sh",
    "tools/gate_verdict.sh",
    "tools/gate_wasm.sh",
    "tools/image_replica.sh",
    "tools/image_replica_runner.sh",
    "tools/image_solve.sh",
    "tools/pipe_repro.sh",
    "tools/presubmit.sh",
    "tools/pycheck_file.sh",
    "tools/render-check.sh",
    "tools/shellcheck_file.sh",
]
