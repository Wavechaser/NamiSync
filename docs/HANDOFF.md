# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## C1–C5 recovery decisions — 2026-12-25, against `ea71f93b`

**Done** — Updated the [recovery design](M2_PLAN.md#c1c5-design-for-review)
and B8's maintenance boundary. All rows remain proposed. No implementation
or automation started. The recorder reopens an exact start on resume.
Keep that path when reviewing C4.

**Next** — Settle the proposed failed-save and pre-readiness repair cases
before accepting C1. Include the dispatcher and service admission gap and
replacement in C1's scope. No fallback work has been selected.

**Verified** — 87 focused baseline tests and 17 page tests passed. The
plan rendered with 137 checkpoints. Checked local links and diffs.

**In flight** — None.

**Not verified** — Design costs are inferred. No recovery prototype, new
process-kill cases, headed run, full suite or unattended trial. See
[R1](M2_PLAN.md#release) for earlier gaps. The separate documentation
survey and its limitations are in `c1ef4d0d`'s handoff. Revisit the remaining
documents when a checkpoint touches them.
