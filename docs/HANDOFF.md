# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## M2-D4 checksum adoption design — 2026-12-26, against `05ef43e2`

**Done** — [D4](M2_PLAN.md#checksum-adoption) now specifies the checks
on both recorded rows and summary-only History. Integrity writes can
change evidence without replacing the scan token. C1 through C10 are
complete on `milestone2`.

**Next** — No further row is authorized. C11 remains proposed for the
combined restart journey. Review the [Browse decisions](M2_PLAN.md#for-segment-d)
as each proposed D row is accepted. D4 still has an optional single-file
action. G25 and release remain proposed.

**Verified** — The plan rendered with 139 checkpoints. All 17 page tests,
local links and diff checks passed. See [C6–C10](M2_PLAN.md#further-recovery-work)
and the handoff at `32d9f42f` for the desktop gates and remaining gaps.

**In flight** — None.

**Not verified** — Planning only. No Segment D implementation or desktop
journey. D4 still needs to demonstrate recording in the existing History
format. The disk usage probes still need agreed fixtures and a volume.
