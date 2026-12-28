# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2988: a cache file of the right stamp but the wrong shape is a cold start."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from nemik import cachestore, flow, shaclinc
from nemik.exact import Rat

if TYPE_CHECKING:
    from pathlib import Path

DEPTH = 200_000
GOOD_RUN = {"triples": [[0, 0, 0]], "results": [[0, [["Violation", "m", "s"]]]]}
RAT = ["F", "0x1", "0x2"]
FLOW = ["W", ["D", []], ["D", []], ["D", []], ["D", []], ["D", []]]
FULL_FLOW = [
    "W",
    ["D", [["a", RAT]]],
    ["D", [["a", ["D", [["b", RAT]]]]]],
    ["D", [["a", RAT]]],
    ["D", [["a", RAT]]],
    ["D", [[["T", ["a", "b"]], RAT]]],
]


def _w(slot: int, value: object) -> dict[str, object]:
    """Build a flow part whose one solve is FLOW with `slot` replaced by `value`.

    Returns:
        The replacement for the "flow" part of a file.

    """
    parts: list[object] = list(FLOW)
    parts[slot] = value
    return {"flow": ["D", [["k", parts]]]}


def _run(**part: object) -> dict[str, object]:
    """Build a shaclinc part holding one run with the named fields replaced.

    Returns:
        The replacement for the "shaclinc" part of a file.

    """
    run: dict[str, object] = {"triples": [], "results": []}
    run.update(part)
    return {"shaclinc": {"run": run}}


WRONG: dict[str, dict[str, object]] = {
    "terms is a number": {"terms": 5},
    "a term is a number": {"terms": [5]},
    "a term reads as no term": {"terms": [""]},
    "shaclinc is a list": {"shaclinc": [GOOD_RUN]},
    "a run is a number": {"shaclinc": {"run": 5}},
    "triples is an object": _run(triples={}),
    "results is an object": _run(results={}),
    "a triple index is a boolean": _run(triples=[[False, 0, 0]]),
    "a triple second index is a boolean": _run(triples=[[0, False, 0]]),
    "a triple third index is a boolean": _run(triples=[[0, 0, False]]),
    "a triple index is a string": _run(triples=[["0", 0, 0]]),
    "a triple has four items": _run(triples=[[0, 0, 0, 0]]),
    "a focus index is a boolean": _run(results=[[False, []]]),
    "a result pair has three items": _run(results=[[0, [], 0]]),
    "a severity is a number": _run(results=[[0, [[1, "m", "s"]]]]),
    "a message is a number": _run(results=[[0, [["v", 1, "s"]]]]),
    "a source is a number": _run(results=[[0, [["v", "m", 1]]]]),
    "a result row is short": _run(results=[[0, [["v", "m"]]]]),
    "a result row has four items": _run(results=[[0, [["v", "m", "s", "x"]]]]),
    "flow is a number": {"flow": 5},
    "flow has an unknown tag over a well-formed payload": _w(0, "X"),
    "a Fraction has two items": _w(1, ["D", [["a", ["F", "0x1"]]]]),
    "a tuple tag has no items": _w(5, ["D", [[["T"], RAT]]]),
    "a flow has five items": {"flow": ["D", [["k", ["W", *FLOW[1:5]]]]]},
    "a solve is a number": {"flow": ["D", [["k", 5]]]},
    "a solve key is a number": {"flow": ["D", [[5, FLOW]]]},
    "a solve pair has three items": {"flow": ["D", [["k", FLOW, 1]]]},
    "a flow holds bare fractions": {
        "flow": ["D", [["k", ["W", RAT, RAT, RAT, RAT, RAT]]]]
    },
    "a salience value is a number": _w(1, ["D", [["a", 5]]]),
    "a fibre value is a number": _w(2, ["D", [["a", ["D", [["b", 5]]]]]]),
    "a fibre key is a number": _w(2, ["D", [[1, ["D", []]]]]),
    "a stranded value is a number": _w(3, ["D", [["a", 5]]]),
    "a potential value is a number": _w(4, ["D", [["a", 5]]]),
    "a current value is a number": _w(5, ["D", [[["T", ["a", "b"]], 5]]]),
    "a salience key is a number": _w(1, ["D", [[1, RAT]]]),
    "a current key is a pair of numbers": _w(5, ["D", [[["T", [1, 2]], RAT]]]),
    "a current key second element is a number": _w(5, ["D", [[["T", ["a", 1]], RAT]]]),
    "a current key is two letters of text": _w(5, ["D", [["ab", RAT]]]),
    "a tuple holds text, not an array": _w(5, ["D", [[["T", "ab"], RAT]]]),
}


def _write(directory: Path, **parts: object) -> None:
    """Write a cache file with this build's stamp, the stamp first, the parts as given.

    With no spaces, as save writes it: a file with another head is refused before its shape is read
    (nemik:W2083), and each wrong shape would pass for that reason.
    """
    blob: dict[str, object] = {"stamp": cachestore.stamp()}
    blob.update(parts)
    text = json.dumps(blob, separators=(",", ":"))
    assert text.encode().startswith(cachestore.STAMP_HEAD)
    (directory / cachestore.NAME).write_text(text)


def _whole(**over: object) -> dict[str, object]:
    """Build the parts of a well-formed file, with the named parts replaced.

    Returns:
        The parts.

    """
    parts: dict[str, object] = {
        "terms": ["<urn:a>"],
        "shaclinc": {"run": GOOD_RUN},
        "flow": ["D", [["k", FLOW]]],
    }
    parts.update(over)
    return parts


def test_a_well_formed_file_loads(tmp_path: Path) -> None:
    """The positive control: the fixture the malformed cases vary loads."""
    shaclinc.reset_cache()
    flow.reset_solves()
    _write(tmp_path, **_whole())
    assert cachestore.load(tmp_path) is True
    assert list(shaclinc.export_cache()) == ["run"]
    assert list(flow.export_solves()) == ["k"]
    shaclinc.reset_cache()
    flow.reset_solves()


def test_a_full_flow_loads_with_every_value_a_fraction(tmp_path: Path) -> None:
    """A Flow whose five parts are filled, one of them keyed by a tuple, loads exactly."""
    shaclinc.reset_cache()
    flow.reset_solves()
    _write(tmp_path, **_whole(flow=["D", [["k", FULL_FLOW]]]))
    assert cachestore.load(tmp_path) is True
    half = Rat(1, 2)
    assert flow.export_solves()["k"] == flow.Flow(
        salience={"a": half},
        fibre={"a": {"b": half}},
        stranded={"a": half},
        potential={"a": half},
        current={("a", "b"): half},
    )
    shaclinc.reset_cache()
    flow.reset_solves()


@pytest.mark.parametrize("over", list(WRONG.values()), ids=list(WRONG))
def test_a_wrong_shape_is_a_cold_start(tmp_path: Path, over: dict[str, object]) -> None:
    """Each wrong shape reads back as a cold start and leaves both caches empty."""
    shaclinc.reset_cache()
    flow.reset_solves()
    _write(tmp_path, **_whole(**over))
    assert cachestore.load(tmp_path) is False
    assert not shaclinc.export_cache()
    assert not flow.export_solves()


def test_a_zero_denominator_fraction_raises_from_a_stamped_file(tmp_path: Path) -> None:
    """Known hole (nemik:W3034): the decode raises it, and load catches only five types."""
    _write(tmp_path, **_whole(flow=["D", [["k", ["F", "0x1", "0x0"]]]]))
    with pytest.raises(ZeroDivisionError):
        cachestore.load(tmp_path)


def test_a_deeply_nested_file_raises_from_load_when_it_is_stamped(
    tmp_path: Path,
) -> None:
    """Known hole (nemik:W3034), for a stamped file alone: any other is not parsed (W2083)."""
    held = tmp_path / cachestore.NAME
    held.write_text("[" * DEPTH)
    assert cachestore.load(tmp_path) is False
    held.write_text(f'{{"stamp":"{cachestore.stamp()}","terms":' + "[" * DEPTH)
    with pytest.raises(RecursionError):
        cachestore.load(tmp_path)
