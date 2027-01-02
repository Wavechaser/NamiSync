# Tests

NamiSync uses pytest for behavioral verification and import-linter for package
boundaries. Test modules have one primary architectural owner, derived from
`tests/<department>/` by `tests/_departments.py`. That module owns the accepted
department names and validates placement; there is no per-module catalog.

Keep required gates. For a [reorganization](procedures/SCOPE.md#reorganization-acceptance),
test at the boundary where the consequence becomes observable. Before
adding a scan, mutant or other optional evidence, name the consequential
failure existing checks could miss and how the added check would catch it.

## Placing and finding tests

Collected modules belong in `tests/<department>/`, with focused subdirectories
where an existing family needs them (for example `interfaces/web/`). Use the
department names and responsibilities in [Departments](#departments). Keep
`test_<behavior-or-component>.py` names meaningful within their owner. Choose
the owner of the guarantee being tested, including workflow composition,
rather than inferring ownership from an imported type or an old filename.
Existing mixed contract/composition modules retain their primary owner until
their behavior families are deliberately separated.

Pytest uses importlib module identities so equal filenames
in different department directories can coexist. Root `conftest.py` enforces
this repository policy, including when release commands clear `addopts`;
`--import-mode` does not override it. The explicit helper import
roots are `tests`, `tests/interfaces/web` and `tests/verifier`, preserving the
existing unqualified support imports. Use qualified imports for new support
where its department matters; never import another collected test module.
Import each support module by one spelling only: a second spelling loads a
second copy with its own globals, patches and class identities.
`tests/tools/test_department_policy.py` enforces this.
Name files for the behavior within their directory, without obsolete layer
prefixes. When splitting a family, move its cases and setup together and share
only the unchanged helpers that still have multiple consumers. Reconcile all
old test identities, fixtures, parameters and assertions across a split.

Put a new case with the behavior it exercises. Split a module when a coherent
behavior family can be understood and run independently, preserving its setup
and assertions. Do not create a chronological batch or milestone directory.
Remove a helper only when its last consumer is removed in the same change.

Uncollected Python support stays in underscore-prefixed modules. Keep scenario setup
local when it explains the guarantee. Share a helper when at least two
consumers rely on the same meaning, not merely because their code looks alike,
and delete their duplicate setup in the same change. A shared
helper that builds values uses the real constructors and leaves the values a
scenario depends on visible at its call site. Existing shared
support and `assets/` stay at their current paths, including the custody
helper. Never import a collected test module for its helpers. Update active
commands and source locators when moving tests; historical evidence keeps the
paths of its recorded revision.

Start with a file or node for diagnosis, a department for local verification,
and explicit consumer departments for shared contracts. A department does not
prove blast radius; broad or uncertain changes use the ordinary suite.
[Run levels](#run-levels), [Markers and skips](#markers-and-skips) and
[Diagnostics](#diagnostics) provide the commands and failure guidance.

## Run levels

Detailed witness obligations are collected under [Reference](#reference).

### 1. Focused

Use an exact node or file while editing and diagnosing a failure.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\executor\test_runtime.py::test_executor_rejects_a_nonpositive_maximum_chunk
.\.venv\Scripts\python.exe -m pytest -q tests\executor\test_runtime.py
```

Run focused verification after each local change. It is not handoff evidence
when the change affects a wider component.

Setup form/application scenarios and rail/application bulk controls have
individual pytest parameter IDs. Select one directly when diagnosing it:

```powershell
.\.venv\Scripts\python.exe -m pytest -q "tests/interfaces/web/test_setup_frontend.py::test_setup_app[create-from-null-selection]"
.\.venv\Scripts\python.exe -m pytest -q "tests/interfaces/web/test_bulk_controls_frontend.py::test_bulk_controls[rail]"
```

Setup remains `supplemental_node`; the bulk-control cases are required ordinary
tests. Scenario selection starts fresh state rather than replaying an unrelated
aggregate prefix. Each Setup probe prints its scenario names for `--list`, and
a test checks them against the pytest parameters. Add a new scenario in both
places.

### 2. Department

Run the primary owning department before handing off or committing a local
change. Select its directory to let pytest collect only that department.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\executor
.\.venv\Scripts\python.exe -m pytest -q --dept executor
```

Directory selection and the department filter select the same owning tests;
`--dept` filters after collection and is useful with explicit files or nodes.
`--department` is the equivalent long spelling of `--dept`.
When combined with explicit files or nodes, the department remains a filter;
items owned by other departments are deselected.

### 3. Cross-department neighborhood

Name both producers and consumers when a public contract crosses ownership
boundaries. Repeated department options form a union.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests\executor tests\workflows
.\.venv\Scripts\python.exe -m pytest -q --dept executor --dept workflows
.\.venv\Scripts\python.exe -m pytest -q --dept workflows --dept interfaces
```

Use an explicit neighborhood for shared payloads, views, events, persistence
contracts, or composition behavior. Selection never expands dependencies
automatically.

### Revising tests

Judge the check against product behavior. When a correct change breaks a
test, name its independent guarantee and check it through the least
implementation-dependent observation that can actually detect the failure.
Prefer user actions, bridge calls and published results. Adjust expected
values for a changed contract and remove incidental assumptions about
spelling or structure. Keep internal observations for otherwise invisible
bounds, fault injection or race ordering. Verify that a fault reached its
intended boundary and left the other protections intact. Retire a duplicate
only when the surviving check catches the same consequential failure.

### 4. Ordinary repository

Create the project `.venv` with the exact Windows x64 release interpreter in
[TOOLS](TOOLS.md#portable-build-preparation) for both ordinary and release
checks. The configured default runs every ordinary test and excludes tests marked
`headed`.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Run it for phase integration, global fixtures or pytest configuration, the
department routing, broad shared contracts, uncertain blast radius, and before
considering a non-headed phase complete.

Plain pytest runs serially. Use serial evidence for CI, segment close
and any explicitly serial gate. For [routine verification](procedures/CLOSEOUT.md#routine-verification)
prefer the following 12-worker run (dev extra). Avoid overlapping suite
runs. Keep the few
multi-second cases that need an actual row boundary, an installed build or
genuine pool occupancy; a smaller population misses the failure they check.

```powershell
.\.venv\Scripts\python.exe -m tools.repo.ordinary --fast-root D:\namisync-suite-temp
```

Choose an existing fast local fixture directory. Omit `--fast-root`
to use the ordinary temporary location. The runner also falls back there
if it cannot create a private directory. Each child inherits only its
pass's temporary location. The runner ignores `PYTEST_ADDOPTS` and
`PYTEST_DEBUG_TEMPROOT` so local settings cannot narrow the suite or
redirect its fixtures. It runs pytest with `-n 12 --dist worksteal`
and shows each skip by ID and reason.

The `short:` skip from `PlaceAliases` identifies missing 8.3 names. After
the workers exit, only those IDs run again, serially on ordinary storage
(which must support short names). Check the combined result and remaining
skips. A failed pytest process fails the command. Missing, duplicate,
unexpected or still-skipped retry results invalidate coverage. The runner
then runs the whole suite on ordinary storage and exits nonzero so the
discrepancy stays visible. Inspect both passes before using any evidence.

The collision review checked worker-local temporary roots, app data,
staged wheel builds and Node directories. Shared constraints remain:

- Runtime custody takes a machine-wide `Global\NamiSync.Resource.*` mutex per
  volume. Real syncs in different workers on one temporary volume therefore
  queue behind each other.
- `tests/dispatcher/test_custody.py` uses fixed mutex names. They can collide
  only between two suite runs at the same time, never within one run.
- A test gives a session up to 60 seconds to settle (`_drain_fixtures.py`), as
  it queues for volume custody behind every other suite on the machine; waits
  of 25 seconds were measured (2026-12-25). The copied Verify pause test uses
  one such deadline for volume admission, delivery of the injected Gap to the
  observer, release of the worker and reaching Paused. These containment
  deadlines leave product timing and all outcome assertions unchanged.
  Recovery tests scope their first-item pause hook to the start or resume
  and its wait. The hook must be gone even when no matching item arrives,
  so a later test on the worker cannot pause the wrong service.
- Workers send reports as strict UTF-8. `tests/conftest.py` therefore escapes
  lone surrogates in captured output on workers, but a failure message that
  contains one can still end a worker.

Diagnose parallel failures against product behavior. Check contention,
scheduling and test synchronization before classifying a product defect.
Reproduce serially and keep settlement and outcome assertions.

Required ordinary JavaScript tests are unmarked and non-skippable. They execute
the packaged snapshot consumers, original-command result observation,
interactive bridge wrappers and production observation recovery. Node.js must be available through
`NAMISYNC_TEST_NODE` or `PATH`; the explicit environment setting takes
precedence. A missing or unusable executable fails these gates rather than
silently reducing the ordinary suite to source-text inspection.

Exercise the complete Verify headline and warning combinations directly
against `endedRunStatement` in `review_status_probe.mjs`. Keep independent
examples of each surface's output, including the rail tooltip and the
Inventory card and Details.

For browser task observations and commands, use the shared
[`task_probe.mjs`](../tests/assets/task_probe.mjs) driver. Supply host
lists and snapshot callbacks through the bridge double, act through the
rail and panel callbacks, and check calls and rendered results. A held
background start can trigger a list without adding a refresh API. Keep
synthetic task records local to isolated component fixtures. Review
read, window and startup probes still have their own focused triggers.
Check getter-only pending, recovery and outcome action on real Plan and
Inventory publications. Exercise admission with a cleared or replaced
notice. Use token fault cases and actual command counts for supersession.
For presets, exercise the card's status, late effects and failure handling
through the editor and command probes. Keep wire and capacity bounds.
Use paired Plan and Inventory races in `test_review_flow_matrix.py`
for shared read behavior and intended differences. Assert the calls and
published results directly. Retire reads on leave.
Check that return reopens only the visible page, including fresh execution
evidence after Verify. Challenge cache reuse, newer demand, reply order and
late success and failure after refused Close. Keep the explicit recovery
and no-replay cases, including the lost mutation that invalidates an
Inventory load. The initial table timing controls exercise the recorder
before admission on both surfaces.

```powershell
$env:NAMISYNC_TEST_NODE = 'C:\path\to\node.exe'
.\.venv\Scripts\python.exe -m pytest -q
```

### 5. Complete and headed release

Headed acceptance requires an interactive supported Windows desktop and the
real WebView2 host. Run the interface-owned headed gate when desktop behavior,
packaging, or headed harnesses change.
For checks that send native keyboard/mouse input, announce the brief input
interval and leave the owned test window in front until it ends. Verify the
foreground/focused window and mouse hit target belong to the test process tree
before sending input. A user focus change makes that attempt incomplete; it is
not evidence that a gesture is disabled. Keep the failed receipt, restore any
temporary window/cursor state and rerun after the interference ends. This does
not require attendance for ordinary tests or probes that do not send input.

#### Running installed journeys

For unattended page journeys, run the following from the Windows workspace:

```powershell
.\.venv\Scripts\python.exe -m tools.desktop.headed_background
```

The launcher creates a uniquely named private Win32 desktop in the current
interactive session. It starts pytest suspended, admits it to a kill-on-close
Job before resuming, and returns its exit code. The user's input desktop stays
selected. The `background_headed` marker selects both task-shell and execution
review sizes, reopened Setup with Back, Plan again and Full scan,
Inventory, the rail's Pause all and Resume all, Open anyway after a
process dies loading a saved execution, Resume verification on a reopened
Sync task, closing the window during a restore, staying open then confirming
exit with a scan and a held execution, Setup, the three-launch Presets journey, the keyboard
tree, Browse Setup, comparison, Storage and the component gallery.
The Browse restart journey reopens a recorded comparison and a Storage
task after a file is added. It scans on demand, changes tabs and sends
the fresh comparison to an editable Sync draft.
The installed Storage journey checks both window sizes, forced colors,
keyboard travel, double-click, sorting, handoff to Compare and
snapshot replacement and logical size tooltips on isolated folders. A
skipped junction keeps its marker and notice while the card says Storage ready.
The task shell also opens the target in Storage after a space refusal.
The Storage journey follows a four-level icicle
branch, checks label fitting, linked highlights across row windows,
narrow collapse, the root trash shortcut and compact sibling navigation.
A simulated drive split checks both space controls and label fit in
the installed page. Scanner and workflow fixtures
cover whole-volume accounting without enumerating a user's drive.
Invoking pytest with the marker alone still creates windows on the caller's
desktop. This route was exercised in a signed-in interactive session. The
ordinary non-headed default is unchanged.

The exit journey answers only an owned native dialog in the isolated
host and checks History and the held session after reopening. Ordinary
tests send session messages only to a private test window. They exercise
the Windows hook and the grace period without signing the user out.

For restart coverage, run `test_recovery.py`, `test_integrity_recovery.py`
and `test_mixed_recovery.py` in `tests/interfaces/web/`. The process cases
distinguish death during Execute or linked Verify from death at the exit
decision after a saved pause. Compare the restored rail with files, ledger
and History before and after an explicit action. For Browse, interrupt
between the two inventory writes or exit with a pending checksum review.
Check that the old Storage row and approval are unusable, then compare
again and confirm one fresh adoption. The installed journeys above cover
the corresponding desktop gestures.

The [path action witness](../tests/interfaces/web/test_native_shell.py)
opens and dismisses a real fixture Properties window on a private desktop.
The automated clipboard check uses a Unicode data object. Desktops within
a window station share the clipboard, so an actual write needs a separate
station or the user's agreement. Explorer handoffs use test doubles.

Reserve the input desktop for `-m native_desktop` (real activation, native
dialogs, taskbar and banner checks, and the shared picker scenario).
The [feedback tests](../tests/interfaces/web/test_feedback_headed.py)
minimize their own installed window. The banner case uses a unique test
identity, enables notifications in Settings, announces a synthetic Sync
transition, groups two synthetic finishes, turns notifications off and
checks removal of that key. Watch for paths on the transition and a
path-free two-run mismatch banner. API returns alone cannot prove display.
The complete headed command also runs
material, startup, transport and host checks outside those targeted selections:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --dept interfaces -o "addopts=" -m headed
```

Release evidence clears the configured ordinary-only default and runs every
collected test without a department filter.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -o "addopts="
.\.venv\Scripts\lint-imports.exe
```

The SH-G-8 v1 record is closed in
[EV-0054](../evidence/EV-0054/README.md); the ordinary suite keeps only its
current-source drift guard. Run the live custody child with the selected
release Python and a temporary directory outside the source tree.

## Markers and skips

- `headed` requires the real interactive desktop host. It is excluded by the
  configured `-m "not headed"` ordinary default. A filename containing
  `headed` does not determine marker behavior; some headed-harness modules also
  contain ordinary contract tests.
- `supplemental_node` identifies optional deterministic
  JavaScript probes. They may skip when Node.js is unavailable and do not
  replace native or headed acceptance evidence. They use the same
  `NAMISYNC_TEST_NODE`-then-`PATH` resolution as the required ordinary tests,
  which are deliberately unmarked and cannot skip.
- Other skips must name a concrete unavailable platform capability. Review
  skip reasons in verification output; a skipped required gate cannot sign off
  that gate.

## Diagnostics

Rerun prior failures first:

```powershell
.\.venv\Scripts\python.exe -m pytest -q --lf
.\.venv\Scripts\python.exe -m pytest -q --ff
```

Inspect collection or collect timing evidence without turning it into an
acceptance threshold:

```powershell
.\.venv\Scripts\python.exe -m pytest --collect-only -q
.\.venv\Scripts\python.exe -m pytest -q --durations=25 --durations-min=0.05
```

Show skip reasons for a selected run:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -rs --dept tools
```

## Reference

The sections below retain the detailed contracts behind the commands above:
[packaging](#packaging-witnesses), [browser probes](#browser-witnesses),
[headed journeys](#headed-witnesses), and
[historical incidents](#historical-headed-evidence).

### Packaging witnesses

Packaging tests cover clean-commit admission (including untracked inputs),
canonical source bytes across checkout newline policies, exact build dependency
versions and stable archive order/timestamps. Actual isolated builds and hosted
CI provide composition evidence; these unit cases do not certify a portable
release or the serviced Windows runner image.
Wheel identity and license declarations are checked in METADATA headers;
the README description may contain the product's display nickname.
Packaging checks also preserve exact notice bytes through source archives,
export existing About attribution, and reject unexpected native origins or
collected bytes that differ from their inputs. An actual ZIP census and isolated
native launch verify the integrated distribution; R4 owns candidate acceptance.

The session-scoped wheel fixture enumerates Git tracked and nonignored `namisync`
paths plus `pyproject.toml`, `README.md`, and `LICENSE`, copies their physical
bytes into a clean staging tree, and builds from that tree. It rejects source
or staging drift around the build, duplicate ZIP members, and any missing,
extra, or changed package file in the wheel or installed environment before
yielding an installed fixture. Canonical identity records beside the temporary
wheel and installations bind later evidence to the source manifest and artifact
hash without making generated build or cache files package inputs.
Verify populations at build/install boundaries and revalidate recorded artifacts
on reuse; identity-record serialization does not require a second population scan.
The web asset list independently pins the expected icons, registry and notices.
Check repository tool exclusions against the whole archive, since the package
identity check covers only `namisync/`.

### Browser witnesses

Frontend probes load original sibling JavaScript assets through the shared
native ESM fixture loader in `tests/assets/asset_modules.mjs`. Collaborator
stubs are explicit module overrides; do not rewrite production import spelling.
`run_node_probe` owns the temporary graphs and removes them after child exit,
including failure and timeout. Shared fake DOM behavior belongs in
`fake_dom.mjs` only when focus, event and timer semantics agree; specialized
models remain local. Keep scenario setup and expected values visible, and
reconcile assertions when extracting another independently runnable family.
Use `copy_probe_modules` before amending a probe in an isolated directory.
For a task page, install the slots with `installTaskShell` from
`task_shell_dom.mjs`, use a fresh `pageSnapshots()` per app and supply
bridge replies as in the bulk app scenario. Use `task_probe.mjs` for
the observed rail and microtask turns. Keep capability overrides explicit.
Probes that run `app.js` check every rail render with `cause_holders.mjs`: each
message holder in the task records, per-render views, bulk control and create
attempt, and every key of a task's `causes` part, is null or a frozen cause from
`causes.js`; a violation ends the probe with its report. The walk skips values
under a fixed list of host-data keys, including the task record's `snapshot`
part, which holds only host facts and page bookkeeping; a new key that holds a
page message must not reuse one of those names.

Run the digest, status and rail identity checks once in the full task-shell
probe. Keep each startup scenario in its own process so the first task list,
pending creations and early manual Close start from a fresh page.

Require usable text for each cause in `causes_probe.mjs`. Pin parameters,
context variants, confirmation, outcomes and recovery guidance there or
with exact expectations where the page presents them. Transient status
needs only usable text. Check the wire vocabulary against Python.
The shipped asset scan allows text comparison
only at the two bridge error-envelope checks.

Mutation transport cases use controlled delay, admission/completion loss and
cleanup failure. Verify one original submission/effect, bounded read-only result
observation, truthful healthy-pending/lost-direct-delivery feedback, unavailable
communication versus unreadable matching response, automatic late-result adoption
where delivery remains live, and true worker settlement. Page recovery cases use
the same stable handle across notifications and checks; workflow owner and stale
response guards remain independently asserted. Page doubles supply explicit
handle fields and Check spies, not copies of bridge state rules or recovery prose.
Assert handle ownership, routing of sentinel messages and control wiring there;
the production bridge probe owns recovery policy, diagnostic wording and cleanup.
Current-state cases cover authoritative
refresh, deliberate folder replacement and stale-response rejection without
retaining an original outcome. Check never resubmits a mutation. A removed replay expectation is not a regression by
itself; retained identity, state, effect and ownership guarantees decide it.
Keep read/drain/startup/lifecycle/resource deadline cases separate.
Test ownership follows the guarantee: runtime probes own browser behavior,
native boundary tests own wire shapes, and the installed delivery-loss witness
owns the real post-effect failure/recovery path. Source helper names, copied
predicates, timer-allocation counts and duplicate envelope checks are not
additional product guarantees. Keep accessible markup and security-boundary
checks. Compare native commands and browser response policies against the
independent command catalog. Exercise ID and revision requirements before
handlers run, and read retries and mutation observation through the browser
wrappers. Optional Plan-again tracing records the
product's eligibility decision without reproducing it.

Frontend static Node probes use `run_node_probe`. Node and private-desktop
pytest share a suspended launcher. Only the three standard streams pass to
the child. Assign the Job before resuming. For Node keep the caller's
timeout, cap the tree at 512 MiB and read at most 1 MiB per diagnostic
stream plus one overflow byte. Close the Job before cleaning up the assets.
Native headed launches retain their own defaults. Fake-DOM
identity assertions use a shared exact-reference helper with scalar diagnostics;
custom inspection also keeps ordinary object inspection concise. Keep graph fields
enumerable so structural comparisons retain their meaning. Node's assertion
formatter can bypass custom inspection, so it is not a substitute for the helper.
Use these automatic safeguards, not routine memory polling or a watching agent.
Inspect resource evidence when diagnosing a failure or running a named resource
gate. This probe limit is neither whole-suite nor product memory acceptance.

The browser probe validates an entire snapshot before presentation.
Exercise stale sessions and revisions, malformed results, repeated loss,
failed delivery, presentation retry, exact revision release and Close.
Host tests cover concurrent waiters and shutdown, a stalled page,
observer repair, repeated reads and first attachment via list.

Python task-snapshot tests own phase/attempt transitions, aggregate and item
high water, exact large-byte arithmetic, monotonic rate/ETA, Gap uncertainty
and terminal precedence. A real executor deferred-directory fixture crosses
the lossy event subscriber and service event projection into the native snapshot,
then the packaged page consumer. Independent expected facts establish that
directory-to-child activity handoff is not settlement. Page probes test supplied
snapshot adoption, formatting, follow, window/detail invalidation and local
interaction fences; they do not recreate the semantic reducer as a fake.
A lost reply must leave the terminal result readable. Release requires
successful presentation and the matching terminal revision.
Page transition cases carry a completed Plan snapshot into execution admission,
then adopt the execution's lower independent revision and failed terminal result.
They also retain current control feedback after observation recovery. Native
aggregate sampling cases cover ordinary file handoff as well as same-item retry.
Delayed-read cases exercise rate timestamps through the real adapter
sink; presentation-conflict cases retain later terminal delivery and strict
record validation. Page cases distinguish matching snapshot terminal facts from
retained-window fallback and qualify window-only counts by execution identity.

Current boundary guards divide responsibilities instead of running one event
graph through duplicate semantic validators. Persistence-decoder tests reject
wrong-version, noncanonical `Scalar64`, Boolean-as-integer, exact-shape, and
cross-field corruption before returning a stored value. Producer tests pin the
exact reliable-envelope maximum and first excess before `EventHub` mutation;
the host reduces the maximum event without forwarding it to the browser.
The browser accepts only v8 presentation snapshots. History pages cannot carry
a prior event version. The consolidation closeout search found no downstream
event-body certifier; retained core guards pin prior, future, and coercive
version rejection through the public validator/decoder and require the exact
persisted shape. Private helper names are not test authority.

For SH-G-11, check authored token references and non-color cues by
control and state in `test_design_tokens.py`. Grouping equivalent selectors
and moving independent declarations must leave these checks unchanged.
Check stylesheet order on the wheel's parsed page. Keep mask counts, local
URLs and per-glyph assignments together in `test_icons.py`.
Use the installed component gallery for computed styles and geometry.
The calendar specimens exercise local today, flyout bounds, Gregorian leap
February, weekday placement, partial-row and long scrolls at all three
levels, first-day month markers, repeated and reduced-motion jumps,
zoom after a year crossing, inclusive date bounds, circular day
geometry, range joins during preview and selection,
commit order, cancellation and focus. The page dispatches the dialog cancel
event directly, sets native scroll offsets and sends a bubbling arrow
key to the focused day. This does not measure wheel hardware or inertia.
History's Node probe checks local-day conversion, open bounds, paging and
stale replies. The installed History journey exercises the picker and
the real run list at minimum window size.

### Headed witnesses

The shell tree's native Tab witness mounts its production-rendered fixture in
the exclusive work body and enters from the rail's Settings control. The
separate Theme witness tabs through Settings until the exact Theme control
has focus, with traversal bounded by the number of form controls. Create
focus is checked independently.
The live host cancellation witness keeps its whole-scenario containment while
allowing correlated native completion to arrive after cancellation is observed.
Its waits are test containment, not a product latency criterion; cancellation,
completion identity, event ordering and post-cancellation transport assertions
remain required.

Presets, rail bulk, History, Data, Browse, Inventory and execution review use
`_page_journey.py` for installed launch, page attachment, first settlement and shutdown.
History, Data and Browse also share its step driver (`run_page_steps`). Each child holds
only its ordered steps, and the driver runs them, their trusted gestures and
window sizes, and records each step's report.
Browse pairs one live local volume with a simulated stalled network read
through installed host exit. It checks keyboard selection, refresh, sorting
and Clear at the default and minimum sizes with forced colors at minimum.
Keep inputs and verdicts in the journey. Check runtime paths against the
installed fixture and final evidence against process exit. A failed driver
must stop new gestures, including from queued completions.

The execution review, task shell and Inventory journeys direct their mouse and
key events to the owned WebView2 page through its native CDP interface. CDP
focus emulation lets the page process keyboard gestures. Each journey checks
the DOM hit target, the trusted event and the resulting application behavior.
The Inventory journey settles a preparatory row gesture's committed highlight
publication before arming the next stage. Trusted-input witnesses attach to a
stable ancestor and match node/action identity, since accepted window publication
may replace row elements. Post-gesture settlement uses the actual trusted event
target, not an earlier checked element. The existing failure hook records the
pending page-wait label, checked-element connectivity and popup open/close counts;
parent timeout must not erase which page wait was pending.
Before closing the final task, the execution review follows History links
between Verification, Inventory scan and Sync in both directions.
The execution journey preserves a reported child failure or the parent's
first failed check through window close and process cleanup. A cleanup
failure still fails an otherwise successful journey.
During both transport picker waits, check for a published failure before
driving the dialog. Only failure ends the wait early. The parent checks
the original evidence and cleans up the child job.
The native folder-picker journey opens an installed row menu before the
dialog, observes a trusted window blur and checks that the menu was dismissed.
It runs on the input desktop alongside real Windows activation/refusal and
startup-error dialogs. Tests sharing the picker scenario have the same
`native_desktop` marker.
The optional Plan-again trace suppresses repeated identical eligibility/projection
observations within each phase while retaining transitions and every event. Its
48-entry bound and strict overflow rejection remain unchanged. The shell's
Plan-again preselection diagnostic describes that earlier snapshot only.
The transport folder-picker helper verifies the Unicode edit value and posts
one confirmation. Its `dialog_closed` receipt describes only that observation;
the fixture must separately verify the returned source/target paths. A delayed
or still-open dialog is not a reason to post another confirmation.
Readiness changes require focused coverage of the order-independent gate,
queued document-currentness check, exact bootstrap command policy, browser
initial retry and replacement retirement, and both degradable and unsafe native-surface
outcomes. Every headed page that performs startup must complete the neutral
challenge/echo protocol; an appearance envelope is not a substitute witness.
Reload containment must distinguish actual new content from canceled navigation
and fragment history. Hold an admitted command across a forced document load,
verify one effect and actual worker settlement, reject replacement-page commands,
observe actionable restart guidance, and close through the normal host path.
Same-document task/setup journeys retain navigation, independent selection,
mutation races and Retry updates; page reconstruction is no longer their gate.
Positive custom pages use `bootstrapTestBridge()` from
`tests/assets/bootstrap_test_bridge.js`; positive host seams use
`drive_startup_handshake()` from
`tests/interfaces/web/_startup_test_support.py` and its test document channel.
Keep negative or renderer-only fault seams explicit so a helper cannot
manufacture their readiness evidence. Headed command additions use that
module's shared immutable, collision-refusing `headed_command_extension()`
rather than rebuilding production rows.

Headed subprocesses publish lifecycle evidence through the tests-only immutable
milestone protocol owned by `tests/interfaces/web/_headed_evidence.py` and its
`EvidencePublisher`/`EvidenceReader`. A child may publish one `ready.json` or
`failure.json`, then one `final.json`; each is canonical JSON written completely
to a private same-directory temporary and published without replacement.
Parents poll names,
read each published milestone once, cache it, and reject contradictions, late
milestone names after an observed final, noncanonical records, or orphan
protocol temporaries. Final-only evidence requires an explicit reader opt-in
and is reserved for completion or expected-refusal witnesses that have no
interactive ready phase. The
1 MiB record ceiling is a tests-only anti-runaway ingress bound, not a product
request or acceptance limit. Benchmark reports remain separate atomic
per-invocation measurement artifacts; retained baseline sidecars are distinct
input evidence. Neither is a live child-to-parent snapshot or part of the
milestone state machine. The tree-window fixture likewise remains a one-shot
parent-created input.

At catalog size and again at the native minimum, the gallery checks that its
title and status leave room for the window buttons. Theme and preview controls
must fit below the caption strip and above the rail and work area without
overlap. This includes the [Windows previews](TOOLS.md#editable-gui-launcher) after the dialog
buttons. Gallery measurement never sends a notification or flashes the
taskbar. Exercise the buttons manually on the input desktop. The
minimum-size execution shell is measured separately.
Control states and the icon inventory span the gallery and wrap into
columns. The inventory participates in section overlap detection. Legacy
lifecycle and action cues are measured offscreen and removed after the icon checks.
The selector and calendars follow the control matrix. Keep the matrix
attached while measuring the minimum window so WebView2 retains forced
states. Compare the final button styles with the initial measurements.

For the gallery's execution layout matrix, the page observes, the child checks
bounded transport and drives native input/capture, and the parent owns the
independent layout verdict. Harmless layout recipes are not acceptance criteria.
Visual checks prefer the installed gallery's computed styles and observed
interaction over duplicate CSS declarations, source occurrence counts or a
second catalog parsed from the gallery script. Retain static checks for safe
sinks, imports/packaging, explicit token provenance and contracts without an
equivalent behavioral detector. A lexical color-ownership scan may accept a
numeric dimension fallback without treating its comma as a color-list separator;
literal color fallbacks still fail. Validate retirements against the surviving
detector and a concrete harmless or adverse control where practical, rather than
replacing every removed source assertion with a new test.
The short execution journey uses coherent settled receipts and stable visible
identity across capture, rather than a fixed detail-read count or permanent
revision. Its real-copy endpoint remains distinct from the legacy journey's
navigation, modal, control and recovery coverage.

Shared CDP captures retain the raw browser-surface PNG and neighboring capture
provenance. The observed page theme/material and sampled alpha describe that
surface; they do not certify the native DWM/Mica composition. Transparent white
pixels are not opaque white cards. Use existing opaque/forced-color scenarios
for their named appearance outcomes, and a native composited observation before
attributing a Mica contrast defect to product tokens. Preserve earlier raw
captures; correct their interpretation rather than rewriting historical evidence.

`tools/desktop/gui.ps1 gallery` reuses the child and milestone format for an editable
manual preview, but its GUID-named output is diagnostic only. It is not produced
from the clean installed wheel, is not parent-validated as an acceptance run,
and cannot satisfy a headed gate. A normal preview removes only its
ownership-marked, exact ready/final diagnostic set after revalidation; abnormal,
changed, or unknown output is retained for operator inspection.

The reviewed app ICO is checked for valid Windows decoding and its declared
frame sizes in host tests. Do not render the SVG during tests or compare the
ICO with newly generated bytes. Renderer-dependent antialiasing is artwork
review, not regression authority. Portable builds additionally check x64 PE
GUI/console subsystem classification and run the frozen console entry point;
native packaged startup/close evidence remains distinct from wheel tests.
The Setup journey samples Plan-again visibility before its click. Successful
launch can select a new task and hide the original button; inspecting that
retired surface afterward is not evidence that the action was unavailable.
The existing readiness, new-task identity and frozen-option assertions remain.

For data isolation and transport, compare entry paths, modes and
modification times, plus file lengths and hashes. Omit directory size
because Windows can report different values across unchanged reads.

The material gate reports startup failures after host teardown. For those
and child exit failures, collect final evidence without posting Close to
a retired handle. A live material probe still requires window cleanup.

The window-frame gate, `test_frame_headed.py` with `_frame_gate_child.py`, runs
the installed host and sends no native input. Read-only Win32 queries
(`WM_NCHITTEST` by SendMessage, `WindowFromPoint`, region and rectangle reads)
and state changes by `SetWindowPos`, `WM_SYSCOMMAND` and `Form.WindowState`
witness: non-client regions enabled before the first navigation, with
pywebview's ready handler run once; unchanged form and WebView2 handles; the
15-point caption-button matrix (four inside corners and the center of each)
reaching the form, restored and maximized; the restored top band's three
codes; header drag points answering `HTCAPTION` and the body `HTCLIENT` from
`Chrome_WidgetWin_0`; holes and hit answers after a programmatic resize; a
maximized WebView2 rectangle equal to the monitor work area; caption buttons
inside the page's right reserve with no interactive element in the band or
under them; and an identical restored outer size across three maximize/restore
cycles by each driver and one minimize/restore. It also records the startup
order (stock caption at `Form.Shown`, extended after the Mica landing). The
child then makes appearance land opaque by reporting a Windows build below
Mica's minimum through its own read and preference-change path. Restored and
maximized, it witnesses the stock caption: Windows' own caption and button
codes, no WebView2 region, the client below the caption. It switches back to
Mica, and each direction of a switch made while maximized restores the same
outer size. Every sample checks that DWM drew all three buttons: a screen
capture of each button's center must hold glyph pixels, not a uniform fill.
M2-B1's A7 captures of an extended frame on the opaque path score zero by the
same measure ([EV-0056](../evidence/EV-0056/README.md)). Sampling requires a foreground, topmost window; the
parent keeps the child's receipt beside its evidence.

The gate cannot press, hover or drag. Before accepting a frame change, check by
hand in the development app: Snap Layouts flyout and snapping; drag-resize on
all four edges and corners; double-click maximize; Alt+Space from page focus;
hover on all three buttons restored, snapped and maximized; moving between
monitors of different scale; high contrast on and toggled live, with the
header still dragging and double-click maximizing under the stock caption; and
Mica and button glyph color across Windows dark and light and the app Theme
setting.

#### Execution review completion trace

The ordinary composed command test binds the observed task label and plan
IDs, checks the source and empty target, then verifies the real copy. The
installed journey observes the label on the page at both window sizes.

When the installed execution review fails its final host receipt check,
retain `completion-receipt-trace.json` alongside `completion-checks.json`,
`execution-review-driver.json` and the failure/final milestones from the
same scenario's `evidence/` directory. The summary identifies the branch
(`exact` exercises Verify copied files, `blocked` exercises Verify selected
after Refresh). The trace identifies individual host conditions at the final
decision. Both window sizes use the same trace.

The latest current Inventory slice must attach one verified result per returned
eligible row and no others, with the ordinary Verify request and session IDs.
A complete verification session can serve a partial page. Separately, the
ordinary release receipt captures the retained terminal result before Close
retires it. The result must name the exact task, request and session and contain
one verified outcome for each fixture path, including paths outside the page.
The trace distinguishes slice coverage and retained fixture coverage failures.
For an ordering or release mismatch, inspect the corresponding command and
release receipts. Preserve the first failure before retrying.

### Historical headed evidence

A green headed result proves only its declared NamiSync/page contract; it is not
evidence that the surrounding Windows compositor remained healthy. External
focus changes and DWM failures are environmental limitations, not NamiSync bug
classifications merely because they affect a test. The 2026-09-27 disposition
retires the unrealized DWM sentinel proposal; no automatic environment monitor
or new focus-recovery mechanism is required. Existing ownership checks before
sending native input remain necessary to avoid interacting with another window.

AB-7's default-shell Plan Again succeeded: Task 53 was created/selected/rendered;
the later keyboard focus re-entry-ring wait observed `document_has_focus: false`.
The actor is unknown; do not diagnose failed Plan Again from the last checkpoint
label. Original mapping scripts (including CDP lines 9/490) and receipts:
[EV-0021](../evidence/EV-0021/README.md) and [EV-0003](../evidence/EV-0003/README.md).

The notice-filter helper still waits for expected notice text, no pending review
action and enabled Plan Again before one click. This prerequisite does not fix
historical focus loss or justify product button/icon changes. The August 17
18:29:25 compositor overlap (Application Error 63156, Dwminit 63157, WER
`854b76c5-b80c-4127-acc8-404d18814e0d`) established no NamiSync causality,
environment-detection requirement or compositor-health claim.

AB-8's larger-shell stack/wrap failure remains deferred/unconfirmed. Its witness
writes live status/hidden, narrows summary to 650px and waits one frame; a live
`plan_review.js` render could replace/hide the status and invalidate geometry
without a CSS regression. This is a candidate, not a captured interleaving.
On recurrence inspect before/after node connection, text, visibility, rectangles
and live render; preserve the check/CSS until reproduction and authorization.
Evidence: [EV-0004](../evidence/EV-0004/README.md) (resumed verification and
installed receipt counts; per-test receipts were not retained) and
`native_trace.py` in [EV-0021](../evidence/EV-0021/README.md). AB-7's later larger-shell failure
is not a proven second reproduction: its intermediate script was not preserved,
preventing exact line attribution.

## Accepted-target verification

Accepted but unrealized contracts are neither current behavior nor
acceptance evidence. `M2_PLAN.md` owns delivery; `BRIDGE.md`, `PRESENTATION.md`, and `INTERFACES.md` own subject criteria. Do not reproduce delivery, command,
module, or case catalogs here.

While implementing an accepted target, run focused tests, every affected
producer and consumer department, and the ordinary suite when a public contract
crosses departments. Primary ownership follows test paths, validated by
`tests/_departments.py`. Surface work also runs the real installed WebView2
witnesses with default addopts cleared. Quantitative evidence authority follows
`DEFENSE.md`; `PERFORMANCE.md` owns measurement methods, fixture/profile,
aggregation and recorded results. A benchmark is not acceptance merely because
it ran. Selected measurement drivers live under `tools/performance/` and run
through `python -m tools performance`; methods and commands belong in
[PERFORMANCE](PERFORMANCE.md). Ordinary pytest does not collect demoted Plan/UI
latency or empirical representation-memory benchmarks, require their historical
certificates, or replay retired validators. It retains independent fixture,
action, failure and scale-behavior checks. The transport-custody drift guard, SH-G-15,
history write/readback and release limits, lifecycle/resource containment and
executor settlement are not demoted by moving measurement tools.

For reduction work, a failing test may describe a deliberately retired mechanism;
classify its observable guarantee before changing or deleting it. Passing tests
alone do not establish that no guarantee was lost. Review the affected producer,
consumer and failure seams as well as the retained tests.

Keep deterministic state/population/race coverage in owning module probes or
composition tests when native input is not part of the guarantee. Installed
journeys retain the input-to-handler-to-effect seam, focus/scroll/accessibility,
packaging and native-only checks. Relocate assertions only with an explicit
equivalent witness; shortening a journey cannot silently retire coverage.
Plan's sort probe composes real server view receipts with header callbacks and
rendered rows, using independent expected Filename/Size/canonical orders. The
installed shell retains the Size ascending/descending/reset cycle and chevron
observation; the two Filename click/wait stages belong to that composed probe.
Gallery panels may share fixture producers with probes, while their visual and
behavioral assertions remain independent. Shared fixture code belongs in
underscore-prefixed support modules, never imported collected tests.
Inventory probes and gallery use `_review_fixtures.py` to emit real projection
summaries, rows and details. Gallery-only appearance overlays and paging remain
local. The common gallery child assembles that data for installed tests and manual
preview without adding the checkout root to product imports.
Keep one independently specified expected command catalog for exposure/policy
checks; consumers reuse it or derive operational lists from production specs.
Derivation must not make unintended command exposure self-accepting.
The literal oracle lives in `tests/interfaces/web/_command_catalog.py`; its
ordered names, readiness phases, work classes and response policies feed the
native, browser, installed-host and benchmark checks. Browser/native agreement
alone is insufficient. Keep controls for extra, missing and reordered
commands and for wrong phases, routing and response policies. Retain
explicit test-command extensions,
immutable production specs and test-support exclusion from the wheel.
Optional measurement runs are not automatic gates. Known direct consumer breaks
still need migration or an explicit disposition. Evidence retention follows
[CLOSEOUT](procedures/CLOSEOUT.md#evidence-retention).

## Departments

| Department | Primary ownership |
|---|---|
| `core` | Shared contracts, protocols, path safety, evidence, and session state |
| `scanner` | Filesystem discovery and scan completeness |
| `planner` | Plan derivation and operation ordering |
| `preflight` | Pre-execution admission and refreshed safety checks |
| `executor` | Native mutation, pipeline, runtime, and settlement |
| `verifier` | Integrity classification and cache-honest native reading |
| `database` | Schema, repositories, recorder, and settings persistence |
| `workflows` | Cross-component sync and integrity coordination |
| `dispatcher` | Admission, custody, control, and event fan-out |
| `interfaces` | CLI, service, launcher, packaging, and desktop adapters |
| `tools` | Repository diagnostics, audits, corpora, development launchers, and test infrastructure |

Adding a collected module under a known department directory assigns that
owner automatically. Root-level modules and unknown department directories
are rejected. Keep nested families under their department. Changing the set
of departments requires updating `tests/_departments.py` and these ownership
rules together. Shared test support belongs in a
non-collected underscore-prefixed module rather than another collected test
module. No Python source under `tests/` may import a collected test module.

Tests that isolate `NamiSyncService` with explicit runtime, dispatcher, or
observer collaborators use `tests/_service_fixtures.py` to construct the real
service at the existing composition points. Constructor-owned state is not
copied into test helpers; scenario-specific lifecycle and malformed-boundary
state remains explicit.

## Live-data guard

`tests/conftest.py` installs `tests/_live_data_guard.py` for the whole pytest
session (M2-A1). Source-tree runs default to `%LOCALAPPDATA%\NamiSync-Development`,
and the guard backstops that default for in-process tests: an audit hook raises
`LiveDataGuardError` for operations that could create or change an entry under
the live root, `%LOCALAPPDATA%\NamiSync`. The root comes from the Windows known
folder, not `LOCALAPPDATA`, which tests monkeypatch. Refused operations are
`open` for writing, appending, creating, truncating or delete-on-close,
`sqlite3.connect`, `_winapi.CreateFile` with write, delete, delete-child or
maximum-allowed access, a creating disposition or delete-on-close,
`_winapi.CreateJunction`, and create, rename, remove,
chmod, utime, truncate, link and `shutil` tree, copy or archive operations.
Stat, listing and read-only opens stay legal. Paths compare by normalized
component (case, separators, `\\?\` and `\\.\` prefixes, working directory), so
`NamiSync-Development` never matches.

The hook guards the pytest process only. Child processes derive their default
data root from `LOCALAPPDATA`, so `pytest_configure` points it at an empty
temporary folder for the session, which every child inherits, removed at
unconfigure; a frozen child would otherwise reach the live root, and a
source-tree child reached the development root (2026-12-15). Tests needing their
own root still set `LOCALAPPDATA`, and a test that watches the real per-user
roots reads them from the known folder (`known_live_root().parent`). Probes run
outside pytest are not covered: give them their own `LOCALAPPDATA` and explicit
database paths.

Every refusal is also recorded with its thread. An autouse fixture fails the
owning test when a refusal was recorded and not acknowledged, so product code
that catches `BaseException` cannot hide it; it also fails the next test at setup
for a refusal recorded outside any test, and the session fails for refusals left
after the last test. Only `tests/tools/test_live_data_guard.py` may acknowledge refusals,
with `expected_refusals((event, path), ...)`, which acknowledges just those
pairs recorded on the calling thread and requires each to occur. Use `tmp_path` roots and
explicit `--database`, `--history-database` or `--data-dir` paths. Child
processes are not hooked unless they install the guard; the source-checkout
default covers them.

Not seen: `ctypes` and other native calls, SQL `ATTACH` or `VACUUM INTO` on an
already-open connection, UNC aliases of the root (`\\localhost\C$\...`,
`\\?\UNC\...`), 8.3 short names, and links or junctions into the root.
`tests/tools/test_live_data_guard.py` drives the real hook only through operations it
refuses, on paths whose parent does not exist.

## Released v0.1.0 database fixture

`tests/assets/v0_1_0/` holds a ledger/history pair written by the released
v0.1.0 console executable, for migration tests. v0.1.0 exits with its
committed rows still in each database's `-wal` (the main files hold only the
schema), so the fixture is the six files it left, main, `-wal` and `-shm` for
each, plus `PROVENANCE.json`: release and executable hashes, every command with
its exit code, each file's size and SHA-256, `schema_metadata`, row counts with
and without the WAL, and the production time. `tests/database/test_v0_1_0_fixture.py`
checks those facts. Tests read the tracked files only to copy them; open and
migrate the copies under `tmp_path`. `tests/_released_fixture.py` makes those
copies for the migration tests (`tests/database/test_migration.py`,
`tests/workflows/test_database_pair_migration.py`, `tests/interfaces/test_cli_migration.py` and the
desktop startup cases in `tests/interfaces/web/test_host.py`), for the
migrated-topology case in `tests/workflows/test_ledger_lineage.py`, for the older and
migration-backup cases of `tests/database/test_maintenance.py` and
`tests/workflows/test_database_maintenance.py`, for the lone-database cases of
`tests/workflows/test_database_pair_completion.py`, `tests/interfaces/test_cli_completion.py` and
the desktop startup, and for the
old-marker refusal cases in `tests/workflows/test_database_contracts.py`, which edit
markers on a copy. Migration tests that need concurrency or process death use
real child processes through `tests/_child_process.py`. Git keeps the folder byte-exact (`-text`),
and `.gitignore` excepts exactly these six database files. The pair contains
the producing machine's host name, volume serial and label, and the absolute
paths of its scenario roots.

To regenerate, run the [producer](TOOLS.md#released-database-fixture) into a
fresh `build/` folder, review its provenance, then copy its `data/` files and
`provenance.json` (as `PROVENANCE.json`) over the fixture by hand. A rerun has
new tokens, timestamps, ids and paths, so tests that depend on fixture values
must be rechecked.

## v5/v9 database fixture

`tests/assets/v5_pair/` holds a ledger schema 5 / History schema 9 pair written
by this product's own CLI, kept so later schema changes can be tested against
the files the earlier schema really produced. It is the live `ledger.db` and
`history.db` with their `-wal` and `-shm` (the product leaves committed ledger
rows in the `-wal`), the five maintenance backups the scenario left (a ledger and a History
backup from each of two `namisync backup` runs, and the ledger copy the restore made first), and `PROVENANCE.json`: commit,
Python and SQLite versions, every command with its exit, and each file's SHA-256.
The pair holds mapping correspondence rows, a `backup-cut` lineage row and
History runs stamped under two ledger instances, and contains the producing
machine's host name, volume serial and absolute scenario paths. Git keeps the
folder byte-exact (`-text`) and `.gitignore` excepts the six database files.
`tests/database/test_v5_fixture.py` checks the hashes, that the pair classifies
as two older databases and `check` says so, its contents,
and pins the v5 ledger (32 objects)
and v9 History (23 objects) schema-topology digests and their format-version
metadata; a schema change without a version bump fails there. `tests/_v5_fixture.py`
copies the files, WAL included, into a test's directory; tests never open the
tracked files. The [producer](TOOLS.md#v5v9-database-fixture) refuses
to run at any other schema, so regenerating is not possible after a schema
change; promote by manual copy as for the released pair.

## Ledger v6 database fixture

`tests/assets/ledger_v6.db` is the ledger from `copy_v5_pair` after a
ledger-only `migrate_database` under its exclusive claim at `53ced0cb`
(Python 3.15.2, SQLite 3.53.4). The closed database had no WAL. Git keeps
the main file byte-exact. `tests/database/test_migration.py` opens a copy,
pins its SHA-256 and metadata, checks older-version admission against its
frozen topology and compares the rows and ids before and after migration.

## History v10 and v11 database fixtures

`tests/assets/history_v10/` and `tests/assets/history_v11/` hold History
databases written by this product at the respective schema version. Each
directory keeps the migration source for its version, with `history.db` and its
`-wal` and `-shm`, two maintenance backups of it, and `PROVENANCE.json` (commit,
Python and SQLite versions, every command with its exit, each file's size and
SHA-256, `schema_metadata`, row counts and each run's facts). It holds every
activity kind and runs pruned by each route. The v11 fixture also has a
note on the last sync. Neither fixture has an unfinished run. Each
contains the producing machine's host name and absolute scenario paths. Git
keeps each folder byte-exact (`-text`) and `.gitignore` excepts the three
database files. `tests/_history_v10_fixture.py` copies the files into a test's
directory. `tests/database/test_migration.py` checks hashes, older-version
classification, preservation of all rows and stamps through migration, and
an empty desktop link table. It reads the saved note and its run's items
through the repository. It checks frozen topology and metadata against the
files (32 objects at v10 and 33 at v11) and pins History v12 (35 objects).
`tests/database/test_maintenance.py` restores both sets of backups.
The [producer](TOOLS.md#history-v10-and-v11-database-fixtures) requires the
requested product schema. Promote by manual copy as for the released pair.
