# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2491: the retros whose content is one level down, laid out to be read.

The first retros of a queue (nemik:R1 to R21, November 2026) are wrappers: an id, a list `retros`
that holds the findings, a `subtracted_set` and a `fixpoint`. The writer's --retros prints their ids
and nothing more, and no shape reads them, so their findings are seen by nobody. This lays them out
and changes nothing that is stored (the host's ruling of 2026-12-09: a renderer, and no migration).

They are history: the shapes that hold a retro to its trigger, root and findings are not applied to
them, and each line that says one is there says that too. Builtin types only, for the Codon census.
"""

from nemik.tomlview import strings, table

NOT_JUDGED = "legacy form, not held to the retro shapes"
WHAT = ["card", "layer", "owner", "due"]
WHY = ["trigger", "root", "witness", "certify_change"]


def _text(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _items(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def is_legacy(retro: dict[str, object]) -> bool:
    """Say whether a retro is a wrapper: it holds its findings under `retros`.

    Returns:
        True when the retro has that key, whatever it holds.

    """
    return "retros" in retro


def legacy_of(retros: object) -> list[dict[str, object]]:
    """Pick the wrappers out of a queue's retros.

    Returns:
        The wrappers, in the queue's order; none for a value that is no list.

    """
    found = [table(retro) for retro in _items(retros)]
    return [retro for retro in found if is_legacy(retro)]


def _entry_lines(number: int, entry: object) -> list[str]:
    """Lay out one finding of a wrapper.

    Returns:
        Its id with what it says, a line for each reason it gives; or one line that says that the
        entry cannot be read, for one that is no object or has no id.

    """
    fields = table(entry)
    ident = _text(fields.get("id"))
    if not ident:
        why = "it has no id" if isinstance(entry, dict) else "it is no object"
        return [f"  entry {number} cannot be read: {why}"]
    said = [f"{key} {_text(fields.get(key))}" for key in WHAT if _text(fields.get(key))]
    lines = [f"  {ident}  {', '.join(said)}".rstrip()]
    lines.extend(
        f"    {key}: {_text(fields.get(key))}" for key in WHY if _text(fields.get(key))
    )
    return lines


def lines_of(retro: dict[str, object]) -> list[str]:
    """Lay out one wrapper.

    Returns:
        A head line with its id, whether it was a fixpoint and how many findings it subtracted,
        then the lines of each finding, or one that says that it holds none.

    """
    ident = _text(retro.get("id")) or "a retro with no id"
    fixpoint = "yes" if retro.get("fixpoint") is True else "no"
    subtracted = len(strings(retro.get("subtracted_set")))
    head = f"{ident}  ({NOT_JUDGED}; fixpoint {fixpoint}, {subtracted} subtracted)"
    lines = [head]
    entries = _items(retro.get("retros"))
    for number, entry in enumerate(entries, start=1):
        lines.extend(_entry_lines(number, entry))
    return lines if entries else [*lines, "  no entry that can be read"]


def legacy_text(repo: str, retros: object) -> str:
    """Lay out every wrapper of one queue.

    Returns:
        A line with their count, then each wrapper; the count alone when there is none.

    """
    found = legacy_of(retros)
    lines = [f"{repo}: {len(found)} retros in the {NOT_JUDGED}"]
    for retro in found:
        lines.extend(lines_of(retro))
    return "".join(f"{line}\n" for line in lines)
