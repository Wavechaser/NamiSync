# Scanner Module

Status: M0 walking and exact-path scanning plus M1 Stage 5.5 recursive subtree
scanning are implemented. Stage 6's pre-model plan-source admission is active
for workflow-supplied scans. Incremental and network-aware sources remain
later implementations of the same contract.

## Purpose

The scanner observes one filesystem root and returns a deterministic,
reviewable metadata snapshot. It never plans changes, writes inventory, hashes
ordinary file content, follows policy beyond scan ignores, or decides whether a
warning is executable. It implements `ChangeSource` and imports only core.

## Contract

The sync and Inventory contract below is separate from the
[disk usage walk](#disk-usage-walk).

```python
scan(
    root: Root,
    ignores: IgnoreSet,
    ctx: RunContext,
    scope: ScanScope | None = None,
    *,
    trusted_anchor: str | None = None,
    population_admission: ScanPopulationAdmission | None = None,
) -> ScanResult
```

The one optional structural population admission is workflow-owned; ordinary
scanner callers may omit it. Planning supplies an exact counter-free
`PlanReviewProducerAdmission`, while inventory supplies its independent private
gate through the same `ScanPopulationAdmission` protocol. Either owner checks
the combined file/directory/unsupported population and the warning population
independently before each first-excess append, including an offline warning.
Workflow then validates and adopts the exact immutable `ScanResult` once and
charges only the shallow slots that its final artifact retains.
A first excess raises the owning typed signal and no partial `ScanResult` is
published. Scanner does not authenticate the owning signal or receive the
plan's cumulative retained-budget capability.

This admission closes the planning-source owner boundary. Scanner admission
enforces its own bounded source population and does not reinterpret the
count/request walls owned by `DEFENSE.md`; construction and presentation
retention remain separate concerns.

## Implemented M0 Surface

Recall advisories use the visible `RECALL_ON_DATA_ACCESS` bit (`0x00400000`)
independently of placeholder refusal classification. Ordinary records retain
their existing raw metadata. Unsupported observations now retain known kind,
attributes and usable file size from the same no-follow stat in every scope;
an unavailable stat contributes no invented attributes or size. Unsupported
directories retain attributes but no file-size contribution. A missing or
unrepresentable size remains unknown rather than zero. These advisory facts
add no probe or content read and do not change refusal, traversal or completeness.
Absence of positive recall evidence does not establish local availability.

`namisync.modules.scanner` provides the module-level `scan()` entry point and
an injectable `WalkingScanner`. Its native backend uses metadata-only Windows
enumeration and volume capability observation; tests replace that backend to
fault disappearing entries, permission errors, placeholder attributes,
identity cycles, case collisions, coarse filesystems, and partial enumeration
without opening file content.

The native backend delegates current-anchor discovery, native volume facts,
configured-root-chain admission, and no-follow stat classification to core.
Scanner still owns capability interpretation, scan warning vocabulary, probe
timing, traversal, and the exact FULL folder-mount exception.

The Sync walk starts with non-following directory-entry metadata. On a
stable-identity volume, a missing or zero inode triggers the backend's
`lstat` on that exact path. This read serves two purposes. It recovers the
file ID for move detection and refreshes metadata such as size and link
count. Use the whole result. A [hard-link name](PERFORMANCE.md#disk-usage-study)
can still list its old size after a write through another name has closed.
If Python starts returning IDs in Windows listings, recheck freshness
before relying on that change. An ID alone does not establish current size.
The native hard-link test in `tests/scanner/test_scanner.py` covers this case.

`ScanScope` has three explicit shapes. `FULL` retains the location root plus
every reachable directory, subject to the [root metadata rule](#walking-rules).
`PATHS` performs only named-path stats and never
recurses. It records each path as the volume spells it; a short (8.3) name keeps the
requested spelling. `SUBTREES` recursively walks canonical roots and may carry additional
exact paths outside those roots. Mixed scopes minimize overlapping roots by
path-segment ancestry, remove covered exact paths, and become `FULL` when the
location root is selected. Core normalization walks canonical parent keys, so
many sibling roots do not create a quadratic admission-time scan before the
dispatcher starts work.

Full and subtree recursion use the same parameterized walk over an absolute
start plus its location-relative prefix. This keeps nested records keyed as
`PHOTOS\2024\IMG.JPG`, not relative to the nested start. One visited-directory
identity set spans all roots in a scan. The exact-path branch remains separate
and retains its existing named-subject completeness rules.

The result contains the lexically normalized, admitted root, `VolumeId` plus
corroborating `VolumeEvidence`, `CapabilityProfile`, `FileRecord` values, every
walked directory as `DirRecord`, typed `UnsupportedRecord` values, warnings, and
`complete`. Unsupported records live in their own collection so planner and
inventory consumers must handle them explicitly; warning text is not their
state.

Results are sorted by normalized relative key with a deterministic tie-breaker.
The scanner returns partial observations instead of raising for ordinary access
failures. Fatal root/volume errors are typed and still produce a session result.
Raw directory-entry names are validated before canonical sorting, ignore
matching, metadata access, or record construction. A name that the filesystem
can expose but the root-relative path contract cannot represent is skipped,
reported as `PATH_UNREPRESENTABLE` with an escaped display spelling and nearest
valid parent, and makes the scan incomplete; safe siblings remain reviewable.
It gets no unsupported record, because the record cannot hold its path.
Valid Unicode filenames are retained byte-for-code-point as observed. Scanner
does not normalize NFC/NFD spelling; planner may annotate a one-to-one
canonically equivalent source/target pair without changing either name.
`ScanWarning` also prevents malformed optional exception detail from blocking
otherwise valid inventory observations: it omits that entire detail to the
existing empty string, retaining the warning code and valid parent path. This
does not remove a warning or make an incomplete scan complete. Already escaped
display spellings remain unchanged. Valid-Unicode detail is retained unchanged
through 1,024 UTF-8 bytes; a larger complete value is omitted rather than
truncated.

`WalkingScanner.scan()` freshly re-admits the exact root, canonical scope, and
bounded trusted anchor before its first backend call. Every backend
`VolumeSnapshot` is an exact typed value whose identity, evidence, and
capability fields are revalidated before anchor or filesystem policy consumes
them, including the second binding probe. Workflow consumers independently
adopt each returned exact `ScanResult` once, require its root and scope to match
the request, and share that immutable identity with first-party read-only
consumers. Inventory performs the same adoption before ledger registration;
later recorder validation uses the shared nonconstructing exact-shape check.

## Walking Rules

1. Lexically normalize the root without following links, then no-follow reject
   a file, placeholder, junction, symlink, or other reparse component below the
   trusted native volume root (or inventory's reviewed mount). The anchor itself
   is the trust boundary: a FULL root may carry its folder-mount reparse tag only
   when the resolved root, reviewed/current anchor, and volume-evidence mount
   agree exactly. No configured-root-chain component, exact scoped start, or
   enumerated descendant inherits that exception.
2. Resolve volume/capability evidence once for the scan, then revalidate the
   trusted anchor, full volume identity, and lexical root before enumeration. An
   authorized folder-mount root is first classified without following and then
   metadata-statted through the mount so its root record and visited identity
   describe the mounted volume rather than the host reparse entry.
   If the admitted root, reviewed anchor and observed volume mount agree
   and a FAT, FAT32 or exFAT root reports zero Windows creation and
   last-write times, omit only its directory record. Enumerate normally
   on either side. The scan retains its root and volume evidence. No
   descendant or ordinary folder used as a root shares this exception.
3. Enumerate entries without following reparse points by default. On an
   empty drive-letter root, Windows can return `ERROR_FILE_NOT_FOUND` for
   the initial wildcard search. The native listing shared by location
   probes, scans and the prior-run temp sweep accepts that result only
   after a fresh no-follow check confirms an ordinary root directory.
   A missing path, a child directory failure or a later read error still
   fails the listing.
4. Apply location ignores before descending into an ignored subtree.
5. Check `ctx.checkpoint()` between entries/directories. One blocked Windows
   call, such as a sleeping disk's spin-up, cannot be interrupted, so a stop waits
   for it.
6. Record size, mtime, stable identity when supported, link count, and
   `MetadataSnapshot(attributes, created_ns)`. Every `DirRecord` carries the
   same metadata shape plus optional identity. The scanner never enumerates
   ADS and receives no preservation policy.
7. Track visited directory identity across every recursive root so junctions,
   cross-root aliases, and mount loops terminate.
8. Classify exposed cloud/offline placeholders from attributes/reparse tags.
   Metadata observation does not deliberately read file contents; hidden cloud
   markers can prevent this classifier from recognizing a placeholder.
9. Revalidate the trusted anchor, full volume identity, and lexical root before
   returning. If they changed, discard the accumulated observations rather
   than attribute them to the original root.
10. Record access/type/collision/hardlink warnings and set `complete=False` for
   any uncertainty that could make one side appear absent.
11. Reject Windows-ambiguous suffixes, device spellings, stream qualifiers,
    traversal, NUL, and unpaired surrogates at the path boundary. Diagnostic
    text escapes hostile code units rather than inserting them into path-bearing
    records, serialized plans, or terminal output.

### Cloud availability and hydration boundary

The native scanner enumerates with `os.scandir` and observes metadata with
`os.stat(..., follow_symlinks=False)` and directory-entry metadata. The explicit
followed stat is reserved for an admitted folder-mounted root. These operations
request metadata, not file content, but metadata intent alone is not a universal
provider-level no-hydration guarantee. Directory enumeration may retrieve remote
directory metadata without downloading file contents. Neither a network-free
scan nor comprehensive cloud-placeholder detection is promised.

The M1 recall advisory's projections, bridge, desktop row indicators and filters
are delivered. The scan-wide counters remain bridge-only. Visible
`FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` (`0x400000`) is positive scan-time evidence
that an item may not be fully available locally, independently of reparse bits.
Its absence is not proof of local availability. Counters cover scanned file
observations and their total logical sizes, including unsupported observations
with known file kind; missing sizes make the byte estimate partial. Source and
target observations count independently. Directories can carry row indications
but do not add file counts or bytes. Logical size is not a download estimate, especially for partially
resident files. Selection does not redefine these scan-wide totals.

Current exposed placeholder/reparse refusals remain unchanged. Advisory metadata
does not grant cloud compatibility or permission to bypass those guards.
[DEFENSE.md](DEFENSE.md) §2.5 owns the policy for reviewed local effects, provider
propagation and local completion. Content reads during copy and verification
can hydrate admitted sources; the advisory is information, not separate network
authorization. Neither complete detection nor hydration-proof scanning is
claimed; establishing provider coverage, residency changes and native
metadata/enumeration behavior is postponed under
[M2_PLAN](M2_PLAN.md)'s Hydration-proof scanning. Specifically, the
inspected CPython 3.13.17 slow-stat path opens for `FILE_READ_ATTRIBUTES`
without an explicit no-recall option, and has an
`ERROR_INVALID_PARAMETER` fallback requesting `GENERIC_READ`; there is no evidence
that this fallback is reached for the tested cloud files. Adding one flag at
one call would not cover root/scoped probes, identity fallback and enumeration.
Availability advisories add no filesystem access.

Root identity and scan evidence always use ordinary absolute drive or UNC
spelling. The native backend adds the Windows extended-length prefix only for
root probes, volume calls, stat, and enumeration, and strips it before returning
the lexical `Root` or `VolumeEvidence`; it never resolves a configured root
through an unclassified link in its root chain. The followed root stat is added
only for an exact authorized folder mount; ordinary roots and scoped scans add
no filesystem call. Non-filesystem device
namespaces are refused rather than reinterpreted as managed roots. Extended
roots whose
components cannot be represented stably without the prefix—including trailing
dot/space and reserved DOS device names—are also refused, preventing a reviewed
root from normalizing onto a different sibling. Native error filename fields
are converted back to logical spelling before entering scan warnings.

The three scan-level authority brackets retain their established order: a
chain-only admission precedes the reviewed volume snapshot; immediately before
enumeration and again after it, chain admission precedes the fresh anchor and
volume comparison. A chain failure remains `ROOT_UNAVAILABLE` and stops the
later binding probes; a binding failure remains `VOLUME_UNAVAILABLE`.

Built-in ignores use exact names or exact generated-name grammar.
Sync, Inventory and Compare reserve `.synctrash` directly under the
scanned root and skip directories of that name at any depth. A nested
regular file of that name stays in scope. Match whole components by
Windows path key. A user filename merely containing `.synctmp-`, ending
in `.db`, or resembling a checksum sidecar stays in scope too.

Each walked directory retains whether it had ignored children and
whether they included trash. [Planner](PLANNER.md) uses this for
cleanup and file conflicts. No separate ignored rows enter the scan.

## Disk usage walk

Storage asks the scanner for a [local drive](CORE.md) or a folder on one.
Core's local volume-name check rejects UNC, mapped network and substituted
letters before probing the path. Bind the current volume anchor and identity,
admit the configured root chain and remember the directory identity where
the filesystem supports it. The same exact mount exception as a full scan
applies at the anchor alone. Drive and folder walks include Windows,
hidden, system and application folders under the caller's permissions.

The directory queue doubles as the parent-indexed census. The root
alone has no parent. Append each parent's children together in ascending
parent index order, including skipped entries and children queued before
a listing fails. Pending siblings share their parent path.
Only a focused read or path lookup reconstructs the selected path
from the census. Charge each
directory before appending it, including the root and unreadable or redirected
folders. Refuse the first excess over the [folder limit](DEFENSE.md#13-stage-6-scalar-and-retention-walls)
without returning a tree.
As in a full scan, check the root before enumeration and again before
returning the census. At both boundaries verify the local drive, root
chain, anchor, volume and available root directory identity. A failed
check invalidates the walk. On exFAT there is no stable folder identity
to compare. Another ordinary folder at the same path on the same volume
can pass both checks. The [read-only scan policy](DEFENSE.md#21-supported-environment-and-trusted-computing-base)
also covers transient changes between checks.

For each walk or focused read, choose one directory record format at
admission. On NTFS and ReFS, `FileIdExtdDirectoryInfo` supplies the child's
128-bit ID. Without stable IDs, require positive volume information
showing no reparse support and use `FileFullDirectoryInfo`. Never retry
with weaker checks. This path was exercised on exFAT. FAT32 is unverified.

Store the full file index on each identified folder. The admitted root
supplies the volume serial for every index in the census. Compare both
parts on each identified handle, including focused reads. Track visited
indexes within this volume. Share exactly equal folder names within
the walk and release the name lookup when it ends.

Open a folder once for listing with `CreateFileW`. Check the opened
directory's volume serial, attributes and available identity against
the parent listing or admitted root, then enumerate that same handle
and close it even on cancellation. Open the final component without
following a redirect except for an admitted mount anchor. A changed
ancestor below the root may still lead to the original child. Skip
reparse, offline and recall folders. Never revisit a stable directory
identity. An inaccessible or replaced child, enumeration gap or unknown
size leaves incomplete coverage. Continue with siblings without
rechecking the root.

For both census and focus, a verified drive-root handle can return
`ERROR_FILE_NOT_FOUND` on its first directory query for an empty drive.
After any successful page, even one containing only dot entries, only
`ERROR_NO_MORE_FILES` ends the listing normally.

Use non-following directory-entry metadata alone for files in both the
walk and the focused listing. Mixing in per-file `lstat` only on focus
could report drift that another scan would never clear. Count hard links
by name and keep logical sizes for files with visible offline or recall
attributes, even when the file is a reparse point. Directory listings can lag
closed writes, particularly for hard links
([measurements](PERFORMANCE.md#disk-usage-study)). Include and label
directories named `.synctrash` and files matching the exact generated temp
grammar. Keep no file rows in the census.

Use the same listing's logical length and allocation for each file name.
Keep zero allocation for sparse, compressed, offline and recall files.
For other nonempty files with zero allocation estimate the logical length.
This can overstate [WOF files](PERFORMANCE.md#system-drive-and-native-directory-listings--2026-12-31).
An unknown field leaves coverage incomplete. Keep the other measurement
when available. A non-cloud reparse file contributes neither measurement.

Only a whole-drive scan on a volume advertising hard links reads file IDs
for accounting. The handle check binds every listing to one volume. Keep
the largest estimate seen for each full ID. On another name, add the
smaller of that maximum and the new estimate to repeated bytes and
update the maximum. The result is the sum less the largest observation
for each ID, independent of order. A missing or zero ID for a measured
allocation or the [first excess ID](DEFENSE.md#13-stage-6-scalar-and-retention-walls)
discards the map and leaves repeated bytes unknown. Return the first
cause as `missing-id` or `id-limit` respectively. A repeated ID at
the ceiling still contributes to the correction. Without hard-link
support the drive correction is zero. No IDs for files survive the walk.

A [focused listing](WORKFLOWS.md#disk-usage) repeats root admission before
and after enumeration and applies the same handle checks to the chosen
folder. A refusal or incomplete enumeration yields no live ranking.
Report an unsupported
entry name separately from a metadata read failure or timeout. The census
still skips those entries and marks incomplete coverage.

## Completeness And Scope

A full scan is complete only modulo its supplied scan ignores. An unreadable or
unrepresentable entry, case collision, uncertain reparse traversal, or root
identity change makes the scan reviewable but non-executable where absence
could drive mutation.

Exact-path and recursive-subtree refresh are distinct scoped observation modes.
A complete exact result may classify a conclusively absent named key as
missing, but never implies descendant absence. A complete subtree result covers
each retained root, all of its descendants, and any additional exact paths.
`ScanResult.is_full_scan` remains true only for `FULL`; the recorder branches
explicitly on all three kinds after checking completeness.

Subtree roots use the full-walk ignore contract: ignored descendants do not
make the scan incomplete. Explicitly requesting a reserved trash path
as an exact subject or subtree root makes the scan incomplete. Skip
requests below trash before probing the ancestors inside it.
A missing subtree root is a conclusive empty
observation. A denied or otherwise unreadable root emits `ROOT_UNAVAILABLE`
with that root's relative path and makes the whole mixed result incomplete. A
former directory that is now a file is recorded as that file. File
placeholders and file reparse points are conclusive unsupported observations;
directory placeholders, directory reparse points, and repeated directory
identity remain incomplete because descendants could not be observed. Any
incomplete root withholds missing inference for the entire mixed scope.
Directory reparse classification uses both stat mode and Windows'
`FILE_ATTRIBUTE_DIRECTORY`, because no-follow directory-entry probes may
report a directory link as non-directory. A provisional file-only owned-temp
ignore therefore confirms that attribute before skipping the entry.
The same attribute can identify a nested trash directory. Every `FULL`, `PATHS`, and
`SUBTREES` scan first requires the location root chain below its trusted mount
to remain ordinary non-reparse directories or the result is `ROOT_UNAVAILABLE`
and incomplete. A FULL root equal to that exact trusted folder mount remains
admissible only when it is a non-placeholder directory, its followed state is
ordinary, and the existing before/after anchor plus `VolumeId` brackets hold.

PATHS subjects and SUBTREES starts no-follow admit every existing ancestor
below the managed root before touching their final subject. A missing ancestor
is conclusive selected absence. A placeholder, reparse, nondirectory, or
unavailable ancestor records the selected subject as unsupported, makes the
scope incomplete, and prevents the final stat or subtree enumeration. This
relative walk begins below the managed root: scoped descendants cannot inherit
FULL's exact folder-mount exception, while a scoped scan beneath that reviewed
mount still does not follow the mount root itself. These pathname probes do not
close component replacement after admission; handle-relative traversal remains
the stronger future boundary.

An offline/unmounted volume is not an empty complete scan. It yields a typed
offline result and cannot trigger missing marking or target-only planning.

## Capability Profile

At minimum record filesystem type, timestamp granularity, stable file-identity
support, seek-penalty knowledge, maximum path behavior, ADS support, and
`supports_hardlinks` read from `FILE_SUPPORTS_HARD_LINKS` rather than a probe or
filesystem-name table. ADS support is one volume-capability bit only; collecting
it does not inspect any file's streams.
Unknowns degrade conservatively: unknown seek penalty behaves like HDD for any
future parallelism decision; absent stable identity disables identity moves;
coarse timestamps control planner comparison tolerance.

Scanner projects unsupported numeric and native identity observations through
the active exact typed outcomes in
[BRIDGE.md](BRIDGE.md) and [DEFENSE.md](DEFENSE.md) §1.3; it defines no
local numeric domain or fallback. Stable NTFS/ReFS identity comes from the
shared complete-file-id adapter, and a path-local
`scalar_unrepresentable` warning marks an otherwise observable entry whose
size or timestamp cannot enter the signed-64 domain, such as a time before
1970. The entry is not dropped: it becomes an `unknown_type` unsupported
record of its observed kind with its advisory attributes and any
representable size, so planner and inventory see it exists. A folder recorded
this way is not listed, and either kind leaves the scan incomplete. The
location root has no unsupported record shape. Apart from the [untimed
volume root](#walking-rules), an unrepresentable root
leaves only its root-level warning and an incomplete scan with no records;
nothing beneath it is listed. `unenumerated_directory_keys` reports that root
as the unlisted key `""`, so plan review refuses changes into such a target
(see [PREFLIGHT](PREFLIGHT.md#judgment-rules)).

The stable volume key is `(serial, fs_type)`; labels are mutable corroborating
evidence. Relabeling does not rebind, a changed filesystem type does, and
simultaneous duplicate keys require explicit user choice.

## Expectations Of Other Modules

- Core supplies path, identity, warning, capability, and result types.
- Workflow supplies the scan ignore policy and session/error handling.
- Planner preserves incomplete-scan evidence and warnings in the full reviewed
  plan. Workflow permits only the evidence-positive additive/noop subset and
  withholds destructive/identity work; scanner itself decides neither.
- Inventory reconciles full, exact-path, and subtree scans through distinct
  branches and never writes from the scanner itself.
- Dispatcher supplies checkpoint behavior and holds required custody where the
  scan participates in a mutating workflow.

## Latent Implementations

The future USN `ChangeSource` must produce the same `ScanResult` semantics,
including a defensible completeness boundary and fallback to a full walk after
journal gaps, wrap, identity change, or unsupported volumes. Network scanning
must declare weaker identity and coordination guarantees rather than imitating
NTFS. Neither implementation changes planner or inventory contracts.

## PoC Hardening

- Exact built-in matching avoids the PoC user-`.db` data-loss bug; live database
  placement guards keep NamiSync databases outside managed roots.
- Per-entry error capture prevents permission errors from aborting the walk.
- Contract-invalid NTFS/SMB names produce typed escaped evidence instead of
  aborting enumeration or contaminating safe relative-path contracts.
- Checkpoints restore cooperative cancellation.
- Visited identity and reparse classification close the open junction-cycle
  gap.
- Scanner never refreshes stored baselined metadata directly; that PoC bug is
  prevented by inventory/recorder conditional rules.
