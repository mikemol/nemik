# Why the codon baseline stops at 130, and what would move it

Measured 2026-11-05 at 151ec05 (codon baseline 130 entries, ruff 0, mypy 0). Cards: nemik:W1411
(the campaign), nemik:W1671 (the batch design), nemik:W1672 (the last cheap row).

Every ratchet's target is zero and no floor may be declared (operator, host transcript 695f3e0a
line 141395: "A declared floor is a temptation to declare a problem too hard to solve."). This page
is therefore not a floor. It names what stands between 130 and zero, so each wall can be taken down
on purpose.

## How the census reads a row

`tests/test_codon_census.py` compiles `import nemik.<module>` for every module with the pinned
Codon, twice: as written, and with `from __future__ import annotations` stripped. A module is
listed in `codon-baseline.json` with the first error of each mode.

A probe compile stops at the FIRST error. The listed error is therefore the nearest blocker, not the
only one: `queuerows` reads `datetime.UTC`, and once that is fixed it still imports `rdflib`. The
census itself is the same compile loop over every module, so its 7 to 8 minutes is paid once per
stack, however many rows the stack changes. Batching rows into one stack is right; writing "all the
probes" first cannot list the blockers, because the compiler never gets past the first.

## The closure map

A module compiles only if everything it imports, directly or through other nemik modules, compiles.
The static map reads each module's blocked imports by `ast` and unions them over its nemik import
closure (the scratch script is `codonclosure.py`; committing it as `tools/codon_closure.py` is
open on W1411). At 151ec05, about 58 of the 65 listed modules reach `adapter`, and through it the
walls below.

## The walls

| wall | what it blocks | what would retire it |
|---|---|---|
| `rdflib` (adapter and everything importing it) | about 58 rows | an rdflib-free core of adapter (a pure row model beside an rdflib view) AND each of the nine modules that import rdflib directly moving to it; measured below: removing this wall alone frees no row |
| the `mikemol.*` libraries (`procrun`, `pathsforward`, `endpoints`, `otlp`) | `work`, `ask_cli`, `alarm`, `endpoint`, `marks`, `pins` and their dependents | measured 2026-11-05: the census does not stage the libs, and the venv's `mikemol` has no top-level `__init__.py`; with both added, `mikemol.procrun` compiles but `mikemol.procrun.proc` stops at `no module named select` (it also imports `subprocess`) and `mikemol.pathsforward.lock` at a dataclass decorator. So the libraries themselves do not compile: an mtools question, or nemik's own thin stand-ins for the few calls it makes |
| `argparse`, `tomllib`, `shutil`, `subprocess`, `shlex` | the CLI modules, config readers | the CLI shells moved into a module already in the baseline (what W1668, W1669 and W1672 did for `critical`, `wake` and `floorasks`), and a Codon-compatible TOML reader |
| `dataclasses` decorator arguments, `fractions`, `weakref`, `contextlib`, `collections.abc`, `hashlib`, `importlib.*` | `cards`, `flow`, `issues`, `projection`, `salience`, `score`, `index`, `shaclcache`, `cachestore`, `marks` | per module: plain classes for `@dataclass(frozen=True)` (the pinned Codon accepts plain classes), a `typing` or builtin spelling for the others |
| strict typing | `apischema` (import row FREED by nemik:W2043): its `SCALAR` table mixed string and list values and Codon types the dict strictly | the import row is done: the schemas are built on an arena of typed nodes (`jsonarena`, `jsonparse`, `schemagen`) and returned as JSON text; the dict makers are `serve.py` and the tests. Not done: `apischema.load` and `unmanifested` still read JSON as an untyped object and do not compile when called (nemik:W2049). The import-and-call census (`tools/codon_call.py`) found that `import` alone can pass where a call fails |
| `from __future__`, `TYPE_CHECKING`, keyword-only `*,` markers | the stripped-mode errors of `alarm`, `calendars`, `check`, `history`, `hostapply`, `rank`, `stackable_cli`, `wake` (the bare star-comma, a syntax error) | per module, mechanical, but each module sits behind another wall as well. Tuple `except` is NOT a blocker: `roundcli` and `pacecli` use it and are not in the baseline (corrected 2026-11-05 after the cold review) |

## What the pattern buys

A CLI shell moved into a module that is already in the baseline removes the pure core's row at no
cost: the baseline loses two entries (one per mode) and gains none. W1672 is the last cheap
instance (`floorasks`). A new hub module would add two entries of its own, so it pays only when it
frees three or more rows.

## When a feature needs a walled module (nemik:W2759, W1978)

The closure rule runs forward too: a NEW module that imports a walled one reaches every wall in that
module's closure, and brings a row to `codon-baseline.json` and its walls to `codon-walls.json`. Both
are ratchets whose target is zero, so that is a rise, and a rise is refused.

What an author does, in this order:

1. Split the feature. Its pure part (the rule, the arithmetic, the rows) goes in a module whose
   imports all compile, and the call into the walled module in a thin shell.
2. Put the shell in a module that has the wall already: the rise is then none.
3. Take the stand-in before the walled name: `nemik._typing` for `TYPE_CHECKING`, `nemik.jsonarena`
   and `nemik.jsonparse` for JSON, `nemik.tomlreader.read` for TOML, `nemik.clock` for UTC time.
4. Only if none of those fits is it a new row: the card says so and names each wall.

**Compiling is not running.** The census compiles `import nemik.<module>`, and Codon looks into a
function's body only when something calls it. So call it: `codon-runs.json` counts the public functions
that Codon refuses once they are called, and a line in `tests/fixtures/apischema/codon-calls.txt` holds
one call to the same answer in both runtimes. `nemik.tomlreader.loads` took `tomllib` off sixteen rows
here while each call of it failed (nemik:W2034).

## Rows that remain, by cost

1. Single-wall rows with a mechanical fix: none are left that sit outside `adapter` and the
   `mikemol` libraries (`apischema`'s import row was the last, freed by nemik:W2043; its calls remain nemik:W2049) except the dataclass rows `score`,
   `cards`, `flow`, `issues`, `projection`, `salience` (each also reaches `adapter`, so freeing one
   of them alone does not make it compile).
2. There is no single structural move. The first version of this page named the `adapter` split as
   the one lever; the static measurement below shows it frees no row on its own.

## How many walls fall before a row frees

`tools/codon_closure.py`'s functions, applied greedily (2026-11-05, 65 baseline rows): treat one
blocker kind at a time as fixed, most common first, and count the rows whose whole closure is then
empty. Fixing `adapter`'s own blockers alone frees 0 rows, and so does each of the first three kinds.

| fixed so far (cumulative) | rows free |
|---|---|
| `mikemol`, `TYPE_CHECKING`, `collections.abc` | 0 |
| plus `hashlib` | 1 |
| plus `importlib`, `rdflib` | 2 |
| plus `tomllib` | 14 |
| plus `dataclasses` (decorator and import), `argparse` | 20 |
| plus `contextlib`, `fractions`, `weakref` | 31 |
| plus `datetime.UTC`, `pyshacl`, `shutil` | 53 |
| plus `http`, `xml`, `google`, `shlex` | 65 |

So the work is a campaign over about seven kinds before the first fourteen rows free, not a lever.
`tomllib` is the biggest single step (2 to 14 rows) once the kinds before it are fixed. The order
above is by how many closures a kind sits in; a cheaper order may exist and is a question for a
measurement, not a conclusion. This is a static bound from imports, so it overstates what compiles:
a freed row can still fail on a type error, as `apischema.load` still does (nemik:W2049).

## Constructs the compiler refuses that the import table does not see (nemik:W2125, W2140)

`codon-walls.json` counts import walls. Probing `work` (the one module with a single recorded wall)
with the pinned Codon, with its `mikemol.procrun` import stubbed and its `__future__` import removed,
found two more, one at a time:

1. `int | None` as an annotation: "unsupported operand type(s) for |: 'type[int]' and
   'Optional[T.8]'". Three signatures in `work.py` had it.
2. A `json.loads` result bound to `object`: "'object' does not match expected type 'JSON'" (four
   sites).

**Rule: an answer that may be missing is a union of two classes, `A | B`, told apart by
`isinstance`** (nemik:W3127, measured 2026-12-25; the host's review of nemik:W3123). Codon rejects
`X | None`, and so does every alias of it: it cannot import `TypeVar` (so no generic `Opt[X]`, even
behind `if TYPE_CHECKING:`, which Codon does not skip), mypy rejects a bare alias `Opt = Optional`
("not valid as a type"), and ruff's UP045 refuses `Optional[X]`. But it compiles and runs a union of
two classes, and mypy and ruff take it as it is. `nemik.pins` is the example: `Counted(commits)` or
`Uncounted(why)`. The class for the missing answer says why it is missing.

This page used to say that "absent" is a value of the plain type, a named sentinel. It is not: a
sentinel is the same maybe with nothing to check it, and a reader can take `-1` for a number. On
2026-12-25 `src/nemik` had 16 named constants equal to -1, in 14 modules (`git grep -E
"^[A-Z_]+ = -1"`), such as `NO_TICK` (`luthenseries`), `NO_CUTOFF` (`letters`) and `NO_LIMIT`
(`spawn`).

**What else it refuses that no count here shows.** Each was found behind a module's recorded error, so
a module that the model puts one wall from compiling can be several away (`hostapply` is):

| construct | the pinned Codon says | what compiles |
|---|---|---|
| `X \| None` in a signature or a class's field | unsupported operand type(s) for \|: 'type[int]' and 'Optional[T.8]' | a union of two classes |
| `frozenset` | name 'frozenset' is not defined | a `set` |
| `tuple[X, ...]` in a signature | cannot use calls in type signatures | `list[X]` |
| `class P(NamedTuple)` | reference classes cannot inherit tuple classes | a plain class |
| a base class narrowed by `isinstance` to a subclass's field | 'Distance' object has no attribute 'n' | the union, or a method that each subclass overrides |
| `==` on a class whose `__eq__` takes `object` | unsupported operand type(s) for ==: 'Pin' and 'Pin' | `def __eq__[T](self, other: T) -> bool`, as `cards.Card` and `exact` have; `!=` is still refused, so `not a == b` |
| `A(x) if c else B(y)`, one expression of two classes | 'Measured' does not match expected type 'Unmeasured' | an `if` with two `return`s |

The first four stop an import, so the census sees them once the errors before them are gone. The last
three stop only a program that calls the code: `letters` has an `__eq__` that takes `object`, and its
import compiles. An `if __name__ == "__main__":` block makes the census compile the calls too.

**Limit of the `nemik/_typing.py` shim.** Codon compiles a dead `if TYPE_CHECKING:` branch, so the
shim only works where the guarded imports themselves resolve in Codon (stdlib names, as in `cones`). A
guarded third-party or Codon-missing import still walls the module.

**A wall moved into a shim is not a wall removed (nemik:W2125, W2140).** `work` compiles because the
lookup of the tools beside `sys.executable`, which Codon's `sys` lacks, moved into
`nemik/shims/work_cli.py`, a CPython-only entry layer the census does not stage and the wall table does
not count (it counts import lines and a few constructs, not attribute accesses). Both instruments see the
fall and neither sees the moved code. Rule: a wall may move into a shim only when the shim is on a
declared list, with the reason each is not compiled, that the census probes (its first error recorded as
data) and the incidence tool counts. Until that exists, a stack that relocates a wall says so in its body
and gives the net count with the shim's walls included.

## Chains measured on 2026-11-28, one error at a time (nemik:W2036, W2685)

Each chain is the pinned Codon's errors in the order it gave them, on a scratch copy with the earlier
error stubbed, read with `mikemol-codon-probe` on the census's own staging. Where a step is behind
another repo, the card is named. The chains end at the first wall that no nemik-only edit passes.

- **flow** (the owed entry nearest to compiling): `fractions` (carrier: `nemik.exact` on
  `refs/wip/w2499`), then `TYPE_CHECKING` from `typing`, then `collections.abc`, then the annotations
  that spell `Mapping` and `Collection`, which Codon's `typing` also lacks, so they become concrete
  types. The first is a cross-file type change (`Frac` in `salience`, `blocks`) and waits on
  mtools:W2902; the others follow it. `heapq` and `OrderedDict` from `collections` compile.
- **score**: `@dataclass(frozen=True)` (four classes), then `from dataclasses import dataclass` (Codon's
  dataclass is a builtin, the import fails), then `tomllib`, then `importlib.resources`, then
  `frozenset` in the public types (`Bands.behind`, `tagged_band`, `Policy.only`), which is a
  cross-file change. Its mtools side is `pathsforward`: `RefusedError` out of `model.py` into its own
  module (mtools:W3203) and `vector.py` rewritten for `frozenset`, `zip(strict=)` and
  `tuple[T, ...]`, all compiled in scratch.
- **hostapply, pins, endpoint**: `mikemol.procrun.proc` fails at `select`, then `subprocess`: the
  spawn boundary, mtools:W3202 and W1344. Each has its own earlier error as well.
- **staticserve** `http.server`, **witnesses_cli** the `endpoint` import, **index** `weakref`
  (nemik:W1847 carries the release design).

Two negative findings. No entry falls by nemik-only work today (nemik:W2685 holds that reading; it no
longer holds, since `pins` fell on 2026-12-25 by nemik:W3123 with `nemik.spawn` and `nemik.tomlreader`
in place of the libraries). And
Codon compiles `json.loads`, so a JSON reading of bands.toml is available where `tomllib` is not.

The waves (W2024) rank by these chains, not by first error: flow behind W2902, score behind W3203
plus its own four single-file edits plus the cross-file `frozenset` change, then the spawn boundary.

### What moved after 2026-11-28 (main e2d50f09, 2026-12-11)

The first negative finding no longer holds: `nemik.warrants` compiles under the pinned Codon by
nemik-only work (nemik:W2871; `codon-baseline.json` 116 to 114 cells, `codon-walls.json` 697 to 683).
The `tomllib` step in the score and pins chains has a nemik-only spelling in `nemik.tomlreader`
(nemik:W2872), and since 2026-12-26 no module of nemik imports `tomllib` (nemik:W3205). On 2026-12-29
`read` was added to it, which runs under Codon (nemik:W2034). Its callers still take `loads`, a dict
of mixed values, which does not (nemik:W2035). The other chains stand as measured on 2026-11-28.
