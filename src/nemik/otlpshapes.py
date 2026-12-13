# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W1949: the shapes of an OTLP gauge reading, in tree: who speaks and what was read.

Plain classes for mikemol.otlp.metrics' Resource and Sample, so waitemit and waitlog name a reading
without a mikemol library (docs/waitemit-codon.md, nemik:W2567). nemik.otlpwire turns them into wire
bytes. There is no resource_here: it reads socket.gethostname(), and the Codon census reports no
module named socket, so the caller's shell supplies the host name.
"""


class Resource:
    """Who is speaking: the four attributes the receiver needs to attribute a series."""

    def __init__(
        self,
        service_name: str,
        service_namespace: str,
        host_name: str,
        service_version: str,
    ) -> None:
        """Hold the service, its namespace (the repo), the host and the version."""
        self.service_name = service_name
        self.service_namespace = service_namespace
        self.host_name = host_name
        self.service_version = service_version


class Sample:
    """One reading: the series name, its value, when it was true, its labels and its unit."""

    def __init__(
        self,
        name: str,
        value: float,
        time_ns: int,
        labels: dict[str, str],
        unit: str = "",
    ) -> None:
        """Hold the series name, the value, the time in nanoseconds, the labels and the unit."""
        self.name = name
        self.value = value
        self.time_ns = time_ns
        self.labels = labels
        self.unit = unit
