# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Storage root validation investigation — 2026-12-27, against `014af8da`

**Current state** — [Segment D](M2_PLAN.md#segment-d--look-before-syncing)
remains open on `milestone2`. The user asked for an investigation.
[Results and sample timings](PERFORMANCE.md#storage-root-validation-experiment--2026-12-27)
favor a confirmed root hold for folder-heavy Storage scans. No product
code changed.

**Verified** — All 84 existing scanner Storage, workflow Storage and
root-authority tests passed. All 144 measured snapshots agreed with
the reference on the eight local NTFS fixtures. The final prototype
passed 12 controls, including cancellation and handle release.

**Next** — Before implementing, discuss the temporary rename and
removal restrictions and refusal on a failed held-root check. Keep the
[shared toggle](BUGS.md#bug-0513) and [rail styling](BUGS.md#bug-0510)
for later review. The separate D1 hardware investigation belongs to
its originating thread. D8 used the one-time clipboard permission.

**In flight** — None.

**Not verified** — Physical drive changes, nested volume mounts, other
filesystems, whole-drive scans and UI latency. No ordinary, installed
desktop or release suite rerun for this documentation-only study.
