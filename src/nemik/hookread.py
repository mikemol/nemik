# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3328 (github:W539): what nemik-check says of the programs that each repo's hooks start.

nemik.hookplace judges a program by where it is; this follows the links and asks whether the file
is there and can run, so it is for the host alone: a pod has none of these paths.

What cannot be read is said and is never clean: settings that are not JSON, a command whose program
cannot be told, and the install's manifest, without which nothing is known to be allowed.
"""

import os
from pathlib import Path

from nemik.hookplace import (
    FAULTS,
    HOST,
    UnplainCommandError,
    commands,
    place,
    program,
    tools,
)

# below the home: luthen's checks.user_tools writes it, the manifest with it
INSTALL = ".local/share/luthen-tools"
MANIFEST = "manifest.json"
MISSING = "a program that is not there"
CANNOT_RUN = "a file that cannot be run"
UNKNOWN = "a command whose program cannot be told"
WRONG = [MISSING, CANNOT_RUN, *FAULTS]  # each a Violation
WHY = (
    "a hook that fails to start blocks nothing and tells nobody, so it runs from a pinned install "
    "(~/.local/share/luthen-tools/live/<tool>/bin), which no build or edit replaces under a session"
)

Said = tuple[str, str]  # a severity and its text


class Host:
    """Where this host keeps its checkouts and its pinned installs."""

    home: str
    fleet: str
    install: str
    named: list[str]

    def __init__(self, home: Path, fleet: Path) -> None:
        """Read which tools are installed.

        A manifest that is missing raises OSError; one that is no JSON or names no tool raises
        ValueError or TypeError.
        """
        self.home = str(home)
        self.fleet = str(fleet)
        self.install = str((home / INSTALL).resolve())
        text = (Path(self.install) / MANIFEST).read_text(encoding="utf-8")
        self.named = tools(text)


def kind(command: str, project: str, host: Host) -> str:
    """Say what a hook's command starts.

    Args:
        command: The command as the settings have it.
        project: The repo's directory.
        host: Where the checkouts and the installs are.

    Returns:
        MISSING, CANNOT_RUN or UNKNOWN, or a kind of place (nemik.hookplace.place).

    """
    try:
        path = program(command, host.home, project)
    except UnplainCommandError:
        return UNKNOWN
    if "/" not in path:
        return HOST  # the session's PATH finds it, which is not this process's
    full = Path(project) / path
    if not full.exists():
        return MISSING
    if not os.access(str(full), os.X_OK):
        return CANNOT_RUN
    resolved = [str(full.parent.resolve() / full.name), str(full.resolve())]
    return place(str(full), resolved, host.fleet, host.install, host.named)


def said(settings: str, project: str, host: Host) -> list[Said]:
    """Judge one settings file.

    Args:
        settings: Its text.
        project: What CLAUDE_PROJECT_DIR stands for in it.
        host: Where the checkouts and the installs are.

    Returns:
        A Violation with the count of each kind of fault, and a Warning for the commands that could
        not be placed; none when every hook was placed and none is at fault.

    """
    try:
        found = [kind(command, project, host) for command in commands(settings)]
    except ValueError as error:
        return [("Violation", f"COULD NOT READ the hooks of {project}: {error}")]
    except TypeError as error:
        return [("Violation", f"COULD NOT READ the hooks of {project}: {error}")]
    out: list[Said] = []
    counts = [f"{found.count(k)} start {k}" for k in WRONG if k in found]
    if counts:
        whole = f"of {len(found)} session hooks {', '.join(counts)}: {WHY}"
        out.append(("Violation", whole))
    if UNKNOWN in found:
        whole = f"of {len(found)} session hooks {found.count(UNKNOWN)} have {UNKNOWN}"
        out.append(("Warning", f"{whole}: not judged"))
    return out


# how a repo's committed settings were found: these are three answers and never one
HELD = "held"
ABSENT = "absent"
UNREAD = "unread"
SETTINGS = ".claude/settings.json"
# luthen renders the user-level settings and installs the tools, so what is wrong there is its row
OWNER = "luthen-observability"
# the directory of the user-level settings: they serve every project, so a command that names one
# cannot be told
ANY_PROJECT = "$CLAUDE_PROJECT_DIR"


class Settings:
    """One settings file as it was found."""

    repo: str
    project: str
    state: str
    text: str

    def __init__(self, repo: str, project: str, state: str, text: str) -> None:
        """Hold whose it is, the directory it is for, HELD, ABSENT or UNREAD, and its text."""
        self.repo = repo
        self.project = project
        self.state = state
        self.text = text


def _rows(one: Settings, host: Host) -> list[Said]:
    """Judge one settings file by how it was found.

    Returns:
        What is wrong with it.

    """
    everyones = one.project == ANY_PROJECT
    if one.state == ABSENT:
        if everyones:
            return []  # no user-level hooks: each repo's own are judged by themselves
        words = f"has a queue and no {SETTINGS}: its sessions have no guard of its own"
        return [("Warning", words)]
    if one.state == UNREAD:
        where = f"~/{SETTINGS}" if everyones else f"{SETTINGS} of its last commit"
        return [("Violation", f"COULD NOT READ {where}")]
    rows = said(one.text, one.project, host)
    if everyones:
        return [(severity, f"~/{SETTINGS}: {words}") for severity, words in rows]
    return rows


def findings(files: list[Settings], home: Path, fleet: Path) -> dict[str, list[Said]]:
    """Judge the hooks of the whole fleet.

    Args:
        files: The committed settings of each repo that has a queue, and the user-level ones with
            ANY_PROJECT for their directory.
        home: The home directory.
        fleet: The directory that holds the checkouts.

    Returns:
        What is wrong, by repo; a repo with nothing wrong is left out. With no readable manifest it
        is one Warning of OWNER, that nothing was judged.

    """
    try:
        host = Host(home, fleet)
    except OSError as error:
        return {OWNER: [("Warning", f"the session hooks were NOT JUDGED: {error}")]}
    except ValueError as error:
        return {OWNER: [("Warning", f"the session hooks were NOT JUDGED: {error}")]}
    except TypeError as error:
        return {OWNER: [("Warning", f"the session hooks were NOT JUDGED: {error}")]}
    out: dict[str, list[Said]] = {}
    for one in files:
        rows = _rows(one, host)
        if rows:
            out[one.repo] = out.get(one.repo, []) + rows
    return out
