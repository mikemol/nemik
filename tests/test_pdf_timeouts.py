# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik.pdf takes the page's two wall-clock deadlines off before it navigates (nemik:W2672)."""

from typing import cast

import pytest
from playwright.sync_api import Browser, Page

from nemik import pdf

NO_DEADLINE = 0
NAVIGATION_STOPPED = "the fake page stops at its first navigation"
DEADLINES = [f"action {NO_DEADLINE}", f"navigation {NO_DEADLINE}"]


class FakePage:
    """A page that records the calls the render path makes on it, in order."""

    def __init__(self) -> None:
        """Start with no calls."""
        self.calls: list[str] = []

    def set_default_timeout(self, timeout: float) -> None:
        """Record the action deadline."""
        self.calls.append(f"action {timeout}")

    def set_default_navigation_timeout(self, timeout: float) -> None:
        """Record the navigation deadline."""
        self.calls.append(f"navigation {timeout}")

    def on(self, event: str, _handler: object) -> None:
        """Record a listener, by its event only."""
        self.calls.append(f"on {event}")

    def add_init_script(self, script: str) -> None:
        """Record an init script, by its length only."""
        self.calls.append(f"init {len(script) > 0}")

    def goto(self, url: str) -> None:
        """Record the navigation and stop the load there.

        Raises:
            RuntimeError: always, so the test needs no browser.

        """
        self.calls.append(f"goto {url}")
        raise RuntimeError(NAVIGATION_STOPPED)


class FakeBrowser:
    """A browser that opens a new fake page on every call and keeps each."""

    def __init__(self) -> None:
        """Start with no pages opened."""
        self.pages: list[FakePage] = []

    def new_page(self, **_options: object) -> FakePage:
        """Open a fresh page.

        Returns:
            The page, also kept in `pages`.

        """
        page = FakePage()
        self.pages.append(page)
        return page


def test_unbounded_sets_both_deadlines_to_zero() -> None:
    """Both of Playwright's deadlines are set to the int zero, which is no deadline."""
    page = FakePage()
    pdf.unbounded(cast("Page", page))
    assert page.calls == DEADLINES


def test_loaded_page_sets_deadlines_before_it_navigates() -> None:
    """The deadlines go on the page the browser opened, before its first navigation."""
    browser = FakeBrowser()
    with pytest.raises(RuntimeError, match=NAVIGATION_STOPPED):
        pdf.loaded_page(cast("Browser", browser), "http://page.invalid/")
    assert len(browser.pages) == 1
    calls = browser.pages[0].calls
    assert calls[: len(DEADLINES)] == DEADLINES
    assert any(call.startswith("goto") for call in calls[len(DEADLINES) :])
