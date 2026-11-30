# Sandbox URI fixture failure — separate from acceptance

On 2026-11-30, the first M2-A12 focused seam run on the candidate later
committed as `23a8f48e` returned 77 passes and two failures under sandbox
temporary storage. Both failures were in
`tests/tools/test_live_data_guard.py::test_sqlite_uri_and_path_spellings_resolve_to_the_root`,
parameter IDs `<lambda>3` and `<lambda>4`.

The predicate expected `_refused("sqlite3.connect", (database(fake_root),),
fake_root)` to be true; the observed value was false. These fixtures construct
raw file URIs from a temporary path. The sandbox path contained `#!sandbox`,
so URI parsing treated the suffix as a fragment rather than part of the
filesystem path. For example, `file:C:/synthetic/#!sandbox/Local/NamiSync/history.db?mode=ro`
parsed to path `C:/synthetic/` with the remaining text in the fragment.
The uppercase `FILE:///` fixture has the same defect.

The original test module was read from `6beed806:tests/test_live_data_guard.py`
and loaded into a temporary namespace. Its `_refused` helper was exercised
with those two synthetic spellings, without filesystem mutation. That helper
imports the current `tests/_live_data_guard.py`, whose sole baseline diff is
its documentation locator. Both probes returned false for the same reason,
establishing baseline-equivalent guard behavior. The observed failure therefore
does not demonstrate mutation of a guarded root or a relocation regression.

Disposition: no fixture, guard or product behavior was changed. The same
79-case seam selection passed with an explicit temporary directory under the
task-owned build folder. The broader 780-case path run and complete serial
suite then passed using normal host temporary storage. A build-root basetemp
was deliberately not used for the full suite because the existing corpus
tests require temporary roots outside the repository. All assertions remain.

This is a reproducible environment/fixture limitation for unescaped `#` in
these two synthetic URI spellings. It remains outside M2-A12's reorganization
scope and is not counted as acceptance evidence.
