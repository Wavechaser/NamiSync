# Table loading against v0.1.0 and Down-hold before/after `9bb5028c`

Diagnostic study, 2026-12-01–02, compacted from `build/m2-loading-20261201/`
on 2026-12-02. Every number is a developer diagnostic under DEFENSE §7: none is
an acceptance gate, target or SLO, and nothing here certifies another revision.
[PERFORMANCE](../../docs/PERFORMANCE.md) holds the method and result summaries.

## Identities

- Builds, each installed from a clean detached worktree with
  `pip install --no-deps --no-build-isolation --no-index --target site-<build>`
  (every install reports distribution `namisync 0.1.0`):
  v0.1.0 `b0a3fe133745b2212b8c7d1254c317879e980f90`;
  M2 `86d925d37fc2031d6f5d2a197a2deedf2e855380`;
  hold baseline `b7f288ade946dd95fa0cd5738dbae89926b92bdd`;
  hold fix `9bb5028c4171890258d9e6b372a8d762f8f15488`.
- Runtime: project venv CPython 3.15.2 (tags/v3.15.2:5e58eaa) x64, pywebview
  6.2.1, pythonnet 3.2.1, clr_loader 0.3.1, bottle 0.13.5, proxy_tools 0.1.0;
  WebView2 158.0.4370.45; CLR 4.0.30319.42000. Every child identified in
  `c5-summary.json` and `hold-receipts.json` imported its build's installed
  product and reported instrumented assets restored.
- Host: Windows 11 Pro 10.0.26300, i7-13700K, 63.7 GB, RTX 3090
  (`c5-host-profile-*.json`). Power plan, unrelated workload and compositor
  presentation unobserved.
- Profile recorded by every child: window 1267×764 CSS px, device pixel ratio
  1.75, Light, normal motion, no forced colors, document visible and focused,
  24 px rows; list viewport 345 px (Plan) / 335 px (Inventory), 14 full rows.
  C5 children record Details hidden; hold children do not record it (inferred
  hidden: same runner and scratch preferences).
- Fixtures: GUI-C5 base Plan (119,968 visible rows) and base Inventory
  (120,000 rows).

## Part 1: GUI-C5 table loading, v0.1.0 against `86d925d3`

Method: PERFORMANCE GUI-C5 unchanged — one representative probe, then the
six-child baseline (three children per component) per build, run strictly one
at a time. Each build used its own tree's collector (`driver_source` clean at
the build commit). Between the two trees the collector changes only follow the
asset rename (`tree.js`/`plan_review.js` → `data_table.js`) and the shared
keyboard target, so Plan's `dom` span is taken in a different function at each
build; paint opportunity, coverage and round trip use unchanged anchors.

Median ms per gesture (v0.1.0 → M2); per-child spread is about ±2–4 ms:

| Component / gesture | Paint opportunity | Uncovered | Round trip | DOM |
| --- | --- | --- | --- | --- |
| Plan initial | 96.1 → 106.5 | 0 → 0 | 24.4 → 23.6 | 23.4 → 33.1 |
| Plan sequential | 64.5 → 71.2 | 45.5 → 48.2 | 22.5 → 22.3 | 21.2 → 24.3 |
| Plan jump | 61.8 → 68.8 | 45.3 → 50.3 | 22.4 → 23.1 | 20.9 → 25.2 |
| Plan covered return | 24.8 → 24.7 | 8.3 → 8.2 | 21.9 → 22.5 | – |
| Plan burst | 136.4 → 142.7 | 117.3 → 122.7 | 21.6 → 21.9 | 19.7 → 24.7 |
| Plan keyboard | 63.0 → 67.1 | 0 → 0 | 22.3 → 22.7 | 19.9 → 22.6 |
| Inventory initial | 98.5 → 102.2 | 0 → 0 | 26.1 → 26.4 | 29.0 → 30.9 |
| Inventory sequential | 70.4 → 71.5 | 49.6 → 51.8 | 24.7 → 25.1 | 23.8 → 24.5 |
| Inventory jump | 68.4 → 67.9 | 49.6 → 49.1 | 24.9 → 25.1 | 23.6 → 23.0 |
| Inventory covered return | 24.1 → 24.9 | 8.1 → 8.1 | 24.6 → 24.7 | – |
| Inventory burst | 126.7 → 126.7 | 106.3 → 105.7 | 24.9 → 24.9 | 21.7 → 22.5 |
| Inventory keyboard | 61.4 → 61.2 | 0 → 0 | 24.9 → 25.1 | 20.9 → 23.8 |

Request counts, discards and maximum outstanding reads (1) are identical. Table
loading is unchanged in mechanism; Plan paints 4–7 ms later on warm gestures
(covered return unchanged) and about 10 ms later initially, alongside its
larger DOM span. Inventory is within child spread. `c5-comparison.txt` has all
fields with minimum–maximum and per-child paint medians.

## Part 2: Down-hold

Method (scratch probe, not tracked tooling): `hold_probe.py` copied into each
build's disposable worktree as `tools/performance/hold_probe.py` reuses that
tree's GUI-C5 installed runner, fixture, asset hooks and parent-owned
restoration, replacing only the browser driver. The composed probe is
`table_loading_probe.mjs` through its `// DRIVER` marker followed by
`hold_driver.mjs` (SHA-256 `86242dba…24d9`); composed SHA-256
`441788d65f3c10369e1d7c9e783ec502213bd49eb32075ecda1c8f3282cddce7`, identical
for all four builds. Two fresh children per component and build; each child
runs six holds at cadences 33, 50, 33, 50, 33, 50 ms. Each hold settles at
scroll index 20,032, clicks that row, waits for authoritative highlight and
focus, then dispatches 60 synthetic `keydown` ArrowDown events (`repeat` after
the first) on `document.activeElement` from a fixed `setTimeout` schedule and
waits up to 900 frames for the final row to settle. Every animation frame
samples the highlighted, `data-active` and focused row and the first visible
row; every bridge command is recorded.

Derived metrics: a paint is a frame sample whose marker row changed; interval
is between consecutive paints; rows per paint is that change;
keydown → painted is press to the first frame at or past the row that press
targets; lost presses are expected final row minus reached row; last key →
final row is the last press to the first frame of the final marker run.

| Hold (6 holds each) | Interval median / p95 ms | Rows per paint | Reads adopted | Keydown → painted median / p95 ms | Lost presses per hold | Details reads per hold |
| --- | --- | --- | --- | --- | --- | --- |
| Plan 33 ms, `b7f288ad` | 99.2 / 169.3 | median 3, {1:7, 2:6, 3:60, 4:9, 5:25} | 107/290 | 80.8 / 153.1 | 0 | 16–20 |
| Plan 33 ms, `9bb5028c` | 33.9 / 39.6 | {1:354, 2:3} | 357/357 | 51.2 / 62.8 | 0 | 59–60 |
| Inventory 50 ms, `b7f288ad` | 100.0 / 108.4 | {1:116, 2:64, 3:4} | 184/360 | 397.8 / 1287.7 (104 never reached) | 29, 28, 29, 6, 8, 4 | 30–32 |
| Inventory 50 ms, `9bb5028c` | 50.0 / 57.7 | {1:360} | 360/360 | 33.6 / 40.0 | 0 | 60 |

- Paints per press: Plan 0.30 → 0.99; Inventory 0.51 → 1.00. DOM work per
  adopted window: 22.9 → 0.7 ms (Plan), 23.1 → 0.9 ms (Inventory).
- Last key → final row painted: Plan about 60 → 63 ms; Inventory 33.4 ms after
  the fix (before, no hold settled and the final painted row was wrong).
- Inventory's lost presses equal its highlight-mutation conflicts per hold.
- Other cadences after the fix (`hold-analysis-before-after.txt`): Plan 50 ms
  interval 50.0 / 57.6 ms, one row per paint; Inventory 33 ms 38.1 / 42.7 ms,
  0.89 paints per press, no lost presses (before: 1–2 lost per hold).
- Details cost of the fix: one Details read per painted step with Details
  hidden. Median browser round trip after the fix 6.4 ms (Plan) and 1.5 ms
  (Inventory), against 15.4 / 14.0 ms before; these include main-thread
  queueing and do not isolate host CPU, which was not measured.
- Main-thread block proxy (`hold-mainthread-before-after.txt`, first child
  only): time from a window adoption to the dispatch of the next key already
  due fell from a median 39–40 to 9 ms at 33 ms, and from 38–40 to 3 ms at
  50 ms (one or two samples after the fix). Synthetic keys ran late before the
  fix (median 7–18 ms) and close to schedule after it (0.8–2.2 ms).

First study (`hold-analysis-v010-head.txt`, v0.1.0 against `86d925d3`, older
analyzer phrasing, Inventory one child per build): the read-retire starvation
exists at v0.1.0, so the Plan stutter is not new in M2; v0.1.0 Plan at 33 ms
painted every ~134 ms in 3–4-row hops with 80/321 reads adopted. Inventory lost
1–3 presses per hold at v0.1.0 against 14–28 at M2's 50 ms holds. Its v0.1.0
Plan `try1` and M2 Plan `c1` children ran a driver revision from before the
initial-observer fix that the later children use; that revision was not
retained.

## Not covered

Native key repeat (all input is synthetic DOM `keydown`), compositor
presentation, Shift+Arrow holds, Details expanded, other window sizes, scale or
themes, host CPU of Details reads, and holds near list ends.

## Inferred, not measured

- Why the old stepping looked worse: the highlight stays in place on screen
  while the list scrolls beneath it in 3-row hops.
- That users saw a conflict message for Inventory's lost presses.
- That native key repeat queues like the synthetic schedule.
- The split of the ~40 ms main-thread block between DOM rebuild and layout.
- Details hidden during the holds (see Identities).

## Files

| File | Source and content |
| --- | --- |
| `c5-comparison.txt` | `summarize_c5.py` over the four C5 baseline reports; reproduced line for line at compaction. |
| `c5-summary.json` | `promote.py`: each baseline report's identity (path, size, SHA-256), environment, the collector's aggregate statistics, and per-child profile, runtime, restoration and paint medians. Replaces the raw reports. |
| `c5-host-profile-v010.json`, `c5-host-profile-head.json` | The collector's required host profiles, original bytes, renamed by build. |
| `hold-events-{plan-33ms,inventory-50ms}-{before,after}.json` | `promote.py`: every press and bridge command per headline hold, plus frame-sample change points (first, last and every marker or first-row change), times relative to hold start rounded to 0.1 ms. |
| `hold-receipts.json` | Identities of the eight before/after raw receipts condensed into the event files. |
| `headlines-recomputed.txt` | `recompute_headlines.py` over the event files; agrees with the raw-receipt analysis to within 0.1 ms rounding and adds round trips by command. |
| `hold-analysis-before-after.txt` | `compare_hold.py` over the eight raw receipts, all four cadence groups; byte-identical on rerun. |
| `hold-mainthread-before-after.txt` | `mainthread.py` over the first child of each before/after group. |
| `hold-analysis-v010-head.txt` | `analyze_hold.py` over the first study's six completed receipts. |
| `hold_driver.mjs`, `hold_probe.py` | Scratch driver half and runner wrapper. |
| `analyze_hold.py`, `compare_hold.py`, `mainthread.py`, `summarize_c5.py`, `promote.py`, `recompute_headlines.py` | Producers of the files above. |

Run scripts, not retained. They ran these commands one at a time with the venv
interpreter from `build/m2-loading-20261201/wt-<build>`:

- `run-c5.ps1` (SHA-256 `5161c43b…5c2a`):
  `python -m tools.performance.table_loading --probe CASE --installed-root site-<build> --output …`
  and `python -m tools performance table-loading CASE --installed-root site-<build> --json …`;
- `run-hold.ps1` (`fc7237a3…7d4f`):
  `python -m tools.performance.hold_probe --run CASE --installed-root site-<build> --output …`.

## Not retained

Raw dumps whose numbers are condensed above; identities allow the method to be
rerun:

- C5 baseline reports (585–602 KB each): identities in `c5-summary.json`.
- C5 representative probes, validating the seam only:
  `c5-v010/c5-representative-plan-base.json` 131,812 B
  `cf4bba69bc9e325d6f071b07f74ad6dd582a6c8c50e57dee055143b3aa90ad08`;
  `c5-head/c5-representative-plan-base.json` 130,922 B
  `56d6485c6c9982da6225446b1b9c972e671e8364dccd433f45964c742d8bb69b`.
- Before/after hold receipts (1.19–3.09 MB each, full per-frame vectors):
  identities in `hold-receipts.json`. The 50 ms Plan and 33 ms Inventory holds
  survive only as statistics in `hold-analysis-before-after.txt`.
- First-study hold receipts, SHA-256 prefix and bytes:
  `hold-v010/hold-plan-base-try1.json` `48c389cf` 1,207,838;
  `hold-v010/hold-plan-base-c2.json` `7ebec604` 1,270,016;
  `hold-v010/hold-inventory-base-c2.json` `50395a7a` 3,067,257;
  `hold-head/hold-plan-base-c1.json` `2b49a454` 1,211,621;
  `hold-head/hold-plan-base-c2.json` `c713a5ba` 1,189,395;
  `hold-head/hold-inventory-base-c2.json` `64e78d69` 3,085,601.
- Superseded first-study Inventory `c1` children (`add7cc9a`, `b33d54d9`):
  incomplete at the driver's own initial-frame observer, a probe defect fixed
  and rerun as `c2`; no product result.
- Per-frame timelines and screen-position, first-study main-thread and run-log
  files, installs, worktrees and asset backups.
