# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Storage directory checks — 2026-12-31, against `f95df7a8`

**Current state** — A [directory opening trial](PERFORMANCE.md#opening-storage-directories-once--2026-12-31)
followed the system drive study. Checking the opened child's identity
instead of each ancestor changed which replacements were detected.
The [Storage proposal](M2_PLAN.md#unowned) remains unowned. No product,
test or policy changes.

**Verified** — Compared directory listings at three depths and exercised
parent and child replacement with ordinary folders and junctions.
Checked links and the diff.

**Next** — Decide Storage scope before implementing changes. The user
is also considering task identification and separate
notifications for linked Sync and Verify. Keep the current single
notification until a decision. The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No full-drive single-open walk, live cloud traversal,
GUI or release run. The gallery toast and taskbar appearance
still have no visual witness.
