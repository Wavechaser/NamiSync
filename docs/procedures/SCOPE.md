# Scope, Findings And Recovery

Read this for a formal batch or accepted register row, a finding outside the
active scope, a question about a scope or ownership boundary, and any stop or
recovery. [AGENTS](../../AGENTS.md) keeps the always-on stop triggers; this
document owns the procedure behind them.

These boundaries apply with or without a skill. Execution skills define the
investigation, interaction, delegation and recovery procedure; they cannot
expand authority or relax repository gates.

## Scope and completion

- For a user-requested formal batch or an existing accepted register, record
  stable outcomes, dependencies, named verification, non-goals and task-specific
  stops in its owning delivery document. Before implementing a pending row,
  identify its owners and direct consumers, preserved guarantees, finite
  production/test/doc population, acceptance gate and commit boundary. Check
  relevant archived dispositions and likely regressions. List each fact the
  row introduces (a state, bound, decision, cause or text) and name its one
  owner; every other place reads or derives it. Before adding state or a
  guard, name the existing owner and the smallest consequential failure
  its tests could miss. First consider removing the behavior or deriving
  the fact. Before expanding error handling, ask what the additional
  distinction would change for the product or its user. Consider whether
  recognizing, containing or reporting the failure already satisfies the
  obligation ([DEFENSE §3.3](../DEFENSE.md#33-proportionate-error-handling)).
  Keep the review proportional to the outcome. Routine in-bound choices need
  no new approval. Explicit exclusions remain binding. Quantified criteria need a finite domain,
  procedure and terminal observation; discovery may instead close over a named
  corpus/method without authorizing fixes.
- Continue through implementation, correction of introduced regressions, required
  tests/docs and final adversarial review of every checkpoint. Completion means
  every accepted row passes its named gate without regressing the declared
  baseline. Resolve routine ambiguity from contracts and state material
  assumptions; ask when an outcome or boundary changes.
- Next-checkpoint design may overlap the predecessor's final implementation and
  verification, but stays read-only toward product/tests and cannot weaken or
  delay its gate. Record the inspected revision and revalidate changed seams
  against the integrated predecessor. Dependent implementation waits for its
  completion and active user scope; a future outcome or ready plan is not authority.

## Findings and scope decisions

- New findings do not add scope. Regressions are lost guarantees, false states,
  unauthorized/duplicate effects or newly unbounded work; test color alone proves
  neither their presence nor absence. Correct introduced regressions before a
  mergeable commit. A bounded pre-existing substantive defect may receive a
  separate fix commit only while no stop rule applies; log and defer other
  verified findings. A blocked gate with no authorized remedy needs adjudication.
- A finding that is not an introduced regression is fixed in its row only
  above a floor. One whose consequence is display only, and that does not
  mislead about a mutation or durable state, is filed `OPEN` in
  [BUGS](../BUGS.md) and left for a later batch. One that no supported route
  reaches is recorded as set aside. Either is fixed in the row only when the
  user asks.
- Only the user may change active scope. Suspend dependent work when an outcome,
  architectural ownership, safety/effect model or mechanism/verification boundary
  changes; do not split off a non-atomic commit to evade that boundary. Before a
  scope-only stop or proposal, investigate a finite corpus covering cause, owners,
  dependencies and consumers (including external test helpers), preserved
  guarantees and verification. Present one coherent proposal, not successive
  first-failure additions. Investigation does not authorize implementation.
- A narrow understood extension preserving outcome and ownership/safety may seek
  an explicit in-turn decision. Larger architectural changes, unresolved
  boundaries or changed safety/effects require a reviewable redesign: park the
  affected outcome until the user decides. Existing approval persists. While a
  decision is pending, only independent authorized work may continue; stop and
  recover once none remains and no answer has come. Silence is never consent.
  Always-stop rules override parking, investigation and waiting.

## Deferred work

- A deferral names the checkpoint that will own it, the user decision and date,
  and any consequence accepted until then. That row owns the record; the source
  row keeps only a pointer, so condensing a completed row loses nothing.
  [CLOSEOUT](CLOSEOUT.md#task-delivery-and-session-boundaries) moves the
  session's deferrals there.
- Expanding a row starts with its inherited items. Recheck each (fixed in
  passing, obsolete, or its accepted consequence worse), test its fit against the
  row's outcome, and consolidate items that share a mechanism, across rows when
  one fix serves them. Bring the row to the user for split, redesign or
  rearrangement when its items span owners its outcome does not cover, its gate
  cannot close them, or they outnumber its original scope. Deferring an item
  again needs the user's decision.
- Each inherited item ends in the row's gate or among its named non-goals.
- Work that fits no row is recorded as unowned in the delivery register, not
  forced into one. When unowned work accumulates or a row outgrows its outcome,
  propose a new checkpoint or a split.

## Recurrence pause

On the **second unplanned instance of one causal mechanism**, or **third
unplanned substantive defect** in a pass/checkpoint, finish only the current
safety-preserving atomic outcome and begin no further instance fix. Produce a
mechanism table of consequences, owners and common choke point (or why none
exists); reorganize and obtain review before resuming. Narrow reorganization
may use in-turn adjudication, never waive the pause/review. Count mechanisms
semantically, not by BUGS category spelling. Predeclared finite migrations
are exempt from this recurrence rule.

Count only unplanned instances toward either trigger and across review
rounds. An instance explicitly listed at row acceptance is planned work.
Its earlier ledger line alone cannot park that work. List the known
instances at acceptance for each of S3–S7. Naming a mechanism does not
cover an unlisted sibling. Count that sibling normally and apply the ledger
and parking rules below at a pause. Always-stop conditions still apply.

### Reorganization acceptance

First ask whether the behavior or stored state can go away. Show how the
change closes the common cause across reachable paths, including any
remaining writers after deletion. Fixing only the reported examples is
insufficient. Apply each relevant consequence below.

| Consequence | Evidence for acceptance |
| --- | --- |
| Irreversible effect | Enforce the invariant at the owner of the effect across every supported route. |
| Reviewed scope, outcome truth or recovery | Trace the transition and exercise a case that fails under the old rule across the real boundary. For lost Execute delivery, lose the reply after admission and check recovery of the original outcome without replay. |
| Interaction error | Exercise the consequential gesture or race. If Space changes the wrong reviewed scope, also check the resulting selection at its authority across the focus change. |
| Fleeting display only | Use a convention, with a focused example where useful. Clear an obsolete preset hint on context change. A claim about whether a save succeeded needs outcome proof. |

A hypothetical future writer alone warrants no extra control. Preserve all
required gates and apply [TESTS](../TESTS.md) to additional evidence.

### Review rounds

An outcome gets two review rounds. When the second finds new defects of a
mechanism the first already found, the design is at fault and the pause above
applies: begin no third round. Park that outcome and continue independent ones.

- Add the ledger line, preserve the outcome's state on a recovery branch, and
  obtain one design for the mechanism's owner that states what would prove it
  wrong.
- If the design stays inside the outcome's accepted owner and population, and
  the mechanism matches no earlier ledger line, apply it once without a new
  decision, under a fresh review. A further instance found by that review
  stops the outcome for the user.
- If the design needs a new owner, changes a safety guarantee or effect, or
  the mechanism matches an earlier ledger line, the outcome stays parked and
  the design goes to the user as a proposal.

Work stops as a whole only when every remaining outcome depends on the parked
one.

### Mechanism ledger

Each segment of the delivery register keeps a mechanism ledger under its
header. It is the memory between rows and review rounds; [BUGS](../BUGS.md)
holds the defects and the ledger points at them.

- Every recurrence pause adds one line: the date, the row, the mechanism in
  words that name no file or function, the area, the BUGS entries or record,
  and whether the acceptance test above was met, waived or not applied.
- At a pause, compare its mechanism with the ledger's lines, including those
  carried from earlier segments. Compare meaning, not wording. A match with an
  earlier row means local fixes have not held: bring it to the user as a
  proposed row, not an in-turn fix.
- A review round is not a new pass. Instances of one mechanism found across
  the rounds of one row count together.
- A waived acceptance test leaves its mechanism open. Open mechanisms are
  carried into the next segment's ledger when a segment closes.
- The ledger is kept when a completed row condenses.

### Sibling analysis

For sibling analysis in [BUGS](../BUGS.md), filter across owners using causal
terms as well as categories (`python -m tools.repo.bugs`), then read the complete
candidate entries and relevant current code/tests. Record the compared IDs,
population and exclusions. Exact category or text matches retrieve candidates;
they do not prove common cause, duplicate records, current defects or
applicability of a recurrence stop. Do not truncate entries to fit a batch; use
explicit record offsets/limits.

## Stops and recovery branches

The always-stop conditions are in [AGENTS](../../AGENTS.md#stops). Broad
checkpoints may add narrower stops with precise consequences/transitions before
work starts; only the user may expand them during a checkpoint.

If stopping before a merge-ready commit, preserve only task-owned changes on
an isolated disposable recovery branch with provenance, scope, verification
and excluded-work details sufficient for exact resumption. Never absorb or
destroy unrelated work. Recovery commits are not review units: never merge or
cherry-pick them as-is. Rebuild useful changes into coherent verified commits;
remove recovery refs only after review, integration and full accounting.
