# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Empty drive listings — 2026-12-31, against `a3360029`

**Current state** — [BUG-0542](BUGS.md#bug-0542) is fixed on `milestone2`.
Storage and Sync recognize the first empty search on a verified drive
root. No push or release.

**Verified** — Independent review, 14 focused tests and all 13 import
contracts passed. The ordinary suite passed 12,571 tests after 12 short-name
retries on C:. Five symlink privilege skips and one unreachable exFAT share
remain. With an injected first-read error, Storage returned an empty census
and focus on exFAT O:. The CLI reached one runnable copy on NTFS D:.
Execution was disabled and neither drive was changed by these probes.

**Next** — Await a scope decision on [BUG-0543](BUGS.md#bug-0543).
Sync now admits O: but refuses a copy before enumeration because its root
reports zero Windows times. The proposed exception would omit just that
root metadata row on FAT-family drives while retaining all entry checks.
Release remains proposed. The [browser retry proposal](M2_PLAN.md#browser-read-retries-after-gui-close)
and [workspace holds](M2_PLAN.md#workspace-holds) remain with their owners.

**In flight** — None.

**Not verified** — A physically empty drive, FAT32, live drive removal,
headed desktop and release. O: contained files and stayed exFAT.
