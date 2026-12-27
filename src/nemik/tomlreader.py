# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2872: a pure-Python TOML reader, for the modules that must compile under Codon.

`tomllib` is a Codon wall, and since nemik:W3205 no module of nemik imports it. Most read nemik's
own packaged TOML with this reader; calendars and vtodo read the operator's two files in
~/.config/nemik, pins reads uv's install receipt, and check reads the pyproject.toml of every repo
in the fleet, and says so when this reader refuses one. Import `loads` by name: the pinned Codon
does not resolve `from nemik import tomlreader`. `loads` here
reads the same TOML 1.0 text into strings, integers, floats, booleans, lists and dicts. It uses no
class decorator, union or standard library parser. A date or time value is refused with
`TomlError`, since no file nemik reads holds one.

What tests/test_tomlreader.py holds: `loads` equal to `tomllib.loads` over four packaged files
(bands.toml, connectors.toml, rank-weights.toml, workflows.toml) and over a table of valid and
invalid documents. No test covers a file outside this repo. On 2026-12-26 both readers gave the same
for the 82 pyproject.toml committed in the fleet's repos, at the top or one directory down, and for
the two files in ~/.config/nemik. Known gap: it accepts a table redefinition after an inline
table or dotted key, control characters in strings, and `0x_1`, which `tomllib` refuses; none
occurs in the four packaged files and INVALID holds none of them.
"""

BARE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
DECIMAL = 10
ESCAPES = {
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "f": "\f",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}
HEX = {"x": 2, "u": 4, "U": 8}
PREFIXED = {"0x": 16, "0o": 8, "0b": 2}
SEP = "\x00"

EXPECTED_END = "expected the end of the line"
EXPECTED_KEY = "expected a key"
EXPECTED_EQUALS = "expected ="
EXPECTED_HEADER_END = "expected the end of the header"
EXPECTED_ARRAY_END = "expected a comma or ]"
EXPECTED_TABLE_END = "expected a comma or }"
TRAILING_COMMA = "a trailing comma in an inline table"
BAD_ESCAPE = "bad unicode escape"
UNKNOWN_ESCAPE = "unknown escape"
UNTERMINATED = "unterminated string"
NEWLINE_IN_STRING = "newline in a single-line string"
NOT_A_VALUE = "not a value:"
LEADING_ZERO = "leading zero:"
NO_DATES = "dates and times are not supported"
NOT_A_TABLE = "not a table:"
NOT_A_TABLE_ARRAY = "not an array of tables:"
DUPLICATE_KEY = "duplicate key"
DUPLICATE_TABLE = "duplicate table"


class TomlError(ValueError):
    """The text is not TOML this reader accepts."""


class Reader:
    """A cursor over the text; each method reads one TOML construct and moves past it."""

    text: str
    i: int
    defined: set[str]

    def __init__(self, text: str) -> None:
        """Start at the beginning of `text`."""
        self.text = text
        self.i = 0
        self.defined = set()

    def _peek(self, n: int = 1) -> str:
        """Look at the next `n` characters without moving.

        Returns:
            Up to `n` characters, fewer at the end of the text.

        """
        return self.text[self.i : self.i + n]

    def _fail(self, why: str, word: str = "") -> TomlError:
        """Name a failure with its line number.

        Returns:
            The error to raise.

        """
        line = self.text.count("\n", 0, self.i) + 1
        return TomlError(f"line {line}: {why} {word}".strip())

    def _skip_blanks(self) -> None:
        """Move past spaces and tabs."""
        while self.i < len(self.text) and self.text[self.i] in " \t":
            self.i += 1

    def _skip_comment(self) -> None:
        """Move past a comment to the end of its line, when one starts here."""
        if self._peek() == "#":
            while self.i < len(self.text) and self.text[self.i] != "\n":
                self.i += 1

    def _skip_space(self) -> None:
        """Move past blanks, comments and newlines, as between array items."""
        while self.i < len(self.text):
            self._skip_blanks()
            self._skip_comment()
            if self._peek() in {"\n", "\r"}:
                self.i += 1
            else:
                return

    def _end_line(self) -> None:
        """Require the rest of the line to be blank or a comment, and move past its newline."""
        self._skip_blanks()
        self._skip_comment()
        if self.i >= len(self.text):
            return
        if self._peek(2) == "\r\n":
            self.i += 2
        elif self._peek() == "\n":
            self.i += 1
        else:
            raise self._fail(EXPECTED_END)

    def _bare_key(self) -> str:
        """Read a bare key.

        Returns:
            The key.

        """
        start = self.i
        while self.i < len(self.text) and self.text[self.i] in BARE:
            self.i += 1
        if self.i == start:
            raise self._fail(EXPECTED_KEY)
        return self.text[start : self.i]

    def _key_part(self) -> str:
        """Read one part of a key: bare, basic-quoted or literal-quoted.

        Returns:
            The part.

        """
        if self._peek() == '"':
            return self._basic_string()
        if self._peek() == "'":
            return self._literal_string()
        return self._bare_key()

    def _key_path(self) -> list[str]:
        """Read a dotted key.

        Returns:
            Its parts.

        """
        parts = [self._key_part()]
        self._skip_blanks()
        while self._peek() == ".":
            self.i += 1
            self._skip_blanks()
            parts.append(self._key_part())
            self._skip_blanks()
        return parts

    def _escape(self) -> str:
        """Read one backslash escape of a basic string, the backslash already consumed.

        Returns:
            The character it stands for.

        """
        c = self._peek()
        self.i += 1
        if c in ESCAPES:
            return ESCAPES[c]
        if c in HEX:
            digits = self.text[self.i : self.i + HEX[c]]
            self.i += HEX[c]
            try:
                return chr(int(digits, 16))
            except ValueError as err:
                raise self._fail(BAD_ESCAPE) from err
        raise self._fail(UNKNOWN_ESCAPE)

    def _basic_string(self) -> str:
        """Read a basic string, single-line or triple-quoted.

        Returns:
            Its text with the escapes resolved.

        """
        triple = self._peek(3) == '"""'
        self.i += 3 if triple else 1
        if triple and self._peek() == "\n":
            self.i += 1
        out: list[str] = []
        while self.i < len(self.text):
            c = self.text[self.i]
            # up to two quotes before the closing three belong to the string
            if triple and self._peek(4) == '""""':
                out.append('"')
                self.i += 1
                continue
            if triple and self._peek(3) == '"""':
                self.i += 3
                return "".join(out)
            if not triple and c == '"':
                self.i += 1
                return "".join(out)
            if c == "\n" and not triple:
                raise self._fail(NEWLINE_IN_STRING)
            self.i += 1
            if c != "\\":
                out.append(c)
            elif triple and self._peek() in {" ", "\t", "\n", "\r"}:
                self._trim_line_ending()
            else:
                out.append(self._escape())
        raise self._fail(UNTERMINATED)

    def _trim_line_ending(self) -> None:
        # a backslash before a newline trims the newline and the whitespace after it
        while self.i < len(self.text) and self.text[self.i] in " \t\r\n":
            self.i += 1

    def _literal_string(self) -> str:
        """Read a literal string, single-line or triple-quoted; nothing inside is escaped.

        Returns:
            Its text.

        """
        triple = self._peek(3) == "'''"
        self.i += 3 if triple else 1
        if triple and self._peek() == "\n":
            self.i += 1
        start = self.i
        close = "'''" if triple else "'"
        end = self.text.find(close, start)
        if end < 0:
            raise self._fail(UNTERMINATED)
        body = self.text[start:end]
        if not triple and "\n" in body:
            raise self._fail(NEWLINE_IN_STRING)
        self.i = end + len(close)
        while triple and self._peek() == "'":
            body += "'"
            self.i += 1
        return body

    def _array(self) -> list[object]:
        """Read an array.

        Returns:
            Its items.

        """
        self.i += 1
        items: list[object] = []
        self._skip_space()
        while self._peek() != "]":
            items.append(self._value())
            self._skip_space()
            if self._peek() == ",":
                self.i += 1
                self._skip_space()
            elif self._peek() != "]":
                raise self._fail(EXPECTED_ARRAY_END)
        self.i += 1
        return items

    def _inline_table(self) -> dict[str, object]:
        """Read an inline table.

        Returns:
            Its entries.

        """
        self.i += 1
        table: dict[str, object] = {}
        self._skip_blanks()
        while self._peek() != "}":
            self._assign(table)
            self._skip_blanks()
            if self._peek() == ",":
                self.i += 1
                self._skip_blanks()
                if self._peek() == "}":
                    raise self._fail(TRAILING_COMMA)
            elif self._peek() != "}":
                raise self._fail(EXPECTED_TABLE_END)
        self.i += 1
        return table

    def _scalar(self) -> object:
        """Read a boolean, an integer or a float.

        Returns:
            The value.

        """
        start = self.i
        while self.i < len(self.text) and self.text[self.i] not in " \t\r\n,]}#":
            self.i += 1
        word = self.text[start : self.i]
        if word == "true":
            return True
        if word == "false":
            return False
        return self._number(word)

    def _number(self, word: str) -> object:
        """Read an integer or a float from its text.

        Returns:
            The number.

        """
        plain = word.replace("_", "")
        if "__" in word or word.startswith("_") or word.endswith("_") or not plain:
            raise self._fail(NOT_A_VALUE, word)
        if plain[:2] in PREFIXED:
            return self._int(plain[2:], PREFIXED[plain[:2]], word)
        if plain.lstrip("+-") in {"inf", "nan"}:
            return float(plain)
        if ("-" in plain[1:] and "e" not in plain.lower()) or ":" in plain:
            raise self._fail(NO_DATES)
        if any(c in plain for c in ".eE"):
            return self._float(plain, word)
        return self._int(plain, DECIMAL, word)

    def _int(self, digits: str, base: int, word: str) -> int:
        body = digits.lstrip("+-")
        if base == DECIMAL and len(body) > 1 and body[0] == "0":
            raise self._fail(LEADING_ZERO, word)
        try:
            return int(digits, base)
        except ValueError as err:
            raise self._fail(NOT_A_VALUE, word) from err

    def _float(self, plain: str, word: str) -> float:
        body = plain.lstrip("+-")
        if body[:1] == "." or body[-1:] in {".", "e", "E"} or ".e" in body.lower():
            raise self._fail(NOT_A_VALUE, word)
        if len(body) > 1 and body[0] == "0" and "0" <= body[1] <= "9":
            raise self._fail(LEADING_ZERO, word)
        try:
            return float(plain)
        except ValueError as err:
            raise self._fail(NOT_A_VALUE, word) from err

    def _value(self) -> object:
        """Read any value.

        Returns:
            The value.

        """
        c = self._peek()
        if c == '"':
            return self._basic_string()
        if c == "'":
            return self._literal_string()
        if c == "[":
            return self._array()
        if c == "{":
            return self._inline_table()
        return self._scalar()

    def _assign(self, table: dict[str, object]) -> None:
        """Read `key = value` and store it, a dotted key creating the tables on the way."""
        path = self._key_path()
        if self._peek() != "=":
            raise self._fail(EXPECTED_EQUALS)
        self.i += 1
        self._skip_blanks()
        val = self._value()
        node = table
        for part in path[:-1]:
            nxt = node.setdefault(part, {})
            if not isinstance(nxt, dict):
                raise self._fail(NOT_A_TABLE, part)
            node = nxt
        if path[-1] in node:
            raise self._fail(DUPLICATE_KEY, path[-1])
        node[path[-1]] = val

    def _forget(self, key: str) -> None:
        """Forget the headers under a table array's key: a new element starts them afresh."""
        under = key + SEP
        stale = [d for d in self.defined if d == key or d.startswith(under)]
        for d in stale:
            self.defined.discard(d)

    def _header(self, root: dict[str, object]) -> dict[str, object]:
        """Read a `[table]` or `[[array of tables]]` header and find the table it opens.

        Returns:
            The table the following assignments fill.

        """
        array = self._peek(2) == "[["
        self.i += 2 if array else 1
        self._skip_blanks()
        path = self._key_path()
        close = "]]" if array else "]"
        if self._peek(len(close)) != close:
            raise self._fail(EXPECTED_HEADER_END)
        self.i += len(close)
        key = SEP.join(path)
        node = root
        for part in path[:-1]:
            nxt = node.setdefault(part, {})
            if isinstance(nxt, list) and nxt and isinstance(nxt[-1], dict):
                nxt = nxt[-1]
            if not isinstance(nxt, dict):
                raise self._fail(NOT_A_TABLE, part)
            node = nxt
        last = path[-1]
        if array:
            items = node.setdefault(last, [])
            if not isinstance(items, list):
                raise self._fail(NOT_A_TABLE_ARRAY, last)
            self._forget(key)
            fresh: dict[str, object] = {}
            items.append(fresh)
            return fresh
        if key in self.defined:
            raise self._fail(DUPLICATE_TABLE, last)
        self.defined.add(key)
        table = node.setdefault(last, {})
        if not isinstance(table, dict):
            raise self._fail(NOT_A_TABLE, last)
        return table

    def document(self) -> dict[str, object]:
        """Read the whole text.

        Returns:
            The document's top-level table.

        """
        root: dict[str, object] = {}
        current = root
        while True:
            self._skip_space()
            if self.i >= len(self.text):
                return root
            if self._peek() == "[":
                current = self._header(root)
            else:
                self._assign(current)
            self._end_line()


def loads(text: str) -> dict[str, object]:
    """Read TOML text into a dict, as `tomllib.loads` does for the values it supports.

    Returns:
        The document's top-level table.

    """
    return Reader(text).document()
