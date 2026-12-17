# Snapshot batching timing renewal, 2026-12-18

`validation.json` is the original output of
`tools.performance.release_timing validate` on the full ten-child
collection from clean revision `d221bc7851d11d876415f53211f7d0b71c424b26`.
The collector, checker, bridge-event driver and installed wheel used that
revision. The file identifies all ten reports by SHA-256 in child order.
The method, budgets and statistics are unchanged from EV-0062.
See [the method](../../docs/PERFORMANCE.md#s15-transport-diagnostics).

All ten reported Windows-11-10.0.26300-SP0 and CPython 3.15.2 x64. The
five installed children reported WebView2 159.0.4402.55, SQLite 3.53.4,
pywebview 6.2.1, pythonnet 3.2.1 and Bottle 0.13.5. They met the declared
machine and AC checks. The user was asked to keep the machine idle. Each
installed child covered four tasks for 60 seconds. All 20 sessions
completed without gaps. Record end to display ranged from 4 to 26 ms.
Both timing cases passed. No child was retried.

`first-collection.md` records the failed collection before it.
