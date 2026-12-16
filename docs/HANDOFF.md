# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2 Segment S planned and amended, B paused — 2026-12-16, against `7661e0f8`

**Next:** [M2-S1](M2_PLAN.md#documentation-and-procedures) is proposed
for acceptance. The user put [Segment S](M2_PLAN.md#segment-s--simplify-the-desktop)
before all remaining B work, including B6 and B20. No implementation row
is active. Start with the consequence rule already in AGENTS at `4bbb395f`
and the recurrence test in SCOPE. S1 also settles how an accepted row's
known instances count.

**Done:** Reviewed the segment against the code, then amended it at the
user's direction. The amendment line under the segment header lists the
six changes. Incidental UI behavior can change. The codebase must shrink
by segment close. S9 gives the counting method.

**Context:** Open points from the review, for when each row is accepted:

- S3: both start routes already share the service's selection phase, so
  one admission function there may be simpler than moving it to the lifecycle.
- S4 is the largest row and could split into observations, then attempts.
- S2's table omits the `chrome.webview` channel that `readiness.js` and
  `appearance.js` receive on.
- S7: [BUG-0404](BUGS.md#bug-0404)'s reproducers exist only in temporary
  session scratch (`b13b/review-runner` under the B12/B13 session's
  scratchpad). Save them before relying on them.

**Verified:** Baseline recounted from Git at `4bbb395f` (101,052 product
lines, 364,839 total nonblank lines). Planning diff, local links and
anchors checked.

**In flight:** The B12/B13 worktree
`.claude/worktrees/m2-b12-b13-checkpoints-1350ee` and its matching
`claude/` branch are merged and untouched. Work from outside
this session appeared uncommitted while it ran and was left alone:
`tools/pages/`, `tests/tools/test_pages.py` and edits to `docs/TOOLS.md`
and `pyproject.toml`. Nothing pushed.

**Not verified:** Documentation only. No product tests, measurements or
headed runs this session. [EV-0060](../evidence/EV-0060/README.md) holds
the previous B results. [BUG-0399](BUGS.md#bug-0399) still blocks table
measurement until S3's first outcome.
