# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1096, W2948: only a process that asks keeps parsed graphs, and nemik-serve asks."""

from typing import TYPE_CHECKING

import pytest

from nemik import adapter, serve

if TYPE_CHECKING:
    from pathlib import Path

LEDGER = '2026-10-05T10:00:00Z  tick  W1  advanced  unblock  "one"\n'
STOPPED = "the test stops the server where it would bind its port"


def test_nothing_is_kept_until_a_process_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A one-shot command holds each graph once; the answer is the same either way."""
    monkeypatch.setattr(adapter, "_KEEP", [False])
    monkeypatch.setattr(adapter, "_PARSED", {})
    path = tmp_path / "ledger"
    path.write_text(LEDGER, encoding="utf-8")
    once, _ = adapter.ledger_graph("a", path)
    assert adapter.parsed_count() == 0
    adapter.keep_parsed()
    kept, _ = adapter.ledger_graph("a", path)
    assert adapter.parsed_count() == 1
    assert set(once) == set(kept)


def test_the_server_asks_before_it_reads_a_queue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MUTANT: a server that does not ask parses every queue again on each rebuild."""

    def bind(*_args: object) -> None:
        raise RuntimeError(STOPPED)

    kept = [False]
    monkeypatch.setattr(adapter, "_KEEP", kept)
    monkeypatch.setattr(serve, "PageServer", bind)
    with pytest.raises(RuntimeError, match=STOPPED):
        serve.main(["--root", str(tmp_path), "--port", "0"])
    assert kept == [True]
