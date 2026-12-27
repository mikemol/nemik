# nemik data model

This document describes what nemik implements as of this commit and what remains design.
Namespaces:

| Prefix | IRI |
|---|---|
| `oslc_cm` | `http://open-services.net/ns/cm#` |
| `prov` | `http://www.w3.org/ns/prov#` |
| `dcterms` | `http://purl.org/dc/terms/` |
| `nemik` | `https://github.com/mikemol/nemik/ns#` (extension vocabulary, `src/nemik/data/nemik.ttl`) |

Node IRIs are `urn:nemik:<repo>` for a workstream, `urn:nemik:<repo>/W<n>` for a waypoint,
`urn:nemik:<repo>/ledger/<line>` for a ledger activity, and `urn:nemik:operator` for the operator.

## Layers

| Layer | Standard | Status |
|---|---|---|
| Each workstream's published state | OSLC CM 3.0 | implemented |
| Derivation: what an activity used, what caused a waypoint | W3C PROV | implemented |
| Rules a queue must satisfy | SHACL | implemented (`nemik-check`) |
| Effort over time | Prometheus text, scraped into VictoriaMetrics | implemented (`nemik-metrics`, `/metrics`) |
| Change feed per workstream | OSLC Tracked Resource Set | implemented (`nemik.trs`; `trs/<repo>/base.ttl` and `changelog.ttl` in the static view) |
| Messages between workstreams | ForgeFed / ActivityStreams | designed, not implemented |

## Waypoint: a queued item

| Queue field (mtools) | RDF |
|---|---|
| waypoint | `a oslc_cm:ChangeRequest` |
| repo | `nemik:workstream <urn:nemik:repo>` |
| `symbol` | `nemik:symbol "W<n>"` |
| `title` | `dcterms:title` |
| `status` ready / working / blocked / done | `oslc_cm:state nemik:Ready`, `nemik:Working`, `nemik:Blocked`, `nemik:Done`: SKOS concepts in `nemik:WaypointStates`. Any other value is kept as a literal and flagged. |
| done | also `oslc_cm:closed true` |
| `enables` | `nemik:enables` a waypoint: local `W<n>`, or `repo:W<n>` in another workstream (mtools 9236d5e) |
| `blocked_on` (free text) | `nemik:blockedOn "text"`, plus `nemik:waitsFor` when unambiguous (see below) |
| `blocked_kind` | `nemik:blockedKind "agent" \| "human"` |
| `touches` | `nemik:touches "tag"` |
| `issued_at` | `dcterms:created` |
| `minted_during` (mtools 2e21902+) | `nemik:mintedDuring "tick" \| "interrupt"`, derived by mtools from the tick lock |
| `caused_by` (mtools 2e21902+) | `prov:wasInformedBy` a waypoint when the value is `W<n>` or `repo:W<n>`, otherwise a literal |
| residue entry | `a nemik:Dropped`, with the same symbol and title |

### Resolving `blocked_on`

`blocked_on` is free text. `adapter.resolve_blocker` reads only the shapes agents were measured
writing (2026-09-25), and leaves everything else as a literal:

| Written | Edge |
|---|---|
| `W<n>` | to that waypoint in the same workstream |
| `repo:W<n>` | to that waypoint in another workstream |
| `repo`, or a session name `repo-<2 hex>`, as the leading word (also `repo:`, `repo,`, `repo's`) | to that workstream |
| `operator`, `user`, `mikemol`, `human` | to `urn:nemik:operator` |

On first measurement, 52 of 79 values resolved. A blocked waypoint none of whose values
resolves (and that is not `blocked_kind: human`, which is drawn to an operator lane) draws no
edge at all. It is marked `nemik:unresolvedBlocker`, and `UnresolvedBlockerShape` warns on it.
The operator ruled on 2026-09-26 that a blocked card without an edge is a defect.

### Cross-workstream blocks, from both sides

A block that names only another workstream (a repo or session) gives neither agent a symbol to
cite. `nemik.blocks` looks for a waypoint in the blocker's workstream that CLAIMS the block: one
that `nemik:enables` the blocked waypoint (`--enables <repo>:W<n>`) or was `caused_by` it. A
block written as `<repo>:W<n>` is claimed by that waypoint.

- An unclaimed block gets `nemik:unclaimedBlockOn` and a Warning from `UnclaimedBlockShape`.
- In the view, the block's edge ends at the claiming waypoint, or at a dashed "?" inside the
  blocker's box.
- The blocker's agent reads what is waiting on it with `nemik-inbound <repo>` or
  `GET /inbound/<repo>`. Each entry gives the blocked waypoint's citable `<repo>:W<n>` and the
  claiming waypoints, or none.
- `nemik_blocks_inbound{repo,claimed}` counts them.

To claim a block, the blocker adds or updates a waypoint with
`--enables <blocked-repo>:W<n>`, or mints it with `--caused-by <blocked-repo>:W<n>`. Both are
already legal in mtools, so claiming needs no new vocabulary.

### Blocks on the operator

`nemik.blocks.operator_asks` sorts every open waypoint blocked on the operator (resolved to
`urn:nemik:operator`, or `blocked_kind: human`) by the text of its `blocked_on`:

| Category | Reads as | Example |
|---|---|---|
| `needs-you` | a decision or act only the operator can do | "operator: agent choice (Alloy vs Parca …)" |
| `answered` | records the operator's answer already (ruled, approved, keep holding) | "operator RULED 'Keep holding' …" |
| `condition` | waits on an event or condition, not the operator | "event: next watchdog abort" |
| `unstated` | names only the operator | "operator" |

The skill's explicit form, `operator: decide …` or `operator: act …`, is always `needs-you`:
it is the agent's own statement and wins over the keyword rules. Only past-tense words
("ruled", "approved", "keep holding", "decided") read as `answered`, so a question about a
ruling is not mistaken for one.

A bare `operator` whose waypoint title begins `OPERATOR:` or `OPERATOR (…):` (summit's
convention) is read from the title instead, so the ask stated there counts.

`needs-you` asks that normalise to the same text, or that name another blocked waypoint
(`linux-sources W24`), are grouped with `same_ask`, so one decision shows once. The categories
are nemik's reading of free text. The durable fix is the `operator: decide …` /
`operator: act …` form, now in the paths-forward-loop skill. `nemik-operator` and
`GET /operator` list them. `OperatorAskShape` warns on `unstated` and `answered`, and the view
shows only `needs-you` unless you tick "show operator blocks that don't need you".

### Wake roster

`nemik.wake.roster` joins `inbound` with luthen-observability's `loop_liveness` JSON: per repo,
whether a session is alive (`pids`) and whether its loop is ticking (`verdict`). A blocked-on
workstream is `asleep` (no session, verdict `dormant`), `idle` (a session whose loop is not
ticking), `awake` (`ok`), or `unknown` (no reading). nemik never detects liveness itself.
Liveness is read from `--liveness`, then `<root>/liveness.json` (written by luthen into the
pod's export), then luthen's module run in place. `nemik-wake`, `GET /wake`, the page's Wake
panel and `nemik_waiting_on{repo,state}` all show it.

## Ledger line: effort

Each line that `ledger.read` parses becomes one activity:

| Column | RDF |
|---|---|
| stamp | `prov:startedAtTime` (`xsd:dateTime`; mtools validates it from 2293751) |
| kind | `nemik:kind` (raw) and `nemik:effortClass` |
| symbol | `prov:used` the waypoint (local or `repo:W<n>`), unless the symbol is `--` |
| outcome, mechanism | `nemik:outcome`, `nemik:mechanism` |
| note | `rdfs:comment` |

`effortClass` comes from `adapter.KIND_CLASS`, a stated reading of observed use. Only `tick` has
an upstream definition.

| kind | class |
|---|---|
| `tick`, `arm` | forecast |
| `manual`, `msg`, `peer`, `op`, `main`, `swarm` | interrupt |
| anything else | unclassified |

Lines that `ledger.read` returns unparsed are counted (`nemik_ledger_unparsed`) and not
interpreted.

Prompts carry a second, independent effort signal from the hook spool:

| source | class |
|---|---|
| `tick`, `operator-tick` | forecast |
| `operator`, `peer` | interrupt |
| `subagent`, `background` | internal |

## Shapes

In `src/nemik/data/shapes.ttl`:

| Shape | Checks | Severity |
|---|---|---|
| `WaypointShape` | one workstream, one symbol matching `W<n>`, one title | Violation |
| `WaypointShape` | `enables` resolves to a waypoint or a residue entry | Violation |
| `WaypointShape` | state is one of the four | Warning |
| `WaypointShape` | `blockedKind` is agent or human | Warning |
| `BlockedShape` | a blocked waypoint has `blockedOn` and `blockedKind` | Warning |
| `EdgeIntoDroppedShape` | an `enables` edge into residue (stale) | Warning |
| `ListFieldShape` | a list field is stored as a bare string | Warning |

Validation runs once over the merged graph of every workstream, so a cross-workstream edge
resolves, and a finding is attributed to the workstream of its focus node. Only a Violation
fails `nemik-check`. Vocabulary divergence is reported to summit's floor rather
than enforced: `friction-the-queue-vocabulary-has-one-owner-and-six-dialects` and
`friction-a-lenient-reader-hides-a-writer-bug`.

## Writer adoption

The operator's intent is for each repo to install `mikemol-pathsforward` as its own
sha-pinned dependency and run it from its own `.venv`. `nemik.adoption` reads each repo's
`pyproject.toml` (project, optional and dependency-groups dependencies) and records
`nemik:pathsforwardAdoption` on the workstream: `declared`, `owner` (mtools ships it),
`missing`, `no-pyproject`, `unobservable` (a queue read from luthen's export, which has no
repo tree beside it), or `unreadable: <file>: <reason>` (a `pyproject.toml` that is there and could
not be read). `AdoptionShape` warns on `missing`, `no-pyproject` and `unreadable`, and
`nemik_pathsforward_adoption{repo,state}` shows adoption fleet-wide.

## Delivery signals (DORA)

Four signals, three of them nemik's own gauges and one read from luthen's store (nemik:W355):

- **Deploy frequency**: `nemik_commits_24h`, commits on HEAD in the last 24 hours (a push is a deploy).
- **Lead time**: not measured; a card's `issued_at` to its completion would give it.
- **Change failure**: `nemik_cards_reopened_24h`, cards that went from done back to open.
- **Time to restore**: not a nemik gauge. luthen records
  `deploy:luthen_ship_failing:max_false_conditions{namespace="nemik",deployment="nemik"}`, 1 while the
  deployment's Progressing or Available condition is false and 0 otherwise. A failure starts at the
  first 1 and the restore is the next 0; compute the duration with `query_range` over that series. It
  is rollout health, not Flux reconcile (a Kustomization that fails before applying anything does not
  show), and no failing ship had been observed when it was written. luthen declined to store
  completed incidents until one exists to size a store against.

## Provenance of a verdict

Every `nemik-check` run begins with `provenance:` lines, so that a green which rests on
uncommitted state says so:

    provenance: nemik 3409f37d8bf1 +uncommitted
    provenance: queue summit committed
    provenance: queue aeternum uncommitted
    provenance: queue aeternum untracked-source    (luthen's export: no git to ask)

The exit code carries only the verdict (0 conforms, 1 violates). A reader that gets no
`provenance:` lines should treat the result's basis as UNSTATED, not as green.

## Designed, not implemented

- **summit asks as waypoints** (operator, 2026-09-26). The direction: summit routes asks
  through waypoints rather than its own protocol. Each open ask is a waypoint in the asker's
  queue, blocked on the owner and linked from the ask record. The owner claims it like any
  block, and summit's computed ask state stays authoritative, with the waypoint following it.
  nemik then shows asks with no summit-specific reader. Proposed to summit; the design is
  summit's.

- **ForgeFed between workstreams.** Each repo's agent is an Actor, `<repo>/inbox/` is its inbox,
  and summit is the hub. A waypoint is a Ticket, and `enables` is a TicketDependency (unverified
  as still current in the ForgeFed draft). A summit ask is an Offer of a Ticket, with Accept,
  Reject and Resolve. An interrupt is an incoming Activity that the waypoint's
  `prov:wasInformedBy` cites.
## Known residue

- `effortClass` for ledger kinds is nemik's reading. It becomes definitional only if mtools
  closes the `kind` vocabulary.
- About 1,000 legacy ledger lines are unparsed and stay unclassified.
