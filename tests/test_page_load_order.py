# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1069: which name the page errors with when late scripts are lost is pinned, in a browser.

docs/page-test-happens-before.md argues that when the scripts after the sixth are refused (a server
that went away mid-load), the page's first error names the first of them that the inline script
uses while it loads: pressMark of collapse.js (nemik:W2420), and popLater of cards.js when
collapse.js was served. That rested on reading the page, and a line scan of it proved unreliable
(strings, templates, arrows). These tests run the page and refuse those requests, so a later edit
that moves a load-time use earlier changes the name here instead of silently changing the failure's
signature.
"""

from importlib.resources import files
from pathlib import Path

from webpage import first_error

SIXTH = 6  # Chromium fetches six at once; these follow the first six
LATE = (
    "pieces.js",
    "viewstate.js",
    "panels.js",
    "cards.js",
    "collapse.js",
    "wasm.js",
)
# the two late scripts that the inline script uses while it loads, in that order, and the name used
FIRST = ("collapse.js", "pressMark is not defined")
SECOND = ("cards.js", "popLater is not defined")
UNUSED = tuple(name for name in LATE if name not in {FIRST[0], SECOND[0]})


def test_losing_every_late_script_breaks_on_the_first_used() -> None:
    """The six scripts after the sixth are refused: the first error names collapse.js's function."""
    assert FIRST[1] in first_error(LATE)


def test_losing_one_used_script_breaks_on_its_own_name() -> None:
    """Each function lives in its script, so refusing that file alone gives its error."""
    for script, name in (FIRST, SECOND):
        assert name in first_error((script,)), script


def test_losing_the_unused_late_scripts_names_neither() -> None:
    """With both used scripts served, refusing the others never makes either name the error."""
    said = first_error(UNUSED)
    assert FIRST[1] not in said
    assert SECOND[1] not in said


def test_the_late_scripts_are_those_the_page_loads_after_the_sixth() -> None:
    """The files refused above are the page's last six script tags, in this order."""
    page = (Path(str(files("nemik.web"))) / "index.html").read_text()
    sources = [part.split('"')[0] for part in page.split('<script src="')[1:]]
    assert tuple(sources[SIXTH:]) == LATE
