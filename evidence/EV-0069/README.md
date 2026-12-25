# C9 History timing renewal, 2026-12-25

The [reference collection](../../docs/PERFORMANCE.md#br-g-42-renewal-for-history-v12--2026-12-25)
ran on clean `a6faccb2e5b622f49d402c48cd1a16b53de5f441`. The collector,
validator, driver and installed wheel used that revision. The user was
asked to keep the desktop quiet on AC. Both five-child cases passed.

[validation.json](validation.json) is the unchanged result of
`python -m tools.performance.release_timing validate build/c9-history-a6faccb2`.
It includes all ten report hashes, OS, runtime and WebView2 versions.
