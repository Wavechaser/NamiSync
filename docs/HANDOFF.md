# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Storage scan boundary checks — 2026-12-27, against `0068d72b`

**Current state** — [Segment D](M2_PLAN.md#segment-d--look-before-syncing)
remains open on `milestone2`. The [Storage walk](SCANNER.md#disk-usage-walk)
keeps both root checks and skips intermediate ones, including on child
failure. It shares mounted-root handling with Sync. The user accepted
the [transient replacement risk](DEFENSE.md#21-supported-environment-and-trusted-computing-base).

**Verified** — 148 scanner and Storage tests, all 13 import contracts
and independent diff and workflow reviews passed. The workflow review
observed refusal on a persistent replacement and a mixed result after
a reversed swap. A live exFAT drive scan completed with two root checks,
no stable directory identities, full coverage and consistent focused
listings. The native 12-worker ordinary suite passed 12,036 with six
skips after the sandbox denied drive queries and junction creation.

**Next** — Keep the [shared toggle](BUGS.md#bug-0513) and
[rail styling](BUGS.md#bug-0510) for later review. The separate D1
hardware investigation belongs to its originating thread. D8 used the
one-time clipboard permission.

**In flight** — None.

**Not verified** — Physical drive replacement, real folder mounts,
installed desktop and release gates.
The prototype timings predate the final policy.
