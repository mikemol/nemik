# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W626: how far from its focus node a shape reads, so the incremental cache re-judges enough.

The SHACL cache (nemik.shaclinc) re-judges the neighbourhood of what changed. A shape that reads
further than that neighbourhood returns a stale verdict silently, so the radius is derived from the
shapes, not written down: the longest chain of graph patterns any sh:sparql query walks from $this,
counted in variable hops. A property shape names one predicate, so it reads one hop. A query whose
depth cannot be bounded (a property path, unbalanced braces) has no radius, and the caller falls
back to a full run.

The reading is of the query text, in strings only: the terms of each triple pattern are found, a
pattern joins its subject and its objects, and the distance from $this is counted over variables.
The caller hands over the constraints' texts, so nothing here depends on rdflib.
"""

import re

FLOOR = 1  # a property shape reads the value it names: one hop
UNBOUNDED = -1  # no radius: a query reads any distance, so the caller does a full run
TERM = re.compile(r'<[^>]*>[+*?]?|"[^"]*"|[?$]\w+|[\w:.-]+[+*?]?|[;,{}()|/^]')
FILTER = re.compile(r"FILTER\s*\(")
# nemik:W3237: an IRI, a comment, a quoted text on one line with no backslash, or one character
LEXEME = re.compile(r'<[^<>"{}|^`\\\s]*>|#[^\n]*|"[^"\\\n]*"|[\s\S]')
EMPTY = '""'
UNKNOWN = {'"', "'", "\\"}
KEYWORDS = {"FILTER", "NOT", "EXISTS", "OPTIONAL", "UNION", "MINUS"}
ENDS = {".", "{", "}"}


class UnreadableQueryError(ValueError):
    """A query holds a form this reader does not know, so nothing is said of what it reads."""

    def __init__(self, form: str) -> None:
        """Hold the form."""
        super().__init__(form)


def _plain(text: str) -> str:
    """Leave out of a query what is not its own text: comments, and what quoted texts say.

    After it a brace or a parenthesis is always the query's. An IRI keeps its text, and can hold no
    brace, by SPARQL's own grammar.

    Args:
        text: The query text.

    Returns:
        The text, each comment gone and each quoted text empty.

    Raises:
        UnreadableQueryError: a quoted text in single or in triple quotes, one with a backslash or
            with no end, or an IRI with a parenthesis. No shape has one, and a wrong reading here
            would keep a stale verdict in silence.

    """
    out: list[str] = []
    pieces: list[str] = LEXEME.findall(text)
    for piece in pieces:
        if piece[0] == "#":
            continue
        if piece[0] == '"' and len(piece) > 1:
            if out and out[-1] == EMPTY:
                raise UnreadableQueryError(piece)
            out.append(EMPTY)
        elif piece in UNKNOWN or (len(piece) > 1 and ("(" in piece or ")" in piece)):
            raise UnreadableQueryError(piece)
        else:
            out.append(piece)
    return "".join(out)


def _groups(expression: str) -> str:
    """Keep the { ... } groups of a filter's expression, and nothing else of it (nemik:W3237).

    FILTER(NOT EXISTS { ... } || NOT EXISTS { ... }) reads patterns as FILTER NOT EXISTS { ... }
    does, only with an `or` between them.

    Args:
        expression: The text between the filter's parentheses, plain (_plain).

    Returns:
        The groups, braces kept, joined by blanks.

    """
    kept: list[str] = []
    level = 0
    start = 0
    for at, char in enumerate(expression):
        if char == "{":
            if level == 0:
                start = at
            level += 1
        elif char == "}":
            level -= 1
            if level == 0:
                kept.append(expression[start : at + 1])
    return " ".join(kept)


def _body(text: str) -> str:
    """Give the patterns of a query: what stands after WHERE, without its filters' comparisons.

    Args:
        text: The query text; one that _plain cannot read raises UnreadableQueryError.

    Returns:
        The patterns' text.

    """
    plain = _plain(text)
    where = plain.upper().find("WHERE")
    return _strip_filters(plain[where + len("WHERE") :] if where >= 0 else plain)


def _strip_filters(text: str) -> str:
    """Drop every FILTER( ... ) expression, balanced; its comparisons read no pattern.

    Args:
        text: The query text.

    Returns:
        The text without them, but for the groups in them: { ... } holds patterns, whether after
        FILTER NOT EXISTS or inside the parentheses.

    """
    out = text
    while True:
        found = FILTER.search(out)
        if found is None:
            return out
        level = 1
        end = found.end()
        while end < len(out) and level:
            level += {"(": 1, ")": -1}.get(out[end], 0)
            end += 1
        groups = _groups(out[found.end() : end - 1])
        out = f"{out[: found.start()]} {groups} {out[end:]}"


def _statements(body: str) -> list[list[str]]:
    """Split a query body into statements of terms.

    Args:
        body: The text after WHERE, filters stripped.

    Returns:
        The statements.

    Raises:
        ValueError: For a property path (| / ^ or a trailing + * ?), which has no bound.

    """
    out: list[list[str]] = []
    current: list[str] = []
    pieces: list[str] = TERM.findall(body)
    for piece in pieces:
        if piece in ENDS or piece in KEYWORDS:
            out.append(current)
            current = []
        elif piece in "|/^" or (piece[-1] in "+*?" and piece[0] not in "?$"):
            raise ValueError(piece)
        else:
            current.append(piece)
    out.append(current)
    return [s for s in out if len(s) > 1]


def _name(term: str) -> str:
    """Give a variable one spelling, so $this and ?this are the same node.

    Args:
        term: A term of the query.

    Returns:
        ?name for a variable, the term otherwise.

    """
    return "?" + term[1:] if term[0] in "?$" else term


def _pairs(statement: list[str]) -> list[tuple[str, str]]:
    """Read a statement's subject-object pairs: `s p o , o ; p o`.

    Args:
        statement: The terms of one statement.

    Returns:
        (subject, object) for each object, predicates left out.

    """
    segments: list[list[str]] = [[]]
    for term in statement:
        if term == ";":
            segments.append([])
        else:
            segments[-1].append(term)
    subject = _name(segments[0][0])
    rest = [segments[0][1:], *segments[1:]]
    return [
        (subject, _name(obj)) for segment in rest for obj in segment[1:] if obj != ","
    ]


def _reach(pairs: list[tuple[str, str]]) -> int:
    """Count the variable hops from $this to the furthest variable.

    Args:
        pairs: The subject-object pairs of a query's triple patterns.

    Returns:
        The longest shortest-path distance, over variables only, from ?this.

    """
    adjacent: dict[str, set[str]] = {}
    for subject, obj in pairs:
        if subject[0] == "?" and obj[0] == "?":
            adjacent.setdefault(subject, set()).add(obj)
            adjacent.setdefault(obj, set()).add(subject)
    seen: dict[str, int] = {"?this": 0}
    queue: list[str] = ["?this"]
    while queue:
        here = queue.pop(0)
        for there in sorted(adjacent.get(here, set())):
            if there not in seen:
                seen[there] = seen[here] + 1
                queue.append(there)
    return max(seen.values())


def query_depth(text: str) -> int:
    """Measure one constraint's reach.

    Args:
        text: The constraint's query text.

    Returns:
        Its variable hops from $this, or UNBOUNDED when unbounded.

    """
    try:
        body = _body(text)
        found = _statements(body)
    except ValueError:
        return UNBOUNDED
    if body.count("{") != body.count("}"):
        return UNBOUNDED
    return _reach([pair for statement in found for pair in _pairs(statement)])


def depth(texts: list[str]) -> int:
    """Derive the radius the constraints need.

    Args:
        texts: The sh:sparql constraints' query texts.

    Returns:
        The deepest read of any of them (at least FLOOR), or UNBOUNDED when a query's depth
        cannot be bounded.

    """
    deepest = FLOOR
    for text in texts:
        reach = query_depth(text)
        if reach == UNBOUNDED:
            return UNBOUNDED
        deepest = max(deepest, reach)
    return deepest


_SEEN: dict[str, int] = {}


def radius(texts: list[str]) -> int:
    """Derive the radius once per distinct set of constraints.

    Args:
        texts: The sh:sparql constraints' query texts.

    Returns:
        depth(texts), remembered by the texts themselves so a survey does not parse them again.

    """
    key = "\n".join(sorted(texts))
    if key not in _SEEN:
        _SEEN[key] = depth(texts)
    return _SEEN[key]


def predicates(text: str) -> list[str]:
    """Name every predicate a query's triple patterns use (nemik:W637).

    Args:
        text: The constraint's query text.

    Returns:
        The predicate terms as written; a variable predicate is returned as "?", and so is a
        query that cannot be read, because either may read any predicate.

    """
    try:
        found = _statements(_body(text))
    except ValueError:
        return ["?"]
    out: list[str] = []
    for statement in found:
        segments: list[list[str]] = [[]]
        for term in statement:
            if term == ";":
                segments.append([])
            else:
                segments[-1].append(term)
        heads = [segments[0][1:2]] + [s[:1] for s in segments[1:]]
        out += ["?" if term[0] in "?$" else term for head in heads for term in head]
    return out
