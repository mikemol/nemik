# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2872, W2034: a pure-Python TOML reader, for the modules that must compile under Codon.

`tomllib` is a Codon wall, and since nemik:W3205 no module of nemik imports it. Most read nemik's
own packaged TOML with this reader; calendars and vtodo read the operator's two files in
~/.config/nemik, pins reads uv's install receipt, and check reads the pyproject.toml of every repo
in the fleet, and says so when this reader refuses one. Import its names by name: the pinned Codon
does not resolve `from nemik import tomlreader`.

`read` gives a `Toml`: the values of the document in nemik.jsonarena's tree, asked for by kind. It
runs under Codon. `loads` makes the dict that `tomllib.loads` gives from the same tree. A dict of
mixed values cannot be made under the pinned Codon, so `loads` compiles there only until something
calls it (codon-runs.json holds it), and a caller that is to run there takes `read`.

Both read TOML 1.0 text into strings, integers, floats, booleans, arrays and tables. A date or time
value is refused with `TomlError`, since no file nemik reads holds one.

What tests/test_tomlreader.py holds: `loads` equal to `tomllib.loads` over four packaged files
(bands.toml, connectors.toml, rank-weights.toml, workflows.toml) and over a table of valid and
invalid documents. Known gap: it accepts a table redefinition after an inline table or dotted key,
and control characters in strings, which `tomllib` refuses; none occurs in the four packaged files.
"""

from nemik.jsonarena import HEX, Tree, Val

BARE = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-"
ESCAPES = {
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "f": "\f",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}
ESCAPE_WIDTH = {"x": 2, "u": 4, "U": 8}
HEX_BASE = 16
PREFIXED = {"0x": 16, "0o": 8, "0b": 2}
DIGITS = HEX[:10]  # HEX[:base] is the digits of a base
FIRST_SURROGATE = 0xD800
LAST_SURROGATE = 0xDFFF
LAST_CODE = 0x10FFFF
SEP = "\x00"

TABLE = "table"
ARRAY = "array"
STRING = "str"
INTEGER = "int"
FLOAT = "float"
BOOLEAN = "bool"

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

    def __init__(self, message: str) -> None:
        """Say what is wrong, and on which line."""
        super().__init__(message)


class EntryError(ValueError):
    """A document has no such entry, or has one of another kind."""

    def __init__(self, asked: str, found: str) -> None:
        """Say what was asked for and what is there."""
        super().__init__(f"asked for {asked}, and there is {found}")


def _only(text: str, allowed: str) -> bool:
    # Some text, of these characters alone
    return len(text) > 0 and all(char in allowed for char in text)


def _grouped(word: str) -> bool:
    # Some text, in which each underscore stands between two digits
    low = word.lower()
    digits = HEX if low[:2] == "0x" else DIGITS
    parts = low.split("_")
    return (
        all(len(part) > 0 for part in parts)
        and all(part[-1] in digits for part in parts[:-1])
        and all(part[0] in digits for part in parts[1:])
    )


def _is_float(body: str) -> bool:
    # digits [. digits] [e [sign] digits], with a fraction, an exponent or both
    mantissa, mark, exponent = body.lower().partition("e")
    whole, point, fraction = mantissa.partition(".")
    if exponent[:1] in {"+", "-"}:
        exponent = exponent[1:]
    return (
        _only(whole, DIGITS)
        and (not point or _only(fraction, DIGITS))
        and (not mark or _only(exponent, DIGITS))
    )


class Toml:
    """A document that was read: its values by index, and the root table's index."""

    tree: Tree
    root: int

    def __init__(self, tree: Tree, root: int) -> None:
        """Hold the values and the root."""
        self.tree = tree
        self.root = root

    def kind(self, at: int) -> str:
        """Name what a value is.

        Returns:
            TABLE, ARRAY, STRING, INTEGER, FLOAT or BOOLEAN.

        """
        return self.tree.nodes[at].kind

    def _of(self, at: int, kind: str) -> Val:
        node = self.tree.nodes[at]
        if node.kind != kind:
            raise EntryError(kind, node.kind)
        return node

    def keys(self, at: int) -> list[str]:
        """List a table's keys, in the order in which the document names them.

        Returns:
            The keys.

        """
        return self._of(at, TABLE).keys

    def has(self, at: int, key: str) -> bool:
        """Say whether a table has a key.

        Returns:
            True when it has.

        """
        return key in self._of(at, TABLE).keys

    def child(self, at: int, key: str) -> int:
        """Find the value that a table holds under a key.

        Returns:
            Its index.

        Raises:
            EntryError: When the table has no such key; `has` asks first.

        """
        node = self._of(at, TABLE)
        for place, name in enumerate(node.keys):
            if name == key:
                return node.kids[place]
        raise EntryError(key, "no such key")

    def items(self, at: int) -> list[int]:
        """List an array's values.

        Returns:
            Their indexes.

        """
        return self._of(at, ARRAY).kids

    def text(self, at: int) -> str:
        """Read a string.

        Returns:
            The string.

        """
        return self._of(at, STRING).text

    def whole(self, at: int) -> int:
        """Read an integer. Codon's has 64 bits.

        Returns:
            The integer.

        """
        return int(self._of(at, INTEGER).text)

    def real(self, at: int) -> float:
        """Read a float, or an integer as one.

        Returns:
            The number.

        """
        if self.kind(at) == INTEGER:
            return float(self.tree.nodes[at].text)
        return float(self._of(at, FLOAT).text)

    def flag(self, at: int) -> bool:
        """Read a boolean.

        Returns:
            The boolean.

        """
        return self._of(at, BOOLEAN).flag


class Reader:
    """A cursor over the text; each method reads one TOML construct and moves past it."""

    source: str
    i: int
    defined: set[str]
    tree: Tree

    def __init__(self, source: str) -> None:
        """Start at the beginning of `source`."""
        self.source = source
        self.i = 0
        self.defined = set()
        self.tree = Tree()

    def _peek(self, n: int = 1) -> str:
        """Look at the next `n` characters without moving.

        Returns:
            Up to `n` characters, fewer at the end of the text.

        """
        return self.source[self.i : self.i + n]

    def _fail(self, why: str, word: str = "") -> TomlError:
        """Name a failure with its line number.

        Returns:
            The error to raise.

        """
        line = self.source[: self.i].count("\n") + 1
        return TomlError(f"line {line}: {why} {word}".strip())

    def _skip_blanks(self) -> None:
        """Move past spaces and tabs."""
        while self.i < len(self.source) and self.source[self.i] in " \t":
            self.i += 1

    def _skip_comment(self) -> None:
        """Move past a comment to the end of its line, when one starts here."""
        if self._peek() == "#":
            while self.i < len(self.source) and self.source[self.i] != "\n":
                self.i += 1

    def _skip_space(self) -> None:
        """Move past blanks, comments and newlines, as between array items."""
        while self.i < len(self.source):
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
        if self.i >= len(self.source):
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
        while self.i < len(self.source) and self.source[self.i] in BARE:
            self.i += 1
        if self.i == start:
            raise self._fail(EXPECTED_KEY)
        return self.source[start : self.i]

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
        if c not in ESCAPE_WIDTH:
            raise self._fail(UNKNOWN_ESCAPE)
        digits = self._peek(ESCAPE_WIDTH[c])
        self.i += ESCAPE_WIDTH[c]
        if len(digits) != ESCAPE_WIDTH[c] or not _only(digits.lower(), HEX):
            raise self._fail(BAD_ESCAPE)
        code = int(digits, HEX_BASE)
        if code > LAST_CODE or FIRST_SURROGATE <= code <= LAST_SURROGATE:
            raise self._fail(BAD_ESCAPE)
        return chr(code)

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
        while self.i < len(self.source):
            c = self.source[self.i]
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
        while self.i < len(self.source) and self.source[self.i] in " \t\r\n":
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
        end = self.source.find(close, start)
        if end < 0:
            raise self._fail(UNTERMINATED)
        body = self.source[start:end]
        if not triple and "\n" in body:
            raise self._fail(NEWLINE_IN_STRING)
        self.i = end + len(close)
        while triple and self._peek() == "'":
            body += "'"
            self.i += 1
        return body

    def _leaf(self, kind: str, text: str) -> int:
        node = Val(kind)
        node.text = text
        return self.tree.add(node)

    def _array(self) -> int:
        """Read an array.

        Returns:
            Its index.

        """
        self.i += 1
        kids: list[int] = []
        self._skip_space()
        while self._peek() != "]":
            kids.append(self._value())
            self._skip_space()
            if self._peek() == ",":
                self.i += 1
                self._skip_space()
            elif self._peek() != "]":
                raise self._fail(EXPECTED_ARRAY_END)
        self.i += 1
        return self.tree.array(kids)

    def _inline_table(self) -> int:
        """Read an inline table.

        Returns:
            Its index.

        """
        self.i += 1
        table = self.tree.add(Val(TABLE))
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

    def _scalar(self) -> int:
        """Read a boolean, an integer or a float.

        Returns:
            Its index.

        """
        start = self.i
        while self.i < len(self.source) and self.source[self.i] not in " \t\r\n,]}#":
            self.i += 1
        word = self.source[start : self.i]
        if word == "true":
            return self.tree.true()
        if word == "false":
            return self.tree.false()
        return self._number(word)

    def _number(self, word: str) -> int:
        """Read an integer or a float from its text, which the value keeps.

        Returns:
            Its index.

        """
        if not _grouped(word):
            raise self._fail(NOT_A_VALUE, word)
        plain = word.replace("_", "")
        if plain[:2] in PREFIXED:
            return self._based(plain[2:], PREFIXED[plain[:2]], word)
        sign = plain[:1] if plain[:1] in {"+", "-"} else ""
        body = plain[len(sign) :]
        if body in {"inf", "nan"}:
            return self._leaf(FLOAT, plain)
        if ("-" in body and "e" not in body.lower()) or ":" in body:
            raise self._fail(NO_DATES)
        if len(body) > 1 and body[0] == "0" and body[1] in DIGITS:
            raise self._fail(LEADING_ZERO, word)
        if _only(body, DIGITS):
            return self._leaf(INTEGER, body if sign == "+" else plain)
        if not _is_float(body):
            raise self._fail(NOT_A_VALUE, word)
        return self._leaf(FLOAT, plain)

    def _based(self, digits: str, base: int, word: str) -> int:
        # an integer in base 16, 8 or 2, kept in base 10
        if not _only(digits.lower(), HEX[:base]):
            raise self._fail(NOT_A_VALUE, word)
        return self._leaf(INTEGER, str(int(digits, base)))

    def _value(self) -> int:
        """Read any value.

        Returns:
            Its index.

        """
        c = self._peek()
        if c == '"':
            return self.tree.string(self._basic_string())
        if c == "'":
            return self.tree.string(self._literal_string())
        if c == "[":
            return self._array()
        if c == "{":
            return self._inline_table()
        return self._scalar()

    def _under(self, table: int, key: str, kind: str) -> int:
        """Find what a table holds under a key, making an empty one of a kind when it has none.

        Returns:
            Its index.

        """
        node = self.tree.nodes[table]
        for place, name in enumerate(node.keys):
            if name == key:
                return node.kids[place]
        made = self.tree.add(Val(kind))
        node.keys.append(key)
        node.kids.append(made)
        return made

    def _table_at(self, table: int, key: str) -> int:
        """Find the table under a key, making an empty one when there is none.

        Returns:
            Its index.

        """
        found = self._under(table, key, TABLE)
        if self.tree.nodes[found].kind != TABLE:
            raise self._fail(NOT_A_TABLE, key)
        return found

    def _assign(self, table: int) -> None:
        """Read `key = value` and store it, a dotted key creating the tables on the way."""
        path = self._key_path()
        if self._peek() != "=":
            raise self._fail(EXPECTED_EQUALS)
        self.i += 1
        self._skip_blanks()
        val = self._value()
        at = table
        for part in path[:-1]:
            at = self._table_at(at, part)
        node = self.tree.nodes[at]
        if path[-1] in node.keys:
            raise self._fail(DUPLICATE_KEY, path[-1])
        node.keys.append(path[-1])
        node.kids.append(val)

    def _forget(self, key: str) -> None:
        """Forget the headers under a table array's key: a new element starts them afresh."""
        under = key + SEP
        stale = [d for d in self.defined if d == key or d.startswith(under)]
        for d in stale:
            self.defined.discard(d)

    def _parent(self, root: int, path: list[str]) -> int:
        """Walk a header's path but for its last part; an array of tables gives its last one.

        Returns:
            The index of the table that holds the last part.

        """
        at = root
        for part in path[:-1]:
            found = self._under(at, part, TABLE)
            node = self.tree.nodes[found]
            if node.kind == ARRAY and len(node.kids) > 0:
                found = node.kids[-1]
            if self.tree.nodes[found].kind != TABLE:
                raise self._fail(NOT_A_TABLE, part)
            at = found
        return at

    def _header(self, root: int) -> int:
        """Read a `[table]` or `[[array of tables]]` header and find the table it opens.

        Returns:
            The index of the table the following assignments fill.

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
        last = path[-1]
        parent = self._parent(root, path)
        if array:
            found = self._under(parent, last, ARRAY)
            if self.tree.nodes[found].kind != ARRAY:
                raise self._fail(NOT_A_TABLE_ARRAY, last)
            self._forget(key)
            fresh = self.tree.add(Val(TABLE))
            self.tree.nodes[found].kids.append(fresh)
            return fresh
        if key in self.defined:
            raise self._fail(DUPLICATE_TABLE, last)
        self.defined.add(key)
        return self._table_at(parent, last)

    def document(self) -> Toml:
        """Read the whole text.

        Returns:
            The document.

        """
        root = self.tree.add(Val(TABLE))
        current = root
        while True:
            self._skip_space()
            if self.i >= len(self.source):
                return Toml(self.tree, root)
            if self._peek() == "[":
                current = self._header(root)
            else:
                self._assign(current)
            self._end_line()


def read(text: str) -> Toml:
    """Read TOML text into a document whose values are asked for by kind.

    Returns:
        The document.

    """
    return Reader(text).document()


def _plain(doc: Toml, at: int) -> object:
    # A value as tomllib gives it
    kind = doc.kind(at)
    if kind == TABLE:
        return _table(doc, at)
    if kind == ARRAY:
        items: list[object] = [_plain(doc, kid) for kid in doc.items(at)]
        return items
    if kind == INTEGER:
        return doc.whole(at)
    if kind == FLOAT:
        return doc.real(at)
    return doc.flag(at) if kind == BOOLEAN else doc.text(at)


def _table(doc: Toml, at: int) -> dict[str, object]:
    return {key: _plain(doc, doc.child(at, key)) for key in doc.keys(at)}


def loads(text: str) -> dict[str, object]:
    """Read TOML text into a dict, as `tomllib.loads` does for the values it supports.

    Returns:
        The document's top-level table.

    """
    doc = read(text)
    return _table(doc, doc.root)
