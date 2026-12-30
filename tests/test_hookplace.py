# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3328: a session hook runs from a pinned install, or the place it runs from is named."""

import json

import pytest

from nemik.hookplace import (
    BUILD,
    FAULTS,
    HOST,
    PINNED,
    SCRIPT,
    VENV,
    UnplainCommandError,
    commands,
    place,
    program,
    tools,
)

HOME = "/home/u"
FLEET = f"{HOME}/github"
INSTALL = f"{HOME}/.local/share/luthen-tools"
SHA = "67671235b9276fd56a971b22b58124824b3e013c"
BUILT = f"{INSTALL}/by-sha/{SHA}/nemik/bin/mikemol-hook-standing"
OUTPUT = "/var/lib/b/2a99/execroot/_main/bazel-out/k8-fastbuild/bin/.venv/bin"
LOCAL = f"{HOME}/.local/bin/nemik-check"
OWN = f"{FLEET}/life/.venv/bin/python3"
GUARD = f"{HOME}/bin/guard"
MANIFEST = '{"tools": {"nemik": {"build": "by-sha/x/nemik"}, "mikemol-otlp": {}}}'
# as mtools' settings had it on 2026-12-29, when every guard of its sessions failed to start
LAUNCHER = 'STANDING_HOOK_BLOCK=1 "$CLAUDE_PROJECT_DIR/hooks/bin/mikemol-hook-standing"'
NO_COMMAND = '{"hooks": {"Stop": [{"hooks": [{"type": "command"}]}]}}'


def _settings(*said: str) -> str:
    hooks = [{"type": "command", "command": command} for command in said]
    events: dict[str, object] = {
        "PreToolUse": [{"matcher": "Bash", "hooks": hooks[:1]}],
        "Stop": [{"hooks": hooks[1:]}],
    }
    settings: dict[str, object] = {"env": {"A": "1"}, "hooks": events}
    return json.dumps(settings)


def test_the_launcher_of_mtools_is_named_though_its_text_says_no_bad_word() -> None:
    """The instance of the ruling. MUTANT: a list of bad words lets it pass, as it has none."""
    [command] = commands(_settings(LAUNCHER))
    path = program(command, HOME, f"{FLEET}/mtools")
    assert path == f"{FLEET}/mtools/hooks/bin/mikemol-hook-standing"
    assert "bazel" not in path
    assert ".venv" not in path
    found = place(path, [path, path], FLEET, INSTALL, tools(MANIFEST))
    assert found == SCRIPT
    assert found in FAULTS


@pytest.mark.parametrize(
    ("path", "resolved", "where"),
    [
        (f"{INSTALL}/live/nemik/bin/mikemol-hook-standing", [BUILT, BUILT], PINNED),
        (BUILT, [BUILT, BUILT], PINNED),
        (LOCAL, [LOCAL, BUILT], PINNED),
        (f"{FLEET}/nemik/.venv/bin/x", [f"{OUTPUT}/x", f"{OUTPUT}/x"], BUILD),
        (OWN, [OWN, "/opt/uv/python3.14"], VENV),
        ("/usr/bin/python3", ["/usr/bin/python3", "/usr/bin/python3.14"], HOST),
        (GUARD, [GUARD, f"{FLEET}/skills/guard.py"], SCRIPT),
    ],
)
def test_a_program_is_placed_by_where_it_is(
    path: str, resolved: list[str], where: str
) -> None:
    """A link is followed, so a good name for a bad place is the bad place, and the reverse."""
    assert place(path, resolved, FLEET, INSTALL, tools(MANIFEST)) == where


@pytest.mark.parametrize(
    "path",
    [
        BUILT.replace(SHA, "main"),
        BUILT.replace(SHA, SHA[:12]),
        BUILT.replace("/nemik/", "/other/"),
        BUILT.replace("/bin/", "/lib/"),
        f"{INSTALL}/by-sha/{SHA}/nemik/bin/deeper/x",
        f"{INSTALL}-old/by-sha/{SHA}/nemik/bin/x",
    ],
)
def test_only_a_build_of_an_installed_tool_is_pinned(path: str) -> None:
    """MUTANT: anything under the install's directory allowed takes each of these for pinned."""
    assert place(path, [path, path], FLEET, INSTALL, tools(MANIFEST)) == HOST


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("/usr/bin/x --flag", "/usr/bin/x"),
        ("A=1 B_2='a b' env C=3 $HOME/x y", f"{HOME}/x"),
        ("${CLAUDE_PROJECT_DIR}/x", f"{FLEET}/a/x"),
        ("~/x", f"{HOME}/x"),
        ("'/a b/x' y", "/a b/x"),
        ("python3 $CLAUDE_PROJECT_DIR/x.py", "python3"),
    ],
)
def test_the_program_is_the_first_word_that_sets_no_variable(
    command: str, expected: str
) -> None:
    """The values of the variables before it are not it, whatever they name."""
    assert program(command, HOME, f"{FLEET}/a") == expected


@pytest.mark.parametrize(
    "command", ["", "A=1", '"$TOOLS/x"', "(cd x; y)", "`x`", '"/x', "x|y"]
)
def test_a_command_that_is_not_plain_is_refused_and_not_passed(command: str) -> None:
    """The caller tells it as a thing not known; it is no hook that is fine."""
    with pytest.raises(UnplainCommandError, match="cannot be told"):
        program(command, HOME, FLEET)


def test_every_command_of_every_event_is_read_and_nothing_else() -> None:
    """A hook of another type starts no program."""
    assert commands(_settings("a", "b", "c")) == ["a", "b", "c"]
    prompt = '{"hooks": {"Stop": [{"hooks": [{"type": "prompt", "prompt": "x"}]}]}}'
    assert commands(prompt) == []
    assert commands("{}") == []


@pytest.mark.parametrize("text", ["", "{not json", "[]", NO_COMMAND])
def test_settings_nobody_can_read_are_not_settings_with_no_hook(text: str) -> None:
    """MUTANT: an empty list here is a repo with nothing wrong."""
    with pytest.raises((ValueError, TypeError)):
        commands(text)


@pytest.mark.parametrize("text", ["", "{}", '{"tools": {}}', '{"tools": ["nemik"]}'])
def test_a_manifest_that_names_no_tool_is_refused(text: str) -> None:
    """With nothing allowed every hook of the fleet would be at fault."""
    with pytest.raises((ValueError, TypeError)):
        tools(text)
