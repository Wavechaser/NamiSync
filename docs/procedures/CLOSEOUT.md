# Commit And Session Closeout

Read this before each commit and at every session or stop boundary.
[DOCUMENTS](DOCUMENTS.md) owns which document records what.

## Commits

- One coherent checkpoint per mergeable commit, including its tests and matching
  documentation. Review relevant docs, obsolete material, and AGENTS for updates
  before committing; stale behavior documentation blocks readiness.
- Update/create the owning component doc with behavior changes. Update README
  for product, safety, limitations, roadmap or documentation-index changes.
- A commit that fixes a defect present in an earlier commit carries its
  [BUGS](../BUGS.md) entry, or extends the existing entry it belongs to. A
  regression found and fixed before its own commit gets none.
- Use `<category>(<optional-scope>): <imperative summary>` with the narrowest of
  `feat`, `fix`, `perf`, `test`, `docs`, `refactor`, `build`, `chore`; scope is a
  lowercase owning component, omitted for cross-cutting work. `wip` is recovery-
  only, never on integration branches; its temporary readiness exemption does
  not make it mergeable.

## Review

Review each atomic outcome independently. Look for new copies of an owned fact
(a state, bound, cause or text kept outside its owner), not only for wrong
behavior. Judge a reorganization by [SCOPE](SCOPE.md#reorganization-acceptance).
Name the missed consequence before requesting extra review or evidence.
A change to Execute admission gets a diff review and an integrated review. A
passing display hint can take one diff review, unless it states an outcome, such
as whether a save succeeded.
After corrections, review the changed
delta and affected dependencies against the prior review; do not repeat
unchanged reviews or gates without a dependency reason.

## Routine verification

When a checkpoint calls for the ordinary suite, prefer the
[12-worker run](../TESTS.md#4-ordinary-repository) unless a serial gate
applies. Keep CI and segment close serial. Run only one suite at a time.

Use the [ordinary runner](../TESTS.md#4-ordinary-repository) for the
parallel suite and review its combined result. For manual runs, prefer
a local volume with fast random I/O for temporary pytest fixtures.
Use a fresh directory owned by the run and keep overrides local to its
processes. Include `-rfEs --no-fold-skipped` to review individual
[skips](../TESTS.md#markers-and-skips) by test ID and reason. If the volume
lacks 8.3 names, rerun the affected IDs on a capable volume after the suite
finishes and report both results together. If coverage cannot be reconciled,
use the normal temporary location for the whole run. Once workers and
children exit and diagnostics are saved, remove only the run's directory.

## Task delivery and session boundaries

- Atomic commits carry matching subject docs; CHANGELOG records task delivery.
  At task delivery, extend the matching CHANGELOG task/date range or add a new
  task when none fits; update README's summary only if its phase/milestone
  synopsis changes.
- Update the active delivery register ([M2_PLAN](../M2_PLAN.md) for M2) when
  scope, decisions or checkpoint status changes, and at session/stop
  boundaries; it is not a per-commit transcript.
- Move work deferred in the session or checkpoint into the row that will own it,
  under [SCOPE](SCOPE.md#deferred-work), instead of leaving it in the source row.
- At session/stop boundaries, clean or promote the session's `build/` output
  under [evidence retention](#evidence-retention), then replace HANDOFF under
  [Handoff](#handoff). Keep command chronology in evidence.

## Handoff

[HANDOFF](../HANDOFF.md) is how the next session resumes. Write it for a
reader who has none of this session's conversation. At each session or stop
boundary, replace everything after its header. Before replacing it, move each
open item that must outlive the session to its owner: a register row, Unowned,
Workspace Holds or BUGS.

- **Title and header.** Keep them verbatim; change them only together with this
  section. Replace the contents under them. 
- **Current state.** Lead with what the next session needs first:
  - title it with the task's name, its date, and the commit the handoff was
    written against: the last commit before the handoff commit, so a reader can
    run `git log <hash>..` to retrieve changes.
  - what was done or changed;
  - what was verified with the gate and its result (counts, parity lines,
    headed runs, etc.);
  - immediate context the next session should know at once but other documents
    may not elaborate well: scattered findings, temporary decisions, a trap
    found in passing;
  - next steps and open items, including any user instructions still pending.
- **In flight.** Uncommitted paths, open worktrees and branches, running or
  interrupted agents and pending reviews, each with where it stands. Write
  "None" when nothing is in flight.
- **Not verified.** What was not run, what is inferred rather than observed,
  and known gaps.

Point rather than paste. Name a commit, `file:line` or a document section
instead of copying it, and leave decisions, scope and behavior to their owners
under [DOCUMENTS](DOCUMENTS.md#subject-ownership). The handoff should be kept
concise, one that restates a register or keeps a transcript is too long.

## Evidence retention

Ignored `build/` holds generated and unfinished work, for example:

- measurement, test and probe runs with their receipts, logs and captures;
- study workspaces, scratch scripts, fixtures, and candidate or baseline copies;
- packages, installs and downloaded inputs;
- work in progress that continues in a later session.

Authored material someone decides from — studies, proposals, plans — lives in
`docs/` and moves to `docs/obsolete/` when superseded; promoted results live in
`evidence/`. Work files go nowhere else, inside or outside the repository,
except [temporary pytest fixtures](#routine-verification) and named deliverables
and fixtures such as `dist/` or a benchmark source a document names.

`build/` must be clearable at any time without lasting consequence. That is a
test that no lasting document depends on it, not a schedule: nobody clears it
routinely, and unfinished work stays there across sessions. Documents may name
it as a working location or leave temporary pointers (for example
work-in-progress context in HANDOFF). No lasting document rests a claim on
anything in `build/`.

Retention is decided by kind, not age. Promote to tracked `evidence/` only
results that were validated and whose work unit finished — a checkpoint,
consolidation run or longer effort, not necessarily one commit:

| Kind | Disposition |
| --- | --- |
| Measurement record | Promote the summary or report, exact source/producer/checker/runtime/profile/fixture identities, review decisions, validator output, and raw samples a Tier 2/3 claim needs. |
| Large raw dumps | Not promoted once the owning document holds the numbers; the record's identities let the method be rerun. |
| Per-run records, differentials, ledgers and copies | Not promoted, however small each file is: promote the aggregate (statistic, counts, verdict) instead of each run's record, a per-item diff or disposition ledger, or a copy of source or documents that Git can reproduce. Many files in one record usually means it was not compacted. |
| Study workspaces | Ablation, consolidation, refinement and optimization trees, candidate/baseline copies, installs and packages are deleted after the outcome is recorded. |
| Failed or superseded runs | Not retained wholesale. A failure a lasting document cites gets its own failure record, kept apart from any acceptance: identities, each failed predicate with its observed value and limit, the cause if known, and the disposition (fixed, rerun, waived or open). A superseded run keeps only what a lasting claim still needs. |
| Release evidence | Promote gate counts, identities and reconciliation; delivered files belong in `dist/`. |
| Bug reproducers | Promote only when small and hard to recreate; otherwise the bug entry carries a recipe. |

At each session closeout, clean or promote the output of work units that
finished, in compacted or recipe form where that suffices; unfinished work
stays in `build/` with a HANDOFF pointer. Confirm the session left no work files
outside the places above. Output too large to promote is decided with the user
during that closeout. [TOOLS](../TOOLS.md#evidence-records)
documents record IDs and manifest checks. Citations from transient documents
(HANDOFF, delivery registers, archived material) confer no retention. Promoted
files keep their original bytes; a compaction is a new summary that names what
it condenses. Historical observations remain bound to their measured
dependencies. Measurement methods and current result summaries belong in
[PERFORMANCE](../PERFORMANCE.md); detailed investigation chronology belongs in
the evidence record.
