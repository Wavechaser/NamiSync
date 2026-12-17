# Failed first collection

The first collection ran on clean revision
`11c67a8629cdaf29bbac6345b89769e282db329e` earlier on 2026-12-18.
The checker reported `passed=False`: installed children 2 and 3 exited 2.

- **Failed predicate:** `measurement_valid`, through incomplete memory
  evidence. The sampler reported `process metadata unavailable` for one
  process at 62.47 s and 62.51 s, then stopped sampling.
- **Latency:** every installed child met its limits. Worst child p95 and
  maximum over all five were 46 and 137 ms for reliable and terminal
  publications, and 47 and 80 ms for progress. No gaps.
- **History:** passed. Summary peaked at 2.393 s, and item pages at
  41.0/70.1 ms p95/maximum. The next collection measured 1.671 s and
  18.0/19.7 ms with no History change between them. Cause unknown.
- **Cause:** a sampler race with an exiting process, BUG-0433. The process
  is likely WebView2's unzip helper, which good children recorded at about
  the same time.
- **Disposition:** fixed in `d221bc78`. The whole collection was repeated.
  No sample from this one entered acceptance.

`validation.json` SHA-256 was
`db536cb426b067350ba16a922ab168b7f208328c71679098057d29e74e689c62`.
