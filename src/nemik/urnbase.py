# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""The URN prefix of every waypoint node: `urn:nemik:<repo>/<symbol>` (nemik:W2147).

It lived in nemik.adapter, which reaches rdflib, hashlib and importlib.metadata, so a pure module
that only needed the prefix (nemik.pieces) carried all of those walls. Here it is a constant and no
import, so the Codon census can compile it; nemik.adapter imports it from here and keeps the name
`BASE`.

`segment` and `text_of` write any text as one path segment of such a URN and read it back. They are
urllib.parse's quote with nothing safe, and its unquote, for what `segment` writes: the pinned Codon
has no urllib.parse, and nemik.adapter's import of it put that wall on 38 modules.
"""

BASE = "urn:nemik:"

UNRESERVED = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_.-~"
HEX = "0123456789ABCDEF"
# The first byte of a UTF-8 character of two, three and four bytes, and of a byte after the first.
TWO, THREE, FOUR = 0xC0, 0xE0, 0xF0
AFTER = 0x80
# The code points no text can hold: the surrogates, and all past the last.
SURROGATES, AFTER_SURROGATES, LAST = 0xD800, 0xE000, 0x10FFFF


def segment(text: str) -> str:
    """Write a text as one path segment: each byte outside UNRESERVED as `%` and two hex digits.

    Returns:
        The segment, ASCII whatever the text holds.

    """
    out: list[str] = []
    for byte in text.encode("utf-8"):
        char = chr(byte)
        kept = char in UNRESERVED
        out.append(char if kept else f"%{HEX[byte >> 4]}{HEX[byte & 15]}")
    return "".join(out)


def text_of(written: str) -> str:
    """Read back the text that `segment` wrote, and refuse anything it did not write.

    The check is that writing the text again gives `written`. No other input can pass it: not a bad
    or lower-case escape, not a stray, missing or overlong byte, not a surrogate, and not a
    character that should have been escaped or one that should not.

    Args:
        written: What `segment` gave.

    Returns:
        The text.

    Raises:
        ValueError: `segment` writes no such thing. It names the first offset that is wrong.

    """
    text = _joined(written)
    again = segment(text)
    if again != written:
        same = 0
        while same < min(len(again), len(written)) and again[same] == written[same]:
            same += 1
        msg = f"not a segment nemik wrote, from offset {same}"
        raise ValueError(msg)
    return text


def _joined(written: str) -> str:
    # Join the escaped bytes into characters, dropping what is no character, or should have been
    # escaped: text_of then sees that the text does not write back to `written`. Not bytes.decode:
    # the pinned Codon cannot make bytes from numbers.
    out: list[str] = []
    code, left, at = 0, 0, 0
    while at < len(written):
        if written[at] != "%":
            if written[at] in UNRESERVED:
                out.append(written[at])
            at += 1
            continue
        digits = written[at + 1 : at + 3]
        at += 3
        if len(digits) != len("FF") or digits[0] not in HEX or digits[1] not in HEX:
            continue
        byte = 16 * HEX.index(digits[0]) + HEX.index(digits[1])
        if byte < AFTER:
            code, left = byte, 0
        elif byte < TWO:
            code, left = (code << 6) | (byte & 0x3F), left - 1
        elif byte < THREE:
            code, left = byte & 0x1F, 1
        elif byte < FOUR:
            code, left = byte & 0x0F, 2
        else:
            code, left = byte & 0x07, 3
        if left == 0 and (code < SURROGATES or AFTER_SURROGATES <= code <= LAST):
            out.append(chr(code))
    return "".join(out)
