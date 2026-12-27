# O5 locked History diagnostics

The [study](../../docs/PERFORMANCE.md#locked-history-at-session-end--2026-12-28)
used the project venv at `71580276`, local F: and no renderer. One warm
process ran the no-lock, 0.8 s, 1.6 s and sustained pairs, plus ordinary
Pause and window-close preparation at 1.6 s and sustained. A second
process ran the 3.5 s pair. In each case the harness kept the service
alive past host return, closed it, reopened and resumed. Only the
confirmed-end reserve trials shortened the wait in the probe process.
The eight-second release timer for sustained cases was canceled after
the writer failed. The first 3.5 s attempt had a plan publication race
before execution admission. The retained pair waited for the terminal
plan snapshot before releasing that session.

The benchmark ran the real scanner and executor, pausing through the
checkpoint callback after nine results. All 14 cases matched the
materialized checkpoint and item tuple before and after reopening,
retained the saved audit gap state, executed ten distinct copy IDs
in plan order across both attempts and matched target bytes. No
duplicates or rejections appeared in final History. The trial counts,
observed waits and limitations are recorded in the study. No timing
criterion depends on this comparison.
