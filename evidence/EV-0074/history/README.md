# O2 History reads

Check with `python -B -O evidence/EV-0074/history/validate.py`.
[Results](results.txt) use the [Segment O method](../../../docs/PERFORMANCE.md#segment-o-comparisons).
For a new comparison, copy `measure.py` to a fresh scratch folder. Extract
`git archive 760375a7 namisync tools/performance` into A and B beside it.
Replace only B's `namisync/db/history.py` with the O2 version. Source
digests normalize CRLF to LF. Run `python -B measure.py` once to seed one
database and launch six fresh interpreters. Equality covers the 13-run
page, all details and the complete walk at four runs per page.

The separate release case used the project venv and
`python -m tools performance history release --json build/segment-o/history-release.json`
with process-local TEMP and TMP under that same F: working directory.
The dirty checkout at `760375a7` included O1 and concurrent dispatcher
and scheduling work, outside this driver's History recording and read
paths. Only the O2 query changed in those paths. No producer, write
path, policy, schema or validator limit changed. The report includes
all transaction and page samples. This record covers one invocation of
the existing release case on the reference machine.
