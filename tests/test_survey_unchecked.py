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

import pytest

from nemik import serve
from nemik.check import survey
from nemik.history import Cited

PACKAGE = Path(str(files("nemik")))
ROW = 3  # (repo, graph, findings)


class Card(TypedDict):
    """One card of a queue, as far as these queues need it."""

    symbol: str
    title: str
    status: str
    blocked_on: NotRequired[list[str]]
    enables: NotRequired[list[str]]
    last_worked: NotRequired[str]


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


def test_the_gate_is_asked_once_a_repo_and_only_for_the_findings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W3135: each ask is a process, and a caller of the graphs reads no mark it makes."""
    asked: list[str] = []

    def in_gate(repo_dir: Path) -> set[str]:
        asked.append(repo_dir.name)
        return set()

    monkeypatch.setattr("nemik.check.in_gate", in_gate)
    _queue(tmp_path, "a", A)
    _queue(tmp_path, "b", B)
    list(survey(tmp_path, check=False))
    assert asked == []
    list(survey(tmp_path))
    assert asked == ["a", "b"]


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


OLD = Card(symbol="W1", title="t", status="working", last_worked="2026-10-17T00:00:00Z")
STALLED, UNVECTORED = "looks stalled", "no vector: W1."
HOUR = 3600


def _of_the_working_card(rows: list[tuple[str, str, str]]) -> list[str]:
    """Pick what two rules say of a working card: that it is stalled, that it has no vector.

    Returns:
        The rules' marks, in that order, once for each finding.

    """
    marks = (STALLED, UNVECTORED)
    return [mark for mark in marks for _, _, said in rows if mark in said]


def test_a_card_is_called_stalled_only_by_a_survey_that_asked_what_is_in_the_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W3135: unasked, W1 is in the gate and nothing says so. The vector rule needs no ask.

    The control: asked, with nothing in the gate, the same card is called stalled.
    """
    gating = {"W1"}

    def in_gate(_repo: Path) -> set[str]:
        return gating

    def land_interval(_repo: Path) -> int:
        return HOUR

    def cited_epochs(_repo: Path) -> Cited:
        return Cited({})

    monkeypatch.setattr("nemik.check.in_gate", in_gate)
    monkeypatch.setattr("nemik.stalled.land_interval", land_interval)
    monkeypatch.setattr("nemik.stalled.cited_epochs", cited_epochs)
    _queue(tmp_path, "a", OLD)
    [(_, _, unasked)] = survey(tmp_path, gate="")
    [(_, _, marked)] = survey(tmp_path)
    gating.clear()
    [(_, _, idle)] = survey(tmp_path)
    assert _of_the_working_card(unasked) == [UNVECTORED]
    assert _of_the_working_card(marked) == [UNVECTORED]
    assert _of_the_working_card(idle) == [STALLED, UNVECTORED]


def test_the_servers_survey_starts_no_process_for_a_card_worked_long_ago(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The operator's rule for nemik-serve (nemik:W783); its own test's fleet has no such card.

    The control: nemik-check's survey of the same fleet does start one.
    """

    def refuse(*_args: object, **_kwargs: object) -> None:
        message = "a process was started"
        raise AssertionError(message)

    monkeypatch.setattr("subprocess.run", refuse)
    monkeypatch.setattr("os.system", refuse)
    _queue(tmp_path, "a", OLD)
    [(_, _, rows)] = serve.survey(tmp_path)
    assert _of_the_working_card(rows) == [UNVECTORED]
    with pytest.raises(AssertionError, match="a process was started"):
        list(survey(tmp_path))


def test_the_page_says_once_that_it_does_not_run_the_stalled_rule() -> None:
    """Dropped in silence, the warnings would read as "nothing is stalled" (nemik:W3135).

    It stands in the panel's summary, which shows while the panel is closed, as it is at first.
    """
    said = "(stalled cards are not checked here; run nemik-check)"
    page = files("nemik.web").joinpath("index.html").read_text(encoding="utf-8")
    panel = page.partition('id="sec-findings"')[2].partition("</details>")[0]
    summary = panel.partition("<summary>")[2].partition("</summary>")[0]
    assert said in summary
    assert page.count(said) == 1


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
