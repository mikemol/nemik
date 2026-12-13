# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W2567: the OTLP gauge request in protobuf wire format, with no protobuf library.

`mikemol.otlp.metrics.gauges` builds an ExportMetricsServiceRequest from generated message
classes, which Codon cannot import. This module writes the same bytes by hand for the one shape
nemik sends: one resource, one scope, one Metric per name, each a gauge of number points. Field
numbers are those of opentelemetry-proto (common, resource and metrics v1). A test holds the
bytes equal to the library's for a table of readings, so the library stays the oracle.

Proto3 leaves a field out when it holds its default; a oneof member is written even at its
default, which is why an empty string label value still emits its AnyValue. Neither struct nor
a protobuf class is used: a fixed64 is eight shifted bytes, and a double's bits come from frexp.

A reading is a plain tuple, `(time_ns, kind, whole, real, labels)`, because Codon refuses a class
that inherits a tuple class; `kind` is WHOLE or REAL and says which of the two values is sent.
A series is `(name, unit, readings)`.
"""

import math

SCOPE = "mikemol.otlp"
WHOLE = 0
REAL = 1
GROUP = 128
LOW_BITS = 127
BYTE = 255
WORD_BYTES = 8
MANTISSA_BITS = 52
EXPONENT_BIAS = 1023
SIGN_BIT = 63
SUBNORMAL_SCALE = 1022
SEVERITY_INFO = 9
SEVERITY_WARN = 13
SEVERITY_ERROR = 17


def varint(value: int) -> bytes:
    """Spell a non-negative integer in base-128, low group first.

    Args:
        value: The integer, zero or more.

    Returns:
        The bytes.

    """
    out = bytearray()
    rest = value
    while rest >= GROUP:
        out.append((rest & LOW_BITS) | GROUP)
        rest >>= 7
    out.append(rest)
    return bytes(out)


def fixed64(value: int) -> bytes:
    """Spell a 64-bit word little-endian; a negative integer is its two's complement.

    Args:
        value: The integer, shifted as a signed 64-bit word.

    Returns:
        Eight bytes.

    """
    out = bytearray()
    for shift in range(WORD_BYTES):
        out.append((value >> (8 * shift)) & BYTE)
    return bytes(out)


def double_bits(value: float) -> int:
    """Read the IEEE-754 binary64 pattern of a finite double, without struct.

    Args:
        value: The double; infinities and NaN are not sent by nemik and are not handled.

    Returns:
        The 64 bits; the sign bit is the top one.

    """
    negative = value < 0.0 or (not value and math.copysign(1.0, value) < 0.0)
    size = abs(value)
    if not size:
        bits = 0
    else:
        mantissa, exponent = math.frexp(size)
        biased = exponent - 1 + EXPONENT_BIAS
        if biased <= 0:
            bits = int(size * 2.0**SUBNORMAL_SCALE * 2.0**MANTISSA_BITS)
        else:
            fraction = int((mantissa * 2.0 - 1.0) * 2.0**MANTISSA_BITS)
            bits = (biased << MANTISSA_BITS) | fraction
    if negative:
        bits |= 1 << SIGN_BIT
    return bits


def field(number: int, wire: int, body: bytes) -> bytes:
    """Prefix a body with its field key.

    Args:
        number: The field number.
        wire: The wire type, 0 varint, 1 fixed64, 2 length-delimited.
        body: The already-spelled payload.

    Returns:
        The key and the body.

    """
    return varint(number * 8 + wire) + body


def message(number: int, body: bytes) -> bytes:
    """Write a length-delimited field.

    Args:
        number: The field number.
        body: The payload.

    Returns:
        The key, the length and the payload.

    """
    return field(number, 2, varint(len(body)) + body)


def text(number: int, value: str) -> bytes:
    """Write a string field, or nothing when it is empty (the proto3 default).

    Args:
        number: The field number.
        value: The string.

    Returns:
        The field bytes; empty for an empty string.

    """
    if not value:
        return b""
    return message(number, value.encode("utf-8"))


def attributes(pairs: dict[str, str], number: int) -> bytes:
    """Write string attributes in key order, as the library does, so the bytes are deterministic.

    Args:
        pairs: The attributes.
        number: The field number the KeyValues sit under in their parent.

    Returns:
        The concatenated KeyValue fields; each value is a string AnyValue, written even if empty.

    """
    out = bytearray()
    for key in sorted(pairs.keys()):
        any_value = message(1, pairs[key].encode("utf-8"))
        out.extend(message(number, text(1, key) + message(2, any_value)))
    return bytes(out)


def point(reading: tuple[int, int, int, float, dict[str, str]]) -> bytes:
    """Write a NumberDataPoint: time, the value in its own oneof member, then the labels.

    Args:
        reading: `(time_ns, kind, whole, real, labels)`.

    Returns:
        The NumberDataPoint body.

    """
    time_ns, kind, whole, real, labels = reading
    body = bytearray()
    if time_ns != 0:
        body.extend(field(3, 1, fixed64(time_ns)))
    if kind == WHOLE:
        body.extend(field(6, 1, fixed64(whole)))
    else:
        body.extend(field(4, 1, fixed64(double_bits(real))))
    body.extend(attributes(labels, 7))
    return bytes(body)


def metric(
    series: tuple[str, str, list[tuple[int, int, int, float, dict[str, str]]]],
) -> bytes:
    """Write a Metric holding one Gauge.

    Args:
        series: `(name, unit, readings)`.

    Returns:
        The Metric body.

    """
    name, unit, readings = series
    gauge = bytearray()
    for reading in readings:
        gauge.extend(message(1, point(reading)))
    return text(1, name) + text(3, unit) + message(5, bytes(gauge))


def gauges(
    service_name: str,
    service_namespace: str,
    host_name: str,
    service_version: str,
    series: list[tuple[str, str, list[tuple[int, int, int, float, dict[str, str]]]]],
) -> bytes:
    """Write one ExportMetricsServiceRequest carrying every series under one resource.

    Args:
        service_name: The resource's service.name.
        service_namespace: The resource's service.namespace.
        host_name: The resource's host.name.
        service_version: The resource's service.version; may be empty.
        series: One `(name, unit, readings)` per metric name, in the order to send.

    Returns:
        The serialised request.

    """
    resource = attributes(
        {
            "service.name": service_name,
            "service.namespace": service_namespace,
            "host.name": host_name,
            "service.version": service_version,
        },
        1,
    )
    metrics = bytearray()
    for one in series:
        metrics.extend(message(2, metric(one)))
    scoped = message(2, message(1, text(1, SCOPE)) + bytes(metrics))
    return message(1, message(1, resource) + scoped)


def severity_number(severity: str) -> int:
    """Give the OTLP severity number of INFO, WARN or ERROR (nemik:W1952).

    Args:
        severity: The severity text.

    Returns:
        9 for INFO, 13 for WARN, 17 for ERROR.

    Raises:
        ValueError: When the text is none of the three, as the library refuses it.

    """
    if severity == "INFO":
        return SEVERITY_INFO
    if severity == "WARN":
        return SEVERITY_WARN
    if severity == "ERROR":
        return SEVERITY_ERROR
    reason = f"unknown severity {severity!r}; one of ['ERROR', 'INFO', 'WARN']"
    raise ValueError(reason)


def log_record(body: str, time_ns: int, severity: str, labels: dict[str, str]) -> bytes:
    """Write a LogRecord: time, severity number and text, the string body, then the labels.

    Args:
        body: The record's text, a string AnyValue written even when empty.
        time_ns: When it happened, in Unix nanoseconds; left out when zero.
        severity: INFO, WARN or ERROR.
        labels: The record's attributes.

    Returns:
        The LogRecord body.

    """
    out = bytearray()
    if time_ns != 0:
        out.extend(field(1, 1, fixed64(time_ns)))
    out.extend(field(2, 0, varint(severity_number(severity))))
    out.extend(text(3, severity))
    out.extend(message(5, message(1, body.encode("utf-8"))))
    out.extend(attributes(labels, 6))
    return bytes(out)


def logs(
    service_name: str,
    service_namespace: str,
    host_name: str,
    service_version: str,
    record: bytes,
) -> bytes:
    """Write one ExportLogsServiceRequest carrying one LogRecord under one resource.

    Args:
        service_name: The resource's service.name.
        service_namespace: The resource's service.namespace.
        host_name: The resource's host.name.
        service_version: The resource's service.version; may be empty.
        record: The LogRecord body, from log_record.

    Returns:
        The serialised request.

    """
    resource = attributes(
        {
            "service.name": service_name,
            "service.namespace": service_namespace,
            "host.name": host_name,
            "service.version": service_version,
        },
        1,
    )
    scoped = message(2, message(1, text(1, SCOPE)) + message(2, record))
    return message(1, message(1, resource) + scoped)
