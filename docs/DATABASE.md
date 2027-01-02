# Database Module

Status: schema bones, safe connection factories, ledger/repositories, inventory
reconciliation, bounded receipt-journal history, the ledger-v7/history-v12
schemas with forward migration from NamiSync 0.1.0, ledger v5 or v6 and History v9
through v11, the maintenance claim, and
the semantic settings store are implemented, as are check, backup, restore and
backup rotation ([Data Protection](#data-protection)). History supports reviewed pruning.

## Persistence Versions

Ledger v7 and history v12 are current. Each database is judged on its own as
current, older and supported, newer, or refused;
[Schema Evolution](#schema-evolution) owns the rules and the migrator.

| Database | Schema | `schema_metadata` rows |
| --- | ---: | --- |
| ledger | 7 | `role`, `schema_version`, `format.event`, `format.evidence`, `format.identity`, `format.numeric`, `format.path-key`, `format.preimage`, `format.recording`, `instance_id` |
| history | 12 | `role`, `schema_version`, `format.event`, `format.numeric`, `format.preimage`, `format.recording` |

`LEDGER_FORMATS` and `HISTORY_FORMATS` in `schema.py` declare the embedded
formats; each row holds that format's `FORMAT_VERSIONS` value.

**Ledger v7** uses evidence format 3 for [checksum adoption](#checksum-adoption).
It keeps v6's topology and all existing evidence.

**Ledger v6** adds only two indexes to v5, `mapping_correspondence_source_idx`
and `mapping_correspondence_target_idx` on
`mapping_correspondence(source_inventory_id)` and `(target_inventory_id)`, so
that deleting inventory rows finds the correspondence rows its foreign keys
cascade to without scanning the table; its tables and metadata rows are v5's.
On a ledger that reached v6 through the step, deleting a 150,000-row location
with 150,000 pairs searches both indexes and stays under a VM-step bound linear
in the rows and pairs deleted, derived from the compiled delete
(`test_forgetting_a_location_at_the_row_ceiling_on_a_stepped_ledger_is_linear`;
without the indexes each cascade scans every pair). Its duration is a
diagnostic ([PERFORMANCE](PERFORMANCE.md#forget-at-the-row-ceiling--2026-12-19)).
The ledger (since v5) also holds the `ledger_lineage` table
([Ledger instance and ids](#ledger-instance-and-ids)). Since v4 it stores
complete file identities as canonical `FileIndex128` text and strengthens pair,
canonical-domain, and attestation checks. It does not add an operation digest.
Bounded recent-location readback uses the existing schema; new recent-query
indexes remain unrealized. Process-local command and task ids remain outside
the ledger. Ledger numeric and native-identity storage follows
`DEFENSE.md` §1.3 and the mapped bridge decision without a database-local
domain or codec variant. History receipts, event versions and the review-limit
group are [HISTORY](HISTORY.md#active-schema-v12-persistence-boundary)'s;
`namisync/core/events.py` owns the exact shared internal shape.

### Admission outcomes

- **Fresh** is only two absent main files with no sidecars. A `-wal` or `-shm`
  beside its main is normal.
- **`incomplete`**: one main present, current or older and supported, with the
  other absent and no sidecar of it. Only an explicit call creates the missing
  database ([One database missing](#one-database-missing)).
- A journal or an orphan sidecar is refused by read-only validation before
  mutating startup or CLI work, with non-destructive inspection or retry
  guidance, as are access failures and observed activity
  ([A missing database](#a-missing-database)).
- Older supported and newer databases are typed admission refusals without reset
  guidance, as is a database at the other role's path (the two paths look
  swapped) or one whose `role` this version does not know, and a ledger backup
  copied into place by hand (`ledger-is-backup`).
- If SQLite reports corruption, an invalid database file or schema text that
  cannot be decoded during cold admission, the refusal identifies the affected
  role, and each interface directs the user to preserve both databases and their
  sidecars for inspection, to check them, and, given a backup NamiSync made, to
  restore it ([Data Protection](#data-protection)).
- Only a stable confirmed unsupported database (a pre-release version or
  contract id, missing or mismatched metadata, an incomplete or poisoned
  topology, an empty or markerless SQLite file) directs the user to close
  NamiSync and archive or delete that database main and its sidecars. Both
  databases are named only when both are unsupported; beside a current or
  supported older peer, the direction names only the unsupported database and
  its path, says to keep the peer, and says that the next start creates a new
  one ([Migration](#migration)). It also offers `namisync restore` of a backup,
  except for a stamped `format.path-key` that differs, since every backup of
  that ledger carries the same stamp and would be refused. The desktop puts its
  check before the discarding, since a backup may replace the database.

Startup never repairs or deletes artifacts. A standalone read-only history
command may open one current history database without creating or requiring its
ledger peer; it still validates role, version, formats and complete topology
through the shared nonmutating file preflight, and it refuses an older history
with direction to start NamiSync once.

**Conditions here, next steps in the interfaces.** Nothing below `interfaces`
names a `namisync` command or tells the user to start NamiSync, because neither
is right everywhere. An error or pair contract states the condition in its text
and carries its reason code and, where the next step depends on the interface,
`DatabaseFacts` (`db/schema.py`): the role, whether a backup NamiSync made could
replace it (never one at 0.1.0), what else is wrong with the pair (`PeerState`),
which of a reason's causes applied (`DatabaseCause`: why a backup failed where
the step depends on it, swapped paths, incomplete set-aside rollback), whether a
restore met it and, where a discard must name them, both paths. A History record
that failed carries a `HistoryRemedy` kind (`workflows/models.py`) the same way.
`namisync/interfaces/database_guidance.py` turns them into the command line's
sentences and the desktop's ([INTERFACES](INTERFACES.md#database-guidance)); a
direction in this document that says what to run, discard or start is that
module's. A text without facts is complete as it stands, in both interfaces. A
test scans the literals below `interfaces` for such phrases; a phrase split
across strings escapes it.

### Released and refused versions

NamiSync 0.1.0 released ledger v4 (`m1-ledger-v4-event-v5-evidence-v2`) and
history v8 (`m1-history-v8-event-v5-recording-v1`) at data epoch 8; that pair
migrates. Epoch-5 and epoch-6 pairs, history v7, and mixed directions with
them stay refused with the reset direction. Recreating a refused pair discards
its inventory, baselines, attestations, mappings, receipts and audit history;
archived files may be kept for separate inspection. It does not delete or
modify source files, target files, semantic settings, or sync trash. No
application startup or reader performs this destructive reset automatically.

Refusal tests write old markers onto copies of the released fixture, including
ones committed only in WAL with or without source SHM; source
main/WAL/SHM/journal membership and bytes stay unchanged. Because `data_epoch`
is not read, a ledger of the released shape and contract id with any epoch row
classifies as older and supported (`test_released_data_epoch_is_not_read`).
Fresh pairs reopen only with the exact current metadata. These tests never
reset user data.

### Exact topology authority

Status: active. Reader validation, initializer/repository preflight, and pair
admission all select the exact topology authority alongside the current
markers.

`schema.py` compares the complete ordered `main.sqlite_schema` projection
`(type, name, tbl_name, sql)` with the shipped role schema. On first use per
role in each process, under a lock, it builds a private in-memory reference
from the shipped statements, closes it and retains only the immutable
projection. Every admission reads the candidate catalog and metadata anew
outside the lock. SQLite's stored SQL is compared verbatim: there is no
case folding, whitespace removal, literal rewriting, or object-prefix filter.
Automatic indexes retain their null SQL. Physical root pages are excluded;
data and marker values remain outside this definition comparator. Fresh
creation, the reference and migration all build objects from the same shipped
statement list (`_LEDGER_STATEMENTS`, `_HISTORY_STATEMENTS`), so one authority
holds. A released v0.1.0 database is compared with its released topology
instead: the SHA-256 of the same projection (`_topology_digest`), frozen in
`schema.py` and checked against the fixture. A frozen later version (ledger
v5 or v6 and History v9 through v11, in `_FROZEN_VERSIONS`) is compared the same way with
its pinned digest, checked against the saved v5 pair under
`tests/assets/v5_pair/`, the [saved v6 ledger](TESTS.md#ledger-v6-database-fixture)
and the [saved History v10 and v11 databases](TESTS.md#history-v10-and-v11-database-fixtures).
Tests also pin the current ledger v7's and History v12's digest and metadata
literals, for a fresh and a stepped database alike, so the next change to
either must be a step that freezes them.

Only these SQLite-owned table definitions are optional, at most once each:
`CREATE TABLE sqlite_stat1(tbl,idx,stat)` and
`CREATE TABLE sqlite_stat4(tbl,idx,neq,nlt,ndlt,sample)`. Their type, name, owner,
and SQL must match exactly. Undeclared statistics objects, duplicate rows, and
indexes/triggers attached to statistics tables are not exempt. The candidate
receives only a catalog read; DDL is restricted to the private reference, which
is always closed. The topology comparator is not a physical database-integrity
scan or a replacement for metadata-value validation.

### Nonmutating file admission

`contracts.py` owns the shared file preflight. Any lexical `-journal` entry,
including an empty file, directory, or dangling link, refuses before SQLite
access; an inaccessible entry is not absence. Pair admission checks both
journals before validating either role. Admission never guesses journal
hotness or performs rollback recovery on source artifacts.

With no WAL or SHM, the validator keeps the direct `mode=ro&immutable=1`
source read. Otherwise it copies only main and existing WAL bytes to an owned
`namisync-db-contract-*` temporary child of the database directory and validates
through ordinary read-only SQLite there.
SQLite sees committed WAL markers/topology and builds its own private SHM;
source SHM is checked only for presence, regular-file type and identity.
Its mutable index and lock bytes can change independently of durable data
and Windows can deny reads of them during a write. Cold admission never
reads or copies them.
This also covers a missing source SHM. There is no SQLite backup call, source
checkpoint, custom WAL parser, or new database-size acceptance limit.

The private copy contains full database and WAL contents, not redacted schema
metadata. Placing it beside the database inherits the required local,
non-cloud-synced placement instead of trusting ambient `TEMP`/`TMP` selection;
this is not a new cloud-folder detector. The private-copy branch requires
permission to create and remove a child in that directory and scratch space
for main plus WAL plus SQLite's private SHM. Failure to create the child refuses
admission without falling back elsewhere; restore the required permissions or
use an appropriate local database location before retrying. The sidecar-free
immutable branch needs no scratch directory. Normal completion or refusal
removes the owned child; cleanup failures refuse admission, and a process crash
can leave private copies for explicit inspection/cleanup. There is no automatic
or broad directory scavenging. Validation never writes, recovers, or removes
source main/WAL/SHM/journal artifacts, but creating/removing the private child
can change its parent directory's entries and timestamps.

Each main/WAL observation binds regular-file identity, size, modification
time, and SHA-256 content. Stream reads are bounded by the observed length and
use at most 1 MiB per chunk. Copying and rechecks reject changed stamps before
reading or copying enlarged artifacts; final hashes also catch same-stamp
edits. SHM identity and journal checks bracket observation, and the pair gate
rechecks both roles after peer validation. Cold admission retries only observed
artifact drift, at most three validation attempts with a 10 ms pause between
attempts. Pair admission retries the whole classification and both cold roles;
standalone first reads use the same policy without nested retries. This bounds
attempt count, not total time spent reading database-sized snapshots. The typed
file-contract probe remains a single-attempt observation.

One preflight-local cleanup guard covers source/copy handles, the validation
connection, and the temporary directory; private SQLite handles close before
temporary cleanup. A cleanup failure prevents retry, preserving its primary
error and cleanup evidence. Ordinary cleanup errors annotate and preserve the
primary error; an existing control interruption wins, while a cleanup
interruption outranks an ordinary primary error. Outer cleanup is still
attempted after inner failures. A cleanup failure after successful validation
refuses admission. Quiescent ready/refusal/error fixtures preserve all source
bytes, and injected-drift fixtures retain only the external mutation.

A schema failure is provisional until its source evidence passes the same final
stability check. Persistent drift and SQLite busy or locked results give
wait/retry guidance. A permission error alone cannot establish a lock. Missing,
inaccessible, journal-bearing, or otherwise unreadable artifacts refuse with
non-destructive inspection/access guidance; none of these observations proves
incompatibility or warrants resetting the pair. Only a stable confirmed schema
mismatch carries the existing reset direction. SQLite `SQLITE_CORRUPT` and
`SQLITE_NOTADB`, and schema text that cannot be decoded, produce a
`database-damaged` pair refusal with preservation guidance. `is_damage` in
`db/contracts.py` decides this for admission, maintenance and updates alike. An
older supported database (`DatabaseMigrationRequired`) and a newer one
(`DatabaseNewerVersion`) are typed refusals with their own direction. CLI
history reports typed admission refusals with exit code 3; unrelated later
history-read failures retain exit code 4. Retries never replay a task or execute
database initialization, recovery, or other effects.

Existing-file initializers return after this preflight without an ordinary
source connection or `CREATE IF NOT EXISTS` repair. A pre-existing empty main
or orphan sidecar is not fresh. Repository constructors preflight first, then
open their ordinary reader, repeat exact contract validation, and close it on
refusal. The evidence is a point-in-time observation, not a source lease or an
atomic pair snapshot: mutation after the final guard and a repository's later
ordinary open remains outside the classifier's no-write guarantee.

Coordinated fresh creation uses a separate private schema-creation path only
after every reserved main/WAL/SHM/journal entry still matches its ownership lease
and is an empty regular file. The existing handle-bound rollback remains in
force. Standalone fresh `initialize_*` calls do not acquire those leases; their
absence-to-writer-open race is not an exclusive cross-process creation boundary.

### Runtime reader ownership and admission diagnostics

Cold file admission above is byte-preserving. A runtime adopts a database
role when it first needs a SQLite reader or recorder, except that the desktop
adopts both at startup (below). Adoption owns one
read-only SQLite connection for that role until runtime close; a standalone
history read does not require or create a ledger peer. Thereafter role
admission validates the exact schema in a SQLite read transaction on the owned
database, rather than requiring mutable main/WAL/SHM bytes to remain stationary.
Ordinary SQLite sidecar bookkeeping and committed recording are permitted in
this live phase. Planning a fresh pair and explicit cold classification do not
create databases or adopt connections merely to report readiness. Pair checks
combine live validation of owned roles with cold preflight of unopened roles.

Desktop startup adopts both roles once it has bound the files of a pair it
classified ready: `adopt_database_contracts` constructs the ledger owner, then
the History owner, and validates the pair live through them, in place of a
second cold classification. Each construction is the owner's own cold file check
(snapshot and recheck) followed by its main-file identity and live contract
validation, so a file replaced or edited after the startup classification is
admitted afresh, never on that earlier evidence. If either owner cannot be
adopted or the live check is not ready, the owners adopted by that call are
closed and the pair is classified as `validate_database_contracts` does.
That classification supplies any refusal and its text. If it says ready
but adoption met a busy database, startup keeps the busy refusal. A cold
snapshot can be readable despite a lock that prevents live use. A ledger adopted
before its History is refused keeps the empty sidecars its read-only connection
made, as after any first read; the changed file and every other existing file
are unchanged. After it, the first command after opening neither classifies the
pair cold nor adopts. The CLI and every other runtime still adopt on first need.
Witnesses:
`test_a_ready_start_adopts_its_databases_and_the_first_commands_admit_nothing_cold`
and `test_a_database_changed_before_adoption_is_refused_with_the_cold_classification`
(`tests/interfaces/web/test_host.py`),
`test_adoption_validates_the_pair_live_or_returns_the_cold_result` and
`test_adoption_whose_live_pair_check_refuses_returns_the_cold_result`
(`tests/workflows/test_runtime_readers.py`), and
`test_cold_ready_cannot_hide_a_lock_during_desktop_adoption`
(`tests/interfaces/test_history_lock.py`).

Live ownership is not a cached pathname verdict: opens require the same role
and main-file identity, no journal entry, and current SQL contract validation.
Windows SQLite handles pin their main files against replacement; the explicit
identity check also refuses observed replacement. Reader/writer connections
opened through `DatabaseConnectionOwner` are validated on their own SQLite
snapshot. HistoryStore's internal `_load_existing` and `_load_event_receipt`
readers connect directly and do not repeat schema admission. Placement checks
still precede recording. Standalone constructors without a runtime owner retain
the cold file preflight. Runtime shutdown releases these ownership connections
after its readers and history writer; callers must finish task recording before
close.

`LocalWorkflowRuntime` owns at most one lazy ledger reader and one lazy history
reader for its ledger and History read methods.
Separate role locks serialize complete queries and view materialization, including
first construction. Every newly opened handle receives live-owner admission
and post-open contract validation. An owned reader is not a detached
path/stamp validation cache: it stays bound to its admitted database until retired
or the runtime closes. Missing history keeps its empty-list/unknown-run behavior
while no reader is owned, without caching absence. Replacing or resetting database
files requires closing the application and opening a new runtime.

Successful requests do not retain a transaction between calls. Existing multi-statement
history and selected-inventory reads keep their per-request transactions; ordinary
single-statement inventory reads remain autocommit. Later requests therefore see
later committed updates without reopening the reader. Any query or projection
exception retires that reader; a successful close permits a fully admitted retry.
A failed retirement close retains the handle and quiesces the runtime. Ordinary
cleanup errors annotate the original error, an existing control interruption wins,
and a new cleanup interruption outranks an ordinary primary error. Runtime close
quiesces before waiting for active reads, clears only successfully closed owners,
and keeps failed or not-yet-closed owners for an explicit close retry. A queued
read cannot reopen a reader, and audit setup cannot recreate a history writer,
after quiescing starts. The service's dispatcher shutdown timeout is not a new
reader-query or reader-close deadline. The two query readers and two role-owner
connections are not a bound on native SQLite cache memory.

This amortizes admission, not query work or first-open validation. Runtime
planning correspondence, location binding, integrity selection, pair checks and
recorders share the role-owner admission above. Public initializers and
standalone repositories without a runtime owner retain full cold preflight.
With `M`, `W` the source main and WAL lengths (absent counts zero),
the cold preflight's streams read/hash `2M` logical bytes without sidecars, the
private-copy branch reads/hashes `3M + 3W` and writes `M + W` plus SQLite's
private SHM, and pair admission adds an `M + W` recheck per role. These are
source-derived diagnostics, excluding SQLite page reads, small EOF probes, cache
effects and filesystem allocation; they are not measured physical I/O, latency
limits, or database-size walls. Re-derive them when the admission stream/copy
sequence changes.

`test_repeated_runtime_reads_admit_once_per_owned_handle`
(`tests/workflows/test_runtime_readers.py`) is the retained admission-count
fixture; it does not measure database byte scaling, and there is no empirical
timing or memory baseline. Rerun it after changes to runtime ownership,
repository transactions, schema/connection factories, file admission, or
SQLite/Python behavior. Quantitative classification is owned by `DEFENSE.md`
§7. `tests/workflows/test_database_contracts.py` witnesses private-copy
placement and source no-mutation; it does not measure physical disk allocation,
cleanup latency, or a maximum database size.

Standalone-integrity candidate reads are a distinct bounded repository path
([INVENTORY](INVENTORY.md#implemented-inventory-slice) owns selection and
resume). Fresh full and exact-path reads apply directory and mode eligibility in
SQL. Fresh stale reads select present files by mode and
[evidence staleness](INVENTORY.md#evidence-staleness). A saved selection,
even an empty one, reads only its exact row ids. Return surviving rows in
their original order and reject rows from another location. The workflow
[accounts for absent ids](WORKFLOWS.md#selection-and-resume) using the
frozen selection. Every branch uses one
explicit read snapshot, streams raw rows into typed projections, and refuses at
the first eligible row beyond the core-owned candidate count, before publishing
a partial population. Chunking cannot publish a torn population, and SQLite's
numeric affinity cannot alias ids because the repository validates canonical
positive row ids before binding. The direct exact-path reader may retain one normalized
lookahead key so SQL mode eligibility, rather than raw request cardinality,
decides that boundary; the workflow request itself admits at most 150,000 raw
selected paths. Inventory and integrity own their exact error/fact outcomes; raw
occurrences are checked before normalization or deduplication, and returned rows
before first-excess typed projection. Repository input and
output gates use the core population ceiling and excess comparison.

### Atomic execution-evidence read

Status: implemented. This section owns database evidence use;
[PRESENTATION.md](PRESENTATION.md) owns the cross-layer execution-review contract.

The execution-evidence repository admits at most 256 raw operation subjects
before normalization or SQL. An empty request is inert. A nonempty request
resolves the textual run token, the requested operation tokens, and the
canonical target keys in one SQLite read transaction with at most three data
queries. It uses the run's target location, never substitutes an internal row
id for the textual run token, and never scans the complete run or inventory for
one window.

It returns raw run, receipt, and current-inventory facts. The workflow owns the
recorded-copy, already-verified, unrecorded, superseded, and not-applicable
classification; adapters only forward that result. Current-state evidence
cannot silently become execution evidence. Later task failure does not revoke
an independently committed item receipt.

Verify copied uses the ordinary selected-path scan and integrity
reader. An inventory scan can supersede execution-relative evidence even when
bytes are unchanged. Current ledger verification is separate from evidence
attributed to that original run.

## Purpose And Boundaries

`namisync.db` owns SQLite schemas, connection factories, recorder implementation,
read repositories, history observer/store, the maintenance claim, schema
migration (`migration.py`), and check, backup, restore and backup rotation
(`maintenance.py`). The main
ledger stores durable operational evidence; the history database stores an
independent activity audit. They have separate connections, versions,
retention, failure domains, and no cross-database foreign keys.

Use `sqlite3` directly, without an ORM; enable WAL for the main database.
Live databases are local, never placed in cloud-synced folders. Record durable
filesystem state only after the corresponding operation succeeds.
Schema-versioned semantic defaults live in database-owned `settings.json`;
semantic settings used by a plan are snapshotted into that plan. Cosmetic UI
state is interface-owned and never shares this file.

## Implemented Foundation

`schema.py` creates a version-7 ledger, with a random `instance_id` and
`AUTOINCREMENT` ids for locations, mappings and inventory, and a version-12
history schema. The ledger freezes hosts, stable volumes plus mutable evidence,
role-free locations, mappings, current versus attested inventory state,
mapping-scoped correspondence, run/operation tokens, generic annotations,
restore lineage, and nullable hardlink group room. Database triggers reject
correspondence whose rows do not belong to the mapping's source and target
locations. `timestamps.py` is the single fixed-width aware-UTC representation
used by both schemas. History storage, its window policy, receipts, hashes and
readback are [HISTORY](HISTORY.md)'s; a crash can lose only the last uncommitted
window.

`connections.py` enables foreign keys, WAL, and bounded busy timeout on writers;
read repositories open SQLite in `mode=ro` and enable `query_only`. Both
repository constructors use the shared cold preflight or the runtime's live
role owner before opening that reader, then check the exact current contract
before exposing it.

**Placement.** Live database paths can be validated against managed roots before
creation. `validate_database_path` returns the ordinary logical spelling,
converting long paths only at the native I/O boundary, and decides containment
with `core/place_identity.py`'s `is_at_or_under`: by volume and file identity
from the path's real path, so a place inside a root spelled through an admin
share (`\\localhost\C$`), `\\?\`, an 8.3 name or a junction is inside it.
Identity the filesystem cannot give falls back, inside that owner, to the
spelling comparison, which also still refuses whatever it refused before, except
where the old spelling comparison equated names NTFS keeps distinct (`k.db` and
`K.db` with U+212A KELVIN SIGN are two files and are admitted as a pair). A
volume root that reports no file index of its own, as exFAT's does, contains
every place on its volume; so does a network share's, even when it maps to a
subfolder. A hard link outside a root to a file inside it is not seen as inside.
`subst` and folder-mount aliases are untested. This is not a claim that SQLite
database files themselves may use overlong paths.

Pair admission, connection owners, readers and writers use the same
logical drive path, including for a `\\?\` input. The owner still checks
the role and the open file's identity. Pair admission refuses UNC database
paths before making either folder or claim. Even a local administrative
share can fail during SQLite WAL initialization. For SQLite URI opens,
`sqlite_uri` keeps a UNC filename such as a standalone backup in the
escaped path so SQLite cannot drop the host.

**Pair preflight and fresh creation.** The service composes the per-file checks
into one read-only `validate_database_contracts()` preflight returning a
`fresh`/`ready`/`migration-required`/`incomplete`/`refused` pair state, including
the orphaned-sidecar refusals. CLI mutation paths enforce it, and the desktop
runs it on its startup database worker, after window creation and before any
command is admitted, so history cannot be initialized without the ledger. Cold
validation uses the shared immutable or private-WAL path above, never source SHM
recovery authority. Already-owned roles use current SQLite snapshot validation.
Fresh creation is a separate, serialized workflow operation: it publishes ledger
then history after reserving every main and sidecar cleanup target through a
Windows ownership lease. Failure cleanup derives a new delete handle from the
retained reservation with `ReOpenFile` and requests exact-object disposition; a
displaced foreign pathname is retained rather than removed through a check/use
race. These leases require a stable file identity; an absent native identity is
an `OSError` refusal, never a usable lease token. Rollback covers ordinary
exceptions, `KeyboardInterrupt`, and `SystemExit`; handles release stepwise and
an incomplete cleanup carries the coordinated reset direction, naming both main
paths. A claim refusal (another process holds a claim on either path) is raised
as itself once cleanup completed, so admission reports it as below
([Maintenance Claim](#maintenance-claim)). A crash-shaped one-main pair is
`incomplete`, and the next
start creates the missing database. An orphan sidecar or a `-journal` is refused
as `inconsistent-pair` with direction to keep the files and run
`namisync check`, and a database of another role as `<role>-wrong-role`; neither
gets reset advice. Only an empty or unversioned file, or unsupported metadata,
topology or version, is refused with the manual-reset direction
([Migration](#migration)). None of these mutates.

**Repositories.** `repositories.py` returns immutable inventory, run, and
`MappingSnapshot` values. Canonical path, file-identity, and canonical
positive-decimal row-ID selections are queried in chunks bounded by
`connections.QUERY_SUBJECT_BATCH_SIZE` (400) inside one read transaction, so a
concurrent commit cannot split one selection across different database
snapshots. Row-ID lookups are location-scoped, deduplicate in first-requested
order, and omit malformed or missing identifiers rather than broadening the
query. Every supplied path, row-id, and mapping-identity occurrence also
consumes its independent 150,000-entry request wall before normalization,
deduplication, sorting, or query construction. Thus duplicates, malformed ids,
and absent keys within the wall preserve their established result semantics,
while the first raw excess refuses without consuming another value or starting
SQL work. Query subjects count against the shared batch bound before execution.
Path, integrity, and mapping-pair statements use at most the batch size plus two
parameters, row-ID statements use at most the batch size plus one, and
two-column identity statements use at most twice the batch size plus one.

**Versions, reset.** `classify_database` reads only the catalog and the metadata
rows of [Persistence Versions](#persistence-versions): opening ledger v1-v3,
history v1-v7, a v4/v8 database with another contract id, or a current database
with a missing/mismatched row raises `SchemaResetRequired` without altering it;
a released v0.1.0 database raises `DatabaseMigrationRequired` and a newer one
`DatabaseNewerVersion` from every reader and writer admission path.
Released pairs move forward only through [Migration](#migration); backup,
restore and reset are owned by [Data Protection](#data-protection), and history
pruning by [HISTORY](HISTORY.md#pruning). Export and import are not claimed yet.

**Semantic settings.** `settings.py` owns `SemanticSettingsStore`. A commit
takes a deterministic Windows named mutex, rereads the latest document while
holding it, applies only the supplied patch fields, flushes the replacement
payload, and atomically replaces the UTF-8 JSON file. This prevents two
processes editing unrelated settings from reverting one another. Reads take no
mutex: each opens the file sharing read, write and delete and reads it from that
one handle, and the replacement renames with POSIX semantics, so on NTFS a store
read and a store save do not fail each other and the read finishes the whole
document it opened. A replaced file still held open moves to `$Extend\$Deleted`,
so the store spells its path from the resolved parent folder and the file's
name, never by asking the file for its final path; a `\\?\` prefix is dropped.
Spellings that differ in case, that prefix, a trailing dot or the folder's short
name or junction give one path and one mutex name; an admin-share or other drive
spelling of the folder still does not, as the mutex name remains a spelling
site. A settings file that is itself a link is still followed, so in that
configuration a store built during a save can still bind to the replaced file. A
place check that resolves the settings file during a save can miss a refusal.
The POSIX rename was observed on NTFS only; whenever it fails the replacement
falls back to `os.replace`, which fails while any handle is open. A reader
outside NamiSync that does not share delete still fails a save. Such a save
reports the replacement's error and leaves the old document whole. The settings
store does not claim parent-directory write-through across sudden power loss;
preferences are not part of the audit ledger's durability contract.

Schema v3 adds `all_details_days` (30) and `changes_days` (365). Both are whole
numbers from 1 to 18,250. Keep changes at least as long as all details. A v2
read supplies both defaults. Schema v4 adds `auto_prune`, false by default and
when reading v2 or v3. Reading leaves older files alone. Under the write mutex,
shortening either period clears the switch in the same save. Lengthening
preserves it. Turning it on requires the stored periods still to match the pair
the desktop just pruned. Each version requires its exact keys. Other schemas are
refused without rewriting or deleting their files. During pre-release
development, an old-schema refusal is resolved with the app closed: move only
that data root's `settings.json` aside as a backup and reopen with fresh
defaults ([INTERFACES](INTERFACES.md#launch-and-installation) owns the data
roots). Never delete the ledger/history pair or `ui-state.json` for a settings
reset.

Partial preservation patches merge creation-time and ACL switches into the
latest stored policy under the same mutex, preserving ADS and omitted sibling
switches. A full preservation replacement cannot be combined with partial
preservation switches. Reads require the exact integer schema discriminator and
reject duplicate JSON object keys rather than accepting boolean/integer
equivalence or last-key-wins ambiguity. Before UTF-8 decoding or JSON
construction, a binary read stops at one byte past an exact schema-derived
ceiling. The ceiling is the longest fixed canonical schema document plus six
output bytes for each of the filters' 16,384 admitted UTF-8 bytes and the exact
quotes/comma expansion for 64 list items. The canonical writer attains that
bound with control-character filters; arbitrary whitespace or noncanonical JSON
that exceeds it is refused even if its decoded values would otherwise fit.
Filter count is checked before the decoded list is copied into the immutable
settings contract, and exact patches are reconstructed before taking the write
mutex so forged frozen fields cannot bypass validation. The store accepts
user-facing `trash` and `additive`; hidden `mirror` is not a persistable
preference. Runtime composition defaults the path to `settings.json` beside the
selected ledger, so an explicit ledger override also isolates its semantic
defaults. The shared service exposes primitive snapshot/patch views and never
imports this package or leaks `SemanticSettingsStore`, `SemanticSettings`, core
enums, or `SyncOptions`. Missing settings mean the schema defaults. Integers
or nesting beyond the JSON decoder's limits count as malformed. Unreadable, malformed
or wrong-schema settings refuse planning before dispatcher submission. Runtime
refuses a settings path that is either database main or one of its files
(`DATABASE_FILE_SUFFIXES`: claim and SQLite sidecars), decided by
`core/place_identity.py` so a `\\?\` or admin-share spelling counts, or that
lies inside a managed root. Primitive view validation rejects non-boolean scalar
values, non-tuple/non-string filters, hidden deletion values, and wrong
preservation objects before the store can replace an existing or missing file.

### Presets Store

`presets.py` owns `PresetStore` and `presets.json` beside `settings.json`:
saved Setup choices the user names, at most 32, each name 1 to 64
characters without control characters or edge spaces and unique ignoring case.
A sync preset holds its source, target and the full Setup options (filters,
deletion policy, trash on update, creation-time and ACL preservation, source
casing, verification after execution); an inventory preset holds its root.
Recents stay a ledger query; presets are not in the ledger, `namisync backup`
or any import or export.

A location is the volume's serial and file system with a volume-relative path
(`""` for the volume root), never drive-letter text. A preset confers no
admission authority: saving admits the chosen folders afresh and keeps only
that pair of facts, and applying one finds the volume where it is mounted now,
admits the folder afresh as the folder picker does, and returns no admitted
location unless that fresh binding still names the saved volume and path. That
identity is the volume serial and file system, as for Recent pairs: an offline
volume, another volume at the old letter, or a volume mounted twice yields no
folder slot, but a same-serial clone standing in for an offline original
resolves as that volume. The admission carries no mount choice, so a clone
mounted later makes the slot ambiguous at Start exactly as a picked folder's. A
preset keeps no mount hint, so a volume mounted only at a folder is not found.

Version 1 is canonical UTF-8 JSON (`ensure_ascii=False`, sorted keys, compact
separators, one final newline):
`{"presets":[...],"schema_version":1}`, the presets in saved order; a sync entry
is `{"kind":"sync","name","options":{"deletion_policy","filters",
"preserve_acl","preserve_created","propagate_source_casing","trash_on_update",
"verify_after_execute"},"source","target"}` and an inventory entry
`{"kind":"inventory","name","root"}`, each location
`{"fs_type","relative_path","volume_serial"}`. A relative path holds no control
character, which no Windows name has. `PRESETS_MIGRATION_STEPS` maps each
older supported version to the step that returns the next version's document,
and covers every version from `PRESETS_OLDEST_VERSION`; a read migrates in
memory and never rewrites. The first save that rewrites an older version keeps
its bytes as `presets.json.v<N>.bak` (never replaced), before anything else.

A reorder compares the submitted names with the current names of that kind
under the store mutex, including spelling and order. A mismatch refuses the
move (`order-changed`) before writing the file or its backup. The move shifts
whole current records within that kind's slots, leaving every other slot intact.

Changes follow the settings pattern: a named mutex from the folder's place
identity (`core/place_identity.py`), a reread under it, and atomic replacement
through the settings helpers, so reads share the file with a save. Every save
first writes the old document to `presets.json.bak` (one generation; the first
save of a new file writes the new one there), then replaces `presets.json`, so
a kill at any point leaves the old or new file and a whole `.bak`; a killed
save may leave a temporary file beside them. A read stops one byte past a
schema-derived ceiling before decoding. A newer version is refused for saves,
lists no presets and is left byte-identical. Any other unreadable document is
damaged: it lists nothing, refuses every save and change, and offers one
explicit recovery that renames it to `presets.json.damaged-<UTC stamp>` beside
it; nothing resets silently and the `.bak` is kept. Neither state affects Setup,
its defaults, planning or recents. Runtime refuses presets alone (`placement`)
when `presets.json` is `settings.json` or any file of either database, decided
by place identity, and refuses a managed root that holds it. A read that fails
on deep nesting or an over-long integer is damaged too.

Residuals: placement covers `presets.json` itself, not its siblings (`.bak`,
`.v<N>.bak`, `.damaged-*` and temporary files); no supported path reaches them,
since the desktop fixes the database names and no CLI command reaches presets.
A link at `presets.json` is followed, as for `settings.json`.

## Main Ledger Shape

The initial schema reserves the expensive identity/evidence bones:

- schema metadata/version;
- hosts as observation/run provenance;
- volumes keyed by `VolumeId(serial, fs_type)`, with mutable label/mount
  `VolumeEvidence` stored only as corroboration;
- role-free locations keyed by physical volume plus volume-relative root path;
- inventory rows keyed by location plus canonical relative path;
- optional file identity and nullable hardlink-group room;
- mappings linking distinct source/target locations, with a `deleted_at` that
  nothing sets ([Integrity Constraints](#integrity-constraints));
- mapping-scoped correspondence constrained to rows in the mapping's locations;
- run/op idempotency tokens and actual UTC run window;
- digest algorithm/value, `ContentEvidence`, attested subject stat, provenance,
  observed/hash/verified times kept semantically distinct;
- a paired verification-invalidation time/reason retaining metadata drift or
  hash mismatch without discarding the attested comparison baseline;
- metadata snapshot fields for attributes and creation time; ADS has no scan,
  inventory, or schema representation;
- physical presence, acknowledgement, reappearance, and unsupported state,
  independent of plan or interface view state;
- generic namespaced annotations with entity kind/id/key/value and uniqueness;
- restore lineage: backup cuts of ancestor ledger instances and lone-History
  boundaries ([Ledger instance and ids](#ledger-instance-and-ids)).

Since ledger v4, file-index columns and repository
binds use canonical `FileIndex128` text rather than SQLite numeric affinity.
The exact identity domain and native-source rule remain owned by `BRIDGE.md`
and `DEFENSE.md` §1.3.

Successful byte-producing operation transactions return the persisted target
inventory row identity, target location, run scope token, and canonical path
key as one tuple. Idempotent replay returns the identical tuple. Compound
execute→verify reuses one run token/window and the same run-bound recorder for
conditional integrity writes; pause closes/reopens the connection without
ending the row, and terminal settlement fills `ended_at` once.

Official writers keep observed and attested file-identity fields paired and
clear attested-only fields when no content evidence exists. The ledger encodes
identity-pair, canonical `FileIndex128`, invalidation, and current-versus-
attested consistency rules as raw-SQL checks, and repositories defensively
reject corrupt identity text. Attested creation time remains legitimately
optional.

Drive letters are current mount/display data, never persisted identity. Label
drift is noted without rebind; a matching serial with a changed filesystem type
requires explicit rebind; simultaneous duplicate keys require explicit user
choice. A composite constraint/trigger must prevent a mapping correspondence
from referencing a target file in another location.

## Connection Rules

Every writable ledger connection from the connection factories enables foreign
keys, WAL, bounded busy timeout, and explicit transactions. The migrator's
exclusive connection is the exception: foreign keys stay off so old tables
can be renamed and dropped, and `foreign_key_check` proves the result before
COMMIT ([Migration](#migration)). The serialized writer's monotonic retry bound
limits how long the database gives that writer no turn. SQLite busy waits and
retry sleeps spend it; the transaction body does not. It runs from the call, or
from the end of the last transaction that got SQLite's write lock if that is
later, so the writer does not refuse a caller for waiting behind this process's
own commits. A transaction that met only contention does not restart it, so when
another connection holds the database, every queued caller fails one bound after
the last transaction that got the lock, or after its own call if later, not one
bound after another. A transaction still open that long fails its waiters the
same way. Only SQLite primary result codes `SQLITE_BUSY` and `SQLITE_LOCKED`,
including their extended forms after primary-code masking, are retryable;
exception message text never controls contention handling. Read repositories use
read-only connections where possible. A function named/read-scoped as read-only
may never be used for retention or other writes—the PoC made that error and
disabled pruning entirely.

A caller's total wait has no limit of its own while other turns keep completing.
One whose timed lock wait expires after such a turn rejoins the queue at the
back. A finite queue drains, but a caller can be passed over repeatedly when
enough callers keep returning that one round of their turns outlasts the bound.
By arithmetic, History's five seconds needs more than 100 sessions flushing
continuously at 50 ms a commit; a bulk cancel is a finite queue. The
dispatcher's six-second limits on a flush and on an unclaimed finalization still
apply to a session's audit ([DISPATCHER](DISPATCHER.md#events-and-subscription)).

First-time schema creation holds its database's exclusive
[maintenance claim](#maintenance-claim), so a concurrent creator or writer is
refused at once rather than waited for; there is still no pair-scoped startup
mutex or retry loop. A persistent multi-process service must add a pair-scoped
initialization gate and two-process regression before claiming stronger startup
liveness.

The serialized recorder owns normal writes. Other ledger writes are
schema creation and migration, dedicated maintenance, the exclusive
transactions for [Forget](#forget) and [Purge](#purge), and the shared-claim
transaction for [checksum adoption](#checksum-adoption). All stay outside
ordinary sync module code.

## Repository Rules

Repositories return typed immutable snapshots for planner, inventory, verifier,
history views, and mapping guidance. Reads are batched by canonical key; no
one-query-per-path loop for large selections. Query functions never refresh
state as a side effect.

The planning mapping reader derives its complete query scope from the two
current file scans. It reads correspondence only for current target path keys,
then retains only current source identities and a current target identity or the
existing nullable target-identity evidence. This scan-scoped reader does not
derive identity disqualifiers from inventory: retained paths and link counts
describe earlier observations, not simultaneous current aliases. The planner
checks current source/target link counts and identity multiplicity from the
scans, and still requires unique eligible correspondence. Mapping lookup and
all `QUERY_SUBJECT_BATCH_SIZE` target-key batches share one SQLite snapshot;
the bounded result is restored to canonical
source-key/target-key order before
planning. Irrelevant historical location rows are therefore never materialized
by planning. No separate historical snapshot reader is exposed; retained
inventory aliases do not disqualify current scan identities.

Inventory reads distinguish current observation from retained attested baseline
and derive unverified/verified/modified/mismatched state from the baseline,
current stat, last verified time, and sticky invalidation.
The reader validates both stats independently and shares one immutable
value only when every field matches, including nullable identity, link
count and metadata. Within a read it reuses the last matching volume
serial, scope token, algorithm and decoded UTC time per timestamp column.
This sharing has no bearing on verification state or eligibility.
Inventory Details and adoption preview read requested ids by integer primary
key. `NOT INDEXED` excludes secondary indexes so a batch cannot repeat a
whole location scan via the identity index. The location predicate still
guards every id. All batches share one read snapshot and surviving rows
follow first-requested order.

`LedgerRepository.get_inventory_page(location_id, limit=, after_row_id=,
missing=, acknowledged=)` reads one location's rows by `rel_path_key` without a
scan: at most `INVENTORY_PAGE_ROW_LIMIT` (10,000) rows plus one lookahead row,
in one read transaction with the location, continuing after the key a row of
that location holds now (a row id from the previous page). A cursor row that
was deleted, or another location's row, is refused (`InventoryCursorError`);
one whose `rel_path_key` changed between pages continues after its new key,
so rows can be skipped or repeated.
`missing=True` reads missing rows, unacknowledged or with `acknowledged=True`
acknowledged ones. Both forms are a range on `UNIQUE(location_id,
rel_path_key)` or `inventory_location_presence_idx`, so no sort is materialized;
acknowledgement is checked on each missing row the range holds (the CLI's ledger
listings). For a visibility change by path,
`get_missing_row_page(location_id, path_key=, after_key=, limit=)` reads the
missing rows at a key and under it (`k`, then `k\` up to `k]`, two ranges on
`inventory_location_presence_idx`, so a sibling such as `k.txt` is outside
both), or anywhere in the location, a page at a time after a key, and
`has_rows_at_or_under` probes the same ranges for one row; neither reads the
whole location. The filtered, resumable History summary
reader is `HistoryRepository.list_summary_page`
([HISTORY](HISTORY.md#bounded-readback), which owns History's pages, limits and
watermarks). History readers branch by activity kind rather than rendering
every activity as source-to-target. No public repository method materializes
all detail for a run.

The location read model (Locations and `namisync locations`) is two ledger
reads. `LedgerRepository.list_locations(after_location_id=, matches=)`
returns at most `LOCATION_PAGE_SIZE` (256) locations after an id, in id
order, each joined to its volume (serial, filesystem, label, mount hint) with
its `created_at` and `last_seen_at`, and whether more follow. The reader
streams one primary-key range, applying the optional workflow predicate
until the first match beyond the page or exhaustion. Sparse searches can
visit every remaining location. No inventory read or search index is needed.
Location ids only grow within a ledger instance, so
the last id continues the listing.

The shared `INVENTORY_IN_SCOPE_SQL` predicate keeps older
[trash observations](INVENTORY.md#reconciliation) out of current reads
before paging and population limits. Missing inference, integrity writes,
visibility changes and Purge use the same boundary. Forget still reviews
the entire location including those retained rows.

`read_location_counts(location_id)` counts one location's rows in one read
snapshot: `total`, `verified`, `unverified`, `modified` and `mismatched`
(which add up to `total`), `missing` (not acknowledged) and `acknowledged`
(purge's population), and the mappings naming the location as source or
target, active (`mappings`) and soft-deleted (`removed_mappings`) apart. It
reads that location's inventory rows through an index led by `location_id`
and materializes none, so it has no population limit; its inventory cost
grows with that location alone, and the mapping counts scan the whole
`mappings` table (no index serves `source_location_id = ? OR
target_location_id = ?`), which holds one row per pairing ever made. An
all-locations aggregate is not offered, since one took 0.41 s at 450,000
rows. It returns None for a location the ledger does
not hold, such as one forgotten after a listing named it. The verification
state in SQL is `INVENTORY_VERIFICATION_STATE_SQL`, written once beside
`InventorySnapshot.verification_state`; a database test classifies every
combination of the columns that property reads (presence, entry kind,
observed size, mtime and identity, baseline kind, size, mtime and identity,
invalidation and verification time, including combinations the CHECKs
forbid) both ways and requires the same state.

## Integrity Constraints

Execution recorder acceptance uses the core planning metadata/link-count
predicate for NOOP's live observations and TRASH's prior target. Pure
MOVE/RECASE results use the core same-file-version comparison against the
reviewed target: kind, size, mtime and available identity, without attributes,
creation time or link count. Existing exact NOOP/TRASH identity equality remains.
Supplied observations are persisted in full. COPY/UPDATE/MOVE_UPDATE and pure
rename source rows retain the reviewed source snapshot; correspondence consumes
its identity, while future move eligibility uses current scans.

These acceptance rules do not relax optimistic inventory-row concurrency,
integrity subjects, attestation consistency, operation replay hashes or token
conflicts. DELETE still records its exact reviewed prior payload.

- Canonical keys are computed in core, not SQLite `NOCASE`.
- Digests and their stat/provenance unit are written atomically.
- Retained content evidence may contradict current observation only with a
  paired durable invalidation marker; successful evidence replacement clears
  that marker atomically.
- Mapping source and target locations are distinct and non-nested validation is
  performed before insertion.
- Nothing soft-deletes a mapping. `mappings.deleted_at` exists, but no
  NamiSync code sets it: [Forget](#forget) deletes a location's mappings
  outright and nothing restores them. Code still honors a value found there:
  `mappings_active_pair_uq` and the planning, guidance and recent-location
  reads see active mappings only, forget's review and the location counts
  count the others apart, and the recorder refuses a sync whose newest
  matching mapping has one (`MappingRestoreRequired`) rather than duplicate
  it.
- Run/op tokens are unique.
- Annotation keys are namespaced and unique per entity/key; orphan/cascade
  policy is explicit despite generic entity references.
- Timestamps enter normalized aware UTC form and are compared as parsed time or
  canonical fixed representation, never mixed arbitrary ISO text.

## Inventory And Missing Retention

Unsupported observations preserve known entry kind and nullable raw attributes
and logical file size in the existing observation columns. Repository snapshots
expose those advisory facts separately; unsupported rows still have no usable
`FileStat` and retain unsupported presence; advisory facts do not make them
eligible for verification. A later
unavailable observation clears the previous advisory facts rather than borrowing
them. Missing rows retain their last evidence as historical evidence, not current
residency. Existing databases need no schema or epoch change; old unsupported
rows without these facts remain unknown. Inventory receipt hashes include new
facts when supplied and retain the old projection when both fields are absent.
The Inventory receipt likewise includes `ignored_children` only for a
directory with ignored entries. A scan without that evidence retains
its original receipt bytes. No directory occupancy column is stored.

Remembered-location readback derives source, target and pair suggestions from
durable sync run activity joined to its active mapping. It excludes soft-deleted
mappings, deduplicates stable location or pair identities, orders by newest run
time with an identity tie-break, and applies a five-result SQL limit to each
collection before materializing values. The three collections share a read
snapshot. Run outcome does not erase history: failed, canceled, degraded and
unfinished runs remain eligible, as do offline or remounted locations.
A [forget](#forget) clears its runs' mapping, so the other side of a forgotten
pairing also leaves these lists unless another run's mapping names it.
No write occurs merely from reading, typing, picking or probing. Stored mount
hints remain non-authoritative labels; workflow activation resolves identity
again. This adds neither a schema/index migration nor query-time certification.

Missing marking uses temp tables or bounded batches, not a giant `NOT IN` list.
It runs only after a complete online scan of the declared scope. `FULL` uses an
all-location observed-key anti-join, exact `PATHS` updates only absent named
keys, and `SUBTREES` bounds the same anti-join to exact paths plus each root
equality and descendant range. The existing
`inventory_location_presence_idx(location_id, presence, rel_path_key)` supports
the default-binary literal range `root || '\'` through `root || ']'`; no
`LIKE`, collation change, schema migration, or ledger version bump is involved.
Missing rows retain evidence and may be acknowledged/restored/reappeared.
A desktop or CLI visibility action holds one recorder claim and commits all
conditional changes and receipts in one transaction. The writer checks the
ledger instance before applying any row. The CLI reads disjoint ranges from
one snapshot opened before waiting for the writer, keeping at most a page of
ids at a time. A removed, reappeared or foreign row counts as stale. A
failure before commit rolls back the action. A lost commit response gives
no counts and never authorizes a retry.

A visibility change stores a `recording_commands` receipt for an applied
change. It stores one for a no-op or stale change only when its command id can
be sent again (`replayable=True`, the default); the CLI's fresh per-call ids
and the desktop's per-gesture ids, whose replays the service answers from its
task-scoped receipt, pass `replayable=False`, so rerunning over rows already
in the target state leaves the ledger unchanged. Missing rows leave the
ledger only through a reviewed [purge](#purge) or [forget](#forget), never as
incidental scan cleanup.

Stale-inventory reads include rows with no evidence, no true verification time,
an age-expired verification, a durable invalidation, or a current/attested stat
contradiction. A matching later scan cannot erase a prior mismatch or drift;
only a guarded positive evidence transaction can make the row current again.

## Checksum adoption

[Browse](WORKFLOWS.md#checksum-adoption) supplies only the reviewed
donor and recipient pairs in the chosen direction. `db/adoption.py`
requires the ledger's shared maintenance claim and checks the instance
inside one `BEGIN IMMEDIATE`. Each conditional update matches both ids,
locations, exact paths and keys, presence, tokens and complete observations.
An unchanged observation on each side preserves the planner's metadata
decision. A valid donor must still have the same attestation and verification
time with no invalidation. A recipient must still lack a checksum. A
competing writer therefore either precedes this check or follows the commit.

The update keeps the digest's original observation time, takes the entire
attested stat from the recipient and stores `adopted` without a donor link.
It leaves `last_verified_at` null. Baseline skips the row. Verify compares
against the recipient's own stat and digest and on success replaces this
evidence with `verify`. Adopted evidence alone cannot supply another adoption.
The transaction returns SQLite's actual update count after commit.
[Write timing](PERFORMANCE.md#checksum-adoption) covers the ledger transaction.

## Forget

Status: implemented in `namisync/db/forget.py`, composed by `LocalWorkflowRuntime.review_forget` and `commit_forget`. Forget removes
everything the ledger knows about one location, after the user reviewed exactly that population; no file is
touched.

- **Review** (`review_location_forget`, read-only, one read snapshot) counts
  the location's inventory rows, the mappings naming it (active, and removed
  ones with `deleted_at`), their correspondence pairs, and the run rows whose
  reference to it or its mappings will be cleared. It streams a SHA-256 over
  framed sections, retaining no rows: a version tag
  (`namisync-forget-digest-v1`), the action `forget`, the ledger
  `instance_id`, the location id, its volume serial and filesystem type, path
  key and `created_at`; then every column of every inventory row in id order,
  every column of every mapping naming it in id order, the ids of the run rows
  to clear, and the counts. The token is the digest's first 32 lowercase hex
  digits. Ids are never reused within an instance (`AUTOINCREMENT` on
  locations, mappings and inventory) and every restore mints a new instance,
  so a token reviewed before a restore, or before any change to those rows,
  fails closed.
- **Commit** (`commit_location_forget`) requires the ledger's held exclusive
  claim, taken without waiting, so it refuses while any admitted, queued,
  running or paused session's observer or any recorder holds the ledger in
  any process. One `BEGIN IMMEDIATE` on a writer with foreign keys on
  re-reads the instance and the location and recomputes the digest; a
  missing location or another token rolls back with nothing deleted.
  Otherwise it nulls `runs.mapping_id` for the location's mappings and
  `runs.source_location_id` and `runs.target_location_id` equal to it (none
  cascades, so a run keeps its other side), deletes the mappings (their
  correspondence cascades), the inventory rows (correspondence naming them
  cascades through the v6 indexes), then the location, and commits. A crash
  before the commit leaves the whole location; `PRAGMA foreign_key_check`
  stays empty. There is no row ceiling: time and WAL grow with the rows
  ([measured](PERFORMANCE.md#forget-review-and-commit--2026-12-19)).
- **History record** (advisory, user decision). Before the transaction the
  runtime opens a History run of kind `forget` (`subject_kind` `location`,
  `subject_id` the id, `source_context` the path as last recorded, else
  `PATH on volume SERIAL`), stamped with the ledger instance, under History's
  own shared claim, and flushes its running state so an unfinished run is
  durable. It ends `completed` with one phase `forget` counting the rows, or
  `refused` (the token or location changed) or `failed` (an error before the
  ledger's commit began), both of which deleted nothing. An error once the
  commit has begun, such as Ctrl+C during it, may follow a delete that
  committed, so it records no end, and the run is judged as any unfinished
  one ([HISTORY](HISTORY.md#incomplete-runs)). When History cannot
  open the run the forget still proceeds and says it was not recorded; when
  History fails after the run started, the delete stands and the record is
  partial. Nothing in History is read to authorize the delete, and the result
  reports the recording attempt. Forget, Purge and Restore share one
  record with its state, run token when started, and any problem and
  direction. A failed attempt supplies its own evidence. Do not reopen
  History to infer the cause or retry the action. Review and commit ask whether
  History can record, writing and creating nothing: its claim, its presence,
  the access a writer needs (`db.claims.require_database_writable`, which asks
  Windows for write access to the main, claim, `-wal` and `-shm` that exist
  and, when one does not, for adding a file to the folder, because SQLite
  opens a read-only database without complaint) and its contract. A History
  with a known problem is not opened for recording, so a missing one stays
  missing and another file at its path is left as it is. A SQLite lock another
  program holds that keeps History from being read is found here, and reads as
  other work changing History, with the direction to wait. A full disk, and a
  write lock that leaves History readable, are found only by recording, where
  the lock reads the same.
- **Admission** needs the ledger alone
  (`LocalWorkflowRuntime.classify_ledger_contract`). An older pair is still
  updated together first. Beside a current ledger a missing, damaged, newer,
  older or foreign History only warns. A ledger an earlier version wrote is
  updated only by the pair's update
  ([Schema Evolution](#schema-evolution)), so when that cannot run, for
  example beside a missing or damaged History or while another process holds
  either database, it is refused with the pair's own reason and direction. The
  update does the ledger first, so one that then fails at a History that cannot
  be written leaves a current ledger, and History only warns.
- **Desktop tasks.** Under the exclusive claim, the service refuses while its
  window holds work bound to the location, naming the task when one shows it:
  a plan being admitted; a plan session not yet terminal whose reviewed
  binding names the location's id or volume and path key, or that has no
  binding (its roots resolve only when it runs); a retained plan whose source
  or target volume and path key are the location's; an Inventory view not yet
  settled into its task, or one a task holds, of its id; or a retained
  integrity result of its id. Two of these name no location, so
  they refuse for every one: a plan while it is being admitted, and a plan
  session with no binding until it ends. Desktop plans always carry bindings,
  so only the first, momentary one reaches the desktop; only the command line
  plans without them, in a process that never forgets or purges. A plan
  session takes no ledger claim, so the
  exclusive claim does not refuse it: the service itself refuses to admit a
  plan while its forget runs ("A location is being forgotten in this window.
  Plan again when it finishes."), and reads admissions, then sessions, then
  retained plans, so none slips between the reads. Across processes a plan or
  view holds no claim (accepted until the owner lock in M2-C1). A plan
  reviewed before a forget and executed after it re-records the location
  under a new id, and a `sync --commit`
  token printed before it no longer matches when the forget removed pairs the
  plan relied on.

## Purge

Status: implemented in `namisync/db/purge.py`, composed by `LocalWorkflowRuntime.review_purge` and `commit_purge`. Purge deletes one
location's in-scope acknowledged-missing rows
(`presence = 'missing'` with `acknowledged_at` set, which only the recorder's
single-row and batch visibility operations set and reconciliation clears when
the file reappears) and the correspondence naming them; the location, its
other rows and its mappings stay, and no file is touched.

- **Review** (`review_location_purge`, read-only, one read snapshot) frames
  its SHA-256 as forget's, sharing `db.forget`'s section framing, location
  read and token form (forget's own digest is unchanged): a version tag
  (`namisync-purge-digest-v1`), the action `purge`, the ledger `instance_id`,
  the location id, volume serial and filesystem type, path key and
  `created_at`; then `(id, missing_since, acknowledged_at)` of each eligible
  row in id order; then the counts: rows, the correspondence pairs naming any
  of them on either side (they cascade), and the rows that are a pair's
  source side. A token reviewed before a restore, or before a row was
  acknowledged, shown again, found again or had its missing time changed, or
  before its correspondence count changed, fails closed; other rows of the
  location are not digested.
- **Commit** (`commit_location_purge`) is forget's: the ledger's held
  exclusive claim taken without waiting; one `BEGIN IMMEDIATE` with foreign
  keys on recomputes the digest, refuses a missing location or another token
  with nothing deleted, deletes the eligible rows (their pairs cascade through
  the v6 indexes), checks the count deleted equals the count reviewed, and
  commits. No row ceiling
  ([measured](PERFORMANCE.md#purge-review-and-commit--2026-12-19)).
- **History and desktop tasks** as forget's, sharing its runtime path: a
  `purge` run with one phase `purge` counting the rows, advisory; under the
  claim the service refuses while its window holds work bound to the
  location, naming it, and admits no plan while its purge runs ("A
  location's acknowledged-missing rows are being purged in this window. Plan
  again when it finishes.").
- **Later plans** (user decisions). The planner finds a rename
  through a pair whose source identity is now at a new path. Purging a
  renamed file's old row removes that pair, so the next sync copies the new
  name and trashes the old target file instead of moving it (recoverable from
  the sync trash; the final tree is the same). When any row is still a pair's
  source side the review says so: that purging removes the recorded
  correspondence, and that a later sync may then copy a renamed file instead
  of moving the old target file. It claims nothing about target files now, nor
  that a sync first keeps the move, since the ledger cannot know either.
  Purge may also remove historical ambiguity: under the additive policy two
  pairs can share one source identity, the planner then refuses the move, and
  purging one leaves the other to move its own target file (ending equal to
  the current source file). The planner still checks the current scans'
  ambiguity (link counts, identity counts, the old target's identity), so no
  new retention rule is kept. Deleted files and target-side rows plan the same
  with or without a purge. `tests/interfaces/test_cli_purge.py` pins each.

## Schema Evolution

Status: implemented: classification in `schema.py`, the migrator in `namisync/db/migration.py`, pair admission in
`namisync/workflows/database_pair.py`. Tests: `tests/database/test_migration.py`,
`tests/workflows/test_database_pair_migration.py`, `tests/interfaces/test_cli_migration.py` and the
desktop startup cases in `tests/interfaces/web/test_host.py`.
v0.1.0 “Gertrud” released ledger v4 and history v8. From M2 on, a released
database migrates forward or is refused: never reset, never half-migrated and
never migrated under a writer. [M2_PLAN](M2_PLAN.md) holds the checkpoint's
outcome; its gate record is [EV-0045](../evidence/EV-0045/README.md).

[DEFENSE §2.5.4](DEFENSE.md#254-migrating-a-released-database) sets two
postures. A step from an M2 or later database meets its requirements in full.
The import from v0.1.0 runs on the same engine as best effort, and what it
adds is confined to three places: the steps registered in `MIGRATION_STEPS`
for ledger v4 and history v8, the released-topology classification in
`schema.py`, and the fixture under `tests/assets/v0_1_0/`. A new step for a
later version adds a registered step, a format row or schema version, and a
saved fixture of the version it migrates from; it reads and writes only its
own database, and the pair operation supplies anything that needs both. A step
that cannot convert a value keeps the observations and marks the attestations
unverified instead of resetting them.

Steps transform; callers own policy (user decision). A
step changes one database from version N to its target inside a transaction
its caller opened, and `run_steps` applies the registered steps from a
database's version to the one the caller asks for. The caller owns claims,
backups, temporaries, the instance and lineage, verification against the
current contract, publication and recovery, and passes what it decided in a
`MigrationContext`. The two 0.1.0 imports (`ReleasedImport`, ledger v4 and
History v8) each name a fixed target version (ledger 5, History 9), their
schema statements and their metadata rows, rebuild the schema and check their
own result ([below](#migration)). They stay pinned to v5 and v9 as the
schema moves on (user decision): the statements are the current
ones without every later step's additions (`_ADDED_STATEMENTS`), the metadata
rows are v5's and v9's literal values (`_FROZEN_VERSIONS`), never the current
`FORMAT_VERSIONS`, and the import refuses a result whose topology is not the
pinned digest, so a current statement the derivation does not account for
fails the import rather than build something other than v5. The first later
step that alters an existing object replaces the derivation with a snapshot
of v5's statements. The ledger import is the only step that
creates an instance id, which v4 lacks; the History import stamps runs only
with the id the caller passes. Every later step (`MigrationStep`) changes the
schema in place, and the runner requires that it leaves `schema_version` at
its target and keeps the ledger's instance id, `ledger_lineage` rows and
`sqlite_sequence`, History's run stamps, and every table's row count, with
any table it adds empty. A step that breaks one raises inside the caller's
transaction, which rolls back. The first is ledger v5 to v6 (M2-B21): it
creates the two correspondence indexes in place and sets the version, with
no rebuild, so the instance, lineage and ids stay as they were. Ledger v6
to v7 changes only `schema_version` and `format.evidence`. History v9
to v10 adds only `history_prune_marks`, `history_prune_counts` and their
write guards, and History v10 to v11 (M2-B11) only the empty `history_notes`
table. History v11 to v12 adds the empty `history_desktop_runs` table and
its index on `(family, run_id)`. Each row references one existing run by
primary key. The step assigns no families to older runs and preserves
notes, run stamps and receipt hashes. Each 0.1.0 database takes every
step from its version in one
transaction, verified once, with one backup of its source version.

### Formats and metadata

- Core owns one version constant for each shared format a database persists,
  in `namisync/core/formats.py`: the event envelope, content evidence, the
  recording contract, the canonical hash preimage, file identity text, numeric
  text and canonical path keys. Each constant has known-answer vectors in
  tests, held as literal bytes or digests per version. An encoding that changes
  without a new constant fails its vector; a new constant without a vector
  fails too.
- `schema_metadata` holds separate rows instead of one contract string: `role`,
  `schema_version` and one `format.<name>` row per embedded format. The ledger
  also holds `instance_id`. The `contract_id` and `data_epoch` rows are gone.
- Schema code declares which formats each database embeds: every format whose
  vectors pin an encoder or vocabulary that produced stored text, a hash or a
  token. The ledger embeds all seven: event vocabularies
  (`recording_commands.disposition` as `RecordDisposition`, decoded on replay;
  `runs.filesystem_status` as `SessionState`, also hashed into
  `finish_payload_hash`; `operations.outcome` as `Outcome`; `operations.kind`
  as `OperationKind`; `IntegrityMode` in integrity payload hashes), evidence
  columns and digests, `FileIndex128` text, integers decoded under the numeric
  bounds, path keys, plan fingerprints, selection digests, operation tokens
  and payload hashes over core projections (preimage), and recording status
  text and command vocabulary. History embeds event (envelopes and receipts),
  numeric (decimal scalar text inside them and the safe-integer column
  checks), preimage (operation item ids, which are deterministic operation
  ids, and the item identity hashes over them) and recording facts. A test pins the formats of every schema
  version, so a core format cannot change under a database without a new
  schema version, and every version from the oldest supported source to the
  current one has a registered step (`MIGRATION_STEPS`). The one exception is
  a schema not yet released, amended in place by user decision: ledger v5
  took `path-key` 2 (M2-A9d, 2026-12-02), so a development ledger v5 stamped
  `format.path-key` 1 is refused as unsupported metadata with reset guidance.
- At open, a database is current, older and supported, newer, at the wrong
  path, or refused. A newer database (a `role` row naming the expected role,
  and a schema version or a `format.<name>` row above this NamiSync's) is
  refused with direction to use the NamiSync that wrote it, never with reset
  guidance. With the reader's ledger version set back to 5 or 6, a stepped
  v7 ledger yields `ledger: newer` from `check` and pair admission refuses
  `ledger-newer` with no file changed. A database that is recognisably the other role (a `role` row
  naming it, or no `role` row and the other role's released contract id) is
  refused as `DatabaseRoleMismatch`: the two paths look swapped, check them;
  no reset and no "newer" text. A `role` row this version does not know (only
  a newer NamiSync could write one) is also `DatabaseRoleMismatch`: the file
  is not a database of the expected role this version knows, check the path;
  no reset and no "newer" claim. Any other role-less database above the current
  version is refused as unsupported. The supported older sources are v0.1.0's
  format, ledger v4 or history v8 with its released contract id, no `role`
  row, and exactly the released topology, and ledger v5 or v6 and History v9 through v11
  with exactly their frozen metadata and topology (`_FROZEN_VERSIONS`).
  `data_epoch` is not read; every 0.1.0 database is treated as epoch 8 (user decision).
- Each database is judged and migrated on its own, in its own transaction (user decision). A pair left at different versions by an interrupted
  upgrade therefore finishes on the next start, and pairwise agreement follows
  from each role matching the application's current formats.

### Ledger instance and ids

- The ledger gets a random `instance_id` when it is created, or when a v0.1.0
  ledger migrates. Every history run records the ledger instance it was
  recorded against. Runs already in a v0.1.0 history are stamped with a
  ledger's instance only when the same pair upgrade, under the same held
  claims, migrated that ledger from 0.1.0 in that call (user decision, replacing an earlier lineage marker). The decision is one
  in-memory fact of the call; the ledger records nothing for it. In every
  other case the History migrates unstamped and its runs are `earlier`: the
  ledger was already current when the call began (a fresh one, a restored
  one, one created because it was missing, or one whose migration an
  interruption separated from History's), or there is no ledger at all
  ([One database missing](#one-database-missing)). The stamp is a column of its own (`history_runs.ledger_instance_id`,
  32 lowercase hexadecimal digits), outside the run's context hash, so no
  stored hash is reinterpreted. A trigger makes it write-once, since no hash
  covers it, and a history observer refuses to reopen a run under a different
  stamp ([HISTORY](HISTORY.md)). The column is nullable: the runtime, the only production writer,
  supplies it from the ledger it admitted, or, for an Inventory or integrity
  run whose location id was read from a named instance, that instance, so the
  id is never paired with a replacement ledger. A History restored beside no
  readable ledger ([Data Protection](#data-protection)) gets none, and direct
  `HistoryStore` writers in tests and measurement tools have no ledger. The
  read rule below places a run with no stamp in an earlier ledger, except a
  restore.
- A location id the desktop remembers outside the ledger travels with the
  instance id it was read beside, and is used only in that ledger: a restore
  gives the same numbers to other folders
  ([BRIDGE](BRIDGE.md#slot-lifetime)). Any holder of ledger ids reads the
  instance before the ids, or compares a known one after; checks it in the
  snapshot that resolves the id or under the claim that writes; and never
  gives a later read's instance to earlier selections, requests or results. An Inventory or integrity request keeps
  that instance to its last folder lookup, and its run compares it again right
  after its `LedgerRecorder` takes the ledger's shared claim, before the scan
  or any ledger write. A refused Inventory run ends `FAILED` with
  `RememberedLocationReplaced`. An Inventory task keeps the instance its scan
  recorded in, read under that claim, for its next run. Its view is bound to
  that instance too: a read by the view's location or row ids compares it after
  reading. Acknowledge and Restore compare it once under the action’s
  `LedgerRecorder` claim. A sync task's view looks its target up
  by path and reads rows and instance in one snapshot. On the command line,
  `verify --run` and `missing acknowledge` or `restore` read the instance before
  the ids they look up, so a restore in between leaves a pair that is refused.
  Verify compares it at its folder lookup and under its run's claim. A
  missing-row change checks it in the read snapshot and the write transaction
  ([COMMANDLINE](COMMANDLINE.md#run-scoped-verify)). A `--location-id` means the
  ledger open when the command reads it, and an inventory or integrity run
  started with one names no instance ([BUG-0463](BUGS.md#bug-0463)).
- **Restore lineage** (user decisions). Ledger
  v5 holds `ledger_lineage`, added to the unreleased schema in place with no
  new version or migration step. A `backup-cut` row `(X, T)` says that History
  runs recorded against ledger instance X that started before T belong to this
  ledger. A backup carries a cut naming the instance it was cut from, and a
  restore keeps the backup's lineage under a new instance id, so the
  predecessor is the ledger the backup was cut from, not the one the restore
  replaced. A `replaced-missing` row (no instance) is the boundary written when
  a lone History gains a new ledger; it joins nothing. `at` is canonical UTC
  text, an instance appears at most once, and CHECK constraints tie the
  instance to the kind. A schema-5 ledger a source-tree run created or
  migrated while a since-removed `migrated-released` kind was allowed, with or
  without such a row, fails the exact topology check and is refused with the
  reset direction. Fresh creation and migration both create the table empty.
  A backup writes its own cut into the copy only, and restore keeps the
  backup's rows ([Data Protection](#data-protection)). A ledger created
  because it was missing beside a History has exactly one `replaced-missing`
  row, written in its creation transaction with the creation time
  ([One database missing](#one-database-missing)). No reader uses that row:
  the read rule below already places every run of the kept History in an
  earlier ledger.
- **Read rule.** A History run is `current` when its stamp is the ledger's
  instance, or when a `backup-cut` names its stamp and the run started strictly
  before that cut; a run that never started is judged by its creation time.
  A `prune` run uses no ledger and reads as `unrecorded`.
  A `restore` or `reset` run with no stamp is `unrecorded`, whatever ledger there is now or
  none: no ledger could be identified when it was recorded, which does not say
  that another one was there. Every other run, one with no stamp included, is
  `earlier`. When no usable ledger was read (missing, damaged, refused or not
  named), every run but an `unrecorded` one is `unknown`, and History is still
  listed. `LedgerRepository.ledger_lineage`
  reads the instance and its cuts in one snapshot; the runtime reads it once
  after the History read, so these are two snapshots, and a restore between
  them only leaves the view behind. Times are compared as recorded wall-clock
  UTC, so a clock set back across a cut can misplace runs near it; this is
  disclosed, not defended. Cross-database lookups, which resolve a run's
  location, mapping or inventory ids in the ledger, apply only to `current`
  runs. The run-scope resolver behind `verify --run` is the first: it reads a
  run's ledger record, its target location id and recorded copy count
  (`LedgerRepository.read_run_record`), only for a `current` run, and fails
  rather than read a run as `unknown` when the ledger cannot be read
  ([COMMANDLINE](COMMANDLINE.md#run-scoped-verify)). History summaries' location
  display is the second: `LedgerRepository.ledger_lineage_with_locations`
  reads the lineage and up to 256 of a page's location ids in one snapshot,
  and only a `current` run's id is shown resolved
  ([HISTORY](HISTORY.md#incomplete-runs)). For a `current` run whose id that
  snapshot lacks, `HistoryRepository.location_forget_runs` then reads History's
  `forget` runs of those ids (one scan of `history_runs` per page or summary
  with such an id, since no index serves kind or subject, so it grows with
  the runs History keeps: with 100,000 runs `history` took
  about 0.5 s), and one that is
  `current` too and completed, or
  has no recorded end, shows the location as forgotten with the path it
  recorded ([Forget](#forget)); a refused or failed forget deleted nothing and
  is ignored. This display lookup never settles an
  [unfinished run](HISTORY.md#incomplete-runs). A purge or forget run's own path
  needs no lookup. Later readers must keep to this.
- **A backup copied into place by hand is refused.** A live ledger whose
  lineage has a `backup-cut` naming its own `instance_id` can only be a backup
  file copied over the ledger, since restore always issues a new instance id.
  Admission refuses it with `LedgerIsBackup` (pair reason `ledger-is-backup`)
  everywhere a ledger is admitted: the cold probe, live owners, repositories,
  recorders, the CLI pair refusal and desktop startup. The direction is to put
  back the ledger it replaced or restore the backup with
  `namisync restore ledger <backup file>`, never to reset, and nothing is
  changed ([Data Protection](#data-protection) and
  [COMMANDLINE](COMMANDLINE.md#maintenance-commands)). The rule runs last in the ledger reader
  contract, once role, version, formats, instance id and exact topology have
  passed, and `classify_database` never applies it. Backup verification can
  therefore classify its copy as a current ledger and accept exactly this
  refusal; check and restore-source validation read the fact itself
  (`ledger_backup_cut`) after their one classification. An older ledger from
  v5 on is held to the same rule before it is updated (user decision): the cold probe refuses it as `ledger-is-backup` rather than
  `ledger-older`, `migrate_database` refuses it before any backup is
  written, and `check` reports it as `is-backup`, not `older`. Otherwise each
  start would back up and update the copy, then refuse the result. The
  direction holds at those versions too: restore updates an older backup in
  its private image ([Data Protection](#data-protection)). A 0.1.0
  ledger has no lineage. A ledger carrying only other instances' cuts is
  admitted normally; standalone `history` treats a refused ledger as unusable
  and marks membership unknown.
- A schema-5 ledger made by a source-tree run before the table existed fails
  the exact topology check and is refused with the reset direction, like any
  other unsupported topology (user decision). Tests for lineage,
  the read rule and these refusals: `tests/workflows/test_ledger_lineage.py`,
  `tests/interfaces/test_cli.py` and `tests/interfaces/web/test_host.py`.
- An id referenced from outside its own database is never reused (user decision). A plain `INTEGER PRIMARY KEY` hands a new row the
  highest id plus one, so deleting the highest-numbered location would give its
  id to the next new one, and History would resolve the old runs to the new
  path. Forget and purge delete such rows. The ids held outside the ledger:
  - `locations.id` and `inventory.id` are stored durably outside the ledger:
    History keeps a location id as a run's `subject_id` and both ids inside
    integrity event envelopes.
  - `locations.id`, `mappings.id` and `inventory.id` are held for a process
    lifetime by task setup, recent pairs, inventory review and the
    `--location-id` argument.
  - Nothing outside History refers to a History row id; runs are named by
    token.

  `locations`, `mappings` and `inventory` therefore use `AUTOINCREMENT`, and no
  History table needs it. A table whose ids start to leave its database later
  gets it through a migration.
- A sync plan records the ledger instance it was planned against (user
  decisions). The runtime reads it when it prepares
  planning, before the plan reads the ledger, so a replacement while it plans
  is caught too. A fresh pair gives none, and a plan with none reads no ledger:
  it plans against empty correspondence even when another process creates the
  pair before its correspondence step, so a plan never reads a ledger it does
  not record (`tests/workflows/test_workflows.py`). Commitment copies it into the core `Commitment`, which every held,
  queued or paused execution carries in its checkpoint; nothing re-reads it.
  - **At start and every resume**, before observation, preflight, any
    filesystem change or ledger write, a different current instance is a
    commitment refusal: a fresh start ends `REFUSED+UNRUN` with “The ledger was
    replaced (restored or reset) after this plan was made, so it cannot run.
    Plan again to review it against the current ledger.” The CLI prints it with
    “Rerun the same sync command to review a new plan.” as its last sentence and
    exits 3; the desktop receives the refusal origin `ledger-replaced`, not
    this text, and shows “The ledger was replaced (restored or reset) after this
    plan was made, so the plan did not run.” with how its page starts the task again. No
    ledger row is written; History keeps the attempt as a finalized run with
    filesystem `refused` and disposition `unrun`, stamped with the current
    instance it was admitted under. A resumed execute
    continuation ends `FAILED+RAN`, and a resumed verify continuation keeps its
    execute status with an incomplete verify phase; in both the existing run is
    not finished in the replaced ledger, so ledger recording is degraded.
  - **Under the claim.** Each ledger writer a sync run opens (the run recorder
    at start and on each resumed stretch, cancel settlement, and existing-run
    finishing) checks again after `LedgerRecorder` takes the ledger's shared
    claim and before its first write. Restore needs that claim exclusively, so
    the instance cannot change between this check and the writes. The start
    check itself runs while the session's History observer holds the ledger's
    shared claim, taken before its stamp was read, so this second check fires
    only when a replacement lands after the start check without that claim
    (degraded audit). It fails closed through the recording-open-failure path: no ledger
    write, no filesystem change, `FAILED` with recording degraded and the typed
    `LedgerInstanceChanged`, CLI exit 4.
  - **First use.** A plan with no instance starts against whatever ledger
    exists at execution. The run's first recorder reads the instance under
    its claim, before its first write, and the runtime keeps it beside the
    run's start time for as long as the run can resume. From then on it
    stands in for the planned instance: each resume's start check and every
    later ledger writer of that run compare against it, with the same
    refusals and wording as above.
  - Inventory review's row-id actions (acknowledge, restore) are not plans and
    are not covered here.
  - Tests: `tests/interfaces/test_cli.py`,
    `tests/workflows/test_execution_resume.py` and
    `tests/interfaces/web/test_drain.py`; some run a real restore, the others
    stand in for it by rewriting the id under the ledger's exclusive claim.
- A paused integrity session (baseline, verify, rebaseline) records the ledger
  instance its saved progress belongs to (user decision). Each
  stretch reads the instance right after its `LedgerRecorder` takes the
  ledger's shared claim. The continuation keeps that instance even if
  paused before selection. Before the first recorder opens it keeps the
  instance its location id was read from, if the request named one, and is
  refused in another with wording for a run that checked nothing. On resume a
  different instance is refused at that same point, before the inventory scan,
  any ledger write or reuse of the saved progress, through the
  recording-open-failure path: `FAILED+RAN`, recording degraded, typed
  `IntegrityLedgerChanged` (“The ledger was replaced (restored or reset) while
  this baseline run was paused, so it cannot resume: the results it reported
  before the pause belong to the replaced ledger, not the current one. Start a
  new baseline run against the current ledger.”). Restore always issues a new
  instance, so a restore from a backup taken moments earlier is refused too.
  The recorder holds no claim across the pause. A healthy History observer
  still holds its claims, and [desktop recovery](#desktop-recovery) independently
  blocks replacement for a saved pause. Items reported before the
  pause stay in the session's terminal record, exactly once: they are the run's
  account of what it did, and the message says they belong to the replaced
  ledger. A view that presents one as the current ledger's attestation is
  defective. Inventory does not pause. Tests:
  `tests/workflows/test_inventory_runtime.py`, with a real in-place restore.

### Migration

Migration runs in the CLI before a mutating command's admission and at desktop
startup, before the first ordinary connection. It is automatic and says so.
Read-only classification never migrates and never writes a database artifact
or a `.claim` file: `validate_database_pair` reports `migration-required` (reason
`ledger-older`, `history-older` or `pair-older`), and a command that only
reads, such as standalone `history`, refuses an older database with direction
to start NamiSync once.

When one role needs a reset, pair classification still classifies the other
before it answers. A newer database or a wrong role there (or a ledger
backup in place, damage, or a read failure) is reported in preference to the
reset, because such a database cannot be judged usable. Each role that needed
the reset is then read once more, and the reset is returned only if it still
needs it; otherwise the whole classification repeats (bounded, ending in
`database-busy`). Both needing it gets reason `ledger-contract` and the
direction to discard both, naming each main by its path. One
needing it beside a peer validated as current or older gets reason
`<role>-contract` with a direction naming
only that database's path and sidecars, to keep the peer's path as it is, and
what follows: the pair is then [incomplete](#one-database-missing), so the
next start or sync or inventory command creates a new one (a new ledger
leaves the History's runs belonging to an earlier ledger; an older peer is
updated first), or `namisync restore <role> <backup file>` replaces it.

The CLI migrates only after the command's own roots and `--path` values are
admitted with every database outside the roots (`database_placement_admitted`, which opens no
database). When a root or path is refused, or a root holds a database, nothing is migrated and
the command's ordinary admission reports the input error. Workflow admission
never migrates: a pair that is still `migration-required` there is refused
with the migration direction, so a pre-check that failed transiently
ends in a refusal and the next run migrates with its notice. A command given `--location-id` has
no root to check until the ledger is read, so there the pair migrates first
and the placement check follows.

`upgrade_database_pair` is the one operation that migrates or completes a
pair; the CLI and the desktop call it once (through the runtime's and the
service's `upgrade_database_contracts`) and report what it returns: the final
contract, the databases it migrated and those it created. Its caller states
whether it may create a missing database (`create`). It classifies the pair
cold and returns, unchanged and with no claim taken, any state other than
`migration-required` or `incomplete`, and `incomplete` too without that
permission. Otherwise it takes both exclusive claims and classifies again
under them; an incomplete pair is completed as in
[One database missing](#one-database-missing). For an older
pair it runs the delete-access probe (step 1) on both main files before
either migrates, so a process holding only History refuses the pair with both
databases unchanged. Then `migrate_database` runs for the ledger, then for
History: with the ledger's instance id when this call migrated the ledger
from 0.1.0 ([Ledger instance and ids](#ledger-instance-and-ids)), otherwise
unstamped. Each call migrates an older database or, for a current one, only
confirms it, so a pair an interruption left half done finishes on the next
call, with History unstamped if the ledger had already migrated. Neither
adapter's migration notice says whether History was stamped: the rule above
decides it, and History readers show each run's membership. Its refusals
return a `refused` contract with
guidance and no direction to reset: `database-in-use` (a claim or an open
handle), `database-damaged` (the database to be updated is itself damaged:
SQLite reports it corrupt or not a database while step 2 reads its tables or
copies it, or step 2's check of the copy fails),
`backup-failed` (step 2 could not write its backup), `migration-failed` (the
rollback below, naming the backup) or `migration-unavailable` (an access or
stability failure). `database-damaged` gets the same direction as a
damaged database refused cold: keep both databases and their sidecars, run `namisync
check`, and with a backup made by `namisync backup` run `namisync restore
<role> <backup file>` (left out for a 0.1.0 database, of which no such
backup can exist); its text also names the database's path and what SQLite
found, and never advises retrying, free space, access, a reset or deletion. The cold classification reads the schema and version only, so
damage in table or index pages is first met here. A refusal leaves the
contents of both databases as they were, apart from a ledger that had
already migrated when History's own step then failed; it is not free of file
changes: the claims leave an empty `<main>.claim` beside each database, and
a refusal met after step 1's exclusive open (`database-damaged`, a failed
backup) may leave an empty `-wal` where there was none. A swapped
pair, or a database of a role this version does not know, is refused with
reason `ledger-wrong-role` or `history-wrong-role` by the cold classification,
before any claim is taken. `ensure_database_pair` creates a fresh pair but
never migrates or completes; it refuses an older pair with the migration
direction and an incomplete one with the completion direction.

`upgrade_database_pair` also takes an optional reporter (`report`,
`DatabaseWorkReporter` in `core/database_work.py`), which it tells each phase
as it starts: `CHECKING` before each of its classifications, `CREATING` with
the role before it creates a missing database, and, from `migrate_database`,
for each database that migrates, with its role, `BACKING_UP` before step 2's
copy, `CHECKING_BACKUP` before the copy is checked, `UPDATING` before step 3's
transaction and `CHECKING_UPDATE` before step 4's checks. A database that is
already current reports nothing. The saved v5 pair therefore reports checking
twice, the ledger's four phases and checking once more; a 0.1.0 pair reports
History's four phases after the ledger's. The reporter only observes: the pair
operation wraps it once, and whatever it raises is dropped, so it changes no
outcome and no file (`test_a_raising_reporter_changes_neither_the_result_nor_any_file`).
The desktop shows the phases in its startup notice; the CLI passes none.

For each database that needs it, ledger first:

1. **Exclusive access.** `migrate_database` takes the database's held
   exclusive claim (`hold_maintenance_claims` yields both as
   `MaintenanceClaims`) and refuses any other. It then proves through the
   files that nobody else is using the database, whatever their version.
   First, opening the main file with delete access (sharing read, write and
   delete) must succeed, which fails while any other handle is open without
   delete sharing: every SQLite connection, opened or idle, and the handle a
   desktop pins (`WindowsPathLeaseNative`). The probe handle closes again,
   because SQLite's own handle does not share delete. Then one connection
   (busy timeout zero) sets `locking_mode=EXCLUSIVE` and runs
   `BEGIN EXCLUSIVE; COMMIT` before any other access, and keeps the lock until
   migration ends. SQLite refuses that lock while another connection holds a
   read or write lock, and while it is held no other process can read or
   write. Either refusal is `DatabaseInUse` with no change to any file.
2. **Backup.** From the exclusive connection the SQLite backup API copies the
   committed database, WAL content included, to `<main>.migration-<random>.tmp`
   beside it. That file is created exclusively, so a file already at the name
   refuses the backup and is neither reused nor removed. The copy is switched to rollback-journal mode so it stands alone,
   checked (`integrity_check`, classification as the source version, and every
   table's row count against the source), flushed with `fsync`, and renamed to
   `<main>.backup-v<source version>-<UTC yyyymmddThhmmss + microseconds>Z`.
   From ledger v5 on the backup is in the maintenance backup format (user decision): before it is checked, the copy, and only the copy,
   gains a `backup-cut` row naming its own instance at the backup's time
   (`record_backup_cut`, which `namisync backup` also uses), its row counts
   expect that one more lineage row, and the check also requires the cut
   (`has_backup_cut`). It keeps the migration name and is never rotated. A
   0.1.0 ledger has no lineage, and its backup and History's are plain copies.
   A database that does not migrate, such as a current History beside an
   older ledger, is not backed up.
   A Windows rename never replaces an existing file, so a name collision
   refuses. No backup, no migration, and nothing is changed; the cause decides
   the refusal. A backup that fails verification (its `integrity_check`, its
   `foreign_key_check`, its classification or its row counts), a copy that
   SQLite reports as corrupt or not a database, or the same report while the
   source's tables are counted before the copy, means the source itself is
   damaged, because the backup is a page-for-page copy: `DatabaseDamagedError`
   (pair reason `database-damaged`) with the damaged direction above and no
   free-space, reset, archive or delete advice. The foreign key check runs on
   the copy, so a source with dangling references is refused before any backup is published
   rather than after its update failed its own check, which would leave one
   more backup per attempt. Any other failure to write, flush or publish is
   `DatabaseBackupFailed` (pair reason `backup-failed`) and says to check
   write access and free space: updating from 0.1.0, which rebuilds inside the
   WAL, needs roughly three times the database's size beside it, and a later
   in-place step a little more than its size. A temporary left by a crash is
   never read, reused or removed, and is not a backup; `namisync check` reports
   it ([Data Protection](#data-protection)).
3. **One transaction.** Every step from the database's version to the
   current one runs in one transaction (`run_steps`), verified once at the
   end. Foreign keys are off on this connection (they cannot
   change inside a transaction), so renaming and dropping cascade nothing. The
   0.1.0 import drops the old
   triggers and explicit indexes and renames every old table to
   `_migration_old_<name>`; the tables and indexes are created by its target
   version's statements, so a table with no source, such as `ledger_lineage`, starts
   empty; rows are copied with explicit column lists, keeping every id
   (History runs gain the instance id the pair upgrade passes, that of the
   ledger it just migrated from 0.1.0, and otherwise, given none, stay unstamped); the
   ledger's path keys are rebuilt ([below](#path-keys-of-a-v010-ledger)); the
   old tables are dropped; the
   target version's triggers are created; its metadata is written, with a new
   instance id for the ledger. Triggers come after the
   copy: the rows were admitted under identical triggers, and History's append
   guards would refuse events of an already finalized run. Copying explicit
   ids into `AUTOINCREMENT` tables sets `sqlite_sequence` to the highest, so
   no later step may rebuild a table this way. The result has exactly a fresh
   database's topology at the import's target version. A later step changes
   the schema in place under the runner's post-conditions
   ([Schema Evolution](#schema-evolution)).
4. **Verification before commit.** The 0.1.0 import checks its own result
   (`foreign_key_check`, per-table row counts, every ledger path key against
   its spelling, and the ledger's stamp on every History run, none on any when
   unstamped), each later step is held to the runner's post-conditions, and
   the caller then checks the whole result once: `integrity_check`,
   `foreign_key_check` and the full current reader contract (role, version,
   formats, instance id and the exact topology). All pass, or the transaction
   rolls back and `DatabaseMigrationFailed` names the backup. The import's
   table counts: each table keeps every source
   row, except the ledger tables the path-key rebuild may thin. Their counts
   are derived from the source rows still set aside, not reported by the
   rebuild: one location per volume and folded path, one inventory row per kept
   location and folded path, and each mapping, run, operation and
   correspondence row whose referenced rows are all kept. With the foreign key
   check and the unique keys, this proves the rebuild removed no row beyond its
   collisions. It does not prove which row of a colliding pair stayed (the
   tests do), and no check compares a kept row's other columns. A failure
   raised by COMMIT itself does not claim the database is unchanged, since
   the commit may already be durable: the message says the
   update could not be confirmed and that NamiSync checks the databases again
   at the next start.
5. **Close.** After COMMIT, closing checkpoints the WAL into the main file and
   removes it. v0.1.0's stale `-shm` stays; the exclusive connection never used
   it, and the next ordinary opener reinitializes it. The cold probe ignores
   source SHM, so the next probe and the next ordinary open both succeed. A
   refusal or rollback closes without that checkpoint, so the files stay as
   found apart from an uncommitted WAL tail.

A failure or interruption at any point leaves the old database or, after
COMMIT, the new one: the transaction is all or nothing, and an uncommitted WAL
tail is discarded at the next open. Migration is then refused with the reason,
and the backup stays. There is no automatic restore, because nothing partial
is ever published. Maintenance restore takes a current-schema backup or an older
backup from ledger v5 or History v9 on, a migration backup included, which it updates in
its private image ([Data Protection](#data-protection)); it refuses a 0.1.0
migration backup, which is put back by hand to return to 0.1.0. A ledger v5
migration backup carries its own cut, so the version that wrote it
refuses it copied into place as a live ledger, which is intended; returning
to that version means its own `namisync restore ledger <backup file>`, which
accepts the backup as its own maintenance backup (user decision;
not yet verified).
Rotation never removes migration backups ([Data Protection](#data-protection)),
so each migration leaves one backup per database it migrated, of its original
version and none of an intermediate one, and each interrupted attempt
may leave another.

Cost: the 0.1.0 import copies each database in one transaction, so time and
WAL growth are linear in its size, the WAL holds roughly a second copy until
the closing checkpoint, and the backup needs a third database-sized file
beside it. The v5 to v6 step adds only index pages to the WAL (7 MiB at a
423 MiB ledger); its time is the backup and the checks around it, linear in
the ledger's size, about 11 s at 423 MiB and 40 s at 1.41 GiB on one NVMe
machine ([PERFORMANCE](PERFORMANCE.md#startup-ledger-migration)). No size
limit is enforced; these are diagnostic statements under
[DEFENSE §7](DEFENSE.md#7-quantitative-evidence-and-measurement-authority).

The desktop announces a migration only in its log, as
`startup.databases_migrated ledger=v4 history=v8` (or `ledger=v5`) with roles and source
versions and no paths, since an ordinary startup logs no filenames or paths. The
backups sit beside the databases under the name in step 2. Its startup
notice shows each phase as it starts and never a path
([INTERFACES](INTERFACES.md#logging-and-host-startup)). The CLI prints one line
naming the databases that migrated and their backups.

#### Path keys of a v0.1.0 ledger

v0.1.0 keyed paths with Python's `upper()`; `path-key` 2 folds with the NTFS
table ([CORE](CORE.md)), observed from Windows 11's ntdll
`RtlUpcaseUnicodeChar`, not read from a volume's `$UpCase`, and checked on
Windows by a drift guard, not acceptance. The ledger v4 step therefore rebuilds
`locations.volume_relative_path_key` and `inventory.rel_path_key` from each
row's stored spelling after the copy, in the same transaction (user decision). ASCII keys never change. A changing key is first moved to a
placeholder no path can hold, so no row takes another's key while that row
still has it.

Two rows that land on one key name one entry on NTFS and cannot both stay.
The migration resolves this itself and never refuses for it:

- **Inventory, within one location.** The row whose entry is present
  (`presence = 'present'`) stays; if both or neither are, the one observed
  more recently (`last_observed_at`, a row never observed last), then the
  lower id. The other row goes with its `mapping_correspondence` rows.
- **Locations, on one volume.** No location records presence, so the one
  seen more recently (`last_seen_at`) stays, then the lower id. The other goes
  with everything that depends on it: its inventory and their
  correspondence, the mappings that use it with their correspondence, and the
  runs naming it or those mappings with their operations. Only a root whose
  spelling NTFS merges and Python did not, such as `ᾳ` beside `ᾼ`, recorded
  under both spellings, can meet this.

The backup published in step 2 holds every removed row. Step 4 derives the
counts the rebuild may keep from the source rows, so any further removal rolls
back.

#### Migration limits

Limits of the v0.1.0 import, left as they are under
[DEFENSE §2.5.4](DEFENSE.md#254-migrating-a-released-database) (its questions
3 and 4):

- A path-key collision ([above](#path-keys-of-a-v010-ledger)) removes rows
  instead of refusing: the losing inventory row with its correspondence, or a
  losing location with everything that depends on it. The removed rows remain
  only in the step 2 migration backup, and the migration reports no count of
  them (user decision). The location rule keeps the most recently
  seen location, which can be one without the mapping: the mapping's runs,
  operations and correspondence then stay only in the backup, and the next
  sync rebuilds the mapping. It takes one root recorded under both spellings
  of a Greek iota-subscript name (accepted; refine it only if such
  collisions become common).
- A command given `--location-id` migrates before placement is checked. It
  matters only for a v0.1.0 database moved inside one of its own registered
  roots.
- A v0.1.0 main file copied without its `-wal` migrates as the empty database
  it is, because v0.1.0 keeps its committed rows in the `-wal`.
- The backup temporary's `-journal` sibling is not reserved.
- A process that opens a database between the delete-access probe and the
  exclusive lock without reading is not refused; its first read is refused
  while migration holds the lock.
- The backup rename's directory entry is not forced to disk beyond the file
  `fsync`. Optional `sqlite_stat*` tables are left in place and may hold
  stale statistics for the rebuilt tables, which affects only query planning.
- A v0.1.0 process holding no handle when migration runs is not seen. It
  cannot write afterwards, because its exact-contract check refuses the
  migrated database, but its message still suggests archiving or deleting the
  pair. A released binary cannot be changed, so the release notes carry the
  warning (M2-R1).
- Migration backups are never rotated: they are the only way back to the
  version that wrote them, and restore refuses a 0.1.0 one. Each attempt that fails after publishing its
  backup therefore leaves another full backup until the user removes it, and a
  rolled-back attempt leaves the WAL grown with a discarded tail (148 MB to
  296 MB at 400,000 ledger rows). A disk that fills after the backup is
  published fails as `migration-failed`, whose direction does not mention space. `namisync check` lists every one with its
  version, time and size, as information only: whether an older-looking one
  is the only copy of what its database held cannot be told from its name,
  so it gives no advice to delete or keep any, and NamiSync removes none.
- The stamp decision is a fact of one upgrade call. An interruption after the
  ledger's migration commits and before History's leaves the next call to
  migrate History unstamped, so a genuine pair's 0.1.0 runs show as belonging
  to an earlier ledger; nothing is lost (user decision).
- v0.1.0 records no shared pair identity, so the decision trusts the paths:
  an unrelated v0.1.0 History that sits beside the v0.1.0 ledger when one
  call migrates both is stamped with that ledger's instance, and its runs show
  as current for a ledger they were not recorded with, every file kept.

Also left as it is:

- A damaged v0.1.0 database is refused at every start with direction to keep
  its files. Restore replaces a database that fails admission, but only from
  a backup of a version after 0.1.0, which a database still at v0.1.0 cannot have. The
  migration's own damaged-source message therefore stops at keeping the files
  and does not point to `namisync restore`. A damaged database met by
  cold admission before its version can be read gets the shared damage text,
  which points to `namisync check` and to `namisync restore` only conditionally
  (with a backup made by `namisync backup`; [Data Protection](#data-protection)).

Legacy import or merge is separate from migration. It never guesses
volume/location correspondence.

### One database missing

Status: implemented as the incomplete branch of `upgrade_database_pair`
(`namisync/workflows/database_pair.py`) over
`create_database` (`namisync/db/maintenance.py`). Policy (user decision): with only a ledger, create a History and tell the user; with only
a History, tell the user, create a ledger with a new instance id and record a
durable lineage boundary. The old History is kept and never treated as
describing the new ledger, and ledger records are never rebuilt from History.
A restore can also leave History with more runs than the ledger or, like
pruning, with fewer; neither is repaired.
Tests: `tests/workflows/test_database_pair_completion.py` (real child processes),
`tests/interfaces/test_cli_completion.py`, the
startup case in `tests/interfaces/web/test_host.py` and the backup and restore
cases in `tests/workflows/test_database_maintenance.py`.

<a id="a-missing-database"></a>

- **A missing database.** `database_exists` in `db/maintenance.py` is the one
  reading of a missing main, for admission, reads, `check`, restore and reset.
  The place is empty only if no live sidecar and no main kept by a restore or
  reset (`.replaced-`, `.replaced-reset-`) lies there. Otherwise
  `DatabaseMissingError` says that files beside it may hold its records, and
  names one set to copy back or none ([Data Protection](#data-protection)).
  Only a regular file counts as a kept main: not a folder, a link or a sidecar
  alone. A folder that does not exist yet is empty; one that cannot be listed
  is refused as `database-unavailable`. Reads refuse every place but the
  empty one; while another operation holds the database they say it is in use.
  Pair classification refuses live sidecars as `inconsistent-pair`. A kept
  main alone does not stop creation.
- **Classification.** With exactly one main present, no `-wal`, `-shm` or
  `-journal` of the missing one and no journal anywhere, the present database
  is classified on its own. Its refusals are returned unchanged (damaged,
  newer, wrong role, a ledger backup in place), except that a reset names
  only the present database file and its sidecars and says where the other
  was looked for, so a mistyped path is noticed. Current or
  older and supported, the pair is `incomplete` with reason `ledger-missing`
  or `history-missing`; the interface says how to create it (start NamiSync,
  or run a sync or inventory command, once) and
  that the other is kept; an older present database adds that it is updated
  first with a backup beside it. Orphan sidecars and journals stay
  `inconsistent-pair`. Classification still writes nothing.
- **Admission never completes.** `ensure_database_pair` and planning refuse
  `incomplete` with that guidance, as they refuse `migration-required`. Only
  `upgrade_database_pair` creates the missing database, and only when its
  caller permits it; its callers report it. It holds both exclusive claims,
  ledger first, and classifies again; under them an older pair is migrated as
  in [Migration](#migration) and any state but those two is returned
  unchanged. Without permission, `incomplete` is returned as found whether it
  was seen cold or only under the claims: the present database is not
  migrated and no folder or database is created. The missing
  database's folder is created before the claims, because its claim file
  lives there; when nothing is created, the folders the call made are removed
  again if still empty (one holding the claim file of a refused attempt
  stays).
- **The present database.** A v0.1.0 one migrates first, as in
  [Migration](#migration), open handles refused. A lone v0.1.0 ledger
  migrates as in a pair. A lone v0.1.0 History migrates with no instance id:
  its runs keep no stamp, because stamping them with the
  new ledger's id would make them current and resolve their ids against a
  ledger they were never recorded with. Migration comes before creation, so
  an interruption leaves a lone current database; and a later upgrade never
  stamps a 0.1.0 History beside the ledger created here either, because that
  call does not migrate the ledger. A current present database is not opened for writing
  and keeps its bytes; its runs keep whatever instance they recorded.
- **Creation.** `create_database` builds `<main>.create-<random>.tmp`,
  created exclusively, from the shipped statements and metadata in one
  transaction; a ledger gets `new_instance_id()` and its one
  `replaced-missing` row (instance NULL, `at` the canonical UTC time read
  once both claims are held) in that transaction. The image is verified
  (`integrity_check`, `foreign_key_check`, the full current reader contract,
  the id and the single lineage row), switched to the WAL header with no
  sidecars left, flushed and renamed into place; the rename never replaces a
  file, so a file that took the name refuses with `creation-failed` and
  nothing published. Schema creation and pair initialization are not reused:
  schema creation takes its own exclusive claim, which conflicts with the
  held pair claims, and reservation-based creation can leave an empty main
  after a kill, which reads as a reset beside the good database. The pair is
  then classified again and is `ready`.
- **Refusals** return a `refused` contract with no reset direction:
  `database-in-use` (a claim on either path, or a handle on a present v0.1.0
  database), `database-damaged`, `backup-failed` and `migration-failed` as in migration,
  `creation-failed` (write access or free space), `completion-unavailable`.
  A History migrated before a creation that then failed stays migrated and
  unstamped, and the next call creates the ledger.
- **What a kill leaves** (tested at each stage). Before the rename: the
  missing database still missing, an image temporary (with its own
  `-journal` mid-transaction) never reused or removed, which check reports, and a lone v0.1.0
  database either as it was or migrated; the pair is `incomplete` and a rerun
  finishes. After the rename: `ready`. No stage leaves an empty or partial
  main or reset guidance.
- **Telling the user.** The CLI completes where it would migrate, after the
  same placement admission ([Migration](#migration)), except that a command
  given `--location-id` refuses instead (exit 3, nothing created), because no
  root is given to check the new database's path against. Such a command
  never permits creation, so it refuses the same way when a database is found
  missing only under the upgrade's claims. It prints one line per
  created database, after the migration line when the present one migrated
  ([COMMANDLINE](COMMANDLINE.md)). The desktop completes before binding and
  logs `startup.database_created role=<role> reason=missing` with no path,
  beside `startup.databases_migrated`; its startup notice says "Creating
  History…" or "Creating the ledger…" meanwhile. The read-only `history` command never completes
  a pair.
- **Maintenance.** `check` reports each role in any pair state; `backup`
  needs a ready pair and returns `incomplete` with its guidance otherwise;
  restoring a ledger beside no History or a History beside no ledger leaves
  the pair `incomplete`, and the next start completes it.
- **Limits**, disclosed under [DEFENSE §2.5](DEFENSE.md#25-proportional-defense):
  the rename's directory entry is not forced to disk beyond the image's
  `fsync`, as for migration backups.

## Desktop recovery

The desktop owns `recovery.db` beside `ledger.db` and `history.db`. Its
exclusive [claim](#maintenance-claim) lasts from inspection through writer
shutdown. The window mutex has a different purpose. Inspect the store before
classifying a missing main. Publish a new database only beside a ready pair.
Keep the app path lease through shutdown. Database placement, settings,
presets and plan output checks protect the main, claim and SQLite sidecars.

`db/recovery.py` uses a rollback journal. It checks the schema, bounded task
records and rail order. Workflows validate Setup options. A transaction
compares the expected rail, writes the changes and checks the resulting
records. After a failed acknowledgement a fresh connection compares both
possible outcomes. An inconclusive read leaves the decision unresolved.
Neither History nor the ledger is a fallback copy of the rail.

A [Browse task](INTERFACES.md#reopening-saved-tasks) carries a `browse`
record with one Storage path or both comparison paths in submitted
order. Only comparison may turn recording on. These rows contain no
bound folders, options, ledger stamp, queue input or pending recovery
attempt. The additive field is absent from every other task, preserving
the bytes covered by queued input checksums.

The task record can carry the originating task id for
[related desktop runs](HISTORY.md#related-desktop-runs). Earlier records
omit `family_id` and retain their existing encoding. An omitted origin
lets the task start its own family for future recordings.

For an unresolved attempt, save the ledger instance used for its audit
when available. Earlier records omit that field. They still carry the
admitted session, activity and run token. Compare against the recorded
audit identity, even after ledger replacement. Read candidate runs and
their bounded phases together, without replaying events or loading items.
The session check shares one pass over History runs across the rail.

Desktop Execute binds the saved task and plan request to its exact review
revision, commitment, run and session in the admission transaction.
A selection can return to the same digest at a later revision. Selection
edits write nothing here. The commitment names the planned ledger, which
can differ from the audit stamp on a refusal. The first recorder still
binds a plan made without a ledger.

Never-started executions and integrity checks keep their full input
separate from the light rail. Withdrawing the right to start also
retires that input. A deliberate Sync or standalone integrity pause writes
the admitted input and continuation once. For integrity, save and restore
require a matching started, unfinished History run and the same ledger
instance. History supplies run identity and the sequence watermark. The
queue supplies the frozen candidates, settled results and byte counters,
including partial reads. Resume and cancellation mark it resuming before
any work, including settlement. This leaves the body in place but
ineligible for recovery. A later pause atomically replaces the old
frames and mark for the same session. Settlement clears them. A failed
clear leaves no permission to resume. Database replacement checks include
all eligible holds and pauses, even with no desktop process running.
During [desktop exit](DISPATCHER.md#teardown), a running task uses the
same pause transaction. Existing commitments and pauses need no rewrite.
Closing while a Resume waits for custody leaves its pause eligible.

The second recovery format uses an identity for the store and ordered
frames for each session. Bind the checksum to that identity, the admission
and the framed input, excluding mutable hold, opening, resuming and audit-gap flags.
Validate the version and frame size before decoding. Load only after
committing the opening mark. Earlier Setup records remain readable.
Read in short transactions, checking the marked task in each. End each
window at 1,024 frames or as soon as its contents reach 4 MiB, whichever
comes first. Close the cursor and transaction and release the store lock
before yielding frames. Only exhaustion verifies the complete ordered
input against the first transaction's checksum. Reconstruction stays
private until then.

Clear the mark on success, handled refusal or clean abandonment. The
saved rail lock covers marking and settlement separately. Each settlement
changes only its original marked row in the latest rail. A late opening
cannot retire or clear a successor, even one with identical metadata.
If the process dies, loading fails unexpectedly or the clear cannot be saved, the
next launch must skip that load until the user chooses Open anyway.
The mark alone cannot say why opening did not finish. Keep unrelated
tasks available.

Within the same recovery schema and checksum, the workflow writes held Sync
inputs as `NamiSync/queue/2` and paused Sync as `NamiSync/queue/3`.
An empty frame separates the plan and
continuation. Each section packs logical frames with four-byte big-endian
lengths into independently zlib-compressed blocks of 64 KiB before
compression, except for a possible short last block. Bound both physical
and logical frames and reject truncated streams or trailing data. This
reader still accepts versions 1 and 2, including their pauses. Integrity
continues to write version 1. Older readers cannot resume newer formats.

Version 3 keeps the packed plan unchanged. Group settled operations,
completed verification reads and ordered results separately into arrays
of up to 64 records per logical frame, splitting further at the byte limit.
Use positional publication, file stat and identity arrays of exact widths.
The result objects keep their existing event representation.

SQLite corruption while reading the saved input itself invalidates that
input just like a checksum mismatch. A busy database or I/O failure
still refuses the load without retiring the pause. If corruption also
prevents deletion, recheck the expected rail in a fresh transaction.
While other queue entries remain, retire only the reviewed entries and
leave the input table alone. Unreferenced frames cannot start work.
When the last entry retires, clear all frames. If that fails because
of corruption, the desktop owner may replace the unchanged, sidecar-free
image with a fresh store containing the remaining rail and no inputs.
This never repairs or replaces the ledger or History.

For reset and restore, identify the desktop sibling of the affected main
independently of the other command-line path. Keep the exclusive claim
through the read and replacement. Admission takes shared claims in ledger,
History order even for planning without an observer. Maintenance only
reads. An absent store clears this check. A busy or unreadable image or a
journal needing the desktop writer does not. Setup alone permits replacement.
Forget and purge also check unresolved work for the reviewed volume and
relative path under the ledger claim, after local task guidance.

Before normal commands open, the desktop owner can ask to discard a rejected
image. Declining preserves it. Consent covers only the same file and contents.
For readable stores only tasks blocking pair repair may be discarded, with
the reviewed set checked again at commit. Restore the remaining rail
from that decision. No CLI command discards saved tasks.

## Maintenance Claim

Status: implemented in
`namisync/db/claims.py`. Its maintenance consumers are migration
(`namisync/db/migration.py`), check, backup and
restore (`namisync/db/maintenance.py`, [Data Protection](#data-protection)),
and History pruning (`namisync/db/prune.py`).
User decisions.

Maintenance (migration, check, backup, restore, reset and History pruning) must not run while any run's
records are still being written to either database, in any process. Forget and
purge each hold the ledger's claim exclusively for their one
transaction and History's shared while they record themselves
([Forget](#forget), [Purge](#purge)).

[Manual pruning](HISTORY.md#pruning) holds History's exclusive claim from
token recheck through compaction and any switch-on write. A completed or
unconfirmed History restore checks the switch before releasing the claims
and takes the settings mutex only if it needs to turn automatic pruning off.
A settings failure adds a warning without changing the restore result.
Killing the process between publication and the settings write can leave
automatic pruning on. Ledger restore leaves the switch alone.
Automatic pruning takes and releases History's claim per batch and
rechecks the switch under that claim. It scans up to 32 run ids before filtering
and applies the same receipt budget before reading details.
Neither needs the ledger or a backup. A batch takes up to 32 runs and budgets
5,000 receipts. Pruning's writer, batches, space needs and compaction are
[HISTORY](HISTORY.md#pruning)'s.

- **Owner.** The db layer, because only its writers know when a run's last
  write has landed. The dispatcher stays domain-blind.
- **Mechanism.** Each database has a lock file beside its main file, named
  `<main>.claim`. A claim is a `LockFileEx` lock on byte 0, length 1, shared or
  exclusive, always with `LOCKFILE_FAIL_IMMEDIATELY`: it never waits. Release
  unlocks and closes the handle; Windows also drops the lock when the handle
  closes or the process dies, including while a child of the holder lives.
  Locks belong to handles, so two claims in one process conflict exactly as two
  processes do. The file is opened with Python's own `os.open` (extended-length
  spelling; non-inheritable, as every Python-opened handle is) so the test
  suite's live-data guard sees its creation. `claim_path` resolves the main path
  with `validate_database_path`, the resolution every database caller already
  applies, so spellings that resolve alike share one claim. The file is created
  on demand by schema creation and writers, and never deleted. It is not a
  database artifact: fresh-pair detection, `database_artifacts_present` and pair
  reservations consider only the main file and its `-wal`, `-shm` and `-journal`
  sidecars, and the desktop path lease (`AppPathLease.bind_databases`) pins only
  the two main files. Neither database path may be at or below the other's main,
  claim or SQLite sidecar (`.claim`, `-wal`, `-shm` or `-journal`, decided by
  `core/place_identity.py`, so case, `\\?\`, admin-share and hard-link
  spellings of one file count as one; the suffix set is the database layer's
  `DATABASE_FILE_SUFFIXES`): taking the claim would create the other's main,
  and SQLite would overwrite it as a sidecar. Creating a parent folder at
  such a path would block the file. For absent folders, `folder_uses_file`
  also compares the folded components below a shared existing ancestor.
  `DatabasePlacement` in `workflows/database_pair.py` applies the same rule
  to recovery in each database folder. It also protects the settings and
  Presets files against use as folders, even before the first Inventory.
  An explicit settings store replaces the ledger default throughout pair
  admission and maintenance. Presets follow that store. An exact collision
  with Presets still refuses Presets alone at use. The service constructor,
  pair validation and maintenance refuse a conflicting folder before
  creation or claims (CLI configuration error, exit `2`).
- **Refusals.** `DatabaseClaimRefused` extends `DatabaseAdmissionError`, as
  `DatabaseBusyError` does, so a claim refusal is an admission refusal to
  existing handlers; each carries the main file's `path`.
  `DatabaseMaintenanceActive` refuses a shared claim under an exclusive one
  (new work is refused, not queued); `DatabaseInUse` refuses an exclusive claim
  under any other. Failure to open the claim file raises the `OSError`
  unchanged, never a claim refusal, and creates nothing. In a directory that
  forbids new files SQLite's own `-wal` and `-shm` creation would fail too; a
  directory at the `.claim` name, or a missing parent, is a failure only the
  claim has. A `LockFileEx` error other than `ERROR_LOCK_VIOLATION` is likewise
  raised as an `OSError`, not reported as contention. Backup reports
  `claim-access` for an OS failure while acquiring the pair of claims.
  After acquisition, failure to publish the first or second backup
  retains its own diagnosis and any backup already published.
- **Writers hold it shared.** `LedgerRecorder` takes its database's claim after
  any schema creation has released its exclusive claim and before its writer
  connection opens, and releases it after that connection closes; a failed
  close keeps it until a later close or process exit, and every constructor
  failure releases it. A recorder lives for one run or one resumed stretch, so
  a paused run's recorder holds none. Each `HistoryObserver` holds History's claim from
  construction at admission until `close()`, across pauses and after
  `finalize`, because the History connection is shared and outlives runs;
  `close()` releases it after its final flush attempt, even a failed one, and
  construction failures release it. `HistoryStore` holds none; saving a run's
  [note](HISTORY.md#notes) takes History's for its one transaction. The runtime's
  observer for an admitted run also holds the ledger's shared claim for that
  lifetime: taken before History's and before the stamped ledger instance is
  read, released when the observer closes, after History's, and by every
  failure while opening. A writer refused
  because maintenance holds the claim fails its admission with a typed refusal;
  new runs are refused, not queued.

  **Admission refuses.** Both shared claims are taken when the
  dispatcher's audit-observer factory (`LocalWorkflowRuntime.audit_observer`)
  opens the session's observer: the ledger's first, in maintenance's order,
  then History's, and both before either database is opened for it, so a
  restore that began after preparation refuses the session instead of
  failing the History open as an audit failure (`tests/workflows/test_inventory_runtime.py`,
  a child-process History restore stopped mid-copy, naming the run's ledger
  and another). The ledger instance the observer stamps on the History run
  is read once, under the ledger's claim, unless the request names the
  instance its location id was read beside
  ([Ledger instance and ids](#ledger-instance-and-ids)). A `DatabaseMaintenanceActive` on
  either becomes the core `SessionAdmissionRefused`, which the dispatcher
  raises to the submitter before anything is stored, published, attached or
  queued, with any claim already taken released; every other factory failure
  still degrades audit. A session is therefore either refused at admission or
  admitted holding both claims, and while its observer is open every
  maintenance attempt naming its ledger, whichever History it names, is
  refused (`DatabaseInUse`, `database-in-use`), so no restore replaces the
  ledger a run records in while the observer is open
  (`tests/workflows/test_inventory_runtime.py`, for execution, inventory and integrity,
  with maintenance naming another History). Sessions without an audit observer
  (planning) write neither database and are not refused. A session whose
  audit is degraded holds neither claim until its ledger recorder opens, and
  that recorder refuses it as below.

  First use is refused the same way. Creating a fresh pair
  (`initialize_database_pair`) holds both exclusive claims from before its
  first file is reserved until the pair is published, and classifies the pair
  again under them, so a pair another process created meanwhile is used as it
  is. A claim that is refused (`DatabaseInUse`, for example while `check`
  holds the absent pair or another process is creating it) refuses before
  anything is reserved; `ensure_database_pair` turns it into
  `SessionAdmissionRefused` with the claim's own retry message (CLI exit `3`).
  A folder or claim file that cannot be made is a
  `DatabasePairInitializationError`, like any failure while creating.
  Desktop startup creates a fresh pair itself and shows that message in its
  startup error.
- **Admission tells a pair in use from an unusable one.** A pair that does
  not classify as fresh or ready is classified again while its shared claims
  are held (`classify_database_pair`, used by `ensure_database_pair`, the
  runtime's `validate_database_contracts` and the first check of
  `initialize_database_pair`). If another process holds a claim exclusively,
  the pair is refused as `database-in-use` with that claim's wait-and-retry
  message, whatever its files look like meanwhile: a pair half created, or a
  restore mid-copy, is not reported as inconsistent, unavailable or missing a
  database, and gets no discard advice. Only a claim file that already exists
  is opened, so classification still writes nothing; every holder creates its
  claim file before it touches a database. Sync planning refuses the same
  way (`Planning refused:`, exit `3`). With three commands started at once on
  a fresh pair, one succeeds and the others exit `3`; the one that created
  the pair may itself be told to retry when a later one holds the claims for
  its own look.
- **Maintenance holds it exclusively** on both databases of the pair, ledger
  first, and refuses rather than waits while any claim is held:
  `hold_maintenance_claims(ledger, history)` releases the ledger claim when
  History's is refused. One gate covers both because a ledger change under a
  History writer still recording location ids is the id-reuse hazard.
  Migration and completion of a one-present pair (`upgrade_database_pair`) and
  each pair maintenance call (`check_database_pair`,
  `backup_database_pair`, `restore_database_from_backup`, `reset_one_database`) hold both claims for
  their whole run and refuse with `database-in-use` otherwise; the db
  operations themselves require their database's held exclusive claim. Schema
  creation (`_create_schema`) takes its own database's claim exclusively before
  SQLite opens the file, so a refused creation leaves no database; pair
  initialization passes it the claim it already holds.
- **Readers take no claim.** SQLite reads are consistent snapshots, and a stale
  view is only behind. Read-only classification (`validate_database_pair`,
  `probe_database_file_contract`, `DatabaseConnectionOwner`) never creates a
  claim file. Admission's second look at a pair it cannot use holds shared
  claims for that look, on claim files that already exist, as below.
- **Where a refusal surfaces.** At admission no run starts. The CLI prints
  `Planning refused:` or `Execution refused:` for sync, or `Inventory refused:`, `Baseline refused:`,
  `Verify refused:` or `Rebaseline refused:`, with the claim's own message
  (`DatabaseMaintenanceActive`, or `DatabaseInUse` on first use), and exits 3. The desktop receives the
  definitive fixed bridge error `database_maintenance`, or
  `ledger_restoring` or `ledger_restored` beside a ledger restore of its own
  ([BRIDGE](BRIDGE.md#fixed-errors)), whose path-free message the page shows
  for Setup inventory, inventory refresh, integrity and execution: no attempt is
  left pending or uncertain, the task keeps its prior state, execution's
  selection is back in review, and the action can be started again once
  maintenance ends. A ledger recorder refusal
  (a session admitted with degraded audit, and inventory acknowledge or
  restore) comes before any
  scan, hash or filesystem change: inventory and integrity end failed with the
  typed error, execution takes its recording-open-failure path, and acknowledge
  or restore raises it to the caller. The CLI then prints the typed error and
  exits 4, still beside the generic recording-degraded lines; the desktop shows
  it as the task's terminal detail, while a refused visibility write reports
  that nothing changed.
- **Tests.** `tests/database/test_claims.py` (real child processes), the
  live-data guard's view of claim creation in
  `tests/tools/test_live_data_guard.py`, the workflow and dispatcher seam in
  `tests/workflows/test_inventory_runtime.py` and
  `tests/dispatcher/test_dispatcher.py`, and the adapters in
  `tests/interfaces/test_cli.py`, `tests/interfaces/web/test_drain.py`,
  `tests/interfaces/web/test_transport.py` and the frontend probes.
- **Limits.** A claim is keyed by the resolved main path like SQLite's own
  sidecars, so a hard-link alias of a main file is not covered. The `HistoryStore` writer
  connection opens without a claim; migration's own exclusive file access is
  what refuses it.
- **Outside the gate.** Settings keep their own named mutex. A paused run's
  ledger recorder is closed, but an admitted session's observer holds the
  ledger's and History's shared claims from admission until it closes,
  across pauses, so maintenance cannot run beside held, queued or paused work
  whose audit is healthy. A reviewed plan not yet submitted, a session
  admitted with degraded audit, and a session whose audit degraded after
  admission (the audit pump then closes its observer, releasing both claims,
  while the session lives on) hold neither claim, also while paused. For
  them sync commitments check the ledger instance at start and resume, and
  integrity continuations on resume ([above](#ledger-instance-and-ids)), so
  work that straddles a restore is refused rather than resumed against the
  replacement ledger. Forget and purge name the tasks of their own window that
  use the location ([Forget](#forget)), and a ledger restore every task of its
  own window that holds anything read from the ledger. Setup's remembered
  folder choices are no task and do not block, although after a restore their
  location id can name another folder: each carries the instance id of the
  ledger it was read from, and admission refuses it in any other
  ([BRIDGE](BRIDGE.md#slot-lifetime)). An Inventory task's view does not block
  another process's restore either: its next Refresh, Baseline, Verify or
  Rebaseline carries the instance the view's ids were read from and is refused,
  and so is each later read of its rows, Acknowledge and Restore
  ([above](#ledger-instance-and-ids)). The rows already shown stay, as the
  record of that scan.

## Data Protection

Status: check, backup, restore and count-based rotation are implemented in `namisync/db/maintenance.py`, met for the pair in
`namisync/workflows/database_maintenance.py`. The CLI commands `namisync check`,
`namisync backup` and `namisync restore` use them
([COMMANDLINE](COMMANDLINE.md#maintenance-commands)). The service of
an open desktop runs all three too, from its Database page
([DESKTOP_UI](DESKTOP_UI.md#locations-and-database)). Tests:
`tests/database/test_maintenance.py`, `tests/database/test_database_leftovers.py`,
`tests/workflows/test_database_maintenance.py` (real child processes),
`tests/interfaces/test_open_desktop_maintenance.py`,
`tests/interfaces/test_cli_maintenance.py`, `tests/interfaces/test_cli_leftovers.py`
and `tests/interfaces/test_cli.py`.

- **The CLI** calls the pair operations below through the service, before any
  database is opened, on the pair as found: it never migrates, completes or
  creates, and it creates no folder. Its output and exit codes are
  [COMMANDLINE](COMMANDLINE.md#maintenance-commands)'s.
- **Pointers to the commands.** A damaged database refused at cold admission
  or by an update (`DatabaseDamagedError`) and a backup that fails verification
  because its source is damaged say to keep the files, and the command line adds
  (the desktop gives the same steps as lines that name the databases): run
  `namisync check` to see which database is affected, and with a backup made by
  `namisync backup`, `namisync restore <role> <backup file>` replaces it and
  keeps the damaged files beside it. A backup refused for foreign key
  violations names them and gives the same directions. None suggests
  resetting or deleting, or free space, and the admission text stays
  path-free.
- **What changed is the result's, not the text's.** Maintenance refusals and
  failures (restore refusals, the ledger pair rule, `backup-failed`,
  `restore-failed`, `restore-unconfirmed`, `database-in-use`) do not end
  their guidance by saying that nothing changed, and do not name the file a
  call kept: the result carries both (`DatabasePairRestore.kept`,
  `DatabasePairBackup.backups`, the reason). An incomplete set-aside rollback
  names each file at its actual path. The result carries the set-aside main.

- **Mechanism.** Each pair call holds both exclusive maintenance claims,
  ledger first, for its whole run, as migration does; there is no dispatcher
  session. Every db operation, rotation included, requires its database's held
  exclusive claim. Every run whose audit is healthy holds the ledger's and
  History's shared claims from admission until its observer closes, so none
  runs beside maintenance ([limits](#maintenance-claim)), new work is refused at admission,
  and no run straddles a moment at which both claims are held. Times are read
  from the clock once both claims are held.
- **Check** reports the pair contract and each role in any pair state. Each
  database is classified without writes (the cold probe), then, for its role
  at the current or older version, `integrity_check` and `foreign_key_check`
  run, at most 20 problems in all. States: `ok`; `foreign-key-violations`
  (admitted, `integrity_check` passes, `foreign_key_check` reports rows, which
  are listed; backup refuses it and restore sets it aside); `missing` (stray
  sidecars are listed, and what to do with files that may hold its records);
  `damaged` (SQLite damage, undecodable schema text, a failed `integrity_check`,
  or a `-journal` beside the main); `older`; `newer`; `wrong-role`;
  `unsupported` (reset required, such as an old-shape schema-5 ledger);
  `is-backup` (a backup copied into place, current or, from ledger v5 on, older;
  never reported as `older`); `unavailable`. Violations found beside another
  state are listed under it; beside `older` they mean an update refuses the
  database as `database-damaged`, and the CLI says so. Each role's result also
  says whether it was classified as 0.1.0's version (`released`), kept when
  SQLite's checks then fail, so the CLI offers restore for a `damaged` or such
  an `older` role only as the update's refusal does: never for a 0.1.0 database,
  which no `namisync backup` copied. An `unsupported` role's problem says only
  what was found: which databases a reset discards is the pair contract's
  decision, once the other role is classified.
- **Files beside each database.** Under the same
  claims check also lists, per role, by name alone (`find_database_leftovers`
  in `db/maintenance.py`, never opening a file or following a link, regular
  files only), in the database's own folder, where every writer puts them:
  - *Temporaries* named `<main name>.<kind>-<16 lowercase hex>.tmp`, kind
    `backup` (`namisync backup`, and restore's pre-restore backup), `create`
    (a missing database), `restore` (the restore image) or `migration` (an
    update's backup copy), with any `-journal`, `-wal` or `-shm` SQLite left
    beside one. Each writer holds its database's exclusive claim for as long
    as its temporary exists, removes it on any failure it survives, and never
    reuses a name; check holds that claim while it lists, so every listed
    temporary is abandoned for good, by a process that was killed or lost its
    machine, and the CLI says to delete it to reclaim the space with no
    condition about other processes. A NamiSync before these writers (0.1.0)
    never made such a name.
  - *Update backups* named `<main name>.backup-v<version>-<UTC stamp>Z`, with
    the version and time read from the name and the size from the entry,
    given as facts only ([Migration limits](#migration-limits)).

  The same listing returns *maintenance backups* in rotation order, including
  the copies kept before restore. It reads the time from the name and size
  from the entry. Like rotation it requires a real date. Listing ignores the
  database name's case. A name does not prove a usable backup: only
  restore's own validation does. Check does not show them; the Database page lists
  them with the update backups, and a restore there looks its name up in a new
  listing under both claims (`listed_backup`), refusing `backup-gone` otherwise.

  None of these changes a state, the pair contract or the exit code.
  When files that may hold its records remain without a main
  ([A missing database](#a-missing-database)), check, the
  `target-inconsistent` refusals and reset's `target-missing` consider only the
  newest UTC stamp across regular `.replaced-` and `.replaced-reset-` mains. A
  tie or a sidecar suffix present both live and beside that main rules out the
  suggestion, with no fallback to an older stamp. Names alone cannot prove a
  match. For an interrupted replacement the PowerShell commands copy that main's
  sidecars first, then the main, preserving every kept file. They end with
  `namisync check` on the selected pair before any other use. Nothing is copied
  automatically. With no live sidecar in its way, restoring a backup is offered
  as well. The other database's files (even at custom paths matching these names)
  are excluded. A folder that cannot
  be listed is never reported as an empty one: check leaves that role out of
  `files`, a missing main there is `unavailable`, and the Database page says it
  could not be listed. Ownership records and automatic removal are
  not part of this. The desktop's Database page lists the same files while
  tasks run (`list_pair_leftovers`), each role under its own shared claim held
  only for the listing. That keeps the guarantee: no exclusive claim is held
  beside a shared one, so no writer's temporary can exist meanwhile. A role
  another operation holds exclusively is reported as such, with nothing listed.
  Tasks take the same shared claims and are never refused by it; an exclusive
  request from another process in that moment (`check`, a forget) refuses as in
  use and succeeds when repeated.
  Under each listing's shared claim, `current_database_files` also reads
  the main file's size and modified time and the WAL's size. It uses
  non-following metadata reads on the resolved paths and opens no SQLite
  connection. A missing file differs from one with zero bytes. An unreadable
  or nonregular entry yields unavailable metadata for that file alone.
  A modified time outside the supported [scalar domain](DEFENSE.md) leaves
  the size available. Writers can change either file during a listing.
  These observations supply display information only and never establish
  database health or change eligibility for maintenance.
- **Delete one listed file** on the Database page uses the same listing
  and maintenance claim. An abandoned temporary identified as above can
  be deleted individually, including a listed temporary sidecar. Selecting
  one never deletes its neighbors. Maintenance backups, including pre-restore copies,
  must meet rotation's filename and regular-file rules. Update backups and
  replaced sets are excluded. For desktop deletion only, a non-following
  metadata read binds the review to the role, path, volume, file index,
  creation and modification times and size. Missing identity, multiple
  links or a reparse point preclude deletion. No content scan is needed.
  Under the owning database's exclusive claim the workflow lists again,
  protects the peer and its sidecars and checks the match immediately
  before unlinking one file. Like rotation, this assumes no outside
  substitution after the final check. No History write or rotation follows.
- **Backup** needs a ready pair and backs up the ledger, then History, at one
  cut time. A read transaction binds each source's contract, counts and
  copy to one committed snapshot, even beside an outside WAL writer.
  A read-only connection copies the source with the SQLite backup
  API into an exclusively created temporary beside it, which is switched to
  rollback-journal mode so it stands alone. A ledger copy, and only the copy,
  gains one `backup-cut` row naming its own instance at the cut time. The copy
  is verified (the content check below; the current reader contract, which for a
  ledger must end in exactly `LedgerIsBackup`; every table's row count equal
  to the source's, `ledger_lineage` one more; the cut naming the copy's
  instance), flushed and renamed, never replacing a file, to
  `<main>.backup-g<generation>-<UTC yyyymmddThhmmss + microseconds>Z`.
  Under the exclusive claim, both backup and pre-restore publication use
  one plus the highest generation in matching names for this database,
  starting at one. This scan skips the other live database and needs no
  file metadata.
  The number orders files only and can be reused as files disappear.
  Migration publishes
  through the same helper (`publish_verified_copy`). The source main is never
  written; the read-only connection may leave SQLite's own `-wal` and `-shm`.
  A failure publishes nothing for that role and rotates nothing. A ledger
  backup published before History's failed is kept and reported. A rollback
  journal is named at admission. A SQLite lock calls for waiting, distinct
  from damage, foreign key violations and a destination write failure.
- **One content check.** Backup verification, restore-source validation and
  restore-image verification apply the same check (`_content_fault`):
  `integrity_check` passes and `foreign_key_check` reports no row. So every
  published maintenance backup is one restore accepts, and a copy restore
  would refuse never enters rotation to displace one it accepts: a database
  with foreign key violations is not backed up (`backup-failed`).
- **Rotation** keeps three backups per database and runs only after both new
  backups are published. Its population is regular files (not links,
  junctions or directories) beside the main named
  as above with ASCII digits and no leading zero in the generation. Keep the
  highest generations first. Older `<main>.backup-<stamp>Z` files follow
  in descending timestamp order without renaming. Only those older names
  require the exact case of the main name for rotation. Rotation never removes
  or counts either live database main, which a custom path
  may name like a backup of the other role; it reports each failed removal,
  apart from a folder it could not list, and never raises. Migration backups
  (`.backup-v<N>-…`) are never rotated: they are the only way back to the
  version that wrote them, and restore refuses a 0.1.0 one; check lists them.
  Temporaries, `.replaced-*` sets and every other name are left alone.
- **Reset** (command line only) starts one database empty. Close NamiSync
  first. Both claims cover review through confirmation of the published
  image. The review token covers the role, path, check state and the identity
  and contents of the main, `-wal` and `-journal`. Readers can change the
  `-shm` index without changing the reviewed data. The review includes the
  problems check found. A missing, unreadable, newer or
  wrong-role target is refused. Update a healthy older one first. A ledger
  reset also refuses a newer or misplaced History.
  - An `ok` database gets a verified, restorable copy named
    `<main>.archive-<stamp>Z`, with a ledger cut as for backup. It takes no
    generation and is never rotated or removed. Restore's in-place copy
    publishes the empty image. A new ledger has a new instance and empty
    lineage. No ledger was missing and no earlier run belongs to this one.
  - Otherwise restore's renames keep the files as
    `<main>.replaced-reset-<stamp>Z` with each sidecar's suffix. These
    files can be damaged. Check lists both kinds by name, including any
    sidecars moved before an interruption. Keep the whole set.
  - Only a confirmed reset gets an advisory `reset` run, recorded after
    releasing the claims as for restore. The subject names the role and
    the source names the kept file. A new History starts with this run.
- **Restore** replaces the ledger or History, one per call, from a backup at
  the current schema or, for a ledger, at v5 or later but older (user
  decision: the backup taken just before an update is the one
  most likely needed after it); the pair need not be ready. The backup must
  be a standalone regular file (no `-wal` or `-journal` beside it) that
  passes the content check and classifies as a database of the role at the
  current version or at a frozen one a step migrates from, its own pinned
  topology and metadata included, read without writes. A ledger must also
  carry a `backup-cut` naming its own instance, so a `namisync backup` copy
  and a migration backup from v5 on are accepted alike, and the backup's
  identity is fixed before anything changes. Refused with nothing changed:
  `backup-unavailable`, `backup-damaged` (failed `integrity_check` or foreign
  key violations), `backup-wrong-role`, `backup-newer`, `backup-unsupported`,
  `backup-older` (a NamiSync 0.1.0 database, ledger v4 or History v8, such as
  a 0.1.0 migration backup) and, for a ledger, `backup-unstamped` (no
  `backup-cut` naming its own instance: a hand copy, at any version).
  The live database is then checked: a database of another role is
  `target-wrong-role`, sidecars without a main `target-inconsistent`, and an
  unreadable one `restore-failed`, all with nothing changed.
  The image `<main>.restore-<random>.tmp`, created exclusively, is a copy of
  the backup. In one transaction, with foreign keys off, an older backup
  takes every step to the current version through `run_steps`, each checking
  its own post-conditions (instance, lineage, `sqlite_sequence`, row counts)
  against the copy it starts from; then a ledger image gets a new instance id
  (`new_instance_id()`) and keeps every lineage row, so the backup's own cut
  becomes its predecessor row; History has no lineage. No
  migration backup is made of the image, and the backup file is never
  changed. The image is verified apart from the source (the content check,
  the full current reader contract, so no longer a backup and at the current
  topology, lineage equal to the backup's, the new id in no lineage row)
  and flushed. Both image and publication checks require every original
  table's count unchanged and each added table present and empty. A failed
  step post-condition or image check is deterministic, so
  it is `restore-failed` with direction to keep the backup and report it,
  never space or access advice; an in-place retry still makes a pre-restore
  backup first. The result's `updated_from` names the backup's version when
  it was updated, and the CLI says so. When the backup named is the very
  file at the database path (a backup moved into place), setting the
  database aside moves the backup's only copy to the `.replaced-` name; the
  result's `source_moved_to` names it and the CLI calls it the backup, to be
  kept.
- **The pair rule.** A ledger is restored beside a History in any state but
  two, refused before anything is written: `history-wrong-role` (History's
  path holds another role, where the paths look swapped, or a role this version
  does not know) and `history-newer` (it
  points to the NamiSync that wrote it). A restored ledger never stamps a
  0.1.0 History's runs, since only a ledger the same upgrade call migrated
  from 0.1.0 does ([Ledger instance and ids](#ledger-instance-and-ids)), so a
  damaged, unsupported, unreadable or 0.1.0 History does not block it, and a
  user with both roles damaged can repair either first (user decision). One refusal is advice rather than protection: when the live
  ledger checks `older` with no problem listed beside a History that checks
  `older` with no problem listed or `ok` (a healthy older pair, or a ledger
  v5 beside a current History), the restore is refused
  with `pair-older` and direction to start NamiSync, or run a sync or
  inventory command, once to update the pair (or the ledger, when only it is
  older), then restore if still needed, because replacing a readable ledger
  that only needs updating is almost certainly a mistake. The ledger's version
  is read first without SQLite's checks (`database_is_older`), so a current
  ledger, the usual case, gets no integrity pass beyond restore's own check
  of its target. Any other ledger
  target beside an older History, missing or
  damaged included, goes on to the target checks above, which still refuse
  an unreadable one as `restore-failed`. History itself is restored beside a
  ledger in any state: a
  restored History is already stamped, nothing stamps it again, and a ledger
  updated later takes an instance none of its runs carry. A restore beside a
  missing or older database leaves the pair `incomplete` or
  `migration-required` until the next start completes or updates it
  ([One database missing](#one-database-missing)).

- **No backup, no change** decides how the image is published:
  - For a live database that checks `ok`, restore and reset first refuse
    any read-only main or sidecar (`target-read-only`) before writing any
    copy. The refusal names every file whose attribute needs clearing.
    A writable database is backed up as above without rotation, so a restore never
    deletes its own source; a failure is `backup-failed` and nothing is
    restored. The SQLite backup API then copies the image into the live main
    as one destination write transaction that commits at its end. The main
    keeps its file, WAL mode, pinned handles and idle connections, so this
    runs beside an idle desktop without exclusive access. Readers keep their
    snapshot until the commit; idle connections read the new content at their
    next transaction, their statements re-prepared; a
    `DatabaseConnectionOwner` still validates, and the runtime's next
    instance read returns the new id, so a plan made before is refused at
    start. A lock refusal between copy steps aborts the copy as
    `database-in-use`, nothing restored. While the copy's transaction is
    open, a cold reader can see the previous committed state. The exclusive
    claims still refuse new work during the restore.
  - Any other live database (foreign key violations, which no backup of it
    would restore; damaged, older, newer, unsupported, a backup in place, a
    stray `-journal`) needs every other handle closed
    (`require_no_open_handles`, otherwise `database-in-use`), checked before
    any write and again just before the renames. A caller that itself keeps
    the database open says so (`held_open`) and is refused as
    `target-held-open` before any write, with direction to close NamiSync and
    restore from the command line. The service adds the exact line as the
    result's `command`, for a page to offer as a copyable line of its own,
    composed as every command the desktop shows
    ([INTERFACES](INTERFACES.md#database-guidance)). Restore renames the main
    to `<main>.replaced-<stamp>Z` first, then moves `-wal`, `-shm` and
    `-journal` with their suffixes intact. Reset uses the same order.
    If a rename fails, moved files return in reverse order. The main returns
    only once every sidecar is back. A failed first rename or complete
    rollback is a plain failure. The image, converted to the WAL header
    with no sidecars left (a stray
    `-journal` beside a main is a permanent `inconsistent-pair`), is renamed
    into place.
  - A missing database with no sidecars receives the image by rename.

  No rename replaces a file. A fresh cold read then confirms the current
  contract, every table's row count against the backup (History has no
  instance id, so its counts tell restored content from replaced) and, for a
  ledger, the new id. A failure after the point of no return is
  `restore-unconfirmed` (each interface directs to check), never reported as
  unchanged. When a backup or set-aside main remains after a refusal or
  failure, the result names the kept file. A failed rollback is unconfirmed
  and names each file at its current path.
  Only temporaries the call created are removed.
- **What a kill leaves** (tested at each stage). Inside an older backup's
  steps in the image (in place or set aside), the live database as it was,
  with the image and its rollback journal left as a crash's temporary. In
  place: the old database
  after the pre-restore backup, after the image is written and mid-copy (the
  uncommitted WAL frames are discarded at the next open), the new one after
  the commit. Set aside: the damaged database while its set is still in place
  and no live main until the new one is published. With any sidecar still
  in place, admission refuses `inconsistent-pair`. Restore and reset refuse
  `target-inconsistent` until manual recovery. Once the entire set is aside,
  `check` and reads still name the kept files, and rerunning the restore works.
  A start, sync or inventory then creates an empty database beside them. A
  crash's image temporary stays, is never reused, and check reports it.
- **A completed restore is recorded in History** (user decision) as one `restore` run, from the desktop's service and from
  `namisync restore` alike. Check and backup are not, nor is a restore that
  was refused, failed or could not be confirmed.
  [HISTORY](HISTORY.md#incomplete-runs) owns the run's fields.
  - The runtime opens and ends the run after the restore was confirmed and its
    exclusive claims were released, since recording takes History's shared
    claim. So a run with no recorded end, left by a kill between the two, is
    still of a restore that happened.
  - It is advisory, by the same recorder as [forget's](#forget): whatever
    History does, the restore stands and is reported as completed. The result's
    `history` says `recorded`, `partial` or `not-recorded`, with the run, the
    problem and what to do about it. A missing History is not created, and an
    older, damaged, held or unwritable one is left as it is. The record is two
    writes, its opening and its end, and each that meets another program's
    lock can delay the result by History's write retry.
  - The stamp is the ledger's instance as the restore itself had it, under
    both exclusive claims, never read again later: the new instance of a
    restored ledger, or that of the ledger beside a restored History, at any
    version that has one. A History restored beside a ledger that is missing,
    0.1.0 or cannot be read,
    leaves the run unstamped, and it then reads as `unrecorded`
    ([Ledger instance and ids](#ledger-instance-and-ids)).
- **From an open desktop** the service runs check, backup
  and restore with both connection owners adopted, both readers and the
  History writer open and both files pinned.
  - *Locks.* The service's `_claims_lock` runs its window's forget, purge,
    leftover listing, deletion, check, backup and restore one at a time, so none refuses
    another as in use. Ordinary window close waits for its holder once
    the exit decision is final. Preparing to exit leaves maintenance open.
    Windows owns the cutoff at session end
    ([INTERFACES](INTERFACES.md#logging-and-host-startup)). The runtime's `_database_pair_lock` guards the two
    owners (one adoption per role, classification against them, creation and
    update before they exist, their close) and is not held across a
    maintenance run, so reads and admissions never wait for one.
    `_maintenance_lock` is, and across a restore's History record; `close`
    takes it before it ends anything, so closing waits for both. A first
    adoption does not wait for a run and meets it as another process would;
    the desktop adopts both owners before it accepts a command, and a CLI
    maintenance command adopts none before its run ends (a restore's History
    record then adopts History).
  - *The window's ledger references.* A ledger restore refuses as `tasks`,
    under both claims and before anything is read or written, while the window
    holds anything read from the ledger, whatever the location (user decision): a start being admitted, a session not yet terminal, a
    retained plan, an Inventory view (settled into its task or not) or an
    integrity result. The result's `tasks` name each task and its kind from
    forget's own read (`_task_references`). Claims refused as in use are
    answered the same way when the window holds any, so its queued, running
    and paused work is named. An ended task that holds no location (a failed
    plan, a scan that found none) does not block, nor do Setup's remembered
    folder choices, which are no task
    ([Maintenance Claim](#maintenance-claim)). A History restore is
    refused by sessions' claims alone; check and backup have no such rule.
  - *Starts.* From before that read until the restore ends the service admits
    no session of any kind ("The ledger is being restored in this window. Try
    again when it finishes."). A task start (`start_task_*`, the only starts
    the desktop uses) reads location ids before its admission, so one that
    began before a restore completed is refused too ("The ledger was restored
    in this window while this was starting. Choose the folder again, then
    start again."). A start made directly on the service, as the CLI's are, is
    not.
  - *Readers* keep reading the database as it was until the copy commits, then
    the restored one; none waits or fails on the copy's lock.
  - *Duration.* Linear in the ledger's size
    ([PERFORMANCE](PERFORMANCE.md#database-maintenance)).
- **Limits**, disclosed and not defended under
  [DEFENSE §2.5](DEFENSE.md#25-proportional-defense) and
  [§7](DEFENSE.md#7-quantitative-evidence-and-measurement-authority):
  - The window's own forget or purge review takes a shared claim on History for
    a moment to see whether it can record, so maintenance started in that
    moment refuses as `database-in-use`.
  - The cut is compared as recorded wall-clock UTC, so a clock set back
    across it misplaces runs near it.
  - A kill, or a handle opened in the instant between the sidecar renames and
    the main's, can leave the main in place without its sidecars, and a rerun
    then judges the main alone, splitting the kept set across two stamps. If
    the main alone checks `ok`, the rerun restores in place over it, after
    a pre-restore backup of it, so its own committed `-wal` stays kept under
    the first stamp, apart from the database it belonged to. No file is
    deleted, but that `-wal` is rejoined only by hand.
  - A page-size mismatch between image and live database is SQLite's own
    refusal of the copy, reported as `restore-unconfirmed` although nothing
    changed. A foreign writer holding the WAL lock can leave the check and
    pre-restore backup readable but abort the copy (`database-in-use`).
  - Space, a diagnostic and not a measured bound: a restore needs about three
    times the database's size beside it (the pre-restore backup, the image
    and the copy's WAL); beside an idle desktop the WAL is not checkpointed
    and the confirming cold read copies the main and that WAL to a private
    snapshot, so the peak is higher. Running out of space at confirmation
    reports `restore-unconfirmed` after a completed restore.
  - A plain file copy of a ledger put back by hand keeps its instance and
    cannot be detected; only a backup copied into place is refused. It can
    reuse a location id, and History may then name the wrong folder.

Still accepted but unrealized: an optional second-volume backup requires its
own custody. Export/import validate versions and never overwrite the live
database without a verified backup and atomic replacement path. Trash
retention is filesystem-domain maintenance but uses ledger/history evidence
and capacity planning; undo creates an ordinary reviewed plan.

## Expectations Of Other Modules

- Core supplies canonical keys, ids, evidence, commands, UTC clock protocol, and
  schema-neutral domain types.
- Scanner/planner/executor/verifier never open ledger connections directly.
- Workflows request typed repository snapshots and submit writes through
  recorder.
- Dispatcher writes only its separate session store behind `SessionStore`; it
  never imports this package under the import law.
- Interfaces access typed application/workflow reads, never raw SQL or database
  paths hidden from test overrides.
- History has an independent connection/schema/failure domain and no foreign key
  to the ledger.
