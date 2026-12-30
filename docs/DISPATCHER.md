# Dispatcher Module

Status: M0 implemented and acceptance-tested. M1 Stage 4's generic
registration-owned canceled-settlement seam for already-started opaque work is
implemented. Stage 6 Slice 3 adds the domain-blind transactional admission
`attach` seam used by desktop task observation; the dispatcher remains
domain-blind. Desktop queue ownership and startup reconciliation follow
[ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) and
[Holds and waits](#holds-and-waits).

Terminal continuation scrubbing and exact-v5 event admission are active. The
desktop task target is active too. It reuses
the existing `attach` seam for every desktop-created session and lets an
interface-owned process-live task serially bind those sessions. No task id,
task revision, retained presentation artifact, or bridge retention policy enters
dispatcher; any change to that target must preserve this boundary.

## Purpose

Dispatcher admits, schedules, controls, and observes generic sessions. It knows
session ids, states, required resources, opaque workflow kind/request/checkpoint/
result values, and event delivery classes. It does not know what sync, verify,
baseline, import, or ingest means and never imports modules, database, or
workflows.

## Public Contract

```python
submit(kind, request, *, attach=None) -> SessionId
pause(session_id) -> ControlResult
resume_generation() -> int
resume(session_id, *, generation=None) -> ControlResult
cancel(session_id) -> ControlResult
pause_all() -> BulkControlResult
resume_all(*, generation=None) -> BulkControlResult
cancel_all() -> BulkControlResult
subscribe(session_id, from_seq=None) -> EventStream
get(session_id) -> SessionRecord
list(query=None) -> Sequence[SessionRecord]
close(session_id) -> None
prepare_exit() -> ExitSummary
stay_open() -> None
stopping_count() -> int
shutdown(timeout) -> ShutdownResult
```

An injected registry maps opaque kind to a generic callable/capability adapter.
Each registration must make `prepare(request)` return a semantic checkpoint
detached from request- and workflow-owned mutable state plus a set of generic
`ResourceId` values. `snapshot()` has the same detachment obligation after a
cooperative pause. `open(checkpoint)` belongs to the adapter, treats the retained
checkpoint as read-only, and materializes a fresh invocation with `run(ctx)` and
`snapshot()` methods. `settle_canceled`, `settle_failed` and
the scheduling reader, when present, likewise treat the checkpoint as
read-only. The dispatcher calls those methods but never reflects
over or otherwise interprets or certifies the checkpoint. Reopening the
invocation on every resume is the generic seam through which the owning workflow
runs its fresh guard.

This is a mandatory workflow-registration contract. Each workflow's checkpoint
constructor establishes detachment, and public ownership tests prove it.
Detachment is a construction property: there is no
`WorkflowCheckpointAuthority`, `adopt_checkpoint()`, generic freezer,
certification flag, or dispatcher domain check.

The optional domain-blind admission `attach` callback receives only a newly
allocated session id and preopened `EventStream`, and returns an idempotent
rollback callback after adopting the stream. The record, hub, and store row are
still unpublished and unschedulable. A caller whose attachment can acquire an
owner before raising supplies an exact `AdmissionAttachment`: Dispatcher rejects
subclasses, snapshots its attach and rollback callbacks before workflow
preparation, and transfers that pre-registered rollback only after attachment
invocation begins. A successful attachment must return that exact callback.
After attachment, a desktop admission has a final commit callback. The
dispatcher checks shutdown under its condition, then releases the condition
for that callback. Shutdown accounts for an admission already in progress.
If shutdown wins before acceptance, the attempt rolls back. If the callback
commits during shutdown, the dispatcher cancels the accepted session before
the scheduler can start it.

Dispatcher emits `PENDING` to the adopted stream, then atomically publishes
its maps and pending entry and notifies the scheduler. A lost observation
after commit cannot revoke acceptance. Failures before commit, or through
publication for submissions without that callback, share a cleanup path.
After adoption, dispatcher invokes the returned rollback
first so it signals, closes, joins, and identity-removes that observation, then
closes its remaining stream/hub ownership and drops the store row. Cleanup
failure is retained as non-schedulable cleanup-pending ownership and makes
shutdown incomplete without replacing the initiating exception. A nonblocking
claim serializes admission's cleanup-liability interval; a competing or
recursive admission receives one fixed `SessionCleanupPending` refusal before
preparation or allocation. At most one failed unpublished owner can remain.
Only its separately tracked daemon worker calls rollback, stream, hub, or store
cleanup, with no dispatcher condition or blocking gate held. The initiating
submission may join that exact worker for at most the audit timeout. A later
admission can start or reuse its retry worker but still returns the fixed
refusal; admission resumes only on a later call after exact worker retirement.
Shutdown likewise only starts or reuses and deadline-joins the exact worker; it
never runs injected cleanup inline, never duplicates a live attempt, and
reports the unpublished session id while cleanup remains incomplete. A cleanup
worker invoking shutdown cannot join itself. No task identity or interface
policy enters dispatcher.

The desktop service pre-registers one retryable composite rollback from the exact task
reservation, optional runtime-detail owner, and `SessionObserver` adoption. It
checks the observer's exact `(session_id, sink)` identity after every attempted
retirement. If that owner survives, the callback raises a fixed cleanup-pending
failure and leaves the task reservation charged, so this Dispatcher worker—not
an interface-local retry queue—remains the sole retry authority. Detail cleanup
may complete independently; task detachment occurs only after observer and
detail owners are both absent. The initiating submit exception remains the
public failure throughout.

The implemented desktop task association and release protocol is an
interface obligation specified by [INTERFACES.md](INTERFACES.md); it uses the
existing transactional `attach` seam and does not expand dispatcher policy.
Dispatcher retains the full opaque `OperationResult` until explicit session
close, but neither builds the bridge summary nor serializes result items to
JavaScript.

One optional registration callback,
`settle_canceled(checkpoint, disposition) -> OperationResult`, handles cancellation
of work that already has a start time but will not re-enter its normal
invocation (paused work and resume→pending cancellation races). Dispatcher
passes the opaque checkpoint and generic disposition only, validates that the
returned result projects to lifecycle `CANCELED`, then follows the ordinary
audit/Terminal/custody path. Registrations without the callback retain the
generic canceled result. A callback failure is an explicit adapter failure and
terminals `FAILED`; it is never masked as clean cancellation.

A second optional callback,
`settle_failed(checkpoint, disposition, failure) -> OperationResult`, finishes
work that already has a start time but failed before running again: custody
reacquisition, `open` or worker start after a resume. Dispatcher passes the
opaque checkpoint, the generic disposition (`RAN`) and the failure, and
requires the result to project to `FAILED` with that disposition. Eligibility
is the failure, not its diagnostic: a failure whose detail the result bound
omitted is passed as `None`, and dispatcher adds that omission to the settled
result's `omitted_detail_count`. The result carries the workflow's recording
evidence, so a refused ledger finish reads degraded. A callback
that raises or answers otherwise leaves the generic failure, with the callback
failure appended to its message. Sessions that never started and canceled
sessions do not reach it. The callback starts only after the attempt is
marked settling under the session's publication lock: a Pause all that held
the session first leaves it `PAUSED` and nothing is settled, and a later
Pause all leaves a settling session alone, so its settlement never lands on a
session that stays held. A resume refused inside the workflow's own preflight
is settled by the workflow and does not use it.

Two latent defenses have no product trigger: an `open` raising `Canceled` while
pending without a cancel request, and a `settle_canceled` raising
`PauseRequested`, would each escape as an illegal transition. No registered
`open` or settlement raises them. From source, not run: a `settle_canceled`
raising a `BaseException` that is not an `Exception` may start its session again
and again.

An optional reader returns a `frozenset` of opaque hashable scheduling
keys for the session's next start, such as the physical disks its
roots live on. Keys order starts within one dispatcher only: two dispatchers,
even in one process, do not see each other's keys. Each product process (the
desktop host, or one CLI command) composes a single service and so a single
dispatcher. Keys are not custody,
lock nothing, and never enter records, the store, events or audit. A reader
that raises an `Exception` or answers with anything but a `frozenset` means no
keys for that pass; it never refuses or fails the session. A reader raising a
`BaseException` that is not an `Exception` propagates and stops the scheduler.
A registration can supply `read_scheduling_keys(checkpoint)` directly or
an `open_scheduling_reader()` factory returning such a reader. The scheduler
opens a reader on first use per factory object per pass, outside its locks.
A factory exception follows the reader rule and a later request retries.
Without either, the session needs no scheduling keys.
Every production registration supplies the same workflow-owned reader factory
([WORKFLOWS](WORKFLOWS.md#physical-disk-scheduling-keys)); dispatcher never
interprets its keys.

`close()` is distinct from cancellation: it accepts only an already-terminal
record and first waits for that session's exact worker thread to exit, outside
both dispatcher locks. Worker retirement and subsequent publication/audit
cleanup share one bounded deadline. A worker cannot close its own session;
self-close and a retirement timeout are explicit retryable refusals that leave
the session and its subscriptions intact. Successful close therefore includes
worker-frame retirement, not merely terminal publication. It then blocks new
subscriptions and waits for audit/subscriber cleanup before dropping the
session-store row or any in-memory ownership. Hub cleanup reports
whether it completed, timed out before acquiring the hub publication gate, or
closed subscriptions but still has audit cleanup pending. A pre-gate timeout
changes no hub state, removes the temporary close claim, and allows subscription
or a later close retry. An attachment racing that tentative explicit close
waits for its bounded outcome; it does not receive a cleanup-pending error
unless the close crosses the irreversible boundary. Once subscriptions are
closed, `close()` raises a `TimeoutError` that identifies cleanup as pending
and retains the record, hub, controls, publication lock, and close claim for a
safe caller-owned retry. A store-drop failure retains that same irreversible
cleanup state. `shutdown()` stops admission, attempts cancellation first for
every session whose publication and hub gates
are immediately available, then spends only its remaining shared deadline on
deferred gates and cleanup. Shutdown reserves the hub before persisting
`CANCELING`, then offers the matching audit event without waiting on queue
capacity; expiry therefore leaves lifecycle state unchanged and retryable
instead of separating it from its reliable event. It returns explicit
`complete`, `unfinished`, and `custody_released` facts. Explicit close and
shutdown serialize per-session hub cleanup through that publication lock.

## State And Runner Ownership

Dispatcher enforces core's one legal transition table. The generic core session
runner owns start/end timestamps, exception containment, pause/cancel
resolution, and exactly-one terminal emission. Modules return typed opaque
results and emit only nonterminal events through `RunContext`; dispatcher owns
custody around the runner and releases it in every exit path.

Failures raised before invocation entry by lock acquisition, continuation open,
or retained-checkpoint cancellation settlement are projected to fixed terminal
truth before the core runner is called. No pause is accepted before `RUNNING`,
so a `PauseRequested` raised there is an adapter failure that settles `FAILED`,
never `PAUSED`. Dispatcher clears the caught
exception's traceback, cause, and context after bounded diagnostic projection,
so the runner closure and terminal store cannot retain collaborator frames or
attached private graphs. A failing diagnostic renderer omits the detail rather
than retaining either failure. Process-fatal `BaseException` propagation and
worker retry behavior remain unchanged.

Each process-local runner attempt has a monotonically increasing private
generation key. A session has at most one current generation; every resource
reservation and acquired lease is owned by that exact key, and state/result/
checkpoint callbacks reject stale keys. Generations never enter public records,
checkpoints, stores, or databases. This keeps the public lifecycle unchanged while
preventing a retiring pause/cancel attempt from settling twice or releasing a
resumed successor's custody.

Per-session custody remains in explicit parallel dictionaries whose mutations
occur under the dispatcher condition; scheduler-wide order, reservation, lease,
worker, and generation state stays separate. A disposable session-entry
aggregate added translation and retention surface without proving stronger lock
safety, so production deliberately retains the parallel maps. Any later
aggregation must prove condition ownership at the mutators and prevent mutable
entry references from escaping.

Pause is accepted only when the registered kind declares a continuation:
execution in M0 and verify/baseline item-list sessions in M1. Scan and plan
refuse pause without changing state and remain cancelable. An
accepted pause raises `PauseRequested`, unwinds after workflow continuation
state is retained, and reports `PAUSED` only after custody is released. The
domain transition remains authoritative, but worker settlement and live
`PAUSED` event publication wait for a queued audit-flush barrier. Direct
`get()`/`list()` polling may briefly see the domain state first; a failed or
timed-out barrier degrades audit without rolling back `PAUSED` or retaining
custody. Resume re-enters admission at the back of every required volume queue,
never preempts a running session, and starts with the workflow's fresh guard.
`PENDING` may therefore coexist briefly with its prior generation while that
worker finishes audit publication and retirement; the scheduler waits for the
current-generation handoff instead of launching an overlapping successor.
Cancel requests are cooperative but terminal cleanup/release is unconditional.

Pause all and Resume all are point-in-time bulk controls, not a mode: sessions
admitted afterwards run normally. Pause all requests a pause from each running
session whose kind supports it, exactly as single pause does, and holds each
pending session by moving it to `PAUSED`; single pause still refuses a pending
session. A held session that never started (`SessionProgress.NONE`) resumes
fresh, and cancel ends it `CANCELED+UNRUN` without retained-checkpoint
settlement. A held resumed run keeps its continuation and still ends `RAN`.
`BulkControlResult` counts running sessions asked to pause and held resumed runs
as paused, never-started holds as held, and also counts already-pausing and
still-running (cannot pause) sessions; canceling, paused and terminal sessions
count nowhere. Resume all releases, in admission order, every session that a
user resume may release, after the desktop opens eligible saved inputs.
A `PAUSED` session must be loaded and have no accepted cancel.
Reconstruction leaves the session unopened and holds no publication
lock. Publication takes that lock and checks the original record is
still current, unopened and outside quiescence before installing the
adapter state, ordered results and checkpoint. Withdrawal of a hold
during reconstruction therefore wins over a late opening.
A cancel accepted during `PAUSING` moves the session to `CANCELING` only when
its paused worker retires, after `PAUSED` is published. In that window single
resume refuses with `ILLEGAL_STATE` and Resume all counts the session nowhere,
so neither resets the accepted cancel. Single resume shares that predicate and
also accepts `INTERRUPTED`; Resume all leaves `INTERRUPTED` alone. Each released
session joins the back of its resource queues, behind sessions admitted while it
was paused, and never preempts.

Cancel all is the third point-in-time bulk control. Its optional `skipped`
list receives the ids of unopened started pauses for the desktop's second
pass. It requests cancellation of every other eligible session through the same
step as single cancel, so each session ends with the same state, disposition,
events and audit record that single cancel gives it. `BulkControlResult.canceling`
counts the sessions whose cancel this call requested; its other counts are zero,
as `canceling` is for Pause all and Resume all.

| State at the call's moment | Effect | Counted |
| --- | --- | --- |
| `RUNNING` | Moves to `CANCELING`; the run stops at its next checkpoint | Yes |
| `PENDING`, `INTERRUPTED`, or `PAUSED` (loaded or never started) | Moves to `CANCELING` and is queued to settle: `UNRUN` when it never started, otherwise `RAN` from its retained checkpoint | Yes |
| Unopened started pause | Stays paused until opened and canceled separately | No |
| `PAUSING` | Cancel requested; the state changes when the pause drain ends | Yes |
| Cancel already accepted: `CANCELING`, or `PAUSING` or `PAUSED` before the paused worker retires | None | No |
| Terminal | None; the session keeps its outcome | No |

Counted means asked, not ended `CANCELED`: as after single cancel, a run that
finishes before its next checkpoint keeps its own result, and a resumed run
whose failure is already settling ends `FAILED`. No queued session starts on a
resource or key that a canceled one frees, because all of them leave `PENDING`
at the same moment. A repeated call changes nothing. Cancel all neither closes
nor releases a session, and it does not reach database maintenance, which is not
a dispatcher session.

The settled sessions finalize their audits together, and the production observers
share one History writer that commits one transaction at a time. Waiting behind
the others' commits does not spend that writer's five-second retry bound
([DATABASE](DATABASE.md#connection-rules)), and the six-second finalization cutoff
does not end a finalization its audit pump has already claimed, so a long queue
normally settles late rather than degraded. A session in such a queue still
reports `audit=DEGRADED` when:

- the database gives the writer no turn for five seconds: every session still
  waiting degrades, and no terminal is written to its History row;
- its pump is still waiting to commit an earlier flush when the cutoff expires:
  the row later ends with the same degraded audit;
- a pause flush outlasted its own six seconds in the queue: the audit prefix is
  already broken, so the later cancel writes no terminal and the row stays paused.

The same number of single cancels behaves the same way.

Bulk calls run one at a time. Each takes the publication lock of every
nonterminal session, then of every session admitted while it waited, until it
holds them all; no session can start, be controlled or settle without its own
lock, so the call reads membership and state, and acts, at that one moment. A
session admitted after it is not acted on. Pending sessions' locks come first,
then the others, each group in admission order. A pending session can still
start just before its own lock is taken, and is then acted on as running; while
the call waits, single controls and subscriptions of the sessions it holds wait
behind it. It
changes every affected session, in admission order, in one
dispatcher-condition section, then publish each `StateChanged` and release that
session's lock after its event. Record reads see the change whole: once
`get()` or `list()` shows one session changed, they show every session the same
call changed. Event streams are per session and receive those events one at a
time, so one session's stream may show its pause before another's does. Bulk
control is the only holder of more than one publication lock, and it takes them
without holding the condition. Every other holder takes one lock and then waits
only for the condition or a bounded hub operation, so there is no lock cycle
with control, settlement, close or shutdown.

Locks of unchanged sessions are released before publication. Publication is
sequential while the locks of later changed sessions stay held, so a wedged
audit writer bounds a bulk call by its changes rather than by one event. With N
sessions changed, Pause all, and any concurrent `subscribe()` or control call on
a session whose event is not yet published, can wait up to roughly
N × (`audit_offer_timeout` + `audit_timeout`), the reliable offer plus the
`PAUSED` flush. Resume all and Cancel all publish no `PAUSED`, so their bound is
roughly N × `audit_offer_timeout`. Callers run bulk control off threads that must stay
responsive.

A held session may already have a launched attempt waiting for its lease or
inside `open`. Holding withdraws that exact generation. The withdrawal belongs to
the attempt, not to session control, because resume resets control. The
withdrawal ends the attempt's lease wait. From then on the attempt never changes
its session's state, whether to `RUNNING` or to a pre-run failure or
cancellation. It drops any opened invocation unrun, releases what it holds and
retires. The current-generation handoff then lets a later attempt act for a
session resumed or canceled meanwhile. `RUNNING` is entered only from `PENDING`.

Execution may deliberately remain `PAUSING` while one durable retry operation
settles from process-local staged state. That module-owned drain does not alter
the dispatcher contract: `PAUSED` still appears only after unwind and custody
release, cancellation still preempts it, and a terminal policy `Stop` may win
the race and take `PAUSING` directly to `FAILED` instead of creating an empty
paused continuation.

M0 preserves the adapter's opaque continuation by calling `snapshot()` after a
pause unwind and before releasing custody or publishing `PAUSED`. This includes
a pause observed at the runner's entry checkpoint before `invocation.run()`;
the admitted invocation still establishes its detached resumable
continuation before the dispatcher reports `PAUSED`. Reliable item outcomes are
accumulated by session across attempts, so a pause followed by a later cancel or
failure retains outcomes earned before the pause without asking the workflow to
emit them twice. If cancel reaches a resumed attempt's RUNNING checkpoint before
`invocation.run()`, dispatcher uses the registration's retained-checkpoint
cancellation settlement before publishing the terminal; it cannot substitute a
generic canceled result that strands workflow custody.

`SessionRecord.checkpoint: object | None` is process-local opaque continuation
state only while nonterminal. Every edge into `COMPLETED`, `FAILED`, `CANCELED`,
or `REFUSED` atomically clears the current live record's checkpoint before
publishing the terminal state; the state-before-result settlement record and
the later record with its result are both checkpoint-free. Dispatcher does not
inspect the value. It may pass it to a registered cancellation
settler before the transition. Ordinary return/failure, cooperative cancel,
queued discard, workflow refusal, paused cancellation, and resume-to-pending
cancellation all retain this live-record invariant. Separately, admission and
every later store write project metadata without any checkpoint field. A store
that accepts one of these values and rejects an update can retain stale
metadata, not that session's continuation. This is not a claim that all earlier
Python references have been erased.

## Admission And Volume Scheduling

Required local physical-volume ids are sorted deterministically before locks to
prevent deadlock. Sessions with disjoint required volumes may run concurrently;
contenders queue. Planning sessions may release locks when complete; execution
reacquires and revalidates volumes. A custody, `open` or worker-start failure
before an attempt runs ends the session `FAILED`: `UNRUN` when it never
started, and `RAN` for a resumed session, whose earlier attempts may have
changed the filesystem. A resumed session whose registration has
`settle_failed` is settled by it, so its result keeps that earlier work.

Scheduler selection installs the current generation, its worker registration,
and all reservations atomically before removing the pending entry or starting
the thread. The selection loop releases its temporary record reference before
launching or waiting, so an idle scheduler cannot retain an earlier checkpoint
after the session closes. `CANCELING` never creates a second worker while an
acquisition or pause generation is current. Worker retirement identity-checks
again under the session publication lock and enqueues any surviving
PENDING/CANCELING handoff.
That worker then marks its exact attempt as retiring; the current-generation
fence and thread ownership remain until the thread is no longer alive. The
scheduler reaps only started, marked attempts and uses a short bounded wait
only while retirement is pending. A registered thread whose `start()` call is
still unresolved is never mistaken for a finished attempt; a start call that
has returned by raising with no thread identity is instead settled and removed
synchronously as described below. This includes the remaining worker and
handoff frames and a still-running thread exception hook. Shutdown reports a
still-live retiring worker as unfinished even when its terminal result is
already visible. Core `BaseException` propagation is unchanged; an external
exception hook that saves an exception after returning remains a separate
caller-owned reference, not a dispatcher retirement guarantee.

A held session leaves the pending queue at once, so any release appends it
behind current entries even before the scheduler next runs. Its withdrawn
attempt keeps its reservation and any lease until it retires, which is about one
lease poll interval, or until `open` returns. Its resources can therefore stay
reserved briefly after `PAUSED` is published.

Scheduling keys follow the same admission rules as resources. A scheduling pass
whose queue holds a pending session with a key reader first notes those
sessions under the condition, releases it, and calls each reader on the
scheduler thread with the session's current checkpoint. It then retakes the
condition and selects as before, treating a session's keys like its resources:
a key reserved by a launched attempt, or held by an earlier waiting session,
makes the session wait and adds its keys to the waiting set. A session resumed
while its paused generation retires keeps its place on its keys the same way. A
launch uses only a reading from that pass whose session record is still the
same object; a session held, released, canceled or admitted while the readers
ran is not launched from it and is read again on an immediate next pass. Such a
session is queued behind every session read in the pass, so none of them can
overtake it. The scheduler discards pass readers before selection.
Resume therefore always reads again.

Each launched attempt reserves its keys beside its resources, under its own
generation, and releases them in the same step on every exit: pause, terminal
settlement, a withdrawn or stale attempt's retirement, and a start failure.
CANCELING launches reserve neither. Because the reader runs outside the
condition and every publication lock, single and bulk controls never wait for a
reading. A reader that blocks stalls the scheduler, and no reader
deadline exists. Every pass reads every pending keyed session again. A pass
follows every dispatcher state change of any session, about three per session
lifecycle but none for progress or item events, plus the short polls while a
worker retires. Draining K sessions that share one key therefore costs on the
order of K² callbacks. Within a pass the [workflow reader](WORKFLOWS.md#physical-disk-scheduling-keys)
can share equivalent native observations. Key equality and hashing run
under the condition and must be plain values.

If `Thread.start()` raises before a session worker receives an OS thread
identity, no workflow invocation exists. Dispatcher retires the raw start
failure before entering audit/settlement, publishes one fixed `FAILED` result
(`UNRUN`, or `RAN` for a resumed session) through the ordinary state/result/Terminal path, releases the exact
reservation, removes the never-started attempt synchronously, and continues
scheduling. A cancel already accepted while `start()` was blocked instead uses
ordinary cancellation settlement; a resumed session therefore preserves
`RAN`. If `start()` raised after assigning an identity, that real thread keeps
ownership through exit and the scheduler does not manufacture another result.
Public close waits for either form's exact retirement. The scheduler loop drops
its launch reference before waiting, so neither a never-started `Thread` target
nor a completed attempt becomes an idle owner.

Cross-process physical-volume exclusion is required before any M0 mutation,
using a named OS mutex or lock file keyed deterministically by volume serial
with abandoned-holder recovery proven. This is distinct from M2 durable queue
ownership. Unsupported or ambiguous volumes are refused, not scheduled
optimistically. Network-share coordination remains unavailable and mutating
sessions on such roots are refused unless a separate safe guard exists.

The M0 provider uses sorted, deterministically named Windows global mutexes
derived from the resource namespace and key. `WAIT_ABANDONED` is successful
acquisition: Windows has already released the killed owner's custody, and the
new owner must release the mutex normally. Acquisition polls cooperatively so a
queued session can still be canceled. The portable in-process provider exists
for non-Windows tests only and is not a substitute for Windows mutation safety.

Custody has one owner: dispatcher/session runner. Executor never releases locks.
Every terminal, pause-drain, admission failure, workflow exception, observer
failure, and orderly teardown path releases exactly the acquired set.
Lease release occurs on the same worker thread that acquired it; only that
generation's lease and still-owned reservations are removed. A stale cleanup is
idempotent and cannot touch successor ownership.

### Holds and waits

Part of the M2 [queue contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)
(M2-B8, accepted 2026-12-18). An admitted session that is not running is in
exactly one of these conditions, and no adapter infers which from the state name
alone:

| Condition | State today | Ended only by |
| --- | --- | --- |
| User hold: restored or held before it started, or paused | `PAUSED` | The user's Resume or Resume all. Cancel ends the session. |
| Waiting for resources or scheduling keys this process holds | `PENDING`, queued | Their release; cancel |
| Waiting for custody another NamiSync process holds | `PENDING`, attempt launched, inside acquisition | That process's release or exit; cancel |
| Waiting on a predecessor | Not built; deferred beyond M2 (M2_PLAN, "Replacing a paused run") | The predecessor's settlement; no user action, Resume all or relaunch |

- A user hold keeps no reservation, custody or queue position. No automatic
  path ends it: not launch, a wakeup or a release of resources. Resume and
  Resume all release user holds only. The one release predicate needs narrowing
  only if a predecessor wait is built, and no M2 row builds one.
- `local_blocker` reports one local session delaying a queued request in
  the latest scheduling pass. It covers both reserved resources and
  scheduling keys, including earlier queued work. The owner must still
  be queued or have a current worker. This advisory changes no admission
  decision or hold. The desktop may link to the owner if still on the rail.
- A database maintenance claim is not a wait: admission refuses, and nothing is
  queued.
- The first timeout on a Windows resource mutex signals a wait outside this
  dispatcher. Local conflicts stay in the scheduler. The worker reports only
  for its current attempt, checking withdrawal and cancellation under the
  session publication lock. Leaving acquisition or changing state clears the
  wait. The desktop and CLI both identify a wait for another NamiSync process
  and keep cancellation available. Another process may acquire first even if
  it arrived later.

## Events And Subscription

Dispatcher assigns envelope timestamp/schema/sequence and fans out events.
The [external wait](#holds-and-waits) is a live advisory. The hub supplies
the current value to new streams and wakes existing readers when it changes.
After draining queued events, an interested reader receives the latest value
outside the stream lock. Brief waits can end before observation. The advisory
takes no sequence number, buffer or replay slot and never enters History.
Progress is lossy/coalescible. History is the distinguished admission-time
reliable subscriber: its bounded buffer backpressures only at a safe checkpoint
boundary and only until an injected generous timeout. Failure/timeout degrades
the session's `audit` status and stops blocking. Any other reliable subscriber
whose bounded queue overruns is ejected and first receives
`Gap(first_missed_seq)`. Late subscribers receive current state plus a bounded
tail/detectable gap—not a false promise of full replay. When the retained replay
is longer than one subscriber's bound, the truncation itself is what creates
that gap, so the leading `Gap` occupies a slot inside the bound: a new stream
never starts with more buffered envelopes than its capacity.

Every stream also exposes the hub's audit-degraded fact read-only, without a
lock or an event. The fact is monotonic and survives resubscription, so an
adapter can show it before the terminal. The terminal result stays the
authority on the session's `audit` axis: a failing observer close after a
successful finalization (see the close semantics below) also sets the fact
without changing the terminal's `audit`, so adapters give the terminal result
precedence once it arrives.

Core event v5 is active under the coordinated cutover defined by
[BRIDGE.md](BRIDGE.md). Dispatcher accepts only that exact event version;
it does not version-dispatch a mixed live stream. The hub wraps one supported
emitter-owned domain value in an envelope, then `canonical_event_bytes`
projects it and enforces the reliable byte wall before sequence, replay,
history, or subscriber publication. All consumers see that same envelope, and
every admitted queue head remains drainable under the independent bridge
response bound. Supported producers own live body semantics; one retained
history-boundary validator checks the exact projected contract at admission
and decode/readback. Dispatcher does not recertify either. Exact event fields,
scalar domains, path/detail limits, omission witnesses, and byte ceilings
remain centralized in the core, bridge, and defense authorities.

That full initial buffer is deliberate for now. No finite number of reserved
slots is a contract-derived burst tolerance: a workflow can emit an arbitrarily
long reliable run before an ordinary sink drains once, so one spare slot is
only a one-event courtesy and a larger constant merely moves the same boundary.
With the production 128-envelope replay and 64-envelope subscriber capacities,
an immediate later ejection is visible, and resubscription from
`first_missed_seq` can replay the dropped tail; its cost is duplicate work and a
stuttering consumer, not silent data loss. NamiSync therefore keeps the full
replay tail until UI/load evidence establishes a useful reserve. A consumer
that requires guaranteed continuity needs a readiness handshake or must attach
before workflow start; a magic headroom constant cannot provide that guarantee.

A per-session publication gate spans each persisted lifecycle transition and
its matching reliable `StateChanged`. Later transitions cannot publish first or
make the hub's current-state replay regress, while unrelated sessions remain
independent. Dispatcher also serializes hub subscription registration with
terminal `close()` and shutdown cleanup: if subscribe wins, cleanup shuts that
stream; once irreversible cleanup claims the session, subscribe raises typed
`SessionCleanupPending`, stating that terminal settlement is complete and only
cleanup remains. A pre-publication timeout releases that claim because no hub
state changed. A closed session cannot retain a newly orphaned stream. Retry is
owned by the caller or orderly shutdown for hub/audit cleanup and by the caller
for a failed store drop; dispatcher runs no background reaper.

An ordinary `EventStream.close()` is an immediate unsubscribe as well as a
reader wakeup. The stream invokes its hub-removal callback once, outside the
stream condition, so explicit interface unsubscribe does not leave closed
subscriber objects retained until a later emit or session shutdown. Hub
shutdown spends one deadline acquiring that lock and closing audit, clears both
replay and its subscriber set while publication is excluded, and closes the
detached streams before observer cleanup; ejected streams remain removed by the
emitting path.

History attaches at admission before workflow events. Subscriber exceptions and
timeouts are isolated and surfaced through `OperationResult.audit`; they do not
rewrite filesystem or ledger truth. Dispatcher must not substitute an unbounded
queue or silent loss. The audit pump starts one monotonic flush deadline when
the observer receives the first event in a window. Continuous delivery does not
postpone that deadline; an idle queue wakes at the same deadline and calls the
observer's idempotent `flush()`. Production supplies the history window policy's
one-second age as the interval. A clean nonterminal stop forces one last flush,
while a failed/timed-out flush marks the reliable prefix broken, stops accepting
later audit events, and never finalizes a noncontiguous tail. Before terminal
fanout, the runner drains history and requests finalization through an atomic
ownership latch. A caller that wins the production cutoff settles degraded,
and any row the late pump commits carries that same axis. A pump that wins
makes the caller wait for its actual outcome:
commit success settles OK, while failure settles degraded with no
contradictory row. The immutable Terminal is then sent to ordinary subscribers,
never used as history's own finalization input.

Terminal settlement therefore has one intentional transient for direct record
pollers: dispatcher first persists/emits the terminal `StateChanged` with
`SessionRecord.result is None`, finalizes the audit axis, persists the final
result, and only then emits `Terminal`. A consumer that observes terminal state
without a result must treat it as settlement-in-progress and wait for the result
or reliable `Terminal`; it must not index or summarize the absent result. The
service observer delivers its terminal record only after that event and final
record lookup.

Durable finalization success is latched before observer cleanup. The pump closes
the observer exactly once on every exit path; a later `close()` exception marks
pump health degraded but cannot rewrite an already-committed terminal row or
change the delivered terminal audit axis.
Before cleanup it closes the queue-admission gate, completes discarded waiters,
and drains every queued command. Observer cleanup may still be visibly pending,
but a broken prefix cannot leave large envelope payloads retained by a terminal
hub.

The production composition derives that cutoff as six seconds from the history
writer's five-second retry bound. History retries for strictly less than the
generic serialized-writer bound: it is an independently degradable axis, so
exhausting it leaves the committed prefix incomplete and reports an honest
`audit=DEGRADED`; every audit and shutdown bound scales from it. Service
shutdown allows twelve seconds: the cutoff plus one pump-owned writer retry that
met only contention and one second of margin. Tests pin the strict inequalities so
changing any constituent bound cannot silently make such a finalization outlive
shutdown, and pin the shutdown ceiling so it cannot grow back into a visible
hang. These bounds do not cover a queue: a pump-owned finalization behind other
sessions' commits lasts as long as they do. When that outlasts the twelve
seconds, shutdown reports incomplete on time, the queue keeps draining, and a
retry completes once it has.

The audit *offer* bound is separate and does not scale with finalization.
Finalization must outlast one contended writer retry so a late but legitimate
commit is not falsely degraded; offer exists only so a wedged audit writer
degrades quickly rather than stalling the emitting workflow thread while its
bounded queue is full. Sharing one knob made raising the former silently multiply
the latter, so the two are now independent constructor arguments with their own
regression.

The implemented observer seam is structural and core-typed, so `db` need not
import dispatcher: `on_event(Envelope)`, idempotent `flush()`,
`finalize(OperationResult)`, and `close()`. The composition root supplies an
observer factory. The pump invokes
these methods on a bounded daemon worker, catches observer exceptions, and
stops producer backpressure after the injected timeout by setting
`audit=DEGRADED`. Failure while the composition root constructs or opens the
observer is isolated the same way: admission continues with a degraded-audit
sentinel, so history availability cannot decide whether domain work runs.
The one exception is the core `SessionAdmissionRefused`, which a factory
raises to refuse the session itself (the composition root does so only while
database maintenance holds the ledger's or History's claim;
[DATABASE](DATABASE.md#maintenance-claim) owns that policy). The factory runs before the store write, event hub,
attachment and publication, so the dispatcher re-raises it to the submitter
with nothing stored, attached or queued and admission capacity released.
If the audit thread never receives an identity, its observer is closed once and
the original start failure escapes; a secondary close failure is retired and
cannot replace it. If the thread did start before `start()` raised, that thread
keeps the observer and performs the normal exactly-once close. Internal empty/
full queue control signals remain ordinary local control flow rather than
general exception-graph owners.
Pump shutdown spends one monotonic deadline across both enqueueing its stop
command and joining the worker; queue delay cannot silently grant a second full
join allowance.

### History at session end

At [confirmed Windows session end](INTERFACES.md#closing-the-desktop),
the dispatcher shares one absolute monotonic deadline across existing
and incoming hubs. The host publishes it before waiting for an ordinary
close, without taking a publication lock. Blocked offers and pause
flushes wait in slices of up to 100 ms within their existing timeouts.
On expiry, a broken prefix marks the pause's saved audit gap even if
the writer later commits. The worker retains its transaction. Terminal
finalization and cleanup keep their own bounds.

## Session Store

By default the dispatcher retains only its live session table. An explicitly
injected `SessionStore` accepts exact `StoredSessionRecord` values: a separate frozen,
slotted core metadata/result contract with neither a checkpoint field nor a
live-record backreference. Its exact shape lives in `core/session.py`.
Live `SessionRecord` composes that exact stored value with its opaque checkpoint.
Dispatcher constructs both once at admission, replaces the contained stored
value for metadata/result transitions, reuses it for checkpoint-only changes,
and passes `record.stored` itself to every `put()`, including pause snapshots
and the terminal record before audit finalization supplies its result. This does
not weaken `SessionRecord`: nonterminal live records still require an opaque
checkpoint, and terminal live records require null. Composition retains the
full `OperationResult` by identity,
including independent filesystem/recording/audit/cancellation axes, item and
phase detail, errors, recording issues, omission counts, and review-limit
witnesses; it does not substitute a terminal summary. `result=None` remains
valid during state-before-result settlement.

The protocol's `load_all()` returns stored metadata, not live records.
Implementations must reject live records, lookalikes, and subclasses with extra
state; `InMemorySessionStore.put()` enforces the exact concrete type before
changing its table. This optional process-local store exposes its
accepted metadata through diagnostic `snapshot()`, while `load_all()` returns
`()`. Dispatcher `get()`/`list()`, queued work, resume, and paused cancellation
use the authoritative live table, never a stored row. A later failed write can
therefore leave stale metadata but cannot select an old continuation. An
admission write that accepts and then raises is still unadmitted: rollback/drop
are attempted, and failed cleanup retains ownership for retry without
publication or scheduling.

Terminal live records and stored metadata remain until an exact dispatcher
`close(session_id)` succeeds; successful shutdown alone does not drop the store
rows. The web adapter may invoke close after terminal presentation while
retaining its process-live task, or as part of task close; dispatcher knows
neither case. History remains the durable trail. M1 has no durable session rows
to migrate. A custom/legacy backend with old payload-bearing rows must separately
verify their retirement or migration before claiming that its existing contents
meet the new contract. Projecting new writes cannot retroactively scrub such
rows or make a failed `drop()` an erasure guarantee.

Desktop recovery uses a [separate store](DATABASE.md#desktop-recovery).
An eligible unstarted session returns held in original admission order
with its original identity. Reacquire scheduling keys and custody before
work. The transition that consumes the saved start permission must
succeed before RUNNING. Best-effort session metadata cannot establish it.
An interrupted task stays outside the dispatcher, so neither Resume
nor shutdown can act on it. The process-local semantic checkpoint and its
transient attestations are not a durable recovery format.

On a deliberate pause, take the opaque snapshot and accumulated items
after the runner unwinds. Save after the History flush barrier and before
publishing PAUSED to subscribers. A definite refusal leaves the pause live
with a warning. A possible commit fences work until the owner can establish
what was saved. Preserve an accepted cancellation even during pause drain.
Opening a saved pause repopulates the accumulator without replaying events.
Waiting for custody leaves the pause available. A temporary workflow
obstacle returns the session to PAUSED with guidance. Mark resuming before
RUNNING or before any settlement that can record the run's end.

Stop all withdraws never-started work and requests cancellation for
live and loaded sessions in the same atomic step. It returns the exact
remaining unopened started ids in admission order. The desktop opens
and cancels these one at a time, waiting for settlement between loads.
An interrupted load requires Open anyway and remains outside this pass.
An invalid continuation loses its cold association without a terminal.
Exact active event/database versions remain owned by
[BRIDGE.md](BRIDGE.md); none changes for this metadata boundary.

### Stored-record retention classification

Under [DEFENSE.md](DEFENSE.md) §7, the changed representation is classified as
follows, separately from transport-memory measurement authority:

- `session_id`, `kind`, `state`, `supports_pause`, `admission_order`,
  `created_at`, `started_at`, `ended_at` and `resume_notice` are metadata references/values with
  the live record's lifecycle nullability. `InMemorySessionStore._records` maps
  each session id to its latest accepted stored wrapper; replacement retires
  that mapping's previous value, and successful close drops it. No new
  retained-session-count or byte ceiling is claimed.
- `resources` is the live record's immutable sorted resource tuple because the
  live record contains the exact stored value.
  `result` is null or shares the existing full result graph by identity, without
  a second detail graph. Its result contract is unchanged.
- Workflow checkpoints and a live-record backreference are structurally absent.
  The separate `Dispatcher._records` map remains the owner of live wrappers and
  their checkpoints.

The stored wrappers and store table are outside the frozen SH-G-8 transport roots
(replay, subscribers, and adapter queues); their validators, corpus, and byte
ceiling are unchanged. Field-shape and fault tests establish the store handoff
contract, not a total-memory reduction or a new measured acceptance ceiling.
The shared full result remains a subject-scaled terminal artifact, separately
observed through live dispatcher result roots. The former BR-G-45 aggregate
terminal-artifact model is retired and supplies no active bound. SH-G-15 scoped resource
and leak/growth acceptance is owned by INTERFACES; this change claims neither a
replacement aggregate bound nor whole-runtime containment.
After admission, a failed store write leaves the live record authoritative.
Custody-release failure sets a sticky Boolean marker. Neither path retains the exception, its
arguments, attributes, cause, context, or traceback: any of those can keep an
earlier live record or full workflow graph reachable after session close.
Failed-admission cleanup follows the same rule with one sticky Boolean marker;
each successful cleanup step clears its rollback, stream, or hub reference
immediately even when a different step still needs retry. The single retained
owner therefore contains only unfinished cleanup capabilities, its generated
session id, one store-pending bit, and the failure marker. While cleanup runs,
one exact thread attempt is also retained through actual thread exit; a dead
attempt is reaped before admission capacity is released or shutdown completes.
These markers do not change filesystem outcomes, store fallback, release
order, or the existing shutdown result. A failed audit-observer factory also
retains no initiating exception: its sentinel raises only a fresh fixed error,
keeping the existing failed-prefix audit behavior without retaining factory
frames.
Caller-owned exceptions and audit observers
may still reference earlier records; this boundary does not promise
whole-process or secure-memory erasure. Any future task-surface aggregate-
retention contract requires a new finite register rather than revival of the
retired BR-G-45 model.

Dispatcher construction occurs before any desktop task exists. An
unsuccessful scheduler-thread construction and an independently injected second
fault inside the otherwise contained fixed-result settlement escape to their
caller or thread hook; they are not retained task artifacts and this boundary
does not convert them into synthetic lifecycle truth.

Queued execution carries the exact core `Commitment` defined in
[execution.py](../namisync/core/execution.py). Workflow admission validates it and freshly
preflights; dispatcher neither reconstructs nor reinterprets the commitment.
A queue release clears the existing entry and never commits again
([one commitment, one run](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)).
Replanning after wakeup is a new plan, review and commitment; it is not a
silent replacement.
Contending committed sets start in commit order on every declared resource,
even when the earlier set is also waiting on another resource; disjoint-volume
sets may start as soon as their volumes are free. A queued session discarded before running
must deliver its generic discarded/unrun terminal detail to the admission-time
history observer before its live record is dropped; dispatcher never imports or
calls history directly.

The terminal is `CANCELED` with `Disposition.UNRUN`; ordinary cancellation after
work is `CANCELED+RAN`, and preflight refusal is `REFUSED+UNRUN`. A compound
workflow may preserve filesystem `COMPLETED|FAILED` with `canceled=true`;
`result_terminal_state()` is the only lifecycle projection and still settles
the record as `CANCELED`. Dispatcher forwards these core values without
learning domain meaning or inferring from an empty operation list.

## Teardown

Before asking about desktop exit, `prepare_exit` blocks new submissions,
scheduler starts and both forms of Resume. It withdraws pending attempts
still waiting for custody or about to start, leaving any committed failure
settlement alone. Apply Pause all immediately. Let a submission already
inside admission finish and hold any late acceptance before reporting.
The live holds need no recovery write. An unstarted commitment already
returns held on launch and a pending Resume retains its original pause.
Wait for requested pauses to settle through the existing save path.

`ExitSummary.active` counts work active at the request, including pending,
pausing, canceling and late accepted work. The other counts describe the
outcome at reporting time. Distinguish saved pauses, saved unstarted
commitments, live-only pauses and unconfirmed recovery changes. Count
the rest until settlement, including running or held scans and plans and
previously accepted Stops. `stopping_count` refreshes this last count
during shutdown.

`stay_open` advances the Resume generation and lifts the fence. A desktop
Resume captures that generation before opening any saved inputs. Single
and bulk release check it under the dispatcher condition before changing
the queue. An earlier request that finishes loading after Stay therefore
leaves pauses and holds for a fresh Resume.
Running scans and plans can continue. Confirm keeps the fence through
shutdown. Preserve unstarted commitments and saved pauses. A live-only
pause returns interrupted. An explicit Stop already accepted still settles.
Release all live resources and finish observer cleanup before yielding
ownership. The [host](INTERFACES.md#logging-and-host-startup) owns the
decision, database maintenance wait and Windows session deadline.

Stop admission, request drain/cancel under policy, continue event delivery,
flush session store/required observers, wait without blocking the presentation
thread's terminal dispatch, and verify all locks released. After admission
closes, the scheduler thread exits only when nothing is queued, no worker is
left and every remaining nonterminal session is preserved for restart.
Outside that saved set an idle paused or held session is in
neither collection, and its cancel still needs the scheduler to settle it. A
shutdown that expires first leaves the scheduler waiting, so a later call can
still complete. A deadline produces
an explicit incomplete-shutdown result; it never kills unrelated user Office or
application processes. Terminal state alone is insufficient for a complete
shutdown: every generation must also retire and both lease/reservation maps must
be empty. A canceled noncooperative acquisition remains named in `unfinished`
until its owning worker acknowledges control and retires.

## Expectations

- Core owns states, events, context, store protocol, and generic records.
- Composition root supplies the registry and may inject the lock provider,
  clock, session store and event capacity policy.
- Workflows declare resources and materialize their own opaque checkpoint.
- Interfaces only call this public contract and subscribe. Their task registry
  may serialize sessions and retain presentation artifacts, but it does not
  manage a second domain session lifecycle.
- History attaches as the admission-time audit observer; its failure is loud but
  never rewrites filesystem or ledger truth.

## Implemented M0 Layout

- `core/session.py`: lifecycle table, checkpoint signals, generic result,
  session record/store protocol, and sole terminal-producing runner.
- `core/events.py`: versioned M0 bodies/envelopes and explicit schema rejection.
- `dispatcher/contracts.py`: opaque registration (including the optional
  scheduling-key reader), audit, control, bulk-control, and shutdown contracts.
- `dispatcher/store.py`: honest process-local store.
- `dispatcher/custody.py`: sorted Windows named-mutex custody and portable test
  fallback.
- `dispatcher/event_bus.py`: per-session sequencing, replay, progress
  coalescing, subscriber ejection, and audit finalization.
- `dispatcher/dispatcher.py`: FIFO admission, control, runner integration,
  record retention, explicit close, and teardown.

## PoC Hardening

Generic custody replaces GUI-wide “another task” state as the source of truth.
Typed terminal/refusal prevents zero-op guard refusal from rendering success.
Event throttling prevents per-MiB UI floods. One session runner prevents stale
worker releases, close-before-thread-finished races, shutdown deadlock, and
duplicate terminal paths from being reinvented by each interface.
