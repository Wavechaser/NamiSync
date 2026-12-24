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
Condensing a study does not turn an incomplete receipt into a pass or discard
its runtime, observer, source or workload qualifications. Measurement output is
kept or promoted under the
[retention policy](procedures/CLOSEOUT.md#evidence-retention).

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
same-parent prior leaf that differs only in case and its existing expected stat.
Indices 3 and 12 exchange RECASE/NOOP kinds so numeric filename witnesses remain
unchanged and every recase has a caseable leaf. Both base and information-heavy
manifests preserve all facts except artifact digest and plan fingerprint:
population, kind counts, dependency/path depth, sibling geometry, selection
facts and raw sort witnesses remain unchanged. The initial published base view
still exposes 119,968 rootless rows and complete 256-row windows. Its realized
window now passes the unchanged browser validator; a missing prior name remains
rejected. Historical authorities and timing receipts retain their original
bytes and producer identity. Changed fixture and payload representation require
fresh affected observations; those historical timings do not describe the
corrected fixture. No timing baseline is accepted by this correction.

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

The renewed collection passes on clean `cfeac2d9`, using the selected runtime
above, the same reference machine, AC power and the user-confirmed quiet
desktop. All twenty timed children completed without retries. Independent
review reconciles source/runtime/profile identities, raw hashes and metrics.

| Obligation | Children | Result | Unchanged limit |
| --- | ---: | ---: | ---: |
| Inventory cold base / information-heavy | 5 / 5 | max 1.479 / 2.114 s | 3 / 6 s |
| History 50-run summary | 5 (10 readings) | max 1.681 s | 3 s |
| History item / event pages | 5 (200 each) | p95 18.93 / 19.30 ms; max 33.82 / 29.81 ms | 500 ms / 1 s |
| Bridge reliable/terminal | 5 (3,100 events) | worst p95 6 ms; max 51 ms; no Gap | 100 / 250 ms |
| Bridge progress | 5 (7,490 events) | worst p95 42 ms; max 47 ms; monotonic | 1 / 2 s |

History's worst normal commit was 54.03 ms; maximum pending state was 256
events / 109,568 bytes, with recording and audit assertions satisfied.
Committed receipts: [Inventory raw](../evidence/EV-0039/r3_inventory_cold_20261110_raw.json),
[Inventory verdict](../evidence/EV-0039/r3_inventory_cold_20261110_validation.json)
and [History/bridge verdict](../evidence/EV-0039/r3_br_g_42_validation_20261110.json).
[EV-0032](../evidence/EV-0032/README.md) keeps the collection's identity,
profile, commands, index, validation and independent review; full reports and
logs were not retained.
These results renew the named timing gates only, not SH-G-15 or a universal
speed claim. Historical receipts and their scope remain unchanged.

The preceding procedure was first completed on `cbb07d5f` with CPython 3.13.17 /
SQLite 3.50.4. Its Inventory maxima were 1.623/2.297 seconds, History summary
1.736 seconds, item/event page p95 21.2/20.8 ms and maxima 23.5/22.1 ms, bridge
reliable worst p95/max 10/40 ms and progress 45/51 ms. It remains historical
profile-qualified acceptance, not the serviced runtime's receipt. Committed
`r3_*20261109*.json` authorities (now in [EV-0039](../evidence/EV-0039/README.md))
and original logs are unchanged; the result
above is the renewed profile, not a retuned limit.

### R3 acceptance result — 2026-11-09

The original clean `cbb07d5f` five-child collections passed without retries;
the profile and metrics are summarized above. [Inventory raw](../evidence/EV-0039/r3_inventory_cold_20261109_raw.json),
[validation](../evidence/EV-0039/r3_inventory_cold_20261109_validation.json)
and [History/bridge validation](../evidence/EV-0039/r3_br_g_42_validation_20261109.json)
bind the original source/runtime/hash population. [EV-0030](../evidence/EV-0030/README.md)
keeps the collection's profile, run log, index and validation; raw reports and
Inventory child logs were not retained.
Relevant source/profile changes require renewal; those original passes remain
scoped rather than silently authenticating the current checkout.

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

**BC1 observer correction (2026-10-07).** The original C5 collector wrapped
every byte-budget consume call, adding Python observer work to the scalar
character loop. Its capture and round-trip timings therefore overstate the
uninstrumented loop's cost by an uncalibrated amount. Preserve those raw results
as original-method diagnostics. BC1 observes the actual budget at capture scope,
without wrapping consume, and recollects the unchanged-product baseline before
the bounded bulk counter comparison. Both use the same six-child corpus below,
same pinned runtime/profile and same corrected observer. Evidence:
[EV-0008](../evidence/EV-0008/README.md). No new latency gate is introduced; the
suggested 40 ms jumps and 100 ms bursts are hypotheses, not acceptance criteria.
Remaining-capture, row-field, DOM-stage and steady-scroll profiling is separate
from these headline timings and authorizes no additional product optimization.

BC1's counter uses 4,096-character chunks, with the original scalar rules only
for a chunk that fails encoding or byte admission. Its bounded design probe
compares mixed escapes, control characters, UTF-8 widths, emoji, noncharacters
and surrogates with the old counter, including remaining budgets and exception
precedence/context. Exact byte/custody tests remain behavior gates, independently
of speed. Design microbenchmarks select a modest chunk size; the repeated
installed baseline/comparison, not those loop samples, diagnoses user latency.

This diagnostic has no latency SLO, tail percentile or release ceiling.
Its original baseline followed GUI-C4 (`3c984b6`) before Inventory request
coalescing; new observations bind the current installed product separately. The finite corpus is the existing base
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
authority, measurement and receipt files retired to Git and listed in
[EV-0039](../evidence/EV-0039/README.md) remain byte-identical historical
evidence at their stated revisions. Their
readiness children, 35-case/78-attempt collection indexes, source-hash
certificates and legacy validators were retired from current execution by
AB-2. They neither authenticate a new checkout nor prescribe a new selected
case. The old full methods and exact validators remain recoverable from the
recorded Git revisions; use the current selected-case procedure above for
new exploratory observations.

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

### Ledger v5 to v6 by phase — 2026-12-19

M2-B21 O2's diagnostic, not acceptance: [DATABASE](DATABASE.md#migration) owns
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

### Ready start with adoption — 2026-12-19

M2-B21 O2c's diagnostic, not acceptance: [DATABASE](DATABASE.md#runtime-reader-ownership-and-admission-diagnostics)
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

### Desktop launches — 2026-12-19

M2-B21 O2b-4's diagnostic, not acceptance: [INTERFACES](INTERFACES.md) owns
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

## Database maintenance

### History prune batches

M2-B3c O1 diagnostic on 2026-12-22, Windows x64, Python 3.15.2, SQLite
3.53.4, working tree at `43a749cf` with the v10 item-only marks. Record
40 finalized sync runs through the observer, each with 5,000 distinct
successful no-ops (32-digit hexadecimal item IDs starting at zero, path
`a`). On fresh copies of the closed History file, prune stage one and
sample the WAL file length after each batch commit, before compaction.

The largest sample in one pass per run limit was 134.39 MiB for 32 runs,
16.98 MiB for four, 8.57 MiB for two and 4.37 MiB for one. With the
[receipt budget](DATABASE.md#maintenance-claim) and the 32-run limit
together, the same fixture took 40 batches and peaked at 4.37 MiB at
commit boundaries. These observations exclude transient and compaction space.

A separate scratch run, its fixture not recorded, removed 188,800 details in
3.1 s over 22 batches, the longest 0.7 s. That is why automatic pruning has no
time limit: a task start waits only for the current batch.

### Check, backup and restore in an open window — 2026-12-20

M2-B3b outcome 7's diagnostic, not acceptance: [DATABASE](DATABASE.md#data-protection)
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

## Ledger cascade delete

### Forget at the row ceiling — 2026-12-19

M2-B21 O4's diagnostic, not acceptance: [DATABASE](DATABASE.md#persistence-versions)
owns the claim that the v6 indexes keep B3a's forget linear, closed under
[DEFENSE §7](DEFENSE.md#7-quantitative-evidence-and-measurement-authority) by a
source-derived step bound and its counted witness in
`tests/database/test_migration.py`, not by these times. Profile: Windows 11
Pro 10.0.26300, i7-13700K, 64 GiB RAM, WD_BLACK SN850X NVMe (NTFS), Python
3.15.2, SQLite 3.53.4, product source unchanged at `dba61e65`, warm cache;
the machine was not reserved for it.
Record: [EV-0065](../evidence/EV-0065/README.md).

Fixture: the saved v5 pair stepped to v6 by `migrate_database`, then one
mapping between two new locations, 150,000 inventory rows each (full
identity, 32-byte digest, attestation) and 150,000 correspondence pairs,
checkpointed (157.3 MiB). Each run copies it fresh and runs
`DELETE FROM inventory WHERE location_id = ?` for one location through
`connect_ledger_writer` (foreign keys on, WAL) in one transaction; three
runs per side, medians in seconds, ranges in brackets.

| Location deleted | DELETE | With COMMIT | WAL after | VM steps |
| --- | ---: | ---: | ---: | ---: |
| Source | 0.75 | 0.98 [0.97–0.98] | 89.1 MiB | 16.2 M (108 a row) |
| Target | 0.69 | 0.91 [0.90–0.91] | 84.0 MiB | 15.3 M (102 a row) |

- The step counts are deterministic for this SQLite and schema, and the same
  per row at 1,000 to 4,000 rows; the witness's derived bound at 150,000
  rows and pairs is 72.45 M. With both indexes dropped, the steps per row
  grow with the pairs (about 7,200 at 1,000 pairs and 28,200 at 4,000), and
  the witness interrupts the 150,000-row delete at its bound.
- The design consult's earlier figure (about 1.9 s, 122 MiB WAL) used its own
  fixture, not recorded here, so the two are not compared.

### Forget review and commit — 2026-12-19

M2-B3a O3's diagnostic, not acceptance: forget has no row ceiling (user
decision), and [DATABASE](DATABASE.md#forget) owns its transaction. Profile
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

### Purge review and commit — 2026-12-19

M2-B3a O4's diagnostic, not acceptance: purge has no row ceiling (user
decision), and [DATABASE](DATABASE.md#purge) owns its transaction. Profile as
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

## Other measurement families

### Bridge transport custody

The [S15 diagnostics](#s15-transport-diagnostics) describe current
observation timing and custody. The AB-8 diagnostic used the earlier
`next_events` response with a Python task snapshot. Its v5 page decoded
1–1,500 byte coordinates, checked item-free terminal facts and used
ordered ItemOutcome IDs as its independent browser witness. Its endpoint
and memory roots differ from those for current snapshots. Rate and ETA
remain product feedback based on monotonic sink samples.

The 2026-10-04 command-catalog repair run used archived product `5b62ee5` and
the corrected working-tree driver. `installed.json` ([EV-0007](../evidence/EV-0007/README.md))
records `status=complete`, `measurement_valid=true`, four valid sessions and
complete runtime diagnostics. `event_passed` and `passed` remain false; this
verifies receipt compatibility, not new timing, memory or custody acceptance.

The 2026-09-27 repair verification used archived product `639b2ea` and the
IR-BRIDGE working-tree driver. `bridge-full-final.json` ([EV-0005](../evidence/EV-0005/README.md))
records `status=complete`, `measurement_valid=true`, four valid sessions with
150 ordered reliable outcomes each, and no gaps or browser failures. Historical
`passed`/`event_passed` are false; this is endpoint completion, not new timing or
custody acceptance. The injected-report-failure receipt in the same directory
records an intentional rejection after five accepted batches, normal host exit,
the original error and report metadata, and a `raw_evidence` directory containing
failure/final milestones, authenticated samples and four unfinished producer
timing streams. Earlier failed receipts remain alongside the final evidence.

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

### Selection study — 2026-12-17

These Windows diagnostics compare the ordered drain at `75275191` (A)
with continuous host reduction and repeatable state reads (C). They inform
the [design decision](BRIDGE.md#task-observation-protocol). They establish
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

### Batched snapshot reads — 2026-12-18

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
[EV-0063](../evidence/EV-0063/README.md) passed both cases at `d221bc78`.
All 20 sessions completed without gaps. An earlier collection that day
failed on lost memory evidence, not latency, and was repeated whole after
the sampler fix ([BUG-0433](BUGS.md#bug-0433)).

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

### Row attachment fix: remaining idle observations — 2026-11-10–11

After the user authorized the small rail fix and remaining idle measurements,
clean `1d936876` was rebuilt in a fresh environment. Portable ZIP SHA-256:
`fca5c839cb9e4fb7a47e343656b08a9587961e2cdf2ccf8a920652875970311f`.
Independent comparison finds unchanged native inputs/notices and byte-identical
embedded executable archives; bundle differences are the rail asset and
attributable README/install/build metadata. The earlier package is untouched.

The unchanged collector ran only `idle-open-01` then `payload-01`, from
2026-11-10 23:05 to 2026-11-11 00:13 Shanghai time. The complete 3,600-second
open-task idle window follows a reviewed 10k × 32 B copy. Both requested runs
are valid and pass every applicable historical predicate. No soak was repeated.
The existing estimator omits the first ten idle minutes; its final 3,000 seconds
contain 3,000 complete samples with a maximum sample gap of 1.016 seconds.

| Observation | Open 10k task | Payload (1 × 4 GiB, 64 × 4 MiB) |
| --- | ---: | ---: |
| Whole-app sampled peak | 1,129.746 MiB | 442.828 MiB |
| Open-idle median private memory | 554.715 MiB | — |
| Open-idle memory slope | +0.001 MiB / 10 min | — |
| Maximum settled memory after task close | 551.262 MiB | 405.535 MiB |
| Final idle median private memory | 551.262 MiB | 404.104 MiB |

All three task closes succeeded. Both apps exited 0 with empty owned Jobs;
all three deferred source/target hash comparisons passed. The collector also
verified the supplied corpus metadata and extracted bundle were unchanged.
The original timeout's exact input ordering remains unproven; these results
verify the corrected package's requested paths, not universal leak freedom.

Evidence: [EV-0032](../evidence/EV-0032/README.md) keeps attempt 04's
`package/independent-comparison-02.json`, `package/artifact-comparison-review.md`,
`resources/identity.json` and `resources/validation.json` as a failure record;
schedule samples were not retained. The raw schedule
validator correctly reports FAIL because the other 15 profiles were deliberately
not repeated. Its two present run rows are valid with no failed predicates.
Do not relabel this partial collection a complete 17-run pass or rewrite the
earlier Resources03 receipt. The archived M1 register retains the user's non-blocking SH-G-15
resource disposition.
Independent metric/provenance review is `resources/review.md`.

### Release repair resource attempt on `cfeac2d9` — 2026-11-10

Resources03 used the independently reviewed serviced portable ZIP, SHA-256
`a840c9b0fedc31a442e677cb81c7281d5901ed9eafa1e1d25f31c991d9ceff5a`,
the selected CPython 3.15.2 stack, the same reference host and the unchanged
SH-G-15 v1 schedule and budgets. Collection started at 07:29:56 UTC and
stopped at the payload profile; the runner finished at 11:12:46 UTC.
**The raw verdict is FAIL and incomplete.** Fifteen
runs are valid, the payload run is invalid and `idle-open-01` never started.
On 2026-11-10 the user confirmed that resource measurements are non-blocking
under the accepted SH-G-15 disposition, including the approximately 2.4 GB
peak observed in the 100k collections. The raw validator yardsticks below are
not renewed release blockers. The user requested targeted Close investigation
without another long soak; missing coverage remains explicitly unmeasured.

| Observation | Runs 1 / 2 / 3 | Historical validator yardstick |
| --- | --- | --- |
| 100k whole-app peak | 2,309.039 / 2,348.285 / 2,346.273 MiB | 2,048 MiB |
| Soak memory slope, cycles 21–100 | 0.366 / 0.448 / 0.347 MiB/cycle | 0.2 MiB/cycle |
| Soak first/last median memory shift | 24.129 / 28.631 / 20.109 MiB | 20 MiB |
| Soak handle slope | 2.699 / −1.780 / 2.575 handles/cycle | 1 handle/cycle |
| Soak GUI-object growth | 0.5 / −1.5 / −0.5 | 10 |

There are eleven exceeded run/predicate pairs across six valid runs, versus
seven pairs in the previously accepted candidate. The other nine valid runs
have no numerical exceedances, including three startup controls without
numerical predicates. Plain startup, 10k and closed-memory checks pass;
the new handle-slope observations do not by themselves establish a leak.
Recomputing the same cycle-window estimator by role locates the two rising
handle trends in the host: 2.645 / −1.766 / 2.631 handles/cycle. Browser,
renderer and GPU handle slopes are near zero. The samples cannot identify
handle types or owners. The final 120-second idle ends only five handles
below each cycle-100 median, still 560 / 846 / 174 above that app's initial
idle count. Ownership/lifetime investigation is a deferred diagnostic, not a
leak claim or a blocker for the requested Close investigation.
Renderer memory slopes remain about 0.20–0.22
MiB/cycle across both attempts; higher GPU contributions in runs 1/2 and host
memory in run 2 contribute to the current whole-app memory observations.
Role medians are not additive, and this decomposition is not causal proof.

The payload's second copy (64 × 4 MiB) reached execution and verification
completion, but the driver timed out after its Close gesture. Its screenshot
shows the retained completed task without a Close-pending/refusal message.
The driver records CDP input delivery, not proof that the intended control
received the trusted click; the failure's cause is not established. No
product or collector correction is included in this attempt. The final idle
window and the following hour-long open-task case are missing.
Two separately retained payload-only diagnostic pilots add bounded passive
input/completion tracing while preserving the original gestures and timeout.
Both complete with exact mirrors and normal empty-Job exits. They do not
reproduce the timeout, establish its cause or replace the missing acceptance
coverage; instrumentation can perturb an input race.

All sixteen launched apps exited 0 with empty owned Jobs. All 300 soak and
six scale mirror checks passed, as did the first payload mirror. Because the
second payload audit is registered only after task Close, a separate read-only
post-failure SHA-256 audit verified all 64 source/target files. Supplemental
post-stop checks also confirm all 65 supplied-corpus sizes/timestamps and all
341 extracted bundle paths/hashes remain unchanged. They do not repair the
incomplete collector receipt or supply missing observation windows.

Evidence: [EV-0032](../evidence/EV-0032/README.md) keeps attempt 03's resource
identity, `validation.json` as a failure record, `payload-failure-mirror.json`
and the independent reconciliation and comparison `resources-review.md`.
Schedule samples and the payload failure screenshot were not retained.
The user's non-blocking disposition does not turn missing observations into
measurements or establish universal leak freedom. Preserve the original raw
verdict and distinguish the Close investigation from resource optimization.

#### Bounded Close-input diagnosis — 2026-11-10

The exact `cfeac2d9` packaged WebView2 reproduces a lost click in the shipped
`rail.js`. A fixture rail uses inert callbacks and trusted native mouse input.
Two controls without a repaint each invoke the fixture Close callback once. One unchanged
`rail.render` between mouse-down and mouse-up removes and re-adds the existing
row; the same enabled button remains at the same coordinates, but focus is
lost and the browser emits no click. Close's callback is never invoked.
This demonstrates a product input defect, without filesystem effects or a
soak. It does not prove that this ordering caused the original untraced timeout.

Evidence: the rail-click probe result in [EV-0032](../evidence/EV-0032/README.md).
The follow-up correction leaves correctly positioned rows attached. The
ordinary regression fails on the old renderer and passes after correction;
the native trusted down/render/up diagnostic now retains focus and invokes
the exact fixture callback once. Both controls also pass, with no row moves.
The native diagnostic uses a separate old-package extraction with only the
corrected rail asset overlaid; it is not new-package acceptance. Evidence is
under `portable/rail-fix-20261110/` and `portable/rail-fix-native-20261110-02/`.
No Close replay or backend lifecycle change is included.

### R4 candidate resource schedule on `1f632b13` — 2026-11-10

**Artifact.** `build/m1-r4-20261109/package/NamiSync-windows-x64-dev.zip`,
SHA-256 `58429fa854c3161cd5e43bffeaedda05fc6373541430ece369009af40547478f`,
built by that folder's `build_package.ps1` (same hash-locked recipe and offline
downloads as R2) from clean `1f632b13`. The final R4 candidate `3ece185f`
changes only a test driver; its package has identical wheel members and
executable payloads ([M1 register](obsolete/M1_REGISTER.md#m1-release--authorized-2026-11-04), "R4 candidate run"), so these results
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

### Historical resource comparisons

| Study | 10k peak / settled, MiB | 100k peak / settled, MiB | Scope and limitation |
| --- | --- | --- | --- |
| `b6a4fefe`, WebView2 156 | 950–976 / 826–842 | 2,365–2,557 / 1,999–2,126 | Full 17-run invocation; exact mirrors and normal exits; informational yardstick verdict. |
| `733f0cb1`, WebView2 157 | 1,101–1,224 / 527–540 | 3,298–3,674 / 689–793 | Same schedule; lower settled memory, higher execution allocation; runtime/product both changed. |
| R4 `1f632b13` / `3ece185f` | 964–1,111 / 501–558 | 2,316–2,404 / 719–726 | User accepts measured schedule; raw failed predicates retained above. |

[EV-0033](../evidence/EV-0033/README.md) keeps both schedules' package/tool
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

### Multi-task, copy and verification attribution

On `b6a4fefe`, six open 10k tasks (four executed, two Plan-only) used 1,260 MiB,
not the approximately 2.4 GiB predicted by adding isolated task deltas. Forced
GC left 764 MiB; closing all left 660 MiB, with about 285 MiB in the host.
Renderer garbage was reused, while host high-water retention followed prior
peak use. Same-volume work was serialized by admission: a concurrent Plan took
87 seconds rather than its normal five. Disjoint-volume concurrent executions
were not measured. Evidence: the multi-task result, host timers and top profile
frames and allocators in [EV-0033](../evidence/EV-0033/README.md).

Source-service timers on the same 10k corpus found about 43.5 seconds in Execute
and 52.8 in Verify. Freshly written files' first data opens cost 3.3–3.7 ms;
second opens 0.03–0.07 ms, insensitive to buffered/unbuffered flags in the probe.
Defender was enabled but no provider trace isolated the cause. GIL-releasing
calls are overweighted by the stack sampler; use it for paths, not shares.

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

### Plan Follow allocation reduction — 2026-11-08

Compatible rows remain attached as the window moves; compatible detail facts
update without rebuilding unchanged cells. The measured reduction addresses
allocation churn, not a new retained window or looser identity fence. Evidence:
[EV-0018](../evidence/EV-0018/README.md).
PRESENTATION owns current behavior and the one-window/focus/selection contracts.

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

### Execution time: GUI versus headless — 2026-11-09

Alternating batches of `7413a833` measured headless execution at 93–99 seconds
through batch 7 and 105–107 in batch 10; unchanged GUI ranged 110–167 seconds.
Within-batch GUI excess was 16–71 seconds, so a single pair cannot resolve a
14% gain. Lower GIL switch interval, 200 ms collection and disabled throttling
did not remove the difference; sampled worker calls rarely used efficiency cores.
Minimizing recovered about half the GUI excess, leaving in-process bridge/drain
work. A source move outside the GUI interpreter would be a separate architecture
decision. One minimized efficiency-core outlier remained unexplained. Evidence:
per-batch aggregates in [EV-0015](../evidence/EV-0015/README.md), without the
individual trial rows or a recovered per-trial source freeze; no product
scheduling change follows these trials.

### Post-allocation reclamation probes — 2026-11-07

V8/allocator/working-set diagnostics use distinct mechanisms and endpoints.
Forced collection demonstrates collectability at measured fixture sizes, not
automatic timely collection or universal leak freedom. Native Low-memory target
and browser GC were separately observed with Normal restoration, exact mirrors
and normal shutdown. The shipped backend-idle collection gate remains bounded
maintenance with admission waiting; new phase/owner/input retires stale intent.

### Backend-idle renderer collection — 2026-11-07

Idle collection is a host-owned Windows maintenance operation, separate from
task mutation and rate/ETA. The renderer stays responsive and active workflow
work is excluded. Subsequent admission waiting closes the maintenance/start
seam without imposing an execute-time heap policy. Historical controls distinguish
the live collector from no-op variants; resource effects must use the recorded
product/runtime pairing.

### Shared executor root spelling consolidation — 2026-11-07

Shared admitted spelling and direct consumers were consolidated without lending
one consumer's root hold to another. Source/native/differential witnesses preserve
fresh held attributes, descendants and fallback. Evidence:
[EV-0026](../evidence/EV-0026/README.md); EXECUTOR/CORE own the mechanism and policy.

### Copy paths, verification overlap and host retention — 2026-11-07

The attribution and future-overlap boundary above separate copy, first Verify
opens and host high-water retention. No grouped durability, Execute/Verify
overlap or concurrent verifier was implemented by this investigation. Resource
and timing observations stay with their original source/driver/runtime identities.

### Visible Plan refresh during Follow — 2026-11-06

Visible Plan refresh and first-open/recording diagnostics motivated later row
reuse and cadence work. The early timed variants are historical observations,
not shipped 200 ms collection or a durable-batching design. Later matched
comparisons and current PRESENTATION/BRIDGE behavior supersede their tentative
remedy instructions; original raw measurements retain their endpoints.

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

### Table loading and Down-hold — 2026-12-02

GUI-C5 at `86d925d3` against v0.1.0 (`b0a3fe13`), each build with its own
tree's collector, keeps the same request counts, discards and single
outstanding read. Plan paint opportunity is 4–7 ms later on warm gestures
(covered return unchanged) and about 10 ms later initially, alongside a larger
DOM span whose hook moved with the shared data table. Inventory stays within
the ±2–4 ms per-child spread.

The Down-hold method above compares `b7f288ad` with `9bb5028c`. Values are
medians over six holds, with p95 in parentheses:

| Hold | Paint interval ms | Rows per paint | Keydown → painted ms | Lost presses per hold | Details reads per hold |
| --- | --- | --- | --- | --- | --- |
| Plan 33 ms | 99.2 (169.3) → 33.9 (39.6) | 3, up to 5 → 1 | 80.8 (153.1) → 51.2 (62.8) | 0 → 0 | 16–20 → 59–60 |
| Inventory 50 ms | 100.0 (108.4) → 50.0 (57.7) | 1–3 → 1 | 397.8 (1,287.7; 104 never reached) → 33.6 (40.0) | 4–29 → 0 | 30–32 → 60 |

Before the fix, a newer press retired completed window reads, so only 37–51% of
reads painted, and each painted read rebuilt the window (about 23 ms of DOM
work). v0.1.0 shows the same starvation. After the fix every read paints, a
highlight step repaints in place (0.7–0.9 ms of DOM work) and Inventory no
longer drops presses as highlight conflicts. After the fix, Plan at 50 ms and
Inventory at 33 ms also follow their cadence (median intervals 50.0 and 38.1 ms).
The fix issues one Details read per painted step even with Details hidden. Their
browser round trips (median 6.4 ms Plan, 1.5 ms Inventory) include queueing and
do not isolate host CPU, which was not measured.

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

M2-B10c measured the page when 127 sessions end at once, on `2f28275e` with the
paced releases of [BRIDGE](BRIDGE.md#small-asynchronous-native-commands). Every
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

### Plan string-sharing diagnostics — 2026-11-09

Projection attribution corrected the 17.9 MiB bucket to existing node IDs rather
than new folder paths; about 20.7 KiB of exclusive display strings cannot explain
the construction-overlap peak. Slot growth does not itself decompose private
memory. Final equal-key/basename sharing reduces diagnostic overlap peak about
14–16 MiB in three matched pairs; cold timing ranges overlap. Sparse-record
materialization, field mapping and combined projection builders remain unshipped.
[EV-0028](../evidence/EV-0028/README.md) keeps the findings (including failures),
source fingerprints and comparisons; source manifests and per-run reports were
not retained. No broader memory/speed acceptance follows.

### Current-source BR-G-42 diagnostics — 2026-11-09

Diagnostics at `ddf1afe9` stayed within the historical targets for bridge events,
Plan, execution UI and History. The selected execution-UI driver was realigned
to typed replies/task identity, and Inventory keyboard setup now waits for
authoritative highlight adoption. Source/fixture changes invalidate affected
observations; original frozen contracts are not rewritten. Ratified CPython
3.13.17 precedes the later serviced R3 renewal above. These Plan/UI numbers are
advisory under DEFENSE rather than revived release gates.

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
types. Five serial samples per original F:→G: band use the production executor
with buffered source reads. All 25 executions and readbacks pass, with recording
OK, zero final reservations and stable source/product/tools/tests/driver hashes.
The three smaller bands report only buffered writes; the two larger bands report
only direct writes with no fallbacks. Aligned backing allocations remain within
32 MiB. The rig removes every owned target and sidecar.

| Band | Median [min–max], s | MiB/s | Result 7 median, s |
| --- | ---: | ---: | ---: |
| 1,000 × 4 KiB | 2.789 [2.557–2.902] | 1.401 | 3.341 |
| 512 × 128 KiB | 1.474 [1.322–1.581] | 43.428 | 1.740 |
| 64 × 4 MiB | 0.351 [0.328–0.385] | 728.517 | 0.356 |
| 4 × 128 MiB | 0.129 [0.127–0.137] | 3,965.116 | 0.290 |
| 1 × 4 GiB | 0.909 [0.778–1.135] | 4,504.627 | 1.924 |

Only the 4 MiB band overlaps its predecessor's range. Small-file backend/outside
medians are 0.106/2.683 s; the 4 GiB split is 0.904/0.006 s. Separate medians
need not sum to the total. The 4 KiB goal of 1.6 MiB/s remains unmet; per-file
work outside the copy backend dominates. The 4 GiB median is 52.7% shorter,
but these sequential historical endpoints do not isolate causality. All five
samples remain, including the 1.135 s large-file tail. Repeated-source results
are not cold-cache ceilings, other-device throughput, SQLite or GUI measurements.

Evidence: [EV-0017](../evidence/EV-0017/README.md) keeps run
`result8-b9c4ad3e-20260930-201114-989e90d9`'s comparison, band summaries,
commands and host identities. Before/after physical hashes bind the
uncommitted candidate on `b9c4ad3`; predecessor receipts separately identified
accepted result 7 (`878f15e`). The task's `five_band_result8.ps1` and
`five_band_result8_receipt.py` kept the original five-band procedure and added
mode/fallback checks; the scripts were not retained beyond their recorded
commands. The earlier threshold sweep below remains diagnostic;
it does not select device-specific shipping policy.

Intermediate Result 3–7 tables remain recoverable from the source revision's
documentation; their reports were not retained. Stable
metadata, all-copy readback, source/dependency rechecks, zero reservations and
manifest-scoped cleanup are validity conditions, not optional timing overhead.
Independent backend/outside medians need not sum to executor medians, and
inclusive profiles overlap. Neither the
unbuffered-read probes nor warm repeated-source numbers establish integrated
cold-read gains. Parent-directory flush saving around 0.22 ms per 4 KiB file
does not justify grouped flush/ledger acknowledgment without a new durability
design. Device-ceiling probes are controls, not universal throughput guarantees.

Keep source/runtime/storage/producer/checker closure and complete original
samples when reusing a historical conclusion. Current commands and their
validity/cleanup semantics remain in the methods above; no new optimization or
measurement obligation is activated by these compact result summaries.
