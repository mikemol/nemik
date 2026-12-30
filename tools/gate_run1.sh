#!/usr/bin/env bash
# nemik:W3223: the run before the gate. It puts a commit's files in the gate's worktree, under the gate's lock,
# runs the tests that the commit reaches, and puts the worktree back. bazel then holds their results for the gate
# itself. It judges a commit and lands nothing.
#
#   tools/gate_run1.sh COMMIT LOG [LABEL..]    LABEL is one more bazel target, such as //:precommit for them all
#   DRY=1 tools/gate_run1.sh COMMIT LOG        print the targets and run nothing
#   ONLY=1 tools/gate_run1.sh COMMIT LOG LABEL..   run these targets alone (nemik:W3276), to ask one cheap question
#                                              before a whole run. It is NO VERDICT on the commit, and says so
#
# THE STATUS IS BAZEL'S WHEN BAZEL RAN THE TESTS. The copy of this that lived in a session's scratch folder ended
# with 0 on a red run (2026-12-26, bazel exit 3), as its last line was an echo. What this script finds by itself
# has a code that bazel does not use, and the last line on stdout says which it was:
#   0 to 49  BAZEL rc=N      the tests' own status (0 is a pass, and then everything below held too)
#   70       INPUTS-FAILED   the tests passed, and a file is not named in the build's lists
#   71       IMAGE-FAILED    the tests passed, and the image does not solve
#   72       NO-TARGETS      the list of tests could not be made, or bazel cannot resolve a target; no test ran
#   75       CANNOT-RUN      the gate has the worktree, or it is not clean, or git cannot give the commit
#
# IT READS NO WORKING TREE. The choice of tests (tools/affected_tests.py), the targets and the scripts it runs are
# the commit's; python and the admission are the pinned install's, GATE_PIN. The checkout gives its HEAD, as the
# commit to compare with, and its repository.
set -uo pipefail

verdict() { # CODE WORDS
    echo "gate_run1: $2"
    exit "$1"
}

[ "$#" -ge 2 ] || verdict 72 "NO-TARGETS usage: gate_run1.sh COMMIT LOG [LABEL..]"
root="$(git rev-parse --show-toplevel)" || verdict 75 "CANNOT-RUN not in a repository"
wt="${GATE_WT:-$(dirname "$root")/.nemik-gate-wt}"
pin="${GATE_PIN:-$HOME/.local/share/luthen-tools/live/nemik/bin}"
log="$2"
commit="$(git -C "$root" rev-parse --verify --quiet "$1^{commit}")" || verdict 75 "CANNOT-RUN no commit $1"
base="$(git -C "$root" rev-parse HEAD)" || verdict 75 "CANNOT-RUN the checkout has no HEAD"
shift 2
for tool in python3 mikemol-bazel-admit; do
    [ -x "$pin/$tool" ] || verdict 75 "CANNOT-RUN $pin/$tool is missing"
done
only="${ONLY:-}"
picked=""
if [ "$only" = 1 ]; then
    [ "$#" -ge 1 ] || verdict 72 "NO-TARGETS ONLY=1 needs a LABEL"
    targets=("$@")
else
    targets=(//:pre_gate //:gate_verdict_named_inputs "$@")
    chooser="$log.affected_tests.py"
    git -C "$root" show "$commit:tools/affected_tests.py" >"$chooser" || verdict 72 "NO-TARGETS the commit has no tools/affected_tests.py"
    picked="$("$pin/python3" "$chooser" --root "$root" "$base" "$commit")" || verdict 72 "NO-TARGETS no list of the affected tests"
fi
while IFS=$'\t' read -r name _; do
    case "$name" in
    "") ;;
    # five targets, one an item (BUILD.bazel SHACLINC_ITEMS), and none has the file's own name
    test_shaclinc)
        while IFS= read -r item; do
            targets+=("//:test_shaclinc_$item")
        done < <(git -C "$root" show "$commit:BUILD.bazel" | sed -n '/^SHACLINC_ITEMS = {/,/^}/s/^    "\([a-z_]*\)":.*/\1/p')
        ;;
    *) targets+=("//:$name") ;;
    esac
done <<<"$picked"
echo "gate_run1: ${#targets[@]} targets for $commit against $base"
if [ "${DRY:-}" = 1 ]; then
    printf '%s\n' "${targets[@]}"
    exit 0
fi

# The lock is the gate's own (tools/gate_staged.sh). It is not waited for: a run that starts when a gate ends
# would start beside the next one. No child gets the descriptor, as bazel's server outlives this script.
exec 9>"$wt.lock"
flock -n 9 || verdict 75 "CANNOT-RUN the gate holds $wt"
[ -z "$(git -C "$wt" status --porcelain --untracked-files=no)" ] || verdict 75 "CANNOT-RUN $wt is not clean"
was="$(git -C "$wt" rev-parse HEAD)" || verdict 75 "CANNOT-RUN $wt is no worktree"
trap 'git -C "$wt" checkout --quiet --detach --force "$was" 9>&- || echo "gate_run1: $wt could NOT be put back at $was" >&2' EXIT
git -C "$wt" checkout --quiet --detach --force "$base" || verdict 75 "CANNOT-RUN $wt cannot be put at $base"
# the queue's two files stay the base's: the lander puts the live ones in, and no test may rest on them
git -C "$wt" restore --source="$commit" --staged --worktree -- . ':!.claude/paths-forward.*' || verdict 75 "CANNOT-RUN the commit's files"
tree="$(git -C "$root" rev-parse "$commit^{tree}")" || verdict 75 "CANNOT-RUN the commit's tree"
sh "$wt/tools/gate_facts.sh" "$wt" "$tree" "$base" 9>&- || verdict 75 "CANNOT-RUN no facts written"
cd "$wt" || verdict 75 "CANNOT-RUN $wt cannot be entered"
# nemik:W3228: a server that lives in another's cgroup ends with it, as one did under this run on 2026-12-27
"$pin/python3" "$wt/tools/own_server.py" "$wt" "$pin/mikemol-bazel-admit" -- /usr/bin/bazel 9>&- || verdict 75 "CANNOT-RUN another's bazel server could not be shut down"

# A target that is not there is left out by bazel test, which says so when all the others are done: ask first
"$pin/mikemol-bazel-admit" -- /usr/bin/bazel query "--inject_repository=gate_facts=$wt/.gate-facts" --noshow_progress "set(${targets[*]})" >"$log.query" 2>&1 9>&- ||
    verdict 72 "NO-TARGETS bazel cannot resolve every target (see $log.query)"
bazel_rc=0
"$pin/mikemol-bazel-admit" -- /usr/bin/bazel test "--inject_repository=gate_facts=$wt/.gate-facts" "${targets[@]}" --keep_going --noshow_progress "--build_event_json_file=$log.events" >"$log" 2>&1 9>&- || bazel_rc=$?
# nemik:W3341: what each test cost is sent from here, green or red. The gate that follows finds them cached, and
# mikemol-gate-targets sends no cached one: 15 gates sent nothing, and the shard guard and the pace read that
# series. It judges nothing, so a send that fails is said and changes no status.
"$pin/mikemol-gate-targets" nemik "$log.events" "$wt/bazel-testlogs" 9>&- || echo "gate_run1: the tests' cost was NOT SENT"
rm -f "$log.events"
grep -E "tests? pass|fails? locally|FAILED|TIMEOUT|Streaming" "$log" | sort -u
[ "$bazel_rc" -eq 0 ] || verdict "$bazel_rc" "BAZEL rc=$bazel_rc"
[ "$only" != 1 ] || verdict 0 "BAZEL rc=0 for the named targets ALONE, no verdict on the commit"

# This action ends with 0 whatever it finds; what it found is in its file
"$pin/python3" -c 'import json, sys; sys.exit(json.load(open(sys.argv[1], encoding="utf-8"))["state"] != "ok")' "$wt/bazel-bin/gate_verdicts/named_inputs.json" ||
    verdict 70 "INPUTS-FAILED (see bazel-bin/gate_verdicts/named_inputs.json)"
if ! git -C "$root" diff --quiet "$base" "$commit" -- Containerfile .forgejo/workflows/build.yml; then
    sh "$wt/tools/image_solve.sh" "$wt" >"$log.solve" 2>&1 9>&- || verdict 71 "IMAGE-FAILED (see $log.solve)"
fi
verdict 0 "BAZEL rc=0"
