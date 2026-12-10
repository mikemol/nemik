# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2469: the walls model is calibrated by the compiler, in both directions.

tools/codon_walls.py models what the pinned Codon refuses, and the census (codon-baseline.json)
records what it refuses: the FIRST error of each failing module. The model must agree with it:
an UNDERCOUNT is a failing module whose first error no wall in its own row explains (the guarded
collections.abc use that W2467 found), and an OVERCOUNT is a module with walls that the compiler
accepts (a model claiming walls in a module Codon compiles makes a paydown look harder than it is).
A module is in codon-baseline.json only while it fails, so a row for a module outside it is an
overcount; a dotted name (a subpackage the census does not compile) is not judged.
"""

import json
import re
from pathlib import Path
from typing import cast

import codon_walls

ROOT = Path(__file__).resolve().parents[1]


def _read(name: str) -> dict[str, dict[str, str]]:
    """Read one of the repo's JSON ratchet files as {module: {key: text}}.

    Returns:
        The two-level mapping the file holds.

    """
    parsed: object = json.loads((ROOT / name).read_text(encoding="utf-8"))
    return cast("dict[str, dict[str, str]]", parsed)


MISSING = re.compile(r"no module named '([\w.]+)'")
NO_NAME = re.compile(r"cannot import name '(\w+)' from '([\w.]+)'")
KEYWORD_ONLY = "syntax error, unexpected ','"
# The undercounts the walls model has today, one reason each. The list only shrinks: a module
# the model comes to explain fails the test until it is removed here, and a new gap fails it
# until the model (or the operator's ruling, nemik:W2820) covers it.
KNOWN_GAPS = {
    "adapter": "a guarded collections.abc use the model does not see",
    "withheld": "a guarded collections.abc use the model does not see",
    "withheldage": "a guarded collections.abc use the model does not see",
    "witnesses": "a class keyword argument, a wall the model has no label for",
    "witnesses_cli": "the package init nemik.__init__ is a wall inside the package",
}
CLASS_ARG = "class decorator got unexpected argument"


def kind_of(error: str) -> str | None:
    """Name the wall an error line of Codon's belongs to, in the walls file's own labels.

    Args:
        error: The first error line the census recorded for a module.

    Returns:
        The wall label, or None when no rule names this error (an unexplained error).

    """
    found = MISSING.search(error)
    if found:
        return codon_walls.group(f"import {found.group(1)}")
    missing_name = NO_NAME.search(error)
    if missing_name:
        name, module = missing_name.groups()
        return codon_walls.group(f"from {module} import {name}")
    if error.startswith(KEYWORD_ONLY):
        return codon_walls.BARE_STAR
    if error.startswith(CLASS_ARG):
        return codon_walls.CLASS_CALL
    return None


def unexplained(
    base: dict[str, dict[str, str]], walls: dict[str, dict[str, str]]
) -> list[str]:
    """List each failing module whose first error no wall in its own row explains.

    Args:
        base: codon-baseline.json: the failing modules and their first errors by mode.
        walls: codon-walls.json: each module's walls.

    Returns:
        One line per undercounted module, sorted.

    """
    out: list[str] = []
    for name, modes in sorted(base.items()):
        error = modes.get("stripped") or modes.get("as_written") or ""
        kind = kind_of(error)
        if kind is None or kind not in walls.get(name, {}):
            out.append(f"{name}: {error[:80]} (wall {kind})")
    return out


def overcounted(
    base: dict[str, dict[str, str]], walls: dict[str, dict[str, str]]
) -> list[str]:
    """List each module with walls that the census does not record as failing.

    Args:
        base: codon-baseline.json.
        walls: codon-walls.json.

    Returns:
        The modules, sorted; a dotted name is a subpackage the census does not compile.

    """
    return sorted(m for m in walls if "." not in m and m not in base)


def test_the_error_lines_map_to_the_walls_file_labels() -> None:
    """The rules the calibration reads Codon's first errors by."""
    assert kind_of("no module named 'collections.abc'") == "collections.abc"
    assert kind_of("no module named 'rdflib'") == "rdflib"
    assert kind_of("no module named 'mikemol.otlp.logs'") == codon_walls.FAMILY
    assert kind_of(KEYWORD_ONLY + " after x") == codon_walls.BARE_STAR
    assert kind_of(CLASS_ARG) == codon_walls.CLASS_CALL
    assert kind_of("something Codon said that no rule names") is None


def test_an_undercount_is_named() -> None:
    """A failing module whose first error no wall in its row explains is listed."""
    base = {"flow": {"stripped": "no module named 'collections.abc'"}}
    assert unexplained(base, {"flow": {"fractions": "reached"}}) == [
        "flow: no module named 'collections.abc' (wall collections.abc)"
    ]
    assert unexplained(base, {"flow": {"collections.abc": "reached"}}) == []
    unknown = {"odd": {"stripped": "an error no rule names"}}
    assert unexplained(unknown, {"odd": {"x": "reached"}}) != []


def test_an_overcount_is_named() -> None:
    """A module with walls that compiles (is not in the baseline) is listed."""
    walls = {"flow": {"fractions": "reached"}, "shims.ask_cli": {"tempfile": "reached"}}
    assert overcounted({"flow": {}}, walls) == []
    assert overcounted({}, walls) == ["flow"]


def test_the_model_agrees_with_the_compiler() -> None:
    """Every failing module's first error is explained, and no compiling module has walls."""
    base = _read("codon-baseline.json")
    walls = _read("codon-walls.json")
    lines = unexplained(base, walls)
    gaps = {line.split(":", 1)[0] for line in lines}
    assert [x for x in lines if x.split(":", 1)[0] not in KNOWN_GAPS] == []
    assert sorted(set(KNOWN_GAPS) - gaps) == []
    assert overcounted(base, walls) == []
