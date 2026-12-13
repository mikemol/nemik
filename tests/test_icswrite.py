# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1943: nemik.icswrite is the mikemol.pathsforward.ics writer, held equal on a table."""

from mikemol.pathsforward import ics

from nemik import icswrite

STRINGS = [
    "",
    "plain",
    "a\\b",
    "semi;colon",
    "com,ma",
    "line\nbreak",
    "crlf\r\nbreak",
    "all\\;,\r\n\n together",
    "x" * 75,
    "x" * 76,
    "x" * 300,
    "é" * 40,
    "é" * 38 + "ab",
    "日本語" * 30,
    "\U0001f600" * 25,
    "ab" + "\U0001f600" * 30,
]
LIMIT = 75


def test_escape_equals_the_package_on_every_string() -> None:
    """Each string escapes the same, backslash first."""
    for text in STRINGS:
        assert icswrite.escape(text) == ics.escape(text)


def test_fold_equals_the_package_and_keeps_every_physical_line_in_75_octets() -> None:
    """Folding agrees, no physical line is over 75 octets and none splits a character."""
    for text in STRINGS:
        got = icswrite.fold(text)
        assert got == ics.fold(text)
        assert all(len(part.encode()) <= LIMIT for part in got)
        assert "".join(part[1:] if at else part for at, part in enumerate(got)) == text


def test_serialize_equals_the_package_and_ends_each_line_with_crlf() -> None:
    """The joined text agrees and always ends with a CRLF."""
    got = icswrite.serialize(STRINGS)
    assert got == ics.serialize(STRINGS)
    assert got.endswith("\r\n")
    assert icswrite.serialize([]) == ics.serialize([])
    assert not icswrite.serialize([])
