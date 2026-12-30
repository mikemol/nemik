# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W379: nemik-pins reads the host's uv install receipt for nemik and names its commit."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from nemik.pins import Named, Unnamed, installed

if TYPE_CHECKING:
    from pathlib import Path

SHA = "697942ebd41dd2dbb17d77facef34c84f581f9ee"
NEMIK = f'name = "nemik"\ngit = "f?a=1&rev={SHA}"\n'
EACH = "[[tool.requirements]]\n"


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("", False),
        ('tool = "x"\n', False),
        ("[tool]\nrequirements = 3\n", False),
        ('[tool]\nrequirements = ["nemik"]\n', False),
        (f'{EACH}git = "f?rev={SHA}"\n', False),
        (f'{EACH}name = "nemik"\ngit = 3\n', False),
        (f"{EACH}{NEMIK}", True),
        (f'{EACH}name = "nemik"\ngit = "f"\n{EACH}{NEMIK}', True),
    ],
)
def test_a_receipt_of_another_form_names_no_commit_and_raises_nothing(
    text: str, named: object, tmp_path: Path
) -> None:
    """nemik:W3304: each value is asked what it is first; a later requirement may name it."""
    receipt = tmp_path / "uv-receipt.toml"
    receipt.write_text(text)
    assert isinstance(installed(receipt), Named) is named


def test_the_receipt_names_the_installed_commit(tmp_path: Path) -> None:
    """The receipt names the installed commit."""
    receipt = tmp_path / "uv-receipt.toml"
    receipt.write_text(
        "[tool]\n"
        f'requirements = [{{ name = "nemik", git = "file:///x/nemik?rev={SHA}" }}]\n'
    )
    commit = installed(receipt)
    assert isinstance(commit, Named)
    assert commit.sha == SHA


def test_no_receipt_or_another_tool_is_not_an_install(tmp_path: Path) -> None:
    """No receipt and another tool's receipt each say why no commit is named."""
    absent = installed(tmp_path / "absent.toml")
    assert isinstance(absent, Unnamed)
    other = tmp_path / "uv-receipt.toml"
    other.write_text('[tool]\nrequirements = [{ name = "ruff" }]\n')
    without = installed(other)
    assert isinstance(without, Unnamed)
    assert absent.why != without.why
