# Interfaces Layer

This document owns the implemented CLI and desktop adapters, service/task
lifecycle, and desktop host/package rules. It does not define domain policy:
workflows own domain admission and execution, the dispatcher owns generic
session custody, and repositories remain behind application services.

`BRIDGE.md` owns external desktop protocol, transport, retry/recovery, and its
exact evidence. `PRESENTATION.md` owns tree/view/search/sort/selection behavior
and visual scale evidence. The frozen v1 event-and-transport custody result is
scoped to its bridge evidence and does not establish whole-runtime containment.
SH-G-15 is a scoped release criterion defined below, accepted for the R4
candidate. Product outcomes are in [FEATURES.md](FEATURES.md); unrealized ones
are registered in [M2_PLAN.md](M2_PLAN.md).

## Purpose

Interfaces translate user/client intent into typed workflow submissions and
render dispatcher session state, events, plans, inventory, history, and results.
They own interaction behavior, validation feedback, and presentation state—not
sync policy, filesystem mutation, SQL, plan dependencies, integrity
classification, or session lifecycle.

CLI and desktop must produce the same workflow request for the same intent and
interpret the same typed result consistently. A future remote/non-bridge API
adapter, when added, follows the same rule.

## Service-Backed CLI Adapter

`interfaces/cli.py` is a thin service-backed adapter. It renders typed
plan/refusal/result/inventory views, requests cooperative cancellation on
Ctrl+C, and never imports core, modules, or the database layer. It does not
construct a dispatcher, registry, workflow request, or runtime directly. Human
confirmation occurs only after the plan session is terminal and closed. Both
real entry points consume `sys.argv[1:]`; with no subcommand the CLI prints
usage and exits nonzero.

Plan review identifies the exact runnable selection plus blocked and deferred
items. A filesystem-completed safe subset is rendered as `completed with
exceptions` and returns the partial exit category; it is collapsed into neither
clean success nor execution failure. Detailed history uses the same
outcome/reason fields. Rename-shaped review rows prefer the workflow view's
prior target path as their displayed origin, so recase, move, and move-update
approvals show the actual old-to-new target spelling. For an irreversible
in-place update, the CLI renders the authoritative risk in the reviewed plan and
treats the exact typed `execute` response as the destructive acknowledgement. It
never guesses acknowledgement from a truthy adapter value.

[COMMANDLINE.md](COMMANDLINE.md) owns subcommands, options, numeric exits,
[machine output](COMMANDLINE.md#machine-output), location arguments and how the
item-free terminal summary is rendered from the finalized item pages, which keeps
item order even when a fast session finishes before observation begins; a
degraded audit is reported as its own warning, never filled with invented detail. The service composition root registers
plan, execution, inventory, baseline, verify, and rebaseline with their exact
pause capabilities. No adapter infers location from a mapping or another
argument. Rebaseline requires an explicit selected scope and exact
boolean current-evidence acceptance before command custody, selected-node
resolution or native work; the CLI forwards `--accept-current-evidence` into
that shared admission. The CLI has no queue control
([queue contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)).

## Shared Service

### Composition and registration

`interfaces/service.py` composes one process-local `LocalWorkflowRuntime`, the
domain-blind dispatcher, `SessionObserver`, the exact six-kind registration
table, sync plan/review/commit sequencing, history access, controls, and
primitive workflow views. Runtime plan storage is the process-local dictionary
behind `save_plan`/`get_plan`/`drop_plan`; it is not a `PlanStore` and does not
survive process exit. For a fresh plan, `get_plan` exposes the
[published review facts](WORKFLOWS.md#review-publication) for each side.
Full file and unsupported scan records are unavailable after planning.

The public service surface is the public methods of `NamiSyncService`, which
owns their signatures.

`_workflow_registry` is the single production workflow-registration surface. It
wires workflow-owned constructors and materializers to the detachment contract
in [DISPATCHER.md](DISPATCHER.md#public-contract). Constructors establish the
built-in checkpoints' ownership and public tests prove it; the service adds no
checkpoint certification or authority/adoption wrapper. Each registration
passes the workflow-owned disk-key reader factory through unchanged
([WORKFLOWS](WORKFLOWS.md#physical-disk-scheduling-keys)); the service decides
nothing about disks. The execution, baseline, verify and rebaseline
registrations supply their runtime's `settle_canceled_*` settlement and its
`settle_failed_*` settlement for a resumed session that fails before running
again; the service does not decode continuations or decide cancellation or
failure policy. Execution checkpoints share their immutable operation index
through the core execution snapshot while reopening detached mutable state,
which changes neither service admission nor receipt timing
([retention account](ARCHITECTURE.md#35-plan-and-execution-types)).

`cli` and `web` occupy one import-linter layer above `service`: neither adapter
may import the other, and the service may import neither adapter.
`interfaces.launcher` is the top layer. Its console and GUI functions import only
the selected sibling lazily, so explicit CLI work never imports pywebview. The
`interfaces` package initializer keeps its public `main` entry point through a
lazy wrapper.

### Setup admission

`start_plan` checks command replay, then delegates fresh root admission to the
shared workflow candidate route before creating a request or session.
`start_task_setup_plan` and `start_task_plan_again` return an equal receipt
replay immediately, then admit the fresh Setup candidates or resolve the
reviewed identities before claiming task-start custody or creating delivery or
session work, so refusal leaves no claim. An equal retry therefore performs no
new root probe or effect. Setup admission checks distinct, nonnested roots and
uses extended-length native I/O while returning ordinary logical paths; the
service owns no path policy and does not expose native prefixes as user paths.

### Selection and execution commit

`start_execution(..., verify_after_execute=False)` keeps the CLI default and runs
execute→verify only when requested. An omitted `expected_revision` is valid only
for pristine revision-zero selection; edited review state requires the current
revision. Commitment transitions `reviewing → committing → committed`, and
only proven non-admission restores `reviewing`. A direct-service replacement of an
artifact under one request resets user selection and advances that request's
revision monotonically, even when deterministic operation ids repeat.
Recognized selection command ids remain retry tombstones across the replacement,
so a lost response cannot reapply old intent to the new artifact.

Workflow selection facts are the single owner of the selected
destructive-operation count, required-byte total, and closed
UPDATE/MOVE_UPDATE/TRASH/DELETE breakdown, which includes zero-valued kinds and
must sum to the destructive aggregate. The irreversible aggregate is DELETE plus
UPDATE only when trash-on-update is disabled; MOVE_UPDATE and TRASH stay
reversible. The compatibility irreversible-update count is kept for precise
file-replacement wording and does not decide admission. UPDATE, MOVE_UPDATE,
TRASH, and DELETE require an exact Boolean acknowledgment even when the
operation is recoverable; COPY, MKDIR, MOVE, RECASE, and NOOP do not. Required
bytes use the same workflow calculation as execution preflight and are published
as canonical scalar text; all counts stay within the bounded plan-operation
SafeInt population.

The desktop execution command names the exact task id, plan request id,
selection revision, and acknowledgment in one retained intent. The adapter
rejects a request id that no longer belongs to that task before calling the
application lifecycle. The service then checks the monotone selection revision
and workflow confirmation requirement before commitment or Dispatcher
submission.

The service keeps one workflow-derived decision per current selection state and
reuses it for previews, projection construction and commitment, only while it is
bound to that immutable plan and deselection snapshot. Workflow calls without
a decision derive their own. CLI Sync uses the preview returned by the selection
request or reads one default preview. Its revision binds the review, token
request and execution admission. The review takes required bytes from that
decision. Commit still checks the current plan, selection and acknowledgment,
and compares the token when provided.

A selection mutation derives the next decision before publishing its
deselection and revision; artifact replacement replaces the state. Derivation
also prepares the canonical selection digest, whose bytes review and
confirmation reuse only with the exact decision; commitment still checks current
artifact/selection authority and creates its timestamp at admission. Public
`ExecutionSet` construction and admission-time validation are unchanged, and the
typed receipt follows actual admission, attachment and publication.

Desktop Plan view-open captures only a small internal
revision/state/aggregate summary with the decision, not a per-operation public
preview; the projection carries its immutable selected membership (sharing the
decision's frozenset), and later selection edits use a separate revision-checked
membership read. Artifact identity and selection revision/state are checked again
after projection construction before the task owner publishes the view. The
public CLI/API preview remains complete. Plan bulk and folder gestures also
guard the active view revision, resolve matching operation membership entirely
under the task owner, and pass one batch to the existing workflow mutation. The
browser sends no operation-id list, and navigation alone never changes
selection. Folder gestures expand only toggleable descendants; a safety-disabled
row stays disabled without making selectable siblings inert.

A decision lives with the plan: replacement, exact retirement and service close
release it. Its membership and exclusions are bounded by the admitted plan's
operations; counts and scalars are fixed-size, including one 32-byte digest. No
sorted digest input, encoded payload or extra operation index is retained, and
preview DTOs are built per response, not cached. Exclusions are newly retained
state even when membership is shared, and the projection-only memory fixture
does not measure this service retention; owner tests account for sharing and
invalidation rather than claiming zero added memory.

An exact retry recovers the retained command or application receipt; changing
any snapshot field under the same command id is an intent conflict. In the
desktop, changed Setup or explicit Plan again creates a new task while the old
plan slot stays immutable. Plan again resolves the task's admitted volume
identities into freshly admitted roots; it never submits the old display path or
copies selection state. Only a definite refusal restores `reviewing`. A preflight
refusal after successful admission leaves selection committed. M1 adds no
terminal subset retry and does not reopen that selection. Recovery is explicit
Plan again, fresh scans, and new review/authorization, which also covers source
or target files removed to free disk space: neither an old selection digest nor
a new free-space reading certifies an unchanged filesystem. The direct-service
replacement above is not a desktop recovery command.

### Inventory views, Refresh, visibility and Verify copied

Released execution tasks also expose current target-ledger Inventory reads and
selection, bound to their committed original Plan and retained execution review.
Opening needs an existing location and performs no native admission or scan.
Plan reads/detail and exact Close stay available. After the released original
execution, the same task may run ordinary Verify on successful copied paths or
its selected Inventory files, Refresh, and change Inventory visibility. Each new
session has a fresh current request/session; the original Plan request, execution
session, terminal record and review results stay independent. An existing
Inventory publication remains readable during later active or paused auxiliary
sessions, but the current session must be released before selection or another
activity; live reads create no publication and grant no mutation authority. A
ledger read has no scan provenance until a scan occurs.

Successful copied paths in partial or linked executions remain eligible for
ordinary Verify, and new commands may repeat it; equal command replay returns the
original outcome. The retained summary reports whether any successful copied
subject exists. It is unavailable until terminal capture, independent of current
auxiliary activity, and guides the action without replacing start admission.

Inventory tasks retain their exact `InventoryDetails` metadata, including the
producing scan's exact paths and recursive subtree roots, at task scope before
terminal release drops runtime request details. The read summary reduces it to a
bounded scope descriptor and never derives scan coverage from the whole ledger
projection or the user's row choice. A legitimate initial refusal can have no
details; that typed unavailability does not prevent custody release. A later scan
that recorded nothing (refused, canceled or failed) keeps the last
location-bearing metadata for fresh Refresh admission, while its current terminal
record keeps the outcome. That metadata's original request identity prevents
publication as a falsely current snapshot. A check that recorded no scan leaves
the earlier one published instead, so it can run again at once: the view belongs
to the check's request, its `scan_request_id` still names the earlier scan, and a
replaced ledger still refuses it. Close retires the task metadata.

Opening the read view lazily reads one complete ledger snapshot and builds its
immutable projection, so a projection failure cannot delay or undo terminal
release. Repeated and concurrent opens reuse one published view. Windows perform
no ledger read; current detail queries one location-scoped row id and refuses a
removed or renamed subject. Task/session/request/generation and view revision
fence adoption. Current durable evidence keeps observed and attested subjects,
raw scalar values, full native identity and digest provenance separately from
scan metadata.

[BRIDGE](BRIDGE.md#implemented-command-map) owns the Refresh and visibility
request rules. The service side of Refresh: it follows the exact current
request's terminal delivery and successful release, creates a fresh request and
admits the location anew, keeping only the previously chosen mount as an
admission hint. A successful start replaces the released session association;
old exact start receipts remain task-owned until Close. Failed admission restores
the prior request and delivery, even when the delivery factory was never called.
Fresh Refresh can recover from a location-less refusal using the current released
request and prior complete view revision; it never reuses prior root authority.
The desktop retires its prior session observation when Refresh changes the task's
session identity, then observes and releases the fresh terminal session.

Task-bound acknowledge/restore require a current complete publication. Execution
tasks validate its location through the retained original execution binding, with
no Refresh or synthetic scan metadata; the current released request still owns
the visibility claim and does not change identity. The service invokes the
conditional batch writer once and keeps task-owned aggregate receipts,
including unconfirmed commits. Direct tuple callers remain unchanged. The existing
association claim holds Close until the invocation settles and excludes Refresh;
exact successful Close retires only that task's visibility receipts. Registry
read gestures stay available during the effect. The original aggregate is
retained before the replacement view is built; a failed build keeps reads, marks
the publication dirty and refuses another visibility effect until a complete
reload. Original replay repeats no writes or rebuilds.

Verify copied reads successful copied paths from the task's retained execution
binding and uses the existing ordinary-integrity route, with ordinary
session/history identity, bounded latest results and current-session controls.
There is no manual runtime kind or first-attempt receipt. Its result never
changes original execution or automatic verification truth.

### Session detail ownership and close

Every admitted execution, inventory, baseline, verify, or rebaseline session
receives one process-local detail owner: the dispatcher session id maps to its
execution run id or inventory request id. It is attached before dispatcher
publication and removed by admission rollback if publication fails, so shutdown
cannot pass an admitted but unowned detail session. Readback stays available
until explicit session close. `close_session()` first waits for the dispatcher's
exact worker/publication/audit retirement fence; only a successful return removes
that owner and drops the matching runtime details, with the runtime drop done
after leaving dispatcher and service locks. Timeout, self-close and other
dispatcher-close failures keep both objects for retry and cannot affect another
session's details. Service shutdown leaves all owners intact after an incomplete
dispatcher result or failed runtime close. A successful runtime close clears
retained plans, execution-start claims and both detail maps, after which the
service clears the now-ownerless session relation. A dependency-close failure
keeps all four maps for the same serialized retry.

### Retained history, results and event limits

`HistoryRunSummaryView` exposes primitive lifecycle/watermark fields,
filesystem/integrity/recording/audit axes, disposition, cancellation, headline,
counts and bounded phases, using the same workflow classification as live result
views, plus the run's ledger membership (`current`, `earlier`, `unrecorded` or
`unknown`, by the [DATABASE](DATABASE.md#ledger-instance-and-ids) read rule;
`read_ledger=False` reads no ledger and reports `unknown`, or `unrecorded` as
always). A single run's detail includes the nearest earlier and later
[related desktop run](HISTORY.md#related-desktop-runs) tokens when present.
Both fields are null in list results.
Items and reliable receipts are separate bounded page views; a
`HistoryEventView` exposes sequence/time/schema/body type,
disposition/hash/link/rejection metadata and an optional body rather than
fabricating a live session event for a hash-only receipt. All detail readback
stays page-bounded. Every current event view requires nested schema version 5;
byte/size/nanosecond fields in public views are canonical `Scalar64` strings,
while counts, cursors, and revisions stay exact JavaScript-safe integers. The
host checks terminal records and reduces ordered v5 events before any page read.
The browser validates the complete v8 snapshot before adoption, including result
consistency, lifecycle, identity and timestamps; a rejected response leaves the
previous observation in force.

The reliable-event byte wall is enforced once, by `canonical_event_bytes`, before
EventHub mutation. ASCII and mixed-Unicode exact-maximum/plus-one cases prove its
UTF-8 accounting. Persistence readback keeps exact timestamp, Unicode, scalar and
cross-field validation.

[HISTORY](HISTORY.md#incomplete-runs) owns incomplete runs, which the service
exposes after a restart without inferring `INTERRUPTED` or claiming execution can
resume, and its [read shapes](HISTORY.md#bounded-readback) own page limits
(`1..256`) and watermarks; [pruning](HISTORY.md#pruning) owns `removed_item_count`.

After an ordinary subscriber reports `Gap`, an adapter discloses it, follows the
available live events and settles from the terminal result. It does not catch up
from the reliable-event pages
([HISTORY](HISTORY.md#subscriber-repair)).

### Presets, History, Data pages and database maintenance

The desktop host binds `CommandService` in `web/commands.py` to the same
`NamiSyncService` that serves the task registry. Setup defaults and option
preparation, folder admission and recents, Presets, History, settings and Data
use this protocol directly. The registry keeps task snapshots, starts,
control and retirement. A blank task's snapshot reads the service's current
Setup options through the task port.

The preset methods (M2-B13a) forward primitive workflow views: the runtime owns
the presets store and fresh admission of each saved location. A change or apply
returns its refusal as a refused view; the two reads raise only when
`presets.json` is misplaced on settings or a database file. Saves take
`LocationCandidate` values the adapter resolved from its own folder slots; no CLI
command reaches presets. Bridge commands: [BRIDGE](BRIDGE.md#preset-values).

The History reads forward the runtime's readers unchanged and write nothing. The
desktop reaches `list_history_page`, `get_history_summary` and
`get_history_items` through `CommandService`. It also saves notes there.
Its commands fix page sizes and answer reader states in band
([BRIDGE](BRIDGE.md#history-values)). A summary's `subject_location` is the
runtime's display lookup ([HISTORY](HISTORY.md#incomplete-runs)); no adapter
resolves a location itself. Both adapters show the summary's `unfinished`
sentence for incomplete maintenance runs. The CLI's human output
shows a recorded or forgotten path beside the id; its `--json` summaries hold all
of them and `history_holds`.

The location methods, `list_database_leftovers` (M2-B3a), and check, backup,
restore review and restore (M2-B3b) serve the desktop's Locations and Database
pages through the same task-free port ([BRIDGE](BRIDGE.md#data-page-values)).
The desktop restores a `listed` backup, a name looked up among the backups beside
the database, where the CLI passes a path. The desktop lists reset archives with
the backups; restore looks up each exact name again under the same claims, and
archives cannot be deleted. The CLI uses the location methods and lists leftovers
through `check_databases`. The service owns the in-window gates of a forget, a
purge ([DATABASE](DATABASE.md#forget)) and a ledger restore
([DATABASE](DATABASE.md#data-protection)), and runs these, a leftover listing or
deletion, a check, a backup and a History restore one at a time, so none of them
makes another refuse as in use.

The Database card in Settings reads and saves pruning days through the
CLI's settings owner. The Database page reads the same limits for manual
pruning. Each save changes one field and returns both limits. A conflict
leaves the saved limits in effect. They stay separate from Setup defaults.
Prune review waits its turn.
Commit waits for an automatic batch or a file listing and can refuse while other
maintenance runs. Closing names the prune and waits through recording. Only a
completed counted prune can enable automatic pruning; a compaction failure still
counts as completion. A changed pair at the settings write leaves the switch off.
A failed settings write preserves the prune result and reports that automatic
pruning could not be enabled.

The desktop starts one automatic-pruning worker after ordinary commands open and
after each successful task settlement, following renderer collection. Passes
never overlap. Each batch rereads settings in its own service idle interval; a
waiting start gets the next interval, manual database work goes first after the
current batch, and closing prevents another batch. Busy History, a refused
interval or unreadable settings end the pass quietly until another settlement.
Completion or failure suppresses further passes for that local date in this
window. A completed manual prune, a History restore here or a switch change
clears the failure and allows another pass. Nothing schedules work at midnight.
History shows original counts and pages through the remaining items.

`read_execution_evidence` is a read-only forwarding surface. The runtime owns the
reusable ledger reader and the workflow owns all five-state attribution. The
retained-task read resolves requested operation IDs against the workflow's
retained review and derives the evidence subjects from it, including
complete-run target-ownership uniqueness. The service and bridge carry the result
without reclassifying database facts.

### Two lifecycle surfaces

The plan/session lifecycle deliberately has two live service surfaces. The
session-oriented family is `start_plan`, `reobserve`, `unsubscribe`,
`close_session` and `drop_plan`; the CLI calls `start_plan`, `unsubscribe` and
`close_session`, and the other two remain supported direct service operations.
The task-bound family is `start_task_setup_plan`, `start_task_plan_again`,
`start_task_replacement`, `reobserve_task`, `release_task_session` and
`close_task`; the desktop bridge reaches them through `TaskLifecyclePort`.
Neither family is dead code. Both delegate to the same application authority:
starts use the `TaskLifecycle` command/admission path, both reobservation forms
share `_reobserve_session`, session/task settlement shares `_settle_session`, and
direct plan drop uses the same exact plan-retirement owner as task settlement.

### Task lifecycle ownership

Exact wire and scalar encoding live in [BRIDGE](BRIDGE.md);
[DEFENSE](DEFENSE.md) owns quantitative authority and boundary policy.

#### Owners

Workflow owns parsing, fresh admission, and canonical Setup. The application
lifecycle owns command effects, domain-effect receipts, exact task/session
association, compensation, and logical settlement. Every admitted session,
including a direct CLI session with no desktop task, receives an application
association. Dispatcher independently owns session admission, custody,
concurrency, control, and close. The service-owned `SessionObserver`
(`interfaces/session_observer.py`) alone owns adopted stream, callback, thread,
and subscription lifetime. External release waits for every retained worker;
callback self-release skips self-join but leaves the exact physical subscription
observer-owned until that callback unwinds, so a concurrent external release can
still wait truthfully. The adapter owns bounded command response replay,
observation generations, terminal evidence, connection and presentation state.
Its process-live task binds at most one current session and keeps a published H2
plan immutable without inventing domain lifecycle or volume locks.

#### Task drop order

The lifecycle owns task existence and its capacity slot; the adapter attaches
delivery state to a slot holder through the delivery factory. This paragraph owns
the task drop order. Shell close and task close retire the task in the lifecycle,
which keeps its slot counted until the slot is released after detach: the
service's one `_drop_task` calls the adapter's `detach` callable, passed in by
that close call, then frees the slot, then retires per-task service and runtime
state. `detach` removes, under the registry lock, the task entry, both view maps
and every start response the task owns, and writes the close tombstone; a
concurrent close of the same task waits until the first close returns before it
answers `closed`. A create racing a close therefore meets truthful capacity until
the slot is released and never finds an adapter entry without a slot. If `detach`
raises, the slot stays leaked for the process lifetime, the task stays listed, and
a retried close answers unavailable. A failure after `detach` leaves the adapter
consistent and a retried close replays its tombstone. The lifecycle never calls
the adapter under its condition.

#### Uncertain execution admission

Distinguish a lost reply from an uncertain recovery save. For a desktop
Execute, the service freezes the exact revision and prepares the commitment
before admission. The [saved decision](DATABASE.md#desktop-recovery)
precedes scheduling. If the store cannot confirm either outcome, the
absence of a live session proves nothing. The `save_uncertain` selection
phase leaves the review read-only. Preserve it on a new Plan read and
direct the user to reopen NamiSync. Never submit again to find the answer.

For reply recovery after the save decision, use the original receipt.

An attachment rejected before execution delivery capture releases its
reservation. After capture the adapter restores the prior delivery only when the
original receipt is absent. If reading or publishing that receipt fails, complete
the response for all participants as uncertain and retain its identity in the
same bounded response slot. Task listing retries only that receipt read, outside
the registry lock. On reconciliation, preserve reduced evidence for an admitted
session or restore the released Plan. Neither path submits work. Close cannot
consume the prior Plan while an execution delivery is unresolved.

The page requests that listing itself when Execute delivery ends uncertain.
Read the list again if it predates the end of the original command.
A listed execution settles the attempt. Without one, keep the attempt
until a fresh Plan read resolves the selection state. Only an editable
selection says that Execution did not start. If either read fails, keep
Execute on hold and check again when the user selects the task.

#### Review state

Only complete review generations and compact overlays become task state. Terminal
reconciliation repairs delivery gaps; full result items and transient hashes
never enter JavaScript. Server projections own hierarchy, scope, paging, and
framing. Task reads rehydrate the UI, exact release removes session custody, and
close destroys task presentation/receipts. Interfaces follow and recheck bridge
authority around outside work. External values are validated before presentation
construction; numeric encoding follows bridge/defense domains and identity stays
non-arithmetic. Execution evidence is an atomic ledger view, never later-start
authority ([classification](PRESENTATION.md#retained-execution-review-and-evidence-classification),
[DATABASE.md](DATABASE.md)). Plan and Inventory sort siblings by filename, size
or modification time in their server projections
([sorting contract](PRESENTATION.md#search-filters-sorting-and-follow)).

#### Database contract, upgrade and maintenance calls

`DatabaseContractView` contains `state`, `reason`, `facts` and `guidance`, for
in-process callers only: no bridge command returns it. The guidance states the
condition, and [each interface words the next step](#database-guidance); reset
directions are reserved for confirmed incompatibility on stable evidence.
Observed cold-file drift receives bounded validation retries and then retry
guidance without reset advice. Validation is strictly read-only and classifies
the ledger/history mains plus WAL/SHM/journal sidecars as fresh, ready,
migration-required, incomplete (one database missing), or refused.
Initialization is a separate call and never resets an existing file. Adoption,
used only by the desktop once it has pinned a ready pair's files, adopts both
databases and validates the pair live. A cold refusal takes precedence,
but a cold ready result cannot clear a busy refusal during adoption.
Upgrade is another separate call, made before the
process opens either database: it migrates an older pair, or, when the caller
permits creation (`create`; desktop startup does, a CLI command only with
roots), creates the missing database of an incomplete pair after migrating the
present one when NamiSync 0.1.0 wrote it, and returns any other pair unchanged.
It returns the resulting contract and, to in-process callers only, the role,
source schema version and backup path of each database it migrated, and the role
and path of each database it created; no bridge shape carries them
([DATABASE](DATABASE.md#migration)).

Check, backup and restore are three more calls, made whether or not the process
has the databases open and on the pair as found, never migrating, completing or
creating: each returns the workflow's result (`DatabasePairCheck`,
`DatabasePairBackup`, `DatabasePairRestore`, to which the service adds the command
line for a restore that must wait until NamiSync is closed), none exported from
the service module. The CLI prints them
([COMMANDLINE](COMMANDLINE.md#maintenance-commands)); the bridge projects them for
the Locations and Database pages ([BRIDGE](BRIDGE.md#data-page-values)). Sync and
location CLI compositions validate, and migrate a NamiSync 0.1.0 pair or complete
an incomplete one, before their first admission; fresh sync review stays
database-free until execution commitment. Execution, inventory, integrity, and
direct inventory-visibility mutations revalidate and ensure the pair before any
history observer can open. The standalone read-only history composition
intentionally does not require or create its missing ledger peer. Typed admission
refusals, including its first history read, use CLI exit 3; other history read
failures keep exit 4.

#### Location admission and recent pairs

`admit_location_candidate()` exposes the workflow-owned typed candidate result for
literal input or remembered identity; `remembered_locations()` returns its bounded
source, target and pair suggestions and, read in the same transaction, the
instance id of the ledger they name locations of. A candidate remembered from them
carries it, and admission raises `RememberedLocationReplaced` when the ledger it
looks the id up in is another one; a restore changes that instance
([DATABASE](DATABASE.md#ledger-instance-and-ids)). An id typed on the command line
carries none. Their immutable types remain with the workflow owner rather than
becoming a second service/bridge view registry. Reading suggestions or admitting a
candidate creates no task, session, location, mapping, run or recent activity.
Desktop [folder choices](BRIDGE.md#slot-lifetime) bind an accepted literal
to the checked volume and relative folder. Fresh workflow admission
refuses a changed identity before creating a session or saving a preset.

The desktop's `probe_recent_pairs` read composes remembered pairs and the existing
fresh candidate resolver without issuing choice/continuation slots. It returns the
ledger instance it probed with at most five pair identity tuples and raw endpoint
states, deduping to at most ten location probes. Availability is presentation
evidence only; selecting an online pair and starting still use ordinary fresh
admission. The browser loads Setup before probing, coalesces refreshes and rejects
superseded, identity-mismatched or other-ledger observations. There is no
background polling.

Fresh Plan and Inventory starts show their review shells as soon as the local
attempt begins: Checking folders precedes dispatch, then Planning or Scanning.
This presentation admits no task and publishes no partial results. The original
start delivery keeps custody, including its explicit Check outcome action and
unknown-outcome fence; a definitive admission refusal returns to editable Setup.
An admitted session keeps its shell through terminal delivery, release and review
loading or failure. Plan again and batch starts keep their existing
task/coordinator ownership.

Location starts use the same candidate admission route, keeping their five-state
resolution synchronously before dispatcher admission, and return a primitive
`LocationSession`. An unresolved binding raises `LocationResolutionError` with a
`LocationResolutionView` (state, root/id, selected mount, candidates, detail);
the adapter renders offline, ambiguous, missing-root and unavailable-root guidance
without starting work. `InventoryDetailsView` adds request/scope,
observed/missing counts, completeness and typed warnings. `list_inventory()`,
`list_unacknowledged_missing()`, `list_stale_inventory()` and
`mapping_ids_for_location()` expose role-free reads without leaking repositories
or domain objects. Visibility mutations return the recorder's typed disposition
per row; a retry reuses the gesture id, derived per-row receipt ids, and the
original UTC timestamp. The id-based location form rejects an explicit empty
collection and ids from a different location. Row ids remain exact subjects.
Folder node ids resolve through the location-scoped workflow tree using the
bridge-owned opaque codec. Refresh carries a recursive subtree root so it can
discover new descendants, while integrity freezes the indexed subtree to exact
paths before admission. Path-based CLI calls keep their full/exact behavior.

If a queued or resumed activity becomes unresolved at wake-up, its retained
`InventoryDetailsView` carries the same state/candidates and the CLI renders the
same corrective guidance. A provisional ambiguous binding exposes no selected
mount; only an actual prior explicit choice is reported as selected.

#### Inventory selection and ordinary integrity

The desktop Inventory view separately owns a file selection, bounded node gestures
over the complete server-side scope, and independent revisioned highlights;
[PRESENTATION](PRESENTATION.md#views-windows-and-selection) owns their behavior,
including that no view starts with a file acknowledged as missing selected (hidden
by default, it would make every check of the selection report it missing). The
gesture does not call the location service, claim a session, or decide
baseline/verify/rebaseline eligibility. Folder, header and highlighted-range
gestures respect the current search/facets, including collapsed and off-window
matches, and an acknowledged file can still be selected under the Acknowledged
filter until the next replacement. Total selection includes hidden files, and
starts freeze that complete selection.

Inventory tasks admit ordinary baseline, verify and confirmed rebaseline sessions
only after exact prior release. They keep task kind `inventory` and have no Plan
token. `task-integrity` associations can be followed by another ordinary operation
or Refresh; original start receipts stay recoverable until Close. The adapter
freezes nonempty selected file paths at the current publication revision before
admission. Empty selection is never a full-location request. Each newly admitted
ordinary session replaces the latest ordinary result overlay; failed admission
restores the prior session, publication and results. Pause, resume and cancel
require the exact current ordinary task/session. Read-only Follow lookup uses that
same current association and its frozen scope, while the displayed publication may
precede the auxiliary request; it admits no effects and changes no scope
([PRESENTATION](PRESENTATION.md#search-filters-sorting-and-follow)).

Terminal release captures ordinary results before Dispatcher/detail cleanup and
keeps the actual workflow scan details for current-ledger publication. Result
facts are bound to request/session/mode/location/row and stay separate from ledger
evidence, execution outcomes and automatic verification. Live loss is marked
incomplete until terminal reconciliation replaces the complete map, including an
empty result. Refresh keeps these activity facts; Close retires them. Execution
tasks reuse these ordinary sessions for selected current-state Verify or
server-derived copied-file scope; the action neither changes checkbox selection
nor rewrites execution truth.

#### Receipts and response custody

Session-creating plan, execution, inventory and integrity commands use bounded
command-id stripes for same-command single flight, while disjoint commands may
enter lower application work concurrently. `TaskLifecycle` is the sole
domain-effect receipt authority and owns exact session associations; Dispatcher
custody is not a receipt lifetime. Every admitted direct or task-bound session
receives an application association before publication.

Direct start receipts retire after successful direct `close_session`. A task start
receipt survives terminal-session release and retires only at task close.
Selection-mutation receipts survive artifact replacement and retire with the exact
plan on `drop_plan` or service shutdown. Other application receipts retire with
their owning session, plan, task, or service shutdown. Receipt lookup joins an
active direct close or full task close rather than replaying a closing session;
task replay stays available during terminal-session release.

Desktop transport retains original responses for the effect/lifecycle commands
[BRIDGE](BRIDGE.md#original-result-observation) lists, with its bounds, ACK order
and observation budgets. Read-only observation cannot call the mutation handler or
replace application effect receipts, and
[current-state commands](BRIDGE.md#current-state-command-recovery) claim nothing
about an earlier effect's outcome. Page owners keep the bridge's recovery handle
rather than copying its pending, checking and unavailable state. Execution and
ordinary Inventory start/control callbacks share only owned-handle attachment and
repaint; callers keep the ownership predicate and feedback, including independent
Cancel and Refresh's feedback-only notifications, and settlement and Check routing
stay with them and the original bridge attempt. CLI and direct service behavior
are unchanged.

The adapter may also keep bounded transport-response replay for plan/inventory
starts, Plan again, replacements, Inventory Refresh and ordinary integrity starts.
One entry holds only command id, wire intent, in-flight/result delivery state and
an exact `TaskStartView`; it holds no resolved root, session association,
compensation, observer resource or cleanup authority. A retained successful
response may therefore replay before resolving expired or evicted source/target
slots. A fresh resolution refusal with no retained response creates no application
receipt, association, observer or dispatcher session. Inventory Refresh and
ordinary integrity starts also keep their original failure result at the adapter
until task Close, so the same command cannot become a new activity after admission
conditions change. Other start refusals are not cached.

#### Shell tasks, claims and the Setup record

`TaskLifecyclePort` exposes lifecycle-only shell create/close, Setup option reads
for blank tasks, task-bound starts (Setup plan and inventory,
inventory refresh and integrity, Plan again, replacement and execution) and
execution recovery; task-bound reads of plan setup, projections, selection
membership, inventory detail, a released scan's details, execution summary, items
and evidence, integrity items and copied paths; inventory visibility changes;
cancel, pause and resume, the resume generation, Pause all, Resume all and Cancel all across task
sessions; exact task/session reobservation; terminal-session release; and task
close. It exposes no raw unsubscribe, dispatcher/session close, plan drop,
compensation, stream or rollback primitive
([ARCHITECTURE](ARCHITECTURE.md#410-interfaces)).

A shell owns only its task id; it creates no request, plan, session, observer or
domain result. The application mints the task id and supplies it to the factory
before publication or dispatcher admission. A factory may create provisional
adapter state; its own call frame discards it on failure, and no application or
service rollback refers back into the adapter. The web registry enumerates only
successfully published tasks. Follow-up delivery factories share one typed private
snapshot and capture/restore owner; callers keep admission, effect ordering and
their different result-map copy policies. Rollback restores prior delivery and
execution facts under the task condition while advancing generation to retire the
previous sink.
Transition summaries and installed diagnostics read named snapshot fields.

The same lifecycle owner atomically claims a published blank task for its first
plan or inventory session, preserving attach-before-schedulability. Competing
starts cannot attach two sessions; refusal rolls back that claim and leaves the
original shell. A single Close of a blank task is refused, changing nothing, while
a start that has attached is not yet published or undone, as claiming the task
would end that start's delivery. Once the start is published, Close names its
session; once it is undone, the task is blank and closes. A start undoes only what
its own attachment set, because after a refused one the next start may already
hold the task ([BUG-0481](BUGS.md#bug-0481)). Every start claim and start replay
refusal, execution included, maps through the service's one start-error table to a
port error, so none reaches the bridge raw; BRIDGE
[Fixed errors](BRIDGE.md#fixed-errors) owns the codes. Close joins the existing
owner transition. Inventory records its own kind and retires its exact detail
without inventing a plan or mapping.

Each started task has one Setup record on the lifecycle owner (M2-B9a): kind,
options, and per folder the admitted volume identity and relative path. It holds no
ledger id, drive letter or absolute path, is published with the first session and
stays whether that session completes, fails or is canceled before any plan or
scan. Desktop admission saves this record until explicit Close or replacement.
Plan again, its readiness and Edit setup all read this record; the plan artifact
adds only the mounts it was reviewed at, as a place to look for the volume.
`task_port.admit_task_setup` finds the folders again by identity through the
presets' admission, never by an earlier letter. Without a mount to look at, a
volume mounted only in a folder reads as offline there, as for a preset
([BUG-0474](BUGS.md#bug-0474)). The web registry keeps the started display paths
for wording only, and decides whether Edit setup is offered (`can_edit`): a started
Setup, no session running, paused or held, and no close in progress. That lets a
draft open; it is not eligibility to replace the task, and it can stay true briefly
while an execution start is in transition, until the new session is attached.

Task enumeration stays lightweight; `read_setup` returns one default/frozen
snapshot, keeping roots and options out of aggregate lists and small async
responses. The browser's serial pair coordinator uses ordinary independent starts
and never rolls back previously admitted rows. Plan task records keep the
workflow's exact `sync-plan` kind across the service and browser boundary;
database history is independent of task presentation cleanup.

The page adopts an admitted Plan, inventory or Plan-again start's exact task,
request and session identity before refreshing the task list and invalidates list
reads launched before admission. A newly observed session starts active and
unreleased; a late start receipt for an already observed session preserves its
newer state and release observations. A failed task-list observation cannot
restore the prior terminal presentation. Replacing a session stops its prior
observation before attaching the new one; old-session callbacks cannot update or
release its replacement. A session change implies execution only for the same
sync-plan request, so a fresh Plan request does not inherit execution state from a
retained review.

Picker ambiguity uses a non-startable continuation in the adapter's existing
bounded slot table ([BRIDGE](BRIDGE.md#slot-lifetime)). It keeps reviewed identity
and current mount ordering, accepts only an explicit indexed choice, then repeats
workflow admission before publishing a resolved slot. It introduces no application
receipt, session or durable activity.

#### Release and Close

A task-bound execution release supplies the record and any Terminal event for the
presented revision. Application settlement confirms the exact
task/Plan/committed selection/session/run binding and retains the
Dispatcher-owned immutable core result before any cleanup effect. The delivered
view is item-free and is never used to reconstruct that result. Capture is exact
and idempotent: a retry after partial cleanup can use the sealed terminal digest
and retained binding when Dispatcher custody is gone. A capture error performs no
release effect.

The release then confirms observer release, closes Dispatcher custody, retires the
exact runtime detail, and only then optionally retires the plan/task. These fixed
cleanup owners are independently idempotent or monotone. Terminal-session release
closes only the current delivery generation and does not mark the retained task for
retirement, and keeps its actual terminal headline: Plan review and captured execution review stay available, and only
explicit task close retires the card and remaining task/plan ownership. Execute
still requires an eligible uncommitted Plan. Explicit task Close instead reserves
retirement after any already-reserved follow-up transition settles. Execute
reserves that transition under the task condition before application work, so
Close-first refuses every Plan view, selection and execution consumer, while
Execute-first supersedes the planning session and makes its raced Close stale.
Neither condition is held across service, workflow, runtime, or Dispatcher work.

Fresh Plan again uses the same source-task reservation, so Close waits for its
new-task publication or failure before retiring the source. An exact retained
Plan-again response is resolved before source-task lookup, so it stays replayable
after the source closes without repeating location resolution, planning or native
work. Fresh intent never uses that exception: a retiring source or another source
transition is unavailable.

Busy close is an exact task/session cancellation request, then a close after
presentation and release. Canceling a scan or planning from its page is that same
request without the close, so the task keeps its Setup and bindings. A failed close
leaves the task unavailable to new Plan actions once retirement is sealed; exact
Close retry and the concurrent release/Close receipt convergence remain available.

The host verifies exact view types, session identity, positive integer sequences
and terminal result agreement. The browser cannot infer a terminal result from
progress, lifecycle alone or a Terminal event. The task list reports an active
session until successful release, so a page attaching through the list must read
and present its result. A failed render keeps the result for another attempt; a
failed release leaves the terminal revision readable. Acknowledging that revision
again after success is idempotent, and Close waits for acknowledgement even if the
terminal record is already in memory
([BRIDGE](BRIDGE.md#authoritative-task-snapshots)).

The application lifecycle repeats the same ordering for direct callers. A task
close claim excludes a later follow-up; a prior follow-up reservation makes close
wait without holding the lifecycle condition, then revalidate the exact session
after admission or rollback. Terminal validation seals retirement before physical
cleanup. An unconfirmed close failure abandons its reservation and leaves the plan
usable, while a confirmed cleanup failure keeps the task retirement-only for exact
Close retry. Follow-up refusal or rollback clears its start claim and restores the
released planning association and receipt truth. The durable owner-call contract
is: settlement may repeat exact-owner calls, but each exact physical transition and
observable effect occurs at most once; after failure or interruption the whole
cleanup sequence may repeat from current owner truth. Observer and runtime
detail/plan owners accept repeated exact-subject absence; Dispatcher close remains
strict, and only a sealed exact application settlement reads `SessionNotFound` as
custody already absent. Plan retirement uses one tolerant exact-token claim: a
retired token produces no new work, while active mutation and retirement remain
mutually exclusive. `TaskLifecycle.publish_start` requires a retained reviewed plan
when publishing task execution and records the original execution session
identity; once recorded, the task admits no other execution follow-up, whatever
inventory or integrity starts follow. Auxiliary Inventory/integrity publication
carries an existing plan association when present, without requiring one for
standalone Inventory. Plan publication deliberately does not wait for plan
retirement. Fresh service-minted plan request ids are not intentionally reused by
supported callers, so a live or retiring collision fails fast. The application
keeps only the exact association, terminal digest, settlement target and one
coarse single-flight claim: never physical-step acknowledgements or cursors, a
sink, stream, callback, observer thread, connection, delivery generation or bridge
response.

#### Closing several tasks

`close_tasks` proposes tasks by the session the page last saw. The registry
rechecks each in turn and closes only those that are safe to close, through the
same Close and drop path as a single one, so each slot frees only after its own
detach. A task is safe to close when all of these hold:

- its session is still the proposed one, or it still has none;
- no start, replacement, visibility change or other Close holds it;
- its session, if any, has ended and was released, and that outcome is settled;
- the outcome of an execution is settled too, even after a later Refresh has
  completed. An execution whose only finding was a mismatch counts as settled once
  a later Verify has cleared it;
- no standalone check of the task has left a file unanswered, whatever ran since;
- no scan or standalone check that ran lost its History audit without a later
  answer (`lost_inventory_audit`);
- no completed Inventory scan or comparison has left something unread since
  the last one that read the whole location. [Storage](#storage-scans)
  reports coverage within its result.

On either kind of task, a scan or standalone check that completes with a clean
audit answers a scan's lost audit. Only a standalone check that also took files
(`integrity` other than `not-run`) answers a check's lost audit. What that check
found counts separately. A canceled, failed or refused session answers neither.
Planning and a canceled scan count only as the current outcome. Replacement
still remembers every lost run audit (`run_degraded`).

The [card](DESKTOP_UI.md#findings-that-stand) can forget a scan's lost audit
after a canceled, failed or refused scan or check, miss an earlier check's lost
audit when built afresh from the task list, or still show an answered audit in
a check's warning while files remain unanswered.

`outcome_settled` in `workflows/views.py` decides what is settled. Nothing is
unless its recording and audit are clean, a canceled run included, because the
task may hold the only account of what it did. Beyond that:

- planning is settled only when canceled, as a completed plan awaits its review;
- a completed scan, execution or check is when its headline is success or
  all-noop, and so is a Verify that only took new baselines;
- a canceled session is when it had found nothing wrong: no partial result and no
  mismatched, modified or missing file. A check canceled while it reads files
  reports those it did not reach as canceled, hence an incomplete integrity. That
  does not say whether it had met an error, so it is not settled. One canceled
  while paused reports only the files it reached, so if all of those verified, it
  is settled.

An incomplete scan has not always left something unread. A junction, a link to a
folder or a cloud placeholder folder makes a scan incomplete too, as the scan does
not enter one, but nothing failed. `scan_left_unread` in `workflows/inventory.py`
decides, over the whole scan result, as each scan is recorded:

| What an incomplete scan warned of | Unread |
| --- | --- |
| A folder it could not list, an entry it was refused or got an error for, a root or volume it could not reach | Yes |
| An entry it listed and could not find a moment later (`disappeared`) | Yes: its state is unknown |
| A path it was asked for and found absent (`disappeared`) | No: that is the answer |
| A name, size or time it cannot represent, or an entry that is neither a file nor a folder | Yes: the inventory lacks it |
| A file it was asked for whose former parent folder is now a file (`unknown_type`) | Yes, until a whole-location Refresh |
| Names that differ only in case | Yes: the inventory cannot tell them apart |
| A folder it had already met under another path (`duplicate_identity`) | Yes: it did not enter it there |
| Hard links of one file (`duplicate_identity`, `multi_link`) | No: each was recorded |
| One of Windows' own folders at the root of the volume, or anything beneath it, that Windows denied | No: see below |
| A junction, other link or cloud placeholder | No |

An incomplete scan with no warning that accounts for it counts as unread, and so
does a completed one whose details are gone. Warnings are never cut short: a scan
over their limit is refused.

Windows keeps some folders at the root of a drive for itself, and denies them or
the folders of other accounts beneath them. A scan of a volume's root is not unread
for these: `System Volume Information`, `$RECYCLE.BIN`, `WindowsApps`, `WpSystem`,
`Recovery`, `Config.Msi`, and the folders a disk check leaves, `found.000` to
`found.999`. The list is fixed, and case does not matter. Only a denial (Windows
error 5) is excused; any other failure there counts, and so does a denied path that
the scan was asked for by name. The scan itself stays incomplete and still reports
the folder, so planning and recording withhold what they did before.

The same names anywhere else count as unread, also directly under a location that is
not the root of its volume. These cases are known and left as they are, so a scan that
is denied one of them still shows as incomplete:

- `WindowsApps` under `Program Files`, and `WpSystem` or `ModifiableWindowsApps` there
  if Windows denies them;
- folders inside `Windows`, such as `System32\config`, `CSC`, `Prefetch` and `Temp`;
- protected folders under a user profile, and the profiles of other accounts;
- `PerfLogs` at the root of the system drive.

So an Inventory scan of the system drive root still counts as unread,
and a bulk close keeps its task.

The page reads three of the facts the recheck uses; a lost inventory audit is not one
of them. `scan_unread` and
`check_unanswered` are about the task: they are on every row of `list_tasks` and in
the reply to `release_terminal_session`. Only the release of a completed scan
changes `scan_unread`; the scans of planning and of a check do not.
`check_unanswered` says that a standalone check has left a file unanswered. The
release of a check changes it, and so does a new inventory view, so the reply to
Acknowledge or Restore carries it too. `mismatch_cleared` is in the execution
summary, where a change advances `execution_revision`, on every row of `list_tasks`
and in the reply to a release.

Everything else is kept, and so is every case in doubt. Being kept does not mean
that the task needs an action, and its own Close still works.

For its standalone checks a task remembers the files that still need an answer, not
the last check. A check whose outcome is not settled adds the files it did not find
sound, and only a later check that completed with a settled outcome answers any,
each file for itself: a check of other files answers nothing, and two checks of one
file each answer both. `unanswered_after_check` in `workflows/views.py` decides as
each check is released, by path without regard to case:

| What a check left behind | What answers it |
| --- | --- |
| A Verify found the file mismatched, modified or missing | A Verify that finds it verified. A Baseline or Rebaseline accepts the bytes unchecked, so it needs a Verify after it |
| It could not read or judge the file, or a Baseline or Rebaseline found it changed or gone | A Verify, Baseline or Rebaseline that verifies it or takes its baseline |
| It failed, or was canceled and reported a file it did not find sound: every file it was asked for and did not find sound | The same, file by file, or the same check again |
| It lost its recording: every file it was asked for, except those it found mismatched, modified or missing | The same |

A check that never ran, or had nothing to baseline, adds and answers nothing. Nor does
one whose canceled outcome is settled, even for the files it verified: one canceled
while it reads files reports the rest as canceled, so it is not settled, but one
canceled while paused reports only the files it had reached.

A file that is gone can never be verified, so the inventory answers for it once the
user has: when the task's next inventory view shows it acknowledged as missing, no
longer listed, or replaced by a folder (`unanswered_in_inventory`). That a scan finds
it missing or changed is no answer, and Restore does not bring a finding back. A file
that a sync moved is still owed, at its new path. A link or cloud placeholder that a
check could not judge is not owed, as no check can, unless a Verify had found the file
different before. Each file is remembered with the ledger instance its check ran on, and
only a view of that same ledger answers for it: after a restore the restored rows
answer for nothing that was found before, however many views follow. A check still does,
as it reads the file, and what one finds on the restored ledger is that ledger's. After
such a restore two tasks are left only their own Close: one that owes a file which is
gone and which the restored ledger does not list, and one whose view was already read
from the replaced ledger, as every action on that view is then refused.

A file acknowledged as missing also leaves the selection as the view is built, so that
a check of the other selected files can settle and answer for them. It stays unselected
after Restore, and when a later scan finds it again.

An execution's mismatch is judged apart, as a whole. One later Verify must have
completed with a settled outcome and verified every file the execution found
mismatched, whatever its scope: those files, the whole location or Verify copied. The
registry asks `verify_clears_mismatch` in `workflows/views.py` as the Verify is
released; it compares by path the results that workflows retain of both runs. A later
Refresh does not undo it, but a check that finds a new mismatch in any file reopens
the execution's finding, so its files need one more clean Verify.

A Verify of other files or one canceled part way clears nothing. Nor does a
Rebaseline by itself, as it accepts the bytes unchecked, but a Verify after it
compares against those accepted bytes and clears the mismatch. Nothing but the
mismatch is cleared: an execution that failed, was partial or refused, lost its
recording or audit, or did not judge every file in its own verification is kept
whatever a later Verify finds.

The recheck and the claim share one hold of the task condition, so a replacement
or an attached start either finds the task taken or has it kept. A start of a
blank task is claimed in the lifecycle shortly before it attaches to the registry,
and a close cannot see it in that window. Then either the start wins and the
answer for the task is `failed`, or the start is refused and the task closes, or
both fail and the blank task stays usable.

A bulk close cancels nothing and waits for no session to start or end: such a
task is kept. Shutdown keeps the tasks it has not reached, and one it overtakes
between the claim and the close answers `failed`. One failed close leaves the
others unaffected. A definite refusal to save before cleanup restores the
task's earlier actions. An uncertain save directs the user to reopen the
app. Once cleanup has started, an ended task is left only its own Close.

#### Reopening saved tasks

After database adoption and before the host opens commands,
`TaskRegistry.restore_tasks` fills its reserved rail from the service's
recovery records. The lifecycle counts each restored effect against the
same 127 ordinary slots and one replacement slot. For Setup alone it creates no command
receipt, session, delivery, terminal, plan or selection. Validated Sync
options distinguish Sync from Inventory even when the last session was
a scan or integrity check. Setup shows folder names without a mount.
Edit setup and replacement admit saved locations afresh.

Browse restores the submitted card as text, including the recording
switch on comparisons. Preserve its spelling even if the drive is
gone. Do not resolve the saved paths, consult recents, recover a
snapshot or reconcile the old attempt against History. The user can
start either card with the previous session id as replacement identity.
A failed save leaves the old Setup or result available. Persist Close
before dropping a live snapshot. A restored replacement awaiting
cleanup offers only Close.

For an eligible held session, bind the original request and session to
the task and restore observation without submitting. Rebuild the committed
review on demand. Selecting a task or explicitly releasing it opens its
input once. Resume all opens eligible inputs even on unvisited tabs.
Before opening inputs, single and bulk Resume capture the dispatcher's
current resume generation through the task port. Close blocks release
and Stay advances the generation. A delayed request cannot release a hold from that
decision. Only a new Resume can do so.
When a previous opening did not finish, wait for Open anyway and skip
that task in Resume all. Stop can withdraw a never-started admission
without opening it, including one whose previous load died.

One task owns its opening until the handler returns. Other individual
requests for its input wait on that task alone. Resume all passes an
opening already in progress and counts only loaded sessions at release.
Its result counts the tasks still opening then, which stay paused.
The service rebuilds the checkpoint and review privately. Only the same
live task generation and held admission can install progress, results,
selection, caches and views. Resume and Stop omit the review. A sibling
save can finish during decoding without changing the opening task.
If the current Inventory exceeds its read or projection limit while
opening a saved integrity review, refuse the review and clear that
opening mark. The saved attempt remains eligible for Resume all.

Exit preparation counts the durable hold or pause immediately. Confirmed
close signals opening handlers to abandon work at reconstruction checkpoints.
The host still drains handlers before releasing the store. Clean abandonment
clears the opening mark if the same saved input remains current.

For a started Sync or integrity pause, the dispatcher first excludes unopened
continuations from the atomic cancellation of the other sessions. Stop
all then opens, cancels and waits for settlement of each excluded session
in order. An interrupted opening stays paused until Open anyway. Individual
Stop and Close also need the original results before canceling a started
run. A rejected continuation returns to interrupted Setup without a new
terminal result. The page rereads the list when the old session disappears.
Loaded items populate the execution review or the ordinary integrity
overlay directly. Only subsequent work produces new History events.
Once an integrity selection is frozen, show results against the matching
row id and result path only. A replacement row at the same name inherits
neither selection nor result. A removed row still has its item in History.

Ready and interrupted tasks can be edited or replaced. The latter has
no session to stop, resume or settle. Retry uses the original Setup even
after an auxiliary check. A failed read or conflicting identity withholds
both actions. A predecessor still awaiting cleanup remains Close-only.
Bulk Close skips restored tasks. Individual Close retires the exact
saved identity before detaching and freeing its slot, sharing the
null-session Close receipt with the blank-task path. A definite save
refusal keeps the previous actions. An uncertain save requires reopening.

#### Replacing a task

`TaskRegistry.start_replacement` (M2-B9b, the `replace_task` command) starts a new
task in place of a finished one, either from that task's Setup record (Retry) or
from an edited draft, and then closes the finished one. It is one more flavour of
the one start path and claims its slot through `TaskLifecycle.begin_task_replacement`.

A task can be replaced when it is listed with a Setup record, its latest session
is the one the request names, has a terminal record and is released, and nothing
else holds it: no other start, unresolved execution, visibility change or Close,
and no listed task that already replaced it. The lifecycle checks its own
association again when it takes the slot. A session that is running, paused, held
or queued therefore refuses. This is not `can_edit`, which only opens a draft.

A [reopened task](#reopening-saved-tasks) instead requires its saved prior
session id and ready or interrupted state. The same reservation, fresh admission, run
link and retention rules apply. Plan again from this Setup and Full scan
use replacement. No plan needs retirement and there is no session to drain.

The registry fixes what happens to the old task when it reserves it, from two
facts the task noted of its own runs. For an unresolved admission on
reopening, a matching History terminal supplies the same facts. Item
pruning cannot change them. An interrupted attempt retains its predecessor
tab for the missing audit and leaves the last proven run link unchanged.

| The old task | What happens to it | `run_token` |
| --- | --- | --- |
| Nothing it did was a run | closed | its own predecessor's, or null |
| It ran, and every run's audit is ok | closed | its last run |
| It ran, and any run's audit is degraded | kept, reason `audit-degraded` | its last run |

For Previous run, a run is an execution, scan or integrity session that ended with disposition
`ran`. Planning is not one, whatever its audit, and neither is a canceled scan
nor a session canceled or refused before it started; a scan that failed is one.
The last run is the task's execution once that ran, whatever checks or scans
followed it, and otherwise the latest run. A canceled Refresh, or a check
canceled before it started, after a run therefore neither replaces that run's
link nor clears its degraded audit.
Save whether that link names an execution that ran. For an older Sync
record without that fact, use the previous run's activity only to decide
link priority. Preserve the previous link when its row is missing.
Through tasks that never ran the token is passed on, so the link always names the
last run in the chain.

The registry notes both facts (`last_run_token`, `run_degraded`) once, as it
releases a session and from that session's own terminal record; the second never
clears. They own only what a replacement needs to know of the task's whole past.
The execution summary owns what the execution did, and the ordinary integrity
result what the latest check did; either may be replaced or dropped for display
without changing a route.

Effects keep this order, so a refusal at any step leaves the old task's review,
selection, session and slot as they were:

1. An equal command id returns the retained start before the old task is looked
   up. A repeat that arrives while the first is still preparing waits for it.
2. The old task's transition is reserved, as Plan again reserves it: other starts
   are refused and Close waits.
3. A plan in review whose selection the user changed is not discarded without
   `accept_loss`; the answer is `confirmation-required`.
4. Options and folders are admitted afresh.
5. The lifecycle claims the new task's slot.
6. The new task owns its provisional delivery state and its one start response.
7. After attachment the desktop saves the successor and the old task's
   disposition in one transaction. A refusal preserves the review and
   selection. Only acceptance permits retirement of the old plan. A task
   awaiting that cleanup can only be closed.
8. The new task is published directly after the old one in the list, with its
   predecessor record.
9. The old task takes the ordinary Close and drop path, tombstone included. If
   that fails, the start still stands: both tasks stay, the reason becomes
   `close-failed`, and only Close works on the old one.

The child keeps the predecessor task, session and run token. While the
old task remains listed, its disposition determines the reason shown.

For [History navigation](HISTORY.md#related-desktop-runs) the desktop
also carries the originating task id through every replacement and
follow-up session. A separate Plan again task starts its own family.
Before submitting to the dispatcher, the service reads the origin once
under the saved task lock. It passes that same value to the synchronous
audit factory through the runtime and to the recovery write after
attachment. The runtime clears the submission context on return or
refusal. A reopened held or paused session supplies the origin from
its saved task.

The registry owns a single ordered sequence of task ids. It starts with
the saved ids. A new shell or Plan again reserves a place at the end.
A replacement reserves the place immediately after its predecessor.
Publication leaves the order intact. Refusal removes only the new
reservation and detach removes only the departing task. The list shows
published tasks in this order. A save uses the same sequence for admitted
tasks, skipping drafts and refusing to drop a saved id it cannot place.
Release saves the run facts on the existing row. If this save fails,
the result remains visible and the durable attempt stays unresolved.
The next successful transaction carries the known facts forward.

One limit: the retained reply to `replace_task` lives only as long as the task it
started. If the old task was kept for its audit and the new one has since closed, an
exact replay of that command finds neither a reply nor a listed replacement, and
starts another one. The page never resends the command, and `plan_again` has the
same property.

#### Admission capacity and command retention

The application admits at most 128 active desktop task effects before invoking a
delivery factory or lower application work. One count covers listed and closing
tasks. With 127 in use an ordinary new task (New task, Plan again, a batch pair) is
refused as `task_slot_reserved` and a replacement is admitted; with all 128 in use
both are refused as `task_capacity`. A task whose creation or first start
succeeded keeps its slot through any later refused start. A replacement that closes the old task needs the last slot only
until that task is detached; one that keeps it holds the slot until a Close.
Independently, the adapter keeps at
most 48 task-owned inventory command entries (Refresh, integrity and visibility,
including their failures) and at most two task start and execution entries per
task (Setup plan or inventory start, Plan again or a replacement, then one execution) under
the task bound, retiring task-associated entries with their tasks, and one
shared population of 48 shell/session close-response tombstones with
least-recently-used eviction. Start responses therefore total at most 304
(2 × 128 + 48). These are exact count bounds (a closing task's entries
retire at detach, before its application slot frees) and make no retained-byte
or whole-runtime memory claim. They bound transport: no start is refused on
memory.
Refresh reserves inventory command capacity before claiming or scanning (the
refusal text is in [BRIDGE](BRIDGE.md#fixed-errors)). This adds no per-task scan
cap and does not change Plan's single execution follow-up. Decoupling settled
command-result retention from task lifetime is proposed in
[M2_PLAN](M2_PLAN.md); it must preserve unresolved original-outcome recovery and
prevent replay after retirement. M1 keeps the existing bound.

#### Failed starts and partial admission

Failed single-flight starts retain only a failure code from the closed set
`_START_FAILURES` in `drain.py`. Every participant and retained failure replay receives a fresh fixed
exception without chaining; the initiating exception and any domain-cleanup
failure, including message, type, traceback, cause, context, and attached graph,
never enter adapter state.
A failed host reattachment retires the private exception graph, discards
the unadmitted view, invalidates its callbacks and reports a fixed
observation conflict or a fresh `KeyboardInterrupt` on interruption.
The adapter has no direct unsubscribe or domain cleanup authority.

The application admission token owns the exact partial-admission liabilities:
session association, detail installation, observer adoption or stream
retirement, and dispatcher publication after attachment. A coarse single-flight
claim excludes concurrent rollback for the same exact admission. Physical work
runs outside the lifecycle condition; after failure or interruption, cleanup
abandons the claim and a retry may replay the whole fixed cleanup sequence from
current owner truth. Calls may repeat, while completed observable effects remain
unique. Initiating and cleanup exception graphs are retired before a fixed
failure escapes. The service's ordinary path-refusal wrapper likewise clears
the workflow validation graph before raising the existing unchained
`SyncPathInputError`; bridge and host code retain only their final adapter
failure frame.

The [dispatcher](DISPATCHER.md) owns rollback before acceptance. Desktop
task admission binds the task, request and session before the first event.
Losing service publication after that point leaves the original admission
in force. The desktop never resubmits the operation to recover its reply.

### Session observation and task snapshots

The CLI and desktop opt into [live custody notices](DISPATCHER.md#events-and-subscription)
through `SessionObservationSink`. The observer delivers them on the same
thread as events. The CLI writes a [wait line](COMMANDLINE.md#machine-output)
and the desktop checks the task generation before updating its snapshot.
Other sinks keep their ordinary event and record delivery.

The web registry binds a sink to each task generation before Dispatcher admission.
Under the task condition it reduces each accepted observation with
`web/task_snapshot.py` and updates review facts. A snapshot read may wait for a
revision change; concurrent readers see independent copies and never delay the
producer. Shutdown retires generations and wakes waiting readers before service
observer release. The import contract `Web task drain cannot reach domain
lifecycle owners` forbids direct and indirect paths from `web/drain.py` to
Dispatcher, the service, lifecycle aggregate and `SessionObserver`.

`SessionObserver` reports the current lifecycle through `TaskObservationSink`
when resubscribing after stream exhaustion. It does so before reducing the
available tail. For that sink alone it also reports the stream's audit-degraded
fact once: at subscription and after each delivered event. Until it sees
the fact, its wait for the next event times out
after 1 s, an intended detection interval rather than a latency bound, only to
check it again; it then waits without a timeout. Other observers, the CLI's
included, always wait without one. The task generation guard of `recover`
also discards a late report, and [BRIDGE](BRIDGE.md#authoritative-task-snapshots)
owns the displayed field. An observer failure before the terminal record signals loss, wakes
readers and leaves
a failed subscription eligible for one reattachment attempt per later read.
Only that host failure triggers reattachment. Losing a browser reply
requires a fresh snapshot read. [BRIDGE](BRIDGE.md) owns transport and
adoption. [PRESENTATION](PRESENTATION.md) owns item windows and details.

`SessionObserver.observe(session_id, sink)` does a synchronous
get-before-subscribe check, returns an already-terminal view without opening a
stream, and otherwise forwards primitive session event and record views to the
sink; the desktop sink also receives the recovered lifecycle and a
session-specific failure signal. Its worker blocks on `EventStream.next()` without
polling, recovers an ejected stream from the first undelivered sequence, and never
exposes the raw stream. Any worker `BaseException`, including stream-close failure,
retains only a Boolean, and `wait()` raises a fresh fixed `RuntimeError` without
chaining or invoking `threading.excepthook`. Each observation keeps only its
current stream; recovery temporarily owns the previous stream and its replacement,
then closes and releases the retired one without accumulating a history. Stop,
observation identity and replacement adoption share the observer lock. Cleanup
snapshots current streams under that lock, while every stream close and worker join
runs outside it. Every snapshotted stream gets an independent close attempt even
if an earlier close raises `BaseException`; cleanup still joins and retires all
stopped observations before exposing one fresh fixed unchained failure. A stream
still live after a failed close keeps the observation only through the existing
bounded join-timeout retry. `SessionObserver.close()` retires its completed
snapshot and loop alias before raising a fresh fixed cleanup error. An unexpected
ordinary join failure follows that path; an unexpected join `KeyboardInterrupt`,
`SystemExit` or `GeneratorExit` becomes a fresh fixed `KeyboardInterrupt`, and a
join timeout stays a fresh fixed `TimeoutError`. Stopped observations are always
retired; only live ones remain for retry. Adoption closes an offer it cannot keep
and returns no rollback or cleanup capability; an accepted subscription can be
released only through `SessionObserver`. Neither `TaskLifecycle` nor an adapter
holds observer cleanup authority.

Reobservation uses an explicit positive first-desired-sequence seam. A task-bound
plan start transfers its factory-created sink directly to the service observer
during admission; direct CLI starts stay session-oriented and observe afterward.
In both forms the sink is excluded from receipt identity, and attach failure or a
shutdown race rolls back the unpublished application liabilities and starts no
work. Unsubscribe delegates only to the service observer, which closes the current
stream before joining its worker; a racing replacement is either included in that
cleanup or rejected and closed by the worker.

#### Execution overlay

For a Plan execution, the same task owner also keeps one adapter execution epoch.
The epoch is armed inside the application delivery factory before its sink is
returned, so a synchronous first event cannot precede overlay state. Admission
failure restores the existing released-plan delivery and its prior execution
state; successful publication binds the epoch to the exact execution session.
Re-observation changes delivery generation but retains compact execution facts
and visible Gap history. Equal compact replays are idempotent; a conflicting
fact for the same operation and axis is an observation conflict. Operation and
automatic linked-verification maps are separate and each admits identities only
from the projection's immutable operation mapping.

Within each execution or ordinary Inventory check, equal compact results
share one private value. Item identities and paths stay in their own maps.
Replies copy each result. Reopening a pause seeds the same lookup used by
subsequent events. Release discards the lookup and keeps the execution
maps. Ordinary checks rebuild their shared values from the terminal items
during reconciliation. A failed follow-up restores the prior delivery
with its shared results intact.

Terminal-session release captures the workflow review through the lifecycle
owner, then the adapter reads and installs its item-free retained summary before
publishing release locally. This step retains the terminal filesystem,
integrity, recording, audit, disposition, cancellation, phase, byte, error,
recording-issue and omission axes, the failed and disk-capacity counts, and the
location-only trash context. For an unrun refused execution, capture also
retains the bounded refusal origin and distinct preflight codes from the
existing execution details before those session details are retired; BRIDGE
owns its wire disclosure. It does not scan trash, infer an item count, or
clear transport-loss history. Explicit task Close retires both the task and
adapter overlay through the existing owner path.

The adapter also projects `started_at` and `ended_at` from its retained
terminal `SessionRecordView` only when that record belongs to the current
execution session and the retained result is present. This adds no workflow
summary field or durable state. A terminal execution with no start retains a
null start and its actual completion time.

Summary decoration is centralized in `TaskRegistry`; open, view updates,
selection/highlight mutations and their conflict/no-op results therefore expose
one exact execution shape without changing `PlanReviewState`. Window and detail
reads snapshot task, session, delivery generation, Plan view revision and
execution revision while holding the task owner, perform workflow and ledger
reads after releasing it, then require the exact snapshot for retained review.
Pre-execution windows avoid the ledger. Live Sync windows read committed
evidence for their operation ids under the committed Plan and execution
binding. They recheck the session, generation, view and live status, then
use the latest compact overlay. Live Integrity windows check the ledger
instance and match row and path within the location. A stale snapshot
returns a typed conflict and never combines old Plan structure with newer
execution facts.

`interfaces/web/_exception_graph.py` intentionally keeps the small
exception-retirement operation adapter-local, because the interface import law
bars core and the drain contract bars lifecycle owners. Do not relax either
boundary to deduplicate it; reconsider a neutral owner only if another interface
consumer needs the operation.

### Settings and result classification

The runtime owns `SemanticSettingsStore`; the service accepts optional
keyword-only `settings_path` but imports no database package. Its default is
`settings.json` beside the selected ledger. `read_semantic_settings()` and
`commit_semantic_settings(SemanticSettingsPatchView)` expose only primitive
workflow views: filters, deletion policy, trash-on-update, preservation
booleans, and source-casing propagation. The patch also supports the automatic
verification default and individual creation-time/ACL switches. A partial patch
preserves omitted fields. Public view construction requires exact booleans, tuple-of-string
filters, a supported deletion value, and the correct preservation view, so an
invalid patch cannot poison the atomic settings file.
The currently active `start_plan(..., deletion_policy=None)` captures the
complete stored snapshot once; an explicit deletion override changes only that
plan, and review exposes the complete frozen snapshot while commit/execution
never reread settings. Desktop Setup uses the same backend canonicalization: the bridge
submits one complete raw Setup value and freezes only the backend-derived
canonical snapshot. ADS is projected unavailable/off and mirror has no desktop
control. Linked verification prepopulates from the persisted default (initially
off) and freezes with that task. `commit_setup_defaults()` applies only explicit
dirty fields and returns canonical `SetupOptionsView`; it preserves stored ADS
while projecting ADS off to the desktop. Plan semantic-review views and CLI
verification behavior retain their existing contracts. Setup
leaves global settings unchanged; exact Setup fields
remain bridge authority.

`classify_result(OperationResultView)` returns a primitive
`ResultClassificationView` containing the workflow-owned headline and the
independent filesystem, integrity, recording, audit, disposition, and
cancellation values. The CLI
uses only that headline for its numeric exit and continues rendering every
secondary axis. It never rebuilds domain lists by attribute shape or parses a
diagnostic string.

### Service shutdown

Shutdown closes all observer streams and joins all observer threads before
dispatcher shutdown, then closes the workflow runtime last so audit finalization
cannot reach a closed history store. A join timeout keeps the unjoined observation
and makes the service close fail; a later close retries that join, and cached
success is unavailable until it completes. The service converts any observer close
exception to one ordinary/interrupted Boolean before dispatcher and runtime
shutdown, clears its traceback/cause/context without formatting it, then raises a
fresh fixed `RuntimeError` or `KeyboardInterrupt` in the same category. If
dispatcher shutdown reaches its deadline with unfinished custody or observer work,
the service leaves the runtime open and a later `close()` retries. A complete
dispatcher result is cached, but the overall close is final only after runtime
dependency closure also succeeds; a dependency-close exception keeps its store and
a later serialized `close()` retries that step without repeating dispatcher
shutdown. The runtime serializes its own store-close attempt too, so a concurrent
caller cannot return success before an earlier close fails. Once the first attempt
begins, the domain facade rejects new starts,
plan/selection/settings/inventory/history access, mutations and new observation,
even while dependencies stay open for settlement. Session status, control,
unsubscribe/wait, explicit session close and the shutdown retry remain available
for cleanup.

## Desktop host, package, and release criteria

### Launch and installation

Windows shell grouping uses the stable process AppUserModelID
`NamiSync.Desktop`, set before native window creation. This is independent of
sync-task IDs, package version, data directory and the existing instance mutex.
The host passes the packaged reviewed full-color ICO to pywebview for the
taskbar and Alt+Tab; the extended caption no longer draws the icon or title.
Portable executables embed the same artifact. No shortcut,
registry installation or elevated launch is required to establish this identity.

The task registry exposes only active display progress to a desktop worker.
It captures the first live terminal record's focus epoch and time, publishing
attention only once the corresponding start is committed. A repair read,
reopened review or saved pause supplies no completion. WinForms activation
invalidates pending attention. The worker samples outside the feedback lock
and alone owns the taskbar COM interface and flash calls. Closing signals
the worker without waiting for Explorer. See [taskbar behavior](DESKTOP_UI.md#taskbar).

Completion notifications are optional. The per-user switch is the desktop's
own `HKCU\Software\Classes\AppUserModelId\<id>` key with only a
`DisplayName` of `NamiSync`. Turning off removes it. No registration writes
occur while off. A conflicting registration is left alone. Production
uses `NamiSync.Desktop`, including custom data roots, and development uses
`NamiSync.Development.Desktop`. The selected kinds persist separately in
`notifications.json` under the data root. They never enter workflow settings.

Only an individual banner uses the admitted task's Setup folder labels.
Take them on publication, even if the run finished before its start
receipt. The worker shortens long labels, makes layout controls visible
and escapes XML. Merging results drops the labels. The optional automatic
verification alert follows the live Sync phase event and the existing
verification-entry latch. Eligibility is sampled on first delivery, which
can include an unseen event buffered across observer reattachment. Restored
progress and terminal repair reads produce no phase alert. It has no
taskbar effect. A selected final
result supersedes a transition for the same session in the open group.
Only that group keeps session IDs for matching, bounded like the counters.
A late receipt becomes eligible
on publication, without backdating an open banner group. The worker keeps one pending and
one due summary, coalescing overdue counts if Windows stalls. Counters
saturate at 999+. An independent worker rechecks focus and opt-in before
WinRT delivery. Windows policy can suppress the banner. No automatic retry,
activation service or click callback is installed. A callback would need
to survive delivery and race shutdown of the native window.

NamiSync has one GUI implementation and two correctly classified Windows entry-point families. `namisync` and `python -m namisync` are console entry points; without a subcommand they show usage and direct the user to `namisync-gui`. `namisync-gui` is a GUI entry point and does not retain a console window. `interfaces/launcher.py` owns `main(argv=None)` and `gui_main(argv=None)`; CLI work must not import pywebview. The GUI launcher resolves the local application paths before importing the web host.

GUI arguments are closed: no arguments or one absolute local `--data-dir PATH` (including equals spelling). Unknown/positional/repeated/missing arguments and relative or non-local paths fail before directory creation, mutex acquisition, logging, or pywebview import. A dependency-free Win32 `MessageBoxW` reporter with caption `NamiSync - Startup Error` shows actionable startup failures when no console exists. Logging records failures once available; a second-instance activation is the settled non-error case. The holder takes its mutex before it creates and shows its window, so a second launch polls for a shown window for about two seconds and foregrounds it once it is shown. A window found but not shown counts as none: the window is hidden as its holder closes, and restoring it would show the dying window again, so a second launch never restores or foregrounds a hidden window. It restores the window first only when it is minimized; any other window is only foregrounded, because restoring would un-maximize a maximized window and would show one its holder hid after the check (a minimized window hidden in that instant is the remaining case). If no shown window appears it asks for the mutex once more and starts as the primary when the holder has exited meanwhile; otherwise the holder is still starting or closing (its window not yet shown, hidden or already gone), and it reports "Another NamiSync is starting or closing. Wait for it to finish, then try again."

If a shown window fails authentication, the second launch leaves it alone
and advises closing NamiSync normally before retrying. A foreground refusal
suggests Alt+Tab. Other activation errors suggest waiting and retrying.
These secondary launches take no ownership.

CLI and GUI arguments share the dependency-free `interfaces/command_ingress.py`
admission: the complete vector may contain at most 65,536 UTF-8 bytes, including
one separator byte between arguments. Non-exact strings, malformed Unicode and
the first byte above that bound receive `Invalid command request.` without
reflecting input. GUI admission precedes `Path`/`GuiArguments` construction for
both data-dir spellings and reports the same usage refusal through its native
startup reporter, before app paths or the desktop host are imported.

All desktop entry points reach the same host admission. Before singleton
activation, directory leases, logging or browser and bridge construction, the
host queries the primary Windows process token and admits only standard medium
integrity with no token elevation. A refused or unavailable token check uses
the native startup reporter, returns exit status 1 and directs the user to
reopen NamiSync normally. The console launcher follows its own command path.
[DEFENSE.md](DEFENSE.md#21-supported-environment-and-trusted-computing-base)
owns the authority boundary.

The portable desktop stack uses CPython 3.15.2 on Windows 11 x64, `pywebview==6.2.1`, `pythonnet==3.2.1`, and Bottle 0.13.4. NamiSync supports the tested pythonnet netfx route and refuses a conflicting `PYTHONNET_RUNTIME`. A change affecting pywebview, pythonnet, clr_loader, or return transport reruns the relevant native reality and hostile-text checks.

The window's native return adapter consumes a one-shot marker from the bridge's
existing document generation after command processing. It contains obsolete
pywebview JavaScript callback failures across reload without canceling or
repeating command effects. A confirmed renderer or browser exit also releases
script delivery to the dead page so native return workers can exit. Other
evaluation failures remain visible and handler custody waits for true worker exit.
[BRIDGE.md](BRIDGE.md#current-envelopes-and-admission) owns the precise containment
boundary and its race limitation. It also protects the small admission return
for asynchronous commands; asynchronous completion does not remove that race.

The native bridge separates admission from completion only for commands whose
`CommandSpec` selects the small asynchronous work class
([BRIDGE](BRIDGE.md#small-asynchronous-native-commands)); custom commands and
ordinary Python dispatch stay synchronous. The host binds the dispatcher to its
existing DocumentChannel after construction. A genuine document replacement
permanently retires command and completion delivery for this window, while
admitted handlers continue through their existing task/session owners. Close
rejects new admission, wakes snapshot readers and retires completion delivery
before waiting for both native and command workers. A bounded wait failure leaves
shutdown retryable and cannot close the service under live work.

One immutable `AppPaths` resolves all GUI artifacts. Only the frozen (PyInstaller) release uses `%LOCALAPPDATA%\NamiSync`; every other run, including `namisync-gui` from the source tree, defaults to `%LOCALAPPDATA%\NamiSync-Development` with the same layout, so reaching the live root takes an explicit `--data-dir`. Tests inject an isolated root, including for every headed test, and the [suite guard](TESTS.md#live-data-guard) refuses the file, database and directory operations that would change it. The root contains ledger/history databases, settings and UI state, logs, and WebView2 storage. The data-dir override is application composition input only: it is never browser supplied or persisted as session authority. Pywebview uses private mode and the explicit root-local WebView2 storage path.

`namisync/version.py` is dependency-free and owns the single product/distribution `VERSION`; package metadata, runtime, About, and logging agree on it. `NICKNAME` may be human-facing but is never compatibility, schema, filename, mutex, or protocol authority. License declarations travel with package metadata. About also packages the existing GPL and a reviewed current Windows dependency/asset notice corpus as local inert text, with version/source attribution. The corpus includes embedded JavaScript, native compatibility assemblies and source-derived Fluent tokens. Dependency/asset changes require reviewing affected source/hash witnesses. Separately installed runtimes and development packages are excluded from About. The portable distribution exports these records with Python/freezer/embedded-component supplements and corresponding-source directions; [TOOLS](TOOLS.md#distribution-preparation) owns that build-time corpus and provenance.

Before resolving `--data-dir`, `AppPaths` checks the Windows spelling
with the same core helper as the CLI database options. A component ending
in a dot or space fails before directory creation. Extended drive paths
use the ordinary spelling for desktop identity and artifacts.

### Logging and host startup

GUI logging is standard-library-only and configured before pywebview import. It
eagerly opens `logs/namisync.log` with a UTF-8 `RotatingFileHandler`, 5 MiB
maximum, five backups, and `backslashreplace`. The one shared handler serves the
non-propagating `namisync` and `pywebview` loggers at INFO and neither configures
nor mutates the root logger. It is idempotent, installs one wrapper each for
`sys.excepthook` and `threading.excepthook`, and uses UTC millisecond records with
level, PID, thread, logger, and message. It records startup/runtime version facts
and typed stable diagnostics without formatting raw bridge bodies, returned domain
objects, settings, filenames, or paths. Tracebacks and external errors can still
contain paths, so logs require review before sharing. Log failure never changes
operational, ledger, history, or shutdown truth; normal finalization logs then
calls `logging.shutdown()`.

The host acquires fixed instance identity before logging or webview import and
prepares the renderer before service/window composition. The service opens no
database until asked, so the task registry, UI state, commands and window are
composed before any database work. That work runs on one non-daemon worker started
just before WebView2 starts, overlapping its initialization, in this order: it
validates the database pair, then initializes a fresh one, migrates an older one,
or completes one with a database missing before pinning both files, then adopts
both databases and validates the pair live through them instead of classifying it
cold again, so the first command after opening neither classifies the pair nor
adopts it ([DATABASE](DATABASE.md#runtime-reader-ownership-and-admission-diagnostics)).
The page shows the startup notice (below) meanwhile, and only the bootstrap
readiness commands are admitted until the databases are ready and readiness opens.
A close requested during the work is vetoed as during any startup and honoured
after it, and the notice says so; a close after a document replacement waits for
the worker before closing the service, and final cleanup joins the worker before
closing the service or releasing the instance mutex.

A database refusal or failure is kept for the dialog; once the page has loaded it
closes the window through the startup refusal path, and the pair is finalized
before the startup dialog shows its unchanged text. If the page never loads, the
window stays blank and refuses to close. The desktop announces a migration only in
its log, as `startup.databases_migrated` with the migrated roles and source
versions and no paths, and a created database as
`startup.database_created role=<role> reason=missing`; the backups sit beside the
databases under the name DATABASE documents, and the startup notice names only the
phase. The host binds its loopback origin once after renderer-checked
initialization, and snapshots the bridge mapping before exposing the page. Startup
refusal performs only the applicable owner-bound teardown and keeps the initiating
diagnosis. Every post-logging failure records typed `startup.failed` before final
cleanup. That record is the one exception to the no-paths rule: it keeps the
exception with its message, which for a database refusal names the database paths
and the recovery direction shown in the startup dialog, so both can be read again
after the dialog is dismissed. An ordinary startup records no filenames or paths.

The startup notice (M2-B21 O2b) shows on every start, for all database work however
brief, with no reveal delay. It is static hidden markup in `index.html`; on the
first loaded document the host reveals it and writes its heading, status line and
advisory, so no bridge command, envelope, document-channel message or ingress
carries it, and only fixed strings reach the page. It shows and hides with the same
pywebview DOM attribute writes that publish close status. Its text is written by
one fixed host script, with selector and text embedded as JSON string literals,
that changes each line's text node in place, because pywebview's text setter
replaces the node and leaves the accessibility tree without the line's text until
the next layout. Each status is written no later than its heading, and the notice is
revealed only after its first text.

The status follows the phase the database work reports: the host reports checking
before each classification and before the adoption, and creating before a fresh
pair is made, and `upgrade_database_contracts(report=...)` passes the upgrade's own
phases ([DATABASE](DATABASE.md#migration)) as a phase value and role. One table in
`host.py` maps each to its text: "Checking the databases…", "Creating a backup of
the ledger…" (or "of History…"), "Checking the backup…", "Updating the ledger…"
("Updating History…"), "Checking the updated ledger…" ("…History…"), "Creating the
databases…" (or the one missing database), and "Opening NamiSync…" once the
databases are ready. While an upgrade runs the heading reads "Updating the
databases" and the advisory "NamiSync opens when the update finishes."; otherwise
the heading reads "Starting NamiSync" and there is no advisory. A close requested
before readiness opens replaces the advisory with "NamiSync closes when the update
finishes." during an upgrade, or "NamiSync closes when startup finishes."; once that
held close begins, the heading reads "Closing NamiSync" and the status takes the
close status ("Closing safely…", or the retry guidance), with no advisory. The bar
is the indeterminate progress component throughout: the copy is about 5% of an
upgrade and the integrity checks report no total.

Reports only record the latest state, and a short-lived worker writes it, so neither
the database worker nor the window's thread waits on the page, and a reporter can
change no outcome. A failed write logs `startup.notice_render_failed` with the
exception type only and changes nothing else. Once a document is replaced, the host
starts no further notice write and reveals nothing in it; a write already under way
may still change text in the new document's hidden notice, because the script finds
its line by id and the replacement cannot wait for that write. The page's startup
removes the notice once the bridge opens and the host writes no more once it has
opened; a notice found missing after the databases are ready is the page having
already opened (a start whose databases were ready before the page loaded) and is
left quietly, not logged. While it shows, CSS hides the shell below the header.
Before the window has loaded (WebView2 import and probe, then WebView2's own start)
there is no page to show it in; refusals and failed upgrades keep the startup dialog
path above.

The initial loaded document has a fixed five-second readiness deadline, which starts only once that document has loaded and the startup database work is ready, so database time never counts against it. The packaged readiness receiver starts before appearance/shell, acknowledges its current generation through dispatch, waits for a host challenge, and echoes the identical nonce. Commands and task observations remain unavailable until the truthful acknowledgement. Transport uncertainty permits one identical-payload retry. Appearance may degrade independently of readiness and command admission.

Reload is unsupported. A genuine later document retires command and appearance
authority permanently for that window, including when initial startup has not
completed. The host directs the user to close and reopen NamiSync, then review
the folders and make a fresh plan. Retirement does not cancel admitted work,
release sessions, or start service shutdown. Normal window close retains its
bounded, retryable settlement path even if a successor document never finishes
loading; reopening does not resume process-live tasks.
Canceled navigation and same-document fragment history do not retire authority.
Every genuine later document retires delivery from its predecessor, including
refused responses issued after the window's command authority was retired.
The pinned native adapter distinguishes content loading from pywebview's bridge
reinjection after canceled navigation; repeated API-ready notifications do not
restart the shell or its observation machinery.

### Closing the desktop

When the user closes an open window, the host vetoes the synchronous
close and starts one worker. Repeated requests join that decision.
It disables input to the WebView, posts the [pair-batch halt](BRIDGE.md#desktop-exit-and-unsubmitted-pairs)
and calls [dispatcher preparation](DISPATCHER.md#teardown) through
the service. The page gets up to two seconds after preparation to
resolve an in-flight pair. An unavailable count gets a warning. No page
value decides task state, cancellation or the recovery write.

The [single decision](DESKTOP_UI.md#closing-namisync) precedes any
permanent shutdown. Staying open lifts the admission fence and restores
input, retaining pauses and holds. Confirming, or closing with no
decision needed, cancels readiness, rejects dispatch, wakes waiters,
waits for maintenance and admitted calls and closes the service.
While tasks stop, the host updates the count from the dispatcher.
It retains the window through settlement. Other incomplete or exceptional
shutdowns keep the owned Retry/Cancel interaction. Only completed
shutdown closes appearance and permits programmatic destroy. A repeated
load replaces the cached status target.

**Database work at close.** A check, backup, restore, prune, forget, purge,
adoption review or adoption
running in the window ends before the bounded wait for handlers starts, however
long it takes; nothing stops a restore partway. The order is: refuse new
commands, wake the waiting readers, finish maintenance, wait at most 35 seconds
for handlers, close the service (preserving eligible unstarted work),
then destroy the window. The service owns the fact: its one window-wide claims
lock is held across each of these calls, a restore's History record included,
and names its holder. `finish_maintenance` refuses, for good, whatever has not
started under that lock and waits for what has. Meanwhile the status line reads
"NamiSync closes when the restore finishes." (or "database check", "backup",
"forget", "purge", "prune", "adoption review", "adoption", "database file listing"), then "Closing safely…" again. A
second close request changes nothing, and nothing more is asked of the user. A
call that fails ends the wait like one that succeeds. Final cleanup takes the
same steps when the window is already gone. A restore that did not complete
while a close waited for it leaves one log line with its reason and no path
(`shutdown.maintenance_ended`). There is no timeout: if a disk never answers,
the window can still be moved or minimized, and only ending the process ends
the wait. A live page keeps drawing with that line shown, and no page text
replaces it ([DESKTOP_UI](DESKTOP_UI.md) owns the marker). After the page has
died there is no line, and a page reloaded meanwhile shows its own
"Starting..." until the work ends; the window stays in both cases.

**Windows sign-out and shutdown.** A window subclass independent of
the optional caption answers [WM_QUERYENDSESSION](https://learn.microsoft.com/en-us/windows/win32/shutdown/wm-queryendsession)
immediately with TRUE. A canceled [WM_ENDSESSION](https://learn.microsoft.com/en-us/windows/win32/shutdown/wm-endsession)
changes nothing. A confirmed end suppresses new dialogs and gives pause
preparation up to three seconds on a worker. At confirmation the host
immediately limits [History waits](DISPATCHER.md#history-at-session-end)
to the first second of that interval across all tasks, including a
pause already in progress. This leaves time to save recovery with an
explicit audit gap if History has yet to confirm. Ordinary Pause and
window close keep the usual retry policy. The host requires no
renderer, maintenance completion or window destruction before returning
to Windows. Windows owns process termination. A failed hook installation
is logged and leaves the native framework's closing behavior in place.
[DATABASE](DATABASE.md#data-protection) owns what a killed restore leaves.

Segment C closure requires [one large Sync](PERFORMANCE.md#desktop-pause-at-session-end)
to finish desktop exit preparation with a durable pause in strictly less
than two seconds on the reference profile. Under one second is a stretch
target only. This does not guarantee a deadline during an arbitrary
filesystem call or simultaneous pauses.

Publishing native closing or retry guidance also reveals the status label that
ordinary Ready hides. Text is written before revealing it, so a failed write
cannot expose stale Ready as close feedback.

### Database guidance

`namisync/interfaces/database_guidance.py` is the one owner of what to do after
a database or History problem (M2-B23). The layers below state the condition
with its reason and typed facts
([DATABASE](DATABASE.md#persistence-versions)); this module
words the next step, once for the command line (`cli_*`) and once for the
desktop (`DesktopGuidance`, `desktop_history`).

- **Command line.** Its directions name commands without databases, and the
  command prints the selected databases' options below them
  ([COMMANDLINE](COMMANDLINE.md#maintenance-commands)). `--json` keeps
  `reset_direction`, `guidance`, `direction` and `history_direction`.
  Readers seeing an older version allow for an update already underway.
  A failed claim open can mean another program holds the file. Check and
  backup share the direction to check for a holder and a writable file
  and folder. History identifies a folder occupying a file path separately
  from access to its parent. A confirmed maintenance lock keeps its own
  wait direction.
- **Desktop.** `NamiSyncService.desktop_refusal` words a contract for a window
  or the startup dialog. Each command is a line of its own that names both
  databases, quotes every path and runs as pasted in PowerShell from any
  folder. Where `namisync.exe` is beside the running program, as in the
  documented `.venv` install and in a packaged build, the command is that
  file's full path, because its folder is seldom on PATH; otherwise it is bare
  `namisync`. The command line's own texts name commands bare, so beside a
  check line with a full path one sentence says what to type in place of the
  word.
- **The check comes first.** For a damaged database, a backup copied into place,
  an unusable database (one or both), a failed backup of a damaged database or
  one with foreign key violations, and a restore that could not be confirmed,
  the desktop shows a read-only `check` on this pair. It makes no prediction
  about CLI advice and chooses no backup. Only `target-held-open` shows a
  restore line for the backup the user chose. For a restorable unusable
  database beside a missing or unusable peer, show `restore --help` too.
  Both diagnostics precede any advice to archive or delete.
- **Swapped files.** A desktop user gave no database paths, so the text says
  where NamiSync keeps each database and to put the right file back at each
  path with its own sidecars.
- **Start again "the same way".** Closing and starting NamiSync as before
  reaches the same data folder, so no desktop direction names the option.
- **The startup dialog** is a Windows message box, whose text cannot be
  selected. When it shows a command its last line says that Ctrl+C copies the
  message, which keeps each command on one line. The log records the same
  text.
- **The Database page** (M2-B3b) is the one place in the window that
  shows a command: what a check found of a database that is not `ok`
  (`DesktopGuidance.finding`), a failed backup, and a restore. For a finding,
  give the direct step when restarting or waiting suffices. Otherwise
  say to close every window and command, keep existing files and run `check`. The page presents service guidance intact, adding local review,
  task and command context where needed. Each command has its own line.
- **Prune** shows `desktop_history` guidance when History is unusable or
  fails to record the operation. A wait remedy means History is in use.
  A damaged run needs a History backup restored before pruning.
  Unusable settings get the same settings.json guidance as the CLI.
  A compaction failure leaves removals in place. It needs no immediate action.
- **Elsewhere in the window**, History directions and the Locations and History pages
  show no command. For a database NamiSync does not admit they say to close NamiSync
  and start it again the same way, because starting refuses it too and says
  what to do. That start reads the schema and version only, so for damaged
  records the pages promise nothing of it: they say to keep the files and, on
  the Database page, to check the databases and then restore a backup made before
  the damage.

### Path actions

Resolve the [row](DESKTOP_UI.md#path-actions) on the host. Use the
recorded spelling for clipboard text. For Explorer and Properties check
the recorded volume first, then look for a unique local drive letter
with that identity if it moved. Do disk checks outside the UI thread
and task locks. On the Windows STA use the clipboard, select an item with
`SHOpenFolderAndSelectItems` and request `SHObjectProperties` for
Properties. Open a verified containing directory as a folder. Never use a
file association to open an item. See [DEFENSE](DEFENSE.md#4-desktop-and-webview-boundary).

### Folder comparison

The [comparison workflow](WORKFLOWS.md#folder-comparison) starts in a
blank rail slot. Its task and session kind is `comparison`. The service
saves the Setup in desktop recovery. A recording-off scan uses neither
the ledger nor History. Setup keeps the two
submitted display paths and recording switch. Read Setup to reopen the
task. Once loaded, both Browse cards reuse that task's submitted Setup
across selections. A replacement loads its own. Visiting Browse and
sending those paths to a new Sync draft
must avoid default recents reads and automatic location admission.
Ordinary Sync admission still applies to the editable draft.

With recording enabled, the submission goes through the ledger restore
gate. The service passes the originating task id to the synchronous
[History observer](HISTORY.md#recorded-comparisons). Each replacement
inherits the saved origin, including a comparison with recording
off. A replacement keeps the prior task when its audit was degraded
or when the recording lacks a saved release and History may be
incomplete. Its new task explains why.

The registry releases the observed terminal session before opening
the read-only view. Release carries the snapshot's unread flag through
`scan_unread`, even when nobody has viewed the result. Close finished can
take clean completed or canceled comparisons and keeps unread ones.
Release retains the snapshot. A new submission uses the existing task
replacement and receipt rules, without an approval dialog. If still
live, cancel and observe release before submitting the replacement.
Refused admission keeps the original task and snapshot. A lost reply
is reconciled through the authoritative task list.

Only a released, completed comparison recorded in Inventory can start
[checksum adoption](WORKFLOWS.md#checksum-adoption). The registry checks
the task and request together. The service serializes review, dismissal and
confirmation with maintenance. Dismissal waits for an admitted review to
publish. Closing waits for an admitted write and its History record. None of
these actions starts a dispatcher session or resolves a drive.

Cancel or leaving the comparison releases the page's hold immediately,
even while waiting for a preview. A late preview can release its own pairs
without changing the current dialog. After confirmation the write owns the
hold until its reply or a communication failure. Losing the reply leaves the
outcome unknown even if cleanup succeeds.

### Storage scans

Storage shares [comparison](#folder-comparison) admission, waiting,
cancellation, release and replacement in both directions. A task starts
with a single local path. The frozen Setup root is display text. A new
scan admits it afresh. Storage uses no ledger, recents or History.
Carry the original Browse family across a Storage scan for any
later recorded comparison. A completed Storage scan must have a retained
snapshot at release. Skipped or unreadable entries and unavailable drive
accounting affect the view only. Close finished can take released completed
and canceled scans under the ordinary controls. Failures and refusals stay open.

Plan's target space link requests a new task and sends the displayed target
path through normal Storage admission. It checks the location currently at
that path. It neither resolves moved drives nor transfers the Plan's root
authority or changes its selection. Bind the scan to the new, untouched
Setup even if the user changes tabs. Leave edits intact. If batch submission
starts during creation, keep the path and offer an explicit Scan afterward.
A full rail uses the ordinary task creation refusal.

Running scans support Cancel. Pause all holds waiting scans, Resume all
releases holds, and Stop all cancels both running and waiting scans.
Resource waits show the local blocker where known or a separate process
wait. No continuation survives exit. Back to Browse preserves the result
until another scan is admitted. Close and replacement retire its tree.

Only full scans acquire volume custody. A [focused listing](PRESENTATION.md#storage-table)
rechecks the captured root and [opened folder](SCANNER.md#disk-usage-walk).
A native read can stall
past the workflow deadline. The desktop waits up to four seconds for the
worker outside task locks. A late result cannot update the view. Outstanding
workers, including any from closed tabs, share a process limit equal to
task capacity. Report a busy reader pool separately from a timeout.
The host wait and workflow deadline give the same timeout notice.

### Volume overview

[Browse Setup](DESKTOP_UI.md#browse-setup) reads lettered volumes
on open and on request. Windows supplies drive class, label, filesystem and
space. Use [disk topology](../namisync/core/disk_topology.py) for the
letters, bus and seek penalty. No tree walk, ledger, recents or scheduling
decision belongs to this query. Only a single known disk can supply a
physical medium and connection. A USB bridge alone says nothing about
the medium. Report RAM only when Windows identifies it.

The [workflow](../namisync/workflows/volumes.py) combines independent
properties. Unavailable space leaves the volume metadata visible and a
missing bus does not hide a known seek penalty. Space and free space both
use the caller's quota. The [desktop owner](../namisync/interfaces/web/volumes.py)
serves [snapshots](BRIDGE.md#browse-values) from one set of queries across
all drafts. Refresh reuses an outstanding read and its original deadline.
If a refresh saw the letter disappear, its return waits for the old worker
to finish, discards that result and queries the new mapping. Closing the
window never joins drive workers.

- **Bounds.** Query each drive independently, off the UI thread, with a 3 s
  deadline. An unreachable network path blocks for 13 s to over 120 s and cannot
  be canceled, so use daemon threads (a pool worker would hold process exit)
  with at most one outstanding query per drive. The row shows "Not responding"
  while others render, and a late answer replaces it. List network drives too.
- **Measured** ([EV-0040](../evidence/EV-0040/README.md) `volume/`): every query
  works unelevated, local ones answer in microseconds, and none wakes a sleeping
  SATA disk. The seek-penalty property told the machine's HDDs from its SSDs. A
  USB disk behind a bridge never entered standby, so USB is untested.

### Window frame

`interfaces/web/frame.py` extends the page into the native caption area with
three host pieces. A comctl32 subclass on the form answers `WM_NCCALCSIZE` by
restoring the proposed client top, so the client starts at the window top in
both states while Windows keeps the side and bottom frame. WebView2's
`IsNonClientRegionSupportEnabled` makes the page's CSS `app-region: drag`
strip act as caption. A window region on the WebView2 control holes the
restored top resize band (6 dip) and the caption buttons, so those points
reach the form, whose `WM_NCHITTEST` asks `DwmDefWindowProc` first, then answers
`HTTOP`/`HTTOPLEFT`/`HTTOPRIGHT` in the band and the button codes under the
buttons. One immutable geometry snapshot per recompute serves both the hole and
the hit test; the region is reapplied only when the snapshot changes. Recompute
follows `WM_SIZE`, `WM_WINDOWPOSCHANGED`, `WM_DPICHANGED`, `WM_SETTINGCHANGE`
and `WM_THEMECHANGED`, skips the minimized window and pads the form top by the
frame metric while maximized. Non-client hover messages go to DWM first, which
draws button hover. The frame writes no DWM attribute and no frame extension;
appearance owns both.

DWM draws the caption buttons in the hole only over Mica; on appearance's
opaque path the hole shows the opaque form background without buttons. The
frame therefore follows appearance's presented material: appearance owns that
fact and reports each change, including the first landing, on the UI thread
through `WindowAppearanceController.observe_material`, which the host binds to
the frame controller. The frame is extended only while the material is `mica`;
`opaque`, `degraded` or no material selects the stock caption. Leaving Mica
removes the WebView2 region and the maximized padding, stops the
`WM_NCCALCSIZE`, `WM_NCHITTEST` and hover overrides (the subclass stays but
passes everything through) and sends `SWP_FRAMECHANGED`. Returning to Mica
drops the old snapshot, sends `SWP_FRAMECHANGED` and takes a new snapshot on
the extended client before any hit test is answered from it. An identical
notification changes nothing. Non-client regions stay enabled under a
material-driven stock caption, so the header strip below it still drags the
window and its double-click still maximizes (a hand check; the gate does not
sample it). After a failed installation they were never enabled, and the
header does not drag.

The host registers the frame in `initialize_security` on pywebview's
`before_show` event, which runs synchronously on the STA GUI thread after the
form and its WebView2 control exist and before the first show and message loop.
A side-effect-free preflight checks that thread, that WebView2 has not yet
initialized, pywebview's ready handler and the native entry points. Installation
then replaces pywebview's `CoreWebView2InitializationCompleted` handler with a
wrapper that enables non-client regions before calling it once and subclasses
the form, which still shows with the stock caption. Appearance lands its first
material in pywebview's `before_load`, after navigation completes and so after
the first show; with Mica, the frame then extends. The frame's gate records
that order: `before_show`, `Form.Shown` with the stock caption, then the Mica
landing, at which the client grows by the caption height. On minimize and
maximize the extended frame clears
WinForms' private `Form.restoredWindowBoundsSpecified`, which would otherwise
restore a saved client size through the stock frame and grow the window each
cycle; a switch made while maximized or minimized clears it too. That field is
tied to the .NET Framework 4.8 runtime pinned above; the preflight refuses the
frame if it is missing, and any pywebview, pythonnet or WebView2 runtime pin
change re-verifies the frame gate. The process is system-DPI aware, and the gate
does not cover monitors with mixed scaling.

Failure degrades to the stock frame for the session and never refuses
startup: a failed preflight installs nothing, a failed setting write or switch
removes the subclass, region and padding whatever the material, and a raising
window procedure falls through to the default procedure and logs once. The log
records `frame.mode mode=extended`, `frame.mode mode=stock reason=material` or
`frame.mode mode=stock reason=...` for a failure; the page is not told.

### Instance kind

`DesktopInstanceIdentity` also carries `development`, which product code sets
true only for the identity `development_instance_identity()` returns (SH-G-10 gives the launcher's one
choice between the two constructors; no argument, environment, bridge or page
input sets it). The source-tree shell that `tools/desktop/gui.ps1` starts is a
test host child, which sets it from its own `--development` argument. It is the
page's one host-published instance fact. On every
`loaded` event, after the close status binds, the host writes
`data-instance="development"` on the document root through the same pywebview
DOM write that publishes close status. A production identity writes nothing, so
the absence of the attribute is the production value. The write is the host's
alone: no bridge command, envelope, document-channel message or page script
carries or reads it. The page shows its development badge from the attribute
through CSS only ([DESKTOP_UI](DESKTOP_UI.md#window-frame)). A reload is
unsupported (above), so the write is repeated only for a later document, which
the host then marks as reloaded. A failed or missing-root write logs
`instance.kind_publish_failed` with the exception type only, leaves the page
unmarked and never changes startup, readiness or close.

### Exception-retention follow-up

Further exception-retirement changes require a measured case where a
product-owned exception graph keeps a request, plan, result or callback payload
past its relevant endpoint (`run_desktop` returns, a close/status/Retry callback
exits, or document completion retires), or repeated completed attempts
accumulate such graphs. Evidence must identify the retaining product owner and
exclude probe-held exceptions, traceback objects and externally retained log
records, using weak references/referrer inspection or a scoped lifetime
measurement; an exception held for ongoing startup diagnosis or unfinished
cleanup is not by itself excess retention. Preserve diagnostics, cleanup
ownership and Retry/Cancel behavior. No blanket exception sweep is required, and
the 2026-10-01 bounded disposition (host startup/finalization,
close/status/Retry consumers, DocumentChannel callbacks and their readiness and
logging consumers) establishes no universal leak freedom and does not close
SH-G-15.

### Package and frontend placement

The frontend is plain local ES modules: no Node, npm, framework, bundler, transpiler, source map, inline script, or inline event handler. The CSP meta element is first in `head`; every import names a local file. Production package resources provide the page. A Python-construction-only absolute local index override exists for headed tests and is unavailable from GUI arguments, the bridge, or page data.

Only `assets/bridge.js` may reference `window.pywebview`; the host exposes only the function-table dispatch entry. Presentation assets and local icon provenance follow [TOOLS](TOOLS.md#icon-maintenance) and [DESKTOP_UI](DESKTOP_UI.md#app-icon-and-glyph-vocabulary). `PRESENTATION.md` owns tree/window behavior and focused scale criteria; `PERFORMANCE.md` owns measurement methods and results; `DESKTOP_UI.md` owns visual acceptance; `BRIDGE.md` owns wire protocol and transport rules.

### Desktop ownership traces

The [module direction](ARCHITECTURE.md#13-desktop-module-direction) applies now.
`task_record.js` publishes read-only task observations. The shell wires commands
and routes task selection. `review_commands.js` coordinates reads, selection,
Follow and publication for both review pages. `setup_commands.js` owns task and
default reads, recent-pair probes, folder admission, form edits, preset
installation, Plan and Inventory starts, Plan again and the Edit setup draft.
`session_commands.js` owns Execute, controls, Refresh and integrity actions.
`task_commands.js` owns listing, shell creation, capacity, snapshot adoption, bulk
controls, Close and release recovery. `startup_commands.js` confirms the buffered
readiness challenge before the first task list. `settings_commands.js` owns the
defaults patch, read and save recovery. `theme_commands.js` reconciles appearance
revisions and outstanding writes. The controls own input, focus and rendering. See
[delivery evidence](BRIDGE.md#desktop-result-ownership),
[projection freshness](PRESENTATION.md#desktop-projection-lifetimes) and
[user behavior](DESKTOP_UI.md#desktop-command-behavior).

**Batch rows.** Add pair waits for both choices before publishing the row.
The same rows govern child submission, Start and Close. Close can
abandon pending settings preparation. Once child creation starts, the origin stays held
through submission and any unresolved child outcome. Folder checks can change a
choice without incrementing the form revision; a picker or mount also checks the
originating form revision before it installs the result. Close and an authoritative
list omission share task removal, which discards the batch rows the task
originated, since only its Setup shows them; a row whose own task has an unresolved
start stays, to hold that task's Close.

**Adopting a child.** A Create or Plan again receipt identifies the child. It
cannot reopen a removed task or replace a later session. Each submission captures a
shared token, which confirmed Close and authoritative omission renew. Reuse an exact
listed child. For an unseen child after a removal, or a Plan identity mismatch, wait
for a fresh accepted list; otherwise adopt directly and fence earlier lists. If
reconciliation fails, offer a list retry on the rail: it cannot replay creation,
navigation or a stopped batch start. A batch may start its plan only on a
still-blank child with no intervening edit or Close hold.

**Execute through Verify.** `start_task_execution` and `_start_execution_once`
share the service's `_freeze_execution` under the selection lock; both check
revision and confirmation before freezing. Task preflight precedes the freeze.
Direct token validation in `commit_plan` and submission run outside the lock.
`_settle_execution` reopens the selection only on proven non-admission
and keeps it committed after acceptance, even if the publication reply is lost. A
direct winner does not transfer its session to a desktop task. With desktop
recovery configured, a task-bound plan requires the task start route.
Direct execution cannot bypass that admission. Each Plan summary
reads the service phase for its exact selection revision. Attachment checks view
revision capacity before submission, and successful task publication invalidates
the old view once. `TaskLifecycle.publish_start` binds the original execution
session, and the task summary publishes it with current custody. Verify replaces the
current session and release ends custody; neither erases the execution's identity
for the retained plan, which retires with that plan or task. List and start replies
enter `observeSession`. Plan evidence can identify the execution before a list
catches up. A committed selection alone locks editing without implying task
custody. A listed execution ID settles the matching attempt and retires any open
confirmation, even during Verify, without forcing a Plan read. An intervening
mutation or accepted list invalidates outstanding list reads. Snapshots must match
the retained task and session. Terminal and release evidence survive older progress.

**Close during a review read.** One attempt binds Close to the task and current
session, and both reviews derive their hold from it, even across a replacement read.
Host Close checks binding and custody. Pending waits for terminal progress,
uncertainty retains recovery, refusal releases the hold and confirmed closure
retires the task and its reads. Navigation alone retires no command. Close checks
the task's pending selection, Plan again, control and fixed outcome even with no
review. An independent Cancel has its own attempt. A terminal or superseding session
observation retires the prior session's control outcome, even when a refused Cancel
has already left the controls. A Plan selection submitted after planning ended
keeps its own outcome through observations of that completed Plan. The task keeps
the native session that accepted a protected selection or control request; before
Execute this is the Plan session. A fixed unreadable final response permits explicit
Close on that exact pair, including Inventory visibility and integrity control.
Reload and refused Close preserve the warning and block replay. Cleanup says nothing
about the original effect. Unknown starts, admission, release and Close keep their
separate fences.

**Plan again.** The originating form keeps its attempt across navigation, and Check
follows that attempt even when a read replaces the review. A list can show the
child before the start reply names it: reuse a matching child, including one already
executing or verifying. Create and Plan again use the removal tracking above.

**Edit setup draft and replacement (M2-B9).** `setup_commands.js` holds the one
unsaved draft: a form filled once from the `edit_setup` reply, bound to its task and
to the navigation token of the page showing it. Any move away discards it, so a late
reply or folder check finds no draft and changes nothing. The draft never writes the
task's own form, session or review. Add pair, Create batch and Plan again keep
reading the task's own form, which is frozen.

Retry and a submitted draft share one attempt of kind `replace`, held by the task's
form as Plan again's is, so it outlives the draft; the draft's form reads it from
there. Each accepted task list first settles it (`settleReplacements`): a listed
task that names this one as predecessor is its answer, and none after the host
finished the command means that nothing started. Only then are absent tasks removed,
the task Map put in the host's order, and a vanished selection moved to the task that
replaced it. A task that takes a vanished one's place takes its label, unless the
host had kept that one. If that list cannot be read, the receipt's new task is
adopted beside the old one: while the attempt stands, no accepted list has shown it.
The predecessor record is the last list's; the page derives nothing the host decides
from it.

**Late preset save.** The workflow admits folders and the preset store decides the
write. Bind the command to the originating task, draft revision, kind and editor
context at submission. The shell gives Setup one `createPresetsStore` from
`preset_commands.js`, which owns the shared listing, retires superseded probes and
reconciles writes by rereading. A failed read changes availability. A failing
listener cannot suppress the other listeners, prevent the reread or change the write
result. Switching tasks ends permission to paint in the old editor. The card binds
Apply to the current visit, draft revision and folder choices, and Save to the visit
and draft revision. A folder recheck clears only a save's expired-choice answer. A
confirmed save depends on the visit alone, so a later edit still closes its editor
silently. Leaving Setup, including for Settings, retires that visit. Installation
checks that the originating form is still the selected task's visible draft.

### SH-G release criteria

| Gate | Active criterion and verification |
| --- | --- |
| SH-G-1 | From a built wheel installed in a clean venv, `namisync` with no subcommand prints usage naming `namisync-gui` and keeps its usage status; explicit CLI work loads no `webview` module; `python -m namisync` behaves the same; and generated `namisync-gui` declares the Windows GUI subsystem. In-process launcher calls or source-tree assertions do not close this gate. |
| SH-G-2 | With an injected isolated root, ledger, history, settings, UI state, log, and WebView2 artifacts all resolve below it. A headed data-dir run leaves both real per-user roots, `NamiSync` and `NamiSync-Development`, unchanged (the test refuses to start while the release, development or gallery desktop mutex is held, since a running GUI changes them) and a relative data-dir fails before directory creation. A static scan proves only `paths.py` reads `LOCALAPPDATA` or builds a NamiSync or NamiSync-Development GUI path; the workflow resolver remains the separate CLI authority and applies the same frozen-only rule. |
| SH-G-3 | Repeated configuration yields one shared handler, one wrapper for each exception hook, no root mutation, and the declared level/propagation policy. A successful child GUI path eagerly emits parseable UTC records, pywebview records, startup version facts, and selected native renderer identity without console output; rollover, Unicode/surrogate handling, thread/process exception logging/delegation, and hostile-body/path non-retention are each exercised with emitted records. Configuration-only or test-process logging is insufficient. |
| SH-G-4 | `namisync.version.VERSION`, installed distribution metadata, and the startup log agree. A fresh subprocess importing `namisync.version` loads no other NamiSync module. Schema or protocol versions are not additional witnesses. |
| SH-G-5 | Fault-injected mismatched history markers beside a healthy ledger in an isolated root show the manual-reset direction naming only the History in the real visible GUI, leave database files byte-identical, and do not silently exit. A parent locates and dismisses the production Win32 dialog by stable caption and observes child exit. A log-only, mocked, or service-only refusal is insufficient. |
| SH-G-6 | A built wheel contains each packaged asset; `importlib.resources` resolves `index.html` from the installed wheel in a clean venv; and headed smoke loads that resolved page. Source-tree resolution is insufficient. |
| SH-G-7 | The exact installed asset set is scanned: only `bridge.js` references `window.pywebview`; `index.html` has one first-head CSP meta matching the bridge policy; there is no inline script/event attribute; and tree row height has one source, the instance, with no stylesheet or component default to disagree with it. Installed headed evidence proves a real blank task on empty startup, an accessible New Task control after the last Close without automatic recreation, 200% reflow/forced-colors focus, virtualized navigation/disposal, stale-generation refusal, hostile layout-marker rendering with ordinary Unicode preservation, bounded DOM rows, and production manifest agreement across Python, browser child, and page. Hand-maintained asset lists, test-only trees, gallery-only evidence, or copied renderer rows are insufficient. Presentation-specific visual details remain in `DESKTOP_UI.md`. |
| SH-G-8 | `BRIDGE.md` owns attach-before-start, ordered host reduction, Gap recovery, repeatable reads, transport custody, calibration and holdout evidence. Its scope excludes whole-runtime containment. |
| SH-G-9 | Active with the History page (M2-B6; reworded for item pages by the user, 2026-12-18). Run detail shows the committed prefix under the watermark (`through_order`) its first item page captured, and later pages echo it. It stops when a page reports no more (`has_more` false, the empty first page included), sends nothing further until the user asks, and Refresh starts a new traversal with no watermark. A read that fails, finds the run gone or changed ends with Refresh and is not retried. Event pages are not shown. Verified by `tests/interfaces/web/test_history_frontend.py` (`detail` and `states`) against a counting bridge double. |
| SH-G-10 | The launcher chooses the `DesktopInstanceIdentity` from the resolved `AppPaths` root, not from the arguments. The default `NamiSync-Development` root (compared after resolution and case-insensitively, whether reached by default or by `--data-dir`, frozen or not) takes the development identity `Local\\NamiSync.Development.Desktop` and `NamiSync [Development]`, the one `tools/desktop/gui.ps1` uses, so the development shell and `namisync-gui` never share that root concurrently. Every other root, including the live `NamiSync` root and a subfolder of the development root or a near-miss name such as `NamiSync-DevelopmentX`, takes the fixed `Local\\NamiSync.Desktop` and title `NamiSync`, so a source run naming the live root still excludes the release. The choice is one conditional between the two zero-argument constructors and the launcher builds no identity itself. Production launches collide on that mutex, injected distinct test identities coexist, window and activator titles come from the same identity, and no argv/environment/bridge/page input supplies a mutex or title. |
| SH-G-11–14 | `DESKTOP_UI.md` retains the exact token, material/fallback, motion, fixed-local-icon, and installed-wheel evidence criteria. |
| SH-G-15 | Scoped release acceptance. Before measuring, declare the installed build, runtime/hardware profile, observed process scope, finite cold-start/repeated/long workloads, repetitions/durations, warm-up/quiescence, fresh-process count, statistics, separate resource predicates, budgets, and validator. Measure stable host and relevant runtime/renderer-child identities; preserve raw observations and dispersion without materially contaminating the product. Require absolute cold-start peak and settled use plus retained-growth and trend checks. An incomplete workload or missing observation cannot pass. Scoped Tier-2 acceptance applies only to named profiles/workloads; relevant source, dependency, or runtime changes rerun affected profiles against unchanged budgets unless explicitly revised. Tier-3 rules govern calibration-derived ceilings or invalidated authority. **Accepted 2026-11-10 by the user's judgment** of the measured 17-run SH-G-15 v1 schedule (startup, 10k/100k scale, payload, three 100-cycle soaks, 60-minute open idle). The schedule ran on the R4 package, whose app content matches candidate `3ece185f`. The historical validator reported `FAIL` on three predicates covering two topics. The 100k execution peak exceeded its yardstick, as did the soak whole-app growth slope and one retained shift of 26.629 MiB. The user accepted the schedule as measured. This does not revive BR-G-45 or weaken runtime-enforced request/population bounds. [Results and artifacts](PERFORMANCE.md#r4-candidate-resource-schedule-on-1f632b13--2026-11-10) |

The user's 2026-11-10 clarification keeps the serviced `cfeac2d9` resource
measurements non-blocking under this SH-G-15 disposition, including the
approximately 2.4 GB peak. That attempt's raw incomplete receipt and missing
open-idle observation stay recorded in PERFORMANCE; neither is relabeled a passing
measurement.

## Common Adapter Contract

- Bound each complete externally supplied request at ingress. `BRIDGE.md`
  exclusively defines the desktop ceiling; a future REST, IPC, or other adapter
  must impose an equal-or-stricter whole-request limit before constructing
  internal presentation values.
- Enforce the bridge/defense numeric-domain contract before persistence or view
  construction; do not reinterpret opaque identity as arithmetic.
- Validate syntax/presence early and report actionable path/input errors; domain
  validation remains in workflow/preflight.
- Submit through dispatcher/registry rather than starting ad hoc workers that
  call modules directly.
- Read current session records and observe through the service's sink API.
- Treat progress as a replaceable snapshot. Handle bounded state/item/terminal
  delivery, including a disclosed `Gap` and resubscription for an ejected/late
  ordinary subscriber;
  history has timeout-bounded admission delivery and an atomic finalization
  ownership cutoff that keeps live and retained audit axes equal.
- Present refusal, cancellation, partial failure, recording-behind, history
  failure, integrity mismatch, and verification-incomplete as distinct states.
- Keep plan, inventory, and history presentation models orthogonal.
- Commit only after the plan session terminates. Validate the exact core
  commitment defined in [core execution](../namisync/core/execution.py); execution exposes no field that
  can resupply a frozen choice. Never expose an “execute anyway” path around
  commitment or fresh preflight. Reviewed preflight notices describe the
  initial selection; after edits they remain context, while execution freshly
  preflights the committed set.
- Runtime thread/ownership guards raise real exceptions, not `assert`.

## Shared Actions

An interface action has one source of truth for label, enablement, shortcut,
scope, confirmation, and dispatch. Menus, buttons, context menus, and commands
adapt that action rather than duplicating rules. Enablement is derived from
typed state and selected scope; hidden/filtered selection is disclosed.

Presentation logic that selects a row, computes scope, or builds a result model
is testable without entering a modal event loop.

## Session And Worker Boundary

The Windows host attempts renderer garbage collection after a successful terminal
release or completed task close. The service reserves an idle interval only when
there is no pending admission and every retained session has completed release.
Release follows dispatcher worker retirement; paused, queued, running and
terminal-but-unreleased sessions therefore all prevent collection. New session
admissions wait for that interval to end, while the native operation runs outside
the lifecycle condition. During automatic pruning the service remembers one
collection and tries it when the pass ends. Other busy attempts wait for a
later release or close. Retained task cards do not themselves prevent
collection.

The host submits only `HeapProfiler.collectGarbage` through the existing native
WebView2 binding, on its UI thread, and waits off that thread for completion or
renderer exit. The idle reservation lasts through that wait and releases even
on failure. Collection failure is logged without changing the already settled
release/close result. Except for deferred collection, this runs before the small command response and frontend
task teardown, so it reclaims accumulated garbage rather than promising immediate
collection of the just-closed task's still-live page objects. There is no periodic
or phase-transition collection, heap limit, memory-target change, new browser
command, or workflow barrier.

New session admission uses a five-second wait budget for an existing idle-maintenance
reservation, with one monotonic deadline across condition wakeups. If maintenance
is still pending, admission returns a definitive retryable refusal without
starting a session. Provisional task-start state is retired by the existing
failure path. The reservation itself remains until the prune batch ends,
collection completes or the renderer exits during collection. Service close
still wakes waiting admissions. This bounds admission waiting, not the original
release/close handler or the native collection operation. A timeout does not
cancel queued GC or authorize it to overlap execution.

Dispatcher remains each admitted session's custody and control truth; the
application lifecycle is the sole owner of domain-effect receipts, association,
compensation, and settlement. The adapter serializes only presentation and
transport delivery without owning volume locks or rewriting dispatcher/history
truth. Publication faults follow the bridge protocol, provisional observation state
is discarded locally, and late callbacks cannot repopulate it. Toolkit delivery
is task/session-checked and marshaled to the UI thread; terminal delivery is a
fact supplied to high-level settlement, not authority for adapter-side observer
release or session cleanup.

## Security And Data Isolation

Explicit database overrides reach both ledger and history. Tests never default
to real `%LOCALAPPDATA%` databases, and source-tree runs default to the
`NamiSync-Development` root rather than the release's. Paths and annotations
are treated as data; no shell interpolation, HTML injection, or spreadsheet
formula execution is introduced by rendering/export.

Read-only commands/views may coexist with active writers under WAL. Mutating
interfaces use the same dispatcher and physical-volume custody; GUI single
instance is a presentation-instance rule, not a global ban on safe CLI work.

## Future Remote API

A future remote/non-bridge API adapter exposes versioned request/result/event
schemas, authentication, local binding by default, explicit replay gaps, and no
direct module endpoints. It is not scaffolded until a concrete client exists;
the core event schema version is the provisioning seam.

## Expectations

- Dispatcher supplies generic state/control/events.
- Workflow registry/composition root supplies typed activity adapters.
- Core reason/outcome schemas are stable and presentation-neutral.
- Repositories expose read models only through workflows/application services;
  interfaces do not issue SQL.
- UI and CLI do not infer domain success from zero bytes or green styling.

`OperationResult.recording` and `.audit` expose independent ledger/history
durability, while `Disposition.RAN|UNRUN` distinguishes discarded/refused work
from a zero-byte activity that actually ran. Interfaces render these typed axes
without parsing diagnostics or overloading filesystem status.

## PoC Hardening

The layer contract prevents dead real CLI argv, real-user test database writes,
plan-wide blocked gating, stale worker GC/release, premature thread destruction,
per-chunk UI floods, uncancelable import close, wrong-location fallback,
plan/inventory state conflation, misleading partial/refused completion, modal
test hangs, duplicated action wiring, and `assert`-only thread guards.
