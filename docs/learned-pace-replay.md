# How far back a replay of learned pace can reach, per repo

nemik:W1985, for W1984. A replay of the learned paydown pace needs history. This page states how
much exists, as dates and counts, from three sources, each read read-only on 2026-11-27 to 2026-11-29.
A column that was not read is UNKNOWN, not zero.

## The three sources

1. **The queue's git history**: the first and newest commit that carries each repo's
   `.claude/paths-forward.json`, and how many commits touch it (read 2026-11-27 from git objects).
2. **The landings document** (luthen's `landings.json`, as_of 2026-11-29T02:44:59Z, 1469 rows): one
   row per landing, with the repo, the card and the gate seconds.
3. **The ratchet value series** `mikemol.ratchet.value` in luthen's vmsingle (a range query over 400
   days at 2026-11-29T10:13Z, by luthen-observability:W3282). The value series is pushed sparsely, so
   an instant query reads it as absent; only a range query over the window reads it.

## Reach by repo

| repo | queue commits | first to newest queue commit | landings | landings span | value series samples | value series span |
|---|---|---|---|---|---|---|
| luthen-observability | 1809 | 2026-09-19 to 2026-11-27 | 483 | 2026-10-31 to 2026-11-29 | not read | not read |
| nemik | 1384 | 2026-09-26 to 2026-11-27 | 472 | 2026-10-31 to 2026-11-27 | 2786 | 2026-10-29 to 2026-11-27 |
| mtools | 488 | 2026-10-04 to 2026-11-26 | 262 | 2026-10-31 to 2026-11-27 | 26978 | 2026-10-29 to 2026-11-28 |
| amr-skills | 682 | 2026-09-19 to 2026-11-26 | none | | not read | not read |
| el-openglo | 532 | 2026-09-20 to 2026-11-17 | none | | not read | not read |
| linux-sources | 518 | 2026-09-24 to 2026-11-16 | 57 | 2026-11-09 to 2026-11-16 | 652 | 2026-10-29 to 2026-11-21 |
| aeternum | 149 | 2026-09-20 to 2026-11-16 | 30 | 2026-11-16 | 104 | 2026-11-16 |
| gcalculus | 140 | 2026-09-20 to 2026-11-19 | 118 | 2026-11-16 to 2026-11-19 | not read | not read |
| life | 124 | 2026-09-28 to 2026-10-29 | none | | not read | not read |
| skills | 112 | 2026-11-20 to 2026-11-27 | 6 | 2026-11-26 to 2026-11-27 | not read | not read |
| summit | 102 | 2026-09-22 to 2026-10-26 | none | | 1 | 2026-11-21 |
| resumes | 51 | 2026-09-28 to 2026-11-27 | 25 | 2026-11-26 to 2026-11-27 | 120 | 2026-11-26 to 2026-11-27 |
| substrate | 24 | 2026-11-16 to 2026-11-19 | 7 | 2026-11-16 | not read | not read |
| rosettapkg | 11 | 2026-09-24 to 2026-11-15 | 4 | 2026-11-16 | not read | not read |
| estate | 7 | 2026-10-26 to 2026-10-29 | none | | 2 | 2026-10-29 to 2026-11-21 |

Not in the table: the host `.claude` repo (10 queue commits, 2026-11-20 to 2026-11-26) and `paperkit`
(5 landings on 2026-11-17, its queue untracked in git).

## What the windows say

- **Queue history** reaches back 69 days for the two repos that started first (2026-09-19) and 62
  for nemik, but a repo's own queue is only a replay source for its own cards.
- **Landings** reach back 29 days (2026-10-31) for the three busiest repos, and under 4 weeks for
  every other repo that has any. Eleven repos have rows.
- **The value series** reaches back to 2026-10-29 for any repo (the earliest sample), 31 days. Its
  newest samples are stale for aeternum (2026-11-16), estate, linux-sources and summit (2026-11-21):
  those repos have not pushed since, so a replay over them ends there, not at the present.
- A second family, `nemik_ratchet_behind`, reaches back further for nemik's own codon row (oldest
  sample 2026-10-25T23:40:40Z, 180417 samples), but it is the published state of the pace, not the
  ratchet's value, so it is not a replay source for a pace computed from values.

So the common window for a replay over values and landings together is **2026-10-31 to 2026-11-27**,
about four weeks, for nemik, mtools and luthen-observability; the other repos have days.

## Limits

- The value series' sample counts are per repo across all its ratchets; a per-ratchet reach was not
  read. Per-ratchet rows are available from luthen-observability on request.
- The queue commit counts were read on 2026-11-27 and have grown since.
- Landings rows for repos with no landings document entry are shown as none, not as zero: the
  document lists only repos whose gate sent a landing.
