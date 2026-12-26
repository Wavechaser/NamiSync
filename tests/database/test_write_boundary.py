from __future__ import annotations

from pathlib import Path


def test_production_ledger_mutation_sql_is_owned_by_recorder_or_schema() -> None:
    package = Path(__file__).parents[2] / "namisync"
    allowed = {
        package / "db" / "recorder.py",
        package / "db" / "schema.py",
        package / "db" / "history.py",
        # Migration and dedicated maintenance are the only other write owners
        # (DATABASE "Connection Rules"); maintenance writes only backup copies
        # and restore images, never the live ledger through SQL.
        package / "db" / "migration.py",
        package / "db" / "maintenance.py",
        # M2-B3a: forget's and purge's one delete transaction under the
        # exclusive claim.
        package / "db" / "forget.py",
        package / "db" / "purge.py",
        # Browse can bind an expected checksum only through this guarded update.
        package / "db" / "adoption.py",
    }
    mutation_markers = (
        "INSERT INTO ",
        "UPDATE inventory",
        "UPDATE runs",
        "UPDATE mappings",
        "DELETE FROM inventory",
        "DELETE FROM mappings",
    )

    violations: list[str] = []
    for path in package.rglob("*.py"):
        if path in allowed:
            continue
        source = path.read_text(encoding="utf-8")
        if path == package / "db" / "recovery.py":
            # The desktop recovery database's identity and queued input frames.
            for target in ("owner VALUES (?)", "inputs VALUES (?,?,?)", "inputs VALUES (?,-1,?)"):
                source = source.replace(f"INSERT INTO {target}", "")
        if path == package / "db" / "prune.py":
            # Only the two guarded History tables and the private temp table.
            for target in ("history_prune_marks ", "history_prune_counts\n", "removed "):
                source = source.replace(f"INSERT INTO {target}", "")
        if any(marker in source for marker in mutation_markers):
            violations.append(str(path.relative_to(package.parent)))

    assert violations == []
