# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1833: nemik-hostroot reads its flags with nemik.flags, as argparse read them."""

import argparse
from pathlib import Path

import pytest

from nemik.hostroot_cli import BAD_USAGE, SWITCHES, USAGE, VALUED, parse_args

LINES = [
    [],
    ["--root", "/srv", "--pace"],
    ["--root=/srv", "--out", "/o.json", "--landings"],
    ["--log-activities", "--out=/o.json"],
    ["--answer", "/a.json"],
    ["--answer", "/a.json", "--answer=/b.json", "--pace"],
]
REFUSED = [["--nope"], ["stray"], ["--pace=1"], ["--out"], ["--root", "--pace"]]


class Old(argparse.Namespace):
    """What the argparse command line held before W1833."""

    root: Path
    out: Path | None
    answer: Path | None
    landings: bool
    log_activities: bool
    pace: bool


def _old(line: list[str]) -> Old:
    ap = argparse.ArgumentParser(prog="nemik-hostroot")
    ap.add_argument("--root", type=Path, default=Path.home() / "github")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--answer", type=Path, default=None)
    ap.add_argument("--landings", action="store_true")
    ap.add_argument("--log-activities", action="store_true")
    ap.add_argument("--pace", action="store_true")
    return ap.parse_args(line, namespace=Old())


@pytest.mark.parametrize("line", LINES)
def test_a_command_line_reads_as_it_did(line: list[str]) -> None:
    """Every option holds what argparse gave it, None for a path that was not given."""
    old, new = _old(line), parse_args(line)
    assert (new.root, new.out, new.answer) == (old.root, old.out, old.answer)
    switches = [new.landings, new.log_activities, new.pace]
    assert switches == [old.landings, old.log_activities, old.pace]


@pytest.mark.parametrize("line", REFUSED)
def test_what_argparse_refused_exits_two_and_says_why(
    line: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """The same exit status, with the usage and the reason on stderr and nothing on stdout."""
    with pytest.raises(SystemExit) as before:
        _old(line)
    capsys.readouterr()
    with pytest.raises(SystemExit) as after:
        parse_args(line)
    assert after.value.code == before.value.code == BAD_USAGE
    said = capsys.readouterr()
    assert not said.out
    assert "nemik-hostroot: error: " in said.err


@pytest.mark.parametrize("line", [["--help"], ["-h", "--nope"]])
def test_help_prints_every_flag_and_exits_zero(
    line: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    """USAGE is written beside the flags by hand, so one that it leaves out fails here."""
    with pytest.raises(SystemExit) as raised:
        parse_args(line)
    assert raised.value.code == 0
    assert capsys.readouterr().out.strip() == USAGE
    assert [name for name in (*VALUED, *SWITCHES) if name not in USAGE] == []
