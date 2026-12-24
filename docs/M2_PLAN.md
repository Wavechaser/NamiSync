# M2 Plan

M2 started on 2026-11-23, and this is its plan and delivery register: the
checkpoint register first, then the feature specification it draws on, then
detail sections for features that need them. The register's rows are a proposed
shape. No implementation checkpoint is active until the user accepts its row;
until then listing an outcome does not authorize implementation or change
current limits.
[FEATURES](FEATURES.md) owns product behavior and accepted future boundaries;
[ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) owns M2
direction. Accepted future outcomes remain binding; unrealized representation
and implementation recipes are reconsidered at first use under [AGENTS](../AGENTS.md).
Completed M1 decisions, exclusions and unresolved observations are in the
archived [M1 register](obsolete/M1_REGISTER.md).

## Checkpoint Register

**Work order (2026-12-23).** [G1–G24](#segment-g--gui-polish) are complete.
[Maintenance simplification](#maintenance-simplification) and
[database file cleanup](#database-file-cleanup) are complete.
[Segment S is closed](#maintenance-close). B3c's pruning, manual and
automatic, reset and recovery messages are complete.
B22, B9, B10 and B11 are complete (2026-12-24). Both former B20 outcomes are
[deferred beyond Segment B](#ride-alongs-and-later).

**Thesis** (user decision, 2026-11-21): M2 makes NamiSync lasting and legible.
What it did, what it knows and what it was doing survive time (restarts,
crashes, restores, retries and schema changes) without anything acting on stale
authority, and are shown to the user honestly. Items that serve neither half
ride along and never block M2.

M2 ends in a release (user decision, 2026-11-23), so databases written by
v0.1.0 must really migrate, and doing so is part of M2's exit gate. Because the
user now runs the released product, development also needs a stronger guarantee
that work from the source tree, including tests, tools and the CLI, cannot
casually change the live production databases (M2-A1).

### How The Register Works

- **Segments.** M2 is delivered in larger segments (user direction,
  2026-11-20), lettered so a checkpoint reads as M2-A1 (user direction,
  2026-11-23). Each has an aim under the thesis, an entry condition, an exit
  condition and non-goals. Segment A carries mostly backend work with little
  immediate user value; to keep its contracts from being designed for imagined
  needs, each foundation piece ships with its first real consumer, even a thin one.
- **Rows.** Each checkpoint names its outcome, what it includes, its first
  consumer, what it depends on and what kind of gate closes it. That is a shape,
  not a specification: exact populations, tests, gates and stops are fixed when
  the user accepts the row at its start, under [SCOPE](procedures/SCOPE.md).
  Rows are in dependency order; a row may be reordered within its dependencies
  or split (M2-B9a, M2-B9b), and an id is never reused once its row is
  accepted. Completed segments list
  their rows in numerical order.
- **Status.** A row reads `- **M2-A1 Title** (status)`. Its status opens with
  one of three states and no other word:
  - `proposed`: every row until the user accepts it. It authorizes nothing.
  - `active, accepted YYYY-MM-DD`: from the user's acceptance until the row
    closes. A wait or hold is said after the date, not by another state.
  - `complete, YYYY-MM-DD`: set, with the closing date, by the commit that
    closes the row or records its delivery. The acceptance date may follow. The
    commit that completes a split row's last child completes its parent.

  `python -m tools.pages plan` warns about a row that breaks this.
- **Where requirements go.** A checkpoint's first commit moves the decisions it
  relies on from the feature specification into the owning documents (FEATURES,
  ARCHITECTURE, DATABASE and the component documents), makes any pending
  FEATURES or WORKFLOWS reconciliation, and leaves a pointer in the
  specification. Contracts several checkpoints share (session progress and hold
  reason, the ledger instance id, ids never reused, the maintenance gate, the
  queue contract) move into ARCHITECTURE or DATABASE at the start of the
  checkpoint that first implements them.
- **Completion.** A complete row shrinks to its outcome, its evidence record and
  any accepted residuals. The specification shrinks as rows start, so this plan
  becomes a register as M2 proceeds, without separate compaction passes.
- **Deferred work.** Recorded in the row that will own it and reviewed when that
  row is expanded, under [SCOPE](procedures/SCOPE.md#deferred-work).
- **Mechanism ledger.** Each segment keeps one, under its header: a line per
  recurrence pause, kept when rows condense, under
  [SCOPE](procedures/SCOPE.md#mechanism-ledger). Mechanisms still open when a
  segment closes are carried into the next segment's ledger.
- **Set aside.** Items the user chose not to pursue are listed under
  [Set Aside](#set-aside), apart from Unowned. No row reviews them.
- **Workspace holds.** Worktrees, fixtures, scratch and external folders kept
  across sessions until a user decision or a named closeout are listed under
  [Workspace Holds](#workspace-holds), not only in HANDOFF, which each session
  replaces. An entry leaves when its resource is released or the user decides.
- **Ride-alongs.** Items outside the thesis become rows only when the user
  accepts them; until then each keeps the ordering constraint listed for it.

### Segment A — Safe To Change The Databases

- **Aim:** released data survives schema changes, development cannot casually
  damage the user's live data, and the foundations B and C build on exist.
- **Entry:** none. **Non-goals:** the History and Data pages (B); anything
  surviving a restart (C).
- **Exit:** the v0.1.0 fixture databases migrate to the current schema;
  maintenance refuses under any writer in any process; session progress and
  hold reason are core contracts; Plan and Inventory share one review surface.
- **Closed** (2026-12-06, at `60b5b617`; every row complete, 2026-11-24 to
  2026-12-06):
  - Migration: met by M2-A3, with M2-A9d's amended v4→v5 step. The
    rehearsal on a copy of real data belongs to M2-R1.
  - Maintenance refusal: met by M2-A3's claims and M2-A4's commands and
    admission refusal.
  - Session progress and hold reason: met only in revised form. Progress and
    the held state are core contracts (M2-A5); the hold reason itself has no
    type until M2-B9 adds the predecessor (user decision, 2026-11-27).
  - One review surface: met by M2-A6a (chrome), M2-A6b (rows) and M2-A13c
    (flows).

  Rows are listed in numerical order, not delivery order. Task history is in
  [CHANGELOG](../CHANGELOG.md) "M2 Segment A"; each row's full record before
  condensing is in Git (`git show 60b5b617:docs/M2_PLAN.md`). Open work found
  in Segment A has moved to the rows that own it, [Unowned](#unowned) and
  [Ride-Alongs](#ride-alongs-and-later). Where a row below says an item moved
  to Unowned, the 2026-12-13 reorganization may have moved it on, to a
  Segment B row, M2-C2 or [Set Aside](#set-aside).

Checkpoints:

- **M2-A1 Live-data guard** (complete, 2026-11-24; `9bb58fa9`). Source-tree
  work cannot change the live production databases unless told to by an
  explicit path. A session-wide audit hook fails any test that tries to change
  the live root, even when the refusal is swallowed
  ([TESTS](TESTS.md#live-data-guard)). CHANGELOG "Guard live production data
  from source-tree work"; no evidence record.
  - User decisions (2026-11-24): only the PyInstaller release defaults to
    `%LOCALAPPDATA%\NamiSync`; source runs and the development shell share
    `%LOCALAPPDATA%\NamiSync-Development`, and the desktop identity follows
    the resolved root, revising SH-G-10 ([INTERFACES](INTERFACES.md),
    [COMMANDLINE](COMMANDLINE.md)).
  - Accepted residuals: native `ctypes` calls, SQL `ATTACH` on open
    connections, UNC aliases, 8.3 names and links are not seen by the hook; a
    GUI launched with a gallery data root keeps the production identity.
- **M2-A2 Spikes** (complete, 2026-11-24). Window framing, drag-and-drop paths,
  completion notification, volume overview queries and Stop's
  cancel-to-release time were checked live; each result is in its feature's
  entry in the [feature specification](#feature-specification). Evidence:
  [EV-0040](../evidence/EV-0040/README.md) (spikes),
  [EV-0041](../evidence/EV-0041/README.md) (desktop checks),
  [EV-0042](../evidence/EV-0042/README.md) (framing fixes),
  [EV-0043](../evidence/EV-0043/README.md) (maximized caption, visual
  behavior confirmed by the user) and
  [EV-0044](../evidence/EV-0044/README.md) (restore-size growth traced to
  WinForms, remedy demonstrated). CHANGELOG "Spikes for M2 designs".
  - User decisions (2026-11-24): toasts are a user-enabled setting; the
    planner is stoppable no later than M2-B10.
  - Unchecked, each recorded in its feature entry: UNC drops (Drag-and-drop
    Setup), stopping a cold scan of a sleeping disk (Stop while checking,
    scanning or planning) and USB disk standby (Volume overview).
- **M2-A3 Maintenance claim and schema migration** (complete, 2026-11-25; four
  commits: the v0.1.0 fixture, format constants and vectors, the maintenance
  claim, and the schema with its migrator and admission). A database written
  by v0.1.0 migrates to ledger schema 5 and history schema 9 when the desktop
  starts or a mutating CLI command runs, keeping every row and id and
  publishing a verified backup first; anything else is refused, never
  half-migrated and never under a writer. Behavior is in
  [DATABASE](DATABASE.md#schema-evolution),
  [ARCHITECTURE](ARCHITECTURE.md#38-persistence-boundary) and
  [CORE](CORE.md); gate record [EV-0045](../evidence/EV-0045/README.md).
  CHANGELOG "Maintenance claim and schema migration".
  - Decisions: the gate first, with migration as its first consumer (user,
    2026-11-24). Made in the row's design and open to the user's revision
    (2026-11-25): a v0.1.0 process is detected by the database files, not by
    `Local\NamiSync.Desktop`; one transaction per database with no automatic
    restore; `locations`, `mappings` and `inventory` use `AUTOINCREMENT`; a
    history run's ledger instance is nullable; the CLI announces a migration
    on standard output, the desktop only in its log.
  - Accepted residuals: migration limits are listed in
    [DATABASE](DATABASE.md#migration-limits) and decided by
    [DEFENSE §2.5.4](DEFENSE.md#254-migrating-a-released-database); M2-A9d
    replaced the path-key residual.
  - Moved out: the copied-dispatcher deadline misses to [Unowned](#unowned)
    "Test-suite residuals"; what A3 handed to A4 was delivered there.
- **M2-A4 Maintenance commands** (complete, 2026-11-25 to 2026-11-27;
  `650110fd` to `1c940e60`). Check, backup and restore run as CLI maintenance
  commands under both of A3's exclusive claims; restore issues a new ledger
  instance id with its lineage, and History marks a run with no instance, or
  one outside the ancestor chain, as belonging to an earlier ledger. Plans
  held in memory and integrity continuations record their ledger instance,
  and start or resume refuses a mismatch before any filesystem change. Work
  started under maintenance is refused at admission; rotation keeps three
  backups per database. Behavior is in
  [DATABASE](DATABASE.md#data-protection),
  [its maintenance claim](DATABASE.md#maintenance-claim) and
  [COMMANDLINE](COMMANDLINE.md); CHANGELOG "Database maintenance commands";
  no evidence record.
  - Accepted residuals:
    - A plan made while no ledger exists records no instance and runs against
      the ledger execution creates or finds (user decision, 2026-11-25).
    - An interruption between the ledger's migration and History's leaves a
      genuine pair's 0.1.0 runs shown as an earlier ledger (user decision,
      2026-11-26).
    - Not exercised by a real fault: an unconfirmed or failed CLI restore, an
      in-place restore stopped mid-copy by a lock, and a backup-removal
      failure.
    - Open in BUGS, not holding the row: [BUG-0320](BUGS.md#bug-0320), cold
      validation beside a live writer (accepted as bounded and harmless, user
      decision 2026-11-27), and [BUG-0321](BUGS.md#bug-0321), nested custom
      database paths.
  - Moved out: five items to M2-B3 and one to M2-B8; narrowing the stamp
    condition at the first post-M2 schema step to M2-B3c's staged-migration
    item.
- **M2-A5 Session progress and hold reason** (complete, 2026-11-27;
  `46c461a5` to `5ceaaa08`, review fixes to `222b89b7`). Pause all and Resume
  all ship in the task rail header through one bounded bridge command. A held
  session is `PAUSED` with no start time, reached by the one new edge
  `PENDING` to `PAUSED`; progress (none or a saved continuation) derives from
  the start time, and the snapshot carries server-derived can pause, can
  resume and can stop. A resumed session that fails before running again is
  settled from its checkpoint by the registration's `settle_failed`. Behavior
  is in [CORE](CORE.md), [DISPATCHER](DISPATCHER.md),
  [WORKFLOWS](WORKFLOWS.md), [BRIDGE](BRIDGE.md) and
  [DESKTOP_UI](DESKTOP_UI.md); CHANGELOG "Pause all and Resume all"; no
  evidence record. Fixed in delivery: [BUG-0322](BUGS.md#bug-0322),
  [BUG-0323](BUGS.md#bug-0323), [BUG-0324](BUGS.md#bug-0324),
  [BUG-0326](BUGS.md#bug-0326), [BUG-0327](BUGS.md#bug-0327) and
  [BUG-0328](BUGS.md#bug-0328).
  - User decisions (2026-11-27): held is `PAUSED` with no start time, with no
    `HELD` state and no format change; the hold reason's type and release
    predicate are recorded in M2-B9; Pause all is point-in-time, not a mode.
  - Moved out: accepted limits and latent defects to CORE, WORKFLOWS,
    DISPATCHER and DESKTOP_UI; Resume all and `INTERRUPTED` to M2-C2; a
    refused resume returning to paused to [Unowned](#unowned).
- **M2-A6a Shared review chrome** (complete, 2026-11-29; `bca696eb` to
  `31b255a3`). Plan and Inventory build their chrome through one review
  surface (`review_surface.js`): the task function selector, the status card,
  the toolbar and Details; pages supply content, columns, cells, facts,
  actions and strings. One guidance function words every lifecycle for both
  pages, and every printed direction names a shown control that does what it
  says. Behavior is in [DESKTOP_UI](DESKTOP_UI.md); CHANGELOG "Shared review
  chrome"; no evidence record.
  - User decisions: split from M2-A6 with M2-A10 first (2026-11-28); the
    selector offers Sync and Integrity under the accessible name "Task
    function", Setup's picker stays a form control, and Cancel arms first for
    every pausable kind while plans and scans stop on one click (2026-11-29).
  - Moved out: the "Unknown" wording to [Unowned](#unowned) "Review chrome
    residual"; the other chrome residuals were delivered by M2-A11.
- **M2-A6b One windowed row substrate** (complete, 2026-11-29; `f7b01073` to
  `a2d46917`; GUI review closed 2026-12-02). Plan and Inventory rows come
  from one component, `data_table.js`, which owns the header row, the
  windowed body, the active row, the keyboard, the empty state and interrupt
  listeners. Both pages follow the tree model with one list Tab stop and
  `aria-activedescendant`. Behavior is in
  [DESKTOP_UI](DESKTOP_UI.md#review-viewport-focus-and-navigation); CHANGELOG
  "Shared review chrome" and "GUI review corrections"; window loading and
  Down-hold measurements in [EV-0050](../evidence/EV-0050/README.md).
  - User decisions (2026-11-29): headers drop table roles; parity compares
    the row frame, with cells as page content; Plan's in-row keyboard matches
    Inventory; Tab reaches only the active row's controls on both pages; a
    focus-caused scroll never turns Follow off; Up/Down from inside the list
    is its own travel; Plan commits app-published windows passively. The user
    closed M2-A6 with high contrast unreviewed (2026-12-02).
  - Moved out: the focus residuals, the Space toggle, treegrid roles and the
    GUI review residuals to [Unowned](#unowned).
- **M2-A7 One table component** (complete, 2026-12-02; `196dd6ac` to
  `15e401f4`). Setup's Recent pairs and batch are instances of
  `data_table.js`, so no native table remains, and every instance supplies
  its row height. A flat instance publishes its rows as one window of at most
  256 with inert fillers; its row-action mode paints whole-row pointer states
  from one rule block, keeps rows by key and forwards a row click to the
  row's one button. The component root is a `rowgroup`, and the page owns the
  `role="table"` wrapper, header row and column template. CHANGELOG "One
  table component" and "A7 review follow-ups"; no evidence record.
  - Accepted residuals: the static no-native-table check does not see dynamic
    tag names, `insertRow` or `display: table`; the review residuals are
    [Unowned](#unowned) "A7 review residuals" (accepted as harmless, user
    decision 2026-12-03).
- **M2-A8 Physical-disk scheduling** (complete, 2026-11-27; `4e80056d` to
  `7da7af2e`, review fixes to `35bf01d2`). Sessions whose roots sit on one
  spinning disk run one at a time in the process; non-spinning roots are not
  ordered. Each registration resolves its roots to physical disks at every
  start attempt, from their paths; keys are opaque and never stored, and a
  failed reading means no keys, never a refusal. A disk counts as spinning
  unless it is a non-USB disk reporting no seek penalty. Behavior and limits
  are in [CORE](CORE.md), [DISPATCHER](DISPATCHER.md) and
  [WORKFLOWS](WORKFLOWS.md); gate record
  [EV-0046](../evidence/EV-0046/README.md); CHANGELOG "Physical-disk
  scheduling". Fixed in delivery: [BUG-0325](BUGS.md#bug-0325).
  - User decisions (2026-11-27): keys serialize within one process only, and
    volume custody stays the only cross-process lock; the fixture is disk 0,
    a SATA HDD carrying `J:` and a 4 GB `M:`. The drive-letter consolidation
    followed user direction (2026-11-28).
  - Moved out: limits to WORKFLOWS and DISPATCHER; the quiet advisory for an
    unreadable key to the drive-type notices ride-along.
- **M2-A9 Capacity decision** (complete, 2026-12-02, reopened for A9e and
  closed 2026-12-03; key commits: start-response split `60076534`, lazy
  loading `f4080f5c`, bounds `f3b05d38`, notices `5709b5dc`, full-rail owner
  `cc56bc09`, follow-ups `aface8f8`, `f84bf961`, `a6f8866d`). The task bound
  is 128, with a bridge handler ceiling of 144 and a start-response cap of
  304. Task start and execution entries are bounded by the task limit, at
  most two per task; the 48-entry pool holds only Refresh, integrity and
  visibility. Reviews load on selection, and one renderer state owns the
  full-rail fact. Profile, drivers and the 128 remeasure are in
  [PERFORMANCE](PERFORMANCE.md#task-capacity--2026-12-02) and
  [EV-0052](../evidence/EV-0052/README.md); the planner investigation in
  [EV-0051](../evidence/EV-0051/README.md). CHANGELOG "Task start capacity",
  "Task bound and plan review loading" and "A9 review follow-ups".
  - User decisions (2026-12-02): optimization rows A9a then A9b before the
    profile; the remaining planner and adoption costs get no row, and
    observation caching is not A9's; the start-response pools split as above,
    stated in DEFENSE, ARCHITECTURE, INTERFACES and BRIDGE; task bound 128,
    handler ceiling 144, lazy review loading, a start-response cap of exactly
    304 (2 × 128 + 48) and a setup batch of 48 pairs; notices are the README
    and the full-rail message, with no in-app rows notice and no `list_tasks`
    change; one owner for the full-rail fact. 2026-12-03: one owner for the
    execution fact (both writers of `executionStarted` mark the shown summary
    committed).
  - Accepted residuals:
    - An execution card with no review keeps its session-state title; only
      test harnesses reach it.
    - A bulk cancel over 64 sessions: recorded in M2-B10.
    - A read landing between the drain's execution publish and
      `mark_selection_committed` can re-open selection until the next read
      (gap measured at 0.7-4.2 µs; edits are refused with no effect).
    - A start answered "frozen", then a failed reread, leaves selection
      editable until rail adoption; only the CLI's non-task start does that.
    - Wording: a refused terminal release reads "Task recovery paused. Select
      Retry updates on this task."; a refused batch row shows the full-rail
      text only as tooltip and accessible description; the inventory-capacity
      message does not name Rebaseline; "Close a finished task" cannot be
      followed literally when every task is live or queued.
  - Moved out: "Planner secondary costs" and the checkpoint review residuals
    to [Unowned](#unowned).
- **M2-A9a Plan derivation scaling** (complete, 2026-12-02; `f654c6a2`,
  `470800a0`, `4b25873f`). Directory cleanup indexes blockers, direct
  children and removals once by ancestor key through the core helper
  `relative_key_ancestors`; the rename search indexes stored pairs by source
  identity once per plan. Every plan is byte-identical for the planner's typed
  inputs, pinned by 340 fingerprint vectors
  (`tests/planner/test_plan_vectors.py`). Bounds are in
  [PLANNER](PLANNER.md); remeasure in
  [PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02) and
  [EV-0051](../evidence/EV-0051/README.md). CHANGELOG "Planner scaling".
- **M2-A9b Quarantine scaling** (complete, 2026-12-02; `e0e28571`,
  `c46c5f9b`). `quarantined_operation_ids` walks each operation path's
  ancestors against the blocked sets and tests destructive paths against the
  blocked targets' ancestor closure; with nothing blocked it walks none. A
  whole A9a/A9b review found no correctness, safety or equivalence regression
  over 7,000 differential cases and child-process CLI runs; its pre-existing
  findings went to A9c and A9d (user decision, 2026-12-02). CHANGELOG
  "Planner scaling".
- **M2-A9c Planner record and collision fixes** (complete, 2026-12-02;
  `cf092326`, `6494e947`, `e509e955`, `f3be0f50`). User decision
  (2026-12-02): fix every pre-existing planner quirk found at the A9 review,
  including unreachable ones. Each blocked row of a source case collision
  carries its own record's spelling and stat; records refuse a `rel_path`
  that is not canonically spelled; the planner requires every ancestor of a
  source directory; a parent's cleanup depends on every child cleanup with an
  exactly matching parent spelling. Fingerprints changed only for the inputs
  each fix names. The planner/workflow split of unsupported entries is not a
  defect and stays as PLANNER states it. CHANGELOG "Path keys and planner
  records".
- **M2-A9d NTFS path-key fold** (complete, 2026-12-02; `c35707d9`).
  `rel_path_key` follows CORE's Windows/NTFS one-code-point case mapping
  through a static upcase table, replacing Python `upper()`, which differed on
  559 code points and left such mappings failing closed;
  `FilterSet.excludes` uses the shared fold. CHANGELOG "Path keys and planner
  records".
  - User decisions (2026-12-02): the path-key format goes from 1 to 2 and
    unreleased ledger v5 is amended in place, its v4→v5 step rekeying
    `inventory.rel_path_key` and `locations.volume_relative_path_key`; a
    development v5 ledger stamped path-key 1 is refused and needs a reset. On
    a collision the migration keeps the row whose file is present; for two
    locations on one volume, the latest `last_seen_at`, then the lower id. The
    backup keeps dropped rows, startup is never blocked, and any other row
    removal rolls back.
  - Accepted residuals: NTFS volumes formatted by older Windows, and exFAT,
    ReFS or SMB targets, may fold slightly differently and fail as a refusal
    (case-sensitive NTFS file-level cases inferred); the location keep rule
    can drop the location that owns a mapping, leaving its records only in the
    backup (user disposition 2026-12-02, DEFENSE §2.5.4 best-effort import),
    with no further refinement unless collisions become common.
- **M2-A9e Plan review from scan evidence** (complete, 2026-12-03; product
  `5e466e63`, remeasure `b567b875`, fixes `3c307ca5`, `e6f8ec9f`, `1a6053e7`
  and `a3051a1f`). Plan review judges source, target, prior-target and parent
  facts from the scans instead of observing each subject, plus a fresh
  run-level judgment of roots and volume binding, free space, trash location
  and writability. Orphan-temp enumeration runs only when required bytes
  exceed free space, and representability is a pure length check. Execution
  preflight and the executor's per-operation guards still re-observe
  everything (DEFENSE §5.4). [EV-0053](../evidence/EV-0053/README.md)
  remeasured 100k/30k files at 80.1 to 32.4 s. CHANGELOG "Plan review from
  scan evidence".
  - User decisions (2026-12-03): review observation is not a safety gate, and
    DEFENSE §1.3 states the smaller charge; target folders the scan did not
    enumerate refuse changed items at review with `incomplete_target_scan`,
    so one change into an unlisted folder blocks the whole plan; the scanner
    records an entry it cannot represent as an unsupported record (reusing
    `unknown_type`), and an unrepresentable target root counts as an unlisted
    root.
  - Non-goals: admission caching, partial rescans, execution-preflight
    speed-up (52-55 s at 100k, EV-0053), planner and adoption secondary
    costs, new refusal codes.
  - Accepted residuals: a destination at the 32,767-character limit passes
    both preflights and fails at copy as one failed item; the over-long
    refusal prints the whole path without "at"; "Phase: execution-preflight"
    prints on the prompt line; review shows NFC and NFD twins alike; desktop
    inventory detail shows "Unsupported reason: unknown_type" for
    unrepresentable entries; `path_unrepresentable` entries stay unrecorded.
  - Moved out: Execute after a target folder turns unreadable to
    [Unowned](#unowned).
- **M2-A10 Task lifecycle on the wire** (complete, 2026-11-29; `d9b11559`,
  `609056c3`, `3e72b2d1`). Task snapshot v5 carries the session's current
  lifecycle, `pending` included, as `lifecycle_state` in place of
  `control_state`; v4 is refused. Recovery from the session record sets it,
  so a start or a pause lost in a Gap no longer leaves stale wording. Pages
  word every state from it and take actions only from the server
  capabilities. Contracts are in [BRIDGE](BRIDGE.md) and
  [DESKTOP_UI](DESKTOP_UI.md); the partial-replay window is measured in
  [EV-0047](../evidence/EV-0047/README.md); CHANGELOG "Task lifecycle on the
  wire".
  - User decisions: v5 exposes the lifecycle directly, capabilities stay the
    only source of actions, and `session_progress` still separates held from
    paused after work (2026-11-28); a terminal state that arrives before its
    record reads as in progress until the record lands, and the stale
    lifecycle a partial recovery replay can show for one drain is an accepted
    limit (2026-11-29).
  - Moved out: the partial-replay limit to BRIDGE; the finalizing window and
    rail wording gaps to DESKTOP_UI; the browser validator gap to
    [Unowned](#unowned).
- **M2-A11 Post-A6 bugfix and lifecycle consolidation** (complete,
  2026-11-30, review corrections 2026-12-02; `9fa08a4a`, `cadb1095`,
  `8a4b1431`, `246efff6`, `e6149525`, `575c84c6`, `c3c70af1`, `ae890575`).
  The execution-review harness keeps the primary failure across native close;
  review tables account for device-pixel rounding on reveal; returning to a
  review needs a fresh Cancel arm, and hidden panes keep unsent search text;
  rail and review pages use observed lifecycle, control attempts and current
  recovery actions, Reload owns its direction, and lost observation withdraws
  session controls. Seven of the eight A6a chrome residuals were addressed.
  CHANGELOG "Post-A6 review corrections"; no evidence record.
  - User decisions (2026-12-02): a manual scroll leaves the active row on its
    node; Up/Down continue from the server highlight and Shift+arrow from the
    anchor; Enter, Right/Left and the context-menu key reveal the active row
    before acting; a published window ends manual-scroll travel; a focused
    Inventory checkbox whose row pages out returns focus to the list.
  - Moved out: "A11 review residuals", the missing-value wording and the
    Settings-return viewport to [Unowned](#unowned).
- **M2-A12 Test organization** (complete, 2026-12-01; `b35b7152`, `23a8f48e`;
  reopened follow-ups `dd324eaa`, `cff4152a`, `b5a6d346`, `aecdacef`). Test
  modules live under their primary departments, with ownership derived from
  paths ([TESTS](TESTS.md)). The user reopened the row on 2026-12-01 for the
  review repairs (reserved-character URI fixtures, importlib collection so
  basenames coexist), clearer names and guarantee-based splits of six large
  modules, native ESM probe fixtures and shared maintenance helpers. No
  behavioral detector was retired; product sources, custody authority,
  live-data protection and headed witness bodies are unchanged. Evidence
  [EV-0048](../evidence/EV-0048/README.md) and
  [EV-0049](../evidence/EV-0049/README.md); CHANGELOG "Test organization and
  maintainability".
- **M2-A13 Ownership consolidation** (complete, 2026-12-06; `e1fd401a` to
  `cdf111d8`; accepted by user direction, 2026-12-03). Segment A's recurrence
  pauses shared one mechanism: a fact kept in several places, each copy
  outliving it. The consolidation review after A9 found the same structure in
  the desktop adapter and the frontend that Segment B builds on. Each fact now
  has one owner, so a further copy cannot be written without touching it. The
  wire changed only by A13a's start race codes. The cleanup before the row is
  CHANGELOG "Segment A consolidation cleanup".
  - **M2-A13a Desktop adapter** (complete, 2026-12-04;
    `e1fd401a`..`df5b8d96`). The lifecycle owns task existence and its slot
    (`_release_slot_locked`), and a closing task stays counted until the
    registry detaches it, which removed B10's close/create race by
    construction. One lifecycle `_begin_start` claims every start; one service
    `_start_task_session` holds the one `abort_task_start` call; one registry
    `_start` builds the one `_StartResponse`; the registry's `_drop_task`
    writes the close tombstone and removes the task, its views and its
    responses, in the order INTERFACES "Task lifecycle ownership" owns. The
    dead `start_task_plan` path is deleted, and SH-G-8 v1 closes as
    [EV-0054](../evidence/EV-0054/README.md). CHANGELOG "Desktop task
    ownership".
    - User decisions (2026-12-03 and 2026-12-04): every start claim and start
      replay refusal maps through one table; review commitment moves to
      M2-B9. Non-goals: the close-to-start-response coupling, the service's
      unlocked dict reads and recalibrating custody.
    - Accepted residuals: a same-command retry attaching after the first
      attempt's claim was released, before its response completes, gets
      `internal_error`; a failed slot release leaks that slot until restart;
      in a failed start's deferred-cleanup window a Refresh or integrity start
      on an ineligible task gets `command_conflict`, not `task_unavailable`.
    - Moved out: the execution start cleanup gaps to [Unowned](#unowned).
  - **M2-A13b Frontend task record** (complete, 2026-12-04;
    `b0162e41`..`c5c0677c`). The frontend task is snapshot, review, attempts
    and causes, read through accessor functions; `executionControlState`, the
    client revision counters and the full-rail registry are gone. Every
    message holder stores a frozen `{code, params}` cause from a closed table,
    and one `wording(cause, context)` in `causes.js` renders text; no code
    compares message texts except the bridge's wire-envelope check. Counters
    became `read_token.js` identity slots, each kind witnessed by a probe that
    fails when it never renews. Every expected text stayed byte-identical.
    CHANGELOG "Desktop task record".
    - User decisions (2026-12-03 and 2026-12-04): the one writer of the
      execution session settles any Execute attempt for that Plan as
      accepted, and when it records an execution while the task is still
      listed on its Plan session the page reads the task list, and Close and
      Plan again wait for the move; a full-rail cause carries a live
      `isHeld()` check, the one function param allowed; the recurrence
      acceptance test for the Verify-move mechanism is waived (2026-12-04).
    - Non-goals: Setup form internals beyond their messages becoming causes;
      status titles and labels that are not causes; any wording change.
    - Accepted residual: the increment scan cannot see a counter stepped by
      another amount, through a helper or under a name without a revision,
      generation, epoch or version suffix.
    - Moved out: the Verify-move gaps, the writes without a navigation bump
      and the renews no probe kills to [Unowned](#unowned).
  - **M2-A13c Shared review flows** (complete, 2026-12-06;
    `04c5846f`..`cdf111d8`). Plan and Inventory share one flow each for
    detail reads (`readReviewDetail`), window reads (`readReviewWindow`) and
    view changes (`changeReviewView`). `requestReviewRead` is the one review
    read owner, which starts, defers, remembers or refuses a read and settles
    one outcome; `renewReviewAction` is the only renewer of a review action
    and settles the pending state it retires. At A13c close, static checks pinned
    both and the matrix classified every difference. S9 replaced the
    inventories and the matrix with [behavioral checks](TESTS.md).
    The behavioral decisions below still apply. CHANGELOG
    "Desktop review flows".
    - User decisions (2026-12-05 and 2026-12-06): the flow matrix was the
      A13c parity close condition (U1); the review-load pair shares only a load
      frame (U2); Plan reads stop while a Close is pending (U3); a search
      typed during a pending view change turns Follow off on both surfaces
      (U5); a forced load requested during a load is remembered and the
      refusal recomputed (U6); a Plan view change that carries on after the
      user navigates away is intended (U7); a failed view change reloads once
      by itself and shows view_unavailable with Reload view only if that
      reload fails (U8); a failed load beside a shown review shows only
      view_unavailable (U9); a stored load failure is retried on return or
      Reload view, never on a task-list refresh (U10); after the two
      recurrence pauses, build the review read owner and the action helper; a
      sent search the host never applied is not sent again after Reload view.
    - Accepted: the "`app.js` shrinks" falsifier is not met (non-blank lines
      4535 → 4654); the growth comes from the read owner, U6/U10 and the
      action helper, each accepted by the user.
    - Residual limits: action classification is by value name, so a new flow
      reusing a held name with a token-gated `finally` could still strand it
      (inferred, contrived); the static scan misses an action slot aliased
      under another name.
    - Moved out: the recorded flow residuals to [Unowned](#unowned) and the
      witness gaps to [Set Aside](#set-aside).

Mechanism ledger (Segment A, closed; reconstructed on 2026-12-13 from the
record before condensing, under
[SCOPE](procedures/SCOPE.md#mechanism-ledger)):

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| 2026-11-25 | A4 | A schema stamp rule built wider than the migration policy | database | `ed4c85e3`; [DEFENSE §2.5.4](DEFENSE.md#254-migrating-a-released-database) | not yet in force |
| 2026-11-28 | A5 | A failure settled outside the owner of the broken invariant | dispatcher, workflows | [BUG-0327](BUGS.md#bug-0327) | not yet in force |
| 2026-11-29 | A6a | A direction naming a control the page does not offer | desktop page | [BUG-0335](BUGS.md#bug-0335) | not yet in force |
| 2026-11-29 | A6b | Focus and keyboard travel decided per page | desktop page | A6b row | not yet in force |
| 2026-12-02 | A9 | A fact kept in several places, each copy outliving it | desktop page | [BUG-0341](BUGS.md#bug-0341) | not yet in force |
| 2026-12-03 | A9 | The same | desktop page | [BUG-0342](BUGS.md#bug-0342) | not yet in force |
| 2026-12-03 | A9e | Review trusting scan evidence the scanner does not record | scanner, preflight | [BUG-0358](BUGS.md#bug-0358), [BUG-0359](BUGS.md#bug-0359) | met |
| 2026-12-04 | A13b | A fact kept in several places (execution existence after a Verify move) | desktop page | B9's inherited item | previously waived, verified in S4 |
| 2026-12-05 | A13c | A fact kept in several places (who starts a review read and settles it) | desktop page | [BUG-0337](BUGS.md#bug-0337) | met |
| 2026-12-06 | A13c | A fact kept in several places (a pending marker another flow retires) | desktop page | [BUG-0336](BUGS.md#bug-0336) | met; pending values are classified by name |

The acceptance test dates from 2026-12-03. A6a's directions are arguably the
copied-fact mechanism too.

### Segment B — See And Act On What Happened

- **Resumed** after [test consolidation](#test-consolidation) and S18
  on 2026-12-18. B6 and B21 completed on 2026-12-19, B3a, B23 and B3b on
  2026-12-20. G1 followed B3b. Recheck pending designs against the new
  owners before accepting them.
- **Aim:** the user can see what NamiSync did and knows, manage its data, retry
  or change a task in place, and act on many tasks at once.
- **Entry:** A3 and A4 for anything that reads or changes the databases in a new
  way; A5 for retry and rail actions; A7 for new tables; A2's framing spike
  for the window rows.
- **Exit:** the History and Data pages, run notes, maintenance in the
  desktop, in-place retry and Edit setup, the recorded queue contract,
  rail actions and CLI parity's decided parts.
- **Non-goals:** anything surviving a restart beyond M1's behavior (C).
- **Reorganized** (user direction, 2026-12-13, after the Segment A review).
  No row had been accepted, so the rows were renumbered to the proposed work
  order; the Data page keeps B3, split into B3a to B3c, and is worked after
  B8. The window rows come first so that new pages are built on the final
  header and navigation; B1 and B4 were the Custom title bar ride-along.
  Records written before this date (Git history, evidence, and Segment B
  rows named in commit messages) use the old ids: old B1 History is B6, B2
  queue is B8, B4 annotations is B11, B5 retry is B9, B6 rail actions is B10,
  B7 CLI parity is B12 and B8 presets is B13. B1, B2, B4, B5, B7 and B14 are
  new rows.

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)):

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| carried from A | A6a, A9, A13b, A13c | A fact kept in several places, each copy outliving it | desktop page and adapter | six pauses in Segment A's ledger | Verify move closed in S4. S5 removed the action-name lifetime rules |
| 2026-12-14 | B12b, B12c | Whether two paths name the same file or place is decided by comparing their spellings, not by the owner of that identity | CLI path admission, database placement | B12b's target bound by History's path text (fixed before `1bed0da7`); B12c's operations file replacing History, its claim and `settings.json` through a `\\?\` spelling, and writing inside a root through an admin share (recovery branch `claude/wip-20261214-b12c`, `1de3e38d`); the admin-share database placement at base | met at the migrated sites by delegation to M2-B16's owner (`96ca249d`); elsewhere a drift guard, with named residuals |
| 2026-12-14 | B5 | The row a list marks current and the row its next key acts from are decided apart, so they can differ | shared table | B5 checkpoint review F1, F2; the item 4 review finding | not met: the one rule held (no settled origin mismatch found), but its named travel broke held-arrow painting and the repair's second review found two more instances (a Shift key after a held arrow refused as a conflict; Space after a held arrow leaving the highlight behind); parked on `claude/m2-b5-active` as M2-B15 (user, 2026-12-14); F1's narrow fix landed (`590d5af1`); akin to the carried line. Reorganized under M2-B15 (user, 2026-12-15): one travel origin in the table, the active row moved only by a painted reply. Outcome B1's first review found the retained active index stale after a passive commit of another view; its fix's second review found the index dropped on any view revision bump, including selection-only bumps; parked on `claude/wip-20261215-1409-b15b1` (2026-12-15). The user chose (2026-12-15): the page tells the table when a commit may have moved rows, and the table forgets the position only then; one build and one final review; if that review finds another case, B1 keeps the old position after a view change instead, filed as an open bug, without asking again. That review found Plan's sort, search, filter and collapse moving rows unsignalled, so Space could toggle an unmarked row's selection. The user then directed (2026-12-15) that Plan inherit Inventory's behaviour: after a view change the active row follows its node's new position and stays active, or, when the node is gone, the next key starts from the first row; the page-signal design is withdrawn. Met for keyboard travel and view changes (2026-12-15, `60338fb7`): the final review found no further instance; a window of a new view that does not place the active row leaves no position, and row keys act only on the row holding the active node. Met for every scroll (2026-12-15, `00a11ce0`, outcome D): the active row is a node that only the user's input, a painted reply or a view change's anchor changes; a static check names its writers and keeps geometry out of the commit and re-mark paths |
| 2026-12-15 | B12d, B12e | A typed refusal or limit from a lower layer reaches the command line through a broad or mismatched handler, so the printed reason, exit or guidance misdescribes what happened, up to claiming changes may have been made when none were | CLI error presentation | B12e's inherited settings-format item; B12d's merged-filters guidance; B12e review F1 (a population limit on `missing acknowledge` ends as an unexpected error) and F4 (a settings read failure reported as a save failure) | met for the committed CLI by M2-B17 (`128f88a1`): a new error class or a broad handler that skips the table fails its drift guard; B12e's instances join on resumption |
| 2026-12-15 | B15 | A mark that the user scrolled ends at the first scroll event, not with the user's gesture | shared table | BUG-0380, BUG-0390, BUG-0392 | not met: outcome A's second review (2026-12-15) found an explicit write ending a gesture the user still holds, and a kept Follow update outliving Follow's off or a view change; parked on `claude/wip-20261215-1247-b15a`; akin to the carried line. The user approved (2026-12-15) a narrowed fix with one further review round: an explicit write keeps the gesture, and the controller keeps no Follow update (the page re-follows at gesture end). Met (2026-12-15, `32da37da`): the final round found no triggerable instance; accepted limit, a focus change that scrolls during a wheel, touch or released press counts as the user's, so in-list focus moves use `preventScroll` |
| 2026-12-15 | B15 checkpoint review | Further instances of the B5 line and the receipt line: a run's end, Reload view or recovery rebuilds Plan's list without its active row; a keyboard step whose lookup meets a server highlight ahead of the painted one stops with no message | review pages and highlight runs | checkpoint review F1, F2, F4 | met (2026-12-15): proposals E and F approved by the user (2026-12-15), one build and one final review each. E met (2026-12-15, `a5ccb2f2`): a keyboard step's lookup reads only row identity, safe steps are resent on a strictly newer refusal, no exit is silent; the final review found no further instance. F met (2026-12-15, `15c38c21`): a reread of the same publication carries the active item and position through one shared helper, and Plan's reads anchor through one reader; the final review found no further instance |
| 2026-12-15 | B13 checkpoint review | A presets card's status line outlives the task, form, type or file state it was said for, and a change's failure is described by a cause other than the one that happened | presets cards (`presets.js`) | the review's F1 (Setup's status carried to other tasks and states) and F5 (a save, rename or delete rejected by the desktop read as a generic failure), fixed by instance; the builder's second instances: Settings' status is never cleared, and a rejected recovery says "Could not confirm" | parked for the user (2026-12-15): the owner design (`createStatus`, `failureText`, `FAILURE`) was applied once and its fresh review found further instances writable through the owner's own API (`say` takes any key at any time, so an answer said with the current key after `await` reaches another task) and past its static scan (`catch {`, `.catch`, `.then` rejections, codes held in constants); Setup's key also omits the form revision, so guidance about the form outlives an edit. State on `claude/wip-20261215-b13b-status-owner` (`c61219e2`); B13b's flag display waits on it. User decision, 2026-12-15: build one action runner in `presets.js` through which every preset action runs; it captures the context at start, including Setup's form revision, and takes every result, refusal and failure text from a table, so cards write no status text; fresh review. Refined by the user: should that review find the mechanism again, commit the runner anyway if it covers more than `c61219e2`, recording the gaps; fall back to `c61219e2` with its gaps recorded only if the runner does not plug the hole better. Closed 2026-12-16 under that rule: the runner's review found further instances writable without touching it and one live one, but the runner closes every route the earlier review found (cards cannot choose context or text, catch or await; Setup's context includes the form revision) and catches all 22 adapted seeds that `c61219e2` let through, so the runner was committed and its gaps recorded as BUG-0403 and BUG-0404 |
| 2026-12-18 | B7 checkpoint review | A run's outcome is held by the views of its current session, so a later session or a sibling view drops it while it is still true: after Refresh an unrecorded mismatch reads "Verified", and Plan's ended run omits the History warning its live view showed | integrity page, Plan review, rail | checkpoint review F1, F2 (F3, a degraded "Baseline created" card losing its explanation, joins them); earlier in the row, the O2 review's card warning ending at Refresh or a task error | akin to the carried line. B7's four outcomes are committed (`c271212f`, `494c6fda`, `ec84f122`, `75561c7d`, `f0f1a47b`). The user approved (2026-12-18) one reorganization, B7 O5: the workflows layer's retained run is the one source of what an ended run says, and one statement words it for every surface; one fresh review, and a further instance stops B7 for the user. Met (2026-12-18, `cc1f0dc2`, `eae121a8`): the fresh review, with real-process runs, closed every reviewed instance and found one more, a kept finding shown beside newer evidence from another task. The user accepted it as two truths from different times, on condition that the page names the last run and its end time (done). The confirming review found no further instance |
| 2026-12-15 | B15 | A retired highlight receipt counts as a run's base only in named cases, so input after an accepted but unpainted gesture is refused as a conflict | review highlight runs | BUG-0386 (M2-B5), BUG-0395 (B2 build, pre-existing; joined click step and Escape) | met (2026-12-15, `d48ba096`, outcome B2): any newer receipt for the same publication and view that is not a conflict is the base; the B2 review found no further instance and confirmed conflict receipts carry the current state |
| 2026-12-19 | B3a checkpoint review | A statement about a past event is derived from the ledger's present state, not from the event's own record, so a later event makes it false | History and command-line wording for forget, purge, verify and recent | BUG-0437; checkpoint review findings 2, 3, 5, 6, 8 (B3a row) | met (2026-12-20, `fe0a3703`): the user approved one correction; one verdict in the workflows layer reads the run's own record, and its fresh review found no further instance. Akin to the carried line and to the B7 line |
| 2026-12-19 | B3a checkpoint review | An optional dependency is admitted through a gate that requires it, or its unusable state is missed until the work is done, and the direction then names a step that does not address it | command-line forget and purge, History's start check | BUG-0436; checkpoint review findings 1, 4, 7 (B3a row) | met after a second decision (2026-12-20, `fe0a3703`): the correction's fresh review found one further instance, a line of its own blaming History for a ledger's refusal; the user approved removing it, and its confirmation found no other. Its directions are akin to A6a's line and the B12d, B12e line |
| 2026-12-20 | B3b | Guidance for a refusal or failure names a step that does not address the condition, or is unsafe where it is read | database maintenance and History guidance, window and command line | outcome 3's review: a restore command that named no database and so restored the default pair (fixed in `4f616f06`), and a failed backup's guidance that names none; outcome 4's review: a History another program is writing is directed to `namisync check`; the design study (2026-12-20, reproduced): the startup refusal of a damaged ledger opened with `--data-dir` names `namisync restore ledger` without databases, which replaces the healthy default ledger, and the Data and History pages name `namisync check` the same way | met (2026-12-20, `75e09fe0`): the user approved one correction as its own row, M2-B23. Every command the desktop shows is run as printed beside a healthy default pair; its first build's choice of a backup was withdrawn, not refined. B3b's checkpoint review found one older instance left, the location list beside a damaged ledger ([BUG-0446](BUGS.md#bug-0446)) |
| 2026-12-20 | B3b | A location id read from one ledger is used against the ledger that replaced it, because each holder of a copy is cleared by name after a restore | Setup, its queued pairs and folder admission | outcome 5's review: a queued pair already being admitted, and a choice put back by a cancelled Browse | met for a restore made in the same window (2026-12-20, outcome 5): a remembered choice and an admitted folder each carry the instance of the ledger they were read from, and admission refuses another's, so no page copy has to be found. A fresh review found no route past it. A restore by another process between an Inventory start's admission and its bind still reaches the wrong folder; that case is M2-B22's by user decision |
| 2026-12-22 | B3c | After an interrupted replacement, a surface treats the missing main as an empty or new database and leaves out the original kept beside it | database checks, locations, History and startup | O2's two reviews: directions that offered older kept copies, or moved a good one (fixed before `0b38d0f3`), [BUG-0455](BUGS.md#bug-0455); the checkpoint review: [BUG-0456](BUGS.md#bug-0456), older than the row. [BUG-0454](BUGS.md#bug-0454), damage read as an access problem, is akin | not applied: nothing is lost in any instance. Parked for the user as a proposed row. Akin to B3b's guidance line |

Checkpoints:

- **M2-B1 Window framing** (complete, 2026-12-14; accepted 2026-12-13).
  While the window presents Mica, the page extends into the native caption
  area through the three host pieces M2-A2's spike proved only work together:
  a `WM_NCCALCSIZE`/`WM_NCHITTEST` subclass, WebView2 non-client regions
  enabled before the first navigation, and a window-region hole over the
  restored top resize band and the caption buttons, all derived from one
  geometry snapshot in `namisync/interfaces/web/frame.py`. The shell header
  is the drag strip with a right reserve. Delivered in `4b86a01a`; evidence
  [EV-0056](../evidence/EV-0056/README.md). The contract lives in
  [DESKTOP_UI](DESKTOP_UI.md#window-frame) and
  [INTERFACES](INTERFACES.md#window-frame); the spike record is EV-0040 to
  EV-0044. Gate: frame unit tests, the headed frame gate, interfaces headed
  50 passed, private-desktop journeys 12 passed, interfaces ordinary 2891
  passed, `lint-imports` 13 kept, the user's hand checks (2026-12-14), an
  adversarial outcome review and a black-box checkpoint review.
  - **Opaque modes** (A7 failed; user decision, 2026-12-13). DWM draws no
    caption buttons in the hole on appearance's opaque path, which removes the
    frame extension and paints the form opaque. The extended frame therefore
    applies only while appearance presents Mica and switches live to the
    stock caption otherwise; appearance gained only a notification of its
    landed material, and its opaque evidence and writes are unchanged.
  - **Title and icon** (user decision, 2026-12-13). The extended caption
    draws no window title or icon; the page header reads "NamiSync" and the
    taskbar and Alt+Tab keep both. The development marker's place is M2-B4's.
  - **Accepted residuals.** With Mica, the window shows the stock caption for
    about 0.35 s at startup before the page extends into it (Unowned "Startup
    caption switch"; the user would rather it were gone). Mixed-DPI monitors
    were covered only by the user's hand check, since the process is
    system-DPI aware.
  - **Found, pre-existing:** activation un-maximizes the running window
    ([BUG-0361](BUGS.md#bug-0361)), activation dialogs give no next step
    ([BUG-0362](BUGS.md#bug-0362)), and close-time log errors (Unowned).
- **M2-B2 Overlay scrollbar spike** (complete, 2026-12-13; accepted the same
  day). Found what native Fluent overlay scrollbars would cost on the pinned
  pywebview and WebView2 runtime; the finding and its cost are the spike
  result in the "Native Fluent overlay scrollbars" entry of the
  [feature specification](#feature-specification), from
  [EV-0055](../evidence/EV-0055/README.md). Not adopted: adoption would be a
  separate row for the user to accept. Binding either way: no new page
  hard-codes the scrollbar width.
- **M2-B4 Title selector and page navigation** (complete, 2026-12-14;
  accepted the same day). Delivered in `bd40ee97` (one navigation owner),
  `0731fa7e` (the selector in the title strip), `afd271ce` (reviews reopen
  where they were left), `1fa294c2`, `bbb46427` and `23435883` (the
  development badge), `a10b3647` and `43e037be` (the strip keeps the title
  still and never wraps); evidence [EV-0057](../evidence/EV-0057/README.md).
  The navigation model, the selector's keyboard model and the return-view rule
  live in [DESKTOP_UI](DESKTOP_UI.md#navigation); the strip's contents in its
  [Window frame](DESKTOP_UI.md#window-frame); the instance attribute in
  [INTERFACES](INTERFACES.md#instance-kind). Gate: per-commit witnesses failing
  on their bases, adversarial reviews of each outcome, a black-box checkpoint
  review, the gates listed in EV-0057, and the user's hand checks
  (2026-12-14), apart from the badge, which the frame gate observed and the
  user has yet to see by hand.
  - **Decisions** (user, 2026-12-14). The rail bottom keeps Settings and gains
    one entrance shared by History and Data, switched by the strip's selector
    once entered, to be tried first and revisited if it does not hold up; it
    ships with its first page (M2-B6). On a task review the selector switches
    the task's function. A task review left for Settings or another task
    reopens where it was left, highlight unchanged, falling back to the
    highlight, then the top. A development instance shows a badge after the
    title: text first, then the Regular `apps` icon at the user's request after
    the hand checks. `navigation.js` owns the location and view token,
    approved as a reorganization of the ledger's open mechanism.
  - **Inherited items closed.** The navigation bump: the task-list fallback and
    a completed create renew the view token through `go()`; the fallback is an
    automatic move, so a New task started before it still opens its task. The
    Settings return: Plan reopens at its left viewport, and leaving a hidden
    review page no longer resets it. The development marker: the badge.
  - **Review fixes.** The title no longer jumps when the selector or status
    appears (user); a long status at the 1024 px minimum no longer wraps the
    strip into the resize band (checkpoint review); the `gui.ps1` shell now
    shows the badge (user hand check).
  - **Recorded behaviour.** A pane switch and a re-click of the current task are
    user moves, so a create pending at that moment does not open its task.
    After a far scroll from a reopened Plan, the first row key pages the
    highlight back into view. `executionPaneVisible` follows `shownFunction`
    and differs only in a state no product path creates.
  - **Deferred:** the selector's position and styling (user, Unowned).
    **Found, pre-existing:** a delayed create leaves a stale status
    ([BUG-0363](BUGS.md#bug-0363)); Tab past a path field's Clear button skips
    validation ([BUG-0364](BUGS.md#bug-0364)); headed sample flakes and the
    rail bulk flake (Unowned).
- **M2-B5 Table keyboard and focus** (complete, 2026-12-15; accepted
  2026-12-14). One batch on the shared table component before History adds a
  table: the ten items moved from Unowned (2026-12-13) and two same-cause
  extras. Delivered in `da882651` (a key marks a manual scroll only if the
  browser scrolls for it), `37ad7fd7` and `8e233f5c` (a fresh list marks no
  row until focus), `6ea67f06` (the focused row is the active row), `05de5e9d`
  (Space), `dd713af2` (a row menu survives an execution tick), `6b20f753` (a
  checking Recent pair keeps focus), `6d7d26ca` (stripes follow
  `visible_index`), `51dc2f3a` (a reorder keeps focus), `9fc8ea15` (a run
  starts from a retired click's receipt), `83acb133` (keyboard travel from a
  placed row keeps its reveal), `71d2b896` (headed expectations for the
  fresh-list rule), `e097560c` (a row menu stays open through a scroll that is
  not the user's) and `590d5af1` (a partly visible active row stays active);
  BUG-0380 to BUG-0389; evidence [EV-0058](../evidence/EV-0058/README.md).
  The keyboard, focus, menu and stripe rules live in
  [DESKTOP_UI](DESKTOP_UI.md); the fresh-list rule in [FEATURES](FEATURES.md).
  Gate: a probe assertion per item failing on its base, adversarial outcome
  reviews, a black-box checkpoint review in real WebView2, and the gates in
  EV-0058.
  - **Decisions** (user, 2026-12-14). A fresh list marks no row until focus or
    input; a server-held highlight still paints, and focus marks the first
    fully visible row. Plain Space on the list clicks the active row's first
    enabled checkbox; Shift+Space keeps the browser's scroll. A keyboard run
    may start from a retired click's receipt: a receipt is the base when the
    run sends replace or clear, or when the table named it (since M2-B15 B2,
    `d48ba096`: any newer receipt for the same view that is not a conflict).
    Item 10 uses
    `moveBefore` (WebView2 158) with an `insertBefore` fallback. Follow's
    scroll leaves an open row menu open; only a user scroll closes it. After
    the checkpoint review's recurrence pause, the user approved one rule (the
    active row is where the next key starts), then, when its travel design
    found more instances, landed the menu fix and F1's narrow fix and parked
    the rule as M2-B15.
  - **Recorded behaviour.** Any wheel outside an open menu closes it. The
    table owns a `data-row-control` element's tabindex (documented, not
    changed). A server no-op pull-back on an anchorless extend of a hidden row
    is inferred, not observed.
  - **Non-goals.** History's table; a bridge, DTO or Python change; restyling
    the active or highlight paint; a least-moves reorder; Shift+Space range
    selection; when Follow resumes; Inventory's full rebuild on a pointer
    click.
  - **Deferred** (user, 2026-12-14): the forced-colors backplate (M2-B14), the
    Follow mark findings, the Space reveal and the travel origin (M2-B15). **Found, pre-existing:** BUG-0390 to BUG-0392.
- **M2-B6 History page** (complete, 2026-12-19; started by the user
  2026-12-18). The desktop History page, entered from the rail's bottom
  above Settings ("History", no selector until M2-B3a adds Data), over the
  existing readers. Closed on SH-G-9 over item pages and degraded runs shown
  as what History holds; "pruned shown as what History holds" stays in
  B3c's gate, since pruned runs cannot exist before it. Delivered:
  - **O1** (`e0c11fce`). Three bridge commands serve the run list, a run's
    summary and its item pages, with in-band reader states and reasons:
    busy, damaged, needs repair (schema refusals only, since `9c4c0dfd`)
    and unavailable. The whole-run rule is shared as `history_holds`.
    Non-sync runs name their location from the run's own ledger lineage
    only, else "Location unavailable (ID n)"; since `558a843e` a run started
    from a folder path shows the volume key and path it recorded. Display
    grants no authority.
  - **O2** (`c3f3d7f7`, `3f8b24c2`, `88e0a6be`). The page, entrance and
    navigation: runs 25 to a page with Older and Newer under the activity
    filter; run detail with the summary and items 32 to a page under the
    first page's watermark; Refresh starts a new traversal; nothing polls or
    retries. Both tables scroll inside the page; the page holds one run page
    and one item page. Ended runs are worded by `endedRunStatement`'s
    no-actions form, without a note restating the title.
  - **O2b** (`794a0254`). Since and Until as whole local days, converted in
    the page; History's run reader gains an exclusive upper bound on the
    index its cursor walks. G18 replaces the interim dropdowns with a
    calendar. The CLI keeps `--since` only.
  - **O3** (`342d117a`). Open in Setup, for sync runs with both folders,
    creates a new task through New task's own attempt, types the recorded
    folders into its untouched Setup under ordinary admission, starts
    settings at the current defaults and says so. FEATURES' Restorable Task
    Setup is narrowed to match. An installed journey covers it and measures
    the page at the minimum window.
  - **Decisions** (user). SH-G-9 reworded for item pages; event pages not
    shown. No schema change, polling, reconstructed plan or historical
    settings. Paging accepted. Continuous scrolling and folder nesting of
    items are [deferred beyond B](#ride-alongs-and-later) (former B20
    outcome 2). Ledger id reuse after a restore goes to M2-B3b.
  - **Accepted limitation** (minor, user, 2026-12-19). The summary and first
    item page are separate reads. A commit between them can leave the summary
    showing three items while the pager shows four. Refresh reads both again.
    Counts can still differ while recording advances. Keep the first page's
    watermark and the existing user-driven refresh behavior.
  - **Segment S reuse** (the user's question). S19's `installTaskShell`
    serves the shell cases only: its DOM lacks `Element`, which the shared
    table needs, so the page probe uses `fake_dom.mjs`; `pageSnapshots` does
    not apply; `observedRail` is reused as is. S20's `installed_page`,
    `PageCdp`, `PageRecorder` and their helpers are reused unchanged.
    Simplification candidates: the two fake-DOM families; the page-driving
    script, step runner and click sender each journey child copies; a
    missing window-resize helper; the generic combobox living in `theme.js`.
  - **Assumptions the checkpoint review named.** The desktop's History reader
    is long-lived, holds no maintenance claim and is admitted once, so
    backup, restore and check run beside an open desktop and a later change
    of the files is seen only when a read fails. The desktop refuses to start
    on a damaged, newer or unavailable pair, so History's damaged and
    needs-repair wordings are reached only if the files change after startup.
  - **Not verified.** The uncertain and fixed-unknown create outcomes of
    Open in Setup in the real app; forced colors, zoom and dark theme on the
    page; History and ledger on different volumes. Findings left in Unowned:
    Setup's raw OS error for a missing folder, a lock worded as an access
    problem, and History's stale capacity refusal.
  - **Non-goals.** Retry, Plan again or Verify from History; notes (B11);
    pruning, export, retention; a CLI `--until`; sort or search; event
    pages; forgotten-location wording (B3a); the Data page; the "Previous
    run" link (B9); selector restyling; BUG-0372 and BUG-0320.
- **M2-B7 Integrity run status** (complete, 2026-12-18; started by the user
  the same day). The integrity page and the task rail show a run's status as
  Sync's review does. Moved out of M2-B3 (user direction, 2026-12-13).
  Delivered:
  - **O1** (`c271212f`). One progress-facts owner in `task_status.js`: the
    integrity card and the rail show rate and time remaining, and Plan reads
    the same owner.
  - **O2** (`494c6fda`). An ended run states degraded item recording or
    History recording whatever its headline. A run degraded only there is
    titled by what happened; a created baseline stays "Baseline created".
  - **O3** (`ec84f122`). A run that is no longer live keeps on its row any
    item it could not record, marked "Not recorded"; completed runs too.
  - **O4** (`75561c7d`, `f0f1a47b`). A live warning while a run's History
    recording has degraded, on the integrity card, the rail and Plan's
    review. The event stream exposes the audit pump's fact read-only. The
    desktop observer checks it after each event, and waits 1 s while it is
    unseen. Snapshot wire 7. CLI unchanged. Guarantee (user): the warning is
    advisory, latched for the session, and gone once a terminal state is
    seen; only the terminal result decides the audit status. Accepted
    limitation: a History close that fails after a successful finalization
    can show a misleading warning until the terminal state arrives.
  - **O5** (`cc1f0dc2`, `eae121a8`; reorganization after the checkpoint
    review's recurrence pause, user, 2026-12-18). The workflows layer's
    retained run is the one source of what an ended run says. Its lifetime
    is unchanged: until the next integrity run on the task, or task close.
    The adapter forwards its result and end time in the window payload, and
    one statement in `task_status.js` words it for every surface, scans
    included. A kept result is the run's dated observation, never current
    evidence. After a later scan, a row whose file is now missing or changed
    shows its current state, and Details and the card name the last run and
    its end time. The user accepted the remaining case as two truths from
    different times: another task re-verifies a fixed file, and the kept
    "Not recorded" mismatch stays beside the new size.
  - **Deferred** to M2-B3b (user, 2026-12-18): rows keeping a run's labels
    after a CLI restore. M2-C1 and C2 own the ledger-instance clause from B8.
  - **Recorded behaviour** (display only):
    - The rail line puts time remaining before rate and drops percent. With
      both axes degraded it cuts off the second warning; the tooltip keeps
      it. It shows only the current run.
    - A task error or release message outranks an ended run's warnings in
      the digest.
    - A sync execution's title says "Recording degraded", while linked
      Verify says "Item recording degraded".
    - A Details reply requested before a new run starts and answered after
      it can show the earlier run's dated finding until the next read.
    - Time remaining is weighted by bytes (BUG-0434, open).
    - Not traced, predates B7: with History locked, Pause took about 5–6 s.
  - **Gate met.** Each outcome had an assertion that fails on its base and
    an adversarial review; O5 had a fresh review with real-process runs of
    the paused cases. Interfaces department 3,247 passed, dispatcher 240,
    `lint-imports` 13 kept, the unattended headed pass 13 passed (after a
    harness fix, `512c2210`), and a black-box checkpoint review against the
    real desktop and CLI.
- **M2-B8 Queue ownership and policy** (complete, 2026-12-18; started by the
  user the same day). The queue contract, accepted by the user with three
  qualifications, lives in
  [ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership)
  and [DISPATCHER](DISPATCHER.md#holds-and-waits). FEATURES' Queue Launch
  Policy, WORKFLOWS' replay rule, COMMANDLINE and INTERFACES were reconciled
  to it. Documentation only: no path at `e0080200` starts a held entry,
  submits outside a user admission, or lets one commitment yield two runs.
  `Dispatcher.submit` has one production caller, a committed desktop plan
  answers every later start with its existing session, and only Resume and
  Resume all release a hold. B9, B10 and B3b need no queue change from B8.
  M2-C4 builds the owner lock and the cross-process waiting message, and
  M2-C1 and M2-C2 build the ledger-instance clause (user, 2026-12-18).
  - **Interpretations** (orchestrator, recorded for the user). The user's
    "attempt" is an execution run, identified by its run id, since the
    dispatcher already uses "attempt" for a worker generation. A CLI commit
    token is not a commitment: it stays reusable as COMMANDLINE documents,
    and each match plans afresh and mints a new commitment and run. Waits on
    one physical disk's scheduling key count as waits on what this process
    holds. Display wording for the waits stays with their builders.
  - **Gate met.** A search across `docs/` for the superseded wording (queue
    release, replay, queued sessions returning to pending, queue control)
    found none outside `obsolete/`, plus link and diff checks. No product
    tests, since nothing executable changed.
- **M2-B3 Data page** (complete, 2026-12-23; split into B3a to B3c by user
  direction, 2026-12-13). Reconciled FEATURES' Location Forgetting. Depends on A3 and
  A4.
- **M2-B21 Staged migration and ledger indexes** (complete, 2026-12-19;
  proposed 2026-12-18 by user direction, before B3a). The migration
  machinery and the first ledger schema step B3a's forget and purge need at
  the 150,000-row ceiling, delivered on their own before the Data page. Why
  first (user, 2026-12-18): a foreign-keys-off delete with a full check
  afterwards proves only link validity, and deferring the indexes would
  leave a path to build, test and later remove. Closed the Segment A
  consolidation's staged-design and stamp-condition items. Delivered:
  - **O0** (`97f6bc57`). A saved v5 pair the product wrote at `eb422342`,
    with provenance, in `tests/assets/v5_pair/`; ledger v5 and History v9
    are frozen by pinned digests.
  - **O1** (`53e45ede`). Steps transform and callers own policy (user):
    a step runs inside its caller's transaction with its own
    post-conditions, and a thin runner applies them from the source version
    to current. Callers own claims, backups, temporaries, instance, lineage,
    verification, publication and recovery, so one transform serves startup
    and restore's private image. Only the frozen 0.1.0 import mints an
    instance id; History is stamped only from a v4 source.
  - **O2** (`94a55751`). Ledger v6: an in-place step adds
    `mapping_correspondence(source_inventory_id)` and `(target_inventory_id)`
    indexes, keeping instance, lineage, row counts and `sqlite_sequence`.
    Startup migration runs every step in one transaction, verified once,
    and keeps one never-rotated backup of each database that migrates, of
    its original version only; from v5 on it is in the maintenance format
    with its `backup-cut` and a migration file name. A backup copied into
    place is refused before any backup. The v5 statements derive from the
    current ones minus the step's, guarded by the v5 pin.
  - **O3** (`738efc96`). Restore takes a current backup, and a v5-or-later
    maintenance or migration backup migrated inside the private image
    (identity established before any change, fresh instance, lineage kept,
    source and image verified apart); 0.1.0, unstamped, newer and damaged
    files refuse with true wording. `pair-older` also covers an older ledger
    beside a current History.
  - **O2b** (`8e829a16`, `612ea630`). The window opens before any database
    work, which runs on a worker; the readiness gate holds page commands.
    The startup notice shows for all database work, however brief, with the
    actual phases and an indeterminate bar (the copy is about 5% of an
    upgrade and the checks report no total). A close during the work says
    when NamiSync closes; a second launch waits two seconds, takes over if
    the holder released, else says another NamiSync is starting or closing
    (partly answers BUG-0362). Refusals keep the existing dialog.
  - **O2c** (`c47de57c`). A ready start adopts both owners and validates the
    pair live instead of a second cold classification, so the first
    commands no longer read cold.
  - **O4** (`d67a8996`). The cascade delete's query plan names both indexes
    and its VM step count at 150,000 rows by 150,000 pairs stays under a
    linear bound (DEFENSE §7), on a ledger stepped to v6; v6 is pinned; a v5
    reader's "newer, unchanged" answer is pinned. Durations in EV-0065.
  - **Checkpoint review fixes** (`aa40affc`, `e75a4d13`). A relaunch during
    a close no longer resurrects the closing window; the notice no longer
    blanks its status line; a damaged older database refuses as
    `database-damaged` with `check`'s direction (no restore step for 0.1.0);
    the update's backup copy also gets a foreign-key check, so dangling
    references refuse before publishing a backup (user); `check` lists
    abandoned temporaries to delete and the migration backups as
    information only, from their names.
  - **Measured** (warm, NVMe; PERFORMANCE §Startup ledger migration and
    §Ledger cascade delete). Startup upgrade 11.5 s at 423 MiB and 40.3 s
    at 1.41 GiB, about 60% integrity and foreign-key checks, 1% the step.
    Real launches: window at 1.15 s, notice at about 1.6 s, ready 2.7 to
    9.7 s by size and leftover sidecars, upgrades 12.9 s and 41.3 s.
    Forget of a 150,000-row location: about 1 s.
  - **Recorded limitations** (user, 2026-12-19, unless marked). One
    permanent backup per killed or failed upgrade start (removal to B3c);
    a refusal may leave empty claim files and an empty `-wal`, so the
    guarantee covers database contents; 0.1.0's reset advice for an
    upgraded pair stays with M2-R1; `recent`'s direction during an upgrade
    (Unowned). Orchestrator, display only: a refusal whose page never loads
    leaves a blank window that vetoes closing; the heading says "Updating"
    during the final check; a relaunch just after a close waits the full two
    seconds; a full disk after the backup is published gets no space advice;
    a restore beside an `ok` History pays one cold ledger read.
  - **Gate met.** Typed row equality, instance, lineage and
    `sqlite_sequence` kept against the saved pairs; real-process kills in
    the chain and in restore's image step leave a whole old or whole new
    database; refusals leave database contents unchanged; stepped v6 equals
    fresh; the structural scale witness. Each outcome had a witness failing
    on its base and an independent review; a fresh black-box checkpoint
    review drove about 70 cells and seven real kills with no loss,
    corruption, false success or partial database. Ordinary suite and
    `lint-imports` 13 kept.
  - **Not verified.** Cold-cache and spinning-disk timings;
    a real kill leaving a `.create-` temporary; second-launch foregrounding
    on the input desktop.
  - **Non-goals.** Migration-backup removal and `quick_check` for the
    backup (B3c); History steps; B3a's own schema needs; ledger id reuse
    after restore (B3b); a size limit on migration; downgrade recovery
    (Unowned, after B3).
- **M2-B3a Data page and locations** (complete, 2026-12-20). The desktop Data
  page, and purge and forget on the page and the command line, recorded in
  History. Depends on B4, B6 and B21. Closed on counted confirmations that
  authorize a reviewed population, and History showing forgotten locations as
  forgotten. Delivered:
  - **O1** (`fbc6438b`). History reads runs of kinds `purge` and `forget`. No
    schema change: v9 accepts finished runs without items.
  - **O2** (`962252d0`). The location read model, counts by Inventory state
    per location, and `namisync locations`.
  - **O3** (`a2bb476f`). `namisync forget`: one ledger transaction that clears
    the location's run references and deletes its pairings, inventory rows and
    the location ([DATABASE](DATABASE.md#forget)).
  - **O4** (`a7cb913c`). `namisync purge`: the same path for the location's
    acknowledged-missing rows and their correspondence
    ([DATABASE](DATABASE.md#purge)).
  - **O5** (`398e388d`). The page ([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)),
    behind "History and Data" on the rail: locations 32 to a page, counts per
    location, one confirmation each for purge and forget, leftover temporaries
    and update backups.
  - **O6** (`25704ff4`, `f4aedf4f`). Documentation, and forget with a cold
    file cache ([PERFORMANCE](PERFORMANCE.md)): 4.4 to 5.5 s at 150,000 rows
    on NVMe, about as warm.
  - **O7** (`fe0a3703`). The checkpoint review's correction, below.
  - **Decisions** (user, 2026-12-18 to 2026-12-20).
    - A confirmation authorizes the reviewed population, not a count. Its
      token digests the ledger instance, the location and the records to go;
      any change refuses with nothing deleted.
    - Purge and forget take the ledger's claim exclusively, in one
      transaction, with no row ceiling, and refuse while any run is queued,
      running or paused in any process. Within a window they also name the
      tasks using the location.
    - Another process's reviewed plans, Setup and Inventory views are not
      seen; accepted until M2-C4's owner lock. Plans reviewed before a forget
      or purge did exactly what they showed, from another process too.
    - Recording in History is advisory. A History that is missing, damaged,
      unreadable or read-only warns inside the one confirmation and the result
      says it was not recorded. On the command line this is knowingly more
      lenient than starting a sync.
    - Purging gives up rename evidence, knowingly: a later sync may copy where
      it would have moved, or move where two records had made it copy. The
      review says the first; purge does not judge moves (Unowned, "Move-aware
      inventory").
    - Forget removes the location's pairings for good; run rows keep their
      other side. "Stale" means Inventory's states, with no age rule.
    - Leftovers are listed whenever the page opens, under shared claims: every
      writer of a temporary holds its database's claim exclusively for the
      file's whole life.
  - **Checkpoint review** (2026-12-19, at `398e388d`). No data loss, no delete
    beyond the review and no partial delete. Its eight findings had two causes
    (the mechanism ledger's last two lines): a past run worded from the
    ledger's present state, and advisory History treated as required
    ([BUG-0436](BUGS.md#bug-0436), [BUG-0437](BUGS.md#bug-0437)). O7 corrected
    both. Its fresh review found one more line of the second cause and an
    interrupted commit recorded as a failure
    ([BUG-0438](BUGS.md#bug-0438)); the user approved both fixes, and a
    confirmation of them closed the row.
  - **Known limits.** A ledger an earlier version wrote is updated only with
    its History, so beside a missing or damaged one purge and forget refuse. An
    unfinished purge's outcome cannot be known. The forgotten-location lookup
    scans History's runs; with 100,000 runs `history` took about 0.5 s. Ids
    are unique within a ledger instance only while the ledger is replaced
    through `restore`: a ledger file copied back by hand can reuse one, and
    History may then name the wrong place (display only).
  - **Reuse** (the user's question about Segment S). Reused as is: the fake
    DOM probe setup, `installed_page`, `PageCdp`, `PageRecorder`, the
    title-strip selector and the confirmation dialog. Now shared with History:
    `page_parts.js` and the journeys' step driver. Not reused:
    `installTaskShell` (its DOM lacks `Element`, as B6 found) and rail
    observation (the page is not a rail task). The presets, execution review,
    inventory and bulk-rail journeys still copy their recorder and step loop.
  - **Not verified.** Hard-disk timing; a purge or forget of 150,000 rows
    through the desktop, and closing the window during one; a full disk; a
    write-protected volume; two desktop windows.
  - **Non-goals.** Check, backup and restore in the desktop and their History
    record (B3b); pruning and archive-and-reset (B3c); per-record browsing;
    removing leftovers or backups from the page.
- **M2-B3b Maintenance in the desktop** (complete, 2026-12-20). Check, backup
  and restore of both databases from the desktop's Data page. Depends on B3a
  and B23. Delivered:
  - **O1** (`7cfd797b`). The bridge names a plan refused because its ledger
    was replaced.
  - **O2** (`b154ece8`). The leftover lister also returns each database's
    maintenance backups.
  - **O3** (`4f616f06`). Maintenance runs in-process and in place, under both
    exclusive claims, with the connection owners kept and the pair lock off
    for the run ([DATABASE](DATABASE.md#data-protection)). A ledger restore
    refuses while this window holds anything read from the ledger, and names
    the tasks.
  - **O4** (`23766d43`). A confirmed restore is its own History run.
  - **O5** (`a32ecc7d`). The page's databases
    ([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)), with one confirmation, for
    restore only. A folder chosen from Recents carries the instance of the
    ledger it was read from, and admission refuses it in any other. Text was
    cut on the user's review: details sit in a closed disclosure.
  - **O6** (`e99cd993`). Closing the window waits for maintenance and says so.
  - **O7** (`ef494f6e`). Durations ([PERFORMANCE](PERFORMANCE.md)): a ledger
    restore took 22 s at 399 MiB and 76 s at 1.33 GiB.
  - **Decisions** (user, 2026-12-20).
    1. M2-B22 takes the actions by row id, the integrity labels and the
       remembered locations after a restore by another process.
    2. The desktop restores only a database that checks `ok`. For any other
       it directs to closing NamiSync and restoring from the command line. A
       restore at startup is Unowned.
    3. A ledger restore also refuses for open Inventory views and integrity
       results. Blanket blocking is the final rule here: a restore is rare
       enough that closing tabs first is tolerable. M2-B22 looks into
       narrowing it.
    4. The `verify --location-id` and `verify --run` gap is Set Aside.
    5. History records restores only, after the swap is confirmed, from the
       desktop and the command line. Check and backup are not recorded.
    6. A restore that fails or cannot be confirmed while the window closes is
       told only to the log (`shutdown.maintenance_ended`).
    7. The databases get a page of their own after this row, not in it.
  - **Checkpoint review** (2026-12-20, at `c65011f0`). No blocking defect.
    142 kills of the command line and the service and 6 of the real window,
    closes during every kind of maintenance, two processes at once, and a long
    session of restores: the database was always whole, the replaced one was
    kept when it was replaced, and no success was reported that had not
    happened. Of its three findings, [BUG-0444](BUGS.md#bug-0444) and
    [BUG-0445](BUGS.md#bug-0445) are fixed and [BUG-0446](BUGS.md#bug-0446) is
    open.
  - **Verified.** Ordinary suite at `a32ecc7d`: 10083 passed, 6 skipped;
    `lint-imports` 13 kept; the Data page journey in a real window.
  - **Not verified.** The interactive `-m headed` set, held until after the
    user's page changes; a full disk, a network share, power loss, a real
    packaged build, a screen reader, and a paused task or a queued pair in a
    real window against a restore.
- **M2-B23 One owner for database guidance** (complete, 2026-12-20; accepted
  2026-12-20). Closes the mechanism ledger line of B3b's pause. Layers that
  could not know the interface, the selected databases or what is open wrote
  the instruction, and each interface printed it: from a `--data-dir` window,
  the startup dialog's restore command replaced the healthy default ledger.
  Delivered:
  - **A locked History** (`a9a5779c`). Forget, purge and restore say that other
    work is changing it, instead of sending the user to `namisync check`.
  - **The rule** (`75e09fe0`). Nothing below `interfaces`, and no page script,
    names a `namisync` command or tells the user to start NamiSync; a guard
    scans for it. Those layers state the condition with typed facts, and
    `interfaces/database_guidance.py` words the step once for each interface
    ([INTERFACES](INTERFACES.md) owns it). The command line's output is
    unchanged but for the locked History.
  - **One command at startup.** The desktop shows `check` on its own pair, by
    the program's full path where it has one. The first build offered the
    newest backup and was withdrawn after its review: that backup can be
    broken, or the copy of what the user just restored away from. Two
    databases beyond use, or one whose peer is missing, also get
    `restore --help`.
  - **Verified.** Two fresh reviews: about 115 states followed word by word in
    PowerShell beside a healthy default pair, which never changed, and about
    6,100 command-line comparisons with the base. Ordinary suite 9946 passed,
    6 skipped; `lint-imports` 13 kept.
  - **Not verified.** A real packaged build; Ctrl+C on the real dialog.
  - **Left open** (pre-existing, in [BUGS](BUGS.md)): BUG-0441, the same
    conditions worded as access problems on the command line. BUG-0442 and
    BUG-0443 were fixed in M2-B3c.
- **M2-B3c History pruning and archive-and-reset** (complete,
  2026-12-23). Depends on B3a and B6. Accepted by the user, 2026-12-20. Delivered:
  - **O1** (`ece84e83`). [Pruning](HISTORY.md#pruning) in the History
    database. v10 adds a mark per run and stage and counts of what each stage
    removed. A pruned run's outcome and counts read as before.
  - **O2** (`0b38d0f3`). `namisync reset ledger|history` archives a healthy
    database, or sets an unusable one aside whole, and starts an empty one.
    Restore and reset move the main first, and `check` prints commands that
    copy an interrupted set back. Fixed [BUG-0442](BUGS.md#bug-0442),
    [BUG-0443](BUGS.md#bug-0443) and [BUG-0445](BUGS.md#bug-0445).
  - **O3** (`377ca1ff`). `namisync prune-history`, both dates as settings
    (`settings.json` v3), a `prune` run in History, and `verify --run`'s
    refusal after stage two.
  - **O4** (`526a5c4d`). Both dates and Prune on the Database page, archives
    listed there for restore but not deletion, and pruned runs on the History page.
  - **Decisions** (user, 2026-12-20).
    1. Pruning is staged by a run's age: every file detail is kept for 30
       days, then only those that are not a no-op, for 12 months, then none.
       Both dates can be chosen. The first stage keeps copies, updates,
       deletions, failures, unsupported files, mismatches, disappearances and
       reappearances. Everything else becomes a count.
    2. Archive-and-reset, for either database, is on the command line only.
    3. Manual pruning comes first. The two dates are a setting.
    4. Automatic pruning joins this row after it, not instead of it (O6).
  - **Defaults taken** (orchestrator, 2026-12-22). A run's age counts from its
    recorded end in whole local days. 30 and 365 days, 1 to 18,250, the
    second never shorter than the first. No backup is made first, and the
    confirmation says so. Moves, case changes, degraded recordings and
    unknown kinds are kept at stage one. A scan records no file details in
    History, so its disappearances and reappearances are only in the ledger.
  - **O6 Automatic pruning** (`d873935a`; accepted by the user, 2026-12-22).
    Measured on a scratch History: 188,800 details in 3.1 s in 22 batches,
    the longest 0.7 s. A weekly sync of 100,000 files therefore adds a second
    or two of pruning a week, so there is no fixed time limit.
    - *When.* Desktop only. After the window is ready, and again after a task
      settles, at most one completed pass a local day per window. It works
      batch by batch in the service's idle interval. A task start waits for
      the current batch, and pruning stops once a start is waiting.
    - *Consent.* Off by default. Turning it on runs the ordinary counted
      prune, and it is on only once that prune completes. Shortening either
      period, on any surface, turns it off, so a shorter period is always
      confirmed. No further question is asked.
    - *Restore.* A completed or unconfirmed History restore, on either
      surface, turns it off and says so. Otherwise the next pass would
      remove what the restore brought back (orchestrator, 2026-12-22).
    - *Effects.* The same stages, validation and claims as a manual prune. No
      compaction, since new runs reuse the space, and no History run (user).
      The Database page shows when History was last pruned, read from the marks.
    - *Declined* (user). No guard against a wrong clock. Moving across time
      zones costs about a day of detail at most, and a changed system time is
      the user's own.
    - *Limits.* A command in another process can be refused while one batch
      holds History, as with a manual prune. One run too large for the
      five-second wait refuses a start once, retryably. A kill in the few
      milliseconds between a restore's publication and the settings write
      leaves the switch on. The backup it came from remains.
    - *Gate.* A real task start during a pass, two processes, real kills
      between and inside batches, each consent rule at its owner, and the
      installed Data journey.
  - **After closure.** A review of B3 as a whole, requested by the user, found
    [BUG-0459](BUGS.md#bug-0459): a restore that undoes pruning renumbers a
    run's items under an open read. Fixed at the History reader. The review
    also proposed holding a History claim while `verify --run` reads its
    scope. It is not built: the reader's check already refuses that read.
  - **Open for the user.** Update backups still have no removal (from M2-B21).
    The design consult advises against a control: whether one is safe to
    delete takes a full check, and even then a 0.1.0 backup may hold the only
    copy of rows the update removed.
  - **Checkpoint review** (2026-12-22, at `526a5c4d`). No blocking finding.
    About 80 kills, two and more processes at once, a 200 MB History, 240
    random runs through both stages and every printed command run as shown:
    no loss, no false success, no changed outcome or count. Two findings of
    this row were corrected: a reader elsewhere made a finished compaction
    read as failed, and an unusable temporary folder stopped a large prune
    partway. Two older ones are open: [BUG-0456](BUGS.md#bug-0456) and
    [BUG-0457](BUGS.md#bug-0457).
  - **Recovery messages** (`a24f3d5b`). [BUG-0454](BUGS.md#bug-0454),
    [BUG-0455](BUGS.md#bug-0455) and BUG-0456 share one mechanism
    (the ledger's last line). The user accepted fixing the three together,
    2026-12-22. A missing or unreadable database is never shown as empty
    or as an access problem, and a kept original is named wherever the
    user meets it. Not included: automatic recovery, looser admission and
    BUG-0457. *Declined* (user, 2026-12-23): refusing to create a database
    beside a kept original; [BUG-0456](BUGS.md#bug-0456) has the reason.
  - **Not verified.** Daylight-saving zones, a clock moved back, a full disk,
    a network share, power loss, a packaged build, a screen reader.
  - **Non-goals.** Pruning by run, activity or folder, History export, and
    any change to the append-only triggers.
- **M2-B22 Ledger references across a restore** (complete, 2026-12-23; accepted 2026-12-23; split from M2-B3b by
  user decision, 2026-12-20). An action that uses a ledger id read before
  another process restored the ledger refuses instead of reaching another
  file or folder. A restore reuses location and row ids, because the
  restored file brings back its own `sqlite_sequence`.
  - **Rules kept.** Bind when reading: for a fresh binding read the
    [ledger instance](DATABASE.md#ledger-instance-and-ids) before the ids,
    and against a known instance compare after reading. Validate when
    consuming: in the snapshot that resolves the id, or under the
    recorder's claim through the write. Never give a fresh read's stamp to
    earlier selections, pending requests or results.
  - **Consequence** (user, 2026-12-20). Below executing an invalid plan,
    since Inventory does not act on files, but still meaningful:
    acknowledging another folder's missing records, or attaching a
    successful integrity result to another file, makes the evidence
    untrustworthy.
  - **Shipped.** `2876cee4`: Recents, Setup and Inventory or integrity
    starts keep the instance through the final folder lookup and the claim
    (BUG-0460). `b7eedece`: an Inventory view's reads, acknowledge and
    restore of missing rows, and retained integrity results are bound to
    the view's instance (BUG-0461). `dd57b77f`, added by user decision,
    2026-12-23: `namisync verify --run` and `missing acknowledge` or
    `restore` on the command line (BUG-0464, BUG-0466, BUG-0472).
  - **Not built** (outcome 4, reported as a cost). Letting finished
    Inventory tasks stay open during a desktop ledger restore is small and
    needs no cross-task protocol if they are left out of the restore's
    blocker list; forget and purge must keep blocking. It needs a new
    notification only if open pages must say "replaced" at once. Inferred
    from code, not prototyped. Close-first stays.
  - **Verified.** Outcome reviews with a real child-process restore that
    reuses both location and row ids, and a black-box checkpoint review at
    `b7eedece`: a randomized probe of desktop work beside a looping restore
    reported about 1,800 violations a run before the row and none after,
    over 122 landed restores. Not reached: the rendered page, two desktop
    processes at once, and ledger and History restored in one sequence.
  - **Open in BUGS, older than the row.** BUG-0462 and BUG-0463, BUG-0465,
    BUG-0467 to BUG-0469. A location id the user copied from an earlier
    listing acts on whichever folder holds it now.
  - **Non-goals.** Schema or primary key changes, polling, automatic scans
    and redesigning task persistence.
- **M2-B9 Same-task retry and Edit setup** (complete, 2026-12-24; accepted 2026-12-23). Split into B9a to
  B9d on 2026-12-23. Depends on A5 and B6. Reconcile Plan Again in
  [FEATURES](FEATURES.md) with the [feature specification](#feature-specification).
  Reuse the admission, settlement and review owners from S3–S5. The server
  decides when replacement is allowed, what would be lost and whether the
  old task stays. B10 uses the same decisions. Review each part separately,
  then exercise replacement through a lost reply, Close and reconstruction.
  - **Recheck** (against `a9af14ae`, 2026-12-23) and **decisions** (user,
    2026-12-23). Order: B10a beside B9a, then B9b, B9c, B9d, B10b, B10c,
    B10d.
    - The host decides replacement and close eligibility from its own
      facts. An unknown outcome is known only to the page, which may
      withhold an action and never grant one. B9b, B10b and B10d share
      this rule.
    - Host task order is the rail order. A replacement is inserted beside
      its predecessor.
    - 127+1 is the full-rail rule. It is a threshold on the one slot
      count, with no reservation counter. When both tasks stay, the
      replacement keeps the last slot until a Close, and the refusal says
      so.
    - A paused run is not replaced in M2: its task says to stop the run
      first. The predecessor wait, typed hold reason and cancel deadline
      are [deferred](#ride-alongs-and-later).
    - Verification retry stays a new session in the same task.
  - **Checkpoint review** (2026-12-24, black-box, at `6c2a74b3`). Nothing
    on the always-stop list. Twelve traced fuzz runs through the bridge
    started no command twice, with History rows equal to the sessions
    submitted and slots equal to listed tasks. Sixteen real-window
    journeys, including a triple click on Create plan, a ledger restored
    by another process while the confirmation was open, late and lost
    replies, and the rail at 127 and 128. Corrected in `57fae2d6`: the
    page of a replaced task that could not be closed directs to Close; a
    full rail tells an ordinary start to close two finished tasks; a
    replacement refusal that names Edit setup replaces the older advice.
  - **Accepted as built.** A task kept for a degraded audit can be
    replaced again once its replacement is closed or replaced; the newest
    task then no longer says why the old one is listed. An exact replay
    of a `replace_task` whose child has closed, when the old task was
    kept, starts another replacement; the page never resends
    ([INTERFACES](INTERFACES.md)).
  - **Filed.** [BUG-0477](BUGS.md#bug-0477) and
    [BUG-0478](BUGS.md#bug-0478), older `internal_error` answers not
    reachable from the page.
  - **Not reached.** An execution completed with a mismatch or incomplete
    verification, a canceled or failed Rebaseline, a real crash during a
    replacement, presets inside a draft and keyboard-only use.
- **M2-B9a Admitted bindings and Edit setup** (complete, 2026-12-23; accepted 2026-12-23).
  A task keeps its admitted folders and opens its Setup as a draft (`41a30096`).
  - **Shipped.** One host record a task, held by `TaskLifecycle`: volume
    identity and root-relative path per folder, and the options, with no
    ledger id, drive letter or absolute path. It is kept from the first
    start, also when a scan or planning was canceled before any plan. The
    draft, Plan again and readiness read it; a plan adds only the mount it
    was reviewed at, as a search hint. Read-only command `edit_setup`
    resolves the folders afresh through the preset owner. The host offers
    it once the task's latest session has ended; that offer is not
    replacement eligibility.
  - **Left for B9b.** The draft has no start. Its note, and B10a's
    "Create a new task…" texts, are replaced when submission lands.
  - **Folder-mounted volumes** (BUG-0474; user, 2026-12-23: kept as is).
    A volume mounted only in a folder reads as not mounted in the draft,
    as for presets, while Plan again finds it through the plan's hint.
    The record stays identity and path only.
  - **Verified.** A reassigned letter, an offline volume, another volume
    at the old letter, an ambiguous identity, a missing folder and a
    volume swapped during admission, with identity simulated at the
    resolver. Opening the draft wrote nothing and took no claim. In a
    real window, after a canceled plan scan and after a completed plan
    with a selection, Back left the task as it was. Not reached: a
    physically reassigned or cloned volume, an Inventory draft and an
    explicit commitment in the window.
- **M2-B9b Retry and ordinary replacement** (complete, 2026-12-23; accepted 2026-12-23).
  Retry or a started Edit setup draft replaces a finished task in place
  (`daceaec8`, `70ac8e83`, `293deb52`, `4624da02`).
  - **Shipped.** One command, `replace_task`, serves Retry (folders
    re-admitted from the kept record) and a submitted draft through the
    existing start path. The new task is inserted directly after the old
    one, which then closes through the ordinary close path. The old plan
    and selection are retired as the last act of admission. Routing reads
    retained results only: an unrun task, or one whose runs have sound
    audits, closes; any run of the task with a degraded audit keeps it,
    and the new task says why. The new task holds the one predecessor
    record, and its page shows Previous run, opening that run in History
    by token; History's Back then returns to the task. A late control for
    a closed task reads as already finished.
  - **Full rail.** An ordinary start is refused at 127 occupied slots and
    a replacement at 128, on the one slot count.
  - **Decisions** (user, 2026-12-23).
    - Retry follows an attempt that ended abnormally, including a user
      cancel, because a repeat can change it. A mismatch or an incomplete
      verification is a finding of a run that ended normally and gets no
      Retry; Verify is rerun on the page. Edit setup's start shows on
      every eligible task. A plan refused for its size still shows Retry
      beside text that names Edit setup.
    - A replacement asks for confirmation only when the plan is
      uncommitted and its selection was changed.
    - A task that never ran passes its predecessor's link on. A Sync
      task's link stays on its execution when a later Verify also ran.
    - On an Inventory task Retry shows only for a first scan that
      recorded nothing; checks and a Refresh over earlier rows keep the
      task (see B9c).
    - BUG-0474 is kept as is: Retry refuses for a folder-mounted volume
      without calling it disconnected.
    - History's Back is one contextual button: Back to task when the run
      was opened from a task that is still listed, Back to runs otherwise.
  - **Verified.** Faults at six steps of a first start left the rail and
    the lifecycle with the same tasks. Thirty races of a release against
    a replacement ended with the right link and reason. A lost reply is
    recovered through Check outcome with no resend. In a real window: a
    draft start and a Retry in the same rail position, the confirmation
    and a refused start that left the review and selection intact,
    Previous run and Back to task by keyboard, and the origin task
    closing while its run was open.
  - **Not reached in a real window.** A lost reply, a kept old task, the
    127 and 128 limits, Retry on an Inventory task, a missing run and a
    folder-mounted volume. Threaded stress at exactly 126–128 was not
    run. B10d exercises the full rail.
  - **Left.** Focus falls to the page body after a successful
    replacement, as after any start. In the draft, Create is disabled
    without a reason during the short wait for the old session's release.
    Queued pairs of an Integrity task that is not replaced count toward
    the 48 until it closes. If the app shuts down just after the old plan
    is retired, the old task stays without its plan
    ([INTERFACES](INTERFACES.md)).
- **M2-B9c Verification retry** (complete, 2026-12-23; accepted 2026-12-23). A check
  is run again with the task's own Verify, Verify copied, Baseline or
  Rebaseline: a new integrity session in the same task that replaces no
  task (user, 2026-12-23), so B9b's routing does not apply. The scope is
  resolved afresh, with no progress or candidates carried forward.
  - **Recheck** (against `293deb52`, 2026-12-23). The page's own actions
    already do this once a scan is recorded: copied-file and selected
    scopes, changed eligibility and partial runs are covered by existing
    host tests, and each run keeps its own History entry. Three gaps
    remain.
    - On an Inventory task, a check that ends before its scan is recorded
      leaves the view refused for ever, with Verify and Baseline off and
      a Reload view that never succeeds. The owner is the service's
      retained inventory details.
    - A failed Refresh over earlier rows has the same dead end (user,
      2026-12-23: included). It presents like a canceled Refresh.
    - After a canceled or incomplete automatic Verify, the Integrity page
      does not name Verify copied.
  - **Decisions** (user, 2026-12-23). There is no action for verifying
    only the remaining files; a rerun covers its whole scope. Retry stays
    as B9b built it after the copies finished and only the automatic
    Verify was canceled: the user verifies the copied files, or selected
    ones, on the page.
  - **Shipped** (`4339ebd9`). All three gaps. The service re-files the
    earlier scan's details under the check's request, still named by its
    own scan request, for integrity sessions only. The rows shown are the
    ledger's current ones, as on a Sync task. The page names Verify
    copied after an unfinished automatic Verify.
  - **Verified.** Three modes by four endings on both task kinds: the
    earlier scan shown as previous, the selection kept, the rerun
    completed. A child-process restore landing at each instant around the
    reopened view was refused for every action, with no scan and no
    change to the restored ledger, over 144 randomly timed runs. A
    canceled automatic Verify followed by Verify copied left the
    execution result unchanged. In a real window on an Inventory task: a
    Verify canceled in its scan, one whose scan failed, one refused for a
    missing folder, and a failed Refresh, each followed by a rerun.
  - **Not reached in a real window.** A cancel in the queue, Baseline and
    Rebaseline endings, the automatic Verify states and a physically
    removed drive.
  - **Left.** A refused check shows the host's raw error
    ([BUG-0475](BUGS.md#bug-0475)). Four conditions on Verify copied have
    no page test; the host refuses those starts itself. "Only the selected
    scope was rescanned." can follow a check that scanned nothing.
- **M2-B9d Replace held and queued work** (complete, 2026-12-24; accepted 2026-12-24).
  A held or queued commitment is replaced in two steps, and the page says
  so (`6c2a74b3`).
  - **Decision** (user, 2026-12-24). Closed on the two-step path: Cancel
    execution records the commitment in History as canceled and never run,
    and Retry or Edit setup then replaces the task as B9b does. The
    one-step form is a [target behaviour](#ride-alongs-and-later) with no
    owner. A paused run, including one queued to resume, offers no Retry
    or Edit setup.
  - **Shipped.** No host, dispatcher or bridge change. The Sync page says
    "To change its setup, select Cancel execution first." on a queued,
    held or paused execution while that control is usable, and not beside
    an accepted cancel. An execution that ended before it started names
    Retry and Edit setup, and still points to Details when an error is
    recorded. Host tests pin the path.
  - **Verified.** On a real host: the cancel settles at once and leaves
    one finalized History row; a replacement is refused before release and
    works after it; one refused afterwards leaves the old task unchanged,
    its plan readable and its commitment spent; a paused run refuses. In
    160 raced rounds of Cancel against the queue's start, Resume, Resume
    all and Close, no replacement was accepted before the old session had
    ended. The rule that enables Cancel is unchanged over 1,766 rendered
    states, and an armed Cancel survives only changes that keep the same
    session and state. In a real window: the sentence while queued and
    while held, a two-click Cancel, then Edit setup and Create plan in the
    same rail position.
  - **Not reached in a real window.** A paused run, one queued to resume,
    a refused execution and Retry pressed after the cancel.
  - **Inherited.** A5's refused resume was moved to M2-C2 on 2026-12-13.
    Traced 2026-12-24: the run ends failed and stays listed, History and
    the ledger are correct, and Retry copies only the remaining files. A
    file copied before the pause is not verified by the new run's
    automatic Verify. The raw refusal text is
    [BUG-0476](BUGS.md#bug-0476).
- **M2-B10 Rail actions** (complete, 2026-12-24; accepted 2026-12-23). Split into B10a to B10d on
  2026-12-23. Also depends on A5 and B8. Review each part separately, then
  exercise the actions together on a full rail with B9 replacements.
  - **Checkpoint review** (`bd0574bb`, with later cases at `dc33b9a0`).
    Nothing blocked closure. The full-rail journey is a headed test
    (`86c2daa8`). Not covered: another process restoring the ledger
    during a bulk close, and high-contrast colours.
- **M2-B10a Stop checking, scanning and planning** (complete, 2026-12-23; accepted 2026-12-23).
  A task offers Cancel during its folder check, its scans and planning
  without closing it (`2befcd5c`).
  - **Shipped.** Cancellation checks in the planner, adoption and
    fingerprint loops and in the plan workflow up to the save, none after
    it. A canceled plan session saves and publishes no plan and releases
    custody once. Bridge command `cancel_task_session`; a late stop leaves
    a finished outcome unchanged. Canceling the folder check abandons the
    start before dispatch.
  - **Decision** (user, 2026-12-23, after a recurrence pause on three
    instances of a stop held before its session was known). The page
    holds no stop without a session: Cancel is not offered between
    dispatch and the session being known, with no deferred cancel,
    timeout, retry or recovery protocol. Cancel feedback states only what
    has happened: requested after a cancel was sent, canceled from the
    terminal outcome. The rule also covers the closing text and a run's
    time line.
  - **Verified.** Eighty real plan sessions stopped at random instants: a
    plan was kept exactly when its session completed, and no custody was
    left. Plans are identical without a cancel. Page states compared with
    base over 220 start outcomes, and Check outcome over 444 combinations
    of start, cancel and session state. Real-window cancels during a plan
    scan, planning, a first scan and a Refresh.
  - **Observed, not accepted as a bound** ([PERFORMANCE](PERFORMANCE.md)).
    Cancel to custody release during planning: 61 ms median, 1.76 s at
    most at 100k files; the longest stretch without a check reached 2.7 s
    in the preflight judgment for 90k removals.
  - **Left.** Closing in the few milliseconds
    between a session ending and its record landing can still read
    "Canceling and closing…". The check of the actions together on a full
    rail waits for B10d.
- **M2-B10b Rail groups, filtering and guidance** (complete, 2026-12-24; accepted 2026-12-24).
  One page function derives one group per task from the status its card
  already shows. The rail filters by group, keeps the current task
  visible, counts hidden tasks and resets the filter on any new task.
  Verify that filtering never removes a task or loses a replacement, and
  a reviewed plan awaiting execution is never finished.
  - **Recheck** (against `362ada38`, 2026-12-24). Page-only. The rail has
    no grouping today; one classifier gives each card its status. Bulk
    controls keep receiving every task whatever the filter.
  - **Decisions** (user, 2026-12-24).
    - Five groups: Needs attention, Ready for review, Active, Finished,
      Not started. Blank and draft tasks are Not started (user,
      2026-12-23).
    - The group follows the card's colour. Finished is a green card or
      the gray of a deliberate user cancel. Needs attention is everything
      else that has ended: failed, partial, refused, mismatch, degraded
      audit, incomplete verification, unsupported or blocked items and a
      forced stop. An unknown outcome, lost updates and a refused Close
      are Needs attention too.
    - The existing filter menu, a count per group, and no separate line
      for tasks not started. The second set below replaces its label.
    - Publishing safe to close from the host moves to B10d, which rechecks
      each task on the host.
  - **From A11 via Unowned** (user direction, 2026-12-13). Offer Refresh
    inventory only when usable. Show actionable Check or Reload guidance
    when Plan or Inventory loses observation. Recommend Resume all only
    when it can release that particular task.
  - **Shipped** (`7e251022`, `7ce56237`, `2f28275e`). The filter,
    rail cards that name only controls they can reach, and Check or
    Reload guidance when updates are lost. A pair batch with an unknown
    start and an unknown Acknowledge or Restore are Needs attention. A
    task holding only queued pairs stays Not started with Close allowed;
    B10d skips it by `batchState`. Then the colour rule (`42728c13`,
    `8637a754`), what a scan left unread and a Verify cleared
    (`f0b2e8ff`), and the Actions menu beside the compact filter
    (`d7991556`).
  - **Decisions** (user, 2026-12-24, second set).
    - A user cancel is not an extraordinary event: the task inherits
      whatever happened in that run up to the cancel. Canceled before it
      started is gray and Finished; canceled after a mismatch, a failure
      or a degraded recording shows that. This is per run, not across
      sessions, and it governs task state, not Retry.
    - Needs attention, with the card changed to match: a failed, partial,
      refused or mismatched sync followed by a completed Refresh; a scan
      completed with inaccessible folders. A later clean Verify clears a
      mismatch; only a new run clears a failed, partial or refused sync.
    - Rail header: no "Tasks" title. An actions flyout, left-aligned,
      holds the rail actions; the filter sits to its right as an icon
      with "shown/all", or the full count when no filter is applied.
    - Bulk close keeps doubtful tasks open, and Not started is unticked
      by default. The Stop all choices recorded under B10c stand.
    - Fix BUG-0479, BUG-0480 and BUG-0481 in this segment.
    - "Keep them open" (third set, 2026-12-24) means a task with a
      degraded audit stays open in bulk close. A scan counts as
      incomplete, for the card and for bulk close, only when something
      genuinely could not be read; junctions, folder links and cloud
      placeholders are exempt.
    - A sync with a degraded audit or incomplete verification keeps that
      finding across a later Refresh, as a failed or mismatched one does.
      "Keep the current task" is ticked when the Close finished dialog
      opens. New task stays its own button at the top right, outside the
      actions flyout.
    - Bulk close forgets a standalone check's finding only after a later
      clean check that covers the same files, as for a sync's mismatch;
      a check of other files no longer replaces it.
- **M2-B10c Stop all and terminal releases** (complete, 2026-12-24; accepted 2026-12-23).
  Pause all before showing the count for confirmation. Pause the batch
  runner between submissions and leave unsubmitted rows queued. On
  confirmation issue one server-side bulk cancellation, a new dispatcher
  operation beside Pause all. The count is of tasks that can stop, and
  may trail a submission in flight. Check dismissal, explicit resume, a
  submission in flight and late stops.
  - **From A9** (2026-12-02). More than 64 pending sessions can finish
    together on cancellation. Present results immediately. Pace unsent
    releases at the existing browser task drains, leaving room for other
    commands. Start measurements at eight concurrent releases. Refill as
    capacity returns, accounting for host cleanup that can outlast browser
    attempts. Retire stale queued work on Close or replacement. Recover
    unknown outcomes through the original attempt without replay.
  - **Verify** Stop all on a full rail with pending sessions. Exercise
    a burst of 128 terminal releases alongside interactive commands.
    All healthy releases finish without manual Retry.
    Inject a stalled release and a lost reply. Other tasks must still drain
    without duplicates or stale releases. Keep the existing limits of 64
    browser attempts, 64 command posts and 144 admitted host handlers.
  - **Recheck** (against `2f28275e`, 2026-12-24). A page loop over
    single cancels lost cancels at the command limits, so the server-side
    operation stands. Unpaced, 38 to 63 of 127 tasks needed a manual
    Retry and Pause all did not stop the batch runner.
  - **Shipped.** Paced releases and Setup reads, with a release
    refused as busy queued again on the polls' delay table
    (`0952ee72`); dispatcher `cancel_all` (`b16033f4`);
    `control_all_tasks` cancel (`d6173f65`); Pause all halts the pair
    batch and Resume all continues it (`17d643da`); the Stop all dialog,
    with confirmations shown one at a time (`ead07ead`). The Stop all
    control is in the rail's Actions menu (B10b).
  - **Accepted deviation** (user, 2026-12-24). Re-queueing a release the
    host refused as busy departs from "no automatic retry across an
    asynchronous step". It is the only automatic repeat. It applies only
    to `bridge_busy`, which the host answers before reading the request,
    so nothing happened; an unknown outcome is never repeated. The repeat
    names the same task and session at their terminal revision, the page
    first rechecks that this drain is still current, terminal and
    unreleased, and the host rechecks the release each time. It is
    bounded by the polls' delay table, after which Retry is offered.
  - **Decisions** (user, 2026-12-24). As built: a pair in flight at
    Pause all may arrive unheld; a halted batch blocks other batches; the
    batch continues if Resume all is refused.
  - **Fixed.** [BUG-0479](BUGS.md#bug-0479) shutdown could strand an idle
    paused session (`cb0896d9`); [BUG-0480](BUGS.md#bug-0480) a burst of
    finalizations could degrade audits on slow storage (`b179c0e7`).
- **M2-B10d Close finished tasks** (complete, 2026-12-24; accepted 2026-12-24). Offer
  Close finished tasks from the rail's actions flyout. One host command
  takes the page's proposed tasks and rechecks each; when in doubt it
  keeps the task, and a kept task can still be closed alone. Verify with
  a filter, the current task, a reviewed plan, an unknown outcome and a
  concurrent replacement. Recheck eligibility at Close and retain A13a's
  slot accounting through registry detachment.
  - **Shipped.** `close_tasks` and `outcome_settled`
    (`1963fc31`); a covering clean Verify clears a sync's mismatch
    (`e28a08e9`); a Close of a starting task is refused and leaves it
    whole, host and page ([BUG-0481](BUGS.md#bug-0481) `a9ce00c6`,
    [BUG-0482](BUGS.md#bug-0482) `a6eaea1b`); the dialog
    (`8cf09513`); the drive-root exemption (`7a289620`);
    the covering-check rule, file by file and per ledger (`d42645fc`);
    the cleared-mismatch fact on release (`84199ad2`); acknowledged files
    leaving the selection (`45f1cb5c`); the full-rail headed journey with
    replacements and lost replies (`86c2daa8`); the page's use of
    `check_unanswered` and `mismatch_cleared` (`bd0574bb`); a later
    healthy scan or check answers a lost audit (`742536e1`); the rail's
    focus ring (`e38c81e1`).
  - **Decisions** (user, 2026-12-24). Not started is eligible and
    unticked by default; "Keep the current task" is ticked. A task with a
    degraded audit stays open. A scan is incomplete only when something
    could not be read. A check's finding is forgotten only after a clean
    check covering the same files. "Close other finished tasks" is
    replaced by the "Keep the current task" box.
  - **Deferred** (user, 2026-12-25). What a check canceled part way owes
    moved to [Unowned](#unowned) at closure;
    [BUG-0483](BUGS.md#bug-0483) stays open.
  - **Decision** (user, 2026-12-25). A file acknowledged as missing
    leaves the selection when the Inventory view is rebuilt, so a hidden
    tick cannot make every later check report it missing.
    Accepted: it stays unticked after Restore, and when a later scan of
    the same task finds the file again, so a check of the selection
    passes it over. The Inventory page still shows the row and its tick.
    A file is unlikely to vanish and return within one task unknown to
    the user.
  - **Decision** (user, 2026-12-25). Windows' own protected folders at a
    drive root do not count as "could not be read": `System Volume
    Information`, `$RECYCLE.BIN`, `WindowsApps`, `WpSystem` and the like,
    as a bounded list, only at the volume root and only when access is
    denied. The same names elsewhere, commonly `WindowsApps` under
    `Program Files`, are documented and left as they are for B10.
    `Recovery` and the numbered `found.000` series of a disk check are
    on the list too: a user is unlikely to make a folder under Windows'
    naming scheme and deny access to it.
  - **Decision** (user). A later healthy inventory operation clears a lost
    audit of an earlier one for bulk close, so the host follows the rule
    the card already has. The card does not change: one stuck at yellow
    for a record lost several checks ago helps nobody. A sync does not
    change either: its lost audit stands, as a second sync is a second
    task. This narrows "a task with a degraded audit stays open" above.
  - **Older defects fixed here** (user decision, 2026-12-24).
    [BUG-0485](BUGS.md#bug-0485) slow redraw of a full rail (`1aad06b9`);
    [BUG-0486](BUGS.md#bug-0486) a Setup error that never cleared
    (`cc5aad82`); [BUG-0487](BUGS.md#bug-0487) actions offered after a
    failed close (`2e54be3d`). Found and left open:
    [BUG-0484](BUGS.md#bug-0484), [BUG-0488](BUGS.md#bug-0488) and
    [BUG-0489](BUGS.md#bug-0489).
- **M2-B11 Task annotations** (complete, 2026-12-23; accepted 2026-12-23). Add, edit and remove
  one trimmed plain-text note per run in History detail, in a dedicated
  History table keyed by the immutable run token. The ledger's generic
  annotations table is left in place.
  - **Shipped** (`bc4ae4fe`, `7dfd274e`, `0d4ced54`, `8dc500ec`). A saved
    v10 fixture; History v11 with `history_notes` through a step from v10;
    a compare-and-set save on the note the editor loaded, with no stored
    revision; the `save_history_note` command and the run-detail editor.
    Notes are one line, 256 code points after trimming, without control
    characters, outside every History hash and the prune token. A write
    holds History's shared claim for one transaction.
  - **Decisions** (user, 2026-12-23). The note is shown and edited in run
    detail only; the run list can follow later. `history RUN` prints it
    and the command line does not edit it. Restoring an older History
    drops later notes without another confirmation, which is documented:
    a note is expendable, and must never attach to another run.
  - **Accepted** (orchestrator, 2026-12-23; the user may reverse it). A
    draft, including one whose save failed while another run was open, is
    replaced without notice by editing another run's note.
  - **Verified.** Outcome reviews of the store and the editor, and a
    black-box checkpoint review at `8dc500ec` through the command line,
    two adapters and a real window: no note reached another run, no
    overwrite was silent and no saved reply was lost, across upgrade from
    v8, v9 and v10, both pruning stages, backup, restore with a reused
    numeric id and reset. Not reached: a full disk, an input method, and
    a restore started from the window's own Database page.
  - **Found, older than this row** (BUG-0470, BUG-0471). `namisync check`
    reports a History with a violated table check as ok while `backup`
    refuses it. A claim file held by another program is described as a
    permission problem.
  - **Non-goals.** A generic annotation framework, live task editor, note
    search and lineage UI.
- **M2-B12 CLI parity** (complete, 2026-12-15; accepted 2026-12-14; split into B12a to B12e by user
  decision the same day). The [feature specification](#feature-specification)'s
  CLI parity entry. Tokens (B12a) and run-scoped refusals (B12b) serve the
  thesis; the rest rides along. Independent of other B rows. Worked one
  sub-row at a time, B12a to B12e in order, before M2-B13 (user direction,
  2026-12-14).
  Each sub-row closes on its witnesses failing on base, the interfaces
  department with direct workflows/core consumers, `lint-imports` and an
  adversarial outcome review; one black-box checkpoint review follows B12e.
  Every sub-row preserves: review before commit, no invocation that plans and
  executes unreviewed, fresh execution preflight, the exit precedence, output
  escaping, the argument bound and the import law.
  - **Decisions** (user, 2026-12-14). The token carries `Commitment`'s fields
    (plan fingerprint, selection digest, ledger instance) and the reviewed
    count, not a `Commitment` instance, which needs its commit time; it is
    unsigned and never expires, since anything with shell access may commit.
    A plan with nothing to run no longer prompts: one already in sync exits 0
    with "Nothing to do", one fully blocked exits 3 with "Nothing can run".
    `verify --run` after a degraded audit refuses and says how much History
    holds. Under `--json`, stdout carries exactly one result object and
    events go to stderr as JSON lines. The missing-file commands are
    `namisync missing {list,acknowledge,restore}`, since `restore` is the
    database restore. `--exclude` adds to the saved filters.
  - **Moved out** (user decision, 2026-12-14): the CLI's purge and forget go
    to M2-B3a, its pruning and archive-and-reset to M2-B3c, each shipped with
    its workflow; `verify --run`'s pruned refusal goes to M2-B3c, which
    creates the first pruned run.
  - **Closed** (2026-12-15) after the black-box checkpoint review, which
    drove the real commands with hostile input and concurrent processes and
    found no false success, out-of-root or replayed mutation, and no token
    executing a plan other than the one reviewed. Its two regressions were
    fixed in `f6b75676` (an out-of-range `--location-id` reported as an
    unreadable ledger; an interrupted `missing` change pointed at History).
    By user decision the same day, the per-row no-op receipts were fixed in
    `d4d67df6` ([BUG-0376](BUGS.md#bug-0376)), concurrent settings saves
    became M2-B18, and the pre-existing findings were recorded as
    [BUG-0370](BUGS.md#bug-0370) to [BUG-0375](BUGS.md#bug-0375). Residual:
    a no-op `missing` pass still opens the ledger once per row (about 4 to
    6 ms a row).
- **M2-B12a Commit tokens** (complete, 2026-12-14; accepted 2026-12-14). `sync --plan-only` prints
  the review and one token; `sync --commit TOKEN` plans again and executes
  only when the ledger instance, plan fingerprint and selection digest match,
  otherwise exits 3 naming the difference, with no session started and
  nothing written. The comparison is the workflows layer's (`commit_plan`);
  the token codec is core's; the CLI renders. Closes on: round trip; a changed
  tree, a different selection count or set, and a replaced ledger each
  refused with exit 3 and tree, ledger and History unchanged; `--plan-only`
  with `--commit` a usage error; blocked and in-sync plans issuing no prompt
  and no token; both real process entry points. Non-goals: JSON, selection
  flags, expiry, signing, stored plans, a plan diff naming changed files.
  - **From Unowned** (user direction, 2026-12-13): a fully blocked plan still
    prompts `execute`, then exits 4 with "Nothing is selected"; a plan with
    no operations does the same (`PlanReview.can_commit` reads only
    refusals). Closed here by the empty-selection decision. "Already in
    sync" means a plan with no operations; an all-noop plan over existing
    files stays ready and runs, since its run records correspondence and is
    kept in History (user decision, 2026-12-14). A token is not single-use:
    an all-noop plan's token matches again and reruns it.
  - **Delivered** in `ef35014c`; review fixes made the refusal texts name a
    differently typed root and another database as possible causes.
- **M2-B12b Run-scoped verify** (complete, 2026-12-14; accepted 2026-12-14). `verify --run RUN`
  verifies exactly the files that run copied, or refuses with exit 3, starting
  no session, naming the reason and the wider command: a degraded audit
  (stating how much History holds), an unfinished run, a run against an
  earlier ledger, an unknown run. The run-scope resolver and its reasons are
  the workflows layer's; M2-B6's run detail reads the same resolver. Closes
  on: a healthy run hashing only its copies, and each refusal starting
  nothing.
  - **Delivered** in `1bed0da7`. The run's location is
    the ledger's record of it, bound by id; History's path text is display
    only. Added refusals: a location the ledger never recorded, and more
    copies than one verify selects (never truncated). A degraded audit is
    refused even when History holds every copy (orchestrator ruling under
    the user's decision). A healthy run that copied nothing exits 0.
  - **Review** found two introduced defects, fixed before commit: the target
    was bound by History's drive-letter path, so a drive now holding that
    letter could be verified and reported clean; and a first fix's guidance
    suggested `--path FOLDER`, which selects only the folder itself.
- **Row numbers M2-B16 to M2-B18** were M2-B15 to M2-B17 on the B12/B13
  branch until 2026-12-15, renumbered before merging `milestone2`, whose
  M2-B15 is Table travel origin. Commit messages and evidence written before
  the renumbering keep the old numbers: B15 is now B16, B16 is B17, B17 is
  B18.
- **M2-B16 Path identity owner** (complete, 2026-12-14; accepted 2026-12-14, by user decision at
  M2-B12c's recurrence pause; worked before B12c resumes). One core owner,
  `namisync/core/place_identity.py`, decides whether two paths name the same
  file or place, and whether a path is at or under a root, from volume and
  file identity (`os.stat`), walking the nearest existing ancestor by its
  real path; a not-yet-existing file is its parent's identity plus its folded
  name, so sidecars that appear later are covered; identity the filesystem
  cannot give falls back inside the owner, never in a caller. Migrated now:
  database placement (`validate_database_path`), the ledger/History pair
  check (`require_distinct_database_paths`), and M2-B12c's output file when
  it resumes. Later, each with a recorded reason: the three root-overlap
  checks, backup rotation's protected set, and the settings mutex name. Left
  alone: executor, preflight and verifier containment, which root authority
  owns. Closes on: an alias matrix (`\\?\`, `\\?\UNC\`, loopback
  `\\localhost\C$` and `\\127.0.0.1\C$`, 8.3, case, trailing dot and space,
  junction, hard link, `..`) passing at both choke points, each skipped row
  recorded; the base hole (a ledger placed inside a sync root through an
  admin share) refused as a witness that fails on base; an AST drift guard
  naming the modules where a direct spelling comparison is banned, with a
  counted allowlist of the surviving sites; DATABASE, ARCHITECTURE and
  DEFENSE §2.5.3 updated. Non-goals: refusing UNC database paths as a
  contract change; subst and mounted-folder aliases, which the user may
  check by hand.
  - **Delivered** in `96ca249d` ([BUG-0366](BUGS.md#bug-0366)). Also
    migrated by user decision at its review: the runtime's
    settings-versus-database check, through which History given as a
    spelling of `settings.json` was written in its place. An exFAT volume
    root, which has no file index, contains its whole volume. One pair the
    old spelling comparison refused is now admitted: names NTFS keeps
    distinct but `str.lower` equates (`k.db` and `K.db` with U+212A).
  - **Accepted residuals.** The drift guard catches 17 of 18 probe forms; a
    comparison of neutrally named values, and modules it does not list,
    still rest on review, and M2-B13a's presets store joins its list. A
    share root without file ids that maps to a server subfolder over-refuses
    placements elsewhere on that volume. A hard link from outside a root to
    a file inside it is not seen as inside (no plausible trigger).
- **M2-B12c Machine output and agent review** (complete, 2026-12-14; accepted 2026-12-14). `--json`
  on every existing command (one versioned result object on stdout, event
  lines on stderr); the sync review leads with a summary, lists destructive
  operations up to a bound and writes every operation as JSON lines to a file.
  The result schema and the bound are the CLI's, documented in COMMANDLINE.
  Closes on: each command's JSON parsing and matching its exit code, no raw
  control character on either stream, the operation file's line count
  equalling the plan's, and the exit table unchanged.
  - **Stopped** (2026-12-14) at its review, under AGENTS' always-stop and a
    recurrence pause (Segment B ledger). The candidate's `--operations-file`
    replaced History, its claim and `settings.json` through a `\\?\`
    spelling and exited 0; an admin-share spelling wrote inside a root; an
    unexpected error left no result object. Saved on
    `claude/wip-20261214-b12c` (`1de3e38d`, base `121342ca`), with its gates
    and the review's reproducers in the commit body.
  - **Delivered** in `c98303da`, rebuilt on M2-B16 from that branch, which
    is accounted for and deleted. The operations file is refused on any file
    of either database, `settings.json`, or anything at or under a root,
    decided only by the place-identity owner; a `--json` command that ends
    on an unexpected error or interrupt still prints its one result, exit 4
    (never 5, since no cancellation settled). A second review found no
    recurrence. `reason_detail` for `history-admission-refused` and
    `unexpected-error` is an error type name, documented as diagnostic, not
    stable within schema 1. Not refused: a user-named file such as a backup.
    Recorded, not fixed: [BUG-0367](BUGS.md#bug-0367), an interrupt during
    `sync` that cancels nothing (also on base).
- **M2-B12d Selection and per-run options** (complete, 2026-12-14; accepted 2026-12-14).
  `--select-op`, `--exclude-op`, an id file, kind and path filters, and the
  Setup plan options per run, never saved. Selection meaning is
  `workflows/selection.py`'s; the option merge is `create_plan_request`'s.
  Depends on B12a and B12c. Closes on: two spellings of one closed selection
  giving one digest, a different selection refused naming counts, a
  safety-excluded id refused, and `settings.json` unchanged by per-run flags.
  - **Delivered** in `47ee91aa`. Ids, id files, kinds and paths resolve in
    `workflows/selection.py` and apply as one desktop selection mutation, so
    a commit runs exactly the reviewed set; a blocked or deferred id is
    refused (exit 3), an unknown id is an input error (exit 2), and kind and
    path filters never refuse. Review found no safety defect; two display
    and usage fixes landed before commit.
  - **Residuals.** A saved `preserve_ads=true`, which the desktop never
    writes but the settings decoder accepts, still plans with ADS enabled on
    the CLI while desktop Setup forces it off; ADS transfer is latent, so
    only the fingerprint and display differ (pre-existing, orchestrator
    ruling). `--select-path` refuses `New\` and `.\New`. The literal
    select/exclude overlap refusal is the CLI's; through the workflow,
    exclude wins.
- **M2-B17 CLI error owner** (complete, 2026-12-15; accepted 2026-12-15, by user decision at
  M2-B12e's recurrence pause; worked before B12e resumes). One table in
  interfaces (`namisync/interfaces/cli_errors.py`) maps each public error
  class the CLI can receive from core, db, workflows, dispatcher and the
  service to its exit, reason, guidance and whether nothing was changed, or
  names it as rendered by one command (it needs that error's payload) or
  unreachable, with a reason. Broad CLI handlers ask the table first, and
  `main()` does before its unexpected-error end, in text mode too. Whether
  "nothing was changed" may be said is decided by the error and by the phase
  the command reached, the stricter winning: a `try` with a broad handler
  covers one service effect, so a read and a write are never reported by one
  handler. Exit table and schema 1 unchanged; limit errors end as exit 3
  `admission-refused` with `reason_detail` `population-limit`. Closes on:
  witnesses that fail on base for the instances in the committed CLI (a pair
  refused by a race reported as "could not start", an error read after
  execution ran reported as never started, a visibility check that writes
  nothing reported as "rows may have changed", a typed escape printing a
  traceback, a dispatcher missing-session error reported as an unknown
  location, an unreadable `settings.json` printing root guidance); a control
  that a recording failure mid-loop still says rows may have changed; an AST
  drift guard that discovers the public error classes and fails on one
  missing from the table, on a broad handler that does not ask the table,
  and on a named handler outside its command, with a counted allowlist and
  mutation self-tests; COMMANDLINE and the ARCHITECTURE locator updated.
  Would be proven wrong by: more than a third of mapped errors needing
  per-command wording, rendered-by-one-command entries outnumbering mapped
  ones, or the phase allowlist growing past a handful (then the owner
  belongs at the service boundary). Non-goals: classes under `modules/`,
  bare builtins raised with typed meaning, wording of session results.
  B12e's new errors and its two instances (a population limit on `missing
  acknowledge`, a settings read failure reported as a save failure) join
  the table when B12e resumes.
  - **Delivered** in `128f88a1` ([BUG-0368](BUGS.md#bug-0368),
    [BUG-0369](BUGS.md#bug-0369)). Table: 22 mapped, 11 rendered by one
    command, 27 unreachable with evidence; the table is keyed by class name,
    since interfaces may not import core or db. The guard also fails on a
    "nothing was changed" sentence passed to a handler whose step writes.
    Review found, and the row fixed before commit, a latent false "nothing
    was changed" after backup and restore wrote, and a pre-existing one when
    stdout closed after they wrote (text mode). After a write or a settled
    session a typed error ends `4` `could-not-finish` with its detail.
  - **Accepted residuals.** The guard does not see service calls through an
    alias, handler modules not named `cli*.py`, aliased `sqlite3` bases,
    `modules/` errors, or whether a mapped effect or an unreachable claim is
    true; review owns those. Rendered-by-one-command entries are 11 of 33,
    at the one-third line, so B12e's additions are checked against it.
- **M2-B12e Ledger commands** (complete, 2026-12-15; accepted 2026-12-14; rides along). `settings
  show/set`, `recent`, inventory listing without a rescan, `missing
  {list,acknowledge,restore}` and `history --kind/--since`, whose filtered
  reader is built once for this row or M2-B6, whichever starts first. Closes
  on: one witness per command and the two inherited items below.
  - **From Unowned** (user direction, 2026-12-13):
    - `inventory --path SUB\F.TXT` stores the typed case as the row's spelling
      until the next full refresh: the scanner builds a selected path's record
      from the requested text (`modules/scanner.py` `_scan_selected`). A
      scanner fix in its own commit.
    - An invalid `settings.json` prints guidance about roots and database
      paths: `SettingsFormatError` falls into the CLI's generic handler.
      Same mechanism, found at M2-B12d's review: saved filters plus
      `--exclude` over the filter limits print the same roots guidance.
  - **Named non-goal** (user decision, 2026-12-14): a raw `PermissionError`
    after a target folder turns unreadable,
    [BUG-0365](BUGS.md#bug-0365).
  - **Stopped** (2026-12-15) before review, under AGENTS' always-stop: the
    builder's real-process test of `settings set` ran without settings
    isolation, saved the user's default
    `%LOCALAPPDATA%\NamiSync-Development\settings.json`, then moved that file
    to the session scratchpad. Whether a user-saved file existed before is
    unknown. Saved on `claude/wip-20261215-b12e` (`5b67cd6c`, base
    `3e37b570`); the built work and its gates are in the commit body.
    Resumed by user decision the same day, which also put the test guard
    `26800b47` in place (the development profile is disposable; the live one
    is protected). Its review found introduced defects, two of them new
    instances of a mechanism already in this row's inherited items, so it is
    paused under SCOPE's recurrence rule (Segment B ledger, 2026-12-15).
    It resumes after M2-B17 from that branch, with these review fixes in
    its scope (user decision, 2026-12-15): `missing acknowledge|restore`
    resolves rows by path-key range on the missing-rows index, not a
    whole-location read; `settings set` refuses abbreviated options after
    `--` and escapes that refusal; it writes nothing when nothing changes.
  - **Delivered** in `fc7d2b05` (scanner stored spelling) and `86394c39`
    (commands), rebuilt on M2-B17 from the saved branch after two review
    rounds; the second found no new instance of either mechanism. Its errors
    joined the CLI table as three rows; one-command entries are now 11 of 36.
    `missing acknowledge|restore` read and change by path-key range in pages
    of 1,000 rows, so no population limit applies. The orchestrator accepted
    two shapes: the `history --since` converter is an allowlisted handler (it
    makes no service call), and `missing --json` reports counts, not one
    entry per row.
  - **Accepted residuals.** A large `missing --all` changes each row in its
    own transaction, about 7 to 9 ms a row (some 20 minutes for 150,000 rows),
    with no progress output; the desktop's per-row path costs the same. The
    History cursor parse accepts any well-formed cursor. A missing row
    re-keyed between pages is counted twice, and no writer re-keys one.
    `settings set` names a read failure a save failure (both true). An
    interrupt in text mode prints a traceback, as every command outside a
    session wait does.
- **M2-B18 Settings file replace under readers** (complete, 2026-12-15; accepted 2026-12-15, by
  user decision at M2-B12's checkpoint review; worked before M2-B13a, whose
  presets file follows the same store pattern). Two `settings set` processes
  at once fail about 4 saves in 135 with exit `4` "Access is denied" when
  `os.replace` meets `settings.json` held open by another process's read;
  no update is lost and the message is true. `SemanticSettingsStore`
  (`db/settings.py`) serializes commits under its named mutex, but its reads
  open the file without delete sharing and outside the mutex, so any reader
  (the CLI, the desktop) can fail a concurrent save. Owner: the settings
  store; the fix stays inside it (a read that does not block replacement,
  or a bounded retry, whichever the evidence supports) and B13a's presets
  store inherits it. Closes on: a concurrent real-process witness that fails
  on base and passes after; reads still never see a torn file; the mutex,
  the file format and the save's truthful failure message unchanged.
  Non-goals: lock-free merging of concurrent edits, the desktop's save UI.
  - **Delivered** in `6f83fb30` ([BUG-0377](BUGS.md#bug-0377)) after two
    review rounds. Delete sharing alone did not suffice (`os.replace` refuses
    any open target), so a save renames with POSIX semantics and falls back to
    `os.replace`. That left the replaced file in `$Extend\$Deleted` while held
    open, and the first review found stores built during a save binding to it
    (false defaults reads, split mutex names, a false containment refusal at
    desktop startup). Correcting that regression reached two direct consumers
    outside the store: the runtime now takes the store's path, and the
    desktop's containment check resolves the folder, not the file. Accepted
    residuals (orchestrator, DEFENSE §2.5, no plausible trigger): core
    `place_identity` resolves the file in three refusal checks, which during a
    save can only miss a refusal; a `settings.json` that is itself a link
    keeps the race; the fallback is unobserved on exFAT or ReFS; a reader
    outside NamiSync that does not share delete still fails a save
    truthfully. B13a's presets store reuses the read and replace helpers.
- **M2-B13 Presets and the user config file** (complete, 2026-12-16; accepted 2026-12-14; split into
  B13a and B13b by user decision the same day; presets ride along, the
  ownership decision does not). Presets live in a small db-owned file of
  their own beside `settings.json`, outside the ledger and History (user
  direction, 2026-11-23), so it has its own format, migration and backup and
  never mixes with durable evidence. Depends on A3's version discipline and
  A7. Closes on: the file versioned, migrated and backed up on its own; a
  corrupt file losing only presets; and presets conferring no admission
  authority.
  - **Closed** (2026-12-16) with B13a, B13b (outcomes 1 to 8 part A), the
    checkpoint review's corrections, the presets status runner and M2-B19.
    Gate on `349d4c5e`: the ordinary suite passed 9119 with only
    [BUG-0399](BUGS.md#bug-0399)'s two tool failures; the three-launch
    presets journey and the gallery passed headed on the final tree; the
    user's visual review passed from the journey screenshots (2026-12-15).
    Evidence [EV-0060](../evidence/EV-0060/README.md). Not run: a second
    whole-checkpoint review after the runner, the options line, edit mode and
    M2-B19, each of which had its own review. The in-place Update is
    [deferred beyond B](#ride-alongs-and-later) (former B20 outcome 1).
    Open: [BUG-0398](BUGS.md#bug-0398),
    [BUG-0400](BUGS.md#bug-0400), [BUG-0402](BUGS.md#bug-0402) to
    [BUG-0404](BUGS.md#bug-0404).
  - **Decisions** (user, 2026-12-14). Recent locations stay a ledger query
    (run-derived evidence); the file holds presets only and is
    `presets.json`. A sync preset holds its source, target and the full Setup
    options, shown openly when applied; an inventory preset holds its root.
    Locations are stored as volume identity and volume-relative path, never
    drive-letter text, and applying one admits it afresh as the folder picker
    does. At most 32 presets, names of 1 to 64 characters unique ignoring
    case. Backup means one `.bak` generation on every save plus a kept copy
    before any migration rewrite, not inclusion in `namisync backup`. A
    damaged file refuses saves and offers one explicit recovery that sets it
    aside; nothing resets silently.
- **M2-B13a Presets file and commands** (complete, 2026-12-15; accepted 2026-12-14). `presets.json`
  with its own version, step table, backups and damage recovery, owned by a
  db store, reached through the workflow runtime, the service and bounded
  bridge commands. Touches none of M2-B5's files. Closes on: known-answer
  bytes; a kill at any point of a save leaving the old or new file and a
  valid `.bak`; a newer version refused and left byte-identical; a corrupt
  file leaving Setup, defaults, planning and recents unchanged; the step
  table exercised by an injected step; an offline, re-lettered or replaced
  volume never yielding a slot for the wrong volume; forged or expired slot
  ids refused on save; two processes saving under the mutex. Non-goals: UI,
  CLI, recents, ledger schema, import and export. `presets.json`'s
  placement decides through M2-B16's place-identity owner, and the store
  module joins its drift guard's list.
  - **Delivered** in `d9e89c4a` after one review and an orchestrator
    confirmation of its corrections (hostile JSON read as damaged so set-aside
    still recovers; an applied slot carries no mount choice, matching the
    picker; witnesses that reach the identity re-check, each mutant killed;
    preset names bounded in UTF-16 units). Slots reuse the folder picker's
    `FolderSlotTable`; seven bridge commands, wrappers and validators
    deferred to their first consumer, M2-B13b. `settings.json`'s matching
    gap is [BUG-0378](BUGS.md#bug-0378).
  - **Decisions** (user, 2026-12-15): saving under a name already in use is
    refused (`name-taken`), not overwritten; a volume mounted twice applies
    as `ambiguous` with no mount to pick, and volume labels are not stored
    (the listing shows volume-relative paths), both accepted residuals.
  - **Accepted residuals.** Identity is serial plus file system, so a
    same-serial clone standing in for an offline original resolves, as for
    Recent pairs; a volume mounted only at a folder is not found; placement
    covers `presets.json`, not its `.bak`, kept copies or set-aside files (no
    supported path names them); a link at `presets.json` is followed; recovery
    keeps one `.bak` generation, so a second save after recovery replaces the
    last pre-damage copy; names may hold invisible or look-alike characters,
    a display concern for M2-B13b.
- **M2-B13b Presets UI** (complete, 2026-12-16; accepted 2026-12-14). A Presets card in Setup with
  availability like Recent pairs, Save as preset, and rename and delete in
  Settings. Depends on B13a and on M2-B5 landing, since both edit
  `setup.js`, `app.js` and `data_table.js`. Closes on: a headed journey that
  saves, restarts, applies and plans; an offline preset not selectable; a
  corrupt file showing its recovery while Recent pairs and Create still work;
  the user's visual review.
  - **Decisions** (user, 2026-12-15, on a design consult checked against
    source). Setup's card lists the selected task type's presets only, so
    applying never switches mode; Settings lists all with a Type column.
    Names render like paths, invisible and direction characters marked
    `⟦U+…⟧`; look-alike variants stay distinct (no store change). The visual
    review covers the real app, the headed journey's screenshots and Presets
    states added to the component gallery. Pre-existing defects found during
    B13b are recorded in BUGS, not fixed. Orchestrator, by convention: apply
    is all-or-nothing (any location not resolved changes nothing in Setup and
    says why), with no confirmation, as Recent pair select; save and rename
    use an inline name row, delete an inline confirmation; the server alone
    judges names.
  - **Shape.** Setup: a Presets card between Setup and Recent pairs, a keyed
    row-action table (Name, Folders as volume-relative paths, Availability
    with Recent pairs' labels); only an all-Online row selects; refresh on
    first render, on Setup model change and after each change; Save as preset
    in its header sends the render model's `choice_id`s and options. Empty,
    damaged (one set-aside recovery; Recent pairs and Create unaffected),
    newer-version (untouched, Save disabled) and unavailable states. Settings:
    a Presets card after Setup defaults with rename, delete and the same
    recovery.
  - **Population.** `bridge.js` (seven wrappers and exact reply validators,
    B13a's deferral); new `presets.js` (store, Setup card and Settings
    section, self-rendering like `settings.js`); `setup.js` (mounts the card
    when `onApplyPreset` is given, read outside its required callbacks);
    `settings.js` (installs the section inside `installSetupDefaults`);
    `index.html`; `app.css`; `app.js`, M2-B15's population, one callback line
    and one `applyPreset` function beside `chooseRecentPair`, no import, merged
    from `milestone2` first; `component_gallery/gallery.js` and its headed
    test. Probes: new `preset_bridge_probe.mjs` and `presets_probe.mjs`;
    `setup_probe`, `setup_app_probe`, `settings_probe`; runners in
    `test_setup_frontend.py` and new `test_presets_frontend.py`;
    `test_frontend_static.py` import map only; new `test_presets_headed.py`
    with its child; the Setup headed card count. Docs: DESKTOP_UI, BRIDGE,
    CHANGELOG, and FEATURES' Setup Presets and Settings Surface entries
    (orchestrator, at outcome 4's review: the product-scope document lists
    shipped Setup features). No Python product file; none of `data_table.js`,
    `table_controller.js`, `row_highlight.js`, `plan_review.js`,
    `inventory_review.js`.
  - **Outcomes**, in order, each its own commit: (1) bridge wrappers and
    validators; (2) `presets.js`, the Setup card and its CSS, inert in the
    app; (3) the Settings card; (4) the `app.js` hook, turning the feature on;
    (5) gallery states; (6) the headed journey. The Settings card precedes the
    hook (orchestrator, 2026-12-15, at outcome 2's review) so the card's
    guidance to rename or delete in Settings is never false at a commit.
    Outcome 2 also registers the card's read in `test_frontend_static.py`'s
    read-token witnesses and its column template in `tokens.css`, which those
    gates require; the card trims a name's edges before sending it.
  - **Preserved.** Presets confer no admission authority: apply installs
    only server-minted resolved slots and Start re-probes, and no mount
    choice is ever offered for a preset. Presets state stays outside
    `read_setup` and the recents probe. Payloads come only from wrappers,
    replies are validated exactly, no change is replayed, and an uncertain
    change is reconciled by `read_presets`. Text renders inert. Recent pairs,
    M2-B5's focus rules, and the B15-population probes that stub `settings.js`
    and `bridge.js` are unchanged.
  - **Gate.** A headed journey over three launches of the production host on
    one data folder: save two presets and restart; the one whose folder was
    removed is not Online, not selectable and changes nothing when clicked;
    applying the other fills Setup's folders and options, and the plan's
    frozen snapshot equals them; rename and delete in Settings; after
    `presets.json` is overwritten with garbage, the card shows recovery while
    a Recent pair selects and plans, and recovery leaves a new save working.
    Probe assertions that fail on base for each outcome. Falsifiers: an
    `admit_location` call during apply, a new `app.js` import, a half-applied
    form, a selectable non-Online row, Recent pairs or Create changed under a
    damaged file, a U+202E name drawn unmarked, a plan whose options differ
    from the preset's. Then `test_frontend_static`, interfaces ordinary, the
    Setup, presets and gallery headed tests, the ordinary suite,
    `lint-imports`, outcome reviews, a black-box checkpoint review, and the
    user's visual review.
  - **Non-goals.** Python, bridge-shape or store changes; CLI, import,
    export, restore from `.bak`; drive letters or volume labels in the list;
    overwrite, update or reorder; a link from Setup to Settings; high
    contrast (M2-B14); BUG-0363, BUG-0364, BUG-0378.
  - **Assumptions to break.** `createTree`'s row-action contract and
    `setRows` survive M2-B15 unchanged; B15 does not restructure Setup's
    callbacks literal or `chooseRecentPair`'s neighbourhood; a self-rendering
    card inside Setup does not fight `renderTasks` for focus or announcements;
    the production probe reports a removed folder as not Online; a misplaced
    `presets.json` reaches the card as a catchable command error; a slot's
    30-minute lifetime and 32-entry table suffice for an applied preset.
  - **Checkpoint review** (2026-12-15, black-box, real app). No always-stop.
    The last assumption broke: each apply mints two folder-choice slots, so
    about 16 applies evict another task's checked folders and its Create fails
    with "Review the setup and try again" while they still look checked
    (M2-B19). Card corrections before close: its status line outlived the
    task, form and file state it was made for; an applied preset was checked
    by name only; a name-taken refusal echoed the typed spelling although
    names ignore case; an unreadable `presets.json` read as "Use Refresh" and
    left Save enabled. Unrecorded assumptions it found: the card is shared by
    every task, and applies have a single writer.
  - **Visual review** (user, 2026-12-15): approved from the journey
    screenshots and headed runs; the gallery could not be opened from this
    branch because `gui.ps1` launches the main checkout's environment. GUI
    tweaks (button placement, column widths) come later and do not block.
    Path truncation at the end of long folder paths is a known, accepted
    limitation; the user prefers it fixed in both Presets and Recent pairs,
    not blocking.
  - **Outcome 7** (user, 2026-12-15): the presets listing carries each sync
    preset's options (verify, additive and the rest, filters included) so a
    later UI change can show them beside the folders; showing them is not
    part of B13b. This lifts the row's bridge-shape non-goal for the listing
    reply only: `PresetView`, the summary's wire form, its exact validator,
    the store, BRIDGE and their tests; the read and probe replies must still
    fit their transport walls at 32 presets with maximal filters. Recent
    pairs carry folders only and are unchanged.
    Revised by the user, 2026-12-15, after the wall gate failed (full filters
    measured 9,452,341 bytes against the 8 MiB direct wall): the listing
    carries each sync preset's semantic option flags (deletion policy, trash
    on update, created-date and permission preservation, source casing,
    verify after execute) and the number of filters, but no filter text;
    filters reach Setup only through
    `apply_preset`. Both presets lists initially used text placeholders
    beside the folders, replaced by icons in G12. The flags
    come from the same projection `apply_preset` uses. Delivered `e301c77f`
    (listing) and `75678426` (text under the folders in both lists).
  - **Outcome 8** (user, 2026-12-16; after outcome 7, before B13 closes):
    presets are edited in place on each task page, and Settings' Presets card
    is removed. A button beside Setup's Presets table, with Fluent's `edit`
    icon, toggles edit mode; in edit mode the availability column becomes an
    edit actions column holding Rename (Fluent `rename` icon) and Remove
    (`dismiss`), which behave as Settings' rename and delete did, through the
    action runner and its table. Recovery of a damaged file stays in Setup's
    card. Icons are added through the icon tooling in TOOLS. Population:
    `presets.js`, `settings.js` and `index.html` (Settings card removed),
    `app.css`, the icon catalog, their probes and tests, the gallery and the
    headed journey, DESKTOP_UI and FEATURES. Assessed with it: an in-place
    Update that overwrites a preset with the current Setup's folders and
    options. The store's add and rename already hold the name lookup, mutex
    and limits, and save already admits the folders afresh, so it is one store
    method, one runtime method per kind and one bridge command beside save,
    delivered as its own commit if it stays that size; otherwise it is logged
    and deferred. Part A delivered 2026-12-16: Edit presets (`edit`) swaps
    the card's table for Rename (`rename`) and Delete (`delete`, by the
    user's later choice over `dismiss`), Settings has three cards, every
    preset read probes availability (the listing-only read existed only for
    Settings' card), and rename, delete and recovery keep their status across
    form edits through a per-action scope in the runner's table. Review
    accepted with corrections, applied; mutants 151/151. BUG-0401 closed with
    the card. The Update was deferred 2026-12-16 as M2-B20: the build estimate for part A's
    successor was 550 to 750 lines across store, runtime, service, a new bridge
    command, the card and tests, more than the small change the user allowed.
- **M2-B19 Folder choice table under applies** (complete, 2026-12-16; accepted 2026-12-15, by user
  decision at M2-B13's checkpoint review; before B13 closes). The desktop's
  folder-choice slot table (`interfaces/web/slots.py`, 32 entries, 30-minute
  lifetime, least recently used evicted) predates B13, but presets made
  eviction routine: each apply mints two slots. The outcome: an apply of a
  location already held reuses its live slot instead of minting another; the
  table is sized for realistic use (about 128, within BRIDGE's bounds); and a
  Create whose choice expired or was evicted marks that folder unchecked and
  says to choose it again, instead of "Review the setup and try again".
  Closes on: 18 applies in one task leaving another task's Create working; an
  expired or evicted choice at Create guiding to the folder; slots still
  server-minted, bounded and never granting authority. Any `app.js` change is
  the smallest hook, as M2-B15 owns that file. Non-goals: persisting slots,
  per-task slot ownership, presets UI changes.
  - **Delivered** (2026-12-16). An equal live startable slot (same purpose,
    candidate and display, unexpired, never a continuation) is reused and
    renewed by a store, which only follows a fresh resolved admission; the
    table holds 128. A start whose single lapsed member is named answers
    `source_choice_unavailable` or `target_choice_unavailable`; both lapsed,
    an inventory root and `save_preset` keep `slot_unavailable`. Setup
    unchecks the lapsed folder and says to choose it again; a picked or
    preset-applied folder keeps that message at each Create, starting nothing,
    until it is chosen again. Review accepted with one correction (a second
    Create on such a folder abandoned silently), fixed and confirmed by the
    reviewer's reproducers. Mutants: Python 20/20, JavaScript 23/23. Residual:
    batch rows keep the generic refusal (BUG-0402); retained slot bytes have
    no aggregate bound, with no plausible trigger.
- **M2-B14 High contrast pass** (complete, 2026-12-22). The user accepted
  the development preview review and WebView2 checks in place of the real
  Windows contrast theme gate. No OS theme transition was tested.
  - The user confirmed a fresh review has no apparent selection, Escape
    clears highlighting, checkbox membership stays independent and badges
    remain legible. No status recoloring or other surface changes requested.
  - [BUG-0458](BUGS.md#bug-0458) resolves the row legibility issue from B5
    and [B15](../evidence/EV-0059/README.md). Shared forced-color rules in
    app.css distinguish hover, highlight membership and active travel without
    changing selection logic. WebView2 samples with dark and light forced
    colors showed readable names, actions, checkbox states and preset icons
    across those states. The frontend tests guard the row cues.
- **M2-B15 Table travel origin** (complete, 2026-12-15; accepted 2026-12-15;
  parked from M2-B5 by user direction, 2026-12-14). Closed the ledger's B5
  line and its Follow-mark line: the row a list marks active and the row its
  next key acts from are now one item. Delivered in `32da37da` (A: Follow's
  "the user scrolled" mark lasts the user's whole gesture, and the pages'
  scroll writes go through the table), `60338fb7` (B1: the active row is every
  key's origin and follows its item through a view change), `00a11ce0` (D: no
  scroll, resize, Follow or window load moves the active row), `d48ba096` (B2:
  the web client sends no relative highlight move), `bca67095` (C: Space does
  nothing on a row with nothing to toggle), `dfd7fdc9` (headed fixtures for the
  new rules), `a5ccb2f2` (E: a safe highlight step refused by a late reply is
  resent) and `15c38c21` (F: a reread of the same plan or inventory keeps the
  active row and position); BUG-0390 to BUG-0397; evidence
  [EV-0059](../evidence/EV-0059/README.md). The rules live in
  [DESKTOP_UI](DESKTOP_UI.md) (review viewport, Follow, highlighting, keyboard)
  and [PRESENTATION](PRESENTATION.md) (the active row). Gate: a probe assertion
  per outcome failing on its base, static checks naming the active row's
  writers, the review installs and Plan's window reader, adversarial outcome
  reviews, a black-box checkpoint review in real WebView2, and the gates in
  EV-0059.
  - **Decisions** (user, 2026-12-15). The table names every keyboard target as
    a row from one origin (a pending travel target, else the active row, else
    the first fully visible row) and sends a named `replace` or `extend`; the
    active row moves only when the reply paints. Shift+arrow starts its range
    at the active row. The active row is an item that changes only through the
    user's input in the table (focus, a click, a control's focus), a painted
    keyboard reply, or a view change's anchor; after a view change it follows
    its item, or, with the item gone, the next key starts from the first fully
    visible row. Focus never scrolls the list; with no row placed, only focus
    or a key marks one. Plan's reopen and a reread of the same publication
    (Plan's plan, Inventory's location) keep the active row and the scroll
    position; Plan again opens fresh. A highlight step refused because the
    server's highlight moved on is resent while it is safe to repeat (plain
    arrows, Home/End and Shift+Home/End, a plain click, Show details); Shift
    and Ctrl gestures are refused with the message, as before; a view changed
    under a Plan key says "Plan view changed" with Reload view. Follow writes
    nothing during the user's gesture, and the page re-follows when it ends.
  - **Recorded behaviour.** A focus change that scrolls during a wheel, touch
    or released press counts as the user's, so in-list focus moves use
    `preventScroll`. A list rebuilt while it holds focus marks no row until
    the next key, click or focus (user, 2026-12-15). Inventory's Refresh
    selected target no longer follows a scroll or resize. `row_highlight.py`
    keeps its relative commands, unused by the web client. No probe pins that
    Plan's window reader adds its anchor read only on a view change.
  - **Non-goals.** Paging travel through the table; PageUp and PageDown
    travel; removing the server's relative commands; restyling; when Follow
    resumes; selection actions, the bridge and Python.
  - **Deferred** (user, 2026-12-15). S6 takes the two Space cases and
    late highlight paging. Inventory's unchecked restore index remains
    Unowned and forced-colors highlight text stays with B14.

### Segment G — GUI Polish

Make existing desktop work easier to find and inspect. Enter after B3b.
Close each accepted row with its installed window journey and independent
review. New maintenance functions and B3b bug fixes stay outside this segment.

- **M2-G1 History and Data** (complete, 2026-12-20). The shared entrance
  opens History. Locations owns purge and forget. Database owns checks,
  backups, file details and restore (`d92ca839`). Location details now sit
  beside the table (`51470ac2`). See [desktop behavior](DESKTOP_UI.md#locations-and-database).
  Both changes were reviewed independently. At `51470ac2`, 10083 ordinary
  tests passed, 6 skipped and all 59 headed tests passed. Integrated review
  found stale wording after a History restore. Retained results now say
  what History recorded at the time ([BUG-0447](BUGS.md#bug-0447), `08cacba6`).
  All 268 affected checks and the installed maintenance journey passed again.
  No bridge, ledger, CLI or keyboard behavior changed.
- **M2-G2 Keyboard navigation** (complete, 2026-12-21, `49afd5df`). History
  runs, Locations, Presets and Recent pairs have one Tab stop for row actions per table.
  Up, Down, Home and End move focus. Enter and Space activate the button.
  The preset editor, plain tables and tree keep their keyboard behavior.
- **M2-G3 Volume identity** (complete, 2026-12-21, `3560f4a8`). Locations
  shows the recorded label when present and always the serial. The recorded
  path remains unchanged. Drive letter resolution stays deferred.
  See [Locations and Database](DESKTOP_UI.md#locations-and-database).

Both changes passed independent review. All 59 headed tests passed at `3560f4a8`
after rerunning frame and isolation checks with the desktop idle and the
development window closed. At `fe2e0da6`, 10069 ordinary tests passed and
6 skipped.
The installed Locations journey checks keyboard travel to an offscreen
row, activation, Tab exit and serial visibility at both window sizes.

- **M2-G4 Record pages** (complete, 2026-12-21, `134c6643`). The three
  pages use cards. Runs and Locations share tree resize controls, with
  Folders and Location absorbing both drag and window changes. Presets
  and Recent pairs have no handles.
- **M2-G5 Database icons** (complete, 2026-12-21, `444d09c4`). Database
  Settings marks the entrance. Restore and Delete keep their dialogs.
- **M2-G6 Preset editing** (complete, 2026-12-21, `60f81be5`). Edit fills
  when active. The rename controls fit the same width as Availability.
  Delete arms for five seconds and requires a second activation.

G4–G6 passed independent and integrated review. All 59 headed tests passed at `60f81be5` after
rerunning the frame and default task-shell checks. The ordinary suite
passed 10069 tests with 6 skipped.

- **M2-G7 Inline creation and feedback** (complete, 2026-12-21, `78534683`).
  Setup places Save preset before Add pair. The Presets table uses a narrower
  name column and appends the temporary editor, scrolling as needed. The
  saved row takes its place. Exceptional feedback sits beside the title.
- **M2-G8 Saved ordering** (complete, 2026-12-21, `a0059f39`). The new
  [bridge operation](BRIDGE.md#preset-values) moves a preset within its
  type. The store checks the submitted order under its mutex and preserves
  the other type's slots. No file format change or automatic replay.
- **M2-G9 Edit handles** (complete, 2026-12-21, `25211ee7`, `223f050c`). Drag the
  dotted handle to an insertion line or move with Up and Down. Only the
  reread changes the displayed order. G9 also covers a reserved handle
  slot aligned with Name and transparent editor actions. The installed
  Presets journey checks both modes and drag. The alignment follow-up
  (`63bfd1f5`) passed 2,833 web tests and all 59 installed checks after
  rerunning the frame module with foreground focus.

G7–G9 passed independent review. The installed journey verifies draft
placement and focus, the insertion line, persistence through restart and
keyboard travel past the visible rows.
10,082 ordinary tests passed with 6 skipped.
The installed gate passed 58 of 59 at `223f050c`. Setup missed online
hover, then offline pointer feedback on retry. All 16 private-desktop
journeys passed, including Setup. The cause remains unconfirmed.

- **M2-G10 Clear buttons** (complete, 2026-12-21, `803a1f3f`). Rail,
  Setup and review controls share the clear button states. Active toggles
  retain their accents and inline Save uses outline artwork.
- **M2-G11 Volume identity** (complete, 2026-12-21, `3ec591c3`, `ffcca25e`).
  The [preset bridge](BRIDGE.md#preset-values) carries saved serials and
  labels from the existing availability probe, independent of folder
  presence. No drive letters or storage changes.
- **M2-G12 Preset presentation** (complete, 2026-12-21, `75fb13ea`).
  [Presets](DESKTOP_UI.md#presets) center marked paths with middle
  clipping beside four fixed Sync indicators. Integrity keeps one path.

G10–G12 passed independent and integrated review.
10,085 ordinary tests passed with 6 skipped.
All 59 installed desktop tests, 13 import contracts and the pinned
icon catalog check passed.

- **M2-G13 Gallery header** (complete, 2026-12-21, `33efc9bf`). Gallery
  controls wrap below the caption strip. The installed gallery checks
  placement at catalog and minimum window sizes.
- **M2-G14 Volume badges and checksums** (complete, 2026-12-21, `421b0ea6`).
  Presets badge both label and serial. Locations badges only the serial.
  Volume serials and item detail checksums use monospace.
- **M2-G15 Active indicators** (complete, 2026-12-21, `41a580d3`). Plan
  and Presets use pinned Filled artwork for active settings.
- **M2-G16 Preset table** (complete, 2026-12-21, `ebd09ffd`, `fcc2ffb8`). Empty tables
  retain their five slots. Names wrap to two lines in 10rem. Source and
  Target stay in tooltips and accessible labels.

G13–G16 passed independent and integrated review.
At `ebd09ffd`, 10,085 ordinary tests passed with 6 skipped.
All 59 installed desktop checks passed. After the badge spacing and font
adjustment at `fcc2ffb8`, all five installed gallery and preset checks passed.

- **M2-G17 Calendar preview** (complete, 2026-12-21). The gallery exercises
  single dates and inclusive ranges with keyboard navigation, native
  continuous scrolling, first-day month labels, interruptible header
  jumps, optional date limits, circular days, connected
  hover and selection bands and explicit Apply.
  All four installed gallery checks and 330 focused frontend, design-token,
  wheel, icon and gallery-support checks passed. History integration
  follows in G18.

- **M2-G18 History calendar** (complete, 2026-12-21). A single calendar
  offers Range, From, Through and Clear. Apply commits whole local dates.
  History keeps its ten calendar years, paging and existing bridge. All
  344 focused tests and five installed History and gallery checks passed.

- **M2-G19 History and Data controls** (complete, 2026-12-21). Filter by a bounded set
  of activities before cursor paging across the web bridge, service,
  workflow and History reader. Keep single-kind and CLI reads, date bounds,
  stale reply handling and existing page destinations. Use Until, ISO
  dates and centered icon controls. Both installed journeys passed.
  Ordinary tests passed except one parallel mid-copy restore refusal.
  Both interrupted restore cases passed serially. The cause is unknown.

- **M2-G20 Gallery layout** (complete, 2026-12-21). Responsive grids
  use the page width for states and icons. Legacy lists remain offscreen
  for diagnostics. The inventory joins section overlap checks. All four
  installed checks passed after [BUG-0452](BUGS.md#bug-0452).

- **M2-G21 Setup selectors** (complete, 2026-12-22). Editable Setup has its own Sync
  and Integrity selector. Title selectors align with work cards. Setup,
  task shell and 18 frame checks passed, including long status text.

- **M2-G22 Location search** (complete, 2026-12-22). Locations uses the review search
  control. The workflow matches recorded paths and volume identities
  before paging, without an index or live probes. Reader, bridge and
  installed Data checks covered literal matches, prefixes and paging.
  The frontend probe covered stale reads and selection reset. The path
  identity guard counts the two text-search expressions explicitly.
  Location actions still use reviewed ledger identities.

- **M2-G23 Inline progress** (complete, 2026-12-22). Inline copy and verification bars
  reuse the shared progress painter and reduced-motion rules. Row probes
  and installed execution and Integrity journeys passed.

- **M2-G24 Gallery controls** (complete, 2026-12-22). The gallery shows an interactive selector and calendars
  after the control matrix. Buttons keep their measured states in the
  preview. All four installed checks passed after
  [BUG-0453](BUGS.md#bug-0453).

### Segment S — Simplify The Desktop

- **Aim** (user direction, 2026-12-16). Decide each fact once. Remove
  competing decisions, redundant copies and the work needed to keep them
  in step. Splitting `app.js` into files with the same writable records
  would fail this segment.
- **Entry.** The integrated A and B foundations at `4bbb395f`. B was paused for S.
  Start with documentation and procedures, then migrate one real consumer
  with each owner. Delete the old route in the same outcome. Simplify its
  tests as it lands. S9 checks what remains across owners. If a proposed
  simplification requires weakening a preserved guarantee, stop that
  outcome for redesign under [SCOPE](procedures/SCOPE.md).
- **Amended** (user direction, 2026-12-16, after a plan review). S1 settles
  how known instances count, S2 enforces import direction, S3 starts with
  BUG-0399, S4 starts with the probe harness, S6 keeps B15's travel rule,
  and each row reports its size change. The [exit criteria](#test-simplification-and-exit)
  use the post-S4 Execute fix as the baseline for required reductions.
- **Preserve** reviewed scope and confirmation, bounded work and ingress,
  atomic publication and recording, exact task/session and effect identity,
  custody, truthful terminal and uncertain outcomes, recovery without
  replay, usable keyboard access and the user's deliberate edits. Existing
  hard walls, required gates and stop rules apply.
- **May change** (user direction). Incidental wording, transient notices,
  intermediate paints, refresh timing and equivalent focus or navigation
  details can change. Prefer dropping a stale hint or rereading on return
  over tracking every intermediate state. A difference that changes what
  the user approves, what happens, what they believe happened or how they
  can recover needs an explicit contract. Losing input or acting on a
  different target is substantive.
- **Non-goals.** [S29–S31](#database-file-cleanup) are the only additions
  to maintenance functionality. No other B features, new frontend stack,
  general state framework, wire redesign for its own sake, sync engine rewrite, CLI-wide conversion
  or sweep of BUGS or Set Aside. The existing B16 identity and B17 CLI
  owners stay. Use specific typed outcomes for affected operations where
  adapters need to distinguish effect, refusal and uncertainty.
- **Extended** (user direction, 2026-12-17). S1–S9 consolidate ownership.
  S10–S18 reconsider which behaviors need to exist. S9 keeps its checks
  and recorded baselines. The second pass starts from the integrated S9
  result, including review corrections.
- **Reopened** (user direction, 2026-12-18). The [first S18 close](#original-s18-close)
  stands for the integrated second pass. After B7 and B8, extend the same
  ownership principle to tests. Share repeated setup and check each
  decision at its owner. Keep independent checks of what each user sees.
- **Closed** again on 2026-12-18 after [S19–S22](#test-consolidation)
  and [renewed S18](#renewed-segment-close).
- **Reopened** (user direction, 2026-12-20). After B3a, B23, B3b and G1,
  [S23–S28](#maintenance-simplification) reduce the work of explaining
  maintenance failures. [S29–S31](#database-file-cleanup) cover rotation
  and user-directed cleanup separately.
- **Closed** on 2026-12-20 after [S23–S31](#maintenance-close).

Mechanism ledger (under [SCOPE](procedures/SCOPE.md#mechanism-ledger)).
Compare against A and the B ledger, including B5/B15 travel and
the gaps accepted at B13 closeout.

| Pause | Row | Mechanism | Area | Record | Acceptance test |
| --- | --- | --- | --- | --- | --- |
| carried through B | A13b, A13c | Copies of the same fact expire independently | execution and review | A's Verify waiver and pending-action residual | A13b closed in S4. A13c closed in S5 |
| 2026-12-17 | S9 | Native steps continue after the child reports failure | headed tests | BUG-0423 and BUG-0425 | Reviewed after the pause. A child failure during enumeration stops both picker steps |
| 2026-12-18 | S19 | Isolated test drivers stage incomplete module graphs | browser tests | S19 below | Reviewed shared staging before correction. Require the forced mismatch and instrumented settlement. |

The third S9 harness finding triggered the recurrence pause. The user
authorized the transport correction after independent design review.

| Consequence | Owner | Correction boundary |
| --- | --- | --- |
| A stale Close hides startup failure | Materials parent | Respect terminal child evidence before Close. Live failures still require cleanup. |
| Directory allocation changes block isolation | Snapshot reader (BUG-0424) | Compare directory entries and timestamps. Independent of child lifecycle. |
| Picker timeout hides a browser failure | Transport parent | Check the same immutable failure evidence during each dialog wait and after both picks. Keep the native owner and deadline checks. |

#### Documentation and procedures

- **M2-S1 Proportionate review** (complete, 2026-12-16, `6d520b16`).
  [SCOPE](procedures/SCOPE.md#recurrence-pause) owns counting and
  consequence-based acceptance. S3–S7 must list known instances at
  acceptance. Independent procedure review checked lost Execute delivery,
  Space changing scope, stale preset guidance and listed versus unlisted
  ledger siblings. Gates and parking retained. Product/tests/tools Δ 0/0/0.
- **M2-S2 Desktop responsibilities and import law** (complete, 2026-12-16).
  [Architecture §1.3](ARCHITECTURE.md#13-desktop-module-direction) owns
  direction. S4 removed one of the five temporary edges. S7 and S8
  retired the rest. [Ownership traces](INTERFACES.md#desktop-ownership-traces)
  now describe Execute → Verify, Close during read and late save
  in production. S2 itself made no production cutover. Frontend static and presets
  passed (318 tests), including shared-channel delivery. Adding a rail
  bridge import and removing the Settings edge each failed the direction
  assertion. Product/tests/tools Δ 0/+96/0.

#### Foundation changes

- **M2-S3 Execution admission and settlement** (complete, 2026-12-16).
  `371696a1` repaired the table paint measurement (BUG-0399).
  `3637bed0` unified direct
  and desktop selection admission (BUG-0405). `4231a095` completed joined
  starts, preserved receipt recovery and distinguished retryable Setup
  refusal (BUG-0406–0407). `4e7938fd` projected the service phase and
  original execution ID through Verify and release. The browser accepts
  that ID. A direct winner takes no task custody.
  - Independent review exercised both race winners, admission refusal,
    lost replies, recovery faults and copied-file Verify. The bridge
    round trip covered 128 tasks. Serial pytest passed 9,161 tests,
    with four Windows link privilege skips and 55 headed deselections.
    All 13 import contracts held.
    Product/tests/tools Δ +39/+385/0 against `8136c0bc`.
- **M2-S4 Task observations and command attempts** (complete, 2026-12-16).
  `e7b35034` moved affected probes to shell callbacks on unchanged
  product. `d5264a81` made task observations read-only, retired the
  status → render exception and closed A13b. Losing Execute's reply
  then moving to Verify settles the original attempt even with a busy
  or failed Plan read. The dialog retires without a forced read and
  Close follows current custody. A direct winner locks selection only.
  `4b0a309a` bound starts, controls, release recovery and Close to the task.
  Both reviews derive the Close hold. Reload preserves Pause and Plan
  again, and late replies cannot restore a removed child (BUG-0408–0411).
  - The browser and tooling gate passed 509 tests. Independent integrated
    review passed 539 overlapping checks across the shell and bridge. Serial
    pytest passed 9,163 tests with four Windows link privilege skips
    and 55 headed deselections. All 13 import contracts held.
    Product/tests/tools Δ +13/+300/+1 against `34250375`.
  - **After close** (user direction, 2026-12-16). `e3ee8c47` makes an
    unconfirmed Execute read the task list and settle from it (BUG-0412).
    Δ +21/+77/0 against `2c0baab8`.
- **M2-S5 Review reads and actions** (complete, 2026-12-16).
  `d89adbf2` derives review holds from command attempts and operations
  and permits exact cleanup after a fixed review result (BUG-0413).
  `c10d5064` retired the load slots and flags, preserved demand and
  search through refused Close, and restored initial measurement on
  both surfaces (BUG-0414–0415). A13c's lifetime tables are gone.
  Serial pytest passed 9,166 with four link privilege skips and 55
  headed deselections. All 13 import contracts held. Independent review
  passed 199 checks. The headed run passed 36, with 19 deferred to S9
  by the user. Product/tests/tools Δ −66/+128/−1 against `d58037e9`.
- **M2-S6 Table intent and reviewed selection** (complete, 2026-12-16,
  `68c7f0ab`, `40e18266`). Disabled or absent checkboxes keep scroll and
  Follow. Both pages use the admitted row and matching summary. A range
  conflict asks for a fresh highlight. Review found one combined case,
  a detached folder paged back in with a changed highlight. Space now
  declines before the click. Plan paging reconciles the pending receipt
  in either reply order. B15 travel, header and menu scope, native
  membership and bounded reads remain unchanged. See
  [BUG-0416](BUGS.md#bug-0416)–[0418](BUGS.md#bug-0418).
  Focused checks passed 1,042 with one deselected. Headed checks passed
  36 with the same 19 deferred at S9. Product/tests/tools Δ +15/+133/0.
- **M2-S7 Setup and preset actions** (complete, 2026-12-16,
  `cf6e2dff`, `4589babf`). The shared preset command owner isolates
  writes from subscribers and refresh. The card retains names per draft
  and kind. Only a current editor may receive effects. Folder checks
  retire guidance and guard Apply. A confirmed save survives blur
  rechecking a folder on the same unedited draft. Setup commands own
  choices and installation with Create. Closed
  [BUG-0400](BUGS.md#bug-0400), [0403](BUGS.md#bug-0403) and
  [0404](BUGS.md#bug-0404). No Settings card restoration or B20 Update.
  Passed 646 focused checks, with affected reruns including the 41 preset
  checks. Of 36 available headed cases, 35 passed initially. Presets
  exposed the lost confirmation. All six Setup, Presets and gallery
  journeys passed after correction. Product/tests/tools Δ −82/+175/0.
- **M2-S8 Shell cutover** (complete, 2026-12-16).
  `4394bc09` separated Settings drafts and theme recovery from controls.
  `e0ccd5d8`, `86d0b9cd` and `887f5122` gave Setup one batch and read
  owner. An unknown row no longer hides Check for a later submission.
  `7a548d51` put shared reads, Follow, publication and table demand in
  review commands and moved the timing hooks and negative controls.
  `06fc353c` moved task and startup decisions out of composition.
  `963fa1b3` kept listed, edited and closed children authoritative when
  Create replies arrive late. See [BUG-0419](BUGS.md#bug-0419)–[0421](BUGS.md#bug-0421).
  The installed graph now has no direction exceptions. The web and tooling
  gate passed 2,493 checks. The headed run passed 36 with 19 deferred
  at S9. Independent integrated review passed 904 checks.
  Product/tests/tools Δ +13/+170/+2 against `3eade581`.

#### Test simplification and exit

- **M2-S9 Test simplification and first pass close** (complete,
  2026-12-17). `0c2a5e64` replaced A13 and B13 source inventories with
  live review holds, notice changes and preset effects. Retained token
  fault tests, B4 and B15 controls and the independent checks for scope,
  replay, bounds, stale authority, terminal truth and recovery.
  `de721f06` paired Plan and Inventory races, including hidden reads,
  Verify, supersession and recovery in both reply orders. The A13c
  behavior stands. `8d71512b` retained exact recovery and parameter
  examples, checked wire errors against Python and pinned the two
  bridge comparisons directly. See [TESTS](TESTS.md#browser-witnesses).
  Product/tests/tools Δ +4/−492/0 against `25bb7d61`.
  - **Review corrections.** The Inventory app probe now ends Cancel with
    a fixed unknown result through the shared Integrity control handler.
    It checks custody, guidance, no Check or replay and terminal retirement
    alongside accepted Pause and superseded Resume. Of 140 cause codes,
    90 have default examples and 23 have wire checks. The remaining
    recovery instructions have exact expectations in page probes or the
    capacity fallback. Added exact examples for a refused scan, changed
    Plan details and restored view where panels checked substrings.
  - **Desktop checks.** The user deferred 18 frame cases and SH-G-2 on
    2026-12-16. All 55 passed across runs on 2026-12-17. At `68f8e39e`
    45 passed, five frame checks lost foreground and five shared a
    picker timeout. Reused the 31 outside frame and transport, including
    SH-G-2. All 18 frame and six transport checks passed together at
    `5bdf91d1` after the [picker correction](BUGS.md#bug-0425).
    This covers the preset fix `d6e57a88`, installed SH-G-6/7 and
    [BUG-0423](BUGS.md#bug-0423) and [0424](BUGS.md#bug-0424).
  - **Architecture first.** Rechecked the [three traces](INTERFACES.md#desktop-ownership-traces).
    Both Execute paths share `_freeze_execution` and `_settle_execution`.
    Check follows the attempt's recovery handle after notice replacement
    or removal. Both reviews derive Close from the task through
    `bindReview`. Neither requires a separate release notification.
    Preset installation checks the originating visit, revision and
    folders. A confirmed save still reports success after edits within
    the same visit. It cannot update a different editor.
  - **Verification.** At `8d71512b` the serial suite passed 9,119 checks.
    Four link tests skipped for Windows privileges and 55 headed cases
    were deselected. All 13 import contracts passed. Independent
    integrated review passed 162 checks. The affected Interfaces
    department passed 3,258 serial checks at `68f8e39e`. At `5bdf91d1`,
    86 focused checks passed serially and 3,259 Interfaces checks passed
    with eight workers. The closing browser and transport pass ran 511
    checks. All three affected cases passed again after the final probe edits.
  - **Size second** (user decision, 2026-12-16). At S9 exit require
    **both product below 101,125 and total below 367,964**. These are
    the counts at `f928dbc2`, including the Execute fix. Aim for
    **100,000 product and 362,000 total**. Both goals are advisory
    and may be missed without blocking exit. Each row reports its change without a quota.

    Count nonblank tracked lines at each revision with
    `git grep -c -I -E '[^[:space:]]' <rev> -- '*.py' '*.js' '*.mjs' '*.css' '*.html' '*.ps1' '*.spec' ':!evidence' ':!docs'`.
    Sum `namisync/`, `tests/` plus root `conftest.py`, and `tools/`.
    Include new implementation languages and relocated code on the
    same basis. Report the final integrated counts against both revisions
    so the full segment change remains visible.

    | Revision | Product | Tests | Tools | Total |
    | --- | ---: | ---: | ---: | ---: |
    | Segment entry `4bbb395f` (comparison only) | 101,052 | 240,259 | 23,528 | 364,839 |
    | After S4 and BUG-0412 `f928dbc2` (required baseline) | 101,125 | 241,254 | 25,585 | 367,964 |
    | S9 `8d71512b` | 101,005 | 241,281 | 25,586 | 367,872 |
    | After corrections `5bdf91d1` | 101,009 | 241,366 | 25,586 | 367,961 |
    | S9 close | 101,009 | 241,368 | 25,586 | 367,963 |
    | Change since segment entry | −43 | +1,109 | +2,058 | +3,124 |
    | Change since required baseline | −116 | +114 | +1 | −1 |

    Both required counts fell. The advisory goals were missed by
    1,009 product lines and 5,963 overall.

    Remove duplicated decisions and evidence. Preserve useful tests and
    readable code. No minification, compressed formatting, unrelated
    cuts or loss of coverage. If meeting the required reductions would
    take such cuts, keep B paused and bring the design back for decision.

#### Further simplification

Proposed on 2026-12-17 and amended the same day after a review against
the code (user direction). At acceptance each row names the promise being
retired, the effect on the user and the functions, state, transitions and
tests it will delete. It closes only when they are gone. Update the owning
contracts first. Keep the Segment S guarantees above. A file move or an
extra layer over the same decisions does not count as simplification.
The S14 investigation led to a separate implementation decision for the
shared removal token. The S15 decision is recorded below.

Across S10–S14 (`547da279` to `a438aa23`), nonblank product lines fell
by 130, tests grew by 143 and tools by 6, for a net increase of 19.
All 55 headed checks passed across runs. The ordinary suite needed a
focused Inventory rerun. A later Plan Review probe passed in isolation
after Node exited abnormally.

**Investigation standard for S14 and S15** (user direction, 2026-12-17).
For each difference, identify the user's loss, whether an ordinary action
could lead to a wrong or unsafe decision, the behavior's independent value,
which requirement could go and which implementation, test and recovery
obligations would disappear. Justify retained complexity on the same basis.
The user brought both investigations forward. Rechecked the original
`a425c223` desktop against `bba21382`. The drain, transport, Setup,
Inventory frontend and review matrix baseline passed 334 focused checks.
Alternatives are design assessments. Product, tests and tools Δ 0.

**Review effort** (user decision, 2026-12-17). Judge the consequence of
being wrong even within one component. A transient preset hint can have
one diff review without a separate integrated review by default. A hint
that misstates whether a save succeeded is an outcome claim. Execute
admission needs both independent diff and integrated review. Challenge
changed scope at the host and recover a lost admitted reply without replay.
No universal second round. The user will clarify procedures separately.
Keep [SCOPE](procedures/SCOPE.md#review-rounds) stops, [TESTS](TESTS.md)
gates and [CLOSEOUT](procedures/CLOSEOUT.md#review) dependency checks.

- **M2-S15 Desktop observation** (complete, 2026-12-17).
  **Selected C** after comparing A and a bounded C candidate against
  `75275191`. At 360 results/s a simulated two-second page stall left
  655 of 720 live outcomes missing under A and none under C. Stalling
  the host observer still produced a visible gap under both. B would
  keep the browser pressure that caused the first loss. See the
  [measurements and costs](PERFORMANCE.md#s15-transport-diagnostics).
  Keep ordered backend events, history, original-command recovery,
  dispatcher replay and subscriber limits 128/64, the custody ceiling
  and the installed timing limits. No change to sync or Follow policy.

  | Choice | What reaches the application | What the choice buys and costs |
  | --- | --- | --- |
  | A. Prior drain | Individual events and record, with a snapshot on the last applicable update or empty catch-up | No migration. Keeps two ways to infer phase and loss, partial application before callback failure and per-event invalidation. No identified user action requires the raw stream. |
  | B. Snapshot-driven application | One coherent observation per applicable delivery, including loss and terminal status. Ordered events still cross the bridge. | Removes partially delivered batches of page callbacks. A single callback can still fail. Keeps prefix admission, cursor, replay, transport validation and most timing tools. No wire saving. Reject a design that just repackages each event. |
  | C. Snapshot-driven transport | The same application facts from a repeatable read of current host state. No event stream to the browser. | Removes consuming reads and recovery caused by losing their replies. Can decouple live result capture from page stalls. Requires continuous host reduction, a new terminal handoff and replacement evidence. |

  The [4 KiB run](PERFORMANCE.md#integrated-direct-target-writes--2026-09-30)
  copied 1,000 files in a median 2.789 s. This supports the stress rate.
  Installed stall frequency remains unknown.

  **What the user would lose under B or C**

  | Difference | Consequence and decision | What can go and what still needs proof |
  | --- | --- | --- |
  | A already samples paths and percentages. B can keep that cadence. C may skip more Follow positions. | No identified action depends on seeing each. Keep current phase, active and latest settled subjects, pause/end status, responsive controls and inspectable results. Progress cannot establish success. | Drop application dispatch and window invalidation per item. Check one invalidation per affected delivery, including unchanged visible totals. Preserve bounded row reads, omission and inconsistent-progress warnings. No catch-up scroll requirement introduced here. |
  | A linked Verify can start and fail before the first item between observations. | A forced jump can disrupt reading, but staying on Sync can make a failed verification look like success. Keep the jump unless Sync itself clearly shows the outcome. | Keep entry evidence for early Integrity access and phase classification. In B derive it from admitted phase evidence, in C retain it during reduction. Never infer entry from a zero-item phase alone. |
  | Multiple gaps may give one warning. | Repeated resets have no independent value. Missing evidence must remain visible. An unchanged first missed sequence can conceal another loss and leave stale rows or Follow targets. | Drop per-Gap page branches. Invalidate once for affected observations, keep recorded bounds and uncertainty. Test a second loss with the same minimum and a recovered tail. A lost browser reply alone need not mean host evidence was lost. |
  | A transient Pause or Resume state may be skipped. | The page already receives capabilities by snapshot. Keep current controls and original command recovery. A return to Running cannot prove which command ran or justify another submission. | No transition animation or per-event command settlement. Test Pause then Resume all between reads with a delayed reply or armed Cancel. Retain dispatcher admission and command identity. |
  | Final status may wait for another read or a presentation retry. | Delay is preferable to a false success or lost result. Retain exact terminal evidence, differentiated outcomes and release only after successful presentation. | Never derive release from a lifecycle label, Terminal event or percentage. Test a lost final response, render failure, list adoption, Close and a lost release reply separately. |

  **Why keep the Verify switch for now?** In `plan_review.js` the Sync
  status card can say “Execution completed” while Integrity shows a
  verification error. Details alone are too easy to miss. Retiring the
  switch would remove the same-batch navigation expectation in
  `inventory_app_probe.mjs` but require a visible failure, mismatch or
  incomplete warning on Sync and access to the original result after
  release. Test that route without opening Details first. Keeping the
  switch needs one entry fact, not every phase event.

  **Implementation.** [The bridge](BRIDGE.md#task-observation-protocol)
  returns one immutable revision per read. The host retains Verify
  entry, counts losses and lifecycle changes, and repairs observation
  independently of any lost browser reply. The page can retire a
  Cancel confirmation across a Pause and Resume without treating
  progress as evidence that a command ran. A replaced session retires
  its own observation even with a delayed release ([BUG-0431](BUGS.md#bug-0431)).

  | Prior failure | What disappears with C | Replacement obligation and challenge |
  | --- | --- | --- |
  | A reply is lost after dequeue. Replay may itself encounter a Gap. | No browser sequence cursor, fresh replay request, event deduplication or re-observation to reconstruct that reply. Drop browser replay tests specific to this loss. | Drop a response, reread, then deliver the older one last. Reject wrong sessions and regressions. Preserve loss across missed reads and reveal stalled observation. Never retry a mutation as a read. |
  | A byte limit splits a prefix, a competing drain supersedes its owner or a callback fails midway. | No maximal-prefix staging, partial queue consumption, consuming-reader exclusion, wrapper loop or per-event cursor rollback. Delete those specific tests. | Bound the complete response, outstanding reads and wakeups. Fail malformed state before adoption. Challenge simultaneous readers, timeout, cancellation, no change, oversized result and failed render. Reapplying a version must not repeat navigation or commands. |
  | A slow browser fills the adapter queue and blocks reliable delivery. | Continuous reduction can remove the browser-facing queue, progress linger and collection timers. Moving the same drain loop to Python earns no such credit. | Stall the browser through completion. Verify bounded state, producer responsiveness, retained item evidence and terminal access. Host observer ejection or failure still needs detection, lifecycle repair and an honest Gap. |
  | Terminal delivery is coupled to a consumed record. | No terminal replay through an event prefix. A failed read cannot spend the result. | Keep the immutable record and any Terminal evidence until exact release. A separate release after successful presentation must identify the same terminal state. Exercise first attachment via list, repeated read, failed presentation and release/Close races. |

  **Scope and checks.** Host, bridge, task and review observation,
  direct consumers, fixtures, installed and custody drivers and contracts
  travel together. Against `75275191` the net nonblank reductions are
  992 product lines (400 target), 2,880 test lines and 159 tool lines.
  The [live checks](PERFORMANCE.md#live-checks) replace browser event
  timestamps and prefix witnesses with host order, loss, state custody
  and publication-to-display checks. `2f2fb526` passed the custody
  checks and installed journeys. The [timing renewal](../evidence/EV-0062/README.md)
  passed at `ba9815d`. EV-0054 remains historical.

  **Follow-up** (user direction, 2026-12-18). A review restored the
  [25 ms batching](PERFORMANCE.md#batched-snapshot-reads--2026-12-18) lost
  in the migration and made the page recover from a failed host
  subscription without a click ([BUG-0432](BUGS.md#bug-0432)). The
  [timing renewal](../evidence/EV-0063/README.md) passed at `d221bc78`.
  Ordinary updates measured 45 to 46 ms p95, against 6 ms before the hold.
  Windows timer ticks likely explain most of the excess over 25 ms. The
  user kept 25 ms ([reasons](PERFORMANCE.md#br-g-42-renewal-with-batching--2026-12-18)).

  **S10/S11.** Keep observation and recovery alive with neither review
  loaded. An observation revision cannot certify ledger freshness. Follow
  can use the latest target and invalidate on loss. Its scheduling policy
  remains S11's decision.
  The delayed-anchor shell probe already shows a moving target can
  prevent a jump while progress and evidence still refresh. Repeated
  misses could leave Follow stationary. Compare off-window attempts
  and actual landings during a small-file run before changing policy.
  Production frequency and the effect of sampling on landing rate
  remain unknown.

- **M2-S10 Cached lazy review loading** (complete, 2026-12-17). `105551a7` moved
  Plan selection and recovery to the task and retired old session outcomes
  independently ([BUG-0426](BUGS.md#bug-0426)). `e106b723` removed hidden
  refreshes, queued reasons and Plan-only continuation. Reopen only the
  visible page. Reuse confirmed stable windows, reread current evidence
  and details, preserve unsent searches, and gate scope while stale.
  The rail uses general wording. Session controls work through a failed
  Plan reload ([BUG-0427](BUGS.md#bug-0427)). Follow scheduling, travel,
  membership, admission policy and transport stayed separate.
  - **Checks.** All 333 browser and interaction checks, 42 Setup race
    cases, the loading fixture check and 13 installed private-desktop
    journeys passed. The installed rerun covered both scanner-busy
    failures after restoring Planning before publication. Independent
    diff review and 352 integrated checks covered a held search across return,
    release, Close, stale scope and original-command recovery.
    Product −110, tests +459, tools unchanged.
  - **Review follow-up.** [BUG-0430](BUGS.md#bug-0430) settles the
    selection notice across navigation and a changed revision. Removed
    the unused Execute notice fallback. Only the probe cleared an already
    loaded Plan, so it now switches tasks during refusal instead.
    All 220 frontend static and interaction cases passed, then 49 focused
    cases passed after the committed execution session correction.

- **M2-S11 Best-effort automatic Follow** (complete, 2026-12-17; `06043f66`).
  A busy gesture, foreground read or newer target drops the automatic
  jump. Removed the gesture-end callback and successor scheduling.
  Pause and terminal updates get one opportunity. Explicit Go, user
  override, active row, cadence, Gap and evidence reads remain independent.
  Diff review and 333 browser checks covered delayed targets and terminal
  truth. The loading check and 13 installed journeys passed. After fixing
  scroll override against a moving target, the two component paths, four
  shell token cases and five affected installed journeys passed again.
  Product −32, tests +188, tools unchanged.

- **M2-S12 Local travel and staged ranges** (complete, 2026-12-17; `eb0209a6`,
  `788fea4c`). Deleted four travel commands and the plain highlight
  mutation pump. Loaded steps are local. A bounded window commits an
  off-window step. Until then Space keeps the displayed scope. Only the
  staged revision authorizes host range marks. Held arrows defer detail
  reads. No transport, selection policy or admission changes.
  - **Checks.** 465 bridge and command checks, 377 browser and measurement
    checks, exact host membership and stale-scope tests, the loading
    fixture check and 13 installed journeys passed. Independent diff
    and integrated review covered Escape, changed Shift origins, detail
    readback and pending Space. The five affected installed journeys
    passed again after corrections. Product −19, tests −750, tools +6.

- **M2-S13 Preset feedback and advisory availability** (complete, 2026-12-17;
  `d4c94736`). Reuse availability by folder identity through unchanged
  reads and renames. Explicit Refresh or new locations check the bounded
  list. Listing reads do not wait for checks. Apply admits the clicked
  folders and installs the fresh options only in the unchanged draft.
  Recent pairs fill editable fields and check both. Replaced per-outcome
  scope rules with one editor lifetime ([BUG-0422](BUGS.md#bug-0422)).
  - **Checks.** 260 focused cases and six installed journeys passed.
    Independent diff and integrated review covered write outcomes, changed
    volumes and Apply. After coalescing repeated Refresh during a slow
    probe, 28 preset and token cases passed again. Product +6 (including
    the opaque folder key on summary and probe), tests +88, tools unchanged.
    The existing folder delay notice is [BUG-0428](BUGS.md#bug-0428).

- **M2-S14 Task creation and rail membership** (complete, 2026-12-17; `1d27d8b8` and `a438aa23`).
  A shared token now changes only at confirmed Close or authoritative
  omission. Reuse an exact listed child. For an unseen child after a
  removal or a mismatched Plan, reconcile against a fresh list. A failed
  read offers Retry task list without replaying creation or a batch start.
  Check clears the old Create warning on settlement
  ([BUG-0429](BUGS.md#bug-0429)).
  - **Investigation.** At `a425c223`, 37 focused Setup and host checks passed.
    Simulated command-module races needed no extra list at 127 removals,
    one for an untracked ID at 128. A child removed next stayed gone.
    Failed reconciliation silently left an unseen child off the rail.
    Edited, started, closing and closed batch children caused zero starts.
    A late Plan again preserved a listed Execute or Verify session.
    These are baseline observations, not measurements of the alternatives.

  | Difference the user would notice | Consequence and decision | Obligations removed or retained |
  | --- | --- | --- |
  | An unseen child appears later if another task closed while its reply was outstanding. A closed child may take a read to rule out. | Accept the delay. Instant classification of an unrelated closure has little value. Showing a ghost invites wasted edits. Reuse an exact listed child first. For an absent child after removal, require a fresh accepted list. | Drop `pendingCreations`, `watchCreation` sets, registration and cleanup, removal fan-out, saturation and the need to probe its threshold. Keep capacity tests, closed-child and interrupted-list races. |
  | Always waiting for a list would delay even an uncontested Create and every new batch shell. A failed list could strand a confirmed blank or prevent a pair starting. | Direct access to a newly created task and one-gesture batch completion have value even when listing fails. Keep receipt adoption when absence is unambiguous. Treat neither a failed list nor a late receipt as proof of membership after removal. | Always listing also deletes the fast path and its proof, but requires recovery on every creation. Today plain Create adds no list, Plan again normally lists after adoption and batch lists at the end. |
  | The child can be edited, started or closed before delivery. A late reply might otherwise replace edits, rewind Verify or pull the user away. | Keep the current object and later session for the same Plan request. Never rebind a mismatch. Preserve deliberate navigation. Automatic focus after the user has moved has no independent value. | Keep exact identity, draft, Close, origin and navigation checks. No queued navigation to replay after reconciliation. Hiding children until receipt would need host correlation and could hide a real occupied slot after reply loss. |
  | A changed or unconfirmed batch child stops that pair. | Keep automatic submission only for the same retained, unedited blank without a Close hold and with a live origin. Starting after an edit could apply different folders. Requiring manual starts for every child would defeat the batch. | Removing automatic starts would delete the handoff in `setup_commands.js` but lose the feature. Keep changed-child negative tests. Never resume a stopped pair on a later list. |
  | A confirmed creation may be missing from the rail. A lost receipt may leave the user unsure whether to create again. | Keep those cases distinct to avoid duplicates. On confirmation followed by list failure, say creation succeeded and membership is unknown. Offer a list retry. On lost delivery use Check when available, leave fixed uncertainty explicit. | No guessing from the newest task or replaying Create or Plan again. Keep original-result recovery and failed-list feedback. A list establishes membership only. |
  | The rail can show fewer than 128 tasks but still refuse creation. | Keep an honest capacity refusal. `task_lifecycle.py` counts reserved and retiring slots too. Inferring free slots from visible rows could prompt futile retries. | Keep host admission, refusal expiry and full-rail recovery. No second slot count or host membership revision. |

  **Checks.** Independent diff and integrated review, 29 focused browser
  cases and 13 host cases covered both removal routes, older lists,
  failed and superseded retries, advanced Verify, delayed Create,
  capacity and edited or closed children. Immediate Create preserves unrelated
  host feedback. Product +25 including visible list recovery, tests +158, tools unchanged.

  **Why keep a token?** The existing `taskMutation` also changes on list
  acceptance, session admission, terminal delivery and release. Reusing it
  would remove even the dedicated token but let an unrelated task
  finishing block a batch child on list failure. The capacity token also
  changes on failed admissions. The narrower trigger avoids both kinds
  of extra stalls. Recheck replacement identity at B9 and filtering
  at B10. Filtering must never count as removal.

**Closing rows** (user direction, 2026-12-18). S16 to S18 replace the single
open-ended S16 row. The speed changes landed before retirement and closure.

- **M2-S16 Test speed** (complete, 2026-12-18). `7b9d4ca9` keeps the
  wheel scan and checks the 43 mutations on small assets. Index support
  files once. Saturate a three-task real registry, retaining refusal,
  replay, receipt ownership and the independent 128 check. `9a8f78a0`
  shares suspended Job launch with private-desktop pytest. A trivial
  Node probe fell from 237 to 64 ms median (ten local samples per
  method after warm-up). Checked memory, output, timeout, temporary
  assets, configured executable lookup and detached descendant cleanup.

  **Parallel diagnosis.** With an isolated competing native volume
  lease held for 5.3 s, repeated Refresh and copied Verify both missed
  their five-second waits. Both passed with ten seconds. The original
  failures had no acquisition trace, so contention there is inferred.
  Independently delaying Gap by 50 ms exposed a premature overlay read.
  Wait for the actual sink before browsing. Both injections passed
  together. Keep native locks and all product settlement checks.

  **Ordinary runs at `9a8f78a0`.** Serial 521.38 s vs 670 s at
  `4bfb1366`. Three consecutive [12-worker runs](TESTS.md#4-ordinary-repository)
  took 103.72, 105.72 and 114.01 s. Each run passed 9,088 with five skips.
  The serial `--durations=0 --durations-min=3` list is fixed here,
  including the rounded 3.00 s case. Keep these costs by shared cause.

  | Cases | Reason |
  | --- | --- |
  | Integrity candidate wall, base execution receipt, scoped selection, heavy RECASE, both Inventory fixture/projection checks, large-folder selection | Smaller populations miss the actual row boundary, end-to-end scale, retained evidence or shared fixture construction. |
  | Installed wheel version setup, real CLI location commands | The session builds and installs once. Both console and module entry points need process isolation. |
  | Executed tasks leave Inventory capacity free, only closing an Inventory user frees capacity | Cross the production Inventory pool with real Sync receipts, then fill it with genuine Refresh receipts. |
  | Plan component, sort receipt and Plan fake-DOM failure | These drive the composed panel through real typing, cancellation and debounce before checking actions, sort or bounded failure output. |
  | Concurrent settings save | Repeated containment checks race a separate replacing writer. A shorter run reduces exposure to the transient deletion window. |

- **M2-S17 Test retirement** (complete, 2026-12-18, `3fa2e7ba`).
  [Use the product as the standard](TESTS.md#revising-tests). Frozen
  sets covered 415 distinct Python functions. Loosened 47, kept
  368 unchanged. Retired incidental assertions, no entire tests. Net
  −57 nonblank lines in tests. 2,388 web and loading cases passed.

  | Frozen group | Decision and surviving guarantee |
  | --- | --- |
  | 109 possible withdrawals | Five changed in other groups. No remaining test required withdrawn behavior. Keep hidden review recovery, explicit Go and cadence, staged ranges, preset admission, membership races, backend replay, host snapshot and loss checks. Other name matches concern unrelated snapshots, replay or layout. |
  | 123 source candidates | Loosen 13. Assert actual handler settlement, capacity, header behavior, timer and command composition, accessible state and authored interaction fills. Drop duplicate harness wording and selector pins. Check released nodes and module cache families without naming constants. Keep the other 110 for authority, architecture, packaged inputs, measurement and fault proof (including the isolated origin check), or because they read data rather than implementation. |
  | 203 private candidates in the five named files | Loosen 35 using list membership, original receipts, handler waits, selection, revision and window results. Keep 168 for private custody, capacity, teardown, ordering, fault injection and races public results cannot distinguish. |
  | Five review probes | Use composed readers and panel or rail callbacks. Two no longer patch the factory. Keep nine factory hooks across the other three for competing endpoint, detail, overlay, execution window, busy and Follow races. Shell access still drives loading, list and token races. |

  **Independent changes in fresh archives**, before `60f622ee`, after
  `3fa2e7ba`. No trial needed test repairs afterwards.

  | Change | Before | After |
  | --- | --- | --- |
  | Rename inner `requestReviewRead` to `beginReviewRead` | 18 failures and 105 shared setup errors across five probes and consumers. Unchanged control passed 146. | 146 passed |
  | Separate ordinary button hover from icon-button hover with the same fill | One selector punctuation failure | 16 passed |
  | Move search/text validation and byte limit from `visible_sequence.py` to a sibling | One private-name failure | 76 passed |

  A wrong hover fill and a retained sequence still failed the new checks.
  No new cases entered the frozen list.

  **Review follow-up** (user direction, 2026-12-18). Seven further
  harmless edits each broke a source-text test. One of the seven turned
  out to change behavior and is excluded below. Retired one whole test
  and 212 exact-code assertions in 12 tests of test and benchmark
  scripts. Kept what those tests forbid and the fault-injection proofs.
  The startup probe now covers an unconfirmed readiness reply and a
  message shown while starting. The task shell probe covers the Close
  tooltip and the work-area role. The button state check ignores CSS
  comments. Net −417 nonblank lines in tests including the startup
  probe. All 22 injected faults still fail
  the web tests and the six harmless edits pass. Ordinary suite: 9,089
  passed with 12 workers. Headed tests not run. The two large
  design-token tests were deferred to the next restyle.
  [S22](#test-consolidation) brought them forward.

#### Test consolidation

S19–S22 reduce the work needed to test another page and remove repeated
test code. Product behavior, public contracts and required gates stay fixed.

- **Entry.** Compare with `72960b0f` after GUI polish. Before editing each family,
  fix its exact cases, consumers and independent guarantees within the
  populations below. Check them before and after the change.
  Follow [TESTS](TESTS.md#revising-tests) and update the owning guidance
  before changing a testing convention.
- **Boundaries.** Each new shared helper ships with at least two real
  consumers and deletes their duplicate setup in the same change.
  Keep scenario inputs, actions and independent expectations visible.
  Preserve fault injection, containment, review and recovery evidence.
  If sharing would hide a material difference, keep that part local.
  No product changes, general test framework, repository-wide fixture or
  retirement sweep, or further pruning of harness tests. Keep S17's
  remaining prohibitions and fault proofs effective across moved code.
- **Size.** Use the [S9 method](#test-simplification-and-exit). Record
  each row's change and the net reduction for the round, counting
  helpers and relocated code. Set any estimate from the actual duplication
  at entry. No per-file quota or credit for formatting or lost coverage.

- **M2-S19 Browser probe setup** (complete, 2026-12-18, `cd11e77a`).
  The bulk app shows how to supply replies, advance observation and inspect
  the rail through shared slots and task helpers. Two revision streams
  give 1, 2 and 1. Both bridge probes use the shared event target and
  load the supplied module, including the timing variant. Plan and
  Inventory share tree operations. Focus, capture, scroll and clocks
  stay local. All 435 entry checks passed again with 146 additional
  consumers (581 total), including stale replies, fault injection, wire
  rejection and travel. Fresh review exercised eight checks. Tests −111.
  - **Recurrence pause.** Two missing imports in the first rerun, both
    before their witnesses. Unlike the A/B state lifetime and S9 input
    failures, these come from incomplete copies of test modules. Independent
    design review selected one sibling copy in `_frontend_test_support.py`.
    No runner or containment change.

    | Consequence | Driver | Common correction |
    | --- | --- | --- |
    | Forced identity error never reached | Frontend static | Stage the flat test module directory before appending the mismatch |
    | Bridge timing check never reached | Table loading | Same staging, load the exact transformed module argument |

- **M2-S20 Installed journey setup** (complete, 2026-12-18, `1ab2d0d7`).
  Presets, bulk rail, Inventory and execution review share launch, page
  attachment, settlement and cleanup. Each retains its inputs, captures
  and verdicts. Inventory keeps its JSON correction (`512c2210`).
  - **Result.** The four pairs share `_page_journey.py`. The parent
    checks interpreter and package paths against the installation and
    final evidence against process exit. Queued page callbacks stop on
    failure, including during Inventory diagnostics. Previously admitted
    work can finish. Presets still calls the production host directly.
    All 13 private-desktop checks passed at entry and after review,
    including the five affected cases (seven launches). Ordinary checks
    rose from 105 to 109 passing. Tests −114 including helpers. Unrelated History tooling
    (`45b74a5b`, +12) is outside the row.

- **M2-S21 Repeated decisions and near-copy tests** (complete, 2026-12-18, `cf449939`).
  `endedRunStatement` owns the Verify matrix. Rail text and tooltip,
  Inventory card and Details, linked Verify, dated results across sessions
  and live-to-terminal warnings retain independent surface checks.
  - **Result.** `review_status_probe.mjs` checks 20 Verify combinations
    and their error variants. Separate render cases include clearing both
    warnings and Details. Omitting recording when both axes degraded failed
    the direct case. Dropping card warnings alone passed that case and
    failed Inventory. The three partial exits and two terminal close
    exceptions have named IDs. Final-service reports and exceptions stay
    separate. All 739 checks passed before and after, including all eleven
    CLI files. The three affected checks and fault trials passed again
    after moving the clean render last. Tests −18, product and tools 0.

- **M2-S22 Design-token checks** (complete, 2026-12-18, `887b1a4b`). Changed only `test_sh_g_11_components_cover_controls_states_and_non_color_cues`
  and `test_sh_g_11_solid_controls_and_operation_filters_follow_tuned_states`
  in `test_design_tokens.py` and their directly used helpers.
  - **Scope.** Replace incidental selector spelling, grouping and
    declaration order with compact cases for semantic colors, contrast,
    state distinctions, focus and non-color cues. Use existing rendered
    gallery checks where they catch the same failure. Keep independent
    token provenance and forced-color coverage. No restyle or B14 work.
  - **Trials.** Separate hover rules, regrouped filter and task selectors,
    and reordered segment declarations passed. A pressed fill on icon hover
    failed even with the right rule in a comment. So did an empty mismatch
    cue, forced HighlightText on an input's border-only hover and a
    solid card fallback moved into forced colors alone. The gallery
    measures thumb centering, size and edge offsets for both toggle
    positions in five states.
  - **Result.** All 13 design-token tests passed before and after.
    The 13 private-desktop cases passed, including the four gallery
    cases. Tests −575, product and tools 0.

**Round size.** The [S9 count](#test-simplification-and-exit) includes
all shared support. Compared with `72960b0f`, tests went from 239,936
to 239,118 (−818). Product stayed at 100,357. The unrelated +12 in
tools brings the checkout total from 365,754 to 364,948.

#### Maintenance simplification

Start from G1 (`94c5eadd`). Apply [proportionate error handling](DEFENSE.md#33-proportionate-error-handling)
and [SCOPE](procedures/SCOPE.md#scope-and-completion). Before changing each
behavior, update its owning contract and identify the branches, state and
tests that can go. Remove them with the change. Keep the existing gates
for effects, recovery and compatibility. No general error framework,
new retry policy, B3c pruning, B22 work or sweep of database findings.

- **M2-S23 Database guidance** (complete, 2026-12-20, accepted 2026-12-20).
  [Desktop guidance](INTERFACES.md#database-guidance) leaves CLI explanations
  to Check. Restore keeps service lines and adds local context. Independent
  review caught task refusals dropping those lines. Selected-pair commands,
  startup, 4,015 interface tests and the installed Data journey passed after
  correcting a stale text expectation. Net −45 product, −33 tests.
  [BUG-0441](BUGS.md#bug-0441) remains deferred.
- **M2-S24 Advisory History recording** (complete, 2026-12-20, accepted
  2026-12-20). One [record](DATABASE.md#forget) covers Forget, Purge and
  confirmed Restore. Kept review and pre-write admission, removed the
  diagnostic after failure. JSON and exit differences remain. Of 5,459
  workflow and interface cases, 5,458 passed initially. The stale open
  desktop assertion passed with 56 other independent checks after migration.
  Net −65 product, +2 tests.
- **M2-S25 Forget and Purge commands** (complete, 2026-12-20, accepted
  2026-12-20). Shared [CLI](COMMANDLINE.md) flow and child checks keep
  distinct reviews, tokens and transactions. Direct commit calls preserve
  the error-owner check. 4,042 passed and one stale handler count was
  corrected. All 101 affected CLI tests then passed including both real
  transaction kills and crossed tokens. Net −124 product, −78 tests.
- **M2-S26 Incomplete maintenance runs** (complete, 2026-12-20, accepted
  2026-12-20). [History](HISTORY.md#incomplete-runs) reports unknown for
  unfinished Forget and Purge. Only Restore records after confirmation.
  Other location runs keep their path lookup. 6,224 passed, one skip.
  Independent CLI, workflow and History checks passed 255 cases including
  a killed Forget, later Forget and changed ledger instance.
  Net −62 product, −16 tests.
- **M2-S27 Desktop maintenance actions** (complete, 2026-12-20, accepted
  2026-12-20). [Locations and Database](DESKTOP_UI.md#locations-and-database)
  share confirmation and settlement. The original page keeps unseen
  results. Stale callbacks cannot commit. Integrated S29. 4,015 passed,
  then 23 frontend and API checks passed after changing comparison order
  to avoid an assignment check's false match. All three installed Data,
  History and close journeys passed again. Net −37 product, +3 tests.
- **M2-S28 Maintenance test consolidation** (complete, 2026-12-20,
  accepted 2026-12-20). Separated installed program discovery from
  diagnosis, retaining real commands for all three layouts. Shared
  CLI and lock setup. The independent matrix passed 181 cases. After
  tightening nonblank guidance, all 51 wording cases passed. In an
  isolated checkout of `01f418d9` with the new tests, rewording the
  unavailable hint passed. The guidance tests rejected swapping in the
  ledger path for History and changing preservation to deletion. The
  Data probe rejected partial recording shown as recorded and unknown
  Restore shown as successful. Net −58 tests.

**Integrated through S29.** S23–S28 landed as `b3bab0e7`, `7844a67d`,
`a4a42549`, `37b3e5d6`, `01f418d9` and `f5c7799f`. S29 was developed
from `b3bab0e7` as `2f308d5f` and cherry-picked as `f5a32202`.
Against `94c5eadd`, [S9 counting](#test-simplification-and-exit)
gives S23–S28 −333 product and −180 tests (−513 total). S29 adds 19
product and 31 tests. No tools or unrelated code delta. Integrated
109,350 product, 254,776 tests and 25,740 tools, 389,866 total (−463).
Ordinary 12-worker run 10,052 passed, six skipped (five link privilege,
one exFAT). All 13 import contracts passed.

#### Database file cleanup

S30 and S31 use G1's Database page, S27's action handling and the
[database owner's listing and claims](DATABASE.md#data-protection).
One confirmation selects one file. The owning database's exclusive
claim covers a fresh listing and identity check. No arbitrary paths,
bulk actions, integrity scans, automatic rotation changes or History
writes. Links, live databases and sidecars, update backups and replaced
sets stay protected. B3c retains its migration backup question.

- **M2-S29 Backup rotation after a clock change** (complete, 2026-12-20,
  accepted 2026-12-20). [Rotation](DATABASE.md#data-protection) uses
  disposable generations from names, retaining three by generation.
  No stored counter. Restore names the kept file. Legacy copies remain
  eligible below numbered copies. [BUG-0444](BUGS.md#bug-0444) reproduced
  and fixed. 2,524 passed, one symlink privilege skip. Independent checks
  passed 11 cases including rollback, equal times, exclusions and 9 to 10.
  Net +19 product, +31 tests.
- **M2-S30 Delete a selected backup** (complete, 2026-12-20, `7f17a75e`).
  Delete beside Restore identifies the database, file, date, size and
  loss of the recovery copy. Installed deletion and refresh passed.
  Tests covered cancel, pre-restore copies, same-name replacement, a
  protected custom database, refusal and lost replies. Independent review
  also exercised a rotated-away selection. Net +155 product, +106 tests.
- **M2-S31 Remove abandoned temporaries** (complete, 2026-12-20, `fb2f148a`).
  File details uses the same action for temporaries identified by Check.
  The installed confirmation and refreshed list passed. A live restore
  excluded deletion. Denied access left the list intact and the successful
  retry preserved the adjacent journal and lookalike. Net +25 product,
  +43 tests including the shared port assertion.

#### Maintenance close

- **M2-S18 Segment close** (complete, 2026-12-20). Reviewed `94c5eadd`
  through `fb2f148a`. The earlier closes below keep their own baselines.

  - **Guidance and recording.** Desktop guidance still targets the selected
    database pair. Check owns CLI diagnosis. Forget and Purge share CLI
    confirmation and result handling but keep distinct review tokens and
    transactions. Both adapters read the same advisory History result without
    a second diagnosis. History keeps the location lookup for other runs.
    An unfinished Forget or Purge remains unknown even if a later run ends.
    Only Restore begins recording after its effect is confirmed.
  - **Desktop actions.** Locations and Database share confirmation and
    settlement. A lost reply prompts a fresh read without replay. The tests
    still distinguish wrong command targets and false success from rewording.
    Rotation uses generation for order only. Individual deletion uses the
    listed file's identity under the owning claim. No bulk or update backup
    deletion was added.
  - **Size.** [S9 counts](#test-simplification-and-exit) include shared
    helpers. Per-row deltas are above. S23–S28 met both reduction targets.
    S29–S31 are reported separately. No unrelated code changed.

    | Scope | Product | Tests | Tools | Total |
    | --- | ---: | ---: | ---: | ---: |
    | G1 `94c5eadd` | 109,664 | 254,925 | 25,740 | 390,329 |
    | S23–S28 | −333 | −180 | 0 | −513 |
    | S29–S31 | +199 | +180 | 0 | +379 |
    | Integrated `fb2f148a` | 109,530 | 254,925 | 25,740 | 390,195 |
    | Net | −134 | 0 | 0 | −134 |

  - **Verification.** Serial ordinary suite 10,069 passed, six skipped
    (five link privilege cases and one exFAT case). All 13 import contracts and the installed
    Data, History and restore-on-close journeys passed.
  - **Outside S.** [BUG-0441](BUGS.md#bug-0441) remains deferred.
    [BUG-0445](BUGS.md#bug-0445) and [BUG-0446](BUGS.md#bug-0446)
    remain open. B3c and B22 stay on hold.

#### Renewed segment close

The 2026-12-18 close (`525f7fda`) reviewed `887b1a4b` after S19–S22.
  The [first close](#original-s18-close) covers S1–S17.

  **What B6 can reuse.** Mount the shell with `installTaskShell`, give each
  app its own `pageSnapshots()` stream and observe the rail through
  `observedRail`. Use `installed_page` and `PageRecorder` for the installed
  journey. Keep History's run and filter selection, cursor changes, stale
  replies, pruned or degraded content and paths-only Open in Setup checks
  with that page. The cost of adding it remains unmeasured.

  **Review.** One exhaustive family now checks B7's Verify statements
  across recording and audit outcomes. The rail, card, Details and Plan
  still need separate assertions because a renderer can lose a warning
  or retain it on the next run. Gesture timing and installed receipts
  vary by page. Independent review passed 162 focused cases and found
  no dependency on withdrawn behavior. Hidden read suppression, explicit
  Go, staged selection, late preset saves, Close and observation loss
  still have witnesses.
  The S19 staging controls reached the forced identity mismatch and
  transformed bridge settlement. No open S recurrence. The original
  residuals below and B7 follow-ups remain with their existing owners.

  **Checks.** Serial ordinary suite passed 9,125 in 565.95 s. Four link
  cases lacked privileges and one lacked exFAT. Of 55 deselected headed
  cases, reran six installed transport cases and the wheel smoke, all
  passing. Reused S22's 13 private-desktop passes including the gallery.
  Other headed checks were outside the affected paths. All 13 import
  contracts held. B7 changed live audit and snapshot wire v7, so
  [EV-0064](../evidence/EV-0064/README.md) renews both timing cases.

  **S17 trials.** In clean archives, renaming the review reader passed
  134 probe, fault and loading checks plus seven bulk, import and startup
  cases. Splitting hover rules passed all 13 token tests. A wrong icon
  hover fill failed only the intended state check even with the correct
  fill in a comment. Reuse the 76 search extraction passes because both
  the sequence module and its tests are unchanged.

  **Size.** [S9 method](#test-simplification-and-exit). The 25 changed
  test paths including shared support fell from 27,747 to 26,929
  (−818, 2.95%). S22 accounts for 575 lines. The other three rows
  saved 243 together. Keep the independent surface checks above.

  | Change | Product | Tests | Tools | Total |
  | --- | ---: | ---: | ---: | ---: |
  | First close `f04bec71` | 99,903 | 238,903 | 25,404 | 364,210 |
  | S17 follow-up `0d9e47d3` | 0 | −417 | 0 | −417 |
  | Setup admission `e0080200` | 0 | +27 | 0 | +27 |
  | B7 and B8 through `a68b30c8` | +368 | +1,317 | 0 | +1,685 |
  | History tooling `408304a6` during B | 0 | 0 | +57 | +57 |
  | GUI polish | +86 | +106 | 0 | +192 |
  | **Round entry `72960b0f`** | **100,357** | **239,936** | **25,461** | **365,754** |
  | S19–S22 | 0 | −818 | 0 | −818 |
  | History tooling `45b74a5b` during S | 0 | 0 | +12 | +12 |
  | **Renewed close** | **100,357** | **239,118** | **25,473** | **364,948** |
  | Since first close | +454 | +215 | +69 | +738 |

  Product and total are 768 and 3,016 lines below the required
  baselines and 357 and 2,948 above the advisory goals respectively.

#### Original S18 close

The first close on 2026-12-18 (`f04bec71`) reviewed the
  integrated source at `92af48a6` against the deletion commitments.
  Independent review found no remaining dependency on withdrawn behavior.

  | Row | Result and retained obligations |
  | --- | --- |
  | S10 | Yes. `requestReviewRead` admits only the visible surface. Hidden reviews can keep their last window, unsent input and a stale flag. No hidden refresh, queue of reasons or Plan continuation. The task keeps observation, controls, selection and original outcomes. A return rechecks evidence before scope actions. |
  | S11 | Yes. `queueReviewFollow` drops busy automatic ticks. A stale target cannot schedule a successor. The cadence samples new work. Explicit Go can still wait behind a viewport read. Neither requires gesture-end catch-up. |
  | S12 | Yes. `queueRowHighlight` changes local focus and retires the staged range on a landed plain step. Details may read later. A step outside the window waits for rows. Shift and Ctrl still need host membership. No plain mutation pump or relative travel commands. |
  | S13 | Yes. The folder key only reuses hints. Apply checks folders afresh, then checks the originating draft and choices. Recent pairs populate editable fields. A late save belongs to one editor visit. No per-answer scope table. |
  | S14 | Yes. Host admission owns slots. The rail accepts a matching creation receipt or listed identity. One removal token from `removeTask` covers Close and omission. After removal an unseen child needs a fresh list. No pending creation sets, removal fan-out or saturation threshold. |
  | S15 | Yes. `read_task_snapshot` returns the latest immutable state. The 25 ms hold coalesces ordinary updates and ends on urgent evidence. No browser prefix, cursor, event replay or item callbacks. Drain names remain on the observer, deadline and registry. Upstream replay repairs subscription loss. Presentation and exact release still have separate retries. |
  | S17 | All three independent changes passed without test repairs. Nine factory hooks remain for races, with fault and ownership checks retained. |

  **Ownership.** Rechecked [the S9 traces](INTERFACES.md#desktop-ownership-traces).
  Both Execute routes share `_freeze_execution` and `_settle_execution`.
  Verify preserves execution identity. Check follows the original attempt
  after a notice or view changes. Both reviews read Close through
  `bindReview`. Preset installation checks the same editor, draft and
  folders. Save confirmation can survive edits only inside that visit.

  **Verification.** Serial ordinary suite passed 9,088 in 518.12 s.
  Four link cases lacked Windows privileges and one lacked an exFAT
  volume. The 55 headed tests were deselected. All 13 import contracts
  passed. All 13 private-desktop journeys, six installed transport cases
  and the installed wheel smoke passed with batching and subscription recovery in place. This includes
  the changed launcher and both task-shell and execution review sizes.
  The ordinary suite covers the injected subscription fault and SH-G-8
  custody. Reuse [EV-0063](../evidence/EV-0063/README.md) for timing.
  Product, driver, checker and fixture are unchanged since `d221bc78`.
  The timing parent uses its own launcher. None of its imports from the
  shared native test helper changed. Unrelated native frame and host
  checks were outside this rerun.

  **Size.** [S9 method](#test-simplification-and-exit), nonblank tracked
  lines. Each change starts at the preceding row. Documentation-only
  closeout adds zero.

  | Through | Product | Tests | Tools | Total |
  | --- | ---: | ---: | ---: | ---: |
  | Integrated S9 `0ba8035f` | 101,009 | 241,368 | 25,586 | 367,963 |
  | S10 `e106b723` | −110 | +459 | 0 | +349 |
  | S11 `06043f66` | −32 | +188 | 0 | +156 |
  | S12 `788fea4c` | −19 | −750 | +6 | −763 |
  | S13 `d4c94736` | +6 | +88 | 0 | +94 |
  | S14 `a438aa23` | +25 | +158 | 0 | +183 |
  | S10 review correction `bbdf9c19` | −1 | +48 | 0 | +47 |
  | S15 transport `2f2fb526` | −992 | −2,880 | −159 | −4,031 |
  | Version provenance `2797257d` | 0 | +21 | +12 | +33 |
  | Plan board (unrelated) `b2fd852a` | 0 | +23 | +31 | +54 |
  | S15 batching and recovery `8d190c32` | +17 | +76 | 0 | +93 |
  | S15 sampler repair `d221bc78` | 0 | +51 | −2 | +49 |
  | S16 `9a8f78a0` | 0 | +110 | −70 | +40 |
  | S17 `3fa2e7ba` | 0 | −57 | 0 | −57 |
  | S18 checks and docs `92af48a6` | 0 | 0 | 0 | 0 |
  | **S18 total** | **99,903** | **238,903** | **25,404** | **364,210** |
  | Since S9 close | −1,106 | −2,465 | −182 | −3,753 |
  | Since required baseline `f928dbc2` | −1,222 | −2,351 | −181 | −3,754 |
  | Since segment entry `4bbb395f` | −1,149 | −1,356 | +1,876 | −629 |

  Both required limits passed. Product beat the advisory goal by 97.
  Total exceeded its advisory goal by 2,210. Keep the remaining checks
  for their guarantees. The table measures size. The behavior changes
  above establish simplification.

  **Residuals and recommendations.** No open S recurrence mechanism.
  S4 and S5 closed the carried ownership gaps. S7 covered the B13
  feedback gaps. S11 supersedes B15's gesture-end retry while preserving
  user override. S12 retains one painted travel origin. The S9 picker
  failure stop still applies. [BUG-0428](BUGS.md#bug-0428) stays open.
  Measure actual off-window Follow attempts and landings before changing
  policy. Revisit child identity at B9 and distinguish filtering from
  removal at B10. Keep the 25 ms hold. The copy study supports fewer
  reads and lower host CPU, with no demonstrated copy-speed gain.
  Recheck B6 against these owners before acceptance.

### Segment C — Work Survives The App

- **Aim:** tabs, reviewed plans, paused runs and the queue survive closing,
  crashes and restarts, and nothing acts on stale authority.
- **Entry:** the B8 contract, B9 and B10.
- **Exit:** launch restores by the recorded rules, the crash rules are tested,
  and `INTERRUPTED` has its first production use.
- **Non-goals:** scheduling; resuming anything that was running when the process died.

Checkpoints:

- **M2-C1 Recovery store and stored plans** (proposed). A separate SQLite store
  with one writer, reached through a core protocol that db implements. Commits
  settings and admitted bindings at admission and keeps reviewed plans with
  their selection and used mark; preflight checks the ledger instance. Consumer:
  reviewed plans restored after a restart; held and queued sessions are C4's
  (user decision, 2026-11-24). Depends on A3 and A5;
  B3's restore refusal extends to stored plans here. Closes on: restore after restart, a corrupt or mismatched store losing only
  tabs, and a used plan returning as needing attention.
  - **From M2-B8** (user, 2026-12-18): a stored plan records the ledger
    instance it was planned against, and loading it refuses a mismatch. C2
    does the same for paused continuations. No consequence is accepted,
    since neither store exists yet.
  - **Inherited from the Segment A consolidation review** (user direction,
    2026-12-03; design inputs for C1 and C2, no consequence accepted):
    - Adding a session kind edits about six places (runtime constants and
      prepare/open/settle, the audit observer, disk scheduling, the service's
      registry, per-kind deps). A per-kind descriptor gives it one owner.
    - Ledger-instance custody is held three ways: plans carry it in the
      request and commitment, execution in runtime memory
      (`LocalWorkflowRuntime._execution_ledger`), which cannot survive a
      restart, and integrity in its checkpoint. Stored plans and continuations
      need it carried in what they store.
    - What a scan could not see has four decoders (`unenumerated_directory_keys`,
      inventory's local-incompleteness and publication warnings, the planner),
      and the incomplete-scan destructive rule is written in both selection
      and preflight. The scanner should publish the coverage fact on its
      result for every consumer to read.
- **M2-C2 Paused continuations and crash rules** (proposed). Paused state saved
  once at pause and marked resuming before filesystem work; launch reads the
  most specific evidence first; interrupted runs offer Retry. Depends on C1 and
  B9. Closes on: process-kill tests at each mark, with no resumed run behind the files.
  - **From M2-B8** (user, 2026-12-18): a stored paused continuation
    records the ledger instance, including one bound only at its first
    recorder, and resume refuses a mismatch.
  - **From M2-B3c** ([BUG-0459](BUGS.md#bug-0459)): History item paging relies
    on a run's committed items never changing. Today no run can continue into
    a restored History. A run resumed after a restart must keep that true.
  - **Inherited from M2-A5** (deferred 2026-11-27, orchestrator decision):
    Resume all releases only `PAUSED` sessions, while single resume and the
    task snapshot's can resume also accept `INTERRUPTED`. When `INTERRUPTED`
    gets its first production use here, the rail's Resume all enablement and
    labels must agree with what Resume all releases.
  - **From Unowned** (user direction, 2026-12-13):
    - **Refused resume returning to paused** (user decision, 2026-11-27, at
      M2-A5's design). A resume refused at preflight, for a missing drive or a
      replaced ledger, ends the run `FAILED+RAN` with its partial counters and
      loses the continuation; under Resume all that can end every paused run on
      one unplugged drive. Accepted as an outcome. Returning a run refused for
      a transient cause to paused with its reason is desirable, not required;
      it changes workflow settlement and FEATURES' Resume Outcomes. A
      pre-run failure of a resumed session (custody, `open`, worker start) is
      now settled from its checkpoint through the registration's
      `settle_failed` ([BUG-0327](BUGS.md#bug-0327)); that settlement path can
      be reused when a refused or failed resume returns to paused instead.
- **M2-C4 Durable queue** (proposed). Held, pending and queued sessions survive
  closing, crashes and restarts from what the store records at admission and at
  each transition: the queue-owner lock and persisted holds under B8's contract;
  queued executions return held; CLI runs show as waiting. Depends on B8 and C1.
  Closes on: queued and held tasks come back held and in order after a close or
  a process kill, and none starts by itself.
- **M2-C3 Closing the app** (proposed). The close flow only: Close applies
  Pause all, confirms with counts and shows what it waits for; sign-out and
  shutdown pause best effort. It saves nothing of its own, since paused state
  is saved at pause (C2) and pending and held sessions at admission (C4) (user
  decision, 2026-11-24). Depends on B10, C2 and C4.
- **M2-C5 Lazy restore and lineage** (proposed). Light launch restore, the
  opening mark that prevents launch loops, and the History lineage link. Depends
  on C1 and B9. Closes on: a task killed while opening returning without its
  heavy data, and Task-Grouped History whole across replacements.

### Segment D — Look Before Syncing

- **Aim:** answer what exists where, what takes the space and how two places
  differ, without planning a sync. Part of late M2 (user decision, 2026-11-23):
  much of each page is GUI work over reads the backend already serves.
- **Entry:** A7, A8 and B9's Setup prefill. D may overlap C; restored D tasks
  keep only their paths once C5 lands.
- **Exit:** the Browse page with both cards, disk usage, the volume overview and
  shell actions.
- **Non-goals:** any mutation; ledger writes with the switch off; recents from
  read-only use.

Checkpoints:

- **M2-D1 Browse page and volume overview** (proposed). One page with the Browse
  and Storage cards, the volume list from A2's queries, and its tasks on the rail.
- **M2-D2 Disk usage view** (proposed). The Storage card's view; the open
  questions in its detail section are settled at its start. Depends on D1.
- **M2-D3 Comparison** (proposed). The merged comparison table over the
  planner's comparison as a pure function, the ledger switch, and Send to Sync.
  Depends on D1.
- **M2-D4 Shell actions** (proposed). Copy Path, Open in Explorer and Properties
  for rows on every page. Depends on A6b, not on D1–D3.

### Release

- **M2-R1 Release** (proposed). M2 ships as a release. Includes migration of
  real v0.1.0 data, proven on the fixture and rehearsed on a copy of the user's
  live databases, never on the live files, plus release evidence under
  [TOOLS](TOOLS.md). Depends on every accepted row that does not ride along.
  Closes on: the release gates and the migration rehearsal. Its release notes
  carry the warning that a v0.1.0 binary pointed at a migrated database shows
  its own reset guidance ([DATABASE](DATABASE.md#migration-limits)).

### Unowned

Deferred work that fits no row yet, under
[SCOPE](procedures/SCOPE.md#deferred-work). Reorganized on 2026-12-13 by user
direction: items moved into M2-B4, B5, B9, B10, B12, B14 and C2, and items the
user chose not to pursue moved to [Set Aside](#set-aside).

- **What a canceled check owes** (M2-B10d, user decision, 2026-12-25; a
  target, not accepted as final). A check canceled part way owes every file
  it had not judged, so Close finished tasks keeps a task whose card is gray
  and Finished, while pausing before the cancel owes nothing. Target: it owes
  only what it found wrong or could not read. Single Close always works.
- **Backups in `namisync check`** (M2-B23, 2026-12-20). `check` tells the user to restore a backup
  but does not list the maintenance backups beside the database, so the user has
  to find the file. The lister already returns them.
- **Restore at startup** (M2-B3b's design, user decision, 2026-12-20). The
  desktop refuses to start on a damaged database and cannot replace one it
  holds open, so recovery there is the command line's `restore`. A restore
  offered behind the startup notice, before either database opens, would
  cover it.
- **Close-time log errors** (M2-B1 checkpoint review, 2026-12-14; cause not
  investigated). Many desktop closes log
  `shutdown.status_render_failed exception_type=ObjectDisposedException` at
  ERROR, and pywebview warns "Failed to delete user data folder" on every
  close. Both appear in logs from before M2-B1.
- **Rail bulk journey flake** (M2-B1 and M2-B4 gate runs, 2026-12-14; cause
  not investigated). `test_task_rail_bulk_headed.py`'s Pause all journey
  sometimes times out at its "held" stage inside the full private-desktop run:
  the dispatched click never reaches the rail's handler (no "Pausing" state,
  no notice). It failed in 3 of about 12 full runs across `4b86a01a` and
  `bd40ee97`, passed 3 of 3 full runs on `829127f4` and 10 of 10 alone on
  both; the handler touches no navigation state.
- **Other headed sample flakes** (M2-B4 gate runs, 2026-12-14; causes not
  investigated). The forced-colors gallery run in the private-desktop journeys
  once failed three cases with `WinError 1400` when the harness posted
  WM_CLOSE to a window already gone (`_headed_native.py`; the child exited 0);
  the rerun passed. The Setup headed journey once reported
  `table_gallery_style` false, plausibly a pointer resting over a table row,
  and passed twice on rerun.
- **Inventory restore index unchecked** (M2-B15 D review, 2026-12-15).
  `inventory_review.js`'s `initialActive` takes the window's
  `anchor_visible_index` without checking that `anchor_node_id` is the
  active node, so a restored node not rendered in that window can carry
  another node's index until its row renders; Plan's `activeIndexIn` checks
  it. Pre-existing; not shown reachable.
- **A backup moved over the live ledger leaves no way forward** (M2-B21 O3
  review, 2026-12-19; pre-existing for current-version copies, reachable for
  v5 since O2). `ledger-is-backup` and `check`'s `is-backup` direct to
  `namisync restore ledger <backup file>`. When the user moved the backup in,
  so the live path is its only copy, the `-wal`/`-shm` a clean exit leaves
  beside it make restore refuse `backup-unavailable` ("Use a backup file
  NamiSync wrote, with nothing open on it", untrue here), and moving it aside
  hits `target-inconsistent` from the same sidecars. Refusing is safe, since
  whose state a stale `-wal` holds is ambiguous; the guidance is the gap.
  Copying the backup in, keeping the original, works.
- **Read-only commands misdirect during an upgrade** (M2-B21 checkpoint
  review, 2026-12-19; pre-existing; deferred by the user as confusing but
  harmless). `namisync recent` and other commands that take no claim, run
  while the desktop upgrades the databases, say they must be updated and
  to start NamiSync or run a sync or inventory once; following that is
  refused as in use or starts a second instance. They cannot see the
  upgrade in progress.
- **Small direction gaps around maintenance** (M2-B3a's reviews, 2026-12-20;
  minor). `check` cannot start when a `.claim` file is read-only; a folder in
  a `.claim` file's place is worded as a folder permission problem;
  `verify --run` beside a missing ledger advises creating one, which then
  refuses the run as an earlier ledger's; "Add the same options to any
  NamiSync command above" is printed when none was named. The first and last
  are from reading or one observation.
- **The architecture page trails the source** (M2-B3a, 2026-12-20).
  `tools/pages/architecture.py` still names ledger v5 in two texts and omits
  `locations`, `forget` and `purge`; for that page's next review.
- **History's Folders column hides folder names** (found at M2-B3a O5's
  corrections, 2026-12-19; pre-existing, display only). It cuts long paths
  at the end, so runs under one parent look alike. The Data page's table
  keeps the drive and the last folder visible; the same treatment fits.
- **Move-aware inventory** (M2-B3a, user, 2026-12-19; a product question
  outside B3). Purge destroys historical evidence on purpose and stays as it
  is; rename detection is one thing that evidence enables, and B3a accepts
  the loss with a warning. Whether Inventory should become more aware of
  moves is the longer-term question. Purge cannot judge moves from the
  ledger alone: move detection also needs an unambiguous correspondence,
  stable identities, link counts, a safe target-side move, and a target
  that may be offline.
- **Downgrade recovery** (M2-B21, user, 2026-12-19; after B3). Verify the
  procedure for returning to an older NamiSync: from v5 on, its migration
  backup is stamped, so the older version refuses it copied into place and
  recovery goes through that version's restore into a compatible
  destination.
- **Setup shows a raw OS error for a missing folder** (M2-B6 checkpoint
  review, 2026-12-19; pre-existing, surfaced by Open in Setup). A recorded
  source deleted since reads "Source: [WinError 2] The system cannot find the
  file specified: 'C:\\\\…'", with doubled backslashes and no next step.
- **A locked database is worded as an access problem** (M2-B6 checkpoint
  review, 2026-12-19; pre-existing). Admission raises its generic refusal,
  "could not be safely read… check access permissions", when another process
  holds the file exclusively, so the CLI and the desktop say to check access
  where waiting would do. The owner is database admission's lock
  classification. History's page no longer calls it "needs repair".
- **History's capacity refusal can go stale** (M2-B6 O3 review,
  2026-12-19). When Open in Setup is refused because every task slot is in
  use and a slot is then freed through the rail while History shows, the
  refusal stays until History's next read; the host line clears its own
  copy. Display only: the next press works.
- **Title selector position and styling** (M2-B4 hand checks, user,
  2026-12-14). The selector works as intended; the user would like its
  position and styling tweaked later.
- **Startup caption switch** (M2-B1 hand checks, user, 2026-12-14). With Mica,
  the window first shows the stock caption and about 0.35 s later the page
  extends into the caption area, because appearance lands Mica in pywebview's
  `before_load`, after the first navigation and so after the first show.
  The window size stays constant. Accepted, though the user would rather it
  were gone; removing it means landing the material, or showing the window,
  in a different order, which touches appearance's startup and the
  "extended only while Mica has landed" decision.
- **Inventory search returns to the top** (A6 GUI review, user decision
  2026-12-02). Each applied Inventory search returns the list to the top and
  clears Details (`changeInventoryView`, `app.js`); Plan keeps its anchor.
- **A13c review flow residuals** (found 2026-12-05 to 2026-12-06 at M2-A13c's
  steps and checkpoint review; recorded at the row's close, awaiting the
  user). The inferred ones are in Set Aside:
  - Pre-existing: a search typed during a move-destination reveal is lost if
    the user navigates away; a Plan invalidated read that fails while away is
    dropped (Inventory rereads); a session change during a Plan load leaves the
    old review until the next refresh; after a failed Reload view Plan shows
    review_unavailable where Inventory shows view_unavailable (U9); "Plan
    unavailable. Select the task to retry." is false for a task left on its
    Integrity pane.
  - While Settings stays open, a new execution's gap and counts on the rail
    wait for the return read; kept overlay demand after a failed Close is read
    on the next return, not at Close end.
  - If a read on selecting the task merges in place beside a window read
    whose reply is dropped, its message stays until the next selection. A
    Reload view deferred by a pending Close shows nothing until the Close ends
    (it used to show review_unavailable).
- **Test-suite residuals** (carried from the A11 handoff and found at the
  post-A12 review, 2026-11-30):
  - `test_copied_dispatcher_partial_pause_and_terminal_reconciliation[1-resume]`
    (`tests/interfaces/web/test_inventory_tasks.py`) is a pre-existing timing flake
    under load. Found at M2-A3: the module's copied-dispatcher pause, resume
    and cancel cases miss their fixed deadlines under heavy parallel load, also
    on the commit before A3's work ([EV-0045](../evidence/EV-0045/README.md)).
  - URI fixture encoding, cross-department filename collisions and misleading
    filenames were resolved in M2-A12 F1/F2 by user direction, 2026-12-01.

### Set Aside

Items the user chose not to pursue (2026-12-13, at the Segment B
reorganization). They are neither active scope nor deferred work, and no row
reviews them; they are kept for reference. Reviving one needs a user decision,
and it then moves to a row or to Unowned.

- **A location id typed from before a restore** (from M2-B12b's review; user
  decision, 2026-12-20, at M2-B3b's design). `verify --location-id` and
  `verify --run` read an id without holding the ledger until admission. The
  recorder refuses when the resolved folder's id differs from the one read,
  so what remains is an id the user noted before a restore, which no check
  can see.
- **Treegrid roles for review tables** (found at M2-A6's design,
  2026-11-28). Plan and Inventory rows are hierarchical and carry cells and
  selection, which ARIA models as `treegrid`; after M2-A6b both pages use
  `tree` with `treeitem` rows, whose cells are not announced as a grid.
  Narrator's behavior with `aria-activedescendant` in a treegrid under
  WebView2 is unverified, so the change needs a headed screen-reader check
  first.
- **Review list focus residuals** (found at M2-A6b's checkpoint review, user
  decision, 2026-11-29):
  - Enter on a focused row checkbox acts on the active row, which may be
    another row with a move pill. This is documented.
- **A6 GUI review residuals** (user decision, 2026-12-02, at M2-A6's
  close). The user's review covered the normal theme only, and window loading
  under fast scroll was accepted unchanged from v0.1.0
  ([EV-0050](../evidence/EV-0050/README.md)):
  - Each painted step now reads Details, 60 reads per 60-press hold (was
    17–32); user impact unmeasured.
- **A11 review residuals** (found at the 2026-12-02 review and its
  corrections; none blocking):
  - Inventory's app-published row replacement does not return focus to the
    list if a focused checkbox's row is gone (inferred unreachable while
    selection is blocked).
  - The execution-review harness keeps only the cleanup error's type name,
    and reports a KeyboardInterrupt after a child failure as an
    AssertionError. `controlInventoryIntegrity`'s `drainUnavailable` guard
    has no witness; the bridge refusal covers it.
- **A7 review residuals** (found at M2-A7's outcome and checkpoint reviews,
  2026-12-02; all older than A7 unless marked). User decision (2026-12-03):
  accepted as harmless, each left to whoever next changes its owner; the
  probe focus check was fixed (`485e659b`):
  - The batch remove button's tooltip reads "Remove queued pair" on a pending
    row whose label reads "Remove pending folder pair" (`setup.js`).
  - The Recent pairs table has no accessible name; the batch is "Pair
    creation results".
  - In the dark theme the pressed row color equals the zebra stripe, so
    pressing an even Recent row shows no change.
  - Setup rows are 56 px from the instance while the select and the table
    keep rem sizes; they agree only at a 16 px root font.
  - Chromium may make a Setup scroller a Tab stop when it holds no focusable
    row (all batch rows settled, or every recent pair disabled at a narrow
    width). Unverified.
  - New in A7: a duplicate `mapping_id` throws in the component and stops the
    Setup render; the recent query groups by mapping, so no trigger is known.
  - Setup tests do not catch stale text on a kept Recent row (paths, titles,
    label, availability marks).
- **Review chrome residual** (M2-A6a, user decision 2026-11-29). Plan
  reads "Unknown" for absent automatic verification or stored evidence in
  Details (`plan_review.js`). A11 covers the other seven recorded chrome
  items. This wording remains a low-priority nuisance.
- **Planner secondary costs** (user decision 2026-12-02: recorded, no row).
  After A9a and A9b the planner took 12.3 s and adoption 10 s at 100k/30k
  files, both about linear at that depth; per-step key and filter work grows
  with path depth, which deep target-only chains expose (Θ(h²) cleanup
  dependencies, unchanged from before A9). Profiles attribute the planner's remainder to
  about ten destination-assignment field checks per file, two plan
  fingerprints, `FilterSet.excludes` and parent walks
  ([PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02)).
- **Bridge retry policy unread** (found 2026-12-03 during the cleanup after
  Segment A; awaiting the user). `bridge.js` declares a retry rule per
  command in `COMMAND_POLICY_JSON` but no code reads it; each wrapper
  hand-writes its retry, and all agree except `readiness_echo`, whose retry
  lives in `app.js` `finishStartup` as [BRIDGE](BRIDGE.md) documents.
  Driving the wrappers from the policy needs a decision for that command.
- **Browser validator admits running without progress** (found 2026-11-29 at
  M2-A10's checkpoint review; not fixed, since no consumer is harmed). The
  browser's v5 validator admits a running or pausing snapshot with no
  progress, which the server never emits.
- **A13c review flow residuals, inferred** (found 2026-12-05 to 2026-12-06):
  - `continuePendingClose` clears only Plan's pending "close" (inferred
    harmless).
  - `retainReviewOutcome` sets pending "outcome" without an action check
    (inferred unreachable, since Close is blocked meanwhile).
  - A selection change in flight on the same review can later clear a merged
    refusal message (inferred).
  - After an Inventory view change fails while away, a return read that also
    fails may leave view_pending beside view_unavailable (inferred,
    unwitnessed).
- **A13 witness gaps** (recorded at M2-A13b step 11 and M2-A13c; no probe
  kills them, on base and candidate alike):
  - A13c: most single guard conjuncts (17 of 24 single-conjunct mutants
    survived at step 2) and background refreshes; execution detail starting
    under a pending execution control; the window lease's `windowRequest`
    conjunct, the Inventory invalidation conjunct on session adoption, the
    owner conjunct on Plan's "changed" settlement and a message on a changed
    Plan reply; the older-session half of the Plan first-read gate.
  - A13b token renews, some since rewritten by M2-A13c: both renews in
    `switchTaskPane`, the `closeRetainedTask` fallback renew and the
    `inventoryForeground` navigation compare; the Plan close and execution
    control action renews, `cancelPlanViewport`, and the `changePlanView`,
    `revealPlanMoveDestination` and Execute Follow renews; the Plan load renew
    (only the table-loading anchor notices it), the Inventory close retire and
    the table read owner's cancel renew.

### Workspace Holds

Kept outside Git until the user decides or the named closeout releases them:

- Fixtures awaiting the user: `M:\NamiSyncA8` (384 files, 52 MB, seed
  20261127) and `J:\NamiSyncSpike\stop-latency` (read only; M2-A2).
- `build\venv-cp313-old`, the old 3.13 venv, until the user clears it.
- The M2-A2 prototype may still be open from `build/m2-a2-maximized/probe.py`.
  Close it normally before clearing that workspace.
- Codex-sandbox `build/` residue needs elevated cleanup. A3 review scratch is
  under `build/a3-review-25/` and `build/a3-fix-review/`. The read-only
  assessment's witnesses before A11 are under `build/checkpoint-review-9042449b/`;
  `build/history/` holds two pre-existing HTML files.
- Keep: `F:\NamiSyncExecutorBenchSource`,
  `H:\test_dir`, `dist/v0.1.0/` and `build/inventory-cold/`.
- `evidence/EV-0045` scripts run only at their recorded revision (`880c3ad7`).

### Ride-Alongs And Later

Ride-alongs never block M2. In priority order:

1. The performance items come first. They do not fit the thesis and are not
   easy, but they touch the backend and recording stack M2 already opens, so
   later they could be harder or costlier: Verification open lookahead; Small-file
   copy batching, after A3 because grouped commits move when a writer's claim
   ends, with settlement rules that C2 must accept; Unbuffered source reads.
2. The rest, unordered (user decision, 2026-11-21): Native Fluent overlay
   scrollbars, costed by M2-B2's spike and not pursued unless the user
   accepts a row (the Custom title bar became M2-B1 and
   M2-B4 by user direction, 2026-12-13); Recent locations, which stay ledger-owned (M2-B13, 2026-12-14); Verify-only
   batches; Drag-and-drop Setup, after A2's drop spike; Easier exclusions;
   Progress chart; Completion notification, as a user-enabled setting after
   A2's spike; Specific I/O errors; Session cleanup;
   Command-result retention, the lasting capacity fix that also allows D's
   in-task snapshots; drive-type notices and estimates, after A8, with A8's
   quiet advisory for a disk key that cannot be read.

Checksum adoption stays unassigned; it needs A3, and its Browse home needs D3.
Later: MCP adapter (postponed, after B12); Hydration-proof scanning (postponed,
low priority); Scheduling (beyond M2).

**Former M2-B20** (user decision, 2026-12-23). Both outcomes are deferred
beyond Segment B with no later checkpoint assigned. Reconsider each
independently if the user brings it back.

- **Replacing a paused run** (from B9d and A5; user decision,
  2026-12-23, replacing the paused-run decision of 2026-11-20). No M2 row
  needs the predecessor wait, the typed hold reason, the narrowed release
  check or a cancel deadline. Until then a paused run is stopped before
  its setup changes. No later checkpoint is assigned.
- **Replace a held or queued commitment in one step** (from B9d; user
  decision, 2026-12-24). Target behaviour, unowned and opportunistic: Edit
  setup or Retry on a commitment that never started confirms the loss on
  submit, cancels it and replaces the task, keeping the commitment until
  the new setup is accepted. M2 ships the two-step path: Cancel execution,
  then Retry or Edit setup. The one-step form needs a dispatcher cancel
  limited to sessions that never started and a start held across that
  cancel, which is the pattern B10a removed; its circumstances may be
  uncommon. Take it up only with work that already touches those owners.
- **Update a preset in place** (from B13b outcome 8, 2026-12-16).
  Until then, save changes under a new name. The proposed Update in
  Presets edit mode names the preset and confirms replacement of all
  folders and Sync options. Admit folders afresh, preserve row order,
  refuse a missing preset under the store mutex and probe again after
  saving. Recheck the runner and estimate at first use. Decide whether
  Setup and preset types must match and how rename and delete interact.
- **Continuous History scrolling** (from B6, 2026-12-19). Keep the
  accepted run and item pages meanwhile. A continuous list must retain
  bounded browser memory and correct traversal across pruning and restore.
  Decide how the scrollbar behaves as older pages load. Folder grouping
  of a run's items stays deferred with the windowed tree it needs.

## Feature Specification

Design review here is bounded (user decision, 2026-11-20). This plan
settles only contracts between features, safety and durability rules, and what
the user sees and what it means. Field shapes, mechanisms and exact wording are
decided in each segment's design, where implementation can still choose.
Remaining smaller issues get one triage pass: those that cross features or touch
safety are settled here, and the rest are deferred to the owning segment.

- **Execution retries.** Folded into Same-task retry: retrying a run is a fresh attempt. Retrying a reviewed subset of the same plan is dropped, because idempotent replanning after a partial run already yields only the remaining work for a small new review. Revisit only if rescanning large HDD trees measures as a real cost.
- **Verification retries.** A check is run again with the task's own Verify, Verify copied, Baseline or Rebaseline. It is a new integrity session in the same task and replaces no task, so Same-task retry's routing does not apply (user decision, 2026-12-23). It resolves the current selection, or the run's copied files, afresh; the old attempt's candidates and progress do not carry over (user decision, 2026-11-20). There is no separate action for the remaining files (user decision, 2026-12-23).
- **Same-task retry.** User decisions (2026-11-18, refined 2026-11-19). A retry is a fresh attempt: new scans, plan, review and sessions, with no selection, commitment or authorization carried over. To the user it happens in the same tab, as Inventory Refresh does.
  - **Model.** Retry and Edit setup create a fresh task. It takes the
    old task's rail position when the old task closes through ordinary
    Close. A late control for the closed task reports “already finished”.
    If routing keeps both tasks, explain why the old one remains.
    Keep “Plan again in a new task” as the explicit way to compare two
    setups (user decision, 2026-11-20). Durable recovery's lineage link
    keeps Task-Grouped History together across replacements.
  - **Where it runs.** Every result already says whether the attempt ran. An unrun attempt (a reviewed plan never started, an execution refused at preflight, a canceled scan or plan) changed no files and is rebuilt by planning again, so it always closes at admission.
    When an attempt ran and its audit degraded, Retry keeps the old task
    and the new task says why. The old page may hold the only complete
    per-item account ([HISTORY](HISTORY.md)). Manual and automatic pruning
    deliberately remove details. Neither blocks replacement on its own,
    and neither clears an audit degradation (user decision, 2026-12-23).
    While any outcome of the old attempt is unknown (lost updates, an unknown control or close result), no retry is offered, because it could overlap work whose result is not yet known. The user does not choose: one Retry, routed by these rules. Retry is offered after an attempt that ended abnormally, including a user cancel, because a repeat can change it; a mismatch is a finding of a run that ended normally (user decision, 2026-12-23). Plan again in a new task, which never closes the old one, stays as a secondary action for comparing two setups side by side.
  - **When the old task closes.** For ordinary replacement, close at
    admission of the new task's first session when routing allows it.
    Keep the old task while editing, awaiting a reply or after a refusal.
    Resolve an unknown reply through the existing recovery path. Retire
    the replaced plan before the new scan can produce one. No replacement
    waits on a predecessor in M2
    ([deferred](#ride-alongs-and-later)).
  - **Availability.** As built in M2 (B9a, B9b; user decision, 2026-12-23), Edit setup is offered once the task's latest session has ended, and a paused run is stopped before its setup changes. The rest of this item, on replacing a paused run through a predecessor wait, is [deferred](#ride-alongs-and-later) and kept as the earlier design. Edit setup is offered while no session of the task is running, pausing or canceling: on finished, paused and held tasks. Otherwise it is disabled with guidance (“Pause or stop the run to change its setup”); scans and plans cannot pause, and use Stop. Opening the draft has no side effect: NamiSync never pauses a run because a form opened. For a paused run (user decision, 2026-11-20): the new task's session is admitted waiting on its predecessor (Session progress and hold reason), so a refused start still costs nothing; then the paused run is canceled. No user action releases that wait: not Resume, Resume all or a relaunch. When the cancel settles, its terminal is recorded in History, the new session becomes an ordinary pending session and the old task closes under the routing above. If the cancel fails, its outcome is unknown or it passes its deadline, the new pending session is canceled instead, which affects no files, and the old task stays. The same applies when the paused run is waiting to resume. The two runs never overlap. An old task retained for degraded audit is terminal. Replacing a held or queued committed execution is intended: it was unrun, so it closes at admission like any unrun attempt, after Edit setup's confirmation, and History keeps its admission record (FEATURES' Queue Discard Audit).
  - **Confirmation and notice.** Admission happens server-side after submit, so any confirmation is on submit, and only when something would be lost: when the old task is not safe to close (Task rail batch actions), such as a paused run that could still resume, a reviewed plan whose selection a new plan does not carry, or a held or queued committed execution. Otherwise the new task shows a quiet notice (“Replaced the previous attempt”) with the “Previous run” link when the old attempt ran.
  - **Full rail** (B9b; user decision, 2026-12-23). Reserve the last of A9's 128 task
    slots for replacement. At 0–126 occupied slots, admit ordinary starts
    and replacements. At 127 only a replacement can take a new slot.
    At 128 refuse both until a slot is released. This includes the case
    where both tasks stay after a degraded audit or a failed close.
    Existing tasks can still use their own slots. The rule is a threshold
    on TaskLifecycle's one slot count, with no reservation counter. The
    page uses the host's refusal and must not infer
    room from visible rows. Keep the 304 start-response bound. Explain
    the reserved slot on an ordinary refusal at 127.
  - **Back.** The Edit setup draft is page state on the old tab; nothing exists server-side until submit, and the old review stays intact behind it. Back means leaving the draft, or returning after a refused start. After admission there is no back: stopping the new scan leaves a canceled task, and the user edits Setup again from there. An attempt that ran is reached from the new task's “Previous run” link into History.
  - **Dependencies.** The History page, only for attempts that ran, since the app would be closing their only GUI view. Editing Setup before starting needs nothing from History.
  - **Batch actions.** Each task has at most one live session. Controls
    target that session. Filter groups and batch eligibility follow task
    status. For example, a plan awaiting review has no live session and
    still needs the user's decision.
- **Edit setup.** Opportunistic, bundled with Same-task retry. Opens a new Setup draft in the same tab, prefilled from the task, so the user can adjust some settings before planning. Nothing is reverted: the draft becomes a new task that replaces the old one at admission, under Same-task retry's rules. Settings are already available: every started plan task keeps a frozen Setup snapshot with the complete options, including filters and the linked-verification choice, in the editable form's shape, even when canceled before an artifact exists. Paths need work: the snapshot keeps only display text and a `location_id`, and the reviewed volume binding lives only in the plan artifact, which a canceled scan or plan never produces. Display text is not authority after drive-letter reassignment ([BUGS](BUGS.md#bug-0167)), and admission by `location_id` fails for locations never executed, which is exactly the first-setup case. The task therefore keeps its admitted bindings on its own process-live record. As built (B9a, B9b): the read-only `edit_setup` command resolves them server-side through the preset owner into ordinary choice slots, with the existing offline, ambiguous and changed states, and `replace_task` starts the draft or repeats the kept setup; inventory roots work the same way. Plan again stays a separate action that opens a new task.
- **Verification open lookahead.** Investigate bounded concurrent first opens within automatic post-copy Verify before changing scheduling. Current serial fresh-file measurements do not establish a concurrency benefit. Preserve ordered classification/recording, honest native readback, bounded handle/buffer ownership and full worker settlement on control; review earlier observation and sharing-lock timing explicitly. Keep Execute→Verify sequential unless a separate workflow redesign is accepted. [PERFORMANCE](PERFORMANCE.md#verification-overlap-scope) owns the scope investigation. This proposal is not implementation authorization.
- **Session cleanup.** Let users explicitly clean up NamiSync-owned session temporary files and trash. Holding volume custody shows that nothing is using the volume now, not that a saved run has given up its artifacts (user decision, 2026-11-20). Cleanup therefore touches only artifacts of runs whose History record is terminal. Artifacts of paused, held, unknown or unrecorded runs are kept and counted (“Kept 3 folders from runs that haven't finished”). Pruned runs keep their summary, so their terminal status survives pruning, and the rule holds before and after Durable work. `.synctrash/<run-id>` is the artifact that clearly needs this. M1's preflight temp recovery already deletes other runs' temps in the touched target folders ([EXECUTOR](EXECUTOR.md)); that stays safe under durable pause only if a paused run owns no temps, which M1's pause at an operation boundary suggests but the design must confirm.
- **Small-file copy batching.** Design grouped parent-directory flushes and grouped ledger commits together. Preserve durability before acknowledging an item, and define how to settle published files after interruption, pause, cancellation or retry. The historical measured-volume saving for directory flushes alone was about 0.22 ms per 4 KiB file. [PERFORMANCE](PERFORMANCE.md) owns the measurement.
- **Unbuffered source reads.** Compare with buffered sequential reads on controlled cold-source workloads; implement only if end-to-end throughput or cache-pressure benefits justify it. Preserve small-file behavior, source admission, exact tail/hash semantics and bounded buffers; reconcile source/target alignment and capability fallback. M1 keeps buffered reads: its repeated-source results and standalone probes do not establish an integrated cold-read gain. [PERFORMANCE](PERFORMANCE.md) owns those observations.
- **Specific I/O errors.** Explain filesystem failures with specific typed causes beyond the generic `IO_ERROR` classification.
- **Hydration-proof scanning.** Postponed, low priority (user decision, 2026-11-20); moved here from [SCANNER](SCANNER.md). The stronger guarantee is that scanning downloads no file content bytes from any cloud provider. Scans already request metadata only and do not trigger OneDrive rehydration in ordinary cases, but directory listing, extra metadata reads and other providers are not covered, and the recall advisory makes no such claim. The study defines the boundary as no file-content hydration attributable to scan access, separately from namespace population and network traffic. It evaluates a metadata-only, no-recall backend across root and ancestor admission, scoped observations, identity fallback and folder mounts, preserving errors, identity, sharing and containment, and verifies online, partially local, local, recall-on-open, virtual-directory, failure and changing-residency cases with provider fetch evidence as well as allocation observations. Adding the no-recall flag to single calls is not partial hardening worth doing alone: it would not cover enumeration, and no recall by scan has been observed. See Microsoft's [attribute definitions](https://learn.microsoft.com/windows/win32/fileio/file-attribute-constants) and [placeholder guidance](https://learn.microsoft.com/windows-hardware/drivers/ifs/placeholders_guidance).
- **Durable task recovery.** Preserve tasks and recoverable session state across application closure or restart. User decisions (2026-11-20):
  - **Recovery store.** A separate SQLite database, the protected recovery-store contract [ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) requires. Only the single-instance desktop process writes it. It commits each task's settings and admitted bindings at admission, and records later state transitions as they happen, so holds come back held. It also keeps every reviewed plan, committed or not, with the user's selection, so closing the app loses no review work (user decision, 2026-11-20). Startup reconciliation and the preflight that always runs before the executor acts detect a stale plan. The dispatcher reaches the store through a core protocol that db implements, as with the recorder. A corrupt store or a schema mismatch is rejected; that loses tabs and queue, never evidence, which History keeps.
  - **Paused executions.** A paused execution's continuation (plan, selection, per-operation status, published copy evidence and, during linked Verify, its candidates and progress; [ARCHITECTURE](ARCHITECTURE.md#25-workflow-continuation)) is saved once when it pauses, never per file, and resumes after a restart through the ordinary resume preflight. Resuming keeps linked post-copy verification for files copied before the pause, which Retry's new attempt would not cover. An unstarted execution's continuation is its plan with nothing done, so stored plans and paused state share one versioned format with a bounded check on load. A rejected or mismatched continuation, or a run that crashed while running, comes back interrupted, and Retry continues from there. Before filesystem work resumes, the saved paused state is marked resuming rather than deleted, and it is removed when the run settles (user decision, 2026-11-20); a stored reviewed plan is likewise marked used before execution's first effect. Otherwise a crash after resuming would leave a paused state, or a ready plan, that is behind the files.
  - **Crash, process kill and power loss** (user decisions, 2026-11-20). M1 already keeps files and the ledger never wrong, only behind: the executor flushes file data before publishing, the databases keep SQLite's durable default, custody accepts a mutex abandoned by a dead process, and orphaned temp files are removed. M2's new records each need a launch rule. The rule throughout is that work that was running when the process died is planned again and never resumed; only a deliberate pause resumes. Launch reads the most specific evidence first (user decision, 2026-11-21): the recovery store explains a run before History's missing terminal does, because every valid paused run also has no terminal.
    - A paused state still marked paused: resumable, after the ledger-instance check (Database maintenance gate).
    - A paused state marked resuming, or a stored plan marked used: needs attention with an unknown outcome, offering Retry.
    - A History run with no terminal is only the fallback: it means interrupted, as above, only when nothing in the recovery store explains it, as when the run has no saved record or the store was rejected or lost.
    - Nothing can still be running for an interrupted run once its process is gone, so Same-task retry's unknown-outcome guard, which protects against overlapping live work, does not block Retry. A run counts as interrupted only once its writer is shown to be gone, never merely because the desktop launched: a CLI run may still be writing.
    - A replacement still waiting on its predecessor: dropped; the old task's saved state wins.
    - A restore or migration cut short: each swap is all or nothing, so launch finds either the old database or the new one.

    Process kill and power loss behave alike. Only Windows sign-out and shutdown get the best-effort save under Closing the app.
  - **Launch.** Nothing runs at launch. A committed execution that was queued when the app closed comes back held, as held ones do. Scans, including Browse comparisons, do not start at launch or when the user switches to their tab: a restored task whose content came from a scan shows that it has not been scanned since the restart, with a Scan button. This replaced FEATURES' [Queue Launch Policy](FEATURES.md) CLI flag, reconciled at M2-B8 (2026-12-18).
  - **Closing the app.** Today a window close cancels every session and closes only after they settle, without saying so ([DISPATCHER](DISPATCHER.md)). Instead, a close attempt while anything is running reuses Stop all's path: it immediately applies Pause all, then asks for confirmation with counts. On regret nothing further happens, and everything stays paused or held. On confirm, paused and pending sessions keep what the recovery store already holds for them (paused state saved at pause, pending sessions recorded at admission; user decision, 2026-11-24), everything else (running scans and plans) is canceled as today, and the window closes once all have settled, showing what it is waiting for (“Closing: waiting for 3 tasks to stop”). Saved sessions are not canceled. With nothing running, close saves and closes without asking. Windows sign-out and shutdown, including Windows Update restarts (user decision, 2026-11-20), allow no dialog and kill the app after a short grace period: NamiSync pauses and saves what it can in that time, and anything unsettled comes back interrupted. Nothing more can be done there.
  - **Bindings.** On relaunch, Edit setup re-resolves the stored bindings into its existing offline, ambiguous and changed states. Stored bindings are evidence for a new admission, never authority ([BUGS](BUGS.md#bug-0167)). A removable drive that comes back under a different letter is matched by volume identity, never by the letter; one that cannot be matched shows as offline or changed (user decision, 2026-11-20).
  - **Lazy restore.** Launch restores only the light parts: rail tabs, state, paths, settings and pointers. A task's heavy data loads when its tab opens. Before loading it, the store records that the task is opening, and clears that after success. A task whose record is still set at the next launch comes back without its heavy data and says NamiSync closed while opening it, with Open anyway and Close; other tasks restore normally. A process killed for memory cannot clear the record, so one bad task cannot cause a launch loop.
  - **Lineage.** Each task records the task it replaced, under Same-task retry. History holds the link, so Task-Grouped History survives losing the recovery store; the store only refers to it. Every attempt is linked, including attempts that never ran.
- **Command-result retention independent of task lifetime.** Allow routine repeated inventory Refresh, acknowledge and restore without eventually requiring task closure to reclaim command capacity. Since M2-A9 the desktop shares 48 retained inventory command entries (Refresh, integrity, visibility) across tasks, while task starts and executions hold at most two per task; task-owned entries survive until Close, so a long-lived inventory task can exhaust inventory capacity for other tasks too. Design bounded retirement of settled results while preserving unresolved original-outcome recovery and preventing retired commands from executing again. Coordinate adapter replay and application receipt ownership; increasing the cap alone does not resolve the lifetime issue. The M1 limit and clean refusal remain unchanged until this design is accepted. Since BUG-0376 (M2-B12 checkpoint), the service's visibility receipt is the only barrier against a replayed visibility id applying a no-op or stale row, since the ledger stores no receipt for them; retiring it needs a tombstone or another guard that keeps a retired id from reaching the ledger again.
- **Durable queue.** Retain queued work across application restarts. The contract (ownership, holds and waits, never creating or repeating an entry, launch and CLI waits) moved to [ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership) and [DISPATCHER](DISPATCHER.md#holds-and-waits) at M2-B8 (2026-12-18), reconciling FEATURES' Queue Launch Policy and WORKFLOWS' replay rule. Still here: everything in the queue is visible and acted on without distinction, so a task created this session and a durable task inherited from an earlier run both look like pending sessions to Pause all, Stop all and the rail (user decision, 2026-11-18).

  This is a precaution: nothing in M1 starts execution or verification without a confirmation behind it (post-copy Verify runs inside the execution session's continuation), and no planned design requires an exception. Scheduled, conditional and recurring runs are deferred beyond M2 (see Scheduling); any later design must fit these rules or be an explicit, separately reviewed exception.
- **Session progress and hold reason.** User decisions (2026-11-20). A session's lifecycle state alone stood in for two other facts, which produced three gaps: a replacement's hold that Resume could release, a paused run waiting in pending to resume that Pause all, closing the app or Edit setup could take for never started and discard, and a saved paused state left behind the files after a crash. Each session therefore also carries:
  - **Progress:** none, a saved continuation, or unknown.
  - **Hold reason:** none, held by the user (Pause all), or waiting on a predecessor (Same-task retry's Edit setup on a paused run).

  The server derives can pause, can stop and safe to close (Task rail batch actions), and Pause all, Stop all, closing the app and Edit setup classify sessions, from progress and hold reason, never from the state name. A paused execution waiting for custody to resume keeps its continuation: Pause all returns it to paused, not held; closing the app saves it as paused; Edit setup treats it as a paused run; and it is not safe to close. Resume and Resume all release only user holds, and a relaunch restores them as held; only the predecessor's settlement ends a wait on it, and the predecessor's cancel has a deadline after which it counts as unknown. A durable claim that the next effect would make false is withdrawn before that effect (Durable task recovery's resuming and used marks). This includes the new edge from `PENDING` to held that Pause all needs, so it is one core contract change in `namisync/core/session.py`, and the foundation for Same-task retry, Task rail batch actions and Durable work.
- **Completion notification.** Investigate in M2 and deliver opportunistically; it implements FEATURES' [Completion Notification](FEATURES.md). NamiSync has no toasts or tray today. Windows toasts for an unpackaged portable app likely need registration (a Start menu shortcut carrying the AppUserModelID, or Windows App SDK registration), which conflicts with the current no-shortcut, no-registry stance ([INTERFACES](INTERFACES.md)); a spike confirms the requirement and the stance is a user decision. Taskbar flash and taskbar progress need no registration and are the cheaper signal while the app is open.
  - **Spike result** (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `notify/`). For an unregistered AUMID, with or without a process AUMID, `CreateToastNotifier` and `Show()` succeed, the notifier reports Enabled and Windows keeps the toast in that AUMID's history across processes. A short-lived per-user `AppUserModelId` registry key (user-approved, removed afterwards) behaves the same at the API level. In a watched test with Do Not Disturb off, the user saw no banner for the unregistered AUMID. A banner did appear for a control under Windows PowerShell's registered AUMID and for the registry-only registration. So toasts need a registration, and a per-user `HKCU\Software\Classes\AppUserModelId\<id>` key with a display name is enough without any shortcut; the user's decision on it follows. Taskbar progress (`ITaskbarList3`, all states S_OK) and `FlashWindowEx` work for an unregistered window at the call level. Clicking a toast after the app has exited still needs a COM activator or a shortcut's launch arguments.
  - **Registration** (user decision, 2026-11-24). The user chooses. A Settings item turns toasts on and writes the per-user key; turning them off removes the key, and the user can do that at any time from the app. With toasts off, NamiSync writes nothing to the registry and still uses taskbar flash and progress. Accepted residual: deleting the portable app while toasts are on leaves the key behind. A note in the release instructions and a CLI equivalent are welcome but cannot guarantee removal either, so the in-app control is the commitment. Delivery reconciles INTERFACES' no-registry stance and FEATURES' Completion Notification.
- **Scheduling.** User decision (2026-11-19): deferred beyond M2, kept as an available future feature. A reviewed plan scheduled for later is usually refused by drift by the time it runs; a conditional run (“when this disk appears”) needs preauthorizing an unreviewed plan; recurring runs need a process that outlives the window, starts itself or lives in the tray. A planning-only reminder avoids all three, because planning changes nothing and still ends in review. Its smallest form needs no scheduler: show how long ago each recent pair or preset last synced, and let presets carry an optional “remind after N days” checked at launch and while the app runs. Due pairs are highlighted; plan tasks are not created unasked.
- **Native Fluent overlay scrollbars.** Integrate WebView2's environment option through the Windows host when the backend work is justified. The current pywebview path needs coordinated startup, early navigation/HTML-loading and rendering-test changes; retain the CSS approximation for M1.
  - **Spike result** (M2-B2, 2026-12-13; [EV-0055](../evidence/EV-0055/README.md)). On pywebview 6.2.1 (WebView2 SDK 1.0.3856.49) and runtime 158.0.4370.61, `CoreWebView2EnvironmentOptions.ScrollBarStyle = FluentOverlay` exists, but pywebview's WinForms creation properties cannot carry it, so using it means replacing pywebview's `EnsureCoreWebView2Async(None)` with a host-built environment (about a dozen lines, tried only as a prototype monkeypatch). The runtime implements it as `--enable-features=OverlayScrollbar`, and the same argument works without a patch through the process-wide `WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS` variable. The runtime merges that variable with pywebview's own arguments, and a feature both enabled and disabled ends up disabled, so an inherited value can cancel either route; NamiSync neither reads nor clears inherited `WEBVIEW2_*` variables today, which the one-user supported environment ([DEFENSE §2.1](DEFENSE.md#21-supported-environment-and-trusted-computing-base)) covers. With overlay on, default scrollers and `scrollbar-gutter: stable` reserve 0 px instead of 15 px, but any element styled with `::-webkit-scrollbar` keeps a classic 10 px bar, so nothing changes until the M1 approximation goes. Adoption therefore means deleting that approximation (`components.css`), retiring `--scrollbar-size` and the thumb tokens, restoring the 24 px inline-end shell padding, giving the headed test hosts the same startup switch, and rewriting the width, gutter and thumb-hover assertions in the static, shell, gallery, Setup and task-shell tests. Header and body gutters both collapse to 0, so columns stay aligned, but the overlay thumb would paint over the last column and the sticky header. Hover expansion, the overlay over a sticky header and a real high-contrast theme were not observed.
- **Verify-only batches.** Batch standalone verification directories. The current Setup runner admits source/target pairs; extending it to single-directory tasks belongs with a reviewed M2 Setup change.
- **Disk usage view.** Answer “what exists here, and what is taking up space?” for a folder or volume, including target capacity shortfalls and `.synctrash` growth. It is the Storage card's view on the Browse page: an icicle navigator beside a flat one-level table of logical sizes, built from a retained directory-aggregate tree and a listing-only walk. It is read-only, makes no ledger writes, and has no mutation path. [Disk Usage View Detail](#disk-usage-view-detail) records the user's direction, constraints and remaining questions. It is not implementation authorization.
- **Volume overview.** User direction (2026-11-19): the Storage card shows something like Explorer's “This PC” below its path box. Each lettered volume shows its letter and label, space, disk type (SSD, HDD, optical, removable, network, RAM disk), connection (SATA, NVMe, USB, SAS, virtual) and filesystem. Space reads “120 GB free of 1 TB” beside a used-space bar in the progress bar's style, exposed as a meter rather than progress, with the warning color when nearly full. Reusing the progress bar also reuses its indeterminate animation while a drive is still being read, and while a disk usage scan is running. Clicking a row starts a volume-wide disk usage scan. It reads volume metadata only: no scan, no ledger.
  - **Sources.** Already read: `GetDriveTypeW` (drive class), `GetVolumeInformationW` (label, serial and filesystem; root authority keeps the label as evidence) and `shutil.disk_usage` (preflight keeps only free space, but total and used arrive with it). New: `GetLogicalDrives` for the list, and `IOCTL_STORAGE_QUERY_PROPERTY` on a volume handle opened without data access: the device property gives the bus type and removability, and the seek-penalty property separates HDD from SSD. Pulling these through is cheap; the rest is GUI work.
  - **Honest unknowns.** An optical drive without media shows “No disc”. A volume spanning several disks (Storage Spaces, dynamic volumes), or a driver that does not answer, shows “Unknown” rather than a guess. Scheduling treats unknown and USB disks as spinning (Physical-disk scheduling); the label shows only what Windows reports. RAM disks often report themselves as fixed disks and are labelled only when Windows says so.
  - **Bounds.** Each drive is queried independently, off the UI thread, with a deadline: a disconnected network mapping can block for seconds, so it shows “Not responding” while the others render. Network drives are listed, but Disk usage still refuses remote roots and says so. The list refreshes on open and on request.
  - **Spike.** Confirm the queries need no elevation, whether any of them spins up a sleeping HDD, and the per-drive deadline. Result (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `volume/`):
    - **No elevation needed.** Every source query, including zero-access opens of `\\.\X:` and `\\.\PhysicalDriveN` and both IOCTLs, works unelevated on all 12 lettered volumes. A removable drive with no media fails the path queries with error 21 and the seek-penalty IOCTL with error 1. So it shows "No disc" when GetDriveTypeW says removable or optical and GetVolumeInformationW fails with 21, and "Not ready" when a fixed drive returns 21.
    - **No spin-up.** A SATA HDD was put in standby with `openSeaChest` and left untouched for 45 s. Every query then answered in under 0.1 ms while an unbuffered read took 8.3 s to spin it up, so none of the queries wakes a sleeping SATA disk. A USB HDD behind a bridge never entered standby, so USB disks remain untested.
    - **Deadline.** Local queries take microseconds (worst single call 0.11 ms; 1.5 ms for a drive with no media), so 3 s per drive is ample. An unreachable network path blocks GetDriveTypeW, GetVolumeInformationW and GetDiskFreeSpaceExW for 13 s to over 120 s, and the call cannot be cancelled. Queries therefore run on daemon threads (a pool worker would hold process exit), with at most one outstanding query per drive and a late answer allowed to replace "Not responding".
    - **Disk type.** The seek-penalty property correctly separated the reference machine's HDDs (SATA, and one on USB) from its NVMe and USB SSDs. USB device strings name the bridge, not the media.
    - **Input to M2-A8.** Every volume on the reference machine has one extent, and no HDD carries two lettered partitions. A8's gate needs such a fixture to be created; the 4 GB `M:` beside `J:` on disk 0 was made for it.
- **New browse page.** User decisions (2026-11-19). One page with two cards:
  - **Browse card.** Answers “what exists in A and B, and how do they differ?” without planning a sync: a title, two path boxes and a row with the button and options, so it stays shorter than Sync's Setup. Difference means existence and metadata only: a file on one side only, a possibly modified version of the same file, or the same. Comparison data always comes from fresh scans, subject to the row limits. The verdict comes from the planner's own comparison, called as a pure function (user decision, 2026-11-20), so Browse never says “same” where Send to Sync would plan an update.
  - **Storage card.** A path box with Scan on one row, then the Volume overview. A path scans that folder; a volume row scans the whole volume (Disk usage view).
  - **Moving between them.** A folder shown on the Storage card can be compared with another on the same page. A comparison can send its paths to a new Sync task's Setup draft, the same prefill Edit setup uses; it never closes the Browse task.
  - **Tasks and pages** (user decision, 2026-11-20). Every started comparison or disk usage scan is a rail task, beside Sync and Integrity tasks, and counts toward the task bound. Pause all and Stop all treat a running one as a scan and leave a finished one alone. Open Browse and Storage tasks are restored after a restart; for them that means only their paths and the ledger switch, under Durable task recovery's Scan button. History and Data are not tasks: like Settings, they are mostly static pages, entered from the bottom of the rail above Settings (one shared entrance since M2-B4's decision, 2026-12-14).
  - **Ledger access.** An on/off switch on comparisons, off by default. Off, both scans stay in memory and the ledger is never touched. On, the two scans run as ordinary Inventory scans, so last-observed times, last-used paths, evidence status beside each file and checksum adoption come with them. There is no read-only ledger mode: showing evidence against a fresh scan needs Inventory's stale and missing reconciliation, which would be duplicated without its writes. Volume-wide disk usage scans never record.
  - **Row limits.** Display is allowed up to 150,000 rows with an advisory past 120,000: before the scan only when a count is known from a previous recorded scan, and during the scan when the count passes 120,000 (“approaching the limit; a narrower folder avoids a refusal”), without stopping it.
  - **Same disk.** Two scans on one spinning disk queue one after the other under Physical-disk scheduling.
  - **Navigation and new snapshots** (user decisions, 2026-11-22). Inside one snapshot, movement is free: Back, Forward and the breadcrumb move between focused folders of a tree already in memory, and nothing is rescanned. Browse home (the two cards, prefilled with the current paths) acts as the task's setup; Back from it without submitting returns to the current snapshot unchanged, as Edit setup's Back does. Submitting a new snapshot (a rescan, another folder, another volume or another comparison) replaces the task under Edit setup's model, invisibly and without confirmation, since only a rebuildable snapshot is lost. It is a replacement rather than a new session inside the task because each start holds a response slot until its task closes, so repeated glances in one tab would exhaust the slots; the in-task model becomes possible once Command-result retention lands. Each tab keeps one snapshot, released when the new scan is admitted. There is no Back across snapshots: it would either hold up to 150,000 rows per step or start long scans from one click. A canceled new scan leaves “Canceled: Rescan, or go back to Browse”. Two rules differ from Sync's, because stopping a read-only scan loses nothing: Browse home stays available while a scan runs, and submitting from it cancels that scan without confirmation, where Sync's Edit setup stays disabled while anything runs; and a restored task keeps only its paths, under the Scan button above.
  - **Comparison table** (user decisions, 2026-11-22). One merged tree table, not two side by side: two tables compare only when their rows line up, which already makes them one table with a gap, and the merged form needs no scroll syncing and fits Plan's shape through the shared review surface. Rows match by relative path. Columns: Name, Status, A size, B size, A modified, B modified. Status is Same, Differs, Only in A, Only in B, a file-versus-folder mismatch, a name differing only in case, or unreadable. It is a column because color cannot carry it alone, and folder rows show a count such as “3 differences”. A folder present on one side only is one row (“Only in A, 12,345 items”) whose contents appear when expanded. One-sided rows follow the active sort rather than collecting at the bottom; a Status filter (All, Differences, Only in A, Only in B) handles large one-sided sets. Checksums are not a column, since the verdict is the planner's metadata comparison: with the ledger switch on, the collapsible details pane says whether a pair's checksums agree or differ. Column order and row styling are layout choices that stay cheap to change at or after implementation.
  - **Sorting** (user decisions, 2026-11-21 and 2026-11-22). Every table on the page supports sorting, through the shared table component. Which columns sort depends on server and bridge support, as in Plan and Inventory today, where sizes sort and checksums do not. Disk usage's flat table ranks folders by their subtree total, which today's sibling sort cannot do ([What Exists Today](#what-exists-today)). Rows with no value in the sorted column, such as B size on an Only in A row, sort last in both directions.
  - **Snapshots and custody** (user decisions, 2026-11-20). Both cards show snapshots, so the filesystem can change under them; that is intended and harmless because they are read-only, and Rescan gives the current census. A comparison is a snapshot in full: nothing is read again until Rescan. Disk usage keeps only the folder tree and its totals, and lists the focused folder's files from disk, showing “Changed since scan” on a mismatch ([Size](#size)). Full walks, including a rescan of one folder's subtree, wait for volume custody. Listing one focused folder does not: it is a read-only glance bounded by the per-folder entry wall and a deadline, still admitted against the scanned root like any other read, and its drift is already reported. Waiting would hang a finished view for the length of an unrelated sync without preventing any harm. When the filesystem changes under a snapshot (user decisions, 2026-11-22), the view never follows a replaced path: every live listing goes through the scanned root's admission and descendant guards, so a folder replaced by a junction or a file is refused, not entered. It never mixes silently: snapshot totals and live names stay apart under “Changed since scan”. It never rescans by itself, since a rescan is a full walk under custody. It never strands the view: a missing, unreadable or refused folder, including a vanished Back target, keeps its snapshot sizes and shows “This folder no longer exists or can't be read” with Rescan and a way to the parent folder, never an error dialog or an endless spinner. Shell actions on vanished items say the item was not found. Comparisons read nothing live, so only their shell actions are affected, and Send to Sync rescans anyway.
- **Physical-disk scheduling.** User decisions (2026-11-19). Volume custody and the scheduler key on volume serial ([DISPATCHER](DISPATCHER.md#admission-and-volume-scheduling)), so two partitions of one HDD count as different disks and their sessions run at once, fighting over the drive head. That costs speed, not safety: each volume keeps its exclusive lock unchanged. Add a scheduling key per physical disk for spinning disks only, from `IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS`; a volume spanning several disks takes all of them, and SSD and NVMe sessions keep today's concurrency. Disk numbers change across restarts and device changes, including within one session, so they are never stored and are read again at every start attempt, fresh, resumed or restored (user decision, 2026-11-20). Whether a disk spins is stable per volume in practice but is re-read each time, because the query is cheap. User decisions (2026-11-20):
  - **Reading.** The scheduler needs the key before it decides to start a session, which is before preflight. Each session supplies a key-reading callback at admission, and the dispatcher calls it at each start attempt, just before custody, so the dispatcher stays domain-blind.
  - **Unreadable keys.** A volume whose disk extents cannot be read (RAM disks, encrypted containers, some virtual volumes) falls back to today's per-volume custody with a quiet advisory (“Couldn't tell which physical disk this is; it may share the disk with other work”). It is not refused: the key affects speed only, and volume custody still protects every volume.
  - **Spinning or not.** Whatever Windows does not answer, or answers unreliably, counts as spinning: a failed or unanswered seek-penalty query, and every USB disk regardless of what it reports, since many USB bridges do not pass the drive's rotation through. No guessing and no further checks. The worst a wrong answer does is serialize SSD work, thrash a disk or show a wrong label.
- **Drive-type awareness.** The same seek-penalty query, under Physical-disk scheduling's rule that unknown and USB disks count as spinning, informs scans elsewhere: a notice when a scan runs on a spinning disk, separate HDD and SSD time estimates, and possibly parallel folder listing on SSDs, only after measurement shows it helps. HDD scans stay serial.
- **Shell actions.** Copy Path, Open in Explorer and Properties for rows on every page, with optional click-through. Each action resolves a server-owned node id to a path on the host side; the browser never supplies path text. No file is ever launched, and NamiSync performs no mutation. On Plan, side-labelled Source and Target actions avoid an implicit side choice. Missing items keep only Copy Path and Open containing folder. [Shell Actions Detail](#shell-actions-detail) holds the policy and cost notes.
- **Checksum adoption.** Copy content evidence from one location to another for metadata-equal pairs (no-op pairs), so existing duplicate backups gain checksums without hashing. The next Verify confirms or mismatches them. Sync execution is the natural first home: each selected paired no-op already re-checks both live stats against the review and calls `record_noop` ([RECORDER](RECORDER.md)), so adoption would extend that recording as a reviewed, fingerprinted plan option, with the adoptable count shown in review. The Browse card is a second home when its ledger switch is on, behind a counted confirmation because it writes evidence, possibly in either direction. The origin's evidence must be current: its attested stats match its current observation and carry no invalidation. The receiving row must have no evidence; a different existing digest is never overwritten and is reported as disagreement. Recording uses the conditional primitive. Adopted evidence gets a new provenance naming its origin. It never advances `last_verified_at`, and the state stays unverified. Baseline skips it, so Verify is the check, and a later mismatch is labelled as differing from the adopted origin. The row then states what was observed (a metadata match plus the origin's evidence), not that target bytes were read, which preserves never-wrong-only-behind. Adoption may chain (user decision, 2026-11-20): evidence adopted from A into B may be adopted again from B into C, because metadata sameness is already the premise and each step stays unverified until Verify. The provenance names the original origin, the row whose bytes were actually read, plus how many adoption steps the evidence went through, never the intermediate row. Adoption rides on its pair's no-op (user decision, 2026-11-21): it is recorded only as part of a no-op that succeeded, so any filesystem failure or race that fails the no-op's checks (preflight, and the live-stat re-check against review) takes the adoption down with it. Plan and execution already largely enforce this. No change to adoption may relax, bypass or reinterpret those checks, or carry other changes in under them; in Browse, the same live-stat re-check is the prerequisite. Eligibility that changes after review (user decisions, 2026-11-21) covers only ledger evidence changing while the filesystem side still matches, and is rejected in both directions, because adoption acts only on what was reviewed or confirmed and only while it still holds. Each pair's evidence is checked again as it is written, through the conditional primitive: the origin's evidence is still current with the reviewed digest, and the receiving row still has no evidence. Any change skips that pair, including the receiving row gaining any checksum, same or different. A skip is not a failure, because adoption only adds evidence: the no-op is still recorded and the result says “12 adoptions skipped because evidence changed since review”. A pair that becomes eligible after review, such as an origin gaining a checksum, is never adopted, since the reviewed count and the fingerprint cover it. Disagreement found at review is still reported. Both homes call one workflow operation over the db layer's conditional primitive, so they cannot diverge: Browse re-checks live stats as execution already does, its counted confirmation plays review's role, and its write takes the Database maintenance gate's shared claim like any writer. A new `Provenance` value is a core, ledger and history contract change, carried by Schema migration's format versions; data epochs are dropped.
- **User-defined presets.** Create, customize and persist reusable sync pairs and inventory roots that otherwise populate Setup and use availability checks like ledger-derived recent pairs. Persistent records and bridge commands are new work; presets do not retain admission or execution authority. Presets live in a small db-owned config file of their own, beside `settings.json` and outside the ledger and History, with its own format, migration and backup (user direction, 2026-11-23). Whether Recent locations move into it is settled before presets go live (M2-B13).
- **Schema migration.** Delivered by M2-A3: the migration order, format constants, per-database metadata, the open rule, the ledger instance id and the never-reused-id rule with its inventory are now in [DATABASE → Schema Evolution](DATABASE.md#schema-evolution). What remains here is not A3's:
  - **Restore lineage.** Delivered by M2-A4 (user decisions, 2026-11-20 and 2026-11-25): a restored ledger gets a new instance id and keeps the backup's ancestry, and a run is current only inside that ancestor chain ([DATABASE → Ledger instance and ids](DATABASE.md#ledger-instance-and-ids)).
  - **Stale references fail cleanly.** History, recovery bindings and
    stored plans must never resolve a reused id to another record. History
    shows a forgotten location as such. B11 binds notes to History runs.

  Missing databases: delivered by M2-A4 ([DATABASE → One database missing](DATABASE.md#one-database-missing)); the History page's display of the boundary follows in B3. The old history is kept and never treated as describing the new ledger, and ledger records are never rebuilt from history. More history than ledger is acceptable, including after a ledger restore. Less history than ledger, after a History restore, is equivalent to History pruning, which the ledger already tolerates. Policy refinements with no open decision: an invalidating step for values that cannot be converted keeps observations and marks attestations unverified instead of resetting; `settings.json` and UI state carry their own versions; and a fixture database saved from every released version (today only v0.1.0) is migrated in tests.
- **Database maintenance gate.** Delivered by M2-A3: the owner, the cross-process mechanism, who holds the claim and what stays outside it are now in [DATABASE → Maintenance Claim](DATABASE.md#maintenance-claim). The earlier accepted residual, that the first migration is unprotected against processes released before the gate, is superseded: migration refuses while any process has either database open (M2-A3). M2-A4 delivered the instance check for plans held in memory and refusal at admission under maintenance. What remains here is for B8 (stored plans and paused continuations) and B3 (refusal that names waiting work):
  - **Waiting work.** Every plan, held in memory or stored, and every paused continuation records the ledger instance it was planned against, and preflight refuses a mismatch (user decisions, 2026-11-20 and 2026-11-24, the in-memory case from M2-A4). Because restore and archive-and-reset give the ledger a new instance id (Schema migration), work planned before them can never record against reused ids. On top of that, restore and archive-and-reset refuse while any reviewed plan, held or queued execution or paused run exists, and name them (“3 queued syncs were reviewed against the current ledger; stop them first”), so the user is not surprised later. The gate alone does not see this work because it is not writing.
  - Maintenance that touches files still takes volume custody through the dispatcher.
- **History page.** The desktop form of the [History Dialog](FEATURES.md) feature: a run list and paged run detail over the existing history readers, with an activity-kind filter, so inventory and later pages need no history page of their own. [INTERFACES](INTERFACES.md) SH-G-9 applies. User decisions (2026-11-19): History storage stays as it is. A reopened run is a static record page, not a revived task: it shows the summary and per-item outcomes it retains (history keeps outcomes, not the plan's review tree), and only the summary once detail retention prunes items. It offers no Retry. “Open in Setup” opens a new task's Setup draft with the run's paths entered as typed paths, admitted by the ordinary checks, and settings at the current defaults, which the page says. Run settings are not stored: storing them would need a schema change and compatibility rules for every later settings change, to save a few clicks. History is permanent, so it would carry those rules forever, unlike the recovery store, which may discard a mismatch. FEATURES' [Restorable Task Setup](FEATURES.md) is narrowed to paths when this design is accepted. Recording location ids for the paths stays negotiable; sync runs already share a `run_token` with the ledger's run row.
- **Task annotations** (M2-B11, 2026-12-23). In History run detail, a
  user can add, edit or remove one trimmed plain-text note of up to 256
  characters ([FEATURES](FEATURES.md)). The note belongs to the run even
  when its task is replaced. It survives both stages of item pruning.
  History backup and restore include notes. A History reset leaves them
  in the archive. Ledger restore or reset has no effect on them. Refuse
  a stale save or removal if the run is gone or the note has changed.
- **Locations and Database.** Location-level ledger management plus database maintenance, without per-record browsing. Each tracked location shows its row count, last scan and verified, unverified, stale, missing and acknowledged counts. Actions: purge acknowledged-missing rows, forget a location (with the sync pairings that use it), and the [Data Protection](DATABASE.md#data-protection) maintenance sessions: check, backup and restore, with history pruning's placement still open; archive-and-reset is on the command line only (user decision, 2026-12-20). Purging is irreversible evidence loss. User decisions (2026-11-19): it asks for confirmation in a modal with the count, like destructive confirmations; the modal need not offer a backup, since Backup is a separate action on Database. It deletes in one transaction under the ledger's exclusive claim, as forgetting does, and refuses while any run holds the ledger (user decision, 2026-12-19, replacing volume custody and batches). Forgetting is the user's explicit choice: a later scan that includes the folder records it again, and a preset's filters are the way to keep it out, since exclusions belong to one run. Forgetting is an immediate, non-restorable delete behind the same counted confirmation modal as purge, since it loses more evidence than a purge (user decisions, 2026-11-20); FEATURES' [Location Forgetting](FEATURES.md#data-protection) owns the product statement. History keeps referring to forgotten locations, by ids that are never reused (Schema migration). Maintenance sessions are not rail tasks: their progress shows on the Database page. Pause all leaves them alone, and a restore never stops mid-swap, so Stop all and closing the app wait for it (user decision, 2026-11-20). Reclaiming file space, purging and pruning take the Database maintenance gate. Restore returns the ledger to the backup's state (user decision, 2026-11-20): evidence the backup does not hold, including mismatches and missing files, is gone until the next scan or Verify finds it again, as with any restored file. The restored ledger gets a new instance id with a lineage link to the one it replaced (Schema migration), so History never resolves later runs against reused ids. That is behind, not wrong, because every attestation is a dated claim. Evidence is therefore shown with its date: Inventory's details already show Last observed and Last verified, which stays as is.
- **Recent locations.** Sync recents are a bounded ledger query (five each) over sync runs that started execution on active mappings; they are not a stored list and do not use history. History is the wrong source, because it stores path text instead of volume identity and has its own retention. Inventory roots have no ledger run row. To study: one ledger-owned last-used record per location and purpose (sync source or target, inventory root, browse), written only by runs, as FEATURES' Run-Derived Recent Locations requires. Planned pairs that never executed are not recorded (user decision, 2026-11-20): Durable task recovery already keeps their reviewed plans across restarts. It is a schema change, so it follows Schema migration. Read-only use of the Browse page (disk usage scans, and comparisons with the ledger switch off) keeps no recents (user decision, 2026-11-19), as the disk usage [Non-Goals](#non-goals) already state; a comparison with the switch on records last-used paths as Inventory does. The write itself would be harmless (one small upsert behind SQLite's single writer, invisible to WAL readers), but it would make a read-only page create and write the ledger, and tie it to Schema migration and the Data page's forget and purge. If they are wanted later, they belong in UI state, not the ledger.
- **Shared review surface.** Plan and Inventory each build their own header, view switcher, status card, table and details pane (Plan composes the table controller directly, Inventory through `tree.js`), and they drifted repeatedly in M1. Examples: switcher labels Plan/Verify versus Sync/Integrity, and differing details empty-state and missing-value text. Build one review component that owns the shared chrome, the table and the details fact list and its states. Pages supply columns, cells, facts, a data source and actions; any deviation is an explicit option. Guard it with a parity test that renders both pages from one fixture against a documented list of allowed differences, plus a static check that pages do not assemble shared parts directly. The gallery shows the real component. It lands before any new M2 table.
  - **One table component** (user decision, 2026-11-19). Two table families exist today and share only base scroll and layout classes: Recent pairs and the batch table are native tables with 56 px two-line rows, five fixed slots and about 40 Setup-specific style rules; the review tables are windowed `div` rows of 24 px with sorting, selection and details. Having two families is itself the defect. Every table becomes one component built on the windowed review substrate, which can also render a few rows; the review chrome is a layer above it. Each instance configures row height and line count, wrapping, columns, sorting (available to small tables too), growth (fixed slots that scroll, or filling the page) and row interaction (a click runs an action, or selects and shows details). The row-action hover and press behavior Recent pairs needed many fixes to get right is solved once in the component. Recent pairs and the batch table move onto it before the Volume overview lands.
- **Custom title bar.** The frame half was delivered by M2-B1 (2026-12-14): [DESKTOP_UI](DESKTOP_UI.md#window-frame) owns the window behaviors and the header strip's page rules, and [INTERFACES](INTERFACES.md#window-frame) owns the host mechanics, their failure policy and the private-field dependency; the spike and its follow-ups are recorded in [EV-0040](../evidence/EV-0040/README.md) `framing/` and [EV-0041](../evidence/EV-0041/README.md) to [EV-0044](../evidence/EV-0044/README.md). M2-B4 delivered the selector half: [DESKTOP_UI](DESKTOP_UI.md#navigation) owns the strip's task function selector and its keyboard model.
- **Easier exclusions.** Extends FEATURES' [Filter Rule Editor and Filter Exclusion Explanation](FEATURES.md#filters). Plan and Inventory row menus offer “Exclude this folder”, “Exclude this file” and “Exclude files like this”. Each composes a pattern, shows the pattern and its effect before applying it, and starts a fresh plan or scan; a reviewed plan's frozen filters never change. Patterns get plain-language explanations while typing, and presets carry their filters. Inventory has no user exclusions today. Exclusions are temporary and belong to one run, as in Sync, and Inventory's work the same way (user decision, 2026-11-20): during a filtered scan an excluded subtree gets no coverage and is never marked missing; its rows simply fall behind until a scan includes it again. Nothing is stored per location, and a sync recording rows inside a subtree that an earlier Inventory scan excluded is ordinary. Keeping a folder out every time is a preset's job, since presets carry their filters.
- **Drag-and-drop Setup.** Refines FEATURES' [Drag-and-Drop Setup](FEATURES.md#desktop-ui). Each path field is its own drop target, with no guessing of source or target order. One dropped folder fills that field and goes through the same admission as a picker choice. A dropped file shows the existing “not a folder” refusal, and several items are refused with guidance. The paths come from WebView2's native dropped-file objects, received by the host; the page only forwards the drop. pywebview's own drop helper matches paths by bare file name, so NamiSync needs its own bounded host handler instead. A spike confirms folder paths and the elevation boundary.
  - **Spike result** (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `drop/`). With drops simulated through DevTools (not yet a real Explorer drag), the page forwards `dataTransfer.files` with `postMessageWithAdditionalObjects`. The host then receives `CoreWebView2File` objects whose `Path` is the full path, for folders, files, Unicode names and a 437-character path. `FileSystemHandle` objects arrive as null through pythonnet. The host can read the item count and message length before parsing, so the bound belongs there. A folder and a file look alike, so the host decides by its own stat before admission, and page-reported names and kinds are untrusted. pywebview reads dropped files only for its own `FilesDropped` message, which NamiSync never sends. Its handler does see every web message, so NamiSync's drop message must be an object, never a three-element list. Real Explorer drags ([EV-0041](../evidence/EV-0041/README.md), runtime 158.0.4370.33) match for folders, a file, two folders, another drive and Unicode names, and change three conclusions. Paths longer than about 260 characters arrive as an empty drop (251 arrived, 312 did not), elevated or not, so an empty drop needs guidance toward Browse. An unprevented drop never reaches `NavigationStarting`: WebView2 hands the item to Windows, which opens it in its default app, so the page must prevent dragover and drop on the whole window, not only on the fields. And an elevated window accepted drops from unelevated Explorer, so the expected elevation limitation did not appear on this machine (cause not investigated). pywebview's handler logs a caught `ValueError` for every NamiSync message, as predicted, which NamiSync must keep out of its log. UNC paths remain unchecked.
- **Task rail filter.** Filter all admitted tasks, including a replacement in the reserved slot. A presentation-only filter by state group (active, ready for review, needs attention, finished), using existing snapshot facts. Each task status maps to exactly one group, by the precedence in Task rail batch actions. It never hides the current task, shows how many tasks are hidden, and resets for newly created tasks. Durable tasks make it more valuable.
- **Task rail batch actions.** Delivered by M2-B10 (2026-12-24), whose rows record the present rules. What follows is the earlier design: there is no context menu, “Close other finished tasks” became the “Keep the current task” box, and a task with a degraded audit stays open. A rail context menu first: Close finished tasks, Close other finished tasks, Pause all, Resume all paused and Stop all. Batch Close acts only on tasks in the finished group; closing a running task stays a deliberate single-task cancel-then-close. A finished task whose page holds the only complete per-item account (degraded audit) closes like any other, as it does individually; Batch Close's count names such tasks (“2 of these have item details that History doesn't”) (user decision, 2026-11-20).
  - **Eligibility** (user decisions, 2026-11-20). Bulk eligibility and filter groups come from the task's status, which every task already has, never from whether a session is live: a reviewed but uncommitted plan has no live session and is not finished. Each status maps to exactly one group, with the precedence needs attention, ready for review, active, finished, so Close finished tasks never reaches a plan awaiting review. The server derives three capabilities from status in the interface layer, never in page code: can pause, can stop, and safe to close. Safe to close is false while a task holds a resumable paused run, a reviewed plan (committed or not), a held or queued execution, a page with a degraded audit, or an unknown outcome. It does not change a task's group; it feeds Batch Close's count, the app-close dialog's counts and Edit setup's confirmation.

  User decisions (2026-11-18):
  - **Pause all** stops everything that can stop and starts nothing new. Running execution, Verify and Baseline pause as today. Running scans and plans are left alone: they are usually done in seconds, and pause is not stop. Every session that has not started, of any kind, is held and does not start. Holding is not pausing, so FEATURES' per-kind pause capability still governs running sessions only. This needs a new edge from `PENDING` to held in core's session transitions (Session progress and hold reason): a never-started held session has no custody and no continuation, so resuming it starts it fresh, and the UI labels it as not started rather than implying progress. A paused run waiting in pending to resume has a continuation and returns to paused instead. Pause all is one atomic dispatcher operation. Pausing running sessions one at a time would release their volumes and let the scheduler start queued sessions before they are held. The result reports paused, held, already pausing and still-running counts.
  - **Resume all paused** re-queues paused and held sessions in their original admission order (`admission_order` is already kept on each record). Sessions started while everything was held stay ahead of them. Resume still never preempts. It also resumes runs the user paused individually before Pause all; that is intended (user decision, 2026-11-20).
  - **Stop all** applies Pause all first, then asks for confirmation with a count, like destructive confirmations. Confirm cancels every unfinished session; regret leaves everything paused for an explicit resume. Pausing includes tasks with an Edit setup draft open: Edit setup's rule only means that opening the draft is not itself a reason to pause (user decision, 2026-11-20). Pausing first closes the race window for everything except running scans and plans: if they finish, they are harmless; if not, they receive the blanket stop. No preflight or fingerprint is needed. A late stop must be harmless by contract, not by accident. Finished states have no outgoing transitions and cancel on them returns `illegal-state` without a change; a released session returns `not-found`. Both are reported as “already finished”, and a test names this guarantee. Batch admissions (user decisions, 2026-11-20): a batch only ever starts scans, which are read-only, cost nothing to rerun and are canceled on confirmation if still running; no batch row starts execution or verification. The preferred design pauses the batch runner too, best-effort and page-side: the runner is a serial page loop that already checks before each row whether it may still submit, so Pause all sets a page flag before sending its command, the loop stops before its next row, and unstarted rows stay queued. Resume all restarts the runner for a batch it stopped, and Stop all's confirmation leaves queued rows queued, since they are not sessions. One row already being submitted can still start a scan, which confirmation cancels, and a close dialog the page does not own falls back to the plain race. That plain race is also an acceptable fallback if pausing the runner proves costly: the batch was started before the pause, scans it starts during the dialog are covered by the blanket stop, and the worst case is a count race (the dialog counts x and x+n are stopped). Harm would lie only where execution or verification could start without user confirmation; Durable queue rules that out.

  Same-task retry defines which session a batch action targets. B10b
  classifies finished tasks. B10c paces terminal releases separately
  from bulk cancellation within the existing [bridge limits](BRIDGE.md).
  Ctrl/Shift multi-select, like browser tabs, is optional later; it needs listbox keyboard and screen-reader semantics, and a selected set distinct from the current task.
- **Stop while checking, scanning or planning.** The review shell shows Checking, Scanning and Planning with no Stop control; Stop exists only for execution, so stopping a scan today means closing the task. Add the existing Stop control there. The scanner already checks cancellation between directory entries, and cancellation releases volume custody at settlement, so stopping should take well under a second. A single blocking Windows call cannot be interrupted, so a sleeping HDD's spin-up or an unresponsive network share can take longer. Planning computation after the scan has no checkpoints, but it does not use the scanned volumes. To measure: cancel-to-release latency on the HDD fixture ([PERFORMANCE](PERFORMANCE.md)). Spike result (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `stop-latency/`, CPython 3.13.17 on a loaded machine). On NVMe a cancelled scan raised within 0.4 ms, and volume custody was free 3.6–11 ms at p50 and at most 23 ms after the cancel request (30 warm samples each for inventory, plan source and plan target scans). On the `J:` HDD fixture (130,000 files under `J:\NamiSyncSpike\stop-latency`) custody was free 4.2–11.4 ms at p50 and at most 17.5 ms, with directory metadata already cached. A cold scan of a sleeping disk needs a reboot first and was not measured. Two findings change this entry. Planning has no checkpoints, so a plan cancelled after its scans keeps volume custody until planning finishes and then ends completed with a plan. Planning time also grows faster than the trees: 10 s at 10k/3k files and 41 s at 30k/9k. User decision (2026-11-24): planning is stoppable no later than B10. The planner checks for cancellation in its loops, as the scanner does, so even a pathological stall can be interrupted without taking the session down with it; a plan stopped while planning ends canceled with no artifact and releases custody. The superlinear planning time was not expected; it is investigated, then optimized, under A9. A stopped scan or plan has no artifact, but the task keeps its setup and admitted bindings, so Retry and Edit setup rebuild it in place under Same-task retry.
- **Task capacity and resource policy.** User direction (2026-11-17): NamiSync bounds what it promises, not what users may attempt. Twenty 100k-file syncs are allowed. Keep a task count only as a transport-safety bound, raised from 48 to at most 256 (user preference, 2026-11-19; the value is chosen after profiling: 128, with 304 start-response entries, user decision 2026-12-02 in M2-A9) together with the start-response slots, which each open task holds until Close ([INTERFACES](INTERFACES.md)). Raising one without the other only moves the refusal; Command-result retention is the lasting fix. Do not refuse on memory. Instead, inform: the README notes that open tasks keep their plans in memory, and that memory follows rows; the in-app rows notice was dropped because unselected tasks no longer load their reviews (user decision 2026-12-02, M2-A9). Optimize large tasks first. The measured roughly 2.4 GB whole-application peak at 100k entries is about 23 KB per entry, browser included. Profile the plan, presentation projections, view windows and renderer before choosing compact row storage or releasing execution-only state after settlement. [PERFORMANCE](PERFORMANCE.md) owns the measurements.
- **CLI parity.** Accepted as M2-B12 and split into B12a to B12e (user
  decisions, 2026-11-20 and 2026-12-14). The additions, decisions and the
  not-ported list moved to [COMMANDLINE](COMMANDLINE.md#accepted-m2-additions);
  the rows are in Segment B.
- **MCP adapter.** Postponed; study and deliver opportunistically after CLI parity. It would be a thin adapter over the same service and commands, subject to [BRIDGE](BRIDGE.md)'s ingress contract. Read-only and planning tools come first; commitment follows the CLI's fingerprint rule.
- **Progress chart.** Implements FEATURES' [Throughput Graph](FEATURES.md#desktop-ui) together with Status Layout Refinement. The compact bar expands into an Explorer-style chart of transfer rate against progress. The Python adapter already keeps a monotonic sample history for estimates. It would add a bounded, progress-bucketed rate series to the task snapshot (a new internal snapshot version), so a page reload keeps the chart. Pause, a new phase and Gap show as breaks rather than invented rates. Execution and post-copy Verify are separate series.

No further Settings are planned. A setting arrives only with a feature that brings a user choice.

## Disk Usage View Detail

Study detail for the Disk usage view, the Storage card's view on the Browse page.
Merged from the former disk usage study (2026-11-19); its inspected revision was
`ebf72fbe`. Nothing here authorizes implementation or changes a current limit.

### Prompt

Spaceketeer was a Windows disk-usage viewer. It is no longer distributed: its
Store listing is gone, and its website remains without its web apps or contact
links. It scanned a drive or folder and showed a sunburst chart next to a flat,
Explorer-like table with Name / Contents (“N files, M folders”) / Size columns.
The table lists one level only. The sunburst goes a few rings deep, shows
folders but not individual files, and caps how many segments it draws. It
offered Pause / Resume / Rescan, Copy Path, Open in Explorer and Properties.
NamiSync's scanner and inventory already compute most of that data. The
question is whether NamiSync should present it the same way.

### User Goal

The view answers **“what exists here, and what is taking up space?”** Each
view answers a different question:

| View | Question |
| --- | --- |
| Plan / execution | What will change on the target? Rows describe operations, mostly from the target's side, so it is a poor view of what simply exists. |
| Inventory | What evidence do we hold for a tracked location? |
| **Disk usage (Storage card)** | What exists in one folder or volume, and how big is it? |
| Browse card | What exists in A and B, and how do they differ? |

Inside NamiSync the question also comes up without being asked:

- Plan review reports a capacity shortfall on the target, and the user needs to
  know what to clear.
- `.synctrash` and displaced update versions grow on the target. Nothing shows
  how much space they use until a trash retention policy exists
  ([FEATURES → Trash Retention Policy](FEATURES.md#data-protection)).
- Before a first sync, the user wants to see the shape of a source tree.

### Decisions (2026-11-15)

| Question | User direction | Consequence |
| --- | --- | --- |
| Placement | Revised 2026-11-19: one Browse page with two cards. The Storage card (a path box with Scan, then the Volume overview) opens this view; the Browse card compares two locations. | See [Page](#page) and New browse page above. The cards share a page but not their scans, so neither feature blocks the other. |
| Size meaning | Logical (end-of-file) size from `os.scandir`. The small difference from allocated size is tolerated; Properties shows the exact on-disk figure. Probe the known divergent cases before implementation, for rigor. | No new enumeration backend; see [Size](#size). |
| Shape and scale | Spaceketeer-like: one flat level of files and folders, and a few-level chart of folders. | The whole tree is still walked, but only directory aggregates are retained; see [Scale](#scale). |
| Volume custody | Wait. Say so visibly, so the user can choose to pause a sync on that volume. | No new dispatcher custody mode; see [Session behavior](#session-behavior). |
| Chart | Revised 2026-11-22: a partition chart drawn as an icicle; treemap rejected. Each level shows only the largest few child folders above a size threshold, so it stays readable. | Parent totals come from the aggregate tree, so no separate slice-merging pass is needed; see [Chart](#chart). |
| Copy Path, Open in Explorer, Properties | Wanted on every page regardless of this feature. Click-through is nice to have. Plan prefers the target side, but copies and updates point naturally at the source. Missing items get no item actions; their folder can still open if it exists. | Separate proposal (Shell actions above). Side policy is under [Shell actions detail](#shell-actions-detail). |

### What Exists Today

| Spaceketeer capability | NamiSync now | Gap |
| --- | --- | --- |
| Recursive walk of a folder or whole drive | Scanner FULL scan. Volume roots are admissible locations (displayed as “Volume root”). | The sync scanner opens every entry on NTFS to read file identity; see [Size](#size). |
| Per-folder total size | Inventory projection rolls up complete file bytes. Overflow and unknown bytes are explicit, never clamped ([INVENTORY](INVENTORY.md#stage-6-desktop-contracts-protocol-subset-active)). | Requires a ledger-backed inventory. |
| Contents (“N files, M folders”) | Rollup counters already include descendant row and file counts (`inventory_projection._row_counters`). | No column. |
| Largest-first table | Server-owned sibling sort on Size ([PRESENTATION](PRESENTATION.md#search-filters-sorting-and-follow)). | **Folders cannot be ranked by total.** `sibling_order.sorted_siblings` sorts files first, then folders by their own size, not their aggregate bytes. |
| Flat one-level list with drill-down | Bounded tree with expand and collapse. | No flat “focus folder” list or breadcrumb. |
| Chart | None. | New. |
| Rescan | Whole, exact or recursive-folder Refresh. This is already finer than Spaceketeer's. | None. |
| Pause / Resume | Inventory scan is cancel-only (pause unsupported). | Not needed. |
| Copy Path, Open in Explorer, Properties | Copy Path is listed as a future Inventory action. The host already exposes one native call, the folder picker (`interfaces/web/host.py`). | Separate proposal. |

### Why Inventory Is Not the Engine

Pointing the current Inventory at a drive would fail for four reasons:

1. **Population wall.** Inventory admits at most 150,000 rows per population
   ([DEFENSE](DEFENSE.md) capacity policy). The screenshot's `F:` holds about
   422,000 files in about 46,000 folders, more than three times that limit, so
   the scan refuses.
2. **Ledger side effect.** Inventory is durable evidence. A casual space check
   would register a location and write every row. Disk usage belongs outside
   the ledger (feature orthogonality). Untracked ingest sources set the
   precedent: they are scanned in memory, used, and forgotten
   ([FEATURES → Untracked Ingest Sources](FEATURES.md#ingest)).
3. **Ignored artifacts are exactly what eats target space.** The default
   `IgnoreSet` hides `.synctrash`, owned temporary files, `DESKTOP.INI` and
   `THUMBS.DB`. A space scan turns off the trash and temp exclusions (both are
   flags on `IgnoreSet`) and labels those entries as NamiSync-owned.
4. **Unreadable areas are normal at drive scope.** System Volume Information,
   other users' `$RECYCLE.BIN` and `WindowsApps` deny access. The host refuses
   elevated launch, so these areas stay unreadable. They become an explicit
   “unreadable” entry with unknown size, not a failed scan.

The space view therefore gets its own read-only workflow: a new entry point that
uses the scanner module and a pure projection, with no recorder or ledger. The
shared `visible_sequence.py`, sibling ordering and windowed table renderer are
reused. A folder-total sort and Contents column could later be added to
Inventory too, but that is a separate change to the DR-BR-15 sort contract.

### Page

The view puts a chart beside a table (user decisions, 2026-11-22), because
height is what browsing needs most and the table is narrow. The layout is
cheap to change at or after implementation.

- **Chart:** a vertical icicle rooted at the focused folder, with depth
  running left to right and sizes top to bottom, about 4 levels of roughly
  90 px each. Folder names run horizontally inside each block; blocks too short
  for a line rely on hover. Clicking a block focuses that folder. Below a width
  threshold the chart collapses behind a toggle rather than switching
  orientation.
- **Table:** a flat table of the focused folder's direct children. Columns:
  Name, Size (with a “% of parent” bar) and Modified, plus Contents while the
  width allows; Contents is the first to drop. Folders are listed first by
  default, or mixed with files when sorted by size. Double-clicking a folder
  focuses it, as Explorer does.

A breadcrumb above both re-roots the view, and Back and Forward move between
focused folders (New browse page's Navigation). Hovering a block highlights its
table row, and the reverse. The table is the accessible source of truth; the
chart is a navigator.

### Size

Size is logical (end-of-file) size, the figure Explorer's Properties dialog
shows as “Size”. The Properties action gives the exact “Size on disk” when a
user needs it.

- **No per-file opens.** On Windows, `os.scandir` returns size, modification
  time and attributes from the directory listing itself; `DirEntry.stat()`
  needs no extra call for them. File identity and link count are not in the
  listing. On NTFS the sync scanner therefore calls `lstat` for every entry,
  which opens each one (`modules/scanner.py`, the `entry.stat` /
  `self._backend.lstat` fallback). A space walk needs no file identity, so it
  reads listing data only. Directories still get identity for loop defense:
  about 46,000 opens on `F:` instead of about 468,000. Skipping file opens also
  avoids the per-file cloud-recall question
  ([SCANNER → Cloud availability](SCANNER.md#cloud-availability-and-hydration-boundary)).
  Whether this is a scanner mode or a separate walk is an implementation
  choice. The sync scanner's behavior does not change.
- **Accepted consequences:**
  - Hard links are counted once per path, as in Explorer's “Size”.
  - Online-only cloud files show their full logical size. Their row already
    carries the cloud indicator.
- **Probe before implementation.** For rigor, measure logical size against
  allocated size, and check that directory-listing sizes match `lstat`, on
  these cases:
  - a file being written (NTFS updates directory-entry sizes lazily);
  - NTFS- and WOF-compressed files;
  - sparse files;
  - block-cloned (ReFS) or deduplicated files;
  - tiny files stored inside the MFT;
  - hard links;
  - online-only cloud placeholders.

  Record results in PERFORMANCE. A surprising divergence reopens this decision.
- **Volume summary.** For a volume root, the view shows used space from
  `GetDiskFreeSpaceExW` next to the scanned total. Used space minus the walked
  total is shown as one “Not scanned” entry (user decision, 2026-11-20): it
  covers what cannot be walked (`WindowsApps`, other users' recycle bins, page
  and hibernation files that deny access) and what NamiSync chooses not to
  walk. The two figures use different units (allocated versus logical), so the
  entry's details say it also includes the difference between file sizes and
  space on disk, and a negative remainder shows no size instead of a number.

### Scale

No Windows API returns a folder's recursive size. Explorer's Properties dialog
walks the tree itself, and reading the MFT directly needs elevation, which a
Store app would not have had. Spaceketeer almost certainly walked too. The walk
is unavoidable; what matters is what gets retained.

- **Retain directories only.** Keep a compact aggregate tree: one entry per
  directory with its parent, name, and subtree totals for files, folders and
  bytes. Also keep each directory's direct-file count and bytes. Memory then
  grows with the number of directories (about 46,000 on `F:`), not the number
  of files. The chart needs only this tree.
- **Read files when a folder is focused.** The flat table re-enumerates the
  focused directory's direct entries. Its folder rows come from the aggregate
  tree. If the fresh direct-file total differs from the scanned one, the header
  says “Changed since scan” and offers Rescan for that folder, instead of
  silently mixing two snapshots.
- **Bounds.** Directory count and direct entries per directory each need a
  wall, sized from measurement (directory-heavy shapes such as `node_modules`
  matter). The table still serves 1..256-row windows over a server-sorted
  directory. A single folder holding more than 150,000 entries is realistic
  (machine-learning datasets, one-file-per-message mail stores, log dumps), so
  the per-folder wall is not a refusal (user decision, 2026-11-19): past it,
  the listing keeps only the largest few thousand files, in memory bounded by
  that count, plus a summary row (“and 1,170,000 smaller files, 40 GB”). Size
  order stays correct; name order is unavailable past the wall, and the header
  says why.
- **System volume** (user decision, 2026-11-20). A volume-wide scan never reads
  the Windows folder (resolved with `GetWindowsDirectoryW`, not a fixed path);
  its space falls into the volume summary's “Not scanned”. Walking it would
  cost about as much as `AppData` on a typical installation; it is skipped for
  its low utility, since acting on its contents is generally a bad idea.
  Program Files is walked. Everything else is walked too, including large `AppData`
  trees, which many users will want sized: a long walk the user chose and can
  stop, within the display policies above.
- **Measurement first.** PERFORMANCE should record walk time and peak memory on
  a large real volume (the screenshot's `F:` is a good profile), comparing the
  listing-only walk with the sync scanner's per-entry `lstat`.

### Chart

The chart is a partition of the focused folder's subtree (user decisions,
2026-11-22). A sunburst and an icicle draw the same partition and differ only
in layout: the icicle compares lengths on a common baseline, keeps labels
horizontal and has no thin outer wedges, so it is the shape drawn. A treemap is
rejected: it needs another layout algorithm, its areas are hard to compare, and
its one strength, showing files, is the table's job. Drawing is cheap:
hand-written SVG rectangles, with no third-party chart library. That keeps the
packaged-document and closed-asset rules intact.

- **Server layout, top children only.** Lay the chart out on the server from
  the focus folder, about 4 levels deep.
  - In each level, draw only the largest *N* child folders (about 5) whose share
    passes a threshold (for example 2% of the focus folder).
  - Each parent's total comes from the aggregate tree, so everything not drawn
    is simply parent total minus drawn children. That remainder includes the
    parent's direct files and every small or unranked folder, and it appears as
    a neutral block, much as Spaceketeer left it unfilled.

  No separate merge pass exists, and the payload size is fixed by
  *N* × depth.
- **Accessibility.** The chart is `aria-hidden` and supplementary. The table,
  breadcrumb and keyboard focus carry the same navigation. Forced colors use
  system colors with outlines.
- **Palette (open).** Spaceketeer gave each top-level branch its own hue. That
  conflicts with NamiSync's reserved semantic hues
  ([FEATURES → Semantic Color Channels](FEATURES.md#desktop-ui)). The proposed
  default is a single accent or neutral lightness ramp by depth, with the
  hovered or focused path emphasized. A categorical palette needs an explicit
  product-author decision.

### Session Behavior

- **Waiting for a volume.** A space scan, being a full walk, takes ordinary
  volume custody and queues behind any session that holds the volume. Listing
  one focused folder takes none (the Browse page's Snapshots and custody). While waiting, the view
  names the blocking task (with a link) and says: “Waiting for *task* to finish
  on F:. Pausing it lets this scan run now; it resumes after the scan.” This
  matches existing behavior: pausing releases custody, and a resumed session
  re-enters the back of its volumes' queue
  ([FEATURES → Resume Never Preempts](FEATURES.md#dispatcher)). The dispatcher
  stays domain-blind; the adapter maps the blocking session to its task.
- **Cancel and Rescan, no Pause.** A read-only scan has no continuation worth
  keeping.
- **Settled-only first.** The chart appears when the scan completes, matching
  inventory's no-partial publication; until then the progress bar's
  indeterminate animation shows the scan is running. A progressive chart is a
  later option.

### Shell Actions Detail

The cross-page Shell actions proposal above is consumed by this view. The
remaining work is mostly policy. The plumbing is modest.

- **Plumbing.** The folder picker is already a host-side callable injected into
  the web adapter. Each action follows the same pattern: a bridge command
  carries a server-owned node id, the server resolves it to a path, and a host
  callable acts. The browser never supplies path text. Primitives:
  - Copy Path: host clipboard.
  - Open in Explorer: `SHOpenFolderAndSelectItems`.
  - Properties: `SHObjectProperties` on a COM-initialized (STA) host thread.
  - Never `ShellExecute` “open” on a file: that would launch it.

  Each command needs BRIDGE ingress bounds and a DEFENSE note for the new
  external effect.
- **Plan side policy (proposed).** Plan rows can describe two paths. A silent
  default makes copies point at the source and everything else at the target,
  and that is the confusion to avoid. The proposal is to never choose
  implicitly:
  - The row menu shows explicitly labelled actions, “Source: Open in Explorer”
    and “Target: Open in Explorer”.
  - Each label is offered only when that side's path exists now. For example,
    a planned copy has no target file yet, so it gets “Target: Open folder” if
    the parent exists.
  - Move rows label the previous and new paths the same way.
  - Plan has no double-click shell default, and neither has the Browse card's
    merged comparison table, which labels its A and B actions the same way.
    One-sided views (Inventory, Disk usage) may use double-click, because the
    side is unambiguous.
  - Disk usage is the exception for folders (user decision, 2026-11-22),
    because it is the only flat table: double-clicking a folder focuses it
    inside the view, and opening the folder in Explorer lives in the context
    menu. Its files keep the same double-click as other one-sided views.
- **Changed drive letters** (user decision, 2026-11-20). Open in Explorer and
  Properties first compare the drive's current volume identity with the scanned
  root's, one Windows call. On a mismatch they use the volume's current letter
  if it can be found, and otherwise say the drive is not connected. Otherwise,
  after a USB letter swap, they would open the same path on whichever drive now
  has that letter. This is a check, not Edit setup's full re-resolution. Copy
  Path keeps the cached text, which is harmless and works offline.
- **Missing items.** Missing items get no Open or Properties actions; “Open
  containing folder” appears when the parent exists. Copy Path stays available,
  because the text is harmless and useful for finding the file. This is a
  proposed refinement of the user's rule.
- **Mutation boundary.** Explorer and the Properties dialog let the user change
  files outside NamiSync. That is the user's own action, as with any Explorer
  use. NamiSync performs none itself and adds no delete, move or cleanup path.

### Non-Goals

- No delete, move, or cleanup from this view. Mutation inside a managed root
  stays pipeline-only (plan → preflight → execute).
- No ledger writes, recents, history runs or background or scheduled scans.
  Checksum adoption belongs to sync execution and to the Browse card with
  ledger recording on, not to this view.
- No elevation and no MFT or USN reading. The future
  [Change-Journal Scanning](FEATURES.md#scanner) protocol is the lawful route
  to faster rescans.
- No duplicate finder (content dedup belongs to ingest) and no network shares
  (remote roots are refused by admission).

### Open Questions

1. Chart palette: depth ramp (proposed) or a categorical palette.
2. Whether the Plan capacity link (“See what's using target space”, opening
   this view on the target with `.synctrash` highlighted) belongs in the first
   slice or later.
3. Level count, *N*, the threshold and the chart's collapse width. Tune these
   on real volumes.
4. Wall values, after measurement.

### Suggested Slices (Not Commitments)

1. Size-case probes and the walk measurement (listing-only versus per-entry
   `lstat`), recorded in PERFORMANCE.
2. Read-only space workflow, aggregate tree and view:
   - flat table and breadcrumb;
   - trash and temps visible and labelled;
   - unreadable and not-accounted-for entries;
   - visible wait-for-volume notice.
3. Icicle navigator.
4. Shell actions on every page (separate proposal; can ship before slices 1–3).
5. Plan capacity link.
