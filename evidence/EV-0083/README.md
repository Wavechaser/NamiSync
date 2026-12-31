# Desktop result and recovery comparisons

Use the project venv (CPython 3.15.2 on Windows 11 Pro 26300, F:,
shared machine). Copy these drivers and EV-0081's run.py, seed.py,
measure.py, assemble.py, fields.py and coverage.py into one fresh
directory under build/. Run from the repository root with paths to
the drivers. Use the frozen product labels and overlay hashes in each
sample. Keep each launch's LOCALAPPDATA and databases isolated.

## Live results

O31 uses 6695deb0 as initial. Overlay drain.py from 77350449 for o31.
Use seed.py large 100000 and seed.py small 300. The launch arguments
are run.py large s31 initial o31 ABBAAB executed checked, then
assemble.py o31 initial o31 executed checked. live_compare.py takes
one fresh tag. Keep its JSON as live-checked.json and use live_check.py
under -O. The latter reads the samples and comparison and verifies
populations and the saving. The small controls require assertions.

Each large execution uses its own empty target. Its fingerprint
includes that input. Compare the projected row digest, action counts
and the retained result counts. The small differential also checks
the result fields by path, revisions, gaps and windows and samples
details. The ordinary workload is Baseline against a fresh Inventory.
The windows measurement for that workload records seconds per 100 reads.
The field inventory in EV-0082 covers both populations.

Independent review confirmed exact membership and conflict checks before
reuse, unshared wire copies, paused result installation and restoration
of the original delivery after a failed handoff. No change to session
release ordering. The large observations were checked after collection.

## Reopening a saved Sync

O37 uses 77350449 as pre37. For o37 overlay only the queued workflow
from the product commit identified by M2_PLAN. Use hash seed 7. Run
reopen.py pause37 save pre37 100000 once, then reopen.py pause37 run
pre37 o37. Use reopen_check.py pause37 under -O. Put fixture.json and
samples.jsonl together under pause37 for revalidation. The synthetic
producer uses the existing pause_probe workload and saves before its
reopen step. All children copy the same closed app files. File hashes
and the pause payload digest identify this collection. Fresh fixture
generation creates new run identities.

The 100,000 operations are 4,096-byte copies with identity assignments
in one existing directory. Linked Verify is enabled, without a Verify
completion yet. There are 99,999 successful settlements, distinct published
file indexes, recorded rows and ordered operation items. There are no
exclusions, cleanup edges or differing case in that input. The separate
301-operation field census uses the same producer with 300 settlements.
Use reopen.py fields37 save pre37 301, then reopen_fields.py with each
product and open or resume. Combine the four labels (pre37-open,
pre37-resume, o37-open, o37-resume) using coverage.py. EV-0081's population
and exclusion conventions apply. The measured unit includes CommittedPlan,
ExecutionCheckpoint and the ordered items once. The full registry figure
is a separate union. The process peak includes construction and temporary
lookups before the Python census.

Time full Open through view installation and Resume through checkpoint
installation before worker dispatch. Compare the original plan fingerprint,
membership counts and the hash of the complete ordered pause payload
including published evidence and result items. Check the same unfinished
History run and counts. The timed paths exclude the post-read comparisons.

For the small differential run resume_diff.py under -I -B with arguments
seed final, pre37 final and o37 final in order, using a fresh tag on a
rerun. Each case uses six real files including mixed-case and Unicode names.
Compare the original and reopened checkpoint, items and encoded frames.
Keep the original published files and compare the independent completions
on the same physical roots. small.json condenses the matched reports,
including new History clock normalization, exact identities of earlier
publications, and single-run times through terminal delivery.

The initial candidate reconstructed already validated records a second
time. This extra work was removed before the final collection. Independent
review checked that only equal fields on fresh records can be shared after
validation. Four controls on the original decoder failed specifically at
the intended identity assertions. All four passed after sharing.
