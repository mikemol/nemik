# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W774: vlogs_lines refuses, with OSError, when luthen's query tool is not there."""

from typing import TYPE_CHECKING

import pytest

from nemik import endpoint
from nemik.endpoint import declared_base, vlogs_lines

if TYPE_CHECKING:
    from pathlib import Path

ECHO = """import os, sys
print(os.getcwd(), os.environ["PYTHONPATH"], *sys.argv[1:], sep="\\n")
"""
FOREVER = """import signal
while True:
    signal.pause()
"""


def _tool(root: Path, name: str, source: str) -> Path:
    """Lay down a luthen checkout with one query tool.

    Returns:
        The checkout.

    """
    checkout = root / "luthen-observability"
    (checkout / "checks").mkdir(parents=True)
    (checkout / "checks" / "__init__.py").write_text("", encoding="utf-8")
    (checkout / "checks" / f"{name}.py").write_text(source, encoding="utf-8")
    return checkout


def test_the_tool_runs_in_the_checkout_and_gets_its_words_as_written(
    tmp_path: Path,
) -> None:
    """nemik:W3376: its directory, its import path, and a query that a shell would read."""
    checkout = _tool(tmp_path / "a root", "vlogs_query", ECHO)
    query = "stream:\"x\" | $(touch gone) `id` ; 'y' > z"
    said = vlogs_lines(query, tmp_path / "a root", 5)
    assert said == [str(checkout), str(checkout), "--limit", "5", query]
    assert [p.name for p in checkout.iterdir()] == ["checks"]


def test_a_tool_that_does_not_end_is_stopped_and_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """nemik:W3376: an OSError for the log's reader, and no address for the store's."""
    _tool(tmp_path / "log", "vlogs_query", FOREVER)
    _tool(tmp_path / "store", "endpoints_query", FOREVER)
    monkeypatch.setattr(endpoint, "VLOGS_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(endpoint, "QUERY_TIMEOUT_SECONDS", 1)
    with pytest.raises(OSError, match="vlogs_query outlasted 1 s"):
        vlogs_lines("q", tmp_path / "log")
    assert declared_base("vmsingle-http", tmp_path / "store") is None


def test_a_missing_luthen_checkout_raises(tmp_path: Path) -> None:
    """No checkout under the root, nothing to run: the caller learns it cannot answer."""
    with pytest.raises(OSError, match="vlogs_query"):
        vlogs_lines("stream:host_root_frontier", tmp_path)


def test_a_failing_tool_raises(tmp_path: Path) -> None:
    """A checkout whose vlogs_query exits non-zero is an OSError, not an empty answer."""
    package = tmp_path / "luthen-observability" / "checks"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "vlogs_query.py").write_text("raise SystemExit(3)\n", encoding="utf-8")
    with pytest.raises(OSError, match="exited 3"):
        vlogs_lines("stream:host_root_frontier", tmp_path)


def test_a_working_tool_gives_its_lines(tmp_path: Path) -> None:
    """The answer is the tool's stdout, one record per line."""
    package = tmp_path / "luthen-observability" / "checks"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "vlogs_query.py").write_text(
        'print("a")\nprint("b")\n', encoding="utf-8"
    )
    assert vlogs_lines("q", tmp_path) == ["a", "b"]
