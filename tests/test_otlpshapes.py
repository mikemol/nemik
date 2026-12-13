# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1949: nemik.otlpshapes holds the fields mikemol.otlp.metrics holds."""

from mikemol.otlp import metrics

from nemik import otlpshapes

NAME = "waits"
UNIT = "{tick}"
VALUE = 7
WHEN = 1_700_000_000_000_000_000
LABELS = {"repo": "a", "to": "b"}


def test_a_resource_holds_the_four_attributes_the_library_holds() -> None:
    """The same four names, in the same order, read back."""
    ours = otlpshapes.Resource("svc", "ns", "host", "v1")
    theirs = metrics.Resource("svc", "ns", "host", "v1")
    assert ours.service_name == theirs.service_name
    assert ours.service_namespace == theirs.service_namespace
    assert ours.host_name == theirs.host_name
    assert ours.service_version == theirs.service_version


def test_a_sample_holds_its_fields_and_defaults_its_unit() -> None:
    """Name, value, time, labels and unit are kept; the unit is empty unless given."""
    plain = otlpshapes.Sample(NAME, VALUE, WHEN, LABELS)
    assert plain.name == NAME
    assert plain.value == VALUE
    assert plain.time_ns == WHEN
    assert plain.labels == LABELS
    assert not plain.unit
    assert otlpshapes.Sample(NAME, VALUE, WHEN, LABELS, UNIT).unit == UNIT
