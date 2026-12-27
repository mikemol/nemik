# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W131: WV:1 vectors -> declared bands; unscored and invalid are visible, never a zero."""

import json
from typing import TYPE_CHECKING

import pytest

from nemik.adapter import NEMIK, queue_graph, waypoint_uri
from nemik.score import Weights, band, load_bands, load_guarantees, tagged_band

if TYPE_CHECKING:
    from pathlib import Path

B = load_bands()
V = "WV:1/R:{R}/E:{E}/C:{C}/I:{I}/A:{A}/X:N/S:{S}/F:K/W:N"


METRICS = {"R": "L", "E": "N", "C": "N", "I": "N", "A": "N", "S": "U"}


def test_weights_are_the_same_key_when_every_number_is_the_same() -> None:
    """nemik:W3209: equality and hash are written out, where dataclass made them before."""
    memo = {Weights(1, 2, 8, 15): "kept"}
    assert memo.get(Weights(1, 2, 8, 15)) == "kept"
    others = [
        Weights(3, 2, 8, 15),
        Weights(1, 3, 8, 15),
        Weights(1, 2, 3, 15),
        Weights(1, 2, 8),
    ]
    assert [w for w in others if w in memo] == []
    # the lookup compares only when the hashes meet, so the comparison is asked for itself too
    assert [w for w in others if w == Weights(1, 2, 8, 15)] == []


def test_each_copy_of_the_bands_sets_its_part_and_leaves_the_rest() -> None:
    """The bands handed in are not changed, and a copy keeps what an earlier copy had set."""
    before = load_bands()
    chain = (("a:W1", ("a:W2",)),)
    watched = B.watching(frozenset({"file:x"}))
    chained = watched.chained(chain)
    tagged = chained.tagged((("high", "t"),), ("high",))
    assert (tagged.behind, tagged.chain) == (frozenset({"file:x"}), chain)
    assert (tagged.tags, tagged.gate) == ((("high", "t"),), ("high",))
    assert (chained.tags, chained.gate) == (B.tags, B.gate)
    assert (tagged.order, tagged.rules) == (B.order, B.rules)
    assert (tagged.unscored, tagged.unmatched) == (B.unscored, B.unmatched)
    assert before == B
    unlike = [B.watching(frozenset({"file:x"})), B.chained(chain), B.tagged((), ())]
    assert [bands for bands in unlike if bands == B] == []


def vec(**given: str) -> str:
    """Build a WV:1 vector string from the given metric values, by lower-case letter.

    Returns:
        The vector, each metric not given at its default.

    """
    return V.format(**{**METRICS, **{k.upper(): v for k, v in given.items()}})


def test_a_card_tagged_velocity_is_in_the_band_above_critical() -> None:
    """nemik:W1077: the owner's tag puts the card first, whatever its vector says."""
    assert B.order[:2] == ("gate-repair", "velocity")
    assert B.rank("velocity") < B.rank("critical")
    assert tagged_band("normal", "unscored", {"velocity", "docs"}) == (
        "velocity",
        "touches velocity",
    )
    assert tagged_band("high", "S:C", {"docs"}) == ("high", "S:C")


def test_the_floor_names_critical_so_a_ready_velocity_card_is_not_skipped() -> None:
    """The guarantee holds at critical and above, which includes velocity, the band above it."""
    assert load_guarantees(bands=B).floor == "critical"


@pytest.mark.parametrize(
    ("v", "want"),
    [
        # luthen's W137 calibration: crossing a boundary from the host is critical only with some
        # impact; with every impact N it is a boundary crossing and lands in high.
        (vec(r="H", s="C", i="L"), "critical"),
        (vec(r="H", s="C", c="L"), "critical"),
        (vec(r="H", s="C", a="L"), "critical"),
        (vec(r="H", s="C"), "high"),
        (vec(e="Y", c="H"), "critical"),
        # Cluster reach floods high unless something is at stake; host reach with availability at
        # risk is high, and bare host or cluster reach is elevated.
        (vec(r="C", i="L"), "high"),
        (vec(r="C", a="L"), "high"),
        (vec(r="C"), "elevated"),
        (vec(r="H", a="H"), "high"),
        (vec(r="H"), "elevated"),
        (vec(s="C"), "high"),
        (vec(r="T"), "elevated"),
        (vec(), "low"),
        (vec(c="L"), "normal"),  # local, some impact: no rule -> unmatched
    ],
)
def test_band_table(v: str, want: str) -> None:
    """Band table."""
    assert band(v, B)[0] == want


def test_unscored_and_invalid_take_the_declared_default_and_say_why() -> None:
    """Unscored and invalid take the declared default and say why."""
    assert band(None, B) == (B.unscored, "unscored")
    b, why = band("WV:1/R:H", B)
    assert b == B.unscored
    assert why.startswith("invalid:")


def test_table_refuses_a_default_outside_its_order() -> None:
    """Table refuses a default outside its order."""
    with pytest.raises(ValueError, match="not in order"):
        load_bands('order = ["a"]\nunscored = "b"\nunmatched = "a"\n')


def test_adapter_carries_the_vector_as_written(tmp_path: Path) -> None:
    """Adapter carries the vector as written."""
    q = tmp_path / "q.json"
    payload: dict[str, object] = {
        "version": 1,
        "project_root": "/x",
        "counter": 1,
        "residue": [],
        "waypoints": [
            {
                "symbol": "W1",
                "title": "t",
                "status": "ready",
                "vector": vec(r="H", s="C"),
                "vector_source": "agent",
            }
        ],
    }
    q.write_text(json.dumps(payload))
    g = queue_graph("r", q)
    n = waypoint_uri("r", "W1")
    assert str(g.value(n, NEMIK.vector)) == vec(r="H", s="C")
    assert str(g.value(n, NEMIK.vectorSource)) == "agent"
