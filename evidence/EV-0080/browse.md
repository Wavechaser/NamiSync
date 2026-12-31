# Browse and Locations comparison record

Segment O measured on Windows 11 Pro 26300, x64 CPython 3.15.2, project
venv, shared reference machine and F: fixtures. The method and decisions
are in PERFORMANCE.md under Row and navigation method and the individual
results. Each subdirectory retains its producer, samples and checker.

| Outcome | Isolated base | Product commit | Review disposition |
| --- | --- | --- | --- |
| O38 | 0aca9a97 | 360eeaec | Child tuples and complete charts matched enumeration. Live reads still detect replacement. |
| O39 | 360eeaec | a1ec73c8 | Walk-local serial and names preserve the full identity and focused read checks. |
| O40 | 0aca9a97 | a8718eba | Exact side and stat equality required. Separate recorded identities and adoption checks remain. |
| O41 | 6695deb0 | 809fc01d | Unchanged decorations skipped. Shared settlement, keyboard focus and shell replacement checks remain. |
| O42 | a8718eba | a977d24f | Canonical order and rebuilt permutations matched. Superseded input identity rejection recorded separately in o42/summary.md. |

Each product passed independent diff review. Fresh integrated review used
real command handlers and private installed WebView2. All five Browse and
Data journeys passed. Separate exercises included 13 comparison identities,
mixed spelling, filtering, changed Storage content, retry and stale navigation,
location counts of 11 and 8 against CLI and target reviews. A simulated DOM
with captured replies checked keyboard focus, pending counts and Refresh.
No real user gestures or independent rerun of the large timings.

## Locations reproduction

Copy the three o41 drivers to an empty build/o41 in the repository. Use
Git archives of namisync at 6695deb0 for A and B. In B replace only
namisync/interfaces/web/assets/data.js with the LF Git blob
307d6e83ff0819f812573ac5b185df447504d866. From the repository root run
the project interpreter on build/o41/seed.py, then build/o41/measure.py
with arguments comparison ABBAAB, then build/o41/validate.py with
build/o41/comparison/raw.json. Each host uses a fresh private desktop.
The fact that a retained location id does not establish its shell identity
was checked separately by removing that comparison. The stale shell
assertion failed on the prior target and passed with the comparison.
