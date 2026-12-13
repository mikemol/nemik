# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2564: no shape matches a NODE by its IRI text.

The string form of supersession (STRENDS over a node's IRI against a literal id) was the mechanism
under nemik:R22: a text match is invisible to the incremental SHACL run, whose neighbourhood walks
edges. This pins the rule over every `sh:select` in shapes.ttl, with planted selects that must be
refused.
"""

from __future__ import annotations

import re

from rdflib.namespace import SH

from nemik.check import shapes

STRING_FUNCTIONS = (
    "STRENDS",
    "STRSTARTS",
    "CONTAINS",
    "REGEX",
    "SUBSTR",
    "STRAFTER",
    "STRBEFORE",
)
# predicates whose subject and object are NODES, never text
NODE_EDGES = ("supersedes", "handoff", "finding", "passOf")
CALL = re.compile(r"\b(" + "|".join(STRING_FUNCTIONS) + r")\s*\(")
VARIABLE = re.compile(r"[?$]\w+")
SUBJECT_OF = re.compile(r"([?$]\w+)\s+<[^>]*#(?:" + "|".join(NODE_EDGES) + r")>")
OBJECT_OF = re.compile(r"<[^>]*#(?:" + "|".join(NODE_EDGES) + r")>\s+([?$]\w+)")


def _first_argument(text: str, start: int) -> str:
    """Read a function call's first argument, from just after its opening parenthesis.

    Args:
        text: The select text.
        start: The index just after the call's opening parenthesis.

    Returns:
        The argument text up to the comma or closing parenthesis at depth 0, string literals
        skipped whole.

    """
    depth = 0
    i = start
    quote = ""
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
        elif ch == "," and depth == 0:
            break
        i += 1
    return text[start:i]


def _texts(pattern: re.Pattern[str], text: str, group: int) -> list[str]:
    """Cut the text a pattern matches, by span, so the result is plain strings.

    Args:
        pattern: The pattern.
        text: The text to search.
        group: The group to cut; 0 is the whole match.

    Returns:
        The matched text of each match.

    """
    return [text[m.start(group) : m.end(group)] for m in pattern.finditer(text)]


def node_text_matches(select: str) -> list[str]:
    """Name each string-function call in a select whose first argument is a node.

    A node is `$this` (the focus), or a variable that is the subject or the object of one of the
    node edges (supersedes, handoff, finding, passOf).

    Args:
        select: One sh:select's SPARQL text.

    Returns:
        One entry per offending call, `FUNCTION(argument)`.

    """
    nodes = {"$this"}
    nodes.update(_texts(SUBJECT_OF, select, 1))
    nodes.update(_texts(OBJECT_OF, select, 1))
    found: list[str] = []
    for call in CALL.finditer(select):
        argument = _first_argument(select, call.end())
        if any(v in nodes for v in _texts(VARIABLE, argument, 0)):
            name = select[call.start(1) : call.end(1)]
            found.append(f"{name}({argument.strip()})")
    return found


def test_no_shape_matches_a_node_by_its_text() -> None:
    """MUTANT: the string form of supersession matched a retro by STRENDS over its IRI."""
    texts = [str(t) for t in shapes().objects(None, SH.select)]
    assert texts
    assert [(t, node_text_matches(t)) for t in texts if node_text_matches(t)] == []


def test_the_old_string_form_of_supersession_is_refused() -> None:
    """The R22 mechanism, planted: STRENDS over a node variable, over $this, and a SUBSTR."""
    old = """SELECT $this WHERE {
        ?other <https://x/ns#supersedes> ?r .
        FILTER(STRENDS(STR(?r), "/R22")) }"""
    focus = 'SELECT $this WHERE { FILTER(STRENDS(STR($this), "/handoff")) }'
    cut = """SELECT $this WHERE { ?r <https://x/ns#handoff> $this .
        FILTER(SUBSTR(STR(?r), 3) = "x") }"""
    assert node_text_matches(old) == ["STRENDS(STR(?r))"]
    assert node_text_matches(focus) == ["STRENDS(STR($this))"]
    assert node_text_matches(cut) == ["SUBSTR(STR(?r))"]


def test_a_function_over_a_literal_is_not_refused() -> None:
    """The control: a regex over a text-valued variable, as the blameless shape does, passes."""
    text = """SELECT $this WHERE { $this <https://x/ns#root> ?r .
        FILTER(REGEX(STR(?r), "forgot", "i")) }"""
    assert node_text_matches(text) == []
