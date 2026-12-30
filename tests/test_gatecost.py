# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2334: the gate-cost reader, tested on a recorded response with no live endpoint.

RESPONSE is the shape and first rows `mikemol-otlp query-metrics` printed for repo nemik on
2026-11-28 (the tool resolved `vmsingle-http` from MIKEMOL_ENDPOINTS); nothing here reaches a store.
"""

import pytest

from nemik.gatecost import checked, command, cost_of, cpu_query, parse_cpu

ACTIVE, ADOPTION, AGEING = "//:test_active_card", "//:test_adoption", "//:test_ageing"
UNMEASURED = "//:test_cached_so_absent"
ACTIVE_S, ADOPTION_S, AGEING_S = "83.30000000000001", "75.69999999999997", "41.5"
ONCE, TWICE = "2.5", "5.0"
FAILED = 3


def _line(target: str, seconds: str) -> str:
    """Make one line of the tool's output, as recorded.

    Returns:
        The JSON line.

    """
    stamp = "1795883139"
    return f'{{"metric": {{"target": "{target}"}}, "value": [{stamp}, "{seconds}"]}}'


RESPONSE = "\n".join(
    [_line(ACTIVE, ACTIVE_S), _line(ADOPTION, ADOPTION_S), _line(AGEING, AGEING_S), ""]
)


def test_the_query_selects_the_dotted_series_by_name_for_one_repo() -> None:
    """The series name has dots, so it is matched through __name__, per target, over the window."""
    query = cpu_query("nemik", "7d")
    assert '__name__="mikemol.gate.target.cpu.seconds"' in query
    assert 'repo="nemik"' in query
    assert query.startswith("sum by (target) (sum_over_time(")
    assert query.endswith("[7d]))")


def test_the_command_names_the_tool_and_carries_no_address() -> None:
    """The store is resolved by the tool from its endpoint name, never from a port in this code."""
    argv = command("nemik", "30d")
    assert argv[:2] == ["mikemol-otlp", "query-metrics"]
    assert argv[2] == cpu_query("nemik", "30d")
    assert "--url" not in argv


def test_a_recorded_response_reads_to_cpu_seconds_per_target() -> None:
    """Each JSON line becomes one target and its seconds; a blank line is skipped."""
    cpu = parse_cpu(RESPONSE)
    assert set(cpu) == {ACTIVE, ADOPTION, AGEING}
    assert cpu[ACTIVE] == pytest.approx(float(ACTIVE_S))
    assert cpu[AGEING] == pytest.approx(float(AGEING_S))


def test_a_target_repeated_in_the_response_adds() -> None:
    """Two rows for one target are two runs' cost."""
    line = _line("//:t", ONCE)
    assert parse_cpu(f"{line}\n{line}\n")["//:t"] == pytest.approx(float(TWICE))


@pytest.mark.parametrize(
    "line",
    [
        '{"metric": {"target": "//:t"}}',
        '{"metric": {"job": "x"}, "value": [1, "2"]}',
        '{"metric": {"target": "//:t"}, "value": [1]}',
    ],
)
def test_a_row_that_is_not_a_target_cpu_row_is_refused(line: str) -> None:
    """A line without a target or a value is a refusal naming the line, not a silent zero."""
    with pytest.raises(ValueError, match="cpu row") as stop:
        parse_cpu(line)
    assert line[:20] in str(stop.value)


def test_a_card_is_told_which_targets_have_no_row_not_given_a_zero() -> None:
    """The cost sums the measured targets and returns the unmeasured ones apart.

    MUTANT: treating a missing target as 0 hides it from the card's list of the unmeasured.
    """
    cpu = parse_cpu(RESPONSE)
    total, missing = cost_of([ACTIVE, UNMEASURED, AGEING], cpu)
    assert total == pytest.approx(float(ACTIVE_S) + float(AGEING_S))
    assert missing == [UNMEASURED]
    none, only = cost_of([UNMEASURED], cpu)
    assert not none
    assert only == [UNMEASURED]


def test_a_tool_that_exits_non_zero_is_an_error_not_an_empty_answer() -> None:
    """An unresolved endpoint name exits non-zero; reading that as no cost would be silent.

    MUTANT: returning the output on a non-zero exit makes every card look free.
    """
    argv = command("nemik", "7d")
    with pytest.raises(RuntimeError, match="query-metrics exited 3") as stop:
        checked(argv, FAILED, "", "no endpoint named vmsingle-http\n")
    assert "vmsingle-http" in str(stop.value)
    assert checked(argv, 0, RESPONSE, "") == RESPONSE
