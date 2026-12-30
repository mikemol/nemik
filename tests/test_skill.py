# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""The nemik skill (skills/nemik/SKILL.md, linked into ~/.claude/skills) stays current.

Adding a command or a check rule without documenting it fails here (operator 2026-09-28: "a skill
that remains up-to-date on how to use nemik"). The text also names no checkout path and puts every
tool name in a code span (nemik:W2486): a path into one clone's tree is not the tool a peer runs,
and a bare name cannot be searched for or checked against the commands that exist.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = (ROOT / "skills/nemik/SKILL.md").read_text()

# the three ways to write a path into a clone's tree: absolute, HOME, tilde; and a build/ directory
CHECKOUT = re.compile(r"(?:/home/[\w.-]+|~|\$\{?HOME\}?)/github/[\w.-]+")
BUILD = re.compile(r"(?<![\w./-])build/")
OWN_TREE = re.compile(
    r"(?<![\w./~-])(?:(?:src|tests|docs|tools|bazel|checks)/[\w./-]*\.\w+|src/nemik)"
)
SPANS = re.compile(r"```.*?```|`[^`\n]*`", re.DOTALL)
LIVE_PIN = "/home/mikemol/.local/share/luthen-tools/live/nemik/bin/nemik-check"


def checkout_paths(text: str) -> list[str]:
    """Find the checkout-path forms in a text.

    Returns:
        Each match: a path into a repo under github (absolute, HOME or tilde form) or a build/
        path. The root alone (`~/github`, naming no repo) is not one.

    """
    found: list[str] = []
    for pattern in (CHECKOUT, BUILD):
        found += [text[m.start() : m.end()] for m in pattern.finditer(text)]
    return found


def repo_paths(text: str) -> list[str]:
    """Find the paths into nemik's own tree in a text (nemik:W2389).

    Returns:
        Each file under one of its directories, and `src/nemik` itself.

    """
    return [text[m.start() : m.end()] for m in OWN_TREE.finditer(text)]


def bare_tools(text: str, tools: list[str]) -> list[str]:
    """Find tool names that sit outside every code span.

    Args:
        text: The skill text.
        tools: The command names to look for.

    Returns:
        The names found in the prose, once code spans and fences are removed.

    """
    prose = SPANS.sub(" ", text)
    found: list[str] = []
    for tool in tools:
        pattern = re.compile(rf"(?<![\w-]){re.escape(tool)}(?![\w-])")
        found += [prose[m.start() : m.end()] for m in pattern.finditer(prose)]
    return found


def _scripts() -> list[str]:
    """List nemik's own commands.

    Returns:
        The nemik- script names pyproject declares.

    """
    data: dict[str, dict[str, dict[str, str]]] = tomllib.loads(
        (ROOT / "pyproject.toml").read_text()
    )
    return [s for s in data["project"]["scripts"] if s.startswith("nemik-")]


def test_every_nemik_command_is_documented() -> None:
    """Every nemik command is documented."""
    missing = [s for s in _scripts() if f"`{s}" not in SKILL]
    assert not missing, f"skills/nemik/SKILL.md does not document {missing}"


def test_the_tools_line_names_the_pinned_install_not_a_checkout() -> None:
    """The skill sends a session to the pinned install (nemik:W2482, operator 2026-11-23)."""
    line = next(s for s in SKILL.splitlines() if s.startswith("Tools (host):"))
    assert "/.local/share/luthen-tools/live/nemik/bin/<tool>" in line
    assert ".venv/bin" not in SKILL


def test_every_check_shape_is_documented() -> None:
    """Every check shape is documented."""
    shapes: list[str] = re.findall(
        r"^nemik:(\w+Shape) a sh:NodeShape",
        (ROOT / "src/nemik/data/shapes.ttl").read_text(),
        re.MULTILINE,
    )
    assert shapes
    missing = [s for s in shapes if f"`{s}`" not in SKILL]
    assert not missing, f"skills/nemik/SKILL.md does not document {missing}"


def test_the_skill_names_no_checkout_path() -> None:
    """No `~/github/<repo>/...`, absolute or HOME form, and no build/ path, in the skill."""
    assert checkout_paths(SKILL) == []


def test_the_skill_sends_nobody_to_a_file_of_nemiks_own_tree() -> None:
    """nemik:W2389: it is read from an install, in another repo, where no such file is."""
    assert repo_paths(SKILL) == []


def test_a_path_of_the_tree_is_found_and_a_peers_or_a_hosts_is_not() -> None:
    """MUTANT: a rule that wants backticks misses the ones in plain prose."""
    held = "see docs/pdf-views.md, `src/nemik` and (tests/test_skill.py fails)"
    found = ["docs/pdf-views.md", "src/nemik", "tests/test_skill.py"]
    assert repo_paths(held) == found
    others = "`<repo>/inbox/x.md` ~/.config/nemik/ics.toml docs and tools, a/docs/x.md"
    assert repo_paths(others) == []


def test_every_checkout_form_is_refused_and_the_root_alone_is_not() -> None:
    """Each form planted in a fixture text is found; the controls are not."""
    forms = [
        "`/home/mikemol/github/nemik/.venv/bin/x`",
        "`~/github/nemik/.venv/bin/x`",
        "`$HOME/github/nemik/x`",
        "`${HOME}/github/nemik/x`",
        "`build/lib/x`",
    ]
    for form in forms:
        assert len(checkout_paths(f"run {form} now")) == 1, form
    assert checkout_paths("all take `--root` (default `~/github`)") == []
    assert checkout_paths(f"`{LIVE_PIN}` and a prebuild/ word") == []


def test_a_repo_with_no_watchdog_is_not_said_to_have_no_session() -> None:
    """nemik:W2384: on 2026-12-27 nemik's watchdog read 0 for hours while its session worked.

    The command is one reading of every repo: it names no repo and waits for nothing, so that no
    session copies a bound in wall time from it. It takes the largest sample of the hour and not
    the last, as the operator ruled (host line 85795): a failure is a range with nothing above 0.
    """
    [line] = [each for each in SKILL.splitlines() if "mikemol.watchdog.armed" in each]
    window = 'max_over_time({__name__="mikemol.watchdog.armed"}[1h])'
    command = f"mikemol-otlp query-metrics 'max by (repo) ({window})'"
    assert line.strip() == f"`{command}`."
    text = " ".join(SKILL.split())
    assert "every repo that sent a sample in the hour" in text
    assert "none did, and NOT that there was no session" in text
    assert (
        "nothing is sent where no watchdog ran and no tool was called, "
        "or where the repo's settings do not wire the beat hook"
    ) in text


def test_every_tool_name_is_in_a_code_span() -> None:
    """The skill's prose names each tool in backticks."""
    assert bare_tools(SKILL, _scripts()) == []


def test_a_bare_tool_name_is_caught_and_a_spanned_one_is_not() -> None:
    """The control is the same name inside a span, a fence and a longer name."""
    tools = ["nemik-check", "nemik-rank"]
    assert bare_tools("when nemik-check prints a Warning", tools) == ["nemik-check"]
    assert bare_tools("the nemik-rank's units", tools) == ["nemik-rank"]
    assert bare_tools("run `nemik-check --warnings` first", tools) == []
    assert bare_tools("```\nnemik-check --letters\n```", tools) == []
    assert bare_tools("nemik-check-extra and nemik-rankings", tools) == []
