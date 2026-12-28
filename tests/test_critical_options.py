# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1809: nemik-critical reads its flags with nemik.flags, as argparse read them."""

import argparse
from pathlib import Path

import pytest

from nemik.critical import BAD_USAGE, SWITCHES, USAGE, VALUED, Options, parse_args

ROOT = Path("/fleet")


def _read(line: list[str]) -> Options:
    options = Options(line, ROOT)
    assert options.errors == []
    return options


LINES = [
    [],
    ["--json"],
    ["--root", "/srv", "--fires"],
    ["--root=/srv", "--repo=a", "--card", "a:W1"],
    ["--repo", ""],
    ["--assume-done", "a:W1"],
    ["--assume-done", "a:W1", "b:W2", "--json"],
    ["--repo", "a", "--assume-done", "a:W1", "b:W2", "--card", "b:W2"],
    ["--repo", "a", "--repo", "b"],
]
REFUSED = [
    ["--nope"],
    ["stray"],
    ["--json=1"],
    ["--repo"],
    ["--root", "--json"],
    ["--assume-done"],
    ["--assume-done", "a:W1", "--json", "b:W2"],
]
HELP = [["--help"], ["-h"], ["--assume-done", "a:W1", "-h"]]


class Old(argparse.Namespace):
    """What the argparse command line held before W1809."""

    root: Path
    json: bool
    repo: str | None
    card: str | None
    assume_done: list[str]
    fires: bool


def _old(line: list[str]) -> Old:
    ap = argparse.ArgumentParser(prog="nemik-critical")
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo")
    ap.add_argument("--card")
    ap.add_argument("--assume-done", nargs="+", default=list[str]())
    ap.add_argument("--fires", action="store_true")
    return ap.parse_args(line, namespace=Old())


@pytest.mark.parametrize("line", LINES)
def test_a_command_line_reads_as_it_did(line: list[str]) -> None:
    """Every option holds what argparse gave it; a flag not given reads as the empty string."""
    old, new = _old(line), _read(line)
    assert new.root == old.root
    assert (new.json, new.fires) == (old.json, old.fires)
    assert (new.repo, new.card) == (old.repo or "", old.card or "")
    assert new.assume_done == old.assume_done


@pytest.mark.parametrize("line", REFUSED)
def test_what_argparse_refused_exits_two_and_says_why(
    line: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """The same exit status, with the usage and the reason on stderr and nothing on stdout."""
    with pytest.raises(SystemExit) as before:
        _old(line)
    capsys.readouterr()
    with pytest.raises(SystemExit) as after:
        parse_args(line, ROOT)
    assert after.value.code == before.value.code == BAD_USAGE
    said = capsys.readouterr()
    assert not said.out
    assert "nemik-critical: error: " in said.err


@pytest.mark.parametrize("line", HELP)
def test_help_prints_every_flag_and_exits_zero(
    line: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """USAGE is written beside the flags by hand, so one that it leaves out fails here."""
    with pytest.raises(SystemExit) as raised:
        parse_args(line, ROOT)
    assert raised.value.code == 0
    assert capsys.readouterr().out.strip() == USAGE
    assert [name for name in (*VALUED, *SWITCHES) if name not in USAGE] == []
