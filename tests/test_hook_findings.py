# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3328: nemik-check reads each repo's committed hooks, or its file when it has no commit."""

import json
from typing import TYPE_CHECKING

from mikemol.procrun.proc import capture

from nemik.check import add_hook_findings, committed_settings, survey_inputs
from nemik.hookread import ABSENT, HELD, INSTALL, OWNER, SETTINGS

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

WHO = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.com",
    "PATH": "/usr/bin:/bin",
}


def _hooks(command: str) -> str:
    hook: dict[str, object] = {"type": "command", "command": command}
    settings: dict[str, object] = {"hooks": {"Stop": [{"hooks": [hook]}]}}
    return json.dumps(settings)


def _repo(fleet: Path, name: str, command: str) -> Path:
    """Make a repo's directory with a queue, and with a settings file when a command is given.

    Returns:
        The directory.

    """
    repo = fleet / name
    (repo / ".claude").mkdir(parents=True)
    (repo / ".claude/paths-forward.json").write_text("{}", encoding="utf-8")
    if command:
        (repo / SETTINGS).write_text(_hooks(command), encoding="utf-8")
    return repo


def _commit(repo: Path) -> None:
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "q"]):
        done = capture(["git", "-C", str(repo), *args], env=WHO)
        assert done.returncode == 0, done.stderr


def _host(home: Path) -> Path:
    """Give a home a manifest of one tool.

    Returns:
        The fleet's directory.

    """
    (home / INSTALL).mkdir(parents=True)
    manifest = home / INSTALL / "manifest.json"
    manifest.write_text('{"tools": {"nemik": {}}}', encoding="utf-8")
    return home / "github"


def test_a_commit_is_judged_and_not_the_edit_after_it(tmp_path: Path) -> None:
    """The commit is what the repo's sessions start with; a file never committed is not it."""
    repo = _repo(tmp_path, "a", "/committed")
    _commit(repo)
    (repo / SETTINGS).write_text(_hooks("/edited"), encoding="utf-8")
    held = committed_settings("a", repo)
    assert (held.state, "/committed" in held.text) == (HELD, True)
    bare = _repo(tmp_path, "b", "")
    _commit(bare)
    (bare / SETTINGS).write_text(_hooks("/edited"), encoding="utf-8")
    assert committed_settings("b", bare).state == ABSENT


def test_a_directory_with_no_commit_is_judged_by_its_file(tmp_path: Path) -> None:
    """The host's own is no git repository. MUTANT: git's silence there read as COULD NOT READ."""
    plain = _repo(tmp_path, "host", "/on-disk")
    held = committed_settings("host", plain)
    assert (held.state, "/on-disk" in held.text) == (HELD, True)
    young = _repo(tmp_path, "young", "")
    assert capture(["git", "-C", str(young), "init", "-q"], env=WHO).returncode == 0
    assert committed_settings("young", young).state == ABSENT


def test_the_rows_are_filed_under_their_repos_beside_what_is_there(
    tmp_path: Path,
) -> None:
    """The fault that is planted in one repo and in the user-level file is told of those two."""
    fleet = _host(tmp_path)
    _commit(_repo(fleet, "bad", "/no/such/guard"))
    _commit(_repo(fleet, "good", "python3 guard.py"))
    (tmp_path / ".claude").mkdir()
    (tmp_path / SETTINGS).write_text(_hooks("/no/such/other"), encoding="utf-8")
    by_repo = {"bad": [("Info", "W1", "was here")], "good": []}
    add_hook_findings(fleet, tmp_path, by_repo)
    assert {repo: [row[0] for row in rows] for repo, rows in by_repo.items()} == {
        "bad": ["Info", "Violation"],
        "good": [],
        OWNER: ["Violation"],
    }


def test_an_export_of_the_queues_has_no_checkout_to_judge(tmp_path: Path) -> None:
    """MUTANT: the export's own directory was taken for each repo's, and was told of every one."""
    fleet = _host(tmp_path)
    (fleet / "a").mkdir(parents=True)
    (fleet / "a/paths-forward.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".claude").mkdir()
    (tmp_path / SETTINGS).write_text(_hooks("/no/such/guard"), encoding="utf-8")
    by_repo: dict[str, list[tuple[str, str, str]]] = {}
    add_hook_findings(fleet, tmp_path, by_repo)
    assert by_repo == {}


def test_a_kept_answer_is_not_used_when_the_hooks_or_the_installs_moved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The survey's answer rests on both files, so each is a part of its key (survey_inputs)."""
    fleet = _host(tmp_path)
    _commit(_repo(fleet, "a", "/x"))
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / ".claude").mkdir()
    for name in (SETTINGS, f"{INSTALL}/manifest.json", f"github/a/{SETTINGS}"):
        before = b"".join(survey_inputs(fleet, digest=True))
        (tmp_path / name).write_text('{"marker": "moved"}', encoding="utf-8")
        assert b"".join(survey_inputs(fleet, digest=True)) != before, name
