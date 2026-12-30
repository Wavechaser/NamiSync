"""M2-B12e ledger commands: settings, recent, ledger listings, missing rows and filtered history."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from tests.interfaces._location_cli import _databases

import namisync.db.repositories as repositories
import namisync.workflows.runtime as runtime
from namisync.core.planning import FilterSet
from namisync.db.recorder import LedgerRecorder
from namisync.db.settings import SemanticSettingsPatch, SemanticSettingsStore
from namisync.interfaces import cli
from namisync.interfaces.cli import (
    EXIT_FAILED,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
from namisync.interfaces.service import NamiSyncService


_REPOSITORY = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A command that missed --database must not reach the user's own files.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _cli(*arguments: str) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    code = main(list(arguments), stdin=_NoInput(), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _result(code: int, output: str, errors: str) -> dict:
    assert output.isascii() and errors.isascii(), (output, errors)
    assert output.endswith("\n") and output.count("\n") == 1, output
    result = json.loads(output)
    assert result["schema"] == "namisync.result" and result["version"] == 1
    assert result["exit_code"] == code
    return result


def _json(*arguments: str) -> tuple[int, dict]:
    code, output, errors = _cli(*arguments, "--json")
    return code, _result(code, output, errors)


def _real(tmp_path: Path, *arguments: str) -> tuple[int, dict]:
    """One real process, run outside the repository; ``arguments`` include --json."""

    assert "--json" in arguments
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(_REPOSITORY)
    # Explicitly, beside the fixture: no real process reaches the user's settings.
    environment["LOCALAPPDATA"] = str(tmp_path / "appdata")
    completed = subprocess.run(
        [sys.executable, "-m", "namisync", *arguments],
        cwd=tmp_path,
        env=environment,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    output = completed.stdout.decode("ascii")
    errors = completed.stderr.decode("ascii")
    return completed.returncode, _result(completed.returncode, output, errors)


def _texts(result: dict) -> str:
    return "\n".join(message["text"] for message in result["messages"])


def _state(tmp_path: Path) -> dict[str, bytes]:
    """The databases (with their WAL) and settings, by name and bytes.

    A reader's -shm changes are SQLite's shared read marks, not stored state.
    """

    return {
        path.name: path.read_bytes()
        for path in sorted(tmp_path.iterdir())
        if path.is_file()
        and path.name.startswith(("ledger.db", "history.db", "settings.json"))
        and not path.name.endswith("-shm")
    }


def _synced(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    source = tmp_path / "source"
    target = tmp_path / "target"
    (source / "Sub").mkdir(parents=True)
    target.mkdir()
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    (source / "Sub" / "b.txt").write_text("beta", encoding="utf-8")
    (source / "Sub" / "c.txt").write_text("gamma", encoding="utf-8")
    databases = _databases(tmp_path)
    code, planned = _json("sync", str(source), str(target), "--plan-only", *databases)
    assert code == EXIT_SUCCESS, planned
    code, committed = _json(
        "sync", str(source), str(target), "--commit", planned["token"], *databases,
    )
    assert code == EXIT_SUCCESS, committed
    return source, target, databases


def _target_with_missing(tmp_path: Path) -> tuple[Path, int, tuple[str, ...]]:
    _source, target, databases = _synced(tmp_path)
    (target / "Sub" / "b.txt").unlink()
    (target / "Sub" / "c.txt").unlink()
    code, inventory = _json("inventory", str(target), *databases)
    assert code == EXIT_SUCCESS, inventory
    return target, inventory["location"]["location_id"], databases


# settings


def test_settings_show_prints_the_defaults_and_writes_nothing(tmp_path: Path) -> None:
    code, shown = _json("settings", "show", *_databases(tmp_path))

    assert code == EXIT_SUCCESS, shown
    assert shown["command"] == "settings show"
    assert shown["settings"] == {
        "filters": [], "deletion_policy": "trash", "trash_on_update": True,
        "preserve_created": True, "preserve_acl": False,
        "propagate_source_casing": False, "verify_after_execute": False,
        "all_details_days": 30, "changes_days": 365, "auto_prune": False,
    }
    assert shown["settings_file"] == {
        "path": str(tmp_path / "settings.json"), "exists": False,
    }
    assert list(tmp_path.iterdir()) == []


def test_settings_set_saves_through_the_settings_owner_in_a_real_process(
    tmp_path: Path,
) -> None:
    databases = _databases(tmp_path)

    code, saved = _real(
        tmp_path, "settings", "set", "deletion-policy", "additive", "--json", *databases,
    )

    assert code == EXIT_SUCCESS, saved
    assert saved["command"] == "settings set"
    assert saved["setting"] == {
        "key": "deletion_policy", "value": "additive", "previous": "trash",
        "saved": True,
    }
    stored = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
    assert stored["deletion_policy"] == "additive"
    # Only settings.json is written: no database is created.
    assert sorted(path.name for path in tmp_path.iterdir()) == ["settings.json"]

    # Options go before KEY; after --, everything is a pattern.
    code, saved = _real(
        tmp_path, "settings", "set", "--json", *databases, "filters", "*.tmp",
        "--", "-draft*",
    )
    assert code == EXIT_SUCCESS, saved
    assert saved["settings"]["filters"] == ["*.tmp", "-draft*"]
    assert saved["settings"]["deletion_policy"] == "additive"

    from namisync.db.settings import SemanticSettingsStore
    SemanticSettingsStore(tmp_path / "settings.json").set_auto_prune((30, 365))
    code, text, _ = _cli("settings", "set", "all_details_days", "20", *databases)
    assert code == EXIT_SUCCESS and "Automatic pruning is now off." in text

    # An option written after -- would name another pair's settings: refused.
    before = _state(tmp_path)
    code, output, errors = _cli(
        "settings", "set", "--json", *databases, "filters", "--", "-draft*",
        "--database=" + str(tmp_path / "other.db"),
    )
    refused = _result(code, output, errors)
    assert code == EXIT_USAGE, refused
    assert refused["reason_detail"] == "settings-option-as-value"
    assert _state(tmp_path) == before
    assert not (tmp_path / "appdata").exists()

    code, shown = _json("settings", "show", *databases)
    assert shown["settings"]["filters"] == ["*.tmp", "-draft*"]

    code, cleared = _json("settings", "set", "filters", *databases)
    assert code == EXIT_SUCCESS and cleared["settings"]["filters"] == []


@pytest.mark.parametrize(
    ("arguments", "detail", "guidance"),
    (
        (("bogus", "1"), "settings-key", "The settings are filters, deletion_policy"),
        (("trash_on_update", "maybe"), "settings-value", "true or false"),
        (("preserve_acl", "true", "false"), "settings-value", "takes one value"),
        (("deletion_policy", "mirror"), "settings-value", "trash or additive"),
        (("filters", ""), "settings-value", "at most 64 distinct nonempty patterns"),
        (("filters", *(f"p{index}" for index in range(65))), "settings-value", "64"),
    ),
)
def test_settings_set_refuses_unknown_keys_and_bad_values_with_guidance(
    tmp_path: Path, arguments: tuple[str, ...], detail: str, guidance: str,
) -> None:
    databases = _databases(tmp_path)
    assert _json("settings", "set", "preserve_acl", "true", *databases)[0] == EXIT_SUCCESS
    before = _state(tmp_path)

    code, refused = _json("settings", "set", *arguments, *databases)

    assert code == EXIT_USAGE, refused
    assert (refused["reason"], refused["reason_detail"]) == ("input", detail)
    assert guidance in _texts(refused)
    assert "Nothing was saved." in _texts(refused)
    assert _state(tmp_path) == before


@pytest.mark.parametrize("payload", [
    "{not json", '{"schema_version":' + "9" * 5_000 + "}",
], ids=["syntax", "oversized-integer"])
def test_malformed_settings_get_the_configuration_row_in_every_command(
    tmp_path: Path, payload: str,
) -> None:
    # The sync half is M2-B17's witness; settings show and set join its row.
    settings = tmp_path / "settings.json"
    settings.write_text(payload, encoding="utf-8")
    databases = _databases(tmp_path)

    code, shown = _json("settings", "show", *databases)
    assert code == EXIT_USAGE, shown
    assert (shown["reason"], shown["reason_detail"]) == ("configuration", None)
    text = _texts(shown)
    assert "settings.json beside the ledger database cannot be used" in text
    assert "Nothing was changed." in text

    code, refused = _json("settings", "set", "preserve_acl", "true", *databases)
    assert code == EXIT_USAGE, refused
    assert (refused["reason"], refused["reason_detail"]) == ("configuration", None)
    assert "settings.json beside the ledger database cannot be used" in _texts(refused)
    assert settings.read_text(encoding="utf-8") == payload


@pytest.mark.parametrize("machine", [False, True], ids=["text", "json"])
def test_settings_show_says_a_read_failure_is_a_read_not_a_save(
    tmp_path: Path, machine: bool,
) -> None:
    # Review F4. A folder named settings.json cannot be opened as a file.
    (tmp_path / "settings.json").mkdir()

    code, output, errors = _cli(
        "settings", "show", *_databases(tmp_path), *(("--json",) if machine else ()),
    )

    if machine:
        result = _result(code, output, errors)
        text = _texts(result)
        assert (result["reason"], result["reason_detail"]) == (
            "could-not-finish", "settings-read",
        )
    else:
        text = output + errors
    assert code == EXIT_FAILED, text
    assert "Settings could not be read" in text
    assert "saved" not in text
    assert "Nothing was changed." in text
    assert (tmp_path / "settings.json").is_dir()


def test_settings_set_keeps_save_guidance_on_read_failure(tmp_path: Path) -> None:
    settings = tmp_path / "settings.json"
    settings.mkdir()

    code, result = _json("settings", "set", "preserve_acl", "true", *_databases(tmp_path))

    assert code == EXIT_FAILED, result
    assert (result["reason"], result["reason_detail"]) == (
        "could-not-finish", "settings-save",
    )
    assert "Settings could not be saved" in _texts(result)
    assert list(settings.iterdir()) == []


@pytest.mark.parametrize("value", [
    "--data", "--data=other.db", "--hist", "--history-d=x", "--js", "--he",
])
def test_settings_set_refuses_an_abbreviated_option_after_the_separator(
    tmp_path: Path, value: str,
) -> None:
    # Review F2: the parser reads --data as --database before --, so after it
    # the same text is refused rather than saved as a pattern.
    databases = _databases(tmp_path)

    code, output, errors = _cli(
        "settings", "set", "--json", *databases, "filters", "--", "-draft*", value,
    )
    refused = _result(code, output, errors)

    assert code == EXIT_USAGE, refused
    assert (refused["reason"], refused["reason_detail"]) == (
        "input", "settings-option-as-value",
    )
    assert "Nothing was saved." in _texts(refused)
    assert sorted(path.name for path in tmp_path.iterdir()) == []


def test_settings_set_keeps_short_patterns_that_name_no_option(tmp_path: Path) -> None:
    code, output, errors = _cli(
        "settings", "set", "--json", *_databases(tmp_path), "filters", "--", "--", "-x",
    )
    saved = _result(code, output, errors)

    assert code == EXIT_SUCCESS, saved
    assert saved["settings"]["filters"] == ["--", "-x"]


def test_the_refused_options_are_settings_set_s_own() -> None:
    parser = cli.build_parser()
    commands = next(
        action for action in parser._actions if action.dest == "command"
    ).choices
    settings_set = next(
        action for action in commands["settings"]._actions if action.dest == "action"
    ).choices["set"]
    options = {
        option for action in settings_set._actions for option in action.option_strings
    }
    assert options == cli._SETTINGS_SET_OPTIONS


def test_the_option_refusal_escapes_what_it_prints(tmp_path: Path) -> None:
    # Review F3: the value is the user's, printed back; ESC and BEL stay text.
    code, output, errors = _cli(
        "settings", "set", *_databases(tmp_path), "filters", "--",
        "--database=\x1b[31mred\x07",
    )

    assert code == EXIT_USAGE, errors
    assert "\x1b" not in output + errors and "\x07" not in output + errors
    assert "[U+001B]" in errors and "[U+0007]" in errors
    assert list(tmp_path.iterdir()) == []


def test_settings_set_writes_nothing_when_the_value_is_already_in_effect(
    tmp_path: Path,
) -> None:
    # Review F5. Absent: the defaults are in effect, and no file appears.
    databases = _databases(tmp_path)
    settings = tmp_path / "settings.json"

    for key, value in (
        ("deletion_policy", ("trash",)), ("preserve_acl", ("false",)), ("filters", ()),
    ):
        code, kept = _json("settings", "set", key, *value, *databases)
        assert code == EXIT_SUCCESS, kept
        assert not settings.exists(), key
        assert kept["setting"]["saved"] is False
        assert kept["settings_file"]["exists"] is False
        assert "was left as it is" in _texts(kept)
    assert not settings.exists()

    # Present: byte-identical and not rewritten, filters compared as saved.
    assert _json("settings", "set", "filters", "b/*", "a", *databases)[0] == EXIT_SUCCESS
    stored = settings.read_bytes()
    os.utime(settings, ns=(1_000_000_000, 1_000_000_000))
    for key, value in (("filters", ("a", "b\\*", "a")), ("deletion_policy", ("trash",))):
        code, kept = _json("settings", "set", key, *value, *databases)
        assert code == EXIT_SUCCESS, kept
        assert settings.read_bytes() == stored, key
        assert settings.stat().st_mtime_ns == 1_000_000_000, key
        assert kept["setting"]["saved"] is False
    assert settings.read_bytes() == stored
    assert settings.stat().st_mtime_ns == 1_000_000_000

    code, changed = _json("settings", "set", "preserve_acl", "true", *databases)
    assert code == EXIT_SUCCESS and changed["setting"]["saved"] is True
    assert settings.stat().st_mtime_ns != 1_000_000_000


@pytest.mark.parametrize("exclude", ("extra", "p1"))
def test_saved_filters_and_excludes_over_the_limit_get_their_own_guidance(
    tmp_path: Path, exclude: str,
) -> None:
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    target.mkdir()
    databases = _databases(tmp_path)
    # Saved as desktop Setup saves them, at the 64-pattern limit.
    SemanticSettingsStore(tmp_path / "settings.json").commit(
        SemanticSettingsPatch(filters=FilterSet(tuple(f"p{index}" for index in range(1, 65))))
    )

    code, planned = _json(
        "sync", str(source), str(target), "--plan-only", "--exclude", exclude, *databases,
    )

    assert code == EXIT_USAGE, planned
    assert (planned["reason"], planned["reason_detail"]) == ("input", "merged-filters")
    text = _texts(planned)
    assert "saved filters hold 64" in text
    assert "settings set filters" in text
    assert "accessible roots" not in text


# recent


def test_recent_lists_the_locations_syncs_used_and_writes_nothing(tmp_path: Path) -> None:
    code, empty = _json("recent", *_databases(tmp_path))
    assert code == EXIT_SUCCESS
    assert empty["recent"] == {"sources": [], "targets": [], "pairs": []}
    assert list(tmp_path.iterdir()) == []

    source, target, databases = _synced(tmp_path)
    before = _state(tmp_path)

    code, recent = _json("recent", *databases)

    assert code == EXIT_SUCCESS, recent
    assert _state(tmp_path) == before
    (pair,) = recent["recent"]["pairs"]
    assert [location["location_id"] for location in recent["recent"]["sources"]] == [
        pair["source"]["location_id"]
    ]
    assert [location["location_id"] for location in recent["recent"]["targets"]] == [
        pair["target"]["location_id"]
    ]
    text = _texts(recent)
    assert str(source) in text and str(target) in text


def test_recent_refuses_a_ledger_it_cannot_admit(tmp_path: Path) -> None:
    (tmp_path / "ledger.db").write_bytes(b"not a database")

    code, refused = _json("recent", *_databases(tmp_path))

    assert code == EXIT_REFUSED, refused
    assert refused["reason"] == "ledger-admission-refused"
    assert (tmp_path / "ledger.db").read_bytes() == b"not a database"


# locations


def test_locations_lists_every_location_with_its_counts_in_a_real_process(
    tmp_path: Path,
) -> None:
    # No ledger: nothing to list, and nothing is created.
    code, empty = _real(tmp_path, "locations", "--json", *_databases(tmp_path))
    assert code == EXIT_SUCCESS, empty
    assert (empty["command"], empty["locations"]) == ("locations", [])
    assert "no ledger exists" in _texts(empty)
    assert sorted(path.name for path in tmp_path.iterdir()) == []

    target, target_id, databases = _target_with_missing(tmp_path)
    code, acknowledged = _json(
        "missing", "acknowledge", "--location-id", str(target_id), "--path", "Sub\\b.txt",
        *databases,
    )
    assert code == EXIT_SUCCESS, acknowledged
    before = _state(tmp_path)

    code, listed = _real(tmp_path, "locations", "--json", *databases)

    assert code == EXIT_SUCCESS, listed
    assert _state(tmp_path) == before
    source_entry, target_entry = listed["locations"]
    assert target_entry["location"]["location_id"] == target_id
    assert source_entry["location"]["location_id"] < target_id
    assert source_entry["location"]["recorded_root"] == str(tmp_path / "source")
    assert target_entry["location"]["recorded_root"] == str(target)
    counts = target_entry["counts"]
    assert counts["location_id"] == target_id
    assert (counts["total"], counts["missing"], counts["acknowledged"], counts["mappings"]) == (
        4, 1, 1, 1,
    )
    assert counts["total"] == sum(
        counts[state] for state in ("verified", "unverified", "modified", "mismatched")
    )
    assert source_entry["counts"]["mappings"] == 1
    assert source_entry["counts"]["missing"] == 0

    code, output, errors = _cli("locations", *databases)
    assert code == EXIT_SUCCESS, errors
    assert f"location {target_id}: {target}  [volume " in output
    assert "4 row(s): " in output and "1 missing, 1 acknowledged missing; 1 sync pairing(s)" in output
    assert "Locations: 2." in output
    assert _state(tmp_path) == before


def test_locations_on_a_pair_with_no_locations_says_so(tmp_path: Path) -> None:
    from namisync.db.schema import initialize_history, initialize_ledger

    initialize_ledger(tmp_path / "ledger.db")
    initialize_history(tmp_path / "history.db")
    before = _state(tmp_path)

    code, listed = _real(tmp_path, "locations", "--json", *_databases(tmp_path))

    assert code == EXIT_SUCCESS, listed
    assert listed["locations"] == []
    assert "No locations: the ledger holds none." in _texts(listed)
    # Opening a WAL database for reading leaves an empty -wal; nothing is written.
    after = _state(tmp_path)
    assert after.pop("ledger.db-wal", b"") == b""
    assert after == before


def test_locations_lists_past_one_ledger_page(tmp_path: Path) -> None:
    _source, _target, databases = _synced(tmp_path)
    with sqlite3.connect(tmp_path / "ledger.db") as connection:
        volume_id, = connection.execute("SELECT volume_id FROM locations LIMIT 1").fetchone()
        connection.executemany(
            "INSERT INTO locations(volume_id, volume_relative_path, "
            "volume_relative_path_key, created_at, last_seen_at) "
            "VALUES (?, ?, ?, '2026-12-19T00:00:00+00:00', '2026-12-19T00:00:00+00:00')",
            [(volume_id, f"extra-{index}", f"EXTRA-{index}") for index in range(300)],
        )
    connection.close()

    code, listed = _json("locations", *databases)

    assert code == EXIT_SUCCESS, listed
    ids = [entry["location"]["location_id"] for entry in listed["locations"]]
    assert ids == list(range(1, 303))
    assert listed["locations"][-1]["counts"] == {
        "location_id": 302, "total": 0, "verified": 0, "unverified": 0, "modified": 0,
        "mismatched": 0, "missing": 0, "acknowledged": 0, "mappings": 0,
        "removed_mappings": 0,
    }


def test_locations_counts_removed_pairings_apart_and_skips_a_location_gone_meanwhile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _source, _target, databases = _synced(tmp_path)
    ledger = tmp_path / "ledger.db"
    with sqlite3.connect(ledger) as connection:
        volume_id, = connection.execute("SELECT volume_id FROM locations LIMIT 1").fetchone()
        kept, gone = (
            connection.execute(
                "INSERT INTO locations(volume_id, volume_relative_path, "
                "volume_relative_path_key, created_at, last_seen_at) VALUES (?, ?, ?, "
                "'2026-12-19T00:00:00+00:00', '2026-12-19T00:00:00+00:00') RETURNING id",
                (volume_id, name, name.upper()),
            ).fetchone()[0]
            for name in ("kept", "gone")
        )
        # The source's pairing with "kept" was removed (soft-deleted).
        connection.execute(
            "INSERT INTO mappings(source_location_id, target_location_id, created_at, "
            "deleted_at) VALUES (1, ?, '2026-12-19T00:00:00+00:00', "
            "'2026-12-19T00:00:00+00:00')",
            (kept,),
        )
    connection.close()
    listing = repositories.LedgerRepository.list_locations

    def forget_after_listing(self, **kwargs):
        # A concurrent forget between the listing page and the counts reads.
        page = listing(self, **kwargs)
        with sqlite3.connect(ledger) as writer:
            writer.execute("DELETE FROM locations WHERE id = ?", (gone,))
        writer.close()
        return page

    monkeypatch.setattr(repositories.LedgerRepository, "list_locations", forget_after_listing)

    code, output, errors = _cli("locations", *databases)

    assert code == EXIT_SUCCESS, errors
    assert f"location {gone}: no longer in the ledger" in output
    assert "1 sync pairing(s), 1 removed" in output
    assert "Locations: 3." in output

    code, listed = _json("locations", *databases)
    assert code == EXIT_SUCCESS, listed
    counts = {
        entry["location"]["location_id"]: entry["counts"] for entry in listed["locations"]
    }
    assert sorted(counts) == [1, 2, kept]
    assert (counts[1]["mappings"], counts[1]["removed_mappings"]) == (1, 1)
    assert (counts[kept]["mappings"], counts[kept]["removed_mappings"]) == (0, 1)
    assert (counts[2]["mappings"], counts[2]["removed_mappings"]) == (1, 0)


@pytest.mark.parametrize("ledger", ["newer", "not-a-database"])
def test_locations_refuses_a_ledger_it_cannot_admit(tmp_path: Path, ledger: str) -> None:
    _source, _target, databases = _synced(tmp_path)
    if ledger == "newer":
        with sqlite3.connect(tmp_path / "ledger.db") as connection:
            connection.execute(
                "UPDATE schema_metadata SET value = '99' WHERE key = 'schema_version'"
            )
        connection.close()
    else:
        for path in tmp_path.glob("ledger.db*"):
            path.unlink()
        (tmp_path / "ledger.db").write_bytes(b"not a database")
    before = _state(tmp_path)

    code, refused = _json("locations", *databases)
    code_recent, recent = _json("recent", *databases)

    assert code == EXIT_REFUSED, refused
    assert (refused["reason"], refused["reason_detail"]) == (
        recent["reason"], recent["reason_detail"],
    ) == ("ledger-admission-refused", recent["reason_detail"])
    assert code_recent == EXIT_REFUSED
    assert "locations" not in refused
    assert _texts(refused) == _texts(recent)
    assert _state(tmp_path) == before


# inventory --no-refresh


def test_inventory_listing_reads_the_ledger_without_rescanning(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    code, inventory = _json("inventory", str(target), *databases)
    location_id = str(inventory["location"]["location_id"])
    (target / "new.txt").write_text("not yet recorded", encoding="utf-8")
    before = _state(tmp_path)

    code, listed = _json(
        "inventory", "--location-id", location_id, "--no-refresh", "--limit", "2",
        *databases,
    )

    assert code == EXIT_SUCCESS, listed
    assert listed["command"] == "inventory"
    assert [row["path"] for row in listed["rows"]] == ["a.txt", "Sub"]
    assert listed["recorded_root"] == str(target)
    assert listed["next_after"] == listed["rows"][-1]["row_id"]
    code, rest = _json(
        "inventory", "--location-id", location_id, "--no-refresh",
        "--after", listed["next_after"], *databases,
    )
    assert code == EXIT_SUCCESS
    assert [row["path"] for row in rest["rows"]] == ["Sub\\b.txt", "Sub\\c.txt"]
    assert rest["next_after"] is None
    assert _state(tmp_path) == before

    for arguments, detail in (
        (("inventory", str(target), "--no-refresh"), "no-refresh-needs-location-id"),
        (("inventory", "--location-id", location_id, "--limit", "5"), "listing-needs-no-refresh"),
        (("inventory", "--location-id", location_id, "--no-refresh", "--after", "x"), "listing-cursor"),
    ):
        code, refused = _json(*arguments, *databases)
        assert code == EXIT_USAGE, refused
        assert refused["reason_detail"] == detail
    code, unknown = _json("inventory", "--location-id", "99", "--no-refresh", *databases)
    assert code == EXIT_USAGE and unknown["reason"] == "unknown-location"
    code, bound = _json(
        "inventory", "--location-id", location_id, "--no-refresh", "--limit", "10001",
        *databases,
    )
    assert code == EXIT_USAGE and bound["reason"] == "usage"
    assert _state(tmp_path) == before


def test_a_listing_without_a_ledger_creates_none(tmp_path: Path) -> None:
    for command in (
        ("inventory", "--location-id", "1", "--no-refresh"),
        ("missing", "list", "--location-id", "1"),
        ("missing", "acknowledge", "--location-id", "1", "--all"),
    ):
        code, refused = _json(*command, *_databases(tmp_path))
        assert code == EXIT_USAGE, refused
        assert refused["reason"] == "unknown-location"
    assert list(tmp_path.iterdir()) == []


# missing


def test_missing_list_shows_unacknowledged_rows_and_writes_nothing(tmp_path: Path) -> None:
    _target, location_id, databases = _target_with_missing(tmp_path)
    before = _state(tmp_path)

    code, listed = _json("missing", "list", "--location-id", str(location_id), *databases)

    assert code == EXIT_SUCCESS, listed
    assert listed["command"] == "missing list"
    assert [row["path"] for row in listed["rows"]] == ["Sub\\b.txt", "Sub\\c.txt"]
    assert {row["presence"] for row in listed["rows"]} == {"missing"}
    code, acknowledged = _json(
        "missing", "list", "--location-id", str(location_id), "--acknowledged", *databases,
    )
    assert code == EXIT_SUCCESS and acknowledged["rows"] == []
    assert _state(tmp_path) == before


def test_missing_acknowledge_and_restore_change_visibility_in_a_real_process(
    tmp_path: Path,
) -> None:
    target, location_id, databases = _target_with_missing(tmp_path)
    location = str(location_id)
    files_before = sorted(str(path.relative_to(target)) for path in target.rglob("*"))

    code, acknowledged = _real(
        tmp_path, "missing", "acknowledge", "--location-id", location,
        "--path", "SUB\\B.TXT", "--json", *databases,
    )

    assert code == EXIT_SUCCESS, acknowledged
    assert acknowledged["command"] == "missing acknowledge"
    visibility = acknowledged["visibility"]
    assert acknowledged["visibility_disposition"] == "completed"
    assert (visibility["rows"], visibility["applied"], visibility["noop"]) == (1, 1, 0)
    code, hidden = _json("missing", "list", "--location-id", location, *databases)
    assert [row["path"] for row in hidden["rows"]] == ["Sub\\c.txt"]

    # A folder names every missing row under it, as the desktop's review does.
    code, again = _real(
        tmp_path, "missing", "acknowledge", "--location-id", location, "--path", "Sub",
        "--json", *databases,
    )
    assert code == EXIT_SUCCESS, again
    assert (again["visibility"]["applied"], again["visibility"]["noop"]) == (1, 1)
    code, listed = _json(
        "missing", "list", "--location-id", location, "--acknowledged", *databases,
    )
    assert [row["path"] for row in listed["rows"]] == ["Sub\\b.txt", "Sub\\c.txt"]

    code, restored = _real(
        tmp_path, "missing", "restore", "--location-id", location, "--all", "--json",
        *databases,
    )

    assert code == EXIT_SUCCESS, restored
    assert restored["command"] == "missing restore"
    assert (restored["visibility"]["rows"], restored["visibility"]["applied"]) == (2, 2)
    code, shown = _json("missing", "list", "--location-id", location, *databases)
    assert [row["path"] for row in shown["rows"]] == ["Sub\\b.txt", "Sub\\c.txt"]
    # Restore changes visibility only: no file comes back.
    assert sorted(str(path.relative_to(target)) for path in target.rglob("*")) == files_before


@pytest.mark.parametrize("action", ["acknowledge", "restore"])
def test_a_repeated_missing_change_reports_the_rows_and_writes_nothing(
    tmp_path: Path, action: str,
) -> None:
    # Checkpoint review: each rerun added one receipt per row, and nothing
    # prunes them, so the ledger grew on every no-op rerun.
    _target, location_id, databases = _target_with_missing(tmp_path)
    location = ("--location-id", str(location_id))
    if action == "restore":
        code, first = _json("missing", "acknowledge", *location, "--all", *databases)
        assert code == EXIT_SUCCESS, first
    code, first = _json("missing", action, *location, "--all", *databases)
    assert code == EXIT_SUCCESS and first["visibility"]["applied"] == 2, first
    before = _state(tmp_path)

    for scope in (("--all",), ("--path", "Sub"), ("--path", "SUB\\B.TXT")):
        code, again = _json("missing", action, *location, *scope, *databases)

        assert code == EXIT_SUCCESS, again
        rows = 1 if scope[-1].endswith(".TXT") else 2
        visibility = again["visibility"]
        assert (visibility["rows"], visibility["applied"], visibility["noop"]) == (rows, 0, rows)
        assert _state(tmp_path) == before


def test_missing_changes_refuse_unknown_paths_and_change_nothing(tmp_path: Path) -> None:
    _target, location_id, databases = _target_with_missing(tmp_path)
    location = str(location_id)
    before = _state(tmp_path)

    for action in ("acknowledge", "restore"):
        code, unknown = _json(
            "missing", action, "--location-id", location,
            "--path", "Sub\\b.txt", "--path", "nowhere", *databases,
        )
        assert code == EXIT_USAGE, unknown
        assert (unknown["reason"], unknown["reason_detail"]) == ("input", "unknown-path")
        assert unknown["unmatched_paths"] == ["nowhere"]
        assert f"namisync missing list --location-id {location}" in _texts(unknown)
        assert ("--acknowledged" in _texts(unknown)) == (action == "restore")
        assert f"--database '{tmp_path / 'ledger.db'}'" in _texts(unknown)
        assert f"--history-database '{tmp_path / 'history.db'}'" in _texts(unknown)

    code, unsafe = _json(
        "missing", "acknowledge", "--location-id", location, "--path", "..\\x", *databases,
    )
    assert code == EXIT_USAGE and unsafe["reason_detail"] == "visibility-path"

    code, present = _json(
        "missing", "acknowledge", "--location-id", location, "--path", "a.txt", *databases,
    )
    assert code == EXIT_SUCCESS and present["reason"] == "nothing-to-do"
    assert present["visibility"]["rows"] == 0

    code, scope = _json("missing", "restore", "--location-id", location, *databases)
    assert code == EXIT_USAGE and scope["reason"] == "usage"
    code, other = _json("missing", "acknowledge", "--location-id", "99", "--all", *databases)
    assert code == EXIT_USAGE and other["reason"] == "unknown-location"
    assert _state(tmp_path) == before


def _acknowledged(tmp_path: Path, location_id: int) -> dict[str, bool]:
    """Each missing row's path and whether it is acknowledged, read from the ledger."""

    connection = sqlite3.connect(f"{(tmp_path / 'ledger.db').as_uri()}?mode=ro", uri=True)
    try:
        return {
            path: acknowledged is not None
            for path, acknowledged in connection.execute(
                "SELECT rel_path, acknowledged_at FROM inventory "
                "WHERE location_id = ? AND presence = 'missing'",
                (location_id,),
            )
        }
    finally:
        connection.close()


def _wide_target_with_missing(tmp_path: Path) -> tuple[int, tuple[str, ...]]:
    """A target whose missing rows include siblings that share Sub's name as a prefix."""

    source = tmp_path / "source"
    target = tmp_path / "target"
    for folder in ("Sub", "Sub-old"):
        (source / folder).mkdir(parents=True)
    target.mkdir()
    names = ("a.txt", "Sub.txt", "Sub\\b.txt", "Sub\\c.txt", "Sub-old\\d.txt")
    for name in names:
        (source / name).write_text(name, encoding="utf-8")
    databases = _databases(tmp_path)
    code, planned = _json("sync", str(source), str(target), "--plan-only", *databases)
    assert code == EXIT_SUCCESS, planned
    code, committed = _json(
        "sync", str(source), str(target), "--commit", planned["token"], *databases,
    )
    assert code == EXIT_SUCCESS, committed
    for name in names[1:]:
        (target / name).unlink()
    code, inventory = _json("inventory", str(target), *databases)
    assert code == EXIT_SUCCESS, inventory
    return inventory["location"]["location_id"], databases


@pytest.mark.parametrize("machine", [False, True], ids=["text", "json"])
def test_missing_acknowledge_reads_only_its_scope_above_the_population_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    # Review F1: the location holds more rows than one read may hold, so a
    # whole-location read would end in population-limit; the scope's key
    # range reads only Sub's rows, and Sub.txt and Sub-old\ are not under Sub.
    location_id, databases = _wide_target_with_missing(tmp_path)
    monkeypatch.setattr(repositories, "INVENTORY_POPULATION_ROW_LIMIT", 3)
    before = _acknowledged(tmp_path, location_id)
    assert not any(before.values()) and len(before) == 4

    code, output, errors = _cli(
        "missing", "acknowledge", "--location-id", str(location_id), "--path", "SUB",
        "--path", "Sub\\b.txt", *databases, *(("--json",) if machine else ()),
    )

    if machine:
        result = _result(code, output, errors)
        assert result["visibility"]["rows"] == 2, result
        assert result["visibility"]["applied"] == 2
        text = _texts(result)
    else:
        text = output + errors
    assert code == EXIT_SUCCESS, text
    assert "Acknowledged 2 of 2 missing row(s)" in text
    assert "population" not in text.lower()
    after = _acknowledged(tmp_path, location_id)
    assert after == {**before, "Sub\\b.txt": True, "Sub\\c.txt": True}


def test_missing_all_changes_a_location_above_the_population_limit_in_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    location_id, databases = _wide_target_with_missing(tmp_path)
    monkeypatch.setattr(repositories, "INVENTORY_POPULATION_ROW_LIMIT", 3)
    # raising=False: the page size is new here, and the base has no pages.
    monkeypatch.setattr(runtime, "_MISSING_VISIBILITY_PAGE_ROWS", 1, raising=False)

    code, acknowledged = _json(
        "missing", "acknowledge", "--location-id", str(location_id), "--all", *databases,
    )

    assert code == EXIT_SUCCESS, acknowledged
    assert (acknowledged["visibility"]["rows"], acknowledged["visibility"]["applied"]) == (4, 4)
    assert all(_acknowledged(tmp_path, location_id).values())

    code, restored = _json(
        "missing", "restore", "--location-id", str(location_id), "--all", *databases,
    )
    assert code == EXIT_SUCCESS, restored
    assert restored["visibility"]["applied"] == 4
    assert not any(_acknowledged(tmp_path, location_id).values())


def test_visibility_snapshot_counts_removed_and_reappeared_rows_across_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    location_id, databases = _wide_target_with_missing(tmp_path)
    monkeypatch.setattr(runtime, "_MISSING_VISIBILITY_PAGE_ROWS", 1)
    original = LedgerRecorder.change_inventory_visibility_batch

    def concurrent_change(self, *args):
        # The reader has selected the missing rows but the writer has not started.
        connection = sqlite3.connect(self.path)
        try:
            connection.execute("DELETE FROM inventory WHERE rel_path = 'Sub.txt'")
            connection.execute(
                "UPDATE inventory SET presence = 'present', missing_since = NULL WHERE rel_path = ?",
                (r"Sub\c.txt",),
            )
            connection.commit()
        finally:
            connection.close()
        return original(self, *args)

    monkeypatch.setattr(LedgerRecorder, "change_inventory_visibility_batch", concurrent_change)
    code, result = _json(
        "missing", "acknowledge", "--location-id", str(location_id), "--all", *databases,
    )
    assert code == EXIT_SUCCESS, result
    assert result["visibility"] == {
        "action": "acknowledge", "location_id": location_id, "rows": 4,
        "applied": 2, "stale": 2, "noop": 0, "conflict": 0,
    }
    assert _acknowledged(tmp_path, location_id) == {r"Sub\b.txt": True, r"Sub-old\d.txt": True}


@pytest.mark.parametrize("command", [
    ("inventory", "--no-refresh"), ("missing", "list"),
    ("missing", "acknowledge", "--all"), ("missing", "restore", "--all"),
], ids=["inventory", "list", "acknowledge", "restore"])
def test_a_location_id_beyond_the_ledger_bound_is_an_input_error(
    tmp_path: Path, command: tuple[str, ...],
) -> None:
    # Checkpoint review F1: it was "ledger-unreadable" with a check that finds
    # nothing wrong.
    _source, _target, databases = _synced(tmp_path)
    before = _state(tmp_path)

    code, result = _json(
        *command[:2], "--location-id", str(1 << 53), *command[2:], *databases,
    )

    assert code == EXIT_USAGE, result
    assert result["reason"] == "usage"
    assert "larger than any the ledger records" in _texts(result)
    assert "namisync check" not in _texts(result)
    assert _state(tmp_path) == before


@pytest.mark.parametrize("machine", [False, True], ids=["text", "json"])
def test_an_interrupted_missing_change_points_to_the_rows_not_history(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, machine: bool,
) -> None:
    # Checkpoint review F6: no session runs, so History does not say what changed.
    _target, location_id, databases = _target_with_missing(tmp_path)

    def interrupted(*_args, **_kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr(NamiSyncService, "change_missing_visibility", interrupted)

    code, output, errors = _cli(
        "missing", "restore", "--location-id", str(location_id), "--all", *databases,
        *(("--json",) if machine else ()),
    )

    if machine:
        result = _result(code, output, errors)
        assert result["reason"] == "interrupted"
        text = _texts(result)
    else:
        text = output + errors
    assert code == EXIT_FAILED, text
    assert "Interrupted before missing restore finished." in text
    assert f"namisync missing list --location-id {location_id}" in text
    assert "namisync history" not in text


# history filters


@pytest.mark.parametrize("options", [(), ("--limit", "1"), ("--kind", "sync")])
def test_history_rejects_an_explicit_empty_run(tmp_path: Path, options) -> None:
    databases = _databases(tmp_path)
    code, output, errors = _cli("history", "", *options, *databases)
    assert code == EXIT_USAGE and not output and "run token" in errors
    code, result = _json("history", "", *options, *databases)
    assert (code, result["reason"], result["reason_detail"]) == (EXIT_USAGE, "input", "run-empty")
    assert "runs" not in result and "run" not in result


def test_history_filters_by_kind_and_since_and_pages_by_cursor(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    for _ in range(2):
        assert _json("inventory", str(target), *databases)[0] == EXIT_SUCCESS
    before = _state(tmp_path)

    code, first = _json("history", "--kind", "inventory", "--limit", "1", *databases)

    assert code == EXIT_SUCCESS, first
    assert [run["activity_kind"] for run in first["runs"]] == ["inventory"]
    assert first["filters"] == {"kind": "inventory", "since": None}
    assert first["next_cursor"]
    code, second = _json(
        "history", "--kind", "inventory", "--after", first["next_cursor"], *databases,
    )
    assert code == EXIT_SUCCESS
    assert [run["activity_kind"] for run in second["runs"]] == ["inventory"]
    assert second["runs"][0]["run_token"] != first["runs"][0]["run_token"]
    assert second["next_cursor"] is None

    code, syncs = _json("history", "--kind", "sync", *databases)
    assert [run["activity_kind"] for run in syncs["runs"]] == ["sync"]
    code, future = _json("history", "--since", "2999-01-01T00:00Z", *databases)
    assert code == EXIT_SUCCESS and future["runs"] == []
    assert future["filters"]["since"] == "2999-01-01T00:00:00+00:00"
    code, past = _json("history", "--since", "2000-01-01", *databases)
    assert len(past["runs"]) == 3

    code, cursor = _json("history", "--after", "not-a-cursor", *databases)
    assert code == EXIT_USAGE and cursor["reason_detail"] == "history-cursor"
    code, mixed = _json("history", first["runs"][0]["run_token"], "--kind", "sync", *databases)
    assert code == EXIT_USAGE and mixed["reason_detail"] == "run-with-filters"
    code, kind = _json("history", "--kind", "bogus", *databases)
    assert code == EXIT_USAGE and kind["reason"] == "usage"
    assert _state(tmp_path) == before


def test_history_lists_item_less_purge_and_forget_runs_by_kind(tmp_path: Path) -> None:
    from datetime import UTC, datetime

    from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, StateChanged
    from namisync.core.session import (
        OperationResult, PhaseResult, PhaseStatus, SessionId, SessionRecord, SessionState,
    )
    from _db_fixtures import FakeClock, stored_ledger_instance
    from namisync.db.history import HistoryContext, HistoryStore

    _source, target, databases = _synced(tmp_path)
    code, inventory = _json("inventory", str(target), *databases)
    location = str(inventory["location"]["location_id"])
    now = datetime(2026, 12, 19, tzinfo=UTC)
    instance = stored_ledger_instance(tmp_path / "ledger.db")
    tokens = {}
    with HistoryStore(tmp_path / "history.db", clock=FakeClock()) as store:
        for number, (kind, count, finish) in enumerate(
                (("purge", 40, True), ("forget", 7, True), ("forget", 0, False)), start=1):
            token = f"{number}" * 32
            tokens[(kind, finish)] = token
            record = SessionRecord(SessionId(token[::-1]), kind, SessionState.PENDING, (),
                                   b"payload", True, 1, now)
            observer = store.observer(record, HistoryContext(
                token, "host", activity_kind=kind, subject_kind="location",
                subject_id=location, ledger_instance_id=instance))
            if finish:
                observer.finalize(OperationResult(SessionState.COMPLETED, phases=(
                    PhaseResult(kind, PhaseStatus.COMPLETED, count, count, 0, 0),)))
            else:
                observer.on_event(Envelope(record.session_id, 1, now, CORE_EVENT_SCHEMA_VERSION,
                                           StateChanged(SessionState.RUNNING)))
                observer.flush()

    code, purged = _json("history", "--kind", "purge", *databases)
    assert code == EXIT_SUCCESS, purged
    assert [run["run_token"] for run in purged["runs"]] == [tokens[("purge", True)]]
    code, forgot = _json("history", "--kind", "forget", *databases)
    assert code == EXIT_SUCCESS, forgot
    assert {run["run_token"]: run["completion_status"] for run in forgot["runs"]} == {
        tokens[("forget", True)]: "finalized", tokens[("forget", False)]: "incomplete"}
    code, detail = _json("history", tokens[("forget", True)], *databases)
    assert code == EXIT_SUCCESS, detail
    code, text, errors = _cli("history", tokens[("forget", False)], *databases)
    assert code == EXIT_SUCCESS and "Activity: forget" in text, (text, errors)

def test_history_shows_one_runs_note_and_the_listing_does_not(tmp_path: Path) -> None:
    _source, _target, databases = _synced(tmp_path)
    ledger, history = tmp_path / "ledger.db", tmp_path / "history.db"
    code, listing = _json("history", *databases)
    run = listing["runs"][0]
    assert code == EXIT_SUCCESS and run["note"] is None
    token = run["run_token"]
    assert "Note:" not in _cli("history", token, *databases)[1]

    note = "before the move [draft] \u202e 数据"
    with NamiSyncService(ledger, history) as service:
        assert service.save_history_note(token, None, note).state == "saved"

    code, detail, errors = _cli("history", token, *databases)
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert "\nNote: before the move [[draft] [U+202E] 数据\n" in detail
    code, text, errors = _cli("history", *databases)
    assert (code, errors) == (EXIT_SUCCESS, "") and token in text
    assert "before the move" not in text
    # --json carries the text exactly, in the listing's summaries too.
    assert _json("history", token, *databases)[1]["run"]["note"] == note
    assert _json("history", *databases)[1]["runs"][0]["note"] == note

    # Text no save could store is still escaped.
    with sqlite3.connect(history) as connection:
        connection.execute("UPDATE history_notes SET note = 'a' || char(27) || '[2Jb' || char(10) || 'Run: x'")
    connection.close()
    code, detail, errors = _cli("history", token, *databases)
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert "\nNote: a[U+001B][[2Jb[U+000A]Run: x\n" in detail
