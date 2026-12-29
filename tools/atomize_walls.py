# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""atomize_walls: card the Codon walls so the graph ranks the levers (nemik:W1678, W1411).

One wall card per wall found in any baseline module's import closure, one row card per baseline
module blocked on the wall cards of its closure. The walls are read the way tools/codon_walls.py
reads them (read_package, load_table and measure over the compiler-probed table), so the two
tools name the same wall by the same label (nemik:W2590). The graph's downstream weight then ranks
each wall by the rows under it, so no table has to be read by hand.

Idempotent by title: a card whose exact title already exists is reused and its manifest and blockers
are written again, so a partial run is finished by running it again. Without `--apply` it prints the
plan and writes nothing; with it, everything goes through the paths-forward writer, never the file.

Run from the repo root: `python3 tools/atomize_walls.py [--apply]`.
"""

import json
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

from codon_walls import load_table, measure, read_package, walls_of
from mikemol.procrun.proc import capture

ZERO = Fraction(0)
STATE = ".claude/paths-forward.json"
WHAT = {
    "mikemol.* (third-party)": "the mikemol libraries",
    "TYPE_CHECKING": "TYPE_CHECKING blocks",
    "collections.abc": "collections.abc imports",
    "importlib.resources": "importlib.resources",
    "importlib.metadata": "importlib.metadata",
    "dataclasses.dataclass": "the dataclass decorator and import",
    "datetime.UTC": "datetime.UTC",
    "http.client": "http.client",
    "xml.etree": "xml.etree",
    "google": "the protobuf message import",
}
SMALL, MEDIUM = 3, 12
QUEUE_LINE = re.compile(r"^\s*\d+\.\s+(W\d+)\s+\S+\s+(.*?)(?:\s+—\s.*)?$")


class Spec(NamedTuple):
    """One card to write: its title, manifest and size, and the walls it waits on."""

    title: str
    manifest: tuple[str, ...]
    size: str
    waits_on: tuple[str, ...]


def wall_title(kind: str) -> str:
    """Give a wall card its title.

    Returns:
        The title, stable across runs so a card is found again by it.

    """
    return f"Codon wall: make the modules that use {WHAT.get(kind, kind)} compile without it"


def row_title(name: str) -> str:
    """Give a row card its title.

    Returns:
        The title, stable across runs.

    """
    return (
        f"Codon row {name}: nemik.{name} compiles under the pinned Codon in both modes"
    )


def size_of(count: int) -> str:
    """Size a wall card by how many modules carry the blocker themselves.

    Returns:
        small, medium or large.

    """
    if count <= SMALL:
        return "small"
    return "medium" if count <= MEDIUM else "large"


def sites_of(own: dict[str, set[str]]) -> dict[str, list[str]]:
    """Map each wall to the modules that carry it in their own source.

    Args:
        own: The walls of each module's own text, as codon_walls.walls_of names them.

    Returns:
        {wall: sorted module names}, each module once.

    """
    sites: dict[str, set[str]] = {}
    for name, walls in own.items():
        for wall in walls:
            sites.setdefault(wall, set()).add(name)
    return {wall: sorted(names) for wall, names in sites.items()}


def needs_of(measured: dict[str, list[str]], listed: list[str]) -> dict[str, list[str]]:
    """Map each listed module to the walls anywhere in its closure.

    Args:
        measured: The walls reached through each module's closure, as codon_walls.measure gives.
        listed: The baseline modules.

    Returns:
        {module: sorted walls}; a module the measure does not know has none.

    """
    return {name: sorted(measured.get(name, [])) for name in listed}


def plan(
    needs: dict[str, list[str]], sites: dict[str, list[str]], listed: list[str]
) -> tuple[list[Spec], list[Spec]]:
    """Build the wall cards and the row cards.

    Returns:
        (the wall specs, the row specs); a wall waits on nothing, a row on its closure's walls.

    """
    kinds = sorted({kind for found in needs.values() for kind in found})
    walls = []
    for kind in kinds:
        files = tuple(f"src/nemik/{m}.py" for m in sites.get(kind, []))
        walls.append(
            Spec(
                wall_title(kind),
                files or ("docs/codon-walls.md",),
                size_of(len(files)),
                (),
            )
        )
    rows_out = [Spec(row_title(name), (), "", tuple(needs[name])) for name in listed]
    return walls, rows_out


def waves(
    needs: dict[str, list[str]], sites: dict[str, list[str]]
) -> list[tuple[str, int, int]]:
    """Order the walls greedily by how close each makes the rows to free, per module to change.

    A wall scores, over the rows still blocked that carry it, one over each row's remaining walls,
    divided by the number of modules that carry it themselves (at least one). The best wall is
    taken, the rows are re-counted, and so on; ties go to the wall's name.

    Returns:
        (wall, the rows free once it and every earlier wall are fixed, its module count), in order.

    """
    remaining = {name: set(kinds) for name, kinds in needs.items()}
    left = sorted({kind for kinds in remaining.values() for kind in kinds})
    order: list[tuple[str, int, int]] = []
    while left:

        def score(kind: str) -> Fraction:
            near = sum(
                (
                    Fraction(1, len(kinds))
                    for kinds in remaining.values()
                    if kind in kinds
                ),
                ZERO,
            )
            return near / max(1, len(sites.get(kind, [])))

        scores = {kind: score(kind) for kind in left}
        best = max(left, key=scores.__getitem__)
        left.remove(best)
        for kinds in remaining.values():
            kinds.discard(best)
        free = sum(1 for kinds in remaining.values() if not kinds)
        order.append((best, free, max(1, len(sites.get(best, [])))))
    return order


def wave_note(position: int, total: int, free: int, cost: int) -> str:
    """Say a wall's place in the order, for its card's next step.

    Returns:
        One sentence: its wave, its module count, and the rows free once it is fixed.

    """
    return (
        f"Wave {position} of {total}: change {cost} module(s); {free} rows compile once the walls "
        "through this wave are fixed (docs/codon-walls.md)."
    )


def parse_queue(text: str) -> dict[str, str]:
    """Read the writer's --queue listing into {exact title: symbol}.

    Returns:
        The title of each listed card and its symbol; lines of another shape are skipped.

    """
    found: dict[str, str] = {}
    for line in text.splitlines():
        match = QUEUE_LINE.match(line)
        if match:
            found[str(match.group(2)).strip()] = str(match.group(1))
    return found


def minted(said: str) -> str:
    """Read the new symbol from the writer's `W<n> added` answer.

    Returns:
        The symbol, or an empty string when the answer is not that shape.

    """
    match = re.match(r"(W\d+) added", said)
    return str(match.group(1)) if match else ""


def writer(*args: str) -> str:
    """Run the paths-forward writer from this venv and return its output.

    Returns:
        Its stdout; exits the process on a nonzero status.

    """
    done = capture(
        [
            str(Path(sys.executable).parent / "mikemol-paths-forward"),
            "--state",
            STATE,
            *args,
        ]
    )
    if done.returncode:
        sys.exit(
            f"atomize_walls: writer {args[:3]}: rc {done.returncode}: {done.stdout}{done.stderr}"
        )
    return done.stdout


def ensure(title: str, existing: dict[str, str]) -> str:
    """Find the card with this exact title, minting it when there is none.

    Returns:
        The card's symbol.

    """
    if title in existing:
        return existing[title]
    symbol = minted(writer("--add", title))
    if not symbol:
        sys.exit(f"atomize_walls: the writer minted no card for {title!r}")
    existing[title] = symbol
    return symbol


def apply(
    walls: list[Spec], rows_out: list[Spec], kinds: list[str], notes: dict[str, str]
) -> None:
    """Write the cards through the writer, reusing any whose title exists.

    Args:
        walls: The wall specs, in the order of `kinds`.
        rows_out: The row specs.
        kinds: The wall of each wall spec.
        notes: Each wall's wave note, written as the card's next step.

    """
    existing = parse_queue(writer("--queue"))
    made = len(existing)
    symbol: dict[str, str] = {}
    for kind, spec in zip(kinds, walls, strict=True):
        symbol[kind] = ensure(spec.title, existing)
        writer(
            "--update", symbol[kind], "--manifest", *spec.manifest, "--size", spec.size
        )
        writer("--update", symbol[kind], "--next", notes[kind])
    for spec in rows_out:
        sym = ensure(spec.title, existing)
        blockers = [symbol[k] for k in spec.waits_on]
        writer(
            "--update",
            sym,
            "--status",
            "blocked",
            "--blocked-on",
            *blockers,
            "--blocked-kind",
            "agent",
        )
    sys.stdout.write(f"cards created: {len(existing) - made}\n")


BASELINE = Path("codon-baseline.json")


def baseline_modules() -> list[str]:
    """Name the modules codon-baseline.json lists.

    Returns:
        The module names, sorted; empty when the file is not an object.

    """
    parsed: object = json.loads(BASELINE.read_text(encoding="utf-8"))
    return sorted(str(name) for name in parsed) if isinstance(parsed, dict) else []


def main() -> int:
    """Print the plan, and with --apply write it.

    Returns:
        0, or 2 when run outside the repo root.

    """
    if not (Path("src") / "nemik").is_dir() or not BASELINE.is_file():
        sys.stderr.write("atomize_walls: run from the repo root\n")
        return 2
    package = read_package(Path("src"))
    accepted = load_table(Path())
    own = {name: walls_of(facts, accepted) for name, facts in package.items()}
    listed = baseline_modules()
    needs = needs_of(measure(package, accepted), listed)
    sites = sites_of(own)
    walls, rows_out = plan(needs, sites, listed)
    under = Counter(kind for found in needs.values() for kind in found)
    order = waves(needs, sites)
    notes = {
        kind: wave_note(i + 1, len(order), free, cost)
        for i, (kind, free, cost) in enumerate(order)
    }
    sys.stdout.write(
        f"{len(walls)} wall cards, {len(rows_out)} row cards, {sum(under.values())} edges\n"
    )
    for i, (kind, free, cost) in enumerate(order):
        sys.stdout.write(
            f"  wave {i + 1}: {kind} ({cost} modules, under {under[kind]} rows, "
            f"{free} free after)\n"
        )
    if "--apply" in sys.argv:
        apply(walls, rows_out, sorted(under), notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
