# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""nemik:W518: the build's two caches, kept between short-lived processes.

The long-lived server rebuilt in about 16 s CPU because it kept the last SHACL run (nemik:W400:
only what changed is validated again) and the flow solves (nemik:W401). A publisher that starts a
fresh process for every build (nemik:W503) lost both: 37-57 s CPU cold, more than a minute of one
core. This writes them beside the snapshots after a build and reads them before the next, so each
build costs about the warm figure and its memory still goes back to the OS when the process exits.

A cache is only as good as what computed it, so the file carries a stamp over the shapes, the code
that reads them and the engines' versions; a stamp that differs, or any file that will not load,
is a cold start, never an error. The file is JSON (nemik:W1642): each distinct RDF term is stored
once, as its n3 text, and the triples and results name terms by index; Fractions, tuples and the
flow solves are tagged lists. Nothing here executes what it reads.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from rdflib.term import Node
from rdflib.util import from_n3

from nemik import flow, shaclinc
from nemik.exact import Rat
from nemik.packaged import files

FORMAT = 3  # nemik:W2357: each result carries its source shape
NAME = "build-caches.json"
WATCHED = (
    "data/shapes.ttl",
    "shaclinc.py",
    "shapedepth.py",
    "flow.py",
    "exact.py",
    "num.py",
    "cachestore.py",
)
# nemik:W2080: a cache file larger than this is a cold start and is never parsed
MAX_BYTES = 48 * 1024 * 1024
# save writes the stamp first, so load can read it without parsing the file
STAMP_HEAD = b'{"stamp":"'
STAMP_LEN = 64  # a SHA-256 in hex
KEEP = 4  # per-build files kept in the user directory
STRAY = 3600  # seconds before a temp file a killed run left behind is swept


def stamp() -> str:
    """Stamp what the cached values were computed by: the shapes, the cache code, the engines.

    Returns:
        The SHA-256 hex digest of the format, the watched files and the engine versions.

    """
    digest = hashlib.sha256(f"format {FORMAT}".encode())
    for name in WATCHED:
        digest.update(files("nemik").joinpath(name).read_bytes())
    for dist in ("pyshacl", "rdflib"):
        try:
            digest.update(f"{dist} {version(dist)}".encode())
        except PackageNotFoundError:
            digest.update(f"{dist} none".encode())
    return digest.hexdigest()


def content_key(parts: list[bytes]) -> str:
    """Name a set of inputs by their content (nemik:W763).

    Each part is length-prefixed, so two lists that join to the same bytes still differ.

    Returns:
        The SHA-256 of the parts, in hex.

    """
    digest = hashlib.sha256()
    for part in parts:
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.hexdigest()


class Terms:
    """The distinct RDF terms of one cache file, each stored once as its n3 text."""

    def __init__(self) -> None:
        """Start with no terms."""
        self.index: dict[Node, int] = {}
        self.table: list[str] = []

    def add(self, term: Node) -> int:
        """Give `term` its place in the table, adding it the first time it is seen.

        Returns:
            The term's index.

        """
        found = self.index.get(term)
        if found is None:
            found = len(self.table)
            self.index[term] = found
            self.table.append(term.n3())
        return found


def _held_json(held: shaclinc.Held, terms: Terms) -> object:
    """Write the SHACL runs with their terms as indexes.

    Returns:
        A JSON-able dict from each run's key to its triples and results.

    """
    runs: dict[str, object] = {}
    for key, (triples, results) in held.items():
        runs[key] = {
            "triples": [
                [terms.add(s), terms.add(p), terms.add(o)] for s, p, o in triples
            ],
            "results": [
                [terms.add(focus), [[sev, msg, src] for sev, msg, src in rows]]
                for focus, rows in results.items()
            ],
        }
    return runs


def _solves_json(value: object) -> object:
    """Tag a flow value for JSON: Fractions, tuples, dicts and Flow solves keep their shape.

    Returns:
        A JSON-able value that _solves_value turns back into the same object.

    """
    if isinstance(value, Rat):
        # hex, not a JSON number: CPython refuses to print an int of over 4300 decimal digits, and
        # the fleet's solves are near that (nemik:W2810). A power-of-two base has no limit.
        return ["F", hex(value.numerator), hex(value.denominator)]
    if isinstance(value, flow.Flow):
        return [
            "W",
            _solves_json(value.salience),
            _solves_json(value.fibre),
            _solves_json(value.stranded),
            _solves_json(value.potential),
            _solves_json(value.current),
        ]
    if isinstance(value, tuple):
        return ["T", [_solves_json(v) for v in value]]
    if isinstance(value, dict):
        return ["D", [[_solves_json(k), _solves_json(v)] for k, v in value.items()]]
    return value


def save(directory: Path, name: str = NAME) -> int:
    """Write both caches under `directory` atomically; returns the bytes written.

    Returns:
        The number of bytes written.

    """
    directory.mkdir(parents=True, exist_ok=True)
    terms = Terms()
    held = _held_json(shaclinc.export_cache(), terms)
    blob: dict[str, object] = {
        "stamp": stamp(),
        "shaclinc": held,
        "flow": _solves_json(flow.export_used_solves()),
        "terms": terms.table,
    }
    body = json.dumps(blob, separators=(",", ":")).encode()
    tmp = directory / f".{name}.{os.getpid()}"
    tmp.write_bytes(body)
    Path(tmp).replace(directory / name)
    return len(body)


def _term(text: object) -> Node:
    """Read one term back from its n3 text.

    Returns:
        The term.

    Raises:
        TypeError: the text is not an RDF term (load treats it as a cold start).

    """
    got = from_n3(_text(text))
    if not isinstance(got, Node):
        msg = f"not an RDF term: {text}"
        raise TypeError(msg)
    return got


def _object(raw: object) -> dict[object, object]:
    """Check that a decoded JSON value is an object.

    Returns:
        The object, its keys and values still unchecked.

    Raises:
        TypeError: the value is not an object (load treats it as a cold start).

    """
    if not isinstance(raw, dict):
        msg = f"cache value is a {type(raw).__name__}, not an object"
        raise TypeError(msg)
    got: dict[object, object] = raw
    return got


def _array(raw: object) -> list[object]:
    """Check that a decoded JSON value is an array.

    Returns:
        The array, its items still unchecked.

    Raises:
        TypeError: the value is not an array (load treats it as a cold start).

    """
    if not isinstance(raw, list):
        msg = f"cache value is a {type(raw).__name__}, not an array"
        raise TypeError(msg)
    got: list[object] = raw
    return got


def _exact(raw: object, length: int) -> list[object]:
    """Check that a decoded JSON value is an array of exactly `length` items.

    Returns:
        The array.

    Raises:
        TypeError: the value is not an array, or has another length (load treats it as a cold
            start, as the unpack it replaces raised ValueError for the same file).

    """
    got = _array(raw)
    if len(got) != length:
        msg = f"cache value has {len(got)} items, not {length}"
        raise TypeError(msg)
    return got


def _text(raw: object) -> str:
    """Check that a decoded JSON value is a string.

    Returns:
        The string.

    Raises:
        TypeError: the value is not a string (load treats it as a cold start).

    """
    if not isinstance(raw, str):
        msg = f"cache value is a {type(raw).__name__}, not a string"
        raise TypeError(msg)
    got: str = raw
    return got


def _index(raw: object) -> int:
    """Check that a decoded JSON value is an integer, not a boolean.

    Returns:
        The integer.

    Raises:
        TypeError: the value is not an integer (load treats it as a cold start).

    """
    if isinstance(raw, bool) or not isinstance(raw, int):
        msg = f"cache value is a {type(raw).__name__}, not an integer"
        raise TypeError(msg)
    got: int = raw
    return got


def _result(raw: object) -> shaclinc.Result:
    """Read one SHACL result row: severity, message and source shape.

    Returns:
        The row.

    """
    row = _exact(raw, 3)
    return (_text(row[0]), _text(row[1]), _text(row[2]))


def _held_value(raw: object, table: list[Node]) -> shaclinc.Held:
    """Read the SHACL runs back, looking each term up by its index.

    Returns:
        The runs as shaclinc holds them.

    """
    held: shaclinc.Held = {}
    for key, run in _object(raw).items():
        body = _object(run)
        triples: frozenset[tuple[Node, Node, Node]] = frozenset(
            (table[_index(t[0])], table[_index(t[1])], table[_index(t[2])])
            for t in [_exact(row, 3) for row in _array(body["triples"])]
        )
        results: dict[Node, list[shaclinc.Result]] = {}
        for row in _array(body["results"]):
            pair = _exact(row, 2)
            results[table[_index(pair[0])]] = [_result(r) for r in _array(pair[1])]
        held[_text(key)] = (triples, results)
    return held


def _solves_value(raw: object) -> object:
    """Read a tagged flow value back into Fractions, tuples, dicts and Flow solves.

    Returns:
        The value _solves_json was given, its parts still unchecked.

    Raises:
        TypeError: a tagged list carries a tag _solves_json never writes.

    """
    if not isinstance(raw, list):
        return raw
    items: list[object] = raw
    tag = items[0]
    if tag == "F":
        return Rat(int(_text(items[1]), 16), int(_text(items[2]), 16))
    if tag == "T":
        return tuple(_solves_value(v) for v in _array(items[1]))
    if tag == "D":
        return {
            _solves_value(pair[0]): _solves_value(pair[1])
            for pair in [_exact(p, 2) for p in _array(items[1])]
        }
    if tag != "W":
        msg = f"cache value has the tag {tag!r}, which is not one this file writes"
        raise TypeError(msg)
    return flow.Flow(
        salience=_rats(_solves_value(items[1])),
        fibre=_fibre(_solves_value(items[2])),
        stranded=_rats(_solves_value(items[3])),
        potential=_rats(_solves_value(items[4])),
        current=_current(_solves_value(items[5])),
    )


def _rat(raw: object) -> Rat:
    """Check that a decoded value is a Fraction.

    Returns:
        The Fraction.

    Raises:
        TypeError: the value is not a Fraction (load treats it as a cold start).

    """
    if not isinstance(raw, Rat):
        msg = f"cache value is a {type(raw).__name__}, not a Fraction"
        raise TypeError(msg)
    got: Rat = raw
    return got


def _rats(raw: object) -> dict[str, Rat]:
    """Check that a decoded value maps names to Fractions.

    Returns:
        The map.

    """
    return {_text(k): _rat(v) for k, v in _object(raw).items()}


def _fibre(raw: object) -> dict[str, dict[str, Rat]]:
    """Check that a decoded value maps names to maps of names to Fractions.

    Returns:
        The map.

    """
    return {_text(k): _rats(v) for k, v in _object(raw).items()}


def _current(raw: object) -> dict[tuple[str, str], Rat]:
    """Check that a decoded value maps pairs of names to Fractions.

    Returns:
        The map.

    Raises:
        TypeError: a key is not a tuple (a tuple of another length is a ValueError; load treats
            both as a cold start).

    """
    out: dict[tuple[str, str], Rat] = {}
    for k, v in _object(raw).items():
        if not isinstance(k, tuple):
            msg = f"cache value is a {type(k).__name__}, not a pair"
            raise TypeError(msg)
        parts: tuple[object, ...] = k
        first, second = parts
        key = (_text(first), _text(second))
        out[key] = _rat(v)
    return out


def _solves(raw: object) -> dict[flow.SolveKey, flow.Flow]:
    """Check that a decoded value maps solve keys to Flow solves.

    Returns:
        The solves.

    Raises:
        TypeError: a value is not a Flow (load treats it as a cold start).

    """
    out: dict[flow.SolveKey, flow.Flow] = {}
    for k, v in _object(raw).items():
        if not isinstance(v, flow.Flow):
            msg = f"cache value is a {type(v).__name__}, not a Flow"
            raise TypeError(msg)
        solve: flow.Flow = v
        out[_text(k)] = solve
    return out


def _blob(directory: Path, name: str) -> dict[object, object]:
    """Read the cache file as the JSON object it holds.

    Returns:
        The file's top-level object.

    """
    parsed: object = json.loads((directory / name).read_bytes())
    return _object(parsed)


def _decode(
    blob: dict[object, object],
) -> tuple[shaclinc.Held, dict[flow.SolveKey, flow.Flow]]:
    """Read both caches out of a blob whose stamp already matches.

    Returns:
        The SHACL runs and the flow solves.

    """
    table = [_term(text) for text in _array(blob["terms"])]
    held = _held_value(blob["shaclinc"], table)
    return held, _solves(_solves_value(blob["flow"]))


def _worth_parsing(path: Path) -> bool:
    """Say whether a cache file may be parsed at all (nemik:W2080).

    Parsing turns every byte into Python objects several times its size, so a file over MAX_BYTES,
    or one whose stamp (read from its first bytes) is not this code's, is a cold start without
    being read. A 193 MB file kept the pod's builder OOM-killed on every start, because the stamp
    was only compared after the whole file was parsed.

    Returns:
        False for a file that is too large or carries another stamp; True otherwise, including a
        file whose head has no stamp, which the full parse then judges.

    """
    if path.stat().st_size > MAX_BYTES:
        return False
    with path.open("rb") as handle:
        head = handle.read(len(STAMP_HEAD) + STAMP_LEN)
    if not head.startswith(STAMP_HEAD):
        return True
    return head[len(STAMP_HEAD) :].decode("ascii", "replace") == stamp()


def load(directory: Path, name: str = NAME) -> bool:
    """Restore both caches from `directory`; False (a cold start) for anything not this code's.

    A file of this build's stamp whose shape is wrong (a value of another type, an array of
    another length, an unknown tag) is a cold start. Two malformed values are NOT. A Fraction
    with a zero denominator raises ZeroDivisionError, which needs a matching stamp because the
    decode raises it. A very deep nesting raises RecursionError from json.loads, which runs before
    the stamp is compared, so it needs no stamp: any file under MAX_BYTES whose head is not the
    stamp head reaches it. Neither is caught here or by the callers (check.py and vtodo.py through
    restore_user, serve.py through load), so a build can die at start (nemik:W3034).

    Returns:
        True when both caches were restored, False for a cold start.

    """
    try:
        if not _worth_parsing(directory / name):
            return False
        blob = _blob(directory, name)
        if blob["stamp"] != stamp():
            return False
        held, solves = _decode(blob)
    except (OSError, KeyError, TypeError, ValueError, IndexError):
        return False
    shaclinc.import_cache(held)
    flow.import_solves(solves)
    return True


RESTORED = [False]
USER_NAME = "nemik"


def user_dir() -> Path:
    """Name the per-user directory the readers keep the caches in (nemik:W625).

    Returns:
        $NEMIK_CACHE_DIR, else $XDG_CACHE_HOME/nemik, else ~/.cache/nemik.

    """
    named = os.environ.get("NEMIK_CACHE_DIR")
    if named:
        return Path(named)
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / USER_NAME


def user_name() -> str:
    """Name this build's file in the user directory, so builds do not evict one another.

    A pushed build and a dev tree have different code bytes, so different stamps; with one shared
    file name each run of one overwrote the other's cache and both read cold (nemik:W630).

    Returns:
        build-caches-<first 16 hex of the stamp>.json.

    """
    return f"build-caches-{stamp()[:16]}.json"


def _age(path: Path) -> float:
    """Order key for prune.

    Args:
        path: A per-build cache file.

    Returns:
        When the file was last written.

    """
    return path.stat().st_mtime


def prune(directory: Path) -> None:
    """Remove the oldest per-build files beyond KEEP, and the pickles an older format left.

    An unreadable directory is ignored.

    Args:
        directory: The user cache directory.

    """
    try:
        found = sorted(
            directory.glob("build-caches-*.json"),
            key=_age,
            reverse=True,
        )
        strays = [
            p
            for p in directory.glob(".build-caches-*.json.*")
            if time.time() - _age(p) > STRAY
        ]
        legacy = list(directory.glob("build-caches*.pickle"))
    except OSError:
        return
    for old in [*found[KEEP:], *strays, *legacy]:
        try:
            old.unlink()
        except OSError:
            continue


def restore_user() -> bool:
    """Restore the readers' caches once per process (nemik:W625).

    A cold fleet survey cost 142 s CPU, 133 s of it SHACL; with the caches of the last run loaded it
    cost 11 s. Every reader (nemik-check, -rank, -stackable, -metrics, the hooks) starts a fresh
    process, so without this each paid the cold figure.

    Returns:
        True when a cache from this code was loaded; False for a cold start.

    """
    if RESTORED[0]:
        return True
    RESTORED[0] = load(user_dir(), user_name())
    return RESTORED[0]


def persist_user() -> None:
    """Keep this process's caches for the next reader; an unwritable directory is ignored."""
    try:
        save(user_dir(), user_name())
    except OSError:
        return
    prune(user_dir())
