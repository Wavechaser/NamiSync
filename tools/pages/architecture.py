"""Architecture page: blocks, wires, contracts, states and traces of NamiSync now.

The model below is curated from the source, ARCHITECTURE.md and the component
documents; line counts and format versions are read from the checkout when the
page is built. ``collect`` checks that every reference in the model resolves.
"""

from __future__ import annotations

from pathlib import Path

from ._common import source_figures

# Review these two with the model whenever the architecture changes.
STATUS = "with M2's feature segments A to D closed, and G, S and O finishing it before release"
REVIEWED = "1 Jan 2027"


SOURCE_SUFFIXES = {".py", ".js", ".css", ".html"}


def collect(root: Path, *, tests: bool = True) -> tuple[dict, list[str]]:
    """Return the page data for the checkout at ``root`` and what it could not place.

    The warnings name source files no block owns and format versions that could
    not be read; the page still builds, with those parts missing or marked.
    """

    src = source_figures(root, tests=tests)
    v = src["versions"]
    schemas = f"ledger v{v['ledger']}, history v{v['history']}"
    R = root / "namisync"
    owned: set[Path] = set()

    def loc(*pats: str) -> int:
        n = 0
        for p in pats:
            for f in sorted(R.glob(p)):
                owned.add(f)
                with open(f, encoding="utf-8", errors="replace") as h:
                    n += sum(1 for _ in h)
        return n

    A = "interfaces/web/assets/"
    W = "interfaces/web/"
    nodes = []
    def node(id, name, short="", files=(), parent=None, path="", desc="", states=(), notes=(), area=None, col=None, ext=False):
        nodes.append({k: v for k, v in dict(id=id, parent=parent, name=name, short=short, desc=desc, path=path,
            loc=loc(*files) if files else 0, states=list(states), notes=list(notes), area=area, col=col, ext=ext).items() if v not in (None, "", [], 0, False)})

    # ---- desktop page
    node("page", "Desktop page", "Plain ES modules in WebView2 under a strict CSP; renders only what the host projects.", area="page", col="if", path="interfaces/web/assets",
         desc="The front end: no framework, no network (connect-src 'none'). It treats every server projection as authoritative and holds only presentation state.")
    node("page.app", "App controller", "Wires rail, work panel and settings; one owner for page and task moves.", [A + "app.js", A + "panels.js", A + "navigation.js"], "page", A + "app.js")
    node("page.commands", "Task commands", "Coordinates starts, presets, review reads, session controls, release and Close.", [A + "task_commands.js", A + "setup_commands.js", A + "preset_commands.js", A + "session_commands.js", A + "review_commands.js", A + "startup_commands.js"], "page", A + "task_commands.js")
    node("page.bridge", "Bridge client", "One wrapper per command, policy table, drain loop.", [A + "bridge.js"], "page", A + "bridge.js",
         desc="Client side of the command bridge. COMMAND_POLICY_CONTRACT mirrors each command's response policy; startTaskDrain reads the latest revision and acknowledges presented results.")
    node("page.rail", "Task rail and status", "Task list and filter, progress, Pause, Resume and Stop all, Close finished; up to 128 tasks.", [A + "rail.js", A + "task_status.js", A + "close_finished.js"], "page")
    node("page.record", "Task record and causes", "One record per task; reads checked by identity tokens; one cause table for every message.", [A + "task_record.js", A + "read_token.js", A + "causes.js"], "page", A + "task_record.js",
         desc="Since M2-A13 each task is one record (host snapshot, shown reviews, the page's attempts, stated causes) read only through pure accessors. Every read captures an identity token and is current while its slot still holds it, replacing client revision counters. Every message the page states is a cause from one closed table.")
    node("page.setup", "Setup and defaults", "Sync-plan or inventory setup, recents, presets, batch pairs up to 48.", [A + "setup.js", A + "settings.js", A + "settings_commands.js", A + "presets.js"], "page")
    node("page.plan", "Plan review", "Plan pane: facets, selection, move destinations, execution confirm.", [A + "plan_review.js", A + "plan.js", A + "execution_confirmation.js"], "page")
    node("page.inv", "Inventory review", "Inventory pane: integrity runs, acknowledge and restore.", [A + "inventory_review.js", A + "integrity.js"], "page")
    node("page.history", "History page", "Recorded runs by activity and date, one run's detail and items, Open in Setup.", [A + "history.js", A + "history_commands.js"], "page", A + "history.js",
         desc="history_commands.js owns the filter, the time range, the page of runs with its cursors, and the open run; history.js draws them. The page writes one thing, a run's plain-text note. A run opens in Setup as typed folders only: no id, option or plan goes with it.")
    node("page.data", "Locations and Database pages", "Ledger locations with counts, purge and forget; check, back up and restore the databases, prune History.", [A + "data.js", A + "data_commands.js"], "page", A + "data.js",
         desc="One command owner (data_commands.js) holds the location list, each location's counts, what the last check found, and the single action in progress. Purge and forget take the same three steps: a review, one confirmation of what it counted, and a commit carrying the review's token.")
    node("page.browse", "Browse", "Compare two folders, map a folder's disk usage, list the drives.", [A + "comparison.js", A + "storage_chart.js", A + "volumes.js"], "page", A + "comparison.js",
         desc="One panel drawn for either kind of Browse task: the merged comparison tree, or the Storage table with its icicle chart. volumes.js is the drive list on Browse Setup. Reopening a Browse task fills in its folders and starts nothing.")
    node("page.review", "Shared review surface", "One toolbar, status card, details pane, task function selector and data table for Plan and Inventory.", [A + f for f in ["review_surface.js", "review_toolbar.js", "review_status.js", "review_details.js", "view_selector.js", "data_table.js"]], "page", A + "review_surface.js",
         desc="Segment A made Plan and Inventory one review surface: shared chrome (M2-A6a), one windowed row table that Setup also uses (M2-A6b, M2-A7), and one set of read flows with a single read owner and action renewer (M2-A13c).")
    node("page.widgets", "Shared widgets", "Table controller, columns, filter and row menus, calendar, page parts, icons and formatting.", [A + f for f in ["table_controller.js", "table_columns.js", "filter_menu.js", "row_menu.js", "row_highlight.js", "file_row.js", "calendar.js", "page_parts.js", "render.js", "format.js", "icons.js"]], "page")
    node("page.look", "Theme, readiness, about", "Theme combobox, OS appearance consumer, readiness echo, CSS tokens.", [A + f for f in ["theme.js", "theme_commands.js", "appearance.js", "readiness.js", "about.js", "legal_content.js", "*.css", "index.html"]], "page")

    # ---- desktop host
    node("host", "Desktop host", "Python side of the GUI: trust, commands, drains and review windows.", area="host", col="if", path="interfaces/web")
    node("host.host", "Host composition", "run_desktop: single instance, close controller, refuses elevated runs.", [W + "host.py"], "host", W + "host.py", states=["closephase"],
         desc="Composition root of the desktop: instance lease, NamiSyncService, TaskRegistry, BridgeDispatcher, UiStateOwner, appearance, document channel, readiness gate and close controller.")
    node("host.bridge", "Bridge dispatcher", "Exact-origin trust, 64 KiB request wall, envelope v1.", [W + "bridge.py"], "host", W + "bridge.py",
         desc="BridgeDispatcher.dispatch admits one JSON request from the exact trusted document, bounds it before parsing into presentation values, asks readiness to admit the command, and returns a v1 response envelope capped at 8 MiB.")
    node("host.commands", "Command table", "Each CommandSpec binds a validator and handler to a phase, work class and response policy.", [W + "commands.py"], "host", W + "commands.py")
    node("host.drain", "Task registry and drain", "Per-task delivery state, read_task_snapshot, review state owners.", [W + "drain.py"], "host", W + "drain.py",
         desc="TaskRegistry implements TaskAuthority. It owns command receipts, snapshot reduction, delivery generations and the Plan and Inventory review states. An import contract forbids it from reaching the dispatcher, service or lifecycle aggregate.")
    node("host.snapshot", "Task snapshot", "Reduces observer updates into snapshot v8 with ETA.", [W + "task_snapshot.py"], "host", W + "task_snapshot.py")
    node("host.review", "Review windows", "Plan and Inventory review state, visible sequence, 256-row windows.", [W + f for f in ["plan_review.py", "inventory_review.py", "review_view.py", "visible_sequence.py", "row_highlight.py"]], "host", states=["planfilters", "invfilters"])
    node("host.browse", "Browse views and drives", "Views over a finished comparison or Storage scan; drive queries.", [W + "comparison_review.py", W + "storage_review.py", W + "volumes.py"], "host", W + "comparison_review.py", states=["storagelisting"],
         desc="Each view belongs to one task and reads only its completed snapshot. Storage also lists the open folder afresh, waiting at most four seconds. Each drive is queried on its own daemon thread with a 3 s deadline, so one unreachable drive never holds up the others.")
    node("host.shell", "Shell actions", "Copy path, show in Explorer, Properties, for one row.", [W + "shell_actions.py", W + "native_shell.py"], "host", W + "shell_actions.py",
         desc="The page names a row, never a path. The path recorded for that row is checked again by the workflows (shell_paths.py) before Windows is asked, once and without a retry.")
    node("host.feedback", "Taskbar and banners", "Task progress and attention on the Windows taskbar; optional banners when background work ends.", [W + f for f in ["feedback.py", "notifications.py", "taskbar.py", "notification_preferences.py"]], "host", W + "feedback.py",
         desc="The taskbar and the banners each have their own worker thread, so Windows can never stall a task or the exit. Banners are off until chosen in Settings, and results that end within two seconds share one. Only a failure, a refusal or a checksum mismatch flashes the button, and nothing here brings the window to the front.")
    node("host.channel", "Document channel", "Sole host-to-page sink; 64 KiB posts, 64 queued.", [W + "document_channel.py"], "host", W + "document_channel.py")
    node("host.ready", "Readiness gate", "Bilateral document liveness before commands open.", [W + "readiness.py"], "host", W + "readiness.py", states=["readiness"])
    node("host.look", "Window appearance and frame", "Mica with the page extended into the caption, dark mode, high contrast and accent from Windows.", [W + "appearance.py", W + "frame.py"], "host", W + "frame.py")
    node("host.misc", "Slots, paths, runtime probe", "Opaque folder slots, app path leases, WebView2 probe, logging.", [W + f for f in ["slots.py", "paths.py", "pywebview_runtime.py", "logging_config.py", "_exception_graph.py", "recall.py", "__init__.py"]], "host")

    # ---- CLI
    node("cli", "CLI and launcher", "namisync and namisync-gui entry points.", area="cli", col="if", path="interfaces")
    node("cli.cli", "CLI adapter", "sync, inventory, baseline, verify, rebaseline, history, locations, purge, forget, prune, missing, recent, settings, check, backup, restore, reset; --json everywhere.", ["interfaces/cli.py", "interfaces/cli_errors.py"], "cli", "interfaces/cli.py")
    node("cli.launcher", "Launcher", "Starts the CLI or the desktop host; startup error dialog.", ["interfaces/launcher.py", "__main__.py", "__init__.py", "version.py", "interfaces/__init__.py", "modules/__init__.py"], "cli")
    node("cli.ingress", "Command ingress", "Whole-request 65,536-byte bound on CLI arguments.", ["interfaces/command_ingress.py"], "cli")

    # ---- application
    node("app", "Application", "The service facade both adapters share, and the single owner of task effects.", area="app", col="if", path="interfaces")
    node("app.service", "Service facade", "NamiSyncService: composes runtime, dispatcher, observer and lifecycle.", ["interfaces/service.py"], "app", "interfaces/service.py",
         desc="Primitive typed views over workflows and dispatcher state. It registers eight workflow kinds (plan, execution, inventory, baseline, verify, rebaseline, comparison, storage) with the dispatcher and implements TaskLifecyclePort for the desktop.")
    node("app.lifecycle", "Task lifecycle", "Receipts, association, compensation, settlement; 128 task effects.", ["interfaces/task_lifecycle.py"], "app", "interfaces/task_lifecycle.py", states=["tasklife"],
         desc="The sole application owner of domain-effect receipts, task/session association, admission compensation, plan retirement and logical settlement. It never calls adapters or the dispatcher.")
    node("app.port", "Task lifecycle port", "Narrow protocol and views the desktop may use.", ["interfaces/task_port.py"], "app", "interfaces/task_port.py", states=["tasksummary"])
    node("app.recovery", "Saved tasks", "Admission, replacement, pause and Close against the desktop's saved rail.", ["interfaces/task_recovery.py"], "app", "interfaces/task_recovery.py", states=["savedtask"],
         desc="Owns the desktop's saved tasks while it runs (Segment C). A start, a replacement or a Close is saved before it takes effect. Only a new Sync plan may go on unsaved, with a warning and Execute unavailable. The CLI has no part in it.")
    node("app.observer", "Session observer", "One thread per observed session turns event streams into sink views.", ["interfaces/session_observer.py"], "app", "interfaces/session_observer.py")
    node("app.ui", "UI state owner", "Versioned cosmetic sections in ui-state.json, never sync authority.", ["interfaces/ui_state.py"], "app", "interfaces/ui_state.py", states=["theme"])

    node("app.guidance", "Database guidance", "Words the next step after a database or History problem, once per interface.", ["interfaces/database_guidance.py", "interfaces/powershell.py"], "app", "interfaces/database_guidance.py",
         desc="The layers below state a condition with typed facts and never name a command. This module turns those facts into directions: the CLI's name its own commands, the desktop's are command lines that run as pasted, quoted by powershell.py.")

    # ---- dispatcher
    node("disp", "Dispatcher", "Domain-blind admission, custody, control and event fan-out. Imports core only.", area="disp", col="co", path="dispatcher", states=["session", "control"])
    node("disp.dispatcher", "Dispatcher", "submit, pause, resume, cancel, close, shutdown; scheduler thread.", ["dispatcher/dispatcher.py", "dispatcher/__init__.py"], "disp", "dispatcher/dispatcher.py")
    node("disp.bus", "Event hub", "Per-session sequencing, bounded replay, audit pump.", ["dispatcher/event_bus.py"], "disp", "dispatcher/event_bus.py", states=["hubclose"])
    node("disp.custody", "Volume custody", "Resource leases: in-process set or Windows named mutexes.", ["dispatcher/custody.py"], "disp")
    node("disp.store", "Session store", "Optional process-local mirror of session metadata. The app runs without one; what survives a restart is in the recovery store.", ["dispatcher/store.py"], "disp")
    node("disp.contracts", "Registry contracts", "WorkflowRegistration, PreparedSession, AuditObserver, control matrix.", ["dispatcher/contracts.py"], "disp")

    # ---- workflows
    node("wf", "Workflows", "The only place modules meet: sequencing, continuation, selections, projections.", area="wf", col="co", path="workflows")
    node("wf.sync", "Sync workflow", "run_plan and run_execution, settlement on cancel and failure.", ["workflows/sync.py"], "wf", "workflows/sync.py", states=["phases", "exclusion"],
         desc="Planning session: scan source, scan target, plan, observe, review preflight, terminal review artifact. Execution session: commitment, observe, execution preflight, execute, optional linked verify. Phase is explicit continuation state, never inferred from events.")
    node("wf.inventory", "Inventory and integrity", "run_inventory, run_integrity, location and volume binding.", ["workflows/inventory.py"], "wf", "workflows/inventory.py", states=["locstate"])
    node("wf.runtime", "Workflow runtime", "LocalWorkflowRuntime: wires db and modules, retained reviews.", ["workflows/runtime.py", "workflows/__init__.py", "workflows/disk_scheduling.py"], "wf", "workflows/runtime.py")
    node("wf.proj", "Projections and views", "Plan and inventory projections, node trees, UI-safe views, shell path checks.", ["workflows/" + f for f in ["plan_projection.py", "inventory_projection.py", "node_tree.py", "sibling_order.py", "views.py", "recall.py", "selection.py", "shell_paths.py"]], "wf", states=["resultcat"])
    node("wf.review", "Execution review", "Retained execution review and evidence reads.", ["workflows/execution_review.py", "workflows/models.py"], "wf", states=["evstate"])
    node("wf.dbpair", "Database pair", "Ensure, upgrade, validate, check, back up, restore, reset.", ["workflows/database_pair.py", "workflows/_database_pair_native.py", "workflows/database_maintenance.py"], "wf", states=["dbpair"])

    node("wf.presets", "Presets", "Preset views and flags; apply admits folders afresh.", ["workflows/presets.py"], "wf", "workflows/presets.py")
    node("wf.browse", "Comparison and Storage", "Two-folder comparison, disk usage census, drive overview.", ["workflows/comparison.py", "workflows/storage.py", "workflows/volumes.py"], "wf", "workflows/comparison.py", states=["comparestatus"],
         desc="Read-only workflows behind Browse. A comparison walks both folders in full and merges them by path, using the planner's own test for equal files; recording the scans in the ledger is a choice, off by default. Storage walks one folder or drive, up to a million folders, and rolls allocated and logical sizes up the tree. Neither result outlives its task.")
    node("wf.queued", "Saved run input", "Encodes and decodes the exact plan or check a queued or paused run needs.", ["workflows/queued.py"], "wf", "workflows/queued.py",
         desc="Turns a committed execution or an integrity check into bounded frames and back. Decoding rebuilds the plan and checks its fingerprint and the committed selection again; it never invents a scan, a review or a new commitment.")

    # ---- modules
    node("mods", "Domain modules", "Each imports core only and never a sibling, behind a small facade.", area="mods", col="mo", path="modules")
    node("mods.scanner", "Scanner", "scan → ScanResult: enumeration, capabilities, completeness; walk_storage for disk usage.", ["modules/scanner.py"], "mods", "modules/scanner.py")
    node("mods.planner", "Planner", "plan → Plan: pure, deterministic, fingerprinted intent.", ["modules/planner.py"], "mods", "modules/planner.py", states=["opkind"])
    node("mods.preflight", "Preflight", "observe (read-only I/O) then preflight (pure judge) → Verdict.", ["modules/preflight.py"], "mods", "modules/preflight.py", states=["refusal"])
    node("mods.executor", "Executor", "execute → OperationResult: guarded mutation, atomic publish.", ["modules/executor/__init__.py"], "mods", "modules/executor", states=["outcome", "execreason"],
         desc="Owns operation policy, final-touch guards, retry, continuation, cancellation settlement, progress and record-after-success. Leaves do not import each other.")
    node("mods.executor.runtime", "Runtime", "Per-operation loop, policy, settlement.", ["modules/executor/runtime.py"], "mods.executor")
    node("mods.executor.native", "Native leaf", "Windows handles, root admission, mutation primitives.", ["modules/executor/native.py"], "mods.executor")
    node("mods.executor.pipeline", "Copy pipeline", "Bounded single-file read, hash, write.", ["modules/executor/pipeline.py"], "mods.executor")
    node("mods.verifier", "Verifier", "baseline, verify, rebaseline, verify_post_copy emit reliable IntegrityOutcome events.", ["modules/verifier/__init__.py"], "mods", "modules/verifier", states=["integrity", "invverify"])
    node("mods.verifier.engine", "Engine", "Classification and conditional recording.", ["modules/verifier/engine.py"], "mods.verifier")
    node("mods.verifier.native", "Unbuffered reader", "Cache-honest, handle-bound Windows reads, XXH3-128.", ["modules/verifier/native.py"], "mods.verifier")

    # ---- db
    node("db", "Database", "Sole ledger writer, history observer, readers, schema and claims.", area="db", col="db", path="db")
    node("db.recorder", "Ledger recorder", "LedgerRecorder and run-bound SyncRunRecorder; writes every run, inventory and evidence change.", ["db/recorder.py", "db/writer.py"], "db", "db/recorder.py", states=["recdisp"])
    node("db.repo", "Ledger repository", "Read-only inventory, mapping and evidence snapshots.", ["db/repositories.py"], "db", "db/repositories.py")
    node("db.locmaint", "Purge and forget", "Review digest and one delete transaction for a location.", ["db/forget.py", "db/purge.py"], "db", "db/forget.py",
         desc="Purge deletes a location's acknowledged-missing rows; forget deletes the location with its rows and sync pairings. Both run outside the recorder, under the ledger's exclusive claim, and delete only if the population still matches the reviewed digest. No file on disk is touched.")
    node("db.adoption", "Checksum adoption", "Copies a checksum between two records of one compared file.", ["db/adoption.py"], "db", "db/adoption.py",
         desc="After a recorded comparison, a file that has no checksum can take its counterpart's as an unverified expectation. One ledger transaction writes only the reviewed pairs whose records are still exactly as reviewed. No file is opened or hashed.")
    node("db.recovery", "Desktop recovery store", "recovery.db: up to 128 saved tasks, plus the input of queued and paused runs.", ["db/recovery.py"], "db", "db/recovery.py",
         desc="A separate SQLite database that only the desktop writes, under a claim it holds from inspection to shutdown. Database maintenance may only ask whether saved work blocks it, yes or no.")
    node("db.history", "History", "HistoryObserver writes windowed, hash-chained audit; paged readers, run notes, pruning, related runs.", ["db/history.py", "db/prune.py"], "db", "db/history.py", states=["histdisp"])
    node("db.schema", "Schema and migration", f"{schemas.capitalize()}. Migrates every version since v0.1.0's ledger v4 and History v8.", ["db/schema.py", "db/migration.py", "db/timestamps.py"], "db")
    node("db.maint", "Claims and maintenance", "Shared or exclusive claims; check, backup, restore.", ["db/claims.py", "db/maintenance.py", "db/connections.py", "db/contracts.py", "db/__init__.py"], "db", states=["dbcheck"])
    node("db.settings", "Semantic settings", f"settings.json v{v['settings']} under a named mutex.", ["db/settings.py"], "db")
    node("db.presets", "Presets store", "presets.json: up to 32 named setups, one .bak, cross-process mutex.", ["db/presets.py"], "db", "db/presets.py", states=["presetsstate"],
         desc="Saved Setup presets in their own versioned file beside settings.json (M2-B13a). Folders are stored by volume identity and relative path, never by drive letter. A damaged file refuses saves until it is set aside; a newer version is left untouched.")

    # ---- core
    node("core", "Core contracts", "Standard library only. Every layer above builds on these types.", area="core", col="cr", path="core",
         notes=["Exact shapes are source-owned here; documents only explain them."])
    for cid, nm, sh, fs, st in [
        ("session", "Session", "SessionState machine, records, results, RunContext.", ["session.py", "exception_graph.py"], ["session"]),
        ("events", "Events v5", "Envelope, bodies, delivery classes, history validator.", ["events.py", "event_v5.py"], ["delivery"]),
        ("models", "Scan models", "Records, capabilities, scopes, file identity.", ["models.py", "file_identity.py"], ["scope"]),
        ("planning", "Planning", "Plan, operations, options, fingerprints.", ["planning.py"], ["opkind"]),
        ("preflight", "Preflight types", "Observations, refusals, verdicts.", ["preflight.py"], ["refusal"]),
        ("execution", "Execution", "Commitment, commit tokens, ExecutionSet, recorder and copy protocols.", ["execution.py"], ["outcome"]),
        ("integrity", "Integrity", "Selections, outcomes, verifier and recorder protocols.", ["integrity.py"], ["integrity"]),
        ("evidence", "Evidence", "Outcome, RecordingStatus, content evidence, attestation.", ["evidence.py"], []),
        ("root", "Root authority", "Ephemeral root evidence and scoped holds.", ["root_authority.py"], []),
        ("paths", "Paths and scalars", "Path safety, place identity, NTFS path keys, canonical scalars, review admission.", ["pathing.py", "place_identity.py", "_ntfs_upcase.py", "scalars.py", "review.py"], []),
        ("rec", "Recording commands", "Ledger-bound host, volume, mapping, run, inventory commands.", ["recording.py"], []),
        ("recovery", "Recovery", "Saved task records, the store protocol, refused and uncertain saves.", ["recovery.py"], ["savedtask"]),
        ("platform", "Disk, formats, clock", "Disk topology, persisted format versions, injected UTC clock, database work phases.", ["disk_topology.py", "formats.py", "clock.py", "database_work.py", "__init__.py"], []),
    ]:
        node("core." + cid, nm, sh, ["core/" + f for f in fs], "core", states=st)

    # ---- outside
    node("ext", "Outside the process", "What NamiSync reads and writes, and the runtime it borrows.", area="ext", col="ex", ext=True)
    node("ext.fs", "Source and target roots", "NTFS or ReFS folders; changed only by the executor.", parent="ext")
    node("ext.ledger", "Main ledger", "SQLite, WAL: inventory, mappings, runs, integrity evidence.", parent="ext")
    node("ext.history", "History database", "SQLite, WAL: runs, events, phases; no foreign key to the ledger.", parent="ext")
    node("ext.recovery", "Recovery database", "SQLite, rollback journal: the desktop's saved tasks and unfinished runs.", parent="ext")
    node("ext.settings", "settings.json", f"Semantic defaults, schema v{v['settings']}.", parent="ext")
    node("ext.ui", "ui-state.json", "Cosmetic state, schema v1, 1 MiB cap.", parent="ext")
    node("ext.presets", "presets.json", f"Named sync and inventory setups, schema v{v['presets']}.", parent="ext")
    node("ext.webview", "WebView2 runtime", "Edge Chromium through pywebview and pythonnet.", parent="ext")

    # ---------------- edges
    E = []
    def edge(id, a, b, kind, label, c=(), desc=""):
        E.append(dict(id=id, **{"from": a, "to": b}, kind=kind, label=label, c=list(c), desc=desc))
    edge("cmd", "page.bridge", "host.bridge", "call", "command envelope v1", ["bridgeenv"], "Every page action is one allowlisted JSON command through the pywebview API, from the exact trusted origin.")
    edge("spec", "host.bridge", "host.commands", "call", "CommandSpec", ["cmdspec"], "Validated payload goes to the command's handler once readiness admits the command's phase.")
    edge("task", "host.commands", "host.drain", "call", "TaskAuthority", ["snapshot"], "Task, review-window and drain commands land on the TaskRegistry.")
    edge("cos", "host.commands", "app.ui", "call", "cosmetic sections", ["uistate"], "read_cosmetic_section and replace_cosmetic_section, guarded by revision.")
    edge("port", "host.drain", "app.service", "call", "TaskLifecyclePort", ["taskport"], "The registry uses the service for task starts, replacement, control, projections, reads and close.")
    edge("drainout", "host.drain", "page.rail", "event", "snapshot v8", ["snapshot"], "The page reads current state and acknowledges the terminal revision after presentation.")
    edge("win", "host.review", "page.plan", "call", "256-row windows", ["visible"], "Plan and Inventory windows are server-derived slices of the visible sequence, with expected revisions.")
    edge("chan", "host.channel", "page.look", "event", "readiness · appearance", ["docchan"], "Host-to-page posts: the readiness challenge (v1) and OS appearance (v3).")
    edge("readyadm", "host.ready", "host.bridge", "call", "admit(command)", [], "Commands open only after native load, shell ack, a readable surface and the echoed challenge.")
    edge("cli", "cli.cli", "app.service", "call", "service facade", ["service"], "The CLI calls only NamiSyncService; Ctrl+C maps to cancel.")
    edge("gui", "cli.launcher", "host.host", "call", "run_desktop", [], "namisync-gui builds app paths and starts the host.")
    edge("hostweb", "host.host", "ext.webview", "persist", "WebView2 window", [], "Hardened pywebview settings, navigation guard, packaged local assets.")
    edge("life", "app.service", "app.lifecycle", "call", "receipts · settlement", ["taskport"], "Admission, association, settlement and retirement claims; the aggregate holds no streams or callbacks.")
    edge("submit", "app.service", "disp.dispatcher", "call", "submit · control · close", ["registration", "control"], "submit(kind, request), pause, resume, cancel, pause_all, resume_all, cancel_all, close, shutdown.")
    edge("stream", "disp.bus", "app.observer", "event", "EventStream v5", ["envelope"], "Gap-free per-session sequence; slow readers are ejected with a visible Gap.")
    edge("sink", "app.observer", "host.drain", "event", "SessionEventView", ["envelope", "views"], "Observer threads hand views to the task sink, which feeds the snapshot reducer.")
    edge("runsync", "disp.dispatcher", "wf.sync", "call", "run(RunContext)", ["registration", "runctx", "opresult"], "Registered prepare/open build the invocation; run returns an OperationResult, and the runner alone emits Terminal.")
    edge("runinv", "disp.dispatcher", "wf.inventory", "call", "run(RunContext)", ["registration", "runctx", "opresult"], "Inventory, baseline, verify and rebaseline sessions.")
    edge("emit", "wf.sync", "disp.bus", "event", "RunContext.emit", ["envelope"], "Workflows and modules emit facts; they never wait on a consumer.")
    edge("audit", "disp.bus", "db.history", "event", "AuditObserver", ["auditobs"], "Reliable envelopes, bounded and timeout-guarded; a failure degrades the audit axis only.")
    edge("proj", "app.service", "wf.proj", "call", "projections · views", ["views"], "Plan and inventory projections, sorting and selection; views are UI-safe DTOs.")
    edge("rt", "app.service", "wf.runtime", "call", "LocalWorkflowRuntime", [], "The service composes the workflow runtime, which wires modules and databases.")
    edge("revst", "host.drain", "host.review", "call", "PlanReviewState", ["visible"], "The registry builds each review state from the projection it fetched through the port, then owns it per task.")
    edge("dbadm", "app.service", "wf.dbpair", "call", "validate · upgrade contracts", [], "A startup worker asks the service to validate the database pair, then initialize or migrate it, while the window shows a notice; anything but ready closes the window with the reason.")
    edge("uiread", "host.host", "app.ui", "call", "initial appearance", ["uistate"], "The host reads the saved theme before the window exists, so its first paint uses the right background.")
    edge("pair", "wf.dbpair", "db.schema", "call", "classify · create · migrate", ["claim"], "Pair admission at startup and maintenance under an exclusive claim.")
    edge("scan", "wf.sync", "mods.scanner", "call", "scan → ScanResult", ["scanresult"], "Source, then target, each with a scope and population admission.")
    edge("plan", "wf.sync", "mods.planner", "call", "plan → Plan", ["plan"], "Two scans, prior correspondence and options in; fingerprinted plan out.")
    edge("pf", "wf.sync", "mods.preflight", "call", "observe · preflight → Verdict", ["review", "verdict"], "At review it judges from scan evidence; at execution start, queue wakeup and resume it re-checks every selected item.")
    edge("exec", "wf.sync", "mods.executor", "call", "execute(ExecutionSet)", ["execset", "commitment", "opresult"], "Only a commitment-bound selection reaches the executor.")
    edge("vpost", "wf.sync", "mods.verifier", "call", "verify_post_copy", ["integrity"], "The workflow turns executor publication evidence into verifier candidates.")
    edge("iscan", "wf.inventory", "mods.scanner", "call", "scan (inventory)", ["scanresult"], "Inventory scans with a trusted anchor.")
    edge("iver", "wf.inventory", "mods.verifier", "call", "baseline · verify · rebaseline", ["integrity"], "IntegritySelection in, one IntegrityOutcome per settled item.")
    edge("iemit", "wf.inventory", "disp.bus", "event", "RunContext.emit", ["envelope"], "Phase, item outcomes and integrity outcomes.")
    edge("saved", "app.service", "app.recovery", "call", "admit · replace · retire", ["recovery"], "Every desktop start, replacement and Close is saved before it takes effect.")
    edge("savepause", "disp.dispatcher", "app.recovery", "call", "queue change · save pause", ["recovery", "queueinput"], "Callbacks bound at startup, so the dispatcher keeps importing core only. It withdraws a saved start before running it, and saves a pause before showing it.")
    edge("rstore", "app.recovery", "db.recovery", "call", "RecoveryStore", ["recovery"], "Each save names the saved tasks it expects to find and the ones to leave. If the answer is lost, the store is read back before anyone acts on it.")
    edge("wrec", "db.recovery", "ext.recovery", "persist", "one transaction", ["recovery", "queueinput"], "")
    edge("qinput", "wf.runtime", "wf.queued", "call", "encode · decode input", ["queueinput"], "The full plan or selection is written once when work is admitted, and read back only when that run is opened.")
    edge("runbrowse", "disp.dispatcher", "wf.browse", "call", "run(RunContext)", ["registration", "runctx", "opresult"], "Comparison and Storage sessions. They can be canceled but not paused.")
    edge("bscan", "wf.browse", "mods.scanner", "call", "scan · walk_storage", ["scanresult"], "A full scan of each compared folder, or one disk usage walk.")
    edge("bequal", "wf.browse", "mods.planner", "call", "metadata_equal", [], "Browse calls two files the same exactly when a Sync plan would.")
    edge("bemit", "wf.browse", "disp.bus", "event", "RunContext.emit", ["envelope"], "Phase, progress and the terminal result.")
    edge("brec", "wf.browse", "db.recorder", "persist", "record_inventory (by choice)", ["recorder"], "Only with Record in Inventory on: each side commits on its own before the next is scanned.")
    edge("brev", "host.drain", "host.browse", "call", "comparison · storage view", ["browseres"], "The registry builds one view per task from the finished snapshot.")
    edge("bwin", "host.browse", "page.browse", "call", "windows · folder chart", ["browseres", "visible"], "Windowed rows of the merged tree or the open folder, and the blocks of the icicle chart.")
    edge("drives", "host.browse", "wf.browse", "call", "read_volume", [], "Label, file system, type, connection and space of one drive letter. No scan and no database.")
    edge("feedback", "host.drain", "host.feedback", "call", "progress · finished run", ["views"], "The registry offers live progress, and hands over a run's first live result once its start is committed. A repair read, a reopened review or a saved pause announces nothing.")
    edge("shell", "host.commands", "host.shell", "call", "shell_action", [], "Copy, Explorer or Properties for one row the page points at.")
    edge("adopt", "wf.runtime", "db.adoption", "call", "commit_adoption", ["adoption"], "Consumes the review's one-use token, then writes under the ledger's shared claim.")
    edge("wadopt", "db.adoption", "ext.ledger", "persist", "one update transaction", ["adoption", "claim"], "")
    edge("rec", "mods.executor", "db.recorder", "persist", "record after success", ["recorder"], "SyncRunRecorder records each copy only after its filesystem publication succeeds.")
    edge("irec", "mods.verifier", "db.recorder", "persist", "IntegrityRecorder", ["intrec"], "Conditional evidence: a row and its observed state, so stale observations cannot become claims.")
    edge("invrec", "wf.inventory", "db.recorder", "persist", "record_inventory", ["recorder"], "Inventory reconcile and visibility changes.")
    edge("read", "wf.review", "db.repo", "call", "ledger snapshots", ["snapshots"], "Execution evidence, inventory and mapping reads.")
    edge("presets", "host.commands", "app.service", "call", "CommandService", ["service", "presetsfile"], "Setup defaults, folder choices, Presets, History, settings and Data commands use the same service as the task registry. Presets are desktop only.")
    edge("wfpre", "app.service", "wf.presets", "call", "preset views · apply", ["presetsfile"], "The runtime owns admission and the store; applying a preset finds and admits its folders as the folder picker does.")
    edge("prestore", "wf.presets", "db.presets", "call", "PresetStore", ["presetsfile"], "Atomic reads and serialized changes.")
    edge("wp", "db.presets", "ext.presets", "persist", "atomic write · .bak", ["presetsfile"], "Every save keeps one .bak generation and a copy of any older version it rewrites.")
    edge("histread", "wf.runtime", "db.history", "call", "paged run and item reads", [], "The History page and namisync history read runs newest first by cursor, then one run's summary and items.")
    edge("locmaint", "wf.runtime", "db.locmaint", "call", "review · commit(token)", ["loctoken"], "The runtime takes the ledger's exclusive claim without waiting, refuses while a task is bound to the location, and records the run in History as advice only.")
    edge("wloc", "db.locmaint", "ext.ledger", "persist", "one delete transaction", ["loctoken", "claim"], "Recomputes the digest inside the transaction; a mismatch deletes nothing.")
    edge("sett", "wf.runtime", "db.settings", "call", "SemanticSettings", [], "Semantic defaults; cosmetic state never enters here.")
    edge("wl", "db.recorder", "ext.ledger", "persist", "serialized writer", ["claim"], "One serialized writer under a shared claim.")
    edge("wh", "db.history", "ext.history", "persist", "windowed commits", [], "Atomic windows, hash-chained receipts, tied to the ledger instance.")
    edge("ws", "db.settings", "ext.settings", "persist", "atomic write", [], "")
    edge("wu", "app.ui", "ext.ui", "persist", "atomic write", ["uistate"], "")
    edge("fsr", "mods.scanner", "ext.fs", "persist", "read-only walk", [], "")
    edge("fso", "mods.preflight", "ext.fs", "persist", "fresh observation", ["verdict"], "")
    edge("fsw", "mods.executor", "ext.fs", "persist", "atomic publish", ["rootauth"], "Same-volume temporary file, then atomic publish, guarded by root admission or a held root.")
    edge("fsv", "mods.verifier", "ext.fs", "persist", "unbuffered reads", ["rootauth"], "")

    # ---------------- contracts
    C = []
    def con(id, group, name, owner, users, file, desc, fields=(), states=()):
        C.append(dict(id=id, group=group, name=name, owner=owner, users=list(users), file=file, desc=desc, fields=list(fields), states=list(states)))
    G1, G2, G3, G4, G5 = "Desktop wire", "Application", "Sessions and events", "Domain pipeline", "Persistence"
    con("bridgeenv", G1, "Bridge envelope v1", "host.bridge", ["page.bridge"], "interfaces/web/bridge.py", "One JSON request per command from the exact trusted origin; the complete request is bounded before any presentation value is built.",
        ["request ≤ 64 KiB UTF-8", "command: snake_case ≤ 64 chars, allowlisted", "response {schema_version: 1, request_id, ok, result}", "response ≤ 8 MiB canonical JSON"])
    con("cmdspec", G1, "CommandSpec", "host.commands", ["host.bridge"], "interfaces/web/commands.py", "An immutable row selects how the bridge admits, validates and dispatches each command.",
        ["validate_payload, handler", "phase: bootstrap | open", "work: direct | async-small", "response_policy: CommandResponsePolicy"])
    con("snapshot", G1, "Task snapshot v8", "host.snapshot", ["page.bridge", "page.rail"], "interfaces/web/task_snapshot.py", "The host reduces ordered events continuously. Repeated reads consume nothing.",
        ["task_id, session_id, revision", "session_state, lifecycle_state, phase", "presentation, active_item, verify_entered", "gap_first_missed_seq, loss_count, lifecycle_changes", "terminal_result, can_pause, can_resume, can_stop"], ["session"])
    con("visible", G1, "Visible sequence and windows", "host.review", ["page.plan", "page.inv"], "interfaces/web/visible_sequence.py", "Compact visibility indexes over a projection; collapse and search never reinterpret membership or selection.",
        ["collapsed_node_ids, search_query ≤ 64 KiB", "VisibleWindow ≤ 256 rows", "expected_revision → current | conflict"])
    con("docchan", G1, "Document channel posts", "host.channel", ["page.look"], "interfaces/web/document_channel.py", "The only host-to-page sink; it rechecks document currency in its UI callback.",
        ["post ≤ 64 KiB, ≤ 64 queued commands", "kinds: required | replaceable | command", "namisync.readiness.v1 {challenge: 32 hex}", "namisync.appearance.v5"])
    con("taskport", G2, "TaskLifecyclePort", "app.port", ["host.drain", "app.service"], "interfaces/task_port.py", "The narrow protocol the desktop adapter may call. It exposes no raw unsubscribe, dispatcher close, plan drop or rollback.",
        ["create_task_shell, close_task", "start_task_setup_plan | _setup_inventory | _comparison | _storage | _execution | _replacement …", "pause / resume / cancel_task_session, pause_all, resume_all, cancel_all", "get_plan_projection, read_task_execution_items …", "release_task_session"], ["tasklife"])
    con("service", G2, "NamiSyncService", "app.service", ["cli.cli", "host.drain", "host.commands"], "interfaces/service.py", "The facade both adapters share, in primitive typed views.",
        ["start_plan, start_execution, start_inventory, start_verify …", "observe, wait, cancel, pause, resume, close_session", "list_history_page, get_history_items", "list_locations; review_ and commit_ for purge, forget, prune", "check_databases, backup_databases, restore_database", "close(timeout) → ShutdownView"])
    con("uistate", G2, "ui-state.json sections", "app.ui", ["host.commands"], "interfaces/ui_state.py", "Versioned full-section reads and guarded replacements for cosmetic state only.",
        ["schema 1, appearance value 1", "revision (process-local)", "disposition: applied | noop | conflict", "≤ 1 MiB, atomic write"], ["theme"])
    con("views", G2, "Workflow views", "wf.proj", ["app.service", "app.observer", "host.drain"], "workflows/views.py", "UI-safe projections of records, events and rows.",
        ["SessionRecordView, SessionEventView", "OperationResultView (ResultCategory)", "InventoryRowView, SetupOptionsView"], ["resultcat"])
    con("registration", G3, "WorkflowRegistration", "disp.contracts", ["app.service", "disp.dispatcher", "wf.sync", "wf.inventory"], "dispatcher/contracts.py", "Registry data that lets the domain-blind dispatcher run a kind without reading its checkpoint.",
        ["prepare(request) → PreparedSession{checkpoint, resources}", "open(checkpoint) → WorkflowInvocation", "supports_pause", "settle_canceled, settle_failed", "read_scheduling_keys or open_scheduling_reader"])
    con("control", G3, "Control decision", "disp.contracts", ["app.service"], "dispatcher/contracts.py", "A pure matrix over action, state and pause support.",
        ["ControlAction: pause | resume | cancel", "ControlCode: accepted | not-found | illegal-state | unsupported", "ControlResult{code, before, after}", "BulkControlResult{paused, held, already_pausing, still_running, resumed, canceling}"], ["control"])
    con("runctx", G3, "RunContext", "core.session", ["wf.sync", "wf.inventory", "mods.scanner", "mods.executor", "mods.verifier"], "core/session.py", "The one non-blocking checkpoint and event sink every cancellable loop receives.",
        ["emit(body)", "checkpoint() → continue, or raise pause/cancel"])
    con("envelope", G3, "Event envelope v5", "core.events", ["disp.bus", "app.observer", "db.history"], "core/events.py", "Versioned envelope with gap-free per-session sequence and injected UTC time.",
        ["session_id, seq, at, schema_version 5", "bodies: StateChanged, PhaseChanged, Progress, ItemOutcome, IntegrityOutcome, Gap, Terminal", "reliable ≤ 1,048,576 canonical bytes", "Progress is lossy and coalescible"], ["delivery"])
    con("opresult", G3, "OperationResult", "core.session", ["disp.dispatcher", "wf.proj"], "core/session.py", "Terminal truth on independent axes: filesystem, integrity, recording and audit never rewrite each other.",
        ["status (terminal SessionState)", "recording, audit: ok | degraded", "disposition: ran | unrun", "items, phases (PhaseResult)", "bytes_done, bytes_total, error, recording_issues"], ["session", "outcome"])
    con("auditobs", G3, "AuditObserver", "disp.contracts", ["db.history", "disp.bus"], "dispatcher/contracts.py", "The only seam between dispatcher and db; HistoryObserver implements it structurally.",
        ["on_event(Envelope) → RecordingStatus", "flush()", "finalize(OperationResult) → RecordingStatus", "close()"], ["histdisp"])
    con("scanresult", G4, "ScanResult", "core.models", ["mods.scanner", "mods.planner", "wf.sync", "wf.inventory"], "core/models.py", "Immutable scoped snapshot. Completeness is a property of the scope; an incomplete scan cannot authorize absence.",
        ["root, volume_id, profile (CapabilityProfile)", "files, directories, unsupported, warnings", "scope: full | paths | subtrees", "complete"], ["scope"])
    con("plan", G4, "Plan", "core.planning", ["mods.planner", "mods.preflight", "mods.executor", "wf.proj"], "core/planning.py", "Deterministic immutable intent with dependencies, capacity need and a SHA-256 fingerprint. Free space is observed, never stored.",
        ["operations: op_id, kind, source/target paths, expected, dependencies, reason, blocked_reason", "assignment, deletion_policy", "required_volumes, required_bytes", "fingerprint"], ["opkind"])
    con("commitment", G4, "Commitment", "core.execution", ["wf.sync", "mods.executor"], "core/execution.py", "Binds human approval to the exact plan and selection, and to the ledger instance it was planned against.",
        ["plan_fingerprint", "selection_digest", "committed_at", "ledger_instance_id"])
    con("execset", G4, "ExecutionSet", "core.execution", ["wf.sync", "mods.executor"], "core/execution.py", "The committed selection plus mutable continuation; validated once at construction, then reopened from a checkpoint.",
        ["plan, selection, user_deselected", "commitment, run_id", "status: op → Outcome", "published_evidence, recording_reasons, recording_issues"], ["outcome"])
    con("review", G4, "ExecutionReview and ObservedWorld", "core.preflight", ["mods.preflight", "wf.sync"], "core/preflight.py", "A frozen review and a deeply read-only observation shared across observe and preflight in each cycle.",
        ["ExecutionReview{plan, selection, run_id, status}", "ObservedWorld: stat, root and trash observations"])
    con("verdict", G4, "Verdict", "core.preflight", ["mods.preflight", "wf.sync"], "core/preflight.py", "Typed per-operation refusals plus the observation judged.",
        ["ok", "refusals: code, op_id, subject, detail", "observed"], ["refusal"])
    con("integrity", G4, "Integrity selection and result", "core.integrity", ["mods.verifier", "wf.inventory", "wf.sync"], "core/integrity.py", "What the verifier is asked to read, and what each item turned out to be.",
        ["IntegritySelection / PostCopySelection", "IntegrityOutcome: result, reason, read_strategy, recording, record_disposition", "content evidence: xxh3_128, digest, bytes, provenance"], ["integrity", "invverify"])
    con("browseres", G4, "Browse results", "wf.browse", ["host.browse", "page.browse"], "workflows/comparison.py", "Finished snapshots that belong to one task. Nothing about them is saved.",
        ["ComparisonSnapshot: merged tree, one row per path, ≤ 150,000 rows", "row: both sides, status, differing descendants, checksum verdict when recorded", "StorageSnapshot: folder tree with allocated and logical bytes; a drive also shows used space the scan could not account for", "StorageListing: the open folder read again; all files up to 32,768 entries, then the largest 4,096"], ["comparestatus", "storagelisting"])
    con("rootauth", G4, "RootAuthority and RootHold", "core.root", ["mods.executor", "mods.verifier", "mods.scanner"], "core/root_authority.py", "Ephemeral evidence, never lasting permission. Each consumer admits under its own policy; a hold must be confirmed and its directory re-checked before each access.",
        ["logical_root, reviewed_anchor, expected_volume_id", "hold_root() → RootHold.confirm(), require_ordinary()"], ["rootissue"])
    con("recorder", G5, "Recorder (SyncRunRecorder)", "core.execution", ["mods.executor", "db.recorder", "wf.inventory"], "core/execution.py", "The core ledger-mutation protocol the db implements; writes only after the filesystem operation succeeds.",
        ["begin_sync_run(SyncRunCommand)", "record_copied(...)", "finish(FinishRunCommand), flush"], ["recdisp"])
    con("intrec", G5, "IntegrityRecorder", "core.integrity", ["mods.verifier", "db.recorder"], "core/integrity.py", "Conditional evidence writes bound to a row and its observed state.",
        ["IntegrityRecordCommand", "VerificationInvalidationCommand", "→ RecordDisposition: applied | noop | stale"], ["recdisp"])
    con("snapshots", G5, "Ledger snapshots", "db.repo", ["wf.review", "wf.proj", "wf.inventory"], "db/repositories.py", "Read-only views of the ledger; history never has a foreign key into it.",
        ["InventorySnapshot (presence: present | missing | unsupported)", "ExecutionEvidenceSnapshot", "MappingLookup, LocationSnapshot", "LedgerLineage, ledger_instance_id"])
    con("presetsfile", G5, "presets.json v1", "db.presets", ["wf.presets", "app.service", "page.setup"], "db/presets.py", "Up to 32 named Setup presets beside settings.json, located by volume identity so a drive letter change does not break them.",
        ["schema_version 1, at most 32 presets", "sync: source, target and every option; inventory: one root", "location: volume serial, file system, relative path", "one .bak generation; damaged or newer refuses saves"], ["presetsstate"])
    con("cliresult", G2, "CLI result v1 (--json)", "cli.cli", ["cli.launcher"], "interfaces/cli.py", "Every command's machine output: one versioned object on standard output, events as JSON lines on standard error, both ASCII-escaped.",
        ["namisync.result, schema_version 1", "exit_code equals the process's, with reason", "typed result axes, data and messages", "typed errors end through one table (cli_errors.py)"])
    con("committoken", G4, "Commit token", "core.execution", ["wf.sync", "cli.cli"], "core/execution.py", "sync --plan-only prints one; sync --commit TOKEN plans again and runs only when everything it binds still matches.",
        ["ledger instance id", "plan fingerprint", "selection digest", "mismatch exits 3 naming the difference, nothing written"])
    con("loctoken", G5, "Purge and forget token", "db.locmaint", ["wf.runtime", "app.service", "cli.cli", "page.data"], "db/forget.py", "A digest of exactly what the user reviewed. The commit recomputes it inside the delete transaction, so anything that changed since refuses.",
        ["32 lowercase hex digits", "binds the ledger instance, the location and every row to be deleted", "refusals: ledger in use, tasks bound, changed, unknown location", "files on disk are never touched"])
    con("recovery", G5, "Saved tasks (RecoveryStore)", "core.recovery", ["app.recovery", "app.service", "db.recovery"], "core/recovery.py", "What the desktop keeps so that a tab, a queued run or a paused run survives a restart. A saved record is never permission to run.",
        ["≤ 128 tasks, ≤ 1 MiB each", "folders by volume identity and relative path; the latest attempt's ids", "execution: reviewed revision, commitment, verify choice", "queue: held, opening, started_at, resuming", "commit(expected, desired, body)", "RecoveryRefused: nothing changed; RecoveryUncertain: no protected action may follow"], ["savedtask"])
    con("queueinput", G5, "Saved run input", "wf.queued", ["wf.runtime", "db.recovery"], "workflows/queued.py", "The exact input of a queued or paused run, kept apart from the light task record and read only when that run is opened.",
        ["NamiSync/queue/1: an integrity check, with its results once paused", "NamiSync/queue/2: a Sync that never started", "NamiSync/queue/3: a paused Sync with its progress", "frames ≤ 1 MiB; checksum bound to the store and the admission", "the opening mark is saved first: a load that dies waits for Open anyway"])
    con("adoption", G5, "Checksum adoption", "db.adoption", ["wf.browse", "wf.runtime", "page.browse"], "db/adoption.py", "A counted review of a recorded comparison, then one transaction. Changed pairs are skipped, never overwritten.",
        ["review: eligible files in each direction, disagreements, one-use token", "same rows, paths, scan tokens and observed stat as reviewed", "only fills a missing checksum; provenance: adopted, until verified", "no file is opened or hashed"])
    con("claim", G5, "Database claims", "db.maint", ["db.recorder", "db.history", "db.locmaint", "wf.dbpair"], "db/claims.py", "A LockFileEx sidecar per database: shared while in use, exclusive for migration, restore, reset, purge, forget or pruning.",
        ["acquire_database_claim(main, exclusive)", "refusals: DatabaseInUse, DatabaseMaintenanceActive", f"schema: {schemas}"], ["dbcheck"])

    # ---------------- states
    S = []
    def st(id, name, owner, file, desc, values=(), pos=None, tr=(), terminal=(), reserved=(), groups=None, note=""):
        d = dict(id=id, name=name, owner=owner, file=file, desc=desc)
        if values: d["values"] = list(values)
        if pos: d["pos"] = pos; d["tr"] = [list(t) for t in tr]
        if terminal: d["terminal"] = list(terminal)
        if reserved: d["reserved"] = list(reserved)
        if groups: d["groups"] = groups
        if note: d["note"] = note
        S.append(d)
    st("session", "Session state", "disp.dispatcher", "core/session.py", "Every long-running operation moves through this one machine. The dispatcher enforces LEGAL_TRANSITIONS; there is no waiting-for-input state, because review happens between sessions.",
       pos={"pending": [0, 1], "running": [1, 1], "paused": [1, 0], "pausing": [2, 0], "canceling": [2, 2], "interrupted": [1, 2], "terminal ×4": [3, 1]},
       tr=[("pending", "running", ""), ("pending", "paused", ""), ("paused", "pending", "resume"), ("pending", "canceling", ""), ("pending", "terminal ×4", "failed", 76),
           ("running", "pausing", "pause"), ("running", "canceling", "cancel"), ("running", "terminal ×4", "any"),
           ("pausing", "paused", ""), ("pausing", "canceling", ""), ("pausing", "terminal ×4", "any"),
           ("paused", "canceling", ""), ("canceling", "terminal ×4", "any"),
           ("interrupted", "pending", "resume"), ("interrupted", "canceling", "")],
       terminal=["terminal ×4", "completed", "failed", "canceled", "refused"], reserved=["interrupted"],
       groups=[["Live", ["pending", "running", "pausing", "paused", "canceling"]], ["Terminal", ["completed", "failed", "canceled", "refused"]], ["Defined, but never entered", ["interrupted"]]],
       note="The four terminal states share one node here: completed, failed, canceled and refused are each reachable wherever the arrow says any. No legal edge leads into interrupted, and nothing produces it: after a restart, a task whose run died comes back without a session (see What a saved task returns as). Pause unwinds so volume custody can be released, and resume always re-enters admission and fresh preflight. Execution and integrity sessions support pause; plan, inventory, comparison and storage sessions do not. A queued run restored after a restart enters as paused.")
    st("control", "Control decision", "disp.contracts", "dispatcher/contracts.py", "The dispatcher's pure answer to pause, resume and cancel.",
       groups=[["Accepted when", ["pause: running and kind supports pause", "resume: paused or interrupted", "cancel: not terminal and not canceling"]], ["Codes", ["accepted", "not-found", "illegal-state", "unsupported"]]])
    st("tasklife", "Task lifecycle claims", "app.lifecycle", "interfaces/task_lifecycle.py", "The application owner keeps receipts and single-flight claims, not a state enum. Teardown is ordered and each step is idempotent or monotone.",
       pos={"shell": [0, 0], "admission": [1, 0], "attached": [2, 0], "published": [3, 0], "observing": [3, 1], "settlement": [2, 1], "released": [1, 1], "closed": [0, 1]},
       tr=[("shell", "admission", "start"), ("admission", "attached", "session"), ("attached", "published", "publish"), ("published", "observing", ""), ("observing", "settlement", "terminal"),
           ("settlement", "released", "confirm"), ("released", "closed", "close task"), ("admission", "shell", "rollback")],
       terminal=["closed"],
       groups=[["Teardown order", ["delivery fact", "application settlement", "observer release", "dispatcher close", "runtime detail retirement", "plan or task retirement"]], ["Effect kinds", ["plan", "task-plan", "task-execution", "task-inventory", "task-integrity"]]],
       note="Drawn from the claim methods (begin_admission, attach_session, publish_start, begin/confirm/complete_settlement, release, close). Release unsubscribes but keeps the task; close retires it. Capacity is 128 task effects; since M2-A13a each task fact has one owner and one close frees its slot.")
    st("readiness", "Desktop readiness", "host.ready", "interfaces/web/readiness.py", "Normal commands open only after bilateral document liveness: native security and load, shell acknowledgement, a readable surface, then an echoed 32-hex challenge.",
       pos={"starting": [0, 0], "opening": [1, 0], "open": [2, 0], "closing": [3, 0], "refused": [1, 1], "canceled": [2, 1], "retired": [3, 1]},
       tr=[("starting", "opening", "load + shell ack"), ("opening", "open", "challenge echoed"), ("open", "closing", ""), ("starting", "refused", "5 s deadline"), ("opening", "refused", ""), ("closing", "retired", ""), ("opening", "canceled", "")],
       terminal=["refused", "canceled", "retired"],
       groups=[["Command phase", ["bootstrap (while starting)", "open (once open)"]]],
       note="Values are from _ReadinessState; the arrows are the intended path read from its phase contexts, not a transition table in source.")
    st("closephase", "Window close phase", "host.host", "interfaces/web/host.py", "The desktop close controller's phases. Reviewing pauses resumable work first, then asks once if anything would be lost.", ["starting", "open", "reviewing", "closing", "retryable", "programmatic_close", "startup_refused"])
    st("tasksummary", "Task summary state", "app.port", "interfaces/task_port.py", "The coarse state the task rail lists before a drain gives full detail. A released session must be terminal.", ["none", "active", "completed", "failed", "canceled", "refused"])
    st("savedtask", "What a saved task returns as", "app.recovery", "interfaces/task_port.py", "After a restart every tab comes back in rail order and starts nothing. Its last attempt is first matched with History and, for a Sync, the ledger.",
       groups=[["No session", ["ready: start again from its Setup", "interrupted: outcome unknown, Retry starts fresh", "unknown: could not be checked, so starting is withheld", "close-only: replaced, still awaiting cleanup"]],
               ["Restored held, until Resume", ["queued: the same run, never started", "paused: the same run, settled work kept"]]],
       note="A run that was working when the process died is never resumed. Only a deliberate pause that was saved can continue.")
    st("phases", "Workflow phases", "wf.sync", "workflows/sync.py", "PhaseChanged names. Phase is explicit continuation state, never reconstructed from events.",
       groups=[["Planning session", ["scan-source", "scan-target", "plan", "review-preflight"]], ["Execution session", ["execution-preflight", "execute", "verify"]], ["Inventory sessions", ["inventory", "baseline", "verify", "rebaseline"]], ["Comparison", ["compare-a", "compare-b"]]])
    st("outcome", "Operation outcome", "mods.executor", "core/evidence.py", "Every reviewed operation settles to exactly one outcome. NOOP is an operation kind, not a skipped outcome.",
       ["succeeded", "skipped", "failed", "canceled", "deferred", "blocked"])
    st("opkind", "Operation kind", "mods.planner", "core/planning.py", "What the planner may ask for, under a deletion policy of trash, additive or mirror.",
       groups=[["Create and change", ["copy", "update", "mkdir"]], ["Correspondence", ["move", "move_update", "recase"]], ["Remove", ["trash", "delete"]], ["Check only", ["noop"]], ["Blocked reasons", ["unsupported", "case_mismatch", "case_collision", "type_collision", "destination_collision", "blocked_dependency"]]])
    st("exclusion", "Selection exclusions", "wf.sync", "workflows/selection.py", "Why an operation is outside the executable selection; exclusions stay explicit rather than erased.", ["blocked-correspondence", "blocked-dependency", "incomplete-scan", "user-deselected"])
    st("refusal", "Preflight refusals", "mods.preflight", "core/preflight.py", "Typed reasons preflight refuses an operation or the whole run.",
       groups=[["Scope and roots", ["incomplete_source_scan", "incomplete_target_scan", "root_unavailable", "root_changed", "roots_overlap", "volume_clone_ambiguous"]],
               ["Selection", ["selection_not_closed", "operation_blocked", "blocked_correspondence", "dependency_unavailable", "observation_unavailable"]],
               ["Drift", ["source_drift", "target_drift", "destination_appeared", "type_changed", "identity_changed", "size_changed", "mtime_changed", "metadata_changed"]],
               ["Space, trash and paths", ["insufficient_space", "trash_unavailable", "trash_escape", "trash_off_volume", "trash_not_writable", "trash_reparse", "path_escape", "path_unrepresentable"]]])
    st("execreason", "Execution reasons", "mods.executor", "core/execution.py", "Why an operation settled the way it did.",
       groups=[["Not run", ["noop", "blocked", "dependency-failed"]], ["Drift and collisions", ["source-drift", "target-drift", "destination-occupied", "wrong-type", "source-missing", "target-missing", "trash-collision", "unsafe-path"]],
               ["I/O", ["sharing-violation", "acl-copy-failed", "cleanup-failed", "published-size-mismatch", "disk-capacity", "io-error"]], ["Policy and cancel", ["policy-stop", "canceled", "canceled-after-publish", "canceled-after-mutation", "recorder-failed"]]])
    st("integrity", "Integrity result", "mods.verifier", "core/integrity.py", "Per-item verifier classification, in modes baseline, verify and rebaseline.",
       groups=[["Settled", ["verified", "baselined"]], ["Problems", ["mismatched", "modified", "missing", "unsupported", "error"]], ["Stopped", ["canceled"]]])
    st("invverify", "Inventory verification state", "mods.verifier", "core/integrity.py", "What the ledger currently believes about a row's content.", ["unverified", "verified", "modified", "mismatched"])
    st("evstate", "Execution evidence state", "wf.review", "workflows/models.py", "The five-state public result for a reviewed operation's evidence.", ["recorded-copy", "already-verified", "unrecorded", "superseded", "not-applicable"])
    st("resultcat", "Result category", "wf.proj", "workflows/views.py", "How a finished session is summarised to people.", ["success", "all-noop", "partial", "failed", "refused", "mismatch", "canceled", "verification-incomplete", "degraded"])
    st("locstate", "Location candidate", "wf.inventory", "workflows/inventory.py", "How a typed or remembered location resolves before inventory may scan it.",
       groups=[["Usable", ["resolved"]], ["Refused", ["invalid_path", "missing", "not_directory", "reparse", "placeholder", "remote", "unsupported_volume", "offline", "ambiguous", "unavailable", "changed"]]])
    st("dbpair", "Database pair", "wf.dbpair", "workflows/database_pair.py", "Startup admission of the ledger and history pair.", ["fresh", "ready", "migration-required", "incomplete", "refused"])
    st("dbcheck", "Database check", "db.maint", "db/maintenance.py", "What check reports for each database.", ["ok", "foreign-key-violations", "missing", "damaged", "older", "newer", "wrong-role", "unsupported", "is-backup", "unavailable"])
    st("recdisp", "Record disposition", "db.recorder", "core/integrity.py", "A conditional write either lands, is already true, or is refused as stale.", ["applied", "noop", "stale"])
    st("histdisp", "History event disposition", "db.history", "db/history.py", "Per-event admission into the history database.", ["recorded", "duplicate", "rejected"])
    st("hubclose", "Event hub close", "disp.bus", "dispatcher/event_bus.py", "How a session's event hub finished closing.", ["complete", "publication-timeout", "audit-cleanup-pending"])
    st("delivery", "Delivery class", "core.events", "core/events.py", "Progress may be replaced; everything else is reliable and gap-detected.", ["lossy", "reliable"])
    st("scope", "Scan scope", "core.models", "core/models.py", "What a scan observed; completeness belongs to the scope.", ["full", "paths", "subtrees"])
    st("rootissue", "Root authority issue", "core.root", "core/root_authority.py", "Why a root failed admission.", ["anchor_unavailable", "anchor_changed", "component_unavailable", "placeholder_component", "reparse_component", "non_directory_component", "volume_unavailable", "volume_changed"])
    st("planfilters", "Plan review facets", "host.review", "interfaces/web/plan_review.py", "Filter facets the Plan review counts and offers.", ["copy", "mkdir", "move", "rename", "update", "move_update", "trash", "delete", "noop", "blocked", "error", "unsupported", "notice", "recall"])
    st("invfilters", "Inventory review facets", "host.review", "interfaces/web/inventory_review.py", "Filter facets the Inventory review counts and offers.", ["present", "unverified", "verified", "modified", "reappeared", "unsupported", "missing", "mismatched", "acknowledged", "notice", "recall"])
    st("presetsstate", "Presets file state", "db.presets", "db/presets.py", "What presets.json holds now; presets are listed only when it is ready.", ["ready", "damaged", "newer-version"])
    st("theme", "Theme mode", "app.ui", "interfaces/ui_state.py", "Cosmetic only; never enters sync authority.", ["system", "light", "dark"])
    st("comparestatus", "Comparison row status", "wf.browse", "workflows/comparison.py", "How the two sides of one path compare. An unreadable folder never counts as proof that something is missing.",
       groups=[["Status", ["same", "differs", "case", "case-differs", "type", "only-a", "only-b", "unreadable"]], ["Recorded checksum, per side", ["missing", "stale", "current", "adopted"]]])
    st("storagelisting", "Storage listing failure", "host.browse", "workflows/storage.py", "Why the open folder could not be listed again. The scan's totals stay on screen.", ["unavailable", "unsupported-name", "incomplete", "timeout", "busy"])

    # ---------------- traces
    T = [
     dict(id="plan", short="Plan a sync", name="Plan a sync from the desktop", desc="A planning session scans, plans and preflights, then ends. No locks are held while the person reviews.",
          steps=[("cmd", "Setup sends start_plan from the page."), ("spec", "The bridge admits the request and hands it to its CommandSpec."), ("task", "The handler asks the task registry to start a task-bound plan."),
                 ("port", "The registry calls start_task_setup_plan through the lifecycle port."), ("life", "The lifecycle takes an admission claim and a start receipt."), ("submit", "The service submits a plan session; the dispatcher admits it and takes volume custody."),
                 ("runsync", "The dispatcher opens the registered invocation and runs it."), ("scan", "Scan the source, then the target."), ("plan", "The planner turns both scans into a fingerprinted Plan."),
                 ("pf", "Review preflight judges the plan from the scans it was built from, freshly checking only the roots, free space and trash (M2-A9e)."), ("emit", "Phases, progress and the terminal artifact go out as events."), ("stream", "The event hub streams them to the observer."),
                 ("sink", "The observer feeds the task sink."), ("drainout", "The page reads current status and opens Plan review.")]),
     dict(id="exec", short="Run the plan", name="Run the committed plan", desc="A separate execution session, admitted only with a commitment that binds the reviewed plan and selection.",
          steps=[("cmd", "The page sends start_execution with the reviewed selection."), ("port", "The registry calls start_task_execution."), ("saved", "The reviewed revision, its commitment and the run id are saved before anything is scheduled, so a restart can neither lose the run nor start it twice."),
                 ("submit", "The service submits an execution session with its Commitment."),
                 ("runsync", "The dispatcher runs the execution invocation."), ("pf", "Fresh observe and execution-preflight: no silent replanning after drift."), ("exec", "The executor runs the commitment-bound ExecutionSet."),
                 ("fsw", "Each copy goes to a temporary file, then publishes atomically."), ("rec", "Only after publication succeeds is the copy recorded."), ("wl", "The serialized writer commits to the ledger."),
                 ("vpost", "With verify-after-execute, publication evidence becomes verifier candidates."), ("fsv", "The verifier reads the published targets back."), ("emit", "Item outcomes and Terminal are emitted."),
                 ("audit", "The audit pump hands reliable events to the history observer."), ("wh", "History commits them in windows, separate from the ledger.")]),
     dict(id="pause", short="Pause", name="Pause a running execution", desc="Control flows down as a request; the pause is saved, and only then does the state change flow back up as an event.",
          steps=[("cmd", "The page sends control_execution: pause."), ("task", "The command reaches the task registry."), ("port", "The registry calls pause_task_session."),
                 ("submit", "The service asks the dispatcher to pause; the control matrix accepts it only for running, pausable sessions."),
                 ("runsync", "The workflow's next checkpoint raises pause; the in-flight item settles first, then custody is released."),
                 ("savepause", "The dispatcher hands the settled results and the continuation to the saved-task owner. If that save fails, the pause still holds, with a warning that it lasts only while the app is open."),
                 ("rstore", "The recovery store replaces the task's earlier input with this one."), ("wrec", "One transaction, so a restart finds either the old state or the whole pause."),
                 ("stream", "StateChanged to paused goes out, with no false Terminal."), ("sink", "The observer passes it on."), ("drainout", "The rail shows the task as paused.")]),
     dict(id="verify", short="Verify (CLI)", name="Verify an inventory from the command line", desc="The CLI is a sibling adapter: the same service, dispatcher and workflows, with no desktop in the path.",
          steps=[("cli", "namisync verify calls start_verify on the service."), ("submit", "The service submits a verify session."), ("runinv", "The dispatcher runs the inventory workflow."),
                 ("iver", "The workflow hands an IntegritySelection to the verifier."), ("fsv", "Unbuffered, handle-bound reads with XXH3-128."), ("irec", "Results are recorded conditionally against the observed row."),
                 ("wl", "The ledger accepts or reports stale."), ("iemit", "Integrity outcomes and Terminal are emitted."), ("audit", "History keeps the audit trail.")]),
     dict(id="launch", short="Launch", name="Launch the desktop app", desc="The window opens first and says what it is doing. Commands stay shut until the databases are ready and the page has proved it is alive.",
          steps=[("gui", "namisync-gui builds app paths and calls run_desktop; an elevated process or a second instance stops here."),
                 ("uiread", "The saved theme is read first, so the window paints the right background."), ("hostweb", "The hardened WebView2 window opens on the packaged page with a startup notice. The database work runs beside it on its own thread."),
                 ("rstore", "That worker first takes the recovery store's claim, which it keeps until shutdown, and reads the saved tasks."),
                 ("dbadm", "It then asks the service to validate the database pair."), ("pair", "A fresh pair is created; an older one is backed up and migrated step by step under an exclusive claim. Anything but ready closes the window with the reason."),
                 ("saved", "The saved tasks return to the rail. Nothing starts."),
                 ("chan", "Once the page has loaded and the shell acknowledges, the host posts a 32-hex readiness challenge."), ("cmd", "The page echoes the challenge back through the bridge."),
                 ("readyadm", "With the databases ready and the echo in, readiness opens and normal commands are admitted.")]),
     dict(id="restore", short="Resume after restart", name="Resume a paused Sync after a restart", desc="A saved run comes back held. Only an explicit Resume continues it, and only after every check it would have passed the first time.",
          steps=[("rstore", "At launch the desktop reads its saved tasks from the recovery store."), ("histread", "Each unfinished attempt is matched with its run in History, and a Sync with the ledger too. A run that ended, or was still working when the process died, cannot resume."),
                 ("saved", "The service rebuilds the rail in its old order: Setup alone, interrupted, or held."), ("submit", "The paused run goes back to the dispatcher as a held session, under its original run id. Nothing is scheduled."),
                 ("cmd", "The person selects Resume on the task, or Resume all."), ("qinput", "Only now is the saved input read. Its checksum, plan fingerprint and committed selection are verified, and the checkpoint is rebuilt."),
                 ("savepause", "The dispatcher marks the run as resuming before any work, so a crash from here on cannot replay it."), ("runsync", "It takes both volumes again and opens the execution. An unavailable drive leaves the run paused."),
                 ("pf", "Fresh observation and preflight cover every remaining item."), ("exec", "The executor goes on with the same run and keeps what had already settled."),
                 ("rec", "New copies are recorded after they publish, in the same ledger run.")]),
     dict(id="compare", short="Compare folders", name="Compare two folders in Browse", desc="A look before syncing. It changes no file, and it touches the ledger only if asked to.",
          steps=[("cmd", "Browse sends start_comparison with two typed folders and the recording choice, which is off by default."), ("task", "The command lands on the task registry."), ("port", "The registry calls start_task_comparison."),
                 ("saved", "The two paths and the choice are saved, so the tab can reopen after a restart. Its results are not."), ("submit", "The service submits a comparison session, and the dispatcher takes both volumes."),
                 ("runbrowse", "The dispatcher runs the comparison workflow."), ("bscan", "Each folder is scanned in full, with its volume checked again first."),
                 ("brec", "With Record in Inventory on, each side's scan is written to the ledger before the next one starts. Otherwise this step does not happen."),
                 ("bequal", "The two scans merge by path. Files count as the same exactly when a Sync plan would leave them alone."), ("bemit", "Phases, progress and the end of the session go out as events."), ("stream", "The hub streams them."), ("sink", "The observer feeds the task sink."),
                 ("brev", "The registry builds a view over the finished snapshot."), ("bwin", "The page shows windows of one merged tree and can filter to what differs."),
                 ("adopt", "After a recorded comparison, a counted review can fill missing checksums from the other side's record, in one transaction and without opening a file.")]),
     dict(id="inv", short="Take inventory", name="Take an inventory from the desktop", desc="Inventory records what is on a disk without changing it; the scan is read-only and only the ledger is written.",
          steps=[("cmd", "Setup sends start_inventory for one location."), ("spec", "The bridge admits it and hands it to its CommandSpec."), ("task", "The handler asks the task registry for a task-bound inventory."),
                 ("port", "The registry calls start_task_setup_inventory through the port."), ("submit", "The service submits an inventory session; the dispatcher takes custody of the volume."),
                 ("runinv", "The dispatcher runs the inventory workflow, which first resolves the location and binds its volume."), ("iscan", "The scanner walks the location with a trusted anchor."),
                 ("fsr", "A read-only walk: nothing on the disk is touched."), ("invrec", "The workflow reconciles the scan into inventory rows."), ("wl", "The serialized writer commits them."),
                 ("iemit", "Phase, progress and item outcomes are emitted."), ("stream", "The hub streams them to the observer."), ("sink", "The observer feeds the task sink."),
                 ("drainout", "The page reads current status and opens Inventory review.")]),
     dict(id="browse", short="Read a review", name="Open and scroll a plan review", desc="Review never re-plans: the host keeps one review state per task and serves the page slices of it.",
          steps=[("cmd", "The page asks for get_plan_window once the plan session has finished."), ("spec", "The bridge admits the read-only command."), ("task", "It lands on the task registry."),
                 ("port", "The first time, the registry asks the port for the plan projection and selection."), ("proj", "Workflows project the retained plan into a node tree with UI-safe rows."),
                 ("revst", "The registry builds a PlanReviewState and keeps it for this task; collapsing, searching and selecting change only this state."),
                 ("win", "The page gets a window of at most 256 visible rows with the current revision; a stale revision gets a conflict, not a wrong slice.")]),
     dict(id="refuse", short="Drift refusal", name="Refuse a run after the disk changed", desc="If either side changed since review, execution preflight refuses instead of quietly re-planning. Nothing is written to the roots.",
          steps=[("cmd", "The page sends start_execution with the reviewed selection."), ("port", "The registry calls start_task_execution."), ("submit", "The service submits the execution session with its Commitment."),
                 ("runsync", "The dispatcher runs the execution invocation."), ("pf", "Fresh observe and execution preflight compare the live disks with the reviewed plan."),
                 ("fso", "The fresh observation finds drift, for example source_drift or destination_appeared."),
                 ("emit", "Refused items are published as exclusions and the session ends refused, unrun; the executor is never called."),
                 ("audit", "History still records the refused run."), ("stream", "The hub streams the outcome."), ("sink", "The observer passes it on."),
                 ("drainout", "The rail shows the task as refused, with the reasons; the person can plan again.")]),
    ]
    ORDER = ["launch", "plan", "browse", "exec", "refuse", "pause", "restore", "inv", "compare", "verify"]; T.sort(key=lambda t: ORDER.index(t["id"]))
    for t in T: t["steps"] = [dict(e=e, say=s) for e, s in t["steps"]]

    ids = {n["id"] for n in nodes}; eids = {e["id"] for e in E}; cids = {c["id"] for c in C}; sids = {s["id"] for s in S}
    for e in E: assert e["from"] in ids and e["to"] in ids, e; assert all(c in cids for c in e["c"]), e
    for c in C: assert c["owner"] in ids, c; assert all(u in ids for u in c["users"]), c; assert all(s in sids for s in c["states"]), c
    for n in nodes: assert all(s in sids for s in n.get("states", [])), n
    for s in S: assert s["owner"] in ids, s
    for t in T: assert all(x["e"] in eids for x in t["steps"]), t

    total = sum(n.get("loc", 0) for n in nodes)
    prod = sum(n.get("loc", 0) for n in nodes if not n["id"].startswith("page"))
    figs = [[f"{prod/1000:.0f}k", "lines of Python in namisync/"], [f"{(total-prod)/1000:.0f}k", "lines of page JS, CSS and HTML"],
            [str(src["contracts"]), "import contracts enforcing the layers"]]
    if src["tests"] is not None:
        figs.append([f"{src['tests']:,}", "tests in the default suite (collected, not run)"])
    figs += [[f"event v{v['event']}", f"bridge v{v['bridge']} · ledger v{v['ledger']} · history v{v['history']} · path keys v{v['path_key']}"],
             ["128", "open desktop tasks, reviews loading on selection"]]
    meta = dict(
     title="NamiSync now: six layers, one way down",
     lede=f"The product as it stands on {src['branch']} at {src['commit']} ({src['date_text']}), {STATUS}: a headed Windows mirror whose GUI and CLI share one service, a domain-blind dispatcher, workflows where the five domain modules meet, and separate SQLite stores for the ledger, History and the desktop's saved tasks. Every block below is a real package with its line count; wires carry the contracts that cross each boundary.",
     figs=figs,
     cSub="Exact shapes live in source; these are the fields that matter when you cross the boundary. Click a card to light up where it travels.",
     sideIntro="<div class='crumb'>How to read this</div><h3>Pick a block, a wire or a trace</h3><p>Calls point down the layers. Dashed wires are events flowing back up through the dispatcher's event hub; amber wires touch disks and files.</p><p>Traces walk one real path step by step: from launch through planning, review, running or refusing a plan, pausing, resuming after a restart, inventory, comparing folders and a CLI verify. Use Previous and Next under the diagram, or the arrow keys.</p><p style='color:var(--mut);font-size:14px'>Not shown: every module imports core types, so those wires are left out; the core band is the floor they stand on.</p>",
     src=f"Sources: <code>docs/ARCHITECTURE.md</code>, <code>docs/HANDOFF.md</code> and the package source. The blocks, wires, contracts, states and traces are curated in <code>tools/pages/architecture.py</code> and were last reviewed against the source on {REVIEWED}; line counts, format versions and the contract and test counts are read from the working tree when the page is built. The task-lifecycle and readiness diagrams are drawn from method and value names because neither has a transition table in source; they are marked as such.")
    unowned = sorted(f.relative_to(root).as_posix() for f in R.rglob("*")
                     if f.suffix in SOURCE_SUFFIXES and "__pycache__" not in f.parts and f not in owned)
    warnings = src["warnings"] + [f"no block owns {f}; add it to a block in tools/pages/architecture.py" for f in unowned]
    return dict(meta=meta, nodes=nodes, edges=E, contracts=C, states=S, traces=T), warnings
