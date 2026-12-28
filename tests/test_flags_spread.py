# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1809: a flag that takes several words, read as argparse's nargs="+" reads it."""

import argparse

import pytest

from nemik.flags import parse_flags, spread

NAME = "--done"
LINES = [
    [],
    ["--done", "a"],
    ["--done", "a", "b", "c"],
    ["--done", "a", "b", "--json"],
    ["--json", "--done", "a", "b", "--repo", "r"],
    ["--done=a"],
    ["--done", "-", "b"],
]
REFUSED = [
    ["--done"],
    ["--done", "--json"],
    ["--done=a", "b"],
    ["--done", "a", "--json", "b"],
    ["--done", "a", "--repo", "r", "b"],
    ["b", "--json"],
    ["--done", "a", "-x"],
]


class Old(argparse.Namespace):
    """What argparse read, typed."""

    done: list[str]
    repo: str
    json: bool


def _argparse(line: list[str]) -> Old:
    ap = argparse.ArgumentParser()
    ap.add_argument(NAME, nargs="+", default=list[str]())
    ap.add_argument("--repo", default="")
    ap.add_argument("--json", action="store_true")
    return ap.parse_args(line, namespace=Old())


@pytest.mark.parametrize("line", LINES)
def test_the_words_are_the_ones_argparse_reads(line: list[str]) -> None:
    """Each command line gives the same words, the same --repo and the same switch."""
    old = _argparse(line)
    new = parse_flags(spread(line, NAME), [NAME, "--repo"], ["--json"])
    assert new.errors == []
    assert new.rest == []
    assert new.every(NAME) == old.done
    assert new.first("--repo", "") == old.repo
    assert new.has("--json") == old.json


@pytest.mark.parametrize("line", REFUSED)
def test_what_argparse_refuses_is_refused(line: list[str]) -> None:
    """No word at all, or a word that belongs to no flag, is named and never dropped."""
    with pytest.raises(SystemExit):
        _argparse(line)
    new = parse_flags(spread(line, NAME), [NAME, "--repo"], ["--json"])
    assert new.errors or new.rest


def test_a_flag_given_twice_keeps_the_words_of_both() -> None:
    """The deliberate difference: argparse dropped the first flag's words without a word."""
    line = ["--done", "a", "b", "--done", "c"]
    assert _argparse(line).done == ["c"]
    assert parse_flags(spread(line, NAME), [NAME], []).every(NAME) == ["a", "b", "c"]
