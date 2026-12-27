# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W154: the field manifest for the static public view.

`data/field-manifest.json` names every field each published file may carry. `unmanifested` returns
the fields a rendered document has that the manifest does not, so the static build (nemik:W153)
fails instead of publishing a field nobody classified (operator 2026-10-01, luthen's withhold-whole
contract). It checks the export's shape, not its values: which items are withheld is luthen's list.

This module is the pure half (nemik:W1179): it takes the manifest as a parsed argument and imports
nothing, like nemik.tiers and nemik.adoption, so the Codon census can compile it. Reading the
manifest file is apischema.load's, and apischema.unmanifested is the call with the packaged one.
"""

# For each published file, the fields each of its sections may carry.
Manifest = dict[str, dict[str, dict[str, str]]]


def _dict(value: object) -> dict[str, object]:
    """Read a parsed JSON value as an object; a missing one (None) reads as empty.

    Returns:
        The object's entries, keyed by string.

    Raises:
        TypeError: when the value is present and is not an object, so a corrupt document is
            refused instead of reading as no fields.

    """
    if value is None:
        return {}
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    msg = f"expected an object, got {type(value).__name__}"
    raise TypeError(msg)


def _list(value: object) -> list[object]:
    """Read a parsed JSON value as an array; a missing one (None) reads as empty.

    Returns:
        The array's elements.

    Raises:
        TypeError: when the value is present and is not an array.

    """
    if value is None:
        return []
    if isinstance(value, list):
        items: list[object] = value
        return items
    msg = f"expected an array, got {type(value).__name__}"
    raise TypeError(msg)


def _fields(rows: object) -> set[str]:
    if not isinstance(rows, list):
        return set()
    return {k for r in _list(rows) for k in _dict(r)}


def _mistagged(name: str, doc: object, spec: dict[str, dict[str, str]]) -> list[str]:
    """Judge a list of tagged rows: each says in `kind` which section it is, and has its fields.

    Args:
        name: The published path of the file.
        doc: The parsed published file.
        spec: The file's sections, one for each kind of row.

    Returns:
        One entry for each kind the manifest does not have, each field a kind does not have and
        each that a row of it lacks.

    """
    bad: set[str] = set()
    for row in _list(doc):
        fields = _dict(row)
        kind = str(fields.get("kind"))
        if kind not in spec:
            bad.add(f"{name}: no kind of row is {kind}")
            continue
        bad |= {f"{name} {kind}.{k}" for k in fields if k not in spec[kind]}
        bad |= {f"{name} {kind} lacks {k}" for k in spec[kind] if k not in fields}
    return sorted(bad)


def unmanifested(name: str, doc: object, m: Manifest) -> list[str]:
    """`path.field` for every field of `doc` (the parsed published file `name`) not in `m`.

    Args:
        name: The published path of the file, such as `graph.json` or `goals/<repo>.json`.
        doc: The parsed published file.
        m: The manifest's files section.

    Returns:
        One `name section.field` entry per field the manifest does not list, or one
        entry when the file is not in the manifest.

    """
    folder = name.partition("/")[0]
    key = folder + "/<repo>.json" if folder in {"goals", "supports"} else name
    if key not in m:
        return [f"{name}: file is not in the manifest"]
    spec = m[key]
    bad: list[str] = []
    top = _dict(doc) if key in {"graph.json", "wake.json", "history.json"} else {}

    def check(section: str, rows: object) -> None:
        bad.extend(
            f"{name} {section}.{k}" for k in sorted(_fields(rows) - set(spec[section]))
        )

    if key == "graph.json":
        for section in ("nodes", "edges", "inbound", "operator"):
            check(section, top.get(section))
        check("health", list(_dict(top.get("health")).values()))
        bad += [
            f"{name} top.{k}"
            for k in sorted(
                set(top)
                - set(spec)
                - {"nodes", "edges", "inbound", "operator", "findings"}
            )
        ]
        bad += [
            f"{name} findings.{r}"
            for r, fs in _dict(top.get("findings")).items()
            if any(
                not isinstance(f, list) or not all(isinstance(x, str) for x in _list(f))
                for f in _list(fs)
            )
        ]
    elif key == "wake.json":
        bad += [f"{name} top.{k}" for k in sorted(set(top) - set(spec["top"]))]
        check("roster", top.get("roster"))
        check(
            "waiting",
            [
                w
                for r in _list(top.get("roster"))
                for w in _list(_dict(r).get("waiting"))
            ],
        )
        bad += [
            f"{name} operator.{k}"
            for k in sorted(set(_dict(top.get("operator"))) - set(spec["operator"]))
        ]
    elif key == "history.json":
        check("weeks", [row for rows in top.values() for row in _list(rows)])
    elif all("kind" in fields for fields in spec.values()):
        bad += _mistagged(name, doc, spec)
    else:
        # a flat document has one section, which names its rows
        for section in spec:
            check(section, doc)
    return bad
