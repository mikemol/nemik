# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2558: rmtree removes a nested tree, leaves symlink targets alone and refuses non-trees."""

from pathlib import Path

import pytest

from nemik.rmtree import rmtree

DEPTH = 6
DOWN = Path("down")


def build(root: Path) -> None:
    """Make a nested tree with a file at every level."""
    here = root
    for level in range(DEPTH):
        here.mkdir(exist_ok=True)
        (here / f"f{level}.txt").write_text("x", encoding="utf-8")
        (here / f"side{level}").mkdir()
        (here / f"side{level}" / "g.txt").write_text("y", encoding="utf-8")
        here /= DOWN


def test_removes_nested_tree(tmp_path: Path) -> None:
    """Remove every file and directory, the root included."""
    root = tmp_path / "tree"
    build(root)
    rmtree(str(root))
    assert not root.exists()


def test_symlink_to_directory_is_unlinked_not_followed(tmp_path: Path) -> None:
    """Remove a link to an outside directory and leave that directory whole."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("k", encoding="utf-8")
    root = tmp_path / "tree"
    root.mkdir()
    (root / "link").symlink_to(outside, target_is_directory=True)
    rmtree(str(root))
    assert not root.exists()
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "k"


def test_missing_path_raises(tmp_path: Path) -> None:
    """Raise FileNotFoundError for a path that does not exist."""
    with pytest.raises(FileNotFoundError):
        rmtree(str(tmp_path / "absent"))


def test_file_path_raises(tmp_path: Path) -> None:
    """Raise NotADirectoryError for a regular file."""
    target = tmp_path / "plain.txt"
    target.write_text("z", encoding="utf-8")
    with pytest.raises(NotADirectoryError):
        rmtree(str(target))
    assert target.exists()


def test_empty_directory(tmp_path: Path) -> None:
    """Remove a directory with nothing in it."""
    root = tmp_path / "empty"
    root.mkdir()
    rmtree(str(root))
    assert not root.exists()
