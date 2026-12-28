# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3225: show that a network change loses a page's loads, and that an own namespace stops it.

A page served on 127.0.0.1 loses its scripts to net::ERR_NETWORK_CHANGED when any interface that
Chromium can see comes or goes. This makes one come and go while pages load, in three arms:

    quiet     nothing changes
    same      an interface comes and goes in the browser's own network namespace
    outside   the same, with the browser in a namespace nested in it: what bazel's tag
              block-network gives a test (BUILD.bazel, tests/test_own_network.py)

It must run in a network namespace of its own, and refuses to run where it sees any interface but
loopback, so it can never touch the host's:

    NEMIK_CHROMIUM=<chrome-headless-shell> unshare --user --map-root-user --net \
        .venv/bin/python3 tools/netchange_probe.py same --loads 20

THE PAGE NEEDS MORE THAN SIX SCRIPTS. Chromium opens six sockets to one host, and the loads that
are lost are those that wait for one: with six scripts no arm lost any in 60 loads. On 2026-12-28,
with 24 scripts and 20 loads an arm: quiet 20 whole; same 0 whole, 228 requests lost; outside 20
whole.
"""

import argparse
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mikemol.procrun.proc import capture
from playwright.sync_api import Request, sync_playwright

SCRIPTS = 24
HOLD = 0.4  # seconds the server holds each script, so that the others wait for a socket
NAME = "probe0"
ROLES = ["quiet", "same", "outside", "browser"]  # the last is how an arm starts itself


class Options(argparse.Namespace):
    """The command line, typed."""

    arm: str
    loads: int
    period: float


class Page(BaseHTTPRequestHandler):
    """A page of SCRIPTS scripts, each slow to come."""

    def do_GET(self) -> None:
        """Answer the page, or one of its scripts after a while."""
        if self.path == "/":
            tags = [f"<script src='/s{at}.js'></script>" for at in range(SCRIPTS)]
            body, kind = "<html><body>" + "".join(tags), "text/html"
        else:
            time.sleep(HOLD)
            body, kind = "window.n = (window.n || 0) + 1;", "text/javascript"
        try:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())
        except OSError:
            self.close_connection = True  # the browser dropped the load: the finding


def load_pages(loads: int) -> str:
    """Load the page so many times in this namespace.

    Args:
        loads: How many times.

    Returns:
        How many loads lost no request, and the requests lost by Chromium's reason.

    """
    lost: dict[str, int] = {}

    def note(request: Request) -> None:
        reason = str(request.failure)
        lost[reason] = lost.get(reason, 0) + 1

    whole = 0
    with ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ["NEMIK_CHROMIUM"])
            for _ in range(loads):
                before = sum(lost.values())
                page = browser.new_page()
                page.on("requestfailed", note)
                page.goto(f"http://127.0.0.1:{server.server_port}/", timeout=0)
                page.close()
                whole += sum(lost.values()) == before
            browser.close()
        server.shutdown()
    return f"{whole} of {loads} loads whole, requests lost: {lost or 'none'}"


def churn(stop: threading.Event, period: float) -> None:
    """Add an interface and take it away, until told to stop.

    Args:
        stop: Set when the pages are loaded.
        period: How many seconds it stays, and stays away.

    """
    while not stop.is_set():
        capture(["ip", "link", "add", NAME, "type", "dummy"])
        capture(["ip", "addr", "add", "10.99.0.1/24", "dev", NAME])
        capture(["ip", "link", "set", NAME, "up"])
        stop.wait(period)
        capture(["ip", "link", "del", NAME])
        stop.wait(period)


def main() -> int:
    """Run one arm and print what it lost.

    Returns:
        0 when it ran, 2 when it refused to.

    """
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("arm", choices=ROLES)
    ap.add_argument("--loads", type=int, default=20)
    ap.add_argument("--period", type=float, default=1.0)
    options = ap.parse_args(namespace=Options())
    others = {name for _, name in socket.if_nameindex()} - {"lo"}
    if others - ({NAME} if options.arm == "browser" else set[str]()):
        sys.stderr.write(f"REFUSED: not a namespace of its own: {sorted(others)}\n")
        return 2
    capture(["ip", "link", "set", "lo", "up"])
    if options.arm == "browser":
        sys.stdout.write(load_pages(options.loads) + "\n")
        return 0
    stop = threading.Event()
    if options.arm != "quiet":
        threading.Thread(target=churn, args=(stop, options.period), daemon=True).start()
    nested = ["unshare", "--net"] if options.arm == "outside" else []
    inner = [sys.executable, __file__, "browser", "--loads", str(options.loads)]
    done = capture([*nested, *inner])
    stop.set()
    sys.stdout.write(f"{options.arm}: {done.stdout.strip() or done.stderr.strip()}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
