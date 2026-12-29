# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2440: host-root board rows become read-only nodes and waits edges of a host lane."""

from __future__ import annotations

import os
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
import webpage
from playwright.sync_api import Error, sync_playwright

from nemik.adapter import resource_uri

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import Page

SCRIPT = Path(str(files("nemik.web"))) / "hostlane.js"
REPO = "luthen-observability"
# the IRI prefix every resource of a repo shares, read from the adapter and not typed here
PREFIX = str(resource_uri(REPO, "x")).removesuffix(f"{REPO}/x")
ADDRESSES = [
    "W12",
    'module.a.b_c.d["k"][0]',
    "a b/c",
    "it's (a) star* bang!",
    "tilde~dot.dash-under_",
    "café",
]
ROWS: list[dict[str, object]] = [
    {
        "id": "root.a",
        "state": "blocked",
        "waitsFor": ["root.b", "root.gone"],
        "gate": "g1",
        "reading": "waits on b",
        "as_of": "2026-11-29T10:00:00Z",
        "stale": False,
    },
    {
        "id": "root.b",
        "state": "ready",
        "waitsFor": [],
        "gate": "",
        "reading": "",
        "as_of": "2026-11-29T10:00:00Z",
        "stale": True,
    },
    {"id": "root.c", "state": "tainted", "waitsFor": [], "as_of": ""},
]
LANE = "([rows, repo, base]) => hostLane(rows, repo, base)"
IDENT = "([base, repo, address]) => resourceId(base, repo, address)"

Lane = dict[str, list[dict[str, object]]]


@pytest.fixture()
def page() -> Iterator[Page]:
    """Open a blank browser page with hostlane.js loaded and nothing else.

    Yields:
        The page.

    """
    exe = os.environ.get("NEMIK_CHROMIUM")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                executable_path=str(Path(exe).absolute()) if exe else None
            )
        except Error as error:
            pytest.skip(f"chromium unavailable: {error}")
        opened = browser.new_page()
        webpage.watch(opened)
        opened.set_content("<html><body></body></html>")
        opened.add_script_tag(content=SCRIPT.read_text(encoding="utf-8"))
        yield opened
        browser.close()


def _lane(page: Page) -> Lane:
    """Map ROWS in the page.

    Returns:
        The nodes and edges hostLane gives.

    """
    return cast("Lane", webpage.evaluate_value(page, LANE, [ROWS, REPO, PREFIX]))


@pytest.mark.parametrize("address", ADDRESSES)
def test_a_node_id_is_the_iri_the_adapter_gives_the_address(
    page: Page, address: str
) -> None:
    """Brackets, quotes, spaces, slashes, the five marks and a non-ASCII letter all agree."""
    got = webpage.evaluate_value(page, IDENT, [PREFIX, REPO, address])
    assert got == str(resource_uri(REPO, address))


def test_each_row_is_a_read_only_node_with_no_rank_weight(page: Page) -> None:
    """One node per row, in order, marked for the host lane and carrying no weight."""
    nodes = _lane(page)["nodes"]
    assert [node["symbol"] for node in nodes] == ["root.a", "root.b", "root.c"]
    assert [node["id"] for node in nodes] == [
        str(resource_uri(REPO, name)) for name in ("root.a", "root.b", "root.c")
    ]
    for node in nodes:
        assert (node["lane"], node["readonly"], node["repo"]) == ("host", True, REPO)
        assert "weight" not in node


def test_a_known_state_is_kept_and_another_is_unknown_with_its_word(page: Page) -> None:
    """The board's three states pass through; any other is unknown, its own word kept beside it."""
    nodes = _lane(page)["nodes"]
    assert [node["state"] for node in nodes] == ["blocked", "ready", "unknown"]
    assert nodes[2]["host_state"] == "tainted"
    assert [node["stale"] for node in nodes] == [False, True, False]


def test_a_wait_on_a_row_is_an_edge_and_one_on_no_row_is_listed(page: Page) -> None:
    """An edge needs both ends: the wait on a missing address is kept on the node instead."""
    lane = _lane(page)
    assert lane["edges"] == [
        {
            "source": str(resource_uri(REPO, "root.a")),
            "target": str(resource_uri(REPO, "root.b")),
            "kind": "waits",
        }
    ]
    assert lane["nodes"][0]["waits_outside"] == ["root.gone"]
    assert lane["nodes"][1]["waits_outside"] == []


def test_no_rows_is_an_empty_lane(page: Page) -> None:
    """An empty board maps to no node and no edge."""
    empty: list[dict[str, object]] = []
    got = webpage.evaluate_value(page, LANE, [empty, REPO, PREFIX])
    assert got == {"nodes": [], "edges": []}
