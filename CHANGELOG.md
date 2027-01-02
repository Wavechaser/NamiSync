# Changelog

This file is the detailed task history. Entries are newest-first and use three
levels: `##` for a milestone or released version, `###` for a phase, and
`#### task (YYYY-MM-DD)` or `#### task (YYYY-MM-DD – YYYY-MM-DD)` for a
task-level delivery. The date or date range covers the summarized delivery;
related sessions and commits stay under one task. Before adding a new task,
first decide whether the session advances an existing one; extend that entry
when it does, and create a new task only when no existing entry accurately fits
the outcome. Put post-delivery work in the relevant hardening phase rather than
appending it to the original feature task. `README.md` repeats only milestone
and phase summaries; update its synopsis only when one of those summaries
changes.

Before named releases, milestone headings use names such as `M1`. After
versioning begins, headings use the version and codename, such as
`v0.1.0 "Gertrud"`.

## M3

Proposed. No implementation has started.

### M3 Planning

#### Propose M3 outcomes (2027-01-02)

[M3_PROPOSAL](docs/M3_PROPOSAL.md) indexes a source checksum check, a backup
record that travels with the drive and overlapped copy finishing, and suggests
homes for the work M2 leaves open. [Copy finishing](docs/PERFORMANCE.md#copy-finishing--2027-01-02)
records the supporting diagnostics. M2 gains one proposed row,
[M2-R2](docs/M2_PLAN.md#release), to reserve the `.namisync` folder before the
release. No product change.

## M2

M2 makes NamiSync lasting and legible: what it did, knows and was doing survives
restarts, crashes, restores, retries and schema changes, and is shown honestly.

### M2 Segment S

#### Simplify desktop command definitions and History prune confirmation (2026-12-30)

[S45 and S51](docs/M2_PLAN.md#sixth-pass--removing-redundant-work) removed
four unused native command labels and the separate confirmation path for
direct History callers. Payload validators still check IDs and revisions.
Every prune review now issues the same dated token the CLI and desktop
already used. [Browser retry changes](docs/M2_PLAN.md#browser-read-retries-after-gui-close)
remain unowned.

#### Remove redundant work across desktop, CLI and workflows (2026-12-29 – 2026-12-30)

[S43–S53](docs/M2_PLAN.md#sixth-pass--removing-redundant-work) connect
non-task desktop commands directly to the service and remove unused browser
labels. CLI Sync reuses the reviewed selection and its capacity calculation.
Refresh and Verify reuse admitted paths. A resumed check follows its frozen
selection even if the files' ages have changed.

Both verifier paths settle items from one reliable stream. The dispatcher
keeps one live session table by default. History rechecks the confirmed
dates and receipts once under the exclusive claim. The destructive
development reset helper and overlapping test cases are retired. Product
reset, stored formats, CLI output and bridge messages are unchanged.

### M2 Segment O

#### Preserve nested trash and folders with ignored children (2027-01-03)

[O45](docs/M2_PLAN.md#ignored-entries-and-nested-trash) keeps a child
backup's trash out of parent Sync, Inventory and Compare. Older trash
observations stay in the ledger without becoming missing. Sync leaves
folders containing ignored items in place and still removes eligible
siblings.

#### Reduce memory in open tasks and speed up Browse and Locations (2026-12-31 – 2027-01-01)

[O31–O37](docs/M2_PLAN.md#memory-per-sync-and-inventory-row) share exact
Sync and Inventory facts, retain only the scan information needed after
planning and reuse unchanged Plan rows on selection. Inventory computes
leaf totals when shown. Both cold gates passed. Reopening a saved Sync
with 99,999 settled copies retained 104.33 MiB less. Open and Resume
reconstruction took longer. Saved formats and review authority are unchanged.

[O38–O42](docs/M2_PLAN.md#browse-and-locations) limit Storage navigation
to the relevant child range, share equal folder names and comparison
facts, reuse filename order and skip unchanged Locations cells. The
[matched measurements](docs/PERFORMANCE.md#row-and-navigation-method)
cover memory, navigation, opening and renderer CPU.

[O43 and O44](docs/M2_PLAN.md#saved-sync-and-inventory-latency) cut
reconstruction time for a saved Sync and serialization time for Inventory
windows in [matched comparisons](docs/PERFORMANCE.md#saved-sync-and-inventory-latency).
Retained memory, path checks and reply formats were unchanged.

#### Investigate Browse and Locations performance (2026-12-31)

Proposed [O38–O42](docs/M2_PLAN.md#browse-and-locations) after
[measuring](docs/PERFORMANCE.md#browse-and-locations--2026-12-31)
Storage navigation and memory, comparison memory and ordering, Locations
updates and idle CPU. Clarified bulk selection and saved result reuse in
O36 and O37. No product changes.

#### Investigate memory per Sync and Inventory row (2026-12-31)

Proposed [O31–O37](docs/M2_PLAN.md#memory-per-sync-and-inventory-row) after
[measuring open tasks](docs/PERFORMANCE.md#sync-and-inventory-row-memory--2026-12-31).
The proposals share equal results, evidence and plan facts, derive file
rollups on demand and release scan file records after planning.
[Five further trials](docs/PERFORMANCE.md#further-row-memory-trials--2026-12-31)
covered scan lifetime, integrity results, Plan nodes, construction peaks
and saved Sync. A [review](docs/PERFORMANCE.md#row-memory-review--2026-12-31)
measured each change alone and added a repeat Sync. A
[follow-up](docs/PERFORMANCE.md#row-memory-follow-up--2026-12-31) added
rows for Plan selection and reopened Syncs, and the Inventory construction
peak to O33. No product changes.

#### Scan FAT-family drives with missing root timestamps (2026-12-31)

Sync can plan from or to [a volume with no root timestamps](docs/BUGS.md#bug-0543).
The scanner omits only the untimed root row and checks every child as usual.

#### Recognize empty drives in Storage and Sync (2026-12-31)

Storage and Sync recognize [an empty drive](docs/BUGS.md#bug-0542)
when Windows reports no matching entries on the first read. Missing
drives and interrupted listings still fail their checks.

#### Measure system drive coverage and native directory listings (2026-12-31)

The [Storage study](docs/PERFORMANCE.md#system-drive-and-native-directory-listings--2026-12-31)
measured Windows and drive scans, repeated ancestor checks, wide listings
and allocation by file identity. A [single-open trial](docs/PERFORMANCE.md#opening-storage-directories-once--2026-12-31)
found a tradeoff in which folder replacements the scanner detects.
The existing folder limit and scanning policy remain in force.

#### Keep reviews and retries on the intended work (2026-12-30)

[O29 and O30](docs/M2_PLAN.md#m2-sibling-review) keep Forget and Purge
review instructions on the selected databases and explain when saved
work blocks a restore. History rejects an empty run token. Comparison
keeps searches entered during Retry. An Inventory review limit no longer
leaves a saved Baseline marked as interrupted after a clean restart.

#### Save recovery sooner, apply missing-row changes atomically and speed up run opening (2026-12-30)

[O8](docs/M2_PLAN.md#segment-o--optimization) reserves
time for recovery at confirmed Windows session end. Tasks share the
first second for History. An unconfirmed audit leaves a gap even if
the writer later commits. Ordinary Pause and window close are unchanged.

Acknowledge and Restore commit the whole action together. CLI JSON v1
adds `visibility_disposition`. Only a completed action gives detailed
counts. An uncertain reply asks the user to check before retrying.
Reusing a retained desktop command ID returns the original outcome.

New Sync starts record a tagged digest using the verified plan
fingerprint. This build can resume both formats. Older builds cannot
match the new receipts. [Measurements](docs/PERFORMANCE.md#recovery-visibility-and-run-opening--2026-12-30)
cover locked History, transaction counts and 100,000-operation plans.

#### Trace sibling defects (2026-12-29)

The [M2 sibling review](docs/M2_PLAN.md#m2-sibling-review) found five
more cases across CLI selection, Comparison search, Baseline recovery
and root overlap.

#### Service database, CLI and desktop errors (2026-12-28)

The [second bugfix pass](docs/M2_PLAN.md#second-bugfix-pass) stops
interrupted planning and confirmation before Execute. Empty database
options fail before defaults are selected. A restore can no longer mix
location ids across ledgers in CLI scans, History attribution or desktop
counts and paging. Cold checks avoid SQLite's locked shared-memory bytes
and keep checking the main database and WAL. Backups use one committed
snapshot for counts and data.

Setup checks a path when keyboard focus leaves Clear and removes settled
wait notices. Desktop activation failures explain what to do next.
The Data page distinguishes damage from access failures. Task navigation
preserves pending creation and shows available recovery actions. The
rail keeps showing progress while another page is open.

The [first bugfix pass](docs/M2_PLAN.md#first-bugfix-pass) gives recovery
steps that keep the ledger and its sidecars together. Database paths that
would turn another database file into a folder are refused before creation.
CLI planning distinguishes malformed settings from access failures.
Unreadable confirmation input stops the command with exit 2. Review and
follow-up instructions now explain saved work, ledger copies and how to
list the relevant missing rows on the selected pair. The copied Verify
pause test uses one deadline across admission and pause. Regression tests
cover the status after a delayed New task opens and confirm that CLI
verification follows `--verify-after-copy` even when desktop settings change.

The [closeout fixes](docs/M2_PLAN.md#closeout-fixes) preserve deeply nested
settings files and report why they cannot be read. Backup and prune review
distinguish an inaccessible claim file from active maintenance. Recovery
tests now remove their pause hook even if no result arrives.
The standalone native host and transport fixtures now report zero
unsubmitted pairs at exit. All 74 headed checks passed across runs.

#### Reassess large saved Syncs after S38 (2026-12-28)

The [90,000-copy comparison](docs/PERFORMANCE.md#saved-sync-after-s38--2026-12-28)
found little change in reopening time. Full open and Resume restored the
same checkpoint and ordered results. O4 recommends keeping the saved format.

#### Automate ordinary checkpoint verification (2026-12-28)

The [checkpoint runner](docs/TESTS.md#4-ordinary-repository) retries
short-name skips on ordinary storage and checks both passes together.
All three runs matched the serial suite. CI and segment close stay serial.

#### Reuse the shipped schema reference (2026-12-28)

Each database role builds its immutable reference once per process.
[Repeated opens](docs/PERFORMANCE.md#database-opens--2026-12-28) were
faster while every admission still checked the database and its metadata.

#### Choose recovery priority at Windows session end (2026-12-28)

The [locked History study](docs/PERFORMANCE.md#locked-history-at-session-end--2026-12-28)
found that the desktop can return to Windows before the pause is saved.
O5 favors saving recovery with an explicit audit gap in that case.
O8 proposes implementation. No deadline changed.

#### Restore unattended bridge timing collection (2026-12-28)

The [benchmark page](docs/BUGS.md#bug-0523) now identifies its empty
pair list when closing. The desktop keeps its normal confirmation rules.
The [full renewal](evidence/EV-0076/README.md) passed all five History
and five installed bridge runs.

#### Share disk observations during queue scheduling (2026-12-28)

Inventory and integrity tasks on the same selected mount now share
successful disk reads for one scheduling pass. The [128-task fixture](docs/PERFORMANCE.md#scheduling-passes--2026-12-28)
needed 149 disk lookups at the median, down from 8,055. Each later pass
reads again.

#### Speed up History summaries (2026-12-28)

Finalized runs skip recounting duplicate and rejected receipts on list
and detail reads. The [mixed page](docs/PERFORMANCE.md#history-summaries--2026-12-28)
took 61 ms at the median, down from 84 ms.

#### Speed up review indexes (2026-12-28)

Packed and iterated shared review indexes in bulk. The median for six
[Compare actions](docs/PERFORMANCE.md#review-indexes--2026-12-28) fell
from 1,239 to 589 ms on the 150,000-row fixture. Large Plan and Inventory
views kept the same order, windows and selection.

#### Plan product and test optimization (2026-12-28)

Added [seven proposed checkpoints](docs/M2_PLAN.md#segment-o--optimization)
and recorded the [design measurements](docs/PERFORMANCE.md#segment-o-design-diagnostics).
Proposed automatic coverage of volume-specific tests and reuse of reference
schemas. [Routine verification](docs/procedures/CLOSEOUT.md#routine-verification)
now favors the existing parallel run. Serial gates remain in force.
Traced the pause delay under History contention. Deferred verification
open lookahead, small-file copy batching and unbuffered source reads
beyond M2. Product behavior is unchanged.

### M2 Segment S

#### Unify database paths and protect companion files (2026-12-28 – 2026-12-29)

The [fifth pass](docs/M2_PLAN.md#fifth-pass--database-paths) checks Windows
path spelling before resolution so invalid names cannot silently select a
different folder. Ordinary and extended drive paths open the same databases.
Live database pairs on UNC paths are refused before creation. Inventory
and maintenance now reject folders that would block companion files,
including recovery files in either database folder and custom settings.

#### Consolidate scan, execution and recovery decisions (2026-12-28)

The [fourth pass](docs/M2_PLAN.md#fourth-pass--consolidation-below-the-desktop)
unified CLI startup, database refusal guidance, scan reconciliation and
operation classifications. Each live execution keeps its start and ledger
binding together. Reopening a saved task reuses the decoded plan for
progress. Inventory actions share a location lookup that discards stale
mounts. Test setup now shares database snapshots and post-copy executors.

### M2 Segment D

#### Keep Storage results usable when coverage is partial (2026-12-31)

[Storage](docs/DESKTOP_UI.md#storage-review) shows **Storage ready** when
it has a snapshot. The page identifies skipped and unreadable folders.
Close finished tasks can include released ready and canceled scans.
Failed and refused scans stay open.
When the drive breakdown is unavailable, Storage shows the known figures
and explains missing file IDs, the hard-link tracking limit or a gap in
drive measurements, even with the chart hidden.

#### Scan whole drives and estimate size on disk in Storage (2026-12-31)

[D11–D14](docs/M2_PLAN.md#storage-follow-up) check and enumerate each
folder on one handle. Scans include accessible Windows folders and fold
up to one million folders in place. [Storage](docs/DESKTOP_UI.md#storage-review)
ranks by estimated size on disk, counts hard links by name in folders
and corrects for repeated bytes in a separate drive column. Hover for
logical sizes. [Measurements](docs/PERFORMANCE.md#integrated-storage-scan--2026-12-31)
cover NTFS, exFAT, wide listings and the system drive. Sync, path actions
and cloud folder exclusions keep their own rules.

#### Review Browse across tasks and restarts (2026-12-27)

Close a drive's menu when a poll identifies the volume. Keep focus on
the drive and reuse unchanged space meters while other drives respond.
Keep Browse drafts editable when cancellation is pending or task
updates stop. Reuse loaded Browse settings when switching tasks.
Check restart behavior even when recording stops between
the two folders.

Investigated Storage root checks on disposable trees. Recorded timing,
fallback behavior and the effect of keeping a folder open during a scan.
Storage now checks the root at the start and end of the read-only walk,
as Sync does. Share the scanner's mounted-root handling and keep checks
below the root and on focused reads. [DEFENSE §2.1](docs/DEFENSE.md#21-supported-environment-and-trusted-computing-base)
records how a temporary replacement can escape detection between checks.

Fixed six [review findings](docs/M2_PLAN.md#segment-d--look-before-syncing).
Saved tasks show their folders before selection. Storage explains why a
listing failed and lets you retry without losing scan totals. Compare
distinguishes unavailable folders from database overlap. Inventory and
Sync Plan also identify database overlap.

Checksum reviews explain why no files qualify and what to do next.
Adoption reports maintenance and confirmed write failures separately.
If a commit might have succeeded, the outcome stays unknown and
NamiSync never repeats the write automatically.

#### Reopen Browse tasks (2026-12-27)

Reopen a comparison or Storage task with its submitted paths and
recording choice. Select Compare or Scan when ready. Results and
checksum adoption approvals expire on exit.

#### Inspect files and folders from a row (2026-12-27)

Copy a recorded path, show an item in Explorer or open Windows Properties.
Paired rows group actions by side. Missing files can lead to their
containing folder. History items offer Copy only.

#### Explore folder sizes in the Storage icicle (2026-12-27)

Click a folder block to open it. The chart and table share highlights,
breadcrumbs and navigation history. Small blocks keep details on hover.
When space runs short, Plan can open a separate Storage scan of its
target. A shortcut at the scan root opens `.synctrash` when present.

#### Inspect local folder and drive totals in Storage (2026-12-27)

Browse now scans a local folder or drive and shows subtree totals alongside
the focused folder's files. Sort by size, enter a folder, rescan it or send
its path to Compare folders. Large listings group other files in one row.
Storage marks unreadable areas and keeps Inventory, History and recents
unchanged. Listing sizes may lag writes, particularly through hard links.

#### Measure disk usage before building Storage (2026-12-27)

Compared two metadata walks of F: and modeled directory and file retention.
The [size probes](docs/PERFORMANCE.md#disk-usage-study) found stale listing
sizes even after a write through a different hard link had finished.

#### Adopt checksums from a recorded comparison (2026-12-26 – 2026-12-27)

Preview now looks up each reviewed row by primary key, avoiding a repeated
scan of the location for every batch. Comparison search, filters and folder
navigation reuse the validated tree and sort order. Cancel can interrupt
Inventory readback between batches without losing confirmed writes.
Canceling or leaving a preview releases its reviewed pairs without
affecting a newer confirmation.

Browse can fill missing checksums in either direction after a counted
review of the whole comparison or a folder. Changed pairs are skipped.
Inventory labels adopted checksums until verified. History records one
summary per confirmation. Ledger v7 preserves existing evidence.

#### Record a comparison in Inventory (2026-12-26)

Turn on Record in Inventory to update both locations and see stored checksum
evidence in Details. Desktop and CLI History show one Comparison run with
both folders. If interrupted, it identifies which writes were confirmed.
Recording never adopts checksums.

#### Compare folders and send to Sync (2026-12-26)

Browse compares fresh scans in one searchable tree. Review differences,
inspect both sides or send A and B to a new editable Sync draft. Read-only
comparisons create no History run or recent entry and never use the ledger.

#### Browse Setup and volume overview (2026-12-26)

Browse keeps separate folder drafts and shows a sortable drive list.
Refresh reads drives independently so a slow drive can answer later
without holding up other rows or desktop exit. The overview uses no
ledger or recent entries.

### M2 Segment C

#### Open saved work without blocking other tasks (2026-12-26)

Large saved Syncs rebuild faster and use less peak memory. The desktop
can list, start, pause and save other tasks during opening. Exit preparation
counts already saved work without waiting for the review to finish.
Resume all says how many tasks it left paused because they were still opening.

#### Keep checked folders on their original drives (2026-12-26)

Add pair waits for both folder checks. Setup refuses a different drive
at the same letter when starting a task, replacing one or saving a preset.
Check the changed folder again with Enter or choose another folder.
Queued pairs keep their checked folders through Pause all and Resume all.
Segment C closed after integrated recovery review, the large Sync pause
gate and installed desktop verification.

#### Clarify paused Sync folder recovery (2026-12-26)

When a drive is unavailable or its letter has changed, Resume explains
which folder needs to be accessible at its original path.

#### Speed up saving a paused Sync (2026-12-26)

Sync reuses the reviewed plan, reads progress directly from the checkpoint
and saves records in compressed batches. This reduces the time needed to pause a large run
during Windows sign-out. Existing saved runs remain readable.

#### Correct saved task recovery (2026-12-26)

A refused load no longer looks like a crash after a normal exit. An
unconfirmed opening still requires Open anyway.
If a corrupt saved input cannot be read or deleted, the interrupted task
can be retried from Setup or closed without discarding other tasks.
Resumed Sync and linked Verify keep a reason when the full list of
preflight failures is too long to display.

#### Verify desktop recovery across restarts (2026-12-26)

Tested ordinary exit and forced termination with several kinds of work
on the same rail. Reopening started no work. Resume kept completed items
and Retry returned interrupted Sync tasks to review without repeating
copies. The integrated review closed Segment C.

#### Close the desktop with work in progress (2026-12-26)

Closing pauses resumable work and asks once if tasks are active or
work could be lost. Stay open keeps pauses and holds in place. Exit
waits for scans and plans to stop. Windows sign-out and shutdown give
pauses a short time to save without asking for a decision.

#### Follow related runs in History (2026-12-25)

Move between recorded scans, checks and Sync executions on a desktop
task and its replacements. History keeps these links after tasks close.
The History v12 update leaves earlier records unlinked. Previous run
still opens the Sync execution when a check followed it.

#### Resume standalone integrity checks (2026-12-25)

The desktop resumes saved Verify, Baseline and Rebaseline runs with
their earlier results. If a pending inventory entry disappeared or left
the selected scope, History explains why that file was not checked.
Other candidates continue. A replacement at the same path is never
substituted for the original row.

#### Resume a paused Sync after restart (2026-12-25)

Desktop Sync keeps settled operations and linked verification across a
deliberate pause. Reconnect an offline drive and resume the same run.
Stop all cancels other work before opening saved pauses one at a time.
A pause whose last opening was interrupted waits for Open anyway.

#### Explain waits for another NamiSync process (2026-12-25)

The task rail and CLI identify volume waits separately from local queuing
and user holds. The CLI adds a `wait` line to JSON stderr for each session
it observes waiting. History and workflow progress stay unchanged.

#### Hold unstarted desktop work across restarts (2026-12-25)

Queued Sync executions and integrity checks reopen held. Resume keeps
the original run and selection. Closing the app preserves unstarted
work. Stop withdraws it. Scans still require a fresh start.

#### Bind Execute to one reviewed revision (2026-12-25)

Desktop Execute saves the reviewed revision and its run before scheduling.
If the save cannot be confirmed, the review stays locked until reopening.
Canceling before the first file still consumes the admission.

#### Distinguish interrupted desktop work from unfinished History (2026-12-25)

After the previous desktop owner exits, Retry on an interrupted task
starts a new plan or full scan. A matching recorded outcome stays in
History. An unfinished History entry alone may still have a live writer.

#### Reopen desktop tasks at Setup (2026-12-25)

Saved tasks reopen in rail order. Edit setup finds the saved folders again.
Plan again starts a fresh Sync review with default selections. Full scan
checks the entire Inventory folder, even after a narrower Refresh. Reopening
starts nothing. An unknown prior outcome blocks starting from that task.

#### Save admitted desktop tasks (2026-12-25)

The desktop saves Setup and folder identities before scheduling work.
Replacement saves the new task and its predecessor's disposition together.
Close retires a saved task. A new Sync plan can still finish in memory
after a definite save failure, with a warning and Execute unavailable.
Maintenance checks the affected database's saved work before replacement,
forget or purge. History remains independent.

### M2 Segment G

#### Polish Storage navigation and drive space (2027-01-03)

[Storage](docs/DESKTOP_UI.md#storage-review) puts one wrapping path above
the table, previews chart branches there and keeps actions in one row.
The chart tries both ancestor levels before zooming in, keeps compact
links to large siblings and folds other used and free space together.

#### Settings (2027-01-01)

Added a small Easter egg that respects reduced motion.

#### Browse, Storage and task controls (2027-01-01)

Browse puts comparison actions together and uses the shared drive sort
combobox. Wider drive cards stack sooner. Storage keeps notices in the
path card, aligns coverage labels and emphasizes the active branch with
stronger opacity steps and two-line folder names where space allows.
The current folder's [name and size](docs/BUGS.md#bug-0545) stay legible
in forced colors.
Right-clicking a task or empty list space offers New task and the four
rail actions without opening or selecting a task.
Actions opens from the right, and disabled reasons dim with their
labels in both menus. Shorter task statuses keep full explanations on
hover and in accessible descriptions.

The drive sorter is 40 px narrower at default scale. Compare emphasizes
status with text and color, labels file and folder conflicts **Type
mismatch** and dims sizes and dates. Storage keeps all four columns
reachable by scrolling, gives Name extra space and shows local times
to the minute.

#### Database and History controls (2027-01-01)

Database moves actions into the title row and check results and file
details into each live card. Settings holds retention and automatic
pruning. Both pages offer the same reviewed Prune action. If you leave
Settings while enabling automatic pruning, a [failed save](docs/BUGS.md#bug-0544)
appears with the removal counts when you return. History's narrower
date button still fits a full range.

#### Storage navigation and sizing (2026-12-31)

The Storage table gives more room to names and the chart by dropping
row meters. The chart keeps two levels of parent folders where available
and uses the theme's accent with opacity for depth and focus.

#### Database file cards (2026-12-31)

Ledger and History show their last check, main file modification time,
main and WAL sizes and total above individual backup cards.

#### Background task feedback (2026-12-30 – 2026-12-31)

The Windows taskbar follows active runs across tabs, shows a pause or
background error, and flashes only for failures, refusals, partial failures
or checksum mismatches. Returning clears attention. Saved results stay silent.

Settings can enable Windows banners for selected background runs.
Individual banners identify the task by its Setup folders. Grouped results
omit paths and keep checksum mismatches visible. An optional banner marks
the start of automatic verification. A selected final result within the
same group replaces it. Notifications
start off. Turning off removes the per-user registration. Removing the
portable app while enabled leaves that registration behind.

The component gallery can send a labeled sample of the grouped mismatch
banner, minimize and flash its own taskbar button, or show three seconds
of progress without starting a task.

#### Plan background task feedback (2026-12-29)

[G29 and G30](docs/M2_PLAN.md#background-task-feedback) propose taskbar
progress and attention, then opt-in Windows notifications grouped across
nearby completions. The plan includes run-type choices and optional
activation of the running window. Desktop behavior is unchanged.

#### Setup folder drops (2026-12-28 – 2026-12-29)

Drop a folder from Explorer onto an editable path in Sync, Integrity or
Browse. Refused drops preserve the previous selection.

#### Live checksums (2026-12-28)

Sync and Integrity show newly stored checksums in the file list and open
item details while work continues, including during Pause.

#### Browse and Storage polish (2026-12-28)

Storage keeps Back inside folder history. The icicle starts with the focused
folder, uses the theme accent and shows free and unaccounted space on drives.
The table distinguishes partial totals, skipped folders and unreadable folders.
Browse shows clickable drive cards with binary units. Sort by drive letter,
volume name, free bytes or percentage free in either direction.

#### Preview high contrast in the development shell (2026-12-22)

Run `.\tools\desktop\gui.ps1 -Mode forced` to preview dark forced colors
and the opaque high-contrast frame without changing Windows settings.

#### Keep button states visible in the gallery (2026-12-22)

The button matrix retains its hover, pressed and focus examples after
the window tests. An interactive selector and the calendar examples
now follow the matrix.

#### Smooth file progress in review tables (2026-12-22)

Copy and verification bars now glide between updates for the same item.
Falling values and new items display immediately.

#### Search all recorded locations (2026-12-22)

Locations searches across pages by recorded path, volume label and serial.
Matches are literal and case-insensitive. Use `path:` to search only paths
or `vol:` or `volume:` to search only volumes.

#### Align title selectors and move Setup mode into the title strip (2026-12-22)

Setup switches between Sync and Integrity above the work cards. Setup,
review and History and Data selectors now start at the same card edge.

#### Reorganize the component gallery (2026-12-21)

Control states, progress samples, flyouts and icons use the page width.
The gallery checks icon inventory overlap and keeps the older lifecycle
and action samples only for diagnostics.

#### Refine History and Data controls (2026-12-21)

History filters by multiple activities at once. Dates use YYYY-MM-DD
and Until includes the selected day. History, Locations and Database
use icon-only Refresh buttons. Paging arrows are centered and retain
their existing destinations.

#### Filter History with one calendar (2026-12-21)

History replaces six date dropdowns with a single calendar beside Activity.
Choose Range for two inclusive dates or click one day twice. From and
Through keep one end open. Clear followed by Apply restores all dates.
The picker covers the current year and the previous nine.

#### Preview a calendar and date ranges in the gallery (2026-12-21)

The gallery now has single-date and range pickers with month and year
browsing, hover preview and keyboard navigation. All three grids scroll
continuously. A month abbreviation appears above each first day. Header
arrows briefly slide the rows when motion is enabled. Range shading
meets the circular day highlights. Selecting
today adds a thin inset ring. A third example demonstrates optional
date limits. Apply confirms the draft and Escape discards it. History
keeps its existing filters for now.

#### Refine preset rows, volume badges and the component gallery (2026-12-21)

The table paint-order check now follows the visible-row striping rule.

Empty preset tables keep their headers and five row slots. Striping continues
across saved rows and empty slots when the name editor closes. Names wrap to
two lines in a fixed-width column. Sync lists the source above the target
and keeps their labels in tooltips. Active settings in Presets and Plan
use filled icons.

Preset badges group the label and serial in monospace. Locations badges contain
only the serial. Volume IDs and review checksums use monospace type.
Gallery controls wrap below the caption strip to clear the window buttons.

#### Identify saved folders and read Sync settings at a glance (2026-12-21)

Setup presets show each disk's saved serial and its label when available.
Long paths keep both ends visible. Sync presets show four aligned icons
for verification, deletion policy, trashing replaced files and filter count.
Hover for the settings text. Integrity presets keep the folder line alone.

Clear buttons in Setup, the task rail and review share hover, press and
disabled styling. Inline Save uses the outline icon.

#### Create and reorder presets in Setup (2026-12-21)

Save preset opens a draft at the end of the list. Save and Cancel use the
rename controls. Long lists scroll to the draft and the saved row keeps focus.
The Presets header shows delays, problems and recovery details while routine
actions stay quiet.

In Edit presets, drag the dots beside a name or focus them and press Up or
Down. Sync and Integrity keep independent orders across restarts.
The Name heading and preset names stay aligned when toggling Edit.
Save and Cancel share the transparent style of Rename and Delete.

#### Resize record columns and edit presets in place (2026-12-21)

History, Locations and Database now sit on cards. Drag a divider or use
Left and Right on it to resize a column. Folders and Location take up the
remaining space as the window changes. The rail uses Database Settings,
and Restore and Delete use icons with file-specific tooltips.

Preset actions fit the Availability column. Edit uses a filled pencil while
active. Rename offers Save and Cancel icons. Press Delete twice within
five seconds to remove a preset, or press Escape to disarm it.

#### Navigate table rows and identify volumes (2026-12-21)

Tab enters History runs, Locations, Presets or Recent pairs once. Use
Up, Down, Home and End to browse, then Enter or Space to act. Locations
shows the volume serial alongside the recorded label when available.

#### Separate location and database maintenance (2026-12-20)

History and Data now opens a three-way switcher. Locations shows the
selected folder's counts, Purge and Forget beside the table. Database lists
the backups and file details alongside Check, Back up and Restore. Switching
pages keeps an operation in progress and its result on the page it came from.

### M2 Segment S

#### Simplify database maintenance (2026-12-20)

[DEFENSE §3.3](docs/DEFENSE.md#33-proportionate-error-handling) and the
scope procedure distinguish reporting a failure from diagnosing it,
guiding the user and recovering automatically. Each responsibility
depends on the consequence and the cost of the response.
[S23–S28](docs/M2_PLAN.md#segment-s--simplify-the-desktop) share CLI and
desktop confirmation flows, show service guidance and report what History
recorded without retrying a change. Unfinished Forget and Purge outcomes
stay unknown. Tests separate executable discovery from recovery advice.
[S29](docs/M2_PLAN.md#segment-s--simplify-the-desktop) orders backups by disposable
generation and names the file kept before Restore. Earlier timestamp-only
backups remain usable. S30 adds Delete beside Restore for individual
maintenance backups, with confirmation and a fresh identity check.
S31 uses the same action for abandoned temporary files in File details.
[Segment S closed](docs/M2_PLAN.md#segment-s--simplify-the-desktop) after the serial suite,
import checks and installed Data, History and restore-on-close journeys passed.

#### Consolidate desktop tests (2026-12-18)

- [S19–S22](docs/M2_PLAN.md#segment-s--simplify-the-desktop) share browser setup and
  installed journey handling. A failed journey stops queued page input.
  Verify's headline and warning combinations now have one exhaustive
  test, with separate checks for the rail, Inventory and Plan. Five CLI
  cases use named parameters.
- The SH-G-11 checks allow equivalent CSS grouping and test each state's
  colors and non-color cues. The installed gallery checks rendered switch
  geometry. Product code is unchanged.
- [S18 closed again](docs/M2_PLAN.md#segment-s--simplify-the-desktop) with 818 fewer
  test lines across 25 files. History and installed bridge timing passed
  on wire v7. B6 History is the next proposal.

#### Admit setup folders once per start (2026-12-18)

- Starting a plan from setup checked both folders twice. It now checks
  each once and compares the two results. A start measured about 22 ms
  instead of 42 ms on a machine with 14 volumes. Nested and identical
  folders are still refused.

#### Close desktop simplification (2026-12-18)

- Verified the integrated desktop ownership and recovery paths. All
  three maintenance trials now pass without changing test expectations.
  The serial suite passed 9,088 checks, with five environmental skips.
  All 20 affected installed checks and all 13 import contracts passed.

#### Check desktop behavior through product actions (2026-12-18)

- After review, retired checks that pinned the exact code of test and
  benchmark scripts and of page startup. Probes now cover an unconfirmed
  startup reply, a message shown while starting, the Close tooltip and
  the work-area role.
- Review probes use the app’s readers and callbacks. Test actual task
  capacity, release, selection, button states and sequence lifetime.
  Keep precise fault injection where ordinary actions cannot force a race.

#### Shorten routine test runs (2026-12-18)

- Reuse the suspended Job launcher for Node, reduce repeated fixture work
  and wait for actual delivery in the copied Verify race. Twelve workers
  now qualify for routine ordinary runs. CI and segment close stay serial.

#### Keep benchmark environment history (2026-12-17)

- Retain Windows builds and WebView2 versions with timing results.
  An update within the supported profile no longer forces a new
  collection. Investigate suspected regressions after updates.

#### Keep task results while the page is busy (2026-12-17 – 2026-12-18)

- Read the latest task state from the host. A delayed page can skip
  intermediate progress without blocking the host's collection of results.
  Genuine gaps still show a warning.
- Keep final results until presentation succeeds. Retry updates reads
  immediately. A delayed release reply can no longer block updates for
  a new session on the same task.
- Clear an armed Cancel across a Pause and Resume between page updates.
- Batch progress and item results for 25 ms, so copying many small files
  no longer costs about one page read per file. The installed bridge
  timing still passes.
- Recover task updates automatically after a failed host subscription.
  Retry updates appears only if that keeps failing.

#### Simplify desktop reviews, Setup and task creation (2026-12-17)

- Switching tasks during a Plan selection now clears the pending notice
  on reply and shows a conflict or commitment when you return.
- Load Plan and Inventory when visible. Keep controls and original
  command recovery available during a reread. Skip busy automatic
  Follow jumps and keep explicit navigation available.
- Move locally through loaded rows. Keep Shift and Ctrl ranges with
  the host and retire a range when plain travel lands. A pending move
  leaves Space on the displayed scope.
- Reuse folder checks across unchanged lists and renames. Try a preset
  or recent pair even after an offline indication. Apply checks folders
  afresh and replaces options only in the unchanged draft. Save answers
  survive edits and rereads in the same editor.
- Replace per-request removal histories with one shared token. When a
  confirmed creation needs a fresh list and that read fails, Retry task
  list checks membership without creating another task.

#### Plan a second desktop simplification pass (2026-12-17 – 2026-12-18)

- Reassessed S14 and S15 by user consequence and the cost of keeping
  each behavior. Compared one application update per delivery with a
  repeatable read of host state and identified which failures each removes.
- Investigated which events the page needs and how delayed task creation
  affects the rail. S10 traced when returning to a review needs fresh
  ledger or integrity evidence and reproduced a stuck Close after Verify
  starts. The S15 decision and S10 implementation remain open.
- Appended [S10–S16](docs/M2_PLAN.md#segment-s--simplify-the-desktop) after S9.
  The proposals cover cached reviews with live session observation,
  best-effort Follow, local travel with staged ranges, advisory availability
  for presets and recent pairs, and another verification review. Task
  creation and bridge delivery each start with an investigation.
- Amended the rows after a review against the code. The review effort
  decision and the S15 observation study now come before S10. S10 looks
  for one revision-based return contract and takes on the stuck Close.
  S11 gets a last best-effort Follow at pause or end. S12 deletes unused
  travel commands first and prevents Space from using an abandoned range.
  S13 gives every preset message one lifetime. Each row closes only when
  its listed deletions are gone.
- Split the closing work into S16–S18. S16 weighs direct Node launch
  against its maintenance cost and investigates parallel timeouts.
  S17 protects independent checks, includes five browser probes and
  repeats three maintenance changes to measure test coupling. S18 checks
  which behaviors disappeared and covers the S15 follow-up journeys.

#### Desktop consolidation (2026-12-16 – 2026-12-17)

- S1 aligned recurrence review with the consequence of a failure and
  distinguished explicitly planned instances from new discoveries.
- S2 documented desktop ownership and the three pending cutovers. Added
  wheel import direction and native access checks and exercised readiness,
  appearance and a held preset command on the same message channel.
- S3 restored table-loading instrumentation around admitted tree paints
  and checked installed asset restoration on success and child failure.
- Direct and desktop execution now freeze and settle one reviewed selection.
  Losing the lifecycle publication reply leaves an admitted plan committed.
- Joined Execute callers now finish even if recovery fails. Task listing
  reconciles the original receipt. Concurrent Setup starts explain when
  admission is busy and a manual retry is safe.
- Plan review reads commitment from the service. Task lists preserve the
  original execution session through Verify and release.
- S4 uses that identity to settle a lost Execute reply and dismiss its
  confirmation even if the Plan view is unavailable. Old lists and drains
  can no longer undo terminal progress, release or task replacement.
- Plan and Inventory now follow one Close attempt. Reload preserves Pause
  and Plan again recovery, and a delayed Plan again reply cannot reopen
  a closed tab. Shared browser probes exercise these command paths.
- An Execute whose outcome cannot be confirmed now checks the task list at
  once. The task follows a run that started, or becomes editable again if
  none did, instead of staying blocked (BUG-0412).
- Segment S now requires product and total code size to shrink from the
  post-S4 Execute fix. Lower targets are advisory. Useful tests and
  readability remain protected.
- S5 keeps review commands bound across Reload. An unreadable final
  selection or control reply permits Close on the original session while
  replay stays blocked. Refused Close resumes the latest review request
  and preserves typed search. Initial table timing now starts before
  the read on both surfaces.
- S6 keeps Space on the intended selection when an arrow reply arrives
  late. If the highlight changed, both lists ask for a fresh highlight.
  Paging in a disabled checkbox leaves Follow and scroll alone.
- S7 keeps preset names with their Setup drafts. A late Apply or Save
  cannot change another draft or take focus. Save, rename and delete
  report their original result even if the list cannot refresh.
- S8 moved bridge calls out of the router and controls. Plan and Inventory
  share the command owner for review reads, publication and Follow.
  Settings retains filter edits across reopening. An unknown batch row
  leaves later Check actions available. A late Create reply cannot reopen
  a closed task, reset a newer session or overwrite a batch child's draft.
- S9 checks command recovery with notices removed or replaced. Paired
  Plan and Inventory tests exercise late replies and intentional differences.
  Browser tests compare wire errors with Python and retain exact examples
  for recovery, confirmations and parameterized results. The Integrity
  control probe now checks that an unknown Cancel stays unresolved without
  replay until the session ends.
- A confirmed preset save closes its name row and says so even if Setup was
  edited while it was pending, and a folder recheck no longer hides why a
  save was refused (BUG-0422).
- The material test now reports a startup failure after the host has
  exited without trying to close the destroyed window (BUG-0423).
- Data isolation and transport checks now ignore Windows directory
  allocation sizes while preserving checks for changed entries, timestamps
  and file data (BUG-0424).
- A failed browser probe now stops the native folder wait and reports
  the original failure (BUG-0425). All 55 headed checks passed across runs.

#### Project pages tool (2026-12-16 – 2027-01-01)

- Added `python -m tools.pages`, which builds standalone HTML pages of the
  project's history, its architecture and the M2 plan from the checkout.
  Curated decisions, eras and the architecture model live beside the
  builders; counts, dates, format versions and line totals are read at build
  time. [TOOLS](docs/TOOLS.md#project-pages) describes each page's inputs.
- Rebuilt the plan page as a status board. It shows rows in progress, next,
  paused and recently finished, and every segment including S as
  state-coloured checkpoints. The checkpoints carry their dates, dependencies
  and section labels, and selecting one opens its row as an outline. The board
  fills any window width.
- Grouped a segment's rows under its `####` sub-headings on the plan board,
  folding finished groups, and set the 13 delivered B12, B13 and B16 to B19
  rows to complete in [M2_PLAN](docs/M2_PLAN.md), with dates added to S10 to
  S14. The register now requires a closing row's status to read complete
  with its date.
- The history page's latest era now runs to the last commit, so the commit
  wave no longer stops at its curated end date. Its lines-changed view
  shows added and removed lines apart, and the codebase size chart reads
  out any date on hover or with the arrow keys.
- Gave the History page, the Locations and Database pages, purge and forget,
  and database guidance their own blocks on the architecture page, so every
  source file has an owner again, and corrected its ledger version, CLI
  commands and control codes.
- Narrowed the register's row states to proposed, active and complete, each
  with its required date. The plan page shows only those and its build warns
  about a row that breaks the rule. B3 is complete with its last split row.
  G21 to G24 and S18 are written as rows, so the board counts them.
- Brought the pages up to the close of Segment D. The history page rewrites
  its lede and M2 era and adds seven decisions from 17 December on. The
  architecture page gains Browse, shell actions, saved tasks and the desktop
  recovery store, with traces for resuming a Sync after a restart and
  comparing two folders, and drops claims those features made untrue.
- Segments G, O and S follow D in the register and on the plan board. "Next"
  covers every open segment instead of the first, and a row waits for all
  the rows its status names.
- The history page shows and searches outcomes written as paragraphs. Since
  Segment C it had listed them with no text. The architecture page gains a
  block for the Windows taskbar and banners.

#### Schedule desktop simplification before the rest of B (2026-12-16)

- Paused Segment B after B12/B13. [M2_PLAN](docs/M2_PLAN.md#segment-s--simplify-the-desktop)
  proposes procedures and an import law first, then consolidation of
  execution, task and review state, table actions, Setup and shell routing.
  Exit requires simpler ownership and a net reduction in code, with
  redundant tests retired as their replacements land.
- Amended the plan after a review. Known instances count as planned work,
  import direction is tested from S2, BUG-0399 is repaired before S3's other
  work and a shared probe harness comes before S4's. S6 keeps B15's travel
  rule. Each row reports its size change, with an exit target agreed after S4.
- Kept selection admission in the service in S3's design, separated S4's
  observations and attempts, and named the WebView2 message receivers in
  S2. Preserved and replayed the B13b preset cases for S7 in
  [EV-0061](evidence/EV-0061/README.md).

### M2 Segment B

See-and-act-on-what-happened work: window framing and navigation, History and
Data pages, maintenance in the desktop, in-place retry and rail actions. M2_PLAN
owns checkpoint scope and gates. Segment B started on 2026-12-13.

#### Correct and condense the module documents (2026-12-25)

- Corrected about 50 statements that no longer matched the source, across 19
  documents. Rebaseline also accepts files without earlier evidence, a root
  containing NamiSync's own databases is refused and not filtered, and the token
  that confirms a History prune binds the reviewed dates.
- Condensed PERFORMANCE, DATABASE, WORKFLOWS, FEATURES and INTERFACES. An
  independent review compared each with its old text for lost rules. Measurements
  that only PERFORMANCE held are in
  [EV-0066](evidence/EV-0066/README.md).
- FEATURES marks two outcomes as unrealized that it had described as built: the
  mismatch badge on a location, and the notice of a wait for another NamiSync
  process.
- A live event gap is disclosed and not repaired from History, as the product
  has always done; the unused repair rule is gone.

#### Close Segment B and plan recovery and Browse (2026-12-25 – 2026-12-26)

- Recorded the user's closure of B. Split the proposed work into C1–C11
  and D1–D8 in [M2_PLAN](docs/M2_PLAN.md), with dependencies, verification
  and a proposal for assigning work between check-ins. No row was activated.
- Refined C1–C5 around admission, maintenance, writer lifetime, reviewed
  plans and queued work. Proposed the decisions and crash cases to settle
  before implementation.
- Narrowed the planned maintenance check to yes or no. C3 reuses History's
  existing Open in Setup where available. C5 preserves unstarted work on
  exit. Dropped the separate rollback study and proposed which recovery
  writes must succeed before work can proceed.
- Settled the read-only check for restored holds and pauses. Repeated
  pauses keep one run id. After restart, a Sync paused before recording
  offers Retry to plan again.
- Refined C3 to show interrupted tasks without a live session. C4 keeps
  only Setup for uncommitted Sync tasks. Plan again starts a fresh review
  with default selections. Deferred carrying edits across restarts.
- Refined C6–C11. Recoverable Resume failures keep work paused. Related
  attempts in History are optional. Only admitted pairs survive exit as
  tasks. A pause that cannot survive exit needs a warning only.
- Revised [Segment D](docs/M2_PLAN.md#segment-d--look-before-syncing)
  to D1–D9. Planned checksum adoption in Browse for a recorded comparison
  or folder subtree. Settled the two-card Setup, shared Plan controls,
  left-hand icicle and scan behavior. Visual tuning can follow delivery.
- Planned one ledger transaction for adoption in either direction. Check
  both scan tokens and reviewed evidence without reopening files. Inventory
  marks adopted checksums as unverified and prevents chaining. History
  keeps only an action summary in its existing format.

#### Condense the M2 plan into a delivery record (2026-12-25)

- [M2_PLAN](docs/M2_PLAN.md) went from 4,286 to about 1,570 lines. A finished row
  keeps what shipped, its commits and the document that owns the behavior.
  Decisions, limits and accepted residuals that only the plan stated moved to
  their owners. The full text is at `a1a3be01`.
- Unowned, ride-along and leftover items were rechecked against the source and
  gathered. Eight were defects and are BUG-0492 to BUG-0499. BUG-0361 and
  BUG-0402 were already fixed and are closed.
- FEATURES no longer says that an interrupted run resumes. It is planned again.

#### Acknowledging a missing file unticks it (2026-12-25)

- A file acknowledged as missing leaves the Inventory selection when the view is
  rebuilt, and a new task's first scan does not tick it. Its hidden tick used to make
  every later check of the selection report it missing, so the task could not close in
  bulk.
- Restore, or a later scan that finds the file again, leaves it unticked.

#### A release says whether a sync's mismatch is cleared (2026-12-25)

- `mismatch_cleared` is now also on every `list_tasks` row and in the reply to a
  release, with the same value as the execution summary, so a page can learn of a
  change without reading the Plan again.
- The card and its rail group now reflect a covering Verify as soon as it is
  released, even when the task stays on Integrity.

#### Bulk close remembers which files a check left unanswered (2026-12-25)

- Bulk close keeps a task while any file one of its checks found mismatched, modified
  or missing, or could not judge, is unanswered. A clean check of other files no longer
  releases it; answers from separate checks add up.
- A file found different needs a clean Verify. A Baseline answers only for a file no
  check had judged.
- A file that is gone is answered once the inventory shows it acknowledged as missing,
  no longer listed, or replaced by a folder. Links and cloud placeholders that no check
  can judge are not owed, unless a Verify had found them different.
- After the ledger is replaced by a restore, its rows answer for nothing found before;
  those files need a check.
- `check_unanswered` is published in the task list and in the replies to a release,
  Acknowledge and Restore.
- The card keeps a check's finding while files remain unanswered. Close finished
  tasks leaves these tasks out of its count even after a later scan or check.
  A check canceled part way whose result names no problem stays gray and Finished.
- When Acknowledge answers the files of a check that also lost its History record, the
  card still says so, until the next check that completes and takes files.

#### Do not count Windows' own folders at a drive root as unread (2026-12-25)

- A scan of a whole drive no longer turns its card yellow, or keeps its task from
  a bulk close, only because Windows denies its own folders there: `System Volume
  Information`, `$RECYCLE.BIN`, `WindowsApps`, `WpSystem`, `Recovery`, `Config.Msi`
  and the `found.000` series a disk check leaves. The Inventory page still lists
  them as not read.
- Anything else that could not be read still counts, and so do these names
  anywhere but the root of a drive, such as `WindowsApps` under `Program Files`.
  The root of a system drive therefore still shows as incomplete.

#### Keep Retry close available after cleanup fails (2026-12-24)

- When only Close can work, the task stops offering actions such as Refresh
  inventory. A busy refusal leaves the task's controls available.

#### Clear a task's Setup warning after a successful read (2026-12-24)

- Selecting the task again clears the warning once Setup can be read.

#### Update a full task rail faster (2026-12-24)

- Cards update faster as many tasks stop together.

#### Whole focus ring on the task rail's controls (2026-12-24)

- The focus ring of Actions and the filter is no longer cut off at the rail's edge.

#### Let a later scan or check answer a lost History record (2026-12-24)

- Close finished tasks can close a task whose scan or check lost its History record,
  once a later scan or check completes and is recorded. If a check lost it, only a
  later check that covered at least one file counts. A sync that lost its record
  still stays open.

#### Close finished tasks together (2026-12-24)

- The rail's Actions menu has a new action, Close finished tasks. A dialog says how many
  can be closed before anything is. Tasks that have not started can be included, and the
  current task is kept unless its box is cleared.
- Tasks that are active, ready for review or need attention stay open, and so do a run
  canceled while checking files and a task with queued pairs. A task that finishes while
  the dialog is open is not closed. Tasks hidden by the filter are included, and the
  dialog says so.
- NamiSync checks each task again and keeps one that changed, is busy or may hold
  something you need. The rail then says how many were closed and kept; a kept task can
  still be closed on its own once it is not busy. Files and History do not change.

#### Put the rail's actions in one menu beside a short filter (2026-12-24)

- The task rail's title is gone. Its first row now holds an Actions menu with Pause all,
  Resume all and Stop all, then the filter, then New task.
- An action that cannot be used now says why, such as "Nothing can be resumed now." The
  buttons only turned gray.
- When Pause all, Resume all or Stop all answers late, its Check button shows under the
  notice.
- The filter shows its icon and the count alone: 127, or 25/127 with a filter on.
  Where zoom makes the rail narrow it has a line of its own.
- The filter menus of the rail, Plan, Integrity and History no longer close when the
  window is resized or when a list beside them scrolls, as a running task's list does.
  The keyboard focus was lost with them.

#### Say on the card what a scan left unread and what a Verify cleared (2026-12-24)

- A task whose scan completed but could not read everything now has a yellow card,
  "Inventory scan incomplete", under Needs attention. It used to be green. It stays
  so through later checks until a scan reads the whole location.
- A mismatched execution's card turns green only when a later Verify covered the
  mismatched files. A Verify of other files used to clear it too.

#### Keep an earlier run's finding on the task card (2026-12-24)

- A failed, partial, refused or mismatched execution no longer turns green after
  a later Refresh or a canceled check, nor yellow after one whose recording
  degraded. The card keeps its title and color, says "A later inventory scan
  completed.", with what that scan has to report, and stays under Needs attention.
- An execution with a degraded recording or audit or an incomplete verification,
  and a Baseline, Verify or Rebaseline that found something, no longer turn green
  after a later Refresh either.
- A later clean Verify of the mismatched files clears an execution's mismatch. A
  check's finding stands until its files are answered. Only a new run clears the
  rest. The Sync and Integrity pages still show their own run.

#### Show what a canceled run had found (2026-12-24)

- An execution, Baseline, Verify or Rebaseline canceled before it started now
  reads canceled, in gray, and counts as Finished. It used to read "did not
  start", in red. History says the same. Retry is offered as before.
- A canceled run keeps what happened in it. A check canceled after a mismatch
  needs review; one that had found a modified or missing file, and any canceled
  run whose recording or History audit was degraded, needs attention and says why.

#### Close reliably with paused tasks (2026-12-24)

- Closing NamiSync while tasks are paused or held no longer sometimes leaves one
  stuck canceling, which kept the window open and made Retry fail. Each paused
  task is canceled and recorded once (BUG-0479).

#### Keep History complete when many runs end together (2026-12-24)

- Canceling a full task list, or closing with one, on a slow disk no longer
  leaves later runs without an end in History merely because they waited behind
  NamiSync's own commits. Another program holding History is still reported
  after five seconds. A run paused during a very long queue can still lack its
  end, and says its audit is degraded. If the queue outlasts the twelve-second
  close allowance, the existing Close Incomplete prompt appears; the queue keeps
  draining and Retry finishes once it has (BUG-0480).

#### Keep a starting task when it is closed too early (2026-12-24)

- Closing a new task just as its scan or plan starts no longer cuts the task off
  from its session on the host. The Close is refused, the task starts normally
  and can be closed afterwards (BUG-0481).

- On the page, whichever answer comes first, or if the Close's never comes, the
  task now shows its progress and can be closed; before, its card could stand
  still with a Close that sent nothing (BUG-0482). A running task no longer
  reads "Error" because an earlier Close of it was refused.
- A question to replace a task that waited behind another dialog no longer opens
  over another page. The task says that nothing was started.

#### Close several finished tasks in one host command (2026-12-24)

- `close_tasks` takes the tasks the page proposes, rechecks each on the host and
  closes only those that leave nothing in doubt. It keeps running tasks, plans
  awaiting review, failed, partial or mismatched results, checks canceled while
  reading files, and scans that could not read something. A task whose
  recording or History audit was degraded is kept too, even if the run was
  canceled. The command never cancels a session, one failed close does not stop
  the others, and each slot frees only after its own detach. No page control
  uses it yet.
- A completed scan counts against a task only when something could not be read
  or represented, until a later scan reads the whole location. A junction, a
  folder link or a cloud placeholder does not count.
- A sync whose verification found a mismatch is closed once one later Verify
  has found all of those files correct; a new mismatch keeps the task again. A
  failed, partial or refused sync, or one with a lost recording, is still kept.
- The host tells the page both facts: `scan_unread` on task rows and release
  replies, and `mismatch_cleared` in the execution summary.

#### Stop all on the task rail (2026-12-24)

- Stop all, beside Pause all and Resume all, cancels every task after one
  confirmation. It pauses everything first, then says how many tasks can be
  stopped; the count follows the tasks while the dialog is open. Hidden tasks are
  included.
- Keep paused, or Escape, stops nothing: tasks and the pair batch stay paused
  until you resume them. If Pause all is late, refused or unconfirmed, the dialog says
  so and does not offer to stop.
- Copies keep the files they finished, and a task that ended first keeps its
  result. Queued pairs stay queued.

#### Pause all stops a running batch (2026-12-24)

- Pause all now also stops the pair batch at the click. The pair being created
  finishes and the rest stay Ready. Resume all continues them in order, whichever
  task is open. Both buttons also work when only a batch is running or paused.
- The batch stays paused if Pause all is refused or unconfirmed, and nothing
  resumes it by itself. Its task says so and names Resume all. No other batch can
  start until it is resumed, or its pairs are removed or closed.
- Resume all checks typed and Recent folders again. A folder from the picker or
  a preset can lapse in a pause of more than half an hour and then has to be
  chosen again. A folder checked again keeps the mount chosen for it.
- After a failed Pause all or Resume all, the notice names the button only while
  it can be used.

#### Settle many tasks that end together (2026-12-24)

- When many tasks ended at once, dozens could stop at "Task recovery paused" or
  "Task setup could not be read" and need Retry updates one by one. The page now
  finishes them a few at a time and asks again by itself if NamiSync is briefly
  busy.

#### Cancel all in the dispatcher, service and bridge (2026-12-24)

- `Dispatcher.cancel_all()` requests cancellation of every live session at one
  moment, beside Pause all and Resume all. It shares single cancel's step, so
  each session ends with the same state, disposition, events and audit record.
  No queued session starts on a volume a canceled one frees, sessions admitted
  afterwards run normally, and a session that had already ended keeps its
  outcome. `BulkControlResult` gains `canceling`, the sessions this call asked
  to cancel.
- `control_all_tasks` accepts `cancel` beside `pause` and `resume`, and every
  reply carries `canceling`. A running database restore is not a session and is
  left alone. No page control calls it yet.

#### Name Check outcome or Reload view while updates are lost (2026-12-24)

- When task updates stop, the Plan and Integrity pages also name Check outcome
  or Reload view while either can be used.

#### Name only controls a task card can reach (2026-12-24)

- A task card no longer names a button that is only on the task's page after
  its inventory could not be read. A paused card names Resume all only when it
  can release that task.

#### Filter the task list (2026-12-24)

- The task list can be filtered to tasks that need attention, are ready for
  review, active, finished or not started. The current task always shows, and
  a new task returns the list to All.

#### Name the action that works after a refused or partial replacement (2026-12-24)

- A replaced task that could not be closed says so and names Close. Before,
  it offered a Reload view that never worked.
- With all 128 task slots in use, New task and Plan again say to close two
  finished tasks. Replacing a task still needs one closed.
- When Retry cannot find a task's folder, the page names Edit setup without
  also repeating the refused run's advice to select Retry.

#### Say how to change the setup of a waiting or paused execution (2026-12-24)

- A queued, held or paused execution says to select Cancel execution first
  to change its setup, while that control can be used. Retry and Edit setup
  then replace the task as before.
- An execution that ended before it started, so ran no items, names Retry and
  Edit setup. It still points to Details when an error is recorded there.

#### Check again after an interrupted check or Refresh (2026-12-23)

- A Baseline, Verify or Rebaseline that ended before its scan was recorded
  can be started again at once on an Integrity task. Before, the page
  offered only a Reload view that never worked.
- A failed Refresh keeps the earlier rows and names Refresh inventory, as a
  canceled one does.
- After an automatic Verify that was canceled or ended incomplete, the
  Integrity page names Verify copied.

#### Return to the task from its previous run (2026-12-23)

- A run opened with a task's Previous run offers Back to task. Opened any
  other way, or once that task has closed, it offers Back to runs as before.

#### Open the previous run from the task that replaced it (2026-12-23)

- A task started by Retry or an edited Setup shows Previous run on its page
  when the attempt it replaced ran. If that attempt never ran, the link opens
  the last earlier one that did. History says so if it no longer holds the run.

#### Retry a task, or start its edited Setup, in place (2026-12-23)

- Retry and starting an Edit setup draft replace a finished task: the new
  one takes its place and name in the task list, with its folders found
  again. Plan again still opens a separate task.
- Retry shows when a Sync task's planning or execution was canceled,
  failed, refused, partial or never ran, and when an Integrity task's
  first scan recorded nothing.
- Starting again asks first when it would discard a changed selection
  that was not executed. A task whose run may be missing from History in
  part stays beside the new one, which says why.
- Advice that said to create a new task or plan again now names Retry or
  Edit setup, wherever the task offers them.
- Replacing a task drops the pairs still queued on it, which no page
  could show and which still counted toward the limit of 48.

#### Keep the last task slot for replacing a task (2026-12-23)

- New tasks and Plan again stop at 127 open tasks; the last of the 128
  slots is kept for replacing a task, and the refusal says so.
- The host can replace a finished task in place, through `replace_task`,
  which Retry and a started Edit setup draft use.
- A Cancel or control sent for a task that has closed answers "This task
  has already finished."

#### Open a task's Setup as a draft (2026-12-23)

- A task whose work has ended offers Edit setup: its folders and options
  open as a draft, with the folders found again by volume, so a changed
  drive letter is followed and another volume at the old letter is not.
  The draft cannot be started yet; Back to task discards it.
- A task keeps its folders from its first start, also when a scan or
  planning was canceled before any plan.

#### Cancel a folder check, a scan or planning (2026-12-23)

- A task offers Cancel during its folder check, its scans and planning
  without closing it. Planning now stops within about two seconds, saves
  and shows no plan, and frees its volumes; a plan already saved stands.
- Cancel is offered once the task's session is known, and the page says
  a cancel was requested only after sending one.
- A canceled or failed run's time line reads Canceled or Failed, not
  Completed, and closing a finished task no longer says it is canceling.

#### Add a note to a History run (2026-12-23)

- A run's detail in History takes one short note: add, edit or remove it
  there; `namisync history RUN` prints it. History moves to v11.
- A save is refused, with the draft kept, when the stored note changed
  since editing began or History no longer holds the run. Holding Enter
  cannot save twice.

#### Refuse folders chosen before another program restored the ledger (2026-12-23)

- An Inventory or integrity start, Refresh and Verify keep the ledger
  their folder was chosen in through the final lookup and the recording
  claim. After a restore by another program they refuse and scan nothing,
  where a reused id could reach another folder (BUG-0460).
- A run refused this way is recorded in History against the earlier
  ledger, and its task can still be closed. Recent pairs are read again.
- An Inventory view scanned before the restore keeps its rows on screen
  and refuses to read more or to acknowledge or restore missing items,
  which could change another file's record (BUG-0461). Earlier integrity
  results never appear on the restored ledger's rows.
- `namisync verify --run` refuses instead of verifying whichever folder
  holds the run's location id after a restore (BUG-0466), and
  `namisync missing acknowledge` and `restore` stop instead of changing
  another folder's rows (BUG-0464).

#### Plan the remaining Segment B work (2026-12-23)

- Split B9 and B10 into four parts each. The Retry design reserves the
  last task slot and keeps the old task when its audit degraded. Pruning
  alone allows replacement. Stop all paces terminal releases.
- B11 puts notes in History. Preset Update and continuous History
  scrolling are deferred beyond Segment B.

#### Keep high-contrast table rows readable (2026-12-22)

- B14 keeps text, checkboxes and preset indicators visible in forced colors.
  A stripe marks highlighted rows, a solid outline marks the active row and
  a dashed outline marks hover.

#### Prune History and reset a database (2026-12-22 – 2026-12-23)

- [B3c](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) removes old
  file details from History, from the Database page or `namisync
  prune-history`. Every detail is kept for 30 days, then only changes and
  problems for 365 days, then none. Both periods can be changed.
- One confirmation shows how many details go and from how many runs. Every
  run keeps its outcome and counts, and no file is touched. No backup is made
  first, and the confirmation says so.
- **Prune automatically**, off by default, does the same in the window
  after startup and after tasks, without asking again. Shortening a period
  or restoring History turns it off. These prunes are not listed in
  History. The Database page shows the last one.
- `verify --run` still works after the first stage. After the second it
  refuses and names the date.
- `namisync reset ledger` or `reset history` archives that database and
  starts an empty one. The archive is never rotated away and can be restored
  from the command line or the Database page. A database beyond use is set
  aside whole.
- An interrupted restore or reset that leaves a database in parts is now
  named by `namisync check`, with commands that copy the parts back
  ([BUG-0443](docs/BUGS.md#bug-0443)).
- A missing database with files kept beside it is no longer shown as empty
  or as an access problem. `check` names a database that an interrupted
  restore or reset set aside whole. Schema text that cannot be read is
  reported as damage at startup, in sync and in History
  ([BUG-0454](docs/BUGS.md#bug-0454), [BUG-0455](docs/BUGS.md#bug-0455),
  [BUG-0456](docs/BUGS.md#bug-0456)).
- History moves to version 10 and `settings.json` to version 4 at the first
  start. Older versions of NamiSync refuse both without changing them.
- Restoring History while a pruned run is being read can no longer narrow
  `verify --run` or repeat and skip items on the History page. Both now ask
  for a fresh read ([BUG-0459](docs/BUGS.md#bug-0459)).

#### Check, back up and restore from the desktop (2026-12-20)

- [B3b](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) adds both
  databases to the Data page: check them, back them up, and restore either
  from a listed backup. One confirmation says what is lost and what has to be
  closed first, and the database being replaced is kept as a backup.
- A ledger restore is refused while a plan, sync, Inventory view or integrity
  result is open, and names them. A database that does not pass its check is
  not restored from the window, which shows the command to run instead.
- Each restore is listed in History. A plan made before one is refused with
  the reason.
- Closing the window waits for a check, backup or restore to finish.
- A folder chosen from Recents before a ledger restore is refused after it,
  since the restored ledger can give its number to another folder.
- `namisync backup` no longer calls a folder it could not list an older
  backup to remove.

#### Safe directions after a database problem (2026-12-20)

- When NamiSync cannot use a database at startup, its dialog shows one
  command: `check`, naming the databases that window uses, written so that it
  runs as pasted. It used to name commands without databases, so a window
  opened with `--data-dir` could lead the user to replace the default ledger
  ([BUG-0440](docs/BUGS.md#bug-0440)).
- Forget, purge and restore say to wait when another program is writing to
  History, instead of suggesting a repair.
- The Data and History pages no longer promise that a restart explains
  damage that startup does not look for.

#### Data page, purge and forget (2026-12-19 – 2026-12-20)

- [B3a](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) adds the
  desktop Data page, behind "History and Data" on the rail. It lists the
  ledger's locations with each one's counts, and the temporary files and
  update backups beside the databases. `namisync locations` lists the same
  locations with their ids.
- Purge removes a location's acknowledged missing rows from the ledger;
  forget removes everything the ledger holds about a location, its sync
  pairings included. Both work from the page and from `namisync purge` and
  `namisync forget`, and touch no user file.
- One confirmation authorizes exactly the reviewed records. If any of them
  changed, or the ledger was restored or replaced, nothing is deleted. Each
  delete is one transaction, and refuses while any run uses the ledger.
- Both are recorded in History as their own runs with the path at the time.
  When History cannot record, the confirmation says so and the action still
  goes ahead; `forget` and `purge` no longer need a usable History
  ([BUG-0436](docs/BUGS.md#bug-0436)).
- A purge's review says that a later sync may copy a renamed file instead of
  moving it, since the records it removes are what recognize renames.
- An unfinished purge or forget is described from its own record and
  History's other runs, and as unknown when nothing can settle it, on the
  page and the command line alike ([BUG-0437](docs/BUGS.md#bug-0437),
  [BUG-0438](docs/BUGS.md#bug-0438)).
- A forget of 150,000 rows took about 4.4 to 5.5 seconds on NVMe, with or
  without a warm file cache.

#### Staged migration and ledger indexes (2026-12-19)

- [B21](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) moves the
  ledger to schema v6 through an in-place step that adds the two
  correspondence indexes forget and purge need at the 150,000-row ceiling.
  Ledger v5 and History v9 are frozen; every later change is a step that
  runs inside its caller's transaction and keeps the ledger's identity,
  lineage, ids and rows.
- An update keeps one permanent backup of each database that migrates, of
  its original version only; from v5 on it is a restorable maintenance
  backup. A backup copied into place over the live ledger is refused before
  anything is written.
- `namisync restore ledger` accepts a v5 backup and updates it inside its
  private copy; 0.1.0, unstamped, newer and damaged files are refused with
  wording that fits.
- The desktop opens its window before any database work and shows what it is
  doing while the databases are checked or updated. A close during an update
  says when NamiSync closes; a second launch waits, takes over or says
  another NamiSync is starting or closing, and never brings back a closing
  window. A ready start no longer checks the databases twice.
- A damaged older database is refused as damaged with the restore direction,
  not as an access problem. `namisync check` lists leftover temporaries from
  interrupted operations, to delete, and the update backups kept beside each
  database.

#### History page (2026-12-18 – 2026-12-19)

- History and Open in Setup identify creation time when a run has no
  recorded start ([BUG-0435](docs/BUGS.md#bug-0435)).
- [B6](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) adds the
  desktop History page, entered from the rail's bottom above Settings. It
  lists runs 25 to a page with Older and Newer, filters by activity and by
  Since and Until local days, and opens a run's summary and items 32 to a
  page under the first page's watermark (SH-G-9). Both tables scroll inside
  the page, which holds one run page and one item page. Nothing polls or
  retries by itself; Refresh reads again.
- Ended runs are worded by the task status's own statement, without a
  sentence repeating the title. A run History holds only part of is never
  shown whole; an unfinished run is never called interrupted.
- Non-sync runs show where their location was last mounted, from the run's
  own ledger only, or where a run started from a folder path recorded it;
  otherwise "Location unavailable". Display grants no authority.
- Open in Setup, for sync runs, creates a new task with the recorded folders
  typed in under ordinary admission and settings at the current defaults,
  and says so. It does not overwrite a Setup the user already changed.
- History's run reader gains an exclusive upper time bound on its existing
  index; the CLI keeps `--since` only. Three bridge commands serve runs,
  summaries and item pages, with busy, damaged, needs-repair and unavailable
  reasons kept apart; a locked History is no longer called in need of repair.
- An installed journey covers Open in Setup and measures the page's layout
  at the minimum window. B6 reused S20's installed journey helpers unchanged
  and S19's rail observation; S19's shell DOM and page snapshots did not fit
  the page.

#### Plan B21 and B3a (2026-12-18 – 2026-12-19)

- [B21](docs/M2_PLAN.md#segment-b--see-and-act-on-what-happened) now precedes
  B3a: staged migration with ledger v5 and History v9 frozen, a v5→v6 step
  adding the two correspondence indexes forget and purge need, one backup of
  each database that migrates, and restore migrating an older maintenance
  backup inside its private image.
- B3a's purge and forget are authorized by the reviewed population, not a
  count; forget is one atomic ledger transaction, measured at about 2 s for
  150,000 rows; both are recorded in History, advisory rather than a hard
  stop, warned in the existing confirmation.

#### Task rail and ended-run status fixes (2026-12-18)

- The task rail's progress bar draws again. It is a span inside the rail's
  button, and the shared bar rule never made it a block, so it had drawn
  nothing since it was added in M1.
- The rail's progress line is shorter: "3 of 10 · 1min 5s · 1.50 KiB/s",
  with time remaining as 20s, 1min 10s or 2h 30m.
- Ended runs state "Completed yyyy-MM-DD HH:mm · 1m 5s elapsed" again on
  Plan's settled Execute and linked Verify views. Integrity status facts now
  state it too, for any ended session that started.
- The Integrity pane titles a sync execution's linked verification by its
  outcome, such as "Verification completed", instead of "Current ledger".
- The rail's bar and the Plan and Integrity status bars share one painter. A
  paused run's bar turns paused and a canceled one canceled everywhere; only
  a canceled Plan bar did before. Progress glides linearly over the time
  between updates (50–400 ms) instead of darting and stalling.

#### Integrity run status (2026-12-18)

- The integrity card and task rail show rate and time remaining while a
  baseline, verify or rebaseline runs, from the same owner as Sync's review
  (M2-B7).
- An ended run says when its item recording or History recording degraded,
  whatever its result. A run degraded only there is titled by what happened,
  not "incomplete", and Details show the recording axes.
- While a run is going, the integrity card, rail and Plan warn as soon as its
  History recording degrades, within about a second even when the run is
  quiet. Task snapshot wire version 7. The warning is advisory; the run's
  final result decides.
- An ended run's results come from one retained record that lasts until the
  next integrity run on the task or task close. A result the run could not
  record stays on its row, marked "Not recorded", through a later Refresh.
  Details and the card name the last run and when it ended. Plan's finished
  execution and a scan now state degraded History recording too.

#### Queue contract (2026-12-18)

- Recorded the queue contract the user accepted for M2-B8. Only the desktop
  owns a durable queue, and CLI runs stay outside it. One commitment allows at
  most one execution run. User holds end only when the user releases them, and
  nothing runs at launch. A wait for another NamiSync process is shown on both
  sides. Documentation only: the lock, the stored queue and the waiting message
  come with M2-C1, C2 and C4.

#### Presets file and commands (2026-12-15)

- Applying presets no longer pushes other tasks' checked folders out of the
  desktop's folder-choice table (M2-B19): an equal live choice is reused and
  the table holds 128. A Create whose folder choice expired or was evicted
  unchecks that folder and says to choose it again, instead of "Review the
  setup and try again".
- Setup gains a Presets card between Setup and Recent pairs (M2-B13b). It
  lists the selected task type's presets with their folders and availability;
  only a preset whose folders are all online can be applied, and applying
  replaces Setup's folders and, for Sync, every option at once, or changes
  nothing and says why. Save as preset names the current folders and options.
  Edit presets switches the card's table to Rename and Delete for each preset,
  in place; Settings has no Presets card. A damaged presets file shows its
  recovery in the card while Recent pairs and Create keep working. Each sync
  preset shows its options as one line under its folders, from flags and a
  filter count the listing carries, never filter text. Every preset action runs
  through one runner that keeps its status line to the task and Setup it
  started in and words each outcome from one table.
- `presets.json` beside `settings.json` keeps up to 32 named sync and
  inventory setups (M2-B13a). Folders are stored by volume identity (serial
  and file system) and relative path, never by drive letter, and applying a
  preset finds and admits them afresh exactly as the folder picker does, so a
  later same-serial clone makes the choice ambiguous. Every save keeps one
  `.bak` generation and a copy of any older version it rewrites; a damaged
  file, hostile JSON included, refuses saves until it is explicitly set
  aside, and a newer version is left untouched. The desktop bridge gains
  `read_presets`, `probe_presets`, `apply_preset`, `save_preset`,
  `rename_preset`, `delete_preset` and `recover_presets`; no CLI yet.

#### Settings file replace under readers (2026-12-15)

- Saving the Setup defaults no longer fails with "Access is denied" while
  another NamiSync process reads `settings.json`, and a read no longer fails
  while a save replaces it (M2-B18, [BUG-0377](docs/BUGS.md#bug-0377)). Reads
  share the file with delete; a save renames with POSIX semantics and falls
  back to the earlier replacement wherever that fails. The settings path is
  found from its folder, never by asking the file, so a store built during a
  save neither reads the defaults nor locks under another name, and `\\?\` and
  trailing-dot spellings share one lock. A reader outside NamiSync that does
  not share delete still fails a save with the same message; nothing is lost.

#### Selected inventory path spelling (2026-12-15)

- A selected inventory (`inventory --path`) now records each path as the
  volume stores it, so `SUB\F.TXT` typed for `Sub\F.txt` no longer changes
  the row's spelling.

#### Ledger commands (2026-12-15)

- New commands (M2-B12e), each with `--json`: `settings show` and `settings
  set KEY VALUE` for the Setup defaults, saved through the desktop's
  validation and owner, writing nothing when the value is already in effect;
  `recent` for the locations recent syncs used; `inventory --location-id ID
  --no-refresh` and `missing list` to read a location's rows from the ledger
  without rescanning, one page of up to 10,000 rows continued with `--after`;
  `missing acknowledge` and `missing restore` to hide or show missing rows by
  path or folder (`--all` for the location), visibility only, read and
  changed by path-key range in pages so a location of any size works; and
  `history --kind --since` with an `--after` cursor. Read-only commands leave
  the ledger, History and `settings.json` unchanged.
- A `--location-id` above the ledger's id bound is a usage error, no longer
  an unreadable ledger, and an interrupted `missing acknowledge` or `restore`
  says to list the rows rather than read History (M2-B12 checkpoint review).
- Repeating `missing acknowledge` or `restore`, or the desktop's Acknowledge
  or Restore, over rows already in that state no longer adds a ledger record
  per row; the ledger stays as it was ([BUG-0376](docs/BUGS.md#bug-0376)).
- `settings set` refuses one of its own options written after `--`, an
  abbreviation such as `--data` included, and prints the refused text
  escaped; `settings show` says a file it cannot read could not be read.
- Saved filters that with `--exclude` exceed the filter limits end `sync`
  with their own guidance (`input`, `merged-filters`) instead of the
  roots-and-databases one; the listing and History cursors and this refusal
  join the CLI error table.
- `HistoryRepository.list_summary_page` is the filtered, resumable History
  summary reader the History page's filters (M2-B6) will reuse; the ledger
  gains a page reader and missing-row range readers. Neither adds a schema
  change.

#### CLI error owner (2026-12-15)

- Typed errors from below the command line end every command through one
  table, `namisync/interfaces/cli_errors.py` (M2-B17), in text mode and with
  `--json` alike. A database pair refused at a command's start exits `3`
  `database-pair-refused` with `namisync check` as the next step, not `4`
  "could not start"; databases in use exit `3` `admission-refused`; the
  150,000-row limit exits `3` `admission-refused` with `reason_detail`
  `population-limit`; an invalid `settings.json` exits `2` `configuration`
  with how to correct or move it aside, no longer blaming the roots. A command
  says nothing was changed only when its step wrote nothing and the error
  allows it; after a backup or restore wrote, or a session settled, it ends
  `4` `could-not-finish` with the error's detail instead of a refusal, and a
  closed stdout after a backup or restore wrote no longer says nothing was
  changed.
- A failure while waiting for a plan or execution is no longer reported as
  never started: it ends `4` `did-not-settle`; an execution whose details
  cannot be read ends `could-not-finish` with the run's headline and result.
  A typed error after a command's session, such as the population limit when
  listing an inventory, prints its message with the session's result instead
  of a traceback, and a lost dispatcher session is no longer reported as an
  unknown location.
- A drift guard keeps the table equal to the public error classes and every
  broad CLI handler asking it first.

#### Test child-process data root (2026-12-15)

- The suite points `LOCALAPPDATA` at an empty session folder that every test
  child process inherits, so no child derives the live or development data
  root; the M2-A1 audit hook guards only the pytest process. A real-process
  test had written the development profile's `settings.json`. The headed
  leak test reads the real roots from the known folder and also watches the
  session's.

#### Table travel origin (2026-12-15)

- When a Plan execution ends, and after Reload view or a recovered view, the
  Plan list no longer jumps to the top and forgets its active row: it stays
  where it was, and Down moves on from the active row instead of from the
  first row; Plan Again still opens at the top (M2-B15).
- After a highlight reply that timed out lands late, Down, End and Home in
  Inventory no longer do nothing: a plain arrow, Home, End or click refused
  because the highlight moved on is sent again from the current highlight and
  moves, while Shift and Ctrl gestures still ask for a retry; a highlight move
  that cannot finish now offers Reload view instead of stopping silently
  (M2-B15).
- Space on a review list row with no checkbox to toggle (disabled or absent)
  now does nothing, instead of scrolling to the row and highlighting it
  (M2-B15).
- Autoscroll now turns off when a PageDown or wheel scroll leaves the followed
  row after its first step kept it in view, and no longer snaps back mid-scroll
  (if still on, it catches up once the scroll ends); Space on a checkbox or a
  PageDown that scrolls nothing no longer turns it off at the next page scroll
  (M2-B15).
- Up, Down, Home and End on a review list now move from the active row, or with
  none from the first fully visible row, so the first Down on a fresh scrolled
  list no longer jumps to the top; held arrows, and an arrow after a refused or
  interrupted move, no longer start from a row the list never showed.
  ArrowRight to a child and ArrowLeft to a parent now move with the
  highlight's reply too. After a sort, search, filter, collapse or move reveal
  in Plan, the active row stays on its item, as in Inventory, so Space, Enter
  and the arrows no longer act from another row; a reopened Plan keeps its
  active row rather than moving it to the highlight (M2-B15).
- A review list's active row no longer moves when the list scrolls, resizes or
  follows: it stays on its item until the user clicks, focuses a row control,
  uses the keyboard or changes the view, so Space, Enter and Inventory's
  Refresh selected no longer act on a row a scroll passed to; a row scrolled
  out of view is revealed first. Focusing the list no longer scrolls it back
  to the active row (M2-B15).
- Shift+arrow, Shift-click or Ctrl-click pressed right after an arrow that
  followed a click, or right after Escape, no longer loses the input with
  "Highlight changed while navigation finished"; it acts as it would after a
  painted step. The review lists' unused relative highlight moves are gone
  from the browser, pinned by a static check; the bridge and Python keep them
  (M2-B15).

#### Table keyboard and focus (2026-12-14 – 2026-12-15)

- Autoscroll no longer turns off by itself when the page scrolls after an
  arrow that stayed in view or a row click on the focused list; a key now
  counts as the user's scroll only when the browser may scroll for it (M2-B5).
- A fresh review list no longer marks its first row active, painted as
  selected and highlighted in high contrast, before any input; focusing the
  list marks its first fully visible row (M2-B5).
- A click on another row's checkbox or move pill now makes that row the active
  one, so Tab from the control stays within the list (M2-B5).
- Space on a review list now toggles the active row's checkbox, as a click on
  it does, so a highlighted row selects the highlighted set; Shift+Space still
  scrolls the list (M2-B5).
- A Plan row menu now stays open across an execution tick while its row, selection,
  expansion and kind are unchanged, and a menu closed by a change that leaves
  focus in it returns focus to the list (M2-B5).
- Refreshing availability no longer drops focus from a Recent pair's Select button;
  a pair being checked keeps it focusable but inert, and a pair found unavailable
  still disables it (M2-B5).
- Review row stripes no longer swap when the visible window starts at an odd
  offset; they follow each row's position in the list (M2-B5).
- A reorder of a keyed table, such as Recent pairs, no longer drops focus inside
  a row that moved: a kept row moves with moveBefore where the browser has it
  (M2-B5).
- Shift+arrow after a click, or an arrow after a Shift- or Ctrl-click, pressed
  before the click's highlight arrives no longer shows "Highlight changed while
  navigation finished"; it moves on from the clicked row. A click, Home/End or
  Escape follows the server's highlight from any such earlier gesture; an arrow
  follows only one that accepted a click or table step to a named row (M2-B5).
- An arrow after a click's highlight arrives, or after focusing a row control,
  no longer rebuilds every Inventory row; the step repaints in place as other
  arrows do (M2-B5).
- A row or baseline menu on Plan and Inventory now stays open while a scroll
  that is not the user's, such as Follow's during a run, moves the list; it
  moves with its row and keeps focus. A mouse wheel over the list closes it and
  returns focus to the list, as does the menu's row leaving the page (M2-B5).
- At fractional display scales, End on a long review list no longer makes the
  row above the highlighted last row active, so Space, Enter and Shift+F10 act
  on the last row; a scroll that is not the user's now moves the active row
  only when it leaves view entirely (M2-B5).

#### Selection and per-run options (2026-12-14)

- `namisync sync` selects operations for one run (M2-B12d): `--select-op` and
  `--exclude-op` by id (each review line now ends with its `id=`), one id file
  for each, `--select-kind`/`--exclude-kind` and
  `--select-path`/`--exclude-path` for a folder's operations. Selecting starts
  from nothing and brings what each operation depends on; excluding defers
  what depends on it, the desktop's own deselect and reselect, resolved by the
  workflow. The review, digest, token, `--json` review and operations file
  show the selection, and `--commit` must reproduce it, else exit `3` naming
  the counts. An id the plan does not have exits `2`; one it already blocks or
  defers is refused with its reason, exit `3`, never dropped. An id file
  shares the 65,536-byte argument bound, and a second one is a usage error.
  When a changed plan keeps `--commit` from applying the selection, the
  `--json` `commit.current` selection fields are `null`.
- Per-run Setup options: `--exclude PATTERN` adds to the saved filters, and
  `--[no-]trash-on-update`, `--[no-]preserve-created`, `--[no-]preserve-acl`
  and `--[no-]propagate-casing` replace saved values, for that plan only,
  merged by the workflow as Setup would; `settings.json` is never written.
- A selection that leaves nothing to run exits `3` with "Nothing is
  selected", and a commit refused for a changed plan now also names plan
  options given differently as a cause.

#### Machine output (2026-12-14)

- Every command accepts `--json` (M2-B12c): standard output carries one
  versioned `namisync.result` object whose `exit_code` is the process's, with
  the reason, the typed result axes, the command's data and its human text as
  messages; standard error carries the session's core events as JSON lines.
  Both streams are ASCII-escaped, so hostile filenames stay exact and no raw
  control reaches the terminal. Usage errors are results too when `--json` is
  spelled out.
- `sync --json` never reads standard input, so it needs `--plan-only` or
  `--commit`. Its review leads with counts and bytes per kind, the selection's
  destructive breakdown, exclusions and options, lists destructive operations
  up to 1,000, and `--operations-file PATH` writes every operation as a JSON
  line to a file. The path is refused with exit `2`, nothing written, when it
  is a database main, claim or SQLite sidecar, `settings.json`, at or under
  either root, a device name or stream, a folder, or in a missing folder,
  decided by file identity through the M2-B16 owner, so no `\\?\`,
  admin-share, 8.3 or case spelling of one of those files or places is
  written.
- Whatever ends a `--json` command, standard output carries one result: an
  unhandled error is `unexpected-error` and a Ctrl+C outside the session wait
  is `interrupted`, both exit `4`, never the cooperative-cancellation `5`,
  with what is not known about the session said in its messages.

#### Path identity owner (2026-12-14)

- One core owner, `core/place_identity.py`, decides whether two paths name the
  same file or place, and whether a path is at or under a root, from volume and
  file identity read from the real path (M2-B16). Database placement and the
  ledger/History pair check now use it, so a ledger, History or settings file
  spelled inside a sync root through an admin share such as `\\localhost\C$`
  is refused before anything is created, and one file given as both databases
  through `\\?\`, an admin share or a hard link is refused at once as a
  configuration error instead of at commit as "in use"
  ([BUG-0366](docs/BUGS.md#bug-0366)). The settings check uses it too, so a
  database spelled as `settings.json` (or settings spelled as a database or
  one of its claim and sidecar files) is a configuration error, where History
  given as `\\localhost\C$\...\settings.json` was written in its place. A
  database under an exFAT volume root given as a managed root is caught too,
  though that root reports no file index. Every spelling refused before is
  still refused, except where the old spelling comparison equated names NTFS
  keeps distinct, such as `k.db` and
  `K.db` with U+212A KELVIN SIGN, now admitted as the two files they are. A
  drift guard names the modules where a direct spelling comparison is banned,
  with a counted allowlist of the sites left for later.

#### Run-scoped verify (2026-12-14)

- `namisync verify --run RUN` verifies exactly the files one sync run copied,
  as `verify --location-id ID --path ...` would for the location the ledger
  recorded the run writing, never wherever History's target path points now
  (M2-B12b). When they cannot be defined it exits `3` with nothing started and
  names the reason and the wider command: an unknown, unfinished or non-sync
  run, a run against an earlier ledger or whose location it did not record,
  more copies than one verify selects (never truncated), or a degraded audit,
  for which it says how many copies History holds of the run's total. A run
  that copied nothing exits `0`. The run-scope resolver is the workflow's, for
  M2-B6's run detail too.

#### Commit tokens (2026-12-14)

- `namisync sync --plan-only` prints the review and one commit token without
  prompting; `sync --commit TOKEN` plans again and executes only when the
  ledger instance, plan fingerprint and selection digest match, else exits
  `3` naming the difference, with nothing started or written (M2-B12a). The
  workflow issues and compares the token; core owns its codec.
- A plan with nothing to run no longer prompts and then fails with exit `4`:
  one with no operations exits `0` with "Nothing to do", one fully blocked
  exits `3` with "Nothing can run".

#### Title selector and page navigation (2026-12-14)

- Page and task moves now have one owner (M2-B4), so a reply for a page the
  user just left is no longer applied after a task-list fallback or a create.
- The task function selector (Sync, Integrity) moved from each review page into
  the title strip after the title, shown while a task review page is. Arrows
  now reach an unavailable option, which shows its reason in a tooltip on
  focus or hover, and Escape hides it (M2-B4).
- A Plan review left for Settings or another task now reopens where it was
  left, like an Integrity review, with its highlight unchanged; if that row is
  gone it reveals the highlight, else the top. Leaving a hidden review page no
  longer resets its position (M2-B4).
- A development instance shows a non-interactive badge after the page title,
  the `apps` icon named "Development"; production shows nothing (M2-B4). The
  development shell that `gui.ps1` starts now shows it too (user hand check).
- The title no longer jumps when the title strip's selector or status line
  appears; the strip centers its items (user review, M2-B4). A long status no
  longer wraps the strip at the minimum width; it wraps inside its own box.

#### Window framing (2026-12-13 – 2026-12-14)

- While the window presents Mica, the page now extends into the native caption
  area (M2-B1): the shell header is the drag strip, and Windows still draws the
  caption buttons, Snap Layouts, edge resizing and the system menu. The
  extended caption draws no icon or window title; the taskbar and Alt+Tab keep
  both.
- Windows draws no caption buttons over the opaque fallback, so high
  contrast, missing Mica support and failed transparency keep the stock
  caption, switching live as appearance's material changes. The window first
  shows with the stock caption and extends when Mica lands. A frame that
  cannot be installed leaves the stock caption and never stops startup.
- Maximize and minimize no longer grow the restored window under the extended
  frame, which WinForms would otherwise do on every cycle.
- Checked by the user on the development app and by a black-box checkpoint
  review (EV-0056), which filed two pre-existing single-instance activation
  defects (BUG-0361, BUG-0362). M2-B1 is complete.

#### Overlay scrollbar spike (2026-12-13)

- Costed native Fluent overlay scrollbars on the pinned pywebview and WebView2
  runtime (M2-B2, EV-0055). WebView2's scrollbar-style option needs
  pywebview's startup replaced, while the same browser switch works unpatched
  through a process-wide environment variable that the runtime merges with
  pywebview's own arguments. With overlay on, unstyled scrollers reserve no
  width, but NamiSync's styled 10 px scrollbars stay until the M1
  approximation and its tests are rewritten. Not adopted; M2-B2 is complete.

### M2 Segment A

Safe-to-change-the-databases work: guards and foundations that land before the
first schema change. M2_PLAN owns checkpoint scope and gates. Segment A closed
on 2026-12-06 with M2-A13; its condensed row record is in M2_PLAN. Its fixes
from 2026-12-01 to 2026-12-06 were filed in BUGS on 2026-12-13 as BUG-0336 to
BUG-0360.

#### Desktop review flows (2026-12-05 – 2026-12-06)

- Plan and Inventory reviews now behave alike when their reads fail or are
  interrupted (M2-A13c). A failed load beside a review still shown shows only
  "View response unavailable. Select Reload view to retry."; with no review,
  the surface's own unavailable message. A failed view change reloads once by
  itself and shows that message only if the reload fails too.
- A failed load is retried when the user returns to the task or selects
  Reload view, never by a background task-list refresh; a new session reads
  fresh. Plan hides its reload message and disables Reload view during its
  own retry. A first Plan read does not start while Settings is open; leaving
  Settings reads it.
- A Reload view, refresh or user request made during a load, a pending Close
  or a pending selection change is remembered and served once when it ends,
  instead of being lost. Plan replies landing under a pending Close are
  dropped, as Inventory's were.
- A search typed during a load or a pending view change is kept and sent when
  the review is shown again, the newest one winning; typing during a pending
  view change turns Follow off on both surfaces. Accepted limit: a sent search
  the host never applied is not sent again after Reload view.
- Reload view no longer strands a Plan review in a pending selection, view
  change, move-destination reveal or Plan again (each left every later
  gesture doing nothing). An Inventory review stays held while a Close
  outcome is unresolved, so no view change or integrity start is sent.
- Rail wording: an unselected task whose first Inventory read failed reads
  "Inventory unavailable. Select the task to retry." when selecting it reads
  again; "Plan view unavailable. Select the task, then Reload view." is gone.
  "Execution status refresh delayed. Select the task to retry." now retries
  when the task is selected. An Inventory overlay refresh interrupted by
  navigation runs again on return.
- Internal: one flow per Plan/Inventory pair for detail reads, window reads
  and view changes, one review read owner (`requestReviewRead`) and one
  review action renewer (`renewReviewAction`), each pinned by a static check.
  A paired flow matrix test pins every flow, boundary and outcome per surface
  against an allowlist of intended differences.

#### Desktop task record (2026-12-04)

- A task re-listed mid-execution (M2-A13b), for example after the desktop page
  reloads, now shows execution, not planning, before its Plan review is read:
  its card says "Execution in progress" and the selection stays locked.
  Integrity stays unavailable ("This plan is still running") until the run is
  released, and Verify copied waits for the Plan read to report the run's
  copies. Where a Plan stands toward its execution (none, an unsettled
  Execute admission, or an execution that exists) is now one derived phase,
  instead of a stored flag.
- Proof that an Execute's run exists settles an Execute whose reply was lost
  or uncertain as accepted. The proof is the task list showing the execution,
  a Plan read naming it, its progress, or its linked verification. A task
  that moves to another session, such as its linked Verify, reads its Plan
  again to look for that proof. Accepted consequence: after the proof, Check
  outcome and the in-flight Close fence go away, and "Original outcome cannot
  be confirmed" clears. If the task is still listed on its Plan session, the
  page reads the task list to move it; Close and Plan again wait for that
  move instead of targeting the Plan session, which the host refuses.
  Before, the page could keep saying "Select Check outcome" with no Check,
  show "Plan ready" for a run in progress, or route to an Integrity pane its
  own selector called unavailable.
- Once a Plan's execution exists, its card words that execution ("Execution in
  progress" while its state is unknown), never the finished Plan session's
  "Completed".
- A task re-listed after its execution finished counts as executed before its
  Plan is read, so a released run offers Integrity at once.
- When the task moves to Verify before any execution snapshot arrived, the
  Plan pane shows "Execution", then "Verification completed".
- The "All 128 task slots are in use" notice is one page fact: each place shows
  the notice only while the rail is full. A freed slot makes an older refusal
  stale. Visible texts and edges are unchanged.
- Internal: every desktop read and reply decides staleness by identity tokens
  instead of client revision counters: the task list, Setup, detail, view,
  pane, review action, window, highlight, Follow, load, invalidation, demand
  and table read guards. The Plan and execution detail reads use their detail
  object. Each token kind has a probe that fails when it never renews, and a
  static ratchet lists every remaining client counter increment with its
  reason. Behaviour is unchanged.

#### Desktop task ownership (2026-12-03 – 2026-12-04)

- Each desktop task fact now has one owner (M2-A13a): one lifecycle start
  claim, one service start, one registry start, one close that drops the
  task, and one place that frees its slot.
- The unused task plan start path is gone; tests and tools start tasks through
  Setup and Plan again, and the SH-G-8 v1 custody record is closed as
  [EV-0054](evidence/EV-0054/README.md).
- A failed Setup or Plan-again start now drops its candidate task, and a failed
  Setup start discards its queued events, so a retry on that task is no longer
  refused as an observation conflict.
- A start that reuses a command id still held by a failed start, while that
  start's cleanup waits, is refused as `command_conflict`. Before, Plan again
  could create a second task under the same id. Command-id checks now come
  before eligibility on every start, so in that window an inventory Refresh or
  integrity start on an ineligible task gets `command_conflict` instead of
  `task_unavailable`.
- Accepted residual: a retry of the same command that attaches after the first
  attempt's claim was released, but before its response completes, gets
  `internal_error`, as existing-shell and execution starts already did.
- A closing task keeps its slot until the desktop has removed it, so a create
  racing a close can no longer list more tasks than there are slots, and a
  close that fails late no longer leaves a listed task without a slot. A
  repeated close waits for the slot before it answers "closed". Accepted
  residual: if freeing the slot itself fails, the slot stays used until
  NamiSync restarts.
- Every task start claim and start replay, Execute included, now maps its
  lifecycle refusal through one table. Start race codes, old → new:
  - Execute losing its follow-up eligibility after the registry's checks (for
    example while a repeated release settles the session): `internal_error` →
    `task_unavailable`. This is the one change the desktop can reach.
  - The rest reach only callers that go to the service directly; the desktop
    registry replays or refuses these requests first:
    - Execute claim reusing a command id for another intent:
      `internal_error` → `command_conflict`.
    - A start replay (Setup plan, Setup inventory, Plan again) after the new
      task's failed close left its settlement pending: `internal_error` →
      `task_unavailable`.
    - A start replay of a command id with changed intent: on Plan again
      `planning_refused` → `command_conflict`; on Setup plan and Setup
      inventory `internal_error` → `command_conflict`.
  No other start code changes.

#### Segment A consolidation cleanup (2026-12-03)

- No behavior change. Duplicated helpers now have one owner: the database
  claim, role and row-count checks; the preflight trash requirement; the
  desktop's terminal-state check and review `element()` helper; and the
  128-task cap, once in Python and once in the bridge, pinned to each other.
- Stale "M0" milestone names are gone from module docstrings.
- Removing the unused `start_task_plan` path moved to M2-A13a; driving the
  bridge's retries from its policy table is held for a decision (M2_PLAN
  Unowned).

#### Plan review from scan evidence (2026-12-03)

- Plan review no longer re-checks each file and folder. It judges them from
  the scans it was just built from, as it already did for unchanged files, and
  freshly checks only the roots, free space and trash folder. A file or folder
  changed since the scans can therefore leave review ready; Execute still
  re-checks every selected item and refuses the whole run before any target
  change (M2-A9e).
- A copy, update or new folder that lands inside a target folder the scan
  could not list is refused at review with `incomplete_target_scan`. Before,
  review could show it ready while an unseen file there made every Execute
  refuse it.
- A file or folder whose time NamiSync cannot record, such as one dated before
  1970, now shows in the plan as blocked and unsupported; nothing at or inside
  it runs, and the rest of the plan runs. Before, the scan left it out: on the
  target, review showed a copy or new folder there as ready and Execute
  refused it on every retry; on the source, it was skipped with only a
  warning.
  Inventory now lists it as unsupported, and a baseline or verify of chosen
  files reports it as unsupported instead of failing the whole run. When it is
  the target folder itself, review refuses the plan as for an unlisted folder.
- When Execute refuses because something changed since the plan, the CLI now
  says "Rerun the same sync command to review a new plan."; other Execute
  refusals say "Resolve the listed refusals, then plan again."
- Old temporary files are counted toward free space at review only when free
  space alone is short, so a nearly full target still plans. The CLI then
  shows `reclaimable-temp=not-needed` rather than a figure it did not count.
- A changed item whose target path is longer than the target allows is
  refused at review by a length check that reads nothing from disk; the
  refusal shows the path.
- On 100k source and 30k target files, scan-to-review fell from 80 to 32 s
  on the same machine (8.3 to 2.9 s at 10k, 24.9 to 8.6 s at 30k), and an
  all-unchanged 20k-file mirror from 16.9 to 7.4 s. Execute still checks
  every item first, which took 52–55 s at 100k
  ([EV-0053](evidence/EV-0053/README.md)).

#### A7 review follow-ups (2026-12-03)

- Recent pairs and recent folders are read again whenever a new setup opens
  or an editable setup is selected, so a sync started from another task shows
  up without restarting the app. Before, they were read only at startup, and
  Refresh only re-checked the listed pairs' availability.

#### A9 review follow-ups (2026-12-03)

- A task's plan can be executed only once, also inside the task lifecycle
  itself: an inventory Refresh, a failed Refresh or an execution that ended
  after publication no longer lets a second execution through. Before, only
  the desktop's own checks refused it (M2-A9).
- Once an execution is accepted, its plan page no longer offers Execute again
  when the follow-up review read fails. The page offers Reload view instead of
  claiming the execution did not start, and the task card keeps the
  execution's own status rather than "Error" (M2-A9).
- In the same case, the row and select-all checkboxes are now disabled too.
  Before, clicking one during the run showed a false "Selection response was
  refused" (M2-A9).

#### Path keys and planner records (2026-12-02)

- Names now match the way NTFS compares them, using Windows' own uppercase
  table instead of Python's (path-key format 2, M2-A9d). Names NTFS keeps
  apart, such as `Iz` and `ız` or `5µm` and `5μm`, no longer block each other,
  and names NTFS treats as one, such as `ᾳ` and `ᾼ`, now match instead of
  refusing the plan. Importing a v0.1.0 ledger rebuilds its stored keys; where
  two rows land on one key, the present or most recent row is kept and the
  other stays only in the pre-migration backup. A development ledger already
  at v5 must be reset; its guidance no longer offers a restore, since its
  backups carry the same old key format.
- Planner corrections (M2-A9c). Each blocked row of a source case collision
  now shows its own file's spelling and details, so two such rows no longer
  share an operation id and refuse the plan. Scan records accept only the
  canonical `\` spelling. A source folder whose parent folders were not
  listed now requires them too, so no plan creates inside a folder it also
  cleans up. A folder's cleanup now waits for every child folder's cleanup,
  including children whose names differ only by case.

#### Task bound and plan review loading (2026-12-02)

- A task's Plan review is read only when the task is selected, so opening
  many tasks no longer floods the app with review reads. A built plan that
  has not been read shows "Plan ready" with a prompt to select it, instead
  of a false "Completed."; a failed read shows "Plan unavailable" with
  Reload view, and other cards say how to retry (M2-A9).
- Up to 128 tasks can be open at once, up from 48. The bridge admits 144
  exchanges (one update stream per task plus 16), and replay entries stay
  at most 304 (two per task plus 48 inventory commands); the 64 browser command
  attempts and 64 command posts stay as they are (M2-A9).
- When all 128 task slots are in use, New task and Plan again now say so: "All
  128 task slots are in use. Close a finished task, then try again." A refused
  batch row carries the same text as its failure detail. Each place shows it
  only while the rail is full, as far as the page can observe: a completed
  close, a task dropped by refresh, or a create or Plan again that definitely
  succeeds or fails for another reason returns it to its ordinary text, and a
  refusal that arrives after a slot freed shows the ordinary retry text. The
  README states the limit, that reviews load on selection, and that memory
  follows the rows in open tasks (M2-A9).

#### Task start capacity (2026-12-02)

- Inventory Refresh, integrity checks and visibility changes are no longer
  refused once about 24 sync tasks have run. Task starts and executions now
  hold their own replay entries, at most two per task under the task limit,
  and the 48-entry inventory command capacity counts only those inventory
  commands (M2-A9). When it is full, Refresh and integrity actions now say
  which tasks to close: those where Refresh, Verify, Baseline, Acknowledge or
  Restore was used.

#### One table component (2026-12-02)

- M2-A7: Setup's Recent pairs and batch tables are now instances of the
  shared data table that Plan and Inventory use, no longer native tables
  with their own row styling. Nothing changes on screen: both keep 56 px
  two-line rows, 28 px headers and five reserved slots, and only both-Online
  pairs select. Row height is now set per table instance, so the 24 px review
  rows and 56 px Setup rows come from one component, which also paints a
  Recent pair row's hover, press and focus. A static check fails if a shipped
  asset creates a table element, writes table markup or styles table tags.

#### Planner scaling (2026-12-02)

- Planning large trees of ordinary depth no longer slows down quadratically. Directory cleanup
  used to search the whole target for every directory; it now indexes blockers,
  children and removals once by ancestor key (M2-A9a). The rename search used
  to scan every stored correspondence pair for each new file; it now indexes
  pairs by source identity (M2-A9a). Quarantining operations around blocked
  items used to compare every operation with every blocked path; it now walks
  each path's ancestors (M2-A9b). Plans are unchanged byte for byte. Committed
  fingerprint vectors and call-count tests pin the plans and the scaling.
- On 100k source and 30k target files, planning fell from 194 to 12 s and
  scan-to-review from 275 to 83 s. Most of the remainder is review observation,
  which stays as it is ([EV-0051](evidence/EV-0051/README.md)).

#### GUI review corrections (2026-12-01)

- Tab and Shift+Tab between a review's column header controls no longer
  scroll the list up. The list's scroll padding, which keeps revealed rows
  below the sticky header, made Chromium scroll whenever focus landed in the
  header; older than M2.
- On Plan, a focused row checkbox, move pill or select-all checkbox gets focus
  back once the request that disabled it finishes, so a second Space toggles
  the checkbox again instead of paging the list. Focus used to stay on the
  list, or on the page for select-all; an A11 probe had pinned the row case.
- Typing in Inventory search no longer puts the previous query back in the
  field while a search is sent, which could drop keystrokes on a slow reply.
  The page drew once before marking the search pending, and A6a's toolbar
  takes such a draw as the server's answer.
- Keyboard travel that scrolls the followed operation or item out of view now
  turns autoscroll off, as a manual scroll does; travel that keeps it in view
  leaves autoscroll on.
- Autoscroll is a toggle that stays beside Go to current: accented while off,
  offering to turn it on, and plain while on, offering to turn it off. It used
  to disappear once on, so only scrolling away or changing the view turned it
  off. Outside path order with no search or filters it now shows disabled,
  with a tooltip naming the view it needs, instead of hiding.
- Icons on accented controls use Filled artwork, as Resume and an armed Cancel
  already did: Autoscroll's arrow while off, and an active Filters button's
  filter and chevron.
- Holding Up or Down on Plan or Inventory moves the highlight steadily instead
  of stalling until release: each step the server accepts now paints, and arrow
  steps repaint the highlight in place when the shown rows are unchanged
  (Inventory still rebuilds rows when a lone press its table sends as a
  replacement finishes).
  Inventory no longer drops held presses with a conflict message. On both pages,
  an arrow pressed while a click's highlight was pending moved from the stale
  highlight and was refused; a plain arrow after a click, or Shift+arrow after a
  Shift-click, now continues from the clicked row. Inventory hit this on every
  other held press, because its table turned those presses into replacements.

#### Test organization and maintainability (2026-11-30 – 2026-12-01)

- M2-A12 groups tests by primary department and derives ownership from paths.
  Thirty-four filenames now describe behavior within their owners; six large
  Python modules split into coherent families, preserving all 660 moved test
  functions and their setup. Mixed plan-admission cases follow their owners.
- URI fixtures encode reserved path characters. Equal filenames collect across
  departments even when release commands clear `addopts`; fixture-type imports
  name their test owner explicitly.
- Setup exposes 64 independent form/application scenarios, with two separate
  required bulk-control scenarios. Frontend probes share native ESM loading
  and parent-owned cleanup. Behavioral assertions and marker meanings remain.
- Maintenance tests share equivalent snapshot/census helpers. The guide puts
  routine commands before detailed references and documents direct department
  collection. Executor private witnesses and database layer coverage were
  investigated and retained where they observe distinct guarantees.
- Fresh outcome and integrated reviews passed. Final serial acceptance: 7764
  passed, four existing privilege skips; 13 import contracts kept. Bounded
  xdist and normal maintainer entry points also passed. Reconciliation and
  limits are in [EV-0049](evidence/EV-0049/README.md); the initial placement
  delivery remains recorded in [EV-0048](evidence/EV-0048/README.md).
- Review follow-up: each support module now has one import spelling, enforced
  by a department-policy test, so no helper loads twice under two names. Setup
  probes list their scenarios and a test matches them to the pytest
  parameters.

#### Post-A6 review corrections (2026-11-30 – 2026-12-02)

- Plan and Inventory preserve the keyboard target at fractional display
  scales. A manual scroll leaves the active row in place: Up and Down continue
  from the highlight and scroll it back into view, so a partly hidden
  highlighted row is not skipped, and Shift+arrow extends from its anchor.
  Enter, ArrowRight/Left and the context-menu key likewise bring the active
  row back into view before acting on it. Using a checkbox outside the Plan
  highlight preserves the highlight. A focused Inventory checkbox whose row
  scrolls out of the loaded rows returns focus to the list.
- Leaving an armed Cancel control requires a new confirmation when returning.
  A search draft survives a task-function switch. During Integrity admission,
  the latest query waits for the current review before submission so the
  search and the requested Verify can both succeed.
- The headed execution journey retains the primary failure when native
  window or process cleanup also fails.
- Rail and review pages share lifecycle and recovery guidance. A session
  waiting for its final record reads finishing with an idle progress bar.
  Losing observation withdraws session controls until recovery. The review
  keeps Reload guidance independent of control replies and names actions
  according to their availability. A ledger opened after a directory-only
  execution identifies itself as the current ledger.
- Review corrections: Plan's "… requested…" text leaves once the lifecycle
  moves. When that lifecycle arrived before the accepted reply, Pause or Resume
  text stayed until the next lifecycle change and Cancel text for the rest of
  the run; an independent Cancel's stayed in either order. Inventory's page
  again prints a refused scan's direction to Refresh inventory while that
  control is usable, not only "Inventory view unavailable.".

#### Shared review chrome (2026-11-29)

- M2-A6a: Plan and Inventory review now share one task function selector,
  named "Task function" and always offering Sync and Integrity. An option the
  task cannot open stays visible but disabled, with a tooltip saying why, such
  as "This task has no sync plan". Arrow keys skip such options, and focus
  stays on the selector when the page changes. Both pages also share one
  Details pane, with "Task details" and "Item details" sections, the same
  prompt when no item is highlighted, and missing values shown as
  "Unavailable" in Details and "—" in table cells. They also share one
  toolbar: a labelled Filters group, search that waits 150 ms after typing
  and ignores a repeat submit within 150 ms, and controls that are
  unavailable while the app would refuse them. Inventory filters also wait
  for a pending or accepted Inventory action, while Go to current,
  autoscroll and search stay usable then. Typed search text now survives a
  background reload of the same task's review and is sent to it, and text
  typed before search became unavailable is sent once it is available again.
  Both pages also share one status card: one Pause/Resume toggle, and a Cancel
  that asks for a second click within five seconds for execution, Baseline,
  Verify and Rebaseline, since those can be paused instead. Its wording now
  follows the session's lifecycle on both pages, so a waiting session reads
  "waiting to start" rather than "in progress", and Integrity control replies
  name their activity ("Verification paused") instead of execution. Both
  read "Updating view…" while a view changes and "No items match this view."
  when search or filters match nothing, and point to "Review item results in
  Details." once a run's record lands. The reload control is now "Reload
  view" on both pages, and every message that sends you to it names it that
  way. Plan's one outcome control is named for what it does next, and its
  status line points to that control only. While a view loads, the card states
  item counts and any inconsistent-progress note, not a repeat of its status
  line. Both pages now build this chrome through one review surface, and
  Inventory, like Plan, returns focus from Details that an update hides to the
  Details button, or to the status title when no review remains.
- Every direction the reviews print now names a control that is shown and
  works: Inventory drops an Integrity control's request, reply or Check outcome
  message once the lifecycle changes or the run ends, Plan's Check outcome also
  checks an independent Cancel, Plan names Reload view beside an outcome it
  cannot confirm, and a refused scan points to Refresh inventory.
- Both reviews name Resume only while their Resume control can take it, so a
  pending, accepted or lost control reply no longer reads "Resume when ready"
  or "Resume available", and a lifecycle change on Plan keeps the direction to
  Reload view.
- M2-A6b: Inventory's column header and its "No items match this view." text
  now come from the shared data table, and that text sits inside the table
  body as on Plan. Each Inventory sort button states its column and direction
  in its own name and pressed state, such as "Size, sorted descending", in
  place of the header cell's sort attribute.
- M2-A6b: The shared data table now owns the input that interrupts keyboard
  travel, and Inventory uses it. Input on the Plan page therefore no longer
  cancels a hidden Inventory's follow read or keyboard travel. A click on a
  button or input inside a row no longer moves or activates the row, and a
  button keeps its own Enter and Space; other keys on such a control still
  reach the table. A page can repaint the shown rows or change its empty text
  without cancelling a pending scroll read.
- M2-A6b: Plan's rows now come from the shared data table, with the same
  keyboard as Inventory. The list is one Tab stop: Up and Down move the active
  row, Shift extends the highlight and Escape clears it, Home and End jump to
  the ends, Left and Right fold and unfold groups and then move to the parent
  or first child, and the Menu key or Shift+F10 opens the row's menu. The
  active row's checkbox or move pill is a Tab stop, and arrows on it still
  drive the list. Enter on a row with a move pill opens its destination; a
  click on the row does not. Plan's sort buttons name their column and
  direction, as on Inventory, and its header drops the table roles. Plan's row
  stripes now follow Inventory's phase, so a window's first row is plain. A
  repaint of the shown rows keeps the scroll position. A window the app
  publishes now cancels the panel's own pending read, which Plan reports to
  the app as a cancelled window request; the panel then asks again for any
  rows the viewport still lacks.
- M2-A6b: Up and Down pressed on a control inside a row are the list's own
  travel on both pages, so rapid presses from a focused row checkbox combine
  into one move as they do from the list, instead of interrupting each other.
- M2-A6b: Tab from a review list now reaches only the active row's checkbox or
  move pill, and Shift+Tab returns to the list; other rows' controls leave the
  tab order. Arrows, Home and End on a row control return focus to the list as
  they move. Focusing a control no longer counts as your scroll, so Tab no
  longer turns Follow off.
- M2-A6b: Plan keeps the row you left active when the app moves the view
  itself, as Inventory does: after Follow or a move reveal in the same view,
  the first Up or Down moves from that row instead of the shown window's
  first row.

#### Task lifecycle on the wire (2026-11-29)

- Delivered M2-A10. The task snapshot, now version 5, carries the session's
  current lifecycle, waiting included, in place of its last control state;
  version 4 snapshots are refused. After lost updates, recovery alone brings
  it to the session record, so a run whose start was lost no longer reads
  "Waiting to start", and a run whose pause and resume were lost no longer
  stays "Pausing".
- Pages word each state from that lifecycle and no longer guess it from the
  available actions; Pause, Resume and Stop still come from what the server
  says the task can do. Pause all is offered while a task can pause or is
  waiting to start. A waiting or paused task with no progress figure no
  longer animates its progress bar.

#### Physical-disk scheduling (2026-11-27)

- Delivered M2-A8. Tasks whose folders sit on the same spinning disk now run
  one at a time instead of fighting over the drive head, even on different
  partitions; the next starts as soon as the previous ends. Tasks on SSD and
  NVMe drives still run together. The disk is read again at every start, so a
  changed drive letter is followed.
- When the disk cannot be identified, as for network, mapped and `subst`
  drives, the task is never refused; it is scheduled as before. Ordering
  holds within one NamiSync process; a desktop task and a CLI run on one disk
  can still overlap.
- Fixed BUG-0325: an inventory or integrity task whose drive had moved to a
  new letter ran unordered; it is now ordered by the disk at its current
  letter.
- The drive-letter list now comes from core and is shared with inventory's
  volume resolver. A task still at its recorded letter no longer lists every
  drive letter on each scheduler pass, and its volume is looked up once.

#### Pause all and Resume all (2026-11-27)

- Delivered M2-A5. The task rail header has Pause all and Resume all, with a
  notice counting what each did. Pause all asks every running task that can
  pause to pause and holds every waiting one; tasks that cannot pause keep
  running. Resume all releases every paused task in the order it was admitted,
  behind tasks started meanwhile. Each is a single point-in-time action, not a
  mode.
- A held task is paused before it ever started and reads "Paused, not
  started"; stopping it ends it canceled without having run. Task pages now
  take Pause, Resume and Stop from what the server says the task can do.
- Fixed BUG-0322: a Stop accepted while a run was pausing could be lost if the
  run was resumed before it finished pausing, and the run carried on.
- Fixed after closing review: a resumed run that failed before running again
  said execution did not start, though files had already been copied
  (BUG-0323); Pause all could let a waiting task start while it waited
  (BUG-0324); a resumed run that failed before running again lost the work
  its earlier attempts finished from History, now kept even when its error
  message is too long to show, and a ledger that then refuses to finish the
  run now reads as degraded recording (BUG-0327); Pause all
  now acts at one moment when a task is resumed or added while it waits
  (BUG-0328); and a task waiting to
  start read as scanning or running, now "Waiting to start" (BUG-0326).

#### Database maintenance commands (2026-11-25 – 2026-11-27)

- Delivered M2-A4. `namisync check`, `namisync backup` and
  `namisync restore {ledger,history} BACKUP` work on the database pair as
  found, under both exclusive maintenance claims; they never migrate or create
  a database. Backups keep the newest three per database, and migration
  backups are never rotated.
- Restore backs up the database it replaces and copies the image in place when
  that database is intact. A damaged one is renamed aside, kept, and needs
  every NamiSync process closed. A restored ledger gets a new instance id and
  keeps the backup's ancestry; History marks runs outside that ancestry as
  belonging to an earlier ledger. A ledger backup copied into place by hand is
  refused with direction to `restore`.
- A sync plan records the ledger instance it was planned against, and
  execution refuses a mismatch before any filesystem change.
- A session started while maintenance holds the claim is refused at admission
  with nothing stored. The desktop shows it as the fixed bridge error
  `database_maintenance`; the CLI exits `3`.
- A pair with one database missing is completed by an explicit step at desktop
  startup or a mutating CLI command, with a notice. A lone History gains a new
  ledger with a recorded boundary.
- A v0.1.0 History's runs are stamped with a ledger's instance only when the
  same operation migrated that ledger (user decisions after a recurrence
  pause); otherwise they show as an earlier ledger.
- Damage refusals now point to `namisync check` and, given a backup, to
  `namisync restore`.
- Gate on `78246b75`: maintenance is refused while another process writes, a
  writer is refused during maintenance, and a plan made before a restore is
  refused at start, each through the real command with child processes;
  restore kill trials leave the old or the new database; 7310 ordinary tests
  pass apart from the seven known interpreter-bound failures; 13 import
  contracts hold. Each of the six outcomes had an independent adversarial
  review. What is left for B8 and B3 is in M2_PLAN.

- Fixed six findings from a review of M2-A4.
  - A database with foreign key violations is no longer backed up, so such a
    copy cannot rotate out a backup that restores; restore renames that
    database aside instead of overwriting it.
  - A plan made with no ledger no longer reads one that appears while it
    plans.
  - Rotation never removes a live database, whatever its name.
  - A run's History stamp is read again under History's claim, and admission
    is refused if the ledger was replaced in between.
  - Guidance for a pair selected with `--database` or `--history-database`
    ends with those options.
  - A restore that stops after moving only sidecars names the files it moved.
  - Also: `check` validates paths before looking for folders, and the CLI
    decides its closing lines from the result instead of the guidance text.
- Withdrew the `migrated-released` lineage marker under DEFENSE §2.5.4's
  revised policy for the v0.1.0 import; the same-operation rule above replaces
  it, and ledger schema 5 was amended back in place. The CLI and desktop now
  upgrade or complete a pair through one operation. A ledger can be restored
  beside a damaged, unreadable or v0.1.0 History, so either damaged database
  can be repaired first. The update notice no longer says whether History's
  runs were stamped.
- On `e1f40f63`: 7326 ordinary tests pass apart from the seven known
  failures; 13 import contracts hold. Each change had an independent review.

- Fixed eight further findings from the user's review of M2-A4.
  - A reset direction names only the database that needs it, by path, and
    says to keep the other. An empty History beside a healthy ledger no
    longer brings advice to delete both.
  - A run holds the ledger's shared claim, taken before its stamp is read,
    until its observer closes. Maintenance naming the same ledger with
    another History is refused while the run lives. This replaces the re-read
    above.
  - A paused baseline, verify or rebaseline run refuses to resume after the
    ledger was replaced, with direction to start a new run, instead of
    reporting its earlier items as done.
  - A missing database is created only when the caller permits it, checked
    under both claims. A `--location-id` command never creates one, even
    when the file vanishes after its first read.
  - The v0.1.0 History step owns its stamp and requires every run to carry
    exactly the id given; the generic migration engine no longer knows it.
  - A `history` refusal repeats exactly the database options given. With
    only `--history-database`, it says a sync or inventory command must also
    name that History's ledger.
  - The replaced-ledger refusal tells the CLI user to rerun the same sync
    command.
  - Pasteable database paths double every character PowerShell reads as a
    single quote, tested through the parser of PowerShell 7 and 5.1.
- A desktop startup refusal keeps its message, with database paths and the
  recovery direction, in the GUI log (user decision); an ordinary startup
  logs no paths.

- Fixed five findings from a third review of M2-A4 and the items left open
  by the second.
  - A sync run planned before any ledger existed is bound to the ledger its
    first recorder opened. A resume after that ledger was replaced is refused
    like any other replaced-ledger plan, instead of recreating the run and
    reporting both phases completed.
  - A database path equal to the other database's `.claim`, `-wal`, `-shm` or
    `-journal` path is a configuration error before any file is opened.
    Taking a claim used to create the other main there, and a History at the
    ledger's `-wal` path damaged the pair.
  - A claim refusal met while creating a first pair is reported as a refusal
    with its retry message and exit `3`, not as a failed initialization.
  - `check` states what each database is and leaves the recovery action to
    the pair decision, so swapped paths no longer bring advice to delete an
    empty ledger. An unsupported database beside one that must be repaired
    first is told so.
  - Wrong-role and live-backup refusals no longer say "Nothing was changed.",
    which was false after a successful restore.
  - The direction to discard both databases names each by path.
  - A database path that cannot be written as it is, to the stream in use, is
    described instead of being quoted as an option to paste.
  - The desktop inventory review labels a row from the ledger after a run
    that failed, was canceled or was refused, including a resume refused for
    a replaced ledger. The run's own result stays in Details, marked as the
    run's; per-item errors and cancellations stay on the row. The integrity
    context carries the released run's outcome for this.
  - The dispatcher closes the audit observer when the event hub refuses its
    configuration.
- On `0ce55b6f`: 7392 ordinary tests pass apart from the seven known
  failures; 13 import contracts hold. Each of the five commits had an independent review; two needed corrections, which the
  same reviewer confirmed.

- Creating a first database pair holds both exclusive claims until the pair
  is published, and admission checks for a held claim before it reports a
  pair as unusable (user decision). Three commands started at once on a fresh
  pair used to leave the two that lost with `inconsistent-pair` or
  `database-unavailable` and exit `4`, once with a missing-History message;
  they now exit `3` with the claim's wait-and-retry message, sync planning
  included (`Planning refused:`). A restore caught mid-copy is reported the
  same way instead of as `database-unavailable`.
- A session's observer takes both shared claims before it opens either
  database. A History restore that began after a run was prepared used to
  fail the History open as an ordinary audit failure, so the run was admitted
  with degraded audit and ended with exit `4` or `7`; it is now refused at
  admission with the maintenance retry message and exit `3`.
- Closed M2-A4 (user decision). Two findings from its closure review stay
  open in BUGS and did not hold it: a command's cold database validation can
  fail beside another process writing the ledger (BUG-0320), and a History
  path inside the ledger's own path is refused only after a directory and
  claim files are created (BUG-0321).

#### Maintenance claim and schema migration (2026-11-25)

- Delivered M2-A3. A database written by v0.1.0 now migrates to the M2 schema
  (ledger 5, history 9) the first time the desktop starts or a mutating CLI
  command runs. Every row and id is kept, a verified backup is published beside
  each database first, and one transaction per database makes a failure a
  rollback and a refusal. A newer database, and a swapped or unknown role, are
  refused without reset guidance. The `history` command never migrates.
- Added the cross-process maintenance claim: writers hold it shared, schema
  creation and migration hold it exclusive, and a killed process releases it.
  Migration also refuses while any process has either database open, which is
  how a running v0.1.0 is seen.
- Each database now states its role, schema version and the versions of the
  formats it embeds, replacing the contract id and data epoch. Seven shared
  formats have constants in `namisync/core/formats.py`, pinned by literal
  known-answer vectors. The ledger carries an instance id, each history run
  records the ledger instance it ran against, and `locations`, `mappings` and
  `inventory` never reuse an id.
- Saved a database pair written by the released v0.1.0 binary under
  `tests/assets/v0_1_0/`, with provenance and a rerunnable producer that
  refuses the live data root.
- Gate (EV-0045): the fixture migrates and reopens as ready; a migration killed
  during backup, copy, commit or close left the old or the new database in all
  15 trials, including a 400,000-row ledger, and the next start finished it;
  7079 ordinary tests pass apart from the seven known interpreter-bound
  failures; 13 import contracts hold. Each outcome had an independent
  adversarial review. Limits and what M2-A4 inherits are in M2_PLAN.

- Fixed five findings from a later review of M2-A3. The CLI now checks a
  command's roots, `--path` values and database placement before migrating, so
  a refused input migrates nothing. A newer or wrong-role database is no longer
  answered with the direction to discard both databases. History refuses a run
  reopened under a different ledger instance. The backup temporary is created
  exclusively, and the fixture producer's prompt wait is bounded.

- Fixed two more M2-A3 review findings. Pair admission reads a database that
  needed a reset once more before advising to discard both, so a pair that
  became healthy meanwhile is not told to. Workflow admission no longer
  migrates: only the CLI's and the desktop's explicit step does, so every
  migration is announced.

- Adopted DEFENSE §2.5.4, the policy for findings about migrating a v0.1.0
  database, and gathered the migration limits into one list in DATABASE.
- Cold admission now identifies a database SQLite reports as damaged and
  directs the user to keep both databases and their sidecars for inspection.

#### Spikes for M2 designs (2026-11-24)

- Ran the M2-A2 live checks and recorded each result in its M2_PLAN feature
  entry, with probes, raw samples and reports in EV-0040. Volume overview
  queries need no elevation, answer from memory without waking a sleeping SATA
  HDD, and need a per-drive deadline because unreachable network paths block
  for over a minute. Content in the caption area is feasible with a native
  frame. WebView2 hands the host full paths for dropped folders. Toasts need a
  registration, and a per-user AppUserModelId key is enough. A cancelled scan
  frees volume custody within about 20 ms, but planning cannot be stopped and
  keeps custody.
- Ran the desktop checks with the user (EV-0041). Real Explorer drops deliver
  full paths up to about 260 characters and nothing beyond, reach an elevated
  window, and open in their default app unless the whole page prevents them.
  The framing prototype passes the keyboard, mixed-DPI, high-contrast and
  taskbar checks. Its two defects were traced and fixed in the prototype:
  pywebview's theme handler turns Mica off in light mode, so the host
  reapplies it after every change, and caption-button hover needs each hit
  test passed to `DwmDefWindowProc`, which in that revision still declined
  maximized windows.
  M2-A2 is complete.
- Investigated maximized caption hover and clipping (EV-0043). Keeping the
  non-client top inset at zero restores native DWM handling; client-side
  padding keeps the page visible, and exact native button rectangles correct
  the WebView cutout. The user confirmed hover, Snap Layouts and alignment;
  all 15 final button corner/center checks passed. Native buttons remain
  viable without custom rendering. A separate restore-height growth reproduced
  in both old and new prototypes is recorded for later host work.
- Traced that restore-height growth to WinForms (EV-0044): on maximize it saves
  the client size and on restore converts it back with the stock frame, adding
  the removed caption and top border each cycle. It reproduces without WebView2.
  Clearing the form's saved restore record after maximizing removed the growth
  in a bare form and in the pywebview prototype.
- Recorded the user's decisions on two results: toasts become a user-enabled
  setting whose off state removes the registry key, and planning becomes
  stoppable no later than M2-B10, with planning time profiled under M2-A9.
- Reordered M2 checkpoints: the maintenance claim moves into M2-A3 with
  migration as its first consumer, M2-A4 adds the ledger-instance check for
  plans held in memory, and M2-C1, C3 and C4 each own one restart scenario.

#### Guard live production data from source-tree work (2026-11-24)

- Default to `%LOCALAPPDATA%\NamiSync-Development` for every run except the
  frozen release in both resolvers, `AppPaths.production` (GUI) and
  `default_database_paths` (CLI), which stay separate owners. The opt-in is an
  explicit `--data-dir`, `--database` or `--history-database` path. The
  development GUI launcher's shell profile now uses that root itself instead of
  its `shell` subfolder; existing data is neither moved nor deleted.
- Install a session-wide audit hook in `tests/conftest.py` that refuses any test
  operation able to create or change an entry under the live root, found from
  the Windows known folder rather than `LOCALAPPDATA`. Child processes rely on
  the source-checkout default; `ctypes` calls are not guarded. Every refusal is
  recorded and fails its test even when product code swallowed the exception.
- Give the default development root its own desktop identity
  (`Local\NamiSync.Development.Desktop`, `NamiSync [Development]`, as
  `tools/desktop/gui.ps1` uses), so `namisync-gui` from source and the
  development shell cannot run on one root together. The identity follows the
  resolved root, however reached (default or `--data-dir`, frozen or not); every
  other root, including the live one, keeps the production identity. The headed
  SH-G-2 test now compares both real data roots and refuses to run while a
  desktop mutex exists, while another starts, or before the roots settle.
- Prove both: guard cases against the real hook and a tmp root, resolver
  agreement under frozen and source runs, and a subprocess `inventory` that
  writes only beneath the development root.

### M2 Planning

Documentation servicing and delivery planning before implementation starts.

#### Start M2 documentation (2026-11-23)

- Archive the completed M1 delivery register as `docs/obsolete/M1_REGISTER.md`
  and rename the M2 proposal to `docs/M2_PLAN.md`, the active delivery plan.
- Repoint delivery ownership in AGENTS, procedures, ARCHITECTURE's roadmap and
  subject documents; cite the archive for completed M1 decisions. No product
  change.
- Letter M2's segments A, B and C, and record that M2 ends in a release with
  real v0.1.0 migration, that development gets a guard for live production
  data, and that the new pages are late M2.
- Draft M2_PLAN's checkpoint register: segments A to D with aims, entry and exit
  conditions and non-goals, proposed checkpoints M2-A1 to M2-D4 and the M2-R1
  release, and the rule that requirements move to their owning documents at each
  checkpoint's start. Queue ownership is settled in B before rail actions and
  durability; presets get a db-owned config file of their own. ARCHITECTURE's
  roadmap moves schema migration and data protection from M3+ into M2.

## M1

M1 expands the reviewed-sync runtime into a complete headless integrity,
history, and workflow product while building its secured headed WebView2 shell.

### M1 Release

Portable packaging, exact runtime/native inputs, distribution contents and
final candidate verification prepare the unsigned tester release. M1_PLAN
owns identities and acceptance decisions; external delivery remains separate.

#### Allow hosted CI more terminal-settlement time (2026-11-12)

- Raise the web drain test helper's terminal wait from two to five seconds after
  PR #5 timed out in linked Copy/Verify. Preserve all behavioral assertions and
  product deadlines; runner slowness is suspected, not proven.

#### Build the portable M1 debug package (2026-11-04 – 2026-11-11)

- Deliver the unsigned Windows x64 v0.1.0 Gertrud tester set: app/source ZIPs,
  wheel, identities, dependency/build records, guides, Microsoft recipient terms,
  notices, checksums and short release notes in ignored dist/v0.1.0/.
- Lock exact build inputs and CI Actions; enforce no-ambient-DLL provenance,
  corresponding-source identity and complete collected notices. Local/hosted
  source/wheel/executable repeatability does not claim whole-ZIP equality.
- Repair R5 prerequisites: actual GUI token admission before exposure, serviced
  CPython 3.15.2/native inputs, versioned custody authority and renewed gates.
  Preserve the original calibration/holdout, limits and failed receipts.
- Fix rail attachment so trusted press/release survives repaint. Complete only
  the missing serviced-package idle/payload observations; original timeout
  ordering remains unproven, and the partial aggregate FAIL is not relabeled.
- Close R5 on b0a3fe13 (Package05): 6,575 passes, four capability skips, all
  35 headed obligations and 12 import contracts; exact-package Medium witness
  and reconciliation pass. SH-G-15 retains the user's qualified acceptance of
  the measured R4 schedule despite raw failed predicates. No signing, tagging,
  upload or external delivery. M1_PLAN owns final identities and gate accounting.

#### Exercise the portable package beyond startup (2026-11-04)

- Exercise the real extracted app through reviewed copy, inventory, baseline,
  verification and Close, checking exact filesystem results and owned shutdown.
- Preserve native input/foreground failures and partial attempts independently;
  an installed wheel or startup-only smoke does not certify the portable ZIP.

### M1 Performance

Executor, verifier, Plan and development measurements use the fixtures,
provenance and comparison limits in [PERFORMANCE.md](docs/PERFORMANCE.md).
Observed speed is diagnostic; component acceptance and safety remain with their
owning contracts.

#### Measure and accept current-source BR-G-42 timing (2026-11-09)

- Close R3 on the named reference profile: five-child Inventory cold, History
  release and bridge-event collections pass unchanged limits. Ratify CPython
  3.13.17, later renewed on the serviced release runtime.
- Keep Plan/UI diagnostics advisory. Repair current optional feedback/keyboard
  drivers without weakening fixture/action assertions or frozen authorities.
- Correct projection attribution to existing node IDs; modest equal-string
  sharing reduces measured overlap peak, with no stable cold-time gain.
  [PERFORMANCE](docs/PERFORMANCE.md) owns results, profiles and limits.

#### Reduce renderer memory and copy path overhead (2026-11-07 – 2026-11-09)

- Reuse compatible Plan/Inventory rows and current detail cells; preserve focus,
  selection, exact identity and one bounded window. Plan keeps spacers/scroll;
  passive geometry and unchanged paints avoid redundant DOM work.
- Use independent 250 ms local-paint and 500 ms routine-read clocks. Explicit
  navigation and urgent/control/phase/Gap/terminal feedback remain immediate.
  Extend wakeable 25 ms collection to successful integrity outcomes while
  preserving ordered individual delivery, custody and durable recording.
- Remove redundant response/snapshot copies and collect only at backend-idle
  boundaries, with bounded admission behind maintenance. Add no execute-time
  GC, JS heap cap, durable batching or verification concurrency.
- Diagnostics distinguish allocation, private peaks, retained state, CPU and
  elapsed time. Initial Inventory loaded-target work was deferred, then
  reintroduced under the scheduler; 200 ms collection/ACK changes stay unshipped.
  Exact comparisons, failures and non-causal limits remain in PERFORMANCE.

#### Measure updated-package startup and prepare workload profiles (2026-11-06 – 2026-11-07)

- Establish exact-package startup and full 17-run resource observations,
  separating host/runtime roles, scale, streamed payload, repeated use and long
  idle. Preserve pilot/foreground/input failures and incomplete attempts.
- Diagnose per-response allocation, renderer garbage, first-file-open cost and
  host high-water retention. Same-volume work is serialized; disjoint-volume
  concurrent execution resources were not measured.
- Keep historical yardstick verdicts separate from product acceptance. Earlier
  startup-only/manual studies did not complete their proposed workload matrix;
  the later R4 schedule and serviced follow-up have their own identities.
  PERFORMANCE retains methods, results and unresolved environmental observations.

#### Reduce planning observation work (2026-10-19 – 2026-10-21)

- Reduce repeated lexical path work and omit NOOP direct file checks only in
  review; execution/resume/verification retain their own fresh observations.
- After explicit review, reuse held-root/candidate spelling and one final leaf
  observation under the accepted logical-spelling and timing policy. Preserve
  current held attributes, descendant refusal and unheld fallback.
- Keep native handle-relative compatibility studies diagnostic. No scanner
  admission borrowing or universal path-guard removal; PREFLIGHT/DEFENSE own
  boundaries and PERFORMANCE owns qualified source/native measurements.

#### Deliver bounded direct target writes (2026-09-29 – 2026-09-30)

- Use bounded aligned direct target writes for eligible local copies at or above
  8 MiB, exact EOF and target-volume atomic publication. Keep buffered small-file
  behavior and select capability fallback before streaming.
- Preserve buffered source reads, exact tails/hashes, stable metadata, pause/
  retry/cleanup and durable settlement. Differential/native/readback gates pass.
- Final historical bands reach 1.40 MiB/s for 4 KiB and 4,505 MiB/s for 4 GiB;
  the small-file headroom goal remains unmet. These repeated-source observations
  are not cold-cache/device-ceiling claims. Unbuffered sources remain deferred.

#### Consolidate executor and verifier work without claiming a speed lift (2026-09-29 – 2026-09-30)

- Consolidate planner-used drift facts, adjacent native derivation and copied-
  file handle continuity while preserving fresh safety checks and own-effect
  rerun recognition. Remove equivalent verifier classification duplication.
- Preserve typed settlement, exact readback, source/dependency stability and
  scoped cleanup. Overlapping measured ranges establish no per-commit speed lift;
  PERFORMANCE retains original/contended runs and independent stage medians.

#### Reduce root-admission cost with invocation-scoped holds (2026-09-27 – 2026-09-29)

- Reuse only fully admitted, invocation-held local roots corroborated by exact
  normalized final spelling. Query current held attributes before every reused
  access and refuse reparse/placeholder state or query failure.
- Keep descendant guards, release on pause/exit and per-access fallback for
  remote/unholdable/uncorroborated roots. Core supplies evidence; executor,
  verifier and preflight each own admission. Native swap/differential and
  component gates pass; PERFORMANCE records measured cost separately.

#### Establish current measurement tooling and Plan-scale evidence (2026-09-15 – 2026-09-27)

- Establish deterministic Plan/Inventory fixtures, independent action/fixture
  checks, bounded installed probes and truthful incomplete reports. Keep selected
  Plan/UI diagnostics optional while retaining counted-work, custody and
  Inventory/release gates.
- Complete the historical Plan scale population with source-linked authority;
  do not make old rootful/timing/representation-memory receipts certify new
  rootless inputs or current source. PERFORMANCE owns methods and provenance.

### M1 Consolidation

Product, test and documentation reductions removed repeated machinery while
preserving operational safety, externally visible contracts and independent
behavioral evidence.

#### Shorten the ordinary suite (2026-11-28)

- The Plan review scale tests now build each 120k/240k fixture and its
  projection once per module. Before, they built the fixture 11 times and the
  projection 10 times. The module drops from 57 s to 23 s.
  `make_plan_review_state` accepts an already-built projection. The
  `build_fixture_manifest` helper, which only these tests used, is removed.
- Parallel runs are now an opt-in for local iteration:
  `pytest -n auto --dist worksteal`, with `pytest-xdist` in the `dev` extra.
  Serial runs stay the default and the acceptance evidence. On a 16-core
  machine with a warm bytecode cache, the ordinary suite took 400 s serially
  and 79 s at 16 or 24 workers; about 23 s of that is worker startup.
- No collision appeared in eleven full parallel runs. TESTS records the
  shared resources that remain. A test that logs a lone surrogate used to end
  its worker, because xdist sends reports as strict UTF-8; workers now escape
  such characters in captured output.
- The README setup installs the locked pip and setuptools first, as CI does.
  The wheel tests build without isolation, so a fresh venv without setuptools
  failed 24 of them.

#### Split agent procedures and reorganize development tools (2026-11-23 – 2026-11-28)

- Condense AGENTS to always-on rules (269 to 137 lines) with a trigger table
  for new `docs/procedures/` SCOPE, CLOSEOUT and DOCUMENTS. Move evidence
  retention out of PERFORMANCE and merge the ARCHITECTURE/DEFENSE ownership
  lists into DOCUMENTS; BUGS and CHANGELOG keep their header instructions.
  README now indexes every active subject document.
- Group `tools/` into harness, settlement, performance, packaging, repo and
  desktop folders; rename the gate-coded `br_g_42` collector to
  `release_timing`. `python -m tools` commands are unchanged; direct module
  commands follow the new paths. An import-linter contract now enforces the
  harness boundary, and a test pins the corpus repository guard to the checkout.
- Move measurement JSON out of `tests/interfaces/web/`, leaving only the frozen
  `sh_g_8_*` custody files: the Plan contract now sits beside its driver, the
  Plan fixture manifests are a test asset, and EV-0039 keeps the R3 receipts
  and M1-8 results unchanged while listing 1.5 MiB of superseded authorities,
  measurements and receipts by Git commit and hash. The rejected
  pre-compaction M1-7 artifacts were dropped. The execution receipt/UI scale
  tests lost their `m1_8_` prefix.
- AGENTS asks agents to commit as they go, in small self-contained units that
  revert independently; CLAUDE.md counts committing as part of an edit or
  implement request, while push and merge still need their own.
- BUGS categories, which had become one-off titles (314 distinct in 319
  entries), now end in a singular mechanism noun reused from
  `python -m tools.repo.bugs --mechanisms` where one fits. 59 entries whose
  final word named no mechanism were retitled; IDs and bodies are unchanged.
- AGENTS asks agents to mark unsourced claims as inferred and unobserved ones
  as unknown or not run. SCOPE now owns deferred work: the row that will do it
  holds the record, CLOSEOUT moves each session's deferrals there, and the
  row's expansion rechecks, consolidates or returns them to the user.
- Adopted DEFENSE §2.6, fix placement: a warranted fix goes to the owner of the
  invariant the defect broke, counting sibling paths and facets, and takes the
  owner fix when it costs about the same or less over the defect's life.
  BUGS entries name the invariant, owner and level. Reopen triggers are now
  §2.7.

#### Survey and clear post-M1 cleanup candidates (2026-11-11 – 2026-11-17)

- Clear six local codex branches under the user's superseded-recovery disposal
  decision. Delete 61 registered external test roots (21.37 GiB logical),
  keeping the F: benchmark corpus and both H: human-testing directories with
  matching baseline counts/sizes.
- Ratify kind-based retention: `build/` is clearable scratch and validated
  records are promoted to tracked `evidence/` at session closeout. Add
  `python -m tools.evidence` for record IDs, sealed file hashes and citation
  checks; per-run records, differentials, ledgers and Git-reproducible copies
  are not promoted, and records are capped at 1 MiB / 24 files. Remove the
  secondary worktrees, R5 packages, the survey folder and everything outside
  the policy, leaving 1.00 GiB / 18,627 build files of lasting-cited material
  pending review; receipts are [EV-0001](evidence/EV-0001/cleanup.md).
  Define what belongs in `build/` (including unfinished work, which no
  schedule clears), place authored studies in `docs/` and work files nowhere
  else, and give failed or superseded runs failure records apart from acceptance.
  Give the inventory cold collector its own `build/inventory-cold/` root; its
  machine profile and child logs stay unretained beside the committed compact
  JSON.
- Correct evidence-candidate medians and successful-trial aggregation; restore
  compact resource, verifier, source-binding, CLI and descendant-reaping support.
  Preserve absent-source limitations explicitly rather than implying recovered
  raw evidence or renewed acceptance.
- Promote the 36 reviewed study records as EV-0003–EV-0038 (108 files,
  1.09 MiB) and repoint every lasting citation, rewording retention promises to
  what each record keeps.
- Compact M1_PLAN/PERFORMANCE/CHANGELOG by outcome and service DESKTOP_UI's
  structure and stale ownership prose. Preserve methods, qualifications,
  deferrals, unresolved observations and source-linked evidence; repair links.
- Further condense DESKTOP_UI's repeated behavior/implementation/test detail;
  preserve visual specifications and acceptance. Survey BUGS access and sibling
  analysis, then add immutable IDs to all 319 records without altering their
  paragraphs or metadata. Provide validated, full-record Markdown/JSONL export,
  cross-owner filters and explicit batches through `python -m tools.bugs`.
- Reframe README around persistent inventory, reviewed mirroring and integrated
  integrity workflows; condense delivery status, add architecture and recommended
  hardware guidance, and distinguish measured resource use from a hardware floor.

#### Reduce retained build artifacts (2026-10-29 – 2026-11-04)

- Remove generated caches, reconstructible source copies and test payloads under
  reviewed exact manifests; preserve unique source, receipts and required
  reconstruction capsules. Verify deletion and retained-byte accounting.
- Preserve the source bundle/mapping, compact fixture archive, metadata and
  baseline patch needed for historical reconstruction. Later cleanup rounds
  remain separately accounted; logical size is not a measured free-space delta.

#### Consolidate database and history test setup (2026-11-04)

- Share local schema-role and bounded-history-window setup across four schema
  and six history tests, preserving fault SQL, assertions and cleanup order.
- Retain all test identities and parameters: 261 cases pass before and after,
  and all 461 database department tests pass. Independent review approved;
  product code and global test fixtures are unchanged.

#### Pilot Setup journey simplification (2026-11-01)

- Check that the rendered Source and Target path fields align instead of
  requiring a 64px label column. Keep the installed refusal, Clear and
  readmission sequence and the specified option spacing.

#### Consolidate before M1 closeout (2026-10-29 – 2026-10-30)

- Consolidate narrow task/view/lifecycle wrappers and bounded helper catalogs;
  remove unused Scope placeholder plumbing while retaining scoped planning and
  history replay as unrealized outcomes.
- Preserve current result ownership, missing visibility, admission, frozen
  custody authority and consumer fixtures. Reconcile schema/status prose and
  condense completed registers with explicit dispositions and owner links.
- Complete dependency-scoped ordinary/native/installed, cold Inventory,
  import, settlement and independent review gates. Recover useful changes as
  reviewed commits rather than merging WIP; account for branch/worktree cleanup.
  Detailed decisions remain in M1_PLAN and the closeout evidence root.

#### Consolidate review infrastructure and ordinary copied-file verification (2026-10-16 – 2026-10-19)

- Share bounded view/controller infrastructure while retaining Plan/Inventory
  domain policy, current-window identity, stale-response fences and focus.
- Replace the exact-first-manual desktop handoff with repeatable ordinary
  server-derived successful-copy Verify. Keep original execution/automatic
  results separate from current scan/evidence and ordinary activity results.
- Preserve selected Verify, confirmation-gated rebaseline, missing visibility,
  original-outcome recovery and live controls. Retire duplicate wrappers and
  classify helpers/fixtures by direct ownership; installed/ordinary gates pass.

#### Simplify executor ownership and post-M1-8 machinery (2026-09-25 – 2026-09-30)

- Keep native effects behind the executor package and typed reducer, with
  stable settlement/oracle and differential evidence. Consolidate redundant
  continuation/check spelling without changing publication or durability.
- Remove unused historical mapping reads, duplicate preview/traversal and
  browser task reduction; retain public previews, one Python snapshot and
  exact command-result custody. Document replacement retires page authority
  without replaying effects or canceling admitted work.
- Retire recipe pins using behavioral/native/security checks. Keep optional
  Plan/UI metrics separate from enforced bounds, release resources and custody;
  no speed gain, generic owner merger or blanket command resend is claimed.

#### Consolidate product, tests and documentation (2026-09-01 – 2026-09-09)

- Align core contracts, component facades, persistence/workflow boundaries and
  layered tests; remove obsolete wrappers and duplicate source recipes.
- Preserve reviewed effects, atomic publication, result truth and domain-owner
  policies. Use the typed settlement reducer with frozen differential/oracle
  witnesses; keep current documents with historical plans under obsolete/.

#### Align historical criteria and layered verification (2026-08-10 – 2026-08-27)

- Reconcile historical acceptance with current component ownership and test
  departments. Keep diagnostic observations separate from executable bounds,
  frozen authority and actual native/installed witnesses.
- Preserve narrow residual dispositions, failure diagnostics and original
  evidence rather than treating aggregate green tests as complete safety proof.

### M1 Hardening

Safety, settlement and authority work made high-consequence release claims
explicit, reviewable and regression-backed.

#### Separate Inventory page and full-run verification evidence (2026-11-07)

- Correct the installed execution test's fixture-wide comparison against a
  scrolled Inventory page. Check exact verified row/result membership for the
  page and independently check all fixture paths in the retained release result.
- Preserve request/session identity, lifecycle ordering and whole-fixture
  coverage. Fault controls reject missing, extra, duplicate and substituted
  results. Both installed execution window sizes pass; production is unchanged.

#### Preserve Setup actions during folder validation (2026-11-04 – 2026-11-05)

- Keep Create available during ordinary folder validation; one guarded start
  waits for the current admission without replaying a check or using stale choice.
- Add pair captures private options; batch preparation admits that snapshot
  independently. Editing/removal retires pending intent; unresolved outcomes
  retain exact read-only Check. Focused and real Setup/batch journeys pass.

#### Sample Setup action visibility before navigation (2026-11-04)

- Correct the installed Setup fixture's Plan-again visibility observation:
  sample before clicking, because successful navigation may hide the old button.
  Preserve readiness, actual new-task identity and frozen-option assertions.
- The affected installed journey passes; no product behavior changed.

#### Render Unicode filenames on redirected CLI streams (2026-11-04)

- Render characters unsupported by the selected output encoding as visible
  Unicode markers across CLI review, results, history and diagnostics. UTF-8
  retains Japanese text; literal marker filenames remain distinguishable.
- Preserve caller-owned streams, their encoding and existing I/O-error handling.
  Real module/console round trips and the original retained history reproduction
  verify both cp1252 and UTF-8 output without changing file or database identity.

#### Complete the behavioral invariant and sibling sweep (2026-11-04)

- Close all 84 component/invariant cells with bounded evidence or explicit
  applicability: 67 clear, 16 inapplicable, one open redirected-output finding.
- Account for all 311 historical BUGS entries by semantic mechanism and owner;
  add fresh native, persistence, lifecycle, ingress and presentation seam probes.
- Record the cp1252 CLI history rendering defect and UTF-8 reproduction; retain
  fixtures through the later installed-app round and preserve original failures.
- Independently review coverage and recovery evidence. Installed-app and release
  acceptance remain separate; concurrent release preparation is excluded.

#### Bound GUI command-line requests (2026-11-04)

- Share complete-request admission between the console and GUI launchers,
  rejecting oversized or malformed arguments before GUI path/request creation.
- Cover both data-dir spellings, exact and first-excess UTF-8 boundaries and
  real Windows Unicode command lines while retaining lazy desktop imports.

#### Align executable names with the package name (2026-11-04)

- Rename the console and desktop entry points to `namisync` and `namisync-gui`,
  including usage guidance, package metadata, active documentation and tests.
- Keep `python -m namisync`, launcher routing and Windows subsystem choices
  unchanged; retain historical entry-point names in archived documentation and
  earlier changelog entries.

#### Make filenames readable in CLI output (2026-11-04)

- Show Unicode line and direction controls visibly in reviewed paths so a
  filename cannot split an operation row or disguise its suffix.

#### Verify integrated M1 lifecycle and retention (2026-10-30)

- Close M1-12 across admitted, refused, live, terminal, auxiliary and unsupported-
  reload paths. Preserve retained truth, stale-response retirement and exact
  observation/resource release without product changes.
- Pass 6,326 ordinary tests, four skips, all 35 headed obligations, settlement
  and 12 imports. Original foreground failures remain; unchanged resumed native
  cases pass after availability and dependency revalidation. No release claim.

#### Preserve Inventory viewport through refresh (2026-10-24)

- Restore full and selected Refresh around a visible item or folder, retaining
  its partial-row offset. Load the restored window directly and fall back to
  the clamped prior position when the anchor leaves the view.
- Keep viewport restoration separate from active-row identity and focus;
  enabled integrity Follow retains control, and departed task/view reads retire.

#### Avoid repeated notices for known missing Inventory items (2026-10-24)

- Suppress a disappeared notice during refresh or a preliminary integrity scan
  when the named file or folder is already missing under an earlier scope token.
  Retain newly missing and unknown-subject notices and preserve raw scanner
  diagnostics and existing ledger reconciliation.

#### Expose scan-time local availability and clarify cloud behavior (2026-10-22)

- Carry observed recall-required evidence into a plain cloud indicator and
  Remote files filters, independently of operation reasons and unsupported state.
- Explain that access may retrieve provider content; unmarked files are not
  certified local. Aggregate recall facts remain available through the bridge,
  without download-volume predictions, extra confirmation or remote completion
  claims. SCANNER/DEFENSE own supported provider limits.

#### Update local runtimes and verify security-update compatibility (2026-10-22)

- Verify the selected local Python/SQLite security update against ordinary,
  native/installed and cold Inventory dependencies without retuning budgets.
- Keep exact runtime/profile identity on each receipt and original failures;
  historical timing/custody evidence does not silently qualify a different
  interpreter. Later release servicing has its own completed Release record.

#### Repair bridge diagnostic composition receipts (2026-10-04)

- Include the seven pre-existing inventory commands in the optional installed
  bridge-event diagnostic's expected catalog. Generate positive test receipt
  names from real production composition, and reject missing, extra or duplicate
  names in either receipt catalog. Product commands and benchmark authority are
  unchanged.
- Reproduce the old refusal, pass 41 focused and 2,286 tools/interfaces tests,
  and complete the installed diagnostic with four valid sessions. Timing and
  custody acceptance remain separate from receipt compatibility.

#### Correct inventory lifecycle feedback (2026-10-02)

- Keep activity status separate from a view read, scan publication and current
  evidence. Preserve navigation/drafts through background updates and exact
  request/session adoption, Refresh and terminal release.
- Retain current UI facts on stale/failed responses; installed and ordinary
  witnesses cover truthful retained feedback without changing integrity policy.

#### Resolve reviewed open bugs (2026-10-01)

- Resolve the reviewed inventory, lifecycle and presentation defects at their
  owning seams with reproducing controls and component/installed verification.
- Preserve independent execution/integrity/ledger/audit results, current-root
  admission and exact original outcomes. BUGS retains causes, fixes, residuals
  and reopening context; unconfirmed observations remain unconfirmed.

#### Ratify proportional defense and root safety (2026-09-28 – 2026-09-29)

- Classify supported consequences/enforceability before selecting defense tiers;
  distinguish diagnostics from acceptance and retain named residual assumptions.
- Require current held-root attributes and fail-closed descendant observation,
  preserving local-hold/fallback limits and exact logical root corroboration.
  DEFENSE and component owners retain criteria; tests back supported seams.

#### Separate cold and live database admission (2026-09-27)

- Runtime database adoption now validates through a pinned SQLite connection
  and current SQL snapshot, so its own WAL/SHM activity does not look like
  incompatible cold drift. Standalone cold checks keep byte-preserving
  pair/schema/journal refusals; observed database-file drift receives one
  bounded retry, while only confirmed incompatibility receives reset advice.
  Reader lifetime, noncreating planning, recorder placement and retryable
  shutdown remain guarded. Native, installed Setup, ordinary and import checks
  passed with independent review.

#### Classify installed incidents and preserve truthful diagnostics (2026-09-25 – 2026-09-27)

- Separate native foreground/observer failures, unsupported conditions and
  demonstrated product defects. Bound diagnostics and retain original failure
  context without promoting a later passing retry into an earlier diagnosis.
- Preserve actual normal/forced shutdown, source/asset identities and exact
  installed endpoint scope. TESTS/BUGS retain unresolved conditions and triggers.

#### Preserve command outcomes and desktop recovery (2026-09-25 – 2026-09-26)

- Remove timed page-side mutation abandonment/replay. Recover the original
  native-owned outcome through bounded observation while keeping identity,
  duplicate protection, dependent Start/Close fences and explicit unavailable
  feedback. Genuine document replacement retires page authority but preserves
  admitted work and gives close/reopen and fresh-review guidance. Lifecycle
  and resource deadlines, process-loss limits and retryable shutdown remain.
  Ordinary, installed and import gates plus independent review passed; two
  earlier intermittent installed observations remain unexplained.

#### Preserve move detection across repeated renames (2026-09-25)

- Planning correspondence no longer treats retained inventory paths or link
  counts as current aliases. Fresh scans still reject hardlinks and duplicate
  identities; ambiguous correspondence is ineligible. Native rename/no-op
  convergence, repository history, ordinary and import checks passed without
  schema reset or history deletion.

#### Bound task inputs, custody and cross-layer truth (2026-08-26 – 2026-08-30)

- Bound external requests before presentation construction and maintain exact
  event/scalar/opaque-identity validation. Keep original command custody across
  uncertain delivery, settlement and task release without duplicate effects.
- Reconcile task/session/result owners and direct consumers under the import
  law. Preserve durable truth, capacity admission and controlled recovery;
  frozen historical evidence remains distinct from current runtime guarantees.

#### Establish the safety and evidence model (2026-07-30 – 2026-08-18)

- Establish supported assumptions, trust boundaries, hard walls, proportional
  tolerances and evidence authority. Root safety, guarded effects and honest
  durable/terminal results remain independently owned and tested.
- Separate named empirical profiles, calibration and holdout from current
  enforced limits; keep residual dispositions and reopen triggers explicit.
  DEFENSE owns policy, component docs own criteria and PERFORMANCE owns methods.

#### Harden development measurement tooling (2026-08-06 – 2026-08-18)

- Add safe owned workspaces, exact output manifests, deterministic generation,
  source-drift/readback checks, sidecar identity and atomic exclusive reports.
- Keep fake persistence/development commands separate from product surfaces;
  instrumentation and cache/null-hasher profiles remain explicit. Invalid,
  incomplete or cleanup-failed samples cannot publish favorable reports.

### M1 GUI

Stage 6 delivered the secured desktop host, process-live tasks, frozen Setup,
bounded Plan review/selection and execution, and live/retained result review.
Standalone Inventory adds integrity selection, controls and retained results.
Same-task Plan/Verify navigation adds first manual post-copy verification and
explicit ordinary fallback. Final lifecycle acceptance and beta packaging remain open.

#### Refine live execution and verification feedback (2026-11-06 – 2026-11-09)

- Restore Filters during linked verification, phase-specific headlines/counters,
  independent warning axes, retained current verification target and truthful
  copy/verify progress. Preserve control/recovery custody and actual result facts.
- Use icon-only controls with accessible names, compact ETA units and local
  Modified display. Keep Plan Again unavailable during execution/admission and
  let explicit navigation retain its foreground owner; installed gates pass.

#### Add the NamiSync app icon (2026-11-03)

- Add color, two-tone and mono SVG masters for the app icon: a two-sheet copy
  glyph whose front sheet is layered paper waves. The flat renders omit the teal
  wave, leaving negative space, and close the front sheet with a left-edge bar.
- Ship the masters as package data in `namisync/interfaces/branding/`, outside
  the web assets. The app does not load them yet; window, taskbar and installer
  icons remain later work.

#### Refine Inventory and Plan GUI feedback (2026-10-23 – 2026-11-01)

- Align task/status/table cards, path labels, column geometry, Details groups,
  badges and controls across Plan/Inventory. Keep full-path accessibility,
  stable focus/scroll, current result owners and non-color state cues.
- Preserve manual versus automatic Follow intent, anchored Details and
  filter/sort/selection scope. Refine Setup options, Settings navigation/footer,
  current task activity and terminal feedback without changing domain policy.
- Tune shared Fluent tokens/material/control states and icons with installed
  light/dark/forced-color and native checks. Exact visual contracts and named
  contrast/compositor qualifications remain in DESKTOP_UI.

#### Add explicit Setup defaults to Settings (2026-10-29)

- Present Setup defaults, Appearance and About cards in the existing scrollable
  Settings page. Save only changed options, including automatic execution
  verification, while existing task drafts and Plan again retain their choices.
- Preserve unsaved fields across navigation, serialize reads and saves, and
  offer current-default readback after an unconfirmed save without replaying it.
  Keep ADS unavailable and theme persistence independent.
- Keep the ordinary unsaved advisory in the footer's left column and Save
  defaults at the bottom right without changing the card height.

#### Add About license and open source notices (2026-10-29)

- Add separate License and Open source acknowledgements links with
  scrollable, selectable local text, a fixed Close action and shared modal motion.
- Use Windows AccentDark2/AccentLight3 text without underlines. Retain all seven
  Windows accent colors in the native appearance snapshot without changing
  existing accent-filled controls or forced-color behavior.
- Package the existing GPL and reviewed current Windows dependency/asset notices,
  including embedded JavaScript, native compatibility assemblies and Fluent
  assets. Retain source/version attribution without changing navigation or
  claiming final release-license closure.

#### Align Verify table interaction and action consequences (2026-10-15 – 2026-10-16)

- Align server-derived selection, row activation, menus, keyboard highlighting
  and context action targets between Plan and Verify while retaining exact scope.
- Preserve selected/hidden counts, stale-owner refusal, fresh confirmation and
  independent baseline/verify/rebaseline outcomes. Reconcile action labels and
  source/target/result Details without treating baseline creation as verification.
- Correct shared/native witnesses at their owning seams; keep failures and
  original input/focus/geometry guards. PRESENTATION/DESKTOP_UI own the contract.

#### Deliver M1-10 integrity controls and manual verification (2026-10-13 – 2026-10-14)

- Add complete server-owned file selection and confirmation-gated rebaseline,
  including eligible null-evidence files; baseline creation is not verification.
- Deliver standalone integrity controls, exact current request/session adoption,
  partial/live result handling and mounted Plan/Verify panes with original
  execution, automatic verification and ordinary results kept separate.
- Expose existing target ledger reads without inventing scan provenance; preserve
  Refresh/missing visibility, current mutation release and exact Close.
- Correct historical-stat, publication-backstop and foreground-owner defects;
  ordinary/import and all affected installed gates pass by dependency. The
  original exact-manual handoff was later superseded by ordinary copied-file
  Verify. No persisted hashes, terminal subset retry or schema redesign shipped.

#### Align desktop review surfaces and recovery (2026-10-05 – 2026-10-13)

- Use one two-axis viewport and sticky header for Plan/Inventory, preserving
  current-window limits, keyboard reveal, resizing and shared columns. The
  physical wheel/tilt report remains unresolved by browser controls.
- Show truthful Checking/Planning/Scanning shells before complete publication;
  preserve old review through uncertain Plan Again and original-command Check.
- Adopt compatible scroll responses, bound held navigation and directional
  prefetch to one read/current intent, and preserve anchored scroll/focus through
  discarded, hidden, resized and superseded requests.
- Align rootless rows, operation/move labels, selection/highlighting, Filter
  counts/menu focus, Details, controls and neutral/semantic styling. Keep
  server-owned hierarchy, full query scope and independent result axes.
- Repair counted-byte and table-loading observers without relaxing Unicode,
  ingress/custody or action assertions; preserve source/asset restoration.
  PERFORMANCE owns qualified latency/capture comparisons and unresolved controls.

#### Refine Plan refusal messages, move context and controls (2026-10-04)

- Show actionable Plan/preflight refusal without losing the immutable review;
  distinguish recoverable original-outcome observation from a new start.
- Clarify same-parent rename/casing versus cross-parent move and Move + update,
  preserve raw operation identity in Details and make supported risks visible.
- Align Plan search/filter/selection/context controls with server authority,
  native focus and complete query scope; component and installed checks pass.

#### Deliver M1-9 inventory review (2026-10-01 – 2026-10-02)

- Add bounded Inventory browsing, server hierarchy/search/facets/sibling sort,
  exact current evidence and on-demand Details, with keyboard/highlight/selection
  authority independent of execution and ledger facts.
- Add same-task Refresh and conditional missing-item acknowledge/restore,
  original-outcome recovery and truthful complete/partial publication. No hash
  or hidden execution policy follows a view read or visibility change.
- Ordinary/import and all installed obligations pass with source/receipt identity
  accounting. Later M1-10 supplies integrity controls; this checkpoint did not
  deliver terminal subset retry, new performance targets or release acceptance.

#### Mitigate the Advanced Color flyout halo (2026-09-24)

- The dark translucent flyout shadow halo was reproduced in DWM Advanced Color
  composition, including a raw Win32 probe; an 8-bit screenshot cannot prove
  it absent. Native appearance v3 follows the window display's state, and dark
  flyouts suppress CSS elevation shadows on Advanced Color displays. The
  underlying compositor behavior remains deferred. Focused, installed gallery,
  interface and import gates passed. The review captures were not retained;
  BUGS records how to reproduce the halo.

#### Complete M1-8 execution review and task recovery (2026-09-20 – 2026-09-24)

- Deliver bounded live/retained execution review with independent filesystem,
  verification, recording and audit facts, native controls and original-outcome
  recovery. Retain readable terminal truth through non-stopping degradation.
- Recognized capacity failure stops later admission after current settlement;
  recorder-only failure remains degradation. Preserve atomic publication, fresh
  preflight and exact busy Close/release. U-v2 supersedes earlier UI timings;
  terminal retry and durable task survival remain outside M1.

#### Deliver bounded Plan review, selection and execution (2026-09-14 – 2026-09-20)

- Deliver rootless bounded Plan review, search/category facets, sibling sorting,
  complete server-owned selection and exact destructive confirmation.
- Preserve immutable Plan/options, dependency-closed execution membership,
  current preflight/root authority and virtualized keyboard/focus behavior.
  Scale and installed gates pass on their recorded fixtures; retired criteria
  are not relabeled as passes or current-source timing guarantees.

#### Deliver Setup, task navigation and selective icons (2026-09-09 – 2026-09-14)

- Deliver process-live blank tasks, newest-first rail/navigation/Close, typed,
  picker and recent location starts, frozen per-task options and fresh Plan Again.
- Add serial best-effort pair composition and explicit creation results without
  a hidden global queue or lasting admission. Curate fixed local Fluent icons;
  keep accessible input, forced colors and source/license provenance.

#### Establish exact events and presentation semantics (2026-08-19 – 2026-08-25)

- Establish exact versioned progress/result facts, bounded publication and
  coherent selection/search/sort/window identities. Keep unreliable progress
  separate from reliable item/terminal custody and durable outcomes.
- Retain phase-aware truthful feedback, independent filesystem/integrity/
  recording/audit axes and current-owner stale refusal across adapters.

#### Secure the headed desktop foundation (2026-07-31 – 2026-08-18)

- Deliver the lazy GUI-subsystem launcher, per-user paths/logging, fixed desktop
  singleton, strict WebView2 host, same-origin inert assets and bounded bridge.
- Refuse missing prerequisites, off-origin/navigation/popup exposure and unsafe
  documents; preserve attach-before-start observation and ordered shutdown.
- Establish Fluent/material/theme/accessibility, local icon and clean-installed
  native witnesses. No browser fallback, domain policy in UI or durable tasks.

### M1 Features

Stages 1–5.5 delivered the headless reviewed-sync, inventory/integrity, history,
CLI, and reusable workflow product plus its development measurement tooling.

#### Add bounded durable history readback (2026-08-05 – 2026-08-06)

- Added windowed durable reliable-event history, bounded keyset detail pages,
  and incomplete-prefix recovery.
- Hardened replay and close behavior without allowing audit/history failure to
  rewrite sync truth.

#### Add scoped review trees and revisioned selection (2026-07-30)

- Added deterministic review trees, full/path/subtree inventory scopes, and
  folder-level operations.
- Added deselection provenance, dependency closure, authoritative selection
  re-derivation, risk previews, and retry-safe facade admission.

#### Establish M1 contracts and persistence boundaries (2026-07-24 – 2026-07-27)

- Made reviewed plans immutable at execution, separated semantic settings from
  cosmetic UI state, and added the XXH3 hashing seam.
- Established reset-only ledger v2/history v3 contracts and strict bridge/
  UI-state inputs.
- Removed persisted mapping-filter projections: filters stay immutable per-plan
  scan input while the ledger retains role-free inventory and mapping
  correspondence.

#### Complete headless integrity workflows, service, and CLI (2026-07-25)

- Added the bounded XXH3 copy pipeline, role-free inventory,
  baseline/verify/rebaseline, and optional post-copy verification.
- Completed the reusable service facade and typed CLI commands/results for
  sync, history, and integrity work.

## M0

M0 established the reusable headless reviewed-sync baseline and its explicit-
plan safety model.

### M0 Hardening

Filesystem and reporting edge cases were hardened without weakening explicit
review or guarded execution.

#### Make filename-form differences safe and reviewable (2026-07-20 – 2026-07-21)

- Made invalid raw names incomplete-scan evidence without aborting safe sibling
  work; case-only and unique NFC/NFD differences remain visible to reviewers.
- Kept filename-form advisories from suppressing ordinary update/no-op work and
  made review output show the prior target path for move, move-update, and
  recase operations.

#### Recover interrupted work and harden Windows finalization (2026-07-20)

- Made directory cleanup tolerate only same-run child-induced metadata churn
  while preserving replacement and nonempty-directory refusal.
- Corrected directory flush access, restored identity-less FAT-style cleanup
  where identity was never reviewed, and reclaimed only exact prior-run
  temporary files after preflight.

### M0 Features

The first milestone shipped reviewed one-way sync through reusable core,
runtime, persistence, workflow, and CLI layers.

#### Add safe-subset execution (2026-07-20)

- Quarantined blocked and dependent operations while allowing independent safe
  work; incomplete scans use an additive-only subset that withholds moves and
  deletions.
- Added itemized blocked/deferred results, history, and CLI partial-completion
  reporting.

#### Deliver reviewed-sync workflows and CLI (2026-07-19)

- Composed scan, deterministic plan, commitment validation, fresh preflight,
  execution, ledger recording, dispatcher custody, and independent history
  into the reusable workflow layer.
- Added the reviewed two-session `nami-sync sync` flow, read-only `history`
  browsing, real process entry points, and safe retry/admission fixes.

#### Establish the M0 backend foundation (2026-07-18)

- Added core session/event/evidence contracts; scanner, planner, preflight,
  guarded Windows executor, and standalone integrity-verifier primitives.
- Added bounded dispatcher custody/event fan-out plus WAL-backed ledger, typed
  repositories, and independent history persistence.
