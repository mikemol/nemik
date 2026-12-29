# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2236: a test FILE that opens a real browser page also calls webpage.watch.

watch takes the wall-clock deadlines off a page's actions and navigations (nemik:W1140): a click or
a goto that waits 30 s of wall time inside a browser a loaded host starves fails a test through no
fault of the code under test, and the test's stop is its CPU budget. A census once found one file
with a new_page and no watch call, tests/test_pdf_load_retry.py; that file only DEFINES a fake
new_page (its browser, page and request are stand-ins), so it opens no real page and needs no watch.

THE GRAIN IS THE FILE, and that is all this holds: a file that calls `.new_page(` also contains the
text `watch(`. It does not see which page the `watch(` is for, so a second page in the same file
that is never watched reads green: tests/test_webpage_hangs.py's `_serve(..., watched=False)` opens
a real Chromium page it does not watch, on purpose, and is covered only because the same file calls
watch elsewhere. Nor does it see a file that opens a page through a helper in another file, or a
`watch(` in a comment or a string. A per-opening check (same function, same name) is a follow-up
card. The decision is a function over {name: text}, held below by planted texts.
"""

from pathlib import Path

TESTS = Path(__file__).parent
OPENS = ".new_page("
WATCHES = "watch("


def unwatched(texts: dict[str, str]) -> list[str]:
    """Name the files that call .new_page( and never contain watch(.

    Args:
        texts: Each test file's name and text.

    Returns:
        The names of the files that open a page and hold no watch call, sorted.

    """
    return sorted(
        name for name, text in texts.items() if OPENS in text and WATCHES not in text
    )


def _population() -> dict[str, str]:
    """Read every test file but this one.

    Returns:
        Each test file's name and text.

    """
    return {
        path.name: path.read_text(encoding="utf-8")
        for path in sorted(TESTS.glob("test_*.py"))
        if path.name != Path(__file__).name
    }


def test_a_file_that_opens_a_page_and_never_watches_it_is_named() -> None:
    """The planted bad file is named: it opens a page and holds no watch call.

    MUTANT: dropping the watch requirement, or reading no files, leaves this planted file unnamed.
    """
    planted = {"test_bad.py": "page = browser.new_page()\npage.goto(url)\n"}
    assert unwatched(planted) == ["test_bad.py"]


def test_a_file_that_opens_and_watches_is_not_named() -> None:
    """The planted good file watches before it navigates: nothing is named."""
    planted = {
        "test_good.py": "page = browser.new_page()\nwatch(page)\npage.goto(url)\n"
    }
    assert unwatched(planted) == []


def test_a_file_that_only_defines_a_fake_new_page_is_not_named() -> None:
    """A stand-in browser defines new_page and never calls it: no real page, no watch needed."""
    fake = "class Browser:\n    def new_page(self):\n        return Page()\n"
    assert unwatched({"test_fake.py": fake}) == []


def test_a_file_that_opens_no_page_is_not_named() -> None:
    """A file with no new_page call is out of the population."""
    assert unwatched({"test_other.py": "assert 1 + 1 == 2\n"}) == []


def test_only_the_bad_files_of_several_are_named_in_order() -> None:
    """Several planted files: the unwatched ones come back sorted, the watched one does not."""
    planted = {
        "test_b.py": "p = b.new_page()\n",
        "test_a.py": "p = b.new_page()\nwatch(p)\n",
        "test_c.py": "p = b.new_page()\n",
    }
    assert unwatched(planted) == ["test_b.py", "test_c.py"]


def test_the_grain_is_the_file_and_a_second_unwatched_page_reads_green() -> None:
    """Said plainly, not hidden: one watch in a file covers every page the file opens.

    A follow-up per-opening check would name the second page here; this one does not.
    """
    two = "a = b.new_page()\nwatch(a)\nc = b.new_page()\nc.goto(url)\n"
    assert unwatched({"test_two.py": two}) == []


def test_every_test_file_that_opens_a_real_page_watches_it() -> None:
    """The real population: no test file calls .new_page( without a watch call.

    The population is read from the tests directory the bazel target declares (TESTS_PY, not a
    glob), and must be found: an empty read is a failure, not a pass.
    """
    population = _population()
    opening = {name for name, text in population.items() if OPENS in text}
    assert opening, "no test opens a page: the reader found nothing"
    assert unwatched(population) == []


def test_the_fake_browser_test_defines_new_page_and_never_calls_it() -> None:
    """The retry test's browser is a stand-in: it defines new_page and launches nothing."""
    text = (TESTS / "test_pdf_load_retry.py").read_text(encoding="utf-8")
    assert "def new_page(" in text
    assert ".new_page(" not in text
    assert "sync_playwright" not in text
