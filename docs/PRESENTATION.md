# Presentation contract

This document owns the bridge-facing representation of plan and inventory facts: tree identity, view state, windows, selection presentation, search, sorting, and scale-sensitive presentation work. `BRIDGE.md` owns wire and transport; `INTERFACES.md` owns implemented task lifecycle; workflows own the authoritative domain facts. The browser renders supplied facts and never computes a plan, path policy, selection closure, or filesystem action.

## Desktop projection lifetimes

Under the [desktop ownership rules](INTERFACES.md#desktop-ownership-traces), rail and pane
derive execution evidence from the same accepted observation. A late Execute
reply cannot replace Verify. Review state admits a read only for its retained
task, publication and applicable view, window or detail revision. Supersession
retires the stale result. Derive Close holds from the command and reconcile
needed reads after refusal, on return or refresh. Keep deliberate search
input.

A bound review projects pending state and recovery from its task attempts
and its own current operation. Superseding a view change retires that
operation and its notices. The task holds a submitted Plan selection
(individual, matching scope or highlighted set) and its recovery through
review replacement or eviction. Check observes the original attempt.
Settle the original selection notice on a retained Plan even while hidden.
Only the current review may adopt a returned window. Without a review,
the status card still offers outcome checks and live session controls.

Both pages send gestures to `review_commands.js`. It also handles session
changes and navigation, so user and automatic reads share the same admission
and publication checks. Leaving the task or pane, visiting
Settings and requesting Close retire its read immediately. Only the visible
page reopens on return or refused Close. A failed opening holds dependent
actions and offers Reload view. Returning can also retry it. An ordinary
refresh cannot. A late reply cannot paint, restore focus or displace a
newer opening. A submitted command still settles on its task.

Retain search edits, filters, sort, expansion, active row, viewport,
Follow and meaningful staged ranges. Adopt the current summary and reuse
a confirmed window only for the same publication and session with matching
view and highlight revisions. Plan also needs unchanged selection and phase
before execution. Inventory needs the same released scan and location
without an integrity overlay. Reread executed rows, possible overlays and
visible details because the summary cannot certify their freshness.
Refresh in bounded windows when uncertain. Never carry scope by position.

A preset listing revision changes available choices. Only a matching
Apply may replace the originating draft at its captured revision.

## Retained execution review and evidence classification

Task presentation is reduced once in the Python desktop adapter. Its bounded,
task/session-bound snapshots supply progress, control and terminal facts to the
existing shell; the browser owns formatting and local interaction state.
BRIDGE owns snapshot admission and delivery. A snapshot is not an execution
authorization, a complete outcome index or proof that an upstream Gap was
reconciled. Item windows and exact detail keep the independent bounds below.

The workflow retains the exact immutable core terminal result for a task-bound
execution. Its summary preserves the filesystem, recording, audit,
disposition, cancellation, phase, byte, error, recording-issue and omission
axes without carrying item details. Operation and automatic linked-verification
items have separate Plan-bounded indexes. Exact internal reads admit at most 256
operation identities before lookup and may return the immutable item references;
missing selected items remain unknown and emitted exclusion outcomes retain
their actual result.

The web adapter projects that truth onto the existing Plan summary and rows.
One execution revision guards the summary, window overlays and exact detail.
Before execution the summary has no session or terminal facts. During execution
it identifies the current session, retains compact operation and automatic-
verification facts separately, and adds committed copy evidence on window reads. A terminal
session release replaces only facts proved by the captured workflow review: its
item-free result axes, typed failure counts, location-only trash context and
bounded retained item/evidence reads. Missing retained items remain unknown.
The adapter adds the matching delivered terminal record's UTC start and end
times to that Plan summary after capture. Both remain null before retained
terminal truth exists; a refusal retains the exact dispatcher timestamps.
An unrun filesystem result may have a worker start time; a worker that never
started retains a null start.

Every Plan row with an operation identity receives that operation's compact
overlay, including an operation-bearing container. Structural rows remain null.
Compact operation facts are result, reason, recording state/reason and omission
count; compact automatic verification has its own result, reason, recording,
record disposition and omission count. Details and paths remain absent from a
256-row window because one reliable item can approach the event-envelope limit.
The separate exact one-operation detail read is available only after retained
review exists and keeps the operation item, automatic verification and current
ledger evidence distinct.

Complete committed selection owns target uniqueness. Every selected operation
touches its canonical target; MOVE and MOVE_UPDATE also touch their prior target,
with same-operation same-key touches deduplicated. A copy-like target is unique
only when that operation is the sole selected toucher. Failed or missing selected
operations still compete, while unselected exclusions do not.
The summary also derives the informational trash location from the exact target
root and run identity. It claims no directory existence, item count, complete
trash scan or purge availability.

The workflow classifies a bounded retained-operation window against one atomic
current-ledger snapshot. Only successful `copy`, `update`, and `move_update`
items are eligible, including empty files. Eligible items are `unrecorded` when
no matching committed successful receipt exists, and `superseded` when the
receipt cannot be joined to unique, coherent, current same-run target evidence.
Coherence requires exact agreement between the current observed `FileStat` and
the attested subject, including identity and managed metadata; partial stat
agreement cannot lend the attestation to a changed target.
Coherent copy provenance without a verification time is `recorded-copy`;
coherent readback or verify provenance with a verification time is
`already-verified`. Every other item is `not-applicable`.

Only `recorded-copy` and `already-verified` expose their stored `xxh3_128`
content evidence. The workflow receives complete-run target-ownership facts
as a trusted internal boolean derived by retained task review. The bit has
no browser surface, and later adapters never supply or reinterpret it.
The classifier never derives uniqueness from one window. Item and task recording degradation remain separate
axes, so the committed ledger snapshot decides whether an item has evidence.

Adapter result maps are independently bounded by the immutable Plan operation
membership already retained by the projection; they do not copy another complete
membership set. Live replay equality compares compact facts, not an unbounded
event body, and changes no revision for an equal replay. A `Gap` records only the
minimum and maximum observed `first_missed_seq`;
it is visible uncertainty, not a
lost-item count or a claim about the entire intervening sequence range. Terminal
reconciliation never erases that history.

A result window admits at most the existing 256 Plan rows before any workflow or
ledger read. Retained operation and automatic-verification lookups use only the
distinct requested operation identities; current evidence uses one bounded
workflow query over those identities. Adapter task/session/generation, Plan view
and execution revisions are snapshotted before those external reads and exactly
revalidated afterward for retained review. Pre-execution windows perform no
ledger query. Live Sync reads cache uniquely owned copy targets from the
frozen selection for the run. Only requested identities reach the
ledger. The live read rechecks the session, generation and view and combines
the evidence with current compact events, even if progress advanced meanwhile.
Terminal publication invalidates a pending live read.

## Tree identity and meaning

Trees are pure workflow-derived projections. Node identity is deterministic, scope-qualified, and opaque. Existing plan-path identity is BLAKE2b-128 with the `NamiSyncNodeV1` personalization over length-prefixed tree kind, scope identity, and canonical path key; operation members use the corresponding `NamiSyncMemberV1` domain including operation id. A collision is a structural failure, never first-row-wins. Same relative paths in different scopes must not share an id.

A path may contain multiple direct plan operations. The path node remains the path index; it becomes a container and exposes each direct operation exactly once as an immediate member child. Member order is deterministic before any view sort, and view sorting does not alter canonical indexes, membership, or execution order. Move decomposition renders one paired annotation rather than a second selection or paging unit. Structural folders never impersonate an operation.

The Plan projection classifies display actions independently of immutable
operations. RECASE and pure MOVE operations whose old and new parent paths
have the same Windows path key display and filter as `rename`; root-level
renames follow the same rule. Cross-parent MOVE remains `move`, and MOVE_UPDATE
remains `move_update` even in place because it changes content. Canonical rows
retain the actual operation kind and root-relative prior path internally. The
table uses the derived kind and shows `renamed from` the bounded old filename
or a generic previous-location note for moves. Full paths and complete notice
text are available through a revisioned exact one-node Plan detail read during
planning; execution results and diagnostics retain operation truth.
This changes no operation, dependency, selection or execution behavior.

Prior-location groups attach to the deepest proper old-path ancestor observed
as a target directory that survives at the same Windows path key in immutable
reviewed intent; root is the fallback. Unblocked directory removal, move or
recase excludes its old prefix and descendants, independently of selection.
Newly created replacements and inferred destination ancestors are not evidence
of old-directory survival. Missing surviving context is added structurally.
Each attachment groups by the move's target parent; a directory move counts as
one item. Presentation renames have no prior-location group; MOVE_UPDATE keeps
its group, including an in-place update. Groups start collapsed when a fresh
Plan view opens, and reopening an existing view retains its expansion state.
Groups and their expandable prior contents are informational and
contribute no execution selection, facet counts or folder bytes. Their label
uses a bounded destination hint (empty for root, an ellipsis for omitted
ancestors), and the group peer resolves its canonical target
parent, or the first canonical moved item for a root destination.
A [saved Sync](WORKFLOWS.md#opening-a-paused-execution) retains operation
paths but no scan ancestry. After restart, detail still shows both paths.
The reconstructed view omits the prior-location group and peer link.

Explicit move-group reveal is revisioned presentation navigation. It expands
the destination's ancestors, clears only search/category filters that obstruct
that exact row, preserves sort and execution selection, and returns its rootless
index with the updated summary. Ordinary anchors and execution follow keep their
existing read-only nearest-visible-ancestor semantics.

Nodes retain the structural data needed by presentation—preorder position, depth, parent index, subtree extent, and id-to-position lookup—so the adapter does not reconstruct ancestry from paths. Exact internal fields remain owned by the source codec. The emitted tree preserves valid Unicode; only the renderer projects fixed layout controls or marker delimiters into visible text. Search uses raw display text and never decodes that projection.

Row serialization bounds display and notice labels to 300 UTF-16 units and rename
names and destination hints to 255 without splitting Unicode characters. Search,
sort and reveal retain the immutable complete server facts. Plan scan notices
retain the scanned side and warning code while bounding the path and explanation
separately. Inventory window labels use basenames; flat scan notices use a warning
code plus bounded path tail, and omit the repeated full warning path. Exact Plan details
preserve original path spelling and a source/target discriminator for the path.
Canonical operation details additionally carry an exact source-relative path
only when their reviewed source observation exists. Unsupported placeholders,
target-only operations and structural/prior nodes do not infer source paths.
They do not infer a warning's root from operation metadata. The read is one
node-id lookup under the current task/view revision, without filesystem or ledger
I/O. Execution detail remains separately guarded by its execution revision.
The browser joins these relative facts to established summary roots only for
detail display, preserving machine values and original spelling. Plan path
origin selects its source or target root; previous, destination and execution
path facts use target. Inventory detail and global scan-scope paths use its
nullable published root, retaining relative text when unavailable. Joining adds
no filesystem access, disclosure context or action authority.

## Views, windows, and selection

[Comparison](../namisync/interfaces/web/comparison_review.py) retains one
task-local server view of the merged tree. Validate the tree on opening
and reuse its read-only identity index. Ascending filename order follows
the workflow tree's preorder, including when returning from another sort.
Siblings already share a parent prefix and follow folded path order.
One compact buffer holds both positions and inverse ranks in this case.
Other sorts keep unavailable values last in either direction. Validate
the preorder permutation for every sort. Search, filter, focus
and collapse reuse that order. A positional mask limits direct matches
to the focused folder's descendants and requested statuses before the
shared search, ancestor and collapse rules derive visible rows. One-sided
folders start collapsed. Counts cover the snapshot before filtering.
A focused folder and its ancestors become breadcrumbs outside the window.
Visible indexes and depths start at zero under that folder. Back and Forward
hold folder identities within this snapshot.

Each bounded window resolves the active node's new index independently
of which rows it contains. The shared tree keeps that identity through
sorting and reopening the same comparison, clearing it on authoritative
disappearance. A changed view retires the previous rows and Details before
reading its new window. A failed read offers Retry. Leaving the view
retires outstanding reads and preserves the last active place and viewport.
Comparison owns no execution or checkbox selection.

Plan and Inventory use one server view-transition and cache implementation.
Their owners supply sorting, matching and direct selection contributions;
shared mechanics check revision capacity, stage replacement values and publish
together. Expected revisions remain guarded by each domain entry point.
Sort or collapse alone reuses matching-scope counts. Selection replacement
preserves ordering and visibility when the domain owner guarantees unchanged
topology; a new Inventory publication rebuilds against its new projection.
Domain selection, workflow effects and row serialization remain separate.

Plan views are server-side, opaque, immutable/revisioned projections. A response formed for a stale lifecycle, selection, result, view-state, or projection revision returns a typed conflict and does not combine old structure with new detail. The browser keeps at most its current 256-row window and treats DOM rows as disposable. Server selection remains authoritative across virtualized rows, collapse, filters, and windows. A Plan header bulk gesture applies to all selectable operations whose own rows match the current search and operation filters; a folder gesture applies to matching descendants only. Both include matches outside the loaded window and under collapsed folders. Sorting, collapse and scroll do not change gesture membership. View changes alone never alter selection, and Execute always uses the complete current selection, including hidden operations. Workflow dependency closure can reselect an operation outside the view when a chosen operation requires it; safety exclusions remain in force. Inventory read views and their separate complete-folder Refresh and visibility actions have desktop controls.

The synthetic Plan root remains internal to the projection and its complete-plan
rollups, but is not a table row or a second whole-plan checkbox. Plan window
offsets, totals, row indexes, depths, parent/child indexes and anchors are
rootless public coordinates: the root's direct children start at index/depth
zero with no public parent; an anchor that resolves only to the root returns
null. The header checkbox is the sole whole-view bulk control.

Selection changes batch a short user gesture and settle as one revisioned server mutation. Scoped Plan gestures carry expected view and selection revisions, resolve the full query and guard both revisions under the task owner before applying one workflow mutation. A stale gesture has no effect. The UI may show pending intent but must not optimistically invent a final selection. Selection preview derives directly from the retained selection/domain facts; it does not rebuild an unrelated whole review to answer a checkbox change.

Opening a Plan view receives the immutable selected membership in its projection
and a matching revision/state/aggregate summary from one service capture. The
task owner rechecks its generation before publishing the view. Public preview
continues to include operation-level detail for CLI/API consumers. Direct leaf
gestures need no folder-wide selectable-membership derivation; folder gestures
still expand the full tree through workflow safety selection.

An operation-bearing directory's eligibility rollup includes descendants. The
selection refresh validates its own operation using the direct contribution
(rollup minus immediate-child rollups), never the subtree total. Descendant
eligibility cannot authorize an unavailable parent operation.

Plan and Inventory share row highlighting, separate from checkbox selection. Plain clicks and
ordinary keyboard travel replace the local highlight and abandon any
staged range. Escape clears locally. Loaded movement needs no host command
or window. Off-window movement reads one bounded window and moves on
adoption. Coalesce held-arrow details for the last row. Ctrl-click toggles,
Shift extends from the current anchor and Ctrl+Shift adds a range. Seed
a new range from the local origin. Only a staged revision matching both
summary and window admits host marks for painting and checkbox scope.
For ranges the browser sends only a compact gesture endpoint with expected view/highlight revisions. Python
resolves ranges against the full ordered visible view, including off-window rows;
multiple highlighted rows contribute only their directly associated file or
operation. A single highlighted folder retains matching descendant scope.
When a target is outside the retained window, the
browser requests that window before painting the returned focus/highlight flags.
An off-window range extension requests up to 32 leading rows before the
authoritative focus index, clamped at zero, within the unchanged 256-row limit.
This provides leading coverage when browser focus reveals preceding rows;
in-window and pointer range reads retain the displayed window offset.
Window rows carry highlight flags; scrolling, sorting and collapse preserve them,
while search/filter changes clear them. Manual scrolling leaves the highlight and
active row in place; the next Up or Down names the row beside the active row,
moving immediately for a loaded row or when its window lands. The captured highlight
revision still fences a range extension. Pointer highlighting
does not request a keyboard focus ring; `:focus-visible` remains the
keyboard-only ring. Checkboxes change membership without changing
highlighting, and a checkbox inside a highlighted range applies to that range. Highlight-driven selection also
carries Plan's execution-selection revision before one atomic workflow mutation.
Inventory instead fences its file membership with the publication/view and
highlight revisions. It creates no workflow operation. Both tables use
the admitted window's row and matching summary for checkbox intent.
The header keeps its full scope and Plan's row menu names its own target.
If a pending step changed the highlight, show the host's current membership
and ask the user to highlight the intended items again. Never retry the
gesture on the folder now under the active row. A scroll page reflecting a
pending step can await its receipt while the read still belongs to that
view. Only an accepted page publishes its matching summary.
Home/End in Plan and
Inventory move to the first or last visible row with a bounded read if needed.

A first Inventory view opened from a scan checks every indexed file,
including files outside the current filter or window but not files acknowledged
as missing; folder checkboxes reflect
their matching descendants. Warnings and empty folders remain nonselectable.
Every later publication, including explicit Refresh, integrity-owned scoped scans
and acknowledgements, retains surviving checkbox choices. New rows start unchecked;
rows absent from the replacement leave selection. Missing ledger rows retain their
checkbox state. Failed scans retaining an earlier publication do not reset selection.
Execution-associated ledger browsing without a scan keeps its empty
initial selection. Checking a row changes no workflow eligibility or action authority.

Plan and Inventory navigation retain at most one read in flight and one latest
pending target. Each surface's scrolling, endpoint lookup and highlight refresh share
read admission. Pointer replacement likewise supersedes unsubmitted navigation;
toggle, add-range and other scope-dependent gestures retain individual mutation
admission with captured revisions. Later pointer, wheel, touch, non-navigation
keyboard, search, view, task or lifecycle input retires pending navigation and
its authority to paint, focus or report feedback. Already submitted highlight
mutations still settle and are never replayed. A subsequent fresh window may
reconcile their matching authoritative receipt without moving keyboard focus.
Space on a detached row preserves the highlight revision at keydown.
If paging it in changes that revision, decline before clicking.
Passive row replacement
restores the actually focused row; only an accepted keyboard navigation result
uses the server highlight as a new focus target.
Input interruption retires keyboard/highlight intent separately from compatible
scroll reads. Repeated wheel, pointer or touch events preserve a useful in-flight
scroll read; viewport coverage and travel direction still decide its adoption.
Loaded-row gestures and explicit navigation retain their replacement authority,
and view, task and lifecycle changes retain their existing ownership fences.

Plan scoped highlighted selection retains a finite under-10-second cost gate on the
supported Windows host, with exact matched count and post-mutation scope and
selection assertions. [PERFORMANCE](PERFORMANCE.md#selected-plan-and-execution-ui-observations)
owns the fixture, measured interval, rerun triggers and historical observation.

A plan or inventory window indexes the complete post-filter visible sequence, not lexical database order. Fixed-height virtual rows and leading/trailing spacers keep scrolling stable. Window requests carry the appropriate revision, offset, and limit; a renderer requests the index it needs, commits only under its request generation, and suppresses duplicate uncovered-range requests. Changing search, collapse, filters, sorting, task detail, publication state, or retirement advances the local generation. Stale responses and queued animation frames are inert. `dispose()` disconnects observers/listeners and invalidates pending work before a root is removed.

Plan and Inventory use one outer viewport for horizontal and vertical scrolling,
with a sticky 24 px header. The row area's height is the viewport's client height
minus that header; client height already excludes a horizontal scrollbar. Row
index zero maps to scrollTop zero because the row origin and sticky occlusion
both occupy the same header height. Coverage, overlap, follow and keyboard reveal
use this row area. Scroll observations, resize observations and retained offsets
belong to the outer viewport. Inventory keeps its semantic tree and active
descendant on the rows element: the generic tree accepts an optional viewport
and top inset while its default remains the root with no inset. Focus restoration
preserves scrolling; explicit keyboard movement reveals the complete target row
below the header. The outer viewport alone owns the stable vertical gutter and
header/body column alignment.

Inventory publication reloads preserve a visible non-notice row and its pixel
offset within the viewport. The existing bounded window anchor lookup resolves
that identity in the new view before loading its 256-row window; the lookup is
never rendered. If the row has disappeared or no longer matches the view, the
old scroll offset is clamped to the new row extent and retained viewport height.
Viewport restoration is passive: its anchor does not become the active row or
take focus. The active row retains its separate anchor, and enabled integrity
Follow may reveal current work after load. Task, pane,
session and reload generations retire late restoration reads.

`table_controller.js` owns the common viewport geometry, coverage, request
generations, settlement and programmatic reveal. Its one resize observation
also refits the shared data table header that Plan and Inventory use. The data
table (`data_table.js`) owns row rendering and focus policy for both: one tree
root with an active descendant. Pages supply cells; Inventory keeps its own
Refresh target. Neither panel
keeps a second copy of the controller's pending-window or travel state.
Tree hands its requests to the app and reports their retirement. Plan's app owns
reads across panel reuse; the panel supplies demand, so review replacement,
empty external publication and teardown retire that demand silently. Other
viewport cancellations retain their existing callback to the owning app.

Plan and Inventory scrolling prefetch within 64 rows of the loaded edge in the
direction of travel. Placement retains 32 rows behind travel within one requested
256-row window, clamped at the sequence endpoints. Only the travel-side edge
triggers prefetch; the trailing margin cannot cause stationary ping-pong.
Actual returned rows determine coverage, including short pages; the requested
start is not clamped to `total - 256`, which could pin a short tail page away
from the viewport.
Repeating the same start is unnecessary only when its loaded window already
contains 256 rows or reaches the sequence end; a short nonterminal window may
still need another read after resize. A settled scroll commit schedules no extra
reconciliation frame. Passive replacement restores scroll, and the tree
re-marks the active row by its node, never by the viewport. Programmatic
scroll suppression matches the assigned offset;
a different browser-adjusted offset may update travel but cannot disable Follow
without a manual-input signal.
Keyboard and programmatic reveals rebase travel direction. Hidden viewports
retire scroll intent; resize does not invent a travel direction.
Both surfaces use one app-owned navigation reader per retained task and surface,
with one running job and only the latest pending job across review replacement.
Each job owns its settlement; renderer cancellation retires the exact viewport
job, not another highlight or Follow read belonging to the same review. An old
viewport's internal retry cannot overtake a newer navigation request. Geometry and
request generations remain with the shared table controller. Mutation custody
and initial/view-action reads retain their independent ordering.
An uncovered viewport coalesces to its latest intent with at most one navigation
read in flight.
Same-direction scroll positions retain useful early reads: a response with current task,
session, publication, action/view and highlight ownership may publish when it
overlaps the current viewport. The renderer then reconciles coverage and requests
another window for changed demand. Covered rows retain useful early requests;
reversal retires obsolete intent before replacing it behind the running read.
A later navigation demand has its own request
revision; settlement of the old read cannot clear that newer queued demand. Window reads do not
disable the whole review or remount unchanged rows. View/selection/execute actions
retain their separate pending and revision guards, so a later window response
cannot restore older interactive facts. The retained browser window stays bounded
at 256 rows. Background execution refresh waits for complete foreground view,
highlight, selection, and scroll reads. It adopts only while the same review and
foreground epoch, view, task/session, and displayed offset
remain current. Independently invalidated reads preserve one dirty replay at the
accepted offset and cannot publish result facts or retire exact detail, including
when the total population is larger.

During sync execution and ordinary Inventory integrity the browser adopts each
new snapshot immediately. Automatic painting, Follow and background refresh
share coalesced per-task demand. Routine automatic full-window reads and potential
Follow jumps target 500 ms; local cursor/progress paints and exact/cached loaded
landings target 250 ms. Outside task pages a single 250 ms timer redraws
the rail from the latest snapshots without waking hidden reviews or Follow.
A full render, including a terminal transition, supersedes that timer.
Independent clocks prevent local paints postponing full
refresh. Actual window dispatch also advances the read clock, so a delayed anchor
does not admit an early successor. These are scheduling intervals, not guaranteed
transport completion times. Explicit navigation and
user-owned reads remain prompt. Each accepted observation invalidates the visible
execution window or requests the relevant integrity overlay once.
A changed loss count retires Follow and refreshes affected evidence even
when the earliest missing sequence is unchanged.
The first snapshot, control/phase transitions, Gap and terminal updates preserve
their immediate paint/read paths; explicit navigation and pane reentry likewise
bypass routine cadence. A refresh of the same
active committed projection and highlight retains compatible row DOM, including
rows shared by overlapping windows. Compatibility includes unchanged structural
row facts; changed structure takes the ordinary rebuild path. Dynamic cells
update for changed execution facts, active progress or Plan/Verify presentation.
Plan updates the existing intent, checksum and notes cells instead of building
a temporary complete row. Unchanged dynamic facts leave cell contents intact.
Reused handlers read
the current row binding, focus is restored under the existing rules, and rows
outside the new window are not retained in a cache.

Window publication reconciles children in place: compatible overlapping rows
stay attached, departed rows are removed and entering or reordered rows are
inserted only where needed. Structural Plan publication restores the prior
scroll offset before existing focus/reveal handling, preventing temporary
content shrinkage from resetting the viewport. Plan spacers are retained with the panel. Existing
focus within a retained Plan row does not need another focus call. Passive
Follow uses the last measured positive viewport height, refreshed by ordinary
geometry reads and the existing resize observer; unknown or zero height is
remeasured so hidden-pane reentry can clamp to loaded coverage immediately.
The existing reconciliation frame rechecks a pending passive landing against
fresh geometry before deciding whether to read uncovered rows. Manual/keyboard
navigation, other scroll ownership, window replacement and retirement discard
that pending landing. This does not change user navigation or the window limit.

At a read opportunity, the scheduler admits automatic Follow before requesting
a dirty table-window refresh. A Follow read that takes foreground ownership defers the refresh until
the reader becomes idle, preserving its dirty demand. A cached target or a
Follow request that cannot start leaves the refresh free to run on the same tick.
This ordering avoids issuing a background read that Follow immediately retires;
it does not change dirty revisions or immediate-transition presentation.
An accepted Plan Follow window can satisfy unchanged execution-window demand.
Inventory retains its separate overlay refresh because a Follow window does not
satisfy the independent exact highlighted detail.
Background-only replay does not create new Follow demand. Slow or independently
invalidated reads retain one latest pending refresh through the scheduler.
Completion routes that retained demand through its cadence deadline, which may
already have elapsed; a current failure without independent demand does not poll.
An automatic read-only tick with no new local paint demand skips its pre-read
paint unless Follow changes visible state. The accepted read response still
paints immediately, and pending reads do not delay local progress. Immediate
pane switches avoid a duplicate synchronous paint where the same path already
performs the immediate automatic review paint.

On return install a coherent summary and window even when an old foreground
reply is outstanding. During a visible interaction a Plan reload can reconcile
summary facts in place only for matching view, highlight and selection
revisions. Execution window reconciliation remains
pending until a read can be adopted at the retained offset after the interaction.
Both background pumps and full Plan reload use the same freshness decision:
retired ownership is silent; newer foreground work, demand or incompatible
retained context keeps one reread. This decision precedes transport-success
handling, so a failed old read cannot erase independently newer demand. A current
failure alone stops without polling. Paired window/detail observations settle together
before their ownership decision.

Inventory read views retain one immutable workflow projection, its complete sort
permutation and its derived `VisibleSequence` at task scope. A released execution
may publish its original target's current ledger with an initially empty file
selection, while retaining Plan review. Actual scan provenance is independent
of this publication identity and is coherently absent when no scan exists;
view/selection gestures preserve it. Its browser tree
uses an explicit 24 px geometry; the generic tree has no default
height. Spacer, viewport and keyboard calculations share the invocation's height,
while the same generation and active-node ownership rules remain authoritative.
Every Inventory callback owns its own promise and tree generation; retiring a
queued intent resolves it with null, never a newer result. Same-direction scroll positions share an in-flight scroll
generation instead of creating replacement callbacks. The tree passes the desired
window offset separately from its navigation target index. A scroll commit must
overlap the current viewport; it re-marks the active row by its node and never
chooses one from that viewport or its requested index. Changed demand is
reconciled after settlement;
a short response for unchanged demand does not initiate an automatic retry loop.
Keyboard and external requests retain exact intent-generation checks. A failed
or blocked read explicitly settles only its matching tree generation. An unchanged
viewport does not retry; movement since that request retains one reconciliation
for the changed demand, and later viewport movement can retry. A stale null result cannot
settle a newer keyboard or external request. Covered returns, loaded-row gestures, replacement
requests and disposal retire obsolete intent through the tree's optional
`requestCancelled(generation)` callback, after invalidation. A successful commit
does not emit cancellation. Navigation, view/action, session and publication
replacement also retire queued work. Dispatch rechecks ownership and current
action/loading/close eligibility; obsolete results and errors are silent.
Scrolling introduces no action-pending state. Initial and view-action follow-up
windows keep their independent action ordering and may overlap a retired
viewport read while it drains; that read cannot adopt or dispatch obsolete
queued work. Keyboard targets retain precedence until a newer user scroll or
loaded-row gesture replaces them. The browser retains one 256-row window.
Inventory checkboxes retain exact file row IDs independently of
row highlights and the active/detail row. Folder and header gestures apply to
files matching the current search/facets in their complete server-owned scope,
including collapsed and off-window matches. A checkbox in a highlighted range
applies only to directly highlighted matching files when multiple rows are
highlighted; highlighted folders do not add unhighlighted descendants. A singly
highlighted folder, or a folder checkbox outside the highlighted set, retains
recursive matching scope. Folder checkboxes still aggregate descendant membership.
Changing the view alone does
not change membership; selected totals still include hidden files. Warnings are
informational and directories provide membership only. Labels disclose matching
scope; selected/hidden-by-filter counts disclose retained hidden membership.
Refresh and missing-row visibility continue to use complete explicit scope.
Passive selection/result replacement retains the live outer viewport and the
focused checkbox without scrolling it into view. Only accepted keyboard
navigation reveals its new focus. Live result reads defer to newer foreground
reads/highlights and replay a dirty refresh at the retained offset after they settle.

Ordinary integrity starts freeze this complete nonempty selection against the
current released publication. Inventory task/session generations fence live
outcomes and reject stale delivery; result facts have an independent revision
and exact request/session/mode/location/row binding. The server retains only the
latest ordinary generation, replacing it on admission and repairing a live Gap
from the terminal result at release. Window/detail overlays expose only their
bounded subjects and stay distinct from current ledger evidence and scan scope.
Refresh preserves these activity facts. Failed admission restores prior state;
Close retires it. The standalone desktop exposes selection and mode controls,
current-session pause/resume/cancel, and separate window/detail result overlays.
Selection replies replace authoritative summary/window state; uncertain or stale
gestures reload that state rather than replaying membership changes. Rebaseline
confirmation binds the selected count and scope to the exact publication revision.

Execution tasks can attach ordinary current-location work. Their current activity
request/session/kind is independent of original Plan request, execution session,
terminal timestamps, operation results and automatic verification. Plan detail,
anchors/follow and Plan again retain original identity; task status follows
current activity. The task list now carries the execution ID independently
of the current session. Browser reconstruction adopts that identity even
when a Plan read is unavailable. The review owns its view revision. Its selection
phase comes from the service at the matching selection revision, including
when a direct execution wins without taking task custody. Auxiliary progress cannot drive
Plan follow or replace its terminal result.

**Verify copied** supplies successful execution copy-target paths to
ordinary Verify without changing Inventory checkbox selection. It is repeatable,
includes successful work in partial or linked executions, and refuses an empty
copied population. The server freezes copied paths under current-task admission;
the browser supplies no paths. Scanning may create a new row for a formerly
unrecorded copy, so copied-scope outcome admission binds normalized path,
location and mode and establishes a one-to-one path/row identity. Selected-scope
ordinary operations retain their exact selected-row membership. Neither scope
can accept foreign or conflicting subjects.
An identity/revision-admitted original execution summary with an explicitly
empty copied population disables the copied action with guidance to select files
for current-state Verify. Unknown facts preserve server admission; they do not
mean empty and trigger no readiness read or polling. Later inventory work does
not rewrite this original-execution fact.

One latest ordinary result generation covers both start scopes. Each bounded
window is indexed once; detail retains generation and row identity checks.
Terminal normalization repairs a live Gap and retains outcomes completed before
pause, including a truthful empty result. Ledger state stays separate from
ordinary outcomes; baselined is not verified. A scan supplies its own provenance
and may supersede execution-relative evidence. An ordinary outcome supplies the
primary row state only for the current session or its displayed scan request.
A newer successful publication shows current ledger state while retaining prior
activity results separately in Details; a pending or failed Refresh preserves
the prior publication. View and selection revisions do not change that provenance.
There is no separate manual
result slot, readiness read or first-attempt claim.

Plan/Verify navigation retains pane state while retiring pending reads from the
pane being left. Current ordinary controls address only their current session;
returning to Plan preserves its focused item, selection, follow and viewport.
Returning to Plan refreshes current evidence even when the original
execution revision is unchanged. Original execution outcomes remain retained.
Refresh retains its complete explicit scan scope and current activity request,
including recovery from a displayed prior publication. It needs no exact-
verification-forfeiture confirmation because that one-shot feature is retired.
Rebaseline consent and ordinary revision/admission fences remain unchanged.

One existing view revision fences selection, windows and details. A stale request
or revision changes nothing; selection changes advance the revision. Selection
requires a current released, clean publication and cannot race admission or a
pending visibility effect. Replacements retain only surviving exact file row IDs and leave new rows
unselected. They also deselect files acknowledged as missing, as a scan's first view
does; one restored or found again later stays unselected. Replacements retain surviving exact highlighted node identities,
anchor and focus within the same location, and invalidate prior gestures through
advancing revisions. Removed identities are pruned. A retained focus suppressed
by the current filter/collapse has no visible index and shows no stale details.
Compact prefixes of complete selected membership and matching selectable/selected
files provide constant-time per-row tri-state; hidden counts are computed at selection/view changes, not on
each window read. Mode eligibility remains workflow-owned and no integrity
operation starts through this selection API.
Repeated windows
reuse these values and serialize only the requested slice; current detail uses
one exact ledger row read for domain subjects. Its separate revisioned snapshot
supplies complete scan-time paths and warning diagnostics for rowless folders
and notices without ledger or filesystem access. The browser never derives their
full paths from compact labels. Window checksums start from the published
attestation. Active integrity windows refresh stored evidence in one batch,
matching ledger, location, row and path. If a restore retires the ledger,
the view retains its last valid window of checksums and uses the original
publication for other rows. The nullable lowercase digest uses an eight
character prefix with the full value in a tooltip. Presence/freshness changes
do not erase that evidence or trigger per-row reads or hashing. View updates
stage replacement sequence values before
advancing their revision. Open, update, window, detail and same-task Refresh are
available through the production bridge. The desktop read renderer is
implemented, including whole/selected Refresh and missing-item visibility
controls. A new released scan stages a complete replacement, preserving
search, facets, sort and surviving collapsed nodes while advancing the existing
view revision. Failed construction preserves the prior publication, which stays
readable during a new scan. Its request identity remains distinct from the
task's current scan request. Incomplete scan evidence does not veto a complete
ledger projection. History belongs to `HISTORY.md` and pages in the database.

Visibility gestures act on complete missing-row domain membership, regardless of
search, facets, collapse or the loaded window. A current released publication
and exact revision are required. The response retains bounded actual conditional
outcomes before rebuilding; failure leaves prior reads available but marks their
publication dirty, excluding another visibility effect until whole replacement
succeeds. Rebuilds preserve concurrent view gestures and advance the view revision.
Visibility changes introduce no ordinary-integrity overlay; selection remains
the separate revisioned presentation state described above.

## Storage table

The flat Storage view shares the table and visible window bounds. Keep
the folder census and one focused listing separate. Entering a folder
reads its direct files and uses snapshot rows for child folders. Sorting,
scrolling and returning from Browse home reuse that listing. A changed
count, byte sum or child folder set can reveal drift. Matching aggregates
do not prove freshness. A failed listing retains totals, crumbs, chart
and snapshot children. Retry rereads only the focused listing under the
current view revision. Never substitute another folder's files.

Name groups folders first. Size mixes files and folder subtree totals
using estimated allocation by name. Keep Size numeric. Show logical
length and any measured share in the tooltip. Use the focused folder's
by-name estimate for each row share, even when the chart covers more.
Contents ranks folders by the sum of descendant file and folder counts.
Missing values follow known ones in either direction. Ties use folded then
original name. Past the [listing limit](DEFENSE.md#13-stage-6-scalar-and-retention-walls) keep
descending size order and show a summary for omitted files. The summary
has no filesystem actions. Drive figures stay outside the folder rows.

### Storage icicle

The [icicle](DESKTOP_UI.md#storage-review) uses the folder census alone.
`StorageReview` caches its layout until focus changes. Sorting the table
does not move blocks. Try the grandparent, then the parent, stopping at
the scan root. Use the first partition that includes the open folder.
If neither does, partition the open folder itself. Keep up to two real
ancestors on the left and compact links to the largest measured siblings
below. Take up to one level's limit of positive sizes from the parent's
child range without the percentage cutoff. These links have no byte
shares. Zero or unknown totals give no proportional server blocks.
The page adds the chart root block. Row highlights follow only direct
children of the open folder and their branches.

When the chart starts at a drive root, subtract [scanned space](WORKFLOWS.md#disk-usage)
from usage for other used space and usage from capacity for free space.
Missing inputs or negative results leave that component unknown. When
the split is consistent, divide the available height between the folder
plot, other used and free space in proportion to corrected scanned, other
used and free bytes, with a 44 px minimum for each visible part. Folding
leaves each space control at that minimum and gives the plot the rest.
Within the plot keep the by-name partition and labels even when hard links
change the scanned estimate. Without a consistent split, use the full
height for the folder plot. At the drive root, keep known drive figures
in the table header and explain an unavailable split in the
[page status](DESKTOP_UI.md#storage-review) even when the chart is collapsed.
Entering a folder
scopes that header to the folder.

Tune `CHART_LEVELS` and `CHART_FOLDERS_PER_LEVEL` together in
[storage_review.py](../namisync/interfaces/web/storage_review.py).
At each level, consider children of the folders drawn at the previous
level, starting with the chart root. Keep the largest eligible folders across
that whole level. Each must reach 2% of the chart root. Break ties by folded
name, original name and parent position. At most 50 disjoint subtrees
can qualify at once. Visit only the [child ranges](WORKFLOWS.md#disk-usage)
of the drawn parents, including unread children below the threshold.

Each parent with drawn children gets one neutral **Other** block for any
bytes left after those children, including direct files and omitted folders.
A branch ends when it has no drawn children. Unknown sizes contribute no invented bytes.
Unread flags distinguish incomplete totals. At most one remainder for
the chart root and one per drawn parent before the last level brings the
default layout to at most 36 blocks, plus up to five compact links. Keep the worst case within the
[bridge limit](BRIDGE.md#browse-values) when tuning.

## Search, filters, sorting, and follow

Plan and inventory search use backend literal case-folded projection display matching. Inventory retains full relative-path matching even though its wire labels are basenames. They have no regex, trimming, normalization, marker decoding, or path authority. The helper admits at most the 65,536-byte ingress limit; actual bridge query capacity is smaller when JSON overhead is included. The Plan renderer's fixed 150 ms trailing debounce keeps the field editable during an in-flight view refresh; only the latest newer query is retained for sequential dispatch after the current receipt. Client-side search is incorrect because the client owns only a window.

Filtering/collapse determine visible rows; the Plan Status rollups and effective execution selection retain their complete-plan meaning. The Plan header and filtered folder checkbox states report the active search/filter scope so their visible state agrees with their gesture; collapse does not narrow it. Empty ancestors disappear from the visible sequence rather than leaving a skeletal tree. Acknowledged inventory rows are excluded as direct matches by default but remain available through their facet; an acknowledged folder can remain as structural context for matching descendants. Counts make the hidden population visible. Acknowledgment changes the visible sequence and refetches its window, but does not rewrite inventory rollup truth.

New Plan views and explicit reset use ascending canonical path-key order. A user may choose filename, size, or mtime ascending or descending; descending path-key, omitted/toggle direction, unknown columns, and inferred direction refuse. Sort immediate siblings by casefolded raw basename, raw byte size or nanosecond mtime, never formatted labels. Size sorting keeps file-path rows before folders in both directions; values reverse within each group, with unavailable values last within that group. Prior-location and notice structures follow those groups. Filename/mtime sorting retains its existing unavailable-last semantics. Canonical path-key/node-id order breaks ties. Directories use only their own reviewed mtime, never a descendant timestamp.

Folder sizes are static sums of the plan's retained displayed file facts in its destination-oriented hierarchy. Count each canonical file path once, not each operation member; identical duplicate facts contribute once, conflicting sizes contribute no claimed bytes and mark the total partial. Removals use their displayed target-file size. Moves contribute at their destination, never again through prior-location annotations. Reuse child totals without counting a nested folder and its descendants twice. Unknown or blocked facts and incomplete/scoped plan scans mark the total partial; known blocked-file sizes still contribute. Directory facts themselves contribute no file bytes; empty directories have size zero. Selection, filters, collapse and the 256-row window never narrow these totals. Selected required bytes remain the separate execution estimate.

Accumulate exact Python integers in one reverse parent pass; before publishing a row, a total above MAX_SIGNED_64 becomes null with an explicit overflow note. Overflow remains visible in every containing folder; unaffected siblings retain their own totals. This approved display policy leaves the signed-64 bridge contract and execution admission unchanged. Null totals sort as unavailable inside the folder group, not as zero.

The aggregation cost is linear in retained operation memberships plus path-tree
nodes: visit each direct fact once, then add each child total to its parent
once. The finite regression witness
`test_plan_review_fixture_folder_sizes_match_independent_path_facts_and_survive_selection`
uses the existing 100,000-operation/120,000-projection-row fixture, including its
32-layer hierarchy. An independent destination-path-prefix oracle checks all
folder totals and a selection overlay checks unchanged values. Its elapsed
console output includes fixture construction and is diagnostic only, not a
latency gate. Rerun on changes to fact precedence, grouping, aggregation or
selection overlays; prior benchmark receipts do not certify the new totals.

Inventory keeps complete rollups for the root and every folder, including a
file row that has descendants. Each row contributes once to the totals, even
when hidden. A window derives each leaf's rollup from its published snapshot
using the same counts, byte sum, overflow and partial rules as the folders.
It reads no other row or location for that calculation. Notices share one
empty rollup. Callers read `InventoryProjectionNode.rollup` as before.
Its constructor field is now `stored_rollup`, with `None` for a derived leaf.
For summaries and window rows, `inventory_rollup_wire` copies the scalar
fields directly into a fresh dictionary in declaration order. Only the byte
sum changes representation, to a decimal string when present.

Sort is process-live view state, never durable preference; it preserves tree identity, selection, recursive action scope, execution order, rollups, and domain truth. A rebuild derives the retained chosen sort from the new immutable projection and publishes its permutation, indexes, and revisions atomically; a failed rebuild preserves the previous complete view, and window reads perform no I/O to discover sort keys. Inventory projection sorting and its desktop read consumer are implemented. Inventory raw own-object sort keys remain distinct from complete folder byte rollups. Synthetic ancestors have no own size or mtime; real directories use only their observed values. Warnings retain an attachment-order tail and never affect domain rollups or scope.

Follow resolves the active Plan operation or ordinary Inventory integrity item to the nearest
visible ancestor-or-self under the current collapse, filter, search, sort and
revision. Between items, Plan follows the latest settled execution operation,
including a no-op. Linked Verify and ordinary Inventory integrity use the latest
settled integrity item in their respective lookup namespaces. These cursors come
from reliable outcomes, so they advance even when no active-item progress is
published. Automatic Follow uses the 500 ms read / 250 ms local-paint cadence
above in both tables, including linked Verify.
Nothing visible means no target. Automatic Follow is restricted to unfiltered,
search-free canonical order.
User scroll-away or changing sort/search/filter disables it until explicit enable;
returning to canonical alone does not resume it. One-shot Go to the current item
remains available in other views without enabling follow. DESKTOP_UI owns the
floating controls and override behavior.
For Plan, an exact operation already present in the current session/view/highlight
window supplies its visible index directly. Follow scrolls to that row without
another anchor/window lookup, retaining up to four preceding rows where the
loaded window permits. This shortcut does not infer collapsed ancestors or node
identities. Missing targets retain authoritative anchor lookup and its existing
request-ownership rules. Automatic landings yield to foreground reads and user travel.
Explicit Go still retires competing Follow demand, without canceling highlight
or selection work. Hidden Settings admits no Follow landing.
During ordinary baseline, verify and rebaseline, compatible Inventory windows
retain overlapping rows whose complete structural facts are unchanged. Changed
row facts rebuild that row; changed integrity presentation refreshes its cell.
Reuse is scoped to the same review, publication, active session, view/highlight
revision and total. Generic tree users retain the default rebuild behavior.
The current window owns its row and checkbox-control retention through the
common successful commit path, including direct viewport commits. There is no
off-window row cache; the window limit remains unchanged. Automatic Inventory
Follow can use an exact file already in the confirmed current session, location,
view and highlight window. Explicit Inventory Go retains its existing anchor
lookup and cache rules. Off-window and collapsed targets still resolve through the backend;
cached authoritative anchors can land locally while their identity remains valid.
The shared cadence coalesces independent overlay refresh demand, including exact
highlighted details that a Follow window alone cannot satisfy.
Every ten seconds the visible active review checks for a window that has
not been replaced, even if newer progress kept overtaking its refreshes.
This read can patch only matching checksums and provenance. It drops a
reply if the publication, session, view or window changed. Open detail
refreshes independently so Follow can keep moving. Sync uses its focused
item's index and rechecks the node identity in the one-row response.
Passive local landings in both tables stay within loaded viewport coverage when
the window can fill the viewport, avoiding an incidental edge refill. Short
windows retain normal coverage requests; user scrolling is unchanged.
Both detail panels reuse their current fact nodes and skip unchanged text writes,
while reevaluating every displayed fact. No off-window detail cache is retained.
[PERFORMANCE](PERFORMANCE.md#inventory-follow-allocation-investigation--2026-11-08)
retains the earlier uncoalesced shortcut's read-amplification investigation.
Manual scroll-away still disables Follow while a pending view/selection change,
inventory action, loading or Close blocks row interaction. That notification does
not authorize active-row changes or other blocked gestures.

Reuse `PlanProjection.operation_node_id_by_id` and existing visible-anchor
resolution for off-window operations; the browser must not derive node IDs or
retain a full mapping. The read-only active-operation variant of `get_plan_anchor`
is bound to the current task/session and view revision for execution and post-copy
verification. Inventory uses its projection's row index and the same ancestor
walk, bound to the current ordinary baseline/verify/rebaseline session, location,
frozen scope and view revision. Copied scope uses workflow-owned pure admission;
lookup never changes scope associations or reads the ledger. A scan-created row
absent from the displayed projection has no target. Plan keeps its terminal
execution cursor. With Follow enabled, ordinary Inventory integrity can land on
its last settled row at terminal while the same session and view own the pane.
The terminal record retires explicit integrity Go and linked Verify navigation.
Linked Verify changes to the Inventory publication on release. Existing Plan node-anchor callers are unchanged;
BRIDGE owns the exact read-only requests.

One app-local Follow transaction uses the shared table reader for anchor and
bounded window lookup. Each domain supplies identity and adoption rules. An
automatic jump requires the same current target through adoption. A skipped
or obsolete jump has no successor. A new progress update, pause or terminal
transition offers the latest target subject to the same checks. Explicit Go
keeps the target chosen by the user. Evidence reads proceed independently.
Pane, session, view, gap and user-intent changes retire the exact request. Plan and
Inventory share one active-row rule: the active row is a node that only the
user's input in the table, a painted keyboard reply and a view change's anchor
change. A scroll, resize, Follow or window commit, passive or not, only
re-marks that node's rendered row or unmarks it. A rendered active row stays
marked, in view or not. While that row is outside the loaded window the table
retains the active node identity and keyboard position, removing only
`aria-activedescendant` until the row renders again. It never chooses a
replacement, so Refresh selected keeps its node target through them.
Focusing the tree never reveals the active row, moves the viewport or
overrides Follow. Explicit Up/Down navigation starts from the retained row,
also after a manual scroll; Home/End name the first/last row. Each names its target
for the app's lookup to page in. Enter, ArrowRight/Left and
the context-menu key reveal an off-window active row, paging it in, before
acting on it. Space can page in the row to check its checkbox. Only an
enabled checkbox warrants revealing the row and overriding Follow.
Clear identity only when authoritative current-view evidence establishes disappearance,
including filter/search/collapse/deletion, not because a bounded window omits it.
Collapsing an active row's parent therefore clears that row and its Refresh
selected target; expanding the parent does not restore the former active identity.
Inventory's window reads nominate the active node; Plan's one window reader
(`readPlanWindow`; only the keyboard row lookup, which reads row identity,
reads directly), reading a view revision its review window does not have,
also reads the active node's anchor (`get_plan_anchor`) and hands the table the
same anchor fields. A reread of the same plan anchors the node it carries in
any view. A window of
another view that does not anchor the active node leaves its place unknown:
no row is marked and travel starts from the first fully visible row, and the
node stays active, marked again when a window renders its row. The table
acts on the row at the active index only when that row holds the active node.
A reopened review keeps its active row, and so does a reread of the same plan
or inventory (a run's end, Reload view, recovery), with its scroll position.
Follow and Go never retarget highlighting, checkbox selection, detail or keyboard
focus.

## Bounded work and focused measurement

Plan scroll-read settlement is separate from response adoption: rejected or
retired responses release only their matching renderer request. An unchanged
failed viewport does not retry automatically; a changed viewport or navigation
re-entry can request its rows again without replacing the accepted window first.
Restoring the same focused row preserves scroll, while explicit movement to a
different keyboard target retains reveal behavior.

Windowing must bound repeated query, decode, allocation, and serialization work, not merely response size. The Plan adapter retains one complete immutable projection and applies selection as a rollup overlay without rebuilding its tree, notices, raw sort facts, or unrelated view state. Inventory windows reuse a cached visible sequence; exact current-detail reads do not reread the location. Scale-sensitive changes need a focused profile, scaling axis, predeclared criterion, artifact, and rerun trigger under `DEFENSE.md` §7. No numeric presentation budget is invented here.

The retained M1 support target for applicable plan, inventory, and standalone integrity populations is 120,000 rows. It defines the supported target, not a claim about behavior at 120,001 and not a complete-object-byte reservation. Independently enforced population/request limits remain owned by their runtime components and `DEFENSE.md`; a presentation view must surface a truthful refusal rather than publish partial authority when its own admitted population cannot be represented safely.

Focused checks must catch the failures that small fixtures conceal: scope-qualified node ids, stable duplicate operation/warning identities, no path arithmetic in presentation, literal hostile display search, server-side scoped folder/header selection across filtered/windows and collapsed folders, stale-view/selection refusal, no quadratic expansion over sibling roots, bounded visible-range work, and causal projection rebuild after terminal changes. Historical benchmark rows and fixed completion gates are in `obsolete/M1_BRIDGE.md`; they are provenance, not a substitute for a newly predeclared measurement contract.

## Implemented Plan and accepted future outcomes

The implemented Plan review surface lets users inspect a complete stable view of immutable review facts, inert notices, current server-owned selection and destructive intent without letting stale UI actions acquire authority. It preserves prior-path ancestry and paired move annotations, while operation groups remain non-folder membership containers. Its renderer retains only the current `1..256` row window and uses exact 24 px rows and matching virtual spacers. The inventory renderer retains the same bounded window with an explicit 24 px invocation of the generic `data_table.js` foundation, which has no default height. Its Refresh and visibility controls pass server-owned node identities, never visible-row or browser-derived path scope. Refresh selected retains the active file or folder's node target across passive off-window publication; accepted arrow navigation updates highlighting and reads current item details, including a bounded off-window row lookup when needed. Actual removal from the current view clears the target and disables the action. Item-card visibility actions retain the card's displayed row independently.

Both review summaries expose `matched_item_count`, cached during the existing
query-scope pass independently of folding and windowing. Plan counts direct
operations (including mkdir) and notices matching search/filter, using
`filter_counts.all` as its total; ordinary structural/prior context is excluded.
Inventory counts matching domain rows and notices; its total is domain rows plus
notices, including acknowledged rows. All's normal visibility excludes those
acknowledged rows, while an explicit acknowledged filter includes them.

The Plan summary displays workflow-derived selected/eligible counts, selected
required bytes, and planning issues (preflight refusals plus scan notices).
The short task-tab digest uses selected operations, not scanned items; zero
selected items does not make a nonempty plan empty. Each row exposes its
server-provided risk alongside its reason or notice. `filter_counts` is a complete-plan facet mapping `all` plus every
canonical Plan filter (`PLAN_FILTERS` in `plan_review.py`) to direct-row counts. It is independent of search, active filters, collapse, sorting, and
the loaded window. Container rollups, prior-path context, and other structural
rows are excluded; unsupported blocked operations count as `unsupported`, other
blocked operations as `blocked`. Immutable plans contain no execution errors,
so `error` is zero. `all` is
the sum of the mutually exclusive operation and notice categories; `recall`
overlaps them, also counts observed directory rows and is not added to it. Filtering
and windowing cannot redefine these summary facts. All is active when no
category filter is active; clicking it clears category filters without changing
search, sort, or selection. Activating any other filter deactivates All. The
shared Filter menu exposes every canonical category independently, including
zero counts. Selecting a category adds/removes only its canonical key; there are
no aggregate group toggles. The trigger shows matching/total items and is accented
only with active categories. Plan's total reuses its complete-plan All counter.
Inventory reuses the menu with its `INVENTORY_FILTERS` facets and authoritative
rollup/notice counts; those categories overlap and must not be summed. Inventory's
total is domain rows plus notices, including acknowledged rows. Its All item
shows that total minus acknowledged rows, clears category settings and retains
default acknowledged-row hiding. Menu interaction changes no selection,
effect scope or server query semantics. Search keeps its 150 ms trailing debounce;
Enter or the inset search button submits immediately with a shared 150 ms guard
against repeated manual gestures. Pending refreshes retain the newest query.
The browser formats those exact decimal byte facts into binary display units
with two fixed decimal places, retaining trailing zeros; values below 1 KiB use
exact integer bytes. Integer rounding may promote a
label to the next unit, without feeding labels back into size sorting. Plan header gestures cycle a
chosen sibling sort from ascending to descending to canonical path order;
switching headers begins ascending, and the backend remains the sole sort owner.
DESKTOP_UI owns the blocking confirmation interaction and BRIDGE owns exact
request/revision admission and recovery.

Every successfully built, unexecuted plan reports neutral **Plan ready**, not
executable readiness. Execute independently requires preflight readiness and a
nonempty executable selection. Review preflight judges file and folder facts
from the scans and refreshes only roots, free space and trash. Execution freshly
checks all selected operations, so a change detected after the scans can refuse
execution before target effects. A strictly empty plan says **Plan is empty**;
a nonempty plan with no search/filter matches says **No items match this view.**
Neither navigation nor these labels change execution eligibility or selection.

Recall availability is a separate scan-time fact, independent of action reason,
blocked status and selection. Workflow projections retain positive visible
`RECALL_ON_DATA_ACCESS` evidence for ordinary and unsupported rows, including
actual observed directories. Synthetic ancestors do not inherit the fact, and
missing inventory rows never present old availability as current. The server's
overlapping `recall` filter keeps parent context without changing operation
eligibility. Its item count differs from the bridge's file-only scan aggregate;
the latter is fixed across view gestures and is not an execution download estimate.
Plan and Inventory expose this fact through plain cloud row indicators and
the **Remote files** filter. Aggregate status-panel placement remains deferred.

The planning page distinguishes execution preflight refusal, an invalid
execution commitment and another unrun refusal. It explains each closed
preflight code using fixed actionable wording and guides the user to resolve
the issue and use **Plan again**. The existing retained execution summary
preserves that diagnosis after terminal release and navigation. A refusal
after admission keeps selection committed; the page never implies that
the old plan can be edited or executed again. A refused reviewed plan rejected
before admission keeps its existing reviewing state. BRIDGE owns the bounded
origin/code disclosure and exact lifecycle relationships.

## Focused scale acceptance

The inventory projection criterion retains the reference profile and sampling
in [PERFORMANCE](PERFORMANCE.md#reference-profile-and-collection). The
[ledger](PERFORMANCE.md#inventory-evidence--2026-12-31) and
[rollup](PERFORMANCE.md#inventory-rollups--2026-12-31) renewals passed
on their recorded profile and gating sources. Changed dependencies require
renewed evidence. The runtime population target alone does not close this gate.

| Behavior | Retained criterion |
| --- | --- |
| Cold base / information-heavy inventory projection | 3 s / 6 s maximum |

The former Plan/UI click, receipt, projection, view, selection and scoped
process-memory numbers, including inventory representation memory, are
advisory historical comparison points under [DEFENSE §7](DEFENSE.md#7-quantitative-evidence-and-measurement-authority).
Selected Plan/UI cases are available as optional observations in
[PERFORMANCE](PERFORMANCE.md#selected-plan-and-execution-ui-observations);
the inventory memory number remains historical without a current selected
driver.
Fixture/action correctness, actual 120,000/240,000-row populations, bounded
work and counted scaling remain required where owned by tests and runtime
contracts. No deterministic object-graph wall or six-entry cache topology is
introduced by the old memory figures.

## Measurement methods

[PERFORMANCE](PERFORMANCE.md) owns the selected Plan, receipt and execution UI
methods, provenance and historical results. Their timing and empirical
representation-memory observations are optional; the inventory projection
criterion above and separate release, custody and settlement gates remain.

### Current Plan projection implementation

Projection construction uses private slotted row drafts, streams warning rows,
and releases completed tree/index intermediates before materialization. Move
peers are assigned before final nodes are built; consumed drafts are released
before publication. Operation-tree rows compute their basename and filename
sort key once. Equal display/key strings share that immutable object. Member
rows reuse the parent's filename key while retaining their own action labels.
The target tree folds each operation's destination spelling and reuses an
assignment's target key only on exact key equality. The temporary lookup
lasts through member generation. Prior move paths keep their own keys.
Raw casefold values and original path spelling are unchanged. No sharing
lookup survives publication. Source nodes remain stable across display sorts.
Real sorts produce
compact source-position permutations and inverse ranks, preserving exact sibling
comparison and subtree contiguity without cloning projection nodes or identity
maps. PlanReviewState validates structure on acquisition and
retains only canonical and current orders. Search, filters and collapse reuse the
current order; reset can reuse canonical order.
Real sorts derive siblings from canonical order, stable-sort available raw
primary values and append unavailable siblings in their canonical tie order.
Internally generated orders use trusted publication; public construction still
validates malformed topology and permutations. No extra per-sort cache is kept.
Selection updates check operation membership and availability, then reuse
nodes whose selected count, state and exclusion reason all match. The new
projection shares both immutable indexes. The rebound visible sequence
uses the projection's position index directly.
Selection-only updates rebind orders to the new projection under the owner's
structural/key guarantee, so old
projection nodes are not kept alive by cached order references. Fresh acquisition
owns new orders even for an equal request ID; no in-place full replacement route
is exposed. Public malformed structure/order
rejection remains intact; trusted derivation reuses already validated inputs.

Changed-view matching retains each direct match and its parent chain, stopping
at an already retained ancestor. Visibility and accessibility metadata are then
derived from retained positions rather than repeated complete-array passes.
Empty, unfiltered search retains all rows without reading display text. Nonempty
search still uses literal Unicode casefolded
substring semantics: only a query that remains non-ASCII after casefolding can
skip ASCII displays; lowercase ASCII displays need no folded copy. Plan filters
use a private immutable positional 0/1 byte mask aligned with the source
projection. Public node-ID filters retain validation and weighted counts,
including matches hidden by collapse. These changes introduce no persistent
folded-text search cache.

Visible state retains compact source positions, inverse visible indexes and
sibling ordinals, plus retained direct-child counts. Counts are computed after
matching/ancestor retention and before collapse, preserving collapsed-parent
expandability. Each requested row derives its parent through the source-parent
inverse, its first child through the next global visible entry, its sibling size
through its parent's count, and expanded state through its retained-child count
and collapse state. Lookahead may read one entry beyond the 256-row window;
it never scans an entire sibling set. Ordinals and inverse indexes remain global
to keep arbitrary windows and deepest-visible-ancestor lookup bounded. Compact
values own immutable bytes, not read-only aliases of mutable buffers.
Plan, Inventory and Compare pack exact nonnegative integers in bulk.
Each value occupies 1, 2, 4 or 8 little-endian bytes according to the
maximum, including when the input itself is a byte sequence. Iteration
uses a transient typed view on Windows. Individual lookups and slices
keep their existing index and tuple semantics.

For a validated N-row structure retaining R rows and exposing V rows, filtered
or nonempty search examines at most N candidates, visits each retained ancestor
once, orders R positions, and derives metadata over V rows: O(N + R log R + V)
work excluding text lengths. Compact inverse/count populations and the Plan mask
add linear source-index storage; public filter-map validation retains its own
costs. Empty search skips display reads; all-retained derivation walks the cached
order, suppressing collapsed descendants. Creating fresh dense inverse/count
buffers also has a source-population cost.
Public structure validation and real sorting remain separate costs. Window reads
use O(limit) work and anchor resolution O(depth), independent of sibling width.
Named access/reference tests witness these distinctions; timing does not prove
complexity.

The execution receipt path may reuse a workflow-derived selection only for the
exact checked plan and user-intent snapshot. Its construction-owned structural
cache retains references to the immutable plan, selected and deselected sets,
one operation-id-to-existing-operation index, and a scalar selected-byte bound;
it introduces no copied operation graph. The 100,000-operation receipt fixture
populates that index and selected set; its pristine deselection set is empty.
The separate projection memory case does not construct this execution cache.
