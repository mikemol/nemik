# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3241: a value of an annotated type, written from the source and never run.

tools/codon_runs.py compiles a call of each public function to learn whether the pinned Codon
accepts it, so it needs one value of each parameter's type. A plain type has a literal, and a list,
set, dict or tuple holds one of each of its own. A name that nemik gives a type is followed to that
type. A class of nemik's is built from its constructor, or from a NamedTuple's fields, by the same
rules, and only the parameters that have no default are given.

Of a union the first member is written, so what Codon says of the others is not asked. In a list or
another container a union has no value here: Codon reads the type of a literal from its members, and
refused [Measured(1)] as a list of Measured where the function takes one of Measured | Unmeasured.
That is the literal's fault and not the function's.

A type with no value here, such as object, is refused by name: its function is unmeasured, never
accepted and never listed as refused.
"""

import ast
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from pathlib import Path

SCALARS = {
    "str": '"a"',
    "int": "1",
    "float": "1.0",
    "bool": "True",
    "Path": 'Path("x")',
}
# nemik.num's Codon side is num.codon, whose integers are Num (nemik:W2803)
NUMS = {**SCALARS, "int": "Num(1)"}
OPEN = {"list": "[", "set": "{", "dict": "{", "tuple": "("}
CLOSE = {"list": "]", "set": "}", "dict": "}", "tuple": ",)"}
PACKAGE = "nemik."
# in the way of a value that a container holds; no name of a type is spelled so
INSIDE = "[]"


class UnwritableError(Exception):
    """No value of a type can be written; the message is the type."""

    def __init__(self, message: str) -> None:
        """Hold the type as the source spells it."""
        super().__init__(message)


class Found(NamedTuple):
    """Where a name is defined, and as what: a class, or the type it stands for."""

    module: str
    node: ast.ClassDef | ast.expr


class Package:
    """The source of nemik, each module read once."""

    def __init__(self, src: Path) -> None:
        """Hold the directory that holds the package."""
        self.base = src / "nemik"
        self.read: dict[str, list[ast.stmt]] = {}

    def statements(self, module: str) -> list[ast.stmt]:
        """Read a module's top-level statements, with those under an `if`.

        Args:
            module: The module, by dotted name.

        Returns:
            The statements; none for a module that is not there.

        """
        if module not in self.read:
            path = self.base / (module.replace(".", "/") + ".py")
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            found: list[ast.stmt] = []
            for node in ast.parse(text).body:
                found += node.body if isinstance(node, ast.If) else [node]
            self.read[module] = found
        return self.read[module]

    def scalars(self, module: str) -> dict[str, str]:
        """Give the literal of each plain type, as a module spells them.

        Returns:
            NUMS for a module with a Codon side of its own, and SCALARS for any other.

        """
        path = self.base / (module.replace(".", "/") + ".codon")
        return NUMS if path.exists() else SCALARS

    def find(self, module: str, name: str) -> Found:
        """Follow a name to its definition, through the imports from nemik.

        Args:
            module: The module that uses the name.
            name: The name.

        Returns:
            The module that defines it, and the definition.

        Raises:
            UnwritableError: nemik does not define it.

        """
        seen: list[tuple[str, str]] = []
        at = (module, name)
        while at not in seen:
            seen.append(at)
            nodes = self.statements(at[0])
            defined = [d for node in nodes for d in _definition(node, at[1])]
            if defined:
                return Found(at[0], defined[-1])
            sources = [s for node in nodes for s in _sources(node, at[1])]
            at = sources[-1] if sources else at
        raise UnwritableError(name)


def _definition(node: ast.stmt, name: str) -> list[ast.ClassDef | ast.expr]:
    """Read what a statement makes of a name.

    Returns:
        The class, or the type it is another name for; nothing when it defines another.

    """
    if isinstance(node, ast.ClassDef) and node.name == name:
        return [node]
    if isinstance(node, ast.TypeAlias) and node.name.id == name:
        return [node.value]
    if isinstance(node, ast.Assign):
        targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
        return [node.value] if name in targets else []
    return []


def _sources(node: ast.stmt, name: str) -> list[tuple[str, str]]:
    """Read where a statement imports a name from.

    Returns:
        The module of nemik's and the name there; nothing when it does not import it from one.

    """
    if not isinstance(node, ast.ImportFrom) or node.module is None:
        return []
    if not node.module.startswith(PACKAGE):
        return []
    home = node.module.removeprefix(PACKAGE)
    return [(home, a.name) for a in node.names if (a.asname or a.name) == name]


class Writer:
    """Writes values, and remembers the classes that a program must import for them."""

    def __init__(self, package: Package) -> None:
        """Hold the package, with no class used yet."""
        self.package = package
        self.imports: dict[str, str] = {}

    def value(self, kind: ast.expr, module: str, way: tuple[str, ...] = ()) -> str:
        """Write a value of an annotated type.

        Args:
            kind: The annotation.
            module: The module that spells it, by dotted name.
            way: The names followed on the way here, so that a type that holds itself ends.

        Returns:
            The value's source.

        Raises:
            UnwritableError: no value of the type can be written.

        """
        if isinstance(kind, ast.Constant):
            return self._constant(kind, module, way)
        if isinstance(kind, ast.BinOp) and INSIDE not in way:
            return self.value(kind.left, module, way)
        if isinstance(kind, ast.Subscript) and isinstance(kind.value, ast.Name):
            return self._container(kind, kind.value.id, module, way)
        if not isinstance(kind, ast.Name) or kind.id in way:
            raise UnwritableError(ast.unparse(kind))
        scalars = self.package.scalars(module)
        if kind.id in scalars:
            return scalars[kind.id]
        home, node = self.package.find(module, kind.id)
        further = (*way, kind.id)
        if isinstance(node, ast.ClassDef):
            # what a constructor is given is not in the container that holds the class
            bare = tuple(name for name in further if name != INSIDE)
            return self._built(node, home, bare)
        return self.value(node, home, further)

    def _constant(self, kind: ast.Constant, module: str, way: tuple[str, ...]) -> str:
        """Write None, or a value of the type that a quoted annotation names.

        Returns:
            The value's source.

        Raises:
            UnwritableError: it is neither.

        """
        if kind.value is None:
            return "None"
        if not isinstance(kind.value, str):
            raise UnwritableError(ast.unparse(kind))
        return self.value(ast.parse(kind.value, mode="eval").body, module, way)

    def _container(
        self, kind: ast.Subscript, outer: str, module: str, way: tuple[str, ...]
    ) -> str:
        """Write a list, set, dict or tuple with one of each of its types.

        Returns:
            The value's source.

        Raises:
            UnwritableError: it is none of the four.

        """
        if outer not in OPEN:
            raise UnwritableError(ast.unparse(kind))
        inner = kind.slice.elts if isinstance(kind.slice, ast.Tuple) else [kind.slice]
        joint = ": " if outer == "dict" else ", "
        further = (*way, INSIDE)
        words = joint.join(self.value(each, module, further) for each in inner)
        return OPEN[outer] + words + CLOSE[outer]

    def _built(self, node: ast.ClassDef, home: str, way: tuple[str, ...]) -> str:
        """Write the construction of a class, and note its import.

        It is imported under a name that holds its module's, as two modules may each have a Row.

        Returns:
            The construction's source.

        Raises:
            UnwritableError: its source does not say what it is built from.

        """
        made = [
            each
            for each in node.body
            if isinstance(each, ast.FunctionDef) and each.name == "__init__"
        ]
        if made:
            words = self.arguments(made[0], home, way, skip=1)
        elif any(ast.unparse(base) == "NamedTuple" for base in node.bases):
            words = ", ".join(
                self.value(each.annotation, home, way)
                for each in node.body
                if isinstance(each, ast.AnnAssign) and each.value is None
            )
        else:
            raise UnwritableError(node.name)
        name = f"{home.replace('.', '_')}_{node.name}"
        self.imports[name] = f"from {PACKAGE}{home} import {node.name} as {name}"
        return f"{name}({words})"

    def arguments(
        self,
        function: ast.FunctionDef,
        module: str,
        way: tuple[str, ...] = (),
        skip: int = 0,
    ) -> str:
        """Write the arguments a call needs: one for each parameter with no default.

        Args:
            function: The function.
            module: The module that holds it, by dotted name.
            way: The names followed on the way here.
            skip: How many parameters the call does not give: a method's own object.

        Returns:
            The arguments' source, joined.

        Raises:
            UnwritableError: a parameter's type has no value, or the function is generic.

        """
        if function.type_params:
            msg = "a generic function"
            raise UnwritableError(msg)
        given = function.args
        needed = given.args[skip : len(given.args) - len(given.defaults)]
        named = [
            arg
            for arg, default in zip(given.kwonlyargs, given.kw_defaults, strict=True)
            if default is None
        ]
        words: list[str] = []
        for arg in [*needed, *named]:
            if arg.annotation is None:
                msg = f"{arg.arg} has no annotation"
                raise UnwritableError(msg)
            prefix = f"{arg.arg}=" if arg in named else ""
            words.append(prefix + self.value(arg.annotation, module, way))
        return ", ".join(words)
