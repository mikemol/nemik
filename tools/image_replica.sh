#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
#
# nemik:W589: build one commit's image from a fresh clone, as the forge does, so an image failure
# shows up in minutes instead of when the forge's build reaches it. It pushes nothing. It is too slow
# for the per-commit gate (W588), so it runs after a push, in the background, and reports through the
# queue writer:
#   tools/image_replica.sh [SHA [on-push]]
# exit 0 = the image built; 1 = the build failed; 2 = nothing was built, as there was no clone to
# build. With `on-push` two rules hold: 3 = nothing was built, as the gate did not judge this tree;
# 4 = nothing was built, as buildkit.slice has no memory limit below the host's memory.
# On failure the caller files `mikemol-paths-forward --gate-red`, on success `--gate-green`.
#
# nemik:W3168: it builds what .forgejo/workflows/build.yml builds, all stages, with the same choice of
# the test stage: `gated`, which runs no test, when the commit's Gated-Tree trailer names its own
# tree. It ran the whole suite on each push, some 45 minutes, for a stage that the forge skips. A
# gated build costs some 7 CPU seconds with a warm cache (measured 2026-12-29); the suite never starts
# by itself beside a gate. A cold build is not measured, and its steps run in root's daemon, where no
# bound on this process holds them. So a push builds only once the slice of those steps has a limit
# (the host's ruling), which is read from systemd and not from a flag. By hand all is built.
set -uo pipefail

repo="$(git rev-parse --show-toplevel)"
sha="$(git -C "$repo" rev-parse "${1:-HEAD}")"
scratch="$(mktemp -d)"
trap 'rm -rf "$scratch"' EXIT

git clone --quiet "$repo" "$scratch/clone" || exit 2
git -C "$scratch/clone" checkout --quiet "$sha" || exit 2
stage="test"
tree="$(git -C "$scratch/clone" rev-parse 'HEAD^{tree}')" || exit 2
message="$(git -C "$scratch/clone" log -1 --format=%B)" || exit 2
if grep -qx "Gated-Tree: $tree" <<<"$message"; then stage="gated"; fi
printf 'image_replica: %s image test stage: %s (tree %s)\n' "$sha" "$stage" "$tree"
if [ "${2:-}" = "on-push" ]; then
	if [ "$stage" = "test" ]; then
		echo "image_replica: not built: no Gated-Tree trailer names this tree, and the whole suite would run"
		exit 3
	fi
	limit="$(systemctl show buildkit.slice --property=MemoryMax --value)" || limit=""
	case "$limit" in
	"" | *[!0-9]*)
		echo "image_replica: not built: buildkit.slice has no memory limit (MemoryMax: ${limit:-unread})"
		exit 4
		;;
	esac
	# a limit that the host's memory cannot reach holds nothing; a number too large to compare is one
	read -r _ kib _ </proc/meminfo || kib=0
	if ! [ "$limit" -lt "$((kib * 1024))" ] 2>/dev/null; then
		echo "image_replica: not built: buildkit.slice's memory limit, $limit bytes, is not below the host's memory, $kib KiB"
		exit 4
	fi
fi
buildctl build --frontend dockerfile.v0 --opt "build-arg:TESTS=$stage" \
	--local "context=$scratch/clone" --local "dockerfile=$scratch/clone" \
	--opt filename=Containerfile --progress=plain
status=$?
# 2, 3 and 4 are kept for "nothing was built"
if [ "$status" != 0 ]; then status=1; fi
exit "$status"
