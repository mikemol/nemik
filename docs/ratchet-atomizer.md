# The ratchet atomizer: one leaf card per debt key, one umbrella per ratchet row

Design for nemik:W1994 under nemik:W1993. The operator's words (host transcript 695f3e0a, line
142923, uuid 43f11ee8-ffdf-4fe5-a8d7-5a0f4fb6cd90, 2026-11-06T00:49:59.912Z, human origin):
"This is why I want mechanized atomization of ratchet work." The case that prompted it: one rolling
card over about 45 `hooks/pyproject.toml` entries held a second card for days, and nothing could say
which entry mattered. One card per key (a file, or a module) makes such a block precise, or visibly
false; the rules or modes the key owes are listed in the card (a dry run of nemik's own
`codon-baseline.json` on 2026-11-16 gave 122 rows for 61 modules: two leaves per module sharing one
manifest file, which is one edit cone, so the unit is the key, nemik:W1994's decision).

## What it generalizes

`tools/atomize_walls.py` cards the Codon walls: a wall card per blocker kind, a row card per baseline
module waiting on the walls of its import closure. That is one ratchet. The atomizer takes any
declared ratchet.

## Input: rows as data

A row is `(ratchet, key, file, rule)`:

- `ratchet`: the ratchet file the census reads (`codon-baseline.json`, a `pyproject.toml`
  per-file-ignores table, a text baseline).
- `key`: the entry's identity in its own file.
- `file` and `rule`: where the shape has them. A per-file-ignores entry is one `(file, rule)` per
  RULE, so a ratchet's value counts rules, not files. A text baseline lists the line as the key and
  has no rule.

The reader of the census is mtools' (`mikemol-ratchet census --entries`, mtools:W2306): read-only, one
JSON line per entry, the per-entry counts equal the census value. `rows_from_entries` reads those
lines. The census keys an entry by file and rule, so the reader keys a row by its file where it has
one, and it turns a module name into its path for the ratchets it is told hold modules. The plan
function takes the rows as DATA, not the Codon closure, so a test feeds it fixture rows.

A ratchet can be left out, and then it gets no card: one whose entries are write-once can never be
paid down. A dry run on nemik's 952 entries on 2026-12-24 planned 230 such leaves from
`src/nemik/data/retro-handoff-baseline.json`, beside 114 for the two Codon ratchets.

## Output: a dry-run plan

- One umbrella card per ratchet row (the ratchet file, or the file within it that holds the debt).
- One leaf card per KEY (a file, or a module), listing the rules or modes it owes, under its umbrella
  through an `enables` edge. Rows of one key are one leaf: they share a file, so they are one edit.
- The plan is a list of specs (title, manifest, size, waits-on) and is printed by default; `--apply`
  writes it, through the repo's own paths-forward writer and never the file, and never through a
  sibling's queue.

Idempotent by ratchet and key, which the apply step records on each card. A second run finds each card
again, writes its title, manifest and blockers again, and creates none. A partial run is finished by
running it again.

## Close: derived, never by hand

A leaf closes when its key has left the census, that is when every rule or mode it listed is gone.
`settle` derives this (nemik:W1995): given the rows, the ratchets the census read and the leaf cards
held, it names the open cards to close and the cards that were closed while their key is still owed.
This is the half that stops a card claiming a fall the ratchet does not show.

- A leaf is matched by its ratchet and key, never by its title. The title lists the rules owed, so it
  changes when one of two is paid, and it is cut at the writer's limit, so two long keys can share
  one. A spec carries the ratchet and the key. The apply step must record both on the card, find the
  card again by them and rewrite its title, or it would mint a second card for the key. The plan
  refuses two keys of a ratchet that would share a title.
- A ratchet the census could not read has no rows either. Its silence closes nothing.

Not built: closing the cards through the writer, and the nemik-check warning, which wait for the
apply step, since no leaf card exists before it.

## Grouping

Where the ratchet's rows are Python modules and an import graph exists, the leaves of a module wait on
the leaves of the modules it imports, as the hierarchy mode already does for Codon
(`tools/codon_closure.py` own_row deps), so the flow's downstream weight finds the levers (nemik:W1996).
A ratchet with no graph gets its leaves under its umbrella only.

`grouped` does this over a plan, given each file's direct imports as data. A leaf waits on the nearest
files with a card, going past a file that has none. Files that import each other in a loop do not wait
on each other, or neither card could ever start.

## Counts and caveats (read-only, from the published pace of 2026-11-06T00:47:24Z, 106 rows)

106 ratchet rows and 555 entries: mtools 90 rows and 422 entries (`hooks/pyproject.toml` 113,
`.claude/unmanifested-baseline.txt` 124, `pyproject.toml` 30, pkgbuild 17, pathsforward 14, gatecheck
10, importdag 9), nemik 5 rows and 133 (codon 130; the ruff and mypy values were stale), the rest 0.

- A glob-keyed or non-path row may not map to one card per file and rule.
- An `unknown` row carries a stale value and is skipped, not planned.
- mtools' `.claude/unmanifested-baseline.txt` entries ARE cards already: a leaf per entry would
  duplicate them, so that ratchet is excluded, or its leaves are the existing cards.

## Owner

nemik owns the generator, the close derivation and the grouping (the import graph and the flow's
salience are nemik's). mtools owns the census row reader. A fleet tool drains into mtools when a second
repo runs it. Each repo applies the plan to its own queue.

## Order

1. The plan over rows as data, with a test on fixture rows (this design's first code).
2. The close rule and its check (nemik:W1995), after the plan.
3. The grouping by import graph (nemik:W1996), after the plan.
4. The census input (mtools:W2306, landed): `rows_from_entries`. The apply step is still to build.
5. The rolling-blocker check (nemik:W1997) is independent: it reads the landings document.
