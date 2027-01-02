# Bug Log

Substantive defects with real behavioral consequences. Cosmetic and style-only
issues are excluded.

Each entry records `SEVERITY - STATUS (YYYY-MM-DD)`, a reusable causal failure
class, the observed behavior and consequence, `Cause: why` naming the broken
invariant and its owner, and, when fixed, the corrective change with its level
and the siblings checked ([DEFENSE §2.6](DEFENSE.md#26-fix-placement)).
Write it as one compact paragraph rather than labels for symptom, cause, and
fix.

- **Severity:** SEVERE (plausible data loss/corruption, a security-boundary
  escape, an indefinite hang or crash, a core workflow unusable, or materially
  false durable truth after mutation) · MODERATE (a bounded feature failure or
  safe refusal, recoverable misleading state, or material performance/UX harm)
  · MINOR (diagnostic, test/evidence-quality, or small usability harm with no
  mutation, integrity, security, or availability consequence). Pure style is
  excluded.
- **Status** reflects the last direct verification of the entry.
- **Category** is a short title: the specific subject, then a singular noun
  naming its failure mechanism (for example, `TOCTOU parent redirection`,
  `shutdown ownership race`, or `schema type coercion`). Run
  `python -m tools.repo.bugs --mechanisms` and reuse a listed noun when one fits;
  coin a new one only when none does. Put the affected operation, pathname, and
  observed outcome in the description. Do not use a sentence, milestone, review
  gate, test outcome, fix, or broad result such as availability or convergence
  as the category.
- Category similarity is an input to the repeated-mechanism rule in
  `AGENTS.md`; it is semantic, not exact-string identity and not proof that one
  cross-layer abstraction is correct. A predeclared finite migration may have
  several instances without becoming a newly discovered mechanism.
- Record an `OPEN` entry only after a supported consequence and causal class
  are verified. A hypothesis, code-size concern, duplicate mechanism without a
  demonstrated consequence, or documentation inconsistency belongs in the
  active delivery document or handoff instead. An `OPEN` entry does not expand
  the active delivery scope. A regression introduced by the current change is
  fixed before its mergeable commit; a bounded pre-existing substantive bug may
  use a separate fix commit while the repeated-mechanism and third-defect stop
  rules in `AGENTS.md` remain untriggered.
- Assign severity from the worst consequence supported by the admitted product
  path, not the importance of the audit or test that found it. A safe refusal,
  test-only race, or hypothetical future caller does not inherit the severity
  of the production bug it was guarding against.

`DEFENSE.md` owns supported assumptions, tolerance classes, and residual-risk
dispositions. A residual sentence here records the remaining technical
boundary; it does not accept that boundary or close policy work by itself.

Entries are module/function-first, not a project-wide timeline: `##` headings
are owning modules or feature boundaries, and `###` headings are their
functional scope or delivery phase. Add an entry under the module/function that
owns the behavior, retain its relevant subheading, and keep entries newest first
within that section. Do not add date-based sections or append unrelated entries
to a global chronological list. Target 6–12 rendered lines per entry; include
only the test conditions or residual threat boundary needed to explain the
defect, and move implementation-level test choreography out of the log.

### Stable references and access

Each entry has a standalone `<a id="bug-NNNN"></a>` immediately before its
paragraph. Refer to it as `BUG-NNNN`; the number is identity, not chronology,
severity or mechanism. Keep it when editing or moving the entry. Allocate the
next unused number above the largest assigned ID (at least four digits); never
renumber, recycle or delete an assigned identity. Retain superseded records
with their disposition instead. Existing module/scope links remain valid.

This file is the canonical record. `python -m tools.repo.bugs` validates every entry
and generates full-record Markdown or JSONL views on demand; see
[TOOLS](TOOLS.md#bug-log-access). Generated catalogs belong in ignored `build/`,
not in a second maintained log. Validation rejects missing/duplicate IDs and
malformed records rather than silently reducing the corpus. Preserve raw status
and date qualifiers; older prose does not need mechanical Cause/Fix extraction.

For sibling analysis, filter across owners using causal terms as well as
categories, then read the complete candidate entries and relevant current
code/tests. Record the compared IDs, population and exclusions. Exact category
or text matches retrieve candidates; they do not prove common cause, duplicate
records, current defects or applicability of a recurrence stop. Do not truncate
entries to fit a batch; use explicit record offsets/limits.

---

## DEVELOPMENT TOOLS

### Component gallery

<a id="bug-0453"></a>

- MINOR - FIXED (2026-12-22). Gallery button state loss.
  Hovered, pressed and focused buttons looked idle in the finished
  preview. The minimum-window probe detached the control matrix after
  measuring it, losing the pseudo-states WebView2 applied to its nodes.
  The matrix now stays attached and hidden during that probe. The gallery
  compares normal, primary and clear button styles with the earlier
  measurements after restoring the catalog.

<a id="bug-0452"></a>

- MINOR - FIXED (2026-12-21). Gallery geometry mismatch.
  Reflowing the controls caused the installed gallery to reject the Plan
  table even though its height matched the sum of its rows. The probe
  compared the body edge before resizing with the last row edge after
  resizing. Plan and Integrity now sample both positions together before
  exercising overflow. Section checks also include the icon inventory,
  which previously lacked the marker used to collect bounds.

<a id="bug-0451"></a>

- MINOR - FIXED (2026-12-21). Calendar color ownership drift.
  The calendar declared colors directly and introduced another forced-colors
  block ahead of the shared one. The token gate rejected the literals and
  three checks read the wrong block for existing controls. The calendar now
  uses semantic tokens and the shared block. The design-token suite checks
  color ownership, control states and the title selector together.

<a id="bug-0450"></a>

- MINOR - FIXED (2026-12-21). Visible row selector drift.
  The table paint-order test still looked for an unconditional even row
  after striping began skipping hidden editors. This failed the static
  suite before it could check interaction precedence. The test now matches
  the visible-row selector. No other test used the obsolete selector,
  and the gallery checks the rendered stripes.

<a id="bug-0449"></a>

- MINOR - FIXED (2026-12-21). Gallery caption overflow.
  The gallery placed theme, preview and license controls alongside the
  title and status in the single-line drag strip, competing with the
  window buttons for space. The gallery now wraps these controls below
  the caption. Its installed geometry checks cover both the catalog
  and minimum window sizes without changing the application frame.

### Bridge event timing

<a id="bug-0523"></a>

- MINOR - FIXED (2026-12-28). Benchmark exit contract drift.
  All five installed bridge children at `411964fe` reached presentation
  but timed out during close. The standalone page omitted the desktop's
  pair-count hook, so the host asked for confirmation of an unknown list.
  The fixture starts tasks directly and now reports zero unsubmitted pairs.
  Its Node probe checks that reply. The packaged page already counts real
  pairs. The host's confirmation rules and the timing checker are unchanged.

<a id="bug-0433"></a>

- MINOR - FIXED (2026-12-18). Process exit race. A process that exited after
  its memory was read but before it was identified stopped memory sampling
  for the rest of the run. Two of five installed runs at `11c67a86` lost
  their evidence this way, though their latency passed. Cause: the sampler
  checked membership before its last per-process reads. All reads now
  precede that check, and a failed pass retries after 5 ms. A process that
  stays but cannot be read still fails the evidence. WebView2's brief unzip
  helper is the likely process; the lost runs never identified it.

### Headed transport

<a id="bug-0531"></a>

- MINOR - FIXED (2026-12-28). Fixture exit contract drift. Two native
  host probes and two transport probes needed confirmation to close.
  Without it, the transport probes timed out and six checks failed.
  As in [BUG-0523](#bug-0523), the standalone pages omitted the pair
  count at exit. The host correctly warned about an unknown list.
  Each page now reports zero because it has no queue. The off-origin
  destination skips the shared bootstrap. All nine installed checks
  passed unattended with unchanged host warnings and timeouts.

<a id="bug-0425"></a>

- MINOR - FIXED (2026-12-17). Picker failure masking. The transport
  child reported a browser TypeError before the first folder request.
  Five checks shared a 90-second dialog timeout because the parent only
  read the failure after both picks. Each dialog poll now checks for a
  published failure and returns it to the existing transport evidence
  check. A control publishes during enumeration, before any input.
  The browser error itself did not reproduce on retry.

### Headed Inventory

<a id="bug-0500"></a>

- MINOR - FIXED (2026-12-25). Selection expectation drift. The installed
  journey stopped before range selection and integrity checks. It expected
  Refresh to select every file after Acknowledge and Restore. Since
  `45f1cb5c`, Acknowledge unticks a missing file and Restore leaves it
  unticked. The original host and page both showed two of three selected.
  The journey now checks all three on initial scan, two after Restore and
  scoped Refresh, then ticks the missing file and checks the host result.
  The selection and range probes keep their existing expectations.

### Headed execution review

<a id="bug-0329"></a>

- MINOR - FIXED (2026-11-30). Journey failure masking. A window that had
  already closed could raise WinError 1400 while the execution review driver
  cleaned up, hiding the failed journey check. A reported child failure could
  also be lost during the driver's normal close before it reported the receipt.
  The driver retains the original failure through window and process cleanup
  and still fails on a cleanup-only error. Fault cases check both failure
  orders and that process termination is attempted.

### Executor settlement authority

<a id="bug-0001"></a>

- MINOR - FIXED (2026-08-26). Compatibility-evidence authority substitution. The
  seven-row recording oracle reconstructed item attribution from frozen event-v4
  detail and task issues from recorder calls, so producer-side `ExecutionSet`
  reason or issue drift could pass; deleting a catalog row also disabled that
  check, and the reducer matrix compared expectations only when reduction
  returned a value. Cause: compatibility evidence was reused as semantic
  authority and the catalog/matrix checks were incomplete. Fixed with an
  authoritative typed side channel stripped before normalized capture, an exact
  manifest-protected catalog, typed producer-drift regressions, and
  unconditional reducer result comparison. The protected trace, baseline, and
  semantic hash are unchanged.

### Workspace and measurement integrity

<a id="bug-0540"></a>

- MINOR - OPEN (2026-12-30). Measurement launcher signature mismatch.
  At `85656e2a`, `python -m tools performance plan projection_cold_base
  --json build/plan.json` fails before collecting a sample. The common
  `tools/performance/_child.py` passes `stdout` and `stderr` to
  `start_headed_process`, which owns both streams and accepts neither
  argument. The selected execution receipt, execution UI and table loading
  drivers also call this helper. The desktop pause gate runs independently.

<a id="bug-0533"></a>

- MINOR - FIXED (2026-12-28). Setup scenario order mismatch. The folder
  drop and picker cancellation probes passed individually, but the ordinary
  suite rejected their registration order. The pytest list put the drop
  after cancellation while the page probe registered it first. The list
  now follows the probe. Both Setup scenario lists pass the exact comparison
  with all cases retained.

<a id="bug-0530"></a>

- MINOR - FIXED (2026-12-28). Recovery pause hook retention. A refused
  start or timeout before the first matching result left a worker's
  `EventHub.emit` calling the previous desktop. Only a matching item
  restored it. The recovery helper now scopes the hook to start or resume
  and the pause wait. A stale bound method cannot pause the next run.
  Forced both failures and checked a fresh pause and resume in the same
  process. Lock contention can still cause a timeout as in
  [BUG-0473](#bug-0473).

<a id="bug-0507"></a>

- MINOR - FIXED (2026-12-26). Pause probe process identity conflation.
  The first calibration rejected an otherwise complete sample. Cause:
  the checker compared the Windows virtual environment launcher's PID
  directly with its child interpreter's PID. The measurement driver now
  binds the launch to the reported parent and checks distinct interpreter
  identities separately. Checked the inventory and table loading probes
  for the same assumption.

<a id="bug-0491"></a>

- MINOR - OPEN (2026-12-28). Plan review probe memory headroom. `plan_review_probe.mjs`
  printed its result and then Node crashed on exit with 0xC0000409, failing one suite
  run. Under the 512 MiB job limit it recurred in 1 of 160 runs, where peaks reached
  about 500 MB. A later nine runs peaked at 379 to 396 MB without a crash.
  Both ordinary and sort-fixture probes passed under the same cap. They
  require a clean exit as well as the final `ok` marker. The earlier crash
  followed that marker, unlike the failed comparison in [BUG-0010](#bug-0010).
  The cause remains unknown.

<a id="bug-0473"></a>

- MINOR - FIXED (2026-12-28). Fixed-wait session synchronization. Under machine
  load, ledger replacement, Inventory and execution tests timed out while real
  sessions queued for volume custody. `f4a52aa1` gave the shared terminal
  waits 60 seconds. Copied Verify still used shorter independent waits for
  admission, Gap delivery, worker release and pause. Those steps now share one
  deadline under the same bound. Delaying lock acquisition by 11 seconds in
  the zero-item cancel case exceeded the old 10-second wait and passed with
  the shared deadline. Both pause points passed with resume and cancel.
  Same test mechanism as [BUG-0011](#bug-0011).

<a id="bug-0424"></a>

- MINOR - FIXED (2026-12-17). Headed directory snapshot drift. Two
  pre-launch reads of unchanged gallery directories reported sizes of
  0 and 4,096 bytes with identical timestamps, blocking SH-G-2. The
  isolation and transport probes compared directory allocation as if it
  were file length. Their shared snapshot now ignores directory size
  while retaining entry identity by path, mode, modification time and
  file size and digest. A control changes a timestamp and rewrites a
  file with different bytes of equal length.

<a id="bug-0415"></a>

- MINOR - FIXED (2026-12-16). Initial table timing could never start.
  The hooks ran after setting the loading flag. The recorder requires an
  idle surface, so it ignored both initial reads. Instrument the shared
  admission point before installing the read. A Node control runs the
  recorder against each released task kind and checks the load identity
  advances. This tests instrumentation only.

<a id="bug-0399"></a>

- MINOR - FIXED (2026-12-16). Table-loading instrumentation anchor drift.
  `tools/performance/table_loading.py` instruments `data_table.js` at the
  line `const total = window.total;`, which M2-B15 outcome D (`00a11ce0`)
  removed, so `transform_asset` refuses the file and
  `tests/tools/test_table_loading_performance.py` fails two tests on
  `milestone2` from that commit on. Product behaviour is unaffected; the
  measurement was blocked at the M2-B12/B13 integration merge. Start the
  timer at the admitted window's `paintRows` call. The tree probe verifies
  stale rejection, row access inside the interval and attached rows at
  completion. Standalone progress repaints have no window admission.

<a id="bug-0398"></a>

- MINOR - OPEN (2026-12-28). Gallery icon registry intermittent failure. One
  isolated headed run of the component gallery failed all four tests at its
  `icon_registry` measurement step (reason `icon_invariant`, an `Error`), a
  step that runs before any presets specimen. The same tree then passed four
  of four, and the previous gallery passed `test_sh_g_14`. The step can throw
  for an invalid or nonlocal mask URL as well as a failed image load. The
  surviving M2-B13b record lacks the throw site. The catalog and registry checks
  passed but cannot establish which WebView2 operation failed. Cause unknown.

<a id="bug-0002"></a>

- MINOR - FIXED (2026-10-04). Observation contract drift. The optional
  `bridge-event installed` diagnostic rejects current complete composition
  receipts as invalid even when its event and resource observations qualify.
  Cause: the native child records the full production command mapping, while
  its parent validator compared it with a catalog missing seven inventory
  commands already present before GUI-RF2. The synthetic passing receipt repeated
  those omissions. Fixed the expected catalog and built test receipt names from
  real production composition, so future drift fails the positive test. Missing,
  extra and duplicate names still invalidate either catalog. This changes no
  product command or measurement authority. Reproduction and verification:
  [EV-0007](../evidence/EV-0007/README.md), which also keeps the original source
  comparison `rf2-command-catalog-audit.json`.

<a id="bug-0003"></a>

- MINOR - FIXED (2026-10-01). Recovery-advice option mismatch. Reusing a
  `tools performance --json` destination safely refuses before launching,
  but suggests `--replace-report`, which that subcommand does not accept.
  Cause: the shared output guard used a replacement-option default that only
  other callers expose. The flag name is now optional; performance supplies
  none and advises choosing a new `--json` path. Replacement-capable callers
  retain their flag advice. CLI coverage verifies refusal before launch and
  preservation of the existing report. Current evidence:
  [EV-0025](../evidence/EV-0025/README.md); historical context:
  [EV-0005](../evidence/EV-0005/README.md).

<a id="bug-0004"></a>

- MINOR - FIXED (2026-09-27). Observation contract drift. The optional
  bridge-event diagnostic rejects current decimal-string Progress positions
  against its integer-only sample validator, and its terminal summaries still
  read the retired result `items` array. Cause: its sample consumer was not
  migrated with the event wire format; rejected chained reports retain
  pending counters until the page callback throws reporting saturation.
  Early Close then meets the helper's uncancelable 60-second workload, returns
  incomplete, and waits at the normal host Retry/Cancel prompt until the
  parent's deadline. The empty marker lost the in-memory browser error when
  final publication never occurred. Fixed by decoding fixture scalars, consuming
  current terminal facts, unwinding failed reports, publishing the original
  failure before its marker and honoring synthetic cancellation. Ordered item
  witnesses and frozen custody artifacts remain intact. Focused page/producer/
  parent controls and installed completion verify the migration; exact historical
  AB-2/AB-10 causes remain unproven. Evidence: [EV-0021](../evidence/EV-0021/README.md)
  and [EV-0005](../evidence/EV-0005/README.md).

<a id="bug-0005"></a>

- MINOR - FIXED (2026-09-26). Observation contract drift. Seven optional
  execution-UI feedback cases produced the current pending-or-accepted frame
  receipt, then rejected it against historical busy/pending-frame fields.
  A successful installed nondestructive Execute observation therefore returned
  an incomplete measurement. Cause: the JavaScript probe was adapted without
  updating the child and parent receipt comparisons. Both now validate the
  current feedback shape while preserving exact action/fixture fields and the
  frozen historical JSON. Focused receipt checks and the installed endpoint
  verify the correction; no product command or timing budget changed.

<a id="bug-0006"></a>

- MINOR - FIXED (2026-09-25). Dialog completion/selection conflation.
  The native transport test helper reported a selected folder when the dialog
  disappeared and could post a second confirmation after a fixed wait without
  verifying the typed path. One installed run returned an old source directory;
  the fixture's actual-path assertions caught it, but its exact cause was not
  reproduced. The helper now verifies Unicode edit readback, posts once and
  reports only dialog closure. Actual source/target validation remains in the
  transport fixture. Wrong readback and lost ownership prevent confirmation;
  a still-open dialog fails within the existing bound without another click.
  No production picker change or diagnosis of the original timing is claimed.

<a id="bug-0007"></a>

- MINOR - FIXED (2026-09-23). Duplicated badge expectation drift. The gallery
  correctly emitted a yellow fill capacity badge, but its child validator and
  a separate parent assertion expected text, rejecting valid installed evidence.
  Both direct consumers now follow the documented fill form. The saved original
  report passes both and a text-form mutation fails both; the existing parser
  test retains its negative control. Product badge behavior is unchanged.

<a id="bug-0008"></a>

- MODERATE - FIXED (2026-09-23). Window-fixture visible-row assumption. The
  gallery returned one row at the renderer's overscan start, then inferred a
  reachable whole row from viewport height even though that row lay above the
  viewport. The existing fixture now returns a bounded contiguous window
  covering the viewport, with stable row identities and the long-content
  operation at its actual index. Acceptance observes a whole rendered row and
  row activation and the card disclosure's hit target and focus. Logical row
  count, eight-state corpus and product request limits are unchanged.
<a id="bug-0009"></a>

- MINOR - FIXED (2026-09-23). Failure-packet reason mismatch. The gallery
  attached layout predicates under a generic failure reason, so its receiver
  rejected the rich packet and retained only a later fallback. The actual
  rejection producer now sets the matching layout reason; its existing
  receiver test exercises that producer. The affected native journeys retain
  bounded first browser-error context. The legacy refusal witness also waits
  for the panel's asynchronous terminal refresh before recording its facts;
  a missing refresh still fails within the original bound. The native keyboard
  fixture starts its browser call on the UI thread and observes actual scroll
  movement before recording; failures retain their keyboard-stage location.
<a id="bug-0010"></a>

- SEVERE - FIXED (2026-09-22). Assertion-diagnostic amplification. A failed
  `plan_review_probe.mjs` DOM identity assertion exhausted Windows commit;
  Event 2004 recorded one Node process at 67,223,269,376 bytes, with coincident
  application/runtime failures reported by the user. Cause: a stale D1 parent
  expectation made Node format the entire interconnected fake DOM graph.
  Boolean identity assertions preserve the comparisons while bounding failure
  diagnostics; the directly exposed task-shell identity check uses the same
  correction. A capped original run exhausts allocation, while changing only
  formatting retains the failed comparison at about 69 MiB; the corrected four
  frontend checks pass at about 111 MiB. Commit `96a02120` added the follow-up
  containment: frontend probes run in a prelaunch Windows Job capped at 512 MiB
  with bounded diagnostic reads (TESTS "Ordinary repository"). This is test
  containment, not a product memory guarantee. The incident write-up and raw
  runs were not retained; this entry, that commit and its tests are the record.
  No product data-loss or filesystem-damage consequence was established.


<a id="bug-0011"></a>

- MINOR - FIXED (2026-09-07). Fixed-wait headed synchronization. The native-host
  evidence child could exhaust its 10-second reinjection waits before WebView
  reported the next ready document, losing the off-thread URL measurement.
  Cause: `_native_gate_child.py` imposed independent waits inside a 60-second
  whole-scenario deadline. Fixed by making the reinjection and delayed-return
  transport events use that parent-owned deadline. A 12.7-second delayed-ready
  probe now distinguishes the old failure from the repaired pass; a suppressed
  signal reaches the parent deadline, publishes no success, and reaps the
  launched child plus all eight observed descendants. Evidence and hashes:
  [EV-0037](../evidence/EV-0037/README.md); no product defect was found.

<a id="bug-0012"></a>

- MINOR - FIXED (2026-08-29). Checkout line-ending conversion. Windows clones
  rewrote the pinned Fluent token transcripts and shipped icon-source assets to
  CRLF, so their working-tree SHA-256 values no longer matched the reviewed
  upstream bytes and the provenance regressions failed. Cause: the byte-exact
  fixture and asset directories were not exempt from Git's global text
  conversion. Fixed by marking both fixed trees as non-text in
  `.gitattributes`; their committed bytes and recorded hashes are unchanged.
<a id="bug-0013"></a>

- MINOR - FIXED (2026-08-18). Cross-sample fixture drift. Verifier repetitions
  could aggregate different corpus memberships or stats, and priming or sidecar
  validation did not bind the following measured scan; a shorter corpus could
  therefore remain homogeneously `VERIFIED`. Cause: result coverage was checked
  only against each run's self-declared selection. Fixed by setup-to-sample or
  first-sample fixture binding, exact key/stat coverage, repeated baselining
  content-evidence comparison, visible setup timing, and whole-batch report
  refusal on drift.
<a id="bug-0014"></a>

- SEVERE - FIXED (2026-08-18). Implicit artifact replacement authority.
  Baseline seeding could silently replace an unrelated ordinary file at the
  inferred sibling name, while report files appended partial or semantically
  mixed invocations forever and could be confused with retained baseline
  evidence. Cause: path-shape validation was treated as write authority and no
  invocation owned publication as a transaction. Fixed by explicit sidecar
  paths, create-exclusive report/sidecar publication, separately named replace
  authority with pre-work destination binding and immediate identity/reparse
  revalidation, one versioned atomic batch report, and no guessed cleanup or
  retention policy.
<a id="bug-0015"></a>

- SEVERE - FIXED (2026-08-18). Coarse descendant deletion authority. A valid
  marker on an old rig directory allowed reset, executor teardown, generation,
  or `clean` to recursively erase unrelated files later placed anywhere below
  that root. Cause: root path/device/inode ownership was treated as provenance
  for every current descendant. Fixed with a root-bound exact-output manifest,
  full-set validation before mutation, per-file identity/stat and hard-link
  checks, directory identity checks, generic reparse/alias refusal, exact
  printed-plan application, individual unlink/rmdir cleanup, failure retention,
  and truthful pre/post/partial deletion receipts. Marker-only or unknown
  content now requires an inspected explicit `clean --force-all`.
<a id="bug-0016"></a>

- SEVERE - FIXED (2026-08-06). Unbound destructive workspace authority. Corpus
  generation could overwrite matching files in any existing directory and
  retain stale files, while executor teardown trusted only the existence of a
  fixed sibling marker. Cause: neither path was bound to a directory instance
  or exclusive run, and generator reuse had no owned reset boundary. Fixed with
  schema-checked path/device/inode markers, nonblocking exclusive leases,
  signed lease artifacts, live-claim-only mutators, deterministic owned
  regeneration, and refusal of nonempty unowned roots, replacement/reparse
  aliases, overlap, and partial template walks.
<a id="bug-0017"></a>

- MODERATE - FIXED (2026-08-06). Measurement artifact self-contamination.
  Sidecar or JSON paths could overwrite corpus content, alter later repeats,
  collide with ownership state, or disappear with target teardown. Cause: the
  CLI documented external artifact placement without enforcing resolved
  containment and file-identity alias rules. Fixed by validating every used
  artifact before claiming or writing, refusing existing multi-link outputs,
  reserving ownership paths and explicit report/sidecar collisions, and testing
  corpus-file preservation, repeat bounds, template overlap, and path aliases.
<a id="bug-0018"></a>

- MINOR - FIXED (2026-08-06). Invalid-sample acceptance. Partial
  scans and priming, failed execution, mixed verifier outcomes, degraded
  recording, and readback mismatches could still report throughput and exit 0;
  empty correspondence also made the documented operation mix overbroad. Fixed
  with complete scan/evidence/result/progress validation, explicit accepted
  outcome matrices, visible readback settlement, diagnostics opt-out that
  removes its timing tap, and first-run/no-history correspondence disclosure.

## EXECUTOR

### M1 Hardening

<a id="bug-0019"></a>

- MODERATE - FIXED (2026-09-30). Own-effect metadata mismatch. On native Windows,
  a reviewed NORMAL-only file can gain ARCHIVE during rename or hardlink
  creation. MOVE/RECASE then refuse after rename with degraded recording;
  hardlink UPDATE refuses before replacement while preserving live and backup
  files. MOVE_UPDATE succeeds normally but a committed-trash retry can fail
  to recognize its intact new/trash state. Cause: strict retained-version
  comparisons span the filesystem's own attribute change without modeling it.
  Identity, size, mtime and creation remain stable; hardlink count changes as
  expected. Starting `b1b58476` and the planner-fidelity candidate reproduce
  the same five cases. Shared version recognition now checks kind, size, mtime
  and available identity after own effects and in pure rename recording;
  metadata restoration and SQL concurrency checks remain separate. Five native
  cases and changed-version controls pass. [EV-0017](../evidence/EV-0017/README.md)
  keeps the reproductions' per-case outcomes on both sides (not the paired case
  dumps) and `result5-final-focused.log`, the regression gate.
<a id="bug-0020"></a>

- SEVERE - FIXED (2026-09-28). Unreadable-descendant absence conflation.
  The native descendant walk treated every `OSError` as a missing component.
  A preplaced junction with ACL-denied no-follow attributes could therefore
  be accepted by held and unheld resolve, permitting mutation outside the root.
  Retained reports reproduce unsafe native admission in current and baseline
  code and demonstrate a bounded write-through; no complete workflow trace is
  claimed. Preflight observation refusal is mitigation, not an executor guarantee.
  Fixed by ending the walk only on `FileNotFoundError`; all other observation
  failures propagate through resolve and both owned-trash consumers. Native regressions
  assert refusal without writing through the junction, check ACL restoration,
  and remove the junction before fixture cleanup.
<a id="bug-0021"></a>

- MODERATE - FIXED (2026-10-01). exFAT handle-identity assumption.
  K: copies failed before publication when temp finalization requested unsupported
  `FileIdInfo`. Cause: handle metadata required identity before an identity-weak
  profile could discard it. Failed queries now inspect that handle's filesystem
  and return no identity only outside NTFS/ReFS, using the scanner's shared
  predicate; supported-filesystem and lookup failures still raise. Successful
  identity queries add no lookup. Database leases still require identity.
  COPY/UPDATE across all four NTFS/exFAT directions pass native readback and
  immediate NOOP replanning; fixtures were removed. Workflow verification still
  refuses absent identity when required for reviewed-volume corroboration.
  Evidence: `identity-fix.json` in [EV-0025](../evidence/EV-0025/README.md); the
  original exFAT failure receipt is in [EV-0034](../evidence/EV-0034/README.md).
<a id="bug-0022"></a>

- MODERATE - FIXED (2026-08-26). Cancellation settlement ownership gap.
  A reliable collaborator raising `Canceled` after outcome retention could
  replace cancellation with an invariant error despite publication and a
  committed receipt. Interrupted directory finalization also discarded its
  untouched queue tail, misclassifying already-created directories. Fixed by
  replaying retained outcomes unchanged and returning only the unprocessed
  directory tail to its finalizer on cancellation; ready directories remain
  under that owner's settlement. Recording and metadata are not repeated, and
  persistent sink refusal never fabricates acceptance. The production EventHub
  does not raise this control exception; the boundary is latent.
<a id="bug-0023"></a>

- MODERATE - FIXED (2026-08-26). Diagnostic-coupled recording attribution.
  Executor and workflow recording boundaries rendered exception text before
  establishing the typed cause. A failing `__str__` or logical filename access
  could erase or misclassify recording failure, replace the primary error, or
  turn filesystem success into failure. Fixed by establishing typed causes
  before guarded optional rendering and retaining `detail=None` on renderer
  failure. Result messages and secondary notes have a fixed safe fallback;
  ordinary rendered details retain existing bounds and first-observation rules.
<a id="bug-0024"></a>

- MODERATE - FIXED (2026-08-26). Exception-bound recording attribution.
  A safely refused UPDATE could report recording clean when owned-temp cleanup
  replaced its flush error or a retained-backup retry settled through the
  durable-effect reducer. Cause: prerequisite attribution lived on dynamic
  exception fields, while filesystem settlement could select another error.
  Fixed by retaining the typed cause in the operation journal and composing it
  before reliable settlement; reducer-proven unrecorded mutation takes
  precedence without changing filesystem truth. A successful retry barrier
  clears the cause, and a newly refused barrier replaces its diagnostic.
  Accepted-journal validation is guarded once: inconsistency preserves the
  original external error and retained evidence rather than retiring it.
<a id="bug-0025"></a>

- SEVERE - FIXED (2026-08-26). Reliable-sink settlement receipt loss. A
  successful recorder transaction lived only in a transient settlement while
  its item outcome was offered, so sink rejection sent the exception backstop
  through filesystem re-observation without the committed receipt. An accepted
  retry could then contradict durable success as failed and unrecorded. Fixed
  by retaining the complete typed settlement in the operation journal before
  emission and replaying that exact value once. Only accepted delivery advances
  continuation state or retires the journal; persistent rejection remains
  pending and terminalizes from accepted items under the original sink error.
<a id="bug-0026"></a>

- MODERATE - FIXED (2026-08-22). Deferred-settlement activity conflation. A
  successful directory create remained the active Progress item until later
  descendant and metadata finalization, so the next operation replaced its
  identity without an intervening reliable outcome. The browser reducer treated
  that valid handoff as a protocol violation; repeated whole-batch refusal could
  freeze observation and eventually stop the browser task drain. Fixed by
  deactivating the directory spotlight when create work returns, allowing a
  newer lossy snapshot to repoint activity without implying settlement, and
  exercising the real executor/event-view stream through presentation reduction.
  AB-8 moves that reducer to Python and retains the producer-to-page witness.
<a id="bug-0027"></a>

- MODERATE - FIXED (2026-08-21). Continuation progress-state loss. Pausing
  after a partial copy retained operation status and mutation evidence but not
  the aggregate byte high-water, so a resumed task could rebuild its reporter
  below the value already shown and regress the aggregate bar; throttling could
  also leave the paused attempt counters stale. Cause: `ExecutionSet` had no
  aggregate telemetry continuation or forced pause boundary. Fixed with an
  exact reviewed-content-bounded high-water, strict workflow payload v5, and an
  authoritative live pause emission that coherently refreshes aggregate items,
  bytes, path, and nominal item/attempt state. Resume stalls at retained
  high-water until new work catches up.
<a id="bug-0028"></a>

- MODERATE - FIXED (2026-08-21). Throttled terminal-progress settlement.
  Cancellation or an escaping executor failure could reliably settle every
  operation yet leave the session's last lossy `Progress` snapshot naming a
  partially complete in-flight item, so terminal presentation retained a
  phantom active row. Cause: those unwinds relied on interval-throttled item
  settlement and lacked the forced final boundary used by normal completion.
  Fixed with a forced authoritative-live unwind emission after reliable
  settlement: aggregate items and byte high-water remain current, while nominal
  item fields and `current_path` clear. An emitter failure remains secondary to
  the original executor exception.
<a id="bug-0029"></a>

- SEVERE - FIXED (2026-08-11). Exception-safety settlement gap. A
  failure policy or retry sleep could raise after MOVE or another mutation had
  committed, and a later checkpoint could raise with a completed MKDIR still
  pending; the exception escaped with filesystem effects present but no item
  outcome, execution status, or degraded recording truth. Cause: these calls
  preceded durable reduction, while the outer generic unwind only cleaned the
  current temp. Fixed with local original-error settlement and a generic
  exception backstop that finalizes pending directories and retires every
  active effect before propagation. Process-fatal `BaseException` retains its
  cleanup-only contract.
<a id="bug-0030"></a>

- MINOR - FIXED (2026-08-11). Authority-source mismatch. Executor root
  guards derived and admitted the reviewed plan root but ignored the root
  argument that the following resolver used. Existing callers supplied the
  same path, but an extension or future call-site error could validate one root
  and touch another. Fixed by requiring lexical equality with the derived
  source or target authority before any probe or resolution.
<a id="bug-0031"></a>

- MODERATE - FIXED (2026-08-10). Retry-cleanup error suppression. A retryable copy
  failure before continuation installation attempted owned-temp cleanup but
  discarded its error and cleared process-local ownership. Cancellation at the
  next retry checkpoint then reported a plain canceled item while the current
  run's temp remained without diagnostics. Fixed by requiring cleanup to
  succeed before retry sleep or control checkpoints and settling a failed
  cleanup immediately as `cleanup-failed`; exact-name rerun recovery remains.
<a id="bug-0032"></a>

- MODERATE - FIXED (2026-08-10). Multi-effect settlement omission. UPDATE
  could retain its reviewed backup in owned trash, fail replacement and
  readonly restoration, then discard all backup evidence from ordinary or
  cancellation settlement while reporting only the metadata mutation. Cause:
  a not-published byte verdict was treated as no byte channel even when its
  backup was durable. Fixed by retaining backup detail as the primary byte
  state and composing readonly truth under `mutation_durable_state`; confirmed
  publication still suppresses the subordinate marker.
<a id="bug-0033"></a>

- MODERATE - FIXED (2026-08-10). Non-atomic settlement re-observation. An
  ordinary operation failure with retained byte or mutation state was probed
  before owned-temp cleanup, then probed again if cleanup failed. A one-shot
  unavailable probe or cleanup's own filesystem effect could therefore erase
  the first truthful durable verdict and replace the underlying reason with
  `cleanup-failed`. Fixed by taking one pre-cleanup settlement snapshot and
  adding cleanup diagnostics without another probe; failures with no retained
  effect keep the existing cleanup-owned reason.
<a id="bug-0034"></a>

- MODERATE - FIXED (2026-08-10). Sibling-effect settlement short-circuit. UPDATE could
  clear readonly, fail replacement and restoration, then lose its publication
  state probe; the resulting publication-unverified settlement short-circuited
  the retained mutation marker. Recording was already degraded, but item detail
  omitted the changed metadata needed for accurate recovery. Fixed by making
  only confirmed publication authoritative and composing unverified byte
  diagnostics with marker truth under `mutation_durable_state`. A regression
  covers failed restoration plus an unavailable ordinary publication probe.
<a id="bug-0035"></a>

- MODERATE - FIXED (2026-08-10). TOCTOU backup-evidence mismatch. On a target without
  hardlink support, UPDATE copied the reviewed live file and then sampled its
  path for backup metadata; a concurrent grow, truncation, or rewrite could
  leave mixed recovery bytes decorated with a later stat. The final live guard
  prevented ordinary drift from being overwritten, but the retained backup was
  not trustworthy. Fixed by binding the reviewed target snapshot to pre/post
  stats from one open read handle, requiring the exact copied byte count, and
  publishing neither backup nor update on detectable drift. Same-size mutation
  with restored metadata remains inside the documented inference boundary.
<a id="bug-0036"></a>

- SEVERE - FIXED (2026-08-09). Cancellation settlement short-circuit. UPDATE
  could clear readonly, fail replacement and restoration into retry, then
  cancel while publication probing failed; the failed byte settlement returned
  before the retained mutation marker was inspected, leaving changed metadata
  with `recording=OK`. Fixed by settling both retained channels unless
  publication is confirmed, preserving publication diagnostics while changed
  or unverified marker truth owns `canceled-after-mutation` and recording
  degradation. Exact restored pre-state remains recording-OK; regressions cover
  restored, changed, and committed-publication precedence without success
  evidence.
<a id="bug-0037"></a>

- SEVERE - FIXED (2026-08-09). TOCTOU parent redirection. TRASH,
  MOVE_UPDATE, and UPDATE validated `.synctrash/<run>` before a recorder or
  copy barrier but checked only the destination leaf afterward; a same-volume
  junction swap could relocate a reviewed file or backup outside owned trash
  while retaining a false lexical trash path. Fixed with an exact
  run-destination contract, full parent revalidation after recorder and copy
  preparation, and guards before path-based finalize, publish, cleanup, and
  recovery probes.
  Real junction regressions cover all three operation families. The final
  validation-to-syscall external-writer micro-window remains path-based.
<a id="bug-0038"></a>

- SEVERE - FIXED (2026-08-09). Non-byte effect settlement omission. MOVE, RECASE,
  TRASH, DELETE, and MKDIR could commit and then raise while the failed item
  still reported `recording=OK`; failed readonly restoration could likewise
  leave UPDATE or DELETE metadata changed without ledger-behind status. Cause:
  failure settlement inspected only byte-copy continuations. Fixed with
  process-local pre-mutation markers, synchronous commit facts, and failure-only
  state probes retained across retry/pause/cancel and deferred mkdir metadata.
  Exact unchanged pre-state stays recording-OK; ambiguous, unreadable, and
  case-only RECASE state degrades conservatively without success evidence.
<a id="bug-0039"></a>

- SEVERE - FIXED (2026-08-09). TOCTOU prepared-artifact substitution. UPDATE
  validated its prepared temp before a recorder flush, allowing a same-size,
  same-mtime replacement during that wait to publish foreign bytes under the
  original digest. Fixed by moving the existing flush before final
  backup/temp/source/live validation and binding the cached post-publish
  kind/size plus available stable identity to the prepared temp for COPY,
  UPDATE, and MOVE_UPDATE before attestation, with no added steady-state
  filesystem call. Identity-weak substitution and same-object byte mutation
  still require handle-bound publication or a byte reread and remain outside
  the external-writer contract.
<a id="bug-0040"></a>

- SEVERE - FIXED (2026-08-08). TOCTOU guard-to-rename race. MOVE, RECASE,
  MOVE_UPDATE old-path cleanup, and TRASH performed their recorder flush after
  a path guard and before the non-replacing rename. An external writer could
  replace the guarded source during that wait, causing NamiSync to relocate an
  unreviewed occupant and, for MOVE_UPDATE/TRASH, settlement could falsely report
  success. Cause: these operation-specific barriers retained the ordering
  removed from UPDATE/DELETE. Fixed by moving each wait before the final
  source/destination guards, re-reading MOVE_UPDATE state after the wait, and
  gating same-size/same-mtime foreign replacements across all four operations.
  The smaller path-guard-to-rename external-writer boundary remains non-atomic.
<a id="bug-0041"></a>

- SEVERE - FIXED (2026-08-08). Post-publication settlement omission. COPY,
  UPDATE, or MOVE_UPDATE could publish its new target and then fail metadata
  repair or another completion step while reporting `recording=OK`, leaving a
  real filesystem mutation without matching ledger evidence. Cause: ordinary
  retry exhaustion ignored the continuation's confirmed publish state, unlike
  cancellation settlement. Fixed by probing durable state before temp cleanup,
  including a publish primitive that commits and then raises, retaining
  target/backup/old-path drift detail, settling the item failed, and degrading
  recording without inventing success-only published evidence. An unsuccessful
  state probe degrades as publication-unverified rather than claiming OK.
<a id="bug-0042"></a>

- SEVERE - FIXED (2026-08-08). TOCTOU guard-to-mutation race. UPDATE and DELETE
  performed their recorder durability flush after the final target guard, so a
  foreign replacement during that potentially long wait could be overwritten
  or removed without another check. Cause: durability ordering placed blocking
  recorder work inside the guard-to-mutation interval. Fixed by flushing before
  the final live guard. The remaining path-based `stat`/readonly/syscall gap is
  still non-atomic and remains the documented external-writer boundary.
<a id="bug-0043"></a>

- MINOR - FIXED (2026-08-06). Test-observation race. The one-core
  `test_b2_hash_fifo_independently_plateaus_at_32_items` intermittently failed
  although both FIFOs remained capped at 32 items. Cause: separately sampled
  full queues can momentarily straddle a worker's get/put, letting the first
  sample precede reader quiescence. Fixed by freezing three stable full samples
  before signaling and proving no reader advance after two blocked-enqueue
  checkpoints. Delay stress and an injected hidden read validate the gate;
  production queue-cap behavior passed throughout.
<a id="bug-0044"></a>

- SEVERE - FIXED (2026-08-04). TOCTOU backup-baseline replacement. An external
  replacement of the live UPDATE
  target while NamiSync created its backup could become the continuation's new
  baseline and then be overwritten, even though the owned trash entry preserved
  only the reviewed older version. Cause: executor refreshed `live_stat` after
  backup creation instead of retaining the pre-backup point-of-touch evidence.
  Fixed by keeping that original stat across retry, accounting only for the
  owned hardlink's expected link-count increment, and guarding it again before
  copied-backup repair and target replacement. An external swap after the final
  guard but before the path-based replace remains the documented non-atomic
  threat boundary.
<a id="bug-0045"></a>

- MODERATE - FIXED (2026-08-04). Backup provenance confusion. UPDATE
  cancellation called any file present at
  its planned backup path `retained`, even if another process replaced the owned
  backup during retry, and exposed a machine-specific absolute path in durable
  result detail. Cause: cancellation kept only the path and tested existence.
  Fixed with explicit backup creation/repaired-version evidence shared by
  hardlink and copy backups, current-version classification as `retained`,
  `changed`, `absent`, or `unverified`, and target-root-relative detail paths.
  Before repaired evidence is cached, stable identity binds the backup when the
  target profile supplies it; an identity-weak same-kind/same-size replacement
  remains outside the evidence available to this minimal guard.
<a id="bug-0046"></a>

- MODERATE - FIXED (2026-08-04). Retry-stage omission. A copied UPDATE
  backup whose atomic publish
  succeeded but post-publish metadata repair hit a sharing violation could
  resume past that repair and leave the recovery copy with publication-damaged
  metadata. Cause: copy-backup metadata completion lived inside the copy helper,
  while retry state represented only backup presence and the outer continuation
  repaired hardlinks alone. Fixed with one explicit backup completion stage for
  both backup methods, separate creation and repaired stats, retry validation,
  and a regression that fails the first copied-backup repair then verifies the
  second attempt restores the displaced target metadata before replacing the
  live target. Hardlink repair remains after replacement because its backup
  still shares the displaced live inode until then.
<a id="bug-0047"></a>

- MODERATE - FIXED (2026-08-04). Retry-state revalidation gap. A sharing retry
  could record COPY, UPDATE, or MOVE_UPDATE success for a same-size/same-mtime
  target replaced during backoff. Cause: resumed continuations reused prepared
  or cached stats before metadata, durability, attestation, and recording.
  Fixed with one entry guard that re-stats the target, compares cached evidence
  when available, otherwise binds kind/size and stable identity, and settles
  detectable replacement or absence as `target-drift` without success evidence.
  First-pass execution adds no stat; replacement after the guard, or before a
  cache on an identity-weak volume, remains outside this non-locking guarantee.
<a id="bug-0048"></a>

- SEVERE - FIXED (2026-08-03). Publication provenance misattribution. Cancel
  after a failed UPDATE replace could claim
  `canceled-after-publish` for a foreign write made by the process that held the
  target lock during backoff; COPY had the same false-credit shape if a foreign
  destination appeared. Cause: cancellation required the target still match
  reviewed/prepared evidence before accepting an intact owned temp as proof of
  non-publication, then treated every classification failure as publication.
  Fixed by making an intact matching temp decisive negative evidence regardless
  of target drift, recording the unexpected target state in item detail,
  preferring the continuation's synchronous/cached publish evidence, and
  keeping genuinely unverified state failed under its drift/I/O reason without
  degrading recording or claiming publication.
<a id="bug-0049"></a>

- SEVERE - FIXED (2026-08-03). Cancellation post-commit settlement gap.
  Cancellation after a published byte operation
  could label COPY or UPDATE `CANCELED` even though the new target was already
  live, omit the mutation from item detail, and leave recording falsely `OK`.
  Cause: the blanket cancel unwind never consulted operation-local retry state;
  fixed by classifying prepared versus published state before temp cleanup,
  settling a published-but-unfinished operation `FAILED` with the typed
  `canceled-after-publish` reason and explicit durable-state detail, degrading
  recording, and never attaching success-only `PublishedCopyEvidence`.
<a id="bug-0050"></a>

- SEVERE - FIXED (2026-08-03). Composite cancellation settlement gap. Cancellation
  during MOVE_UPDATE's durable retry
  could report `CANCELED` after the new target published, whether the old target
  was still live or had already reached trash. Cause: cancel settlement ignored
  the composite continuation; fixed by reporting the observed `new-and-old` or
  `new-and-trash` state, settling the unfinished operation `FAILED` with
  `canceled-after-publish`, degrading recording, and leaving the next reviewed
  scan/plan to converge without rollback.
<a id="bug-0051"></a>

- MODERATE - FIXED (2026-08-03). Cancellation recovery-evidence omission. Cancellation
  after UPDATE created its durable
  backup but before replacement hid that retained old version from the canceled
  item's detail. Cause: cleanup considered only the staged temp and the blanket
  outcome carried no continuation facts; fixed by retaining the backup, removing
  only the owned temp, and reporting its path, backup method, and retained state.
  M1 still has no trash purge: reclamation remains with the deferred
  maintenance-session retention workflow, and cancellation never deletes the
  only recoverable old version.
<a id="bug-0052"></a>

- SEVERE - FIXED (2026-08-03). Pause/resume continuation loss. Pausing UPDATE after a
  backup, MOVE_UPDATE after publication, or COPY during metadata retry made
  resume reapply scan-time guards and reject NamiSync's own durable state.
  Cause: checkpoints unwound process-local retry state. Fixed by installing
  validated COPY/UPDATE/MOVE_UPDATE continuations at the first owned durable
  boundary, latching pause through settlement, and reusing staged bytes before
  raising `PauseRequested`. Cancellation remains immediate; policy `Stop`
  suppresses a latched pause and settles later operations as `policy-stop`.
<a id="bug-0053"></a>

- MODERATE - FIXED (2026-07-30). Rename-attestation policy mismatch. Pure-move
  recording within timestamp granularity. A valid MOVE could rename the
  reviewed target and then degrade recording when its timestamp differed
  exactly from the source while still
  falling within the target volume's equality granularity. Cause: the recorder
  compared a pure rename result to source-derived intended metadata before
  checking the reviewed old-target version; fixed by making
  `prior_target_expected` the complete pure MOVE/RECASE attestation while
  retaining intended-content validation for MOVE_UPDATE.
<a id="bug-0054"></a>

- SEVERE - FIXED (2026-07-30). Point-of-touch revalidation omission. Pure rename and
  directory source revalidation.
  MOVE could rename a reviewed old target after the corresponding source
  subject vanished, MKDIR could create a target for a vanished source
  directory, and MOVE/RECASE recording could bless a substituted post-rename
  target with matching size/mtime. Cause: those handlers skipped the universal
  source point-of-touch guard and accepted intended metadata without binding the
  rename result to the reviewed old target identity; fixed with source guards,
  post-rename version checks, and the same defensive recorder check.
<a id="bug-0055"></a>

- MODERATE - FIXED (2026-07-25). Managed-metadata policy drift. Post-publish
  metadata repair on volumes with
  last-access updates enabled, observing a renamed file could change its access
  time and force the otherwise conditional second metadata rewrite and flush on
  every copy. Cause: executor normalized and compared access time as managed
  metadata; fixed by removing access time from executor policy while retaining
  mtime, creation-time, and standard-attribute repair.

### M0 hardening

<a id="bug-0056"></a>

- MODERATE - FIXED (2026-07-20). Orphaned-artifact lifecycle gap. Temps left
  by killed or crashed runs accumulated permanently while preflight counted
  their bytes as reclaimable, leaking target capacity and potentially stranding
  a nearly-full sync. Cause: executor removed only the current run's exact
  per-operation temp, while every rerun has a new run id and scanner correctly
  ignores owned temps; fixed with one post-preflight, pre-copy exact-grammar
  sweep over preflight's touched target parents, excluding current-run files and
  `.synctrash`.
<a id="bug-0057"></a>

- MODERATE - FIXED (2026-07-20). Self-induced drift misclassification. Cleanup of a
  directory emptied by same-run moves or trash operations was rejected as target
  drift, preventing folder rename/removal in one run. Cause: the final guard
  compared scan-time mtime and link count that planned child removal changes;
  fixed with a cleanup matcher that validates stable metadata and treats absent
  reviewed identity as absent evidence before atomic empty-directory removal.
<a id="bug-0058"></a>

- MODERATE - FIXED (2026-07-20). Native access-right mismatch. Every Windows
  parent-directory flush failed and warned despite successful mutations. Cause:
  `CreateFileW` requested `GENERIC_READ`, while `FlushFileBuffers` requires
  write access; fixed by requesting `GENERIC_WRITE` on the existing directory
  handle.
<a id="bug-0059"></a>

- MODERATE - FIXED (2026-07-19). Retry-stage replay. A transient sharing
  violation after update backup or publish restarted against the operation's own
  mutation, causing false target drift or destination occupancy. Cause: generic
  retry assumed every operation could restart; fixed by validated continuation
  from the last durable sub-step.

## DISPATCHER AND HISTORY

### Session control

<a id="bug-0480"></a>

- MODERATE - FIXED (2026-12-24). History finalization starvation. When many
  sessions ended together, those that waited about five seconds for the shared
  History writer ended with `audit=DEGRADED` and no terminal in their History
  rows. Cause: `SerializedWriter.transact` spent its retry bound, meant for a
  busy database, on the wait for its own in-process lock, so a queue of
  healthy commits counted as contention. Fixed at the writer: the bound runs
  from the call or from the end of the last transaction that got SQLite's
  write lock, whichever is later; a turn that met only contention does not
  restart it, so a held database still fails the whole queue after one bound.
  This deliberately narrows BUG-0238 in one respect: a caller's total wait can
  exceed the bound while other turns complete. In a held burst of 124
  sessions, degraded audits went from 41 to 0 at an injected 60 ms per commit
  and from 81 to 0 at 120 ms. Residual: the dispatcher's six-second limits
  remain, so a session caught in an earlier flush can still end degraded, and
  one whose pause flush times out in a long queue keeps a paused row with no
  terminal; both report `audit=DEGRADED`. A queue longer than the
  twelve-second close makes that close report incomplete; it keeps draining
  and a retry completes.

<a id="bug-0479"></a>

- SEVERE - FIXED (2026-12-24). Shutdown scheduler exit race. When the only
  live sessions were idle paused or held ones, `shutdown` could leave one
  `CANCELING` for good and return incomplete, then and on every later call.
  Cause: it closes admission and wakes the scheduler before it cancels
  anything, and `_schedule` exited once nothing was queued and no worker was
  left, ignoring sessions that were still to be canceled. The scheduler now
  exits only when every session is also terminal, so each is settled once and
  a shutdown that expired can be retried. Reproduced at `2f28275e`: a 1 ms
  pause before the first cancel failed 20 of 20 runs, and 0 of 200 after the
  fix; without a pause it was rare. Read from source, not driven in the
  desktop: closing waited its full budget, Retry could not succeed, the
  process had to be ended from outside, and the paused run's History row
  stayed incomplete. Custody was released and nothing reported false success.

<a id="bug-0322"></a>

- MODERATE - FIXED (2026-11-27). Resume cancel-reset race. A Stop accepted
  while a pausable run was `PAUSING` only set the cancel request; the session
  became `CANCELING` when its paused worker retired, after `PAUSED` was
  published. A single resume, or Resume all, in that window reset the request
  and returned the session to `PENDING`, so it ran on from its continuation
  although the Stop had been accepted. Cause: the user-release predicate
  checked only `PAUSED` and ignored an accepted cancel. Fixed in M2-A5 by
  making that shared predicate refuse a session whose cancel is requested
  (single resume answers `ILLEGAL_STATE`, Resume all counts it nowhere);
  failing-first regressions gate the paused worker's retirement for both.

<a id="bug-0323"></a>

- SEVERE - FIXED (2026-11-27). Resumed pre-run disposition
  misclassification. A sync run that copied a file, was paused during
  verification and was then resumed, by single resume or Resume all, ended
  `FAILED+UNRUN` when its custody reacquisition or continuation `open`
  failed, so the desktop said execution did not start although the target
  had changed; the ledger run stayed unfinished. Cause: both pre-run failure
  paths in the dispatcher worker hard-coded `UNRUN` instead of deriving it from
  the session's start time, as the worker-start failure path already did.
  Older than M2-A5, which made it reachable from Resume all; found by
  independent review with a real copy and an injected reacquisition failure.
  Fixed by deriving both from the start time (`RAN` once the session has
  run); a failing-first regression covers custody and `open` through single
  resume and Resume all.

<a id="bug-0324"></a>

- MINOR - FIXED (2026-11-27). Bulk pause snapshot race. While Pause all
  waited for an earlier running session's publication lock, a later session
  that was pending at its snapshot could take its own lock and start, so it
  was counted as still running instead of held; a scan the user meant to hold
  kept running. Cause: bulk control took publication locks strictly in
  admission order, so a pending session's lock was still free while the call
  waited. Fixed by serializing bulk calls and taking pending sessions' locks
  first; a failing-first regression contends an earlier session's lock while a
  later pending session opens. A session admitted during the call is still not
  acted on, by the point-in-time rule.

<a id="bug-0327"></a>

- MODERATE - FIXED (2026-11-28). Resumed pre-run failure work loss. A sync
  run that copied a 26-byte file, was paused during Verify and failed custody
  reacquisition after Resume ended `FAILED+RAN`, but History recorded 0/0
  bytes and no phases, the ledger run stayed unfinished and the runtime kept
  its start token; the target bytes were intact. Cause: the invariant that a
  started session's failed settlement accounts for its whole continuation
  belongs to the dispatcher–workflow settlement seam, and that seam had no
  hook for a custody, `open` or worker-start failure. Fixed there by an
  optional `settle_failed` callback that reuses the workflow's resume-preflight
  settlement, begun only once the attempt is marked settling, so Pause all
  leaves it alone. A second re-review found two facets still open: a ledger
  refusing the settlement's finish read recording `ok`, because the callback
  skipped the projection that attaches the execution set's witnesses, and a
  1025-byte failure message skipped settlement, because eligibility keyed on
  the bounded diagnostic. Both now follow the ordinary projection and the
  `FAILED` result; an omitted diagnostic is passed as `None` and counted once.
  Cancel and integrity settlements already carried their witnesses. Two A5
  residuals remain. Core collapses an unexplained `DEGRADED` claim to `ok`.
  After a guard-refused finish, the final projection overwrites the recovered
  issues; that needs a finisher that alters the execution set, which no
  production path has.

<a id="bug-0328"></a>

- MINOR - FIXED (2026-11-28). Bulk pause moment split. While Pause all
  waited on a running session's publication lock, a held execution was
  resumed and a new scan admitted; Pause all re-held the execution and left
  the scan queued, a result no single moment explains. Cause: the call fixed
  its membership at its first snapshot but read each session's state only
  after taking its lock. Found by independent re-review of the BUG-0324 fix.
  Fixed by taking the locks of every nonterminal session, including those
  admitted while it waits, and reading and acting on all of them in one
  section once none is missing; a failing-first regression repeats the race.

### M1 Hardening

<a id="bug-0060"></a>

- MODERATE - FIXED (2026-08-27). Pre-run exception closure retention. Lock
  acquisition, continuation open, and canceled-session settlement passed a raw
  collaborator exception through a nested runner callback, keeping its
  traceback, cause, context, and attached graph live through terminal storage.
  Cause: exception containment was reused as delayed projection across the
  dispatcher-to-runner call boundary. Fixed by projecting bounded terminal or
  control truth first, retiring both primary and diagnostic exceptions, and
  passing only the fixed value into the runner. Process-fatal propagation and
  retry semantics are unchanged; hostile-rendering and weak-reference
  regressions cover all three admitted failure seams.
<a id="bug-0061"></a>

- MODERATE - FIXED (2026-08-27). Worker retirement ownership gap. Terminal
  publication and retirement handoff could expose a session as closable while
  its exact worker, invocation frame, or exception hook was still live. Cause:
  `_worker_done` removed the attempt before the thread exited. Fixed by keeping
  the current-generation fence and thread registration through actual death,
  reaping only started marked attempts, and making close join the exact worker
  outside dispatcher locks under its existing bounded deadline. Timeout and
  self-close leave all cleanup ownership retryable; failing-first regressions
  cover ordinary exit, exception-hook exit, successor fencing, and shutdown.
<a id="bug-0062"></a>

- MODERATE - FIXED (2026-08-27). Audit factory exception retention. A failed
  observer factory kept its original exception, traceback, and any attached
  private graph in the degraded observer for the session lifetime. Cause: the
  sentinel stored the caught exception only to chain later fixed failures.
  Fixed by discarding it at the boundary and raising fresh fixed errors from no
  cause, while preserving degraded audit and failed-prefix behavior. A weak-
  reference regression proves the factory graph retires during the live run.
<a id="bug-0063"></a>

- MODERATE - FIXED (2026-08-27). Exception graph retention. Contained
  store-write and custody-release failures could retain earlier session,
  continuation, or result graphs after close, accumulating across sessions.
  Cause: two dispatcher-lifetime lists kept original exceptions and their
  traceback, cause, context, and custom attributes without any consumer.
  Fixed by retaining only separate sticky failure flags, preserving the
  existing store fallback, resource-release ordering, and terminal truth.
  Failing-first weak-reference regressions cover both dependency boundaries
  through real admission, session close, and shutdown. This does not claim
  whole-process erasure or close the complete task-retention gate.
<a id="bug-0064"></a>

- MODERATE - FIXED (2026-08-26). Live/store record aliasing. A store accepting
  admission but rejecting later updates retained the original continuation,
  including execution attestations, after successful terminal live scrubbing.
  Cause: the persistence boundary accepted the same payload-bearing type as
  the live session table. Fixed by explicitly projecting every store write to
  a separate frozen metadata/result type with no continuation field or live-
  record reference, and rejecting live records in the in-memory store. Current-
  process pause/resume and full terminal result axes remain intact. Terminal
  live scrubbing stays required; this does not erase other live references or
  turn metadata persistence into restart recovery.
<a id="bug-0065"></a>

- MINOR - FIXED (2026-08-19). Audit-barrier observation race. The paused-
  verification integration regression could read retained history before its
  `PAUSED` event reached the durable-audit attempt, intermittently producing a
  missing-run failure although dispatcher and history behavior were correct.
  Cause: the test synchronized on direct session state, which intentionally may
  lead live event and audit publication, then treated that observation as an
  audit-read barrier. Fixed by subscribing after submit and waiting for live
  `StateChanged(PAUSED)` before reading history; production ordering is
  unchanged.
<a id="bug-0066"></a>

- MODERATE - FIXED (2026-08-08). Observer failure-domain poisoning. One
  oversized valid event or exact repeated item could make the observer reject
  its whole window, permanently discard every later event, and omit terminal
  history. Cause: all admission/storage exceptions shared one poison flag and
  item identity had only a table-wide uniqueness failure. Fixed at reset-only
  history v5 with authenticated recorded/duplicate/rejected receipts,
  non-counting semantic duplicates, bounded hash-only oversize rejection,
  explicit degraded-but-accepting pump state, and bounded BUSY/LOCKED replay
  reads. Receipt metadata/order, immutable item projections, rolling summary
  state, and terminal truth are hash-bound; oversized items keep bounded
  identity/semantic hashes so changed reuse remains fail-stop. Strict
  `WITHOUT ROWID` receipt storage, append/finality guards, and physical-tail
  checks prevent replacement, reopening, or unauthenticated summary rows.
<a id="bug-0067"></a>

- SEVERE - FIXED (2026-08-08). Worker-generation ABA race. Canceling a session
  after scheduler dequeue but before RUNNING could launch a second worker; the
  losing worker could then settle twice or release the successor's reservation
  and lease. Resume had the same identity-free cleanup boundary. Cause: workers,
  reservations, and leases were keyed only by session id. Fixed with one
  process-local generation owner per session, generation-keyed custody, strict
  stale-callback rejection, serialized retirement handoff, and shutdown that
  reports terminal-but-not-retired attempts as unfinished.
<a id="bug-0068"></a>

- MODERATE - FIXED (2026-08-06). Sparse-sequence pagination assumption. Event-page
  repair rejected two valid recovery
  states: a live subscriber cursor ahead of the last committed history window,
  and a caller-supplied inclusive watermark that landed on an omitted lossy
  `Progress` sequence. The first stopped catch-up before durability could
  advance; the second mislabeled a sparse reliable-event interval as history
  corruption. Cause: one dense-page helper treated the watermark as a required
  row and the initial validator required every cursor to be at or below current
  durability. Fixed with the specified empty terminal page for fresh live-ahead
  traversal, sparse fixed bounds, indexed verification of the official durable
  maximum on every request, and a raw `limit + 1` lookahead that decodes only
  the requested rows.
<a id="bug-0069"></a>

- MODERATE - FIXED (2026-08-06). Close-state conflation. A terminal close
  that timed out before it
  acquired the hub publication gate left the session in `_closing`, so attach
  reported a nonexistent session even though its replay and subscriptions were
  still intact. The same state was truthful after subscriptions had already
  been detached, but the boolean hub result could not distinguish those stages.
  Fixed with explicit complete/publication-timeout/audit-cleanup-pending
  outcomes: ordinary close releases only a reversible pre-gate claim, shutdown
  keeps its global claim, irreversible cleanup and store-drop failures retain
  ownership for retry, and attach reports typed `SessionCleanupPending` rather
  than `SessionNotFound`.
<a id="bug-0070"></a>

- MODERATE - FIXED (2026-08-05). Gap-reservation capacity off-by-one.
  Subscribing to a hub whose retained replay was
  longer than one subscriber's bound produced a stream holding
  `subscriber_capacity + 1` envelopes, so the next reliable event ejected a
  consumer that had not been given a chance to drain. Cause: the truncation
  branch reserved a slot for the leading `Gap` only when a gap was already
  needed before truncating, not when truncation itself created it. Production
  sizing (128-event replay, 64-event subscriber bound) reaches this on any
  session that has emitted more events than the subscriber bound. Fixed by
  recomputing the allowance once truncation forces the gap; a regression pins
  the initial buffer at the bound.
<a id="bug-0071"></a>

- MODERATE - FIXED (2026-08-05). Broken-worker queue retention. A broken audit
  prefix stopped the pump without
  draining its bounded command queue. Each degraded terminal hub could therefore
  retain a full queue of large reliable envelopes; a timed-out flush that later
  succeeded could instead leave the degraded pump alive and idle forever. Fixed
  with an atomic queue-admission/close gate, pre-cleanup command draining with
  waiter completion and balanced task accounting, and a post-flush broken-prefix
  check plus a best-effort stop wakeup for the timeout-boundary race.
  Full-capacity blocking-cleanup, idle-wakeup, and late-flush regressions cover
  these exits.
<a id="bug-0072"></a>

- MODERATE - FIXED (2026-08-05). Premature cleanup-ownership release. Explicit close
  could discard the terminal
  session record, store row, hub owner, and cleanup lock before audit-observer
  cleanup finished, then ignore the hub timeout; shutdown could consequently
  report complete while the only cleanup worker was still blocked. A concurrent
  close could also remove a hub between shutdown's record and hub snapshots.
  Fixed by serializing close/shutdown per session, closing the hub before
  ownership removal, retaining timed-out cleanup for retry, and snapshotting
  hub/lock pairs under the dispatcher condition.
<a id="bug-0073"></a>

- MODERATE - FIXED (2026-08-05). Shutdown-deadline budget split. Shutdown's shared
  deadline stopped at the
  session publication gate: cancellation could persist `CANCELING` and then
  wait the full audit-offer timeout for a hub lock held by another reliable
  event, while hub cleanup itself waited without a bound for that same lock.
  Closed hubs also retained their replay tail. Fixed by reserving the hub
  within the remaining shutdown deadline before changing lifecycle state,
  using a nonblocking audit offer for the paired cancellation event, spending
  one close deadline across hub-lock and observer cleanup, and clearing replay
  with subscribers under the hub lock. Blocked-offer, lock-deadline, and
  replay-cleanup regressions cover the boundary.
<a id="bug-0074"></a>

- MODERATE - FIXED (2026-08-05). Concurrent commit-time regression. Concurrent
  history observers could advance the
  committed sequence while regressing `last_committed_at`. Cause: commit time
  was sampled before serialized writer ownership, and wall-clock rollback was
  accepted verbatim; the first commit could also precede its RUNNING event.
  Fixed by sampling inside the owned transaction and clamping the logical commit
  timestamp to prior durability, admission, and actual start; tail finalization
  uses that same effective time.
<a id="bug-0075"></a>

- MODERATE - FIXED (2026-08-05). Nullable lifecycle-timestamp conflation.
  Finalized queued cancellations fabricated an
  execution start at admission time even though their disposition was `UNRUN`.
  Cause: finalization replaced a missing observed start with `created_at`, and
  the v4 terminal constraint required every final row to have `started_at`.
  Fixed by retaining the nullable actual-start field, checking an unstarted
  terminal end against `created_at`, and returning an exact reopened terminal
  replay before validating any newly sampled end time. Queued cancellation and
  regressed-clock replay are both covered.
<a id="bug-0076"></a>

- MODERATE - FIXED (2026-08-05). Unbounded-cardinality aggregation. Fixed-query
  history summaries could still
  allocate one Python aggregate object for every distinct free-form item kind
  and reason, so a valid run could defeat the readback memory bound without
  decoding event JSON. Cause: the third summary query grouped all projection
  strings. Fixed with one conditional aggregate fact object per selected run;
  workflows supply finite selection/no-op predicates and retain classification
  policy while SQL returns only bounded primitive counts.
<a id="bug-0077"></a>

- SEVERE - FIXED (2026-08-05). Unbounded preterminal buffering. History claimed
  a bounded crash window while
  retaining every reliable-event hash and result item until terminal
  finalization. A long run or paused process therefore had unbounded history
  memory and could lose its entire audit on a crash, leaving no durable prefix
  for UI recovery. Cause: the bounded dispatcher queue limited delivery
  pressure, not observer retention or transaction scope. Fixed by history v4's
  append-only reliable-event journal, 256-event/1-MiB/one-second windows,
  pause/close/finalization flushes, rolling hashes/counts and watermarks, and
  explicit `incomplete` restart views. Oversized events and failed windows
  degrade audit without changing domain or ledger truth.
<a id="bug-0078"></a>

- MODERATE - FIXED (2026-08-05). Post-materialization read amplification. History
  readback was bounded only after
  materialization. `list_recent()` invoked the full-run getter once per run,
  and that getter selected and decoded every item, making a 50-run summary an
  N+1 query path with work and memory proportional to all selected detail.
  Fixed with fixed-query-count primitive summaries, shared live/retained fact
  classification, 1..256-row keyset item/event pages under captured durable
  watermarks, and streamed CLI detail. The unbounded full-run API was removed.
<a id="bug-0079"></a>

- MODERATE - FIXED (2026-08-04). Close-deadline budget split. Audit-pump close
  could spend the complete
  caller timeout waiting to enqueue its stop command and then spend the complete
  timeout again joining the worker, so the advertised shutdown allowance was
  not an end-to-end bound. Cause: queue and thread APIs each received the
  original duration. Fixed with one monotonic close deadline and recomputed
  remaining time for enqueue and join.
<a id="bug-0080"></a>

- MODERATE - FIXED (2026-08-04). Quadratic sequence tracking. History event
  admission recalculated `max(event_hashes)` for every new reliable envelope,
  making a large result stream quadratic before finalization and increasing
  audit-backpressure risk.
  Cause: the duplicate hash map was also used as an ordered-sequence index.
  Fixed by retaining one highest-accepted-sequence scalar while preserving exact
  duplicate idempotency and conflicting/out-of-order rejection.
<a id="bug-0081"></a>

- MODERATE - FIXED (2026-08-03). Cross-axis timeout coupling. Audit backpressure
  coupled to finalization.
  One `audit_timeout` fed three unrelated bounds — the finalization cutoff, the
  per-envelope `offer` enqueue wait, and hub close — so deriving a longer
  finalization cutoff from the writer's retry bound silently multiplied how
  long a wedged audit writer could stall the emitting workflow thread with a
  full queue, freezing live progress. Cause: producer backpressure and durable
  finalization were treated as one knob although only finalization must outlast
  a writer retry. Fixed with an independent `audit_offer_timeout` on
  `Dispatcher`/`EventHub`, a service constant that must not scale with the
  history writer, and a regression that emits under a long finalization cutoff
  and asserts the producer still degrades promptly.
<a id="bug-0082"></a>

- MODERATE - FIXED (2026-08-03). Cross-axis retry-budget coupling. Shutdown allowance was
  visibly long: deriving
  every audit bound from the generic ten-second serialized-writer retry made
  worst-case service close twenty-two seconds, long enough to read as an
  unresponsive window once Stage 6 calls it during teardown. Cause: history
  finalization reused the ledger's retry bound although it is an independently
  degradable axis whose exhaustion costs one audit row rather than filesystem
  or integrity truth. Fixed by giving history its own five-second retry bound,
  which carries the derived cutoff to six seconds and service close to twelve,
  with tests pinning both the ordering and a shutdown ceiling.
<a id="bug-0083"></a>

- MODERATE - FIXED (2026-08-02). Finalization deadline race. A finalization
  that committed after its audit acknowledgement deadline delivered
  `audit=degraded` but retained `audit=ok`. Cause: the observer persisted a
  provisional result before the pump knew who owned the deadline. Fixed with an
  atomic finalization decision latch: an expired caller wins degraded truth, or
  a pump owner determines the final result. The immutable payload and its
  existing transaction now persist the decided audit axis; derived writer,
  audit, and close bounds are regression-tested in order.
<a id="bug-0084"></a>

- SEVERE - FIXED (2026-07-30). Pre-invocation cancellation settlement gap. Canceling a
  paused execution just after resume published RUNNING but before
  `invocation.run()` produced a generic canceled terminal while leaving runtime
  custody and the ledger run unfinished. Cause: the dispatcher's initial
  checkpoint bypassed the registration-owned cancellation settlement for an
  already-started attempt; fixed by routing that race through the retained
  payload settlement before terminal publication.
<a id="bug-0085"></a>

- SEVERE - FIXED (2026-07-30). Independent-axis construction coupling. A corrupt
  or unwritable history database raised from the observer factory before the
  session was admitted, preventing filesystem and ledger work even though
  history is an independent axis. Cause: admission isolated observer delivery
  failures but not factory/open failures; fixed with a degraded-audit sentinel
  that preserves admission and yields `audit=degraded`.
<a id="bug-0086"></a>

- MODERATE - FIXED (2026-07-30). State/event publication race. A delayed
  `StateChanged(PAUSING)` publication could be overtaken by persisted
  `PAUSED`, leaving existing and late subscribers with a regressed current
  state. Cause: record transitions were locked but their reliable events were
  emitted after releasing the transition lock; fixed with a per-session
  publication gate spanning each transition and matching state event.
<a id="bug-0087"></a>

- MODERATE - FIXED (2026-07-30). Subscribe/close registration race. Subscription
  could capture a terminal session hub, lose a race with explicit close, and
  then append a stream to the already-closed hub; after replay drained, the
  stream never closed. Cause: hub lookup and subscription registration were
  separate critical sections; fixed by registering under the dispatcher
  condition so either subscribe or terminal close wins completely.

### History item paging

<a id="bug-0459"></a>

- MODERATE - FIXED (2026-12-23). Item position conflation. Restoring an
  unpruned History backup while a pruned run was being read left the
  reader's place valid but renumbered the items under it. `verify --run`
  could then select fewer files than the run copied without a refusal, and
  the History page and `namisync history RUN` could show one item twice and
  never show another. The stored records were intact. Cause: pruning
  (M2-B3c) made positions count held items, while the History reader still
  treated a count that fits as proof of the same items. The reader now
  requires a run's removed item count with every later page and refuses a
  different one; all four item readers pass it. Event pages keep their
  original sequence numbers and are not affected. Found by a review of B3 as
  a whole.

## INTERFACES

### History

<a id="bug-0544"></a>

- MINOR - FIXED (2027-01-01). Automatic pruning feedback loss. Leaving
  before the reply could hide a failure to enable automatic pruning.
  The removal counts remained visible, but reading the retention
  fields on return cleared the separate warning. The Data view now keeps
  both parts of the outcome together on the originating page. The automatic
  pruning probe switches pages before the reply and checks both messages
  on return, alongside refusal and manual pruning cases.

<a id="bug-0497"></a>

- MINOR - FIXED (2026-12-28). History capacity refusal retention. Open in
  Setup still reported a full rail after a slot was freed, although the
  next press worked. History kept the message in `opening` and published
  changes only when its Back task disappeared. `tasksChanged` now publishes
  the ordinary retry message when the existing capacity cause lapses.
  The History probe exercises both states without another run read.

<a id="bug-0435"></a>

- MINOR - FIXED (2026-12-19). History timestamp conflation. A refused run
  could show "Execution did not start" beside a start time. History and Open
  in Setup labeled the creation time used for sorting as a start even when
  the run had none. The list now heads the column Time. Its tooltip and
  accessible name, run detail and Setup share the distinction between
  creation and start. The History probe covers a refusal with no start.

### Single-instance activation

<a id="bug-0361"></a>

- MINOR - FIXED (2026-12-19). Activation window-state override. Launching
  NamiSync again while its window was maximized returned that window to its
  restored size instead of only bringing it forward; a minimized window came
  back correctly. Cause: `acquire_desktop_instance` always called
  `restore_window`, which sends `SW_RESTORE` whatever the window's state
  (`host.py`). Found by the M2-B1 checkpoint review; present at `28c302a4`,
  before M2-B1, which restores the right size under either frame. Only a
  minimized window is restored now; any other is only brought forward
  (`aa40affc`).

<a id="bug-0362"></a>

- MINOR - FIXED (2026-12-28). Activation refusal guidance omission. A
  second launch that failed to activate the holder gave no next step.
  Cause: only the startup wait had recovery advice. The host now suggests
  switching with Alt+Tab after a foreground refusal, closing NamiSync
  normally after failed authentication and retrying after other errors.
  Tests cover all three without changing ownership or activation.

### Review read and action flows

<a id="bug-0536"></a>

- MODERATE - FIXED (2026-12-30). Comparison search draft overwrite race.
  After a window read failed, pressing Retry and submitting `photo`
  during reopening left matching rows under a blank field with Clear
  hidden. Reproduced with the Comparison JavaScript fixture. Cause:
  Comparison restored the earlier query while a newer search waited
  to run. The open reply now restores the field and Clear only when
  no search is queued or waiting for its timer. Checked submission,
  newer typing, Clear and a fresh visit. Compare Inventory
  [BUG-0346](#bug-0346).

<a id="bug-0532"></a>

- MINOR - FIXED (2026-12-28). Storage coverage conflation. A readable
  parent with an inaccessible child showed a measured total beside
  “Unreadable”. The page treated propagated gaps as a failure to list the
  parent. It now labels measured totals Partial, identifies deliberately
  skipped folders and reserves Unreadable for a failed folder listing.
  Scanner and workflow tests distinguish a denied folder from a junction
  and check parent totals. Page tests also check the separate listing limit.

<a id="bug-0519"></a>

- MINOR - FIXED (2026-12-27). Adoption eligibility conflation. Adopt
  checksums reported "No matching files" for identical recorded folders
  with no checksums, even after Baseline until Rescan. Cause: the dialog
  treated zero eligible files as proof of a metadata difference. The
  workflow now explains an empty review within the selected folder or
  comparison. The dialog distinguishes no match, a stale comparison,
  missing, existing or unusable checksums and mixed cases. Bridge tests
  check scoped results and eligibility after Rescan.

<a id="bug-0518"></a>

- MODERATE - FIXED (2026-12-27). Adoption refusal conflation. A ledger
  maintenance hold hid the reason review failed and left the page reporting
  an unknown outcome for a refused write. Cause: the bridge lost the
  distinction between refusals before commit and a lost receipt. The
  workflow now reports maintenance on both paths and distinguishes a
  failed write before commit. Bridge tests check absent, failed and
  unfinished History runs for maintenance, rollback and a lost commit
  result respectively. The last stays unknown. No token can be reused.

<a id="bug-0517"></a>

- MODERATE - FIXED (2026-12-27). Storage listing failure conflation.
  A file named `nul` or a delayed read made a readable folder appear
  missing and disabled Compare folder. The scanner merged unsupported
  names and metadata gaps. The workflow and host treated those gaps,
  both timeouts and busy workers as folder failures. The focused listing
  now carries its cause to the page. Retry checks the current revision
  and rereads only that folder. Compare folder remains available after a
  timeout. Checked missing folders, both deadlines, worker saturation,
  discarded partial rankings and preservation of scan totals and navigation.

<a id="bug-0515"></a>

- MODERATE - FIXED (2026-12-27). Scan replacement wait race.
  On a held Browse scan, submit another scan while Cancel is awaiting
  a refusal or task updates are unavailable. The draft locked and Close
  waited for a replacement that could not proceed until the user returned
  to the running task. Cause: Browse treated a skipped cancellation as
  a request in progress. Browse now checks the session's control state
  before submitting, keeps edits available and waits for release after a
  confirmed stop. Checked Compare, Scan, drive selection and Rescan.
  Sync and Integrity use separate restart controls.

<a id="bug-0498"></a>

- MINOR - FIXED (2026-12-28). Rail plan retry misdirection. When the first
  Plan read failed, a task left on Integrity directed the user to select the
  task or use Reload view there. Both read Inventory. `taskErrorText` ignored
  the visible pane. It now uses the same Plan visibility check as the review
  reader and directs the user to Sync on the separate Integrity page. The
  rail probe checks selected and unselected cards and linked verification.

<a id="bug-0477"></a>

- MINOR - FIXED (2026-12-28). Missing-plan refusal misclassification.
  A released planning session could be mistaken for a saved plan.
  Both Open and Execute then failed with `internal_error`. The registry
  now requires completed planning before a first review, preserving
  retained execution views. Direct bridge checks exercise both commands
  after cancellation and failure and confirm the task list stays intact.

<a id="bug-0476"></a>

- MINOR - OPEN (2026-12-24). Raw refusal text after a refused resume. A paused
  execution whose resume is refused at its preflight, for example because the
  target folder is gone, ends failed and shows the host's error as it is
  ("ExecutionResumePreflightRefused: ... root_unavailable ...") in Details and
  the rail tooltip. A refusal at first start has plain sentences
  (`PREFLIGHT_REFUSALS`, `causes.js`). Cause: the resume refusal ends the run
  as an error rather than a refusal, and no cause maps that error to those
  sentences. Display only: the run ends truthfully and its actions stay usable.
  It predates M2-B9d; BUG-0475 is the same gap on the Integrity page.

<a id="bug-0475"></a>

- MINOR - OPEN (2026-12-23). Raw refusal text on the Integrity page. A Verify,
  Baseline or Rebaseline refused because its folder or volume is gone shows the
  host's error as it is, for example "VolumeResolution: root_missing: configured
  root no longer exists", after "Showing the previous published scan." Cause: the
  page passes the terminal error through and no cause maps these resolver
  refusals to a plain sentence. Sync tasks showed it before M2-B9c, which made
  Inventory tasks show it too in place of a "reconnect its drive" sentence that
  came with a view that could not be reopened. The text is true and the page's
  actions stay usable. Filed by user decision (2026-12-23) as almost cosmetic.

<a id="bug-0336"></a>

- MODERATE - FIXED (2026-12-06). Unsettled review action retirement. Reload
  view pressed while a Plan selection change, view change, move-destination
  reveal or Plan again was pending left that review stuck: the pending reply
  matched no action and was dropped, its marker stayed, and every later
  gesture did nothing. Cause: several callers renewed the review action
  directly and none settled what it retired. `renewReviewAction` is now the
  only renewer. It retires a pending view change with its notices and marks a
  Plan view unconfirmed for recovery, lets a selection or Plan again settle
  under its own action unless a Close or Inventory load retires it, keeps
  held states and does not renew an unclassified pending value. Static checks
  pin the renew sites and classify every pending value by name.

<a id="bug-0337"></a>

- MODERATE - FIXED (2026-12-05). Review read demand loss. A Reload view,
  recovery or invalidation asked while a review load ran, or stopped by a
  pending Close, was dropped, leaving the review stale until another gesture.
  Plan replies that landed under a pending Close were applied where
  Inventory's retired, and an Inventory overlay refresh retired by navigation
  never ran again. Cause: each reader guarded itself and discarded demand it
  could not serve. One review read owner (`requestReviewRead`) remembers a
  request by its strongest reason and serves it once when the load or Close
  ends and the task remains; a retired overlay refresh rereads on return. A
  failed Plan load reports once and no longer forces a second load.

<a id="bug-0338"></a>

- MODERATE - FIXED (2026-12-05; retry on selection 2026-12-06). Review
  failure state split. Plan and Inventory answered the same failed read
  differently. A failed view change showed "View response unavailable" at
  once on Inventory and beside a forced reload on Plan; a failed load could
  show two messages; a stored failure was retried by every background task
  refresh; and a first Plan read failing under Settings stored a failure that
  Inventory did not. Cause: each surface kept its own failure state and retry
  rule. Both now reload once by themselves after a failed view change, show
  one message with Reload view beside a retained review, count a stored
  failure only for its session, and retry on return, on Reload view or when
  the task is selected. During this work the rail briefly told the user to
  select a task whose Inventory read selecting would not retry; fixed before
  the checkpoint closed. The remaining uncertain case is in M2_PLAN's Unowned.

<a id="bug-0339"></a>

- MODERATE - FIXED (2026-12-05). Close hold derivation split. After a Close
  that ended with a checkable or fixed outcome, returning to an Inventory
  review dropped its pending close, so a view change or integrity start could
  be sent while the Close outcome was unresolved. Plan re-derived the hold on
  its return read. Cause: a regression from moving review reads to one owner,
  which kept the re-derivation on Plan's path only; the whole-checkpoint
  review found it before the checkpoint closed. Both surfaces now ask one
  `closeHoldsReview` check.

### Task capacity

<a id="bug-0340"></a>

- MODERATE - FIXED (2026-12-02). Start and inventory capacity conflation.
  Inventory Refresh, integrity checks and visibility changes were refused
  once about 24 sync tasks had run, though few inventory commands were held.
  Cause: task start and execution replay entries, two per executed task,
  shared the 48-entry response capacity with task-owned inventory commands.
  Starts and executions now hold their own entries, at most two per task
  under the task bound, through the existing one-session guards in the
  lifecycle and adapter; the 48-entry capacity counts only Refresh, integrity
  and visibility. Its refusal had said only to close a task; it now names the
  tasks where Refresh, Verify, Baseline, Acknowledge or Restore was used.

<a id="bug-0341"></a>

- MINOR - FIXED (2026-12-02). Full-rail notice retention. "All 128 task slots
  are in use" stayed after a slot had freed: on New task, on a task's form and
  review message after a refused Plan again, and as a refused batch row's
  detail. A refusal delivered after another task's close also set it at 127
  tasks. Cause: each place copied the refusal text into its own field and no
  event cleared it. The first fix cleared one place and its review found the
  other three, a recurrence pause. By user decision the renderer keeps one
  full-rail state that every `task_capacity` refusal sets; a completed close,
  a task dropped by refresh, or a definite success or other failure of a
  slot-taking start clears it. Since M2-A13b each place reads the notice from
  that one fact at render time.

### Live execution rendering

<a id="bug-0499"></a>

- MINOR - FIXED (2026-12-28). Rail progress paint suppression. Active
  cards stalled while Settings, History, Locations, Database or a draft
  was visible. Cause: ordinary progress relied on the hidden review's
  suspended timer. The shell now shares one 250 ms rail paint across
  those cards. Navigation and terminal renders absorb the pending paint.
  A shell probe checks the latest count on each page without review reads.

<a id="bug-0434"></a>

- MINOR - OPEN (2026-12-18). Small-file time remaining projection. On an
  integrity run over many small files, the integrity card and rail read "99% ·
  1 second remaining" for about 10 s, then climbed to "1 minute 33 seconds
  remaining" halfway through the items (20,004 files; 3,003 files held "100% ·
  1 second" for about 6 s). Found by M2-B7's checkpoint review in a real
  process. Cause: the task presentation reducer derives percent, rate and
  time remaining from bytes, so per-file cost that does not scale with size
  is invisible to the estimate; M2-B7 O1 brought these facts to the
  integrity surfaces. No mutation or evidence consequence.

<a id="bug-0342"></a>

- MODERATE - FIXED (2026-12-03). Execution acceptance projection split. When
  the review read after an accepted Execute failed, the Plan page kept the
  pre-execution summary with Execute and the selection checkboxes enabled.
  The registry refused a second Execute without effect, but the page said the
  execution did not start and the card read "Error" while the execution ran;
  a checkbox click showed a false "Selection response was refused". Cause:
  acceptance was recorded on the task while the controls read the shown
  review summary. The first fix covered Execute and its review found the
  selection controls, a recurrence pause. Both writers of the acceptance now
  mark the shown summary committed, the page offers Reload view, and the card
  keeps the execution's status.

<a id="bug-0343"></a>

- MINOR - FIXED (2026-12-02). Control request text retention. Plan's
  "… requested…" text outlived its request. When the lifecycle update arrived
  before the accepted reply, Pause or Resume text stayed until the next
  lifecycle change and Cancel text for the rest of the run; an independent
  Cancel's stayed in either order. Cause: a lifecycle update cleared only an
  attempt already accepted, so a later acceptance named a request the
  lifecycle had passed. The update now marks a retained attempt superseded,
  and a superseded acceptance shows no request text.

<a id="bug-0344"></a>

- MINOR - FIXED (2026-12-02). Refused-scan direction suppression. For a
  refused scan, Inventory's page showed only "Inventory view unavailable."
  and not the direction to Refresh inventory. Cause: a load error's direction
  printed only while Reload view was usable, but a refused scan offers Refresh
  inventory instead. The direction now prints while the control it names is
  usable.

<a id="bug-0334"></a>

- MODERATE - FIXED (2026-11-30). Control observation gap. Verify retained
  enabled Pause and Cancel after its drain stopped, and Pause reached the
  dispatcher before recovery. Desktop control eligibility now requires a
  current observation as well as the server capability. Per-session bridge
  admission rejects suspended and recovering observations. A healthy sibling
  can still enable a global rail action under the existing bulk contract.

<a id="bug-0335"></a>

- MODERATE - FIXED (2026-11-30). Review lifecycle projection mismatch. A
  completed Plan kept animating while its final record was outstanding. A
  paused Verify could still read in progress in the rail, and a directory-only
  execution could claim an Inventory scan completed and direct the user to
  select a file where none was selectable. Rail and page now project the
  observed lifecycle and expose final results only after the record. The
  Inventory review uses the actual scan publication, file population and
  action availability for its directions.

<a id="bug-0088"></a>

- SEVERE - FIXED (2026-11-06). Render allocation amplification. A
  10,100-item Execute with automatic verification exhausted the renderer twice.
  The bridge delivers every event but publishes one snapshot per batch. The
  page repainted even when an event supplied no new snapshot, reread up to
  256 Plan rows, and rebuilt the row elements on each accepted window.
  Execution now invalidates stale reads immediately and groups ordinary
  visible updates. A background refresh of the same committed projection
  updates changed cells in place. Controls, terminal records and foreground
  navigation keep their own ordering. See [PERFORMANCE](PERFORMANCE.md)
  for the original pilot and the two workload comparisons.

### Planning refusal presentation

<a id="bug-0089"></a>

- SEVERE - FIXED (2026-11-06). Review-fact limit unit mismatch. A 100,000 × 32 B
  copy into an empty target (101,000 operations, 1,000 directories) was refused
  with `ReviewFactLimitExceeded` (plan/domain/rows, 120,000); 50,000 files
  (50,500 operations) planned. The user's stated policy is a performance
  guarantee up to 120,000 items with larger plans allowed but unguaranteed, so
  no refusal is expected here. A service replay counted 202,000 distinct
  observation subjects (101,000 per root) and 1,001 target parents. Preflight
  built the subject map, then refused on observation 120,001. Observed-world
  adoption checks both maps again. Both boundaries now admit the logical
  operation count and validate derived observations against the Plan's scope.
  The original fixture produced a saved review with every operation and an empty
  target. Evidence: `{refusal,fixed-plan}.json` in
  [EV-0013](../evidence/EV-0013/README.md).
<a id="bug-0090"></a>

- MODERATE - FIXED (2026-11-06). Review-limit refusal misclassification. When
  the plan above was refused, no plan was saved. The page still requested the
  Plan view; `open_plan_view` hit the missing plan (`KeyError` in
  `runtime.get_plan`), the bridge returned `internal_error`, and the task showed
  "Plan unavailable. Select the task to retry. Check the task settings and try
  again." Retrying cannot succeed and the limit was never named. The wire
  already carries the validated `terminal_result.review_refusal`. Terminal
  release and task selection both reached `loadPlanReview` without checking that
  fact. Release and reselection now retain the current session's specific
  refusal, retire stale reads and leave Execute disabled. Genuine read failures
  remain retryable and saved blocked plans remain reviewable. Private-desktop
  witness: [EV-0031](../evidence/EV-0031/README.md).

### Browse Setup

<a id="bug-0546"></a>

- MINOR - OPEN (2027-01-01). Saved Storage guidance misdirection.
  Reopen a saved Storage task. “Select Scan to check storage again.”
  appears inside Compare folders, one card above the Scan button.
  `setup.js` attaches the shared Browse notice to Compare even when
  the restored task gives instructions for Storage. The user must look
  elsewhere for the named control. The correct folder and Scan remain
  available. See `test_browse_reopen` and its `storage-reopened.png`.

### Setup batch recovery

<a id="bug-0420"></a>

- MODERATE - FIXED (2026-12-16). Batch recovery shadowing. A fixed unknown for an
  earlier pair disabled Check outcome on a later Create or Start. The serial batch could stall and
  block other starts. Setup now derives Check from the running row, keeping
  earlier unknowns held and observing only the submitted request.

### Setup defaults

<a id="bug-0419"></a>

- MODERATE - FIXED (2026-12-16). Filter baseline aliasing. Reopening
  Settings with clean filters made the draft share the saved filter array.
  Add or Remove then changed both. Save stayed disabled or sent only the other edits, and the next
  read dropped the filter edit. Keep the baseline independent and test
  both gestures across a second read, reopening and the exact save patch.

### Setup folder admission

<a id="bug-0522"></a>

- MODERATE - FIXED (2026-12-27). Database overlap refusal conflation.
  Inventory and Sync Plan reported an unknown outcome and asked the user to
  reopen NamiSync when a selected folder contained a live database. No
  session started. Cause: `_classify_start_failure` in `drain.py` discarded
  `DatabaseLocationError`. The registry now preserves that refusal and the
  bridge tells the user to choose a different folder. Verified Inventory,
  both Sync roots and [recorded comparisons](#bug-0520) through the bridge.
  Unexpected errors retain their original recovery rules.

<a id="bug-0520"></a>

- MODERATE - FIXED (2026-12-27). Comparison refusal reason loss.
  Compare asked users to retry valid folders when recording would include
  a live database. A missing folder gave a generic refusal on Rescan or
  restart. Cause: comparison preparation lost the folder admission reason,
  and the registry discarded the [database refusal](#bug-0522). The workflow
  now identifies unavailable or changed folders. The bridge preserves both
  causes and offers turning off recording only for database overlap.
  The notice describes the failed attempt without increasing the largest
  fixed error response. Editing the comparison clears it on restored tasks.
  Verified first starts, Rescan with the previous result intact, edits
  after restart and a successful recording-off comparison.

<a id="bug-0496"></a>

- MINOR - FIXED (2026-12-28). Missing folder raw error exposure. A
  deleted source could show a Windows error with doubled backslashes
  in Setup. Cause: Setup displayed raw detail despite a typed missing
  state. It now asks the user to check the path or choose another folder.
  Other folder states retain their guidance. Integrity and Resume remain
  separate ([BUG-0475](#bug-0475), [BUG-0476](#bug-0476)).

<a id="bug-0490"></a>

- MODERATE - FIXED (2026-12-26). Swapped drive admission. A replacement
  drive at a checked letter could take the old choice's place at start.
  Cause: literal slots retained only the path, and Setup could replace
  checked choices on blur or batch Resume. Reproduced on simulated
  volumes. The host keeps the volume and relative folder with the choice.
  The workflow compares them at fresh admission. Add pair waits for both
  checks. A changed folder needs an explicit recheck or reselection.
  Checked blur, batch pause, both Sync roles, Inventory,
  Edit setup and preset saving with substituted drives. The CLI does
  not retain literal choices between admissions.

<a id="bug-0478"></a>

- MINOR - FIXED (2026-12-28). Filter limit refusal misclassification.
  Start and Replace leaked an option validation failure as `internal_error`.
  The service now identifies refused options during Setup preparation.
  Both commands answer `planning_refused` as Prepare does. Direct bridge
  checks cover pattern count, individual UTF-8 size and total bytes
  without starting or replacing a task. Unrelated errors still propagate.

<a id="bug-0428"></a>

- MINOR - FIXED (2026-12-28). Folder delay notice retention. A successful
  folder check could still ask the user to wait after returning from
  Settings. Cause: Setup cleared the row's pending state but left the form
  notice. Each check now retires only its own notice. Tests cover navigation
  and overlapping source and target checks.

<a id="bug-0403"></a>

- MINOR - FIXED (2026-12-16). Presets guidance outlives a folder check. Setup's
  Presets card ties its status line to the form's revision, but checking a
  folder (Enter, blur or paste in a location field) replaces the folder's
  choice without a form revision, so "Choose and check both folders first." or
  "Folder choice expired; reselect folders." stays beside folders that are now
  checked, until the next edit or action. Bumping the revision on admission
  would cancel the picker's and mount choice's own revision guards. Found at
  the M2-B13b action runner review. Save and Apply now compare the
  actual folder choices as well as the form revision. The card probe
  replaces the choice with no edit and checks that stale guidance clears.

<a id="bug-0422"></a>

- MINOR - FIXED (2026-12-17). Presets save answer over-scoping. A preset
  save confirmed after an option or folder text was edited left the name row
  open with no message, so a saved preset looked unsaved and a second Save was
  refused as a taken name. A refused or unconfirmed save said nothing if blur
  rechecked a folder meanwhile. No preset was lost or duplicated. Cause: the
  BUG-0400 and BUG-0403 repairs bound every save answer to the form revision
  and folder choices, though only an expired choice is about the choices and a
  confirmed write holds whatever is edited since. S13 superseded the initial
  exceptions. All outcomes now survive edits, folder rechecks and listing
  reads in the same editor visit, including late refusals. Apply still
  checks the original draft and folder choices before changing Setup.
  The card probe covers these races and leaving before a reply arrives.

<a id="bug-0404"></a>

- MINOR - FIXED (2026-12-16). Presets status runner gaps. After the desktop
  reports a successful save, a throwing store listener can skip the reread
  and turn the result into “These options cannot be saved.” The runner
  treats a refresh failure as a failure of the change. Reproduced with an
  injected listener fault at `52417c47`. The shared command owner now
  isolates subscribers and preserves the command result through a failed
  refresh. The card probe checks one write and the reported outcome.
  The unexplained rename refusal
  was observed on reopening the former Settings card and did not reproduce
  on switching tasks in Setup. The B13b review also demonstrated hypothetical
  status writers outside the runner, misleading local refusals and a
  constant context on edited copies. Original reproducers and replay under
  [EV-0061](../evidence/EV-0061/README.md), retained from the B13b fallback.

<a id="bug-0402"></a>

- MINOR - FIXED (2026-12-20). Batch row lapsed folder choice. A batch row
  sends the folder choice ids it captured; if one has expired or been evicted,
  the row says "That pair could not be created. Review its folders and
  settings…" rather than naming the folder to choose again, as Create does
  since M2-B19. Nothing started. Found at M2-B19's build. `pairRefusal`
  (`setup_commands.js`) now gives a queued pair Create's guidance for the same
  refusals (`a32ecc7d`).

<a id="bug-0400"></a>

- MINOR - FIXED (2026-12-16). Presets name row shared across tasks. Setup's
  Presets card is one element for every task, and its Save as preset name row
  belongs to the card, not the task: opened in task A, it stays open in task B
  with A's typed name, and a save answered late closes it there and focuses
  Save as preset in B. Nothing is saved for the wrong task, since a save names
  the folders captured at its click. The name now follows its form and
  task type. Leaving Setup retires editor effects. The card probe delays
  the answer across a task switch and a return to the same task.

<a id="bug-0401"></a>

- MINOR - CLOSED (2026-12-16). Settings preset focus after reopen. A rename or
  delete in Settings' Presets card answered after Settings was closed and
  reopened still moved focus to the row it aimed at, although its status line
  rightly said nothing. Found at M2-B13b's owner review. Closed with the card:
  M2-B13b outcome 8 moved rename and delete into Setup's edit mode, where a
  task switch or leaving edit mode drops the pending focus move.

<a id="bug-0385"></a>

- MINOR - FIXED (2026-12-14). Keyed row reorder focus loss. A keyed flat table's
  reorder, such as Recent pairs [A,B,C] to [C,B,A], moved a kept row whose index
  did not change, and moving a connected row dropped focus inside it. Cause:
  `insertBefore` of a connected element blurs it (`data_table.js`). Corrective
  change at `createFlatTable` (`51dc2f3a`): a kept row still in the root moves
  with `root.moveBefore` when the method exists, else `insertBefore`; no
  least-moves algorithm.

<a id="bug-0384"></a>

- MINOR - FIXED (2026-12-14). Recent pair select focus loss. An availability
  refresh set every Recent pair to checking and disabled the focused pair's
  select, which dropped focus to the document. Cause: `decorateRecentPair`
  disabled any non-online select (`setup.js`). Corrective change at `setup.js`
  and `app.css` (`6b20f753`): while both endpoints are checking the select is
  aria-disabled and focusable, painted and refused like disabled, and its click
  ignores an aria-disabled select; a settled unavailable pair stays disabled,
  and `chooseRecentPair` still refuses non-online pairs. Seen headed.

<a id="bug-0364"></a>

- MINOR - FIXED (2026-12-28). Path validation keyboard omission. Two
  Tabs could leave typed text unchecked. Cause: Setup skipped blur onto
  Clear and ignored blur out of Clear. Leaving either control now checks
  the path. Returning to the input and clearing the path do not submit it.

<a id="bug-0349"></a>

- MINOR - FIXED (2026-12-03). Recent pair read omission. Recent pairs and
  recent folders were read only at startup, so a sync started from another
  task did not appear in a new setup until the app restarted; Refresh only
  re-checked the availability of the pairs already listed. They are now read
  again when a new setup opens or an editable setup is selected.

<a id="bug-0091"></a>

- MINOR - FIXED (2026-11-05). In-flight validation gesture loss. Leaving a
  path textbox starts admission and immediately disables Create plan, Create
  inventory and Add pair, so a press/release spanning that transition can lose
  the action without feedback. Cause: ordinary folder checks were treated as
  action exclusions, and start admission returned no result for a running check.
  Create now retains one attempt, shows Checking folders and awaits the current
  row promise, including rechecks of an accepted path. Add pair captures its
  usual private snapshot while checking. Create batch also ignores unrelated
  editable-row checks instead of silently returning; queued inputs and saved
  approvals remain independent of that live row's admission.
  Revision, refusal, duplicate-attempt and picker/mount guards remain. Delayed
  browser probes cover shared admission and stale/refused outcomes; this does
  not establish the cause of earlier DPI-related automation failures.

### About notice packaging

<a id="bug-0092"></a>

- MINOR - FIXED (2026-10-29). Checkout-dependent byte comparison. The ordinary
  About notice test failed from fresh LF and CRLF checkouts despite passing in
  the working checkout. Cause: embedded GPL text retained CRLF while Git stored
  LICENSE as LF, and the wheel comparison normalized only its checkout operand.
  Pinning LICENSE to LF, updating its embedded text/hash and comparing raw
  decoded JavaScript bytes fixes both mismatches. Fresh checkouts in both
  autocrlf modes build and verify the wheel; third-party notice bytes are
  unchanged. No mirroring or native UI behavior changes.

### Execution row presentation

<a id="bug-0093"></a>

- MODERATE - FIXED (2026-10-16). Producer invalidation omission. Returning to
  Plan after same-task inventory work could retain a digest attributed to the
  execution even though the scan had superseded that ledger evidence. Cause:
  auxiliary release refreshed Inventory but left the cached Plan window/detail
  valid under the unchanged execution revision. Release now retires the detail
  and marks the existing window refresh dirty; returning to Plan refreshes at
  the retained offset. Ordinary composition checks current superseded evidence,
  and browser probes cover pending-detail retirement and preserved review state.
  Original execution and linked verification outcomes remain unchanged.

<a id="bug-0094"></a>

- MINOR - FIXED (2026-10-11). Outcome presentation conflation. Execution rows
  labeled actual no-ops Skipped while giving both no-ops and deselected skips
  green completion styling. Cause: color used the broad skipped result and
  text ignored its already distinct reason. Only skipped with reason noop now
  displays green Completed; other skipped results display neutral Skipped.
  Original result/reason notes and verification facts remain unchanged. Direct
  renderer regressions cover deselected no-ops and other terminal states;
  installed gallery confirms labels and colors, with execution/shell checks.

### Row context menus

<a id="bug-0514"></a>

- MINOR - FIXED (2026-12-27). Volume menu reconciliation omission.
  Open the menu on a drive while it is reading. Once the drive was
  identified, Copy path stayed visible but clicking it did nothing.
  Escape could also lose focus when Scan became disabled. Cause: the
  volume table reused the row without reconciling the menu and the menu
  kept its initial focus target. The table now reconciles after paint.
  Flat menus resolve focus on dismissal and disabled action rows can
  receive it outside the tab order. Checked flat row ID writers and the
  shared menu.
  [BUG-0383](#bug-0383) covered Plan ticks and [BUG-0388](#bug-0388)
  covered scroll dismissal.

<a id="bug-0388"></a>

- MINOR - FIXED (2026-12-14). Row menu scroll dismissal conflation. With Follow
  on during execution, each tick's Follow scroll closed an open Plan row menu
  through the menu's scroll dismiss and dropped focus to the page. Cause: the
  menu treated every scroll as the user's (`row_menu.js`). Corrective change at
  the shared menu owner (`e097560c`): a scroll is the user's only by its input,
  so a wheel outside the menu closes it with focus returned to its owner, and a
  scroll bar, touch or middle click close it as outside pointers; any other
  scroll keeps the menu open and re-places it against its anchor, pinned at the
  panel edge while the row is out of view. A menu whose anchor the page removed
  or replaced closes on the next scroll or render. Inventory's row menu and the
  baseline menu share `row_menu.js` and follow the same rule. Pre-existing;
  found by the M2-B5 checkpoint review.

<a id="bug-0383"></a>

- MINOR - FIXED (2026-12-14). Row menu currency mismatch. An open Plan row menu
  closed on every execution tick, and a menu closed by reconcile while it held
  focus left focus on the page. Cause: the menu's currency required the same
  window object, so each tick's `adoptExecutionWindow` replaced it
  (`plan_review.js`), and `row_menu.js` did not return focus when reconcile
  closed the menu. Corrective change at the page and menu owners (`dd713af2`):
  the menu holds while the row is still in `review.window` with the same
  selection, expansion and kind, and a menu closed by reconcile while focused
  returns focus to the list. Older than M2-A6b.

<a id="bug-0095"></a>

- MINOR - FIXED (2026-10-06). Gesture cancellation gap. Owned row
  context gestures can reach the WebView native menu when custom-menu
  eligibility returns early. Installed characterization also shows the Menu
  key emits a contextmenu on the newly focused custom-menu item after keyup,
  despite canceled keydown; Shift+F10 does not emit that extra event. Popup
  focus and placement remain stable, so duplicate row reopening is not
  established. Cause: cancellation covered only successful row opening,
  leaving early exits and the menu surface uncovered. Cancel before eligibility
  and on the menu surface; direct probes and installed keyboard journeys verify
  suppression with unchanged focus, placement and action scope. Release already
  disables the native menu; no command or filesystem effect is introduced.

### Inventory action targeting

<a id="bug-0465"></a>

- MINOR - OPEN (2026-12-23). Replaced ledger refusal cause omission. Two
  refusals of a sync task after `namisync restore` in another process do not
  name the restore. If its Inventory view was never opened and the restored
  ledger lacks its target, the view reads as unavailable and keeps offering
  Reload view, which cannot succeed until the target is recorded there again.
  If the restore lands between an Acknowledge's or Restore's first ledger
  comparison and its target lookup, and the target is then absent or has
  another id, the page says that the change was refused and to try again; the
  next attempt names the restore. Cause: the target is looked up by path, and
  neither lookup is given a ledger instance to compare, the first because no
  view holds one yet. Display only: no row or receipt is written. Residual of
  [BUG-0461](#bug-0461).

<a id="bug-0461"></a>

- MODERATE - FIXED (2026-12-23). Inventory view instance loss. After
  `namisync restore` in another process, Acknowledge or Restore on an open
  Inventory view changed the acknowledged state of other files' missing rows,
  also when the restore landed between two rows of one command, and reported
  them applied. Reopening the view or an item's details showed another
  folder's rows and evidence as the task's, and a kept integrity result
  appeared on the rows with the same ids. Cause: row ids are reused across a
  restore, and the view that held its ledger instance never compared it. Each
  read now compares it after reading and each row change under its own ledger
  claim; a sync task's reread takes its rows and instance in one snapshot and
  drops results of the replaced ledger. The page keeps its rows and says why.
  Real cross-process restores cover each route. Rest of
  [BUG-0460](#bug-0460).

<a id="bug-0460"></a>

- MODERATE - FIXED (2026-12-23). Remembered location instance loss. After
  `namisync restore` in another process, Refresh, Baseline or Verify on an open
  Inventory task could scan and record a different folder than the task's, and
  show that folder in it; an Inventory start could do so if the restore landed
  while it was starting. Recent pairs could show another folder's availability.
  Ledger rows still named the folder really scanned, but History could name one
  never chosen: it stored the old id with the replacement's stamp. Cause:
  location ids are reused across a restore, and Setup's choice carried the
  ledger instance its id was read from, but the Inventory and integrity
  requests, the task's view and the probe reply dropped it, so the last lookup
  took any ledger. They now carry it to that lookup and to the History stamp,
  and the run compares it again under its ledger claim before scanning. Real
  cross-process restores cover each start and the gap before the claim.
  Inventory view reads, Acknowledge and Restore followed in
  [BUG-0461](#bug-0461).

<a id="bug-0096"></a>

- MINOR - FIXED (2026-10-06). Highlight/detail target divergence. Status-card
  Refresh selected used the last activated detail row while arrow keys moved
  the visible highlight; with Details hidden, the command could refresh an
  unexpected file or folder without showing its target. The toolbar now resolves
  the tree-owned active identity against the current window and disables itself
  for absent or informational targets. Window adoption refreshes eligibility.
  Item-card Acknowledge/Restore retain their displayed item. Direct page and
  installed keyboard witnesses distinguish retained detail A from refreshed B.

### Table row presentation

<a id="bug-0458"></a>

- MODERATE - FIXED (2026-12-22). Forced-color state collision.
  Highlighted review filenames and actions disappeared into text backplates,
  and preset indicators could disappear on hover. The row styles used the
  same system highlight fill for hover, selection and active travel, with
  foregrounds that could match their backing. Review and flat action tables
  now keep the system canvas and mark states at the edges. Light and dark
  WebView2 forced-color samples covered combined states and checkbox marks.

### Review table keyboard

<a id="bug-0417"></a>

- MODERATE - FIXED (2026-12-16). Space while Down was in flight could
  refuse a highlighted selection and suggest trying again on what had
  become an unhighlighted folder. Following that advice deselected 201
  items in the B15 case. Both tables target the committed row or highlight,
  keep the clicked revisions and ask for a fresh highlight after conflict.
  The held-arrow probe exercises the real checkbox and checks one range
  request, no fallback and the authoritative repaint. If the folder was
  detached and paging it back in changed the highlight, decline Space
  before clicking the newly attached checkbox.

<a id="bug-0418"></a>

- MINOR - FIXED (2026-12-16). Plan discarded a scroll page reflecting a
  retired keyboard step when the page arrived before the step's receipt.
  The shell probe stayed at offset 96 instead of 400. Wait for the pending
  receipt and recheck read ownership. Inventory also keeps a candidate
  summary with its window until the controller admits the pair. Tests
  reverse reply order and challenge an obsolete generation.

<a id="bug-0416"></a>

- MINOR - FIXED (2026-12-16). Space paged in a detached active row and
  scrolled to it, disabling Follow even when there was no usable checkbox.
  Check the reattached row before revealing it. The tree probe checks
  scroll, Follow, active identity and clicks for disabled, absent and
  enabled checkboxes.

<a id="bug-0397"></a>

- MINOR - FIXED (2026-12-15). Plan reread active row loss. When a Plan
  execution ended with Follow off, and after Reload view or a recovered view,
  the Plan list scrolled to the top and lost its active row, so Down moved to
  row 1 instead of the row below the active one. Cause: `readPlanReview`,
  Plan's only review constructor, read its window unanchored at offset 0 and
  built the new review without the active node or the left position, and the
  panel builds a fresh table for a new review (`app.js`, `plan_review.js`).
  Corrective change at `readPlanReview` and `readInventoryReview` (`15c38c21`,
  M2-B15 F): `carriedPresentation` carries the active node and position into a
  reread of the same plan or inventory, not Plan again's, and Plan's window
  reads go through one reader (`readPlanWindow`) that anchors the carried node
  in any view. The scroll to the top and the loss on Reload view (checkpoint
  review F2) are pre-existing; found by the M2-B15 checkpoint review (F1).

<a id="bug-0396"></a>

- MODERATE - FIXED (2026-12-15). Keyboard step row lookup conflation. After a
  timed-out highlight step landed late, Inventory's Down, End and Home to a row
  outside the review's window did nothing (no mutation, paint or message) until
  Reload view or a click. Cause: a target outside the window was looked up
  through the navigation window reader, which returns nothing when the
  window's highlight matches neither the painted one nor the last receipt, and
  the run returned silently (`readInventoryNavigationWindow`,
  `queueRowHighlight`, `app.js`). Corrective change at `queueRowHighlight`
  (`a5ccb2f2`, M2-B15 E): both pages look rows up by identity only
  (`readTravelRow`); a plain replace refused because the highlight moved on is
  resent from the refusal's newer highlight, Shift and Ctrl gestures keep the
  refusal, and a run that cannot finish offers Reload view. Regression from
  `60338fb7` (M2-B15 B1); found by the M2-B15 checkpoint review (F4).

<a id="bug-0395"></a>

- MODERATE - FIXED (2026-12-15). Joined keyboard step highlight base mismatch.
  After a click, an arrow pressed before the click's reply joins the click's
  run; a Shift+arrow pressed before that joined step's reply retired the step
  but was sent under the last painted revision, so the server refused it, the
  list showed "Highlight changed while navigation finished" and the keypress
  was lost. The same keys after an arrow instead of a click extended with no
  conflict. Cause: a retired receipt based an extend only when recorded as
  named, and a later step of a click's run was not, though the table named its
  row (`highlightNamedReceipt`, `queueRowHighlight`, `app.js`). Corrective
  change at `queueRowHighlight` (`d48ba096`, M2-B15 B2): a newer receipt for
  the view is a base unless it is a conflict, so an Escape's receipt bases a
  following Shift+arrow too. Pre-existing, inferred since BUG-0386's fix; found
  building M2-B15 B2 and reproduced against a scripted bridge, not in WebView2.

<a id="bug-0394"></a>

- MINOR - FIXED (2026-12-15). Plan active row stale after a view change. After
  a sort, search, filter, collapse or move reveal in Plan, the active row kept
  its old index while that index held another item: Down named the row below
  the old index, and Space, Enter and the context-menu key acted on that other,
  unmarked row, possibly off screen. Cause: Plan's reads of a new view did not
  carry the active node's place in it, as Inventory's anchored reads do, and
  the table kept the old index, or moved the active row to a nearby row, and
  acted on whatever row sat at the active index (`createTree`,
  `data_table.js`). Corrective change at `anchorPlanActive` (`app.js`) and
  `createTree` (`60338fb7`, M2-B15 B1): Plan's panel reports its active node,
  a read of a new view revision also reads that node's anchor and hands the
  table Inventory's anchor fields, so the active row follows its node or, when
  the view no longer shows it, clears and travel starts from the first fully
  visible row. A window of another view that anchors no active node leaves
  its place unknown, no nearby row replaces a kept active row, and row keys
  act only on the row holding the active node.
  Pre-existing since M2-B5; found by the M2-B15 B1 review.

<a id="bug-0393"></a>

- MINOR - FIXED (2026-12-15). Unstarted highlight run intent retention. A
  highlight run that did not start, because a selection was pending or an
  execution attempt was open, left its pending travel in place, so later arrows
  joined that dead run and were ignored until other input retired it. Cause:
  the run returned before its cleanup, leaving `review.highlightNavigation` set
  (`queueRowHighlight`, `app.js`). Corrective change at `queueRowHighlight`
  (`60338fb7`, M2-B15 B1): the early return clears the run's intent when it
  is still the current one. Pre-existing; found while expanding M2-B15.

<a id="bug-0391"></a>

- MINOR - FIXED (2026-12-15). Fresh list arrow origin mismatch. On a fresh list
  scrolled by a non-user scroll, with no server highlight, focus marks the first
  fully visible row (for example row 41) but the first ArrowDown highlights row
  0 and scrolls to the top. Cause: with no server highlight the arrow is sent as
  a relative server move from no base, not from the row the table marked active.
  Corrective change at `createTree` (`60338fb7`, M2-B15 B1): one travel origin
  names every Up, Down, Home and End target as a row, from the pending travel
  target, else the active row, else the first fully visible row, and the active
  row moves only when the reply paints. Seen in real WebView2 by the M2-B5
  checkpoint review (F2); pre-existing.

<a id="bug-0389"></a>

- MODERATE - FIXED (2026-12-14). Active row fractional extent drift. At a
  fractional display scale (DPR 1.75) End highlighted the last row of a 783-row
  Plan but left it 0.43 px short of fully visible, so the reveal's own scroll
  re-picked the row above as active; Space toggled that row's selection
  checkbox, changing what the plan executes, and Enter and Shift+F10 acted on
  it. Cause: `createTree` re-picked the active row geometrically after a scroll
  and demanded a fully visible row beyond the half-device-pixel tolerance
  (`data_table.js`). Corrective change at `createTree` (`590d5af1`): reconcile
  and the scroll-kind commit keep a marked active row while any of it is in
  view; the geometric re-pick stays for a row wholly out of view and focus still
  marks the first fully visible row. Space's half was introduced by `05de5e9d`
  earlier in M2-B5; the Enter and Shift+F10 half is pre-existing. Found by the
  M2-B5 checkpoint review. M2-B15 outcome D retires the re-pick: no scroll moves
  the active row, so the last row keeps its node by identity and the
  half-device-pixel tolerance now serves only focus's first fully visible row
  and travel's origin.

<a id="bug-0387"></a>

- MODERATE - FIXED (2026-12-14). Placed row arrow amplification. After a click
  or a reply anchored on the active row, the next arrow was sent as an absolute
  replace, and Inventory committed its reply as a non-keyboard window that
  rebuilt every row. Cause: a replace set no keyboard-reveal window, so the
  highlight callback lost that the travel was the keyboard's (`navigateTo`,
  `data_table.js`; `app.js`). Corrective change at `navigateTo` (`83acb133`):
  its highlight callback passes a keyboard mark as a third argument, both pages
  forward it and the app keeps the keyboard reveal window; the gesture stays
  replace or extend.

<a id="bug-0386"></a>

- MODERATE - FIXED (2026-12-14). Retired click highlight base mismatch. An arrow
  whose Shift state differed from a pending click (a plain click then
  Shift+arrow, a Shift-click then arrow, an arrow after Ctrl-click) retired the
  click and was refused as a conflict, showing "Highlight changed while
  navigation finished", so the keypress was lost. Cause: the run sent the stale
  adopted highlight revision instead of the retired click's receipt
  (`queueRowHighlight`, `app.js`). Corrective change at the app (`9fc8ea15`): a
  run picks its base when it starts, taking a newer receipt for the same
  publication and view revision for replace or clear runs, or when the receipt
  accepted a first gesture that named its row without conflict; a retired
  relative move or refused gesture never bases an arrow. Interrupt semantics,
  the bridge and DTOs are unchanged; Plan and Inventory were checked. Older than
  M2-A6.

<a id="bug-0382"></a>

- MINOR - FIXED (2026-12-14). Control focus active row gap. After a click on a
  non-active row's checkbox or move pill, focus stayed on that untabbable
  control while the row stayed inactive, so the next arrow started from the
  server's row and Tab followed DOM order out of the list. Cause: the row click
  handler returns early for a row control (`inRowControl`), so nothing made the
  focused row active (`data_table.js`). Corrective change at `createTree`
  (`6ea67f06`): a root focusin makes the row containing the focused control
  active through `setActive`, with no highlight, action or scroll; focusin
  rather than click because Inventory's checkbox stops its click's propagation.
  `setRowTabbable`'s ownership of a `data-row-control` tabindex is unchanged and
  now documented.

<a id="bug-0381"></a>

- MINOR - FIXED (2026-12-14). Fresh list active row assumption. A fresh review
  list marked its first row active before any input, so it looked selected, was
  highlighted in forced colors, and Inventory recorded it as the review's active
  node. Cause: `createTree` activated a row from every window commit and
  reconcile, though no input or focus had chosen one (`data_table.js`).
  Corrective change at `createTree` (`37ad7fd7`): with no active node a row
  comes only from a window commit's fallbacks or from reconcile while focus is
  inside the root, and focus later marks the first fully visible row; a
  server-held highlight still paints and an existing active node, M2-B4's
  initialActive and reopen restore keep the old path. Plan and Inventory pages
  were checked.

### Review viewport loading

<a id="bug-0392"></a>

- MINOR - FIXED (2026-12-15). Follow manual scroll mark loss. PageDown during
  execution did not turn Follow off: the smooth scroll's first frame consumed
  the key's manual-scroll mark while the followed row was still in view, and
  Follow snapped back (a real WebView2 scroll log read 8881, 9138, 8904). Cause:
  the controller cleared the mark at the first scroll event rather than when the
  user's gesture ended (`table_controller.js`). Corrective change at the
  controller (`32da37da`): one gesture record replaces the mark; while it is
  live every scroll the table did not write is the user's and a Follow tick
  writes nothing, so a wheel or key whose later frames leave the row turns
  Follow off; at its end the page writes Follow's current target if Follow is
  still on, reading it first when it is not loaded. Go and move jumps write at
  once and leave the gesture live. Found by the M2-B5 checkpoint review (F4);
  pre-existing.

<a id="bug-0390"></a>

- MINOR - FIXED (2026-12-15). Manual scroll mark retention. Space on a focused
  in-row checkbox, or a PageDown that did not scroll, left the controller's
  manual-scroll mark set, so the next programmatic scroll (such as Follow's)
  counted as manual and turned Follow off. Cause: `onKeyDown` stored every
  scrolling key, and the stored key was cleared only by the next scroll or a
  focusin; a checkbox's Space is not prevented and scrolls nothing
  (`table_controller.js`). Corrective change at the controller (`32da37da`):
  BUG-0392's gesture record ends once three frames and 100 ms pass after its
  last scroll with nothing held, so a key that scrolls nothing expires, and
  Plan's and Inventory's direct scrollTop writes go through the table as its
  own. Found by the M2-B5 lane-1 review; pre-existing.

<a id="bug-0380"></a>

- MINOR - FIXED (2026-12-14). Manual scroll mark retention. A scrolling key
  armed the table controller's manual-scroll mark on keydown even when the table
  handled it, so an arrow whose reveal did not scroll left the mark set and a
  later direct scrollTop write from Plan or Inventory (Follow) counted as manual
  and turned Follow off. Cause: the controller decided at keydown, not at the
  scroll, whether the key was the browser's (`table_controller.js`). Corrective
  change at the controller (`da882651`): it keeps the key's event and decides at
  the next scroll, once dispatch is over, whether the key was prevented,
  whichever of the root's and the controller's listeners runs first; a click
  inside the list's content also ends a pointer's mark. Wheel, touch, scrollbar,
  unhandled keys and travel out of view still turn Follow off; Plan, Inventory
  and a viewport that is the root were checked. Found by the M2-B5 review of
  unowned items; older than A11.

<a id="bug-0345"></a>

- MODERATE - FIXED (2026-12-02). Held arrow repaint starvation. Holding Up or
  Down on Plan or Inventory stalled the highlight until release, and
  Inventory dropped held presses with a conflict message. An arrow pressed
  while a click's highlight was pending moved from the stale highlight and
  was refused. Cause: an accepted step was not painted while later presses
  waited, and travel took its origin from the last server highlight, not the
  pending click; Inventory's table sent every other held press as a
  replacement. Each accepted step now paints, in place when the shown rows
  are unchanged, and an arrow after a click continues from the clicked row.

<a id="bug-0346"></a>

- MODERATE - FIXED (2026-12-01). Search draft overwrite race. Typing in
  Inventory search while a search was being sent could put the previous query
  back in the field and drop keystrokes on a slow reply. Cause:
  `changeInventoryView` rendered once before marking the search pending, and
  the shared toolbar takes a render that shows the query neither pending nor
  queued as the server's answer. The view change is marked pending before
  anything can render.

<a id="bug-0347"></a>

- MINOR - FIXED (2026-12-01). Pending control focus loss. On Plan, Space on a
  row checkbox, move pill or select-all disabled the control for its request
  and focus fell to the list, or to the page for select-all, so a second
  Space paged the list. Cause: nothing returned focus when the request
  finished; an earlier probe had pinned the row case as intended. Focus now
  returns to the control unless the user interacted or moved focus meanwhile,
  and a row control also needs its row to be the active row still.

<a id="bug-0348"></a>

- MINOR - FIXED (2026-12-01). Header focus scroll coupling. Tab or Shift+Tab
  between a review's column header controls scrolled the list up. Cause: the
  list's scroll padding, which keeps revealed rows below the sticky header,
  also applied to the header controls inside it, so Chromium scrolled whenever
  one took focus; older than M2. Header controls now carry a matching negative
  scroll margin.

<a id="bug-0330"></a>

- MODERATE - FIXED (2026-11-30; travel half reversed 2026-12-02). Review
  navigation target mismatch. At 175% display scale, Down highlighted file 014
  but Tab and Space changed the checkbox on file 013. Fully visible bounds
  discarded the revealed row after device-pixel rounding; the shared viewport
  admits rounded reveal edges. Separately, after wheel travel moved the active
  row to 30, Down traveled from the older server highlight on row 3. By user
  decision (2026-12-02) that travel is intended: a manual scroll leaves the
  active row on its node, and Up/Down continue from the server highlight. The
  visible-row travel origin is withdrawn because it skipped a partly clipped
  row and extended Shift+arrow ranges over unseen rows. Passive reveals retain
  their prior keyboard identity across a view change.

<a id="bug-0331"></a>

- MODERATE - FIXED (2026-11-30). Checkbox highlight coupling. Clicking a
  checkbox outside the highlighted Plan range cleared that range before
  changing the clicked operation's membership. The Plan selection caller
  submitted a separate clear-highlight mutation. It now submits only the
  requested selection with its original revision fences. In-range clicks
  still apply to the range. Inventory already preserved the highlight.

<a id="bug-0097"></a>

- MODERATE - FIXED (2026-10-16). Read reconciliation loss. D2 copied-file
  verification can remain unavailable after a completed execution until another
  pane load or Reload, despite eligible copied files. Cause: readiness drops
  triggers while loading, discards responses after its execution revision changes
  without retaining demand, and stores conflicts without reacquiring current
  authority. Its revision source was the retained Plan window, whose painting is
  separately fenced while Verify is visible. Fix: observe matching execution facts
  independently of Plan painting, retain coalesced demand and bound conflict
  reconciliation to one summary refresh/reread. The real release/Verify producer
  witness fails the baseline and passes the fix; no-crossing controls and both
  installed execution sizes pass. No data or safety impact.

<a id="bug-0098"></a>

- MODERATE - FIXED (2026-10-14). Unfenced publication replacement. A Plan row
  highlight can apply on the server but disappear from the visible review,
  leaving its detail unopened until the user reloads. Cause: a forced Plan
  reload after execution starts or releases can replace the incumbent review
  while its foreground navigation is completing; that navigation then loses
  presentation ownership before its authoritative window read. Installed
  evidence records the applied highlight and missing follow-up read. Reloads
  now retain the foreground owner, reconcile compatible summary facts in place
  and defer window adoption to its retained offset. Overlap, initial execution
  adoption and invalid-window probes cover the common reload boundary; backend
  selection and execution admission fences remain intact.

<a id="bug-0099"></a>

- MODERATE - FIXED (2026-10-11). Input cancellation conflation. SN3's general
  input handlers retired scroll-window requests along with keyboard navigation,
  discarding useful reads during repeated wheel events in Plan and Inventory.
  Input interruption now retires highlight/keyboard intent separately; explicit
  row navigation, view and lifecycle changes keep their existing invalidation
  authority. Real consumer event probes reproduce both failures and retain
  keyboard cancellation, mutation custody and external-generation guarantees.
  Interfaces/tools and installed tree, Inventory and shell checks pass.

<a id="bug-0100"></a>

- MODERATE - FIXED (2026-10-11). Navigation intent accumulation. Plan queued
  each repeated arrow or pointer replacement behind earlier highlight work,
  leaving a delayed input tail; Inventory repeats reused the committed index
  instead of accumulating the desired endpoint. Both now retain one navigation
  read and one latest target. Other input retires pending intent and late visual
  feedback; admitted mutations still settle without replay. Discrete gestures
  preserve order and displayed revisions, and Python retains range/anchor
  authority. Delayed probes cover repeats, reversal, interruption, stale replies
  and highlighted-selection conflicts. Interfaces/tools and installed tree,
  Inventory and shell input gates pass.

<a id="bug-0101"></a>

- MODERATE - FIXED (2026-10-11). Request settlement split. Plan's renderer kept
  its pending offset after the app discarded a window for navigation or hidden
  geometry, suppressing a same-offset request on return. An exact request-token
  callback now retires renderer demand without clearing newer work. Zero-height
  completion cannot retain an old visible geometry; unchanged failed reads do
  not automatically loop. Settings return, restore-before-frame, stale completion
  and failed-read probes cover the bounded retry behavior.
<a id="bug-0102"></a>

- MINOR - FIXED (2026-10-11). Implicit focus scrolling. Replacing Plan rows
  restored focus with default browser scrolling, pulling a retained offscreen
  highlight back into view during scrolling. Ordinary restoration now prevents
  scrolling; an accepted keyboard window explicitly permits reveal, including
  same-node endpoints. The marker precedes adoption's synchronous detail render.
  Component negative controls and installed preservation/keyboard checks pass.

<a id="bug-0103"></a>

- MODERATE - FIXED (2026-10-08–10). Moving-intent starvation. Continuous viewport
  movement can leave Plan and Inventory rows uncovered until scrolling stops,
  while hundreds of successful reads are discarded. Cause: each new viewport
  demand invalidates exact request revision/offset (and Inventory tree generation),
  although a returned window may still cover the latest viewport under unchanged
  task/view ownership. Coalesce scroll demand without invalidating a compatible
  in-flight reply; adopt overlapping windows and reconcile the current viewport.
  Keep exact keyboard/external intent and all owner fences. Matching failed reads
  settle without retry loops; old navigation cannot clear newer demand. Delayed,
  failure/navigation, interfaces and installed tree/Inventory/task-shell checks
  pass. Edge-on-demand loading still exposes gaps; no prefetch is included.
  PERFORMANCE's SW study retains raw frames, comparisons and sampling limits.

### Plan review windowing

<a id="bug-0104"></a>

- MODERATE - FIXED (2026-10-05). Repeated-label response amplification.
  Supported deep prior paths, move-group destinations and scan-warning paths
  travelled in every 256-row window; actual production bridge dispatch refused a
  window above its 8 MiB response limit, preventing that part of the plan from
  loading. Cause: row count bounded the population while full repeated strings
  bypassed compact presentation. Window labels now have Unicode-safe bounds,
  rename rows carry only an old name, and exact revisioned node details retain
  full paths and diagnostics. Composition cases cover ASCII/CJK origins, groups
  and notices; closed operation/presentation kind pairs are admitted together.

<a id="bug-0105"></a>

- MINOR - FIXED (2026-10-05). Follow-up reveal recovery omission. A move
  reveal could change the server view before its bounded window was read; a
  conflicting or mismatched window then left the old rows and Opening message
  without a recovery action. The browser now retains its coherent summary/rows
  and offers Refresh review for a still-current refusal. A coherent conflict
  also scrolls to its loaded offset instead of retaining an unrelated viewport.
  Direct browser probes cover rejection, revision mismatches, explicit Refresh
  without replay, conflict scroll and obsolete-response silence.

<a id="bug-0106"></a>

- MINOR - FIXED (2026-09-24). Null-state control retention. A newly loading
  or reused Plan panel could show Execute and other actions enabled without a
  review; their guarded handlers did nothing. The short headed driver mistook
  that affordance for readiness and retained a panel that a refused load could
  detach. Null-review rendering now clears action availability, and the driver
  requires the currently connected, loaded review before its unchanged native
  focus/hit check. Fresh/retained-null and loading/detached readiness controls
  cover the mechanism; historical failed operands remain unavailable.
<a id="bug-0107"></a>

- MODERATE - FIXED (2026-09-24). Observer lifetime mismatch. Initial empty-panel
  rendering disposed the retained Plan renderer and disconnected its viewport
  ResizeObserver; later reuse never restored observation. Newly exposed rows
  could therefore miss their resize-driven window request until another render
  or scroll. Rendering now restores observation after disposal without adding
  duplicate observations on ordinary rerenders. A disposed/reused viewport
  growth witness checks the missing range request and preserves frame coalescing.

<a id="bug-0108"></a>

- MODERATE - FIXED (2026-09-23). Approximate/exact numeric representation
  mismatch. A valid Scalar64 progress delta could produce a finite observed
  rate above Number's safe-integer range; passing that approximate Number to
  the exact byte formatter threw and interrupted card rendering. The call now
  converts the rounded estimate to the formatter's supported integer type,
  leaving raw bytes and the formatter's exact API unchanged. The rendered
  progress probe covers a 90,071,992,547,409,920-byte delta over five seconds.
<a id="bug-0109"></a>

- MODERATE - FIXED (2026-09-23). Follow-update scroll override. Cached
  follow-target updates reset scroll on every progress tick, undoing a user's
  position even while the active row remained visible. Automatic same-target
  updates now reuse the anchor without a new scroll request; explicit Go still
  jumps. The task-shell witness preserves offset across progress/window refresh
  and proves the explicit action, without adding lookups or changing selection.
<a id="bug-0110"></a>

- MODERATE - FIXED (2026-09-23). Terminal/result conflation. A terminal
  execution without a retained result could retain the in-progress card label.
  The shared card now uses terminal session state independently and shows known
  matching live-record timing while identifying the absent retained result.
  Focused status/card probes cover that fallback and the pre-capture terminal
  record; unavailable elapsed time is never fabricated.

<a id="bug-0111"></a>

- MODERATE - FIXED (2026-09-23). Row-note intrinsic-width overflow. Long Plan
  notes displaced the appended Details button outside its clipped cell without
  creating a usable horizontal scroll range. The notes were an anonymous flex
  item with an intrinsic minimum. The initial repair made that text shrinkable;
  the approved shared-card redesign subsequently removed the per-row button.
  Row highlighting now chooses detail, and the populated long-text gallery
  checks row activation and whole-card disclosure reachability.
<a id="bug-0112"></a>

- MODERATE - FIXED (2026-09-23). Live-row contract composition. Unsettled
  execution combined a copy intent with an executing lifecycle, which the real
  row renderer rejected. Rendering before Pause dispatch could then leave the
  control pending without reaching its handler. Row composition now clears the
  intent when a lifecycle is present and recognizes operation-typed post-copy
  verification by phase, preserving settled copy truth. The panel probe uses
  the production row renderer across execution, verification and settlement.
<a id="bug-0113"></a>

- MINOR - FIXED (2026-09-23). Presentation invalidation gap. Retained
  detail rendering reopened a user-collapsed disclosure, while an unchanged
  Plan window prevented newer active-row progress from appearing. Detail
  rendering now preserves explicit collapse; hiding the detail area transfers
  focus out of its hidden controls. Progress changes update
  only the previous/current visible operation cells. Composed witnesses retain
  collapse, focus and row identity while progress and phase advance.
<a id="bug-0114"></a>

- MINOR - FIXED (2026-09-23). Unknown-total estimate suppression. The
  indeterminate status branch discarded a known observed throughput along with
  unavailable percentage and ETA. It now retains the rate independently;
  digest and rendered-status witnesses keep unknown totals and ETA unavailable.

<a id="bug-0115"></a>

- MODERATE - FIXED (2026-09-21). Competing window adoption. A background live-
  execution refresh could replace a newer foreground scroll window and regress
  its execution overlay when the late response carried older facts. Renderer
  reconciliation can request a repairing read; this path does not mutate durable
  state. Cause: refresh
  coalescing captured an offset without evidence that a foreground view,
  highlight, selection, or scroll read had remained absent. Review-local reader
  and epoch evidence now defer refresh and reject invalidated completion before
  publishing window, result, or detail retirement. Packaged controls cover both
  completion orders, cancellation, reload/error cleanup, dirty replay, equal or
  older revisions, and genuine changed-result adoption.

<a id="bug-0116"></a>

- MODERATE - FIXED (2026-09-18). Gesture contract mismatch. Plan row arrows
  sent a row endpoint even though relative keyboard gestures require a null
  endpoint, causing bridge rejection instead of navigation. The browser now
  leaves relative resolution to the server and fetches an off-window focus
  target without shifting the retained window for pointer gestures. Focus is
  restored after row replacement, including arrows from child controls;
  pointer modality is retained across refresh and cleared on keyboard entry.
  Renderer/app probes and installed bridge navigation cover the correction.

<a id="bug-0117"></a>

- MODERATE - FIXED (2026-09-15). Redundant viewport publication. Rapid Plan
  scrolling could refetch an already covered viewport, disable review actions
  and flash the card as unchanged rows were remounted. The renderer compared
  requested offsets rather than coverage, while window reads used mutation
  pending state and rendered before and after transport. Coverage-based frame
  reconciliation now coalesces one in-flight read, discards superseded results
  and preserves unchanged controls; task switches and resizing reconcile the
  retained window. Executable renderer/app probes cover reversal and stale
  mutable-action replies; installed Plan and generic-tree GUI gates pass.
  The browser still retains at most 256 rows, with new uncovered windows fetched
  from the authoritative server view.

### Plan review confirmation

<a id="bug-0118"></a>

- MODERATE - FIXED (2026-09-14). Recovery dispatch omission. A failed Plan load
  advertised selecting the task to retry, but selection only reloaded Setup,
  leaving the Plan unavailable. Cause: the navigation consumer omitted the Plan
  loader. Selection now invokes the existing guarded loader for eligible sync-plan
  tasks; cached views remain unchanged and repeated clicks share one in-flight
  load. Focused open/window failure probes verify exact-task recovery, stale-read
  rejection and error clearance. The original transient load failure remains
  unlocalized; public retry returned the exact current view and full 256-row window.

<a id="bug-0119"></a>

- MODERATE - FIXED (2026-09-14). Unordered live-state projection. Repeat Pause
  could remain available while pausing and Resume unavailable after reaching
  paused, while a late receipt or review refresh
  could overwrite a newer paused or terminal presentation. Cause: the browser
  ignored StateChanged events and treated command replies and refreshed views
  as current state. It now consumes only the attached session's live events,
  fences receipts against advancing observations and derives refreshed messages from
  retained execution truth. Forced event/receipt/refresh orders and stale-session
  probes pass; the clean installed task flow verifies Pause, Resume and Cancel.

<a id="bug-0120"></a>

- MODERATE - FIXED (2026-09-14). Hidden-state cascade override. During Plan
  loading, an enabled Plan-again control could remain visible without a current
  review binding and silently ignore a click. Cause: authored grid/flex display
  rules overrode HTML hidden state. A Plan-scoped hidden rule now hides loading
  action regions and inactive controls. The DOM probe preserves zero dispatch
  for an unbound review; installed Setup reaches the complete Plan-again route.
  The separate task-shell 49th-task failure was an invalid capacity fixture,
  corrected without changing the 48-task limit or terminal task retention.

<a id="bug-0121"></a>

- SEVERE - FIXED (2026-09-14). Unbound destructive acknowledgment. A retained
  checkbox could acknowledge changed selection revisions without a fresh gesture.
  Cause: the panel retained a Boolean independently of reviewed identity. Execute
  now snapshots task/request/revision and opens a blocking modal for every selected
  destructive scope; Confirm submits that snapshot for atomic validation and
  admission, while Cancel submits nothing. Exact uncertain retries retain the
  original payload. DOM revision/replacement and installed modal witnesses cover
  the correction; the overall M1-7 delivery gate remains open in M1_PLAN.

### Desktop material composition

<a id="bug-0547"></a>

- MODERATE - OPEN (2027-01-01). Stacked task rail overflow. At the
  1024×640 minimum with a hold notice, the installed rail header
  journey shows no task cards at 150% and 200% WebView zoom. The
  footer is cut off, starting at Settings at 150% and History at 200%.
  In `app.css` the stacked layout gives the rail two fifths of the
  remaining height. Its header and footer can consume that space,
  leaving the scrollable list no height while the rail clips overflow.
  See `rail-header-150.png` and `rail-header-200.png`. The header
  menus still fit. Keyboard access to clipped controls is unverified.

<a id="bug-0545"></a>

- MINOR - FIXED (2027-01-01). Storage label backdrop mismatch.
  In the installed Storage journey with forced colors, two black
  rectangles hid the current folder name and size. The SVG block
  set the system highlight pair, but the embedded HTML text could
  still receive a dark backdrop behind dark ink. Both labels now
  set the same system pair directly. The journey checks their
  visibility and colors alongside the neighboring blocks and outlines.
  The forced-color screenshot showed both labels again.

<a id="bug-0513"></a>

- MODERATE - OPEN (2026-12-27). Switch thumb color override.
  In the installed Browse restart journey with forced colors active,
  Record in Inventory is checked and Compare records both folders,
  but the switch looks empty. The shared toggle draws its thumb with a
  pseudo-element background. Automatic forced-color adjustment can
  replace that fill with the track color. The restored comparison
  also states the choice in text. Check the shared styling in Setup,
  Settings and Data before changing it. The selected card foreground
  in [BUG-0510](#bug-0510) uses a different rule.

<a id="bug-0510"></a>

- MINOR - OPEN (2026-12-26). Selected task foreground override. In the
  installed Browse journey with forced colors active, the selected card's
  status and folder paths appear white on cyan and are hard to read.
  The title stays black. The shared rail styles give these children
  secondary and tertiary foregrounds that resolve to `CanvasText`, overriding
  the card's `HighlightText` on `Highlight`. [BUG-0177](#bug-0177) covered
  the card itself. Reproduce with the minimum-size Browse screenshot.

<a id="bug-0423"></a>

- MINOR - FIXED (2026-12-17). Materials startup failure masking. When
  the installed host missed its shell readiness deadline, SH-G-12 sent
  Close to the destroyed window and reported WinError 1400. The child
  now records startup failure explicitly. The parent skips Close for
  startup and child failures after host exit, validates final evidence
  and reports the sanitized cause. Live page failures still need Close.

<a id="bug-0122"></a>

- MINOR - DEFERRED (2026-09-11; cause isolated and mitigated 2026-09-24).
  Advanced Color translucency composition. Dark flyout key shadows over
  translucent cards show a halo on Mica while the display composes in Windows
  Advanced Color (SDR WCG; HDR showed a bright rim). Cause: Windows DWM's FP16
  composition of per-pixel-alpha window content, outside NamiSync. GUI-D8–D10
  reproduce it with a raw Win32 window, no WebView2, with or without Mica; the
  legacy 8-bit composition is exact. The error is nonmonotonic and
  channel-coupled (white at 5% ≈0.3×, dark grays up to ≈1.7× of a linear blend;
  black and opaque exact), so shadow over a translucent card brightens into a ring.
  Chromium flags, alpha-zero RGB and scRGB output are rejected (scRGB lightens
  translucency and grays HDR). GUI-W1 mitigates, not fixes: dark flyouts drop
  CSS elevation shadows when native appearance reports Advanced Color.
  Translucent fills remain slightly miscomposited. Reopen on a Windows fix by
  rerunning the raw Win32 FP16-versus-8-bit capture comparison; captures were
  not retained (reproducer working copy: `build/gui-tuning/halo-10bit/`).

### Application task lifecycle

<a id="bug-0538"></a>

- MODERATE - FIXED (2026-12-30). Baseline opening mark retention.
  When the current location exceeded the Inventory review limit,
  opening a valid paused Baseline called the saved input invalid and
  advised stopping the task. The review reads the whole location,
  including retained missing rows, even for a smaller saved selection.
  After a clean exit, Resume all skipped it. With the limit lifted,
  Open anyway allowed the same attempt to finish. Reproduced with three
  ledger rows and a temporary limit of two. Cause: the task adapter
  handled the refusal after opening had already failed. It now reports
  both read and projection limits while recovery can clear the mark
  ([BUG-0502](#bug-0502)). Resume all completed the original attempt
  and its neighbor. An unexpected error still retained the mark.

<a id="bug-0521"></a>

- MINOR - FIXED (2026-12-27). Saved task identity omission. Before
  selection, restored Sync, Inventory, comparison and Storage cards
  showed dashes. Comparison used Source and Target until Setup loaded.
  The task list omitted the folders, and only the selected task read
  Setup. The shared omission predates D by inspection at `9ed1aedb`.
  The list now carries bounded display labels from the saved Setup.
  The rail uses the task kind immediately. Recovery, all four unselected
  card types and a full task list with long Unicode labels are covered.

<a id="bug-0512"></a>

- MODERATE - FIXED (2026-12-26). Checksum adoption preview retention.
  Cancel left the eligible pairs in memory until the next review or
  comparison retirement. Leaving Browse during a preview could also
  leave the full selection behind. The page only cleared its own state.
  It now identifies each preview before dispatch and asks the runtime to
  release that selection on dismissal or abandonment. A late dismissal
  cannot remove a newer review. Checked tab changes, replacement, close,
  competing reviews and lost replies. Confirmation still consumes its
  separate one-use token.

<a id="bug-0509"></a>

- MINOR - FIXED (2026-12-26). Resume all result omission. Resume all passed a
  saved task that was still opening and left it paused, but reported only the
  tasks it resumed, or "Nothing to resume." Cause: the registry skipped the
  busy input without adding it to the result, so the page could not tell the
  user. The bulk result now counts tasks still opening after the release and
  the notice names them. They stay paused, as Resume all acts on one moment.
  Stop all waits for an opening instead of skipping it, and Pause all leaves
  already paused work alone.

<a id="bug-0508"></a>

- MODERATE - FIXED (2026-12-26). Saved task opening contention. Opening a
  paused Sync with 90,000 completed copies blocked rail reads and Pause all
  for the full reconstruction. The desktop, dispatcher and recovery store
  held shared locks across decoding and review construction. The store now
  yields verified-on-exhaustion input from short transactions. One loader
  builds private state and publishes only to the original live admission.
  Checked sibling starts and saves, bulk controls, withdrawal, started
  settlement and both exit decisions with reconstruction stalled.

<a id="bug-0502"></a>

- MINOR - FIXED (2026-12-26). Saved task opening mark retention. A refused
  load followed by normal exit looked like a crash on the next launch
  and excluded the task from bulk controls. The task adapter cleared the
  mark only on success. It now clears it on handled access refusals too.
  An uncleared mark still requires Open anyway without guessing
  why it remains. Checked Sync and Baseline refusals, failed retirement
  and process death on both sides of the mark writes.

<a id="bug-0501"></a>

- MODERATE - FIXED (2026-12-25). Restored execution link loss. After Sync
  ran, reopening a held Verify and letting it finish changed Previous run
  to the check, even after another restart. The registry inferred precedence
  from a live execution summary that a saved check does not reopen.
  On restore it now keeps the saved execution token for the existing
  release rule. Checked the live execution path, cold reconciliation after
  a failed release and the latest scan when no execution ran.

<a id="bug-0489"></a>

- MINOR - FIXED (2026-12-28). Unknown Close direction conflation. After a
  fixed unknown Close the card said to reopen NamiSync, but the page still
  offered Reload view, which the host refused. Cause: the page and the
  live window readers omitted uncertain Close from their guards. Review
  reads and actions now share `closeHoldsReview`. Plan and Inventory
  probes check the Close notice on return and that a canceling update
  still lands without a window read. A checkable outcome still allows
  the return read with actions held.

<a id="bug-0488"></a>

- MINOR - OPEN (2026-12-24). Bulk close and replacement reply race. If Retry or an
  edited setup replaces a task that a bulk close names, and the bulk close's reply
  reaches the page first, the page drops the old task and selects the newest one. The
  replacement then appears in the old place with a new number and is not selected,
  and the notice counts the replaced task as closed. It runs normally and nothing is
  stuck. In the other order the number and the selection carry over. Cause: the
  replacement takes its number and selection from the replaced task's record, which
  `removeClosedTasks` has already dropped. Reproduced in a real window with held
  replies.

<a id="bug-0487"></a>

- MINOR - FIXED (2026-12-24). Retired task action omission. After a close failed
  past its admission, the page still offered Refresh inventory, Plan again, Edit setup
  and Reload view, all of which the host refuses. Retry close worked. Cause:
  `closeHoldsReview` did not cover a failed close, and nothing recorded that such a
  task accepts only Close. The page now notes it where the failure is known: a
  `task_unavailable` refusal of a Close sent for a released session, a failed bulk
  close, and a replacement's `close-failed`. A busy refusal, a refused cancel of a
  live session and a blank task keep their controls. Fixed in the page's records.

<a id="bug-0516"></a>

- MINOR - FIXED (2026-12-27). Redundant Browse Setup read.
  Select a loaded comparison with a failed Setup reply, then reselect
  it with a working connection. The card could still show Error.
  Cause: the page discarded successful reads after clearing the error
  without repainting, yet reported failures for the same immutable
  Setup. The page now reuses loaded Browse forms before requesting
  Setup. Checked both restored cards, Sync handoff and replacement.
  [BUG-0486](#bug-0486) still covers necessary Setup reads.

<a id="bug-0486"></a>

- MODERATE - FIXED (2026-12-24). Recovered Setup error retention. When a task's
  Setup could not be read after it ended, its card said to select the task to retry.
  Selecting it read the Setup, but the error stayed, so the task remained in Needs
  attention and Close finished tasks never offered it; only its own Close ended that.
  Cause: `loadTaskSetup` set `setup_unreadable` and never cleared it. A successful
  current read now clears that error only, and a failed one no longer replaces
  another error, which had hidden a failed Plan read.

<a id="bug-0485"></a>

- MODERATE - FIXED (2026-12-24). Rail redraw amplification. With 127 tasks ending
  together the last card settled 9 to 14 s after Stop all on most pages, and the
  window was sluggish meanwhile. Cause: each render rewrote the text of every card,
  the open page then read geometry, which forced a layout for each render, and a
  `body:has()` rule for the startup notice made every text write restyle the page.
  Cards now write only changed text, and the notice stands before the shell so that a
  sibling rule hides it. [PERFORMANCE](PERFORMANCE.md#many-sessions-ending-together--2026-12-24)
  has the figures. The remaining `:has()` rules are scoped to smaller parts.

<a id="bug-0484"></a>

- MINOR - FIXED (2026-12-28). New task and close move conflation. Closing the
  selected task during Create left the new task on the rail without opening
  Setup. The fallback selection counted as a user move, superseding Create.
  `removeClosedTasks` now marks the fallback automatic for both Close and
  Close finished tasks. The task shell probe checks both reply orders, a
  membership read and an explicit move to a different task.

<a id="bug-0483"></a>

- MINOR - OPEN (2026-12-25). Sync mismatch clearing gap. A sync task whose
  verification found a file mismatched is kept by `close_tasks` until one later
  Verify finds every such file correct. If a mismatched file is afterwards
  deleted and acknowledged, or moved by another sync, no check can report it
  verified at that path, so bulk close keeps the task for good; in the moved case
  the file verified at its new path and the task was still kept. Only the task's
  own Close, or Plan again, releases it. No file or record is affected. Cause:
  `verify_clears_mismatch` judges the sync's mismatch as one set by original
  path, apart from the per-file owed set that standalone checks use, which does
  follow a move and lets the inventory answer for a file that is gone.
  Reproduced on the real service. Deferred within M2-B10 by the user: a file
  deleted afterwards was changed outside NamiSync, and the user can close the
  task. Suggested correction: fold the sync's mismatched files into the per-file
  owed set. Sibling, from source: Verify copied takes its files from the sync, so it
  reports a copied file missing each time after that file was deleted and
  acknowledged. A Verify of the selected files does not.
<a id="bug-0482"></a>

- MODERATE - FIXED (2026-12-24). Blank Close and start receipt race. When Close
  was pressed on a blank task whose start was out, and the start's reply reached
  the page before the Close's, or the Close's outcome stayed unknown, the task had
  a session but no updates: its card stood still, and a second Close said "Close
  was refused" and sent nothing until something else read the task list. The
  session itself ran normally and no file was affected. Cause: the bridge fences a
  Close by task and session, but `startTaskDrain` refused any fenced task, so a
  Close naming no session blocked the session that proved it had lost, and the
  error skipped the start's own list read. Fixed at the fence's owner: only a
  Close that names a session holds back a drain, and a named session retires the
  blank Close's fence. In the other order the refusal's text outlived its Close,
  so a running task read "Error"; it now ends with the attempt. Probes cover a
  refused, busy, unknown, late and successful Close; both orders of the refused
  one were also driven in a real window.
<a id="bug-0481"></a>

- MODERATE - FIXED (2026-12-24). Single Close and task start race. Closing a
  blank task whose start had attached but was not yet published was refused
  and stranded the started session: it ran and completed, but its terminal
  never reached the task, each later Close answered `pending`, and the slot
  stayed held until the app exited. No file was affected. Cause:
  `TaskRegistry._close_task_shell` checked for a session but not for
  `transition`, so it advanced the generation and ended the delivery sink the
  start had just taken. It now refuses, before it claims anything, while a
  start holds the task. A second route is closed too: when a Close made a
  start's attachment fail, that start's late rollback could end the delivery
  of the next start of the same task; a start now undoes only what its own
  attachment set. Eight 15 s stress runs with the race allowed left no
  stranded task; two without the fix left 8 and 12.

<a id="bug-0432"></a>

- MINOR - FIXED (2026-12-18). Observer repair omission. After its host
  subscription failed, a task stopped updating and withheld Pause and
  Cancel until the user selected Retry updates, though the next read would
  have repaired the subscription. Cause: the page classed the interrupted
  read as a definitive refusal. Fixed in the page's read recovery, the owner
  of the retry decision, with its existing finite backoff. The backoff resets
  only on a read without new loss, so a stream that keeps failing still stops
  and offers Retry. The browser recovery probe covers both.

<a id="bug-0431"></a>

- MODERATE - FIXED (2026-12-17). Task updates after a delayed release.
  Lose a terminal release reply and attach a new session to the same
  task before recovery finishes. The page retained the previous observer
  by task alone, blocking updates for the new session. Retire the old
  observation on authoritative replacement or release and check its
  original receipt separately. The browser recovery probe checks the
  new session and acknowledgement without resubmitting release.

<a id="bug-0430"></a>

- MINOR - FIXED (2026-12-17). Plan selection notice retention. Switching
  tasks before a selection reply could leave “Updating selection…” on
  return and hide a conflict or commitment. Cause: the window location
  check also gated feedback for a retained Plan. Settle only the original
  notice on that review, keeping row adoption tied to the visible view.
  The shell probe covers no change, conflict, frozen and in-flight replies
  across navigation, plus original-attempt recovery for all three gestures.

<a id="bug-0429"></a>

- MODERATE - FIXED (2026-12-17). Create uncertainty retention. A delayed
  New task could still say the outcome was unavailable after the host
  confirmed creation, inviting another submission. The task command
  ignored the settled notification because it had no message. It now
  clears its delay notice on settlement. At `1d27d8b8` the unconditional
  clear also erased the installed popup probe's status after an immediate
  Create. Only clear when this attempt displayed a notice. The shell probe
  checks both routes and verifies that list retry sends no Create.
  Submitting still preserves a full-rail notice and fixed uncertainty
  still blocks replay.

<a id="bug-0427"></a>

- MODERATE - FIXED (2026-12-17). Execution control and review coupling.
  When a task list confirmed a running Execute after a lost reply and
  Plan reload failed, Pause was unavailable until a successful reread.
  Cause: the page and command required the cached Plan to identify the
  execution even though the current session already supplied controls.
  Both now use the live task while refusing a review from a different
  execution. Checked Pause after a failed read, replacement sessions,
  independent Cancel, lost replies and controls without a review.

<a id="bug-0426"></a>

- MODERATE - FIXED (2026-12-17). Execution control outcome retention.
  Close could stay blocked during Verify after an unreadable Pause or
  Resume, a refused Cancel and a lifecycle change. Cause: the desktop
  session observer retired the original outcome only alongside a control
  attempt, which the lifecycle change could already have cleared. The
  observer now retires the matching control outcome independently when
  its session ends or changes. Task-shell cases cover both controls,
  independent Cancel and the distinct completed Plan selection hold.

<a id="bug-0414"></a>

- MODERATE - FIXED (2026-12-16). Close refusal left a stale Plan load in charge.
  Hold an open, type a search, then Close and refuse it before delivering
  the read. Plan waited for the old response and could lose the search on
  failure. Close now retires either read immediately and keeps its demand.
  The matrix checks late success and failure on Plan and Inventory, with
  one replacement read and one submission of the latest search.

<a id="bug-0413"></a>

- MODERATE - FIXED (2026-12-16). Fixed review outcome blocked task cleanup.
  A final unreadable selection reply left Close disabled even after
  Reload. The guard compared the native Plan session with an absent
  execution ID. Inventory also blocked cleanup after a fixed Restore.
  Retain the original task and session for explicit Close while fencing
  the old intent. Shell probes exercise Reload, refusal and retry without
  Execute or repeat selection, and Inventory checks Restore without replay.

<a id="bug-0412"></a>

- MODERATE - FIXED (2026-12-16). Recovery-owner omission.
  Execute ending with an unconfirmed outcome left Execute and Close blocked
  until an unrelated action read the task list. If the run had started, its
  progress, Pause and Cancel were missing. The host reconciles only on a
  listing (BUG-0406), but no page owner requested one, and a listing without
  an execution never settled the attempt. The session command owner now
  requests a fresh list and settles either answer. Shell tests cover both
  outcomes, a commitment without a task session, an overtaken earlier list
  and a failed list retried by selecting the task.

<a id="bug-0411"></a>

- MODERATE - FIXED (2026-12-16). Review replacement lost command ownership.
  Reload during delayed Pause could leave Resume and Close blocked after
  settlement. Reload during Plan again lost the Check label and hold.
  Reconstruction treated a checkable control as a fixed outcome and
  ignored the originating form. Replacements now retain ordinary control
  identity and derive Plan again from the live attempt. Shell tests
  interleave both replies with Reload and check settlement and call counts.

<a id="bug-0421"></a>

- MODERATE - FIXED (2026-12-16). Late Create observation race. A receipt replaced
  newer evidence with an empty task. List the child before Check, then close it,
  start a session or edit its batch draft. Check could reopen the tab,
  stop the newer drain or overwrite the draft. Create and Plan again now
  share bounded removal tracking. A receipt preserves a listed task and
  batch submission needs the unchanged blank child.

<a id="bug-0410"></a>

- MODERATE - FIXED (2026-12-16). Late Plan again reopened a closed task.
  List the new child, close it, then deliver the start reply with the next
  list unavailable. Unconditional adoption recreated the tab. The form
  now retains the original attempt across navigation and tracks removed
  plans while awaiting identity. Setup probes cover return to the origin,
  background admission and closure before delivery.

<a id="bug-0409"></a>

- MODERATE - FIXED (2026-12-16). Task observation regression.
  An overlapping list could restore a replaced session or removed task.
  Active progress could also outlive a terminal listing. The shell
  tracked some local mutations but missed intervening lists and release,
  and readers preferred old progress. List acceptance and release now
  invalidate outstanding reads. The record retires superseded progress
  and rejects late active snapshots. Tested replacement, removal, release
  and terminal progress in Inventory and the execution rail.

<a id="bug-0408"></a>

- MODERATE - FIXED (2026-12-16). Execution identity divergence.
  Losing Execute's reply and moving to Verify could strand Check and
  Close when a forced Plan read failed or was busy. Admission evidence
  also left an open destructive confirmation behind. The shell inferred
  execution from the current session or selection commitment. The task
  record now adopts the original execution ID across Verify. Matching
  evidence settles the attempt and dismisses its dialog. Tested terminal
  custody, late replies and a direct commitment without a task session.

<a id="bug-0407"></a>

- MODERATE - FIXED (2026-12-16). Concurrent start refusal mapping omission.
  A Setup start racing another admission could report a generic start
  failure even though the dispatcher definitively refused it before
  preparation. The service maps that task-only refusal at submission.
  The registry gives callers a fresh busy error and the bridge preserves
  actionable retry guidance. Direct callers keep the dispatcher exception.

<a id="bug-0406"></a>

- SEVERE - FIXED (2026-12-16). Execution response completion gap.
  A receipt read or publication exception during rollback could leave
  joined callers waiting indefinitely. A rejected attachment before
  delivery capture also left the Plan reserved. The registry completes
  every opened response and releases uncaptured reservations. After
  capture it preserves uncertain delivery for reconciliation by task
  listing against the original receipt. Tests cover both an admitted
  session with queued evidence and a failed admission.

<a id="bug-0405"></a>

- MODERATE - FIXED (2026-12-16). Execution admission settlement gap.
  Interrupting a lifecycle publication reply after dispatch could return
  a reviewed selection to editing even though a session had started.
  Both service routes inferred admission from completion of later work.
  They now freeze the same selection under one lock and settle it from
  the dispatch result. Tests interrupt both replies after receipt publication
  and race each route against the other on one reviewed plan.

<a id="bug-0363"></a>

- MINOR - FIXED (2026-12-28). Create recovery status retention. After a
  delayed New task opened, "Checking the original outcome…" stayed visible.
  This was the same missing settlement handling as [BUG-0429](#bug-0429).
  Its fix in `createBlankTask` clears a notice shown by that attempt when
  the original command settles. The task shell probe now checks the visible
  checking message and its removal when the confirmed task opens, for
  manual and startup creation.

<a id="bug-0350"></a>

- MINOR - FIXED (2026-12-04). Start refusal code mapping omission. Execute's
  lifecycle claim and the service's start replay bypassed the mapping every
  other start used, so their refusals reached the bridge as `internal_error`.
  The desktop could reach one: Execute losing follow-up eligibility after the
  registry's checks, now `task_unavailable`. Callers that go to the service
  directly could reach the rest: a command id reused for another intent and a
  changed-intent replay now give `command_conflict` (Plan again had answered
  `planning_refused`), and a replay after a failed close left settlement
  pending gives `task_unavailable`. Every start claim and replay now goes
  through one mapping table.

<a id="bug-0351"></a>

- MINOR - FIXED (2026-12-03). Execution follow-up admission gap. After a
  task's inventory Refresh, a failed Refresh or an execution that ended after
  publication, the lifecycle's `begin_task_followup` admitted a second
  execution claim when called directly. No supported route ran a plan twice,
  because the registry's own preconditions refused it. Cause: the guard
  compared the new claim with the task's latest start kind, which an
  inventory start overwrites. The lifecycle now refuses every follow-up claim
  once an execution session is recorded; only an exact receipt replays it.

<a id="bug-0332"></a>

- MODERATE - FIXED (2026-11-30). Integrity start revision race. Typing a
  search and immediately starting Verify could submit the search before
  Verify admission and change its reviewed revision. The native start then
  refused the requested work. The Inventory review retains the latest draft
  until admission settles and submits it against the current review. A
  refused start rereads the review before submitting the query. An uncertain
  start keeps the draft with the original attempt.

<a id="bug-0333"></a>

- MODERATE - FIXED (2026-11-30). Cancel confirmation lifetime mismatch.
  Leaving an armed Verify page and returning within five seconds allowed one
  click to cancel the running session. The hidden page retained its arm, and
  a subject change within Plan could also carry the arm across. The shared
  control disarms on page leave and subject changes while preserving its
  original deadline across ordinary progress renders.

<a id="bug-0326"></a>

- MINOR - FIXED (2026-11-27). Queued task status conflation. A task admitted
  but waiting to start, whether new or released by Resume all, read Scanning,
  Planning or Execution in progress with an animated bar, as if it were
  running; with M2-A8 such a wait can last a whole HDD scan. Found by
  independent review in the installed rail journey. Cause: the snapshot's
  pending session was worded from its kind, because `snapshotControlState`
  named only a released session pending and never a new one. Fixed by naming
  any stoppable session that is not resumable and has not run, or was
  released, pending, and wording it Waiting to start with an idle bar; the
  task-shell probe fails on the earlier wording.

<a id="bug-0123"></a>

- MODERATE - FIXED (2026-11-10). Input-target detachment. A task-rail repaint
  between pointer press and release can discard the user's Close click,
  leaving the task retained without a pending/refusal message. Cause:
  `rail.js` appended every existing row even when its order was unchanged,
  detaching the pressed button and suppressing the browser's click. A bounded
  native probe on packaged `cfeac2d9` reproduces this with the same enabled
  button and coordinates; both controls invoke the fixture Close callback once. The
  original resource-run timeout lacks the trace needed to prove this ordering.
  Fixed by leaving correctly ordered rows attached and moving only misplaced
  rows. Regression covers refresh/prepend and removal/reorder; the native
  press/render/release probe now retains focus and invokes the callback once.

<a id="bug-0124"></a>

- MODERATE - FIXED (2026-10-14). Accepted-activity adoption gap. After
  execution, Inventory Refresh can be refused despite a released session and
  current idle view. Cause: the browser adopts execution's new session but
  retains its original Plan request as the current request. The actual adapter
  guard witness proves only request equality fails. Fixed by adopting the accepted
  current request separately from retained Plan identity and fencing older task
  lists across execution/manual/ordinary starts. Distinct-ID/stale-list probes
  and both installed execution sizes complete real Refresh, superseded readiness
  and explicit selected ordinary verification; backend admission is unchanged.

<a id="bug-0125"></a>

- MODERATE - FIXED (2026-10-13). Closed kind-catalog omission.
  The browser rejected a genuine manual-verification terminal record and its
  co-batched events, preventing terminal observation and automatic release.
  Cause: TaskSummary and native registration admitted the new kind, but the
  separate SessionRecord validator retained its old kind/pause lists. Both lists
  now admit `manual-verify` with pause support. The canonical/wrong-capability
  corpus covers every registered kind, and the production drain journey runs
  with both Plan and manual terminal records. Unknown kinds remain refused.

<a id="bug-0126"></a>

- MODERATE - FIXED (2026-10-13). Read-guard session substitution.
  Execution-task Inventory refused public windows, details and view gestures
  during active or paused auxiliary verification, hiding live result overlays.
  Cause: its read guard required the current session's release after that session
  had replaced the already released original execution. Reads now rely on the
  retained original execution's terminal record and an existing publication;
  selection and mutation retain their current-session release requirements.
  Real manual pause/resume/cancel cases exercise public live reads and terminal
  zero/partial/full replacement while preserving Plan truth and exact Close.

<a id="bug-0127"></a>

- MODERATE - FIXED (2026-10-13). Scan/publication identity substitution.
  The M1-10 execution-task candidate safely refused missing-row acknowledge/restore
  until Refresh, despite publishing a complete target-ledger view. Cause: the
  service still required standalone scan metadata after execution-ledger views
  became valid publications without a scan. Visibility now holds the exact current
  request's lifecycle claim and validates the target through the retained original
  execution binding. Standalone tasks retain their scan/request check. Real missing
  rows exercise direct and refreshed execution views, exact replay, restore and
  Close without changing original Plan/execution truth or inventing scan provenance.

<a id="bug-0128"></a>

- MODERATE - FIXED (2026-10-13). Task-owned state cleanup omission.
  The M1-10 auxiliary-session candidate retained the original execution review
  after exact Close following manual/ordinary verification or Refresh. Repeated
  task creation could accumulate closed-task result graphs. Cause: retirement
  depended on the current session being the original execution, although that
  review belongs to the whole task. Final task retirement now releases all
  task-owned result slots independently of the current activity. Real-session
  Close regressions failed before the correction and pass afterward; manual
  pause/resume/cancel and empty terminal results retain their separate truth.

<a id="bug-0129"></a>

- MODERATE - FIXED (2026-10-02). Late start-receipt state regression. An
  unrelated task-list read can discover a new session before its start response
  arrives; if its drain then observes completion, the late receipt reset it to
  active/unreleased. A failed follow-up read left Refresh disabled and the scan
  shown as running. Cause: start adoption unconditionally assigned initial
  state even for the already observed session. It now preserves same-session
  observations while still advancing the task-list revision fence. A delayed
  receipt probe covers completion before response and failed reconciliation.
<a id="bug-0130"></a>

- MINOR - FIXED (2026-10-02). Stale feedback retention. Refresh
  admission promised a future result after completion or refusal, and refused
  scans without current details advised repeatedly reloading an unavailable
  projection. Cause: permanent admission prose and generic read-failure advice
  ignored the current scan/publication relationship. Confirmed admission now
  clears transient feedback; refused unavailable reads with a prior publication
  direct users to check the location/reconnect and Refresh. Ordinary read
  failures retain Reload guidance, and uncertain actions retain their recovery
  feedback. Frontend probes cover these distinct paths.

<a id="bug-0131"></a>

- MODERATE - FIXED (2026-10-02). Admitted-start identity loss. The desktop
  discarded a successful TaskStartView and relied on a later task-list read.
  A failed read left the old completed session visible; a pre-start list response
  arriving later could restore it and stop observation of the new active scan.
  Refresh could therefore call the old result the current completed scan, with
  an unavailable Retry suggestion. Initial Plan/Inventory and Plan again share
  the same admission path. Cause: admitted identity was neither adopted directly
  nor fenced against older list responses. Shared start adoption now publishes
  active identity, replaces the drain and invalidates older reads before optional
  list reconciliation. Fresh Plan requests stay distinct from execution.
  Failed/stale-list and Plan-again probes fail on the prior source and pass with
  the correction; the same-request execution transition remains covered.
<a id="bug-0132"></a>

- MODERATE - FIXED (2026-09-26). Delivery-clock sampling. Task rate/ETA used the
  time a drain reduced Progress rather than when the adapter accepted it.
  Delayed polling or a response retry therefore changed estimates for the same
  observed work. Each queued Progress now retains its sink-acceptance sample,
  independently of the linger deadline, through coalescing and byte admission.
  A historical-source witness produces about 0.20 B/s for a 10 B/s interval;
  real sink/drain tests preserve the rate through delayed and failed delivery.
<a id="bug-0133"></a>

- MODERATE - FIXED (2026-09-26). Presentation-fault head-of-line blocking.
  A structurally valid but semantically inconsistent Progress caused repeated
  drain failures, leaving a queued terminal record undelivered. Cause: cosmetic
  comparison failure shared the strict admission failure path. Named progress
  conflicts now clear uncertain display facts and retain a visible diagnostic;
  committed degradation logs an internal error while terminal delivery continues.
  Malformed values, response bounds and contradictory terminal records still
  fail strictly. A direct witness checks terminal receipt and session release.
<a id="bug-0134"></a>

- MODERATE - FIXED (2026-09-26). Cross-session presentation retention. The AB-8
  candidate retained a completed Plan snapshot when Execute replaced its session.
  Cause: page admission changed session identity without retiring presentation,
  then compared independent revision counters. A smaller execution's failed
  terminal record could be ignored while the rail still said Completed. Fixed
  by retiring presentation on admission, matching snapshot session identity and
  leaving revision admission in the bridge and preserving terminal handling.
  Page regressions cover the real transition and prevent Plan Gap from becoming
  execution history loss. Domain result and mutation authority were unchanged.
<a id="bug-0135"></a>

- MODERATE - FIXED (2026-09-26). Aggregate sampling domain fragmentation. The
  AB-8 native sampler treated each ordinary active-item handoff as a reset,
  suppressing rate and ETA throughout many-small-file execution. Cause: aggregate
  byte sampling inherited an item-identity continuity condition. Sampling now
  survives file handoff and outcomes, while same-item retry, phase, budget,
  control and Gap resets remain. A focused native witness failed before correction
  and now retains the independent expected rate across both handoff forms.

<a id="bug-0136"></a>

- MODERATE - FIXED (2026-09-24). Observation-recovery ownership loss. Exhausted
  browser drain recovery removed the exact task/session observation owner while
  the task remained visible. Controls and Close then rejected it locally, or an
  already pending Close waited indefinitely for missing terminal delivery.
  Cause: stopping delivery discarded its replay capability. Suspend and retain
  that owner instead; explicit Retry updates uses existing native re-observation
  from the last presented sequence and restores terminal delivery without
  restarting execution. Pending Close can settle; uncertain Close keeps its
  fence and exact retry. Terminal display/release retain distinct retry owners.

<a id="bug-0137"></a>

- MODERATE - FIXED (2026-09-24). Observation-loss state conflation. After task
  updates stopped, execution controls remained enabled and a locally rejected
  click reported an uncertain request despite dispatching nothing. Cause: drain
  loss only set temporary error text, leaving control availability unchanged.
  A persistent task flag now disables controls and guards stale callbacks while
  retaining last-known execution truth. Production callback/renderer probes
  cover zero dispatch and review refresh. The subsequent observation-recovery
  fix above replaces the initial app-close fallback with exact-session retry.

<a id="bug-0138"></a>

- MODERATE - FIXED (2026-09-24). Presentation-bound action ownership. Replacing
  an execution review during Pause/Resume/Cancel lost its pending state and later
  receipt, permitting duplicate requests and hiding refusals. Cause: control
  ownership lived on the replaced review object. Task/session-owned attempts now
  preserve pending and relevant result feedback across refresh, reject obsolete
  replies and guard duplicate dispatch. Production-module interleavings cover
  accepted, refused and uncertain replies plus authoritative state, terminal
  and session changes; ordinary byte progress does not erase a refusal.

<a id="bug-0139"></a>

- MODERATE - FIXED (2026-09-14). Terminal-record discriminant gap.
  An execution could finish Refused while its task still appeared active and could
  not release. Cause: native and browser task-record validators retained older
  kind/capability restrictions. They now accept exactly plan and inventory records
  without pause support and execution records with pause support, preserving
  session/result validation. Producer-consumer tests and the installed execution
  trace verify terminal delivery, release and service retirement.

<a id="bug-0140"></a>

- SEVERE - FIXED (2026-09-14). Task-retirement admission race. A released Plan
  task used the same delivery-closing flag for terminal-session release and
  explicit task Close. Execute could reserve a follow-up before Close, then its
  delivery factory could clear Close's flag and admit execution after the user
  had retired the task; concurrent Plan views and selection calls also lacked a
  consistent retirement fence. Fixed with distinct adapter and application
  retirement state plus atomic Close/follow-up ordering at both owners. Close-
  first now refuses every Plan consumer without Dispatcher submission;
  follow-up-first makes the original-session Close stale. Unconfirmed close and
  failed follow-up restore retry truth, while confirmed cleanup failure retains
  exact Close recovery. Plan again now reserves the source transition, while an
  admitted exact replay resolves before a retired source lookup and repeats no
  native work. Deterministic barriers cover both orderings, claim exclusion,
  rollback, two Close waiters, and source retirement.

<a id="bug-0141"></a>

- MODERATE - FIXED (2026-09-14). Queued-option aliasing. Add pair retained
  paths but no settings snapshot, so later form edits changed queued rows'
  displayed semantics and the options used to create their plans. Batch start
  also overwrote every queued row with one current-form snapshot. Fixed by
  cloning settings at Add pair, displaying row-owned values and canonicalizing
  each row separately. Regression coverage includes nested options, mixed
  settings, removal during preparation, row-local refusal and exact retry.
  Plan review remains required before execution; no filesystem mutation occurs
  merely from queueing or creating these plans.

<a id="bug-0142"></a>

- MODERATE - FIXED (2026-09-02). Plan-selection retirement race. A selection
  mutation could read a retained plan, lose a race to successful `drop_plan`,
  then return the existing `KeyError` while leaving unreachable selection
  state and its mutation receipt until shutdown; repeated races could
  accumulate memory. Persisted bytes, filesystem effects, and later readers
  remained correct because every reader rechecked runtime plan truth. Cause:
  `_selection_state` installed or refreshed service state after its initial
  runtime read without revalidating plan liveness. Fixed by revalidating
  outside `self._lock`, retiring only the exact stale state while preserving
  successors and receipt lineage, and retrying observed replacements. A
  deterministic barrier proves no stale state, receipt, effect, or
  same-command replay remains.

### Desktop bridge and native-owner lifecycle

<a id="bug-0143"></a>

- MODERATE - FIXED (2026-11-06). Dead-page shutdown dependency. After the
  pilot renderer crashed, the host failed to close within 130 seconds despite
  a durably completed sync. A controlled crash captured the native return
  worker and close-status update waiting inside pywebview's script evaluator.
  Even a direct WebView2 script task can remain pending after process loss.
  The host now wakes script waits on confirmed browser or main renderer exit.
  Subframe failures and unresponsiveness leave those waits intact. Closure
  still requires admitted workers to exit. The same native crash during a
  reply now reaches `shutdown.complete` and exits with code 0.
<a id="bug-0144"></a>

- MINOR - FIXED (2026-10-02). Native observation budget mismatch. The existing
  live host witness could time out after correctly canceled navigation because
  its local native-completion and worker-join waits ended before the matching
  event arrived. Cause: ten-second local waits did not accommodate observed
  completion latency within the existing sixty-second scenario bound. A bounded
  diagnostic retained matching unsuccessful completions after 17.7/13.3 seconds
  and passed the original semantic assertions. The three local waits now allow
  forty seconds; whole-scenario containment, event identity/order, cancellation
  and bridge/source assertions are unchanged. No product latency claim is added.
<a id="bug-0145"></a>

- MODERATE - FIXED (2026-09-26). Recovery-owner omission. A fixed-unknown
  execution admission left the Plan review status blank, or showing ordinary
  plan feedback after reconstruction, although Execute and Close stayed fenced.
  Cause: the renderer selected the execution handle only while submitting,
  then fell back to the unrelated review handle when the attempt became uncertain.
  Plan review now selects the retained uncertain execution handle in both views.
  Page probes cover handle/message routing and unchanged control fences; bridge
  probes own the actual recovery wording and state policy.

<a id="bug-0146"></a>

- MODERATE - FIXED (2026-09-26). Delivery-state conflation. A rejected direct
  command followed by pending observation claimed to await an automatic result,
  although only Check could recover it. Repeated unavailable observations offered
  no alternative, and invalid matching result data appeared as communication
  loss. Cause: feedback retained neither delivery liveness nor validation failure.
  The original attempt now owns recovery feedback, offers Check or normal
  close/reopen guidance, and classifies a matching invalid final result as
  noncheckable fixed-unknown with `invalid_result` and cleanup ACK: native cannot
  repair its retained bytes. Communication loss still permits late valid-result
  adoption; page ownership, effect fences and the no-replay rule remain in force.

<a id="bug-0147"></a>

- MODERATE - FIXED (2026-09-26). Cleanup/result coupling. A valid asynchronous
  recent-pairs result could be reported as a transport failure when admission
  or completion cleanup ACK failed, while observed mutations adopted the same
  valid delivery. Cause: ordinary async adoption awaited cleanup success.
  Capture/adoption now precedes best-effort ACK for both paths; exact identity,
  two-attempt cleanup, the five-second read deadline and late cleanup remain.
  Controlled ACK refusal covers both phases and command classes without replay.

<a id="bug-0148"></a>

- MINOR - FIXED (2026-09-10). Obsolete native-return delivery. A delayed
  create or terminal-release response crossed a document reload, then pywebview
  6.2.1 invoked the destroyed JavaScript callback outside its exception boundary.
  Command effects remained intact, but native callback tracebacks failed headed
  acceptance. The host now consumes one post-handler worker-local generation
  marker: skip an obsolete return, or contain only a `JavascriptException`
  concurrent with generation retirement. Stable-generation JS errors and non-JS
  failures propagate; receipts and true worker-exit custody remain unchanged.
  Pinned-worker controls and the installed-wheel create/release reload witness
  pass with strict empty stderr. This contains obsolete delivery, not an atomic
  JavaScript execution fence or a new asynchronous command boundary.
<a id="bug-0149"></a>

- MINOR - FIXED (2026-09-05). Receipt-cleanup trust conflation. An off-origin
  native call returned the exact structured refusal with a response token, but
  the same origin check rejected its cleanup acknowledgment; JavaScript then
  replaced the cloned refusal with generic transport uncertainty. Fixed by
  making an exact existing-token acknowledgment independent of document trust.
  It grants no dispatch authority, and worker exit remains mandatory before
  capacity is reaped. Native and browser regressions preserve recognizable
  refusal, zero handler calls, exact-token ownership, and duplicate-receipt
  refusal.
<a id="bug-0150"></a>

- MINOR - FIXED (2026-09-03 - 2026-09-05). Headed accessibility target expiry.
  The off-origin UI Automation provider could expire between root acquisition
  and descendant lookup, and the probe treated that transient as an
  infrastructure failure. Fixed by loading UIA once, reacquiring the exact
  process-owned window tree on every attempt, and retrying only
  `ElementNotAvailableException`. Timeout evidence retains transient and
  successful-read counts plus value-only error details; the parent hard
  deadline and exact-text acceptance remain unchanged.
<a id="bug-0151"></a>

- MINOR - FIXED (2026-09-03). Adapter-surface interception drift. After the
  bridge moved to task-port methods, the installed-wheel fixture still patched
  the valid session-oriented methods, so interception was inert and its recorder
  stayed empty. Fixed by intercepting the four task-port methods and bridge
  drain, preserving delivery-factory/task identity, unwrapping native response
  custody, and excluding only exact native acknowledgements.
  The old symbols still existed, so patch installation succeeded even though
  they were no longer on the call path; lint, types, and `raising=False` audits
  could not detect the lost observation.
<a id="bug-0152"></a>

- MINOR - FIXED (2026-09-05). Delayed-return observer aliasing. The BR-G-30
  fixture labeled any concurrent `evaluate_js` script containing the callback
  table after handler completion as the delayed result, so unrelated renderer
  traffic could create duplicate events. Fixed by correlating the interception
  with the serialized `returned-delayed_return` value and retaining one
  terminal observation. Reinjection, callback loss, and the working
  post-navigation bridge remain the asserted behavior.
<a id="bug-0153"></a>

- MODERATE - FIXED (2026-08-29). Orphan analytical admission. Desktop startup
  refused every runtime outside one exact CPython patch, GIL, and allocator
  profile even though no object model, validator, or acceptance evidence could
  justify that restriction. Cause: model-dependent assumptions became launch
  policy without ratified authority. Fixed by removing the gate and restoring
  the lower-bound-only Python
  metadata policy, and retaining exact runtime profiles only as measurement
  qualifiers; native dependency and WebView2 compatibility gates remain.
<a id="bug-0154"></a>

- MODERATE - SUPERSEDED (2026-08-27; superseded 2026-10-01). Response-copy
  ownership gap. Responses are charged against the 8 MiB canonical-JSON wall
  through worker exit and browser receipt, but CLR/WebView2/browser copies are
  not. Cause: ingress and Python-worker bounds were reused for every output
  copy. Per-encoding charges are the object-graph certificate DEFENSE §1.3
  retired; the 64-exchange and 8 MiB walls remain the owner bounds. Pinned
  pywebview's triple escaping makes the CLR UTF-16 script 2× canonical bytes
  for ASCII, 6× for `"`/CJK, 8× for `\`/`'` and 9× for astral characters:
  about 72 MiB per response and 4.5 GiB for 64, plus Python/V8 copies. Only
  the trusted page can drive this, real responses are KB-low MB, and the worst
  consequence is host OOM without false durable state; an aggregate byte budget
  would add false `bridge_busy` refusals. Reopen if return encoding or a wall
  changes, or SH-G-15 attributes growth to native return copies.
<a id="bug-0155"></a>

- MODERATE - FIXED (2026-08-28). Document-generation custody accumulation. A
  reload reconstructed the post helper while queued callbacks, encoded values,
  and sent appearance/readiness values had no page-acknowledged retirement, so
  repeated generations could retain stale native and Python owners or post into
  a successor document. Cause: dispatch completion stood in for browser receipt
  and document identity was sampled too late. Fixed with one reused epoch-bound
  channel, exact required/replaceable acknowledgment shapes, one in-flight plus
  two queued slots, synchronous replacement retirement, and hostile stale-sink
  regressions. Native/browser byte charges are disposed in the SUPERSEDED
  entry above.
<a id="bug-0156"></a>

- MINOR - FIXED (2026-08-28). Surface-settlement waiter abandonment. Repeated
  readiness requests replaced an unresolved appearance waiter without invoking
  it, while close and partial attachment simply cleared the last callback.
  Cause: a callback list was narrowed to one slot without a terminal supersede
  contract. Fixed by completing every superseded, closed, or aborted waiter
  once with a stale outcome outside the controller lock; only the latest waiter
  remains retained until settlement.
<a id="bug-0157"></a>

- MODERATE - FIXED (2026-08-27). Observation stream accumulation. Repeated
  Gap recovery retained every closed stream until the session observation was
  removed, so valid long-running sessions grew with recovery count. Cause: a
  cleanup history doubled as stream ownership. Fixed by retaining only the
  current stream, synchronizing stop and replacement adoption, and closing
  retired/rejected streams outside the observer lock. Weak-reference churn and
  both stop/adopt orderings preserve close-before-join and retry behavior.
<a id="bug-0158"></a>

- MODERATE - FIXED (2026-08-28). Premature return-custody retirement. The
  admitted-handler ceiling released positions before pywebview serialized and
  the browser detached replies, permitting accumulated return graphs and
  shutdown before either owner finished. Cause: domain-call completion and then
  worker exit stood in for end-to-end delivery. Fixed by retaining each native
  position until its exact thread exits and its exact browser receipt arrives;
  reload retires the old generation atomically. Direct Python calls retain
  call-return semantics; pre-admission threads and renderer allocation remain
  outside this bound.
<a id="bug-0159"></a>

- MODERATE - FIXED (2026-08-28). Native receipt token collision. A refused
  second native call could expose an earlier response's colliding token because
  return wrapping checked only token membership, allowing its acknowledgment to
  release the wrong custody. Fixed by creating one per-call custody object and
  exposing a token only when the retained map holds that exact object. Collision
  now returns an unreceipted `bridge_busy` response.
<a id="bug-0160"></a>

- MODERATE - FIXED (2026-08-28). Response-refusal queue loss. A task drain
  removed reliable updates and advanced delivery state before the bridge could
  reject an over-8-MiB response, so retry could not recover the refused truth.
  Cause: queue mutation preceded complete response admission. Fixed by
  capturing every source occurrence once into one incrementally byte-admitted
  prefix and committing only that longest nonempty prefix. A singular maximum
  reliable event still fits, and terminal delivery is earned only when its
  record is in that prefix.
<a id="bug-0161"></a>

- MODERATE - FIXED (2026-08-28). Response-capture reentry. A hostile queued
  body could synchronously offer or drain again under the reentrant task
  condition, replacing captured entries, popping undelivered successors,
  duplicating reliable updates, or self-waiting at capacity. Fixed by making
  hostile traversal an exact same-task mutation boundary: reentrant offer,
  drain, release, and close refuse before mutation or waiting.
<a id="bug-0162"></a>

- MODERATE - FIXED (2026-08-27). Unused callback retention. Every synchronous
  pywebview return left a new UUID-to-None entry in the window's callback
  registry, so completed calls caused lifetime growth. Cause: the pinned
  runtime stored synchronous placeholders that no return path consumed. Fixed
  with a window-local registry that discards only None writes while preserving
  asynchronous callback lookup and deletion. Pinned-source and actual-runtime
  tests guard that dependency assumption; a runtime upgrade must revalidate it.
<a id="bug-0163"></a>

- MINOR - FIXED (2026-08-26). Cross-version gate aliasing. The unreachable
  private browser seam accepted v5-stamped numeric-v4 bodies and rejected v4,
  while source gates could find legacy text instead of the live route. Cause: a
  shared version constant and overbroad source slices conflated retained and
  current contracts. Fixed by isolating the live route and its exact version;
  the consolidation pass later removed the redundant body-schema mirror while
  retaining wrong-version batch refusal and reducer regressions. No legacy
  route was added.
<a id="bug-0164"></a>

- MINOR - FIXED (2026-08-26). Producer-fixture drift. Separate Python public
  view witnesses and browser literals could stay green while the real codec
  drifted away from JavaScript. Cause: no differential check passed the actual
  Python primitive projection to the packaged consumer. Fixed by binding all
  seven event families and relevant public-view witnesses through that projector
  and the live event arm. The consolidation pass retained those positive
  producer witnesses while persistence and transport/reducer negatives remain
  with their real boundaries.
<a id="bug-0165"></a>

- MODERATE - FIXED (2026-08-26). Shallow view admission. Exact dataclass wrappers
  could carry old-version events, malformed nested results, or result-free
  terminal records through Python task drains and bridge serialization. Queue
  consumption and terminal-delivery receipts could precede semantic refusal,
  while the browser accepted null terminal results and released session custody.
  Cause: outer type checks substituted for the required boundary checks. Current
  enforcement keeps event transport/session/sequence checks, whole-candidate
  admission before drain mutation, and exact result-bearing terminal gates;
  body semantics stay with supported producers and persistence decode. Valid
  result-free recovery snapshots do not earn receipts, and replay invalidation
  does not revoke a prior validated delivery receipt.
<a id="bug-0166"></a>

- MODERATE - FIXED (2026-08-25). Execution-authority state conflation. The
  accepted desktop design permanently froze a committed selection even when
  submission failed or the attached attempt terminated `unrun`, making its
  documented subset-retry and result-replacement path unusable. Cause: immutable
  plan evidence, mutable selection authorization, and consumed execution
  authority shared one terminal meaning. Fixed by reopening the unchanged
  plan's selection at a new revision after submission failure or `unrun`,
  minting a fresh commitment for retry, and freezing permanently only at the
  first `ran` result.
<a id="bug-0167"></a>

- MODERATE - FIXED (2026-08-25). Display-path reactivation authority. A new
  plan requested from an unrun task had no ledger-derived recent pair and could
  only reuse `ReviewedLocation.display`; after drive-letter reassignment that
  spelling could identify a different volume. Cause: presentation text was the
  only proposed bridge from retained review evidence back to Setup admission.
  Fixed with `activate_task_pair`, which resolves both reviewed volume
  identities and relative paths afresh, publishes two slots only when both
  accept, and creates a separate default-selection task without carrying old
  authorization.
<a id="bug-0168"></a>

- MODERATE - FIXED (2026-08-22). Post-Gap phase-authority conflation. After a
  Gap, the first self-described Progress established only lossy phase context,
  but the reducer treated it like reliable `PhaseChanged` authority and rejected
  a later valid phase when the intervening change was outside replay; atomic
  preflight could also withhold reliable siblings. Fixed by locking phase only
  under reliable authority, resetting progress-only temporal state on a newer
  self-described phase, retaining same-phase regression checks, and proving
  whole-batch refusal plus exact clean replay in the executable Node gate.
<a id="bug-0169"></a>

- MODERATE - FIXED (2026-08-22). Live event-version erasure. The bridge's
  `SessionEventView` discarded the core envelope version, leaving JavaScript to
  infer an exact live Progress contract only from body keys and inviting future
  history rows to reuse a current-live validator. Fixed by carrying the nested
  core event version, requiring exact live v4 through a deliberately named
  live-only validator, and keeping mixed persisted v3/v4 `HistoryEventView`
  validation version-dispatched per row.
<a id="bug-0170"></a>

- MINOR - FIXED (2026-08-21). Executable consumer-evidence omission. The
  ordinary suite checked packaged Progress behavior through source-text tokens
  while its actual JavaScript behavior lived in an optional Node probe,
  so dead or unconditional validation could pass when Node was unavailable.
  Fixed by making the packaged drain-manager probe non-skippable, resolving an
  explicit `NAMISYNC_TEST_NODE` before `PATH`, and executing transport/reducer
  batch rejection plus clean reliable replay. At that fix, the other Node
  probes remained supplemental. The current suite also requires public
  event-v5 consumer probes; `TESTS.md` owns the unmarked-required versus
  `supplemental_node` policy. Installed WebView2 still owns named browser-
  behavior acceptance.
<a id="bug-0171"></a>

- MODERATE - FIXED (2026-08-19). Partial-attachment rollback gap. If `loaded`
  event registration failed and removal of the already-installed `before_load`
  handler also raised, appearance configuration escaped without aborting its
  controller. The window retained the bound callback after configuration was
  reported failed; once cosmetic binding preceded attachment, it also retained
  a live subscription. Cause: inline handler removal could short-circuit all
  remaining resource retirement. Fixed by fault-isolating removal, always
  aborting partial attachment, closing the cosmetic subscription exactly once,
  and invalidating the controller so a retained handler is inert.
<a id="bug-0172"></a>

- MINOR - FIXED (2026-08-17). Headed-evidence replacement contention. Headed
  children repeatedly replaced one live JSON snapshot while parents polled and
  opened it, so Windows delete sharing could reject an otherwise correct final
  publication and force every new witness to copy a retry loop. Fixed with one
  tests-only immutable milestone protocol: closed same-directory temporaries
  publish `ready` or `failure`, then `final`, without replacing an observed
  file. Parents read each canonical bounded record once; held-file evidence
  proves final publication is independent of the open ready handle. Atomic
  per-invocation benchmark reports remain separate measurement artifacts, not
  milestones.
<a id="bug-0173"></a>

- MODERATE - FIXED (2026-08-17). Raw-readiness supersession race. On initial
  injection the bridge listener could resolve raw API readiness before the app
  listener rejected its old startup epoch, allowing that stale attempt and its
  required rerun to dispatch `shell_ready` for one native generation. Native
  acknowledgement was idempotent, but the fresh attempt could then be refused
  and never mark the JavaScript bridge operational. Fixed by rechecking epoch
  ownership after every raced readiness wait; a bridge-first pending-readiness
  probe proves the superseded attempt sends no acknowledgement.
<a id="bug-0174"></a>

- SEVERE - FIXED (2026-08-17). Document-readiness admission gap. The
  desktop marked ordinary bridge commands available after native load, and
  kept them open across reload, even when the current packaged receiver had
  not acknowledged initialization or its first appearance message could not
  be posted. Fixed with a five-second current-generation gate joining native
  load, `shell_ready`, safe base-surface settlement, and a neutral host
  challenge/page `readiness_echo` roundtrip before normal admission. The nonce
  is unlogged liveness evidence, not authorization. Appearance publication is
  degradable and orthogonal; only unconfirmed rollback after native surface
  mutation refuses. Timeout, reload, close, and queued callbacks cannot settle
  a later document.
<a id="bug-0175"></a>

- MODERATE - FIXED (2026-08-17). Appearance observation ordering race.
  Independent callback-thread reads let an older Windows snapshot queue after
  a newer one and receive the newest publication revision; the initial read
  also preceded subscription. Fixed by subscribing before the mandatory read
  and coalescing generations into one UI-owned current-state drain. Each UI
  turn handles one generation and defers newer work, so sustained events yield;
  dispatch/read failures remain recoverable and close invalidates queued work.
<a id="bug-0176"></a>

- MODERATE - FIXED (2026-08-17). High-contrast composition evidence gap. The
  headed materials case injected a native high-contrast snapshot but left the
  renderer in normal-color mode, so it could claim palette coverage without
  exercising the production forced-colors branch. Fixed by activating CDP
  `forced-colors` in that same clean-wheel WebView2 child and comparing body and
  card styles with independently resolved `Canvas`, `CanvasText`, and
  `ButtonBorder` values while retaining every native Mica-off assertion. This
  is a composition witness, not a real Windows contrast-theme toggle witness.
<a id="bug-0177"></a>

- MODERATE - FIXED (2026-08-17). Selected-state forced-color mismatch. Enabled
  selected/current task cards resolved their background to `Highlight` but
  inherited `CanvasText` at rest and focus, so contrast-theme text could lose
  its intended foreground pairing. Fixed by binding those cards to
  `HighlightText` under forced colors, suppressing their decorative shadow,
  and retaining `GrayText` for disabled cards. Static and clean-wheel gallery
  evidence covers both selectors, all enabled states, exact system colors, and
  text contrast; ordinary transparent, hover, and press behavior is unchanged.
<a id="bug-0178"></a>

- SEVERE - FIXED (2026-08-17). Startup-refusal authority gap. An initial,
  pre-open appearance or guard refusal attempted window destruction while the
  exposed dispatcher was still accepting; if public destruction threw or
  returned without closing, the real GUI loop could remain alive with trusted
  command authority. Fixed by rejecting dispatch and waking the registry
  before presentation teardown, making the refusal transition idempotent,
  checking the closed event, and posting one owner-bound `WM_CLOSE` after a
  failed or ineffective public destroy. Both close paths may still fail, but
  authority then remains rejected. Manual or later native closure lets the GUI
  loop return, after which the startup-refused finalizer runs.
<a id="bug-0179"></a>

- MODERATE - FIXED (2026-08-17). Selected-state boundary-token substitution.
  Selected and current task cards used the subtle neutral boundary that belongs
  to quiet surfaces, leaving their actionable edge below the 3:1 non-text
  contrast requirement in light mode. Fixed with the opaque selected surface,
  accessible neutral boundary, retained elevation/focus, and distinct
  forced-colors hover/press outlines. Transparent unselected rest cards remain
  intentionally boundary-free and outside that selected-state assertion.
<a id="bug-0180"></a>

- MODERATE - FIXED (2026-08-17). Renderer API floor mismatch. The packaged
  shell used `Object.hasOwn`, reflected `role` properties, and
  `crypto.randomUUID` even though the admitted WebView2 floor predates those
  APIs. Icons, accessibility roles, and every command requiring an opaque id
  could therefore fail on a supported runtime. Fixed with own-property calls,
  explicit role attributes, and `getRandomValues`-backed 32-hex identities,
  plus a shipped-asset floor guard and supplemental/real-browser evidence.
<a id="bug-0181"></a>

- MODERATE - FIXED (2026-08-17). Passive viewport resize paging gap. The
  virtual tree reconciled its mounted window after scroll and commit but not
  after a layout-only viewport resize, so newly exposed rows could remain a
  blank spacer until another interaction. Fixed with one per-root
  `ResizeObserver` feeding the existing coalesced viewport frame; it creates no
  paging authority. Its idempotent controller disposal disconnects observation,
  removes root listeners, invalidates pending work, and makes a queued frame
  inert before root removal. Direct-module and installed-wheel WebView2
  witnesses grow a settled two-row viewport to four without scrolling, prove
  the newly exposed index is covered, then prove disposal admits no later page.
<a id="bug-0182"></a>

- MINOR - FIXED (2026-08-14). Acceptance drift-guard omission. Ordinary
  suites exercised the real current-source custody shape but checked only
  positive size, plausible density, and component/union relations; the frozen
  ceiling was applied only to committed or synthetic datasets. A retained view
  could therefore grow past the accepted bound without failing current-source
  tests. Fixed with a separate one-child live drift guard that authenticates
  the unchanged ceiling contract and applies 1,966,080 bytes to both ordinary
  and maximum no-`Gap` custody. The verdict-free runner and blob-pinned
  acceptance validator remain unchanged.
<a id="bug-0183"></a>

- MODERATE - FIXED (2026-08-14). Progress wakeup-coalescing race. An attentive client
  could return and rearm once per progress snapshot, making adapter coalescing
  schedule-dependent and multiplying cross-runtime work. Cause: the waiter
  returned for any nonempty queue and retained no task-owned first-availability
  deadline across replacement, supersession, or retry. Fixed with one capped,
  non-sliding 150 ms progress-only deadline; reliable, `Gap`, terminal,
  recovery, close, and supersession still wake immediately. The 175 focused
  drain/command/host regressions cover cadence, stale custody, races, ordering,
  and unchanged cursor behavior. With an active long poll, the first detailed
  progress value intentionally may wait the full 150 ms; command receipt and
  reliable running-state feedback bypass it. Recurred at `2f2fb526`, when
  snapshot reads dropped this deadline and the later 25 ms result batching,
  and small-file copies again cost about one read per file. Fixed
  (2026-12-18) with one fixed 25 ms hold in the host read for progress and
  item results. Tests cover the hold and each change that ends it.
<a id="bug-0184"></a>

- MINOR - FIXED (2026-08-14). Measurement-boundary conflation. The headed
  harness retained every decoded browser sample, repeatedly serialized growing
  producer documents inside the measured child, admitted a wrapper rather than
  the actual host to the Job, and let one 16 MiB whole-Job line decide the event
  result. Cause: evidence collection, process membership, transport custody,
  and runtime acceptance had no separate owners. Fixed with bounded streamed
  SHA-256-manifested browser/producer evidence, post-exit final assembly,
  pre-composition direct-Job child admission, and per-PID role/private-byte plus
  thread/handle/topology diagnostics. Event acceptance is now independent of
  diagnostic completeness; whole-runtime acceptance remains undefined.
<a id="bug-0185"></a>

- MINOR - FIXED (2026-08-14). Reserved-capacity starvation. The bounded
  browser reporter reserved only four pending sample batches, so four tasks
  reaching terminal together could fill that allowance with ordinary reports
  and make a valid terminal callback throw before presentation. Fixed by
  retaining the four-batch ordinary limit while reserving a separately bounded
  16-batch total for the known terminal-adjacent burst; terminal reports remain
  isolated below bridge ingress size and cannot be mistaken for product loss.
<a id="bug-0186"></a>

- MINOR - FIXED (2026-08-14). Measurement-domain conflation. The old
  SH-G-8 evidence charged the complete headed Job, while its Python diagnostic
  mixed subject-scaled terminal results and short/shared values into queue
  custody. Cause: transport custody, completed artifacts, and whole-runtime
  containment shared one memory predicate. Fixed with path-local,
  identity-deduplicated queue sizing, disjoint realistic corpora, and real
  production-deque calibration/holdout runs. The independent three-process
  holdout passed at 1,351,794 ordinary and 1,513,014 exact-maximum bytes against
  the frozen 1,966,080-byte ceiling, with exact source/runtime/dependency
  authority plus no-`Gap`, ordering, 128/64/64, cleanup, and terminal truth.
  This closes SH-G-8 and BR-G-42 event/transport custody only. BR-G-45 is now
  retired; scoped SH-G-15 resource and leak/growth acceptance remains open
  and untested by this evidence.
<a id="bug-0187"></a>

- MINOR - FIXED (2026-08-13). Protocol authority split. Active
  documents delegated exact errors and retry rules to `obsolete/M1_SHELL.md` while also
  retaining stale command, sequence, and lifecycle summaries, so reviewers
  could follow incompatible contracts and SH-G-8 appeared closed without its
  normal-envelope evidence. Cause: the Stage 6 delivery plan was promoted into
  a second protocol authority after `obsolete/M1_BRIDGE.md` had already settled the
  seam. Current protocol authority is `BRIDGE.md`. The original fix made M1_BRIDGE the sole bridge/BR-G authority, reducing
  `obsolete/M1_SHELL.md` to delivery/package/SH-G ownership, and correcting active links
  and status. Numeric-hole, `start_plan`, and installed real-WebView2 browser
  witnesses have landed. Realigned SH-G-8 later closed under its separate
  transport-custody contract rather than the former whole-Job predicate.
<a id="bug-0188"></a>

- MODERATE - FIXED (2026-08-13). Cross-lifetime cleanup coupling. Appearance
  authority was retired during task quiescence before `service.close()` proved
  terminal completion. An incomplete
  or exceptional close correctly leaves the window open for retry but silently
  loses future theme, accent, and high-contrast observation. Cause: task-owned
  observations and window-owned appearance shared one cleanup hook. Fixed by
  keeping appearance live until complete service shutdown, then closing it once
  immediately before destruction.
<a id="bug-0189"></a>

- MODERATE - FIXED (2026-08-13). Fallback-state evidence conflation. Opaque
  fallback could be white in dark mode and report success after only the form
  background landed while full-client glass
  and a transparent WebView controller remained. Cause: fallback ignored the
  captured theme and collapsed backdrop, glass, form, and controller evidence
  into permissive booleans. Fixed with theme-correct Fluent canvases and an
  opaque claim based only on sufficient structured landing evidence; a later
  unconfirmed reapply publishes a truthful `degraded` state whose CSS base is
  opaque rather than retaining the prior material claim.
<a id="bug-0190"></a>

- MODERATE - FIXED (2026-08-13). Implementation-derived contract drift.
  A new 256-byte field cap rejected ordinary literal searches even though the
  external request envelope already had a 65,536-byte ceiling, while every
  anchor call rebuilt a complete id map and the exact DTO forced a second full
  120,000-node tree. Cause: implementation-specific limits and adapters were
  promoted into requirements without boundary or scale evidence. Fixed by
  restoring the 65,536-byte field ceiling, direct workflow-node view, and indexed
  O(chain-depth) anchoring.
<a id="bug-0191"></a>

- MODERATE - FIXED (2026-08-13). Tree-widget behavior gap.
  The renderer advertised
  `tree`/`treeitem` roles but exposed no Tab stop, active descendant, keyboard
  navigation, or off-DOM sibling metadata, so keyboard and assistive-technology
  users could not operate or perceive the virtual hierarchy. Cause: tests
  asserted role strings and focusable landmarks instead of widget behavior.
  Fixed with server-derived structure, an exact Python-owned wire view, and one
  operable recycled focus model.
<a id="bug-0192"></a>

- SEVERE - FIXED (2026-08-17). Review-text layout-control injection.
  Filesystem display text rendered inertly with `textContent` but could still
  carry bidirectional, isolation, line, and invisible controls that reorder or
  hide the operation a reviewer believed they were approving. Cause: the XSS
  defense treated non-executable text as presentation-safe and its headed test
  required every hostile label to remain byte-exact in the DOM. Fixed at the
  filesystem-only render sink by mapping the exact defended set and literal
  marker delimiters to injective `⟦U+XXXX⟧` markers, isolating each label, and
  retaining raw filename display in workflow, wire, and search while callbacks
  receive raw opaque node ids. Installed DOM and accessibility evidence proves
  exact markers, no surviving active controls, exact ordinary Unicode/long
  text, and raw ids;
  `DEFENSE.md` owns the narrower confusable-text residual.
<a id="bug-0193"></a>

- MODERATE - FIXED (2026-08-17). Projected-parent accessibility drift.
  Empty inventory roots and folders retained only by their own filter match
  exposed `aria-expanded=true` and a disclosure even though the active tree
  contained no child row. Cause: expansion was derived from the workflow
  container bit rather than the filtered projection. Fixed with immutable
  retained-child metadata: only projected parents emit Boolean expansion;
  leaves and containers with no retained child emit `null` and no disclosure.
<a id="bug-0194"></a>

- MODERATE - FIXED (2026-08-17). Virtual-tree interaction ownership gap.
  Keyboard navigation changed the active descendant without ensuring its row
  stayed inside the scroll viewport, while the visible disclosure had no
  pointer-owned toggle path and bubbled to row activation. Fixed with exact
  fixed-row reveal math and a disclosure listener that stops propagation,
  focuses the tree, and requests one toggle without activation. A projected
  end node remains inert, and callback failure cannot leak into row activation.
<a id="bug-0195"></a>

- MODERATE - FIXED (2026-08-17). Virtual-window request omission. The tree
  exposed full-height spacers but did not convert user scrolling into a missing-
  window request, leaving a blank viewport and an offscreen active descendant.
  Cause: paging existed only for keyboard navigation. Fixed with one passive-
  scroll/animation-frame owner that maps the final viewport to a missing global
  index, owns the request generation, preserves external projection priority
  and scroll position, rejects stale commits before reading them, and moves only
  presentation focus to a fully visible row. The request binds its viewport
  snapshot, so a valid narrow response cannot start an automatic edge-to-edge
  retry loop while that viewport remains unchanged.
<a id="bug-0196"></a>

- MINOR - FIXED (2026-08-13). Presentation-state acceptance drift.
  The entire task rail inherited an opaque generic card, neutral hover/pressed
  and primary rest/pressed states collapsed visually, and dialog exit motion was
  absent while selector-only tests claimed closure. Cause: reduced requirements
  were committed with implementation-mirroring tests. Fixed with a
  transparent rail/task rest surface, distinct Fluent/Windows states, real exit
  behavior, and computed/pixel headed evidence.
<a id="bug-0197"></a>

- SEVERE - FIXED (2026-08-13). Bridge object-capability exposure. Passing the
  dispatcher as `js_api` let pywebview recursively discover receiver members,
  so underscore-prefixed bridge state was not a security boundary and crafted
  raw WebMessages could name private call paths. Fixed by creating the window
  with no `js_api` object and exposing one function-only `dispatch` entry.
  Ordinary and real-WebView2 probes send private dotted names and confirm that
  no private receiver or document mutation is reachable.
<a id="bug-0198"></a>

- SEVERE - FIXED (2026-08-13). Unbounded exposed-call admission. Pinned
  pywebview creates an exposed-call thread before NamiSync admission; the
  dispatcher then had no cap, and teardown could wait forever or release
  logging, path, and instance owners after quiescence failed. Fixed with a
  64-handler admitted-work ceiling, bounded monotonic handler wait, one fail-
  closed quiescence sequence, retryable close, and owner release only after
  complete service shutdown. Drains and producers wake before the wait;
  saturation returns `bridge_busy`. Raw exposed-call thread creation remains a
  dependency-owned availability boundary classified in `DEFENSE.md` §4.
<a id="bug-0199"></a>

- MODERATE - FIXED (2026-08-13). Unbounded task and recovery-retry retention.
  Terminal tasks and start receipts had no production release command, an
  uncertain start could lose replay when its folder slots expired, and repeated
  drain failure could immediately rearm forever. Fixed with a 48-task ceiling,
  terminal-record-gated lifecycle commands, bounded close receipts and cleanup
  compensation, pre-slot wire-intent replay, and finite delayed recovery that
  refuses after its budget. The real headed gate also proves a 25-second drain
  remains concurrent with another RPC and settles during window shutdown.
<a id="bug-0200"></a>

- MODERATE - FIXED (2026-08-13). Terminal/session ownership conflation.
  The browser automatically called `close_task` after a terminal record, while
  terminal callback failure discarded browser authority before cleanup could be
  retried. Fixed by presenting terminal truth first, retaining it on callback
  failure, and automatically releasing only observation/session authority.
  Explicit `close_task` alone drops the plan and task; release and close share
  stepwise, race-safe cleanup and bounded same-payload recovery.
<a id="bug-0201"></a>

- SEVERE - FIXED (2026-08-13). Cross-layer discriminator drift. Real plan
  terminal records were rejected by the browser. The workflow emits its
  registered `sync-plan` kind, but the client
  validator and its synthetic headed witness expected the invented alias
  `plan`; every real terminal drain therefore entered transport recovery and
  never presented completion. Fixed by validating the exact workflow kind and
  deriving the installed-wheel fixture from `PLAN_KIND`; the real WebView2 gate
  now crosses that production identity before terminal release.
<a id="bug-0202"></a>

- MINOR - FIXED (2026-08-13). Primary-failure diagnostic loss. Decisive startup
  diagnostics were missing after logging configuration. The outer host catch
  entered teardown without first
  recording the initiating exception, so a completed finalizer could close the
  only configured handler while retaining merely secondary cleanup evidence.
  Fixed with one typed `startup.failed` traceback before fail-closed teardown;
  diagnostic failure cannot replace the native report or exit status, and
  pre-logging failures continue to use only the native startup reporter.
<a id="bug-0203"></a>

- MODERATE - FIXED (2026-08-13). TOCTOU pathname and window substitution.
  Startup validated resolved app paths and found an activation window by title,
  then used both after a replacement opportunity. Fixed by holding non-reparse,
  delete-denying handles on the app root, logs, WebView2 directory, and both
  ready database mains for process lifetime, and by requiring the found HWND's
  process image to match the current executable or venv base interpreter before
  activation. A malicious same-principal process can still squat the mutex or
  spoof an accepted base interpreter; the primitive is not a same-principal
  security boundary.
<a id="bug-0204"></a>

- MODERATE - FIXED (2026-08-13). Receipt/shutdown lifecycle race. Service
  close could mark the facade closed and clear session receipts while a retry
  was already reading or replaying one, returning authority after shutdown had
  begun. Cause: the close transition did not share the receipt lifecycle gate
  used by receipt lookup and publication. Fixed by performing the close mark
  and receipt-map clearing under that gate; an in-flight replay must now finish
  before shutdown invalidates receipt state.
<a id="bug-0205"></a>

- MINOR - FIXED (2026-08-13). Duplicated command-policy drift. Timeout and
  retry metadata in Python could differ from the behavior hand-coded in
  `bridge.js`, while malformed command names could inject control text into
  diagnostic records. Fixed with an exact dual-declaration policy mirror test,
  bounded lowercase-snake command validation, log-safe command projection,
  explicit same-payload bounded release retry, and continued refusal of hidden
  `mirror` at the desktop payload boundary.

### M1 Hardening

<a id="bug-0206"></a>

- MODERATE - FIXED (2026-08-27). Adapter exception graph retention. Failed
  starts, observer workers and cleanup, service shutdown, and recovery retained
  initiating exception, current-view, or observation graphs; control exceptions
  could also abort later cleanup. Fixed with closed failure codes, per-stream
  containment, traceback/cause/context retirement, fixed ordinary/interrupted
  boundaries, and one-time exact `PlanSession` snapshots. Timeout, generation,
  retry, and cleanup truth remain unchanged; join faults retire stopped
  observations, stale unsubscribe failure leaves release retry authority, and
  weak-reference regressions prove private graphs are released.
<a id="bug-0207"></a>

- SEVERE - FIXED (2026-08-13). Publisher lifetime-control omission. The
  appearance-publication UI-thread deadlock remedy was not lifecycle-bounded.
  The 2026-08-12 fix moved synchronous pywebview DOM
  calls to a daemon worker, but a wedged renderer can retain that worker/window
  indefinitely after the one-second close join. Its whole-style-attribute write
  is also blocked by the shipped CSP and would clobber unrelated properties if
  allowed. Fixed by replacing the worker with UI-thread asynchronous
  host-to-page WebView2 publication and fixed validated CSSOM sinks.
<a id="bug-0208"></a>

- SEVERE - SUPERSEDED (2026-08-12). UI-thread re-entrant deadlock. The
  first loaded desktop window could apply its native backdrop and then stop
  responding before publishing theme, accent, and material state to the page.
  Cause: NamiSync marshaled pywebview's synchronous public DOM API onto the
  WinForms UI thread; the pinned WebView2 backend scheduled its script
  continuation back to that same thread and waited. Fixed by retaining UI-thread
  marshaling only for native DWM/controller work and serializing public DOM
  publication on the owned background publisher, with a regression that refuses
  native-UI reentry and proves publication occurs on that worker.
<a id="bug-0209"></a>

- MINOR - FIXED (2026-08-03). Prerequisite error conflation. A missing .NET
  Framework release key was reported as missing WebView2, obscuring the actual
  .NET 4.6.2 prerequisite. Cause: the side-effect-free detector returned one
  boolean and tests omitted the absent-key state, where pywebview 6.2.1 itself
  raises `UnboundLocalError`. Fixed with one typed registry probe that reports
  .NET, WebView2, or detection-failure reasons; malformed/unreadable values
  recommend repair. Tests pin the single read, intentional upstream divergence,
  and refusal messages. Windows 11 includes .NET Framework 4.8, so this state
  is unsupported-installation diagnostics rather than a normal user path.
<a id="bug-0210"></a>

- MODERATE - FIXED (2026-08-01). Fallback-import registry mutation. Refusing a
  missing WebView2 runtime wrote Internet Explorer feature-control keys first:
  `webview.start()` imported pywebview's MSHTML fallback before NamiSync's
  renderer check. Fixed with a read-only, pywebview-compatible registry preflight
  before `create_window`, repeated before initialization, and behavior-tested
  against the pinned upstream detector. A configured fixed runtime bypasses
  Edge-channel discovery but not the shared .NET/netfx prerequisite read; the
  synchronous Edge Chromium check remains defense in depth. The
  `86.0.622.0` argument is pywebview's WinForms compatibility gate, not a
  NamiSync security-patch minimum.
<a id="bug-0211"></a>

- SEVERE - FIXED (2026-07-31). Partial-initialization state loss. Pywebview swallowed
  synchronous event-handler failures, so a failed `before_load` installer left
  dispatch closed without actionable host state and could retry after a partial
  subscription. Fixed with explicit pending/attached/failed state, one sticky
  attachment attempt, attachment-specific fail-closed dispatch, and a
  host-visible error state.
<a id="bug-0212"></a>

- SEVERE - FIXED (2026-07-31). Host popup-policy bypass. Pywebview's earlier
  `NewWindowRequested` handler opened attacker-chosen URLs in the default
  browser before NamiSync could handle them. Fixed by pinning
  `OPEN_EXTERNAL_LINKS_IN_BROWSER=False` before native startup, alongside
  disabled file URLs, downloads, remote debugging, and debug mode; native popup
  and navigation guards remain defense in depth.
<a id="bug-0213"></a>

- MODERATE - FIXED (2026-07-31). Navigation interception gap. Top-level
  `NavigationStarting` does not observe iframes, so weakened or late CSP left no
  native frame control. Fixed by attaching `FrameNavigationStarting` and
  canceling every frame navigation while retaining first-in-`head`
  `frame-src 'none'` for initial parsing.
<a id="bug-0214"></a>

- MODERATE - FIXED (2026-07-31). Startup error conflation. Broad
  `WebViewException` handling mislabeled unrelated startup failures as missing
  WebView2, despite pywebview's silent MSHTML fallback; asset-origin code could
  also trim `window.real_url` incorrectly. Fixed by refusing non-Edge-Chromium
  during `initialized`, preserving unrelated exceptions, and deriving origin
  from the complete URL with `urlsplit`.
<a id="bug-0215"></a>

- SEVERE - FIXED (2026-07-30). UI thread-affinity violation. `CoreWebView2`
  access from pywebview's setup worker could hang rather than raise a
  cross-thread error, preventing host startup. Cause: the initial mock treated
  the managed WinForms control as an ordinary Python object. Fixed with one
  idempotent synchronous `before_load` callback that accesses and subscribes
  native events only on the WinForms UI thread before exposing application calls.
<a id="bug-0216"></a>

- SEVERE - FIXED (2026-07-30). Wrapper/native state divergence. After canceling an
  off-origin request, WebView2 retained the packaged document but pywebview
  reported the rejected URL, indefinitely locking out the trusted-page bridge.
  Cause: the bridge treated wrapper navigation intent as committed document
  authority. Fixed with a lock-protected native `CoreWebView2.Source` snapshot,
  updated on the UI thread and read by dispatch workers without marshaling.

<a id="bug-0217"></a>

- MODERATE - FIXED (2026-07-30). Failed-join ownership loss. A blocked sink that
  exceeded the observer join timeout was removed from retained observation
  state; after the first service close raised, the next close returned cached
  success while that observer thread could still be alive. Cause: both observer
  and service treated a failed join as an irreversible first attempt; fixed by
  retaining unjoined observations and retrying their close before the service
  may return cached success.
<a id="bug-0218"></a>

- MODERATE - FIXED (2026-07-30). Shutdown-state conflation. Once dispatcher
  shutdown completed, a runtime/history close exception made every later
  service close fail immediately; the runtime also discarded the store whose
  writer close failed. Cause: dispatcher completion and dependency closure
  shared one cache state, while runtime closure became irreversible before its
  dependency succeeded; fixed by caching dispatcher completion separately,
  serializing close attempts, retrying only runtime closure, and retaining the
  store/open state after a failed close.
<a id="bug-0219"></a>

- MODERATE - FIXED (2026-07-30). Receipt/session lifecycle race. A retry could
  replay a session after dispatcher close but before receipt removal, while the
  inverse admit/close interleaving could publish a receipt for an already
  closed session. Cause: dispatcher retention and service receipt
  lookup/publication/removal had separate synchronization; fixed with one
  lifecycle gate and retained-session checks around all three transitions.
<a id="bug-0220"></a>

- MODERATE - FIXED (2026-07-30). Partial-shutdown admission gap. After an incomplete
  shutdown correctly kept runtime dependencies alive for a later close retry,
  public plan, settings, inventory, integrity, history, and observation calls
  could still reach those dependencies and recreate cleared process state.
  Cause: `_closed` guarded receipt-bearing commands but not the complete domain
  facade; fixed with a shared open check while retaining only session
  status/control and shutdown cleanup after closure begins.
<a id="bug-0221"></a>

- MODERATE - FIXED (2026-07-30). Shutdown-phase conflation. A shutdown
  deadline permanently cached `complete=False` and still closed runtime/history,
  so non-cooperative workers could finalize through closed dependencies and a
  later `close()` could not recover. Cause: admission closure, dependency
  closure, and completed shutdown were one irreversible flag; fixed by keeping
  runtime open after an incomplete dispatcher result and allowing close to
  retry until completion.

## DATABASE AND INVENTORY

### Desktop recovery

<a id="bug-0539"></a>

- MODERATE - FIXED (2026-12-30). Saved work refusal conflation.
  With saved work and no session for it, Data said a refused restore
  might have completed. A damaged History record could leave a paused
  run in this state on reopening. Cause: the workflow returned `tasks`
  with no task references, which the bridge rejected. O30 maps that
  refusal to `saved-work` at the desktop boundary. Data says nothing
  changed and shows the direction to finish or close the task. Checked
  both restore roles, live task references, malformed and uncertain
  replies, automatic pruning and Reset's unchanged service refusal.

<a id="bug-0503"></a>

- MODERATE - FIXED (2026-12-26). Damaged input retirement deadlock.
  A paused run on a corrupt SQLite input page blocked Close and maintenance
  across launches. The store treated corruption as temporary, and even
  deleting the input could hit the same page. Confirmed input corruption
  now follows invalid-progress recovery. Retirement preserves other
  queued inputs and can rebuild the store with the remaining rail only
  when the queue empties. Checked Sync, Baseline, readable siblings,
  maintenance, transient failures and replacement acknowledgement loss.

### Inventory windowing

<a id="bug-0511"></a>

- MODERATE - FIXED (2026-12-26). Inventory row lookup amplification.
  Reviewing 150,000 matching pairs took over 17 seconds on the
  [diagnostic fixture](PERFORMANCE.md#checksum-adoption). SQLite used the
  location prefix of the identity index for each 400-id batch, revisiting
  the whole location. The repository now seeks by integer primary key and
  checks location on every row. Checked adoption preview and the single-row
  Inventory Details reader, including cross-location misses and a concurrent
  refresh between batches.

<a id="bug-0222"></a>

- MODERATE - FIXED (2026-10-05). Repeated-label response amplification.
  Inventory domain displays and warning paths repeat complete supported paths in
  256-row windows. With 25,112-unit relative paths (25,120 including root,
  250-unit components), production response admission rejects domain and notice
  envelopes of 19,426,765 and 38,691,017 bytes against its 8 MiB ceiling; those
  windows cannot load. Cause: row-count bounds leave repeated full strings in
  window fields. Compact window basenames/warning tails now preserve full-path
  search; complete paths and warning text use revision-guarded snapshot details
  separately from fresh ledger evidence. Complete 256-row envelope tests include
  all text and Plan execution overlays with margin below the unchanged cap.
  Original proof and correction evidence:
  [EV-0019](../evidence/EV-0019/README.md).

### Planning evidence freshness

<a id="bug-0223"></a>

- MODERATE - FIXED (2026-09-25). Historical observation conflation. Repeated
  renames accumulated path-keyed inventory rows for one file identity, causing
  later plans to replace eligible moves with copy plus target trash. Cause:
  the scan-scoped reader counted retained aliases and old multi-link observations
  as current ambiguity. It now supplies prior correspondence without historical
  identity disqualifiers; the planner still rejects current source/target links,
  duplicate identities and ambiguous pairs. Native repeated-move/no-op cycles
  and current-link controls cover the correction. Inventory, correspondence
  history and the conservative general inspection reader remain intact.

### Database artifact ownership and rollback

<a id="bug-0525"></a>

- MODERATE - FIXED (2026-12-29). Unusable database path admission. With
  `\\?\` paths, check passed but Inventory and Sync could leave an empty
  pair and exit `4`. The owner kept the prefix that writers dropped.
  Pair admission, owners, probes and connections now use the logical path
  from `db/connections.py`. An administrative share could leave a partial
  pair. SQLite dropped the URI host, and even with correct encoding WAL
  initialization failed over loopback. Pair admission now refuses UNC
  paths before either claim or folder. Checked repeated writes through
  both local spellings and shares on either role.

<a id="bug-0526"></a>

- MINOR - FIXED (2026-12-28). Settings nesting limit misclassification.
  Excessive JSON nesting escaped the settings reader as `RecursionError`,
  causing a traceback or misleading read and execution failures. The reader
  now classifies the decoder's nesting limit as `SettingsFormatError`
  alongside the [integer limit](#bug-0378). Settings show and set, planning
  and prune review report configuration errors in text and JSON. Checked
  60,000 opening brackets and a balanced 40,000-level array within the byte
  limit. The original file stays intact.

<a id="bug-0527"></a>

- MINOR - FIXED (2026-12-29). Reserved file placement validation gap.
  First Inventory could create a History folder at `settings.json`,
  `presets.json` or `recovery.db` beside the ledger, blocking later use.
  The [peer check](#bug-0321) missed companion files. Workflow pair
  admission and runtime now share `DatabasePlacement`, which checks
  future folders against the database sets and selected store paths
  before creation. Tested both roles, absent and existing files through
  a junction, custom settings, legal split pairs and Presets-only refusal.

<a id="bug-0378"></a>

- MINOR - FIXED (2026-12-28). Settings integer limit misclassification.
  An integer of 5,000 digits in `settings.json` sent `settings show` to
  read-access guidance and `sync` to root guidance. Cause: the JSON
  decoder raises a plain `ValueError` at Python's integer limit, outside
  the store's syntax and encoding handlers. The store now reports that
  value as a `SettingsFormatError` and keeps duplicate-key diagnostics.
  Read, commit, show, set and planning checks preserve the file. The
  presets decoder already handles the same limit.

<a id="bug-0377"></a>

- MINOR - FIXED (2026-12-15). Settings replacement sharing violation. Two
  `namisync settings set` processes at once failed about 4 saves in 135 with
  exit `4` "Access is denied", and a read could fail with `[Errno 13]` while
  a save replaced the file; no update was lost and the messages were true.
  Cause: `SemanticSettingsStore` (`db/settings.py`) read without delete
  sharing, and `os.replace` refuses any target with an open handle. Reads now
  share read, write and delete on one handle, and a save renames with POSIX
  semantics, falling back to `os.replace` when that fails. A replaced file
  still held open moves to `$Extend\$Deleted`, so the store, the runtime and
  the desktop's containment check spell the path from its resolved folder
  rather than resolving the file (the first candidate did not, which gave
  false defaults reads and split mutex names); `\\?\` and trailing-dot
  spellings now share one mutex. Residuals: core `place_identity` still
  resolves the file in three refusal checks, which during a save can only miss
  a refusal; a `settings.json` that is itself a link keeps the race; the
  fallback is unobserved on exFAT. Found at M2-B12's checkpoint review (M2-B18).

<a id="bug-0376"></a>

- MODERATE - FIXED (2026-12-15). Visibility no-op receipt accumulation.
  Repeating `namisync missing acknowledge` or `restore`, or the desktop's
  Acknowledge or Restore, over rows already in that state stored one
  `recording_commands` receipt per row, which nothing prunes: 3,000 such rows
  added 3,000 receipts and took about 27 s, and a no-op rerun was not
  write-free. Cause: `LedgerRecorder.change_inventory_visibility` stored a
  receipt for every disposition, though no-op receipts protect only callers
  that can send an id again. It now takes `replayable` (default true); the
  CLI (fresh ids per call) and the desktop task path (replays answered by the
  service's receipt) pass false, so a no-op or stale row writes nothing while
  an applied row keeps its receipt. Integrity, invalidation and inventory
  receipts were checked and use per-run scope tokens. Found at M2-B12's
  checkpoint review.

<a id="bug-0373"></a>

- MINOR - FIXED (2026-12-28). Absent settings trailing-dot aliasing.
  Settings, History and recent locations accepted `--history-database`
  pointing to `settings.json.` while settings were absent. Windows can
  strip that dot. The CLI relied on identity comparison before all commands
  had checked spelling. Common admission now rejects ambiguous components
  before resolution, including trailing spaces and relative paths ending in
  a dot. The identity comparison is unchanged.

<a id="bug-0366"></a>

- MODERATE - FIXED (2026-12-14). Database placement spelling aliasing. With
  `--database \\localhost\C$\...\target\ledger.db` (or History, or settings,
  so spelled), `sync --plan-only` offered a plan whose commit created the
  ledger, its sidecars and claim inside the target, then exited `4` with
  cleanup incomplete; one file as both databases through `\\?\` or a share
  was refused only at commit as "in use", leaving a claim; History given as
  `\\localhost\C$\...\settings.json` was written where settings belong. Cause:
  `validate_database_path`, `require_distinct_database_paths` and the
  runtime's settings check compared resolved spellings. All three now use
  `core/place_identity.py` (file identity, spelling as a floor, exFAT volume
  roots included); root overlap, rotation and the settings mutex stay
  spelling sites by recorded decision (M2-B16).

<a id="bug-0352"></a>

- MINOR - FIXED (2026-12-02). Reset guidance restore mismatch. A development
  ledger at v5 stamped with path-key format 1 was refused with guidance that
  offered restoring a backup, but its backups carry the same old key format
  and would be refused again. Cause: the reset direction was worded without
  knowing why the reset was required; the path-key format change of the same
  day added the first reset a backup cannot answer. The refusal now carries
  whether a backup is usable, and the guidance omits the restore when not.

<a id="bug-0321"></a>

- MINOR - FIXED (2026-12-28). Nested database path validation gap. First
  use with `nested.db` as the ledger and `nested.db/history.db` as History
  could create a directory at the ledger path and leave claim files before
  refusing the pair. Pair admission checked file equality but missed a file
  used as an ancestor. It now rejects either database below the other's
  main, claim or SQLite sidecar before creating folders or claims. Checks
  cover both roles, including absent ancestors.

<a id="bug-0320"></a>

- MODERATE - FIXED (2026-12-28). Cold validation live-writer race. Concurrent
  inventories could fail preparation or blame History for a failed ledger
  read. Cause: cold admission hashed shared-memory bytes SQLite locks during
  a write. A held `BEGIN IMMEDIATE` reproduced refusal on either role.
  Admission now checks SHM presence, type and identity only. It still hashes
  main and WAL, retries observed drift up to three attempts and refuses
  persistent drift as busy. Degraded audit guidance covers both databases.
  Checked held and committing writers and interrupted in-place restore.
  The original 60-round inventory stress run was not repeated.
  See [BUG-0225](#bug-0225) and [BUG-0441](#bug-0441).

<a id="bug-0224"></a>

- MODERATE - FIXED (2026-09-27). Admission schema-mismatch misclassification.
  Fresh CLI admission and the first history read could interpret normal external
  database activity as incompatibility and advise archiving or deleting the pair.
  Cause: artifact drift and unavailable reads shared the schema-mismatch error.
  Typed drift now retries validation at most three times; persistent drift gives
  retry guidance, while unavailable reads preserve files for inspection. Only
  confirmed incompatibility retains reset advice. Provisional schema errors
  recheck source stability; cleanup failures do not disappear into retries.
  Pair/history regressions and real SQLite write interleavings cover this
  distinction. No mutex or effect retry is introduced. Evidence:
  [EV-0011](../evidence/EV-0011/README.md) (reviews; the regressions are committed tests).

<a id="bug-0225"></a>

- MODERATE - FIXED (2026-09-27). Owned-activity drift refusal. Plan, inventory,
  execution and integrity admission can refuse a healthy pair as
  `ledger-contract` or `history-contract` while the same process uses it.
  Cause: the file preflight hashes main, WAL and SHM and treats any change as
  incompatibility, but runtime readers, running sessions and recorders change
  WAL/SHM legitimately. The desktop adapter normalizes the pre-effect
  `prepare_plan` refusal to `internal_error`, leaving a Setup row unknown.
  Fixed with lazy runtime-owned SQLite connections and transactional live SQL
  validation; cold file admission retains byte-preserving refusal. Reader/WAL
  interleavings through Plan, live damage refusal, placement, reopen and Windows
  owner-lifetime controls cover the distinction. Installed Setup also passes.
  This mechanism remains compatible with, not proof of, AB-7's unretained
  exception. Cold admission can still refuse externally changing unowned files.
  Evidence: [EV-0021](../evidence/EV-0021/README.md) and [EV-0005](../evidence/EV-0005/README.md).

<a id="bug-0226"></a>

- SEVERE - FIXED (2026-08-13). TOCTOU rollback-unlink race. Failed
  fresh-pair initialization compared a reserved artifact's identity and then
  unlinked its pathname, so a replacement between those operations could be
  deleted; `KeyboardInterrupt` and `SystemExit` also bypassed rollback. Fixed
  with Windows reservation leases and `ReOpenFile` from the retained
  reservation for exact-object disposition, cleanup for every
  `BaseException`, retryable handle release, and explicit incomplete-cleanup
  notes. Foreign replacements are retained and normal startup still never
  invokes the destructive development reset.

### M1 Hardening

<a id="bug-0227"></a>

- SEVERE - FIXED (2026-08-28). Hostile resolution alias mutation. Inventory
  retained resolver-returned mount/evidence objects across the later root probe,
  so callback mutation could change the root or volume facts used for scan and
  recording after admission. Cause: frozen outer values were treated as deep
  snapshots and the mounted population was observed only once. Fixed by exact
  binding/mount/evidence reconstruction, a second detached mounted-population
  observation after root admission, correspondence comparison, and downstream
  use of only the resolved binding. A changed population retries before effects.
<a id="bug-0228"></a>

- MODERATE - FIXED (2026-08-27). Historical correspondence amplification.
  Every plan loaded all retained pairs and identity aliases for a mapping's two
  locations, so a small current scan could materialize an arbitrarily large
  historical graph before planning and exhaust the desktop process. Cause: the
  runtime used the general mapping snapshot reader without passing current scan
  scope. Fixed with current target-key and source/target-identity selection,
  400-subject streamed target-key queries under one read snapshot and restored
  canonical pair order. The later historical-observation correction above
  removes retained-alias disqualification from this scoped reader; current
  scans own alias and multi-link refusal. Nullable target-identity evidence
  remains supported; unrelated history is not planning input.
<a id="bug-0229"></a>

- MODERATE - FIXED (2026-08-27). Integrity-candidate materialization
  amplification. Fresh full and selected-path integrity, stale-plus-completed
  scope, and saved resume could materialize an arbitrary eligible ledger
  population before any custody refusal, risking process exhaustion and partial
  downstream work. Cause: general inventory getters and Python post-filtering
  owned selection, so batching bounded parameters but not total rows or one
  complete union. Fixed with the separately typed candidate fact, SQL-side mode
  eligibility, one-snapshot streamed reads capped at the first row beyond
  120,000, exact saved order/missing checks, stale identity deduplication, and
  workflow settlement that starts no verifier work. The independently modeled
  retained- byte and codec-envelope axes remain unimplemented.
<a id="bug-0230"></a>

- MODERATE - FIXED (2026-08-26). Ambient snapshot placement. File admission
  copied complete database/WAL contents into an environment-selected temporary
  directory, which could place private validation data outside the required
  local, non-cloud-synced database storage. Fixed by creating the owned child
  beside its database and refusing creation failure without fallback. Both
  roles retain source-artifact no-mutation and cleanup-error behavior; the
  immutable no-sidecar path still needs no scratch space. DATABASE records
  writable-parent and full-copy costs, directory side effects, and crash leftovers.
<a id="bug-0231"></a>

- MODERATE - FIXED (2026-08-26). Reader-lifetime admission amplification.
  Repeated inventory and history requests opened a new repository each time,
  rehashing complete main/WAL artifacts even for small result pages. Fixed by
  retaining one fully admitted reader per role in the local runtime, with
  serialized queries, fresh request transactions, and explicit close ownership.
  Query failures retire the reader; failed close retains ownership and blocks
  new use until cleanup is retried. Standalone, pair, and writer admission are
  unchanged. First-open work still scales with database size; DATABASE records
  its logical I/O and fixture axes without claiming a latency or memory bound.
<a id="bug-0232"></a>

- MODERATE - FIXED (2026-08-26). WAL-blind admission. A database whose WAL
  changed its contract marker could pass main-only admission, then refuse in a
  normal reader after creating source SHM. Cause: immutable SQLite ignores WAL
  truth. Fixed with shared private main/WAL validation before repository or
  existing-initializer opens, lexical journal refusal, and content/identity
  drift checks. Tests pin missing-SHM and poisoned-WAL refusal without source
  mutation, cleanup failures, and peer drift. Evidence is point-in-time, not a
  lease over later ordinary SQLite use.
<a id="bug-0233"></a>

- MODERATE - FIXED (2026-08-26). Metadata self-certification. Exact schema
  markers could admit databases with missing or poisoned objects; later queries
  failed, and initialization could silently add missing tables while preserving
  hostile same-name definitions. Cause: role admission trusts metadata without
  comparing topology. Fixed by activating the exact catalog comparator in
  reader validation and shared initializer/repository/pair preflight before
  repair DDL. Both roles reject missing, extra, or poisoned definitions without
  mutation; only declared exact optional statistics tables are exempt.
<a id="bug-0234"></a>

- MODERATE - FIXED (2026-08-10). Message-based error classification. The
  serialized writer retried any `OperationalError` whose message contained
  "busy" or "locked", delaying unrelated failures and reporting them as lock
  exhaustion. Cause: retry policy parsed human-readable exception prose. Fixed
  by accepting only primary `SQLITE_BUSY`/`SQLITE_LOCKED` result codes, masking
  extended codes to their primary value, and failing misleading message text
  immediately within the original recording-error boundary.
<a id="bug-0235"></a>

- MODERATE - FIXED (2026-08-09). Result-precedence inversion. A
  retained `hash-mismatch` marker could be projected as ordinary `modified`
  while current stat or identity also drifted. Cause: the repository returned
  metadata drift before consulting the stronger invalidation even though
  storage and stale selection preserved it correctly. Fixed by projecting a
  present row with current evidence as mismatched before ordinary drift, while
  unavailable evidence remains unverified; the public view is regression-tested
  at the intermediate drift state.
<a id="bug-0236"></a>

- MODERATE - FIXED (2026-08-08). Post-materialization selection amplification.
  Frozen resume and stale-before integrity selection loaded every row for a
  location and filtered in Python, making small checks O(location size). Cause:
  the repository exposed canonical-path batching but no location-scoped row-ID
  read, and the workflow reused the full-inventory getter. Fixed with ordered
  canonical row-ID lookup in 400-ID chunks under one read snapshot, direct stale
  rows plus exact completed-row fetches, and refusal of missing/foreign saved
  identifiers. Intentional full Verify All remains a full-location operation.
<a id="bug-0237"></a>

- SEVERE - FIXED (2026-08-08). Sticky invalidation omission. A verified
  file could change, be rescanned, and retain an apparently current
  `last_verified_at`; stale selection then omitted it and inventory presented a
  false verified state. Cause: observation updates preserved attestation without
  durably recording that current stat/identity contradicted it. Fixed in ledger
  v3 with a sticky metadata-drift/hash-mismatch marker, schema constraints,
  stale-query inclusion, negative verifier recording, and verified/modified/
  mismatched projections. Hash mismatch dominates later metadata drift, and
  only a successful guarded evidence write clears the marker.
<a id="bug-0238"></a>

- MODERATE - FIXED (2026-08-04). Contention-budget enforcement split. Serialized database
  contention could outlive
  its configured retry bound: waiting for the in-process writer lock was
  unbounded, each SQLite attempt retained the full busy timeout, and retry sleep
  was not capped to the remaining allowance. Cause: only the outer retry loop
  consulted its deadline. Fixed with one monotonic contention budget spanning
  local-lock acquisition, per-attempt `busy_timeout`, and backoff, including an
  explicit zero-budget single immediate attempt and no positive-budget attempt
  after expiry. Transaction work after acquiring the write lock remains outside
  this contention budget.
<a id="bug-0239"></a>

- SEVERE - FIXED (2026-07-30). Incomplete-evidence authority leak. Non-authoritative
  full integrity verification.
  A full or stale-scope refresh with a global enumeration failure still entered
  the verifier and returned completed. Cause: the incomplete-scan refusal was
  conditional on exact selected paths; fixed by refusing every incomplete
  unbounded refresh and retaining only the fully explained exact-subject
  exception.
<a id="bug-0240"></a>

- MODERATE - FIXED (2026-07-30). Cross-batch snapshot fracture. Selecting
  more than 400 canonical keys could observe old rows in one batch and a newer
  concurrent commit in the next, producing a state that never existed. Cause:
  each bounded SELECT ran in its own autocommit snapshot; fixed with one explicit
  read transaction spanning all batches.
<a id="bug-0241"></a>

- MODERATE - FIXED (2026-07-30). State-transition asymmetry. A completed
  exact PATHS refresh did not mark an absent prior unsupported row missing, and
  missing-to-unsupported reappearance failed to set `reappeared_at`. Cause: the
  exact absent update filtered only `present` and unsupported upsert lacked the
  present path's transition marker; fixed by reconciling both visible states
  and applying the same reappearance transition.

## VERIFIER

### M1 Hardening

<a id="bug-0242"></a>

- MODERATE - FIXED (2026-08-27). Verifier buffer-size charge bypass. The
  ordinary runtime selects a 4 MiB chunk, but public `VerifierContext` accepts
  any positive size and the Windows reader simultaneously owns that aligned
  native buffer and a Python bytes copy. A direct supported component caller can
  thus bypass any finite task-transient charge. Cause: a composition default
  stood in for a contract maximum. Fixed by admitting only exact integer chunk
  sizes from one byte through 4 MiB, keeping the existing default as the
  maximum. The task model can now charge one native buffer plus one Python chunk
  without narrowing ordinary runtime behavior.
<a id="bug-0243"></a>

- MODERATE - FIXED (2026-08-22). Verify-phase admission split. Linked
  post-copy Progress admitted only readable candidates while its terminal
  `PhaseResult` also counted selected items with missing evidence, allowing a
  live `0/0` phase to end at `0/N`. Cause: reporter totals came from the
  filtered candidate set rather than the full workflow continuation. Fixed by
  carrying complete selected-item admission into the verifier, centralizing
  its physical-read budget across direct and resumed execution, and covering
  missing-only, mixed overrun, pause, cancel, and exceptional control paths.
<a id="bug-0244"></a>

- MODERATE - FIXED (2026-08-22). Continuation authority-axis loss. Paused
  standalone integrity custody retained processed bytes and item completion but
  discarded the verifier's expanded physical-read budget and aggregate
  recording degradation, so paused cancellation or an early resumed failure
  could report a contradictory tight total and recover `DEGRADED` to `OK`.
  Cause: the exact v1 continuation serialized only item-local work state. Fixed
  with strict integrity continuation v2, a monotonic selection-owned byte-total
  high-water, one-way aggregate recording, reporter propagation across resume
  and overshoot, and exact paused-cancel/setup-failure regressions. Reliable
  outcomes and recorded evidence remain the durable-truth authority.
<a id="bug-0245"></a>

- MINOR - FIXED (2026-08-21). Progress namespace misclassification. Post-copy
  verification labeled an originating executor operation id as `integrity`, so
  the field intended to disambiguate opaque row ids pointed consumers at the
  wrong namespace. Cause: the reporter hard-coded its producing module/outcome
  family instead of the identity's lookup owner. Fixed by supplying
  `operation` for linked post-copy candidates and `integrity` for standalone
  rows while retaining `IntegrityOutcome` as the reliable settlement type.
<a id="bug-0246"></a>

- MODERATE - FIXED (2026-08-21). Unthrottled lifecycle telemetry amplification.
  Item start, stream start, and settlement each forced a Progress event, making
  fast verification emit three fixed snapshots per item while equivalent
  execution could remain within its time throttle. Cause: lifecycle
  transitions were treated as mandatory source deliveries even though Progress
  is lossy state telemetry. Fixed by sending those transitions through the
  ordinary throttle, retaining only forced initial/final successful boundaries
  and one forced pause or cancel boundary, with frozen-clock item-count guards.
<a id="bug-0247"></a>

- MINOR - FIXED (2026-08-11). Concrete-type dispatch coupling. Engine sent
  only the exact `WindowsUnbufferedReader` class through its reviewed-authority
  open, so a subclass or timing decorator instead received the ordinary
  `open(root, path)` call. Production's exact default type stayed safe, but an
  extension could silently bypass the intended authority-bound route. Fixed
  with a runtime-checkable core reader protocol, a public bound open whose root
  comes only from the authority, structural engine dispatch and unbound
  refusal, and forwarding by the tools timing decorator. Selected-root and
  opened-volume policy remain in engine; final-path and native chain checks
  remain independent.

## CORE AND SECURITY PROTOCOLS

### Path keys and scan records

<a id="bug-0353"></a>

- MODERATE - FIXED (2026-12-02). Path-key fold table mismatch. `rel_path_key`
  folded with Python `upper()`, which differs from NTFS's one-code-point
  uppercase on 559 code points. Names NTFS keeps apart, such as `Iz` and `ız`
  or `5µm` and `5μm`, blocked each other as case collisions, and names NTFS
  treats as one, such as `ᾳ` and `ᾼ`, did not match; a mapping holding such
  names failed closed and never converged. Keys now fold with a static table
  generated from Windows' `RtlUpcaseUnicodeChar` (path-key format 2), and
  filter patterns use the same fold. Importing a v0.1.0 ledger rebuilds its
  stored keys, keeping the present or most recent row where two land on one
  key. Volumes formatted by older Windows, and exFAT, ReFS or SMB targets, may
  fold differently; that such a difference fails closed is inferred.

<a id="bug-0354"></a>

- MINOR - FIXED (2026-12-02). Scan record spelling admission gap.
  `FileRecord`, `DirRecord` and `UnsupportedRecord` accepted a `rel_path`
  that differed from its canonical spelling, such as one with `/`, so two
  spellings of one path could enter a plan as distinct records. Production
  could not reach it: the scanner always spells `\`. The three records now
  refuse any spelling but the one `validate_relative_path` returns.

### M1 Hardening

<a id="bug-0248"></a>

- MODERATE - FIXED (2026-09-28). Held-root reparse-attribute race.
  A confirmed empty NTFS directory could become a junction through an
  attribute-only write handle while the admission hold stayed open. Cause:
  delete-sharing denial prevents rename but does not freeze reparse attributes;
  cached admission omitted the refusal made by baseline root checks. Core now
  queries current basic attributes on the held handle before executor admission
  reuse and rejects reparse/placeholder state or query failure. Native regression
  covers all three reuse sites without mutating through the redirected root.
  Sharing, root flushes, descendant writes and exFAT attribute queries remain
  compatible; DEFENSE's existing quiescence rule governs the check/use interval.
<a id="bug-0249"></a>

- MODERATE - FIXED (2026-08-30). Completion-membership scan amplification.
  Completing each linked or standalone integrity item scanned the immutable
  candidate tuple to confirm its id, making complete settlement quadratic even
  after workflow authority reconciliation became constant-time. Cause: the
  mutable completed map was indexed, but known selection membership was not.
  Fixed with one selection-owned immutable id index, validated against the fixed
  tuple and reused by verifier progress. Replay still checks the completed map
  first; continuation shapes, item order, authority, and outcome behavior are
  unchanged.
<a id="bug-0250"></a>

- MODERATE - FIXED (2026-08-27). Source primitive admission gap. Core path,
  volume, capability, warning, filter, assignment, scan-scope, and inventory
  binding values could retain subclasses, malformed Unicode, or source-sized
  populations before a later serializer or aggregate wall noticed them;
  settings also decoded an unbounded document first. Cause: constructors and
  projections relied on annotations or downstream validation without finite
  source contracts. Fixed with exact types, source-derived ceilings,
  preallocation checks, whole-diagnostic omission, hostile workflow/recorder
  revalidation, the exact predecode settings wall, and complete typed workflow
  walks before JSON projection. Opaque codecs charge repeated wire occurrences,
  reject oversized exact-byte envelopes before parsing, and verify final
  canonical length. Their theoretical schema maxima remain large; later task
  custody must reserve actual charge, and a smaller wire maximum requires
  versioned duplication removal.
<a id="bug-0251"></a>

- MODERATE - FIXED (2026-08-27). Typed detail canonicality bypass. A directly
  constructed or subclassed `DetailProjection` could retain duplicate keys,
  mutable or oversized values, hidden graphs, or excess leaves while its wire
  dictionary collapsed to apparently valid last-key truth. Custom mapping item
  streams could create the same first-value/last-wire contradiction. Cause: the
  typed fast path skipped all validation and raw admission did not track seen
  keys. Fixed with exact constructor validation, source-independent base
  snapshots, serialization revalidation, duplicate refusal before omission,
  exact primitive/container checks, and bounded-before-encode key/path refusal.
  Raw diagnostic omission semantics are preserved.
<a id="bug-0252"></a>

- MODERATE - FIXED (2026-08-27). Full-result diagnostic divergence. Terminal
  summaries omitted oversized or invalid phase/failure diagnostics, while the
  retained `OperationResult` behind them kept the original values through
  settlement, audit, history, and release. Fixed by applying the same
  whole-value rules before the first retained owner and counting only header
  omissions there; item omissions remain summary-local. Bounded header objects
  retain identity, and phase names/count policy is unchanged.
<a id="bug-0253"></a>

- MODERATE - FIXED (2026-08-27). Diagnostic formatting escape. An ordinary
  workflow exception whose `__str__` raised could escape terminal normalization
  after reliable items had settled, leaving the session without its one final
  outcome. Fixed by omitting the whole failure detail with one witness when
  ordinary formatting fails. `KeyboardInterrupt`, `SystemExit`, and other
  `BaseException` control flow still escapes; overflow refuses before any
  settle, audit, publication, or terminal owner.
<a id="bug-0254"></a>

- MINOR - FIXED (2026-08-27). Unicode-scalar boundary omission. Free-form
  request/evidence text could contain Python surrogate code units; an explicit
  high/low pair encoded successfully but decoded as one character, violating
  payload identity. Fixed with strict UTF-8 at all four JSON encoders and
  decoded string/key validation before workflow construction. Valid Unicode
  and literal backslashes keep their bytes; the reported raw-encoding collision
  was not a JSON/hash collision. Malformed optional scan-warning detail is
  omitted at construction without dropping code, path, or observations. Frozen
  malformed receipt replay conflicts without writes; no new epoch/reset.
<a id="bug-0255"></a>

- MINOR - FIXED (2026-08-26). Implicit domain hash projection. Plan and
  recorder hashers descended through arbitrary dataclasses and coerced mapping
  keys, allowing undeclared forms to acquire idempotency identity silently.
  File indexes consequently used numeric rather than canonical text preimages;
  this was a consistency/latent portability defect, not Python precision loss.
  Fixed with explicit owner projections, closed JSON validation, and full-width
  quoted indexes. Epoch 6 separates changed receipts through explicit pair reset;
  old identity-bearing v6 commitments fail re-fingerprinting before execution.
  Valid-Unicode identityless bytes remain stable; frozen malformed vectors stay
  historical evidence under the later strict Unicode-scalar boundary above.
<a id="bug-0256"></a>

- MODERATE - FIXED (2026-08-26). Projection byte-boundary omission. A
  structurally valid reliable event above 1,048,576 canonical bytes could pass
  Python's public-view validator and the browser, then advance browser state
  despite persistence-envelope refusal. Cause: those validators checked field
  shapes but omitted the shared envelope ceiling. The consolidation pass made
  `canonical_event_bytes` the sole production enforcer before `EventHub`
  sequence, replay, audit, or subscriber mutation and removed the redundant
  downstream checks. Exact-maximum/plus-one canonical bytes remain frozen.
<a id="bug-0257"></a>

- MODERATE - FIXED (2026-08-26). Cross-runtime primitive grammar drift.
  Python and JavaScript admitted different timestamp spellings, and the browser
  normalized impossible dates. Its Unicode guard also admitted a trailing lone
  high surrogate because comparisons with the missing next unit's NaN did not
  reject. Cause: permissive runtime parsers and an incomplete surrogate-pair
  predicate. Exact persistence decode and public record/result validation retain
  the UTC calendar and Unicode rules. The consolidation pass removed their
  duplicate live-event browser copy; supported producer projection and
  canonical UTF-8 encoding own that path instead.
<a id="bug-0258"></a>

- MODERATE - FIXED (2026-08-26). Cross-axis validation omission. Item and
  terminal projections could admit recording reasons that contradicted the
  filesystem outcome, or cancellation without matching execute/verify truth,
  even though continuation/full-result contracts rejected those combinations.
  Cause: projection validators checked each closed field independently and
  omitted their relationships. Fixed by sharing the recording matrix and
  cancellation rules across core objects and persistence decoding, with browser
  public record/result validation retained. The consolidation pass removed only
  the live-event semantic mirror; valid plain and compound cancellation remains
  covered.
<a id="bug-0259"></a>

- MINOR - FIXED (2026-08-26). Scalar error-family drift. Shared decimal and
  public event decoders classified malformed strings as wrong types, while
  very long canonical Scalar64 overflow escaped as Python's generic conversion
  error. The native file-id decoder also accepted integer/list coercion and
  carried a redundant optimization-sensitive assertion. Cause: combined
  type/grammar checks and conversion before domain validation. Fixed with
  exact type/grammar/domain error families, bounded-domain comparison before
  conversion, persistence event decoding, and explicit 16-byte unsigned
  construction. Public payload and optimized-mode regressions preserve valid
  full-width identity and unchanged volume/hash/epoch semantics.
<a id="bug-0260"></a>

- MODERATE - FIXED (2026-08-25). Native file-identity narrowing. Scanner and
  preflight could observe Windows/Python file indexes wider than 64 bits while
  executor and verifier reconstructed only legacy high/low 64-bit fields and
  the ledger stored signed SQLite integers. The same file could therefore
  compare differently across safety boundaries or fail persistence. Cause:
  three consumers owned incompatible native and storage representations.
  Fixed with one complete core-owned `FILE_ID_128` adapter, witnessed NTFS/ReFS
  stat equivalence, canonical full-width text through codecs and ledger v4,
  and removal of legacy high/low handle projection and numeric storage.
<a id="bug-0261"></a>

- MINOR - FIXED (2026-08-27). Cross-consumer schema acceptance drift. The core
  decoder previously retained v3 history compatibility beside v4 while the live
  browser and canonical history projection accepted different populations.
  Cause: consumer-local compatibility lacked one event/data epoch and removal
  point. Production events are exact-v5-only; the private v3/v4 decoders,
  exclusive helpers, and positive compatibility fixtures are removed.
  Removal guards and all-family negative cases pin the source boundary;
  co-batched retired-version events preserve the drain cursor and replay.
<a id="bug-0262"></a>

- MODERATE - FIXED (2026-08-22). Lossy-progress authority conflation. Forced
  control snapshots combined aggregates from an earlier throttled emission with
  live item-attempt state, producing internally contradictory pause/cancel views;
  field-local validation admitted them. Fixed by central field and transition
  semantics, authoritative-live forced snapshots, cross-field v4 invariants,
  self-described phase and opaque attempt identity, and separate
  reporter-transition, settlement-oracle, and browser-reducer regression layers.
<a id="bug-0263"></a>

- SEVERE - FIXED (2026-08-10). Logical-root authority omission. Verifier
  contexts carried reviewed mount and volume facts but not the exact logical
  root, so a malformed selection could admit one reviewed authority and open a
  different root on the same volume; default native entry points could also run
  unbound. Fixed with one ephemeral `RootAuthority`, exact selection-root
  refusal before state shortcuts/read/record work, and fresh admission before
  each readable item. Production inventory derives authority from its current
  resolution and post-copy from the reviewed plan; opened-handle and final-path
  checks remain independent. Unbound mode is limited to explicit fake/custom
  readers.
<a id="bug-0264"></a>

- MINOR - FIXED (2026-08-10). Reserved-name coverage gap. Path validation
  rejected ordinary reserved names but admitted `CONIN$`, `CONOUT$`, and the
  superscript-one/two/three COM/LPT aliases recognized by Windows. Those names
  cannot safely participate in the ordinary relative-path contract. Fixed by
  extending the one core reserved-basename set with case- and extension-aware
  coverage; unsupported device namespaces remain refused separately.
<a id="bug-0265"></a>

- MINOR - FIXED (2026-08-09). Boundary-local diagnostic sanitization. Scanner
  enumeration warnings and executor failed/canceled temp-cleanup wrappers used
  raw exception text, allowing `\\?\` spelling to enter public results or
  durable history despite the shared logical-path contract. Fixed by applying
  logical filename rendering before warning/result construction, including
  copied-backup cleanup notes, with focused public and durable cleanup-detail
  regressions.
<a id="bug-0266"></a>

- MODERATE - FIXED (2026-08-08). Inconsistent native-path adaptation. A managed
  path over the legacy Windows limit could fail before execution because some
  service, preflight, scanner, executor, or verifier calls used ordinary
  spelling, while native-prefixed errors could leak into durable/user detail.
  Cause: long-path conversion was local and incomplete rather than a shared
  logical/native contract. Fixed end to end with ordinary domain paths,
  conversion at every native I/O boundary, logical diagnostics, and refusal of
  device or ordinary-ambiguous absolute components that could retarget a root.
  SQLite database-file long paths and network-share coordination remain out of
  scope.
<a id="bug-0267"></a>

- MODERATE - FIXED (2026-07-30). Permissive JSON type coercion. Schema and sequence
  floats were truncated, scalar fields were stringified, and terminal
  `canceled="false"` became true. Cause: the versioned event decoder used
  Python conversion constructors instead of validating transported JSON types;
  fixed with exact integer/boolean/string decoding across envelopes, terminal
  results, phases, and nominal items.
<a id="bug-0268"></a>

- MODERATE - FIXED (2026-07-30). Recursive JSON validation gap. The security spike
  accepted boolean/float schema 1, duplicate keys, exponent-overflow infinity,
  and escaped lone surrogates; a handler could run on the last two before output
  validation noticed them. Cause: validation covered JSON syntax and top-level
  shape but not exact discriminators or recursive request values; fixed with
  duplicate-key rejection, exact schema typing, valid-Unicode checks, and
  recursive finite JSON validation before handler dispatch.

## WORKFLOW AND CLI

### Sync preflight

<a id="bug-0537"></a>

- MODERATE - OPEN (2026-12-30). Root spelling conflation. Distinct NTFS
  sibling folders named U+10400 and U+10428 resolved separately but
  Setup and Sync validation rejected the pair as nested or identical.
  Preflight's overlap predicate agreed. Cause: the root checks fold
  these names together with `normcase` even though their file identities
  and relative keys differ ([BUG-0353](#bug-0353)). This safe refusal
  occurs at a [retained spelling check](DEFENSE.md#253-guard-family-dispositions).
  Reproduced again and deferred by the user on 2026-12-30. No row owns
  a change to root identity. Before relaxing the check, verify aliases,
  missing targets and identical and nested roots across all three paths.

<a id="bug-0505"></a>

- MINOR - FIXED (2026-12-26). Moved drive guidance ambiguity. A paused
  Sync can ask for reconnection when the original drive is connected
  under another letter. The runtime checks the reviewed path and its
  volume, so a missing path or different volume there blocks Resume.
  The guidance does not explain that the original path matters. Unlike
  [BUG-0490](#bug-0490), the reviewed volume check prevents substitution.
  Reproduced with a substituted volume and an unavailable path. The
  workflow now names the affected side and asks for access at its
  original path, including restoring a changed drive letter. Both
  individual and bulk Resume retain the saved run.

<a id="bug-0504"></a>

- MINOR - FIXED (2026-12-26). Resume refusal overflow. With 48 pending
  destinations created during a pause, resumed Sync failed with two
  omitted details and no explanation. Sync joined every refusal before
  the terminal size check dropped both messages. It now budgets for the
  phase prefix and falls back to a refusal code and count. Checked four
  and 48 pending copies and multibyte Verify details. Raw wording remains
  [BUG-0476](#bug-0476).

### Preset availability

<a id="bug-0474"></a>

- MODERATE - OPEN (2026-12-23). Folder-mounted volume lookup omission. A volume
  mounted only in a folder, with no drive letter, reads as offline ("recorded
  volume is not mounted") to a preset and in the Edit setup draft while it is
  connected. Cause: `admit_preset_location` looks
  a saved volume up by identity with no mount hint, and
  `NativeMountedVolumeResolver` tries only its hints and the drive letters.
  Reproduced with that resolver over a simulated volume, not a real folder mount.
  With the mount as a hint it finds the volume. Siblings, traced: Plan again
  passes its plan's reviewed mount, a remembered location its recorded one and a
  browsed or typed folder its own; a task canceled before any plan has none. Nothing is started or changed by
  it. Presets had it before M2-B9a, whose draft reuses their lookup and cannot be
  started. Decided for M2-B9b (user, 2026-12-23): kept as is. Retry refuses for such a volume and the user browses for the folder through Edit setup; the refusal must not say the drive is disconnected.

<a id="bug-0448"></a>

- MINOR - FIXED (2026-12-21). Preset volume label omission.
  A preset with a missing folder showed only its serial even when the
  resolver had identified the mounted disk. The availability projection
  discarded the label when folder resolution failed. The probe now keeps
  the selected disk's label for missing and unavailable folders, and the
  bridge accepts both states. Offline and ambiguous volumes still have no
  label. Folder admission and the reported availability stay unchanged.

### Execution temporary cleanup

<a id="bug-0365"></a>

- MINOR - OPEN (2026-12-14). Unreadable target cleanup omission. A deny ACL
  put on an existing target folder after review makes Execute end
  `filesystem=failed; disposition=ran` with a raw `PermissionError` on stderr
  and no next step; nothing on disk changes, and the next run refuses at
  review with `incomplete_target_scan` and guidance. Cause: execution calls
  orphaned-temporary cleanup (`remove_orphaned_temps`, whose `os.scandir`
  raises, `modules/executor/native.py`) without a typed refusal or guard
  (`workflows/sync.py`), after preflight caught its own `OSError`. Found at
  M2-A9e's review and traced at M2-B12's design; the outcome is truthful,
  since a run was attempted and the filesystem did fail. A named non-goal of
  M2-B12 (user decision, 2026-12-14).

### CLI error ownership

<a id="bug-0534"></a>

- MINOR - FIXED (2026-12-30). History run argument conflation.
  With a recorded run, `history "" --json` returned the run list and
  exit 0. Adding `--limit 1` also succeeded. An empty run supplied by a
  script silently selected a different operation. Cause: the CLI tested
  the run's truth value. It now lists runs only when RUN is omitted.
  An explicit empty value fails before a read with exit 2 and `run-empty`,
  as for `verify --run ""`. Checked text and JSON with and without
  filters and a limit. Compare [BUG-0524](#bug-0524).

<a id="bug-0524"></a>

- MODERATE - FIXED (2026-12-28). Empty database option conflation.
  An empty shell variable selected the default database pair because
  CLI admission treated empty paths as omitted. The CLI now refuses
  either explicit empty override before choosing paths. Settings reads
  and writes cover separate empty arguments and trailing `=`, exit 2,
  text and JSON, untouched defaults and valid omission.

<a id="bug-0371"></a>

- MINOR - FIXED (2026-12-28). Database path input misclassification.
  A control character such as U+0007 in a database path reached filesystem
  calls. Maintenance reported a failed check, backup or restore, while sync
  and inventory reported an unavailable database. The spelling check missed
  C0 controls and some commands skipped it. Common CLI admission now checks
  both options before dispatch and returns input error `2` without writing.

<a id="bug-0370"></a>

- MINOR - FIXED (2026-12-28). Settings read misclassification. With a
  folder named `settings.json`, `sync --plan-only` blamed the roots and
  exited `2`. Cause: the planning request let the read's `OSError` reach
  the general planning-input handler without identifying its source.
  The runtime now identifies that read before submission. Text and JSON
  report `4`, `settings-read`, as `settings show` does. Malformed content
  keeps its configuration guidance and saves keep their own failure path.

<a id="bug-0368"></a>

- MINOR - FIXED (2026-12-15). CLI phase-span start conflation. An error
  while `namisync sync` waited for its plan or execution to settle was
  reported as one that never started: "Planning could not start" or
  "Execution could not start" (`could-not-start`), or, for an `OSError` or
  `ValueError` in the plan wait, "Planning input error" (`2`) blaming the
  roots. The same held for an error reading an execution's details after it
  copied every file. Shown by injection (a lost observation, unreadable
  details); no natural trigger was observed. A `SessionAdmissionRefused` in
  the wait would have exited `3`, but it is raised only at admission, so that
  case was unreachable. Cause: one `try` in `_run_sync` covered the start, the
  wait and the details read, so its handlers named the start for every later
  phase. Each start now has its own handler; a later failure ends
  `did-not-settle`, or `could-not-finish` with the run's headline and result
  (M2-B17).

<a id="bug-0369"></a>

- MINOR - FIXED (2026-12-15). CLI typed error misclassification. A database
  pair refused at a command's start exited `4` "could not start" instead of
  `3` `database-pair-refused`; an invalid `settings.json` was "Planning input
  error" with root guidance; a lost dispatcher session at a location start
  (injected) was "Unknown location" (`2`); and the population limit when
  listing a finished inventory was a traceback. In text mode, a closed stdout
  after `backup` or `restore` wrote said "could not start ... Nothing was
  changed." Cause: broad `ValueError`,
  `KeyError` and `Exception` handlers, and `main()`, gave each typed error the
  meaning of whatever they wrapped. Every broad handler and `main()` now ask one table
  (`namisync/interfaces/cli_errors.py`) first, held equal to the public error
  classes by a drift guard (M2-B17).

### Location ids across a restore

<a id="bug-0472"></a>

- MINOR - FIXED (2026-12-23). Replaced-ledger recording misdirection. When a
  restore by another process landed after `namisync verify --run` was admitted,
  the run checked nothing and exited `4`, but the command also said to "fix the
  ledger path or access", where nothing was wrong, and `--json` kept the
  desktop's "Choose the folder again." in `result`. Cause: the
  [BUG-0466](#bug-0466) fix made this failure reachable, and
  `_render_result_warnings` gave every degraded recording one direction. The
  command line now recognizes the failure by the type name in the result, omits
  that direction and words the result's next step as its own. Event lines and
  History keep the recorded text. The `--location-id` and path routes name no
  ledger, so they do not reach it.

<a id="bug-0469"></a>

- MINOR - FIXED (2026-12-28). Missing-row listing hint option omission.
  When a path matched no row, the CLI suggested a bare list command that
  could read the default pair or show the wrong set of rows. The hint
  now includes the selected database options and uses `--acknowledged`
  for restore. Both verbs were checked on a custom pair without changes.

<a id="bug-0468"></a>

- MINOR - OPEN (2026-12-23). Forget task reference instance loss. After
  `namisync restore` in another process, the Data page can refuse to forget or
  purge a folder because "1 open task uses it", naming a task on another folder
  that had the id in the replaced ledger. Cause:
  `LocalWorkflowRuntime.ledger_references`, which the service's
  `_task_references` calls, matches retained Inventory views and integrity
  results by location id alone (`names`). Inventory details carry an
  instance but `RetainedInventoryIntegrity` lacks one. The service also
  matches task details by id alone.
  It fails safe and nothing is deleted, but the refusal is wrong about the task.
  Closing the named task lets Forget proceed. Reproduced for Forget; Purge uses
  the same check (read from the code). Older than M2-B22, whose checkpoint
  review found it. Sibling of [BUG-0462](#bug-0462).

<a id="bug-0467"></a>

- MINOR - FIXED (2026-12-28). Inventory listing instance loss. If another process
  restored the ledger after an inventory scan, the CLI could print another
  folder's rows and mappings under the scanned root and exit `0`. Cause:
  `_render_inventory` listed by location id alone. It now checks the scan's
  ledger after reading both and before showing either. A replacement leaves
  the completed scan and recording outcomes intact and ends the listing with
  exit `4`. Real restores covered both gaps and the related `locations` reads
  ([BUG-0462](#bug-0462)).

<a id="bug-0466"></a>

- MODERATE - FIXED (2026-12-23). Run-scoped verify instance loss. If another
  process restored the ledger while `namisync verify --run RUN` started, it
  could verify a different folder, exit `0` and record that success in History
  while a corrupted copy in the run's own target went unreported. Cause:
  `start_run_verify` resolved the run to a location id and started verify with
  the id alone, so the last lookup took any ledger. The scope now gives the
  ledger instance read before that id to the verify request, whose lookup and
  claim refuse a replaced ledger ([BUG-0460](#bug-0460)). Real
  cross-process restores cover both gaps. It was the only start from a run: the
  desktop's verify of copied files takes its view's instance, and baseline and
  rebaseline have no `--run`.

<a id="bug-0464"></a>

- MODERATE - FIXED (2026-12-23). Missing-row command instance loss.
  `namisync missing acknowledge` or `restore` could change the acknowledged
  state of other files' missing rows and count them applied, if another process
  restored the ledger while it ran. If the restored ledger had no such location,
  it reported success with the later pages of rows unchanged. Cause:
  `change_missing_visibility` read pages of row ids and changed each by id
  without comparing the ledger instance. The command now reads the instance
  before it checks its scope, and compares it after each page and under each
  row's claim; one cut short says how many rows it had changed, in the replaced
  ledger. Real cross-process restores cover each step. Sibling of
  [BUG-0461](#bug-0461). Left as they are, and recorded nowhere before: a
  `--location-id` copied from an earlier listing acts on whichever folder has
  that id now, and `missing acknowledge` prints only `location N`, never the
  folder.

<a id="bug-0463"></a>

- MINOR - FIXED (2026-12-28). Command-line location instance loss. A restore
  between folder lookup and History admission could stamp a location id with
  the replacement ledger's instance and make History name another folder.
  Cause: a typed `--location-id` reached the workflow without an instance.
  Inventory and integrity now bind it before lookup and carry it through the
  same lookup, History and registration checks as a remembered id
  ([BUG-0460](#bug-0460)) or a run target ([BUG-0466](#bug-0466)). Real
  restores covered all four commands. An id typed after a restore still
  refers to the current ledger.

<a id="bug-0462"></a>

- MINOR - FIXED (2026-12-28). Data page location instance loss. After a
  restore, a folder could show another folder's counts and paging could
  skip or repeat folders. Cause: counts and cursors took an id without
  its ledger instance. Locations and the CLI's `locations` now check each
  page and count against the instance read before the first page. Both
  discard the list on replacement. Refresh starts again without the old
  selection. Purge and Forget still commit only against their own review
  tokens.

### CLI commit tokens

<a id="bug-0535"></a>

- MODERATE - FIXED (2026-12-30). Location review option omission.
  On a custom database pair, Forget and Purge suggested reviewing the
  same location id without its database options when a JSON request
  omitted both `--review-only` and `--commit`, or supplied a malformed
  or mismatched token. Running the suggested review with `--json`
  reviewed a different folder with id 1 on the default pair.
  Deletion still needed a separate commit. Cause: the CLI built advice
  from the verb and id alone, as in [BUG-0469](#bug-0469). O29 now
  uses one command for input errors, changed reviews and uncertain
  outcomes. It quotes supplied database options or asks for the same
  options when the stream cannot show a path. Checked both verbs with
  competing ids, single and paired overrides, and interrupted commits.

<a id="bug-0375"></a>

- MINOR - CLOSED (2026-12-28). Commit token option drift. M2-B12 reported
  that changing the saved `verify_after_execute` setting after review
  changed CLI verification. The report assumed CLI sync used that desktop
  default. The CLI passes the executing command's `--verify-after-copy`
  flag to the service. With either saved-setting change, the reviewed token
  matched and the file copied. Only commits with the flag ran a Verify phase,
  as specified under [Commit tokens](COMMANDLINE.md#commit-tokens).

<a id="bug-0374"></a>

- MINOR - CLOSED (2026-12-28). Commit token ledger-copy acceptance. The CLI now states
  the actual comparison on refusal and warns at review that a manual
  file copy can retain the same instance. A token still binds the ledger
  instance, plan and selection. It cannot distinguish an unmarked copy or
  bind History. No change to identity or token format.

### Database admission presentation

<a id="bug-0528"></a>

- MINOR - FIXED (2026-12-28). Claim access guidance misdirection.
  Backup lost the claim acquisition phase and suggested unreadable databases.
  Prune treated a directory occupying History's claim as a denial on its
  parent. Backup now carries the claim failure to the same guidance as
  [check](#bug-0494). History names an obstructed claim even when it
  is a junction to the parent. Only the later writability check uses
  `same_place` to identify a denied folder. Checked text and JSON, real
  contention, parent denial with ordinary and extended paths and a later
  failure with and without a published ledger copy.

<a id="bug-0495"></a>

- MINOR - FIXED (2026-12-28). Missing ledger run verification misdirection. With one
  database missing, `verify --run` suggested creating it. A new database
  cannot supply the run's records. The CLI had reused the location-id
  direction. It now names the original pair or a suitable backup of the
  missing role. Both roles are covered with explicit paths.

<a id="bug-0494"></a>

- MINOR - FIXED (2026-12-28). Claim file access misdirection. `check`
  blamed writable folders for an open failure on a read-only claim or
  a directory at its name. The command treated every claim open error
  as a folder problem. Guidance now covers a possible holder, the file
  and its folder. Both cases still refuse without database writes.
  See [BUG-0471](#bug-0471).

<a id="bug-0493"></a>

- MINOR - FIXED (2026-12-28). Upgrade in progress misdirection. A reader
  seeing an older version during an upgrade directed the user to start
  another update. Readers without a claim cannot tell whether an upgrade
  is underway. The shared older-version direction now advises waiting in
  that case and retains the update instructions for an idle pair.

<a id="bug-0492"></a>

- MODERATE - FIXED (2026-12-28). Moved-in backup recovery misdirection. A backup
  moved over the ledger with a WAL beside it could not serve as its own
  restore source. Moving it away left a missing main with live sidecars.
  The advice ignored both refusals. Desktop and CLI guidance now keep
  the set together. Check and admission point to a separate standalone
  backup. A restore from a copy of the intact backup preserved the moved
  main and WAL and passed Check. Sidecar-free self-restore still works.

<a id="bug-0471"></a>

- MINOR - FIXED (2026-12-28). History claim holder misclassification. Saving a
  note while another program held History's claim without sharing it
  suggested changing permissions. The open returned a PermissionError
  without a Windows code, which the direction treated as a known cause.
  History now suggests closing a possible holder before checking access.
  Note and maintenance tests cover unshared handles, read-only files
  and the distinct refusal for an actual maintenance lock.

<a id="bug-0470"></a>

- MINOR - OPEN (2026-12-23). Check constraint violation omission. `namisync check`
  reports a History as `ok` when a row in it violates a table's CHECK, while
  `namisync backup` refuses that file as failing its integrity check and tells the
  user to run `namisync check` to see which database is affected. This misleads
  about durable state, but only tampering reached it: the reproducer turned the
  constraints off and removed the triggers to write the row. Cause: SQLite's
  `integrity_check` reports a violated CHECK on a writable connection and `ok` on
  the read-only (`mode=ro`) one that `check` uses. Nothing is changed, and no
  backup is made of the file. The ledger takes the same path (inferred). Older
  than M2-B11, whose checkpoint review found it.

<a id="bug-0457"></a>

- MINOR - OPEN (2026-12-22). Abandoned validation copy accumulation.
  Killing a command while it validates a database that has a WAL leaves a
  hidden `namisync-db-contract-*` folder beside the databases, holding a
  copy of up to the whole database. `check` does not list it and nothing
  removes it. Cause: the private image in `db/contracts.py` is removed only
  by its own process. Older than M2-B3c, whose checkpoint review found three
  after a stress run with 20% kills. Only disk space is lost.

<a id="bug-0456"></a>

- MODERATE - FIXED (2026-12-22). Interrupted restore original omission.
  A restore over a database that does not check `ok`, killed after its last
  set-aside rename and before the new image arrives, leaves the original
  whole under `<main>.replaced-<stamp>Z`. `namisync check` then reports the
  database missing and offers to start a new one or restore a backup,
  without naming that file. Nothing is deleted. Cause: `check` named a kept
  original only while a sidecar remained beside the missing main, and listed
  only reset's set-aside files. Fixed with [BUG-0455](#bug-0455): `check` and
  reset now give the commands that copy it back, even with both databases
  gone, and `check` lists what a restore set aside.
  Accepted by the user, 2026-12-23: a start, sync or inventory still creates
  an empty database beside a kept original with no sidecar left, and `check`
  then lists that file without the copy commands. The state lasted 0.7 ms
  (median) and 1.7 ms at most in 40 restores of a small damaged ledger, and
  otherwise needs the last rename to fail. The original had already failed
  its check, and the backup being restored remains. Refusing would also stop
  a user who deleted a database on purpose after an earlier restore.

<a id="bug-0455"></a>

- MODERATE - FIXED (2026-12-22). Interrupted replacement and empty state
  conflation. After the main moves but a sidecar remains, `namisync locations`
  said there is no ledger yet or `namisync history` reported no retained runs.
  Both exited 0, so a split database read as a fresh one. Start and sync
  refused it with advice to check access. Cause: each reader took an absent
  main alone as an empty place. `database_exists` in `db/maintenance.py` now
  reads a missing main once for admission, reads, `check`, restore and reset.
  Commands that read the ledger, and `history`, refuse with exit 3 beside files
  that may hold its records. A folder that cannot be listed is never empty.
  Tested with real kills after each rename, for both databases.

<a id="bug-0454"></a>

- MODERATE - FIXED (2026-12-22). Schema damage admission misclassification.
  At startup, sync and History, undecodable schema text produced
  `database-unavailable` and access advice instead of a direction to
  `namisync check`, which identifies the damage. Cause: the admission probe in
  `db/contracts.py` recognized damage by SQLite error code alone, and the text
  decoding failures in [BUG-0442](#bug-0442) have none. `is_damage` there is
  now the one classifier for admission, maintenance and updates. Any other
  uncoded error stays an access problem.

<a id="bug-0447"></a>

- MINOR - FIXED (2026-12-20). Retained History result misdirection.
  A purge that finished while Database was open could say "History lists
  the run" on return to Locations even after an older History backup was
  restored. Cause: the desktop described a recording receipt as a current
  listing. The shared purge and forget message now reports what History
  recorded at the time, including partial recording. The action, History
  contents and unconfirmed results are unchanged.

<a id="bug-0446"></a>

- MINOR - FIXED (2026-12-28). Damaged ledger access misdirection.
  A malformed locations page passed schema admission and then produced
  access advice because the bridge grouped raw SQLite errors together.
  Data reads now use the database damage classifier for locations, counts
  and deletion reviews. A damaged table page and denied access exercise
  the distinction. Commits, History and CLI behavior are unchanged.

<a id="bug-0445"></a>

- MINOR - FIXED (2026-12-22). Read-only restore uncertainty. Replacing a
  read-only main left another backup on each retry and reported an
  unconfirmed restore. The in-place copy first discovered the attribute
  when SQLite tried to write. Restore and reset now check the main
  and its sidecars in `db/maintenance.py` before saving a copy and name the
  files to clear. A main that permissions protect still ends unconfirmed.
  Repeated attempts against both roles leave the files unchanged.

<a id="bug-0444"></a>

- MODERATE - FIXED (2026-12-20). Backward clock backup eviction. After a
  clock rollback, restore called the previous database the newest backup.
  The next backup could remove its only copy because rotation ranked files
  by UTC stamp. Maintenance now numbers publications under the exclusive
  claim and rotates by generation. The desktop names the kept copy.
  The workflow regression restores one day back and checks the saved bytes
  after the next backup.

<a id="bug-0443"></a>

- MODERATE - FIXED (2026-12-22). Set-aside WAL omission. Moving the WAL
  before the main could leave a ledger that checked clean with committed
  rows and their fault missing. Restore and reset now move the main first
  in `db/maintenance.py` and put it back last on rollback. An incomplete
  rollback names each file. After real kills with sidecars still in place,
  startup and sync refused the split set. Following the directions from
  check and both replacement refusals recovered all six rows and the fault.

<a id="bug-0442"></a>

- MODERATE - FIXED (2026-12-22). Undecodable schema damage misclassification.
  Invalid UTF-8 in a History trigger made check report an access problem
  and blocked replacement. Python's SQLite binding reports this text
  decoding failure without an SQLite error code, or raises
  `UnicodeDecodeError` when SQLite's own message quotes the damaged name.
  `is_damage` in `db/contracts.py` recognizes both for check, restore
  and reset. Other uncoded errors retain their classification. Restore and
  reset both replace the damaged History in the regression test. Admission
  followed under [BUG-0454](#bug-0454).

<a id="bug-0441"></a>

- MINOR - FIXED (2026-12-28). Database condition access conflation. History,
  backup and a completed restore's closing note could suggest permissions
  or space for a lock or a stray rollback journal. Cause: admission and
  backup collapsed different failures into one access direction.
  Cold readers now avoid locked SHM bytes ([BUG-0320](#bug-0320)).
  Admission names a journal and distinguishes SQLite lock codes from
  access errors. Backup keeps its counts and copy on one read snapshot,
  distinguishes a source read from a failed write and names the failed
  role. Checked both roles, the kept ledger copy after a History failure
  and the advisory History record after restoring the ledger.

<a id="bug-0440"></a>

- MODERATE - FIXED (2026-12-20). Database guidance selection mismatch. The
  desktop's directions after a database problem named commands without its
  databases. Following the startup dialog of a window opened with `--data-dir`
  replaced the healthy default ledger with a restored backup (the old one was
  kept), a failed backup's directions would do the same, and the one complete
  restore line named a command a packaged install does not have on its path.
  A History locked by another program was also sent to `namisync check` instead
  of being waited for. Cause: layers that cannot know the interface or the
  selected databases wrote the instruction. Those layers now state the
  condition with typed facts, and `interfaces/database_guidance.py` words the
  step for each interface (M2-B23); the desktop shows `check` on its own pair,
  by its full path where it is beside the program, as in the documented
  install, and leaves the choice of a backup to the user. Siblings checked: every
  reason and History remedy, by running each command the desktop shows beside
  a healthy default pair.

<a id="bug-0436"></a>

- MODERATE - FIXED (2026-12-20). Advisory History admission conflation. On the
  command line a missing, damaged or unreadable History refused `forget` and
  `purge`, whose History record is advisory, and the missing case directed to
  a ROOT they do not take. A read-only History gave no warning at review, and
  the result then directed to `check`, which reported it healthy. Cause: both
  commands admitted the database pair as a sync does, and the advisory check
  tested only whether History could be read. They now admit the ledger alone;
  the check also finds a History that cannot be written, and each problem
  carries its own direction. Nothing was deleted by a refusal. Found by
  M2-B3a's checkpoint review; present from `a2bb476f`.

<a id="bug-0372"></a>

- MINOR - FIXED (2026-12-28). Busy read admission conflation. During a
  missing-row update, `missing list` could suggest preserving the files
  and `history` report no usable ledger. Cause: an ordinary write blocked
  the SHM read ([BUG-0320](#bug-0320)) and optional membership lost the
  reason for a failed read. Reproduced with a held writer, inferred for
  the original race. Both readers now see committed data during a
  WAL write. An exclusive lock gives retry guidance. When the optional
  ledger cannot be read, History still lists the runs with unknown
  membership and a conditional retry suggestion.

### Recorded purge and forget runs

<a id="bug-0506"></a>

- MINOR - FIXED (2026-12-28). Saved work warning omission. Forget and nonempty purge
  reviews now warn that unfinished saved tasks using the location can
  block commit. Only commit checks saved work under the exclusive
  claim. The review token cannot override a block.

<a id="bug-0438"></a>

- MODERATE - FIXED (2026-12-20). Purge and forget commit outcome conflation.
  An interrupt landing while the ledger's COMMIT ran left the rows deleted
  and History's run `failed`, which means nothing was deleted; `--json` sent
  the user to that record. Cause: the runtime's shared commit path
  (`_commit_location_maintenance`) recorded every raised error as a failure
  before knowing whether the transaction had committed. An error raised once
  the commit has begun now records no end, so the run reads as unfinished;
  one raised before it still records a failure, since the transaction rolled
  back. Reproduced with a console Ctrl+C at 150,000 rows, where the commit
  took about 0.13 s. Present from `a2bb476f`. Sibling: `missing acknowledge`
  already worded its interrupt as unknown.

<a id="bug-0437"></a>

- MODERATE - FIXED (2026-12-20). Past-run and present-ledger conflation.
  History worded past events from what the ledger held when read: a forget
  killed before its commit read "Forgotten" once a later forget removed the
  location; purge and forget runs lost their path after a restore; and
  `verify --run` and `recent` denied records a forget had cleared. Cause: the
  unfinished-run rule lived in the page and looked only at the location's
  presence, and the path came from the current ledger. One verdict in the
  workflows layer now reads the run's own record and History's other forgets,
  for the page and the command line, and says when the outcome cannot be
  known. Found by M2-B3a's checkpoint review; present from `a2bb476f`.

### CLI cancellation

<a id="bug-0367"></a>

- MODERATE - FIXED (2026-12-28). CLI commit interrupt cancellation omission.
  Ctrl+C late in `sync --commit` planning still let four files copy with
  exit 0, even when the CLI announced cancellation. At the Execute prompt
  it raised a traceback. Cause: the CLI wait discarded the interrupt when
  planning finished and reported even rejected requests as accepted.
  The wait now reports acceptance separately and returns the interrupt
  with the result. Sync stops before issuing a token or executing an
  interrupted plan and handles the prompt interrupt. Private Windows
  consoles exercised real Ctrl+C before and after settlement, including
  execution and inventory, which keep their actual outcomes.

### Disk scheduling

<a id="bug-0325"></a>

- MODERATE - FIXED (2026-11-27). Remounted binding disk-key substitution.
  An inventory or integrity session whose volume had moved to another letter
  (an HDD volume now at `M:`, its binding recorded at `F:`) was keyed by
  whatever volume held the recorded letter, here an NVMe volume, so it got no
  disk key and could overlap another session on the same HDD; the workflow
  itself scanned the right volume. Found by independent review with real
  resolution and disk reads. Cause: the M2-A8 reader took the binding's
  stored `selected_mount` as its current mount. Fixed by finding the binding's
  volume by its `VolumeId` among the recorded mounts and current local drive
  letters, reading only those core admits as local volumes.

### Prompt ingress

<a id="bug-0439"></a>

- MINOR - FIXED (2026-12-28). Confirmation prompt decoding omission. The shared CLI prompt now
  reports an input error (exit 2) if the answer cannot be read or decoded.
  Sync, reset, prune, forget and purge all stop before confirmation.
  End of input and other answers still decline normally.

### Launcher ingress

<a id="bug-0529"></a>

- MINOR - FIXED (2026-12-29). Data directory spelling validation gap.
  A desktop `--data-dir` ending in a dot or space could create a shortened
  directory before startup failed. `AppPaths` checked locality alone.
  Desktop and CLI now share the core spelling check before resolution.
  Desktop still requires an absolute local path. Lease tests cover both
  suffixes, a parent component and an extended drive path. CLI and
  desktop also check components that a later `..` would remove.

<a id="bug-0269"></a>

- MODERATE - FIXED (2026-11-04). Complete-request admission omission. The GUI
  launcher accepts a Windows argument vector containing 66,123 UTF-8 bytes and
  constructs `GuiArguments(Path(value))`, exceeding the common 65,536-byte
  external request ceiling before interface construction. Cause: its closed
  argument grammar had no whole-request bound, while the console CLI did.
  A real subprocess probe used a 22,279-UTF-16-unit command and intercepted
  application path resolution after observing construction. This establishes
  an ingress-contract violation. Shared command-line admission now rejects
  before Path/GuiArguments and host imports for both data-dir spellings.
  Exact-limit, first-excess, malformed argument and real native-argv tests cover
  the boundary; the existing CLI byte-counting behavior is retained. Evidence:
  `adapters-gui-ingress-receipt.json` in [EV-0009](../evidence/EV-0009/README.md).

### Output rendering

<a id="bug-0360"></a>

- MINOR - FIXED (2026-12-03). Execute refusal guidance omission. When Execute
  refused a plan, the CLI printed only the refusal lines and no next step.
  It now prints "Rerun the same sync command to review a new plan." when
  every refusal is a change since the plan, and "Resolve the listed refusals,
  then plan again." otherwise. A test classifies every `RefusalCode`.

<a id="bug-0270"></a>

- MODERATE - FIXED (2026-11-04). Redirected-output encoding mismatch. Japanese
  filenames failed CLI review or produced partial history with exit 4 on
  redirected cp1252 streams; retained file and database state remained intact.
  Cause: rendered Unicode reached a stream that could not encode it. A shared
  non-owning CLI output wrapper now emits unencodable characters as unambiguous
  `[U+XXXX]` markers, preserving encodable text, selected encoding, ownership
  and existing I/O-error handling. Parser diagnostics use the same boundary.
  Real module/console cp1252 and UTF-8 review/result/history cases, literal-marker
  controls and stream/error regressions pass. Evidence: the A2 reproduction and final
  results in [EV-0009](../evidence/EV-0009/README.md).

<a id="bug-0271"></a>

- SEVERE - FIXED (2026-11-04). Review-text layout-control injection.
  CLI review displayed legal filenames containing U+0085 or bidi controls as
  active text, allowing a filename to split review lines or visually reorder
  its spelling before commitment. Cause: the CLI escaped only C0/DEL, while
  parser errors also reflected unescaped arguments. The output formatter now
  covers the desktop's defended layout-control set with ASCII `[U+XXXX]`
  markers and doubles literal `[` to prevent marker collisions; argparse
  diagnostics use the same formatter. Shared desktop/CLI examples and real
  module/console sync-to-history checks cover raw path identity and redirected
  UTF-8/cp1252 output. Encodable ordinary Unicode remains unchanged; confusable text has
  the residual boundary owned by `DEFENSE.md`.

### Plan projection

<a id="bug-0541"></a>

- MINOR - FIXED (2026-12-30). Plan fixture dependency mismatch.
  At `d3349b0f`, computing the shared fixture's real fingerprint exposed
  a frozen set in the selection test's operation dependencies. Canonical
  projection requires a tuple, so the test stopped before checking the
  blocked dependent. The fixture now supplies the same id as a singleton
  tuple. No other test passed `dependencies=frozenset(...)`. The selection
  and safety assertions are unchanged.

<a id="bug-0272"></a>

- MODERATE - FIXED (2026-09-18). Subtree/direct membership confusion.
  Selection refresh raised an internal error whenever the retained selection
  included a directory operation with eligible descendants. The UI reported
  uncertain selection and reloaded the authoritative review. Cause: projection
  validation treated a subtree eligibility rollup as a direct operation count.
  Refresh now subtracts immediate-child rollups before checking own eligibility,
  retaining rejection of unavailable operations. Short/long nested-path tests
  and installed individual, bulk and highlighted checkbox roundtrips cover the
  correction; cloud-file and path-admission policies are unchanged.

### M1 Hardening

<a id="bug-0273"></a>

- SEVERE - FIXED (2026-10-13). Historical observation promotion. Baseline or
  Verify over any selection containing a previously observed, now-deleted file
  fails entirely before hashing, including whole-location CLI use; otherwise
  eligible present siblings receive no outcomes. This makes the core integrity
  workflow unusable for a routine deletion case, not merely one failed item.
  Cause: the workflow promotes the ledger's retained last-observed metadata to
  a current expected stat even for a non-present row, which the core selection
  contract rejects. The installed mixed-selection journey reproduces this
  explicit failed result; no successful evidence or file mutation is claimed.
  Workflow selection now supplies a current stat only for present rows, preserving
  historical metadata and the verifier's missing-result policy. Real Baseline,
  Verify and Rebaseline regressions cover a missing file and present sibling.

<a id="bug-0274"></a>

- SEVERE - FIXED (2026-08-30). Population-scaled authority revalidation.
  Execution, post-copy, and standalone-integrity workflows rebuilt or rescanned
  complete immutable authority around item callbacks, making their result
  streams quadratic. Cause: immutable base facts and mutable stream deltas
  shared one whole-graph validator at both transfer points and per-item seams.
  Fixed by reconciling each synchronous settlement/completion delta in constant
  time, auditing each producer once on return, and removing execution plan
  hashing and duplicate immutable facts from callback guards. The separate core
  completion-membership defect is recorded above; no wall changed.
<a id="bug-0275"></a>

- MODERATE - FIXED (2026-08-29). Pre-checkpoint settlement gap. A direct
  workflow adapter's checkpoint callback could run after an executor changed
  settlement but before the workflow reconciled that change into its accepted
  stream, exposing a partially owned boundary to reentrant code. The built-in
  dispatcher checkpoint only reads control flags, but `RunContext` also admits
  adapter-owned callbacks. Cause: execution and result workflows checked
  mutable settlement only after the callback returned or raised. Execution,
  linked verification, and standalone integrity now reconcile before and after
  the callback; an unreported delta blocks re-entry while accepted-prefix and
  pause/cancel truth remain unchanged.
<a id="bug-0276"></a>

- MODERATE - CLOSED, BOUNDED (2026-10-01). Phase exception-frame retention.
  Cause: consumed errors retained request, plan, result or callback graphs
  through traceback links. Lifecycle, workflow, history, dispatcher, service
  and diagnostic consumers received targeted retirement fixes; document
  publication and completion failures also retire dependency frames. The
  remaining host startup/finalization, close/status/Retry and document callback
  review established no measured excess lifetime: the finalizer probe itself
  held its returned exception. This closes the unbounded raw-exception remainder,
  without claiming leak-free execution or adding product code. Reopen only for
  measured product-owned retention beyond the endpoints in
  [INTERFACES](INTERFACES.md#exception-retention-follow-up).
  Evidence: [EV-0025](../evidence/EV-0025/README.md) and existing host/document lifetime tests.
<a id="bug-0277"></a>

- MODERATE - FIXED (2026-08-30). Review-limit refusal provenance. A first-party
  plan or inventory collaborator could directly raise its domain's private
  exact signal and turn an internal bug into false `REFUSED+UNRUN`; a signal
  issued during another run did the same. Cause: private type and fact scope
  were mistaken for same-run provenance when the earlier public issuer
  choreography was removed. Fixed with distinct private plan/inventory signals
  carrying opaque domain-local admission tokens, logical overflow issued
  through the active plan capability, exact scope reconstruction, and raw-graph
  retirement. Tokenless, different-run, malformed, cross-domain, and lookalike
  failures never become refusal; reflective token forgery remains rung 4.
<a id="bug-0278"></a>

- SEVERE - FIXED (2026-08-27). Prepublication source-owner escape. Plan review
  could accept unbounded raw scanner, mapping, assignment, operation,
  observation, or refusal populations before a typed capacity outcome; generic
  copying could also retain undeclared collaborator state. Cause: final-shape
  validation did not gate each raw population or distinguish internal (rung 3)
  module adoption from reentrant (rung 2) callback custody. Fixed with
  independent first-excess gates; one exact adoption and immutable identity
  sharing for trusted-but-fallible internal scan, plan, world, and verdict
  returns; bounded capture of fallible mapping and reentrant callback results;
  reliable-state-before-callback ordering and immutable callback views; plus one
  final charge for unavoidable shallow scan/plan/world/verdict slots.
  Excess is `REFUSED+UNRUN` and saves no plan.
  Construction, sorting/index storage, previews, codecs, native/browser copies,
  complete graphs, exceptions, and multi-session owners remain outside active
  admission under [DEFENSE.md](DEFENSE.md) §1.3 and
  [BRIDGE.md](BRIDGE.md).
<a id="bug-0279"></a>

- SEVERE - FIXED (2026-08-28). Reliable result custody aliasing. The generic
  runner, execution workflow, and integrity workflow could give a callback the
  same item/result graph retained for terminal truth, or run a later validator
  before retaining an item whose emission had already returned. Mutation or a
  later mismatch could therefore rewrite or omit an accepted outcome. Fixed
  with one exact producer adoption into frozen, slotted public item shapes,
  detached pause accumulation, and accepted-prefix retention before later
  seams. Supported read-only terminal owners now share that one canonical item
  graph across separate pre/post-audit headers; reflective frozen-object
  corruption remains outside the supported fault model.
<a id="bug-0280"></a>

- SEVERE - FIXED (2026-08-28). Exclusion delivery replay. A pause during
  plan-exclusion delivery retained no acceptance position, so resume began at
  the first exclusion and replayed already accepted reliable outcomes. Cause:
  the count was local choreography rather than continuation custody. Exact
  execution v7 now requires `reported_exclusion_count`, advances it after each
  accepted plan-ordered exclusion before hostile cursor capture, refuses v6,
  and emits only the remaining suffix. Cursor cancellation cannot replay the
  accepted item; terminal refusal/failure/cancellation cannot become resumable
  midway. Crash-atomic publication is deferred.
<a id="bug-0281"></a>

- MODERATE - FIXED (2026-08-28). Terminal refusal control escape. Fresh
  preflight refusal emitted reviewed exclusions through a terminal-only helper,
  but a pause or cancellation raised there escaped direct workflow settlement
  and could become generic `FAILED+RAN` under dispatcher handling. Cause: the
  terminal control conversion had no typed refusal owner. Fixed by containing
  it as the error of a phase-free `REFUSED+UNRUN` result while retaining only
  the normally accepted exclusion prefix and opening no recorder or executor.
  The five pre-run failure/refusal sites now share one typed owner dispatcher,
  removing the divergent copies that produced this defect while retaining the
  distinct cancellation control path.
<a id="bug-0282"></a>

- SEVERE - FIXED (2026-08-28; hardened 2026-08-29). Recording boundary authority mutation.
  Recording open/fallback callbacks and linked run owners received mutable
  execution-set aliases, so a fallible collaborator could alter settlement,
  progress, identity, or recording truth after the last workflow check. Fixed
  by exposing only a frozen identity-preserving `RecordingSpec` and retaining
  the mutable execution set inside workflow attribution. Reduced fixed-reference
  and prior-overlay guards retain the first safe pre-callback projection through
  finish and context exit; ordinary, paused-cancellation, fallback-finish, and
  context-exit regressions cover the seam.
<a id="bug-0283"></a>

- MODERATE - FIXED (2026-08-27). Verify-continuation diagnostic retention.
  Linked execution bounded failure type and message separately, then retained
  their unchecked concatenation in paused verify custody. The continuation also
  retained a caller-owned phase instance, admitting subclass graphs, forged
  counters, later alias mutation, and unchecked encoder projection. Cause:
  terminal normalization ran only at final publication and no canonical owner
  existed for the intermediate whole value. Fixed by bounding executor inputs,
  counting each omission once, snapshotting an exact validated phase at
  admission, and reconstructing the exact continuation again at v7 encoding,
  public execution, and canceled settlement. Pause/resume, cancellation, and
  terminal counters retain the same truth.
<a id="bug-0284"></a>

- MODERATE - FIXED (2026-08-26). Exceptional terminal attribution loss.
  Exclusion-outcome rejection followed by recording-close failure could publish
  and store a failed terminal with clean recording, then scrub the only exact
  close witness. Cause: exclusion emission escaped workflow failure projection;
  the generic runner could only reconstruct accepted item truth. Fixed with
  one continuation-derived failed projection for ordinary and cancellation
  exits, accepted-only exclusions, and retained first sink-error precedence.
  Close attribution now reaches terminal before scrubbing; public runner and
  real runtime/dispatcher/store regressions cover partial acceptance as well.

<a id="bug-0285"></a>

- MODERATE - FIXED (2026-08-06). Cleanup-failure suppression. CLI terminal
  cleanup and final shutdown could fail without any visible indication. Cause:
  `_close_terminal` swallowed every exception and all three command paths
  discarded the service shutdown result. Fixed by reporting expected
  cleanup-pending timeouts and unexpected failures to stderr, inspecting every
  final `ShutdownView`, and preserving the settled typed result and exit class.
<a id="bug-0286"></a>

- MODERATE - FIXED (2026-08-04). Cross-mode result normalization gap. Cancellation
  without post-copy verification re-raised `Canceled` after ledger settlement,
  so the generic runner replaced degraded recording truth with `recording=OK`
  and both modes could omit unexecuted-plan exclusions. Cause: only the compound
  path normalized cancellation and neither branch merged executor output with
  exclusions. Fixed by returning one typed canceled result in both modes,
  preserving `ExecutionSet` recording, merging the complete ordered item stream,
  and omitting the execute phase only when verification was not requested.

<a id="bug-0287"></a>

- SEVERE - FIXED (2026-07-30). Settlement cleanup omission. A failed
  ledger open or final write while settling a paused or just-resumed execution
  left its exact run token permanently claimed in
  `LocalWorkflowRuntime._execution_started`, even though dispatcher made the
  session terminal. Cause: only successful recorder finish removed the
  process-local claim; fixed by releasing the validated exact start claim in a
  settlement `finally`, including thrown-open and degraded-finish regressions.
<a id="bug-0288"></a>

- MODERATE - FIXED (2026-07-30). Close-state publication race. One caller
  could mark the runtime closed and block in history-store close; a second
  caller then returned success before the first failed and reopened the runtime.
  Cause: the state lock protected flags but not the dependency-close attempt;
  fixed with a runtime-local close gate that serializes failure and retry.
<a id="bug-0289"></a>

- SEVERE - FIXED (2026-07-30). Resume-settlement authority confusion. A coherently
  tampered execute/verify continuation was correctly refused before domain work,
  but the refusal tried to reopen recording from the tampered selection. The
  recorder raised a run-token input conflict and left the original ledger run
  unfinished. Cause: resume-failure settlement reused the fresh/open recording
  path even though an earlier continuation had already established the run;
  fixed with a custody-bound finish-existing-run dependency, strict
  same-runtime start-token validation, and real dispatcher plus real-ledger
  pause/resume regressions.
<a id="bug-0290"></a>

- SEVERE - FIXED (2026-07-30). Plan-generation ABA race. Replacing a plan reset its
  selection revision to zero and discarded mutation receipts, so a lost
  checkbox response, Execute, or destructive confirmation formed against the
  old artifact could apply to a new artifact with identical deterministic
  operation ids. A mutation racing replacement could also report that stale
  state as applied. Cause: artifact identity changed but its concurrency epoch
  did not survive replacement; fixed by monotonically advancing revisions,
  retaining recognized gesture tombstones, checking the current artifact after
  mutation, and returning the new preview as a conflict.
<a id="bug-0291"></a>

- SEVERE - FIXED (2026-07-30). Typed admission-response mismatch. With
  trash-on-update disabled, typing `execute` returned a
  `confirmation-required` view that the CLI treated as an execution session,
  then crashed with `AttributeError` without updating the target. Cause: the
  facade added a two-step risk handshake without adapting the existing typed
  CLI confirmation; fixed by rendering the exact irreversible-update warning,
  forwarding the typed response as an exact boolean acknowledgement, and
  handling every named admission view defensively.
<a id="bug-0292"></a>

- MODERATE - FIXED (2026-07-30). Idempotency check/submit race. Two simultaneous
  first deliveries with one plan/inventory/integrity command id could both pass
  receipt lookup and submit separate sessions; the initial closure left
  execution outside that guard, and a plan retry revalidated paths before
  finding its receipt. ID-based retries also reread mutable inventory first.
  Cause: retry protection was applied inconsistently across session-creating
  families; fixed with bounded command-id single-flight guards around every
  family, raw gesture signatures checked before mutable validation, and
  shutdown-safe receipt publication.
<a id="bug-0293"></a>

- MODERATE - FIXED (2026-07-30). Bulk-selection validation coupling. A single
  safety-disabled operation beneath a folder made the entire folder toggle
  raise, leaving otherwise selectable siblings inert. Cause: node expansion
  passed every descendant into the direct-operation safety validator; fixed by
  expanding folder gestures to toggleable descendants while retaining refusal
  for a disabled operation named directly.
<a id="bug-0294"></a>

- MODERATE - FIXED (2026-07-30). Permissive schema-version coercion. Inventory
  workflow version strictness.
  Inventory `2.9` and integrity `"1"` payload versions were accepted as current
  schemas. Cause: the shared decoder coerced version values with `int()`; fixed
  by requiring an exact JSON integer and the exact kind-specific version,
  including float, string, and boolean rejection coverage.
<a id="bug-0295"></a>

- MODERATE - FIXED (2026-07-30). Permissive persisted-field coercion. Inventory
  and integrity continuation fields converted strings, floats, booleans, and
  nulls with `str()`/`int()`/`bool()`, while settings accepted boolean/float
  schema version 1 and duplicate keys used last-key-wins semantics. Cause:
  version checks were hardened without applying the same rule to the remaining
  persisted shape; fixed with exact field/type validation and duplicate-key
  rejection at both boundaries.
<a id="bug-0296"></a>

- MODERATE - FIXED (2026-07-30). Premature custody acquisition. Opening a
  fresh execution claimed its run token before the dispatcher entered workflow
  work, and fresh commitment/preflight refusal or exception never released it;
  pausing at the runner-entry checkpoint also failed to snapshot `started_at`,
  so later cancel settlement failed. Cause: custody was attached to adapter
  decode rather than actual/snapshotted start; fixed with lazy claim, terminal
  cleanup, and entry-checkpoint pause snapshotting.

<a id="bug-0297"></a>

- SEVERE - FIXED (2026-07-25). Post-entry exception settlement gap. Exceptions
  during execute-result projection, continuation publication, verify phase
  entry/context creation, or verifier-result aggregation could escape after the
  recorder opened, leaving the logical ledger run unfinished; a resumed
  execute preflight refusal could also be mislabeled as fresh
  `REFUSED+UNRUN`. Cause: only the executor/verifier call itself was guarded and
  runtime discarded whether `started_at` came from a resumed payload; fixed
  with an explicit resumed bit, phase-aware exception results, and one guarded
  finish-once path for every post-entry terminal.
<a id="bug-0298"></a>

- MODERATE - FIXED (2026-07-25). Persistence/domain wrapper confusion. Reading
  a retained phase passed its `HistoryPhaseSnapshot` wrapper to the phase view
  and raised `AttributeError`; even without phases, the view omitted persisted
  cancellation and derived integrity/headline truth. Cause: the runtime
  projected repository wrappers as domain values and exposed an incomplete run
  view; fixed by unwrapping ordered snapshots, reconstructing the typed result,
  and routing retained classification through the same live result classifier.
<a id="bug-0299"></a>

- MODERATE - FIXED (2026-07-25). Cancellation/error precedence inversion. A malformed
  registration callback could be converted into a clean canceled terminal.
  Cause: dispatcher checked the already-requested cancel checkpoint before
  raising the captured adapter failure; fixed by giving the detected failure
  precedence and pinning PAUSING-drain/callback-failure races.

### M0 integration

<a id="bug-0300"></a>

- MODERATE - FIXED (2026-07-21). Rename-origin projection loss. Recase rows rendered
  the source and destination as the same spelling, and move/move-update rows
  likewise omitted the old target path, so review hid the filesystem rename a
  user was approving. Cause: `PlanOperationView` discarded
  `prior_target_rel_path` and the CLI always used the source path as the
  displayed origin; fixed by retaining `prior_target_path` in the workflow read
  model and preferring it as the left side for rename-shaped operations.
<a id="bug-0301"></a>

- MODERATE - FIXED (2026-07-21). Optional-field canonicalization drift. A plan-request
  payload that omitted `propagate_source_casing` decoded as false and then
  re-encoded with the field present, so one accepted payload did not have a
  byte-stable semantic round trip for an input to `policy_fingerprint`. Cause:
  the newly added flag alone used `.get(..., False)` while every neighboring
  semantic option was required; fixed by requiring the field during decode and
  retaining explicit round-trip coverage.
<a id="bug-0302"></a>

- MODERATE - FIXED (2026-07-20). Whole-run blocker coupling. One blocked item or an
  incomplete scan refused the whole sync, while simply omitting blockers could
  expose target-only deletion from incomplete source evidence. Cause: workflow
  selected every operation and preflight gated the whole run; fixed with
  commitment-bound safe-subset selection, dependency quarantine, additive-only
  incomplete-scan fallback, and preflight enforcement.
<a id="bug-0303"></a>

- MODERATE - FIXED (2026-07-20). Excluded-item outcome omission. Blocked plan
  items were absent from results and history because only selected operations
  emitted outcomes. Cause: the outcome model had no blocker state and workflow
  emitted no exclusions; fixed with `BLOCKED`, reasoned `DEFERRED` exclusions,
  itemized history rows, and a version-2 blocked summary count.
<a id="bug-0304"></a>

- SEVERE - FIXED (2026-07-19). Local symbol shadowing. Every real execution
  crashed while presenting fresh-preflight results, before mutation began.
  Cause: local `refusal_views` shadowed the formatter; fixed by using a distinct
  result variable.
<a id="bug-0305"></a>

- SEVERE - FIXED (2026-07-19). Untrusted fingerprint reuse. A decoded plan's
  carried fingerprint was compared with its commitment without recomputing the
  content hash, allowing altered payloads to appear authorized. Cause: two
  transported fields were treated as independently derived; fixed by recomputing
  the fingerprint before commitment validation.
<a id="bug-0306"></a>

- MODERATE - FIXED (2026-07-19). Late boundary validation. Identical
  database paths or overrides inside a managed root were rejected only after
  planning and confirmation. Cause: location validation lived only on the
  execution adapter; fixed by applying it before plan admission.

## SCANNER AND PREFLIGHT

### Scanner-owned ignores

<a id="bug-0548"></a>

- MODERATE - OPEN (2027-01-02). Nested trash misclassification. Sync a
  folder until its target holds `.synctrash`, then sync that target's
  parent. As the source, the parent copies the old trash to the next
  backup, or moves that backup's own file into the copied trash. As the
  target with deletions on, the old trash moves into the parent's trash.
  Inventory of the parent includes it. The plan shows every operation
  and no bytes were lost. Cause: `IgnoreSet` in `core/models.py` skips
  `.synctrash` only at the scanned root. Reproduced with CLI syncs; the
  desktop was not run. Skipping it at any depth needs
  [BUG-0549](#bug-0549)'s protection too, or removing its parent folder
  would fail.

### Drive enumeration

<a id="bug-0543"></a>

- MODERATE - FIXED (2026-12-31). Missing drive timestamp misclassification.
  On the exFAT drive O: the root's creation and last-write times were
  both zero Windows ticks. Sync passed location admission but refused
  a top-level copy with `incomplete_target_scan` before listing the drive.
  Cause: the full scanner requires a directory record for the root and
  rejected its pre-1970 times. The scanner now omits just the directory
  record of an admitted FAT-family volume root when both times are zero
  Windows ticks. Child times and listing failures retain their checks.
  Native exFAT planning passed on both sides. Physical FAT32 is unverified.

<a id="bug-0542"></a>

- MODERATE - FIXED (2026-12-31). Empty drive listing misclassification.
  Storage reported an unavailable drive and Sync advised changing a valid
  pair of folders when the target drive contained no entries. Cause: the
  native readers treated Windows' first-query `ERROR_FILE_NOT_FOUND` as
  a missing directory. Storage now accepts it on a verified drive-root
  handle. Location admission, scanning and the prior-run temp sweep
  recheck the drive root without following redirects before accepting an
  empty search. Later page failures still propagate. Preflight already
  credits zero reclaimable bytes for an unsuccessful listing.

### Scan evidence for plan review

<a id="bug-0358"></a>

- MODERATE - FIXED (2026-12-03). Unlisted target folder evidence gap. Review
  showed a copy, update or new folder inside a target folder the scan could
  not list as ready, while an unseen file there made Execute refuse it on
  every retry. Cause: a regression from judging plan review from scan
  evidence, which removed review's per-item stat, the only catch for such a
  folder; the whole-checkpoint review found it before the checkpoint closed.
  The plan workflow now passes the target scan's unlisted folder keys, and
  review refuses changed items at or under them with `incomplete_target_scan`
  without reading the disk.

<a id="bug-0359"></a>

- MODERATE - FIXED (2026-12-03). Unrepresentable stat record omission. The
  scanner dropped a file or folder whose times it could not represent, such
  as one dated before 1970, leaving no record. On the target, review showed a
  copy or new folder there as ready and Execute refused it on every retry; on
  the source, the entry was skipped with only a warning; and a baseline or
  verify of chosen files failed the whole run. Older than M2, exposed when
  review began to rely on scan evidence. The scanner now records the entry as
  unsupported, so the planner blocks it and its subtree while the rest of the
  plan runs, and Inventory lists it. A target root in that state cannot be
  recorded, so it counts as unlisted and review refuses every changed item.

### M1 Hardening

<a id="bug-0307"></a>

- MODERATE - FIXED (2026-08-10). Intermediate-path authority omission.
  Preflight no-follow checked configured roots but physically resolved subjects
  and trash, and volume-probed/enumerated reclaimable-temp parents, without
  first checking every relative component. An in-root junction could therefore
  redirect read-only evidence, produce a false touched-path observation, or
  credit unsafe temp bytes before the later verdict. Fixed by independently
  re-admitting each plan-bound root and no-follow admitting existing relative
  chains before every later probe; typed authority changes remain pure-verdict
  evidence. Executor final-touch guards still own the residual path-to-use race.
<a id="bug-0308"></a>

- MODERATE - FIXED (2026-08-10). Intermediate-path authority omission. PATHS and
  SUBTREES joined each requested relative path and no-follow statted only its
  final subject, so an intermediate junction could redirect observation and
  reconciliation outside the location while the result remained complete.
  Fixed by admitting every existing ancestor through the shared root-authority
  primitive before the scanner touches the leaf: unsafe or unavailable chains
  record the selected subject as incomplete unsupported evidence, while a
  missing ancestor remains conclusive selected absence. The exact FULL mounted-
  root exception is not inherited by scoped descendants. Component replacement
  after admission remains part of the documented path-to-use race until native
  traversal becomes handle-relative.
<a id="bug-0309"></a>

- MODERATE - FIXED (2026-08-09). Trusted-anchor/reparse conflation. A FULL
  scan rejected a location whose root exactly equaled its folder-mounted volume
  anchor because the walker treated the anchor's mount-point reparse tag as an
  untrusted configured-root junction. Inventory failed safely as
  `root_unavailable` before reconciliation. Fixed by requiring exact agreement
  among the resolved root, reviewed/current anchor, and volume-evidence mount,
  then following metadata only for that authorized root so its record uses the
  mounted-volume identity rather than the host mount entry. Final/intermediate
  configured-root reparses, placeholders, invalid followed state, subtree
  starts, and descendants remain refused.
<a id="bug-0310"></a>

- SEVERE - FIXED (2026-08-09). Lexical/physical root-authority conflation. M6
  changed native
  scanner root normalization to `Path.resolve()`, following a final junction
  before the no-follow check; checking only that leaf still allowed an earlier
  same-volume junction to redirect inventory under the original location.
  Fixed by preserving lexical roots, no-follow checking their configured path
  components, and binding scanner, executor, and per-open verifier work to the
  current reviewed mount and full `VolumeId`. Inventory refuses before
  reconciliation/hash work; scans discard observations if root authority
  changes before return; physical resolution remains separate overlap evidence.
  The final check-to-I/O and swap-away-and-back windows remain until root work
  becomes handle-relative.
<a id="bug-0311"></a>

- SEVERE - FIXED (2026-07-30). Quadratic ancestry normalization.
  Normalizing
  sibling recursive roots compared every root with every retained root and then
  every exact path with every root; 1,000 sibling roots took about 17 seconds
  and 2,000 took about 69 seconds before dispatcher admission. Cause: repeated
  normalization inside quadratic ancestry scans; fixed with canonical-key
  ancestor-set walks whose normalization count scales with declared path depth,
  plus a deterministic complexity regression and a multi-root global
  incompleteness composition test.

### M0 integration

<a id="bug-0312"></a>

- MINOR - FIXED (2026-07-21; superseded 2026-08-27). Unicode encoder mismatch.
  Free-form malformed diagnostic text could fail ledger, history, or workflow
  JSON encoding despite path validation. M0 aligned the encoders with the
  then-tolerant plan encoder. The later Unicode-scalar fix replaces that
  fallback with strict encoding and symmetric payload admission: optional
  scan-warning detail is omitted at construction, typed item detail retains its
  counted omission, and required text refuses. Valid observations remain
  recordable without claiming malformed identity text round-trips.
<a id="bug-0313"></a>

- SEVERE - FIXED (2026-07-20). Pre-validation name normalization. One NTFS, SMB,
  archive, or WSL-originated name outside NamiSync's relative-path contract
  could abort planning; an unpaired surrogate could later crash ID or fingerprint
  encoding. Cause: the walker normalized untrusted names too early, validation
  admitted surrogates, and canonical JSON required UTF-8; fixed with pre-use
  validation, typed escaped evidence, incomplete-scan isolation, surrogate
  rejection, and compatible serializer hardening.
<a id="bug-0314"></a>

- SEVERE - FIXED (2026-07-19). Native identity-acquisition gap. Windows scan evidence
  could omit an NTFS file identity while fresh observation supplied one, falsely
  refusing sync and disabling correspondence moves. Cause: extended-path
  `DirEntry.stat()` could report inode zero; fixed with an exact-path fallback
  on stable-ID volumes and absent-identity-as-absent-evidence matching.

## PLANNER

### Plan records and cleanup ordering

<a id="bug-0549"></a>

- MODERATE - OPEN (2027-01-02). Ignored file cleanup omission. Delete a
  source folder whose target copy holds `desktop.ini`. With deletions
  on, the sync moves the other files to trash, then fails to delete the
  folder with `io-error` and reports Failed. A rerun plans and fails the
  same delete, and nothing ends that until the user removes the folder.
  Nothing is lost. Cause: the scanner drops ignored files without a record, so
  `_cleanup_indexes` sees an empty folder. Files excluded by a filter
  keep a record and protected their folder in the same run. Reproduced
  twice with the CLI; the desktop was not run. `Thumbs.db` follows the
  same rule but was not tried.

<a id="bug-0355"></a>

- MODERATE - FIXED (2026-12-02). Case-collision operation identity aliasing.
  The blocked rows of a source case collision all carried one record's
  spelling and stat, so two rows that shared a destination shared an
  operation id and the whole plan was refused instead of showing the blocked
  rows. Each row now carries its own record's exact spelling as source path
  and its own stat as expected and intended state.

<a id="bug-0356"></a>

- MINOR - FIXED (2026-12-02). Source directory ancestor omission. For a
  source folder whose parent folders were not themselves listed, the planner
  required only that folder, so a plan could create inside a target folder it
  also scheduled for cleanup. Production could not reach it: the scanner
  lists every ancestor. The planner now requires every ancestor of a source
  directory.

<a id="bug-0357"></a>

- MINOR - FIXED (2026-12-02). Sibling cleanup dependency omission. A parent
  folder's cleanup depended on its child folders' cleanups by folded key, so
  of children whose names differ only by case only one counted and the parent
  could be ordered before the other. Recorded as unreachable for execution.
  A cleanup now depends on every cleanup whose exact parent spelling is its
  path, indexed once by exact path.

### M1 Hardening

<a id="bug-0315"></a>

- MODERATE - FIXED (2026-08-10). Planner/executor policy drift. Planner
  compared the complete Windows attribute bitmap while executor intentionally
  managed only readonly, hidden, system, and not-content-indexed. ARCHIVE or
  TEMPORARY drift could therefore schedule a content UPDATE on every rerun,
  including repeated trash backups, without ever converging. Fixed with one
  core-owned managed-attribute mask consumed by planner and executor; raw
  attributes remain evidence, every managed-bit drift still updates, and a
  native ARCHIVE-only execute/rescan converges to `NOOP`.

### M0 hardening

<a id="bug-0316"></a>

- MODERATE - FIXED (2026-07-21). Operation-kind overloading. A
  metadata-equal case-only filename change was represented as `update`, causing
  a full source-content rewrite, capacity charge, and trash backup merely to
  change directory-entry spelling. Cause: the first propagation seam reused the
  only operation that could publish a requested spelling; fixed with an
  explicit zero-byte `recase` operation that carries old/new spellings, uses a
  same-volume non-replacing rename, preserves identity/metadata, records updated
  correspondence, and creates no trash entry.
<a id="bug-0317"></a>

- MODERATE - FIXED (2026-07-21). Advisory/blocker conflation. A
  case-only source/target filename pair blocked even when source metadata had
  changed, suppressing the required update; canonically equivalent NFC/NFD
  spellings were instead misclassified as unrelated copy/removal work with no
  warning. Cause: the initial casing fix made spelling visibility a conflict
  gate, and planning compared only Windows case keys without a conservative
  canonical-equivalence advisory pass; fixed by retaining normal update/no-op
  semantics under typed non-blocking reasons, preserving target spelling by
  default, adding a fingerprinted source-basename recasing option (available
  through the semantic-settings facade, with no dedicated CLI/UI control), and
  pairing only unique same-parent NFC-equivalent files that are not already
  exact matches.
<a id="bug-0318"></a>

- MODERATE - FIXED (2026-07-20). Case-folded identity conflation. A pair
  such as `KEEP.txt` and `keep.txt` was reported as a metadata no-op forever,
  hiding unconverged target casing. Cause: Windows-key grouping discarded target
  spelling before no-op classification; initially made visible with a typed
  `case_mismatch` blocker. The 2026-07-21 follow-up above retains that typed
  visibility without suppressing content work.
<a id="bug-0319"></a>

- MODERATE - FIXED (2026-07-19). Equality predicate gap. A readonly,
  hidden, or system attribute change with unchanged size and mtime planned as
  `noop`, leaving the target stale. Cause: equality checked only size and
  timestamp; fixed by including standard attributes and verifying native
  readonly propagation through the CLI workflow.
