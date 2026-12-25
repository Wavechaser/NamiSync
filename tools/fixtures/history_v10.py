"""Produce History v10 or v11 using the corresponding checkout's product code.

The saved files in ``tests/assets/history_v10/`` or ``history_v11/`` are the fixture; this producer
is the method that made it. It runs the product exactly as checked out, before
any later History schema change, so it refuses unless the imported product is
at the requested schema: a later schema can never silently regenerate the fixture. A
rerun writes new run tokens, timestamps, instance ids, volume evidence and
absolute paths, so its bytes never match the saved files. The producer never
writes into ``tests/assets/``: promotion is a deliberate manual copy of a
reviewed run's ``data/history.db*`` files (claims excepted) and
``provenance.json`` (as ``PROVENANCE.json``). The ledger the run also writes is
not part of the fixture.

Scenario, through ``python -m namisync`` with the repository on ``PYTHONPATH``,
records every History activity kind: two syncs; ``backup``; ``inventory`` and
``baseline``; a ``verify`` with a mismatch and a missing file; ``rebaseline``;
``inventory``; ``missing acknowledge`` and ``purge``; ``forget``; ``restore
ledger``; ``reset ledger``. It then prunes, adds a sync and a baseline, prunes
again, adds a last sync, and ends with ``backup`` and ``check``. The History
therefore holds runs pruned by stage one and then stage two, runs pruned by
stage one only, and an unpruned run with items.

A prune keeps at least one whole day of details, so no run made today is old
enough for the command. Each prune step instead runs the product's own review
and commit in a child that gives ``LocalWorkflowRuntime`` a clock two days
ahead. The three ``prune`` runs are therefore dated two days after the others;
their pruning marks carry the real time.

Containment is the v5 pair producer's: every child runs with ``LOCALAPPDATA``
pointed at an empty folder inside OUTPUT, a scratch working directory inside
OUTPUT, and explicit ``--database`` and ``--history-database`` paths inside
OUTPUT. The run stops if anything appears in the substitute ``LOCALAPPDATA``; a
change in the real live root's top-level listing is only reported as a warning.
OUTPUT is admitted by the same rules (new or empty, never the live root or
``tests/assets``).

Usage::

    python -m tools.fixtures.history_v10 build/<fresh-folder>
    python -m tools.fixtures.history_v10 --schema 11 build/<fresh-folder>
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys

from tools.fixtures.v0_1_0_pair import (
    Refused,
    admit_output,
    live_root,
    live_snapshot,
    rewrite_same_size,
)
from tools.fixtures.v5_pair import Run, _git, inspect_files


NOTE_SCRIPT = """
import sqlite3
import sys
from namisync.workflows.runtime import LocalWorkflowRuntime

ledger, history = sys.argv[2], sys.argv[4]
connection = sqlite3.connect(history)
try:
    token, = connection.execute("SELECT run_token FROM history_runs ORDER BY id DESC LIMIT 1").fetchone()
finally:
    connection.close()
runtime = LocalWorkflowRuntime(ledger, history)
try:
    result = runtime.save_history_note(token, None, "Last sync before migration")
finally:
    runtime.close()
print(result)
sys.exit(0 if result.state == "saved" else 1)
"""
# Days of changes kept beyond the one day of all details: with the clock two
# days ahead, three leaves today's runs to stage one and one takes them to two.
STAGE_ONE_CHANGES_DAYS = 3
STAGE_TWO_CHANGES_DAYS = 1
# ``Run.invoke`` appends ``--database L --history-database H`` to its arguments.
PRUNE_SCRIPT = """
from datetime import datetime, timedelta, timezone
import sys
from namisync.workflows.runtime import LocalWorkflowRuntime

class TwoDaysAhead:
    def now(self):
        return datetime.now(timezone.utc) + timedelta(days=2)

changes_days, ledger, history = int(sys.argv[1]), sys.argv[3], sys.argv[5]
runtime = LocalWorkflowRuntime(ledger, history, clock=TwoDaysAhead())
try:
    days = {"all_details_days": 1, "changes_days": changes_days}
    result = runtime.commit_prune(runtime.review_prune(**days).token, **days)
finally:
    runtime.close()
one, two = result.stage_one, result.stage_two
recorded = None if result.history is None else result.history.state
print(
    f"{result.check.value}: stage one {one.runs} runs {one.items} items, "
    f"stage two {two.runs} runs {two.items} items, "
    f"compacted {result.compacted}, History run {recorded}"
)
sys.exit(0 if (result.check.value, result.compacted, recorded) == ("pruned", True, "recorded") else 1)
"""


def require_schema_version(version: int = 10) -> None:
    """Refuse unless the imported product matches the requested fixture."""

    from namisync.db import schema

    if version not in (10, 11) or schema.HISTORY_SCHEMA_VERSION != version:
        raise Refused(
            f"this producer writes History schema {version}; the product "
            f"is at History {schema.HISTORY_SCHEMA_VERSION}. The saved fixture is not "
            "regenerated from another schema."
        )


def prune(run: Run, name: str, changes_days: int) -> None:
    """Review and commit one prune in a contained child with a later clock."""

    cli = run.launcher
    run.launcher = (sys.executable, "-c", PRUNE_SCRIPT)
    try:
        run.invoke(name, [str(changes_days)])
    finally:
        run.launcher = cli


def location_id(run: Run, step: str, root: Path) -> str:
    """The ledger's id for ``root``, which lies on the producer's own volume."""

    listed = json.loads(run.invoke(step, ["locations", "--json"]))["locations"]
    wanted = root.relative_to(root.anchor).as_posix().casefold()
    found = [
        entry["location"]["location_id"]
        for entry in listed
        if entry["location"]["volume_relative_path"].replace("\\", "/").casefold() == wanted
    ]
    if len(found) != 1:
        raise Refused(f"step {step} did not list exactly one location for {root.name}")
    return str(found[0])


def reviewed(run: Run, name: str, arguments: list[str]) -> None:
    """Review a removal, then commit exactly its token."""

    review = run.invoke(f"{name}-review", [*arguments, "--review-only"])
    token = re.search(r" token: ([0-9a-f]{32})", review)
    if token is None:
        raise Refused(f"step {name}-review printed no token")
    run.invoke(name, [*arguments, "--commit", token.group(1)])


def scenario(run: Run, version: int) -> None:
    roots = run.output / "roots"
    source, target, spare = roots / "source", roots / "target", roots / "spare"
    (source / "sub").mkdir(parents=True)
    target.mkdir()
    spare.mkdir()
    for name in ("a", "b", "c"):
        (source / f"{name}.txt").write_text(name, encoding="utf-8")
        (source / "sub" / f"{name}.txt").write_text(name, encoding="utf-8")
        (spare / f"{name}.txt").write_text(name, encoding="utf-8")

    # These runs are pruned by stage one, then by stage two.
    run.sync("first-sync", source, target)
    (source / "a.txt").write_text("a, updated", encoding="utf-8")
    (source / "b.txt").unlink()
    run.sync("second-sync", source, target)
    run.invoke("first-backup", ["backup"])
    backups = sorted(run.data.glob("ledger.db.backup-*"))
    if len(backups) != 1:
        raise Refused(f"expected one ledger backup after the first backup: {backups}")
    run.invoke("inventory", ["inventory", spare])
    run.invoke("baseline", ["baseline", spare])
    rewrite_same_size(spare / "a.txt")
    (spare / "b.txt").unlink()
    run.invoke("verify", ["verify", spare], expected=8)
    run.invoke(
        "rebaseline",
        ["rebaseline", spare, "--path", "a.txt", "--accept-current-evidence"],
    )
    run.invoke("inventory-missing", ["inventory", spare])
    spare_id = location_id(run, "locations", spare)
    run.invoke("acknowledge", ["missing", "acknowledge", "--location-id", spare_id, "--all"])
    reviewed(run, "purge", ["purge", "--location-id", spare_id])
    reviewed(run, "forget", ["forget", "--location-id", spare_id])
    run.invoke("restore-ledger", ["restore", "ledger", backups[0]])
    reviewed(run, "reset-ledger", ["reset", "ledger"])
    prune(run, "prune-stage-one", STAGE_ONE_CHANGES_DAYS)
    prune(run, "prune-stage-two", STAGE_TWO_CHANGES_DAYS)

    # These runs are pruned by stage one only.
    (source / "c.txt").write_text("c, updated", encoding="utf-8")
    (source / "d.txt").write_text("d", encoding="utf-8")
    run.sync("third-sync", source, target)
    run.invoke("second-baseline", ["baseline", target])
    prune(run, "prune-stage-one-again", STAGE_ONE_CHANGES_DAYS)

    # This run keeps every item.
    (source / "e.txt").write_text("e", encoding="utf-8")
    (source / "sub" / "a.txt").unlink()
    run.sync("fourth-sync", source, target)
    if version == 11:
        cli = run.launcher
        run.launcher = (sys.executable, "-c", NOTE_SCRIPT)
        try:
            run.invoke("save-note", [])
        finally:
            run.launcher = cli
    run.invoke("second-backup", ["backup"])
    run.invoke("check", ["check"])


def run_rows(data: Path, scratch: Path) -> list[dict]:
    """Each History run's kind, end, stamp, counts and pruning, from a copy."""

    scratch.mkdir()
    for sidecar in ("", "-wal", "-shm"):
        path = data / f"history.db{sidecar}"
        if path.exists():
            (scratch / path.name).write_bytes(path.read_bytes())
    connection = sqlite3.connect(f"{(scratch / 'history.db').as_uri()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [
            dict(row) for row in connection.execute(
                """SELECT activity_kind, filesystem_status, ledger_instance_id, item_count,
                          (SELECT count(*) FROM history_events
                            WHERE run_id = run.id AND item_order IS NOT NULL) AS held_items,
                          (SELECT group_concat(stage, ',' ORDER BY stage) FROM history_prune_marks
                            WHERE run_id = run.id) AS prune_stages
                     FROM history_runs AS run ORDER BY id"""
            )
        ]
    finally:
        connection.close()


def produce(output: Path, version: int = 10) -> tuple[dict, bool]:
    require_schema_version(version)
    output = admit_output(output)
    live = live_root()
    live_before = live_snapshot(live)
    started = datetime.now(timezone.utc).replace(microsecond=0)
    output.mkdir(parents=True, exist_ok=True)
    run = Run(output)
    scenario(run, version)

    scratch = output / "inspect"
    scratch.mkdir()
    inspected = inspect_files(run.data, scratch)
    provenance = {
        "producer": "tools/fixtures/history_v10.py",
        "produced_utc": started.isoformat().replace("+00:00", "Z"),
        "commit": _git("rev-parse", "HEAD"),
        "product_tree_clean": _git("status", "--porcelain", "--", "namisync") == "",
        "python": sys.version,
        "sqlite": sqlite3.sqlite_version,
        "containment": {
            "LOCALAPPDATA": run.relative(str(run.sandbox)),
            "cwd": run.relative(str(run.cwd)),
            "database": run.relative(str(run.ledger)),
            "history_database": run.relative(str(run.history)),
            "substitute_localappdata_entries": [],
        },
        "steps": run.steps,
        "data_folder_entries": sorted(entry.name for entry in run.data.iterdir()),
        "history_runs": run_rows(run.data, output / "inspect-runs"),
        **{
            key: {
                name: value for name, value in inspected[key].items()
                if name.startswith("history.db")
            }
            for key in ("files", "databases")
        },
    }
    (output / "provenance.json").write_text(
        json.dumps(provenance, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    live_after = live_snapshot(live)
    changed = sorted(
        name
        for name in set(live_before) | set(live_after)
        if live_before.get(name) != live_after.get(name)
    )
    if changed:
        print(
            f"warning: live root entries changed during the run: {changed}; "
            "check whether your own NamiSync process was running",
            file=sys.stderr,
        )
    else:
        print("live root top-level entries unchanged", file=sys.stderr)
    clean = all(step["exit"] == step["expected"] for step in run.steps)
    return provenance, clean


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tools.fixtures.history_v10",
        description="Write a History fixture with this checkout's product code.",
    )
    parser.add_argument("output", type=Path, help="new or empty working folder")
    parser.add_argument("--schema", type=int, choices=(10, 11), default=10)
    namespace = parser.parse_args(argv)
    try:
        provenance, clean = produce(namespace.output, namespace.schema)
    except Refused as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(provenance, indent=2, ensure_ascii=False))
    if not clean:
        print("some steps exited unexpectedly", file=sys.stderr)
    return 0 if clean else 1


if __name__ == "__main__":
    raise SystemExit(main())
