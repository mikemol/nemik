# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1024: `nemik-rank REPO --round`, the next round of a repo printed from its ranking.

The ranking is the repo's ready cards best first; the round is the top N of them (roundof), N the
median size of the stacks the repo has landed. The landing series is the file nemik-hostroot
--landings writes; the stacks are the runs of landings that share one gate time, since one stack is
one gate run. Without that file the round is one card, from none.

nemik:W1025: round_document writes every repo's round as the round file (roundfile) others read.
"""

import sys
import time
from pathlib import Path

from nemik.landings import read_document
from nemik.roundfile import round_text
from nemik.roundof import (
    capacity,
    over_width,
    round_of,
    stack_sizes,
    supply,
    unranked,
    width,
)
from nemik.say import write_whole

RECENT = 10  # landed stacks the capacity looks back over
# nemik:W1191: no landing file. The landing file is always a Path, never None, because the pinned
# Codon cannot read `Path | None`; this one is a directory, so it is never a file to read.
NO_LANDINGS = Path()


def _files(row: dict[str, object]) -> list[str]:
    planned = row.get("manifest")
    return [str(f) for f in planned] if isinstance(planned, list) else []


def _working(rows: list[dict[str, object]]) -> list[str]:
    """Name the cards of the ranking that are being worked (nemik:W2407).

    Returns:
        Their symbols, in the order given.

    """
    return [str(r["symbol"]) for r in rows if r.get("state") == "working"]


def shares_of(rows: list[dict[str, object]]) -> dict[str, str]:
    """Name each card that shares a file with a card being worked (nemik:W2394).

    nemik:W2391 stopped the round's membership and width from depending on state, so the round no
    longer says that a ready card collides with a card in progress; this is that information as a
    label on the card's line, not as a move out of the round.

    Args:
        rows: nemik-rank's rows for a repo, best first, each with a state and a manifest.

    Returns:
        {symbol: 'shares <file> with <working symbol>'} for each card that is not itself being
        worked and whose manifest holds a file a working card's manifest holds: the first such
        working card in rank order and the first shared file by name. Empty when nothing shares.

    """
    marks: dict[str, str] = {}
    held = [r for r in rows if r.get("state") == "working"]
    for row in rows:
        if row.get("state") == "working":
            continue
        mine = set(_files(row))
        for owner in held:
            common = sorted(mine & set(_files(owner)))
            if common:
                marks[str(row["symbol"])] = f"shares {common[0]} with {owner['symbol']}"
                break
    return marks


def stackable_of(rows: list[dict[str, object]]) -> int:
    """Count the cards of the ranking that can stack without sharing a file (nemik:W1082).

    nemik:W2391: a card's STATE never enters the count. The round ranks the working cards among
    the ready ones, each by its own salience, so the set and the order of the rows are the same
    before and after a card is taken; the count is over all of them in rank order, which makes
    the round's width a function of the ranked set. It used to treat the working cards' files as
    busy, so taking a card that shared a file with others lowered the supply, narrowed the round
    and dropped cards from it that had not changed (luthen-observability:W2894).

    Args:
        rows: nemik-rank's rows for a repo, best first, each with a manifest.

    Returns:
        roundof.supply over every row's manifest in the order given.

    """
    return supply([_files(r) for r in rows], [])


def size_for(
    repo: str, rows: list[dict[str, object]], landings: Path
) -> tuple[int, str]:
    """Choose a repo's round width from what can stack and what has landed (nemik:W1082).

    Args:
        repo: The repo.
        rows: nemik-rank's rows for it, best first.
        landings: The landing file, or NO_LANDINGS.

    Returns:
        (the width, its binding term): roundof.width over the supply and the landed stacks.

    """
    landed, source = capacity(sizes_of(repo, landings))
    return width(stackable_of(rows), landed, source)


def bindings_of(
    by_repo: dict[str, list[dict[str, object]]], landings: Path
) -> dict[str, str]:
    """Name the term that bounded each repo's round (nemik:W1135, W1167).

    Args:
        by_repo: Each repo's rows, each with a state and a manifest, as size_for reads them.
        landings: The landing file, or NO_LANDINGS.

    Returns:
        {repo: its binding term}, by size_for; empty for no repos.

    """
    return {repo: size_for(repo, rows, landings)[1] for repo, rows in by_repo.items()}


def sizes_of(repo: str, landings: Path) -> list[int]:
    """Read a repo's recent landed-stack sizes from the landing file.

    Args:
        repo: The repo whose landings are read.
        landings: The landing file, or NO_LANDINGS (or any path that is not a file) for none.

    Returns:
        The sizes of its last RECENT stacks, oldest first; empty without a readable file.

    """
    if not landings.is_file():
        return []
    try:
        _, rows = read_document(landings.read_text(encoding="utf-8"))
    except OSError:
        return []
    except ValueError:
        return []
    mine = [str(row.gate_s) for row in rows if row.repo == repo]
    return stack_sizes(mine)[-RECENT:]


def _fruit_note(row: dict[str, object]) -> str:
    """Say what the low-hanging-fruit class is, on the row that stands in for it (nemik:W2041).

    The stand-in's own salience is its own, while the ranking weighed it as the class
    (nemik:W178); a salience-0 card in a slot read as an error without this.

    Returns:
        "[fruit xN w=W] " for a stand-in of N cards weighing W, else the empty text.

    """
    fruit = row.get("fruit")
    if not isinstance(fruit, dict):
        return ""
    members = fruit.get("members")
    count = len(members) if isinstance(members, list) else 0
    return f"[fruit x{count} w={fruit.get('class_weight')}] "


def _ranked(rows: list[dict[str, object]]) -> list[tuple[str, str, str]]:
    """Reduce nemik-rank's rows to (symbol, salience text, title).

    Returns:
        One tuple per row, in the order given; a fruit stand-in's title leads with its class.

    """
    return [
        (
            str(r["symbol"]),
            f"{float(str(r['salience'] or 0)):.4g}",
            _fruit_note(r) + str(r["title"]),
        )
        for r in rows
    ]


def show_round(
    repo: str, rows: list[dict[str, object]], landings: Path, slots: dict[str, str]
) -> None:
    """Print the round of a repo from its ranking rows.

    Args:
        repo: The repo.
        rows: nemik-rank's rows for it, best first, each with symbol, salience and title.
        landings: The landing file, or NO_LANDINGS.
        slots: Where a card stands in the commit queues, by symbol (nemik:W2438). It is printed
            and never kept: a card that waits for the gate is not blocked.

    """
    ranked = _ranked(rows)
    lines = labelled(
        round_lines(repo, ranked, landings, stackable_of(rows), _working(rows)),
        shares_of(rows),
    )
    sys.stdout.write("\n".join(labelled(lines, slots)) + "\n")


def round_document(
    by_repo: dict[str, list[dict[str, object]]], landings: Path, stamp: str
) -> str:
    """Write the round file for every repo that has ready cards (nemik:W1025).

    Args:
        by_repo: Each repo's nemik-rank rows, best first.
        landings: The landing file, or NO_LANDINGS.
        stamp: When the rounds were drawn, a UTC stamp.

    Returns:
        The round file's text: repos sorted, each with its working cards and the best ready
        cards up to N, N from its landed stacks.

    """
    rounds: list[tuple[str, list[tuple[str, int, str]]]] = []
    for repo in sorted(by_repo):
        size, _ = size_for(repo, by_repo[repo], landings)
        ranked = [(symbol, salience) for symbol, salience, _ in _ranked(by_repo[repo])]
        rounds.append((repo, round_of(ranked, size, _working(by_repo[repo]))))
    return round_text(stamp, rounds)


def write_round_file(
    by_repo: dict[str, list[dict[str, object]]], landings: Path, path: Path
) -> None:
    """Write the round file whole or not at all, so a reader never sees half of it (nemik:W1025).

    Args:
        by_repo: Each repo's nemik-rank rows, best first.
        landings: The landing file, or NO_LANDINGS.
        path: Where the round file goes.

    """
    now = time.gmtime()
    stamp = (
        f"{now.tm_year:04}-{now.tm_mon:02}-{now.tm_mday:02}"
        f"T{now.tm_hour:02}:{now.tm_min:02}:{now.tm_sec:02}Z"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_whole(str(path), round_document(by_repo, landings, stamp))


# nemik:W2407: no working cards. A shared empty list, never changed, because the pinned Codon cannot
# take `list[str] | None` as a parameter type (the census refused it).
NO_WORKING: list[str] = []


def round_lines(
    repo: str,
    ranked: list[tuple[str, str, str]],
    landings: Path,
    stackable: int = 0,
    working: list[str] = NO_WORKING,
) -> list[str]:
    """Print the round of a repo.

    Args:
        repo: The repo.
        ranked: Its cards best first, each as (symbol, salience text, title).
        landings: The landing file, or NO_LANDINGS.
        stackable: How many of its ready cards can stack together (stackable_of); 0 when unknown.
        working: The symbols of its cards being worked, pinned into the round (nemik:W2407).

    Returns:
        A header naming the round size and its binding term (supply, the declared ceiling,
        landings or floor), a warning when the working cards exceed the width, a warning naming
        a working card the ranking does not hold (it cannot be pinned), then one line per card
        of the round.

    """
    held = working
    landed, landed_source = capacity(sizes_of(repo, landings))
    size, source = width(stackable, landed, landed_source)
    pairs = [(symbol, salience) for symbol, salience, _ in ranked]
    taken = round_of(pairs, size, held)
    titles = {symbol: title for symbol, _, title in ranked}
    head = f"round {repo}: {len(taken)} of {len(ranked)} cards (size {size}, from {source})"
    excess = over_width(held, size)
    note = f"warning: {excess} working card(s) beyond the width {size}, no ready fill"
    lost = unranked(held, pairs)
    gone = f"warning: working card(s) the ranking does not hold: {' '.join(lost)}"
    return [
        head,
        *([note] if excess else []),
        *([gone] if lost else []),
        *(
            f"{place:3} {symbol:6} salience {salience:>8}  {titles[symbol][:60]}"
            for symbol, place, salience in taken
        ),
    ]


def labelled(lines: list[str], shares: dict[str, str]) -> list[str]:
    """End each card line of a round with the label of its card, when it has one (nemik:W2394).

    Args:
        lines: The round, as round_lines printed it.
        shares: A label per card that shares a file with a card being worked (shares_of).

    Returns:
        The same lines in the same order; a card line whose symbol has a label ends in it, and
        the header and warning lines are untouched, so a label moves no card.

    """
    out = []
    for line in lines:
        words = line.split()
        card = words[2:3] == ["salience"] and words[1] in shares
        out.append(f"{line}  [{shares[words[1]]}]" if card else line)
    return out
