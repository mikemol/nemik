# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2804: solve recorded flow problems and report every number of every answer.

The same source runs under CPython and compiles under the pinned Codon, so the two reports can be
compared byte for byte. A problem file is tab-separated lines, one fact each:

    D card numerator denominator        the demand at a card
    N card prerequisite ...             the open prerequisites of a card
    F card                              a card of the ready frontier
    W card prerequisite numerator denominator    one dependency's own conductance
    E numerator denominator             the conductance of every other dependency
    .                                   the end of one problem
"""

from nemik.exact import Rat
from nemik.flow import Flow, solve_uncached
from nemik.num import Num


def number(text: str) -> Num:
    """Read a decimal integer of any size.

    Returns:
        The number.

    """
    out = Num(0)
    for char in text.removeprefix("-"):
        out = out * Num(10) + Num(ord(char) - ord("0"))
    return Num(0) - out if text.startswith("-") else out


def ratio(top: str, bottom: str) -> Rat:
    """Read a rational from its two decimal terms.

    Returns:
        The rational.

    """
    out = Rat()
    out.set_terms(number(top), number(bottom))
    return out


def report(flow: Flow) -> list[str]:
    """List every number of one answer in a fixed order.

    Returns:
        One tab-separated line per number.

    """
    out = [f"S\t{card}\t{flow.salience[card]}" for card in sorted(flow.salience)]
    out.extend(
        f"B\t{card}\t{source}\t{flow.fibre[card][source]}"
        for card in sorted(flow.fibre)
        for source in sorted(flow.fibre[card])
    )
    out.extend(f"T\t{card}\t{flow.stranded[card]}" for card in sorted(flow.stranded))
    out.extend(f"P\t{card}\t{flow.potential[card]}" for card in sorted(flow.potential))
    out.extend(f"C\t{u}\t{p}\t{flow.current[u, p]}" for u, p in sorted(flow.current))
    return out


def replay(text: str) -> list[str]:
    """Solve every problem in a problem file.

    Returns:
        Each answer's report, each ended by a "." line.

    """
    out: list[str] = []
    demand: dict[str, Rat] = {}
    needs: dict[str, list[str]] = {}
    front: set[str] = set()
    weights: dict[tuple[str, str], Rat] = {}
    edge = Rat(1)
    for line in text.split("\n"):
        parts = line.split("\t")
        kind = parts[0]
        if kind == "D":
            demand[parts[1]] = ratio(parts[2], parts[3])
        elif kind == "N":
            needs[parts[1]] = parts[2:]
        elif kind == "F":
            front.add(parts[1])
        elif kind == "W":
            weights[parts[1], parts[2]] = ratio(parts[3], parts[4])
        elif kind == "E":
            edge = ratio(parts[1], parts[2])
        elif kind == ".":
            out.extend(report(solve_uncached(demand, front, needs, weights, edge)))
            out.append(".")
            demand = {}
            needs = {}
            front = set()
            weights = {}
            edge = Rat(1)
    return out
