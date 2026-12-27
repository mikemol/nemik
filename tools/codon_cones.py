# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3177: the files that a module needs to compile under Codon, read from its imports.

tools/codon_programs.py writes them to bazel/codon_cones.bzl, so that a module's target is given
its own files and no others, and tools/codon_runs.py --write stages the same ones (nemik:W3241).
"""

import tempfile
from pathlib import Path

from codon_census import stage
from codon_walls import closure, module_name, read_package


def stage_cones(root: Path, names: list[str], tree: Path) -> dict[str, Path]:
    """Copy each module's cone, and no other file, to a directory of its own.

    Codon finds an import by its file, so a program compiled over the whole package says nothing
    of a file that the cone does not name.

    Args:
        root: The repository root.
        names: The modules, by dotted name.
        tree: An empty scratch directory.

    Returns:
        {module: the directory that holds the package}, without the annotations future.

    """
    out: dict[str, Path] = {}
    for name, paths in cones(root, names).items():
        out[name] = tree / name
        with tempfile.TemporaryDirectory() as tmp:
            for path in paths:
                copy = Path(tmp) / path
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes((root / path).read_bytes())
            stage(Path(tmp) / "src", out[name], strip=True)
    return out


def cones(root: Path, names: list[str]) -> dict[str, list[str]]:
    """Name the files of each module's import cone.

    Args:
        root: The repository root.
        names: The modules, by dotted name.

    Returns:
        {module: paths from the root, sorted}. A `.codon` file is named beside the module it
        stands for, and the package's own __init__.py is in every cone. An import under
        `if TYPE_CHECKING:` counts: Codon reads it and refuses a file that is not there.

    """
    src = root / "src"
    package = {
        name: facts._replace(nemik=facts.nemik | facts.guarded)
        for name, facts in read_package(src).items()
    }
    files: dict[str, list[str]] = {}
    for path in sorted((src / "nemik").rglob("*.py")):
        module = module_name(path.relative_to(src / "nemik"))
        both = [path, path.with_suffix(".codon")]
        files[module] = [p.relative_to(root).as_posix() for p in both if p.exists()]
    return {
        name: sorted(
            path
            for module in {"nemik", *closure(name, package)}
            for path in files[module]
        )
        for name in names
    }
