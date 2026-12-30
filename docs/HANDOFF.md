# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Storage investigation — 2026-12-31, against `19348daa`

**Current state** — [System drive diagnostics](PERFORMANCE.md#system-drive-and-native-directory-listings--2026-12-31)
covered Windows, the drive with and without Windows, guard costs, memory
and file allocation. The [design question](M2_PLAN.md#unowned) is unowned.
No product, test, gate or coverage policy changed.

**Verified** — The diagnostic walks finished with gaps after raising the
limit in the probe. Both native formats exposed stale hard-link sizes
and zero allocation on a confirmed WOF fixture. Checked links, the
register and the diff.

**Next** — Decide Storage scope before implementing changes. The user
is also considering task identification and separate
notifications for linked Sync and Verify. Keep the current single
notification until a decision. The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No live cloud traversal, other filesystem, GUI or
release run for this study. The gallery toast and taskbar appearance
still have no visual witness.
