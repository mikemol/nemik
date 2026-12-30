# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""Paths-forward queue -> OSLC CM ChangeRequests, read through mtools' own loader.

The adapter never parses the state file itself: `mikemol.pathsforward.store.load` is the one
reader, so schema drift across repos is mtools' problem to absorb, not a second parser's.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

from mikemol.pathsforward import attach, ledger, model, store
from rdflib import RDF, Graph, Literal, URIRef
from rdflib.namespace import DCTERMS, PROV, RDFS, XSD

from nemik import editverbs, index, retroingest, urnbase, warrants, witnessreads
from nemik._typing import TYPE_CHECKING
from nemik.legacyretro import legacy_of

# nemik:W2526: the IRIs live in nemik.vocab as plain strings; nemik.index builds the terms
from nemik.vocab import STATE_NAMES

if TYPE_CHECKING:
    from collections.abc import Callable

BASE = urnbase.BASE  # nemik:W2147: from nemik.urnbase, a pure module; kept here by name


def editable_install(places: list[str]) -> bool:
    """Say whether the installed `nemik` distribution records itself as editable.

    An editable install runs the working tree, not what was installed: a CLI then behaves as
    whatever is checked out at the moment, and Bazel's sandbox cannot see it (nemik:W94, operator
    ruling nemik:W93). Its record is not beside the package, so it is looked for along `places`:
    the first of them that holds an install of nemik answers, whatever a later one says, as it does
    for importlib.metadata, which Codon lacks (nemik:W3298).

    Args:
        places: The directories packages are looked for in, sys.path of a running nemik.

    Returns:
        True when PEP 610's direct_url.json marks that install editable, else False (including
        when it has no such file, or nemik is not installed).

    """
    for place in places:
        for found in Path(place or ".").glob("nemik-*.dist-info"):
            return _marked_editable(found / "direct_url.json")
    return False


def _marked_editable(record: Path) -> bool:
    # PEP 610: a JSON object whose `dir_info` object carries the `editable` flag; anything else is
    # not an editable install, and each step is narrowed from what the next one reads. An install
    # from an index has no such file.
    if not record.is_file():
        return False
    loaded: object = json.loads(record.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return False
    info = loaded.get("dir_info")
    if not isinstance(info, dict):
        return False
    return bool(info.get("editable"))


if editable_install(sys.path):
    sys.stderr.write(
        "nemik: WARNING running from an editable install; "
        "use the built venv: ./setup.sh (bazel build //:.venv)\n"
    )


# nemik:W3263: made in nemik.index, which needs rdflib alone, and kept here by name
OSLC_CM = index.OSLC_CM
OSLC = index.OSLC
NEMIK = index.NEMIK
workstream_uri = index.workstream_uri
waypoint_uri = index.waypoint_uri

STATE = {status: NEMIK[name] for status, name in STATE_NAMES.items()}


def bind(g: Graph) -> Graph:
    """Give the graph nemik's namespace prefixes.

    Returns:
        The same graph, bound.

    """
    g.bind("oslc_cm", OSLC_CM)
    g.bind("oslc", OSLC)
    g.bind("nemik", NEMIK)
    g.bind("dcterms", DCTERMS)
    return g


def resource_uri(repo: str, address: str) -> URIRef:
    """Name an apply resource (a Terraform address such as module.a.b_c.d["k"][0]) by IRI.

    Every character outside the unreserved set is percent-encoded, so the address is one valid IRI
    path segment whatever it holds (brackets, quotes, spaces, slashes), and resource_address gives
    it back exactly (nemik:W461). A card symbol such as W12 has nothing to encode and is unchanged.

    Args:
        repo: The repo whose host root publishes the resource.
        address: The resource's address, as the publisher writes it.

    Returns:
        The resource's IRI under the repo.

    """
    return URIRef(f"{BASE}{repo}/{urnbase.segment(address)}")


def resource_address(uri: str) -> str:
    """Give back the address a resource_uri names.

    Args:
        uri: An IRI resource_uri made.

    Returns:
        The address with its percent-encoding undone.

    """
    return urnbase.text_of(uri.removeprefix(BASE).partition("/")[2])


def _instant(text: str) -> Literal:
    """Type a queue timestamp as xsd:dateTime when it is one, else keep it as written (nemik:W530).

    Args:
        text: The stamp as the queue stores it, normally 2026-10-16T14:02:11Z.

    Returns:
        A typed literal when the text parses as an ISO 8601 instant with an offset, else plain.

    """
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return Literal(text)
    return Literal(text, datatype=XSD.dateTime) if parsed.tzinfo else Literal(text)


def _extended(text: str) -> str:
    """Rewrite the writer's completed stamp in the extended ISO form (nemik:W530).

    Args:
        text: The stamp as the writer stores it, the iCalendar basic form 20261004T205827Z.

    Returns:
        The same instant as 2026-10-04T20:58:27+00:00, or '' when the text is not an instant.

    """
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return ""
    return parsed.isoformat() if parsed.tzinfo else ""


def reference_uri(repo: str, ref: str) -> URIRef:
    """Give a local `W<n>` or a foreign `<repo>:W<n>` (mtools 9236d5e) as a waypoint IRI.

    Returns:
        The foreign repo's waypoint IRI when `ref` is `<repo>:W<n>`, else the waypoint IRI in
        `repo`.

    """
    if foreign := model.foreign_symbol(ref):
        return waypoint_uri(foreign[0], f"W{foreign[1]}")
    return waypoint_uri(repo, ref)


OPERATOR = index.OPERATOR
_SESSION = re.compile(
    r"^(?P<repo>.+)-[0-9a-f]{2}$"
)  # a ListAgents session name: <repo>-<2 hex>
_OPERATOR_WORDS = ("operator", "user", "mikemol", "mike", "human")
# nemik:W553, W555: words that blur the change-lifecycle steps, in a card's next step and in a run
# row's detail. Not strays, by name: rolled out, activation, promoted, pushed.
_STRAYS = re.compile(
    r"\b(?:armed|shipped|host-shipped|takes effect|rides the next apply|deployed"
    r"|live(?!\s+(?:session|sessions|loop|queue|view|reader|data|graph|fleet)))\b",
    flags=re.IGNORECASE,
)


# nemik:W1011 (retro gate G8): evidence that a command was run and what it answered: the word ran or
# executed, an exit status, or a shell prompt line. A handoff to the operator with none of these has
# not been probed locally, which the skill calls evasion.
_PROBE = re.compile(
    r"\bran\b|\bexecuted\b|\bexit(?:ed)?(?:\s+(?:code|status))?\s*\d+|^\s*\$ ",
    flags=re.IGNORECASE | re.MULTILINE,
)


def has_probe(text: str) -> bool:
    """Say whether evidence records an executed probe.

    Returns:
        True when the text says a command ran, gives an exit status, or shows a shell prompt line.

    """
    return _PROBE.search(text) is not None


# nemik:W1263 (github:W76, host retro R96): a card blocked on an 'operator: act' that names a
# root-shaped command carries a line 'apply loop cannot: <reason, card>' saying why the root apply
# loop could not carry it. The line is the exception; its text stays out of the graph, only that
# it is there.
# nemik:W2190: the writer's --evidence-append puts 'YYYY-MM-DDTHH:MM:SSZ: ' before the text and
# joins entries with ' | ', so an excuse appended through it never starts a line. The phrase counts
# at a line start, or at the start of an entry (after ' | '), optionally after that stamp; it still
# does not count in the middle of a sentence.
_ENTRY_START = r"(?:^|\|)[ \t]*(?:\d{4}-\d{2}-\d{2}T[0-9:]+Z:[ \t]*)?"
_APPLY_LOOP_CANNOT = re.compile(
    _ENTRY_START + r"apply loop cannot:\s*\S", flags=re.IGNORECASE | re.MULTILINE
)


def apply_loop_cannot(text: str) -> bool:
    """Say whether evidence has an 'apply loop cannot: <reason>' line.

    Returns:
        True when a line or an entry of the text starts 'apply loop cannot:' (after an optional
        writer timestamp) and gives a reason after it.

    """
    return _APPLY_LOOP_CANNOT.search(text) is not None


# nemik:W2176 (github-cb, operator 2026-11-13): a card blocked on an 'operator: act' that has the
# operator hand-supply a credential carries a line 'no machine-held source: <reason, card>' saying
# why no file or store could supply it. The line is the exception; its text stays out of the graph.
_NO_MACHINE_SOURCE = re.compile(
    _ENTRY_START + r"no machine-held source:\s*\S", flags=re.IGNORECASE | re.MULTILINE
)


def no_machine_source(text: str) -> bool:
    """Say whether evidence has a 'no machine-held source: <reason>' line.

    Returns:
        True when a line or an entry of the text starts 'no machine-held source:' (after an
        optional writer timestamp) and gives a reason after it.

    """
    return _NO_MACHINE_SOURCE.search(text) is not None


def stray_words(text: str) -> list[str]:
    """Find the words in a text that blur the change-lifecycle steps.

    Args:
        text: A card's next step, or a run row's detail.

    Returns:
        The distinct words found, lower-cased and sorted.

    """
    found: list[str] = _STRAYS.findall(text)
    return sorted({word.lower() for word in found})


def resolve_blocker(repo: str, text: str, known: frozenset[str]) -> URIRef | None:
    """Read a free-text blocked_on value as an edge, when it unambiguously names one.

    blocked_on is free text upstream (see the friction report on summit's floor); these are the
    shapes agents actually write, measured 2026-09-25. Anything else stays a literal only.
      W<n>                 a waypoint in the same workstream
      <repo>:W<n>          a waypoint in another workstream (the form ledgers already use)
      <repo>, <repo>-<hh>  that workstream (a repo name, or a session name for it)
      operator|user|...    the operator

    Returns:
        The IRI of the waypoint, workstream or operator the text names, or None when it names
        none unambiguously.

    """
    t = text.strip()
    if model.symbol_number(t) is not None:
        return waypoint_uri(repo, t)
    if (foreign := model.foreign_symbol(t)) and foreign[0] in known:
        return waypoint_uri(foreign[0], f"W{foreign[1]}")
    # the leading token, less a trailing ":" / "," / possessive "'s" ("luthen-observability: ...",
    # "substrate's fixture pair", "substrate-de: settle ...")
    head = re.sub(r"(['\u2019]s|[:,])$", "", t.split()[0]) if t.split() else ""
    for cand in (head, (m := _SESSION.match(head)) and m["repo"]):
        if cand and cand in known:
            return workstream_uri(cand)
    if head.lower().split("(")[0].rstrip(":,") in _OPERATOR_WORDS:
        return OPERATOR
    return None


def load_state(state_path: Path) -> model.State:
    """Give a queue as mtools' own loader reads it, for the modules that judge it unchanged.

    This module stays the one place that calls `store.load` (the single-writer-boundary claim).
    Raises store.UnreadableStateError if mtools refuses it.

    Returns:
        The state mtools loads from `state_path`.

    """
    return store.load(state_path)


# nemik:W402: parsed graphs by (what was asked, the file's stamp). A rebuild re-parses only the
# files that moved; a new or vanished repo changes `known` and so every queue's key. One entry per
# (kind, repo): a moved file replaces its stale entry instead of growing the cache.
_PARSED: dict[tuple[str, str], tuple[tuple[object, ...], Graph, int]] = {}
# nemik:W1096, W2948: whether the cache above is kept at all: only where a process asks. nemik-serve
# reads the same queues again and again, and asks. Every other command parses each file once, so
# there the cache would only hold a second copy of every graph beside the one it hands out: 340 to
# 430 MiB at the peak, and the CPU of copying 418,000 triples, over the 19 queues of 2026-12-26.
_KEEP = [False]


def keep_parsed() -> None:
    """Keep parsed graphs from now on; a process that reads the queues more than once calls this."""
    _KEEP[0] = True


def parsed_count() -> int:
    """Count the parsed graphs kept (nemik:W1096), to see that a one-shot command keeps none.

    Returns:
        How many (kind, repo) entries the parse cache holds.

    """
    return len(_PARSED)


def _stamped(
    kind: str,
    repo: str,
    path: Path,
    extra: object,
    build: Callable[[], tuple[Graph, int]],
) -> tuple[Graph, int]:
    """Answer `build()` from the cache while `path` is unchanged; always a fresh copy to mutate.

    Returns:
        The (graph, count) pair `build()` gives, the graph a fresh copy of the cached one while
        `path` is unchanged.

    """
    if not _KEEP[0]:
        return build()
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size, st.st_ino, extra)
    hit = _PARSED.get((kind, repo))
    if hit is None or hit[0] != key:
        g, n = build()
        hit = (key, g, n)
        _PARSED[kind, repo] = hit
    copy = Graph()
    for prefix, ns in hit[1].namespaces():
        copy.bind(prefix, ns, override=True)
    copy += hit[1]
    return copy, hit[2]


def queue_graph(
    repo: str, state_path: Path, known: frozenset[str] = frozenset()
) -> Graph:
    """Translate one repo's queue. Raises store.UnreadableStateError if mtools refuses it.

    Returns:
        The repo's queue as a graph.

    """
    return _stamped(
        "queue",
        repo,
        state_path,
        known,
        lambda: (_queue_graph(repo, state_path, known), 0),
    )[0]


def _add_links(
    g: Graph, repo: str, node: URIRef, w: model.Json, known: frozenset[str]
) -> None:
    """Add the card's enables edges, its blocked_on texts and what each waits for."""
    # strlist reads a bare string as one element, which hid el-openglo's 45 comma-joined
    # fields; record the raw shape so the shapes can see it.
    for field in ("enables", "touches", "blocked_on"):
        if isinstance(w.get(field), str):
            g.add((node, NEMIK.stringNotList, Literal(field)))
    for target in model.strlist(w, "enables"):
        g.add((node, NEMIK.enables, reference_uri(repo, target)))
    for who in model.strlist(w, "blocked_on"):
        g.add((node, NEMIK.blockedOn, Literal(who)))
        if waited := resolve_blocker(repo, who, known):
            g.add((node, NEMIK.waitsFor, waited))
    if kind := model.text(w, "blocked_kind"):
        g.add((node, NEMIK.blockedKind, Literal(kind)))


def _add_wants(g: Graph, repo: str, node: URIRef, w: model.Json) -> None:
    """Add the card's acceptable suppliers and the asset it wants."""
    # nemik:W343 (mtools:W1511): any of these may deliver what the card wants; a fallback that
    # never changes the card's state or its blockers.
    for supplier in model.strlist(w, "acceptable_suppliers"):
        g.add((node, NEMIK.acceptableSupplier, reference_uri(repo, supplier)))
    if want := model.text(w, "want").strip():
        g.add((node, NEMIK.wantText, Literal(want)))


def _attach_warrants(g: Graph, w: model.Json) -> list[str]:
    """Read a waypoint's `warrants` into the graph (nemik:W598).

    Args:
        g: The graph being built for the waypoint's queue.
        w: The waypoint as its queue stores it.

    Returns:
        The start of each entry that did not parse as JSON-LD (empty when all did).

    """
    entries = w.get("warrants")
    if not isinstance(entries, list):
        return []
    bad: list[str] = []
    for entry in entries:
        before = len(g)
        try:
            g.parse(data=json.dumps(entry), format="json-ld")
        except (ValueError, TypeError, KeyError):
            bad.append(str(entry)[:80])
            continue
        if len(g) == before:  # parsed, but said nothing: it is not a warrant
            bad.append(str(entry)[:80])
    return bad


def _add_warrants(g: Graph, node: URIRef, w: model.Json) -> None:
    """Add the card's warrants, a ruling claim in prose, and its touches."""
    # nemik:W598: the card's warrants (PROV-O JSON-LD, mtools:W1384) join the graph; one
    # that does not parse is marked, not guessed at.
    for bad in _attach_warrants(g, w):
        g.add((node, NEMIK.malformedWarrant, Literal(bad)))
    if warrants.claims_ruling(w):  # nemik:W597: an operator ruling in prose, no warrant
        g.add((node, NEMIK.claimsRuling, Literal("operator ruling in prose")))
    for tag in model.strlist(w, "touches"):
        g.add((node, NEMIK.touches, Literal(tag)))
        g.add((node, DCTERMS.subject, Literal(tag)))


def _findall(pattern: str, text: str) -> list[str]:
    """Give every whole match of `pattern` in `text`, as text.

    Returns:
        The matches in order (the patterns here have no groups).

    """
    return [str(m[0]) for m in re.finditer(pattern, text)]


def _add_plans(g: Graph, node: URIRef, w: model.Json) -> None:
    """Add the files the next step names and edits, its manifest, size and flags."""
    # nemik:W544 (mtools:W1276): the repo files the next step names, as written. Paths only; the
    # EditDeclaredShape in shapes.ttl compares them with the file:<path>!w touches.
    named = _findall(
        r"(?:[\w.-]+/)*[\w-]+\.(?:py|ttl|ya?ml|json|md|html|toml|js)\b",
        model.text(w, "next_bounded_step"),
    )
    for path in sorted(set(named)):
        g.add((node, NEMIK.namesFile, Literal(path)))
    # nemik:W627: and the ones it says it CHANGES, which a drafted manifest may propose
    for path in editverbs.edited_paths(model.text(w, "next_bounded_step")):
        g.add((node, NEMIK.editsFile, Literal(path)))
    # nemik:W488: whether the card still states a next step; an umbrella with none and every
    # child done is realized by construction (UmbrellaCompleteShape).
    if model.text(w, "next_bounded_step").strip():
        g.add((node, NEMIK.hasNextStep, Literal("true", datatype=XSD.boolean)))
    # nemik:W612 (mtools:W1426): the manifest of planned changes (exact repo-relative files)
    # and a size class; ManifestShape and OversizeShape read them, and nemik.stackable too.
    for planned in model.strlist(w, "manifest"):
        g.add((node, NEMIK.plannedPath, Literal(planned)))
    if size := model.text(w, "size_class").strip():
        g.add((node, NEMIK.sizeClass, Literal(size)))
    # nemik:W1011: the evidence holds an executed probe (retro gate G8)
    if has_probe(model.text(w, "evidence")):
        g.add((node, NEMIK.probeRecorded, Literal("true", datatype=XSD.boolean)))
    # nemik:W1263: the evidence says why the root apply loop could not carry an operator act
    if apply_loop_cannot(model.text(w, "evidence")):
        g.add((node, NEMIK.applyLoopCannot, Literal("true", datatype=XSD.boolean)))
    # nemik:W2176: the evidence says why no machine-held source could supply a credential
    if no_machine_source(model.text(w, "evidence")):
        g.add((node, NEMIK.noMachineSource, Literal("true", datatype=XSD.boolean)))


def _add_signals(g: Graph, node: URIRef, w: model.Json) -> None:
    """Add the card's stray words, weather, ticks, issue time and close time."""
    # nemik:W553 (github-8f 2026-10-15): words that blur the change-lifecycle steps.
    for word in stray_words(model.text(w, "next_bounded_step")):
        g.add((node, NEMIK.strayWord, Literal(word)))
    # nemik:W174: weather. Waypoints whose witnesses are the same query wait on the same outage,
    # so they share one weather id: a hash of the query with its whitespace collapsed. The query
    # text itself stays out of the graph (it may name hosts or endpoints).
    if wq := " ".join(model.text(w, "witness").split()):
        g.add(
            (
                node,
                NEMIK.weather,
                Literal("wx:" + hashlib.sha256(wq.encode()).hexdigest()[:10]),
            )
        )
        # nemik:W2263: a field no observer produces is undefined in Rego, so the witness never
        # holds; the names (observer.field, never the key) are safe to keep in the graph
        for name in witnessreads.unknown(wq):
            g.add((node, NEMIK.witnessUnknownField, Literal(name)))
    if tb := model.ticks(w):
        g.add((node, NEMIK.ticksBlocked, Literal(tb)))
    if issued := model.text(w, "issued_at"):
        g.add((node, DCTERMS.created, _instant(issued)))
    # nemik:W530: the close time the writer stamps on a completed card, as oslc_cm:closeDate
    # (OSLC CM 3.0: the date no further work is intended), typed as xsd:dateTime
    if closed_at := _extended(model.text(w, "completed")):
        g.add((node, OSLC_CM.closeDate, _instant(closed_at)))


def _add_clocks(g: Graph, node: URIRef, w: model.Json) -> None:
    """Add whether the card deploys, its landing and last-worked clocks and vector."""
    # nemik:W841 (mtools:W1643): a card whose change is deployed says so (deploys), and the
    # writer stamps the moment it entered landed once (landed_at, RFC 5545 UTC, like completed)
    if model.text(w, "deploys").lower() == "true":
        g.add((node, NEMIK.deploys, Literal("true", datatype=XSD.boolean)))
    if landed_at := _extended(model.text(w, "landed_at")):
        g.add((node, NEMIK.landedAt, _instant(landed_at)))
    # nemik:W616: when the card was last worked, for the stalled and progress-invisible checks
    if worked := model.text(w, "last_worked"):
        g.add((node, NEMIK.lastWorked, _instant(worked)))
    # mtools 2e21902: derived from the tick lock at mint time, never by the agent.
    if during := model.text(w, "minted_during"):
        g.add((node, NEMIK.mintedDuring, Literal(during)))
    # mtools:W248: the WV:1 vector and who wrote it, carried as written; nemik.score reads it
    # through mtools' own parser and owns the band (nemik:W131).
    if vec := model.text(w, "vector"):
        g.add((node, NEMIK.vector, Literal(vec)))
    if src := model.text(w, "vector_source"):
        g.add((node, NEMIK.vectorSource, Literal(src)))


def _add_letters(g: Graph, node: URIRef, w: model.Json) -> None:
    """Add the letters and attachments the card cites."""
    # nemik:W275 (operator 2026-10-10: a letter is a waypoint's evidence in file form): the
    # letter files a waypoint cites in its evidence or next step, as written. Paths only: the
    # evidence text itself stays out of the graph.
    for text in (model.text(w, "evidence"), model.text(w, "next_bounded_step")):
        for path in _findall(
            r"(?:[\w.-]+/inbox/[\w./-]+\.md|\.claude/letters/[\w./-]+\.md)", text
        ):
            g.add((node, NEMIK.letter, Literal(path)))
    # nemik:W276: mtools:W930/W931's `attachments` [{path, sha256}] are the stored form of the
    # same citation: a repo-relative file pinned by hash, read through mtools' own parser.

    for attached, _digest in attach.entries(w):
        g.add((node, NEMIK.letter, Literal(attached)))


def _add_schedule(g: Graph, repo: str, node: URIRef, w: model.Json) -> None:
    """Add the card's schedule, recurrence, alarms and cause."""
    # mtools:W300: RFC 5545 DTSTART/DUE values, kept exactly as written (a DATE, a UTC
    # DATE-TIME, or TZID=Zone:local); nemik.vtodo renders them as properties (nemik:W134).
    # mtools:W1687 adds `location`, where it takes place, free text (nemik:W722).
    for field, pred in (
        ("dtstart", NEMIK.dtstart),
        ("due", NEMIK.due),
        ("location", NEMIK.location),
    ):
        if val := model.text(w, field):
            g.add((node, pred, Literal(val)))
    # mtools:W309: an RFC 5545 RRULE (verbatim) and its EXDATEs; vtodo passes them through, and
    # expanding occurrences for nemik-wake is nemik:W145.
    if rule := model.text(w, "rrule"):
        g.add((node, NEMIK.rrule, Literal(rule)))
    for ex in model.strlist(w, "exdates"):
        g.add((node, NEMIK.exdate, Literal(ex)))
    # mtools:W310: completed occurrences, {RECURRENCE-ID: COMPLETED}; the ids are what skip.
    for rid in sorted(model.strmap(w, "occurrences")):
        g.add((node, NEMIK.occurrenceDone, Literal(rid)))
    # mtools:W279: VALARM triggers, verbatim; nemik.alarm resolves them, nemik-wake fires them.
    for trig in model.strlist(w, "alarms"):
        g.add((node, NEMIK.alarm, Literal(trig)))
    if cause := model.text(w, "caused_by"):
        cause_ref = (
            reference_uri(repo, cause) if model.is_reference(cause) else Literal(cause)
        )
        g.add((node, PROV.wasInformedBy, cause_ref))


def _drop_residue(g: Graph, repo: str, ws: URIRef, state: model.State) -> None:
    """Add one dropped node for each residue entry."""
    for r in state.residue:
        symbol = model.text(r, "symbol")
        node = waypoint_uri(repo, symbol)
        g.add((node, RDF.type, NEMIK.Dropped))
        g.add((node, NEMIK.workstream, ws))
        g.add((node, NEMIK.symbol, Literal(symbol)))
        g.add((node, DCTERMS.title, Literal(model.text(r, "title"))))


def _sentences(text: str) -> set[str]:
    """Split card text into its long sentences, lower-cased with whitespace collapsed.

    Returns:
        The sentences of SENTENCE_FLOOR characters or more.

    """
    parts = text.replace(". ", "\n").split("\n")
    flat = (" ".join(part.split()).rstrip(".").lower() for part in parts)
    return {sentence for sentence in flat if len(sentence) >= SENTENCE_FLOOR}


def repeated_sentences(cards: list[model.Json]) -> dict[str, int]:
    """nemik:W2918: count, per open card, its long sentences that another open card also holds.

    A sentence kept in two cards is one fact held twice, and only one copy gets corrected. The
    count goes into the graph, never the text. Only the fields a writer can correct are read:
    evidence is an append-only log, where a note stamped on many cards is history, not a copy.

    Args:
        cards: One queue's waypoints.

    Returns:
        symbol -> how many of its sentences another open card holds; absent when none.

    """
    holders: dict[str, set[str]] = {}
    for w in cards:
        if model.text(w, "status") == "done":
            continue
        for field in ("title", "next_bounded_step"):
            for sentence in _sentences(model.text(w, field)):
                holders.setdefault(sentence, set()).add(model.text(w, "symbol"))
    counts: dict[str, int] = {}
    for symbols in holders.values():
        if len(symbols) > 1:
            for symbol in symbols:
                counts[symbol] = counts.get(symbol, 0) + 1
    return counts


SENTENCE_FLOOR = 60  # nemik:W2918: shorter lines repeat by chance


def _queue_graph(repo: str, state_path: Path, known: frozenset[str]) -> Graph:
    state = store.load(state_path)
    g = bind(Graph())
    ws = workstream_uri(repo)
    g.add((ws, RDF.type, NEMIK.Workstream))
    # ⚑ mtools' own order (what the session works next), carried as data so nemik-rank can compare
    # it to cross-repo weight without a second reader of the state file (nemik:W39).
    position = {id(w): i for i, w in enumerate(model.ordered(state.waypoints))}
    for w in state.waypoints:
        symbol = model.text(w, "symbol")
        node = waypoint_uri(repo, symbol)
        g.add((node, NEMIK.queuePosition, Literal(position[id(w)])))
        status = model.text(w, "status")
        g.add((node, RDF.type, OSLC_CM.ChangeRequest))
        g.add((node, NEMIK.workstream, ws))
        # nemik:W530: the workstream is the card's OSLC service provider (OSLC Core 3.0:
        # "a link to the resource's OSLC Service Provider")
        g.add((node, OSLC.serviceProvider, ws))
        g.add((node, NEMIK.symbol, Literal(symbol)))
        # nemik:W530: the standard terms beside the nemik ones, so no reader breaks
        g.add((node, DCTERMS.identifier, Literal(symbol)))
        g.add((node, DCTERMS.title, Literal(model.text(w, "title"))))
        g.add((node, OSLC_CM.state, STATE.get(status, Literal(status))))
        g.add((node, OSLC_CM.closed, Literal(status == "done", datatype=XSD.boolean)))
        _add_links(g, repo, node, w, known)
        _add_wants(g, repo, node, w)
        _add_warrants(g, node, w)
        _add_plans(g, node, w)
        _add_signals(g, node, w)
        _add_clocks(g, node, w)
        _add_letters(g, node, w)
        _add_schedule(g, repo, node, w)
    for symbol, count in repeated_sentences(state.waypoints).items():
        node = waypoint_uri(repo, symbol)
        g.add((node, NEMIK.repeatedSentences, Literal(count)))
    _drop_residue(g, repo, ws, state)
    _add_retros(g, repo, state.doc.get("retros"))
    return g


# how mtools' writer names a transcript record in a card's warrant
TRANSCRIPT_URN = "urn:claude:transcript:"


def _ruling_cited(repo: str, cite: str) -> URIRef | Literal:
    """Give the node a retro's `retired_by` names (nemik:W3146).

    Returns:
        The waypoint of a `W<n>` or `<repo>:W<n>`, the record of a transcript URN (a card's warrant
        carries the same IRI), or the text as a literal, which no shape reads as a ruling.

    """
    if model.is_reference(cite):
        return reference_uri(repo, cite)
    if cite.startswith(TRANSCRIPT_URN) and " " not in cite:
        return URIRef(cite)
    return Literal(cite)


def _add_retros(g: Graph, repo: str, retros: object) -> None:
    """Add the queue's scaffold-form retros as the nodes the retro shapes judge (nemik:W982).

    nemik.retroingest reads the retros list into text tuples; a predicate `a` is rdf:type, an
    object that is a node becomes a urn:nemik: reference, the ruling a retro is retired by becomes
    the node it cites (nemik:W3146), and any other object a literal. The
    nodes live under the repo (`urn:nemik:<repo>/retro/<id>`) because nemik.check files a finding
    under the first path segment of its focus node: one under `retro/...` would be filed under a
    repo called "retro" and reported nowhere. The shapes had only ever run on fixtures, so a real
    retro reached none of them. The retros of the first form are counted on the workstream and
    judged by none (nemik:W2491).
    """
    legacy = len(legacy_of(retros))
    if legacy:
        g.add((workstream_uri(repo), NEMIK.legacyRetros, Literal(legacy)))
    for subject, predicate, obj, is_node in retroingest.all_triples(retros):
        node = URIRef(f"{BASE}{repo}/{subject}")
        if predicate == "a":
            g.add((node, RDF.type, URIRef(f"{NEMIK}{obj}")))
        elif is_node:
            g.add((node, URIRef(f"{NEMIK}{predicate}"), URIRef(f"{BASE}{repo}/{obj}")))
        elif predicate == "retiredBy":
            g.add((node, NEMIK.retiredBy, _ruling_cited(repo, obj)))
        else:
            g.add((node, URIRef(f"{NEMIK}{predicate}"), Literal(obj)))


# Ledger kind -> effort class. Only `tick` has a defined meaning upstream (see the friction report
# on summit's floor); the rest is nemik's reading of observed use, kept explicit so it can be
# argued.
KIND_CLASS = {
    "tick": "forecast",
    "arm": "forecast",
    "manual": "interrupt",
    "msg": "interrupt",
    "peer": "interrupt",
    "op": "interrupt",
    "main": "interrupt",
    "swarm": "interrupt",
    # nemik:W698: the writer's one line per status transition (mtools:W1372) is bookkeeping, neither
    # planned nor unplanned work, so it stays out of toil_share.
    "status": "bookkeeping",
    # nemik:W701: the writer's edge-pruned line for each blocker a prune removes (mtools:W1599).
    "prune": "bookkeeping",
}


def ledger_graph(repo: str, ledger_path: Path) -> tuple[Graph, int]:
    """Translate one ledger into PROV activities; return (graph, unparsed line count).

    Read through mtools' `ledger.read`, never re-split here. Each parsed line is a prov:Activity
    that, when it names a symbol, prov:used that waypoint, so interrupt and forecast effort land on
    the same nodes the dependency edges join.

    Returns:
        The graph of PROV activities and the count of ledger lines mtools could not parse.

    """
    return _stamped(
        "ledger", repo, ledger_path, None, lambda: _ledger_graph(repo, ledger_path)
    )


def _ledger_graph(repo: str, ledger_path: Path) -> tuple[Graph, int]:
    g = bind(Graph())
    g.bind("prov", PROV)
    unparsed = 0
    ws = workstream_uri(repo)
    for n, rec in enumerate(ledger.read(ledger_path)):
        if isinstance(rec, ledger.Unparsed):
            unparsed += 1
            continue
        e = rec.entry
        node = URIRef(f"{ws}/ledger/{n}")
        g.add((node, RDF.type, PROV.Activity))
        g.add((node, NEMIK.workstream, ws))
        g.add(
            (node, PROV.startedAtTime, Literal(rec.stamp, datatype=XSD.dateTime))
        )  # is_stamp since 2293751
        g.add((node, NEMIK.kind, Literal(e.kind)))
        g.add(
            (node, NEMIK.effortClass, Literal(KIND_CLASS.get(e.kind, "unclassified")))
        )
        g.add((node, NEMIK.outcome, Literal(e.outcome)))
        g.add((node, NEMIK.mechanism, Literal(e.mechanism)))
        g.add((node, RDFS.comment, Literal(e.note)))
        if e.symbol != model.NO_SYMBOL:
            g.add((node, PROV.used, reference_uri(repo, e.symbol)))
        if e.session:
            # nemik:W530: the session that wrote the line is a prov:Agent, urn:uuid as its name
            agent = URIRef(f"urn:uuid:{e.session}")
            g.add((agent, RDF.type, PROV.Agent))
            g.add((node, PROV.wasAssociatedWith, agent))
        if e.actor == "operator":
            # nemik:W770: a --lift the writer verified (mtools:W1790) is the operator's own act
            g.add((OPERATOR, RDF.type, PROV.Agent))
            g.add((node, PROV.wasAssociatedWith, OPERATOR))
    return g, unparsed


def ledger_rows(ledger_path: Path) -> list[tuple[str, str, str, str]]:
    """Reduce a ledger to the plain rows ledgersummary sums (nemik:W1097).

    Args:
        ledger_path: The ledger file.

    Returns:
        One (stamp, kind, symbol, effort class) per parsed line in file order; the symbol is empty
        for a line that names no card.

    """
    return ledger_rows_counted(ledger_path)[0]


def ledger_rows_counted(
    ledger_path: Path,
) -> tuple[list[tuple[str, str, str, str]], int]:
    """Reduce a ledger to its plain rows and count the lines it could not parse (nemik:W1100).

    Args:
        ledger_path: The ledger file.

    Returns:
        (the rows of `ledger_rows`, the number of unparsed lines), as `ledger_graph` counts them.

    """
    rows: list[tuple[str, str, str, str]] = []
    unparsed = 0
    for rec in ledger.read(ledger_path):
        if isinstance(rec, ledger.Unparsed):
            unparsed += 1
            continue
        e = rec.entry
        symbol = "" if e.symbol == model.NO_SYMBOL else e.symbol
        # the stamp as the triple holds it (a dateTime literal's lexical form), so a consumer that
        # moves from the triples to the summary publishes the same text
        stamp = str(Literal(rec.stamp, datatype=XSD.dateTime))
        rows.append((stamp, e.kind, symbol, KIND_CLASS.get(e.kind, "unclassified")))
    return rows, unparsed


def activity_by_card(
    repo: str, rows: list[tuple[str, str, str, str]]
) -> tuple[dict[str, dict[str, int]], dict[str, str]]:
    """Sum a ledger's rows per card IRI, as serve reads the Activity triples (nemik:W2198).

    Args:
        repo: The ledger's repo; a local symbol resolves in it, a foreign one in its own repo.
        rows: The (stamp, kind, symbol, effort class) rows of `ledger_rows`.

    Returns:
        ({card IRI: effort count by class}, {card IRI: latest stamp}), the two things
        `serve._activity` finds from the ledger's graph.

    """
    effort: dict[str, dict[str, int]] = {}
    last: dict[str, str] = {}
    for stamp, _kind, symbol, cls in rows:
        if not symbol:
            continue
        card = str(reference_uri(repo, symbol))
        counts = effort.setdefault(card, {})
        counts[cls] = counts.get(cls, 0) + 1
        last[card] = max(last.get(card, ""), stamp)
    return effort, last


def tick_outcomes(ledger_path: Path) -> list[str]:
    """Give the outcomes of a ledger's tick lines, oldest first (nemik:W1102).

    Args:
        ledger_path: The ledger file.

    Returns:
        The outcome of each parsed line of kind tick, in stamp order (ties by outcome), as the
        graph's Activity triples gave them.

    """
    rows = sorted(
        (str(Literal(rec.stamp, datatype=XSD.dateTime)), rec.entry.outcome)
        for rec in ledger.read(ledger_path)
        if not isinstance(rec, ledger.Unparsed) and rec.entry.kind == "tick"
    )
    return [outcome for _, outcome in rows]


def tick_notes(ledger_path: Path) -> list[str]:
    """Give the notes of a ledger's tick lines, oldest first (nemik:W683).

    Args:
        ledger_path: The ledger file.

    Returns:
        The note column of each parsed line whose kind is tick.

    """
    return [
        rec.entry.note
        for rec in ledger.read(ledger_path)
        if not isinstance(rec, ledger.Unparsed) and rec.entry.kind == "tick"
    ]
