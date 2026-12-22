# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-B3c History pruning and reset — 2026-12-22, against `c27d7b6e`

**Next** — Discuss automatic pruning with the user before any build. The
[B3c row](M2_PLAN.md#segment-b--see-and-act-on-what-happened) holds the
options. Also for the user: whether update backups get a removal, and a
proposed row for the recovery messages of
[BUG-0454](BUGS.md#bug-0454), [BUG-0455](BUGS.md#bug-0455) and
[BUG-0456](BUGS.md#bug-0456). B22 remains on hold. The user wants an
Astra and Opus builder comparison later.

**Done** — `ece84e83` to `c27d7b6e`. History v10 with staged pruning,
`namisync prune-history` and `namisync reset`, both dates and Prune on the
Database page, archives restorable there. Built by GPT-6.3 Astra through
Codex, reviewed by Claude for each outcome and once as a whole.

**Verified** — Ordinary run at `526a5c4d`: 10,232 passed, six skipped, one
failed. The failing test expected History v9 and was fixed (`a1dd8164`,
tools 629 passed, three skipped). At `c27d7b6e`: core and interfaces 5,591
passed, two skipped, database and workflows 2,246 passed, one skipped, and
`lint-imports` 13 kept. Full headed set: 59 passed on its second run.

**Watch** — In the first headed run one frame window missed the five-second
startup deadline while its page still read "Starting...", which failed 18
checks. The file then passed alone here and at `631a310a`, and the full set
passed. Cause unknown. A user would see NamiSync close at start.

**In flight** — None. Nothing pushed.

**Not verified** — Daylight-saving zones, a clock moved back, a full disk,
a network share, power loss, a packaged build and screen readers.
