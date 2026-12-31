# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W779: nemik-hostroot writes the newest row of each resource, or says why it cannot."""

import json
from typing import TYPE_CHECKING

from nemik import hostroot_cli
from nemik.hostroot import read_document
from nemik.hostroot_cli import main
from nemik.queuefiles import QUEUE

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

FIRED = "2026-11-20T10:00:00Z"
FIRED_MS = 1795168800000


def _alert(name: str) -> str:
    """Write the store's export of an alert that fired once.

    Returns:
        One line of JSON.

    """
    row: dict[str, object] = {"metric": {"alertname": name}, "values": [1]}
    row["timestamps"] = [FIRED_MS]
    return json.dumps(row)


def _command(root: Path, queue: str) -> list[str]:
    """Write repo a's queue under a root.

    Returns:
        The command line that asks for a's cleared alerts.

    """
    path = root / "a" / ".claude" / QUEUE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(queue, encoding="utf-8")
    return ["--root", str(root), "--cleared-alerts", "a"]


def test_a_stub_is_printed_for_each_cleared_alert_with_no_retro(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W984: asked by both labels of an owner; a retro that quotes the trigger settles it."""
    asked: list[str] = []

    def answer(match: str, _root: Path) -> str:
        asked.append(match)
        return _alert("DiskFull" if 'repo="a"' in match else "CpuHot")

    monkeypatch.setattr(hostroot_cli, "vm_export", answer)
    assert main(_command(tmp_path, "{}")) == 0
    said = capsys.readouterr().out
    firing = 'ALERTS{alertstate="firing",severity!="info",'
    assert asked == [f'{firing}repo="a"}}', f'{firing}peer="a"}}']
    assert said.startswith("a: 2 cleared alerts with no retro, 0 with one")
    trigger = f"alert DiskFull cleared: it fired from {FIRED} to {FIRED}"
    assert f"  trigger: {trigger}\n" in said
    assert main(_command(tmp_path, f'{{"retros": [{{"trigger": "{trigger}"}}]}}')) == 0
    said = capsys.readouterr().out
    assert said.startswith("a: 1 cleared alerts with no retro, 1 with one")
    assert "DiskFull" not in said


def test_no_queue_and_no_store_are_no_clean_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MUTANT: status 0 would say that the repo has no alert to look back on."""

    def refuse(*_asked: object) -> str:
        message = "no store"
        raise OSError(message)

    monkeypatch.setattr(hostroot_cli, "vm_export", refuse)
    line = _command(tmp_path, "{}")
    for words, reason in ((line, "not read: no store"), ([*line[:3], "b"], "no queue")):
        assert main(words) == 1
        said = capsys.readouterr()
        assert not said.out
        assert reason in said.err


OLD = (
    '{"as_of": "2026-10-20T10:00:00Z", "gate": "", "id": "a", "reading": "r", '
    '"state": "blocked", "waitsFor": ["b"]}'
)
NEW = (
    '{"as_of": "2026-10-20T11:00:00Z", "gate": "", "id": "a", "reading": "r", '
    '"state": "done", "waitsFor": []}'
)


def _luthen(root: Path, body: str) -> None:
    """Put a luthen checkout under `root` whose vlogs_query runs `body`."""
    package = root / "luthen-observability" / "checks"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "vlogs_query.py").write_text(body, encoding="utf-8")


def _record(message: str) -> str:
    """Wrap a document in a record the way VictoriaLogs prints it.

    Returns:
        One line of JSON.

    """
    return '{"_msg": ' + json.dumps(message) + ', "stream": "host_root_frontier"}'


def test_the_newest_row_of_an_id_is_written(tmp_path: Path) -> None:
    """Two refreshes of one id leave one row, the later one."""
    lines = "\n".join([_record(OLD), _record(NEW)])
    _luthen(tmp_path, f"print({lines!r})\n")
    out = tmp_path / "host-root.json"
    assert main(["--root", str(tmp_path), "--out", str(out)]) == 0
    written = out.read_text(encoding="utf-8")
    assert '"state": "done"' in written
    assert '"state": "blocked"' not in written
    assert '"as_of": "2026-10-20T11:00:00Z"' in written


def test_the_document_reads_back_into_its_rows(tmp_path: Path) -> None:
    """What nemik-hostroot writes, read_document returns: the stamp and each row's fields."""
    lines = "\n".join([_record(OLD), _record(NEW)])
    _luthen(tmp_path, f"print({lines!r})\n")
    out = tmp_path / "host-root.json"
    assert main(["--root", str(tmp_path), "--out", str(out)]) == 0
    as_of, rows = read_document(out.read_text(encoding="utf-8"))
    assert as_of.endswith("Z")
    assert [(row.ident, row.state, row.waits_for) for row in rows] == [
        ("a", "done", [])
    ]


def test_a_tool_that_fails_writes_nothing(tmp_path: Path) -> None:
    """A failing query is exit 1 and no file, so a stale document is not refreshed by a bad run."""
    _luthen(tmp_path, "raise SystemExit(2)\n")
    out = tmp_path / "host-root.json"
    assert main(["--root", str(tmp_path), "--out", str(out)]) == 1
    assert not out.exists()


def test_an_answer_with_no_readable_row_writes_nothing(tmp_path: Path) -> None:
    """Garbage lines are skipped; with nothing left, exit 1 and no file."""
    _luthen(tmp_path, 'print("not json")\n')
    out = tmp_path / "host-root.json"
    assert main(["--root", str(tmp_path), "--out", str(out)]) == 1
    assert not out.exists()
