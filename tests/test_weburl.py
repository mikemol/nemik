# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3374: nemik.weburl agrees with urllib.parse on every address and query that nemik uses."""

from urllib.parse import parse_qsl, urlsplit

import pytest

from nemik.weburl import base_of, query_of


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8428",
        "http://vmsingle.example.test:8428/",
        "https://metrics.example.test/select/0/prometheus/",
        "http://[::1]:8428/a",
    ],
)
def test_the_parts_are_urlsplits(url: str) -> None:
    """Scheme, host and path, the path without the slash at its end."""
    base, split = base_of(url), urlsplit(url)
    expected = (split.scheme, split.netloc, split.path.rstrip("/"))
    assert (base.scheme, base.host, base.path) == expected


@pytest.mark.parametrize(
    "url", ["", "127.0.0.1:8428", "ftp://a", "http://", "http:///x", "file:///etc"]
)
def test_what_is_no_backends_address_is_refused(url: str) -> None:
    """It is named, and no connection to an empty host is tried."""
    with pytest.raises(ValueError, match="not an address of a backend"):
        base_of(url)


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"query": 'sum by (le) (rate(x{a="b",c=~"d.*|e+"}[5m])) > 1 & 2 % 3 # y'},
        {"match[]": '{__name__="mikemol.ratchet.value"}', "start": "-30d"},
        {"query": "caf\u00e9 \u20ac \U0001f600 = a/b?c;d"},
        {"query": ""},
    ],
)
def test_a_reader_gets_back_what_was_written(params: dict[str, str]) -> None:
    """The standard library's own reader of a query is the judge."""
    written = query_of(params)
    assert dict(parse_qsl(written, keep_blank_values=True)) == params
    assert written.isascii()
    assert " " not in written
