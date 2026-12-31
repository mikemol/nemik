# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik.adapter.editable_install tells an editable install from a package install.

nemik:W3298: it finds the install's record along the path by itself. So each answer is held to the
one of importlib.metadata over the same directories, which are real ones, and to this very install.
"""

import json
import sys
from importlib.metadata import distributions
from typing import TYPE_CHECKING

import pytest

from nemik import adapter
from nemik.tomlview import table

if TYPE_CHECKING:
    from pathlib import Path

# nemik:W3375: one record as pip writes it, and as uv does, which puts no space after a colon
EDITABLE = '{"url": "file:///x", "dir_info": {"editable": true}}'
EDITABLES = [EDITABLE, '{"url":"file:///x","dir_info":{"editable":true}}']
PACKAGE = '{"url": "file:///x", "dir_info": {}}'
PACKAGES = [PACKAGE, '{"url":"file:///x","dir_info":{"editable":false}}']
NO_RECORD = ""


def _install(site: Path, record: str) -> str:
    """Write the dist-info directory of an install of nemik.

    Args:
        site: The directory it is installed in.
        record: The text of its direct_url.json; an install from an index has none.

    Returns:
        The directory, as an entry of sys.path.

    """
    info = site / "nemik-0.1.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: nemik\nVersion: 0.1\n")
    if record:
        (info / "direct_url.json").write_text(record)
    return str(site)


def _by_the_library(places: list[str]) -> bool:
    """Ask importlib.metadata for the first install, and read its record for the flag.

    Returns:
        True when that install has a record and the flag in it is true.

    """
    for found in distributions(name="nemik", path=places):
        record: object = json.loads(found.read_text("direct_url.json") or "{}")
        return table(table(record).get("dir_info")).get("editable") is True
    return False


@pytest.mark.parametrize("record", [*EDITABLES, *PACKAGES, NO_RECORD])
def test_editable_install_is_detected_and_a_package_install_is_not(
    record: str, tmp_path: Path
) -> None:
    """The install that the path reaches first answers, whatever a later one says.

    An install with no record has answered: the editable one behind it is not the one that runs.
    """
    editable = record in EDITABLES
    empty = tmp_path / "empty"
    empty.mkdir()
    first = _install(tmp_path / "first", record)
    other = _install(tmp_path / "second", PACKAGE if editable else EDITABLE)
    places = [str(tmp_path / "gone"), str(empty), first, other]
    assert adapter.editable_install(places) is _by_the_library(places)
    assert adapter.editable_install(places) is editable


def test_no_install_is_not_an_editable_one(tmp_path: Path) -> None:
    """A path without nemik, and an empty path, have no record."""
    assert not adapter.editable_install([str(tmp_path)])
    assert not adapter.editable_install([])


def test_this_install_answers_as_the_library_says() -> None:
    """The real sys.path, with whatever stands in it."""
    assert adapter.editable_install(sys.path) is _by_the_library(sys.path)
