from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import traceback
from types import SimpleNamespace

import pytest

import namisync.db.contracts as file_contracts
import namisync.db.repositories as repositories_module
import namisync.db.schema as schema_module
import namisync.workflows.database_pair as database_pair
import namisync.workflows._database_pair_native as database_pair_native
from namisync.core.session import SessionAdmissionRefused
from namisync.db.claims import (
    DatabaseClaim,
    DatabaseInUse,
    acquire_database_claim,
    hold_maintenance_claims,
)
from namisync.db.connections import connect_history_writer, connect_ledger_writer
from namisync.db.history import HistoryRepository
from namisync.db.repositories import LedgerRepository
from namisync.db.schema import (
    DatabaseAdmissionError,
    DatabaseFacts,
    PeerState,
    SchemaResetRequired,
    initialize_history,
    initialize_ledger,
)
from namisync.interfaces.database_guidance import cli_refusal
from namisync.interfaces.service import NamiSyncService
from namisync.workflows._database_pair_native import (
    OwnedArtifactLease,
    WindowsArtifactNative,
)
from namisync.workflows.database_pair import DatabasePairInitializationError

from _released_fixture import copy_released_role


_SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")


@pytest.mark.parametrize("persistent", (False, True))
@pytest.mark.parametrize("schema_failure", (False, True))
def test_cold_pair_retries_observed_drift_before_classifying_schema_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    persistent: bool, schema_failure: bool,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    shm = Path(f"{ledger}-shm")
    shm.write_bytes(b"external-index-0")
    validate = file_contracts._validate_connection
    attempts = 0

    def validate_with_external_drift(path, validator, *, immutable):
        nonlocal attempts
        if validator is file_contracts.validate_ledger_reader_contract:
            attempts += 1
            if persistent or attempts == 1:
                replacement = tmp_path / "new-index"
                replacement.write_bytes(f"external-index-{attempts}".encode())
                replacement.replace(shm)
                if schema_failure:
                    raise SchemaResetRequired("provisional snapshot mismatch")
        return validate(path, validator, immutable=immutable)

    before = (ledger.read_bytes(), history.read_bytes())
    monkeypatch.setattr(file_contracts, "_validate_connection", validate_with_external_drift)
    result = database_pair.validate_database_pair(ledger, history)

    assert result.state == ("refused" if persistent else "ready")
    assert attempts == (3 if persistent else 2)
    if persistent:
        assert result.reason == "database-busy"
        assert "retry" in result.guidance.lower()
        assert "delete" not in result.guidance.lower()
    assert (ledger.read_bytes(), history.read_bytes()) == before
    assert shm.read_bytes() == f"external-index-{attempts if persistent else 1}".encode()
    assert not list(tmp_path.glob("namisync-db-contract-*"))


@pytest.mark.parametrize("persistent", (False, True))
@pytest.mark.parametrize("role", ("ledger", "history"))
def test_cold_probe_rechecks_a_writer_committing_during_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, persistent: bool, role: str,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    source = ledger if role == "ledger" else history
    validate = file_contracts._validate_connection
    versions = []

    def validate_then_commit(path, validator, *, immutable):
        validate(path, validator, immutable=immutable)
        if immutable:
            return
        with closing(sqlite3.connect(path)) as snapshot:
            versions.append(snapshot.execute("PRAGMA user_version").fetchone()[0])
        if persistent or len(versions) == 1:
            writer.commit()
            writer.execute("BEGIN IMMEDIATE")
            writer.execute(f"PRAGMA user_version = {len(versions) + 1}")

    monkeypatch.setattr(file_contracts, "_validate_connection", validate_then_commit)
    with closing(sqlite3.connect(source, isolation_level=None)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("PRAGMA user_version = 1")
        result = database_pair.validate_database_pair(ledger, history)
        assert writer.in_transaction
    assert versions == ([0, 1, 2] if persistent else [0, 1])
    assert (result.state, result.reason) == (
        ("refused", "database-busy") if persistent else ("ready", None)
    )
    assert not list(tmp_path.glob("namisync-db-contract-*"))


@pytest.mark.parametrize("persistent", (False, True))
def test_pair_retries_final_peer_drift_as_one_complete_attempt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, persistent: bool,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    shm = Path(f"{ledger}-shm")
    shm.write_bytes(b"initial")
    probe = database_pair.probe_database_file_contract
    roles = []

    def probe_then_change_peer(path, *, history):
        evidence = probe(path, history=history)
        roles.append(history)
        if history and (persistent or len(roles) == 2):
            if shm.exists():
                shm.unlink()
            else:
                shm.write_bytes(str(len(roles)).encode())
        return evidence

    monkeypatch.setattr(database_pair, "probe_database_file_contract", probe_then_change_peer)
    result = database_pair.validate_database_pair(ledger, history)
    assert result.state == ("refused" if persistent else "ready")
    assert roles == [False, True] * (3 if persistent else 2)
    if persistent:
        assert result.reason == "database-busy"


@pytest.mark.parametrize("primary_kind", ("drift", "schema"))
def test_cold_admission_never_retries_or_resets_after_failed_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, primary_kind: str,
) -> None:
    candidate = initialize_ledger(tmp_path / "ledger.db")
    Path(f"{candidate}-shm").write_bytes(b"index")
    temporary_factory = file_contracts.TemporaryDirectory
    cleanups = []
    primary = (
        file_contracts.DatabaseArtifactsChanged("observed drift")
        if primary_kind == "drift" else SchemaResetRequired("provisional mismatch")
    )

    def temporary_with_failed_cleanup(*args, **kwargs):
        temporary = temporary_factory(*args, **kwargs)
        cleanups.append(temporary.cleanup)

        def fail_cleanup():
            raise OSError("owned snapshot cleanup failed")

        monkeypatch.setattr(temporary, "cleanup", fail_cleanup)
        return temporary

    def fail_validation(*args, **kwargs):
        raise primary

    monkeypatch.setattr(file_contracts, "TemporaryDirectory", temporary_with_failed_cleanup)
    monkeypatch.setattr(file_contracts, "_validate_connection", fail_validation)
    try:
        with pytest.raises(DatabaseAdmissionError) as raised:
            file_contracts.require_database_file_contract(candidate, history=False)
        assert type(raised.value) is DatabaseAdmissionError
        assert raised.value.__cause__ is primary
        assert "cleanup was incomplete" in primary.__notes__[0]
        assert len(cleanups) == 1
        assert "delete" not in str(raised.value)
    finally:
        for cleanup in cleanups:
            cleanup()


@pytest.mark.parametrize("failure_kind", ("permission", "io", "busy", "journal"))
def test_owned_pair_availability_refusal_has_no_reset_advice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure_kind: str,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    owner = file_contracts.DatabaseConnectionOwner(ledger, history=False)
    try:
        if failure_kind == "journal":
            Path(f"{ledger}-journal").touch()
        else:
            error = PermissionError("access denied") if failure_kind == "permission" else (
                OSError("read failed") if failure_kind == "io" else sqlite3.OperationalError("busy")
            )

            def fail_validation(*args):
                raise error

            monkeypatch.setattr(owner, "_validate_connection", fail_validation)
        result = database_pair.validate_database_pair(ledger, history, ledger_database=owner)
        assert result.state == "refused"
        assert not result.reason.endswith("-contract")
        assert "delete" not in result.guidance
    finally:
        owner.close()


def _artifacts(path: Path) -> tuple[Path, ...]:
    return (path, *(Path(f"{path}{suffix}") for suffix in _SIDECAR_SUFFIXES))


def _entries(folder: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in folder.iterdir()}


def _snapshot(*paths: Path) -> dict[Path, bytes]:
    return {
        artifact: artifact.read_bytes()
        for path in paths
        for artifact in _artifacts(path)
        if artifact.exists()
    }


def _service(tmp_path: Path) -> tuple[NamiSyncService, Path, Path]:
    ledger = tmp_path / "ledger.db"
    history = tmp_path / "history.db"
    return NamiSyncService(ledger, history), ledger, history


def test_database_contract_preflight_is_read_only_for_fresh_pair(
    tmp_path: Path,
) -> None:
    root = tmp_path / "missing"
    ledger = root / "ledger.db"
    history = root / "history.db"
    service = NamiSyncService(ledger, history)

    first = service.validate_database_contracts()
    second = service.validate_database_contracts()

    assert first == second
    assert first.state == "fresh"
    assert first.reason is None
    assert not root.exists()
    service.close()


@pytest.mark.parametrize("role", ("ledger", "history"))
@pytest.mark.parametrize("suffix", _SIDECAR_SUFFIXES)
def test_orphan_database_sidecar_refuses_without_mutation(
    tmp_path: Path,
    role: str,
    suffix: str,
) -> None:
    service, ledger, history = _service(tmp_path)
    path = ledger if role == "ledger" else history
    sidecar = Path(f"{path}{suffix}")
    sidecar.write_bytes(b"orphan-sidecar")
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "refused"
    assert result.reason == "inconsistent-pair"
    # The files are there and readable: no access advice, no creation.
    assert result.guidance == (
        f"The {role} database is missing at {path}, but files beside it may hold its records."
    )
    assert cli_refusal(result).startswith(f"{result.guidance} Keep every file, and run namisync check ")
    assert _snapshot(ledger, history) == before
    service.close()


@pytest.mark.parametrize("role", ("ledger", "history"))
@pytest.mark.parametrize("change", (
    "sql=CAST(sql || x'202d2dff' AS TEXT)",
    # SQLite's message then quotes the name, which Python cannot decode either.
    "name=CAST(name || x'ff' AS TEXT), sql='CREATE x'",
))
def test_undecodable_schema_text_is_damage_at_admission(
    tmp_path: Path, role: str, change: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    assert database_pair.initialize_database_pair(ledger, history).state == "ready"
    with closing(sqlite3.connect(ledger if role == "ledger" else history)) as db, db:
        db.execute("PRAGMA writable_schema=ON")
        db.execute(f"UPDATE sqlite_schema SET {change} WHERE type='trigger'")
    before = _snapshot(ledger, history)
    result = database_pair.validate_database_pair(ledger, history)
    assert (result.reason, result.facts.role) == ("database-damaged", role)
    assert "permissions" not in result.guidance
    assert _snapshot(ledger, history) == before


def _sqlite_error(code: int) -> sqlite3.Error:
    error = sqlite3.DatabaseError("coded")
    error.sqlite_errorcode = code
    return error


@pytest.mark.parametrize(("error", "damage"), (
    (sqlite3.OperationalError("Could not decode to UTF-8 column 'sql' with text 'x'"), True),
    (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"), True),
    (_sqlite_error(sqlite3.SQLITE_CORRUPT), True),
    (_sqlite_error(sqlite3.SQLITE_CORRUPT | 1 << 8), True),
    (_sqlite_error(sqlite3.SQLITE_NOTADB), True),
    # No SQLite code and not that text: nothing says the file is damaged.
    (sqlite3.OperationalError("unable to open database file"), False),
    (sqlite3.DatabaseError("Could not decode to UTF-8 column 'sql' with text 'x'"), False),
    (UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed"), False),
    (_sqlite_error(sqlite3.SQLITE_CANTOPEN), False),
    (_sqlite_error(sqlite3.SQLITE_IOERR), False),
))
def test_only_named_damage_is_reported_as_damage_at_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception, damage: bool,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    assert database_pair.initialize_database_pair(ledger, history).state == "ready"

    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(file_contracts, "_validate_connection", fail)
    result = database_pair.validate_database_pair(ledger, history)
    assert result.state == "refused" and result.reason == (
        "database-damaged" if damage else "database-unavailable")


@pytest.mark.parametrize("present_role", ("ledger", "history"))
def test_exactly_one_database_main_refuses_without_creating_peer(
    tmp_path: Path,
    present_role: str,
) -> None:
    # A lone main that is not a database keeps its own damage refusal.
    service, ledger, history = _service(tmp_path)
    present = ledger if present_role == "ledger" else history
    missing = history if present_role == "ledger" else ledger
    present.write_bytes(b"existing-main")
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "refused"
    assert result.reason == "database-damaged"
    assert f"The {present_role} database is corrupt" in result.guidance
    assert result.facts == DatabaseFacts(present_role)
    assert _snapshot(ledger, history) == before
    assert not missing.exists()
    service.close()


@pytest.mark.parametrize("present_role", ("ledger", "history"))
def test_exactly_one_valid_database_main_is_incomplete_and_nothing_is_written(
    tmp_path: Path,
    present_role: str,
) -> None:
    service, ledger, history = _service(tmp_path)
    missing_role = "history" if present_role == "ledger" else "ledger"
    (initialize_ledger if present_role == "ledger" else initialize_history)(
        ledger if present_role == "ledger" else history
    )
    before = sorted(path.name for path in tmp_path.iterdir()), _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert (result.state, result.reason) == ("incomplete", f"{missing_role}-missing")
    assert result.facts == DatabaseFacts(missing_role)
    assert result.guidance.endswith(" database is missing.")
    assert not re.search(r"delete|archive|reset", result.guidance, re.IGNORECASE)
    assert (sorted(path.name for path in tmp_path.iterdir()), _snapshot(ledger, history)) == before
    service.close()


def test_empty_database_pair_refuses_read_only(tmp_path: Path) -> None:
    service, ledger, history = _service(tmp_path)
    ledger.touch()
    history.touch()
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "refused"
    assert result.reason == "ledger-contract"
    assert _snapshot(ledger, history) == before
    service.close()


def test_ensure_database_pair_refuses_empty_mains_without_mutation(tmp_path: Path) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    ledger.touch()
    history.touch()
    before = _snapshot(ledger, history)

    with pytest.raises(database_pair.DatabasePairRefusedError) as raised:
        database_pair.ensure_database_pair(ledger, history)

    assert raised.value.contract.state is database_pair.DatabasePairState.REFUSED
    assert raised.value.contract.reason == "ledger-contract"
    # Both need the reset, and it names each main by its path.
    assert raised.value.contract.facts == DatabaseFacts(
        "ledger", peer=PeerState.UNUSABLE, path=ledger.resolve(), peer_path=history.resolve(),
    )
    assert raised.value.contract.guidance in str(raised.value)
    assert _snapshot(ledger, history) == before


@pytest.mark.parametrize("marker", ("unknown", "other-role"))
@pytest.mark.parametrize("wrong_role", ("ledger", "history"))
def test_wrong_role_contract_marker_refuses_read_only(
    tmp_path: Path,
    wrong_role: str,
    marker: str,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    changed = ledger if wrong_role == "ledger" else history
    with closing(sqlite3.connect(changed)) as connection:
        with connection:
            assert connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = 'role'",
                (
                    "wrong-role" if marker == "unknown"
                    else "history" if wrong_role == "ledger" else "ledger",
                ),
            ).rowcount == 1
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "refused"
    # Neither an unknown role (only a newer NamiSync could write one) nor the
    # other role is a reason to discard data: check the path instead.
    assert result.reason == f"{wrong_role}-wrong-role"
    assert ("look swapped" in result.guidance) is (marker == "other-role")
    assert ("is not a NamiSync" in result.guidance) is (marker == "unknown")
    assert not re.search(r"newer|delete|archive|reset", result.guidance, re.IGNORECASE)
    # Whether anything changed is the renderer's to say, from the result.
    assert "changed" not in result.guidance
    assert _snapshot(ledger, history) == before
    service.close()


@pytest.mark.parametrize(
    ("role", "key", "old_value"),
    (
        ("ledger", "schema_version", "3"),
        ("history", "schema_version", "5"),
        ("history", "schema_version", "6"),
    ),
)
def test_old_or_mixed_database_epoch_refuses_without_mutation(
    tmp_path: Path,
    role: str,
    key: str,
    old_value: str,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    selected = ledger if role == "ledger" else history
    with closing(sqlite3.connect(selected)) as connection:
        with connection:
            assert connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = ?",
                (old_value, key),
            ).rowcount == 1
    before = _snapshot(ledger, history)

    first = service.validate_database_contracts()
    second = service.validate_database_contracts()

    assert first == second
    assert first.state == "refused"
    assert first.reason == f"{role}-contract"
    assert _snapshot(ledger, history) == before
    service.close()


@pytest.mark.parametrize(
    ("key", "stored", "restore_offered"),
    (
        # Every backup of a path-key 1 ledger is path-key 1 too, so a restore
        # cannot replace it: only the archive direction is true.
        ("format.path-key", "1", False),
        ("format.numeric", "wrong", True),
    ),
)
def test_reset_guidance_offers_restore_only_where_a_backup_can_replace_the_ledger(
    tmp_path: Path, key: str, stored: str, restore_offered: bool,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    with closing(sqlite3.connect(ledger)) as connection:
        with connection:
            assert connection.execute(
                "UPDATE schema_metadata SET value = ? WHERE key = ?", (stored, key),
            ).rowcount == 1
    before = _snapshot(ledger, history)

    contract = service.validate_database_contracts()

    assert contract.state == "refused"
    assert contract.reason == "ledger-contract"
    assert contract.guidance == f"This NamiSync cannot use the ledger database {ledger}."
    assert contract.facts == DatabaseFacts(
        "ledger", restorable=restore_offered, path=ledger, peer_path=history,
    )
    assert _snapshot(ledger, history) == before
    service.close()


@pytest.mark.parametrize("role", ("ledger", "history"))
@pytest.mark.parametrize("epoch", ("4", "6", "7", None))
def test_released_data_epoch_is_not_read(
    tmp_path: Path, role: str, epoch: str | None,
) -> None:
    # User decision (2026-11-19): every v0.1.0-shaped database is epoch 8.
    service, ledger, history = _service(tmp_path)
    selected = copy_released_role(tmp_path, history=role == "history")
    (initialize_history if role == "ledger" else initialize_ledger)(
        history if role == "ledger" else ledger
    )
    with closing(sqlite3.connect(selected)) as connection:
        with connection:
            if epoch is None:
                connection.execute("DELETE FROM schema_metadata WHERE key = 'data_epoch'")
            else:
                connection.execute(
                    "UPDATE schema_metadata SET value = ? WHERE key = 'data_epoch'", (epoch,),
                )
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "migration-required"
    assert result.reason == f"{role}-older"
    assert _snapshot(ledger, history) == before
    service.close()


def test_matching_database_pair_is_ready_and_read_only(tmp_path: Path) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert result.state == "ready"
    assert result.reason is None
    assert _snapshot(ledger, history) == before
    service.close()


def test_fresh_pair_reopens_with_exact_current_markers(
    tmp_path: Path,
) -> None:
    service, ledger, history = _service(tmp_path)
    try:
        assert service.initialize_database_contracts().state == "ready"
        assert service.validate_database_contracts().state == "ready"
        for path, expected in (
            (ledger, {
                "role": "ledger", "schema_version": "7", "format.event": "5",
                "format.evidence": "3",
                "format.identity": "1", "format.numeric": "1", "format.path-key": "2",
                "format.preimage": "1", "format.recording": "1",
            }),
            (history, {
                "role": "history", "schema_version": str(schema_module.HISTORY_SCHEMA_VERSION), "format.event": "5",
                "format.numeric": "1", "format.preimage": "1", "format.recording": "1",
            }),
        ):
            with closing(sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True,
            )) as connection:
                markers = dict(connection.execute("SELECT key, value FROM schema_metadata"))
            if path == ledger:
                instance_id = markers.pop("instance_id")
                assert len(instance_id) == 32 and not instance_id.strip("0123456789abcdef")
            assert markers == expected
        before = _snapshot(ledger, history)
        assert initialize_ledger(ledger) == ledger
        assert initialize_history(history) == history
        assert _snapshot(ledger, history) == before
        with LedgerRepository(ledger) as repository:
            assert repository.get_inventory(1) == ()
        with HistoryRepository(history) as repository:
            assert repository.list_summaries() == ()
        assert service.validate_database_contracts().state == "ready"
    finally:
        service.close()


def _captured_epoch_five_markers(role: str) -> dict[str, str]:
    captured = json.loads(
        (Path(__file__).parents[1] / "assets" / "identity_epoch5_vectors.json").read_text(
            encoding="utf-8"
        )
    )["markers"]
    assert captured == {
        "data_epoch": 5,
        "execution_payload_version": 6,
        "history_contract_id": "m1-history-v6-event-v5-recording-v1",
        "history_schema_version": 6,
        "ledger_contract_id": "m1-ledger-v4-event-v5-evidence-v1",
        "ledger_schema_version": 4,
        "plan_payload_version": 5,
    }
    return {
        "schema_version": str(captured[f"{role}_schema_version"]),
        "data_epoch": str(captured["data_epoch"]),
        "contract_id": captured[f"{role}_contract_id"],
    }


def _write_markers(connection: sqlite3.Connection, markers: dict[str, str]) -> None:
    for key, value in markers.items():
        assert connection.execute(
            "UPDATE schema_metadata SET value = ? WHERE key = ?", (value, key),
        ).rowcount == 1


def _released_or_current(tmp_path: Path, old_roles: tuple[str, ...]) -> tuple[Path, Path]:
    """Old-marker roles start as released v0.1.0 copies; the others are current."""

    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    for role, path in (("ledger", ledger), ("history", history)):
        if role in old_roles:
            copy_released_role(tmp_path, history=role == "history")
        else:
            (initialize_ledger if role == "ledger" else initialize_history)(path)
    return ledger, history


def _assert_epoch_pair_refused_without_mutation(
    ledger: Path, history: Path, refused_roles: tuple[str, ...],
) -> None:
    before = _snapshot(ledger, history)
    for role in refused_roles:
        selected = ledger if role == "ledger" else history
        for _ in range(2):
            with pytest.raises(SchemaResetRequired, match=f"ledger v7 and history v{schema_module.HISTORY_SCHEMA_VERSION}"):
                file_contracts.probe_database_file_contract(selected, history=role == "history")
            assert _snapshot(ledger, history) == before
        for consumer in (
            initialize_ledger if role == "ledger" else initialize_history,
            LedgerRepository if role == "ledger" else HistoryRepository,
        ):
            with pytest.raises(
                SchemaResetRequired,
                match=f"ledger v7 and history v{schema_module.HISTORY_SCHEMA_VERSION}",
            ) as raised:
                consumer(selected)
            assert raised.value.facts == DatabaseFacts(role)
            assert _snapshot(ledger, history) == before

    expected_reason = "ledger-contract" if "ledger" in refused_roles else "history-contract"
    first = database_pair.validate_database_pair(ledger, history)
    assert first.state == "refused"
    assert first.reason == expected_reason
    # Beside a usable database only the refused one is to be discarded.
    role = "ledger" if "ledger" in refused_roles else "history"
    paths = [ledger.resolve(), history.resolve()]
    refused, beside = paths if role == "ledger" else reversed(paths)
    assert (first.facts.role, first.facts.path, first.facts.peer_path) == (role, refused, beside)
    assert (first.facts.peer is PeerState.UNUSABLE) is (len(refused_roles) == 2)
    assert _snapshot(ledger, history) == before
    assert database_pair.validate_database_pair(ledger, history) == first
    assert _snapshot(ledger, history) == before
    assert database_pair.initialize_database_pair(ledger, history) == first
    assert _snapshot(ledger, history) == before
    with NamiSyncService(ledger, history) as service:
        assert service.validate_database_contracts().state == "refused"
        assert service.initialize_database_contracts().state == "refused"
    assert _snapshot(ledger, history) == before


@pytest.mark.parametrize("old_roles", [("ledger",), ("history",), ("ledger", "history")])
def test_epoch_seven_and_mixed_pairs_are_refused_read_only(
    tmp_path: Path, old_roles: tuple[str, ...],
) -> None:
    ledger, history = _released_or_current(tmp_path, old_roles)
    for role in old_roles:
        markers = {"data_epoch": "7"}
        if role == "history":
            markers.update(schema_version="7", contract_id="m1-history-v7-event-v5-recording-v1")
        with closing(sqlite3.connect(ledger if role == "ledger" else history)) as connection:
            with connection:
                _write_markers(connection, markers)
    if old_roles == ("ledger",):
        # The epoch-7 ledger has v0.1.0's shape and contract id, and data_epoch
        # is not read: it is an older supported ledger, not a refusal.
        before = _snapshot(ledger, history)
        result = database_pair.validate_database_pair(ledger, history)
        assert (result.state, result.reason) == ("migration-required", "ledger-older")
        assert _snapshot(ledger, history) == before
        return
    _assert_epoch_pair_refused_without_mutation(ledger, history, ("history",))


@pytest.mark.parametrize(
    "shape",
    ["both-captured-five", "ledger-five-history-current", "ledger-current-history-five", "six-old-ledger-id"],
)
def test_identity_epoch_cut_refuses_old_and_mixed_pairs_without_repair(
    tmp_path: Path, shape: str,
) -> None:
    refused_roles = (
        ("ledger", "history") if shape == "both-captured-five"
        else ("history",) if shape == "ledger-current-history-five" else ("ledger",)
    )
    ledger, history = _released_or_current(tmp_path, refused_roles)
    for role in refused_roles:
        selected = ledger if role == "ledger" else history
        markers = _captured_epoch_five_markers(role)
        if shape == "six-old-ledger-id":
            markers["data_epoch"] = "6"
        with closing(sqlite3.connect(selected)) as connection:
            with connection:
                _write_markers(connection, markers)
            assert dict(connection.execute("SELECT key, value FROM schema_metadata")) == markers

    _assert_epoch_pair_refused_without_mutation(ledger, history, refused_roles)


@pytest.mark.parametrize(
    ("role", "old_marker"),
    [("ledger", "epoch-five"), ("history", "epoch-five"), ("ledger", "contract-id")],
)
@pytest.mark.parametrize("include_shm", [False, True], ids=["missing-shm", "present-shm"])
def test_identity_epoch_cut_sees_old_markers_committed_only_in_wal(
    tmp_path: Path, role: str, old_marker: str, include_shm: bool,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    selected = ledger if role == "ledger" else history
    (initialize_history if role == "ledger" else initialize_ledger)(
        history if role == "ledger" else ledger
    )
    connect = connect_ledger_writer if role == "ledger" else connect_history_writer
    # The released markers are folded into the producer's main below; the old
    # ones then live only in its WAL.
    producer = copy_released_role(tmp_path, history=role == "history", name="producer.db")
    markers = _captured_epoch_five_markers(role)
    if old_marker == "contract-id":
        markers["data_epoch"] = "6"
    with closing(connect(producer)) as writer:
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        main_before = producer.read_bytes()
        with closing(sqlite3.connect(
            producer.as_uri() + "?mode=ro&immutable=1", uri=True,
        )) as main_reader:
            current_markers = dict(main_reader.execute("SELECT key, value FROM schema_metadata"))
        assert current_markers == {
            "schema_version": "4" if role == "ledger" else "8",
            "data_epoch": "8",
            "contract_id": (
                "m1-ledger-v4-event-v5-evidence-v2" if role == "ledger"
                else "m1-history-v8-event-v5-recording-v1"
            ),
        }
        _write_markers(writer, markers)
        assert producer.read_bytes() == main_before
        assert dict(writer.execute("SELECT key, value FROM schema_metadata")) == markers
        for suffix in ("", "-wal", "-shm") if include_shm else ("", "-wal"):
            Path(f"{selected}{suffix}").write_bytes(Path(f"{producer}{suffix}").read_bytes())
        assert Path(f"{selected}-wal").stat().st_size > 0
        assert Path(f"{selected}-shm").exists() is include_shm
        _assert_epoch_pair_refused_without_mutation(ledger, history, (role,))


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("shape", ["marker-only", "poisoned-table", "missing-trigger", "extra-view"])
def test_current_markers_do_not_admit_or_repair_invalid_topology(
    tmp_path: Path, role: str, shape: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    selected = ledger if role == "ledger" else history
    initialize_other = initialize_history if role == "ledger" else initialize_ledger
    initialize_other(history if role == "ledger" else ledger)
    script = schema_module._schema_script(role == "history")
    with closing(sqlite3.connect(selected)) as connection:
        connection.executescript(script)
        if shape == "marker-only":
            # Current markers survive; every other object is gone.
            for (table,) in connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'table' "
                "AND name NOT IN ('schema_metadata', 'sqlite_sequence')"
            ).fetchall():
                connection.execute(f"DROP TABLE {table}")
        elif shape == "poisoned-table":
            connection.execute("ALTER TABLE schema_metadata ADD COLUMN poison TEXT")
        elif shape == "missing-trigger":
            name = connection.execute(
                "SELECT name FROM sqlite_schema WHERE type = 'trigger' LIMIT 1"
            ).fetchone()[0]
            connection.execute(f'DROP TRIGGER "{name}"')
        elif shape == "extra-view":
            connection.execute("CREATE VIEW poison AS SELECT * FROM schema_metadata")
        connection.commit()
    before = _snapshot(ledger, history)
    repository = LedgerRepository if role == "ledger" else HistoryRepository
    initialize = initialize_ledger if role == "ledger" else initialize_history

    with pytest.raises(SchemaResetRequired, match=f"unsupported {role} schema"):
        file_contracts.probe_database_file_contract(selected, history=role == "history")
    assert _snapshot(ledger, history) == before
    result = database_pair.validate_database_pair(ledger, history)
    assert result.state == "refused"
    assert result.reason == f"{role}-contract"
    assert (result.facts.role, result.facts.path) == (role, selected.resolve())
    for consumer in (repository, initialize):
        with pytest.raises(SchemaResetRequired, match=f"unsupported {role} schema"):
            consumer(selected)
        assert _snapshot(ledger, history) == before


def _entry_snapshot(*paths: Path) -> dict[Path, tuple[str, object]]:
    return {
        artifact: (
            ("link", os.readlink(artifact)) if artifact.is_symlink()
            else ("directory", tuple(artifact.iterdir())) if artifact.is_dir()
            else ("file", artifact.read_bytes())
        )
        for path in paths for artifact in _artifacts(path)
        if os.path.lexists(artifact)
    }


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("kind", ["empty", "payload", "directory", "unfollowed-entry"])
def test_any_journal_entry_refuses_before_any_sqlite_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, kind: str,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    selected = ledger if role == "ledger" else history
    journal = Path(f"{selected}-journal")
    if kind == "directory":
        journal.mkdir()
    else:
        journal.write_bytes(b"untrusted journal" if kind == "payload" else b"")
    if kind == "unfollowed-entry":
        # Pin lexical presence even when target-following existence says no,
        # without requiring Windows symbolic-link creation privileges.
        exists = Path.exists
        monkeypatch.setattr(Path, "exists", lambda path: False if path == journal else exists(path))
    before = _entry_snapshot(ledger, history)

    def unexpected(*args, **kwargs):
        pytest.fail("journal presence must refuse before opening either source role")

    monkeypatch.setattr(file_contracts.sqlite3, "connect", unexpected)
    assert database_pair.validate_database_pair(ledger, history).state == "refused"
    with pytest.raises(DatabaseAdmissionError) as raised:
        file_contracts.probe_database_file_contract(selected, history=role == "history")
    assert isinstance(raised.value, file_contracts.DatabaseJournalError)
    assert str(journal) in str(raised.value)
    for consumer in (
        LedgerRepository if role == "ledger" else HistoryRepository,
        initialize_ledger if role == "ledger" else initialize_history,
    ):
        with pytest.raises(DatabaseAdmissionError):
            consumer(selected)
    assert _entry_snapshot(ledger, history) == before


@pytest.mark.parametrize("role", ["ledger", "history"])
def test_fresh_pair_cannot_ignore_a_journal_seen_after_the_sidecar_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    journal = Path(f"{ledger if role == 'ledger' else history}-journal")
    entry_stat = file_contracts._entry_stat
    lookups = 0

    def journal_appears(path: Path):
        nonlocal lookups
        if path == journal:
            lookups += 1
            if lookups == 1:
                journal.write_bytes(b"external journal")
        return entry_stat(path)

    def unexpected(*args, **kwargs):
        pytest.fail("an observed journal must refuse before any SQLite connection")

    monkeypatch.setattr(file_contracts, "_entry_stat", journal_appears)
    monkeypatch.setattr(file_contracts.sqlite3, "connect", unexpected)

    result = database_pair.validate_database_pair(ledger, history)

    assert lookups == 1
    assert _snapshot(ledger, history) == {journal: b"external journal"}
    assert result.state == "refused"
    assert result.reason == "inconsistent-pair"


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("include_shm", [False, True], ids=["missing-shm", "present-shm"])
@pytest.mark.parametrize("change", ["benign", "marker", "topology"])
def test_wal_contract_truth_is_checked_without_source_artifact_changes(
    tmp_path: Path, role: str, include_shm: bool, change: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    selected = ledger if role == "ledger" else history
    (initialize_history if role == "ledger" else initialize_ledger)(
        history if role == "ledger" else ledger
    )
    script = schema_module._schema_script(role == "history")
    producer = tmp_path / "producer.db"
    with closing(sqlite3.connect(producer, isolation_level=None)) as writer:
        writer.executescript(script)
        assert writer.execute("PRAGMA journal_mode = WAL").fetchone()[0] == "wal"
        writer.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        writer.execute({
            "benign": "PRAGMA user_version = 99",
            "marker": "UPDATE schema_metadata SET value = 'wal-poison' WHERE key = 'format.numeric'",
            "topology": "CREATE VIEW wal_poison AS SELECT * FROM schema_metadata",
        }[change])
        for suffix in ("", "-wal", "-shm") if include_shm else ("", "-wal"):
            Path(f"{selected}{suffix}").write_bytes(Path(f"{producer}{suffix}").read_bytes())
        assert Path(f"{selected}-wal").stat().st_size > 0
        before = _snapshot(ledger, history)
        if change == "benign":
            evidence = file_contracts.probe_database_file_contract(selected, history=role == "history")
            assert evidence.path == selected
            evidence.require_unchanged()
        else:
            with pytest.raises(SchemaResetRequired):
                file_contracts.probe_database_file_contract(selected, history=role == "history")
        assert _snapshot(ledger, history) == before
        result = database_pair.validate_database_pair(ledger, history)
        assert result.state == ("ready" if change == "benign" else "refused")
        assert _snapshot(ledger, history) == before
        initialize = initialize_ledger if role == "ledger" else initialize_history
        if change == "benign":
            assert initialize(selected) == selected
        else:
            for consumer in (initialize, LedgerRepository if role == "ledger" else HistoryRepository):
                with pytest.raises(SchemaResetRequired):
                    consumer(selected)
                assert _snapshot(ledger, history) == before
        assert _snapshot(ledger, history) == before


def _wal_candidate(tmp_path: Path, *, history: bool = False) -> Path:
    initialize = initialize_history if history else initialize_ledger
    connect = connect_history_writer if history else connect_ledger_writer
    producer = initialize(tmp_path / "producer.db")
    candidate = tmp_path / "candidate.db"
    with closing(connect(producer)) as writer:
        writer.execute("PRAGMA user_version = 99")
        for suffix in ("", "-wal", "-shm"):
            Path(f"{candidate}{suffix}").write_bytes(Path(f"{producer}{suffix}").read_bytes())
    assert Path(f"{candidate}-wal").stat().st_size > 0
    return candidate


@pytest.fixture
def private_snapshots(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    created: list[Path] = []
    temporary_directory = file_contracts.TemporaryDirectory

    def track_snapshot(*args, **kwargs):
        temporary = temporary_directory(*args, **kwargs)
        created.append(Path(temporary.name))
        return temporary

    monkeypatch.setattr(file_contracts, "TemporaryDirectory", track_snapshot)
    return created


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
def test_private_snapshot_stays_beside_database_despite_ambient_temp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_snapshots: list[Path],
    history_role: bool,
) -> None:
    candidate = _wal_candidate(tmp_path, history=history_role)
    before = _snapshot(candidate)
    ambient = tmp_path / "ambient-temp"
    ambient.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(ambient))
    validate = file_contracts._validate_connection
    copied = []

    def inspect_private_copy(path: Path, validator, *, immutable: bool) -> None:
        assert not immutable
        assert path.read_bytes() == before[candidate]
        assert Path(f"{path}-wal").read_bytes() == before[Path(f"{candidate}-wal")]
        assert not Path(f"{path}-shm").exists()
        copied.append(path)
        validate(path, validator, immutable=immutable)

    monkeypatch.setattr(file_contracts, "_validate_connection", inspect_private_copy)
    evidence = file_contracts.require_database_file_contract(candidate, history=history_role)

    assert evidence.path == candidate
    assert len(private_snapshots) == 1
    directory = private_snapshots[0]
    assert directory.parent == candidate.parent
    assert directory.name.startswith("namisync-db-contract-")
    assert copied == [directory / "database.db"]
    assert not directory.exists()
    assert list(ambient.iterdir()) == []
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
def test_immutable_database_validation_needs_no_private_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_role: bool,
) -> None:
    initialize = initialize_history if history_role else initialize_ledger
    candidate = initialize(tmp_path / "candidate.db")
    before = _snapshot(candidate)

    def forbidden_directory(*args, **kwargs):
        raise AssertionError("sidecar-free validation attempted scratch creation")

    monkeypatch.setattr(file_contracts, "TemporaryDirectory", forbidden_directory)
    evidence = file_contracts.require_database_file_contract(candidate, history=history_role)

    assert evidence.path == candidate
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("suffix", ["", "-wal"], ids=["main", "wal"])
def test_snapshot_copy_refuses_changed_artifact_before_reading_or_copying(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str,
) -> None:
    candidate = _wal_candidate(tmp_path)
    changed = Path(f"{candidate}{suffix}")
    capture = file_contracts._snapshot_artifacts
    open_path = Path.open
    raced = False
    changed_reads: list[Path] = []
    changed_copies: list[Path] = []
    after_external_change: dict[Path, bytes] = {}

    def capture_then_grow(path: Path, *args, **kwargs):
        nonlocal raced, after_external_change
        evidence = capture(path, *args, **kwargs)
        if not raced:
            changed.write_bytes(changed.read_bytes() + b"external growth")
            after_external_change = _snapshot(candidate)
            raced = True
        return evidence

    def track_open(path: Path, mode="r", *args, **kwargs):
        if raced and path == changed and mode == "rb":
            changed_reads.append(path)
        if mode == "xb" and path.name == f"database.db{suffix}":
            changed_copies.append(path)
        return open_path(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(file_contracts, "_snapshot_artifacts", capture_then_grow)
        patch.setattr(Path, "open", track_open)
        with pytest.raises(file_contracts.DatabaseArtifactsChanged):
            file_contracts.probe_database_file_contract(candidate, history=False)

    assert raced
    assert changed_reads == []
    assert changed_copies == []
    assert _snapshot(candidate) == after_external_change


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "new-shm"])
def test_evidence_recheck_does_not_read_grown_or_new_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str,
) -> None:
    candidate = _wal_candidate(tmp_path)
    changed = Path(f"{candidate}{'-shm' if suffix == 'new-shm' else suffix}")
    if suffix == "new-shm":
        changed.unlink()
    evidence = file_contracts.require_database_file_contract(candidate, history=False)
    changed.write_bytes((changed.read_bytes() if changed.exists() else b"") + b"external growth")
    after_external_change = _snapshot(candidate)
    open_path = Path.open
    changed_reads: list[Path] = []

    def track_open(path: Path, mode="r", *args, **kwargs):
        if path == changed and mode == "rb":
            changed_reads.append(path)
        return open_path(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "open", track_open)
        assert evidence.unchanged() is (suffix == "-shm")

    assert changed_reads == []
    assert _snapshot(candidate) == after_external_change


@pytest.mark.parametrize("consumer", ["probe", "repository", "initializer"])
@pytest.mark.parametrize("change", [
    "same-stamp-main", "same-stamp-wal", "replacement", "grow-wal", "shrink-wal",
    "remove-wal", "new-journal", "new-wal", "new-shm",
])
def test_admission_drift_refuses_with_only_the_external_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_snapshots: list[Path],
    consumer: str, change: str,
) -> None:
    direct = change in {"new-wal", "new-shm"}
    candidate = initialize_ledger(tmp_path / "candidate.db") if direct else _wal_candidate(tmp_path)
    original_wal = None if direct else Path(f"{candidate}-wal").read_bytes()
    validate = file_contracts._validate_connection
    after_external_change: dict[Path, bytes] = {}
    attempts = 0

    def validate_then_change(*args, **kwargs):
        nonlocal after_external_change, attempts
        attempts += 1
        validate(*args, **kwargs)
        if change.startswith("same-stamp"):
            changed = candidate if change.endswith("main") else Path(f"{candidate}-wal")
            stamp = changed.stat()
            content = changed.read_bytes()
            changed.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
            os.utime(changed, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            assert file_contracts._stamp(changed.stat()) == file_contracts._stamp(stamp)
        elif change == "replacement":
            stamp = candidate.stat()
            content = candidate.read_bytes()
            candidate.rename(tmp_path / f"externally-displaced-{attempts}.db")
            candidate.write_bytes(content)
            os.utime(candidate, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            assert candidate.stat().st_ino != stamp.st_ino
        elif change in {"grow-wal", "shrink-wal", "remove-wal"}:
            wal = Path(f"{candidate}-wal")
            if change == "remove-wal":
                if wal.exists():
                    wal.unlink()
                else:
                    wal.write_bytes(original_wal)
            else:
                content = wal.read_bytes()
                wal.write_bytes(content + b"external growth" if change == "grow-wal" else content[:-1])
        else:
            replacement = tmp_path / "new-artifact"
            replacement.write_bytes(b"external artifact")
            replacement.replace(Path(f"{candidate}-{change.removeprefix('new-')}"))
        after_external_change = _snapshot(candidate)

    def ordinary_open_is_forbidden(*args, **kwargs):
        pytest.fail("drift must refuse before ordinary source SQLite use")

    monkeypatch.setattr(file_contracts, "_validate_connection", validate_then_change)
    monkeypatch.setattr(repositories_module, "connect_ledger_reader", ordinary_open_is_forbidden)
    monkeypatch.setattr(schema_module, "connect_ledger_writer", ordinary_open_is_forbidden)
    if consumer == "probe":
        refusal = (
            file_contracts.DatabaseJournalError if change == "new-journal" else
            file_contracts.DatabaseArtifactsChanged
        )
        with pytest.raises(refusal) as raised:
            file_contracts.probe_database_file_contract(candidate, history=False)
        assert type(raised.value) is refusal
    else:
        with pytest.raises(DatabaseAdmissionError):
            (LedgerRepository if consumer == "repository" else initialize_ledger)(candidate)

    assert after_external_change
    assert _snapshot(candidate) == after_external_change
    if consumer == "probe":
        assert len(private_snapshots) == (0 if direct else 1)
    else:
        assert len(private_snapshots) == (2 if direct else 1 if change == "new-journal" else 3)
    assert all(not path.exists() for path in private_snapshots)


def test_pair_rechecks_ledger_after_history_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger = initialize_ledger(tmp_path / "ledger.db")
    history = initialize_history(tmp_path / "history.db")
    require = database_pair.probe_database_file_contract
    after_external_change: dict[Path, bytes] = {}

    def require_then_change_peer(path: Path, *, history: bool):
        nonlocal after_external_change
        evidence = require(path, history=history)
        if history:
            Path(f"{ledger}-journal").write_bytes(b"external journal")
            after_external_change = _snapshot(ledger, path)
        return evidence

    monkeypatch.setattr(database_pair, "probe_database_file_contract", require_then_change_peer)
    result = database_pair.validate_database_pair(ledger, history)

    assert result.state == "refused"
    assert result.reason == "inconsistent-pair"
    assert "ledger.db-journal" in result.guidance
    assert _snapshot(ledger, history) == after_external_change


def test_shm_must_remain_an_accessible_regular_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    candidate = _wal_candidate(tmp_path)
    shm = Path(f"{candidate}-shm")
    evidence = file_contracts.require_database_file_contract(candidate, history=False)
    lstat = Path.lstat

    def denied(path: Path):
        if path == shm:
            raise PermissionError("SHM metadata unavailable")
        return lstat(path)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "lstat", denied)
        with pytest.raises(PermissionError, match="SHM metadata"):
            evidence.require_unchanged()
        with pytest.raises(DatabaseAdmissionError, match="permissions"):
            file_contracts.require_database_file_contract(candidate, history=False)
    shm.unlink()
    shm.mkdir()
    assert not evidence.unchanged()
    with pytest.raises(DatabaseAdmissionError, match="permissions"):
        file_contracts.require_database_file_contract(candidate, history=False)


def test_wal_probe_uses_private_sqlite_without_copying_source_shm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_snapshots: list[Path],
) -> None:
    candidate = _wal_candidate(tmp_path)
    Path(f"{candidate}-shm").write_bytes(b"source SHM is not recovery authority")
    before = _snapshot(candidate)
    connect = sqlite3.connect
    validate = file_contracts.validate_ledger_reader_contract
    opened: list[str] = []

    def private_connect(database, *args, **kwargs):
        if database != ":memory:":
            snapshot = private_snapshots[-1] / "database.db"
            assert database == snapshot.as_uri() + "?mode=ro"
            assert {path.name for path in snapshot.parent.iterdir()} == {"database.db", "database.db-wal"}
            assert snapshot.read_bytes() == before[candidate]
            assert Path(f"{snapshot}-wal").read_bytes() == before[Path(f"{candidate}-wal")]
            opened.append(database)
        return connect(database, *args, **kwargs)

    def validate_wal_truth(connection):
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 99
        assert connection.execute("PRAGMA query_only").fetchone()[0] == 1
        validate(connection)

    monkeypatch.setattr(file_contracts.sqlite3, "connect", private_connect)
    monkeypatch.setattr(file_contracts, "validate_ledger_reader_contract", validate_wal_truth)

    evidence = file_contracts.probe_database_file_contract(candidate, history=False)
    assert evidence.path == candidate
    evidence.require_unchanged()
    assert len(opened) == len(private_snapshots) == 1
    assert not private_snapshots[0].exists()
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("stage", ["copy-open", "copy-read", "copy-write", "sqlite-open", "validation"])
@pytest.mark.parametrize("error_type", [OSError, KeyboardInterrupt, SystemExit])
def test_snapshot_failure_closes_handles_cleans_private_files_and_preserves_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_snapshots: list[Path],
    stage: str, error_type,
) -> None:
    candidate = _wal_candidate(tmp_path)
    before = _snapshot(candidate)
    failure = error_type("injected snapshot failure")
    open_path = Path.open
    connect = sqlite3.connect
    validate = file_contracts.validate_ledger_reader_contract
    streams = []
    connections = []

    class TrackedConnection(sqlite3.Connection):
        closed = False

        def close(self):
            super().close()
            self.closed = True

    class FailingStream:
        def __init__(self, stream):
            self.stream = stream

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, _size=-1):
            raise failure

        def write(self, _chunk):
            raise failure

    def open_or_fail(path: Path, mode="r", *args, **kwargs):
        if stage == "copy-open" and mode == "xb" and path.name == "database.db-wal":
            raise failure
        stream = open_path(path, mode, *args, **kwargs)
        if path in _artifacts(candidate) and mode == "rb":
            streams.append(stream)
            if stage == "copy-read" and private_snapshots and path == Path(f"{candidate}-wal"):
                return FailingStream(stream)
        if stage == "copy-write" and mode == "xb" and path.name == "database.db-wal":
            streams.append(stream)
            return FailingStream(stream)
        return stream

    def connect_or_fail(database, *args, **kwargs):
        if database != ":memory:":
            if stage == "sqlite-open":
                raise failure
            connection = connect(database, *args, factory=TrackedConnection, **kwargs)
            connections.append(connection)
            return connection
        return connect(database, *args, **kwargs)

    def validate_or_fail(connection):
        if stage == "validation":
            raise failure
        validate(connection)

    monkeypatch.setattr(Path, "open", open_or_fail)
    monkeypatch.setattr(file_contracts.sqlite3, "connect", connect_or_fail)
    monkeypatch.setattr(file_contracts, "validate_ledger_reader_contract", validate_or_fail)
    with pytest.raises(DatabaseAdmissionError if error_type is OSError else error_type) as raised:
        file_contracts.require_database_file_contract(candidate, history=False)
    monkeypatch.setattr(Path, "open", open_path)

    assert (raised.value.__cause__ if error_type is OSError else raised.value) is failure
    assert streams and all(stream.closed for stream in streams)
    assert len(connections) == (1 if stage == "validation" else 0)
    assert all(connection.closed for connection in connections)
    assert len(private_snapshots) == 1
    assert not private_snapshots[0].exists()
    assert _snapshot(candidate) == before


@pytest.mark.parametrize(
    ("history_role", "primary_kind", "cleanup_kind"),
    [
        *((False, primary, cleanup)
          for primary in ("none", "ordinary", "interrupt")
          for cleanup in ("ordinary", "interrupt")),
        pytest.param(True, "ordinary", "interrupt", id="history-validator-route"),
    ],
)
def test_snapshot_cleanup_failure_preserves_error_and_control_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, primary_kind: str, cleanup_kind: str,
    history_role: bool,
) -> None:
    candidate = _wal_candidate(tmp_path, history=history_role)
    before = _snapshot(candidate)
    primary = (
        None if primary_kind == "none" else OSError("validation failed")
        if primary_kind == "ordinary" else KeyboardInterrupt("validation interrupted")
    )
    cleanup_error = OSError("cleanup failed") if cleanup_kind == "ordinary" else SystemExit(23)
    temporary_directory = file_contracts.TemporaryDirectory
    validator_name = "validate_history_reader_contract" if history_role else "validate_ledger_reader_contract"
    validate = getattr(file_contracts, validator_name)
    owned = []
    validated_connections = []

    def fail_cleanup():
        raise cleanup_error

    def temporary_with_failed_cleanup(*args, **kwargs):
        temporary = temporary_directory(*args, **kwargs)
        owned.append((Path(temporary.name), temporary.cleanup))
        monkeypatch.setattr(temporary, "cleanup", fail_cleanup)
        return temporary

    def validate_or_fail(connection):
        validated_connections.append(connection)
        if primary is not None:
            raise primary
        validate(connection)

    monkeypatch.setattr(file_contracts, "TemporaryDirectory", temporary_with_failed_cleanup)
    monkeypatch.setattr(file_contracts, validator_name, validate_or_fail)
    expected = primary if primary is not None and (
        not isinstance(primary, Exception) or isinstance(cleanup_error, Exception)
    ) else cleanup_error
    try:
        with pytest.raises(DatabaseAdmissionError if isinstance(expected, Exception) else type(expected)) as raised:
            file_contracts.require_database_file_contract(candidate, history=history_role)
        assert (raised.value.__cause__ if isinstance(expected, Exception) else raised.value) is expected
        assert len(owned) == 1
        assert len(validated_connections) == 1
        directory, _cleanup = owned[0]
        assert directory.is_dir()
        if primary is not None and expected is primary:
            assert primary.__notes__ == [f"private database snapshot cleanup was incomplete: {directory}"]
        assert _snapshot(candidate) == before
    finally:
        for _directory, cleanup in owned:
            cleanup()
    assert all(not directory.exists() for directory, _cleanup in owned)


@pytest.mark.parametrize("resource_kind", ["source", "destination", "sqlite", "cascade"])
@pytest.mark.parametrize("primary_kind", ["none", "ordinary", "interrupt"])
@pytest.mark.parametrize("cleanup_kind", ["ordinary", "interrupt"])
def test_snapshot_handle_close_preserves_error_and_control_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, private_snapshots: list[Path],
    resource_kind: str, primary_kind: str, cleanup_kind: str,
) -> None:
    candidate = _wal_candidate(tmp_path)
    before = _snapshot(candidate)
    primary = (
        None if primary_kind == "none" else OSError("primary failure")
        if primary_kind == "ordinary" else KeyboardInterrupt("primary interruption")
    )
    cleanup_error = OSError("close failed") if cleanup_kind == "ordinary" else SystemExit(23)
    open_path = Path.open
    connect = sqlite3.connect
    validate = file_contracts.validate_ledger_reader_contract
    create_temporary = file_contracts.TemporaryDirectory
    handles = []
    cleanup_calls: list[Path] = []

    def counted_temporary(*args, **kwargs):
        temporary = create_temporary(*args, **kwargs)
        cleanup = temporary.cleanup

        def counted_cleanup():
            cleanup_calls.append(Path(temporary.name))
            cleanup()

        monkeypatch.setattr(temporary, "cleanup", counted_cleanup)
        return temporary

    class Handle:
        def __init__(self, resource, *, fail_close: bool):
            self.resource = resource
            self.fail_close = fail_close
            self.closed = False
            self.close_calls = 0
            handles.append(self)

        def __getattr__(self, name):
            return getattr(self.resource, name)

        def read(self, size=-1):
            if primary is not None:
                raise primary
            return self.resource.read(size)

        def close(self):
            self.close_calls += 1
            self.resource.close()
            self.closed = True
            if self.fail_close:
                raise cleanup_error

    def wrap_copy_handle(path: Path, mode="r", *args, **kwargs):
        stream = open_path(path, mode, *args, **kwargs)
        if resource_kind != "sqlite" and private_snapshots:
            if path == Path(f"{candidate}-wal") and mode == "rb":
                return Handle(stream, fail_close=resource_kind in {"source", "cascade"})
            if path.name == "database.db-wal" and mode == "xb":
                return Handle(stream, fail_close=resource_kind in {"destination", "cascade"})
        return stream

    def wrap_sqlite_handle(database, *args, **kwargs):
        connection = connect(database, *args, **kwargs)
        return Handle(connection, fail_close=True) if resource_kind == "sqlite" and database != ":memory:" else connection

    def validate_or_fail(connection):
        if resource_kind == "sqlite" and primary is not None:
            raise primary
        validate(connection)

    monkeypatch.setattr(Path, "open", wrap_copy_handle)
    monkeypatch.setattr(file_contracts.sqlite3, "connect", wrap_sqlite_handle)
    monkeypatch.setattr(file_contracts, "validate_ledger_reader_contract", validate_or_fail)
    monkeypatch.setattr(file_contracts, "TemporaryDirectory", counted_temporary)
    expected = primary if primary is not None and (
        not isinstance(primary, Exception) or isinstance(cleanup_error, Exception)
    ) else cleanup_error
    with pytest.raises(DatabaseAdmissionError if isinstance(expected, Exception) else type(expected)) as raised:
        file_contracts.require_database_file_contract(candidate, history=False)
    monkeypatch.setattr(Path, "open", open_path)

    assert (raised.value.__cause__ if isinstance(expected, Exception) else raised.value) is expected
    if primary is not None and expected is primary:
        assert primary.__notes__ == {
            "source": ["database artifact reader close was incomplete"],
            "destination": ["private database snapshot writer close was incomplete"],
            "sqlite": ["database validation connection close was incomplete"],
            "cascade": [
                "private database snapshot writer close was incomplete",
                "database artifact reader close was incomplete",
            ],
        }[resource_kind]
    assert handles and all(handle.closed and handle.close_calls == 1 for handle in handles)
    assert len(private_snapshots) == 1
    assert cleanup_calls == private_snapshots
    assert not private_snapshots[0].exists()
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
def test_snapshot_directory_creation_failure_leaves_source_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_role: bool,
) -> None:
    candidate = _wal_candidate(tmp_path, history=history_role)
    before = _snapshot(candidate)
    failure = OSError("cannot create private snapshot")
    create_temporary = file_contracts.TemporaryDirectory
    attempts = []

    def unavailable(*args, **kwargs):
        attempts.append((args, kwargs))
        if len(attempts) == 1:
            raise failure
        return create_temporary(*args, **kwargs)

    monkeypatch.setattr(file_contracts, "TemporaryDirectory", unavailable)
    with pytest.raises(DatabaseAdmissionError) as raised:
        file_contracts.require_database_file_contract(candidate, history=history_role)

    assert raised.value.__cause__ is failure
    assert attempts == [((), {"prefix": "namisync-db-contract-", "dir": candidate.parent})]
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
@pytest.mark.parametrize("with_wal", [False, True], ids=["immutable", "wal"])
def test_valid_existing_initializer_never_uses_an_ordinary_source_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_role: bool, with_wal: bool,
) -> None:
    initialize = initialize_history if history_role else initialize_ledger
    candidate = (
        _wal_candidate(tmp_path, history=history_role) if with_wal
        else initialize(tmp_path / "candidate.db")
    )
    before = _snapshot(candidate)
    connect = sqlite3.connect
    opened = []

    def no_ordinary_source(database, *args, **kwargs):
        assert database not in {candidate, str(candidate), candidate.as_uri() + "?mode=ro"}
        if database != ":memory:":
            opened.append(database)
        return connect(database, *args, **kwargs)

    monkeypatch.setattr(file_contracts.sqlite3, "connect", no_ordinary_source)

    assert initialize(candidate) == candidate
    assert len(opened) == 1
    if not with_wal:
        assert opened == [candidate.as_uri() + "?mode=ro&immutable=1"]
    assert _snapshot(candidate) == before


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
def test_public_initializer_refuses_preexisting_empty_or_orphan_artifacts(
    tmp_path: Path, history_role: bool, suffix: str,
) -> None:
    candidate = tmp_path / "candidate.db"
    Path(f"{candidate}{suffix}").touch()
    before = _snapshot(candidate)

    with pytest.raises(SchemaResetRequired if not suffix else DatabaseAdmissionError):
        (initialize_history if history_role else initialize_ledger)(candidate)

    assert _snapshot(candidate) == before


@pytest.mark.parametrize("history_role", [False, True], ids=["ledger", "history"])
@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "existing"])
def test_journal_access_error_cannot_be_treated_as_absence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, history_role: bool, existing: bool,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    if existing:
        initialize_ledger(ledger)
        initialize_history(history)
    candidate = history if history_role else ledger
    journal = Path(f"{candidate}-journal")
    before = _snapshot(ledger, history)
    lstat = Path.lstat

    def inaccessible(path: Path, *args, **kwargs):
        if path == journal:
            raise PermissionError("journal lookup denied")
        return lstat(path, *args, **kwargs)

    def no_sqlite(*args, **kwargs):
        pytest.fail("an inaccessible journal must not be treated as a fresh path")

    monkeypatch.setattr(Path, "lstat", inaccessible)
    monkeypatch.setattr(file_contracts.sqlite3, "connect", no_sqlite)

    assert database_pair.validate_database_pair(ledger, history).state == "refused"
    with pytest.raises(DatabaseAdmissionError):
        (HistoryRepository if history_role else LedgerRepository)(candidate)
    with pytest.raises(DatabaseAdmissionError if existing else PermissionError):
        (initialize_history if history_role else initialize_ledger)(candidate)
    assert _snapshot(ledger, history) == before


@pytest.mark.parametrize(
    ("role", "connect_writer"),
    (
        ("ledger", connect_ledger_writer),
        ("history", connect_history_writer),
    ),
)
def test_live_wal_sidecars_are_not_changed_by_contract_preflight(
    tmp_path: Path,
    role: str,
    connect_writer,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    selected = ledger if role == "ledger" else history
    connection = connect_writer(selected)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("PRAGMA user_version = 99")
        connection.execute("COMMIT")
        wal = Path(f"{selected}-wal")
        shm = Path(f"{selected}-shm")
        assert wal.is_file() and wal.stat().st_size > 0
        assert shm.is_file() and shm.stat().st_size > 0
        before = _snapshot(ledger, history)

        result = service.validate_database_contracts()
        after = _snapshot(ledger, history)
    finally:
        connection.close()

    assert result.state == "ready"
    assert after == before
    service.close()


def test_ready_database_initialization_is_a_byte_exact_noop(
    tmp_path: Path,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    initialize_history(history)
    ledger_writer = connect_ledger_writer(ledger)
    history_writer = connect_history_writer(history)
    try:
        for value, connection in enumerate((ledger_writer, history_writer), start=1):
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(f"PRAGMA user_version = {value}")
            connection.execute("COMMIT")
        for path in (ledger, history):
            assert Path(f"{path}-wal").is_file()
            assert Path(f"{path}-shm").is_file()
        before = _snapshot(ledger, history)

        first = service.initialize_database_contracts()
        second = service.initialize_database_contracts()
        after = _snapshot(ledger, history)
    finally:
        history_writer.close()
        ledger_writer.close()

    assert first.state == second.state == "ready"
    assert after == before
    service.close()


@pytest.mark.parametrize("role", ("ledger", "history"))
@pytest.mark.parametrize("shape", ("malformed", "unversioned", "swapped-marker"))
def test_role_contract_counterexamples_refuse_without_mutation(
    tmp_path: Path,
    role: str,
    shape: str,
) -> None:
    service, ledger, history = _service(tmp_path)
    selected = ledger if role == "ledger" else history
    other = history if role == "ledger" else ledger
    initialize_other = initialize_history if role == "ledger" else initialize_ledger
    initialize_other(other)

    if shape == "malformed":
        selected.write_bytes(b"not a SQLite database")
    elif shape == "unversioned":
        with closing(sqlite3.connect(selected)) as connection:
            with connection:
                connection.execute("CREATE TABLE legacy_marker(value TEXT)")
                connection.execute(
                    "INSERT INTO legacy_marker(value) VALUES ('preserve')"
                )
    else:
        initialize_selected = (
            initialize_ledger if role == "ledger" else initialize_history
        )
        initialize_selected(selected)
        swapped = "history" if role == "ledger" else "ledger"
        with closing(sqlite3.connect(selected)) as connection:
            with connection:
                assert connection.execute(
                    "UPDATE schema_metadata SET value = ? WHERE key = 'role'",
                    (swapped,),
                ).rowcount == 1
    before = _snapshot(ledger, history)

    first = service.validate_database_contracts()
    second = service.validate_database_contracts()

    assert first == second
    assert first.state == "refused"
    assert first.reason == (
        "database-damaged" if shape == "malformed" else
        f"{role}-{'wrong-role' if shape == 'swapped-marker' else 'contract'}"
    )
    assert _snapshot(ledger, history) == before
    service.close()


def test_fresh_database_pair_initializes_coordinately(tmp_path: Path) -> None:
    service, ledger, history = _service(tmp_path)
    assert service.validate_database_contracts().state == "fresh"

    initialized = service.initialize_database_contracts()
    repeated = service.initialize_database_contracts()

    assert initialized.state == "ready"
    assert repeated.state == "ready"
    assert service.validate_database_contracts().state == "ready"
    assert ledger.exists()
    assert history.exists()
    assert set(_snapshot(ledger, history)) == {ledger, history}
    service.close()


@pytest.mark.parametrize("role", ["ledger", "history"])
@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
@pytest.mark.parametrize("change", ["write", "replace"])
def test_fresh_creation_rechecks_every_owned_reservation_before_sqlite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, role: str, suffix: str, change: str,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    selected = ledger if role == "ledger" else history
    artifact = Path(f"{selected}{suffix}")
    displaced = tmp_path / "externally-displaced-reservation"
    reserve = database_pair._reserve_database

    def reserve_then_change(main: Path, owned):
        reserve(main, owned)
        if main == selected:
            if change == "replace":
                artifact.rename(displaced)
                artifact.touch()
            else:
                artifact.write_bytes(b"external contents")

    def no_initialization(*args, **kwargs):
        pytest.fail("a changed reservation must refuse before SQLite creation")

    monkeypatch.setattr(database_pair, "_reserve_database", reserve_then_change)
    monkeypatch.setattr(database_pair, f"_initialize_reserved_{role}", no_initialization)

    with pytest.raises(DatabasePairInitializationError) as raised:
        database_pair.initialize_database_pair(ledger, history)

    assert isinstance(raised.value.__cause__, OSError)
    assert _snapshot(ledger, history) == ({artifact: b""} if change == "replace" else {})
    assert not displaced.exists()


def test_fresh_creation_refuses_a_nonregular_reservation_even_with_matching_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    reserve = database_pair._reserve_database
    lstat = Path.lstat

    def classify_as_link(path: Path, *args, **kwargs):
        value = lstat(path, *args, **kwargs)
        # Inject a reparse classification without requiring symlink privileges;
        # the native lease still identifies the original reserved object.
        return os.stat_result((stat.S_IFLNK, *value[1:])) if path == ledger else value

    def reserve_then_reclassify(main: Path, owned):
        reserve(main, owned)
        monkeypatch.setattr(Path, "lstat", classify_as_link)

    def no_initialization(*args, **kwargs):
        pytest.fail("a nonregular reservation must refuse before SQLite creation")

    monkeypatch.setattr(database_pair, "_reserve_database", reserve_then_reclassify)
    monkeypatch.setattr(database_pair, "_initialize_reserved_ledger", no_initialization)

    with pytest.raises(DatabasePairInitializationError) as raised:
        database_pair.initialize_database_pair(ledger, history)

    assert isinstance(raised.value.__cause__, OSError)
    assert _snapshot(ledger, history) == {}


def test_caught_partial_database_initialization_removes_owned_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)

    def fail_history(path: str | Path, **_kwargs: object) -> Path:
        assert Path(path) == history
        Path(f"{path}-wal").write_bytes(b"attempt-owned-sidecar")
        raise OSError("injected history publication failure")

    monkeypatch.setattr(database_pair, "_initialize_reserved_history", fail_history)

    with pytest.raises(
        DatabasePairInitializationError,
        match="coordinated database initialization failed",
    ):
        service.initialize_database_contracts()

    assert _snapshot(ledger, history) == {}
    service.close()


def test_first_use_under_held_claims_is_refused_with_the_claims_retry_message(
    tmp_path: Path,
) -> None:
    # External review (third A4): with both mains absent and both claims held,
    # admission failed as "coordinated database initialization failed".
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"

    with hold_maintenance_claims(ledger, history):
        with pytest.raises(DatabaseInUse) as typed:
            database_pair.initialize_database_pair(ledger, history)
        with pytest.raises(SessionAdmissionRefused) as refused:
            database_pair.ensure_database_pair(ledger, history)

    assert str(refused.value) == str(typed.value)
    assert str(refused.value).endswith("then retry.")
    assert refused.value.__cause__ is None and refused.value.__context__ is None
    assert _snapshot(ledger, history) == {}
    assert database_pair.ensure_database_pair(ledger, history).state is (
        database_pair.DatabasePairState.READY
    )


def test_first_use_takes_both_claims_before_it_reserves_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    monkeypatch.setattr(
        database_pair, "_reserve_database",
        lambda *args: pytest.fail("a refused claim must reserve nothing"),
    )
    for held in (ledger, history):
        with acquire_database_claim(held, exclusive=False):
            with pytest.raises(DatabaseInUse) as refused:
                database_pair.initialize_database_pair(ledger, history)
        assert refused.value.path == held
    assert _snapshot(ledger, history) == {}


def test_first_use_in_a_folder_that_cannot_be_made_is_a_failed_initialization(
    tmp_path: Path,
) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_bytes(b"file")
    with pytest.raises(
        DatabasePairInitializationError, match="coordinated database initialization failed$",
    ) as raised:
        database_pair.ensure_database_pair(blocker / "ledger.db", blocker / "history.db")
    assert isinstance(raised.value.__cause__, OSError)
    assert blocker.read_bytes() == b"file"


def test_first_use_holds_both_claims_until_the_pair_is_published(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Three commands started at once on a fresh pair: the two that lost were
    # refused for "inconsistent-pair" or "database-unavailable" (exit 4), or
    # told a database was missing, because they read the winner's half-made
    # files.
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    create = database_pair._initialize_reserved_history
    seen: list[tuple[str, str | None, str | None]] = []

    def observe(path: Path, *, claim: DatabaseClaim) -> Path:
        # What another admission sees while the ledger exists and History does not.
        cold = database_pair.validate_database_pair(ledger, history)
        assert cold.state is not database_pair.DatabasePairState.READY
        # Names and sizes: the held claim files cannot be read.
        before = {entry.name: entry.stat().st_size for entry in tmp_path.iterdir()}
        contract = database_pair.classify_database_pair(ledger, history)
        seen.append((contract.state.value, contract.reason, contract.guidance))
        with pytest.raises(SessionAdmissionRefused, match="maintenance is in progress"):
            database_pair.ensure_database_pair(ledger, history)
        assert {entry.name: entry.stat().st_size for entry in tmp_path.iterdir()} == before
        return create(path, claim=claim)

    monkeypatch.setattr(database_pair, "_initialize_reserved_history", observe)
    assert database_pair.initialize_database_pair(ledger, history).state is (
        database_pair.DatabasePairState.READY
    )

    assert [(state, reason) for state, reason, _ in seen] == [("refused", "database-in-use")]
    assert seen[0][2] == (
        f"Database maintenance is in progress on {ledger}. New work is refused, not "
        "queued; wait for maintenance to finish, then start this again."
    )
    # Released on return: a writer's shared claim and maintenance both proceed.
    with hold_maintenance_claims(ledger, history):
        pass
    assert database_pair.classify_database_pair(ledger, history).state is (
        database_pair.DatabasePairState.READY
    )


def test_first_use_returns_a_pair_another_process_created_while_it_waited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    hold = database_pair.hold_maintenance_claims

    @contextmanager
    def created_meanwhile(*paths: Path):
        initialize_ledger(ledger)
        initialize_history(history)
        with hold(*paths) as claims:
            yield claims

    monkeypatch.setattr(database_pair, "hold_maintenance_claims", created_meanwhile)
    monkeypatch.setattr(
        database_pair, "_publish_fresh_pair",
        lambda *args: pytest.fail("a pair that is no longer fresh must not be created"),
    )
    assert database_pair.ensure_database_pair(ledger, history).state is (
        database_pair.DatabasePairState.READY
    )
    assert set(_snapshot(ledger, history)) == {ledger, history}


def test_an_unusable_pair_nobody_holds_is_classified_as_found_and_nothing_is_written(
    tmp_path: Path,
) -> None:
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    ledger.write_bytes(b"not a SQLite database")
    for with_claim_files in (False, True):
        if with_claim_files:
            with hold_maintenance_claims(ledger, history):
                pass
        before = _entries(tmp_path)
        cold = database_pair.validate_database_pair(ledger, history)
        assert cold.state is database_pair.DatabasePairState.REFUSED
        assert database_pair.classify_database_pair(ledger, history) == cold
        assert _entries(tmp_path) == before


def test_initialization_cleanup_preserves_unproven_raced_sidecar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)
    sidecar = Path(f"{ledger}-wal")
    reserve = database_pair._reserve

    def reserve_with_race(path: Path, owned: dict[Path, tuple[int, int]]) -> None:
        reserve(path, owned)
        if path == ledger:
            sidecar.write_bytes(b"foreign-sidecar")

    monkeypatch.setattr(database_pair, "_reserve", reserve_with_race)

    with pytest.raises(DatabasePairInitializationError):
        service.initialize_database_contracts()

    assert not ledger.exists()
    assert not history.exists()
    assert sidecar.read_bytes() == b"foreign-sidecar"
    service.close()


def test_initialization_cleanup_deletes_displaced_owned_sidecar_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)
    sidecar = Path(f"{ledger}-wal")
    displaced = tmp_path / "attempt-owned-ledger-wal"

    def fail_ledger_after_sidecar_write(
        path: str | Path,
        **_kwargs: object,
    ) -> Path:
        sidecar.write_bytes(b"attempt-owned-sidecar")
        raise OSError(f"injected ledger failure for {path}")

    retract = database_pair._retract_owned

    def replace_before_retract(
        owned: dict[Path, OwnedArtifactLease],
    ) -> tuple[BaseException, ...]:
        assert sidecar in owned
        sidecar.rename(displaced)
        sidecar.write_bytes(b"foreign-replacement")
        return retract(owned)

    monkeypatch.setattr(
        database_pair,
        "_initialize_reserved_ledger",
        fail_ledger_after_sidecar_write,
    )
    monkeypatch.setattr(database_pair, "_retract_owned", replace_before_retract)

    with pytest.raises(DatabasePairInitializationError):
        service.initialize_database_contracts()

    assert not ledger.exists()
    assert not history.exists()
    assert sidecar.read_bytes() == b"foreign-replacement"
    assert not displaced.exists()
    service.close()


@pytest.mark.skipif(os.name != "nt", reason="requires Win32 delete-by-handle")
def test_owned_artifact_delete_cannot_be_redirected_after_bound_identity_check(
    tmp_path: Path,
) -> None:
    path = tmp_path / "reserved.db-wal"
    displaced = tmp_path / "reserved-displaced.db-wal"
    native = WindowsArtifactNative()
    lease = OwnedArtifactLease.reserve(path, native)
    path.write_bytes(b"attempt-owned")
    path.rename(displaced)
    path.write_bytes(b"foreign-replacement")

    deleted, failures = lease.retract()

    assert deleted is True
    assert failures == ()
    assert path.read_bytes() == b"foreign-replacement"
    assert not displaced.exists()


def test_database_artifact_refuses_absent_identity_and_closes_query_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native = WindowsArtifactNative()
    closed = []
    monkeypatch.setattr(native, "_open", lambda *_args, **_kwargs: 73)
    monkeypatch.setattr(native, "_bindings", lambda: SimpleNamespace(
        GetFileInformationByHandleEx=object(),
    ))
    monkeypatch.setattr(native, "close", closed.append)
    monkeypatch.setattr(
        database_pair_native, "file_identity_from_windows_handle",
        lambda _handle, _query: None,
    )

    with pytest.raises(OSError, match="requires a stable file identity"):
        native.path_identity(Path("reserved.db"))
    assert closed == [73]


@pytest.mark.parametrize(
    ("phase", "interruption"),
    (
        ("ledger", KeyboardInterrupt("stop ledger publication")),
        ("history", SystemExit(19)),
    ),
)
def test_database_initialization_interrupt_retracts_every_owned_artifact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    phase: str,
    interruption: BaseException,
) -> None:
    service, ledger, history = _service(tmp_path)
    selected = ledger if phase == "ledger" else history

    def interrupt_publication(path: str | Path, **_kwargs: object) -> Path:
        assert Path(path) == selected
        Path(f"{path}-wal").write_bytes(b"attempt-owned-sidecar")
        raise interruption

    monkeypatch.setattr(
        database_pair,
        "_initialize_reserved_ledger" if phase == "ledger" else "_initialize_reserved_history",
        interrupt_publication,
    )

    with pytest.raises(type(interruption)) as raised:
        service.initialize_database_contracts()

    assert raised.value is interruption
    assert traceback.extract_tb(raised.value.__traceback__)[-1].name == (
        "interrupt_publication"
    )
    assert _snapshot(ledger, history) == {}
    service.close()


def test_database_initialization_interrupt_reports_incomplete_cleanup_without_wrap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)
    interruption = KeyboardInterrupt("stop publication")
    retract = database_pair._retract_owned

    def interrupt_publication(_path: str | Path, **_kwargs: object) -> Path:
        raise interruption

    def report_cleanup_failure(
        owned: dict[Path, OwnedArtifactLease],
    ) -> tuple[BaseException, ...]:
        assert retract(owned) == ()
        return (OSError("injected cleanup report"),)

    monkeypatch.setattr(database_pair, "_initialize_reserved_ledger", interrupt_publication)
    monkeypatch.setattr(database_pair, "_retract_owned", report_cleanup_failure)

    with pytest.raises(KeyboardInterrupt) as raised:
        service.initialize_database_contracts()

    assert raised.value is interruption
    assert raised.value.__notes__ == [
        "NamiSync database initialization cleanup was incomplete. "
        f"Files it made for {ledger.resolve()} and {history.resolve()} may remain."
    ]
    assert str(ledger.resolve()) in raised.value.__notes__[0]
    assert str(history.resolve()) in raised.value.__notes__[0]
    assert _snapshot(ledger, history) == {}
    service.close()


def test_cleanup_interrupt_is_not_wrapped_after_ordinary_publication_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)
    interruption = KeyboardInterrupt("stop cleanup")

    def fail_publication(_path: str | Path, **_kwargs: object) -> Path:
        raise OSError("injected publication failure")

    def interrupt_cleanup(
        _owned: dict[Path, OwnedArtifactLease],
    ) -> tuple[BaseException, ...]:
        return (interruption,)

    monkeypatch.setattr(database_pair, "_initialize_reserved_ledger", fail_publication)
    monkeypatch.setattr(database_pair, "_retract_owned", interrupt_cleanup)

    with pytest.raises(KeyboardInterrupt) as raised:
        service.initialize_database_contracts()

    assert raised.value is interruption
    assert raised.value.__notes__ == [
        "NamiSync database initialization cleanup was incomplete. "
        f"Files it made for {ledger.resolve()} and {history.resolve()} may remain."
    ]
    service.close()


def test_retract_owned_continues_after_a_cleanup_interrupt(tmp_path: Path) -> None:
    class Native:
        def __init__(self) -> None:
            self.deleted: list[int] = []
            self.closed: list[int] = []

        def reserve(self, path: Path) -> tuple[int, tuple[int, int]]:
            handle = len(self.deleted) + len(self.closed) + 1
            return handle, (1, handle)

        def path_identity(self, path: Path) -> tuple[int, int]:
            raise AssertionError(path)

        def delete(self, handle: int) -> None:
            self.deleted.append(handle)
            if handle == 2:
                raise KeyboardInterrupt("stop exact-object cleanup")

        def close(self, handle: int) -> None:
            self.closed.append(handle)

    native = Native()
    owned = {
        tmp_path / f"artifact-{handle}": OwnedArtifactLease(
            tmp_path / f"artifact-{handle}",
            (1, handle),
            handle,
            native,
        )
        for handle in (1, 2, 3)
    }

    failures = database_pair._retract_owned(owned)

    assert len(failures) == 1
    assert isinstance(failures[0], KeyboardInterrupt)
    assert native.deleted == [3, 2, 1]
    assert native.closed == [3, 2, 1]


def test_successful_publication_does_not_wrap_a_release_interrupt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)
    interruption = SystemExit(23)
    release = database_pair._release_owned

    def report_release_interrupt(
        owned: dict[Path, OwnedArtifactLease],
    ) -> tuple[BaseException, ...]:
        assert release(owned) == ()
        return (interruption,)

    monkeypatch.setattr(database_pair, "_release_owned", report_release_interrupt)

    with pytest.raises(SystemExit) as raised:
        service.initialize_database_contracts()

    assert raised.value is interruption
    assert raised.value.__notes__ == [
        "NamiSync database initialization succeeded, but ownership-handle "
        "release was incomplete."
    ]
    assert database_pair.validate_database_pair(ledger, history).state == "ready"
    service.close()


def test_initialization_cleanup_never_deletes_raced_preexisting_peer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, ledger, history = _service(tmp_path)

    def fail_ledger(path: str | Path, **_kwargs: object) -> Path:
        assert Path(path) == ledger
        history.write_bytes(b"created outside this attempt")
        raise OSError("injected ledger publication failure")

    monkeypatch.setattr(database_pair, "_initialize_reserved_ledger", fail_ledger)

    with pytest.raises(DatabasePairInitializationError):
        service.initialize_database_contracts()

    assert not ledger.exists()
    assert history.read_bytes() == b"created outside this attempt"
    service.close()


def test_crash_shaped_single_publication_is_incomplete_then_completes(
    tmp_path: Path,
) -> None:
    service, ledger, history = _service(tmp_path)
    initialize_ledger(ledger)
    before = _snapshot(ledger, history)

    result = service.validate_database_contracts()

    assert (result.state, result.reason) == ("incomplete", "history-missing")
    assert _snapshot(ledger, history) == before
    assert not history.exists()
    contract, migrated, created = service.upgrade_database_contracts(create=True)
    assert (contract.state, created, migrated) == ("ready", (("history", str(history)),), ())
    assert _snapshot(ledger) == before
    service.close()
