# Command-Line Interface

Status: reviewed `sync`, retained `history`, M1 location-centric
`inventory`/`baseline`/`verify`/`rebaseline` and the M2 database maintenance
commands `check`/`backup`/`restore` are implemented through the shared
interface service. Optional execute-to-verify, final typed result
classification, explicit location binding, isolated ledger/history overrides,
`sync` commit tokens (M2-B12a), run-scoped `verify --run` (M2-B12b),
`--json` machine output (M2-B12c), `sync` operation selection with per-run
plan options (M2-B12d), the ledger commands `settings`, `recent`,
`missing`, `inventory --no-refresh` and filtered `history` (M2-B12e),
`locations`, `forget` and `purge` (M2-B3a) are active. The CLI has no queue
commands (M2-B8).

## Entry Points

`namisync` and `python -m namisync` execute the same `main()` and read real
`sys.argv[1:]` when no explicit test argument is supplied. Tests exercise both
real process entry points. No command is reachable only through injected argv.
Before parser construction, the CLI bounds the complete argument vector to
65,536 UTF-8 bytes, including one separator byte between arguments. Non-string
or non-UTF-8 arguments and a first-excess vector receive the same non-reflecting
usage refusal; no rejected argument content enters parser diagnostics.
The GUI launcher uses the same dependency-free admission before constructing
its `--data-dir` path or GUI request, for both separated and equals spellings;
it reports refusal through the native startup dialog with exit `2`.
The CLI delegates process composition, session observation, and typed result
classification to `interfaces/service.py`; it does not construct a dispatcher
or workflow runtime.

No-subcommand `namisync` and `python -m namisync` print usage, point to
`namisync-gui`, and exit nonzero. Nothing runs implicitly. `namisync-gui` is
the GUI-subsystem launcher for the sole
desktop implementation and retains no console window.

## Commands

### M0

- `namisync sync SOURCE TARGET`: run the plan session, render complete review,
  collect explicit commitment between sessions, then submit execution and render
  item/summary results. With `--plan-only` it stops after the review and prints
  a commit token; with `--commit TOKEN` the commitment is that token
  ([Commit tokens](#commit-tokens)).
- `namisync history [RUN]`: list retained run summaries or render one summary
  and stream its typed item detail in bounded database pages.

Recent-run listings include blocked/deferred exception counts and history
duplicate/rejected receipt counts, so a filesystem-completed safe subset or a
degraded audit is not mistaken for a clean full sync; run detail shows each
canonical item path and reason. For an integrity error without a reason,
human-readable History shows its detail when available. JSON retains
the null reason and separate detail.

`sync` accepts a one-plan `--deletion-policy trash|additive` override,
`--verify-after-copy`, `--database PATH`, and `--history-database PATH`.
By default, planning uses the saved settings. A deletion policy override
replaces only that plan's deletion policy and leaves its filters,
trash-on-update, preservation, and casing settings unchanged.
`--verify-after-copy` keeps successfully published copy/update/move-update
files under the same session and volume custody for immediate readback.
CLI sync requests that readback only with the flag, regardless of the
saved desktop `verify_after_execute` setting.
`--plan-only` and `--commit TOKEN` are described under [Commit
tokens](#commit-tokens), the selection options and the other per-run plan
options under [Selection and per-run options](#selection-and-per-run-options),
and `--json` and `--operations-file PATH` under [Machine
Output](#machine-output). `history` accepts `--limit N` for `1..256`
summaries, the filters under [Ledger Commands](#ledger-commands),
`--database PATH` and `--history-database PATH`. Omit an option to use
its default. Relative paths and extended drive paths (`\\?\`) select
the same files as their ordinary absolute spellings. Use a local drive
for both databases. UNC paths, including administrative shares, fail
before either folder or claim is created. Every command rejects empty values for these options,
C0 controls and names ending in a dot or space
as an input error (exit `2`, `database-path-invalid`). Neither
database path may be at or below the other's main, claim or SQLite sidecar
(`.claim`, `-wal`, `-shm` or `-journal`). Each database folder also reserves
`recovery.db` with its claim and sidecars. Keep `settings.json` and
`presets.json` beside the ledger free for use as files. Another spelling
or a hard link of one file counts. Using a reserved file as a folder is
a configuration error (exit `2`) before
any database folder or file is created. For `sync`, both
database files must be distinct and outside the managed roots; defaults are
the local
`%LOCALAPPDATA%\NamiSync-Development\ledger.db` and
`%LOCALAPPDATA%\NamiSync-Development\history.db`. Only the packaged
(`sys.frozen`) release defaults to `%LOCALAPPDATA%\NamiSync`; a source run
reaches those files only when `--database` or `--history-database` names them.
Semantic defaults live in `settings.json` beside the selected ledger, so an
explicit `--database` also selects an isolated sibling settings file.

Mutating commands require the coordinated database pair. Standalone history
remains deliberately read-only and may inspect one current history database
without a ledger peer. CLI history
summary/detail output renders a persisted review-fact limit as typed durable
history truth, gives the same narrow-roots or resolve-scan/preflight guidance
as the desktop, and never reconstructs the refusal from diagnostic text or
shows a presentation-only omission as history. `DATABASE.md` and `HISTORY.md`
own the persisted consequence; `BRIDGE.md` owns the shared protocol shape
and `DEFENSE.md` §1.3 owns the scalar wall.

The current databases are ledger v7 and history v12 ([DATABASE](DATABASE.md#persistence-versions)).
Opening any ledger v1-v3 database, any history v1-v7 database, a v4/v8 file
with a pre-release contract id, or a current-version file with missing or
mismatched metadata fails before schema mutation with an instruction to close
NamiSync and manually archive or delete that database main and its SQLite
sidecars, then rerun the command. Beside a database that validates as current
or older and supported, the instruction names only the unusable file's path, says to keep the other
database's path as it is, and that the next sync or inventory command creates
a new one, or `namisync restore <role> <backup file>` replaces it; only when
both are unusable does it name **both** mains. A database written by a newer
NamiSync is refused with direction to use that version, never with that
instruction. A ledger given as `--history-database` or a history given as
`--database` is refused with `<role>-wrong-role` and direction to check the two
paths, which look swapped; a file whose role this version does not know is
refused the same way, with direction to check its path. A ledger that is a
backup copied into place by hand is refused with `ledger-is-backup` and
direction to keep the live set together and restore from a separate backup
with `namisync restore ledger <backup file>` ([Maintenance
commands](#maintenance-commands)). If the only intact backup was moved
into place, close NamiSync and copy that backup to a fresh name without
a neighboring `-wal` or `-journal`. Keep the original set for inspection
if its contents are uncertain. A backup from an
earlier version (ledger v5 on) is refused so before it would be updated, and
no backup is written. Commands never
delete either database or rebuild one from the other. If SQLite reports that a
file is damaged or unreadable as a database, the command names the affected
role and directs you to keep both databases and their sidecars for inspection,
to run `namisync check` to see which database is affected, and, given a backup
made by `namisync backup`, to run `namisync restore <role> <backup file>`, which
replaces it and keeps the damaged files beside it. That text names no path and
never advises deleting or resetting. An update that finds the database it is
about to update damaged (damage the read-only check could not see, in its
tables or indexes, or rows that refer to rows that are not there) refuses the
same way, `Database pair refused: database-damaged.` with exit `3`, and its
text adds the database's path and what SQLite found; for a database NamiSync
0.1.0 wrote it stops before the restore step, since no backup made by
`namisync backup` can exist for one.

Before the first sync or location command admission, the CLI calls the shared
read-only database-pair preflight. A pair written by an earlier version of
NamiSync (0.1.0, ledger v5 or v6, or History v9 through v11) is then
migrated before the command proceeds, but only once the command's roots are
admitted with both databases outside them: a refused root or `--path`, a
nested sync pair or a database inside a root reports its usual input error and migrates
nothing. With `--location-id` the root is known only from the ledger, so the
pair migrates first. Nothing after this point migrates: if the check itself
fails transiently and the command's own admission then succeeds, the command
ends with exit `4` and `<Command> could not start: database pair refused
(pair-older).` followed by the migration direction, and running it again
migrates. One line on standard output names what migrated and its
backups; a database that needed no update is not named or backed up. For
example, a 0.1.0 pair, then a pair with a ledger v5 beside a current history:

```text
Updated the ledger (v4) and history (v8) databases written by an earlier version of NamiSync; backups kept at: <ledger backup>, <history backup>
Updated the ledger (v5) database written by an earlier version of NamiSync; backup kept at: <ledger backup>
```

A commit token reviewed before the update still matches after it, since the
update keeps the ledger's instance.

A 0.1.0 history joins a ledger only when the same command updated that
ledger from 0.1.0. Beside a ledger that was already current (a fresh one, a
restored one, one created because it was missing, or one an interrupted
update already finished) its runs are left as an earlier ledger's; `history`
marks them `(earlier ledger)` ([DATABASE](DATABASE.md#ledger-instance-and-ids)).
The update line does not say which case applied.

A pair with one database missing (the other present with no stray sidecar of
the missing one, which stays `inconsistent-pair`) is completed at the same
point and under the same placement rule: the missing database is created new,
after the present one is updated if NamiSync 0.1.0 wrote it
([DATABASE](DATABASE.md#one-database-missing)). A lone 0.1.0 history keeps its
runs unstamped, so they belong to an earlier ledger. Unlike migration, a
command given `--location-id` never completes the pair, because no root is
given to check the new database's path against, even when a database goes
missing while its update is starting: it exits `3` with `Database
pair refused: <role>-missing.`, directs you to run a sync or `namisync
inventory ROOT`, or start NamiSync, once, and changes
nothing. `forget` and `purge` are the exception for History alone: beside a
usable ledger they proceed without it ([Ledger Commands](#ledger-commands)).
One line on standard output per created database follows any
migration line:

```text
Created a new history database at <path> because it was missing; the existing ledger is kept.
Created a new ledger at <path> because it was missing. The existing history is kept; its runs are shown as belonging to an earlier ledger.
```

If the check fails transiently and admission then meets the incomplete pair,
the command ends with exit `4` and `<Command> could not start: database pair
refused (ledger-missing).` or `(history-missing).` with the completion
direction, and running it again completes the pair.

A refused pair returns exit `3` with `Database pair refused: <reason>.` and
its guidance, then, for custom database paths, the line naming them
([Maintenance Commands](#maintenance-commands)). While database maintenance holds either database of the pair, sync execution and the
four location commands are refused at admission: they print
`Execution refused:` (sync) or `<Command> refused:` with the maintenance
message (new work is refused, not queued; wait, then start again), exit `3`
and start no run. Planning and review still run beside a ready pair, since
they write neither database; while the pair's files are being created or
restored, planning is refused the same way (`Planning refused:`). The same
holds when neither database exists yet and the command would create them, or
another command is creating them: it prints the claim's wait-and-retry
message (in use, or maintenance in progress), exits `3` and leaves no
database file of its own. A refusal at admission or
because another NamiSync process, of any version, has either database open or
holds its claim leaves every existing main and sidecar byte unchanged. Any
update refusal leaves the databases' contents as they were, but not every
file: an empty `<database>.claim` may appear beside each database, and a
refusal met once the update has opened a database (`database-damaged`,
`backup-failed`) may leave an empty `-wal` where there was none. A migration that fails after its backup was
published (`migration-failed`) normally leaves the old main file, the published
backup, and a WAL grown by a discarded tail. When the failure was in the final
commit itself, the update could not be confirmed and the database may already
be the new one; the message says so, and the next start checks again.
When the update's backup failed verification, the database itself is
damaged (the backup is a page-for-page copy) and the refusal is
`database-damaged`, as above; `backup-failed` means the backup could not be
written, and says to check write access and free space. Neither publishes a
backup. A ledger
that had already migrated when History's own step failed stays migrated, and
the next command finishes the history, with its runs as an earlier ledger's. A v0.1.0 main file copied without its
`-wal` migrates as the empty database it is, since v0.1.0 keeps its committed
rows in the `-wal`. A fresh sync pair remains
absent through planning and declined review, then is initialized together only
after explicit execution commitment. Inventory and integrity initialize a fresh
pair during workflow preparation, before their audit observer can open history.
The standalone `history` command is read-only and deliberately exempt, so an
existing history database remains inspectable when its ledger peer is missing.
It never migrates or completes a pair: a history written by NamiSync 0.1.0
exits `3` with `History admission refused:` and direction to start NamiSync,
or run a sync or inventory command, once, which also creates its ledger if it
is missing. With only a ledger present it prints `No retained history runs.`
and creates nothing. When files beside a missing history may hold its records
it exits `3` with `History admission refused:` instead. When database options
were given, a `History admission refused:` refusal ends with a line naming them.
With `--database`, or both, it is `This command was run with <options>. Add the
same options to any NamiSync command above.` With `--history-database` alone it
names that option, says no `--database` was given, and says any command above
must also name this History's own ledger with `--database`, since otherwise it
pairs the History with the default ledger; it suggests no ledger path. A path
the line would show with `[U+XXXX]` markers is described, not quoted, as for the
[maintenance commands](#maintenance-commands).

`history` reads the ledger only to mark which runs belong to it, by the read
rule in [DATABASE](DATABASE.md#ledger-instance-and-ids), and never refuses or
blocks History over it. It reads the ledger named by `--database`, or the
default ledger when neither database is named; with `--history-database`
alone it opens and probes no ledger. A listed run recorded against an earlier
ledger ends with `(earlier ledger)`, and a restore or reset run recorded while no
ledger could be identified with `(ledger not recorded)`, whatever ledger there
is now (`ledger_membership` `unrecorded`). When membership is unknown, one line
on standard error precedes the list: `Ledger membership is unknown: no ledger was
given, only --history-database.` or `Ledger membership is unknown. Could not
read <path>. If the ledger is busy, retry when other work finishes.`
Run detail adds `Ledger: current`, `Ledger: earlier
(recorded against an earlier ledger; its ids are not looked up)`,
`Ledger: not recorded (no ledger could be identified when this restore was
recorded)` (or “this reset” for a reset) or `Ledger: unknown (ledger not read)`.
A prune has no ledger label in the list. Its detail says `Ledger: not used`.

History listing reads summary rows without decoding event detail. `history RUN`
prints terminal axes when finalized or an explicit incomplete state/phase and
committed watermark when no terminal row exists, then requests
item pages of at most 256 rows through the summary's fixed held-item-count watermark.
Detail memory remains page-bounded, and an incomplete history row does not
claim that filesystem execution can resume.

Live event-v5 terminal summaries carry no item array. After a healthy sync or
integrity terminal, the CLI therefore reads the same fixed finalized item
watermark for canonical itemized output; if audit is degraded it uses only the
item events actually observed live.

For noninteractive use, mandatory review cannot be waived by a casual `--yes`.
A commitment binds plan fingerprint plus exact selection digest; no flag
combination plans and executes in one unreviewed invocation. The CLI has no flag
that releases the desktop's queue, and its runs never join that queue. A
run that needs a volume another NamiSync process holds waits for its release
or the holder's exit. Ctrl+C during the wait cancels that session before it
starts. The CLI identifies the wait on standard error, as one line of text or
one [JSON line](#machine-output) per session observed waiting. A brief wait
can end before the CLI observes it. Planning and execution are separate
sessions. See [Holds and waits](DISPATCHER.md#holds-and-waits).

#### Commit tokens

`sync --plan-only` prints the review, then `Commit token: <token>` and how to
commit it, and exits `0` without prompting or reading standard input. Anything
with shell access may commit; NamiSync is not a barrier against file operations
other tools can perform anyway, but a plan must still be reviewed, by a person
or an agent. `sync --commit TOKEN` plans again and prints the review as without
it. Use the same ledger for both commands. When a ledger exists, the review
reminds you that a manual file copy can retain the same instance. A token
does not identify a particular file or History. The command executes only
when the token's ledger instance, plan fingerprint and
selection digest, compared in that order by the workflow, all match the plan
made now: it then prints `Commit token matches this plan and selection;
executing N reviewed operation(s).` and continues as a typed `execute` does,
with the same fresh execution preflight and recording. It forwards the
destructive acknowledgement, since trash-on-update is in the fingerprint and
the update count follows from the selection. Otherwise it exits `3`, starts no
execution session, changes no ledger or History content (opening the pair
beforehand migrates or completes it as every `sync` does), and names the first
difference:

- the ledger: `Commit refused: The ledger instance differs from the one
  reviewed, so the plan cannot run.`, or, for a plan reviewed before any
  ledger existed, `Commit
  refused: No ledger existed when this plan was reviewed, and one exists now,
  so it cannot run.`;
- the plan: `Commit refused: The plan changed since it was reviewed, or its
  roots were typed differently or its plan options were not given the same
  way (reviewed <fingerprint>, now <fingerprint>).`, each the fingerprint's
  first 12 digits, since the root text and the plan options are part of the
  fingerprint;
- the selection: `Commit refused: The plan matches, but this command selects N
  operation(s) and you reviewed M.`, or with equal counts `Commit refused: The
  plan matches, and this command selects the same number of operations (N),
  but a different set.`, then `Give --commit the same --select-* and
  --exclude-* options, and the same id files, as the command that printed the
  token.`

Each is followed by `Nothing was executed. Run the same sync command with
--plan-only to review the current plan, then commit its token.` A plan with
refusals still exits `3` as not executable before any comparison; the token is
compared before the nothing-to-do and nothing-can-run checks, so a plan
emptied since review is refused as changed. A token is not single-use: once
its run has changed the target or ledger the plan reads, it no longer matches,
but a run that changed neither, such as an all-noop plan, matches again and
reruns the same reviewed plan. Without selection options the selection is
every operation the workflow selects by default, after its safety exclusions
and dependency closure; with them it is the one [Selection and per-run
options](#selection-and-per-run-options) describes, which `--commit` must
reproduce.

The token is plain ASCII,
`ns1.<plan fingerprint>.<selection digest>.<ledger instance or ->.<count>`:
`Commitment`'s fields (`namisync/core/execution.py`) without its commit time,
the fingerprint and digest as 64 lowercase hex digits, the ledger instance as
32 or `-` when no ledger existed at review, and the reviewed selected count,
which is shown and never compared. It is unsigned and never expires. A value
NamiSync did not write, or a token of another version, is refused before
anything opens with exit `2` and `Input error: the --commit value is not a
commit token NamiSync printed.` or `... is a commit token from another NamiSync
version.`, never repeating the value. `--plan-only` with `--commit` is a usage
error, exit `2`. `--verify-after-copy` is outside the fingerprint, so it may
differ between the two commands and takes effect on the `--commit` run;
`--deletion-policy` and the other per-run plan options change the plan and
must be repeated.

A plan with nothing to run never prompts and issues no token, decided from the
workflow's derived selection. With no operations it prints `Nothing to do: this
plan has no operations. Run the same sync command again after the source
changes.` and exits `0`; when every operation is blocked or deferred it prints
`Nothing can run: every operation in this plan is blocked or deferred. Resolve
the listed exclusions, then plan again.` and exits `3`. When this command's
selection options left out every operation that could run, it prints
`Nothing is selected: this command's selection leaves out every operation
that could run. Change its --select-* and --exclude-* options, then run it
again.` and exits `3`. A plan whose operations are all `noop` still runs,
since running it records the source and target correspondence in the ledger.

#### Selection and per-run options

`sync` selects operations and overrides the saved Setup options for one run.
Neither is ever saved: `settings.json` is read, never written.

Selection options, each repeatable except the files:

- `--select-op ID` and `--exclude-op ID`: one operation by its id, the
  deterministic hash of its intent that a review prints as `id=` on its line
  and the operations file as `operation_id`, so a replan with the same
  fingerprint has the same ids. A value that is not 32 lowercase hexadecimal
  digits is a usage error, exit `2`.
- `--select-op-file PATH` and `--exclude-op-file PATH`: every id in a UTF-8
  file (a byte-order mark is allowed), one per line, blank lines ignored. The
  file is part of the request: with the arguments, each file joined by one
  separator byte, it stays within the 65,536-byte bound
  ([Entry Points](#entry-points)), and at most that much is read. A file
  that is missing, unreadable, not UTF-8, over the bound, or has a line that
  is not an id is refused with exit `2` (`Input error: the file given to
  --select-op-file ...`) before anything opens, as is a `--select-op-file`
  that lists no ids, which would otherwise read as no selection at all. Each
  takes one file: giving either twice is a usage error, exit `2`.
- `--select-kind KIND` and `--exclude-kind KIND`: every operation of a kind
  (`copy`, `update`, `move`, `move_update`, `recase`, `mkdir`, `trash`,
  `delete`, `noop`).
- `--select-path RELATIVE_PATH` and `--exclude-path RELATIVE_PATH`: every
  operation whose target is that root-relative path or inside it, compared as
  NTFS compares names, as the desktop's review tree places operations. A path
  that is absolute or has an empty, `.`, `..` or otherwise unsafe component is
  an input error, exit `2`, before anything opens.

Their meaning is the workflow's (`resolve_selection_request` in
`namisync/workflows/selection.py`), built from the desktop's own deselect and
reselect: when any `--select-*` is given the selection starts empty and each
matching operation is selected with the operations it depends on; then each
`--exclude-*` match is deselected and operations that depend on it are
deferred. Kinds and paths match only operations the plan leaves selectable.
The selection is applied before the review is printed, so the review, its
selection digest, the token, the `--json` review and the operations file all
show it: a deselected operation is `SKIPPED=user-deselected` and the
`Selection:` line adds `skipped=N`. Two spellings of one selection, such as
ids in another order, ids from a file or a path naming the same operations,
have one selection digest.

A named id the plan does not have is an input error, exit `2`: `Selection
refused: this plan has no operation with N of the ids given: <ids>.` and where
ids come from. A named id the plan already leaves out (blocked or deferred) is
refused, exit `3`, never silently dropped: `Selection refused: the plan
already leaves out N of the operations named, so they can be neither selected
nor excluded:`, each id with its outcome and reason as the review prints them,
then `Blocked and deferred operations never run. Leave these ids out, or
resolve the listed reasons and plan again.` Both end `Nothing was executed.`
and list at most ten ids, counting the rest. Under `--commit` the token's
ledger and plan are compared first, so an id that a changed plan no longer
holds is refused as a changed plan; since this command's selection could not
be applied, the `--json` `commit.current` then has `selection_digest` and
`selected_count` `null`. The same id, kind or path given to both a
`--select-*` and an `--exclude-*` option is a usage error, exit `2`.

Per-run plan options, merged over the saved settings by the workflow
(`create_plan_request` with `PlanOptionOverrides`), so the plan is the one
the desktop's Setup freezes when its options show the same values:

- `--exclude PATTERN`, repeatable: a filter pattern added to the saved
  filters for this plan. Patterns follow the saved filters' bounds (at most
  64, each up to 1,024 bytes and 16,384 in all); one refused alone is an
  input error before anything opens, and the merged set is checked when the
  plan starts.
- `--trash-on-update` or `--no-trash-on-update`, `--preserve-created` or
  `--no-preserve-created`, `--preserve-acl` or `--no-preserve-acl`, and
  `--propagate-casing` or `--no-propagate-casing`: each replaces its saved
  value; both of a pair together is a usage error, exit `2`.

The per-run options and `--deletion-policy` are part of the plan, and the
selection options of its selection, so `--commit` is given the same ones.

### M1 Location And Integrity Commands

All four commands require exactly one location selector: positional `ROOT` or
`--location-id ID`, except that `verify` may instead name a sync run with
`--run RUN` ([Run-scoped verify](#run-scoped-verify)). A numeric positional value remains a path; only the named
option denotes a retained location id. They accept repeatable
`--path RELATIVE_PATH` values as an exact root-relative selected scope,
`--mount MOUNT` to resolve one candidate from an ambiguous cloned-volume
identity, and both `--database PATH` and `--history-database PATH`.

- `inventory [ROOT | --location-id ID]`: refresh and print role-free inventory,
  its derived `unverified`/`verified`/`modified`/`mismatched` state,
  plus zero/one/many mapping guidance. With `--location-id ID --no-refresh`
  it lists the ledger's rows instead, without scanning ([Ledger
  Commands](#ledger-commands)).
- `baseline [ROOT | --location-id ID]`: refresh inventory and create evidence
  only for eligible non-directory rows that do not already have an
  attestation.
- `verify [ROOT | --location-id ID]`: refresh and compare eligible rows with
  retained evidence. A row without evidence is baselined but receives the
  verification-incomplete exit because no comparison occurred.
- `rebaseline [ROOT | --location-id ID] --path RELATIVE_PATH
  --accept-current-evidence`: accept current content only for explicitly
  selected eligible rows, with or without prior evidence. At least one
  `--path` and the intent flag are mandatory. It always hashes and
  conditionally replaces or creates evidence, even for matching content;
  verification freshness is cleared rather than advanced. See the
  [accepted three-operation policy](VERIFIER.md#accepted-standalone-operation-policy).

Omitting `--path` means full-location scope for inventory, baseline, and verify.
Paths are exact values, not globs. Location resolution distinguishes resolved,
offline, ambiguous, missing-root, and unavailable-root states before dispatcher
admission. Offline/missing/unavailable refusals explain the corrective action
and perform no missing reconciliation; ambiguity prints candidates for an
explicit `--mount` retry. A selected location is never inferred from another
argument or a mapping role.

For a scan by `--location-id`, the id belongs to the ledger present when
lookup begins. A restore or reset during lookup refuses the start with
exit `3` (`admission-refused`, `ledger-replaced`). If the session starts but
the ledger changed before its claim, it fails with exit `4` before scanning
and its History entry belongs to the earlier ledger. Use `namisync locations`
to check the id again. A command cannot tell whether an id came from a list
copied before it started.

If the ledger changes after an inventory scan and before the listing is
ready, the command keeps the scan details and its recording and History
outcomes, omits both rows and mappings, and exits `4` (`could-not-finish`,
`ledger-replaced`). Scan the folder again by path or check its id afresh.

#### Run-scoped verify

`verify --run RUN` verifies exactly the files one sync run copied: the targets
of its successful `copy`, `update` and `move_update` operations, one per path,
in the location the run wrote. `RUN` is a run as `namisync history` lists it
and `history RUN` accepts it; an empty `RUN` is a usage error, exit `2`. The
run defines both the location and the scope, so `--run` with `ROOT`,
`--location-id` or `--path` is a usage error, exit `2`; `--mount` and the
database options still apply.

History names which files; the ledger names where. The location is the one
the ledger recorded the run writing (`runs.target_location_id`), and it is
bound by id exactly as `verify --location-id ID --path <each copied file>`
would bind it, so an offline, ambiguous or missing location keeps that route's
refusal and guidance, and a re-lettered volume still resolves to the run's
location. History's target text is shown, never resolved: it may name another
volume or folder now. Verify's own results and exit codes follow, so a copied
file changed since is reported modified or mismatched, and one deleted since
is reported missing. Before it, `Verifying the N file(s) run RUN copied into
location ID (its target was <target> when it ran).` is printed. As with
`--location-id`, the database pair migrates before the run is read, and a
missing database is refused, not created. Use the original pair or restore
the missing role from a backup containing the run's records. A new empty
database cannot supply them.

The scope and the decision to start come from the workflows and the service:
the run-scope resolver (`LocalWorkflowRuntime.resolve_run_scope`, `RunScope`
and `RunScopeRefusal` in `namisync/workflows/models.py`) reads History and the
ledger and writes neither, and `NamiSyncService.start_run_verify` starts verify
only for a scope with files; the CLI renders the result. The resolver defines
the scope only for a finished sync run with a healthy audit that belongs to
the current ledger, by the read rule `history` marks runs with
([DATABASE](DATABASE.md#ledger-instance-and-ids)), and whose location that
ledger recorded. Otherwise the command exits `3`, starts no session, writes
nothing, and prints `Verify refused:` with the reason, then `Nothing was
verified.` and the wider command: when the ledger recorded the run's location,
"To verify the whole destination, run" with `namisync verify --location-id ID`
in backticks, which binds that location whatever its drive letter is now;
otherwise "To verify a whole location, run" with `namisync verify ROOT`, and,
when History recorded a target, `History recorded this run's target as
<target>; check that the path still names that location before using it.` The
line naming custom database options follows. The reasons:

- an unknown run: `History has no run named RUN.`, then where runs are listed
  (`namisync history`, with the same database options);
- a run that is not a sync: `Run RUN is a <kind> run, not a sync, so it copied
  no files.`;
- a run against an earlier ledger: `Run RUN was recorded against an earlier
  ledger (it was restored or reset, or another database was given), so this
  ledger holds no evidence of its copies.`;
- an unfinished run, one History has not finalized while the ledger holds no
  finished record of it either: `Run RUN has not finished, or it stopped before
  History or the ledger recorded its end, so History cannot say which files it
  copied.`;
- a run pruned at stage two: `Run RUN's file details were pruned on DATE.`
  Stage one keeps every successful copy. If it leaves no details, a run
  with a complete audit copied no files (exit `0`). A degraded audit
  still gets the refusal below.
- a degraded audit, one finalized with `audit=degraded`: `History's record of
  run RUN is incomplete (its audit was degraded): History has 1,204 of this
  run's 1,310 copies. Verifying only those would leave the rest unchecked.` The
  total is the ledger's count of the run's recorded copies, given only when the
  ledger finished the run with `ledger=ok`; otherwise the sentence reads
  `History has 1,204 of this run's copies, and the ledger did not record how
  many it made in all`. When History holds as many as the ledger's total, the
  last sentence reads `Even so, a degraded audit cannot show that these are all
  of them.`: the run is still refused, as every degraded audit is;
- a run the ledger finished while History has not: `History has not finished
  recording run RUN, though the ledger has: History has 1,204 of this run's
  1,310 copies so far. If the run ended moments ago, try again shortly; if this
  persists, History's record of it is incomplete.` History finalizes a run
  just after the ledger does, so a run read in that moment is refused like a
  degraded audit until History catches up;
- a run whose location the ledger did not record: `This ledger did not record
  which location run RUN wrote, so its copies cannot be found safely.`;
- more copies than one verify selects: `Run RUN copied 150,001 files, more
  than the 150,000 one verify can check; none were left out to fit.`, counted
  as distinct target paths. No wider command is offered, since a whole
  destination that large exceeds the same bound and `--path` selects exact
  paths, never a folder's contents: the line says that no single verify can
  check the run and that `namisync verify --location-id ID --path FILE` checks
  only the exact files named, up to the bound per command.

In every refusal History's part is never verified on its own, and a scope is
never truncated. A finished sync run with a healthy audit that copied nothing
exits `0` with `Nothing to verify: run RUN copied no files.` and starts no
session: its scope is exactly known and empty, an explicit no-op like sync's
`Nothing to do`. A History or ledger read that fails, such as an unreadable
ledger, exits `4` with `Verify could not start:` and the error, except that a
database in use or refused, or a read past the population limit, ends as any
command's typed error does ([Output And Exit Status](#output-and-exit-status));
once verify has started, its own failures are reported as any verify's are.
If pruning or a restore changes the run while it is being read, nothing is verified.
Run the same command again.

A restore by another process can give the location's id to another folder, so
verify starts only in the ledger the run was found in. If another replaced it
since, the command exits `3` (`admission-refused`, `ledger-replaced`), starts
no session and prints `Verify refused: The ledger was replaced (restored or
reset) while run RUN was looked up, so the location it wrote may be another
folder there.` and `Nothing was verified. Run this command again.` If the
restore lands after the session was admitted, the run fails before it checks
anything: exit `4`, with `The ledger was replaced (restored or reset) after this
folder was chosen, so this verify run checked nothing. Run this command again.`

### Maintenance Commands

```text
namisync check
namisync backup
namisync restore {ledger,history} BACKUP
namisync reset {ledger,history} [--review-only | --commit TOKEN]
```

Each accepts `--database PATH` and `--history-database PATH` and defaults to the
same pair as every other command. They go through the same argument bound and
`main` dispatch, and the CLI only parses, calls the maintenance workflow
through the service ([DATABASE](DATABASE.md#data-protection)), renders and maps
exit codes. Each holds both exclusive maintenance claims for its whole run
([DATABASE](DATABASE.md#maintenance-claim)), so it is refused with
`database-in-use` while any NamiSync window, command or run holds either
database, and new work is refused at admission while it runs.

They work on the pair **as found**. None migrates a 0.1.0 database, completes a
pair with one database missing, or creates a fresh pair, and none opens a
database before the workflow runs. They create no folder: when the folder of
either database does not exist, every one of them exits `2` and says which,
except that `check` with both folders missing says there are no databases and
exits `0`. A database path that cannot name a local file (for example one
with `?`, in its name or in a folder name) is an input error too: exit `2` with
`Input error: a database path is not valid: <reason>` before any claim is
taken, nothing changed. It is checked before the folders, so such a path is
never reported as a missing folder. The claim files
(`<database>.claim`) are the one thing a command leaves behind on a pair
without databases. `check` never writes a database; `backup` writes only new
backup files and, as any read of a live database does, may leave SQLite's own
`-wal` and `-shm` sidecars beside the live databases: a `-wal` it creates
stays empty, and it never changes a main file or an existing `-wal`
([DATABASE](DATABASE.md#data-protection)); `restore` always keeps what it
replaces and has no confirmation prompt or flag.

When `--database` or `--history-database` is given, every outcome that prints
guidance and is not a success (a refusal or failure, `check` with any role or
the pair not `ok`, a restore's `Note:`, and the `Database pair refused` output
of the commands that change files) ends with
`These databases were selected with --database '<ledger>' --history-database
'<history>'. Add the same options to any NamiSync command above.`, naming the
paths in effect, because a command in the guidance run without them would
reach the default pair. The paths are single-quoted for pasting into
PowerShell, with every quote PowerShell reads as a single quote (`'` and
U+2018-U+201B) doubled. A path the line would show with `[U+XXXX]` markers
(controls, soft hyphen, zero-width, bidi and similar, or characters the output
stream's encoding cannot write) names another path, so it is never quoted: a
given option is shown as `--database (path shown here as <rendering>)` and the
line ends by saying to type that path as you gave it, while a default path is
named as `the default ledger database (shown here as <rendering>)`. Every other
path is still quoted.

- `check` reports each role on its own line, `ledger: ok`, then every problem
  as `  - <text>` (at most 20 in all, as the workflow returns them) and, for a
  state that is not `ok`, one sentence of what it means and the next step. States:
  `ok`, `foreign-key-violations`, `missing`, `damaged`, `older`, `newer`,
  `wrong-role`, `unsupported`, `is-backup`, `unavailable`
  ([DATABASE](DATABASE.md#data-protection)); a ledger backup copied into place
  is `is-backup` at an earlier version too, never `older`. An `unsupported` role's problems
  say only what was found, never to archive or delete it. When every role
  reads fine alone but the pair is not ready, or the pair needs a reset
  (`unsupported`), a `Pair: <reason>.` line with its guidance
  follows; for a reset it says what to archive or delete: both databases, each
  by path, when both are unsupported; otherwise only the unsupported one, by
  path, with direction to keep the other present one or, if the other is
  missing, where it was looked for. When no `Pair:` line follows, as beside a
  `newer`, `wrong-role` or `is-backup` peer or a `damaged` one whose schema
  cannot be read, the `unsupported` role's line says to deal with the other database first, as its lines say,
  then run `namisync check` again, which then says which database a reset
  discards. A pair with no databases at all prints `No NamiSync databases were
  found at <ledger> and <history>.` and a note on how they are created, then
  any files listed beside them (below) under a `ledger:` or `history:` line.
  With files that may hold a missing database's records it is not such a pair:
  the role is `missing` and check exits `4`. Exit `0` for `ok` and `ok`, and for
  a pair with no databases; exit `4` when any role is anything else, `older`,
  `missing` and `foreign-key-violations` included. `4` means check found
  something that needs attention, or could not finish; a state NamiSync still
  opens (`foreign-key-violations`) and one it cannot use (`damaged`) share the
  code, and the output, not the code, tells them apart and says what to do. For
  `foreign-key-violations` it says that `backup` refuses such a database, so
  a copy of it cannot displace a backup that restores, and that with an
  earlier backup `namisync restore <role> <backup file>` replaces it and keeps
  its files beside it. An `older` role with violations listed says NamiSync
  cannot update it and gives the same restore step, since an update refuses
  it as `database-damaged`. As the update's refusal, a `damaged` or such an
  `older` role that check read as NamiSync 0.1.0's offers no restore step, since
  `namisync backup` never made a backup of one; it says to keep its files. Exit
  `3`, with the guidance on standard error, when the check was refused before
  it started because another process holds a database.

  After each role's lines, check lists what lies beside that database
  ([DATABASE](DATABASE.md#data-protection)); with nothing there it prints
  nothing more, and the list never changes the exit code. A temporary an
  interrupted NamiSync operation left (`<database>.backup-`, `.create-`,
  `.restore-` or `.migration-<16 hex digits>.tmp`, with any SQLite sidecar of
  one) is abandoned for good, because check holds the claim every writer of
  one holds, so it is listed with the advice to delete it:

  ```text
    Left by an interrupted NamiSync operation and never used: <path> (<size>). Delete it to reclaim the space; nothing will use it.
  ```

  Several are one line with their count and total size, then one indented
  line each. Each backup an update kept (`<database>.backup-v<N>-<stamp>Z`) is
  listed as a fact, with no advice to delete or keep it, since whether it is
  the only copy of anything cannot be told; several are summarized the same
  way:

  ```text
    Kept from updates, never removed automatically: <path> (version <N>, <yyyy-mm-dd hh:mm:ss> UTC, <size>)
  ```

  Check also lists reset archives and files set aside by a restore or reset,
  including sidecars, as unverified. They do not make a healthy pair a problem.
  `namisync backup`'s own rotated backups are not listed. When a main is missing
  but its sidecars or a file set aside remain, check and both replacement
  refusals say so. They consider only the newest stamp across `.replaced-` and
  `.replaced-reset-` mains. A tie or a sidecar suffix present in both sets means
  no commands are offered. The stamp alone cannot prove a match. If a restore or
  reset was interrupted, close NamiSync and run the printed PowerShell commands
  in order, and only while the database is still missing: they would replace a
  newer one. They copy the kept sidecars with that stamp first and the main last,
  leaving every kept file intact. Stop if a copy fails. Run the printed
  `namisync check` for both databases before anything else opens them. With no
  sidecar left at the database's own path, they also offer `namisync restore
  ROLE FILE` with a backup. If the console cannot show a path, repeat check in
  one that can. If unsure, keep everything for inspection.
- `reset ROLE` starts one database empty. Close NamiSync first. Read the
  check findings and counts. Type `reset` to confirm, or press Enter to keep
  the database. A ledger
  loses its tracked locations, inventory rows, sync pairings and verification
  baselines. The next sync starts without move detection or verification
  evidence. Your files are untouched. A History reset removes every run from
  the live History. If counts cannot be read, the review warns that the file
  may not be a NamiSync database. Check the path before confirming.
  - `--review-only` prints a token. `--commit TOKEN` refuses if the main,
    WAL or rollback journal changed. A reader can change `-shm` without
    invalidating the token. `--json` requires one of these options.
  - An `ok` database is kept as a permanent archive. To bring it back, use
    `namisync restore ROLE FILE` with the archive path. Update a healthy
    older database first. Damaged files are kept together, unverified.
    The result names the kept file and says whether History recorded the reset.
  - Exit `0` for review, cancellation or success, even if recording failed.
    Input errors exit `2`, refusals `3`, failures and unconfirmed resets `4`.
    After an interruption or `reset-unconfirmed`, keep every file and run
    `namisync check` before using the databases.
- `backup` needs a ready pair. It prints `Backed up the ledger to <path>` and
  `Backed up the history to <path>`, then `Removed N older backup(s): <paths>`
  when rotation kept three per database and removed any. A removal that failed
  is a warning on standard error naming the file and its error; the file is
  kept and the command still exits `0`. A folder that could not be looked
  through for older backups is a warning too, naming the folder, its error and
  to check access to it, with nothing to remove; under `--json` it is an entry of
  `removal_failures` whose `path` is the folder. Exit `3` when a database is in use or
  the pair is not ready (`Database pair refused: <reason>.` and the guidance:
  an older pair gets the update direction, an incomplete pair the creation
  direction, a damaged one the pointers above; a pair with no databases says
  there is nothing to back up); exit `4` on `backup-failed` (from `restore`
  the same reason exits `3`), which prints any backup already published first
  and says it was kept. A rollback journal is named before copying. If
  SQLite refuses the source read as busy, wait and retry. Write access
  and space advice applies to a failed destination write.
  If acquiring the claims fails with an access
  error, no backup was written. The guidance matches `check` and names
  possible holders, the claim files and their folders. A database with foreign key violations is
  `backup-failed`: no copy of it is published or rotated in. A refusal ends
  with one line decided from the result: `The backups listed above were
  kept.` when a backup was published first, `Nothing was changed.` for
  `database-in-use` and `backup-failed`, and `No backup was written.` after
  the pair's own refusal, whose guidance is printed as every command prints
  it.
- `restore ROLE BACKUP` replaces the ledger or the history with a backup this
  version wrote, or a backup from ledger v5 or History v9 on (made by
  `namisync backup` or kept by an update) that it updates to the current format as it
  restores, leaving the backup file unchanged. A `BACKUP` that is not an
  existing file exits `2` before any
  claim is taken. On success it prints `Restored the <role> from <backup>.`;
  for an updated backup, `The restored <role> was updated from the backup's
  v<N> to this version's format; the backup file itself is unchanged.`;
  when `BACKUP` is the very file at the database path (a backup moved into
  place), the first line says it was restored from the backup that was in its
  place and moved to its `.replaced-` name, and the last line calls that file
  the backup's only copy, to keep, rather than the replaced database's files;
  for a ledger, the cut time of the backup and that any History run recorded
  against a ledger between then and this restore now belongs to an earlier
  ledger; and where the replaced
  database went: `was backed up to <path>` when it checked `ok` (restored in
  place, beside an idle window), or `files were kept at <path>` when it had
  foreign key violations, was damaged or was otherwise unusable and was renamed
  aside with its sidecars, which needs it closed in every NamiSync process, or that there was
  no database to replace. A History restore reports if it turned automatic
  pruning off or if a settings failure means it may still be on. The restore
  stands either way. Then one line says what History recorded of the
  restore ([DATABASE](DATABASE.md#data-protection)): `History run: <token>`,
  or `History could not record this restore (<problem>). The restore stands.
  <what to do>`, or `History run <token> has no recorded end (<problem>). The
  restore stands. <what to do>`. A restored database beside a missing, older or
  refused peer adds a `Note:` that the pair is not ready yet, with its
  direction. Exit `0` on success, whatever History recorded: unlike `forget`
  and `purge`, which exit `7`, a restore is how a missing or damaged pair is
  repaired, so a History that cannot record yet is part of the ordinary way
  there. Scripts read `history.state` under `--json`.
  Exit `3`, leaving the databases unchanged, for `database-in-use` (an
  in-place restore that meets a lock mid-copy restores nothing but leaves the
  pre-restore backup it made, which the output names), the backup refusals
  (`backup-unavailable`, `backup-damaged`, `backup-wrong-role`, `backup-newer`,
  `backup-unsupported`, `backup-older` (a NamiSync 0.1.0 database, ledger v4
  or history v8: a 0.1.0 migration backup is the way back to 0.1.0, not a
  restore source), `backup-unstamped` (a ledger file that records no backup
  of itself, such as a hand copy)), `target-wrong-role`,
  `target-inconsistent`, `backup-failed` (the pre-restore backup could not be
  made) and the ledger pair rule (`history-newer`, `history-wrong-role`, and
  `pair-older`, which directs you to update a healthy older ledger, beside an
  older or current history, before replacing it). A ledger is otherwise restored beside a
  damaged, unreadable or 0.1.0 history, so with both damaged either can be
  restored first.
  Exit `4` for `restore-failed` and `restore-unconfirmed`. Every refusal prints
  its guidance, then one line decided from the result, never
  from the text: `Kept: <path>, the database as it was before this restore
  (with any -wal and -shm files beside it).` when the call kept a file, or
  `Nothing was changed.` when it changed nothing. An incomplete rollback
  names each file in the refusal itself and omits both closing lines.
- Beside an open NamiSync window a restore works only when the database it
  replaces checks `ok`: it is copied in place,
  the window keeps its connections and reads the restored content at its next
  read, and a sync plan reviewed before the restore is refused at start
  (`The ledger was replaced (restored or reset) after this plan was made...`,
  exit `3`). A database with foreign key violations, a damaged or an otherwise
  unusable one needs every other process closed and is refused with
  `database-in-use` while any holds it.
- Restore and reset refuse an in-place replacement if the main or any
  sidecar is read-only (`target-read-only`, exit `3`) before making a backup
  or archive. Clear the read-only attribute on every named file before retrying.
- Ctrl+C at the reset prompt exits `4` and says nothing changed. An interrupt
  during replacement also exits `4` (`interrupted`) and says the databases
  may have changed and to run `namisync check`.
- A restore that was started but could not be confirmed (`restore-unconfirmed`)
  may already have replaced the database or moved it only in part. The output
  says the result could not be confirmed, names the file kept, and says to run
  `namisync check` before using NamiSync and to keep every file beside the
  databases. Restore and reset set an unusable database aside main first,
  then its sidecars. If a rename fails, NamiSync puts moved files back,
  main last. A failed first rename or successful rollback is a plain failure.
  An incomplete rollback is unconfirmed and names every file where it is.

### Ledger Commands

```text
namisync settings show
namisync settings set KEY [VALUE ...]
namisync recent
namisync locations
namisync forget --location-id ID [--review-only | --commit TOKEN]
namisync purge --location-id ID [--review-only | --commit TOKEN]
namisync prune-history [--all-details-days N] [--changes-days N] [--review-only | --commit TOKEN]
namisync inventory --location-id ID --no-refresh [--limit N] [--after ROW]
namisync missing list --location-id ID [--acknowledged] [--limit N] [--after ROW]
namisync missing {acknowledge,restore} --location-id ID (--path RELATIVE_PATH ... | --all)
namisync history [--kind KIND] [--since DATE] [--after CURSOR] [--limit N]
```

These bring the desktop's Setup defaults, recent locations, inventory review
and filtered History to the command line (M2-B12e), and the Locations page's
locations, forget and purge (M2-B3a). Each accepts
`--database PATH` and `--history-database PATH`, and for `settings` and
`missing` the options follow the action word. The CLI parses, calls the
service, renders and maps exits; the owners are the desktop's.

- `settings show` prints the Setup defaults the desktop saves: `filters`,
  `deletion_policy`, `trash_on_update`, `preserve_created`, `preserve_acl`,
  `propagate_source_casing` and `verify_after_execute`, plus History's
  `all_details_days`, `changes_days` and `auto_prune` ([bounds and defaults](DATABASE.md#implemented-foundation)), from the
  `settings.json` beside the selected ledger, and says when none is saved yet
  and these are the defaults. The command line never prunes automatically.
  Only the desktop can switch it on after review. Shortening either period
  switches it off and the command says when it did so.
  `settings set KEY VALUE` saves any key except `auto_prune`
  through the same validation and owner as desktop Setup
  (`NamiSyncService.save_changed_settings`, then
  [`SemanticSettingsStore`](DATABASE.md#implemented-foundation)'s locked,
  atomic replace), printing the new and previous value. A value already in
  effect (compared as saved: filters sorted, duplicates merged, `/` as `\`)
  writes nothing, so an absent `settings.json` stays absent and a present one
  keeps its bytes and time, and it says the file was left as it is; desktop
  Setup's save, by contrast, writes the file the first time even when the
  values are the defaults. A key may be spelled
  with `-` for `_`. Booleans take `true` or `false` and `deletion_policy`
  takes `trash` or `additive`. `filters` takes zero or more patterns that
  replace the saved list, so none clears it; the filter limits apply (at most
  64 patterns, each up to 1,024 bytes and 16,384 in all), and a repeated
  pattern is saved once. Options go before `KEY`, and `--` before a pattern
  that starts with `-`. An unknown key, a bad value, or one of `settings
  set`'s options written after `--` (`--database`, `--history-database`,
  `--json`, `-h`, `--help`, or any prefix of a long one from three characters,
  such as `--data` or `--js`, with or without `=VALUE`), where it would be read
  as a value and the pair it names would not be the one saved to, exits `2`
  with the valid keys or values and `Nothing was saved.`; nothing is written,
  and the refused text is printed escaped. `settings show` writes nothing, and
  says a file it cannot read could not be read (`4`, `settings-read`);
  `settings set` writes only `settings.json`, creating its folder when
  missing, and opens no database. A failed save reports that replacement
  is atomic. Only a readable, valid file can be checked with `settings show`.
  If decoding exceeds the nesting limit, both settings commands, planning
  and prune review report a configuration error (`2`) and leave the file intact.
- `recent` lists the sources, targets and source/target pairs recent syncs
  used, newest first and at most five of each, as desktop Setup offers them
  ([DATABASE](DATABASE.md#inventory-and-missing-retention)). Each shows its location id
  and where its volume was mounted when last used; a location id finds the
  volume wherever it is mounted now. Syncs of a location forgotten since are
  not listed, and an empty list says so. With no ledger yet it says so and
  exits `0`, creating nothing. A missing ledger beside files that may hold its
  records is refused instead (`3`, `ledger-admission-refused`), here and by
  every command that reads the ledger.
- `locations` lists every location the ledger holds, oldest id first, so its
  id can be given to `--location-id`. Each shows its id, where its volume was
  mounted when last recorded (display only, as `recent` and History name a
  location; the root-relative path alone when no mount was recorded), the
  volume's serial, label and filesystem, when it was last recorded, and its
  counts: rows in all, by Inventory's states (`verified`, `unverified`,
  `modified` and `mismatched` add up to the rows), `missing` rows not
  acknowledged and `acknowledged` missing rows, which overlap those states as
  Inventory's filters do, and the sync pairings that use it (with `, M
  removed` when removed pairings also name it). "Stale" has no age rule
  here: the states are Inventory's. The listing reads 256 locations at a
  time by id; each location's counts are a separate read of that location's
  rows plus a scan of the pairings table, which holds one row per pairing
  ever made, so the command reads every inventory row once and its time grows
  with the ledger's rows: measured warm on a synthetic ledger, 0.11 to 0.16 s
  per 150,000-row location and 1.3 s for the whole command at 450,000 rows
  in three locations. A location removed between its page and its counts
  (a concurrent forget) prints `location N: no longer in the ledger` and is
  left out of `--json`. If a restore or reset replaces the ledger while
  pages and counts are read, the command discards the list, exits `3`
  (`admission-refused`, `ledger-replaced`) and asks for a fresh listing.
  With no ledger yet, or none recorded, it says so and
  exits `0`, creating nothing.
- `prune-history` reviews two groups by the local date each run ended.
  Before the first date it keeps changes only. Before the second it
  removes all remaining file details. Counts do not overlap. Both day
  options override the saved values for this call only.
  Each run keeps its headline and counts. Only a backup can bring back
  the details. Pruning makes no backup. Type `prune` to confirm, or use
  `--review-only` and then `--commit TOKEN` with the same options.
  `--json` requires one of those flags. A changed review, unavailable
  History or another user of its claim refuses the commit (exit `3`).
  Review distinguishes a folder occupying the History claim path from a
  denial of permission to create files in History's parent folder.
  With nothing to remove it exits `0`. If free pages remain, confirmation
  compacts History without recording another run. A stopped prune or failed
  compaction exits `4`. Ctrl+C reports what the completed batches removed.
  Review again to finish. A failed compaction leaves the prune complete.
  If Ctrl+C interrupts the History record itself, the command reports
  the removals and says it could not confirm the record.
  An otherwise successful prune that History could not fully record exits `7`.
- Forget and Purge share command admission and confirmation. Each accepts
  only its own review token and applies its own transaction. Even an empty
  Purge must validate a supplied token before reporting nothing to do.
  When there is work to commit, `--review-only` warns that unfinished
  saved tasks using this location can block it. Only commit checks for saved
  work while holding the exclusive ledger claim.
- `forget --location-id ID` removes one location and everything the ledger
  knows about it: its inventory rows, the sync pairings (active and removed)
  that use it with their file correspondence, and the location itself; run
  rows keep their other side with this location cleared. No file is touched.
  It follows `sync`'s [commit tokens](#commit-tokens): without a flag it
  prints the review (the path as last recorded, the row, pairing,
  correspondence and run counts) and asks `Type 'forget' to remove location N
  from the ledger, or press Enter to keep it:`; anything but `forget` keeps
  it (`0`). `--review-only` prints the review and `Forget token: T`;
  `--commit T` forgets without prompting if the location still matches that
  review. There is no `--yes`, and `--json` never reads standard input, so
  without either flag it exits `2` (`usage`,
  `json-needs-review-only-or-commit`). The token is 32 lowercase hex digits
  over the ledger instance and every column of every row the forget removes
  ([DATABASE](DATABASE.md#forget)); one of another form exits `2` (`input`,
  `forget-token-unreadable`) without echoing it. A location that changed since
  review (a scan, an acknowledgement, a sync, a new run) or a ledger restored
  or replaced meanwhile exits `3` (`forget-refused`, `changed`) with
  `Nothing was deleted.` and says to review again. While any sync, inventory or
  integrity check is queued, running or paused in any window or command, the
  ledger is in use, as it is during a purge, forget, `check`, `backup` or
  `restore`, and it exits `3` (`forget-refused`, `ledger-in-use`,
  `Forget refused: Other NamiSync work is using the ledger, ...`). An id the
  ledger does not hold exits `2` (`unknown-location`) and points to
  `namisync locations`, as every `--location-id` command does. The delete is one
  ledger transaction, so an interrupt or crash leaves the whole location or
  none of it; `--review-only` shows which, as an interrupt there says
  (`4`, `interrupted`), since one can arrive once the delete committed. Forget records itself in History
  as a `forget` run, but History is advisory: when History cannot record
  (missing, damaged, not a History database, written by another version,
  held by maintenance or another program, or not writable), the review adds a
  `Warning:` line naming the reason and
  the forget still proceeds when confirmed, ending `Forgot location N (X
  row(s)); History did not record it.`; if History stops recording part way,
  `...; the History record is partial.` Either exits `7` (`history-degraded`,
  `not-recorded` or `partial`) with `The forget stands.` and what to do about
  that exact problem; `namisync check` is named only where it has something to
  report. A missing History is not created and a file that is not a History
  database is not written. Only the ledger is required: a missing,
  newer, damaged or held ledger is refused as for every `--location-id`
  command, with the same reason and direction, and so is one an earlier
  version wrote when its update cannot run ([DATABASE](DATABASE.md#forget)).
  Measured at 150,000 rows with 150,000 pairs, review takes about 1 s and the forget about 4.5 to 5 s
  ([PERFORMANCE](PERFORMANCE.md#forget-review-and-commit--2026-12-19)).
- `purge --location-id ID` removes from the ledger the location's rows that
  Inventory shows as acknowledged missing (`missing acknowledge` hid them),
  with the file correspondence naming them. The location, its other rows
  (present, and missing ones not acknowledged) and its sync pairings stay, and
  no file is touched. It has `forget`'s shape: without a flag it prints the
  review (the path as last recorded, the row and correspondence counts) and
  asks `Type 'purge' to remove these N row(s) from the ledger, or press Enter
  to keep them:`; `--review-only` prints the review and `Purge token: T`;
  `--commit T` purges without prompting if the rows still match that review;
  no `--yes`, and `--json` needs one of the two flags (`2`, `usage`,
  `json-needs-review-only-or-commit`). The token is 32 lowercase hex digits
  over the ledger instance, the location and each row's id and missing and
  acknowledged times ([DATABASE](DATABASE.md#purge)); one of another form exits
  `2` (`input`, `purge-token-unreadable`). A row acknowledged, shown again or
  found again since review, a changed missing time or correspondence count,
  a ledger restored or replaced meanwhile, or a token from another location's
  review or a forget review (as forget refuses a purge's), exits `3` (`purge-refused`,
  `changed`) with `Nothing was deleted.`; other work holding the ledger exits
  `3` (`purge-refused`, `ledger-in-use`); an unknown id exits `2`
  (`unknown-location`). When some of
  the rows are still the source side of recorded file correspondence, the
  review adds a `Warning:` line: purging removes it, and without it a later
  sync may copy a renamed file under its new name instead of moving the old
  target file. It says nothing about whether those target files exist now. With no
  acknowledged-missing row the review says there is nothing to purge, and the
  command (or `--commit` with that review's token) exits `0`
  (`nothing-to-do`) without prompting, deleting or recording anything. The
  delete is one transaction, and History records a `purge` run (`Purged N
  row(s) from location L: PATH.`) with forget's advisory warning, `7`
  (`history-degraded`), `The purge stands.` and forget's directions when
  History cannot record.
  Measured at 150,000 rows with 150,000 pairs, review takes about 1.3 to 1.5 s and
  the purge about 3.7 to 4.1 s
  ([PERFORMANCE](PERFORMANCE.md#purge-review-and-commit--2026-12-19)).
- `inventory --location-id ID --no-refresh` prints the rows the ledger holds
  for one location, by path, without scanning it or needing its volume
  mounted, and names where the location was when last recorded. `ROOT`,
  `--path` or `--mount` with `--no-refresh`, or `--limit` or `--after`
  without it, exits `2`.
- `missing list --location-id ID` prints the location's missing rows that are
  not acknowledged, with when each went missing; `--acknowledged` prints the
  acknowledged ones instead. When a path matches no row, the hint for
  `missing restore` includes this option. Both visibility commands remind
  you to use the selected databases for the listing.
- `missing acknowledge` hides missing rows from the default view and `missing
  restore` shows acknowledged ones again. Only visibility changes: evidence is
  kept, and restore copies no file back. As in the desktop's inventory review,
  each `--path` names the missing rows at that root-relative path or under
  it, and `--all` names every missing row of the location; the ledger
  applies each row's change only while the row is still missing
  ([DATABASE](DATABASE.md#implemented-foundation)), so a row found again
  meanwhile is left as it is. Like the desktop's action there is no
  confirmation step, since nothing on disk changes. They print how many rows
  changed, were already in that state, or were left because they are no
  longer missing. A `--path` with no row at or under it exits `2`, naming up
  to ten such paths, and changes nothing; a scope with no missing row exits
  `0` (`nothing-to-do`). The scope is checked and then changed by path-key
  range, a page of rows at a time, never by reading the whole location, so a
  location above the 150,000-row limit can be changed by `--path` or `--all`;
  each row is its own ledger change, so a large scope takes a while (some
  20 minutes for 150,000 rows) and prints nothing until it ends. Paths at or under another given path count
  once. As with every `--location-id` command, the pair migrates first and a
  missing database is refused, not created. A failure or interrupt part way
  exits `4` and says to list the rows, since some may have changed; History
  does not record visibility changes. If another process restores the ledger
  meanwhile, no row of the restored ledger is changed, since the id may name
  another folder there. The command prints `Acknowledge stopped: The ledger was
  replaced (restored or reset) while this command ran, so location ID may be
  another folder now.` (or `Restore stopped:`). It exits `4` with how many rows
  it had changed `in the ledger that was replaced`, or `3` with `Nothing was
  acknowledged.` when that is none, and says to find the folder's id with
  `namisync locations` before running it again. A restore still in progress
  ends the command as `Could not finish: Database maintenance is in progress`
  instead, exit `4`; it adds that location ID may be another folder once the
  ledger is restored, and to check `namisync locations` before running it again.
  A `--location-id` above the ledger's
  id bound (2^53 - 1) is a usage error (`2`) for every command.
- `history` shows a location subject the current ledger no longer holds
  because a forget removed it as `location=N  (forgotten, was PATH)`, PATH
  as that forget recorded it, in the list and the run's `Subject:` line. A
  purge or forget run itself always shows the path it recorded, `location=N
  (recorded at PATH)`, whatever the ledger holds now. One with no recorded end
  also prints a `Forget:` or `Purge:` line saying what is known of it
  ([HISTORY](HISTORY.md#incomplete-runs)).
- `history` shows a restore run as `ledger restored from BACKUP` (or
  `history`) in the list. Its detail has, in place of a subject, source and
  target, `Restored:` with the role, `Backup:` with the file, `Backup cut:`
  when the backup records that time, and `Replaced database was kept at:` when
  a file was kept; with no recorded end, also a `Restore:` line saying it had
  happened. A reset run names the database and where it was kept. With no
  recorded end, its detail says that the reset had already happened.
- `history` and `history RUN` show the latest pruning stage and time,
  how many details were removed in all and how many remain. Only held
  details are listed. Reopen a run if it changed while paging.
- `history RUN` prints the run's [note](HISTORY.md#notes) as a `Note:` line
  when it has one. The list does not show notes, and no command edits one.
- `history --kind comparison` lists [recorded comparisons](HISTORY.md#recorded-comparisons).
  The list and run detail show A and B, each confirmed or unconfirmed
  Inventory write and incomplete coverage. Without a recorded end they
  report an unknown Inventory outcome. JSON retains the session headline
  and the separate recording and coverage phases.
- `history --kind adoption` shows the direction and scoped paths, with
  adopted and reviewed counts when available. Adoption starts only in Browse.
- `history --kind KIND` lists only runs of one activity kind (`sync`, `comparison`, `adoption`,
  `inventory`, `baseline`, `verify`, `rebaseline`, `purge`, `forget`, `restore`,
  `reset` or `prune`), and `--since DATE` only runs that started at or after a date or time:
  `2026-12-01` or `2026-12-01T09:30` is local time, and an offset such as
  `+01:00` or `Z` is honored. When more runs match than `--limit` shows, the last line is
  `More runs follow: run the same command with --after <cursor> to list
  them.`; the cursor holds its place while new runs are recorded. A cursor
  of the wrong form exits `2`, and so does `RUN` with any of these; a
  well-formed cursor continues from the run and time it names.

Listings print one page: `--limit` rows, 1,000 by default and at most 10,000,
in path order (`rel_path_key`), each a bounded indexed ledger read. When more
follow, the last line is `More rows follow: run the same command with --after
<row> to list them.`; the row id is the cursor, and the next page starts after
that row's path as the ledger holds it then. Rows added or removed elsewhere
between pages do not move it, but a cursor row that was deleted meanwhile (or
any row the location does not hold) exits `2` (`listing-cursor`, `row N is not
a row of location L`), so start again without `--after`; and one whose path
key changed meanwhile continues after its new path, so rows can be skipped or
repeated.

`settings show`, `recent`, `locations`, the listings and `history` read only,
and leave the ledger, History and `settings.json` unchanged. An id the ledger
does not hold,
or no ledger at all, exits `2` (`unknown-location`) without creating one. A
ledger that cannot be admitted (a 0.1.0 ledger before migration, or one that
is not a NamiSync ledger) exits `3` with its direction; a read that fails
exits `4` and points to `namisync check`.

## Review Rendering

Print roots/volume evidence, policy, filter/policy snapshot, operation counts and
content bytes, runnable/blocked/deferred selection counts, per-item exclusion
reasons, required/free capacity for the selected subset, trash behavior,
computed ingest destinations when applicable, and a stable plan fingerprint.
Each operation's line ends its bracket with `id=<operation id>`, the id the
[selection options](#selection-and-per-run-options) take.
The capacity line also shows old temporary-file bytes that a run would reclaim;
review counts them only when free space alone is short, so the line reads
`reclaimable-temp=not-needed` whenever the free space shown covers the
requirement.
The semantic snapshot is the one frozen into this plan: filters,
trash-on-update, all preservation booleans, and source-casing propagation remain
reviewable even if saved defaults change later.
Rename-shaped operations render the observed prior target path on the left and
the planned target path on the right. This makes a case-only `recase` visible as
`keep.txt -> KEEP.txt` and also exposes the actual old-to-new path for `move`
and `move_update` review rows.
Commitment occurs only after the plan session has terminated and released
custody. Execution output discloses fresh-preflight refusal/material drift.
When an effective `update` will overwrite target bytes while trash-on-update is
disabled, review prints the exact count and an irreversible-risk warning. The
typed `execute` response acknowledges that same reviewed risk and is forwarded
as the service's destructive acknowledgement; no implicit or `--yes` bypass is
available. A matching `--commit` token stands for that response, since the
warning was part of the review it was issued for; `--plan-only` prints the
same warning before its token.
Successful safe-subset execution says `completed with exceptions`, itemizes the
blocked/deferred paths, and tells the user to resolve them and re-plan.

## Output And Exit Status

Human output goes to stdout/stderr with actionable reasons and no ambiguous
green-success wording. With `--json` the same exit codes come with one
versioned result object on stdout and events on stderr ([Machine
Output](#machine-output)).

At a typed confirmation prompt, Enter, end of input or any answer other
than the requested word declines the action (`0`). If the input stream
is unavailable or the answer cannot be read or decoded, the CLI reports
an input error (`2`) without authorizing the action.

Implemented exit categories:

| Code | Meaning |
| ---: | --- |
| `0` | success, including declined review and explicit no-op |
| `2` | usage, path, or configuration input error |
| `3` | commitment, fresh-preflight or admission refusal with no managed-data mutation |
| `4` | planning/execution/runtime failure |
| `5` | cooperative cancellation |
| `6` | selected safe work completed, but blocked or deferred items remain |
| `7` | degraded ledger or audit durability |
| `8` | integrity mismatch |
| `9` | verification incomplete (including modified, missing, unsupported, error, or newly baselined during verify) |

For `sync`, a plan with nothing to do exits `0` and one where nothing can run
exits `3`, as does a `--commit` token that does not match; an unreadable token
exits `2` ([Commit tokens](#commit-tokens)). A selection naming an id the plan
does not have, a refused id file, path or pattern, and conflicting selection
or option flags exit `2`; a selection naming an id the plan leaves out, or
leaving nothing selected, exits `3` ([Selection and per-run
options](#selection-and-per-run-options)). `verify --run` exits `3` when
the run's copies cannot be defined or exceed one verify, or the ledger was
replaced before verify started, `0` when the run copied
nothing, `2` when empty or combined with another scope, and `4` when History or
the ledger cannot be read ([Run-scoped verify](#run-scoped-verify)), apart from
the typed errors below.
`sync --json --plan-only --operations-file` exits `2` for a refused path and `4`
when the file cannot be written. Under `--json`, an unexpected error or a
Ctrl+C outside the session wait exits `4`, never `5`, since no cooperative
cancellation settled ([Machine Output](#machine-output)).

`check`, `backup`, `restore` and `reset` use only `0`, `2`, `3` and `4`, as listed under
[Maintenance Commands](#maintenance-commands); they have no headline. So do
the [ledger commands](#ledger-commands): `0` for a result or an explicit no-op,
`2` for a usage, input or settings-file error, `3` for a ledger or settings
lock that refused admission, and `4` for a read or change that failed;
`forget`, `purge` and `prune-history` add `3` for refusals and `7` when History did not
record the whole run.

A typed error from below the command line ends every command the same way,
with the exit, `reason` and guidance its one entry in
`namisync/interfaces/cli_errors.py` gives: a database pair that needs
attention (`3`, `database-pair-refused`, with `namisync check` as the next
step); databases in use or changed while read (`3`, `admission-refused`); a
read or population past the 150,000-row limit (`3`, `admission-refused`,
`reason_detail` `population-limit`, with how to narrow the command); an
invalid `settings.json` beside the ledger (`2`, `configuration`, with how to
correct or move it aside); History that fails its integrity check (`4`,
`history-unreadable`); a session NamiSync no longer holds (`4`,
`did-not-settle`); and three input errors (`2`, `input`): a listing's `--after`
row the location does not hold (`listing-cursor`), a `history --after` cursor
of the wrong form (`history-cursor`), and saved filters that with `--exclude`
exceed the filter limits (`merged-filters`, saying how many are saved).
When `sync` cannot read `settings.json` while planning, it reports the same
access failure as `settings show` (`4`, `could-not-finish`, `reason_detail`
`settings-read`). Errors only one command can word (a refused root or path,
the commit token, the selection, a location) stay with that command. A
command says nothing was changed by its current step (`Nothing was planned.`,
`Nothing was changed.` and the like) only when the step writes nothing before
the error and the error's every raiser raises before its own write; a
migration or new database the same command announced earlier stays done, as
announced, and a refusal still exits `3`. Otherwise, as after a backup or
restore has written or a session has settled, the command does not say it
was refused: it ends `4` `could-not-finish`, with the row's `reason_detail`
(such as `population-limit`) and the guidance, says whether anything changed
is not known there (`backup` and `restore`: the databases may have changed),
or, after a session settled, that its result shown stands, and records that
`result`. A failure after a session was admitted is never reported as one that
did not start: a lost plan or execution wait ends `4` `did-not-settle`, and an
execution whose details cannot be read after it finished ends `4`
`could-not-finish` with its headline and its `result`.

One workflow-owned headline determines the numeric exit with this exact
precedence:
`failed > partial > refused > mismatch > canceled >
verification-incomplete > recording/audit degradation > all-noop > success`.
The filesystem, integrity, recording, audit, disposition, and cancellation
values remain printed even when a higher-priority headline supplies the exit.

`OperationResult.recording` and `.audit` independently carry
`RecordingStatus.OK|DEGRADED`, so CLI can identify which store is behind without
parsing diagnostics. `Disposition` distinguishes refused/discarded unrun work
from an activity that ran but transferred zero bytes.

Exit status derives from typed result, not log text or byte count.
Ledger degradation tells the user to fix ledger path/access and rerun the
activity; an inventory-only rescan is not presented as evidence repair. The
exception is a run stopped because the ledger was replaced: nothing is wrong
with the path, so only that failure and its next step are printed.

Terminal session cleanup is best-effort and never rewrites an already-settled
workflow result or its exit classification. A timeout says that terminal
result and history outcome are already settled, identifies cleanup as the only
pending work, and notes that final service shutdown will retry. Unexpected
per-session cleanup errors are printed rather than swallowed. Every command
inspects final service shutdown; an incomplete shutdown prints the unfinished
session ids and whether resource custody remains held while preserving the
command's domain result.

## Machine Output

Every command accepts `--json`. With it:

- **Standard output** carries exactly one JSON object on one line, written when
  the command ends: the result. Nothing else is written there.
- **Standard error** carries only JSON lines, one per session event the command
  observes: `{"type": "event", "session_id", "seq", "at", "schema_version",
  "body_type", "body"}`, the core event projection (`envelope_to_dict` in
  `namisync/core/events.py`) with its `schema_version` unchanged. Human phase
  and progress lines are not printed, and the human text a command prints on
  either stream goes into the result's `messages`.
- When the CLI observes a session waiting for another NamiSync process, standard error also
  carries one `{"type":"wait","session_id":"…","reason":"another-process"}`
  line for that session. Readers must distinguish this live notice by
  `type` before reading an event envelope. It has no sequence number,
  workflow phase, History entry or copy in `messages`.
- Exit codes and their precedence are those of [Output And Exit
  Status](#output-and-exit-status); the result's `exit_code` always equals the
  process exit code.

Both streams are ASCII. JSON escapes every other character, so C0/C1,
bidirectional and invisible layout controls travel as `\uXXXX` escapes and
decode to the exact text; under `--json` no `[U+XXXX]` marker or `[[` doubling
is applied, to data or to messages. Text must be Unicode scalar values, the
rule of every NamiSync JSON boundary ([FEATURES](FEATURES.md) Defensive JSON
Boundaries): a result holding a surrogate code unit, paired or lone, is not
written. Its replacement keeps `schema`, `version`, `command`, `exit_code`,
`reason` and `reason_detail`, adds `"text_refused": true` and carries no other
data and no messages; an event line is replaced by `{"type": "event-omitted",
"session_id", "seq", "reason": "text-refused"}`, or `"reason":
"unrepresentable"` when its body holds a value with no JSON form. Scanning refuses such
filenames and argument admission refuses such arguments, so in practice only
diagnostic text from the system can hold one.

### Result object

| Field | Meaning |
| --- | --- |
| `schema` | `"namisync.result"` |
| `version` | `1`; a new version when a field changes meaning or goes away |
| `command` | the subcommand, or `null` when a usage error came before one was known |
| `exit_code` | the process exit code |
| `reason` | `null` when the command reached its end and its exit is its last session's typed result or success; otherwise why it ended where it did (a usage, input or configuration error, a refusal, a no-op, a check that needs attention, an unexpected end). Where a session's typed result also supplied that exit, as for `planning-did-not-complete`, `result` holds it |
| `reason_detail` | the typed code behind `reason` when there is one (the pair's refusal reason, the run-scope refusal, the commit difference, the location state, which input was refused, `population-limit` for the 150,000-row limit, `ledger-replaced` for a ledger replaced while the command ran), else `null`. For `history-admission-refused`, `ledger-admission-refused`, `ledger-unreadable` and `unexpected-error` it is the type name of the error that refused the database or ended the command: a diagnostic, not a code that stays stable within schema version 1 |
| `messages` | the lines the command prints without `--json`, in order, each `{"stream": "stdout" or "stderr", "text"}`, except per-operation, per-item, per-row and per-run listings, which the data fields carry |

`reason` is one of `invalid-request`, `usage`, `help`, `configuration`,
`input`, `database-pair-refused`, `admission-refused`, `could-not-start`,
`did-not-settle`, `planning-did-not-complete`, `plan-refused`,
`nothing-to-do`, `nothing-can-run`, `nothing-selected`, `selection-refused`
(`reason_detail` `unknown-operation` or `excluded-operation`), `commit-mismatch`,
`execution-not-admitted`, `operations-file-failed`, `location-unresolved`,
`unknown-location`, `run-scope-refused`, `nothing-to-verify`, `unknown-run`,
`history-admission-refused`, `history-unreadable`, `ledger-admission-refused`,
`ledger-unreadable`, `no-databases`, `needs-attention`, `maintenance-refused`,
`forget-refused` and `purge-refused` (`reason_detail` `changed`,
`ledger-in-use` or `tasks`),
`prune-refused` (`changed`, `history-in-use` or `history-unavailable`),
`history-degraded` (`not-recorded` or `partial`), `could-not-finish`,
`unexpected-error` or `interrupted`. The [ledger
commands](#ledger-commands) add these `reason_detail` values:
`settings-busy` (`admission-refused`), `settings-read` and `settings-save`
(`could-not-finish`), `listing-needs-no-refresh`,
`no-refresh-needs-location-id`, `run-with-filters` and
`json-needs-review-only-or-commit` (`usage`), and
`settings-key`, `settings-value`, `settings-option-as-value`, `merged-filters`,
`listing-cursor`, `history-cursor`, `unknown-path`, `visibility-path`,
`forget-token-unreadable`, `purge-token-unreadable`, `prune-history-token-unreadable`,
`prune-days` and `reset-token-unreadable` (`input`).
`merged-filters` also ends a `sync` whose saved filters with `--exclude`
exceed the filter limits. A `missing acknowledge` or `restore` that stops
part way ends `could-not-finish` with the error's type name as a
diagnostic `reason_detail`, or `interrupted` after an interrupt. If the
ledger was replaced, it ends `could-not-finish` with `ledger-replaced`, or
`admission-refused` with it when no row had changed, and `visibility` counts
the rows settled before that.

Whatever ends a command, `--json` writes exactly one result object, unless
stdout or stderr itself can no longer be written (a closed pipe), when Python
ends the process. An exception the command does not handle gives `unexpected-error`, with the
exception's type as `reason_detail` and its text in `messages`; Ctrl+C
outside the session wait gives `interrupted`. Both exit `4` because the command
did not finish. For an unhandled exception or interrupt, `messages` says the
effects of any session are unknown and directs the user to `namisync history`
before another run. Only text mode shows a traceback in these cases.
Typed errors with an entry ([Output And Exit Status](#output-and-exit-status))
and [interrupts handled by Sync](#concurrency-and-control) get their own
messages.

The other fields are the views the human output renders, field by field: enums
by value, paths and times as text, and byte counts as the decimal strings the
views carry. `result` is the session's `OperationResultView` (headline and
every axis, phases, bytes, error and recording issues) whenever the exit code
comes from a session, a failed planning session included. When the ledger was
replaced under a `verify --run`, its `error` and recording issue say to run the
command again, as `messages` do; the event lines and the run in History keep
the recorded text, whose next step is the desktop's. By command:

- `sync`: `databases` (what was migrated or created, when the pair was
  updated), `selection_refused` (`unknown` ids, and `excluded` ones with each
  `operation_id`, `outcome` and `reason`, when the selection was refused),
  `review`, `operations_file`, `token` (with `--plan-only`),
  `commit` (`{"outcome": "match", "executing": N}`, or `{"outcome":
  "mismatch", "difference", "reviewed", "current"}` with each token's fields;
  `current`'s `selection_digest` and `selected_count` are `null` when this
  command's selection could not be applied to the changed plan),
  `execution` (`run`, every item, `refusals`, `commitment_error`) and
  `result`.
- `inventory`, `baseline`, `verify`, `rebaseline`: `databases`, `location`
  (the inventory details, or the resolution that was refused) and `result`;
  `inventory` adds `rows` and `mappings` when listed, the others every item as `items`,
  and `verify --run` adds `run_scope`, the workflow's `RunScope` with its
  copied paths.
- `history`: `runs`, `next_cursor` (`null` when no more runs match) and
  `filters` (`kind`, and `since` as UTC text, each `null` when not given), or
  with `RUN` the `run` and every held item in `items`. Both include
  `held_item_count`, `removed_item_count`, `prune_stage` and `pruned_at`
  ([History](HISTORY.md#pruning)), and each run's `note` or `null`.
  With `RUN`, `earlier_related_run` and `later_related_run` are the
  neighboring [desktop run](HISTORY.md#related-desktop-runs) tokens
  in recording order, each `null` if absent. Both are `null` on lists.
- `prune-history` returns `review` with `stage_one` and `stage_two` counts,
  `all_details_before` and `changes_before` in UTC, `reclaimable_bytes` and
  `token`. After commit, `prune` holds the actual stages, `check`, `compacted`,
  `error` and the advisory `history` record (`state`, `run`, `problem`,
  `direction`) or null. On Ctrl+C during pruning or compaction, `check`
  is `interrupted` and the counts cover only committed batches.
- `settings show` and `settings set`: `settings` (every key's value) and
  `settings_file` (`path`, `exists`); `settings set` adds `setting` (`key`,
  `value`, `previous`, and `saved`, `false` when the value was already in
  effect and nothing was written). Their `command` is both words, as is
  `missing`'s.
- `recent`: `recent` (`sources`, `targets` and `pairs`, each location with its
  id, volume, volume-relative path, mount hint and last use).
- `locations`: `locations`, one entry per location in id order, each with
  `location` (`location_id`, `volume_id` with `serial` and `fs_type`,
  `volume_label`, `volume_relative_path`, `mount_hint`, `recorded_root`, or
  `null` with no mount recorded, `created_at` and `last_seen_at`) and
  `counts` (`location_id`, `total`, `verified`, `unverified`, `modified`,
  `mismatched`, `missing`, `acknowledged`, `mappings`, the active pairings,
  and `removed_mappings`, the removed ones). The human
  per-location lines are left out of `messages`.
- `forget`: `review` (`location_id`, `volume_id`, `volume_relative_path`,
  `mount_hint`, `location_text`, `inventory_rows`, `mappings`,
  `removed_mappings`, `correspondence_pairs`, `run_rows`, `token` and
  `history_problem`, `null` when History can record), and after a commit
  `forget` (the same counts as deleted, `location_text`, `history`
  (`recorded`, `partial` or `not-recorded`), `history_run`,
  `history_problem` and `history_direction`, what to do about it; both `null`
  when recorded).
- `purge`: `review` (`location_id`, `volume_id`, `volume_relative_path`,
  `mount_hint`, `location_text`, `rows`, `correspondence_pairs`,
  `source_paired_rows`, `paired_warning`, `null` when no row is a pair's
  source side, `token` and `history_problem`), and after a commit that
  deleted rows `purge` (`location_id`, `location_text`, `rows` and
  `correspondence_pairs` as deleted, and `history`, `history_run`,
  `history_problem` and `history_direction` as `forget`'s).
- `inventory --no-refresh` and `missing list`: `location_id`,
  `recorded_root` (where the location was last recorded, or `null`), `rows`
  (the inventory row views) and `next_after` (the row to continue after, or
  `null`).
- `missing acknowledge` and `missing restore`: `visibility` (`action`,
  `location_id`, `rows`, and the `applied`, `noop`, `stale` and `conflict`
  counts; counts only, since a location may hold more rows than one result
  should carry), or `unmatched_paths` when a `--path` matched no row.
- `check`: `pair`, `checks` (per role, `role`, `state`, `problems` and
  `released`, true when read as NamiSync 0.1.0's) and `files` (per role, `temporaries` with `path`,
  `kind` and `size`, and `migration_backups` with `path`, `role`, `version`,
  `at` and `size`, and `archives` and `set_aside` with file paths.
  A role whose folder could not be listed has no entry). `backup`: `pair`, `backups`, `removed` and
  `removal_failures`; `restore`: `pair`, `restore`, `kept` and `history`
  (`state`, which is `recorded`, `partial` or `not-recorded`, `run`, `problem`
  and `direction`; `null` when nothing was restored).
- `reset` returns `review` with `role`, `path`, `state`, `problems`, `counts` or `null`, and
  `token`. A commit returns `pair`, `history` and `kept` as for restore, and
  `reset` with `role`, `kept`, `kept_as` (`archive` or `replaced`) and
  `instance_id` for a ledger. A refusal has `reset: null` and
  `maintenance-refused`, with `changed` for a stale review.

### Agent review

`sync --json` never reads standard input: it needs `--plan-only` or `--commit
TOKEN`, and without either exits `2` (`usage`,
`json-needs-plan-only-or-commit`) before anything opens. An agent reviews with
`--plan-only` and commits with `--commit` as in [Commit tokens](#commit-tokens).

`review` leads with what a decision needs, from the review and selection
views; the CLI derives no policy. It holds `source`, `target` and their
volumes, `deletion_policy`, `trash_on_update`, `filters`, `preservation`,
`propagate_source_casing`, `capacity` (required and free bytes, and
reclaimable temporary bytes, `null` when free space alone covers the
requirement, as the human line's `not-needed`), `fingerprint`,
`selection_digest`, `readiness` (`ready`, `refused`, `nothing-to-do`,
`nothing-can-run` or `nothing-selected`), `operation_count`,
`operations_by_kind` (count and content bytes per kind), `selection`
(runnable, blocked, deferred and skipped counts, and each exclusion outcome
and reason with its count), `destructive`, `warnings` and `refusals`. All of
it reflects this command's [selection](#selection-and-per-run-options).

`destructive` is the selection's destructive breakdown: `counts` per kind
(`update`, `move_update`, `trash`, `delete`), their `total`,
`irreversible_update_count` (updates replacing target bytes with
trash-on-update disabled) and `irreversible_operation_count`; then the selected
destructive operations themselves in plan order, at most `bound` of them
(1,000, the CLI's own number), with `omitted` counting the rest, which the
operations file holds.

`--operations-file PATH`, accepted only with `--json --plan-only` (otherwise
exit `2`), writes every plan operation, blocked and deferred ones included, as
one ASCII JSON line each in plan order: `operation_id` (the operation's
deterministic id), `kind`, `source_path`, `target_path`, `prior_target_path`,
`reason`, `blocked_reason`, `selection_outcome`, `selection_reason` and
`content_bytes`, the shape of a `destructive` entry. It stays the complete
plan under a selection: an operation the selection left out keeps its line,
with `selection_outcome` `skipped` (or `deferred` when what it depends on was
left out). Its line count equals
`review.operation_count`; `operations_file` names the path and that count. The
path is refused with exit `2` (`input`, `operations-file-refused`), before the
pair is opened or migrated and with nothing written, when it is not a path to
an ordinary file (a device name such as `nul`, a stream, an ambiguous
component), is the selected pair's database, claim or SQLite sidecar file or
its `settings.json`, lies at or under either root, names a folder, or is in a
folder that does not exist. Which file or place the path names is decided by
volume and file identity through `core/place_identity.py`, the owner database
placement uses ([DATABASE](DATABASE.md#implemented-foundation)), so a `\\?\`, `\\?\UNC\`, admin-share
(`\\localhost\C$`), 8.3, case, junction or hard-link spelling gets the same
answer as the plain one. The message names what the path is.
The file is written once a review exists, whatever its readiness, so a refused
or fully blocked plan still has one and a failed planning session has none. It
is written to a temporary file in the same folder that then replaces the path;
a write that fails leaves the path as it was, issues no token and exits `4`
(`operations-file-failed`).

### Usage errors

The parser reports a usage error or help before it knows a command's options,
so that choice is made from the arguments alone: when `--json` is spelled out
in full before any `--`, usage errors, help and the 65,536-byte argument
refusal are a result object whose messages hold the parser's text, uncolored.
An abbreviation the parser accepts, such as `--js`, gives machine output once
parsing succeeds, but its usage errors and help stay human text.

## Concurrency And Control

Mutating commands submit to dispatcher and obey cross-process physical-volume
custody. Read-only history can run with GUI or other sessions. During a session
wait, Ctrl+C requests cancellation once. The CLI reports whether the request
was accepted and waits for cleanup, custody release and the final result.
Only a settled cancellation gives exit `5`. Execution, inventory and integrity
sessions that finish before cancellation takes effect keep their actual
result and exit code.

If planning completes despite Ctrl+C, Sync stops before review, token issuance
or execution, including when re-planning for `--commit`. This interruption and
Ctrl+C at the `execute` prompt both exit `4` (`interrupted` in machine output).

## Safety

Paths are ordinary arguments, never interpolated into a shell. Output escapes
the desktop's defended C0/C1, bidirectional, line and invisible layout controls
as ASCII `[U+XXXX]` markers in review, progress, results, history and diagnostics,
including parser errors. Literal `[` becomes `[[`, so a filename containing
`[U+0085]` remains distinguishable from an actual U+0085 control. Marker output
also works with redirected Windows code-page streams; ordinary Unicode and
Windows path separators retain their spelling when the selected output encoding
can represent them. Unencodable characters use the same ASCII `[U+XXXX]`
markers, including in parser diagnostics, so redirected output remains complete.
The CLI preserves the stream's encoding and ownership; real write or flush
failures retain their existing handling. Rendering does not alter filesystem
paths or operation identity. Under `--json`, ASCII JSON escaping takes the
markers' place and keeps the text exact ([Machine Output](#machine-output)).
Runtime validation names missing/nonexistent/unusable paths
and the corrective action. Mirror deletion is not exposed. Database defaults
remain local and outside managed roots.

## Expectations Of Other Modules

- Dispatcher supplies admission, control, state, and events; CLI does not start
  modules directly.
- Workflow adapters own plan/inventory/integrity/history sequencing.
- Typed results supply exit classification and reason codes; CLI does not parse
  log strings.
- Database/history overrides are passed through composition to every relevant
  repository, recorder, and observer.
- Desktop availability is discovered at the composition root, not inferred by
  swallowing an unknown subcommand.

## Accepted M2 Additions

Accepted as M2-B12 ([M2_PLAN](M2_PLAN.md#segment-b--see-and-act-on-what-happened),
user decisions 2026-11-20 and 2026-12-14). Every B12 sub-row has landed and
moved to the command sections above: commit tokens (M2-B12a) to [Commit
tokens](#commit-tokens), run-scoped verify (M2-B12b) to [Run-scoped
verify](#run-scoped-verify), machine output (M2-B12c) to [Machine
Output](#machine-output), selection with per-run options (M2-B12d) to
[Selection and per-run options](#selection-and-per-run-options) and the ledger
commands (M2-B12e) to [Ledger Commands](#ledger-commands). No flag plans and
executes unreviewed.

[Ledger Commands](#ledger-commands) covers locations, forget, purge and
History pruning. [Maintenance Commands](#maintenance-commands) covers reset.
The pruned refusal is under [Run-scoped verify](#run-scoped-verify).

Not ported: tree browsing, search and sort (query the JSON instead), batches
(shell loops and exit codes), the folder picker, appearance, Plan Again (run
the command again) and Pause/Resume (Ctrl+C requests cancellation of a foreground run).

## Latent Features

Durable plan files and service/client transport reuse versioned
request/result/event schemas. They do not add
direct module calls or a no-review shortcut. A local-pipe client would be a
transport replacement behind the same command adapter. The CLI gains no
queue control (M2-B8).

## PoC Hardening

- Real invocation tests prevent the dead-subcommand `argv=None` defect.
- Both database overrides prevent tests/invocations from writing real user
  history.
- Activity-kind rendering prevents subject workflows showing `None → None`.
- Refusal/partial/no-op exit categories prevent zero-operation false success.
- Shared workflow sequencing automatically inventories before baseline/verify.
- Explicit root/id and mount choices prevent a location command from borrowing
  identity or role from another argument.
- Required selected scope plus `--accept-current-evidence` prevents accidental
  full-location rebaseline.
