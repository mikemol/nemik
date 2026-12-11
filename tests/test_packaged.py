# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2476: the path-beside-the-module reader gives what importlib.resources gives."""

from importlib.resources import files

import pytest

from nemik import packaged

SHAPES = "shapes.ttl"
MISSING = "no-such-file-w2476.txt"


def _shipped() -> list[str]:
    """List the data files the old reader sees.

    Returns:
        The names of the plain files in nemik's data package, sorted.

    """
    return sorted(item.name for item in files("nemik.data").iterdir() if item.is_file())


def test_every_shipped_data_file_reads_the_same_bytes_both_ways() -> None:
    """The oracle is the reader being replaced: same names, same bytes, for every file."""
    names = _shipped()
    assert SHAPES in names, "the control: the old reader does list the data files"
    for name in names:
        old = files("nemik.data").joinpath(name).read_bytes()
        assert packaged.exists(name), name
        assert packaged.raw(name) == old, name


def test_text_is_the_utf8_text_of_the_file() -> None:
    """The text reader decodes as UTF-8, as the callers' read_text(encoding) did."""
    old = files("nemik.data").joinpath(SHAPES).read_text(encoding="utf-8")
    assert packaged.text(SHAPES) == old
    assert old, "the control: the file is not empty"


def test_the_path_is_a_file_beside_the_module() -> None:
    """A caller that needs a path (a policy engine, a subprocess) gets the real file."""
    path = packaged.path_of(SHAPES)
    assert path.is_file()
    assert path.parent.name == packaged.DATA
    assert path.read_bytes() == packaged.raw(SHAPES)


def test_the_files_stand_in_names_the_same_directories_as_importlib_resources() -> None:
    """The drop-in `files` for the dotted names callers pass lists the same entries."""
    old = sorted(item.name for item in files("nemik.data").iterdir())
    assert old, "the control: the old reader lists the directory"
    assert sorted(item.name for item in packaged.files("nemik.data").iterdir()) == old
    rego = packaged.files("nemik").joinpath("data/wcag.rego")
    assert rego.read_bytes() == files("nemik").joinpath("data/wcag.rego").read_bytes()


def test_a_missing_file_does_not_exist_and_raises_when_read() -> None:
    """Absence is said, not read as empty."""
    assert not packaged.exists(MISSING)
    with pytest.raises(FileNotFoundError):
        packaged.text(MISSING)
    with pytest.raises(FileNotFoundError):
        packaged.raw(MISSING)
