# Published Sync plans and selection

The matching sections under Row and navigation method in PERFORMANCE.md
report results. Windows 11 Pro 26300, F: source and targets, project venv
(CPython 3.15.2), shared host. Each comparison used fresh processes in
ABBAAB order. These are scoped application-object sums and separately
observed process figures. Do not add differences from independent pairs.

| Input | Base | Overlay from | Workloads |
| --- | --- | --- | --- |
| o35 | 6695deb0 | 23099d38 | first repeat |
| o36 | 23099d38 | 7421bc88 | select |
| o34a | 23099d38 | 7abfbffb | first repeat |
| o34b | 7abfbffb | 1e2eb088 | first repeat |
| o34c | 1e2eb088 | 2ed7ed91 | first repeat |

## Reproduction

Copy drivers together under an empty build/ folder. Use seed.py large
100000 and seed.py small 300. Use run.py freeze LABEL BASE [FILES...]
in the repository with the exact files in the corresponding products
entry overlaid from the listed commit. Products record the Git revision
and SHA-256 after normalizing CRLF to LF. Run from the repository root.
Use a fresh working folder when repeating a collection.

For example, run.py large s34b pre34b o34b ABBAAB first repeat, then
assemble.py o34b pre34b o34b first repeat and validate.py o34b.json
from the driver folder (or pass the path). For O35 the launcher used
s35 with A and s35rest with BBAAB. For controls, use hash seed 7 with
projection.py and selection.py on the corresponding pair, and mixed.py
on all three planner pairs. Each takes one frozen label. Use fields.py
LABEL MODE TAG on small inputs, then coverage.py with the tags in the
field inventories (here and in EV-0082). Empty or absent fields and
exclusions are identified in PERFORMANCE.md.

## Review

All five independent diff reviews passed. The published scan contract
deliberately drops raw file records and retains non-operation recall,
directories and warnings. Selection reuses a node only on an exact match
of all three selection facts. The three planner comparisons kept target
observation, independent destination validation and cleanup graph ordering.
The earlier singleton dependency control produced equal separate tuples
for a file and a directory under the same parent. The retained identity
assertion passed with sharing. The temporary lookup lasts for one plan.
The mixed digest and direct scale results are reported in PERFORMANCE.md.
