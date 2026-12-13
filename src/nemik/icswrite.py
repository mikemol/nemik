# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1943: RFC 5545 content lines, written in tree: escaping, folding and CRLF.

A port of mikemol.pathsforward.ics (escape, fold, serialize) so the pure half of nemik.vtodo needs
no mikemol library, which is a Codon wall (docs/vtodo-codon.md, nemik:W2565). It takes lists, not
an Iterable, and measures a character's UTF-8 size from its ordinal, so it needs no encode. A test
holds it equal to the package on a table of strings.
"""

LIMIT = 75
ONE_OCTET_BELOW = 0x80
TWO_OCTETS_BELOW = 0x800
THREE_OCTETS_BELOW = 0x10000


def escape(value: str) -> str:
    """Escape a TEXT value (RFC 5545 3.3.11).

    Returns:
        The value with backslash, semicolon, comma and newlines escaped. Backslash goes first, so
        an escape is never escaped again.

    """
    value = value.replace("\\", "\\\\")
    value = value.replace(";", "\\;")
    value = value.replace(",", "\\,")
    value = value.replace("\r\n", "\\n")
    return value.replace("\n", "\\n")


def octets(char: str) -> int:
    """Give a character's size in UTF-8 octets.

    Returns:
        1 to 4, from the character's code point.

    """
    code = ord(char)
    if code < ONE_OCTET_BELOW:
        return 1
    if code < TWO_OCTETS_BELOW:
        return 2
    if code < THREE_OCTETS_BELOW:
        return 3
    return 4


def fold(line: str) -> list[str]:
    """Fold one content line into physical lines of at most 75 octets (RFC 5545 3.1).

    Returns:
        The physical lines, continuations led by one space, none splitting a UTF-8 sequence.

    """
    parts: list[str] = []
    current = ""
    room = LIMIT
    for char in line:
        size = octets(char)
        if size > room:
            parts.append(current)
            current = " "
            room = LIMIT - 1
        current += char
        room -= size
    parts.append(current)
    return parts


def serialize(lines: list[str]) -> str:
    """Fold every content line and join them with CRLF, ending with one.

    Returns:
        The iCalendar text.

    """
    out = ""
    for line in lines:
        for physical in fold(line):
            out += physical + "\r\n"
    return out
