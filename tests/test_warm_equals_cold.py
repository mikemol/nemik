# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W625: after any single-queue edit a warm survey equals a cold one.

The incremental SHACL cache re-judges a bounded neighbourhood of what changed
(nemik.shaclinc.HOPS). A shape that reads further than that would serve a stale verdict silently,
so this runs a fixed sequence of edits (a card closed, reopened, dropped, or given an edge) and
holds each warm result to a cold full run of an identical copy of the tree. A deeper shape fails
here. The sequence is a table of numbers taken modulo the queue's size, so it is the same every run.
"""

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from mikemol.procrun.proc import capture

from nemik import cachestore
from nemik.check import survey

FLEET = Path(__file__).parent / "fixtures" / "fleet"
KINDS = ["close", "reopen", "drop", "edge"]
# (queue, card, kind, target card for an edge), each taken modulo what the tree holds
TABLE = [(3, 7, 0, 2), (11, 1, 3, 5), (6, 4, 2, 0), (14, 9, 1, 8), (2, 13, 3, 1)]

Queue = dict[str, list[dict[str, object]]]


def _verdicts(root: Path) -> list[tuple[str, str, str, str]]:
    """Collect every finding a survey of the root reports.

    Args:
        root: The fleet root.

    Returns:
        (repo, severity, symbol, message) rows, sorted.

    """
    return sorted(
        (repo, sev, sym, msg)
        for repo, _, found in survey(root)
        for sev, sym, msg in found
    )


def _edit(fleet: Path, row: tuple[int, int, int, int]) -> str:
    """Apply one edit from the table to one repo's queue.

    Args:
        fleet: The copied fleet root.
        row: (queue, card, kind, target), each taken modulo what exists.

    Returns:
        What was done, for the failure message.

    """
    found = fleet.glob("*/paths-forward.json")
    queues = sorted(p for p in found if p.parent.name[0] != ".")
    path = queues[row[0] % len(queues)]
    state: Queue = json.loads(path.read_text(encoding="utf-8"))
    cards = state["waypoints"]
    card = cards[row[1] % len(cards)]
    kind = KINDS[row[2] % len(KINDS)]
    if kind == "close":
        card["status"] = "done"
    elif kind == "reopen":
        card["status"] = "ready"
    elif kind == "drop" and len(cards) > 1:
        cards.remove(card)
    else:
        card["enables"] = [str(cards[row[3] % len(cards)]["symbol"])]
    path.write_text(json.dumps(state), encoding="utf-8")
    return f"{kind} {card['symbol']} in {path.parent.name}"


def test_a_warm_survey_equals_a_cold_one_after_each_edit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Five edits in a row: the warm result must match a cold twin every time.

    nemik:W3286: only the fleet root is warned of a pace that cannot be judged, and its twin is no
    fleet root. So the pace file is the test's, with no row: luthen's live one, if it was missing
    or held one unknown row, made the two differ.
    """
    fleet = tmp_path / "fleet"
    shutil.copytree(FLEET, fleet)
    pace = '{"as_of": "2026-10-24T19:00:00Z", "window": "10", "rows": [\n]}\n'
    (tmp_path / "ratchet-pace.json").write_text(pace, encoding="utf-8")
    for reader in ("check", "pacecli"):
        monkeypatch.setattr(f"nemik.{reader}.EXPORT_TREE", tmp_path)
    monkeypatch.setenv("NEMIK_ROOT", str(fleet))
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "cache"))
    cachestore.RESTORED[0] = False
    _verdicts(fleet)
    for step, row in enumerate(TABLE):
        done = _edit(fleet, row)
        warm = _verdicts(fleet)
        twin = tmp_path / f"twin{step}"
        shutil.copytree(fleet, twin)
        assert warm == _verdicts(twin), f"stale after: {done}"


# nemik:W2082: what a fresh interpreter does with a cache file that another process saved. Each arm
# says its own condition, measured in it: how many SHACL runs it holds before it surveys, and
# whether the survey took a cache of the user's. So an arm that is not what its name says fails.
CHILD = """
import json, sys
from pathlib import Path
from nemik import cachestore, shaclinc
from nemik.check import survey
root, saved = Path(sys.argv[1]), sys.argv[2]
loaded = cachestore.load(Path(saved)) if saved else False
held = len(shaclinc.export_cache())
rows = sorted([repo, *row] for repo, _, found in survey(root) for row in found)
print(json.dumps([[loaded, held > 0, cachestore.RESTORED[0]], rows]))
"""


def _child(root: Path, saved: str, own: Path, seed: str) -> list[object]:
    """Survey a tree in a fresh interpreter that shares nothing with another but the tree.

    Args:
        root: The tree.
        saved: The directory of the cache file to load first, or "" for a cold start.
        own: Its cache directory of the user's, new and empty, so the survey restores nothing.
        seed: Its hash seed. Two interpreters order a set of strings by theirs, and a cache that
            kept such an order would differ between them.

    Returns:
        [whether the file loaded, whether it holds runs, whether the user's cache was restored]
        and the findings, sorted.

    """
    own.mkdir()
    env = dict(
        os.environ,
        NEMIK_ROOT=str(root),
        NEMIK_CACHE_DIR=str(own),
        PYTHONHASHSEED=seed,
        PYTHONPATH=os.pathsep.join(sys.path),
    )
    done = capture([sys.executable, "-c", CHILD, str(root), saved], env=env)
    assert done.returncode == 0, done.stderr
    said: list[object] = json.loads(done.stdout.splitlines()[-1])
    return said


def test_a_cache_saved_by_one_process_gives_another_the_cold_answer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """nemik:W2082: save here, edit the fleet, and let two fresh interpreters survey it.

    Every reader of nemik starts so. It does not say that the warm one is faster: that it holds
    runs is measured, and no time is (nemik:W2764).
    """
    fleet = tmp_path / "fleet"
    shutil.copytree(FLEET, fleet)
    monkeypatch.setenv("NEMIK_ROOT", str(fleet))
    monkeypatch.setenv("NEMIK_CACHE_DIR", str(tmp_path / "parent"))
    cachestore.RESTORED[0] = False
    _verdicts(fleet)
    saved = tmp_path / "saved"
    assert cachestore.save(saved) > 0
    for row in TABLE:
        _edit(fleet, row)
    warm = _child(fleet, str(saved), tmp_path / "warm", "1")
    cold = _child(fleet, "", tmp_path / "cold", "2")
    assert (warm[0], cold[0]) == ([True, True, False], [False, False, False])
    assert warm[1] == cold[1]
    assert warm[1], "a fleet with no finding compares nothing"
