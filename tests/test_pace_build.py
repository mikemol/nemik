# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1197: the pace file's header names the build that computed it, or says unknown."""

from importlib.metadata import distributions
from typing import TYPE_CHECKING

from nemik.hostroot_cli import UNKNOWN_BUILD, build_sha, with_build
from nemik.pacepublish import read_pace

if TYPE_CHECKING:
    from pathlib import Path

SHA = "15d9bd68897eb12d9374094477987103118461d1"
HEADER = '{"as_of": "2026-10-28T01:34:23Z", "window": "10"}'
ROW = (
    '{"repo": "nemik", "ratchet": "mypy-baseline.json", "state": "ok", '
    '"observed": "5", "required": "2", "value": "4444", "horizon": "40"}'
)
GIT_INSTALL = f'{{"vcs_info": {{"vcs": "git", "commit_id": "{SHA}"}}}}'
# direct_url.json texts that record no whole lower-case commit: each reads as unknown
UNRECORDED = [
    "",
    "not json",
    '{"dir_info": {"editable": true}}',
    f'{{"vcs_info": {{"commit_id": "{SHA[:12]}"}}}}',
    f'{{"vcs_info": {{"commit_id": "{SHA.upper()}"}}}}',
    '{"vcs_info": {"commit_id": "dirty"}}',
    '["vcs_info"]',
    # nemik:W3029: a value of another type where PEP 610 has an object or a string
    '{"vcs_info": ["git"]}',
    '{"vcs_info": "git"}',
    '{"vcs_info": {"commit_id": 5}}',
    '{"vcs_info": {"commit_id": null}}',
]


def _install(site: Path, version: str = "0.0.0") -> Path:
    """Make what an installer leaves beside the package.

    Returns:
        Where its direct_url.json goes; the file is not there yet.

    """
    info = site / f"nemik-{version}.dist-info"
    info.mkdir()
    named = f"Name: nemik\nVersion: {version}\n"
    (info / "METADATA").write_text(named, encoding="utf-8")
    return info / "direct_url.json"


def test_the_header_gains_a_third_key_and_the_file_still_reads() -> None:
    """The build is third after as_of and window, the rows are untouched, read_pace parses it."""
    text = with_build(f"{HEADER}\n{ROW}\n", SHA)
    lines = text.splitlines()
    assert lines[0] == (
        '{"as_of": "2026-10-28T01:34:23Z", "window": "10", "build": "' + SHA + '"}'
    )
    assert lines[1] == ROW
    as_of, window, rows = read_pace(text)
    assert (as_of, window, len(rows)) == ("2026-10-28T01:34:23Z", 10, 1)


def test_a_git_install_names_its_commit(tmp_path: Path) -> None:
    """The vcs_info commit_id of 40 lower-case hex is the build."""
    _install(tmp_path).write_text(GIT_INSTALL, encoding="utf-8")
    assert build_sha(tmp_path) == SHA


def test_the_file_read_is_the_one_importlib_reads(tmp_path: Path) -> None:
    """nemik:W1835: the path is written by hand here, and importlib finds the same text."""
    _install(tmp_path).write_text(GIT_INSTALL, encoding="utf-8")
    found = distributions(name="nemik", path=[str(tmp_path)])
    assert [one.read_text("direct_url.json") for one in found] == [GIT_INSTALL]


def test_anything_but_a_whole_lowercase_sha_is_unknown(tmp_path: Path) -> None:
    """Luthen's egress gate removes the file for a short, upper-case or free-text build."""
    record = _install(tmp_path)
    for text in UNRECORDED:
        record.write_text(text, encoding="utf-8")
        assert build_sha(tmp_path) == UNKNOWN_BUILD, text
    record.write_bytes(b"\xff\xfe")
    assert build_sha(tmp_path) == UNKNOWN_BUILD


def test_no_install_and_no_direct_url_are_unknown(tmp_path: Path) -> None:
    """nemik:W3029: a tree has no dist-info beside it, an install from an index no record."""
    assert build_sha(tmp_path) == UNKNOWN_BUILD
    _install(tmp_path)
    assert build_sha(tmp_path) == UNKNOWN_BUILD


def test_two_installs_beside_the_package_are_unknown(tmp_path: Path) -> None:
    """Either could be the one that runs, and a wrong commit is worse than none."""
    _install(tmp_path).write_text(GIT_INSTALL, encoding="utf-8")
    _install(tmp_path, "0.0.1").write_text(GIT_INSTALL, encoding="utf-8")
    assert build_sha(tmp_path) == UNKNOWN_BUILD
