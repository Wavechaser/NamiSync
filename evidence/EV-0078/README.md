# Saved Sync after S38

O4 diagnostic, 2026-12-28. The [study](../../docs/PERFORMANCE.md#saved-sync-after-s38--2026-12-28)
compares A (`ad64e556`, immediately before S38) with B (`56b860d6`,
delivered tree). The only later product delta after S38 was removal of
an unused observer helper. No product edits during measurement.

## Reproduction

Use Windows 11 x64 build 26300, i7-13700K, local F: NVMe, project
CPython 3.15.2 and SQLite 3.53.4. Run from B with normal Windows
access. No concurrent suite or load isolation. Use a fresh `build/o4`
and copy this record's Python files there with the original
[open_measure.py](../EV-0072/open_measure.py),
[open_command.py](../EV-0072/open_command.py) and
[open_parity.py](../EV-0072/open_parity.py) unchanged. In PowerShell
with the project venv active run the following in order. Keep assertions
enabled in the producers.

```powershell
git archive --format=zip --output=build/o4/before.zip ad64e556 namisync tools
Expand-Archive -LiteralPath build/o4/before.zip -DestinationPath build/o4/before
python -B build/o4/fixture.py
python -B build/o4/run.py
python -B build/o4/diagnostics.py
python -B build/o4/groups.py
python -B build/o4/equality.py > build/o4/equality.json
python -B build/o4/assemble.py > build/o4/samples.json
python -B -O build/o4/verify.py
```

Recheck the [retained samples](samples.json) directly with
`python -B -O evidence/EV-0078/verify.py`. See the [output](verification.txt).
The manifest pins the producers, compactor and verifier. PIDs in the
main comparison identify the spawned Windows venv launchers.

## What the checks cover

- A creates the shared linked-Verify pause from 90,001 synthetic 4 KiB
  copies, seed 7. Full and Resume materializations match the original
  request and ordered items on A. B independently repeats that comparison
  on a fresh fixture with its own task and run IDs.
- Twelve ordinary timings and two controls runs reopen A's one saved
  task. Each checks paused state, fingerprint, identity, settlement,
  evidence and item counts, opening mark and incomplete History with no
  duplicates or rejected events. Peak is lifetime working set on return,
  before those postchecks. The command probes block worker custody,
  accept Resume and save a pause again. They run after the main samples.
- On that same task, the separate equality check compares both paths on
  both revisions directly, including every item and the History summary.
  It also checks that only full open installs a review. A trusted local
  child passes objects directly to its parent. No saved pickle is used.
- Separate B processes time nested calls in full and Resume. Offsets are
  relative to entry to `load_input`. The immutable prefix captured at
  cache insertion matched byte for byte. In six further fresh B processes,
  grouping A means individual records and grouping B means arrays up to
  64. Only the JSON loop is timed. Per-row equality, dependency absence
  and frame limits are checked outside timing. Array construction is
  excluded. No grouped plan is persisted or passed off as a new version.
- The three restart modules passed 137 tests. An independent small
  fixture also confirmed both controls returned with the first frame
  deliberately blocked. No live data transfer, WebView2, shutdown or
  release acceptance is inferred.
