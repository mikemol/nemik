#!/bin/sh
# nemik:W2053, kept durable by nemik:W2060: reproduce the pre-commit's Broken pipe on a copy of the
# queue, and compare the POSIX forms that test a large text for a word.
#
#   sh tools/pipe_repro.sh QUEUE_JSON [ignore]
#
# "ignore" sets SIGPIPE to ignored first, as a launching parent can leave it. Prints the interpreter
# and the queue size, then one line per form: `<form>: rc=<status> stderr_lines=<count>`.
set -u
if [ "${2:-}" = "ignore" ]; then trap '' PIPE; fi
queue=$(cat "$1")
printf 'interpreter: %s, queue bytes: %s\n' "$(readlink -f /proc/$$/exe)" "${#queue}"

pipe_form() {
	printf '%s' "$queue" | grep -q '"status": "ready"'
}
case_form() {
	case "$queue" in
	*'"status": "ready"'*) return 0 ;;
	*) return 1 ;;
	esac
}
tmpfile_form() {
	tmp=$(mktemp) || return 2
	printf '%s' "$queue" >"$tmp"
	grep -q '"status": "ready"' "$tmp"
	rc=$?
	rm -f "$tmp"
	return "$rc"
}

for form in pipe_form case_form tmpfile_form; do
	err=$("$form" 2>&1 >/dev/null)
	rc=0
	"$form" 2>/dev/null || rc=$?
	n=$(printf '%s' "$err" | grep -c . || true)
	printf '%s: rc=%s stderr_lines=%s\n' "$form" "$rc" "$n"
done
