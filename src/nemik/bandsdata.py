# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2870: the urgency bands of data/bands.toml as typed constants Codon reads.

`tomllib` is a Codon wall (codon-baseline.json), so a reader that parses the TOML at run time can
never compile. These constants are the same data in a form that does: plain lists and dicts, no
dataclass, union or frozenset. tests/test_bandsdata.py holds them equal to the packaged TOML, so
editing bands.toml without this file fails a test, and this file is not a second source of truth.
"""

ORDER: list[str] = [
    "gate-repair",
    "velocity",
    "critical",
    "high",
    "elevated",
    "normal",
    "low",
]
UNSCORED: str = "normal"
UNMATCHED: str = "normal"
GATE: list[str] = ["gate-repair"]
TAG: dict[str, str] = {"gate-repair": "gate-repair", "velocity": "velocity"}
RULES: dict[str, list[dict[str, list[str]]]] = {
    "critical": [
        {"R": ["H"], "S": ["C"], "I": ["L", "H"]},
        {"R": ["H"], "S": ["C"], "C": ["L", "H"]},
        {"R": ["H"], "S": ["C"], "A": ["L", "H"]},
        {"R": ["H"], "I": ["H"]},
        {"E": ["Y"], "C": ["H"]},
    ],
    "high": [
        {"R": ["C"], "I": ["L", "H"]},
        {"R": ["C"], "A": ["L", "H"]},
        {"S": ["C"]},
        {"C": ["H"]},
        {"I": ["H"]},
        {"R": ["H"], "A": ["H"]},
    ],
    "elevated": [
        {"R": ["T"]},
        {"A": ["H"]},
        {"R": ["H"]},
        {"R": ["C"]},
    ],
    "low": [
        {"R": ["L"], "C": ["N"], "I": ["N"], "A": ["N"]},
    ],
}
GUARANTEE_FLOOR: str = "critical"
POLICY_CLASS: str = "trust-boundary"
POLICY_TAG: str = "trust-boundary"
POLICY_VECTOR: list[dict[str, list[str]]] = [{"S": ["C"]}]
