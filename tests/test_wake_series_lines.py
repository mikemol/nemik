# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1281: nemik-wake --series-lines prints one liveness line per repo from luthen's series."""

import json
import time
from typing import TYPE_CHECKING

import pytest

from nemik.adapter import queue_graph
from nemik.check import wake_main as main
from nemik.luthenseries import parse
from nemik.wake import series_lines

if TYPE_CHECKING:
    from pathlib import Path

    from rdflib import Graph

AS_OF = 1_793_000_000
STAMP = "2026-10-26T07:33:20Z"


def _text(repos: dict[str, object], as_of: int = AS_OF) -> str:
    body = {"version": 1, "as_of": as_of, "liveness": repos, "tokens": []}
    return json.dumps(body)


def test_a_measured_repo_prints_its_verdict_and_the_snapshots_instant() -> None:
    """Each line is repo, verdict, as_of, and every line carries the same as_of."""
    repos: dict[str, object] = {
        "nemik": {"verdict": "ok", "last_tick": AS_OF - 5},
        "linux-sources": {"verdict": "dormant"},
    }
    series = parse(_text(repos), AS_OF + 1, 900)
    assert series_lines(series, []) == [
        f"linux-sources dormant {STAMP}",
        f"nemik ok {STAMP}",
    ]


def test_a_repo_with_no_series_reads_no_sample_never_ok_or_dormant() -> None:
    """A repo the graph knows and the series does not, or one with an empty verdict."""
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}, "quiet": {"verdict": ""}}
    series = parse(_text(repos), AS_OF, 900)
    assert series_lines(series, ["nemik", "ghost"]) == [
        f"ghost no sample {STAMP}",
        f"nemik ok {STAMP}",
        f"quiet no sample {STAMP}",
    ]


def _graph(tmp_path: Path) -> Graph:
    queue = tmp_path / "q.json"
    payload: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 1,
        "residue": [],
        "waypoints": [{"symbol": "W1", "title": "t", "status": "ready"}],
    }
    queue.write_text(json.dumps(payload))
    return queue_graph("life", queue)


def test_the_mode_prints_the_lines_from_the_snapshot_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The graph's workstream with no series line prints no sample beside the series' own."""
    snapshot = tmp_path / "luthen-series.json"
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}}
    snapshot.write_text(_text(repos, int(time.time())))
    main(["--series-lines", "--series", str(snapshot)], _graph(tmp_path))
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in lines] == [["life", "no"], ["nemik", "ok"]]
    assert lines[0].split()[1:3] == ["no", "sample"]


def test_a_snapshot_older_than_the_bound_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A stopped producer must not read as live: nothing on stdout, the reason on stderr, exit 1."""
    snapshot = tmp_path / "luthen-series.json"
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}}
    snapshot.write_text(_text(repos))
    with pytest.raises(SystemExit) as refused:
        main(
            ["--series-lines", "--series", str(snapshot), "--series-max-age", "60"],
            _graph(tmp_path),
        )
    captured = capsys.readouterr()
    assert refused.value.code == 1
    assert not captured.out
    assert "series: as_of is" in captured.err


def test_a_missing_snapshot_is_refused_the_same_way(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No file is a refusal with a reason, not an empty success."""
    with pytest.raises(SystemExit) as refused:
        main(
            ["--series-lines", "--series", str(tmp_path / "absent.json")],
            _graph(tmp_path),
        )
    assert refused.value.code == 1
    assert capsys.readouterr().err.startswith("series: ")


def _forbidden(*_args: object) -> object:
    message = "the series-only mode loaded the queue graph"
    raise AssertionError(message)


def test_series_only_names_the_given_repos_and_loads_no_queue(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A repo passed with --repo and absent from the series reads no sample; survey never runs."""
    monkeypatch.setattr("nemik.check.survey", _forbidden)
    snapshot = tmp_path / "luthen-series.json"
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}}
    snapshot.write_text(_text(repos, int(time.time())))
    argv = ["--series-only", "--series", str(snapshot), "--repo", "github"]
    main(argv)
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in lines] == [["github", "no"], ["nemik", "ok"]]
    assert lines[0].split()[1:3] == ["no", "sample"]


def test_series_only_without_repos_lists_just_the_series(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no --repo the lines are the series' own repos, and the queue is still not loaded."""
    monkeypatch.setattr("nemik.check.survey", _forbidden)
    snapshot = tmp_path / "luthen-series.json"
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}}
    snapshot.write_text(_text(repos, int(time.time())))
    main(["--series-only", "--series", str(snapshot)])
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in lines] == [["nemik", "ok"]]


def test_series_only_refuses_a_stale_snapshot_like_series_lines(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The max-age refusal is shared: reason on stderr, nothing on stdout, exit 1."""
    snapshot = tmp_path / "luthen-series.json"
    repos: dict[str, object] = {"nemik": {"verdict": "ok"}}
    snapshot.write_text(_text(repos))
    argv = ["--series-only", "--series", str(snapshot), "--series-max-age", "60"]
    with pytest.raises(SystemExit) as refused:
        main(argv)
    captured = capsys.readouterr()
    assert refused.value.code == 1
    assert not captured.out
    assert "series: as_of is" in captured.err


def _fresh_snapshot(path: Path) -> None:
    repos: dict[str, object] = {
        "nemik": {"verdict": "ok"},
        "mtools": {"verdict": "ok"},
        "estate": {"verdict": "dormant"},
    }
    path.write_text(_text(repos, int(time.time())), encoding="utf-8")


def test_only_prints_exactly_the_named_repos(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The series' other repos are left out; a named repo with no series reads no sample."""
    monkeypatch.setattr("nemik.check.survey", _forbidden)
    snapshot = tmp_path / "luthen-series.json"
    _fresh_snapshot(snapshot)
    argv = ["--series-only", "--only", "--series", str(snapshot)]
    main([*argv, "--repo", "nemik", "--repo", "github"])
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in lines] == [["github", "no"], ["nemik", "ok"]]


def test_only_without_a_repo_refuses_and_prints_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Naming nothing under --only is a mistake, not an empty success."""
    snapshot = tmp_path / "luthen-series.json"
    _fresh_snapshot(snapshot)
    with pytest.raises(SystemExit) as refused:
        main(["--series-only", "--only", "--series", str(snapshot)])
    captured = capsys.readouterr()
    assert refused.value.code == 1
    assert not captured.out
    assert "--only needs at least one --repo" in captured.err


def test_the_default_snapshot_is_in_luthens_export_tree(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With no --series and none under the host's fleet, the export tree's file is read.

    The control: another root is never answered from there, but told its own file is missing.
    """
    export = tmp_path / "export"
    export.mkdir()
    _fresh_snapshot(export / "luthen-series.json")
    root = tmp_path / "root"
    root.mkdir()
    monkeypatch.setattr("nemik.pacecli.EXPORT_TREE", export)
    monkeypatch.setattr("nemik.pacecli.host_fleet", lambda: root)
    words = ["--series-only", "--only", "--repo", "mtools", "--root"]
    main([*words, str(root)])
    lines = capsys.readouterr().out.splitlines()
    assert [ln.split()[:2] for ln in lines] == [["mtools", "ok"]]
    with pytest.raises(SystemExit):
        main([*words, str(tmp_path)])
    assert str(tmp_path / "luthen-series.json") in capsys.readouterr().err
