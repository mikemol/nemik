# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2360: the landing forecast as series, from the store's exports and nothing else."""

from typing import TYPE_CHECKING

from nemik import hostroot_cli
from nemik.costseries import HELP, UNMEASURED, cost_lines, one_each, readings_of
from nemik.landcost import FEWEST

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

HOUR = 3600


def _series(name: str, labels: str, samples: list[tuple[int, float]]) -> str:
    """Write one series as the store exports it.

    Returns:
        The line; the samples' times are in seconds and are written in milliseconds.

    """
    values = [value for _, value in samples]
    stamps = [when * 1000 for when, _ in samples]
    metric = f'{{"__name__": "{name}"{labels}}}'
    return f'{{"metric": {metric}, "values": {values}, "timestamps": {stamps}}}'


def _landed(repo: str, times: list[int]) -> str:
    labels = f', "repo": "{repo}", "ratchet": "r.json", "stage": "landed"'
    return _series("mikemol.ratchet.value", labels, [(at, 1.0) for at in times])


def _spent(repo: str, samples: list[tuple[int, float]]) -> str:
    labels = f', "repo": "{repo}", "target": "//:t"'
    return _series("mikemol.gate.target.cpu.seconds", labels, samples)


def _samples(lines: list[str]) -> list[str]:
    return [line for line in lines if not line.startswith("#")]


def test_a_repo_with_landings_enough_has_every_family() -> None:
    """Eight landings of 10 and one of 14: 10 was forecast, 4 off, and 10 is the next forecast."""
    times = [HOUR * n for n in range(1, FEWEST + 2)]
    costs = [10.0] * FEWEST + [14.0]
    spent = [(at - 5, cost) for at, cost in zip(times, costs, strict=True)]
    lines = cost_lines(_landed("a", times), _spent("a", spent))
    assert _samples(lines) == [
        'nemik_landing_cost_forecast_cpu_seconds{repo="a"} 10.0',
        'nemik_landing_cost_error_cpu_seconds{repo="a"} 4.0',
        'nemik_landing_cost_typical_miss_cpu_seconds{repo="a"} 4.0',
        'nemik_landings_unmeasured{repo="a"} 0',
        f'nemik_landing_measured_timestamp_seconds{{repo="a"}} {times[-1]}',
    ]


def test_each_family_has_its_help_and_type_ahead_of_its_samples_together() -> None:
    """Prometheus text wants a family in one group, so two repos' samples stand side by side."""
    landed = "\n".join([_landed("a", [HOUR]), _landed("b", [HOUR])])
    spent = "\n".join([_spent("a", [(HOUR, 1.0)]), _spent("b", [(HOUR, 1.0)])])
    lines = cost_lines(landed, spent)
    assert lines[:4] == [
        f"# HELP {UNMEASURED} {HELP[UNMEASURED]}",
        f"# TYPE {UNMEASURED} gauge",
        f'{UNMEASURED}{{repo="a"}} 0',
        f'{UNMEASURED}{{repo="b"}} 0',
    ]


def test_too_few_landings_give_no_forecast_and_an_unmeasured_one_is_counted() -> None:
    """MUTANT: an unmeasured landing as a cost of 0 would leave the count at 0 here."""
    landed = _landed("a", [HOUR, 2 * HOUR, 3 * HOUR])
    lines = cost_lines(landed, _spent("a", [(HOUR - 5, 7.0), (3 * HOUR - 5, 7.0)]))
    assert _samples(lines) == [
        'nemik_landings_unmeasured{repo="a"} 1',
        f'nemik_landing_measured_timestamp_seconds{{repo="a"}} {3 * HOUR}',
    ]


def test_landings_from_before_the_first_reading_are_not_unmeasured() -> None:
    """The runs of one repo began to send later than its landing clock did."""
    landed = _landed("a", [HOUR, 2 * HOUR, 9 * HOUR])
    lines = cost_lines(landed, _spent("a", [(9 * HOUR - 5, 7.0)]))
    assert 'nemik_landings_unmeasured{repo="a"} 0' in lines


def test_a_repo_that_sent_no_cost_has_no_line() -> None:
    """Nothing is known of it, which is not a cost of nothing; so with no repo, no line at all."""
    lines = cost_lines(_landed("quiet", [HOUR]), _spent("a", [(HOUR, 1.0)]))
    assert not [line for line in lines if "quiet" in line]
    assert cost_lines(_landed("quiet", [HOUR]), "") == []


def test_the_samples_of_one_landing_are_one_landing() -> None:
    """A landing sends a sample per ratchet, some seconds apart, and the next comes much later."""
    assert one_each([5_000_900, 5_000_000, 5_012_000, 9_000_000]) == [5012, 9000]


def test_every_series_of_a_repo_is_read_and_a_broken_line_is_left_out() -> None:
    """One series per target, whole and broken numbers alike."""
    text = "\n".join(
        [
            _spent("a", [(1, 2.5)]),
            _spent("a", [(2, 3)]),
            _series("mikemol.gate.target.cpu.seconds", "", [(3, 9.0)]),
            "not json",
            "[]",
            "",
        ]
    )
    assert readings_of(text) == {"a": [(1, 2.5), (2, 3.0)]}


def test_the_command_asks_for_both_exports_and_prints_the_families(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """nemik-hostroot --landing-cost, whose print is all that the relay reads."""
    asked: list[str] = []

    def answer(match: str, root: Path) -> str:
        asked.append(f"{match} {root}")
        cost = "gate.target" in match
        return _spent("a", [(HOUR, 7.0)]) if cost else _landed("a", [HOUR])

    monkeypatch.setattr(hostroot_cli, "vm_export", answer)
    assert hostroot_cli.main(["--root", str(tmp_path), "--landing-cost"]) == 0
    assert asked == [
        f'{{__name__="mikemol.ratchet.value",stage="landed"}} {tmp_path}',
        f'{{__name__="mikemol.gate.target.cpu.seconds"}} {tmp_path}',
    ]
    assert 'nemik_landings_unmeasured{repo="a"} 0' in capsys.readouterr().out


def test_a_store_that_does_not_answer_prints_nothing_and_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """MUTANT: status 0 with no line would have the relay read that nothing is wrong."""

    def refuse(*_asked: object) -> str:
        message = "no store"
        raise OSError(message)

    def empty(*_asked: object) -> str:
        return ""

    line = ["--root", str(tmp_path), "--landing-cost"]
    cases = [(refuse, "not read: no store"), (empty, "holds no cost")]
    for export, reason in cases:
        monkeypatch.setattr(hostroot_cli, "vm_export", export)
        assert hostroot_cli.main(line) == 1
        said = capsys.readouterr()
        assert not said.out
        assert reason in said.err
