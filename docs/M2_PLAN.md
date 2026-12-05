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
  or split (M2-B5a, M2-B5b), and an id is never reused.
- **Status.** Proposed, accepted, active or complete. Every row is proposed
  until the user accepts it, and a proposed row authorizes nothing.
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
- **Workspace holds.** Worktrees, fixtures, scratch and external folders kept
  across sessions until a user decision or a named closeout are listed under
  [Workspace Holds](#workspace-holds), not only in HANDOFF, which each session
  replaces. An entry leaves when its resource is released or the user decides.
- **Ride-alongs.** Items outside the thesis become rows only when the user
  accepts them; until then each keeps the ordering constraint listed for it.

### Segment A — Safe To Change The Databases

- **Aim:** released data survives schema changes, development cannot casually
  damage the user's live data, and the foundations B and C build on exist.
- **Entry:** none.
- **Exit:** the v0.1.0 fixture databases migrate to the current schema;
  maintenance refuses under any writer in any process; session progress and
  hold reason are core contracts; Plan and Inventory share one review surface.
- **Non-goals:** the History and Data pages (B); anything surviving a restart (C).

Checkpoints:

- **M2-A1 Live-data guard** (complete, 2026-11-24, `9bb58fa9`). Source-tree
  work cannot change the live production databases unless told to by an
  explicit path. Only the PyInstaller release defaults to
  `%LOCALAPPDATA%\NamiSync`; source runs and the development shell share
  `%LOCALAPPDATA%\NamiSync-Development`, and the desktop identity follows the
  resolved root, revising SH-G-10 (user decisions, 2026-11-24;
  [INTERFACES](INTERFACES.md), [COMMANDLINE](COMMANDLINE.md)). A session-wide
  audit hook fails any test that tries to change the live root, even when the
  refusal is swallowed ([TESTS](TESTS.md#live-data-guard)). Gate: the guard's
  own tests prove refusal on the real live root without creating anything, and
  a source CLI subprocess resolves to the development root; two adversarial
  review rounds, 6675 ordinary tests passing except the seven known
  interpreter-bound failures, headed SH-G-2 3/3. Residuals: native `ctypes`
  calls, SQL `ATTACH` on open connections, UNC aliases, 8.3 names and links are
  not seen by the hook; a GUI launched with a gallery data root keeps the
  production identity.
- **M2-A2 Spikes** (complete, 2026-11-24). Window framing, drag-and-drop paths,
  completion notification, volume overview queries and Stop's
  cancel-to-release time were checked live, and each result is recorded in its
  feature's entry, with [EV-0040](../evidence/EV-0040/README.md), the desktop
  checks in [EV-0041](../evidence/EV-0041/README.md) and the framing fixes in
  [EV-0042](../evidence/EV-0042/README.md). The user's
  decisions on the results are recorded there too: toasts as a user-enabled
  setting, and a stoppable planner by B6. The maximized-caption follow-up
  ([EV-0043](../evidence/EV-0043/README.md)) restores native hover with zero
  non-client top inset and client-side padding; the user confirmed the visual
  behavior. The prototype's pre-existing restore-size growth is traced to
  WinForms with a demonstrated remedy ([EV-0044](../evidence/EV-0044/README.md)).
  UNC drops, a cold sleeping-disk scan and USB disks remain unchecked;
  the `J:\NamiSyncSpike\stop-latency` fixture kept for a few days
  at the user's request.
- **M2-A3 Maintenance claim and schema migration** (complete, 2026-11-25).
  A database written by v0.1.0 migrates to ledger schema 5 and history schema 9
  when the desktop starts or a mutating CLI command runs, with every row and id
  kept and a verified backup published first; anything else is refused, never
  half-migrated and never under a writer. The gate came first, with migration
  as its first consumer (user decision, 2026-11-24). Behavior and reasons live
  in [DATABASE](DATABASE.md#schema-evolution),
  [ARCHITECTURE](ARCHITECTURE.md#38-persistence-boundary) and
  [CORE](CORE.md); the gate record is
  [EV-0045](../evidence/EV-0045/README.md).
  - **Delivered as four reviewed commits:** the v0.1.0 fixture, the format
    constants and vectors, the maintenance claim, and the schema with its
    migrator and admission. The accepted row listed schema and admission as two
    outcomes; they landed together because a schema change without admission
    would have refused every released pair.
  - **Gate, passed:** the fixture migrates and reopens as ready; a migration
    killed during backup, copy, commit or close left the old or the new
    database in 15 of 15 trials and the next call finished it; a newer database
    is refused without reset guidance; a format changed without its constant
    and vector fails tests; migration refuses under another process's claim or
    open handle; a killed process releases its claim; 7079 ordinary tests pass
    apart from the seven known interpreter-bound failures, and 13 import
    contracts hold. A follow-up CLI regression covers SQLite damage to either
    role and verifies that refusal preserves the pair and advises keeping it.
  - **Design decisions** (2026-11-25, made in the row's design and open to the
    user's revision). The signal for a v0.1.0 process is the database files
    themselves, not `Local\NamiSync.Desktop`, which cannot see a CLI run and
    names every newer desktop. Migration is one transaction per database with
    no automatic restore. `locations`, `mappings` and `inventory` get
    `AUTOINCREMENT`. A history run's ledger instance is nullable, because
    direct history writers in tests and tools have no ledger. The CLI announces
    a migration on standard output; the desktop only in its log.
  - **Accepted residuals:** migration limits are listed once in
    [DATABASE](DATABASE.md#migration-limits) and decided by
    [DEFENSE §2.5.4](DEFENSE.md#254-migrating-a-released-database). The
    path-key residual moved to M2-A9d.
  - **Found outside scope, not fixed:** the copied-dispatcher pause, resume and
    cancel cases in `tests/interfaces/web/test_inventory_tasks.py` miss their fixed
    deadlines under heavy parallel load, also on the commit before this row's
    work (EV-0045).
  - **Handed to A4:** refusal at admission when maintenance holds the claim
    (in the A4 row), the read rule for runs with no or another ledger
    instance, backup rotation, and a way forward for a damaged database.
- **M2-A4 Maintenance commands** (complete, closed 2026-11-27; `650110fd` to
  `1c940e60`). Check, backup and restore run as CLI maintenance commands under
  both of A3's exclusive claims; restore issues a new ledger instance id with
  its lineage, and History marks a run with no instance, or one outside the
  ancestor chain, as belonging to an earlier ledger. Every plan held in
  memory, and every integrity continuation, records the ledger instance it was
  planned or saved against, and start or resume refuses a mismatch before any
  filesystem change. Work started while maintenance holds a claim is refused
  at admission; an admitted run holds both shared claims, ledger first, until
  its observer closes. Rotation keeps three backups per database, a lone
  database gains its partner, and creating a first pair holds both exclusive
  claims. Behavior, decisions and limits are in
  [DATABASE](DATABASE.md#data-protection),
  [its maintenance claim](DATABASE.md#maintenance-claim) and
  [COMMANDLINE](COMMANDLINE.md); each review round's fixes are in
  [CHANGELOG](../CHANGELOG.md).
  - **Gate:** met. The closing conditions (maintenance refuses under a GUI or
    CLI run's claim, new runs are refused under maintenance, a plan reviewed
    before a restore is refused at start) run through the real command with
    child processes (`tests/interfaces/test_cli_maintenance.py`); restore killed during
    image preparation and during the copy left the old or the new database
    (`tests/workflows/test_database_maintenance.py`). Final: 7399 ordinary tests passed
    with the seven known interpreter-bound failures, 13 import contracts kept;
    each outcome, each review-fix commit and the closure fix were
    independently reviewed. No evidence record was promoted.
  - **Accepted residuals:**
    - A plan made while no ledger exists records no instance and runs against
      the ledger execution creates or finds (user decision, 2026-11-25).
    - An interruption between the ledger's migration and History's leaves a
      genuine pair's 0.1.0 runs shown as an earlier ledger (user decision,
      2026-11-26).
    - Not exercised by a real fault: an unconfirmed or failed CLI restore, an
      in-place restore stopped mid-copy by a lock, and a backup-removal
      failure.
    - Open in [BUGS](BUGS.md#database-artifact-ownership-and-rollback), not
      holding the row: BUG-0320, the cold validation beside a live writer
      (accepted as bounded and harmless, user decision 2026-11-27; the
      misleading closing-line direction to History is fixed with the race,
      per BUGS), and
      BUG-0321, nested custom database paths.
    - At the first post-M2 schema step, the stamp condition ("the ledger
      migrated in this call") must be narrowed to the 0.1.0 step.
  - **Deferred:** five items to M2-B3 and one to M2-B2, recorded in those rows.
- **M2-A5 Session progress and hold reason** (complete, closed 2026-11-27;
  `46c461a5` to `5ceaaa08`, review fixes to `222b89b7`). Pause all and Resume
  all ship in the task rail header with a count notice, through one bounded
  bridge command that runs off responsive threads. Pause all asks every running
  session that can pause to pause and holds every pending one; Resume all
  releases every paused session, in admission order, behind sessions admitted
  meanwhile. A held session is `PAUSED` with no start time, reached by the one
  new edge `PENDING` to `PAUSED`, and its launched attempt is withdrawn and
  retires without running. Progress (none or a saved continuation) is derived
  from the start time. Task snapshot v4 carries it with server-derived can
  pause, can resume and can stop, which pages read; held tasks read "Paused,
  not started". A resumed session that fails before running again is settled
  from its checkpoint by the registration's `settle_failed`, keeping its
  earlier work and recording evidence. Behavior and limits are in
  [CORE](CORE.md), [DISPATCHER](DISPATCHER.md), [WORKFLOWS](WORKFLOWS.md),
  [BRIDGE](BRIDGE.md) and [DESKTOP_UI](DESKTOP_UI.md).
  - **User decisions (2026-11-27):** held is `PAUSED` with no start time, with
    no `HELD` state and no format change; the hold reason gets no type until B5
    adds the predecessor, and B5 narrows the one release predicate that single
    resume and Resume all share; Pause all is point-in-time, not a mode; the
    consumer is two rail buttons.
  - **Gate:** met. Every gate item maps to a named test in
    `tests/dispatcher/test_dispatcher.py`, `tests/core/test_session_events.py`
    and `tests/interfaces/web/`, including the exact order S4 then S1 to S3
    and the capability agreement for every state; the headed rail journey
    (`tests/interfaces/web/test_task_rail_bulk_headed.py`) and all twelve
    background headed tests passed. 7503 ordinary tests passed with the seven
    known interpreter-bound failures; no event or database format changed, the
    control matrix is unchanged, and 13 import contracts were kept. Each
    outcome, each correction round and the whole checkpoint were independently
    reviewed; dispatcher guards were checked by mutation. No evidence record
    was promoted.
  - **Fixed in delivery:** [BUG-0322](BUGS.md#bug-0322) in the row; after the
    closing reviews [BUG-0323](BUGS.md#bug-0323),
    [BUG-0324](BUGS.md#bug-0324), [BUG-0326](BUGS.md#bug-0326),
    [BUG-0327](BUGS.md#bug-0327) (its second fix after a recurrence pause the
    user adjudicated, 2026-11-28) and [BUG-0328](BUGS.md#bug-0328).
  - **Moved out:** accepted limits and latent defects now live with their
    owners: CORE (recording status derived from witnesses alone), WORKFLOWS
    (a finisher altering the execution set, a Verify-paused run failing before
    it runs again, unreported exclusions), DISPATCHER (the wedged-audit bound,
    a pending session starting before Pause all takes its lock, two latent
    defenses with no trigger) and DESKTOP_UI (Resume offered before an accepted
    Stop settles, the notice's Paused count). The review pages' "in progress"
    wording while pending moved to M2-A6a. The stale `control_state` after a Gap and the
    swallowed start belong to M2-A10; Resume all and `INTERRUPTED` to M2-C2; a
    refused resume returning to paused is [Unowned](#unowned).
- **M2-A10 Task lifecycle on the wire** (complete, closed 2026-11-29;
  `d9b11559`, `609056c3`, `3e72b2d1` and this closeout). Task snapshot v5
  carries the session's current lifecycle, `pending` included, as
  `lifecycle_state` in place of `control_state`; v4 is refused. Recovery from
  the session record sets it, so a start or a pause and resume lost in a Gap
  no longer leaves "Waiting to start" or "Pausing" behind. Pages word every
  state from it and take actions only from the server capabilities; Pause all
  is offered while a session can pause or is pending, and unknown progress
  animates only while running, pausing or canceling. Contracts are in
  [BRIDGE](BRIDGE.md) and [DESKTOP_UI](DESKTOP_UI.md).
  - **User decisions:** v5 exposes the lifecycle directly, capabilities stay
    the only source of actions, and `session_progress` still separates held
    from paused after work (2026-11-28). A terminal state that arrives before
    its record reads as in progress until the record lands, and the stale
    lifecycle a partial recovery replay can show for one drain is an accepted
    limit (2026-11-29).
  - **Gate:** met. 7621 ordinary tests passed with 4 skipped; the twelve
    background headed tests, which include the headed rail journey, passed
    after the last product change; 13 import contracts were kept. The outcome,
    its correction round and the whole checkpoint were independently reviewed;
    the checkpoint review drove 1958 server snapshots through the real v5
    validator and reducer with a Gap at every position. The partial-replay
    window was measured in the headed app
    ([EV-0047](../evidence/EV-0047/README.md)).
  - **Moved out:** the partial-replay limit to BRIDGE; the finalizing window
    and the rail detail and canceling wording gaps to DESKTOP_UI; Integrity
    control replies worded as execution to M2-A6a. The checkpoint review also
    found the browser validator admits a running or pausing snapshot with no
    progress, which the server never emits; with no consumer harmed it is not
    fixed.
- **M2-A6a Shared review chrome** (complete, closed 2026-11-29; `bca696eb`,
  `a0fb153f`, `08f45b80`, `64eb5c4b`, `c7b97710`, `6bf87065`, `7e27053b`,
  `53af63c6`, `31b255a3` and this closeout). Plan and Inventory build their
  chrome through one review surface (`review_surface.js`). Its parts are the task
  function selector (`view_selector.js`), the status card with
  Pause/Resume, Cancel and progress (`review_status.js`), the toolbar
  (`review_toolbar.js`) and Details (`review_details.js`). Pages supply
  content, columns, cells, facts, actions and strings. One guidance
  function words every lifecycle for both pages by session kind, and names a
  page control only while it is usable; every printed direction names a
  shown control that does what it says. Behavior is in
  [DESKTOP_UI](DESKTOP_UI.md).
  - **User decisions:** split from M2-A6 with M2-A10 first (2026-11-28); the
    selector's options are Sync and Integrity under the accessible name "Task
    function" (2026-11-29); Setup's picker stays a form control; Cancel arms
    first for every pausable kind (execution, Baseline, Verify, Rebaseline)
    while plans and scans stop on one click; the checkpoint review's
    misleading directions were fixed in this row, then after a recurrence
    pause fixed at their choke points (2026-11-29).
  - **Gate:** met. The review parity probe lists no M2-A6a drift (20 M2-A6b
    entries remain, 42 allowed differences, 13 scenarios). The static page
    check limits page imports and forbids roles, keydown listeners,
    `ResizeObserver` and shared-part classes, with a finite exemption list
    for M2-A6b; the gallery renders the real surface. 7691 ordinary tests
    passed with 4 skipped; the twelve background headed tests passed after
    the last product change; 13 import contracts were kept. Each outcome,
    each correction round and the whole checkpoint were independently
    reviewed; correction witnesses were checked by reverting each fix. No
    evidence record was promoted.
  - **Fixed in delivery:** Plan's "Open Verify" direction, stale since the
    selector's labels; and pre-existing directions to a hidden, refused or
    replaced control: Check outcome after a lifecycle change or for an
    independent Cancel, Reload view beside a fixed outcome or after a
    lifecycle change, "click Refresh", and Resume named while refused.
  - **Moved out:** the remaining review chrome residuals and Plan's single
    message slot dropping the Reload view direction are
    [Unowned](#unowned). The checkpoint review found two unrecorded
    assumptions, now in M2-A6b's list: panels are reused after `dispose()`
    rather than replaced, and the hidden peer page stays mounted.
- **M2-A6b One windowed row substrate** (complete, closed 2026-11-29;
  `f7b01073`, `8aaa4638`, `9703b01c`, `ded86d2a`, `e4f48756`, `0be51837`,
  `ff492a8c`, `539cb8ed`, `a2d46917` and this closeout). Plan and Inventory
  rows come from one component, `data_table.js` (renamed from `tree.js`). It
  owns the header row (sort buttons, resizers and select-all, without table
  roles), the windowed body, the active row, the keyboard, the empty state
  and interrupt listeners that act only while their page is shown. Plan's own
  row renderer is gone. Both pages follow the tree model: one list Tab stop
  with `aria-activedescendant`, and `aria-selected` on tree items. Tab
  reaches only the active row's checkbox or move pill; Enter on a move-pill
  row opens its destination. Zebra, hover, active, highlight and column
  tracks are defined once. Behavior is in
  [DESKTOP_UI](DESKTOP_UI.md#review-viewport-focus-and-navigation).
  - **User decisions (2026-11-29):**
    - At the seam refresh: headers drop table roles; pages may import
      `data_table.js`; parity compares the row frame, with cells as page
      content; Plan's migration splits into component additions (3a) and
      the migration (3b).
    - At 3b's design: Plan's in-row keyboard matches Inventory; the headed
      row-focus checks are restated against the list root and its active-row
      marker.
    - At the checkpoint review's recurrence pause: Tab reaches only the
      active row's controls (both pages), replacing "every row's checkbox is
      a Tab stop"; a focus-caused scroll never turns Follow off; Up/Down from
      inside the list is its own travel; Plan commits app-published windows
      passively, so the active row keeps its place after Follow or a
      same-view move reveal. High-contrast row states wait for the user's
      GUI review.
  - **Gate:** met. The review parity probe lists no drift (44 allowed
    differences, 13 scenarios) and now compares the row frame and the
    active row. Plan's static exemptions and the exemption machinery are
    gone, with one `ResizeObserver` site. Every Plan in-row control is
    keyboard reachable. Scale and table-loading criteria are unchanged.
    The full ordinary suite passed with the fixes, 7670 with 4 skipped; the
    twelve background headed tests passed after the last product change;
    13 import contracts were kept. Each outcome and correction round was
    independently reviewed, and correction witnesses were checked by
    reverting each fix. The checkpoint review compared old and new assets in
    real Chromium with trusted input; its four regressions were fixed and
    re-reviewed. No second whole-checkpoint pass ran (inferred sufficient
    from the fixes' review, which re-ran its scenarios). No evidence record
    was promoted.
  - **Behavior changes users may notice:** Plan's stripes follow Inventory's
    phase; input on one page no longer cancels the hidden peer's follow
    read or travel; an app-published window cancels the panel's own pending
    read, which it then requests again.
  - **Moved out:** the remaining focus residuals and the Space-toggle gap
    are [Unowned](#unowned); treegrid roles stay [Unowned](#unowned).
  - **GUI review** (closed 2026-12-02). The user's normal-theme review of
    M2-A6 was corrected in `36072953`, `69ad3799`, `7cd508d2`, `f039a6a7`,
    `b7f288ad` and `9bb5028c` (CHANGELOG "GUI review corrections"); window
    loading and Down-hold measurements are in
    [EV-0050](../evidence/EV-0050/README.md). The user closed M2-A6 with
    high contrast unreviewed and the remaining findings deferred to
    [Unowned](#unowned) "A6 GUI review residuals".
- **M2-A11 Post-A6 bugfix and lifecycle consolidation** (delivered
  2026-11-30). Opened at `cf3f4011` after the integrated A6/A10 review.
  - **Journey failures** — `9fa08a4a`, `cadb1095`. The execution-review
    harness retains the primary check or published child failure across
    native close and termination. A cleanup-only failure still fails.
  - **Review rows** — `8a4b1431`. Both tables account for device-pixel
    rounding on reveal. Its visible-row travel origin after a manual scroll
    was reversed by the review corrections below. Plan preserves highlight
    on an off-range checkbox click.
    Disabled focused controls have a list fallback and cross-view moves
    retain the prior active identity.
  - **Page lifetime and search** — `246efff6`. Returning to a review or
    switching its subject requires a fresh Cancel arm. Hidden panes retain
    unsent search text. Integrity start and search serialize the revision
    change while the field stays editable.
  - **Lifecycle and recovery** — `e6149525`. Rail and review pages use
    observed lifecycle, control attempts and current recovery actions.
    Reload owns its direction across foreground notices and control replies.
    Lost observation withdraws session controls through validated recovery.
    A delayed terminal record presents finishing with an idle bar, and the
    directory-only Integrity review identifies the ledger and its available
    actions. No snapshot or bulk dispatcher contract changed.
  - **Disposition** — seven of eight A6a chrome residuals are addressed.
    The missing-value wording, Settings-return viewport and remaining GUI,
    focus and accessibility decisions are [Unowned](#unowned). A10's
    measured partial-replay limit and B3/C2 deferrals stand. A7 remains
    pending at the user's stop boundary.
  - **Gate met** — all four outcomes independently reviewed. The integrated
    black-box pass covered 11 private native scenarios and 66 browser
    lifecycle renders. The installed Inventory journey was reconciled to
    the visible travel origin at `575c84c6`, preserving the exact nonzero
    scroll and focus checks. All 12 background headed journeys passed.
    Ordinary suite: 7679 passed, 4 privilege-related skips. Import
    contracts: 13 kept. Parity: zero drift, 191 differences covered by
    the same 44 allowed entries in 13 scenarios.
  - **Review corrections** (2026-12-02, after a whole-checkpoint review that
    found nothing blocking). `c3c70af1`: an accepted control reply no
    longer leaves "… requested…" once the lifecycle has moved past it, and
    Inventory's page again prints a refused scan's Refresh inventory
    direction while that control is usable. `ae890575` (user decisions,
    2026-12-02): a manual scroll leaves the active row on its node,
    detached outside the rendered window; Up/Down continue from the server
    highlight and Shift+arrow from the anchor; Enter, Right/Left and the
    context-menu key reveal the active row before acting; a published
    window ends the manual-scroll travel; a focused Inventory checkbox whose
    row pages out returns focus to the list. BUG-0330's device-pixel half
    is unchanged. The installed Inventory journey and SH-G-7's scroll
    evidence are restated to this behavior. Each was independently
    reviewed with corrections applied; `tests/interfaces/web` 1999 passed,
    13 import contracts kept, and all 12 background headed journeys plus
    the installed Inventory journey passed.
- **M2-A12 Test organization** (complete, reopened follow-up delivered
  2026-12-01). The first delivery moved 139 collected modules under their
  primary departments and derived ownership from paths (`b35b7152`,
  `23a8f48e`; [EV-0048](../evidence/EV-0048/README.md)). The user reopened the
  row on 2026-12-01 to repair the review defects and deliver names, coherent
  splits, probe consolidation and remaining determined maintenance work.
  - **F1 — repairs (`dd324eaa`):** URI fixtures encode reserved characters,
    with explicit `#`-ancestor cases. Root pytest policy uses importlib even
    with cleared `addopts`, so same basenames coexist across departments.
    Existing fixture-type imports name their test owner. Six reserved-path
    and eight collision/routing cases exercise the two fixes; original fault
    controls fail the retained assertions.
  - **F2 — names and Python families (`cff4152a`):** 34 filename migrations
    remove misleading/redundant prefixes. Six large modules split by guarantee:
    dispatcher admission/audit/bulk/shutdown; plan-review limits by component;
    post-execution authority/recording/verification/runtime; executor
    nonbyte/progress/root authority; settlement capacity/composite/effects/
    nonbyte; web drain timing/execution/inventory. All 660 moved test functions,
    parameters, assertions and setup dependencies are reconciled. Five shared
    helpers retain their definitions; the opt-in root-hold fixture stays local.
    Gallery remains intact because its large blocks share meaningful setup.
  - **F3 — probes (`b5a6d346`):** native ESM fixture graphs replace duplicated
    import rewriting, with explicit collaborators and parent cleanup on success,
    failure and timeout. Setup exposes eight form and 56 app scenarios;
    bulk rail/app have two independent required nodes. Setup stays supplemental.
    All behavioral assertions survive, including the aggregate callback witness.
    Six loader controls cover spelling, collaboration, module identity and
    cleanup. Only the declared regex harness check is retired, replaced by
    native linking and a retained adverse behavioral assertion. Specialized
    focus/event/timer models remain distinct; probe containment is unchanged.
  - **F4 — helpers, guide and investigation (`aecdacef`):** maintenance layers
    share equivalent private main-plus-WAL reads and exact file-byte census
    helpers; their scenario bodies and distinct constructors remain. TESTS puts
    execution guidance before detailed references and documents direct-directory
    collection alongside the existing department filter, without another hook.
    Historical material and existing anchors remain. Executor native/private
    state witnesses and database primitive/workflow/CLI tests cover distinct
    obligations; no equivalent replacement detector or justified public hook
    was established. Retain them. Optional private-progress rewriting was not
    required for this investigation; no speculative coverage reduction shipped.
  - **Final gate:** 7764 ordinary serial passes, four existing privilege skips
    and 36 headed deselections; 13 import contracts kept. Complete collection
    is 7804 cases in 163 modules. Against the reopened baseline, the only net
    additions are 14 repair cases and 70 scenario/control nodes; no behavioral
    detector was retired. Each outcome received fresh independent review, then
    the integrated checkpoint passed its normal entry-point/marker/routing and
    bounded xdist review. [EV-0049](../evidence/EV-0049/README.md) records exact
    commands, reconciliation, controls, review corrections and limits.
  - **Boundaries retained:** product and tooling sources, frozen custody
    authority, live-data protection and headed witness bodies are unchanged.
    Headed execution was not repeated; all 36 headed cases still collect.
    No task branch/worktree or push. Workspace Holds, the Unowned timing flake
    and R1's release note remain with their owners. A7 and other product
    checkpoints were not advanced. Task-owned scratch is compacted into the
    evidence record and removed at closeout.
- **M2-A7 One table component** (complete, closed 2026-12-02; `196dd6ac`,
  `0b2104c0`, `b955e000`, `ea3ed126`, `15e401f4`). Setup's Recent pairs and
  batch are instances of `data_table.js`, so no native table remains, and every
  instance supplies its row height (the 28 px default and the `--row-h` token
  are gone). A flat instance publishes its rows as one window of at most 256
  with inert fillers after them; its row-action mode paints hover, press, focus
  and disabled on the whole row from one rule block, keeps rows by key and
  forwards a row click to the row's one button. Recent pairs is a row-action
  instance keyed by mapping; the batch is flat and rebuilt per render.
  - **Interpretations at first use:** the component root is a `rowgroup` and
    the page owns the `role="table"` wrapper, header row and column template;
    there is no line-count option, since two lines are page content in a
    56 px row. The Expansion's same-index reuse became keyed reuse at review,
    restoring Setup's move-only-when-out-of-place order.
  - **Preserved:** only both-Online pairs select; batch frozen values,
    receipts and remove rules; full-row pointer states; inert slots; tree
    mode, `table_controller.js`, review behavior, `app.js` and the Setup model
    unchanged; every Setup headed expected value unchanged.
  - **Gate:** met.
    - The static check `test_m2_a7_shipped_assets_build_no_native_tables`
      finds no table element, markup or table type selector; it does not see
      dynamic tag names, `insertRow` or `display: table`.
    - The component probe covers both modes, keyed placement and the rule
      block; Setup headed is the token witness and passed its geometry.
    - 8121 ordinary tests passed (four privilege skips; Node probes and the
      review parity probe ran); 13 import contracts kept; all 12 background
      headed journeys, including Setup and shell, passed after `15e401f4`.
    - Each commit had a fresh review. The checkpoint review ran eight scratch
      headed checks in WebView2: no page errors (48-row scroll included),
      exact accessibility counts with no filler nodes, full-row hover and
      press over the select, no list Tab stop or arrow travel, fillers not
      hit, and an unclipped remove focus ring. Focus lost on an availability
      refresh is older than A7.
  - **Residuals:** [Unowned](#unowned) "A7 review residuals". Sorting, D1–D4
    tables, the volume overview and the inherited Unowned items stay
    non-goals.
- **M2-A8 Physical-disk scheduling** (complete, closed 2026-11-27;
  `4e80056d` to `7da7af2e`, review fixes to `35bf01d2`). Sessions whose roots
  sit on one spinning disk run one at a time in the process; NVMe and other
  non-spinning roots are not ordered. Every registration supplies a reader that
  resolves the checkpoint's roots to physical disks at each start attempt, from
  their paths rather than a volume captured at admission, so a letter change is
  followed; the keys are opaque, kept apart from custody resources, and never
  stored. A failed or malformed reading means no keys, never a refusal. Only
  local volumes are read, so mapped, `subst`, UNC and unassigned roots get no
  keys without I/O. An inventory or integrity binding is found at its current
  mount, by its recorded mounts first and then every drive letter. The native
  reads live in core, which also lists drive letters for inventory's resolver;
  a disk counts as spinning unless it is a non-USB disk reporting no seek
  penalty. Behavior and limits are in [CORE](CORE.md),
  [DISPATCHER](DISPATCHER.md) and [WORKFLOWS](WORKFLOWS.md).
  - **User decisions (2026-11-27):** keys serialize within one process only
    (one dispatcher per product process), and volume custody stays the only
    cross-process lock; the fixture is disk 0, a SATA HDD carrying `J:` and a
    4 GB `M:`.
  - **Gate:** met. Every injected-reader clause maps to a named test in
    `tests/dispatcher/test_scheduling_keys.py`, nine scheduler mutants were
    killed, and `tests/workflows/test_disk_scheduling.py` serializes `J:` and `M:`,
    overlaps two NVMe roots and falls back on an injected unreadable read
    through real topology. [EV-0046](../evidence/EV-0046/README.md) ran the
    real inventory pair through the service in 3 of 3 runs each way. 7558
    ordinary tests passed with the seven known interpreter-bound failures, and
    13 import contracts were kept. Each outcome and the whole checkpoint were
    independently reviewed.
  - **Fixed in delivery:** [BUG-0325](BUGS.md#bug-0325), a remounted binding
    getting no keys; the drive-letter consolidation (`35bf01d2`, user
    direction 2026-11-28).
  - **Moved out:** limits now live in WORKFLOWS (link roots, the letter scan
    and a spun-down disk, mapped and `subst` tested by fake) and DISPATCHER
    (cancel settlements take no keys, a non-`Exception` reader stops the
    scheduler, about K² reads with no bound tested). The quiet advisory for an
    unreadable key rides with the drive-type notices and estimates item.
- **M2-A9 Capacity decision** (complete, closed 2026-12-02, reopened for
  A9e and closed again 2026-12-03; follow-ups `aface8f8`, `f84bf961`,
  `a6f8866d`; start-response
  split `60076534`, guidance `eac43431`, lazy loading `f4080f5c`, bounds
  `f3b05d38`, profile `e0e8c9c9`, notices `5709b5dc`, full-rail fixes
  `1c7dcf11` and `cc56bc09`; register records `518322ad`, `a8a90649`,
  `904125c6`, `f3e99e3b`). The task bound is 128 with a bridge handler ceiling
  of 144 and a start-response cap of 304. The profile, drivers and the 128
  remeasure are in [PERFORMANCE](PERFORMANCE.md#task-capacity--2026-12-02)
  and [EV-0052](../evidence/EV-0052/README.md); the planner investigation is
  in [EV-0051](../evidence/EV-0051/README.md). Closed on the profile, the
  shipped bounds and notices, and the optimization decision (A9a, A9b and no
  row for the rest).
  - **User decision (2026-12-02, planner).** Two optimization rows, A9a then
    A9b, implemented before the profile and bounds. After remeasurement the
    remaining planner and adoption costs, about linear at the fixtures'
    depth, get no row and are recorded in [Unowned](#unowned) (12.3 s planner,
    83 s whole review at 100k/30k files,
    [PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02)). Observation
    caching is not A9's.
  - **User decisions (2026-12-02, start responses).** Desktop start paths
    added start-response entries without checking the 48 bound, and an
    executed task held two until Close, so inventory Refresh was refused with
    26 of 48 task slots used. A9 fixed the accounting on every start path,
    then split the pools: task start and execution entries are bounded by the
    task limit, at most two per task, through the existing one-session
    guards; the 48-entry pool holds only Refresh, integrity and visibility.
    DEFENSE, ARCHITECTURE, INTERFACES and BRIDGE state the split.
  - **User decisions (2026-12-02, bounds).** Task bound 128, handler ceiling
    144, lazy review loading, and a start-response cap of exactly 304
    (2 × 128 + 48, raised from 256). The setup batch stays at 48 pairs.
    The false "Completed." status for an unloaded review is fixed. Notices
    are the README (128-task limit, reviews load on selection, memory follows
    rows) and a full-rail message ("All 128 task slots are in use. Close a
    finished task, then try again."); no in-app rows notice and no
    `list_tasks` change. BRIDGE, DEFENSE §1.3 and INTERFACES restate the
    bounds (144 handlers, 64 browser attempts, 64 command posts); B6's close
    criterion names the handler ceiling without a scope change.
  - **Lazy loading.** An unselected, never-loaded completed plan shows "Plan
    ready" with no counts. An execution card with no review keeps its
    session-state title; that case exists only in test harnesses (accepted
    deviation).
  - **Accepted residual (128 bound).** Sessions reserve their volumes, but
    canceled pending sessions end without a reservation, so a bulk cancel
    could end more than 64 sessions together. The excess releases are refused
    locally before sending, and each task keeps its terminal state and
    offers Retry. No current UI path does this; B6's Stop all could, so it is
    a B6 input.
  - **Recurrence pause (2026-12-02).** Mechanism: the full-rail text states a
    fact, but each place that showed it kept it for its own lifetime and so
    outlived the fact once a slot freed (instances: host status after a
    refused New task, Plan again form and review message, a refused batch
    row's detail, and a create refusal delivered after a close, inferred).
    User decision: one owner for the fact. The renderer keeps one full-rail
    state that every `task_capacity` refusal sets; a freed slot, a successful
    start or a definitive non-capacity failure of a slot-taking start clears
    it, and each place returns to its lasting text unless another writer has
    changed it. A refusal that lands after a slot freed shows generic text.
    The failed slot-taking start was added by in-turn adjudication. Fixed in
    `1c7dcf11` (host status) and `cc56bc09` (the owner).
  - **Review dispositions (user decisions, 2026-12-03).**
    - Fixed on `milestone2`: (1) in `aface8f8`, (2) in `f84bf961`. Recurrence
      pause: (2)'s review found a second instance of its mechanism, page
      gates reading the stale review summary where `task.executionStarted`
      owns the fact. Row and scope selection stayed editable on a stale
      summary, and a click during the run showed a false "Selection response
      was refused. Reloading review…". User decision: one owner of the fact.
      Both writers of `executionStarted` also mark the shown summary
      committed, so every selection gate follows with no per-gate edit; the
      failed-read Reload view keys on the summary's execution session. Fixed
      in `a6f8866d`.
    - Accepted residuals (user rule 2026-12-03: accept what normal use cannot
      plausibly trigger; pre-existing, measured in-process with the real
      service, no WebView2 run). (a) A read landing between the drain's
      execution publish and `mark_selection_committed` (`drain.py`
      ~2252-2260, no lock spans both) returns "reviewing" with the
      execution's session and would re-open row and scope selection until the
      next read. The natural gap measured 0.7-4.2 µs with no read landing in
      it under a hot reader; the page needs three bridge round trips (several
      ms) inside it, and its window read conflicts after the mark. Edits are
      refused with no effect. (b) A start answered "frozen", then a failed
      reread, leaves selection editable until rail adoption. The desktop
      cannot send such a start: only the CLI's non-task start commits a plan
      that way, in its own process.
    - The two follow-ups, as decided: (1) after a task's inventory
      Refresh, the lifecycle's same-kind guard in `begin_task_followup`
      (`task_lifecycle.py` ~443) admits a second `task-execution` claim when
      called directly; only the adapter's own preconditions refuse it. (2) After
      a read review's refresh fails following Execute, the page keeps the
      pre-execution summary with Execute enabled; clicking it is refused (no
      second effect) but shows "Execution did not start. Selection remains
      editable." and the card reads "Error" although the execution succeeded.
    - Accepted: a refused terminal release reads "Task recovery paused. Select
      Retry updates on this task."; a refused batch row shows the full-rail
      text only as its tooltip and accessible description; the
      inventory-capacity message does not name Rebaseline; "Close a finished
      task" cannot be followed literally when every task is live or queued.
    - The close/create task-list race rides along with M2-B6.
- **M2-A9a Plan derivation scaling** (complete, closed 2026-12-02;
  `f654c6a2`, `470800a0`, `4b25873f`). Directory cleanup indexes blockers,
  direct children and removals once by ancestor key through the new core
  helper `relative_key_ancestors`. The rename search indexes stored pairs by
  source identity once per plan. Bounds are in [PLANNER](PLANNER.md).
  - **Preserved:** every plan is byte-identical and raises the same
    exceptions, for the planner's typed inputs. Pair identities are exact
    `FileIdentity` values, as `snapshot_mapping_snapshot` enforces on the only
    production path (decided at the rename commit's review).
  - **Gate:** met.
    - 340 fingerprint vectors (`tests/planner/test_plan_vectors.py`) were
      committed on the unchanged product and are untouched since.
    - The helper has a property test, and counted call events at n and 4n
      stay within 5× on empty-directory and rename fixtures.
    - A one-off differential over many seeds matched.
    - A fresh reviewer per commit ran mutants and controls.
- **M2-A9b Quarantine scaling** (complete, closed 2026-12-02; `e0e28571`,
  `c46c5f9b`). `quarantined_operation_ids` walks each operation path's
  ancestors against the blocked sets and tests a destructive path against
  the blocked targets' ancestor closure. With nothing blocked it walks no
  ancestors (`c46c5f9b`, fixing a preflight slowdown that the checkpoint
  review found).
  - **Gate:** met. The result agrees with a naive oracle in both overlap
    directions. Counted call events at n and 4n blocked grow 4.04× (the base
    grows 14.96×), and seven of eight mutants were killed; the survivor is
    provably redundant.
- **A9a/A9b checkpoint review** (2026-12-02). A fresh whole-checkpoint review
  found no correctness, safety or equivalence regression.
  - **Differentials:** base and candidate differed nowhere across 7,000
    Unicode-heavy and duplicate-record cases, comparing fingerprints,
    projections, exceptions, quarantine and selection.
  - **CLI runs:** child-process `sync` runs (junctions, deep and Unicode
    trees, renames from stored correspondence, additive runs, immediate
    reruns) printed identical fingerprints to the base, and reruns were
    no-ops.
  - **Assumptions:** folding maps every code point to exactly one code point
    (checked over all code points).
  - **Verification:** planner, core, workflows and preflight departments:
    3158 passed, 1 skipped; 13 import contracts kept.
  - **Remeasurement:** results are in
    [PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02) and
    [EV-0051](../evidence/EV-0051/README.md).
  - Pre-existing findings are fixed by A9c and A9d (user decision,
    2026-12-02).
- **M2-A9c Planner record and collision fixes** (complete, closed 2026-12-02;
  `cf092326` collision rows, `6494e947` canonical spelling, `e509e955` source
  directory ancestors, `f3be0f50` sibling cleanups). User decision
  (2026-12-02): fix every pre-existing planner quirk found at the A9 review,
  including those production cannot reach. Fingerprints changed only for the
  inputs each fix names; each commit lists its changed vectors and why.
  - **Shipped:** each blocked row of a source case collision carries its own
    record's spelling and stat; `FileRecord`, `DirRecord` and
    `UnsupportedRecord` refuse a `rel_path` that differs from its canonical
    spelling (unreachable; the scanner always spells `\`); the planner
    requires every ancestor of a source directory (unreachable); a parent's
    cleanup depends on every child cleanup whose exact parent spelling
    matches (unreachable for execution).
  - **Not a defect:** the planner/workflow split of unsupported entries
    stays as PLANNER states it; PLANNER gained a sentence and the two
    vectors keep their pins.
- **M2-A9d NTFS path-key fold** (complete, closed 2026-12-02; `c35707d9`).
  `rel_path_key` follows CORE's Windows/NTFS one-code-point case mapping
  through a static upcase table in core, replacing Python `upper()`, which
  differed on 559 code points and left mappings holding such names failing
  closed and never converging. `FilterSet.excludes` uses the shared fold.
  - **User decisions (2026-12-02):** the path-key format goes from 1 to 2 and
    unreleased ledger v5 is amended in place: the v4→v5 step rekeys
    `inventory.rel_path_key` and `locations.volume_relative_path_key`. A
    development v5 ledger stamped path-key 1 is refused and needs a reset.
    When two rows in one location land on one key, the migration keeps the
    row whose file is present and drops the other with its cascade; two
    locations on one volume keep the latest `last_seen_at`, then the lower
    id. The pre-migration backup keeps the dropped rows, startup is never
    blocked, and any other row removal rolls back.
  - **Accepted residual:** NTFS volumes formatted by older Windows, and
    exFAT, ReFS or SMB targets, may fold slightly differently; the failure
    stays a refusal. Case-sensitive NTFS folders failed closed the same way
    in the checkpoint review's directory cases; file-level cases there are
    inferred. This replaces A3's residual that keys follow the release
    interpreter's Unicode tables.
  - **Accepted residual (user disposition, 2026-12-02; DEFENSE §2.5.4
    best-effort import):** the location keep rule can drop the location that
    owns a mapping, so its runs, operations and correspondence stay only in
    the backup and the next sync rebuilds the mapping. It needs one root
    recorded under both spellings of a Greek iota-subscript name. No further
    migration refinement (preferring the mapping owner, merging locations,
    rekey-and-rebuild) unless a later identity change makes collisions
    common.
- **M2-A9e Plan review from scan evidence** (complete, closed 2026-12-03;
  product `5e466e63`, remeasure `b567b875`, unlisted target folders
  `3c307ca5`, scanner records `e6f8ec9f`, unrepresentable root `1a6053e7`,
  Execute guidance `a3051a1f`; records `eaccee1e`, `005c19e3`, `652f435b`,
  `928ee528`, `42588b6e`). Plan review stops observing per subject: review mode
  judges source, target, prior-target and parent facts from the scans,
  extending what NOOPs already do (PREFLIGHT "Repetition And Freshness"),
  plus a fresh run-level judgment. Replaces the Unowned "Review observation
  cost" entry (50.5 of 83 s at 100k/30k files).
  - **User decisions (2026-12-03):** review observation is not a safety
    gate; execution preflight and the executor's per-operation guards stay
    exactly as they are and re-observe everything fresh (DEFENSE §5.4).
    Cutting the review's observation time makes the presented plan more
    current instead of re-checking facts seconds old. Fresh
    at review, run-level only: roots and volume binding, free space, trash
    location and writability. No per-subject or per-directory partial
    rescans. Orphan-temp enumeration at review runs only when required bytes
    exceed free space (lazy), so the nearly-full fix stays. Representability
    becomes a pure length check of changed destinations against the target
    profile, no I/O. DEFENSE §1.3 gets a descriptive correction: the review
    plan retains no per-subject observations, and its smaller charge is
    accepted. Root authority (ARCHITECTURE §3.3) is unchanged.
  - **Design (inspected `c06ff000`):** the change is confined to the
    `plan_review` branches of `modules/preflight.py`; execution mode,
    workflows, core, executor and interfaces are untouched. Every mutating
    executor kind has a conditional primitive or final guard (UPDATE's
    replace and DELETE's file unlink are guard-then-act, the existing EW-3
    residual, not widened). Profile at 100k/30k (scratch volume, diagnostic):
    75.0 s, of which per-subject `stat` 40.6 s; a prototype took 31.9 s. On
    an all-NOOP mirror the saving comes mostly from the lazy temp
    enumeration (14.4 to about 7 s at 20k files).
  - **Gate:** a counted witness that review makes no per-subject
    observation (counts equal at n and 4n, fake and native); drift between
    scan and Execute, including after review, refuses the whole run with no
    target change and no executor call; incomplete and scoped scans keep
    their refusal rules; execution-mode observe and preflight results equal
    between base and candidate; PREFLIGHT, WORKFLOWS, PRESENTATION, FEATURES
    and DEFENSE §1.3 restate the review promise; scan-to-review remeasured at
    10k/30k/100k against the 83 s baseline with the saving attributed.
  - **Non-goals:** admission caching, partial rescans, execution-preflight
    speed-up (measured 52-55 s at 100k, EV-0053), planner and adoption
    secondary costs, new refusal codes.
  - **Gate:** met. Counted witnesses (fake and native) hold; drift before
    and after review refuses at Execute before any effect (12 cases); the
    execution-mode differential matched on 10,384 vector comparisons;
    [EV-0053](../evidence/EV-0053/README.md) remeasured 100k/30k at 80.1 to
    32.4 s on the same volume (10k 8.3 to 2.9 s, 30k 24.9 to 8.6 s, mirror
    16.9 to 7.4 s), saving attributed to per-subject `stat` (48.8 s) and the
    lazy temp scan. Each outcome had a fresh adversarial review with
    mutants; a whole-checkpoint review drove the real CLI with drift,
    junction, ACL and Unicode cells.
  - **Whole-checkpoint review (2026-12-03), user decisions:**
    - F1, regression: a changed item into a target folder the scan could
      not list showed ready at review and was refused at Execute on every
      retry; the old per-subject stat was the only catch. Fix: the plan
      workflow passes review preflight the target folders the scan did not
      enumerate, and review refuses changed items at or under them with
      `incomplete_target_scan`, no I/O. This widens the design to the
      workflow's preflight call and the Preflight protocol.
      Fixed in `3c307ca5`. A review refusal blocks the whole plan, so one
      change into an unlisted folder now stops unrelated work too
      (FEATURES "Validated Safe-Subset Execution" says so).
    - Recurrence pause (2026-12-03; user decision: the scanner records
      them): F1's review found a
      second instance of its mechanism. A9e left review with no evidence for
      target entries the scanner drops without an unsupported record, so
      such a plan shows ready and Execute refuses on every retry. Instance:
      `scalar_unrepresentable` (`scanner.py` ~955-957 folders, ~998-1000
      files), reproduced with the real CLI for a target file dated before
      1970 and a folder dated 3000; pre-A9e review refused both. Common
      choke point: which scanner warnings mean "no evidence for this target
      path", now hard-coded to two codes in `unenumerated_directory_keys`
      (`core/models.py`). Decision: the owner fix. The scanner records an
      entry it cannot represent as an unsupported record instead of
      dropping it, so the planner blocks or quarantines that item and the
      rest of the plan still runs. It applies to both sides; a source
      entry dated before 1970 then shows as blocked instead of being
      silently left out (inferred before the build). The location root
      cannot be an unsupported record; user decision: an unrepresentable
      target root counts as an unlisted root, so review refuses the plan
      with `incomplete_target_scan` (a bad source root already plans
      nothing).
      Fixed in `e6f8ec9f` (all seven non-root scan sites) and `1a6053e7`
      (root). These entries reuse the `unknown_type` reason, since a new
      reason would change the persisted evidence format, so desktop
      inventory detail shows "Unsupported reason: unknown_type" (accepted);
      the warning line names the cause. `path_unrepresentable` entries stay
      unrecorded (no record can hold the path; no clash reachable).
    - F2, pre-existing, now the usual drift path: a drift refusal at Execute
      gave no next step. Fixed in `a3051a1f`: the rerun line when every
      refusal is a change since the plan, the resolve line otherwise; a test
      classifies every `RefusalCode`.
    - Accepted residuals: a destination at the 32,767-character limit passes
      both preflights and fails at copy as one failed item, since temp and
      trash names add length (pre-existing, safe); the over-long refusal
      prints the whole path without "at", "Phase: execution-preflight"
      prints on the prompt line, and review shows NFC and NFD twins alike.
- **M2-A13 Ownership consolidation** (accepted and active, user direction
  2026-12-03; high risk). Segment A's three recurrence pauses shared one
  mechanism: a fact kept in several places, each copy outliving it. The
  consolidation review after A9 found the same structure in the desktop adapter
  and the frontend, which Segment B builds on next (task starts and closes, the
  task object). Each fact gets one owner, so a further copy cannot be written
  without touching it. Two outcomes run in parallel; the wire does not change
  beyond A13a's start race codes.
  - **M2-A13a Desktop adapter** (complete, 2026-12-04; `e1fd401a`..`df5b8d96`).
    Each desktop task fact has one owner. The lifecycle owns task existence
    and its slot: one insert, one removal (`_release_slot_locked`), and a
    closing task stays counted until the registry detaches it, which removes
    B6's close/create race by construction. One lifecycle `_begin_start`
    claims every start; one service `_start_task_session` holds the one
    `abort_task_start` call; one registry `_start` holds the one
    `_StartResponse` constructor; the registry's `_drop_task` writes the close
    tombstone and removes the task, its views and its responses; the service's
    `_drop_task` alone drops per-task service state. INTERFACES "Task
    lifecycle ownership" owns the drop order. The dead `start_task_plan` path
    is deleted, its two guarantees (failed candidate dropped; failed Setup
    start's queued events discarded) hold on the live starts, and SH-G-8 v1
    closes as [EV-0054](../evidence/EV-0054/README.md). Every lifecycle start
    claim and start replay refusal maps through one table (user decisions
    2026-12-03 and 2026-12-04); CHANGELOG lists the start race codes, the only
    wire change.
    - **Gate met.** Source at `df5b8d96`: one `_StartResponse(` and one
      `abort_task_start(` call in product code; task slots removed only in
      `_release_slot_locked`; the registry's task pop, view pops, tombstone
      write and per-task response pops only in `_drop_task`. Three response
      removals outside a task drop stay by design (a failed unretained start
      leaving, `begin_close` at shutdown, a close failing during shutdown),
      and `begin_close` clears both view maps. Close/create interleaving,
      post-detach fault, failed-start guarantee and real-service race tests
      pass; `tests/interfaces` 2710 passed, `lint-imports` 13 kept, evidence
      check clean (54 records), and the headed task-shell (2) and transport
      (6) tests passed at `8a9c43af`.
    - **Accepted residuals:** a same-command retry attaching after the first
      attempt's claim was released, before its response completes, gets
      `internal_error`; a failed slot release leaks that slot until restart;
      in a failed start's deferred-cleanup window a Refresh or integrity start
      on an ineligible task gets `command_conflict`, not `task_unavailable`.
      Not taken: the close-to-start-response coupling, the service's unlocked
      dict reads and recalibrating custody. Review commitment moved to M2-B5;
      the execution start cleanup gaps are [Unowned](#unowned).
  - **M2-A13b Frontend task record** (complete, 2026-12-04;
    `b0162e41`..`c5c0677c`). The task becomes snapshot, review,
    attempts and causes, read through accessor functions;
    `executionControlState`, the revision counters and the full-rail registry
    go. One function turns a cause into wording. Closes on: no code compares
    message texts.
  - **A13b design** (2026-12-03, at `0d3160f4`; user decisions the same day).
    Facts and owners:
    - Snapshot part, written only by the adopt functions: session identity
      and summary, the live v5 snapshot, the execution session's last
      snapshot. Session state, execution session state, control state,
      `executionPhase` and both presentations are derived accessors, never
      stored. The phase is "exists" (an execution session id is known, or
      the review summary says committed), "admission-unresolved" (this
      page's Execute admission is submitting or uncertain) or "none".
      Readers that decide on the admission or the execution use its
      one-line accessors (`executionExists`, `admissionUnresolved`,
      `admissionUncertain`, `executeAttemptOpen`); none reads the attempt
      state itself. A forced Plan read rebuilds the review without a pending
      action, so the review controls that gate on `review.pending` (rows,
      scope, search, filters, Go to current, sort, Execute, Plan again, the
      row menu) also gate on `executeAttemptOpen`. The one writer of the
      execution session settles any Execute attempt for that Plan as
      accepted, so the first two never hold together; every proof of the
      run (list, Plan read, snapshots, linked verification) goes through it
      (user decision 2026-12-04). When it records an execution while the
      task is still listed on its Plan session, the page reads the task list
      to move the task, and Close and Plan again wait for the move
      (2026-12-04, "Narrow fix, record rest"). The user waived the
      recurrence acceptance test for this mechanism on 2026-12-04; its
      remaining Verify-move gaps are [Unowned](#unowned).
    - Review part: plan and inventory reviews, each carrying its own session
      id, the original execution fact, the work pane and one automatic-review
      cadence object. Loading flags, follow target and the pending mirror are
      derived.
    - Attempts part: start (with its recovery), execution, execution control,
      inventory action, close (one object with a state) and drain.
    - Causes part: every message holder stores a frozen `{code, params}`
      from a closed table; one `wording(cause, context)` in `causes.js`
      renders text, and `ERROR_MESSAGES` moves there for the bridge to
      import. Wire free text rides in `params` and is never compared. One
      exception, by user decision 2026-12-04: a full-rail cause carries a live
      `isHeld()` check and a table-cause fallback, because `cause()` deep-copies
      params and a fact's identity cannot survive; `cause()` and the holder walk
      refuse a function param on every other code.
    - Full-rail notice: one app-level fact with today's set and clear
      events; each place stores a capacity cause that reads it at render
      time; a capacity token replaces `freedTaskSlots`.
    - Revision counters leave the record and all flow code; each protection
      becomes an identity token (`read_token.js` slots) renewed where the
      counter was bumped and compared where it was compared. Folding the
      stillCurrent conjunctions into one capture/current lease moves to
      A13c. Wire revisions stay.
    - Exceptions: the bridge's wire-envelope check is the one named exception
      to the text-comparison gate; the `"Starting..."` check becomes a
      `data-state="starting"` marker that `index.html` sets and that the
      host's two writers and every page write clear.
  - **A13b gate:** a static test and probe-time invariant with a ratchet
    allowlist that ends at the one exception; no `executionControlState`,
    `railFull`, `freedTaskSlots` or client revision field; every counter's
    protection kept, proven per token kind by a probe that fails when that
    kind never renews (or, where a detail object's identity replaced the
    counter, by a probe that fails without that check); every remaining
    client counter increment listed with a reason;
    every expected text byte-identical; wire untouched; the ordinary suite,
    `lint-imports` and the headed gate green. The "no client revision field"
    clause is met after step 11 F4: the increment list holds only kept
    counters (the highlight step count `previous.version`, the
    `table_controller.js` window generation, the bridge drain and release
    epochs, the theme generation and the readiness revision) and the Setup
    non-goals (`form.revision`, `form.source.revision`, `row.revision`,
    `row.admissionRevision`, `pageBatch.generation`, `defaultSetupRevision`,
    `recentPairProbeRevision`).
  - **A13b gate layers** (settled at step 2, 2026-12-03). The static scan
    finds comparisons, membership, switches and sets on text (prose
    literals, wording constants, `wording(` calls, DOM text read outside
    `render.js`); its ratchet ends at the one named exception. Holder
    presence, holder copies and holder-to-holder comparisons belong to the
    probe-time invariant (step 7): every message holder is null or a frozen
    cause from the table. It covers at least `task.causes.error`,
    `task.causes.inventoryError`, `task.causes.closeMessage`, the per-render
    view's `closeBlockReason` and `setup.batchMessage` (derived since step 4),
    `task.form.actionMessage`, the `message` of
    `task.releaseRecovery`, `task.closeRecovery`, `task.startRecovery`,
    `review.recovery` and `bulkControl.recovery`, `review.message`,
    `review.follow.message`, `review.reload.message`, the plan and execution
    detail `message`, `attempt.message`, `attempt.recovery.message` and the
    batch rows' `message`; the invariant walks the record and each task's
    per-render view rather than trust
    this list where it can. Display-only dedupe of rendered text (the
    inventory and plan status lines) moves into one `render.js` helper, as
    render memoization does, so it needs no exception. The `railFull` text equality (`app.js` ~130,
    ~139) is retired by the "no `railFull`" clause, with a static check that
    landed in step 10 (`test_retired_page_state_names_are_absent_from_shipped_assets`).
  - **A13b step 11** (user decisions 2026-12-04). Counters become read-token
    slots in four families (F1-F4), swapped in place; the lease fold goes to
    A13c. All four families are done. One parameterised test makes each
    token kind inert in a patched `read_token.js` and expects its named
    probe to fail. The table owner
    epoch becomes a slot in F4; `table_controller.js` generation and the
    bridge and theme transport counters stay. The retired-name check grows
    each family. A static scan pins every client increment (`++x`, `x++`,
    `x += 1`, `x + 1`, `(x ?? 0) + 1`) of a value whose last name ends in
    revision, generation, epoch or version to an exact asset-and-lvalue list,
    each with a reason, grouped as F2-F4 (shrinking by family), kept counters
    and Setup non-goals. The highlight step count (`previous.version`) is
    kept: it counts queued presses and is read as a count. Limit: the scan
    cannot see a counter stepped by another amount, through a helper, or
    under a name without those suffixes.
    - F1: the task-mutation, setup-read and inventory-detail kinds are
      slots. The Plan and execution detail counters went instead of becoming
      slots: each renewal coincided with replacing or clearing the detail
      object, which is never reinstalled, so the read's own detail identity
      was already the guard (an inert-kind mutant passed the whole suite).
      The execution detail's final repaint check now uses that identity too.
      A probe case resolves an older Plan and execution detail read after a
      newer read of the same row; it fails if the identity guards are dropped
      from the Plan read or from the execution read's reply or repaint check.
      Dropping it from the execution read's failure path only marks the
      replaced detail object, which nothing holds, so no case can see it.
      Inventory detail keeps its slot: two off-window focus reads both hold a
      null detail, which a new probe case covers. The startup baseline was
      already witnessed by the `manual-close` startup case. `taskWith` in
      `task_fixture.mjs` spreads `attempts.start`, so a copied fixture shares
      its setup slot; that is fixture-only.
    - F2: `navigationRevision` is the page-wide `view` slot and each task's
      `paneRevision` the `pane` slot, renewed at the old bump sites only
      (linked verification renews the pane alone; switching panes renews
      both). Witnesses: `view` is the `late create must not steal navigation`
      case (task shell probe); `pane` is the `pane` boundary of the Inventory
      Follow case. Writes that change the selection or Settings without a bump
      stay unbumped, as before: the list read's selection clear and fallback
      selection (`refreshTasks`, two writes) and `createBlankTask`'s selection
      and Settings clear after a create. Not fixed here. Renews no probe kills,
      on base and candidate alike: both renews in `switchTaskPane`, the
      `closeRetainedTask` fallback renew, and the `inventoryForeground`
      navigation compare; the per-kind gate is met. The table-loading
      instrumentation maps the view token to a counted integer for its
      unchanged `navigation_revision` field. `taskWith` spreads `review`, so a
      copied fixture shares its pane slot; fixture-only.
    - F3: each review's `actionRevision`, `windowRequestRevision` and
      `highlightGeneration` are its `review-action`, `window-request` and
      `highlight-run` slots, and its Follow object's `generation` is a
      `follow` slot (`follow.reads`), renewed at the old bump sites only; the
      highlight run stays out of the owned check and in the current check. The
      Plan detail stores the action token. Both review builders create the
      highlight slot that `?? 0` used to default. The Inventory review carries
      its whole Follow object, slot included, as before; a rebuilt Plan review
      gets a fresh Follow slot where it copied the number, because no check
      compares one review's Follow value with another's. Witnesses (Inventory
      probes unless named): `review-action`, `action invalidates the menu`;
      `window-request`, a new case, `the cancelled overlay read is reread`; `highlight-run`,
      `retired keyboard receipt cannot paint`; `follow`, the task shell probe's
      `the stale anchor reply cannot navigate after a newer follow generation`
      (now checked before the next anchor is awaited), with the Inventory
      `blocked scroll-away retires Follow reads` as a supplement. The menu
      invalidation case used to set the action to 20 and restore it; it now renews the action and restores nothing.
      Count assertions on the Follow value became changed and unchanged
      assertions. Renews no probe kills, on base and candidate alike (base
      kills from the increment allowlist alone do not count): the Plan close
      and execution control action renews, `cancelPlanViewport`, and the
      `changePlanView`, `revealPlanMoveDestination` and Execute Follow renews.
      `cancelInventoryWindow` is newly killed by the window case. When the
      session changes, `inventoryFollow` replaces the Follow object with a new
      one holding a fresh slot, so the pending read no longer matches it in
      the dedupe (the old number restarted at 0 and could collide) and a read
      is queued for the new session; that is intended identity semantics, and
      the read's current check already compares the session. The table-loading
      instrumentation maps these tokens to opaque identity ordinals for its
      unchanged `action_revision`, `window_request_revision` and
      `follow_generation` fields; they are no longer counts, and only
      `navigation_revision` is validated. Probe reviews that lacked these
      fields now get slots; a spread fixture shares them, fixture-only.
    - F4: the task record's `reviewRevision`, `inventoryRevision`,
      `inventoryInvalidationRevision`, `inventoryOverlayRevision` and
      `executionWindowDirtyRevision` are its `reviewLoad`
      (`plan-review-load`), `inventoryLoad` (`inventory-review-load`),
      `inventoryInvalidation`, `inventoryOverlayDemand` and
      `executionWindowDemand` slots, and the table read owner's `epoch` is a
      `table-read` slot; each is renewed at the old bump sites only and
      compared where the counter was. `inventoryForeground` stores the
      invalidation token. Demand stays a task field passed to the owner's
      `captureRefresh` and `refreshDisposition`, rather than moving into the
      owner, so no owner is created earlier than before; the owner is created
      once per task and never replaced. The Follow read still captures the
      Inventory overlay demand and compares only Plan's (an A13c input
      above). The overlay loop's self-renew keeps its extra pass. Loading
      flags stay written separately, so the Plan load's `reviewLoading` early
      return and its foreground-invalidated exit are unchanged. Witnesses
      (task shell probe unless named): `plan-review-load`, `the obsolete open
      failure cannot replace the typed refusal`, which also kills the refusal
      retire alone; `inventory-review-load`, a new Inventory case, `a retired
      load cannot start another load beside the new session's load`;
      `inventory-invalidation`, the Inventory `multiple later invalidations
      coalesce behind one full read`; `inventory-overlay-demand`, the
      Inventory `the coalesced reader performs only the latest pending
      overlay read`, while the F3 window case (`the cancelled overlay read is
      reread`) kills the self-renew alone, on base and candidate;
      `execution-window-demand`, a new check that a window read captured
      before a Gap must reread (owner level; the end-to-end wait `a newer
      dirty demand reopens the window after its read settles` also kills it
      once the owner-level checks are removed); `table-read`, `a refresh overtaken by a
      viewport cancellation rereads` (a named wait). The three "+1"
      assertions became changed assertions; no count was the behaviour.
      Per-site mutants (one renew removed, base and candidate alike): the
      refusal retire, the overlay self-renew and the owner's foreground renew
      are killed by behaviour; the Gap demand renew by its changed assertion
      on base and by the new reread check on the candidate; the Inventory
      load and lost-highlight invalidation renews only by their changed
      assertions. No probe kills the Plan load renew (only the table-loading
      anchor notices it), the Inventory close retire or the owner's cancel
      renew. The table-loading instrumentation patches the renamed load lines
      and reports `initial_load_revision` as an opaque identity ordinal.
  - **A13b non-goals:** Setup form internals beyond their messages becoming
    causes; status titles and labels that are not causes; any wording
    change.
  - **M2-A13c Shared review flows** (complete, 2026-12-06;
    `04c5846f`..`cdf111d8`; accepted, user decision 2026-12-03). Plan and Inventory share one flow each for detail reads,
    window loads, view changes and review loads, following the existing
    follow-adapter precedent. Closes on: one flow per pair with the review
    parity probe extended to each, and any guard difference between the two
    copies listed as intended or as a finding.
    - Inputs from A13b step 11: fold each stillCurrent conjunction into one
      capture/current lease over `read_token.js` slots. Plan and Inventory
      differ today (`app.js` at `1b112ec2`). Intended: a Plan review load
      checks the pane only when selected and, on success, not navigation,
      closePending or Settings (2927-2930); Inventory checks all (2345-2349).
      Likely intended: a Plan view change checks the retained task and action
      (3191-3219); Inventory checks more and forces a reload (2464-2497).
      Findings: a Plan load failure checks Settings but success does not
      (3030); Plan reloads after a load only on a pane change (3056),
      Inventory also on invalidation or navigation (2414-2415); the Plan
      window read has no pending or close-recovery conjunct (3295-3298;
      Inventory 2556-2559); execution detail lacks closePending (2853-2857);
      Plan background refresh rereads on selection, Settings or pane changes
      (2731-2735) where Inventory retires (2259-2263); the Inventory follow
      demand is captured (928) but never compared (945); 1360-1363 and
      1413-1414 change selection or Settings without a navigation bump.
      No probe kills the Plan review's action renew on Close (~1515), on base
      or candidate: a view or selection reply landing after Close starts could
      still adopt, limited because pending and the close message are guarded
      separately.
    - Design (2026-12-05, at `1c83fc87`). The record's parity probe is a
      render diff, so parity for flows is a new paired flow matrix: each flow
      on each surface is driven across select other, Settings, pane switch,
      Close start, newer action, session change and newer same-kind read, and
      a test diffs the outcomes (adopt, retire, reread, notice) against an
      allowlist tagged intended or finding. The root asymmetry is that
      `currentInventoryTask` includes `!settingsVisible` and `!closePending`
      while `currentReviewTask` does not. User decisions:
      - U1: the flow matrix is the parity close condition.
      - U2: the review-load pair shares only a load frame (owned and
        compatible leases, the forced-reload memory and the epilogue); the
        load bodies stay per surface.
      - U3: Plan reads stop while a Close is pending, as Inventory's do: the
        review load, execution detail and every other foreground read, both
        when starting and when a reply lands. This replaces the Close part
        of the intended Plan load item in the inputs above.
      - U4: selection and Settings writes without a navigation bump
        (1360-1363, 1413-1414) are recorded under Unowned unless a
        reproducer fails.
      - U5: a search typed while a view change is pending turns Follow off on
        both surfaces (Plan's order today). Whether a failed view change
        keeps the queued search (Inventory) or drops it (Plan) is settled by
        the matrix; keeping it is proposed, since dropping loses typed input.
      - U6: the lost Plan refusal race is fixed in the load frame if its
        reproducer fails on base: a forced load requested during a load is
        remembered, and the in-place reconcile recomputes the refusal.
      - U7: a Plan view change that carries on after the user navigates away
        is intended.
      - U8 (2026-12-05): a failed view change on either surface reloads the
        review once by itself, without a message; the view-unavailable
        message and Reload view appear only if that reload fails too. This
        replaces Plan's forced reload beside the message and Inventory's
        message-only failure. Fixed in step 7 with a reproducer.
      - U9 (2026-12-05): a failed review load while a read review stays
        shown shows only view_unavailable with Reload view, on both
        surfaces (no plan_unavailable or inventory_unavailable beside it).
      - U10 (2026-12-05): a stored load failure is retried when the user
        returns to the review or selects Reload view, never on a task-list
        refresh, on both surfaces.
      Steps, each its own commit: (1) the matrix, test only; (2) surface
      adapters, a `reviewLease` over `read_token.js` capture/current, the
      foreground guard fold, and the dead Inventory Follow demand capture
      removed; (3) one detail read; (4) one view change; (5) one window-read
      frame; (6) the load frame; (7) fixes, one commit each with a reproducer
      that fails on base: a Plan load failure while Settings is open leaves
      the stale review, Inventory overlay demand lost on navigation, U3, U6,
      and a witness for the Close action renew (~1515). A reproducer that
      passes on base lists its item as intended instead. Renews on rewritten
      paths are witnessed; others stay recorded residuals. Gate: a static
      check of one function per pair, the matrix allowlist with each finding
      fixed or recorded, the per-kind witness gate, `tests/interfaces`,
      `lint-imports`, table loading, and a closing headed run. Stop and
      re-scope on more than about ten unexplained matrix differences, more
      than about six single-caller adapter members per flow, a fold that
      must move a capture point, or an `app.js` that does not shrink.
    - Step 1 done: `test_review_flow_matrix.py` pins every cell per surface
      in `GOLDEN_TABLE` (flows load, first load, window, detail, execution
      detail and view; each boundary in flight with success and failure,
      and before the flow starts) and requires the Plan/Inventory
      differences to equal `ALLOWED`: 38, 14 intended and 24 findings. New
      findings beyond the design: the execution detail failure guard lacks
      the session, request, action and revision checks of its success
      guard; Plan detail reads start while a view change is pending; a
      failed Plan view change forces a whole-review load and stores Reload
      view on a hidden review; a search typed during a failed Plan load is
      lost; a Plan view change starts while Settings is open. Each is
      aligned by the shared flow or fixed in step 7, or recorded. Not
      witnessed: single guard conjuncts (boundaries are composites), the
      U4 writes, background refreshes, U5's Follow half and the Close
      action renew.
    - Step 2 done: `lease(...slots)` in `read_token.js`; foreground guards
      compare tokens through leases taken at the old capture points. A slot
      whose holder can be replaced during a read (`review.follow`) is never
      leased. 17 of 24 single-conjunct mutants survive on base and
      candidate alike, so each merge review compares conjunct sets per
      surface.
    - Step 3 done: one `readReviewDetail` with Plan, execution and
      Inventory kinds; one guard for start, success, failure and finally.
      The six detail findings moved to Inventory's behaviour. Plan kinds
      refuse to start only on a pending view change (a pending selection
      must still reread a retired detail, now witnessed); Inventory refuses
      on any pending state. Unwitnessed: execution detail starting under a
      pending execution control.
    - Step 4 done: one `changeReviewView` and `flushReviewSearch`; a Plan
      view change carries on (U7). Both surfaces: a search typed during a
      pending view change turns Follow off (U5); a failed view change keeps
      the search typed meanwhile; a search typed during a load is queued
      and sent when the load ends with the review shown, or on return to
      it; the newest typed search always wins over a kept one; no view
      change starts under Settings. Non-search Plan gestures during a load
      are unchanged. Found and left for step 6: Plan's Reload view after a
      failed load reads nothing when a review exists for the session
      (`onReloadPlan` calls a non-forced `loadPlanReview`; on base too), so
      a search queued during that failed load waits for the next gesture.
      The view-change-end flush skips the Settings check that the load-end
      and return flushes make (U7). The flush's `reload?.source !== "view"`
      gate stands in for an unconfirmed view until U8.
    - U8 done: `recoverReviewView` owns a failed view change's outcome on
      both surfaces. One automatic reload (deferred while a load runs, or
      until the user returns), no message if it confirms the view, and only
      view_unavailable with Reload view if it fails (`clearLoadError`
      removes the surface's own load error). Plan marks an unconfirmed view
      (`planViewUnconfirmed`); task-list refreshes do not reload it, return
      points recover it, and its failed recovery does not mark the window
      dirty. Residuals, as on base: an Inventory view shown and unconfirmed
      reloads on every task refresh and a failing one adds
      inventory_unavailable; an Inventory view change failing while away
      leaves view_pending, and a failed reload on return shows
      inventory_unavailable.
    - Recurrence pause (2026-12-05, after U8). Unplanned defects in one
      mechanism, who starts a review read and settles its outcome, now
      exceed the limit. Pre-existing: Plan Reload view after a failed load
      reads nothing; a kept Inventory search overwrote a newer one (fixed in
      step 4); the Inventory refresh reloads and stale messages above; a
      failed Plan load marks the window dirty and `refreshExecutionWindow`
      forces a second load; the U6 lost refusal. Caught in review of this
      row's own candidates: steps 3 and 4 and U8 each needed two or more
      rounds for reads started or skipped from a caller that bypassed the
      flow (selection reread, gestures during a load, return points, task
      refreshes, pane bounces). Owners today: `loadPlanReview`,
      `loadInventoryReview`, `recoverReviewView`, `flushShownPlanSearch`,
      `refreshExecutionWindow` and the callers `selectTask`,
      `switchTaskPane`, `adoptTask`, `onReloadPlan`, `retryReviewOutcome`
      and Inventory's `onReload`, each deciding forced or not, refusal and
      the message. Common choke point: one review read owner per task that
      every caller asks (reason: refresh, return, user reload, recovery,
      forced), which starts, defers, remembers or refuses the read and
      settles one outcome; accepted only with a static check that no other
      code starts a review read. User decision (2026-12-05): build the
      review read owner as step 6, before step 5, then continue.
    - Step 6 commit 1 done: `requestReviewRead(surface, task, reason)`
      (refresh, return, recovery, invalidated, user), `resumeReviewReads`
      and `cancelReviewRead` are the only ways to start, cancel or settle
      a review read; the bodies `readPlanReview` and `readInventoryReview`
      return results and the surfaces' `gate`, `held`, `outcome` and
      `after` decide the rest. `REVIEW_READ_SITES` in
      `test_frontend_static.py` pins every site that may open a review,
      run a read, write a loading flag, renew a load slot or build a read
      outcome cause, by enclosing declaration and count, and its mutation
      test flags 28 bypass forms; destructured parameters and names built
      at run time are stated limits. Fixed with witnesses: Plan Reload view
      after a failed load reads; Reload view that merges in place shows no
      false failure; a Plan pane emptied by a retired first load reads on
      return; an unreleased ended task recovers a view that failed while
      away. Five lines marked `A13c step 6 compat:` keep today's message
      and retry rules, the unremembered U6 request and the failed-load
      window reread for commit 2.
    - Step 6 commit 2a done: a recovery, invalidated or user request made
      during a load is remembered by strongest reason and served once when
      it settles; a failure whose rerun starts stores no message; an
      in-place merge restates the execution refusal and keeps a message
      written during the load (U6). Plan replies landing under a pending
      Close retire (U3); reads a pending Close stops are remembered and
      served once when the Close ends without removing the task. A failed
      Plan load reports once and no longer forces a window reread. The
      matrix moved nine Plan cells; the only finding left is a failed first
      Plan read while Settings is open. Recorded, inferred: a selection
      change in flight on the same review can later clear a merged refusal
      message.
    - Step 6 commit 2b done (U9, U10): a failed load beside a retained
      review shows only view_unavailable with Reload view on both
      surfaces; with none retained, the surface's own unavailable message.
      A stored failure counts only for its session and is retried on
      return or Reload view, never on a task refresh; a settled read clears
      it. Plan hides its reload message and disables Reload view during its
      own retry. The rail's read-review wording is removed; an unselected
      Inventory first-read failure reads "Select the task to retry". A Gap
      or stopped drain rereads a shown Inventory review at once. Recorded,
      pre-existing: after a Plan read finds the view changed on return,
      "Execution status refresh delayed. Select the task to retry." shows,
      but selecting the task reads nothing.
    - Step 5 done: one `readReviewWindow` with Plan and Inventory kinds
      (owner, fetch, adopt, fail; Inventory adds its invalidation capture);
      one `cancelReviewWindow`. Guards, capture points and the matrix are
      unchanged; `app.js` lost 11 non-blank lines. The kind member is
      `fetch`: a window read is a table read, outside REVIEW_READ_SITES.
      Unwitnessed on base and candidate alike: the window lease's
      `windowRequest` conjunct, the Inventory invalidation conjunct on
      session adoption, the owner conjunct on Plan's "changed" settlement,
      and a message on a changed Plan reply. Plan window reads still lack
      `closePending` (U3, step 7).
    - Step 7 done, one commit each: a first Plan read is not started while
      Settings is open and one in flight retires, so the last matrix finding
      is gone and ALLOWED holds only intended entries (U10 witness
      `firstReadUnderSettings`); an Inventory overlay refresh retired by
      navigation keeps its demand and rereads on return; witnesses for the
      Inventory Close action renew and U5's Follow half. Held without a
      change, as no reproducer fails on base: Plan window reads under Close
      are stopped by pending "close" and the action renew rather than a
      closePending conjunct, and the Plan Close renew was already killed by
      three matrix cells. Recorded: the older-session half of the Plan
      first-read gate is unwitnessed; while Settings stays open, a new
      execution's gap and counts on the rail wait for the return read; kept
      overlay demand after a failed Close is read on the next return, not at
      Close end; `retainReviewOutcome` sets pending "outcome" without an
      action check (inferred unreachable, Close is blocked meanwhile).
    - Whole-checkpoint review (2026-12-05): two regressions from step 6
      fixed, each with a reproducer that fails on base. An Inventory
      review adopted by a return read after a Close with an unresolved
      outcome holds pending "close" as Plan does (`closeHoldsReview`); the
      rail says "Select the task to retry" for an Inventory first-read
      failure only when selecting reads Inventory. User decision
      (2026-12-06): also fix in this row a Plan review stuck in pending
      "selection" after Reload view during a pending selection change,
      and the false direction of execution_refresh_retry after a changed
      Plan read on return. Recorded, pre-existing: a search typed during
      a move-destination reveal is lost if the user navigates away; a
      Plan invalidated read that fails while away is dropped (Inventory
      rereads); a session change during a Plan load leaves the old review
      until the next refresh; after a failed Reload view Plan shows
      review_unavailable where Inventory shows view_unavailable (U9);
      "Plan unavailable. Select the task to retry." is false for a task
      left on its Integrity pane; `continuePendingClose` clears only
      Plan's pending "close" (inferred harmless).
    - Both fixes done (2026-12-06). Reload view no longer renews the
      action under a pending selection, and a request deferred on it is
      served once it settles; a stored execution_refresh_retry counts as a
      stored failure, so selecting the task reads once. Recorded: if that
      read merges in place beside a window read whose reply is dropped, the
      message stays until the next selection; a Reload view deferred by a
      pending Close now shows nothing until the Close ends (was
      review_unavailable).
    - Recurrence pause (2026-12-06). The fix review found a second
      instance of one mechanism: an action renew orphans another flow's
      pending marker, whose `finally` clears it only under its own token.
      | Instance | Consequence | Owners |
      | --- | --- | --- |
      | Reload view under pending "selection" (fixed) | Plan stuck, gestures do nothing | `retryReviewOutcome`, `changePlanSelection` |
      | Reload view under pending "view" (base too) | query not adopted, review stuck in "view", actions disabled | `retryReviewOutcome`, `changeReviewView` |
      | Reload after "destination_delayed" (inferred) | same | `retryReviewOutcome`, `revealPlanMoveDestination` |
      Common choke point: `review.action.renew()` (nine sites) and the
      `pending` writers. Candidate reorganization: one helper that renews
      the action and settles the pending state it retires, the only
      writer of `action.renew` on a review, with a static check, so a new
      renew cannot strand a pending marker. User decision (2026-12-06):
      build the helper. User decision (2026-12-06): a sent search the host
      never applied is not sent again after Reload view; the user retypes
      it (a narrow exception to U5; a search typed while the change is
      pending is still kept).
    - Helper done (2026-12-06): `renewReviewAction(review, retire)` is the
      only renewer of a review action. "view" is always retired, its
      notices cleared and a Plan view marked unconfirmed for U8 recovery;
      "selection" and "plan-again" settle under their own action unless a
      Close or Inventory load retires them; held states (close, outcome,
      execute, confirmation, pause, resume, cancel) are kept; an
      unclassified value is not renewed. Static checks: REVIEW_ACTION_SITES
      and every literal written to `pending`, plus control names, must be
      classified. Fixes Reload view during a delayed view change, a
      delayed move-destination reveal and a pending Plan again; witnesses
      for an Inventory Close during a selection and a refused Close after a
      retired view change. Residual: classification is by value name, so a
      new flow reusing a held name with a token-gated `finally` could still
      strand it (inferred, contrived); the static scan misses an action slot
      aliased under another name.
    - Closed (2026-12-06). One flow per pair: detail read, window read,
      view change and the review read owner, with the flow matrix's
      ALLOWED holding only intended differences. The "app.js shrinks"
      falsifier is not met: non-blank lines went 4535 → 4654 across the
      row, the growth coming from the read owner, the remembered-request
      and session rules (U6, U10) and the action helper, each accepted by
      the user; the shared detail and window frames shrank it. Residuals
      are the recorded bullets above.
  - **Shared between A13a and A13b:** `tests/interfaces/web/_plan_again_trace.py`
    patches `app.js` text and traces the registry, so their edits to it are
    serialized. The error code and text tables change in neither.
  - **Facts and owners:** recorded at the row's design.

### Segment B — See And Act On What Happened

- **Aim:** the user can see what NamiSync did and knows, manage its data, retry
  or change a task in place, and act on many tasks at once.
- **Entry:** A3 and A4 for anything that reads or changes the databases in a new
  way; A5 for retry and rail actions; A7 for new tables.
- **Exit:** the History and Data pages, in-place retry and Edit setup, the
  recorded queue contract, rail actions and CLI parity's decided parts.
- **Non-goals:** anything surviving a restart beyond M1's behavior (C).

Checkpoints:

- **M2-B1 History page** (proposed). Run list, paged run detail and an
  activity-kind filter over the existing readers, entered above Settings, with
  Open in Setup carrying paths only. Reconciles FEATURES' Restorable Task Setup.
  Closes on: [INTERFACES](INTERFACES.md) SH-G-9, and pruned or degraded runs
  shown as what History holds.
  - **Inherited from the Segment A consolidation review** (user direction,
    2026-12-03; less pressing, no consequence accepted). Before the first B
    row that changes a schema, consider a staged migration design: steps
    N to N+1 instead of one hop from each source into the current schema, so
    a new step does not re-edit the v0.1.0 step. The A3 stamp condition (to be
    narrowed to the 0.1.0 step at the first post-M2 schema step) belongs to the
    same design. Design inputs here and for B3: the run list has no cursor or
    filter (`HistoryRepository.list_summaries`), and History's delete triggers
    block pruning.
- **M2-B2 Queue ownership and policy** (proposed). Settled in early-mid B, before
  rail actions and durability build on the queue, so B and C never fight over
  queue policy (user direction, 2026-11-23). Records one contract: the desktop
  process owns the queue under one owner lock; every queue respects holds; the
  queue may clear an entry, never create one; launch policy; CLI awareness.
  Implements only what B's own rows need; persistence is C4. Reconciles
  FEATURES' Queue Launch Policy and WORKFLOWS' queue-replay rule. Depends on A5.
  Closes on: the contract accepted by the user and recorded in its owners, with
  any in-process change tested.
  - **Inherited from M2-A4** (user decisions, 2026-11-20 and 2026-11-24; no
    consequence accepted, since neither exists yet): stored plans and stored
    paused continuations record the ledger instance when they first exist, as
    plans held in memory do (Database maintenance gate, Waiting work, in the
    [feature specification](#feature-specification)).
- **M2-B3 Data page** (proposed). Location management (counts, purge of
  acknowledged-missing rows, forget) and the A4 maintenance sessions in the GUI,
  adding history pruning and a guided archive-and-reset. Reconciles FEATURES'
  Soft-Deleted Mappings. Depends on A3 and A4. Closes on: counted confirmations,
  restore refusing while the desktop's reviewed or queued work exists and naming
  it (a courtesy on top of A4's instance check, which already covers work it
  cannot see), and
  History showing forgotten locations as forgotten.
  - **Inherited from M2-A4.** The first item is a user decision of
    2026-11-25 and the last two of 2026-11-27, each with its consequence
    accepted until B3; the other two were left open at A4's closure with B3
    named as owner.
    - A plan refused because its ledger was replaced shows the desktop's
      generic commitment refusal; a bridge refusal that names the cause waits
      for restore's first desktop consumer.
    - Restore inside the desktop, including its refusal that names waiting
      work (Database maintenance gate, Waiting work, in the
      [feature specification](#feature-specification)).
    - Inventory acknowledge and restore by row id are not plans, so the
      plan's instance check does not cover them.
    - The integrity page shows no run-level status when item recording or
      audit degraded, though the terminal result carries `recording` and
      `audit`, and no session reports audit degradation before it ends (the
      event hub's `audit_degraded` is unread). One fix family: first the
      status lines sync's review already has, then a live audit signal.
      The same status lines include throughput and ETA, which Inventory's
      status card and task-rail tab lack; older than M2 (user's GUI review,
      2026-12-01, placed in Segment B; the user wants it soon).
    - The inventory review has two sources for a row, the run's live items
      and the ledger. A canceled or failed verify whose mismatch could not be
      recorded shows it only in Details, and rows keep a run's labels after a
      CLI restore until the run is resumed or canceled, or until Refresh.
- **M2-B4 Task annotations** (proposed). Notes on History runs, first in run
  detail. Decides whether the table moves to History through A3's migration.
  Depends on B1.
- **M2-B5 Same-task retry and Edit setup** (proposed). In-place replacement with
  its routing, close-at-admission and reserved slot; Verification retries; task-
  owned admitted bindings. Replacing a paused run (the predecessor wait) may
  split off as B5b. Reconciles FEATURES' Plan Again. Depends on A5 and B1. Closes
  on: routing tests for unrun, ran, degraded and unknown attempts, retry on a full
  rail, and two tasks never running together.
  - **Inherited from M2-A13a** (user decision, 2026-12-03; no consequence
    accepted beyond today's behavior): review commitment has three holders,
    the service's selection phase, the lifecycle's execution binding and the
    review view's `selection_state`. B5's in-place retry gives it one owner.
- **M2-B6 Rail actions** (proposed). Stop all, batch Close, the rail filter, the
  batch runner's pause, and Stop while checking, scanning or planning, with a
  stoppable planner (user decision, 2026-11-24). Depends on A5, B2 and B5.
  Closes on: the late-stop-is-harmless test, a full rail within the bridge's
  bounds (64 browser command attempts and 144 admitted handlers since M2-A9),
  stop latency against A2's measurement, and a stop during
  planning ending canceled with volume custody released.
  - The registry's close/create race (the slot freed before the task leaves
    the registry's list) moved to M2-A13a (user direction, 2026-12-03), which
    removes it by construction before Batch Close widens it.
- **M2-B7 CLI parity** (proposed). JSON output, plan-only and commit tokens,
  per-run options, operation selection, settings, ledger browsing, acknowledge
  and restore, history filters, `verify --run`, `recent` and agent-usable review
  output. Tokens and run-scoped refusals serve the thesis; the rest rides along.
  Independent of other B rows. Closes on: token mismatch refusals naming the
  difference, and run-scoped commands never silently widening.
- **M2-B8 Presets and the user config file** (proposed; presets ride along, the
  ownership decision does not). Presets live in a small db-owned config file of
  their own beside `settings.json`, outside the ledger and History (user
  direction, 2026-11-23), so it has its own format, migration and backup and
  never mixes with durable evidence. Whether recent locations move into it is
  decided before presets go live. Depends on A3's version discipline and A7.
  Closes on: the file versioned, migrated and backed up on its own; a corrupt
  file losing only presets; and presets conferring no admission authority.

### Segment C — Work Survives The App

- **Aim:** tabs, reviewed plans, paused runs and the queue survive closing,
  crashes and restarts, and nothing acts on stale authority.
- **Entry:** the B2 contract, B5 and B6.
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
  B5. Closes on: process-kill tests at each mark, with no resumed run behind the files.
  - **Inherited from M2-A5** (deferred 2026-11-27, orchestrator decision):
    Resume all releases only `PAUSED` sessions, while single resume and the
    task snapshot's can resume also accept `INTERRUPTED`. When `INTERRUPTED`
    gets its first production use here, the rail's Resume all enablement and
    labels must agree with what Resume all releases.
- **M2-C4 Durable queue** (proposed). Held, pending and queued sessions survive
  closing, crashes and restarts from what the store records at admission and at
  each transition: the queue-owner lock and persisted holds under B2's contract;
  queued executions return held; CLI runs show as waiting. Depends on B2 and C1.
  Closes on: queued and held tasks come back held and in order after a close or
  a process kill, and none starts by itself.
- **M2-C3 Closing the app** (proposed). The close flow only: Close applies
  Pause all, confirms with counts and shows what it waits for; sign-out and
  shutdown pause best effort. It saves nothing of its own, since paused state
  is saved at pause (C2) and pending and held sessions at admission (C4) (user
  decision, 2026-11-24). Depends on B6, C2 and C4.
- **M2-C5 Lazy restore and lineage** (proposed). Light launch restore, the
  opening mark that prevents launch loops, and the History lineage link. Depends
  on C1 and B5. Closes on: a task killed while opening returning without its
  heavy data, and Task-Grouped History whole across replacements.

### Segment D — Look Before Syncing

- **Aim:** answer what exists where, what takes the space and how two places
  differ, without planning a sync. Part of late M2 (user decision, 2026-11-23):
  much of each page is GUI work over reads the backend already serves.
- **Entry:** A7, A8 and B5's Setup prefill. D may overlap C; restored D tasks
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
[SCOPE](procedures/SCOPE.md#deferred-work):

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
- **Treegrid roles for review tables** (found at M2-A6's design,
  2026-11-28). Plan and Inventory rows are hierarchical and carry cells and
  selection, which ARIA models as `treegrid`; after M2-A6b both pages use
  `tree` with `treeitem` rows, whose cells are not announced as a grid.
  Narrator's behavior with `aria-activedescendant` in a treegrid under
  WebView2 is unverified, so the change needs a headed screen-reader check
  first.
- **Space toggles the active row's checkbox** (user decision, 2026-11-29, at
  M2-A6b's 3b design). No key on the list toggles the active row's checkbox;
  Tab reaches it after M2-A6b's roving `tabindex`. The APG answer is Space on
  the list root, which changes documented keyboard behavior on both pages.
- **Review list focus residuals** (found at M2-A6b's checkpoint review, user
  decision, 2026-11-29):
  - A fresh review list marks its first row active before any input, so the
    row looks selected, and highlighted in high contrast (both pages).
  - Enter on a focused row checkbox acts on the active row, which may be
    another row with a move pill. This is documented.
  - An open row menu closes on every execution tick, because it checks the
    current window object (`plan_review.js`). Older than M2-A6b.
  - Found at the fixes' review: after a click on a non-active row's control,
    focus stays on that untabbable control and Tab follows DOM order, which
    may leave the list.
    `setRowTabbable` (`data_table.js`) overwrites any tabindex a page sets
    on a `data-row-control` element; no page uses that marker yet.
  - Returning from Settings can reopen a review at the first row while its
    highlight remains farther down. Deferred at A11's opening. The user
    decision covers travel within a live table; restoring a disposed view
    remains a separate interaction decision.
- **A6 GUI review residuals** (user decision, 2026-12-02, at M2-A6's
  close). The user's review covered the normal theme only; window loading
  under fast scroll was accepted unchanged from v0.1.0
  ([EV-0050](../evidence/EV-0050/README.md)), and Inventory throughput and
  ETA moved to M2-B3:
  - In high contrast, highlighted, active and hovered review rows look alike
    and their text renders as boxes on Highlight (both pages; seen under
    emulated forced colors, unconfirmed under a real Windows theme). Owners
    are the tokens and the review CSS. High contrast is unreviewed.
  - Review row stripes swap when the window offset is odd, because they
    follow DOM order. Older than M2-A6b.
  - Each applied Inventory search returns the list to the top and clears
    Details (`changeInventoryView`, `app.js`); Plan keeps its anchor.
  - Each painted step now reads Details, 60 reads per 60-press hold (was
    17–32); user impact unmeasured.
  - After a click or a reply anchored on the active row, Inventory's table
    sends the next arrow as a `replace` (`passiveReveal`, `data_table.js`),
    which rebuilds all rows when it lands alone. Presses are no longer lost.
  - An arrow whose Shift state differs from a pending click (plain click then
    Shift+arrow, Shift-click then arrow, an arrow after Ctrl-click) still
    interrupts it and can be refused as a conflict. Older than M2-A6.
- **A11 review residuals** (found at the 2026-12-02 review and its
  corrections; none blocking):
  - The rail prints `inventoryError` without checking that the named
    control is usable (`rail.js`), so "…then select Refresh inventory." can
    show while a pending action disables Refresh.
  - While observation is lost, Plan and Inventory status lines show the
    recovery message instead of Check/Reload guidance; with no retry
    available it reads "Task updates stopped." with no next step.
  - A held task's "Use Resume all" follows the global bulk availability,
    which may not resume that task.
  - An arrow whose reveal does not scroll leaves the keydown's manual-scroll
    mark set, so a later programmatic scroll counts as manual. Older than
    A11.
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
  - An availability refresh sets every pair to Checking, which disables the
    focused Recent pair's select and drops focus to the document (seen
    headed; `setup.js` with `app.js`).
  - Keyed placement moves a row only when it is out of place, as before A7,
    but a reorder can move a row whose index did not change, which drops its
    focus (`data_table.js`).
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
- **Execute after a target folder turns unreadable** (found at M2-A9e's
  review, pre-existing; user decision 2026-12-03: recorded, no row). A deny
  ACL put on an existing target folder after review makes Execute end
  `filesystem=failed; disposition=ran` with a raw `PermissionError` on
  stderr and no next step. Nothing on disk changes, and the next run refuses
  at review with `incomplete_target_scan` and guidance. The raising site is
  unknown (execution preflight and the observer catch `OSError`). User view:
  the outcome may be correct as is, since a run was attempted and the
  filesystem did fail; at most the raw exception text and missing next step
  are worth revisiting.
- **Planner secondary costs** (user decision 2026-12-02: recorded, no row).
  After A9a and A9b the planner took 12.3 s and adoption 10 s at 100k/30k
  files, both about linear at that depth; per-step key and filter work grows
  with path depth, which deep target-only chains expose (Θ(h²) cleanup
  dependencies, unchanged from before A9). Profiles attribute the planner's remainder to
  about ten destination-assignment field checks per file, two plan
  fingerprints, `FilterSet.excludes` and parent walks
  ([PERFORMANCE](PERFORMANCE.md#planner-scaling--2026-12-02)).
- **A9 checkpoint review residuals** (pre-existing at `a8a90649`; user
  decision 2026-12-02: recorded, no row):
  - Concurrent Setup plan starts can fail with a generic "task start failed"
    while the cause, `SessionCleanupPending`, is retryable (7 of 15 in a
    3-thread race).
  - `inventory --path SUB\F.TXT` stores the typed case as the row's spelling
    until the next full refresh.
  - An invalid `settings.json` prints guidance about roots and database
    paths (`cli.py` ~326-331).
  - A fully blocked plan still prompts `execute`, then exits 4 with "Nothing
    is selected".
- **Bridge retry policy unread** (found 2026-12-03 during the cleanup after
  Segment A; awaiting the user). `bridge.js` declares a retry rule per
  command in `COMMAND_POLICY_JSON` but no code reads it; each wrapper
  hand-writes its retry, and all agree except `readiness_echo`, whose retry
  lives in `app.js` `finishStartup` as [BRIDGE](BRIDGE.md) documents.
  Driving the wrappers from the policy needs a decision for that command.
- **Execution start cleanup gaps** (found 2026-12-03 at the M2-A13a registry
  start review; pre-existing, awaiting the user). If `recover_task_execution`
  or publishing its recovered start raises inside the registry cleanup
  (`drain.py` execution rollback), the start response is never completed, so
  joiners wait forever and the task's transition stays set. If the execution
  attach rejects after its response is opened but before the prior delivery
  is captured, `_restore_plan_delivery` returns early and the plan task stays
  in transition.
- **Lost Plan refusal guidance** (found 2026-12-04 at the M2-A13b step 8
  headed run; pre-existing, awaiting the user). Only the full-reload branch
  of `loadPlanReview` sets the preflight refusal guidance. If the reload that
  a release triggers overlaps one still in flight, it returns early on
  `reviewLoading`, or the in-flight load exits as `foregroundInvalidated` and
  keeps the old message. The page then shows "Execution did not start"
  without "Resolve these issues, then restart task with Plan Again."
  Observed once under the full headed background suite
  (`test_task_shell_headed.py` `[larger]`, the preflight refusal guidance
  wait). It did not recur in 11 isolated runs at `7a9b6e25`, `5da37424` and
  `5da37424` plus step 8. Inferred mechanism; A13b step 11 rewrites these
  counters.
- **Close blocked after a fixed-unknown selection** (found 2026-12-04 at
  the M2-A13b step 9 build; pre-existing, awaiting the user). Under a Plan
  session, a selection whose outcome is fixed unknown leaves Close blocked.
  The fence survives the read-only review reload, and the task renders no
  Close control. The Close exemption (`app.js`
  `reviewSessionId === sessionId`) applies only under an execution session.
  Not established: whether a reload or restart clears it. Possible user dead
  end (inferred).
- **Unsettled Execute admission after a Verify move** (found 2026-12-04 at
  the M2-A13b step 9 reviews; the same at base, awaiting the user). A list
  move to a Verify session while an Execute admission is unresolved never
  settles it when the Verify session is terminal and not yet released, when
  the forced Plan read fails and is never retried, or when a Plan read
  already in flight swallows the forced one. The page then shows "Plan
  ready" with Check outcome, or blocks Close as `outcome_unconfirmed`.
  Related residuals: the destructive confirmation dialog stays open after
  evidence settles its attempt (base sent a duplicate `execute-plan` from
  it; the candidate sends nothing); and a committed summary counts as an
  existing execution without its session id. That rests on `drain.py`
  publishing the execution start before it marks the selection committed
  (`_publish_execution_start`, then `plan_view.mark_selection_committed()`).
  A committed summary without a session id would reach no writer: the
  Execute attempt lingers, so a later refusal is still processed (the review
  message becomes `maintenance_pending` under "Execution in progress"), and
  Close shows `execution_refresh_retry` with no list read started until the
  task is selected. Inferred unreachable from the host. New in the
  candidate, not at base: during the forced read the card shows "Planning /
  Planning in progress." (`task_status.js` `planning`) where base showed
  "Plan ready"; it is accepted under the waiver. The user waived the
  acceptance test for this mechanism on 2026-12-04. Fix direction the
  reviewers named: existence as a session fact (any non-Plan session of this
  Plan), and an owed evidence read kept until a read lands.
- **Test-suite residuals** (carried from the A11 handoff and found at the
  post-A12 review, 2026-11-30):
  - `test_copied_dispatcher_partial_pause_and_terminal_reconciliation[1-resume]`
    (`tests/interfaces/web/test_inventory_tasks.py`) is a pre-existing timing flake
    under load.
  - URI fixture encoding, cross-department filename collisions and misleading
    filenames were resolved in M2-A12 F1/F2 by user direction, 2026-12-01.

### Workspace Holds

Kept outside Git until the user decides or the named closeout releases them:

- Builder worktrees `.claude/worktrees/agent-a1f6a0231379effb8` (at
  `609056c3`) and `agent-acdf006a8287be5d8` (at `1a782d8b`). Both commits are
  on `milestone2`; their uncommitted files are builder copies of the parity
  probe and A6a work, which reached `milestone2` through reviewed commits.
  Compare them before removing at final closeout.
- Recovery branch `claude/wip-20261203-1700-dead-start-path` in worktree
  `.claude/worktrees/agent-a504b46ff04a1eb35`, until M2-A13a rebuilds it into
  reviewed commits.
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
2. The rest, unordered (user decision, 2026-11-21): Window (Custom title bar and
   Native Fluent overlay scrollbars, after A2's framing spike and A6a's label
   settlement); Recent locations, after B8's ownership decision; Verify-only
   batches; Drag-and-drop Setup, after A2's drop spike; Easier exclusions;
   Progress chart; Completion notification, as a user-enabled setting after
   A2's spike; Specific I/O errors; Session cleanup;
   Command-result retention, the lasting capacity fix that also allows D's
   in-task snapshots; drive-type notices and estimates, after A8.

Checksum adoption stays unassigned; it needs A3, and its Browse home needs D3.
Later: MCP adapter (postponed, after B7); Hydration-proof scanning (postponed,
low priority); Scheduling (beyond M2).

## Feature Specification

Design review here is bounded (user decision, 2026-11-20). This plan
settles only contracts between features, safety and durability rules, and what
the user sees and what it means. Field shapes, mechanisms and exact wording are
decided in each segment's design, where implementation can still choose.
Remaining smaller issues get one triage pass: those that cross features or touch
safety are settled here, and the rest are deferred to the owning segment.

- **Execution retries.** Folded into Same-task retry: retrying a run is a fresh attempt. Retrying a reviewed subset of the same plan is dropped, because idempotent replanning after a partial run already yields only the remaining work for a small new review. Revisit only if rescanning large HDD trees measures as a real cost.
- **Verification retries.** Let users retry terminal verification or verify remaining files, including standalone verification. Same-task retry's routing and close-at-admission rules apply. “Remaining” means what the new attempt finds; the old attempt's candidates and progress do not carry over (user decision, 2026-11-20), which is the simplest model to implement.
- **Same-task retry.** User decisions (2026-11-18, refined 2026-11-19). A retry is a fresh attempt: new scans, plan, review and sessions, with no selection, commitment or authorization carried over. To the user it happens in the same tab, as Inventory Refresh does.
  - **Model.** The in-place model is the priority. It is built from new-task parts: Retry and Edit setup create a new task from the old task's settings, which takes the old task's place in the rail, and the old task closes through the ordinary task Close when the new task's first session is admitted. Old and new are different tasks, so no attempt identity, per-attempt start-response retirement or finished-to-planning transition is needed, and a late control aimed at the closed task gets `not-found`, reported as “already finished”. The three-button alternative (Retry, Plan again in a new task and Edit setup in a new task, always offered and never closing the old task) stays available if the in-place rules prove unworkable: it is that same mechanism without the close, always predictable, but grows tabs and resident plans with every rerun. In place is the default (user decision, 2026-11-20); FEATURES' [Plan Again](FEATURES.md) fresh-task outcome survives only as the secondary “Plan again in a new task” and is reconciled when this design is accepted. Durable task recovery's lineage link keeps Task-Grouped History whole across replacements.
  - **Where it runs.** Every result already says whether the attempt ran. An unrun attempt (a reviewed plan never started, an execution refused at preflight, a canceled scan or plan) changed no files and is rebuilt by planning again, so it always closes at admission; history is irrelevant to it. An attempt that ran closes only while its history is reliable. When its audit degraded, history holds only a committed prefix and the old page holds the only complete per-item account ([HISTORY](HISTORY.md)), so the old task is kept and the new task says why. While any outcome of the old attempt is unknown (lost updates, an unknown control or close result), no retry is offered, because it could overlap work whose result is not yet known. The user does not choose: one Retry, routed by these rules. Plan again in a new task, which never closes the old one, stays as a secondary action for comparing two setups side by side.
  - **When the old task closes.** At admission of the new task's first session. An opened but unsent Edit setup draft, a submitted start awaiting its answer, and a refused start all keep the old task; an unknown start answer keeps it behind the existing recovery fence until resolved. The old plan is closed before the new scan can produce one, so memory stays at one plan per tab.
  - **Availability.** Edit setup is offered while no session of the task is running, pausing or canceling: on finished, paused and held tasks. Otherwise it is disabled with guidance (“Pause or stop the run to change its setup”); scans and plans cannot pause, and use Stop. Opening the draft has no side effect: NamiSync never pauses a run because a form opened. For a paused run (user decision, 2026-11-20): the new task's session is admitted waiting on its predecessor (Session progress and hold reason), so a refused start still costs nothing; then the paused run is canceled. No user action releases that wait: not Resume, Resume all or a relaunch. When the cancel settles, its terminal is recorded in History, the new session becomes an ordinary pending session and the old task closes under the routing above. If the cancel fails, its outcome is unknown or it passes its deadline, the new pending session is canceled instead, which affects no files, and the old task stays. The same applies when the paused run is waiting to resume. The two tasks never both run, and the old one is never left beside a running replacement. Replacing a held or queued committed execution is intended: it was unrun, so it closes at admission like any unrun attempt, after Edit setup's confirmation, and History keeps its admission record (FEATURES' Queue Discard Audit).
  - **Confirmation and notice.** Admission happens server-side after submit, so any confirmation is on submit, and only when something would be lost: when the old task is not safe to close (Task rail batch actions), such as a paused run that could still resume, a reviewed plan whose selection a new plan does not carry, or a held or queued committed execution. Otherwise the new task shows a quiet notice (“Replaced the previous attempt”) with the “Previous run” link when the old attempt ran.
  - **Full rail.** One task slot and its start-response slot are reserved for replacements (user decision, 2026-11-20), so Retry and Edit setup still work on a full rail. Only a replacement may use them; a second replacement submitted while one is still being admitted gets a brief busy refusal. The reserved slot is lent once (user decision, 2026-11-20). If both tasks stay (the old one kept for a degraded audit, or the new one canceled because the old run's cancel failed), the rail is over its bound by one until the user closes a task. Meanwhile new tasks and further replacements are refused with “Rail full: close a finished task”; existing tasks are unaffected.
  - **Back.** The Edit setup draft is page state on the old tab; nothing exists server-side until submit, and the old review stays intact behind it. Back means leaving the draft, or returning after a refused start. After admission there is no back: stopping the new scan leaves a canceled task, and the user edits Setup again from there. An attempt that ran is reached from the new task's “Previous run” link into History.
  - **Dependencies.** The History page, only for attempts that ran, since the app would be closing their only GUI view. Editing Setup before starting needs nothing from History.
  - **Batch actions.** Each task has at most one live session at a time, and Pause all, Stop all and the rail filter act on those sessions. Which tasks a batch action or filter group covers comes from the task's status, not from whether a session is live (user decision, 2026-11-20; see Task rail batch actions): a reviewed plan waiting to start has no live session but is not finished.
- **Edit setup.** Opportunistic, bundled with Same-task retry. Opens a new Setup draft in the same tab, prefilled from the task, so the user can adjust some settings before planning. Nothing is reverted: the draft becomes a new task that replaces the old one at admission, under Same-task retry's rules. Settings are already available: every started plan task keeps a frozen Setup snapshot with the complete options, including filters and the linked-verification choice, in the editable form's shape, even when canceled before an artifact exists. Paths need work: the snapshot keeps only display text and a `location_id`, and the reviewed volume binding lives only in the plan artifact, which a canceled scan or plan never produces. Display text is not authority after drive-letter reassignment ([BUGS](BUGS.md#bug-0167)), and admission by `location_id` fails for locations never executed, which is exactly the first-setup case. The task therefore keeps its admitted bindings on its own process-live record, and one new admission candidate naming a task and side resolves them server-side (the resolution Plan again already uses) into an ordinary choice slot, with the existing offline, ambiguous and changed states. That is one ingress grammar addition under [BRIDGE](BRIDGE.md), one service method and page wiring; inventory roots work the same way. Plan again is then Edit setup followed by an immediate start.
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
  - **Launch.** Nothing runs at launch. A committed execution that was queued when the app closed comes back held, as held ones do. Scans, including Browse comparisons, do not start at launch or when the user switches to their tab: a restored task whose content came from a scan shows that it has not been scanned since the restart, with a Scan button. This replaces FEATURES' [Queue Launch Policy](FEATURES.md) CLI flag, reconciled when this design is accepted.
  - **Closing the app.** Today a window close cancels every session and closes only after they settle, without saying so ([DISPATCHER](DISPATCHER.md)). Instead, a close attempt while anything is running reuses Stop all's path: it immediately applies Pause all, then asks for confirmation with counts. On regret nothing further happens, and everything stays paused or held. On confirm, paused and pending sessions keep what the recovery store already holds for them (paused state saved at pause, pending sessions recorded at admission; user decision, 2026-11-24), everything else (running scans and plans) is canceled as today, and the window closes once all have settled, showing what it is waiting for (“Closing: waiting for 3 tasks to stop”). Saved sessions are not canceled. With nothing running, close saves and closes without asking. Windows sign-out and shutdown, including Windows Update restarts (user decision, 2026-11-20), allow no dialog and kill the app after a short grace period: NamiSync pauses and saves what it can in that time, and anything unsettled comes back interrupted. Nothing more can be done there.
  - **Bindings.** On relaunch, Edit setup re-resolves the stored bindings into its existing offline, ambiguous and changed states. Stored bindings are evidence for a new admission, never authority ([BUGS](BUGS.md#bug-0167)). A removable drive that comes back under a different letter is matched by volume identity, never by the letter; one that cannot be matched shows as offline or changed (user decision, 2026-11-20).
  - **Lazy restore.** Launch restores only the light parts: rail tabs, state, paths, settings and pointers. A task's heavy data loads when its tab opens. Before loading it, the store records that the task is opening, and clears that after success. A task whose record is still set at the next launch comes back without its heavy data and says NamiSync closed while opening it, with Open anyway and Close; other tasks restore normally. A process killed for memory cannot clear the record, so one bad task cannot cause a launch loop.
  - **Lineage.** Each task records the task it replaced, under Same-task retry. History holds the link, so Task-Grouped History survives losing the recovery store; the store only refers to it. Every attempt is linked, including attempts that never ran.
- **Command-result retention independent of task lifetime.** Allow routine repeated inventory Refresh, acknowledge and restore without eventually requiring task closure to reclaim command capacity. Since M2-A9 the desktop shares 48 retained inventory command entries (Refresh, integrity, visibility) across tasks, while task starts and executions hold at most two per task; task-owned entries survive until Close, so a long-lived inventory task can exhaust inventory capacity for other tasks too. Design bounded retirement of settled results while preserving unresolved original-outcome recovery and preventing retired commands from executing again. Coordinate adapter replay and application receipt ownership; increasing the cap alone does not resolve the lifetime issue. The M1 limit and clean refusal remain unchanged until this design is accepted.
- **Durable queue.** Retain queued work across application restarts. M1's queue has no hold: a pending session starts as soon as its volumes are free. From M2, every queue, durable or not, respects holds. User decisions (2026-11-18):
  - Everything in the queue is visible and acted on without distinction: a task created this session and a durable task inherited from an earlier run both look like pending sessions to Pause all, Stop all and the rail.
  - Held is persisted like any other state and comes back held after a restart. A held pending execution must never return wanting to start.
  - Ownership (2026-11-19): the GUI owns the queue. Queue logic stays in the dispatcher, where FEATURES already places it; the desktop process holds the single queue-owner lock while it runs. CLI runs stay foreground runs outside the queue, still kept off busy disks by the cross-process volume locks, and the GUI shows “Waiting for another NamiSync process” while a CLI run holds a volume it needs. The CLI may be aware of the queue in the same way (user decision, 2026-11-20), but never owns it. FEATURES' [Queue Launch Policy](FEATURES.md) CLI flag is reconciled to this when the design is accepted.
  - Nothing in the queue starts an execution through a path that bypasses or takes over a hold. Every execution is created up front, when the user commits, and waits as a visible, holdable entry. The queue may clear an existing entry to run; it never creates one. [WORKFLOWS](WORKFLOWS.md)' “queue releases may replay” a commitment is read this way and is reconciled when this design is accepted.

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
  - **Tasks and pages** (user decision, 2026-11-20). Every started comparison or disk usage scan is a rail task, beside Sync and Integrity tasks, and counts toward the task bound. Pause all and Stop all treat a running one as a scan and leave a finished one alone. Open Browse and Storage tasks are restored after a restart; for them that means only their paths and the ledger switch, under Durable task recovery's Scan button. History and Data are not tasks: like Settings, they are mostly static pages, with their own entry points at the bottom of the rail above Settings.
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
- **User-defined presets.** Create, customize and persist reusable sync pairs and inventory roots that otherwise populate Setup and use availability checks like ledger-derived recent pairs. Persistent records and bridge commands are new work; presets do not retain admission or execution authority. Presets live in a small db-owned config file of their own, beside `settings.json` and outside the ledger and History, with its own format, migration and backup (user direction, 2026-11-23). Whether Recent locations move into it is settled before presets go live (M2-B8).
- **Schema migration.** Delivered by M2-A3: the migration order, format constants, per-database metadata, the open rule, the ledger instance id and the never-reused-id rule with its inventory are now in [DATABASE → Schema Evolution](DATABASE.md#schema-evolution). What remains here is not A3's:
  - **Restore lineage.** Delivered by M2-A4 (user decisions, 2026-11-20 and 2026-11-25): a restored ledger gets a new instance id and keeps the backup's ancestry, and a run is current only inside that ancestor chain ([DATABASE → Ledger instance and ids](DATABASE.md#ledger-instance-and-ids)).
  - **Stale references fail cleanly.** History, the recovery store's bindings, stored plans and, if they stay in the ledger, annotations get not-found instead of a wrong match, and History shows a forgotten location as such, never as another path.

  Missing databases: delivered by M2-A4 ([DATABASE → One database missing](DATABASE.md#one-database-missing)); the History page's display of the boundary follows in B3. The old history is kept and never treated as describing the new ledger, and ledger records are never rebuilt from history. More history than ledger is acceptable, including after a ledger restore. Less history than ledger, after a History restore, is equivalent to History pruning, which the ledger already tolerates. Policy refinements with no open decision: an invalidating step for values that cannot be converted keeps observations and marks attestations unverified instead of resetting; `settings.json` and UI state carry their own versions; and a fixture database saved from every released version (today only v0.1.0) is migrated in tests.
- **Database maintenance gate.** Delivered by M2-A3: the owner, the cross-process mechanism, who holds the claim and what stays outside it are now in [DATABASE → Maintenance Claim](DATABASE.md#maintenance-claim). The earlier accepted residual, that the first migration is unprotected against processes released before the gate, is superseded: migration refuses while any process has either database open (M2-A3). M2-A4 delivered the instance check for plans held in memory and refusal at admission under maintenance. What remains here is for B2 (stored plans and paused continuations) and B3 (refusal that names waiting work):
  - **Waiting work.** Every plan, held in memory or stored, and every paused continuation records the ledger instance it was planned against, and preflight refuses a mismatch (user decisions, 2026-11-20 and 2026-11-24, the in-memory case from M2-A4). Because restore and archive-and-reset give the ledger a new instance id (Schema migration), work planned before them can never record against reused ids. On top of that, restore and archive-and-reset refuse while any reviewed plan, held or queued execution or paused run exists, and name them (“3 queued syncs were reviewed against the current ledger; stop them first”), so the user is not surprised later. The gate alone does not see this work because it is not writing.
  - Maintenance that touches files still takes volume custody through the dispatcher.
- **History page.** The desktop form of the [History Dialog](FEATURES.md) feature: a run list and paged run detail over the existing history readers, with an activity-kind filter, so inventory and later pages need no history page of their own. [INTERFACES](INTERFACES.md) SH-G-9 applies. User decisions (2026-11-19): History storage stays as it is. A reopened run is a static record page, not a revived task: it shows the summary and per-item outcomes it retains (history keeps outcomes, not the plan's review tree), and only the summary once detail retention prunes items. It offers no Retry. “Open in Setup” opens a new task's Setup draft with the run's paths entered as typed paths, admitted by the ordinary checks, and settings at the current defaults, which the page says. Run settings are not stored: storing them would need a schema change and compatibility rules for every later settings change, to save a few clicks. History is permanent, so it would carry those rules forever, unlike the recovery store, which may discard a mismatch. FEATURES' [Restorable Task Setup](FEATURES.md) is narrowed to paths when this design is accepted. Recording location ids for the paths stays negotiable; sync runs already share a `run_token` with the ledger's run row.
- **Task annotations.** Implements FEATURES' [Task Annotations](FEATURES.md#history) over [Generic Annotations](FEATURES.md#files-ledger) (added 2026-11-20). A note attaches to a History run, so replacing a task in place strands nothing, and the lineage link shows the chain. Only the ledger's `annotations` table exists today (`namisync/db/schema.py`); there is no repository, writer path, workflow or bridge command. Because the table is in the ledger while runs live in History, a ledger restore or archive-and-reset would roll back or lose notes on runs History keeps, and after a History restore, reused History run ids could attach notes to the wrong runs. Both favor moving the table to History through Schema migration; decide at design. Where the note box goes is open; History's run detail is the likely first home.
- **Data page.** Location-level ledger management plus database maintenance, without per-record browsing. Each tracked location shows its row count, last scan and verified, unverified, stale, missing and acknowledged counts. Actions: purge acknowledged-missing rows, forget a location (refused or paired with forgetting its mappings while one uses it), and the [Data Protection](DATABASE.md#data-protection) maintenance sessions: check, backup, restore, history pruning and a guided archive-and-reset. Purging is irreversible evidence loss. User decisions (2026-11-19): it asks for confirmation in a modal with the count, like destructive confirmations; the modal need not offer a backup, since Backup is a separate action beside it. It runs as an ordinary maintenance session holding the location's volume custody, so it never overlaps a scan, plan or execution there, and deletes in bounded batched recorder transactions. Forgetting is the user's explicit choice: a later scan that includes the folder records it again, and a preset's filters are the way to keep it out, since exclusions belong to one run. Forgetting is an immediate, non-restorable delete behind the same counted confirmation modal as purge, since it loses more evidence than a purge (user decisions, 2026-11-20); FEATURES' [Soft-Deleted Mappings](FEATURES.md#data-protection) is reconciled to that when this design is accepted. History keeps referring to forgotten locations, by ids that are never reused (Schema migration). Maintenance sessions are not rail tasks: their progress shows on the Data page. Pause all leaves them alone, and a restore never stops mid-swap, so Stop all and closing the app wait for it (user decision, 2026-11-20). Reclaiming file space, purging and pruning take the Database maintenance gate. Restore returns the ledger to the backup's state (user decision, 2026-11-20): evidence recorded after the backup, including mismatches and missing files, is gone until the next scan or Verify finds it again, as with any restored file. The restored ledger gets a new instance id with a lineage link to the one it replaced (Schema migration), so History never resolves later runs against reused ids. That is behind, not wrong, because every attestation is a dated claim. Evidence is therefore shown with its date: Inventory's details already show Last observed and Last verified, which stays as is.
- **Recent locations.** Sync recents are a bounded ledger query (five each) over sync runs that started execution on active mappings; they are not a stored list and do not use history. History is the wrong source, because it stores path text instead of volume identity and has its own retention. Inventory roots have no ledger run row. To study: one ledger-owned last-used record per location and purpose (sync source or target, inventory root, browse), written only by runs, as FEATURES' Run-Derived Recent Locations requires. Planned pairs that never executed are not recorded (user decision, 2026-11-20): Durable task recovery already keeps their reviewed plans across restarts. It is a schema change, so it follows Schema migration. Read-only use of the Browse page (disk usage scans, and comparisons with the ledger switch off) keeps no recents (user decision, 2026-11-19), as the disk usage [Non-Goals](#non-goals) already state; a comparison with the switch on records last-used paths as Inventory does. The write itself would be harmless (one small upsert behind SQLite's single writer, invisible to WAL readers), but it would make a read-only page create and write the ledger, and tie it to Schema migration and the Data page's forget and purge. If they are wanted later, they belong in UI state, not the ledger.
- **Shared review surface.** Plan and Inventory each build their own header, view switcher, status card, table and details pane (Plan composes the table controller directly, Inventory through `tree.js`), and they drifted repeatedly in M1. Examples: switcher labels Plan/Verify versus Sync/Integrity, and differing details empty-state and missing-value text. Build one review component that owns the shared chrome, the table and the details fact list and its states. Pages supply columns, cells, facts, a data source and actions; any deviation is an explicit option. Guard it with a parity test that renders both pages from one fixture against a documented list of allowed differences, plus a static check that pages do not assemble shared parts directly. The gallery shows the real component. It lands before any new M2 table.
  - **One table component** (user decision, 2026-11-19). Two table families exist today and share only base scroll and layout classes: Recent pairs and the batch table are native tables with 56 px two-line rows, five fixed slots and about 40 Setup-specific style rules; the review tables are windowed `div` rows of 24 px with sorting, selection and details. Having two families is itself the defect. Every table becomes one component built on the windowed review substrate, which can also render a few rows; the review chrome is a layer above it. Each instance configures row height and line count, wrapping, columns, sorting (available to small tables too), growth (fixed slots that scroll, or filling the page) and row interaction (a click runs an action, or selects and shows details). The row-action hover and press behavior Recent pairs needed many fixes to get right is solved once in the component. Recent pairs and the batch table move onto it before the Volume overview lands.
- **Custom title bar.** Extend content into the caption area while keeping the native frame (pywebview's `frameless` mode removes it), and move the task view switcher into a SelectorBar-style control beside the title. A framing spike comes before the GUI change and must keep Snap Layouts, resizing from every edge, double-click maximize, Alt+Space, high contrast, mixed-DPI monitors and Mica. The selector itself is small and carries M2-A6a's task function view model and labels. It must make an unavailable option's reason reachable by keyboard, which A6a's native-disabled options do not.
  - **Spike result** (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `framing/`). Feasible on pywebview 6.2.1 with WebView2 SDK 1.0.3856.49, and it needs three host pieces together. First, a `WM_NCCALCSIZE` subclass on the form keeps the frame styles, DWM caption buttons and Mica while content starts at the window top. Second, WebView2's `IsNonClientRegionSupportEnabled` with CSS `app-region: drag` gives drag, double-click maximize and the system menu. Third, a window-region hole in the WebView2 host over the top resize band and the caption buttons lets the form answer HTTOP and HTMAXBUTTON, because over web content the form never receives `WM_NCHITTEST`. With all three, real input moved, maximized, restored and resized the window from every edge and corner, and hovering maximize opened Snap Layouts. Neither WebView2 regions nor the carve alone works. Costs: a Win32 subclass outside pywebview that must recompute the carve on size and DPI changes; WebView2 settings set before the first navigation, which touches pywebview startup as the overlay scrollbars entry also does; DWM buttons that follow the form's dark/light attribute rather than the page; caption-button positions computed by NamiSync because `DwmDefWindowProc` misreports them. Hand checks ([EV-0041](../evidence/EV-0041/README.md), PowerToys quit): Win+Up and Win+Left, Alt+Space from the page and the bar, keyboard Move and Size, and Tab staying inside the page all work, and the user saw no problem with mixed DPI, high contrast or the taskbar. Two defects were traced and fixed in the prototype ([EV-0042](../evidence/EV-0042/README.md)). Switching Windows from dark to light lost Mica because pywebview's own theme handler sets the backdrop to none in light mode; reapplying dark mode and Mica after it on every change fixes it, as M1's appearance observer already does. The caption buttons showed no hover because the host answered their hit tests without passing `WM_NCHITTEST` to `DwmDefWindowProc`, which draws hover; calling it first while keeping the host's own answer restores hover on restored and snapped windows. EV-0042 still had no maximized hover; the follow-up below supersedes its proposed choice between losing hover and drawing replacement buttons.
  - **Maximized-caption follow-up** (2026-11-24; [EV-0043](../evidence/EV-0043/README.md)). Native buttons work with a smaller geometry correction. The maximized `WM_NCCALCSIZE` top inset suppresses DWM hit handling on the reference machine, even at one physical pixel. Keep the client top at the window top instead, and put the off-screen resize-border compensation in WinForms client padding so the WebView starts at the visible work area. Use `WM_GETTITLEBARINFOEX` screen rectangles for the maximized WebView cutouts and honor DWM's handled hit result; the old aggregate-bounds conversion cuts off the lower part of the button region. Recompute padding and carving on size/DPI changes, remove padding on restore, and retain non-client mouse/leave forwarding. The user confirmed all three highlights, lower button edges, Snap Layouts and title-bar alignment through restore/maximize. The refined exact-rectangle carve then passed 15/15 corner/center hit-code and real-input-receiver checks. This supports retaining native drawing; custom caption rendering is not required by the maximized-hover result. It is spike evidence on the named profile, not fresh mixed-DPI/high-contrast/snapped acceptance. A separate existing prototype defect was exposed: two restore cycles grow the height by 52 physical pixels each in both baseline and candidate, including native system-command transitions. Cause ([EV-0044](../evidence/EV-0044/README.md)): WinForms saves the restored bounds as the client size on maximize and converts them back with the stock frame on restore, so every cycle adds the caption and top border that `WM_NCCALCSIZE` removed. It reproduces in a bare WinForms form without WebView2. Clearing the form's private `restoredWindowBoundsSpecified` after `WM_SIZE` maximized lets Windows' own placement stand, and removed the growth in the bare form and in the pywebview prototype. The field is private but stable on the pinned .NET Framework 4.8 runtime; the host design adopts it with a guard or picks a public alternative.
- **Easier exclusions.** Extends FEATURES' [Filter Rule Editor and Filter Exclusion Explanation](FEATURES.md#filters). Plan and Inventory row menus offer “Exclude this folder”, “Exclude this file” and “Exclude files like this”. Each composes a pattern, shows the pattern and its effect before applying it, and starts a fresh plan or scan; a reviewed plan's frozen filters never change. Patterns get plain-language explanations while typing, and presets carry their filters. Inventory has no user exclusions today. Exclusions are temporary and belong to one run, as in Sync, and Inventory's work the same way (user decision, 2026-11-20): during a filtered scan an excluded subtree gets no coverage and is never marked missing; its rows simply fall behind until a scan includes it again. Nothing is stored per location, and a sync recording rows inside a subtree that an earlier Inventory scan excluded is ordinary. Keeping a folder out every time is a preset's job, since presets carry their filters.
- **Drag-and-drop Setup.** Refines FEATURES' [Drag-and-Drop Setup](FEATURES.md#desktop-ui). Each path field is its own drop target, with no guessing of source or target order. One dropped folder fills that field and goes through the same admission as a picker choice. A dropped file shows the existing “not a folder” refusal, and several items are refused with guidance. The paths come from WebView2's native dropped-file objects, received by the host; the page only forwards the drop. pywebview's own drop helper matches paths by bare file name, so NamiSync needs its own bounded host handler instead. A spike confirms folder paths and the elevation boundary.
  - **Spike result** (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `drop/`). With drops simulated through DevTools (not yet a real Explorer drag), the page forwards `dataTransfer.files` with `postMessageWithAdditionalObjects`. The host then receives `CoreWebView2File` objects whose `Path` is the full path, for folders, files, Unicode names and a 437-character path. `FileSystemHandle` objects arrive as null through pythonnet. The host can read the item count and message length before parsing, so the bound belongs there. A folder and a file look alike, so the host decides by its own stat before admission, and page-reported names and kinds are untrusted. pywebview reads dropped files only for its own `FilesDropped` message, which NamiSync never sends. Its handler does see every web message, so NamiSync's drop message must be an object, never a three-element list. Real Explorer drags ([EV-0041](../evidence/EV-0041/README.md), runtime 158.0.4370.33) match for folders, a file, two folders, another drive and Unicode names, and change three conclusions. Paths longer than about 260 characters arrive as an empty drop (251 arrived, 312 did not), elevated or not, so an empty drop needs guidance toward Browse. An unprevented drop never reaches `NavigationStarting`: WebView2 hands the item to Windows, which opens it in its default app, so the page must prevent dragover and drop on the whole window, not only on the fields. And an elevated window accepted drops from unelevated Explorer, so the expected elevation limitation did not appear on this machine (cause not investigated). pywebview's handler logs a caught `ValueError` for every NamiSync message, as predicted, which NamiSync must keep out of its log. UNC paths remain unchecked.
- **Task rail filter.** The rail holds up to the task bound (128 since M2-A9, at most 256 under Task capacity), and batches can fill it. A presentation-only filter by state group (active, ready for review, needs attention, finished), using existing snapshot facts. Each task status maps to exactly one group, by the precedence in Task rail batch actions. It never hides the current task, shows how many tasks are hidden, and resets for newly created tasks. Durable tasks make it more valuable.
- **Task rail batch actions.** A rail context menu first: Close finished tasks, Close other finished tasks, Pause all, Resume all paused and Stop all. Batch Close acts only on tasks in the finished group; closing a running task stays a deliberate single-task cancel-then-close. A finished task whose page holds the only complete per-item account (degraded audit) closes like any other, as it does individually; Batch Close's count names such tasks (“2 of these have item details that History doesn't”) (user decision, 2026-11-20).
  - **Eligibility** (user decisions, 2026-11-20). Bulk eligibility and filter groups come from the task's status, which every task already has, never from whether a session is live: a reviewed but uncommitted plan has no live session and is not finished. Each status maps to exactly one group, with the precedence needs attention, ready for review, active, finished, so Close finished tasks never reaches a plan awaiting review. The server derives three capabilities from status in the interface layer, never in page code: can pause, can stop, and safe to close. Safe to close is false while a task holds a resumable paused run, a reviewed plan (committed or not), a held or queued execution, a page with a degraded audit, or an unknown outcome. It does not change a task's group; it feeds Batch Close's count, the app-close dialog's counts and Edit setup's confirmation.

  User decisions (2026-11-18):
  - **Pause all** stops everything that can stop and starts nothing new. Running execution, Verify and Baseline pause as today. Running scans and plans are left alone: they are usually done in seconds, and pause is not stop. Every session that has not started, of any kind, is held and does not start. Holding is not pausing, so FEATURES' per-kind pause capability still governs running sessions only. This needs a new edge from `PENDING` to held in core's session transitions (Session progress and hold reason): a never-started held session has no custody and no continuation, so resuming it starts it fresh, and the UI labels it as not started rather than implying progress. A paused run waiting in pending to resume has a continuation and returns to paused instead. Pause all is one atomic dispatcher operation. Pausing running sessions one at a time would release their volumes and let the scheduler start queued sessions before they are held. The result reports paused, held, already pausing and still-running counts.
  - **Resume all paused** re-queues paused and held sessions in their original admission order (`admission_order` is already kept on each record). Sessions started while everything was held stay ahead of them. Resume still never preempts. It also resumes runs the user paused individually before Pause all; that is intended (user decision, 2026-11-20).
  - **Stop all** applies Pause all first, then asks for confirmation with a count, like destructive confirmations. Confirm cancels every unfinished session; regret leaves everything paused for an explicit resume. Pausing includes tasks with an Edit setup draft open: Edit setup's rule only means that opening the draft is not itself a reason to pause (user decision, 2026-11-20). Pausing first closes the race window for everything except running scans and plans: if they finish, they are harmless; if not, they receive the blanket stop. No preflight or fingerprint is needed. A late stop must be harmless by contract, not by accident. Finished states have no outgoing transitions and cancel on them returns `illegal-state` without a change; a released session returns `not-found`. Both are reported as “already finished”, and a test names this guarantee. Batch admissions (user decisions, 2026-11-20): a batch only ever starts scans, which are read-only, cost nothing to rerun and are canceled on confirmation if still running; no batch row starts execution or verification. The preferred design pauses the batch runner too, best-effort and page-side: the runner is a serial page loop that already checks before each row whether it may still submit, so Pause all sets a page flag before sending its command, the loop stops before its next row, and unstarted rows stay queued. Resume all restarts the runner for a batch it stopped, and Stop all's confirmation leaves queued rows queued, since they are not sessions. One row already being submitted can still start a scan, which confirmation cancels, and a close dialog the page does not own falls back to the plain race. That plain race is also an acceptable fallback if pausing the runner proves costly: the batch was started before the pause, scans it starts during the dialog are covered by the blanket stop, and the worst case is a count race (the dialog counts x and x+n are stopped). Harm would lie only where execution or verification could start without user confirmation; Durable queue rules that out.

  Same-task retry defines “finished” and which session a batch action targets. A server-side bulk command keeps a full rail within the bridge's bounds (64 browser command attempts and 144 admitted handlers since M2-A9). Ctrl/Shift multi-select, like browser tabs, is optional later; it needs listbox keyboard and screen-reader semantics, and a selected set distinct from the current task.
- **Stop while checking, scanning or planning.** The review shell shows Checking, Scanning and Planning with no Stop control; Stop exists only for execution, so stopping a scan today means closing the task. Add the existing Stop control there. The scanner already checks cancellation between directory entries, and cancellation releases volume custody at settlement, so stopping should take well under a second. A single blocking Windows call cannot be interrupted, so a sleeping HDD's spin-up or an unresponsive network share can take longer. Planning computation after the scan has no checkpoints, but it does not use the scanned volumes. To measure: cancel-to-release latency on the HDD fixture ([PERFORMANCE](PERFORMANCE.md)). Spike result (M2-A2, 2026-11-24; [EV-0040](../evidence/EV-0040/README.md) `stop-latency/`, CPython 3.13.17 on a loaded machine). On NVMe a cancelled scan raised within 0.4 ms, and volume custody was free 3.6–11 ms at p50 and at most 23 ms after the cancel request (30 warm samples each for inventory, plan source and plan target scans). On the `J:` HDD fixture (130,000 files under `J:\NamiSyncSpike\stop-latency`) custody was free 4.2–11.4 ms at p50 and at most 17.5 ms, with directory metadata already cached. A cold scan of a sleeping disk needs a reboot first and was not measured. Two findings change this entry. Planning has no checkpoints, so a plan cancelled after its scans keeps volume custody until planning finishes and then ends completed with a plan. Planning time also grows faster than the trees: 10 s at 10k/3k files and 41 s at 30k/9k. User decision (2026-11-24): planning is stoppable no later than B6. The planner checks for cancellation in its loops, as the scanner does, so even a pathological stall can be interrupted without taking the session down with it; a plan stopped while planning ends canceled with no artifact and releases custody. The superlinear planning time was not expected; it is investigated, then optimized, under A9. A stopped scan or plan has no artifact, but the task keeps its setup and admitted bindings, so Retry and Edit setup rebuild it in place under Same-task retry.
- **Task capacity and resource policy.** User direction (2026-11-17): NamiSync bounds what it promises, not what users may attempt. Twenty 100k-file syncs are allowed. Keep a task count only as a transport-safety bound, raised from 48 to at most 256 (user preference, 2026-11-19; the value is chosen after profiling: 128, with 304 start-response entries, user decision 2026-12-02 in M2-A9) together with the start-response slots, which each open task holds until Close ([INTERFACES](INTERFACES.md)). Raising one without the other only moves the refusal; Command-result retention is the lasting fix. Do not refuse on memory. Instead, inform: the README notes that open tasks keep their plans in memory, and that memory follows rows; the in-app rows notice was dropped because unselected tasks no longer load their reviews (user decision 2026-12-02, M2-A9). Optimize large tasks first. The measured roughly 2.4 GB whole-application peak at 100k entries is about 23 KB per entry, browser included. Profile the plan, presentation projections, view windows and renderer before choosing compact row storage or releasing execution-only state after settlement. [PERFORMANCE](PERFORMANCE.md) owns the measurements.
- **CLI parity.** Make the CLI good by M2. Anything with shell access may commit; NamiSync is not a barrier against file operations that other tools can perform anyway. A plan must still be reviewed, by a person or an agent. Additions:
  - `--json` on every command: event lines and one final result object.
  - `sync --plan-only` prints the plan and one commitment token; `sync --commit <token>` plans again and executes only on a match. The interactive prompt remains for people, and no flag plans and executes unreviewed. User decisions (2026-11-20): the token reuses the existing `Commitment` (`namisync/core/execution.py`), covering both the plan fingerprint and the selection digest, so a commit binds which operations were approved, not only the plan. `--commit` repeats the selection flags, and they must reproduce the token. The digest is taken after dependency closure, so different spellings of the same selection match. No selection flags means every operation, which is also a digest. A mismatch is refused with the difference named (“The plan matches, but this command selects 1,310 operations and you reviewed 1,204”).
  - Per-run plan options matching Setup (`--exclude`, `--preserve-created`, `--preserve-acl`, `--propagate-casing`, `--trash-on-update`), never saved as settings.
  - Partial runs by exact operation id. Ids are deterministic hashes of operation intent, so a fingerprint-matched replan reproduces them. Use `--select-op` and `--exclude-op`, or a file of ids for long lists, with dependency closure applied as in the GUI and the result shown before commit. Kind and path filters cover broader selections.
  - A `settings` command (`show`, `set`); ledger browsing by location without rescanning; acknowledge and restore missing files; the Data page maintenance actions; history filters (`--kind`, `--since`); `verify --run <token>` for a past run's copies; `recent` locations. A command scoped to a run refuses when History can no longer define that scope, and never silently widens it (user decision, 2026-11-20): after pruning, `verify --run` names the reason and the wider command (“Run X's file details were pruned on <date>; to verify the whole destination, run `namisync verify <target>`”). After a degraded audit, History holds only a prefix of the run, so it says how much it covers (“History has 1,204 of this run's 1,310 copies”) or refuses rather than silently verifying less. The History page's run detail follows the same rule.
  - Review output an agent can use. A 100k-operation plan is tens of megabytes, far beyond any model context, so output leads with a sufficient summary (counts and bytes per kind, the destructive breakdown, refusals, filters and options), lists destructive operations in full up to a bound, and writes the complete operation list as JSON lines to a file that tools can query. A harnessed agent reviews the summary and destructive subset, then searches the file as needed.

  Not ported: tree browsing, search and sort (query the JSON instead), batches (shell loops and exit codes), the folder picker, appearance, Plan Again (run the command again) and Pause/Resume (Ctrl+C cancels a foreground run).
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
