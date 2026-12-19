# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## B21 staged migration close — 2026-12-19, on `milestone2`

**Next** — M2-B3a (Data page and locations). Its row in
[Segment B](M2_PLAN.md#segment-b--see-and-act-on-what-happened) holds the
user's decisions: population-based authorization rather than a count, atomic
forget in one ledger transaction, purge possibly batched after measurement,
advisory History records folded into the existing destructive confirmation,
and forget's locks and digest. B21 delivered what it depends on: ledger v6
with both correspondence indexes (forget of a 150,000-row location takes
about 1 s, EV-0065) and the staged step engine for any schema change B3a
needs. `check` now lists leftover temporaries and update backups; B3a's Data
page is their desktop surface. Expand B3a into outcomes from its row, then
build.

**Done** — [B21](M2_PLAN.md#segment-b--see-and-act-on-what-happened)
complete: O0 `97f6bc57`, O1 `53e45ede`, O2 `94a55751`, O3 `738efc96`, O2b
`8e829a16` and `612ea630`, O2c `c47de57c`, O4 `d67a8996`, checkpoint fixes
`aa40affc` and `e75a4d13`. Each outcome had an independent review; a fresh
black-box checkpoint review (about 70 cells, seven real kills) found no loss,
corruption or false success, and its two regressions and two user-chosen
fixes are in. The row records the user's dispositions of the rest.

**Verified** — Ordinary suite at `e75a4d13`: 9,411 passed, 6 skipped (the
sixth skip is the file-symlink leftover case). 13 import contracts kept;
`evidence check` 65 records, no problems. Headed private-desktop route (10)
passed after the relaunch and notice fixes. Real launch timings at 425 MiB
and 1.42 GiB are in PERFORMANCE.

**In flight** — None. Nothing is pushed.

**Not verified** — Cold-cache and spinning-disk timings; a real kill leaving
a `.create-` temporary; second-launch foregrounding on the input desktop (the
review used a private desktop); file symlinks among leftover names (this
account cannot create them; junctions are covered). Recorded, not fixed: one
permanent backup per killed or failed upgrade start (B3c); `recent`'s
direction during an upgrade (Unowned); 0.1.0's reset advice for an upgraded
pair (M2-R1).
