# Bridge contract

This document owns the external, local desktop bridge: ingress and response encoding, command identity, event delivery, transport recovery, and focused bridge evidence. `INTERFACES.md` owns host/package and implemented task lifecycle; `PRESENTATION.md` owns trees and views. Core source owns exact Python event and result types. This document deliberately does not prescribe a future task representation, reservation scheme, DTO family, or command count.

## Scope and authority

The bridge adapts workflow facts for a local headed client. It does not decide sync policy, accept filesystem paths as authority, write the ledger, or own a second session lifecycle. Every request is bounded before construction of an interface or presentation value. The current desktop bridge accepts a complete serialized command envelope of at most 65,536 UTF-8 bytes; another external adapter must enforce an equal or stricter complete-request limit at its own ingress.

The source under `namisync/core/` is canonical for implemented Python fields, enums, and event-body pairs. External spelling remains a bridge obligation: absent is not `null`, JSON numbers are used only where JavaScript-safe, and byte quantities and filesystem times use canonical decimal strings where required; bounded counts remain safe integers. Reject unknown members, duplicate keys, invalid Unicode, nonfinite values, unsafe integers, noncanonical decimal strings, and invalid identifiers before dispatch. Failures are typed, bounded, and inert; raw paths, payloads, tracebacks, and exception text do not cross the boundary.

Identifiers are opaque. `HexId` is 32 lowercase hexadecimal characters; current task and slot identifiers have their declared prefix plus that suffix; other grammars belong to their subject contracts. A `SafeInt` is a non-Boolean JSON integer in `0..9_007_199_254_740_991`; `Scalar64` is a canonical unsigned decimal string within signed 64-bit range. `FileIndex128` stays canonical decimal text and is opaque identity, never JSON arithmetic. The complete current grammar is tested with the source-owned validators and browser policy mirror.

## Task observation protocol

Core v5 events remain ordered on the backend. Each desktop task reduces
them as its observer receives them, even when the page is absent. The
page receives only a v8 snapshot inside the v1 bridge response. Plan
and Inventory scans cannot pause. Execution and integrity sessions can.

For a row-limit refusal, the event-v5 and browser result validators recognize
the current 150,000 and historical 120,000 row limits. Both are JSON integers
with a null byte limit. The displayed value comes from the terminal fact.

`read_task_snapshot` reads one session's current state. A null revision
requests it immediately. At the current revision a reader can wait up to
25 seconds for a change. It then holds progress and item results once for
25 ms, so a small-file run does not cost a read per file. Windows timer
ticks can [lengthen the hold](PERFORMANCE.md#br-g-42-renewal-with-batching--2026-12-18)
to about 40 ms. Any other change ends it. A terminal result returns immediately. A future
revision is invalid. The browser keeps one outstanding read per session
with a 30-second deadline. Multiple readers spend nothing and cannot
supersede each other. A timeout or lost reply needs only a reread.
The host returns a complete snapshot within the 8 MiB response limit.
The independent 1 MiB reliable envelope limit still applies upstream.

A page stall cannot fill a desktop event queue. Backend subscriber loss
can still occur. Preserve the earliest missed sequence and a loss count,
including new loss after an earlier gap. Numeric sequence holes from
replaceable progress alone do not count. On exhaustion the observer
checks the current record and follows the available tail. A failed
subscription marks uncertainty and requires host repair on a read. The
page rereads by itself with its finite backoff, which resets only on a
read without new loss. After that it stops and offers Retry updates.

The host retains the exact terminal record and any Terminal event.
A listing reports the session active until release. Even first attachment
by list must present the terminal snapshot. On presentation failure retry
the same frozen value. Only successful presentation permits the browser
to acknowledge the matching task, session and terminal revision via
`release_terminal_session`. A pending Close waits for release. A lost
release reply uses original-command recovery. When many sessions end together,
releases [wait their turn](#small-asynchronous-native-commands).

Terminal release and explicit task close are distinct operations. Releasing an exact terminal session unsubscribes/closes that session after terminal delivery while retaining the reviewed task; closing explicitly retires the task. No uncertainty route disposes of a task implicitly. Implemented ownership and cleanup sequencing are in `INTERFACES.md`.

The Windows host may collect renderer garbage after either operation succeeds,
once for a whole `close_tasks` that closed any, before returning its result,
only while the backend holds an idle admission reservation. This adds no bridge
command or GC authority to the page. Failed or
pending settlement does not trigger collection, and collection failure does not
rewrite successful settlement. [INTERFACES.md](INTERFACES.md#session-and-worker-boundary)
owns the idle criterion and native lifetime.

The Plan execution summary carries nullable `started_at` and `ended_at` in the
same strict UTC form as `SessionRecordView`. Both are null until a matching
execution terminal record and retained result have been captured. After capture,
`ended_at` is required. `started_at` remains null when the dispatcher worker
never started; an unrun filesystem result may still have a worker start time.
The browser validates this exact shape on Plan summary and window reads;
neither time is inferred from event receipt or a local clock.
The same execution summary carries `has_successful_copied_files`: null before
retained terminal capture, then an exact Boolean. It describes original selected
copy-like successes, not current verification eligibility or filesystem state.
`mismatch_cleared` is null and Boolean over the same span. It is true once a later
Verify has cleared the mismatch this result reports, and false again after a check
finds a new one ([rule](INTERFACES.md#closing-several-tasks)). The browser refuses
true beside any headline but `mismatch`. A change advances `execution_revision`,
as a reader keeps the summary it holds until a later revision. Every row of
`list_tasks` and the reply to `release_terminal_session` give the same value, so a
page learns of a change as the check that made it is released. Neither carries
`execution_revision` or the headline: a Plan read asked for before such a reply may
still bring the older value. A row changes only at a release too, so while a check that
ended has not been released, its task's row still gives the older one. A row other than a sync task's is null, and so is the
reply for a task that is closed already.

`scan_unread` says that a completed Inventory scan or comparison left something unread, and
that no later scan has read the whole location ([rule](INTERFACES.md#closing-several-tasks)).
It is about the task, not its current session: it stays while a later session runs,
and a task list and the reply to a release give the same value. It is always present.
False also means that no scan of the task has completed and been released yet, and a
task without a kind is always false. Planning never sets it, as the Plan carries its
own scan warnings. Storage keeps it false and reports coverage through
`unread` in the view. The reply for a task that is closed already gives false.

`check_unanswered` says that a standalone check of the task left a file that no later
one has answered ([rule](INTERFACES.md#closing-several-tasks)). It follows
`scan_unread` in all of the above, and is also in the reply to `acknowledge_inventory`
and `restore_inventory`, as acknowledging a missing file answers for it. It never
speaks of an execution's own finding, nor does `mismatch_cleared` of a standalone
check's. So a task whose execution reports a mismatch has nothing left of either kind
only if `mismatch_cleared` is true and `check_unanswered` is false. True does not say
that a file is wrong: a check that failed, or was canceled part way, leaves files
unanswered too. A new inventory view may also turn it false when a file proves gone;
no reply to a view command says so, and the next release or task list does.

### M1-8-R0 active-operation anchor contract

`get_plan_anchor` admits exactly one
of two request shapes: the unchanged `{task_id:TaskId,expected_revision:SafeInt,
node_id:NodeId}`, or `{task_id:TaskId,session_id:HexId,expected_revision:SafeInt,
operation_id:HexId}`. Mixed or additional members refuse before dispatch. Both
return the unchanged `{disposition:"current"|"conflict",view_revision:SafeInt,
node_id:null|NodeId,index:null|SafeInt}`. The operation variant uses the retained
Plan projection's operation-to-node index and the existing visible-ancestor
resolver. Under the task lock, a different current session or view revision
returns conflict with the current view revision and null target. Existing
unavailable/retired-task refusal remains active. An operation absent from the
retained Plan is invalid; an excluded operation with no visible ancestor returns
current with null target. The synthetic root is never a visible target. Existing
node-anchor callers and complete-request ingress bounds remain unchanged. No selection, filter,
sort or execution mutation is authorized by lookup. Execution and linked post-copy
verification share operation identity. Ordinary integrity uses the separate
Inventory anchor below.
The client coalesces to the latest target with bounded outstanding work and
retires replies after manual navigation or session/view change. This is the
only R0 command extension; the Plan execution-summary response also carries
the terminal record times described above. Progress timestamp retention uses
existing event fields. PRESENTATION and DESKTOP_UI own view/interaction semantics.

### Authoritative task snapshots

The Python desktop adapter owns task presentation reduction and progress
estimation. `web/task_snapshot.py` owns the state under the task lock.
Each publication carries exact task/session identity and a safe revision.
The browser validates identity, v8 shape, revision, lifecycle and result
before invoking task code once per changed observation. The page reads
display facts, active and latest settled operation and integrity IDs,
and progress and control capabilities. No raw Progress or outcome map
crosses with this observation. A new Gap clears both IDs. Terminal
delivery retains them.

A planning task admitted only in memory carries the optional snapshot
field `unsaved: true`. It warns of loss on exit and disables Execute.
The service enforces this independently of the page.

A paused session may carry `resume_notice`, nonempty text up to 512
characters. The rail and review use it to explain a blocked resume or a
pause that cannot survive exit. A new state clears it. Opening a saved
pause restores phase totals without a synthetic event, active attempt,
speed estimate or replay of earlier outcomes.

`verify_entered` keeps evidence of a brief linked verification through
completion. A zero-item final phase alone cannot establish entry.
`lifecycle_changes` distinguishes a round trip from unchanged controls. It does
not prove which command ran.
`loss_count` invalidates stale windows and Follow even if the minimum
missed sequence is unchanged. All three are local to the session.

`lifecycle_state` is the session's current lifecycle state, any of the ten
session states: the last reduced state event, `pending` before any, and the
record's state once the record is delivered, so a terminal
`session_state` and `lifecycle_state` agree. It is the snapshot's single
account of where the session is; pages word every state from it without
inferring one from the capabilities.

`session_progress` is `"none"` until the session first runs and
`"continuation"` after, so a session held by Pause all before it started reads
`"none"`; it is null once the lifecycle is terminal. `can_pause`, `can_resume`
and `can_stop` restate the dispatcher's control matrix for `lifecycle_state`
and the kind's pause support: pause only while running, resume from paused or
interrupted, stop from any nonterminal state except canceling. The observer restores lifecycle from the current record on
resubscription. A replayed state can temporarily precede the record
until the tail catches up (historical [EV-0047](../evidence/EV-0047/README.md)).
These fields are presentation, not authority: between state events they
reflect the last reduced state, and the dispatcher still decides each command.
Browser admission refuses combinations the matrix cannot produce for the
lifecycle. Desktop pages and the rail take control availability from the
capability fields
([DESKTOP_UI](DESKTOP_UI.md#live-execution-controls)). Unknown progress is
indeterminate only while the lifecycle is running, pausing or canceling.

`external_wait` is a required Boolean. Only a pending session can report it
as true. It distinguishes [volume contention](DISPATCHER.md#holds-and-waits)
from local scheduling. A change publishes an urgent revision without
changing phase, progress or controls. State transitions, loss and lifecycle
recovery clear the value. The new stream can report a continuing wait.

`live_audit_degraded` is true while the session's audit has degraded and no
terminal lifecycle state, Terminal event or terminal record has been reduced.
The reducer latches the stream's audit fact
([DISPATCHER](DISPATCHER.md#events-and-subscription)) for the session and
publishes a revision only when this field changes; Gap and lifecycle recovery
keep the latch, and a new session starts without it. The field is advisory:
the terminal result's `audit` alone states the final audit status, and the
browser refuses the field outside a live, result-free snapshot.

A failed response cannot spend evidence or authorize release. Late
responses from retired reads cannot replace a newer observation.
Snapshot revision is local to its session: replacing a Plan session with an
execution session retires the prior snapshot before adopting the new session's
independent revisions. Renderers use only a snapshot bound to the current session;
Plan Gap is not execution history loss. Revision is presentation identity, not
effect authority or a new recovery protocol.

The snapshot carries lifecycle facts, the bounded terminal result, display and
explicit incomplete facts; it never carries a complete per-item outcome map.
The terminal result retains its phase and recording-issue feedback as well as
headline axes; these are already bounded public values. A new Gap clears
temporal comparisons and estimates, but its observed loss remains visible.
Later progress can supply a displayable phase without reconstructing missing
outcomes. Terminal truth clears activity without proving item completeness.
Windows and exact details retain their separate existing bounds and owners.

Python retains only current phase/aggregate and active-item/attempt comparison
state. Reliable phase authority, fixed admitted work, attempt identity and
counter advancement remain enforced there. Lossy handoff may change the active
item without an observed inactive event; that does not settle the former item.
Matching reliable outcomes clear activity, including automatic verification
joined by operation identity. New phase, Gap and terminal reset temporal state.
Progress estimates use one monotonic sample history and exact byte subtraction.
The sink samples Progress during reduction, independently of page reads.
DESKTOP_UI owns their visible presentation policy.

Progress-comparison conflicts are presentation faults, not terminal authority:
discard the conflicting progress/phase comparisons and estimates, retain a
sticky visible inconsistent-progress diagnostic, and continue reliable/terminal
delivery. Log a bounded internal diagnostic without event content. Only these
semantic comparison faults are contained; malformed values, identity/sequence,
response byte limits and terminal-record contradictions still fail strictly.

Local drafts, focus, scrolling, command recovery handles and pending feedback
remain page-owned. None of these views grant mutable execution authority.
For terminal presentation a matching snapshot is the sole source of session
state, result and timestamps, including a null result while active. Retained
window results are a fallback only without that snapshot. Window-only counts
and trash details remain independently owned and require the matching captured
execution session; they cannot override snapshot result axes. The page does
not duplicate bridge revision admission or cache another terminal result copy.
The pinned pywebview return callback parses each serialized native response into
a private JavaScript value. Direct returns and original-result observations
adopt that value after the existing validation without another deep copy.
Snapshots are frozen recursively in place before presentation and retry.
Shared completion-event messages still require capture before
another listener can change them. These ownership boundaries preserve native
receipt custody and acknowledgment ordering.

## Command, retry, and concurrency rules

Origin and readiness authorization occur before command dispatch. Document replacement cannot roll back an admitted action. A genuine replacement permanently retires this window's command authority; canceled navigation and same-document history leave it intact. Initial readiness, effect receipts, worker custody and normal close retain their owners. [INTERFACES.md](INTERFACES.md#logging-and-host-startup) owns the unsupported-reload presentation and restart contract. The allowlist, exact payload validation, native picker confinement, hostile-text sinks, and logging privacy are bridge security requirements; external text remains text, never markup, a URL, code, or path authority.

A mutating user gesture with an effect receipt mints one `command_id`. Duplicate intent lookup precedes live revision checks and outside work. The same id with changed intent is `command_conflict`; a new id alone may reach mutable authority. Application receipt replay means no repeated effect, not necessarily identical response bytes: it can return the current allowed projection. Desktop communication recovery instead observes the original transport request and its captured response; it does not submit another mutation. Reads and observation recovery retain their own finite retry rules.

A command against a revisioned selection, lifecycle, view, projection, or result carries only the applicable expected revision. For new work, the guard and scope freeze occur under their one owner so checked intent and admitted scope cannot diverge. A conflict is a typed no-effect response; the browser rehydrates rather than guessing stale intent. Do not repeat an accepted filesystem, recorder, or lifecycle effect because a response was lost.

## Native posture and readiness

Only the packaged local document is trusted. The host forces Edge Chromium,
refuses MSHTML fallback, disables debugging/external navigation, and checks an
exact committed-source snapshot independently for each dispatch. Canceled
navigation does not change that snapshot; committed off-origin navigation does.
Attachment failure is sticky and refuses dispatch. Only `dispatch(command_json)`
is exposed to the page. No domain data travels through constructed JavaScript,
Window.state or a static-server API. Pywebview's return escaper remains
covered by installed hostile-text witnesses on dependency changes.

The shipped page has exactly one CSP meta element, first in `head`, whose raw
ASCII value is below. Shipped source and the static expected literal independently
witness it; no generated HTML or extra Python policy constant replaces them.

```text
default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'
```

Readiness has a fixed five-second deadline from native `loaded`, counted once the
host's startup database work is also ready
([INTERFACES](INTERFACES.md#logging-and-host-startup)). The page installs
its neutral receiver before appearance/shell construction, then calls `shell_ready`.
Once the native surface is confirmed safe, the host posts exactly
`{challenge:HexId,kind:"namisync.readiness.v1"}`. Only a completed current-generation
post plus matching `readiness_echo` admits OPEN commands. The nonce proves liveness,
never origin or filesystem authority. Reload closes the generation before queued
posts run; each post rechecks currency. Buffered challenge arrival is retained.
`shell_ready` is unavailable after OPEN; an exact echo replay can still acknowledge.
False/uncertain echo permits one identical-payload retry. Appearance enhancement
can degrade without revoking a confirmed safe base surface.

### Desktop exit and unsubmitted pairs

Before `shell_ready`, the packaged page installs two synchronous hooks for
ordinary desktop exit. The host supplies only its increasing positive integer
attempt number. `globalThis.namiCloseBatch(attempt)` halts the running
[pair batch](DESKTOP_UI.md#recent-pairs-and-batches) as Pause all does.
It returns one integer, covering all origins. The host accepts 0 through 48
as the number of unsubmitted pairs. Exit retires any pending Add before
counting. Its folder checks cannot enqueue a pair after the count, even
after Stay. A pair still preparing settings is unsent, as is a refused
pair or one whose Create could have left only a blank task. An
admitted plan is excluded, even if only the task list confirms its start.

While Create or Start is in flight, `-1` asks the host to poll the same
attempt. Polling never submits work. An unresolved Start, stale attempt or
invalid attempt returns `-2`. Missing, invalid or unresolved results leave
the count unknown. No task identity, folder or option crosses this boundary.
Task counts and save outcomes come from the host.

`globalThis.namiStayOpen(attempt)` retires that attempt, including delayed
polls. The batch remains halted until Resume all. The page holds no input
lock that would depend on delivery of Stay.

## Current envelopes and admission

A request is one JSON string with exactly
`{schema_version:1,request_id:HexId,command:string,payload:object}`. Version 1 is an
integer, not Boolean; duplicate/unknown keys, invalid Unicode and nonfinite values
refuse. Input order/whitespace need not be canonical. A fresh request id identifies
each transport attempt independently of gesture identity. Success is exactly
`{schema_version:1,request_id:HexId,ok:true,result:...}`; failure is
`{schema_version:1,request_id:HexId|null,ok:false,error:{code,message}}`. Echo the id
only after its own grammar passes, otherwise null. HexId is 32 lowercase hex
characters; SlotId and TaskId prefix it with `slot-` and `task-` respectively.

The complete request is bounded to 65,536 UTF-8 bytes before decoding. The complete
response is bounded to 8,388,608 canonical UTF-8 JSON bytes (sorted keys, compact
separators, valid Unicode, no nonfinite values) before native construction.
An excess returns `response_too_large` without undoing an admitted action. At most
144 exchanges are admitted, one long poll for each of 128 tasks plus 16 shared
calls; saturation is `bridge_busy`. Close waits at most 35 seconds for
quiescence, counted once database maintenance in the window has ended
([INTERFACES](INTERFACES.md#logging-and-host-startup)). These active bounds are
independent of retired BR-G-45.

`web/bridge.py` captures each hostile response occurrence and charges its exact
canonical bytes before using the detached value. String admission charges quotes
first and encodes at most 4,096 characters per chunk with strict UTF-8. If a
chunk cannot encode or fit, scalar accounting stops at the original first
failure, preserving invalid-Unicode versus size-refusal ordering and the exact
remaining budget. Temporary encoding and lookahead are bounded to one chunk;
there is no whole-response serialization or extra source enumeration.
Ordinary responses validate
owned views while projecting JSON primitives. Continuation storage keeps its
separately validated typed snapshot. Task observations use ordinary response admission.
The browser detaches native data at its adoption boundary and validates identity
before acknowledging result custody. A matching final response that fails
validation is acknowledged as an unusable, fixed outcome; this cleanup does not
adopt its payload or establish whether the effect succeeded. Foreign identities
do not earn that acknowledgment.

After handler reservation, trust recheck, envelope decode and allowlist lookup,
composition's `admit(name)` checks BOOTSTRAP/OPEN context before payload validation.
Refusal, failure or malformed admission is `bridge_unavailable`. The bridge forwards
opaque context; the command checks it before its validator. Native return custody
stays charged through exact worker exit and matching browser receipt, including
after origin loss; acknowledgement is cleanup-only and admits no command. DEFENSE
owns the trusted-base and acknowledgement policy.

The host contains obsolete pywebview return callbacks using that same document
generation. An existing native worker arms one thread-local return marker only
after dispatch finishes; the window evaluator consumes it once. Already retired
returns are skipped. A `JavascriptException` during return evaluation is contained
only if that captured generation retired. Stable-generation JS errors and other
evaluation failures propagate. No lock spans native evaluation.
This addresses callback destruction on reload, not an atomic JavaScript delivery
fence: a JS error racing retirement is treated as obsolete delivery. Command
effects, replay, response custody and actual worker-exit accounting are unchanged.
The adapter is pinned to pywebview's fresh-worker, single-return evaluation shape;
compatibility tests exercise that installed return path. Small asynchronous
commands still use that native path for their admission return.

The host submits each script to WebView2 on the UI thread. Its caller waits
on the native task with a token for that renderer. A browser or top-level
renderer exit wakes pending evaluations and prevents new submissions to the
dead renderer. A new document can evaluate with a fresh token and remains
subject to the existing replacement-document admission policy. A marked
native return and the cosmetic close-status update can discard delivery to
an exited renderer. An unresponsive renderer, subframe or utility failure
cannot retire those waits. Service close still requires actual exit of every
admitted native and command worker.

### Small asynchronous native commands

Only commands whose `CommandSpec` in `commands.py` selects the small asynchronous
work class complete this way.
`control_all_tasks` is there because bulk control can block behind a wedged
audit writer ([DISPATCHER](DISPATCHER.md)); it must not hold a responsive thread. Native dispatch
validates the request and admitted context before starting one command worker.
Ordinary `BridgeDispatcher.dispatch()` and `CommandSpec.invoke()` remain
synchronous. Custom rows default to direct delivery, as do bootstrap, picker,
list, observation and cosmetic commands. A picker display path is not subject to the
smaller completion-message wall. Mutation wrappers retain their original request
while observing delayed or unavailable results; read-only probe deadlines remain.

The direct native transport remains
`{transport_version:1,response_token:HexId|null,response:BridgeResponse}`.
An accepted asynchronous return is
`{transport_version:1,response_token:HexId,completion:{phase:"completion",generation:SafeInt,request_id:HexId,completion_token:HexId}}`.
Its current-document completion is
`{kind:"namisync.command-completion.v1",phase:"completion",generation:SafeInt,request_id:HexId,completion_token:HexId,response:BridgeResponse}`.
Both objects have exact keys. `BridgeResponse` is the unchanged version-1
success/error envelope above. After validation and capture, completion cleanup uses the exact canonical
`ack:completion:<generation>:<request_id>:<completion_token>` string. It bypasses
normal command admission, origin/readiness and saturation, but can only settle
matching existing completion/result custody, including a retained result whose
post failed. It invokes no command. Native-return receipt acknowledgment remains
a separate phase; an asynchronous admission ACK does not retire the later result.

Direct and asynchronous calls share the 144 admitted handlers. An asynchronous
exchange adds at most one worker and one completion; it creates no pending work
queue. Worker-start refusal invokes no handler. Accepted work continues despite
reload or close. Slot reuse waits for actual native-worker and command-worker
exit, native-return acknowledgment/retirement, and completion acknowledgment/
retirement. Producing a result, timing out, or failing to post is not worker
death. These count bounds make no whole-runtime memory or thread claim.

Three separate counts bound command traffic: 144 admitted handlers on the host,
64 browser command attempts and 64 document-channel command posts. Long polls
are direct calls and use only handler positions. Observed mutations and small
asynchronous commands also hold a browser attempt, which the browser refuses
locally as `bridge_busy` past 64, so an honest page cannot start more than 64
concurrent asynchronous exchanges. Sessions reserve their volumes, so only
sessions on different volumes run at once, but canceled pending sessions end
without a reservation; a bulk cancel could therefore end more than 64 sessions
together.

Terminal releases therefore wait their turn in the browser. At most eight are
open at a time, and one starts only while fewer than 64 attempts are held; the
next starts when a release settles or is refused, or when any attempt retires.
A release whose reply is five seconds late or lost gives up its place among the
eight but keeps its attempt, and recovers only through it. A queued release is
dropped when its task is closed or its session replaced; a pending Close keeps
it, since Close needs the release. The terminal state shows at once, and a
waiting task offers no recovery action.

A release refused as `bridge_busy` had no effect: the host refuses it before
reading it. It joins the end of that queue again after the waits a refused poll
uses (50, 100, 250, 500, 1000 and 2000 ms). If the host is still busy at the
seventh request, the task offers Retry updates. Any other refusal offers it at
once, and an unknown outcome is never repeated. It is the only
refused command that the page sends again by itself. The page also sends a Close
once more when the first was answered as still pending and the session has since
been released. Any other command with an effect needs a new user action.

An ended task's Setup is read when its release settles, is late or lost, or is
refused for good, so the same pace covers those reads. While a refused release
waits to be sent again, Setup waits too. When a waiting Close is sent on the
release, Setup is read only if that Close is refused.

The 144, 64 and 64 counts are enforced bounds; eight is a starting value for the
pace, not a bound. The acceptance is that no healthy release needs Retry, no
session is released twice and no stale release is sent. The last two hold by
construction and in the release-queue probe. The first can fail only while the
host stays busy for all seven requests. A full rail does fill the 144 positions
for a moment when it ends together: an answered poll keeps its position until its
native thread exits, while the polls that follow it already take theirs
([measurements](PERFORMANCE.md#many-sessions-ending-together--2026-12-24)).

The browser bounds retained original attempts to 64, with at most one early
completion per asynchronous entry. Validate exact transport and command identity
before capture or cleanup; payload validation gates successful result adoption.
Cleanup uses at most two attempts with
one-second observation deadlines; its failure cannot turn a captured valid
response into a failed operation, including ordinary asynchronous reads. Adoption
does not wait for admission or completion cleanup ACK success. The host generation learned from validated
admission or trusted observation remains completion identity. An unsolicited
completion cannot create an entry or retire another request's result. Late
responses remain adoptable while their original identity/ownership is retained.
Replacement retires browser delivery without canceling admitted work.

The asynchronous read-only recent-pairs probe keeps its five-second caller
deadline. A pre-dispatch timeout retires its entry and cannot submit later.
After dispatch, caller timeout leaves the same bounded async entry responsible
only for exact late native/completion cleanup. Early completion still waits in
its existing single-message slot for admission identity. Unknown completion
messages earn no ACK; a lost first admission or failed cleanup can retain that
bounded custody until genuine document retirement. No read resubmission or
second cleanup registry is introduced.

### Original-result observation

The command registry and browser mirror call this classification `response_policy`
(`CommandResponsePolicy` in Python): it selects a caller deadline, observed
mutation recovery, interactive wait or feedback-only behavior. It is metadata,
not a new wire field or recovery protocol.

Original-result retention applies to `create_task`, `start_plan`,
`start_inventory`, `refresh_inventory`, `start_inventory_integrity`, `control_integrity`,
`acknowledge_inventory`, `restore_inventory`,
`plan_again`, `replace_task`, `start_execution`, `mutate_plan_selection`,
`mutate_plan_scope`, `mutate_plan_highlighted_selection`, `control_execution`,
`cancel_task_session`, `control_all_tasks`, `release_terminal_session`, `close_task` and `close_tasks`. Existing domain receipts do not
provide a complete replacement: they can expire with retirement, replay a current
projection or omit a no-effect disposition. No identical resend is introduced.

The same native dispatch entry point accepts the canonical control string
`observe:<original_request_id>:<original_command>` (at most 105 characters).
It requires the current trusted document, an allowlisted OPEN command and an
accepting host. It never invokes the original handler, grants another effect,
waits for a worker or allocates another effect exchange. It can read existing
custody even when all 144 exchanges are occupied. Malformed/untrusted/closed
requests return fixed false, treated as failed communication.

An authenticated observation has the exact keys
`{transport_version:1,state:"pending"|"ready"|"unavailable",generation:SafeInt,request_id:HexId,response_token:HexId|null,completion_token:HexId|null,response:BridgeResponse|null}`.
Ready carries the original response and native token; asynchronous results also
carry their original completion token. Pending carries no final response.
Unavailable carries null tokens/response and makes no effect claim: original
admission may still arrive, or ownership may have ended. A first admission loss
can leave the browser without a generation/token; current trusted observation
supplies them. Already known generation/token and original request id must match.

Original results use the existing custody registry and exchange capacity. Direct
results retain the 8 MiB response wall and asynchronous completions their 65,536
byte wall, with fixed bounded observation metadata outside that original response.
Bind original request identity before effect and refuse duplicate live identities.
Native post failure retires that delivery attempt, not the captured original.
Validated browser capture, or classification of a matching final response as
unusable, earns the existing direct native ACK or asynchronous completion ACK.
Until that acknowledgment, genuine document retirement, host close
or process loss, result custody stays charged; there is no timer eviction or
append-only history. Unacknowledged custody can refuse new work at capacity.
Retiring a response never substitutes for actual worker exit.

Observed commands have a bounded startup wait before dispatch;
startup failure cannot leave a continuation that submits the action later.
Once dispatched, a five-second
mutation delay triggers feedback and bounded observation, not
cancellation or resubmission. One automatic round makes at most three observations,
each with a one-second deadline and 100/250 ms inter-attempt waits. A valid pending
observation remains pending when the round ends; failed/unavailable communication
qualifies that feedback without asserting effect failure or success. If a direct
delivery has already failed, a pending observation offers **Check** rather than
claiming another response will arrive automatically. A live original delivery can
still complete automatically. Persistent unavailable communication also offers
normal application close/reopen and review of current state as a fallback; it
does not promise that Check can always recover the result. The original promise
stays pending while communication is unresolved and is the sole result-adoption
path. Explicit
**Check** runs another bounded read-only
observation round; it creates neither a new mutation nor a second adoption owner.
Interactive picker wait, startup, observation, shutdown and resource deadlines
retain their separate contracts. Successful pending Close is a real lifecycle
receipt; later settlement actions remain distinct from retrying its observation.
Automatic Close continuation requires both that exact pending receipt and terminal
observation, regardless of arrival order. Consume the terminal transition once;
an unresolved first response or another pending receipt cannot create a Close
submission loop. Further known-pending settlement remains an explicit action.

A captured final `internal_error`, `response_too_large`, or matching response
that fails validation can follow an effect, but the retained response cannot
improve through observation: native custody does not rewrite its final bytes.
Classify these as noncheckable `fixed-unknown`; retain a bounded `invalid_result`
diagnostic for validation failure. Acknowledge and retire
that completed transport entry while retaining the affected UI intent fence.
Show that the outcome cannot be confirmed and direct the user to close/reopen
NamiSync and review current state; do not offer a nonworking observation Retry.
The availability of a Check closure is not itself the ownership fence.
After such a captured noncheckable review/control response, a separate explicit
Cancel may target the same active execution unless the unknown action was itself
Cancel. The existing control attempt owns that Cancel and any original-result
observation; it cannot erase the review's retained warning or permit a second
unknown Cancel. In-flight protected review commands remain fenced.
Explicit Close may clean up after a fixed review/control error when the retained
review still identifies the exact native task/session pair. That cleanup uses
the existing native cancellation and settlement owner; it does not establish
the earlier action's outcome. Unknown starts, execution admission, release and
Close keep their own fences. Task Close exposes the same blocking reason used
by its handler.

For Execute, `save_uncertain` means the durable admission could not be
confirmed. Keep the review locked even if a task listing shows no session.
Follow [the admission rules](INTERFACES.md#uncertain-execution-admission)
when the reply itself is lost.

The browser uses one attempt/completion path for direct and asynchronous
commands. Original-result observation is optional state on that attempt, not a
second delivery registry or result adopter. Ordinary read deadlines retain only
bounded late-completion cleanup; they do not adopt a result after caller timeout.
Each observed attempt exposes one stable recovery handle through its existing
callback, initially before dispatch and subsequently on state changes. Page
owners retain that reference and read its status, Check availability, checking
state and message; Check joins the existing bounded observation round. This
handle owns no second result promise. Page workflow stages, task/session/revision
guards and lifecycle settlement remain with their existing owners.

### Desktop result ownership

The [desktop traces](INTERFACES.md#desktop-ownership-traces) grant no new
retry authority. The bridge binds delivery and any permitted observation
to the original request. For Execute and Close, distinguish evidence of
that request from a later task read. The task list now projects original
execution identity alongside the current session. The browser uses that binding
so Verify cannot redirect a late reply. A preset save has no original-result observation. Preserve uncertainty
on lost delivery. Listing refresh cannot prove that save, reverse its
validated result or authorize replay.

### Current-state command recovery

`pick_folder` and the commands the [command map](#implemented-command-map) marks
current-state recovery do not retain or observe original responses.
Their submitted promises have no elapsed-time effect deadline. All except the picker
have bounded startup waiting and delayed feedback; the picker retains its
interactive wait and one live picker owner. Worker/exchange/ACK custody stays
bounded independently of original-result retention. Valid direct response capture
survives cleanup failure; ACK remains best effort after validated capture.

For an Explorer drop, the page first posts one WebView2 File with
`{drop_id}` (32 lowercase hex digits). The native handler accepts only the
trusted open document, one native file and a bounded object (128 characters,
65,536 UTF-8 bytes including the absolute path). One pending path can be
consumed once by the matching picker request in that generation. The worker
checks directory status before applying ordinary picker rules. No name or
path from the page identifies the dropped item.

View, highlight and theme recover through an authoritative current-state read
after failure or explicit Refresh. That read does not prove the earlier command
settled. A fresh action uses the displayed revision and new user intent; request
generations and revisions reject stale UI adoption. Folder editing or rechoice
can supersede an admission, with row/admission revisions suppressing late replies;
only the latest resolved choice may feed Start or batch capture. Neither kind of
uncertainty alone fences unrelated task Close or controls. Selection→Execute,
start/Close and receipt-retirement guards remain. No mutation is automatically
replayed and no new outcome store or protocol is introduced.

DocumentChannel owns a separate command FIFO and one native post owner.
Required readiness is selected first; an in-flight native send is never
preempted. Sent command receipts remain independently bounded:
queued, sending and awaiting-acknowledgement commands together cannot exceed
64. Waiting for one receipt cannot block another command's delivery or replay.
A pending appearance update gets a turn between command posts when its prior
appearance receipt has retired; one unacknowledged cosmetic message cannot
block command delivery. Replacement and close retire old queued, sending and
awaiting-acknowledgement completion delivery;
callbacks run outside bridge/channel locks. The existing atomic final epoch
check plus `PostWebMessageAsJson` gate remains under DEFENSE's pinned native
non-reentrancy premise.

Each complete command message is snapshotted to bridge-safe primitives and
bounded to 65,536 canonical UTF-8 bytes. Post-effect encoding or size failure
uses a fixed bounded uncertainty completion, never a pre-effect refusal or a
repeated handler. Actual post failure retires completion-delivery custody only;
the browser reaches its existing deadline/recovery path. Shutdown retires and
wakes delivery before its bounded worker wait, and an unfinished worker keeps
service shutdown retryable.

### Fixed errors

| Code | Message |
| --- | --- |
| `invalid_request` | The desktop request is invalid. |
| `unsupported_version` | Restart NamiSync to load a compatible desktop page. |
| `unknown_command` | This desktop action is not available. |
| `invalid_payload` | The desktop action contains invalid data. |
| `request_too_large` | The desktop request is too large. |
| `response_too_large` | The desktop response is too large. |
| `slot_unavailable` | That folder selection is no longer available. Choose both folders again. |
| `source_choice_unavailable` | That source folder selection is no longer available. Choose it again. |
| `target_choice_unavailable` | That target folder selection is no longer available. Choose it again. |
| `source_choice_changed` | The source folder changed. Check it again or choose another folder. |
| `target_choice_changed` | The target folder changed. Check it again or choose another folder. |
| `inventory_choice_changed` | The root folder changed. Check it again or choose another folder. |
| `picker_unavailable` | The folder picker could not open. Try again. |
| `command_conflict` | This action no longer matches its first attempt. Start the action again. |
| `planning_refused` | NamiSync could not start a plan for those folders. Review both folders and try again. |
| `database_overlap` | A selected folder contains a NamiSync database. Choose a folder that excludes it. |
| `comparison_database_overlap` | A folder contains a NamiSync database. Choose another folder or turn off Record in Inventory. |
| `comparison_unavailable` | A comparison folder was unavailable or had changed. Check both folders and try again. |
| `task_unavailable` | That desktop task is no longer available. |
| `task_capacity` | All 128 task slots are in use, including the one kept for replacing a task. Close a finished task, then try again. |
| `save_refused` | The task change could not be saved. Try again. |
| `save_uncertain` | The task change could not be confirmed. Reopen NamiSync to check saved tasks. |
| `task_slot_reserved` | The last of 128 task slots is kept for replacing a task. Close a finished task, then try again. |
| `admission_busy` | NamiSync is busy starting or cleaning up a session. Try again in a moment. |
| `maintenance_pending` | NamiSync is finishing maintenance. Try again in a moment. |
| `database_maintenance` | Database maintenance is in progress. Wait for it to end, then start this again. |
| `ledger_restoring` | The ledger is being restored now. Wait for it to end, then start this again. |
| `ledger_restored` | The ledger was replaced after this folder was chosen. Choose the folder again. |
| `inventory_capacity` | Inventory command capacity is full. Close a task where you used Refresh, Verify, Baseline, Acknowledge or Restore. |
| `observation_conflict` | That desktop task is already observing different work. |
| `bridge_busy` | NamiSync is busy. Try this action again. |
| `bridge_unavailable` | NamiSync is closing or this desktop page is no longer trusted. |
| `internal_error` | NamiSync could not complete the desktop action. |

Explicit admission and payload refusals are definitive. A live database
under either Sync root or the Inventory root gives `database_overlap`.
For Compare this check applies only with recording on and gives
`comparison_database_overlap`. Failed folder admission or a volume change
during comparison setup gives `comparison_unavailable`, including on
Rescan and restart. These errors carry no paths or exception text.

Of the `TASK_EFFECT_CAPACITY` task slots the last is kept for a replacement:
`task_slot_reserved` refuses a create or Plan again when 127 are in use, and
`task_capacity` refuses those and `replace_task` when all 128 are. For a create or
Plan again the page words that one "Close two finished tasks". `internal_error` after
admitted work may instead mean uncertain result delivery; the task-command
wrappers retain their existing uncertainty recovery. Native command rows
bind the payload validator and handler to a readiness phase, work class
and response policy. Validators enforce each command's ID and revision
fields. The host enforces phase admission and browser wrappers decide
when to retry. Handler data cannot change either decision.
No private detail is appended to errors.

`admission_busy` is a definitive task start refusal when the dispatcher
cannot accept another admission while starting or cleaning up a session.
Keep Setup edits and offer a manual retry. Never resubmit automatically.
This refusal is distinct from a lost reply after admission.

`maintenance_pending` is a definitive refusal before session admission when
the five-second idle-maintenance wait budget expires. No task session starts,
and the refusal triggers no automatic resubmission or uncertain-result recovery.
Existing pending-response observation may already have begun before the refusal
arrives; the definitive response settles that wait. Retry
can succeed once maintenance actually settles. The timeout does not release
the idle reservation or cancel native collection or pruning. [INTERFACES](INTERFACES.md)
owns that lifecycle boundary.

`database_maintenance` is likewise a definitive refusal before session
admission: a task start (Setup inventory, inventory refresh, integrity or
execution) whose session the dispatcher refused because database maintenance
holds the pair ([DATABASE](DATABASE.md#maintenance-claim)). The task registry
classifies the core `SessionAdmissionRefused`; no session starts, the task
returns to its prior state, execution's selection returns to review, and no
uncertain-result recovery runs. The page shows the fixed message and retry can
succeed once maintenance ends. The message names no path.

`ledger_restoring` and `ledger_restored` are the same refusal for a start that
meets a ledger restore in this window (M2-B3b), a plan or an inventory of
another folder included. The second means the start was admitted before the restore and
submitted after it, so retrying it unchanged is not offered: the
folder is chosen again. It also answers an Inventory start, Refresh, Baseline,
Verify or Rebaseline whose location id was read from a ledger that another
process has replaced since (M2-B22); the task stays as it was. For the same
reason it answers `open_inventory_view`, `get_inventory_detail`,
`acknowledge_inventory` and `restore_inventory` on a view of the replaced
ledger: nothing is read into the view or changed. Its published rows stay
readable as the record of its scan, since windows, anchors and an unchanged
reopening use no ledger. A sync task finds its target by path, so its next
rebuilt view is the current ledger's, without the earlier selection, scan facts
or integrity context; it is refused only if that ledger has no such target. A
folder remembered from the replaced ledger is refused
earlier, as a choice no longer available ([Slot lifetime](#slot-lifetime)).

## Implemented command map

These rows are active in `namisync/interfaces/web/commands.py` and mirrored by
the packaged wrapper. Payload/result key sets are exact. SafeInt is a non-Boolean
integer in `0..9_007_199_254_740_991`; Theme is `system|light|dark`. Except the two
BOOTSTRAP rows, commands require OPEN.

| Command | Payload | Result | Deadline / retry |
| --- | --- | --- | --- |
| `shell_ready` | `{}` | `{acknowledged:true}` | BOOTSTRAP; 5 s; none |
| `readiness_echo` | `{challenge:HexId}` | `{acknowledged:boolean}` | BOOTSTRAP with exact post-open replay; 5 s; one identical-payload retry after false/uncertainty |
| `pick_folder` | `{purpose:"source"\|"target"\|"inventory"}` | `null` or `LocationChoice` | interactive; no deadline or automatic retry |
| `pick_folder` | `{purpose:"browse"}` | `null` or inert path text | interactive; no deadline or automatic retry |
| `pick_folder` | either purpose shape above plus `drop_id` | same success shape, `false` for a file or `null` if unavailable | interactive, consumes drop without opening a dialog |
| `shell_action` | `{row:ShellRow,action,side}` | [path actions](#path-actions) | interactive, no automatic retry |
| `read_volumes` | `{refresh:boolean}` | array of up to 26 `VolumeRow` values | direct read, 5 s, no automatic retry |
| `read_setup` | `{task_id:null\|TaskId}` | `{task_id:null\|TaskId,snapshot:SetupSnapshot,recents:null\|RecentLocations}` | 5 s; one identical-payload retry |
| `edit_setup` | `{task_id:TaskId}` | `{task_id:TaskId,task_kind:"sync-plan"\|"inventory",source:null\|LocationChoice,target:null\|LocationChoice,root:null\|LocationChoice,options:null\|SetupOptions}` | 5 s feedback; no deadline or automatic retry |
| `read_setup_defaults` | `{}` | canonical `SetupOptions` | 5 s; one identical-payload retry |
| `commit_setup_defaults` | `{patch:SetupDefaultsPatch}` | canonical `SetupOptions` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `read_notifications` | `{}` | `NotificationSettings` | async-small, 5 s, one identical-payload retry |
| `save_notifications` | `{enabled:boolean}` or `{kinds:NotificationKind[]}` | `NotificationSettings` | async-small, 5 s feedback, current-state recovery without replay |
| `probe_recent_pairs` | `{}` | `{ledger_instance:HexId,pairs:[{mapping_id:LocationId,source_id:LocationId,target_id:LocationId,source_state:LocationState,target_state:LocationState}]}` | async-small; 5 s; no automatic retry |
| `prepare_setup` | `{options:SetupOptions}` | canonical `SetupOptions` | 5 s; one identical-payload retry |
| `admit_location` | `{purpose:"source"\|"target"\|"inventory",candidate:LocationCandidate}` or `{purpose:"source"\|"target"\|"inventory",continuation_id:SlotId,mount_index:SafeInt}` | `LocationChoice` | current-state recovery; 5 s feedback; no mutation replay |
| `read_presets` | `{}` | `{state:PresetsState,presets:[PresetSummary]}` | 5 s; one identical-payload retry |
| `probe_presets` | `{}` | `{state:PresetsState,presets:[PresetAvailability]}` | async-small; 5 s; no automatic retry |
| `apply_preset` | `{name:PresetName}` | `{disposition:"applied"\|"refused",reason:null\|PresetRefusal,preset:null\|PresetSummary,source:null\|LocationChoice,target:null\|LocationChoice,root:null\|LocationChoice,options:null\|SetupOptions}` | current-state recovery; 5 s feedback; no mutation replay |
| `save_preset` | `{name:PresetName,kind:"sync",source_id:SlotId,target_id:SlotId,options:SetupOptions}` or `{name:PresetName,kind:"inventory",root_id:SlotId}` | `PresetChange` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `rename_preset` | `{name:PresetName,new_name:PresetName}` | `PresetChange` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `delete_preset` | `{name:PresetName}` | `PresetChange` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `reorder_presets` | `{kind:"sync"\|"inventory",names:[PresetName],from_index:int,to_index:int}` | `PresetChange` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `recover_presets` | `{}` | `PresetChange` | async-small; current-state recovery; 5 s feedback; no mutation replay |
| `list_history_runs` | `{activity_kind:null\|ActivityKind\|[ActivityKind],since:null\|HistoryInstant,until:null\|HistoryInstant,after:null\|HistoryCursor}` | `{state:"listed"\|"cursor-invalid"\|"unreadable",reason:null\|HistoryUnreadable,page:null\|{runs:[HistoryRunSummary],next_cursor:null\|HistoryCursor}}` | 5 s feedback; no deadline or automatic retry |
| `read_history_run` | `{run_token:HexId}` | `{state:"found"\|"unknown-run"\|"unreadable",reason:null\|HistoryUnreadable,run:null\|HistoryRunSummary}` | 5 s feedback; no deadline or automatic retry |
| `read_history_items` | `{run_token:HexId,after_order:SafeInt,through_order:null\|SafeInt,removed_item_count:null\|SafeInt}` | `{state:"listed"\|"unknown-run"\|"run-changed"\|"unreadable",reason:null\|HistoryUnreadable,page:null\|HistoryItemPage}` | 5 s feedback; no deadline or automatic retry |
| `save_history_note` | `{run_token:HexId,expected_note:null\|string,note:null\|string}` | `{state:"saved"\|"changed"\|"unknown-run"\|"refused",reason:null\|"note-invalid"\|"history-in-use"\|"history-unavailable",note:null\|string,direction:null\|string}` | 5 s feedback; no deadline or automatic retry |
| `list_locations` | `{after:null\|LocationId,ledger_instance?:HexId,query?:string}` | `{state:"listed"\|"replaced"\|"unreadable",reason:null\|LedgerUnreadable,page:null\|{ledger_instance:HexId,locations:[LedgerLocation],next_after:null\|LocationId}}` | 5 s feedback; no deadline or automatic retry |
| `read_location_counts` | `{location_id:LocationId,ledger_instance:HexId}` | `{state:"counted"\|"gone"\|"replaced"\|"unreadable",reason:null\|LedgerUnreadable,counts:null\|LocationCounts}` | 5 s feedback; no deadline or automatic retry |
| `read_prune_days` | `{}` | `PruneDays` or settings refusal | 5 s feedback, no deadline or retry |
| `read_prune_status` | `{}` | `PruneStatus` or settings refusal | 5 s feedback, no deadline or retry |
| `save_prune_days` | one field of `PruneDays` or `{auto_prune:false}` | saved `PruneDays`, conflict or settings refusal | 5 s feedback, no deadline or retry |
| `review_prune` | `PruneDays` | `{state:"reviewed",review:PruneReview}` or `PruneRefusal` | 5 s feedback, no deadline or retry |
| `commit_prune` | `{token:HexId}` optionally with `enable:PruneDays` | `PruneResult` or `PruneRefusal` | 5 s feedback, no deadline or retry |
| `review_purge` | `{location_id:LocationId}` | `{state:"reviewed"\|"gone"\|"unreadable",reason:null\|LedgerUnreadable,review:null\|PurgeReview}` | 5 s feedback; no deadline or automatic retry |
| `commit_purge` | `{location_id:LocationId,token:HexId}` | `LocationCommit` | 5 s feedback; no deadline; no mutation replay |
| `review_forget` | `{location_id:LocationId}` | `{state:"reviewed"\|"gone"\|"unreadable",reason:null\|LedgerUnreadable,review:null\|ForgetReview}` | 5 s feedback; no deadline or automatic retry |
| `commit_forget` | `{location_id:LocationId,token:HexId}` | `LocationCommit` | 5 s feedback; no deadline; no mutation replay |
| `list_database_leftovers` | `{}` | `{databases:[DatabaseLeftovers,DatabaseLeftovers]}` | 5 s feedback; no deadline or automatic retry |
| `check_databases` | `{}` | `{state:"checked"\|"in-use",databases:[DatabaseFinding]}` | 5 s feedback; no deadline or automatic retry |
| `backup_databases` | `{}` | `DatabaseBackupResult` | 5 s feedback; no deadline; no mutation replay |
| `review_restore` | `{role:"ledger"\|"history",backup:BackupName}` | `{state:"reviewed"\|"gone"\|"maintenance-active"\|"unavailable",review:null\|RestoreReview}` | 5 s feedback; no deadline or automatic retry |
| `delete_database_file` | `{role:"ledger"\|"history",token:HexId}` | `{state:"done"\|"gone"\|"database-in-use"\|"unavailable"}` | 5 s feedback, no deadline or retry |
| `restore_database` | `{role:"ledger"\|"history",backup:BackupName}` | `DatabaseRestoreResult` | 5 s feedback; no deadline; no mutation replay |
| `create_task` | `{command_id:HexId}` | `{task_id:TaskId}` | observed original result; 5 s feedback; no mutation replay |
| `list_tasks` | `{}` | `{tasks:[{task_id:TaskId,folder_labels:[string],task_kind:null\|"sync-plan"\|"inventory"\|"comparison"\|"storage",request_id:null\|HexId,plan_request_id:null\|HexId,execution_session_id:null\|HexId,session_id:null\|HexId,session_kind:null\|TaskSessionKind,session_state:null\|"active"\|"completed"\|"failed"\|"canceled"\|"refused",session_released:boolean,prior_session_id:null\|HexId,restore_state:null\|"ready"\|"interrupted"\|"unknown"\|"close-only"\|"opening"\|"check",predecessor:null\|TaskPredecessor,scan_unread:boolean,check_unanswered:boolean,mismatch_cleared:null\|boolean}]}` | 5 s; one identical-payload retry |
| `start_plan` | `{task_id:TaskId,command_id:HexId,source_id:SlotId,target_id:SlotId,options:SetupOptions}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` | observed original result; 5 s feedback; no mutation replay |
| `start_inventory` | `{task_id:TaskId,command_id:HexId,root_id:SlotId}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` | observed original result; 5 s feedback; no mutation replay |
| `plan_again` | `{task_id:TaskId,command_id:HexId,source_mount:null\|string,target_mount:null\|string}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` | observed original result; 5 s feedback; no mutation replay |
| `replace_task` | `{command_id:HexId,task_id:TaskId,session_id:HexId,setup:null\|{source_id:SlotId,target_id:SlotId,options:SetupOptions}\|{root_id:SlotId},accept_loss:boolean}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` of the new task, or `{disposition:"confirmation-required",revision:SafeInt,state:"reviewing",session:null,refusal:null}` | observed original result; 5 s feedback; no mutation replay |
| `open_saved_task` | `{task_id:TaskId,session_id:HexId}` | `{session_id:HexId}` | async-small, feedback only, no retry |
| `open_plan_view` | `{task_id:TaskId}` | `PlanViewSummary` | 5 s; one identical-payload retry |
| `open_inventory_view` | `{task_id:TaskId}` | `InventoryViewSummary` | 5 s; one identical-payload retry |
| `refresh_inventory` | `{task_id:TaskId,request_id:HexId,command_id:HexId,expected_revision:SafeInt,node_id:null\|NodeId}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` | observed original result; 5 s feedback; no mutation replay |
| `start_inventory_integrity` | `{task_id:TaskId,request_id:HexId,command_id:HexId,expected_revision:SafeInt,mode:"baseline"\|"verify"\|"rebaseline",accept_current_evidence:boolean,scope:"selected"\|"copied"}` | `{task_id:TaskId,request_id:HexId,session_id:HexId}` | observed original result; 5 s feedback; no mutation replay |
| `control_integrity` | `{task_id:TaskId,session_id:HexId,action:"pause"\|"resume"\|"cancel"}` | as `control_execution` | observed original result; 5 s feedback; no mutation replay |
| `acknowledge_inventory`, `restore_inventory` | `{task_id:TaskId,request_id:HexId,command_id:HexId,expected_revision:SafeInt,node_id:null\|NodeId}` | `InventoryVisibilityResult` | observed original result; 5 s feedback; no mutation replay |
| `update_inventory_view` | `{task_id:TaskId,expected_revision:SafeInt,search_query:string,filters:[InventoryFilter],sort_column:"path"\|"filename"\|"size"\|"mtime",sort_direction:"ascending"\|"descending",collapse_node_id:null\|NodeId,collapsed:null\|boolean}` | `InventoryViewSummary` | current-state recovery; 5 s feedback; no mutation replay |
| `set_inventory_selection` | `{task_id:TaskId,request_id:HexId,expected_revision:SafeInt,node_id:null\|NodeId,selected:boolean}` | `InventoryViewSummary` | current-state recovery; 5 s feedback; no automatic retry or mutation replay |
| `mutate_inventory_highlight` | Same compact gesture and expected view/highlight revision fields as `mutate_plan_highlight` | `InventoryViewSummary` | current-state recovery; 5 s feedback; no mutation replay |
| `set_inventory_highlighted_selection` | `{task_id:TaskId,request_id:HexId,expected_revision:SafeInt,expected_highlight_revision:SafeInt,selected:boolean}` | `InventoryViewSummary` | current-state recovery; 5 s feedback; no mutation replay |
| `get_inventory_window` | `{task_id:TaskId,expected_revision:SafeInt,offset:SafeInt,limit:1..256}` with optional `anchor_node_id:NodeId` | `{disposition:"current"\|"conflict",view_revision:SafeInt,highlight_revision:SafeInt,offset:SafeInt,total:SafeInt,rows:[InventoryWindowRow]}`; nominated reads also echo `anchor_node_id` and return `anchor_visible_index:SafeInt\|null` | 5 s; one identical-payload retry |
| `get_inventory_anchor` | `{task_id:TaskId,session_id:HexId,expected_revision:SafeInt,item_id:string}` | `{disposition:"current"\|"conflict",view_revision:SafeInt,node_id:null\|NodeId,index:null\|SafeInt}` | 5 s; one identical-payload retry |
| `get_inventory_detail` | `{task_id:TaskId,expected_revision:SafeInt,node_id:NodeId}` | `{disposition:"current"\|"conflict"\|"unavailable",view_revision:SafeInt,node_id:NodeId,snapshot:null\|InventorySnapshotDetail,detail:null\|InventoryCurrentDetail}` | 5 s; one identical-payload retry |
| `update_plan_view` | `{task_id:TaskId,expected_revision:SafeInt,search_query:string,filters:[PlanFilter],sort_column:"path"\|"filename"\|"size"\|"mtime",sort_direction:"ascending"\|"descending",collapse_node_id:null\|NodeId,collapsed:null\|boolean}` | `PlanViewSummary` | current-state recovery; 5 s feedback; no mutation replay |
| `get_plan_window` | `{task_id:TaskId,expected_revision:SafeInt,offset:SafeInt,limit:1..256}` | `{disposition:"current"\|"conflict",view_revision:SafeInt,offset:SafeInt,total:SafeInt,execution:ExecutionSummary,rows:[PlanWindowRow]}` | 5 s; one identical-payload retry |
| `get_plan_detail` | `{task_id:TaskId,expected_revision:SafeInt,node_id:NodeId}` | `{disposition:"current"\|"conflict",view_revision:SafeInt,node_id:NodeId,detail:null\|PlanNodeDetail}` | 5 s; one identical-payload retry |
| `get_execution_detail` | `{task_id:TaskId,operation_id:HexId,expected_execution_revision:SafeInt}` | `{disposition:"current"\|"conflict"\|"not-retained",execution_revision:SafeInt,operation_id:HexId,operation:null\|OperationItemView,automatic_verification:null\|IntegrityOutcomeView,evidence:null\|ExecutionEvidence}` | 5 s; one identical-payload retry |
| `get_plan_anchor` | `{task_id:TaskId,expected_revision:SafeInt,node_id:NodeId}` or `{task_id:TaskId,session_id:HexId,expected_revision:SafeInt,operation_id:HexId}` | `{disposition:"current"\|"conflict",view_revision:SafeInt,node_id:null\|NodeId,index:null\|SafeInt}` | 5 s; one identical-payload retry |
| `reveal_plan_move` | `{task_id:TaskId,expected_revision:SafeInt,node_id:NodeId}` | `{summary:PlanViewSummary,node_id:null\|NodeId,index:null\|SafeInt}` | current-state recovery; 5 s feedback; no mutation replay |
| `mutate_plan_selection` | `{task_id:TaskId,command_id:HexId,expected_view_revision:SafeInt,expected_selection_revision:SafeInt,node_id:NodeId,selected:boolean}` | `PlanViewSummary` | observed original result; 5 s feedback; no mutation replay |
| `mutate_plan_scope` | `{task_id:TaskId,command_id:HexId,expected_view_revision:SafeInt,expected_selection_revision:SafeInt,selected:boolean}` | `PlanViewSummary` | observed original result; 5 s feedback; no mutation replay |
| `mutate_plan_highlight` | `{task_id:TaskId,expected_view_revision:SafeInt,expected_highlight_revision:SafeInt,gesture:"clear"\|"replace"\|"toggle"\|"extend"\|"add-range",node_id:null\|NodeId}` | `PlanViewSummary` | current-state recovery; 5 s feedback; no mutation replay |
| `mutate_plan_highlighted_selection` | `{task_id:TaskId,command_id:HexId,expected_view_revision:SafeInt,expected_highlight_revision:SafeInt,expected_selection_revision:SafeInt,selected:boolean}` | `PlanViewSummary` | observed original result; 5 s feedback; no mutation replay |
| `start_execution` | `{task_id:TaskId,request_id:HexId,command_id:HexId,expected_revision:SafeInt,destructive_acknowledged:boolean}` | task/session start or `{disposition:"in-flight"\|"frozen"\|"conflict"\|"confirmation-required"\|"preflight-refused",revision:SafeInt,state:"reviewing"\|"committing"\|"committed"\|"save_uncertain",session:null\|{request_id:HexId,session_id:HexId},refusal:null\|{origin:"preflight",codes:[RefusalCode]}}` | observed original result; 5 s feedback; no mutation replay |
| `control_execution` | `{task_id:TaskId,session_id:HexId,action:"pause"\|"resume"\|"cancel"}` | `{code:string,session_id:HexId,before:null\|string,after:null\|string,detail:string,accepted:boolean}` | observed original result; 5 s feedback; no mutation replay |
| `cancel_task_session` | `{task_id:TaskId,session_id:HexId}` | as `control_execution`; a session that is no longer the task's own answers `code:"not-found"`, `accepted:false` | observed original result; 5 s feedback; no mutation replay |
| `control_all_tasks` | `{action:"pause"\|"resume"\|"cancel"}` | `{paused:SafeInt,held:SafeInt,already_pausing:SafeInt,still_running:SafeInt,resumed:SafeInt,canceling:SafeInt,opening:SafeInt}`; every key is always present. Resume all reports only `resumed` and `opening`, Cancel all only `canceling`, and Pause all neither; a nonzero count another action owns is malformed. `canceling` counts the sessions this call asked to cancel, not ones that ended `canceled`. `opening` counts saved tasks still opening after the release, which this call did not resume | async-small; observed original result; 5 s feedback; no mutation replay |
| `read_task_snapshot` | `{task_id:TaskId,session_id:HexId,after_revision:null\|SafeInt}` | Complete task snapshot v8 | 30 s client / 25 s server, repeatable read |
| `release_terminal_session` | `{task_id:TaskId,session_id:HexId,terminal_revision:PositiveSafeInt}` | `{task_id:TaskId,session_id:HexId,scan_unread:boolean,check_unanswered:boolean,mismatch_cleared:null\|boolean}` | observed original result; 5 s feedback; no mutation replay |
| `close_task` | `{task_id:TaskId,session_id:null\|HexId}` | `{task_id:TaskId,session_id:null\|HexId,disposition:"pending"\|"closed"}` | observed original result; 5 s feedback; no mutation replay |
| `close_tasks` | `{tasks:[{task_id:TaskId,session_id:null\|HexId}]}`, 1 to 128 entries with distinct task ids | `{tasks:[{task_id:TaskId,session_id:null\|HexId,disposition:"closed"\|"kept"\|"failed"\|"save_refused"\|"save_uncertain"}]}`, one per entry in request order. A closed task is gone. A [kept task](INTERFACES.md#closing-several-tasks) was left alone. A failed Close did not finish. A refused save preserves prior actions and an uncertain one requires reopening. Both count as failures and apply only to session tasks. | async-small; observed original result; 5 s feedback; no mutation replay |
| `read_cosmetic_section` | `{section:"appearance",value_version:1,applied_presentation_revision:SafeInt\|null}` | `{section:"appearance",value_version:1,revision:SafeInt,dirty:boolean,value:{theme:Theme}}` | 5 s; one identical-payload retry |
| `replace_cosmetic_section` | `{section:"appearance",value_version:1,expected_revision:SafeInt,value:{theme:Theme}}` | same cosmetic snapshot plus `disposition:"applied"\|"noop"\|"conflict"` | current-state recovery; 5 s feedback; no mutation replay |

Non-null replay sequences crossing the browser remain JavaScript-safe. Command id
and revision fields are forbidden unless named. Starts submit complete canonical
options; mirror is not admitted here. A client deadline does not cancel
an admitted Python handler. Start replay resolves retained wire intent before
volatile slots: equal id/intent survives expiry; changed wire/resolved intent
conflicts. Lifecycle release/close uses exact owner identity and idempotent
recovery, not invented command receipts.

`get_inventory_anchor` carries the opaque current integrity item ID unchanged,
nonempty and bounded to 1,024 UTF-8 bytes at the adapter ingress. Under the task lock,
lookup binds the ordinary request/session/mode/location and current view object.
Stale session/view returns conflict; a foreign location or mapped out-of-scope
subject refuses. Selected scope uses frozen membership; copied scope uses pure
workflow admission. An admitted subject absent from the displayed projection,
or with no visible ancestor, returns a null target. Lookup does not read the
ledger, bind row/path associations or mutate selection/view state.

Inventory selection is a process-live presentation gesture on the current
released publication. A null node selects/deselects matching files in the location;
a folder resolves matching files in its complete subtree, including collapsed
and off-window subjects. Current search/facets constrain the gesture, not the
complete selection later frozen by an integrity start. Warnings are inert and directories supply
membership rather than becoming selected files. Exact request and view revisions
fence the gesture; conflict changes nothing, and an unchanged assignment is a
no-op. Selection advances the existing view revision. A rebuilt view, such as the one
that follows `acknowledge_inventory`, no longer selects files acknowledged as missing;
its new revision refuses a start confirmed on the older selection. There is no new receipt,
session, filesystem effect or mode-eligibility decision.

`InventoryViewSummary` additionally supplies `selected_file_count`,
`selectable_file_count`, `hidden_selected_file_count`, matching-scope
`scope_selectable_file_count`, `scope_selected_file_count` and `selection`
(`none`, `partial`, `all`). Hidden counts mean search/facet exclusion, not collapsed
or unloaded rows. Each window row supplies `selectable` and the same tri-state
`selection`; notices and folders without matching files are nonselectable with `none`,
even when a folder's complete rollup contains files. Counts and
states derive from server membership, never browser row enumeration. Request,
response and row limits remain unchanged. Standalone desktop checkboxes consume
these authoritative states. Stale or uncertain selection gestures refresh the
publication without resending the gesture. Integrity starts use the existing
original-command observation path; rebaseline confirmation is bound to the exact
request and view revision, rather than reusable acceptance for a later selection.

Inventory summaries also carry the independent highlight revision, anchor,
focus, visible focus index and count; windows carry the matching revision and
Boolean row flags. The shared server reducer resolves compact gestures over
the ordered visible sequence. Highlighted selection requires the displayed
view and highlight revisions and resolves matching file membership server-side.
A stale gesture changes nothing. Search/facets and new publication clear
highlights; sorting, collapse and checkbox selection preserve them. Exact shapes
remain owned by `inventory_review.py`, `commands.py` and `bridge.js`.

Initial inventory publication requires exact terminal delivery and successful
session release. A prior complete view remains readable during a new scan or a
failed replacement; its request identity continues to name that publication.
`InventoryViewSummary` carries task/request/location identity, view revision,
`scan_request_id`, frozen scan metadata, complete-domain rollup and current search/filter/sort/collapse
state. `scan_request_id` identifies the actual retained inventory scan. It and
scan completeness, scope, observed count and missing count are all null when
there was no inventory scan, as on a released execution's target-ledger read.
Ledger projection completeness never stands in for scan completion.
The scan-time `recall` aggregate is null with absent scan provenance; otherwise
it contains `file_count`, decimal-string `size` (null on `size_overflow`), and
`size_partial` for counted known files without size evidence. Plan summaries
carry separate source/target aggregates from all scan records after
scan ignores, independent of selection, operation coverage and view gestures.
These are logical file bytes, not predicted download bytes. Inventory
`recall_item_count` and Plan `filter_counts.recall` count matching observed
domain items, including directories and a recorded root; they are distinct from
file totals. Existing root-hidden windows do not add a visible root row.
The `recall` filter overlaps existing categories, so Plan `all` remains the sum
of its exclusive operation/notice categories, excluding `recall`. Window rows
carry a Boolean `recall`; missing inventory rows and synthetic ancestors do not
inherit it from historical metadata or descendants. Exact validators admit these
fields without changing execution/selection authority. GUI totals remain deferred.

Warning count still describes projection notices. Scan scope is a bounded descriptor naming the entire location, one exact
item, one recursive folder, or a multi-subject selection; it carries at most one
path, never the complete scope arrays. It belongs to the producing publication,
including while a newer scan is running or refused. `InventoryWindowRow` supplies server-derived frames and domain status,
raw size/mtime and rollup, or an informational warning. Its nullable
`recorded_checksum` is the stored attestation's 16-byte XXH3-128 digest as exactly
32 lowercase hex characters; it is null when there is no baseline, on synthetic
ancestors and on notices. It remains stored baseline evidence for modified,
missing and reappeared rows and never claims verification of current bytes.
`checksum_provenance` is present with the digest (`copy`, `readback`,
`verify` or `adopted`) and otherwise null. During Baseline, Verify or
Rebaseline, window reads refresh this digest, its provenance and
`has_baseline` together from the matching ledger instance, location,
row and path. The scan's other facts and selection stay fixed.
The source-owned exact
shapes are serialized by `inventory_review.py` and validated by `bridge.js`.
`InventoryFilter` admits present, unverified, verified, modified, reappeared,
unsupported, missing, mismatched, acknowledged and notice. Path sort is ascending
only; reset is an explicit path/ascending gesture. Windows contain at most 256
rows and conflict replies contain no rows. A nominated active node's visible
index is resolved in the same current view as the window, using the existing
index without I/O. Null means that exact node is absent from the current visible
sequence; it never substitutes a visible ancestor. Only an admitted current reply
for the still-retained node may update or clear browser active identity. A
conflict cannot authorize clearing. Calls without a nomination keep the original
request and response shape. Inventory window display is a basename
bounded to 300 UTF-16 units; flat warning rows show the warning code and a path
tail bounded to 255 units. Their warning object is exactly `{code,detail}`, with
detail bounded to 300 units. No complete path is repeated in a window. These
limits preserve Unicode characters; IDs and closed enums retain their full values.
Current detail returns a fresh
location-scoped ledger row, observed stat and optional attested subject/content
evidence. Signed-64 scalars and full native file indexes cross as decimal text;
digest and provenance remain raw. Removed/renamed rows return unavailable.
Task/session/request/generation and view revision fence adoption after the read;
warnings and synthetic ancestors cannot trigger ledger detail reads. The response
also carries `snapshot:null|{path,warning}` from the retained projection under
the same view revision. `path` is a nullable complete original-spelling path
(empty denotes root), and `warning` is null or `{code,detail}` with the complete
scan diagnostic. Current rowless folder/notice responses have `detail:null` and
a snapshot; domain rows retain the existing fresh ledger detail and also supply
their scan-time snapshot. Conflict and unavailable replies null both fields.
The synthetic root is refused. These four
commands grant no visibility mutation or integrity authority themselves.

`refresh_inventory` requires the exact current released task request and retained
view revision. Its optional node is resolved server-side into full, exact-leaf or
recursive-folder scope; warning nodes refuse before scan work. No client path or
location enters this command. Each original success or failure is retained until
task Close under the shared 48-entry inventory command bound, reserved before
effect. A fresh command can retry from a prior complete view after an unavailable
root returns. Capacity refusal uses the fixed `inventory_capacity` message and
directs the user to close a task where they used Refresh, Verify, Baseline,
Acknowledge or Restore, the only tasks holding entries. Replacement publication
advances the view revision and preserves
search, facets, sort and surviving collapsed folders; failed construction leaves
the old publication intact. Scan completeness remains separate from projection
completeness.

`start_inventory_integrity` is an observed asynchronous mutation with exact
`task_id`, `request_id`, `command_id`, `expected_revision`, `mode`,
`accept_current_evidence` and `scope` fields. Mode is baseline, verify or rebaseline; the
acknowledgement is an exact Boolean and must be true for rebaseline. No path,
row population or location comes from the browser. Original receipt recovery
precedes current-publication checks. Fresh admission requires nonempty complete
server scope and shares the 48-entry inventory command capacity. Changed
original intent conflicts. `control_integrity` is an observed direct mutation
with exact task/session/action (pause, resume or cancel).

`cancel_task_session` stops the task's current scan or planning session without
closing the task: it is the cancel that Close requests, without the close. An
accepted reply says only that the stop was requested; the session's snapshot says
how it ended, so a save already under way still completes. A stop that comes too
late is an ordinary `accepted:false` reply, never an error: `illegal-state` with
the session's state while it is retained, `not-found` once it was released or
replaced or its task closed. Asking again is therefore safe. Execution and
integrity sessions keep their own control commands and answer `task_unavailable`
here. `control_execution` and `control_integrity` answer a task that is no longer
listed the same way, since a replacement or a Close can end it under a control
already sent; a listed task whose session is another one stays
`task_unavailable`. All three word the late answer "This task has already
finished."

The required `execution_session_id` is null on blank, standalone Inventory
and planning tasks. On an executing Sync task it equals the current session
ID. A later auxiliary session has its own distinct ID and keeps the original
execution ID, including after release. The native and browser validators
enforce this association. The field grants no control over another session.

Sync tasks retain their original `plan_request_id` while `request_id`,
`session_id` and `session_kind` describe current activity. `TaskSessionKind` is
`sync-plan`, `sync-execution`, `comparison`, `storage`, `inventory`, `baseline`, `verify` or `rebaseline`;
it is null exactly when the session ID is null. Inventory
tasks have no Plan request. Plan reads resolve original identity, including
after auxiliary starts; retained Plan summaries identify the original execution.
Fresh auxiliary starts require a released association with the same retained
Plan token. Their current-session Close also retires the original retained Plan
and execution; an old execution session cannot control or close its successor.
The browser adopts the accepted start's current request and session together,
while retaining original Plan identity. A task-list read begun before that
acceptance cannot overwrite it; reconciliation reads current state afterward.

Ordinary integrity `scope` is exactly `selected` or `copied`; copied is valid
only for Verify on a retained released execution task. Selected freezes complete
checkbox membership; copied freezes successful byte-producing target paths from
the retained execution, including successful work in partial or linked runs.
Neither scope accepts browser-supplied paths. An empty scope refuses rather than
becoming whole-location work. Each fresh command may repeat ordinary verification;
observing an original command never repeats its effect. Current controls use
`control_integrity`, not the original execution session.

After an ordinary start, inventory windows and domain details additionally carry
an `integrity` context: activity request/session/mode/location identity, result
revision, complete and gap flags, the run `outcome`, `result` and `ended_at`, and
compact outcome items for only the returned row IDs. Items carry result/reason,
recording/disposition and omitted-detail count. At most 256 facts cross a window
and at most one crosses detail; full selected populations remain server-owned.
Terminal reconciliation replaces the live subset, even with zero outcomes; it
clears the gap flag and sets `outcome` to the released session's terminal state
(`completed`, `failed`, `canceled` or `refused`) and `result` to the run's
retained terminal result, in the snapshot's `terminal_result` shape, and
`ended_at` to its terminal record's end in the same strict UTC form; all three
are null exactly while the context is incomplete. The context is the run's own
account, named by its request and session: a dated observation, never current
attestation, whatever the run's outcome. It does not reinterpret the separate
current ledger fields and feeds no selection, admission or count. It lasts as
long as the workflows layer retains the run: until a new integrity start on
the task or task close, not past a later scan, nor onto a view rebuilt from
another ledger instance. A returned row whose current path
differs from the path its result describes gets none of the run's items.
Existing pure inventory responses omit this context.
Standalone controls and both selected and copied-file Verify actions in sync
tasks consume this one ordinary overlay.
Selected subjects use admitted row IDs;
copied scope uses workflow-owned canonical path admission with the frozen
location/mode and binds paths and rows one-to-one on a fresh scan. A
pause or observation gap can span scans. Two distinct admitted rows can
then have results for the same name at different times. Each row keeps
one result path and the original subject count still bounds the run.
A restored frozen selection uses the original row ids. Unknown or conflicting
subjects refuse. All replies retain current request/session/publication fences.
Plan/Verify navigation preserves original Plan identity and retires obsolete
reads. There is no manual-specific readiness command, session kind or result
context. Scans may supersede execution-relative ledger evidence while original
execution and automatic-verification results remain unchanged.

Visibility requires the current released request, a matching complete publication
and its exact revision. Full/root, folder and leaf membership comes from the
server projection; only its missing rows participate, including acknowledged
rows and subjects outside the visible window or current search/facets/collapse.
Warnings refuse before ledger work. Each row uses the existing conditional write,
so a reappeared or removed subject is stale rather than changed.
`InventoryVisibilityResult` has task/request/action identity, `expected_revision`,
`total`, `unresolved_count`,
`check_unanswered` as the rebuilt view leaves it, and
`disposition` of `completed`, `failed`, `ledger-replaced` or `commit-unknown`.
Only completion includes `applied`, `noop`, `stale` and `conflict`. These
sum to total and unresolved is zero. Otherwise all four counts are absent and
`unresolved_count` equals `total`. A definite failure or ledger replacement
after admission means nothing changed. An unconfirmed commit may have changed
all eligible rows. Check the current view before deciding on a fresh action.
The server freezes the original UTC timestamp and retains this bounded aggregate
before rebuilding the view. Original-result delivery settles after the complete
replacement attempt; a failed build preserves prior reads but blocks another
visibility effect until open publishes a whole replacement. Refresh may recover.
Visibility, Refresh and integrity starts share the 48 inventory command entries,
reserved before effects and pruned at exact task Close; task starts (Setup
plan or inventory start, Plan again or a replacement) and execution do not count against
them. No full per-row tuple crosses the wire.
The desktop keeps each original Refresh or visibility recovery handle with its
task across navigation and offers Check outcome when delivery is
uncertain, without resubmitting the mutation. A successful same-task Refresh
hands observation to the fresh session before terminal release and view reload.
The browser accepts result counts only from the observed original command,
guards new actions by current task/request/view identity, and leaves warnings
inert. A failed visibility rebuild blocks another visibility effect until whole
reload confirms the publication; Refresh remains eligible from the retained
prior revision. Capacity refusal gives the fixed guidance to close a task that
used those inventory actions.

Plan and Inventory summaries include a nonnegative `matched_item_count`, bounded
by their complete All population. It follows search/filter independently of
collapse/window; population semantics are owned by PRESENTATION.

`PlanViewSummary` has an exact key set, checked by `validatePlanViewSummary` in
`bridge.js`. Its `insufficient_space` flag comes from the Plan's preflight
refusal codes, including refusals outside the visible window. It remains
independent of any later execution refusal or disk failure.
The view disposition is `opened|current|applied|noop|conflict|in-flight|frozen`;
selection state is `reviewing|committing|committed|save_uncertain`.
The last state preserves the frozen review across a lost reply without
claiming a session or authorizing a second start. `PlanWindowRow` is the exact
source-owned projection row serialized by `commands.py`; all scalar counts and
revisions remain JavaScript-safe. `NodeId` is `node-` plus 32 lowercase hex
digits. `PlanFilter` is one of the exact plan operation/status filter values
validated by the command table. Path sort admits ascending only, and a collapse
node and Boolean state are either both null or both present.

`execution` is exactly `{execution_revision:SafeInt,session_id:null|HexId,
result:null|OperationResultView,mismatch_cleared:null|Boolean,
failed_operation_count:null|SafeInt,
disk_capacity_failure_count:null|SafeInt,has_successful_copied_files:null|Boolean,
gap:null|{minimum_first_missed_seq:
PositiveSafeInt,maximum_first_missed_seq:PositiveSafeInt},trash_location:null|
string,refusal:null|{origin:"preflight"|"commitment"|"ledger-replaced"|"other",
codes:[RefusalCode]}}`.
The summary also carries the nullable record timestamps described above.
Refusal codes are distinct closed values from `core/preflight.py`, bounded by
that finite vocabulary. Only an unrun refused execution has a non-null refusal;
preflight has at least one code, the other origins have none. `ledger-replaced`
is a commitment refused because the ledger is not the one the plan was made
against. The existing retained execution capture preserves this disclosure
before session details are retired. No private paths, diagnostic text or
commitment error cross it.
Before execution every field except revision is null. A live execution
has a session and null terminal result/count/trash fields. Only captured retained
truth fills those terminal fields. Gap extrema describe all observed first-missed
sequences regardless of arrival order. Gap facts may coexist with terminal truth and
are never interpreted as a count or complete lost range.

Every `PlanWindowRow` adds `execution`, which is null for a structural row and
otherwise exactly `{operation:null|CompactOperationResult,
automatic_verification:null|CompactIntegrityResult,evidence:null|
ExecutionEvidence}`. Compact operation result is exactly `{result,reason,
recording,recording_reason,detail_omitted_count}`; compact integrity result is
exactly `{result,reason,recording,record_disposition,detail_omitted_count}`.
Their closed enum and cross-field rules are the corresponding event-v5 rules.
Evidence is null before execution. Live windows expose content only after
a matching copy receipt and coherent same-run attestation commit. The
page uses the window evidence for live Details. Evidence is exactly `{state,
content}`, where state is `recorded-copy|already-verified|unrecorded|superseded|
not-applicable`; content is present only for the first two states and is exactly
`{algorithm:"xxh3_128",digest:32-lowercase-hex,size:Scalar64,
provenance:"copy"|"readback"|"verify",observed_at:UTC timestamp}`.

`get_execution_detail` admits one exact operation already present in the Plan's
immutable operation mapping. `not-retained` is the actionable live result: it
contains null item/evidence fields and means retry after terminal session release;
it does not invent terminal truth. `conflict` reports the current execution
revision with null item/evidence fields. `current` is available only from the
captured review and returns the exact full operation item, exact full automatic
verification item and current evidence independently; a missing item remains
null. All response variants remain inside the existing 8 MiB wall.
Plan window totals, offsets, visible/parent/first-child indexes and anchors
exclude the synthetic projection root. Its direct children have depth zero
and no public parent; an anchor resolving only to the root returns null.

`reveal_plan_move` admits one current informational prior-group node, whose
server-owned peer names the canonical destination. Under the task/view owner it
stages obstructing query removal and ancestor expansion before publishing one
revision. A stale request has no effect and returns a conflict summary with
null node/index. This changes presentation only; selection and effects retain
their ordinary authority. The browser refetches at most 256 rows at the returned
index, guarded by task, view and foreground generations.
Plan window rows carry `move_group:null|{count:positive-SafeInt,destination_display:string}`;
only prior groups carry it, and their `move_peer_id` is the canonical reveal
target. Destination display is a hint of at most 255 UTF-16 units, empty for root;
an omitted ancestor prefix is rendered as `…\\`. It is never path authority.
All row displays and nullable notices are bounded to 300 UTF-16 units without
splitting Unicode characters. Scan notices retain structured side and warning
code, with only their path tail (120 units) and explanation (100 units) shortened.
Exact originals remain in the server projection.
Rows also carry nullable `presentation_kind` and `prior_name` alongside the
unchanged `operation_kind`. Projection supplies the display/filter kind:
`rename` combines RECASE and same-Windows-parent pure MOVE, `move` is
cross-parent MOVE, and `move_update` stays distinct. Other kinds retain their
operation spelling. Structural rows have no presentation kind; prior rows
retain their display kind but have no `prior_name`. Only canonical rename rows
carry the old filename, bounded to 255 UTF-16 units. The admitted kinds form a
closed set: identity pairs except `recase→rename` and `move→move|rename`;
operation and presentation kinds are null together. The Plan filter and count category `rename` replaces `recase`;
`recase` is no longer an admitted Plan filter. Selection and execution continue
using original operation identities and kinds.

`PlanNodeDetail` is exactly `{path,prior_path,move_destination_path,path_origin,source_path,notice}`.
The four path fields are nullable original-spelling root-relative paths, bounded
by the existing 32,767 UTF-16-unit path contract (empty denotes root).
`path_origin` is `source|target|null` and is null exactly when `path` is null.
Canonical operations and prior-location nodes use target paths; scan notices
retain the scanned side. Groups carry only their destination path and notices
without a location carry no path origin. `notice` is nullable complete inert
Unicode text. Scan-warning diagnostics retain their existing 1,024-byte source
bound plus the supported path and fixed label text; refusal diagnostics have no
separate source text ceiling. Exact detail uses the existing complete 8 MiB bridge
response admission and explicitly refuses an oversized response.
The read admits one opaque node id from the current immutable Plan projection,
refuses the synthetic root, and returns null detail on a view-revision conflict.
It performs no filesystem or ledger read and is available during planning.
`source_path` carries a canonical operation's exact source-relative spelling only
when its reviewed `source_expected` observation is present. Target-only,
unsupported-without-source-evidence, synthetic and prior-location nodes carry
null; target-relative paths never stand in for source facts. It uses the same
nullable path admission and display joining as the existing target paths.

`PlanViewSummary` also carries `highlight_revision`,
`highlight_anchor_node_id`, `highlight_focus_node_id`,
`highlight_focus_visible_index`, and `highlighted_count`. A window carries the
matching `highlight_revision`; each row carries a Boolean `highlighted` flag.
Highlight commands never carry operation-id arrays. The task owner resolves a
compact gesture or highlighted range under the expected revisions, and a stale
request has no effect. Highlight state is presentation-only until the explicit
highlighted-selection command applies the resulting operation set through the
ordinary dependency and safety rules.

Selection facts come from the workflow's effective selection. Required bytes use
canonical nonnegative signed-64-bit decimal text; operation counts are SafeInts.
Confirmation is required exactly when `destructive_operation_count` is positive.
The browser does not infer this requirement from visible rows or filters.
`destructive_operation_counts` is exactly `{update,move_update,trash,delete}`,
with a SafeInt for every kind including zero; their sum is the destructive total.
`irreversible_update_count` counts selected UPDATEs without trash backup, and
`irreversible_operation_count` adds selected DELETEs. These separate facts allow
accurate replacement, removal and recoverability wording without changing policy.
Scoped selection commands carry no operation-id array. The task owner checks
both revisions and resolves all selectable operations whose own rows match the
active search/filter query, regardless of window, collapse or sort. A node
gesture intersects that set with the node's subtree. No query change itself
mutates selection, and an empty scope is a no-effect response. Workflow
dependency closure and safety exclusions retain authority over the resulting
complete selection.
Plan view-open consumes the service's revision-bound internal projection and
aggregate summary; it does not transport a per-operation public preview.

The browser publishes local pending feedback before awaiting view, selection,
Execute, or control receipts. That feedback grants no authority. View and
selection responses are adopted only for their exact task and generation;
Execute custody survives navigation once admitted so the exact returned session
is attached without a duplicate start. Controls bind the exact current task and
session identity. A retired planning or prior execution session cannot control a
replacement. Negative review-preflight facts remain immutable review context;
post-admission preflight refusal leaves selection committed and execution unrun.
Execute against an already refused reviewed plan returns the named
`preflight-refused` admission with its bounded preflight disclosure, null
session and reviewing state. It neither commits selection nor starts a worker.
Other admission outcomes carry a null refusal. The browser preserves the
original-command receipt flow and renders fixed actionable text from the
codes. After terminal release the existing Plan reload reads the retained
execution disclosure, including for fast refusals and later navigation.

Execute freezes task id, request id and selection revision before opening the
destructive confirmation dialog. Cancel sends no command; Confirm submits that
same snapshot with acknowledgment. Non-destructive scope submits immediately.
The backend validates request/revision, commits selection and admits execution
within the same command; there is no separate validation/go response. Stale
snapshots receive a no-effect refusal, never refreshed consent. Receipt recovery
retains the exact command and snapshot, fencing selection and Close until the
admission result is known. DESKTOP_UI owns modality and focus behavior.

`probe_recent_pairs` reads at most five remembered pairs, deduplicates at most
ten endpoint resolutions, and returns only exact IDs, raw states and the
instance id of the ledger those IDs were read from. LocationId
is a canonical positive decimal string in the existing signed 64-bit identity
domain. LocationState uses the same closed state vocabulary as LocationChoice.
The result forbids additional fields and duplicate mapping IDs. No choice slot,
continuation, task, session or durable record is created. Its worker uses the
existing resolver directly, separately from the initial Setup read. The browser
coalesces refreshes, rejects replaced-page/list observations and matches the
ledger instance and all three IDs before displaying a status; a reply from
another ledger than the list's leaves its statuses unknown and reads the list
again, once. A five-second
deadline marks the status unknown; it does not cancel native work or authorize
automatic retries. Online does not replace fresh admission when selecting or
starting.

`create_task` publishes a process-live shell with no session, request, plan, or
result. `list_tasks` observes published blank, restored and session-backed tasks within
the current document; an active session is reported as `active`, while a
session with a retained final record stays active in the list until
release acknowledges presentation. A released session lists its terminal state. Blank close uses the exact null-session owner path. A live
session close first requests task-bound cancellation and returns `pending`; the
card remains until terminal release permits a later exact close to return `closed`.
Terminal-session release and task close remain distinct operations. The browser
rejects stale document, navigation, and list generations before adopting task
state.

The task list carries display-only `folder_labels` from the submitted
Setup, in source/target or A/B order for pairs. Single-folder tasks
have one label. Tasks without a Setup have none. Restored tasks require
their labels. Each label is at most 512 Unicode scalars, retaining both
ends around an ellipsis for longer text. This keeps even two labels
per slot within the aggregate response budget. The full display text
remains in `read_setup`. Never use the labels as input to a command.

On a [restored task](INTERFACES.md#reopening-saved-tasks) without a session, `task_kind`
names the original Setup, `prior_session_id` identifies its last attempt
and `restore_state` is `ready`, `interrupted`, `unknown` or `close-only`. The session,
request, plan and execution fields are null, `session_released`, `scan_unread`
and `check_unanswered` are false, and `mismatch_cleared` is null. These
values convey no previous result. Tasks without a saved origin have null
`prior_session_id` and `restore_state`. Individual `close_task` uses
`session_id: null` on sessionless and blank tasks. Bulk Close keeps restored
tasks. A restored id cannot take a blank shell start.

Restored comparison and storage tasks allow only `ready` or
`close-only`. The frozen Setup supplies literal text and, for a
comparison, the submitted `record` value. It has no Edit setup action.

A restored hold or saved pause retains its admitted session and request. It has no
`prior_session_id`. A restored execution keeps its plan request. A
restored integrity session uses `check` without a plan request, even
when its Setup is Sync. A load interrupted by exit uses `opening`
instead. Open anyway calls `open_saved_task` for that exact pair
and refreshes the list. Opening never releases a hold or starts work.

After active update delivery exhausts its automatic recovery budget, the browser
suspends reads for that session. Retry updates asks for the current
snapshot immediately, even if its revision has not changed.
Controls remain unavailable until current recovery delivery is validated. Close
can still request cancellation for that exact retained session, and a pending
Close permits observation recovery so terminal delivery can finish retirement.
Terminal presentation and session-release retries retain their own owners.

Once exact terminal Close begins, the browser fences that task/session pair from
new snapshot reads and replacement work until the close receipt is known. An uncertain
result retains the same fence and only observation of that original Close may recover it;
`task_unavailable` cannot be treated as proof of completion or used to mint a
new intent. A `pending` receipt clears the terminal-retirement fence and resumes
snapshot reads because cancellation has not yet retired the task. A `closed`
receipt removes the task. Backend retirement independently rejects Plan view,
selection, Execute and Plan-again admission after terminal retirement begins.

A Close that names no session fences only a task without one. When a start's receipt or
the task list names the task's first session, the start won: that session's snapshot
reads begin even while the Close is unanswered or its outcome unknown, and a later Close
names the session. The [host](INTERFACES.md#task-lifecycle-ownership) refuses the
earlier one.

The browser retains the existing exact create/start request after uncertain
delivery. New task, Setup and its batch coordinator expose its observation-only
retry closure. Retry queries that original request without another submission;
it cannot substitute newly edited roots/options or silently create a
replacement batch task. Definitive refusals and uncertain outcomes remain
distinct. No effect queue or durable receipt is added.

### Slot lifetime

Resolved typed, Sync or Integrity picker, remembered, applied-preset and Edit setup candidates create
startable slots. An ambiguous picker may instead create a non-startable
continuation. Both share one slot table. The table accepts typed
`LocationCandidate` values only. A slot holds the candidate, purpose, inert
display, fixed monotonic expiry 30 minutes after insertion, and LRU recency.
Lookup is nonconsuming and refreshes recency without extending expiry.
For a resolved literal the host retains the checked volume identity and
volume-relative folder with the candidate. A new drive at the same letter
is a distinct choice even when its display is identical. Fresh admission
compares both facts before accepting the location. A mismatch on start,
replacement or preset save reports `source_choice_changed`,
`target_choice_changed` or `inventory_choice_changed` for the affected
role. The page must require an explicit check or a new choice.
These facts never come from the page and cannot authorize access.
Sweep expired slots before insert/lookup; at most 128 unexpired entries exist
(a count, with no bound on their total bytes),
sized so applied presets, which store two choices each, do not routinely evict
another task's choices. At capacity evict the least recent, breaking ties by
slot id. Storing a resolved choice equal to a live startable slot (same
purpose, candidate and display) returns that slot instead of minting another
and renews it as an insertion: its expiry restarts and it becomes most recent.
That store follows a fresh resolved admission, the evidence a new slot would
carry; the shared id is opaque and grants nothing a second equal slot would
not. Continuations are never shared. Start resolves both live
purpose-matching slots under one lock before updating either recency.
Fabricated, expired, evicted and wrong-purpose ids share `slot_unavailable`,
except that `start_plan`, when exactly one of its two choices is unavailable
and no equal start replays, names it as `source_choice_unavailable` or
`target_choice_unavailable`; Setup then unchecks that folder and asks for it
again. `start_inventory`'s one choice keeps `slot_unavailable`.
A remembered candidate carries the instance id of the ledger its location id was
read from. Every admission of it, when the folder is chosen, a continuation
resolved, a recent pair probed, a preset saved or a session started, compares it
with the ledger the id was just looked up in, on the same connection, and
another ledger's is the same `slot_unavailable` (or its named one). So an old id
admitted after a restore, whoever made it, never reaches the folder that has its
number in the new ledger, whatever still holds it. A restore made in this window
during a start, between its admission and its submit, refuses that start
([Fixed errors](#fixed-errors)). One made by another process refuses it too:
the request keeps the instance to its last folder lookup, and the run compares
it once more under its ledger claim, ending failed before it scans
([DATABASE](DATABASE.md#ledger-instance-and-ids)). A slot keeps the candidate
with its instance, so none is dropped by a restore. A literal path carries none
and is unaffected. The browser cannot promote display to path authority.
Workflow admission reprobes candidates at a real start; the slot does not
preserve mount authority.

### Path actions

`shell_action` accepts only the following `ShellRow` shapes under the
complete request bound.

- `{view,task_id:TaskId,request_id:HexId,expected_revision:SafeInt,node_id:NodeId}`
  for plan, inventory, comparison or storage. The registry checks the
  current publication and visible row. File indexes expire on leaving
  their Storage folder.
- `{key:HexId}` identifies a listed row by its `shell_id`. For recent
  pairs use `{source:HexId,target:HexId}` from the member rows. Queued
  pairs use their two purpose-bound choice ids in the same fields.
  The host keeps at most 2,048 flat row references, enough for two full
  database file listings. Evicted rows need a fresh listing. A retained
  reference names the recorded paths even after a subsequent listing,
  prune or drive change. It grants no Setup or mutation authority.

With `action:"list"` and null side, return zero to three distinct sides
from item, source, target, previous, new, a and b. This reads only memory.
For one such side `check` answers present, parent (missing item with an
available parent), missing, unknown, offline or changed. The menu opens
before these checks. Copy needs no check. Each of `copy`, `explore`,
`parent` and `properties` returns done or failed, or changed, unknown,
missing or offline if the requested handoff is unavailable. Recheck the
row and local path before a Windows handoff. These actions never mutate
application state and have no command receipt. Do not repeat a lost reply.

### Browse values

The Browse picker returns null on cancel or nonempty Unicode text up to
32,767 UTF-16 units without NUL. It creates no slot, continuation or root
authority. The next operation must admit its own inputs.

For [comparison](INTERFACES.md#folder-comparison), `start_comparison`
takes a command id, task id, session id, literal paths `a` and `b`
under the path bound above and a required boolean `record`. The switch
participates in receipt identity. A null session starts the existing shell.
A released session or a ready restored task's `prior_session_id`
names the Browse scan being replaced. The observed
start receipt names a new task only in the replacement case. Never
repeat the start after transport failure. `comparison_blocker` takes the
task and session ids and returns one local task id or null.

For [Storage](INTERFACES.md#storage-scans), `start_storage` has the same
identity, replacement, response and blocker rules. Its only other field
is the bounded literal `path`. Both task and session kind are `storage`.
`open_storage_view` takes a task id. `update_storage_view` takes task id,
expected revision, nullable `focus_node_id` (null for root), `sort_column`
(filename, size, modified or contents) and `sort_direction` (ascending or
descending). A stale gesture only returns the current summary. It carries
revision, sort, breadcrumbs, visible row count, sizes and counts,
volume flag, drive counters, unread, changed and limited flags.
In the summary, rows and chart, `size` is estimated allocation by name
and `logical` is the logical byte count. Both use signed-64 nonnegative
decimal strings, nullable for unavailable measurements. Chart blocks
always carry both. Only a drive root may report `scanned`, the [corrected
estimate](WORKFLOWS.md#disk-usage) bounded by `size`. It may be unknown
even when `used` and `capacity` are available, or known without them.
The summary's `link_error` is null unless the focused drive root has no
`scanned` estimate because tracking stopped. Then it carries the scanner's
`missing-id` or `id-limit`. It does not appear in `chart_root`.
Used and capacity are null together outside a measured drive root. Capacity
uses the volume overview's unsigned counter bound and covers used bytes. The
summary's `listing_error` is null on success, otherwise `unavailable`,
`unsupported-name`, `incomplete`, `timeout` or `busy`. A failed listing
sets neither changed nor limited. An update with the same focus and sort
retries a failed listing under the usual revision check. The summary
also carries the chart and trash shortcut described below.
`get_storage_window` uses the Inventory window request and requires the
current revision. Its flat rows identify a folder, skipped folder, file or
omitted group, with sizes, nullable modified time, counts and owned,
cloud and unread flags. A `skipped` row has unknown size and cannot be
opened. Only non-skipped snapshot folders can be navigation targets.

In the Storage summary, `trash_node_id` identifies a direct, non-skipped
`.synctrash` folder at the scan root, otherwise null. Each block of `chart` carries `node_id`, `parent_id`,
`name`, zero-based `depth`, `offset`, `size`, `logical` and Boolean `unread`.
The chart root is the null parent. A neutral remainder has null id and name.
When `chart_root` is null the open folder supplies the scale. Otherwise
`chart_root` contains exactly `size,logical,unread,volume,scanned,used,capacity`
for the parent or grandparent. The same byte and drive rules apply.
The open block's depth selects the last one or two breadcrumbs. They must
match the branch from that ancestor to the open folder, including the
open folder's totals. A drive ancestor must start at the scan root.
Offsets from the top of the whole chart and positive sizes are decimal
byte strings. The browser checks unique ids, parentage, depth and exact
partitions using integer bytes before converting to screen coordinates.
The summary's `siblings` list can be nonempty only when the open folder
is below the scan root and supplies the scale. Each link has a unique
`node_id` outside the chart and breadcrumb ids, a folder `name`,
Boolean `unread` and positive `size` in the same byte format. The browser accepts at most
one window (256) of chart blocks and links combined. The server owns
[density and ordering](PRESENTATION.md#storage-icicle). Chart clicks and
the shortcut use the same folder gesture as the table.

`open_comparison_view` takes the task id. `update_comparison_view` uses
the tree gesture and expected revision with a nullable folder node id
(`focus_node_id`), the comparison's six sort columns and status filters.
A stale update returns the current summary without applying the gesture.
The summary names the revision, path crumbs, matching view settings,
total, difference count, unread, recorded and advisory flags and timestamp tolerance.
`get_comparison_window` uses the Inventory window request including its
nullable anchor. `get_comparison_detail` takes the task id, expected
revision and node id. Both require the current revision. Size and
timestamp values use decimal strings or null. Details can return
both relative spellings. Each side's `evidence` is null or a file
checksum status (`current`, `adopted`, `missing`, `stale`). A non-null
`checksums` verdict (`agree` or `differ`) requires two current observations
with valid stored expectations, including adopted ones.
The [view](PRESENTATION.md#views-windows-and-selection)
exposes no selection.

`review_adoption` takes task and comparison request ids, a fresh browser
`review_id` (HexId) and a required `node_id` (null for the entire tree or a
folder id). It returns a separate one-use token, scoped paths `a` and `b`,
counts `a_to_b`, `b_to_a` and `disagreements`, and `empty_reason`. The reason
is null if either direction has eligible files. Otherwise it is one of
`no-match`, `stale`, `missing`, `present`, `unusable` or `mixed` as defined
by the [review](WORKFLOWS.md#checksum-adoption).

`dismiss_adoption` takes just the task, request and review ids. It returns
`{dismissed:bool}`, true only if the matching review was still held. The
browser can request cleanup before receiving a token or after an unusable
reply. If the page left before admission, a late reply can request cleanup
again. If cleanup cannot reach the host, or it precedes admission and the
reply never arrives, the next successful preview or retirement of the
comparison still releases the selection.

`commit_adoption` takes the task and request ids, the
one-use token and direction (`a-to-b` or `b-to-a`). It returns actual
`adopted` and `skipped` counts summing to the chosen review count, or
both zero for `refused` of `ledger-changed` or `write-failed` (otherwise null).
`recording` reports History separately. If ledger maintenance prevents
review or commit from starting, either returns only `{refused:"maintenance"}`.
All three use feedback only with no command id, revision or automatic retry.
An unconfirmed write has unknown outcome.

`read_volumes` accepts no path or letter. Volume and picker commands forbid a command id
and revision. A refresh lists current letters and starts independent
[metadata reads](INTERFACES.md#volume-overview). With `refresh:false` the
page observes the current list, initially empty. The response never waits
for a drive. The browser validates all rows before publishing any.

Each `VolumeRow` has `shell_id:HexId`, a unique `letter` (one uppercase A–Z) and `state`.
`reading`, `late` and `unknown` carry only those three fields. States
`ready`, `no-disc` and `not-ready` also carry exactly these fields.

- `label` and `filesystem` are each null or nonempty Unicode without NUL,
  up to 260 UTF-16 units.
- `medium` is null, `removable`, `network`, `optical`, `RAM disk`, `SSD` or
  `HDD`. `connection` is null, `USB`, `SAS`, `SATA`, `virtual` or `NVMe`.
- `free` and `total` are both null or, only for `ready`, canonical unsigned
  64-bit decimal strings in bytes. Total is positive and free cannot exceed it.

### Setup and location values

`SetupOptions` has exactly `filters`, `deletion_policy`, `trash_on_update`,
`preservation`, `propagate_source_casing`, and `verify_after_execute`.
History retention stays in the settings file and is absent from Setup
patches, Setup options and presets.
Preservation has exactly `preserve_ads`, `preserve_created`, and `preserve_acl`.
All switches are booleans, ADS must be false, and deletion is trash or additive.
Filters contain at most 64 strings, each at most 1,024 UTF-8 bytes and together
at most 16,384 bytes before normalization. Existing backend `FilterSet` grammar
and canonicalization apply; the browser never normalizes or deduplicates them.
Defaults prepopulate the form, and `prepare_setup` freezes one complete value
per gesture without writing global settings.

`read_setup_defaults` takes `{}` and returns complete canonical `SetupOptions`.
`commit_setup_defaults` takes exactly `{patch}`; its nonempty partial patch allows
only `filters`, `deletion_policy`, `trash_on_update`, `preserve_created`,
`preserve_acl`, `propagate_source_casing`, and `verify_after_execute`. Each supplied
value follows the existing Setup bounds and scalar rules. ADS is unavailable and
cannot be patched. Only supplied dirty fields change; native persistence merges
partial preservation switches under its write mutex. Both commands forbid
command id and revision. Reads use local-five-second/same-payload-once policy;
saves use feedback-only/no-retry policy and asynchronous small work. An uncertain
save is reconciled through a current defaults read, never an automatic replay.
The read does not certify the original save outcome. Defaults changes do not
rewrite existing drafts, queued pairs, frozen Setup or Plan-again values.

`NotificationSettings` is exactly `{enabled:boolean,kinds:NotificationKind[],issue:null|"registration"|"selection"|"save"}`.
Choices are a unique subset of the eight desktop session kinds plus
`sync-verify-started`, including the empty set. The extra choice is a
notification event only. Both commands forbid command ID and revision.
A save changes either registration or choices. Neither command accepts a Windows identity,
path or notification text. Registration trouble means the switch is unknown.
Selection trouble shows defaults pending explicit repair. A failed save
with readable state shows the current choices. A missing reply requires
a fresh read before another explicit save.

`LocationCandidate` is exactly `{kind:"literal_path",path,selected_mount}` or
`{kind:"remembered_location",location_id,ledger_instance,selected_mount}`, its
`ledger_instance` the 32 lowercase hexadecimal digits that came with the recent
location. A mount is null or
an explicit current choice; location ids use Scalar64 encoding. `LocationChoice`
has exactly `purpose`, `state`, `choice_id`, `continuation_id`, `display`, `location_id`,
`candidates`, and `detail`. Only `resolved` supplies a slot id. Other states are
`invalid_path`, `missing`, `not_directory`, `reparse`, `placeholder`, `remote`,
`unsupported_volume`, `offline`, `ambiguous`, `unavailable`, and `changed`.
Displays and detail are nullable inert strings, candidates are inert mount
strings, and location id is nullable. Admission and reading recents create no
task, session, receipt, mapping, run or recent activity.

An ambiguous picker supplies only a nullable `continuation_id`, never a
startable `choice_id`. The continuation retains first-admission identity and
the ordered displayed mounts; the browser submits an index after an explicit
choice. Native code resolves that index, re-admits outside the slot lock, and
compares volume identity, relative root, location identity and the exact current
mount tuple before returning a resolved choice. A continuation cannot be used
for Start. Replacement identity or changed mounts require fresh resolution;
display text and the initial picker gesture cannot substitute for clone choice.
The immutable continuation projection and prospective response together must
fit the existing 8 MiB direct-response bound before insertion or eviction. The same
128-slot population and fixed expiry apply; long paths never need to return as
an oversized follow-up request.

`SetupSnapshot` has exactly `setup_state` (default or frozen), `task_kind`,
`source`, `target`, `root`, `options`, `plan_again` and `can_edit`, plus
the frozen boolean `record` only for `comparison`. A comparison puts A
and B in source and target and has no Sync options. A root is null or
`{display}`, text only: a started task's folders carry no ledger id. Task kind is null, sync-plan, comparison, storage or inventory, and options
are null or `SetupOptions`. Inventory and Storage have only a root and no sync options.
`can_edit` is the desktop's own answer to whether `edit_setup` opens this task's
Setup, false for a default; the page may only withhold it further. It means only
that a draft may open, not that the task may be replaced, and it can stay true
briefly while an execution start is in transition.
`plan_again` is null or fresh read-only source/target states and candidate
mounts (`source_state`, `source_candidates`, `target_state`,
`target_candidates`). It is separate from the frozen inputs and grants no
authority. States are resolved, offline, ambiguous, missing, unavailable, or
changed. Frozen inputs alone do not establish a plan artifact: desktop readback
returns nonnull `plan_again` only after retrieving that artifact, including when
its reviewed locations are currently unavailable. `read_setup` with null task
returns defaults and recent sources,
targets and pairs; a task id returns one exact snapshot and null recents.
`RecentLocations` has exactly `sources`, `targets`, and `pairs` arrays, each
with at most five entries. Each recent location has exactly `location_id`,
`ledger_instance`, `display`, `shell_id:HexId` and `last_used_at`. Each pair has exactly
`mapping_id`, `source`, `target`, `last_used_at`. Timestamps use UTC encoding;
no persisted drive hint crosses the bridge as a current mount.

`edit_setup` (M2-B9a) reads a started task's Setup for a draft. It changes nothing: it takes no
custody, admits no session and leaves the task, its sessions and its review
alone. The host keeps each folder as volume identity and relative path from the
task's start and finds it again as `apply_preset` does, with the same slots,
states and lack of continuations. If the folder cannot be found, `display`
keeps the name shown in frozen Setup. The command requires an open task with
a started Setup and either an ended session or a ready or interrupted
restored task. Otherwise it is refused as
`task_unavailable`. Like `apply_preset` it is not replayed and has no deadline, since it
looks through the mounts and admits folders natively. It is a separate command because
`read_setup` is a plain read that repeats an identical payload once.
For a restored task the snapshot is frozen, its display uses the volume serial
and relative path, and `plan_again` is null. Ready and interrupted tasks
can open an edit draft. Plan again, Full scan and interrupted Retry use
`replace_task` with the listed `prior_session_id` as `session_id`, as does
starting the draft. Only the draft sends a non-null `setup`.

Plan/inventory start atomically attaches the first session to the exact blank
task. Refusal leaves that shell available; it does not create a replacement.
Equal replay precedes volatile choice or native access. The `plan_again` command requires the
old artifact, and freshly resolves the task's own admitted folder identities under its started options. Optional
mounts must match their current candidates; they cannot replace roots, options,
selection or authorization. A changed mount choice uses a new command id.
Success creates a separate task with frozen options and default selection.
Async responses remain identity-only; task enumeration never embeds Setup.

`replace_task` (M2-B9b) starts a new task in place of a finished one and closes
that one. [INTERFACES](INTERFACES.md#replacing-a-task) owns which tasks can be
replaced, what is closed or kept, and the order of effects;
[DESKTOP_UI](DESKTOP_UI.md#starting-a-task-again) owns the actions that send it and
the page's texts for its refusals.
`setup` null starts the task's own Setup again, its folders found afresh by volume
identity and relative path. The other two shapes are an edited draft of a Sync or
an Inventory task, with the slots `start_plan` and `start_inventory` take, and
must match the task's kind, which never changes. `session_id` identifies the latest
session or the restored task's prior session. Any other id refuses. The whole payload is validated
before a slot or a task is looked up, and equal replay precedes both, so the new
task's start is still answered after the old task and the slots are gone.

A plan whose selection the user changed and has not committed is lost with its
task. Then, unless `accept_loss` is true, the answer is `confirmation-required`
in the shape `start_execution` uses, with the selection's revision, and nothing
has changed; the page asks and sends a new command. A success is followed by a task list
read, which alone says whether the old task closed. A delayed or lost reply is
observed by its command id, or answered by a listed task that names the old one as
its predecessor; the page never sends the command again. Refusals are the ordinary
codes: `task_unavailable` for a task that cannot be replaced or a setup of the
other kind, `planning_refused` for a folder not found, a pair not allowed
or Setup options beyond the filter limits,
`task_capacity`, the slot codes, and the admission refusals of any start. Each
leaves the old task as it was.

`start_plan` and `prepare_setup` also report `planning_refused` for
over-limit filters. A canceled or failed planning session has no plan
to open or execute. Both requests report `task_unavailable`.

`TaskPredecessor` is exactly `{task_id:TaskId,run_token:null|HexId,kept:null|"audit-degraded"|"close-failed"}`:
the task this one replaced, never itself. `run_token` names a History run and
says nothing about whether History still holds it. `kept` is nonnull only while
the replaced task is still listed.
Per-task direct readback keeps valid long inputs out of small completion and
aggregate task-list limits.

### Preset values

Presets (M2-B13a, [DATABASE](DATABASE.md#presets-store)) are named by
`PresetName`, a string of at most 256 UTF-16 units that encodes as UTF-8 at
ingress; the store admits 1 to 64 characters and answers any other name with
the `name-invalid` refusal. Names match ignoring case. `PresetsState` is
`ready`, `damaged` or `newer-version`; only `ready` lists presets.
`PresetSummary` is `{name,kind:"sync"|"inventory",source,target,root,source_serial,target_serial,root_serial,flags,folders_key}`.
Only the `read_presets` listing adds `shell_id:HexId` to each summary.
Each location has a saved volume-relative path (`""` for a volume root) and
saved serial (1–260 UTF-16 units), both null for absent roles.
`PresetAvailability` is exactly `{name,folders_key,source_state,target_state,root_state,source_label,target_label,root_label}`.
Each present role has a `LocationState` and each absent role a null state.
Only a uniquely identified volume can supply a label, including when
its folder is missing or unavailable. Absent, empty and
overlong labels are null. The 64 UTF-16 unit label limit keeps even 32 pairs
of ASCII-escaped labels within the small completion. Serials and labels
are display text only. Neither supplies a mount or authorizes a folder.
The summary and availability result share an opaque `folders_key` of 64
lowercase hexadecimal digits over the ordered volume identities and
relative paths. It permits comparison across renames and distinguishes
equal paths on different volumes. It grants no authority. `flags` is null for
an inventory preset; a sync preset's is `PresetFlags`, exactly
`{deletion_policy,trash_on_update,preserve_created,preserve_acl,propagate_source_casing,verify_after_execute,filter_count}`:
the switches `apply_preset` would put in Setup under `SetupOptions`' names,
preservation flattened and ADS omitted, and `filter_count`, an integer from 0
to 64 that counts the filters `apply_preset` would put in Setup, without their text. `PresetChange` is
exactly `{disposition:"saved"|"renamed"|"deleted"|"reordered"|"set-aside"|"refused",reason,
name,set_aside}`; `set_aside` is the file name a recovery gave the damaged file.
`PresetRefusal` is `damaged`, `newer-version`, `limit`, `name-invalid`,
`name-taken`, `not-found`, `not-damaged`, `order-changed`, `location-unavailable`,
`locations-overlap`, `options-invalid` or `placement`.

`reorder_presets` takes the 2 to 32 names of one kind in their current
order. Both indices must be distinct, zero-based and within that list.
`to_index` is the final index. The store requires an exact case-sensitive
match or refuses with `order-changed`. Success returns `reordered` with
`reason`, `name` and `set_aside` all null.

`save_preset` resolves its live folder slots before anything else; fabricated,
expired, evicted and wrong-purpose ids fail as `slot_unavailable` and nothing is
admitted or written. The runtime then admits the slot candidates afresh and
compares each checked literal's volume identity and relative path as at
[start](#slot-lifetime). A changed folder refuses the write.
`apply_preset` finds each
saved volume by identity and admits the folder afresh as the picker does; each
resulting `LocationChoice` has a slot (a live equal one is reused, as for any
store) only when that fresh admission is
`resolved` on the saved volume, never a continuation, so an offline or doubly
mounted volume, another volume at the old letter, or a volume swapped in
meanwhile offers no slot. Volume identity is the serial and file system, as for
Recent pairs, so a same-serial clone standing in for an offline original
resolves. The slot's candidate is the picker's, with no mount choice, so a clone
mounted before Start makes it ambiguous as a picked folder's would. A preset is
no authority: a start still reprobes its slots. A summary's flags and an
apply's `options` come from one projection of the saved options. The read
carries no filter text, which reaches Setup only through `apply_preset`, so
32 presets with the longest names, paths, serials and flags stay within the direct
response limit. The probe and change results stay within the small
completion limit.
None of these commands is replayed; an uncertain change is reconciled by
`read_presets`. The packaged wrapper builds each payload itself
(`readPresets`, `probePresets`, `applyPreset`, `saveSyncPreset`,
`saveInventoryPreset`, `renamePreset`, `deletePreset`, `reorderPresets`, `recoverPresets`) and
admits only an exact reply: presets listed only under `ready`, at most 32, each
name once and each kind with exactly its own locations and flags; applied choices
with a slot only when `resolved` and never a continuation; only saves and renames
return the requested name. A refusal gives its reason. A change whose outcome is uncertain
rejects without replay or observation; its caller reads the presets again.

### History values

The History reads (M2-B6) expose the existing readers
([HISTORY](HISTORY.md#bounded-readback)) read-only; none writes or replays.
`save_history_note`, at the end of this section, is the only History command
here that writes.
`ActivityKind` is one of `HISTORY_ACTIVITY_KINDS` (`sync`, `comparison`, `adoption`, `inventory`,
`baseline`, `verify`, `rebaseline`, `purge`, `forget`, `restore`, `reset`, `prune`).
The activity filter accepts null for all, one kind, or an array of 2–12
unique kinds. A run must match any one selected kind before paging.
[Comparison runs](HISTORY.md#recorded-comparisons) require both folder
contexts and have no location subject.
Adoption uses the comparison subject with direction as its id and
the scoped donor and recipient paths as source and target.
`HistoryCursor` is the reader's opaque
`next_cursor`: at ingress a positive row id of at most 16 digits, `@`, and a
UTC time `YYYY-MM-DDTHH:MM:SS[.ffffff]` ending in `Z` or `+00:00`; one the
reader cannot place answers `cursor-invalid`. `since` and `until` (M2-B6 O2b)
bound the run list to runs started at or after `since` and before `until`;
each `HistoryInstant` is a UTC instant exactly as `Date.toISOString()` writes
it, `YYYY-MM-DDTHH:MM:SS.sssZ`, that parses back to itself: a day the calendar
lacks, year 0, `24:00` or a leap second is `invalid_payload`, as is a `since`
not earlier than `until`. The page sends local midnights
([DESKTOP_UI](DESKTOP_UI.md#history-page)); the CLI's `--since` does not
pass through here. A cursor is a position only: the page never carries one
across a changed kind or range, and starts again without one. A run token is
a `HexId`, the form every producer writes (a sync run's id, an inventory or
integrity request id). Ingress requires exact keys, and an item page's
`through_order` is null exactly on a traversal's first page (whose
`after_order` is 0) and otherwise at least `after_order`;
`removed_item_count` is null exactly with it. Page sizes are
adapter constants, never browser input: 25 runs, whose largest summaries
stay under 5.4 MB, and 32 items, which fit the direct response limit while
each item holds no more than its path and one other maximal path. Known
limit: the event contract allows an item up to eight detail path leaves, so a
page of such items can exceed the response limit; it is refused as
`response_too_large`, never truncated, and with a fixed page size the
traversal cannot pass that page.

The run summary includes `held_item_count`, `removed_item_count`,
`prune_stage` and `pruned_at` ([History](HISTORY.md#pruning)). The two
counts sum to `item_count`. The audit verdict is independent of pruning.
`HistoryRunSummary` is the runtime's run summary view with
`history_holds:"whole"|"prefix"|"unfinished"`, the run-scope rule's
whole-run test ([COMMANDLINE](COMMANDLINE.md#run-scoped-verify)); an unfinished run is
never called interrupted. Its `subject_location` is null unless the subject is
a location, otherwise exactly `{state,location_id,text,reason}`: `resolved`
with `text`, where the location was last mounted (worded as such, not as
where it is now), only for a run of the current ledger; `recorded` with
`text` and a null `location_id` and `reason`, for a subject that is not a
ledger id but a volume key and root-relative path (a run started from a
folder path records one): the path and volume serial it names, under the
32,767-unit path bound, decoded by the runtime beside that subject's encoder
from the subject alone, whatever the membership, and worded as the place the
run recorded, never as where a folder is now nor as a ledger location;
`recorded` also, with the subject's decimal `location_id` and `text` equal to
`source_context`, for every `purge` and `forget` run that recorded a path,
whatever the membership;
`forgotten` with a null `reason` and the subject's decimal `location_id`, only
for another kind's run of the current ledger whose location a forget of the current
ledger's lineage removed, with `text` the path that forget recorded under the
path bound, or null (the page shows `Forgotten (was <text>)`, or the id); or
`unavailable` with `reason` `no-id` (a subject that is neither a ledger id nor
a decodable volume key and path; `location_id` null), `ledger-unavailable`,
`earlier-ledger`, `not-in-ledger`, `location-unreadable` (its ledger row does
not decode) or `no-path`, each with the subject's decimal `location_id`.
`subject_id`, `location_id` and `text` are display only and grant no authority
([HISTORY](HISTORY.md#incomplete-runs)): the page never passes them to
`admit_location` or any other command, and a location id is not stable across
a ledger restore. A `restore` run's subject is no location: `subject_kind` is
`database`, `subject_id` is `ledger`, `history` or `ledger@` and the UTC time
its backup was cut, `source_context` is the backup file and `target_context`
the kept file or null ([HISTORY](HISTORY.md#incomplete-runs)); the wrapper
refuses any other shape. A `reset` run also has subject kind `database`.
Its subject id is the role alone, its source is the kept file and its target
is null. A prune has subject `database`, id `history` and no target.
Its source says how many details without a change and how many remaining
details it removed. It omits empty stages. The CLI prints the same sentence.
Its completed record has both file counts in `phases`. It uses no ledger.
Only prune, restore and reset runs can have `unrecorded` ledger membership.
For a purge, forget, restore or reset with no recorded end, `unfinished` is
`{outcome,text}`. The outcome is `restored` for Restore, `reset` for Reset and
`unknown` for Forget and Purge. The page shows the workflow's sentence as
supplied (at most 1,024 characters). Every other run has null `unfinished`.
`earlier_related_run` and `later_related_run` are null on lists.
On a single run each is null or the HexId of the neighboring
[related desktop run](HISTORY.md#related-desktop-runs) in recording order.
The wrapper rejects self-links and identical non-null neighbors. The
task identity used for the lookup stays in the host.

`note` is the run's [note](HISTORY.md#notes) or null. The wrapper accepts 1 to
256 characters of valid Unicode without a control character, and does not check
for edge spaces, because JavaScript's `trim()` and Python's `strip()` differ.
A sync run's `source_context` and `target_context` are
recorded path text, no more: Open in Setup (M2-B6 O3) re-enters them in a new
task's Setup as typed text, so they reach `admit_location` only as the
`literal_path` candidate any typed path sends, under the same admission, and
never as a choice, slot or id. `HistoryItemPage` is exactly
`{run_token,through_order,removed_item_count,next_after_order,has_more,items:[{item_order,event_seq,item,shell_id:HexId}]}`
with dense positions among held items. A History never made lists no
runs and knows no run; a missing one beside files that may hold its records is
unreadable (`admission-refused`).
`unknown-run` names a token History does not hold on a first page; a held
`through_order` History no longer reaches, a held `removed_item_count` that a
prune or restore changed ([History](HISTORY.md#pruning)), or a run gone under a traversal,
answers `run-changed`, a terminal state the page ends its traversal on.
`HistoryUnreadable` says what to do next and carries no diagnostic text or
path: `busy` (another reader, writer or maintenance holds the database; wait
and retry), `damaged` (keep the files for inspection), `admission-refused`
(a schema refusal that migration, restore or reset answers, or a missing
History beside files that may hold its records) or
`unavailable` (the files could not be read, including any other admission
refusal such as a file another process holds locked; check access, then
Refresh). Any other failure is `internal_error`. An
unreadable ledger leaves the list readable with membership `unknown`. A run
list or summary can take seconds on a large History
([PERFORMANCE](PERFORMANCE.md)), and every History read waits behind the
others on the runtime's one History reader, so all three reads have a delayed
notice and no deadline or automatic retry.
The packaged wrapper builds each payload itself (`listHistoryRuns`,
`readHistoryRun`, `readHistoryItems`) and admits only an exact reply: a cursor
only after a full page, each run once, of the kind asked and started inside
the range asked (a stored time's microseconds truncate to the bound's
milliseconds, which cannot move it across a millisecond bound), coherent
completion and `history_holds`, a location matching the subject's id and the
run's membership, a purge's or forget's recorded path, a verdict exactly where
one belongs, and items continuing exactly from the place
asked, inside the watermark, more only after a full page.

`save_history_note` (M2-B11) saves one run's [note](HISTORY.md#notes), or removes
it with null or blank text. Ingress takes the run token as the reads do and
bounds `expected_note` and `note` each to 1,024 UTF-16 units of valid Unicode;
more is `invalid_payload`. That bound is wider than a note so that the text rule
stays the store's: it trims, then answers `note-invalid` for text over 256
characters or with a control character. `expected_note` is the note the editor loaded,
exactly as a reply gave it, and null for none. `saved` and `changed` carry the
stored note, null for none; every other answer has a null `note`. `unknown-run`
also covers a missing History and a run in its first second. `reason` is null
unless the state is `refused`. `direction` is what lets History record again
(`desktop_history` in `database_guidance.py`), of 1 to 1,024 UTF-16 units, for
`history-in-use` and `history-unavailable`, else null. Any other failure is
`internal_error`: the save is unconfirmed. Sending it again is safe, since a note
already stored answers `saved`, but only the user does; the wrapper
(`saveHistoryNote`) never replays it. A save can wait about 5.5 s for another
program's lock on History before it is refused. As a direct call it waits on its
own native thread, holding one of the 144 exchanges, and the page's editor sends
one save at a time. Close lets an admitted save finish before the service
closes; a later one is `bridge_unavailable`.

### Data page values

The Locations and Database commands (M2-B3a, M2-B3b) expose the ledger's location read
model, the two databases' files and maintenance, and the purge and forget that [DATABASE](DATABASE.md#forget) owns; both pages are in
[DESKTOP_UI](DESKTOP_UI.md#locations-and-database). Ingress requires exact keys; a
`LocationId` here is a canonical positive decimal string no greater than the
largest safe integer, and a commit's token is a `HexId`, the form every review
writes. An id only says which location to read or review. The token is what a
commit acts on: it covers the ledger instance, the location and the rows
reviewed, and is checked inside the delete's transaction, so a token from a
replaced ledger, another location, the other action or an older state deletes
nothing and answers `changed`.

M2-B3c uses five direct calls. `PruneDays` is exactly
`{all_details_days,changes_days}`. Both are whole days from 1 to 18,250.
The second must be at least the first. A save sends exactly one changed
field. The settings owner merges it and returns both saved values.
A conflict is exactly `{state:"conflict",days:PruneDays}` with the values
in effect. Reads and saves can also return a `PruneRefusal` with reason
`settings-unavailable`. Review requires the saved pair.
Commit uses the saved settings again. The workflow token binds both
cutoffs and the selected receipts ([HISTORY](HISTORY.md#pruning)).

`PruneStatus` is exactly `{auto_prune,running,last,stopped}`. The first two
are booleans. While running, both remaining fields are null. Otherwise
`last` is null or `{day,items}` with a local date and a nonnegative safe
integer, and `stopped` is null, `"write-failed"` or a `PruneRefusal`. A save can only turn
the switch off. Unreadable marks leave `last` null. Only a commit with
`enable` adds the booleans `enabled` and `settings_failed` to its result.
A settings failure leaves the counts intact and `enabled` false.
With no removals this commit skips compaction.

`PruneReview` is exactly
`{stage_one,stage_two,all_details_before,changes_before,reclaimable_bytes,token}`.
The cutoffs are exclusive local dates (`YYYY-MM-DD`). The token is a `HexId`.
Each stage is exactly `{items,runs}`. All counts and bytes are nonnegative safe
integers. A review with no runs can still offer compaction.

`PruneResult` is exactly
`{state,stage_one,stage_two,compacted,compact_failed,history,direction}`.
The state is `done` or `stopped`. Both flags are booleans. The counts cover
committed batches only. History is `recorded`, `partial` or `not-recorded`.
It is null without removals or if recording itself was interrupted.
Only partial or missing recordings with a known failure carry a direction.
`PruneRefusal` is exactly `{state:"refused",reason,direction}`. Reasons are
`changed`, `history-in-use`, `preparation`, `damaged-run`,
`history-unavailable` and `settings-unavailable`. Only the last two
carry guidance. Directions are null or at most 1,024 UTF-16 units.
Never replay a lost commit.

`list_locations` pages by id after the cursor, 32 at most (an adapter constant,
never browser input): each text can be a maximal path, and 32 stay under 6.4 MB.
The request carries `ledger_instance` exactly when `after` is non-null.
A first page reads the instance before looking up locations. Each cursor and
count request carries the instance of the page that supplied the id. All
three reads check it after lookup, even for an empty page or a missing id.
On mismatch, `replaced` carries null reason and null page or counts.
Discard the list and start again with a null cursor.
`query` is optional and uses the same UTF-8 bound as review search within
the complete request wall. The workflow filters before paging by literal
case-insensitive substring (Unicode case folding). The recorded path includes
the mount when available. Volume identity includes the label when available,
one separating space and the serial, or just the serial. A leading `path:`,
`volume:` or `vol:` restricts the field, ignoring whitespace after the colon.
An omitted or empty search term matches all. A changed query starts with a
null cursor. `next_after` is the last id of a page that has more matches, otherwise null. A
`LedgerLocation` is exactly `{location_id,text,volume_label,volume_serial,last_recorded_at,shell_id:HexId}`,
`text` and the volume fields display only. `LocationCounts` is exactly
`{rows,verified,unverified,modified,mismatched,missing,acknowledged,mappings}`;
the four verification states add up to `rows`. `PurgeReview` is exactly
`{text,rows,correspondence_pairs,paired_warning,history_problem,token}` and
`ForgetReview` `{text,rows,mappings,removed_mappings,correspondence_pairs,run_rows,history_problem,token}`,
both warnings null or text. `gone` says the ledger holds no such location.
`LedgerUnreadable` has `HistoryUnreadable`'s four codes, about the ledger.
On the Data page, SQLite damage found while reading locations, counts
or a deletion review after admission also gives `damaged`. An access
failure still gives `unavailable`.

`LocationCommit` is exactly `{state,refusal,task_ids,other_tasks,result}`.
`done` carries
`result:{rows,history:"recorded"|"partial"|"not-recorded",history_direction}`,
`history_direction` null exactly when `recorded`, otherwise what to do about
the History problem met, at most 1,024 characters, worded for the window
([INTERFACES](INTERFACES.md#database-guidance)) and shown as it is.
`refused` deleted nothing and carries `refusal`: `unknown-location`, `changed`,
`ledger-in-use` or `tasks`, the last alone with the open tasks' ids and a count
of this window's other work. Any other failure is `internal_error`; the delete
may then have committed, so the page reads the ledger again and never repeats
it. `DatabaseLeftovers`, the ledger's then History's, is exactly
`{role,state,folder,name,current,temporary_count,temporaries:[{name,kind,size,deletion,shell_id:HexId}],backup_count,backups:[{name,version,archive,at,size,deletion,shell_id:HexId}]}`,
`name` the database's own file name and `backups` its maintenance backups, reset archives and update backups.
Maintenance backups come first in [rotation order](DATABASE.md#data-protection).
Archives follow, then update backups. Each of these groups is newest first.
Only update backups have a version. An archive ends in
`.archive-YYYYMMDDThhmmssffffffZ`. Its `archive` flag is true and its deletion token is always null. At most 256 files of each kind stand beside the true
count, with `state` `listed`,
`maintenance-active` (another operation holds that database exclusively) or
`unavailable` (its claim could not be taken or its folder not listed).

For a listed role, `current` is exactly `{size,mtime_ns,wal_size}`. Else it
is null. Main and WAL sizes independently carry nonnegative signed-64
decimal byte strings, `missing` or `unavailable`. The main file's modified
time is a nonnegative signed-64 decimal string of Unix nanoseconds, null
for an unknown main size or an unrepresentable timestamp.

A listed backup or temporary file's `deletion` is null when protected, otherwise the 32 lowercase
hex digits identifying the reviewed file for deletion. The command takes no
path. A changed or ineligible file returns `gone`. An unreadable reply leaves
the outcome unknown. Refresh the listing without replay.

The database commands (M2-B3b) check, back up and restore
([DATABASE](DATABASE.md#data-protection)). A `BackupName` is a file name of the
backup or archive grammar, at most 255 characters, never a path: ingress refuses any
separator, colon or other suffix, and the service looks the name up again among
the backups beside that role's database, for the review under its shared claim
and for the restore under both exclusive claims. A name no longer listed is
`gone`, or the refusal `backup-gone`; nothing else is ever opened.

A `Guidance` is at most 32 lines `{command,text}`, worded by the service
([INTERFACES](INTERFACES.md#database-guidance)); a `command` line is the exact
text to copy. `DatabaseFinding`, the ledger's then History's, is exactly
`{role,state,guidance}`, `state` a `DatabaseCheckState` and the guidance empty
exactly when it is `ok`; `in-use` carries none. `DatabaseBackupResult` is
exactly `{state:"done"|"refused",reason,guidance,backed_up,removed,not_removed,unlisted}`:
the roles backed up, the count of older backups rotation removed, the names
it could not, and the roles whose folder could not be looked through for older
backups, which names nothing to remove. `RestoreReview` is exactly `{name,version,archive,at,size,history_problem}`,
the last null or the reason History cannot record a ledger restore now.
`DatabaseRestoreResult` is exactly
`{state:"done"|"refused",reason,guidance,task_ids,other_tasks,kept,history}`:
`reason` is null or the pair operation's own reason, with one distinction.
An open-task refusal uses `tasks` and identifies at least one task by id
or count. A refusal because saved work holds the database without a live
task reference uses `saved-work`. It has no task references, no kept file
or History record and at least one guidance line, all non-command.
`kept` is null or the name of
the replaced database's file, and `history` null unless `done`, then exactly
`{state:"recorded"|"partial"|"not-recorded",problem,direction}`. `done` can
still carry a reason and guidance, about the pair as the restore left it.
A completed or unconfirmed History restore adds `auto_prune_disabled` when it turned
automatic pruning off (true) or could not confirm that change (false).
`target-held-open` is the one refusal whose guidance is a restore command.
A bridge string cannot ask for a file outside the listing, and the page cannot
ask for a restore of an unsound database.

These are feedback-only and outlive a 5-second wait as a commit does: the reply
carries the result, so no event kind is added. A lost reply or
`internal_error` leaves a backup or restore unknown. The page says that it could
not be confirmed, sends nothing again and names the check.

All Data commands are direct calls. A direct call runs on its own native thread, so a
commit that takes seconds, or a restore that takes a minute, holds one exchange
and delays neither another command nor the window. While it holds the ledger's exclusive claim, new sessions are
refused as under any maintenance, and this window's leftover listing waits for
it.

## Current cosmetic channel

Appearance is the sole current mutable cosmetic section. It is exact, bounded, and non-semantic: accepted appearance changes do not alter settings policy, service/registry/planner state, plan fingerprints, tasks, or sessions. The browser reconciles uncertain replacement, known result or conflict through canonical current-section reads; it does not retain or observe the original replacement result. A fresh explicit change uses the displayed revision and never automatically repeats an unknown mutation. Native material, high-contrast precedence, accent, and reduced-motion behavior remain system-owned presentation rules in `DESKTOP_UI.md`; the bridge only carries the typed section snapshot. Reads/replacements reject another section, another value version, unknown members, a non-JavaScript-safe revision, or a theme outside the three declared values before persistence or UI mutation.
Concurrent handlers synchronize effect admission, reads and retirement without holding adapter locks across workflow I/O. INTERFACES owns implemented lifecycle. Prospective generation pins, replacement leases and publication seals are not prescribed here.

## Remaining future outcomes

The desktop History page reads through its implemented commands
([History values](#history-values); page behavior in
[DESKTOP_UI](DESKTOP_UI.md#history-page)). Extensions to it and to the implemented inventory, integrity and execution-detail surfaces must retain idempotent actions, stale-intent refusal, explicit close, truthful terminal delivery, bounded ingress and populations, and a finite containment/refusal/evidence design. Each future mechanism must record its own bounded delivery register and name its runtime enforcer and evidence. Do not revive complete-owner-graph charging, byte reservations, phase-ahead leases or precharged response capacity by citing this document.

Location admission and typed/picker/recent Setup are implemented through the
common workflow-owned no-follow path. A slot, candidate or remembered identity
is never durable authorization or path-policy authority. Future commands must
preserve these outcomes without inheriting retired representation recipes.

## Evidence and ongoing checks

`BR-G-42` owns focused scale acceptance for bridge behavior;
[PERFORMANCE](PERFORMANCE.md) owns measurement methods, profiles and recorded
observations. `DEFENSE.md` §7 classifies claims and `TESTS.md` owns test routing.
The frozen historical v1 event-and-transport-custody claim is closed only for
its named representation, corpus, runner and committed authority artifacts.
The [recorded calibration and holdout](PERFORMANCE.md#bridge-transport-custody)
remain below the separately frozen ceiling with no Gap, ordered delivery,
128/64/64 queue shape, cleanup and terminal predicates.

The calibration, ceiling, holdout and v2 verifier authority are closed in
[EV-0054](../evidence/EV-0054/README.md) with their provenance and the last
commit that can re-verify them; calibration was produced from tested commit
`56c50b43dc19090ad33af031891503bfec80599b`. The ordinary current-source
one-child guard, `tests/interfaces/web/test_bridge_transport_custody_live.py`,
checks both custody shapes against the same 1,966,080-byte ceiling on the
selected runtime and pins the `calibration-a` corpus hash. It provides Tier-1
drift evidence. Terminal result graphs, whole-Job deltas and whole-runtime
resource acceptance are outside the frozen v1 claim.

The v4 installed-wheel timing and custody runs are retained historical diagnostic evidence. They do not establish current-source Tier-2 timing acceptance (see the R3 collection below) or alter the frozen v1 calibration. In particular, `sh_g_8_acceptance=incomplete-without-custody` remains incomplete evidence, not a pass. The selected `python -m tools performance bridge-event installed --json build/bridge-event.json` case remains diagnostic: it measures archived-HEAD product bytes with a labeled working-tree driver and reports incomplete native attempts with raw child context. The timing harness compares ordered host reductions with the first
displayed revision covering each publication. A rejected report stops sample admission and publishes the first browser failure before Close; synthetic workers honor cancellation so host cleanup can settle. A timed-out historical launch alone does not establish its cause. Reproduce frozen custody only from the EV-0054 re-verification commit, with its calibration runner and validated artifacts. Any changed bridge transport must run its affected ordinary checks; new acceptance requires predeclared profile, authority, artifact, and validator rather than a favorable observation.

Required challenges include upstream overflow, bounded responses,
malformed snapshots, stale identity, lost replies, repeated reads, failed
rendering, terminal reconciliation and Close. Gap evidence must survive
terminal delivery. Keep origin refusal and hostile-name rendering checks.

## Focused measurement profile

[PERFORMANCE](PERFORMANCE.md#reference-profile-and-collection) owns the retained
reference profile, sample aggregation and event fixture. Reliable/terminal
delivery retains 100 ms p95 / 250 ms maximum with no Gap; replaceable progress
retains 1 s p95 / 2 s maximum with coalesced monotonicity. The prior transport
passed the predeclared five-child
[R3 collection](PERFORMANCE.md#r3-acceptance-result--2026-11-09) at `cbb07d5f`,
validated by `tools.performance.br_g_42` (now `release_timing`); changed bridge transport, driver,
runtime or profile requires renewal subject to the
[profile rules](PERFORMANCE.md#reference-profile-and-collection).
The snapshot transport passed [renewal](PERFORMANCE.md#br-g-42-renewal--predeclared-2026-12-17)
at `ba9815d` and, with batching, [again](PERFORMANCE.md#br-g-42-renewal-with-batching--2026-12-18)
at `d221bc78`. The [wire v7 renewal](PERFORMANCE.md#br-g-42-renewal-for-wire-v7--2026-12-18)
passed at `887b1a4b` after B7 added live audit delivery.
The [wire v8 renewal](PERFORMANCE.md#br-g-42-renewal-for-wire-v8--2026-12-25)
passed at `b5f713f7` after C6 added volume waits.
The [C7 renewal](PERFORMANCE.md#br-g-42-renewal-for-paused-execution--2026-12-25)
passed at `bf19ac80` with optional pause notices.
The [History v12 renewal](PERFORMANCE.md#br-g-42-renewal-for-history-v12--2026-12-25)
passed at `a6faccb2`.
The current v5 custody fixture and frozen v1 acceptance are distinct: per task,
150 reliable outcomes own items_done, while byte coordinates 1..1,500 drive
cadence with valid item/attempt identities and matching outcomes. Ordinary final
results retain the 1,500-byte attempted-work high-water; maximum-no-Gap remains
outcome-only. The active-version field overlay cannot alter the frozen v1 corpus.
The installed event diagnostic consumes this v5 shape independently of the
frozen custody corpus; a single diagnostic run does not renew timing
acceptance.

A new or changed transport representation retains the protected contract,
artifact/validator identity, realistic corpus, source/runtime/dependency admission,
128 replay entries and 64 subscriber entries, one bounded desktop state
per session, ordered host reduction, no-Gap, cleanup and terminal witnesses.
PRESENTATION owns its projection/gesture budgets and HISTORY owns its query
budgets under the recorded profile. None is aggregate task-graph certification.
