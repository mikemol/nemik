# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3205, W2139: a pyproject.toml that is there and cannot be read is told as unreadable.

It used to read as missing, the state of a file that lacks the dependency. nemik.tomlreader refuses
a date, which TOML allows, so a good file could have been told as one that declares nothing.
"""

from typing import TYPE_CHECKING

import pytest
from rdflib import Graph, Literal

from nemik.adapter import NEMIK, bind, workstream_uri
from nemik.check import adoption_state, survey
from nemik.metrics import adoption_lines
from nemik.tomlreader import TomlError

if TYPE_CHECKING:
    from pathlib import Path

BAD_BYTES = b"\xff\xfe\x00\x80"
DATED = b'[project]\nname = "x"\nreleased = 1979-05-27\n'
WIRED = '[project]\nname = "x"\ndependencies = ["mikemol-pathsforward"]\n'
EMPTY = """{"version": 1, "counter": 1, "project_root": "/x",
  "residue": [], "waypoints": []}"""
NO_DATES = "line 3: dates and times are not supported"


def _queue(repo: Path) -> Path:
    """Make the repository's .claude directory and name its queue file.

    Returns:
        The queue path whose parent is the .claude directory.

    """
    (repo / ".claude").mkdir(parents=True)
    return repo / ".claude" / "paths-forward.json"


def _beside(repo: Path, text: bytes) -> None:
    (repo / "sub").mkdir()
    (repo / "sub" / "pyproject.toml").write_bytes(text)


@pytest.mark.parametrize(
    ("text", "why"),
    [
        (DATED, NO_DATES),
        (BAD_BYTES, "'utf-8' codec can't decode byte 0xff"),
        (b"this is [not toml", "line 1: expected ="),
    ],
)
def test_a_root_pyproject_that_cannot_be_read_is_unreadable_not_missing(
    text: bytes, why: str, tmp_path: Path
) -> None:
    """A good file with a date, bytes that are no text, and a file that is not TOML.

    MUTANT: folded back into missing, a repo that installs its writer is told that it does not.
    """
    queue = _queue(tmp_path)
    (tmp_path / "pyproject.toml").write_bytes(text)
    assert adoption_state(queue).startswith(f"unreadable: pyproject.toml: {why}")


def test_the_readers_error_is_a_value_error() -> None:
    """The state catches ValueError: another kind would end the whole check."""
    assert issubclass(TomlError, ValueError)


def test_a_file_that_cannot_be_opened_gives_its_reason_and_no_host_path(
    tmp_path: Path,
) -> None:
    """The state is published, and an OSError's own text holds the full path."""
    queue = _queue(tmp_path)
    (tmp_path / "pyproject.toml").mkdir()
    state = adoption_state(queue)
    assert state == "unreadable: pyproject.toml: Is a directory"
    assert str(tmp_path) not in state


def test_an_unreadable_pyproject_one_level_down_leaves_the_repo_undecided(
    tmp_path: Path,
) -> None:
    """It might be the one that ships the package; a root that declares it still decides."""
    queue = _queue(tmp_path)
    _beside(tmp_path, BAD_BYTES)
    assert adoption_state(queue).startswith("unreadable: sub/pyproject.toml: ")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\n')
    assert adoption_state(queue).startswith("unreadable: sub/pyproject.toml: ")
    (tmp_path / "pyproject.toml").write_text(WIRED, encoding="utf-8")
    assert adoption_state(queue) == "declared"


def test_the_check_warns_with_the_file_and_the_line(tmp_path: Path) -> None:
    """nemik-check says that it does not know, and why, and not to install what may be there."""
    _queue(tmp_path / "x").write_text(EMPTY, encoding="utf-8")
    (tmp_path / "x" / "pyproject.toml").write_bytes(DATED)
    ((repo, _, findings),) = survey(tmp_path)
    said = [text for level, _, text in findings if level == "Warning"]
    assert repo == "x"
    assert [t for t in said if f"is not known: pyproject.toml: {NO_DATES}" in t]
    assert not [t for t in said if "uv add" in t]


def test_the_gauge_carries_the_state_without_the_reason() -> None:
    """A reason in a label would make a series of each error."""
    g = Graph()
    bind(g)
    state = Literal(f"unreadable: pyproject.toml: {NO_DATES}")
    g.add((workstream_uri("x"), NEMIK.pathsforwardAdoption, state))
    assert adoption_lines(g)[1:] == [
        'nemik_pathsforward_adoption{repo="x",state="unreadable"} 1'
    ]
