# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2792: a fall only a gate saw is not the repo's value until a landing confirms it."""

import json

from nemik.ratchetseries import export_series

FIRST_GATE = 1_000_000  # ms
SECOND_GATE = 2_000_000
LANDING = 3_000_000
WITHDRAWN_GATE = 4_000_000
NEXT_LANDING = 5_000_000


def _line(value: int, at: int, stage: str = "") -> str:
    """Write one export line: one sample of repo `r`'s ratchet `a.json`.

    Returns:
        The line, newline-terminated.

    """
    metric = {"repo": "r", "ratchet": "a.json"}
    if stage:
        metric["stage"] = stage
    row = {"metric": metric, "values": [value], "timestamps": [at]}
    return json.dumps(row) + "\n"


def _values(*lines: str) -> list[int]:
    """Read the one ratchet's value list out of the lines.

    Returns:
        The values, oldest first.

    """
    return export_series("".join(lines))[0][2]


def test_a_withdrawn_gates_fall_does_not_count() -> None:
    """mtools:W3470: gate 1, 1, 0 with one landing at 1 leaves the value at 1."""
    got = _values(
        _line(1, FIRST_GATE),
        _line(1, SECOND_GATE),
        _line(1, LANDING, stage="landed"),
        _line(0, WITHDRAWN_GATE),
    )
    assert got == [1, 1, 1]


def test_a_landing_at_the_same_count_confirms_the_fall() -> None:
    """The gate's fall counts once a later landing says the same number."""
    got = _values(
        _line(1, LANDING, stage="landed"),
        _line(0, WITHDRAWN_GATE),
        _line(0, NEXT_LANDING, stage="landed"),
    )
    assert got == [1, 0, 0]


def test_a_lower_landing_confirms_the_fall_so_a_missed_emit_heals() -> None:
    """A landing that sent nothing is covered by the next one, at that count or lower."""
    got = _values(
        _line(3, LANDING, stage="landed"),
        _line(2, WITHDRAWN_GATE),
        _line(1, NEXT_LANDING, stage="landed"),
    )
    assert got == [3, 2, 1]


def test_a_higher_landing_does_not_confirm_the_fall() -> None:
    """A later landing above the gate's number says the fall never landed."""
    got = _values(
        _line(3, LANDING, stage="landed"),
        _line(1, WITHDRAWN_GATE),
        _line(2, NEXT_LANDING, stage="landed"),
    )
    assert got == [3, 2]


def test_a_ratchet_with_no_landed_sample_is_read_as_before() -> None:
    """A repo that never sends stage=landed has nothing to confirm against."""
    assert _values(_line(2, FIRST_GATE), _line(1, SECOND_GATE)) == [2, 1]


def test_samples_older_than_the_first_landed_one_are_kept() -> None:
    """History from before the landed emit existed stays as it was."""
    got = _values(
        _line(5, FIRST_GATE),
        _line(4, SECOND_GATE),
        _line(4, LANDING, stage="landed"),
    )
    assert got == [5, 4, 4]


def test_a_gate_rise_is_still_read() -> None:
    """Only a fall waits for a landing."""
    got = _values(_line(1, LANDING, stage="landed"), _line(2, WITHDRAWN_GATE))
    assert got == [1, 2]
