# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2800: the build cache's stamp covers the code that computes what it holds."""

import ast
from importlib.resources import files

from nemik import cachestore

PREFIX = "nemik."


def _imports(name: str) -> list[str]:
    text = files("nemik").joinpath(f"{name}.py").read_text(encoding="utf-8")
    return [
        node.module.removeprefix(PREFIX)
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.ImportFrom)
        and node.module is not None
        and node.module.startswith(PREFIX)
    ]


def test_the_stamp_covers_every_module_a_solve_is_computed_by() -> None:
    """A fix to the arithmetic must change the stamp, or the old wrong solves are served again."""
    seen: set[str] = set()
    todo = ["flow"]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(_imports(name))
    assert {"flow", "exact", "num"} <= seen
    assert {f"{name}.py" for name in seen} <= set(cachestore.WATCHED)
