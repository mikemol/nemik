# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3328 (github:W539): where the program of a session hook runs from, and whether it may.

A hook whose program fails to start blocks nothing, and nobody is told: the session goes on with no
guards. A program in a checkout or in a build's output is replaced under a running session, so a
hook runs from a pinned install (operator, 2026-12-29).

It is judged by what is allowed and never by bad words in its path: mtools' settings name launchers
in hooks/bin, whose text says neither bazel-out nor .venv, and which go on to a build's output. The
allowed places are luthen's: the manifest that its installer writes beside the builds.

Pure: text and paths in, a word out. What a path resolves to and whether it can run are the
caller's to read.
"""

from nemik.tracker import DICT, STR, parse_tree

PINNED = "a pinned install"
BUILD = "a build's output"
SCRIPT = "a file of a checkout"
VENV = "a checkout's own .venv"
HOST = "a program of the host"
# a Violation from the first day; VENV and HOST are counted down instead (nemik:W3335)
FAULTS = [BUILD, SCRIPT]

BY_SHA = "by-sha"
SHA_LENGTH = 40
BUILD_DEPTH = 5  # by-sha, the sha, the tool, bin, the program
BUILD_MARKS = ["/bazel-out/", "/execroot/"]
SPACE = " \t\n"
NOT_PLAIN = "$`;|&()<>"


class UnplainCommandError(ValueError):
    """A command whose program cannot be told from its text, which does not make it a good one."""

    def __init__(self, why: str) -> None:
        """Say what is in the way."""
        super().__init__(f"the program cannot be told: {why}")


def commands(settings: str) -> list[str]:
    """Read the commands of the hooks that a settings file declares.

    Args:
        settings: The text of a .claude/settings.json.

    Returns:
        Each command as it is written, in the file's order; none when it declares no hook. Text that
        is not JSON raises ValueError.

    Raises:
        TypeError: the settings are no object, or a hook of type command has no command.

    """
    tree = parse_tree(settings)
    if tree.kinds[tree.root] != DICT:
        message = "the settings are not an object"
        raise TypeError(message)
    found: list[str] = []
    for event in tree.kids[tree.get(tree.root, "hooks")]:
        for group in tree.kids[event]:
            for hook in tree.kids[tree.get(group, "hooks")]:
                if tree.string(hook, "type") != "command":
                    continue
                command = tree.get(hook, "command")
                if tree.kinds[command] != STR:
                    message = "a hook of type command has no command"
                    raise TypeError(message)
                found.append(tree.texts[command])
    return found


def _word(text: str) -> tuple[str, str]:
    """Take the first word of a command, its quotes read as a shell reads them.

    Returns:
        The word, and the text after it.

    Raises:
        UnplainCommandError: a quote is not closed.

    """
    out, quote, at = "", "", 0
    while at < len(text):
        char = text[at]
        if quote and char == quote:
            quote = ""
        elif not quote and char in "\"'":
            quote = char
        elif not quote and char in SPACE:
            break
        else:
            out += char
        at += 1
    if quote:
        why = "a quote is not closed"
        raise UnplainCommandError(why)
    return out, text[at:].lstrip()


def _assigns(word: str) -> bool:
    """Say whether a word sets a variable for the command after it.

    Returns:
        True for NAME=value.

    """
    name, equals, _ = word.partition("=")
    if not equals or not name or name[0].isdigit():
        return False
    return name.replace("_", "a").isalnum()


def program(command: str, home: str, project: str) -> str:
    """Name the program that a hook's command starts.

    Args:
        command: The command as the settings have it.
        home: What HOME stands for.
        project: What CLAUDE_PROJECT_DIR stands for: the repo's directory.

    Returns:
        The program's path or bare name, the two variables put in.

    Raises:
        UnplainCommandError: there is none, or another variable or shell text stands in its place.

    """
    word, rest = _word(command.strip())
    while word == "env" or _assigns(word):
        word, rest = _word(rest)
    for name, value in (("CLAUDE_PROJECT_DIR", project), ("HOME", home)):
        word = word.replace("${" + name + "}", value).replace("$" + name, value)
    if word.startswith("~/"):
        word = home + word[1:]
    if not word:
        why = "there is none"
        raise UnplainCommandError(why)
    for char in NOT_PLAIN:
        if char in word:
            why = f"{char} is in its place"
            raise UnplainCommandError(why)
    return word


def tools(manifest: str) -> list[str]:
    """Read which tools luthen's installer has installed.

    Args:
        manifest: The text of the manifest.json that it writes beside the builds.

    Returns:
        The tools' names, sorted. Text that is not JSON raises ValueError.

    Raises:
        TypeError: it names no tool. Every hook would be at fault by a file that says nothing.

    """
    tree = parse_tree(manifest)
    held = tree.get(tree.root, "tools")
    if tree.kinds[held] != DICT or not tree.names[held]:
        message = "the install manifest names no tool"
        raise TypeError(message)
    return sorted(tree.names[held])


def _pinned(path: str, install: str, named: list[str]) -> bool:
    """Say whether a resolved path is a program of a pinned build.

    Returns:
        True for <install>/by-sha/<sha>/<tool>/bin/<program>, the tool one that is installed.

    """
    if not path.startswith(install + "/"):
        return False
    parts = path[len(install) + 1 :].split("/")
    if len(parts) != BUILD_DEPTH or parts[0] != BY_SHA or parts[3] != "bin":
        return False
    sha = parts[1]
    whole = len(sha) == SHA_LENGTH and all(c in "0123456789abcdef" for c in sha)
    return whole and parts[2] in named


def place(
    path: str, resolved: list[str], fleet: str, install: str, named: list[str]
) -> str:
    """Say what kind of place a hook's program runs from.

    Args:
        path: The program as `program` gives it.
        resolved: What it resolves to: with the links of its directory followed, and with its own
            too. Both, since the python of a .venv is a link to an interpreter elsewhere, while a
            name in ~/.local/bin is a link into a pinned build.
        fleet: The directory that holds the checkouts.
        install: The directory of the pinned builds, its links followed.
        named: The tools that are installed there (tools).

    Returns:
        PINNED, BUILD, SCRIPT, VENV or HOST.

    """
    if any(_pinned(real, install, named) for real in resolved):
        return PINNED
    every = [path, *resolved]
    if any(mark in real for real in every for mark in BUILD_MARKS):
        return BUILD
    if "/.venv/" in path:
        return VENV
    if any(real.startswith(fleet + "/") for real in every):
        return SCRIPT
    return HOST
