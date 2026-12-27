# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W996: the ratchet value series of luthen's metric store, read into ordered value lists.

mtools' gate sends one `mikemol.ratchet.value{repo, ratchet, kind}` gauge per ratchet file per gate
run (mtools:W1909), the value being the file's entry count. A range query answers with a matrix: one
series per label set, its samples as [unix seconds, "value"] pairs. ratchetpace (nemik:W987) takes a
ratchet's values oldest first, one per landing, so this reads an answer into exactly that.

The phantom repo `tree` is left out: before mtools:W1923 the label was read from the snapshot
directory, and about forty-five such series stay in the store until they age out.
"""

from nemik.tracker import DICT, INT, LIST, REAL, STR, Tree, parse_tree

PHANTOM = "tree"
PAIR = 2  # a sample is [unix seconds, "value"]
END_SLACK_MS = 60_000  # a repo's series from one gate run end within this of each other
LANDED = "landed"  # the `stage` label of a sample sent after its commit landed (mtools:W2171)
NO_END = -1  # a series with no gate-time sample has no end and is never judged ended
RENAMED = "renamed-to"  # the reason of a tombstone that names a successor


def series_of(answer: str) -> list[tuple[str, str, list[int]]]:
    """Read a range-query answer into one value list per repo and ratchet.

    Args:
        answer: The store's JSON answer to a range query over mikemol.ratchet.value.

    Returns:
        (repo, ratchet, values oldest first) for each series, sorted by repo then ratchet; the
        values are whole entry counts, never below zero. Series of the phantom repo are left out.

    Raises:
        TypeError: When the answer is not a successful matrix of series.

    """
    tree = parse_tree(answer)
    body = tree.root
    if tree.kinds[body] != DICT or tree.string(body, "status") != "success":
        message = "the answer is not a successful query"
        raise TypeError(message)
    result = tree.get(tree.get(body, "data"), "result")
    if tree.kinds[result] != LIST:
        message = "the answer has no result list"
        raise TypeError(message)
    out: list[tuple[str, str, list[int]]] = []
    for entry in tree.kids[result]:
        if tree.kinds[entry] != DICT:
            continue
        metric, samples = tree.get(entry, "metric"), tree.get(entry, "values")
        if tree.kinds[metric] != DICT or tree.kinds[samples] != LIST:
            continue
        repo, ratchet = tree.string(metric, "repo"), tree.string(metric, "ratchet")
        if repo and ratchet and repo != PHANTOM:
            out.append((repo, ratchet, _counts(tree, samples)))
    return sorted(out, key=_by_name)


def export_series(text: str) -> list[tuple[str, str, list[int]]]:
    """Read the store's raw export into one value list per repo and ratchet (nemik:W1032).

    A range query answers on a clock, one point per step, so a quiet hour repeats the last value and
    a busy one drops landings; the export (`/api/v1/export`) holds the samples as written, one per
    gate run, which is the unit the pace counts. One JSON object per line:
    {"metric": {...}, "values": [...], "timestamps": [...]}.

    Args:
        text: The export's lines.

    Returns:
        (repo, ratchet, values oldest first) as series_of gives them, the phantom repo left out; a
        line that is not a series is skipped. A series that has ended is kept: ending is a reading
        about the instrument, not a verdict, and ended_series names those.

    """
    rows, _ = _export_rows(text)
    return sorted(
        [(repo, ratchet, counts) for repo, ratchet, counts, _ in rows], key=_by_name
    )


def ended_series(text: str) -> list[tuple[str, str]]:
    """Name the series that ended while their repo's other series went on (nemik:W1039).

    A retired ratchet, a gate that did not run and a broken emitter all look the same from here,
    so this infers nothing about which: the operator's ruling (host 695f3e0a line 96701) is that
    only a written tombstone drops a ratchet, and a silent one is unknown.

    Args:
        text: The export's lines.

    Returns:
        (repo, ratchet) for each series whose last sample is more than END_SLACK_MS before its
        repo's newest sample, sorted.

    """
    rows, newest = _export_rows(text)
    return sorted(
        (repo, ratchet)
        for repo, ratchet, _, end in rows
        if end != NO_END and end < newest[repo] - END_SLACK_MS
    )


def renamed_series(text: str) -> tuple[dict[str, str], list[str]]:
    """Read which ratchet each renamed one became, from its tombstone (nemik:W3227).

    Args:
        text: The export's lines of mikemol.ratchet.retired, whose label `to` holds the successor's
            path when the reason is renamed-to (mtools:W2385).

    Returns:
        {the retired ratchet: its successor}, each the repo and the name joined by a newline, for
        the tombstones whose newest sample is 1 or more; and one text for each tombstone that
        cannot be followed: a line that cannot be read, or a rename that does not say of what or
        to what. A debt behind such a one is not known to be nothing, so it is told.

    """
    found: dict[str, str] = {}
    faults: list[str] = []
    for at, line in enumerate(text.splitlines()):
        if not line.strip():
            continue
        try:
            tree = parse_tree(line)
        except ValueError:
            faults.append(f"line {at + 1} of the tombstones cannot be read")
            continue
        metric = tree.get(tree.root, "metric")
        if tree.string(metric, "reason") != RENAMED:
            continue
        held: dict[int, tuple[int, int]] = {}
        stamps = tree.get(tree.root, "timestamps")
        _hold(held, tree, stamps, tree.get(tree.root, "values"), 0)
        if not held or held[max(held)][1] < 1:
            continue
        repo, ratchet = tree.string(metric, "repo"), tree.string(metric, "ratchet")
        successor = tree.string(metric, "to")
        if repo and ratchet and successor:
            found[f"{repo}\n{ratchet}"] = f"{repo}\n{successor}"
        else:
            faults.append(f"{repo} {ratchet} is renamed and its tombstone lacks a name")
    return found, faults


def _number(tree: Tree, at: int) -> bool:
    """Say whether a value is a number.

    Returns:
        True for an integer or a real.

    """
    return tree.kinds[at] in {INT, REAL}


def _whole(tree: Tree, at: int) -> int:
    """Read a number as a whole number, a real truncated.

    Returns:
        The integer.

    """
    return tree.wholes[at] if tree.kinds[at] == INT else int(tree.reals[at])


def _hold(
    held: dict[int, tuple[int, int]],
    tree: Tree,
    stamps: int,
    values: int,
    declared: int,
) -> None:
    """Add a series' samples to its ratchet's, the declared sample winning a shared instant.

    Args:
        held: The ratchet's samples so far, by time: (0 declared or 1 guessed, the count).
        tree: The parsed line.
        stamps: The handle of the series' sample times, a list of milliseconds.
        values: The handle of its sample values, a list.
        declared: 0 for a guessed=false series, 1 for any other.

    """
    times, counts = tree.kids[stamps], tree.kids[values]
    for place in range(min(len(times), len(counts))):
        if _number(tree, times[place]) and _number(tree, counts[place]):
            mine = (declared, max(0, _whole(tree, counts[place])))
            when = _whole(tree, times[place])
            if when not in held or mine < held[when]:
                held[when] = mine


def _confirmed(
    held: dict[int, tuple[int, int]], landed: dict[int, tuple[int, int]]
) -> dict[int, tuple[int, int]]:
    """Drop each fall only a gate saw, until a landing confirms it (nemik:W2792).

    A gate can be refused or withdrawn after it has sent a lower count, and that count is not the
    repo's. After the first landed sample, a count below the last landed one is kept only when a
    later landing says that count or lower, so a landing that sent nothing is covered by the next.
    Older samples, and every sample of a ratchet with no landed one, are kept.

    Args:
        held: The ratchet's samples of both stages, by time.
        landed: Its stage=landed samples alone, by time.

    Returns:
        The samples that count.

    """
    marks = sorted(landed.items())
    out: dict[int, tuple[int, int]] = {}
    for when, sample in sorted(held.items()):
        before = [mark[1] for at, mark in marks if at < when]
        if (
            when in landed
            or not before
            or sample[1] >= before[-1]
            or any(mark[1] <= sample[1] for at, mark in marks if at > when)
        ):
            out[when] = sample
    return out


def _export_rows(
    text: str,
) -> tuple[list[tuple[str, str, list[int], int]], dict[str, int]]:
    """Read the export's series with the time of each one's last sample.

    Returns:
        (repo, ratchet, values oldest first, last sample time) per series, and each repo's newest
        sample time.

    """
    # nemik:W1038: a ratchet can have two series, one per `guessed` label (mtools:W1958), the older
    # guessed=true and the newer guessed=false. They are one ratchet: merged by sample time, the
    # declared (guessed=false) sample winning where both stamped the same instant. Kept apart they
    # read as a series that ended, and every row went unknown.
    merged: dict[tuple[str, str], dict[int, tuple[int, int]]] = {}
    gate_end: dict[tuple[str, str], int] = {}
    landed: dict[tuple[str, str], dict[int, tuple[int, int]]] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            tree = parse_tree(line)
        except ValueError:
            continue
        body = tree.root
        if tree.kinds[body] != DICT:
            continue
        metric = tree.get(body, "metric")
        values, stamps = tree.get(body, "values"), tree.get(body, "timestamps")
        if (
            tree.kinds[metric] != DICT
            or tree.kinds[values] != LIST
            or tree.kinds[stamps] != LIST
        ):
            continue
        repo, ratchet = tree.string(metric, "repo"), tree.string(metric, "ratchet")
        if repo and ratchet and repo != PHANTOM:
            declared = 0 if tree.string(metric, "guessed") == "false" else 1
            held = merged.setdefault((repo, ratchet), {})
            _hold(held, tree, stamps, values, declared)
            # nemik:W1654: only a gate-time (unlabelled) sample says when a series ENDED
            if tree.string(metric, "stage") != LANDED:
                last = gate_end.get((repo, ratchet), NO_END)
                gate_end[repo, ratchet] = max(last, _last_stamp(tree, stamps))
            else:
                marks = landed.setdefault((repo, ratchet), {})
                _hold(marks, tree, stamps, values, declared)
    for key, marks in landed.items():
        merged[key] = _confirmed(merged[key], marks)
    return _rows_of(merged, gate_end)


def _last_stamp(tree: Tree, stamps: int) -> int:
    """Find the newest sample time of one series.

    Returns:
        The largest time in milliseconds, or NO_END when the series holds none.

    """
    found = [_whole(tree, at) for at in tree.kids[stamps] if _number(tree, at)]
    return max(found, default=NO_END)


def _rows_of(
    merged: dict[tuple[str, str], dict[int, tuple[int, int]]],
    gate_end: dict[tuple[str, str], int],
) -> tuple[list[tuple[str, str, list[int], int]], dict[str, int]]:
    """Turn the merged samples into one row per ratchet, each with its gate-time end.

    A series is judged ended against the repo's newest GATE-TIME sample only (nemik:W1654): the
    gate's own emit sends every series together, which is what the END_SLACK_MS rule assumes, while
    a stage=landed emit sends the ratchets of one landing, so a lone landed sample must neither be
    the repo's newest nor make the others read as ended. A series with no gate-time sample has no
    end (NO_END) and is never judged.

    Returns:
        (repo, ratchet, values oldest first, gate-time end or NO_END) per series, and each
        repo's newest gate-time sample time.

    """
    out: list[tuple[str, str, list[int], int]] = []
    newest: dict[str, int] = {}
    for (repo, ratchet), held in merged.items():
        ordered = sorted(held.items())
        end = gate_end.get((repo, ratchet), NO_END)
        out.append((repo, ratchet, [count for _, (_, count) in ordered], end))
        if end != NO_END:
            newest[repo] = max(newest.get(repo, NO_END), end)
    return out, newest


def _by_name(row: tuple[str, str, list[int]]) -> tuple[str, str]:
    """Order series by repo, then ratchet.

    Returns:
        The sort key.

    """
    return row[0], row[1]


def _counts(tree: Tree, samples: int) -> list[int]:
    """Turn [seconds, "value"] pairs into whole counts, oldest first.

    Returns:
        The values as integers floored at zero; a pair that is not a time and a number is skipped.

    """
    pairs: list[tuple[int, int]] = []
    for pair in tree.kids[samples]:
        if tree.kinds[pair] == LIST and len(tree.kids[pair]) == PAIR:
            at, value = tree.kids[pair]
            if _number(tree, at) and tree.kinds[value] == STR:
                text = tree.texts[value]
                pairs.append((_whole(tree, at), max(0, int(float(text)))))
    return [count for _, count in sorted(pairs)]
