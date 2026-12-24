# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## C1–C5 design — 2026-12-25, against `343edbba`

**Done** — Traced the desktop and CLI paths at `aeffd817` and proposed
[recovery decisions and gates](M2_PLAN.md#c1c5-design-for-review).
All rows remain proposed. No implementation or automation started.

**Next** — The user decides on the maintenance read and unavailable-store
behavior before C1. Explicitly include dispatcher and service reconciliation
in the scope. C3 needs proof of writer lifetime beyond audit failure. C4
needs a decision about old recovery copies before enabling restored authority.
No fallback work has been selected.

**Verified** — 88 focused baseline tests and 17 page tests passed. The plan
built with 137 unchanged checkpoint ids and statuses. Checked the named test
files, local links and diffs.

**In flight** — None for this design. Separate documentation servicing
has three surveys and their brief in `build/m2-servicing/` (see `724edd29`).
Check reported errors against source before cutting shared material.

**Not verified** — No prototypes, new process-kill cases, headed tests,
full suite or unattended trial. [R1](M2_PLAN.md#release) keeps the earlier
coverage gaps. The survey estimates and probe limitations for BUG-0492
through BUG-0499 in the earlier handoff still apply.
