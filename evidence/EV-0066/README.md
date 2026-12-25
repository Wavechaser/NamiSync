# Performance measurements kept from PERFORMANCE, 2026-11 to 2026-12

Diagnostics and dated observations, not acceptance. On 2026-12-25
[PERFORMANCE](../../docs/PERFORMANCE.md) was condensed to its methods and result
tables. The sections below held detail that no other record keeps in full, so
their text is kept here word for word from that document at `028b8df4`; only
relative links were changed to resolve from this folder. Bridge transport
custody is without its frozen v1 paragraphs, which stay in PERFORMANCE. "Above"
and "below" refer to the order of the old document. Each section states its own
date, revision, profile and limits. Several name scratch drivers and raw output in
`build/` that were not kept.

## Ledger v5 to v6 by phase — 2026-12-19

M2-B21 O2's diagnostic, not acceptance: [DATABASE](../../docs/DATABASE.md#migration) owns
the behaviour and M2-B21 O2b the startup notice it informs. Profile: Windows 11
Pro 10.0.26300, i7-13700K, 64 GiB RAM, WD_BLACK SN850X NVMe (NTFS), Python
3.15.2, SQLite 3.53.4, uncommitted O2 source on `409ec84c`.

Fixture: a one-off scratch generator (not a tool) built each ledger from the
frozen v5 statements and literal metadata, so it classifies as v5: one
mapping between two locations, N files each with a source and a target
inventory row (32-byte digests, full identity and attestation), one
correspondence row and one copy operation, beside a fresh History v9. N =
317,000 gives 423 MiB and N = 1,080,000 gives 1.41 GiB. Each run copies the
pristine pair to a fresh folder and runs the desktop's startup sequence
through `NamiSyncService` (classify, `upgrade_database_contracts`, classify),
the same five pair classifications `run_desktop` makes when it migrates.
Phases are timed by wrappers around the existing functions, installed in the
measuring process only; no product code changed. Three runs per size; medians
in seconds, total ranges in brackets.

| Phase | 423 MiB | 1.41 GiB | What it is |
| --- | ---: | ---: | --- |
| Source admission and counts | 1.88 | 6.39 | Host's classification 0.63 / 2.09, upgrade's cold and claimed classifications 1.22 / 4.20, exclusive open, classify, copied-backup check and row counts 0.03 / 0.09 |
| Backup copy | 0.59 | 2.04 | SQLite backup API into the temporary, including SQLite's own sync |
| Backup verification | 3.26 | 11.47 | Cut row, `integrity_check`, classification, row counts, cut check |
| Migration transaction | 0.13 | 0.49 | The two `CREATE INDEX` statements and the version row |
| Final verification | 3.68 | 12.99 | Runner's kept state twice 0.05 / 0.17, `integrity_check` and `foreign_key_check` 3.63 / 12.82, reader contract < 0.01 |
| Flush and publication | 0.11 | 0.12 | Backup `fsync` and rename < 0.01, COMMIT 0.11 / 0.12, closing checkpoint < 0.01 |
| Closing classifications | 1.89 | 6.84 | Upgrade's final classification and the host's after binding |
| Total elapsed | 11.52 [11.45–11.60] | 40.33 [40.20–40.58] | |

- The step itself is about 1% of the time. The backup's verification and the
  result's integrity and foreign-key checks (not timed apart) are about 60%;
  the five cold pair
  classifications, each of which reads and hashes every artifact
  (`_read_artifact`), about a third.
- The backup is the source's size; the WAL holds 7.3 MiB / 24.9 MiB after
  COMMIT, and the ledger grows by 7.2 MiB / 24.8 MiB of index pages.
- A separate run on rebuilt ledgers of the same sizes put an already
  current pair through the same three calls, three times each: 2.75 s /
  9.39 s in all, each call 0.91–0.92 s / 3.12–3.14 s. A ready desktop start
  makes only the first and last of them, so its two classifications take
  about 1.8 s / 6.3 s (the sum of those two measured calls; no GUI launch
  was timed).
- Cold cache was attempted by opening each file unbuffered before the run,
  but was not verified: a 256 MiB read after it ran at 3.3–3.6 GB/s, as fast
  as warm, and the totals (11.38 s, 39.91 s) match warm. These are warm-cache
  results. The large ledgers were deleted after the runs.

## Ready start with adoption — 2026-12-19

M2-B21 O2c's diagnostic, not acceptance: [DATABASE](../../docs/DATABASE.md#runtime-reader-ownership-and-admission-diagnostics)
owns the behaviour. Same profile as above, uncommitted O2c source on
`86ab959b`. Fixture: the same scratch generator at N = 317,000 and 1,080,000,
each ledger then migrated once to v6 (430 MiB and 1.43 GiB after the indexes),
beside a fresh History. A scratch script ran the desktop's ready-start database
calls through `NamiSyncService` three times per size, warm, with no GUI and no
file binding: before, on a base worktree at `86ab959b`, the host's two cold
classifications; after, a cold classification and `adopt_database_contracts`.
Each run then made the first database-touching commands: a plan's pair check
(`validate_database_contracts`), a ledger read (`mapping_ids_for_location`)
and a History read (`list_history`). Each run began with no sidecars. Medians
in seconds.

| Phase | 430 MiB before | after | 1.43 GiB before | after |
| --- | ---: | ---: | ---: | ---: |
| First classification | 0.96 | 0.96 | 3.38 | 3.36 |
| Second classification, or adoption | 0.96 | 0.65 | 3.39 | 2.14 |
| Ready start (database work) | 1.93 | 1.61 | 6.77 | 5.50 |
| First pair check | 0.96 | 0.00 | 3.39 | 0.00 |
| First ledger read | 0.65 | 0.01 | 2.26 | 0.01 |
| First History read | 0.01 | 0.01 | 0.01 | 0.01 |
| First commands | 1.62 | 0.02 | 5.66 | 0.02 |

- Full reads of the database mains (`_read_artifact`), counted by the host
  witness on an empty ready pair without sidecars: a ready start makes 12
  before (two classifications of three each per role) and 10 after (one
  classification, then two per owner); the first commands make 10 before
  (a classification, then one owner check each) and none after.
- The start saves less than a classification because each owner still makes
  its own cold check; most of the saving is the first commands'.

## Desktop launches — 2026-12-19

M2-B21 O2b-4's diagnostic, not acceptance: [INTERFACES](../../docs/INTERFACES.md) owns
the startup sequence. Same profile as above, product at `dba61e65`. Each launch
ran the real `run_desktop` with a real WebView2 window on a private desktop
under a kill-on-close job, with its own `LOCALAPPDATA`, scratch cwd and data
folder; a wrapper outside the repository timestamped window events, notice
writes, the gate's opening and the first `remembered_locations` or
`read_setup_options` from outside (the app's log records none of these). Time
zero is the parent's clock just before process creation. Ledgers from the same
generator at 425 MiB (318,600 rows) and 1.42 GiB (1,087,000 rows), upgraded to
v6 for the ready starts. "Sidecars present" is the state a real preceding
session left: 0-byte `-wal` and 32 KiB `-shm` beside both databases. One
discarded warm-up launch per scenario, then three; medians in seconds, warm.
Scripts and small outputs: `build\b21-o2b4\` (not retained).

| Start | Size | Window shown | Notice | Page open | First read |
| --- | --- | ---: | ---: | ---: | ---: |
| Ready, no sidecars | 425 MiB | 1.15 | 1.55 | 2.74 | 2.75 |
| Ready, no sidecars | 1.42 GiB | 1.15 | 1.58 | 6.60 | 6.61 |
| Ready, sidecars present | 425 MiB | 1.15 | 1.58 | 3.67 | 3.68 |
| Ready, sidecars present | 1.42 GiB | 1.15 | 1.56 | 9.66 | 9.66 |
| Upgrade v5 to v6 | 425 MiB | 1.17 | 1.59 | 12.91 | 12.91 |
| Upgrade v5 to v6 | 1.42 GiB | 1.15 | 1.59 | 41.26 | 41.26 |

- Ranges were within 0.2 s of each median except the 1.42 GiB ready start
  without sidecars (6.43–6.63 s) and its upgrade (41.08–41.35 s).
- Before the window, about 1.15 s at both sizes (Python start, imports,
  `create_window` about 0.95 s): the notice cannot cover it. The notice
  appears at document load, about 0.4 s after the window.
- Sidecars present add about 0.9 s and 3.1 s to a ready start: each cold
  check snapshots the whole main file. Cold classification took 1.14 s and
  3.46 s without sidecars and 1.63 s and 4.97 s with them; adoption 0.65 s
  and 2.19 s, then 1.09 s and 3.74 s.
- The first database reads finish within about 10 ms of the page opening.
- Longest single statuses at 1.42 GiB during an upgrade: "Checking the
  databases…" about 6 s before the backup, "Checking the backup…" 11.7 s,
  "Checking the updated ledger…" 13.3 s.

## History prune batches

M2-B3c O1 diagnostic on 2026-12-22, Windows x64, Python 3.15.2, SQLite
3.53.4, working tree at `43a749cf` with the v10 item-only marks. Record
40 finalized sync runs through the observer, each with 5,000 distinct
successful no-ops (32-digit hexadecimal item IDs starting at zero, path
`a`). On fresh copies of the closed History file, prune stage one and
sample the WAL file length after each batch commit, before compaction.

The largest sample in one pass per run limit was 134.39 MiB for 32 runs,
16.98 MiB for four, 8.57 MiB for two and 4.37 MiB for one. With the
[receipt budget](../../docs/DATABASE.md#maintenance-claim) and the 32-run limit
together, the same fixture took 40 batches and peaked at 4.37 MiB at
commit boundaries. These observations exclude transient and compaction space.

A separate scratch run, its fixture not recorded, removed 188,800 details in
3.1 s over 22 batches, the longest 0.7 s. That is why automatic pruning has no
time limit: a task start waits only for the current batch.

## Check, backup and restore in an open window — 2026-12-20

M2-B3b outcome 7's diagnostic, not acceptance: [DATABASE](../../docs/DATABASE.md#data-protection)
owns the behaviour. Profile: Windows 11 Pro 10.0.26300, i7-13700K, 64 GiB RAM,
Samsung 970 EVO Plus NVMe (NTFS), Python 3.15.2, SQLite 3.53.4, product at
`e99cd993`, warm cache, nothing else of this work running.

Fixture: a one-off scratch script filled a fresh v6 ledger with one mapping
between two locations, N files each with a source and a target inventory row
(full identity, 32-byte digest, attestation), one correspondence row and one
copy operation, beside an empty History. N = 317,000 gives 399 MiB and
1,080,000 gives 1.33 GiB. Each run copies the pristine pair to a fresh folder,
opens a `NamiSyncService` on it with both databases adopted, then times its
calls in this order: check, backup, ledger restore and History restore, both
from that backup. No window, no task. Three runs per size; medians in seconds,
ranges in brackets.

| Call | 399 MiB | 1.33 GiB |
| --- | ---: | ---: |
| Check | 4.39 [4.31–4.40] | 15.33 [15.05–15.49] |
| Backup of both | 6.25 [6.12–6.39] | 21.17 [21.14–21.23] |
| Ledger restore, its History record included | 22.20 [22.03–22.36] | 75.87 [74.82–76.56] |
| History restore, its History record included | 5.21 [5.09–5.71] | 17.67 [17.52–17.79] |

- A ledger restore passes the bridge's 35-second handler bound at roughly
  630 MiB (interpolated), so a close has to wait for it first.
- Restoring an empty History takes a time that follows the ledger's size, not
  History's.
- After the restores the folder holds four times the ledger: the ledger, a
  `-wal` as large as it, the backup and the pre-restore backup. The peak during
  a restore was not measured.
- Not measured: a hard disk, a cold cache, a large History, the command line.

## Forget review and commit — 2026-12-19

Editor's note, 2026-12-25: "as above" here and under Purge means the profile in
[EV-0065](../EV-0065/README.md) (WD_BLACK SN850X), not the Samsung drive of the
previous section.

M2-B3a O3's diagnostic, not acceptance: forget has no row ceiling (user
decision), and [DATABASE](../../docs/DATABASE.md#forget) owns its transaction. Profile
as above, product source the O3 working tree on `962252d0` (uncommitted),
warm cache (each review timed after one untimed review of the same copy);
the machine was not reserved. The cold run is below the table.

Fixture: the design consult's `scale_probe.py` builder (fresh v6 ledger, one
volume, three locations of 150,000 inventory rows each: source rows present
with full identity, 32-byte digest and attestation, target rows all missing
and acknowledged, a third unrelated; one mapping source to target with
150,000 correspondence pairs; 2,000 sync run rows naming both;
checkpointed, 242.7 MiB) and a fresh History. Each run copies it fresh,
times `LedgerRepository.review_location_forget` and then
`LocalWorkflowRuntime.commit_forget` (exclusive claim, History run opened
and finalized, the in-transaction digest, then the delete), and reads the
`-wal` size before the runtime closes. Three runs per side; ranges in
seconds.

| Location forgotten | Review | Commit | WAL after commit |
| --- | ---: | ---: | ---: |
| Target (150,000 missing rows, 150,000 pairs, 2,000 runs) | 1.00–1.01 | 4.47–4.59 | 60.2 MiB |
| Source (150,000 present rows, 150,000 pairs, 2,000 runs) | 1.19–1.21 | 4.68–4.92 | 71.8 MiB |

- Commit includes recomputing the digest (about the review's time) inside the
  write transaction; the rest is clearing the runs, the mappings' pair
  cascade, the rows' delete and History. Each run left the other 300,000 rows
  and no pairs. The scratch script is not kept.
- Cold, 2026-12-19, at `25704ff4`, same fixture on the NVMe profile, the
  machine otherwise idle, three runs a side: the ledger was evicted from the
  Windows file cache before each timed step (an unbuffered open; the median
  random 4 KiB read went from 3 to about 80 µs), and each step ran in a new
  process. Target: review 1.36–1.38 s, commit 4.40–4.48 s. Source: review
  1.58–1.60 s, commit 4.93–5.51 s. These include the runtime's History
  check, so they do not compare exactly with the table. Not measured on a
  hard disk.

## Purge review and commit — 2026-12-19

M2-B3a O4's diagnostic, not acceptance: purge has no row ceiling (user
decision), and [DATABASE](../../docs/DATABASE.md#purge) owns its transaction. Profile as
above, product source the O4 working tree (uncommitted) on `f4d613d1` (the
run's base was an earlier form of that commit since amended; they differ only
in docs), warm
cache (each review timed after one untimed review of the same copy); the
machine was not reserved, and no cold-cache run was made.

Fixture: forget's above (the consult's `scale_probe.py` builder, 242.7 MiB),
and a variant with the source location's 150,000 rows also marked missing and
acknowledged, so each eligible row is a pair's source side. Each run copies it
fresh, times `LedgerRepository.review_location_purge`, then
`LocalWorkflowRuntime.review_purge` and `commit_purge` (exclusive claim,
History run opened and finalized, the in-transaction digest and counts, the
delete with its pair cascade), and reads the `-wal` size after the commit
while a second connection holds it open. Three runs per side; ranges in
seconds.

| Location purged | Review | Commit | WAL after commit |
| --- | ---: | ---: | ---: |
| Target (150,000 rows, each a pair's target side) | 1.26–1.29 | 3.70–3.80 | 60.0 MiB |
| Source (150,000 rows, each a pair's source side) | 1.50–1.51 | 3.94–4.06 | 62.5 MiB |

- The review is the digest (about 0.2 s of reading) plus the two pair counts
  (about 0.3 s and 0.14 s through the v6 indexes) and Python's framing;
  commit repeats it inside the write transaction. Each run left the location,
  the other 300,000 rows and no pairs, with `foreign_key_check` empty.
- The consult's single-transaction purge (3.9 s) used a bare delete without
  the digest or History, so the two are not compared.

## Bridge transport custody

The [S15 diagnostics](../../docs/PERFORMANCE.md#s15-transport-diagnostics) describe current
observation timing and custody. The AB-8 diagnostic used the earlier
`next_events` response with a Python task snapshot. Its v5 page decoded
1–1,500 byte coordinates, checked item-free terminal facts and used
ordered ItemOutcome IDs as its independent browser witness. Its endpoint
and memory roots differ from those for current snapshots. Rate and ETA
remain product feedback based on monotonic sink samples.

The 2026-10-04 command-catalog repair run used archived product `5b62ee5` and
the corrected working-tree driver. `installed.json` ([EV-0007](../EV-0007/README.md))
records `status=complete`, `measurement_valid=true`, four valid sessions and
complete runtime diagnostics. `event_passed` and `passed` remain false; this
verifies receipt compatibility, not new timing, memory or custody acceptance.

The 2026-09-27 repair verification used archived product `639b2ea` and the
IR-BRIDGE working-tree driver. `bridge-full-final.json` ([EV-0005](../EV-0005/README.md))
records `status=complete`, `measurement_valid=true`, four valid sessions with
150 ordered reliable outcomes each, and no gaps or browser failures. Historical
`passed`/`event_passed` are false; this is endpoint completion, not new timing or
custody acceptance. The injected-report-failure receipt in the same directory
records an intentional rejection after five accepted batches, normal host exit,
the original error and report metadata, and a `raw_evidence` directory containing
failure/final milestones, authenticated samples and four unfinished producer
timing streams. Earlier failed receipts remain alongside the final evidence.

## Selection study — 2026-12-17

These Windows diagnostics compare the ordered drain at `75275191` (A)
with continuous host reduction and repeatable state reads (C). They inform
the [design decision](../../docs/BRIDGE.md#task-observation-protocol). They establish
neither installed stall frequency nor a release timing pass.

**Page stalls.** CPython 3.15.2, one run per cell. Pace two seconds of
successful copy ItemOutcomes at fixed intervals, distinct sequential
32-hex IDs, then emit Terminal with a completed record. Use EventHub
(replay 128, subscriber 64), SessionObserver, a synthetic dispatcher
record source and a sync-execution task with exact membership. Hold the
simulated page from time zero, then issue reads back to back with a
50 ms host wait. A uses TaskRegistry.drain with bridge byte admission
and requests recovery at first missed sequence, accepting a matching
leading Gap. C uses TaskRegistry.read_task_snapshot with the preceding
revision on the S15 working source (drain, task_snapshot and observer
Git blobs `42f26719`, `6e31e300`, `8f0c2b15`). Count missing IDs in
host live evidence before release. No ledger, real copy or WebView.

| Rate/s | Page delay | Other delay | Missing A / C | First Gap A / C | Reads A / C | Terminal emit to final read, ms A / C |
| ---: | ---: | --- | --- | --- | --- | --- |
| 360 | 0 | None | 0 / 0 of 720 | none / none | 69 / 721 | 1.85 / 0.30 |
| 360 | 1 s | None | 235 / 0 of 720 | 66 / none | 37 / 360 | 3.40 / 0.35 |
| 360 | 2 s | None | 655 / 0 of 720 | 66 / none | 3 / 1 | 38.42 / 2.42 |
| 1,000 | 2 s | None | 1,935 / 0 of 2,000 | 66 / none | 3 / 1 | 12.59 / 0.99 |
| 360 | 0 | Hold first observer offer 600 ms | 153 / 153 of 720 | 2 / 2 | 59 / 514 | 1.44 / 0.30 |

At two seconds A had captured 65 IDs when the full adapter queue
blocked observation. Subscriber ejection left a Gap. Recovery after
completion supplied the final record alone. The one-second case
recovered some tail while active. C retained all live IDs during page
stalls, exposed genuine observer loss and returned the same terminal
snapshot on reread. Immediate readers can issue many more requests under
C. Read counts exclude the terminal equality check. Timings are single
samples and include any remaining page delay.

**Host prototype.** At the baseline, initialize one registry task from
the drain test fixtures. Compare offer through byte-admitted read with
reducing each offer under the task condition and admitting just the
detached snapshot. Require the same display state apart from task ID.
Alternate A/C order after one warm-up pair. These are medians of 19
pairs in one Python process (seven for the maximum reliable event).
Byte counts are compact UTF-8 result JSON, encoded outside the timing.
Raw iteration values were not retained.

| Payload | Offer plus read, µs A / C | Result bytes A / C |
| --- | --- | --- |
| Control | 181 / 68 | |
| 64 ordinary outcomes | 6,135 / 894 | 37,340 / 699 |
| Terminal and record | 376 / 134 | |
| Failed record, five recording issues and three phase details of 1,024 escaped characters each | 473 / 227 | 101,226 / 50,740 |
| 1 MiB reliable event and control | 609 / 89 | |

For 64 outcomes the offer alone rose from 56 to 840 µs. Process CPU
for 300 batches of the same 64 facts with advancing sequences was
1,766 / 266 ms. For 1,000 batches of 25 Progress updates plus one
control it was 328 / 484 ms. C pays to reduce intermediate Progress
that A could discard in the adapter.

**Browser prototype.** Use the drain-manager Node 24.22.1 harness
to resolve a synthetic native response through validation to the
terminal callback. Two fresh processes per design in A/C/C/A order,
50 warm-ups then 300 samples per payload. For a final record alone,
process medians ranged from 22.9–23.0 µs (A) and 9.6–9.9 µs (C),
1,906 / 1,205 ASCII JSON bytes. With 63 preceding state changes,
medians were 63.3–68.6 and 8.1–8.4 µs, 14,623 / 1,206 bytes.
The prototype included an extra item revision. Only aggregate timings
survived. This excludes native scheduling, rendering and release.

## Batched snapshot reads — 2026-12-18

A diagnostic of reads during a real copy. Copy 1,000 files of 4 KiB in ten
directories (1,010 operations) on the reference machine through the service,
task registry and bridge, with durable recording and Verify off. A simulated
page reads back to back on a new thread per call, adds one acknowledgement
thread and waits 1 ms. One fresh process per run, eight runs per variant in
rotated order. Medians below. No WebView, rendering or native marshalling.

| Variant | Reads | Reads/s | Host CPU, s | Copy, ms/file (range) |
| --- | ---: | ---: | ---: | --- |
| Event drain, `75275191` | 237 | 30 | 4.35 | 8.09 (7.38–8.34) |
| Snapshots, `b2fd852a` | 1,066 | 129 | 4.69 | 8.27 (7.28–8.84) |
| Snapshots with the 25 ms hold | 221 | 29 | 4.02 | 7.59 (7.20–8.38) |
| No page | 0 | 0 | 3.98 | 7.85 (7.14–9.73) |

Every run kept all 1,010 results without a Gap. Copy-time ranges overlap,
so this supports fewer reads and less host CPU, not faster copying. An
earlier WebView comparison of the same 25 ms window is in `5c7e40cd`.

## BR-G-42 renewal with batching — 2026-12-18

The same method, budgets and statistics on the source with the 25 ms hold.
[EV-0063](../EV-0063/README.md) passed both cases at `d221bc78`.
All 20 sessions completed without gaps. An earlier collection that day
failed on lost memory evidence, not latency, and was repeated whole after
the sampler fix ([BUG-0433](../../docs/BUGS.md#bug-0433)).

| Worst child p95 / maximum, ms | Before the hold, `ba9815d` | With it |
| --- | ---: | ---: |
| Reliable and terminal | 6 / 135 | 46 / 128 |
| Progress | 6 / 20 | 45 / 73 |

Record end to display peaked at 26 ms. History summary peaked at 1.671 s.
Item and event pages measured 18.02/19.75 and 18.02/20.22 ms p95/maximum.

The p95 rose by about 40 ms, more than the 25 ms hold. The rest is likely
mostly the Windows timer tick of about 15.6 ms, which delays a timed wait
past its deadline. In 300 separate Python condition waits per length on
the same machine:

| Requested wait, ms | Median, ms | p95, ms |
| ---: | ---: | ---: |
| 5 | 13.0 | 19.3 |
| 10 | 15.9 | 24.2 |
| 25 | 30.1 | 39.4 |

By inference, a 5 or 10 ms hold would give a p95 of about 25 to 30 ms.
The user kept 25 ms: the difference would not be noticeable in use, and
other overhead is larger.

## R4 candidate resource schedule on `1f632b13` — 2026-11-10

**Artifact.** `build/m1-r4-20261109/package/NamiSync-windows-x64-dev.zip`,
SHA-256 `58429fa854c3161cd5e43bffeaedda05fc6373541430ece369009af40547478f`,
built by that folder's `build_package.ps1` (same hash-locked recipe and offline
downloads as R2) from clean `1f632b13`. The final R4 candidate `3ece185f`
changes only a test driver; its package has identical wheel members and
executable payloads ([M1 register](../../docs/obsolete/M1_REGISTER.md#m1-release--authorized-2026-11-04), "R4 candidate run"), so these results
apply to it unchanged. The collector, corpus, host and frozen
17-run schedule are those of the [`733f0cb1` study](#historical-resource-comparisons).
The runs took about 4.4 hours (00:32–04:55 local) with the machine otherwise
quiet. All 17 runs completed (`soak.log` ends `exit 0`). All 306 mirror checks
matched, and every app exited 0 with no remaining processes, unlike the
overnight slow closes on `733f0cb1`. `soak-validation.json` reports
FAIL; as before, that verdict is informational. On 2026-11-10 the user accepted
these results for SH-G-15, including the peak and soak-growth observations below.

| Profile (runs) | Peak, whole app | Settled after close | `733f0cb1` peak / settled |
| --- | ---: | ---: | ---: |
| Startup (3 plain, 3 DevTools) | 338–343 MiB | 334–338 MiB (plain) | 341–354 / 335–350 |
| 10,000 × 32 B (3) | 964–1,111 MiB | 501–558 MiB | 1,101–1,224 / 527–540 |
| 100,000 × 32 B (3) | 2,316–2,404 MiB | 719–726 MiB | 3,298–3,674 / 689–793 |
| Payload (1) | 440 MiB | 418 MiB | 428 / 404 |
| Soak, 100 cycles (3) | 607–618 MiB | 458–552 MiB per cycle | 605–620 / 510–536 |
| 10k task open, idle 60 min (1) | 995 MiB | 536 MiB | 1,086 / 522 |

Startup idle CPU was 0.13–0.40%; DevTools added 2.8 MiB settled. Against the
historical yardsticks, startup, closed memory, payload, the 10k profiles and
the open-task idle (+0.015 MiB/10 min) are inside. The validator reports three
failing predicates across two measured topics (seven failed run/predicate pairs):

- **100k execution peak**: 2,316–2,404 MiB exceeds the 2,048 MiB yardstick but is about 1 GiB
  below `733f0cb1`, consistent with the Plan Follow and DOM reconciliation
  work since then. 10k peaks also fell (964–1,111 versus 1,101–1,224 MiB).
- **Soak growth**: whole-app post-close slopes over cycles 21–100 are +0.35,
  +0.28 and +0.31 MiB/cycle (yardstick 0.2); soak-01's first/last shift is
  26.629 MiB against 20, a separate failed predicate. By role the renderer contributes +0.20–0.22 MiB/cycle,
  matching `733f0cb1`'s +0.19–0.20; host +0.03–0.07, GPU +0.03–0.08, others
  flat. Handle slopes are +0.9, −1.1 and −2.5 per cycle; GUI objects move
  by at most one. The renderer trend is unchanged; the whole-app difference
  comes from GPU/host variance, not a new growth source.

Raw samples, events, fixtures and per-run results live under `soak/`; the
validator report is `soak-validation.json`.

## Historical resource comparisons

| Study | 10k peak / settled, MiB | 100k peak / settled, MiB | Scope and limitation |
| --- | --- | --- | --- |
| `b6a4fefe`, WebView2 156 | 950–976 / 826–842 | 2,365–2,557 / 1,999–2,126 | Full 17-run invocation; exact mirrors and normal exits; informational yardstick verdict. |
| `733f0cb1`, WebView2 157 | 1,101–1,224 / 527–540 | 3,298–3,674 / 689–793 | Same schedule; lower settled memory, higher execution allocation; runtime/product both changed. |
| R4 `1f632b13` / `3ece185f` | 964–1,111 / 501–558 | 2,316–2,404 / 719–726 | User accepts measured schedule; raw failed predicates retained above. |

[EV-0033](../EV-0033/README.md) keeps both schedules' package/tool
identities and failure records (each run's checks, failed predicates and
invalid runs); the original samples were not retained. The first schedule's soak slopes were
+0.14/−0.02/+0.30 MiB per cycle; the second +0.28/+0.27/+0.17. Those figures
describe renderer sawtooth and modest host/GPU contributions, not universal
graph-release or leak conclusions. Handle plateaus must not be relabeled
unbounded growth. The later R4 failed slope/shift predicates remain separate.

Matched runtime-157 package/source controls localized the 10k execution peak
step to `323b5377`'s verification Follow target: row/window churn continued
through verification. Deep-copy removal and idle collection were cleared by
the controls; explicit-only rechaining did not lower the peak. The analogous
100k mechanism was a hypothesis, not measured attribution. Subsequent Plan row
reuse/cadence studies address this churn without changing verification scope.

Five overnight `733f0cb1` closes left browser/crashpad processes past grace;
the owned Job terminated them. Normal matched old/new package, source and bare
pywebview controls later closed cleanly. Coincident Office update/restart state
was not a demonstrated cause; no product close change followed that observation.
These exits must not be pooled with normal empty-Job closes. Early build-d
startup-only and input-control failures stayed partial diagnostics with their
native-input provenance limits. Their old proposed workload matrix was not
completed retrospectively; early manual waits/UIA failures are observer history.

## Multi-task, copy and verification attribution

On `b6a4fefe`, six open 10k tasks (four executed, two Plan-only) used 1,260 MiB,
not the approximately 2.4 GiB predicted by adding isolated task deltas. Forced
GC left 764 MiB; closing all left 660 MiB, with about 285 MiB in the host.
Renderer garbage was reused, while host high-water retention followed prior
peak use. Same-volume work was serialized by admission: a concurrent Plan took
87 seconds rather than its normal five. Disjoint-volume concurrent executions
were not measured. Evidence: the multi-task result, host timers and top profile
frames and allocators in [EV-0033](../EV-0033/README.md).

Source-service timers on the same 10k corpus found about 43.5 seconds in Execute
and 52.8 in Verify. Freshly written files' first data opens cost 3.3–3.7 ms;
second opens 0.03–0.07 ms, insensitive to buffered/unbuffered flags in the probe.
Defender was enabled but no provider trace isolated the cause. GIL-releasing
calls are overweighted by the stack sampler; use it for paths, not shares.

## Post-allocation reclamation probes — 2026-11-07

V8/allocator/working-set diagnostics use distinct mechanisms and endpoints.
Forced collection demonstrates collectability at measured fixture sizes, not
automatic timely collection or universal leak freedom. Native Low-memory target
and browser GC were separately observed with Normal restoration, exact mirrors
and normal shutdown. The shipped backend-idle collection gate remains bounded
maintenance with admission waiting; new phase/owner/input retires stale intent.

## Backend-idle renderer collection — 2026-11-07

Idle collection is a host-owned Windows maintenance operation, separate from
task mutation and rate/ETA. The renderer stays responsive and active workflow
work is excluded. Subsequent admission waiting closes the maintenance/start
seam without imposing an execute-time heap policy. Historical controls distinguish
the live collector from no-op variants; resource effects must use the recorded
product/runtime pairing.

## Visible Plan refresh during Follow — 2026-11-06

Visible Plan refresh and first-open/recording diagnostics motivated later row
reuse and cadence work. The early timed variants are historical observations,
not shipped 200 ms collection or a durable-batching design. Later matched
comparisons and current PRESENTATION/BRIDGE behavior supersede their tentative
remedy instructions; original raw measurements retain their endpoints.

## Planning and table history

| Family | Conclusion and retained limitation | Evidence |
| --- | --- | --- |
| LS1 / PO1–PO5 | Filesystem observation and lexical derivation dominate some real-tree starts; no backend speed claim from table-loading timing. NOOP direct checks omitted during review only; later PO4 accepts observation timing/logical spelling explicitly. | [EV-0027](../EV-0027/README.md) and [EV-0020](../EV-0020/README.md); PREFLIGHT owns final policy. |
| Handle-relative compatibility | Real native profile/candidate controls bound compatibility; no plan executed in final-profile observation. | Final-profile report and analysis in [EV-0020](../EV-0020/README.md); no blanket guard replacement. |
| AX1 axis switching | 80 valid installed browser wheel trials did not reproduce the physical lock; Windows input stopped before ownership admission. | Original physical-device report unresolved; source/control/geometry differences are not a product diagnosis. |
| BC1 byte counting | Corrected capture-scope observer avoids per-consume overhead; canonical 4,096-character chunk counter preserves exact Unicode/byte refusal and ordering. | [EV-0008](../EV-0008/README.md); old observer overstates capture cost by an uncalibrated amount. |
| BC2–5 / SW | Remaining capture/row-field/DOM/scroll stages were investigated without treating different Plan/Inventory endpoints as equivalent. | Correctness and per-stage summaries survive in [EV-0008](../EV-0008/README.md) and [EV-0036](../EV-0036/README.md); raw intervals were not retained. Partial controls do not authorize speculative payload or renderer redesign. |
| Continuous-scroll adoption / SN2 | Bounded compatible response adoption and directional prefetch retain one outstanding read, current owner and exact keyboard target. | [EV-0036](../EV-0036/README.md), [EV-0035](../EV-0035/README.md) (per-workload statistics, not frame vectors); no artificial-delay performance evidence. |
| GUI-C5 coalescing/keyboard | Installed six-child before/after method retains fixture/actions, full coverage, asset restoration and request accounting. | Method summary and reviews in [EV-0019](../EV-0019/README.md); baseline/variants remain diagnostic, not a new SLO. |
| GUI-C5 against v0.1.0 / Down-hold | Table loading is unchanged in mechanism since v0.1.0. Held-arrow paint starvation (present since v0.1.0) and Inventory's lost presses end at `9bb5028c`, which adds one Details read per step. | [EV-0050](../EV-0050/README.md) (statistics and event change points, not frame vectors); synthetic keys only. See the dated summary below. |

PO3/PO5's two 8,000-file mixes used one excluded warmup, three fresh-process
light samples and one separately counted sample per mix; 90% and 10% NOOP
fixtures were checked before/after. No plan executed. Small source-run samples,
warm filesystem and uncontrolled power/background limit generalization;
remote/cold/deep-tree and installed release behavior were not measured there.
PO4's native controls did not provision cloud placeholders or a short alias.
Its original pause followed two demonstrated observation differences: omitted
candidate resolution could lose an extra escape refusal after a missing
intermediate, and a leaf appearing after admission could be seen by one final
stat instead of earlier absence. Later explicit acceptance is scoped by
PREFLIGHT/DEFENSE to confirmed logical spelling and observation timing, never
to mutation or omission of independent effect guards. Original failures and
that disposition remain distinct.

Old fixed 40 ms jump / 100 ms burst suggestions remain hypotheses, not criteria.
BC/scroll results may report gesture-to-coverage, first/last-input spans,
uncovered paint opportunities and full settlement separately; compositor
presentation is not measured. Different sampled frame populations, nested
durations and independent process clocks cannot be summed or subtracted into a
new latency. Intermediate starved/canceled/failed responses remain failures;
later success does not establish their earlier suspected cause.

## Cancel to custody release — 2026-12-23

M2-B10a repeats M2-A2's method
([EV-0040](../EV-0040/README.md), `stop-latency/`) on the working tree
that added the planner's cancellation checks, on CPython 3.15.2 on the reference
machine. It is diagnostic: it sets no bound.

- **Method.** The unchanged A2 harness starts a session through the service,
  cancels it after a chosen delay and times, from the cancel call, when another
  thread acquires the volume's named mutex. Delays spread over 5–80% of the phase.
- **Fixture.** Its seeded trees on F: (NTFS, NVMe): 100k source and 30k target
  files of 0–512 bytes, metadata cached. A2 ran the same tree sizes on CPython
  3.13.17 on a loaded machine. Neither run measured a cold scan of a sleeping disk.
- **Samples.** 30 per case after one warm-up each; nearest-rank p95. Custody was
  held before every cancel and every session ended canceled.

Milliseconds from cancel to custody release, p50 / p95 / max:

| Stopped during | A2 | B10a |
| --- | --- | --- |
| Inventory scan | 3.6 / 8.4 / 12.6 | 4.8 / 22.4 / 25.1 |
| Plan source scan | 3.8 / 7.6 / 7.7 | 6.5 / 19.4 / 21.4 |
| Plan target scan | 11.1 / 12.8 / 23.3 | 13.8 / 30.1 / 34.3 |
| Planning (1.4–22.5 s after the scans) | never canceled | 61 / 1,351 / 1,762 |

The scan code did not change; its slower tail is unexplained variation between the
two runs. Twelve more stops at 24–31 s, near the end of planning, gave ten
canceled sessions (at most 1,942 ms) and two that had already completed. The long
waits fall in the uninterrupted steps [PLANNER](../../docs/PLANNER.md#cancellation) names,
which grow with the plan. A separate trace of whole disjoint and no-op plans found
their longest stretch without a check in the fingerprint: at most 2.0 s at 100k
source files, and 0.5 s at 30k. Those are the shapes measured, not a maximum: plans
with many removals or renames can wait longer in the workflow's preflight judgment
(2.7 s was observed for 90k removals).

The checks cost nothing measurable. Medians of `plan()` / adoption in seconds,
before → after with one identical fingerprint per case: disjoint 30k 5.02/2.44 →
5.22/2.51 and 100k 15.95/7.57 → 15.46/7.46; no-op 30k 5.12/1.99 → 5.40/2.08;
rename 10k 0.83/0.36 → 0.86/0.36, over 4–6 fresh processes each. The changes run
from −3% to +5.5% in both directions, within the variation between runs.

## Many sessions ending together — 2026-12-24

M2-B10c measured the page when 127 sessions end at once, on `2f28275e` with the
paced releases of [BRIDGE](../../docs/BRIDGE.md#small-asynchronous-native-commands). Every
figure is an observation on the reference machine; none is a limit.

- **Method.** A real window lists 127 one-file inventory tasks on one volume, the
  first scan held at a gate and the rest waiting. A scratch operation in the
  child process, not in the product, cancels all of them at once. Page reads
  every 10 ms count the cards offering Retry updates or Check outcome, and the
  host counts its calls. In some runs the page also sends one Resume all and one
  task list every 50 ms, to time commands during the burst.
- **Samples.** One window per run. Fourteen runs with eight releases open, ten of
  the same code plus an untriggered change (below), ten with two open, and one of
  the code before. Then twelve of the final code, on `d8e253a3` with its
  `Dispatcher.cancel_all`; in two of them the child refused the first 60 release
  requests as busy. Other work ran on the machine during some of the earlier runs.

| Releases open | Runs | Runs with a refused release | Setup reads that failed | Last release answered after the cancel |
| --- | --- | --- | --- | --- |
| no pace (before) | 1 | 1 (40 tasks) | 13 | 1.4 s |
| 8 | 24 | 3 (4, 3 and 1 tasks) | 0 | 1.5–2.1 s |
| 2 | 10 | 0 | 0 | 2.8–3.7 s |
| 8, busy ones sent again (final) | 10 | 0 | 0 | 1.6–1.8 s |
| the same, 60 requests refused by the child | 2 | 2 (60 requests each) | 0 | 1.9–2.0 s |

- **Why eight releases were refused.** The host, not the page, refused them, as
  `bridge_busy`. Its 144 positions were all taken in every run, and 5–32 polls
  per run were refused and read again by themselves. At one refusal they were
  held by 96 running polls, 41 answered and acknowledged polls whose native
  thread had not exited yet, and 7 others. Ten runs without a refusal do not show
  that two open releases avoid it.
- **Acceptance.** In all twelve final runs no task needed Retry, the host ran 127
  releases for 127 sessions and every Setup read succeeded. The ten without
  injected refusals had none of their own, so only the injected ones exercise
  sending a release again.
- **Untriggered change.** Ten of the runs with eight open would have sent a
  release refused as busy again after 100 ms. No release was refused in them, so
  they say nothing about that change and count as runs with eight open.
- **Stalled releases.** With three releases held by the host, those three tasks
  alone offered Check outcome after five seconds, and the other 124 had settled.
  All three settled when the host answered.
- **Folders.** In the final runs a card named its folders 0.5–0.6 s (median) and at
  most 1.2 s after it showed its end, since its Setup read follows its release;
  with 60 requests refused, 0.8 s and 1.5 s.
- **Commands during the burst.** Over eight earlier runs the slowest Resume all took
  249–378 ms and the slowest task list 187–307 ms, with a median of 7–8 ms. The
  host refused one Resume all as busy in three of those runs. Over five final runs
  Resume all took at most 246–303 ms with a median of 8 ms, and one Resume all and
  one task list were refused in two of them.
- **One task.** From the card's canceled title to an enabled button on the task's
  page, five windows each: Retry 19–21 ms before and after; Edit setup 3–4 ms
  before and 19–20 ms after, since its Setup read now follows the release.
- **Redraw with a page open.** The runs above had one of the ending scans open.
  Most other pages were slower, because each render laid the page out again.
  A separate probe confirmed Stop all on 123 pending scans and timed the last
  release answered, one window per run, with no other test process running.
  At `dc33b9a0` a small Plan took 13.3 and 13.0 s; with the changes of
  `1aad06b9` to `2e54be3d` it took 2.2 and 2.3 s, and a scan 1.7 s. An earlier
  series on `aa2074b6` gave 9.3–9.6 s for a small Plan, 13.6–13.8 s for one of
  5,000 files, 14.1 s for Setup, 10.1 s for Inventory and 1.9–2.2 s for a scan.
  The host was not the cause: its 123 release handlers took about 0.5 s together.

## Current-source BR-G-42 diagnostics — 2026-11-09

Diagnostics at `ddf1afe9` stayed within the historical targets for bridge events,
Plan, execution UI and History. The selected execution-UI driver was realigned
to typed replies/task identity, and Inventory keyboard setup now waits for
authoritative highlight adoption. Source/fixture changes invalidate affected
observations; original frozen contracts are not rewritten. Ratified CPython
3.13.17 precedes the later serviced R3 renewal above. These Plan/UI numbers are
advisory under DEFENSE rather than revived release gates.
