# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2387: the README names every console script and links the adopting guide.

The skill tells an adopter to read docs/adopting.md and to run commands the README never listed,
so a command added to [project.scripts] without a README row fails here, as one missing from the
skill fails tests/test_skill.py.
"""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
ROW = re.compile(r"^\| `(nemik-[a-z-]+)[^`]*` \| (.+) \|$", re.MULTILINE)
MODULE = re.compile(r"`(nemik\.[a-z_.]+)`")


def _scripts() -> dict[str, str]:
    """Read the console scripts of pyproject.toml.

    Returns:
        Each nemik- name under [project.scripts] with the module that it runs.

    """
    data: dict[str, dict[str, dict[str, str]]] = tomllib.loads(
        (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    return {
        name: target.partition(":")[0]
        for name, target in data["project"]["scripts"].items()
        if name.startswith("nemik-")
    }


def test_the_readme_has_a_row_for_every_console_script_and_for_nothing_else() -> None:
    """A row is of the whole name, so nemik-exports does not stand for nemik-export."""
    named = [row.group(1) for row in ROW.finditer(README)]
    assert sorted(named) == sorted(_scripts())


def test_a_module_that_a_row_names_is_the_one_that_the_script_runs() -> None:
    """A row of the second table holds the module alone; one that moves changes its row too."""
    scripts = _scripts()
    told = {
        row.group(1): found.group(1)
        for row in ROW.finditer(README)
        if (found := MODULE.fullmatch(row.group(2)))
    }
    assert told
    assert told == {name: scripts[name] for name in told}


def test_the_readme_links_the_adopting_guide() -> None:
    """The guide exists, and the README links it by path."""
    assert (ROOT / "docs/adopting.md").is_file()
    assert "](docs/adopting.md)" in README
