# EV-0047: M2-A10 stale lifecycle window after Gap recovery (2026-11-29)

Measurement record for [M2_PLAN](../../docs/M2_PLAN.md)'s M2-A10 row and the
limit recorded in [BRIDGE](../../docs/BRIDGE.md). The user accepted the defect
below as a limit if a stale state stays on screen for "tens of ms or less"
before the next update corrects it (user decision, 2026-11-29). Origin:
`build/a10_replay_window/` at `609056c3` (`milestone2`; no file under
`namisync/` changed through `1a782d8b`, the HEAD at the end of the runs).
Profile: the PERFORMANCE reference machine, Windows 11 Pro 26200, i7-13700K,
CPython 3.15.2 from the development `.venv`, pywebview 6.2.1, WebView2
158.0.4370.45, a private non-input desktop, 120 Hz frames, DPR 1.75. Power
and background load were not checked.

## Defect

After a Gap the page drains with `replay_from = first_missed_seq`. Recovery
adopts the session record's lifecycle, then reduces the replayed tail, which
also holds state events emitted before the record was read. A recovery drain
taken before the whole tail is queued can return a lifecycle older than the
record; the next drain, which returns at once because a `StateChanged` is not
a collectable result, corrects it.

## Method

Two inventory tasks on one volume: A runs behind a gate and B is queued. The
harness flips B between paused and pending with the real `pause_all` and
`resume_all` while B's observer is held by a test-only patch, so the real
event stream overflows and emits a Gap and the real page recovers. Timing is
page-side `performance.now()` around `pywebview.api.dispatch`, with a frame
loop and a MutationObserver on the rail cards; "applied" is the end of the
page's processing of a response. No product file was changed; every patch
lives in the child process (`a10_child.py`). Modes:

- **Forced:** the observer is released the moment the recovery drain returns,
  so the tail is queued just after the snapshot.
- **Natural:** no forcing.
- **Loaded:** one or two pure-Python spinning threads contend for the GIL.

## Results

Percentiles are nearest-rank.

| Run | Mode | Cycles | Stale recovery snapshots | Stale window, applied to applied (p50 / p95 / max) | Drains to correct | Frames inside the window |
| --- | --- | --- | --- | --- | --- | --- |
| run2 | Forced, unloaded | 60 | 60 | 11.2 / 12.5 / 13.0 ms | 1 in 60 of 60 | ≥ 1 in 58 of 60 |
| run2 | Natural, unloaded | 150 | 0 | — | — | — |
| run4 | Natural, two spinning threads | 150 | 0 | — | — | — |
| run5 | Forced, one spinning thread | 40 | 40 | 223 / 259 / 271 ms | 1 in 40 of 40 | 18 to 32 |

- In run2 the rest of the tail was queued 0.44 ms (p50) after the recovery
  drain returned, and the follow-up drain took 4.6 ms (p50) for 61 updates.
  Bridge round trips that did not long-poll took 8.6 / 12.3 / 19.1 ms.
- In run5 almost all of the window is bridge latency under GIL starvation:
  217 ms (p50) from the recovery drain's exit to the follow-up's entry.
- In the natural runs the observer queued the whole tail before recovery
  took its snapshot in every cycle, so a stale snapshot needs the observer
  to be preempted or otherwise slowed. That is inferred; it was never seen.

## Paths that can hold the state longer

Read from source, not measured: another Gap after the stale snapshot starts
another recovery; a follow-up drain can itself return a prefix; a follow-up
error retries recovery up to six times over about 3.9 s, after which updates
stop with an error and a Retry; and other errors stop updates at once. The
first two each add one more round trip; the error paths leave every field
stale, not only the lifecycle, and show the error.

## Not measured

Execution and Verify tasks, whose pages apply snapshots on another path;
GIL contention from real scans, plans or executions; a 60 Hz display; and
how often a stale snapshot occurs in the field.

## Rerun

Copy the scripts to `build/a10_replay_window/` and run
`launch_private.py --data-dir <run>\data --source <run>\source --out <run>\out --natural 150 --loaded 0 --forced 60`
with the project venv (run4: `--loaded 150 --busy-threads 2`; run5:
`--forced-loaded 40 --busy-threads 1`), then `analyze.py <run>\out` and
`dom_check.py <run>\out`. The summaries here are `analyze.py` output.
