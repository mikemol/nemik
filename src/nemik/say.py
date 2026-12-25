# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1384: the one place a command writes its output, so a CLI's contract is not a bare print.

A command's stdout is its interface (a JSON document, a table, a list of argv lines), so it is
written on purpose, through these functions, not through `print` scattered over the source.
Pure and stdlib only, with no boolean or keyword-only parameter (the pinned Codon cannot parse a
bare star), so the Codon census can compile it.
"""

import os
import sys
from pathlib import Path


def write_whole(path: str, text: str) -> None:
    """Write a file whole or not at all, so a reader never sees half of it (nemik:W3112).

    The text goes to a hidden file beside `path` with this process's id in its name, then takes the
    name in one step. Two processes writing one path each have their own: with one name for all,
    the first to finish took the other's away. A write that fails removes its file; a process
    killed between the two steps leaves one, which nothing reads and a later process of the same id
    writes over.

    Args:
        path: Where the file goes; its directory exists. Text, so Path is no import for types only.
        text: The whole of it, written as UTF-8.

    """
    whole = Path(path)
    part = whole.with_name(f".{whole.name}.{os.getpid()}")
    try:
        part.write_text(text, encoding="utf-8")
        part.replace(whole)
    finally:
        part.unlink(missing_ok=True)


def say(text: str = "") -> None:
    """Write a line to stdout."""
    sys.stdout.write(text + "\n")


def say_raw(text: str) -> None:
    """Write text to stdout as given, with no newline added."""
    sys.stdout.write(text)


def warn(text: str) -> None:
    """Write a line to stderr."""
    sys.stderr.write(text + "\n")
