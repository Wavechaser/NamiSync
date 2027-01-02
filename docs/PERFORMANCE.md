# Performance measurement methods and observations

This document owns measurement fixtures/profiles, scaling axes, aggregation,
commands, provenance and qualified results. [DEFENSE](DEFENSE.md#7-quantitative-evidence-and-measurement-authority)
owns evidence authority; PRESENTATION, BRIDGE, HISTORY and INTERFACES own their
behavior and acceptance criteria. Optional Plan/UI timing and representation
memory are developer observations, separate from enforced bounds, counted work,
Inventory cold construction, custody and release resources.

Methods precede results. Historical observations certify their recorded inputs,
not the current checkout. The pre-compaction narrative is in Git at `f80773b5`;
the compaction's disposition totals, checks and review are
[EV-0002](../evidence/EV-0002/README.md).
Dated results keep their headline figures, qualifications and the conclusions
that still constrain a change here; fuller detail is in the linked record.
Condensing a study does not turn an incomplete receipt into a pass or discard
its runtime, observer, source or workload qualifications. Measurement output is
kept or promoted under the
[retention policy](procedures/CLOSEOUT.md#evidence-retention).

## Segment O comparisons

Use the Windows x64 [reference machine](#reference-profile-and-collection)
and project interpreter with local F: fixtures, without WebView2 except O41. O6
uses the ordinary suite and temporary volumes specified below. For the
O1–O3 and O7 product timings compare
the preceding product (A) and candidate (B) in six fresh processes per
workload, ABBAAB. Use the median of each variant's three durations and
report ranges. Check outputs separately. These are local Tier 2 comparisons
for [Segment O](M2_PLAN.md#segment-o--optimization) under shared-host noise.
They cannot estimate a tail latency or guarantee speed on another host.
Retain raw observations and a separate validator under [evidence
retention](procedures/CLOSEOUT.md#evidence-retention). Renew affected
comparisons if product, fixture, driver, validator or runtime changes.

- O1 sums the [six Compare gestures](#comparison-view--2026-12-26)
  once per process. Check large Plan and Inventory views separately.
- O2 uses a warm History repository with ten finalized runs of 50,000
  items in total (25,000 in the largest), plus incomplete, degraded and
  pruned examples. Time the whole mixed page and the largest detail once
  each after warm-up. Count VM steps separately with SQLite's progress
  handler at interval one, once per read in each process. Require fewer
  steps on both reads by median.
- O3 uses the [queued Inventory workload](#segment-o-design-diagnostics)
  at 8, 32, 64 and 128 tasks. Time first release through last result.
  Count native lookups, reader calls and passes independently from
  admission through last result. Compare median disk lookups at 128.

### Review indexes — 2026-12-28

On Windows 11 build 26300 and CPython 3.15.2, the median total for
150,000 Compare rows fell from 1,238.84 ms (1,220.33–1,243.78) to
588.77 ms (578.08–590.75). Orders, inverse ranks, visible buffers,
summaries, sampled windows, anchors and details matched. One separate
pair per 120,000/240,000-row Plan and Inventory fixture matched on
prebuilt projections, including selection. The [cold Inventory
interval](#cold-inventory-projection-acceptance-method) excludes these
view operations and the changed buffer code.

In a two-task registry opening the same synthetic Compare view with a
rail refresh waiting, two sibling Setup reads took 382 and 408 ms
before, 231 and 246 ms after. Both variants took under 0.1 ms without
the refresh using in-memory defaults. Waiting remains observable.
This diagnostic excludes native delivery and rendering.
See the [comparison record](../evidence/EV-0074/README.md).

### History summaries — 2026-12-28

Use `760375a7` and the same source with only `db/history.py` changed
for the paired reads. The 13-run page includes two pruned runs, one
degraded, and a paused run with duplicate and rejected receipts. Every
summary, related-run link and four-run cursor page matched.

| Whole read | Before ms, median (range) | After ms, median (range) | SQLite steps before → after |
| --- | ---: | ---: | ---: |
| Mixed page | 84.38 (84.01–85.20) | 61.32 (60.71–62.93) | 3,956,334 → 3,756,193 |
| Largest detail | 36.13 (35.67–39.83) | 25.76 (25.57–25.95) | 1,750,380 → 1,650,371 |

On Windows 11 build 26300, CPython 3.15.2 and SQLite 3.53.4, the
[million-item release fixture](#history-methods-and-observations) ran
once as a diagnostic with the same History source. Fresh and warm reads took
1.253 and 1.278 s. Item/event page p95 was 24.99/22.35 ms and maximum
28.53/23.03 ms. Across 3,919 transactions the maximum was 39.56 ms.
Peak pending state was 256 events and 109,568 bytes.
[Record and reproduction](../evidence/EV-0074/history/README.md).

### Scheduling passes — 2026-12-28

Use the real Inventory registration with synthetic jobs sharing one
resource and a no-op lease. On F: NTFS the NVMe returned no spinning
keys. The [driver and samples](../evidence/EV-0074/queue/samples.json)
compare `760375a7` with just the four O3 product files overlaid.
The other Segment O changes are outside this path. Each fresh process
drained all four sizes. All 24 drains preserved FIFO and exact results.

| Tasks | Before ms, median (range) | After ms, median (range) | Median disk reads before → after |
| ---: | ---: | ---: | ---: |
| 8 | 9.02 (8.90–11.33) | 4.56 (4.41–4.91) | 29 → 8 |
| 32 | 101.11 (99.42–102.89) | 19.40 (18.56–20.66) | 472 → 36 |
| 64 | 400.34 (390.86–401.79) | 41.37 (41.33–43.18) | 1,997 → 74 |
| 128 | 1,553.36 (1,534.21–1,562.61) | 92.65 (91.36–93.18) | 8,055 → 149 |

At 128 tasks, disk reads ranged from 8,051–8,064 before and 147–149
after. Each lookup also read the volume name and identity. Median reader
calls rose from 8,055 to 9,394 as passes rose from 129 to 149.
This measures lookup savings on one mount. Real contention and moved
mounts can behave differently. Run the [validator](../evidence/EV-0074/queue/validate.py)
with the samples path and O3 commit from the repository root.

### Locked History at session end — 2026-12-28

On `71580276` use the [exit fixture](#desktop-pause-at-session-end)
with seed 7 and ten real 4 KiB copies plus linked Verify. At the ninth
settlement, hold History's writer with a second connection. Call the
confirmed-end controller in process. Compare the normal flush wait with
limiting that wait to the remainder of the first second after the request,
in the probe only. Start the clock just before the release timer and
request. The times below are milliseconds from that point, once per
cell on F: with Windows 11 build 26300, Python 3.15.2 and SQLite 3.53.4.
Each triple gives flush return, durable save return and host return.

| Writer lock | Current | Simulated reserve |
| --- | ---: | ---: |
| None | 4 / 7 / 7 | 4 / 7 / 7 |
| Release at 0.8 s | 873 / 877 / 877 | 871 / 874 / 874 |
| Release at 1.6 s | 1,643 / 1,651 / 1,652 | 1,004 / 1,009 / 1,009 |
| Release at 3.5 s | 3,574 / 3,578 / 3,012 | 1,000 / 1,010 / 1,010 |
| Held through retry exhaustion | 5,492 / 5,497 / 3,010 | 1,015 / 1,028 / 1,028 |

The current host returned before save in the last two rows. The reserve
saved an explicit audit gap in the last three. The two late commits at
1.625 and 3.569 s left all 20 items in History after Resume, still marked
degraded. Under sustained contention both variants reopened without a
History run and finished with 11 of 20 items in History. The shorter wait
did not cancel the writer. Service disposal still waited until 5.495 s.

Ordinary Pause acknowledged at 0.24 and 0.23 ms for the 1.6 s and
sustained cases and reached Paused at 1.653 and 5.553 s. Window-close
preparation took 1.638 and 5.505 s. Both kept complete audit on release
and saved the gap on exhaustion. In all 14 trials the worker acknowledged
pause at the checkpoint within 1.2 ms. The dispatcher offered Paused
to History before flush and published it after saving. Reopening restored
the full checkpoint and nine
ordered results. Resume executed only copy ten, preserved the first nine
file identities and finished with all ten copies and ten Verify results.

These diagnostics let the process live through disposal. They do not
simulate termination, a blocked event offer, simultaneous pauses or an
already waiting flush. The [uncontended gate](#desktop-pause-at-session-end)
and all production deadlines remain unchanged.

### Recovery, visibility and run opening — 2026-12-30

[EV-0079](../evidence/EV-0079/README.md) compares `85656e2a` with the
integrated product in `ce937c42` on the reference machine. These are
local observations. The [exit gate](#desktop-pause-at-session-end)
has a separate limit.

**O8.** Repeat the [locked History cases](#locked-history-at-session-end--2026-12-28)
with ten real 4 KiB copies, once per case and build. Confirm session end
in process after the ninth copy. With a 3.5 s lock and a lock held
through exhaustion, the old host returned at 3.01 s before saving at
3.60 and 5.50 s. With the shared first second for History, recovery
saved before host return in all five cases.

| Lock release | Save (ms) | Host return (ms) | Saved gap | History items after Resume |
| --- | ---: | ---: | --- | ---: |
| Free | 8.58 | 8.93 | No | 20 |
| 0.8 s | 870.47 | 870.78 | No | 20 |
| 1.6 s | 1,026.64 | 1,027.26 | Yes | 20 |
| 3.5 s | 1,011.01 | 1,011.49 | Yes | 20 |
| Held through exhaustion | 1,011.32 | 1,011.73 | Yes | 11 |

The process lived through disposal, which could still take until 5.52 s.
Ordinary Pause and window close saved after about 1.65 s with a 1.6 s
lock and 5.52 s under sustained contention. Only exhaustion left a gap
on those routes. All 18 trials reopened with the original checkpoint
and ordered results. Resume preserved the nine file identities, copied
the remaining file and verified all ten. No actual sign-out was attempted.

**O27.** Scan 100 files, remove them and rescan. Trace writer SQL while
Acknowledge and Restore each run through the desktop bridge and CLI.
Each action went from 100 writer opens and 100 transactions containing
updates to one of each. Previously a separate identity check per row
brought total commits to 200. The single transaction now includes that
check. Each action still updated 100 rows and added 100 receipts.
The four comparisons check work and outcomes.

**O28.** Select every operation in a synthetic 100,000-copy plan.
Time execution validation through opening the real SQLite recorder,
pause there and repeat on resume. Substitute observation and preflight.
Use three fresh processes per version in ABBAAB order for elapsed
time and another six for peak Python allocation under `tracemalloc`.

| Phase | Earlier median and range (s) | Tagged median and range (s) | Median peak, earlier → tagged (bytes) |
| --- | ---: | ---: | ---: |
| Start | 2.598 (2.561–2.617) | 1.798 (1.770–1.849) | 268,348,047 → 70,194,592 |
| Resume | 2.630 (2.591–2.650) | 1.826 (1.799–1.884) | 268,339,811 → 70,194,288 |

Every opening checked the fingerprint once. The extra full projection
fell from one to zero. Each resume kept the start row and receipt.
The measurements exclude file operations and legacy receipt replay.

### Ordinary checkpoint verification — 2026-12-28

Time one serial baseline and three consecutive [routine runs](TESTS.md#4-ordinary-repository)
on identical inputs from process launch through exit, including retries
and cleanup. Require every run to finish sooner with the same ID, outcome
and skip reason for each test. Ignore only generated fixture prefixes in
Windows privilege errors. A separate pytest observer captured terminal
results. [Recorded samples and checks](../evidence/EV-0077/README.md).

Serial on C: took 1,554.97 s. With 12 workers on D: and serial short-name
retries on C:, elapsed times were 202.66, 201.72 and 202.50 s (median
202.50 s). All 12,101 IDs matched. Each run recovered all 11 short-name
cases, leaving 12,095 passes and six skips for missing privileges or an
unavailable admin share. The single serial reference gives no estimate
of serial variability. These results do not change serial gate policy.

### Database opens — 2026-12-28

Use the same empty F: databases with SQLite sidecars present. Open, read
and close the ledger (instance ID), then History (one absent attempt,
outside the O2 summary query). For each role time the first call and a
block of 20 more. Require a lower median block mean for both roles.
First means first use of that role per process, with ledger always first
and no disk cache flush. [Samples and validator](../evidence/EV-0077/README.md)
used SQLite 3.53.4. Durations are ms per call, median (range).

| Role | First before | First after | Repeated before | Repeated after |
| --- | ---: | ---: | ---: | ---: |
| Ledger | 29.55 (27.63–30.03) | 29.28 (26.27–29.69) | 6.34 (6.16–6.67) | 4.72 (4.57–4.83) |
| History | 8.68 (6.85–9.15) | 6.68 (6.52–7.00) | 7.28 (7.27–7.34) | 4.78 (4.73–4.79) |

All reads matched. Separate construction counts over 21 opens per role
fell from 42 to one. Preflight and live admission still check each
candidate. No inference about populated page reads or release limits.

### Row and navigation method

O31–O42 use local Tier 2 comparisons on the Windows x64 reference machine
with the project interpreter, F: fixtures and shared-host noise. Use the
preceding product and only the row's change. Compare equivalent results
separately. Record runtime, sources, producer, fixture, samples and a
separate validator. Recollect when those dependencies change. These are
workload comparisons, with no new release limits or whole-host bounds.

For [O31–O37](M2_PLAN.md#memory-per-sync-and-inventory-row), O39 and
O40 require less retained memory. Count reachable Python objects once across owners by
identity after collection, using `sys.getsizeof` without classes, code,
enum members or external runtime internals. Classify populated and absent
fields and mappings in the record. Compare one fresh pair for a
deterministic synthetic graph with fixed fields, keys, construction
order and hash seed. For live registries, peaks, timing and CPU require
the lower median of
three fresh processes each in ABBAAB order, reporting ranges. This
does not estimate tails or a speedup on other machines. Private bytes,
construction peak and elapsed time are separate diagnostics unless named
as criteria below or in the [Browse rows](M2_PLAN.md#browse-and-locations).

- Use the [row study](#sync-and-inventory-row-memory--2026-12-31)
  with 100,000 files. For O35 and each O34 change use first and repeat
  plans (every 200th target file differs in size). Require a saving on
  first plans and also repeats except for dependencies without parents.
  O36 measures the full command on the first plan, deselect and reselect
  one file, clear and select all, including traced peaks and retained
  size after the first change. O31 compares executed Sync with automatic
  Verify and ordinary Inventory checks. O32 and O33 compare Inventory
  without and with checksums. O33 also requires lower process peak
  commit through projection return on each cold fixture and times
  repeated 256-row reads. O37 uses the
  [pause fixture](#further-row-memory-trials--2026-12-31) at 100,000
  operations with 99,999 settled for saved execution, counting the
  decoded plan and resume state together. Report open and resume separately.
- O38 times child positions plus chart layout for the root, ten widest
  parents, middle and last of 805,001 folders (1,000 parents, ten with
  1,200 children each, the rest 800). Time live reads separately.
  O39 compares census retention with the same topology, child names
  numbered from zero per parent, and checks peak with unique full
  position numbers instead. Use the [Browse fixtures](#browse-and-locations--2026-12-31)
  for O40's snapshot and review after returning to filename order, and
  O42's opening time on the mixed tree. O41 compares updates and renderer
  CPU opening the same 32 locations from History, with identical navigation,
  reads and settle intervals.

### Comparison retention — 2026-12-31

For O40 use [the Browse inputs](#browse-and-locations--2026-12-31) at
`0aca9a97` with only the comparison workflow changed. One fresh process
per fixed graph, hash seed 17, identical field values, construction order
and mapping keys. The [record](../evidence/EV-0080/o40/validation.json)
compares every row, node, detail, index, order, buffer, summary and page
after sorting by A size descending then filename ascending. All matched.
The recorded fixture supplies synthetic ledger readbacks. Live recording
and adoption use separate tests.

| Rows | Retained MiB | Private MiB | Peak commit MiB | Elapsed s |
| --- | ---: | ---: | ---: | ---: |
| 150,000 mixed | 105.0 → 96.3 | 208.1 → 202.6 | 241.2 → 237.8 | 2.83 → 3.12 |
| 100,000 matching | 88.0 → 68.1 | 191.7 → 139.8 | 215.7 → 214.9 | 2.48 → 2.40 |
| 100,000 matching, recorded | 176.4 → 149.5 | 323.7 → 268.7 | 338.7 → 294.3 | 4.04 → 3.93 |

Only retained bytes on matching pairs decide this comparison. Process
and elapsed diagnostics cover input construction through the final sort.

### Storage navigation — 2026-12-31

For [O38](M2_PLAN.md#browse-and-locations), compare `0aca9a97` with
only the [child lookup](WORKFLOWS.md#disk-usage) change. The
[matched runs](../evidence/EV-0080/o38/README.md) timed child tuples and
complete layouts for 13 folders. Check the same outputs across
16 more positions with ties, skipped and partial folders, deep and
empty branches, remainders and zoom. Separately time live listings
of the root, the folder at depth 24 with 2,048 children and its last
child on one fixed F: tree. All comparisons matched.

| Median (range), three fresh processes each | Earlier | Child ranges |
| --- | ---: | ---: |
| Navigation ms | 1,082 (1,071–1,296) | 8.02 (4.95–10.64) |
| Live listings ms | 19.70 (19.04–25.52) | 20.06 (19.53–23.65) |
| Private MiB after navigation | 227.9 (225.6–231.2) | 225.5 (225.4–228.9) |
| Peak commit MiB through navigation | 234.2 (231.6–237.6) | 231.5 (231.4–235.3) |

The snapshot and root review retained 173.66 MiB in both first
samples with a busy listing. Only navigation time gates this local
comparison. Live timings overlap. Excludes rendering and dispatch.

### Storage retention — 2026-12-31

For [O39](M2_PLAN.md#browse-and-locations) compare `360eeaec` with
only the [scanner](SCANNER.md#disk-usage-walk) changed. Feed each walk
805,001 synthetic folders with fixed 128-bit indexes and timestamps.
Count the snapshot and root review together after the first summary.
With repeated names the fresh pair retained 331,022,376 and 251,388,576
bytes respectively. Only this reduction and equivalent results decide
the comparison.

Measure from the start of the walk through the first summary. Distinct
names exercise the largest temporary name lookup. Report the median
and range over three fresh processes per variant for this case.

| Diagnostic | Earlier | Shared |
| --- | ---: | ---: |
| Repeated names, private MiB | 392.24 | 304.74 |
| Peak commit MiB | 429.68 | 343.54 |
| Elapsed s | 10.52 | 9.53 |
| Distinct names, private MiB | 390.39 (390.22–391.80) | 354.68 (353.73–355.22) |
| Peak commit MiB | 429.55 (429.52–429.60) | 422.00 (421.85–422.89) |
| Elapsed s | 10.71 (10.18–10.77) | 9.87 (9.75–10.20) |

The [validator](../evidence/EV-0080/o39/checked.json) matched all
census fields after pairing each file index with its volume serial.
A separate F: tree matched on all 11 listings, including a hard link,
an injected offline folder and a failed parent listing. Substituting
another folder's handle on focus returned unavailable on both builds.

### Published Sync scans — 2026-12-31

O35 compares `6695deb0` with only the publication change. Each side
used the same F: source and empty or populated target, with fresh
databases. The [samples](../evidence/EV-0081/o35.json) cover planning
through the first 256-row window. The [check](../evidence/EV-0081/o35-checked.json)
matched every fingerprint and projected row signature. A separate
[mixed plan](../evidence/EV-0081/projection.py) with prior moves, warnings,
cloud and unsupported entries and scan records without operations matched
on full projections, summaries and default windows at four selections.

| Median of three each | First | Repeat, 500 updates |
| --- | ---: | ---: |
| Retained bytes | 173,084,420 → 163,484,596 | 217,325,718 → 185,925,846 |
| Private MiB | 240.7 → 227.1 | 285.8 → 254.8 |
| Peak commit MiB | 256.8 → 247.3 | 300.8 → 273.1 |
| Elapsed s | 37.21 → 21.72 | 50.25 → 35.63 |

Retained bytes were constant within each variant. Timings include shared
host load and are diagnostic. Planning still uses both full scans.

For these registry comparisons count application records and ordinary
containers through the registry, service, workflow and view. The
[field inventory](../evidence/EV-0081/plan-fields.json) uses the same
shapes on 300 files. A trailing `?` marks absent values and `[]` marks
empty collections. Dynamic keys are grouped by type. The observer
excludes runtime objects, array storage, concrete Windows paths and
ordered receipt dictionaries including start responses and close receipts.
The totals describe this population only.

### Comparison opening — 2026-12-31

O42 changes only the comparison review at `a8718eba`. On the
[150,000-row tree](#comparison-view--2026-12-26), time construction
after collection in six fresh processes, ABBAAB. Median opening fell
from 273.7 ms (263.9–309.4) to 201.6 ms (192.9–215.6). Across ten states
the summaries, both orders, four visible buffers, filtered counts,
sampled windows and details and last source anchor matched through
search, filtering, A-size sort, returning to filename, collapse, focus
and expansion. The [record](../evidence/EV-0080/o42/summary.md)
includes the superseded check and replacement collection.

The loaded snapshot and review held 96.3 → 95.8 MiB. Median private
memory was 205.4 → 204.7 MiB and peak commit including inputs was
241.4 → 237.7 MiB. Only median opening gates this shared-host comparison.

### Plan selection — 2026-12-31

For O36 change only Plan selection and sequence rebinding from
`23099d38`. On the first Sync plan with 101,000 operations the registry
after deselecting one copy retained 167,330,061 then 163,485,157 bytes.
The [six runs](../evidence/EV-0081/o36.json) matched on selected counts,
revisions and projected row digests after each command. The separate
[selection exercise](../evidence/EV-0081/selection.py) with hash seed 7
matched whole projections, orders and windows for folders, highlighted
moves and filtered selection.

| Full command under tracing | Earlier s (range) | Shared s (range) | Earlier → shared peak MiB |
| --- | ---: | ---: | ---: |
| Deselect one | 4.70 (4.70–7.42) | 1.09 (1.01–2.05) | 69.11 → 30.17 |
| Reselect it | 4.67 (4.49–7.36) | 1.06 (1.04–1.94) | 69.11 → 30.17 |
| Clear all | 4.89 (4.80–7.92) | 5.04 (4.66–8.11) | 82.98 → 73.90 |
| Select all | 5.49 (4.83–7.73) | 4.59 (4.53–7.66) | 69.88 → 60.80 |

Traced peaks had the same rounded values across repetitions. Clear all
replaces most rows and its time ranges overlap. Before the commands,
median private memory was 229.50 → 230.73 MiB, peak commit 247.04 →
247.06 MiB and construction time 21.29 → 19.12 s. Only retention and
equivalence decide this comparison.

### Inventory evidence — 2026-12-31

For O32 compare `6695deb0` with only repository reads changed. Start
each 100,000-file Inventory with an empty ledger or copies of the
same closed database pair after Baseline. Each published 101,000-row
projection matched on path, kind, position, size, rollup and recall.
[All samples](../evidence/EV-0082/o32.json) use the registry method
from O35. The `windows` field records elapsed seconds for 100 repeated
reads of the first 256 rows. The cold profiles identify the host.

| Median (range) | Earlier | Shared |
| --- | ---: | ---: |
| Fresh retained bytes | 150,948,325 | 133,778,495 |
| Private MiB | 227.16 (227.05–227.20) | 209.00 (208.73–209.22) |
| Peak commit MiB | 267.14 (265.98–267.99) | 248.55 (248.50–251.00) |
| Elapsed s | 15.81 (14.66–16.80) | 16.92 (14.60–17.30) |
| With checksums retained bytes | 210,448,325 | 155,478,544 |
| Private MiB | 290.86 (290.48–291.21) | 231.46 (230.34–232.12) |
| Peak commit MiB | 331.02 (330.61–331.07) | 271.23 (270.70–271.60) |
| Elapsed s | 17.18 (17.13–17.38) | 15.89 (12.08–15.92) |

Retention fell in both cases. No elapsed-time claim follows from these
shared-host runs. The separate [cold gate](../evidence/EV-0082/o32-cold/validation.json)
passed with maxima of 1.592 s and 2.276 s for base and information-heavy.

### Locations loading — 2026-12-31

For O41, open 32 one-file locations from History on private Windows
desktops with WebView2 159.0.4402.78. Change only `data.js` from
`6695deb0`. In each fresh source host, wait 500 ms before navigation
and allow 2,400 ms to settle after loading. Measure renderer CPU on
the first opening. Return to History and instrument the second opening
to count row decorations (selection writes) and compare visible states.
The shared table still settles each update.

| Per opening, median (range) | Earlier | Selective |
| --- | ---: | ---: |
| Row decorations | 2,080 (all runs) | 96 (all runs) |
| Renderer CPU ms | 312.5 (312.5–421.875) | 125 (78.125–171.875) |
| Load ms | 335.1 (331.6–345.2) | 177.2 (173.2–196.6) |
| Renderer peak bytes | 109,801,472 | 65,347,584 |
| Host peak bytes | 119,762,944 | 120,004,608 |

[All six processes](../evidence/EV-0080/o41/validated.json) matched
on one list read, 32 count reads and 33 visible states. Both row
decorations and renderer CPU fell. The process peaks include startup.

### Inventory rollups — 2026-12-31

For O33 add only Inventory projection to the preceding O32 repository
variant. Each [registry pair](../evidence/EV-0082/o33.json) retained
14,400,000 fewer bytes with identical projected row digests. Leaf totals
cost an extra 0.24–0.43 ms per 256-row window at the median.

| Median (range) | Stored | On demand |
| --- | ---: | ---: |
| Fresh retained bytes | 133,778,495 | 119,378,495 |
| Private MiB | 209.06 (208.13–209.29) | 190.53 (190.34–190.63) |
| Peak commit MiB | 248.84 (248.49–249.49) | 217.97 (217.76–218.46) |
| Elapsed s | 9.10 (8.96–10.47) | 9.20 (8.95–9.64) |
| 100 windows ms | 183.7 (174.5–195.4) | 226.2 (216.2–232.5) |
| With checksums retained bytes | 155,478,544 | 141,078,544 |
| Private MiB | 230.96 (230.85–231.89) | 212.76 (212.59–214.39) |
| Peak commit MiB | 271.66 (271.22–272.33) | 223.15 (222.35–224.26) |
| Elapsed s | 9.32 (9.31–9.72) | 9.40 (8.85–10.08) |
| 100 windows ms | 205.3 (194.4–221.2) | 229.5 (227.9–237.4) |

[Cold process peak commit](../evidence/EV-0082/peak-validation.json)
through projection return fell on both fixtures. Base fell from
224.22 (224.10–224.47) to 168.02 (167.69–169.89) MiB and
information-heavy from 307.44 (305.68–307.68) to 212.17
(212.09–212.20) MiB. All counts and row digests matched. The separate
[cold gate](../evidence/EV-0082/o33-cold/validation.json) passed at
1.295 s and 1.736 s maximum.

### Sync plan sharing — 2026-12-31

For O34 compare each step separately at 100,000 files. Use first and
repeat plans as for O35. Each pair must preserve fingerprints, counts and
projected row digests. Compare [mixed inputs](../evidence/EV-0081/mixed.py)
separately with hash seed 7. Two 274-operation plans cover all nine
operation kinds, remapping, collision groups and a 289-character Unicode
path. Each selection matches a rebuild. The plans, selections, review
orders and 56 windows gave the same digest
`d4fa25feafa53452df4344f97eff50bbd16268c7b1ecfda5b1293c13dca1adb0`.

For [stat reuse](../evidence/EV-0081/o34a-checked.json), change only
the planner from `23099d38`. Reusing each observation saved 8,080,000
bytes on first plans and 8,000,000 on repeats in every pair.

| Medians (ranges) | Earlier | Shared stats |
| --- | ---: | ---: |
| First retained MiB | 155.91 | 148.21 |
| Private MiB | 230.14 (229.93–230.26) | 218.70 (218.53–222.34) |
| Peak commit MiB | 246.79 (246.66–246.80) | 238.34 (238.17–238.87) |
| Elapsed s | 15.08 (14.99–29.22) | 16.40 (15.92–27.28) |
| Repeat retained MiB | 177.31 | 169.68 |
| Private MiB | 254.73 (251.95–255.73) | 247.48 (247.34–248.12) |
| Peak commit MiB | 272.65 (272.10–273.89) | 265.07 (264.58–266.01) |
| Elapsed s | 26.60 (25.98–45.28) | 25.48 (25.21–42.28) |

For [path keys](../evidence/EV-0081/o34b-checked.json), add identity
assignment and Plan target key sharing to `7abfbffb`. First and repeat
plans each retained 12,200,000 fewer bytes. Both variants passed the
mixed comparison above, including independent destination refusals.

| Medians (ranges) | Earlier | Shared keys |
| --- | ---: | ---: |
| First retained MiB | 148.21 | 136.57 |
| Private MiB | 221.69 (221.52–222.67) | 207.98 (207.44–211.68) |
| Peak commit MiB | 238.30 (238.17–238.49) | 226.47 (225.82–227.29) |
| Elapsed s | 17.45 (16.70–21.77) | 16.80 (16.20–33.58) |
| Repeat retained MiB | 169.68 | 158.05 |
| Private MiB | 247.51 (247.49–249.20) | 234.95 (231.46–236.84) |
| Peak commit MiB | 264.44 (263.94–264.95) | 258.75 (258.14–259.84) |
| Elapsed s | 27.07 (26.73–51.37) | 26.95 (26.74–50.19) |

For [single-parent dependencies](../evidence/EV-0081/o34c-checked.json)
change only the planner from `1e2eb088`. Sharing 100,000 copy dependencies
across 1,000 created parents saved 5,544,000 bytes. The repeat had no
created parent and no saving. The mixed comparison matched again.
Elapsed ranges overlap on the shared host.

| Medians (ranges) | Earlier | Shared dependencies |
| --- | ---: | ---: |
| First retained MiB | 136.57 | 131.28 |
| Private MiB | 210.64 (208.15–211.58) | 204.63 (203.55–206.08) |
| Peak commit MiB | 226.39 (225.85–227.27) | 220.66 (220.36–221.53) |
| Elapsed s | 21.21 (20.50–25.61) | 28.66 (20.22–39.59) |
| Repeat retained MiB | 158.05 | 158.05 |
| Private MiB | 235.85 (235.73–236.38) | 235.95 (235.60–236.61) |
| Peak commit MiB | 259.83 (259.66–260.64) | 259.17 (258.60–260.09) |
| Elapsed s | 31.15 (30.48–57.63) | 31.52 (29.30–44.86) |

### Live desktop results — 2027-01-01

For O31 change only task drain from `6695deb0`. Each execution used
a fresh empty target and fresh databases. Every [sample](../evidence/EV-0083/o31.json)
retained 101,000 operation and 100,000 automatic Verify results or
100,000 ordinary Baseline results after release. All projection digests
matched within each workload. Execution fingerprints bind distinct
target roots. The [300-file comparison](../evidence/EV-0083/live-checked.json)
compared the compact fields by path before and after release with and
without automatic Verify and for Baseline. Windows, sampled details,
gaps and revisions agreed. Reuse the O35 registry method and the
[task field inventory](../evidence/EV-0082/task-fields.json).

| Medians (ranges) | Earlier | Shared |
| --- | ---: | ---: |
| Sync and Verify retained bytes | 268,702,843 | 231,719,283 |
| Private MiB | 467.77 (466.77–477.01) | 422.18 (420.59–424.36) |
| Peak commit MiB | 619.58 (618.63–621.34) | 581.16 (581.03–583.77) |
| Elapsed s | 907.81 (879.75–1,113.32) | 907.27 (876.96–1,082.22) |
| Baseline retained bytes | 294,201,739 | 275,802,067 |
| Private MiB | 470.68 (470.15–475.45) | 445.85 (445.48–450.22) |
| Peak commit MiB | 571.12 (570.54–571.95) | 547.31 (544.99–547.59) |
| Elapsed s | 264.94 (260.63–370.52) | 260.19 (259.05–272.69) |

[Retention](../evidence/EV-0083/live-validation.json) fell by 36,983,560
and 18,399,672 bytes respectively in all three pairs. Times include
planning or scanning, execution or checking, release and the first
window. The ranges overlap.

### Reopened Sync — 2027-01-01

For O37 compare `77350449` with only the saved-input decoder changed.
Open copies of one seed-7 pause with 100,000 synthetic copies, 99,999
settled and linked Verify enabled. Count the committed plan, execution
checkpoint and ordered results once together. All [twelve launches](../evidence/EV-0083/pause37/samples.jsonl)
matched the plan fingerprint, complete ordered pause payload, identities
and incomplete History counts. The [field census](../evidence/EV-0083/saved-fields.json)
uses the corresponding 301-operation case.

The [retained population](../evidence/EV-0083/reopen-validation.json)
fell from 260,122,741 to 150,723,447 bytes in every pair. The plan alone
fell from 119.40 to 63.23 MiB. Including the desktop registry gave
325.50 → 221.16 MiB for Open and 265.66 → 161.33 MiB for Resume.

| Medians (ranges) | Earlier | Shared |
| --- | ---: | ---: |
| Open through review installation s | 9.86 (9.66–10.04) | 10.32 (10.11–10.55) |
| Private MiB | 422.28 (421.48–423.14) | 300.17 (299.63–300.71) |
| Peak commit MiB | 428.88 (427.93–430.25) | 307.76 (307.34–307.88) |
| Resume reconstruction s | 7.44 (7.41–7.85) | 8.68 (8.60–8.87) |
| Private MiB | 337.84 (337.19–339.42) | 213.03 (211.66–215.73) |
| Peak commit MiB | 342.44 (340.77–342.95) | 224.32 (224.23–224.39) |

Both paths took longer. Resume here stops at checkpoint installation
before dispatch. The separate [real six-file cases](../evidence/EV-0083/small.json)
timed Resume through completion once each. Queued, executing and verifying
pauses took 112.91 → 106.37, 88.07 → 88.04 and 45.81 → 41.84 ms.
All three preserved the original checkpoint and encoded frames, ordered
items, published identities, final History and target contents. See
[reproduction and review](../evidence/EV-0083/README.md).

### Saved Sync and Inventory latency

Use the [row comparison method](#row-and-navigation-method) for O43 and
O44, three fresh processes per side and action in ABBAAB order. Compare
`54aa4f06` with only the named change. Require a lower median elapsed time
and identical retained bytes for each measured unit. Record ranges and
process memory separately. These local comparisons carry no absolute target.

- O43 reuses the [O37 procedure](../evidence/EV-0083/README.md#reopening-a-saved-sync)
  with one newly saved 100,000-copy input and 99,999 synthetic settlements.
  Time Open through review installation and Resume reconstruction before
  dispatch. Compare plan, pause frames, History and retained plan plus
  resume state. Separately compare six real copies through completion
  from queued, executing and verifying saves.
- O44 uses the [cold Inventory fixtures](#cold-inventory-projection-acceptance-method)
  after projection and review construction. Time 200 reads of the first
  256 rows after one warm-up. Compare ordered summary and all windows on
  both fixtures outside timing. Count the review, summary and one window
  together. This measures Python reply construction, excluding transport
  and rendering.

#### Saved Sync reconstruction — 2027-01-01

Across [twelve launches](../evidence/EV-0084/samples.jsonl) the saved
plan and resume state retained 150,723,399 bytes each time, including
66,302,730 for the plan alone. The [validator](../evidence/EV-0084/reopen-validation.json)
confirmed lower elapsed medians. The Open ranges overlap. For both
actions, median private bytes rose by less than 1 MiB and median
peak commit fell by less than 1 MiB.

| Median (range), three launches per side | Earlier | O43 |
| --- | ---: | ---: |
| Open through review installation s | 10.139 (10.132–10.593) | 9.772 (9.672–10.254) |
| Private MiB | 298.68 (295.05–298.91) | 299.32 (297.62–299.77) |
| Peak commit MiB | 305.88 (305.80–306.46) | 304.92 (304.59–304.95) |
| Resume before dispatch s | 8.327 (8.326–8.487) | 7.914 (7.858–7.984) |
| Private MiB | 212.56 (211.94–215.29) | 213.36 (213.09–215.24) |
| Peak commit MiB | 224.44 (224.04–224.48) | 224.29 (223.67–224.68) |

Every launch matched the original plan fingerprint, ordered pause
payload and unfinished History counts. All [real restarts](../evidence/EV-0084/small.json)
preserved checkpoint state, published identities and bytes, result
order and final History. Those six-file cases test completion only.
The independent O37 and O43 collections cannot establish the net
change against the pre-O37 decoder.

#### Inventory reply construction — 2027-01-01

The [twelve launches](../evidence/EV-0084/windows.jsonl) produced matching
ordered summaries and pages across both products for each fixture,
including the 120,000 notices at the end of the larger tree.
Both products [retained](../evidence/EV-0084/windows-validation.json)
99,139,547 bytes on the smaller fixture and 159,984,554 on the larger.

| Median (range), three launches per side | Earlier | O44 |
| --- | ---: | ---: |
| 120,000 rows, ms per first window | 2.129 (2.111–2.176) | 1.537 (1.523–1.546) |
| Private MiB | 164.14 (164.05–165.16) | 163.17 (162.10–163.39) |
| Peak commit MiB | 170.82 (170.77–172.81) | 171.20 (170.70–171.70) |
| 240,000 rows, ms per first window | 2.185 (2.134–2.287) | 1.559 (1.554–1.561) |
| Private MiB | 215.52 (215.51–215.55) | 215.01 (214.96–215.54) |
| Peak commit MiB | 246.32 (245.47–247.05) | 247.45 (246.46–247.63) |

Each process reports a mean over 200 reads. Peak commit includes
setup and rose slightly at the median on both fixtures. These samples
do not estimate UI latency or memory on other machines. See the
[reproduction notes](../evidence/EV-0084/README.md).

## Segment O design diagnostics

On 2026-12-28 at `75e1334d`, Windows, CPython 3.15.2, shared host,
local F: fixtures, uncontrolled caches. These are exploratory comparisons
for [Segment O](M2_PLAN.md#segment-o--optimization). Trials changed only
the probe process. No installed window, release collection or timing gate
was involved.

- **Review.** Repeat the [150,000-row comparison sequence](#comparison-view--2026-12-26)
  three times per variant in one process, in order ABBAAB, with garbage
  collection before each open. A used the checkout's row indexes.
  B used bulk unsigned arrays copied to immutable bytes
  and typed memory views for iteration on this little-endian host. Median
  milliseconds for open, search, Only A, clear, size sort and filtered search
  were 444, 68, 114, 189, 331, 77 for A and 256, 29, 50, 49, 148, 32 for B.
  Orders, visible buffers, summaries and sampled windows with anchors matched.
  Separately, during an ordinary open of this synthetic snapshot in a two-task
  registry, reading the other task's Setup took 418 and 447 ms when a rail
  read was waiting on the opening task, 16 and 15 ms without the rail read.
- **History.** Use the [History fixture](#history-methods-and-observations)
  scaled to ten finalized runs with 50,000 items including one run of 25,000.
  Add a paused one-item run. In six alternating pairs per read on one warm
  repository, make the event join key null for finalized runs in the trial.
  Median milliseconds fell from 103.31 to 65.63 for the 11-run page and
  35.40 to 24.80 for the largest run. The paused run took 0.11 and 0.12.
  Returned values matched. Both variants still computed classification.
- **Scheduling.** Queue 8, 32, 64 and 128 synthetic jobs on one shared
  resource with the real dispatcher, a no-op lease and real Inventory disk
  lookups for identical mounted bindings. Release all jobs after the first
  starts. Time through the last result. At 128, two drains took 1.59 and
  1.62 s with 8,050 and 8,053 native lookups including setup. Using the first
  reading in each pass took 0.093 and 0.099 s with 148 and 150 lookups.
  Callbacks still ran for each pending job. All finished in order. The
  volume returned no spinning key. This isolates lookup cost and leaves
  other mounts, failures and actual disk contention untested.
- **Saved work.** One instrumented [90,000-copy fixture](#opening-saved-work)
  took 9.46 s to open and 8.31 s to reconstruct for Resume in the same
  process. Checkpoints and ordered results matched. Sampling overhead and
  process reuse prevent a regression comparison with the earlier medians.
- **Pause.** Use the [exit fixture](#desktop-pause-at-session-end) with
  nine completed copies of ten, seed 7. Take a second History connection's
  `BEGIN IMMEDIATE` just before preparation. One run each took 0.008 s
  unlocked, 0.867 s releasing after 0.8 s and 5.496 s holding through
  preparation. Only the last saved an audit gap. Separately, ordinary
  Pause under sustained contention returned accepted in about 0.1 ms
  and reached paused in 5.523 s. Stacks showed the worker waiting on
  audit flush while History waited for SQLite's write lock. Both sustained
  cases reopened paused with the gap and nine results. No Windows sign-out
  or forced termination was exercised.
- **Copy and Verify.** Three reviewed local runs each copied and verified
  192 new 4 KiB files in one folder with ledger and History. Native first
  opens averaged 0.68–0.93 ms per file across runs. In three separate
  copy-only runs, directory flush averaged 0.30–0.31 ms and the whole copy
  recording call 0.67–0.70 ms per file. Opening freshly generated sources
  took 3.27–3.82 ms per file. The cause and cost on older sources are unknown.
  Split each run's targets by alternating names, 96 per side. Serial native
  open, read and close versus one open ahead took 0.883/0.854, 0.778/0.733
  and 0.697/0.698 ms per file on first read, alternating which side ran
  first. Bytes matched. This last comparison excludes verifier admission,
  hashing and recording. See [verification overlap](#verification-overlap-scope).

### Reference schema reuse

On 2026-12-28 at `e1145bf1`, Windows, CPython 3.15.2 and SQLite 3.53.4,
compare repeated reads on empty local F: databases in one warm process.
A used the checkout. B reused only the immutable expected catalog for
each role in the probe process. Repeat ABBA three times per role with
20 open-read-close calls per block. Median of six block means per variant,
in milliseconds per call, was 4.19 versus 1.71 for ledger instance ID and
5.82 versus 2.14 for History summaries. Both roles refused an extra table
after warm-up. This isolates repeat opens and says little about first open
or the cost of reading populated History pages.

### Sync and Inventory row memory — 2026-12-31

Design diagnostics at `aa103508`, CPython 3.15.2 x64 on Windows, F:.
Use the desktop task registry over the real service without WebView2.
Compare fresh processes on the same 100,000 files, 100 per folder, sizes
10–1,009 bytes cycling, with an empty Sync target or a fresh ledger.
Read the first 256 rows after release. Before walking objects, collect
garbage and sample Windows private bytes relative to the empty host.
Sum Python object sizes reachable from the registry, counting identities
once across service, workflow and view owners, excluding code, classes,
enums and external runtime internals. Divide by 101,000 displayed rows.
One pair per task, with scratch substitutions only. Producer SHA-256
prefixes `F607CA0685C23EBE` and `24B0487EB4B5FDA3`.

| Open task | Bytes per row, current → trial | Private MiB above empty, current → trial |
| --- | ---: | ---: |
| Sync, shared stats, keys and parent dependencies | 1,746.1 → 1,482.5 | 201.32 → 179.01 |
| Inventory, shared values and derived leaf rollups | 1,519.0 → 1,173.8 | 187.76 → 152.90 |

The Sync artifact alone went from 1,018.7 to 819.5 bytes per row.
On separate 3,000-file copy, no-op and long Unicode mixed trees,
plans, projections, fingerprints and selection digests matched
(`F5B843527AE6203A`). Inventory rollups, snapshots and windows matched
after changing half of 1,200 baselined files. Only the 600 unchanged
files shared their observed and attested stat (`D1B25AC4CC4E38E3`).

After 1,500 real copies (1,515 rows) or 1,000 with automatic Verify
(1,010 rows), clearing the two live result dictionaries after terminal
capture saved 218 or 418 bytes per displayed row. All six windows in
the first run, four in the second and three details per run matched.
The corresponding Inventory views with evidence saved 672 or
719 bytes per row with both Inventory substitutions (`23C3AE3CD2FFA12F`).
These small runs used 10-byte files. The trials do not establish release
ordering under failure, memory limits or a latency improvement.

### Further row memory trials — 2026-12-31

At `ac15c737`, same host and interpreter as the [row study](#sync-and-inventory-row-memory--2026-12-31).
Scratch variants in the probe process only. Each trial starts from the
current product without O31–O34. Compare like inputs within each trial.
The savings overlap. Times are single diagnostics on a shared host unless
stated otherwise. No GUI, acceptance or change of scope. SHA-256 prefixes
identify scratch producers, with shared sizing and substitution helpers
`A3F4885E840B47D1`.

**Scan lifetime** (`85B967110F0EB102`). Feed the planner typed synthetic
file records under 100 native folders, using additive Sync and a fixed
empty review world. After planning, substitute directory and warning
tuples, the recall summary and positive file and unsupported path keys
for each scan. Derive directory recall from retained directories. Compare
whole projections and count the artifact and projection together once.

| Input | Displayed rows | Retained MiB, current → trial |
| --- | ---: | ---: |
| 10,000 copies | 10,100 | 16.04 → 15.12 |
| 10,000 no-ops | 10,100 | 21.13 → 18.02 |
| 10,000 source files, 9,000 filtered | 1,100 | 5.60 → 1.60 |
| 1,000 matching files and 9,000 extra target files | 1,010 | 6.05 → 1.84 |
| 10,000 no-ops with recall, unsupported file and warning | 10,102 | 21.13 → 18.81 |

Projections and recall keys matched, including a separate Plan fixture
with prior move ancestry. The [workflow](WORKFLOWS.md) promises the exact
scan objects after publication. Changing that requires an explicit
decision covering service consumers and admission. The trial does not
reduce the scans needed during planning.

**Ordinary Inventory integrity** (`C89EAC503A2CFDDC`). Build the terminal
desktop index from 100,000 synthetic typed Verify results, every fifth
mismatched. Reference the workflow's ordered frozen items by row ID and
render five fields per requested item. Keep path and membership checks.
With the live requested-path set retired, workflow items plus desktop
state fell from 678.63 to 494.63 bytes per result. Index construction
took 0.422 → 0.117 s. All 391 windows matched. Two passes per variant
averaged 0.054–0.056 → 0.078–0.081 ms per window. Both variants
rejected changed scope and conflicting outcomes and distinguished two
rows at one path after a gap. Live delivery, release races and restart
were outside this isolated comparison.

**Plan nodes and selection** (`C311FDEA6A3109D2`). On the 120,000 and
240,000 node fixtures in `tools/performance/plan.py`, model moving eight
less common fields into an optional record. A 312-byte node becomes 256
bytes plus 96 when populated. With 16,672 and 136,672 populated records
the estimated savings are only 4.88 and 0.30 MiB.

Instead, during selection replacement reuse each immutable node whose
selected count, selection state and exclusion reason all match. Unselect
one independent copy. Exactly three nodes changed in each fixture. The
projection step took 0.790 → 0.116 s and 1.518 → 0.174 s respectively.
In separate traced calls peak new Python allocations on the smaller
fixture fell from 56.11 to 20.40 MiB. Clearing selection changed 119,968
nodes and took 0.853 → 0.820 s and 1.549 → 0.883 s. All four projections
matched. The full selection calculation and desktop rebind still run.

**Construction peak** (initial probe `F5F4C618D70B99B3`, then
`D7DC5D929EB16659` with a final-release-only control).
Run the [Inventory fixtures](#cold-inventory-projection-acceptance-method)
in fresh processes. Measure process peak commit through projection return
before correctness checks, including inputs. Release the path set after
validation, each counter list after use, and the tree, counters and row
lookup before final index validation. The 120,000 and 240,000 row peaks
fell from 224.51 to 190.45 MiB and 306.21 to 269.54 MiB. Releasing all
four owners only at the end reached 201.49 and 283.37 MiB. Inventory
fixture checks and node signatures matched. A separate shared tree
change released temporary indexes earlier but left Plan peaks at
203.19 and 278.83 MiB against 201.94 and 271.37 MiB. Keep that change
out of the Inventory estimate.

**Saved Sync** (`622C0AC211CD4C1C`, `16EFC7577938614A`). Use
`tools/performance/pause_probe.py` with seed 7, 30,001 synthetic copies,
30,000 settled and linked Verify. Open one shared pause in fresh processes.
Share equal assignment spellings and keys, operation paths, matching
metadata and sizes, consecutive source serials and repeated singleton
dependencies. An additional variant temporarily indexed assignment paths
to reuse them in operations. Keep the saved frames and validation.

| Measure | Current | Local sharing | With path index |
| --- | ---: | ---: | ---: |
| Plan bytes per operation | 1,252.1 | 854.1 | 775.1 |
| Full open, private MiB on return | 156.57 | 144.44 | 142.73 |
| Resume reconstruction, private MiB on return | 131.30 | 120.41 | 116.99 |
| Full open, seconds | 2.535 | 2.534 | 2.518 |
| Resume reconstruction, seconds | 2.025 | 2.043 | 2.160 |

Both variants matched the original checkpoint, ordered items and incomplete
History on both paths. No speedup established. Separately, 10,000 copies
under 100 new folders decoded to identical operations with 100 singleton
dependency tuples instead of 10,000. Both readers rejected a malformed
dependency block and invalid intended link count.

### Row memory review — 2026-12-31

Diagnostics at `e827e524`, same interpreter and host as the [row study](#sync-and-inventory-row-memory--2026-12-31),
with databases and trees on C:. Drive the desktop task registry over the
real service in one fresh process per input, without WebView2. Use 10-byte
files, 100 per folder, with 31-character relative paths. Open the view and
substitute one change at a time on the live objects. Collect garbage, sum
reachable Python object sizes with shared objects counted once, then undo
the change. Divide by displayed rows. Scratch producer SHA-256 prefix
`77D74B87E867DF06`.

| Open task | Files | Bytes per row | Change alone | Saves |
| --- | ---: | ---: | --- | ---: |
| First Sync, planned | 4,000 | 1,796 | Shared stats / keys / dependencies | 80 / 143 / 55 |
| | | | All three | 278 |
| | | | Scan file records released | 95 |
| | | | Both | 373 |
| Repeat Sync, 3,980 no-ops and 20 updates | 4,000 | 2,256 | Shared stats / keys / dependencies | 79 / 143 / 0 |
| | | | All three | 222 |
| | | | Scan file records released | 333 |
| | | | Both | 555 |
| Executed Sync with automatic Verify | 800 | 2,787 | Equal live results shared | 366 |
| | | | Live results released | 430 |
| Inventory without checksums | 1,500 | 1,566 | Shared evidence and scalars | 170 |
| | | | Derived leaf rollups | 143 |
| Inventory after Baseline | 1,500 | 3,015 | Shared evidence and scalars | 554 |
| | | | Derived leaf rollups | 143 |
| | | | Equal check results shared | 182 |

An earlier version of the probe ran 20,000 files for both plans and 2,500
for the rest. Totals were 1,856, 2,316, 2,682, 1,488 and 2,918 bytes per
row. Savings agreed within one byte, except that releasing live results
saved 407. That version shared path text more widely than O34 describes
on the repeat Sync, so its combined figures there are left out.

The scan and check savings closely match the [further trials](#further-row-memory-trials--2026-12-31).
Removing the desktop's whole copy of a finished check bounds that saving at
366 bytes per row, but the copy also holds the path checks. No product code
implements these changes. Construction peak, latency, private bytes per
change, moves and cloud-only files were not measured.

### Row memory follow-up — 2026-12-31

Diagnostics at `34cbac72` on the three [further trials](#further-row-memory-trials--2026-12-31)
without a row. Same interpreter and host, synthetic files, scratch
substitutions only. SHA-256 prefixes identify the scratch producers.

**Selection** (`471987AEEAA7443F`). Send selection commands through the task
registry over a real service and a first Sync plan, 100 folders. Reused rows
equaled the product's projection after every command. At 100,000 files,
medians of three in one process per variant on a shared host:

| Command | Current, s | Reuse rows, s | Also share the index, s |
| --- | ---: | ---: | ---: |
| Deselect one file | 1.42 | 0.73 | 0.52 |
| Select it again | 1.63 | 0.59 | 0.59 |
| Clear all | 1.74 | 1.90 | 1.73 |
| Select all | 1.91 | 1.93 | 1.39 |

At 30,000 files opening the Plan peaked at 63.2 traced MiB. Deselecting one
file then peaked at 73.9, or 62.6 with either variant. Clear all peaked at
78.0, 74.9 and 72.6. The first command also left a second row index of
38 bytes per row at 100,000 files, which sharing removed. Each command
over the whole plan keeps its operation ids in a receipt until the plan
retires, another 8 bytes per operation each time.

**Inventory construction** (`02F2A13358045D9B`). Process peak commit in MiB
on the [Inventory fixtures](#cold-inventory-projection-acceptance-method),
one fresh process per value, including 68–69 and 84–86 MiB of inputs.
Folder totals only is O33 without a counter list per file and with one
empty rollup shared by notices. Every projection matched the product's
after deriving the missing rollups.

| Variant | 120,000 rows | 240,000 rows |
| --- | ---: | ---: |
| Current | 219.1 | 302.3 |
| Early release | 184.2 | 247.2 |
| Folder totals only | 188.2 | 254.2 |
| Both | 170.1 | 216.3 |
| Both, comparing indexes in place | 161.0 | 203.4 |

Repeats at 120,000 rows stayed within 2 MiB. In a real task with 20,000
synthetic files (`A45567235B48EA8C`), scanning peaked at 33.1 traced MiB,
building the projection at 41.5 and the settled view held 31.8.

**Saved Sync** (`6445F3E22213194A`). Pause an 8,001-copy run with 8,000
settled, then open it from saved work. Bytes per operation:

| State | Plan | Plan and resume state |
| --- | ---: | ---: |
| Paused, before closing | 822 | 1,735 |
| Reopened | 1,252 | 2,587 |
| Reopened, sharing within each record | 903 | 2,238 |
| Reopened, also with a path index | 824 | 2,159 |

O34 alone would take the first plan to 663. Outside the plan, reusing its
ids saved 73, its paths and keys 158, and sharing other equal values 197.
Those were measured without the plan variants. Together they account for
the 852-byte gap. Decoded checkpoints and items matched. The
substitutions ran as Python wrappers, so their decode times say nothing
about an implementation. Unstarted and Verify pauses, private bytes
and a completed resume were not measured.

### Browse and Locations — 2026-12-31

Design diagnostics at `34cbac72`, Windows x64, CPython 3.15.2. Scratch
variants only. Count the Python objects reachable from snapshot and
review once by identity with `sys.getsizeof`, excluding types, code and
enum members. Process private bytes include allocator overhead and other
owners. Times on this shared host have uncontrolled caches.

**Storage.** Use the [integrated walk](#integrated-storage-scan--2026-12-31)
on C: in fresh processes. Compare the retained folder tuple and peak
private bytes through traversal. The second walk stored file indexes
with the serial on the root and pooled exact folder names for that walk.
The live population changed between runs.

| Walk | Folders | Census MiB | Bytes per folder | Traversal peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Current | 789,401 | 279.5 | 371 | 459.8 |
| Shared | 789,409 | 212.5 | 282 | 391.7 |

On the same current census, retrieve children and build the chart for
the root, ten parents with the most children, the midpoint and the last
folder. Searching by parent index took 10.6 ms against 1,094 ms scanning
the tuple. Child positions and charts matched. This excludes live reads
and rendering. On the second census the first summary including a live
root listing took 127 ms then 4.3 ms with that change. The charts matched.

**Comparison.** Use the [mixed fixture](#comparison-view--2026-12-26)
and two variants with 100 paired folders of 999 matching files each,
size 4,096 plus file number, distinct file identities and equal timestamps.
For recorded pairs synthesize separate equal ledger stats with distinct
row ids and no checksums. Compare the retained snapshot and view after
returning to filename order. Share equal unrecorded sides, identical
paths and the scan stat on exact recorded matches.

| Rows | Current MiB | Shared MiB |
| --- | ---: | ---: |
| 150,000 mixed | 105.0 | 96.3 |
| 100,000 matching | 88.0 | 68.1 |
| 100,000 matching, recorded | 177.3 | 150.1 |

A separate service and task registry check with 4,000 files per side in
40 folders reduced the recorded result from 1,810 to 1,539 bytes per row.
Both tasks released their snapshots on close. Separately, on the mixed
fixture, reusing ascending filename order with validation reduced median
view construction from 277 to 208 ms over three pairs. Orders, visible
buffers, summary and a sampled window matched.

**Locations.** Seed 32 one-file locations by CLI in a fresh profile.
Open Locations twice from History in the source host on a private Windows
desktop. Sample renderer process CPU over each opening including 2.4 s
to settle. Both variants issued one list and 32 count reads per opening.
Of 2,080 row visits per opening, the trial repainted 96 by checking the
shell id, selection and count state. Renderer CPU was 313 and 266 ms
before, 109 and 172 ms in the trial. The intervening navigation differed.
Repeat with identical navigation before drawing an acceptance conclusion.

In separate 12-second settled windows, Setup, Browse, Compare, Storage,
History, Locations, Database and Settings made no bridge calls. Host and
WebView2 together used 0–0.65% of one logical processor. A simulated
stalled drive still polled once per second. Going from one blank task to 64 added
about 4 MiB in the host and 43 MiB in the renderer. No rail saving was
measured.

## Disk usage study

Diagnostic only. Compare directory listing EOF, `lstat` EOF and allocated
bytes for a writer, NTFS and WOF compression, sparse, cloned or deduplicated,
tiny resident, hard-linked and online-only files. Use disposable local fixtures
and identify unavailable cases. Check whether stale metadata survives close.

Walk F: twice in fresh processes, listing first and then adding per-file
`lstat`. Use directory identities in both, skip reparse points and the system
Windows directory, and retain aggregate observations only. Report population,
errors, elapsed wall time and whole-process peak working set. Compare modeled
directory retention and wide listings in separate processes. One sample per
shape on a shared host with uncontrolled caches informs the choice of method
and limits. No latency, memory or release threshold follows from these runs.

### System drive and native directory listings — 2026-12-31

**Method.** At `19348daa`, Windows 11 build 26300, CPython 3.15.2 x64,
NTFS. One fresh process per tree on a live machine. Time the [Storage
workflow](WORKFLOWS.md#disk-usage) from `_snapshot` through aggregation
with `perf_counter`, after selecting the root, with an idle checkpoint.
Read whole-process peak working set from GetProcessMemoryInfo, including
startup. Keep aggregate results only. No dispatcher, desktop or file
contents in the walks. Caches were uncontrolled. Both drive walks overlapped
other diagnostics, including native enumeration. Do not subtract timings
to estimate the marginal cost of Windows.

Run Windows explicitly, then C: with the current exclusion, then C: with
only that exclusion disabled. Retain the [scanner's](SCANNER.md#disk-usage-walk)
reparse, identity and error handling. Raise the count ceiling in memory
to 800,000 for the first two trials and two million for the last. All
three would refuse publication at 100,001 today. Here each walk finished
with gaps. Directory counts include the root, unreadable and skipped entries.

| Tree | Seconds | Peak MiB | Directories | Unreadable | Skipped | Files | Logical bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 35.75 | 127.7 | 150,856 | 53 | 0 | 208,945 | 53,448,946,070 |
| C: excluding Windows | 253.16 | 381.1 | 636,251 | 828 | 156 | 849,375 | 284,355,283,798 |
| C: including Windows | 227.55 | 467.6 | 787,110 | 881 | 155 | 1,058,324 | 337,813,689,620 |

The inclusive walk had 396 listed folders with incomplete subtrees.
It reported 349,580,660,736 bytes used. The root table and chart in
`StorageReview._show` took a further 90 ms (39 rows, 31 blocks). Both
live review samples here used descending size instead of the default name order.
The separate Windows scan and its subtree here agreed on counts and bytes.

Time `_storage_guard` including nested `_directory_identity` calls.
Separate probes of earlier components below the root from the current
directory and the two root checks. These nested wall times include
Python path conversion and instrumentation. They cannot all be removed
by changing the listing API.

| Tree | Guard seconds | Ancestor calls | Ancestor seconds | Current directory seconds | Max depth |
| --- | ---: | ---: | ---: | ---: | ---: |
| Windows | 14.76 | 547,647 | 8.40 | 5.03 | 13 |
| C: excluding Windows | 137.75 | 6,653,045 | 102.51 | 23.47 | 174 |
| C: including Windows | 145.14 | 7,351,567 | 113.89 | 18.12 | 174 |

**Repeated paths.** On F: call the real visiting guard for 1,024 siblings
below 14 shared ancestors. Warm A, then ABBAAB. A took 240.7, 241.0,
264.6 ms. B memoized only `to_extended_length_path` within each run
(64 entries, 14,322 hits, 1,038 misses) and took 135.0, 93.6, 96.6 ms.
Every identity was freshly probed and all results matched. With the cache
warm, replacing an ancestor with a new folder at the old path still
failed the identity check. This isolates unusually high prefix reuse.

**Wide tree.** Feed the production fold one million synthetic directory
records with distinct identities, all but the root its direct children.
Use 32-digit names from index × 811 modulo one million, one file per
child of 4,096 + (index modulo 8,192) bytes. Simulate a limited listing
with all snapshot children and no live files. The process peaked at
615.1 MiB through aggregation, 745.3 MiB on first descending size display
and 859.0 MiB after repeating the sort in `StorageReview._show` (2.31 and
2.65 s). No native walk or renderer. This exposes a separate cost of
retaining every child in [limited listings](WORKFLOWS.md#disk-usage).

**Listing comparison.** On WinSxS alone, enumerate the 31,310 immediate
entries including 31,308 directories. Count directories and sum EOF.
Compare A, the current non-following scandir stat, with Python ctypes
adapters for [B, FileIdBothDirectoryInfo](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_both_dir_info)
and [E, FileIdExtdDirectoryInfo](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_extd_dir_info).
Use a shared 64 KiB buffer per process, skip dot entries and decode names.
In EBA ABE BAE order, milliseconds were A 64.6/62.9/65.1, B 79.9/70.6/73.0,
E 51.3/56.2/51.3. All totals agreed. This measures one wide listing,
excluding descendant checks. E also supplies reparse tags and 128-bit IDs.

On F: repeat the [file fixtures](#size-observations--2026-12-27) twice.
Read B then E, then FileStandardInfo. Both listings matched the handle's
allocation for NTFS compression (65,536 of 1,048,576 bytes), a flushed
and read-back sparse file (65,536 of 67,108,864) and one byte (8).
Two exceptions reproduced both times.

- For WOF XPRESS4K both reported zero for a 1 MiB file with ordinary
  archive attributes. The handle and GetCompressedFileSizeW returned
  69,632 bytes. On repetition WofIsExternalFile confirmed provider 2
  and a fresh extended listing still returned zero.
- After appending one byte through one of two hard links, both names
  had the same ID. The other name still listed 1,048,576 allocated bytes
  against 1,052,672 by handle. [Link metadata can lag](https://learn.microsoft.com/en-us/windows/win32/fileio/hard-links-and-junctions).

**Allocation survey.** Substitute E for the Storage directory iterator,
retaining all ancestor probes. Count non-reparse file names before product
name validation. For comparison keep the first EOF and allocation per ID
within one volume in a temporary Python dictionary. This estimates repeated
charges, without assigning ownership of shared files. The probe also
tracked whether a name was under Windows. Peaks include this extra state.

| Tree | Seconds | Peak MiB | Names | Distinct IDs | Allocation by name | Allocation by ID |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | 33.36 | 155.7 | 208,945 | 147,121 | 53,431,813,512 | 41,193,143,912 |
| C: including Windows | 244.12 | 649.6 | 1,058,188 | 985,747 | 335,551,020,544 | 313,515,208,608 |

The Windows walk matched the original census. Its WinSxS table and
chart took 315 ms. The drive census matched the original directory and
file counts and reported 337,813,770,753 logical bytes. The raw stream
also included 140 reparse files and four more names than the census
accepted. Of 72,441 additional names for IDs already seen on the drive,
1,479 crossed the Windows boundary from their first name and 24 disagreed
on size or allocation. Counting by name added 20.52 GiB. The 2,324 compressed names
listed 1,047,995,757 logical and 482,984,240 allocated bytes. The 28 sparse
names listed 599,887,477 and 600,637,440 respectively.

**Combined trial.** Repeat the extended drive survey later with a
256-entry spelling cache and one narrow exception. For nonempty files
reporting zero allocation, exclude reparse, offline, recall, compressed
and sparse entries from the exception. Open the rest for attributes
only with open-reparse-point and no-recall flags. Recheck attributes,
file ID and EOF before using FileStandardInfo allocation. The probe
assumed one volume. A production comparison must also match the
[volume identity](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info).

The walk took 173.36 s and peaked at 661.0 MiB for 787,114 directories
and 1,058,318 accepted file names. The earlier native survey overlapped
another walk and the live population changed. This is a feasibility
sample, not an isolated speedup. Including the subsequent root reread,
the cache had 7,648,261 hits and 1,281,177 misses. All 3,928 exception
checks found positive allocation, totaling 844,881,920 bytes by name
in 514 ms. Their cause was not established. The walk alone measured
336,397,672,024 bytes by ordinary name and 313,657,036,792 bytes by
first ID against 349,585,747,968 bytes used. The difference from used
space includes unknown contributions beyond the file data measured.
Neither allocation nor the difference measures reclaimable space.

The drive's 155 skipped directories comprised 153 mount-point tags and
two symbolic links. No cloud directory tag was observed in the traversed
tree. There was no live OneDrive traversal or hydration test. Windows can
[request directory population](https://learn.microsoft.com/en-us/windows/win32/api/cfapi/ne-cfapi-cf_population_policy_primary)
during enumeration. A future test needs a real provider and independent
[local data measurements](https://learn.microsoft.com/en-us/windows/win32/api/cfapi/nf-cfapi-cfgetplaceholderinfo)
for online-only, partly resident and local files. Neither the folder's
name nor a file's logical size establishes residency.

### Opening Storage directories once — 2026-12-31

At `f95df7a8` on the same host and interpreter, create 512 sibling
directories with one empty file each on F: NTFS, under 0, 12 or 40
common ancestors below the selected root. Precompute paths, chains
and expected volume and child IDs from the parent's handle and extended
listing. Warm A. Time opening and listing all siblings with
`perf_counter`, in ABC BCA CAB order, idle checkpoint. Diagnostic
producer SHA-256 prefix `784DA85E50B4EB8C`.

- A used the [visiting guard and listing](SCANNER.md#disk-usage-walk).
  B added a fresh 256-entry cache of extended path spellings per run.
- C used one [NtOpenFile](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntopenfile)
  per absolute directory path with [OBJ_DONT_REPARSE](https://learn.microsoft.com/en-us/windows/win32/api/ntdef/ns-ntdef-_object_attributes).
  Check attributes and volume and file IDs on the returned handle before
  enumerating that same handle with FileIdExtdDirectoryInfo.

| Common ancestors | A, ms | B, ms | C, ms |
| --- | --- | --- | --- |
| 0 | 32.91 / 33.10 / 33.15 | 31.45 / 28.60 / 28.27 | 27.76 / 25.70 / 25.21 |
| 12 | 138.73 / 127.39 / 128.55 | 65.72 / 66.98 / 62.13 | 27.31 / 26.73 / 29.83 |
| 40 | 515.97 / 478.59 / 492.64 | 156.79 / 169.48 / 157.54 | 28.42 / 27.79 / 27.61 |

All child file names matched. C decoded names and IDs only. It omitted
product entry validation, classification and cancellation. No full walk,
aggregation, mounted root, cloud or other filesystem was tested here.

At depth 12, both A's guard and C refused a junction to the original
tree at either the parent or the child. Both refused a different
parent with a different child. A rejected a different ordinary parent
with the original child moved back to its original path. C accepted
that child. Replacing only the child with a new ordinary directory
reversed those outcomes. A learns the child's identity on the visit.
C compares it with the parent listing. Replacing the guard would change
the [descendant identity policy](SCANNER.md#disk-usage-walk).

### Single-open Storage census — 2026-12-31

At `6cd31059` on the same Windows host, extend the preceding trial to
whole trees in a scratch process. Compare A, the current logical-size
workflow, with B, a single-open prototype on drive-letter NTFS roots.
Use the same root selection and boundary checks. B reads the volume
serial on the root handle and checks each directory's volume and
128-bit ID against the volume and parent listing. Refuse reparse
traversal during open. Check directory attributes before listing.
Skip visible reparse and recall folders and retain the visited ID set.
Validate names and path lengths, count files and sum logical bytes
without making per-file rows. Fold backwards, replacing each directory
in the queue with its immutable result. Both use checked byte addition
and an idle cancellation callback. Producer SHA-256 prefixes
`76BBBFA6AEE58AE5` (walk) and `0FAB78D0E5C8CCF8` (controls).

**Fixed tree.** Under build on F: put 1,024 siblings below 12 common
ancestors with one Unicode file each, lengths cycling from 0 to 250
bytes. Add a second name for one file, an empty `.synctrash` and a
junction. An initial comparison differed on one newly written directory
timestamp. Set and verify ordinary directory times before testing.
Warm A then time ABBAAB in one process through snapshot construction.
A took 368.1, 322.9 and 317.9 ms. B took 89.5, 103.8 and 86.3 ms.
All six snapshots matched the reference, including 1,039 folders,
1,025 file names and 125,691 bytes. The existing root listing matched
between the final B snapshot and the A reference. This did not test a
new focus reader.

**Fault cases.** Between discovering a child and opening it, replace its
parent or the child with a junction to the original directory. B left
the child unreadable and its ancestors partial in both cases, as for a
new ordinary child at the same path. Moving the original child back
under a new ordinary parent preserved its five bytes. Replacing the
selected root invalidated the result. Cancellation with a handle open
and the first excess directory both aborted. All 3,141 successful
single-open prototype handles across the fixture and controls had matching closes.

**Live trees.** Time with `perf_counter` after root selection through the
snapshot. Read whole-process peak working set as above. Run B on Windows,
B on C: including Windows, then A on Windows in fresh processes. Allow
one million directories in the probes. Report gaps and aggregate counts
only. The host was shared and other diagnostics ran during the study.

| Tree | Walk | Seconds | Peak MiB | Directories | Files | Logical bytes | Partial / unreadable / skipped |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows | B | 14.48 | 102.6 | 150,857 | 208,947 | 53,451,800,373 | 24 / 53 / 0 |
| C: including Windows | B | 78.65 | 359.5 | 787,126 | 1,058,325 | 337,814,920,807 | 396 / 881 / 155 |
| Windows | A | 27.74 | 126.0 | 150,857 | 208,947 | 53,451,800,373 | 24 / 53 / 0 |

The drive walk made 786,971 directory open attempts, closed all 786,090
successful handles and encountered four unsupported entries. Its fold
took 1.01 s. The earlier drive measurements used a different live
population. One sample on uncontrolled caches establishes neither a
speedup ratio nor a deadline. The prototype excluded allocation, hard-link
deduplication, the dispatcher and UI. Mounted roots, non-NTFS volumes,
cloud traversal and concurrent review remain untested.

### One Storage traversal — 2026-12-31

At `f50b898d` on the same host, a scratch Python walk with one open per
folder, checked against its parent listing. Metadata reads only, warm and
uncontrolled caches, no dispatcher, retention or UI unless stated. Folders
are listed level by level. Producer SHA-256 prefixes `2EBB8AD8ED8F2BD2`
(walk), `5184BD6B9EC94940` (controls), `E890B94F05C4E68B` (formats),
`023EC7F5EA2EAD4B` (links), `554519B15C5C0CED` (comparison) and
`DE91B33C43988FFA` (retention).

**Open call.** Compare `CreateFileW` with backup semantics and
open-reparse-point against `NtOpenFile` with OBJ_DONT_REPARSE on Windows.
In run order they took 22.23, 15.56 and, for `CreateFileW` again after a
four-worker run, 14.43 s. All totals matched. With the volume and ID check, both refused a replaced child,
a child turned into a junction and a parent redirected to another tree.
`CreateFileW` listed the child when its parent became a junction to the
original folder or when the root lay below a junction. `NtOpenFile`
refused both. A real mounted volume was not tested.

**Formats.** On an exFAT card the ID query and `FileIdExtdDirectoryInfo`
failed with error 87. `FileFullDirectoryInfo` on the same handle worked.
Its walk matched `os.walk` at 18 folders, 10 files and 74,104,097 bytes.
The volume reports no reparse points or hard links. On System32 both formats
gave the same 2,064 folders, 29,140 files, logical and allocated bytes.

**Workers.** Order 2, 4, 8, 4, 2 on Windows took 5.98, 4.11, 5.74, 4.14
and 6.03 s with identical totals. On C: four workers took 72.1 s on the first
pass and 22.0 s later. One worker then took 72.6 s. No rotating disk was
tested. The user set parallel reads aside.

**Population.** C: had 787,089 folders, 981,884 files, 881 unreadable and 82
skipped. A separate `scandir` pass compared 786,126 readable folders by
count and bytes. All but two matched, both by size on a live drive.
One result kept 205 MiB as today's folder objects or 57 MiB as flat
arrays, plus 48 MiB of names. Neither is a limit.

**Shared files.** Allocation by name on C: was 330,354,843,808 bytes.
Of 47,470 file IDs with several names, 47,417 spanned folders. Counting by
name added 20.52 GiB. The fold took 0.86 s with 26 MiB of index arrays.
Charging each shared file to the nearest common folder moved these totals
within Windows, in GiB:

| Folder | By name | Nearest common folder |
| --- | ---: | ---: |
| WinSxS | 20.44 | 10.92 |
| System32 | 14.25 | 9.66 |
| SystemApps | 1.60 | 0.02 |

On C:, 3,928 nonempty files without reparse, cloud, sparse or compressed
attributes listed zero allocation, for 3.01 GiB of logical size. The earlier
[handle queries](#system-drive-and-native-directory-listings--2026-12-31)
found 844,881,920 allocated bytes for the same number of files.

### Integrated Storage scan — 2026-12-31

Use the [earlier method](#system-drive-and-native-directory-listings--2026-12-31)
on the same host. Each run starts a fresh process and times one scan
from the admitted root through `_snapshot`, then `StorageReview.summary`
and the first window of up to 256 rows in default order. Report peak
and current working set after the scan, in MiB including startup.
These are diagnostics on shared hardware with uncontrolled caches.
They exclude dispatch, rendering and interaction. The earlier code at
`4ea23203` uses a diagnostic million-folder ceiling and disables the
Windows exclusion for C: only. The earlier and D12 drive scans overlapped
tests. The live population changed between walks.

**Fixed tree and parity.** On NTFS F: nest 24 folders with one Unicode
file each (0 through 23 bytes), then 2,048 siblings with a Unicode file
each (index modulo 251 bytes). Add empty `.synctrash` and a second name
for the eight-byte file at the root. Set directory times before measuring.
Compare the entire snapshot and all focused listings by hashing their
dataclass representations, including IDs, timestamps and errors.
On exFAT use the existing card without writes.
D11 (`907d5c79`) matched the reference on both trees. The fixed tree
had 2,074 folders, 2,073 file names and 252,064 logical bytes. The card
had 18 folders, 10 files and 74,104,097 bytes. A separate wrapper counted
one listing handle per folder per walk and again per focus. All 4,184
closed. FAT32 and a live mounted volume were not tested.

| Tree and walk | Scan s | Review s | Peak / current MiB | Folders | Files | Logical bytes | Partial / unreadable / skipped |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed earlier | 1.141 | 0.003 | 42.7 / 42.7 | 2,074 | 2,073 | 252,064 | 0 / 0 / 0 |
| Fixed D11 | 0.260 | 0.003 | 42.0 / 42.0 | 2,074 | 2,073 | 252,064 | 0 / 0 / 0 |
| Windows earlier | 25.974 | 0.019 | 126.9 / 118.6 | 150,857 | 208,942 | 53,453,328,042 | 24 / 53 / 0 |
| Windows D12 | 17.733 | 0.020 | 109.1 / 103.8 | 150,857 | 208,942 | 53,453,328,042 | 24 / 53 / 0 |
| C: earlier | 252.649 | 0.161 | 467.2 / 425.0 | 786,256 | 973,677 | 332,546,428,051 | 245 / 892 / 82 |
| C: D12 | 162.764 | 0.113 | 361.7 / 330.7 | 786,737 | 974,462 | 332,561,633,861 | 278 / 881 / 100 |
| Fixed D14 | 0.266 | 0.003 | 42.0 / 42.0 | 2,074 | 2,073 | 252,064 | 0 / 0 / 0 |
| Windows D14 | 20.920 | 0.022 | 114.0 / 108.3 | 150,857 | 208,942 | 53,453,328,042 | 24 / 53 / 0 |
| C: D14 | 105.783 | 0.136 | 464.8 / 392.8 | 787,957 | 977,891 | 332,713,448,454 | 264 / 881 / 94 |

**Integrated estimates.** D14 ran without concurrent tests, in order
fixed tree, exFAT card, Windows and C:. The fixed tree accounted for
259,336 bytes by name. Windows had 53,435,278,728 bytes by name, both
alone and in the drive scan. Counts and logical bytes agreed as well.
On C: the first window returned 38 rows without a listing error.
Subtracting 24,732,976,838 repeated bytes from 333,619,391,973 bytes by
name gave 308,886,415,135 scanned. Of 344,437,764,096 used bytes,
35,551,348,961 remained as other used space. Free space was
153,807,798,272 bytes. The first review retained a process working set
of 392.9 MiB. Diagnostic producer SHA-256 prefix `702CF633398C0F59`.
This run exceeded the exploratory 90 seconds. Cache state, overlapping
work and the changing drive population preclude a controlled speedup
claim. None of the C: runs establishes complete coverage.

**D12 retention.** Repeat the earlier million-folder wide shape through
the actual traversal and fold, substituting decoded entries for native
I/O. Use 999,999 direct children with distinct IDs and one file each.
Feed the workflow the same direct folder names on focus. Separately
supply a flat folder with 32,769 files of 1 through 32,769 bytes. Both
listings switched to descending size. Check the last window after a
second sort. Drop the view and snapshot and collect garbage. Report
whole-process peak / current working set in MiB, including the Python
allocator's retained memory. The measurement excludes native listing
latency and does not establish a deadline for real folders.

| Shape | Scan | First table | Repeat sort | Current after release |
| --- | ---: | ---: | ---: | ---: |
| 999,999 children | 425.5 / 386.2 | 692.5 / 676.2 | 811.3 / 682.4 | 46.5 |
| 4,096 files and omitted row | 41.4 / 40.9 | 46.6 / 44.9 | 46.6 / 45.2 | 43.2 |

The wide scan, first table and second sort took 11.62, 3.06 and
2.43 seconds. The corresponding file case took 11, 48 and 6 ms.
Diagnostic SHA-256 prefixes `296813287E75FD93` (scan and review),
`2ADFAFF3E821435E` (listing handles) and `26DEB1A414FD3865` (retention).

**Allocation check.** On F: compare the listing with independent
`FileStandardInfo` observations. A one-byte file reported 8 bytes.
A compressed 1 MiB file and a sparse 64 MiB file with only the first
64 KiB allocated each reported 65,536. Give one ordinary 65,535-byte
file three names across two folders. All six rows matched, totaling
68,354,046 logical and 327,688 allocated bytes. Simulating drive
classification on that tree gave 131,072 repeated bytes. The exFAT card
reported 74,973,184 allocated bytes with zero repeated. The files and
the folder names were stable for these checks. The scanner used listing
metadata alone.

### Walk and retention observations — 2026-12-27

At `a8fde468`, CPython 3.15.2 x64, Windows build 26300, fixed NTFS F:
(4,000,768,323,584 bytes). Diagnostic producer SHA-256 prefix
`97AC0A5905A97FCD`. Time with `perf_counter` through aggregation, excluding
startup. Read `GetProcessMemoryInfo` PeakWorkingSetSize including startup.
Use an iterative depth-first stack of extended paths and parent indexes,
`os.lstat` on directory pop, one seen set of directory inode numbers,
`os.scandir` and non-following `DirEntry.stat` on each entry. In the second
walk substitute `os.lstat` for the file size source. Accumulate direct counts
and bytes, then fold the directory list backwards. No file contents, per-file
retention, product admission, UI or custody in this comparison.

| Source | Seconds | Peak bytes |
| --- | ---: | ---: |
| Listing | 7.8526 | 35,667,968 |
| Per-file stat | 13.4094 | 35,946,496 |

Each walk counted 42,689 directories including root and 448,587 files,
2,218,325,143,693 logical bytes, at most 25,447 direct entries in a completed
listing, 81 OS errors, 57 policy skips and one repeated directory identity.
These are incomplete censuses. Matching aggregates cannot establish per-path
agreement or explain a repeated identity. The second walk may benefit from
cache warming.

Model a directory-heavy population with slotted records (32-character name,
parent index in groups of 20, identity, nanosecond time, direct count and
bytes, recursive file and folder counts and bytes), identity set and one
case-folded sort of indexes. Model wide folders with increasing size, unique
32-character name and timestamp tuples. Sort all by folded name or stream
through a 4,096-item min-heap and sort survivors by descending size.

| In-memory shape | Seconds | Peak bytes |
| --- | ---: | ---: |
| 100,000 directories | 0.0693 | 81,645,568 |
| 250,000 directories | 0.1781 | 173,887,488 |
| 32,768 files | 0.0180 | 30,769,152 |
| 100,000 files | 0.0372 | 53,260,288 |
| Largest 4,096 of 1,200,000 files | 0.5303 | 20,684,800 |

The heap retained sizes 1,196,904 through 1,200,999 by construction.
Names start in lexical order. These shapes omit native enumeration, path
depth, worst-case names, concurrent tasks and presentation overhead.
The heap model starts empty. It excludes the peak during conversion from
a full listing. The walk excluded entries exposing the reparse attribute,
which would also exclude cloud files showing it. It used inode numbers as
a proxy for production directory identity.

### Storage scan and sort diagnostics — 2026-12-27

At `9ae7a7fd`, CPython 3.15.2 x64, Windows build 26300. Three consecutive
runs per case on a shared host, uncontrolled caches, no acceptance threshold.
The timings below cover Python calls, excluding startup and fixture creation.

- On F: under the repository's build directory, give each of 256 direct
  subfolders one empty file. After admitting the selected folder, time
  `walk_storage` and its nested root checks with `perf_counter_ns`.
  All 257 folders listed in 329, 303 and 340 ms. The 258 calls to
  `_storage_root_identity` per walk accounted for 88.8%, 90.0% and 90.0%
  of wall time, including root admission. Probe SHA-256 prefix
  `BAF1137F1F0D`. This is a nested local folder. A whole drive, a deep
  tree or a directory full of files may give very different results.
  Any reuse must still detect root replacement and enforce the
  [root authority rules](ARCHITECTURE.md#33-root-authority).
- Time `StorageReview._show` for descending size with all sizes equal.
  Use names `photo_NNNNNN.jpeg` numbered by index times 811 modulo
  population. For 32,768 files, median time was 63 ms. For 99,999
  subfolders in limited mode it was 245 ms. Replacing the checked key
  with `fold_validated_path` in the probe gave 48 and 149 ms and the
  same order. Probe SHA-256 prefix `25A8788E8739`. The substitution ran
  second. ASCII ties do not establish equivalence for other input or
  justify skipping validation. No production scan or sort rules changed.

### Storage root validation experiment — 2026-12-27

**Recommendation.** Try a [confirmed root hold](ARCHITECTURE.md#33-root-authority)
during the directory walk if temporarily blocking rename and removal
is acceptable. Keep focused listings independent. Reusing the lexical
component list alone saved little on deep roots. A hold helps when
many folders repeat the same checks. It adds work for a single child
and offers no benefit to a file-only scan.

**Method.** At `014af8da`, CPython 3.15.2 x64 on Windows build 26300,
one process on local NTFS F:, disposable fixtures under build. Diagnostic
only, shared host and uncontrolled caches. SHA-256 prefixes
`1087AA7393CED7D2` (timing probe) and `DD7186156501EEB0` (fault driver).
After initial root selection, time the probe's `run` with `perf_counter_ns`.
This includes the [Storage workflow](WORKFLOWS.md#disk-usage) through
aggregation and any temporary function substitution and restoration.
That overhead matters most on small trees. Exclude scheduling, display
and focused reads. Use three-byte files, the selected folder five
components below the drive unless specified, and an idle cancellation
callback.

- **Current** uses the existing scanner. **Lexical** memoizes only
  `lexical_path_chain` for this walk. All native checks still run.
- **Held** leaves the first listing unchanged. At the first eligible
  child, require a drive-letter anchor matching the reviewed mount.
  Recheck the root before opening, capture the drive GUID, acquire
  `hold_root`, fully admit again, compare the folder identity and
  confirm the handle's final path. Use full checks on unconfirmed
  roots. Before each child, compare the current `volume_name` GUID,
  require ordinary attributes on the confirmed handle and run the
  unchanged descendant guards. Recheck the GUID and fully validate
  the root at the end. Release before aggregation, including on errors.
  The probe substituted functions in its own process. A product change
  would keep the handle local to [the walk](SCANNER.md#disk-usage-walk).

**Median milliseconds.** Warm the current scanner, take a reference,
warm each variant, then rotate the three starting positions twice.
All 144 measured snapshots equaled their reference, including identities,
timestamps and coverage. The measured fixtures used fixed, verified
timestamps for all descendant directories.

| Tree | Current | Lexical | Held |
| --- | ---: | ---: | ---: |
| Empty | 1.89 | 1.93 | 2.01 |
| One child, one file | 3.04 | 2.83 | 4.15 |
| Four children, one file each | 7.13 | 7.29 | 5.69 |
| 256 children, one file each | 350.73 | 314.74 | 61.82 |
| 12 branches 16 levels deep, one file per leaf | 296.15 | 288.21 | 84.90 |
| 2,048 direct files | 8.06 | 10.23 | 8.13 |
| 64 children, 32 files each | 99.15 | 79.69 | 27.38 |
| 256 children, root ten levels deeper | 770.49 | 765.16 | 72.89 |

<details>
<summary>Six samples per variant in milliseconds, in table order</summary>

| Tree | Current | Lexical | Held |
| --- | --- | --- | --- |
| single | 1.701, 1.82, 1.953, 1.746, 2.514, 3.451 | 1.722, 2.122, 1.787, 1.762, 2.068, 3.528 | 1.771, 1.939, 1.967, 2.06, 2.909, 3.579 |
| one | 3.328, 3.001, 2.99, 3.069, 2.787, 3.074 | 2.848, 2.913, 3.285, 2.728, 2.598, 2.809 | 5.479, 4.537, 4.148, 3.999, 4.143, 3.994 |
| four | 8.794, 5.67, 6.902, 6.649, 7.364, 13.741 | 9.439, 6.671, 5.683, 13.406, 7.912, 6.379 | 5.362, 5.344, 5.413, 9.206, 5.957, 7.273 |
| wide | 370.385, 446.156, 314.257, 331.078, 320.506, 380.184 | 325.034, 318.874, 297.855, 297.66, 310.61, 328.337 | 52.864, 64.302, 67.99, 52.968, 59.331, 72.017 |
| nested | 288.838, 303.465, 245.226, 325.969, 322.452, 284.834 | 276.873, 309.543, 249.081, 249.582, 301.737, 299.548 | 87.205, 93.853, 96.576, 81.913, 74.51, 82.588 |
| files | 15.701, 8.018, 7.967, 8.101, 7.721, 12.145 | 13.092, 10.407, 8.451, 9.248, 10.056, 12.083 | 10.709, 8.189, 7.689, 8.07, 10.075, 7.66 |
| mixed | 110.905, 98.162, 100.128, 96.499, 100.21, 72.166 | 86.472, 97.641, 75.062, 76.629, 78.699, 80.69 | 28.998, 27.989, 26.779, 20.81, 29.088, 20.882 |
| long | 774.235, 795.413, 754.153, 682.023, 766.753, 826.433 | 683.744, 698.33, 767.088, 763.233, 768.694, 822.767 | 71.586, 72.776, 73.006, 77.173, 74.968, 70.408 |

</details>

**Superseded probes** (excluded from the table).

- On the wide tree, snapshot equality failed during held warm-up
  (`6699BE2C0048DB19`). A diagnostic repeat (reconstructed source prefix
  `DCAA3A98A04081EA`) found the first difference in `d000-00`. Its
  modification time changed from 1798362989605140100 to 1798362989605935100
  ns. The current scanner then returned the same snapshot as the prototype.
  Cause unknown. Fixed descendant times and warmed the listing before
  taking a new reference. Kept full equality.
- On a three-child tree, the first prototype (`4DA08F996553CA8C`,
  driver `29EEC1B9D48C9BAF`) let the unreadable-child handler turn both
  a failed attribute query and a changed drive GUID into partial results.
  Each case opened three listings. The revised probe refused both after
  the root listing alone and published nothing.

**Failure behavior.** The timed version separates held-root failures
from child failures. Its 12 controls covered normal completion, a
replacement before startup, failed handle acquisition, a case alias,
a failed attribute query, a changed GUID before a child and at the final guard,
disconnect, cancellation, a lowered directory limit, a junction and
denied child access. The two fallback cases completed with full checks.
Root failures, cancellation and the limit published nothing. The
last two cases retained partial coverage. The attribute,
drive, access and acquisition failures were injected. No physical card
swap, nested volume mount, whole-drive scan or other filesystem was tested.

**User impact.** Windows denied renaming the root and its parent during
the confirmed hold. Both could be renamed after every control. A hold
can also delay Safely Remove ([DEFENSE](DEFENSE.md#21-supported-environment-and-trusted-computing-base)).
The experiment makes a transient failed held-root check refuse the scan.
A production proposal should keep that decision explicit, test the
fallback and final guard, and preserve cancellation and handle release.
No production behavior or acceptance threshold changed.

### Storage without a root hold — 2026-12-27

**Finding.** The user's start, end and failure checks were fastest
on the folder-heavy trees. A temporary replacement with readable
children could supply bytes to a result marked complete. The choice
is whether to accept that exposure for a read-only census.

**Precedent.** Sync and Compare use the [full scanner](SCANNER.md#walking-rules).
It checks the root chain and volume before and after traversal. On
a denied child listing, the production scanner recorded an enumeration
warning, visited the next sibling and only then checked the root and
volume again. It does not recheck the root on every child failure.
[Storage](SCANNER.md#disk-usage-walk) also checks the selected directory
identity where available and restricts access to local drives.

**Method.** At `c3ed2aed`, one CPython 3.15.2 x64 process on local NTFS F:,
Windows build 26300. Recreated six of the preceding experiment's eight
tree shapes with fixed descendant directory timestamps, an idle
cancellation callback and the same shared-host limitations. Scans read
metadata only. SHA-256 prefixes `0815DAD39265A881` for the comparison and
`ABAB1EDBBA297857` for controls. Specialize the production walk in the
probe process. Keep checks below the root, limits, entry classification
and aggregation. Focused listings remain independent.

- **Current** runs the unchanged walk. **Held** uses the preceding
  experiment's confirmed hold and checks the drive GUID at each child.
  For this comparison Held also revalidates on child failure as below.
- **Bracket** fully checks the root before listing it, after the walk
  and immediately after a child directory guard or enumeration fails.
  Failed revalidation aborts before the next sibling. An isolated entry
  gap still marks incomplete coverage.
- **Light** adds a comparison of the DOS drive target and a no-follow
  check of the selected directory's identity before each child. This
  probe covers ordinary drive-anchored NTFS folders only. It cannot
  replace full mount and volume verification, check every component
  above the selected folder or supply an identity on unsupported media.

**Median milliseconds.** With variant setup outside the timer,
time `_snapshot` including any handle acquisition and release. Warm
the scanner, take a reference and warm each variant. Rotate the four
starting positions forwards and then backwards. All 192 timed snapshots
equaled their references. Use these paired results for comparisons.
The preceding experiment used a separate run and timing boundary.

| Tree | Current | Held | Bracket | Light |
| --- | ---: | ---: | ---: | ---: |
| One child, one file | 3.36 | 4.84 | 1.96 | 2.08 |
| 256 children, one file each | 270.19 | 45.79 | 22.18 | 28.69 |
| 12 branches, 16 levels, one file per leaf | 231.49 | 64.25 | 44.18 | 48.50 |
| 2,048 direct files | 6.92 | 6.95 | 6.87 | 6.98 |
| 64 children, 32 files each | 73.66 | 20.38 | 12.06 | 15.35 |
| 256 children, root ten levels deeper | 650.28 | 57.20 | 28.00 | 34.18 |

<details>
<summary>Eight samples per variant in milliseconds, in table order</summary>

| Tree | Current | Held | Bracket | Light |
| --- | --- | --- | --- | --- |
| one | 2.74, 3.571, 2.786, 3.76, 2.869, 3.888, 3.141, 3.575 | 3.992, 7.236, 3.882, 5.006, 5.897, 5.955, 4.669, 4.109 | 2.176, 1.971, 2.42, 1.842, 1.998, 1.927, 1.877, 1.945 | 3.162, 1.982, 2.128, 2.248, 1.973, 2.097, 2.053, 1.993 |
| wide | 264.45, 306.788, 273.459, 335.945, 315.412, 258.957, 266.604, 266.923 | 50.368, 46.111, 45.475, 77.291, 44.04, 44.981, 47.397, 45.187 | 22.315, 21.551, 31.307, 21.23, 22.444, 23.843, 22.033, 22.042 | 27.846, 26.602, 31.687, 35.519, 26.942, 33.484, 29.528, 27.08 |
| nested | 234.323, 225.134, 265.532, 229.638, 229.111, 249.59, 223.434, 233.333 | 64.843, 64.081, 61.698, 62.931, 70.606, 64.86, 64.411, 60.452 | 62.36, 41.926, 42.634, 44.481, 41.173, 48.73, 43.888, 53.079 | 48.948, 46.181, 47.358, 56.503, 48.503, 48.492, 47.138, 77.837 |
| files | 10.407, 6.958, 6.802, 7.013, 6.88, 6.737, 7.403, 6.717 | 6.896, 11.783, 7.116, 6.757, 6.974, 6.952, 6.939, 6.898 | 6.894, 7.729, 6.837, 6.78, 6.851, 7.056, 8.102, 6.797 | 6.851, 7.043, 6.912, 7.952, 6.844, 6.848, 7.055, 7.413 |
| mixed | 73.115, 96.57, 85.783, 70.359, 70.744, 72.976, 81.305, 74.204 | 18.926, 21.288, 19.84, 21.095, 21.262, 19.74, 20.93, 18.36 | 12.033, 25.819, 11.709, 11.64, 12.083, 12.885, 14.37, 11.17 | 14.974, 17.751, 15.732, 13.43, 22.96, 12.952, 12.853, 17.687 |
| long | 650.801, 689.496, 650.63, 608.649, 658.798, 637.802, 649.923, 629.135 | 62.143, 58.182, 54.611, 56.227, 54.207, 68.544, 54.853, 72.648 | 30.257, 28.593, 27.799, 26.601, 28.289, 28.208, 26.935, 26.808 | 36.822, 33.37, 32.292, 33.52, 36.252, 32.165, 36.957, 34.849 |

</details>

**Replacement controls.** Two child folders held three bytes each.
Between child listings, rename the selected folder and put a second tree
with matching child names and eleven bytes per child at the same path.
Restore the original before the final check.

| Variant | Observation |
| --- | --- |
| Current | Detected the mismatch, skipped the second child and returned three bytes with incomplete coverage. |
| Held | Windows denied the rename. The walk returned the original six bytes. |
| Bracket | Both listings succeeded. The walk reported fourteen bytes with complete coverage. |
| Light | Refused before listing the replacement child. |

With the replacement left in place after the initial listing, Bracket
read both replacement children and discarded the result at the end.
A denied first child with a valid root allowed the second child to
contribute three bytes with incomplete coverage. Combining the denial
with a changed root refused the walk immediately. Replacement before
startup, cancellation and the folder limit published nothing. A replaced
ancestor below the root kept its nested folder out of the census.

A folder replacement can redirect metadata reads before the final
check. Its frequency in ordinary use is unknown. Administrative volume
remapping falls outside the [supported environment](DEFENSE.md#21-supported-environment-and-trusted-computing-base).
No drive was remapped. Both no-hold variants departed from the admission
rule at `c3ed2aed`. The subsequent [Storage policy](SCANNER.md#disk-usage-walk)
uses boundary checks alone, omitting Bracket's recheck on child failure.
These timings describe the prototypes.

### Size observations — 2026-12-27

Same host and interpreter, F: NTFS with 4,096-byte clusters. Two disposable
fixture runs as the current user (sandbox link creation denied on an earlier
partial attempt). Final probe SHA-256 prefix `36D0A523A176788B` added a second
link check and sparse readback. In order, take a new non-following listing
stat, `os.lstat`, a new read handle's FileStandardInfo EOF and AllocationSize,
then GetCompressedFileSizeW after closing that handle. Both EOF queries after
the listing agreed. Values in bytes, common to both runs unless indicated.

| Fixture state | Listing | EOF | AllocationSize | Compressed API |
| --- | ---: | ---: | ---: | ---: |
| Open unbuffered writer after 1 MiB | 0 then 1048576 across runs | 1048576 | 1048576 | 1048576 |
| Append one byte and fsync, still open | 1048577 | 1048577 | 1056768 | 1048577 |
| After close | 1048577 | 1048577 | 1052672 | 1048577 |
| One byte | 1 | 1 | 8 | 1 |
| Hard links A and B initially, each | 8192 | 8192 | 8192 | 8192 |
| B after appending one byte via A and closing | 8192 | 8193 | 12288 | 8193 |
| A after checking B | 8193 | 8193 | 12288 | 8193 |
| NTFS compressed | 1048576 | 1048576 | 65536 | 65536 |
| WOF XPRESS4K | 1048576 | 1048576 | 69632 | 69632 |
| Sparse, last byte written, closed | 67108864 | 67108864 | 0 | 0 |
| Sparse after readback and fsync, run two | 67108864 | 67108864 | 65536 | 65536 |

Write repeated A bytes and append B. Verify links with `samestat` and link
count two. B matched A on a later check in run two after intervening opens.
This cannot show that relisting alone repairs stale sizes. Tiny file residency
is inferred from retrieval pointers returning error 38 at VCN zero versus two
extents for the closed writer. Use `compact /C` on separate 1 MiB files,
adding `/EXE:XPRESS4K` for WOF. Confirm the NTFS compression flag and WOF
external provider 2 respectively. Set sparse before seeking to byte 67,108,863
and writing A. Run two verified that byte before flushing. Allocation can
change after close too. The volume lacked block refcount support. Deduplication
and online-only placeholders had no available fixtures.

## Desktop pause at session end

The user set the [exit preparation budget](INTERFACES.md#closing-the-desktop)
on 2026-12-26. This is empirical cross-layer acceptance (DEFENSE §7,
Tier 3). Time the call to `prepare_desktop_exit` at a cooperative checkpoint
in one desktop Sync with 75,000 completed copies and one remaining.
Include checkpoint construction, History flush, recovery write and
dispatcher acknowledgement. Check durable recovery after reopening.
Exclude setup, work before the pause, later service disposal and reopening.
Use the Windows [reference profile](#reference-profile-and-collection)
and local build volume. Synthetic scanner and executor results stand in
for file I/O. This is neither an actual Windows sign-out nor a power cut.

Use [pause_gate](TOOLS.md#performance-drivers) on a clean frozen revision.
One newly admitted Sync selects 75,001 copies of 4,096 bytes with linked
Verify enabled. Generate numbered RAW names, timestamps and publication
evidence from the fixture seed and index. Substitute observation and
preflight, simulate 75,000 settlements through real session events and
History, then enter the executor at the last copy. Poll the cooperative
checkpoint at 1 ms intervals. Measure with `monotonic_ns` through real
executor cleanup and save. Reopen a new service in the same child and
compare the full checkpoint, result sequence, identities and History counts.

The v2 receipt links each interpreter to its Windows venv launcher.
Use separate calibration (seed 1) and holdout inputs (101 through 105).
Calibration checks the method only. The maximum of five fresh
holdout processes must be below 2,000,000,000 ns, without rounding,
discarding outliers or retuning. This reserves one second of the three
for work outside this measurement. Report range and median alongside
the maximum. Other loads and the one-second stretch target are diagnostic.
Renew on relevant changes to the save path, fixture, runtime or checker.

**2026-12-26 result** ([EV-0070](../evidence/EV-0070/README.md)).
At `c60673a6` on Windows 11 Pro build 26300 without WebView2, the five
holdouts ranged from 1.693 to 1.729 s, median 1.713 s. The maximum
(also nearest-rank p95) passed with 271 ms to spare. None reached the
one-second target. Five samples cannot establish worst-case latency.
All five reopened with the same checkpoint and ordered results. In a
separate single comparison with seed 7, preparation fell from 4.182 s
at `ee17f620` to 1.652 s at `cc4643b8`. The recovery database shrank
from 168.4 to 22.0 MiB. Reopening still took about 11 s.

**2026-12-26 renewal** ([EV-0071](../evidence/EV-0071/README.md)).
At `5b23bd6f` the same five-seed method and reference environment
(Windows 11 Pro build 26300, no WebView2) gave 1.093–1.145 s with
median 1.118 s, down 35% from 1.713 s. The maximum, also nearest-rank
p95, passed with 855 ms to spare. All five restored the same checkpoint
and ordered results. None reached one second. The recovery database
measured about 20.7 MiB and reopening took 9.8–10.0 s outside the timer.

**Post-C renewal** ([EV-0073](../evidence/EV-0073/README.md)). At
`e0dbc6b7` the same five-seed gate passed in 1.105–1.161 s with median
1.119 s. All five reopened exactly in 7.45–7.66 s outside the timer.
None met the optional one-second preparation target.

**O8 renewal** ([EV-0079](../evidence/EV-0079/README.md)). At
`ce937c42` calibration took 1.180 s. The five holdouts took 1.186–1.222 s,
median 1.192 s. The maximum passed with 778,022,600 ns to spare. All
five restored exactly in 7.13–7.23 s outside the timer. None met the
optional one-second target. This measures uncontended service preparation.
The [controller trials](#recovery-visibility-and-run-opening--2026-12-30)
exercise the separate one-second History wait.

## Opening saved work

[EV-0072](../evidence/EV-0072/README.md) compares `d438066b` and
`e0dbc6b7` on the same Windows machine without WebView2. Use the pause
fixture with seed 7, 90,000 completed copies and one remaining. After
service restore, time registry opening through review installation or
Resume reconstruction through checkpoint installation. Alternate three
fresh processes per path. Read Windows peak working set on return.

| Path | Before median | After median | Before peak MiB | After peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Full open | 13.618 s | 8.924 s | 616–617 | 416 |
| Resume reconstruction | 11.839 s | 7.197 s | 617–618 | 342–344 |

Full open improved 34% and missed both exploratory goals of eight and
five seconds. A separate single Resume through command acceptance took
10.133 s before and 7.201 s after, with the worker blocked before custody.
Exact checkpoint, ordered results and History checks passed.

In a separate full open per build, start a rail read and Pause all on
receipt of the first frame. Both previously waited 13.015 s. Both
returned within 12 ms of opening starting after the change. Those single
observations are diagnostic. The behavioral tests stall reconstruction
and require unrelated work to finish before allowing it to continue.
No opening measurement changes the desktop exit gate.

### Saved Sync after S38 — 2026-12-28

Repeat the same seed-7 workload and timing boundaries on the reference
machine without WebView2. Use one pause created before S38 with 90,000
completed copies and one left. Compare `ad64e556` (A) and `56b860d6` (B)
in ABBAAB order, full then Resume in separate fresh processes each time.
Report median seconds (range) and peak working set ranges on return.
These shared-host diagnostics have three samples per cell. The time
ranges overlap on both paths. Eight seconds remains exploratory.
[Drivers, observations and verification](../evidence/EV-0078/README.md).

| Path | Before s | After s | Before peak MiB | After peak MiB |
| --- | ---: | ---: | ---: | ---: |
| Full open | 8.296 (8.208–8.350) | 8.244 (8.169–8.285) | 418.0–418.6 | 415.7–416.8 |
| Resume reconstruction | 6.805 (6.775–6.814) | 6.745 (6.724–6.803) | 344.4–345.9 | 343.4–345.0 |

Both revisions and paths agreed on the exact checkpoint, ordered items
and incomplete History with no duplicates or rejections. In a separate
open per revision, the rail read and Pause all both finished within
11 ms of open entry. One Resume command per revision reached acceptance
in 6.748 and 6.751 s with worker custody blocked. Neither observation
estimates tail latency.

One instrumented open per path on B spent 6.150 s (full) and 6.131 s
(Resume) inside decoding and validation. In full open this included
2.955 s through binding and typed row reconstruction before Plan
construction, 1.169 s recomputing the fingerprint, 0.093 s deriving
selection and 1.879 s restoring the continuation and ordered results.
Review projection and view construction added 1.285 and 0.196 s.
Resume omitted both.

To isolate grouping, reuse the verified plan prefix and compare
individual records with preassembled arrays of up to 64 in memory
(ABBAAB, three fresh processes each). Decode and check canonical bytes
for 90,001 assignments and 90,001 operations without dependencies.
The median combined JSON loop fell from 1.140 s (1.133–1.148) to
0.784 s (0.765–0.806). The 0.356 s difference excludes forming arrays,
storage, decompression, typed validation and review. Subtracting it from
the full-open median would leave only 0.112 s under eight seconds.
No grouped end-to-end open was measured.

**Decision.** Stop here for M2. This narrow potential saving does not
justify another saved layout. Queue v2 and v3 share a compressed plan
prefix. Re-pausing can reuse that exact prefix. A new layout would have
to distinguish old and new prefixes even after cache eviction, preserve
v1–v3 reads and account for older readers retiring an unknown started
input to interrupted Setup. It would also need to preserve dependency
ordering, frame and plan bounds, cancellation frequency, checksum
exhaustion, commitments and exact ordered recovery, and renew the
[exit gate](#desktop-pause-at-session-end) if the save path changes.

## Reference profile and collection

The BR-G-42 reference machine is Windows 11 Pro x64, i7-13700K
(16 cores/24 logical processors), 63.7 GiB RAM and WD_BLACK SN850X 4 TB NVMe
for repository, fixtures and SQLite, on AC power with no unrelated sustained
workload. The [release repair renewal](#r3-release-repair-renewal--predeclared-2026-11-10)
selects CPython 3.15.2 x64 and SQLite 3.53.4 on the same machine under DEFENSE §7.
The [2026-11-09 acceptance](#r3-acceptance-result--2026-11-09) keeps its ratified
CPython 3.13.17 and SQLite 3.50.4 identity. Earlier CPython 3.13.14 evidence
likewise retains its measured profile.
Warm p95 uses at least 30
samples; cold maxima use at least five fresh-process or cold-projection
samples. Record raw samples, source/runtime/profile, fixture seed, statistic,
child count, p95 and maximum. These identify reference evidence, not exact-
version launch admission. DEFENSE §7 governs changed-profile decisions.
Record the actual OS build with every collection and WebView2 version
when used. Keep both in retained summaries. Windows minor/build and
WebView2 versions are advisory within the supported profile. A change
alone needs no approval, benchmark update, recalibration or recollection
and leaves existing acceptance in place. Investigate evidence of a
regression after an update. Earlier results keep their measured identities.
The five-child counts describe historical acceptance collections and any
separately retained gate; a selected optional Plan/UI case below is a single
diagnostic child, not a replacement aggregate.

The Plan corpus has 100,000 operations plus up to 20,000 structural/group/
ghost rows; the information-heavy variant adds 120,000 notices for 240,000
projection rows. It has depth 32, prior-path ancestors, seed 0x4E414D49,
stable typed-code cycling, indexed ASCII paths, null initial detail and
duplicate occurrences. Sort cases cover balanced/widest siblings, tied or
unavailable keys, Unicode names, both directions and reset. Changed-sort
and unchanged windows remain separate; memory samples include retained
state and construction overlap. A seventh view after six populated views
exercises bounded retention without prescribing a cache mechanism. Key,
projection, comparator, index, publication or retention changes reopen
affected evidence. The source-owned runtime admission bounds are independent.
The 2026-10-07 shared Plan fixture correction supplies each RECASE with a
same-parent prior leaf that differs only in case and its existing expected stat
(indices 3 and 12 exchange RECASE/NOOP kinds, so numeric filename witnesses are
unchanged). Population, kind counts, path depth, sibling geometry, selection
facts and raw sort witnesses are unchanged; artifact digest and plan fingerprint
differ. Historical authorities and timing receipts retain their original bytes
and producer identity and do not describe the corrected fixture, so affected
observations must be fresh. No timing baseline is accepted by this correction.

## Release resource method

The completed SH-G-15 v1 schedule is implemented by
`tools/performance/resources.py`; `validate_resources.py` independently computes
the historical yardstick verdict. INTERFACES owns the user's scoped acceptance,
including its distinction from the raw FAIL and later partial collections.
Freeze the actual installed archive, source/bundle identity, native/runtime and
driver/checker inputs before collection. Do not pool builds or profiles.

| Frozen family | Population and repetitions |
| --- | --- |
| Startup | Three fresh processes without and three with DevTools; blank app, 180-second startup idle. |
| Scale | Three fresh 10k and three 100k processes; deterministic 32-byte files, 100 per directory, immutable shared source per size and new targets. |
| Payload | One process: supplied 1 × 4 GiB then 64 × 4 MiB groups, distinct new targets. |
| Repeated use | Three fresh processes; 100 sync/verify/Close cycles of 1,000 × 4 KiB, ten changed files per later cycle and expected preserved versions. |
| Open idle | One reviewed 10k sync followed by a 60-minute open-task observation. |

Observe the owned host and runtime descendants by stable process identity,
including unknown roles, with passive private-byte/CPU/handle/GUI-object samples.
Private bytes are not working set or GPU VRAM; independent role medians need
not sum to a median total. Sampled peaks are lower bounds on transient peaks.
Native control binds the actual owned window and exact action; foreground/input
refusal is an invalid driver attempt, not a product result. No repeated UIA
polling, concurrent tests/builds/hashing or active instrumentation belongs in a
hands-off statistic window. Use isolated app state and registered new fixtures;
the supplied F: benchmark corpus is read-only, not an update fixture.

The validator uses final spans of 60 seconds for startup, 30 for initial/final
idle, 10 for closed tasks, 15 for Plan/executed-open, and 3,000 for the long idle
(omit its first ten minutes). Its source owns minimum coverage/gap validation.
Soak uses cycles 21–100, ordinary least-squares slope and last-20 minus first-20
median shift; do not pool time samples as independent fresh processes. Record
all samples, selected windows, missing observations, observer duration, runtime
changes and exact statistics. Separate declared warm-up from discarded evidence.

The historical yardsticks include 2,048 MiB work peak, 0.2 MiB/cycle soak slope
and 20 MiB retained shift. They remain unchanged diagnostic predicates in the
validator; user acceptance is recorded separately below. A missing scheduled
profile/window remains incomplete, even if every present row meets its predicate.
Use the predeclared procedure and frozen checker rather than deriving a new
passing budget from the same observations.

Witness exact reviewed paths/operations and destructive confirmation before
execution. After timed phases, independently compare full namespace/content,
preserved versions, supplied-source metadata and extracted bundle identity.
Hash outside the measured interval. Every expected task Close and normal
exit/empty owned Job is a separate witness. Forced Job termination is not a
normal close. An observer failure does not authorize killing an active mutation;
preserve state and apply the repository's safety/recovery rules.

Early November's manual/automatic pilot matrix was superseded by this completed
17-run schedule. It must not be presented as fully measured: old long-path,
eight-retained-task and combined-corpus proposals did not acquire acceptance
merely by being listed. Multi-task attribution below is a separate diagnostic.
Changed product, producer, checker, driver, dependency, runtime or accepted
machine/profile reopens affected evidence under DEFENSE; unchanged source bytes
alone do not authorize evidence reuse.

## R3 timing collection

### R3 acceptance collection — predeclared 2026-11-09

R3 maps the open timing obligations by owner before any acceptance sample:

| Obligation | Owner and limit | Collection | Statistic |
| --- | --- | --- | --- |
| Cold Inventory projection | PRESENTATION 3 s / 6 s maximum | Existing `tools.performance.inventory --collect` and `validate_inventory`, five fresh children per case; renewal needed because `b2e872e6` changed gating `core` sources | Per-case maximum |
| History release | HISTORY 3 s summary; 500 ms p95 / 1 s maximum per 256-row page | `python -m tools.performance.release_timing collect`, five fresh `history release` children | Maximum of ten summary readings; pooled nearest-rank p95 and maximum over 200 item and 200 event page samples |
| Bridge event | BRIDGE 100 ms p95 / 250 ms max reliable/terminal; 1 s / 2 s progress; no Gap | Same collector, five fresh `bridge-event installed` children | Worst child p95 and overall maximum per stream; every child `passed`, `measurement_valid`, runtime/machine profile match and clean archive scope |
| Plan and execution UI | Advisory under DEFENSE §7 | Not collected; the named 2026-11-09 diagnostics are the comparison | None |
| SH-G-15 | INTERFACES; user judgment on measured behavior | R4 resource schedule on the rebuilt candidate | Not R3 |

All collections run once, on one clean revision, on the reference profile with
CPython 3.13.17, AC power and no concurrent task, test or build work. Children
are never retried. `python -m tools.performance.release_timing validate DIR` is the
separate checker: it requires exactly five complete children per case, the
collection revision with a clean tree in every report, and recomputes each
statistic from the raw reports. Any invalid child or exceeded limit fails R3;
a rerun needs a recorded cause and a new collection directory. Raw reports and
Inventory child logs are working output under ignored `build/` and are not
retained; the validation JSON, with
each report's SHA-256, and the Inventory compact raw/validation JSON are
promoted unchanged into an `evidence/` record
([EV-0039](../evidence/EV-0039/README.md) for both R3 collections).

### R3 release repair renewal — predeclared 2026-11-10

The [approved repair](obsolete/M1_REGISTER.md#approved-release-repair--2026-11-10) selects
official Windows x64 CPython 3.15.2 with SQLite 3.53.4. The installed bridge
child uses pywebview 6.2.1, pythonnet 3.2.1 and the selected package dependency
set. Record the actual interpreter, SQLite, WebView2, CLR and package versions
alongside the reference machine facts, AC power and quiet desktop. Collect
after the input changes settle on one clean commit. Build and install each
archived wheel against the selected dependencies in a fresh environment.

The prior R3 collection procedure and limits above carry forward. Inventory
uses five cold children for each of the two cases and its separate validator.
History and installed bridge events use five fresh children apiece with the
existing BR-G-42 checker. Keep failed attempts and do not retry individual
children. Record results with distinct filenames and preserve the 2026-11-09
receipts, budgets, fixture and statistics. The live SH-G-8 custody drift guard
runs on CPython 3.15.2 and xxhash 4.1.0 against the same frozen ceiling.
Calibration and holdout, closed in [EV-0054](../evidence/EV-0054/README.md),
retain their CPython 3.13 qualifier, original raw receipts and source closure.
The current guard leaves that empirical claim scoped to the historical profile. SH-G-15 runs separately on the rebuilt
release package.

### R3 release repair result — 2026-11-10

The renewed collection passes on clean `cfeac2d9`, with the runtime above, the
reference machine, AC power and a user-confirmed quiet desktop. All twenty timed
children completed without retries.

| Obligation | Children | Result 2026-11-10, `cfeac2d9` | Unchanged limit |
| --- | ---: | ---: | ---: |
| Inventory cold base / information-heavy | 5 / 5 | max 1.479 / 2.114 s | 3 / 6 s |
| History 50-run summary | 5 (10 readings) | max 1.681 s | 3 s |
| History item / event pages | 5 (200 each) | p95 18.93 / 19.30 ms; max 33.82 / 29.81 ms | 500 ms / 1 s |
| Bridge reliable/terminal | 5 (3,100 events) | worst p95 6 ms; max 51 ms; no Gap | 100 / 250 ms |
| Bridge progress | 5 (7,490 events) | worst p95 42 ms; max 47 ms; monotonic | 1 / 2 s |

History's worst normal commit was 54.03 ms; maximum pending state was 256
events / 109,568 bytes, with recording and audit assertions satisfied.
Receipts: [Inventory raw](../evidence/EV-0039/r3_inventory_cold_20261110_raw.json),
[Inventory verdict](../evidence/EV-0039/r3_inventory_cold_20261110_validation.json),
[History/bridge verdict](../evidence/EV-0039/r3_br_g_42_validation_20261110.json)
and [EV-0032](../evidence/EV-0032/README.md) (identity, profile, commands,
review; full reports and logs were not retained). These results renew the named
timing gates only, not SH-G-15 or a universal speed claim.

### R3 acceptance result — 2026-11-09

The original clean `cbb07d5f` five-child collections, on CPython 3.13.17 /
SQLite 3.50.4, passed without retries. Inventory maxima were 1.623/2.297
seconds, History summary 1.736 seconds, item/event page p95 21.2/20.8 ms and
maxima 23.5/22.1 ms, bridge reliable worst p95/max 10/40 ms and progress
45/51 ms. It remains historical profile-qualified acceptance, not the serviced
runtime's receipt; relevant source/profile changes require renewal.
[Inventory raw](../evidence/EV-0039/r3_inventory_cold_20261109_raw.json),
[validation](../evidence/EV-0039/r3_inventory_cold_20261109_validation.json),
[History/bridge validation](../evidence/EV-0039/r3_br_g_42_validation_20261109.json)
and [EV-0030](../evidence/EV-0030/README.md); raw reports and Inventory child
logs were not retained.

## Cold inventory projection acceptance method

PRESENTATION owns the retained base 3 s / information-heavy 6 s maxima. The
inventory maxima remain fixed acceptance criteria; optional Plan/UI diagnostics
do not replace or close this gate. The dedicated
`python -m tools.performance.inventory --check` command validates its
full deterministic fixtures without collecting timing. Acceptance collection
uses `--collect --profile PATH` only after confirming the actual reference
profile above, AC power and absence of unrelated sustained workload. The profile
JSON records `captured_at`, OS name/build, CPU, physical/logical core counts,
memory GiB, repository device and explicit `reference_profile_confirmed`,
`ac_power` and `no_unrelated_sustained_workload` facts. A changed or unverified
profile needs a DEFENSE §7 disposition before it can close acceptance.

The inventory corpus uses seed `0x4E414D49`, 100,000 typed file rows and 20,000
synthetic folders, five files per folder, for 120,000 displayed rows excluding
the internal root. Raw sizes are 7 and mtimes 11; every fifth row retains typed
verify-provenance attestation, giving 20,000 evidence rows. The information-heavy
variant adds 120,000 typed warnings with indexed paths, bounded indexed detail
and a stable ScanWarningCode cycle, for 240,000 displayed rows. These populations
are fixture facts, not a new total-row admission wall.

Each fresh child imports the product, constructs complete input tuples and runs
`gc.collect()` before the clock. One interval surrounds only the real
`build_inventory_projection` call, including its tree, indexes, rollups and
validation. Startup, input generation, sibling view sorting, window/detail work
and post-build correctness are outside it. GC remains enabled at its recorded
normal setting. Post-build checks cover every subject/warning, exact populations,
current/attested evidence, aggregate counts/bytes, warning attachment and index
exclusion, plus independent path-derived first/middle/last folder membership.
Wrong or unfinished construction invalidates the sample regardless of elapsed time.

The collector launches five sequential fresh child processes per case, one cold
sample each. Raw JSON and stdout/stderr record launch argv, repository cwd,
invocation identity, Popen-launched and child/parent process ids, sample membership, nanoseconds,
fixture seed, runtime/GC, candidate revision/dirty context and source SHA-256
bindings. A direct child's id matches the launched id and its parent is the
collector; a Windows venv redirector child's parent matches the launched id.
Process ids may be reused; matching launch receipts substantiate actual
collector launches without claiming cryptographic protection. Per-case maximum
is the predeclared statistic; minimum/maximum dispersion accompanies it. The
separate `python -m tools.performance.validate_inventory RAW_JSON` checker
requires all ten matching samples and compares maxima with 3/6 seconds. Its
acceptance checks remain active under optimized Python; the collector requires
a normal interpreter so fixture assertions cannot disappear.

The finite gating source corpus is the collector/fixture and separate checker;
`workflows/inventory_projection.py` and `node_tree.py`; `core/models.py`,
`evidence.py`, `integrity.py`, `pathing.py`, `scalars.py` and `review.py`; and
`db/repositories.py` for row facts and derived verification state. These own the
construction, type, scalar/path or property calls exercised by this interval.
Unrelated facade/runtime/executor imports, Plan sorting and later view work are
outside it; their edits alone do not invalidate cold construction evidence.
Changed gating files, fixture, producer/checker/driver, Python/dependencies or
accepted machine/profile require fresh affected samples.

This local, predeclared named-reference criterion uses Tier 2 under DEFENSE §7:
promote the validated raw/validation JSON unchanged into an `evidence/`
record; raw child logs are working output under ignored `build/inventory-cold/`
and are not retained. Every run has a fresh exclusive
directory; failures remain incomplete and neither reports nor validator results
are overwritten. Samples apply only to the recorded profile and five children,
without universal latency, memory or complexity claims. No acceptance samples
are claimed merely by adding this method or passing correctness-only controls.

### Earlier cold Inventory results

| Recorded candidate/profile | Base / information-heavy maximum, five children each | Authority |
| --- | --- | --- |
| `ec3865c`-based source hashes, 2026-10-01 | 1.9712401 / 2.8123806 s | `m1_9_inventory_cold_{raw,validation}.json`. |
| Clean `cbf73a4f`, CPython 3.13.17, 2026-10-30 | 1.6487122 / 2.2893115 s | `m1_closeout_inventory_cold_20261030_{raw,validation}.json`; same accepted reference machine, AC/quiet. |

Both pairs are retired to Git; [EV-0039](../evidence/EV-0039/README.md) lists their
commits and hashes. The first collector
attempt rejected venv-redirector identity before admission; its failure was not
timing acceptance. Five launches and source/driver/checker closure were checked
for each successful collection. No isolated speed comparison follows different
revisions/runtimes or unrelated working-tree changes outside the timed corpus.

## Table-loading diagnostic method — GUI-C5
This diagnostic has no latency SLO, tail percentile or release ceiling. The
suggested 40 ms jumps and 100 ms bursts are hypotheses, not acceptance criteria.

**Byte-counter observer (BC1, 2026-10-07).** The original C5 collector wrapped
every byte-budget consume call, so its capture and round-trip timings overstate
the uninstrumented loop's cost by an uncalibrated amount; preserve those raw
results as original-method diagnostics. BC1 observes the actual budget at capture
scope, without wrapping consume, and recollects the unchanged-product baseline
before the bulk-counter comparison, with the same six-child corpus, runtime,
profile and observer ([EV-0008](../evidence/EV-0008/README.md)). BC1's counter
uses 4,096-character chunks, with the original scalar rules only for a chunk that
fails encoding or byte admission; its bounded design probe compares mixed
escapes, control characters, UTF-8 widths, emoji, noncharacters and surrogates
with the old counter, including remaining budgets and exception
precedence/context. Exact byte/custody tests remain behavior gates,
independently of speed; design microbenchmarks do not diagnose user latency.
Remaining-capture, row-field, DOM-stage and steady-scroll profiling is separate
from these headline timings and authorizes no additional product optimization.

The original baseline followed GUI-C4 (`3c984b6`) before Inventory request
coalescing; new observations bind the current installed product separately. The
finite corpus is the existing base
Plan fixture (120,000 projection nodes; 119,968 visible rootless rows) and base
Inventory fixture (120,001 projection nodes including root; 120,000 displayed
rows). No information-heavy collection is required. C1's complete-envelope
proofs remain the authority for the unchanged 256-row / 8 MiB bounds.

`tools/performance/table_loading.py` and its adjacent browser probe reuse the
installed headed runner in `plan.py`, `_child.py`'s Windows Job/deadline, the
rootless Plan fixture settlement in `execution_receipt.py`, and `inventory.py`'s
base input/correctness functions. The driver imports no collected test module.
Inventory starts/releases a real empty-root inventory task, then supplies the
complete synthetic base projection at the existing lifecycle projection seam.
Both projections and initial view states are constructed before table timing;
the real registry, view, bridge, native encoding and browser renderers remain.
These are table-loading diagnostics, not filesystem scan or cold projection
measurements. Host startup, fixture construction and initial projection/view
publication are excluded and have no duration reported by this collector.

Collection uses a newly installed disposable C5 wheel environment, never a
prior retained installed test environment. Its `site-packages` contains the
explicit ownership marker `.namisync-table-loading-owned.json` with purpose
`GUI-C5 disposable installed measurement`. Before collection, retain the wheel
and installation identity, dependency versions and observed host profile as
`c5-host-profile.json` beside the output. Actual viewport, device pixel ratio,
theme, motion, forced colors, document visibility/focus and row geometry are
recorded by each child. Scratch UI preferences select Light through the real
cosmetic owner; normal motion, ordinary colors, hidden Details and 24px rows
are checked, not assumed. Document focus is not native foreground ownership.
Power and unrelated workload facts stay explicitly unobserved unless verified;
this diagnostic does not borrow cold-projection profile acceptance.

The baseline is three fresh sequential children for each component: six
children total. Each child records one initial table load and three repetitions
of each of five fixed classes. There are three initial and nine warm observations
per class/component. Report each child and the median/minimum/maximum; no sparse
p95 claim. Per-child and component summaries group existing phases and byte
counts by gesture, each with count/median/minimum/maximum. Setup requests with
no gesture tag remain raw but are excluded from aggregates; DOM summaries use
only adopted responses. Request-phase sample counts can differ from the three
or nine gesture counts. Nested phases remain separate and unsummed. A
representative one-child `--probe` for each component validates the real installed
seam before the six-child baseline and is not part of that baseline's samples.

The browser script is frozen before collection. Every warm gesture resets to
scroll index 0 and waits for current full viewport coverage and settled window
reads over two frames. Sequential crossing sets index 256; a long jump sets
60,000. Covered return sets 10,000, waits one animation frame, then sets 0.
The burst sets 5,000 / 10,000 / 15,000 / 20,000 / 25,000 / 30,000 / 35,000 /
40,000, one target per animation frame. Each keyboard repetition resets to 0
and settles, then sets scroll index 20,032 and settles. It records the actual
setup first/last viewport indices and retained window offset. The SN2 method
correlates that window with a completed, adopted setup read and checks that it
covers index 20,032 through `ceil((20032 * 24 + measured viewport height) / 24) - 1`.
It activates the first retained row outside timing, synchronously restores the
setup scroll position after activation's normal reveal, focuses with preventScroll,
and waits for the review's local active node, the tree's active descendant,
the visible and accessible row highlight and viewport coverage to agree.
Activation of this loaded row must issue no replacement window. Plain click
and keyboard travel must issue no host highlight mutation. It then dispatches ArrowUp
to target the validated setup offset minus one. Setup geometry and target
and setup request identity are retained in the raw sample. The offset must stay
unchanged through activation, with the original viewport and selected row checked
again before timing; the method does not manufacture a user scroll to
the window edge, which would itself trigger directional prefetch. Earlier C5/SW
receipts used fixed component placement and explicitly scrolled to that edge;
SN2 compares both product variants with the revised method. These are synthetic DOM scroll/click/key
gestures through production handlers, not native keyboard acceptance evidence.
Existing installed journeys retain native keyboard authority.

Initial timing begins at the first eligible production review load after fixture
publication. Its bounded frame observer starts before window completion. Warm
timing begins immediately before its first input; observation includes all eight
burst frames. Landing requires the actual scroll viewport's first index to match
the final target, or the exact active and highlighted row within the viewport for keyboard, with current owner,
matching DOM row identities, at most 256 rows and complete viewport coverage.
The first two such actual recorded frames are coverage/paint-opportunity
observations independently of outstanding requests. Coverage can therefore be
visible while obsolete reads are still pending. A separate bounded settlement
wait requires final target coverage and zero outstanding reads, then checks again
after one frame for full request accounting. `settlement_ns` includes that final
frame; `pending` describes the second visible frame and `settlement_pending` the
final accounting boundary. Raw uncovered intervals end at the first paint
opportunity. These observations do not measure actual compositor presentation. Raw uncovered
frame intervals, request count/concurrency, offsets, action/view ownership and
discarded responses identify remaining gaps. Keyboard timing includes the
bounded read across the window edge. Deferred Details reads do not determine
when the row lands or when window accounting settles.

Browser `performance.now()` measures the viewport-intent callback (or direct
window call when no callback owns it) to native submission, direct call readiness
wait, native round trip, actual pywebview JSON decode, bridge response-entry through
envelope/token validation and schema settlement,
accepted DOM adoption and frame coverage. Python `perf_counter_ns()` measures
native dispatcher entry to prepared-handler entry, registry total and inner
view window construction, bridge capture/projection, and actual pywebview
`json.dumps` response encoding. The latter forwards the original encoder; it
does not time a substitute serialization. Canonical response-budget bytes come
from actual budget consumption. Native JSON-wrapper bytes and complete escaped
callback-script bytes are separate actual artifacts; script bytes include their
callback framing. Encoding time covers JSON encoding, not callback escaping or
native evaluation. Host thread/lock queue wait is initially unobserved.

Python spans and browser decode nest within the browser round trip. Inner view
construction nests within registry total. Never add those overlapping values
into one latency or subtract clocks from different processes. Failed actions,
missing phases/owners, wrong profiles, recorder overflow or unfinished children
invalidate evidence independently of speed. The recorder uses the actual bridge
settlement error, not a response's `current` disposition as proof of admission.
Incomplete receipts surface their bounded actual error before profile validation;
the first failed native response (already limited by C1's complete envelope)
and all raw child/asset evidence remain retained. No artificial response delay is
used in measurements. Record original/instrumented/restored asset bytes and
SHA-256 identities; parent-owned restoration runs even after child termination.
Exact-anchor drift refuses before installed writes. Product inputs, fixtures,
driver/helpers, Python and loaded native/browser/runtime versions bind evidence;
changed dependencies require affected observations. The collection wrapper
retains and compares the finite product/fixture/tool/helper inputs and installed
wheel identity before and after collection, including C4 geometry.

Commands, run only after inputs freeze and headed coordination:

```powershell
.\.venv\Scripts\python.exe -m tools.performance.table_loading --check
# Use the fresh installed interpreter for the probe and baseline; the fresh
# study folder must already contain c5-host-profile.json.
$evidenceRoot = (Resolve-Path build/<study-folder>).Path
python -m tools.performance.table_loading --probe plan-base --installed-root SITE_PACKAGES --output "$evidenceRoot/c5-representative-plan.json"
python -m tools performance table-loading plan-base --installed-root SITE_PACKAGES --json "$evidenceRoot/c5-baseline-plan.json"
python -m tools performance table-loading inventory-base --installed-root SITE_PACKAGES --json "$evidenceRoot/c5-baseline-inventory.json"
```

Reports and raw child/asset evidence use fresh paths under ignored `build/`.
`tests/tools/test_table_loading_performance.py` supplies independent fixture/action,
encoding/budget and failure/restoration controls without timing acceptance.
Its tree probe checks that DOM timing starts before the admitted window
paints rows and ends with those rows attached on ordinary and preferred-row
commits. The hook precedes scroll and focus restoration. Stale generations and
standalone progress repaints do not start this interval.
Keep baseline and candidate inputs explicit when remeasuring. Historical
coalescing/prefetch results below do not prescribe another product change.

### SW continuous-scroll follow-up method — 2026-10-09

Retained evidence: [EV-0036](../evidence/EV-0036/README.md), as per-workload
statistics; the raw frames, requests and manifests preserved below during the
study were not retained. Compare the BC1
bulk-counter product baseline with compatible-scroll adoption using the same
updated collector, installed fixture, profile and dependency pins. Freeze inputs
and serialize timings after functional checks; preserve raw frames, requests,
source/install manifests and original/instrumented/restored assets.

The standard eight-input burst retains its first-input-to-coverage interval,
which includes scripted input time and is not post-input latency. Also report
last-input-to-coverage, frame opportunity and settlement, retaining all input
timestamps and their observed spacing rather than assuming a display refresh
rate. A frame opportunity is not measured compositor presentation.

The steady diagnostic uses three fresh installed children per page, each with
240 and 1,000 rows/second trajectories from index 20,000: eight elapsed-time
seconds forward and four reverse. Set scrollTop and let browser scroll events
drive production handlers; omit the earlier intrusive DOM/layout stage probes.
Retain desired/readback indices, frame-sampled ownership and coverage, uncovered
intervals/total/longest gap, read/discard counts, maximum concurrency and final
settlement. Require the existing one-read/256-row bounds and correct final
coverage, with a 180-second child containment bound. Report per-child values
and medians/ranges, not p95 or a latency acceptance threshold. This corpus does
not certify native wheel cadence or compositor output. Baseline and candidate
use identical measurement dependencies; source-anchor changes require explicit
consumer migration with exact-match controls, never silently skipped hooks.

Assess one-window edge-margin prefetch only after the adoption comparison.
The separate key-cache experiment uses cold bounded per-capture caches, exact
byte/error/partial-budget comparisons and unwrapped real-window captures;
profile separately. Row-schema and renderer changes remain deferred.

### Down-hold diagnostic method — 2026-12-02

A scratch probe, kept with its driver and analyzers in
[EV-0050](../evidence/EV-0050/README.md), reuses this collector's installed
runner, base fixtures, asset hooks and restoration and replaces only the
browser driver. Two fresh children per component and build each run six holds
alternating 33 and 50 ms cadences: settle at index 20,032, click that row and
wait for its authoritative highlight and focus, then dispatch 60 synthetic
ArrowDown `keydown` events on the focused element from a fixed timer schedule.
Every animation frame samples the highlighted, active and focused rows and the
first visible row; every bridge command is recorded. A paint is a frame whose
marker row changed. Report paint intervals, rows per paint, adopted window
reads, keydown-to-painted and last-key-to-final-row times, lost presses and
command counts per hold, without a latency threshold. Frame samples are not
compositor presentation and synthetic keys are not native key repeat;
Shift+Arrow holds and expanded Details are not covered.

## Selected Plan and execution UI observations

Run an optional case through `python -m tools performance --list`, then
`python -m tools performance FAMILY CASE --json build/REPORT.json`. Installed
Execution-receipt and execution-ui cases also require `--installed-root`
pointing to the wheel's `site-packages`; a relative path resolves from the
invoking directory. The driver executes the real component or installed headed
endpoint in a bounded child and writes one report plus a sibling raw child log.
The report names the case, fixture/action correctness, raw samples, current
revision/dirty state and runtime. Failure or timeout is an incomplete report
with a nonzero command exit; an elapsed time cannot turn a wrong or unfinished
action into a successful observation. Each invocation is a diagnostic sample,
not an acceptance run or a new speed/memory guarantee. Historical targets remain comparison context only.

The Plan fixture uses seed `0x4E414D49`, 100,000 operations, 120,000 base
projection rows and a 240,000-row information-heavy variant with 120,000
warnings. It exercises depth 32, prior-path rows, widest siblings, raw-key
order, selection and actual changed/unchanged views. The public Plan cases
are component measurements selected by metric IDs in the frozen [compact contract](../tools/performance/plan_contract.json);
the receipt/UI adapters own the current installed headed cases. The contract's
`artifacts` paths name files since retired to Git and listed in
[EV-0039](../evidence/EV-0039/README.md); no driver reads them.
Cold cases retain one sample; warm cases retain six. The optional projection
memory case measures retained construction overlap but does not certify a
fixed object graph or SH-G-15. Functional tests independently check fixture
counts, sibling/order witnesses, exact selection membership, scoped actions,
typed replies, settlement and false fast responses. Counted-work tests remain
in the owning presentation/interface tests.

Four Plan component observations use the delivered rootless public view while
the frozen historical contract records the earlier rootful view: unchanged
window total 239,999 rather than 240,000, hostile search two rather than three
visible rows, and memory-overlap base/staged window totals 119,999/239,999.
The changed-collapse case now collapses the visible prior-move group and
reads its 256-row window, instead of collapsing the hidden synthetic Plan root.
Those endpoints are not direct apples-to-apples latency comparisons with the
old rootful observations. The underlying 120,000/240,000 projection populations
and the other contract correctness witnesses remain checked; no historical JSON
or contract byte was rewritten.

The M1-8 receipt adapter settles the installed rootless public view with
119,968 visible rows from 120,000 projection nodes: the initially collapsed
prior group hides its 31 descendants. Its first group attaches at root and
targets `target00\…\target30`; the independently derived `NamiSyncPriorV1`
identity includes request, old-ancestor and that target-parent path. It has no
visible first child while collapsed. Its prior rows retain the historical
fixture population; changed projection/helper bytes require
fresh observations rather than authenticating the old receipts. Each selected
receipt case uses six samples after an equivalent untimed warmup. The execution
UI adapter keeps eight cold click-feedback and five warm receipt endpoints;
cold cases have one sample and warm cases six. Its guarded JavaScript probe is
`tools/performance/execution_ui_probe.mjs`. It observes actual command/reply
identity and first-frame feedback, verifies eventual settlement, and rejects
refusal, unrelated state and missing dispatch. These observations use the
installed host and do not exercise filesystem execution as a timing endpoint.
For the seven adapted command-feedback cases, the current receipt accepts
either a pending frame or an already accepted successor frame, with all other
action/fixture fields still exact. The child and parent validate that current
receipt; the frozen historical busy/pending-frame JSON remains unchanged.
Control successor frames match the leading status message, because the status
line may append control guidance. Start settlement binds the task summary's
`plan_request_id` to the reviewed Plan and its `request_id` and session to the
typed start receipt. The parent accepts a warm control receipt only as the
page's exact typed reply: accepted, named action, `accepted` code, that action's
before/after states and the expected session.

For a fresh installed observation, build and install a wheel into a separate
tool-owned directory and pass that installation as `--installed-root`. The
selected runner checks that NamiSync imports from the installed tree; the
project Python supplies development dependencies. Record the wheel and
installation used alongside the JSON, and preserve the raw log when diagnosing
failure. The 300-second child deadline is containment, not a latency target.

The M1-7 [compact contract](../tools/performance/plan_contract.json), the
M1-8 [P2](../evidence/EV-0039/m1_8_execution_receipt_result.json) and
[U-v2](../evidence/EV-0039/m1_8_execution_ui_result.json) results, and the
files retired to Git and listed in [EV-0039](../evidence/EV-0039/README.md)
remain byte-identical historical evidence at their stated revisions. Their
readiness children, collection indexes, source-hash certificates and legacy
validators were retired from current execution by AB-2: they neither
authenticate a new checkout nor prescribe a new selected case.

## Executor and verifier methods

### Executor measurements

```powershell
.\.venv\Scripts\python.exe -m tools executor E:\Corpus E:\RigWork --repeat 5
.\.venv\Scripts\python.exe -m tools executor E:\Corpus E:\RigWork --prepare-each --repeat 5
.\.venv\Scripts\python.exe -m tools executor E:\Corpus E:\RigWork --template E:\PreState --verify-readback
```

Without `--template`, the default repeated benchmark prepares one static plan
in memory. The target must be empty and the selected plan may contain only
MKDIR and absent-target COPY operations. The harness first performs an exact
owned-target reset, then scans, plans, and selects once. Every sample receives a
fresh `ExecutionSet`, run ID, event tape, recorder, backend, and filesystem
adapter. Unless `--no-preflight` is explicit, the first fresh set is preflighted
immediately before execution; later samples reset the target and execute a new
set without replanning or re-preflighting. Execution time still covers the
complete public executor call, including copy publication, metadata, recording,
and final directory finishing. Output-manifest validation/publication and reset
receipts happen outside `execute_seconds`.

Every repeated sample must publish the same operation-keyed digest and size
evidence. After the last sample the harness rescans the source and requires the
complete source snapshot to match preparation; any membership, identity, stat,
or digest drift invalidates the batch. The plan is never serialized. Use
`--prepare-each` to rescan, replan, and preflight every empty-target sample.
Template workloads always prepare each sample because rematerialization changes
target identities; update, delete, NOOP, and other target-dependent plans are
therefore never fed through the static-plan path. Template setup time is
reported separately from scan, plan, preflight, and execution time. Supplying
`--prepare-each` with `--template` is refused because it would be a misleading
no-op.

The executor's published digest comparison detects same-stat content changes
between samples. Content changed after preparation but before the first sample,
with all scanned stat fields deliberately restored and then held stable, is not
distinguishable without another full plan-time content read; use a quiescent
source corpus.

Pipeline diagnostics are enabled by default in the tools while remaining off by
default in production. The harness samples each copy because
`NativeCopyBackend.last_metrics` retains only the most recent one. Reports
include reader blocking, writer starvation, payload high-water, reserved bytes,
chosen chunk sizes, and copy-backend wall time. `--no-metrics` disables both the
executor diagnostics and the per-copy timing wrapper. With diagnostics enabled,
each accepted sample prints copy count and bytes, summed backend wall time,
executor time outside the copy backends, summed reader-blocked and
writer-starved time, maximum payload high-water, reserved bytes, and the
distinct chunk sizes used. Detailed metrics therefore remain useful without a
JSON report.

Every selected operation must settle with a complete successful terminal
result whose typed items agree with the reviewed operation paths and outcomes,
non-degraded recording/audit, and complete invariant-valid published evidence.
A NOOP's normal `SKIPPED` outcome is accepted. Plans with safety exclusions and
any other failed, deferred, incomplete, degraded, or drifted sample invalidate
the whole batch.

All accepted raw samples are retained in order without report-time rounding.
For repeated runs the console prints N, minimum, median, and maximum execution
time plus the median of the per-sample throughput values. No percentile,
outlier deletion, or implicit warm-up discard is applied.

`--verify-readback` prints its own result even without `--json`. Zero candidates
is valid for an all-NOOP/non-copy plan; otherwise every published candidate and
byte must verify with non-degraded recording.

### Benchmark reports

Console output is the artifact-free default. `--json PATH` opt-in publishes one
versioned JSON document for the complete valid invocation, not one JSONL row per
sample. The envelope separately owns configuration, one-time batch preparation,
post-batch validation, ordered raw samples, and the N/minimum/median/maximum
summary; static-plan samples do not duplicate scan, plan, or preflight time. It
also records the plan and policy fingerprints. The document is written to a
private same-directory temporary, flushed, and atomically renamed only after
every sample and drift check succeeds. Executor reports are published only
after exact workspace cleanup succeeds, except that explicit `--keep` retains
the validated manifest-owned workspace and records that choice before report
publication. A failed later sample or required cleanup leaves no final or
partial report.

The destination is create-exclusive. An existing ordinary single-link file is
preserved unless `--replace-report` is explicit, and its identity is revalidated
immediately before atomic replacement. The exact published path is printed.
There is no implicit append, rotation, time-based deletion, or report cleanup;
the operator chooses the path and retention period.

A quantitative claim must retain the report together with the source fixture
(including generator specification and seed when applicable), source/target
roots, empty-target/static-plan profile, operation mix, correspondence,
deletion/preflight/diagnostic flags, runtime/dependency versions, OS, concurrent
load, and storage/device topology. Relevant scaling axes are file count, size
distribution and total bytes, directory shape, operation mix, source/target
device topology, and repeat count; chunk or memory settings are axes only when
varied. The report records rig configuration and raw samples, but it cannot
discover every environmental receipt automatically.

### Verifier measurements

```powershell
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --mode baseline
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --baselines primed --repeat 5
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --seed-baselines --sidecar E:\RigEvidence\corpus.baseline.jsonl
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --baselines sidecar --sidecar E:\RigEvidence\corpus.baseline.jsonl
```

For `--mode verify`, the evidence-source matrix is:

| `--baselines` | Setup | Required result | Batch fixture anchor |
| --- | --- | --- | --- |
| `primed` (default) | one in-process baseline pass | `VERIFIED` | priming evidence |
| `sidecar` | prior `--seed-baselines` pass | `VERIFIED` | validated sidecar evidence |
| `synthetic` | deliberately wrong digest | `MISMATCHED` | setup scan |
| `none` | no prior evidence | `BASELINED` | first accepted sample |

Baseline mode always runs bare despite the parser's default baseline-source
value. Baseline and rebaseline modes require homogeneous `BASELINED` results;
when rebaseline is given an evidence source, that source still anchors its
fixture even though the new attestations are the measured output.
Synthetic mismatch is an intentional successful measurement because comparison
happens only after the full read-and-hash loop. Every other mixed, shortened,
modified, erroneous, or degraded result invalidates the sample. Incomplete
scans, unsupported entries, and canonical-path collisions are refused before
measurement. Outcome IDs and final item/byte totals must exactly cover the
selection. Priming requires exactly one applied attestation per scanned file.
Every measured scan must have the same canonical keys and stat subjects as its
setup evidence, or as the first sample when no setup evidence exists. Primed
and synthetic in-process anchors require exact `FileStat` equality; a sidecar
uses its declared portable or bound core matching predicate. This
closes the gap between a priming/sidecar scan and the timed pass instead of
allowing a shorter corpus to remain all-`VERIFIED`. For baseline, rebaseline,
and no-baseline verification, every repeated sample must also produce identical
operation-keyed content evidence, detecting same-stat content drift after the
first sample when the real hasher is active. `--null-hasher` deliberately makes
that content evidence constant for hash-cost isolation, so its source must stay
quiescent; stat and membership drift still refuse. Any detected fixture drift
invalidates the whole batch and suppresses its report.

Reader instrumentation remains enabled by default. Each accepted sample prints
open time, read time, and verifier time outside those calls; `--no-tap` removes
that split. Repeated verifier batches print N, minimum, median, and maximum run
time plus median sample throughput. Baseline preparation is labeled and timed
separately as setup, not silently counted as a sample. Reports retain that setup
receipt, and sidecar-backed reports include the explicit path, validation
counts, and stored identity mode.

### Sidecars

Baseline persistence is separate retained input evidence, not benchmark output.
Both `--seed-baselines` and `--baselines sidecar` require an explicit `--sidecar
PATH`; the CLI never infers `<corpus>.baseline.jsonl`. A seed write uses a
same-directory temporary and create-exclusive atomic publication. Existing
sidecars are preserved unless `--replace-sidecar` is explicit. Replacement
captures the ordinary single-link destination identity before the potentially
long priming pass and revalidates that same occupant immediately before atomic
publication; a file swapped in during priming is preserved and refused.
Workspace `clean` never guesses or removes a sidecar.

Seeding is a distinct evidence-creation action. It runs exactly one untapped
baseline pass and rejects incompatible repeat, mode, baseline-source, tap, and
report settings instead of silently ignoring them. `--identity` and
`--replace-sidecar` apply only to seeding.

Loads require an explicit format and identity mode, exact row schemas without
duplicate JSON members, XXH3-128 evidence, complete key coverage, and a fresh
stat match through the same pure core predicate used by verifier classification.
The active `namisync-rig-baseline-2` format stores a bound Windows file index as
canonical `FileIndex128` decimal text, never a JSON number. Version-1 sidecars
are refused at the format boundary and must be reseeded explicitly.

`portable` identity compares kind, size, and mtime and survives relocation.
`bound` additionally requires volume serial and file index for every row; it
never silently falls back to portable matching. Relocation must preserve
`mtime_ns`.

### Isolating hash cost

`--null-hasher` consumes every chunk but returns a constant digest. With primed
baselines, both passes use that same hasher and still reach `VERIFIED`:

```powershell
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --baselines primed
.\.venv\Scripts\python.exe -m tools verifier E:\Corpus --baselines primed --null-hasher
```

Verifier sidecar plus `--null-hasher` is refused because a real sidecar and a
constant digest would create a misleading mismatch. `--no-tap` removes the
per-chunk reader timing when clean wall-clock measurements matter more than the
open/read split. The timing decorator forwards the authority-bound reader seam,
so enabling the tap cannot downgrade a reviewed native read to the unbound
custom-reader route. Its authority-bound subtype is used only when the wrapped
reader supports that protocol; the base tap preserves an unbound custom
reader's ordinary `open(root, path)` capability.

### Cache honesty

The verifier uses Windows unbuffered reads, so its numbers are cache-honest by
construction. Executor reads use the buffer cache; repeated reads of the same
source are warm and are not comparable to first-touch throughput. A static-plan
batch is specifically a buffered repeated-source/warm-profile observation; the
preparation reuse does not make it a cold or first-touch benchmark.

### Corpus generation and cleanup

```powershell
.\.venv\Scripts\python.exe -m tools generate E:\Corpus "2000@4KiB,200@1MiB,4@256MiB" --seed 7
.\.venv\Scripts\python.exe -m tools clean E:\Corpus --dry-run
.\.venv\Scripts\python.exe -m tools clean E:\Corpus
.\.venv\Scripts\python.exe -m tools clean E:\LegacyRigWork --force-all
```

Generation accepts a new or empty directory, or a directory carrying a valid
bound marker plus an exact output manifest. Each successful run publishes the
generated file and directory set into that manifest. Regeneration removes only
the validated recorded set, so the same seed and specification produce the same
complete tree; an unlisted descendant refuses replacement and is preserved.

Ordinary `clean` requires an existing valid marker and either an empty root or
an exact output manifest. It never creates or adopts a workspace merely because
the command was given a path. Reports and verifier sidecars are operator-owned
artifacts outside the root and are never guessed or removed by workspace
cleanup.

`--repeat` must be positive. Accepted iterations print their raw summary and a
repeated batch prints its aggregate. `--json PATH` writes the one atomic batch
report described above. Unsafe configuration or an invalid sample returns exit
code 2 with an actionable error and publishes no report.

### Measurement integration boundary

No logger or product-CLI integration is appropriate for the measurement
package. `INTERFACES.md` defines logging as a GUI-host facility under
`interfaces/web`, consuming GUI paths and capturing pywebview. Importing it into
the Python harness would invert the measurement boundary and could perturb
results through rotation or concurrent log writers. The standalone `gui.ps1`
does not import that package into the harness; it starts the existing headed
composition externally and uses that host's isolated development log.

Keep `python -m tools` separate from `namisync`: the latter is a shipped product
surface with lazy GUI imports and reviewed domain workflows, while the
measurement commands use fake persistence seams and destructive owned
workspaces. If distributing those commands is later required, prefer a separate
development entry point after an explicit packaging and workspace-safety review.

### Copy finishing — 2027-01-02

Exploratory diagnostics at `404e6c16`, Windows, CPython 3.15.2, shared host,
for [overlapped finishing](M3_PROPOSAL.md#new-outcomes). C: is a Samsung 970
EVO Plus, D: an Intel Optane SSDPE21D960GA, G: a WD SN850X and J: a WD
WUH721816ALE6L4 hard disk, all NTFS. Files held random bytes in uniquely named
folders that were removed afterwards. Scripts were not kept. No gate or limit
follows from these results.

**Where the time goes.** Wrap each executor filesystem call and the copy
backend in an exclusive timer and run `python -m tools executor` from D: to G:
with five repeats, dropping the first. The harness has no ledger, so add the
[0.67–0.70 ms copy recording call](#segment-o-design-diagnostics). Median
milliseconds per file:

| File size | Total | Byte copy | Outside byte copy |
| --- | ---: | ---: | ---: |
| 4 KiB | 1.77 | 0.09 | 1.69 |
| 4 MiB | 4.15 | 1.46 | 2.69, including 1.18 of buffered data flush |
| 16 MiB | 7.06 | 4.94 | 2.12 |
| 128 MiB | 30.38 | 27.94 | 2.44 |

At 16 MiB the outside part was 0.75 for path, root and file checks, 0.52 for
the file and folder flushes, 0.29 for creating the temporary file and 0.56 for
the rest.

**Overlap in the real executor.** Split the files over two or four `execute()`
calls on separate roots that share one lock around the byte copy. Only one
file's bytes move at a time while others prepare or finish. Each record commits
one row to a WAL database at `synchronous=FULL` on C:. Three runs after one
untimed run, D: to G:, median milliseconds per file:

| File size | One at a time | Two open | Four open |
| --- | ---: | ---: | ---: |
| 4 KiB | 2.68 | 1.62 | 1.39 |
| 4 MiB | 5.09 | 3.20 | 2.67 |
| 16 MiB | 8.52 | 6.17 | 6.21 |
| 128 MiB | 41.94 (40.03–106.34) | 35.32 (31.88–35.38) | 33.36 (30.00–36.34) |

**Self-batching.** Use raw buffered writes, flushes, renames and the same
commit, without NamiSync's checks, hashing or source reads. Each finish flushes
data, renames, flushes the folder and commits, in that order. A batch writes
each file without a device sync, then syncs once. The finisher takes every
waiting file up to 64 files or 32 MiB. Three runs, median milliseconds per file:

| Target and size | One at a time | One behind | Fixed batches | Takes all waiting |
| --- | ---: | ---: | ---: | ---: |
| G: 4 KiB × 384 | 1.59 | 1.55 | 0.24 | 0.21 |
| G: 4 MiB × 48 | 3.57 | 2.79 | 2.47 | 1.57 |
| J: 4 KiB × 128 | 19.33 (11.57–23.04) | 20.17 | 2.72 | 5.37 |
| J: 4 KiB × 1,280 | not run | not run | 1.51 | 1.18 |
| J: 4 MiB × 16 | 40.53 | 39.75 | 24.20 | 24.60 |

Separate executor runs say nothing about pause, cancellation, crash recovery or
settlement in one run. The real executor was not overlapped on J:, and the
self-batching form was never run in it. Ranges on J: were wide.

## History methods and observations

[HISTORY](HISTORY.md#policy-tuning-and-scale-gate) owns the window policy,
durability tradeoff and release criteria. The following historical
observations use their recorded Python/host profile and do not certify
current-source behavior. Raw historical benchmark output was not committed
as a compact JSON authority; retain its available original logs.

Current selected cases are `python -m tools performance history smoke --json
build/history-smoke.json` for a bounded diagnostic and `python -m tools
performance history release --json build/history-release.json` for the full
release fixture and its unchanged limits. Both reports retain every raw
transaction, item-page and event-page sample alongside derived statistics.
The release case uses the 50-run/1,000,000-item population below; the smoke
case uses two runs/96 items and cannot close the release criteria. A failed
release limit is a failed case, not a favorable diagnostic sample.

Use a fixture with 50 runs and 1,000,000 items,
including one 100,000-item run, and record:

- Windows build, CPU, storage, Python and SQLite versions;
- cold versus warm cache state;
- transaction count and window count;
- p50, p95, and maximum window-commit latency;
- peak pending event count and serialized bytes;
- 50-run summary latency and 256-row item/event page latency.

Historical million-item runs used 50 runs, 3,919 recording transactions and
256-event / 79,360-byte peak pending state on their recorded Windows/Python/
SQLite profile. Fresh reader means a new SQLite connection after fixture
creation, not forced OS-cache-cold I/O.

| Historical run | Recording elapsed | Commit p50 / p95 / maximum | Fresh summary |
| --- | ---: | ---: | ---: |
| 2026-08-05 baseline | 87.969 s | 7.969 / 25.237 / 104.301 ms | 0.984 s |
| 2026-08-06 sparse-bound/watermark validation | 48.826 s | 3.676 / 14.382 / 204.203 ms | 0.409 s |
| 2026-08-08 history-v5 receipt hardening | 136.700 s | 20.899 / 44.491 / 121.026 ms | 1.670 s |

All then-locked gates passed without changing the window-policy default; these
are historical logs, not current-source compact authority. Final R3 renewal
above supplies the release profile's summary/page/recording observations.

## Startup ledger migration

Diagnostics, not acceptance; [DATABASE](DATABASE.md#migration) owns the
behaviour and [INTERFACES](INTERFACES.md) the startup sequence. All on
2026-12-19: Windows 11 Pro 10.0.26300, i7-13700K, 64 GiB RAM, WD_BLACK SN850X
NVMe (NTFS), Python 3.15.2, SQLite 3.53.4, warm cache (a cold cache was
attempted for the phase study but not verified). Ledgers come from a one-off
scratch generator at 317,000 and 1,080,000 files (the desktop launches: 318,600
and 1,087,000 rows); three runs per size, medians. The read counts are from an
empty pair.

| What was measured | Revision | Headline figures | Record |
| --- | --- | --- | --- |
| Ledger v5 to v6 by phase, no GUI, 423 MiB / 1.41 GiB | uncommitted O2 source on `409ec84c` | total 11.52 / 40.33 s; the migration step 0.13 / 0.49 s, about 1%; backup verification plus final integrity and foreign-key checks about 60%; five cold pair classifications about a third; WAL 7.3 / 24.9 MiB; ledger grows 7.2 / 24.8 MiB | [record](../evidence/EV-0066/README.md#ledger-v5-to-v6-by-phase--2026-12-19) |
| Ready-start database work, no GUI, 430 MiB / 1.43 GiB | uncommitted O2c source on `86ab959b` | before → after adoption: 1.93 → 1.61 s / 6.77 → 5.50 s; first commands 1.62 → 0.02 s / 5.66 → 0.02 s; full main reads 12 → 10 at ready start, 10 → 0 for first commands | [record](../evidence/EV-0066/README.md#ready-start-with-adoption--2026-12-19) |
| Desktop launches to first read, real window, 425 MiB / 1.42 GiB | `dba61e65` | ready, no sidecars 2.75 / 6.61 s; sidecars present 3.68 / 9.66 s; upgrade v5 to v6 12.91 / 41.26 s; window shown about 1.15 s, notice about 1.55–1.59 s | [record](../evidence/EV-0066/README.md#desktop-launches--2026-12-19) |

- Each cold pair classification reads and hashes every artifact
  (`_read_artifact`); sidecars present add about 0.9 s and 3.1 s to a ready
  start because each cold check snapshots the whole main file.
- About 1.15 s passes before the window at both sizes (Python start, imports,
  `create_window`), which the notice cannot cover.

## Database maintenance

### History prune batches

M2-B3c O1 diagnostic, 2026-12-22, Windows x64, Python 3.15.2, SQLite 3.53.4,
working tree at `43a749cf` with the v10 item-only marks: 40 finalized sync runs
of 5,000 successful no-ops each, WAL sampled after each batch commit, before
compaction, one pass per run limit. Peaks by run limit were 134.39 MiB for 32 runs, 16.98 MiB for four,
8.57 MiB for two and 4.37 MiB for one. With the
[receipt budget](HISTORY.md#pruning) and the 32-run limit together,
the same fixture took 40 batches and peaked at 4.37 MiB at commit boundaries.
These exclude transient and compaction space. A separate scratch run, fixture
not recorded, removed 188,800 details in 3.1 s over 22 batches, the longest
0.7 s; that is why automatic pruning has no time limit: a task start waits only
for the current batch.
[Record](../evidence/EV-0066/README.md#history-prune-batches).

### Check, backup and restore in an open window — 2026-12-20

M2-B3b outcome 7 diagnostic; [DATABASE](DATABASE.md#data-protection) owns the
behaviour. i7-13700K, Samsung 970 EVO Plus NVMe, Python 3.15.2, SQLite 3.53.4,
product `e99cd993`, warm cache; no window, no task; three runs, medians.
[Record](../evidence/EV-0066/README.md#check-backup-and-restore-in-an-open-window--2026-12-20).

| Call | 399 MiB | 1.33 GiB |
| --- | ---: | ---: |
| Check | 4.39 s | 15.33 s |
| Backup of both | 6.25 s | 21.17 s |
| Ledger restore, its History record included | 22.20 s | 75.87 s |
| History restore, its History record included | 5.21 s | 17.67 s |

- The sizes are the ledger's. History was empty, so its restore time follows the
  ledger's size, not its own.
- A ledger restore passes the bridge's 35-second handler bound at roughly
  630 MiB (interpolated), so a close has to wait for it first.
- After the restores the folder holds four times the ledger; the peak during a
  restore was not measured. Not measured: a hard disk, a cold cache, a large
  History, the command line.

## Checksum adoption

### Preview and confirmation

On 2026-12-26 the [row-id reader](DATABASE.md#repository-rules) changed
from a search by location on `inventory_identity_idx` to integer primary
key seeks for 400 ids. One id used the primary key in both builds. These
are warm diagnostics on the shared Windows host below, with no time limit.

Use the same 150,000 pairs as the write diagnostic below. Recreate the
database and flat comparison tree in a fresh process per version. Keep
the recorded ids, locations, paths, scope tokens and observations in the
snapshot. Time two whole-tree runtime previews with `perf_counter`, clearing
the selection between calls. Check every pair in order against its expected
ids and path. Time the second selection's write separately through claim
release as below. All pairs matched, and each write stored all 150,000
unverified expectations with the recipients' own identities and mtimes.

| Reader | Preview 1 | Preview 2 | Ledger write |
| --- | ---: | ---: | ---: |
| `eb6d982b` | 17.412 s | 17.486 s | 1.738 s |
| Same code with `inventory NOT INDEXED` | 6.648 s | 6.347 s | 1.833 s |

### Preview dismissal

On the same host and fixture, issue three whole-comparison previews in
one runtime without confirming. In a fresh process for each version, read
the process working set with `GetProcessMemoryInfo` after garbage collection
at snapshot creation, after checking each selection and after dropping the
probe's reference and canceling. Model the prior UI's local-only Cancel by
leaving the runtime alone. For the new behavior call `dismiss_adoption`
with the preview id and check that the runtime holds no selection.

| Runtime | Initial MiB | After reviews MiB | After cancellations MiB |
| --- | ---: | --- | --- |
| Before dismissal, `f2cef4c7` | 303.2 | 618.5, 634.1, 627.4 | 618.5, 634.1, 627.4 |
| With dismissal on `83fd573c` | 301.1 | 618.4, 619.4, 617.0 | 323.6, 327.6, 332.2 |

The first run retained the latest selection. Each new dismissal released
all 150,000 pairs. Working set includes allocator and database caches and
does not measure live selection bytes.

### Ledger write

One warm diagnostic on 2026-12-26 for the [ledger write](DATABASE.md#checksum-adoption)
on Windows 11 build 26300, CPython 3.15.2 x64, SQLite 3.53.4. The machine
was shared. Product base `53ced0cb` with the D4 ledger changes, LF-normalized
SHA-256 of `db/adoption.py` beginning `3c0bb8da5ab88ee6`. No latency threshold.

Create a v7 ledger with two locations on one synthetic volume, each with
150,000 present three-byte files named `f000000.bin` through `f149999.bin`.
Use distinct 128-bit identities, mtimes 101 and 102 ns, verified all-zero
16-byte digests on A and no evidence on B. Read the two ordered populations
through the repository and pair them in memory before timing. With an
admitted database owner, `perf_counter` measured 1.717928 s from just
before shared claim acquisition to just before commit and 1.868029 s through
commit and claim release. SQLite reported 150,000 updates. A fresh read
counted 150,000 adopted B rows with the expected digest, recipient identity
and mtime and null verification time. This excludes preview, History and UI.

### Recorded comparison and adoption evidence

On 2026-12-26, one diagnostic on the same fixture and interpreter at
`eb6d982b` compared full Inventory snapshots with a temporary 29-column
projection shared by both reads. Both row-ID variants used `NOT INDEXED`.
The projection kept row and location IDs, both path forms, scope, presence,
complete observation and attestation, last verification and the invalidation
timestamp. It used the same stat and attestation decoders.

| Seconds for 150,000 files per side | Full A | Narrow A | Full B | Narrow B |
| --- | ---: | ---: | ---: | ---: |
| Read scan paths through matching evidence | 4.117 | 4.293 | 2.637 | 2.555 |
| Refresh adoption candidates by ID | 3.571 | 3.334 | 2.118 | 1.619 |

With inputs built in memory and the repository open, `perf_counter` timed
full then narrow for A, then B, in one process. The first measurement
includes path normalization and `_readback`. The second covers
`_current_rows` alone. Ordered comparison evidence and all adoption
fields used for eligibility and commit matched on both sides. Across the
two locations the narrower projection saved 0.74 s on refresh and added
0.09 s on comparison readback in this run. These mixed results did not
justify maintaining a second representation of nearly the same data.

## Ledger cascade delete

### Forget at the row ceiling — 2026-12-19

M2-B21 O4 diagnostic, not acceptance: [DATABASE](DATABASE.md#persistence-versions)
owns the claim that the v6 indexes keep B3a's forget linear, closed under
[DEFENSE §7](DEFENSE.md#7-quantitative-evidence-and-measurement-authority) by a
source-derived step bound and its counted witness in
`tests/database/test_migration.py`, not by these times. Method: step the saved
v5 pair to v6 with `migrate_database`, add one mapping between two new locations
with 150,000 inventory rows each (full identity, 32-byte digest, attestation)
and 150,000 correspondence pairs, checkpoint (157.3 MiB); on three fresh copies
a side run `DELETE FROM inventory WHERE location_id = ?` through
`connect_ledger_writer` (foreign keys on, WAL) in one transaction. Windows 11
Pro 10.0.26300, i7-13700K, WD_BLACK SN850X, Python 3.15.2, SQLite 3.53.4,
product `dba61e65`, warm cache; the machine was not reserved.
Record: [EV-0065](../evidence/EV-0065/README.md).

| Location deleted | DELETE | With COMMIT | WAL after | VM steps |
| --- | ---: | ---: | ---: | ---: |
| Source | 0.75 s | 0.98 [0.97–0.98] s | 89.1 MiB | 16.2 M (108 a row) |
| Target | 0.69 s | 0.91 [0.90–0.91] s | 84.0 MiB | 15.3 M (102 a row) |

Step counts are deterministic for this SQLite and schema; the witness's derived
bound at 150,000 rows and pairs is 72.45 M. With both indexes dropped, steps per
row grow with the pairs (about 7,200 at 1,000 pairs and 28,200 at 4,000), and
the witness interrupts the 150,000-row delete at its bound.

### Forget review and commit — 2026-12-19

M2-B3a O3 diagnostic, not acceptance: forget has no row ceiling (user decision);
[DATABASE](DATABASE.md#forget) owns its transaction. Same profile, uncommitted
O3 tree on `962252d0`, 242.7 MiB ledger (three 150,000-row locations, 150,000
pairs, 2,000 runs), three runs a side, warm; cold-cache runs at `25704ff4`.
[Record](../evidence/EV-0066/README.md#forget-review-and-commit--2026-12-19).

| Location forgotten | Review, warm / cold | Commit, warm / cold | WAL after commit |
| --- | ---: | ---: | ---: |
| Target | 1.00–1.01 / 1.36–1.38 s | 4.47–4.59 / 4.40–4.48 s | 60.2 MiB |
| Source | 1.19–1.21 / 1.58–1.60 s | 4.68–4.92 / 4.93–5.51 s | 71.8 MiB |

Commit includes recomputing the digest inside the write transaction. Cold runs
include the runtime's History check, so they do not compare exactly with warm.
Not measured on a hard disk.

### Purge review and commit — 2026-12-19

M2-B3a O4 diagnostic, not acceptance: purge has no row ceiling (user decision);
[DATABASE](DATABASE.md#purge) owns its transaction. Forget's fixture and profile,
uncommitted O4 tree on `f4d613d1`, three runs a side, warm cache only.
[Record](../evidence/EV-0066/README.md#purge-review-and-commit--2026-12-19).

| Location purged (150,000 rows) | Review | Commit | WAL after commit |
| --- | ---: | ---: | ---: |
| Target (each a pair's target side) | 1.26–1.29 s | 3.70–3.80 s | 60.0 MiB |
| Source (each a pair's source side) | 1.50–1.51 s | 3.94–4.06 s | 62.5 MiB |

Commit repeats the review's digest and counts inside the write transaction.

## Other measurement families

### Bridge transport custody

The [S15 diagnostics](#s15-transport-diagnostics) describe current
observation timing and custody. The AB-8 diagnostic used the earlier
`next_events` response with a Python task snapshot; its endpoint and memory
roots differ from those for current snapshots. Rate and ETA remain product
feedback based on monotonic sink samples. The 2026-10-04
([EV-0007](../evidence/EV-0007/README.md)) and 2026-09-27
([EV-0005](../evidence/EV-0005/README.md)) repair runs record endpoint completion
and receipt compatibility only, not new timing, memory or custody acceptance
([detail](../evidence/EV-0066/README.md#bridge-transport-custody)).

The frozen v1 [calibration](../evidence/EV-0054/sh_g_8_transport_calibration.json),
[ceiling](../evidence/EV-0054/sh_g_8_transport_ceiling.json) and
[holdout](../evidence/EV-0054/sh_g_8_transport_holdout.json), closed in
[EV-0054](../evidence/EV-0054/README.md), belong to tested commit `56c50b43dc19090ad33af031891503bfec80599b` and the named
realistic transport corpus. Calibration-a measured 1,376,690 bytes/4,890
objects ordinary and 1,534,946 bytes/5,499 objects at the exact maximum
without Gap. The separately frozen ceiling is 1,966,080 bytes (1.875 MiB).
Independent holdout-b measured 1,351,794 ordinary and 1,513,014 exact-maximum
bytes, with three fresh runs below that ceiling. These results do not claim
complete-domain or current v5 transport memory containment. [BRIDGE](BRIDGE.md#evidence-and-ongoing-checks)
owns the accepted custody behavior and current gate status.

The R3 timing results above remain bound to their recorded profile and
transport. Frozen v1 custody, installed bridge timing and whole-application
resources remain distinct claims.

## S15 transport diagnostics

Windows diagnostics that informed the
[task observation protocol](BRIDGE.md#task-observation-protocol); they establish
neither installed stall frequency nor a release timing pass.

| Study | Headline figures | Limitation | Record |
| --- | --- | --- | --- |
| Selection study, 2026-12-17: ordered drain (A, `75275191`) against host reduction with repeatable reads (C); CPython 3.15.2 | Missing IDs at 360/s: 2 s page stall 655 / 0 of 720, 1 s stall 235 / 0; 1,000/s 1,935 / 0 of 2,000; holding the first observer offer 600 ms, at 360/s, 153 / 153. 64 outcomes offer plus read 6,135 / 894 µs; offer alone rose 56 → 840 µs; 1,000 batches of 25 Progress 328 / 484 ms CPU | One run per cell; prototypes, no ledger, real copy or WebView; C pays to reduce intermediate Progress | [record](../evidence/EV-0066/README.md#selection-study--2026-12-17) |
| Batched snapshot reads, 2026-12-18: 1,000 × 4 KiB real copy, eight runs per variant, reference machine | Reads / host CPU s: drain `75275191` 237 / 4.35; snapshots `b2fd852a` 1,066 / 4.69; with 25 ms hold 221 / 4.02; no page 0 / 3.98. All 1,010 results kept without a Gap | Copy-time ranges overlap: fewer reads and less host CPU, not faster copying. No WebView or rendering | [record](../evidence/EV-0066/README.md#batched-snapshot-reads--2026-12-18) |

### BR-G-42 renewal — predeclared 2026-12-17

The user approved Windows 11 Pro build 26300 for BR-G-42 after an
installed diagnostic identified the OS change. Exclude that diagnostic.
Earlier acceptances remain tied to build 26200. Keep the release repair
runtime, machine checks and R3 History and bridge budgets and statistics.
Collect all five fresh children per case on one clean revision on AC
without concurrent work. Use the snapshot timing method below and
`tools.performance.release_timing validate` on the entire collection.
This renewal covers History release and installed bridge timing only.
**Result.** [EV-0062](../evidence/EV-0062/README.md) passed both cases
at `ba9815d` on build 26300 with WebView2 159.0.4402.55. All 20 sessions
completed without gaps. Worst child p95 and overall maximum were 6 and
135 ms for 3,100 reliable and terminal publications, 6 and 20 ms for
30,000 progress publications. Record end to display peaked at 39 ms.
History summary peaked at 1.710 s. Item and event pages measured
19.20/21.06 and 18.77/19.80 ms p95/maximum respectively.

### BR-G-42 renewal with batching — 2026-12-18

The same method, budgets and statistics on the source with the 25 ms hold.
[EV-0063](../evidence/EV-0063/README.md) passed both cases at `d221bc78`,
20 sessions without gaps; an earlier collection failed on lost memory evidence,
not latency, and was repeated whole ([BUG-0433](BUGS.md#bug-0433)). Worst child
p95 / maximum were 46 / 128 ms reliable and terminal (6 / 135 before the hold)
and 45 / 73 ms progress (6 / 20). Record end to display peaked at 26 ms, History
summary at 1.671 s, item and event pages at 18.02/19.75 and 18.02/20.22 ms
p95/maximum. The p95 rose more than the 25 ms hold, likely mostly the Windows
timer tick of about 15.6 ms (a requested 25 ms wait measured 30.1 median,
39.4 p95). By inference a 5 or 10 ms hold would give a p95 of about 25 to 30 ms.
The user kept 25 ms: the difference would not be noticeable in use
([timer figures](../evidence/EV-0066/README.md#br-g-42-renewal-with-batching--2026-12-18)).

### BR-G-42 renewal for wire v7 — 2026-12-18

B7 changed live audit delivery and the snapshot wire. Under the same
profile, method and budgets, [EV-0064](../evidence/EV-0064/README.md)
passed both cases at `887b1a4b`. All 20 sessions completed without gaps.
Worst child p95 and overall maximum were 44 and 69 ms for 3,100 reliable
and terminal publications, 45 and 68 ms for 30,000 progress publications.
Record end to display peaked at 15 ms.

History summary peaked at 2.428 s. Over 200 samples each, item and event
pages measured 34.60/50.34 and 36.43/48.98 ms p95/maximum respectively.
These reads took longer than in EV-0063. The collection does not isolate
the cause or measure B6 page rendering.

### BR-G-42 renewal for wire v8 — 2026-12-25

The [validated collection](../evidence/EV-0067/validation.json) at
`b5f713f7` used the wire v7 method and budgets on Windows 11 build 26300
with CPython 3.15.2 and WebView2 159.0.4402.78. Five fresh children per
case ran without retries or concurrent project work. The reference machine
and AC checks passed. The user was asked to keep the desktop quiet.
The [installed environment](../evidence/EV-0067/README.md) initialized .NET
Framework with CLR version reported as undefined. Both cases passed.
Worst child p95 and overall maximum were 46 and 59 ms for 3,100 reliable
and terminal publications, 46 and 79 ms for 30,000 progress publications.
History summary peaked at 1.760 s rounded up. Item and event page p95 and
maximum were 21.19 and 25.89 ms, 19.52 and 24.19 ms over 200 samples each.

### BR-G-42 renewal for paused execution — 2026-12-25

The [validated collection](../evidence/EV-0068/validation.json) at
`bf19ac80` passed both cases under the wire v8 profile and budgets.
Five fresh children per case ran once without concurrent project work.
Worst child p95 and overall maximum were 46 and 61 ms for 3,100 reliable
and terminal publications, 46 and 78 ms for 30,000 progress publications.
History summary peaked at 1.741 s rounded up. Item and event page p95
and maximum over 200 samples each were 20.60 and 23.43 ms, 19.87 and
23.80 ms respectively. The fixture measures the shared snapshot path.
Pause notices have functional coverage only.

### BR-G-42 renewal for History v12 — 2026-12-25

The [validated collection](../evidence/EV-0069/validation.json) at
`a6faccb2` passed both cases under the wire v8 profile and budgets.
The installed reports identify SQLite 3.53.4, pywebview 6.2.1, pythonnet
3.2.1 and Bottle 0.13.5. The .NET Framework CLR version was reported as
`<undefined>`.
Five fresh children per case ran once without concurrent project work.
Worst child p95 and overall maximum were 46 and 62 ms for 3,100 reliable
and terminal publications, 46 and 74 ms for 30,000 progress publications.
History summary peaked at 1.753 s rounded up. Item and event page p95
and maximum over 200 samples each were 20.91 and 24.52 ms, 19.54 and
23.79 ms respectively. The shared fixture does not measure navigation
between related runs.

### BR-G-42 renewal for History summaries — 2026-12-28

The [first collection](../evidence/EV-0075/README.md) could not close
the installed benchmark window. After [BUG-0523](BUGS.md#bug-0523),
the [full renewal](../evidence/EV-0076/README.md) passed both cases at
`52e3f3d3` on the reference machine, build 26300, CPython 3.15.2,
SQLite 3.53.4 and WebView2 159.0.4402.78. Five fresh children per case
ran without retries. History summaries peaked at 1.260 s. Over 200
samples each, item and event page p95/maximum were 20.82/23.17 ms
and 19.49/22.50 ms. Worst child p95 and overall maximum were 46/59 ms
for 3,100 reliable and terminal publications and 46/78 ms for 30,000
progress publications. All 20 sessions completed without gaps.

### Live checks

Run `python -m tools performance bridge-event installed --json
build/bridge-event.json` from a clean checkout. The report labels the
archived HEAD product wheel and working-tree driver separately. Preserve
the R3 four-task, 60-second producer schedule and profile checks. Each
task emits 1,500 Progress updates and 150 reliable outcomes. The child
timestamps each reduction under the host lock and records revision,
sequence, epoch milliseconds, event kind and fixture detail in
`publications`. Require ordered sequences and exact successful IDs,
lifecycle, Terminal and record. The page renders current status, then
records time, revision, progress, latest settlement and terminal facts
in `raw_samples`. Charge every publication to the first DOM update
covering its revision, including intermediate states skipped by the page.
Check final record end to display separately against the reliable maximum.
Keep the existing latency limits and reject loss, regressing samples,
catalog drift and incomplete delivery. This times DOM updates, not pixel
presentation. Failure receipts preserve the first browser error and
available partial streams.

The live SH-G-8 drift guard in `test_bridge_transport_custody_live.py`
uses the frozen calibration-a input and ceiling above. It samples
identity-deduplicated replay and subscriber deques, one immutable host
state per task and terminal metadata. Terminal result subtrees remain
separate. Check 60 quiescent ordinary ticks, then the terminal path cut.
For maximum custody hold outcome 65 outside the task lock after 64
reductions, then fill each subscriber with the last 64 outcomes while
replay holds 128. The old adapter count survives only in the frozen
input partition. Validate exact host order, no Gap, terminal truth,
repeatable reads and release on both fixtures. This guard does not
recalibrate [EV-0054](../evidence/EV-0054/README.md).

## Release resource results

Informational yardstick verdicts and diagnostics; the user's acceptance is owned
by [INTERFACES](INTERFACES.md). Raw FAIL and incomplete receipts stay as such.

### Release repair resource attempt on `cfeac2d9` — 2026-11-10

Resources03: serviced portable ZIP SHA-256
`a840c9b0fedc31a442e677cb81c7281d5901ed9eafa1e1d25f31c991d9ceff5a`, CPython
3.15.2, reference host, unchanged SH-G-15 v1 schedule and budgets. **The raw
verdict is FAIL and incomplete**: fifteen runs valid, the payload run invalid,
`idle-open-01` never started. On 2026-11-10 the user confirmed that resource
measurements are non-blocking under the accepted SH-G-15 disposition, including
the approximately 2.4 GB peak in the 100k collections; missing coverage remains
explicitly unmeasured.

| Observation | Runs 1 / 2 / 3 | Historical validator yardstick |
| --- | --- | --- |
| 100k whole-app peak | 2,309.039 / 2,348.285 / 2,346.273 MiB | 2,048 MiB |
| Soak memory slope, cycles 21–100 | 0.366 / 0.448 / 0.347 MiB/cycle | 0.2 MiB/cycle |
| Soak first/last median memory shift | 24.129 / 28.631 / 20.109 MiB | 20 MiB |
| Soak handle slope | 2.699 / −1.780 / 2.575 handles/cycle | 1 handle/cycle |
| Soak GUI-object growth | 0.5 / −1.5 / −0.5 | 10 |

The rising handle trends are in the host; samples cannot identify handle types or
owners, so ownership/lifetime investigation is a deferred diagnostic, not a leak
claim. The payload timeout after its Close gesture has no established cause; two
instrumented payload-only pilots did not reproduce it and do not replace the
missing coverage. All sixteen launched apps exited 0 with empty owned Jobs, and
mirror checks (with a post-failure audit of the second payload) passed. Detail:
[EV-0032](../evidence/EV-0032/README.md).

**Close-input diagnosis, same day.** The packaged WebView2 reproduced a lost
click in `rail.js`: a repaint between mouse-down and mouse-up removed and
re-added the row, so no click fired. The fix leaves correctly positioned rows
attached; this does not prove it caused the original timeout. Clean `1d936876`
then ran only `idle-open-01` and `payload-01`, both valid and passing every
applicable historical predicate (open-idle median 554.715 MiB, slope
+0.001 MiB / 10 min; peaks 1,129.746 MiB open task and 442.828 MiB payload). Its
raw validator correctly reports FAIL because the other 15 profiles were not
repeated; do not relabel it a complete 17-run pass or rewrite the earlier
receipt. [EV-0032](../evidence/EV-0032/README.md) keeps both.

### R4 candidate resource schedule on `1f632b13` — 2026-11-10

Frozen 17-run schedule, collector, corpus and host of the
[`733f0cb1` study](#historical-resource-comparisons), package from clean
`1f632b13` (the final `3ece185f` candidate has identical wheel members and
executable payloads). All 17 runs completed, all 306 mirror checks matched and
every app exited 0 with no remaining processes. The validator reports FAIL,
informational; on 2026-11-10 the user accepted these results for SH-G-15,
including the peak and soak-growth observations.
[Record](../evidence/EV-0066/README.md#r4-candidate-resource-schedule-on-1f632b13--2026-11-10).

| Profile (runs) | Peak, whole app | Settled after close | `733f0cb1` peak / settled |
| --- | ---: | ---: | ---: |
| Startup (3 plain, 3 DevTools) | 338–343 MiB | 334–338 MiB (plain) | 341–354 / 335–350 |
| 10,000 × 32 B (3) | 964–1,111 MiB | 501–558 MiB | 1,101–1,224 / 527–540 |
| 100,000 × 32 B (3) | 2,316–2,404 MiB | 719–726 MiB | 3,298–3,674 / 689–793 |
| Payload (1) | 440 MiB | 418 MiB | 428 / 404 |
| Soak, 100 cycles (3) | 607–618 MiB | 458–552 MiB per cycle | 605–620 / 510–536 |
| 10k task open, idle 60 min (1) | 995 MiB | 536 MiB | 1,086 / 522 |

The three failing predicates (seven run/predicate pairs): 100k execution peak
2,316–2,404 MiB over the 2,048 MiB yardstick; post-close soak slopes of +0.35,
+0.28 and +0.31 MiB/cycle over 0.2; soak-01's first/last shift of 26.629 MiB
over 20. The renderer contributes +0.20–0.22 MiB/cycle, matching `733f0cb1`.

### Historical resource comparisons

| Study | 10k peak / settled, MiB | 100k peak / settled, MiB | Scope and limitation |
| --- | --- | --- | --- |
| `b6a4fefe`, WebView2 156 | 950–976 / 826–842 | 2,365–2,557 / 1,999–2,126 | Full 17-run invocation; exact mirrors and normal exits; informational yardstick verdict. |
| `733f0cb1`, WebView2 157 | 1,101–1,224 / 527–540 | 3,298–3,674 / 689–793 | Same schedule; lower settled memory, higher execution allocation; runtime/product both changed. |
| R4 `1f632b13` / `3ece185f` | 964–1,111 / 501–558 | 2,316–2,404 / 719–726 | User accepts measured schedule; raw failed predicates retained above. |

[EV-0033](../evidence/EV-0033/README.md) keeps both schedules' identities and
failure records; original samples were not retained. These are not universal
graph-release or leak conclusions, and handle plateaus must not be relabeled
unbounded growth. The later R4 failed slope/shift predicates remain separate.
The 10k execution peak step was localized to `323b5377`'s verification Follow
target; the analogous 100k mechanism was a hypothesis. The controls cleared
deep-copy removal and idle collection, and explicit-only rechaining did not
lower the peak. Five overnight `733f0cb1`
closes left browser processes that the owned Job terminated; they must not be
pooled with normal empty-Job closes, and no product change followed
([detail](../evidence/EV-0066/README.md#historical-resource-comparisons)).

### Multi-task, copy and verification attribution

On `b6a4fefe`, six open 10k tasks used 1,260 MiB, not the approximately 2.4 GiB
predicted by adding isolated deltas; closing all left 660 MiB. Same-volume work
was serialized by admission; disjoint-volume concurrency was not measured. On
the same 10k corpus Execute took about 43.5 seconds and Verify 52.8, with
freshly written files' first data opens at 3.3–3.7 ms (second opens
0.03–0.07 ms; cause not isolated). GIL-releasing calls are overweighted by the
stack sampler; use it for paths, not shares.
[EV-0033](../evidence/EV-0033/README.md),
[detail](../evidence/EV-0066/README.md#multi-task-copy-and-verification-attribution).

### Verification overlap scope

The measured first-open cost motivates only a future bounded concurrent-open
investigation. Execute→Verify remains sequential. Preserve ordered classification
and recording, native readback, bounded handle/buffer ownership and full worker
settlement on control; review earlier observation/sharing-lock timing before
adopting lookahead. Serial fresh-file timing is not evidence that concurrency
will help. [M2_PLAN](M2_PLAN.md) owns the unactivated proposal;
VERIFIER/WORKFLOWS own any eventual behavior. The copy/verification/host-retention
investigation is [EV-0012](../evidence/EV-0012/README.md) and
[EV-0033](../evidence/EV-0033/README.md); copyonly's original source snapshots
were not retained, so its timings remain diagnostic history.

## Rendering and copy-cost comparisons

These are matched diagnostics at their named revisions, not new performance
gates. Allocation, sampled peak, settled memory, CPU and elapsed time are separate
metrics. Keep original/failed runs and order/observer limits when comparing.

| Family | Qualified observation | Disposition / provenance |
| --- | --- | --- |
| Response/snapshot copy removal | Sampled execution allocation fell 15.8%; peak/closed memory was higher. | No footprint/throughput improvement claim. [EV-0006](../evidence/EV-0006/README.md) (whole-app aggregate recovered from Git `cbf3f090`; probe workspace not retained); interfaces/transport and 40 repeated-use mirrors passed. |
| Renderer reclamation / idle collection | Forced GC returned retained 10k/100k JS heaps to about 3–5 MiB; native Low-memory target affected working set/GPU more than JS heap. | Diagnostic source and boundary-only policy remain distinct; Normal restoration and responsiveness checked. No heap cap or execute-time GC. |
| Host after Close | Python/task objects and native allocator retention were investigated separately from renderer state. | Stable object release is not identical to returning private pages to Windows; no unbounded-cache conclusion from high-water retention alone. |
| Root spelling / small-file copy | Reuse admitted immutable spelling; consolidate adjacent checks without omitting fresh effect admission. | Correctness/differential and real seam checks separate from timing. No batching/verification concurrency change. |
| Plan Follow reuse | Compatible overlapping row reuse reduces churn at current window. | Preserve focus/selection/identity and exact one-window bounds. See the dated summary below. |
| Inventory Follow reuse | Created elements fell 81–91% in bounded 10k comparisons, while final memory peaks rose. | No footprint/throughput claim. Initial loaded-target shortcut deferred after drain amplification; later cadence owns its reintroduction. |
| Refresh/read cadence | Final Plan 135.68 versus 157.98 s; renderer peak 644 versus 840 MiB; Inventory peaks lower 73–75%. Plan renderer CPU remained 12.2% higher. | 250 ms local / 500 ms routine full reads and existing 25 ms integrity-result collection; immediate urgent paths retained. [EV-0010](../evidence/EV-0010/README.md). |
| DOM mutation follow-up | Quiet opposite-order Plan pairs establish no stable CPU/speed benefit; Inventory elapsed/CPU effectively unchanged with modest sampled peak reduction. | Four externally disturbed pre-idle Plan runs excluded; resize/scroll-collapse corrections verified. [EV-0014](../evidence/EV-0014/README.md). |
| 200 ms / ACK diagnostic | About 75% fewer bridge threads and 13% less host CPU for only 1.27 s elapsed saving in final-source comparison. | Discussion only. ACK call-body CPU excludes caller thread creation and cleanup remains necessary; no protocol change. |

### Inventory Follow allocation investigation — 2026-11-08

Initial row/cell reuse and loaded-target shortcuts were evaluated separately.
The shortcut removed a foreground-read lifetime that incidentally coalesced
overlay refreshes; native diagnostics exposed amplified drain work. The user
shipped row reuse alone, then approved the later scheduler. Final lower element
counts are not lower private-memory evidence. [EV-0018](../evidence/EV-0018/README.md)
and [EV-0010](../evidence/EV-0010/README.md) record the failed/intermediate
variant and the comparisons; [EV-0038](../evidence/EV-0038/README.md) keeps the
verify-follow integration identity and reviews. Inputs and per-run samples were
not retained.

### Other dated diagnostics

| What, date | Conclusion that still applies | Record |
| --- | --- | --- |
| Plan Follow allocation reduction, 2026-11-08 | Compatible rows stay attached as the window moves; this reduces allocation churn, not a new retained window or looser identity fence. PRESENTATION owns current behavior | [EV-0018](../evidence/EV-0018/README.md) |
| Execution time, GUI versus headless, 2026-11-09, `7413a833` | Headless 93–99 s through batch 7 and 105–107 in batch 10; GUI 110–167 s, so a single pair cannot resolve a 14% gain. A lower GIL switch interval, 200 ms collection and disabled throttling did not remove the difference. Minimizing recovered about half the GUI excess; a source move outside the GUI interpreter would be a separate architecture decision; no product scheduling change | [EV-0015](../evidence/EV-0015/README.md) (no per-trial rows or source freeze) |
| Post-allocation reclamation probes, 2026-11-07 | Forced collection shows collectability at measured fixture sizes, not timely collection or leak freedom; shipped backend-idle collection stays bounded maintenance with admission waiting | [record](../evidence/EV-0066/README.md#post-allocation-reclamation-probes--2026-11-07) |
| Backend-idle renderer collection, 2026-11-07 | Host-owned maintenance, excluded from active workflow work; no execute-time heap policy | [record](../evidence/EV-0066/README.md#backend-idle-renderer-collection--2026-11-07) |
| Shared executor root spelling, 2026-11-07 | Consolidated without lending one consumer's root hold to another; EXECUTOR/CORE own the policy | [EV-0026](../evidence/EV-0026/README.md) |
| Copy paths, verification overlap, host retention, 2026-11-07 | No grouped durability, Execute/Verify overlap or concurrent verifier was implemented | [EV-0012](../evidence/EV-0012/README.md), [EV-0033](../evidence/EV-0033/README.md) |
| Visible Plan refresh during Follow, 2026-11-06 | Early timed variants are historical, not shipped 200 ms collection or durable batching; later matched comparisons and PRESENTATION/BRIDGE supersede their remedies | [record](../evidence/EV-0066/README.md#visible-plan-refresh-during-follow--2026-11-06) |
| Plan string sharing, 2026-11-09 | The 17.9 MiB attribution bucket is existing node IDs, not new folder paths (about 20.7 KiB of exclusive display strings cannot explain the overlap peak). Final equal-key/basename sharing reduces diagnostic overlap peak about 14–16 MiB in three matched pairs; cold timing ranges overlap. Sparse-record materialization, field mapping and combined builders remain unshipped | [EV-0028](../evidence/EV-0028/README.md) |
| BR-G-42 diagnostics, 2026-11-09, `ddf1afe9`, CPython 3.13.17 | Bridge events, Plan, execution UI and History stayed within historical targets; Plan/UI numbers are advisory under DEFENSE, not revived release gates | [record](../evidence/EV-0066/README.md#current-source-br-g-42-diagnostics--2026-11-09) |

## Planning and table history

| Family | Conclusion and retained limitation | Evidence |
| --- | --- | --- |
| LS1 / PO1–PO5 | Filesystem observation and lexical derivation dominate some real-tree starts; no backend speed claim from table-loading timing. NOOP direct checks omitted during review only; later PO4 accepts observation timing/logical spelling explicitly. | [EV-0027](../evidence/EV-0027/README.md) and [EV-0020](../evidence/EV-0020/README.md); PREFLIGHT owns final policy. |
| Handle-relative compatibility | Real native profile/candidate controls bound compatibility; no plan executed in final-profile observation. | Final-profile report and analysis in [EV-0020](../evidence/EV-0020/README.md); no blanket guard replacement. |
| AX1 axis switching | 80 valid installed browser wheel trials did not reproduce the physical lock; Windows input stopped before ownership admission. | Original physical-device report unresolved; source/control/geometry differences are not a product diagnosis. |
| BC1 byte counting | Corrected capture-scope observer avoids per-consume overhead; canonical 4,096-character chunk counter preserves exact Unicode/byte refusal and ordering. | [EV-0008](../evidence/EV-0008/README.md); old observer overstates capture cost by an uncalibrated amount. |
| BC2–5 / SW | Remaining capture/row-field/DOM/scroll stages were investigated without treating different Plan/Inventory endpoints as equivalent. | Correctness and per-stage summaries survive in [EV-0008](../evidence/EV-0008/README.md) and [EV-0036](../evidence/EV-0036/README.md); raw intervals were not retained. Partial controls do not authorize speculative payload or renderer redesign. |
| Continuous-scroll adoption / SN2 | Bounded compatible response adoption and directional prefetch retain one outstanding read, current owner and exact keyboard target. | [EV-0036](../evidence/EV-0036/README.md), [EV-0035](../evidence/EV-0035/README.md) (per-workload statistics, not frame vectors); no artificial-delay performance evidence. |
| GUI-C5 coalescing/keyboard | Installed six-child before/after method retains fixture/actions, full coverage, asset restoration and request accounting. | Method summary and reviews in [EV-0019](../evidence/EV-0019/README.md); baseline/variants remain diagnostic, not a new SLO. |
| GUI-C5 against v0.1.0 / Down-hold | Table loading is unchanged in mechanism since v0.1.0. Held-arrow paint starvation (present since v0.1.0) and Inventory's lost presses end at `9bb5028c`, which adds one Details read per step. | [EV-0050](../evidence/EV-0050/README.md) (statistics and event change points, not frame vectors); synthetic keys only. See the dated summary below. |

PO3/PO5 used small source-run samples on 8,000-file mixes with a warm filesystem
and uncontrolled power/background; no plan executed, and remote, cold, deep-tree
and installed behavior were not measured. PO4's native controls did not provision
cloud placeholders or a short alias; its accepted observation differences are
scoped by PREFLIGHT/DEFENSE to confirmed logical spelling and observation timing,
never to mutation or omission of independent effect guards
([detail](../evidence/EV-0066/README.md#planning-and-table-history)).

BC/scroll results may report gesture-to-coverage, first/last-input spans,
uncovered paint opportunities and settlement separately; compositor presentation
is not measured. Different frame populations, nested durations and independent
process clocks cannot be summed or subtracted into a new latency. Starved,
canceled or failed responses remain failures; later success does not establish
their earlier suspected cause.

### Table loading and Down-hold — 2026-12-02

GUI-C5 at `86d925d3` against v0.1.0 (`b0a3fe13`) keeps the same request counts,
discards and single outstanding read; Plan paint opportunity is 4–7 ms later on
warm gestures and about 10 ms later initially, Inventory within the ±2–4 ms
spread. Held-arrow paint starvation, present since v0.1.0, ends at `9bb5028c`
(against `b7f288ad`): Plan 33 ms holds paint at 33.9 ms median (from 99.2),
Inventory 50 ms at 50.0 (from 100.0) with no lost presses. The fix issues one
Details read per painted step even with Details hidden; host CPU for it was not
measured. Synthetic keys only. Full table:
[EV-0050](../evidence/EV-0050/README.md).

### Planner scaling — 2026-12-02

M2-A9's investigation at `3336a991` and the remeasurement after A9a/A9b at
`03e6c7c3` ran the same drivers. `03e6c7c3` was rebased onto `milestone2`
before integration and survives only in EV-0051's records; its Python
sources match `e0e28571`, which differs only in desktop web assets. Both
runs used CPython 3.15.2 on the reference machine.
They are diagnostic: they set no bound and make no p95 claim.

- **In-memory matrices** build typed scans directly, with no filesystem
  access. They run `plan()`, adoption and `derive_execution_selection()` in
  fresh child processes, giving three samples per case up to 30k and one at
  100k. Source trees hold n files and target trees 0.3·n.
  - Geometries: `grouped` places 50 files per directory; `random` uses a
    seeded random directory tree up to 7 levels deep; `flat` has no
    directories.
  - Scenarios: disjoint, `source-only`, `noop`, `rename` (n stored pairs, all
    renamed), `mapping-miss` (half the pairs stale), `blocked` (n unsupported
    source rows) and `empty-dirs` (n empty target directories).
  - Each run checks its operation counts against the fixture's expected
    shape, and its fingerprint must be stable across samples.
- **Native runs** write fresh disjoint random trees on NTFS (10k/3k, 30k/9k and
  100k/30k files). They run `run_plan` with scanner, planner, observation and
  preflight, and every execution and persistence collaborator replaced by a
  refusal. They give three samples each at 10k and 30k and one at 100k, and
  check the fixture is unchanged afterwards.
- **Profiles** run one cProfile sample per scenario to attribute the remaining
  cost. Profiled times are inflated and are compared only within one profile.

Medians in seconds, before → after:

| Case | Planner | Selection |
| --- | --- | --- |
| Disjoint random 10k / 30k | 2.81 → 1.15 / 19.98 → 3.60 | unchanged (0.01 / 0.04) |
| Disjoint grouped, trash policy, 30k | 11.79 → 2.31 | unchanged |
| Rename 3k / 10k | 0.65 → 0.19 / 5.73 → 0.65 | unchanged |
| Empty directories 1k | 3.73 → 0.02 | unchanged |
| Blocked 3k / 10k | unchanged (0.19 / 0.65) | 1.02 → 0.02 / 11.62 → 0.07 |
| Additive, source-only, noop (to 10k), flat | unchanged (6.1–6.9 at 100k) | unchanged |

| Native random | Total | Planner | Review observation | Scanner | Adoption |
| --- | --- | --- | --- | --- | --- |
| 10k | 11.1 → 8.2 | 2.78 → 1.12 | 6.3 → 5.1 | 1.0 → 0.9 | 0.9 → 0.9 |
| 30k | 44.4 → 24.5 | 19.9 → 3.5 | 18.1 → 15.3 | 3.0 → 2.5 | 2.8 → 2.8 |
| 100k | 275 → 83 | 194 → 12.3 | 59.4 → 50.5 | 10.1 → 8.6 | 10.0 → 10.1 |

Adoption is the sum of the candidate, observed-world and verdict adoption
calls. Scanner and observation moved 15–18% with no code change, which shows
the run-to-run variation. After A9 the planner grows about linearly at these
depths: 1.1, 3.5 and 12.3 s at 10k, 30k and 100k. Review observation was then
the largest cost. Its results here are superseded by
[Plan review from scan evidence](#plan-review-from-scan-evidence--2026-12-03),
which removed its per-subject part.

The profiles attribute the remaining planner cost to linear secondary work:
about ten destination-assignment field checks per file, two plan fingerprints,
`FilterSet.excludes` and parent walks. The user decided on 2026-12-02 not to
open a row for these costs. The complexity claims themselves rest on the
counted call-event witnesses and bounds in [PLANNER](PLANNER.md), not on these
timings. [EV-0051](../evidence/EV-0051/README.md) holds both summaries and the
drivers.

### Plan review from scan evidence — 2026-12-03

M2-A9e's remeasurement compares `eaccee1e` (review observes each changed
operation's subjects and every touched parent) with `5e466e63` (review judges subjects from the scans and observes only
run-level facts), both on CPython 3.15.2 on the reference machine. It is
diagnostic: it sets no bound and makes no p95 claim.

- **Fixtures** are written on F: (NTFS, NVMe), the A9 worktree's volume.
  The random cases use the native recipe of
  [Planner scaling](#planner-scaling--2026-12-02): 10k/3k, 30k/9k and
  100k/30k disjoint files with n/50 directories per side, every operation a
  change. The mirror case is all NOOP: the same 20k files over 4,000
  directories on both sides, with equal size and mtime.
- **Samples** run `run_plan` with the same instrumentation as the earlier
  native runs, one fresh process each, alternating base and candidate on one
  fixture: five per side at 10k, 30k and on the mirror, three at 100k. The
  base is a `git archive` copy of its commit. Each run checks the fixture is
  unchanged afterwards and that the plan fingerprint is equal across sides
  and samples, and logs other Python processes (none were present).
- **Attribution** adds one sample per side at 100k and on the mirror that
  also times the observation filesystem's calls, times the review's length
  check alone, and runs execution-mode observe and preflight on the reviewed
  plan.

Medians in seconds, base → candidate:

| Case | Total (spread) | Scan | Planner | Adoption | Review observation | Review judgment | Other |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Random 10k | 8.25 (8.17–8.33) → 2.86 (2.84–2.89) | 0.88 → 0.87 | 1.12 → 1.12 | 0.91 → 0.61 | 5.20 → 0.04 | 0.12 → 0.21 | 0.02 → 0.02 |
| Random 30k | 24.88 (24.74–25.46) → 8.64 (8.55–8.68) | 2.57 → 2.56 | 3.45 → 3.47 | 2.79 → 1.80 | 15.59 → 0.10 | 0.39 → 0.64 | 0.06 → 0.06 |
| Random 100k | 80.10 (79.96–85.20) → 32.42 (28.92–39.91) | 8.50 → 8.61 | 11.97 → 11.91 | 9.46 → 8.28 | 48.59 → 0.38 | 1.49 → 2.95 | 0.21 → 0.27 |
| Mirror 20k | 16.85 (16.62–17.19) → 7.42 (7.36–7.48) | 3.42 → 3.42 | 2.68 → 2.67 | 1.26 → 1.13 | 9.27 → 0.05 | 0.10 → 0.09 | 0.03 → 0.03 |

Each column is its own median. Scan-to-review falls by 60–65% on the
random trees and 56% on the mirror. Review is no longer the largest cost:
at 100k the planner, scan and plan adoption, which A9e did not change, make
up about 29 of the 32 s, and review observation and judgment 3.3 s. The candidate's slowest 100k sample was slow in its
scanner and planner, as was the base sample of the same repeat; that spread
is machine variation (inferred).

The 100k attribution pair (83.69 → 30.05 s) splits the 53.6 s saving:

| Source | Seconds |
| --- | --- |
| Per-subject `stat` (234,570 calls) | 48.8 |
| Other per-subject observer work | 1.4 |
| Orphan-temp enumeration, now skipped when free space suffices | 1.5 |
| Observed-world and verdict adoption | 3.7 |
| Review judgment, which gained the length check | −0.8 |
| Unchanged phases (variation) | −0.9 |

The length check alone took 1.49 s over 132,570 changed operations, partly
offset by the stat judgments review no longer makes. On the mirror pair
(16.92 → 7.50 s), skipping the temp enumeration accounts for 8.4 s of the
9.4 s saving and the 3,972 parent `stat` calls for 0.9 s, so the saving
depends on plan shape. The design lane's profile (75.0 s at 100k,
14.4 s on the mirror) ran on another NVMe volume, C:, where per-subject
`stat` took 40.6 s instead of 48.8 s here.

The 83 s baseline is EV-0051's single 100k sample at `03e6c7c3`. The base
rerun here, at a later revision on the same volume, gives 80.10 s (and
83.69 s in the attribution sample), within the 15–18% run-to-run
variation recorded there; the base rerun is the comparison.

Execution preflight keeps its per-subject cost. Execution-mode observe
plus preflight on the reviewed 100k plan took 55.4 s on base and 52.2 s on
the candidate (234,570 subjects each), and 20.9 s on the mirror plan (43,972
subjects, including 8.6 s of temp enumeration). These exclude execution's
adoption and the executor. [EV-0053](../evidence/EV-0053/README.md) holds
the drivers, the raw samples and the summary.

### Cancel to custody release — 2026-12-23

M2-B10a repeats M2-A2's method
([EV-0040](../evidence/EV-0040/README.md), `stop-latency/`) on the working tree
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
waits fall in the uninterrupted steps [PLANNER](PLANNER.md#cancellation) names,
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
### Task capacity — 2026-12-02

M2-A9 profiled large task counts at `60076534` (eager review loading) and
remeasured at `f3b05d38` (lazy review loading, task bound 128, handler
ceiling 144), both before the bounds shipped. The runs are diagnostics: they
set no bound, make no p95 claim and mostly have one to three runs per cell.
[M2_PLAN](M2_PLAN.md) owns the decisions and the remeasure criteria, which
passed. [EV-0052](../evidence/EV-0052/README.md) holds the drivers, the
compact summaries, identities and contention notes.

- **Headed runs** launch one host and WebView2 window with a disposable copy of
  the package on `PYTHONPATH`, build N tasks from the backend (each plans or
  executes one 10-byte file) before the page loads, so its first task
  refresh adopts them all (the host refuses page reloads), and hold a 30 s
  hands-off window. Medians come from 1 s samples of every Job member: host is
  the larger `python.exe`, renderer is the WebView2 renderer, and handles are
  the process handle count, with a kernel census by object type at the end.
  A copy of `60076534` with its three task-count constants raised to 256 let
  the eager runs reach 128 and 256 tasks; the product has no such build.
- **Families.** M1 resources at N tasks, planned or executed. M3 frame times
  over 20 s with one running 10k-file execution and verification. M4 L live
  sessions, each holding a long poll, behind gated same-volume scans, observed
  for 60 s and then drained. M5 adoption call counts, one selection and
  Plan-again rounds.
- **Row memory** runs headless at 10k and 100k source files (101,000 rows at
  100k) with the registry over the real service: planned, plan view opened with
  its first 256-row window, executed, closed. Sizes are the summed deep sizes
  of the owners, which count Python objects rather than process memory.

Profile at `60076534`, settled medians (MiB; the range spans the repeats):

| Tasks (ceiling) | Host, planned / executed | Renderer, planned / executed | Host handles, planned / executed | Adoption calls | Busy replies |
| --- | --- | --- | --- | --- | --- |
| 1 (64) | 101.0–101.8 / 102.7 | 34.9–35.5 / 34.4 | 703–726 / 756 | 8 / 9 | 0 |
| 48 (64) | 107.8–108.5 / 109.0 | 53.9–56.6 / 53.7 | 1,479–1,521 / 1,538 | 102 / 103 | 0 |
| 128 (144) | 115.0 / 118.4 | 86.7 / 116.3 | 2,761 / 2,822 | 262 / 263 | 0 |
| 256 (272) | 131.6–134.6 / 134.9–139.2 | 173.9–185.7 / 194.9–244.7 | 5,241–5,605 / 2,179–6,253 | 518 / 519 | 12–142 / 4–146 |

- **Host** grows about 0.13 MiB per task (planned, 1 to 256 tasks). **Renderer**
  grows faster than linearly: the planned increment over one task is about
  0.4 MiB per task at 48 and 128 and about 0.55 at 256.
- **Adoption** read every task's review: 2N + 6 calls planned and 2N + 7
  executed. At ceiling N + 16 the 256-task outcome was bimodal: 12 (planned) and
  4 (executed) busy replies in one repeat each, 125–146 in the others. In the
  planned runs the unloaded reviews equalled the busy count (131, 12, 142). At the unchanged ceiling 64 with 128 or 256 tasks,
  197 or 326 calls drew 68–196 busy replies, and 66–193 reviews stayed
  unloaded and showed "Completed." (the false status fixed in A9).
- **Handles** at one size varied from 2,179 to 6,253 (executed, 256). Up to 128
  tasks they rose about 8 per bridge call (3 to 11 at 256); Thread and Event handles were 35%
  of the host's census at one task and 79–93% at 256. The cause is inferred,
  not isolated: Thread and Event handles of exited threads awaiting pythonnet
  finalizers.

| M4 live sessions: L / ceiling | Busy replies | Key reads (÷ L²) | Drain | End state |
| --- | --- | --- | --- | --- |
| 48 / 64 | 4 | 3,345 (1.45) | 2.5 s | clean |
| 64 / 64 | 743; 238 | 5,995 (1.46) | 3.0 s | clean; one setup read failed in the repeat |
| 80 / 64 | 870 | 9,427 (1.47) | 4.6 s | 16 "Task updates stopped" |
| 80 / 96 | 17 | 9,435 (1.47) | 4.6 s | clean |
| 256 / 272 | 51 | 62,203 (0.95) | 13.7 s | clean |

A ceiling of L + 16 ended clean at every L measured. A ceiling equal to L
saturated the slots, and 80 sessions against a ceiling of 64 left 16 stopped. Key reads count the child's `read_disk_scheduling_keys` calls over the run,
including population; they grew about as L², 0.95–1.47 times L² here.

| Row memory, per row | Planned | Plan view opened | Executed |
| --- | --- | --- | --- |
| 10k files (10,100 rows) | 1.73 KiB | 2.39 KiB | 2.80 KiB |
| 100k files (101,000 rows) | 1.81 KiB | 2.51 KiB | 2.97 KiB |

Memory follows rows, not tasks. At 100k files, process private bytes in the
untraced executed run were 36.6 MiB empty, 254.9 planned, 322.5 with the view,
476.3 executed (about 4.5 KiB per row over empty) and 123.3 after Close, while
the owners' object sizes fell to 0.12 MB. Closing returned the objects but not
the process memory. The planned 100k and both 10k runs used `tracemalloc`,
which inflates their private bytes and times, so those are not tabulated.

Remeasure at 128 tasks (`f3b05d38`, ceiling 144) against the 128-task eager
cell above (one run each on the `60076534` copy):

| Measure | Eager | Lazy |
| --- | --- | --- |
| Host MiB, planned (2 runs) / executed (3) | 115.0 / 118.4 | 103.3–104.6 / 106.4–107.1 |
| Renderer MiB, planned / executed | 86.7 / 116.3 | 50.5–50.8 / 50.4–51.7 |
| Host handles, planned / executed | 2,761 / 2,822 | 700–701 / 732–733 |
| Adoption calls, planned / executed | 262 / 263 | 8 / 9 |
| Busy replies at adoption | 0 (68 and 129 at ceiling 64) | 0 (also 0 at ceiling 64) |
| Reviews loaded after adoption | 128 (62 and 1 at ceiling 64) | 1, the selected task |
| Unloaded cards showing "Completed." | 0 (65 and 126 at ceiling 64) | 0 |
| Selecting an unloaded task | 3 calls (ceiling 64) | 3 calls |
| Plan again, two rounds | 200 and 139 calls at 128 tasks, ceiling 64 (one run) | 18 and 18 calls at 1 task; 12 and 13 at 126 |
| M4, L = 128 | not run | busy 10 and 66; high-water 144; drain 7.1 and 7.6 s; 22–23k key reads |

- The Plan-again rounds include 2–8 background event polls; the other 10
  calls repeat (three review opens, two of them refused as the task was not
  yet available, one window read, three setup reads, one task list, one start
  and one release). A round at 128 tasks made 2 calls and left the 128 cards
  unchanged; that is inferred to be the task bound, since a new plan adds a
  task, and 256 eager tasks on the 256 copy behaved the same.
- All 10 and 66 busy replies in the two M4 runs were re-issued long polls;
  none was a first poll or another command.
- With reviews unloaded, an executed task still holds the review already read;
  A9 never evicts one ([M2_PLAN](M2_PLAN.md)).

M3 frame times with one running execution (single runs; no long tasks in any):

| Tasks | Frames | p50 / p95 / p99 / max ms | Over 50 ms | Renderer MiB in window |
| --- | --- | --- | --- | --- |
| 1, 48, 128 eager | 2,365 / 2,350 / 2,303 | 8.3 / 8.4–8.5 / 8.5–16.7 / 33.4–41.7 | 0 | 200 / 268 / 325 |
| 256 eager | 2,107 | 8.3 / 16.7 / 33.4 / 66.6 | 11 | 427 |
| 128 lazy | 2,309 | 8.3 / 8.5 / 16.7 / 58.5 | 2 | 343 |

Lazy loading matched the eager 128 percentiles; the two frames over 50 ms
against none in one eager run is within what single runs can show. The window
renderer figure is dominated by the running execution and was not lower under
lazy loading.

What these show and do not show:

- They describe one machine, one WebView2 runtime and a fixture of one
  10-byte file per task. Per-task cost depends on the task's rows (about
  1.7–3 KiB each in the host's owners at the fixtures' shape) rather than on
  task count.
- A few runs were taken while other processes ran: the profile's first batch
  logged pytest, planner timing scripts, other Python scripts or `namisync sync`
  at the start of six runs, and five `f3b05d38` runs had a pytest run still present at their end
  (one repeat of an executed run was re-taken for it). EV-0052 lists them.
  Handle counts varied across repeats of one cell by up to 2.9×, busy replies
  from 4 to 146 and renderer memory by about 50 MiB (all at 256 tasks). The
  eager-versus-lazy differences at 128 tasks (about 4× in handles, 1.7–2.3× in
  renderer memory) are larger than that, but the eager cell is one run.
- Eager cells at 128 and 256 tasks come from the patched copy and, at 128,
  one run per state. No run exceeds 128 tasks after the change, and none
  covers long-running drift, CPU or UI latency beyond the M3 frames.
- Measurements here do not classify consequence or set an acceptance bound;
  the bounds and criteria are in [M2_PLAN](M2_PLAN.md) and the component
  documents.

### Many sessions ending together — 2026-12-24

M2-B10c, `2f28275e` and `d8e253a3`, reference machine, with the paced releases of
[BRIDGE](BRIDGE.md#small-asynchronous-native-commands): 127 one-file inventory
tasks on one volume canceled at once in a real window; one window per run.
Observations, not limits.
[Record](../evidence/EV-0066/README.md#many-sessions-ending-together--2026-12-24).

| Releases open | Runs | Runs with a refused release | Setup reads that failed | Last release answered after the cancel |
| --- | --- | --- | --- | --- |
| no pace (before) | 1 | 1 (40 tasks) | 13 | 1.4 s |
| 8 | 24 | 3 (4, 3 and 1 tasks) | 0 | 1.5–2.1 s |
| 2 | 10 | 0 | 0 | 2.8–3.7 s |
| 8, busy ones sent again (final) | 10 | 0 | 0 | 1.6–1.8 s |
| the same, 60 requests refused by the child | 2 | 2 (60 requests each) | 0 | 1.9–2.0 s |

- The host, not the page, refused releases as `bridge_busy`: all 144 positions
  were taken. Ten runs without a refusal with two open releases do not show that
  two avoid it.
- In all twelve final runs no task needed Retry, 127 releases ran for 127
  sessions and every Setup read succeeded; only the injected refusals exercise
  sending a release again. A card named its folders 0.5–0.6 s (median), at most
  1.2 s, after showing its end (1.5 s with the injected refusals).
- Commands sent during the burst can still be refused as busy: over five final
  runs, one Resume all and one task list were refused in two. Other work ran on
  the machine during some of the earlier runs.
- Each render laid the page out again with a page open: at `dc33b9a0` a small
  Plan took 13.3 and 13.0 s after Stop all on 123 pending scans; with `1aad06b9`
  to `2e54be3d`, 2.2 and 2.3 s. The host was not the cause (123 release handlers
  about 0.5 s together).

## Source-linked historical observations

All values below are independently derived from the compact JSON that
[EV-0039](../evidence/EV-0039/README.md) keeps or lists by commit and hash.
The M1-7 Plan profile was accepted at `3c3bbbc` in the 2026-09-16 P9
collection; the M1-8 U-v2 profile at RC-1 `3ea4e6b` on 2026-09-24.
The compact contracts and authority artifacts bind their specific source,
fixtures and profile; the recorded bindings have not been revalidated
against today's checkout. P2 receipt values belong to its earlier `4bbf943`
build and are superseded by U-v2 for the corresponding delivered UI bytes.

| Source/revision and fixture | Recorded profile and limitation | Statistic/unit | Children; samples | Observation | Limit |
| --- | --- | --- | ---: | ---: | ---: |
| [M1-7 compact measurements](../evidence/EV-0039/README.md#retired-to-git), `3c3bbbc`; cold base, 100,000 operations/120,000 rows | P9 reference; measured revision only | maximum ms | 5; 5 | 1,752.5309 | 2,000 |
| [M1-7 compact measurements](../evidence/EV-0039/README.md#retired-to-git), `3c3bbbc`; cold information-heavy, 100,000 operations/240,000 rows | P9 reference; measured revision only | maximum ms | 5; 5 | 2,764.6222 | 4,000 |
| [M1-7 compact measurements](../evidence/EV-0039/README.md#retired-to-git), `3c3bbbc`; unchanged 256-row window | P9 reference; measured revision only | nearest-rank p95 / maximum ms | 5; 30 | 1.6548 / 1.6856 | 250 / 500 |
| [M1-7 compact measurements](../evidence/EV-0039/README.md#retired-to-git), `3c3bbbc`; incremental retained construction overlap | P9 reference; projection memory only | maximum bytes | 5; 5 | 280,768,512 | 335,544,320 (320 MiB) |
| [M1-8 U-v2 result](../evidence/EV-0039/m1_8_execution_ui_result.json), `3ea4e6b`; worst cold click (destructive start) | U-v2 installed headed; measured revision only | maximum ms | 5; 5 in case (40 across eight cases) | 20.3 | 50 |
| [M1-8 U-v2 result](../evidence/EV-0039/m1_8_execution_ui_result.json), `3ea4e6b`; worst warm receipt p95 (cancel) | U-v2 installed headed; measured revision only | nearest-rank p95 ms | 5; 30 in case (150 across five cases) | 72.0 | 100 |
| [M1-8 U-v2 result](../evidence/EV-0039/m1_8_execution_ui_result.json), `3ea4e6b`; worst warm receipt maximum (cancel) | U-v2 installed headed; measured revision only | maximum ms | 5; 30 in case | 73.3 | 250 |

M1-7's [compact contract](../tools/performance/plan_contract.json)
and companion authority, plus U-v2's authority and receipts (retired to Git;
see [EV-0039](../evidence/EV-0039/README.md#retired-to-git)), carry the source
and profile bindings and raw sample membership. The P2 authority, receipts and
[result](../evidence/EV-0039/m1_8_execution_receipt_result.json) record
the earlier 6.8/7.3 ms window and 58.8/65.1 ms start p95/max observations.
Do not combine maxima and p95 across endpoints into one score.

## Backend historical comparisons

Repeated-source F:→G: bands use the retained read-only
`F:\NamiSyncExecutorBenchSource`: 1,000 × 4 KiB, 512 × 128 KiB, 64 × 4 MiB,
4 × 128 MiB and 1 × 4 GiB. Its original generator seed was not reconstructed;
membership/stat manifests and consistent published digests identify the corpus.
The original source remains outside automatic cleanup. Device topology, flags,
metrics/readback, preparation and storage contention differ across studies.

| Study / mechanism | Qualified conclusion | Historical evidence |
| --- | --- | --- |
| Initial assessment `0e4595e` | 4 KiB band 28.248 s median; 4 GiB 2.287 s. Root admission dominated instrumented small-file wall time. Old hash-refactor ratios are context, not a causal regression measurement. | [EV-0016](../evidence/EV-0016/README.md); separate 4 TB SN850X F:/G:, CPython 3.13.14 / xxhash 3.8.1. |
| Root admission holds, 2026-09-28 | Immutable root evidence and invocation holds reduce repeated admission; exact final-path corroboration and current held attributes remain required. | [EV-0034](../evidence/EV-0034/README.md); fallback/native swap and differential controls separate from throughput. |
| Verifier/preflight holds | Candidate geometry and admitted root resolution reuse have consumer-specific scopes. Scanner's bracketed enumeration is not permission to cache preflight subject admission. | Same root, verifier/resume subtrees; source-derived call counts are not timings. |
| Planner-used drift facts / own-effect version | Reviewed planner facts and actual published metadata remain stable on immediate rerun. | Result-8 measurements in [EV-0017](../evidence/EV-0017/README.md); exact readback/recording/source checks, not relaxed source drift. |
| Handle continuity / adjacent native checks | Consolidated derivation and retained published-file handle avoid duplicate work while preserving explicit access guards. | Same evidence root; ranges frequently overlap, so no per-commit causal speedup. |
| Direct target writes | Final eligible local direct-write bands passed exact readback; small files retain buffered behavior, source reads remain buffered. | Final result-8/ceilings receipts below; no device ceiling from buffered repeated-source throughput. |
| Source-drive contention | Retain the contended receipt and user-cleared rerun separately. | No hidden outlier deletion or claim that unchanged product explains environmental shifts. |
| Verifier admission assessment | Retained full-read and tap/no-tap observations check evidence/outcome membership. Null-hasher comparison remains a rerun control, not a retained observation. | [EV-0016](../evidence/EV-0016/README.md); open/read costs and hashing are distinct. |

### Integrated direct target writes — 2026-09-30

Result 8 implements the user-selected blanket 8 MiB threshold across device
types (uncommitted candidate on `b9c4ad3`; Result 7 is `878f15e`): five serial
samples per F:→G: band, all 25 executions and readbacks pass,
the three smaller bands report only
buffered writes and the two larger only direct writes with no fallbacks;
aligned backing allocations stay within 32 MiB.

| Band | Median [min–max], s | MiB/s | Result 7 median, s |
| --- | ---: | ---: | ---: |
| 1,000 × 4 KiB | 2.789 [2.557–2.902] | 1.401 | 3.341 |
| 512 × 128 KiB | 1.474 [1.322–1.581] | 43.428 | 1.740 |
| 64 × 4 MiB | 0.351 [0.328–0.385] | 728.517 | 0.356 |
| 4 × 128 MiB | 0.129 [0.127–0.137] | 3,965.116 | 0.290 |
| 1 × 4 GiB | 0.909 [0.778–1.135] | 4,504.627 | 1.924 |

Only the 4 MiB band overlaps its predecessor's range. Small-file backend/outside
medians are 0.106/2.683 s; the 4 GiB split is 0.904/0.006 s. The 4 GiB median
is 52.7% shorter. All five samples remain, including the 1.135 s large-file
tail. The 4 KiB goal of
1.6 MiB/s remains unmet; per-file work outside the copy backend dominates.
Sequential historical endpoints do not isolate causality, and repeated-source
results are not cold-cache ceilings, other-device throughput, SQLite or GUI
measurements. The threshold sweep is diagnostic and selects no device-specific
policy. [EV-0017](../evidence/EV-0017/README.md) keeps the comparison, band
summaries, commands and host identities.

Stable metadata, all-copy readback, source/dependency rechecks, zero
reservations and manifest-scoped cleanup are validity conditions, not optional
timing overhead. Independent backend/outside medians need not sum to executor
medians, and inclusive profiles overlap. Neither unbuffered-read probes nor warm
repeated-source numbers establish integrated cold-read gains. A parent-directory
flush saving around 0.22 ms per 4 KiB file does not justify grouped flush/ledger
acknowledgment without a new durability design. Keep source, runtime, storage,
producer and checker closure and complete original samples when reusing a
historical conclusion.

## Comparison view — 2026-12-26

Diagnostic for the [task-local view](PRESENTATION.md#views-windows-and-selection)
on a shared Windows 11 build 26300 host with CPython 3.15.2 x64. Start one
process per version. Construct the in-memory snapshot once. Under each
paired folder d000 to d149 put 999 files numbered consecutively across
folders from f000000.bin through f149849.bin. For file number n use size
n modulo 17 bytes and cycle Same, Only A and Only B from zero. That gives
150,000 rows excluding the root.

Run the sequence below three times, starting with a new `ComparisonReview`.
Time construction and each update separately with `perf_counter`, excluding
window reads, scanning, transport and rendering. Keep the initial filename
order until the size sort. Compare each summary, first four rows at offset
zero, last source item's anchor index, filtered count and four visible buffers
against the baseline outside the timings. These are medians in milliseconds,
with no timing gate.

| Gesture | Rows shown | `eb6d982b` | Reused indexes |
| --- | ---: | ---: | ---: |
| Open | 150,000 | 613.08 | 501.39 |
| Search for `F149848` | 2 | 408.97 | 71.60 |
| Clear search and select Only A | 50,100 | 415.35 | 128.38 |
| Clear filter | 150,000 | 471.87 | 198.19 |
| Sort by A size descending | 150,000 | 566.61 | 359.59 |
| Search for `F149848` and select Only A | 2 | 390.63 | 72.79 |

All comparisons matched. The candidate used the same base with changes to
`interfaces/web/comparison_review.py`, `workflows/comparison.py` and
`workflows/node_tree.py` under `namisync/`. Their LF-normalized SHA-256
prefixes were `f2f5a1f096cf9b14`, `2d121e349d903c85` and `b92603c82f0c548f`
respectively.
