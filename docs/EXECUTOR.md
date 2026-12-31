# Executor Module

Status: the native executor covers every reviewed operation kind on local
Windows filesystems. Normal copies use one bounded
reader/hasher/writer pipeline at a time, fixed adaptive chunks, XXH3-128
evidence, measured conditional preallocation, and one native owned-temp handle
through writing, finalization, publication and the successful published
observation. Successful byte-producing operations now publish exact
continuation evidence for optional in-session readback. External writers remain
outside NamiSync's volume-lock contract; the residual races are documented
below rather than presented as closed.

## Recording Settlement (Event v5 Active)

Exact internal result/event shapes are source-owned through the [core locator](ARCHITECTURE.md#31-contract-authority-and-source-locator).
Executor attributes recording degradation
internally by scope. `_record()` returns a typed observation; settled operations
retain only their own `ItemRecordingReason`, while final-flush and
post-settlement restoration divergence retain ordered task issues. The
`ExecutionSet.recording` aggregate is derived from those sparse item reasons
and task issues, so one recorder failure cannot label another operation
degraded or convert filesystem success into filesystem failure.

The typed cause is established before best-effort logical diagnostic rendering.
If an ordinary exception interrupts `str(error)` or logical-path rendering, the
optional recording detail is `None`; renderer failure cannot replace the
recorder cause or change filesystem settlement. Prerequisite attribution is
already retained in the journal before rendering begins. Successfully rendered
text still passes through the existing complete-detail bound and omission
accounting; no diagnostic truncation or alternate recording authority is added.

A valid reliable item outcome is constructed and its complete typed settlement
is retained in the operation journal before the event sink is called. Only sink
acceptance moves status, publication evidence, and recording reason into
continuation state. A one-shot rejection is retried from that exact retained
settlement, including any committed recorder receipt; persistent rejection
leaves both journal retirement and continuation settlement pending. Publication
and non-byte mutation reducers attach `unrecorded-mutation` centrally.
The workflow confirms each synchronous emit-to-settlement delta with constant-
time identity, cardinality, outcome, and recording checks before another
callback can run. It performs the complete execution-authority and aggregate
audit once when the executor transfers control back; immutable plan and prior-
settlement graphs are no longer rehashed around every item, progress event, or
checkpoint.
A pre-destructive flush refusal retains a typed, operation-local prerequisite
cause in the journal, independent of the exception selected for filesystem
settlement. It survives retry, cleanup substitution, and backstop error choice.
Before retaining a pending settlement, terminal composition adds
`recording-prerequisite-failed` to a failed item unless a reducer-proven
`unrecorded-mutation` already takes precedence. Filesystem outcome/reason/detail
are unchanged. Each new refused barrier replaces the diagnostic; a successful
barrier clears the prior cause. The cause alone is not a durable effect and
never turns an otherwise canceled or successful item into a failed item.

The executor retains publication evidence only for successful operations
and only in process. The [workflow queue](WORKFLOWS.md#opening-a-paused-execution)
separately saves those facts for desktop recovery. An identityless
attestation is valid only beside that same operation's
`record-write-failed` reason. The typed execution checkpoint preserves these reasons,
ordered task issues, permitted attestations, and the accepted exclusion cursor
across pause/resume, while the dispatcher clears the opaque checkpoint on every
terminal edge. None of this is ledger/history state or desktop presentation
data.

The settlement oracle remains the change gate. Typed projection must preserve
its protected scenario/row manifest, normalized filesystem and recorder
traces, baseline, and semantic hash. Structural settlement work stays blocked
until three identical runs and independent review pass. The oracle owns its
scenario manifest, [archived recording acceptance](obsolete/M1_SHELL_H2.md) owns the delivery
acceptance record, and [TESTS.md](TESTS.md) owns test-scope policy; none is
duplicated here.

The active immutable tool-local projection pins four filesystem/recording
combinations and three ordering cases. Production retains the corresponding
internal attribution and projects it through exact event-v5 item fields and the
item-free terminal summary without changing the retained oracle trace.
Unreachable legacy decoder source and positive fixtures are absent; the
oracle's historical trace adapters remain unchanged.

## Purpose

The executor is the only module that applies a reviewed `ExecutionSet` to
managed user data. It implements plan operations exactly, enforces final guards,
publishes content atomically where the platform permits, emits progress/item
events, and records successful evidence through `Recorder` only after the
filesystem result exists.

It does not scan, plan, choose conflict resolutions, infer new destinations,
write SQL, own volume locks, prompt a human, or treat a policy callback as an
alternate execution engine.

## Component Package

Keep effects typed and operation-local: publication, metadata and non-byte
mutations are orthogonal journal entries reduced centrally. Do not reintroduce
parallel ad-hoc state dictionaries or sibling-specific settlement branches.
Structural settlement changes require the [Settlement Stability Gate](#settlement-stability-gate)
and its independent review before implementation. Retain the oracle and baseline
under `tools/`, including during verifier work or test consolidation; they are
protected evidence under [DEFENSE.md](DEFENSE.md), not disposable build artifacts.

`namisync.modules.executor` is a stable public facade over three ownership
files. `runtime.py` owns operation dispatch and policy, final-touch guards,
retries, continuations, cancellation, recording, settlement, progress, and
outcomes. `native.py` owns Windows filesystem primitives, metadata, handles,
publication, trash, and root-authority adaptation. `pipeline.py` owns the
bounded one-file read/hash/write flow, queues, backpressure, teardown, metrics,
and `CopyDigest` production.

Runtime may import both leaves. Native and pipeline are mutually independent,
never import runtime, and do not import sibling domain components. Code outside
the executor imports this package facade; tests that patch an internal detail
patch the file that owns it. Tests under `tests/executor/` separate native,
pipeline and ACL contracts from runtime behavior families: root authority,
progress, nonbyte operations, capacity policy, composite/nonbyte settlement
and effect-journal/reducer behavior. Shared setup belongs in that department's
underscore-prefixed support modules; the split does not change the public
facade or the owner of internal patch points.

## Entry Contract

```python
execute(xset, ctx, recorder, policies, fs, *, root_diagnostics=None) -> OperationResult
```

The caller holds deterministic physical-volume custody and validates the exact
core `Commitment` defined in [execution.py](../namisync/core/execution.py). Execution admission
cannot resupply or reinterpret frozen setup choices. Workflow alone performs a
fresh observe → preflight → execute sequence
on every start/resume; executor imports no preflight sibling. A refusal permits
no temp cleanup or other mutation. After a successful verdict, workflow passes
preflight's touched-target-parent scope to the executor filesystem for one exact
prior-run temp sweep, then processes dependency-ready operations in plan order.
A [confirmed empty drive](SCANNER.md#walking-rules) has no temps to remove.
A sweep failure stops before any planned operation is admitted.

The core generic session runner emits the single terminal event. Executor emits
phase, progress, and item outcomes only, returns one complete
`OperationResult`, and never emits the terminal projection. Event-v5 detail,
scalar, omission, and envelope rules are centralized in
[BRIDGE.md](BRIDGE.md). `Canceled`/`PauseRequested` unwind to the runner
after executor's own safe operation-boundary cleanup.

Each call owns one root invocation record. Native adapters acquire directory
holds before the first checkpoint, then fully admit each used root at its existing
reviewed guard. Only successful admission followed by strict held-handle final-path
confirmation enables reuse. Invalid reviewed authority is reported at that guard;
blocked or unused roots acquire no admission. Runtime guards still dispatch through
the supplied filesystem, including overrides. Adapters without native activation
retain their existing behavior. The tracing adapter explicitly forwards activation
without adding a filesystem effect to its protected trace.

On Windows, reviewed volume observation uses the anchor just admitted at that
guard, so the shared anchor comparison checks echoed evidence rather than a second
freshness observation. Native volume serial and filesystem mismatches remain
admission errors.

Confirmed holds replace repeated root-prefix admission until
the call finishes all settlement and cleanup. Each reuse first reads current
attributes from that same held handle and refuses reparse or placeholder state.
Within the active native invocation, root revalidation reuses exact admitted
root and reviewed-anchor spellings without repeating their lexical conversion.
Reviewed volume matching and the fresh held-handle query still run. Other
spellings undergo lexical conversion and follow the existing admission policy;
unavailable holds and adapters without native ownership retain per-access
admission. This shared boundary serves byte-producing and non-byte
operations alike; it retains no per-file spelling cache or filesystem observation.
Fresh attribute validation applies to the root-revalidation shortcut, the held-root anchor for a
descendant walk, exact-root volume reuse, and stat-derived leaf volume reuse.
Query failure retains the existing
consumer error policy and cannot authorize access. Diagnostic mode reporting
does not perform an additional attribute query. A `held` diagnostic confirms
the root hold; target-resolution delegation also requires active native ownership
and the exact reviewed authority, while stat-derived leaf-volume reuse requires
a matching serial from the checked leaf snapshot.
The hold's write sharing remains
compatible with root flushes and ordinary descendant changes; DEFENSE's
quiescent-root assumption still covers the attribute-check-to-use interval.
Pause, cancellation and every error
release them; resume creates a fresh invocation. UNC, mapped network, unavailable
or mismatching final paths retain per-access admission. Descendant physical
containment for unheld roots, reparse checks, second directory
observations, leaf volume classification and per-item stat behavior remain. For
an exact confirmed native hold, `resolve` retains
lexical identity and the no-follow descendant walk but skips repeated physical
root and candidate resolution. Required-leaf checks still run. The shared hold contract is owned by
[CORE.md](CORE.md) and [DEFENSE.md](DEFENSE.md).

For a valid retained target-relative path, runtime's shared target resolver may
delegate its root revalidation to the immediately following native `resolve`.
Eligibility requires the concrete `NativeFileSystem`, native ownership and the exact reviewed authority in its
active confirmed hold. The resolver still queries current held attributes before
descending. Subclasses, non-native and unheld adapters retain runtime
revalidation before resolver dispatch; the resolver protocol does not itself
promise root admission.
Native method-identity inspection does not select a separate legacy sequence. Retained
paths are converted to root-relative spelling once; native resolution owns
descendant-spelling validation. Malformed paths may refuse before root admission;
any accurate refusal reason is sufficient. Other runtime source, paired and
trash guards retain their admission policies. COPY and MOVE_UPDATE reuse the
post-checkpoint source and destination fidelity observations from fresh
preparation for publication; retained unpublished copies take fresh source and
destination observations before retry. Prepared-temp identity and MOVE_UPDATE's
old-path checks remain at publication. UPDATE retains its live-target checks
after backup preparation and the recorder barrier. After the final source
observation, publication and MOVE/RECASE rename do not repeat source admission
because they make no further source access. Final target admission remains at
the mutating effect.

Each native leaf stat uses the single no-follow snapshot returned by its reparse
guard for kind and all metadata. An unavailable initial observation still returns
`None`; unsafe-entry, pure path-conversion and later volume/type failures retain
their refusals. This consolidates leaf observations that were not compared while
preserving root second-directory checks, containment, volume checks and
all later operation guards.

Reviewed-subject admission compares kind, existence, size, exact mtime,
available identity and managed attributes. Link count remains a fidelity fact
for MOVE/MOVE_UPDATE source and prior-target eligibility; RECASE does not use
that eligibility. Creation time and unmanaged attribute bits do not refuse
admission. The shared core planning predicate covers only metadata/link-count
facts. Full admitted stats remain available for metadata completion and
recording; post-effect and recovery version recognition compares kind, size,
mtime and available identity, ignoring attributes, creation time and link count.
Path, placeholder and reparse checks precede admission.

Native handle stats use core's filesystem-qualified identity fallback described
in [ARCHITECTURE.md](ARCHITECTURE.md): exFAT can supply absent identity after a
failed `FileIdInfo` query, while NTFS/ReFS identity-query errors still refuse
the operation. This applies to prepared-copy finalization as well as later stats.

On the Windows probe path, a valid nonnegative integer `st_dev` from that
checked snapshot selects the admitted held root's `VolumeId` when its low 32 bits
match the root's native serial. This reuse first checks current held attributes.
Mismatch, unavailable/invalid stat evidence and unheld roots
retain the fresh leaf-volume probe and its errors. Stored identity adaptation is
unchanged; the stat serial comparison does not expand filesystem support.

The existing descendant walk also checks each visited component, including the
leaf, with one no-follow reparse observation. On Windows this walk reads only
attributes with `GetFileAttributesW`, refusing every reparse-point bit without
opening the descendant for full metadata. Non-Windows paths retain `lstat`.
Root admission, its second directory observations, leaf stats and consumers of
full metadata retain their existing observations. Only a missing component ends the
walk. Permission, I/O, unsafe-entry and path-conversion failures propagate rather
than admitting an unobserved path. This applies to resolve and both owned-trash
consumers, which retain their independent directory and volume checks.

After full reviewed admission and exact local hold confirmation, a native
invocation retains the validated Windows root prefix. Descendant native paths
compose that prefix with a validated relative suffix, preserving illegal
component and complete UTF-16-length refusals without converting the full
absolute path again. The admitted root also bypasses repeated lexical
normalization. Conversion performs no filesystem query or admission; held-handle
attribute checks and descendant guards still precede access. Unheld and
fallback roots, paths outside the admitted root spelling apart from drive-letter
case, and adapters without
native activation use the full converters. Invocation exit clears the prefix
before hold release, including copied contexts.

The optional invocation collector receives one immutable diagnostic per used,
volume-bound source/target role after successful admission. Plans lacking reviewed
volume identity retain their existing chain-only, per-access policy. The collector
reports held mode or the core's
observed fallback classification; it neither authorizes access nor changes results,
events or recorder values. No mutable last-run state lives on a filesystem adapter.

## Universal Operation Rules

- Checkpoint before each operation and at operation-specific safe boundaries.
- At each operation's point of touch, revalidate its direct source/target
  preconditions against live filesystem evidence: expected identity/type/stat,
  required absence/occupancy, root containment, and directory emptiness where
  relevant. Drift fails that operation without guessing.
- Validate paths lexically and by resolved handle for unheld
  roots; an exact confirmed native hold may replace repeated physical resolution
  after current held attributes and no-follow descendant checks. Use long-path-safe APIs.
- Keep plan, continuation, recorder, diagnostic, and returned `Path` values in
  ordinary absolute drive/UNC spelling. `NativeFileSystem` introduces the
  extended-length prefix only at Windows resolution, observation, stream,
  mutation, metadata, volume, and flush calls; containment comparisons use the
  logical spelling on both sides.
- Use operation-matched conditional primitives where Windows provides them:
  `CREATE_NEW` for temps, non-replacing rename when destination absence is a
  precondition, and `RemoveDirectory` for atomic nonempty refusal. Never follow
  a reparse escape.
- Flush recorder before every operation's final destructive guards so recorder
  contention cannot sit between the last source/destination observation and
  UPDATE, DELETE, MOVE, RECASE, MOVE_UPDATE cleanup, or TRASH mutation.
  UPDATE places that wait before its final backup, prepared-temp, source, and
  live-target validation. After any such barrier, an operation touching owned
  trash revalidates the exact run-owned destination plus every existing parent
  for containment, ordinary-directory/reparse state, and target-volume identity
  before inspecting or mutating the leaf.
- Record one final typed outcome per selected operation; dependencies of a
  failed operation become explicit canceled/deferred outcomes, while independent
  operations continue. Pause leaves completed status intact and unreached work
  pending in `ExecutionSet`.
- Byte progress counts copied/updated content only.
- Policies return `Continue`, `Stop`, or bounded `Retry(after)` decisions; the
  executor retains guards, limits, checkpointing, and final outcome ownership.

An immediate stat followed by a path-based mutation is detection, not an atomic
condition: an unrelated process can replace the path between those calls even
though NamiSync's own volume lock is held. Conditional primitives close the
occupancy/emptiness cases named above. Update's backup-then-replace sequence
retains one external path-swap window between its final guard and replacing the
live name. `DEFENSE.md` makes full preservation conditional on managed-root
quiescence and classifies this post-final-guard path as EW-3; the residual must
remain visible in tests and documentation rather than becoming a false compare-
and-swap guarantee.

## Copy State Machine

1. Validate expected source and destination states.
2. Open the source through the cached `O_SEQUENTIAL` path. Select a fixed
   256 KiB chunk below 8 MiB, 1 MiB below 32 MiB, or 4 MiB thereafter, capped
   by `ExecutorPolicies.max_chunk_size`.
3. Create an exclusive exact-name temp in the final target parent and volume.
   An active Windows native invocation uses `CREATE_NEW` with data, attribute
   and delete access and read/write/delete sharing. The invocation owns the
   descriptor; the pipeline receives a content view whose close does not close
   that descriptor. The first create is attempted before any exact-name cleanup;
   only an existing temp triggers guarded removal and one create retry. Direct
   native calls outside an invocation and non-Windows adapters retain their
   existing path-based behavior.
   At or above the private 8 MiB threshold on any local device, known logical
   and physical sector geometry selects `FILE_FLAG_NO_BUFFERING` target writes.
   Remote roots, unknown geometry, or a refused direct open use buffered writes
   with an opt-in diagnostic; a later write failure fails the copy rather than
   switching modes. The same size threshold requests exactly the reviewed
   allocation without advancing logical EOF. Only explicitly
   unsupported allocation falls back; disk-full, quota, permission, and
   unknown errors fail before streaming.
4. Stream chunks through caller/reader → hasher → writer under one combined
   32 MiB payload budget and 32-item caps on both FIFOs. Buffered writes retain
   immutable byte chunks. Direct writes read into aligned reusable buffers;
   their actual allocations, including alignment slack, fit the 32 MiB pool.
   Hashing borrows a read-only view of real bytes and consumes it synchronously;
   the writer receives the same backing buffer and returns it to the pool only
   after the full write completes. The caller admits reads, checkpoints, and
   reports progress only after hash and full write complete in FIFO order.
   A buffered copy from a regular-file source whose remaining size fits one chunk
   uses a synchronous path after an EOF lookahead; growth or a short read cannot
   manufacture EOF.
   Aligned bulk input at a sector boundary reaches native writes without staging.
   Ordinary bytes and unaligned custom chunk sizes retain BinaryIO compatibility
   through sector staging; this slower compatibility path must not replace
   aligned pool writes.
   Consumers receive derived views, never the pool-owned view released at exit.
   A retained derived view can prolong backing storage, but does not export the
   pool-owned view itself or make its release raise `BufferError`.
5. Close the content writer view without flushing it. The direct writer pads
   only a trailing sector and sets exact logical EOF on its retained handle
   before metadata or publication. Reuse that handle
   before any opted-in ACL is copied, apply normalized creation/mtime/access and
   managed attributes while withholding readonly, issue exactly one
   `FlushFileBuffers` on that held handle, and retain its normalized stat.
   ACL failure fails before publish. ADS remains outside the state machine.
6. Require the digest byte count to equal the reviewed size, then re-stat the
   source. Drift fails and removes the exact current-owned temp; no attestation
   is recorded.
7. Re-check destination expected absence/state at publish and use a conditional
   atomic primitive appropriate to the planned before-state.
8. Atomically publish using the retained handle's `FileRenameInfo`, with
   replacement disabled for COPY/MOVE_UPDATE and enabled for UPDATE. Registry
   ownership moves from the temp name to the target only after the syscall
   succeeds; a refused rename leaves the original handle and temp available.
9. Compare one post-publish handle stat with the normalized temp baseline.
   Before attestation, require matching kind and size plus stable identity when
   the target profile supplies it. Repair and flush only fields publication
   changed, including name-tunneled creation time or deferred readonly;
   otherwise perform no target metadata write, target reopen, or second file
   flush. The same observed stat is reused for this binding, the size guard,
   and attestation, so the check adds no filesystem call. Close the retained
   descriptor after successful observation/repair, before parent-directory
   flushing and recording. The returned metadata must remain stable after that
   final close. Copied or inherited ACLs may deny a fresh reopen or pathname
   publication while the retained handle still has its previously granted
   access; the user-approved M1 exception permits that handle to finish.
10. Require the published target size to equal the hashed byte count before any
    operation-specific destructive completion step. MOVE_UPDATE builds the
    attestation at this point, so an attestation-construction failure cannot
    move the reviewed old path to trash. COPY and UPDATE defer attestation until
    their filesystem completion and durability work finishes.
11. Complete the operation-specific filesystem work, including UPDATE's
    hardlink-backup metadata or MOVE_UPDATE's old-to-trash rename, then open
    every affected parent directory with `GENERIC_WRITE` and
    `FILE_FLAG_BACKUP_SEMANTICS`, then attempt best-effort flushes. A refused or
    unsupported flush is a per-operation durability warning; the result claims
    durability only for what was actually flushed. Construct or reuse
    `Attestation(ContentEvidence("xxh3_128", ...), target_stat)` in the safe
    operation-specific order so target identity remains distinct from source
    identity.
12. Call recorder. A successful COPY/UPDATE/MOVE_UPDATE transaction returns the
    actual target inventory row/location/scope/path identity; idempotent replay
    returns that same tuple. A recorder failure preserves the filesystem
    outcome, leaves the published evidence rowless, and degrades
    `RecordingStatus` instead of relabeling the copy as failed.
13. Construct the reliable `ItemOutcome`, retain the complete pending typed
    settlement in the operation journal, and offer the event. Only after the
    sink accepts it, store operation status and any `PublishedCopyEvidence` in
    `ExecutionSet`, advance progress, and retire the journal entry. A one-shot
    delivery failure is retried from the retained settlement without another
    recorder call or filesystem reclassification; persistent rejection leaves
    the entry and continuation status pending while the original sink error
    remains primary. Only COPY/UPDATE/MOVE_UPDATE produce published evidence;
    failed, no-op, metadata-only, and unreached operations never do.

Temps use `<name>.synctmp-<run-id>-<op-id>` with validated fixed-format ids.
Once per successfully preflighted execution, recovery enumerates only direct
children of the same touched target parents used for capacity accounting. It
removes exact-grammar regular files whose embedded run id differs from the
current run; current-run temps remain under per-operation retry/cancel cleanup.
Recovery never recurses, enters `.synctrash`, or deletes a substring lookalike.

Copied-file descriptors belong only to the native invocation, never to the
adapter or a continuation. Successful published observation releases each file;
copied-backup publication releases its own file before returning. Exact temp
cleanup releases its descriptor before the existing guarded deletion. Accepted
operation retirement releases remaining copied files before the next serial
operation; scope exit releases every leftover on pause, cancellation or escape.
Retry and uncertain-publication classification retain their namespace probes.
Real substitution and root-swap controls use the path-finishing fallback where
their setup otherwise reads or replaces a retained copied file by pathname,
so matching decoys and same-size/same-mtime identity changes reach the original
refusal assertions. Controls before temp creation or after successful published
observation retain the native path.
Separate native controls retain the copied-file descriptor and require the
blocked pathname read/substitution plus truthful prerequisite or
published-failure settlement; they do not add a namespace observation to the
successful path.

`NativeCopyBackend` accepts keyword-only `queue_items=32` and
`poll_seconds=0.01` for focused pipeline scheduling tests. Queue capacity is a
strict non-Boolean integer from 1 through 32. Poll intervals are non-Boolean,
finite positive integers or floats; native waits saturate at `TIMEOUT_MAX` so
large finite inputs remain usable. The defaults and 32 MiB byte budget remain
unchanged. These constructor seams are not application settings.

## Update And Trash-On-Update

An update completely prepares the replacement temp before backup/publication,
then revalidates it after the recorder wait and before replacing the current
target. With trash-on-update enabled it:

1. validates/reserves `.synctrash/<run-id>/<relative-path>` on the target volume;
2. preserves the old live file there using a same-volume hardlink when
   `CapabilityProfile.supports_hardlinks`; otherwise writes a trash-local exact
   temp from one open source handle. The handle stat must match the
   admitted live-target snapshot before copying; the copied byte count and a second stat
   of that same handle must still match before metadata is finalized from the
   bound snapshot and the backup publishes atomically. Growth, truncation, or
   visible same-size drift fails as `target-drift`; a failed prepublication copy
   revalidates the owned parent chain before removing its temp;
3. flushes prior recorder evidence after backup preparation but before any
   final publication validation, then revalidates the complete owned-trash
   parent chain again;
4. captures or revalidates backup evidence and then performs the final backup,
   prepared-temp, source, and live-target guards; a hardlink defers metadata
   repair because it still shares the live inode;
5. clears readonly on the live target if Windows requires it for replacement;
6. atomically publishes the prepared temp over the live path with replacement
   enabled on the retained handle, or `os.replace` on the existing fallback;
7. applies the new file's readonly bit and remaining post-publish metadata;
8. validates and completes hardlink-backup metadata after the replacement, then
   performs the best-effort parent flushes, constructs the attestation, and
   records success.

Every operation first binds both logical roots to the full source/target
`VolumeId` and any reviewed mount anchor carried by the plan. Source and target
authority is rechecked after recorder, copy, or retry boundaries before a
source predicate can authorize work or a retained target path can be touched.
NOOP uses the same binding before recording correspondence, and trash parents
are not created until the reviewed target root is re-admitted.

Runtime derives each ephemeral `RootAuthority` directly from the fingerprinted
plan root and reviewed volume facts at the existing guard. Native injects its
process-cached Windows bindings into fresh anchor/volume probes and supplies
the legacy executor component classifier to the shared core admission walk,
then maps typed failures back to the existing `UnsafeExecutionPath` and native
error vocabulary. Chain-only admission still omits a volume probe when the
plan carries no expected `VolumeId`; no observation is cached or treated as
authorization for a later touch.
The operational root passed to a source or target guard must also lexically
equal that authority's logical root before any probe or path resolution. This
prevents a caller from validating the reviewed plan root and then touching a
different supplied root.

When changed content also carries an opted-in basename casing change, this same
required update publishes at the source-spelled basename. Metadata-equal casing
changes use the zero-byte recase operation below instead of copying content or
creating an update trash entry.

No crash point leaves the live path absent. A crash after hardlink creation but
before replacement leaves the old live inode with link count two; that is a
benign, scan-visible hardlink warning which disables move detection until the
trash link is purged. Rerun reconciliation distinguishes exact owned temp/run
backup/already-published state from unrelated user files and converges without
discarding the only known-good version.

The planner/preflight formula includes backup-copy bytes on no-hardlink targets.
A partial backup remains under exact temp grammar, is ignored by restore
planning, and remains with the trash run directory. A reviewed maintenance
purge is deferred to M2 with user-invoked session cleanup; ordinary temp recovery
still never walks `.synctrash`. Task close never implies trash purge. M1's
accepted trash-location information belongs to execution review: it may include
an exact completed count only when supported by outcome evidence, otherwise
location alone. It does not require a new trash walk or claim a complete count
of preserved update backups from ordinary trash-operation records.
Readonly ordering/recovery restores the old version's admitted metadata after
replacement so the hardlinked trash inode is not left silently degraded.
Backup metadata repair and failed readonly UPDATE/DELETE restoration use the
full pre-effect observation, including its creation time, rather than replacing
accepted incidental drift with the older reviewed values.

Backup creation never redefines the accepted live target version. UPDATE keeps
the pre-backup stat across retries, permits only its own hardlink's expected
link-count increment, and rechecks that evidence before copied-backup repair and
replacement. A swap during backup creation therefore fails as target drift
without overwriting the external bytes.

The final guard cannot make the subsequent path-based replacement conditional
on target identity. If an external process swaps the live target after backup
and guard but before replacement, that external file can be replaced without
being the version preserved in trash. NamiSync still records only the
post-publish target it actually created, so the ledger is not falsely attached
to the displaced object. `DEFENSE.md` classifies this as EW-3. Tests assert the
data consequence and settlement, never a timing-based safety claim.

## Other Operations

MOVE and RECASE keep separate prologues so their missing-evidence precedence and
RECASE path rules remain explicit. After those checks, one closed MOVE/RECASE
sequence flushes pending recorder state, revalidates roots and reviewed subjects,
applies MOVE's destination-absence guard, resolves the paths, repeats the final
root guards, and performs the non-replacing rename. It marks the mutation
committed immediately after the native rename, then flushes parent durability,
checks the renamed target version, and only then resolves the operation-specific
recorder method. No other operation uses this shared sequence.

### Recase

Flush pending recorder state, validate the reviewed source and old target, and
require the old and requested paths to share one Windows path key while
differing in exact spelling before the same-volume non-replacing rename. On
ordinary case-insensitive NTFS the destination aliases the source object and the rename
updates only its directory-entry spelling. On a case-sensitive target a
distinct occupied destination makes the primitive fail without overwrite. The
executor flushes the parent, re-stats the same file, and records the new target
spelling and correspondence only when the post-rename stat remains the same
admitted file version. The recorder checks the same version facts against the
reviewed target and records actual resulting metadata. It transfers zero bytes,
preserves file identity, makes no explicit metadata write, creates no trash entry,
and never recases parent directories.

### Move

Flush pending recorder state, then revalidate the reviewed source-tree subject,
old target, and new destination; refuse occupancy; and perform a same-volume
non-replacing atomic rename whose
primitive itself fails if the destination appeared. After best-effort
parent-directory flushes, stat the result and require it to remain the same
admitted file version before recording correspondence. The recorder checks
the same version facts against the reviewed target and records actual resulting
metadata; it does not compare exactly against source metadata within target
timestamp granularity. A vanished or drifted source subject, or a vanished or
swapped old target, yields a typed failed outcome and must not create a stale
mapping claim.

### Composite move-update

Publish the changed content at the new path first, then flush pending recorder
state and revalidate the old path plus the complete owned-trash destination
chain before trashing the old path. Every attempt, including recovery after a
committed rename, revalidates that chain before inspecting the trash leaf. An
already-completed retry needs no second pre-mutation flush. One plan
operation may have internal prepare/publish/trash stages, but only one
final outcome and ledger transition. A crash after any internal stage may leave
both old and new versions, never neither, and leaves no completed mapping claim.
Each pre-effect old-target check compares the original reviewed facts and
retains its full admitted stat as the old/trash recovery witness. Committed
trash retries and settlement compare its version facts; metadata preservation
remains a separate obligation.

### Mkdir

Create only the planned directory after revalidating the reviewed source
directory, parent containment, and expected target absence. Existing matching
directories may converge to a typed no-op; the create primitive must atomically
fail if a new entry appeared, and wrong-type entries fail. Apply source
directory attributes and restore directory timestamps only after all descendant
child operations have settled.
Every created directory has its own reviewed mkdir-with-metadata operation from
an all-directory `DirRecord`; executor never creates implicit parent paths.

### Trash

Resolve trash under the target on the same physical volume, create guarded run
parents, refuse reparse/off-volume paths, flush pending recorder state, and then
revalidate the lexical target root and every existing trash parent immediately
before the source/leaf guards and rename. Use a non-replacing rename that fails
atomically on trash collision. Never degrade to copy-delete. Record only after
the rename succeeds.

### Delete and directory cleanup

Mirror deletion remains internal/guarded. Re-stat type and identity immediately
before deletion, after flushing prior recorder evidence, and use the strongest
available handle-conditional delete.
Only a dependency-complete `directory_cleanup` delete may ignore mtime and link
count churn caused by removing its own planned children; it still requires exact
kind, size and managed attributes. A stable identity binds exactly when
the reviewed scan supplied one; absent identity is absent evidence, not a veto.
Directories must be empty at deletion time and `RemoveDirectory` enforces that
condition atomically. Never recursively delete an unplanned subtree.

### No-op

Perform no user-data mutation. Any correspondence/last-seen recording is
conditional on both sides still matching the planner facts, including identity;
otherwise record a stale/skipped outcome rather than refreshing false evidence.
Accepted live observations retain their full metadata and link counts in the
recorder payload.

## Cancellation, Pause, And Failure

Pipeline admission checks cancel/pause between reads and while every bounded
queue operation waits, so at most one further read is admitted after a
stage-observed request. Either request aborts both workers, joins them, releases
the complete byte budget, and unwinds rather than blocking. First-error storage
preserves one original worker/callback/control exception instead of leaking a
queue-shutdown artifact. Executor catches `Canceled` only long enough to replay
pending item delivery, inspect unfinished process-local durable retry
continuations before cleanup, and emit reliable
outcomes for the in-flight and unreached selection, then re-raises for runner
aggregation and the one canceled terminal. After those outcomes it forces one
inactive progress snapshot, so time throttling cannot leave a settled operation
presented as still running at the terminal boundary. The snapshot comes from
authoritative live reporter state: it includes every reliably settled item and
the current aggregate byte high-water, while clearing the five nominal item
fields and `current_path`.

Cancellation re-offers every pending settlement unchanged before classifying
unfinished effects, including deferred directory outcomes whose operation is
not the current loop item. Success, existing recording degradation, and failure
retain their original reason, detail, and recorder receipt without another
filesystem probe or recorder call. Successful delivery still precedes status,
evidence, progress, and journal retirement; the original `Canceled` then reaches
the runner. If that replay is rejected again, its external error escapes after
the existing bounded exception backstop; acceptance is never fabricated.
Cancellation during deferred finalization returns only its unprocessed tail to
the directory queue, retaining deepest-first and stable same-depth order. Ready
directories remain owned by that finalizer rather than current-item
cancellation classification. The already-offered directory's metadata and
recorder work are not repeated. Ordinary exceptions retain the existing
backstop behavior; they do not requeue unfinished directory metadata work.

A prepared-but-unpublished operation remains `CANCELED`; an unfinished operation
whose target already published is
`FAILED` with `canceled-after-publish`, structured on-disk-state detail,
degraded recording, and no success-only published evidence. The classifier
prefers the continuation's synchronous publish flag and cached post-repair stat.
Otherwise an intact matching owned temp proves the publish did not occur even
if the target changed independently; consumed temp plus a present target is the
committed-but-raised fallback. Truly unverified byte state fails with its
drift/I/O reason and does not by itself claim publication or degrade recording.
One publication observer owns the common published-target and unpublished
temp/target probes for COPY, UPDATE, and MOVE_UPDATE. Its prepublication
classification remains operation-specific: an intact COPY/MOVE_UPDATE temp
treats any live target as unexpected occupancy, while an intact UPDATE temp
compares the target with the reviewed live version; with a changed temp, only
UPDATE can prove nonpublication from that retained live version. UPDATE backup
observation still precedes these probes, and MOVE_UPDATE observes its old/trash
state only after the common result confirms the new target as published.
Cancellation still settles an independent mutation marker: exact restored
pre-state retains the byte result, while changed, ambiguous, or unreadable
readonly/non-byte state becomes `canceled-after-mutation` and degrades
recording. Combined detail preserves byte `publish_state`, `durable_state`, and
probe error fields while naming marker durability as `mutation_durable_state`.
UPDATE deletes only the staged temp and reports a backup as `retained` only when
its current version matches the continuation's creation or repaired evidence;
replacement, absence, and read failure are reported as `changed`, `absent`, or
`unverified`. Backup and MOVE_UPDATE trash paths in result detail are
target-root-relative rather than machine-specific absolute paths. Before
repaired evidence exists, an identity-weak profile cannot distinguish a
same-kind/same-size backup substitution. MOVE_UPDATE distinguishes new+old from
new+trash; neither is rolled back. Ordinary pause abandons/reclaims an in-flight
temp through exact-name recovery, preserves completed `ExecutionSet` statuses
and aggregate byte high-water, forces pause-drain recording plus one fresh
authoritative live progress snapshot, and re-raises without terminal;
dispatcher then releases custody. That snapshot retains the paused item's
identity, path, and current attempt counters while exposing the live aggregate
byte high-water and every reliable settlement, including a directory finalized
during the unwind. Deferred directory finalization cannot replace the paused
item's progress identity.
Resume queues at the back, freshly re-observes/preflights in workflow, and
continues only unreached work.
Direct `PauseRequested` and process-fatal `BaseException` unwinds attempt exact
owned-temp cleanup but preserve the original control or exception and emit no
terminal item from executor. A cleanup failure on those paths may leave the
exact-name temp for fresh-run recovery; these unwind semantics are outside the
terminal settlement reducer rather than being converted into an item result.
An ordinary `Exception` escaping a failure policy, retry/control callback,
event sink, or other collaborator is different: before propagating it, runtime
classifies every active journal effect from the original operation failure and
finalizes pending directories without replaying their filesystem or recorder
actions. A retained settlement is offered once through the exception backstop;
accepted delivery advances continuation state and retires the entry, while
persistent reliable rejection leaves both pending under the original sink
error. If acceptance precedes a later Progress failure, the backstop validates
the raw retained settlement against its journal cause and continuation
outcome/recording/evidence before cleanup and retirement. Missing or
contradictory accepted evidence is noted on the original external error and
left intact. Validation and retirement share one guarded phase; its failure
handler never retries validation. Bounded presentation diagnostics are not
reinterpreted by this check. A duplicate direct settlement request refuses
without changing already-accepted truth or retiring its evidence.

The same durable-state rule applies when a confirmed publish is followed by a
non-cancellation failure such as metadata repair exhaustion. The item remains
`FAILED` under its underlying typed reason, reports whether the target is still
the published version plus any retained UPDATE backup or MOVE_UPDATE old/trash
state, and sets `recording=DEGRADED` because no success ledger command
completed. A confirmed or unverified durable mutation never reports
`recording=OK` and never becomes verification evidence. If the durable-state
probe itself fails, publication is reported unverified and recording still
degrades instead of claiming the ledger is current.
Ordinary failure snapshots retained byte and mutation effects exactly once
before owned-temp cleanup. A cleanup failure decorates that snapshot without
probing again or replacing the underlying operation reason; when no durable or
unverified effect exists, the existing `cleanup-failed` result remains.

MOVE, RECASE, TRASH, DELETE, MKDIR, and readonly clearing in UPDATE/DELETE keep
a lightweight process-local mutation marker from immediately before their first
mutation until recording or truthful failure settlement. A synchronous return
confirms the mutation; a raised primitive or later failure uses only
failure-path stats to prove the captured pre-state unchanged or to classify
committed, ambiguous, or unreadable state. Exact unchanged state keeps the
ordinary failure and recording status. Any durable or unverified mutation is
`FAILED`, recording-degraded, and has no success evidence; cancellation uses
`canceled-after-mutation`. MKDIR retains the marker through deferred metadata;
resumed-directory restoration has its own failure probe. Case-insensitive path
stats cannot prove a failed RECASE's exact spelling, so that state degrades
conservatively. These markers and probes add no filesystem operation to
successful execution. Ordinary failure and cancellation evaluate the byte
continuation and mutation marker independently unless byte publication is
confirmed. Confirmed publication remains the authoritative failed-publish or
`canceled-after-publish` result. When byte classification is unverified,
publication diagnostics stay primary, marker durability is named
`mutation_durable_state`, and a failed byte classifier cannot short-circuit
marker settlement. A pre-publication UPDATE backup is also byte-channel state:
when it remains in owned trash, ordinary failure and cancellation retain its
path, method, and observed state as primary detail while independently naming
any readonly mutation. Confirmed publication remains authoritative and
suppresses that subordinate marker even when the retained backup is reported.

Runtime now stores those process-local facts in one private typed effect journal
entry per operation. The entry independently holds a COPY/UPDATE/MOVE_UPDATE
byte continuation, a non-byte mutation marker, the last retry error, a typed
recording-prerequisite refusal, and an optional owned temporary path. After a
fully attributed valid terminal item is constructed, the same entry also
retains its complete pending `_Settled` value until reliable acceptance permits
retirement. Without a pending settlement to replay, failure and cancellation
take one immutable effect snapshot before cleanup; owned-temp cleanup releases
the claim before deletion. A retry error,
prerequisite cause, temporary claim, or pending settlement alone is not a
durable effect and therefore does not latch pause. Runtime observers now perform
the failure-only filesystem probes
and return typed publication and mutation verdicts. One pure reducer consumes
those verdicts plus an ordinary-failure or cancellation cause; it selects
durable-effect precedence, outcome/reason vocabulary, detail composition, and
unrecorded-mutation attribution. Final recording-cause composition follows the
Recording Settlement policy above without changing those filesystem axes.
Ordinary failure, cancellation, and both immediate and deferred
MKDIR failures use that same reduction path. Confirmed publication suppresses
subordinate mutation evidence; otherwise unchanged mutation is ignored while
durable, ambiguous, and unreadable mutation classifications degrade recording.
The reducer performs no I/O, does not mutate its verdict inputs, and cannot emit
published success evidence. A compact direct policy matrix owns those reduction
axes while operation tests retain filesystem-probe and call-timing coverage.

## Settlement Stability Gate

The completed [executor simplification run](obsolete/M1_REGISTER.md#executor-simplification-and-throughput--2026-09-29)
used an explicit exception for its declared trace re-pins: each shipped in the
same atomic commit as its cause, with per-row dispositions and a restarted
three-run gate. That closed exception does not authorize future re-pins.

Settlement refactoring is blocked on an independent retained oracle, not only
on differential parity with the current implementation. Its scenario manifest
states expected terminal outcome, reason, recording disposition, durable-state
classification, recorder/flush behavior, retry/control behavior, cleanup, and
filesystem trace through public executor and core contracts. A corrected
baseline is eligible for structural work only when every scenario is
classified, none is skipped or expected to fail, three consecutive normalized
runs are byte-identical, the committed snapshot has no diff, and an adversarial
review has no unresolved settlement finding.

A newly exposed policy defect is fixed in its own commit with a persistent
regression before the baseline is regenerated; that change resets the
three-run gate. The oracle and its committed baseline remain under `tools/`
through the executor split, typed journal, reducer, verifier split, and final
test consolidation. They are intentionally not temporary delivery artifacts:
the original 58 rows retain corrected-monolith attribution through the
refactor, while the 12 later rows retain separately reviewed post-refactor
stabilization behavior. Together they form the current corrected-baseline
lineage for later regression checks.

The retained baseline is `tools/settlement/baseline.json`, currently
with oracle `format_version: 1`. The resume gate is exactly:

```powershell
.\.venv\Scripts\python.exe -m tools.settlement.audit check --repeat 3
```

For the current 30-scenario, 70-row manifest, success ends with
`settlement check passed: 30 scenarios x 3 runs`. The command is read-only: it
requires all independent policy expectations, three byte-identical normalized
captures, and exact manifest/trace parity with the clean baseline at `HEAD`.
The canonical JSON must also match the separately reviewed semantic SHA-256
pinned in the tool, so a staged, worktree-only, or unpinned committed baseline
replacement cannot satisfy the official gate. A non-default `--baseline` check
is labeled as an unpinned diagnostic and is not a resume gate. Package split,
journal, reducer, verifier-split, and immediate stabilization commits must not
edit or regenerate that baseline. Only a separately reviewed and documented
settlement-policy fix may replace it after its focused regression lands. The
replacement baseline and its semantic pin then land together in one dedicated,
reviewed baseline-replacement commit before the three-run gate is restarted.

The normalized frozen oracle trace projects the historical version-4 Progress phase, nominal item and
attempt state, attempt-local counters, and the execution continuation's byte
high-water and fixed selected-byte admission. Random attempt tokens are never
erased from the authority merely to stabilize the snapshot: each token observed
in a Progress event is replaced by a deterministic first-seen ordinal while its
phase and nominal owner are retained, and reuse under a different owner fails
the capture. A retired token may not reappear. The pause/resume row retains each
invocation's historical v4 Progress and execution byte authority rather than projecting
only the final continuation. Reporter transition tests remain the detailed
attempt-state authority; the oracle records their integrated visibility across
all settlement policies. Independent global invariants also require final
Progress `items_done` to equal the number of emitted reliable terminal item
outcomes,
require its aggregate byte fields to equal the live `ExecutionSet` authority,
and forbid terminal or exceptional-unwind activity from surviving after
settlement.

Fixture fault injection is fail-closed: every installed rule must fire its
declared number of times. The cleanup matrix includes the failed pre-retry temp
cleanup regression, requiring `cleanup-failed` settlement before retry sleep or
another control checkpoint while retaining the exact-name partial temp for
fresh-run recovery.

The retained observer rows classify restored MOVE/TRASH/DELETE subjects, a
disappeared committed MKDIR, unreadable DELETE/UPDATE probes, and changed,
missing, or unreadable targets after confirmed publication. Separate
collaborator rows prove that a committed MOVE still settles from the original
operation error if failure policy or retry sleep raises, and that a pending
MKDIR finalizes if the next checkpoint raises. Those injected `RuntimeError`s
remain externally visible; unused collaborator injections fail the fixture.

Published evidence is executor continuation state, not a second inventory
selection. It round-trips exact post-publish stat/content/provenance plus the
copy-recording result across a same-process execute pause. If status reaches
`SUCCEEDED` without evidence, the compound workflow reports a named
verification-incomplete invariant failure rather than silently omitting
readback.

Generic I/O failure carries `ExecutionReason.IO_ERROR`; sharing violations and
recognized disk-capacity failures are separately typed. Capacity classification
recognizes native disk-full codes 39/112 and disk-quota code 1295, or `ENOSPC`
only when no native code is present in the explicit or executor-semantic causal
chain. Other quota,
permission, memory, socket and unknown failures remain generic I/O, and a typed
executor reason stronger than generic I/O is preserved. The default failure
policy retries sharing violations, returns the existing `Stop` decision for
disk capacity, and continues past other item failures. Later-operation admission
stops after current-operation settlement, and those operations settle
`policy-stop` without running. This does
not alter settlement, effect or recording truth. Capacity discovered while
removing an owned temp preserves the stronger `cleanup-failed` item reason but
still stops later admission. A recorder-only item-write failure remains a
successful/skipped filesystem effect with independent recording degradation;
it does not become an executor capacity stop. Destructive-prerequisite recorder
flush failure still enters the operation policy, preserves `recorder-failed`,
and stops later work when its cause is capacity. Richer I/O categories remain M2
proposals. A retry the user starts after a terminal result is a new task with a
new plan. Existing bounded automatic retries and live pause/resume are
unchanged.

Deferred directory finalization, final recorder flush, recording finish/close,
and unwind run only after ordinary admission has ended. They keep their existing
settlement and task-recording behavior; they do not create a second capacity
stop channel.

Sharing violations use bounded retry with injected clock/backoff and checkpoints
between attempts. COPY, UPDATE, and MOVE_UPDATE install an operation-local stage
continuation once their prepared bytes or backup/publish state must survive a
retry. They revalidate the prepared/published file and owned backup/trash, resume
at publish, replace, metadata repair, or old-to-trash rename, and recognize the
exact committed state if an injected/native boundary reports failure after the
syscall took effect. No guarded retry recopies the main payload, and UPDATE's
copy-backup continuation is installed only after that backup exists. All three
byte-producing operations then use one completion path for the resumed-target
guard, target metadata/stat, size guard, operation-safe attestation/filesystem
ordering, directory durability, and recording; their tails cannot silently
drift into separate implementations. MOVE_UPDATE attests before its destructive
old-to-trash finish; COPY and UPDATE attest after their operation-specific
completion/durability boundary.

Non-byte mutation markers likewise survive a retry until the operation proves
its exact pre-state unchanged or reports the durable/ambiguous mutation. Pause
is latched while either a byte continuation or mutation marker is live, so it
cannot discard process-local settlement evidence; cancellation inspects that
evidence and composes both state channels immediately.

When a retryable failure occurs before either retained-state channel exists,
owned-temp cleanup must succeed before retry sleep or another control
checkpoint. Cleanup failure terminates that item as `cleanup-failed`; it cannot
be discarded and then reclassified as a plain cancellation while the temp
remains for exact-name recovery.

Every retry attempt that begins with an already-published continuation performs
one target stat before any remaining metadata repair, durability, attestation,
or recording. The current profiled file version must match the cached published
stat. Before that stat exists, kind/size and stable identity bind the prepared
publication when identity is available, while mtime remains repairable
metadata. A missing or identity-detectable replacement fails as `target-drift`
with no recorder call or published evidence. Normal first-pass execution
performs no extra stat. On an identity-weak profile, the pre-cache guard cannot
distinguish a same-size replacement. Even with stable identity, same-object byte
mutation that preserves the observed size/metadata is not detected; closing
either boundary requires a handle-bound publication protocol or rereading
bytes. This check is neither.

Pause observed at a retry-backoff checkpoint while either retained state is live
is latched until that operation settles, then raised at the ordinary operation
boundary. Cancellation is never latched and preempts a pending pause. If the
settling failure policy returns `Stop`, that terminal policy decision suppresses
the pause: later operations settle `policy-stop`, with pause ignored but a
cancel checkpoint before each status emission so a large sweep remains
interruptible. The production sharing policy contributes at most 350 ms of
retry sleep (50 + 100 + 200 ms). This is not a hard elapsed-time bound:
remaining latency is filesystem durability/metadata/rename and recorder I/O
over already-staged data. Custom injected policies own their own sleep budget.
Persistent failure records `sharing-violation` after the configured bound and
independent work continues. Unexpected executor exceptions are contained by the
session wrapper, release custody, and never suppress already-earned outcomes.
Their settlement backstop likewise clears and force-emits terminal progress;
an event-sink failure that prevents that emission is attached to the original
exception rather than replacing it.

## Progress

The shared version-5 field meanings, transition authority, and recovery rules
are owned centrally by `ARCHITECTURE.md` §2.3. This section records only the
executor's implementation of that protocol.

Executor `Progress` snapshots use `phase=execute` and carry aggregate content
bytes/items, the display-only current path, and `operation` item identity while
an operation is active.
The item identity is the current execution spotlight, not the set of every
operation awaiting reliable settlement. A successfully created directory
leaves that spotlight when its create step returns, while its outcome and
`items_done` increment remain deferred until descendant work and directory
metadata finalization complete. That inactive handoff keeps the directory as
the informational `current_path`, clears all item/attempt fields, and uses the
ordinary lossy throttle; a later operation may therefore replace it before a
consumer observes the inactive snapshot. Reporter activation rejects an
in-process attempt to overwrite an operation that is still active.
Non-byte operations and byte operations that have not entered the copy stream
carry no attempt id or item-byte counters. At the exact copy-backend entry, a
byte operation mints a fresh opaque 32-lowercase-hex attempt id and starts at
`0 / content_bytes`; chunk callbacks advance that attempt-local counter up to
the reviewed total. If a backend reports more stream bytes than the reviewed
total, the operation and attempt identities stay active but both item-byte
counters become null; the executor neither fabricates a larger admission nor
lets the aggregate exceed reviewed content. Reliable settlement clears the
item identity, attempt id, and item-byte counters; ordinary intermediate
settlement may retain `current_path` as display-only telemetry.
Normal completion force-emits the live totals/path and inactive item
fields after reliable settlement, independently of the ordinary time throttle.
Cancellation and an escaping-exception backstop likewise force a snapshot from
authoritative live reporter state after reliable unwind settlement. It carries
the live item totals and aggregate byte high-water while clearing
`current_path` and the five nominal item/attempt fields, so the terminal snapshot
neither fabricates unfinished activity nor contradicts work completed inside a
throttle interval.

A retry resets attempt-local bytes only if `_prepare_copy` actually re-enters
the byte pipeline. Retained publication, metadata, durability, attestation, and
recording continuations bypass that entry and do not reset. If an abandoned
attempt reported bytes, the reset snapshot is forced past the normal time
throttle. Aggregate executor bytes never regress: they hold their high-water
mark until the new attempt catches up, persist through the strict workflow
continuation, and seed the resumed reporter before any new stream begins. A
terminally failed item reports that high-water mark rather than rewinding it.
A canceled or escaping-failure unwind exposes the live item-settlement count
and aggregate byte high-water while clearing item activity and display path.
Pause force-emits the complete live reporter state without clearing the active
item, attempt id/bytes, or display path; its aggregate high-water is also
retained in the execution continuation for resume. Resumed byte-pipeline entry
mints a new attempt id and starts that attempt at zero. Retained publication,
metadata, durability, attestation, and recording continuations do not mint a
replacement attempt id because they do not re-enter the byte pipeline. Moves,
trash, mkdir, delete, and no-op contribute items but
zero transfer bytes. Emission remains throttled/coalesced outside forced
control boundaries so fast disks cannot flood UI queues.

## Copy Pipeline Diagnostics

`NativeCopyBackend` can collect a diagnostic snapshot for performance tests and
investigation without changing copy behavior:

```python
backend = NativeCopyBackend(
    hasher_factory=hasher_factory,
    collect_metrics=True,
)
digest = backend.copy(...)
metrics = backend.last_metrics
```

Collection is disabled by default. With `collect_metrics=False`, `last_metrics`
is `None` and the pipeline does not sample its diagnostic clock. Each valid copy
invocation clears the prior snapshot; when collection is enabled, cleanup
publishes one immutable `CopyPipelineMetrics` snapshot even if the started
pipeline is canceled or fails.

The snapshot contains:

- `reader_blocked_seconds`: time the coordinator waited for byte-budget
  capacity or a bounded pipeline queue to accept the next item;
- `writer_starved_seconds`: time the writer waited for an item from its input
  queue;
- `payload_high_water`: the greatest reserved payload byte count during that
  copy; and
- `reserved_bytes`: the reservation remaining after worker cleanup. A completed
  or aborted copy must return this to zero; a nonzero value is a pipeline
  accounting defect; and
- `write_mode` and `fallback_reason`: `direct` or `buffered`, with a fixed
  `remote`, `unknown_geometry`, or `open_error` reason when direct selection
  falls back before streaming.

These metrics describe pipeline backpressure, not user-facing throughput, ETA,
or durable run telemetry. They are neither emitted as progress events nor
recorded in the ledger/history, and no interface should derive transfer status
or scheduling policy from them. The 32 MiB combined payload budget and the
fixed adaptive chunk bands remain executor-private constants.

## Expectations Of Other Modules

- Core supplies operation/evidence/result types, path guards, checkpoint, and
  policy protocols.
- Planner supplies complete immutable intent and expected before/after states;
  executor never recomputes them.
- Preflight supplies fresh verdict semantics, while executor retains final
  per-operation guards.
- Dispatcher/session runner owns physical-volume custody, pause/cancel control,
  and terminal ownership.
- Workflow aggregates execution, recording, and optional verification results.
- Filesystem mutation succeeds before its record call.
- Destructive boundaries force prior recorder state durable.
- Copy digest provenance never sets `last_verified_at`.
- Recorder calls are idempotent under run/op tokens and conditional evidence.
- Recording failures are never swallowed or mislabeled as byte-copy failures.
- History observes events independently; executor never writes history.

## Latent Features

- Partial execution uses the existing selection/dependency/capacity model and
  explicit `DEFERRED`; it cannot skip closure checks.
- File-level concurrency has no current setting or protocol. It may return only
  after a workload benchmark demonstrates underutilization and the resulting
  design preserves capacity, deterministic outcome aggregation, and
  per-volume safety; no `worker_count` replacement is active.
- Restartable copy requires a versioned partial-file/digest checkpoint whose
  ownership and source snapshot are validated before reuse.
- ADS preservation is unrealized. Its accepted contract enumerates and
  validates source streams during copy without adding scanner, plan-operation,
  or database manifests.
  Requested stream loss on a capable target fails the operation; stream bytes
  remain outside capacity/progress totals and main-stream attestations.
- Throttling wraps chunk pacing without changing event semantics.
- Robocopy may supply bytes through `CopyBackend`; it never owns planning,
  trash, publish, final guards, or ledger claims.

## PoC Hardening

This contract directly covers the PoC first-failure abort, stale-plan TOCTOU,
large-copy cancellation, missing move handling, empty-directory omission,
whole-tree preflight, broad temp deletion, false byte totals, unsafe
incomplete-scan destructive execution, cross-volume trash, orphan-temp capacity loop, missing source-drift
attestation guard, and composite move-update gap.

## Current Implementation

`namisync/core/execution.py` owns `ExecutionSet`, validated run identifiers,
typed executor reasons and decisions, and the filesystem/copy/recorder
protocols. The `namisync.modules.executor` facade supplies `NativeFileSystem`,
`NativeCopyBackend`, `BoundedFailurePolicy`, `ExecutorPolicies`, and `execute`
from the owning package files described above. Pipeline consumes a required
parameterless hasher factory and delegates construction, update, finalization,
and raw-digest validation to the shared core evidence lifecycle. It has no
third-party or sibling-module import; workflow composition owns the sole
concrete `xxhash.xxh3_128` object and supplies the reviewed, freshly preflighted
set. Dispatcher/session owns custody and terminal aggregation, and the
run-bound recorder owns durable ledger interpretation.

The current suite re-proves all nine operation kinds through the active path and
pins every gate in `obsolete/M1_HASH_REFACTOR.md` §4.5: stage overlap and FIFO/byte bounds;
exact first-error teardown; growth/shrink, cancellation, pause, and callback
paths; adaptive-band wiring; allocation allowlist; exact temp grammar and
recovery isolation; one finalization handle/flush; conditional repair;
published-size guards for copy/update/move-update; copy-backup boundaries; and
the complete move-update stage-fault matrix. The factory/evidence tests also
prove copy→ledger→Windows-unbuffered verify round-trip, raw 16-byte digest
contracts, repository reconstruction, and preservation of SHA-256 identity
hashes. Workflow/dispatcher/recorder suites retain the responsibilities that
belong outside this module, including fresh preflight, custody, one terminal,
durable run-token idempotency, and independent recording/audit status.

The final production-shaped benchmark ran all five standard corpora from
`F:` NAND to separate `G:` NAND, `E:` Optane, and `J:` HDD targets. It records
operations/s, throughput, fixed finalization time, stage starvation, payload
high-water, legacy serial comparisons, and the allocation sweep in
`obsolete/M1_HASH_REFACTOR.md` §2.8. The measured 8 MiB allocation threshold and adaptive
chunk bands remain private constants, not settings.
