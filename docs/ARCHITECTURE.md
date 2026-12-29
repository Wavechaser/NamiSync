# NamiSync Architecture

This document is the structural reference for NamiSync. `FEATURES.md` says
what the product does; this document defines the durable boundaries, contracts,
coordination model, and design rules that keep those features coherent.
Module documents own component-specific behavior and implementation detail.
`CHANGELOG.md` owns dated delivery history.

Architectural elements are described by stability tier:

- **Core** — identity, safety, lifecycle, and persistence contracts whose change
  would invalidate stored evidence or multiple layers.
- **Capability** — domain behavior implemented behind core contracts, such as
  scanning, planning, execution, and verification.
- **Interface** — workflows and adapters that coordinate or present
  capabilities without redefining their policy.
- **Periphery** — replaceable platform integrations, presentation choices, and
  optional optimizations.

Status is stated only where the roadmap needs it: **active** means the contract
is in use; **unrealized** means the direction is accepted but has no production
consumer yet. Status does not turn implementation detail into architecture.

---

## 1. Layering and the import law

```text
core/          contracts, session machine, events, path safety, protocols
                 imports: standard library only
modules/       scanner, planner, preflight, executor, verifier
                 imports: core
db/            recorder, repositories, schemas, history observer
                 imports: core
workflows/     sync and integrity coordination; the only place modules meet
                 imports: core, modules, db
dispatcher/    session admission, custody, control, event fan-out
                 imports: core only
interfaces/    launcher, CLI, service facade, desktop adapter
                 imports: workflows and dispatcher through composition
```

The import law is:

1. `core` imports no project package.
2. Domain modules import `core`, never sibling modules.
3. `workflows` is the only layer where domain modules meet.
4. `dispatcher` is domain-blind and imports neither workflows nor modules.
5. Interfaces adapt the service/workflow surface and own no domain policy.
6. Dependencies do not point upward or sideways across component roots.

A domain component may be one module or a package. Files inside a component
package may collaborate behind its public facade; this does not make them
sibling domain components. Outside callers import the facade, while tests that
patch private collaborators patch the submodule that owns the symbol.

### 1.1 Dependency injection and composition

Modules receive recorders, clocks, policies, filesystem adapters, and other
collaborators as arguments. They do not construct infrastructure. One
composition root wires concrete dependencies for CLI and desktop entry points.

Database-pair initialization belongs to workflow composition because it may
coordinate ledger and history ownership. Interfaces expose primitive requests
and results; they do not import SQLite policy. Desktop pathname leases belong
to the desktop adapter because they protect process-owned application paths,
not managed-root sync behavior.

### 1.2 Component package direction

The executor and verifier use stable public facades with one-way internal
dependencies:

```text
executor/__init__.py  -> runtime.py, native.py, pipeline.py
executor/runtime.py   -> native.py, pipeline.py
executor/native.py    -> core + stdlib
executor/pipeline.py  -> core + stdlib

verifier/__init__.py  -> engine.py, native.py
verifier/engine.py    -> native.py
verifier/native.py    -> core + stdlib
```

Executor `native.py` and `pipeline.py` are independent leaves. Verifier
`native.py` never imports `engine.py`. Runtime/engine own domain policy;
native leaves own Windows primitives; the executor pipeline owns only bounded
single-file byte flow.

### 1.3 Desktop module direction

**Enforced today.** The installed page uses local, explicit, acyclic ES
imports. Nothing imports `app.js`. Only `bridge.js` calls pywebview and
receives command completions from `globalThis.chrome?.webview`. At bootstrap
`app.js` passes `window.chrome.webview` to `readiness.js` to buffer challenges
and `appearance.js` to apply increasing appearance revisions. Each receiver
accepts only its channel's messages. Neither issues commands or owns tasks.

`test_frontend_static.py` checks the wheel's exact map and independently
rejects every import outside the directions below. The global checks
cover direct source references.

| Importer | Allowed dependencies (also shared values and pure helpers) |
| --- | --- |
| Composition (`app.js`, navigation) | Routing, receivers, components, commands and state |
| Commands | Other commands, bridge and state |
| Task and review state, selectors | State and selectors |
| Components | Components and state read interfaces |
| Bridge, notification receivers, shared helpers | Shared values and pure helpers only |

**Responsibilities.** The host admits effects and
owns committed scope, task, session and effect identity, terminal evidence and bounded
revisions. Publish through the task port and bridge. The bridge validates
wire values and returns observations or recovery handles. Commands own
intent, attempts, conflict rules, holds and settlement across navigation. Derive availability
from accepted facts and live attempts. One private writer adopts and retires
task observations. Review commands arbitrate publication freshness, read
demand, highlight and selection receipts using each task's review state.
Task and review state perform no I/O. Components receive
read-only projections and callbacks, keep disposable interaction state and
emit intent. Composition wires these owners and routes the displayed surface.
Keep message decoding, reply decisions, retries, pending flags and page
workflows out of the router. Pass identities and results between owners.
Avoid a second mutable store or universal command interpreter. A label
or visible pane grants no authority. See the [ownership traces](INTERFACES.md#desktop-ownership-traces).

---

## 2. Coordination model

### 2.1 Session lifecycle

Every long-running operation uses one state machine:

```python
class SessionState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSING = "pausing"
    PAUSED = "paused"
    CANCELING = "canceling"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELED = "canceled"
    REFUSED = "refused"
    INTERRUPTED = "interrupted"
```

`COMPLETED`, `FAILED`, `CANCELED`, and `REFUSED` are terminal.
`INTERRUPTED` remains reserved and has no live producer. The legal
transition table lives in `core/session.py` and is enforced by the dispatcher.

There is no waiting-for-input state. Sessions never hold resources while a
human decides. Planning terminates before review; execution is a separate
session started only after commitment.

### 2.2 Cooperative control and terminal ownership

Every cancellable loop receives the same non-blocking checkpoint through its
`RunContext`. The checkpoint returns to continue or raises typed control flow
for pause/cancel. Pause normally unwinds so volume custody can be released;
an operation with unsettled mutation state may defer the pause only until that
operation reaches a truthful settlement boundary. Resume always re-enters
admission and fresh preflight.

One generic session runner owns terminal emission. Modules and workflows return
typed results and never emit `Terminal` themselves. The runner converts normal
return, cooperative cancel, or ordinary failure into exactly one terminal
record; pause changes lifecycle state without producing a terminal. Dispatcher
custody wraps the runner and releases reservations on every exit path.

Item-processing modules must settle the in-flight item and classify unreached
items before cancellation leaves the module. The runner does not inspect module
internals or reconstruct domain outcomes.

### 2.3 Events and delivery classes

Every event is wrapped in a versioned envelope with session identity, a
gap-free per-session sequence, and injected UTC time.

```python
class DeliveryClass(StrEnum):
    LOSSY = "lossy"
    RELIABLE = "reliable"
```

- `Progress` is lossy and replaceable by a newer snapshot.
- lifecycle changes, item outcomes, explicit gaps, and terminal results are
  reliable.
- slow ordinary subscribers are bounded and ejected visibly with `Gap` rather
  than silently losing reliable events.
- the history observer receives bounded, timeout-guarded delivery. A contained
  failure degrades the result's audit axis instead of blocking or rewriting
  filesystem truth.
- late subscribers receive current state and a bounded replay tail, with
  sequence information sufficient to detect missing history.

The event plane is observation, not control. A module emits facts; it does not
wait for an event consumer to decide what happens next.

#### Progress v5 protocol

The active exact core event-envelope v5 contract below is the shared semantic
authority for supported Progress producers and persistence. Live adapters carry
its tagged transport projection; they do not implement a second field-by-field
body schema.

Under this protocol, a forced Progress emission bypasses source throttling but
remains lossy and coalescible. It is always derived from authoritative live
reporter state, never copied from an earlier lossy emission.

Progress is a phase-scoped observation of admitted work, not a settlement
ledger:

- `items_total` is the selected-item admission for that phase. `None` means the
  admission is not truthfully known; zero means a known empty admission.
- `items_done` is the number of distinct selected items for which a reliable
  terminal item outcome has been emitted, regardless of success, failure,
  deferral, blocking, skipping, or cancellation. Duplicate observation cannot
  increment it.
- `bytes_done` is the monotonic high-water of work observed in the phase, not
  necessarily durable published or recorded bytes. It carries across retries
  and pause/resume of the same task and may stall while a new attempt catches
  the high-water; it never regresses.
- `bytes_total` is a work budget. Executor progress keeps the reviewed selected
  content budget fixed. Verifier progress reports a physical-read budget that
  may grow monotonically when truthful work exceeds its prior admission.
- `item_id` and `item_type` together identify the active selected item and its
  opaque lookup namespace. `item_type` does not identify the producing module,
  phase, or outcome kind.
- `item_attempt_id` identifies one entry into an item's byte pipeline. It is an
  opaque bounded token, not an ordering counter or continuation-generation
  number. Item-byte counters describe only that attempt and may reset only
  under a new token.
- `current_path` is optional presentation context. It never identifies
  activity, joins a plan row, or substitutes for nominal item identity.
- `phase` is required self-description. Monotonic comparisons and totals are
  scoped to that phase rather than carried across phase changes.

For nullable scalars, `None` always means the fact is unavailable or
inapplicable; it never means zero. Item-byte counters are both present or both
absent. Active identity without an attempt represents non-byte or pre-stream
work. An attempt id without counters represents an active indeterminate byte
attempt, including truthful overshoot after its admitted item total is no
longer usable. Zero-byte streaming work still receives an attempt id and a
known `0/0` counter pair.

Item counts, sequences, and other bounded counters are exact JavaScript-safe
integers. Byte-work counters are checked nonnegative signed-64 integers in
Python and canonical decimal `Scalar64` strings on event/public wires. Before
sequence, replay, audit, or subscriber mutation, `canonical_event_bytes`
measures the supported producer's canonical projection and enforces the
1,048,576-byte reliable-envelope wall. Persisted readback separately validates
the exact v5 structure.

The normative reporter transitions are below. They describe authoritative
reporter state; because Progress is lossy, a transition guarantees delivery
only where the table explicitly requires a forced emission.

| Boundary | Required snapshot semantics |
| --- | --- |
| Phase entry | Start a new monotonic domain and force a snapshot from the phase's live admission and continuation state. |
| Item activation | Publish nominal item identity; do not manufacture an attempt or byte counters before byte-pipeline entry. |
| Item deactivation before settlement | Clear the current item, attempt, and item-byte reporter state without incrementing `items_done`. This ordinary lossy transition is required when an operation leaves the execution spotlight but its reliable settlement remains deferred. |
| Stream entry | Mint a fresh opaque attempt id and expose the attempt-local byte pair, including `0/0` when the known total is zero. |
| Stream progress | Advance attempt-local work monotonically and advance aggregate work only beyond its prior high-water. |
| Retry | Keep aggregate work at its high-water; mint a new attempt id exactly when the byte pipeline will run again, permitting only that new attempt's counters to restart. |
| Resume | Restore authoritative aggregate/item settlement state; a reconstructed byte-pipeline entry mints a new attempt id, while retained post-byte work does not invent a replacement attempt. |
| Overshoot | Preserve active item and attempt identity, make the item-byte pair absent, and apply the module's aggregate-budget rule. The pair cannot reappear for that attempt. |
| Reliable item outcome | Count that selected identity once in `items_done` and clear its active item, attempt, and item-byte reporter state. The resulting ordinary Progress remains subject to throttling; the next emitted snapshot must reflect the clear. |
| Pause | Emit no false settlement or Terminal; force the complete live snapshot and retain truthful active identity/attempt state. |
| Cancel | Emit reliable terminal outcomes according to cancellation policy, then force a live inactive snapshot with `current_path=None`. |
| Unexpected failure | Preserve the original failure, settle/classify items according to module policy, and force a live inactive snapshot with `current_path=None` without letting Progress-sink failure replace the cause. |
| Normal completion | Force a live inactive snapshot whose item count reflects every reliable terminal outcome emitted for the admission. |

Within one uninterrupted phase, `items_done` and `bytes_done` are
nondecreasing, `items_total` is fixed when known, executor `bytes_total` is
fixed when known, and verifier `bytes_total` is nondecreasing. Within one
item/attempt identity, present item counters are nondecreasing and the item
total is fixed. A phase change or explicit `Gap` ends those temporal comparison
domains.

Active item identity is the current presentation and execution spotlight, not
the set of selected work still awaiting outcomes. A newer Progress snapshot
may therefore repoint that spotlight without proving that the former item
settled. Consumers cannot require observation of an intermediate inactive
snapshot: Progress is replaceable, so an ordinary deactivation may be
coalesced away. Temporal attempt checks apply within one item identity, and one
non-null attempt token is a producer-wide identity that must never move between
items. The bounded consumer detects directly observed cross-item token reuse;
it does not retain an unbounded token history. Only a reliable item outcome
establishes settlement.

Terminal counter projection preserves those work semantics. A
`PhaseResult.bytes_done` value is that phase's final attempted-work high-water,
and `OperationResult.bytes_done` is the final high-water for the workflow's
primary byte-work domain. A compound sync keeps execute and verify counters in
their separate phase results and uses execute as its top-level byte domain; it
never sums the two. Bytes written into an owned temporary file and later
removed after a failed or canceled attempt still count as attempted work.
Neither terminal nor retained-history byte counters prove publication,
successful content, or ledger durability. Reliable item outcomes, executor
publication evidence, and the filesystem ledger retain those authorities.
The live `Terminal` wraps an item-free `TerminalSummary`; ordered item truth
travels through reliable outcomes and bounded history pages rather than being
duplicated in every terminal transport.

#### Authority, replay, and exact versioning

Consumers use this precedence rather than reconstructing truth from whichever
event arrived last:

1. Reliable item outcomes own item settlement and outcome classification.
2. Reliable `PhaseChanged` owns phase continuity when it is available. Its
   phase is always a nonempty string, so an empty token can never become phase
   authority.
3. Progress owns only its phase-scoped work snapshot and active presentation
   state; it never creates a terminal item outcome.
4. `Terminal` and the workflow result own final run truth.

On `Gap`, a consumer discards pre-gap Progress, active-item derivation, and
phase-dependent temporal comparisons. A later v5 Progress may restore
displayable progress through its embedded phase even when its `PhaseChanged`
was lost, but it does not reconstruct missed reliable outcomes or history. If
sequence continuity is known, Progress whose phase disagrees with the latest
reliable `PhaseChanged` is a protocol error. Terminal truth always supersedes
retained Progress.

Version numbers are boundary-specific, not one global product number. The
active core event envelope is exact v5; the desktop bridge command/response
envelope remains v1; and the persistence is ledger v7/history v12, to which
v0.1.0's ledger v4/history v8, ledger v5–v6 and History v9 through v11 migrate.
Process-local workflow continuation is an unversioned typed semantic
checkpoint, not a wire protocol. The exact browser-facing `SessionEventView`
carries nested core version 5, and current history cannot contain another event
version.

Protocol evidence is intentionally layered:

1. Supported producer/projector tests prove live snapshot semantics, while one
   history-boundary validator proves exact write admission and corrupt-input
   refusal on readback.
2. Reporter transition tests prove executor and verifier state machines.
3. Workflow/session tests prove phase coordination, continuation, and terminal
   authority.
4. The settlement oracle proves integrated executor policy across its complete
   settlement matrix and stable normalized traces.
5. Browser tests prove the transport envelope, delivery, replay, Gap recovery,
   atomic batch staging, reducer behavior, and consumer precedence without
   recertifying every body field.

### 2.4 Review, commitment, and execution

A sync is two sessions:

```text
planning session:
  scan -> plan -> observe -> preflight -> terminal review artifact

execution session:
  verify commitment -> observe -> preflight -> execute [-> verify] -> terminal
```

The human reviews between sessions, with no volume locks held. A commitment
binds the deterministic plan fingerprint and the exact reviewed selection.
Fingerprinting streams the canonical assignment and operation arrays in
bounded batches. The digest remains SHA-256 over the same canonical JSON
projection with its fingerprint field omitted.
Execution never accepts an uncommitted or mismatched set and never silently
replans after drift.

The same split supports queues and resume: a queued job is a committed
execution set, created when the user commits, awaiting admission, and a paused
job is that set plus explicit continuation state. Every start, queue wakeup, and
resume freshly observes and preflights the remaining selection. One commitment
authorizes at most one execution run
([M2 queue contract](#m2--durable-sessions-and-queue-ownership)).

### 2.5 Workflow continuation

Execution and linked verification use a discriminated workflow-owned
continuation. The execute phase carries the plan, authoritative selection,
per-operation status, and published copy evidence. The verify phase adds
frozen candidates, completed verification identities and byte counters, and
the already-settled filesystem/recording truth.

Phase is explicit; it is never inferred from past events. The workflow alone
translates executor-owned publication evidence into verifier-owned candidates,
so executor and verifier remain independent modules. Process-local resume is
active. Each live session record composes the exact stored metadata/result value
with its opaque typed checkpoint; the stored value has no checkpoint or
live-record reference. The desktop saves [paused Sync](WORKFLOWS.md#opening-a-paused-execution)
and [standalone integrity checks](WORKFLOWS.md#opening-a-paused-integrity-check)
in the [protected queue](DATABASE.md#desktop-recovery). Standalone checks
retain the request restrictions and, once selected, ordered inventory ids
and original paths. The workflow rebuilds the typed continuation and
accounts for every pending id after refresh. The dispatcher restores
the accepted items without sending them to History again.

### 2.6 Result truth

Terminal results keep independent axes:

- **filesystem** — what mutation actually settled;
- **integrity** — what independent readback or baseline established;
- **recording** — whether the main ledger accepted its evidence;
- **audit** — whether history retained its required event prefix.

One axis never rewrites another. A copy may publish successfully, verify as
matching, and still report degraded recording. Ordered nominal result items and
phase summaries are the common live/history projection source.

---

## 3. Core contracts

### 3.1 Contract authority and source locator

Architecture defines what a shared contract means and the invariants that all
consumers must preserve. The owning symbol in `namisync/core/` is authoritative
for its exact fields, enum values, inheritance, protocol methods, and function
signature. Module documents explain how a component uses or extends that
contract; they do not redefine its standardized shape.

If prose and source disagree about exact shape, treat the source as canonical
and repair the stale prose. Do not introduce an adjacent dataclass, enum, or
protocol merely because a module document omits or misstates the existing one.
Architectural snippets remain only when the shape itself explains a decision,
such as the session states, outcome vocabulary, or observation/judgment split.

| Contract family | Canonical source |
| --- | --- |
| Live/stored session records, derived session progress, phase/run results, `SessionStore`, and the admission refusal `SessionAdmissionRefused` | `namisync/core/session.py` |
| Desktop recovery records, capacity, save outcomes and `RecoveryStore` | `namisync/core/recovery.py` |
| Exception lifecycle-link retirement and rendered retained-failure projection | `namisync/core/exception_graph.py` |
| Event bodies, envelopes, delivery classes, domain-to-v5 projector, and history-boundary validator | `namisync/core/events.py`, `namisync/core/event_v5.py` |
| Filesystem identity, complete Windows file-id adaptation, capability, metadata, records, and scan scopes | `namisync/core/models.py`, `namisync/core/file_identity.py` |
| Safe integer, signed-64, canonical scalar/file-index codecs, shared population-measure/excess primitives, distinct retained-plan and counter-free producer admissions, admission-bound private exact plan-review signals, scanner population-admission protocol, exact immutable scan adoption, and final shallow-slot admission | `namisync/core/scalars.py`, `namisync/core/review.py` |
| Relative-path validation, keys, hierarchy, containment, and Windows spelling | `namisync/core/pathing.py` |
| Whether two absolute paths name the same file or place, or one is at or under a root, by ephemeral volume and file identity with the spelling fallback inside the owner | `namisync/core/place_identity.py` |
| Ephemeral root authority, native volume evidence, admission probes, and scoped root holds | `namisync/core/root_authority.py` |
| Drive-letter listing and metadata, volume GUID name, disk extents, bus type, seek penalty, and the spinning rule | `namisync/core/disk_topology.py` |
| Read-only desktop volume overview | `namisync/workflows/volumes.py` |
| Planning policy, operations, mappings, plans, fingerprints, selection digests, planner-used metadata/link-count comparison, and same-file-version recognition | `namisync/core/planning.py` |
| Deeply read-only preflight subjects, observations, refusals, and verdicts | `namisync/core/preflight.py` |
| Outcomes, recording status, provenance, content evidence, attestation, and hashing protocols | `namisync/core/evidence.py` |
| Clock protocol for injected wall time | `namisync/core/clock.py` |
| Database work phases and the reporter that observes them | `namisync/core/database_work.py` |
| Commitments and the commit-token codec, mutable execution state/evidence, reduced execution authority, immutable execution-review and recording projections, scoped recording reasons/issues, failure decisions, copy/recorder/filesystem protocols | `namisync/core/execution.py` |
| Integrity state, selections, outcomes, commands, and verifier/recorder protocols | `namisync/core/integrity.py` |
| Ledger-bound host, volume, location, mapping, run, and inventory commands | `namisync/core/recording.py` |
| Version constants for the seven shared persisted formats (event, evidence, recording, preimage, identity, numeric, path-key) | `namisync/core/formats.py` |

Workflow-owned typed checkpoints and interface wire views are not core
contracts. Their owning workflow or interface source defines exact shape,
subject to the meanings and invariants established here.

Core planning's `COPY_LIKE_KINDS` identifies operations that publish copied
bytes for capacity, execution progress, settlement evidence and Verify.
Capacity also accounts for displaced content separately.
`COMPLETE_SCAN_REQUIRED_KINDS` identifies work that needs both scans to be
complete. Selection excludes it on incomplete scans and preflight independently
refuses it if selected. Destructive confirmation has its own counts.

Execution-evidence database facts are owned by
`namisync/db/repositories.py`; the bounded subjects, five-state public result,
and classification are owned by `namisync/workflows/models.py` and
`namisync/workflows/execution_review.py`. Interfaces only forward that workflow
result. Complete-run target uniqueness is retained workflow authority and is
never inferred from a bounded window or accepted from a browser.

Presets (M2-B13a): the `presets.json` format, its versions and the store are
owned by `namisync/db/presets.py`; the preset views and refusal reasons by
`namisync/workflows/presets.py`; and a saved location's fresh resolution and
admission by `admit_preset_location` in `namisync/workflows/inventory.py`.
Interfaces forward those views and make folder slots only from resolved fresh
admissions.

A past run's copied-file scope (`RunScope`, with its `RunScopeRefusal` reasons)
is owned by `namisync/workflows/models.py` and resolved by
`LocalWorkflowRuntime.resolve_run_scope`: its files from History's pages, its
location and copy count from the ledger's run record (`read_run_record` in
`namisync/db/repositories.py`). Both use `COPY_LIKE_KINDS`. The service's
`start_run_verify` starts verify by that location id, in the ledger that id was
read from, only for a scope with files; the CLI renders the scope's refusal or
counts and decides neither.

### 3.2 Identity and path meaning

- Persisted relative paths are root-relative strings with a Windows canonical
  key based on one-codepoint uppercase, never Unicode `casefold()`.
- Absolute drive letters are presentation/mount facts, not persisted location
  identity.
- A volume is identified conservatively by stable volume evidence; labels and
  mount paths corroborate but do not silently replace identity.
- File identity is nullable because some filesystems cannot supply a stable
  value. Its index spans the complete unsigned Windows 128-bit domain and
  persists as opaque canonical decimal text paired with volume identity.
  Features that cannot obtain the complete identity degrade or refuse rather
  than inventing, narrowing, or ordering one.
  Scanner capabilities and native handle adaptation share the core NTFS/ReFS
  predicate. A failed `FileIdInfo` query can yield absent identity only after
  a successful filesystem query on that same handle identifies another
  filesystem. NTFS/ReFS retain the original identity-query failure; failure to
  identify the filesystem also fails closed. Successful identity queries incur
  no filesystem lookup.
- Path validation rejects absolute/drive-qualified relatives, traversal,
  ambiguous Windows suffixes and device names, alternate-stream syntax, NUL,
  malformed Unicode, and root escape.
- Ordinary logical spelling is retained in domain values. Extended Windows
  spelling is added only at native I/O and removed before evidence or display.

### 3.3 Root authority

`RootAuthority` is immutable, ephemeral evidence binding a logical root to its
reviewed mount and expected volume identity. It is never persisted, cached as
fresh, fingerprinted as a separate permission, or treated as authorization for
a later touch.

The [read-only scanner](SCANNER.md#walking-rules) treats a traversal as
one observation. It checks the root before and after traversal under
[DEFENSE §2.1](DEFENSE.md#21-supported-environment-and-trusted-computing-base).
This includes the Storage census. A focused listing is a new observation
with its own checks. Descendant guards still apply within each walk.

Shared core code performs no-follow component inspection, returns typed
observations, and provides the scoped `hold_root` primitive. Entering that
context does not admit the root: callers fully admit after acquisition, then
call `RootHold.confirm()` to corroborate that the held handle and the current
admitted logical root share the same namespace before relying on the hold.
One normalized DOS final-path query on the held handle must match the logical
root exactly apart from drive-letter case. Other spelling or mount aliases,
failed queries and incomplete results release the hold for per-access admission.
There is no reopened comparison handle or native identity requirement.
The directory-access handle denies delete
sharing, preventing root and ancestor rename or deletion while allowing changes
inside the root. It does not prevent in-place reparse metadata changes. Before
each access relying on the hold, the consumer requires current
ordinary-directory attributes through that same held handle with
`RootHold.require_ordinary()`. Reparse/placeholder state or unavailable evidence
refuses access under the consumer's existing error policy; it does not silently
become fallback. This handle query does no pathname probing, and DEFENSE's
quiescence rule still covers the check/use interval. Holds belong to the invocation, never shared
filesystem adapters, plans, continuations or persistence. Consumers using
holds fall back to per-access admission for UNC, mapped network and
unholdable roots or if the DOS final path cannot be confirmed. This does not change stored
identity or supported filesystems. Descendant and per-item guards
remain required. Each consumer retains its own policy and timing:

- scanner decides traversal and mounted-root admission;
- preflight maps read-only observations to refusals;
- workflows decide overlap and mount ambiguity;
- executor owns final mutation guards and root admission or hold scope;
- verifier owns per-item guards, root admission or hold scope, and opened-handle
  corroboration.

The remaining descendant path-check-to-use boundary is explicit. A prior probe
alone never authorizes a later filesystem action. Outside a read-only
scanner traversal, reuse requires both a live, fully admitted hold and
its current attribute guard.

### 3.4 Scan and inventory types

| Contract | Meaning |
| --- | --- |
| `VolumeId` | Stable matching material for a volume. |
| `CapabilityProfile` | Filesystem behavior relevant to planning/execution, including timestamp granularity, stable identity, and hardlink support. |
| `MetadataSnapshot` | Observed or intended managed metadata. |
| `FileRecord` / `DirRecord` | Root-relative inventory evidence with optional filesystem identity. |
| `UnsupportedRecord` | Review-visible evidence that is never silently treated as a file. |
| `ScanScope` | `FULL`, exact `PATHS`, or recursive `SUBTREES`. |
| `ScanResult` | Immutable scoped snapshot with records, warnings, capabilities, and explicit completeness. |

Completeness is a property of the observed scope. An incomplete scan may still
authorize evidence-positive additive work, but cannot authorize conclusions
that depend on absence or stable identity.

### 3.5 Plan and execution types

| Contract | Meaning |
| --- | --- |
| `MappingSnapshot` | Prior accepted correspondence supplied to the pure planner by a workflow. |
| `Plan` | Deterministic immutable intent, operations, dependencies, semantic settings, capacity requirement, and fingerprint. |
| `ExecutionSet.selection` | Dependency-closed executable subset, distinct from the full reviewed plan. |
| `Commitment` | Binding from human approval to plan fingerprint and selection digest, plus the ledger instance the plan was made against (none for a plan made before any ledger existed). |
| `CommitToken` | Text form of a review's `Commitment` fields without the commit time, plus the reviewed count for display; the workflow issues it and compares a given one with the plan made now before any execution request exists. |
| `ExecutionSet` | Plan, authoritative selection, commitment, operation status, sparse item recording reasons, ordered task recording issues, continuation evidence, and validated aggregate byte high-water. |
| `ExecutionSetAuthority` | Canonical immutable execution references plus detached prior mutable-overlay baselines; it carries no duplicate plan fingerprint or operation-fact graph. |
| `ExecutionSetCheckpoint` | Execution-specific detached overlay plus the public constructor's validated immutable structure, shared when reopening fresh invocation state; its read-only `plan` reads that structure's plan without reopening. |
| `ExecutionReview` | Frozen read-only projection of plan, selection, run id, and privately copied status supplied to observation and judgment. |
| `RecordingSpec` | Frozen shallow projection of plan, selection, run id, and commitment supplied at run-recording boundaries without exposing mutable execution continuation. |
| `ObservedWorld` | Fresh, scoped filesystem facts whose mappings and frozen leaves are deeply read-only for pure preflight judgment. |
| `Verdict` | Typed per-operation refusals plus the observation judged. |

Execution construction validates immutable plan/selection structure once and
retains a private read-only operation index and selected-byte bound. Later
checkpoint validation binds those same immutable references and revalidates the
mutable continuation overlay; replacing structural public fields requires a new
execution set. This reuse is not cached filesystem authority: fresh root and
preflight checks remain at their existing admission/outcome boundaries.

Workflow execution checkpoints retain that validated structure through the core
`ExecutionSetCheckpoint`. Capture validates the current execution set; reopening
copies mutable overlays, checks exact plan/selection/deselection identity and
validates the resulting continuation without rebuilding the operation index.
The public `ExecutionSet` constructor still validates new inputs fully. Generic
`ExecutionSetAuthority` snapshots remain nonvalidating callback baselines; they
do not independently authorize this reconstruction path.

The checkpoint retains two fields: `_structure` shares the immutable plan,
selection, user deselection, read-only operation-id index and selected-byte bound;
`_authority` retains the existing fixed references, run id, commitment, detached
status/recording-reason/publication-evidence mappings, immutable recording issues
and omission/byte scalars. Each mapping is bounded by the referenced plan's
operation population; immutable operation/evidence leaves are shared, not copied.
Reopened sets share the one index and own fresh overlay dictionaries. The workflow
checkpoint's start time and execute/verify delta remain unchanged, including
detached verification progress. The index now survives while paused and is
released with its last checkpoint/invocation owner; there is no global or review
cache. This extends index lifetime, rather than establishing zero retained-memory
cost. Plan-review memory measurements do not measure paused execution retention.

Observed free space is not stored in a plan. Capacity need is a pure property of
operations and capabilities; available capacity is observed at review and
again immediately before execution.

Direct blockers remain visible as `BLOCKED`. Dependency, correspondence, user,
or incomplete-scan exclusions are represented explicitly rather than erased.
Every reviewed operation settles to one outcome:

```python
class Outcome(StrEnum):
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"
    CANCELED = "canceled"
    DEFERRED = "deferred"
    BLOCKED = "blocked"
```

`NOOP` is an operation kind, not a skipped outcome: a selected no-op still
checks current evidence and records correspondence.

### 3.6 Evidence and attestation

Copy, baseline, and verification use one canonical `xxh3_128` content format.
Content evidence carries algorithm, digest, byte count, provenance, and time;
an `Attestation` binds that evidence to the observed subject it describes.
The attested byte count must equal the subject size.

Copy evidence describes the published target, never the source identity.
[Adoption](WORKFLOWS.md#checksum-adoption) records an expectation for the
recipient's own observation. Its digest and content observation time come
from the donor. Only a later successful read can establish verified evidence.
Plan fingerprints, custody keys, history identities, and other small
non-content hashes use SHA-256. Repositories retain the algorithm identifier so
stored evidence remains self-describing.

Plan and recorder hash inputs are explicit, producer-owned projections of the
declared contract fields. The canonical encoder accepts only its closed set of
primitive forms; unknown domain objects, coercive mapping keys, and non-finite
numbers refuse instead of acquiring a wire form through dataclass reflection.
File identities use canonical file-index text in these projections, while
ordinary integer fields remain numeric. A domain contract change therefore
requires an explicit projection and compatibility decision; it cannot silently
change idempotency identity by adding a dataclass field.

### 3.7 Protocol seams

The core declares narrow protocols for infrastructure and replaceable policy:

- `execution.Recorder` and `integrity.IntegrityRecorder` are the core ledger
  mutation protocols; database-owned recording commands cover the remaining
  ledger boundaries.
- The `Clock` protocol in `core/clock.py` is the only source of current time.
- `FailurePolicy` returns retry/continue/stop decisions to the executor.
- `StreamingHasher` and `HasherFactory` abstract the concrete content hasher
  without importing it into core.
- `CopyBackend` owns byte transfer, not publication, retry, or recording.
- `DestinationPolicy` assigns target paths for a batch before diffing.
- `SessionStore` retains exact `StoredSessionRecord` metadata and full results,
  without checkpoints or a live-record backreference. `SessionRecord` composes
  that exact stored value with a process-live checkpoint and adds the separate
  checkpoint invariant. The desktop's separate `RecoveryStore` holds the
  inputs and progress required to rebuild restartable continuations.

Incremental `ChangeSource` and ingest `MetadataExtractor` seams are accepted
but unrealized directions, not standardized core protocols. Their exact shapes
will be defined only with their first production consumer.

Protocols return data or decisions. They do not receive control of the state
machine.

For NamiSync-owned modules, the boundary owner's public return is the named
adoption point. The workflow checks the returned compound value once, then
passes immutable base values to first-party read-only consumers without
rebuilding or revalidating them at each package boundary. Mutable execution or
continuation overlays remain separately checked at the ownership transfers
where a fallible producer may legitimately change them. Reentrant callbacks
are different: reliable local state is committed before the call, regardless
of whether an immutable reference can be shared safely.

### 3.8 Persistence boundary

The main ledger and audit history are independent SQLite databases in WAL
mode. The ledger stores current inventory, correspondence, and integrity
evidence; history stores append-oriented session observation. History never has
a foreign key to the ledger and cannot roll back filesystem or ledger truth.

The schema reserves durable identity and interpretation fields from their first
version: volume-relative location identity, host provenance, content algorithm
and provenance, nullable file identity, soft deletion, generic namespaced
annotations, and schema/contract markers.

Before a named release, incompatible pre-release schema changes may use an
explicit paired reset boundary when older rows cannot be reconstructed
truthfully. Released formats require explicit migration policy; automatic
best-effort reinterpretation is forbidden. Exact active schema versions and
reset procedures belong in `DATABASE.md`.

From M2-A3, three persistence contracts are shared across checkpoints;
`DATABASE.md` owns their mechanisms and current status:

- **Ledger instance.** A ledger carries a random instance id, and anything
  recorded or planned against a ledger names that instance. A consumer that
  finds a different instance treats its reference as belonging to another
  ledger, never as a match, unless the ledger's restore lineage joins that
  instance ([DATABASE](DATABASE.md#ledger-instance-and-ids)).
- **Ids are never reused.** An id referenced from outside its own database is
  never handed out again, so a stale reference fails as not-found instead of
  resolving to a different row.
- **Maintenance claim.** Work that replaces or rewrites a database (migration,
  restore, pruning) excludes every writer of either database in every
  process, and writers are refused while it runs. Purge and forget exclude
  the ledger's writers the same way. The db layer owns the claim
  because only its writers know when their last write has landed; the
  dispatcher stays domain-blind, and volume custody remains a separate lock.

---

## 4. Module boundaries

This section records ownership and coordination only. Detailed behavior,
acceptance cases, current implementation notes, and performance evidence live
in the linked module documents.

### 4.1 Core

**Tier:** Core · **Status:** Active

Owns shared dataclasses, enums, protocols, session state, event envelopes,
lexical path safety, root-authority evidence, canonical serialization, and
pure evidence helpers. It imports only the standard library and contains no
domain workflow or persistence implementation.

See `CORE.md`.

### 4.2 Scanner

**Tier:** Capability · **Status:** Active

```python
scan(root, ignores, ctx, scope=None, *, trusted_anchor=None,
     population_admission=None) -> ScanResult
```

Owns filesystem enumeration, capability observation, typed unsupported and
warning evidence, scope completeness, and cancellation checkpoints. It records
what exists without assigning source/destination roles or deciding sync work.
Walking is active. An incremental change-source protocol and journal/network
implementations are unrealized and will be standardized with their first
production consumer.
The optional scanner gate is structural. Plan review supplies its exact
counter-free producer admission and inventory supplies its independent private
gate; scanner never receives the plan's cumulative retained-budget authority.

See `SCANNER.md` and `INVENTORY.md`.

### 4.3 Planner

**Tier:** Capability · **Status:** Active

```python
plan(source, target, correspondence, options, *,
     review_admission=None) -> Plan
```

Purely converts immutable evidence and policy into deterministic reviewed
intent. It owns operation identity, dependencies, conflict/advisory
classification, correspondence-aware moves, destination assignment, semantic
settings snapshots, and capacity need. It never observes free space or mutates
the filesystem.

Path-preserving sync is active. Content-aware no-op detection, hash-based move
matching, retained conflict resolution, and ingest destination policies remain
unrealized.

See `PLANNER.md`.

### 4.4 Preflight

**Tier:** Capability · **Status:** Active

```python
observe(execution_review, filesystem, *, review_admission=None) -> ObservedWorld
preflight(execution_review, observed_world, *, review_admission=None) -> Verdict
```

`observe` performs scoped read-only I/O and decides nothing. `preflight` is a
pure judge over the returned snapshot. One immutable review and one admitted
world are shared across both calls in each cycle; neither collaborator receives
the mutable execution continuation. Workflows invoke both at review,
execution start, queue wakeup, and resume. The executor does not import
preflight; it retains operation-local final-touch guards.

Planner, observer, and preflight `review_admission` parameters accept the exact
counter-free `PlanReviewProducerAdmission`. Their separate retained-result helpers
accept only cumulative `PlanReviewAdmission`; the two capabilities are not
interchangeable.

See `PREFLIGHT.md`.

### 4.5 Executor

**Tier:** Capability · **Status:** Active

`execute(execution_set, ctx, recorder, policies, filesystem) -> OperationResult`

Owns operation policy, dispatch, final-touch validation, retry, continuation,
cancellation settlement, progress, and post-mutation recording. Its native leaf
owns Windows handles and mutation primitives; its pipeline leaf owns bounded
single-file read/hash/write flow. The native writer exposes only the narrow
`CopyWriteCapabilities` alignment and fallback facts from core to the pipeline;
the leaves do not import each other. Publication, non-byte mutation, recovery
state, and settlement are typed effects reduced through one policy path.

Mutation follows reviewed operation order, atomic same-volume publication,
truthful post-failure settlement, and record-after-success ordering. Any future
parallel file execution, restartable copies, alternate-stream support, or copy
backend must preserve those contracts.

See `EXECUTOR.md` and `TOOLS.md`.

### 4.6 Verifier

**Tier:** Capability · **Status:** Active

The standalone and post-copy entry points emit one reliable
`IntegrityOutcome` per settled item. Workflows check accepted outcomes against
the selection and its completion state.

Owns per-item classification, progress, conditional evidence recording, and
integrity outcome policy. Its native reader owns cache-honest, handle-bound
Windows reads and fresh root/volume corroboration. Standalone and linked
post-copy verification share classification but not executor publication
policy.

Background integrity, repair guidance, and benchmark-justified parallel reads
are unrealized.

See `VERIFIER.md` and `INVENTORY.md`.

### 4.7 Database

**Tier:** Core/Capability boundary · **Status:** Active

The recorder is the sole main-ledger writer for ordinary work
([DATABASE](DATABASE.md#connection-rules) lists the exceptions); repositories own
reads; schema code owns format identity; settings own semantic defaults; the
history observer subscribes to events and writes its independent store.
Conditional evidence writes bind a row and its observed state so stale
observations cannot become current claims. Serialized writers bound contention,
and persistence failures surface on their own result axes.

History detail is paged and bounded. Database maintenance, purge and forget are
coordinated across processes by the [maintenance
claim](DATABASE.md#maintenance-claim); History pruning is owned by
[HISTORY](HISTORY.md#pruning).

See `DATABASE.md`, `RECORDER.md`, and `HISTORY.md`.

### 4.8 Dispatcher

**Tier:** Interface coordination · **Status:** Active, with desktop queue recovery

`submit(kind, request) -> SessionId`, plus generic pause, resume, cancel,
subscribe, list, get, and close operations.

Owns domain-blind admission, volume-scoped concurrency, worker-generation
custody, cross-process mutation exclusion, lifecycle control, event sequencing,
bounded replay, and orderly teardown. Workflow kinds and pause capability are
registry data; the dispatcher never interprets domain checkpoints.

Dispatcher authority begins at session admission and ends at session custody,
control, concurrency, and close. It owns no desktop task, snapshot transport, response replay,
domain-effect receipt, detail owner, compensation, or plan-retirement state.

Every workflow registration must transfer a checkpoint detached from producer-
owned mutable state, treat retained custody as read-only, and materialize fresh
invocation state on open. This is a workflow-construction obligation, not a
dispatcher certification; no `WorkflowCheckpointAuthority`,
`adopt_checkpoint()`, or generic freezer exists.

The active store is process-local metadata; dispatcher reads its live records
for session state and continuation. [Desktop queue recovery](#m2--durable-sessions-and-queue-ownership)
has a separate contract and fresh authority and custody checks.

See `DISPATCHER.md`.

### 4.9 Workflows

**Tier:** Interface coordination · **Status:** Active

Plain workflow functions are the only place modules meet. They sequence typed
calls, translate between sibling component contracts, own continuation checkpoints,
derive authoritative safe/user selections, and maintain one logical recording
across compound phases.

For task-bound execution, the workflow runtime also owns the process-live
retained review. Settlement publishes the exact immutable core
`OperationResult` only after the application has confirmed the matching task,
Plan, committed selection, session and run, and before any observer, Dispatcher,
detail or Plan cleanup. The retained review keeps bounded Plan-member operation
and automatic linked-integrity indexes; it does not reconstruct item truth from
the item-free terminal view, history, a checkpoint or the ledger. Terminal
release preserves this review, while successful task Close and completed
runtime shutdown dispose of it.

Primary shapes are:

- sync planning: scan → plan → observe → preflight;
- committed execution: commitment → observe → preflight → execute → optional
  linked verify;
- inventory/integrity: resolve location → scan/reconcile → baseline, verify, or
  rebaseline.

Undo, repair, replay, and ingest must enter as ordinary planned workflows so
managed user-data mutation continues through review, preflight, and execution.

Physical-disk scheduling keys are read from checkpoints by
`workflows/disk_scheduling.py`, which composes core disk topology with the
workflow checkpoint types; interfaces only pass it to dispatcher.

Plan presentation facts are owned by `workflows/plan_projection.py`; role-free
inventory facts and complete-domain scope are owned by
`workflows/inventory_projection.py`. Both are exported through the workflow
facade and share the internal sibling ordering in `workflows/sibling_order.py`.
Inventory preserves repository evidence separately from presentation rollups;
warning leaves never become domain paths or subjects.
`PlanProjection` keeps source-preorder topology independent of display order;
`PlanProjectionOrder` binds a compact permutation and inverse to that projection.
Sorting cannot rewrite node identities, source parent/subtree coordinates,
selection meaning or execution order. A source preorder is not proof of lexical
path order. Compact index values own immutable storage; their exact shape and
validation live with the source symbols rather than a copied schema here.

See `WORKFLOWS.md`.

### 4.10 Interfaces

**Tier:** Interface/Periphery · **Status:** CLI and desktop Setup, Plan,
execution review, Inventory, integrity, History and Settings active.

The service facade exposes primitive typed views over workflows and dispatcher
state. CLI and desktop adapters are siblings and own no sync, selection,
inventory, history, session-custody, or domain-effect policy.

`TaskLifecycle` is the sole application owner of domain-effect receipts,
task/session association, admission compensation, detail-owner liability, plan
mutation retirement exclusion, and logical settlement. Every admitted session,
including a direct CLI session with no desktop task, receives an exact
application association. The aggregate retains receipts and their immutable
intent, exact association, terminal digest, settlement target, and coarse
single-flight claims only. It retains no physical-step acknowledgement or
cursor and never retains an event stream, sink, callback, observer thread,
connection, delivery generation, or bridge response.

Receipt retirement follows the effect owner, not dispatcher custody. A direct
session-start receipt retires after successful direct session close. A
task-bound start receipt survives terminal-session release and retires at task
close. Selection-mutation receipts survive artifact replacement and retire with
the exact plan on plan drop or service shutdown; remaining application receipts
retire with their owning session, plan, task, or service shutdown.

Plan retirement has one tolerant exact-token claim acquisition. A retired token
produces no cleanup work, readers and mutation claims remain excluded by an
active retirement, and supported callers do not intentionally reuse fresh
service-minted plan request ids. A live or retiring collision is not a waitable
key-reuse protocol.

`SessionObserver` and its private `SessionSubscription` are implemented in
`interfaces/session_observer.py`. They alone own adopted stream, callback,
worker-thread, and subscription lifetime; the application aggregate records no
independent observer-release acknowledgement or cursor. Dispatcher alone owns
admitted session custody and close.
The desktop adapter owns bounded command response replay, connection state,
observation generations and presentation. It reduces events as they arrive
and retains the exact terminal record and any Terminal event for settlement.
Page reads are repeatable and consume no events.

Application admission is bounded to 128 active desktop task effects before any
delivery factory or lower work begins; the last slot admits only a task that
replaces another. Adapter start-response state holds at
most 48 task-owned inventory command entries, reserved before effects, and at
most two task start (Setup plan or inventory start, Plan again or a replacement) and
execution entries per task under the task bound, 304 in total
(2 × 128 + 48; a closing task's entries retire before its slot frees);
successful entries retire with their task and failed start or execution
entries after their participants leave. Close-response tombstones are a separate
48-entry least-recently-used cache. These are count bounds only;
architecture claims no aggregate retained bytes or whole-runtime memory ceiling
from them.

Adapter-bound terminal teardown is ordered as presentation acknowledgement
for the terminal revision → application settlement → confirmed observer
release → dispatcher close → exact runtime
detail retirement → optional plan/task retirement, then the task drop that
[INTERFACES](INTERFACES.md#task-lifecycle-ownership) orders. Those fixed cleanup owners
are independently idempotent or monotone. After failure or interruption, the
whole cleanup call sequence may repeat from current owner truth; each completed
observable effect remains unique. Observer and runtime absence operations
accept repetition; Dispatcher close remains strict, with `SessionNotFound`
treated as already absent only inside a sealed exact application settlement.
Application state uses one coarse
single-flight claim rather than a physical-step journal. A task delivery factory
may construct provisional adapter observation state before admission. Its call
frame discards that state locally on failure. Neither the service nor `TaskLifecycle`
retains or invokes an adapter rollback.

Dispatcher's `_AdmissionCleanup` owns pre-commit failure. For desktop tasks
the [recovery contract](#m2--durable-sessions-and-queue-ownership) binds the
admitted task and session before scheduler publication. A lost start reply
cannot authorize a second admission. Direct service submissions without
desktop ownership retain the process-local contract.

The host binds two narrow protocols to the same service. `CommandService`
serves desktop operations that need no task. The registry uses
`TaskLifecyclePort` for shell create/close, Setup option reads for blank
tasks, task-bound starts and execution recovery,
task-bound projection, detail, scan detail and result reads, inventory visibility changes,
task-session cancel, pause and resume, the resume generation across input
loading, Pause all, Resume all and Cancel
all, exact task/session reobservation, terminal-session release, and task close. It exposes no raw unsubscribe, dispatcher/session close, plan
drop, compensation, stream, or rollback primitive. The import contract named
`Web task drain cannot reach domain lifecycle owners` forbids every direct or
indirect path from `interfaces/web/drain.py` to the dispatcher, service,
session observer, or private lifecycle aggregate.

Interface lifecycle source ownership is:

| Contract family | Canonical source |
| --- | --- |
| Adapter-facing task views and narrow lifecycle port | `namisync/interfaces/task_port.py` |
| Desktop command service and task authority protocols | `namisync/interfaces/web/commands.py` |
| Application effect receipts, association, compensation, and settlement | `namisync/interfaces/task_lifecycle.py` |
| Session observation lifetime | `namisync/interfaces/session_observer.py` |
| Service composition and application-facing operations | `namisync/interfaces/service.py` |
| Desktop command response replay, observation generations and terminal custody | `namisync/interfaces/web/drain.py` |
| Desktop task presentation snapshots and progress estimates | `namisync/interfaces/web/task_snapshot.py` |
| Command-line ending of each public typed error (exit, reason, guidance, effect), keyed by qualified class name since interfaces import no core or db class | `namisync/interfaces/cli_errors.py` |
| Next step after a database or History problem, worded for the command line and for the desktop, and the one composer of a command the desktop shows | `namisync/interfaces/database_guidance.py` |
| Quoting of a path in a PowerShell command line shown to the user | `namisync/interfaces/powershell.py` |

The desktop bridge exposes one versioned, allowlisted command surface and
bounds the complete serialized request to 65,536 UTF-8 bytes before
constructing presentation values. It uses packaged local assets and treats
server projections as authoritative.
Workflow code owns hierarchy and membership; the web adapter owns generic
flattening, filtering, windowing, and accessible presentation. Cosmetic state
is stored separately from semantic settings and never persists authority.
`interfaces/web/plan_review.py` and `inventory_review.py` retain separate domain
selection and publication rules. They compose `review_view.py` for the current
order, visible sequence, scope counts and staged view-transition algorithm.
Plan additionally retains its canonical display order; selection-only replacement
may rebind it through the workflow's topology/key preservation guarantee.
Fresh Plan acquisition owns new orders; Inventory publication replacement owns
a new projection. Supported view/selection publication remains atomic.
`interfaces/web/visible_sequence.py` owns compact visibility indexes and
derives bounded-window accessibility values from them; these indexes cannot
reinterpret domain membership or selection. See `PRESENTATION.md` for the
window contract, retention coverage and quantitative verification procedure.
The active typed `ui-state.json` owner provides versioned full-section reads
and guarded replacements inside the interface layer; it does not pass through
the service facade, workflows, database settings, plan hashing, or sync
admission. Revisions are process-local concurrency evidence, while the
document schema protects durable compatibility. Adding a recognized section
or changing an on-disk value shape advances the global schema so older
binaries preserve rather than erase newer cosmetic state. The exact read and
guarded-replace rows and their appearance consumer are active at the desktop
bridge. One pre-window snapshot drives the opaque background and native
controller; later cosmetic revisions compose effective appearance without
reclassifying raw Windows evidence or entering sync authority.

Windows host security, bridge transport, presentation tokens, and lifecycle
policy remain adapter concerns. `interfaces/web/readiness.py` is the named owner
of the current-document readiness state machine and its exact phase contexts.
Normal desktop command availability depends on current-generation bilateral
document liveness: native security/load and shell acknowledgement first join
with a confirmed readable base surface, then a neutral host-to-page challenge
must be posted and echoed by that same page. The random challenge is a
short-lived liveness nonce, not authorization; it is neither logged nor
persisted and never replaces exact-origin trust, bounded handler reservation,
or dispatcher session admission. Appearance publication and enhancement
quality are orthogonal after base-surface safety settles; only an unconfirmed
rollback after native surface mutation may refuse startup.

Host composition owns the `admit(name)` join between the final immutable
command mapping and readiness context, making the durable dependency edge
normal command availability <- bilateral document liveness. The bridge
separately owns exact-document trust and bounded handler reservation; it
consumes only an exact generic admission verdict and forwards a granted opaque
context without interpreting readiness. `interfaces/web/document_channel.py`
is the sole production WebView2 host-to-page message sink and rechecks document
currency inside its queued UI callback. Exact limits, evidence, and delivery
status belong to `BRIDGE.md`, `INTERFACES.md`, and
`DESKTOP_UI.md`, not this document.

Command delivery is distinct from task/session effects. An immutable command
row selects direct or small asynchronous native delivery; ordinary Python
invocation remains synchronous. An asynchronous exchange owns admission and
completion delivery plus its actual workers, while the existing lifecycle,
registry and observer continue to own effect receipts, association and recovery.
Document replacement retires delivery authority without canceling admitted
work. Completion uses the existing document channel alongside readiness and
appearance; a timeout is delivery uncertainty, never evidence that an effect
did not happen. No generic job scheduler or durable command store is introduced.

See also `COMMANDLINE.md`.

---

## 5. Cross-cutting invariants

These invariants apply under the supported assumptions and tolerance policy in
`DEFENSE.md`.

1. **One terminal for every ordinary runner exit.** The session runner owns
   terminal emission for return, cooperative cancel, and ordinary failure;
   process termination may preclude emission and is recovered as incomplete
   work rather than invented terminal truth.
2. **Checkpoint everywhere.** Long loops yield to one pause/cancel contract.
3. **Never wrong, only behind.** Durable evidence truthfully describes its
   observation or effect time; reconciliation advances from it instead of
   deleting truth to make state look tidy.
4. **Records fail loudly; telemetry may be replaced.** Ledger and required
   audit failures are visible. Progress is explicitly lossy.
5. **Policies decide; machines enforce.** Extension points return decisions and
   cannot bypass lifecycle or safety rules.
6. **Pipeline-only mutation.** Managed user data changes only through reviewed
   plan → preflight → execute workflows.
7. **Sessions never block on a human.** Review occurs between sessions.
8. **Identity uses conservative evidence.** Ambiguity refuses or degrades; it
   is never guessed through.
9. **Owned artifacts use exact recognition.** Substring/suffix matching never
   grants cleanup authority.
10. **One injected UTC clock.** Local conversion happens only for presentation.
11. **Commit-to-execute.** Mutation requires a fingerprint- and
    selection-bound reviewed commitment.
12. **Truth axes stay separate.** Filesystem, integrity, recording, and audit
    cannot rewrite one another.
13. **Content evidence is canonical.** Copy and verification share one
    self-describing content format and byte/subject-size invariant.
14. **Continuation is explicit.** Phase and completed work are stored facts,
    never reconstructed from event history.
15. **Evidence authority matches the claim.** A target, drift guard,
    named-reference result, and protected release authority are distinct.
16. **External writers remain external.** Volume custody coordinates NamiSync
    processes, not arbitrary filesystem writers. Full preservation is
    conditional on the quiescent-root baseline in `DEFENSE.md`; fresh final-
    touch guards detect observable drift, while a pathname check never claims
    handle-bound exclusion it does not provide.
17. **Validate once at adoption.** External values are admitted at ingress;
    first-party module results are checked once at the boundary-owning public
    return or another explicitly named ownership transfer. Downstream consumers
    do not reconstruct or revalidate immutable base values. Mutable overlays
    are checked only at transfers where their owner may have changed them.
    Capacity admission and filesystem freshness remain separate obligations.
18. **One authority per fact.** Each reliable item, state transition, durable
    receipt, and presentation projection has one named semantic owner. Copies
    and views may transport that fact but cannot become peer authorities or
    reinterpret another truth axis.

### 5.1 Measurement authority

Quantitative acceptance separates observation from judgment. An instrument
records exact observations and refuses unknown shapes; an independent contract
names the fixture, reference profile, statistic, scaling axes, retention or
aggregation policy, authority tier, and rerun trigger. A validator applies the
  predeclared bound.

The tier definitions and required evidence are normative policy in
`DEFENSE.md` §7; [PERFORMANCE](PERFORMANCE.md) owns methods and recorded results.
Architecture adds one constraint: incompatible scaling axes
are never merged because one tool can measure them. Transport custody, retained
terminal results, projection caches, and scoped runtime resource acceptance have
distinct owners and acceptance claims. Exact datasets, byte counts and run
results belong to PERFORMANCE; validator identities and open/closed gate status
belong to the owning component or delivery document.

Current claim and gate ownership is:

| Claim | Owner |
| --- | --- |
| Executor settlement semantics | `TOOLS.md` |
| Desktop bridge behavior and transport custody | `BRIDGE.md` |
| Desktop cold-start resource and leak/growth acceptance | `INTERFACES.md` |
| Component-specific performance criteria | Owning component document |
| Measurement methods, profiles, aggregation and results | `PERFORMANCE.md` |

---

## 6. Milestone roadmap

### M0 — safe headless mirroring

**Status:** Complete

Established the reusable core: typed sessions and events, domain-blind
dispatcher custody, walking scans, deterministic plans, repeatable preflight,
atomic guarded execution, ledger/history persistence, explicit review and
commitment, and a functional CLI. M0 deliberately used process-local session
state and conservative single-file execution while freezing the contracts that
later milestones build on.

### M1 — integrity product and headed desktop

**Status:** Complete

Adds canonical content evidence, role-free inventory, standalone and linked
integrity workflows, bounded durable history readback, shared service/selection
facades, and the secured WebView2 desktop. Its completed delivery register is
archived as `obsolete/M1_REGISTER.md`; subject criteria live in `BRIDGE.md` and
`INTERFACES.md`.

### M2 — durable sessions and queue ownership

**Status:** Active; delivery lives in `M2_PLAN.md`

Adds explicit schema migration with cross-process-coordinated data protection
and history retention, because M2 ends in a release whose data must survive its
schema changes. Also adds durable session metadata, exclusive queue ownership,
startup reconciliation, durable commitments, launch policy and cross-process
task visibility. A recovered task whose outcome is unknown has no live
session. Restartable continuations require a
separate protected recovery-store contract with explicit retention and fresh
workflow authority/custody reconciliation; persisting current process-local
checkpoints through the metadata store is not that design. Coordination remains
domain-blind and workflow-owned continuation meaning remains outside dispatcher.

**Desktop recovery contract** (accepted for Segment C, 2026-12-25).
The desktop alone writes a separate SQLite database beside its ledger and
History. Its lifetime lock precedes creation or repair. Admissions save the
task's Setup. Sync and Inventory keep admitted volume and relative path
evidence. [Browse](INTERFACES.md#reopening-saved-tasks) keeps literal
paths and the comparison recording choice. Only a new explicit scan
admits those paths again. Before Execute,
only Setup survives for replanning. Plan again requires a user action and
starts a fresh review with default selections. Only committed work needs
the exact plan and selection across restart. Rebuild derived views on demand.
A saved identity never authorizes a folder or resolves a reused id to a
different record. Reconcile saved commitments on launch and repeat preflight
before effects. A saved hold returns held.

For a required transition, attach and validate before committing the expected
identity and prior state. Only then publish the change or allow its effect.
Resolve lost acknowledgements by reading that exact decision under the owner.
An unresolved outcome prevents the affected action. The
[save and repair rules](M2_PLAN.md#c1c5-design-for-review) distinguish a new
plan that can live in memory from a replacement, execution or Close.
Reject corruption and incompatible formats. Discarding such an image loses
the saved tabs and queue. History retains the audit independently.

The desktop carries the originating task identity through replacements,
including tasks that only planned. The runtime passes that identity to
the History observer. [History](HISTORY.md#related-desktop-runs) records
it when the run first commits, so related runs remain discoverable after
the tabs and queue are gone. This link is for navigation only and does
not affect recovery decisions, receipt hashes or the ledger.

**Launch after interruption.** The store's exclusive owner reconciles
only its own unresolved admissions. Hold ownership through worker exit,
audit cleanup and the last recovery write, including failed startup and
incomplete shutdown. Neither a free database claim nor elapsed time proves
the writer has gone. A CLI writer may still be active.

Match the admitted session, activity, request or run token and applicable
ledger stamp. Preserve a matching terminal. Before treating a missing end
as an interruption, account for any valid saved hold or deliberate pause
under the [restore check](M2_PLAN.md#c1c5-design-for-review). With the
previous owner gone and no such explanation, the task has an unknown
outcome and no session or queue controls. Retry starts fresh from Setup.
Uncertain ownership or contradictory evidence blocks recovery actions.
Launch writes no terminal. [History alone](HISTORY.md#incomplete-runs)
cannot establish interruption or recreate a task.

Under the affected database's exclusive claim, restore and reset must refuse
a saved admission or deliberate pause, including standalone integrity
checks. Keep the window's own task guidance. Setup alone
does not block replacement. An unavailable store cannot establish clearance.

**Queue contract** (M2-B8, accepted by the user 2026-12-18; built in
[Segment C](M2_PLAN.md#segment-c--work-survives-the-app) unless marked current):

- The queue is the dispatcher's set of admitted, nonterminal sessions. Queue
  logic stays in the dispatcher; persistence is reached through a core protocol
  that `db` implements.
- Exactly one process owns a durable queue: the desktop, which holds one
  queue-owner lock for its lifetime. The lock is keyed to the recovery store,
  not to the window-instance mutex. A process without the lock writes nothing
  to the store.
- A CLI run is a foreground session in its own process-local queue. It never
  inspects, writes, releases or owns the desktop queue. A cross-process custody
  wait is explicit on both sides ([DISPATCHER](DISPATCHER.md#holds-and-waits)).
  For maintenance only (user, 2026-12-25), db may check under
  the database claims whether saved work blocks the requested operation.
  Return yes or no. No task details, counts or queue controls cross that
  boundary. Failure to check never counts as clearance.
- An entry exists only because a user admission created it (current). The
  scheduler, launch, a wakeup and a release never create one.
- One commitment authorizes at most one execution run: one run id, admitted
  once. Recovery may continue that run but never creates another from the same
  commitment. The table below applies the rule to each situation.
- User holds are distinct from waits and end only by the user's release
  ([DISPATCHER](DISPATCHER.md#holds-and-waits)). Nothing runs at launch:
  queued or held executions, Verify, Baseline and Rebaseline come back held.
- Committed plans and paused continuations record the ledger instance they were
  planned against, including one bound only at the run's first recorder;
  loading or resuming refuses a mismatch.

One commitment, one run (user, 2026-12-18). "Today" says where the row is
enforced now; a row named for a later checkpoint is built there.

| Situation | Expected behavior | Today |
| --- | --- | --- |
| User commits a reviewed plan | One run is created and admitted, then queued or started. | Current |
| A start for an already committed plan, or a repeated command id after a lost reply | Answers with the existing run; never admits a second. | Current |
| User resumes a held execution | Continues the original admitted run after fresh preflight. A hold that never started starts that run for the first time. | Current |
| User resumes a paused execution | Continues the same run after fresh custody and preflight. An offline drive keeps the run paused for explicit Resume. | Current, including desktop restart |
| Queued or held execution survives a restart | Restored held, keeping its original commitment and run id. Starts only on Resume or Resume all. | Current |
| Execution interrupted after effects may have begun | Only a still-paused continuation may resume. Without a terminal, a run that was running or marked resuming comes back interrupted with an unknown outcome. Retry plans afresh. | Current |
| Execution refused at preflight, canceled or discarded before it started, or ended | The commitment is consumed. Running again needs a new plan, review and commitment. | Current |
| A consumed commitment is submitted again | Refuse another execution. Withdraw the stored start permission before RUNNING or a pre-start cancellation or refusal. | Current |
| A CLI commit token is presented again | A token is not a commitment: the CLI plans afresh, and a match mints a new commitment and run under fresh preflight ([COMMANDLINE](COMMANDLINE.md#commit-tokens)). | Current |
| Same-task retry or Edit setup | A new plan, review, commitment and run. | Current |

### M3+ — scale and new workflows

**Status:** Unrealized

Adds incremental change sources, evidence-justified parallelism, ingest,
replay/repair, and additional interfaces. New workflows reuse the same
typed plan/review/preflight/execution path; optimizations must preserve the
existing identity, evidence, custody, and settlement contracts.

---

## 7. Documentation ownership

[DOCUMENTS](procedures/DOCUMENTS.md#subject-ownership) lists which document
owns each subject.

When a detail changes without altering a cross-module contract, update its
owning module document rather than copying it here. Add architecture detail
only when multiple layers must coordinate around the decision or when changing
it would reinterpret durable state or public contracts.

`BRIDGE.md` owns exact bridge commands and wire behavior; `DEFENSE.md` §1.3
owns normative scalar and containment walls. The active interface lifecycle
ownership and source locator are stated in §4.10 above. A coordinated
replacement must update this document and that locator in the same
implementation commit that activates it.
