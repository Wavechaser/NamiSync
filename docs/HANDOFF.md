# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B7 and M2-B8 complete — 2026-12-18, against `ef9f4b6c`

**Next** — B6 History is the next proposal. No implementation is active.
Recheck the [register](M2_PLAN.md#segment-b--see-and-act-on-what-happened)
and the new owners below before accepting further work.

**Done** — [M2-B8](M2_PLAN.md#segment-b--see-and-act-on-what-happened) is
documentation only: the queue contract and its "one commitment, one run"
table in [ARCHITECTURE](ARCHITECTURE.md#m2--durable-sessions-and-queue-ownership),
and holds and waits in [DISPATCHER](DISPATCHER.md#holds-and-waits).
M2-B7 shipped five outcomes; the register row lists their commits.
- Ended-run wording has one owner: `endedRunStatement` and the progress and
  warning text in `namisync/interfaces/web/assets/task_status.js`. A static
  test rejects other readers of a result's recording or audit axes.
- An ended integrity run's results come from the workflows layer's retained
  run, forwarded in the Inventory window's `integrity` context (`result`,
  `ended_at`; [BRIDGE](BRIDGE.md)). Kept results are the run's dated
  observation, never current evidence.
- The task snapshot is wire version 7 (`live_audit_degraded`). Desktop task
  observers poll the stream's audit flag each second until they see it.

**Verified** — Interfaces department 3,247 passed and dispatcher 240 at 12
workers; tools 627 passed with 3 skipped; `lint-imports` 13 kept. The
unattended headed pass passed 13 after a harness fix (`512c2210`). Each
outcome had an adversarial review and an assertion that fails on its base.
A black-box review exercised the real desktop and CLI, and so did O5's fresh
review.

**Context** — The checkpoint review hit a recurrence pause on the carried
"fact kept in several places" mechanism; the ledger line records it and its
closure. B7's accepted limitations and display behaviours are in its
register row. B3b gained B7's CLI-restore staleness; C1 and C2 own B8's
ledger-instance clause. [BUG-0434](BUGS.md#bug-0434) (byte-weighted time
remaining) is open. The user decided all of this on 2026-12-18.

**In flight** — None from this session. `tools/pages/history.html` and
`tools/pages/history.py` are modified by another session (its commit
`408304a6`); this session never touched them. Local commits on
`milestone2`, not pushed.

**Not verified** — No full serial run or fresh 55-case headed run. Ending a
run while History's close fails after finalization was covered only
in-process. A slow Details reply can briefly show an earlier run's dated
finding; this was inferred from code, not reproduced. The Pause delay with
History locked is untraced.
