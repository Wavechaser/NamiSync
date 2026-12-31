# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Simpler Storage design for D11–D14 — 2026-12-31, against `f50b898d`

**Current state** — [D11–D14](M2_PLAN.md#storage-follow-up) are proposed
with one traversal, one open call and two listing formats. Folder sizes
count allocation by name. Only the drive total corrects for hard links.
The user set parallel reads aside. Keep cloud traversal out.
No product or test changes.

**Verified** — [Scratch walks](PERFORMANCE.md#one-storage-traversal--2026-12-31)
covered Windows, C: and an exFAT card. C: matched a separate listing in all
but two live folders. Exercised replacement and redirection. Checked the
register, links and diff.

**Next** — Await acceptance before starting D11. The user
is also considering task identification and separate
notifications for linked Sync and Verify. Keep the current single
notification until a decision. The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — No integrated allocation timing, FAT32, mounted-volume
or drive removal trial, product suite, GUI or release run. The gallery
toast and taskbar appearance still have no visual witness.
