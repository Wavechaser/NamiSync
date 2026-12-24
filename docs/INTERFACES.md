# Interfaces Layer

This document owns the implemented CLI and desktop adapters, service/task lifecycle, and desktop host/package rules. It does not define domain policy: workflows own domain admission and execution, the dispatcher owns generic session custody, and repositories remain behind application services.

`BRIDGE.md` owns external desktop protocol, transport, retry/recovery, and its exact evidence. `PRESENTATION.md` owns tree/view/search/sort/selection behavior and visual scale evidence. The frozen v1 event-and-transport custody result is scoped to its bridge evidence and does not establish whole-runtime containment. The former BR-G-45 aggregate terminal-artifact model is retired. SH-G-15 is a scoped release criterion defined below, accepted for the R4 candidate.

The active service and CLI support sync, inventory, baseline, verify and rebaseline. The desktop exposes the bounded host/transport foundation and process-live tasks with frozen Setup, typed/picker/recent locations, plan and standalone inventory starts, Plan again, navigation, reconstruction, and explicit close. Plan review supplies bounded hierarchy, sibling sorting, server-owned selection, destructive confirmation and same-task execution with live controls and retained result review. Inventory read projections, whole/selected Refresh, missing-item visibility and standalone integrity selection/controls use the same-task bridge actions. Same-task copied-file verification uses ordinary Inventory scan/Verify over workflow-admitted copied paths. Settings exposes saved Setup defaults and theme preferences. The History page reads recorded runs, and Locations lists ledger locations, purges and forgets. Database checks, backs up and restores the databases. It also prunes History after review. Further settings remain unrealized outcomes. Their delivery register is [M2_PLAN.md](M2_PLAN.md).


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

`interfaces/cli.py` is a thin service-backed adapter. It exposes reviewed
`sync`, read-only `history`, and explicit
`inventory`/`baseline`/`verify`/`rebaseline`; renders typed
plan/refusal/result/inventory views; requests cooperative cancellation on
Ctrl+C; and never imports core, modules, or the database layer. It does not
construct a dispatcher, registry, workflow request, or runtime directly. Human
confirmation occurs only after the plan session is terminal and closed. Both
real entry points consume `sys.argv[1:]`; before the desktop exists, no
subcommand prints usage and exits nonzero.

Plan review identifies the exact runnable selection plus blocked and deferred
items. A filesystem-completed safe subset is rendered as `completed with
exceptions` and returns the documented partial exit category; it is not
collapsed into either clean success or execution failure. Detailed history uses
the same outcome/reason fields. Rename-shaped review rows prefer the workflow
view's prior target path as their displayed origin, so recase, move, and
move-update approvals show the actual old-to-new target spelling.
For an irreversible in-place update, the CLI renders the authoritative risk in
the reviewed plan and treats the exact typed `execute` response as the
destructive acknowledgement. It never guesses acknowledgement from a truthy
adapter value.

The event-v5 terminal summary is intentionally item-free. For a healthy audit,
terminal sync and integrity rendering therefore reads canonical item pages
through the finalized fixed watermark; this preserves item order even when a
fast session finishes before observation begins. If audit is degraded, the CLI
falls back to the item events it actually observed and reports the independent
audit warning rather than inventing missing detail.

The implemented options and numeric exits are recorded in
[COMMANDLINE.md](COMMANDLINE.md). The service composition root registers
plan, execution, inventory, baseline, verify, and rebaseline with their exact
pause capabilities. Each location command supplies exactly one root or retained
location id plus an optional exact selected scope and ambiguity-resolving mount;
no adapter infers location from a mapping or another argument. Rebaseline also
requires an explicit selected scope and exact boolean current-evidence acceptance
before command custody, selected-node resolution or native work. The CLI forwards
its required `--accept-current-evidence` flag into that shared admission. The CLI
has no queue control ([queue contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership));
machine output is in [COMMANDLINE](COMMANDLINE.md#machine-output). Standalone
Inventory exposes ordinary integrity selection, starts and live controls.

## M1 Shared Service

`interfaces/service.py` composes one process-local `LocalWorkflowRuntime`, the
domain-blind dispatcher, `SessionObserver`, the exact six-kind registration
table, sync
plan/review/commit sequencing, history access, controls, and primitive workflow
views. Runtime plan storage remains the existing process-local dictionary behind
named `save_plan`/`get_plan`/`drop_plan` methods; it is not a `PlanStore` and
does not survive process exit.

`_workflow_registry` is the single production workflow-registration surface.
It wires workflow-owned constructors and materializers to the detachment
contract in [DISPATCHER.md](DISPATCHER.md#public-contract). Constructors
establish the built-in checkpoints' ownership; public tests prove it. The
service adds no checkpoint certification or authority/adoption wrapper.
Each of the six registrations passes the workflow-owned disk-key reader
through unchanged ([WORKFLOWS](WORKFLOWS.md#physical-disk-scheduling-keys));
the service decides nothing about disks.
Execution checkpoints share their construction-validated immutable operation
index through the core execution snapshot while reopening detached mutable state.
This changes neither service admission nor receipt timing guarantees; the
[architecture retention account](ARCHITECTURE.md#35-plan-and-execution-types)
describes the paused-index lifetime.

Released execution tasks also expose current target-ledger Inventory reads and
selection, bound to their committed original Plan and retained execution review.
Opening needs an existing location and performs no native admission or scan.
Plan reads/detail and exact Close remain available. After the released original
execution, the same task may run ordinary Verify on successful copied paths or
its selected Inventory files, Refresh, and change Inventory visibility.
Each new session has a fresh current request/session; the original
Plan request, execution session, terminal record, and review results remain
independent. Once the original execution is released, an existing Inventory
publication remains readable during later active or paused auxiliary sessions.
The current session must still be released before selection or another activity;
live reads neither create a new publication nor grant mutation authority.
A ledger read has no scan provenance until an actual scan occurs;
later ordinary operations publish their actual scan provenance. Successful
copied paths in partial or linked executions remain eligible for ordinary Verify.
New commands may repeat it; equal command replay returns the original outcome.
The retained summary also reports whether any successful copied subject exists.
This is unavailable until terminal capture and independent of current auxiliary
activity; it guides the copied action without replacing start admission.

Inventory tasks additionally retain their exact `InventoryDetails` metadata at
task scope before terminal release drops runtime request details, including
the producing scan's exact paths and recursive subtree roots. The read summary
reduces this to a bounded scope descriptor; it never derives scan coverage from
the whole ledger projection or the user's current row choice. A legitimate
initial refusal can have no details; that typed unavailability does not prevent
custody release. A later scan that recorded nothing (refused, canceled or failed)
retains the last location-bearing metadata for fresh Refresh admission, while its
current terminal record retains the outcome. That metadata's original request
identity prevents publication as a falsely current snapshot. A check that recorded
no scan leaves the earlier one published instead, so it can run again at once: the
view belongs to the check's request, its `scan_request_id` still names the earlier
scan, and a replaced ledger still refuses it. Close retires the task metadata.
Opening the read view lazily reads one complete ledger snapshot and builds its
immutable projection, so projection construction failure cannot delay or undo terminal release. Repeated
and concurrent opens reuse one published view. Windows perform no ledger read;
current detail queries one location-scoped row id and refuses a removed or
renamed subject. Task/session/request/generation and view revision fence adoption.
Refresh follows the exact current request's terminal delivery and successful
release. Its scope comes only from a node in the retained complete view: root
means full scan, a leaf means exact path, and a folder means recursive subtree.
Warnings refuse before submission. The service creates a fresh request and admits
the location anew, retaining only the previously chosen mount as an admission
hint. Successful starts replace the released session association; old exact
start receipts remain task-owned until Close. Failed admission restores the
prior request and delivery even when the delivery factory was never called.
Fresh Refresh can recover from a location-less refusal using the current released
request and prior complete view revision; it never reuses prior root authority.
The desktop retires its prior session observation when Refresh changes that task's
session identity, then observes and releases the fresh terminal session.
Current durable evidence retains observed and attested subjects, raw scalar
values, full native identity and digest provenance separately from scan metadata.

Task-bound acknowledge/restore additionally require a current complete
publication. Execution tasks validate its location through the retained original
execution binding; no Refresh or synthetic scan metadata is required. The current
released request still owns the visibility claim and does not change identity.
The registry resolves complete missing-row membership independently
of visible filtering, windows and collapse, then reserves an original-result
entry in the 48-entry inventory command capacity. The service freezes one UTC
timestamp, retains task-owned aggregate receipts and invokes existing conditional
row writers; direct CLI visibility signatures and tuple results are unchanged.
Known applied/noop/stale/conflict counts and an unresolved suffix disclose actual
partial success. A failed row may have committed and is never reported untouched.
The existing association claim holds Close until the invocation settles and
excludes Refresh; exact successful Close retires only that task's visibility
receipts. Registry read gestures remain available during the effect. The original
aggregate is retained before complete replacement construction; failed construction
preserves reads and marks the publication dirty, refusing another visibility
effect until a complete reload. Original replay does not repeat writes or rebuilds.

Every admitted execution, inventory, baseline, verify, or rebaseline session
also receives one exact process-local detail owner: the dispatcher session id
maps to either its execution run id or its inventory request id. Terminal detail
ownership is attached before dispatcher publication and is removed by the
admission rollback if publication fails, so shutdown cannot pass an admitted
but unowned detail session. Readback remains available until explicit session
close. `close_session()`
first waits for the dispatcher's exact worker/publication/audit retirement fence;
only a successful return removes that owner and drops the matching runtime
details, with the runtime drop performed after leaving dispatcher and service
locks. Timeout, self-close, and other dispatcher-close failures preserve both
objects for retry and cannot affect another session's details. Service shutdown
leaves all owners intact after an incomplete dispatcher result or failed runtime
close. A successful runtime close clears retained plans and execution-start
claims together with both detail maps, after which the service clears the now-
ownerless session relation. A dependency-close failure preserves all four maps
for the same serialized retry.

`start_plan` delegates fresh root admission to the shared workflow candidate
route after checking command replay and before creating a request or session.
`start_task_setup_plan` and `start_task_plan_again` return an equal receipt
replay immediately, then admit the fresh Setup candidates or resolve the
reviewed identities before claiming task-start custody or creating delivery or
session work, so refusal leaves no claim. An equal retry therefore performs no
new root probe or effect. Setup admission checks distinct, nonnested roots and
uses extended-length native I/O while returning ordinary logical paths; the
service owns no path policy and does not expose native prefixes as user paths.

`start_execution(request_id, *, verify_after_execute=False,
expected_revision=None, destructive_acknowledged=False, command_id=None)`
preserves the untouched M0/CLI default and opts into the Stage 4
execute→verify workflow only when requested. An omitted revision is valid only
for pristine revision-zero selection. Edited review state requires the current
revision; commitment transitions `reviewing → committing → committed`, with
admission failure restoring `reviewing`. At the direct service boundary, an
internal replacement of an artifact under one request resets user selection
and advances that request's revision monotonically, even when deterministic
operation ids repeat. Recognized selection command ids remain retry tombstones
across that replacement, so a lost response cannot reapply old intent to the
new artifact. Workflow selection facts are the single owner of the selected
destructive-operation count, required-byte total, and closed UPDATE/MOVE_UPDATE/
TRASH/DELETE breakdown. The breakdown includes zero-valued kinds and must sum to
the destructive aggregate. Its irreversible aggregate is DELETE plus UPDATE only
when trash-on-update is disabled; MOVE_UPDATE and TRASH remain reversible. The
compatibility irreversible-update count is retained for precise file-replacement
wording and does not decide admission. UPDATE, MOVE_UPDATE, TRASH, and DELETE
require an exact Boolean acknowledgment even when the operation is recoverable;
COPY, MKDIR, MOVE, RECASE, and NOOP do not. Required bytes use the same workflow
calculation as execution preflight and are published as canonical scalar text,
while all counts stay within the bounded plan-operation SafeInt population.

The desktop execution command names the exact task id, plan request id, selection
revision, and acknowledgment in one retained intent. The adapter rejects a
request id that no longer belongs to that task before calling the application
lifecycle. The service then checks the monotone selection revision and workflow
confirmation requirement before commitment or Dispatcher submission. An exact
workflow-derived decision is reused for commitment only while bound to that same
immutable plan and deselection snapshot; direct workflow calls still derive their
own decision. This does not bypass the service's revision or acknowledgement
checks. The service retains one decision per current selection state and reuses
it for previews, projection construction and commitment. Desktop Plan view-open
captures a small internal revision/state/aggregate summary with that decision;
the projection carries its immutable selected membership. It does not build a
per-operation public preview solely to open the view. Artifact identity and
selection revision/state are checked again after projection construction before
the task owner publishes the view. The public CLI/API preview remains complete.
A selection mutation derives the next decision before publishing its deselection
and revision; artifact replacement replaces the state. Projection membership
shares the decision's frozenset. Subsequent selection edits use a separate
revision-checked internal membership read. Plan bulk and folder gestures
additionally guard the active view revision, resolve matching operation
membership entirely under the task
owner, and pass one batch to the existing workflow mutation. The browser sends
no operation-id list; navigation alone never changes selection.

Derivation also prepares the canonical selection digest. Review and confirmation
reuse those bytes only with the exact decision; commitment still checks current
artifact/selection authority and creates its timestamp at admission. Public
`ExecutionSet` construction and admission-time validation remain unchanged, and
the typed receipt follows actual admission, attachment and publication.

Retention follows the existing plan lifecycle: replacement, exact retirement and
service close release the state-owned decision. Its selected membership and
exclusions are bounded by the admitted plan's operations; count/scalar facts are
fixed-size fields, including one 32-byte digest and its object/slot overhead per
decision. No sorted digest input, encoded payload or additional operation index
is retained. Preview operation DTOs are constructed for each response,
not stored in the decision cache. Exclusions remain newly retained state even
when membership is shared; the projection-only memory fixture does not measure
this service retention. Owner tests account for sharing and invalidation rather
than claiming zero additional memory.

An exact
retry recovers the retained command or application receipt; changing any snapshot
field under the same command id is an intent conflict. In the desktop flow, changed Setup
or explicit Plan again creates a new task, while the old plan slot stays
immutable. Plan again asks the backend to resolve the task's admitted
volume identities into freshly admitted roots; it never submits the old display path
or copies selection state. Only a failed admission restores `reviewing` today;
a preflight refusal after successful admission leaves selection committed. M1
does not add terminal subset retry or reopen that committed selection. Its
recovery is explicit Plan again, fresh scans, and new review/authorization. This
also accounts for source or target files removed while freeing disk space;
neither an old selection digest nor a new free-space reading certifies an
unchanged filesystem. The direct-service replacement behavior above is not a
desktop recovery command.
Folder gestures expand only toggleable descendants; a
safety-disabled row remains disabled without making selectable siblings inert.
The execution, baseline, verify and rebaseline registrations supply their
runtime's `settle_canceled_*` settlement and its `settle_failed_*` settlement
for a resumed session that fails before running again; the service does not
decode continuations or decide cancellation or failure policy. Retained `HistoryRunSummaryView`
exposes primitive lifecycle/watermark fields, filesystem/integrity/recording/
audit axes, disposition, cancellation, headline, counts, and bounded phases,
using the same workflow classification source as live result views, plus the
run's ledger membership (`current`, `earlier`, `unrecorded` or `unknown`, by the
[DATABASE](DATABASE.md#ledger-instance-and-ids) read rule; `read_ledger=False`
reads no ledger and reports `unknown`, or `unrecorded` as always). Ordered
canonical items and reliable receipts are separate bounded page views; a
`HistoryEventView` exposes sequence/time/schema/body type,
disposition/hash/link/rejection metadata, and an optional body rather than
fabricating a live session event for a hash-only receipt. All detail readback
remains page-bounded. Every current event view requires nested schema version 5;
byte/size/nanosecond fields in public views are canonical `Scalar64` strings,
while counts, cursors, and revisions remain exact JavaScript-safe integers.
The host checks terminal records and reduces ordered v5 events before any
page read. The browser validates the complete v7 snapshot before adoption,
including result consistency, lifecycle, identity and timestamps. Python
snapshot tests cover progress and attempts. Node tests cover snapshot
admission, stale sessions and terminal presentation. A rejected response
leaves the previous observation in force.

The reliable-event byte wall is enforced once by `canonical_event_bytes`
before EventHub mutation. ASCII and mixed-Unicode exact-maximum/plus-one
cases prove its UTF-8 accounting. Persistence readback retains exact
timestamp, Unicode, scalar and cross-field validation.

Verify copied reads successful copied paths from the task's retained
execution binding and uses the existing ordinary-integrity route. It has ordinary
session/history identity, bounded latest results and current-session controls.
There is no manual runtime kind or first-attempt receipt. Its result never
changes original execution or automatic verification truth.

The current public service surface includes:

```python
NamiSyncService(ledger_path, history_path, *, settings_path=None)
validate_database_contracts() -> DatabaseContractView
initialize_database_contracts() -> DatabaseContractView
upgrade_database_contracts(*, create)
    -> tuple[DatabaseContractView, tuple[tuple[str, int, str], ...],
             tuple[tuple[str, str], ...]]
validate_database_paths() -> None   # ValueError for an invalid path
check_databases() -> DatabasePairCheck
backup_databases() -> DatabasePairBackup
review_restore(role, backup) -> RestoreReview   # a listed backup, by name
restore_database(role, backup, *, listed=False) -> DatabasePairRestore
list_database_leftovers() -> tuple[DatabaseLeftoverListing, ...]
delete_database_file(role, token) -> str   # one reviewed backup or temporary
list_locations(*, after=None) -> LedgerLocationPageView
read_location_counts(location_id) -> LocationCountsView | None
review_forget(location_id) -> ForgetReviewView | None
commit_forget(location_id, token) -> ForgetResultView   # or ForgetRefused
read_settings() -> SavedSettingsView
save_changed_settings(patch, *, all_details_days=None, changes_days=None) -> SettingsSaveView
review_prune(*, all_details_days=None, changes_days=None) -> PruneReview
commit_prune(token, *, all_details_days=None, changes_days=None, enable=None) -> PruneResult
disable_auto_prune() -> SavedSettingsView
prune_status() -> (running, failure, last)
start_auto_prune() -> None
review_purge(location_id) -> PurgeReviewView | None
commit_purge(location_id, token) -> PurgeResultView     # or PurgeRefused
start_plan(source, target, *, deletion_policy=None, command_id=None)
    -> PlanSession
start_task_setup_plan(task_id, source, target, options, *, command_id,
                      signature, delivery_factory)
    -> TaskStartView | TaskStartOutcome
start_task_plan_again(old_task_id, request_id, *, source_mount, target_mount,
                      command_id, signature, delivery_factory)
    -> TaskStartView | TaskStartOutcome
start_task_replacement(old_task_id, session_id, task_kind, folders, options, *,
                       accept_loss, retire_plan, command_id, signature,
                       delivery_factory)
    -> TaskStartView | TaskStartOutcome | ExecutionAdmissionView
reobserve(session_id, sink, from_sequence) -> SessionRecordView
unsubscribe(session_id) -> None
close_session(session_id) -> None
drop_plan(request_id) -> None
preview_selection(request_id) -> SelectionPreviewView
mutate_selection(request_id, expected_revision, *,
                 deselect=(), reselect=(), command_id=None,
                 intent_scope_revision=None)
    -> SelectionMutationView
start_execution(request_id, *, verify_after_execute=False,
                expected_revision=None, destructive_acknowledged=False,
                command_id=None)
    -> ExecutionSession | ExecutionAdmissionView
start_inventory(*, root_path=None, location_id=None,
                selected_paths=(), selected_mount=None,
                selected_ids=None, command_id=None) -> LocationSession
start_baseline(*, root_path=None, location_id=None,
               selected_paths=(), selected_mount=None,
               selected_ids=None, command_id=None) -> LocationSession
start_verify(*, root_path=None, location_id=None,
             selected_paths=(), selected_mount=None,
             selected_ids=None, command_id=None) -> LocationSession
start_rebaseline(*, root_path=None, location_id=None,
                 selected_paths=(), selected_mount=None,
                 selected_ids=None, command_id=None) -> LocationSession
reobserve_task(task_id, session_id, sink, from_sequence)
    -> SessionRecordView
release_task_session(task_id, session_id, delivery)
    -> TaskSessionReleaseView
close_task(task_id, session_id, delivery) -> TaskCloseView
list_unacknowledged_missing(location_id) -> tuple[InventoryRowView, ...]
list_stale_inventory(location_id, verified_before) -> tuple[InventoryRowView, ...]
acknowledge_inventory(command_id, location_id, row_ids, *, changed_at)
    -> tuple[InventoryDispositionView, ...]
restore_inventory(command_id, location_id, row_ids, *, changed_at)
    -> tuple[InventoryDispositionView, ...]
read_semantic_settings() -> SemanticSettingsView
commit_semantic_settings(patch: SemanticSettingsPatchView) -> SemanticSettingsView
read_setup_options() -> SetupOptionsView
commit_setup_defaults(patch: SemanticSettingsPatchView) -> SetupOptionsView
read_presets() -> PresetsView
probe_presets() -> PresetProbeView
save_sync_preset(name, source, target, options) -> PresetChangeView
save_inventory_preset(name, root) -> PresetChangeView
rename_preset(name, new_name) -> PresetChangeView
delete_preset(name) -> PresetChangeView
reorder_presets(kind, names, from_index, to_index) -> PresetChangeView
recover_presets() -> PresetChangeView
apply_preset(name) -> PresetApplicationView
list_history(limit=50, *, read_ledger=True) -> tuple[HistoryRunSummaryView, ...]
list_history_page(limit=50, *, activity_kind=None, since=None, until=None,
    after=None, read_ledger=True) -> HistoryRunPageView
get_history_summary(run_token, *, read_ledger=True) -> HistoryRunSummaryView
save_history_note(run_token, expected, note) -> HistoryNoteSaveView
get_history_items(run_token, *, after_order=0, through_order=None,
    removed_item_count=None, limit=256) -> HistoryItemPageView
get_history_events(run_token, *, after_seq=0, through_seq=None, limit=256)
    -> HistoryEventPageView
read_execution_evidence(run_token, subjects)
    -> ExecutionEvidenceWindow
read_task_execution_summary(task_id) -> RetainedExecutionSummary
read_task_execution_items(task_id, operation_ids)
    -> RetainedExecutionItemWindow
read_task_integrity_items(task_id, operation_ids)
    -> RetainedIntegrityItemWindow
read_task_execution_evidence(task_id, operation_ids)
    -> ExecutionEvidenceWindow
```

The preset methods (M2-B13a) forward primitive workflow views: the runtime owns
the presets store and fresh admission of each saved location. A change or apply
returns its refusal as a refused view; the two reads raise only when
`presets.json` is misplaced on settings or a database file. Saves take `LocationCandidate`
values the adapter resolved from its own folder slots; no CLI command reaches
presets. Their bridge commands are in [BRIDGE](BRIDGE.md#preset-values).

The History reads forward the runtime's existing readers unchanged and write
nothing. The desktop reaches `list_history_page`, `get_history_summary` and
`get_history_items` through the task lifecycle port as plain, task-free reads;
its commands fix the page sizes and answer reader states in band
([BRIDGE](BRIDGE.md#history-values)). A summary's `subject_location` is the
runtime's display lookup ([HISTORY](HISTORY.md#incomplete-runs)); no adapter
resolves a location itself, and none words an unfinished purge, forget or
restore: both show the summary's `unfinished` sentence. The CLI's human output shows a
recorded or forgotten path beside the id; its `--json` summaries hold all of
them and `history_holds`.

The location methods and `list_database_leftovers` (M2-B3a) serve the desktop's
Locations and Database pages through the same port, again task-free
([BRIDGE](BRIDGE.md#data-page-values)), as do the check, backup, restore review
and restore (M2-B3b), whose backup is `listed`: a name looked up among the
backups beside the database, where the CLI passes a path. The CLI uses the
location methods and lists leftovers through `check_databases`. The service owns the in-window gates
of a forget, a purge ([DATABASE](DATABASE.md#forget)) and a ledger restore
([DATABASE](DATABASE.md#data-protection)), and runs these, a leftover listing or deletion,
a check, a backup and a History restore one at a time, so none of them makes
another refuse as in use.

The desktop lists reset archives with the backups. Restore looks up each
exact name again under the same claims. Archives cannot be deleted.
Database reads and saves pruning days through the CLI's settings owner.
Each save changes one field and returns both limits. A conflict leaves
the saved limits in effect. They stay separate from Setup defaults.
Prune review waits its turn. Commit waits for an automatic batch or a
file listing and can refuse while other maintenance runs.
Closing names the prune and waits through recording.
Only a completed counted prune can enable automatic pruning. A compaction
failure still counts as completion. A changed pair at the settings write
leaves the switch off. A failed settings write preserves the prune result
and reports that automatic pruning could not be enabled.

The desktop starts one worker after ordinary commands open and after
each successful task settlement, following renderer collection. Passes
never overlap. Each batch rereads settings in its own service idle
interval. A waiting start gets the next interval. Manual database work
goes first after the current batch, and closing prevents another batch.
Busy History, a refused interval or unreadable settings end the pass
quietly until another settlement. Completion or failure suppresses
further passes for that local date in this window. A completed manual
prune, a History restore here or a switch change clears the failure and
allows another pass. Nothing schedules work at midnight.
History shows original counts and pages through the remaining items.

`read_execution_evidence` is a read-only forwarding surface. The runtime owns
the reusable ledger reader and the workflow owns all five-state attribution.
The retained-task read resolves requested operation IDs against the workflow's
retained review and derives the evidence subjects from that review, including
complete-run target-ownership uniqueness. The service and bridge carry the
result without reclassifying database facts.

The plan/session lifecycle deliberately has two live service surfaces. The
session-oriented family is `start_plan`, `reobserve`, `unsubscribe`,
`close_session`, and `drop_plan`; the CLI currently calls `start_plan`,
`unsubscribe`, and `close_session`, while the other two remain supported direct
service operations. The task-bound family is `start_task_setup_plan`,
`start_task_plan_again`, `start_task_replacement`, `reobserve_task`,
`release_task_session`, and `close_task`; the desktop bridge reaches them through `TaskLifecyclePort`.
Neither family is dead code. Both delegate to the same application authority:
starts use the `TaskLifecycle` command/admission path, both reobservation forms
share
`_reobserve_session`, session/task settlement shares `_settle_session`, and
direct plan drop uses the same exact plan-retirement owner as task settlement.

### Task lifecycle ownership

Exact wire and scalar encoding live in [BRIDGE](BRIDGE.md). Implemented lifecycle is described here; [DEFENSE](DEFENSE.md) owns quantitative authority and boundary policy.

Workflow owns parsing, fresh admission, and canonical Setup. The application
lifecycle owns command effects, domain-effect receipts, exact task/session
association, compensation, and logical settlement. Every admitted session,
including a direct CLI session without a desktop task, receives an application
association. Dispatcher independently owns session admission, custody,
concurrency, control, and close. The service-owned `SessionObserver` is
implemented in `interfaces/session_observer.py`; it alone owns adopted stream,
callback, thread, and subscription lifetime. External release waits for every
retained worker. Callback self-release skips self-join but leaves the exact
physical subscription observer-owned until that callback unwinds, so a
concurrent external release can still wait truthfully.

The adapter owns bounded command response replay, observation generations,
terminal evidence, connection and presentation state.
Its process-live task binds at most one current session and keeps a published
H2 plan immutable without inventing domain lifecycle or volume locks.

An attachment rejected before execution delivery capture releases its
reservation. After capture the adapter restores the prior delivery only
when the original receipt is absent. If reading or publishing that receipt
fails, complete the response for all participants as uncertain and retain
its identity in the same bounded response slot. Task listing retries only
that receipt read outside the registry lock. On reconciliation, preserve
reduced evidence for an admitted session or restore the released Plan.
Neither path submits work. Close cannot consume the prior Plan while an
execution delivery is unresolved.

The page requests that listing itself when Execute ends uncertain. The host
has finished the original command by then, so a list requested afterwards is
conclusive. One requested earlier is read again. A listed execution settles
the attempt. Without one, the attempt ends and the Plan is read again, and
only a selection that is still editable says that Execution did not start. A
failed list leaves the attempt held, and selecting the task reads it again.

The lifecycle owns task existence and its capacity slot; the adapter attaches
delivery state to a slot holder through the delivery factory. This paragraph
owns the task drop order. Shell close and task close retire the task in the
lifecycle, which keeps its slot counted until the slot is released after
detach: the service's one `_drop_task` calls the adapter's `detach` callable,
passed in by that close call, then frees the slot, then retires per-task
service and runtime state. `detach` removes, under the registry lock, the task
entry, both view maps and every start response the task owns, and writes the
close tombstone; a concurrent close of the same task waits until the first close
returns before it answers `closed`. A create racing a close therefore meets
truthful capacity until the slot is released and never finds an adapter entry
without a slot. If `detach` raises, the slot stays leaked for the process
lifetime, the task stays listed, and a retried close answers unavailable. A
failure after `detach` leaves the adapter consistent and a retried close
replays its tombstone. The lifecycle never calls the adapter under its
condition.

Only complete review generations and compact overlays become task state.
Terminal reconciliation repairs delivery gaps; full result items and transient
hashes never enter JavaScript. Server projections own hierarchy, scope, paging,
and framing. Task reads rehydrate the UI, exact release removes session custody,
and close destroys task presentation/receipts. Interfaces follow and recheck
bridge authority around outside work.

Plan and Inventory sort siblings by filename, size or modification time in
their server projections. Sort keys derive from workflow-owned facts. New views
and reset use canonical path-key order. Sorting reorders presentation before
windowing and preserves domain selection, recursive scope, execution authority
and execution order.
Revisions, indexes, anchors and late-response guards follow the shared sorting
contract. [Sorting contract](PRESENTATION.md#search-filters-sorting-and-follow)

External values are validated before presentation construction. Numeric
encoding follows bridge/defense domains and identity remains non-arithmetic.
Execution evidence is an atomic ledger view, never later-start authority; exact
classification lives in the bridge and [DATABASE.md](DATABASE.md).

`DatabaseContractView` contains `state`, `reason`, `facts` and `guidance`, for
in-process callers only: no bridge command returns it. The guidance states the
condition, and [each interface words the next step](#database-guidance); reset
directions are reserved for confirmed incompatibility on stable evidence.
Observed cold-file drift receives bounded validation retries and then retry
guidance without reset advice. Its validation method is strictly read-only and
classifies the ledger/history mains plus WAL/SHM/journal sidecars as fresh,
ready, migration-required, incomplete (one database missing), or refused.
Initialization is a separate call and
never resets an existing file. Adoption, used only by the desktop once it has
pinned a ready pair's files, adopts both databases and validates the pair live;
a pair it cannot adopt gets the cold classification's result. Upgrade is another separate call, made before
the process opens either database: it migrates an older pair, or, when the
caller permits creation (`create`; desktop startup does, a CLI command only
with roots), creates the missing database of an incomplete pair after
migrating the present one when NamiSync 0.1.0 wrote it, and returns any other
pair unchanged. It returns the
resulting contract and, to in-process callers only, the role, source schema
version and backup path of each database it migrated, and the role and path of each database it
created (no bridge shape carries them;
[DATABASE](DATABASE.md#migration)). Check, backup and restore
are three more, made whether or not the process has the databases open and on the
pair as found, never migrating, completing or creating: each returns the
workflow's result (`DatabasePairCheck`, `DatabasePairBackup`,
`DatabasePairRestore`, to which the service adds the command line for a
restore that must wait until NamiSync is closed), none exported from the service
module. The CLI prints them
([COMMANDLINE](COMMANDLINE.md#maintenance-commands)); the bridge projects them
for the Locations and Database pages ([BRIDGE](BRIDGE.md#data-page-values)). Sync and location CLI
compositions validate, and migrate a NamiSync 0.1.0 pair or complete an
incomplete one, before their first admission; fresh sync review remains
database-free until execution commitment.
Execution, inventory, integrity, and direct inventory-visibility mutations
revalidate and ensure the pair before any history observer can open. The
standalone read-only history composition intentionally does not require or
create its missing ledger peer. Typed admission refusals, including its first
history read, use CLI exit 3; other history read failures retain exit 4.

History summary/page limits are `1..256`. Omitting `through_order` or
`through_seq` starts a fresh traversal and captures the current durable
watermark in the read transaction; callers reuse that returned watermark on
later pages for a stable prefix while recording continues. A later item page
also repeats the first's `removed_item_count`
([History](HISTORY.md#pruning)). Caller-supplied event
watermarks are inclusive upper bounds in a sequence space where omitted lossy
events create legitimate gaps. Pages decode and return at most the requested
limit; an indexed lookahead decides whether more reliable events exist.
Summaries decode no event payloads and may represent a nonterminal run as
`completion_status="incomplete"`, with nullable terminal axes plus its current
state, phase, committed sequence, item count, and commit time. After a restart
the service exposes that committed prefix as incomplete; it does not infer
`INTERRUPTED` or claim execution resumability without M2 custody.

If a fresh event traversal's `after_seq` is ahead of the durable window, its
empty page reports the durable `through_seq`, preserves the supplied cursor as
`next_after_seq`, and sets `has_more=False`. That traversal is complete; a later
check omits `through_seq` again rather than combining the older watermark with
the preserved cursor. Explicitly supplying a watermark below `after_seq`
remains invalid. Every request also verifies the run's official maximum event
sequence, even when traversing an older fixed watermark.

Reliable-event pages are the catch-up source after an ordinary subscriber
reports `Gap`: retain the last successfully applied non-`Gap` sequence rather
than the synthetic `Gap` envelope's sequence, fetch through one fixed committed
sequence, apply available recorded/duplicate envelopes by sequence, report any
hash-only rejection receipt, consult the summary for
terminal truth, then resubscribe after the watermark, repeating with a fresh
traversal if live replay or durability advanced again. Missing sequence numbers
may be lossy `Progress` events, which history deliberately does not retain, and
are not themselves durable history loss.

`admit_location_candidate()` exposes the workflow-owned typed candidate result
for literal input or remembered identity; `remembered_locations()` returns its
bounded source, target and pair suggestions and, read in the same transaction,
the instance id of the ledger they name locations of. A candidate remembered
from them carries it, and admission raises `RememberedLocationReplaced` when the
ledger it looks the id up in is another one; a restore changes that instance
([DATABASE](DATABASE.md#ledger-instance-and-ids)). An id typed on the command
line carries none. Their immutable types remain with
the workflow owner rather than becoming a second service/bridge view registry.
Fresh Plan and Inventory starts display their review shells as soon as the
local attempt begins: Checking folders precedes dispatch, then Planning or
Scanning. This presentation does not admit a task or publish partial results.
The original start delivery retains custody, including its explicit Check
outcome action and unknown-outcome fence; a definitive admission refusal
returns to editable Setup. An admitted session retains its shell through
terminal delivery, release and review loading or failure. Plan again and batch
starts retain their existing task/coordinator ownership.

Typed/picker/recent Setup commands adapt these application APIs. Reading
suggestions or admitting a candidate creates
no task, session, location, mapping, run or recent activity.

The desktop's separate `probe_recent_pairs` read composes remembered pairs and
the existing fresh candidate resolver without issuing choice/continuation slots.
It returns the ledger instance of the pairs it probed with at most five pair
identity tuples and raw endpoint states, deduping at most ten location probes.
Availability is presentation evidence only; selecting an online pair and
starting still use ordinary fresh admission. The browser loads Setup before
probing, coalesces refreshes and rejects superseded, identity-mismatched or
other-ledger observations. No background polling is introduced.

Location starts use the same candidate admission route, preserving their
existing five-state resolution synchronously before dispatcher
admission and return a primitive `LocationSession`. An unresolved binding raises
`LocationResolutionError` with a `LocationResolutionView`; the adapter renders
offline, ambiguous, missing-root, and unavailable-root guidance without
starting work. `LocationResolutionView` carries primitive state, root/id,
selected mount, candidates, and detail.
`InventoryDetailsView` adds request/scope, observed/missing counts,
completeness, and primitive typed warnings. `InventoryRowView` carries
primitive path/presence/evidence fields. `list_inventory()`,
`list_unacknowledged_missing()`, `list_stale_inventory()`, and
`mapping_ids_for_location()` expose role-free reads without leaking
repositories or domain objects. Visibility mutations return the recorder's
typed disposition per row; a retry reuses the gesture id, derived per-row
receipt ids, and the original UTC timestamp.

The id-based location form rejects an explicit empty collection and ids from a
different location. Row ids remain exact subjects. Folder node ids resolve
through the location-scoped workflow tree using the bridge-owned opaque codec.
Refresh carries a recursive subtree root so it can discover new descendants,
while integrity freezes the indexed subtree to exact paths before admission.
Path-based CLI calls retain their existing full/exact behavior.
The desktop Inventory view separately owns an initially empty file selection.
Its bounded node gesture resolves matching files across complete server-side scope, requires the
current released publication and advances the existing view revision. It does
not call the location service, claim a session, or decide baseline/verify/
rebaseline eligibility. Folder/header/highlighted-range gestures respect current
search/facets, including collapsed and off-window matches. Total selection still
includes hidden files; starts freeze that complete selection. Independent
revisioned highlights reuse Plan's range reducer, without its operation policy.
Replacement retains surviving exact file selection and highlighted node identities,
including anchor/focus, within the same location; advancing revisions reject old gestures.
No view, first or replacement, starts with a file acknowledged as missing selected:
hidden by default, it would make every check of the selection report it missing. The
user can still select it under the Acknowledged filter, until the next replacement.
Inventory tasks also admit ordinary baseline, verify and confirmed rebaseline
sessions after exact prior release. They retain task kind `inventory` and have no
Plan token. `task-integrity` associations can be followed by another ordinary
operation or Refresh; original start receipts remain recoverable until Close.
The adapter freezes nonempty selected file paths at the current publication
revision before admission. Empty selection is never a full-location request.
Each newly admitted ordinary session replaces the latest ordinary result overlay;
failed admission restores the prior session, publication and results. Pause,
resume and cancel require the exact current ordinary task/session.
Read-only Follow lookup uses that same current association and its frozen scope,
while the displayed Inventory publication may precede the auxiliary request.
It resolves current integrity-item identity through the retained projection,
without admitting effects or changing scope. BRIDGE owns request validation and
PRESENTATION owns visible-ancestor and passive reveal behavior.

Terminal release captures ordinary results before Dispatcher/detail cleanup and
retains the actual workflow scan details for current-ledger publication. Result
facts are bound to request/session/mode/location/row and remain separate from
ledger evidence, execution outcomes and automatic verification. Live loss is
marked incomplete until terminal reconciliation replaces the complete map,
including an empty result. Refresh retains these prior activity facts; Close
retires them. Standalone desktop controls expose these starts and current-session
controls with bounded row/detail results. Execution tasks reuse these ordinary
sessions for selected current-state Verify or server-derived copied-file scope.
Successful copied paths may be verified again after partial or linked executions;
the action neither changes checkbox selection nor rewrites execution truth.
If a queued or resumed activity becomes unresolved at wake-up, its retained
`InventoryDetailsView` carries the same state/candidates and the CLI renders the
same corrective guidance. A provisional ambiguous binding exposes no selected
mount; only an actual prior explicit choice is reported as selected.

Session-creating plan, execution, inventory, and integrity commands use bounded
command-id stripes for same-command single flight while disjoint commands may
enter lower application work concurrently. `TaskLifecycle` is the sole
domain-effect receipt authority and owns exact session associations; Dispatcher
custody is not a receipt lifetime. Every admitted direct or task-bound session
receives an application association before publication.

Desktop transport retains original responses for the effect/lifecycle
commands listed in BRIDGE, using existing bounded custody. Read-only observation
cannot call the mutation handler or replace application effect receipts. A bounded
observation round reports pending or unavailable communication without abandoning
the original promise; late valid completion reaches its issuing owner. The five
current-state commands instead use revisioned refresh or deliberate folder rechoice,
without claiming that current state proves an earlier effect's outcome. Retained
originals remain recoverable until capture/ACK (including fixed unusable result
classification) or document/host
ownership ends; actual worker settlement remains independent. BRIDGE owns the
wire shape, bounds, acknowledgment ordering and observation budgets. CLI and
direct service behavior retain their existing contracts.
Each issuing page owner retains the bridge's stable recovery handle instead of
copying its pending, checking and unavailable state. Review uncertainty stays on
its retained review and execution-control observation on its issuing control
attempt; workflow stages and exact ownership guards remain page responsibilities.
Execution and ordinary Inventory start/control callbacks share only owned-handle
attachment and repaint. Their callers retain the ownership predicate and feedback,
including independent Cancel and Refresh's feedback-only notifications. Result
settlement and Check routing remain with those callers and the original bridge
attempt; sharing does not add a second request or recovery state machine.
An explicit Close after a fixed
review/control error uses the existing exact task/session cleanup; it neither
replays the uncertain action nor claims its outcome is known.

Direct start receipts retire after successful direct `close_session`. A task
start receipt survives terminal-session release and retires only at task close.
Selection-mutation receipts survive artifact replacement and retire with the
exact plan on `drop_plan` or service shutdown. Other application receipts retire
with their owning session, plan, task, or service shutdown. Receipt lookup joins
an active direct close or full task close rather than replaying a closing
session; task replay remains available during terminal-session release.

The adapter may independently retain bounded transport-response replay for
plan/inventory starts, Plan again, replacements, Inventory Refresh and ordinary integrity starts. One entry contains only command id, wire intent, in-flight/result
delivery state, and an exact `TaskStartView`; it contains no resolved root,
session association, compensation, observer resource, or cleanup authority. A
retained successful response may therefore replay before resolving expired or
evicted source/target slots. A fresh resolution refusal for which no response is
retained creates no application receipt, association, observer, or dispatcher
session. Inventory Refresh and ordinary integrity starts additionally retain their original failure result at
the adapter until task Close, preventing the same command from becoming a new
activity after admission conditions change. Other start refusals are not cached.

`TaskLifecyclePort` exposes lifecycle-only shell create/close; Setup option
reads, preparation and default commits; task-bound starts (Setup plan and
inventory, inventory refresh and integrity, Plan again, replacement and execution) and
execution recovery; task-bound reads of plan setup, projections, selection
membership, inventory detail, a released scan's details, execution summary, items
and evidence, integrity items and copied paths; inventory visibility changes;
cancellation, pause and resume, Pause all, Resume all and Cancel all across task sessions,
exact task/session reobservation, terminal-session release,
and task close. A shell owns only its task id; it creates no request, plan,
session, observer, or domain result. The application mints the task id and
supplies it to the factory before publication or dispatcher admission. A
factory may create provisional adapter state; its own call frame discards that
state on failure, and no application or service rollback refers back into the
adapter. The web registry enumerates only successfully published tasks.
Follow-up delivery factories share one typed private snapshot and capture/restore
owner. Their callers retain admission, effect ordering and the different result-map
copy policies. Rollback restores prior delivery and execution facts under the task
condition while advancing generation to retire the previous sink.
Transition summaries and installed diagnostics read named snapshot fields.

The same lifecycle owner atomically claims a published blank task for its first
plan or inventory session, preserving attach-before-schedulability. Competing
starts cannot attach two sessions; refusal rolls back that claim and leaves the
original shell. A single Close of a blank task is refused while a start that has
attached is not yet published or undone, and changes nothing: claiming the task
would end that start's delivery. Once the start is published, Close names its
session; once it is undone, the task is blank and closes. A start undoes only what
its own attachment set, because after a refused one the next start may already hold
the task ([BUG-0481](BUGS.md#bug-0481)). Every start claim and start replay refusal, execution
included, maps through the service's one start-error table to a port error, so
none reaches the bridge raw; BRIDGE [Fixed errors](BRIDGE.md#fixed-errors) owns
the codes. Close joins the existing owner transition. Inventory records
its own kind and retires its exact detail without inventing a plan or mapping.
Each started task has one Setup record on the lifecycle owner (M2-B9a): its kind, its
options, and per folder the admitted volume identity and relative path. It holds
no ledger id, drive letter or absolute path, is published with the first session
and stays whether that session completes, fails or is canceled before any plan
or scan. It is process memory: nothing is written to disk, and it ends with the
task. Plan again, its readiness and Edit setup all read this record; the plan
artifact adds only the mounts it was reviewed at, as a place to look for the
volume. `task_port.admit_task_setup` finds the folders again by identity
through the presets' admission, never by an earlier letter. Without a mount to
look at, a volume mounted only in a folder reads as offline there, as it does
for a preset ([BUG-0474](BUGS.md#bug-0474)). The web registry keeps the started display paths for wording only, and decides
whether Edit setup is offered (`can_edit`): a started Setup, no session running, paused or
held, and no close in progress. That lets a draft open; it is not eligibility to
replace the task, and it can stay true briefly while an execution start is in
transition, until the new session is attached.

Task enumeration stays lightweight; `read_setup` returns one default/frozen
snapshot, keeping roots and options out of aggregate lists and small async
responses. The browser's serial pair coordinator uses ordinary independent
starts and never rolls back previously admitted rows.

The page adopts an admitted Plan, inventory or Plan-again start's exact task,
request and session identity before refreshing the task list and invalidates
list reads launched before admission. A newly observed session starts active
and unreleased; a late start receipt for the already observed session preserves
its newer state and release observations.
Task-list observation failure cannot restore the prior terminal presentation.
Replacing a session stops its prior observation before attaching the new one. Callbacks
from the old session cannot update or release its replacement. A session change
implies execution only for the same sync-plan request, so a fresh Plan request
does not inherit execution state from a retained review.

Picker ambiguity uses a non-startable continuation in the adapter's existing
bounded slot table. It retains reviewed identity and current mount ordering,
accepts only an explicit indexed choice, then repeats workflow admission before
publishing a resolved slot. It introduces no application receipt, session or
durable activity. Exact continuation encoding, expiry and prepublication size
admission are owned by BRIDGE.

A task-bound execution release supplies the record and any Terminal event
for the presented revision. Application settlement confirms the exact
task/Plan/committed selection/session/run binding and retains the
Dispatcher-owned immutable core result before any cleanup effect. The delivered view is item-free and is never
used to reconstruct that result. Capture is exact and idempotent: a retry after
partial cleanup can use the already-sealed terminal digest and retained binding
when Dispatcher custody is gone. A capture error performs no release effect.

The release then confirms service-observer release, closes Dispatcher
custody, retires the exact runtime detail, and only then optionally retires the
plan/task. The fixed cleanup owners are independently idempotent or monotone.
Terminal-session release closes only the current delivery generation; it does
not mark the retained task for retirement: Plan review and captured execution
review remain available. Execute still requires an eligible uncommitted Plan.
Explicit task Close instead reserves retirement after any
already-reserved follow-up transition settles. Execute reserves that transition
under the task condition before application work, so Close-first refuses every
Plan view, selection, and execution consumer, while Execute-first supersedes the
planning session and makes its raced Close stale. Neither condition is held
across service, workflow, runtime, or Dispatcher work.

Fresh Plan again uses the same source-task transition reservation, so Close
waits for its new-task publication or failure before retiring the source. An
exact retained Plan-again response is resolved before source-task lookup; it
therefore remains replayable after the source task closes without repeating
location resolution, planning, or native work. Fresh intent never uses that
exception: a retiring source or another source transition is unavailable.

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
- no completed scan has left something unread since the last one that read the
  whole location. Such a scan still completes, so its result cannot show it.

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

So the root of a system drive still counts as unread, and a bulk close keeps its task.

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
others unaffected. As after a failed single Close, an ended task is then left only
its own Close.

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

The registry fixes what happens to the old task when it reserves it, from two
facts the task noted of its own runs and never from History, so pruning cannot
change it:

| The old task | What happens to it | `run_token` |
| --- | --- | --- |
| Nothing it did was a run | closed | its own predecessor's, or null |
| It ran, and every run's audit is ok | closed | its last run |
| It ran, and any run's audit is degraded | kept, reason `audit-degraded` | its last run |

A run is an execution, scan or integrity session that ended with disposition
`ran`. Planning is not one, whatever its audit, and neither is a canceled scan
nor a session canceled or refused before it started; a scan that failed is one.
The last run is the task's execution once that ran, whatever checks or scans
followed it, and otherwise the latest run. A canceled Refresh, or a check
canceled before it started, after a run therefore neither replaces that run's
link nor clears its degraded audit.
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
7. The Dispatcher admits the session. If the old task will close, its plan and
   selection are retired as the last act of the admission attachment. Every
   admission refusal comes before that point, and the session cannot run until
   the attachment returns, so the replaced plan is gone before the new one can be
   saved. A start that fails after that point, which only a closing process can
   cause, leaves the old task listed without its plan.
8. The new task is published directly after the old one in the list, with its
   predecessor record.
9. The old task takes the ordinary Close and drop path, tombstone included. If
   that fails, the start still stands: both tasks stay, the reason becomes
   `close-failed`, and only Close works on the old one.

The new task alone keeps the predecessor record (task, session, run token and
reason) in process memory. A list read reports the reason only while the old task
is still listed.

One limit: the retained reply to `replace_task` lives only as long as the task it
started. If the old task was kept for its audit and the new one has since closed, an
exact replay of that command finds neither a reply nor a listed replacement, and
starts another one. The page never resends the command, and `plan_again` has the
same property.

The application lifecycle repeats the same ordering for direct callers. A task
close claim excludes a later follow-up; a prior follow-up reservation makes
close wait without holding the lifecycle condition, then revalidate the exact
session after admission or rollback. Terminal validation seals retirement
before physical cleanup. An unconfirmed close failure abandons its reservation
and leaves the plan usable, while a confirmed cleanup failure keeps the task
retirement-only for exact Close retry. Follow-up refusal or rollback clears its
start claim and restores the released planning association and receipt truth.
The durable owner-call contract is: settlement may repeat exact-owner calls,
but each exact physical transition and observable effect occurs at most once.
After failure or interruption, the whole cleanup call sequence may repeat from
current owner truth. The
observer and runtime detail/plan owners accept repeated exact-subject absence;
Dispatcher close remains strict, and only a sealed exact application settlement
interprets `SessionNotFound` as custody already absent. Plan retirement uses one
tolerant exact-token claim: a retired token produces no new work, while active
mutation and retirement remain mutually exclusive. `TaskLifecycle.publish_start`
requires a retained reviewed plan when publishing task execution and records
its original execution session identity; once recorded, the task admits no
other execution follow-up, whatever inventory or integrity starts follow.
Auxiliary Inventory/integrity
publication carries an existing plan association when present, without making
it a requirement for standalone Inventory. Plan publication deliberately does
not wait for plan retirement. Fresh service-minted plan
request ids are not intentionally reused by supported callers, so a live or
retiring collision fails fast instead of treating the id as a reusable key. The
application retains the exact association, terminal digest, settlement target,
and one coarse single-flight claim, never physical-step acknowledgements or
cursors, a sink, stream, callback, observer thread, connection,
delivery generation, or bridge response.

The web registry binds a sink to each task generation before Dispatcher
admission. Under the task condition it reduces each accepted observation
with `web/task_snapshot.py` and updates review facts. A snapshot read may
wait for a revision change. Concurrent readers see independent copies and
never delay the producer for page consumption. Shutdown retires generations
and wakes waiting readers before service observer release. The import
contract `Web task drain cannot reach domain lifecycle owners` still
forbids direct and indirect paths from `web/drain.py` to Dispatcher,
the service, lifecycle aggregate and `SessionObserver`.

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
reads after releasing it, then require the exact snapshot before returning.
The live and pre-execution fast paths do not call the ledger. A stale snapshot
returns a typed conflict and never combines old Plan structure with newer
execution facts.

`interfaces/web/_exception_graph.py` intentionally keeps the small
exception-retirement operation adapter-local because the interface import law
bars core and the drain-specific contract bars lifecycle owners. Do not relax
either boundary merely to deduplicate it; reconsider a neutral owner only if
another interface consumer needs the operation.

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
Terminal-session release closes observer and Dispatcher custody while
retaining the task and its actual terminal headline; only explicit task close
retires the card and remaining
task/plan ownership. Busy close is an exact task/session cancellation request,
then a close after presentation and release. Canceling a scan or planning from its
page is that same request without the close, so the task keeps its Setup and
bindings. A failed close leaves the task
unavailable to new Plan actions once retirement is sealed; exact Close retry and
the existing concurrent release/Close receipt convergence remain available.
Refresh reserves this inventory command capacity before claiming or scanning;
capacity refusal directs the user to close a task where they used Refresh,
Verify, Baseline, Acknowledge or Restore. It adds no per-task scan cap
and does not change Plan's single execution follow-up.
Decoupling settled command-result retention from task lifetime is proposed in
[M2_PLAN](M2_PLAN.md); it must preserve unresolved original-outcome
recovery and prevent replay after retirement. M1 retains the existing bound.

Plan task records retain the workflow's exact `sync-plan` kind across the
service and browser boundary; retained database history remains independent of
task presentation cleanup.

The host verifies exact view types, session identity, positive integer
sequences and terminal result agreement. The browser cannot infer a terminal
result from progress, lifecycle alone or a Terminal event. The task list
continues to report an active session until successful release so a page
attaching through the list must read and present its result. A failed
render retains the result for another attempt. A failed release leaves
the terminal revision readable. Acknowledging that revision again after
success is idempotent. Close waits for acknowledgement even if the
terminal record is already in memory.

Failed single-flight starts retain only a closed five-value failure code for
observation conflict, task unavailability, pending maintenance, interruption, or generic start
failure. Every participant and retained failure replay receives a fresh fixed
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

Dispatcher's existing `_AdmissionCleanup` remains unchanged. The application
cleanup contract does not claim recovery across the inherited gap between
`Dispatcher.submit` returning and application start publication; closing that
gap requires separate dispatcher/application reconciliation.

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

`SessionObserver.observe(session_id, sink)` performs a synchronous
get-before-subscribe check, returns an already-terminal view without opening a
stream, and otherwise forwards primitive session event and record views to
the sink. The desktop sink also receives the recovered lifecycle and a
session-specific failure signal. Its worker blocks on `EventStream.next()` without polling, recovers an
ejected stream from the first undelivered sequence, and never exposes the raw
stream. Any worker `BaseException`, including stream-close failure, retains only
a Boolean and `wait()` raises a fresh fixed `RuntimeError` without chaining or
invoking `threading.excepthook`. Each observation
retains only its current stream; recovery temporarily
owns the previous stream and its replacement, then closes and releases the
retired stream without accumulating a history. Stop, observation identity, and
replacement adoption share the observer lock. Cleanup snapshots current streams
under that same lock, while every stream close and worker join runs outside it.
Every snapshotted stream receives an independent close attempt even if an
earlier close raises `BaseException`; cleanup still joins and retires all stopped
observations before exposing one fresh fixed unchained cleanup failure. A stream
that remains live after its failed close retains the observation only through
the existing bounded join-timeout retry path. `SessionObserver.close()` retires
its completed observation snapshot and loop alias before raising a fresh fixed
cleanup error. An unexpected ordinary join failure follows that fixed path;
an unexpected join `KeyboardInterrupt`, `SystemExit`, or `GeneratorExit` becomes
a fresh fixed `KeyboardInterrupt`, and a join timeout remains a fresh fixed
`TimeoutError`. Stopped observations are retired in every case, while only live
observations remain for retry. Adoption closes an offer that it cannot retain
and returns no rollback or cleanup capability; an accepted subscription can be
released only through `SessionObserver`. Neither `TaskLifecycle` nor an adapter
retains observer cleanup authority. The service
converts any observer close exception to one ordinary/interrupted
Boolean before dispatcher and runtime shutdown, clears its
traceback/cause/context without formatting it, then raises a fresh fixed
`RuntimeError` or `KeyboardInterrupt` in the same categories. Observer retry,
cached dispatcher success, runtime-close ordering, and incomplete-shutdown
truth are unchanged.
Reobservation uses an explicit positive-first-desired-sequence seam. A
task-bound plan start transfers its factory-created sink directly to the
service observer during admission; direct CLI starts remain session-oriented
and observe afterward. In both forms the sink is excluded from receipt identity,
and attach failure or a shutdown race rolls back the unpublished application
liabilities and starts no work. Unsubscribe delegates only to the service
observer, which closes the current stream before joining its worker; a racing
replacement is either included in that cleanup or rejected and closed by the
worker. Service shutdown closes all observer streams and joins all observer
threads before
dispatcher shutdown, then closes the workflow runtime last so audit finalization
cannot reach a closed history store. A join timeout retains the unjoined
observation and makes the service close fail; later close retries that join, and
cached success is unavailable until it completes. If dispatcher shutdown
reaches its deadline with unfinished custody or observer work, the service
leaves the runtime open and a later `close()` retries shutdown. A complete
dispatcher result is cached,
but the overall close becomes final/cacheable only after runtime dependency
closure also succeeds; a dependency-close exception leaves its store retained
and a later serialized `close()` retries that step without repeating dispatcher
shutdown. The runtime serializes its own store-close attempt as well, so a
concurrent caller cannot return success before an earlier close fails. Once the
first shutdown attempt begins,
the domain facade rejects new starts, plan/selection/settings/inventory/history
access, mutations, and new observation even when dependencies remain open for
settlement. Existing session status, control, unsubscribe/wait, explicit
session close, and the shutdown retry remain available for cleanup.

`cli` and `web` occupy one import-linter layer above `service`: neither adapter
may import the other, and the service may import neither adapter. Stage 6 adds
`interfaces.launcher` as the top layer. Its console and GUI functions import
only the selected sibling lazily, so explicit CLI work never imports pywebview.
The `interfaces` package initializer preserves its public `main` entry point
through a lazy wrapper.

## Desktop host, package, and release criteria

### Launch and installation

Windows shell grouping uses the stable process AppUserModelID
`NamiSync.Desktop`, set before native window creation. This is independent of
sync-task IDs, package version, data directory and the existing instance mutex.
The host passes the packaged reviewed full-color ICO to pywebview for the
taskbar and Alt+Tab; the extended caption no longer draws the icon or title.
Portable executables embed the same artifact. No shortcut,
registry installation or elevated launch is required to establish this identity.

NamiSync has one GUI implementation and two correctly classified Windows entry-point families. `namisync` and `python -m namisync` are console entry points; without a subcommand they show usage and direct the user to `namisync-gui`. `namisync-gui` is a GUI entry point and does not retain a console window. `interfaces/launcher.py` owns `main(argv=None)` and `gui_main(argv=None)`; CLI work must not import pywebview. The GUI launcher resolves the local application paths before importing the web host.

GUI arguments are closed: no arguments or one absolute local `--data-dir PATH` (including equals spelling). Unknown/positional/repeated/missing arguments and relative or non-local paths fail before directory creation, mutex acquisition, logging, or pywebview import. A dependency-free Win32 `MessageBoxW` reporter with caption `NamiSync - Startup Error` shows actionable startup failures when no console exists. Logging records failures once available; a second-instance activation is the settled non-error case. The holder takes its mutex before it creates and shows its window, so a second launch polls for a shown window for about two seconds and foregrounds it once it is shown. A window found but not shown counts as none: the window is hidden as its holder closes, and restoring it would show the dying window again, so a second launch never restores or foregrounds a hidden window. It restores the window first only when it is minimized; any other window is only foregrounded, because restoring would un-maximize a maximized window and would show one its holder hid after the check (a minimized window hidden in that instant is the remaining case). If no shown window appears it asks for the mutex once more and starts as the primary when the holder has exited meanwhile; otherwise the holder is still starting or closing (its window not yet shown, hidden or already gone), and it reports "Another NamiSync is starting or closing. Wait for it to finish, then try again."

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

The native bridge separates admission from completion only for `create_task`,
`start_plan`, `start_inventory`, `refresh_inventory`, `acknowledge_inventory`,
`restore_inventory`, `plan_again`, `replace_task`, `start_execution`,
`probe_recent_pairs`, `release_terminal_session`, `close_task` and
`close_tasks`. CommandSpec owns that
classification; custom commands and ordinary Python dispatch retain synchronous
results. The host binds the dispatcher to its existing DocumentChannel after
construction. A genuine document replacement permanently retires command and
completion delivery for this window, while admitted handlers continue through their existing task/session
owners. Close rejects new admission, wakes snapshot readers and retires completion
delivery before waiting for both native and command workers. A bounded wait
failure leaves shutdown retryable and cannot close the service under live work.
BRIDGE owns the exact delivery phases, bounds and recovery contract.

One immutable `AppPaths` resolves all GUI artifacts. Only the frozen (PyInstaller) release uses `%LOCALAPPDATA%\NamiSync`; every other run, including `namisync-gui` from the source tree, defaults to `%LOCALAPPDATA%\NamiSync-Development` with the same layout, so reaching the live root takes an explicit `--data-dir`. Tests inject an isolated root, including for every headed test, and the [suite guard](TESTS.md#live-data-guard) refuses the file, database and directory operations that would change it. The root contains ledger/history databases, settings and UI state, logs, and WebView2 storage. The data-dir override is application composition input only: it is never browser supplied or persisted as session authority. Pywebview uses private mode and the explicit root-local WebView2 storage path.

`namisync/version.py` is dependency-free and owns the single product/distribution `VERSION`; package metadata, runtime, About, and logging agree on it. `NICKNAME` may be human-facing but is never compatibility, schema, filename, mutex, or protocol authority. License declarations travel with package metadata. About also packages the existing GPL and a reviewed current Windows dependency/asset notice corpus as local inert text, with version/source attribution. The corpus includes embedded JavaScript, native compatibility assemblies and source-derived Fluent tokens. Dependency/asset changes require reviewing affected source/hash witnesses. Separately installed runtimes and development packages are excluded from About. The portable distribution exports these records with Python/freezer/embedded-component supplements and corresponding-source directions; [TOOLS](TOOLS.md#distribution-preparation) owns that build-time corpus and provenance.

### Logging and host startup

GUI logging is standard-library-only and configured before pywebview import. It eagerly opens `logs/namisync.log` with an UTF-8 `RotatingFileHandler`, 5 MiB maximum, five backups, and `backslashreplace`. The one shared handler serves the non-propagating `namisync` and `pywebview` loggers at INFO and neither configures nor mutates the root logger. It is idempotent, installs one wrapper each for `sys.excepthook` and `threading.excepthook`, and uses UTC millisecond records with level, PID, thread, logger, and message. It records startup/runtime version facts and typed stable diagnostics without formatting raw bridge bodies, returned domain objects, settings, filenames, or paths. Tracebacks and external errors can still contain paths, so logs require review before sharing. Log failure never changes operational, ledger, history, or shutdown truth; normal finalization logs then calls `logging.shutdown()`.

The host acquires fixed instance identity before logging or webview import and prepares the renderer before service/window composition. The service opens no database until asked, so the task registry, UI state, commands and window are composed before any database work. That work runs on one non-daemon worker started just before WebView2 starts, overlapping its initialization, in unchanged order: it validates the database pair and then initializes a fresh one, migrates an older one, or completes one with a database missing before pinning both database files, then adopts both databases and validates the pair live through them instead of classifying it cold again, so the first command after opening neither classifies the pair nor adopts it ([DATABASE](DATABASE.md#runtime-reader-ownership-and-admission-diagnostics)); the page shows the startup notice (below) meanwhile, and only the bootstrap readiness commands are admitted until the databases are ready and readiness opens. A close requested during the work is vetoed as during any startup and honoured after it, and the notice says so; a close after a document replacement waits for the worker before closing the service, and final cleanup joins the worker before closing the service or releasing the instance mutex. A database refusal or failure is kept for the dialog; once the page has loaded it closes the window through the startup refusal path, and the pair is finalized before the startup dialog shows its unchanged text. If the page never loads, the window stays blank and refuses to close. The desktop announces a migration only in its log, as `startup.databases_migrated` with the migrated roles and their source versions and no paths, because an ordinary startup logs no filenames or paths; the backups sit beside the databases under the name DATABASE documents, and the startup notice names only the phase. A created database is announced the same way, as `startup.database_created role=<role> reason=missing`. The host binds its loopback origin once after renderer-checked initialization, and snapshots the bridge mapping before exposing the page. Startup refusal performs only the applicable owner-bound teardown and retains the initiating diagnosis; every post-logging failure records typed `startup.failed` before final cleanup. That record is the one exception to the no-paths rule: it keeps the exception with its message, which for a database refusal names the database paths and the recovery direction shown in the startup dialog, so both can be read again after the dialog is dismissed. An ordinary startup records no filenames or paths.

The startup notice (M2-B21 O2b) shows on every start, for all database work however brief, with no reveal delay. It is static hidden markup in `index.html`; on the first loaded document the host reveals it and writes its heading, status line and advisory, so no bridge command, envelope, document-channel message or ingress carries it, and only fixed strings reach the page. It shows and hides with the same pywebview DOM attribute writes that publish close status; its text is written by one fixed host script, with the selector and text embedded as JSON string literals, that changes each line's text node in place, because pywebview's text setter replaces the node and leaves the accessibility tree without the line's text until the next layout. Each status is written no later than its heading, and the notice is revealed only after its first text. The status follows the phase the database work reports: the host reports checking before each classification and before the adoption, and creating before a fresh pair is made, and `upgrade_database_contracts(report=...)` passes the upgrade's own phases ([DATABASE](DATABASE.md#migration)) as a phase value and role. One table in `host.py` maps each to its text: "Checking the databases…", "Creating a backup of the ledger…" (or "of History…"), "Checking the backup…", "Updating the ledger…" ("Updating History…"), "Checking the updated ledger…" ("…History…"), "Creating the databases…" (or the one missing database), and "Opening NamiSync…" once the databases are ready. While an upgrade runs the heading reads "Updating the databases" and the advisory "NamiSync opens when the update finishes."; otherwise the heading reads "Starting NamiSync" and there is no advisory. A close requested before readiness opens replaces the advisory with "NamiSync closes when the update finishes." during an upgrade, or "NamiSync closes when startup finishes."; once that held close begins, the heading reads "Closing NamiSync" and the status takes the close status ("Closing safely…", or the retry guidance), with no advisory. The bar is the indeterminate progress component throughout: the copy is about 5% of an upgrade and the integrity checks report no total. Reports only record the latest state, and a short-lived worker writes it, so neither the database worker nor the window's thread waits on the page, and a reporter can change no outcome. A failed write logs `startup.notice_render_failed` with the exception type only and changes nothing else. Once a document is replaced, the host starts no further notice write and reveals nothing in it; a write already under way may still change text in the new document's hidden notice, because the script finds its line by id and the replacement cannot wait for that write. The page's startup removes the notice once the bridge opens and the host writes no more once it has opened; a notice found missing after the databases are ready is the page having already opened (a start whose databases were ready before the page loaded) and is left quietly, not logged; while it shows, CSS hides the shell below the header. Before the window has loaded (WebView2 import and probe, then WebView2's own start) there is no page to show it in; refusals and failed upgrades keep the startup dialog path above.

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

Window close is host-owned. It rejects new dispatch while waiting boundedly for admitted calls, closes adapter delivery and wakes waiters, then invokes service close. Incomplete or exceptional closure leaves the window open with one owned Retry/Cancel interaction; only a completed shutdown closes appearance and permits programmatic destroy. A repeated load replaces the cached status target, so a late worker never queries a destroyed document.

**Database work at close (M2-B3b, M2-B3c).** A check, backup, restore, prune, forget or purge
running in the window ends before the bounded wait for handlers starts, however
long it takes; nothing stops a restore partway. The order is: refuse new
commands, wake the waiting readers, finish maintenance, wait at most 35 seconds
for handlers, close the service (which cancels every session and waits for it),
then destroy the window. The service owns the fact: its one window-wide claims
lock is held across each of these calls, a restore's History record included,
and names its holder. `finish_maintenance` refuses, for good, whatever has not
started under that lock and waits for what has. Meanwhile the status line reads
"NamiSync closes when the restore finishes." (or "database check", "backup",
"forget", "purge", "prune", "database file listing"), then "Closing safely…" again. A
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

Windows sign-out and shutdown reach the same path: the window answers
`WM_QUERYENDSESSION` with a refusal and starts this close, which then finishes
even if the user stays signed in. Windows documents that it shows such an app
as blocking the shutdown and lets the user go on or cancel. If the user goes
on, the window closes and the process keeps waiting for the restore, but
Windows may end it at any time. [DATABASE](DATABASE.md#data-protection) owns
what a killed restore leaves.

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

The 2026-10-01 bounded disposition covers host startup/finalization,
close-attempt/status/Retry consumers and DocumentChannel callbacks, with their
direct readiness and logging consumers. Further retirement changes require a
measured case where a product-owned exception graph retains a request, plan,
result or callback payload after its relevant endpoint: `run_desktop` returns,
a close/status/Retry callback exits, or document completion retires. Repeated
completed attempts accumulating such graphs also qualify.

Evidence must identify the retaining product owner and exclude probe-held
exceptions, traceback objects and externally retained log records, using weak
references/referrer inspection or a scoped lifetime measurement. An exception
held for ongoing startup diagnosis or unfinished cleanup does not by itself
establish excess retention. Preserve diagnostics, cleanup ownership and
Retry/Cancel behavior. No blanket exception sweep is required, and this bounded
disposition does not establish universal leak freedom or close SH-G-15.

### Package and frontend placement

The frontend is plain local ES modules: no Node, npm, framework, bundler, transpiler, source map, inline script, or inline event handler. The CSP meta element is first in `head`; every import names a local file. Production package resources provide the page. A Python-construction-only absolute local index override exists for headed tests and is unavailable from GUI arguments, the bridge, or page data.

Only `assets/bridge.js` may reference `window.pywebview`; the host exposes only the function-table dispatch entry. Presentation assets and local icon provenance follow the fixed-registry rules in `AGENTS.md`. `PRESENTATION.md` owns tree/window behavior and focused scale criteria; `PERFORMANCE.md` owns measurement methods and results; `DESKTOP_UI.md` owns visual acceptance; `BRIDGE.md` owns wire protocol and transport rules.

### Desktop ownership traces

The [module direction](ARCHITECTURE.md#13-desktop-module-direction) applies
now. `task_record.js` publishes read-only task observations. The shell
wires commands and routes task selection. `review_commands.js` coordinates
reads, selection, Follow and publication for both review pages.
`setup_commands.js`
owns task and default reads, recent-pair probes, folder admission, form
edits, preset installation, Plan and Inventory starts, Plan again and the Edit
setup draft.
The same batch rows govern child submission, Start and Close. Close can
abandon a pending folder check. Once child creation starts, the origin
stays held through submission and any unresolved child outcome.
Folder checks can change a
choice without incrementing the form revision. A picker or mount also
checks the originating form revision before it installs the result.
`session_commands.js` owns Execute, controls, Refresh and integrity
actions. `task_commands.js` owns listing, shell creation, capacity,
snapshot adoption, bulk controls, Close and release recovery. Close and an
authoritative list omission share task removal, which discards the batch
rows the task originated, since only its Setup shows them. A row whose own
task has an unresolved start stays, to hold that task's Close.
`startup_commands.js` confirms the
buffered readiness challenge before the first task list.

A Create or Plan again receipt identifies the child. It cannot reopen a
removed task or replace a later session. Each submission captures a shared token.
Confirmed Close and authoritative omission renew it. Reuse an exact
listed child. For an unseen child after a removal, or a Plan identity
mismatch, wait for a fresh accepted list. Otherwise adopt directly and
fence earlier lists. If reconciliation fails, offer a list retry on the
rail. It cannot replay creation, navigation or a stopped batch start.
A batch may start its plan only on a still-blank child with no intervening
edit or Close hold.

`settings_commands.js` owns the defaults patch, read and save recovery.
`theme_commands.js` reconciles appearance revisions and outstanding writes.
The controls own input, focus and rendering. See
[delivery evidence](BRIDGE.md#desktop-result-ownership),
[projection freshness](PRESENTATION.md#desktop-projection-lifetimes) and
[user behavior](DESKTOP_UI.md#desktop-command-behavior).

**Execute through Verify (S3–S4).** `start_task_execution` and
`_start_execution_once` share the service's `_freeze_execution` under the
selection lock. Both check revision and confirmation before freezing.
Task preflight precedes the freeze. Direct token validation in `commit_plan`
and submission run outside the lock. `_settle_execution`
reopens the same selection on failed admission and commits it once the
dispatcher returns a session, even if the publication reply is lost.
A direct winner does not transfer its session to a desktop task. Each
Plan summary reads the service phase for its exact selection revision.
Attachment checks view revision capacity before submission. Successful
task publication invalidates the old view once.
`TaskLifecycle.publish_start` binds the original execution session. The
task summary publishes it with current custody. Verify replaces the current
session and release ends custody. Neither erases the execution's identity
for the retained plan. Retire it with that plan or task. List and start
replies enter `observeSession`. Plan evidence can identify the execution
before a list catches up. A committed selection alone locks editing
without implying task custody. A listed execution ID settles the matching
attempt and retires any open confirmation even during Verify, without
forcing a Plan read. An intervening mutation or accepted list invalidates
outstanding list reads. Snapshots must match the retained task and
session. Terminal and release evidence survive older progress.

**Close during a review read (S4–S5).** One attempt binds Close to
the task and current session. Both reviews derive their hold from it,
even across a replacement read. Host Close checks binding and custody.
Pending waits for terminal progress, uncertainty retains recovery, refusal
releases the hold and confirmed closure retires the task and its reads.
Navigation alone retires no command. Close checks the task's pending
selection, Plan again, control and fixed outcome even with no review.
An independent Cancel has its own attempt. A terminal or superseding
session observation retires the prior session's control outcome even
when a refused Cancel has already left the controls. A Plan selection
submitted after planning ended retains its own outcome through observations
of that completed Plan.
The task retains the native session that accepted a protected selection
or control request. Before Execute this is the Plan session. A fixed
unreadable final response permits explicit Close on that exact pair,
including Inventory visibility and integrity control. Reload and refused
Close preserve the warning and block replay. Cleanup says nothing about
the original effect. Unknown starts, admission, release and Close retain
their separate fences.

**Plan again (S4).** The originating form retains its attempt across
navigation. Check follows that attempt even when a read replaces the
review. A list can show the child before the start reply names it. Reuse
a matching child, including one already executing or verifying. Create and Plan again use the same removal tracking described above.

**Edit setup draft and replacement (M2-B9).** `setup_commands.js` holds the one unsaved draft:
a form filled once from the `edit_setup` reply, bound to its task and to the
navigation token of the page showing it. Any move away discards it, so a late reply or folder
check finds no draft and changes nothing. The draft never writes the task's own form,
session or review. Add pair, Create batch and Plan again keep reading
the task's own form, which is frozen.

Retry and a submitted draft share one attempt of kind `replace`, held by the task's
form as Plan again's is, so it outlives the draft; the draft's form reads it from there.
Each accepted task list first settles it (`settleReplacements`): a listed task that names
this one as predecessor is its answer, and none after the host finished the command means
that nothing started. Only then are absent tasks removed, the task Map put in the
host's order, and a vanished selection moved to the task that replaced it. A task
that takes a vanished one's place takes its label, unless the host had kept that one.
If that list cannot be read, the receipt's new task is
adopted beside the old one: while the attempt stands, no accepted list has shown it.
The predecessor record is the last list's; the page derives nothing the host decides from it.

**Late preset save (S7).** The workflow admits folders and the preset
store decides the write. Bind the command to the originating task, draft
revision, kind and editor context at submission. The shell gives Setup one
`createPresetsStore` from `preset_commands.js`. It owns the shared listing,
retires superseded probes and reconciles writes by rereading. A failed
read changes availability. A failing listener cannot suppress the other
listeners, prevent the reread or change the write result. Switching tasks
ends permission to paint in the old editor. The card binds Apply to the
current visit, draft revision and folder choices, and Save to the visit and
draft revision. A folder recheck clears only a save's expired-choice
answer. A confirmed save depends on the visit alone, so a later edit still
closes its editor silently. Leaving Setup,
including for Settings, retires that visit. Installation checks
that the originating form is still the selected task's visible draft.

### SH-G release criteria

| Gate | Active criterion and verification |
| --- | --- |
| SH-G-1 | From a built wheel installed in a clean venv, `namisync` with no subcommand prints usage naming `namisync-gui` and keeps its usage status; explicit CLI work loads no `webview` module; `python -m namisync` behaves the same; and generated `namisync-gui` declares the Windows GUI subsystem. In-process launcher calls or source-tree assertions do not close this gate. |
| SH-G-2 | With an injected isolated root, ledger, history, settings, UI state, log, and WebView2 artifacts all resolve below it. A headed data-dir run leaves both real per-user roots, `NamiSync` and `NamiSync-Development`, unchanged (the test refuses to start while the release, development or gallery desktop mutex is held, since a running GUI changes them) and a relative data-dir fails before directory creation. A static scan proves only `paths.py` reads `LOCALAPPDATA` or builds a NamiSync or NamiSync-Development GUI path; the workflow resolver remains the separate CLI authority and applies the same frozen-only rule. |
| SH-G-3 | Repeated configuration yields one shared handler, one wrapper for each exception hook, no root mutation, and the declared level/propagation policy. A successful child GUI path eagerly emits parseable UTC records, pywebview records, startup version facts, and selected native renderer identity without console output; rollover, Unicode/surrogate handling, thread/process exception logging/delegation, and hostile-body/path non-retention are each exercised with emitted records. Configuration-only or test-process logging is insufficient. |
| SH-G-4 | `namisync.version.VERSION`, installed distribution metadata, and the startup log agree. A fresh subprocess importing `namisync.version` loads no other NamiSync module. Schema or protocol versions are not additional witnesses. |
| SH-G-5 | Fault-injected mismatched history markers beside a healthy ledger in an isolated root show the manual-reset direction naming only the History in the real visible GUI, leave database files byte-identical, and do not silently exit. A parent locates and dismisses the production Win32 dialog by stable caption and observes child exit. A log-only, mocked, or service-only refusal is insufficient. |
| SH-G-6 | A built wheel contains each packaged asset; `importlib.resources` resolves `index.html` from the installed wheel in a clean venv; and headed smoke loads that resolved page. Source-tree resolution is insufficient. |
| SH-G-7 | The exact installed asset set is scanned: only `bridge.js` references `window.pywebview`; `index.html` has one first-head CSP meta matching the bridge policy; there is no inline script/event attribute; and tree row height has one source, the instance, with no stylesheet or component default to disagree with it. Installed headed evidence proves a real blank task on empty startup, an accessible New Task control after the last Close without automatic recreation, 200% reflow/forced-colors focus, virtualized navigation/disposal, stale-generation refusal, hostile layout-marker rendering with ordinary Unicode preservation, bounded DOM rows, and production manifest agreement across Python, browser child, and page. Hand-maintained asset lists, test-only trees, gallery-only evidence, or copied renderer rows are insufficient. Presentation-specific visual details remain in `PRESENTATION.md`. |
| SH-G-8 | `BRIDGE.md` owns attach-before-start, ordered host reduction, Gap recovery, repeatable reads, transport custody, calibration and holdout evidence. Its scope excludes whole-runtime containment. |
| SH-G-9 | Active with the History page (M2-B6; reworded for item pages by the user, 2026-12-18). Run detail shows the committed prefix under the watermark (`through_order`) its first item page captured, and later pages echo it. It stops when a page reports no more (`has_more` false, the empty first page included), sends nothing further until the user asks, and Refresh starts a new traversal with no watermark. A read that fails, finds the run gone or changed ends with Refresh and is not retried. Event pages are not shown. Verified by `tests/interfaces/web/test_history_frontend.py` (`detail` and `states`) against a counting bridge double. |
| SH-G-10 | The launcher chooses the `DesktopInstanceIdentity` from the resolved `AppPaths` root, not from the arguments. The default `NamiSync-Development` root (compared after resolution and case-insensitively, whether reached by default or by `--data-dir`, frozen or not) takes the development identity `Local\\NamiSync.Development.Desktop` and `NamiSync [Development]`, the one `tools/desktop/gui.ps1` uses, so the development shell and `namisync-gui` never share that root concurrently. Every other root, including the live `NamiSync` root and a subfolder of the development root or a near-miss name such as `NamiSync-DevelopmentX`, takes the fixed `Local\\NamiSync.Desktop` and title `NamiSync`, so a source run naming the live root still excludes the release. The choice is one conditional between the two zero-argument constructors and the launcher builds no identity itself. Production launches collide on that mutex, injected distinct test identities coexist, window and activator titles come from the same identity, and no argv/environment/bridge/page input supplies a mutex or title. |
| SH-G-11–14 | `PRESENTATION.md` and the visual owner retain the exact token, material/fallback, motion, fixed-local-icon, and installed-wheel evidence criteria. |
| SH-G-15 | Scoped release acceptance. Before measuring, declare the installed build, runtime/hardware profile, observed process scope, finite cold-start/repeated/long workloads, repetitions/durations, warm-up/quiescence, fresh-process count, statistics, separate resource predicates, budgets, and validator. Measure stable host and relevant runtime/renderer-child identities; preserve raw observations and dispersion without materially contaminating the product. Require absolute cold-start peak and settled use plus retained-growth and trend checks. An incomplete workload or missing observation cannot pass. Scoped Tier-2 acceptance applies only to named profiles/workloads; relevant source, dependency, or runtime changes rerun affected profiles against unchanged budgets unless explicitly revised. Tier-3 rules govern calibration-derived ceilings or invalidated authority. **Accepted 2026-11-10 by the user's judgment** of the measured 17-run SH-G-15 v1 schedule (startup, 10k/100k scale, payload, three 100-cycle soaks, 60-minute open idle). The schedule ran on the R4 package, whose app content matches candidate `3ece185f`. The historical validator reported `FAIL` on three predicates covering two topics. The 100k execution peak exceeded its yardstick, as did the soak whole-app growth slope and one retained shift of 26.629 MiB. The user accepted the schedule as measured. This does not revive BR-G-45 or weaken runtime-enforced request/population bounds. [Results and artifacts](PERFORMANCE.md#r4-candidate-resource-schedule-on-1f632b13--2026-11-10) |

The user's 2026-11-10 clarification keeps the serviced `cfeac2d9` resource
measurements non-blocking under this SH-G-15 disposition, including the familiar
approximately 2.4 GB peak. Resources03's raw incomplete receipt and missing
open-idle observation remain recorded in PERFORMANCE; neither is relabeled a
passing measurement. The requested follow-up targets the Close timeout without
another long soak. The archived [M1 register](obsolete/M1_REGISTER.md) records
that investigation and release status.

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
  delivery, including `Gap`, durable reliable-event page catch-up through a
  fixed watermark, and resubscription for an ejected/late ordinary subscriber;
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
