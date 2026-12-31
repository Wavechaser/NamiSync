# Workflows Module

## Purpose And Boundary

Workflows are plain top-to-bottom functions and the only place operation modules
meet. They translate a typed request into sequential calls, pass immutable
outputs forward, aggregate filesystem/recording/history-aware results, and
declare required resources to dispatcher. They do not implement scan/diff/copy/
hash/SQL/UI behavior and never coordinate through signals or callbacks-for-
control.

Every runtime dependency arrives through one composition-root `deps` object:
clock, scanner/change source, repositories, planner/policies,
observer/preflight, executor, verifier, recorder, and later importer. Planning
adapters may snapshot semantic defaults when constructing a request; admitted
execution does not receive or reread a settings provider.

`workflows/sync.py` contains the plain planning and execution functions.
`LocalWorkflowRuntime` is the local composition root: it injects every module,
derives immutable prior-correspondence query bounds from the current source and
target file scans, resolves that subset through a one-snapshot read-only
repository query, declares physical-volume resource keys, owns detached typed
process-local checkpoints, starts ledger recording only after commitment and
fresh preflight, and supplies the dispatcher history observer. Location
admission and remembered locations are owned by [INVENTORY](INVENTORY.md) and
[DATABASE](DATABASE.md), their application entry points by
[INTERFACES](INTERFACES.md), and desktop wire behavior by [BRIDGE](BRIDGE.md).

Installed NamiSync modules are trusted-but-fallible internal (rung 3)
participants, not adversarial security principals. Their public returns are the
workflow's named ownership-transfer points: admit a compound result once, then
share immutable base values with first-party read-only consumers; these paths do
not deep-reconstruct immutable scan, plan, observation, verdict, or execution
authority graphs. Mutable execution overlays still receive one compound audit at
each producer return and shallow prior-truth guards at reentrant (rung 2)
callback seams. Where lifecycle permits, edge reconciliation is incremental and
whole-authority checks occur once or a fixed number of times per transfer or
phase. Shallow or fixed-frequency describes graph depth and invocation
placement, not constant cost: a guard may still copy or walk retained
settlement/completion prefixes or candidate tuples. External (rung 1) inputs are
validated and bounded at ingress, while applicable populations remain
independently bounded at every applicable rung. Fresh filesystem observation,
callback ordering, and exception-graph retirement remain separate requirements.
Domain populations are limited by the constructors that own them; internal
custody does not repeat those checks or translate the graph into a parallel
primitive vocabulary. Interface adapters retain complete-request bounds at
ingress, and the dispatcher treats an admitted checkpoint as opaque. Domain text
keeps the valid-Unicode and bounded-value rules of its constructors; ledger
hashes, history persistence, and interface messages keep their own boundary
serialization, which process-local checkpoints do not share or emulate.

## Composition

### Readers and detail maps

The local runtime owns two lazy presentation readers: one ledger repository for
inventory/mapping reads and one history repository for summary/page reads.
Planning correspondence, worker-local integrity/location readers, recorders, and
database-pair admission keep their separate lifetimes. The reader lifecycle,
failure retirement, close retry, reset, and admission cost are in
[DATABASE](DATABASE.md#runtime-reader-ownership-and-admission-diagnostics).

The same runtime owns execution and inventory detail maps for terminal
interface readback. Their explicit idempotent drop operations remove exactly one
run or request. Runtime close clears both maps only after the history store and
both presentation readers have closed successfully; any dependency-close failure
leaves the maps intact for the serialized retry. The service owns the separate
session-to-detail relation and invokes a single drop only after dispatcher
retirement, so workflow code does not infer a detail lifetime from terminal
state alone.

### Physical-disk scheduling keys

`workflows/disk_scheduling.py` owns `DiskSchedulingReader`. Every production
registration supplies this factory to dispatcher. Browse uses both comparison
paths or the one Storage path.
From the current checkpoint it takes the roots the next start touches: a plan's
source and target paths, an execution's reviewed plan roots (read without
materializing the continuation), and an inventory or integrity binding's
current mount. A binding's volume may have moved since review, so the reader
finds it by the binding's `VolumeId`: it tries the selected mount and the
other recorded mounts, lists the current drive letters only when none of them
holds the volume, and observes only candidates core names as local volumes; a
volume mounted nowhere adds no keys. When the recorded mount still matches,
the search costs one volume observation and no letter listing; when it does
not, it observes every local letter, a few milliseconds on each scheduler pass
while the session waits. The matching candidate's volume name is the one its
disks are read from. Two volumes sharing one identity resolve to the first
match, which costs only speed. The letter listing comes from core disk
topology, which inventory's resolver shares; inventory keeps its own lookup
because it needs every matching mount, to find duplicate identities and
revalidate an explicit choice.
The reader gets the volume's disks through
[core disk topology](CORE.md) and answers one plain `("disk", number)` key per
disk that counts as spinning; non-spinning disks add nothing.

Within one [scheduling pass](DISPATCHER.md#admission-and-volume-scheduling)
Inventory and integrity requests with identical selected mount strings and
`VolumeId` share the first complete observation at that mount. This includes
a successful read that returns no spinning keys. A mismatch, missing volume,
fallback to another mount, unreadable extents or unknown bus or seek penalty
leaves the next request to read independently. Unknown properties still count
as spinning. Other checkpoint types resolve their paths independently.
Each pass starts fresh, including on Resume. Standalone calls to
`read_disk_scheduling_keys` also start fresh.

Roots are resolved from these paths at scheduling time, not from a volume name
captured at admission: no checkpoint has a place for one, and adding it would
change checkpoint shapes for no safety gain, since a stale key costs only
speed. Only a root on a local volume gets keys, by core's local-volume rule:
UNC, mapped network and `subst` roots, unassigned letters, a root whose volume
or extents cannot be read, and an unknown checkpoint add no keys. Reading never
refuses. Keys are never persisted, recorded or published.

Limits, each costing speed only: junction and symlink roots resolve lexically,
so a link into a spinning disk gets the link volume's keys. Whether the letter
scan for an unmounted binding wakes a spun-down disk is unknown (about 3–4 ms
per scheduler pass when every letter is scanned), since no spun-down disk was
tested. Mapped and `subst` letters were tested only through a fake.

### Node tree substrate

`build_node_tree` is a pure workflow helper over path-keyed members. It emits
deterministic preorder structure, immutable id/path indexes, direct member ids,
subtree membership, and bottom-up member counts. The empty-key root is always
addressable and the canonical path index remains one-to-one and domain-only.
The builder checks source occurrence `N+1` against its local wall before
accessing that member. Within the wall it reconstructs and validates each exact
member before duplicate classification, and it never retains the first excess
source member. It keeps one minimum display spelling for each canonical path key.
This source-row bound does not measure synthetic ancestor/index construction
or sorting cost; PRESENTATION owns focused scale verification for those behaviors.

Plan projection preserves that single path authority when several immutable
operations share one target. It retains one path/group row and emits every
operation once as a direct member, with a separate operation-id index for item
anchors. Group presentation never changes executable membership or grants
filesystem-folder action semantics.

Informational warning/notice leaves are interleaved only after the domain tree
is built. They have typed stable identities and deterministic attachment, but
never enter the canonical path index, subtree membership, selection, rollups,
or actionable scope. Node codecs remain source-owned. Ordering, projection
behavior, diagnostic omission, and population walls are owned by
[PRESENTATION.md](PRESENTATION.md) and DEFENSE. Presentation filters, move
grouping, overlays, and caches are service/interface concerns rather than
tree-builder policy.

### Review publication

`run_plan` saves one admitted `PlanArtifact` through `SyncDependencies.save_plan`
after scan, planning and review-preflight admission. That save publishes the plan:
a plan session canceled before it saves nothing, and one canceled during or after
it completes. Both full scans reach planning, and their original populations
remain charged through preflight. Before saving, keep a `PlanScan` per side
with the admitted directory and warning tuples, the recall summary and all
positive recall keys. Count files even when the plan has no operation for
them. The published artifact releases the file and unsupported records.
Directory spelling and prior move ancestry remain available to review.
Saved executions still reopen from their own committed input.

The inventory workflow
retains `InventoryDetails` after scan and recording. Its `unread` is judged on the
whole scan result, as the retained warnings omit the absence of a file that was
already recorded missing, and on whether the binding's root is that of its volume,
where Windows' own denied folders do not count
([rule](INTERFACES.md#closing-several-tasks)). It decides no effect: planning,
recording and checks go by `ScanResult.complete`. The local runtime owns
these retained values; the service's `get_plan_projection` and
`get_task_inventory_projection` compose the workflow-owned projection builders
with the admitted plan or current ledger rows and retained scan warnings.
Population refusals do not publish a partial review graph.

The desktop adapter constructs a complete review state before installing it.
It checks the current task, session, request and generation before publication;
Plan publication also checks selection/artifact identity at the service seam.
Initial Inventory publication requires exact terminal delivery and successful
session release. During Refresh or failed replacement construction, the prior
complete view remains readable under its original request identity. Successful
replacement installs the complete new generation and advances its view revision.
Projection completeness does not imply scan completeness.

Informational notices never acquire action scope or execution authority.
Execution preflight independently judges the current selected work against fresh
observations without rewriting the immutable plan. [BRIDGE.md](BRIDGE.md) and
[INTERFACES.md](INTERFACES.md) own publication/lifecycle fences and recovery;
[PRESENTATION.md](PRESENTATION.md) owns projection, omission and population rules.

The interface-facing `PlanOperationView` retains `prior_target_path` separately
from source and planned target paths. Review adapters use it as the displayed
origin for recase, move, and move-update rows, so the target-side rename is not
lost in translation. The complete semantic snapshot remains available through
primitive service read/partial-commit views. The CLI's saved settings also carry
History retention; those days never enter Setup, presets or a plan. Whatever
interface commits the source-casing choice, review and commitment bind it rather
than letting execution reinterpret filename spelling.

## Disk usage

The [Storage workflow](../namisync/workflows/storage.py) reserves its one
volume for a [scanner walk](SCANNER.md#disk-usage-walk). Check cancellation
between entries and during aggregation. Roll direct file counts, logical
bytes and [estimated allocation by name](SCANNER.md#disk-usage-walk)
backwards through parent indexes to obtain subtree bytes, file and folder
counts. Replace parents in the private queue, then publish its frozen
records as a tuple. Propagate incomplete coverage and any bytes measured
before a listing failed to ancestors. The failed folder itself has
unknown size, and its readable ancestors report partial sums. Publish only
after the final cancellation check. Runtime releases the in-memory result
on task retirement or close. This path uses no ledger, History or recents.

A drive root retains repeated bytes when known, or the [scanner's reason](SCANNER.md#disk-usage-walk)
for dropping hard-link tracking. Capacity and used space come separately
from the caller's total and free counters.
Subtract repeated bytes from the root's estimated allocation to get
scanned space. A missing input or negative result leaves it unknown.
This correction does not change any folder or focused file size.

For focused listings and the [icicle](PRESENTATION.md#storage-icicle),
`StorageSnapshot.child_range` finds both ends of the sibling group by
binary search on the parent index, excluding the root. Both searches
use the frozen queue directly, without another index.

Focusing a folder keeps the snapshot child directories and reads only
direct file rows again, without volume custody. Compare direct file counts,
both byte sums and the set of child names to indicate drift. The comparison
cannot detect all changes, including a same-size file rename. It never
rewrites the census. The cooperative three-second deadline is checked
between probes and entries. One native call may outlast the deadline.
On failure discard all live rows and keep snapshot children and totals.

Keep complete listings through 32,768 direct entries. Include retained
child directories even when they have since vanished. Above the bound,
retain every snapshot directory and the largest 4,096 files by estimated
allocation. Convert the
existing file list to a bounded heap and break size ties by folded name
then exact spelling. Unknown sizes rank last. Compute omitted counts and
bytes only after the full enumeration succeeds. If any omitted size is
unknown, the corresponding omitted total is unknown too. Track the
logical and estimated totals independently.

## Folder comparison

[Folder comparison](../namisync/workflows/comparison.py) resolves both
absolute literal folders before submission. The checkpoint carries each
folder's volume identity. Schedule both roots and reserve each distinct
volume once. Under custody, check the volume again before each full walk
and validate the returned root, volume and scope. Refuse on a lost root
or volume even if its last probe succeeded.

With recording off the walks and result stay in memory. They require no
ledger, History, recents or saved task. Use the
[planner's comparison](PLANNER.md#diffing-and-operation-rules) as a pure
predicate with the same timestamp granularity, size and managed attributes.
Keep both spellings. A missing observation beneath an unreadable directory
cannot establish absence. Mark the gap and missing observations within it
as unreadable. Compare any independently observed children. A folded-name
collision makes that key and its descendants ambiguous. Unsupported
observations also count as unreadable. A file opposite a directory is a
type conflict and retains the directory's descendants.

Preserve independent scan population limits. Count distinct merged review
rows before filtering or collapsing, excluding the synthetic view root.
On crossing 120,000 during either kind of comparison, advise that a
narrower folder avoids a refusal and continue. Refuse above 150,000
without publishing a partial view. A completed view reads only its
snapshot until a new submission. The workflow publishes one row per folded
relative path and rolls the number of differing descendants up each branch.
The counts include unreadable rows. The runtime retains the result until
the task closes, including retirement after replacement.

Share the full relative path between sides only on exact spelling.
With recording off, reuse one immutable side when every displayed
fact is identical. A Same verdict alone can still hide a difference
in timestamps or unmanaged attributes. Keep both exact values in Details.

### Recording a comparison

Record in Inventory defaults off. Submission freezes the choice. When
enabled, bind both literal roots through Inventory's candidate admission,
check database placement and capture the ledger instance. A failed folder
probe, refused binding or volume change during setup raises
`ComparisonLocationUnavailable`. Keep the separate database placement
refusal for a live database under either folder.
Under the recorder's shared claim, check
that instance before reading either location. Before either walk, probe
each known location for a 120,001st Inventory row. This advisory about
earlier records never sets the live size flag or suppresses a live warning.

Revalidate the literal path and volume before each full Inventory scan.
Use Inventory's registration and recording command for the observed
times, location paths and missing coverage. Each side commits independently
under its own scope token, even for the same location. Capture each
confirmation before readback or another cancellation point. Cancellation,
readback failure or an oversized union preserves every confirmed write.
An oversized recorded comparison fails without publishing a view.
The [History run](HISTORY.md#recorded-comparisons) is independent of
ledger success.

Reuse the same scans for the tree. Read back only each scan's file keys
before starting the next side. Check for cancellation while preparing keys,
between query batches in one read snapshot per side and while matching the
evidence. Canceling ends that read without publishing a comparison or
starting another scan. A current checksum requires a present row
in that scope, an observation and attestation matching the fresh stat
under `matches_expected_stat`, and no invalidation. A missing row or
checksum supplies no evidence. Stale evidence cannot establish agreement
or disagreement. Suppress evidence for ambiguous keys. Details retain the
status and pair verdict from the scan, including the distinction between
ordinary and adopted checksums. For a matched file pair, also keep the
two row identities, locations, scope tokens and exact recorded stats.
Reuse each side's own scan stat only after ledger readback confirms the
scope, exact path, present state and equality of every stat field.
Recording itself never hashes or adopts checksums.

### Checksum adoption

Browse uses a recorded comparison to give a matching file an expected checksum
without copying or hashing either file. Sync plans and execution stay
unchanged.

- **Scope.** Offer the whole comparison from the toolbar and a whole
  subtree from a folder's context menu. Resolve scope from the reviewed
  comparison, including collapsed and filtered-out descendants. Sorting,
  filtering and highlighting never change eligibility. Resolve a folder
  to its contiguous range in the original tree. Reject unknown nodes
  and single files. Never broaden a requested subtree to the whole tree.
- **Direction.** Work out both directions from the same comparison and offer
  the one with eligible files. If both have some, show both counts and let
  the user choose one. A copy records its checksum on the target, so after
  a Sync from A to B only B may have one. Changing direction never rescans.
- **Review.** Show direction, both paths, the eligible count and any
  disagreements. Explain that contents have not been compared and Verify
  is still needed. Only the pairs counted in the review may be adopted.
  Read both sides' current evidence by recorded row id. Check the same
  location, exact path, token and stat on each side. The latest review
  for this comparison holds the counted pairs under a one-use token.
  A pair that becomes eligible later waits for a new review. Dismissal
  releases only the pairs for that preview. Its id cannot confirm a write.
  Confirmation consumes the token before writing. Replacing or closing the
  comparison retires any remaining review.
- **Eligibility.** Both scans of the comparison must have finished. Unreadable
  and one-sided items are not eligible and do not block the rest. Require
  a matched pair of ordinary files with equal planner metadata. A pair whose
  names differ only in case is eligible, as Sync plans it as a no-op. The
  donor's evidence must match its current observation and have no
  invalidation. The recipient must lack evidence. Never replace a checksum.
  Report differing current digests as disagreements even when metadata differs.
- **Empty review.** Explain the result using only file pairs in the reviewed
  scope. If no ordinary files match by planner metadata, report that. For
  matching files, a missing or superseded scan record takes priority because
  the comparison is out of date. Otherwise distinguish checksums on neither
  side, on both sides, or on one side without a usable donor. Report mixed
  reasons when different pairs need different remedies.
- **No file access** (user, 2026-12-26). Adoption uses the recorded comparison
  even when a drive is offline. It takes no volume custody and never opens,
  stats or hashes either side. It needs no task, progress, pause or saved state.
- **Confirmation.** Under the shared maintenance claim, refuse a different
  ledger instance. In one ledger transaction check and write only reviewed
  pairs. Require the same two Inventory rows at their recorded locations
  and paths, each still present with its token and observation from this
  comparison. Integrity writes can change evidence or invalidate it without
  changing the token. Recheck eligibility, including
  unchanged valid donor evidence and a still-empty recipient. Skip changed
  pairs and report actual adopted and skipped counts. A maintenance hold
  refuses review or confirmation before any History run. A failed write
  before SQLite commit leaves no adoption and ends the run as failed.
  Once commit may have begun, a failure leaves the History run unfinished.
  Treat a lost receipt as unknown and never replay automatically.
- **Recipient evidence.** Bind the donor's digest to the recipient's own
  recorded stat and identity, even when the planner tolerates a timestamp
  difference. Leave the donor unchanged. Show `adopted` in Inventory and
  Details without retaining the original source on the row. Keep the
  checksum unverified and never advance `last_verified_at`. Account for
  the affected core and ledger formats.
- **Verification.** Baseline skips the adopted checksum. Verify checks the
  recipient against its recorded stat. Detectable size, timestamp or identity
  drift yields Modified before hashing. With stable metadata, Verify reads
  the bytes and reports a mismatch if the digest differs. Adoption makes
  no claim about either file's current contents.
- **No chaining.** An adopted checksum cannot be donated until a successful
  Verify reads the file and replaces it with ordinary evidence.
- **History.** Report an incomplete or unavailable
  [adoption summary](HISTORY.md#checksum-adoption) separately without
  undoing or repeating a committed adoption.

## Plan Session

### Plan review admission

The plan session owns one cumulative `PlanReviewAdmission` ledger. Scanner,
planner, observer, preflight, and result-adoption gates receive the counter-free
`PlanReviewProducerAdmission`; the raw-source gates, adoption, charging and
signal-token rules are in [CORE](CORE.md). Correspondence keeps its ordinary
two-argument protocol; its database query is structurally bounded by admitted
scan keys and identities, and workflow captures the fallible result under the
producer gate and copies it. It exact-adopts the planner's immutable `Plan`
once, and observer and preflight results once, after compound validation: one
plan identity is shared with review, artifact and later consumers, judgment
receives the observer's world identity, and the artifact retains the preflight
callback's verdict identity. Unsupported reflective mutation of these slotted
contracts is not treated as a supported collaborator result.

Charge the shallow slots that coexist in the full scans, plan, observed
world and verdict before reducing the scans, with the final operation and
informational rows; construction builders, indexes, selection derivation and
other temporaries are not retained owners. Each preflight cycle creates one
frozen `ExecutionReview`: plan review gives it empty status, while
execution/resume copies status only after capturing mutable execution authority.
The same review reaches observer and preflight, which receive it instead of
mutable continuation, and the one admitted world reaches preflight and the
retained verdict. A verdict that points to an equal replacement world is an
ordinary contract failure, not a review-capacity refusal. There are no
disposable plan previews, second callback-world copies, or verdict
reconstruction.

The workflow maps the first exact private plan-limit signal carrying the active
token to `REFUSED+UNRUN` without saving a plan or exposing a partial result. A
tokenless or different-run same-domain signal fails loudly, a current-run signal
with the wrong fact scope is invalid, and ordinary lookalike or cross-domain
exceptions keep their ordinary failure identity. Inventory has its own signal
type and token, under the same rules. Plan-save and inventory-details callbacks run outside signal
translation, so an exact private signal raised there retains ordinary failure
identity. Reflective extraction or mutation of private tokens remains outside
the supported fault model. These row and shallow-reference counters are
admission facts, not heap estimates or complete-runtime memory claims:
construction, presentation, serialization, native/browser copies, and
multi-session ownership remain outside this admission.

`run_plan` isolates its phase frame and retires traceback/cause/context before
any ordinary or process-fatal error escapes. Root/path adapters project their
existing logical, redacted message and raise a fresh unchained `ValueError`. An
unadmitted signal and a malformed or wrong-scope signal each become a distinct
fresh unchained `RuntimeError`, after both raw signal graphs are retired. Other
failures preserve their public type and identity without retaining
request/root/options/scan/plan/world/verdict locals.

### Plan steps

When the caller omits complete options, `create_plan_request` reads the
saved defaults once and applies any per-plan overrides before submission.
The deletion-policy override replaces only that field in the snapshot.
The runtime distinguishes a read failure from malformed settings and root
errors. The session uses the options captured in that request.

1. Lexically normalize and validate distinct non-nested roots and request
   semantics without following filesystem links. The shared core chain-only
   admission obtains the current native anchor and uses extended spelling only
   for no-follow probes of every configured-root component below it,
   returns ordinary lexical `Path` values, compares separately resolved
   physical roots for overlap, refuses reparse, device, or ordinary-ambiguous
   root names, and never persists or displays a `\\?\` prefix.
2. Resolve volume/location/mapping evidence without persisting preview-only
   configuration.
3. Scan both roots through the single structural `population_admission`
   parameter and independent raw source-population gates; validate and adopt
   each exact immutable `ScanResult` once under a separate producer gate, with
   requested root and scope checks, then share
   those identities with correspondence and the planner. Keep only the
   [review facts](#review-publication) after planning.
4. Read immutable prior correspondence through the ledger query keyed only by
   the admitted scans, and capture it exactly once before the planner. A plan
   prepared with no ledger instance (a fresh pair) reads no ledger and plans
   against empty correspondence ([DATABASE](DATABASE.md#ledger-instance-and-ids)).
5. Apply filters/policies and plan.
6. Derive the deterministic safe selection (below).
7. Observe/preflight that exact selection with explicit `plan_review=True` through
   both callbacks and their result-adoption gates. Review observes no file or
   parent subject and judges those facts from the scans; it observes roots, free
   space and trash fresh, counts orphan temps only when free space alone is
   short, and keeps the judgments that need no observation
   ([PREFLIGHT](PREFLIGHT.md#repetition-and-freshness)). Judgment also receives
   the target scan's unlisted path keys, so review refuses changes landing
   beneath them ([PREFLIGHT](PREFLIGHT.md#judgment-rules)). Execution and resume
   retain the full default observation/judgment scope.
8. Return the immutable plan/verdict with reviewed authority and typed warning/
   refusal facts intact after all disposable collaborator copies retire;
   terminate and release locks. The projection presents those facts as inert
   notices rather than flattening or dropping them.

A plan session cannot pause but stops at its `RunContext` checkpoint: inside both
scans; after the last scan, before planning; inside the planner's and adoption's
row loops ([PLANNER](PLANNER.md#cancellation)); before review observation; before
the preflight judgment; and last, immediately before `save_plan`. Nothing checks
after that point. A canceled plan session ends `CANCELED`, retains no artifact and
releases its volumes at settlement like any other terminal. Plan sessions write no
History run, canceled or not; a canceled inventory scan records its run as
canceled.

Planning and declined review create neither database. Invalid database locations
are rejected before the plan session, and an execution refusal may still create
independent audit history while leaving managed files and ledger configuration
untouched.

### Safe selection

The default is the maximal safe dependency-closed subset: additive/no-op work is
retained; directly blocked items remain in the reviewed plan as `BLOCKED`;
operations touching their source/target correspondence region or depending on an
exclusion become `DEFERRED`. If either scan is incomplete, `move`,
`move_update`, `trash`, and `delete` are withheld globally because absence and
identity correspondence are not proven, while `copy`, `update`, `mkdir`, and
guarded `noop` remain eligible. The commitment digest binds this derived
selection and fresh preflight enforces the same safety envelope if another
caller supplies a different selection.

Safety exclusions and direct user deselection stay distinct. Effective exclusion
closes downward over dependencies; reselection removes the requested operation
and its transitive dependencies from `user_deselected`, but can never clear a
safety exclusion. Execution rejects an empty or mismatched re-derived set before
observation and preflight. The service integration owns review revisions,
lower-level direct-artifact replacement discard, and the
[commit decision](INTERFACES.md#selection-and-execution-commit).
The client submits revisions and opaque ids but never
becomes selection authority. The accepted M1 desktop never replaces a published task plan in
place. Proven non-admission restores reviewing. A preflight refusal after
admission leaves selection committed. Terminal subset retry and selection
reopening are deferred, not implicit workflow recovery.

### Opening an unstarted admission

`queued.py` encodes the original inputs. For Sync these are the
bound plan, including scan completeness, explicit exclusions and the
reviewed options. Check the linked Verify choice separately because the
plan fingerprint does not cover it. On load, check membership, rederive
selection and safety exclusions and verify the fingerprint and committed
digest. Keep the committed revision. Never manufacture scans, projections,
review verdicts or a new commitment. The workflow still observes and
preflights under current custody before effects.

Integrity work keeps the bound location, mode and exact original scope.
A missing selected item cannot turn a restricted rebaseline into a
whole-location request. Restore no lease, scheduling key or active
checkpoint. Check the original audit and ledger before admitting a
held session. A Sync run already present in the ledger rules out a
never-started hold, even if History lacks a start.

### Opening a paused execution

For Sync, reuse the compressed plan from admission or a successfully
validated version 2 or 3 load. Match run ID, request and plan identity and the
reviewed exclusions. The runtime retains at most 64 MiB of compressed
payload across runs, evicts oldest first and releases entries on finish
or plan removal. This is no source of authority. A miss (including the
first save after loading version 1) streams the plan again. Encode mutable
progress and result items afresh at every pause. Read the already validated
checkpoint's immutable overlay and phase directly for saving. Materialize
and validate mutable state only for an invocation. Reopening still builds
and validates a new checkpoint from the saved input.

When opening queued or paused Sync work, validate each record before
sharing equal immutable values. The decoder shares paths, keys, stats and
single-parent dependencies within the plan. Construct and validate the
intended stat independently before reusing an equal source stat. Read and
charge dependencies in order, skipping sharing for empty tuples.
Settlements and ordered results reuse plan IDs and paths only on exact
matches, including spelling. Keep each recorded row identity and post-copy
stat as observed. The lookups last only for this decode.

A saved Sync pause needs the same unfinished ledger run and ledger
instance, including the instance first bound at recording. A pause
before the run opens can resume only in memory. A terminal, cancellation,
identity conflict or resuming mark vetoes restoration. Preserve audit gaps.
History keeps the original RUNNING event time and appends after its
committed prefix. Dispatcher and recorder start times remain distinct.

Load the committed input and bounded per-operation outcomes, publication
evidence, recording issues, byte high-water, exclusions and accepted
result items. For linked Verify, derive candidates from those publications
and restore settled reads, bytes and the execution phase. No saved path,
temporary file or live lease grants access. An interrupted copy starts
a fresh byte attempt under the [executor pause policy](EXECUTOR.md#cancellation-pause-and-failure).
After custody, check both original volumes and access to the folders.
An inaccessible or substituted drive keeps the session paused until
explicit Resume. Name the affected folder role and explain that the
original path must be accessible, including its drive letter if changed.
The normal workflow still preflights every remaining operation and
accounts for the whole run if it fails after resumption.

### Opening a paused integrity check

Desktop Verify, Baseline and Rebaseline use the same saved-pause and
resuming marks as Sync. Restore the original location, mode, restrictions,
refresh generation, [selection and progress](#selection-and-resume),
recording issues and reliable results in emission order. Each completed id
must have exactly one matching result for this mode and location within the
original scope. Ledger and History checks precede restoration. A drive
unavailable at the Resume check leaves the pause intact for an explicit retry.
Once the workflow starts, it resolves the binding and refreshes again.

### Plan again

Desktop Setup freezes complete canonical options and reviewed location bindings.
Desktop plan requests retain the exact admitted source/target `LocationBinding`
values and linked-verification choice. Preparation and artifact publication
validate these against the observed plan roots and volume identities; a
pre-scan remembered match alone cannot authorize a mismatched artifact.
Existing direct callers may omit bindings, but those legacy artifacts cannot
be used for Plan again. The task's own Setup record, not the artifact, supplies
those identities and options (M2-B9a). Explicit Plan again resolves the retained
reviewed location identities into fresh Setup, accepts only explicit current
ambiguity choices, keeps the old canonical options without rereading settings,
and creates a new task with fresh scans and default selection, requiring new
review rather than replacing the old artifact or carrying authorization. Equal
successful command replay returns before accessing the old artifact or current
native mounts.

## Execution Session

Workflow is the sole preflight owner: on every start and resume it sequences
fresh observe → preflight → scoped prior-run temp recovery → execute under
custody. Executor imports no sibling and performs only operation-local live
precondition guards. Fresh preflight observes filesystem/volume safety only; it
never compares admitted intent with newer global defaults.

1. Re-derive the authoritative execution selection from the immutable plan,
   safety exclusions, and canonical `user_deselected` set. Validate the exact
   core `Commitment` defined in [execution.py](../namisync/core/execution.py);
   execution cannot resupply a frozen Setup choice. Refuse a malformed or
   mismatched commitment before preflight. An all-skipped result refuses because
   there is nothing to execute; a selected `NOOP` remains executable work. The
   commitment also names the ledger instance its plan was made against (M2-A4);
   a start or resume against another instance is a commitment refusal with “plan
   again” guidance, and every ledger writer the run opens repeats the check
   under its claim. A plan made with no instance is held instead to the instance
   its run's first recorder opened
   ([DATABASE](DATABASE.md#ledger-instance-and-ids)). Execution also recomputes
   the checkpoint's plan fingerprint before comparing commitment, so resumed
   execution cannot hide a changed plan behind retained custody. It passes
   this invocation's `PlanFingerprintCheck` to the
   [recorder](RECORDER.md#idempotency) for the same immutable plan.
   Checkpoints do not retain the check.
2. Reacquire required physical-volume custody.
3. Consume the immutable semantic snapshot bound into the reviewed plan; never
   reread global defaults to decide admitted filesystem behavior.
4. Freshly observe/preflight filesystem and volume state under execution
   custody; refusal mutates nothing.
5. After a successful verdict, remove exact prior-run temps once from the
   observed touched-target-parent scope; cleanup failure stops before executor
   admission, so capacity credited by preflight cannot become unsafe.
6. Execute selected dependency-closed work through the pipelined XXH3-aware
   backend, record each settled operation through the run recorder, and return
   ordered `operation`/`execute` items with independent filesystem, recording,
   and audit truth.
7. When explicitly requested, run linked verification
   ([below](#linked-verification)).
8. Return one ordered operation+integrity item stream and independent execute/
   verify phase summaries. Finish the one logical ledger run exactly once; a
   pause leaves it unfinished for resume, including a checked desktop
   restart. A malformed live continuation is refused before domain work
   and finishes the already-open
   run directly by its custody-bound token; it never attempts to re-begin that
   run from the malformed carried selection.

Without requested verification, step 7 is skipped.

Human review occurs between sessions with nothing running. Commitment is the
durable preauthorization and has no time expiry, but binds exactly one plan,
dependency-closed selection, approval, and frozen linked-verification choice.
One commitment authorizes at most one execution run; pause, resume and recovery
may continue that run, and nothing creates another from the same commitment
([situations](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)). No API
plans and executes in one unreviewed breath or supplies a later
linked-verification choice.

Workflow emits excluded items after execution settles and merges them into the
terminal result without rewriting successful filesystem status. Blocked intent
never writes the main ledger; selected no-ops still execute their live guard and
refresh source/target correspondence. Direct user deselections emit `SKIPPED`
with reason `user-deselected`; dependency fallout stays `DEFERRED`, so retained
history can reconstruct the same classification without guessing.

The history observer's admission takes the ledger's shared maintenance claim,
reads the ledger instance it stamps on the History run under that claim (a
request that names its location id's ledger is stamped with that one), then
opens the observer (History's claim); the ledger's claim is released when the
observer closes, so no maintenance replaces the ledger it read while the run
lives, whichever History it names. A refusal of either claim refuses the session
at admission ([DATABASE](DATABASE.md#maintenance-claim)).

Execution start custody is established only when the invocation actually enters
workflow work, or when a pre-run pause snapshots a resumable start. Terminal
refusal or failure before ledger recording releases that custody; a cooperative
pause retains it for exact resume/cancel settlement.

## Continuation And Settlement

### Continuation custody

Execution continuation is opaque process-local custody. The frozen
`ExecutionCheckpoint` reuses an `ExecutionSetAuthority` snapshot for shared
execution truth: status, sparse recording reasons, ordered task issues,
aggregate byte high-water, and transient publication evidence. It adds only the
phase-specific remainder: verification choice and exclusion cursor for execute,
or candidate selection and compound phase/result axes for verify. Construction
validates the admitted domain request, preserves every fingerprint input
(including `SyncOptions.propagate_source_casing`) and detaches mutable state;
`materialize()` creates fresh mutable overlays for each open. Its read-only
`plan` exposes only the shared immutable reviewed plan, without materializing,
for the disk-key reader. There is no checkpoint schema version, JSON form,
checkpoint-specific authority/adoption wrapper, or `adopt_checkpoint()` path.
The desktop queue separately encodes the evidence needed to
[open a pause](#opening-a-paused-execution). It stays outside JavaScript
and History. Dispatcher terminal settlement clears the current live
record's opaque checkpoint. Its separate [metadata store](DISPATCHER.md#session-store)
never persists that checkpoint.

Paused compound execution continues from an explicit discriminated typed
checkpoint after fresh preflight. `phase=execute` carries execution status
and published evidence; `phase=verify` carries `PostCopySelection`'s transient
candidates plus completed ids/bytes, settled filesystem status, the execute
phase, compound-current recording, and ordered missing-evidence ids. Its phase
projection reconstructs the verifier's nondecreasing physical budget as
reviewed admission plus abandoned-attempt work and completed-stream overrun,
so terminal or resumed summaries cannot regress below emitted Progress. Frozen
`ExecutionSet.recording` remains execution truth; compound-current recording
may degrade later but cannot recover `DEGRADED` to `OK`. Resume never infers
phase from prior events or re-emits a completed reliable result. The compound
run's recorder may close at pause-drain and reopen the same token idempotently
on resume; it attempts finalization once after both entered phases settle, and
a finish failure degrades recording. Unsupported pause requests for
inventory/plan/import are typed control rejections with no lifecycle mutation.

The implemented compound transition rules are explicit:

```text
execute
  pause  -> snapshot status + item/task recording truth + evidence + byte high-water
  cancel -> typed terminal canceled; preserve recording truth; start no readback
  settle -> when requested, enter verify for candidates or missing-evidence failures

verify
  pause     -> snapshot candidates + completed ids/bytes
  cancel    -> retain filesystem truth; integrity is canceled/incomplete
  mismatch  -> retain filesystem truth; report integrity finding
  exception -> retain filesystem truth; incomplete verify PhaseResult
  complete  -> settle one compound terminal result
```

The five verification terminal branches share one workflow-owned pure projection
of the continuation's settled execute status, phase, and byte pair. Each path
supplies its already-decided verify phase, accepted items, recording,
cancellation, and diagnostic; the projection performs no policy or collaborator
work. Existing generic cancellation settlement remains separate.

### Exclusions, cancellation and failure

Running execute cancellation returns the same typed workflow result whether or
not post-copy verification was requested. It finishes the one ledger run with
the `ExecutionSet`'s current recording axis, so an executor-detected degraded
recording cannot be replaced by the generic runner's default `OK`. It captures
the executor's emitted outcomes, emits plan exclusions, and merges the complete
item result in reviewed plan order. The execute phase summary remains
compound-only; a plain execute cancellation does not invent a
verification-shaped phase.

An escaping ordinary execute exception follows the same authority rule. The
workflow constructs its failed result from the `ExecutionSet`'s settled-item
state, fixed reviewed byte budget, and aggregate byte high-water rather than
asking the generic runner to reinterpret the latest lossy Progress snapshot.
Within the opened execute recording, exclusion delivery retains only the prefix
accepted by the reliable sink. Its first ordinary rejection is terminal for
that delivery attempt: neither accepted siblings nor the rejected item are
re-offered by failure projection. Successful execution, cancellation, and an
already-failing execute path all use the same failed-result projection if
exclusion delivery fails. That result preserves accepted items, continuation
byte counters, and the first sink error (with guarded optional rendering);
ordinary sink failure takes precedence over cancellation. A secondary recording
close failure is then attached before the generic runner publishes terminal
and dispatcher clears its live continuation reference. This needs no
domain-specific generic runner hook or change to dispatcher custody.

After each accepted exclusion, the execute checkpoint advances its
`reported_exclusion_count` before invoking the hostile continuation sink, then
publishes that custody before another sibling is offered. Sink cancellation
therefore continues from the next suffix item rather than replaying the accepted
one. Resume re-derives the same plan-ordered exclusions, skips the retained
prefix, and reconstructs the direct result in reviewed plan order. A terminal
refusal, failure, or cancellation cannot be interrupted into a resumable state;
cooperative control at that point becomes the terminal emission failure. Event
publication and continuation capture remain separate process-live actions.
A crash between them leaves no resumable pause.

Fresh commitment or preflight failure/cancellation does the same before the
executor or run recording opens, retaining `UNRUN` disposition and the
phase-free result shape while still reporting the reviewed byte budget. Control
during a fresh refusal's exclusion suffix is contained in that same typed
`REFUSED+UNRUN` result with only its normally accepted item prefix.
Plain execution retains its phase-free result shape; linked execution adds the
execute phase summary.

### Recording attribution

Immediately before each recording-open callback, the workflow projects the
already-admitted execution set to one frozen `RecordingSpec`. Cancellation
while paused can precede the first execution check, so the recorder
validates the plan when opening without that check. The open callback receives
that spec; the production `_LedgerRunRecording` retains the same object through
`finish` and context exit. An existing-run finish callback captures its required
finisher once, then constructs that same spec inside its execution-authority
guard after snapshotting and before revalidation. Recording callbacks and the
local recorder runtime therefore receive no mutable execution status, evidence,
progress, or recording-attribution container. Workflow helpers keep the
execution set only to attribute callback failures and derive aggregate
recording truth. Shallow fixed-reference and prior-overlay guards remain around
recording open/enter, finish, context exit, existing-run finishing, cancellation,
checkpoint/exclusion sinks, and verify-degradation publication. They retain
the first safe pre-callback issue/counter baseline and preserve the accepted
item prefix across ordinary failure, paused cancellation, existing-run finishing,
and context exit.

Failure to enter the run-recording context returns continuation-derived counters
with degraded recording, while a context exit failure is secondary to an
already-computed filesystem/result truth and degrades recording without
replacing that truth. Cooperative control and `BaseException` causes still
escape; a secondary context-exit failure is noted without replacing them. If
that happens while pausing, the active execute or verify continuation is first
degraded and recaptured, so paused cancellation or resume cannot recover an `OK`
aggregate from the failed recording owner. Exit-failure capture is
unconditional, including an execute continuation whose aggregate already
reflects the newly recorded issue. With verification present, close failure
still belongs to the execution set's task issues as well as the combined
recording result; it does not rewrite settled filesystem status.

Recording-open, finish, and close attribution establishes a typed task cause
before optional logical diagnostics. If rendering raises an ordinary exception,
the issue retains `detail=None`; it cannot turn a recording failure into clean
recording or replace an existing filesystem error. Required result messages and
secondary exception notes use a fixed diagnostic-unavailable message while
retaining the original error type. This containment also covers cancellation
finalization, existing-run finishing, and secondary emission/capture
diagnostics on an already-failing recording path. Successful details keep the
existing first-observation, complete-bound, and omission-count rules.

A latent contract defect remains (user decision, 2026-11-28, under
[DEFENSE §2.5](DEFENSE.md#25-proportional-defense)). When a recording finisher
alters the execution set, the guard reports `execution recording issues changed
before execution` and the integrity projection restores the issues captured
before the finish, but the caller's final projection then rereads the altered
set and overwrites them. This applies to `settle_failed_execution` and to the
ordinary path's entry-cancel and open-failure returns. It was reproduced only
with a test finisher that cleared a `FINAL_FLUSH_FAILED` issue through a
retained reference. Production finishers receive only the frozen
`RecordingSpec` or a `RunRecording`, and nothing else writes the set during
settlement, so no production path reaches it. A fix would apply the final
projection only on returns the guard did not refuse.

### Resume and pre-run settlement

Fresh preflight still runs on every resume. If an already-started execute
continuation is refused or faults there, workflow finishes the existing run
through the required finisher as `FAILED+RAN`, with settled execute counters
preserved; it never claims a fresh `REFUSED+UNRUN`. If the recording boundary
cannot open while finalizing an already-failed execute or verify continuation,
that open failure is attributed without replacing the existing failure result.
Canceled open failure likewise passes the newly degraded axis to existing-run
finishing before taking its returned aggregate. A verify-resume preflight
refusal preserves the settled execute filesystem status and adds a zero-work
incomplete verify phase. A run paused in Verify whose resume fails before it
runs again (custody, `open` or worker start, settled through the registration's
`settle_failed`) instead ends `FAILED` with Verify incomplete; a pending session
cannot end `COMPLETED`. The ledger keeps the filesystem outcome either way. Such
a pre-run failure, like the generic failure, does not publish exclusions earlier
attempts had not yet reported; whether a pause can land before they are reported
is inferred, not shown.

Selection derivation, commitment diagnostics, commitment refusal, preflight
exceptions, and preflight refusal all route through one pre-run settlement
dispatcher. That owner selects fresh, resumed-execute, or verify-continuation
policy while keeping fresh commitment refusal item-free and fresh preflight
refusal responsible for its accepted exclusion suffix. Cancellation remains a
separate control dispatch.

For resumed Execute and linked Verify, keep the full refusal list in
`ExecutionDetails`. If the joined reasons and phase error type exceed
the terminal text budget, report the first refusal code and the number
of additional reasons. The run and any reported phase keep a reason.

All terminal paths after recorder entry share one finish-once boundary.
`PauseRequested`, `KeyboardInterrupt`, `SystemExit`, and other
`BaseException` subclasses are not normalized into a workflow failure.
`PauseRequested` or `Canceled` raised by the recording factory or its entry
boundary likewise remains a control transition: pause escapes for custody
snapshotting, while cancellation projects authoritative continuation counters
without reopening the recording factory or consulting lossy Progress.
A consumed callback failure is converted through the core
`retired_failure_detail()` owner to its logical-path `FailureDetail`, then its
traceback/cause/context is retired before another callback runs. The same owner
is used for integrity and dispatcher terminal failures; integrity candidate
limits supply their already-classified fact type as the explicit type-name
override. Exclusion delivery retains only the closed first-failure value rather
than the raw exception. Recording contexts evaluate a collaborator's exit truth
exactly once; every truthy value suppresses and retires the body exception,
while a truth-test failure follows normal Python propagation. Secondary
diagnostic rendering and note attachment catch their own hostile
`BaseException` and cannot replace the primary. An escaping primary keeps its
identity and caller-owned custom state without keeping the execution phase frame.
A resumed execution canceled at the dispatcher's entry checkpoint is settled
from its retained semantic checkpoint before `invocation.run()`, so the same
finish-once ledger boundary runs. Once that exact cancellation settlement is
elected, its validated process-local start claim is released in `finally` even
if recorder open throws or finalization degrades.

### Reconciliation at callback seams

Executor advances operation status, recording reason, and transient evidence
only after reliable item emission returns; a sink failure therefore leaves no
continuation-only settlement. Candidate completion follows the same ordering.
Workflow retains the canonical item immediately after that normal emission
return, before any later reconciliation can fail. Both verification paths
require one accepted outcome and matching completion for each pending
candidate on normal return. The executor also reports the filesystem status
independently. Restoring directory metadata can fail after the last copy
succeeds, and a successful readback must preserve that failure.
Execution checkpoints reconcile settlement both before and after invoking the
caller-owned checkpoint, so an unreported mutation cannot cross a reentrant
boundary and a returning callback cannot leave new drift unchecked.
Linked verification likewise reconciles only the current accepted-outcome and
completion delta at item, progress, and checkpoint seams. An accepted outcome
may remain pending while its first-party verifier returns from the reliable
emit and marks completion; a second outcome cannot cross that gap. The complete
mutable execution overlay is audited once after the executor returns, together
with emitted-settlement reconciliation. A linked verifier return gets one
strict no-execution-change audit plus its existing post-copy completion audit,
instead of rescanning immutable plan/fact graphs around every emitted item.
During linked verification, the phase summary counts successfully emitted
reliable outcome identities as a floor, so a later continuation-bookkeeping
failure cannot erase an already-published settlement. Executor outcomes bind
through one workflow-local map of the canonical `PlanOperation` references;
final plan-order iteration uses the operation being traversed rather than a
duplicate fact graph. Normal, control, and ordinary-error returns share those
same once-only audit owners. Public execution and direct canceled-settlement
entry each perform one complete continuation admission; nested cancellation
reuses the admission already held by the running workflow.

Standalone integrity uses the same pre/post checkpoint rule and incremental
accepted-outcome/completion handshake. It retains a reliable outcome as soon as
the caller-owned sink returns, before checking whether that callback changed
selection custody, and permits pause or cancellation to escape only from a
settled edge. Its complete selection receives one runner-return audit, plus one
post-transfer audit only when a selection sink is configured. First-party
progress is adopted before an external edge; callback return must preserve the
exact adopted counters rather than manufacture monotonic progress.
Each external edge still requires the same admitted selection container,
candidate tuple, and immutable execution identities, so ordinary callback
replacement cannot redirect later verifier work; frozen candidate-leaf
reflection remains outside the supported fault model.

## Linked Verification

When verification was requested, every successful byte-producing publish becomes a transient post-copy candidate,
verified under the same custody/run token and reviewed target-volume authority.
The candidate set is deliberately not built from inventory rows: the execution
continuation retains each successful publish's post-publish attestation plus its
complete recorded identity, or no identity only when the same operation carries
`record-write-failed` (rowless candidates are kept when copy recording failed).
The typed checkpoint retains evidence, recording attribution, task
issues and aggregate byte high-water beside execution status. A
[saved pause](#opening-a-paused-execution) keeps these across restart.
Later standalone integrity sessions
use durable ledger evidence. The transient hashes are not retained for the
deferred Verify copied action below.

Before linked execution can publish a verify continuation, the workflow applies
the core 1,024-byte whole-value diagnostic policy to the executor result's phase
and failure inputs. Each newly omitted input advances the retained
`ExecutionSet.omitted_detail_count` once. The executor result's incoming count
must already equal that execution-set authority; a contradiction fails before
checkpoint publication instead of being lost during final reattachment. The
execute-phase error is then formed from the bounded failure type and message
and checked again as one whole value: individually bounded components do not
exempt an oversized combined value. An invalid or oversized combination is
omitted with one additional witness. `VerifyContinuation` reconstructs every
execute-phase field into a fresh exact `PhaseResult`, so subclasses, forged
counters, invalid text, and caller aliases cannot enter custody. Checkpoint
construction performs that detachment, and both public execution entry points
admit the typed request before workflow or canceled-settlement use; reflective
post-admission corruption is therefore refused rather than retained in a direct
result. Once candidates exist, the normalized executor result is released before
the continuation sink; only its bounded phase projection and the
already-selected item tuple remain in the workflow frame. The count therefore
survives sink failure, pause, resume, cancellation, and terminal projection
without being added again.

### Verify copied

Deferred Verify copied uses the ordinary location-integrity workflow, not an
exact-manual workflow, first-attempt claim or separate result slot. The retained
execution supplies target paths for successful selected COPY, UPDATE and
MOVE_UPDATE outcomes; no-op, failed and absent outcomes add no paths. An empty
copied population refuses rather than becoming whole-location work. Successful
work in partial or linked executions can be checked again. The scope is
server-derived independently of current Inventory checkboxes. The retained
execution summary records once whether this population is nonempty, without
materializing paths; it remains an original-execution fact after later inventory
operations, and start-time scope derivation and admission still decide work.
The workflow deduplicates paths by canonical identity and owns copied-subject
membership and path-to-row admission. The adapter retains compact display
outcomes and stages bindings only after accepting the corresponding fact.

Each fresh action admits the target and scans the copied paths, then uses current
ledger evidence and ordinary verify policy. A missing baseline can be established
without claiming verification. Missing/unsupported subjects, incomplete scans,
recording degradation and zero outcomes retain ordinary truth. New commands may
repeat the operation; observing one original command never repeats its effect.
Ordinary results replace the prior ordinary generation, without rewriting the
original execution or automatic verification. Scans can supersede execution-
relative ledger evidence.

## Integrity Workflow

Inventory, baseline, verify, and rebaseline are location-centric,
not plan- or mapping-dependent. The workflow resolves or registers one selected
location, re-resolves its volume identity at start/resume, performs full or
selected refresh, commits inventory, constructs canonical selection, runs the
integrity module with the required XXH3-128 factory, flushes recorder, and
returns inventory plus nominal phase-tagged outcomes. A request that names a
location by an id read earlier also names the ledger instance it was read
from. Binding refuses another ledger's, and so does the run once its recorder
holds the ledger's claim, before the scan
([DATABASE](DATABASE.md#ledger-instance-and-ids)). Missing inventory is
created automatically; the user is not told to run a hidden prerequisite
manually.

Released execution tasks can read their original target's current ledger through
`read_execution_inventory`. The runtime checks the exact retained execution
binding and original Plan, resolves the existing volume-relative location, and
builds one complete projection. Missing locations are unavailable. This read
does not create a location, admit a root, scan or hash. Its publication carries
no scan provenance; execution discovery is not an inventory scan. After a task
has performed a real Inventory or ordinary integrity scan, its interface
publication retains those actual scan facts through later ledger-only reads.
Each ordinary integrity scan advances that provenance to its own request.

Selection distinguishes a current stat from retained historical observation.
Only present rows supply an expected current stat to the verifier. Missing rows
can retain their last observed metadata in the ledger and Inventory display;
unsupported rows likewise supply no current stat. Neither retained history nor
an unsupported classification makes a row present or prevents its typed negative
outcome. Mode eligibility and conditional recording are unchanged.

Task-bound ordinary sessions retain one latest `RetainedInventoryIntegrity`
view independently of current ledger rows. The runtime captures nominal outcomes
and result axes before session details are dropped; the interface binds that
capture to exact task/request/session/mode/location identity. The population is
bounded by inventory review capacity and bounded window/detail reads never
serialize the full retained population. Admission replaces the prior generation,
including for later zero-outcome work; Close retires it. Current inventory views
reuse scan details produced by the actual ordinary workflow scan. Hashing does
not manufacture a second scan or rewrite an execution result.

Resolution carries the current sole selected mount even when a stable volume
has moved from its stored hint. The scan and every subsequent verifier open are
bound by an ephemeral `RootAuthority` built from the fresh resolution's logical
root, selected mount, and the location's full stable `VolumeId`, so a remount
between refresh and hashing cannot be recorded under the old location
authority. Post-copy verification instead derives the same contract from the
committed plan target root, its optional reviewed device anchor, and target
volume identity; neither workflow persists the authority in a continuation.
Before the scan, inventory uses that resolver-selected mount in core's
chain-only admission and then performs its existing accessibility probe; it
does not add a second volume observation or move ambiguity policy into core.

Scope has three semantic shapes: `FULL`, exact `PATHS`, and recursive
`SUBTREES`; mixed requests canonicalize overlapping roots and selecting the
location root becomes `FULL`. Exact refresh reconciles only named rows.
Completed subtree refresh reconciles every indexed descendant using a literal
canonical-path range, while full refresh reconciles the whole location. These
are separate recorder branches, not a two-valued full/selected shortcut.

Before publishing scan details, Inventory and preliminary integrity scans omit
a `DISAPPEARED` notice only when its named ledger row is already `missing` with
a scope token different from the current scan. This also covers folder rows.
Newly missing rows, unknown subjects, unlocated diagnostics and other warning
codes retain their notices. The check reads only warning subjects; it changes
neither scanner diagnostics nor ledger reconciliation or scan completeness.

Folder verification resolves an opaque location-scoped node id to a canonical
path and freezes all eligible indexed descendants independently of the current
filter/window. An unreadable frozen subject emits a visible `unsupported`
integrity result, makes verification incomplete, and does not suppress eligible
siblings. Non-subject-specific incompleteness still refuses before hashing. UI
receives refreshed inventory and typed scan warnings at the scan-to-hash
handoff so it never shows stale/empty or falsely complete state during work.

### Selection and resume

Candidate filtering happens only while freezing a new integrity selection.
Baseline admits eligible non-directory rows with no attestation; rebaseline
and verify retain both evidence states. Null-attestation rows establish evidence
and report `baselined`; only the verify phase consequently reports
verification-incomplete. A repeat full baseline still performs its required
fresh inventory recording, but hashes and writes no integrity attestation when
every eligible row already has evidence. Fresh rebaseline's request requires
explicit selected scope and current-evidence acceptance before location binding;
resume retains the admitted selection. Rebaseline hashes and conditionally
replaces or creates evidence even when content matches; it clears verification
freshness rather than reporting a verified match. See the
[three-operation policy](VERIFIER.md#accepted-standalone-operation-policy)
for behavior and the
[completed M1 decision record](obsolete/M1_REGISTER.md#m1-10-integrity-and-review-decisions)
for delivery and regression history.

The first recorder binds the ledger even if the check pauses during its
initial scan. Resume compares the instance under its recorder claim before
scanning and refuses progress from a replaced ledger
([DATABASE](DATABASE.md#ledger-instance-and-ids)). Inventory and plan register
pause unsupported and remain cooperatively cancelable. The production interface
registry includes these workflow kinds. The CLI reaches standalone and
reviewed-sync activities through the shared service.

Before selection, resume selects afresh under the original restrictions.
Once frozen, even an empty selection stays frozen. Keep the ordered ids and
original display paths through every pause, with completed ids and byte
counts in selection order. Refresh inventory and read the exact ids in
400-id chunks under one snapshot. Reject malformed ids and rows belonging to
another location. Keep earlier results even when their rows disappear.

Follow a surviving row at its current path within the original location or,
for a restricted check, within the selected path keys. Apply fresh guards
and evidence without repeating the initial eligibility filters. A surviving
row whose file disappeared can still yield Missing. Never substitute a new
row at an old name. Before invoking the verifier, settle each pending row
that disappeared or moved outside scope in frozen order. Emit one reliable
`ERROR` at its original path with null reason and a “Not checked” detail,
then complete it with zero bytes. An interrupted read still counts toward
attempted bytes. The verifier handles the remaining rows in frozen order
and accounts for all completed ids in progress. A later pause retains these
errors like any other result.

Standalone integrity enforces the independent 150,000-row candidate wall
while freezing that selection. Repository SQL applies mode eligibility and
any age cutoff before the limit. Completed ids require a frozen selection.
Resume reads those saved ids in order without reapplying the cutoff.
The first post-refresh excess
returns `FAILED+RAN` with the core-owned candidate fact's type and message,
without invoking the selection sink, verifier context, runner, hashing, or
outcome collection. Recorder open/close failure remains authoritative over a
simultaneous scale fact. Aggregate process-retention capacity remains a
separate dispatcher concern rather than a checkpoint wire model.

Inventory scan composition requires the scanner's structural population
admission argument. The scanner checks each next domain/warning append and the
workflow validates the exact completed result before recording; initial valid
excess alone becomes `REFUSED+UNRUN`, while malformed output fails ordinarily.
General repository reads cap both raw request occurrences and returned rows.
Requested paths, row ids, and mapping identities stop before the first raw
excess and before normalization, validation, deduplication, or sorting; result
collectors stop before materializing the first excess typed snapshot. Integrity
validates the exact candidate-row tuple and then uses its ordinary
workflow-owned construction directly; there is no injected builder or duplicate
general row validator. Retained-byte authority remains unimplemented and must
surround the real construction graph.

### Integrity cancellation and failure

After integrity selection, running cancellation or ordinary failure derives
terminal item and byte counters from that live checkpoint rather than the
latest lossy Progress snapshot. Canceling a paused baseline, verify, or
rebaseline session settles the latest typed checkpoint without reopening the
workflow. It carries `processed_bytes`, the nondecreasing physical-read
`bytes_total_high_water`, and one-way aggregate `recording`; a resumed
invocation or paused cancellation cannot regress those axes. The byte pair
measures attempted physical work rather than durable publication, while
accumulated reliable outcomes and recorded evidence remain the independent
settlement and durability authority. The same request-level `FAILED+RAN`
projection applies if resumed volume resolution is offline or ambiguous, its
refresh is incomplete, or recorder setup fails before `IntegritySelection` can
be reconstructed. Fresh resolution refusal remains `REFUSED+UNRUN`; a fresh
incomplete refresh remains `FAILED+RAN` with zero work counters.

## Other Workflows

- History browsing is read-only and runs alongside mutating sessions.
- `review_prune` and `commit_prune` use only History. The runtime subtracts
  each retention period from today's local date and converts each midnight
  separately to UTC. The token binds both boundaries and the database's
  receipt digest. Commit takes History's exclusive claim without waiting,
  rechecks the review and releases the claim before recording the result.
  [Pruning](HISTORY.md#pruning) owns the stages and batch boundaries.
- Run-scoped verify pages the held items of one run
  ([HISTORY](HISTORY.md#bounded-readback), which owns what each prune stage
  leaves it).
- Database check, backup and restore are direct operations on the pair, not
  dispatcher sessions ([DATABASE](DATABASE.md#data-protection)). A completed
  restore is recorded as its own advisory History run; check and backup are
  not.
- Purge and forget delete reviewed ledger records, each in one transaction
  and each recorded as its own advisory History run
  ([DATABASE](DATABASE.md#forget)).
- Queue wakeup starts only an already reviewed/authorized execution set and
  freshly preflights; silent replan is forbidden. A user hold is never woken
  ([Holds and waits](DISPATCHER.md#holds-and-waits)). Contending commitments
  retain commit order, while disjoint-volume work may run concurrently.
- Unrealized: history replay, undo/repair, export and import,
  and ingest ([FEATURES](FEATURES.md)). Replay is to rebuild scope from retained
  detail and plan fresh; undo/repair is to generate an ordinary plan with
  mandatory review; ingest follows [INGEST.md](INGEST.md) and the same
  two-session review boundary.

## Error And Result Aggregation

Workflow catches typed module failures at the correct boundary, preserves
already-earned item/filesystem results, and lets the generic session runner
produce terminal. Filesystem, integrity, ledger `recording`, and history
`audit` statuses are independent. A verify-phase mismatch or exception never
rewrites successful execution; a ledger failure never suppresses byte
classification; a history failure/timeout degrades only `audit`. A contained
history receipt rejection also degrades audit while the observer continues to
record later events and terminal truth; an observer exception breaks the
prefix. The runner drains and finalizes history first, settles the audit axis
through the atomic caller/pump ownership decision and actual pump outcome, and
only then releases the immutable Terminal ([DISPATCHER](DISPATCHER.md)).

Workflow aggregation preserves operation-local recording truth and the first
observation of each task issue in order: later failure cannot rewrite an emitted
item or revoke committed evidence. Event v5 carries the item recording and
omission fields, while its item-free terminal summary carries task issues and
aggregate witnesses. Presentation-only omissions remain outside the core result
and history contracts. Workflow accumulation follows the exact
checked-arithmetic contract in [BRIDGE.md](BRIDGE.md) and
[DEFENSE.md](DEFENSE.md) §1.3 without a workflow-local numeric variant; numeric
and retention walls are in DEFENSE §1.3, and event shapes are source-owned under
`namisync/core/`. Workflows consume those contracts without receiving an
interface-owned task claim.

Execution and integrity outcomes implement one nominal `ResultItem` contract
with explicit `item_type` and `phase` tags. Standalone integrity sessions write
their ordered integrity items but no `history_phases` rows. Compound sessions
add generic `PhaseResult` summaries so a compound phase-wide failure before its
first item is not mistaken for empty success; transfer and readback byte counts
remain separate rather than being summed.

Result views keep the specific integrity axis visible. A hash mismatch receives
the higher `mismatch` headline; missing, modified/stale, unsupported, canceled,
or error items mean verification did not complete cleanly and cannot be
presented as success. A null-baseline item discovered during `phase=verify`
also receives `verification-incomplete` because it established a baseline
without performing a comparison; the same `baselined` result is successful in
an explicit baseline/rebaseline phase. One workflow-owned classifier applies
the exact precedence `failed > partial > refused > mismatch > canceled >
verification-incomplete > recording/audit degradation > all-noop > success`.
Live and reopened history views reuse it, while every lower-priority axis
remains independently renderable.

Live `all-noop` classification reconstructs effective selected kinds from item
kind plus the stable typed exclusion-reason set; excluded rows remain visible
but cannot make skipped non-noop work look like a selected no-op. The
retained-history summary path reconstructs the same classification from
persisted item kind/outcome/reason, including `user-deselected`, by indexed
aggregation rather than by loading retained detail
([HISTORY](HISTORY.md#bounded-readback)). Detail is database-paged in stable
`item_order`; phase summaries remain whole.

Workflow result byte counters retain the attempted-work meaning of
[ARCHITECTURE](ARCHITECTURE.md) §2.3, and a compound result projects execute at
the top level. Consumers must use reliable item outcomes, published evidence,
and ledger state—never the byte high-water—to infer durable content.

`workflows/views.py` reuses `envelope_to_dict`'s one canonical event-body mapping
and changes only the live wrapper key from persisted `seq` to browser
`sequence`. It does not reconstruct or certify a trusted body. Exact validators
remain for public session-record and operation-result views at their consuming
boundaries. Existing frozen body mappings remain supported, and generic
result-free session snapshots remain legal without implying terminal delivery.

Refusal is distinct from failure and has zero managed-data mutation. Partial
failure derives from item outcomes, not merely whether any bytes moved. An
all-noop explicit run is completed/no-op and still history-worthy. A safe-subset
run can be filesystem `COMPLETED` with itemized `BLOCKED`/`DEFERRED` exclusions;
interfaces present that as partial completion rather than clean full success.
An all-skipped review refuses before admission because it contains no executable
work; it is not an all-noop run.

## Orthogonality Rules

- Planning preview does not create mappings or persist deletion policy.
- Plan invalidation does not clear inventory evidence.
- Inventory refresh does not rewrite attested baselines.
- Verification does not mutate plans or mark unverified noops.
- History does not record ledger truth or control work.
- UI choice does not alter workflow semantics.
- UI filtering/windowing does not alter folder scope, selection, or integrity
  candidate membership.
- Ingest source temporariness does not create role-bearing location state.

## Expectations

- Modules are callable and never import each other.
- Repositories return immutable snapshots and recorder is sole ledger writer.
- Dispatcher treats request/result as opaque and owns custody/control.
- Interfaces submit typed requests and present events/results; no interface
  reaches around workflow to call executor/SQL.
- Settings shaping a plan are snapshotted, not read opportunistically later.
- A future hash import must share the baseline/verify guard envelope, so that it
  cannot handle refusal differently.

These rules and the preflight sequencing exist to prevent an unwired ledger,
preview side effects, baseline/verify failing for lack of inventory, target-role
fallback, a full refresh for selected verify, missing integrity audit on
unexpected exceptions, stale plan/inventory display, and view-wide false
verification scope.
