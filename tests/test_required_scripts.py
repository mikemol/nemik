# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2157: the venv rule lists every launcher that nemik runs from .venv/bin.

A wheel brings its modules and none of its scripts: BUILD.bazel's venv rule writes a launcher for
each name it lists and nothing else. A name it lacks is missed only in a .venv built into an empty
directory, because a build over an older one leaves the old launchers there. So five of the hooks
that .claude/settings.json runs were in no list and nobody saw it.
"""

import re
from pathlib import Path

from mikemol.hooks.consolescripts import missing
from nemik_src import named_in

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = re.compile(r"venv\}?/bin/(?:mikemol|nemik)-[a-z0-9]+(?:-[a-z0-9]+)*")
# run by another launcher and named by no file here: mikemol-bazel-admit runs it
INDIRECT = {"mikemol-membudget"}


def _run_from_venv(texts: list[str]) -> set[str]:
    """Name the launchers that texts run from a .venv/bin.

    Returns:
        The names; one run from another install, such as the host's live tools, is not among them.

    """
    return {
        str(found.group()).rpartition("/")[2]
        for text in texts
        for found in LAUNCHER.finditer(text)
    }


def _texts() -> list[str]:
    # The gate holds bazel/nemik_shell.bzl to the paths git tracks, so a new script is read here
    names = named_in((ROOT / "bazel" / "nemik_shell.bzl").read_text(encoding="utf-8"))
    files = [".claude/settings.json", *sorted(names)]
    return [(ROOT / name).read_text(encoding="utf-8") for name in files]


def test_a_launcher_is_read_from_every_spelling_of_the_venv() -> None:
    """The three spellings nemik's files use are read, and another install's tool is not."""
    text = (
        '"$real_root/.venv/bin/mikemol-shellcheck" --check-file; '
        "exec ${venv}/bin/mikemol-pycheck; .venv/bin/nemik-check; "
        "$HOME/tools/live/nemik/bin/mikemol-hook-tick-stop"
    )
    assert _run_from_venv([text]) == {
        "mikemol-shellcheck",
        "mikemol-pycheck",
        "nemik-check",
    }


def test_the_venv_rule_lists_every_launcher_run_from_it() -> None:
    """MUTANT: with a hook's line taken out of the rule, its name is given here."""
    needed = _run_from_venv(_texts()) | INDIRECT
    # one name from each kind of file, so an unread kind is not a pass
    kinds = {
        "mikemol-hook-pycheck",
        "mikemol-githook-pre-push",
        "mikemol-gate-targets",
    }
    assert kinds <= needed
    assert missing((ROOT / "BUILD.bazel").read_text(encoding="utf-8"), needed) == []
