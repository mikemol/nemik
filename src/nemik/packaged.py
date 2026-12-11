# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2476: the data files nemik ships, read by a path beside this module.

About sixteen modules read a packaged file with importlib.resources
(`files("nemik.data").joinpath(name).read_text()`), and the pinned Codon has no
importlib.resources, so each of them, and every module that imports one, reaches that wall
(45 of the pairs in codon-walls.json when this was measured). The files are ordinary files in
`data/` beside this module in every way nemik is installed (the wheel, the image, the bazel
venv), so a path built from this file's own location reads them with nothing Codon lacks.

This is the leaf the readers move to, one module at a time. Only pathlib, so the Codon census
compiles it.
"""

from pathlib import Path

DATA = "data"


def path_of(name: str) -> Path:
    """Give the path of a packaged data file.

    Args:
        name: The file's name under nemik's data directory (`shapes.ttl`).

    Returns:
        The path beside this module; the file need not exist.

    """
    return Path(__file__).resolve().parent / DATA / name


def files(package: str) -> Path:
    """Give the directory of a nemik package, standing in for importlib.resources.files.

    Args:
        package: A dotted name under nemik (`nemik` or `nemik.data`).

    Returns:
        The directory beside this module that the name points at, so a caller's
        `.joinpath(name).read_text()` reads the same file the old reader did.

    """
    here = Path(__file__).resolve().parent
    for part in package.split(".")[1:]:
        here /= part
    return here


def exists(name: str) -> bool:
    """Say whether a packaged data file is there.

    Returns:
        True when the name is a file in the data directory.

    """
    return path_of(name).is_file()


def text(name: str) -> str:
    """Read a packaged data file as UTF-8 text.

    Returns:
        The file's text. A missing file raises FileNotFoundError, as the old reader did.

    """
    return path_of(name).read_text(encoding="utf-8")


def raw(name: str) -> bytes:
    """Read a packaged data file as bytes.

    Returns:
        The file's bytes. A missing file raises FileNotFoundError.

    """
    return path_of(name).read_bytes()
