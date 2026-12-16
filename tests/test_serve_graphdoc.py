# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W3041: the static build reads graph.json as an object, or refuses, without typing.cast."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from nemik import serve

if TYPE_CHECKING:
    from pathlib import Path


def _model(*_args: object, **_kwargs: object) -> object:
    return object()


def _no_findings(_name: str, _doc: object) -> list[str]:
    return []


def _the_documents(graph: object) -> object:
    def documents(*_args: object, **_kwargs: object) -> dict[str, object]:
        return {"graph.json": graph}

    return documents


def _keep(docs: dict[str, object], _refs: object) -> dict[str, object]:
    return docs


@pytest.mark.parametrize("graph", [[], "graph", 5, None])
def test_a_graph_document_that_is_not_an_object_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, graph: object
) -> None:
    """A graph.json that is not an object raises TypeError before anything is written."""
    monkeypatch.setattr(serve, "Model", _model)
    monkeypatch.setattr(serve, "static_data", _the_documents(graph))
    monkeypatch.setattr(serve, "apply", _keep)
    monkeypatch.setattr(serve, "unmanifested", _no_findings)
    out = tmp_path / "out"
    with pytest.raises(TypeError, match=r"graph\.json is a"):
        serve.build_static_unscoped(tmp_path, out, None, private=True)
    assert not out.exists()
