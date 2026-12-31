# Segment O integration, 2027-01-01

The accepted register at 6695deb0 covers O31 through O42 on milestone2.
The fourteen product commits named by M2_PLAN integrated directly into
the working branch. No task branches, merges or worktrees. O37 followed
the final planner change 2ed7ed91 and desktop change 77350449. The two
intervening Pages commits 6b621c73 and b027e767 are separate work.

## Source and checks

The serial run used the product and tests committed as 07192ee6.
The project Windows x64 CPython 3.15.2 venv used the normal C: temporary
location. The command was python -m pytest -q -rfEs --no-fold-skipped.
12,611 passed, six skipped and 81 deselected. The other suite ran
python -m tools.desktop.headed_background at 07192ee6. All 35 selected
WebView2 tests passed on a private desktop. lint-imports kept all
13 contracts. The earlier twelve-worker runs recovered all twelve
short-name cases in their C: reruns.

The remaining skips were the exFAT admin share spelling (unreachable)
and five Windows link-creation cases (privilege unavailable). These
cover final root reparse, leftover file link, report replacement alias,
cleanup directory alias and reparse replacement before corpus mutation.
The M2 rows added thirteen named Python test functions along with
parameter cases and extensions to existing Python and JavaScript tests.
No named test was removed. The old identity expectation for whole scans
changed with the published PlanScan contract.

## Independent integration review

Fresh reviewers used the CLI, service and task registry on isolated
Windows roots and databases. EV-0080 records Browse and Locations.
In the Sync and Inventory restart exercise, ten mixed-name source files
included two distinct Unicode spellings. Seven selected copies and one
directory yielded seven automatic verifications, seven baselines and
no duplicate History items. The reviewed identities, exclusions and
History prefixes survived two restarts. A same-size change with the
same mtime caused a later Verify copied to identify one mismatch while
retaining the original verification result. A stale selection conflicted.
Stale source evidence stopped execution before target changes.

Terminating a resumed worker after two copies left an interrupted task.
Two cold opens preserved the database facts. Retry planned two no-ops
and one copy. The earlier files retained their identities and bytes.
A reopened move-and-update retained all twelve operations and exact
paths in detail. The scan-derived prior location and peer were absent,
as at the pre-change CommittedPlan branch. A sandbox run reported a
Windows access error on one Unicode update with the original intact.
The independent run outside the sandbox succeeded. Cause unknown.
