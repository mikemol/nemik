# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3206: nemik-check --critical-out gives a hook each repo's ready cards by slack."""

import json
from typing import TYPE_CHECKING

import pytest

from nemik import check, queuefiles
from nemik.adapter import queue_graph
from nemik.cards import Card
from nemik.critical import chain_reading, repo_chain
from nemik.tomlview import table

if TYPE_CHECKING:
    from pathlib import Path

Planted = tuple[str, str, list[str]]  # symbol, status, blocked_on
# a's chain is W3, W4, W5; W2 may slip by one and W1 by two, against the order of their names;
# b's first card waits on a
FLEET: dict[str, list[Planted]] = {
    "a": [
        ("W1", "ready", []),
        ("W2", "ready", []),
        ("W3", "ready", []),
        ("W4", "blocked", ["W3"]),
        ("W5", "blocked", ["W4", "W2"]),
    ],
    "b": [("W1", "blocked", ["a:W5"]), ("W2", "ready", [])],
}
READY = [["a:W3", 0], ["a:W2", 1], ["a:W1", 2]]


def _root(tmp_path: Path, fleet: dict[str, list[Planted]]) -> Path:
    """Write a fleet's queues.

    Returns:
        The fleet root.

    """
    root = tmp_path / "root"
    for repo, planted in fleet.items():
        claude = root / repo / ".claude"
        claude.mkdir(parents=True, exist_ok=True)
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
    return root


def _written(path: Path) -> dict[str, object]:
    """Read the file a run wrote.

    Returns:
        Its document.

    """
    held: object = json.loads(path.read_text(encoding="utf-8"))
    return table(held)


def _run(root: Path, *out: Path) -> int:
    """Run nemik-check over a root, writing the chains to each file.

    Returns:
        Its exit code.

    """
    flags = [word for path in out for word in ("--critical-out", str(path))]
    with pytest.raises(SystemExit) as stopped:
        check.main(["--root", str(root), "--digest", *flags])
    return int(str(stopped.value.code))


def _card(cite: str, state: str, *waits: str) -> Card:
    return Card(cite, state, "", list(waits), [])


def test_the_ready_cards_come_least_slack_first(tmp_path: Path) -> None:
    """Slack 0 is on the chain; the file says which version it is and when the run began."""
    root, out = _root(tmp_path, FLEET), tmp_path / "chains.json"
    _run(root, out)
    doc = _written(out)
    assert sorted(doc) == ["as_of", "cycles", "repos", "version"]
    assert doc["version"] == 1
    assert str(doc["as_of"]).endswith("Z")
    repos = table(doc["repos"])
    a = table(repos["a"])
    assert a["length"] == len(("W3", "W4", "W5"))
    assert a["chain"] == ["a:W3", "a:W4", "a:W5"]
    assert a["ready"] == READY
    assert a["outside"] == []


def test_a_chain_that_begins_with_another_repo_names_its_card(tmp_path: Path) -> None:
    """One step away, open cards only: a finished one holds nothing up."""
    root, out = _root(tmp_path, FLEET), tmp_path / "chains.json"
    _run(root, out)
    assert table(table(_written(out)["repos"])["b"])["outside"] == ["a:W5"]
    # b:W2 is next on the chain, so what it waits for elsewhere is not what holds the chain now
    cards = {
        "a:W1": _card("a:W1", "done"),
        "a:W2": _card("a:W2", "ready"),
        "a:W3": _card("a:W3", "ready"),
        "b:W1": _card("b:W1", "blocked", "a:W1", "a:W2", "c:W9"),
        "b:W2": _card("b:W2", "blocked", "b:W1", "a:W3"),
    }
    assert repo_chain(cards, "b")["outside"] == ["a:W2"]


def test_a_cycle_at_the_head_is_not_told_as_outside() -> None:
    """Its first card waits on a card of its own repo, which `cycles` tells of."""
    cards = {
        "a:W1": _card("a:W1", "blocked", "a:W3"),
        "a:W2": _card("a:W2", "blocked", "a:W3"),
        "a:W3": _card("a:W3", "blocked", "a:W2"),
    }
    found = repo_chain(cards, "a")
    assert found["chain"] == ["a:W2", "a:W3", "a:W1"]
    assert found["outside"] == []


def test_equal_slack_is_ordered_by_rank_then_cite() -> None:
    """So a hook names the same card each time; a card that is not ready is not in the list."""
    # W9 -> W3 is one chain, W1 -> W2 the other: rank 1 is W9 and W1, rank 2 is W3 and W2
    cards = {
        "a:W9": _card("a:W9", "ready"),
        "a:W3": _card("a:W3", "ready", "a:W9"),
        "a:W1": _card("a:W1", "working"),
        "a:W2": _card("a:W2", "ready", "a:W1"),
    }
    found = repo_chain(cards, "a")
    assert found["ready"] == [["a:W9", 0], ["a:W2", 0], ["a:W3", 0]]


def test_a_queue_that_cannot_be_read_says_why(tmp_path: Path) -> None:
    """Its entry is of another shape, so no reader takes it for a repo with nothing ready.

    A repo whose queue was read and is empty has an entry of the usual shape, so one with none is
    not in the fleet.
    """
    root, out = _root(tmp_path, {**FLEET, "c": []}), tmp_path / "chains.json"
    queue = root / "b" / ".claude" / queuefiles.QUEUE
    queue.write_text("not json", encoding="utf-8")
    assert _run(root, out) == 1
    repos = table(_written(out)["repos"])
    assert sorted(repos) == ["a", "b", "c"]
    b = table(repos["b"])
    assert list(b) == ["unreadable"]
    assert "Expecting value" in str(b["unreadable"])
    assert repos["c"] == {"length": 0, "chain": [], "outside": [], "ready": []}


def test_a_cycle_says_whether_the_operator_can_break_it(tmp_path: Path) -> None:
    """The hook must not send a session to work a card that waits on itself."""
    knot: list[Planted] = [("W1", "blocked", ["W2"]), ("W2", "blocked", ["W1"])]
    root, out = _root(tmp_path, {"a": knot}), tmp_path / "chains.json"
    _run(root, out)
    assert _written(out)["cycles"] == [[["a:W1", "a:W2"], False]]


def test_an_unchanged_fleet_gives_the_chains_without_a_survey(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """They are kept with the survey's answer; a kept answer that has none surveys again."""
    root = _root(tmp_path, {"a": FLEET["a"]})
    path = root / "a" / ".claude" / queuefiles.QUEUE
    graph = queue_graph("a", path)
    calls: list[str] = []

    def survey(_root: Path, **_options: object) -> tuple[list[str], int, object]:
        calls.append("survey")
        return ["OK        a"], 0, graph

    cache = tmp_path / "cache"
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(cache))
    monkeypatch.setattr(check, "default_root", lambda: root)
    monkeypatch.setattr(check, "survey_lines", survey)
    first, second = tmp_path / "first.json", tmp_path / "second.json"
    assert _run(root, first) == 0
    assert _run(root, second) == 0
    assert calls == ["survey"]
    read = _written(second)
    del read["as_of"]
    want: object = json.loads(json.dumps(chain_reading(graph)))
    assert read == {"version": 1, **table(want)}
    kept = cache / check.DIGEST_FILE
    old = _written(kept)
    del old["chains"]
    kept.write_text(json.dumps(old), encoding="utf-8")
    assert _run(root, second) == 0
    assert calls == ["survey", "survey"]


def test_a_run_that_crashes_leaves_the_last_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hook then sees an older as_of, never half a file; without the flag none is written."""
    root, out = _root(tmp_path, FLEET), tmp_path / "chains.json"
    _run(root)
    assert not out.exists()
    out.write_text("the last one", encoding="utf-8")

    def broken(_root: Path, **_options: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(check, "survey_lines", broken)
    crashed = 3
    assert _run(root, out) == crashed
    assert out.read_text(encoding="utf-8") == "the last one"
