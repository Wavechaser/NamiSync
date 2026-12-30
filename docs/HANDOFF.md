# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## O8, O27 and O28 — 2026-12-30, against `c5297d9d`

**Current state** — [O8, O27 and O28](M2_PLAN.md#segment-o--optimization)
are complete on `milestone2`. Keep the shared one-second History wait at
confirmed Windows session end. Visibility actions are atomic. Check the
ledger before retrying an unknown commit. Older builds cannot resume
newly tagged Sync runs.

**Verified** — [All three comparisons and the exit gate](../evidence/EV-0079/README.md)
passed, including independent diff and integrated review. The slowest
holdout took 1.222 s. The serial suite and C: recheck gave 12,400 passes
after [one fixture correction](BUGS.md#bug-0541). Five symlink privilege
cases and one exFAT share skipped. All 35 private-desktop journeys and
13 import contracts passed.

**Next** — G29–G30 and release remain proposed. The
[sibling review](M2_PLAN.md#m2-sibling-review) remains paused at
BUG-0534–0538. [BUG-0539](BUGS.md#bug-0539) and the separate measurement
launcher [BUG-0540](BUGS.md#bug-0540) remain open. Keep the
[browser retry idea](M2_PLAN.md#browser-read-retries-after-gui-close)
for consideration after GUI close. D1 hardware stays with its originating
thread. Prior clipboard permission was used.

**In flight** — None. See [workspace holds](M2_PLAN.md#workspace-holds).

**Not verified** — No actual Windows sign-out, power cut, input-desktop
tests, live database rehearsal or release gates.
