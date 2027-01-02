# M3 Proposal

This is the index of outcomes proposed for M3, not an implementation plan.
[FEATURES](FEATURES.md) owns product behavior and accepted future boundaries,
[ARCHITECTURE](ARCHITECTURE.md#m3--scale-and-new-workflows) owns M3 direction
and [M2_PLAN](M2_PLAN.md) remains the active register. Listing an outcome does
not activate implementation or change current limits. "(user)" marks a user
decision; everything else is a suggestion.

## New Outcomes

Discussed with the user on 2027-01-02.

- **Source checksum check.** An option beside Verify execution (user), off by default like it. Copying already hashes every byte it reads, so compare that with the source's recorded checksum without reading again. When the size and date still match the record but the checksum does not, do not publish: remove the temporary file, leave the target untouched and mark the source Mismatch. Leave no renamed copies behind (user). To copy the file anyway, turn the option off or Rebaseline the source. With the option on, also save a checksum for source files that have none (user); today a copy records one only for its target. Later copies may refresh only checksums that a copy saved. A match does not count as Verified, because a buffered read may not come from the drive.
- **Backup record.** Keep one `.namisync` folder at the drive root (user), with one readable text file (JSONL) per backup folder, so another host can find, check or restore every backup on the drive without the original database. Records in each sync folder would scatter, and a later sync of a parent folder could copy or trash them. Each file names its volume, real path, writer and format, lists each folder and file with size, dates, file identity, checksum and last verification, and ends with a count and its own checksum. Leave out pairings and History, which mean little elsewhere. The checksum catches a half-written or damaged file; tampering stays outside the [defense model](DEFENSE.md) (user). The folder lies outside the sync root, so name it as an [owned location](DEFENSE.md#12-hard-walls-under-the-supported-baseline) and write nothing else there. The exact contents stay open until M3 starts (user); [M2-R2](M2_PLAN.md#release) would reserve only the folder.
- **Automatic record updates.** Creating the first record is the user's choice, in Setup or from Inventory. From then on the record itself is the setting: a sync into that folder, Baseline, Rebaseline and Verify update it when the task ends, without asking (user). Compare the record with the ledger after any linked Verify and write only if they differ, so a sync with nothing to copy can still repair a record that fell behind. Refresh leaves it alone. A mismatch keeps the old checksum, so another host finds it too. Plan review and the Inventory page say that the record will be updated, since Inventory otherwise only reads the folder. A failed update keeps the previous record and is reported without failing the task. A sync updates only its target's record. No task replaces a record that its own ledger neither wrote nor imported, or checksums known only to another host would be lost.
- **Record import.** Offer the records found at the drive root, and let the user pick a record file or its folder when a backup was copied or renamed. After a fresh scan, match the record by path, size and date, and by file identity on the same volume. Matching files take the checksum as imported and unverified. Files that are gone show as Missing, changed files as Modified, and a different checksum already in the ledger is reported and kept. Ordinary Verify then checks the drive, and ordinary Sync restores from it. This extends [checksum adoption](DATABASE.md#checksum-adoption) and needs a new evidence format version. Treat the file as bounded external input under [BRIDGE](BRIDGE.md)'s ingress contract. If its own checksum fails, warn and import only the lines that can be read.
- **Overlapped finishing.** Copy the next file while earlier ones finish, and let the finisher take every file that is waiting, so slow drives form batches by themselves. This replaces M2's [small-file copy batching](M2_PLAN.md#specified-ride-alongs). Each file still reaches the drive before its name does, and its name before the ledger. Limit it to new copies, with updates, moves, trash and deletes waiting until the finisher is empty, and bound the waiting files by count and bytes. Settlement, pause, cancellation, crash recovery and any new settlement baseline are left to the M3 design (user). Overlap alone raised throughput in the real executor; the self-batching form has only been tried with raw file calls. [PERFORMANCE](PERFORMANCE.md#copy-finishing--2027-01-02) owns the measurements.

## Carried From M2

Suggested homes for what M2 leaves open. [M2_PLAN](M2_PLAN.md#unowned),
its [ride-alongs](M2_PLAN.md#specified-ride-alongs) or [BUGS](BUGS.md) keeps
each record until an accepted M3 row takes it over.

- **Mismatch follow-up.** Design with the source checksum check: the promised location badge and what acknowledging a mismatch means, clearing a mismatch after its file was deleted or moved ([BUG-0483](BUGS.md#bug-0483)), and [Repair Guidance](FEATURES.md#verifier).
- **Verify-only batches.** Check several backup folders from one Setup. Design with record import.
- **Unbuffered source reads.** Still needs a measured cold-source gain. The source checksum check adds a reason: a match read from the drive could count as Verified.
- **Callback audits.** Review the workflow's repeated execution checks with overlapped finishing, which changes what they reconcile.
- **Schema and plan cleanup.** Take the deferred schema deletions with the next ledger or evidence format change, so users migrate once. Consider plan adoption removal at the same time.
- **Specific I/O errors.** Give filesystem failures typed causes, and use them for the raw error texts in [BUG-0365](BUGS.md#bug-0365), [BUG-0475](BUGS.md#bug-0475) and [BUG-0476](BUGS.md#bug-0476).
- **Command-result retention.** Free settled Inventory command entries before a task closes. All tasks still share 48.
- **Session cleanup.** Let users remove NamiSync's own temporary files and trash. Design with [trash retention and Undo From Trash](FEATURES.md#data-protection).
- **Replacing a run.** Replace a paused run, or a commitment that never started, in one step.
- **Places and volumes.** Recent locations, location ids for History paths and the current drive letter in Locations all need one answer to how a folder is found again.
- **Restore in the desktop.** Offer a restore when a damaged database prevents startup, let finished Inventory tasks stay open during a ledger restore, and list the maintenance backups in `namisync check`.
- **Easier exclusions.** Exclude a file, a folder or similar files from a row menu, with a preview.
- **Drive-type awareness.** Keep the scan notice, time estimates and unknown-disk advisory. Overlapped finishing should not need to know the drive type.
- **Move-aware Inventory.** Decide how much Inventory should know about renamed files.
- **Desktop refinements.** Update a preset in place, continuous History scrolling, the progress chart, long paths cut at the end, selecting several rail tasks, selection edits kept across a restart, what a canceled check owes, Browse input handling, Follow's landing rate and native overlay scrollbars.
- **Consolidation.** Revisit the stale-scope API, maintenance replies, desktop transport and browser read retries when other work touches them.

## Not Proposed

- **Verification open lookahead.** The [M2 probe](PERFORMANCE.md#segment-o-design-diagnostics) showed little gain.
- **Scheduling, MCP adapter and hydration-proof scanning.** These stay postponed in [M2_PLAN](M2_PLAN.md#ride-alongs-and-later).
- **Accepted directions.** Ingest, incremental scanning, replay and other unrealized outcomes in [FEATURES](FEATURES.md) keep their status and are not repeated here.
