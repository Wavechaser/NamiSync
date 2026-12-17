# S15 timing renewal, 2026-12-17

`validation.json` is the original output of
`tools.performance.release_timing validate` on the full ten-child
collection from clean revision `ba9815d8814980d3f83c57fe9f7e1116dc6037ae`.
The collector, checker, bridge-event driver and installed wheel used that
revision. The file identifies all ten reports by SHA-256 in child order.
See [the method](../../docs/PERFORMANCE.md#s15-transport-diagnostics).

All ten reported Windows-11-10.0.26300-SP0 and CPython 3.15.2 x64.
The five installed children reported WebView2 159.0.4402.55, SQLite
3.53.4, pywebview 6.2.1, pythonnet 3.2.1 and Bottle 0.13.5. They met
the declared Windows 11 Pro x64, i7-13700K, memory, NVMe and AC checks.
The user confirmed quiet conditions. Each installed child covered
four tasks for 60 seconds. All 20 sessions completed without gaps.
Record end to display ranged from 8 to 39 ms. Both timing cases passed.
No child was retried. The custody drift guard is separate.
