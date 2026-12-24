# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2524: the edit hook judges a file under the rules the gate's ratchets use.

The hook read pyproject.toml's lighter rules and the ratchet read ruff-house.toml, so a line over
100 columns passed every edit and failed the gate (BuildBuddy 1841a079, 2026-12-24). pyproject.toml
now names the pair the hook reads. mypy's is the house file itself. ruff's is ruff-edit.toml, which
may differ from the house in the reviewed ways below and in no other.
"""

import tomllib
from pathlib import Path

from nemik.tomlview import table

HERE = Path(__file__).absolute().parents[1]
DECLARED = {"ruff_config": "ruff-edit.toml", "mypy_config": "mypy-house.ini"}
FORMAT_WIDTH = 88


def _toml(name: str) -> dict[str, object]:
    """Read one of the repo's TOML files.

    Returns:
        Its document.

    """
    document: dict[str, object] = tomllib.loads(
        (HERE / name).read_text(encoding="utf-8")
    )
    return document


def test_pyproject_names_the_pair_the_hook_reads() -> None:
    """Without this table the hook falls back to [tool.ruff], the lighter rules."""
    hooks = table(table(_toml("pyproject.toml").get("tool")).get("mikemol-hooks"))
    assert table(hooks.get("pycheck")) == DECLARED


def test_the_edit_rules_are_the_house_rules_but_for_the_reviewed_differences() -> None:
    """A key added to ruff-edit.toml fails here until this list is edited in the same change."""
    house = _toml("ruff-house.toml")
    typed = table(table(house.get("lint")).get("flake8-type-checking"))
    assert _toml("ruff-edit.toml") == {
        "extend": "ruff-house.toml",
        # at 3.14 the formatter writes `except A, B:`, which Codon cannot parse (nemik:W2362)
        "target-version": "py313",
        # the width the formatter keeps; what is too long is the house's own limit
        "line-length": FORMAT_WIDTH,
        "lint": {
            # at 3.13 it refuses the block the ratchet asks for at 3.14 (src/nemik/runlogs.py)
            "extend-ignore": ["runtime-import-in-type-checking-block"],
            # the house's own list, and the option that asks for that block at 3.13 too
            "flake8-type-checking": {
                "exempt-modules": typed["exempt-modules"],
                "quote-annotations": True,
            },
            "pycodestyle": {"max-line-length": house["line-length"]},
        },
    }
