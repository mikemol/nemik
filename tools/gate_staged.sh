#!/usr/bin/env bash
# nemik:W374: run the gate over the STAGED tree (the index), never the working tree, in a persistent
# worktree at a FIXED path. bazel keys its output base (cache and server) on the workspace path, so a
# fixed path stays warm across commits; gating in a fresh snapshot each time would start a new bazel
# server with a cold cache per commit (the host-memory problem of 2026-10-12). Modelled on
# linux-sources' tools/gate_staged.sh.
#
# Under mikemol-commit's isolated run the hook's cwd is a snapshot (tracked files only, no .git), so
# MIKEMOL_REAL_ROOT names the real checkout and every git call goes through it. Unset, the real root
# is this checkout.
#
#   tools/gate_staged.sh        gate the index;  GATE_WT overrides the worktree path (tests)
set -o pipefail

real_root="${MIKEMOL_REAL_ROOT:-$(git rev-parse --show-toplevel)}" || exit 1
wt="${GATE_WT:-$(dirname "$real_root")/.nemik-gate-wt}"

# One gate at a time in the shared worktree. nemik:W3144: flock holds the lock around the whole script and
# --close keeps it from every child: bazel starts a server that outlives the gate, and a server that
# inherited the lock kept the next gate waiting until it quit (mtools:W2367 met the same on 2026-11-08).
if [ "${GATE_LOCKED:-}" != "$wt.lock" ]; then
    GATE_LOCKED="$wt.lock" exec flock --close "$wt.lock" bash "$0" "$@"
fi
unset GATE_LOCKED # it says that this process has the lock, so nothing this gate starts may see it

# Under a hook git exports its repo env, GIT_INDEX_FILE relative to the checkout. That index is the
# one to gate (under `git commit <paths>` it is a temporary index), so capture it, then clear git's
# env so the worktree's calls see their own repository.
idx="${GIT_INDEX_FILE:-}"
if [ -n "$idx" ]; then
    case "$idx" in /*) ;; *) idx="$real_root/$idx" ;; esac
else
    idx="$(git -C "$real_root" rev-parse --git-path index)" || exit 1
    case "$idx" in /*) ;; *) idx="$real_root/$idx" ;; esac
fi
unset GIT_INDEX_FILE GIT_DIR GIT_WORK_TREE GIT_PREFIX GIT_OBJECT_DIRECTORY

if [ ! -e "$wt/.git" ]; then
    git -C "$real_root" worktree add --detach "$wt" HEAD >/dev/null || exit 1
fi
head_sha="$(git -C "$real_root" rev-parse HEAD)" || exit 1
git -C "$wt" checkout --quiet --detach --force "$head_sha" || exit 1
git -C "$wt" clean -fdxq -e 'bazel-*' -e .venv || exit 1
tree="$(GIT_INDEX_FILE="$idx" git -C "$real_root" write-tree)" || exit 1
# nemik:W3172: however the gate ends, its worktree goes back to HEAD's files while the lock is still held. A
# refused stack stayed staged in it, and the next run there had to work out whose files they were. Untracked
# files (.gate-facts, the caches) stay. The staged tree is an object in the repository: its sha is said, so a
# refusal can still be looked at. A trap that does not call exit leaves the gate's own status as it was.
trap 'if git -C "$wt" checkout --quiet --detach --force "$head_sha"; then
    echo "gate_staged: $wt is back at $head_sha; the gate judged tree $tree" >&2
else
    echo "gate_staged: $wt could NOT be put back at $head_sha: it still holds tree $tree" >&2
fi' EXIT
git -C "$wt" read-tree --reset -u "$tree" || exit 1
# nemik:W2344: the git facts the cached bazel checks judge (tools/gate_facts.sh), written from the STAGED
# tree object into this worktree and stamped with its sha, never from the live checkout. A bazel test
# cannot run git, so git's answers arrive as declared inputs. Nothing here judges anything.
sh "$wt/tools/gate_facts.sh" "$wt" "$tree" "$head_sha" || exit 1

# nemik:W733: every bazel call below goes through mtools' admission (mikemol-bazel-admit), which holds
# memory for it and prints the hold line; `bazel` is this function, /usr/bin/bazel the real one.
admit="$real_root/.venv/bin/mikemol-bazel-admit"
[ -x "$admit" ] || { echo "gate_staged: $admit is missing; bazel runs only through admission" >&2; exit 1; }
# nemik:W2345: every build and test call carries the facts repository (--inject_repository), not only the
# verdict call: a call without it would change the module's inputs and re-analyze everything again.
bazel() {
    local sub="$1"
    shift
    case "$sub" in
    build | test) "$admit" -- /usr/bin/bazel "$sub" "--inject_repository=gate_facts=$wt/.gate-facts" "$@" ;;
    *) "$admit" -- /usr/bin/bazel "$sub" "$@" ;;
    esac
}

cd "$wt" || exit 1
# nemik:W3228: a server that somebody else's command started may be stopped with that command's scope, in the
# middle of this gate. It goes first; one that lives where this gate does stays, with its analysis.
"$real_root/.venv/bin/python3" "$wt/tools/own_server.py" "$wt" "$admit" -- /usr/bin/bazel >&2 || { echo "gate_staged: another's bazel server could not be shut down: commit refused" >&2; exit 1; }
# The tree's .venv is a bazel output, never tracked, and some checks run it by path (paper.toml's
# `claim:` check is `.venv/bin/python3 checks/claims.py`): build it here as the checkout has it.
bazel build //:.venv --show_result=0 --noshow_progress || exit 1
ln -sfn bazel-bin/.venv .venv || exit 1
# nemik:W2345: the git-fed checks (named inputs, wheels, the working card) are build actions over the facts
# written above, judged first because they are cheap and fail early. Each writes a JSON verdict and the
# aggregate test //:gate_checks_verdict shows a failing one in BuildBuddy; the gate's own status comes from
# the verdicts' state field (tools/gate_verdict.py status): 1 when a judgment found problems, 7 when the
# tree was not judged (a verdict missing, unparseable, of an unknown state, or stamped for another tree or
# HEAD; a build that never ran reads the same), 0 when all hold. A test run that failed with every verdict
# ok is still a refusal.
verdict_rc=0
bazel test //:gate_checks_verdict --noshow_progress || verdict_rc=$?
verdict_status=0
.venv/bin/python3 tools/gate_verdict.py status "$wt/bazel-bin/gate_verdicts" "$tree" "$head_sha" || verdict_status=$?
if [ "$verdict_status" -ne 0 ]; then
    echo "gate_staged: a git-fed check did not hold (status $verdict_status: 1 refused, 7 not judged): commit refused" >&2
    exit "$verdict_status"
fi
if [ "$verdict_rc" -ne 0 ]; then
    echo "gate_staged: the git-fed verdict test failed with every verdict ok (bazel status $verdict_rc): commit refused" >&2
    exit 1
fi
# nemik:W421: the registries a change must also update (a new command's SKILL.md row and workflows
# entry, a shape's SKILL.md row, an architecture claim's projection) fail in seconds here, before the
# whole suite: W365 and W400 each spent two ~10-minute gate rounds finding them one at a time.
fast=(//:test_skill //:test_workflows //:test_architecture)
if ! bazel test "${fast[@]}" --noshow_progress; then
    echo "gate_staged: a registry check FAILED (fast pass, before the full suite): commit refused" >&2
    exit 1
fi
# nemik:W571: the image's test stage runs plain pytest with none of Bazel's NEMIK_* variables and the
# project installed editable. Two commits passed the Bazel gate and failed there on 2026-10-16 (a test
# module read os.environ["NEMIK_CODON"] at import: collection error; mypy reached src/nemik/x.py by path
# and by import: "Source file found twice"). Replay both here in seconds, on the staged tree.
if ! out=$(env -i PATH="$PATH" HOME="$HOME" .venv/bin/python3 -m pytest --collect-only -q tests 2>&1); then
    printf '%s\n' "$out" | tail -n 30 >&2
    echo "gate_staged: a test module does not collect without Bazel's environment (the image's test stage would exit 2): commit refused" >&2
    exit 1
fi
# nemik:W536: the fleet's ratchet (mtools:W1485/W1794), ruff and mypy against ruff-baseline.json and
# mypy-baseline.json; exit 4 on a rise, 7 when nothing could be judged.
if ! out=$(env PYTHONPATH="$wt/src" .venv/bin/mikemol-pycheck --ratchet "$wt" 2>&1); then
    printf '%s\n' "$out" | tail -n 30 >&2
    echo "gate_staged: the ratchet fails with the package importable from src (the image installs it editable): commit refused" >&2
    exit 1
fi
# nemik:W2088: a registered ratchet may rise only with a declared rebaseline (rebaselines.json). The
# pycheck step above and the Codon census compare with the tree's own baseline file, so a change that
# adds a finding with its baseline entry passed them. This compares the staged ratchet files with
# HEAD's and fails closed (a git or tool failure is a refusal). Rises outside ruff and mypy were
# unenforced before (github-14's cold review of the W2077 stack, D1).
if ! out=$(.venv/bin/python3 tools/rebaselines_gate.py --root "$real_root" --head "$head_sha" --tree "$wt" 2>&1); then
    printf '%s\n' "$out" | tail -n 30 >&2
    echo "gate_staged: a ratchet rose with no declared rebaseline (rebaselines.json), or the check could not run: commit refused" >&2
    exit 1
fi
# nemik:W3177: an entry leaves codon-runs.json only when its function compiles. A test sees one tree, so it
# cannot see that an entry left while its function was changed to one that no call can be written for: this
# compares with HEAD's file, and refuses when git cannot give it.
if ! out=$(.venv/bin/python3 tools/codon_runs.py --root "$wt" --since "$head_sha" 2>&1); then
    printf '%s\n' "$out" | tail -n 30 >&2
    echo "gate_staged: codon-runs.json lost an entry that does not compile, or the check could not run: commit refused" >&2
    exit 1
fi
# nemik:W2208: a test leaves wide-tests.json only when it is narrow. One that the rules came to refuse stays
# listed: without this its leaving would count as a fall, and nothing had been narrowed.
if ! out=$(.venv/bin/python3 tools/narrow_tests.py --root "$wt" --since "$head_sha" 2>&1); then
    printf '%s\n' "$out" | tail -n 30 >&2
    echo "gate_staged: wide-tests.json lost a test that is not narrow, or the check could not run: commit refused" >&2
    exit 1
fi
# nemik:W1027 (the pilot for mtools:W1928): send nemik's ratchet values as mikemol.ratchet.value, one
# gauge per ratchet file per gate run, so the pace (W987) is computable from the store. NOTHING HERE CAN
# CHANGE THE VERDICT: an absent tool or a failed send is said and ignored. The name is the repo's own,
# never the snapshot directory's (which labelled every series `tree`), and the census reads the tree
# being gated. The tools come from nemik's own vendored mtools wheels (mikemol-ratchet, mikemol-hooks).
emit_tool="$wt/.venv/bin/mikemol-ratchet-emit"
if [ -x "$emit_tool" ]; then
    RATCHET_BIN="$wt/.venv/bin/mikemol-ratchet" "$emit_tool" "$(basename "$real_root")" "$wt" || echo "gate_staged: mikemol-ratchet-emit failed; no ratchet values sent" >&2
else
    echo "gate_staged: mikemol-ratchet-emit is not in the gate's venv; no ratchet values sent" >&2
fi
# nemik:W821: the page's wasm is built from Python by tools/build_wasm.sh and committed with its hash
# (docs/wasm-pipeline.md). Rebuild it from the staged tree and compare: a core change without its
# rebuilt core.wasm, or a hand edit of the binary, is refused. nemik:W2379: the step is tools/gate_wasm.sh,
# which names the pinned Codon by label (bazel's cquery of @codon//:bin/codon, here in the gate's own
# worktree and output base, nemik:W3194) and NEVER skips: a tool it needs that is not there (the pinned
# Codon, or the host's llc or wasm-ld) is exit 7, CANNOT_RUN, and the gate refuses on it like on 1.
if [ -f tools/build_wasm.sh ]; then
    wasm_status=0
    sh tools/gate_wasm.sh run "$wt" "$admit" -- /usr/bin/bazel || wasm_status=$?
    if [ "$wasm_status" -ne 0 ]; then
        echo "gate_staged: the core.wasm check did not hold (status $wasm_status: 1 refused, 7 not run): commit refused" >&2
        exit "$wasm_status"
    fi
fi
# nemik:W866: a Containerfile that cannot be converted ships no image and shows only hours later as a
# missing one (nemik:W865). When the commit changes the Containerfile or the workflow that builds it,
# solve it here with BuildKit (seconds, the gated path). nemik:W2382: the step never skips. A host with no
# buildctl or no daemon answering it cannot run the check: exit 7 (CANNOT_RUN), and the gate refuses on
# it like on a failed solve (1), because a skip that exits 0 reports nothing wrong while checking nothing.
solve_needed=0
while IFS= read -r f; do
    case "$f" in
    Containerfile | .forgejo/workflows/build.yml) solve_needed=1 ;;
    *) ;;
    esac
done < <(git -C "$real_root" diff --name-only "$head_sha" "$tree")
if [ "$solve_needed" -eq 1 ]; then
    solve_status=0
    solve_out=$(sh tools/image_solve.sh "$wt" 2>&1) || solve_status=$?
    if [ "$solve_status" -ne 0 ]; then
        printf '%s\n' "$solve_out" | tail -n 30 >&2
        echo "gate_staged: the Containerfile solve did not hold (status $solve_status: 1 failed, 7 not run): the image build would fail: commit refused" >&2
        exit "$solve_status"
    fi
fi
# nemik:W526: every tracked shell file passes the shell checker (the edit hook checks only what an
# agent edits), and no code sits untracked under .claude/ (asked of the real checkout: the staged
# worktree above was cleaned of untracked files).
while IFS= read -r f; do
    case "$f" in
    *.sh | .githooks/*)
        if ! "$real_root/.venv/bin/mikemol-shellcheck" --check-file "$f"; then
            echo "gate_staged: $f fails the shell checker: commit refused" >&2
            exit 1
        fi
        ;;
    *) ;;
    esac
done < <(git ls-files)
stray="$(git -C "$real_root" ls-files --others --exclude-standard -- .claude | grep -E '[.](py|rego|sh)$' || true)"
if [ -n "$stray" ]; then
    printf '%s\n' "$stray" >&2
    echo "gate_staged: untracked code under .claude/ (commit it or remove it): commit refused" >&2
    exit 1
fi
# nemik:W521: the gate is one bazel target, //:precommit (a test_suite over every test; the lint, type,
# shell and warrant stages join it as they land), so BuildBuddy captures its logs as one invocation.
# nemik:W1193: the build events go to a local file too, for mikemol-gate-targets below, which sends each
# freshly run target's CPU seconds so luthen's gate cost carries nemik. The send is best effort and
# cannot change the verdict: the gate's own exit status is read before it and kept after it.
bep="$(mktemp)"
gate_rc=0
bazel test //:precommit --noshow_progress --build_event_json_file="$bep" || gate_rc=$?
targets_tool="$wt/.venv/bin/mikemol-gate-targets"
# The worktree's venv link may not carry the tool when the gate ends; the real root's built venv does.
[ -x "$targets_tool" ] || targets_tool="$real_root/.venv/bin/mikemol-gate-targets"
if [ -x "$targets_tool" ] && [ -s "$bep" ]; then
    testlogs="$(bazel info bazel-testlogs 2>/dev/null)" || testlogs=""
    if [ -n "$testlogs" ]; then
        "$targets_tool" nemik "$bep" "$testlogs" || echo "gate_staged: mikemol-gate-targets failed; no measurements sent" >&2
    fi
else
    echo "gate_staged: mikemol-gate-targets not built or no build events; no measurements sent" >&2
fi
rm -f "$bep"
if [ "$gate_rc" -eq 0 ]; then
    echo "gate_staged: green on the staged tree ($wt)" >&2
    exit 0
fi
echo "gate_staged: the gate FAILED on the staged tree ($wt): commit refused" >&2
exit 1
