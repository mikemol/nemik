# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W501: a waypoint's witness may be a bare PromQL expression, as --wait has always read one.

luthen-observability:W1054 stores its executor-load witness as one PromQL string; a Rego wrapper
with its
escaped label quotes was the error-prone step nobody should write by hand. A bare PromQL holds while
its
instant query returns a sample (the PromQL meaning of a comparison), is false on an empty result,
and is
undefined when the probe cannot answer: unknown is never false.
"""

import json
from typing import TYPE_CHECKING

import pytest

from nemik import witnesses
from nemik.witnesses import (
    is_rego,
    open_witnesses,
    poller,
    promql_poll,
    rego_poll,
    witness,
)

if TYPE_CHECKING:
    from pathlib import Path

# luthen-observability:W1054's witness, verbatim
EXECUTOR_LOAD = (
    '(sum(rate(container_cpu_usage_seconds_total{namespace="buildbuddy",'
    'pod=~"buildbuddy-executor-.*",container="executor"}[5m])) > '
    "quantile_over_time(0.9, sum(rate(container_cpu_usage_seconds_total{"
    'namespace="buildbuddy",pod=~"buildbuddy-executor-.*",container="executor"}[5m]))[7d:5m])) '
    'and on() (max(kube_pod_container_resource_limits{namespace="buildbuddy",'
    'pod=~"buildbuddy-executor-.*",resource="cpu"}) < 24)'
)


def _answer(
    monkeypatch: pytest.MonkeyPatch, result: list[object] | None
) -> list[dict[str, str]]:
    """Make the VictoriaMetrics probe answer `result` (None: unreachable) and return the queries.

    Returns:
        The list that each query's parameters are appended to.

    """
    asked: list[dict[str, str]] = []

    def get(_env: str, _path: str, params: dict[str, str]) -> str | None:
        asked.append(params)
        if result is None:
            return None
        answer: dict[str, object] = {"status": "success", "data": {"result": result}}
        return json.dumps(answer)

    monkeypatch.setattr(witnesses, "_get", get)
    return asked


def test_a_sample_means_the_witness_holds(monkeypatch: pytest.MonkeyPatch) -> None:
    """A sample means the witness holds."""
    asked = _answer(monkeypatch, [{"value": [1, "31.5"]}])
    verdict, doc, missing = witness(EXECUTOR_LOAD)
    assert (verdict, missing) == ("true", [])
    assert doc["promql"] == {EXECUTOR_LOAD: {"values": [31.5], "empty": False}}
    assert asked == [{"query": EXECUTOR_LOAD}], (
        "the expression went to the probe unchanged"
    )


def test_an_empty_result_means_not_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    """An empty result means not yet."""
    _answer(monkeypatch, [])
    verdict, doc, _ = witness(EXECUTOR_LOAD)
    assert verdict == "false"
    assert doc["promql"] == {EXECUTOR_LOAD: {"values": [], "empty": True}}


def test_an_unreachable_probe_is_undefined_never_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreachable probe is undefined never false."""
    _answer(monkeypatch, None)
    verdict, _, missing = witness(EXECUTOR_LOAD)
    assert verdict == "undefined"
    assert missing == [f'promql["{EXECUTOR_LOAD}"]']


def test_what_is_rego_and_what_is_promql() -> None:
    """What is rego and what is promql."""
    assert is_rego('input.file["/x"].exists')
    assert is_rego(
        'time.parse_rfc3339_ns(input.now) >= time.parse_rfc3339_ns("2026-10-01T00:00:00Z")'
    )
    assert not is_rego(EXECUTOR_LOAD)
    assert not is_rego("up == 0")
    assert not is_rego('rate(http_requests_total{job="input"}[5m]) > 1')


def test_wait_and_the_queue_choose_the_same_evaluator() -> None:
    """Wait and the queue choose the same evaluator."""
    assert poller(EXECUTOR_LOAD).__qualname__ == promql_poll(EXECUTOR_LOAD).__qualname__
    time_witness = (
        "time.parse_rfc3339_ns(input.now) >= "
        'time.parse_rfc3339_ns("2026-10-01T00:00:00Z")'
    )
    # a time witness names no observer fact but is Rego: it used to be sent to the PromQL probe
    assert poller(time_witness).__qualname__ == rego_poll(time_witness).__qualname__


@pytest.mark.parametrize(
    ("field", "value", "said"),
    [
        ("witness", ["up == 0"], "witness is no text"),
        ("witness", {"query": "up == 0"}, "witness is no text"),
        ("witness_lang", ["promql"], "witness_lang is no text"),
        ("status", 1, "status is no text"),
        ("blocked_on", "a:W10", "blocked_on is no list of texts"),
        ("blocked_on", ["a:W1", 2], "blocked_on is no list of texts"),
        ("symbol", None, "it has no symbol"),
    ],
)
def test_a_card_with_a_field_of_another_kind_is_refused_and_named(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    field: str,
    value: object,
    said: str,
) -> None:
    """nemik:W3368: it is not written out as a text and judged, and the cards beside it are read."""
    good: dict[str, object] = {
        "symbol": "W1",
        "status": "blocked",
        "blocked_on": ["a:W1"],
        "witness": "up == 0",
    }
    bad: dict[str, object] = {**good, "symbol": "W2", field: value}
    payload: dict[str, object] = {"waypoints": [bad, good]}
    queue = tmp_path / "b" / "paths-forward.json"
    queue.parent.mkdir()
    queue.write_text(json.dumps(payload))
    found = [(sym, query) for _, _, sym, query, _ in open_witnesses(tmp_path)]
    assert found == [("W1", "up == 0")]
    assert witnesses.waiters(tmp_path, "a", "W1") == {"b": ["W1"]}
    told = capsys.readouterr().err.splitlines()
    assert [line.startswith("UNREADABLE b: card ") for line in told] == [True, True]
    assert all(line.endswith(said) for line in told)


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"waypoints": {"W1": {}}}'])
def test_a_text_that_holds_no_queue_is_named(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    """nemik:W3368: a queue that cannot be read is not one with no witness in it."""
    queue = tmp_path / "b" / "paths-forward.json"
    queue.parent.mkdir()
    queue.write_text(text)
    assert open_witnesses(tmp_path) == []
    assert capsys.readouterr().err.startswith("UNREADABLE b: ")


def test_the_queue_scan_finds_a_bare_promql_witness(tmp_path: Path) -> None:
    """The queue scan finds a bare promql witness."""
    queue = tmp_path / "luthen-observability" / "paths-forward.json"
    queue.parent.mkdir()
    payload: dict[str, object] = {
        "waypoints": [
            {"symbol": "W1054", "status": "blocked", "witness": EXECUTOR_LOAD},
            {"symbol": "W2", "status": "done", "witness": "up == 0"},
        ]
    }
    queue.write_text(json.dumps(payload))
    found = open_witnesses(tmp_path)
    assert [(repo, sym, query) for repo, _, sym, query, _lang in found] == [
        ("luthen-observability", "W1054", EXECUTOR_LOAD)
    ]
