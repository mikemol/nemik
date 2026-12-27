# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3203: goal.html shows a goal, its findings, and what supports each by repo and state."""

import threading
from contextlib import contextmanager
from typing import TYPE_CHECKING

import webpage
from playwright.sync_api import sync_playwright
from queue_cases import make_card, write_queue

from nemik.serve import Model, PageServer, build_static, handler

if TYPE_CHECKING:
    from collections.abc import Generator
    from pathlib import Path

DRAWN = "() => document.querySelectorAll('.finding-box').length > 0"
LISTED = "() => document.querySelectorAll('#tree li').length > 0"
# each finding's box: its card, then each card in the order shown, with its state
BOXES = """() => [...document.querySelectorAll('.finding-box')].map(box =>
  [...box.querySelectorAll('h3, li')].map(row => row.querySelector('a').textContent
    + ' ' + row.querySelector('.state').textContent).join(', '))"""
REPOS = """() => [...document.querySelectorAll('.finding-box .byrepo h4')].map(h =>
  h.childNodes[0].textContent + ': ' + h.childNodes[1].textContent)"""
LINKS = """() => [...document.querySelectorAll('#tree a')].map(a =>
  a.getAttribute('href'))"""
STAT = "() => [document.getElementById('stat').textContent]"
WITHHELD = """{"version": 1, "as_of": "x", "items": [
  {"ref": "beta:W1", "field": "title", "rule": "r"}]}"""


def _fleet(root: Path) -> Path:
    """Write two queues: alpha's goal W1 with findings W2 and W3, which cards of both support.

    beta:W2 is done, so W2 no longer names it as a blocker and only beta's own edge is left.

    Returns:
        The fleet root.

    """
    queues = {
        "alpha": [
            make_card("W1", "blocked", ["W2", "W3"], []),
            make_card("W2", "blocked", ["beta:W1", "W4"], []),
            make_card("W3", "blocked", ["beta:W1"], []),
            make_card("W4", "ready", [], ["W2"]),
        ],
        "beta": [
            make_card("W1", "working", [], ["alpha:W2", "alpha:W3"]),
            make_card("W2", "done", [], ["alpha:W2"]),
        ],
    }
    for repo, cards in queues.items():
        (root / repo / ".claude").mkdir(parents=True)
        write_queue(root / repo / ".claude" / "paths-forward.json", repo, cards)
    return root


@contextmanager
def _served(root: Path) -> Generator[str]:
    """Serve a fleet from this process, on a port the server picks.

    Yields:
        The server's address.

    """
    httpd = PageServer(("127.0.0.1", 0), handler(Model(root)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    finally:
        httpd.shutdown()


def test_the_page_puts_each_supporter_under_its_finding_and_links_it(
    tmp_path: Path,
) -> None:
    """Every repo's cards, open ones first; a card that supports two findings is under both."""
    with _served(_fleet(tmp_path)) as url, sync_playwright() as p:
        browser, page = webpage.launched_page(p, f"{url}goal.html#alpha:W1", DRAWN)
        boxes = webpage.evaluate_strs(page, BOXES)
        repos = webpage.evaluate_strs(page, REPOS)
        links = webpage.evaluate_strs(page, LINKS)
        stat = webpage.evaluate_strs(page, STAT)
        browser.close()
    assert boxes == [
        "alpha:W2 blocked, alpha:W4 ready, beta:W1 working, beta:W2 done",
        "alpha:W3 blocked, beta:W1 working",
    ]
    assert repos == ["alpha: 0 of 1 done", "beta: 1 of 2 done", "beta: 0 of 1 done"]
    # beta:W1 is one card of the goal, though it is shown twice
    assert stat == ["findings: 0 of 2 done; supporting cards: 1 of 3 done"]
    assert "./#/beta/W2" in links


def test_a_repo_alone_lists_its_goals(tmp_path: Path) -> None:
    """The Goals panel links here; each goal opens its own tree."""
    with _served(_fleet(tmp_path)) as url, sync_playwright() as p:
        browser, page = webpage.launched_page(p, f"{url}goal.html#alpha", LISTED)
        links = webpage.evaluate_strs(page, LINKS)
        browser.close()
    assert links == ["#alpha:W1"]


def test_a_withheld_card_is_on_no_level_of_the_published_document(
    tmp_path: Path,
) -> None:
    """Neither its cite nor its title is published.

    MUTANT: read from the graph with the withheld cards still in it, it is there twice.
    """
    root = _fleet(tmp_path / "fleet")
    withheld = tmp_path / "withheld.json"
    withheld.write_text(WITHHELD, encoding="utf-8")
    build_static(root, tmp_path / "out", withheld)
    text = (tmp_path / "out" / "supports" / "alpha.json").read_text(encoding="utf-8")
    assert "beta:W2" in text
    assert "beta:W1" not in text
