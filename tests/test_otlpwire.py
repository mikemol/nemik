# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2567: the in-tree OTLP gauge encoder writes the library's bytes.

mikemol.otlp builds the request from generated protobuf classes. nemik.otlpwire writes the same
wire bytes by hand so waitemit can compile under Codon; this holds the two equal for a table of
readings, including the proto3 defaults a hand encoder gets wrong (empty unit, empty label value,
zero value, negative integer, double, and a time of zero), and holds `double_bits` equal to struct.
"""

import struct

from mikemol.otlp.metrics import Resource, Sample, gauges

from nemik import otlpwire, waitemit

RESOURCE = Resource("nemik-waitemit", "nemik", "luthen", "")
READINGS = (
    Sample("nemik_wait_age", 5, 1_700_000_000_000_000_000, {"repo": "nemik"}, "s"),
    Sample(
        "nemik_wait_age", 0, 1_700_000_000_000_000_001, {"repo": "mtools", "kind": ""}
    ),
    Sample("nemik_wake_required", -3, 7, {}),
    Sample("nemik_ratio", 0.25, 1_700_000_000_000_000_002, {"repo": "é"}, "1"),
    Sample("nemik_ratio", 0.0, 0, None),
    Sample("nemik_ratio", -3.5e-310, 5, {"repo": "subnormal"}),
    Sample("nemik_ratio", 1.7e300, 5, {"repo": "huge"}),
    Sample("nemik_big", 2**40, 2**62, {"a": "b" * 200}, "{card}"),
)
DOUBLES = (0.0, -0.0, 1.0, -1.0, 0.1, 0.25, 2.5, 1e-310, -3.5e-310, 5e-324, 1.7e300)


def test_waitemit_payload_equals_the_library() -> None:
    """Hold waitemit.payload, now written by otlpwire, to the protobuf library's bytes."""
    readings = list(READINGS)
    expected = gauges(RESOURCE, readings).SerializeToString()
    assert waitemit.payload(RESOURCE, readings) == expected


def _series(
    readings: tuple[Sample, ...],
) -> list[tuple[str, str, list[tuple[int, int, int, float, dict[str, str]]]]]:
    """Group the readings by name, in first-seen order, as the library does.

    Args:
        readings: The samples.

    Returns:
        One `(name, unit, readings)` per name.

    """
    groups: dict[str, list[Sample]] = {}
    for sample in readings:
        groups.setdefault(sample.name, []).append(sample)
    return [
        (
            name,
            group[0].unit,
            [
                (
                    s.time_ns,
                    otlpwire.WHOLE if isinstance(s.value, int) else otlpwire.REAL,
                    int(s.value),
                    float(s.value),
                    {k: str(v) for k, v in (s.labels or {}).items()},
                )
                for s in group
            ],
        )
        for name, group in groups.items()
    ]


def _mine(readings: tuple[Sample, ...]) -> bytes:
    """Encode the readings with the in-tree encoder.

    Args:
        readings: The samples.

    Returns:
        The request bytes.

    """
    return otlpwire.gauges(
        RESOURCE.service_name,
        RESOURCE.service_namespace,
        RESOURCE.host_name,
        RESOURCE.service_version,
        _series(readings),
    )


def test_the_whole_table_equals_the_library() -> None:
    """Encode every reading in one request and compare bytes."""
    assert _mine(READINGS) == gauges(RESOURCE, READINGS).SerializeToString()


def test_each_reading_alone_equals_the_library() -> None:
    """Encode each reading alone, so a default in one cannot hide behind another."""
    mismatched = [
        s.name + str(s.value)
        for s in READINGS
        if _mine((s,)) != gauges(RESOURCE, [s]).SerializeToString()
    ]
    assert mismatched == []


def test_a_resource_with_a_version_equals_the_library() -> None:
    """Fill the version attribute, which the table leaves empty."""
    resource = Resource("svc", "ns", "host", "abc123")
    mine = otlpwire.gauges("svc", "ns", "host", "abc123", _series(READINGS))
    assert mine == gauges(resource, READINGS).SerializeToString()


def test_double_bits_equal_struct() -> None:
    """Read the binary64 pattern of normal, subnormal, negative and signed-zero doubles."""
    wrong = [
        d
        for d in DOUBLES
        if otlpwire.double_bits(d) != int.from_bytes(struct.pack("<d", d), "little")
    ]
    assert wrong == []


def test_varint_spells_the_boundaries() -> None:
    """Pin the base-128 edges: one byte to 127, two from 128."""
    assert otlpwire.varint(0) == b"\x00"
    assert otlpwire.varint(127) == b"\x7f"
    assert otlpwire.varint(128) == b"\x80\x01"
    assert otlpwire.varint(300) == b"\xac\x02"
