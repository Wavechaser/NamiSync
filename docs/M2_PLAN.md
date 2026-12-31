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

**Work order (2026-12-31).** Segment D is closed through
[D15](#storage-completion-and-accounting-disclosure). Segment S is closed. S1–S53 are complete,
including the [S45 and S51 follow-ups](#sixth-pass--removing-redundant-work).
[O1–O8, O27 and O28](#segment-o--optimization) are complete.
The first [bugfix pass](#first-bugfix-pass) is complete.
The three [closeout fixes](#closeout-fixes) are complete.
The [second bugfix pass](#second-bugfix-pass) addressed 20 entries.
The [sibling review](#m2-sibling-review) closed O29 and O30 and three small fixes.
[O31–O37](#memory-per-sync-and-inventory-row) and
[O38–O42](#browse-and-locations) are active in Segment O.
Segments A, B and C remain closed. [G25–G28](#segment-g--gui-polish)
and [G29–G30](#background-task-feedback) are complete.
[G31–G34](#storage-database-and-notifications) are complete. Release remains
proposed. The [shared switch](BUGS.md#bug-0513) and
[rail styling](BUGS.md#bug-0510) remain open for later review.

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
- **Candidates only.** The [long-path display issue](#unowned)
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
| 2026-12-20 | B3b | Guidance names a step that does not address the condition, or is unsafe where it is read | database maintenance and History guidance | `4f616f06`, `75e09fe0`; [BUG-0446](BUGS.md#bug-0446) | met by B23. O22 closed BUG-0446 |
| 2026-12-20 | B3b | A location id read from one ledger is used against the ledger that replaced it | Setup, its queued pairs and folder admission | `a32ecc7d`; BUG-0460, BUG-0461 | met for a restore in the same window; B22 covers other processes |
| 2026-12-22 | B3c | After an interrupted replacement, a missing main is treated as an empty or new database and the original kept beside it is left out | database checks, locations, History and startup | BUG-0454, BUG-0455, BUG-0456; `a24f3d5b` | not applied; the instances were fixed together by the user's decision |

Checkpoints:

- **M2-B1 Window framing** (complete, 2026-12-14; `4b86a01a`). With Mica, the page
  extends into the native caption area and its header is the drag strip;
  without it the window keeps the stock caption.
  [DESKTOP_UI](DESKTOP_UI.md#window-frame) and
  [INTERFACES](INTERFACES.md#window-frame) own the contract. Evidence EV-0056; spike
  EV-0040 to EV-0044.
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
  [DESKTOP_UI](DESKTOP_UI.md#locations-and-database) own the behavior.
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
  not replaced ([deferred](#unowned)).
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
  [BUG-0483](BUGS.md#bug-0483) and [BUG-0488](BUGS.md#bug-0488).
- **M2-B11 Task annotations** (complete, 2026-12-23; `bc4ae4fe` to `8dc500ec`).
  A run in History can carry one plain-text note. [HISTORY](HISTORY.md#notes)
  owns the store, [DESKTOP_UI](DESKTOP_UI.md#run-note) the editor. The run list
  can show notes later. A generic annotation framework, a live task editor, note
  search and lineage UI are not planned here. Open:
  [BUG-0470](BUGS.md#bug-0470).
- **M2-B12 CLI parity** (complete, 2026-12-15; `ef35014c` to `d4d67df6`). The
  command line gains the desktop's commit, selection, verify and ledger actions,
  and machine output. [COMMANDLINE](COMMANDLINE.md) owns it.
- **M2-B12a Commit tokens** (complete, 2026-12-14; `ef35014c`). A reviewed plan
  is committed by a token that matches only that plan, selection and ledger
  ([COMMANDLINE](COMMANDLINE.md#commit-tokens)).
- **M2-B12b Run-scoped verify** (complete, 2026-12-14; `1bed0da7`).
  `verify --run` checks exactly the files a run copied, or refuses with the
  reason ([COMMANDLINE](COMMANDLINE.md#run-scoped-verify)).
- **M2-B12c Machine output and agent review** (complete, 2026-12-14;
  `c98303da`). `--json` gives one result object for every command, and a sync
  review can write all its operations to a file
  ([COMMANDLINE](COMMANDLINE.md#machine-output)).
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
  recovery, [BRIDGE](BRIDGE.md#preset-values) the commands.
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
  [BUG-0465](BUGS.md#bug-0465) and [BUG-0468](BUGS.md#bug-0468).
  - The user ranks this kind of defect below executing an invalid plan but still
    meaningful, because a record attached to another folder's files makes the
    evidence untrustworthy.
- **M2-B23 One owner for database guidance** (complete, 2026-12-20; `a9a5779c` to
  `75e09fe0`). One module words the next step after a database or History problem,
  once for the command line and once for the desktop, so no printed command acts
  on another pair. [INTERFACES](INTERFACES.md#database-guidance) owns it.

### Segment C — Work Survives The App

- **Aim.** Keep Setup, committed work, paused runs and the queue across a
  restart without acting on stale authority.
- **Entry.** A3, A5, B8, B9 and B10 are complete. See the
  [recovery rules](#for-segment-c).
- **Initial exit** (2026-12-26, at `ca9e58ef`). One integrated review covered
  C1–C11, including optional C9. Relaunch preserved the queue and saved
  progress. Interrupted Sync tasks offered fresh planning. A changed
  target blocked a held execution. Stay and CLI exit left restored Sync
  and Baseline paused until their separate Resume and Cancel actions.
- **Non-goals.** Scheduling, resuming work that died running and the
  [deferred replacements](#unowned).

**Recovery fixes after reopening (2026-12-26).**
The three reported cases reproduced. Handled refusals now clear the
[opening mark](DATABASE.md#desktop-recovery) (`5a286937`, `5097d8fc`).
The user approved scoped repair of corrupt saved inputs after deletion
also failed. The owner preserves sibling inputs and rebuilds only with
an empty queue ([BUG-0503](BUGS.md#bug-0503), `489d259e`). Resumed
preflight failures retain a bounded reason ([BUG-0504](BUGS.md#bug-0504),
`df2164a7`, `e0d2b69f`).

**Final exit (closed 2026-12-26, at `e6455fd0`).** Sync reuses the
compressed plan and writes bounded batches directly from its validated
checkpoint (`cc4643b8`, `fbd50714`). Legacy pauses remain readable.
After [BUG-0507](BUGS.md#bug-0507), the renewed [desktop pause gate](PERFORMANCE.md#desktop-pause-at-session-end)
passed at `5b23bd6f`. One second remains optional. Integrated review
covered C1–C11 and the follow-up changes. Serial tests passed 11,821
with six environmental skips, all 13 import contracts held and all
26 installed private-desktop journeys passed. Physical drive swaps and
actual Windows sign-out were not exercised.

**Drive fixes.** Blocked Sync Resume names the affected side and the
original path requirement ([BUG-0505](BUGS.md#bug-0505), `71394913`).
Setup ([BUG-0490](BUGS.md#bug-0490), `9b79dab6`, `dfdbec0c`) waits
for both checks before adding a pair. Host admission refuses
changed volumes and requires an explicit recheck or reselection. An
expired typed choice can be checked by the next Create.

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
reviews. C6 was independent and optional C9 shipped separately.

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
| 2026-12-25 | C1 | The list and the save independently place a task among its neighbors | Task rail and recovery | C1 order cases below | Met at `341d2e73` |
| 2026-12-25 | C5 | Controls infer permission separately from a partial view of the task | Restored checks | [BUG-0342](BUGS.md#bug-0342), C5 | Met, shared rule and menu gestures |
| 2026-12-25 | C5 | A direction names a control the page no longer offers | Stop all after an interrupted load | [BUG-0335](BUGS.md#bug-0335), C5 | Met, from cancellation through release and relist |

#### Recovery checkpoints

- **M2-C1 One recovery writer and durable admission** (complete, 2026-12-25,
  `341d2e73`, accepted at `b3dc8ef1`). [Database](DATABASE.md) owns
  the exclusive desktop store, repair and maintenance reads. [Dispatcher](DISPATCHER.md)
  serializes admission with shutdown. [Interfaces](INTERFACES.md) saves
  Setup and replacement disposition before publication and retires tasks
  on explicit Close. A definitely unsaved independent plan can finish in
  memory with a warning. It cannot Execute. C2 owns reopening tabs.
  - **Order.** The user approved one host sequence for saved ids, shells and
    provisional starts. Display and persistence project that sequence.
    Web `test_replace_task` covers late Plan again publication and repeated
    replacement beside retained descendants. Web `test_recovery` checks
    cold order across two launches. Both pre-commit cases matched the
    split decisions in A9 and A13c (compared BUG-0336, 0337, 0341, 0342).
  - **Gate.** Independent change and integrated reviews (889 focused
    passes), 17 process-death cases,
    11,505 ordinary passes with six environment skips, 13 import
    contracts kept and 21 private-desktop journeys passed across reruns.
    `28686c7c` separately corrected the Inventory selection check
    ([BUG-0500](BUGS.md#bug-0500)).
- **M2-C2 Reopen tasks and Edit setup** (complete, 2026-12-25, `c0625ba0`).
  [Interfaces](INTERFACES.md#reopening-saved-tasks) restores admitted Setup
  after pair adoption in host order, preserving the 127+1 limit, predecessor
  links and Close behavior. [Reopened Setup](DESKTOP_UI.md#reopened-setup)
  offers Edit setup, Full scan for Inventory and Plan again with default
  selections for Sync. Opening a tab starts nothing. No auxiliary Refresh,
  session, review or selection is replayed. C3 handles unknown outcomes.
  - **Gate.** Independent diff and integrated reviews (596 focused passes and
    an isolated relaunch of 127 saved Sync plans), 11,519 ordinary passes
    with five symlink privilege skips and one missing exFAT volume, 13 import
    contracts kept and 22 installed private-desktop journeys passed. Web
    `test_recovery` exercises two cold launches after owner death.
    `test_edit_setup`, `test_replace_task`, `test_close_tasks` and
    `test_task_shell_headed` cover volume changes, Back, refusal, lost
    replies, retained tasks, capacity, repeated Close and fresh starts.
- **M2-C3 Distinguish interrupted runs from live work** (complete, 2026-12-25,
  `81851eff`). [Reopened tasks](INTERFACES.md#reopening-saved-tasks)
  reconcile admitted identity under exclusive ownership. Retry starts
  fresh. [History alone](HISTORY.md#incomplete-runs) offers no recovery controls.
  - **Gate.** Independent diff review corrected run links after an unrun
    execution. Integrated review passed 183 tests and killed owners on
    both sides of History finalization after two copies. Two launches
    preserved operations, files and audit. The native ordinary run passed
    11,539 with six skips and one path-name guard failure. Renaming the
    task variable cleared all eight guard tests. All 13 import contracts
    and 22 private-desktop journeys passed.
- **M2-C4 Commit one reviewed execution** (complete, 2026-12-25, `edb4b39b`).
  [Desktop admission](INTERFACES.md#uncertain-execution-admission) saves
  the reviewed revision, commitment and run before scheduling. A lost
  response recovers one decision. An uncertain save locks the review.
  Only Setup survives for replanning. C5 owns unstarted holds.
  - **Gate.** Independent diff and integrated reviews passed. Four bridge
    cases each reopened twice in new processes. Uncertain commit and
    rollback, cancellation and completion preserved zero, zero, zero and
    two operations respectively. The ordinary suite passed 11,554 with
    six skips, plus 13 import contracts and 22 installed journeys. Incomplete
    scan exclusions and preflight, the first recorder and exact recorder
    reopen remain intact. No wider coverage consolidation.
- **M2-C5 Restore the queue held** (complete, 2026-12-25, `1a4e0c17`).
  [Desktop recovery](DATABASE.md#desktop-recovery) preserves admitted
  executions and integrity checks that never started. [Workflows](WORKFLOWS.md#opening-an-unstarted-admission)
  validate the original run and scope. [Resume all](INTERFACES.md#reopening-saved-tasks)
  opens eligible work even on unvisited tabs. Stop withdraws it.
  [Ordinary exit](DISPATCHER.md#teardown) keeps it. Scans start fresh.
  Running and paused continuations remain outside C5.
  - **Controls.** The user approved one rule for follow-up actions on a
    [saved check](DESKTOP_UI.md#reopened-setup). Only a confirmed hold
    offers Open anyway after an interrupted load. A canceling session
    can still be active. Rail and Setup keep the cancellation visible
    through release and a later task list.
  - **Gate.** Independent diff and integrated reviews passed. The integrated
    reviewer ran 387 focused cases and 11 installed journeys. Independent
    probes exercised an interrupted load beside a held Baseline, linked
    Verify with exclusions, and Resume all racing Stop all. Two relaunches
    preserved scope, audit and withdrawal without replay.
    The ordinary suite passed 11,621 with six skips, all 13 import
    contracts held and 25 installed private-desktop journeys passed.

#### Further recovery work

C6 through C11 shipped in order. C9 was optional for Segment C and release.
- **M2-C6 Show cross-process waits** (complete, 2026-12-25, `b5f713f7`).
  [Volume waits](DISPATCHER.md#holds-and-waits) reach the task rail and
  [CLI](COMMANDLINE.md#machine-output) without altering progress or History.
  Independent diff and integrated reviews passed, including both holder
  directions, release, owner exit and real Ctrl+C. Ordinary tests passed
  11,629 with six environmental skips, 13 import contracts held and 25
  installed private-desktop journeys passed. [Wire v8 timing](../evidence/EV-0067/validation.json)
  passed on the clean feature commit.
- **M2-C7 Resume a paused execution** (complete, 2026-12-25, `bf19ac80`).
  [Paused Sync](WORKFLOWS.md#opening-a-paused-execution) resumes the same
  run, including published copies and linked Verify. [Bulk controls](DISPATCHER.md#state-and-runner-ownership)
  preserve unopened pauses. Definite save failures warn of a live-only pause.
  Independent diff and integrated reviews passed. Four pauses on one run
  preserved file identities and pinned History pages with no duplicates.
  The ordinary suite passed 11,676 with six environmental skips, 13 import
  contracts held and 25 installed desktop journeys passed.
  [BR-G-42](../evidence/EV-0068/validation.json) passed on the clean commit.
- **M2-C8 Resume standalone integrity checks** (complete, 2026-12-25, `fc8cee67`).
  [Saved checks](WORKFLOWS.md#opening-a-paused-integrity-check) retain
  completed results and follow pending rows within scope. A pending row
  that disappears or leaves scope gets one Not checked error. Missing still describes
  a missing file. Restored copied checks retain the [execution link](BUGS.md#bug-0501)
  (`28d0321c`). Independent diff and integrated reviews passed. Ordinary
  tests passed 11,733 with six environmental skips and all 13 import
  contracts held. All 25 installed journeys passed after the restored
  check test waited for the ledger to accept row gestures.
- **M2-C9 Recognize related attempts in History** (complete, 2026-12-25, `a6faccb2`).
  [History v12](HISTORY.md#related-desktop-runs) links recorded desktop
  runs on a task and its replacements, including scans and checks.
  Previous run keeps execution priority. Migrated runs stay unlinked.
  Independent diff and integrated reviews passed, including 33 runs,
  a refused replacement, recovery loss and both indexed lookups.
  Ordinary tests passed 11,744 with six environmental skips, all 13
  import contracts held and 25 installed journeys passed. The clean
  [BR-G-42 collection](../evidence/EV-0069/validation.json) passed.
- **M2-C10 Close the desktop** (complete, 2026-12-26, `5361ebb2`).
  [Closing NamiSync](DESKTOP_UI.md#closing-namisync) pauses before one
  decision, including when only a live-only pause or unsent pairs are
  at risk. Saved pauses and holds alone need no prompt. Stale Resume
  requests cannot release them on Stay. [Windows session end](INTERFACES.md#closing-the-desktop)
  allows three seconds without a decision. Independent diff and
  integrated reviews passed. Ordinary tests passed 11,775 with six
  environmental skips, 13 import contracts held and 26 installed
  journeys passed, including native Stay and Confirm. Session-end
  messages targeted a private test window only.
- **M2-C11 Recovery across a restart** (complete, 2026-12-26, `ca9e58ef`).
  Five [process cases](TESTS.md#running-installed-journeys) exercise the
  [launch contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership).
  Exit and forced termination preserved mixed Setup, held work, paused
  Sync and Baseline, and an interrupted task. An unavailable volume was
  simulated for Setup and a Sync root renamed. Separate kills during
  Execute, linked Verify and the exit decision distinguished Retry from
  Resume. Files, ledger, History and rail actions agreed across launches.
  Existing replacement and task Close cases ran again. Independent diff
  and integrated reviews passed. Serial tests passed 11,780 with six
  environmental skips, all 13 import contracts held and all 26 installed
  private-desktop journeys passed.

#### Inherited design inputs

From the Segment A consolidation review (user, 2026-12-03, no consequence
accepted). Recheck at first use. C1 and C8
trace registration, preparation, opening, settlement, audit, disk scheduling,
service registration and dependencies before adding another per-kind list.
C4 and C7 reconcile the plan request and commitment, the runtime's
live execution binding and integrity's checkpoint. C4 checks that incomplete
coverage still blocks destructive choices at selection and preflight.
The [fourth S pass](#fourth-pass--consolidation-below-the-desktop)
records the disposition of the descriptor and shared coverage proposals.

### Post-C saved Sync opening

Both approved outcomes closed after integrated review at `e0dbc6b7`.
Segment C remains closed.

- **Open coordination** — [BUG-0508](BUGS.md#bug-0508) fixed. Short
  [store reads](DATABASE.md) and private reconstruction let other tasks
  finish work while opening is stalled. Tests cover sibling saves, bulk
  controls, withdrawal, started settlement, both exit decisions, late
  publication and relaunch. [INTERFACES](INTERFACES.md#reopening-saved-tasks)
  and [DISPATCHER](DISPATCHER.md#holds-and-waits) own the behavior.
- **Open cost** — Bounded fingerprinting, less duplicate validation and
  fewer temporary objects reduced median full open and Resume reconstruction
  at 90,000 completed copies. [Measurements](PERFORMANCE.md#opening-saved-work)
  include concurrent controls, peak memory and exact recovery checks.
  Full opening missed the diagnostic eight- and five-second goals.

The persisted format and release policy are unchanged. Composition,
ordinary tests, installed desktop journeys and import checks passed.
The [75,000-copy exit gate](../evidence/EV-0073/README.md) passed again.

### Segment D — Look Before Syncing

- **Aim.** Compare folders, inspect storage and optionally adopt checksums
  without planning a sync.
- **Entry.** A7, A8 and B9's Setup prefill are complete. D may overlap C.
  D9 uses [desktop recovery](INTERFACES.md#reopening-saved-tasks) from C2.
- **First exit** (2026-12-27, at `f84a9421`). Both Browse cards, volume overview,
  comparison, checksum adoption, disk usage and shell actions work through
  the GUI. Reopening starts nothing. D10 closed the final review.
- **Non-goals.** Changing files or adopting checksums through Sync.
- **Ledger boundary** (user, 2026-12-26). Comparisons with recording off,
  the volume overview and disk usage perform no ledger reads or writes
  and add no recent entries. [Desktop startup](INTERFACES.md#logging-and-host-startup)
  still initializes the databases. D9's separate task recovery storage
  is unaffected.

**Integrated review** (2026-12-27, base `8752afc9`).
Reviewed D1–D9 across commands, fresh processes
and the installed GUI. [Restart cases](../tests/interfaces/web/test_mixed_recovery.py)
in `07ba2f0e` cover exit with a pending checksum review, process death
during review and interruption after recording A. Files, rail, ledger
and History agreed across restart and explicit resubmission.
Drive menu and polling fixes shipped in
`eacbc9df`, replacement handling in `9ae7a7fd` and [Setup reuse](BUGS.md#bug-0516)
in `0fa64e40`. Independent diff and integrated reviews passed.

The serial run passed 12,032 with six skips. One stale keyboard check failed.
The corrected check and focus probes passed in `0543cf19`. The full
12-worker rerun passed 12,033 with six skips. All 13 import contracts and
30 installed private journeys passed. [Storage diagnostics](PERFORMANCE.md#storage-scan-and-sort-diagnostics--2026-12-27)
suggest measuring root admission reuse before considering sort changes.
No change to filesystem safety or validation. The separate D1 hardware
investigation and shared styling issues stay outside this review.

**Storage root checks** (2026-12-27). After the [hold](PERFORMANCE.md#storage-root-validation-experiment--2026-12-27)
and [no-hold](PERFORMANCE.md#storage-without-a-root-hold--2026-12-27)
studies, the user chose Sync's boundary checks for the read-only
[Storage walk](SCANNER.md#disk-usage-walk), accepting the risk of
transient swaps described in [DEFENSE §2.1](DEFENSE.md#21-supported-environment-and-trusted-computing-base).
The walk has no hold or intermediate root probes, even on child failure.
It shares mounted-root handling with Sync and keeps descendant checks,
focused reads and folder limits. Scanner, workflow and Storage interface
tests passed, including refusal before publication. A read-only exFAT
drive scan confirmed two root checks without directory identities.
Independent diff and workflow reviews passed.

**Numbering** (2026-12-26). D1–D3 keep their numbers. Browse-only checksum
adoption gets D4 in M2. The previous D4–D8 move to D5–D9 in order.

**Desktop delivery.** Complete the user journey in each feature row. Reuse
Plan and the existing desktop controls. Check keyboard access, forced colors
and the default and minimum windows (1280×800 and 1024×640). Leave spacing,
column order, chart proportions and shade choices easy to tune after use.
Visual fine-tuning can follow delivery. For later review, prefer the existing
[gallery](TOOLS.md#editable-gui-launcher) for long paths, one-sided trees,
unavailable drives and uneven folder sizes.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)).
2026-12-27 integrated review pause. Compare B5/B15 (current row vs key
navigation) and C5 (restored permissions). Here the same row remains
current. The session already judges cancellation correctly. Browse mistook
a skipped request for a pending one. Independent review accepted the
narrow reorganization within D on 2026-12-27.

| Mechanism | Consequence | Owner and correction | Acceptance |
| --- | --- | --- | --- |
| An open menu outlives the identity or focus target it captured | A newly identified drive leaves dead actions. A disabled Scan button cannot take focus back. | Reconcile the flat menu at volume paint. Derive the return target when dismissing. [BUG-0514](BUGS.md#bug-0514) | Met. Unchanged polls, identity changes and keyboard focus after disabling Scan. |
| A request to stop is treated as a stop in progress | A pending refusal or unavailable updates can strand a replacement behind a held scan. | Browse checks the session's stop state before submission. [BUG-0515](BUGS.md#bug-0515) | Met. Both cards, delayed refusal and lost updates. Release starts no rejected scan. |

No common state across the two owners. Keep task admission, command
recovery, shell checks and non-Browse controls unchanged.

2026-12-27 second integrated review pause at `6d4fa39b`. Validation
confirmed six reports. The user accepted the D10 corrections. The two
mechanisms also appeared in [B's ledger](#segment-b--see-and-act-on-what-happened)
at B12d/B12e and B13. [BUG-0521](BUGS.md#bug-0521) was a separate omission
from the task list.

| Mechanism | Consequence | Owner and correction | Acceptance |
| --- | --- | --- | --- |
| A definite refusal reaches the page without its reason | An adoption refusal looks uncertain. A failed start offers the wrong remedy. | The workflow reports maintenance and failed writes ([BUG-0518](BUGS.md#bug-0518)). Start classification preserves comparison folder failures ([BUG-0520](BUGS.md#bug-0520)) and pre-existing Inventory and Sync database overlap ([BUG-0522](BUGS.md#bug-0522)). | Met. Bridge checks covered both Sync roots, restart and Rescan. Lost replies and possible commits stay uncertain. No adoption replay. |
| Different causes of an empty result share one explanation | A readable folder appears missing. Matching files appear different. | Storage reports listing failures and permits retry ([BUG-0517](BUGS.md#bug-0517)). Adoption explains eligibility within the reviewed scope ([BUG-0519](BUGS.md#bug-0519)). | Met. Checked missing folders, unsupported names, deadlines and worker capacity. Reviews distinguish metadata, checksum and stale record cases. |

- **M2-D1 Browse page and volume overview** (complete, 2026-12-26).
  [Browse Setup](DESKTOP_UI.md#browse-setup) and independent
  [drive queries](INTERFACES.md#volume-overview) shipped in `4a84d334`.
  Independent review, 11,875 ordinary passes (six skips), 13 import
  contracts and 27 private journeys passed, Inventory on a startup retry.
  Browse exercised both sizes, forced colors, keyboard refresh and exit
  during a simulated network stall. [BUG-0510](BUGS.md#bug-0510) remains
  open on the shared rail.
- **M2-D2 Compare two folders and send to Sync** (complete, 2026-12-26).
  [Comparison review](DESKTOP_UI.md#comparison-review) and the
  [metadata workflow](WORKFLOWS.md#folder-comparison) shipped in `bb50067c`.
  Review covered release, replacement, unreadable roots, stale views and
  ledger-free operation. 11,902 ordinary tests passed with six skips,
  along with 28 private journeys and 13 import contracts.
- **M2-D3 Record a comparison by choice** (complete, 2026-12-26).
  [Optional Inventory writes](WORKFLOWS.md#recording-a-comparison) and
  [one Comparison run per recorded pair](HISTORY.md#recorded-comparisons)
  shipped in `9733e81a` (History decision by user, 2026-12-26). Desktop
  and CLI distinguish confirmed writes, interrupted pairs and incomplete
  coverage. No checksum adoption or Browse recovery. Independent review,
  11,921 ordinary tests (six more skipped), 28 private desktop journeys
  and 13 import contracts passed.
- **M2-D4 Adopt checksums in Browse** (complete, 2026-12-27).
  [Recorded comparison and folder adoption](WORKFLOWS.md#checksum-adoption)
  shipped in `5d6b2d11` after acceptance in `53ced0cb`. Ledger v7 stores
  unverified expectations and [History](HISTORY.md#checksum-adoption)
  records one summary. No single-file action or Sync changes.
  Reopened in `eb6d982b` for [row-id preview](DATABASE.md#repository-rules)
  (`f2cef4c7`), [view reuse](PRESENTATION.md#views-windows-and-selection)
  (`b8b83e22`), [readback cancellation](WORKFLOWS.md#recording-a-comparison)
  (`83fd573c`) and [preview dismissal](BRIDGE.md#browse-values) (`b3a53830`).
  [Measurements](PERFORMANCE.md#checksum-adoption) did not justify another
  evidence representation. Independent diff and integrated reviews passed,
  with 11,972 ordinary passes, six skips, 13 import contracts and 28 private
  desktop journeys in separate runs.
- **M2-D5 Measure disk usage** (complete, 2026-12-27).
  [Two authorized walks of F: and disposable fixture probes](PERFORMANCE.md#disk-usage-study)
  found stale hard-link listings after close and reopened the size decision
  for D6. The study shipped in `7bf3f189` after independent diff and
  integrated reviews. No product changes. Block clones, deduplication and
  cloud files were unavailable.
- **M2-D6 Inspect folder and volume totals** (complete, 2026-12-27).
  [Storage review](DESKTOP_UI.md#storage-review), the [read-only workflow](WORKFLOWS.md#disk-usage)
  and [listing limits](DEFENSE.md#13-stage-6-scalar-and-retention-walls)
  shipped in `83ae8e7c`. The user confirmed listing sizes with a brief
  freshness note and the D5 limits. No ledger, History or recents.
  Independent diff and command reviews passed. The ordinary suite passed
  12,002 cases with six skips and one stale CLI catalog count, corrected
  and verified in its 12-test module. All 446 affected cases passed after
  the final wording and Sync hard-link test. All 13 import contracts and 29
  installed private journeys passed. Volume accounting and cloud attributes
  used fixtures. No chart, shell actions or restart recovery.
- **M2-D7 Navigate space by folder** (complete, 2026-12-27).
  [Storage's icicle](DESKTOP_UI.md#storage-review) and the user's
  [Plan target space link](INTERFACES.md#storage-scans) shipped in
  `ad970b6f`. The user chose adjustable [depth and folder limits](PRESENTATION.md#storage-icicle)
  and adaptive labels. The chart uses the completed scan, with no
  progressive view or Sync changes. Independent diff and command reviews
  passed. The ordinary suite passed 12,011 cases with six skips. After
  the forced-colors correction, 302 affected cases and all 29 installed
  private journeys passed. All 13 import contracts passed.
- **M2-D8 Shell actions across pages** (complete, 2026-12-27).
  [Path actions](DESKTOP_UI.md#path-actions) shipped in `1aece1c3` on
  rows about filesystem objects or pairs. One column groups actions
  by side. The menu opens before availability checks. History items
  keep recorded Copy only. Drives retain volume identity. No format
  change or file launch. Independent diff and integrated reviews passed.
  The ordinary run passed 12,013 with six skips. The six wheel checks
  invalidated by an edit passed with 459 other affected checks. All 13
  import contracts and 29 installed journeys passed across the reruns.
  Properties and one clipboard copy used Windows. Explorer and drive
  reassignment used fixtures.
- **M2-D9 Reopen Browse tasks** (complete, 2026-12-27).
  [Browse Setup](DESKTOP_UI.md#browse-setup) reopens the submitted
  paths and comparison recording switch in `b71cc332`. Only an explicit
  Compare or Scan starts new work. No previous results, approvals or
  shell row identities survive. Keep the [ledger boundary](#segment-d--look-before-syncing)
  and the existing task replacement and History rules. Independent
  diff and integrated reviews passed. The ordinary suite passed 12,029
  cases with six skips, all 30 installed private journeys passed and
  all 13 import contracts held.

- **M2-D10 Final Browse corrections** (complete, 2026-12-27).
  Restored [task cards](BRIDGE.md#implemented-command-map) show saved
  folder labels for all four task kinds before selection (`4bbb89b4`).
  [Storage](INTERFACES.md#storage-scans) explains failed listings
  (`e878c75a`). Start refusals (`0da77b14`) and
  [checksum adoption](WORKFLOWS.md#checksum-adoption) distinguish known
  outcomes from uncertainty (`e59b41ff`). Independent diff and integrated
  reviews passed after clearing stale comparison guidance on edit
  (`82677083`). The final serial suite at `72145dff` passed 12,049
  tests with six skips. All 13 import contracts held. All 30
  installed private desktop journeys passed with release checks
  independent of card labels (`f84a9421`). Close during restore and
  Setup passed on a separate startup retry.

#### Storage follow-up

Reopened and closed 2026-12-31. D1–D10 remain complete. D11–D14
were accepted in `4ea23203`. The [Storage walk](SCANNER.md#disk-usage-walk)
uses one traversal and checks the opened folder against its parent
listing. The [replacement rule](DEFENSE.md#21-supported-environment-and-trusted-computing-base)
applies to this census and its focused reads alone. Root revalidation,
volume custody, independent path actions and the [ledger boundary](#segment-d--look-before-syncing)
remain in force. No new scan mode or change to Sync.

**Set aside** (user, 2026-12-31). Parallel reads, cloud folder traversal,
a shared memory limit across tasks and charging shared files to a
common folder. The [earlier trials](PERFORMANCE.md#one-storage-traversal--2026-12-31)
remain historical observations.

- **M2-D11 Open each Storage directory once** (complete, 2026-12-31).
  [One handle per listing](SCANNER.md#disk-usage-walk) in `907d5c79` replaced ancestor
  probes for Storage alone. Independent diff and workflow reviews passed.
  Full snapshots and all focused listings matched `4ea23203` on NTFS
  (2,074 folders) and exFAT (18), with 4,184 opens and closes across
  both walks and all focuses. Mount flags used a fixture. FAT32 remains
  unverified. The ordinary run passed 12,514 cases with six skips.
  After restoring absolute path validation, 177 affected tests and the
  native comparisons passed.
- **M2-D12 Include Windows and scale the folder census** (complete, 2026-12-31).
  Drive scans include Windows in `8760c366`. The [in-place fold](WORKFLOWS.md#disk-usage)
  and [million-folder ceiling](DEFENSE.md#13-stage-6-scalar-and-retention-walls)
  passed the exact and first-excess cases, cancellation, partial results,
  release and independent diff and workflow reviews. The isolated ordinary
  run passed 12,519 cases with six skips. [Measurements](PERFORMANCE.md#integrated-storage-scan--2026-12-31)
  cover Windows, C:, extreme fan-out, limited listings and repeated sort.
  No cross-task memory limit.
- **M2-D13 Measure local allocation** (complete, 2026-12-31).
  The [scanner](SCANNER.md#disk-usage-walk) in `858bd9ca` estimates allocation by
  name and tracks repeated bytes for hard-link drives under a
  [distinct ID ceiling](DEFENSE.md#13-stage-6-scalar-and-retention-walls).
  Both sums survive [aggregation and focus](WORKFLOWS.md#disk-usage).
  [Native observations](PERFORMANCE.md#integrated-storage-scan--2026-12-31),
  independent diff and workflow reviews, 92 focused and 12,545 ordinary
  passes with six skips. D14 switches ranking and display together.
- **M2-D14 Show what occupies the drive** (complete, 2026-12-31).
  [Storage](DESKTOP_UI.md#storage-review) in `c8c12e45` shows estimated allocation by
  name in the chart, table and largest-file ranking. The [drive column](PRESENTATION.md#storage-icicle)
  separates scanned, other used and free space when the figures agree.
  The folder view also works without counters or a hard-link correction.
  [Integrated scans](PERFORMANCE.md#integrated-storage-scan--2026-12-31)
  included Windows and C:. The system drive took 105.8 seconds plus
  0.14 seconds for the first view, above the exploratory 90 seconds.
  Independent diff and integrated reviews passed. The final serial suite
  passed 12,549 tests with six skips, all 13 import contracts held and
  all 35 installed private journeys passed, including Browse and Plan.

After D14, [empty drive listings](BUGS.md#bug-0542) were fixed for
Storage and Sync in `a3360029`. Separately, [BUG-0543](BUGS.md#bug-0543)
is fixed in `39d34e9a`. [Untimed FAT-family volume roots](SCANNER.md#walking-rules)
keep their children. Native exFAT planning passed on both sides without
execution. Physical FAT32 remains unverified.

#### Storage completion and accounting disclosure

- **M2-D15 Storage completion and accounting disclosure** (complete, 2026-12-31).
  [Storage ready](INTERFACES.md#storage-scans) in `dfe69ae1` keeps coverage
  gaps in the view. Released ready and canceled scans can close together.
  Failed and refused scans stay open. The [drive header](DESKTOP_UI.md#storage-review)
  in `87fa0272` shows known figures and explains missing IDs, the tracking
  limit or unavailable or inconsistent counters with the chart hidden.
  The by-name estimates, ID ceiling and chart fallback are unchanged.
  Independent reviews, release and bulk close checks, exact and first-excess
  ID cases, 35 installed private desktop journeys and 13 import contracts
  passed. The serial suite passed 12,591 tests with six environment skips.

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
- **M2-G25 Drag-and-drop Setup** (complete, 2026-12-29, `d32a4a44`,
  scenario order `80df4ef7`). The six editable [folder fields](DESKTOP_UI.md#setup-and-location-flow)
  accept one folder under picker rules. Browse takes only draft text.
  Refused and stale drops keep the prior choice. Installed WebView2
  checked Unicode, file and multi-item drops plus simulated empty and
  outside drops. The user confirmed field targeting, Unicode, [long paths](#specified-ride-alongs),
  refusals, cancellation and outside drops in Explorer and accepted closure
  without a cross-drive test. No UNC guarantee.
- **M2-G26 Live checksum visibility** (complete, 2026-12-28, `a2b1f4c1`).
  [Review windows](PRESENTATION.md#retained-execution-review-and-evidence-classification)
  and open details show committed evidence during Sync, Baseline, Verify
  and Rebaseline. Installed tests checked new and replacement digests
  before terminal publication. Probes covered Pause, scrolling, tab return,
  Follow and stale reads. Both rows passed independent review. The 30-second
  target for continuously visible rows remains a target, without a latency
  measurement. Recording policy and session outcomes are unchanged.
- **M2-G27 Storage review** (complete, 2026-12-28, `cf65f379`).
  [Storage](DESKTOP_UI.md#storage-review) keeps Back inside folder history.
  The icicle shows focus and drive space using one theme accent. The
  [walk](SCANNER.md#disk-usage-walk) keeps skipped names without entering
  those folders. Measured partial totals have their own label
  ([BUG-0532](BUGS.md#bug-0532)). Drive accounting used fixtures.
- **M2-G28 Browse drive cards** (complete, 2026-12-28, `dedaae90`).
  [Browse](DESKTOP_UI.md#browse-setup) shows binary capacities, the 90%
  warning and sorts by letter, name, free bytes or percentage. Both rows
  passed independent review and installed Browse journeys. The gallery
  checked the pinned drive icons. No startup change. See the
  [screenshot observation](#unowned).

#### Background task feedback

Both rows use existing active sessions and settled results across tabs.
No change to workflows, recovery or the result format. The host tracks
foreground state and groups eligible finishes for two seconds per channel.
Keep Windows calls off the task and exit paths. The
[browser retry proposal](#browser-read-retries-after-gui-close) remains separate.

- **M2-G29 Taskbar progress and attention** (complete, 2026-12-30, `d9bbcc48`).
  The [taskbar](DESKTOP_UI.md#taskbar) follows one running task, shows
  activity for several, and distinguishes pause and background errors.
  Returning clears attention. Reopened results, waits and saved holds
  stay silent. The user confirmed the visible taskbar behavior and then
  narrowed flashing to failures, refusals, partial failures and checksum
  mismatches. Installed checks confirmed quiet success and grouped errors.
- **M2-G30 Completion notifications** (complete, 2026-12-30, `791bd01f`).
  [Settings](DESKTOP_UI.md#shell-layout-and-settings) enables optional
  Windows banners with eight saved run types. Grouped background finishes
  share one path-free summary with explicit checksum mismatches. Automatic
  verification stays part of the final Sync result. Returning, disabling or exiting cancels
  pending alerts. No click callback because it would complicate shutdown.
  See [registration](#specified-ride-alongs) and [host ownership](INTERFACES.md#launch-and-installation).

  Independent diff and integrated reviews passed. The installed checks
  exercised Settings, native delivery, disposable key removal and data-root
  isolation. The user confirmed a linked Sync banner at the end of Verify
  and requested integration as built. The synthetic two-run banner was
  accepted by Windows but was not visually witnessed. The [component
  gallery](TOOLS.md#editable-gui-launcher) now offers manual previews of that sample, taskbar
  flash and progress. See [G33 and G34](#storage-database-and-notifications)
  for the subsequent notification decisions.

#### Storage, Database and notifications

- **M2-G31 Storage context** (complete, 2026-12-31, `3c69d2ee`).
  [Storage](DESKTOP_UI.md#storage-review) gives row meter space to names
  and the chart. The [icicle](PRESENTATION.md#storage-icicle) retains up
  to two ancestors and uses accent opacity for depth and focus.
- **M2-G32 Database cards** (complete, 2026-12-31, `a07c0095`).
  The [Database page](DESKTOP_UI.md#locations-and-database) shows current
  main and WAL sizes, combined size, main modified time and last check
  above backup cards using the [existing listing](BRIDGE.md#data-page-values).
- **M2-G33 Single-run identification** (complete, 2026-12-31, `32bbe2a4`).
  Individual Windows banners identify the run by its Setup folders.
  [Grouped results](INTERFACES.md#launch-and-installation) omit paths.
- **M2-G34 Linked Sync transition** (complete, 2026-12-31, `9b662aa8`).
  [Settings](DESKTOP_UI.md#shell-layout-and-settings) can announce the
  start of automatic verification. A selected final result in the same
  group replaces that run's transition.

Focused, ordinary, installed and independent reviews passed. Windows
accepted both banner samples. Their visual appearance remains unconfirmed.

### Segment O — Optimization

- **Aim.** Reduce waits for review, History, database opens, queued tasks
  and ordinary verification. Assess the remaining costs of reopening saved
  work and preparing for Windows session end. Reduce the memory retained
  by Sync, Inventory and Browse results. Speed up folder navigation,
  comparison opening and Locations updates. Service the open defects below.
- **Status.** O1–O7 closed on 2026-12-28 after the user confirmed S38.
  The product comparisons and O6 apply to their recorded inputs. O4
  and O5 closed on decisions. O8, O27 and O28 closed on 2026-12-30
  with [all three comparisons](PERFORMANCE.md#recovery-visibility-and-run-opening--2026-12-30)
  and the [exit gate](PERFORMANCE.md#desktop-pause-at-session-end).
  O9–O13 are the
  [first bugfix pass](#first-bugfix-pass). O14–O16 closed the three
  [closeout fixes](#closeout-fixes). O17–O26 are the
  [second bugfix pass](#second-bugfix-pass). O29 and O30 closed after
  the [sibling review](#m2-sibling-review). O31–O42 were accepted on 2026-12-31.
- **Limits.** O6 covers test execution only. Test consolidation stays with
  S. Keep GUI polish and the three [deferred backend ride-alongs](#ride-alongs-and-later)
  outside O.
  A new saved format or changed audit
  policy needs separate user acceptance before implementation.
- **Exit.** Review the accepted rows together. For each optimization,
  compare the same workload before and after, verify equivalent results
  and renew affected gates under [TESTS](TESTS.md). Agree on the comparison
  and success criterion at row acceptance. The design timings set no limits.
- **Accepted comparisons (2026-12-28).** Require identical outcomes and
  lower median elapsed time for the full Compare sequence, both History
  reads and the 128-task drain. Require fewer SQLite steps on both reads
  and fewer native lookups at 128 tasks. Check smaller queues too. Use
  [paired measurements](PERFORMANCE.md#segment-o-comparisons) and independent
  review per row. Stop on lost equivalence or a failed gate. No new
  release limits.
- **Accepted comparisons (2026-12-30).** Start from `85656e2a`. Review
  and commit O8, O27 and O28 separately. For O8 save before host return
  on the O5 lock trials, with a gap on unconfirmed audit, no replay and
  unchanged ordinary behavior. For O27 count one write transaction for
  100 missing rows on each route and action. For O28 require lower median
  elapsed time and peak traced allocations separately at start and resume
  (100,000 operations, ABBAAB fresh children for each metric). Preserve
  the outcomes below. Stop on lost guarantees or a failed gate. Renew
  the uncontended exit gate on the integrated build.

Mechanism ledger under [SCOPE](procedures/SCOPE.md#mechanism-ledger).

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| 2026-12-28 | O9 | Standalone pages omitted the pair count at exit | Native host and transport fixtures | [BUG-0523](BUGS.md#bug-0523) and [BUG-0531](BUGS.md#bug-0531) | Met. Nine installed checks passed unattended. |
| 2026-12-29 | [Sibling review](#m2-sibling-review) | Retry instructions lose the selected databases (B3b). Spelling conflates places (B12b/B12c). Separate failures lose an explicit argument, a newer draft and settlement of a handled refusal. | CLI, root admission, Comparison and recovery | [BUG-0534](BUGS.md#bug-0534)–[0538](BUGS.md#bug-0538) | Met for O29 and the three small fixes after review. Not applied to 0537, deferred by the user. |

- **M2-O1 Faster review indexes** (complete, 2026-12-28, `602271c4`).
  Bulk packing and iteration preserve [compact view indexes](PRESENTATION.md#current-plan-projection-implementation).
  [Compare, Plan and Inventory matched](PERFORMANCE.md#review-indexes--2026-12-28).
  Sibling Setup can still wait behind a rail refresh. Locking did not change.
- **M2-O2 Faster History summaries** (complete, 2026-12-28, `67bae72f`).
  Both [summary reads](HISTORY.md#bounded-readback) skip finalized
  receipt recounts. [Mixed reads matched](PERFORMANCE.md#history-summaries--2026-12-28).
  `52e3f3d3` repaired benchmark exit. The [full timing renewal](../evidence/EV-0076/README.md)
  passed with unchanged limits.
- **M2-O3 Share disk observations within a scheduling pass** (complete, 2026-12-28, `411964fe`).
  [Inventory and integrity](WORKFLOWS.md#physical-disk-scheduling-keys)
  share complete selected-mount observations for one pass. Misses and
  fallback mounts stay independent. All [24 drains](PERFORMANCE.md#scheduling-passes--2026-12-28)
  preserved FIFO and results.
- **M2-O4 Reassess large saved Sync reconstruction** (complete, 2026-12-28).
  After S38, [three runs per path and revision](PERFORMANCE.md#saved-sync-after-s38--2026-12-28)
  on one 90,000-copy pause showed overlapping times and exact recovery.
  Keep the format. Grouping saved 0.356 s in the isolated JSON comparison.
  The end-to-end benefit is unknown and eight seconds remains exploratory.
  No product change. The [fourth-pass serial results](#fourth-pass--consolidation-below-the-desktop)
  cover the unchanged product, test and tool inputs.
- **M2-O5 Decide how to pause when History is locked** (complete, 2026-12-28, `f984759d`).
  [Fourteen trials](PERFORMANCE.md#locked-history-at-session-end--2026-12-28)
  showed the cost of waiting for History and of saving before a late
  commit. The user chose recovery first at confirmed Windows session
  end only. O8 owns the follow-up.
- **M2-O6 Faster ordinary verification with full coverage** (complete, 2026-12-28, `8568020c`).
  The [checkpoint runner](TESTS.md#4-ordinary-repository) retries actual
  short-name skips and checks both passes. [Three consecutive runs](PERFORMANCE.md#ordinary-checkpoint-verification--2026-12-28)
  matched serial and finished sooner. Serial, headed and release gates remain.
- **M2-O7 Reuse the reference schema on database opens** (complete, 2026-12-28, `c2fae1ea`).
  Cache only the immutable [expected topology](DATABASE.md#exact-topology-authority).
  Both roles built once per process and [repeated reads](PERFORMANCE.md#database-opens--2026-12-28)
  were faster. Candidate admission and migration checks remain in force.
- **M2-O8 Reserve recovery time at confirmed Windows session end** (complete, 2026-12-30, `00ae8b5d`).
  The user chose a shared first second for History on confirmation only.
  [The host](INTERFACES.md#closing-the-desktop) limits blocked offers and
  pause flushes, including waits already in progress. Unconfirmed work
  leaves a saved audit gap even if History catches up. Ordinary Pause,
  window close and terminal settlement keep their bounds.
- **M2-O27 One transaction per visibility action** (complete, 2026-12-30, `2de5f9d0`).
  Acknowledge and Restore keep paged CLI reads. The desktop and CLI
  report completed, failed, ledger-replaced or commit-unknown. Detailed
  counts require completion. Failed requires proof of no commit.
  [CLI JSON v1](COMMANDLINE.md) adds `visibility_disposition`. The
  [desktop](BRIDGE.md) marks an unknown selection unresolved and replays
  the original disposition for a retained command ID without writing.
- **M2-O28 Hash the plan fingerprint at run start** (complete, 2026-12-30, `d3349b0f`).
  The approved [receipt](RECORDER.md#idempotency) uses byte `01` and
  a 32-byte digest. Start and resume reuse the same invocation's verified
  plan fingerprint with every other input intact. Legacy 32-byte receipts
  match without rewriting. Unknown formats cannot settle a paused run.
  Older builds cannot match tagged receipts. Schema and finish hashes
  are unchanged. `ce937c42` migrated one Plan fixture.

#### First bugfix pass

The user accepted these corrections on 2026-12-28 from `69d7954b`.
Database formats, claims, confirmation and effect ordering stay unchanged.
Each row has a separate review and commit. The [bug log](BUGS.md)
holds the individual dispositions. O8 and GUI polish remain separate.

The independent command reviews covered recovery, Windows pipes and
refusals before execution on `f35c17c0`, then verified CLI selection,
commit and readback on the O13 merge `2b149816`. All 13 import contracts
held on the combined tree. The [ordinary suite](TESTS.md#4-ordinary-repository)
passed 12,177 cases including 12 recovered short-name cases. Five
link-privilege cases and one admin-share case skipped. After O16 the
[headed checks](TESTS.md#5-complete-and-headed-release) passed across
runs. The 30 private desktop journeys and 35 unaffected interactive
checks stand. All nine native host and transport checks passed without
intervention after the user-approved fixture correction ([BUG-0531](BUGS.md#bug-0531)).

- **M2-O9 Database recovery directions** (complete, 2026-12-28, `394941c9`).
  [Recovery directions](INTERFACES.md#database-guidance) keep moved
  backups with their sidecars, identify missing run evidence and
  distinguish claim access failures from an active lock. A standalone
  copy of an intact backup restored the ledger and preserved the
  original and its WAL. BUG-0492, 0493, 0495, 0471 and 0494.
- **M2-O10 Database path admission** (complete, 2026-12-28, `2d6a05cc`).
  The CLI checks path spelling before resolution and pair admission
  refuses a main, claim or sidecar used as a folder before creating
  anything. BUG-0321, 0371 and 0373. O17 handles [empty options](BUGS.md#bug-0524).
- **M2-O11 Settings errors** (complete, 2026-12-28, `462c0d5d`).
  Oversized JSON integers are format errors. Planning distinguishes
  unreadable settings from invalid values before submitting a task.
  BUG-0370 and 0378.
- **M2-O12 Command input and follow-up** (complete, 2026-12-28, `f35c17c0`).
  [Typed confirmations](COMMANDLINE.md#output-and-exit-status) distinguish
  unreadable input from a decline. Missing row hints identify the pair
  and row set. Reviews describe saved work and the limits of ledger
  identity. No token change. BUG-0439, 0469, 0506 and 0374.
- **M2-O13 Test reliability and disputed reports** (complete, 2026-12-28, `2b149816`).
  Merged `ea60d72a` unchanged. Copied Verify now uses one test deadline
  through pause (BUG-0473). The shell clears the delayed Create message
  when the task opens (BUG-0363). CLI verification follows the executing
  command's flag even after saved settings change (BUG-0375).
  [BUG-0491](BUGS.md#bug-0491) and [BUG-0398](BUGS.md#bug-0398)
  remain open. Neither intermittent failure has a demonstrated cause.

#### Closeout fixes

User assignment, 2026-12-28, from `3328234f`. Each fix had independent
review. The integrated command checks covered both text and JSON.
All 13 import contracts held. The [ordinary suite](TESTS.md#4-ordinary-repository)
passed 12,202 cases including 12 recovered short-name cases. Five link
privilege cases and one admin-share case skipped. All 30 private desktop
journeys passed.

- **M2-O14 Recovery test isolation** (complete, 2026-12-28, `69ddd459`).
  [BUG-0530](BUGS.md#bug-0530). A failed start or wait releases the
  first-item pause hook. A fresh operation on the same worker can
  pause and resume. The deadlines are unchanged.
- **M2-O15 Settings decode failures** (complete, 2026-12-28, `0eb34f57`).
  [BUG-0526](BUGS.md#bug-0526). Settings show and set, planning and
  prune review report excessive JSON nesting as a configuration error
  and preserve the file.
- **M2-O16 Claim access guidance** (complete, 2026-12-28, `7b8eaf62`, `b34659fd`).
  [BUG-0528](BUGS.md#bug-0528). Backup shares check's claim guidance.
  Prune review distinguishes an obstructed claim from parent access.
  Checks covered a junction to the parent, real contention and failures
  before and after publication of the ledger backup.

#### Second bugfix pass

Accepted 2026-12-28 against `9fe088ef`. The [bug log](BUGS.md) records
the individual mechanisms and tests. No database format, dispatcher,
review-token or execution-effect change.

Independent reviews covered the changes and the integrated CLI and
desktop. On `48d57ac7`, 12,312 [ordinary tests](TESTS.md#4-ordinary-repository)
passed including 12 recovered short-name cases. Five link-privilege
cases and one administrative share skipped. All 13 import contracts
held. All 74 [headed checks](TESTS.md#5-complete-and-headed-release)
passed across runs. Of the 44 interactive checks, five shared an
out-of-focus frame fixture. The complete 18-case frame run passed
after bringing the test window forward. No dialog response was needed.

- **M2-O17 Empty database options** (complete, 2026-12-28, `cdeaa592`).
  Both CLI overrides reject empty values before selecting defaults.
  Omitted options still use defaults. BUG-0524.
- **M2-O18 Interrupted Sync** (complete, 2026-12-28, `deddef34`).
  If planning completes despite [Ctrl+C](COMMANDLINE.md), or Ctrl+C
  interrupts the Execute prompt, Sync stops before issuing a token or
  starting Execute with exit 4, `interrupted`. A settled cancellation
  remains 5. Only accepted requests announce cancellation. Execution
  reports its actual outcome.
  Private-console tests cover both races and the prompt. BUG-0367.
- **M2-O19 CLI ledger identity** (complete, 2026-12-28, `8b5ef5c8`).
  A typed id binds to its ledger before lookup, through History and
  scan admission. A restore invalidates rows, mappings, counts and
  subsequent pages before display. Completed scan facts survive. Real
  restores tested reused ids. BUG-0463, 0467 and CLI 0462.
- **M2-O20 Desktop location reads** (complete, 2026-12-28, `58776281`).
  [Locations](BRIDGE.md) binds counts and cursors to the first page.
  Replacement clears the old list and selection and offers Refresh.
  Forget and Purge still require their own reviews. BUG-0462.
- **M2-O21 Cold admission and guidance** (complete, 2026-12-28, `d28d66b6`, `48d57ac7`).
  [Cold validation](DATABASE.md#nonmutating-file-admission) checks SHM
  presence, regular file type and identity without reading its bytes.
  Main and WAL hashes, bounded retries, claims and O3 remain. Both
  roles passed committing-writer, restore and drift checks. Backup
  counts and copy use one snapshot. A live busy refusal survives a
  successful cold check. Automatic pruning permits a read-only plan
  against a ready pair and still refuses execution at admission.
  Journal, access and partial backup messages distinguish their effects.
  BUG-0320, 0372 and 0441.
- **M2-O22 Data damage reporting** (complete, 2026-12-28, `4920e60e`).
  Only Data reads map SQLite page corruption to the damaged response.
  Access failures remain distinct. BUG-0446.
- **M2-O23 Bridge refusals** (complete, 2026-12-28, `1077cb30`).
  The registry checks for a completed plan. Start and Replace reject
  invalid filters during Setup admission. The CLI error table accounts
  for this desktop-only refusal in O19. BUG-0477 and 0478.
- **M2-O24 Setup and activation** (complete, 2026-12-28, `0422cc30`).
  Setup validates on leaving the path and Clear controls, retires
  each check's own wait notice and explains missing folders. Secondary
  launches offer a next step when activation fails.
  BUG-0364, 0428, 0496 and 0362.
- **M2-O25 Task navigation and recovery** (complete, 2026-12-28, `b10dc5cd`, `aca451d4`).
  A pending Create survives automatic Close navigation. History drops
  stale capacity advice. One Close predicate blocks review and reads,
  preserving the return read for a checkable outcome. Retry directions
  follow the task's pane. BUG-0484, 0497, 0489 and 0498.
- **M2-O26 Rail progress** (complete, 2026-12-28, `7073ca42`).
  One rail repaint handles progress bursts on Settings, History,
  Locations, Database and drafts without hidden review reads or Follow.
  BUG-0499.

#### Remaining bug review

The review on `15427ef8` covered 38 entries. After O17–O26 and S41–S42, 15 remain
open. The user deferred BUG-0475 and 0476 on 2026-12-28. Integrity and
Resume give truthful technical errors. Revisit them when structured
causes reach both surfaces without parsing diagnostic text.

**Other lanes**

| Owner and mechanism | Bugs | Recommendation and decisive check |
| --- | --- | --- |
| GUI forced colors | 0513, 0510 | Prioritize the checked switch that can look off. Give the thumb and track distinct system colors. Separately let selected rail children inherit the selected foreground. Check both switch states in Browse, Setup, Settings and Data and inspect the minimum-width rail in forced colors. |

**Leave unchanged for now**

| Owner and mechanism | Bugs | Reason and reopening condition |
| --- | --- | --- |
| Forget and Purge blockers | 0468 | The false refusal is recoverable. Retained integrity results lack an instance. Before relaxing a deletion guard, prove instance continuity through retention and recovery and test same-id unrelated tasks alongside genuine path, plan and saved-work blockers. Unknown evidence must still block. |
| First view after restore | 0465 | A never-opened view cannot infer a restore from a missing target. Prefer neutral missing-target guidance if revisiting Inventory. Use a known instance for a later action and keep the row guard. |
| Folder-only mounts | 0474 | Retain the user's Browse workaround. Simulated folder mount lookup failed without a hint and succeeded with one. Avoid a new mount search or stored format. When editing Presets, say the volume could not be located and offer Browse. Disconnection is unproven. |
| Bulk close | 0483, 0488 | Keep the documented one-Verify rule and individual Close escape. Treat label and selection drift during replacement separately. Revisit only with replacement work that can test both reply orders and reconcile the close count. |
| Progress estimation | 0434 | Repainting cannot fix a byte-based estimate dominated by per-file work. Before changing the model, compare mixed and tiny files. Prefer omitting an unreliable estimate to inventing a weighting. |
| Execute cleanup | 0365 | The attempted run reports failure truthfully. A new review gives access guidance. Preserve the previous exclusion unless repeated reports justify a typed cleanup error. |
| Validation remnants and integrity checks | 0457, 0470 | A scratch folder's name proves neither ownership nor abandonment. Do not sweep it. Read-only SQLite again missed a deliberately bypassed CHECK in isolation. Keep source checks read-only. Qualify backup advice if touched and revisit deeper checks on a supported example. |
| Intermittent test failures | 0491, 0398 | The Node crash and the gallery failure have different unknown causes. Keep the memory limit and clean-exit check. On recurrence capture exit and peak memory, or the exact icon, size and failed operation. No retries or relaxed assertions. |

#### M2 sibling review

At `7463f610`, 213 BUGS entries had been added since `63f40d7c`
(0320–0533 except 0379). Triage by owner and cause covered 3 severe,
84 moderate and 126 minor entries. Of these, 195 were fixed, three
closed and 15 left to the [existing review](#remaining-bug-review).
The comparisons below sampled current paths from the other 198,
including all three severe cases. They do not certify every route.

| Compared BUG ids | Boundary and result |
| --- | --- |
| 0322–0323, 0327, 0405–0406, 0479, 0481, 0502–0503, 0508 | Traced shutdown, resumed pre-run settlement and lost Execute replies to existing guards. Restoring Baseline also reads live Inventory during recovery. That read exposed 0538. |
| 0332, 0336–0339, 0346, 0408–0414, 0421, 0426–0427, 0431, 0482, 0486, 0512, 0515, 0517–0518 | Compared browser review reads, retries, drafts and task ownership. Reproduced 0536 in the Comparison fixture. Native keyboard and host behavior were outside the probe. |
| 0325, 0353–0359, 0366, 0490, 0517, 0519–0520, 0522, 0532 | Compared root admission with relative keys and aliases. Real NTFS siblings exposed 0537. Identical and nested controls failed safely. No execution or root swaps. |
| 0320, 0366, 0376, 0436–0438, 0440, 0442–0444, 0454–0456, 0460–0464, 0466, 0469, 0492, 0503, 0511, 0524–0526 | Checked selection, recovery instructions and omitted inputs. Inventory pages and History attribution use their respective snapshots. Separate invocations reusing copied ids were excluded. Real CLI children exposed 0534 and 0535. |
| 0378, 0526 | Compared nested input decoding in settings, presets, UI state and recovery. No supported producer established for artificially nested History records. |

**Service after the pause** (2026-12-30). The user selected fixes within
existing owners. Storage coverage and both Setup scenario lists still
passed (0532–0533). [0537](BUGS.md#bug-0537) remains deferred.

- **M2-O29 Location review guidance** (complete, 2026-12-30, `409a601c`).
  For [0535](BUGS.md#bug-0535), the CLI derives one review instruction
  from the original database options. All 18 PowerShell retries matched
  the selected review with competing location ids, both verbs, three
  error paths and single or paired overrides. Interrupted commits and
  unprintable paths were checked separately.
- **M2-O30 Restore blocked by saved work** (complete, 2026-12-30, `13512e03`).
  For [0539](BUGS.md#bug-0539), the desktop distinguishes saved work
  from named open tasks. Checked both roles from service to bridge,
  Data outcomes, invalid and uncertain replies and unchanged Reset refusal.

Small fixes covered empty History RUN (`cb7c3bff`), Comparison search
during Retry (`3c5ed75e`) and recovery after an Inventory limit
(`273fd58f`). With three rows and a temporary limit of two, Resume all
finished both saved attempts after restart. Full-scale growth is inferred.
Independent diff and integrated reviews passed. Interfaces and Workflows
passed 7,459 tests and all 13 import contracts held.

#### Row and navigation comparisons

Accepted 2026-12-31 at `0aca9a97`. Each row below names its cases and
preserved behavior. One commit per outcome except O34's three. Require
equivalence and independent review at each step, then review together.
Stop a row on lost equivalence or failed comparison. The standing stops
and ledger apply. No format, admission, effect, release or audit change.
The [comparison method](PERFORMANCE.md#row-and-navigation-method)
owns the fixtures and statistics. Renew cold Inventory after O32 and O33.
Run focused and affected departments, serial ordinary at close and installed
Locations witnesses. No inherited fixes or changes to deferred work.

- O35 changes the published scan contract for workflow and service callers.
  Check Sync admission, models, recall and projection against runtime,
  service, Plan fixtures, workflow limits, projection and desktop tests.
  Challenge loss of non-operation recall or prior folders after publication.
- O36 and O34 use Plan projection, tree, review and selection tests including
  scale. O34 also covers planner, assignment, execution and queued inputs.
  Check reuse against a fresh rebuild and independent destination validation.
- O32 owns repository snapshot reads and their database, integrity and
  Inventory consumers. O33 owns Inventory projection and window rollups.
  Check raw evidence, malformed inputs, projection, view and cold fixtures.
- O31 owns desktop task drain and ordinary integrity results. Retain live
  maps after release. Test execution, checks and recovery across gaps and
  conflicting delivery. O37 owns queued decoding and its saved-work and
  History tests. Challenge accidental merging of distinct evidence.
- O38 and O39 cover scanner walk, Storage workflow and desktop review
  with their Storage tests. Check parent order against enumeration and
  identities against live replacement. O40 and O42 cover comparison
  workflow, review, tree, recording and adoption tests. Check exact facts
  and permutations separately from status. O41 covers Locations rendering,
  application and installed tests. Challenge stale shells after replacement.
  Subject owners are WORKFLOWS, SCANNER, PLANNER, DATABASE, PRESENTATION
  and INTERFACES as applicable.

#### Memory per Sync and Inventory row

Each row can ship on its own on the current desktop and workflows,
except that O37 follows O31 and O34.
The delivery order is O35, O36, O32, O31, O33, O34, O37, by what the
[row review](PERFORMANCE.md#row-memory-review--2026-12-31) and its
[follow-up](PERFORMANCE.md#row-memory-follow-up--2026-12-31) measured. Compare
each change separately on matched inputs from the [row study](PERFORMANCE.md#sync-and-inventory-row-memory--2026-12-31).
At 100,000 files, cover a first Sync, a repeat Sync with nearly every file
unchanged, an executed Sync with automatic Verify, and Inventory with and
without checksums.
Require less retained memory for the affected population with equivalent
results. Count shared objects once across owners. Report process private
bytes, construction peak and elapsed time separately. Keep admission
charges, stored formats, wire replies and review authority unchanged.
Renew affected [scale checks](PRESENTATION.md#focused-scale-acceptance).
Keep background Plan views and the current Plan row layout. Dropping a
view means rebuilding it on return, and [sparse rows](PERFORMANCE.md#further-row-memory-trials--2026-12-31)
saved little.

- **M2-O31 Share equal live results** (active, accepted 2026-12-31).
  Most files in a run end with the same compact result, but the desktop
  keeps a separate copy for each. Keep one copy of each distinct result
  for Sync operations, automatic Verify and ordinary Inventory checks,
  both during the run and after release. Preserve membership, gap and
  revision facts, and still refuse a second, different outcome for an item.
  Compare windows and details with and without automatic Verify, through
  pause, recovery, a failed start or handoff, failures, gaps, repeated
  release and a later ordinary Verify. Missing results stay unknown.
  Keep the live maps through terminal capture to preserve release ordering.
- **M2-O32 Share equal Inventory evidence** (active, accepted 2026-12-31).
  In ledger reads, share identical immutable observed and attested stats
  after validating both in full. Reuse repeated scalar values within a
  bounded read-local scope. Preserve raw snapshots for review and integrity.
  Compare fresh, baselined, verified and partly changed inventories,
  including metadata-only differences, missing identities, mismatches,
  invalidations and malformed inputs. Check windows and exact details.
- **M2-O33 Derive Inventory file rollups on demand** (active, accepted 2026-12-31).
  Keep complete folder aggregates. Derive a leaf file's rollup from its
  published snapshot when requested by a review window, without I/O or
  revisiting other rows. Use the same counting rules for both. Compare
  every count, size, overflow and partial flag across filters and sorts,
  including missing, acknowledged and unsupported rows, synthetic folders
  and notices. Measure repeated 256-row windows as well as cold construction.
  Also lower the construction peak, the highest point of an Inventory task.
  Keep running totals for folders only, adding each file straight to its
  parent. Release the path set, totals, tree and row lookup once used, and
  compare the final indexes in place instead of building second copies.
  Keep every validation check.
- **M2-O34 Share repeated facts in Sync plans** (active, accepted 2026-12-31).
  Commit and measure three changes separately. Reuse immutable stats from
  the same observation, then equal path keys across identity assignments
  and Plan projection, then identical single-parent dependencies. The last
  saved nothing on a repeat Sync. Keep exact spellings, independent
  destination validation and operation order. Compare plans, fingerprints,
  selections and review windows for copies, updates, no-ops, moves,
  recasing, blocked groups, nonidentity assignments and long Unicode
  paths. Check execution and saved-plan round trips without changing the
  decoder's contract. A reopened plan does not keep this saving until O37.
- **M2-O35 Release scan file records after planning** (active, accepted 2026-12-31).
  A published plan keeps both full scans. After planning, their file
  records serve only to mark and count cloud-only files. Keep those facts,
  the folders and the warnings, and release the rest. Planning still needs
  both scans, so its peak stays the same. This changes what a
  [published plan](WORKFLOWS.md#review-publication) retains, so acceptance
  must cover that contract and its service consumers. Compare whole
  projections and selection changes for copies, no-ops, filtered files,
  extra target files, cloud-only and unsupported files, warnings and
  earlier moves. Check execution, Plan again and reopened tasks.
- **M2-O36 Reuse unchanged Plan rows on selection** (active, accepted 2026-12-31).
  Every selection change copies all Plan rows, so one tick peaks above
  opening the Plan. Keep each row whose selected count, state and
  exclusion reason all match, and share the existing row index instead of
  leaving a second copy in the view. Preserve the unknown and unavailable
  operation checks, both revision guards and the published view on failure.
  Compare whole projections, orders and windows for one file, a folder,
  highlighted rows, dependencies, moves, filters, clear and select all.
  Measure elapsed time and traced peak for the full command. Clear and
  select all can change most rows. Check that disabled rows stay disabled.
- **M2-O37 Share repeated facts when reopening a saved Sync** (active, accepted 2026-12-31).
  A reopened pause holds about half as much again as the same pause
  before closing. After validating each record, reuse equal paths, keys, stats
  and dependencies within the plan. Reuse plan ids and paths in settled
  results and evidence only on exact equality, including path spelling.
  Share other equal values across the reopened results.
  Preserve distinct recorded identities and post-copy stats. Follow the
  sharing rules O31 and O34 settle, so do it after them. Keep the saved
  frames, every decoder check and refusal, and result order. Compare
  checkpoints, items and History for queued, executing and verifying
  pauses, then resume to completion. Report open and resume time.

#### Browse and Locations

O38–O42 can ship independently. Use the
[Browse and Locations trials](PERFORMANCE.md#browse-and-locations--2026-12-31)
to choose matched comparisons. Keep the existing population limits, wire
replies and review authority. Compare memory across all owners of a result,
counting shared objects once, and report process peak and elapsed time
separately. Leave idle polling, WebView2 memory policy and the task rail
unchanged.

- **M2-O38 Find Storage children without searching the whole drive** (active, accepted 2026-12-31).
  The scanner appends siblings together in ascending parent index order.
  Make that ordering explicit and use one workflow lookup for the child
  range in both focused listings and the icicle. Keep the root separate
  and avoid a second census index. Compare child positions and complete
  charts for deep, empty, wide, skipped and partial folders, including
  ties, remainders and zoom. Require faster navigation on a large census.
  Time live reads separately and preserve their checks and failure states.
- **M2-O39 Share Storage folder names and volume identity** (active, accepted 2026-12-31).
  Keep the full file index per identified folder and the volume serial
  once per walk. Preserve volume and folder checks on traversal and live
  reads, repeated-directory detection and behavior without stable ids.
  Share exactly equal folder names within the walk and release the lookup
  at its end. Compare complete censuses and focused listings, including
  replacement, cloud exclusions, hard links and partial coverage.
  Require lower retained memory on a large drive and check peak memory
  on a tree with distinct names.
- **M2-O40 Share equal comparison facts** (active, accepted 2026-12-31).
  Share identical immutable sides in unrecorded comparisons and identical
  path spellings across sides. When recording, reuse the scan stat only
  after full ledger readback and exact equality. Keep each side's recorded
  identity, evidence and checksum adoption checks. Require lower retained
  memory for matching pairs with and without recording. Compare mixed
  results, details, adoption previews and outcomes for case differences,
  metadata changes within timestamp tolerance, unreadable entries, stale
  records and conflicting checksums.
- **M2-O41 Update only changed Locations rows** (active, accepted 2026-12-31).
  Skip unchanged cell rendering as counts arrive. Keep progressive reads,
  selected-location priority and ledger replacement checks. Compare a
  full page through selection, refresh, paging, failed counts and replacement.
  Check keyboard focus, accessible text and shell targets, including a
  reused location id with a new shell id. Require fewer row updates and
  lower renderer CPU during loading with the same reads and visible states.
- **M2-O42 Reuse the default comparison order** (active, accepted 2026-12-31).
  Use the workflow tree's sibling order for ascending filename order,
  including a return from another sort. Keep structure and permutation
  validation and all other sorts. Require faster opening on the
  [150,000-row comparison](PERFORMANCE.md#comparison-view--2026-12-26).
  Compare positions, inverse ranks, visible buffers, windows, anchors and
  details through search, filters, collapse, focus and sort changes,
  including nested folders and mixed-case Unicode names.

### Segment S — Simplify The Desktop

- **Aim.** Decide each fact once. Remove competing decisions, redundant copies
  and the work needed to keep them in step.
- **First three passes** closed on 2026-12-20. S1 to S9 consolidated
  ownership, S10 to S18 removed behaviors and test coupling that had no
  independent value, and S19 to S31 shared test setup, simplified maintenance
  and added single-file cleanup.
- **Fourth pass** closed on 2026-12-28 after
  [S32–S40](#fourth-pass--consolidation-below-the-desktop). The first
  three passes retain their results and the S18 closure record.
- **Fifth pass** closed on 2026-12-29 after
  [S41–S42](#fifth-pass--database-paths). S1–S42 are complete.
- **Sixth pass** closed on 2026-12-30 after
  [S43–S53](#sixth-pass--removing-redundant-work). The S45 and S51
  follow-ups also closed on 2026-12-30.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)). No
mechanism was open at the previous close.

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
  [DESKTOP_UI](DESKTOP_UI.md#presets) owns it.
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
  [INTERFACES](INTERFACES.md#database-guidance) owns it.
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

#### Fourth pass — Consolidation below the desktop

Accepted and completed on 2026-12-28. The eight workflow registrations
remain explicit because pausing, scheduling and History use different
facts. Integrity modes retain their adapters. Stored formats, public
contracts, destructive confirmation and independent settlement expectations
are unchanged.

**Verification.** From `f4230a8e` to `57bae03d`, production shrank by
139 lines and tests by 46. Independent reviews passed. The
[serial suite](TESTS.md#4-ordinary-repository) passed 12,109 tests with
six platform skips (five privilege checks and one admin share). All 13
import contracts and all 30 [installed background journeys](TESTS.md#running-installed-journeys)
passed. No mechanism remains open.

- **M2-S32 Database and CLI test fixtures** (complete, 2026-12-28;
  `8a3b22d8`). Removed eleven duplicate helpers. Directory snapshots omit
  claim files. Main and WAL snapshots preserve missing files explicitly.
- **M2-S33 CLI service construction** (complete, 2026-12-28;
  `8f1b1153`). All eleven CLI paths share service construction. Commands
  keep their own preconditions, guidance and knowledge of completed writes
  under [the exit table](COMMANDLINE.md#output-and-exit-status).
- **M2-S34 Database refusals and recovery guidance** (complete, 2026-12-28;
  `ad64e556`). Lone and paired databases share refusal mapping. A newer
  or misplaced peer takes precedence over reset advice. CLI check findings
  now use [database guidance](INTERFACES.md#database-guidance).
- **M2-S35 Scan scope and missing evidence** (complete, 2026-12-28;
  `3853e03f`). Scope spelling is decided once. Complete scans share the
  exact-path update, and both comparison modes recognize the same unavailable
  warnings. [Inventory](INVENTORY.md#reconciliation) still separates
  observations from absence.
- **M2-S36 Operation classifications** (complete, 2026-12-28;
  `772b19f5`). [Core planning](ARCHITECTURE.md#31-contract-authority-and-source-locator)
  owns the copy and complete-scan classifications. Selection and preflight
  each check scan coverage. The
  [settlement gate](EXECUTOR.md#settlement-stability-gate) matched all 30
  scenarios three times before and after.
- **M2-S37 Live execution ownership** (complete, 2026-12-28;
  `65cff203`). One runtime record per live execution holds its start and
  any first-use or recovered binding. The reviewed commitment remains
  separate. [Database](DATABASE.md#ledger-instance-and-ids) owns the ledger checks.
- **M2-S38 Saved work reconstruction** (complete, 2026-12-28;
  `1a67026e`). [Reopening saved tasks](INTERFACES.md#reopening-saved-tasks)
  keeps the post-repair read and restores progress from the private decoded
  request. History reads the saved identity. Only an invocation or settlement
  needs mutable execution state from the checkpoint.
- **M2-S39 Inventory task location lookup** (complete, 2026-12-28;
  `b67eb4a1`). Refresh and integrity share the location lookup after claim.
  Reusing a location id in a replacement ledger carries no old mount.
  [Interfaces](INTERFACES.md#inventory-selection-and-ordinary-integrity)
  owns task admission.
- **M2-S40 Test coupling and observer cleanup** (complete, 2026-12-28;
  `57bae03d`). Fifteen executor doubles and sixteen replay refusals now
  use shared setup. The stale subscription test uses batch retirement and
  checks that the replacement stays open until released. All forty post-copy
  tests retain their assertions under [TESTS](TESTS.md#revising-tests).

#### Fifth pass — Database paths

- **M2-S41 Database path spelling and identity** (complete, 2026-12-29).
  `73a5239a` and `176bb09e` fixed [BUG-0525](BUGS.md#bug-0525) and
  [BUG-0529](BUGS.md#bug-0529). CLI and desktop check components before
  resolution, including those followed by `..`. Connection owners and
  SQLite now use one logical drive path. Live UNC pairs fail before
  creation. Standalone backup reads preserve the UNC host.
- **M2-S42 Reserved companion-file placement** (complete, 2026-12-29).
  `43ddaee3` fixed [BUG-0527](BUGS.md#bug-0527). Pair admission, runtime
  and maintenance share the [database placement rules](DATABASE.md).
  Even absent files are protected through folder aliases. Custom settings
  select the adjacent Presets store. Exact Presets conflicts still refuse
  only Presets at use.

**Exit.** Live identity, role, containment and claim checks remain in place.
Stored formats and atomic settings replacement are unchanged.
[Empty CLI options](BUGS.md#bug-0524) stayed with O17. Independent review
at `43ddaee3` exercised 68 CLI invocations, including refusal before first
creation for 30 conflicting or invalid layouts and reopening a split pair
with the same file identities. The serial [ordinary suite](TESTS.md#4-ordinary-repository)
passed 12,371 tests with six skips. All 13 import contracts held and all
35 [installed desktop journeys](TESTS.md#running-installed-journeys)
passed on a private Windows desktop.

#### Sixth pass — Removing redundant work

The user accepted S43–S53 on 2026-12-30 against `56bc7842` (`464d8e07`).
[Unowned decisions](#unowned), defect fixes and performance tuning stayed
outside the pass. Stored formats and public CLI and bridge contracts remain
unchanged.

- **M2-S43 Non-task desktop commands** (complete, 2026-12-30).
  `95644ca8` bound 39 operations directly to the [service](INTERFACES.md).
  The task registry still owns task custody and reads options for blank tasks.
- **M2-S44 CLI selection review** (complete, 2026-12-30).
  `8a3fd454` reused one selection preview and its capacity calculation for
  [Sync](INTERFACES.md). Review, token and execution check the revision.
  Commit independently checks current authority.
- **M2-S45 Desktop command metadata** (complete, 2026-12-30).
  `c000b83d` removed browser phase and retry labels. `b891ef44` removed
  the native retry, access, command ID and revision declarations. All 95
  [commands](BRIDGE.md) retain their validators, handlers, readiness phases,
  routing and response policies. Payload validators still enforce IDs and
  revisions. Browser [retry consolidation](#browser-read-retries-after-gui-close)
  remains unowned.
- **M2-S46 Inventory and integrity path normalization** (complete, 2026-12-30).
  `7cd999ab` reused [admitted path tuples](INVENTORY.md) through binding.
  Scanner results still face an independent scope comparison. Saved work
  revalidates each incoming path and the frozen selection.
- **M2-S47 Stale integrity candidates** (complete, 2026-12-30).
  `9f47b9ac` removed the unreachable union with completed rows. Fresh
  selection applies the age cutoff and limit. [Resume](WORKFLOWS.md)
  uses saved IDs even when the frozen set is empty. Stale listing remains.
- **M2-S48 Verifier item settlement** (complete, 2026-12-30).
  `a3dc1105` shared [emission and completion](VERIFIER.md) while preserving
  the return contract for this step. The integrated check passed 174 tests
  before S49, including interruption and sink failures.
- **M2-S49 One verifier outcome stream** (complete, 2026-12-30).
  `53e01796` retired `IntegrityRunResult` and its duplicate collection.
  [Workflows](WORKFLOWS.md) check accepted emissions against the selection
  and completion state. Recording failures and the executor's independent
  status survive a successful readback.
- **M2-S50 Dispatcher session mirror** (complete, 2026-12-30).
  `c5033dd2` removed the default mirror and unread store failure flag.
  The [live table](DISPATCHER.md#session-store) supplies continuations.
  Explicit stores retain diagnostics and failed-admission cleanup.
- **M2-S51 History prune review at commit** (complete, 2026-12-30).
  `7e0d8f5d` kept the user's review and one [writer check](HISTORY.md#pruning)
  of both dates and exact receipts under the claim. Commit notification
  carries the planned totals. Only manual confirmation can compact an
  otherwise empty selection.
  `b0c965fb` made the database review issue the existing dated token to
  every caller. Direct callers can no longer confirm a bare receipt digest.
  Either cutoff or a receipt change invalidates confirmation. A note edit
  leaves it valid.
- **M2-S52 Development database reset** (complete, 2026-12-30).
  `6e94dbd0` removed the destructive two-file development helper. Fresh
  fixtures check both schemas and no-op reopen. Product [maintenance and migration](DATABASE.md) remain separate.
- **M2-S53 Overlapping test coverage** (complete, 2026-12-30).
  `c51d3cb6` ran common shell assertions once and moved label and file
  checks to the real copy. Six startup scenarios remain isolated.
  [Surviving checks](TESTS.md) cover installed behavior, stylesheet order,
  exact icon tokens and masks, wheel bytes and exclusions, and guidance
  and exit status for five CLI commands.

**Original sixth-pass exit.** Independent diff reviews and integrated checks
passed at `53e01796`. The production tree lost 686 lines net. Tests grew by 83 lines
net across the pass, including new authority and interruption cases.
The [serial suite](TESTS.md#4-ordinary-repository) passed 12,374 tests on
D: with 18 skips. All 12 short-name cases passed on C:, for 12,386 passes
and six remaining skips (five link privileges and one unreachable exFAT
administrative share). All 13 import contracts held. All 35
[installed journeys](TESTS.md#running-installed-journeys) passed on the
private desktop. Independent CLI checks matched 17 exported operations to
commit results, rejected changed selection, replaced-ledger and replay
tokens, and verified migration and dated pruning. No open mechanism.

**Follow-up exit.** The user accepted both changes against `a59f4408`
(`bd188c0e`). Independent reviews found no outstanding issues. The host
comparison matched all 95 policies before and after. Two valid requests
took the direct and asynchronous routes. Nine wrong-phase or malformed
requests reached no handler. Browser probes checked read retry, definitive
refusal and observation after lost mutation delivery. The CLI refused
each changed cutoff with an unchanged empty selection and compacted only
with the original token.

At `b891ef44` the [serial suite](TESTS.md#4-ordinary-repository) passed
12,371 tests on D: and 12 more on C: after rerunning all 18 skips.
Five symlink privilege cases and one unreachable exFAT share remained
skipped. Four policy cases for the retired labels left the suite and one
payload test joined it. All 13 import contracts, 35 [installed journeys](TESTS.md#running-installed-journeys)
and four additional installed host and transport checks passed. The
desktop runs used private Windows desktops.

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

- **Browse input observations** (2026-12-27, unclassified). An invalid
  replacement can cancel a scan before the replacement is refused.
  Both Browse cards give a generic refusal for pasted paths with quotes.
  No further change was assigned in D10.

- **Keep selection edits across restart** (user, 2026-12-25, unowned).
  After restart, Plan again starts with default selections. If revisited, consider
  restoring explicit exclusions only on a fresh plan matching the saved
  Setup, bindings, ledger instance and plan fingerprint. Check the derived
  selection digest. Operation ids alone can survive a file change. A match
  never carries confirmation or authorizes Execute. On mismatch show the
  new review and explain that the old choices could not be applied.

**Separate product decisions** (user, 2026-12-29, unowned). No checkpoint
owns these choices. Current behavior stays in force.

- **Stale-scope API.** Open, with no full retirement in M2 (user, 2026-12-29).
  The question is whether to retire age selection in the workflow
  and the stale listing. Selecting paths before refresh can change eligibility
  and the handling of incomplete scans. S47 only removed an unreachable
  combination.
- **Command receipt retention.** Open, with no cut in M2 (user, 2026-12-29).
  That covers both removing command replay and a smaller retention design:
  the gain does not yet justify the refactoring around it. The
  [existing ride-along](#specified-ride-alongs)
  remains unassigned. The shared 48-entry Inventory limit can still fill.
  Any retirement policy must preserve original-result recovery and prevent
  a retired id from applying again, including after a stale or no-op result.
- **Maintenance replies.** Decide whether Forget, Purge and Restore should
  carry only fields meaningful to each outcome. Preserve live task and saved
  work distinctions, uncertainty, retained files, movement and History
  reporting. Keep CLI JSON and Sync confirmation separate. O30 fixed
  the saved work refusal on Restore ([BUG-0539](BUGS.md#bug-0539)).

**Deferred consolidation** (user, 2026-12-29, unowned). Reconsider only
with evidence that the remaining path preserves the relevant guarantee.

- **Broad schema deletions.** Retain command receipts, run start and finish
  hashes, oversized-event receipts, History comparison columns and the
  partial item-order index. Check replay identity, restored and paused work,
  stricter observer policies, corruption detection and sparse paging before
  changing storage. Keep migration coverage.
- **Wholesale plan adoption removal.** To be cut eventually, unowned for now
  (user, 2026-12-29). Preserve checks against admitted scans,
  endpoints, options, coverage and limits. A plan can have a valid fingerprint
  while describing the wrong inputs. The narrowest cut is the second
  fingerprint and operation-id derivation, which repeats the planner's own.
- **Workflow callback audits.** Keep execution and integrity reconciliation
  across callbacks and checkpoint capture. S49 removed the second verifier
  report only. An emitted item can still be awaiting completion.
- **Desktop transport simplification.** Retain asynchronous command delivery,
  observation, acknowledgments and page reply checks. Revisit with evidence
  covering delayed or lost replies, native cleanup and stale interactions.
  S45 covers declarations only.

**Sixth-pass review notes** (2026-12-30, unowned). A review of S43–S53 at
`33eae44a` found no defects. The items below are its recommendations, not
accepted work. Native labels and prune confirmation moved to S45 and S51.

- **Session store (S50).** Leave. No production code or tool injects a
  `SessionStore`, so the protocol, `InMemorySessionStore` and the dispatcher's
  store branches serve tests only. Removing them means reworking many admission
  and dispatcher tests that observe or fail through the store.
- **Inventory request scope (S46).** Leave. Refresh, integrity and bound requests
  hold the same paths as tuples and as a hidden `_scope`, tied by object
  identity. One stored `ScanScope` with derived path tuples would be simpler.
  Both run entry points also validate a scope that rebuilding the request has
  just validated.
- **Replaced-plan check in the CLI review (S44).** Leave. The state identity
  check in `_review_selection` has no test of its own. The runtime refuses a
  replaced plan again for both the review and the commit token.
- **Performance drivers.** `plan.py`, `table_loading.py` and the bridge-event
  child read the registry's private `_lifecycle`. Consider passing them the
  service when those drivers next change.

The review compared `56bc7842` with `33eae44a` over 97 CLI runs each, 20 prune
scenarios and 240,000 generated scopes, and found no behavior differences.
Existing tests caught 21 of 22 deliberate faults; the other is the S44 check
above. Admitting 150,000 selected inventory paths fell from 1.5–2.0 s to 0.23 s
on synthetic paths, for that step alone. The review did not rerun the installed
journeys or issue desktop commands during database maintenance.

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
- **Transient screenshot bars** (user, 2026-12-28, unclassified). On a
  Surface Pro 11 at 2880×1920, 200%, HDR, white horizontal and vertical
  bars appeared across capture methods, pages and window states shortly
  after launch. They were invisible during use and cleared without an
  app change. On the Mica path the host opens opaque, enables transparent WebView2 and
  Mica, then extends the client into the caption and recomputes its region.
  An [earlier trace](../evidence/EV-0056/startup-timeline.json) shows a
  top offset change from 52 px to zero at 175% and does not track horizontal
  motion during startup. Stale native composition remains a hypothesis.
  On recurrence compare raw WebView2 captures including alpha with desktop
  captures before and after extension and after clearing. Check both axes
  against the old client bounds and compare an opaque launch.
- **Title selector position and styling** (user, 2026-12-14). `844e970a` aligned the
  selectors with the work cards on 2026-12-22; the user has not said whether
  that covers the wish.
- **Inventory search returns to the top** (user decision, 2026-12-02) and clears
  Details; Plan keeps its anchor.
- **Automatic Follow's landing rate.** Before changing its policy, compare jumps
  attempted off-window with those that land during a small-file run. Repeated
  misses on a moving target could leave Follow stationary; how often is unknown.

**Not explained or not verified.**

- **Downgrade recovery** (user, 2026-12-19). Nobody has run the procedure for
  returning to an older NamiSync: from ledger v5 on, a migration backup is
  stamped, so recovery goes through that version's restore into a compatible
  destination.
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

#### Browser read retries after GUI close

**Unowned** (user, 2026-12-30). If a frontend consolidation pass follows
GUI close, review the repeated single-retry code in
[`bridge.js`](../namisync/interfaces/web/assets/bridge.js).
Start with `inventoryRead` and the seven Plan, execution detail and anchor
wrappers. Compare task listing, Setup, Presets and cosmetic reads too.
Keep the existing wrappers until then. A shared read helper must preserve
each validator and deadline, retry only a transport failure once with the
same payload and a fresh request ID, and never retry a definitive refusal.
Check non-retrying reads with the same deadline. Keep startup readiness,
interactive calls, mutation observation and terminal recovery separate.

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

- [First bugfix pass](#first-bugfix-pass). The temporary worktrees are gone. The local
  branches `codex/o10-paths`, `codex/o11-settings` and `codex/o13-probes`
  remain. Their changes are on `milestone2`.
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

Ride-alongs never block M2. [G25](#segment-g--gui-polish) covers drag-and-drop
Setup. [G29–G30](#background-task-feedback) cover taskbar feedback and
completion notifications. See [Specified Ride-Alongs](#specified-ride-alongs)
for details.

1. **Deferred beyond M2** (user decision, 2026-12-28). Verification open
   lookahead showed little gain in the [small native probe](PERFORMANCE.md#segment-o-design-diagnostics).
   Small-file copy batching would change interruption and durable settlement
   under C7. Unbuffered source reads still lack a demonstrated end-to-end
   cold-source benefit. Retain their specifications for later review.
2. The rest, unordered (user decision, 2026-11-21): Native Fluent overlay
   scrollbars, not pursued unless the user accepts a row; Recent locations;
   Verify-only batches; Easier exclusions; Progress chart; Specific I/O errors;
   Session cleanup; Command-result retention, the lasting capacity fix that also
   allows D's in-task snapshots; Drive-type awareness, with the quiet advisory
   for a disk key that cannot be read.

MCP adapter and Hydration-proof scanning are postponed. Scheduling is
beyond M2.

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

**Durable task recovery** (C1–C5, C7–C8, user, 2026-11-20)

- **Uncommitted Sync** (user, 2026-12-25). Restore only admitted Setup,
  including folder bindings and options. Launch and tab selection do no
  planning. Plan again resolves the folders and starts a fresh scan.
  The fresh plan starts with its default selection and requires review
  and explicit Execute. No prior review, fingerprint or selection edits
  are saved for this purpose. [Selection carryover](#unowned) is deferred.
- **After a crash, process kill or power loss** (user, 2026-11-20 and
  2026-11-21). Apply the [launch contract](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership).
  After the [saved run check](#c1c5-design-for-review), unstarted work
  returns held and only a deliberate, still-marked pause can resume.
  A cut-short database swap leaves the old database or the new one.
- **Restored scans.** Scans, including Browse comparisons, do not start at
  launch or when the user opens their tab. Inventory and Browse offer Scan.
  Sync offers fresh planning even if its last action was an auxiliary Refresh.
- **Bindings.** On relaunch, Edit setup resolves the stored bindings into its
  existing offline, ambiguous and changed states. They are evidence for a new
  admission, never authority ([BUG-0167](BUGS.md#bug-0167)). A removable drive
  that returns under another letter is matched by volume identity, never by the
  letter; one that cannot be matched shows as offline or changed.
- **Lazy restore.** Apply the [opening mark](DATABASE.md#desktop-recovery)
  and [Open anyway](DESKTOP_UI.md#reopened-setup) to later heavy loads too.
- **Lineage.** Every task records the task it replaced, also when an attempt
  never ran. Keep the [replacement link](INTERFACES.md#replacing-a-task) on
  saved tasks independently of [related History runs](HISTORY.md#related-desktop-runs).

**Closing the app** (C5 and C10). See the [exit decision](DESKTOP_UI.md#closing-namisync),
[dispatcher preparation](DISPATCHER.md#teardown) and
[Windows session end](INTERFACES.md#closing-the-desktop).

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
- **Completion notification** ([G29–G30](#background-task-feedback)).
  [A2](../evidence/EV-0040/notify/REPORT.md) exercised taskbar calls without
  registration. In the watched retest a per-user
  `HKCU\Software\Classes\AppUserModelId\<id>` key with a display name
  sufficed for a banner without a shortcut. The unregistered test produced
  a history entry without a banner.
  - **Registration** (user, 2026-11-24). A Settings item turns toasts on and
    writes the app's own key. Turning them off removes it at any time.
    While off, NamiSync writes nothing to the registry. Removing the
    portable app while enabled leaves the key behind, an accepted limitation
    to mention in release notes. A CLI equivalent remains optional later.
    [INTERFACES](INTERFACES.md#launch-and-installation) covers per-user
    registration and the separate run choices under each data root.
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
  - The spike received empty drops for paths of 312, 375 and 437 characters.
    In the G25 Explorer check, the user successfully dropped paths longer
    than 260 characters. The observations establish no fixed cutoff. If
    Explorer supplies no path, Setup points the user to Browse.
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

[Storage review](DESKTOP_UI.md#storage-review) owns the completed
icicle and table. A progressive chart remains a later option.

### Non-Goals

- No delete, move or cleanup from this view: mutation inside a managed root
  stays plan, preflight, execute.
- No ledger reads or writes, recents, History runs, or background or scheduled scans.
  Checksum adoption does not belong here.
- No elevation and no MFT or USN reading.
  [Change-Journal Scanning](FEATURES.md#scanner) is the route to faster rescans.
- No duplicate finder, which belongs to ingest, and no network shares, which
  admission refuses.

[Segment D](#segment-d--look-before-syncing) records delivery.
