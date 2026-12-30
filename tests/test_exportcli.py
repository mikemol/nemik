# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W635: derived exports give the pod exactly the graph luthen's version-1 list gives."""

import json
from pathlib import Path

import pytest

from nemik import exportcli
from nemik.exportcli import BAD_USAGE, CANNOT_RUN, export
from nemik.exportwire import repo_symbols
from nemik.queuefiles import QUEUE, workstream_files
from nemik.serve import build_static

FLEET = Path(__file__).parent / "fixtures" / "fleet"


def _ids(out: Path) -> list[str]:
    """Read the published graph's node ids and states.

    Args:
        out: A static build's output directory.

    Returns:
        "id state" for each node, in published order.

    """
    doc: object = json.loads((out / "graph.json").read_text())
    found: object = doc.get("nodes") if isinstance(doc, dict) else None
    nodes: list[object] = found if isinstance(found, list) else []
    return [f"{n.get('id')} {n.get('state')}" for n in nodes if isinstance(n, dict)]


def _derive(withheld: Path, out: Path) -> int:
    """Run nemik-exports on the fixture fleet.

    Args:
        withheld: luthen's version-1 list.
        out: Where the exports go.

    Returns:
        The exit status.

    """
    return export(
        ["--root", str(FLEET), "--withheld", str(withheld), "--out", str(out)]
    )


ENTRY = '{"ref": "a:W1", "field": "title", "rule": "\\u00e9 \\"q\\""}'
SPACED = '{\n "version": 1,\n "as_of": "T1",\n "items": [\n  ' + ENTRY + "\n ]\n}\n"
LINE = (
    '{"items":[{"field":"title","ref":"a:W1","rule":"\\u00e9 \\"q\\""}],"version":1}\n'
)


def _unstamped(tmp_path: Path, text: str, capsys: pytest.CaptureFixture[str]) -> str:
    """Give the line that --unstamped prints for a list of this text.

    Returns:
        Its stdout.

    """
    withheld = tmp_path / "withheld.json"
    withheld.write_text(text, encoding="utf-8")
    assert export(["--withheld", str(withheld), "--unstamped"]) == 0
    return capsys.readouterr().out


@pytest.mark.parametrize(
    "text",
    [
        SPACED,
        SPACED.replace("T1", "T2"),
        SPACED.replace('"as_of": "T1"', '"as_of" : "T1"'),
        '{"items":[' + ENTRY.replace('": "', '":"') + '],"as_of":"T3","version":1}',
        '{"version": 1, "items": [' + ENTRY + "]}",
    ],
    ids=["spaced", "stamped again", "a space before the colon", "compact", "no stamp"],
)
def test_a_list_of_the_same_entries_prints_the_same_line(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W3316: a stamp, spaces and the order of members are no change of what is withheld."""
    assert _unstamped(tmp_path, text, capsys) == LINE


@pytest.mark.parametrize(
    "text",
    [
        SPACED.replace("a:W1", "a:W2"),
        SPACED.replace("title", "body"),
        SPACED.replace("\\u00e9", "e"),
        SPACED.replace(ENTRY, f"{ENTRY}, {ENTRY.replace('a:W1', 'b:W1')}"),
        SPACED.replace(ENTRY, ""),
        SPACED.replace('"ref"', '"as_of": "T1", "ref"'),
    ],
    ids=["ref", "field", "rule", "one more", "none", "a stamp in an entry"],
)
def test_a_changed_entry_prints_another_line(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W3316: the pod builds at once on it. Only the stamp of the whole list is left out."""
    assert text != SPACED
    assert _unstamped(tmp_path, text, capsys) != LINE


@pytest.mark.parametrize("text", ["", " ", "{not json", '["a:W1"]'])
def test_unstamped_prints_nothing_of_a_text_that_is_no_list(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An empty text here is no file at all. The loop then takes the reading for a change."""
    withheld = tmp_path / "withheld.json"
    if text:
        withheld.write_text(text, encoding="utf-8")
    assert export(["--withheld", str(withheld), "--unstamped"]) == CANNOT_RUN
    said = capsys.readouterr()
    assert not said.out
    assert said.err.startswith("ERROR: withheld list")


@pytest.mark.parametrize(
    ("words", "named"),
    [([], "--withheld is required"), (["--withheld", "l", "--out", "o"], "--out")],
)
def test_unstamped_takes_the_list_and_nothing_else(
    words: list[str], named: str, capsys: pytest.CaptureFixture[str]
) -> None:
    """It writes no export, so a directory to write them in is a mistake."""
    with pytest.raises(SystemExit) as left:
        export([*words, "--unstamped"])
    assert left.value.code == BAD_USAGE
    assert named in capsys.readouterr().err


def test_derived_exports_publish_what_the_v1_list_publishes(tmp_path: Path) -> None:
    """One withheld ref: a build from the derived exports equals a build from the v1 list."""
    repo, symbols = next(
        (r, s) for r, s in repo_symbols(workstream_files(FLEET, QUEUE)).items() if s
    )
    v1: dict[str, object] = {
        "version": 1,
        "as_of": "x",
        "items": [{"ref": f"{repo}:{symbols[0]}", "field": "title", "rule": "r"}],
    }
    withheld = tmp_path / "withheld.json"
    withheld.write_text(json.dumps(v1), encoding="utf-8")
    exports = tmp_path / "exports"
    assert _derive(withheld, exports) == 0
    build_static(FLEET, tmp_path / "v1", withheld)
    build_static(FLEET, tmp_path / "v2", withheld, exports=exports)
    assert _ids(tmp_path / "v2") == _ids(tmp_path / "v1")


def test_one_export_is_written_per_repo(tmp_path: Path) -> None:
    """Every repo under the root gets its <repo>.json."""
    withheld = tmp_path / "withheld.json"
    doc: dict[str, object] = {"version": 1, "as_of": "x", "items": []}
    withheld.write_text(json.dumps(doc), encoding="utf-8")
    assert _derive(withheld, tmp_path / "e") == 0
    written = sorted(p.stem for p in (tmp_path / "e").glob("*.json"))
    assert written == sorted(repo_symbols(workstream_files(FLEET, QUEUE)))


@pytest.mark.parametrize(
    ("words", "missing"),
    [
        (["--out", "OUT"], "--withheld is required"),
        (["--out", "OUT", "--withheld", ""], "--withheld is required"),
        (["--out", "OUT", "--withheld"], "--withheld: expected one argument"),
        (["--withheld", "list.json"], "--out is required"),
        (["--withheld", "list.json", "--out", ""], "--out is required"),
        (["--out", "OUT", "--withheld", "l", "--rot", "x"], "--rot"),
        (["--out", "OUT", "--withheld", "l", "stray"], "stray"),
    ],
)
def test_a_bad_command_line_is_refused_by_name_before_the_list_is_read(
    words: list[str],
    missing: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The list is required, as argparse held it: withheld.load never sees a path nobody named.

    MUTANT: with the requirement dropped, an unnamed list is Path(""), the working directory.
    """

    def load(path: Path) -> set[str]:
        raise AssertionError(path)

    monkeypatch.setattr(exportcli, "load", load)
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as left:
        export([str(out) if word == "OUT" else word for word in words])
    assert left.value.code == BAD_USAGE
    assert missing in capsys.readouterr().err
    assert not out.exists()


@pytest.mark.parametrize("word", ["--help", "-h"])
def test_help_names_every_flag_and_writes_nothing(
    word: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """It is asked for beside good flags, and it still only prints."""
    out = tmp_path / "out"
    with pytest.raises(SystemExit) as left:
        export(["--withheld", "list.json", "--out", str(out), word])
    assert not left.value.code
    said = capsys.readouterr().out
    assert [flag for flag in exportcli.VALUED if flag not in said] == []
    assert not out.exists()


def test_the_last_value_of_a_repeated_flag_counts(tmp_path: Path) -> None:
    """As argparse had it, and with the value after an equals sign."""
    words = ["--withheld", "a", "--withheld=b", f"--root={tmp_path}", "--out", "o"]
    read = exportcli.read_options(words)
    assert (read.withheld, read.out, read.root) == ("b", "o", tmp_path)


@pytest.mark.parametrize("text", ["", "{not json", "[]", '{"version": 2, "items": []}'])
def test_a_list_nobody_can_read_is_one_line_and_cannot_run(
    text: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik:W3167: it was a traceback and exit 1. An empty text here is no file at all."""
    withheld = tmp_path / "withheld.json"
    if text:
        withheld.write_text(text, encoding="utf-8")
    assert _derive(withheld, tmp_path / "e") == CANNOT_RUN
    said = capsys.readouterr()
    assert not said.out
    [line] = said.err.splitlines()
    assert line.startswith("ERROR: withheld list")
    assert not (tmp_path / "e").exists()


def test_a_list_that_cannot_be_opened_cannot_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The path is a directory: an OSError, told in one line as a refusal of the content is."""
    try:
        status = _derive(tmp_path, tmp_path / "e")
    except OSError as escaped:
        pytest.fail(f"a traceback in place of a line and exit 7: {escaped}")
    assert status == CANNOT_RUN
    said = capsys.readouterr()
    assert not said.out
    [line] = said.err.splitlines()
    assert line.startswith("ERROR: ")
    assert str(tmp_path) in line
    assert not (tmp_path / "e").exists()
