# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1129: a required fall clamped to the value is not a reset; a restored one is silent."""

import hashlib
from pathlib import Path

from nemik.pacerun import resets_of

FIXTURES = Path(__file__).parent / "fixtures" / "pace"
RESTORED = FIXTURES / "required-restored.jsonl"
CLAMPED = FIXTURES / "required-clamped.jsonl"
MYPY = "nemik\nmypy-baseline.json"
# nemik:W3232: the git blob ids that luthen-observability's copies are pinned to
COPIED = {
    "required-clamped.jsonl": "6fdec64220454171f8241bd43064832cae28c1f6",
    "required-decrease.jsonl": "032554461e98d641caa12e53ca4b309035be1bd3",
    "required-restored.jsonl": "c9f5923607fe5f1a32fac6f4896c8ae5ec5fb79b",
    "required-rises.jsonl": "e0140a21da9de2b676fc2b23cc369dbe07c21c8f",
}


def test_a_requirement_that_fell_and_was_restored_is_silent() -> None:
    """Mypy 2,2,1,1,2 ends where it began: the restored floor is not a reset."""
    assert resets_of(RESTORED.read_text(encoding="utf-8")) == []


def test_a_requirement_clamped_to_the_value_is_not_a_reset_but_a_loss_is() -> None:
    """Panflute 6 to 1 with the value at 1 is the clamp (W1105); mypy 2 to 1 at 296 is a reset."""
    assert resets_of(CLAMPED.read_text(encoding="utf-8")) == [MYPY]


def test_the_series_that_luthen_copies_are_the_ones_it_has() -> None:
    """Its alert's test reads its own copies and never this tree: a change here is silent there."""
    found: dict[str, str] = {}
    for path in FIXTURES.glob("required-*.jsonl"):
        held = path.read_bytes()
        blob = b"blob %d\0" % len(held) + held
        found[path.name] = hashlib.sha1(blob, usedforsecurity=False).hexdigest()
    assert found == COPIED, (
        "tell luthen-observability, which copies these into alerts/tests/nemik, then change COPIED"
    )
