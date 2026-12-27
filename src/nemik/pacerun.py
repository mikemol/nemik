# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1030: one pace run: the store's ratchet series and the last file in, the new file out.

The host job gets either a range-query answer over mikemol.ratchet.value or the store's raw export
of it, one sample per gate run (ratchetseries, nemik:W996, W1032), and reads the pace file it wrote
last time (pacepublish.read_pace). Each series is judged by pacewrite against the requirement the
last file stated, which only rises, and the result is the file text pacepublish reads. A last file
that is missing or unreadable seeds nothing, except the floors the store itself remembers: the
required fall is published as nemik_ratchet_fall_required, and its highest sample per ratchet is a
prior no local file loss can take away (nemik:W1126).

A renamed ratchet's requirement goes to its successor (nemik:W3227). What it owed is either known,
which may be 0, or not remembered, and the second is never read as the first.
"""

from nemik.pacepublish import OK, UNKNOWN, Row, read_pace
from nemik.pacewrite import (
    contradictions,
    extras_of,
    pace_rows,
    pace_text,
    priors_of,
)
from nemik.ratchetpace import WINDOW
from nemik.ratchetseries import (
    ended_series,
    export_series,
    renamed_series,
    series_of,
)
from nemik.rebaselines import DECLARED, RESETS, reset_table, since

ANSWER_HEAD = '{"status"'
# the two metric names a required-fall export may hold, told apart by their __name__ label
REQUIRED_NAME = '"__name__":"nemik_ratchet_fall_required"'
VALUE_NAME = '"__name__":"mikemol.ratchet.value"'


class Tombstones:
    """What the store says of the retired ratchets, each named by its repo and path."""

    def __init__(
        self, retired: list[str], renames: dict[str, str], faults: list[str]
    ) -> None:
        """Hold the retired ones, what the renamed ones became, and what could not be followed."""
        self.retired = retired
        self.renames = renames
        self.faults = faults


NO_TOMBSTONES = Tombstones([], {}, [])


def floors_of(export: str) -> dict[str, int]:
    """Read the highest required fall the store holds for each ratchet.

    Args:
        export: The store's raw export of nemik_ratchet_fall_required, one series per line.

    Returns:
        The largest sample under the key `repo` and `ratchet` joined by a newline, as priors_of
        keys them; empty when the export holds no series.

    """
    return {
        f"{repo}\n{ratchet}": max(values)
        for repo, ratchet, values in export_series(export)
        if values
    }


def retired_of(export: str) -> list[str]:
    """Name the ratchets the store lists a tombstone for (nemik:W1040).

    mtools emits mikemol.ratchet.retired{repo, ratchet, reason} = 1 on every run while the tombstone
    stands; a ratchet's absence from the value series is only a retirement when one is written.

    Args:
        export: The store's raw export of mikemol.ratchet.retired, one series per line.

    Returns:
        The `repo` and `ratchet` keys, joined by a newline, whose newest sample is 1 or more,
        sorted; empty when the export holds no series, as before the emitter ran.

    """
    return sorted(
        f"{repo}\n{ratchet}"
        for repo, ratchet, values in export_series(export)
        if values and values[-1] >= 1
    )


def tombstones_of(export: str) -> Tombstones:
    """Read the retired ratchets, and what the renamed ones became.

    Args:
        export: The store's raw export of mikemol.ratchet.retired, one series per line.

    Returns:
        retired_of's list, with ratchetseries.renamed_series' two answers.

    """
    renames, faults = renamed_series(export)
    return Tombstones(retired_of(export), renames, faults)


def _before(renames: dict[str, str]) -> dict[str, list[str]]:
    """Turn the renames around.

    Returns:
        {a successor: the ratchets renamed to it, sorted}.

    """
    before: dict[str, list[str]] = {}
    for old, new in sorted(renames.items()):
        before.setdefault(new, []).append(old)
    return before


def _owed(
    key: str, priors: dict[str, int], before: dict[str, list[str]], seen: list[str]
) -> int:
    """Add up what a ratchet owes with what the ones renamed to it owed.

    Args:
        key: The ratchet.
        priors: The requirements that are remembered, by ratchet.
        before: The ratchets renamed to each one.
        seen: The ratchets on the way here, so that a loop of renames ends.

    Returns:
        Its own requirement, or the sum of its predecessors' when that is larger: once the
        successor has inherited, its own holds theirs, and they are not added a second time. One
        that is not remembered adds nothing here: forgotten names it.

    """
    if key in seen:
        return 0
    way = [*seen, key]
    given = [_owed(old, priors, before, way) for old in before.get(key, [])]
    return max(priors.get(key, 0), sum(given))


def inherited(priors: dict[str, int], renames: dict[str, str]) -> dict[str, int]:
    """Give each renamed ratchet's successor the requirement it owed (nemik:W3227).

    A rename pays nothing down, and the pace looks a requirement up by the ratchet's name, so the
    successor of one that owed more than the floor started at the floor. The sum of several, and
    not the largest: two files made one each owed their fall. ratchetpace caps it at the value.

    Args:
        priors: The requirements that are remembered, by ratchet.
        renames: {the retired ratchet: its successor}.

    Returns:
        The requirements with those of the successors raised; the rest as they were.

    """
    before = _before(renames)
    out = dict(priors)
    for new in before:
        out[new] = _owed(new, priors, before, [])
    return out


def forgotten(priors: dict[str, int], renames: dict[str, str]) -> dict[str, list[str]]:
    """Name the renamed ratchets whose requirement nothing remembers (nemik:W3227).

    Args:
        priors: The requirements that are remembered, by ratchet; one of 0 is remembered.
        renames: {the retired ratchet: its successor}.

    Returns:
        {a successor: such ratchets among those renamed to it, straight or by a chain, sorted}; a
        successor with none is left out.

    """
    before = _before(renames)
    out: dict[str, list[str]] = {}
    for new in before:
        found: list[str] = []
        todo = list(before[new])
        while todo:
            old = todo.pop()
            if old not in found and old != new:
                found.append(old)
                todo += before.get(old, [])
        lacking = sorted(old for old in found if old not in priors)
        if lacking:
            out[new] = lacking
    return out


def with_history(
    key: str, held: dict[str, list[int]], renames: dict[str, str], cut: list[str]
) -> list[int]:
    """Put a renamed ratchet's values ahead of its successor's (nemik:W2248).

    A successor with a few samples of its own has fallen by nothing, so it read behind from its
    first landing, however fast it was paid down under its old name. The step at the rename earns
    nothing and costs nothing: the older values are moved by it, so that each fall among them
    stands and the first new value follows the last old one with none.

    Args:
        key: The ratchet.
        held: Each ratchet's values, oldest first, from its declared re-baseline on.
        renames: {a retired ratchet that has ended: its successor}.
        cut: The ratchets whose history starts at a declared re-baseline: nothing goes before it.

    Returns:
        The values. A chain of renames is followed and a loop ends. A ratchet that several were
        renamed to starts at its own: no one of their histories is that of the sum.

    """
    before = _before(renames)
    values = list(held.get(key, []))
    here, seen = key, [key]
    while here not in cut and len(before.get(here, [])) == 1:
        here = before[here][0]
        if here in seen:
            break
        seen.append(here)
        older = held.get(here, [])
        if older and values:
            step = values[0] - older[-1]
            values = [value + step for value in older] + values
    return values


def resets_of(export: str) -> list[str]:
    """Name the ratchets whose required fall now stands below a level it once held.

    The requirement only rises, so a series whose last sample is under its highest has been reset
    (mypy 2 to 1 after the pace outage, nemik:W1126): the semantics luthen's alert over
    nemik_ratchet_fall_required carries (luthen-observability:W1685).

    Args:
        export: The store's raw export of nemik_ratchet_fall_required, one series per line.

    Returns:
        The `repo` and `ratchet` keys, joined by a newline, of the reset series; empty when every
        series only rose or held.

    """
    required = [line for line in export.splitlines() if REQUIRED_NAME in line]
    now = {
        f"{repo}\n{ratchet}": values[-1]
        for repo, ratchet, values in export_series(
            "\n".join(line for line in export.splitlines() if VALUE_NAME in line)
        )
        if values
    }
    return [
        f"{repo}\n{ratchet}"
        for repo, ratchet, values in export_series("\n".join(required))
        if values
        and values[-1] < max(values)
        and values[-1] < now.get(f"{repo}\n{ratchet}", values[-1] + 1)
    ]


def pace_document(answer: str, previous: str, stamp: str) -> str:
    """Judge every ratchet series of an answer and write the pace file, with no store floors.

    Returns:
        pace_document_floored's text with no floors.

    """
    return pace_document_floored(answer, previous, stamp, {})


def pace_document_floored(
    answer: str,
    previous: str,
    stamp: str,
    floors: dict[str, int],
    stones: Tombstones = NO_TOMBSTONES,
) -> str:
    """Judge every ratchet series of an answer and write the pace file.

    Args:
        answer: The store's range-query answer (a JSON object with a status), or its raw export
            (one series per line); the first form is told by its opening.
        previous: The pace file the last run wrote, empty when there is none.
        stamp: When this run reads the store, a UTC stamp.
        floors: The requirements the store remembers (floors_of); each only raises the prior.
        stones: The ratchets with a tombstone in the store (tombstones_of).

    Returns:
        The pace file's text, one row per ratchet series. A series of the export that ended while
        its repo's others went on reads unknown (nemik:W1039), never ok and never behind, unless
        the store lists its tombstone (nemik:W1040), when it leaves the file: a retired ratchet
        has no verdict to give, and one that is still written stays judged. A series
        with a declared re-baseline (nemik:W1046) is judged from the declared step on, so the
        step earns no paydown credit. A stated requirement that a declared reset names (nemik:W1165)
        is read as the declared new one, from the previous file and from the store's floor alike.
        A renamed ratchet's successor owes what it did (nemik:W3227), and reads unknown where it
        would read ok while what a predecessor owed is not remembered. Its history is the
        predecessor's and then its own (nemik:W2248).
        Each row also states the ratchet's value and its horizon,
        the landings to zero at the pace it last fell (nemik:W1114). An answer that holds no
        series raises ValueError, so no empty file replaces a good one.

    """
    series, rows = _judged(answer, previous, floors, stones)
    return pace_text(rows, stamp, WINDOW, extras_of(series, WINDOW))


def pace_contradictions(
    answer: str,
    previous: str,
    floors: dict[str, int],
    stones: Tombstones = NO_TOMBSTONES,
) -> list[str]:
    """Name the rows of a pace run that read behind though their series fell what they owed.

    The self-check beside the pace file (nemik:W1155): an alert, never a gate. It judges the
    answer as pace_document_floored does and lets pacewrite.contradictions compare each verdict
    with an independent recomputation.

    Returns:
        One line per contradicting row; none when the verdicts agree with their series.

    """
    series, rows = _judged(answer, previous, floors, stones)
    return contradictions(series, WINDOW, rows)


def rename_faults(
    previous: str, floors: dict[str, int], stones: Tombstones
) -> list[str]:
    """Say which renames cannot be followed to what was owed (nemik:W3227).

    Returns:
        One line per tombstone that names no successor or cannot be read, and one per ratchet
        whose predecessor's requirement is not remembered; none when every debt is known.

    """
    lacking = forgotten(_priors(previous, floors), stones.renames)
    named = [
        f"{new} was {old.partition(chr(10))[2]}, whose requirement is not remembered"
        for new, olds in lacking.items()
        for old in olds
    ]
    return [*stones.faults, *[line.replace("\n", " ") for line in named]]


def with_memory(
    text: str, previous: str, floors: dict[str, int], stones: Tombstones
) -> str:
    """Add what the renamed ratchets owed to the copy of the pace file that the next run reads.

    A retired ratchet leaves the file and is not sent again, so the store forgets it in time and
    its successor would read unknown one day, its debt long since taken over (nemik:W3227).

    Args:
        text: The pace file's text.
        previous: The copy that this run read.
        floors: The requirements the store remembers.
        stones: The ratchets with a tombstone in the store.

    Returns:
        The text with one row, of state unknown, for each renamed ratchet whose requirement is
        remembered and that has no row of its own. For nemik's own copy, never the published one.

    """
    priors = _priors(previous, floors)
    have = priors_of(read_pace(text)[2])
    rows: list[Row] = []
    for old in sorted(stones.renames):
        if old in priors and old not in have:
            repo, _, ratchet = old.partition("\n")
            rows.append((repo, ratchet, UNKNOWN, 0, priors[old]))
    more = pace_text(rows, "", WINDOW, {}).splitlines()[1:]
    return text + "".join(f"{line}\n" for line in more)


def _priors(previous: str, floors: dict[str, int]) -> dict[str, int]:
    """Read the requirements that are remembered, after the declared resets.

    Returns:
        The larger of the last file's and the store's for each ratchet; the store's alone when the
        last file cannot be read.

    """
    try:
        priors = reset_table(priors_of(read_pace(previous)[2]), RESETS)
    except ValueError:
        priors = {}
    for key, floor in reset_table(floors, RESETS).items():
        priors[key] = max(priors.get(key, 0), floor)
    return priors


def _judged(
    answer: str, previous: str, floors: dict[str, int], stones: Tombstones
) -> tuple[list[tuple[str, str, list[int]]], list[Row]]:
    """Judge every ratchet series of an answer.

    Returns:
        The series each row was judged on (from the declared re-baseline on) and the rows.

    Raises:
        ValueError: When the answer holds no series, so no empty file replaces a good one.

    """
    priors = _priors(previous, floors)
    is_answer = answer.lstrip().startswith(ANSWER_HEAD)
    read = series_of(answer) if is_answer else export_series(answer)
    ended = [] if is_answer else ended_series(answer)
    gone = {f"{repo}\n{ratchet}" for repo, ratchet in ended} & set(stones.retired)
    held: dict[str, list[int]] = {}
    cut: list[str] = []
    for repo, ratchet, values in read:
        key = f"{repo}\n{ratchet}"
        held[key] = since(values, repo, ratchet, DECLARED)
        if len(held[key]) < len(values):
            cut.append(key)
    # a ratchet that is still written keeps its own history, whatever its tombstone says
    past = {
        old: new
        for old, new in stones.renames.items()
        if old in gone or old not in held
    }
    series = [
        (repo, ratchet, with_history(f"{repo}\n{ratchet}", held, past, cut))
        for repo, ratchet, _ in read
        if f"{repo}\n{ratchet}" not in gone
    ]
    ended = [pair for pair in ended if f"{pair[0]}\n{pair[1]}" not in gone]
    if not series:
        message = "the answer holds no ratchet series"
        raise ValueError(message)
    rows = pace_rows(series, WINDOW, inherited(priors, stones.renames), ended)
    return series, _doubted(series, rows, forgotten(priors, stones.renames))


def _doubted(
    series: list[tuple[str, str, list[int]]],
    rows: list[Row],
    lacking: dict[str, list[str]],
) -> list[Row]:
    """Read unknown where a verdict of ok rests on a requirement nothing remembers (nemik:W3227).

    Args:
        series: The series, in the order of the rows.
        rows: The verdicts.
        lacking: The ratchets with a forgotten predecessor (forgotten).

    Returns:
        The rows. One that is behind on what is known stays behind, since a forgotten debt can
        only add to what it owes; one at zero owes nothing whatever it was.

    """
    out: list[Row] = []
    for at, row in enumerate(rows):
        repo, ratchet, state, seen, owed = row
        values = series[at][2]
        unsure = f"{repo}\n{ratchet}" in lacking and values and values[-1] > 0
        if state == OK and unsure:
            out.append((repo, ratchet, UNKNOWN, seen, owed))
        else:
            out.append(row)
    return out
