# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1952: the in-tree OTLP log encoder writes the library's bytes.

mikemol.otlp.logs builds an ExportLogsServiceRequest from generated protobuf classes;
nemik.otlpwire writes the same bytes by hand so waitlog can compile under Codon. The table holds
the proto3 defaults a hand encoder gets wrong: a time of zero, an empty body, an empty label
value, no labels, and each of the three severities.
"""

import pytest
from mikemol.otlp.logs import Entry, request
from mikemol.otlp.metrics import Resource

from nemik import otlpwire

RESOURCE = Resource("nemik-waitlog", "nemik", "luthen", "")
TIME = 1_700_000_000_000_000_000
NUMBERS = {"INFO": 9, "WARN": 13, "ERROR": 17}
ENTRIES = (
    Entry("a plain record", TIME, "INFO", {"waiter": "nemik", "blocker": "mtools"}),
    Entry("", TIME, "WARN", {"k": ""}),
    Entry("no labels", TIME, "ERROR", None),
    Entry("zero time", 0, "INFO", {}),
    Entry('{"type": "Update", "content": "é"}', 2**62, "INFO", {"b": "x" * 200}),
)


def _mine(entry: Entry, resource: Resource = RESOURCE) -> bytes:
    """Encode one entry with the in-tree encoder.

    Returns:
        The request bytes.

    """
    labels = {k: str(v) for k, v in (entry.labels or {}).items()}
    record = otlpwire.log_record(entry.body, entry.time_ns, entry.severity, labels)
    return otlpwire.logs(
        resource.service_name,
        resource.service_namespace,
        resource.host_name,
        resource.service_version,
        record,
    )


def test_each_entry_equals_the_library() -> None:
    """Encode each record alone, so a default in one cannot hide behind another."""
    mismatched = [
        entry.body
        for entry in ENTRIES
        if _mine(entry) != request(RESOURCE, entry).SerializeToString()
    ]
    assert mismatched == []


def test_a_resource_with_a_version_equals_the_library() -> None:
    """Fill the version attribute, which the table leaves empty."""
    resource = Resource("svc", "ns", "host", "abc123")
    entry = ENTRIES[0]
    assert _mine(entry, resource) == request(resource, entry).SerializeToString()


def test_the_severity_numbers_and_the_refusal_match_the_library() -> None:
    """INFO, WARN and ERROR are numbered; any other text is a ValueError as in the library."""
    for name, number in NUMBERS.items():
        assert otlpwire.severity_number(name) == number
    with pytest.raises(ValueError, match="unknown severity"):
        otlpwire.severity_number("DEBUG")
    with pytest.raises(ValueError, match="unknown severity"):
        request(RESOURCE, Entry("x", TIME, "DEBUG"))
