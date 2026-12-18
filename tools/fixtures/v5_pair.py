"""Produce a ledger v5 / History v9 pair written by this checkout's own CLI.

The saved pair in ``tests/assets/v5_pair/`` is the fixture; this producer is
the method that made it. It runs the product exactly as checked out, before
any ledger or History schema change, so it refuses unless the imported product
is ledger schema 5 and History schema 9: a later schema can never silently
regenerate the fixture. A rerun writes new run tokens, timestamps, instance
ids, volume evidence and absolute paths, so its bytes never match the saved
pair. The producer never writes into ``tests/assets/``: promotion is a
deliberate manual copy of a reviewed run's ``data/`` files and
``provenance.json`` (as ``PROVENANCE.json``).

Scenario, through ``python -m namisync`` with the repository on ``PYTHONPATH``:
sync (plan, then commit its token); ``backup``; a second sync; ``restore
ledger`` from the first backup (the ledger returns to its first instance state
and gains the restore lineage); a third sync; ``backup``; ``check``. The pair
therefore holds mapping correspondence rows, a ``backup-cut`` lineage row and
History runs stamped under two ledger instances. The product leaves committed
ledger rows in its ``-wal``, so the files are each database's main, ``-wal``
and ``-shm`` (when present) plus the maintenance backups.

Containment: every child runs with ``LOCALAPPDATA`` pointed at an empty folder
inside OUTPUT, a scratch working directory inside OUTPUT, and explicit
``--database`` and ``--history-database`` paths inside OUTPUT. The run stops if
anything appears in the substitute ``LOCALAPPDATA``; a change in the real live
root's top-level listing is only reported as a warning. OUTPUT is admitted by
the same rules as the v0.1.0 producer (new or empty, never the live root or
``tests/assets``).

Usage::

    python -m tools.fixtures.v5_pair build/<fresh-folder>
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

from tools.fixtures.v0_1_0_pair import (
    REPOSITORY,
    Refused,
    admit_output,
    live_root,
    live_snapshot,
    sha256_file,
)


EXPECTED_LEDGER_SCHEMA = 5
EXPECTED_HISTORY_SCHEMA = 9
STEP_TIMEOUT_SECONDS = 600


def require_schema_versions() -> None:
    """Refuse unless the imported product is exactly ledger 5 and History 9."""

    from namisync.db import schema

    found = (schema.LEDGER_SCHEMA_VERSION, schema.HISTORY_SCHEMA_VERSION)
    if found != (EXPECTED_LEDGER_SCHEMA, EXPECTED_HISTORY_SCHEMA):
        raise Refused(
            f"this producer writes ledger schema {EXPECTED_LEDGER_SCHEMA} and History "
            f"schema {EXPECTED_HISTORY_SCHEMA}; the product is at ledger {found[0]} "
            f"and History {found[1]}. The saved pair is not regenerated from another "
            "schema."
        )


class Run:
    """Contained invocations of the checkout's CLI."""

    def __init__(self, output: Path, launcher: tuple[str, ...] | None = None) -> None:
        self.output = output
        self.launcher = launcher or (sys.executable, "-m", "namisync")
        self.data = output / "data"
        self.ledger = self.data / "ledger.db"
        self.history = self.data / "history.db"
        self.sandbox = output / "localappdata"
        self.cwd = output / "cwd"
        self.logs = output / "logs"
        for folder in (self.data, self.sandbox, self.cwd, self.logs):
            folder.mkdir(parents=True)
        self.environment = {
            key: value
            for key, value in os.environ.items()
            if not key.upper().startswith("PYTHON")
        }
        self.environment["LOCALAPPDATA"] = str(self.sandbox)
        self.environment["PYTHONPATH"] = str(REPOSITORY)
        self.environment["PYTHONIOENCODING"] = "utf-8"
        self.environment["PYTHONDONTWRITEBYTECODE"] = "1"
        self.steps: list[dict] = []

    def relative(self, value: str) -> str:
        if value == sys.executable:
            return "python"
        return value.replace(str(self.output), "<OUTPUT>")

    def invoke(self, name: str, arguments: list[str | Path], *, expected: int = 0) -> str:
        """Run one command with both database flags; return its standard output."""

        argv = [
            *self.launcher,
            *map(str, arguments),
            "--database", str(self.ledger),
            "--history-database", str(self.history),
        ]
        completed = subprocess.run(
            argv,
            cwd=self.cwd,
            env=self.environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=STEP_TIMEOUT_SECONDS,
        )
        log = self.logs / f"{len(self.steps) + 1:02d}-{name}.txt"
        log.write_bytes(completed.stdout + b"\n--- stderr ---\n" + completed.stderr)
        self.steps.append(
            {
                "step": name,
                "command": [self.relative(value) for value in argv],
                "exit": completed.returncode,
                "expected": expected,
            }
        )
        leaked = sorted(entry.name for entry in self.sandbox.iterdir())
        if leaked:
            raise Refused(
                f"step {name} wrote {leaked} under the substitute LOCALAPPDATA; "
                "the product resolved a default path"
            )
        return completed.stdout.decode("utf-8", errors="replace")

    def sync(self, name: str, source: Path, target: Path) -> None:
        """Plan with ``--json``, then commit the plan's token."""

        base = [
            "sync", source, target, "--deletion-policy", "trash", "--verify-after-copy",
        ]
        plan = self.invoke(f"{name}-plan", [*base, "--plan-only", "--json"])
        try:
            token = json.loads(plan)["token"]
        except (ValueError, KeyError, TypeError) as error:
            raise Refused(f"step {name}-plan returned no plan token") from error
        self.invoke(f"{name}-commit", [*base, "--commit", token])


def scenario(run: Run) -> None:
    roots = run.output / "roots"
    source, target = roots / "source", roots / "target"
    (source / "sub").mkdir(parents=True)
    target.mkdir(parents=True)
    for name in ("a", "b", "c"):
        (source / f"{name}.txt").write_text(name, encoding="utf-8")
        (source / "sub" / f"{name}.txt").write_text(name, encoding="utf-8")

    run.sync("first-sync", source, target)
    run.invoke("first-backup", ["backup"])
    backups = sorted(run.data.glob("ledger.db.backup-*"))
    if len(backups) != 1:
        raise Refused(f"expected one ledger backup after the first backup: {backups}")
    (source / "d.txt").write_text("d", encoding="utf-8")
    run.sync("second-sync", source, target)
    run.invoke("restore-ledger", ["restore", "ledger", backups[0]])
    (source / "e.txt").write_text("e", encoding="utf-8")
    run.sync("third-sync", source, target)
    run.invoke("second-backup", ["backup"])
    run.invoke("check", ["check"])


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=REPOSITORY, capture_output=True, text=True, check=True
    ).stdout.strip()


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
        )
    ]
    return {
        table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        for table in tables
    }


def inspect_files(data: Path, scratch: Path) -> dict:
    """Hash every file left in ``data`` and describe each main and backup database.

    Zero-byte ``.claim`` lock sentinels are not part of the fixture.

    Databases are read only from copies (with their sidecars) under ``scratch``.
    """

    entries = [entry for entry in sorted(data.iterdir()) if entry.suffix != ".claim"]
    files = {
        entry.name: {"sha256": sha256_file(entry), "size": entry.stat().st_size}
        for entry in entries
    }
    databases = {}
    for entry in entries:
        if entry.name.endswith(("-wal", "-shm", "-journal")):
            continue
        copy_dir = scratch / entry.name
        copy_dir.mkdir()
        for sidecar in data.glob(entry.name + "-*"):
            if sidecar.name.endswith(("-wal", "-shm")):
                (copy_dir / sidecar.name).write_bytes(sidecar.read_bytes())
        copy = copy_dir / entry.name
        copy.write_bytes(entry.read_bytes())
        connection = sqlite3.connect(f"{copy.as_uri()}?mode=ro", uri=True)
        try:
            databases[entry.name] = {
                "schema_metadata": dict(
                    connection.execute("SELECT key, value FROM schema_metadata ORDER BY key")
                ),
                "integrity_check": [
                    row[0] for row in connection.execute("PRAGMA integrity_check")
                ],
                "row_counts": table_counts(connection),
            }
        finally:
            connection.close()
    return {"files": files, "databases": databases}


def produce(output: Path) -> tuple[dict, bool]:
    require_schema_versions()
    output = admit_output(output)
    live = live_root()
    live_before = live_snapshot(live)
    started = datetime.now(timezone.utc).replace(microsecond=0)
    output.mkdir(parents=True, exist_ok=True)
    run = Run(output)
    scenario(run)

    scratch = output / "inspect"
    scratch.mkdir()
    provenance = {
        "producer": "tools/fixtures/v5_pair.py",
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
        **inspect_files(run.data, scratch),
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
        prog="python -m tools.fixtures.v5_pair",
        description="Write a ledger v5 / History v9 database pair with this checkout's CLI.",
    )
    parser.add_argument("output", type=Path, help="new or empty working folder")
    namespace = parser.parse_args(argv)
    try:
        provenance, clean = produce(namespace.output)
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
