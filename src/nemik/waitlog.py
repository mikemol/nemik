# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""waitlog: which card has waited longest per pair of repos, as OTLP log records (nemik:W886).

The wait gauges (waitemit) carry the two repos as labels and never a card symbol, since a symbol
would multiply the series. The symbols belong here: one log record per waiting-and-blocking pair
naming the card that has waited longest and the card it waits on, sent to the log store luthen
names `victorialogs-http`, so the dashboard's number links to a card a reader can open.

nemik:W2567: this module imports no mikemol library and takes no function argument. It builds the
request bodies (nemik.otlpwire) and names the store's URL (nemik.endpointurl); the shell, waitemit,
posts them, because the pinned Codon has no `collections.abc` and the post is the library's.
"""

import json

from nemik.endpointurl import base_url
from nemik.otlpshapes import Resource
from nemik.otlpwire import log_record, logs

# nemik:W2904: one pair's longest wait as waitrows reads it from the graph: the waiting repo, the
# blocking repo, the age in seconds, the waiting card and the card it waits on. waitrows declares
# the same tuple (tests/test_waitlog.py holds the two equal): this module cannot import it, because
# waitrows imports the rdflib graph code and this one must not, and a guarded import of it was the
# TYPE_CHECKING wall the pinned Codon refuses.
Oldest = tuple[str, str, int, str, str]
# One log record: the body, the time in Unix nanoseconds, the severity text and the labels.
Record = tuple[str, int, str, dict[str, str]]

ENDPOINT = "victorialogs-http"
LOGS_PATH = "/insert/opentelemetry/v1/logs"
SERVICE = "nemik-waits"
NAMESPACE = "nemik"
CONTEXT = "https://www.w3.org/ns/activitystreams"


def _iri(cite: str) -> str:
    """Name a card by IRI, as the queue graph does.

    Returns:
        `urn:nemik:<repo>/W<n>` for `<repo>:W<n>`.

    """
    repo, _, symbol = cite.partition(":")
    return f"urn:nemik:{repo}/{symbol}"


def activity(
    waiting: str,
    waiting_cite: str,
    ticks: int,
    blocker_cite: str,
    time_ns: int,
) -> str:
    """Word one wait as an ActivityStreams Update (nemik:W944, docs/federation-log.md).

    Args:
        waiting: The waiting card's repo, the actor.
        waiting_cite: The waiting card, `<repo>:W<n>`.
        ticks: How many ticks it has waited.
        blocker_cite: The card it waits on.
        time_ns: When the reading was true, in Unix nanoseconds.

    Returns:
        A JSON object whose id is the pair and the instant, so a re-sent record has the same id,
        and whose `content` is the sentence the record carried before.

    """
    document = {
        "@context": CONTEXT,
        "id": f"urn:nemik:wait:{waiting_cite.replace(':', '/')}/"
        f"{blocker_cite.replace(':', '/')}/{time_ns}",
        "type": "Update",
        "actor": f"urn:nemik:{waiting}",
        "object": _iri(waiting_cite),
        "target": _iri(blocker_cite),
        "content": f"{waiting_cite} has waited {ticks} ticks on {blocker_cite}",
    }
    return json.dumps(document, sort_keys=True)


def entries(oldest: list[Oldest], time_ns: int) -> list[Record]:
    """Write one log record per pair of repos.

    Args:
        oldest: Per pair, the longest-waiting card and its blocker.
        time_ns: When the readings were true, in Unix nanoseconds.

    Returns:
        The records, each `(body, time_ns, "INFO", labels)`: an ActivityStreams Update as the body
        and the two repos as labels.

    """
    return [
        (
            activity(waiting, waiting_cite, ticks, blocker_cite, time_ns),
            time_ns,
            "INFO",
            {"waiter": waiting, "blocker": blocking},
        )
        for waiting, blocking, ticks, waiting_cite, blocker_cite in oldest
    ]


def speaker(service: str, namespace: str, host: str, version: str) -> Resource:
    """Name who is speaking, from the readings the shell took of the host.

    Returns:
        The resource the log requests carry.

    """
    return Resource(service, namespace, host, version)


def requests(oldest: list[Oldest], time_ns: int, resource: Resource) -> list[bytes]:
    """Build one ExportLogsServiceRequest per pair of repos.

    Args:
        oldest: Per pair, the longest-waiting card and its blocker.
        time_ns: When the readings were true, in Unix nanoseconds.
        resource: Who is speaking, with the host name the shell read.

    Returns:
        The serialised requests, in the order of `oldest`; none when nothing waits.

    """
    return [
        logs(
            resource.service_name,
            resource.service_namespace,
            resource.host_name,
            resource.service_version,
            log_record(body, stamp, severity, labels),
        )
        for body, stamp, severity, labels in entries(oldest, time_ns)
    ]


def logs_url(environ: dict[str, str]) -> str:
    """Name the URL the log store takes records at.

    Args:
        environ: The environment the endpoint name resolves through.

    Returns:
        The store's logs URL, or an empty string when the endpoint is unnamed.

    """
    base = base_url(ENDPOINT, environ)
    if not base:
        return ""
    return base.rstrip("/") + LOGS_PATH
