# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W275: a waiting waypoint's cited letter files reach nemik-inbound, not the served graph."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from rdflib import RDF, Graph, Literal

from nemik.adapter import (
    NEMIK,
    OSLC_CM,
    STATE,
    queue_graph,
    waypoint_uri,
    workstream_uri,
)
from nemik.blocks import inbound
from nemik.blocks_cli import main

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_the_adapter_reads_letter_paths_from_evidence_and_the_next_step(
    tmp_path: Path,
) -> None:
    """The adapter reads letter paths from evidence and the next step."""
    path = tmp_path / "q.json"
    waypoint = {
        "symbol": "W1",
        "title": "t",
        "status": "ready",
        "evidence": "2026-10-10: Letter: nemik/inbox/2026-10-09-a-letter.md items 1-2; also "
        ".claude/letters/W1-note.md and a bare inbox word",
        "next_bounded_step": "read life/inbox/2026-10-09-x.md then act",
    }
    payload2: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 1,
        "residue": [],
        "waypoints": [waypoint],
    }
    path.write_text(json.dumps(payload2))
    g = queue_graph("a", path)
    found = {str(o) for o in g.objects(waypoint_uri("a", "W1"), NEMIK.letter)}
    assert found == {
        "nemik/inbox/2026-10-09-a-letter.md",
        ".claude/letters/W1-note.md",
        "life/inbox/2026-10-09-x.md",
    }


def test_the_adapter_reads_mtools_attachments_as_cited_letters(tmp_path: Path) -> None:
    """The adapter reads mtools attachments as cited letters."""
    # nemik:W276: mtools' `--attach PATH` stores {path, sha256}; the path is the citation.
    path = tmp_path / "q.json"
    waypoint = {
        "symbol": "W1",
        "title": "t",
        "status": "ready",
        "attachments": [{"path": ".claude/letters/W1-ask.md", "sha256": "a" * 64}],
    }
    payload: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 1,
        "residue": [],
        "waypoints": [waypoint],
    }
    path.write_text(json.dumps(payload))
    g = queue_graph("a", path)
    found = {str(o) for o in g.objects(waypoint_uri("a", "W1"), NEMIK.letter)}
    assert found == {".claude/letters/W1-ask.md"}


def _waiting_on_b() -> Graph:
    """Two cards of a wait on b: W9 cites two letters, the later one first, and W10 none.

    Returns:
        The graph of the two.

    """
    g = Graph()
    g.add((workstream_uri("b"), RDF.type, NEMIK.Workstream))
    waiter = waypoint_uri("a", "W9")
    g.add((waiter, OSLC_CM.state, STATE["blocked"]))
    g.add((waiter, NEMIK.waitsFor, workstream_uri("b")))
    g.add((waiter, NEMIK.letter, Literal("b/inbox/2026-10-10-ask.md")))
    g.add((waiter, NEMIK.letter, Literal("b/inbox/2026-10-09-ask.md")))
    silent = waypoint_uri("a", "W10")
    g.add((silent, OSLC_CM.state, STATE["blocked"]))
    g.add((silent, NEMIK.waitsFor, workstream_uri("b")))
    return g


def test_the_json_adds_the_letters_and_the_published_rows_hold_none(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """nemik-inbound --json writes each published row and, after its fields, its letters."""
    g = _waiting_on_b()
    plain = [row.fields() for row in inbound(g)]
    assert [row["blocked"] for row in plain] == ["a:W10", "a:W9"]
    assert all("letters" not in row for row in plain)
    two = ["b/inbox/2026-10-09-ask.md", "b/inbox/2026-10-10-ask.md"]
    for row, letters in zip(plain, ([], two), strict=True):
        row["letters"] = letters
    main(["--json"], g)
    assert capsys.readouterr().out == json.dumps(plain, indent=2) + "\n"


def test_the_text_names_the_letters_only_where_there_are_some(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The row that cites letters ends with them, in order; the other names none."""
    main([], _waiting_on_b())
    silent, waiter = capsys.readouterr().out.splitlines()
    assert "a:W10" in silent
    assert "letter" not in silent
    assert waiter.endswith(
        "[letter: b/inbox/2026-10-09-ask.md, b/inbox/2026-10-10-ask.md]"
    )
