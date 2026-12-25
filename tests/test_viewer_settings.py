# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W471: viewer settings (follow focus, single-key shortcuts), remembered per viewer."""

from contextlib import contextmanager
from typing import TYPE_CHECKING

import webpage
from playwright.sync_api import Page, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Generator

STATE = """() => ({
  follow: document.getElementById('followFocus').checked,
  keys: document.getElementById('shortcuts').checked,
})"""

# focus the second card row and report which card it is
FOCUS_SECOND = """() => {
  document.getElementById('sec-cards').open = true;
  const rows = [...document.querySelectorAll('#cardlist button[data-card]')];
  rows[1].focus();
  return rows[1].dataset.card;
}"""
SELECTED = "() => selectedId"


@contextmanager
def _viewer() -> Generator[Page]:
    """Open the served fixture fleet in a watched page; skips without a browser.

    Yields:
        The page, ready, with the Settings section open.

    """
    with webpage.served() as url, sync_playwright() as p:
        # nemik:W846: launched_page names the requests that failed if the page breaks on load
        browser, page = webpage.launched_page(p, url)
        try:
            page.click("#sec-settings > summary")
            yield page
        finally:
            browser.close()


def test_the_defaults_follow_nothing_and_keep_the_shortcuts() -> None:
    """Selection does not follow focus until asked; single-key shortcuts start on."""
    with _viewer() as page:
        state: object = page.evaluate(STATE)
    assert state == {"follow": False, "keys": True}


def test_a_changed_setting_is_remembered_across_a_reload() -> None:
    """Both boxes come back as the viewer left them."""
    with _viewer() as page:
        page.check("#followFocus")
        page.uncheck("#shortcuts")
        page.reload()
        webpage.until(page, webpage.CY_READY)
        state: object = page.evaluate(STATE)
    assert state == {"follow": True, "keys": False}


HEADER = """() => ['treemap', 'bySalience'].map(
  id => document.getElementById(id).checked)"""
COUNT_DRAWS = """() => {
  const real = draw;
  window.drawn = 0;
  draw = () => { drawn += 1; real(); };
}"""


def test_the_header_boxes_start_off_and_are_remembered_across_a_reload() -> None:
    """The treemap and the salience order are kept by the same table as the settings."""
    with _viewer() as page:
        first: object = page.evaluate(HEADER)
        page.check("#bySalience")
        page.reload()
        webpage.until(page, webpage.CY_READY)
        one: object = page.evaluate(HEADER)
        page.uncheck("#bySalience")
        page.check("#treemap")
        page.reload()
        webpage.until(page, webpage.CY_READY)
        other: object = page.evaluate(HEADER)
    assert (first, one, other) == ([False, False], [False, True], [True, False])


def test_a_header_box_draws_the_graph_anew_and_a_setting_does_not() -> None:
    """Each header box changes the layout, so its change draws once; a setting changes none."""
    with _viewer() as page:
        page.evaluate(COUNT_DRAWS)
        page.check("#followFocus")
        page.uncheck("#shortcuts")
        settings: object = page.evaluate("() => drawn")
        page.check("#bySalience")
        page.check("#treemap")
        header: object = page.evaluate("() => drawn")
    assert (settings, header) == (0, 2)


def test_following_focus_selects_the_focused_card() -> None:
    """With the setting on, focusing a card row selects that card."""
    with _viewer() as page:
        page.check("#followFocus")
        row: object = page.evaluate(FOCUS_SECOND)
        selected: object = page.evaluate(SELECTED)
    assert selected == row


def test_without_following_focus_the_selection_stays_put() -> None:
    """With the setting off, focusing a row leaves the selection where it was."""
    with _viewer() as page:
        row: object = page.evaluate(FOCUS_SECOND)
        selected: object = page.evaluate(SELECTED)
    assert selected != row
