# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2796: a queue parked behind one of its own cards shows, among waits that are no fault."""

from rdflib import Graph

from nemik.adapter import NEMIK, OSLC_CM, STATE, waypoint_uri
from nemik.cardflags import undeclared_waits
from nemik.metrics import HELP, undeclared_lines

COUNT, WIDEST = "nemik_block_undeclared", "nemik_block_undeclared_widest"
PARKED = 5


def _graph(states: dict[str, str], waits: list[str], enables: list[str]) -> Graph:
    """Plant cards by cite and state, and edges written as `from to`.

    Returns:
        The graph.

    """
    g = Graph()
    for cite, state in states.items():
        g.add((waypoint_uri(*cite.split(":")), OSLC_CM.state, STATE[state]))
    for edges, name in ((waits, NEMIK.waitsFor), (enables, NEMIK.enables)):
        for edge in edges:
            source, target = (waypoint_uri(*c.split(":")) for c in edge.split())
            g.add((source, name, target))
    return g


def test_a_wait_counts_when_its_blocker_is_of_the_repo_and_does_not_enable_it() -> None:
    """A declared wait and one on another repo's card are other rules' business."""
    rows = [
        ("a:W1", ["a:W2", "a:W3", "b:W2"], ["a:W3"]),
        ("ab:W1", ["a:W2"], []),
    ]
    assert undeclared_waits(rows) == [("a:W1", "a:W2")]


def test_a_blanket_block_is_told_apart_from_as_many_scattered_ones() -> None:
    """The two repos have the same count, and only one of them has parked its queue."""
    states = {"a:W100": "ready", "c:W1": "ready"}
    waits: list[str] = []
    for n in range(PARKED):
        states.update({f"a:W{n}": "blocked", f"b:W{n}": "blocked", f"b:W9{n}": "ready"})
        waits += [f"a:W{n} a:W100", f"b:W{n} b:W9{n}"]
    assert undeclared_lines(_graph(states, waits, [])) == [
        f"# TYPE {COUNT} gauge",
        f'{COUNT}{{repo="a"}} {PARKED}',
        f'{COUNT}{{repo="b"}} {PARKED}',
        f'{COUNT}{{repo="c"}} 0',
        f"# TYPE {WIDEST} gauge",
        f'{WIDEST}{{repo="a"}} {PARKED}',
        f'{WIDEST}{{repo="b"}} 1',
        f'{WIDEST}{{repo="c"}} 0',
    ]


def test_only_a_blocked_card_behind_an_open_one_counts() -> None:
    """W1 is the one that does: W2 is worked, W3's blocker is done, W4's declares it."""
    states = {f"a:W{n}": "blocked" for n in (1, 3, 4)}
    states.update({"a:W2": "working", "a:W8": "done", "a:W9": "ready", "a:W7": "ready"})
    waits = ["a:W1 a:W9", "a:W2 a:W9", "a:W3 a:W8", "a:W4 a:W7"]
    lines = undeclared_lines(_graph(states, waits, ["a:W7 a:W4"]))
    assert f'{COUNT}{{repo="a"}} 1' in lines


def test_both_families_say_what_they_are() -> None:
    """The count alone reads as a fault, and it is not one."""
    assert {COUNT, WIDEST} <= HELP.keys()
