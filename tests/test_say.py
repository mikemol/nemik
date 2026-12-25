# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1384: the output module writes a line to stdout, raw text to stdout, a line to stderr."""

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from nemik import hostroot_cli, vtodo
from nemik.roundcli import NO_LANDINGS, write_round_file
from nemik.rounddigest import remember
from nemik.say import say, say_raw, warn, write_whole

if TYPE_CHECKING:
    from collections.abc import Callable

THIS = 41
OTHER = 42
FRONTIER = (
    '{"as_of": "2026-10-20T10:00:00Z", "gate": "", "id": "a", "reading": "r", '
    '"state": "blocked", "waitsFor": ["b"]}'
)


def _as(monkeypatch: pytest.MonkeyPatch, pid: int) -> None:
    """Make os.getpid answer `pid`."""
    monkeypatch.setattr(os, "getpid", lambda: pid)


def _write_round(path: Path) -> None:
    write_round_file({}, NO_LANDINGS, path)


def _write_digest(path: Path) -> None:
    remember("abc", str(path))


def _write_feed(path: Path) -> None:
    root = path.parent / "root"
    root.mkdir(exist_ok=True)
    opt = str(path.parent / "ics.toml")
    vtodo.main(["--root", str(root), "--opt-in", opt, "--out", str(path)])


def _write_frontier(path: Path) -> None:
    checks = path.parent / "luthen-observability" / "checks"
    checks.mkdir(parents=True, exist_ok=True)
    (checks / "__init__.py").write_text("", encoding="utf-8")
    line = '{"_msg": ' + json.dumps(FRONTIER) + ', "stream": "host_root_frontier"}'
    (checks / "vlogs_query.py").write_text(f"print({line!r})\n", encoding="utf-8")
    assert hostroot_cli.main(["--root", str(path.parent), "--out", str(path)]) == 0


@pytest.mark.parametrize(
    "write", [_write_round, _write_digest, _write_feed, _write_frontier]
)
def test_each_file_nemik_writes_whole_has_a_temporary_name_per_process(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, write: Callable[[Path], None]
) -> None:
    """MUTANT: a writer with a fixed name of its own, whatever the name, uses it for both."""
    real = Path.replace
    seen: list[str] = []

    def watched(self: Path, target: Path) -> Path:
        if target == tmp_path / "kept.json":
            seen.append(self.name)
        return real(self, target)

    monkeypatch.setattr(Path, "replace", watched)
    for pid in (THIS, OTHER):
        _as(monkeypatch, pid)
        write(tmp_path / "kept.json")
    assert seen == [f".kept.json.{THIS}", f".kept.json.{OTHER}"]


def test_two_processes_writing_one_file_do_not_share_a_temporary_one(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The second writer runs whole while the first is between its two steps, and both succeed.

    MUTANT: any one name for every writer: the second takes the first's file, whose rename fails.
    """
    path = tmp_path / "round.json"
    real = Path.replace
    seen: list[str] = []

    def interrupted(self: Path, target: Path) -> Path:
        seen.append(self.name)
        if len(seen) == 1:
            _as(monkeypatch, OTHER)
            write_whole(str(path), "second")
            assert path.read_text(encoding="utf-8") == "second"
            _as(monkeypatch, THIS)
        return real(self, target)

    monkeypatch.setattr(Path, "replace", interrupted)
    _as(monkeypatch, THIS)
    write_whole(str(path), "first")
    assert path.read_text(encoding="utf-8") == "first"
    assert [name.rpartition(".")[2] for name in seen] == [str(THIS), str(OTHER)]
    assert [p.name for p in tmp_path.iterdir()] == ["round.json"]


def test_a_write_that_fails_keeps_the_old_file_and_leaves_nothing_beside_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The rename fails: the reader still has the old file, and the temporary one is gone."""
    path = tmp_path / "round.json"
    write_whole(str(path), "old")

    def refused(self: Path, target: Path) -> Path:
        raise OSError(self.name, target.name)

    monkeypatch.setattr(Path, "replace", refused)
    with pytest.raises(OSError, match=r"round\.json"):
        write_whole(str(path), "new")
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["round.json"]


def test_say_writes_one_line_to_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """A line goes to stdout with its newline, and nothing goes to stderr."""
    say("hello")
    say()
    seen = capsys.readouterr()
    assert seen.out == "hello\n\n"
    assert not seen.err


def test_say_raw_adds_no_newline(capsys: pytest.CaptureFixture[str]) -> None:
    """Raw text reaches stdout exactly as given."""
    say_raw("a")
    say_raw("b\n")
    assert capsys.readouterr().out == "ab\n"


def test_warn_writes_to_stderr_only(capsys: pytest.CaptureFixture[str]) -> None:
    """A warning is a stderr line and leaves stdout empty."""
    warn("careful")
    seen = capsys.readouterr()
    assert seen.err == "careful\n"
    assert not seen.out
