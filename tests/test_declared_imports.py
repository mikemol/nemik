# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3221: what a module of nemik imports, pyproject.toml declares outside the dev group.

On 2026-12-26 the pinned install had every file of the package, equal to main's, and
nemik.waitemit and nemik.pdf could not be imported from it: their libraries were in the dev group,
which no install takes. The tests run with the dev group installed, so none of them could see it.
"""

import ast
import re
import sys
import tomllib
from importlib.resources import files
from pathlib import Path

from nemik.tomlview import table

PYPROJECT = Path("pyproject.toml")
# the distribution that a module comes from, where the names differ
DISTS = {"dateutil": "python-dateutil"}
NAME = re.compile(r"[A-Za-z0-9._-]+")


def _paths(node: ast.AST) -> list[str]:
    # The dotted paths that an import names; of `from mikemol import x`, mikemol.x
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if not isinstance(node, ast.ImportFrom) or node.level or not node.module:
        return []
    if node.module == "mikemol":
        return [f"mikemol.{alias.name}" for alias in node.names]
    return [node.module]


def imported(text: str) -> set[str]:
    """Name the distributions a module's imports come from, wherever in it they stand.

    Args:
        text: The module's source.

    Returns:
        Their names; none for the standard library, for nemik and for a relative import.

    """
    out: set[str] = set()
    for path in [path for node in ast.walk(ast.parse(text)) for path in _paths(node)]:
        first, *rest = path.split(".")
        if first == "mikemol":
            out.add("-".join([first, *rest[:1]]))
        elif first != "nemik" and first not in sys.stdlib_module_names:
            out.add(DISTS.get(first, first))
    return out


def declared(pyproject: str) -> set[str]:
    """Name what an install of nemik can have: its dependencies and those of its extras.

    Args:
        pyproject: The text of pyproject.toml.

    Returns:
        The distributions' names, with no version.

    """
    parsed: object = tomllib.loads(pyproject)
    project = table(table(parsed)["project"])
    extras = table(project.get("optional-dependencies", {}))
    out: set[str] = set()
    for wanted in [project["dependencies"], *extras.values()]:
        assert isinstance(wanted, list)
        for found in [NAME.match(str(entry)) for entry in wanted]:
            assert found is not None
            out.add(found.group())
    return out


def undeclared(modules: dict[str, str], pyproject: str) -> dict[str, list[str]]:
    """Find the modules that import what no install has.

    Args:
        modules: The sources, by name.
        pyproject: The text of pyproject.toml.

    Returns:
        {the module: what it imports and nothing declares}.

    """
    have = declared(pyproject)
    missing = {name: sorted(imported(text) - have) for name, text in modules.items()}
    return {name: lacks for name, lacks in missing.items() if lacks}


def _package() -> dict[str, str]:
    root = Path(str(files("nemik")))
    return {
        str(path.relative_to(root)): path.read_text(encoding="utf-8")
        for path in sorted(root.rglob("*.py"))
    }


def test_every_module_imports_only_what_an_install_can_have() -> None:
    """The dev group does not count: no install takes it."""
    package = _package()
    assert {"waitemit.py", "pdf.py"} <= package.keys()
    assert undeclared(package, PYPROJECT.read_text(encoding="utf-8")) == {}


def test_the_two_modules_of_2026_12_26_are_found_without_the_extra() -> None:
    """The same package against the same file with the extra taken out."""
    text = PYPROJECT.read_text(encoding="utf-8")
    start = text.index("host = [")
    without = text[:start] + text[text.index("]", start) + 1 :]
    assert undeclared(_package(), without) == {
        "pdf.py": ["mikemol-webpage", "playwright"],
        "waitemit.py": ["mikemol-endpoints", "mikemol-otlp"],
    }


def test_an_import_is_read_in_each_form_and_place() -> None:
    """In a function, under TYPE_CHECKING, of a name of the namespace, and of a submodule."""
    text = """
import os
import rdflib.term
from dateutil import rrule
from mikemol import fence
from mikemol.otlp.metrics import Sample
from nemik import wake
from . import beside
if TYPE_CHECKING:
    from guarded import Thing


def late():
    import inner
"""
    want = "guarded inner mikemol-fence mikemol-otlp python-dateutil rdflib"
    assert sorted(imported(text)) == want.split()


def test_a_dependency_of_the_dev_group_alone_is_not_declared() -> None:
    """The group is what hid the two modules."""
    text = """
[project]
dependencies = ["a>=1"]
[project.optional-dependencies]
host = ["b"]
[dependency-groups]
dev = ["c"]
"""
    modules = {"x.py": "import a\nimport b\nimport c\n"}
    assert undeclared(modules, text) == {"x.py": ["c"]}
