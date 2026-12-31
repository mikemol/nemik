# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3381: a survey gives the graph it judged, and merges each queue into it once."""

import json
from typing import TYPE_CHECKING

import pytest
from rdflib import Graph

from nemik import check, queuefiles
from nemik.adapter import NEMIK
from nemik.critical import chain_reading
from nemik.tomlview import table

if TYPE_CHECKING:
    from pathlib import Path

QUEUES: dict[str, list[tuple[str, str, list[str]]]] = {
    "a": [("W1", "done", []), ("W2", "blocked", ["W1"]), ("W3", "blocked", ["b:W1"])],
    "b": [("W1", "blocked", ["W2"]), ("W2", "ready", [])],
}


def _root(tmp_path: Path) -> Path:
    """Write two queues that can be read and a third that cannot.

    Returns:
        The fleet root.

    """
    top = tmp_path / "root"
    for repo, planted in QUEUES.items():
        claude = top / repo / ".claude"
        claude.mkdir(parents=True)
        waypoints = [
            {
                "symbol": symbol,
                "title": symbol,
                "status": status,
                "blocked_on": waits,
                "blocked_kind": "agent" if waits else None,
            }
            for symbol, status, waits in planted
        ]
        doc = {"counter": len(planted), "waypoints": waypoints, "residue": []}
        (claude / queuefiles.QUEUE).write_text(json.dumps(doc), encoding="utf-8")
        (claude / queuefiles.LEDGER).write_text("", encoding="utf-8")
    torn = top / "c" / ".claude"
    torn.mkdir(parents=True)
    (torn / queuefiles.QUEUE).write_text("not json", encoding="utf-8")
    return top


def _derived(graph: Graph) -> int:
    """Count the cards that a survey found to have only landed blockers.

    Returns:
        The count; none in a graph that no survey annotated.

    """
    return sum(1 for _ in graph.triples((None, NEMIK.allBlockersLanded, None)))


def test_the_graph_judged_gives_the_chains_of_a_plain_merge(tmp_path: Path) -> None:
    """What the survey derives changes no chain, and the queue it could not read is named."""
    root = _root(tmp_path)
    _, failed, judged = check.survey_lines(root, digest=False)
    plain = check.judged_fleet(root, "").plain()
    assert _derived(judged) == 1
    assert _derived(plain) == 0
    chains = chain_reading(judged)
    assert chains == chain_reading(plain)
    repos = table(chains["repos"])
    assert sorted(repos) == ["a", "b", "c"]
    assert sorted(table(repos["c"])) == ["unreadable"]
    assert failed >= 1


def test_each_queue_is_merged_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second merge was 4 to 5 CPU-seconds of each run on the real fleet."""
    root = _root(tmp_path)
    merges: list[int] = []
    real = Graph.__iadd__

    def counted(self: Graph, other: Graph) -> Graph:
        merges.append(len(other))
        return real(self, other)

    monkeypatch.setattr(Graph, "__iadd__", counted)
    check.survey_lines(root, digest=True)
    assert len(merges) == len(QUEUES)


def test_a_dump_holds_the_queues_and_nothing_derived(tmp_path: Path) -> None:
    """A reader of the file gets the cards as their queues say them, as before."""
    root, out = _root(tmp_path), tmp_path / "fleet.ttl"
    with pytest.raises(SystemExit):
        check.main(["--root", str(root), "--dump", str(out)])
    dumped = Graph().parse(out, format="turtle")
    assert _derived(dumped) == 0
    assert set(dumped) == set(check.judged_fleet(root, "").plain())
