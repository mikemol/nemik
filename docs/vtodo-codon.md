# vtodo without the mikemol libraries (nemik:W2565)

`src/nemik/vtodo.py` imports four things from mikemol packages, each a Codon wall. This is the
decision per library, from the library's own source (the vendored wheel under `.venv`) and
vtodo's call sites, read 2026-12-13.

## What vtodo calls

| import | call sites in vtodo.py | what it is |
|---|---|---|
| `mikemol.pathsforward.ics.escape` | lines 219, 220, 222, 248, 284, 285, 287 | RFC 5545 TEXT escaping of one string |
| `mikemol.pathsforward.ics.serialize` | line 321 | fold each content line to 75 octets and join with CRLF |
| `mikemol.pathsforward.vtimezone.vtimezone` | line 108 | the VTIMEZONE lines for a zone over a year range |
| `mikemol.procrun.proc.capture_bytes` | line 468 | `subprocess.run` with captured bytes output, no raise on a non-zero status |

## Order of walls

The first Codon error of `nemik.vtodo` today is `tomllib` (codon-baseline.json, stripped mode),
not any of these four. So porting the four libraries alone does not make the module compile; the
order is tomllib (answered by `nemik.tomlread`, W2034 and W2549), then rdflib (through `cachestore`,
`check` and `adapter`, W2555 and the cachestore row), then the four below. Each port is still worth
doing in its own right, because each is a wall the module would meet next.

## Decision per library

- **ics.escape and ics.serialize: port in tree.** `ics.py` is 79 lines, pure string work, and its
  only import is `collections.abc.Iterable` (a Codon wall on its own, mtools:W1344). An in-tree
  `src/nemik/icswrite.py` with `escape`, `fold` and `serialize` taking `list[str]` is a direct port
  and is tested by parity against the package on a table of strings (backslash, semicolon, comma,
  newline, a line over 75 octets, a multi-byte character that a fold must not split). Same
  discipline as W2557's `ruler.py`: parity test against the package, probe under the pinned Codon in
  both modes.
- **vtimezone: ask, do not port.** `vtimezone.py` is 140 lines and rests on `zoneinfo.ZoneInfo`
  (an `datetime.UTC` import and `dataclass`, mtools:W1341): the transitions come from the tz
  database through a bisect, and Codon has no `zoneinfo`. A port would need a replacement for the
  tz data, which is a different piece of work than a copy. Decision: keep the mikemol package for
  the zone rules and make the call a seam, so the writer takes the zone's VTIMEZONE lines as an
  argument (`list[str]`) and the CLI shell supplies them. Then the Codon-compiled part never
  imports `zoneinfo`, and the one non-compiling call lives in the shell with a card against the
  mtools side (a compile-clean `transitions`, mtools:W1341 and W1344 for `dataclass`).
- **procrun.capture_bytes: do not port a wrapper.** It is `subprocess.run(list(argv), cwd=,
  env=, input=, capture_output=True, check=False, timeout=)`. `subprocess` itself is a Codon wall
  (the socket and subprocess probe is W2922, gating W1912 and W1937). A copy would move the wall,
  not remove it. Decision: the call stays behind the shell seam too; vtodo's compiled part takes
  the bytes the shell captured.

## Consequence

vtodo splits into a pure writer (escape, fold, serialize, the card-to-lines mapping) that can
compile, and a shell (argparse, files, the zone lines, the subprocess call) that cannot yet. The
split needs no new library; it needs `icswrite.py` and the two seams above.

## Not decided here

Whether the shell stays in `vtodo.py` or moves to a `vtodocli.py`; that follows the first probe of
the pure half and is a card of its own.
