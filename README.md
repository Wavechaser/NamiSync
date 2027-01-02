# NamiSync

NamiSync is an open-source Windows application for reviewed one-way file
mirroring, persistent file inventory and content integrity checking. It is
intended for maintaining collections such as photographs, media libraries,
project archives and files on backup drives.

Choose what to copy, inspect the changes, and confirm the plan. Afterward,
NamiSync keeps a database-backed record of your files and their integrity
evidence for later checks.

## Features

### Persistent inventory

Inventory works independently of sync pairs. Catalog a location
on its own, without assigning it a source or target partner. Revisit what was
observed, search and filter the inventory, and see missing or reappearing files
alongside their integrity evidence. The records live in a local SQLite database
and survive application restarts.

A scan updates observations without silently replacing an established integrity
baseline. An incomplete scan or an offline drive does not turn unseen files into
confirmed deletions, including when a removable drive is disconnected or a scan
cannot finish.

### Reviewed copying

Every sync starts with a dry run. Review the proposed operations, search and
filter the tree, and choose the files you want to include before confirming.
NamiSync checks the selected work again before execution and reports files that
have changed since review.

Copies are published atomically on the destination volume. Replaced target
versions are preserved in local trash by default, and removal uses trash by
default too. Pause, resume and cancel controls keep long operations manageable;
per-file results make partial completion visible.

When you sync a parent folder, NamiSync skips `.synctrash` folders
inside it. A target folder stays in place if it still holds ignored
items such as `desktop.ini` or `Thumbs.db`. Storage includes trash in
its space totals.

### Integrity checking

NamiSync hashes content as it copies and offers a separate readback verification
step. New desktop tasks enable automatic verification by default. You can also
establish a baseline for an existing collection, verify selected files later,
or explicitly accept changed content as a new baseline.

XXH3-128 provides fast content fingerprints for detecting accidental changes.
The inventory keeps current observations separate from recorded hash evidence,
so a fresh scan does not replace a baseline with changed content.
These fingerprints are integrity evidence, not cryptographic authentication.

### How the features fit together

Folder synchronization, collection catalogs and checksum tools each solve useful
parts of this problem. For example, [FreeFileSync](https://freefilesync.org/manual.php?topic=synchronization-settings)
offers folder synchronization with database-assisted change detection, while
[digiKam](https://www.digikam.org/about/features/) offers database-backed photo
collections across local, removable and network media.

NamiSync combines reviewed mirroring, an independent persistent inventory and
repeatable integrity verification for general files. These share workflows and
stored evidence, so copying a collection and checking it later are related
operations within the same application.

### Desktop and command line

The desktop presents searchable Plan and Inventory views, file-level details,
progress, throughput and estimated time remaining. Filesystem completion,
verification, database recording and audit results remain distinct: a successful
copy does not conceal an unsuccessful verification or a failure to save evidence.
The Windows taskbar shows progress across tabs, even when minimized.
It flashes only for background failures, refused or partially failed runs,
and checksum mismatches.
Turn on **Settings → Completion notifications** to receive Windows
banners for selected runs. Individual banners show folder paths. Grouped
banners omit them. You can also request a banner when Sync starts automatic
verification. Notifications start off. Turn them off before
removing the portable app to remove its per-user notification registration.
Deleting the app while enabled leaves that entry behind.
The desktop's History page and the CLI show retained runs, and Locations
lists the folders the ledger tracks. Database checks, backs up and restores both
databases. It shows each main file's modified time and size alongside the
WAL size and backups. It can also delete one confirmed maintenance backup or
abandoned temporary file at a time, and prune old file details from History
while every run keeps its outcome and counts. In **Settings → Database**,
set how long to keep details, enable automatic pruning or review a manual
prune.
The desktop and CLI use the same
underlying workflows.

## Current state

The first milestone is complete. **v0.1.0 “Gertrud”** is prepared as an unsigned
Windows x64 portable tester build, with reviewed copy, inventory and verification
workflows tested in the packaged application. Public distribution is still
pending. See the [tester guide](tools/packaging/START-HERE.txt) for prerequisites,
extraction and first use, and the archived [M1 delivery register](docs/obsolete/M1_REGISTER.md)
for release evidence and known qualifications. M2 has started; its plan is
[M2_PLAN](docs/M2_PLAN.md).

Inventory, integrity evidence and recorded history persist. The desktop
holds queued Sync executions and integrity checks that never started.
**Resume** releases the original work after a restart. Opening the app
starts nothing. For saved Setup, **Plan again** starts a fresh Sync review with default
selections. **Full scan** checks the entire Inventory folder. On an
interrupted task, **Retry** starts fresh from Setup. The previous outcome
remains unknown. If the app cannot verify the attempt, it blocks Retry.
A saved Sync pause resumes the original run, including linked verification.
If a pause cannot be saved, the task warns you to keep NamiSync open.
A saved Verify, Baseline or Rebaseline also keeps earlier results. If an
inventory entry disappears or moves outside the selected paths, History
shows “Not checked” and the check continues with the other files.

Open a desktop run in History to follow earlier and later runs of the
same task and its replacements, even after you close the tasks. Runs
recorded before this update have no links.

When another NamiSync process holds a volume, the desktop and CLI explain
the wait. You can cancel or let the task continue automatically when the
volume is free. CLI scripts should accept the [JSON wait notice](docs/COMMANDLINE.md#machine-output)
on standard error.

## Compatibility

**Windows 11 x64 is the supported and actively serviced platform.** The desktop
uses Microsoft Edge WebView2 Runtime and .NET Framework 4.8 or a compatible later
4.x runtime. Run it with standard user permissions; elevated launches are refused.

### Recommended minimum system

| Component | Recommendation |
| --- | --- |
| Operating system | Windows 11 x64 |
| Memory | **8 GB RAM or more**; allow additional headroom for large collections and other applications |
| Processor | An x64 CPU that runs Windows 11 comfortably; no high-end CPU requirement |
| Graphics | Windows 11-compatible graphics; integrated graphics are sufficient as the recommended starting point |
| Storage | Space for copied files, temporary copies and retained replaced versions, plus the local inventory/history databases |

The 8 GB recommendation leaves room for Windows and the desktop host as well as
NamiSync. Our measured 100,000-entry collections reached approximately **2.4 GB
of whole-application peak memory**. You can keep up to 127 tasks open, with one
more slot kept for replacing a task, and a
task's plan review loads when you select it. Memory follows the number of rows
in open tasks, not the number of tasks; closing a finished large task frees its
data for reuse, though the process may not return all of that memory to
Windows. This is workload-based guidance, not a tested
8 GB hardware floor or a universal memory ceiling; see the
[resource measurements](docs/PERFORMANCE.md#release-repair-resource-attempt-on-cfeac2d9--2026-11-10).
CPU, graphics and storage performance affect responsiveness and throughput;
we have not established a separate minimum CPU/GPU model list.

Windows 10 and Windows on ARM are not actively serviced targets. The engine's
database-pairing operations require Windows 10 version 1709 or later; native
ARM64 desktop use is blocked by the current .NET Framework/pythonnet stack.
x64 emulation is a possible route on ARM, outside the supported configuration.
Windows 11 22H2 or later provides Mica; older systems use an opaque window.

## Working safely with your files

Keep managed folders free of concurrent changes by other applications while
NamiSync is writing to them. It checks for drift and unsafe path changes, but
cannot guarantee protection against every external writer racing a final
filesystem operation. Local trash is useful recovery protection; it is not a
separate backup if the destination drive fails.

For cloud-synchronized folders, reading a source can download content and target
changes can propagate through the provider. NamiSync reports local completion,
not completed cloud uploads or verified remote copies. Alternate data streams
are not yet preserved. Review the [supported assumptions and limitations](docs/DEFENSE.md)
and [feature scope](docs/FEATURES.md) before using a collection with special
filesystem requirements.

## Architecture

NamiSync has a Python engine shared by its Windows desktop and command line.
The desktop combines a WebView2 interface with native Windows integration;
SQLite stores inventory, integrity evidence and independent activity history.
The interface presents decisions and results while the engine owns sync policy.

| Layer | Responsibility |
| --- | --- |
| Core | Shared contracts, path safety, identities and operation lifecycle |
| Domain modules | Scanning, planning, preflight checks, copying and verification |
| Workflows | Coordinate those operations into reviewed sync and inventory/integrity tasks |
| Persistence | Record file evidence and history after the corresponding effects succeed |
| Dispatcher | Admit tasks, coordinate control and distribute events |
| Interfaces | Desktop and CLI access to the same workflows |

Domain modules depend on shared contracts rather than calling each other;
workflows are where they meet. This separation lets presentation evolve while
keeping file operations and integrity decisions consistent across entry points.
Copies use a bounded read/hash/write pipeline, and database-backed views load
bounded windows for review. Automated tests and enforced import boundaries
support these design rules. See [Architecture](docs/ARCHITECTURE.md) for the
full design and [Performance](docs/PERFORMANCE.md) for measured behavior.

## Setup and dependencies

For the portable tester package, follow the bundled
[START-HERE guide](tools/packaging/START-HERE.txt). Python installation and the
development tools below are for running from source, not for using that package.

### Development from source

NamiSync's supported and actively serviced target is Windows 11 x64; the
compatibility section above describes other configurations without extending
that support target. Python 3.13 or later is required. The package declares
no Python upper bound; exact runtime profiles in project evidence identify
measured configurations rather than launch admission. Runtime dependencies are
`xxhash` 4.1 or later within 4.x and the `pywebview` 6.2.1 host stack.
Development dependencies are `pytest`, `pytest-xdist` and `import-linter`.
The ordinary test suite also requires a Node.js executable for its unmarked packaged live-event,
bridge deadline/interactive, and drain probes; probes marked `supplemental_node`
may skip. Provide
Node through `NAMISYNC_TEST_NODE` or `PATH` as described in
[Tests](docs/TESTS.md).

Create a virtual environment, then install the locked pip and setuptools
(the wheel tests build without isolation) and the editable development
package:

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r tools/packaging/bootstrap.txt
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Run the tests and check the import boundaries:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\lint-imports.exe
```

Focused, departmental, cross-department neighborhood, ordinary, and complete/
headed verification commands are defined in [Tests](docs/TESTS.md).

The supported M1 desktop environment includes Microsoft Edge WebView2 Runtime
and .NET Framework 4.8 or a compatible later .NET Framework 4.x runtime.
Declaring pywebview does not make explicit CLI commands initialize a GUI; the
Stage 6 host contract performs a read-only runtime preflight before window
creation, then refuses pywebview's silent older-engine fallback with an install
action and no fallback-time registry writes.

## Commandline

Refer to the [CLI documentation](docs/COMMANDLINE.md) for full command, review,
and stopcodes. 

Review and, only after typing the exact confirmation, execute a one-way sync:

```powershell
namisync sync C:\Source D:\Target
namisync sync C:\Source D:\Target --verify-after-copy
```

Refresh or check one explicit location:

```powershell
namisync inventory E:\Archive
namisync baseline --location-id 12
namisync verify E:\Archive --path Photos\keeper.jpg
namisync rebaseline E:\Archive --path Photos\keeper.jpg --accept-current-evidence
```

Browse retained history or one run in detail:

```powershell
namisync history
namisync history RUN_TOKEN
```

List the locations the ledger tracks, remove one's acknowledged missing rows,
or forget one entirely. Both removals show what would go and ask first; no
file is touched:

```powershell
namisync locations
namisync purge --location-id 3
namisync forget --location-id 3
```

Check the databases, back them up, or replace the ledger or history with a
backup (the replaced database is kept; close NamiSync windows first when
`namisync check` does not report it as `ok`). The desktop's Database page does the
same for a database that passes its check:

```powershell
namisync check
namisync backup
namisync restore ledger $env:LOCALAPPDATA\NamiSync\ledger.db.backup-g1-20260101T120000000000Z
```

Remove old file details from History, or archive one database and start it
empty. Both show what would happen and ask first:

```powershell
namisync prune-history
namisync reset history
```

`trash` is the default deletion policy; `additive` is public, while `mirror`
remains guarded and hidden. There is no `--yes` bypass. Location commands
require exactly one root or `--location-id`; repeatable `--path` values are
exact root-relative selections and clone ambiguity requires `--mount`.

Ledger and history default to separate files under
`%LOCALAPPDATA%\NamiSync-Development` when run from source; only the packaged
release defaults to `%LOCALAPPDATA%\NamiSync`, so source runs reach the release's
data only through an explicit path. Sync and location commands accept isolated
`--database` and `--history-database` paths. Use local drive paths for
both databases. UNC shares are refused. The sibling `settings.json`
supplies semantic defaults; an explicit deletion-policy option overrides that
plan only.

Clean full/no-op runs return `0`; input/refusal/failure/cancel/partial/degraded/
mismatch/verification-incomplete use codes `2` through `9`. The selected code
never hides the other result axes in rendered output.

## What is deliberately not promised yet

- Interrupted running work requires a fresh review. A saved execution pause
  can resume from its last settled operation or linked verification result.
  A standalone check restarts an unfinished file from the beginning.
- No cross-process desktop task visibility, background integrity, concurrent
  file execution, or automatic History pruning.
- No automatic execution or bypass of reviewed-plan confirmation.
- The desktop host requires standard Windows permissions and refuses elevated
  launches before exposing commands. [Defense model](docs/DEFENSE.md#21-supported-environment-and-trusted-computing-base)

## Documentation

- [Architecture](docs/ARCHITECTURE.md) — system layers, contracts, and milestone order.
- [Features](docs/FEATURES.md), [Bugs](docs/BUGS.md), and [Threat Model](docs/DEFENSE.md) — 
  present and future scope, known issues, and supported assumptions, tolerance policy, 
  measurement authority.

- [Commandline](docs/COMMANDLINE.md) — commands, review, output, and exits.
- [Database](docs/DATABASE.md), [Recorder](docs/RECORDER.md), and
  [History](docs/HISTORY.md) — local persistence and audit behavior.
- [Desktop UI](docs/DESKTOP_UI.md) — current WebView2 desktop delivery contract.
- [Core](docs/CORE.md) — shared contracts, session events, path safety and root
  authority.
- [Scanner](docs/SCANNER.md), [Planner](docs/PLANNER.md), and
  [Preflight](docs/PREFLIGHT.md) — observation, deterministic planning, and
  pre-mutation judgment.
- [Executor](docs/EXECUTOR.md) — guarded filesystem mutation, pipeline, and recovery.
- [Dispatcher](docs/DISPATCHER.md) — domain-blind admission, custody, control,
  and event fan-out.
- [Ingest](docs/INGEST.md) — latent draft of a later media-ingest workflow.
- [Inventory](docs/INVENTORY.md), [Verifier](docs/VERIFIER.md), and
  [Workflows](docs/WORKFLOWS.md) — retained location evidence and orchestration.
- [Tests](docs/TESTS.md) — verification levels, department routing, markers,
  and diagnostic commands.
- [Performance](docs/PERFORMANCE.md) — measurement methods, profiles, source-linked
  historical results and raw-evidence limitations; [Threat Model](docs/DEFENSE.md)
  owns evidence authority.
- [Detailed changelog](CHANGELOG.md) — dated task history grouped by milestone
  or version and phase.
- [Development tools](docs/TOOLS.md) — measurement tooling, the
  executor/verifier harness, deterministic corpora, and the settlement oracle.

- [Bridge](docs/BRIDGE.md) — external protocol, transport, retry/recovery and evidence.
- [Presentation](docs/PRESENTATION.md) — tree/view, search/sort and scale contracts.
- [Interfaces](docs/INTERFACES.md) — adapters, host/package and lifecycle contracts.
- [M2 plan](docs/M2_PLAN.md) — M2's checkpoint register and feature
  specification.
- [M3 proposal](docs/M3_PROPOSAL.md) — outcomes proposed for M3.
- [Handoff](docs/HANDOFF.md) — latest session's state and next steps.
- [Working rules](AGENTS.md) and their situational procedures for
  [scope](docs/procedures/SCOPE.md), [closeout](docs/procedures/CLOSEOUT.md)
  and [documentation](docs/procedures/DOCUMENTS.md).

Historical plans and investigations live in [docs/obsolete/](docs/obsolete/),
including the completed [M1 delivery register](docs/obsolete/M1_REGISTER.md).

## Changelog

Detailed task history and dates live in [CHANGELOG.md](CHANGELOG.md). This
README intentionally stops at milestone and phase summaries.

## M2

M2 makes NamiSync lasting and legible: what it did, knows and was doing survives
restarts, crashes, restores, retries and schema changes, and is shown honestly.

### M2 Segment S

The [sixth pass](docs/M2_PLAN.md#sixth-pass--removing-redundant-work)
simplified desktop command handling, Sync review, verification and History
pruning. It removed unused command labels, duplicate session state and
overlapping tests. All History prune confirmations now bind both reviewed
dates and the exact receipts. Browser retry behavior is unchanged.

The [fifth pass](docs/M2_PLAN.md#fifth-pass--database-paths) unified
database path handling and prevents database folders from taking the
place of settings, Presets or recovery files, even on first use.

The [fourth pass](docs/M2_PLAN.md#fourth-pass--consolidation-below-the-desktop)
consolidated scan evidence, execution and recovery, database guidance,
CLI startup and test setup. It preserved the saved formats and safety checks.

[Desktop simplification](docs/M2_PLAN.md#segment-s--simplify-the-desktop)
continued after G1. [Maintenance](docs/M2_PLAN.md#segment-s--simplify-the-desktop)
now shares confirmation, guidance and History reporting. Backup rotation
uses generation numbers so a clock change cannot reorder new copies.
The Database page can delete one confirmed maintenance backup or abandoned
temporary file at a time. This work closed the third pass.

The [previous close](docs/M2_PLAN.md#segment-s--simplify-the-desktop) followed B7 and B8.
The [test consolidation](docs/M2_PLAN.md#segment-s--simplify-the-desktop) shared browser
and installed desktop setup, grouped repeated Verify and CLI cases and
made design checks less sensitive to CSS grouping.

Plan and Inventory now share review commands. The desktop follows each
original request through delayed replies and keeps preset edits with
their original draft. The first pass met its size requirements at the S9
measurement. All 55 headed checks passed across runs, including frame
and data isolation. The
[second pass](docs/M2_PLAN.md#segment-s--simplify-the-desktop) now loads only
visible reviews, moves between loaded rows locally, treats folder
availability as advisory and reconciles late task creation after a removal.
The desktop now reads current task snapshots. The host keeps collecting
results while the page is busy and holds final status until the page
has displayed it. Both required size limits passed at the renewed
close. Product and total exceeded their advisory goals.

### M2 Segment O

[Optimization](docs/M2_PLAN.md#segment-o--optimization) covered review
indexes, History summaries, queue scheduling, database opens and ordinary
tests. The [saved-task study](docs/PERFORMANCE.md#saved-sync-after-s38--2026-12-28)
recommended keeping the current format.
The [first bugfix pass](docs/M2_PLAN.md#first-bugfix-pass) tightened
database path checks and clarified recovery, settings and CLI confirmations.
At [confirmed Windows session end](docs/INTERFACES.md#closing-the-desktop),
tasks share one second to wait for History. A saved pause records an audit
gap if History hasn't confirmed the write, even if it later catches up.
Acknowledge and Restore now commit each action together and report
uncertainty if confirmation is lost. Sync uses [compact run receipts](docs/RECORDER.md#idempotency)
at start and resume. Older builds cannot resume newly tagged runs.
[Sync and Inventory](docs/M2_PLAN.md#memory-per-sync-and-inventory-row)
retain less memory, including after a saved Sync reopens. In the
[large pause comparison](docs/PERFORMANCE.md#reopened-sync--2027-01-01),
opening and resuming took longer to reconstruct the saved state.
A [follow-up comparison](docs/PERFORMANCE.md#saved-sync-and-inventory-latency)
found faster reconstruction and faster Inventory window reads with the
same retained memory as the preceding build.
[Browse and Locations](docs/M2_PLAN.md#browse-and-locations) use smaller
Storage and comparison results, faster folder navigation and comparison
opening, and fewer cell updates as location counts arrive.
The three [backend ride-alongs](docs/M2_PLAN.md#ride-alongs-and-later) remain
deferred beyond M2.

### M2 Segment D

[Browse](docs/DESKTOP_UI.md#browse-setup) joins Sync and Integrity in
Setup. Saved tasks show their folders before selection. Reopening a
Browse task restores its paths and the comparison's recording switch.
Select **Compare** or **Scan** to get fresh results. Storage shows
drive space and device details without a folder scan.
[Compare folders](docs/DESKTOP_UI.md#comparison-review) highlights metadata
differences. Send to Sync opens a new draft and leaves the comparison open.
Record in Inventory defaults off. Turn it on to update both locations and
see one [Comparison run](docs/HISTORY.md#recorded-comparisons) in History.
From a recorded comparison, [adopt checksums](docs/WORKFLOWS.md#checksum-adoption)
for matching files in the whole tree or a folder, even offline. Run Verify
on the receiving folder to check its contents.
Scan a local folder or drive in [Storage](docs/INTERFACES.md#storage-scans)
to see what takes up space, including NamiSync trash and temporary files.
Click a folder in the [icicle chart](docs/DESKTOP_UI.md#storage-review)
or press Enter on its table row to explore it. When Plan reports a space
shortfall, **See what’s using target space** scans the displayed target
path in a separate Storage task.
Back beside the path stays inside Storage. The top-left arrow returns to
Browse. **Compare** fills in folder A with the current path.
The table and chart estimate size on disk. Hover over a size for the
logical length. Folder totals count each hard link by name. At a drive
root, the chart divides the height between scanned space after accounting
for repeated names, other used space and free space. Click either space
block to fold or expand both. When the estimates cannot be reconciled,
the table header still shows the available drive counters.
These figures cannot predict how much space deleting a file would free.
**Partial** folders have a measured subtotal. Storage shows
skipped folders by name without estimating their contents. Storage skips
links to folders and folders marked for cloud recall. A scan needs stable
folder IDs or a volume known to lack support for redirects.
Folder totals come from the scan. File sizes come from directory listings
and may lag writes. If a listing times out, **Retry** reads just that
folder and keeps the totals. A brief drive disconnect or folder swap
during a scan can go undetected. Rescan if the location changed. Storage leaves
Inventory, History and recents unchanged.

Right-click a file, folder or pair, or press Shift+F10, for
[path actions](docs/DESKTOP_UI.md#path-actions). Copy works offline.
Explorer and Properties check the volume and item first. History items
offer the recorded path for copying.

Drive scans include Windows and other system folders where access permits.
Scans cover up to [one million folders](docs/DEFENSE.md#13-stage-6-scalar-and-retention-walls).
For a larger tree, choose a smaller folder.

### M2 Segment C

[Segment C](docs/M2_PLAN.md#segment-c--work-survives-the-app) is complete.
Setup checks that a chosen folder still belongs to the same volume.
A single desktop writer saves task
admissions and replacements beside the ledger and History. Reopening restores
Setup and waits for the user to start work. Closing the desktop pauses
resumable work and warns before losing unsaved pauses or unsubmitted
pairs. Staying open leaves tasks paused until you resume them.

### M2 Segment B

Segment B started on 2026-12-13. While the window shows Mica, the page now
extends into the native title bar, falling back to the standard title bar in
high contrast and other opaque modes. A spike costed native Fluent overlay
scrollbars, which are not adopted. A task's function selector now sits in the
title strip with its unavailable reasons reachable by keyboard, a task review
reopens where it was left, and a development instance shows a badge after the
title. Review lists mark no row until focused, the focused row is the active
row, Space toggles its checkbox, row menus and focus hold through execution
ticks, refreshes and reorders, and row stripes no longer swap as the list
scrolls. Every key now starts from the active row, which stays on its item
through scrolls, view changes and rereads, and Autoscroll yields for as long as
the user scrolls. A History page shows recorded runs and their items and opens a
recorded pair in a new Setup. Locations lists the ledger's locations and can
purge acknowledged missing rows or forget a location, each recorded in History.
Database checks, backs up and restores both databases. A ledger restore names the
open tasks that stand in its way. Old file details can be pruned from History in
two stages while every run keeps its outcome and counts, and the command line can
archive either database and start it empty.
Database updates now run in stages behind a visible startup window.
A finished task can be retried or given a changed setup in place, with a link to
its previous run, and a check, scan or plan can be canceled without closing the
task. The task rail filters by state and offers Pause all, Resume all, Stop all and
Close finished tasks. A recorded run can carry one note. Every row of the segment
was complete on 2026-12-24. Segment B is closed.

### M2 Segment A

Source-tree runs default to a separate development data root, and the test
suite refuses the file, database and directory operations that would create or
change entries under the release's data folder. Live spikes settled the open
questions behind window framing, drag-and-drop, completion notifications, the
volume overview and stopping a scan. Databases written by v0.1.0 migrate to the
M2 schema with a verified backup, under a cross-process maintenance claim that
keeps migration and writers apart. The command line can check, back up and
restore either database, and a plan made before a ledger restore is refused
instead of run. Pause all and Resume all act on every task, sessions on one
spinning disk run one at a time, and up to 127 tasks stay open, with one more
slot kept for replacing a task; reviews load on selection. Plan and Inventory share one review surface, row table
and set of read flows, and Setup's tables use the same component. Plan review
judges files from the scans and leaves fresh checks to execution, and tests
are organized by primary department. Segment A closed on 2026-12-06.

### M2 Planning

The M1 register is archived and the M2 plan is active. Its checkpoint register
covers segments A to D, GUI polish, simplification, optimization and a closing
release. Implementation starts when the user accepts a row.

## M1

M1 expands the reviewed-sync runtime into a complete headless integrity,
history, and workflow product while building its secured headed WebView2 shell.

### M1 Release

The unsigned Windows x64 v0.1.0 Gertrud tester set completes M1 with exact
source/build identities, serviced runtime inputs, notices, recipient terms and
guides. Final release and packaged workflow checks pass; measured resources
retain the user's scoped acceptance and recorded qualifications. Preparation
does not include signing, publishing or external delivery.

### M1 Performance

Executor and verifier root holds, admitted path reuse and reduced duplicate
observations lower measured overhead while retaining per-access fallback and
effect checks. Local copies at or above 8 MiB use bounded aligned direct target
writes with exact EOF and atomic publication; capability failures select buffered
writes before streaming. All five final measurement bands passed readback. The
4 KiB band reached 1.40 MiB/s but its stated goal remains unmet; the 4 GiB
band reached 4,505 MiB/s. Plan review passed its 35 fixed scale criteria.
[PERFORMANCE.md](docs/PERFORMANCE.md) owns samples, provenance and comparison
limits. [Unbuffered source reads](docs/M2_PLAN.md#specified-ride-alongs) remain deferred.

### M1 Consolidation

Repeated executor checks, native dispatch variants, bridge recovery state,
desktop snapshot reduction, visual test recipes and unused mapping readers were
removed while preserving reviewed effects, settlement, source/target admission,
command identity and behavioral witnesses. Earlier product, test and document
consolidation aligned core contracts, stable component facades, the typed
settlement reducer and layered test routes. M1_PLAN was the sole active
delivery register; historical plans and studies are archived.

### M1 Hardening

Proportional defenses, current held-root attributes and fail-closed descendant
observation protect mutation boundaries. Cold/live database admission separates
normal WAL activity from reset-worthy incompatibility. Bounded task custody,
original command-outcome recovery, durable settlement and exact event/scalar
contracts keep failures and retries truthful. Named residual rendering and
native compatibility issues remain in BUGS/TESTS and their component owners.

### M1 GUI

Stage 6 delivered the secured WebView2 host, exact bridge, process-live tasks,
frozen Setup and shared location admission, bounded Plan review/selection and
execution, and live/retained result review with independent verification and
recording facts. Advanced Color flyouts suppress the reproduced dark shadow
halo; the compositor behavior remains deferred. A fixed local Fluent icon
vocabulary, accessible presentation and persisted cosmetic theme support the
headed shell. Inventory review adds bounded browsing, current evidence,
same-task Refresh, conditional missing-row visibility, shared row highlighting
and filter-scoped file selection
and standalone integrity controls/results. Plan/Verify navigation keeps original
execution review separate from ordinary current-state verification, including
repeatable verification of successful copy targets. Integrated lifecycle
verification is complete.

### M1 Features

Stages 1–5.5 delivered the headless reviewed-sync, inventory/integrity, history,
CLI, and reusable workflow product plus its development measurement tooling.

## M0

M0 established the reusable headless reviewed-sync baseline and its explicit-
plan safety model.

### M0 Hardening

Filesystem and reporting edge cases were hardened without weakening explicit
review or guarded execution.

### M0 Features

The first milestone shipped reviewed one-way sync through reusable core,
runtime, persistence, workflow, and CLI layers.
