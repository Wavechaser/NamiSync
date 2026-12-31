# Core Module

Status: scan/plan/preflight, session/event/evidence, execution, integrity, and
recording contracts are implemented. Active contracts include fixed XXH3-128
content, the nominal heterogeneous result vocabulary, published-copy/post-copy
evidence, compound phase results, standalone and linked integrity continuation,
the exact core-event v5 codec, signed-64 scalar boundaries, typed review-limit
facts, full-width Windows file identity, shared relative-path hierarchy helpers,
and recursive inventory scope. Finite plan-source admission and single exact
typed scan adoption are active. Population and retention walls are limited to
the active count and request bounds described in `DEFENSE.md`.

The external bridge contract is owned by `BRIDGE.md`; scalar and containment
walls are owned by `DEFENSE.md` §1.3. Scoped recording continuation and terminal
checkpoint cleanup are active below. Live events use v5; current persistence
uses ledger v7/history v12 (migrated from v0.1.0's v4/v8 and from ledger v5 or v6
and History v9 through v11), including the corrected ledger/plan
identity hash contract. Prior event epochs
have no supported decode or compatibility route; public paths reject them and
no positive compatibility fixture remains.
Component docs point to those authorities rather than copying task authority or
unrealized retention shapes.

## Purpose

`namisync.core` defines the vocabulary and invariants shared by the system. It
contains no scanner, planner, executor, database, dispatcher, workflow, or UI
policy. It imports only the Python standard library; direct filesystem access
is limited to shared root-authority mechanics, and core owns no SQLite, clock,
or presentation collaborator.

Core exists to make unsafe or inconsistent states difficult to express. A
module may add behavior behind these contracts, but it may not invent a second
session state machine, event shape, path identity rule, outcome vocabulary, or
attestation format.

## Owned Contracts

The [architecture source locator](ARCHITECTURE.md#31-contract-authority-and-source-locator)
maps identifiers, immutable evidence/plans/results, session/event vocabulary and
module protocols to their canonical symbols. `ExecutionSet` remains the explicit
mutable execution-status carrier. Core owns shared path/identity and capacity/
operation-ID calculations; domain walking and observation remain module policy.

`MANAGED_FILE_ATTRIBUTE_MASK` governs readonly/hidden/system/not-content-indexed
equality and mutation; metadata retains the full observed bitmap. Stable volume
identity remains distinct from corroborating evidence. Outcomes/reasons are
typed; free-form text is presentation, never control flow. The generic runner
alone resolves cooperative pause/cancel and emits Terminal. Ephemeral root
admission uses fresh evidence and typed failures, never persisted authorization.

Core provides exact nonnegative population measurement and excess comparison shared by
independent admission owners, plus typed plan-review limit facts, counter-free
raw source-population gates, exact declared scan adoption, and cumulative
admission only for final domain/informational rows and unavoidable
simultaneously retained shallow references. Exact
`PlanReviewProducerAdmission` gates expose no cumulative `admit` capability;
exact `PlanReviewAdmission` ledgers expose no raw-source gate. One counter-free
producer gate may serve the sequential plan stages; it shares no counters
with the retained ledger, only one opaque same-run admission token. Both
capabilities issue the same private exact plan signal with that token, while
inventory owns a distinct private exact signal and domain-local token.
Each final reference slot uses the fixed eight-byte charge; disposable
construction owners do not enter that ledger.

`core/review.py` is the canonical source for the two population
primitives and for the plan constructors, limits, counter order, and adoption
rules. The comparison primitive validates only the measured count or byte
charge; each trusted owner still declares its local wall, count placement,
precedence, fact/error type, and user outcome. Source gates test each independent
raw population before its first excess. `ScanResult` construction owns complete
graph validation. Workflow adoption retains exact result/tuple transfer checks
and independent raw domain and informational population admission, then retains
that immutable object through planning and passes the same identity to
first-party read-only consumers. Reducing scans at [publication](WORKFLOWS.md#review-publication)
does not refund their admission charge. Producer gates remain non-accumulating; the
retained ledger charges only final shallow slots. Workflow catches only the
private exact plan signal carrying the active token, reconstructs an exact PLAN
fact, retires the raw signal graph, and retains neither the signal nor admission
in its result. Tokenless and different-run same-domain signals are loud rung-3
failures rather than refusal authority. It
deliberately charges only the declared shallow slots. It does not establish
aggregate process-memory containment. Focused presentation costs are measured
at their owner; no complete-task reservation model is a prerequisite.

Core's stateless root probes carry no module policy and remain standard-library-
only. `core/pathing.py` stays purely lexical and does not re-export native anchor
or volume probes from `core/root_authority.py`; the architecture locator owns
the remaining file/symbol inventory.

`core/disk_topology.py` is the stateless read of the current drive letters and
of which physical disks back one local volume: the volume's GUID name, its disk
extents, and each disk's bus type and seek-penalty property.
`logical_drive_roots` only lists the letters, bounded at 26, and resolves none
of them; inventory's volume resolver and the scheduling reader share it. It opens only zero-access handles with
`FILE_ANY_ACCESS` queries, so no volume data is read or written. Before any
call that can perform I/O, `volume_name` reads the root's own drive letter
lexically and resolves it with `QueryDosDeviceW`, an object-namespace lookup
that touches no device or network. Only a `\Device\HarddiskVolume` target
proceeds; UNC, volume GUID and other device paths, mapped
network and `subst` letters, and unassigned letters raise `OSError` with no
further native call, because resolving a disconnected network root can block
for tens of seconds. A nested mount under a local letter stays local. A disk counts
as spinning unless its bus type is known and not USB and it reports no seek
penalty; an unreadable or unknown property counts as spinning. Extents that
cannot be read, or that name no disk, raise `OSError`, so a caller falls back
to scheduling without disk keys. Disk numbers and
volume names are scheduling evidence for the current attempt only and are never
stored.

The scan/model, planning, preflight, and integrity contracts are frozen and slotted where required by their source definitions. Their declared fields, identity, validation, and serialization semantics are canonical in the corresponding modules under `namisync/core/`; this document records their meaning and adoption boundaries without duplicating field inventories.

Planner-result admission validates the exact compound `Plan` contract and
returns the producer's immutable plan by identity instead of rebuilding its
operation and evidence graph. Endpoint evidence, profiles, policy and filter
snapshots, assignment, required volumes and bytes, deterministic operation ids,
and the declared fingerprint must still agree with the admitted inputs.
`plan_fingerprint()` keeps its existing canonical projection and wire/hash
identity; retained-plan capacity admission remains a separate workflow step.

Preflight observation/verdict and integrity command/context values are frozen
and slotted as declared by their owning symbols. This excludes
undeclared outer instance state without changing observation, refusal,
candidate, recorder, or continuation semantics. `ObservedWorld` validates its
scalar and UTC fields before touching mapping inputs. It preserves an exact
`datetime` already using `timezone.utc`, canonicalizes datetime subclasses and
zero-offset UTC aliases, then copies `stats`, `paths`, and `roots` into private
dict-backed read-only mapping proxies.
`target_parent_paths` remains an exact immutable `frozenset`, so the complete
published observation graph is read-only and caller aliases cannot change it.
Observer-world and preflight-verdict admission validates exact outer and leaf
types plus plan scope, path, endpoint, selection, truth, and text relations
without rebuilding either graph. The observer world reaches judgment by
identity, the verdict must retain that exact world, and workflow retains the
exact callback verdict after its independent informational gate.

The contracts above omit `__weakref__` where declared in source; current leak
regressions use explicitly weakref-capable witnesses. Do not add blanket weakref
support: it adds storage to every instance. Add `weakref_slot=True` only to a
named contract when a concrete ownership or leak witness requires it, including
its representation cost in the owning model.

`ScanScope` has exactly three canonical shapes. `FULL` carries neither exact
paths nor subtree roots; `PATHS` carries only exact paths; and `SUBTREES`
carries one or more minimal subtree roots plus any exact paths outside those
roots. Scope factories normalize and deduplicate relative Windows keys,
remove descendant roots by path-segment ancestry, remove exact paths already
covered by a root, and promote root `""` to `FULL`. Direct construction
enforces the same shape invariants, so scanner and recorder branches cannot
silently reinterpret malformed scope. Root minimization and exact-path coverage
reuse the keys computed during path admission and walk their ancestor prefixes.
The number of ancestor checks scales with total path depth.

Every `Root.root_id` is nonempty valid Unicode and is capped by the derived
`MAX_ROOT_ID_UTF8_BYTES`: the admitted request-id byte ceiling plus the UTF-8
lengths of `inventory:` and `:refresh:` and the decimal width of
`MAX_SAFE_INTEGER`. This admits the longest production inventory refresh id
without turning an internal identifier into an unbounded source primitive.

`SyncOptions.propagate_source_casing` is a fingerprinted planning policy. It
defaults to false, is available through the primitive semantic-settings
facade, and survives typed workflow checkpoint custody without changing the plan
shape.
`OperationReason.CASE_MISMATCH` and
`UNICODE_NORMALIZATION_MISMATCH` are non-blocking review advisories; collision
states remain separate typed blockers. The old `BlockedReason.CASE_MISMATCH`
value remains decodable for compatibility with prior serialized plans, but the
current planner does not emit it. `OperationKind.RECASE` represents a
same-Windows-key filename spelling change explicitly, carries prior-target
evidence, contributes zero content bytes, and never implies update/trash
semantics.

Executor continuation and collaborator contracts are implemented in
`core/execution.py`: the mutable `ExecutionSet`, immutable `ExecutionReview`
and `RecordingSpec`, fixed-format `RunId`, typed failure decisions/reasons,
copy digest, and filesystem/copy/recorder protocols. `ExecutionReview` exposes
only the exact plan, selected operation ids, run id, and a private read-only
copy of current status to observation and judgment. It admits exact dict or
mapping-proxy status input, checks fixed ids and selection/status subsets
without rebuilding the plan, and shares the same plan-ordered
remaining-operation helper with `ExecutionSet`. `RecordingSpec` is the
shallower recording projection: it retains the already-admitted plan,
selection, run id, and optional commitment by identity after exact shallow
checks. It can carry a `PlanFingerprintCheck` computed from that plan
in the current invocation. It exposes no mutable status, evidence,
progress, or recording attribution.
`ExecutionSet.bytes_done_high_water` is public continuation state: callers may
restore it through the dataclass constructor, `replace()` preserves it, and it
participates in equality because it changes later progress behavior. The
selected-content bound remains a derived, non-comparing validation cache. The
constructor and producer-return audit share one mutable-overlay validator for
settlement, recording, byte-progress, and published-evidence relations. It does
not reconstruct the already-valid immutable `Plan`, attestation, file-stat, or
recorded-identity graphs. Published evidence still requires copy provenance, a
regular-file subject, matching attestation/reviewed sizes, successful
byte-producing status, the execution run scope and reviewed target path, one
recorded location, and consistent operation-local recording attribution.

`ExecutionSetAuthority` retains the canonical plan, selection, commitment, and
user-deselection objects by identity, the exact run-id value, and detached
status, recording-reason, publication-evidence, task-issue, omission, and byte
high-water baselines. It has no plan fingerprint, operation-fact graph, or
reconstructed commitment/evidence/issue leaves. Snapshot and strict callback
comparison are shallow: they preserve every prior outcome and immutable
evidence/issue reference while allowing only the declared producer-progress
suffix. Shallow describes the graph boundary, not constant cost: authority
capture detaches retained overlay maps and strict comparison walks prior
entries, so work can still scale with the retained overlay population. Public
workflow admission performs the complete continuation check;
executor and verifier returns each receive one compound mutable-overlay audit.

The execution checkpoint retains `bytes_done_high_water` as typed domain state.
The execute-only `reported_exclusion_count` is a nonnegative JavaScript-safe
integer. Process-local continuation has no schema version or compatibility
decoder.
`ExecutionSet.recording_reasons` sparsely maps only settled degraded operation
ids to the closed `ItemRecordingReason`, and `recording_issues` retains the
first bounded `TaskRecordingIssue` for each reason in observation order. Its
aggregate `recording` value is derived and degraded exactly when either
collection is nonempty. The same sparse-reason rule is applied by
`ItemOutcome` and the Python event/view validators: `record-write-failed`
requires succeeded or skipped filesystem truth, while `unrecorded-mutation`
and `recording-prerequisite-failed` require failed truth. A clean recording axis
has neither a recording reason nor detail; a degraded axis requires one of
those outcome-compatible reasons.

Every successful selected COPY/UPDATE/MOVE_UPDATE has exactly one
`PublishedCopyEvidence`: its copy-stream attestation plus either a complete
`RecordedCopyIdentity` returned by the same ledger transaction or no identity
only when that operation carries `record-write-failed`. Recorded
scope/path/location values are validated against the execution run and reviewed
target; partial, borrowed, or invented identity is unrepresentable.

`core/integrity.py` owns `PostCopyCandidate` and its mutable
`PostCopySelection`. Candidates copy verifier-facing values from published
evidence without embedding the execution type or requiring a ledger row.
Completion ids and processed bytes are validated continuation state. Both
linked and standalone selections derive retained construction-admitted
membership from their fixed tuple during linear setup. Completion refuses a
replay through its completion state before admitting an id through that
membership, without enumerating the admitted tuple per completion. The public
read-only membership view lets verifier progress admit selected outcomes without
rebuilding or traversing the selected population per outcome; it may share or
detach its representation. Broader authority revalidation still walks detached
typed candidates and prior completion truth, so those guards are not claimed to
be constant work. The per-completion and progress bound is analytical and
source-derived: named-size operation counts are drift witnesses only, and
elapsed time is diagnostic. Equality and continuation behavior are unchanged.
It also owns the closed `IntegrityCandidateLimitExceeded` fact and its error,
axes, fixed limits, and user messages. This fact describes standalone-integrity
candidate custody only; workflows project it as failed work after a durable
refresh, and never substitute the review-publication limit fact.
`PostCopySelection.physical_bytes_total()` is the shared candidate-budget
projection used by both the direct verifier and workflow terminal phase; an
explicit additional admitted-byte value accounts for workflow items that could
not become readable candidates.
`VerifierContext.post_copy_items_total` and `post_copy_bytes_total` are a
paired, JavaScript-safe invocation seam for the workflow's full verify-phase
admission. They let the reporter include selected operations whose missing
publication evidence prevents construction of a readable candidate without
putting workflow-only ids into `PostCopySelection` or changing its version-5
continuation shape. Standalone verification refuses this post-copy-only seam.

`core/recording.py` now owns the immutable host, volume, location, mapping, sync
run, finish, and inventory commands used at the ledger boundary. Per-operation
sync evidence remains behind `core.execution.Recorder`, while conditional
integrity evidence remains behind `core.integrity.IntegrityRecorder`; the
database implements both without moving SQL or persistence policy into core.

## Session Contract

The transition table is defined once and consumed by the dispatcher. Every
request is either a legal transition or a typed rejection with no state change.
The transition table reserves `INTERRUPTED` as resumable. No live producer
sets it. [Desktop recovery](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)
can report an interrupted task without creating a session.
`RecoveryTask.history_family` identifies the originating desktop task for
[History navigation](HISTORY.md#related-desktop-runs). A saved task with no
recorded origin uses its own identity. This value confers no authority to resume.

`PENDING` to `PAUSED` holds a session that is waiting to run. Only the
dispatcher's Pause all takes it; pausing one pending session stays an illegal
control request. A held session is an ordinary `PAUSED` record, so there is
no held state and no stored hold field. `session_progress()` derives a
nonterminal session's `SessionProgress` from its start time: `NONE` before it
first enters `RUNNING`, so a held session that never started resumes fresh and
cancels `UNRUN`; `CONTINUATION` afterwards, so its retained checkpoint is the
continuation a resume reopens. A terminal record has no progress and the
function refuses it.

`Checkpoint` never waits. It returns normally, raises `PauseRequested`, or
raises `Canceled`. Modules normally let either exception unwind to the generic
runner. Executor alone may catch `PauseRequested` at a durable retry-backoff
checkpoint, latch it until the current operation settles, and then re-raise at
the operation boundary; `Canceled` is never latched. A pause transitions to
`PAUSED` without a terminal and releases volume custody. Resume re-enters
admission at the back of the required volumes' queue and performs fresh
observation/preflight. Cancellation produces the one `CANCELED` terminal.

The generic runner in `core/session.py` is the sole `Terminal` producer for
every workflow. Modules and workflows return typed results and emit only
nonterminal bodies. The dispatcher wraps the runner with custody acquisition
and unconditional release; it does not add a second terminal path.

Pause is a generic per-workflow-registration capability. Execution supports it
from M0 through mutable `ExecutionSet.status`; its continuation also retains a
validated aggregate byte high-water so one resumed task cannot report progress
regression. Verify and baseline add an item-status and physical-read
continuation in M1. Scan and plan refuse pause cleanly
and remain cancelable. A pause unwinds, forces recorder flush where applicable,
retains the workflow-owned continuation in process memory, releases custody,
and emits no terminal.

`Canceled` and `PauseRequested` remain payload-free. The runner consumes them
and aggregates RELIABLE item outcomes only after the downstream emitter returns
successfully; a rejected outcome never becomes terminal-result authority.
Only successfully emitted Progress can seed the runner's generic cancel/failure
fallback. Ordinary unexpected `Exception` values are likewise consumed after
typed detail is attached to the one terminal/log path. If formatting that
diagnostic itself raises an ordinary exception, the runner omits the complete
failure detail with one omission witness and still settles the original failed
outcome. `KeyboardInterrupt`,
`SystemExit`,
and other `BaseException` subclasses deliberately escape without being
normalized into a workflow result. Operation modules emit outcomes as work settles rather than holding a
private result list until return. Before `Canceled` leaves an item-processing
module, its unwind finalizer emits an outcome derived from any durable in-flight
state and `CANCELED` for every unreached selected item. The same finalizer emits
nothing for unreached work on `PauseRequested`, because that work remains
pending for resume.

When the runner consumes an ordinary failure, pause, cancellation, audit
failure, or an emitter error superseded by accumulator truth, its failure owner
projects any retained diagnostic before removing the raw exception's traceback,
cause, and context links. Nested built-in
exception groups receive the same lifecycle cleanup for every identity-distinct
member without invoking subclass lifecycle attributes. This releases runner-
owned callback frames before settlement while preserving the typed terminal
projection. An unsuperseded process-fatal exception still escapes to its caller;
custom exception attributes, slots, arguments, and notes remain caller-owned
state rather than bounded session artifacts.

`core.exception_graph.retired_failure_detail()` is the single rendered
ordinary live-exception projection into retained `FailureDetail` truth. It
renders one logical-path diagnostic, constructs the detail with the exact
exception type name or an already-classified override, and retires raw
lifecycle links and nested group members in `finally`, including when rendering
or construction fails. Control and process-fatal errors are never normalized
into terminal workflow failure. A recording boundary may first close a
secondary diagnostic without replacing their identity. Static typed outcomes
and base/wire/history reconstruction still construct `FailureDetail` directly;
an exact owner-and-scope AST drift guard accounts for those calls and rejects
simple aliases or star imports. The guard closes accidental direct-construction
drift; it is not a Python dataflow or hostile-code security proof.
Recording failures attempt the shared projection first; if diagnostic rendering
fails, their local fixed fallback retains the original type with
`recording diagnostic unavailable`, sets issue detail to null, and keeps no
raw lifecycle link.

The runner accepts a dispatcher-owned item accumulator. It snapshots prior
items into private custody and clears the externally reachable list while work
runs, then republishes detached copies before paused settlement and at every
exit. The logical accumulator is retained across pause attempts, so a resumed session
that later cancels or fails includes reliable outcomes earned before the pause.
The accumulator is an exact list and admits at most 300,000 ordered occurrences
over that complete paused/resumed lifetime. This allows one execution at the
150,000-operation hard ceiling and one linked-integrity outcome per operation. The
runner turns a nonexact, invalid-content, or already-excess accumulator into an
ordinary internal `FAILED` settlement before workflow entry; its exact failure
is respectively `TypeError` plus `item accumulator must be an exact list`,
`TypeError` plus `item accumulator must contain only ResultItem values`, or
`ValueError` plus `session result items exceed their session bound`, and no
untrusted accumulator items enter the result. During work, a separate admitted-
occurrence counter checks the next nominal item before downstream emission and
requires that the external list remain empty before and after every callback.
An emitter-side alias mutation is removed, the accepted event is retained once
within the wall, and the
runner owns `RuntimeError: session result item accumulator changed during
emission`. The first producer excess similarly becomes runner-owned
`RuntimeError: session result items exceed their session bound`. These sticky
internal failures override an intercepted return, pause, or cancellation; they
do not truncate or relabel prior admitted ran work, nor publish the excess
occurrence.
Each admitted reliable item crosses one producer-to-runner adoption boundary
into its exact frozen, slotted public base shape. The emitter, settlement,
audit finalizer, result publisher, terminal-summary builder, and returned
`RunOutcome` then share that canonical immutable item tuple and object graph;
settlement/audit use the pre-audit result header and publication/return use the
post-audit header. Ordinary mutation is rejected, while reflective
`object.__setattr__` corruption is outside the supported fault model. The runner
normalizes each Progress producer value once to an immutable base snapshot and
shares that snapshot with the emitter and fallback state. It advances fallback
authority only after the emitter accepts the snapshot. The external pause
accumulator likewise remains detached on ingress and egress and never becomes
the canonical result graph.
Before settlement, audit finalization, or result publication, the runner applies
the terminal summary's existing whole-value diagnostic rules to the full result
header too. An oversized or invalid-Unicode phase error becomes null; an invalid
failure type or message omits the whole failure detail once. Only those header
omissions advance the result's count; item omissions are added separately when
forming the summary. Bounded phases and failure details retain their identities,
and item truth, counters, recording, cancellation, and phase status are unchanged.
This bounds retained header diagnostics, not phase names/count or all workflow
and audit ownership behind them.
The registry adapter transfers a detached semantic checkpoint at initial
preparation and after every cooperative pause. The dispatcher retains that
opaque value in the live session record without interpreting or certifying it;
the adapter treats it as read-only and creates fresh invocation state on each
open, including resume.

`SessionRecord.checkpoint` is an opaque value only while a session is nonterminal.
Every terminal record requires null, and dispatcher clears the current live
reference in the same transition before publishing the terminal state. The
later result-bearing replacement remains checkpoint-free.

`StoredSessionRecord` is the canonical frozen, slotted metadata/result value.
It has no checkpoint field or live-record backreference and solely validates
metadata plus result/lifecycle agreement. Live `SessionRecord` composes that
exact value with its opaque checkpoint and adds only the nonterminal/terminal
checkpoint invariant; its named metadata/result access remains read-only.
`SessionStore` accepts and returns only the exact contained stored value, and
dispatcher passes it without a field projection while retaining the full result
by identity, including a null result during terminal audit finalization. That
composition intentionally changes generic dataclass `fields`, `replace`,
generated `repr`, and structural pattern matching; only constructor
compatibility, named read-only access, result identity, and persisted/public
behavior are stable contracts. Live
continuations never cross this metadata-store boundary; the mechanism,
retention scope, and separate M2 recovery requirement live in
[DISPATCHER.md](DISPATCHER.md#session-store).

## Event Contract

Every envelope contains a session id, gap-free per-session sequence, injected
UTC timestamp, and schema version. State, phase, item, and terminal events are
reliable; progress is a replaceable snapshot. Event details must be typed or
schema-versioned—consumers must not infer semantics by parsing user-facing
strings.

The exact operation-detail key families and operation-reason vocabulary are owned
by `core/event_v5.py`. `core/events.py` imports those named immutable sets for
construction while retaining its explicit detail projector and serializers;
`event_v5.py` retains its independent explicit wire validators. Enum-derived
sets remain local to the validator that owns each enum contract.

Emitter-side `DetailProjection` is one canonical exact base value: an exact
tuple of exact two-element tuples with unique declared ASCII string keys and
the exact primitive variant for each key. Arrays are exact tuples with exact
string members. Construction validates the full shape. At the typed ownership
transfer, an exact `DetailProjection` is the admitted immutable owned value and
is reused; raw mappings and subclasses are normalized into a new exact base
projection, so caller aliases and hidden graphs cannot rewrite retained state.
Serialization projects the admitted entries directly, making fresh lists for
tuple values. Under [DEFENSE.md](DEFENSE.md)'s rung-3 contract, NamiSync-owned
code trusts that admitted immutable base value. Reflective
`object.__setattr__` mutation and `object.__new__` construction bypass its
constructor and are unsupported rung-4 faults, so they do not trigger a fresh
copy or serialization revalidation. Diagnostic, path, array, total-leaf, and
path-leaf bounds apply before retaining a raw snapshot; invalid key/path size
refuses before encoding, and duplicate mapping items refuse before omission or
wire projection. Oversized optional diagnostics from raw mappings are still
omitted whole with their existing count, while a purportedly canonical
projection must already fit and therefore refuses instead of manufacturing an
unwitnessed omission.

History is attached at admission as the distinguished reliable audit
subscriber. Its bounded queue may apply producer backpressure only at a safe
checkpoint boundary and only until an injected generous timeout. Drain within
the timeout guarantees delivery. The observer returns `RecordingStatus` from
event admission and finalization: a contained status degradation keeps the
prefix accepting, while an exception, writer failure, or timeout breaks the
prefix and degrades the session's audit axis loudly. Other reliable subscribers
that overrun their bounded queue are ejected; the first thing they observe is a
typed `Gap(first_missed_seq)`. Late subscribers receive current state plus a
bounded tail and use sequence numbers to detect omitted history. Progress alone
is lossy/coalescible.

Terminal finalization is a two-phase handshake. The runner first drains the
audit subscriber and asks it to finalize the run from the preterminal event
stream and provisional result. One atomic latch decides ownership at the
production cutoff: a caller win makes both the Terminal and any late row
degraded, while a pump win makes the caller wait for the actual commit result.
The runner then constructs and releases the one immutable `Terminal` to
ordinary subscribers. History never needs to consume or parse that Terminal,
so no corrective second terminal or circular acknowledgement exists.

Supported typed producer paths project `StateChanged`, `PhaseChanged`,
`Progress`, nominal `ItemOutcome` and `IntegrityOutcome` values, `Gap`, and
item-free `TerminalSummary` through the sole domain-to-v5 projector,
`envelope_to_dict`. `canonical_event_bytes` measures that exact projection and
rejects a reliable envelope over 1,048,576 bytes before sequence, queue,
replay, audit, or subscriber mutation. Persisted readback separately uses
`validate_event_v5_envelope` as the exact adversarial decoder for keys, closed
primitive variants, cross-field invariants, and canonical scalar text. History
admission uses `validate_and_encode_event_v5_envelope` to apply that same exact
validation and receive the checked canonical bytes in one operation. The public
validator still returns `None` and retains Progress's exemption from reliable
canonical-byte encoding and its byte ceiling.

Supported event producers and persisted event decoding use the exact ASCII
grammar
`YYYY-MM-DDTHH:MM:SS[.ffffff]+00:00`: four-digit years 0001–9999, a real
Gregorian calendar date, hours 00–23, minutes and seconds 00–59, and either no
fraction or exactly six digits. Other offsets, `Z`, alternative ISO spellings,
rollover dates, and trailing characters refuse. Python checks the clock ranges
before constructing the datetime so `24:00:00` cannot roll to the next day.
The browser retains the same check for external session-record values; a live
event timestamp is trusted producer data rather than independently recertified.

The Python live event view reuses the canonical projected body and changes only
the surrounding sequence key from persisted `seq` to browser `sequence`; it
does not decode or certify the body again. The browser checks the exact live
wrapper, matching session, positive SafeInt sequence, v5 marker, recognized
body tag, and plain-object body before atomic batch staging. Body semantics and
timestamp grammar remain owned by the supported producer path. Exact UTF-8
byte accounting, including valid non-ASCII and supplementary characters, is a
producer-side hard wall; Progress remains exempt from that reliable ceiling.

`core/event_v5.py` also validates the exact primitive public result and session
record shapes. Public results share the terminal summary's phase, scalar,
recording-witness, cancellation, and review-limit checks, while retaining their
own flattened-error and presentation-omission representation. Validation does
not recompute an item-free headline. A generic session snapshot may lack a
result; when present, its validated result must project to the record's state.
Terminal state and `ended_at` presence must agree. Whether a snapshot qualifies
as a terminal task update is adapter policy, not another core lifecycle state.

### Progress v5 shape

Version 5 makes every Progress body an exact eleven-key object:

```text
phase, items_done, items_total, bytes_done, bytes_total, current_path,
item_id, item_type, item_attempt_id, item_bytes_done, item_bytes_total
```

`phase` is a nonempty string. Item counts are exact non-Boolean JavaScript-safe
integers; each item total is either one such integer or `None`, and done is
bounded by a known total. Byte counters are checked nonnegative signed-64
integers internally and canonical unsigned-decimal `Scalar64` strings on the
event wire; each byte total is either one such value or null, and done is
bounded by a known total.
`current_path` is a string or `None`. Item id and type are both present or both
`None`; the id is a nonempty string and the type is exactly `operation` or
`integrity`. An active item requires `items_done < items_total` when the item
total is known.

`item_attempt_id` is either `None` or exactly 32 lowercase hexadecimal
characters. It requires paired item identity. Item-byte counters require an
attempt id, are both present or both absent, use the same internal signed-64 /
external `Scalar64` contract, and are mutually bounded when present. `item_bytes_done` cannot
exceed aggregate `bytes_done`, and `item_bytes_total` cannot exceed known
aggregate `bytes_total`. An attempt id with an absent byte pair is the only
active indeterminate-byte shape; an item without an attempt has no item-byte
counters. Extra or missing keys are rejected.

[ARCHITECTURE §2.3](ARCHITECTURE.md#progress-v5-protocol) owns attempt-entry,
retry/resume, overshoot and settlement transitions, including opaque tokens
rather than persisted generation counters. The exact grammar above and below
does not define a second reporter state machine.

Scalar decoding is non-coercive: schema, sequence, and item counts require
exact SafeInt integers; byte quantities use canonical decimal Scalar64 text.
Booleans cannot impersonate numbers. Shared text decoders, the persisted v5
envelope decoder, and retained public result/record boundaries raise
`TypeError` for a wrong runtime type and
`ValueError` for malformed decimal grammar. Canonical Scalar64 overflow raises
`ScalarDomainError` (a `ValueError`), including text beyond Python's integer-
conversion limit; domain comparison precedes conversion. `item_type` names
the row-lookup namespace of the opaque id,
not the phase or module producing the event; post-copy verifier progress keyed
by an executor operation id therefore uses `operation`, even though its
reliable outcome remains an `IntegrityOutcome`. The central meanings,
transition table, authority order, and Gap/replay rules live in
`ARCHITECTURE.md` §2.3 rather than being redefined by module documents.

### Decoder version boundaries

Supported producers emit only event v5. Persisted readback requires an exact v5
envelope, while live browser delivery requires the v5 transport marker and
recognized tag; trusted internal projections are not decoded again. The
pre-release reset boundary and the event-v5-only v0.1.0 migration source mean no readable current database can
contain an older event epoch. Live and durable wrappers consume the same
admitted immutable core snapshot without treating either representation as the
other's decoder.

No supported v3/v4 decoder or positive compatibility fixture remains. Public
validator and persistence-decoder negatives, together with browser
transport-marker negatives, pin the v5 boundary; private helper names are not
test authority. Protected historical measurement and settlement artifacts
remain historical evidence, not compatibility routes.

Core event versioning is independent of bridge-envelope, workflow-checkpoint,
database, UI-state, shell, and page versions. The bridge envelope remains
versioned separately and carries the originating core event version explicitly;
workflow checkpoints are unversioned process-local typed custody. Exact
boundary versions and shapes are mapped in `BRIDGE.md`. An
unversioned browser-facing event is not supported.

Every reliable result item carries an explicit `item_type` and `phase`;
`run_session` accumulates only the nominal `ResultItem` base after successful
downstream emission, in that emission order, including prior items retained
across pause/resume. A reliable item's degraded recording axis is a one-way
floor for the aggregate terminal recording result; a later workflow return or
paused-cancel callback cannot relabel it `OK`. Structural
`hasattr(item_id/path)` guessing is forbidden.

## Path And Identity Rules

Persisted paths are root-relative with `\` as the canonical separator. Reject
empty components where Windows would reinterpret them, absolute paths, drive or
UNC qualification, `.`/`..`, alternate root syntax, embedded NUL, and any path
with an ambiguous suffix, stream/device qualifier, or unpaired surrogate, plus
any path whose resolved handle escapes its root through a reparse point.

Lexical validation and handle-based containment are separate checks: lexical
validation is pure and always available; filesystem containment belongs in
observation/preflight. Long-path conversion happens only after validation.

Absolute managed roots have two spellings with one identity contract.
`Root.path`, plans, continuations, evidence, history, and interface views carry
lexically normalized ordinary drive/UNC paths without `\\?\`; this normalization
does not follow a final junction or symlink. Native backends add the
extended-length prefix only to the operand passed to Windows I/O, no-follow
validate every lexical-root component below a trusted drive/share or reviewed
volume mount before physical resolution, and strip native spelling from
returned paths. Physical root resolution is separate observation evidence for
overlap/containment and never replaces the lexical domain identity. Executor
resolution may use a confirmed invocation-held exact root, its current
attributes, and the lexical no-follow descendant walk instead of repeating
physical root/candidate resolution; setup and overlap observations still use
physical resolution. The inverse conversion accepts only drive and complete
UNC filesystem namespaces that round-trip to a stable ordinary spelling.
Device/NT namespaces, malformed
extended UNC anchors, trailing-dot/space or reserved DOS components, and other
ordinary-ambiguous absolute names are refused rather than normalized onto
another tree. Native conversion validates an ordinary absolute input before
normalization and reuses that lexical validation only when `abspath` returns
the identical spelling. Changed results and relative inputs retain absolute
output validation; resolved filesystem evidence is validated separately.
Absolute spelling validation may admit whole-string UTF-16 text once before
checking components. A failed whole-text proof falls back to the original
component validation order and messages; it does not itself refuse the path.
Component checks share the relative-path rules, and reserved-name lookup may
skip basename lengths absent from the length-preserving uppercase device set.
Reserved DOS aliases include `CONIN$`, `CONOUT$`, and the
superscript-one/two/three `COM`/`LPT` forms as well as the ordinary numbered
devices. Native
`OSError` filename fields are rendered back into logical spelling before
entering warnings, durable detail, or user-facing diagnostics.

`RootAuthority` is ephemeral reviewed context: a logical root plus an optional
reviewed native anchor and `VolumeId`. `admit_root_chain()` observes the current
anchor through its supplied/native probe and no-follow checks each root
component below it without observing volume identity; it returns the admitted
anchor. `admit_root()` performs that chain admission once. Its default Windows
path queries volume information directly at the admitted anchor through
`observe_native_volume_at_anchor()`, without a second anchor discovery. An
injected volume probe still receives the logical root and must return matching
anchor evidence before its identity is accepted. For the default Windows path,
that comparison checks the admitted anchor echoed by the volume observation; it
is not an independent freshness check. Native function bindings are reused;
filesystem observations are not cached. Non-Windows probe branches are
development/test fallbacks only, not production mount-boundary authority.

`hold_root()` supplies an invocation-local `RootHold` opened with directory
access and no delete sharing. Entering does not admit or confirm the root.
Consumers perform their existing full admission inside the context, then call
`RootHold.confirm()` before suppressing repeated root probes. Confirmation
queries the held handle's normalized DOS final path once, with
`GetFinalPathNameByHandleW` flags zero. After removing extended-path spelling,
only the drive letter may differ in case; every other character must match the
logical root exactly. Other case, short-name, mount or junction aliases select
fallback. Failed, incomplete or invalid final-path results and mismatches close
the hold and return false, selecting fresh per-access admission. UNC, mapped
network and unholdable roots also use that fallback. There is no second handle
or identity comparison, and no stored-identity or filesystem-support change.
The live scope remembers successful confirmation; repeated confirmation adds
no native calls. Before each access that reuses admitted facts, consumers call
`RootHold.require_ordinary()`. It freshly reads current `FileBasicInfo`
attributes through the same held handle, with no pathname probe, final-path
repeat, comparison handle or identity query. Reparse and placeholder state is
refused with the existing typed root issues; unavailable attributes never grant
access or silently select fallback. Read/write sharing permits in-place reparse
metadata changes even while deletion is blocked. This guard restores the
point-of-use observation within DEFENSE's existing quiescent-root assumption;
it does not make the observation-to-use interval atomic.
Read-only `fallback_reason` records the observed fallback
class without extra discovery calls. Case-only disagreement, a different drive,
and a possible short-name component receive explanatory classifications;
ambiguous same-drive alias disagreement remains a namespace mismatch. These
classifications do not authorize access: case folding and short-name patterns
are used only to explain a refused match. Context exit
closes the remaining hold, including admission failure, pause, cancellation and
return. A confirmation attempt after closure returns false. Descendant checks
remain required. The hold is never stored in shared adapters, plans,
continuations or persistence. Consumer integration is recorded in the archived
[M1 register](obsolete/M1_REGISTER.md#root-admission-optimization--2026-09-28).

`rel_path_key` follows Windows/NTFS one-codepoint case mapping, not
`str.casefold()` and not Python `upper()`. Folding uses the static table in
`namisync/core/_ntfs_upcase.py`: the 973 Basic Multilingual Plane code points
whose `RtlUpcaseUnicodeChar` result differs from themselves, generated on
Windows 11, where that function agreed with `LCMapStringEx`,
`CompareStringOrdinal` and a live NTFS volume. Every other code point,
supplementary ones included, folds to itself, and ASCII takes `str.upper()`,
which the table equals there. The table keeps NTFS-distinct names apart, such
as `Straße.txt` and `strasse.txt`, `ı` and `I`, `µ` and `μ`, `ς` and `σ`, and
`𐐨` and `𐐀`, and merges what NTFS merges, such as `ᾳ` and `ᾼ`. Its keys do
not depend on the Python interpreter. Tests pin its digest and, on Windows,
run a drift guard (not acceptance): it compares the table with the running
system's ntdll `RtlUpcaseUnicodeChar`, not with any volume's `$UpCase` table,
and fails closed pending adjudication as a path-key format change. NTFS volumes
formatted by older Windows, and exFAT, ReFS or SMB targets, may fold slightly
differently; that such a difference fails closed as a refusal is inferred, not
tested.
Raw paths enter through `normalize_relative_path()`, which validates and then
folds. Code that has just received the canonical return from
`validate_relative_path()` may call `fold_validated_path()` exactly once; that
helper performs no validation and is not an alternate raw-input entry point.
`fold_path_text()` applies the same fold to text that is not a path, such as a
`FilterSet` pattern. Reserved device names are matched on the folded basename;
because the table maps no non-ASCII code point onto ASCII, only ASCII case
variants spell a device, and `CONıN$` is an ordinary name, as on Windows.

Unicode normalization is deliberately not part of path identity: NFC and NFD
spellings remain distinct stored paths. Planner may identify a unique
same-parent canonical-equivalence pair for review, but no core path helper
rewrites either spelling.

Relative hierarchy uses `relative_path_depth()`, `relative_path_parent()`, and
strict `is_relative_path_descendant()`. They operate on relative Windows path
segments and remain distinct from `is_path_below()`, which checks resolved
absolute-root containment. `relative_key_ancestors()` yields an
already-normalized key's proper ancestor keys, nearest first, without
validating it again. Folding maps each code point to exactly one code point
and only `\` to `\`, so each key prefix that ends before a separator is its
ancestor's key: a directory's key is among a path's ancestor keys exactly when
`is_relative_path_descendant()` holds.

Filesystem enumeration may observe names outside this lexical contract. Those
names never enter `FileRecord`, `DirRecord`, `UnsupportedRecord`, or operation
paths: the scanner retains an escaped typed warning at the nearest valid parent
and marks the scan incomplete. The three records hold exactly the spelling
`validate_relative_path` returns and refuse any other, such as one with `/`;
the root directory record `""` stays valid. `PlanOperation` and `MappingPair`
keep their own path admission. `ScanWarning` retains its code and valid parent
path even if optional detail contains malformed Unicode: construction omits
that whole detail to the existing empty-string representation. Valid detail is
kept complete through 1,024 UTF-8 bytes; a larger complete value is omitted
rather than truncated, and nontext detail is a type error. `ScanScope` admits
at most 150,000 combined raw selected-path and subtree-root entries before it
constructs canonical dictionaries, sets, or sorted tuples; duplicate and
covered paths retain their established canonicalization after that admission.

Canonical plan/ledger hashes and history JSON use strict UTF-8. Boundary and
domain text must contain Unicode scalar values; even an explicit high/low
surrogate pair in a Python string is refused rather than silently rewritten.
Valid supplementary characters and literal backslash text keep their
established bytes.
Bounded optional item diagnostics still omit invalid Unicode and count the
omission before history serialization. These optional-detail policies do not
relax required identity text or malformed-filename refusal.

`VolumeId(serial, fs_type)` is the stable key. Label and other mutable mount
facts live in `VolumeEvidence`: relabeling is only noted, a matching serial with
a changed filesystem type requires explicit rebind, and two mounted volumes
with one key require explicit user choice. File identity is nullable and never
fabricated on filesystems that cannot supply stable identity. Native volume
serial, filesystem, and label text admit at most 260 UTF-16 units; device paths
admit at most 32,767. Capability filesystem text uses the same 260-unit bound,
its Boolean fields require exact Booleans, its optional seek-penalty field is
an exact Boolean or null, and its maximum path is a positive safe integer no
larger than 32,767. Constructors and named projections freshly revalidate the
same fields.

`FileIdentity.file_index` spans the complete unsigned 128-bit Windows domain.
The core-owned adapter canonicalizes either CPython's witnessed NTFS/ReFS
`st_ino` or the complete handle-bound `FILE_ID_128` from
`GetFileInformationByHandleEx(FileIdInfo)`; native components holding a final
handle use the latter. Persistence and codecs use canonical unsigned-decimal
`FileIndex128` text, never JSON/SQLite arithmetic or legacy high/low 64-bit
projection. Its text decoder uses the same type/grammar error split and raises
`ValueError` for overflow. The native byte decoder accepts bytes, bytearray, or
memoryview, normalizes to bytes before requiring exactly 16, and constructs an
unsigned little-endian integer; its domain is guaranteed without an assertion
and is identical under optimized Python. Other runtime types raise `TypeError`;
wrong byte length raises `ValueError`. Identity equality always includes the
normalized volume serial. The Windows adapter deliberately takes the volume
serial's low 32 bits and formats eight uppercase hexadecimal digits, matching
the `GetVolumeInformationW` volume key. This normalization does not truncate
the separate 128-bit file index.

## Canonical Hash Projections

`core.models` explicitly projects shared filesystem evidence, `core.planning`
projects plans, operations, assignments, and policy inputs, and `db.recorder`
projects its commands and observation/evidence inputs. Each owner names every
included field; there is no generic dataclass descent or type registry. The
shared `canonical_json_bytes()` formatter accepts only a closed JSON tree:
exact string-keyed dictionaries, lists, null, exact strings/Booleans/integers,
and finite floats. Unknown objects, unprojected dataclasses, non-string keys,
nonfinite numbers, and surrogate code units fail instead of acquiring a guessed
wire form. Owners
explicitly encode enums, byte digests, timestamps, and collection ordering.

Every non-null `FileIdentity.file_index` in these projections is canonical
quoted `FileIndex128` text; other integer fields keep their established numeric
representation. The former Python JSON integers retained all 128 bits, so this
corrects a representation inconsistency and latent cross-runtime portability
risk, not demonstrated Python precision loss. Frozen pre-cutover bytes pin the
unchanged valid-Unicode identityless projections, policy name/version semantics, operation
ids, selection digests, and valid-Unicode string encoding. The frozen malformed-
text vectors remain historical evidence, not accepted current input. Their JSON
bytes distinguish a surrogate escape from literal backslash text; the former
raw-encoding collision claim was not a collision in these JSON hashes.

Stored hashes are identified by the format versions below, which each database
records. Process-local workflow custody is unversioned. Database admission and
the explicit reset boundary remain owned by [DATABASE.md](DATABASE.md).

## Format Versions

`namisync/core/formats.py` owns one integer version constant for each shared
format a database persists, and `FORMAT_VERSIONS` maps each metadata name to its
current version; the constants are the source of the numbers. The module
docstring states each format's scope and owning symbols; the seven are:

| Name | Format |
| --- | --- |
| `event` | Canonical event envelope bytes, detail-key vocabulary and bounds (`events.py`, `event_v5.py`); derived from the event schema version |
| `evidence` | Content evidence as persisted: digest algorithm name, raw digest bytes, `Provenance` text, attested stat leaves, ledger inventory evidence vocabulary (`evidence.py`, `models.py`, `integrity.py`) |
| `recording` | Recording truth: `RecordingStatus` and reason text, item and task recording facts with their omission rule, recorder command vocabulary (`evidence.py`, `execution.py`, `events.py`, `models.py`, `recording.py`, `scalars.py`) |
| `preimage` | `canonical_json_bytes` and the core projections behind plan fingerprints, operation ids, policy fingerprints and selection digests (`planning.py`, `models.py`) |
| `identity` | `FileIndex128` text, `FILE_ID_128` byte decoding and volume serial text (`scalars.py`, `file_identity.py`) |
| `numeric` | Canonical decimal scalar text and the safe-integer and signed-64 bounds (`scalars.py`) |
| `path-key` | Canonical relative paths and `rel_path_key` folding (`pathing.py`, `_ntfs_upcase.py`); version 2 folds with the NTFS table, version 1 folded with Python `upper()` |

`tests/core/test_format_vectors.py` holds literal known-answer bytes, text or
digests per `(name, version)`. An encoding that changes without a new constant
fails its vector, and a constant, new or bumped, without vectors fails the
coverage check. The vectors pin persisted vocabularies exactly: adding a member
to a persisted enum, removing an event detail key or lowering a stored-event
bound fails a test and is decided as a format change. Changing a format takes
one change containing the new constant value, vectors for the new version, and a
database migration or an invalidating step, so no stored value is read under a
format it was not written in. Vectors of superseded versions stay in the table
as a record and are not executed. Projections and hashes built in `db`
(recorder payload hashes, history receipt hashes, UTC timestamp text) are not
core formats; `db` owns their versions.

`evidence` version 3 adds `Provenance.ADOPTED`. It binds a reviewed
expected digest to the recipient's own observation. The evidence time
remains the time the digest was observed. The recipient remains unverified
until an independent check succeeds. [Checksum adoption](DATABASE.md#checksum-adoption)
owns the conditional write and [migration](DATABASE.md#migration) preserves
older values.

`path-key` version 2 (M2-A9d) changed only keys of names with non-ASCII code
points. The unreleased ledger v5 took it in place: its v0.1.0 import rekeys
stored rows
([DATABASE](DATABASE.md#migration)), and a development ledger v5 stamped
version 1 is refused and needs a reset.

## Time And Evidence

All domain timestamps come from one injected `Clock`, are timezone-aware UTC,
and are normalized once before persistence or event emission. Presentation
converts to local time.

`StreamingHasher` and `HasherFactory` define the parameterless,
standard-library-only dependency boundary shared by both content producers.
Core never imports the concrete implementation; workflow composition supplies
the exact same `xxhash.xxh3_128` constructor to executor and verifier. Core
evidence also owns the shared construction, update, and finalization lifecycle:
it validates the structural protocol, wraps ordinary collaborator exceptions
in the existing `HasherContractError` vocabulary, lets `BaseException`
control flow escape, and validates the raw digest only after `digest()` returns.

`FileIdentity`, `MetadataSnapshot`, and `FileStat` validate their scalar and
exact-type contracts when first constructed. An exact-base `FileStat` is an
immutable graph, so later stat adoption checks its exact outer and nested types
and may reuse it; stat fact projection reads its eight scalar facts directly.
Consumers depend on those admitted values rather than fresh object identity.

`ContentEvidence` and `CopyDigest` accept only raw 16-byte `xxh3_128` content
digests. Mixed algorithms are invalid, hasher collaborator failures raise the
typed core `HasherContractError`, and `Attestation` requires content size to
equal its exact subject `FileStat` size. For copy and update, the subject is the
published target re-statted after publication; the source's post-read stat is
separate drift-guard evidence. No consumer may treat copy-stream evidence as
readback verification. SHA-256 remains intentionally limited to plan,
selection, custody, history, settings, and idempotency identity hashes.

`OperationResult.status` reports filesystem truth only. Ledger persistence and
history persistence are independent `recording` and `audit`
`RecordingStatus.OK|DEGRADED` axes; no axis rewrites another. Typed
`Disposition.RAN|UNRUN` distinguishes a canceled discarded queue entry and a
refusal from sessions that actually began domain work without parsing strings
or inferring from an empty result-item list. The session runner derives the
terminal `recording` axis from the result's witnesses alone (its recording
issues and degraded items), so a result that claims `DEGRADED` with no witness
settles as `OK`. No current path produces one; closing this in core is a
separate scope decision (user decision, 2026-11-28;
[BUG-0327](BUGS.md#bug-0327)). `OperationResult.bytes_done` is
the terminal attempted-work high-water for the workflow's primary byte domain,
not a durable-content counter; its matching total is that domain's final work
budget. `PhaseResult` applies the same meaning within one entered phase. A
failed pre-publication copy may therefore report bytes that existed only in an
owned temporary file before rollback. Durable publication remains owned by
reliable successful outcomes, executor publication evidence, and ledger state.
`OperationResult.items` accepts only nominal `ResultItem` instances and
preserves the one heterogeneous event order; operation and integrity consumers
use explicit tags rather than parallel domain lists. Compound results add one
`PhaseResult` per entered phase with phase-local counters that are never
summed; the top-level sync byte pair projects execute rather than execute plus
verify. Cancellation is a separate fact:
verify cancellation may retain filesystem `COMPLETED` or `FAILED`, while
`result_terminal_state()` is the sole projection to dispatcher lifecycle
`CANCELED`. These combinations require `Disposition.RAN`, matching execute
truth, and a canceled verify phase; execute cancellation cannot claim a
completed execute phase. One shared validator enforces those rules for
`OperationResult`, `TerminalSummary`, and persisted v5 decoding; the browser
public result and session-record validators enforce the same rules. Live
Terminal event bodies remain trusted producer projections. Ordinary phase-free
cancellation may be ran or unrun. Phase order and an exactly-two-phase shape
are not additional cancellation requirements.

## Expectations Of Other Modules

- Modules consume core types without mutating frozen values or extending enums
  locally.
- Workflows pass typed outputs between modules and own coordination.
- Dispatcher alone enforces transitions and custody; it remains domain-blind.
- The recorder receives complete evidence units. [Database connection rules](DATABASE.md#connection-rules)
  define the other permitted ledger transactions.
- Interfaces render reason codes but never branch on free-form detail text.
- Every long loop calls the single checkpoint at documented safe boundaries.

## Provisioning For Latent Features

Declare expensive-to-retrofit shapes now: `DEFERRED`, `BLOCKED`, schema-versioned events,
nullable file identity/hardlink group, policy protocols,
opaque typed workflow checkpoints, and attestation provenance. A latent protocol is
declared shape-only and has no implementation until its first consumer; this
provisions the seam without speculative runtime behavior.

ADS is deliberately lighter than a cross-module protocol: `supports_ads` and
the semantic-settings `preserve_ads` flag (with no dedicated CLI/UI control)
reserve the decision, while scan records,
plans, schemas, and M0 acceptance tests contain no stream manifest. When the
feature is implemented, enumeration and validation belong to executor-time copy
logic; no scanner role or inventory representation is added.

## PoC Hardening

- Central path normalization prevents the PoC `casefold()` identity merge.
- Runtime guards raise typed exceptions rather than `assert`, which disappeared
  under `python -O`.
- One clock prevents cross-database host/timestamp drift and lexical retention
  ordering errors.
- One event/result vocabulary prevents verifier, history, CLI, and GUI from
  disagreeing about partial failure, refusal, and integrity state.
- One exact temp-name parser supplies scanner ignore, preflight capacity, and
  executor recovery with the same ownership grammar, preventing generic
  `.synctmp-` matches from excluding, counting, or deleting user data.
