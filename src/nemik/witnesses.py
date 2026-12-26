# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Mike Mol
"""FFI waypoints (nemik:W58 rev 3, W60): a declared Rego witness over facts from closed observers.

Nothing in a queue is executed. A waypoint's `witness` is a Rego query over `input`. nemik's
observers (read-only, fixed here) gather exactly the facts the query references, as
`input.<observer>["<key>"]`, and `opa eval` decides:

- true: the witness holds, so the waypoint is done, with the facts as evidence;
- false: not yet;
- undefined: a referenced fact could not be observed. This is reported and never counted as done.

OPA returns no result for both false and undefined, so undefined comes from the observers: a
key they could not resolve.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import TypedDict

from mikemol.pathsforward.opa_eval import OpaUnavailableError, resolve
from mikemol.procrun.proc import TimeoutExpired, capture

from nemik import edgeletters, hostapply
from nemik._typing import TYPE_CHECKING
from nemik.delivery import owed, stamp
from nemik.flags import command_line, parse_flags
from nemik.queuefiles import QUEUE, default_root, workstream_files
from nemik.say import say, warn
from nemik.shims.work_cli import commit_queue_answer, run_writer
from nemik.workrows import edges_of

if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import NotRequired

# input.<observer>["<key>"], the only fact shape a witness may reference.
# The key is a Rego string literal, so it may carry escaped quotes (a promql label matcher).
_REF = re.compile(r'input\.(\w+)\["((?:[^"\\]|\\.)*)"\]')

Fact = dict[str, object]


def _queue_entry(row: object) -> Fact | None:
    """Read one entry of the committer's answer: its key, state and waypoints, all text.

    Returns:
        The entry, or None when it is not an object holding a text key, a text state and a list of
        text waypoints.

    """
    if not isinstance(row, dict):
        return None
    held: dict[str, object] = row
    key, state, named = held.get("key"), held.get("state"), held.get("waypoints")
    if not isinstance(key, str) or not isinstance(state, str):
        return None
    if not isinstance(named, list):
        return None
    waypoints: list[object] = named
    if not all(isinstance(symbol, str) for symbol in waypoints):
        return None
    return {"key": key, "state": state, "waypoints": [str(w) for w in waypoints]}


def commit_queue_fact(code: int, out: str) -> Fact | None:
    """Read `mikemol-commit REPO --in-gate --json` into the commit_queue fact (nemik:W2437).

    Pure: the committer's exit status and output in, the fact out. An answer that could not be
    read is None, which a witness sees as undefined and never as an empty queue: a failed run, text
    that is not JSON, a value that is not a list, or one entry of another shape.

    Args:
        code: The committer's exit status.
        out: Its standard output.

    Returns:
        `entries` (each a key, a state and its waypoints, in the committer's order), `empty`, and
        `waypoints` (every symbol any entry names, sorted); None when the answer cannot be read.

    """
    if code != 0:
        return None
    try:
        raw: object = json.loads(out)
    except ValueError:
        return None
    if not isinstance(raw, list):
        return None
    rows: list[object] = raw
    entries: list[Fact] = []
    named: set[str] = set()
    for row in rows:
        entry = _queue_entry(row)
        if entry is None:
            return None
        entries.append(entry)
        symbols = entry["waypoints"]
        if isinstance(symbols, list):
            names: list[object] = symbols
            named.update(str(symbol) for symbol in names)
    return {"entries": entries, "empty": not entries, "waypoints": sorted(named)}


def _commit_queue(key: str) -> Fact | None:
    """`<repo>`: the commits that repo's gate holds now, queued or gating.

    Returns:
        commit_queue_fact of the committer's answer for the clone under the nemik root, or None
        when the key is not a plain repo name or names no clone there.

    """
    path = default_root() / key
    # Queue data, not trusted: a plain repo name that is a clone under the root.
    if (
        not re.fullmatch(r"[\w.-]+", key)
        or key in {".", ".."}
        or not (path / ".git").exists()
    ):
        return None
    code, out = commit_queue_answer(path)
    return commit_queue_fact(code, out)


def redact_home(text: str) -> str:
    """Hide the home directories' parent in `text`, as the writer's evidence check would refuse it.

    Returns:
        `text` with each `<home parent>/` written as `<home>/`; unchanged when the parent is empty.

    """
    parent = str(Path.home().parent).rstrip("/")
    return text.replace(f"{parent}/", "<home>/") if parent else text


class Alert(TypedDict):
    """One alert in vmalert's answer."""

    name: str
    state: str
    labels: dict[str, str]


class Sample(TypedDict):
    """One series of a VictoriaMetrics instant query: its timestamp and value, as text."""

    value: list[str]


# nemik:W3100: a key that may be absent is NotRequired, not `total=False` on the class: the pinned
# Codon cannot parse a class keyword argument.
class Data(TypedDict):
    """The `data` of either answer: `alerts` from vmalert, `result` from a query."""

    alerts: NotRequired[list[Alert]]
    result: NotRequired[list[Sample]]


class Body(TypedDict):
    """A successful answer of vmalert or VictoriaMetrics."""

    status: NotRequired[str]
    data: NotRequired[Data]


class Expression(TypedDict):
    """One expression of an opa eval answer."""

    value: object


class OpaResult(TypedDict):
    """One result of an opa eval answer."""

    expressions: list[Expression]


class OpaAnswer(TypedDict):
    """opa eval's `--format json` answer."""

    result: NotRequired[list[OpaResult]]


class Card(TypedDict):
    """The fields of a queue card that this module reads."""

    symbol: NotRequired[str]
    status: NotRequired[str]
    witness: NotRequired[str]
    witness_lang: NotRequired[str]
    blocked_on: NotRequired[list[str]]


class Queue(TypedDict):
    """A paths-forward.json, as far as this module reads it."""

    waypoints: NotRequired[list[Card]]


def _pid(key: str) -> Fact | None:
    """`localhost/<pid>[@<starttime>]`. Only the local host is observable for now (open question).

    Returns:
        The process's alive flag and start time, or None when it cannot be observed.

    """
    host, _, rest = key.partition("/")
    if host != "localhost":
        return None
    pid, _, start = rest.partition("@")
    stat = Path(f"/proc/{pid}/stat")
    try:
        fields = stat.read_text(encoding="utf-8").rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError):
        return {"alive": False}
    except (OSError, IndexError, ValueError):
        return None
    # starttime (field 22) guards against PID reuse: a different process with this PID is not ours.
    return {"alive": not start or fields[19] == start, "start": fields[19]}


def _file(key: str) -> Fact | None:
    return {"exists": Path(key).exists()}


def _git_ref(key: str) -> Fact | None:
    """`<repo>@<ref>` in the local clone under the nemik root: whether it resolves, and to what.

    Returns:
        Whether the ref resolves and its sha, or None when the key is not an observable ref.

    """
    repo, sep, rev = key.partition("@")
    path = default_root() / repo
    # Queue data, not trusted: a plain repo name, and a ref git cannot read as an option.
    if (
        not sep
        or not re.fullmatch(r"[\w.-]+", repo)
        or repo in {".", ".."}
        or rev.startswith("-")
        or not (path / ".git").exists()
    ):
        return None
    out = capture(
        [
            "git",
            "-C",
            str(path),
            "rev-parse",
            "--verify",
            "--quiet",
            f"{rev}^{{commit}}",
        ]
    )
    return {"exists": out.returncode == 0, "sha": out.stdout.strip()}


HTTP_ERROR = 400


def _read(parts: urllib.parse.SplitResult) -> tuple[int, bytes]:
    """Fetch the URL's path and query over http.client and close the connection.

    Returns:
        The response status and its whole body.

    """
    connect = (
        http.client.HTTPSConnection
        if parts.scheme == "https"
        else http.client.HTTPConnection
    )
    conn = connect(parts.netloc, timeout=5)
    try:
        conn.request("GET", f"{parts.path}?{parts.query}")
        reply = conn.getresponse()
        return reply.status, reply.read()
    finally:
        conn.close()


def _get(env: str, path: str, params: dict[str, str]) -> Body | None:
    """GET <$env><path> as JSON; None when the endpoint is unset or unreachable (cannot observe).

    The address comes from the environment, not from here: on luthen,
    `luthen-observability/checks/endpoints_query --side host vmalert-http|vmsingle-http`.

    Returns:
        The parsed JSON body of a successful query, or None when it cannot be observed.

    """
    base = os.environ.get(env)
    if not base:
        return None
    parts = urllib.parse.urlsplit(
        f"{base.rstrip('/')}{path}?{urllib.parse.urlencode(params)}"
    )
    try:
        status, raw = _read(parts)
        body: Body = json.loads(raw)
    except (OSError, ValueError, http.client.HTTPException):
        return None
    if status >= HTTP_ERROR:
        return None
    return body if body.get("status") == "success" else None


def _alert(key: str) -> Fact | None:
    """`<alertname>[{label="v",...}]`: firing | pending | inactive (absent from vmalert's list).

    Returns:
        The alert's state, or None when it cannot be observed.

    """
    m = re.fullmatch(r"(\w+)(?:\{(.*)\})?", key)
    body = _get("NEMIK_VMALERT_URL", "/api/v1/alerts", {}) if m else None
    if m is None or body is None:
        return None
    pairs: list[tuple[str, str]] = re.findall(r'(\w+)="([^"]*)"', m.group(2) or "")
    want = dict(pairs)
    states = [
        a["state"]
        for a in body["data"]["alerts"]
        if a["name"] == m.group(1)
        and all(a["labels"].get(k) == v for k, v in want.items())
    ]
    return {
        "state": "firing" if "firing" in states else "pending" if states else "inactive"
    }


def _promql(key: str) -> Fact | None:
    """Run an instant query: its sample values, and whether the result is empty.

    Returns:
        The sample values and whether the result is empty, or None when unobservable.

    """
    body = _get("NEMIK_VM_URL", "/api/v1/query", {"query": key})
    if body is None:
        return None
    values = [float(r["value"][1]) for r in body["data"]["result"]]
    return {"values": values, "empty": not values}


LUTHEN = "luthen-observability"
EXPORTER = "checks.host_apply_export"
EXPORTER_TIMEOUT_S = 60


def host_apply(root: Path) -> hostapply.HostApply | hostapply.NoExport:
    """Read `<root>/host-apply.json`, else run luthen's exporter from its venv.

    The same two sources, in the same order, as nemik's liveness read (`nemik.wake.read_liveness`).

    Args:
        root: The fleet's root.

    Returns:
        The export, or NoExport when there is neither a file nor a runnable exporter. An export
        that cannot be read raises ValueError or OSError.

    Raises:
        ValueError: when the exporter failed.

    """
    read = hostapply.load_file(root)
    luthen = root / LUTHEN
    python = luthen / ".venv" / "bin" / "python"
    if isinstance(read, hostapply.HostApply) or not python.exists():
        return read
    command = [str(python), "-m", EXPORTER]
    try:
        done = capture(command, cwd=luthen, timeout=EXPORTER_TIMEOUT_S)
    except TimeoutExpired as exc:
        message = f"host-apply export unreadable: {exc}"
        raise ValueError(message) from exc
    if done.returncode != 0:
        message = f"host-apply export unreadable: exporter exited {done.returncode}"
        raise ValueError(message)
    return hostapply.parse(done.stdout)


def _apply(key: str) -> Fact | None:
    """Say whether a row of luthen's host-apply export has a live file matching its source.

    nemik:W233. `applied` is true only for a fresh, well-formed export that carries an applied
    mark for the row; a row the export does not hold, or an export that cannot be read, is
    undefined (never counted as done).

    Returns:
        The row's host-apply fact, or None when it is undefined.

    """
    try:
        export = host_apply(default_root())
    except (OSError, ValueError):
        return None
    if isinstance(export, hostapply.NoExport):
        return None
    now = datetime.now(UTC).isoformat(timespec="seconds")
    seen = hostapply.fact(export, key, now)
    if isinstance(seen, hostapply.NoSuchRow):
        return None
    mark = seen.row.applied
    said: Fact = {
        "applied": seen.holds,
        "unobservable": False,
        "at": None,
        "digest": None,
        "as_of": seen.as_of,
        "stale": seen.stale,
    }
    if isinstance(mark, hostapply.Applied):
        said["at"], said["digest"] = mark.at, mark.digest
    elif mark.why == hostapply.UNOBSERVABLE:
        # nemik:W259: a row the exporter could not read is unknown, not "not yet": undefined.
        return None
    return said


# `input.now` (RFC 3339, UTC) is always present, so a time witness needs no observer:
# `time.parse_rfc3339_ns(input.now) >= time.parse_rfc3339_ns("2026-10-01T00:00:00Z")`.
OBSERVERS: dict[str, Callable[[str], Fact | None]] = {
    "pid": _pid,
    "file": _file,
    "git_ref": _git_ref,
    "alert": _alert,
    "promql": _promql,
    "apply": _apply,
    "commit_queue": _commit_queue,
}


def facts(query: str, now: datetime | None = None) -> tuple[Fact, list[str]]:
    """(input document, unobservable refs) for exactly the facts `query` references.

    Returns:
        The input document, and the refs that could not be observed.

    """
    observed: dict[str, dict[str, Fact]] = {}
    missing: list[str] = []
    refs: list[tuple[str, str]] = _REF.findall(query)
    for obs, raw in refs:
        key: str = json.loads(f'"{raw}"')  # Rego and JSON share string escapes
        fn = OBSERVERS.get(obs)
        fact = fn(key) if fn else None
        if fact is None:
            missing.append(f'{obs}["{key}"]')
        else:
            observed.setdefault(obs, {})[key] = fact
    doc: Fact = {"now": (now or datetime.now(UTC)).isoformat()}
    doc.update(observed)
    return doc, missing


def fact_of(doc: Fact, observer: str, key: str) -> Fact:
    """Read one observed fact out of an input document that `facts` built.

    An observer or a key the document lacks is a KeyError from the index itself, not raised here.

    Args:
        doc: The input document.
        observer: The observer's name, as in `input.<observer>["<key>"]`.
        key: The observer's key.

    Returns:
        The fact the observer gave for the key.

    Raises:
        TypeError: When the document holds the observer as anything but a table of facts.

    """
    observed = doc[observer]
    if not isinstance(observed, dict):
        msg = (
            f"the input document holds {observer} as a table of facts, got {observed!r}"
        )
        raise TypeError(msg)
    table: dict[str, Fact] = observed
    return table[key]


def opa_json(query: str, doc: object, data: list[str]) -> object:
    """Run `opa eval` once, the one place nemik starts the pinned opa (nemik:W646).

    Args:
        query: The Rego query.
        doc: The input document, given on stdin.
        data: Policy files to load with --data.

    Returns:
        opa's parsed JSON answer, or None when opa is unavailable or exits non-zero.

    """
    # nemik:W535: the one pinned-opa resolution, shared with pathsforward; NEMIK_OPA names it.
    named = {"OPA_BIN": os.environ.get("NEMIK_OPA") or os.environ.get("OPA_BIN", "")}
    try:
        opa = resolve({k: v for k, v in named.items() if v})
    except OpaUnavailableError:
        return None
    argv = [opa, "eval", "--format", "json"]
    for path in data:
        argv += ["--data", path]
    out = capture([*argv, "--stdin-input", query], input_text=json.dumps(doc))
    if out.returncode != 0:
        return None
    answer: object = json.loads(out.stdout)
    return answer


def _result_values(results: list[object]) -> list[object] | None:
    """Read the expression values of the first result of an opa answer.

    Returns:
        The values, or None when the first result is not an object holding a list of objects that
        each hold a value.

    """
    first = results[0]
    if not isinstance(first, dict):
        return None
    held: dict[str, object] = first
    listed = held.get("expressions")
    if not isinstance(listed, list):
        return None
    expressions: list[object] = listed
    values: list[object] = []
    for expression in expressions:
        if not isinstance(expression, dict):
            return None
        cell: dict[str, object] = expression
        if "value" not in cell:
            return None
        values.append(cell["value"])
    return values


def verdict_of(parsed: object) -> str:
    """Give 'true', 'false' or 'undefined' for one parsed `opa eval` answer.

    Returns:
        'false' for an answer with no result, or with a false expression in its first result;
        'true' when every expression of the first result is not false; 'undefined' when the
        answer is not the shape opa prints (an object whose result is a list of objects, each
        holding a list of expressions that each hold a value).

    """
    if not isinstance(parsed, dict):
        return "undefined"
    held: dict[str, object] = parsed
    found = held.get("result") or []
    if not isinstance(found, list):
        return "undefined"
    results: list[object] = found
    if not results:
        return "false"
    values = _result_values(results)
    if values is None:
        return "undefined"
    return "true" if all(value is not False for value in values) else "false"


def evaluate(query: str, doc: Fact, missing: list[str]) -> str:
    """Give 'true', 'false' or 'undefined'.

    Returns:
        The verdict string.

    """
    if missing:
        return "undefined"
    return verdict_of(opa_json(query, doc, []))


def is_rego(query: str, lang: str = "") -> bool:
    """Whether `query` is a Rego witness.

    nemik:W539: a waypoint declares its language (`--witness-lang rego|promql`, the card's
    `witness_lang`), and that is read first. Only a witness without the field is sniffed: it is
    Rego when it reads `input` (an observer fact, or `input.now`), since a PromQL expression cannot
    name `input.` (a metric name has no dot), and anything else is PromQL.

    Returns:
        True when the witness is Rego, false when it is PromQL.

    """
    if lang in {"rego", "promql"}:
        return lang == "rego"
    return re.search(r"\binput\.", query) is not None


def witness(
    query: str, now: datetime | None = None, lang: str = ""
) -> tuple[str, dict[str, object], list[str]]:
    """Give 'true', 'false' or 'undefined' for a waypoint's witness, with the facts that decided it.

    nemik:W501: a witness that is a bare PromQL expression holds while its instant query returns a
    sample, the PromQL meaning of a comparison (`x > y` returns the series only while it is true)
    and what `--wait` has always done with one; luthen-observability:W1054 stores its executor-load
    witness that way, and no Rego wrapper (and its escaped quotes) needs writing by hand.

    Returns:
        The verdict, the facts that decided it, and the refs that could not be observed.

    """
    if not is_rego(query, lang):
        stamp = (now or datetime.now(UTC)).isoformat()
        fact = _promql(query)
        if fact is None:
            return "undefined", {"now": stamp}, [f'promql["{query}"]']
        verdict = "false" if fact["empty"] else "true"
        return verdict, {"now": stamp, "promql": {query: fact}}, []
    doc, missing = facts(query, now)
    return evaluate(query, doc, missing), doc, missing


def open_witnesses(root: Path) -> list[tuple[str, Path, str, str, str]]:
    """(repo, queue path, symbol, query, lang) for every witnessed waypoint not yet done.

    `lang` is the card's declared witness_lang, or "" when it declares none (nemik:W539).

    Returns:
        One (repo, queue path, symbol, query, lang) tuple per open witnessed card.

    """
    out: list[tuple[str, Path, str, str, str]] = []
    for repo, path in workstream_files(root, QUEUE):
        try:
            data: Queue = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for w in data.get("waypoints", []):
            if w.get("witness") and w.get("status") != "done":
                lang = w.get("witness_lang") or ""
                out.append((repo, path, w["symbol"], w["witness"], lang))
    return out


def queue_texts(root: Path) -> dict[str, str]:
    """Read every workstream's queue under a fleet root (nemik:W851).

    Args:
        root: The fleet root, holding each repo's directory.

    Returns:
        {repo: the text of its paths-forward.json}; an unreadable queue is left out.

    """
    out: dict[str, str] = {}
    for other, path in workstream_files(root, QUEUE):
        try:
            out[other] = path.read_text(encoding="utf-8")
        except OSError:
            continue
    return out


def waiters(root: Path, repo: str, sym: str) -> dict[str, list[str]]:
    """{repo: [W<n>, ...]} for every open waypoint blocked on repo:sym (or on sym within repo).

    Returns:
        The symbols of the waiting cards, by repo.

    """
    out: dict[str, list[str]] = {}
    for other, text in queue_texts(root).items():
        try:
            data: Queue = json.loads(text)
        except ValueError:
            continue
        for w in data.get("waypoints", []):
            on = w.get("blocked_on") or []
            if w.get("status") == "blocked" and (
                f"{repo}:{sym}" in on or (other == repo and sym in on)
            ):
                out.setdefault(other, []).append(w["symbol"])
    return out


def wake(root: Path, repo: str, sym: str, query: str, now: str) -> list[Path]:
    """nemik:W61, W851: a letter in each waiting repo's inbox (the nemik:W4 channel).

    A letter reaches a dormant repo at no token cost until someone wakes it. A live loop reads it
    on its next tick, where --prune-landed (local) or the named foreign blocker shows the work is
    now free.

    Within the card's own repo the waiting cards get one letter that carries the witness query.
    Across repos every edge of the card (blocked_on, caused_by, enables; workrows.edges_of) gets
    its own letter through the delivery record (deliver, W850), so a rerun, or a letter its reader
    deleted, sends nothing again. Waiters were the only edge kind this once saw.

    Returns:
        The paths of the letters written.

    """
    written: list[Path] = []
    syms = waiters(root, repo, sym).get(repo, [])
    inbox = root / repo / "inbox"
    if syms and inbox.is_dir():
        letter = inbox / f"{now[:10]}-nemik-witness-{repo}-{sym}.md"
        letter.write_text(
            f"# nemik → {repo}: {repo}:{sym} is done (its witness held)\n\n"
            f"`nemik-witnesses --apply` observed at {now}:\n\n    {query}\n\n"
            f"Waiting on it here: {', '.join(syms)}. "
            f"Each is blocked on `{sym}`, which is now done.\n"
            "`mikemol-paths-forward --prune-landed --root <fleet root>` prunes it.\n",
            encoding="utf-8",
        )
        written.append(letter)
    written += deliver(root, queue_texts(root), (repo, sym), "done", now[:10])
    return written


# nemik:W850: the delivery record (nemik.delivery) is a dotfile in the fleet root, so no tool
# mistakes it for a repo directory and a letter its reader deleted is still recorded as sent.
RECORD = ".nemik-delivered"


def deliver(
    root: Path, queues: dict[str, str], card: tuple[str, str], outcome: str, day: str
) -> list[Path]:
    """nemik:W850 (W547): one inbox letter per cross-repo edge of a done or dropped card, once.

    Walks the card's edges (workrows.edges_of), keeps those the record does not show as sent
    (delivery.owed), writes a letter into the other repo's inbox for each, and stamps the record
    only for a letter it wrote. A repo with no inbox is skipped and stays owed, so a later run
    delivers it once the inbox exists.

    Args:
        root: The fleet root, holding each repo's directory.
        queues: Each repo's name and the text of its paths-forward.json.
        card: The finished card as (repo, symbol), the symbol `W<n>`.
        outcome: `done` or `dropped`.
        day: Today's date, `YYYY-MM-DD`.

    Returns:
        The letters written this run.

    """
    repo, sym = card
    record = root / RECORD
    try:
        seen = record.read_text(encoding="utf-8")
    except OSError:
        seen = ""
    written: list[Path] = []
    for edge in owed(seen, repo, sym, edges_of(queues, repo, sym)):
        inbox = root / edge[1] / "inbox"
        if not inbox.is_dir():
            continue
        letter = inbox / edgeletters.name(day, repo, sym, edge)
        letter.write_text(
            edgeletters.text(repo, sym, edge, outcome, day), encoding="utf-8"
        )
        with record.open("a", encoding="utf-8") as fh:
            fh.write(stamp(repo, sym, edge, day))
        written.append(letter)
    return written


# nemik:W258, W1662: `nemik-witnesses --wait` waits on a witness, so a session can background it
# and get one notification. This was nemik.witwait until it moved here: it needs _get, is_rego
# and witness from this module, and this module's main called it, a cycle.
#
# Three outcomes, and unknown is not false: exit 0 it holds (prints the observed value and when it
# first held); exit 1 the timeout passed and the last poll said not yet (prints that last value,
# never an empty line); exit 2 it cannot be evaluated (the probe is unreachable, the endpoint is
# unset or the query is bad; a few consecutive unknown polls are tolerated, more than TOLERATE, or
# an unknown last poll at the timeout, is exit 2). A bare PromQL expression holds when its
# instant-query result is non-empty; a query that names input.<observer> is Rego, decided by opa.
HELD, NOT_YET, UNKNOWN = "held", "not-yet", "unknown"
EXIT_HELD, EXIT_TIMEOUT, EXIT_UNKNOWN = 0, 1, 2
TOLERATE = 3
_SECONDS = {"s": 1, "m": 60, "h": 3600, "d": 86400}
_DURATION = re.compile(r"(\d+)([smhd])")


def seconds(text: str) -> float:
    """Read a duration such as `90s`, `30m`, `12h` or `1d`.

    Returns:
        the number of seconds.

    Raises:
        ValueError: when the text is not a whole number and one of s, m, h, d.

    """
    m = _DURATION.fullmatch(text.strip())
    if m is None:
        msg = f"not a duration (use 90s, 30m, 12h or 1d): {text!r}"
        raise ValueError(msg)
    return float(int(m[1]) * _SECONDS[m[2]])


def rego_poll(query: str, lang: str = "") -> Callable[[], tuple[str, str]]:
    """Poll a Rego witness over the observers.

    Returns:
        a function giving (state, what was seen).

    """

    def poll() -> tuple[str, str]:
        verdict, doc, missing = witness(query, lang=lang)
        facts: dict[str, object] = {k: v for k, v in doc.items() if k != "now"}
        seen = json.dumps(facts, sort_keys=True)
        if verdict == "true":
            return HELD, seen
        if verdict == "false":
            return NOT_YET, seen
        return UNKNOWN, f"cannot observe {', '.join(missing) or 'the query'}"

    return poll


def promql_poll(expr: str) -> Callable[[], tuple[str, str]]:
    """Poll a PromQL instant query; it holds while the result is non-empty.

    Returns:
        a function giving (state, what was seen).

    """

    def poll() -> tuple[str, str]:
        body = _get("NEMIK_VM_URL", "/api/v1/query", {"query": expr})
        if body is None:
            return UNKNOWN, "probe unreachable, or NEMIK_VM_URL is unset"
        try:
            values = [float(r["value"][1]) for r in body["data"]["result"]]
        except (KeyError, IndexError, TypeError, ValueError):
            return UNKNOWN, "the probe returned a result nemik cannot read"
        if values:
            keep = 5  # a wait prints a readable value, not forty-nine series
            shown = ", ".join(f"{v:g}" for v in values[:keep])
            more = f" (+{len(values) - keep} more series)" if len(values) > keep else ""
            return HELD, shown + more
        return NOT_YET, "empty result (the expression is false, or no series)"

    return poll


def poller(query: str, lang: str = "") -> Callable[[], tuple[str, str]]:
    """Choose the evaluator for a query: its declared language, else Rego when it reads `input`.

    Returns:
        the poll function.

    """
    return rego_poll(query, lang) if is_rego(query, lang) else promql_poll(query)


def wait(
    poll: Callable[[], tuple[str, str]],
    window: tuple[float, float],
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    stamp: Callable[[], str] = lambda: datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
) -> tuple[int, str]:
    """Poll until the witness holds, the timeout passes, or it cannot be evaluated.

    `window` is (timeout_s, every_s): how long to wait, and how long between polls.

    Returns:
        (exit code, the one line to print).

    """
    timeout_s, every_s = window
    deadline = clock() + timeout_s
    last, unknowns = "never observed", 0
    while True:
        state, seen = poll()
        if state == HELD:
            return EXIT_HELD, f"HELD at {stamp()}: {seen}"
        unknowns = unknowns + 1 if state == UNKNOWN else 0
        last = seen
        if unknowns > TOLERATE:
            return EXIT_UNKNOWN, f"UNKNOWN after {unknowns} polls: {seen}"
        if clock() + every_s > deadline:
            if unknowns:
                return EXIT_UNKNOWN, f"UNKNOWN at the timeout: {last}"
            return EXIT_TIMEOUT, f"TIMEOUT, last value: {last}"
        sleep(every_s)


VALUED = ["--root", "--wait", "--lang", "--timeout", "--every"]
SWITCHES = ["--apply"]
LANGS = ["rego", "promql"]
BAD_USAGE = 2  # argparse's exit status for a command line it could not read
USAGE = (
    "usage: nemik-witnesses [--root ROOT] [--apply] [--wait QUERY] "
    "[--lang {rego,promql}] [--timeout TIMEOUT] [--every EVERY]"
)


class Options:
    """nemik-witnesses's command line (nemik:W1970: read with nemik.flags, not argparse)."""

    root: Path
    apply: bool
    wait: str | None
    lang: str
    timeout: str
    every: str
    errors: list[str]

    def __init__(self, words: list[str]) -> None:
        """Read the options out of the words after the program name.

        Args:
            words: the command line.

        """
        flags = parse_flags(words, VALUED, SWITCHES)
        self.errors = list(flags.errors)
        self.errors.extend(f"unrecognized arguments: {word}" for word in flags.rest)
        self.root = Path(flags.first("--root", str(default_root())))
        self.apply = flags.has("--apply")
        self.wait = flags.first("--wait", "") or None
        self.lang = flags.first("--lang", "")
        self.timeout = flags.first("--timeout", "12h")
        self.every = flags.first("--every", "30s")
        if self.lang and self.lang not in LANGS:
            self.errors.append(f"argument --lang: invalid choice: {self.lang!r}")


def read_options(argv: list[str] | None = None) -> Options:
    """Read the command line, apart from main so a test can check it.

    Args:
        argv: the command line, or None for sys.argv.

    Returns:
        The options, with the errors argparse would have refused the command line for.

    """
    return Options(command_line() if argv is None else argv)


def main(argv: list[str] | None = None) -> None:
    """Run nemik-witnesses: evaluate every open witness, or wait on one query.

    With --wait it polls the query and exits 0 when it held, 1 on timeout and 2 when it cannot be
    evaluated or its interval is malformed. Otherwise it prints a verdict per open witness, and
    with --apply marks the waypoints whose witness held as done through the installed writer,
    then writes a wake letter to each waiting repo.

    Args:
        argv: the command line, or None for sys.argv.

    Raises:
        SystemExit: with the --wait code, or 2 when the command line could not be read.

    """
    args = read_options(argv)
    if args.errors:
        warn(USAGE)
        warn("nemik-witnesses: error: " + "; ".join(args.errors))
        raise SystemExit(BAD_USAGE)
    if args.wait:
        try:
            limit, step = seconds(args.timeout), seconds(args.every)
        except ValueError as err:
            warn(f"nemik-witnesses: {err}")
            raise SystemExit(2) from err
        code, line = wait(poller(args.wait, args.lang), (limit, step))
        say(line)
        raise SystemExit(code)
    # nemik:W97: the queue's one writer is the installed mikemol-paths-forward, beside this
    # interpreter in the same .venv (host, or bazel's //:.venv). Missing is a failure, reported,
    # never a skip.
    pf = Path(sys.executable).parent / "mikemol-paths-forward"
    for repo, path, sym, query, lang in open_witnesses(args.root):
        verdict, doc, missing = witness(query, lang=lang)
        note = f"  cannot observe {','.join(missing)}" if missing else ""
        # nemik:W539: a witness with no declared language is sniffed; say so, so the count can fall
        # to 0
        sniffed = "  language sniffed (no witness_lang)" if not lang else ""
        say(f"WITNESS {repo}:{sym} {verdict}{note}{sniffed}")
        if args.apply and verdict == "true":
            observed = {k: v for k, v in doc.items() if k != "now"}
            if not pf.exists():
                warn(
                    f"APPLY FAILED {repo}:{sym} ({pf} is not installed)",
                )
                continue
            code, said = run_writer(
                [
                    "--state",
                    str(path),
                    "--update",
                    sym,
                    "--status",
                    "done",
                    "--evidence-append",
                    redact_home(
                        f"witness held at {doc['now']}: "
                        f"{json.dumps(observed, sort_keys=True)}"
                    ),
                ]
            )
            if code:
                # the writer's own refusal line, so a loop that fails every five minutes says why
                warn(
                    f"APPLY FAILED {repo}:{sym} (mikemol-paths-forward exit {code}): "
                    f"{(said.splitlines() or ['no output'])[-1]}",
                )
                continue
            for letter in wake(args.root, repo, sym, query, str(doc["now"])):
                say(f"WOKE {letter}")
