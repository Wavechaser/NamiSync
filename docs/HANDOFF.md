# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Segment S pre-launch decisions — 2026-12-16, against `52417c47`

**Next:** [M2-S1](M2_PLAN.md#documentation-and-procedures) is next for
acceptance. [Segment S](M2_PLAN.md#segment-s--simplify-the-desktop) comes
before all remaining B work. No implementation row has started. S1 reconciles
proportional verification and recurrence, including known instances.

**Done:** S2 covers both native channels. S3 keeps selection admission in
the service. S4 keeps one checkpoint with the harness first, then observations
and attempts in separate changes. S7 has the preserved B13b reproducers in
[EV-0061](../evidence/EV-0061/README.md). Use its replay helper. The
historical Settings rename case did not reproduce on switching Setup tasks.
The injected listener failure still misreports a successful save.

**Verified:** 54 focused tests passed (preset frontend, appearance and
readiness receivers, project pages). The archived probes ran against
`1c957044` and the applicable Setup cases against `52417c47`. The evidence
manifest, links and planning diff were checked.

**In flight:** The merged B12/B13 worktree
`.claude/worktrees/m2-b12-b13-checkpoints-1350ee` and matching branch
remain untouched. The separate pages work landed in `52417c47`.
Nothing pushed.

**Not verified:** No full suite or headed run. The new S2–S4 requirements
remain planned. [BUG-0399](BUGS.md#bug-0399) still blocks the table
measurement until S3's first outcome.
