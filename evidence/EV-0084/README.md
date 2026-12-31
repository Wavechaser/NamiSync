# Saved Sync and Inventory latency comparisons

Use the Windows x64 project venv shown in the samples. The working
directory is the repository root. Put drivers in a fresh folder under
build/ and invoke them by path. Use EV-0081's run.py, measure.py,
fields.py and coverage.py and EV-0083's reopen.py, reopen_fields.py
and resume_diff.py unchanged. Other named drivers are in this record.
Use normal assertions with -B for collection and -O for the separate
validators. For validation of the archived samples place fixture.json
and samples.jsonl in pause43/ beside the drivers.

Use run.py freeze pre37 54aa4f06. For the two candidates run the same
command with a different label and one path after the revision. For o37
use namisync/workflows/queued.py from O43. For o44 use
namisync/interfaces/web/inventory_review.py from O44. The revision
stays 54aa4f06. The two inherited labels pre37 and o37 identify this
new pair only. Each record names the base and the overlay hash with LF
endings. The Windows host is shared. We ran these comparisons separately from our test
suites and from each other. Each group uses ABBAAB with seed 7 for string hashing.

## Saved Sync

Set PYTHONHASHSEED to 7. Run reopen.py pause43 save pre37 100000,
then reopen.py pause43 run pre37 o37. Use reopen_check.py pause43.
The O37 population and timing boundaries apply. The census counts the
committed plan, checkpoint and ordered items together. The registry
total, private bytes and peak process commit are separate observations.
The census excludes temporary lookup tables already released. Compare
the plan fingerprint and ordered re-encoding with the original, the
same run and History counts and the exact plan and union sizes.
For the field population repeat EV-0083's 301-operation procedure.

For the real differential run resume_diff.py under -I -B in order
with seed final, pre37 final and o37 final. Combine stdout in small.log
and run small_report.py. Each phase uses the same physical input, saved
database copies and previously published file identities on both sides.
The driver compares ordered frames, full saved state, items, final results,
History and file contents. Only new History times are normalized. One
completion per side provides behavior evidence only.

## Inventory

Run windows.py run then windows_check.py. Use the base and
information-heavy fixtures from tools.performance.inventory. No disk
scan. Each observation is elapsed milliseconds per read across 200
reads of the first 256 rows after one warm-up. The additional notices
are at the end of the larger tree. Measure process memory after timing
and before the retained census or separate correctness checks.
The retained union covers the review, summary and warm window. A single
ordered JSON digest covers the summary and every successive page of up
to 256 rows, including the notices. Each launch also runs the fixture's
projection and membership checks.

For the field population use inventory_fields.py with each of pre37 and
o44, each fixture name and 0. Run coverage.py pre37-base o44-base
pre37-information-heavy o44-information-heavy. Both censuses use
EV-0081's population and exclusion conventions.

## Checks

Independent reviewers checked the two frozen source pairs and
measurements against the registered method and the matching product
diffs. O43 relies on exact field types from the constructors before
sharing, including both stats before an equality test. Discovery of
an equal source stat avoids hashing the intended stat. The tests cover
a Boolean link count equal to one, unequal stats, ordered dependencies,
a truncated block and distinct post-copy evidence. O44's ordered
dictionary was compared with the original dataclass conversion, including
counts, wide and absent sizes, independent flags and reply mutation.

Run check_controls.py saved and check_controls.py wire in the scratch
directory to challenge copies of the observations. The saved checker
rejected a substituted payload digest, altered plan or union bytes and
a slower candidate. The Inventory checker rejected an altered wire
digest, altered retained bytes and a slower candidate. Both accepted
a changed process ID. The original observations remained unchanged.
