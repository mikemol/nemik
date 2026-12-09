# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2804: make flow problems from a seed, for the Codon and CPython solves to be compared.

The fleet's real problems name other repositories' cards, so the gate's problems are made here: a
layered dependency graph with skips, whose exact answers run past a machine int, as the fleet's do.
"""

from flow_replay import replay

from nemik.exact import Rat
from nemik.flow import export_solves, reset_solves, solve

SEED = 20261208
LAYERS = 9
WIDTH = 5
PROBLEMS = 3
# one past enough distinct solves to push the first out of a cache of 512
EVICTING = 516


class Draw:
    """A linear congruential generator both runtimes compute alike."""

    state: int

    def __init__(self, seed: int) -> None:
        """Start from a seed."""
        self.state = seed

    def below(self, bound: int) -> int:
        """Draw the next number.

        Returns:
            A number from 0 to bound - 1.

        """
        self.state = (self.state * 1103515245 + 12345) % 2147483648
        return (self.state >> 8) % bound


def name(layer: int, place: int) -> str:
    """Name the card at a place in a layer.

    Returns:
        "r:W<n>".

    """
    return f"r:W{layer * WIDTH + place + 1}"


def problem(draw: Draw) -> list[str]:
    """Make one problem: each card needs two or three cards below it; the lowest layer is ready.

    Returns:
        The problem's lines in flow_replay's format.

    """
    out: list[str] = []
    for place in range(WIDTH):
        out.extend(
            (
                f"D\t{name(0, place)}\t{1 + draw.below(9)}\t{1 + draw.below(7)}",
                f"F\t{name(LAYERS - 1, place)}",
            )
        )
    for layer in range(LAYERS - 1):
        for place in range(WIDTH):
            below = {name(layer + 1, draw.below(WIDTH)) for _ in range(3)}
            below.add(name(layer + 1, place))
            if layer + 2 < LAYERS and draw.below(4) == 0:
                below.add(name(layer + 2, draw.below(WIDTH)))
            needs = sorted(below)
            out.append("\t".join(["N", name(layer, place), *needs]))
            if draw.below(3) == 0:
                top, bottom = 1 + draw.below(97), 1 + draw.below(89)
                out.append(f"W\t{name(layer, place)}\t{needs[0]}\t{top}\t{bottom}")
    out.extend((f"E\t{1 + draw.below(5)}\t{1 + draw.below(5)}", "."))
    return out


def asked(demand: int) -> str:
    """Ask the cached solve for one small problem and show where the demand went.

    Returns:
        A report line with the salience of the one ready card.

    """
    return "K\t" + str(solve({"a": Rat(demand)}, {"a": ["b"]}, {"b"}).salience["b"])


def cached() -> list[str]:
    """Run the cached entry production calls, through a miss, a hit and an eviction.

    Returns:
        The answers, and how many solves are held after more than the cache's bound.

    """
    reset_solves()
    out = [asked(1), asked(1)]
    for demand in range(2, EVICTING):
        asked(demand)
    out.extend((asked(1), "K\t" + str(len(export_solves()))))
    return out


def lines() -> list[str]:
    """Make the problems and solve them, then exercise the cache.

    Returns:
        The replay's report followed by the cache's answers.

    """
    draw = Draw(SEED)
    text: list[str] = []
    for _ in range(PROBLEMS):
        text.extend(problem(draw))
    return replay("\n".join(text)) + cached()
