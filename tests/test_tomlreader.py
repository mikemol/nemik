# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2872: tomlreader.loads equals tomllib.loads on four packaged files and a table of cases.

It refuses the INVALID documents below; it does not yet refuse a table redefinition after an inline
table or dotted key, or control characters in strings, which tomllib refuses.

nemik:W2034: `read` is the form that runs under the pinned Codon, which fixtures/apischema/
codon-calls.txt holds by calling it there. `loads` is made from it, so the table holds both.
"""

import tomllib

import pytest

from nemik import packaged, tomlreader
from nemik.tomlreader import EntryError, read

PACKAGED = ["bands.toml", "connectors.toml", "rank-weights.toml", "workflows.toml"]
TRIPLE = '"' * 3
VALID = [
    "",
    "a = 1\n",
    "a = -1\nb = +2\nc = 1_000\nd = 0x1F\ne = 0o17\nf = 0b101\n",
    "a = 1.5\nb = -0.5e3\nc = 1e2\nd = inf\ne = -inf\nf = 6.0_2\n",
    "a = true\nb = false\n",
    'a = "x"\nb = \'y\'\nc = "t\\tq\\"b\\\\"\nd = "\\u00e9\\U0001F600"\n',
    "a = [1, 2, 3]\nb = []\nc = [ [1], [2, 3], ]\nd = [\n 1, # one\n 2,\n]\n",
    "a = { x = 1, y = { z = 2 } }\nb = {}\n",
    "[t]\na = 1\n[t.u]\nb = 2\n[v]\nc = 3\n",
    "[[p]]\na = 1\n[[p]]\na = 2\n[p.q]\nr = 3\n",
    "a.b.c = 1\na.b.d = 2\n",
    '"quoted key" = 1\n\'lit key\' = 2\n"a.b" = 3\n',
    "# comment\na = 1 # trailing\n\n\n[t] # header comment\nb = 2\n",
    f"a = {TRIPLE}\nline one\nline two{TRIPLE}\n",
    f'a = {TRIPLE}x\\\n     y{TRIPLE}\nb = {TRIPLE}q""{TRIPLE}\n',
    "a = '''\nraw \\n text'''\nb = '''x''''\n",
    "a = 1\r\nb = 2\r\n",
    "[a.b]\nx = 1\n[a]\ny = 2\n",
    # each element of a table array opens its own [p.q], so the second is not a duplicate
    "[[p]]\n[p.q]\na = 1\n[[p]]\n[p.q]\na = 2\n",
]
INVALID = [
    # a new element of p says nothing about pq, whose second header is still a duplicate
    "[[p]]\n[pq]\n[[p]]\n[pq]\n",
    "a = \n",
    "a = 1\na = 2\n",
    "a = 1 b = 2\n",
    "[t]\n[t]\n",
    "a = 'unterminated\n",
    'a = "bad \\q escape"\n',
    "a = 01\n",
    "a = 1__0\n",
    "a = [1, 2\n",
    "a = {x = 1,}\n",
    "= 1\n",
    "a = .5\n",
    "a = 5.\n",
    # an underscore stands between two digits, a base's digits are its own, a sign stands once
    "a = 0x_1\n",
    "a = 1_.5\n",
    "a = 1_e5\n",
    "a = _1\n",
    "a = 1_\n",
    "a = 0b2\n",
    "a = 0x-1\n",
    "a = +-1\n",
    "a = +-inf\n",
    "a = 1e\n",
    "a = 1.e5\n",
    # an escape has all of its digits, and names a character
    'a = "\\u12"\n',
    'a = "\\uD800"\n',
    'a = "\\U00110000"\n',
    'a = "\\u+123"\n',
    # a header or a dotted key under something that is no table
    "a = 1\n[a.b]\n",
    "a = 1\na.b = 2\n",
    "a = 1\n[[a]]\n",
]


def _reference(text: str) -> object:
    """Read `text` with tomllib, typed as an object so no Any leaks into the tests.

    Returns:
        What `tomllib.loads` read.

    """
    parsed: dict[str, object] = tomllib.loads(text)
    return parsed


def _reference_refuses(text: str) -> bool:
    """Say whether tomllib refuses `text` (its TOMLDecodeError is a ValueError).

    Returns:
        True when reading it raised.

    """
    refused = False
    try:
        _reference(text)
    except ValueError:
        refused = True
    return refused


@pytest.mark.parametrize("name", PACKAGED)
def test_every_packaged_toml_file_reads_equal(name: str) -> None:
    """The files nemik reads at run time are the same under both readers."""
    text = packaged.text(name)
    assert tomlreader.loads(text) == _reference(text)


@pytest.mark.parametrize("text", VALID)
def test_a_valid_document_reads_equal(text: str) -> None:
    """Each valid document gives the dict tomllib gives, floats and nesting included."""
    assert tomlreader.loads(text) == _reference(text)


@pytest.mark.parametrize("text", INVALID)
def test_an_invalid_document_is_refused_by_both(text: str) -> None:
    """A document tomllib refuses raises TomlError here, not a wrong dict."""
    assert _reference_refuses(text)
    with pytest.raises(tomlreader.TomlError):
        tomlreader.loads(text)


def test_a_document_gives_its_values_by_kind() -> None:
    """Keys keep the document's order, an integer reads as a float too, an array gives its items."""
    doc = read('b = 1\n[a]\nlist = [1.5, "x", true]\n')
    table = doc.child(doc.root, "a")
    share, name, on = doc.items(doc.child(table, "list"))
    assert doc.keys(doc.root) == ["b", "a"]
    assert (doc.has(table, "list"), doc.has(table, "b")) == (True, False)
    assert doc.whole(doc.child(doc.root, "b")) == 1
    assert doc.real(doc.child(doc.root, "b")) == pytest.approx(1.0)
    assert doc.real(share) == pytest.approx(1.5)
    assert (doc.text(name), doc.flag(on)) == ("x", True)


def test_an_entry_that_is_absent_or_of_another_kind_is_an_error_and_no_number() -> None:
    """Neither is answered by a value that a caller can go on with, such as -1 or an empty text."""
    doc = read('a = "3"\n')
    with pytest.raises(EntryError, match="asked for b, and there is no such key"):
        doc.child(doc.root, "b")
    with pytest.raises(EntryError, match="asked for int, and there is str"):
        doc.whole(doc.child(doc.root, "a"))
    with pytest.raises(EntryError, match="asked for table, and there is str"):
        doc.keys(doc.child(doc.root, "a"))


def test_a_date_is_refused_with_a_named_error() -> None:
    """No file nemik reads holds a date, so one is refused rather than guessed at."""
    with pytest.raises(tomlreader.TomlError, match="dates and times"):
        tomlreader.loads("d = 1979-05-27\n")
