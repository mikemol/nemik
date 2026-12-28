# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W715: a test that waits on a page with no clock still ends when the page breaks."""

import os
from pathlib import Path
from typing import TYPE_CHECKING, cast
from urllib.parse import quote

import pytest
import webpage
from playwright.sync_api import Browser, Page, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError

if TYPE_CHECKING:
    from collections.abc import Callable

BREAKS = "<script>setTimeout(() => { throw new Error('boom'); }, 200);</script>"
READIES = "<script>setTimeout(() => { window.ready = true; }, 200);</script>"
READY = "() => window.ready === true"


def _serve(html: str, *, expecting: bool = False, watched: bool = True) -> str | None:
    """Open a page on `html` and wait on it with no clock; skips without a browser.

    Args:
        html: The page's markup.
        expecting: Whether to use the form that returns the page's error instead of raising.
        watched: Whether to install the error record before the page loads.

    Returns:
        The page's error message when `expecting`, else None.

    """
    exe = os.environ.get("NEMIK_CHROMIUM")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                executable_path=str(Path(exe).absolute()) if exe else None
            )
        except PlaywrightError as e:
            pytest.skip(f"chromium unavailable: {e}")
        page = browser.new_page()
        if watched:
            webpage.watch(page)
        page.goto("data:text/html," + quote(html))
        if expecting:
            found = webpage.until_expecting(page, READY)
        else:
            webpage.until(page, READY)
            found = None
        browser.close()
        return found


def test_a_page_that_throws_ends_the_wait_with_its_message() -> None:
    """The wait never sees its predicate hold, and fails with the page's own error."""
    with pytest.raises(webpage.PageBrokenError, match="boom"):
        _serve(BREAKS)


def test_a_page_that_raises_its_event_ends_the_wait_quietly() -> None:
    """A page that becomes ready returns without an error."""
    _serve(READIES)


def test_a_page_that_throws_on_purpose_hands_the_message_back() -> None:
    """The expecting form returns the page's error and leaves the verdict to the test."""
    found = _serve(BREAKS, expecting=True)
    assert found is not None
    assert "boom" in found


def test_a_script_that_did_not_load_is_named_when_the_page_breaks() -> None:
    """W846: the first script is lost, the second uses it; the error names the lost asset."""
    lost = (
        '<script src="http://127.0.0.1:1/lost.js"></script><script>usesLost();</script>'
    )
    why = r"usesLost.*lost\.js.*and why: .*lost\.js \(net::ERR_[A-Z_]+\)"
    with pytest.raises(webpage.PageBrokenError, match=why):
        _serve(lost)


def test_a_broken_page_under_served_says_whether_the_server_still_ran() -> None:
    """W846: the page broke while nemik-serve served it, so the error reports the server's state."""

    def break_under_served() -> None:
        with webpage.served():
            message = "boom"
            raise webpage.PageBrokenError(message)

    with pytest.raises(webpage.PageBrokenError, match=r"boom; nemik-serve alive: True"):
        break_under_served()


def test_a_failed_request_names_the_network_error_text() -> None:
    """W846: launched_page says why a request failed (the network error), not only which one."""
    lost = (
        '<script src="http://127.0.0.1:1/lost.js"></script><script>usesLost();</script>'
    )
    named = r"failed http://127\.0\.0\.1:1/lost\.js \(net::ERR_[A-Z_]+\)"
    with sync_playwright() as p, pytest.raises(webpage.PageBrokenError, match=named):
        webpage.launched_page(p, "data:text/html," + quote(lost))


def test_a_load_lost_to_a_network_change_fails_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """nemik:W3225: one lost load ends the test with Chromium's reason; no fresh page is opened."""
    real = webpage.first_load
    calls: list[str] = []

    def lossy(
        browser: Browser, url: str, wait: str, viewport: tuple[int, int]
    ) -> tuple[Page, list[str], webpage.PageBrokenError | None]:
        page, _, _ = real(browser, url, wait, viewport)
        calls.append(url)
        lost = f"failed {url} (net::ERR_NETWORK_CHANGED)"
        return page, [lost], webpage.PageBrokenError("a script was lost")

    monkeypatch.setattr(webpage, "first_load", lossy)
    url = "data:text/html," + quote(READIES)
    named = r"a script was lost; .*net::ERR_NETWORK_CHANGED"
    with sync_playwright() as p, pytest.raises(webpage.PageBrokenError, match=named):
        webpage.launched_page(p, url, wait=READY)
    assert calls == [url]


def test_a_script_lost_once_fails_the_wait_and_is_named() -> None:
    """nemik:W3225: a second request would succeed, and none is made: the loss is a finding."""
    asked: list[str] = []

    def lose_the_first(route: Route) -> None:
        asked.append(route.request.url)
        if len(asked) == 1:
            route.abort()
        else:
            route.fulfill(
                body="window.lib = {ok: true};", content_type="text/javascript"
            )

    html = (
        '<script src="http://nemik.invalid/ready.js"></script>'
        "<script>window.ready = lib.ok;</script>"
    )
    exe = os.environ.get("NEMIK_CHROMIUM")
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(
                executable_path=str(Path(exe).absolute()) if exe else None
            )
        except PlaywrightError as e:
            pytest.skip(f"chromium unavailable: {e}")
        page = browser.new_page()
        page.route("**/ready.js", lose_the_first)
        webpage.watch(page)
        page.goto("data:text/html," + quote(html))
        named = r"and why: .*ready\.js \(net::ERR_FAILED\)"
        with pytest.raises(webpage.PageBrokenError, match=named):
            webpage.until(page, READY)
        browser.close()
    assert len(asked) == 1


def test_an_unwatched_page_rests_on_its_predicate_alone() -> None:
    """With no error record the wait still ends when the page is ready, and returns no error."""
    assert _serve(READIES, expecting=True, watched=False) is None


class _EventedPage:
    """A page that only keeps the handlers registered on it and fires them on demand."""

    def __init__(self) -> None:
        self.main_frame = object()
        self.handlers: dict[str, list[Callable[[object], None]]] = {}

    def on(self, event: str, handler: Callable[[object], None]) -> None:
        """Register a handler for an event."""
        self.handlers.setdefault(event, []).append(handler)

    def fire(self, event: str, argument: object) -> None:
        """Call each handler registered for the event, in order."""
        for handler in self.handlers.get(event, []):
            handler(argument)


def test_the_errors_of_an_abandoned_load_are_forgotten_and_a_later_one_stays() -> None:
    """nemik:W846: a page that is loaded anew leaves no error behind; one after it stays."""
    page = _EventedPage()
    errors = webpage.page_errors(cast("Page", page))
    page.fire("framenavigated", page.main_frame)
    page.fire("pageerror", ReferenceError("popLater is not defined"))
    assert errors == ["popLater is not defined"]
    page.fire("framenavigated", object())  # a subframe loading starts nothing over
    assert errors == ["popLater is not defined"]
    page.fire("framenavigated", page.main_frame)  # the load tried again
    assert errors == []
    page.fire("pageerror", ReferenceError("a real one"))
    assert errors == ["a real one"]
