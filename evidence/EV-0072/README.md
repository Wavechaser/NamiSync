# Opening a saved Sync with 90,000 completed copies

Compared d438066bcf5f4cfa41eac2a0dd1aab8997a16ffb with
e0dbc6b7472bf22341b0d8874cace8596de32576 on 2026-12-26. See
open_recipe.txt for the fixture, environment, timed boundaries and replay
commands. The report keeps all three fresh-process samples per mode and
one concurrent observation per build. Only the final candidate is used.

## Coordination

In the concurrent run, list_tasks and Pause all took 13.015 s each on
the baseline. They took 38,200 and 72,400 ns on the candidate. Both
finished within 12 ms of entry to an 8.889 s open. These times exclude
thread wakeup and have no acceptance threshold.

The behavioral check is independent of machine speed. In
tests/interfaces/web/test_recovery.py, test_open_stream_does_not_own_the_desktop
blocks after the first frame. Another task scans, starts integrity work
and saves a pause. Exit preparation accounts for both before the stream
is released. Single and bulk Resume cannot undo Stay. Stop and Close
settle a started pause with one read. test_withdraw_held_during_bulk_open
removes an unstarted hold before the first read. test_late_review_is_never_installed
interrupts private projection through observer failure or bridge shutdown.
Database and task recovery tests cover malformed ordinals, checksum
continuity, sibling commits and stale completion against a replacement.

## Cost

Median full open fell from 13.618 to 8.924 s, Resume reconstruction
from 11.839 to 7.197 s. Neither full-open diagnostic target was met.
Peak working sets in MiB ranged from 616.0–616.9 to 415.8–416.1 for
full open and from 617.2–618.3 to 342.4–343.5 for Resume.

Additional open_command.py single observations through actual Resume
acceptance were 10,132,761,800 ns and 647,741,440 peak bytes on the
baseline, 7,201,114,100 ns and 359,903,232 peak bytes on the candidate.
Both accepted and re-paused before worker custody. These separate
observations cannot isolate release overhead.

Exact materialized checkpoint and ordered result comparisons passed
for both candidate paths. History retained 90,000 items, zero rejected
and zero duplicates. The simulated fixture and direct registry calls
exclude live file transfer and WebView2 rendering.
