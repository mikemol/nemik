# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3328: the hooks of a repo, judged with real files and links on a small host."""

import json
from typing import TYPE_CHECKING

import pytest

from nemik.hookplace import BUILD, HOST, PINNED, SCRIPT, VENV
from nemik.hookread import (
    ABSENT,
    ANY_PROJECT,
    CANNOT_RUN,
    HELD,
    INSTALL,
    MISSING,
    OWNER,
    UNKNOWN,
    UNREAD,
    Host,
    Settings,
    findings,
    kind,
    said,
)

if TYPE_CHECKING:
    from pathlib import Path

SHA = "67671235b9276fd56a971b22b58124824b3e013c"
TOOL = "live/nemik/bin/guard"


def _put(path: Path) -> Path:
    """Write a program that can run.

    Returns:
        Its path.

    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _host(tmp: Path) -> Host:
    """Make a home with one pinned tool, and a fleet with one repo, as luthen's installer does.

    Returns:
        The host.

    """
    install = tmp / INSTALL
    _put(install / f"by-sha/{SHA}/nemik/bin/guard")
    (install / "live").mkdir()
    (install / "live/nemik").symlink_to(install / f"by-sha/{SHA}/nemik")
    (install / "manifest.json").write_text('{"tools": {"nemik": {}}}', encoding="utf-8")
    (tmp / "github/a").mkdir(parents=True)
    return Host(tmp, tmp / "github")


def _settings(*words: str) -> str:
    hooks = [{"type": "command", "command": command} for command in words]
    events: dict[str, object] = {"PreToolUse": [{"hooks": hooks}]}
    settings: dict[str, object] = {"hooks": events}
    return json.dumps(settings)


def test_a_program_is_judged_where_its_links_lead(tmp_path: Path) -> None:
    """Each kind on a real tree. A launcher, a build's link, a dead link and a file with no x."""
    host = _host(tmp_path)
    repo = tmp_path / "github/a"
    _put(repo / "hooks/bin/guard")
    _put(tmp_path / "b/execroot/_main/bazel-out/k8/bin/.venv/bin/guard")
    (repo / ".venv").symlink_to(tmp_path / "b/execroot/_main/bazel-out/k8/bin/.venv")
    _put(repo / "own/.venv/bin/guard")
    (repo / "gone").symlink_to(repo / "nothing")
    _put(repo / "plain").chmod(0o644)
    short = tmp_path / ".local/bin/guard"
    short.parent.mkdir(parents=True)
    short.symlink_to(tmp_path / INSTALL / TOOL)
    here = '"$CLAUDE_PROJECT_DIR/'
    expected = {
        f'"$HOME/{INSTALL}/{TOOL}"': PINNED,
        "~/.local/bin/guard": PINNED,
        f'BLOCK=1 {here}hooks/bin/guard" --x': SCRIPT,
        f'{here}.venv/bin/guard"': BUILD,
        f'{here}own/.venv/bin/guard"': VENV,
        f'{here}gone"': MISSING,
        f'{here}never"': MISSING,
        f'{here}plain"': CANNOT_RUN,
        "hooks/bin/guard": SCRIPT,
        "python3 x.py": HOST,
        '"$OTHER/guard"': UNKNOWN,
    }
    assert {c: kind(c, str(repo), host) for c in expected} == expected


def test_a_pinned_repo_has_no_row_and_one_launcher_makes_one(tmp_path: Path) -> None:
    """The planted fault: the same settings with one hook moved into the checkout."""
    host = _host(tmp_path)
    repo = tmp_path / "github/a"
    _put(repo / "hooks/bin/guard")
    good = f'"$HOME/{INSTALL}/{TOOL}"'
    bad = 'BLOCK=1 "$CLAUDE_PROJECT_DIR/hooks/bin/guard"'
    assert said(_settings(good, good), str(repo), host) == []
    [(severity, text)] = said(_settings(good, bad), str(repo), host)
    assert severity == "Violation"
    assert text.startswith(f"of 2 session hooks 1 start {SCRIPT}: ")


def test_faults_are_counted_and_what_is_not_known_is_said_apart(tmp_path: Path) -> None:
    """A command that cannot be placed is no fault, and it is not passed in silence."""
    host = _host(tmp_path)
    repo = str(tmp_path / "github/a")
    rows = said(_settings("/no/such", "/no/other", '"$X/y"'), repo, host)
    assert [severity for severity, _ in rows] == ["Violation", "Warning"]
    assert rows[0][1].startswith(f"of 3 session hooks 2 start {MISSING}: ")
    assert rows[1][1] == f"of 3 session hooks 1 have {UNKNOWN}: not judged"


@pytest.mark.parametrize("text", ["", "{not json", "[]"])
def test_settings_nobody_can_read_are_a_violation(text: str, tmp_path: Path) -> None:
    """MUTANT: no row here says that a repo with a broken file has nothing wrong."""
    [(severity, words)] = said(text, "/a", _host(tmp_path))
    assert severity == "Violation"
    assert words.startswith("COULD NOT READ the hooks of /a: ")


def test_a_host_with_no_manifest_is_refused(tmp_path: Path) -> None:
    """The caller says that it judged nothing; it does not call every hook a fault, or none."""
    with pytest.raises(OSError, match=r"manifest\.json"):
        Host(tmp_path, tmp_path / "github")


def test_each_repo_has_its_own_rows_and_a_good_one_has_none(tmp_path: Path) -> None:
    """No file, a file that git cannot give and a file with nothing wrong are three answers."""
    _host(tmp_path)
    good = _settings(f'"$HOME/{INSTALL}/{TOOL}"')
    files = [
        Settings("good", "/good", HELD, good),
        Settings("bad", "/bad", HELD, _settings("/no/such")),
        Settings("none", "/none", ABSENT, ""),
        Settings("lost", "/lost", UNREAD, ""),
        Settings(OWNER, ANY_PROJECT, HELD, _settings('"$CLAUDE_PROJECT_DIR/x"', "/n")),
    ]
    found = findings(files, tmp_path, tmp_path / "github")
    severities = {repo: [row[0] for row in rows] for repo, rows in found.items()}
    assert severities == {
        "bad": ["Violation"],
        "none": ["Warning"],
        "lost": ["Violation"],
        OWNER: ["Violation", "Warning"],
    }
    assert found["lost"][0][1].startswith("COULD NOT READ ")
    assert all(words.startswith("~/.claude/") for _, words in found[OWNER])


def test_the_user_level_file_may_be_absent_and_may_not_be_unreadable(
    tmp_path: Path,
) -> None:
    """It is no repo's commit, so neither state is told in the words of one."""
    _host(tmp_path)
    fleet = tmp_path / "github"
    absent = Settings(OWNER, ANY_PROJECT, ABSENT, "")
    assert findings([absent], tmp_path, fleet) == {}
    unread = Settings(OWNER, ANY_PROJECT, UNREAD, "")
    assert findings([unread], tmp_path, fleet) == {
        OWNER: [("Violation", "COULD NOT READ ~/.claude/settings.json")]
    }


@pytest.mark.parametrize("manifest", ["", "{not json", '{"tools": {}}'])
def test_with_no_manifest_the_fleet_is_said_to_be_not_judged(
    manifest: str, tmp_path: Path
) -> None:
    """An empty text here is no file at all. MUTANT: no row reads as a fleet with nothing wrong."""
    _host(tmp_path)
    path = tmp_path / INSTALL / "manifest.json"
    path.unlink()
    if manifest:
        path.write_text(manifest, encoding="utf-8")
    files = [Settings("bad", "/bad", HELD, _settings("/no/such"))]
    [(repo, [(severity, words)])] = findings(files, tmp_path, tmp_path).items()
    assert (repo, severity) == (OWNER, "Warning")
    assert "NOT JUDGED" in words
