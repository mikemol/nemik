# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2208: the package that is installed is src/nemik, file for file and byte for byte.

nemik:W103 has the tests run on what is installed. A narrow test imports nemik from the source, and
that is a test of what is installed because, and as long as, this holds.
"""

import os
from pathlib import Path

import nemik

SOURCE = Path(__file__).resolve().parents[1] / "src" / "nemik"


def _files(package: Path) -> dict[str, bytes]:
    """Read every file of a package, but for the interpreter's own caches.

    Returns:
        The bytes by path.

    """
    return {
        path.relative_to(package).as_posix(): path.read_bytes()
        for path in sorted(package.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_the_installed_package_is_the_source() -> None:
    """No file more, none less, and no byte changed on the way into the venv."""
    installed = Path(str(nemik.__file__)).parent
    if "TEST_SRCDIR" in os.environ:
        # under bazel they are two copies; an editable install (the image) has the source alone
        assert installed != SOURCE
        assert "site-packages" in installed.parts
    here, there = _files(SOURCE), _files(installed)
    assert "__init__.py" in here
    assert sorted(there) == sorted(here)
    assert [name for name in here if here[name] != there[name]] == []


def test_a_file_changed_added_or_gone_is_seen(tmp_path: Path) -> None:
    """The reader sees each, and passes over a cache."""
    (tmp_path / "a.py").write_text("A = 1\n", encoding="utf-8")
    before = _files(tmp_path)
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "a.pyc").write_bytes(b"0")
    assert _files(tmp_path) == before
    (tmp_path / "a.py").write_text("A = 2\n", encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "b.toml").write_text("", encoding="utf-8")
    after = _files(tmp_path)
    assert sorted(after) == ["a.py", "data/b.toml"]
    assert after["a.py"] != before["a.py"]
