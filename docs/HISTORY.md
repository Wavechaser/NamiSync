# History Module

Status: history schema v12 records exact core-event-v5 reliable receipts in
bounded, incrementally durable windows and exposes bounded summary, item-page,
and event-page reads. The database supports reviewed pruning and
[related desktop runs](#related-desktop-runs). Export remains unrealized.

## Recorded comparisons

One `comparison` run represents each [recorded pair](WORKFLOWS.md#recording-a-comparison).
It stores A in `source_context` and B in `target_context`, with the
ledger instance and originating desktop task. Each side uses the same
observer. There are no separate Inventory runs or item receipts.
Recording off and disk usage have no History run.

The terminal phases `inventory-a` and `inventory-b` identify the two
scan writes. Completed means Inventory confirmed the write. Incomplete
means it was never submitted. Failed means the call gave no confirmation,
so the ledger may have changed. A canceled or failed pair keeps both
outcomes. A run canceled before invocation has unrun disposition and no
writes. Without a terminal record the outcome is unknown, even if the
last event names the second scan.

A completed session published a snapshot. An incomplete `coverage`
phase marks unread entries in that snapshot. CLI and desktop History
show the comparison as incomplete even when both writes were confirmed.
Audit degradation never changes a side's recording outcome.

## Checksum adoption

One `adoption` run records each confirmed [Browse action](WORKFLOWS.md#checksum-adoption)
in the existing History format. Its subject is the comparison direction
(`a-to-b` or `b-to-a`). The source and target contexts give the donor and
recipient folder paths, including the requested subtree. The `adoption`
phase reports checksums written out of the count reviewed in that direction.
There are no item rows, digests or file lists. Reviewing or dismissing a
choice leaves no run.

As for Forget and Purge, flush the start before the ledger transaction.
A refused ledger instance or failure before commit records zero writes.
After commit begins, losing its receipt leaves the run unfinished. An
unavailable History or a failure to record the end does not alter the
ledger outcome or authorize another attempt.

## Active Schema-V12 Persistence Boundary

Status: active beside ledger v7. `DATABASE.md` owns the pair metadata,
classification, refusal and reset guidance, and the migration of v0.1.0's
history v8 ([Schema Evolution](DATABASE.md#schema-evolution)).

History (since v8) accepts only the coordinated exact core-event-v5 receipts, including
duplicate and bounded rejection receipts; it has no mixed-version page or
compatibility decoder. The observer stores the canonical envelope and matching
typed projection from the same admitted snapshot. At admission it projects an
envelope once, asks core to validate and canonically encode that exact projection,
and reuses the returned checked bytes for size, payload hash, and retained JSON
before any flush or queue mutation. A malformed projection therefore breaks the
audit prefix before any event row, receipt, chain, or watermark mutation.
`BRIDGE.md` owns the exact event/result shapes, bounds, and codec rules.

Reliable item rows retain their accepted recording and omission facts as part
of receipt identity. Once committed, an item receipt is immutable: later task,
finalization, or audit failure cannot rewrite it or suppress independent ledger
evidence.

Finalization continues to consume the dispatcher's full operation result, not
the bounded live terminal event. It persists the accepted task recording and
producer-omission facts for authentication and bounded reconstruction; the live
summary remains a bridge-owned transport contract.

The typed review-limit fact is persisted as one all-null-or-complete terminal
group. Writer and SQL validation reject partial or mismatched groups before
publication; the group remains independent of audit and participates in
authentication, repeat equality, reconstruction, bounded summary readback, and
CLI rendering. Presentation-only omission state never enters history.
Current producers emit 150,000 for the row axis. Event-v5, history (since v8) and
browser readers also accept the previous exact value of 120,000 and preserve
which value the producer supplied. Other row limits are invalid.

Numeric persistence follows `DEFENSE.md` §1.3 and the mapped bridge decision.
This document owns only the durable consequence: relational values are checked
before transaction, and envelope readback must agree with its typed projection.

## Purpose And Boundary

History is an independent audit of what NamiSync attempted and reported. It is
not the filesystem ledger and never participates in a filesystem or ledger
transaction. An unavailable, conflicting, or unwritable history stream
degrades the result's `audit` axis; it must not change filesystem, integrity,
or ledger-recording truth. One otherwise valid oversized event is instead
retained as a bounded hash-only rejection receipt: audit degrades, but later
reliable events and terminal truth remain recordable.

The dispatcher attaches one distinguished reliable observer at admission.
Lossy `Progress` events are intentionally absent from durable history. Reliable
sequence numbers can therefore contain gaps without implying lost audit data.
The live `Terminal` is also absent: terminal truth is the finalized
`history_runs` row, written before that live terminal is released.

The finalized row copies the workflow result's byte pair without changing its
meaning. `bytes_done` is attempted-work high-water, not durable successful
content, and `bytes_total` is the matching final work budget. It can therefore
include a prefix written to an owned temporary file and removed before a failed
copy publishes anything. Compound sync keeps each phase's work separate and
uses execute as the top-level byte domain. History records what NamiSync
attempted and reported; reliable item receipts and the independent filesystem
ledger, not this aggregate byte pair, own settlement and publication truth.

## Schema V12 And Its Admission

`HISTORY_SCHEMA_VERSION = 12`, with `role`, `schema_version` and the
`format.event`, `format.numeric`, `format.preimage` (operation item ids are
deterministic operation ids) and `format.recording` rows. Schema v9 added
`history_runs.ledger_instance_id` (below). Schema v10 added the two guarded
[pruning](#pruning) tables. Schema v11 added the `history_notes` table, one
row a run keyed by its run token, holding a [note](#notes) of 1 to 256
characters. Schema v12 adds only the [desktop run table and index](#related-desktop-runs).
v0.1.0's history v8 (contract
`m1-history-v8-event-v5-recording-v1`) migrates through v9, v10 and v11 to v12,
every row and hash kept; read-only reads refuse it until then
with direction to start NamiSync once. NamiSync refuses history v1-v7, a v8
database with another contract id, and a v9 through v12 database with missing or
mismatched metadata,
through a read-only connection and with the reset direction; a newer history
is refused with direction to use the NamiSync that wrote it, and a ledger at
the history path as swapped paths. A v0.1.0 history whose ledger is missing
migrates when NamiSync creates the new ledger beside it, its runs left
unstamped ([DATABASE](DATABASE.md#one-database-missing)). Refusal must not
alter the database or its WAL, SHM, or journal sidecars. `DATABASE.md` owns
the classification and the migration.

`history_runs` is created provisionally by the first committed window. It holds
immutable context, the ledger instance the run records against, lifecycle and
phase, the committed sequence and item
watermarks, rolling outcome counts, a context hash, the rolling event-chain
hash, an authenticated prefix-projection hash, and nullable terminal axes.
The prefix hash binds lifecycle timestamps/state/phase, both watermarks, and
all item/outcome/duplicate/rejection counts to the context and receipt chain.
`terminal_payload_hash IS NOT NULL` is the authoritative finalized marker.
Terminal-only columns become populated as one checked group, so a committed
prefix cannot impersonate a finalized run. A finalized run is immutable, and
committed run rows cannot be deleted or replaced.
`started_at` records an actual start only: a finalized queued cancellation with
`disposition=unrun` keeps it null and validates its end against `created_at`.
`ledger_instance_id` is the ledger's `instance_id` (32 lowercase hexadecimal
digits) that the runtime supplies through `HistoryContext`; migration stamps
every v0.1.0 run with the instance of the ledger the same pair upgrade
migrated from 0.1.0, and otherwise (beside a ledger that was already current,
or none) with none ([DATABASE](DATABASE.md#ledger-instance-and-ids)). It is
outside the context hash, so no stored hash changes meaning, and a trigger
makes it write-once. Because no hash covers it, an observer compares it
itself: reopening a run token under a different stamp, a missing one included,
is a `TokenConflictError` at observer construction and on every write to an
existing run row. It is nullable for direct `HistoryStore` writers without a
ledger (tests, measurement tools) and for v0.1.0 runs migrated unstamped.
History readers mark each run's
ledger membership (`current`, `earlier`, `unrecorded` or `unknown`) from it by
the ancestor-chain read rule in
[DATABASE](DATABASE.md#ledger-instance-and-ids); a run with no stamp belongs to
an earlier ledger, except for a restore or reset with no identifiable ledger
and a prune, which never uses the ledger. These read as `unrecorded`.

`history_events` is the reliable-event journal, append-only for ordinary connections. Its primary
key is `(run_id, event_seq)`. Every row retains timestamp, schema/body type,
the original payload hash, a disposition-bound receipt hash, and exactly one of
three checked shapes. Duplicate and rejected links are admitted only by the
retained duplicate-link INSERT guard, which requires a canonical target. The
append-only UPDATE trigger unconditionally rejects every UPDATE, including a
duplicate-link rewrite; it therefore subsumes the removed duplicate-link UPDATE
guard:

- `recorded` retains the canonical envelope and, for a result item, its typed
  projection plus identity and semantic item hashes;
- `duplicate` retains the repeated full envelope and links to an earlier
  recorded or rejected identity receipt with the same identity and semantic
  hash, but receives no item order and changes no outcome count;
- `rejected` retains bounded metadata, payload hash, and reason but no
  oversized envelope body; an oversized result item also retains only its
  fixed-size identity and semantic hashes so changed reuse is still fatal.
  Later exact oversized copies remain individually counted rejections and link
  to the first recorded/rejected identity representative.

Canonical result items receive a dense, immutable, one-based `item_order`; a
partial unique index preserves one canonical `(run_id, item_type, item_id)`.
The receipt hash binds sequence, timestamp, schema/body type, disposition,
payload and item hashes, duplicate link/rejection reason, and canonical item
order. Typed summary columns are writer-derived immutable projections of the
retained canonical JSON and are rechecked when an envelope is decoded. The
strict receipt table uses the composite primary key without
a hidden SQLite `rowid`; guarded recursive-trigger writers and schema triggers
prevent receipt rewrites, so indexed classification cannot diverge from the
authenticated envelope. Run rows separately count
duplicate and rejected receipts. Separate indexes serve event catch-up, item
paging, identity-conflict checks, and typed summary aggregates.
A partial unique index admits exactly one recorded or unlinked-rejected
representative per item identity; one bulk lookup per window therefore remains
bounded even if that identity has many linked rejected receipts.

`history_phases` remains a small terminal summary, not an event-detail store.
Its explicit phase-count ceiling protects summary reads from hostile or broken
producers. Phase names, terminal failure type names, phase errors, and terminal
failure messages are each limited to 1,024 UTF-8 bytes. Oversize text rejects history finalization before its transaction,
degrading audit while leaving any earlier committed prefix incomplete and
readable. Matching SQLite byte-length checks defend the stored contract. Phase
detail and terminal axes are written only in the finalization transaction.

## Pruning

`db/prune.py` reviews both stages in one read snapshot. Only finalized runs
with recorded items qualify. Stage one covers ends in [B, A) and stage two
ends before B, both cutoffs in UTC. They trust the system clock: nothing
guards against a wrong one, and crossing time zones shifts them by about a day. A stage already applied or removing no
receipts is skipped. Each stage reports runs, items, receipts and the range
of end times. The review also reports `reclaimable_bytes` (free pages times
page size), even with both stages empty. One framed digest binds the runs,
stages and exact receipts, independent of the cutoffs and free space. The token
a user confirms also binds the two reviewed dates. Under the exclusive
claim, the writer reviews once and compares that dated token before any
removal or compaction. Direct database callers can still confirm the exact
receipt digest. The commit notification carries the checked totals for
History's record of a partial prune. Enabling automatic pruning never
compacts free pages alone.

Stage one removes successful no-ops and folder creations, skipped, canceled
and deferred operations, and verified, baselined and canceled integrity
results. It keeps degraded recordings and unknown kinds or results. Stage
two removes all remaining file details. Links go with removed items. A
hash-only rejection stays, but even a full duplicate of it goes at stage two.
An inventory scan records no file details, so only the ledger holds the
disappearances and reappearances it found.

Each batch commits whole runs. `history_prune_marks` records stage, UTC time
and removed item count. Receipt totals belong to review and commit results.
Lossy progress leaves gaps, so `last_committed_seq` can exceed the original
receipt count and cannot validate a stored total. `history_prune_counts` groups removed
items by type, phase, kind, result and exact reason, including null. Summary
classification applies the same predicates to held items and these counts.
The run, phases, original hashes, watermarks and `item_count` never change.
`held_item_count` counts remaining items, `removed_item_count` totals both
stages, and `prune_stage` and `pruned_at` describe the latest stage.

Marked runs must be finalized and have a valid UTC time for the latest
stage. They can have gaps at either tail. No event or item may exceed its
watermark, each stage's counts must sum to its mark, and held plus removed
items must equal the recorded count. Stage two holds no items. Item pages
number held items by position in original order, from one through the held
count. Receipt checks still use the stored order. Event sequences never
change.

Pruning renumbers a run's held items, and so does a restore that undoes it.
Each stage removes a superset of the one before, so `removed_item_count`
names the items a position counts. A later item page must repeat it beside
the watermark. The reader refuses any other count, even when the watermark
still fits, and the traversal starts afresh. Items added to an unfinished
run change neither that count nor any position already read.

Automatic pruning validates one batch at a time and uses the same stages,
deletes, counts and marks. It advances by run id even when a run loses
nothing. A failed batch rolls back. A new pass starts at the beginning and
skips stages already marked. There is no review token, compaction or
advisory run for these passes. The latest pruning date and its detail count
come from the same marks for manual and automatic pruning, grouped by local day.

Only the private pruning
writer disables triggers and foreign keys. The receipt self-reference
has no child index, so each affected run checks surviving links once against
the parent key before commit. Each batch commits deletes, counts and marks
together. Failure or interruption reports completed batches. An
`INTERRUPTED` result excludes the rolled-back batch, if any. A later
review reports any free pages.
With no eligible details, a confirmed manual commit can still reclaim that
space.

Allow space beside History for the write-ahead log (WAL) of the largest
batch. A batch takes up to 32 runs and budgets 5,000 receipts using the sum
of `last_committed_seq`, an upper bound because progress can leave gaps.
One larger run commits alone, so allow for all pages and indexes it changes
in one transaction. The [batch measurement](PERFORMANCE.md#history-prune-batches)
found a 4.37 MiB WAL for 5,000 short no-ops. Larger receipts, page layout
and readers delaying checkpoints can increase that figure. The receipt
budget gives no fixed byte ceiling.

After a manual prune's deletions, allow roughly the kept database size twice
for compaction,
once in the temporary folder and once beside History. `VACUUM` and a
truncating WAL checkpoint return space to disk. A reader in another process
can delay that until it finishes and History is next written, which is not a
failure. Only compaction needs a usable temporary folder. A failure leaves
committed deletions in force. If both stages are empty and free pages remain, commit
retries compaction. For a `PRUNED` result, `compacted` is true on success.
When false, an error indicates failed compaction and no error means there
was nothing to do.

After releasing the exclusive claim, a manual prune that removed receipts records
one advisory `prune` run without a ledger stamp. Its source context gives
each stage's committed run and file counts and any stop or compaction
failure. Its phases compare committed file counts with reviewed counts.
Ctrl+C rolls back an open batch and records a stopped prune if any batch
removed details. Killing the process during pruning records no prune
run. Each run in a committed batch still carries its mark. If Ctrl+C
interrupts recording itself, the advisory run may be incomplete.
If compaction fails, the prune is complete and its record says
compaction failed. Compaction alone records no run.

## Related desktop runs

When an observer first inserts a desktop run, it inserts one
`history_desktop_runs` row with the run id and the originating task id in
the same transaction. Opening an observer writes neither row. Reopening
an existing run leaves its link or absence of a link intact. Migration
leaves older runs unlinked. The origin sits outside the context, receipt
and terminal hashes and has no role in audit or ledger decisions.

All recorded attempts on a task and its [replacements](INTERFACES.md#replacing-a-task)
share this origin, including executions, scans, Refresh, checks and
recorded cancellations. Planning and refused admissions contribute no
rows. A separate task with the same folders has its own origin. CLI and
maintenance runs have none. Closing tasks, losing the saved rail or
pruning items leaves these links intact.

Run detail reads both neighbors in the run's own SQLite snapshot. Its
two seeks on `(family, run_id)` take the nearest smaller and larger run id
for that origin and return only their run tokens. This is the order in
which runs entered History, independent of clock changes, filters and list
order. The chronological run list skips these lookups.

## Notes

A run can carry one note, the user's own text. It is not audited evidence: it
is outside every History hash and the prune token, and changing it touches no
run or receipt, so finished and unfinished runs both take one. No row means no
note. No revision, edit time or deletion mark is kept.

`normalize_history_note` in `db/history.py` owns the text rule: valid Unicode,
trimmed with Python's `str.strip()`, then at most `HISTORY_NOTE_CHARACTERS`
(256) characters and no control character (category Cc), so a note is one line.
Blank text means no note. The table's `CHECK` is only a backstop, since
SQLite's `length()` stops at the first NUL.

`HistoryStore.save_note(run_token, expected, note)` is the only writer. In one
transaction it answers `unknown-run` if History has no such run, `saved` without
writing if the note is already that text (so a save whose reply was lost can be
repeated), and `changed` with the stored note if that is not `expected`, the
text the editor loaded. Otherwise it writes or deletes the row. Two saves from
the same text therefore never overwrite one another silently.
Both summary reads return the note in their own snapshot, as stored.

`save_history_note` in the runtime holds History's
[shared claim](DATABASE.md#maintenance-claim) for that one transaction. It runs
beside sessions recording in History, and while maintenance holds History it is
refused at once, not queued. It shares the store's connection with every
observer. If another program locks History, a waiting save holds up an observer
no longer than that lock does, plus its own one-row write. Invalid text, a held
or unusable History and an unknown run are all returned as data. A missing
History knows no run and is not created. A run enters History with its first
committed window, up to about a second after it starts; until then it is
unknown.

The desktop shows, adds, edits and removes a note in
[run detail](DESKTOP_UI.md#run-note); the CLI only shows it.

A note belongs to its run token, never to a row id, which a restored History
can give to another run. Both pruning stages keep notes. A History backup
includes them, and a restore brings back those of the backup (none from a
History before v11). A reset leaves them in the kept archive. A restore or
reset of the ledger does not affect them. Restore and reset do not mention
notes: a note may be lost with the History that held it, but is never attached
to another run.

## Window Policy

`HistoryWindowPolicy` is the single history-side policy value. Production uses
these defaults:

- `max_events = 256`
- `max_bytes = 1_048_576` serialized bytes
- `max_event_bytes = 1_048_576` serialized bytes
- `max_age_seconds = 1.0`

An observer validates, serializes, and hashes a reliable envelope before
retaining it. The production event-v5 hub rejects an envelope over the same
per-event ceiling before assigning a sequence. History's bounded hash-only
`event-too-large` receipt remains a defensive observer seam for a v5-valid
event admitted under a deliberately stricter history policy. Before accepting an
event that would cross the window byte or count bound, the existing window is
committed. Reaching either bound commits immediately. `StateChanged(PAUSED)`
forces a commit after that event is admitted. The audit pump commits by the
original one-second deadline from the first event even under continuous
traffic, and performs a final clean flush at shutdown. Finalization commits its
tail and terminal row together.

Pending objects and their serialized-byte count are cleared only after the
transaction commits. A failed transaction leaves the complete pending window
and the previous durable watermark unchanged, then breaks that observer's
prefix. Earlier windows stay readable. A contained rejection does not enter
that fail-stop state. A process crash can lose the final uncommitted window but
cannot expose part of a window.

The generic dispatcher contract is
`on_event(envelope) -> RecordingStatus`, idempotent `flush()`,
`finalize(result) -> RecordingStatus`, and exactly-once `close()`. The
dispatcher owns timing and backpressure; the database observer owns window
contents and atomicity. `DEGRADED` is a contained status and does not stop the
pump. An observer exception or flush/write failure breaks the prefix and stops
further admission/finalization so no unauthenticated tail is recorded.
Successful durable finalization is settled before cleanup, so a later close
error cannot rewrite persisted or live terminal truth.

History releases app-owned callback frames at that fail-stop boundary. Event
admission, window flush, terminal projection, and terminal commit preserve the
established public exception identity where it already escapes, while clearing
its traceback, cause, and context before returning control. Replay lookup keeps
no raw SQLite busy error between attempts; timeout retains only the fixed
bounded recording detail. If receipt validation is already failing, a
receipt-reader close failure is retired and cannot replace that initiating
failure. The pending-window and durable-watermark rules above are unchanged.
Arbitrary caller-owned exception attributes remain outside history custody.
Store construction and existing-run reader failures retain their separate
behavior and are not covered by this callback boundary.

## Admission, Idempotency, And Hashes

History JSON/hash encoding requires Unicode scalar strings and keys and uses
strict UTF-8; valid-Unicode bytes remain unchanged. Malformed required context
refuses before observation or persistence. Optional item diagnostics already
omit invalid Unicode and count the omission before serialization; strict
encoding does not turn those omissions into lost result items. Event and
recording-issue readback retains its existing typed Unicode validation.

The source derivation for envelope work is local and finite:
`HistoryObserver._admit` calls the core checked encoder once, then derives the
envelope size, payload hash, and retained text from that one result. The
parameterized history fixture witness counts one checked-envelope encoding for
each admissible reliable body. Distinct result-item identity and semantic hashes
remain separate work and are excluded from that count. This is structural
evidence, not a timing or resource-bound claim.

Result-item projection reuse is likewise local to each admission or readback
call. Admission hashes the item body already present in the validated envelope
projection. Readback decodes the retained envelope into its typed canonical
item once, then reuses that item's complete projection for its semantic hash and
for the narrower SQL-column projection. The envelope payload, complete item,
item identity, and disposition-bound receipt remain separate hashes. Detail and
recording fields omitted from SQL columns remain part of the complete item hash.
Window commit still projects its owned pending envelope independently; no item
projection is retained in `_PendingEvent` or cached across calls.

Only hashes for the current window are retained in memory. The observer keeps
one scalar highest accepted sequence. A sequence within the pending window is
verified from that bounded map; an older sequence is resolved with an indexed
`history_events` lookup:

- the same sequence and hash is an idempotent no-op;
- the same sequence with another hash is an integrity error;
- an unseen lower sequence is an out-of-order integrity error.

For a new sequence carrying a `ResultItem`, identity and content are separate
contracts. The canonical hash covers the complete typed item payload while
excluding envelope sequence, time, and session metadata. Re-emitting the same
`(item_type, item_id)` with that same semantic hash produces a non-counting
`duplicate` receipt. Reusing the identity with any changed item field is
producer corruption and breaks the prefix. These rules apply both within one
pending window and against an earlier durable window, including when the first
occurrence was retained only as an oversized rejection receipt.

Each window transaction creates or validates the provisional context, verifies
any concurrent replay, appends new receipts and projections, advances dense
canonical item order and rolling counts, and atomically publishes the new
receipt chain and watermark. The chain advances over each disposition-bound
receipt hash, including duplicates and rejected events. Exact concurrent replay
is harmless. A changed context, event, or terminal payload under the same run
token raises a token conflict.
`last_committed_at` is sampled only after the serialized writer owns its
transaction and is clamped to the prior durable value if wall time moves
backward. Every commit is also clamped to the latest envelope timestamp newly
made durable, as well as admission and any observed start, so a higher
watermark never carries an older or impossible commit timestamp.

Every window recomputes the prefix-projection hash from immutable context, the
committed event-chain hash, lifecycle projections, watermarks, timestamps, and
all rolling counts. Finalization binds that authenticated prefix, `ended_at`,
and the terminal result without `result.items`. Item detail is already
authenticated by the receipt chain; hashing the session-wide terminal tuple
again would require retaining the whole run and defeat the window bound. A run
with any rejected receipt finalizes with `audit=DEGRADED`. Identical repeated
finalization is a no-op. A changed repeat is rejected. Incomplete and finalized
summary reads validate the context and prefix hashes; finalized reads and
repeated finalization additionally reconstruct bounded terminal truth from the
stored axes and ordered phase rows and validate the terminal hash.
Summary, item-page, event-page, observer-reopen, and writer-admission reads also
compare the indexed physical event/item tails with the official watermarks in
the same snapshot. A tail row outside the committed projection is therefore
rejected rather than influencing classification or later admission.

## Incomplete Runs

The desktop can continue a saved unstarted admission only with no History
row or the same unfinished PENDING or PAUSED attempt without a start.
Check the original context, including creation time and ledger stamp.
Cancellation, a terminal, a conflicting identity or a recorded start
precludes this restore. A failed read gives no permission to run.
Continue above the committed sequence watermark, including rejected
receipts. Preserve gaps. Never replay the original admission as a new run.

A committed row without a terminal payload hash is returned as `incomplete`,
including after restart. Its committed state, phase, watermarks, counts, and
pages remain useful, but its terminal axes are absent and its headline is
`incomplete` even if the last reliable lifecycle event says `COMPLETED`.

History alone cannot establish that a run was interrupted, abandoned or
safe to resume. Another process may still own it. Report the missing end.
For Sync with both folder texts, Open in Setup uses current defaults and
ordinary admission. Only the [desktop owner](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)
can identify an interrupted saved task. Closing it leaves History unchanged.
The runtime's run summary view says how much of a run's items History holds
as `history_holds`: `whole` for a finalized run with a healthy audit,
`prefix` for a finalized run whose audit degraded, and `unfinished` for an
incomplete run, never `interrupted`. It is the run-scope resolver's whole-run
rule, kept in one workflows function both use.

History stores an inventory or integrity run's location only as its ledger
location id (or, before admission, volume key and path), so the summary view's
`subject_location` looks the id up for display, in the same ledger read
snapshot that judged the page's membership: one bounded read per page or
summary, never one per run. It resolves only a canonical decimal id of a run
whose membership is `current`, to where the location was last mounted
(`unavailable` with `no-path` when no mount was recorded). An earlier ledger's
run, an unread ledger, an id the ledger lacks and a ledger row that does not
decode are each `unavailable` with their reason, never a guess or a path match;
only an unread lineage makes membership `unknown`. The volume-key form is
`recorded`: its root-relative path and volume serial, decoded from the subject
alone beside its encoder, with no ledger lookup and whatever the membership;
subject text that does not decode as exactly that form, or whose text would
pass the path bound, is `unavailable` with `no-id`. An id the ledger lacks
because a forget removed it (M2-B3a) is `forgotten`, with the path the forget
recorded: the runtime then reads History's `forget` runs of the page's missing
ids, and counts one only when its own membership is `current` and it completed
or has no recorded end, since a refused or failed forget deleted nothing
([DATABASE](DATABASE.md#forget)). A forget records itself as an item-less run
of kind `forget` whose one phase `forget` counts the rows it deleted; the page
shows that count (`Forgot N rows`). A purge (M2-B3a O4,
[DATABASE](DATABASE.md#purge)) records itself the same way, as an item-less run
of kind `purge` with the location as its subject and one phase `purge`
counting the rows it deleted, shown as `Purged N rows`; a refused or failed
purge ends with that phase at 0, so its headline stands beside `Purged 0
rows`. Both ends mean nothing was deleted: an error once the ledger's commit
has begun records no end instead. Either run shows as `recorded` the path it recorded itself
(`source_context`), whatever the ledger holds now and whether it was read or
restored since. The text is
display only: it grants no authority, and any operation admits the location
afresh.

A completed restore of either database (M2-B3b,
[DATABASE](DATABASE.md#data-protection)) records itself as an item-less run of
kind `restore` with no phase. Check and backup are not recorded. Its subject
is no location: `subject_kind` is `database` and `subject_id` the role,
`ledger` or `history`, with `@` and the UTC time the backup was cut when the
backup itself records it, as only a ledger's does
(`ledger@2026-12-20T02:49:10.123456+00:00`). `source_context` is the backup
file, named where the restore left it, and `target_context` the file kept of
the database replaced, null when none was. The page and the command line word
the run from these fields alone, never from the databases as they are now, so
a later restore, forget or lost ledger changes nothing they say of it but
whose ledger the run belongs to. The run is in whichever History is there
once the restore ended, so one that restored History is in the restored one.

A confirmed reset records an item-less `reset` run with no phase. Its subject
kind is `database`, its id is `ledger` or `history`, and `source_context`
names the archive or set-aside main. Its target is null. A History reset
records this run in the new History.

An adoption, purge, forget, restore or reset with no recorded end has one
verdict, `unfinished` (`{outcome,text}`, null for every other run), made in
the workflows layer. Desktop and command line show its `text` as it is.
An unfinished adoption, forget or purge is always
`unknown`. Neither current tracking nor a later run establishes what
that run did. Restore and reset report `restored` and `reset` because their runs open only
after confirmation. Location display and ledger membership stay separate.

`namisync purge --location-id ID --review-only` shows what is left to purge.

## Bounded Readback

Run lists and individual summaries take duplicate and rejection counts
from the terminal snapshot when present. Only incomplete runs supply a
join key for counting receipts through the committed sequence. Physical
watermark validation and item classification still apply to both.

`HistoryRepository` provides only these read shapes:

- `list_summaries(limit)` uses a fixed number of queries for run rows, bounded
  phase rows, and one fixed-size indexed classification aggregate per run. It
  never selects or decodes event JSON and never calls a full-detail getter per
  run. Free-form item kinds and reasons cannot create additional summary
  objects, and phase/error text has the fixed UTF-8 byte ceilings above.
- `list_summary_page(limit, activity_kind=, since=, until=, after=)` is the
  same summary read, filtered and resumable (M2-B12e, `until` M2-B6 O2b;
  `list_summaries` is its first unfiltered page). Runs come newest first in
  `history_runs_started_idx` order, `COALESCE(started_at, created_at) DESC, id
  DESC`. `since` and `until` (aware UTC) bound a half-open range on that
  index: a run starting at `since` is kept, one starting at `until` is not,
  and `since` must be earlier than `until`. Bounds compare as `encode_utc`
  text, exact to the microsecond, and both make one index search (`<expr>>?
  AND <expr><?`). The cursor's row-value bound and `activity_kind` are checked
  on each run the read passes in index order. A tuple of kinds includes
  runs matching any member before the page limit applies (the query plan is an index
  scan, no sort), so a deeper page walks the newer runs first. The page's
  `next_cursor`, a `HistorySummaryCursor` of that run's start time and id, is
  present when more runs match; its `text()` and `parse()` carry it through a
  command line or a wire as ASCII (`<id>@<time>`). `parse()` accepts any text
  of that form, not only one a page returned, and a well-formed cursor no page
  returned continues after the place it names. Because the cursor is a
  position in that order, not an offset, runs recorded after the first page
  never shift later pages. The CLI's `history --kind --since --after` reads
  it (it has no `--until`), and the History page's filters (M2-B6) reuse it
  through `list_history_runs` ([BRIDGE](BRIDGE.md#history-values)) rather than
  adding a reader.
- `get_summary(run_token)` returns one terminal or incomplete snapshot with
  context, lifecycle, phase, watermarks, counts, axes, phase summaries and
  any [related run tokens](#related-desktop-runs).
- `get_item_page(run_token, after_order, through_order, removed_item_count, limit)` keyset-pages
  typed items by dense item order on unmarked runs. Marked runs use held
  positions as described under [Pruning](#pruning).
  An unavailable candidate on resume is an integrity error with a null
  reason and a short “Not checked” detail. Aggregates count the error
  by result. No classification, filtering or replay depends on that text.
- `get_event_page(run_token, after_seq, through_seq, limit)` keyset-pages
  receipt-aware reliable events by sequence. Recorded and duplicate receipts
  expose their validated envelope; rejected receipts expose bounded
  metadata/hash/reason with `envelope=None`.

Read limits are explicit and bounded at 256; invalid limits are rejected rather
than truncated.

Canonical-item identity-hash lookups partition subjects by
`connections.QUERY_SUBJECT_BATCH_SIZE` (400). Each statement retains its fixed
run and sequence bounds, so the subject bound is distinct from the total
parameter count and is at most the batch size plus two. When a page omits
`through_order` or `through_seq`, the repository starts a fresh traversal by
capturing the corresponding durable
watermark in the same SQLite read transaction as the page. Callers reuse that
watermark for later pages, and an item traversal also reuses the page's
`removed_item_count`, so one traversal sees a stable committed prefix even
while a writer commits newer windows. A caller-supplied event watermark is an
inclusive sequence bound and may fall on an omitted lossy `Progress` sequence.
Event reads fetch one indexed lookahead row to determine `has_more`, but return
and decode no more than the requested limit. The service projects these rows as
`HistoryEventView`; it does not synthesize a live `SessionEventView` for a
hash-only rejection receipt.

Every current `HistoryEventView.schema_version` is exactly 5. Recorded and
duplicate rows authenticate and decode the exact canonical envelope; rejected
receipts instead expose `body=None`. A mixed-version page is unrepresentable:
history v8 through v12 hold only event-v5 rows, and unsupported, markerless or
incomplete database pairs refuse before mutating commands. The payload hash remains the identity of the
retained envelope. Core source contains only the exact v5 decoder; no
history row or repository route can select an older event decoder.

On unmarked runs each event page verifies that `history_runs.last_committed_seq` is the
actual maximum durable event sequence in the same read snapshot, including
requests traversing an older caller-supplied watermark. A missing, trailing, or
otherwise mismatched official row is history corruption, not an ordinary
sequence gap. If a fresh traversal's `after_seq` is ahead of current durability,
the repository returns an empty terminal page with the captured durable
`through_seq`, the unchanged `after_seq` as `next_after_seq`, and
`has_more=False`. That page ends the traversal; a later attempt omits
`through_seq` again to capture newly committed history. An explicit fixed
watermark below `after_seq` remains an invalid interval. Each request ends its
read transaction, allowing the same WAL reader to observe the next committed
window on its next request.

The local workflow runtime reuses one lazily admitted history repository across
summary and page requests, serializing each complete query and projection with
its own role lock. Successful requests leave no open read transaction. A query
failure retires that reader; a failed close quiesces the runtime and retains the
handle for close retry. Every replacement reader receives full admission. Runtime
shutdown owns the final close, while a History never made remains an empty
listing or unknown run when no reader is owned. `DATABASE.md` owns the complete
reader-lifetime, reset, and admission-cost boundary and diagnostic fixtures.

Workflow code supplies the finite selection-exclusion/no-op predicates and,
not SQL, interprets the resulting primitive counts into integrity and headline
values. The service exposes `list_history()`,
`get_history_summary()`, `get_history_items()`, and `get_history_events()`.
There is no unbounded `get_history()` compatibility path. History-detail CLI
rendering streams item pages without assembling a complete run. A healthy live
terminal CLI render also reads through the held item count, so a run
that finishes before observation still has canonical itemized output; a
degraded audit falls back to the items observed live.

The workflow's run-scope resolver (`resolve_run_scope`, behind `verify --run`
in [COMMANDLINE](COMMANDLINE.md#run-scoped-verify)) reads one summary and then
item pages through the held count, all under the summary's removed count.
Pruning or a restore between those reads ends it with nothing verified.
Stage one keeps every successful copy.
If stage one leaves no items, a complete audit proves the run copied
nothing. A degraded audit still gets its usual refusal. Only stage two
causes a refusal with the pruning date.
The resolver requires a finalized run with `audit=ok` for copy scope.
A finalized degraded run, or an incomplete one whose end the
ledger recorded, is a prefix: its rejected receipts and lost tail hold item
bodies History does not have, though an incomplete one may only be moments
from finalizing. An incomplete run the ledger has not finished is left
unclassified, as above. History's target text is never where the run is
verified; the ledger's record of the run names its location.

## Subscriber Repair

No adapter repairs a live `Gap` from History (user decision). An adapter
discloses the gap, follows the available live events and settles from the
session's terminal result ([BRIDGE](BRIDGE.md#task-observation-protocol)).
Missing sequence numbers of lossy `Progress` are expected and are not reported
as history loss.

Event pages stay readable. A caller that reads them after a `Gap` starts from its
last applied non-`Gap` sequence, not from the synthetic envelope's own, and keeps
one committed watermark for the traversal. A rejected receipt has no body to
replay; report it rather than invent an event. Only the retained part of a
committed prefix can be read: if audit degraded before an event became durable,
History makes no claim to recover it.

## Failure Semantics

Observer construction, canonical serialization failure, wrong-session or
illegal event bodies, ordering/token/item conflicts, SQLite contention
exhaustion, window writes, and terminal writes are fatal to that audit prefix.
They remain audit failures only: they never roll back or reinterpret filesystem
changes or ledger evidence. Replay reads retry only
SQLite `BUSY`/`LOCKED` within the existing bounded writer budget; exhaustion
and every non-retryable storage error remain fail-stop.

Observer cleanup occurs after durable finalization. A cleanup-only failure
therefore cannot rewrite persisted or live terminal truth. The pump retains an
internal degraded cleanup state, but that post-finalization state is not a
public session-health axis. A persistent dispatcher/store projection is
unrealized and must be defined and tested before activation.

A v5-valid event exceeding a deliberately stricter history
`max_event_bytes` is the single contained per-event failure. Its bounded
durable receipt degrades audit, later events and finalization continue, and
reopening/replay derives the same degraded result from durable rejection count.
Exact replay of its sequence and payload hash is idempotent; a changed hash is
fatal.

Finalization remains a two-party ownership decision. If the caller reaches its
cutoff before the pump owns finalization, both live and any late retained
terminal truth use `audit=degraded`. If the pump owns first, the caller waits
for the actual write result. There is no corrective second terminal or mutable
terminal history row.

## Policy Tuning And Scale Gate

The four `HistoryWindowPolicy` fields are the only tuning point. Do not change
them from anecdotal timing. [PERFORMANCE](PERFORMANCE.md#history-methods-and-observations) owns the
fixture, profile, collection statistics and historical observations.
`python -m tools performance history release --json build/history-release.json`
runs the full named fixture and applies these release criteria. The `smoke`
case checks a smaller diagnostic fixture and cannot close the release gate.

The release gates are at most three seconds for the 50-run summary; 500 ms p95
and one second maximum for either 256-row page; and no normal window commit at
or above the five-second audit-offer cutoff during a 100,000-event recording.
That recording must remain `audit=OK` and never exceed either pending bound.

Increasing a threshold trades crash exposure, memory, and write latency for
fewer transactions. Decreasing one does the reverse. The one-second maximum
age is a durability bound, not a debounce interval; continuous events must not
postpone it.

## Regression Contract

Automated coverage pins count, byte, age, pause, close, and finalization
flushes; durable oversized-event receipts and continued finalization; same- and
cross-window duplicate/conflict semantics; atomic visibility and rollback;
committed-prefix recovery; incomplete-versus-finalized visibility;
order/token conflicts; dense canonical item order across pause/resume; bounded
page limits and stable watermarks; receipt/link/hash/counter tamper detection;
fixed summary query count without event decoding; WAL reader visibility;
streamed CLI output; subscriber repair; finalization parity; and the relevant
query plans.

Current coverage proves exact event-v5-only persistence, canonical-envelope/
typed-projection agreement, immutable item recording facts, once-only full-
result finalization, the all-null-or-complete review-limit group, and bounded
rejection recovery. Shared event-shape and scalar boundary cases remain with
the owning [core](CORE.md) and [bridge](BRIDGE.md) authorities rather than
being cataloged here.

The structural sequence-admission test must continue to prove that adding an
event cannot iterate all prior hashes. Wall-clock timing is not an acceptable
CI assertion for that O(1) property.

## Focused history scale acceptance

Under the [reference profile](PERFORMANCE.md#reference-profile-and-collection), the
remaining history criteria are a 50-run summary over 1,000,000 retained items,
including a 100,000-item run, in at most 3 seconds; and a 256-row detail window in
500 ms p95 / 1 second maximum. These scoped Tier-2 targets remain separate from
query-boundedness proofs and are not the History page's acceptance.
[PERFORMANCE](PERFORMANCE.md#history-methods-and-observations) owns raw sample and
rerun-method recording for these criteria.
