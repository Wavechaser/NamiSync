# Post-C desktop exit gate

On 2026-12-26, collected and independently validated calibration and
holdout at e0dbc6b7472bf22341b0d8874cace8596de32576 using the unchanged
tools.performance.pause_gate v2 procedure in docs/PERFORMANCE.md.
The two raw files bind source objects, probe, validator, runtime, machine
and per-child observations. Each matching validation file records the
raw hash and statistics.

One desktop Sync, linked Verify, 75,000 simulated completed 4 KiB copies
and one remaining. The timer covers cooperative exit preparation through
durable acknowledgement. Calibration took 1.0731835 s. Seeds 101–105
took 1.1192561, 1.1177569, 1.1612568, 1.1433010 and 1.1054279 s.
No exclusions or retries. Median 1.1192561 s. The maximum passed the
strict two-second gate by 838,743,200 ns. None met the optional second.

All five reopened with exact checkpoint and ordered results and 75,000
History items without rejection or duplication. This single-load
measurement excludes WebView2 and actual Windows sign-out. It gives
no bound for simultaneous pauses or uncooperative filesystem waits.
