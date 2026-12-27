# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik: a served fixture fleet and a Chromium page on it, for browser tests outside test_layout.

test_layout.py keeps its own server fixture (a large file, edited in one piece); new browser tests
share this one. The waits that end on the page's own event (watch, until, until_expecting, load)
are mtools' mikemol.webpage (nemik:W717, W848), re-exported here so the tests keep one import.
"""

import os
import tempfile
import warnings
from contextlib import contextmanager
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import installed
import pytest
from mikemol.procrun.proc import spawn_piped
from mikemol.webpage.page import (
    PageBrokenError,
    Waitable,
    until_expecting,
)
from mikemol.webpage.page import watch as library_watch
from playwright.sync_api import Browser as LaunchedBrowser
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page as LaunchedPage
from playwright.sync_api import Playwright as Launcher
from playwright.sync_api import Request as LaunchedRequest
from playwright.sync_api import Response as LaunchedResponse
from playwright.sync_api import sync_playwright

from nemik.pdf import unbounded
from nemik.tracker import BOOL, INT, Tree, parse_tree

if TYPE_CHECKING:
    from collections.abc import Callable, Generator


def tell_lost(tries: int, why: list[str]) -> None:
    """Say that a page's load was lost and is tried again (nemik:W3222).

    A loss that a later try makes good leaves a passing test, and pytest drops what such a test
    writes to stderr; it prints a warning for either, so the test's log counts these losses too.

    Args:
        tries: Which try was lost, from 1.
        why: The requests that failed, each with Chromium's reason.

    """
    warnings.warn(f"nemik page load lost, try {tries}: {why}", stacklevel=3)


__all__ = [
    "CY_READY",
    "FLEET",
    "PageBrokenError",
    "Waitable",
    "as_bool",
    "as_float",
    "as_ints",
    "as_list",
    "as_str",
    "as_strs",
    "evaluate_bool",
    "evaluate_dict",
    "evaluate_int",
    "evaluate_strs",
    "evaluate_value",
    "evaluated",
    "first_error",
    "items",
    "launched_page",
    "load",
    "num",
    "open_page",
    "opened_page",
    "served",
    "until",
    "until_expecting",
    "watch",
]

FLEET = Path(__file__).parent / "fixtures" / "fleet"
HTTP_ERROR = 400
LISTEN_ROWS = 2  # the TcpExt header row and its value row
# nemik:W846: Chromium aborts every request in flight when the host's network configuration
# changes (an interface or address event on a busy host), whatever the server did; the page then
# fails to load through no fault of the code under test, so a load that lost only to that is tried
# again on a fresh page.
NETWORK_CHANGED = "net::ERR_NETWORK_CHANGED"
# nemik:W846: the requests the latest page load saw fail or answer an error status, kept for
# served() to name when a page error surfaces after the load returned
NOTED_REFUSED: list[str] = []
# nemik:W3222: each request that failed since the last `watch`, with Chromium's own reason, for
# until() to name: a page that lost its scripts did not say why, so a network change was a guess
WHY_FAILED: list[str] = []
NETSTAT = Path("/proc/net/netstat")
LOAD_TRIES = 3
LISTENING_WORDS = 2  # the server's line is "listening" and a port
SERVE_IDLE = 60.0  # seconds nemik-serve may stay silent before it says it listens
CY_READY = "() => typeof cy !== 'undefined' && cy && cy.nodes('[symbol]').length > 1"
# nemik:W846: records, inside the page, each resource (a script tag, a stylesheet) whose load
# failed. An error event on such an element does not bubble, so the listener is a capture listener
# on the window. It rests on the page alone (no Playwright event), so it works for every page that
# `watch` is called on, whatever type the test holds.
RECORD_FAILED = (
    "window.__failed = [];"
    "window.addEventListener('error', e => {"
    " const t = e.target;"
    " if (t && t !== window && (t.src || t.href)) window.__failed.push(String(t.src || t.href));"
    "}, true);"
)
# nemik:W2235: how many animation frames a wait lets pass with no sign of life before it fails,
# counted in the page's own frames, not in seconds: a starved browser draws fewer of them, so a host
# that is merely busy stretches this out, and a page that waits for a state that never comes spends
# no CPU, so no CPU budget would ever end it. Sixty seconds of an idle desktop browser.
IDLE_FRAMES = 3600
# nemik:W2235: a sign of life is a change to the DOM or a fetch begun or finished. The page counts
# them (events) and the frames since the last one (idle), on its own animation frames; a wait reads
# idle and fails with the count when it passes IDLE_FRAMES. A layout that holds the main thread
# draws no frames, so it counts no idle ones.
RECORD_PROGRESS = (
    "window.__progress = { events: 0, idle: 0 };"
    "new MutationObserver(() => { window.__progress.events++; }).observe(document,"
    " { subtree: true, childList: true, attributes: true, characterData: true });"
    "const realFetch = window.fetch;"
    "window.fetch = (...args) => { window.__progress.events++;"
    " return realFetch(...args).finally(() => { window.__progress.events++; }); };"
    "let seen = 0;"
    "const frame = () => { const p = window.__progress;"
    " p.idle = p.events === seen ? p.idle + 1 : 0; seen = p.events;"
    " requestAnimationFrame(frame); };"
    "requestAnimationFrame(frame);"
)


class Unbounded(Waitable, Protocol):
    """A page whose action and navigation deadlines can be set (Playwright's own two knobs)."""

    def set_default_timeout(self, timeout: float) -> None:
        """Set the deadline, in milliseconds, of every action on the page; 0 is none."""

    def set_default_navigation_timeout(self, timeout: float) -> None:
        """Set the deadline, in milliseconds, of every navigation; 0 is none."""


def watch(page: Unbounded) -> None:
    """Install the page's error record and the failed-resource record, before it navigates.

    nemik:W1140: and take every wall-clock deadline off the page's actions and navigations. A click,
    a check or a goto that waits 30 s of wall time inside a browser a loaded host starves fails a
    test through no fault of the code under test (W1083-v2's gate: page.check('#showDone') stalled
    in 'performing click action'); the page's own state, awaited by `until`, is the only wait, and
    the test's stop is its CPU budget (tools/cpuline.py, set in tests/conftest.py).

    Args:
        page: The Playwright page.

    """
    library_watch(page)
    page.add_init_script(RECORD_FAILED)
    page.add_init_script(RECORD_PROGRESS)
    # nemik:W2947: the same two calls nemik-pdf makes; the cast holds since they and `on` are all
    # that is used
    launched = cast("LaunchedPage", page)
    unbounded(launched)
    WHY_FAILED.clear()

    def note(request: LaunchedRequest) -> None:
        WHY_FAILED.append(f"{request.url} ({request.failure})")

    launched.on("requestfailed", note)


def wait_ready(page: Waitable, expr: str, idle_frames: int) -> None:
    """Wait on a page predicate with no clock, ending when the page breaks or shows no life.

    Args:
        page: The Playwright page, watched before it navigated.
        expr: A JS arrow function that is truthy once the page is ready.
        idle_frames: How many animation frames with no DOM change and no fetch end the wait.

    Raises:
        PageBrokenError: The page raised an error or an unhandled rejection before the predicate
            held, or drew `idle_frames` frames with no sign of life and was still not ready.

    """
    idle = "(window.__progress ? window.__progress.idle : 0)"
    page.wait_for_function(
        f"() => window.__broken != null || {idle} > {idle_frames} || ({expr})()",
        timeout=0,
    )
    broken = page.evaluate("() => window.__broken")
    if broken is not None:
        message = f"the page broke while the test waited on it: {broken}"
        raise PageBrokenError(message)
    if not page.evaluate(f"() => !!({expr})()"):
        events = page.evaluate("() => window.__progress.events")
        message = (
            f"no progress: {idle_frames} animation frames passed with no DOM change and no "
            f"request ({events} events in all) and the page was still not ready"
        )
        raise PageBrokenError(message)


def until(page: Waitable, expr: str, idle_frames: int = IDLE_FRAMES) -> None:
    """Wait on a page predicate with no clock; a broken page names the resources that failed.

    A page that lost scripts or stylesheets is loaded again, at most LOAD_TRIES times in all: the
    host's network can change under a gate run and Chromium then aborts every request in flight
    (net::ERR_NETWORK_CHANGED, W846), which no code under test caused. A resource that is really
    missing fails the same way on each try, so the retry costs time and hides nothing.

    nemik:W2235: a page that waits for a state that never comes fails after `idle_frames` frames of
    no sign of life (wait_ready), so an idle hang ends as a failure that names itself, which no CPU
    budget can do.

    Args:
        page: The Playwright page, watched before it navigated.
        expr: A JS arrow function that is truthy once the page is ready.
        idle_frames: How many animation frames with no sign of life end the wait.

    Raises:
        PageBrokenError: The page broke or went quiet; the message lists the resources that failed
            to load, so a script missing under load names the asset (W846, W1060).

    """
    for tries in range(1, LOAD_TRIES + 1):
        try:
            wait_ready(page, expr, idle_frames)
        except PageBrokenError as e:
            failed = page.evaluate("() => window.__failed || []")
            if failed and tries < LOAD_TRIES:
                tell_lost(tries, WHY_FAILED)
                # nemik:W3222: a goto of the page's own address loads nothing when it has a hash
                cast("LaunchedPage", page).reload()
                continue
            message = (
                f"{e}; resources that failed to load: {failed}; "
                f"requests that failed, and why: {WHY_FAILED}"
            )
            raise PageBrokenError(message) from e
        return


def load(page: Unbounded, url: str, wait: str, idle_frames: int = IDLE_FRAMES) -> None:
    """Watch a page, navigate it to `url`, and wait until `wait` holds or the page shows no life.

    mtools' load watches with the library's watch, which sets no deadline and records no progress;
    this one watches with ours (nemik:W1140, W2235), so a page opened through it has Playwright's
    deadlines off and its idle hang ends.

    Args:
        page: A new Playwright page.
        url: The address to open.
        wait: A JS arrow function that is truthy once the page is ready.
        idle_frames: How many animation frames with no sign of life end the wait.

    """
    watch(page)
    page.goto(url)
    until(page, wait, idle_frames)


def page_errors(page: LaunchedPage) -> list[str]:
    """Collect the page's uncaught errors, forgetting those of a load that `until` abandoned.

    `until` loads a page again when a network change cost it its scripts (W846), and the first
    load's ReferenceError would otherwise stay in a test's own list and fail an `errors == []`
    assertion the second, clean load had already satisfied. A navigation of the main frame starts
    the list over; an error raised after the last navigation stays.

    Args:
        page: The Playwright page, before it navigates.

    Returns:
        The live list, one message per uncaught error of the page's latest load.

    """
    errors: list[str] = []

    def note(error: object) -> None:
        errors.append(str(error))

    def forget(frame: object) -> None:
        if frame == page.main_frame:
            errors.clear()

    page.on("pageerror", note)
    page.on("framenavigated", forget)
    return errors


class Seen(Protocol):
    """What the page's request and response events give that W1060 reads."""

    url: str
    status: int


class Route(Protocol):
    """A request the page has paused for a handler."""

    def abort(self) -> None:
        """Fail the request as a refused connection would."""


class Pager(Unbounded, Protocol):
    """A page that reports its requests and responses."""

    def on(self, event: str, handler: Callable[[Seen], None]) -> None:
        """Call `handler` on each `event`."""

    def route(self, pattern: str, handler: Callable[[Route], None]) -> None:
        """Call `handler` on each request whose URL matches `pattern`."""

    def evaluate(self, expression: str) -> object:
        """Run the JS expression in the page and return its value, a promise awaited."""

    def inner_text(self, selector: str) -> str:
        """Give the text of the first element matching `selector`."""


class Browser(Protocol):
    """A launched browser, as far as open_page needs it."""

    def new_page(self, *, viewport: dict[str, int]) -> Pager:
        """Open a page of that size."""

    def close(self) -> None:
        """Shut the browser."""


class Chromium(Protocol):
    """Playwright's Chromium launcher."""

    def launch(self, *, executable_path: str | None = None) -> Browser:
        """Start the browser."""


class Playwright(Protocol):
    """What sync_playwright() yields that open_page reads."""

    chromium: Chromium


def listen_overflows(netstat: str) -> int:
    """Read the kernel's TcpExt ListenOverflows count out of /proc/net/netstat text.

    The accept queue of a listening socket overflowing is the leading reading of the popLater
    flake's failed requests (nemik:W846); the count is host-wide and cumulative since boot.

    Returns:
        The count, or -1 when the text has no TcpExt rows or no such column.

    """
    rows = [line.split() for line in netstat.splitlines() if line.startswith("TcpExt:")]
    if len(rows) < LISTEN_ROWS or "ListenOverflows" not in rows[0]:
        return -1
    return int(rows[1][rows[0].index("ListenOverflows")])


def overflows_now() -> int:
    """Read ListenOverflows from this host now.

    Returns:
        The count, or -1 when /proc/net/netstat cannot be read.

    """
    try:
        return listen_overflows(NETSTAT.read_text(encoding="utf-8"))
    except OSError:
        return -1


@contextmanager
def served(series: Path | None = None, root: Path = FLEET) -> Generator[str]:
    """nemik-serve over `root` (the fixture fleet), on a port it binds itself; yields its URL.

    `series` is luthen's snapshot file, passed as --series when given (nemik:W669).

    The server is started on port 0 and says "listening <port>" once its socket listens (W1060),
    so the port is never picked, closed and hoped for: between a pick and a bind another process
    could take it, and the connect loop that used to follow would have succeeded against that
    process's server.

    Yields:
        The server's base URL.

    Raises:
        RuntimeError: The server did not say it listens; its stderr is in the message.
        PageBrokenError: A page broke inside the block; the message adds whether the server still
            ran and the tail of its stderr (W846).

    """
    env = {**installed.bin_env()[1], "PYTHONHASHSEED": "0"}
    extra = ["--series", str(series)] if series is not None else []
    command = [
        *installed.script("nemik-serve"),
        "--root",
        str(root),
        "--port",
        "0",
        *extra,
    ]
    overflows_before = overflows_now()
    with (
        tempfile.TemporaryFile() as log,
        spawn_piped(command, env=env, stderr=log) as proc,
    ):
        told = proc.first_line(SERVE_IDLE).split()
        if len(told) != LISTENING_WORDS or told[0] != "listening":
            log.seek(0)
            message = (
                f"nemik-serve did not say it listens: {told}: {log.read().decode()}"
            )
            raise RuntimeError(message)
        try:
            yield f"http://127.0.0.1:{told[1]}/"
        except PageBrokenError as e:
            # nemik:W846: five scripts failed at once under the gate, which points at the
            # server, so a broken page says whether nemik-serve still ran and what it wrote.
            log.seek(0)
            message = (
                f"{e}; nemik-serve alive: {proc.poll() is None}; "
                f"requests refused or failed: {NOTED_REFUSED}; "
                f"ListenOverflows {overflows_before} -> {overflows_now()}; "
                f"its stderr: {log.read().decode()[-2000:]}"
            )
            raise PageBrokenError(message) from e


def opened_page(
    p: Playwright, url: str, wait: str = CY_READY, block: tuple[str, ...] = ()
) -> tuple[Browser, Pager]:
    """Give a browser and a page on `url` once `wait` (a JS predicate) holds; skips without one.

    `block` names files whose requests are refused, as a server that went away would (W1069).

    Returns:
        The browser and the page, once the predicate holds.

    Raises:
        PageBrokenError: The page broke; the message lists the requests that failed or got an
            error status, so a script missing under load names the asset (W1060).

    """
    exe = os.environ.get("NEMIK_CHROMIUM")
    try:
        browser = p.chromium.launch(
            executable_path=str(Path(exe).absolute()) if exe else None
        )
    except PlaywrightError as e:
        pytest.skip(f"chromium unavailable: {e}")
    page = browser.new_page(viewport={"width": 1700, "height": 1250})
    refused = NOTED_REFUSED
    refused.clear()

    def note_failed(request: Seen) -> None:
        refused.append(f"failed {request.url}")

    def note_status(response: Seen) -> None:
        if response.status >= HTTP_ERROR:
            refused.append(f"{response.status} {response.url}")

    def refuse(route: Route) -> None:
        route.abort()

    for name in block:
        page.route(f"**/{name}", refuse)
    page.on("requestfailed", note_failed)
    page.on("response", note_status)
    try:
        load(page, url, wait)
    except PageBrokenError as e:
        message = f"{e}; requests refused or failed: {refused}"
        raise PageBrokenError(message) from e
    return browser, page


def open_page(
    p: Playwright, url: str, wait: str = CY_READY, block: tuple[str, ...] = ()
) -> tuple[Browser, Pager]:
    """Open the page as opened_page does, for the tests that drive it with Playwright's own API.

    Returns:
        The browser and the page, typed by the Protocols above like opened_page's (nemik:W1177).

    """
    return opened_page(p, url, wait, block)


def lost_to_a_network_change(refused: list[str]) -> bool:
    """Say whether the load failed only because the host's network configuration changed (W846).

    Args:
        refused: The requests the page listed as failed or refused.

    Returns:
        True when there are some and every one of them died of net::ERR_NETWORK_CHANGED.

    """
    return bool(refused) and all(r.endswith(f"({NETWORK_CHANGED})") for r in refused)


def first_load(
    browser: LaunchedBrowser, url: str, wait: str, viewport: tuple[int, int]
) -> tuple[LaunchedPage, list[str], PageBrokenError | None]:
    """Open a fresh page on `url` once and record the requests that failed (nemik:W846).

    Args:
        browser: The launched browser.
        url: The page to open.
        wait: The JS predicate that says the page is ready.
        viewport: The page's width and height.

    Returns:
        The page, the requests that failed or got an error status, and the error when it broke.

    """
    page = browser.new_page(viewport={"width": viewport[0], "height": viewport[1]})
    refused = NOTED_REFUSED
    refused.clear()

    def note_failed(request: LaunchedRequest) -> None:
        # nemik:W846: the error text says why (net::ERR_CONNECTION_RESET, ...), not only which URL
        refused.append(f"failed {request.url} ({request.failure})")

    def note_status(response: LaunchedResponse) -> None:
        if response.status >= HTTP_ERROR:
            refused.append(f"{response.status} {response.url}")

    page.on("requestfailed", note_failed)
    page.on("response", note_status)
    try:
        load(page, url, wait)
    except PageBrokenError as e:
        return page, refused, e
    return page, refused, None


def launched_page(
    p: Launcher,
    url: str,
    wait: str = CY_READY,
    viewport: tuple[int, int] = (1700, 1250),
) -> tuple[LaunchedBrowser, LaunchedPage]:
    """Launch Chromium with the library's own types and open `url` once `wait` holds (nemik:W1177).

    The typed route for a test that drives Playwright's API itself: unlike open_page it returns
    the library's Browser and Page, so nothing is Any except what the page's evaluate answers (read
    that through evaluate_value). A pinned headless shell in $NEMIK_CHROMIUM is used when set.

    Returns:
        The browser and the page, once the predicate holds; skips without a browser.

    Raises:
        PageBrokenError: The page broke; the message lists the requests that failed or got an
            error status, so a script missing under load names the asset (W846, W1060).

    """
    exe = os.environ.get("NEMIK_CHROMIUM")
    try:
        browser = p.chromium.launch(
            executable_path=str(Path(exe).absolute()) if exe else None
        )
    except PlaywrightError as e:
        pytest.skip(f"chromium unavailable: {e}")
    tries = 0
    while True:
        tries += 1
        page, refused, broke = first_load(browser, url, wait, viewport)
        if broke is None:
            return browser, page
        if tries < LOAD_TRIES and lost_to_a_network_change(refused):
            tell_lost(tries, refused)
            page.close()
            continue
        message = f"{broke}; requests refused or failed: {refused}"
        raise PageBrokenError(message) from broke


@contextmanager
def session(block: tuple[str, ...] = ()) -> Generator[Pager]:
    """Serve the fixture fleet, open the page on it and yield the page (nemik:W975).

    A page that breaks while loading, with `block` refused, raises PageBrokenError.

    Yields:
        The page, once its predicate holds.

    """
    with served() as url, sync_playwright() as p:
        # the real Playwright has the .chromium.launch(executable_path=...) the Protocol reads
        yield opened_page(cast("Playwright", p), url, block=block)[1]


class Evaluator(Protocol):
    """Anything that runs a JS expression: Playwright's page, whose own answer is Any."""

    def evaluate(self, expression: str, arg: object = None) -> object:
        """Run the JS expression in the page, passing `arg`, and return its value."""


def evaluate_value(page: Evaluator, expression: str, arg: object = None) -> object:
    """Run a JS expression in a page and return its value as an object, never as Any.

    Playwright's Page.evaluate answers Any, which the house type check counts at every call.
    Reading it through this protocol types the answer as object once, so a test narrows it with
    isinstance where it needs a number or a string (nemik:W1177).

    Returns:
        The expression's value, as the browser serialised it.

    """
    return page.evaluate(expression, arg)


def evaluate_int(page: Evaluator, expression: str, arg: object = None) -> int:
    """Run a JS expression that gives a count and return it as an int.

    Returns:
        The expression's value, which must be a whole number (a boolean is not one).

    Raises:
        TypeError: When the expression gave anything but a whole number.

    """
    value = evaluate_value(page, expression, arg)
    if isinstance(value, bool) or not isinstance(value, int):
        message = f"{expression[:60]!r} gave no whole number, only {value!r}"
        raise TypeError(message)
    return value


def evaluate_bool(page: Evaluator, expression: str, arg: object = None) -> bool:
    """Run a JS expression that gives a flag and return it as a bool.

    Returns:
        The expression's value, which must be a boolean.

    Raises:
        TypeError: When the expression gave anything but a boolean.

    """
    value = evaluate_value(page, expression, arg)
    if not isinstance(value, bool):
        message = f"{expression[:60]!r} gave no boolean, only {value!r}"
        raise TypeError(message)
    return value


def evaluate_strs(page: Evaluator, expression: str, arg: object = None) -> list[str]:
    """Run a JS expression that gives a list of strings and return it.

    Returns:
        The expression's value, which must be a list holding only strings.

    Raises:
        TypeError: When the expression gave anything but a list of strings.

    """
    value = evaluate_value(page, expression, arg)
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        message = f"{expression[:60]!r} gave no list of strings, only {value!r}"
        raise TypeError(message)
    return [str(v) for v in value]


def evaluate_dict(
    page: Evaluator, expression: str, arg: object = None
) -> dict[str, object]:
    """Run a JS expression that gives an object and return it with text keys.

    Returns:
        The expression's value, which must be an object, keyed by text.

    Raises:
        TypeError: When the expression gave anything but an object.

    """
    value = evaluate_value(page, expression, arg)
    if not isinstance(value, dict):
        message = f"{expression[:60]!r} gave no object, only {value!r}"
        raise TypeError(message)
    return {str(k): v for k, v in value.items()}


def num(row: dict[str, object], key: str) -> float:
    """Read one number out of an evaluated object.

    Returns:
        The member as a float; a boolean or a non-number is a TypeError.

    Raises:
        TypeError: When the member is not a number.

    """
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        message = f"{key!r} is no number, only {value!r}"
        raise TypeError(message)
    return float(value)


def items(row: dict[str, object], key: str) -> list[object]:
    """Read one list out of an evaluated object.

    Returns:
        The member's elements; anything but a list is a TypeError.

    Raises:
        TypeError: When the member is not a list.

    """
    value = row.get(key)
    if not isinstance(value, list):
        message = f"{key!r} is no list, only {value!r}"
        raise TypeError(message)
    listed: list[object] = list(value)
    return listed


def as_list(value: object) -> list[object]:
    """Read a page answer that must be a list.

    Returns:
        The list's elements; anything but a list is a TypeError.

    Raises:
        TypeError: When the value is not a list.

    """
    if not isinstance(value, list):
        message = f"no list, only {value!r}"
        raise TypeError(message)
    listed: list[object] = list(value)
    return listed


def as_str(value: object) -> str:
    """Read a page answer that must be text.

    Returns:
        The text; anything else is a TypeError.

    Raises:
        TypeError: When the value is not text.

    """
    if not isinstance(value, str):
        message = f"no text, only {value!r}"
        raise TypeError(message)
    return value


def as_float(value: object) -> float:
    """Read a page answer that must be a number.

    Returns:
        The number as a float; a boolean or anything else is a TypeError.

    Raises:
        TypeError: When the value is not a number.

    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        message = f"no number, only {value!r}"
        raise TypeError(message)
    return float(value)


def as_bool(value: object) -> bool:
    """Read a page answer that must be a flag.

    Returns:
        The boolean; anything else is a TypeError.

    Raises:
        TypeError: When the value is not a boolean.

    """
    if not isinstance(value, bool):
        message = f"no boolean, only {value!r}"
        raise TypeError(message)
    return value


def as_strs(value: object) -> list[str]:
    """Read a page answer that must be a list of text.

    Returns:
        Each element as text; any element that is not text is a TypeError.

    """
    return [as_str(v) for v in as_list(value)]


def as_ints(value: object) -> list[int]:
    """Read a page answer that must be a list of whole numbers.

    Returns:
        Each element as an int; any element that is not a number is a TypeError.

    """
    return [int(as_float(v)) for v in as_list(value)]


def evaluate_text(page: Evaluator, expression: str, arg: object = None) -> str:
    """Run a JS function in a page and return what it gave as JSON text.

    The page does the serialising (JSON.stringify of the awaited result), so a test compares two
    answers as strings or reads one through nemik.tracker, with no dict or list of Any between.

    Returns:
        The JSON text of the function's result.

    Raises:
        TypeError: When the function gave nothing JSON can carry (undefined).

    """
    wrapped = (
        f"(arg) => Promise.resolve(({expression})(arg)).then(v => JSON.stringify(v))"
    )
    value = page.evaluate(wrapped, arg)
    if not isinstance(value, str):
        message = f"{expression[:60]!r} gave no JSON, only {value!r}"
        raise TypeError(message)
    return value


def evaluate_tree(page: Evaluator, expression: str, arg: object = None) -> Tree:
    """Run a JS function in a page and parse what it gave into a tree.

    Returns:
        The parsed result; read it with flag, whole and tree.string.

    """
    return parse_tree(evaluate_text(page, expression, arg))


def flag(tree: Tree, key: str) -> bool:
    """Read a boolean member of the tree's root object.

    Returns:
        True only when the member is the boolean true; absent or any other kind reads False.

    """
    at = tree.get(tree.root, key)
    return tree.kinds[at] == BOOL and tree.flags[at]


def whole(tree: Tree, key: str) -> int:
    """Read an integer member of the tree's root object.

    Returns:
        The integer, or -1 when the member is absent or not an integer.

    """
    at = tree.get(tree.root, key)
    return tree.wholes[at] if tree.kinds[at] == INT else -1


def evaluated(expr: str) -> object:
    """Load the page and return what the JS expression `expr` gives in it.

    Returns:
        The expression's value (a promise is awaited), as the browser serialised it.

    """
    with session() as page:
        return page.evaluate(expr)


def first_error(block: tuple[str, ...]) -> str:
    """Load the page with the requests for `block` refused and read the error it breaks on.

    Returns:
        The page-broken message, or an empty string when the page loaded.

    """
    try:
        with session(block):
            return ""
    except PageBrokenError as e:
        return str(e)
