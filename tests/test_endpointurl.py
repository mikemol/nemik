# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1949: nemik.endpointurl answers as mikemol.endpoints.resolve does, none as empty."""

from __future__ import annotations

from typing import TYPE_CHECKING

from mikemol.endpoints import resolve

from nemik import endpointurl

if TYPE_CHECKING:
    from pathlib import Path

NAME = "victoriametrics-http"
GOOD = "http://host:8428"
CASES = {
    "good": '{"victoriametrics-http": "http://host:8428"}',
    "https": '{"victoriametrics-http": "https://host:8428"}',
    "ftp": '{"victoriametrics-http": "ftp://host"}',
    "no scheme": '{"victoriametrics-http": "host:8428"}',
    "not a string": '{"victoriametrics-http": 8428}',
    "unknown name": '{"other": "http://host"}',
    "not an object": '["http://host"]',
    "not json": "{nope",
    "empty": "",
}


def _same(environ: dict[str, str]) -> None:
    """Hold both answers equal, the library's None read as an empty string."""
    got = endpointurl.base_url(NAME, environ)
    assert got == (resolve.base_url(NAME, environ) or "")


def test_every_file_shape_answers_as_the_library_does(tmp_path: Path) -> None:
    """A table of endpoint files, each named by the variable."""
    for label, text in CASES.items():
        path = tmp_path / f"{label.replace(' ', '-')}.json"
        path.write_text(text, encoding="utf-8")
        _same({endpointurl.ENV: str(path)})
    good = {endpointurl.ENV: str(tmp_path / "good.json")}
    assert endpointurl.base_url(NAME, good) == GOOD


def test_no_variable_and_no_file_answer_nothing() -> None:
    """An empty environment, a variable naming a missing file and a HOME with no file."""
    _same({})
    _same({endpointurl.ENV: "/nonexistent/endpoints.json"})
    _same({"HOME": "/nonexistent-home"})


def test_the_home_file_is_the_fallback_when_the_variable_is_unset(
    tmp_path: Path,
) -> None:
    """HOME/.config/mikemol/endpoints.json is read when the variable is absent."""
    home = tmp_path / "home"
    (home / ".config/mikemol").mkdir(parents=True)
    (home / endpointurl.HOME_FILE).write_text(CASES["good"], encoding="utf-8")
    environ = {"HOME": str(home)}
    assert endpointurl.endpoints_path(environ) == resolve.endpoints_path(environ)
    assert endpointurl.base_url(NAME, environ) == GOOD
    _same(environ)
