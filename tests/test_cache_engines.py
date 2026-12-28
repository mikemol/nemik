# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1784: the build cache's stamp names the engines' versions, as each engine says it."""

from importlib.metadata import version

import pytest

from nemik import cachestore


def test_each_engine_says_the_version_that_is_installed() -> None:
    """The oracle is importlib.metadata: an engine that misstates itself would keep a cache."""
    assert [name for name, _ in cachestore.ENGINES] == ["pyshacl", "rdflib"]
    for name, said in cachestore.ENGINES:
        assert said == version(name)


@pytest.mark.parametrize("moved", [0, 1])
def test_another_version_of_either_engine_makes_another_stamp(
    moved: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What an older engine computed is a cold start, never served."""
    before = cachestore.stamp()
    engines = list(cachestore.ENGINES)
    engines[moved] = (engines[moved][0], "0.0.1")
    monkeypatch.setattr(cachestore, "ENGINES", engines)
    assert cachestore.stamp() != before
