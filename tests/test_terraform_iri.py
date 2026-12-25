# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W461: a Terraform address is one reversible IRI segment, so resources can be nodes."""

import sys
from urllib.parse import quote, unquote

import pytest

from nemik.adapter import resource_address, resource_uri, waypoint_uri
from nemik.urnbase import segment, text_of

ADDRESSES = [
    "aws_instance.web",
    "module.net.module.subnet.aws_subnet.private[0]",
    'aws_s3_bucket.logs["eu-west-1"]',
    "module.a.b_c.d with space",
    "weird/slash#hash?query%percent",
]
SEPARATORS = set('/#? []"')
SURROGATES = range(0xD800, 0xE000)
CHUNK = 4096


@pytest.mark.parametrize("address", ADDRESSES)
def test_an_address_round_trips(address: str) -> None:
    """The IRI gives back exactly the address that made it."""
    assert resource_address(str(resource_uri("luthen", address))) == address


@pytest.mark.parametrize("address", ADDRESSES)
def test_an_address_is_one_path_segment(address: str) -> None:
    """Nothing in the encoded part reads as another segment, a fragment or a query."""
    tail = str(resource_uri("luthen", address)).split("luthen/", 1)[1]
    assert not set(tail) & SEPARATORS


def test_every_character_is_written_as_urllib_writes_it_and_read_back() -> None:
    """nemik:W3117: all of Unicode but the surrogates, which have no UTF-8 bytes."""
    points = [n for n in range(sys.maxunicode + 1) if n not in SURROGATES]
    for at in range(0, len(points), CHUNK):
        text = "".join(map(chr, points[at : at + CHUNK]))
        written = segment(text)
        assert written == quote(text, safe="")
        assert text_of(written) == unquote(written) == text


def test_a_surrogate_is_refused_as_urllib_refuses_it() -> None:
    """Neither guesses at a character that UTF-8 cannot write."""
    with pytest.raises(UnicodeEncodeError):
        segment(chr(SURROGATES[0]))
    with pytest.raises(UnicodeEncodeError):
        quote(chr(SURROGATES[0]), safe="")


@pytest.mark.parametrize(
    ("written", "offset"),
    [
        ("a%zz", 1),  # no hex
        ("a%4", 1),  # cut short
        ("a%", 1),
        ("a%c3%a9", 1),  # lower-case hex
        ("a%80", 1),  # a later byte with no first
        ("a%C3", 1),  # a first byte with no later
        ("a%C3a", 1),  # ASCII inside a character
        ("a%C3%41", 1),
        ("a%E2%82", 1),
        ("a%C3%A9%A9", 7),  # one byte too many
        ("a%C0%80", 2),  # overlong: it reads as %00, and C is not 0
        ("a%E0%80%AF", 2),
        ("a%ED%A0%80", 1),  # a surrogate
        ("a%F4%90%80%80", 1),  # past the last code point
        ("a%FF", 1),
        ("a%41", 1),  # escaped with no need
        ("a b", 1),  # not escaped
        ("a" + chr(0xE9), 1),
        ("a" + chr(0xD800), 1),
    ],
)
def test_what_segment_did_not_write_is_refused(written: str, offset: int) -> None:
    """One error for every malformed form, naming where it goes wrong; urllib guesses instead."""
    message = f"^not a segment nemik wrote, from offset {offset}$"
    with pytest.raises(ValueError, match=message):
        text_of(written)


def test_two_escaped_bytes_are_read_exactly_when_they_are_utf8() -> None:
    """All 65536 pairs against the strict decoder: read when segment wrote them, else refused."""
    read = 0
    for pair in range(0x10000):
        raw = pair.to_bytes(2, "big")
        written = f"%{raw[0]:02X}%{raw[1]:02X}"
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
        if text and quote(text, safe="") == written:
            assert text_of(written) == text
            read += 1
        else:
            with pytest.raises(ValueError, match="not a segment"):
                text_of(written)
    assert read > len(ADDRESSES)


def test_distinct_addresses_get_distinct_iris() -> None:
    """The encoding is injective over the samples."""
    iris = {str(resource_uri("luthen", a)) for a in ADDRESSES}
    assert len(iris) == len(ADDRESSES)


def test_a_card_symbol_is_untouched() -> None:
    """W12 has nothing to encode, so a resource and a card share the scheme without clashing."""
    assert resource_uri("luthen", "W12") == waypoint_uri("luthen", "W12")
