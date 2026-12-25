# C7 snapshot timing renewal, 2026-12-25

The [reference collection](../../docs/PERFORMANCE.md#br-g-42-renewal-for-paused-execution--2026-12-25)
ran on clean `bf19ac80c67adab9516485819cf8e6095937468b`. The collector,
validator, driver and installed wheel used that revision. The user was
asked to keep the desktop quiet on AC. Both five-child cases passed.

[validation.json](validation.json) is the unchanged result of
`python -m tools.performance.release_timing validate build/c7-snapshot-bf19ac80`.
It includes all ten report hashes, OS, runtime and WebView2 versions.
