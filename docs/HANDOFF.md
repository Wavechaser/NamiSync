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

**In flight** — None for this design. Documentation servicing has its own
section below.

**Not verified** — No prototypes, new process-kill cases, headed tests,
full suite or unattended trial. [R1](M2_PLAN.md#release) keeps the earlier
coverage gaps. The survey estimates and probe limitations for BUG-0492
through BUG-0499 in the earlier handoff still apply.

## Documentation servicing — 2026-12-25, against `601c5680`

**Done** — The statements the surveys found false are corrected against source.
PERFORMANCE, DATABASE, WORKFLOWS, FEATURES and INTERFACES are condensed; each was
reviewed against its old text and the findings applied. No product code changed.

**Next** — The user decides three points: whether the location mismatch badge
stays as an unbuilt outcome (FEATURES, Mismatch Severity) and gets an entry in
M2_PLAN's Unowned; whether the rule to catch up from History after a `Gap`
(INTERFACES, HISTORY "Subscriber Repair") changes to today's behavior, which
discloses the gap and continues; and whether DESKTOP_UI's
`review-publication-protocol-failed` passage goes, since neither the message nor
the state exists. Eighteen documents were surveyed and not condensed; the surveys
are in `build/m2-servicing/`. The drafts came out far above the surveys' size
estimates, so expect less from the rest.

**Not verified** — Corrections and reviews rest on reading source; no product
behavior was run for them.
