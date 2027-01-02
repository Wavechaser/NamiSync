# Planner Module

The deterministic paired-sync planner, signed-64 boundary and independent
planning-source admission and desktop Setup are active. The
100,000-operation shape is a performance fixture, not a production maximum;
DEFENSE owns active admission and PRESENTATION owns focused review-scale checks.

## Purpose

The planner is a pure deterministic transformation from immutable evidence and
policy snapshots to an immutable `Plan`. It decides intended operations and
dependencies; it never touches the filesystem, writes a database, asks a human,
or executes/repairs anything.

## Required Inputs

```python
plan(source: ScanResult, target: ScanResult,
     correspondence: MappingSnapshot, options: SyncOptions, *,
     review_admission: PlanReviewProducerAdmission | None = None,
     checkpoint: Checkpoint | None = None) -> Plan
```

The optional exact producer admission is counter-free and exposes only
independent domain/informational source gates. Mapping, assignment, operation,
logical-byte, and final plan-result admission use that capability; it cannot
charge the workflow's cumulative retained budget. During a plan run it shares
one opaque admission token with the separate exact `PlanReviewAdmission`; this
is refusal provenance, not a counter or retained-budget capability. Logical-
byte overflow is issued through the supplied producer admission so workflow
accepts only the active run's signal. Direct calls without a producer admission
still raise the private signal, but it is deliberately unadmitted to any
workflow. The separate retained-plan helper accepts only exact
`PlanReviewAdmission`.

### Cancellation

`checkpoint` is core's cooperative checkpoint, passed by the workflow to `plan()`
and `adopt_plan_candidate()`; it raises to stop and otherwise changes nothing about
the plan. The loops that work on each scan row, operation or assignment take their
rows through core's `cancelable()`, which checks every `CANCELLATION_STRIDE` (256)
rows. Sorting, plain indexing, the destination policy and the fingerprint's JSON
encoding are not interrupted. Neither is the workflow's preflight judgment of the
finished plan, which can be the longest wait for plans with many removals or
renames ([measurement](PERFORMANCE.md#cancel-to-custody-release--2026-12-23)). A new
loop that works on each row of a plan-sized population needs the same wrapper.

## Implemented M0 Surface

`namisync.modules.planner.plan()` is a pure transformation over frozen core
snapshots. `namisync.core.planning` owns the serializable plan, operation,
assignment, policy, deterministic-id/fingerprint, selection-digest,
and shared capacity contracts. Planning uses the whole admitted candidate
population and the batch-shaped identity destination policy. Scoped planning
remains an accepted future outcome without a placeholder parameter or type.

The ten exact planning dataclasses are frozen and slotted, so their
instances carry only their declared fields. This structural constraint does
not change plan identity, fingerprints, payloads, equality, validation, or
selection behavior. The named internal (rung 3) workflow transfer validates
exact public types and declared fields once; downstream first-party readers then
trust the immutable adopted values. External (rung 1) inputs and reentrant
(rung 2) policy callbacks retain their separate ingress and ordering checks.

Depth ordering, parent walks, and strict descendant checks use the shared
relative-path helpers in `namisync.core.pathing`. Their Stage 5.5 promotion was
a pure relocation: the existing planner test file and all 31 behavioral tests
remain unchanged.

The implementation emits explicit parent-first directory operations, file
copy/update/no-op intent, correspondence-qualified move or composite
move-update intent, target-only policy operations, and dependency-ordered
directory cleanup. Blocked unsupported/collision items remain in the plan.
Planner and preflight both call `calculate_required_bytes()`; neither stores or
guesses target free space.

`options` contains deletion and preservation policies, the symmetric mapping
filter snapshot, the selected `DestinationPolicy`, and the fingerprinted
`propagate_source_casing` policy plus any already-extracted enrichment metadata.
The casing policy defaults to false and is exposed through the primitive
semantic-settings facade; the CLI and the desktop both offer it.
`MappingSnapshot` contains prior accepted pairs/no-ops and optional ambiguity
and identity disqualifiers. The workflow's scan-scoped correspondence reader
does not turn retained inventory paths or old link counts into current hardlink
evidence. Move eligibility checks current source and target link counts and
identity multiplicity, plus unique prior correspondence; repeated names of one
file in ledger history alone do not disqualify it. Observed target
free space is deliberately absent: review and execution call `observe()` and
judge the same pure required-byte formula against current space.

The Stage 6 adapter supplies one backend-canonical frozen Setup snapshot. The
workflow translates its planning fields into immutable `SyncOptions`; linked
verification remains workflow/session policy rather than planner input.
Planner never rereads settings or accepts a parallel execution-time choice.
Setup behavior is owned by DESKTOP_UI and INTERFACES. External encoding is owned by
[BRIDGE.md](BRIDGE.md).

No input may be fetched from SQLite, settings, clock, or filesystem inside the
planner.

Planning workflow supplies already-adopted immutable scans and one exactly
captured correspondence result. Planner trusts those scan identities, captures
the destination-policy identity and callback, and gives the callback the same
filtered `FileRecord` leaves plus the adopted target scan. The callback boundary
still checks filtered source rows, target domain rows, and target warnings
through three independent counter-free gates before invocation. Its returned
assignment is source-gated and reconstructed exactly once. The four raw mapping
populations and the combined operation population each retain their independent
first-excess gates; no mapping index, operation builder, dependency sort, or
callback-input copy is charged as retained state.

Workflow exact-adopts the fallible internal planner result once and retains
that same immutable `Plan` identity. Admission validates the exact outer plan,
operations, endpoints, profiles, policies, filters, assignment, required
volumes and bytes, deterministic operation ids, and declared fingerprint
without rebuilding the plan graph. Canonical `plan_fingerprint(value)`
revalidation deliberately keeps the existing complete semantic projection to
reject compound field drift; this row neither redesigns that identity contract
nor charges or freezes its construction cost. Workflow then charges the final
operation rows and only the unavoidable operation/dependency, assignment, and
required-volume shallow slots once. Selection remains ordinary workflow policy
and is neither copied nor charged by this prerequisite. First excess raises the
private exact plan-limit signal without publishing a partial plan.

Review-limit authority requires the private signal type, exact PLAN fact, and
active same-run admission token. Workflow supplies one counter-free producer
gate alongside its separate cumulative retained ledger; they share only that
opaque token, not counters or retained-budget mutation. Planner logical-byte
accumulation issues the signal through the supplied producer gate. Destination-
policy identity, assignment, or unreviewed fingerprint failures—including
tokenless exact signals and lookalikes with the same fact-shaped attributes—
propagate or fail loudly without becoming refusal. Reviewed fingerprinting uses
the one captured policy identity instead of rereading extension-owned policy
properties across the reentrant boundary.

`snapshot_plan_options`, `plan`, and `adopt_plan_candidate` isolate their
public call frame and retire traceback/cause/context links before an error
escapes. Property, assignment, fingerprint, and validation failures therefore
preserve their existing public type, identity, and behavior without retaining
stage-dependent policy, callback, shared scan, or input frames. Successful plan
adoption returns the exact producer value; retained-plan admission remains a
separate workflow step. The `ScalarDomainError` cause of the required private
logical-byte signal remains by identity after its own frames retire. Arbitrary
custom exception state leaves with the caller and is not retained planner
custody.

Those counters establish the planning-source wall, not the unrealized complete
retained-graph model. Policy and planning construction temporaries,
sorting/index storage, selection and preview values, additional complete-tree
projection, generic container allocation, serialization/codec copies, native
views, browser copies, and task retention require the later predeclared
reservation model and independent validator.

Core policy admission bounds the raw shape before canonicalization. A filter
snapshot is an exact tuple of at most 64 nonempty valid-Unicode patterns, each
at most 1,024 UTF-8 bytes and together at most 16,384 bytes. An assignment is
an exact tuple of at most 150,000 typed items. Destination-policy name/version
and optional group/conflict annotations have no narrower production grammar;
each value is capped by the plan-domain ceiling, and their complete combined
occurrences remain outside active publication-graph admission.
Constructors and policy/assignment validators revalidate these contracts so
forged frozen fields do not bypass them.

## Exclude filter syntax and effect

Setup's Exclude filters field adds one pattern per Add filter click or Enter.
Patterns are Windows-style root-relative globs, not regular expressions or
gitignore rules. Matching is case-insensitive for ordinary Windows names;
both `/` and `\` are separators. Leading and trailing spaces are literal and
are not trimmed. There is no negation/re-include rule or separate syntax check:
admission validates nonempty Unicode text and the bounds above.

`*` matches any sequence, including path separators; `?` matches one character;
`[abc]` matches one listed character and `[!abc]` one unlisted character.
Backslash is a separator, not an escape. Bracket forms such as `[*]` match a
literal wildcard. Matching considers the complete relative path and each of
its ancestors, so matching a directory excludes its descendants too.

| Pattern | Effect |
| --- | --- |
| `*.tmp` | Exclude `.tmp` files at any depth. |
| `build` | Exclude the top-level `build` entry and its entire subtree. |
| `*\build` | Exclude nested `build` entries and their subtrees; add `build` separately for the top level. |
| `photos\*.raw` | Exclude matching `.raw` files anywhere below `photos`, including deeper folders. |
| `report?.txt` | Exclude root-relative names with one character after `report`. |

Filters apply during planning after scanning; they do not prune traversal or
make an incomplete scan complete. Excluded source entries produce no copy,
update or directory-creation operation. Excluded target files are protected
from target-only removal; excluded target directories and ancestors containing
excluded entries are protected from directory cleanup. Unsupported entries may
be omitted from plan rows by a filter, but scan-completeness safety still applies.

The plan freezes and fingerprints the canonical filter snapshot: `/` becomes
`\`, exact duplicate spellings are removed, and patterns are sorted. Case
variants remain distinct entries even when they match alike. Later edits or
default changes do not modify an existing reviewed plan.

## Plan Contract

A plan snapshots roots and `VolumeId` evidence, complete-scan state, filters,
semantic options, `PreservationPolicy`, policy/version fingerprint,
deterministic operations, dependency graph/order, required volumes, required
content bytes, concurrency assumption, and all source/target stat evidence
needed by preflight. It contains no target-free-space observation.

A plan also contains no content hash, copy-stream attestation, verification
digest, or ledger evidence classification. Those values cannot affect dry-run
intent and are queried from current ledger state only by later execution or
inventory detail surfaces.

Each operation has a stable id derived from canonical intent—not list position
or random state—and includes kind, source/target relative paths, expected
before-state, intended after-state, byte contribution, reason code,
dependencies, and blocked/conflict detail. Execution never recomputes target
paths or destination policy. Expected/intended metadata uses
`MetadataSnapshot` (attributes and creation time) under the snapshotted
preservation policy. No stream manifest enters a plan.

Within an operation the planner reuses one immutable `FileStat` for
fields drawn from the same observation. A recase takes its intended
state from the observed target. Source and target observations stay
separate even when all their fields match.

Within one plan, operations with the same nearest created parent share
its single dependency tuple. The lookup lasts only for planning. Cleanup
dependencies still follow the independently ordered removal graph.

Plan and operation hashes use explicit complete field projections rather than
generic dataclass traversal. `plan_fingerprint()` omits only the plan's own
fingerprint; the canonical encoding of `plan_projection()` includes it. Non-null file indices use
canonical quoted `FileIndex128` text, while sizes, timestamps, and other integer
fields retain their numeric form. Sequence order and the established canonical
JSON ordering of required-volume sets remain unchanged. Policy hashing keeps
the destination policy's intentional name/version projection, not its private
implementation state. Unsupported objects or keys and nonfinite numbers refuse
at the shared closed JSON boundary described in [CORE.md](CORE.md).

The shared epoch-6 cutover changes identity-bearing hashes; frozen identityless
plan bytes remain identical. Workflow refingerprinting rejects an old
numeric-identity fingerprint before execution while unchanged identityless
fingerprints remain compatible. Current process-local workflow checkpoints are
unversioned typed values; database reset does not silently rewrite old
commitments.

Valid Unicode strings retain their established UTF-8 encoding, including
supplementary characters and literal backslash text. Malformed surrogate code
units in any hash input or key refuse at strict serialization; they are not
silently rewritten into a different decoded value. Scanner path validation and
optional warning-detail omission remain separate admission rules described in
[CORE.md](CORE.md).

`ExecutionSet` selects a dependency-closed subset and carries per-operation
status. Its optional `Commitment` binds both the plan fingerprint and a
deterministic digest of that exact selection; changing either invalidates the
commitment. Workflow derives M0's safe subset from the full plan: direct
blockers stay `BLOCKED`, correspondence/dependency exclusions stay `DEFERRED`,
and incomplete scans withhold destructive/identity operations. Planner itself
continues to emit complete deterministic intent and does not hide those items.
That split is deliberate: a blocked parent/type conflict or unsupported source
row remains reviewable alongside the raw policy removal the target-only diff
would otherwise request. `derive_execution_selection()` quarantines the
same-correspondence removal and blocked dependencies before preflight/execution,
while unrelated safe work remains selectable. Interfaces therefore show full
intent but can execute only the derived safe selection; they must not treat raw
`Plan.operations` as executable authority. `quarantined_operation_ids()`
checks each operation path's ancestor keys against the blocked source and
target sets, and a destructive path against the blocked targets' ancestor-key
closure, so the quarantine check in each derivation, selection change and
preflight check costs O((N + B) · h) ancestor steps for N operations, B
blocked paths and path depth h, not O(N · B). With nothing blocked it walks
no ancestors.

## Diffing And Operation Rules

- Compare through `DestinationPolicy.assign()`, including the M0 identity
  assignment; never directly assume source path equals target path.
- Apply the plan's filter snapshot symmetrically before diffing. Location
  ignores have already bounded scan completeness.
- Compare mtimes within the coarser capability granularity.
- Matching size, mtime within the coarser granularity, and the shared managed
  attribute subset (readonly, hidden, system, and not-content-indexed) is an M0
  metadata no-op. Drift in any managed bit plans an update even when size and
  mtime are unchanged. Raw unmanaged bits such as ARCHIVE and TEMPORARY remain
  in both reviewed snapshots but do not schedule work the executor does not
  propagate. Content-aware no-op comes later.
- `metadata_equal` is the pure file predicate used by planning and
  [folder comparison](WORKFLOWS.md#folder-comparison). The timestamp
  tolerance includes its endpoint. Comparison handles name spelling,
  missing observations and object type separately, without building a plan.
- Source-only files plan copy; changed matched files plan update.
- Every directory the plan will create has an explicit parent-first
  mkdir-with-metadata operation; file and child-directory operations depend on
  their parent mkdir. Executor never creates an implicit parent.
- Target-only files/directories follow additive/trash/internal-mirror policy.
- A nested file named `.synctrash` facing a reserved directory on the
  other side is a blocked type conflict. Reserve that key before identity
  matching so a move cannot take the file either.
- Directory cleanup reasons about removals planned in this same plan, not only
  the pre-scan tree. It visits target directories deepest first and skips one
  with an ignored child anywhere below it, an unsupported target entry,
  a filter-excluded target record or an
  unremoved target file below it by key, or a direct child (by exact parent
  spelling) that is neither desired nor already cleaned. Only target-side
  unsupported entries block cleanup here, including one a filter hides from
  plan rows. A prior-run temporary file can disappear during the normal
  sweep of touched parents. A later scan can then offer cleanup of a
  newly empty directory. A visible source-side unsupported entry leaves the target
  directories above it to the workflow quarantine (see Plan Contract), which
  defers their cleanup behind the entry's blocked row; a filter-excluded one
  has no blocked row, so that cleanup stays selectable, which is safe because
  the hidden entry is never mirrored. A cleanup depends on
  the removals at its exact path and below it by key, and on every cleanup
  whose exact parent spelling is this directory's path, so case-colliding
  children each count; cleanups are indexed once by exact path. Blockers
  mark each record's ancestor keys once, stopping at an already marked key;
  children and descendant removals are indexed once. Cleanup therefore costs
  O((F + D + U + R) · h + Σ dependencies) for F target files, D target
  directories, U unsupported target entries, R planned removals and path
  depth h, instead of rescanning every target record for each directory. The
  bound counts ancestor steps; each step slices and hashes a key, and each
  record's filter evaluation also walks its ancestors, so very deep paths cost
  more than the bound suggests. A target-only chain h deep still lists Θ(h²) dependencies, as the plan
  shape requires. The child term assumes each directory spelling is listed
  once, as the scanner lists it; a repeated record rereads its children.
- Same-side case collisions and file/directory collisions become blocked
  operations with no guessed winner. Each blocked row of a source case
  collision carries its own record's exact spelling as source path and its
  stat as expected and intended state, so rows whose spellings differ keep
  distinct operation ids even when they share a destination.
- A single source and target file that share a Windows path key but differ in
  exact spelling retain the normal metadata result: changed content plans an
  update and matching metadata plans a no-op. The typed `case_mismatch` reason
  is a non-blocking review advisory. By default the operation preserves the
  target's observed spelling. The captured `propagate_source_casing=True` policy
  instead emits a zero-byte `recase` operation when metadata already matches,
  carrying both observed and requested spellings for a same-volume rename. If
  content metadata changed, the required update also publishes at the requested
  spelling. Recasing does not create a trash version, rewrite content, or recase
  parent directories; a distinct occupied case-sensitive destination is refused
  by the non-replacing rename rather than overwritten.
- A one-to-one source/target file pair in the same exact parent whose basenames
  differ only by canonical NFC/NFD representation retains the normal update or
  no-op result with a typed `unicode_normalization_mismatch` advisory. Planning
  preserves the target's observed spelling and never normalizes either name.
  Ambiguous groups and target entries already claimed by exact matches are not
  paired heuristically.
- Move detection requires unambiguous prior source correspondence, stable
  identity, link count one, unique identity occurrence, and a safe target-side
  move. It never equates source and target filesystem IDs. The stored pairs
  are indexed by source identity once per plan, on the first search that
  reaches them, so the search costs O(P + U) for P stored pairs and U
  unmatched sources instead of scanning every pair per source. The index
  relies on exact `FileIdentity` pair identities, which mapping snapshot
  admission enforces.
- A rename plus content change is one composite move-update intent with one
  final ledger result, even if execution uses recoverable internal stages.
- A directory rename always decomposes into per-file identity moves, the full
  parent-first mkdir chain, and dependency-ordered cleanup of directories made
  empty by those moves. There is no M0 directory-move operation; interfaces may
  group the decomposition as one folder-level review item.
- Unsupported scan entries remain visible and blocked; they do not vanish from
  the plan.

## Capacity

One pure capacity function is shared by planner and preflight. Required bytes
cover the maximum concurrent target-volume temps plus operation-specific
overheads and never count move/trash/delete metadata operations as transferred
content. Live trash consumes space until a retention workflow actually removes
it. Reclaimable orphan temps are an observation used by preflight, not optimistic
planner state.

Stage 1 removed `worker_count` from options, plans, fingerprints, and payloads.
The current executor admits one file operation at a time, and the capacity
contract has no dormant file-concurrency tuning input.

Planner construction follows the active checked-arithmetic and pre-publication
refusal contract in
[BRIDGE.md](BRIDGE.md) and [DEFENSE.md](DEFENSE.md) §1.3; planner defines
no local numeric domain. Every logical-byte rollup uses checked signed-64
addition; an aggregate excess refuses publication with the typed plan/domain
`logical-bytes` review-limit fact rather than wrapping or becoming a free-space
diagnostic.

The function consumes target `CapabilityProfile.supports_hardlinks`, populated
from the Windows `FILE_SUPPORTS_HARD_LINKS` volume flag. For each concurrently
in-flight update on a non-hardlink target it counts both the new replacement
temp and the displaced old-version backup copy. It does not infer support from
filesystem name or an attempted operation.

## Scope And Selection

Planning uses the whole admitted candidate population; workflow-owned execution
selection closes dependencies, recomputes capacity/summaries, and reports forced
exclusions. Pattern, explicit candidate, and recorded-run planning scopes remain
unrealized, including history replay, as described in [FEATURES](FEATURES.md).
Those future outcomes do not prescribe a placeholder scope representation.

The accepted Stage 6 review surface is a memoized workflow/interface
projection of one immutable plan. Planner remains the authority for operations,
dependencies, reasons, immutable statistics, and the pure dependency-closed
selection calculation; search, collapse, windows, anchors, accessibility
framing, live result overlays, and inferred move-peer presentation do not alter
the plan.

Multiple operations targeting one canonical path remain distinct executable
members even when presentation groups them. Selection is global and
dependency-closed, independent of filter and viewport, and execution commits to
its exact digest. Notices are informational and cannot enter selection,
collapse, path, detail, or execution scope. A refused bounded projection stages
no partial review artifact. Tree identity, revision safety, paging,
rollups, overlays, and move-peer suppression rules are owned by
[PRESENTATION.md](PRESENTATION.md), with numeric containment in
[DEFENSE.md](DEFENSE.md) §1.3.

Replay, undo, and repair always plan fresh against current scans/evidence. A
historical operation list is scope input, never executable authority.

## Destination Policy And Ingest Provision

The M0 identity policy returns a batch assignment. Batch shape is permanent so
future templates can detect collisions and keep companion groups together.
The identity policy validates and folds the destination path before sharing
an equal source key. Assignment validation still checks both keys and retains
each path's original spelling.

Assignments must be deterministic, root-relative, collision-complete, and path
validated. Policy/enrichment versions and assignment results are snapshotted in
the plan; callback inputs are already-adopted immutable scan values. Ingest
origin evidence uses feature-owned namespaced annotations
(`ingest.origin.*`) so a later implementation does not require new generic
schema. No policy receives filesystem or executor control.

The semantic-settings `preserve_ads` policy has no dedicated CLI/UI control and
its transfer behavior remains latent. A saved `true` changes only the options and
fingerprint of a CLI plan; desktop Setup always plans with it off. When it is implemented, planner's only
ADS responsibility is a mapping-level warning when the target capability cannot
carry streams; enumeration, byte transfer, and validation remain executor-time
work. M1 has no ADS-enabled mapping or per-operation ADS state.

## Expectations Of Other Modules

- Scanner supplies complete typed snapshots and conservative capabilities.
- Database repositories supply immutable prior correspondence; planner never
  writes it.
- Workflow snapshots policies/settings and coordinates enrichment.
- Preflight judges the plan against a later world without altering it.
- Executor follows operation/dependency intent exactly and reports outcomes; it
  never improves or repairs a plan.
- Interfaces may filter/render operations but cannot change dependency rules.

## PoC Hardening

- Full mkdir chains fix nested empty-directory non-convergence.
- Planned-removal-aware cleanup fixes orphaned target directories.
- One capacity function and explicit concurrency fix multi-update undercount
  and planner/executor formula drift.
- Mapping evidence includes paired no-ops so later renames do not degrade to
  copy+trash.
- Incomplete scans and unsupported entries remain visible; unsupported items
  are blocked, while workflow permits only completeness-independent operations.
- Managed-attribute-only drift is update-worthy; unmanaged attribute drift is
  retained as evidence without causing a non-convergent update. The remaining
  metadata no-op risk is content changing behind equal size/time/managed
  attributes, and later content evidence is additive.
