# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1839: nemik-import reads its command line with nemik.flags, as argparse refused it."""

from __future__ import annotations

from pathlib import Path

from nemik.importer import read_options


def test_a_full_command_line_reads_to_the_format_file_and_queue() -> None:
    """The format, the exported file and --state are read, and nothing is wrong."""
    got = read_options(["--from", "issues", "tasks.json", "--state", "q.json"])
    assert (got.fmt, got.file, got.state, got.errors) == (
        "issues",
        Path("tasks.json"),
        Path("q.json"),
        [],
    )


def test_the_queue_defaults_and_the_equals_spelling_reads() -> None:
    """--state defaults to the repo's queue, and --from=mspdi is read like --from mspdi."""
    got = read_options(["--from=mspdi", "plan.xml"])
    assert got.fmt == "mspdi"
    assert got.state == Path(".claude/paths-forward.json")
    assert got.errors == []


def test_a_missing_format_and_a_missing_file_are_both_named() -> None:
    """An empty command line names each requirement argparse would have named."""
    got = read_options([])
    assert "the following arguments are required: --from" in got.errors
    assert "the following arguments are required: file" in got.errors


def test_an_unknown_format_and_a_second_file_are_refused() -> None:
    """A format outside mspdi and issues, and a word after the file, are errors."""
    got = read_options(["--from", "csv", "a.json", "b.json"])
    assert any("invalid choice" in line for line in got.errors)
    assert "unrecognized arguments: b.json" in got.errors


def test_a_flag_that_is_not_one_of_ours_is_unrecognized() -> None:
    """An unknown flag is named, not silently read as the file."""
    got = read_options(["--from", "issues", "--wat", "a.json"])
    assert any("--wat" in line for line in got.errors)
