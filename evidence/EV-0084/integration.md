# Segment O latency follow-ups, 2027-01-01

The scope accepted at 7e6a76dc was implemented directly on milestone2
from 54aa4f06. O43 shipped in fbc87db7 and O44 in f11072d6. No task
branches, extra worktrees or merges. The two product reviews and
comparison procedures are in README.md in this record.

## Reconciliation

The five focused modules covered task recovery, execution resume, plan
review limits, Inventory projection and Inventory review. The original
186 tests passed. The expanded saved-operation test and the four new
wire cases also passed against the original owner implementations.
All 190 passed together on the final product. No tests were retired.

Use the Windows x64 project CPython 3.15.2 venv at f11072d6 with
the normal C: temporary location. The serial command was
python -m pytest -q -rfEs --no-fold-skipped. 12,615 passed, six
skipped and 81 deselected. The six skips match EV-0083. The exFAT
admin share was unreachable. Windows link privileges were unavailable
for the final root reparse, database leftover, report replacement,
cleanup alias and corpus replacement cases.

All 13 lint-imports contracts held. The separate installed command
python -m tools.desktop.headed_background ran on a private desktop.
All 35 selected WebView2 cases passed, with 12,667 deselected.
EV-0082's O33 cold projection observations revalidated against the
unchanged source list, with maxima of 1.295 and 1.736 seconds.
Neither follow-up changes the cold projection dependencies. The
archived inputs and validators reproduced both new comparison
reports byte for byte.

## Independent integrated exercise

A fresh reviewer used NamiSyncService and TaskRegistry on isolated
Windows roots. Across two fresh processes, the paused execution and
verification preserved the selection, target file identities, mtimes,
bytes and exact two-item and nine-item History prefixes. Explicit
Resume finished one run with six successful operations, two user
exclusions and five verified files totaling 216 bytes.

An independent uninterrupted run matched the file results in order.
One directory settled sixth there and second on the restarted run.
Four database-local row IDs differed between the independent ledgers.
Each Verify row resolved to its correct Inventory path. The matched
same-seed comparisons separately checked identical ordered payloads.

Inventory covered seven files and a directory totaling 233 bytes.
The reviewer compared all 14 fields, folder and leaf totals and full
versus paged reads. A caller edit did not affect a later reply.
A stale revision returned a conflict without rows. Inventory after
Sync confirmed five verified files. Focused tests separately covered
malformed frames, overflow and partial sizes.
