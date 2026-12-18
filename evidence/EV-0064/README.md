# Wire v7 timing renewal, 2026-12-18

`validation.json` is the unchanged verdict from
`tools.performance.release_timing validate build/s18-wire7-887b1a4b`.
The clean revision for the collector, validator, driver and archived
wheel was `887b1a4b297ee3f1f0fd7ec1d0e178067c7d985f`. Both cases passed.
The verdict records all ten report hashes. No child was retried.

The [reference profile](../../docs/PERFORMANCE.md#reference-profile-and-collection)
and approved Windows 11 build 26300 applied. Collection ran separately
from other project work on AC power. The user was asked to keep the
machine quiet. All ten children reported CPython 3.15.2 x64. All five
installed children reported WebView2 159.0.4402.55, SQLite 3.53.4,
pywebview 6.2.1, pythonnet 3.2.1, Bottle 0.13.5 and initialized .NET
Framework (CLR version reported as undefined). Each ran four tasks
for 60 seconds. All 20 sessions completed without gaps. Record end to
display took 4–15 ms.
