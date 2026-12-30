#!/bin/sh
# nemik:W2344: the git facts the gate's cached bazel tests judge. The operator's ruling (host
# transcript 695f3e0a line 190734) is that checks work WITH bazel's cache, so each check is its own
# hermetic test target (tools/hook_facts.py holds the judgments). A bazel test cannot run git, so git's
# answers are collected here as DATA, and each test declares the file it reads as an input.
#
# The facts come from the STAGED TREE object the gate is about to test (ls-tree and diff-tree on the
# tree's sha), never from the live checkout. Each file's first line names its KIND, so a text handed to
# the wrong parser is refused (nemik:W2350), and then stamps the tree it describes and the HEAD the
# gate commits on. changed.txt is a function of both (it is diffed against HEAD); tracked.txt is a
# function of the tree alone, but carries the HEAD too (nemik:W2345, the no-maybe-results ruling: every
# verdict is stamped with both, so none is a result that may or may not carry a head):
#
#   facts tracked          (tracked.txt, its first line)   facts changed   (changed.txt)
#   tree <sha>             (both files, the second line)
#   head <sha>             (both files, the third line)
#
# the tests refuse facts stamped for another tree or HEAD, so a stale file cannot silently lie. In the
# gate a stale file cannot survive anyway: tools/gate_staged.sh cleans the worktree (git clean -fdx,
# under its lock) before it calls this. --check is for a hand run.
#
#   tools/gate_facts.sh WORKTREE TREE HEAD          write WORKTREE/.gate-facts/tracked.txt and changed.txt
#   tools/gate_facts.sh --check WORKTREE TREE HEAD  exit 1 unless the files on disk are what git says now
#
# nemik:W2347: the three header lines end in a newline; every path after them ends in a NUL, because git
# writes a path raw under -z, so a name with a newline, a tab, a quote or a non-ASCII character is one
# path exactly as git holds it. Without -z, core.quotePath C-quotes such a name ("src/nemik/\303\251.py")
# and a consumer comparing facts with raw names disagrees. tools/hook_facts.py splits on the NUL.
#
# tracked.txt: the paths of the tree under src/nemik, tests, vendor/wheels, .githooks and tools (the
# named-inputs and wheel checks read it; nemik:W2157 added the last two for bazel/nemik_shell.bzl).
# changed.txt: the paths that differ between HEAD and the tree (the working-card rule reads it).
# nemik:W2348: both are written whole to temporary files FIRST, and only when both are complete are they
# moved into place, so a failure of the second leaves the first final file as it was, and a trap removes
# the temporary files on every exit, a failure included.
set -eu
mode="write"
if [ "${1:-}" = "--check" ]; then
	mode="check"
	shift
fi
if [ "$#" -ne 3 ]; then
	echo "usage: gate_facts.sh [--check] WORKTREE TREE HEAD" >&2
	exit 2
fi
wt=$1
tree=$2
head=$3
dir="$wt/.gate-facts"

emit() {
	case "$1" in
	tracked)
		printf 'facts tracked\ntree %s\nhead %s\n' "$tree" "$head"
		git -C "$wt" ls-tree -r -z --name-only "$tree" -- src/nemik tests vendor/wheels .githooks tools
		;;
	changed)
		printf 'facts changed\ntree %s\nhead %s\n' "$tree" "$head"
		git -C "$wt" diff-tree -r -z --name-only --no-commit-id "$head" "$tree"
		;;
	*)
		echo "gate_facts: no such fact: $1" >&2
		return 2
		;;
	esac
}

tmp_tracked=""
tmp_changed=""
trap 'rm -f "$tmp_tracked" "$tmp_changed"' EXIT

if [ "$mode" = "check" ]; then
	tmp_tracked=$(mktemp "${TMPDIR:-/tmp}/gate-facts.XXXXXX")
	tmp_changed=$(mktemp "${TMPDIR:-/tmp}/gate-facts.XXXXXX")
else
	mkdir -p "$dir"
	tmp_tracked=$(mktemp "$dir/tracked.XXXXXX")
	tmp_changed=$(mktemp "$dir/changed.XXXXXX")
fi
emit tracked >"$tmp_tracked"
emit changed >"$tmp_changed"

if [ "$mode" = "check" ]; then
	if ! cmp -s "$tmp_tracked" "$dir/tracked.txt"; then
		echo "gate_facts: $dir/tracked.txt is missing or is not what git says for tree $tree" >&2
		exit 1
	fi
	if ! cmp -s "$tmp_changed" "$dir/changed.txt"; then
		echo "gate_facts: $dir/changed.txt is missing or is not what git says for tree $tree" >&2
		exit 1
	fi
else
	mv "$tmp_tracked" "$dir/tracked.txt"
	mv "$tmp_changed" "$dir/changed.txt"
	# nemik:W2345: the directory is handed to bazel as a repository (--inject_repository=gate_facts=), which
	# needs a package and a repo marker; the two facts files are the only labels it exports.
	printf 'exports_files(["tracked.txt", "changed.txt"])\n' >"$dir/BUILD.bazel"
	: >"$dir/REPO.bazel"
fi
