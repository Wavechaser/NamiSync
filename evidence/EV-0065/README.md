# M2-B21 O4: forget at the row ceiling, and the pre-v6 reader, 2026-12-19

Diagnostics, not acceptance. The scale claim closes structurally in
`tests/database/test_migration.py::test_forgetting_a_location_at_the_row_ceiling_on_a_stepped_ledger_is_linear`;
the older reader's answer is pinned in
`tests/interfaces/test_cli_migration.py::test_a_ledger_v5_reader_calls_a_stepped_v6_ledger_newer_and_changes_nothing`.
See [the method](../../docs/PERFORMANCE.md#forget-at-the-row-ceiling--2026-12-19).

Profile: Windows 11 Pro 10.0.26300, i7-13700K, 63.7 GiB RAM, WD_BLACK
SN850X NVMe (NTFS), AC power, CPython 3.15.2, SQLite 3.53.4, product
source unchanged at `dba61e65` (only the O4 test edits uncommitted). The
machine was not reserved: another agent's GUI launch measurements may have
run at the same time. Warm cache.

`diag.py` is the one-off producer and `diag-result.json` its whole output.
It copies the saved v5 pair, steps the ledger to v6 with `migrate_database`,
adds a mapping between two new locations with 150,000 inventory rows each
(full identity, 32-byte digest, attestation) and 150,000 correspondence
pairs, checkpoints (157.3 MiB), then for each side makes three fresh copies
and deletes the location through `connect_ledger_writer` (foreign keys on,
WAL) in one transaction. Medians: source 0.98 s (0.97–0.98; DELETE 0.75 s),
WAL 89.1 MiB; target 0.91 s (0.90–0.91; DELETE 0.69 s), WAL 84.0 MiB. VM
steps, counted in a separate pass at a grain of 1,000: 16.2 million (source)
and 15.3 million (target), 108 and 102 a row.

`xcheck.py` and `xcheck-output.txt` are the cross-check of the pinned older
reader: the product source at `eb422342` (ledger v5, before M2-B21),
extracted with `git archive`, run in its own process with its own
`LOCALAPPDATA` against the saved v5 pair stepped to v6 by `dba61e65`.
`check` printed `ledger: newer` and `history: ok` (exit 4); pair admission
refused `ledger-newer`; `inventory` printed `Database pair refused:
ledger-newer.` (exit 3); every database file kept its bytes.
