# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2901: a command that drops the survey's findings does not have them computed.

check.survey yields (repo, graph, findings) and computes the findings, SHACL and the fleet checks,
unless it is told `check=False`. They are most of its cost (150 s of CPU against 23 s on
2026-12-12, 18 queues), and nine commands paid it for a value they bound to `_`.
"""

import ast
import json
from importlib.resources import files
from pathlib import Path
from typing import NotRequired, TypedDict

from nemik.check import survey

PACKAGE = Path(str(files("nemik")))
ROW = 3  # (repo, graph, findings)


class Card(TypedDict):
    """One card of a queue, as far as these queues need it."""

    symbol: str
    title: str
    status: str
    blocked_on: NotRequired[list[str]]
    enables: NotRequired[list[str]]


class State(TypedDict):
    """A queue file."""

    version: int
    project_root: str
    counter: int
    residue: list[str]
    waypoints: list[Card]


A = Card(symbol="W1", title="t", status="blocked", blocked_on=["b:W1", "nowhere"])
B = Card(symbol="W1", title="t", status="working", enables=["a:W9"])


def _queue(root: Path, repo: str, card: Card) -> None:
    """Write a repo's queue of one card under the root."""
    state: State = {
        "version": 1,
        "project_root": f"/{repo}",
        "counter": 1,
        "residue": [],
        "waypoints": [card],
    }
    path = root / repo / ".claude" / "paths-forward.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(state), encoding="utf-8")


def test_the_graphs_are_the_same_with_and_without_the_findings(tmp_path: Path) -> None:
    """The checks read the graphs and write only findings, so a caller of the graphs loses nothing.

    The control: this pair of queues does have findings, so the checks did run on one side.
    """
    _queue(tmp_path, "a", A)
    _queue(tmp_path, "b", B)
    full = list(survey(tmp_path, gate=""))
    bare = list(survey(tmp_path, gate="", check=False))
    assert any(found for _, _, found in full)
    assert not any(found for _, _, found in bare)
    assert [repo for repo, _, _ in full] == [repo for repo, _, _ in bare] == ["a", "b"]
    for (_, one, _), (_, two, _) in zip(full, bare, strict=True):
        assert one is not None
        assert two is not None
        assert len(one) > ROW
        assert one.isomorphic(two)


def _checks(call: ast.Call) -> bool:
    """Say whether a survey call computes findings: it does unless `check=False` is written.

    Returns:
        False only for a literal `check=False`.

    """
    return not any(
        k.arg == "check"
        and isinstance(k.value, ast.Constant)
        and k.value.value is False
        for k in call.keywords
    )


def _names_of_survey(tree: ast.Module) -> set[str]:
    """Name what a module calls survey by: its own name, and any `import survey as x`.

    Returns:
        The names.

    """
    return {"survey"} | {
        alias.asname
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.name == "survey" and alias.asname
    }


def _is_survey(func: ast.expr, names: set[str]) -> bool:
    """Say whether a called expression is survey, by a name or as `check.survey`.

    Returns:
        True for either.

    """
    if isinstance(func, ast.Attribute):
        return func.attr == "survey"
    return isinstance(func, ast.Name) and func.id in names


def wasted(source: str) -> list[int]:
    """Find the loops over survey that drop the findings and still have them computed.

    Returns:
        The line of each `for _, g, _ in survey(...)` without `check=False`.

    """
    tree = ast.parse(source)
    names = _names_of_survey(tree)
    return [
        node.iter.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.For | ast.comprehension)
        and isinstance(node.iter, ast.Call)
        and _is_survey(node.iter.func, names)
        and isinstance(node.target, ast.Tuple)
        and len(node.target.elts) == ROW
        and isinstance(node.target.elts[-1], ast.Name)
        and node.target.elts[-1].id == "_"
        and _checks(node.iter)
    ]


def test_only_a_loop_that_drops_the_findings_is_named() -> None:
    """The control uses them, so it must have them; a comprehension drops them as a loop does."""
    assert wasted("for _, g, _ in survey(root): ...") == [1]
    assert wasted("x = [g for _, g, _ in survey(root, gate='')]") == [1]
    assert wasted("for _, g, _ in check.survey(root): ...") == [1]
    renamed = "from nemik.check import survey as read\nfor _, g, _ in read(root): ..."
    assert wasted(renamed) == [2]
    assert wasted("for _, g, _ in survey(root, check=False): ...") == []
    assert wasted("for _, g, _ in check.survey(root, check=False): ...") == []
    assert wasted("for _, g, _ in read(root): ...") == []
    assert wasted("for r, g, found in survey(root): ...") == []


def test_no_command_has_findings_computed_that_it_drops() -> None:
    """MUTANT: `check=False` taken off any one of the callers names its file and line."""
    sources = {p.name: p.read_text(encoding="utf-8") for p in PACKAGE.rglob("*.py")}
    assert "survey(args.root, check=False)" in sources["blocks_cli.py"]
    found = {name: lines for name, text in sources.items() if (lines := wasted(text))}
    assert found == {}
