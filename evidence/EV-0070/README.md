# Segment C desktop pause, 2026-12-26

The frozen method and budget are in docs/PERFORMANCE.md and docs/INTERFACES.md
at c60673a6fd57a60704c4e8061e033392c8b8b2b3. Raw v2 files bind that
revision, object IDs, runtime binaries, reference machine and seed to
each collection. Windows 11 Pro build 26300, local F: NVMe, AC power,
CPython 3.15.2, SQLite 3.53.4. No WebView2. The probe creates real roots
and a seed file, expands the scan, substitutes observation and preflight,
and simulates copy outcomes and publication identities. It does not
copy 75,000 files or insert their individual ledger rows. The timed
executor pause, recorder flush, History, service exit preparation and
SQLite persistence are real. A second service checks equality on reopen.

## Acceptance

Run tools.performance.pause_gate collect then validate as in docs/TOOLS.md,
with --revision c60673a6fd57a60704c4e8061e033392c8b8b2b3 on validation.
Use --calibration on both for c-calibration2.json (seed 1, 1.6946132 s,
method check only). Omit that flag for c-holdout.json (seeds 101–105).
Matching -validation.json files contain the raw file hashes and results.
All five fresh processes passed the recovery checks. Median 1.7127286 s,
range 1.6928983–1.7289832 s. Nearest-rank p95 equals the maximum at
this count. The maximum cleared the strict user limit by 271,016,800 ns.
No holdout exclusions or retries. This small sample cannot bound tail
latency across machines, concurrent jobs, cache misses or filesystem stalls.
It does not exercise the Windows session-ending notification.

Independent review of the codec and runtime prompted a missing-frame
regression test and correction. Review of the fixture led to entering
the real executor before pause and pinning copy size and runtime inputs.
Checker controls included mismatched parent and duplicate process IDs.
The separate rejected-calibration note describes the superseded instrument.

## Diagnostics only

c-before-final.json and c-after.json use the probe at
cc4643b8a380f1dcc68105130cfe6cca778ab36c, arguments 75001 75000 7,
same local project venv and build volume. For the former, prepend a Git
archive zip of namisync at ee17f620edf94c47d115069beacacc8ec3aea5b0 to
sys.path before running the module. For the latter use cc4643b8 product
sources. These single observations have no independent machine capture.
Preparation took 4.1818272 and 1.6522909 s respectively. The recovery
database after reopen measured 176,578,560 and 23,056,384 bytes.
Reopening took about 11 s in both cases, outside the timer.
