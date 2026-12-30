# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2334: what the commit gate has spent, per bazel target, from the metrics store.

The gate (mtools) records `mikemol.gate.target.cpu.seconds` per UNCACHED target, labelled with the
target and the repo (docs/gate-cost-velocity.md, nemik:W2323). This module builds the question for
one repo over a window, reads the answer, and says what a set of targets cost. The store is reached
by NAME through the pinned user tool `mikemol-otlp query-metrics`, which resolves it from
MIKEMOL_ENDPOINTS: no port, no address here. `command` is the argv; running it is the caller's, in
a module that may spawn a process (no module the pinned Codon compiles may, so none is here), and
`checked` turns a non-zero exit into an error so an unresolved name is never read as zero cost.

Only targets whose log printed the shard cpu line have a row; a target with no row is reported as
missing, never given a zero. A cached target is absent from the store by design, so "missing" means
"not measured in this window", which is not the same as "free". Plain functions, strings and floats.
NOT EXERCISED here: a live store (the tests read a recorded response); the user plus sys meaning of
the series (mtools owns it).
"""

from nemik.tracker import LIST, STR, parse_tree

TOOL = "mikemol-otlp"
SERIES = "mikemol.gate.target.cpu.seconds"
DEFAULT_WINDOW = "7d"
PAIR = 2  # a sample is [timestamp, "value"]


def cpu_query(repo: str, window: str) -> str:
    """Build the PromQL for the CPU seconds each target spent in a window.

    The series name has dots, so it is selected by `__name__`.

    Returns:
        The expression: per target, the sum over the window of its samples.

    """
    selector = f'{{__name__="{SERIES}",repo="{repo}"}}'
    return f"sum by (target) (sum_over_time({selector}[{window}]))"


def command(repo: str, window: str) -> list[str]:
    """Build the command that asks the store by name.

    Returns:
        The argv of `mikemol-otlp query-metrics`.

    """
    return [TOOL, "query-metrics", cpu_query(repo, window)]


def checked(argv: list[str], code: int, out: str, err: str) -> str:
    """Return a finished command's output, or refuse when it did not succeed.

    Args:
        argv: The command that ran.
        code: Its exit status.
        out: Its standard output.
        err: Its standard error.

    Returns:
        The output.

    Raises:
        RuntimeError: when the status is not 0 (an unresolved endpoint name, an unreachable store),
            carrying the tool's own message.

    """
    if code != 0:
        msg = f"{argv[0]} {argv[1]} exited {code}: {err.strip()}"
        raise RuntimeError(msg)
    return out


def _row(line: str) -> tuple[str, float]:
    """Read one JSON line, `{"metric": {"target": T}, "value": [timestamp, "seconds"]}`.

    Returns:
        The target and its CPU seconds.

    Raises:
        ValueError: when the line is not that shape.

    """
    tree = parse_tree(line)
    value = tree.get(tree.root, "value")
    sample = tree.kids[value]
    if tree.kinds[value] != LIST or len(sample) != PAIR or tree.kinds[sample[1]] != STR:
        msg = f"not a target cpu row: {line[:80]}"
        raise ValueError(msg)
    target = tree.string(tree.get(tree.root, "metric"), "target")
    if not target:
        msg = f"a cpu row with no target: {line[:80]}"
        raise ValueError(msg)
    return target, float(tree.texts[sample[1]])


def parse_cpu(text: str) -> dict[str, float]:
    """Read the tool's JSON lines into target to CPU seconds.

    Returns:
        Target to CPU seconds; a repeated target adds.

    """
    out: dict[str, float] = {}
    for line in text.splitlines():
        if line.strip():
            target, seconds = _row(line)
            out[target] = out.get(target, 0.0) + seconds
    return out


def cost_of(targets: list[str], cpu: dict[str, float]) -> tuple[float, list[str]]:
    """Say what a set of targets cost, and which of them have no row.

    Args:
        targets: The bazel labels a card declares.
        cpu: `parse_cpu`'s answer.

    Returns:
        The sum of the CPU seconds of the targets that have a row, and the targets without one,
        in the order given: those are unmeasured, which is not a cost of zero.

    """
    total = 0.0
    missing: list[str] = []
    for target in targets:
        if target in cpu:
            total += cpu[target]
        else:
            missing.append(target)
    return total, missing
