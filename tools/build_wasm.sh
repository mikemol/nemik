#!/bin/sh
# nemik:W820, W828: build src/nemik/web/core.wasm from wasm/core_entry.codon and src/nemik/core.
#
#   tools/build_wasm.sh [OUT]       OUT defaults to src/nemik/web/core.wasm
#
# Codon compiles the entry to LLVM IR; llc turns the IR into a wasm64 object (memory64: Codon's IR
# carries 64-bit sizes, so wasm32 is not an option, docs/wasm-pipeline.md); wasm-ld links it with the
# runtime left to the page (wasm.js supplies seq_alloc and the rest). The pinned Codon is Bazel's
# @codon//:bin/codon (tools/gate_wasm.sh codon names it by label), or $CODON; the LLVM tools are
# $LLVM_BIN (default /usr/lib/llvm/23/bin). nemik:W2379: exits 7 (CANNOT_RUN) with a reason that names
# the missing tool, the pinned Codon or the host's LLVM, when one is absent: the gate refuses on it.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
out=${1:-"$here/src/nemik/web/core.wasm"}
llvm=${LLVM_BIN:-/usr/lib/llvm/23/bin}
codon=${CODON:-}
if [ -z "$codon" ]; then
	codon=$(cd "$here" && sh "$here/tools/gate_wasm.sh" codon bazel)
fi
if [ ! -x "$codon" ]; then
	echo "build_wasm: the pinned Codon $codon is not available" >&2
	exit 7
fi
for tool in "$llvm/llc" "$llvm/wasm-ld"; do
	if [ ! -x "$tool" ]; then
		echo "build_wasm: the host's LLVM tool $tool is not available (nemik:W2381 pins llc and wasm-ld as bazel inputs)" >&2
		exit 7
	fi
done
# The module's hash is a check, and Codon embeds paths in the module: that of the sources it compiles, in the
# data of any exception they raise, and that of its own library. So both are one constant, read from no
# environment (not TMPDIR, not HOME) and not bazel's (nemik:W3194: a bazel path has its output base's hash in
# it, so one core gave another module in each base). The module is published, so the constant names no home:
# it is a directory of this repo's beside the bazel bases, on the disk luthen gives them, where nothing is kept
# that cannot be made again.
fixed=/var/lib/luthen/ephemeral/bazel/ns/nemik/wasm
# The directory's lock is held from here to the end, so builds do not overlap and a reaper that asks for it
# takes nothing from a running one. A reaper may have removed the directory while this waited: the lock is then
# on a file that is gone, so it is taken again.
while :; do
	if ! mkdir -p "$fixed"; then
		echo "build_wasm: $fixed cannot be made, and a module built elsewhere has another hash" >&2
		exit 7
	fi
	exec 9>"$fixed/lock"
	flock 9
	# the open file itself is asked, not a path in /proc: where that could not be read this would never end
	held=$(stat -c %d:%i - <&9)
	if [ "$held" = "$(stat -c %d:%i "$fixed/lock")" ]; then break; fi
done
work="$fixed/build"
# Codon is run from one copy, kept for the archive that MODULE.bazel pins (268 MB; Codon resolves a link, so a
# link does not do). It is made beside its name and renamed, so a half-made one is never read, and it is
# compared with the Codon given each time, so neither a changed copy nor another Codon passes for the pin.
pin=$(sed -n '/name = "codon"/,/^)/s/^ *sha256 = "\([0-9a-f]\{64\}\)",$/\1/p' "$here/MODULE.bazel")
if [ -z "$pin" ]; then
	echo "build_wasm: MODULE.bazel names no sha256 for codon" >&2
	exit 7
fi
given=$(dirname "$(dirname "$codon")")
kept="$fixed/codon/$pin"
if [ ! -d "$kept" ]; then
	mkdir -p "$fixed/codon"
	cp -a "$given" "$kept.$$"
	mv -T "$kept.$$" "$kept"
fi
if ! diff -rq "$given" "$kept" >&2; then
	echo "build_wasm: $kept is not the Codon at $given" >&2
	exit 7
fi
codon="$kept/bin/codon"
rm -rf "$work"
mkdir -p "$work"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/nemik/core"
cp "$here"/src/nemik/core/*.py "$work/nemik/core/"
cp "$here/wasm/core_entry.codon" "$work/core_entry.codon"
(cd "$work" && "$codon" build --release -o core_entry.ll core_entry.codon)
# the IR names x86 CPU features llc ignores with one warning each; the result is what matters
"$llvm/llc" -mtriple=wasm64-unknown-unknown -mcpu=generic -filetype=obj \
	-o "$work/core_entry.o" "$work/core_entry.ll" 2>/dev/null
# the shadow stack is 8 MiB: the default 64 KiB overflows on a graph of a couple of thousand cards
"$llvm/wasm-ld" -mwasm64 --no-entry --export=chains --export=tree --export=cells --export=hue --export=light --export=main \
	--export=__heap_base --allow-undefined --gc-sections --strip-all -z stack-size=8388608 \
	-o "$out" "$work/core_entry.o"
echo "build_wasm: $out"
