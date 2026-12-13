# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Tests for waitlog: the longest-waiting card per pair as log records (nemik:W886)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nemik import waitlog, waitrows
from nemik.waitlog import ENDPOINT, Oldest, entries, logs_url, requests, speaker

if TYPE_CHECKING:
    from pathlib import Path

NOW = 1_700_000_000_000_000_000
OLDEST: list[Oldest] = [
    ("beta", "alpha", 7, "beta:W5", "alpha:W1"),
    ("gamma", "alpha", 2, "gamma:W9", "alpha:W3"),
]
LOGS_URL = "http://host:9428/insert/opentelemetry/v1/logs"
HERE = speaker("nemik-waits", "nemik", "box", "1.2")


def _endpoints(tmp_path: Path, url: str) -> dict[str, str]:
    path = tmp_path / "endpoints.json"
    path.write_text(f'{{"{ENDPOINT}": "{url}"}}', encoding="utf-8")
    return {"MIKEMOL_ENDPOINTS": str(path)}


def test_a_record_names_the_cards_and_labels_the_repos() -> None:
    """The body carries both cites; the labels carry only the two repos."""
    body, time_ns, severity, labels = entries(OLDEST, NOW)[0]
    assert body == (
        '{"@context": "https://www.w3.org/ns/activitystreams", '
        '"actor": "urn:nemik:beta", '
        '"content": "beta:W5 has waited 7 ticks on alpha:W1", '
        f'"id": "urn:nemik:wait:beta/W5/alpha/W1/{NOW}", '
        '"object": "urn:nemik:beta/W5", '
        '"target": "urn:nemik:alpha/W1", '
        '"type": "Update"}'
    )
    assert labels == {"waiter": "beta", "blocker": "alpha"}
    assert time_ns == NOW
    assert severity == "INFO"


def test_nothing_waiting_builds_no_request() -> None:
    """No pair means no request body."""
    assert requests([], NOW, HERE) == []


def test_one_request_per_pair_carries_the_cites_and_the_host() -> None:
    """Each request holds one pair's cites and the host name the shell read."""
    built = requests(OLDEST, NOW, HERE)
    assert len(built) == len(OLDEST)
    assert b"beta:W5" in built[0]
    assert b"gamma:W9" in built[1]
    assert b"box" in built[0]


def test_the_url_is_the_stores_logs_path(tmp_path: Path) -> None:
    """A named endpoint gets luthen's logs path, a trailing slash or none."""
    assert logs_url(_endpoints(tmp_path, "http://host:9428/")) == LOGS_URL
    assert logs_url(_endpoints(tmp_path, "http://host:9428")) == LOGS_URL


def test_an_unnamed_endpoint_is_no_url(tmp_path: Path) -> None:
    """No guessed address: a missing endpoints file gives an empty string."""
    missing = {"MIKEMOL_ENDPOINTS": str(tmp_path / "missing.json")}
    assert not logs_url(missing)


def test_the_oldest_tuple_here_is_the_one_waitrows_reads() -> None:
    """nemik:W2904: waitlog declares the tuple so it need not import waitrows; the two are equal.

    MUTANT: a field added to one declaration and not the other makes the two aliases differ.
    """
    assert waitlog.Oldest == waitrows.Oldest
