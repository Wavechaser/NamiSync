# M2 Plan

This is M2's delivery record and register: what each finished checkpoint
shipped and who owns its behavior, the checkpoints still proposed, the work no
checkpoint owns, and the [specification](#feature-specification) of what is not
built. M2 started on 2026-11-23.

[FEATURES](FEATURES.md) owns product behavior and accepted future boundaries;
[ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) owns M2
direction. Accepted future outcomes remain binding; unrealized representation
and implementation recipes are reconsidered at first use under
[AGENTS](../AGENTS.md). M1's decisions, exclusions and unresolved observations
are in the archived [M1 register](obsolete/M1_REGISTER.md). This file was
condensed on 2026-12-25; `git show a1a3be01:docs/M2_PLAN.md` has every row's
full record.

## Checkpoint Register

**Work order (2026-12-25).** Segments A, G, S and B are closed. The user
opened Segment C and accepted C1 and C2 in order. C1 is underway. C2 waits
for C1's integrated gate. All other C, D and release rows remain proposed.
No fallback work was selected.

**Thesis** (user decision, 2026-11-21): M2 makes NamiSync lasting and legible.
What it did, what it knows and what it was doing survive time (restarts,
crashes, restores, retries and schema changes) without anything acting on stale
authority, and are shown to the user honestly. Items that serve neither half
ride along and never block M2.

M2 ends in a release (user decision, 2026-11-23), so databases written by
v0.1.0 must really migrate, and doing so is part of M2's exit gate.

### How The Register Works

- **Segments.** M2 is delivered in lettered segments, each with an aim, an
  entry condition, an exit condition and non-goals. Each foundation piece ships
  with its first real consumer, even a thin one, so that its contract is not
  designed for imagined needs.
- **Rows.** A proposed row names an outcome, its first consumer, what it
  depends on and what kind of gate closes it. That is a shape, not a
  specification: populations, tests, gates and stops are fixed when the user
  accepts the row, under [SCOPE](procedures/SCOPE.md). A row may be reordered
  within its dependencies or split (M2-B9a, M2-B9b), and an id is never reused
  once its row is accepted.
- **Status.** A row reads `- **M2-A1 Title** (status)`. Its status opens with
  one of three states and no other word:
  - `proposed`: every row until the user accepts it. It authorizes nothing.
  - `active, accepted YYYY-MM-DD`: from the user's acceptance until the row
    closes. A wait or hold is said after the date, not by another state.
  - `complete, YYYY-MM-DD`: set, with the closing date, by the commit that
    closes the row or records its delivery. The commit that completes a split
    row's last child completes its parent.

  `python -m tools.pages plan` warns about a row that breaks this.
- **Where requirements go.** A checkpoint's first commit moves the decisions it
  relies on from the feature specification into the owning documents and
  removes them here. Contracts several checkpoints share move into ARCHITECTURE
  or DATABASE at the start of the checkpoint that first implements them.
- **Completion.** At closure, a row's settled decisions, limits and accepted
  residuals move to the document that owns the behavior, its defects to
  [BUGS](BUGS.md) and its open items to the row that will own them or to
  [Unowned](#unowned). The row shrinks to what shipped, its commits and
  evidence, and a pointer to the owner. It keeps only what no other document
  can own.
- **Deferred work.** Recorded in the row that will own it and reviewed when that
  row is expanded, under [SCOPE](procedures/SCOPE.md#deferred-work).
- **Mechanism ledger.** Each segment keeps one: a line per recurrence pause,
  kept when rows condense, under
  [SCOPE](procedures/SCOPE.md#mechanism-ledger).
- **Set aside.** Items the user chose not to pursue are listed under
  [Set Aside](#set-aside). No row reviews them.
- **Workspace holds.** Worktrees, fixtures and folders kept across sessions are
  listed under [Workspace Holds](#workspace-holds) until released.
- **Ride-alongs.** Items outside the thesis become rows only when the user
  accepts them.

### Work between check-ins

**Proposal for C and D.** Agree on a short list of rows, their gates and
any fallback work together. Only the user accepts them. A proposed row,
an open bug or a gap in the schedule grants no authority.

- One coordinator assigns a fresh worker one accepted row or two adjacent
  rows with the same owners. For example, C1 and C2 can share a worker.
  Give C4 its own worker because it binds Execute to one admission.
  Review and close each row separately. Give the worker the starting commit,
  row, relevant owners, inherited findings, exclusions and gates. Keep
  feature work, bug fixes and consolidation in separate threads. Only one
  thread writes the checkout at a time.
- Before advancing, check the integrated commit, review findings and gates
  against the register. A fresh reviewer can read the change without the
  builder's reasoning. A thread change never resets a review round or a
  recurrence count. Use [HANDOFF](HANDOFF.md) for resumption and this
  register for decisions. After a disconnect, check the branch, current
  writer and uncommitted work before assigning anything again.
- If a decision blocks a row, preserve it under [SCOPE](procedures/SCOPE.md).
  Report the decision, consequence, recommendation and what can still run.
  Choose an independent accepted feature first, then an explicitly accepted
  fallback. Mandatory stops end the whole run. With nothing eligible, wait.
- **Candidates only.** A consolidation study could trace which consumers
  independently infer scan coverage before C4. Its output is a removal
  proposal with the behavior that would disprove it. Any refactor needs
  separate acceptance and must finish before dependent verification.
  [BUG-0378](BUGS.md#bug-0378) and [BUG-0469](BUGS.md#bug-0469) are separate
  candidates for focused fixes. The [long-path display issue](#unowned)
  could use the existing Presets treatment. Leave [Set Aside](#set-aside)
  and unselected deferrals alone.

### Segment A — Safe To Change The Databases

- **Aim:** released data survives schema changes, development cannot casually
  damage live data, and the foundations B and C build on exist. **Non-goals:**
  the History and Data pages (B); anything surviving a restart (C).
- **Closed** (2026-12-06, at `60b5b617`). v0.1.0 fixture databases migrate,
  maintenance refuses under any writer, progress and the held state are core
  contracts, and Plan and Inventory share one review surface. The migration
  rehearsal on a copy of real data belongs to M2-R1. The hold reason never got
  a type: the predecessor wait it served is
  [deferred](#unowned). Task history is in
  [CHANGELOG](../CHANGELOG.md) "M2 Segment A".

Checkpoints:

- **M2-A1 Live-data guard** (complete, 2026-11-24; `9bb58fa9`). Source-tree
  work cannot change the live databases without an explicit path, and a test
  that tries fails. [TESTS](TESTS.md#live-data-guard) and
  [COMMANDLINE](COMMANDLINE.md) own the behavior.
- **M2-A2 Spikes** (complete, 2026-11-24; `114c9c26` to `4622327e`). Framing,
  drop paths, notification, volume queries and Stop timing were checked live;
  results and unchecked cases (UNC drops, a cold scan of a sleeping disk, USB
  standby) are in the [feature specification](#feature-specification).
  Evidence [EV-0040](../evidence/EV-0040/README.md) to
  [EV-0044](../evidence/EV-0044/README.md).
- **M2-A3 Maintenance claim and schema migration** (complete, 2026-11-25;
  `60b43078` to `880c3ad7`). v0.1.0 databases migrate with a verified backup,
  or are refused. [DATABASE](DATABASE.md#schema-evolution) owns the behavior
  and its limits. Evidence [EV-0045](../evidence/EV-0045/README.md).
- **M2-A4 Maintenance commands** (complete, 2026-11-25; `650110fd` to
  `1c940e60`, closed 2026-11-27). Check, backup and restore run from the CLI;
  restore issues a new ledger instance that waiting work is checked against.
  [DATABASE](DATABASE.md#data-protection) owns the behavior.
  - Open: [BUG-0320](BUGS.md#bug-0320), cold validation beside a live writer,
    and [BUG-0321](BUGS.md#bug-0321), nested custom database paths.
- **M2-A5 Session progress and hold reason** (complete, 2026-11-27;
  `46c461a5` to `222b89b7`). Pause all and Resume all; a held session is
  `PAUSED` with no start time. [CORE](CORE.md) and
  [DISPATCHER](DISPATCHER.md) own the behavior.
- **M2-A6a Shared review chrome** (complete, 2026-11-29; `bca696eb` to
  `31b255a3`). Plan and Inventory build their chrome through one review
  surface. [DESKTOP_UI](DESKTOP_UI.md) owns it.
- **M2-A6b One windowed row substrate** (complete, 2026-11-29; `f7b01073` to
  `a2d46917`). Plan and Inventory rows come from one table component
  ([DESKTOP_UI](DESKTOP_UI.md#review-viewport-focus-and-navigation)).
  Evidence [EV-0050](../evidence/EV-0050/README.md).
- **M2-A7 One table component** (complete, 2026-12-02; `196dd6ac` to
  `15e401f4`). Setup's tables use the same component; no native table remains
  ([DESKTOP_UI](DESKTOP_UI.md#recent-pairs-and-batches)).
  - Accepted residual: the static no-native-table check does not see dynamic
    tag names, `insertRow` or `display: table`.
- **M2-A8 Physical-disk scheduling** (complete, 2026-11-27; `4e80056d` to
  `35bf01d2`). Sessions sharing a spinning disk run one at a time.
  [CORE](CORE.md), [DISPATCHER](DISPATCHER.md) and
  [WORKFLOWS](WORKFLOWS.md) own the behavior and limits. Evidence
  [EV-0046](../evidence/EV-0046/README.md).
- **M2-A9 Capacity decision** (complete, 2026-12-03; `60076534` to
  `a6f8866d`). The task bound is 128 and reviews load on selection.
  [INTERFACES](INTERFACES.md#task-lifecycle-ownership) and
  [BRIDGE](BRIDGE.md) own the counts,
  [PERFORMANCE](PERFORMANCE.md#task-capacity--2026-12-02) the measurements.
  Evidence [EV-0051](../evidence/EV-0051/README.md) and
  [EV-0052](../evidence/EV-0052/README.md).
  - Accepted residuals: a start answered "frozen" followed by a failed reread
    can leave selection editable until rail adoption (CLI non-task start only;
    not rechecked since Segment S). A refused batch row shows the full-rail
    text only as tooltip and accessible description. The inventory-capacity
    message does not name Rebaseline. "Close a finished task" cannot be
    followed when every task is live or queued.
- **M2-A9a Plan derivation scaling** (complete, 2026-12-02; `f654c6a2` to
  `4b25873f`). Planning derivation stays near linear with unchanged plans.
  [PLANNER](PLANNER.md) owns the bounds. Evidence
  [EV-0051](../evidence/EV-0051/README.md).
- **M2-A9b Quarantine scaling** (complete, 2026-12-02; `e0e28571` to
  `c46c5f9b`). Quarantine derivation walks ancestors, not all pairs
  ([PLANNER](PLANNER.md)).
- **M2-A9c Planner record and collision fixes** (complete, 2026-12-02;
  `cf092326` to `f3be0f50`). Every known planner quirk fixed
  ([PLANNER](PLANNER.md)).
- **M2-A9d NTFS path-key fold** (complete, 2026-12-02; `c35707d9`). Path keys
  fold as NTFS does ([CORE](CORE.md)), and migration rekeys old ledgers
  ([DATABASE](DATABASE.md#path-keys-of-a-v010-ledger)).
- **M2-A9e Plan review from scan evidence** (complete, 2026-12-03; `5e466e63`
  to `a3051a1f`). Review judges from the scans and re-observes only run-level
  facts ([PREFLIGHT](PREFLIGHT.md#repetition-and-freshness)). Evidence
  [EV-0053](../evidence/EV-0053/README.md).
  - Accepted residuals: the over-long path refusal prints the whole path
    without "at"; "Phase: execution-preflight" prints on the prompt line;
    review shows NFC and NFD twins alike; desktop inventory detail reads
    "Unsupported reason: unknown_type" for unrepresentable entries.
- **M2-A10 Task lifecycle on the wire** (complete, 2026-11-29; `d9b11559` to
  `3e72b2d1`). Snapshots carry the session's lifecycle
  ([BRIDGE](BRIDGE.md#authoritative-task-snapshots)). Evidence
  [EV-0047](../evidence/EV-0047/README.md).
- **M2-A11 Post-A6 bugfix and lifecycle consolidation** (complete,
  2026-11-30; `9fa08a4a` to `ae890575`, corrections 2026-12-02). Review
  return, recovery and keyboard travel corrections
  ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-A12 Test organization** (complete, 2026-12-01; `b35b7152` to
  `aecdacef`). Tests live under primary departments
  ([TESTS](TESTS.md)). Evidence [EV-0048](../evidence/EV-0048/README.md) and
  [EV-0049](../evidence/EV-0049/README.md).
- **M2-A13 Ownership consolidation** (complete, 2026-12-06; `e1fd401a` to
  `cdf111d8`). Each fact behind Segment A's recurrence pauses got one owner.
  - **M2-A13a Desktop adapter** (complete, 2026-12-04; `e1fd401a` to
    `df5b8d96`). One owner for task existence, starts and drop order
    ([INTERFACES](INTERFACES.md#task-lifecycle-ownership)). Evidence
    [EV-0054](../evidence/EV-0054/README.md).
    - Accepted residuals: a same-command retry attaching after the first
      claim was released but before its response completes gets
      `internal_error`; in a failed start's deferred cleanup a Refresh or
      integrity start on an ineligible task gets `command_conflict`, not
      `task_unavailable`; the service's unlocked dict reads stayed.
  - **M2-A13b Frontend task record** (complete, 2026-12-04; `b0162e41` to
    `c5c0677c`). One task record with read accessors, and messages stored as
    causes worded in one place ([DESKTOP_UI](DESKTOP_UI.md)).
  - **M2-A13c Shared review flows** (complete, 2026-12-06; `04c5846f` to
    `cdf111d8`). Plan and Inventory share one read, detail and view-change
    flow ([PRESENTATION](PRESENTATION.md), [DESKTOP_UI](DESKTOP_UI.md)).

Mechanism ledger (Segment A, closed; under
[SCOPE](procedures/SCOPE.md#mechanism-ledger); the acceptance test dates from
2026-12-03):

| Pause | Row | Mechanism | Record | Acceptance test |
| --- | --- | --- | --- | --- |
| 2026-11-25 | A4 | A schema stamp rule built wider than the migration policy | `ed4c85e3` | not yet in force |
| 2026-11-28 | A5 | A failure settled outside the owner of the broken invariant | [BUG-0327](BUGS.md#bug-0327) | not yet in force |
| 2026-11-29 | A6a | A direction naming a control the page does not offer | [BUG-0335](BUGS.md#bug-0335) | not yet in force |
| 2026-11-29 | A6b | Focus and keyboard travel decided per page | A6b row | not yet in force |
| 2026-12-02 | A9 | A fact kept in several places, each copy outliving it | [BUG-0341](BUGS.md#bug-0341) | not yet in force |
| 2026-12-03 | A9 | The same | [BUG-0342](BUGS.md#bug-0342) | not yet in force |
| 2026-12-03 | A9e | Review trusting scan evidence the scanner does not record | [BUG-0358](BUGS.md#bug-0358), [BUG-0359](BUGS.md#bug-0359) | met |
| 2026-12-04 | A13b | A fact kept in several places (execution existence after a Verify move) | B9's inherited item | waived, later verified in S4 |
| 2026-12-05 | A13c | A fact kept in several places (who starts and settles a review read) | [BUG-0337](BUGS.md#bug-0337) | met |
| 2026-12-06 | A13c | A fact kept in several places (a pending marker another flow retires) | [BUG-0336](BUGS.md#bug-0336) | met |

### Segment B — See And Act On What Happened

- **Aim:** the user can see what NamiSync did and knows, manage its data, retry
  or change a task in place, and act on many tasks at once.
- **Exit:** the History and Data pages, run notes, maintenance in the
  desktop, in-place retry and Edit setup, the recorded queue contract,
  rail actions and CLI parity's decided parts. Nothing survives a restart
  beyond M1's behavior; that is Segment C.
- **State.** Every row was complete on 2026-12-24. The user confirmed
  segment closure on 2026-12-25.
- **Old ids:** records from before 2026-12-13 use old B1 for B6 (History), B2 for
  B8 (queue), B4 for B11 (annotations), B5 for B9 (retry), B6 for B10 (rail
  actions), B7 for B12 (CLI parity) and B8 for B13 (presets). B3 kept its id;
  today's B1, B2, B4, B5, B7 and B14 are new rows.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)):

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| carried from A | A6a, A9, A13b, A13c | A fact kept in several places, each copy outliving it | desktop page and adapter | six pauses in Segment A's ledger | S4 closed the Verify move; S5 removed the action-name lifetime rules |
| 2026-12-14 | B12b, B12c | Whether two paths name the same place is decided by comparing spellings, not by the owner of that identity | CLI path admission, database placement | `1bed0da7`, `1de3e38d`, `96ca249d` | met at the migrated sites (B16); elsewhere a drift guard with named residuals |
| 2026-12-14 | B5 | The row a list marks current and the row its next key acts from are decided apart | shared table | `590d5af1`, `60338fb7`, `00a11ce0` | not met in B5; met under B15 (2026-12-15) |
| 2026-12-15 | B12d, B12e | A typed refusal reaches the command line through a broad or mismatched handler, so its reason, exit or guidance misdescribes what happened | CLI error presentation | `128f88a1` | met by B17, with a drift guard |
| 2026-12-15 | B15 | A mark that the user scrolled ends at the first scroll event, not with the user's gesture | shared table | BUG-0380, BUG-0390, BUG-0392; `32da37da` | met in the final round |
| 2026-12-15 | B15 checkpoint review | Further instances of the B5 and receipt lines: a rebuilt list loses its active row, a keyboard step stops with no message | review pages and highlight runs | `a5ccb2f2`, `15c38c21` | met |
| 2026-12-15 | B13 checkpoint review | A card's status line outlives what it was said for, and a failure is described by another cause | presets cards | BUG-0403, BUG-0404; `c61219e2` | not met; closed 2026-12-16 under the user's rule with its gaps recorded, both since fixed |
| 2026-12-15 | B15 | A retired highlight receipt counts as a run's base only in named cases | review highlight runs | BUG-0386, BUG-0395; `d48ba096` | met |
| 2026-12-18 | B7 checkpoint review | A run's outcome is held by the views of its current session, so a later session or sibling view drops it while it is still true | integrity page, Plan review, rail | `cc1f0dc2`, `eae121a8` | met |
| 2026-12-19 | B3a checkpoint review | A statement about a past event is derived from the ledger's present state, so a later event makes it false | History and command-line wording | BUG-0437; `fe0a3703` | met |
| 2026-12-19 | B3a checkpoint review | An optional dependency is admitted through a gate that requires it, or found unusable only after the work | command-line forget and purge, History's start check | BUG-0436; `fe0a3703` | met after a second decision |
| 2026-12-20 | B3b | Guidance names a step that does not address the condition, or is unsafe where it is read | database maintenance and History guidance | `4f616f06`, `75e09fe0`; [BUG-0446](BUGS.md#bug-0446) | met by B23; BUG-0446, an older instance, is open |
| 2026-12-20 | B3b | A location id read from one ledger is used against the ledger that replaced it | Setup, its queued pairs and folder admission | `a32ecc7d`; BUG-0460, BUG-0461 | met for a restore in the same window; B22 covers other processes |
| 2026-12-22 | B3c | After an interrupted replacement, a missing main is treated as an empty or new database and the original kept beside it is left out | database checks, locations, History and startup | BUG-0454, BUG-0455, BUG-0456; `a24f3d5b` | not applied; the instances were fixed together by the user's decision |

Checkpoints:

- **M2-B1 Window framing** (complete, 2026-12-14; `4b86a01a`). With Mica, the page
  extends into the native caption area and its header is the drag strip;
  without it the window keeps the stock caption.
  [DESKTOP_UI](DESKTOP_UI.md#window-frame) and
  [INTERFACES](INTERFACES.md#window-frame) own the contract. Evidence EV-0056; spike
  EV-0040 to EV-0044. Open: [BUG-0362](BUGS.md#bug-0362).
- **M2-B2 Overlay scrollbar spike** (complete, 2026-12-13; `b283872b`). Found what
  native Fluent overlay scrollbars would cost; not adopted. Adopting them needs a
  row of its own. The finding is in the
  [feature specification](#feature-specification), "Native Fluent overlay
  scrollbars". Evidence EV-0055.
- **M2-B3 Data page** (complete, 2026-12-23; split into B3a to B3c).
- **M2-B3a Data page and locations** (complete, 2026-12-20; `fbc6438b` to
  `fe0a3703`). Lists the ledger's locations with their counts, and purges or
  forgets one after a counted confirmation, from the desktop and the command line.
  [DATABASE](DATABASE.md#forget), [DESKTOP_UI](DESKTOP_UI.md#locations-and-database)
  and [HISTORY](HISTORY.md#incomplete-runs) own the behavior.
- **M2-B3b Maintenance in the desktop** (complete, 2026-12-20; `7cfd797b` to
  `ef494f6e`). Checks, backs up and restores both databases from the Database page,
  with the databases open. A ledger restore refuses while the window holds
  anything read from the ledger. [DATABASE](DATABASE.md#data-protection) and
  [DESKTOP_UI](DESKTOP_UI.md#locations-and-database) own the behavior. Open:
  [BUG-0446](BUGS.md#bug-0446).
- **M2-B3c History pruning and archive-and-reset** (complete, 2026-12-23;
  `ece84e83` to `aaf12c73`). Prunes old file details in two stages, by hand or
  automatically in the desktop, and archives and resets either database from the
  command line. [HISTORY](HISTORY.md#pruning),
  [DATABASE](DATABASE.md#data-protection) and
  [COMMANDLINE](COMMANDLINE.md#maintenance-commands) own the behavior. Open:
  [BUG-0457](BUGS.md#bug-0457).
- **M2-B4 Title selector and page navigation** (complete, 2026-12-14; `bd40ee97`
  to `43e037be`). One owner of page and task navigation, the function selector in
  the title strip, reviews that reopen where they were left, and the development
  badge. [DESKTOP_UI](DESKTOP_UI.md#navigation) owns the behavior. Evidence EV-0057.
  Open: [BUG-0363](BUGS.md#bug-0363), [BUG-0364](BUGS.md#bug-0364).
- **M2-B5 Table keyboard and focus** (complete, 2026-12-15; `da882651` to
  `590d5af1`). Settled the shared table's keyboard, focus, row menu and stripe
  rules before History added a table; B15 finished the active row.
  [DESKTOP_UI](DESKTOP_UI.md) owns the rules. Evidence EV-0058.
- **M2-B6 History page** (complete, 2026-12-19; `e0c11fce` to `342d117a`). Lists
  runs by activity and date, pages one run's items, and opens a sync run's folders
  in a new task. [DESKTOP_UI](DESKTOP_UI.md#history-page) and
  [BRIDGE](BRIDGE.md#history-values) own the behavior.
- **M2-B7 Integrity run status** (complete, 2026-12-18; `c271212f` to `eae121a8`).
  The integrity page and the rail show rate, time remaining, recording warnings
  and unrecorded results as Sync's review does, and one statement words every
  ended run. [DESKTOP_UI](DESKTOP_UI.md#inventory-review-and-stored-evidence) and
  [BRIDGE](BRIDGE.md#authoritative-task-snapshots) own the behavior. Open:
  [BUG-0434](BUGS.md#bug-0434).
- **M2-B8 Queue ownership and policy** (complete, 2026-12-18; `566d8a8c` to
  `e883be1e`). Recorded the queue contract; documentation only.
  [ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) and
  [DISPATCHER](DISPATCHER.md#holds-and-waits) own it. Segment C builds the rest.
- **M2-B9 Same-task retry and Edit setup** (complete, 2026-12-24; `41a30096` to
  `57fae2d6`). A finished task can be started again in its own rail position, as
  it was or with an edited setup. The host decides whether and how.
  [DESKTOP_UI](DESKTOP_UI.md#starting-a-task-again) owns the offers and wording,
  [INTERFACES](INTERFACES.md#replacing-a-task) the replacement. A paused run is
  not replaced ([deferred](#unowned)). Open:
  [BUG-0477](BUGS.md#bug-0477) and [BUG-0478](BUGS.md#bug-0478).
- **M2-B9a Admitted bindings and Edit setup** (complete, 2026-12-23;
  `41a30096`). A task keeps the identity of its admitted folders and its
  options, and opens them as a draft
  ([DESKTOP_UI](DESKTOP_UI.md#edit-setup)). Open: [BUG-0474](BUGS.md#bug-0474).
- **M2-B9b Retry and ordinary replacement** (complete, 2026-12-23; `daceaec8`
  to `4624da02`). Retry or a started draft replaces the task through one
  command. The last of the 128 task slots is reserved for it, and the new task
  links to the previous run in History.
- **M2-B9c Verification retry** (complete, 2026-12-23; `4339ebd9`). A check is
  run again as a new session of the same task, also after one that recorded no
  scan. Open: [BUG-0475](BUGS.md#bug-0475).
- **M2-B9d Replace held and queued work** (complete, 2026-12-24; `6c2a74b3`).
  Closed on two steps: Cancel execution, then Retry or Edit setup. The one-step
  form is [deferred](#unowned). Open:
  [BUG-0476](BUGS.md#bug-0476).
- **M2-B10 Rail actions** (complete, 2026-12-24; `2befcd5c` to `2e54be3d`).
  Tasks can be stopped, filtered and closed from the rail.
  [DESKTOP_UI](DESKTOP_UI.md#shell-layout-and-settings) owns the rail.
- **M2-B10a Stop checking, scanning and planning** (complete, 2026-12-23;
  `2befcd5c`). A folder check, scan or planning can be canceled with the task
  left open ([DESKTOP_UI](DESKTOP_UI.md#live-execution-controls)). Latency is in
  [PERFORMANCE](PERFORMANCE.md#cancel-to-custody-release--2026-12-23).
- **M2-B10b Rail groups, filtering and guidance** (complete, 2026-12-24;
  `7e251022` to `d7991556`). Each task is in one of five groups that follow its
  card's color, and the rail filters by them. A finding stays on the card until
  a later run answers it ([DESKTOP_UI](DESKTOP_UI.md#findings-that-stand)).
- **M2-B10c Stop all and terminal releases** (complete, 2026-12-24; `0952ee72`
  to `b179c0e7`). Stop all pauses first, then asks, then cancels every live
  session in one host operation ([DISPATCHER](DISPATCHER.md)). A pair batch
  halts with it, and releases are paced so that a full rail ends without a
  manual Retry ([BRIDGE](BRIDGE.md)).
- **M2-B10d Close finished tasks** (complete, 2026-12-24; `1963fc31` to
  `2e54be3d`). One dialog closes finished tasks. The host rechecks each task and
  keeps any it doubts ([INTERFACES](INTERFACES.md#closing-several-tasks)). What
  a canceled check owes is [Unowned](#unowned). Open:
  [BUG-0483](BUGS.md#bug-0483), [BUG-0484](BUGS.md#bug-0484),
  [BUG-0488](BUGS.md#bug-0488) and [BUG-0489](BUGS.md#bug-0489).
- **M2-B11 Task annotations** (complete, 2026-12-23; `bc4ae4fe` to `8dc500ec`).
  A run in History can carry one plain-text note. [HISTORY](HISTORY.md#notes)
  owns the store, [DESKTOP_UI](DESKTOP_UI.md#run-note) the editor. The run list
  can show notes later. A generic annotation framework, a live task editor, note
  search and lineage UI are not planned here. Open:
  [BUG-0470](BUGS.md#bug-0470) and [BUG-0471](BUGS.md#bug-0471).
- **M2-B12 CLI parity** (complete, 2026-12-15; `ef35014c` to `d4d67df6`). The
  command line gains the desktop's commit, selection, verify and ledger actions,
  and machine output. [COMMANDLINE](COMMANDLINE.md) owns it. Open:
  [BUG-0370](BUGS.md#bug-0370) to [BUG-0375](BUGS.md#bug-0375).
- **M2-B12a Commit tokens** (complete, 2026-12-14; `ef35014c`). A reviewed plan
  is committed by a token that matches only that plan, selection and ledger
  ([COMMANDLINE](COMMANDLINE.md#commit-tokens)).
- **M2-B12b Run-scoped verify** (complete, 2026-12-14; `1bed0da7`).
  `verify --run` checks exactly the files a run copied, or refuses with the
  reason ([COMMANDLINE](COMMANDLINE.md#run-scoped-verify)).
- **M2-B12c Machine output and agent review** (complete, 2026-12-14;
  `c98303da`). `--json` gives one result object for every command, and a sync
  review can write all its operations to a file
  ([COMMANDLINE](COMMANDLINE.md#machine-output)). Open:
  [BUG-0367](BUGS.md#bug-0367).
- **M2-B12d Selection and per-run options** (complete, 2026-12-14; `47ee91aa`).
  Operations and plan options are chosen for one run and never saved
  ([COMMANDLINE](COMMANDLINE.md#selection-and-per-run-options)).
- **M2-B12e Ledger commands** (complete, 2026-12-15; `fc7d2b05` to `86394c39`).
  Settings, recents, missing files, inventory without a rescan and filtered
  History ([COMMANDLINE](COMMANDLINE.md#ledger-commands)). Left out by decision:
  [BUG-0365](BUGS.md#bug-0365).
- **M2-B13 Presets and the user config file** (complete, 2026-12-16; `d9e89c4a`
  to `349d4c5e`). Named setups live in their own file beside `settings.json`,
  outside the ledger and History. Evidence
  [EV-0060](../evidence/EV-0060/README.md). Updating a preset in place is
  [deferred](#unowned). Open: [BUG-0398](BUGS.md#bug-0398).
- **M2-B13a Presets file and commands** (complete, 2026-12-15; `d9e89c4a`).
  [DATABASE](DATABASE.md#presets-store) owns the file, its versions, backup and
  recovery, [BRIDGE](BRIDGE.md#preset-values) the commands. Open:
  [BUG-0378](BUGS.md#bug-0378).
- **M2-B13b Presets UI** (complete, 2026-12-16; `b5520504` to `d4c3d87c`). Setup's
  Presets card applies, saves, renames, deletes and recovers
  ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-B14 High contrast pass** (complete, 2026-12-22; `66d13697` to
  `951a2132`). Review rows show hover, highlight and the active row in forced
  colors ([DESKTOP_UI](DESKTOP_UI.md#highlighting-details-and-confirmation)).
  The user accepted a preview and WebView2 checks in place of the gate on a real
  Windows contrast theme. No OS theme transition was tested.
- **M2-B15 Table travel origin** (complete, 2026-12-15; `32da37da` to
  `15c38c21`). The row a list marks active is the row its next key acts from.
  [DESKTOP_UI](DESKTOP_UI.md#review-viewport-focus-and-navigation) and
  [PRESENTATION](PRESENTATION.md#search-filters-sorting-and-follow) own the
  rules. Evidence [EV-0059](../evidence/EV-0059/README.md). PageUp and PageDown
  travel was left out.
- **Row numbers M2-B16 to M2-B18** were M2-B15 to M2-B17 on the B12/B13
  branch until 2026-12-15, renumbered before merging `milestone2`, whose
  M2-B15 is Table travel origin. Commit messages and evidence written before
  the renumbering keep the old numbers: B15 is now B16, B16 is B17, B17 is
  B18.
- **M2-B16 Path identity owner** (complete, 2026-12-14; `96ca249d`).
  `core/place_identity.py` alone decides whether two paths name one place
  ([DATABASE](DATABASE.md#implemented-foundation)). The spelling checks that
  remain are listed in [DEFENSE](DEFENSE.md#253-guard-family-dispositions).
- **M2-B17 CLI error owner** (complete, 2026-12-15; `128f88a1`). One table gives
  each typed error its exit, reason and guidance
  ([COMMANDLINE](COMMANDLINE.md#output-and-exit-status)).
- **M2-B18 Settings file replace under readers** (complete, 2026-12-15;
  `6f83fb30`). Settings reads and saves in other processes no longer fail each
  other on NTFS ([DATABASE](DATABASE.md#implemented-foundation)).
- **M2-B19 Folder choice table under applies** (complete, 2026-12-16;
  `3eb26b63`). Applying presets no longer evicts another task's checked folders,
  and a lapsed choice names the folder to choose again
  ([BRIDGE](BRIDGE.md#slot-lifetime)).
- **M2-B21 Staged migration and ledger indexes** (complete, 2026-12-19; `97f6bc57`
  to `e75a4d13`). Migration runs in steps from any supported version, restore
  accepts older backups, ledger v6 adds the indexes that keep forget and purge
  linear, and the window opens before database work with a startup notice.
  [DATABASE](DATABASE.md#schema-evolution) and
  [INTERFACES](INTERFACES.md#logging-and-host-startup) own the behavior. Evidence
  EV-0065.
- **M2-B22 Ledger references across a restore** (complete, 2026-12-23; `2876cee4`
  to `dd57b77f`). An action that uses a ledger id read before another process
  restored the ledger refuses instead of reaching another file or folder.
  [DATABASE](DATABASE.md#ledger-instance-and-ids) owns the rule. Open:
  [BUG-0462](BUGS.md#bug-0462), [BUG-0463](BUGS.md#bug-0463),
  [BUG-0465](BUGS.md#bug-0465), [BUG-0467](BUGS.md#bug-0467),
  [BUG-0468](BUGS.md#bug-0468), [BUG-0469](BUGS.md#bug-0469).
  - The user ranks this kind of defect below executing an invalid plan but still
    meaningful, because a record attached to another folder's files makes the
    evidence untrustworthy.
- **M2-B23 One owner for database guidance** (complete, 2026-12-20; `a9a5779c` to
  `75e09fe0`). One module words the next step after a database or History problem,
  once for the command line and once for the desktop, so no printed command acts
  on another pair. [INTERFACES](INTERFACES.md#database-guidance) owns it. Open:
  [BUG-0441](BUGS.md#bug-0441).

### Segment G — GUI Polish

Made existing desktop work easier to find and inspect.

- **M2-G1 History and Data** (complete, 2026-12-20; `d92ca839` to `08cacba6`).
  One entrance to History, Locations and Database
  ([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)).
- **M2-G2 Keyboard navigation** (complete, 2026-12-21; `49afd5df`). One Tab
  stop for each table's row actions
  ([DESKTOP_UI](DESKTOP_UI.md#recent-pairs-and-batches)).
- **M2-G3 Volume identity** (complete, 2026-12-21; `3560f4a8`). Locations
  shows the volume label and serial
  ([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)).
- **M2-G4 Record pages** (complete, 2026-12-21; `134c6643`). Card layout and
  tree resize controls ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G5 Database icons** (complete, 2026-12-21; `444d09c4`). Database
  entrance icon ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G6 Preset editing** (complete, 2026-12-21; `60f81be5`). In-place edit
  with armed Delete ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-G7 Inline creation and feedback** (complete, 2026-12-21; `78534683`).
  Presets save inline ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-G8 Saved ordering** (complete, 2026-12-21; `a0059f39`). A preset moves
  within its type ([BRIDGE](BRIDGE.md#preset-values)).
- **M2-G9 Edit handles** (complete, 2026-12-21; `25211ee7` to `63bfd1f5`).
  Drag or keyboard reordering ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-G10 Clear buttons** (complete, 2026-12-21; `803a1f3f`). Shared clear
  button states ([DESKTOP_UI](DESKTOP_UI.md#clear-buttons)).
- **M2-G11 Volume identity** (complete, 2026-12-21; `3ec591c3` to
  `ffcca25e`). Presets carry saved serials and labels
  ([BRIDGE](BRIDGE.md#preset-values)).
- **M2-G12 Preset presentation** (complete, 2026-12-21; `75fb13ea`). Volume
  paths beside Sync indicators ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-G13 Gallery header** (complete, 2026-12-21; `33efc9bf`). Controls wrap
  below the caption strip.
- **M2-G14 Volume badges and checksums** (complete, 2026-12-21; `421b0ea6`).
  Serial badges and monospace checksums ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G15 Active indicators** (complete, 2026-12-21; `41a580d3`). Filled
  artwork for active settings ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G16 Preset table** (complete, 2026-12-21; `ebd09ffd` to `fcc2ffb8`).
  Empty slots and wrapped names ([DESKTOP_UI](DESKTOP_UI.md#presets)).
- **M2-G17 Calendar preview** (complete, 2026-12-21; `28a3a389` to
  `06d066b0`). The gallery exercises the calendar.
- **M2-G18 History calendar** (complete, 2026-12-21; `96e0b68b`). History
  filters by whole local dates
  ([DESKTOP_UI](DESKTOP_UI.md#history-page)).
- **M2-G19 History and Data controls** (complete, 2026-12-21; `b375bc23`).
  Several activity filters apply before paging
  ([DESKTOP_UI](DESKTOP_UI.md#history-page)).
- **M2-G20 Gallery layout** (complete, 2026-12-21; `3ddf1d1a`). Responsive
  gallery grids.
- **M2-G21 Setup selectors** (complete, 2026-12-22; `844e970a`). Editable Setup
  has its own Sync and Integrity selector ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G22 Location search** (complete, 2026-12-22; `eec33035` to `584f1a44`).
  Locations searches paths and volumes before paging
  ([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)).
- **M2-G23 Inline progress** (complete, 2026-12-22; `e2311de2`). Inline bars
  use the shared progress painter ([DESKTOP_UI](DESKTOP_UI.md)).
- **M2-G24 Gallery controls** (complete, 2026-12-22; `1dd6a8fc`). Interactive
  selector and calendars in the gallery.

### Segment S — Simplify The Desktop

- **Aim.** Decide each fact once. Remove competing decisions, redundant copies
  and the work needed to keep them in step.
- **Closed** on 2026-12-20. It ran in three passes: S1 to S9 consolidated
  ownership, S10 to S18 removed behaviors and test coupling that had no
  independent value, and S19 to S31 shared test setup, simplified maintenance
  and added single-file cleanup.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)). No
mechanism was open at close.

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| carried through B | A13b, A13c | Copies of the same fact expire independently | execution and review | A's Verify waiver and pending-action residual | A13b closed in S4. A13c closed in S5 |
| 2026-12-17 | S9 | Native steps continue after the child reports failure | headed tests | BUG-0423 and BUG-0425 | Reviewed after the pause. A child failure during enumeration stops both picker steps |
| 2026-12-18 | S19 | Isolated test drivers stage incomplete module graphs | browser tests | S19 | Reviewed shared staging before correction. The forced mismatch and instrumented settlement are reached |

- **M2-S1 Proportionate review** (complete, 2026-12-16; `6d520b16`). Recurrence
  counts and acceptance follow the consequence of a defect.
  [SCOPE](procedures/SCOPE.md#recurrence-pause) owns the rules.
- **M2-S2 Desktop responsibilities and import law** (complete, 2026-12-16;
  `fc2cd6bf`). A static test enforces the page modules' import directions,
  with no exceptions left after S8.
  [ARCHITECTURE](ARCHITECTURE.md#13-desktop-module-direction) owns the
  directions and [INTERFACES](INTERFACES.md#desktop-ownership-traces) the
  traces.
- **M2-S3 Execution admission and settlement** (complete, 2026-12-16;
  `371696a1` to `4e7938fd`). Direct and desktop starts share one admission and
  settlement, and an execution keeps its identity through Verify and release.
  [INTERFACES](INTERFACES.md#desktop-ownership-traces) owns it.
- **M2-S4 Task observations and command attempts** (complete, 2026-12-16;
  `e7b35034` to `e3ee8c47`). Task observations are read-only, and each start,
  control, release and Close belongs to its task's attempt. An unconfirmed
  Execute settles from the task list.
  [INTERFACES](INTERFACES.md#desktop-ownership-traces) owns it.
- **M2-S5 Review reads and actions** (complete, 2026-12-16; `d89adbf2`,
  `c10d5064`). Review holds derive from command attempts, and a refused Close
  keeps read demand and search text.
  [PRESENTATION](PRESENTATION.md#desktop-projection-lifetimes) owns it.
- **M2-S6 Table intent and reviewed selection** (complete, 2026-12-16;
  `68c7f0ab`, `40e18266`). A checkbox acts only on the admitted row and its
  matching summary; a changed highlight asks for a new choice.
  [PRESENTATION](PRESENTATION.md#views-windows-and-selection) owns it.
- **M2-S7 Setup and preset actions** (complete, 2026-12-16; `cf6e2dff`,
  `4589babf`). One owner writes presets, and a late answer reaches only the
  editor and draft that asked.
  [INTERFACES](INTERFACES.md#desktop-ownership-traces) and
  [DESKTOP_UI](DESKTOP_UI.md#presets) own it. Evidence: EV-0061.
- **M2-S8 Shell cutover** (complete, 2026-12-16; `4394bc09` to `963fa1b3`).
  Settings, Setup, review, task and startup decisions moved out of `app.js` to
  command modules, each with one owner.
  [INTERFACES](INTERFACES.md#desktop-ownership-traces) lists them.
- **M2-S9 Test simplification and first pass close** (complete, 2026-12-17;
  `0c2a5e64` to `0ba8035f`). Live behavior checks replaced source inventories.
  The first pass met its required size reductions.
  [TESTS](TESTS.md#browser-witnesses) owns the witnesses.
- **M2-S10 Cached lazy review loading** (complete, 2026-12-17; `105551a7` to
  `bbdf9c19`). Only the visible review reads. A return reuses a confirmed window
  and rereads evidence that can have changed.
  [PRESENTATION](PRESENTATION.md#desktop-projection-lifetimes) owns it.
- **M2-S11 Best-effort automatic Follow** (complete, 2026-12-17; `06043f66`). A
  busy or obsolete automatic jump is dropped without a successor; explicit Go is
  unaffected. [DESKTOP_UI](DESKTOP_UI.md#sorting-and-automatic-follow) owns it.
- **M2-S12 Local travel and staged ranges** (complete, 2026-12-17; `eb0209a6`,
  `788fea4c`). Plain travel and highlight are local to the page; only ranges use
  the host. [PRESENTATION](PRESENTATION.md#views-windows-and-selection) owns it.
- **M2-S13 Preset feedback and advisory availability** (complete, 2026-12-17;
  `d4c94736`). Folder availability is a hint that never blocks an action, and
  preset messages live as long as one editor visit.
  [DESKTOP_UI](DESKTOP_UI.md#presets) owns it. Open:
  [BUG-0428](BUGS.md#bug-0428).
- **M2-S14 Task creation and rail membership** (complete, 2026-12-17;
  `1d27d8b8`, `a438aa23`). After a removal, an unseen child task joins the rail
  only from a fresh list, and a failed list offers a retry that creates nothing.
  [INTERFACES](INTERFACES.md#desktop-ownership-traces) owns it.
- **M2-S15 Desktop observation** (complete, 2026-12-17; `2f2fb526` to
  `d221bc78`). The page reads repeatable task snapshots that the host reduces,
  in place of an event drain, so a stalled page loses no results. The follow-up
  of 2026-12-18 added the 25 ms hold and automatic repair of a failed observer.
  [BRIDGE](BRIDGE.md#task-observation-protocol) owns the protocol and
  [PERFORMANCE](PERFORMANCE.md#s15-transport-diagnostics) the study. Evidence:
  EV-0062, EV-0063.
- **M2-S16 Test speed** (complete, 2026-12-18; `7b9d4ca9`, `9a8f78a0`). Routine
  ordinary runs may use 12 workers.
  [TESTS](TESTS.md#4-ordinary-repository) owns when.
- **M2-S17 Test retirement** (complete, 2026-12-18; `3fa2e7ba`, `0d9e47d3`).
  Checks that pinned spelling or structure now observe product behavior.
  [TESTS](TESTS.md#revising-tests) owns the standard.
- **M2-S18 Segment close** (complete, 2026-12-20; `f04bec71`, `525f7fda`,
  `c470cdec`). The segment closed three times: on 2026-12-18 after S17 and again
  after S22, then on 2026-12-20 after S31. Each close checked that the withdrawn
  behaviors and their state were gone, and passed the serial suite, the import
  contracts and the affected installed journeys. Evidence: EV-0064 (wire v7
  timing).
- **M2-S19 Browser probe setup** (complete, 2026-12-18; `cd11e77a`). Page probes
  share one shell setup and one complete copy of their modules.
  [TESTS](TESTS.md#browser-witnesses) owns it.
- **M2-S20 Installed journey setup** (complete, 2026-12-18; `1ab2d0d7`).
  Installed page journeys share launch, settlement and cleanup, and a failure
  stops queued input. [TESTS](TESTS.md#headed-witnesses) owns it.
- **M2-S21 Repeated decisions and near-copy tests** (complete, 2026-12-18;
  `cf449939`). One exhaustive test covers Verify's statements, with separate
  checks of each surface. [TESTS](TESTS.md#4-ordinary-repository) owns it.
- **M2-S22 Design-token checks** (complete, 2026-12-18; `887b1a4b`). The checks
  allow equivalent CSS grouping and still fail on a wrong state color or a
  missing cue. [TESTS](TESTS.md#browser-witnesses) owns them.
- **M2-S23 Database guidance** (complete, 2026-12-20; `b3bab0e7`). Desktop
  guidance directs to `check` instead of repeating the CLI's explanations.
  [INTERFACES](INTERFACES.md#database-guidance) owns it. Open:
  [BUG-0441](BUGS.md#bug-0441).
- **M2-S24 Advisory History recording** (complete, 2026-12-20; `7844a67d`).
  Forget, Purge and Restore share one recording result.
  [DATABASE](DATABASE.md#forget) owns it.
- **M2-S25 Forget and Purge commands** (complete, 2026-12-20; `a4a42549`). They
  share command admission and confirmation, with separate tokens and
  transactions. [COMMANDLINE](COMMANDLINE.md#ledger-commands) owns it.
- **M2-S26 Incomplete maintenance runs** (complete, 2026-12-20; `37b3e5d6`). An
  unfinished Forget or Purge reads unknown.
  [HISTORY](HISTORY.md#incomplete-runs) owns it.
- **M2-S27 Desktop maintenance actions** (complete, 2026-12-20; `01f418d9`).
  Locations and Database share confirmation and settlement.
  [DESKTOP_UI](DESKTOP_UI.md#locations-and-database) owns it.
- **M2-S28 Maintenance test consolidation** (complete, 2026-12-20; `f5c7799f`).
  Guidance tests check the command, its target and the outcome, not the wording.
- **M2-S29 Backup rotation after a clock change** (complete, 2026-12-20;
  `f5a32202`). Backups rotate by a generation number in the name instead of the
  clock. [DATABASE](DATABASE.md#data-protection) owns it.
- **M2-S30 Delete a selected backup** (complete, 2026-12-20; `7f17a75e`). The
  Database page deletes one confirmed maintenance backup.
  [DATABASE](DATABASE.md#data-protection) and
  [DESKTOP_UI](DESKTOP_UI.md#locations-and-database) own it.
- **M2-S31 Remove abandoned temporaries** (complete, 2026-12-20; `fb2f148a`).
  File details deletes one abandoned temporary file the same way.

### Segment C — Work Survives The App

- **Aim.** Keep Setup, committed work, paused runs and the queue across a
  restart without acting on stale authority.
- **Entry.** A3, A5, B8, B9 and B10 are complete. See the
  [recovery rules](#for-segment-c).
- **Exit.** C11 demonstrates recovery across processes, including interrupted
  tasks that have no live session.
- **Non-goals.** Scheduling, resuming work that died running and the
  [deferred replacements](#unowned).

**Numbering** (2026-12-25, reviewed against `724edd29`). Former C1 is now
C1, C2 and C4. Former C2 is C3, C7 and C8. Former C4's owner lock moves to
the first writer in C1, its queue and waits to C5 and C6. Former C5's opening
mark moves to the first heavy load in C5, its lineage to C9. Closing moves
from C3 to C10, with unstarted work preserved in C5. None of the old rows
had been accepted.

#### C1–C5 design for review

Rechecked against `72b4ea64` on 2026-12-25. The
[B8 contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)
and [launch rules](#for-segment-c) govern. C1 and C2 were rechecked at
`2c63475d`. The save and repair rules apply within their accepted scope.
C3 and C4 were refined against `341d2e73` on 2026-12-25. Recheck each
row against its integrated predecessor.

**Direction from the user (2026-12-25)**

- Maintenance needs only a yes or no from db. Keep existing local task
  guidance. Do not add counts or a second record of blockers.
- Save what restart needs and reconstruct the rest on demand. Decide the
  consequence of a failed save by what the previous record can still do.
- History alone needs at most a notice and existing Setup behavior.
  Preserve unstarted work on ordinary desktop exit in C5.
- Keep the recorder contract. Add one read-only run check in workflows
  beside ledger identity. No rollback detection or extra generation record.

**Restore check (C5, C7, C8, user, 2026-12-25).** Before dispatcher restore, reuse
C3's History reconciliation and, for Sync, `LedgerRepository.read_run_record`.
An uncommitted task restores only Setup. There is no run to check.

| Saved state | Sync, including linked Verify | Standalone Verify, Baseline or rebaseline |
| --- | --- | --- |
| Held, never started | No sync run in the ledger and no start in History | No start in History |
| Deliberately paused | Same unfinished sync run in the ledger | Same started, unfinished run in History |

A hold allows absent History or a matching unfinished PENDING or PAUSED
row without `started_at`. Conflicting identity, cancellation or a terminal
in History vetoes either restore. Preserve audit gaps. A read error blocks
Resume until rechecked. On mismatch preserve any result and offer fresh
Retry once ownership is clear. Successive pauses share one unfinished run,
so the check cannot tell their continuations apart. Keep the used and
resuming marks, custody and preflight.

A Sync paused at the dispatcher's [entry checkpoint](DISPATCHER.md#state-and-runner-ownership)
before the ledger run opens has made no target changes. After restart,
offer Retry directly to plan again from saved Setup. Execution still needs
review. In-process resume stays unchanged.

**Save policy.** A failure writing recovery state has no bearing
on whether an operation already succeeded. Keep the existing ledger and
History recording rules. Avoid a second mode for unsaved executions.
The planning exception below still requires desktop ownership and database
readiness. It never applies to an uncertain commit.

| Situation | Behavior |
| --- | --- |
| Rebuildable view, projection or progress display | Rebuild from the task, plan or History when opened. No recovery write or warning for a cache miss. |
| New independent Sync planning task, definitely no saved entry | Let planning finish in memory. Show once in the task that it will be lost on exit. Execute requires saved Setup and bindings. |
| Replacement or explicit Close | Keep the previous state on definite refusal. Show the failed action and allow retry. |
| Admit queued work, start, resume or discard | Require the change that prevents a later stale start. If it fails, do not publish the change or perform the protected effect. |
| Already running or settling | Let it settle. Keep actual results visible. If a pause cannot be saved, say it can resume only in this process. Never offer a superseded pause on restart. |

**Repair.** A busy, inaccessible or full store is never evidence
of an empty one. Only its desktop owner may retire saved work. If a broken
pair prevents opening the tasks that block repair, offer explicit discard
before database readiness. Limit it to the exact blockers in a readable
store. For a rejected image explain the loss of the entire saved set.
Confirm against the same set or image and refuse a changed target.
No discard through CLI maintenance.

**Assignment.** Design C1 and C2 together, including the service and
dispatcher admission gap and replacement. Give C3, C4 and C5 separate
reviews. C6 and C9 remain independent.

**One owner per fact**

| Owner | Responsibility |
| --- | --- |
| Core | Define a separate recovery protocol. Keep the [metadata store](DISPATCHER.md#session-store) checkpoint-free. |
| db | Own protected placement, the lifetime writer lock, transactions, format checks and the maintenance read. History owns the audit and its terminal independently of the tab. |
| Service and task lifecycle | Task identity, admitted Setup, plan revision and command outcome. The host registry supplies B9's order and predecessor disposition. Page state cannot authorize recovery. |
| Dispatcher | Admission order, hold, release, cancellation and permission to start an attempt. Pass opaque workflow data. No plan decoding. |
| Workflows | Encode and validate domain evidence, bind it to the ledger, and reconcile run identity, custody and execution preflight. |

**Write ordering.** For a required save, prepare and validate first. Commit
against the expected task, run and prior revision or state before publishing
the change or allowing the effect. A definite refusal preserves the prior state.
If commit acknowledgement is lost, read back that identity under the owner
before replying. If still uncertain, keep the affected action unavailable
and report uncertainty. Never compensate with a second admission or a blind
delete. An error saving a terminal cannot turn a real filesystem outcome
into a different one.

| Boundary | Last durable fact before commit | After commit, even if the reply is lost |
| --- | --- | --- |
| Durable admission or replacement | No saved child. Old task and selection intact. | One child in its rail position. Retained predecessor or Close-only cleanup as B9 requires. |
| Explicit task Close | Task remains, or retry its pending cleanup. | Absent on relaunch. Releasing a session alone never closes a task. |
| Execute admitted | The live review remains available only on proven non-admission. | One frozen commitment and run. C3 reports an interruption if the owner is gone and the outcome unknown. C5 can restore it held only with proof it never started. |
| First start | C5 may still restore an unstarted hold. | Used before work. No terminal and owner gone means Retry, even if no file changed. |
| Cancel or discard before start | No accepted cancellation yet. | Ineligible for release, even if killed before the discard audit finishes. |
| Deliberate pause and later resume (C7–C8) | A failed pause save keeps the live pause with an explicit warning that restart cannot resume it. A failed resuming mark forbids work. | Only the last still-paused continuation can resume. A resuming mark rules out replay. |

For each row inject definite failure and lost acknowledgement. Kill a real
test child on both sides of its durable transitions, relaunch twice and
compare the rail, available actions, operation counts, files, ledger and
History where applicable. Use isolated test roots. A simulated exception
alone cannot show what a new owner sees. Keep existing
[headed requirements](TESTS.md#5-complete-and-headed-release) and
[review rules](procedures/CLOSEOUT.md#review). A missing proof of identity,
death or durable withdrawal blocks the corresponding action. Changes to
ownership, effect or acceptance go back to the user under [SCOPE](procedures/SCOPE.md).

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)).
Carry B3c's interrupted replacement forward for launch review. The instances
were fixed together at `a24f3d5b`, without the reorganization test. Compare
also B3b's ledger identity and B7's run outcome in [B's ledger](#segment-b--see-and-act-on-what-happened).

| Pause | Row | Mechanism | Area | Record | Acceptance |
| --- | --- | --- | --- | --- | --- |
| 2026-12-25 | C1 | The list and the save independently place a task among its neighbors | Task rail and recovery | C1 order cases below | Not applied |

#### Recovery checkpoints

- **M2-C1 One recovery writer and durable admission** (active, accepted 2026-12-25).
  - **Order cases, 2026-12-25.** Both reached the registry and the service's
    saved rail. The common decision is where a task belongs at reservation.

    | Case in web `test_replace_task` | Consequence | Owner and check |
    | --- | --- | --- |
    | `test_saved_rail_reserves_plan_again_before_late_publication` | An earlier blank starts while Plan again awaits publication. The saved order can reverse the tabs. | Registry must include provisional reservations when supplying order. |
    | `test_replacing_a_retained_task_again_keeps_one_rail_order` | A degraded A retains its place through A → B → C. B closes. A → D saves A,D,C but lists A,C,D. | Registry must insert the child directly after A even among descendants. |

    **Recurrence.** The review found the same mechanism as A9 and
    A13c, carried into B. Separate consumers decide the same fact on either
    side of a transition. One still uses its earlier answer after the other
    has changed. Compared BUG-0336, BUG-0337, BUG-0341 and BUG-0342 across
    action retirement, review demand, capacity and execution projection.
    Existing ledger identity, run outcome and missing-main cases do not
    determine rail order. No earlier bug matched rail order, task order
    or rail position directly. Both new cases are pre-commit regressions.

    **C1 reorganization approved by the user, 2026-12-25.** Remove tied positions and service-side
    insertion rules. Seed one ordered sequence in the registry with the
    cold ids. Reserve shells and Plan again at the end and replacements
    immediately after the predecessor. Publication keeps the position.
    Refusal drops only its reservation and detach removes only its task.
    Project the sequence onto published tasks for display and admitted
    tasks for persistence. Refuse an incomplete projection. Challenge both
    examples, reverse replies, refusal, detach, drafts, retained predecessors,
    fresh admission beside cold ids and two cold reads. Any missing id or
    disagreement disproves the design. Preserve the admission decision,
    B9 routes and 127+1 bound. Apply once under fresh review. The C1 gate
    and C2 dependency remain in force.
  - **First consumer.** Save Setup and admitted bindings at desktop admission.
    Read them on cold start. Retire on explicit task Close, never
    on session release or process teardown. Only admitted tasks count.
    Unsaved drafts, unsubmitted batch rows, transport buffers and CLI
    sessions stay out. The SQLite store lives beside the pair in
    `AppPaths`. Cover development, release and explicit roots, path aliases,
    leases, managed-root exclusion, claims, sidecars and existing placement
    and output checks. Take the recovery owner's lock before creation or
    repair and hold through writer shutdown, independently of window identity.
    In the host's `prepare_databases`, inspect recovery before a missing
    main can be mistaken for a fresh installation. Preserve B3c's kept
    original checks. Enable recovered actions only after pair adoption.
  - **Admission.** In `Dispatcher._admit_owned` the metadata put precedes
    attachment, which can still fail. In `NamiSyncService._submit_session`,
    `TaskLifecycle.publish_start` follows scheduler publication. Neither is
    the commit point. Explicitly cover the [current gap](ARCHITECTURE.md#410-interfaces)
    for desktop tasks. Stage the association and attach the sink, serialize
    final acceptance against shutdown, attempt the save, then expose PENDING
    and schedule only on commit or the explicit planning exception above.
    Failure after commit recovers the original admission. Keep
    rollback and `_AdmissionCleanup` on the pre-commit side only. Include
    B9's retirement move here, before adding a fallible commit. Save the
    successor and the old task's disposition together. Keep the old plan
    intact on refusal. No page call or unbounded storage wait inside the
    scheduler lock.
  - **Maintenance.** Resolve the database being replaced by its own physical
    placement. CLI overrides can pair a desktop ledger with a different
    History or vice versa. Check the affected desktop store under
    [exclusive claims](DATABASE.md#maintenance-claim) in
    `reset_one_database` and `restore_database_from_backup` before replacement.
    Serialize creation of blockers under corresponding shared claims in
    ledger then History order, including plan publication without an audit
    observer. Stop at the first relevant blocker. A maintenance reader
    cannot create, repair or write sidecars. Refuse on a read error.
    Test an absent store separately from a busy or unreadable one. A hot
    journal requiring recovery goes to the desktop writer. CLI-only paths
    with no corresponding desktop main must not create or scan for stores.
  - **Scope.** C5 blocks restore and reset for saved held and queued
    commitments and waiting integrity work. C7 and C8 add paused work.
    Read-only Setup and rescan-only records alone do not block replacement.
    Test both roles, desktop and CLI restore, CLI reset, an unrelated pair
    and an alias. For forget and purge
    derive a yes/no answer for the reviewed location in db and preserve
    the existing exclusion of queued, running and paused sessions across
    exit. Recheck the stored blockers inside the ledger claim in
    `_commit_location_maintenance` for both routes. Keep live local checks.
    No general ban on reads, check or backup.
  - **Gate.** Race two owners, owner death, failed attach, shutdown during
    admission, commit before the first event and a lost service publication.
    Check one admission or none. Fail the first task save, finish a new
    plan in memory, and prove a replacement or execution cannot take this
    exception. An uncertain commit always requires reconciliation.
    Exercise the pre-readiness repair path with damaged databases and
    a rejected store without losing History. Extend `test_claims`,
    `test_database_maintenance`, `test_cli_maintenance`, web `test_paths`,
    `test_dispatcher`, `test_service` and `test_task_lifecycle`.
  - **Population and review.** One atomic change across core recovery and
    admission contracts, db placement, claims and recovery, workflow pair,
    maintenance and runtime, dispatcher admission and shutdown, task port,
    lifecycle, service and web paths, host, registry and save feedback. Include
    their composition fixtures, admission, bridge service, host, output,
    forget, purge and replacement tests and corresponding owner docs.
    Trace the registered plan, execution, inventory and integrity runners
    through preparation, resources, audit and settlement. Refresh, execution
    and checks update the same task. Challenge that with a lost publication
    and a degraded run followed by a canceled scan. Neither shutdown nor
    release deletes a tab. A plan admitted only in memory cannot Execute
    without saved admission. No new workflow family, audit terminal,
    heavy review, queue restore or continuation. Keep the prior alias
    limits of database claims. Apply the crash matrix above, ordinary suite,
    import law and independent diff and integrated reviews before closure.
- **M2-C2 Reopen tasks and Edit setup** (active, accepted 2026-12-25, after C1).
  - **Restore.** Rebuild the service and host registry from bounded light
    records before opening normal commands. Count restored tasks against the
    existing 127+1 rule. Preserve order, options, admitted volume identities,
    relative paths and B9's retained predecessor facts. Rebuild live
    associations only when needed. Never manufacture an old delivery,
    terminal or live session. Until C3 resolves an unknown run, withhold
    actions that could overlap it. Restore original Setup (user, 2026-12-25).
    Offer a clearly labeled full Scan for Inventory and fresh planning for
    Sync. Never replay auxiliary Refresh, including file and subtree scopes.
    Edit setup re-admits folders. Launch and tab selection start nothing.
  - **Replacement and Close.** C1 moves `start_task_replacement`'s
    irreversible `on_attached` retirement behind durable acceptance. Reopen
    the child and predecessor from that one decision. Preserve
    [B9's degraded and failed-Close cases](INTERFACES.md#replacing-a-task).
    Explicit Close removes the durable task before reporting success or
    freeing the slot. A failed Close leaves a visible retry. On a lost
    acknowledgement, reconcile that exact task before offering Close again.
  - **Gate.** Test offline, ambiguous and reassigned drives, Back, canceled
    scans, full rail, rejected and accepted replacement, lost replies,
    interrupted cleanup and repeated Close. Extend web `test_edit_setup`,
    `test_replace_task`, `test_close_tasks` and `test_task_shell_headed`.
  - **Population and review.** Recheck C1's integrated records and startup
    order before this separate commit. Service, lifecycle, task port,
    web host, registry, bridge and task and Setup views own restoration.
    Cover their fixtures, snapshots, inventory tasks, frontend and bridge
    validators and update INTERFACES, BRIDGE, DESKTOP_UI and FEATURES.
    Start two shells in reverse order to challenge rail order. Try a blank
    shell start and bulk Close on restored work. Neither a null session nor
    a saved path grants permission to start. Keep C3 interruption decisions,
    C4 commitment and D8 Browse out. Apply the crash matrix, ordinary
    suite, headed task journey and independent diff and integrated reviews.
- **M2-C3 Distinguish interrupted runs from live work** (proposed, after C2).
  - **Ownership.** C1's exclusive store claim must outlive admissions,
    workers, audit cleanup and recovery writes, including incomplete shutdown
    and startup failure. After acquiring it, reconcile only this store's
    unresolved desktop attempts. Match History by the admitted session,
    activity, request or run token and applicable ledger stamp. Keep the
    task binding. Neither `last_run` nor predecessor links identify this
    attempt. A broken audit pump can release both database claims while
    work continues. Never infer owner exit from those claims, elapsed time
    or a missing terminal.
  - **Outcome.** Preserve a matching terminal. Give a valid saved hold or
    deliberate pause its own [restore check](#c1c5-design-for-review) once
    supported. With the prior owner gone and no such explanation, show the
    interrupted task with outcome unknown. Contradictory identity or uncertain
    ownership blocks recovery actions. Never write a terminal on launch.
  - **Controls.** Reuse C2's task without a live session. Offer fresh Retry
    from saved Setup, Edit setup and Close as applicable. Keep the old
    attempt out of dispatcher controls and shutdown settlement.
    Today's `SessionState.INTERRUPTED` allows Resume and cancellation. Do not
    create that record or add unknown session progress for a task with no
    session. Close leaves the audit unchanged.
  - **History alone.** Leave [unfinished History](HISTORY.md#incomplete-runs)
    unfinished when ownership is unknown. Report the missing outcome without
    claiming a crash. If a sync has both folder texts, retain the existing
    [Open in Setup](DESKTOP_UI.md#history-page) action with current defaults
    and ordinary admission. Otherwise the notice suffices. No synthetic tab,
    restored options, recovery Retry or per-run CLI liveness mechanism.
  - **Gate.** Exercise a live CLI writer, broken audit, failed shutdown,
    actual owner death, a late terminal, restored History and a lost store.
    Follow a degraded run with a canceled scan. Test History with and
    without both paths. Try Resume, Resume all, Stop all, Close and shutdown.
    Verify no overlap, automatic start, reused commitment or invented result.
    Extend `test_recovery`, `test_host`, `test_history`, `test_event_bus`,
    `test_task_snapshot`, `test_history_frontend` and real CLI/desktop
    composition. Check existing dispatcher control and shutdown cases.
- **M2-C4 Commit one reviewed execution** (proposed, after C3).
  - **Before Execute.** Reuse C2's [Setup only](#for-segment-c) restore.
    Test Plan again after deselections on both unchanged and changed trees.
    Always start with the new plan's default selection. No previous approval,
    selection edits or run id carry over. Execute requires saved admission.
  - **Admission.** Keep `_freeze_execution` and `commit_plan` provisional.
    At C1's commit point bind the task, request, exact reviewed revision,
    commitment, original run id and session together before scheduling.
    A digest can repeat at a later revision. Only proven non-admission lets
    `_settle_execution` reopen the live review. Reconcile lost replies from
    the committed decision. Keep the admitted review read-only in process.
  - **Execution evidence.** Only a restorable commitment needs the heavy
    body. For C5 and C7 protect the exact plan including scan completeness,
    explicit exclusions, linked Verify choice and ledger binding together
    with the admission identity. The plan fingerprint alone omits Verify.
    Workflows re-derive selection and safety exclusions and check membership
    and the committed digest before use. Never persist full scans, review
    verdicts, projections, derived selections, cached summaries or live
    checkpoint objects.
  - **Consumption.** Until C5, treat admission as used. Cancellation,
    refusal and discard consume the commitment even without a ledger row.
    Never mint another run on load. Keep `begin_sync_run`'s exact reopen
    and conflict checks. Recheck ledger identity at execution preflight.
    A plan made without a ledger follows the first-recorder rule. Always
    observe afresh before effects. No recovery import or rollback detection.
  - **Gate.** Race selection, Close, replacement and Execute. Check an
    exclusion cycle returning to the original digest, incomplete coverage,
    destructive confirmation, lost publication, cancellation before recording,
    a conflicting start and an exact recorder reopen. Restart twice and
    verify no duplicate effect, automatic work or executable old review.
    Check that selection edits write nothing to recovery and Setup alone
    never blocks database replacement. Keep live maintenance checks.
    Extend `test_bridge_service`, `test_recorder_sync`, `test_execution_resume`,
    `test_selection`, `test_execution_authority`, web `test_execution_tasks`,
    `test_recovery`, `test_transport_headed` and `test_task_execution_review_headed`.
    Review the diff and integrated admission independently.
- **M2-C5 Restore the queue held** (proposed, after C4).
  - **Admission and start.** Refine C4's frozen commitment with an explicit
    never-started state. At admission save the exact committed input from
    C4 with the original run, session, admission order and holds. Retire
    heavy inputs when no continuation needs them. Rebuild once without
    calling fresh submit. Restore execution, Verify and Baseline variants
    held. Preserve the bound integrity mode and original selection, including
    a restricted rebaseline. Never broaden it when an item disappears.
    Restored scans still require Scan. Reload no leases or disk keys.
    Resume rechecks the exact original scope, current scheduling, custody
    and preflight. Serialize the used mark against hold and cancel before
    entering RUNNING or any effect. A failed mark cannot fall through
    `_persist_locked`'s best-effort path.
  - **Load.** Bound decoding before allocation under core review and scalar
    limits. No Python object loading. Validate the body against store, task,
    request, session, run and ledger. Install it with the exact committed
    revision and selection before exposing controls. Never replan or pass it
    through `_selection_state` as a fresh review. Reject stale or swapped
    bodies, invalid selections and incompatible formats. Apply the
    [opening mark](#for-segment-c) around heavy loads. Kill mid-open and
    check Open anyway, Close and a healthy sibling. Race both maintenance
    routes with admission and withdrawal across exit.
  - **Audit.** Preserve `history._context_payload` identity and the ledger
    stamp. Continue event numbering above the committed watermark, including
    rejected receipts. A fresh `EventHub` starts at zero today. Never reopen
    a finalized or mismatched run. Apply the [restore check](#c1c5-design-for-review)
    before publishing a restored hold. Test absent History, PENDING and a
    flushed PAUSED hold, a recorded start, a terminal and a failed read.
  - **Controls and exit.** Preserve B10's atomic bulk decisions. Commit
    changes for the affected unstarted set together before reporting them.
    If a write fails, never start a held item, report a stop as accepted
    before withdrawal, or hide running work that has already paused.
    Preserve accepted cancellation across worker retirement. C5 owns
    ordinary exit for unstarted work (user, 2026-12-25). Stop scheduling,
    retain unstarted holds and release live resources
    without `Dispatcher.shutdown` canceling those runs. Keep explicit Stop
    distinct. Running continuations belong to C7 and C8.
  - **Gate.** Test normal exit and kill while queued, held, waiting for
    custody, released, canceling and just starting. Race Resume all with
    Stop all and launch twice. Check original order, no spontaneous start,
    exactly one run and a continuous audit or an explicit gap. Include
    malformed and oversized inputs in `test_plan_review_limits`. Extend
    `test_dispatcher`, `test_bulk_controls`, `test_history`, `test_event_bus`,
    `test_inventory_tasks`, `test_task_rail_bulk_headed` and `test_host`.

#### Further recovery work

- **M2-C6 Show cross-process waits** (proposed, after B8). Report volume
  contention through the dispatcher to the rail and CLI. Test both holder
  directions, cancellation, owner exit, stderr and one JSON wait event.
  Distinguish local scheduling and user holds. Requires no recovery store.
- **M2-C7 Resume a paused execution** (proposed, after C5). Save once at
  pause using C5's committed input. Include published copies, operation outcomes
  and linked Verify candidates and progress. Mark resuming before work,
  clear at settlement. Kill around each transition, including a second
  pause and a pause while waiting to resume. Run two pause, restart and
  resume cycles under one run id. Exercise the [restore check](#c1c5-design-for-review)
  with absent, unfinished and finished ledger rows. Pause before workflow
  entry and restart. Verify neither Resume nor Resume all can release it
  and Retry creates a fresh review. Check fresh custody and preflight, no
  replay, no temporary file needed by a paused run and no loss of linked
  verification.
  - **Inherited from B8 and B3c.** Persist the ledger instance even when
    first bound at recording. Refuse mismatch. Preserve the committed
    items behind a History page across restore and resume
    ([BUG-0459](BUGS.md#bug-0459)). Apply both checks to C8 too.
  - **Refused resume** (A5, user, 2026-11-27, assigned 2026-12-13).
    Existing execute preflight refusal can settle `FAILED+RAN` with partial
    counters and lose the continuation, including for every paused run on
    one unplugged drive under Resume all. Returning transient refusals to
    paused is optional and needs a settlement decision. Check the existing
    pre-run failure path ([BUG-0327](BUGS.md#bug-0327)) before deciding.
- **M2-C8 Resume standalone integrity checks** (proposed, after C7). Exercise
  Verify, Baseline and rebaseline with their exact candidates, progress and
  settled results. Repeat the relevant mark, maintenance and mismatch cases
  with changed files and a missing drive. Check absent, unstarted, unfinished
  and finalized History against the [restore check](#c1c5-design-for-review).
  Verify that resuming never expands the selected scope.
- **M2-C9 Keep task lineage in History** (proposed, after B9). Link replaced
  tasks in History, including attempts that never ran. Check Task-Grouped
  History across several replacements, a refused replacement, loss of the
  recovery store and migration of existing History. No recovery writer needed.
- **M2-C10 Close the desktop** (proposed, after C8). Apply B10's Pause all,
  show host counts and wait for settlement. Confirm, regret and close when
  idle in the real host. Test cancellation of scans, retention of paused
  and held work, and best-effort sign-out and shutdown. Close adds no second
  save path. Reuse C5's shutdown handling for unstarted work.
- **M2-C11 Recovery across a restart** (proposed, after C1–C10). Review the
  integrated process boundaries. In a mixed queue interrupt replacement,
  execution, verification and close in separate runs. Compare files, ledger,
  History and the restored rail through a second launch and explicit user
  action. Reuse unchanged kill evidence. Check that no row starts on launch,
  no effect repeats and no surface offers stale authority.

#### Inherited design inputs

From the Segment A consolidation review (user, 2026-12-03, no consequence
accepted). Recheck at first use. C1 and C8
trace registration, preparation, opening, settlement, audit, disk scheduling,
service registration and dependencies before adding another per-kind list.
C4 and C7 reconcile the plan request and commitment, the runtime's
`_execution_ledger` and integrity's checkpoint. C4 checks that incomplete
coverage still blocks destructive choices at selection and preflight.
Consider a single descriptor for each kind and scanner-owned coverage for
`unenumerated_directory_keys`, Inventory's local incompleteness and
publication warnings, and the planner. A wider consolidation needs its own
scope.

### Segment D — Look Before Syncing

- **Aim.** See what exists, how two places differ and what uses the space
  without planning a sync.
- **Entry.** A7, A8 and B9's Setup prefill are complete. D may overlap C.
  Only D8 needs C. See the [Browse rules](#for-segment-d).
- **Exit.** Both cards, volume overview, comparison, disk usage and shell
  actions work together and restore without scanning.
- **Non-goals.** File changes, ledger access with the switch off and recents
  from read-only use.

**Numbering** (2026-12-25). D1 keeps the page and overview. Former D3
becomes D2 and D3, former D2 becomes D4 through D6, former D4 becomes D7.
D8 checks both cards against restart. D4 and D7 can start independently.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)).
No pauses yet. Compare the shared table and stale replies in B's ledger.

- **M2-D1 Browse page and volume overview** (proposed). Build the two-card
  page with a working metadata-only volume list. Check refresh, unknown
  media, no disc, a stalled network drive and exit during a query. Bind
  each scan action only when its owning workflow lands.
- **M2-D2 Compare two folders and send to Sync** (proposed, after D1).
  Use the planner's metadata comparison for fresh in-memory scans. Check
  the merged table against Plan on time granularity, changed case, type
  conflicts and unreadable entries. Exercise the row limits, filtering,
  sorting and a prefilled new Sync draft. Even a first visit leaves the
  ledger absent.
- **M2-D3 Record a comparison by choice** (proposed, after D2). Route both
  scans through ordinary Inventory only when the user opts in. Check
  evidence in Details, missing and stale rows, cancellation between sides
  and switching back off. Decide what an incomplete pair reports and
  reconcile the [unassigned checksum adoption](#ride-alongs-and-later)
  before acceptance.
- **M2-D4 Measure disk usage** (proposed). Before building the walk, run the
  [size probes](#size) and [scale comparison](#scale) on agreed fixtures
  and an authorized volume. Record missing cases, time and peak memory in
  PERFORMANCE. Propose both walls and the walk method. Reopen logical size
  on surprising divergence. This row authorizes no product changes.
- **M2-D5 Inspect folder and volume totals** (proposed, after D4). Also
  requires D1 and settled size and scale decisions. Deliver a read-only
  walk, aggregate tree and flat table. Test custody, cancellation, trash,
  temps, unreadable areas, the Windows exclusion and volume remainder.
  Exercise both walls, subtree sorting, drift, a replaced folder and
  vanished Back targets. No ledger, History run or recents.
- **M2-D6 Navigate space by folder** (proposed, after D5). Add the settled
  icicle to the same folder navigation. Verify that table and chart agree
  on focus and totals, including the remainder, with keyboard navigation,
  narrow windows and forced colors. Resolve the [chart decisions](#open-questions)
  and whether to include the Plan link before acceptance.
- **M2-D7 Shell actions across pages** (proposed, after A6b). Start with Plan
  and Inventory. Settle the [side and missing-item rules](#shell-actions-detail)
  first. Test bounded server-owned identities, both sides, a changed drive
  letter, missing paths, clipboard and real native dialogs. Never launch a
  file. Cover all existing path rows here. Later views include the actions
  when they land.
- **M2-D8 Reopen Browse tasks** (proposed, after D1–D7). Also requires C2.
  Restore only paths and the comparison switch. Test both cards through
  restart, tab selection, explicit Scan, moving between cards and Send to
  Sync. Check shell actions across views and no unsolicited reads of file
  contents, scan, ledger update or recent entry on restore.

#### Shared by D2 and D5

The first scan to land owns rail admission, replacement and release.
The other reuses it and repeats the cases with
its own workflow. Exercise a full rail, Back without submission, resubmission
during a scan, a refused start, a lost reply and bulk controls. B9 currently
requires the old session to be released before replacement. Cancel and
observe release before admitting a successor. Never discard the previous
snapshot on a refused admission.

### Release

- **M2-R1 Release** (proposed). M2 ships as a release. Includes migration of
  real v0.1.0 data, proven on the fixture and rehearsed on a copy of the user's
  live databases, never on the live files, plus release evidence under
  [TOOLS](TOOLS.md). Depends on every accepted row that does not ride along.
  Closes on: the release gates and the migration rehearsal. Its release notes
  carry the warning that a v0.1.0 binary pointed at a migrated database shows
  its own reset guidance ([DATABASE](DATABASE.md#migration-limits)).
  - **Never exercised**, gathered from the finished rows as input to the release
    gate; nothing here is a commitment to test it:
    - Storage: a full disk, a network share, power loss, a write-protected
      volume; a hard disk or cold cache for migration, purge and forget;
      History and the ledger on different volumes; reassigned, cloned or
      folder-mounted volumes; a full scan of a drive root through the app.
    - Maintenance: a real fault during a CLI restore or a backup's removal; a
      kill that leaves a `.create-` temporary; a purge or forget of 150,000 rows
      through the desktop, or closing the window during one; the ledger and
      History restored in one sequence; another process restoring the ledger
      during Close finished tasks.
    - Desktop: a packaged build of the maintenance pages; two desktop processes
      or windows at once; a screen reader; the rail in high contrast; lost or
      refused replies to Pause all and Stop all, a pair batch during a bulk
      close, and closing during a copy, in a real window; foregrounding by a
      second launch on the input desktop.
    - Time: daylight-saving changes and a clock moved back, for pruning.

### Unowned

Deferred work that fits no row, under
[SCOPE](procedures/SCOPE.md#deferred-work). Defects verified in the source are open
entries in [BUGS](BUGS.md) instead.

- **Keep selection edits across restart** (user, 2026-12-25, unowned).
  After restart, Plan again starts with default selections. If revisited, consider
  restoring explicit exclusions only on a fresh plan matching the saved
  Setup, bindings, ledger instance and plan fingerprint. Check the derived
  selection digest. Operation ids alone can survive a file change. A match
  never carries confirmation or authorizes Execute. On mismatch show the
  new review and explain that the old choices could not be applied.

**Deferred beyond Segment B** (the former M2-B20 and siblings; user decisions,
2026-12-16 to 2026-12-24). No later checkpoint is assigned; each is
reconsidered on its own if the user brings it back.

- **Replacing a paused run.** Until then a paused run is stopped before its setup
  changes. The predecessor wait, the typed hold reason, the narrowed release
  check and the cancel deadline have no M2 consumer. The earlier design is kept
  under [Specified Ride-Alongs](#specified-ride-alongs).
- **Replace a held or queued commitment in one step.** Target behavior,
  opportunistic: Edit setup or Retry on a commitment that never started confirms
  the loss on submit, cancels it and replaces the task, keeping the commitment
  until the new setup is accepted. Today it takes two steps, Cancel execution and
  then Retry or Edit setup. The one-step form needs a dispatcher cancel limited
  to sessions that never started and a start held across that cancel, the
  pattern M2-B10a removed. Take it up only with work that already touches those
  owners.
- **Update a preset in place.** Until then, save changes under a new name. The
  proposed Update in Presets edit mode names the preset and confirms replacement
  of all folders and Sync options. Admit folders afresh, preserve row order,
  refuse a missing preset under the store mutex and probe again after saving.
  Decide whether Setup and preset types must match and how rename and delete
  interact.
- **Continuous History scrolling.** The accepted run and item pages stay
  meanwhile. A continuous list must retain bounded browser memory and correct
  traversal across pruning and restore. Decide how the scrollbar behaves as older
  pages load. Folder grouping of a run's items waits for the windowed tree it
  needs.
- **What a canceled check owes** (a target, not accepted as final). A check
  canceled part way owes every file it had not judged, so Close finished tasks
  keeps a task whose card is gray and Finished, while pausing before the cancel
  owes nothing. Target: it owes only what it found wrong or could not read.
  Single Close always works.

**Product questions and improvements.**

- **Removing update backups** (M2-B3c; open for the user). Nothing removes the
  backups a migration leaves. The design consult advises against a control:
  knowing that one is safe to delete takes a full check, and a 0.1.0 backup may
  hold the only copy of rows the update removed.
- **Finished Inventory tasks during a ledger restore** (M2-B22). They must be
  closed first. Leaving them open looks small if they are left out of the
  restore's blocker list (inferred, not prototyped); forget and purge must keep
  blocking.
- **Restore at startup** (user decision, 2026-12-20). The desktop refuses to
  start on a damaged database, so recovery there is the command line's
  `restore`. A restore offered behind the startup notice, before either database
  opens, would cover it.
- **Backups in `namisync check`.** `check` tells the user to restore a backup but
  does not list the maintenance backups. The lister already returns them.
- **Move-aware inventory** (user, 2026-12-19). Purge destroys historical evidence
  on purpose; rename detection is one thing that evidence enables. Whether
  Inventory should know more of moves is the longer question. Purge cannot judge
  moves from the ledger alone: that also needs an unambiguous correspondence,
  stable identities, link counts, a safe target-side move, and a target that may
  be offline.
- **Long paths cut at the end.** History's Folders column and Setup's Recent
  pairs hide the folder name, so runs under one parent look alike. The Data
  page's table and Presets already keep the drive and the last folder visible.
- **Mismatch badge on a location** (user, 2026-12-25). FEATURES promises one that
  stays until acknowledged; it was never built. Locations shows a plain count,
  a task card's finding goes when the task closes, and the ledger accepts an
  acknowledgement only for a missing file. The badge needs a rule for what
  acknowledging a mismatch means.
- **Current drive letter in Locations** (M2-G3). Not resolved today.
- **Startup caption switch** (user, 2026-12-14). With Mica the stock caption shows
  for about 0.35 s before the page extends into it. Accepted, though the user
  would rather it were gone; it means landing the material, or showing the
  window, in a different order.
- **Title selector position and styling** (user, 2026-12-14). `844e970a` aligned the
  selectors with the work cards on 2026-12-22; the user has not said whether
  that covers the wish.
- **Inventory search returns to the top** (user decision, 2026-12-02) and clears
  Details; Plan keeps its anchor.
- **Automatic Follow's landing rate.** Before changing its policy, compare jumps
  attempted off-window with those that land during a small-file run. Repeated
  misses on a moving target could leave Follow stationary; how often is unknown.
- **CLI error table owner** (M2-B17). The design was to be reconsidered, with the
  owner at the service boundary, if more than a third of the mapped errors needed
  wording by one command. The count is now 16 of 42.

**Not explained or not verified.**

- **Downgrade recovery** (user, 2026-12-19). Nobody has run the procedure for
  returning to an older NamiSync: from ledger v5 on, a migration backup is
  stamped, so recovery goes through that version's restore into a compatible
  destination.
- **Pause with History locked** took about 5 to 6 s; not traced.
- **Close-time log errors.** Many desktop closes log
  `shutdown.status_render_failed exception_type=ObjectDisposedException`, and
  pywebview warns "Failed to delete user data folder" on every close.
- **Review pages, seen by reading only.** Inventory's restore index is not checked
  against its anchor (`inventory_review.js` `initialActive`). A session adopted
  while a Plan load runs leaves the old review until the next refresh. A message
  can outlive a merged read beside a dropped window reply. A late Details reply
  can show the earlier run's dated finding until the next read. "Only the
  selected scope was rescanned." can follow a check that scanned nothing.
  Focus falls to the page body after a task starts or is replaced.
- **Command-line direction.** "Add the same options to any NamiSync command above"
  is printed when none was named.
- **Headed and timing flakes**, causes not investigated: the rail bulk journey's
  "held" stage (failed 3 of about 12 full runs before the Actions menu replaced
  its path); `WinError 1400` when a harness closes a window already gone;
  `table_gallery_style` once false; Setup's journey once missing hover and
  pointer feedback; one parallel mid-copy restore test refused; two
  `DesktopStartupError` starts.

### Set Aside

Items the user chose not to pursue. They are neither active scope nor deferred
work, and no row reviews them. Reviving one needs a user decision, and it then
moves to a row or to Unowned. Items that no longer held were removed on
2026-12-25.

- **A location id typed from before a restore** (user, 2026-12-20). `verify
  --location-id` accepts an id the user noted before a restore, which no check can
  recognize. `verify --run` is guarded.
- **Treegrid roles for review tables.** Rows are `treeitem`s, so their cells are
  not announced as a grid. A change needs a headed screen-reader check first.
- **Enter on a focused row checkbox** acts on the active row; documented.
- **Review chrome.** Plan reads "Unknown" for absent automatic verification or
  stored evidence. Inventory's row replacement does not return focus to the list
  when a focused checkbox's row is gone (inferred unreachable).
- **Setup tables** (user, 2026-12-03; accepted as harmless, each left to whoever
  next changes its owner). The batch remove button's tooltip and label differ on
  a pending row. The Recent pairs table has no accessible name. The dark pressed
  color equals the zebra stripe. Rows are 56 px while the select and table use
  rem, so they agree only at a 16 px root font. A scroller with no focusable row
  may become a Tab stop (unverified). A duplicate `mapping_id` would stop the
  Setup render; no trigger is known.
- **Planner secondary costs** (user, 2026-12-02). At 100k/30k files the planner
  took 12.3 s and adoption 10 s, both about linear; per-step work grows with path
  depth ([PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02)).
- **Bridge retry policy unread.** `bridge.js` declares a retry rule per command
  that no code reads; each wrapper writes its own. All agree except
  `readiness_echo`, which needs a decision before the policy could drive them.
- **Browser validator admits running without progress**, which the server never
  sends.
- **Test gaps.** Setup tests do not catch stale text on a kept Recent row. The
  journey helper keeps only a cleanup error's type name and reports a
  KeyboardInterrupt after a child failure as an AssertionError. Several
  single-condition guards and token renewals in the review commands have no
  witness; Segment S rewrote that code, so only a new mutation run would give a
  current list.

### Workspace Holds

Kept outside Git until the user decides or the named closeout releases them:

- Fixtures awaiting the user: `M:\NamiSyncA8` (384 files, 52 MB, seed
  20261127) and `J:\NamiSyncSpike\stop-latency` (read only; M2-A2).
- In `build/`, awaiting the user: `venv-cp313-old` (the old 3.13 venv),
  `m2-a2-maximized/`, `a3-review-25/`, `a3-fix-review/`,
  `checkpoint-review-9042449b/` and `history/`. Close a prototype still running
  from `m2-a2-maximized/probe.py` before clearing it. Folders a Codex sandbox
  wrote can need elevated cleanup.
- Keep: `F:\NamiSyncExecutorBenchSource`, `H:\test_dir`, `dist/v0.1.0/` and
  `build/inventory-cold/`.
- `evidence/EV-0045` scripts run only at their recorded revision (`880c3ad7`).

### Ride-Alongs And Later

Ride-alongs never block M2. Each is specified under
[Specified Ride-Alongs](#specified-ride-alongs). In priority order:

1. The performance items: Verification open lookahead; Small-file copy batching,
   with settlement rules that C7 must accept; Unbuffered source reads. They do
   not fit the thesis and are not easy, but they touch the backend and recording
   stack M2 already opens, so later they could be harder or costlier.
2. The rest, unordered (user decision, 2026-11-21): Native Fluent overlay
   scrollbars, not pursued unless the user accepts a row; Recent locations;
   Verify-only batches; Drag-and-drop Setup; Easier exclusions; Progress chart;
   Completion notification, as a user-enabled setting; Specific I/O errors;
   Session cleanup; Command-result retention, the lasting capacity fix that also
   allows D's in-task snapshots; Drive-type awareness, with the quiet advisory
   for a disk key that cannot be read.

Unassigned: Checksum adoption, whose Browse home needs D3. Later: MCP adapter and
Hydration-proof scanning (postponed), and Scheduling (beyond M2).

## Feature Specification

Unbuilt features only, grouped by what will consume them. A delivered feature
is specified by the document that owns its subject. This section settles
contracts between features, safety and durability rules, and what the user sees
and what it means. Field shapes, mechanisms and exact wording are decided when
a row is designed (user decision, 2026-11-20). "(user)" marks a user decision.
Nothing here authorizes implementation.

### For Segment C

The queue contract, the ledger-instance check on stored work and the rule for
each recovery situation are in
[ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) and
[DISPATCHER](DISPATCHER.md#holds-and-waits). What follows is not there.

**Durable task recovery** (C1–C5, C7–C9, user, 2026-11-20)

- **Uncommitted Sync** (user, 2026-12-25). Restore only admitted Setup,
  including folder bindings and options. Launch and tab selection do no
  planning. Plan again resolves the folders and starts a fresh scan.
  The fresh plan starts with its default selection and requires review
  and explicit Execute. No prior review, fingerprint or selection edits
  are saved for this purpose. [Selection carryover](#unowned) is deferred.
- **Paused executions.** The continuation is saved once, when the run pauses,
  never per file, and resumes after a restart through the ordinary resume
  preflight. It includes linked Verify's candidates and progress, so resuming
  still verifies files copied before the pause, which Retry's new attempt would
  not. An unstarted execution still owns its exact committed plan. Queued
  and paused work share one versioned format with a bounded check
  on load. A rejected or mismatched continuation comes back interrupted, and
  the user continues with Retry.
- **Marks.** Before filesystem work resumes, the saved paused state is marked
  resuming, not deleted, and it is removed when the run settles. Mark a
  committed plan used before execution's first effect. Withdraw any durable
  claim that the next effect would make false before allowing that effect.
- **After a crash, process kill or power loss** (user, 2026-11-20 and
  2026-11-21). Interrupted work requires an explicit Retry. Only a deliberate
  pause resumes. Launch reads the most specific evidence first. The
  recovery store explains a run before History's missing terminal does, because
  every valid paused run also has no terminal.

  | What launch finds | What the task becomes |
  | --- | --- |
  | Matching terminal for this attempt | Preserve the recorded outcome. Never release that run again. |
  | Committed but never started | Restore held after the [saved run check](#c1c5-design-for-review). |
  | Paused state still marked paused | Resumable after checking ledger identity and the [saved run](#c1c5-design-for-review) |
  | Resuming or used, prior owner gone, no terminal or valid pause | Interrupted task with unknown outcome. Offer fresh Retry. |
  | Only an unfinished History record survives | Report the missing outcome. Reuse Open in Setup where already available (user, 2026-12-25). |
  | A restore or migration cut short | Nothing to do: each swap leaves the old database or the new one |

  A CLI run may still be writing. Only classify a run as interrupted once
  its writer is shown to be gone. A saved task can then offer fresh Retry
  without the guard against overlapping live work.
- **Restored scans.** Scans, including Browse comparisons, do not start at
  launch or when the user opens their tab. Inventory and Browse offer Scan.
  Sync offers fresh planning even if its last action was an auxiliary Refresh.
- **Bindings.** On relaunch, Edit setup resolves the stored bindings into its
  existing offline, ambiguous and changed states. They are evidence for a new
  admission, never authority ([BUG-0167](BUGS.md#bug-0167)). A removable drive
  that returns under another letter is matched by volume identity, never by the
  letter; one that cannot be matched shows as offline or changed.
- **Lazy restore.** Launch restores only rail tabs, state, paths, settings and
  pointers. A task's heavy data loads when its tab opens. The store records
  that the task is opening before the load and clears the record after success.
  A task whose record is still set at the next launch comes back without its
  heavy data, says NamiSync closed while opening it, and offers Open anyway and
  Close; other tasks restore normally. A process killed for memory cannot clear
  the record, so one bad task cannot cause a launch loop.
- **Lineage.** Every task records the task it replaced, also when an attempt
  never ran. History holds the link, so Task-Grouped History survives losing
  the recovery store; the store only refers to it. Today the predecessor record
  lives in process memory only ([INTERFACES](INTERFACES.md#replacing-a-task)).

**Session progress and queue** (C3, C5–C8, user, 2026-11-18 and 2026-11-20)

- Everything in the queue is shown and acted on without distinction: a task
  from this session and one inherited from an earlier run look alike to Pause
  all, Stop all and the rail.
- What a session can do is derived on the server from its progress, never from
  the state name. Keep `NONE` and `CONTINUATION` for live sessions. An
  interrupted task has no session and no place in the queue (user, 2026-12-25).
- A paused run waiting for custody to resume keeps its continuation: Pause all
  returns it to paused, closing the app saves it as paused, and it is not safe
  to close.
- Temp recovery deletes other runs' temporary files in the target folders a run
  touches ([EXECUTOR](EXECUTOR.md)). That stays safe under a durable pause only
  if a paused run owns none. Today's pause at an operation boundary suggests
  so; C7's design must confirm it.

**Closing the app** (C5 for unstarted work, C10 for the close flow.
User decisions of 2026-11-20, 2026-11-24 and 2026-12-25.)

- Today a window close cancels every session and shows "Closing safely…" until
  they settle. Instead, closing while anything runs immediately applies Pause
  all, as Stop all does, then asks for confirmation with counts. The counts come
  from the host's own facts, as in Close finished tasks, never from page state.
- On regret nothing further happens, and everything stays paused or held.
- On confirm, paused and pending sessions keep what the recovery store already
  holds and are not canceled. Running scans and plans are canceled. The window
  closes once all have settled and says what it waits for ("Closing: waiting
  for 3 tasks to stop").
- With nothing running, it saves and closes without asking.
- Windows sign-out and shutdown, including Windows Update restarts, allow no
  dialog and end the app after a short grace period. NamiSync pauses and saves
  what it can in that time, and the rest comes back interrupted.

### For Segment D

**Browse page** (D1–D3, D5 and D8, user, 2026-11-19 to 2026-11-22). One page with two cards.

- **Browse card.** Answers "what exists in A and B, and how do they differ?"
  without planning a sync: a title, two path boxes and one row with the button
  and options, so it stays shorter than Sync's Setup.
- **Storage card.** A path box with Scan on one row, then the Volume overview.
  A path scans that folder; a volume row scans the whole volume.
- **Moving between them.** A folder shown on the Storage card can be compared
  with another on the same page. Send to Sync opens a new Sync task's Setup
  draft prefilled with a comparison's paths, as Edit setup prefills one, and
  never closes the Browse task.
- **Tasks.** Every started comparison or disk usage scan is a rail task and
  counts toward the task bound. Pause all and Stop all treat a running one as a
  scan and leave a finished one alone. After a restart an open one keeps only
  its paths and the ledger switch, and offers Scan.
- **Ledger switch**, on comparisons only, off by default. Off, both scans stay
  in memory and the ledger is never touched. On, they run as ordinary Inventory
  scans, so last-observed times, last-used paths, evidence status beside each
  file and Checksum adoption come with them. There is no read-only ledger mode:
  it would duplicate Inventory's stale and missing reconciliation without its
  writes. Volume-wide disk usage scans never record.
- **No recents from read-only use** (disk usage scans, and comparisons with the
  switch off). They would make a read-only page create and write the ledger. If
  wanted later, they belong in UI state.
- **Row limits.** Up to 150,000 rows, with an advisory past 120,000: before the
  scan only when an earlier recorded scan gives a count, and during it when the
  count passes 120,000 ("approaching the limit; a narrower folder avoids a
  refusal"), without stopping it.
- **Navigation.** Back, Forward and the breadcrumb move between folders of the
  tree in memory and rescan nothing. Browse home (the two cards with the
  current paths) acts as the task's setup; Back from it without submitting
  returns to the snapshot unchanged.
- **New snapshots.** Submitting a rescan, another folder, volume or comparison
  replaces the task under Edit setup's model, invisibly and without
  confirmation, since only a rebuildable snapshot is lost. It is a replacement
  because each start holds a response slot until its task closes; an in-task
  model becomes possible with Command-result retention. A tab keeps one
  snapshot, released when the new scan is admitted, and there is no Back across
  snapshots. A canceled new scan leaves "Canceled: Rescan, or go back to
  Browse".
- **While a scan runs** Browse home stays available, and submitting from it
  cancels that scan without confirmation, because stopping a read-only scan
  loses nothing. Today's replacement refuses until the old task's session is
  released ([INTERFACES](INTERFACES.md#replacing-a-task)). The first Browse
  workflow has to add that step.
- **Snapshots go stale, harmlessly.** Rescan gives the current census. A
  comparison reads nothing again until Rescan. Disk usage keeps the folder tree
  and totals and lists the focused folder's files from disk.
  - Full walks, including a rescan of one subtree, wait for volume custody.
    Listing one focused folder does not: it is a read-only glance, bounded by
    the per-folder entry wall and a deadline.
  - Every live listing goes through the scanned root's admission and descendant
    guards, so a folder replaced by a junction or a file is refused, not
    entered.
  - Snapshot totals and live names stay apart under "Changed since scan". The
    view never rescans by itself.
  - A missing, unreadable or refused folder, including a vanished Back target,
    keeps its snapshot sizes and shows "This folder no longer exists or can't
    be read" with Rescan and a way to the parent, never an error dialog or an
    endless spinner. Shell actions on a vanished item say it was not found.
- **Sorting.** Every table on the page sorts, through the shared table. Which
  columns sort depends on server and bridge support. Rows with no value in the
  sorted column sort last in both directions.

**Volume overview** (D1; user, 2026-11-19). The Storage card lists each lettered
volume, as Explorer's "This PC" does. It reads volume metadata only: no scan, no
ledger.

- Each row shows letter and label, space, disk type (SSD, HDD, optical,
  removable, network, RAM disk), connection (SATA, NVMe, USB, SAS, virtual) and
  filesystem. Space reads "120 GB free of 1 TB" beside a used-space bar in the
  progress bar's style, exposed as a meter, in the warning color when nearly
  full. The bar's indeterminate animation shows a drive still being read or a
  running disk usage scan. Clicking a row starts a volume-wide scan.
- **Sources.** All but the total size and removability are read today: letters,
  bus type and seek penalty in `core/disk_topology.py`; drive class, label,
  serial and filesystem in root authority; free space in preflight, whose call
  also returns total and used.
- **Honest unknowns.** The label shows only what Windows reports, unlike
  scheduling, which counts unknown and USB disks as spinning. A volume over
  several disks, or a driver that does not answer, shows "Unknown". RAM disks
  often report as fixed disks and are labelled only when Windows says so. USB
  device strings name the bridge, not the media.
- **No media.** Path queries fail with error 21. Show "No disc" when the drive
  class is removable or optical, and "Not ready" for a fixed drive.
- **Bounds.** Query each drive independently, off the UI thread, with a 3 s
  deadline. An unreachable network path blocks for 13 s to over 120 s and cannot
  be canceled, so use daemon threads (a pool worker would hold process exit)
  with at most one outstanding query per drive. The row shows "Not responding"
  while others render, and a late answer replaces it. Network drives are listed,
  but Disk usage refuses remote roots and says so. The list refreshes on open
  and on request.
- **Measured** ([EV-0040](../evidence/EV-0040/README.md) `volume/`): every query
  works unelevated, local ones answer in microseconds, and none wakes a sleeping
  SATA disk. The seek-penalty property told the machine's HDDs from its SSDs. A
  USB disk behind a bridge never entered standby, so USB is untested.

**Comparison** (D2 and D3, user, 2026-11-20 to 2026-11-22)

- Difference means existence and metadata only. The data always comes from
  fresh scans. The verdict comes from the planner's own comparison, called as a
  pure function, so Browse never says "same" where Send to Sync would plan an
  update. That comparison is private to `modules/planner.py` today.
- One merged tree table, not two side by side. Rows match by relative path.
  Columns: Name, Status, A size, B size, A modified, B modified. Order and
  styling may change at or after implementation.
- Status is Same, Differs, Only in A, Only in B, a file-versus-folder mismatch,
  a name differing only in case, or unreadable. It is a column because color
  cannot carry it alone. Folder rows show a count ("3 differences").
- A folder on one side only is one row ("Only in A, 12,345 items") that expands
  to its contents. One-sided rows follow the active sort. A Status filter (All,
  Differences, Only in A, Only in B) handles large one-sided sets.
- Checksums are not a column. With the ledger switch on, Details says whether a
  pair's checksums agree or differ.

**Disk usage view** (D4–D6) and **Shell actions** (D7) are specified under
[Disk Usage View Detail](#disk-usage-view-detail).

### Specified Ride-Alongs

[Ride-Alongs And Later](#ride-alongs-and-later) owns their order.

- **Verification open lookahead.** [PERFORMANCE](PERFORMANCE.md#verification-overlap-scope)
  states the investigation and what any change must preserve.
- **Small-file copy batching.** Design grouped parent-directory flushes and
  grouped ledger commits together. Keep durability before an item is
  acknowledged, and define how published files settle after interruption, pause,
  cancellation or retry. Directory flushes alone saved about 0.22 ms per 4 KiB
  file ([PERFORMANCE](PERFORMANCE.md)).
  Grouped commits move the moment a writer's last write lands, so recheck when
  its database claim is released ([DATABASE](DATABASE.md#maintenance-claim)).
- **Unbuffered source reads.** Compare with buffered sequential reads on
  controlled cold-source workloads, and implement only for a proven end-to-end
  throughput or cache-pressure benefit. Preserve small-file behavior, source
  admission, exact tail and hash semantics and bounded buffers; reconcile
  source and target alignment and the capability fallback. Existing results
  establish no integrated cold-read gain.
- **Replacing a paused run** (user, 2026-11-20 and 2026-11-21; deferred
  2026-12-23). The kept design, for a later row:
  - The new task's session is admitted waiting on its predecessor, so a refused
    start costs nothing; then the paused run is canceled. Submitting asks for
    confirmation, since the paused run could still resume. A paused run waiting
    to resume counts as paused.
  - Each session carries a hold reason: none, held by the user, or waiting on a
    predecessor. Resume, Resume all and a relaunch release or restore user
    holds only; nothing but the predecessor's settlement ends the wait.
  - When the cancel settles, its terminal is recorded in History, the new
    session becomes an ordinary pending one and the old task closes under the
    ordinary routing.
  - If the cancel fails, has an unknown outcome or passes its deadline, the new
    session is canceled instead, which affects no files, and the old task stays.
    The two runs never overlap.
  - A replacement still waiting when the process dies is dropped; the old
    task's saved state wins.
- **Retrying part of a plan** is dropped: replanning after a partial run already
  yields only the remaining work. Revisit only if rescanning large HDD trees
  measures as a real cost.
- **Rail multi-select.** Ctrl and Shift selection, as browser tabs have, is
  optional. It needs listbox keyboard and screen-reader semantics and a selected
  set distinct from the current task.
- **Session cleanup** (user, 2026-11-20). The user explicitly cleans up
  NamiSync-owned temporary files and `.synctrash\<run-id>`. Volume custody shows
  that nothing uses the volume now, not that a saved run gave up its artifacts,
  so cleanup touches only runs whose History record is terminal. A pruned run
  keeps that status. Artifacts of paused, held, unknown or unrecorded runs are
  kept and counted ("Kept 3 folders from runs that haven't finished").
  Maintenance that touches files takes volume custody through the dispatcher.
- **Command-result retention independent of task lifetime.** All tasks share 48
  retained inventory command entries (Refresh, integrity, visibility) that live
  until Close, so one long-lived inventory task can exhaust them for others.
  Design bounded retirement of settled results that keeps unresolved
  original-outcome recovery and never lets a retired command run again.
  Coordinate adapter replay with application receipt ownership; a larger cap
  alone does not solve it. The service's visibility receipt is the only barrier
  against a replayed visibility id applying a no-op or stale row, since the
  ledger stores none for them; retiring it needs a tombstone or another guard.
- **Specific I/O errors.** Typed causes beyond the generic `IO_ERROR`.
- **Drive-type awareness.** Under scheduling's rule that unknown and USB disks
  count as spinning: a notice when a scan runs on a spinning disk, separate HDD
  and SSD time estimates, and possibly parallel folder listing on SSDs, only
  after measurement shows it helps. HDD scans stay serial. Also not built: a
  quiet advisory for a volume whose disk cannot be read ("Couldn't tell which
  physical disk this is; it may share the disk with other work"; user,
  2026-11-20). Such a volume is scheduled by volume alone, never refused.
- **Verify-only batches.** Batch standalone verification folders. The Setup
  runner admits source and target pairs only, so this needs a reviewed Setup
  change.
- **Recent locations.** Sync recents stay a query over ledger runs: History
  stores path text, not volume identity, and has its own retention. To study:
  one ledger-owned last-used record per location and purpose (sync source or
  target, inventory root, browse), written only by runs; pairs planned but never
  executed are not recorded (user, 2026-11-20).
- **Completion notification.** Taskbar flash and taskbar progress need no
  registration and work today at the call level. A toast banner appears only for
  a registered app: a per-user `HKCU\Software\Classes\AppUserModelId\<id>` key
  with a display name is enough, without a shortcut. Unregistered, every call
  succeeds and no banner shows. Clicking a toast after the app has exited still
  needs a COM activator or a shortcut's launch arguments
  ([EV-0040](../evidence/EV-0040/README.md) `notify/`).
  - **Registration** (user, 2026-11-24). A Settings item turns toasts on and
    writes the key; turning them off removes it, at any time. With toasts off,
    NamiSync writes nothing to the registry and still flashes the taskbar and
    shows progress. Accepted: deleting the app while toasts are on leaves the
    key behind. A release note and a CLI equivalent are welcome, but the in-app
    control is the commitment.
    Delivery updates [INTERFACES](INTERFACES.md)' statement that launch needs
    no registry installation, and FEATURES' Completion Notification.
- **Native Fluent overlay scrollbars**
  ([EV-0055](../evidence/EV-0055/README.md); pywebview 6.2.1, runtime
  158.0.4370.61).
  - Two routes work: replace pywebview's WebView2 environment with a host-built
    one that sets `ScrollBarStyle = FluentOverlay`, which pywebview cannot
    carry, or set `--enable-features=OverlayScrollbar` through the process-wide
    `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS`. A feature both enabled and disabled
    ends up disabled, so an inherited value can cancel either. NamiSync neither
    reads nor clears inherited `WEBVIEW2_*` variables.
  - Any element styled with `::-webkit-scrollbar` keeps its classic 10 px bar,
    so adoption means deleting the CSS approximation, retiring
    `--scrollbar-size` and the thumb tokens, restoring the 24 px inline-end
    shell padding, giving the headed test hosts the same switch and rewriting
    the width, gutter and thumb-hover assertions.
  - Gutters collapse to 0 and columns stay aligned, but the thumb would paint
    over the last column and the sticky header. Hover expansion, the overlay
    over a sticky header and a real high-contrast theme were not observed.
- **Drag-and-drop Setup.** Each path field is its own drop target, with no
  guessing of source or target order. One dropped folder goes through the same
  admission as a picker choice. A file gets the existing "not a folder" refusal,
  and several items are refused with guidance. Findings
  ([EV-0040](../evidence/EV-0040/README.md) `drop/`,
  [EV-0041](../evidence/EV-0041/README.md)):
  - The page forwards `dataTransfer.files` with
    `postMessageWithAdditionalObjects`, and the host reads each
    `CoreWebView2File.Path`. `FileSystemHandle` objects arrive as null.
    pywebview's own helper matches by bare file name, so NamiSync needs its own
    bounded handler.
  - The host bounds item count and message length before parsing. A folder and a
    file look alike, so it decides by its own stat; names and kinds reported by
    the page are untrusted.
  - The message must be an object, never a three-element list. pywebview's
    handler sees it too and logs a caught `ValueError` each time, which must
    stay out of NamiSync's log.
  - A real drag of a path longer than about 260 characters arrives empty, so an
    empty drop points the user to Browse.
  - The page must prevent dragover and drop on the whole window: otherwise
    Windows opens the dropped item in its default app.
  - UNC paths are unchecked.
- **Easier exclusions** (user, 2026-11-20). Plan and Inventory row menus offer
  "Exclude this folder", "Exclude this file" and "Exclude files like this". Each
  composes a pattern, shows it and its effect before applying it, and starts a
  fresh plan or scan; a reviewed plan's frozen filters never change. Patterns
  get plain-language explanations while typing. Inventory has no user exclusions
  today. Its exclusions belong to one run, as in Sync, and nothing is stored per
  location: an excluded subtree gets no coverage, is never marked missing and
  falls behind until a scan includes it. A sync recording rows inside such a
  subtree is ordinary. Keeping a folder out every time is a preset's job.
- **Progress chart**, with the task header's Status Layout Refinement. The
  compact bar expands into an Explorer-style chart of transfer rate against
  progress. It adds a bounded, progress-bucketed rate series to the task
  snapshot (a new snapshot version), so a page reload keeps the chart. Pause, a
  new phase and a Gap show as breaks, never invented rates. Execution and
  post-copy Verify are separate series.
- **Checksum adoption** (user, 2026-11-20 and 2026-11-21). Copies content
  evidence between locations for metadata-equal pairs, so existing duplicate
  backups gain checksums without hashing. The next Verify confirms or mismatches
  them.
  - **Homes.** First, sync execution: a reviewed, fingerprinted plan option,
    with the adoptable count shown in review, that extends `record_noop`
    ([RECORDER](RECORDER.md)). Second, a Browse comparison with the ledger
    switch on, behind a counted confirmation that plays review's role, possibly
    in either direction. Both call one workflow operation over the db layer's
    conditional primitive. Browse's write takes the shared maintenance claim.
  - **Eligibility.** The origin's evidence is current: its attested stats match
    its current observation and carry no invalidation. The receiving row has no
    evidence. A different existing digest is never overwritten and is reported
    as disagreement.
  - **What it records.** A new provenance naming the original origin (the row
    whose bytes were read) and the number of adoption steps, never the
    intermediate row; adoption may chain. It never advances `last_verified_at`,
    and the state stays unverified. Baseline skips the row, and a later mismatch
    is labelled as differing from the adopted origin. The row says what was
    observed, not that target bytes were read.
  - **It rides on the no-op.** Adoption is recorded only as part of a no-op that
    succeeded, so a failed preflight or live-stat re-check takes it down too. No
    adoption change may relax, bypass or reinterpret those checks, or carry
    other changes in under them. In Browse, the same live-stat re-check is the
    prerequisite.
  - **Evidence that changes after review.** Each pair is checked again as it is
    written: the origin still has the reviewed current digest and the receiving
    row still has none. Any change skips the pair, which is not a failure: the
    no-op is still recorded and the result says "12 adoptions skipped because
    evidence changed since review". A pair that becomes eligible after review is
    never adopted.
  - The new `Provenance` value changes core, ledger and History contracts, under
    their format versions; there are no data epochs.
- **MCP adapter.** Postponed; study it opportunistically. A thin adapter over
  the same service and commands, under [BRIDGE](BRIDGE.md)'s ingress contract.
  Read-only and planning tools come first; commitment follows the CLI's
  fingerprint rule.
- **Scheduling** (user, 2026-11-19). Beyond M2. A reviewed plan run later is
  usually refused by drift, a conditional run ("when this disk appears") would
  preauthorize an unreviewed plan, and recurring runs need a process that
  outlives the window. A planning-only reminder avoids all three: show how long
  ago each recent pair or preset last synced, let presets carry an optional
  "remind after N days" checked at launch and while the app runs, and highlight
  due pairs. Plan tasks are not created unasked. A later design must fit the
  queue contract, or be an explicit, separately reviewed exception.
- **Hydration-proof scanning** (user, 2026-11-20). Postponed, low priority.
  [SCANNER](SCANNER.md#cloud-availability-and-hydration-boundary) states today's
  boundary. The guarantee would be that scan access causes no file-content
  hydration from any provider, apart from namespace population and network
  traffic. The study evaluates a metadata-only, no-recall backend across root
  and ancestor admission, scoped observations, identity fallback and folder
  mounts, preserving errors, identity, sharing and containment. It covers
  online, partially local, local, recall-on-open, virtual-directory, failure and
  changing-residency cases, with provider fetch evidence as well as allocation
  observations. A no-recall flag on single calls is not worth doing alone: it
  would not cover enumeration, and no recall by a scan has been observed. See
  Microsoft's
  [attribute definitions](https://learn.microsoft.com/windows/win32/fileio/file-attribute-constants)
  and
  [placeholder guidance](https://learn.microsoft.com/windows-hardware/drivers/ifs/placeholders_guidance).
- **Location ids for History paths.** Open: whether a run also records location
  ids, so Open in Setup need not re-enter paths as typed text. Sync runs share
  their `run_token` with the ledger's run row.

## Disk Usage View Detail

The Storage card's view answers "what exists here, and what is taking up
space?" for one folder or volume. Plan describes operations, Inventory the
evidence held for a tracked location, and the Browse card how two places differ.
The question also comes up when Plan reports a capacity shortfall on the target,
when `.synctrash` and displaced versions grow, and before a first sync.

### Decisions

- Size is logical (end-of-file) size (user, 2026-11-15).
- A chart of folders sits beside a flat, one-level table of files and folders
  (user, 2026-11-15 and 2026-11-22).
- A scan waits for volume custody and says so visibly (user, 2026-11-15).
- The Storage and Browse cards share a page but not their scans, so neither
  feature blocks the other (user, 2026-11-19).
- The view has its own read-only workflow over the scanner module and a pure
  projection, with no recorder or ledger. It reuses `visible_sequence.py`,
  sibling ordering and the shared table. Inventory cannot serve: it refuses
  above 150,000 rows (a real `F:` holds about 422,000 files in 46,000 folders),
  it would register a location and write every row, and its ignore set hides the
  `.synctrash` and temporary files that take up target space.
- The scan turns off the trash and temp exclusions and labels those entries as
  NamiSync-owned. Areas that deny access (System Volume Information, other
  users' recycle bins, `WindowsApps`) become an explicit "unreadable" entry with
  unknown size, not a failed scan.

### Page

The layout stays cheap to change at or after implementation.

- **Table:** the focused folder's direct children. Columns: Name, Size (with a
  "% of parent" bar) and Modified, plus Contents ("N files, M folders") while
  the width allows. Folders come first by default, or mixed with files when
  sorted by size, ranked by subtree total. Today's sibling sort always puts
  files before folders under Size, and Inventory ranks folders by their own size
  ([PRESENTATION](PRESENTATION.md#search-filters-sorting-and-follow)), so this
  needs its own order. Double-clicking a folder focuses it.
- **Chart:** a vertical icicle rooted at the focused folder, depth left to right
  and size top to bottom, about 4 levels of roughly 90 px. Names run
  horizontally inside blocks; blocks too short for a line rely on hover.
  Clicking a block focuses that folder. Below a width threshold the chart
  collapses behind a toggle.
- A breadcrumb above both re-roots the view, and Back and Forward move between
  focused folders. Hovering a block highlights its row, and the reverse. The
  table is the accessible source of truth.

### Size

- **No per-file opens.** `os.scandir` returns size, modification time and
  attributes from the directory listing itself. The sync scanner's `lstat` per
  entry on NTFS is for file identity, which a space walk needs only for
  directories (loop defense): about 46,000 opens on `F:` instead of 468,000.
  Whether this is a scanner mode or a separate walk is open; the sync scanner's
  behavior does not change.
- **Accepted:** hard links count once per path, and online-only cloud files show
  their full logical size with the cloud indicator. Properties gives the exact
  size on disk.
- **Probe before implementation.** Compare logical with allocated size, and
  listing size with `lstat`, for a file being written, NTFS- and WOF-compressed
  files, sparse files, block-cloned or deduplicated files, tiny files stored in
  the MFT, hard links and online-only placeholders. Record the results in
  PERFORMANCE. A surprising divergence reopens the logical-size decision.
- **Volume summary.** A volume root shows used space beside the scanned total.
  The difference is one "Not scanned" entry (user, 2026-11-20) for what cannot
  be walked and what NamiSync chooses not to walk. Its details say it also
  includes the difference between file sizes and space on disk. A negative
  remainder shows no size.

### Scale

- **Retain directories only:** one entry per directory with parent, name,
  subtree totals for files, folders and bytes, and its direct-file count and
  bytes. Memory grows with folders, not files, and the chart needs only this
  tree.
- **Read files when a folder is focused.** The table lists the folder's direct
  entries afresh; its folder rows come from the tree. If the direct-file total
  differs from the scanned one, the header says "Changed since scan" and offers
  Rescan for that folder.
- **Bounds.** Directory count and direct entries per directory each need a wall,
  sized from measurement, including directory-heavy shapes such as
  `node_modules`. The table still serves windows of 1 to 256 rows.
- **The per-folder wall is not a refusal** (user, 2026-11-19). Past it, the
  listing keeps only the largest few thousand files, in memory bounded by that
  count, plus a summary row ("and 1,170,000 smaller files, 40 GB"). Size order
  stays correct; name order is unavailable, and the header says why.
- **System volume** (user, 2026-11-20). A volume-wide scan never reads the
  Windows folder, resolved with `GetWindowsDirectoryW`; its space falls into
  "Not scanned". It is skipped for its low utility. Everything else is walked,
  including Program Files and large `AppData` trees.
- **Measure first:** walk time and peak memory on a large real volume,
  listing-only against per-entry `lstat`, recorded in PERFORMANCE.

### Chart

- An icicle, not a sunburst or a treemap (user, 2026-11-22): it compares lengths
  on a common baseline and keeps labels horizontal, and a treemap's one
  strength, showing files, is the table's job. Hand-written SVG rectangles, with
  no third-party chart library, keep the packaged-asset rules intact.
- The server lays it out from the focused folder. Each level draws only the
  largest *N* child folders (about 5) whose share passes a threshold (such
  as 2% of the focused folder). The rest, parent total minus drawn children, is
  one neutral block. No merge pass is needed, and *N* × depth fixes the payload.
- The chart is `aria-hidden`; the table, breadcrumb and keyboard focus carry the
  same navigation. Forced colors use system colors with outlines.

### Session Behavior

- **Waiting for a volume.** A scan takes ordinary volume custody. While it
  waits, the view names the blocking task with a link: "Waiting for *task* to
  finish on F:. Pausing it lets this scan run now; it resumes after the scan."
  The dispatcher stays domain-blind; the adapter maps the blocking session to
  its task.
- **Cancel and Rescan, no Pause:** a read-only scan has no continuation worth
  keeping.
- **Settled only at first.** The chart appears when the scan completes; until
  then the progress bar is indeterminate. A progressive chart is a later option.

### Shell Actions Detail

Copy Path, Open in Explorer and Properties, wanted for rows on every page
whether or not disk usage lands. The actions exist nowhere today.

- **Plumbing.** A bridge command carries a server-owned node id, the server
  resolves it to a path and a host callable acts, as the folder picker does. The
  browser never supplies path text. Copy Path uses the host clipboard, Open in
  Explorer `SHOpenFolderAndSelectItems`, Properties `SHObjectProperties` on a
  COM-initialized (STA) host thread. Never `ShellExecute` "open" on a file: that
  would launch it. Each command needs BRIDGE ingress bounds and a DEFENSE note
  for the new external effect.
- **Plan and comparison sides.** The user's direction (2026-11-15): Plan prefers
  the target side, copies and updates point naturally at the source, and
  click-through is nice to have. The proposal is never to choose a side
  implicitly. The row menu labels each action, "Source: Open in Explorer" and
  "Target: Open in Explorer", and offers one only when that side's path exists
  now. A planned copy has no target file yet, so it gets "Target: Open folder"
  if the parent exists. Move rows label the previous and new paths the same way.
  The comparison table labels its A and B actions alike.
- **Double-click.** Plan and the comparison table have no double-click shell
  default. One-sided views (Inventory, Disk usage) may, because the side is
  unambiguous. In Disk usage, double-clicking a folder focuses it, and opening
  it in Explorer lives in the context menu (user, 2026-11-22).
- **Changed drive letters** (user, 2026-11-20). Open in Explorer and Properties
  first compare the drive's current volume identity with the scanned root's. On
  a mismatch they use the volume's current letter if it can be found, and
  otherwise say the drive is not connected. This is a check, not Edit setup's
  full resolution. Copy Path keeps the cached text, which works offline.
- **Missing items** get no Open or Properties (user). "Open containing folder"
  appears when the parent exists, and Copy Path stays (proposed refinement).
- **Mutation boundary.** What the user changes in Explorer or Properties is the
  user's own action. NamiSync adds no delete, move or cleanup path.

### Non-Goals

- No delete, move or cleanup from this view: mutation inside a managed root
  stays plan, preflight, execute.
- No ledger writes, recents, History runs, or background or scheduled scans.
  Checksum adoption does not belong here.
- No elevation and no MFT or USN reading.
  [Change-Journal Scanning](FEATURES.md#scanner) is the route to faster rescans.
- No duplicate finder, which belongs to ingest, and no network shares, which
  admission refuses.

### Open Questions

1. Chart palette: a single accent or neutral lightness ramp by depth, with the
   hovered or focused path emphasized (proposed), or a hue per top-level branch,
   which conflicts with the [reserved semantic hues](FEATURES.md#desktop-ui) and
   needs an explicit user decision.
2. Whether Plan's capacity link ("See what's using target space", opening this
   view on the target with `.synctrash` highlighted) belongs in the first slice.
3. Level count, *N*, threshold and collapse width, tuned on real volumes.
4. Wall values, after measurement.

The proposed sequence is in [Segment D](#segment-d--look-before-syncing).
