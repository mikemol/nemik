# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2080: the build cache is bounded, so a stale or oversized file cannot keep the pod down.

The pod's builder was OOM-killed on every start because /srv/.cache/build-caches.json had grown to
193 MB (flow solves of graph versions long gone) and load() parsed all of it before comparing the
stamp. The file is now refused by size, refused by the stamp in its first bytes before it is parsed,
and written with only the solves the build used.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from nemik import cachestore, flow
from nemik.exact import Rat

if TYPE_CHECKING:
    from pathlib import Path

OTHER_STAMP = "0" * cachestore.STAMP_LEN
STALE_KEY: flow.SolveKey = ""
ONE_SOLVE = 1
TWO_SOLVES = 2
PAST_THE_LIMIT = 14620  # bits, about 4400 decimal digits, over CPython's default 4300
WIDE_BITS = 14300  # 4300 decimal digits are about 14285 bits
DEEP = 200_000  # lists, one in the next


def _refuse_to_parse(directory: Path, name: str) -> dict[str, object]:
    """Stand in for the JSON parse and fail the test if load reaches it.

    Raises:
        AssertionError: always, because the file should never have been parsed.

    """
    msg = f"{directory / name} was parsed"
    raise AssertionError(msg)


def test_a_file_over_the_cap_is_a_cold_start_and_is_not_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file larger than the cap is not read into memory at all."""
    monkeypatch.setattr(cachestore, "MAX_BYTES", 100)
    monkeypatch.setattr(cachestore, "_blob", _refuse_to_parse)
    body = {"stamp": cachestore.stamp(), "pad": "x" * 400}
    (tmp_path / cachestore.NAME).write_text(json.dumps(body, separators=(",", ":")))
    assert not cachestore.load(tmp_path)


def test_a_file_with_another_stamp_is_a_cold_start_and_is_not_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stamp is read from the first bytes, so a stale file costs a few bytes, not a parse."""
    monkeypatch.setattr(cachestore, "_blob", _refuse_to_parse)
    body = {"stamp": OTHER_STAMP, "shaclinc": {}, "flow": ["D", []], "terms": []}
    (tmp_path / cachestore.NAME).write_text(json.dumps(body, separators=(",", ":")))
    assert not cachestore.load(tmp_path)


@pytest.mark.parametrize("before", [b"\xef\xbb\xbf", b" ", b"\n"])
def test_a_good_cache_after_other_bytes_is_not_parsed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: bytes
) -> None:
    """nemik:W2083: JSON's reader takes each of them, and save writes none of them."""
    flow.reset_solves()
    cachestore.save(tmp_path)
    saved = tmp_path / cachestore.NAME
    saved.write_bytes(before + saved.read_bytes())
    monkeypatch.setattr(cachestore, "_blob", _refuse_to_parse)
    assert not cachestore.load(tmp_path)


def test_a_file_whose_stamp_is_not_first_is_not_parsed(tmp_path: Path) -> None:
    """nemik:W2083: the right stamp stands second, after a nesting too deep for the JSON reader.

    That raised RecursionError out of load, which its callers do not catch.
    """
    deep = "[" * DEEP + "]" * DEEP
    text = f'{{"deep":{deep},"stamp":"{cachestore.stamp()}"}}'
    with pytest.raises(RecursionError):
        json.loads(text)
    (tmp_path / cachestore.NAME).write_text(text, encoding="utf-8")
    assert not cachestore.load(tmp_path)


def test_a_file_with_this_stamp_under_the_cap_is_still_restored(
    tmp_path: Path,
) -> None:
    """The guards do not turn a good cache into a cold start."""
    body = {
        "stamp": cachestore.stamp(),
        "shaclinc": {},
        "flow": ["D", []],
        "terms": [],
    }
    (tmp_path / cachestore.NAME).write_text(json.dumps(body, separators=(",", ":")))
    flow.reset_solves()
    assert cachestore.load(tmp_path)


def test_a_saved_file_starts_with_the_stamp_the_peek_reads(tmp_path: Path) -> None:
    """save() writes the stamp first, which is what _worth_parsing relies on."""
    flow.reset_solves()
    cachestore.save(tmp_path)
    head = (tmp_path / cachestore.NAME).read_bytes()[: len(cachestore.STAMP_HEAD)]
    assert head == cachestore.STAMP_HEAD


def test_only_the_solves_a_build_used_are_exported() -> None:
    """A restored solve nobody asked for belongs to a graph that is gone, so it is not kept."""
    flow.reset_solves()
    stale = flow.Flow(salience={}, fibre={}, stranded={}, potential={}, current={})
    flow.import_solves({STALE_KEY: stale})
    flow.solve({"a": Rat(1)}, {"a": ["b"]}, {"b"})
    assert len(flow.export_solves()) == TWO_SOLVES
    used = flow.export_used_solves()
    assert len(used) == ONE_SOLVE
    assert STALE_KEY not in used


def test_terms_past_the_decimal_digit_limit_are_saved_and_restored(
    tmp_path: Path,
) -> None:
    """nemik:W2810: CPython refuses to print an int of over 4300 digits, and save must not need to.

    The web builder saves before it publishes, so a save that raises stops every later snapshot.
    A solve's inputs are small weights and its results are what grow, so the wide number is put
    into a result of a solve with small inputs.
    """
    wide = Rat((1 << PAST_THE_LIMIT) + 1, (1 << PAST_THE_LIMIT) + 3)
    flow.reset_solves()
    flow.solve({"a": Rat(1)}, {"a": ["b"]}, {"b"}).salience["b"] = wide
    assert cachestore.save(tmp_path) > 0
    flow.reset_solves()
    assert cachestore.load(tmp_path)
    again = flow.solve({"a": Rat(1)}, {"a": ["b"]}, {"b"})
    assert again.salience["b"] == wide
    assert again.salience["b"].numerator.bit_length() > WIDE_BITS


def test_a_save_after_a_restore_drops_the_unused_solves(tmp_path: Path) -> None:
    """The file does not grow by the solves of every earlier graph: the cache heals itself."""
    flow.reset_solves()
    stale = flow.Flow(salience={}, fibre={}, stranded={}, potential={}, current={})
    flow.import_solves({STALE_KEY: stale})
    flow.solve({"a": Rat(1)}, {"a": ["b"]}, {"b"})
    cachestore.save(tmp_path)
    flow.reset_solves()
    assert cachestore.load(tmp_path)
    assert len(flow.export_solves()) == ONE_SOLVE
