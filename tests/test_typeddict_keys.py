# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3100: which keys a TypedDict requires is for mypy alone, and nothing reads it at run time.

A key that may be absent is `NotRequired`, imported for types only, because the pinned Codon can
parse neither `total=False` on a class nor an import of NotRequired. At run time the class then
cannot see the mark, and lists every key in `__required_keys__`, where `total=False` listed none.
That is harmless only while nothing reads those attributes, so this fails when a module starts to.
"""

import ast
from importlib.resources import files
from pathlib import Path

PACKAGE = Path(str(files("nemik")))
READS = {
    "__optional_keys__",
    "__required_keys__",
    "__total__",
    "get_type_hints",
    "is_typeddict",
}


def reads(source: str) -> set[str]:
    """Find the names that ask at run time what a TypedDict requires.

    Returns:
        Those the source uses, as a name, an attribute, an import or a string.

    """
    found: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.alias):
            found.add(node.name)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            found.add(node.value)
    return found & READS


def class_keywords(source: str) -> list[str]:
    """Name the TypedDict classes that take a keyword, `total=False` or another.

    Returns:
        The class names, in the order written.

    """
    return [
        node.name
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.ClassDef)
        and any(k.arg == "total" for k in node.keywords)
    ]


def _sources() -> dict[str, str]:
    """Read every module of the package.

    Returns:
        {path under the package: its text}.

    """
    found = {
        str(p.relative_to(PACKAGE)): p.read_text(encoding="utf-8")
        for p in sorted(PACKAGE.rglob("*.py"))
    }
    assert "witnesses.py" in found
    return found


def test_each_way_to_read_the_keys_is_found() -> None:
    """MUTANT: a walk of attributes alone would miss a getattr, or an import from typing."""
    assert reads("x = Card.__required_keys__") == {"__required_keys__"}
    assert reads("getattr(Card, '__total__')") == {"__total__"}
    assert reads("from typing import get_type_hints as g") == {"get_type_hints"}
    assert reads("required_keys = 1  # __total__") == set()
    assert class_keywords("class A(TypedDict, total=False): ...") == ["A"]
    assert class_keywords("class A(TypedDict): ...\nB = f('B', total=False)") == []


def test_no_module_reads_which_keys_a_typeddict_requires() -> None:
    """Such a reader would be told that every key is required."""
    found = {name: got for name, text in _sources().items() if (got := reads(text))}
    assert found == {}


def test_no_class_says_total() -> None:
    """The pinned Codon cannot parse it, and stops there before any error the walls model names."""
    found = {
        name: got for name, text in _sources().items() if (got := class_keywords(text))
    }
    assert found == {}
