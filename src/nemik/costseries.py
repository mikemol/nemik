# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2360: the landing forecast and its error as series, from two exports of the metrics store.

nemik.landcost has the arithmetic. This reads the store's text into it, the landing clock
(nemik.commitmentpace) and the targets' cost (nemik.gatecost's series), and writes the exposition
lines. So no git history is read, and a landing is the moment its samples were sent.

An absent line says that nothing is known. A repo whose runs sent no cost has no line, one with too
few landings has no forecast, and a landing that no reading covers is counted as unmeasured and is
not a cost of zero. Each repo's newest measured landing has its time, so that a reader can tell a
forecast that stands from one whose runs no longer send: the axis is the landing and not the day,
and a quiet repo is not a stale one (operator 2026-11-22).

Plain functions over text: asking the store is the caller's.
"""

from nemik.commitmentpace import landing_times
from nemik.landcost import FEWEST, joined, judged, median, typical_miss
from nemik.tracker import DICT, INT, LIST, REAL, parse_tree

SAME_LANDING_S = 60  # the samples of one landing are sent within this of each other
MS = 1000  # the store's timestamps are in milliseconds
FORECAST = "nemik_landing_cost_forecast_cpu_seconds"
ERROR = "nemik_landing_cost_error_cpu_seconds"
MISS = "nemik_landing_cost_typical_miss_cpu_seconds"
UNMEASURED = "nemik_landings_unmeasured"
NEWEST = "nemik_landing_measured_timestamp_seconds"
HELP = {
    FORECAST: "CPU-seconds the next landing is forecast to cost: the median so far.",
    ERROR: "CPU-seconds the newest measured landing cost above its forecast.",
    MISS: "How far off a landing's forecast typically is, in CPU-seconds.",
    UNMEASURED: "Landings no cost was sent for: not measured, never free.",
    NEWEST: "Unix time of the newest landing whose cost was measured.",
}


def readings_of(text: str) -> dict[str, list[tuple[int, float]]]:
    """Read the store's raw export of the targets' cost.

    Args:
        text: One JSON object per line, {"metric": {...}, "values": [...], "timestamps": [...]}.

    Returns:
        repo -> (when in seconds, CPU-seconds) of each sample; a line that is no series of a repo
        is skipped.

    """
    out: dict[str, list[tuple[int, float]]] = {}
    for line in text.splitlines():
        try:
            tree = parse_tree(line)
        except ValueError:
            continue
        body = tree.root
        if tree.kinds[body] != DICT:
            continue
        metric = tree.get(body, "metric")
        values, stamps = tree.get(body, "values"), tree.get(body, "timestamps")
        if tree.kinds[values] != LIST or tree.kinds[stamps] != LIST:
            continue
        repo = tree.string(metric, "repo") if tree.kinds[metric] == DICT else ""
        if not repo:
            continue
        mine = out.setdefault(repo, [])
        spent, when = tree.kids[values], tree.kids[stamps]
        for place in range(min(len(spent), len(when))):
            value, stamp = spent[place], when[place]
            if tree.kinds[stamp] != INT:
                continue
            if tree.kinds[value] == INT:
                mine.append((tree.wholes[stamp] // MS, float(tree.wholes[value])))
            elif tree.kinds[value] == REAL:
                mine.append((tree.wholes[stamp] // MS, tree.reals[value]))
    return out


def one_each(times: list[int]) -> list[int]:
    """Take the samples of one landing, sent within seconds of each other, as one landing.

    Args:
        times: When each sample was sent, in milliseconds, in any order.

    Returns:
        The landings in seconds, oldest first, each at its last sample.

    """
    out: list[int] = []
    for when in sorted(times):
        at = when // MS
        if out and at - out[-1] < SAME_LANDING_S:
            out[-1] = at
        else:
            out.append(at)
    return out


def repo_lines(
    repo: str, landings: list[int], readings: list[tuple[int, float]]
) -> list[str]:
    """Write one repo's samples of the families of HELP.

    Args:
        repo: The repo.
        landings: When each landing was, in seconds, oldest first.
        readings: (when, CPU-seconds) of each reading; with none there is no line.

    Returns:
        The samples. A landing before the first reading is left out, since nothing was measured
        then. The forecast is there from FEWEST measured landings on, the error and the typical
        miss from one more.

    """
    if not readings:
        return []
    first, _ = min(readings)
    within = [at for at in landings if at >= first]
    costs = joined(within, readings, first - 1)
    tag = f'{{repo="{repo}"}}'
    out = [f"{UNMEASURED}{tag} {len(within) - len(costs)}"]
    if costs:
        out.append(f"{NEWEST}{tag} {costs[-1][0]}")
    if len(costs) >= FEWEST:
        out.append(f"{FORECAST}{tag} {median([spent for _, spent in costs]):.1f}")
    rows = judged(costs)
    if rows:
        out.extend(
            [
                f"{ERROR}{tag} {rows[-1].error():.1f}",
                f"{MISS}{tag} {typical_miss(rows):.1f}",
            ]
        )
    return out


def cost_lines(landed: str, spent: str) -> list[str]:
    """Write the families of HELP for each repo whose runs sent a cost.

    Args:
        landed: The store's export of the ratchet samples sent after a landing.
        spent: Its export of the targets' cost.

    Returns:
        The exposition lines, a HELP and a TYPE line for each family and its samples after them;
        none at all when no repo sent a cost.

    """
    readings = readings_of(spent)
    clock = landing_times(landed)
    samples: list[str] = []
    for repo in sorted(readings):
        samples += repo_lines(repo, one_each(clock.get(repo, [])), readings[repo])
    out: list[str] = []
    for name, text in HELP.items():
        mine = [line for line in samples if line.startswith(name + "{")]
        if mine:
            out += [f"# HELP {name} {text}", f"# TYPE {name} gauge", *mine]
    return out
