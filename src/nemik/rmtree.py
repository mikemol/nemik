# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2558: recursive directory removal without shutil, written for Codon.

A symlink is unlinked, never followed, so a link to a directory outside the tree leaves that
directory alone. A path that does not exist raises FileNotFoundError, as shutil.rmtree does.
"""

from pathlib import Path


def rmtree(path: str) -> None:
    """Remove a directory and everything under it.

    Args:
        path: The directory to remove.

    Raises:
        FileNotFoundError: `path` does not exist.
        NotADirectoryError: `path` is a symlink or not a directory.

    """
    top = Path(path)
    if not top.exists() and not top.is_symlink():
        raise FileNotFoundError(path)
    if top.is_symlink() or not top.is_dir():
        raise NotADirectoryError(path)
    pending: list[Path] = [top]
    visited: list[Path] = []
    while len(pending) > 0:
        here = pending.pop()
        visited.append(here)
        for child in here.iterdir():
            if child.is_dir() and not child.is_symlink():
                pending.append(child)
            else:
                child.unlink()
    # visited holds each directory before its children, so removing from the end goes bottom-up
    while len(visited) > 0:
        visited.pop().rmdir()
