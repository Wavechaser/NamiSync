# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## B6 History close — 2026-12-19, on `milestone2`

**Next** — M2-B21 (staged migration and ledger indexes), then M2-B3a. B21's
row in [Segment B](M2_PLAN.md#segment-b--see-and-act-on-what-happened) holds
the user's decisions: a real ledger step v5→v6 adding the two correspondence
indexes, ledger v5 and History v9 frozen by pinned digests, steps that only
transform while callers own backups and publication, one backup of each
database that migrates, and restore migrating an older maintenance backup
inside its private image. Expand B21 into outcomes from that record and the
design consult's measurements there, then build. B3a's decisions (population
authorization, atomic forget, advisory History records folded into the
existing confirmation) are recorded in its row and wait on B21.

**Done** — [B6 History page](M2_PLAN.md#segment-b--see-and-act-on-what-happened)
complete: O1 `e0c11fce`, O2 `c3f3d7f7`, O2b `794a0254`, O3 `342d117a`, and
fixes `3f8b24c2`, `9c4c0dfd`, `88e0a6be`, `558a843e`. Each outcome had an
independent review; a fresh black-box checkpoint review found one B6
regression (a locked History called "needs repair"), fixed. The B6 row
records the Segment S reuse answer and simplification candidates.

**Verified** — The ordinary suite at `558a843e`: 9,282 passed, 5 skipped,
1 failed. The failure was the place-identity drift guard flagging two B6
comparisons that name no path (an integer id's membership, a canonical-form
check); both were allowlisted with reasons and the count raised 21→23, after
which the guard passed. 13 import contracts kept. The installed History
journey and the private-desktop headed route (13) passed. Real Edge layout
measured at the minimum window.

**In flight** — None. Nothing is pushed.

**Not verified** — Outcome reviews ran the interfaces tests only, which is
how the drift guard failure lasted from O1 to the close. Open in Setup's
uncertain and fixed-unknown create outcomes in the real app; forced
colors, zoom and dark theme on History; History and ledger on different
volumes. Three pre-existing findings are in Unowned (raw OS error in Setup,
a lock worded as an access problem, History's stale capacity refusal); ledger
id reuse after restore is in B3b.
