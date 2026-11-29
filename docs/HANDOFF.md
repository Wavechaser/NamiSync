# Session Handoff

> The latest session's current state (changes, verification, context, next
> steps), work in flight and what was not verified. Each session replaces
> everything below this note and keeps this note as is; the layout is in
> [CLOSEOUT](procedures/CLOSEOUT.md#handoff).

## Changes — M2-A10, M2-A6a and M2-A6b delivered, paused for GUI review, 2026-11-29

Rows are in [M2_PLAN](M2_PLAN.md); each closed row lists its commits, the
user's decisions and what moved out.

- **Registers** — `1f70ab71`, `cb45cec2`. A5 and A8 were compacted to their
  delivered outcomes, with residuals moved to their owners. A6 was expanded
  and split into A6a and A6b; A6a, A6b and A7 were accepted as expanded.
- **M2-A10 Task lifecycle on the wire** — closed at `cddd4e0d`. Task snapshot
  v5 carries `lifecycle_state` in place of `control_state`, and v4 is
  refused. Pages word every state from it and take actions only from the
  server capabilities. The partial-replay window is an accepted limit,
  measured in `evidence/EV-0047`.
- **M2-A6a One review surface** — closed at `b91be4f7`. Plan and Inventory
  share one task function selector, toolbar, status card, Details pane and
  surface. The review parity probe (`bca696eb`) compares the two pages in
  paired states.
- **M2-A11 Review messages from their facts** — accepted at `1381cb4e`, not
  started. It is expanded when it starts.
- **M2-A6b One windowed row substrate** — closed at `41046147`. Plan and
  Inventory rows come from `data_table.js`, renamed from `tree.js`. Plan's own
  row renderer, its static exemptions and the review CSS duplicates are gone.
  After the checkpoint review's recurrence pause, the user chose these
  fixes:
  - Tab reaches only the active row's controls (`539cb8ed`).
  - Up and Down from inside a row are the list's travel (`ff492a8c`).
  - Plan keeps its active row when the app moves the view (`a2d46917`).
  - High-contrast row states wait for the user's GUI review.

## Verification

- A6b gate: the review parity probe shows no drift, with 44 allowed
  differences across 13 scenarios. The full ordinary suite passed with the
  fixes, 7670 with 4 skipped. The twelve background headed tests passed after
  the last product change, and 13 import contracts were kept. Focused
  frontend tests passed on the committed fixes, 167 in all.
- A6a gate: 7691 passed with 4 skipped, headed 12 passed. A10 is in its row
  and `EV-0047`.
- Each outcome and correction round had a fresh adversarial review. A6a's and
  A6b's checkpoint reviews ran in real Chromium with trusted input.
- Not run: a second whole-checkpoint pass for A6b (inferred sufficient from
  the fixes' review, which re-ran its scenarios); high contrast under a real
  Windows contrast theme (only emulated forced colors were seen).

## Immediate context

- **Paused at the user's request** for an A6 recap and GUI review. Do not
  start M2-A11 or M2-A7 until the user resumes. Then the order is A11 (expand
  it, three outcomes, checkpoint review), then A7, then final closeout. A7's
  existing design stays.
- GUI review items are under "Waiting for the user's GUI review" in
  [Unowned](M2_PLAN.md#unowned): high-contrast row states, and stripes that
  swap at odd window offsets. Launch with `.\tools\desktop\gui.ps1`; the
  gallery's `-Mode forced` shows high contrast.
- Also new in Unowned: "Review list focus residuals" and "Review chrome
  residuals". Plan's Reload message slot was deferred at A6a's close.
- Builder worktrees `.claude/worktrees/agent-a1f6a0231379effb8` (at
  `609056c3`) and `agent-acdf006a8287be5d8` (at `1a782d8b`) are kept. Both
  commits are on `milestone2`. Their uncommitted files are builder copies of
  the parity probe and A6a work, which reached `milestone2` through reviewed
  commits. Compare them before removing at final closeout.
- Carried over and still open:
  - Deferred to M2-C2: Resume all skips `INTERRUPTED` while its snapshot
    offers resume. Refused resume stays [Unowned](M2_PLAN.md#unowned).
  - Deferred by the user to B3: the inventory review's two row sources, and
    the integrity page's missing run-level recording and audit status.
  - Open in BUGS: BUG-0320 (concurrent-inventory exit `7`) and BUG-0321
    (nested custom database paths).
  - Fixtures kept until the user decides: `J:\NamiSyncSpike\stop-latency`
    (read only) and `M:\NamiSyncA8` (384 files, 52 MB, seed 20261127).
  - `test_copied_dispatcher_partial_pause_and_terminal_reconciliation[1-resume]`
    is a pre-existing timing flake under load.
  - `evidence/EV-0045` scripts run only at their recorded revision.
  - For M2-R1's release notes: a v0.1.0 binary pointed at a migrated database
    shows its own reset guidance.
  - The old 3.13 venv is at `build\venv-cp313-old` until the user clears it.
  - The M2-A2 prototype may still be open from
    `build/m2-a2-maximized/probe.py`. Close it normally before clearing that
    workspace.
  - Elevated cleanup of the Codex-sandbox `build/` residue. A3 review scratch
    is under `build/a3-review-25/` and `build/a3-fix-review/`.
  - Frozen `sh_g_8_*` artifacts must not move. Keep
    `F:\NamiSyncExecutorBenchSource`, `H:\test_dir`, `dist/v0.1.0/` and
    `build/inventory-cold/`.
- This session's A10 workspace was promoted to `EV-0047` and removed. Its
  review scratch stayed outside the repository. `build/history/` holds two
  HTML files this session did not create. Nothing was pushed; `milestone2`
  carries the commits above.
