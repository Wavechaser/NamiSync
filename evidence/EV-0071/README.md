# Segment C pause gate renewal, 2026-12-26

The budget, fixture, runtime and checker are frozen at
5b23bd6f1fc1b389a969f176e0c4f346a4e76881. Follow docs/PERFORMANCE.md
and the pause_gate commands in docs/TOOLS.md at that revision.
Run collect and validate with --calibration for c2-calibration.json
(seed 1), then without that option for c2-holdout.json (101 through
105). Validate with the full revision above. The matching -validation
files contain hashes and results. The raw receipts include Git object
IDs, binaries, profile and per-child interval and recovery facts.

Windows 11 Pro build 26300, i7-13700K, local F: NVMe on AC power,
CPython 3.15.2, SQLite 3.53.4. No WebView2. Each child admitted one
Sync with 75,001 4 KiB copies and linked Verify. Simulated scan expansion,
observation, preflight and 75,000 settlements supply the pause state.
The fixture emits real result events but skips corresponding file copies
and individual ledger writes. At the final copy's cooperative checkpoint,
measure desktop exit preparation including executor cleanup, recorder
flush, History, recovery commit and acknowledgement. A new service
checks the full checkpoint and ordered results after disposal.

Calibration took 1.0946422 s. The five holdout times in seed order were
1.0928805, 1.1451135, 1.1328142, 1.1180898 and 1.0995871 s.
Median 1.1180898 s. The maximum (also nearest-rank p95) was 854,886,500 ns
under the strict two-second limit. No exclusions, rounding for acceptance
or retries. All five recovered the same run with 75,000 results, no
duplicates and no rejected History events. No sample met the optional
one-second target. Five samples at one cooperative checkpoint cannot
bound arbitrary I/O waits, simultaneous jobs or a real Windows sign-out.

The comparable EV-0070 median was 1.7127286 s. Both collections used the
same workload, runtime, probe and checker. Independent review covered
the immutable checkpoint, batch and positional format, legacy loading,
malformed nested records, drive choices and exit behavior. The decoder
now requires exact array widths. A pending Add cannot publish after the
exit count. The subsequent f02abc85 correction only classified the
desktop exception in the CLI error table and updated its test and bug
record. The desktop harness does not load that adapter. The measured
dependencies are unchanged.
