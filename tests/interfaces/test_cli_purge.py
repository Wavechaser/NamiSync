"""M2-B3a O4: namisync purge, its refusals, and what it does to later plans."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest

from namisync.db.connections import connect_ledger_reader
from namisync.interfaces.cli import (
    EXIT_DEGRADED,
    EXIT_REFUSED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    main,
)
import namisync.workflows.runtime as runtime_module
from namisync.interfaces.service import ForgetRefusal, NamiSyncService, PurgeRefused
from namisync.workflows import LocationCandidate

from _child_process import Child, WAIT_SECONDS
from _maintenance_children import HOLD


_REPOSITORY = Path(__file__).parents[2]
_TABLES = ("locations", "mappings", "inventory", "mapping_correspondence", "runs")
# What the purge removes and what that can cost; nothing about target files now.
PAIRED_WARNING = (
    "1 of these rows still has recorded file correspondence as the source side of a sync, "
    "and purging removes it. NamiSync uses it to recognize renames: without it, a later sync "
    "may copy a renamed file under its new name instead of moving the old target file."
)


@pytest.fixture(autouse=True)
def _no_default_pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A command that missed --database must not reach the user's own files.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))


class _NoInput(io.StringIO):
    def readline(self, *args) -> str:
        raise AssertionError("the command read standard input")


def _cli(*arguments: str, stdin: io.StringIO | None = None) -> tuple[int, str, str]:
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(list(arguments), stdin=stdin or _NoInput(), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue()


def _json(*arguments: str) -> tuple[int, dict]:
    code, output, errors = _cli(*arguments, "--json")
    result = json.loads(output)
    assert result["exit_code"] == code, (output, errors)
    return code, result


def _environment(tmp_path: Path) -> dict[str, str]:
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(_REPOSITORY)
    environment["LOCALAPPDATA"] = str(tmp_path / "appdata")
    return environment


def _real(tmp_path: Path, *arguments: str) -> tuple[int, dict]:
    """One real ``namisync`` process outside the repository, with --json."""

    completed = subprocess.run(
        [sys.executable, "-m", "namisync", *arguments, "--json"],
        cwd=tmp_path, env=_environment(tmp_path), stdin=subprocess.DEVNULL,
        capture_output=True, check=False, timeout=60,
    )
    result = json.loads(completed.stdout.decode("ascii"))
    assert result["exit_code"] == completed.returncode
    return completed.returncode, result


def _databases(tmp_path: Path) -> tuple[str, ...]:
    return ("--database", str(tmp_path / "ledger.db"),
            "--history-database", str(tmp_path / "history.db"))


def _texts(result: dict) -> str:
    return "\n".join(message["text"] for message in result["messages"])


def _sync(source: Path, target: Path, databases: tuple[str, ...], policy: str = "trash") -> dict:
    """Plan and execute one sync; the reviewed plan's operation counts."""

    code, planned = _json("sync", str(source), str(target), "--deletion-policy", policy,
                          "--plan-only", *databases)
    assert code == EXIT_SUCCESS, planned
    code, committed = _json("sync", str(source), str(target), "--deletion-policy", policy,
                            "--commit", planned["token"], *databases)
    assert code == EXIT_SUCCESS, committed
    return planned["review"]


def _synced(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    source, target = tmp_path / "source", tmp_path / "target"
    (source / "Sub").mkdir(parents=True)
    target.mkdir()
    for name, text in (("a.txt", "alpha"), ("Sub/b.txt", "beta"), ("Sub/c.txt", "gamma")):
        (source / name).write_text(text, encoding="utf-8")
    databases = _databases(tmp_path)
    _sync(source, target, databases)
    return source, target, databases


def _scan(root: Path, databases: tuple[str, ...]) -> int:
    """Inventory ``root`` (marking what went missing) and return its location id."""

    code, inventory = _json("inventory", str(root), *databases)
    assert code == EXIT_SUCCESS, inventory
    return inventory["location"]["location_id"]


def _acknowledge(location: int, databases: tuple[str, ...], *paths: str) -> None:
    scope = [item for path in paths for item in ("--path", path)] or ["--all"]
    code, changed = _json("missing", "acknowledge", "--location-id", str(location), *scope, *databases)
    assert code == EXIT_SUCCESS, changed


def _purge(location: int, databases: tuple[str, ...]) -> dict:
    code, reviewed = _json("purge", "--location-id", str(location), "--review-only", *databases)
    assert code == EXIT_SUCCESS, reviewed
    code, purged = _json("purge", "--location-id", str(location), "--commit",
                         reviewed["review"]["token"], *databases)
    assert code == EXIT_SUCCESS, purged
    return purged["purge"]


def _dump(tmp_path: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(tmp_path / "ledger.db")) as c:
        return {table: [tuple(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in _TABLES}


def _foreign_keys_hold(tmp_path: Path) -> bool:
    with closing(sqlite3.connect(tmp_path / "ledger.db")) as c:
        return c.execute("PRAGMA foreign_key_check").fetchall() == []


def _tree(root: Path) -> dict[str, bytes]:
    """Every file under ``root``, a run's trash folder named only by its contents."""

    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            parts = path.relative_to(root).parts
            if parts[0].upper() == ".SYNCTRASH":
                parts = (".synctrash",) + parts[2:]
            files["/".join(parts)] = path.read_bytes()
    return files


def _purge_runs(tmp_path: Path) -> list:
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        return [run for run in service.list_history_page(50).runs if run.activity_kind == "purge"]


def test_purge_reviews_prompts_and_commits(tmp_path: Path) -> None:
    source, target, databases = _synced(tmp_path)
    (source / "a.txt").unlink()
    (source / "Sub" / "c.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases, "a.txt")
    before = _dump(tmp_path)
    trees = _tree(source), _tree(target)
    an_id = str(location)

    code, review, errors = _cli("purge", "--location-id", an_id, *databases, stdin=io.StringIO("\n"))
    assert (code, errors) == (EXIT_SUCCESS, "")
    lines = review.splitlines()
    assert lines[0].startswith(f"Purge location {an_id}: {source}  [volume ")
    assert lines[1:] == [
        "  Removes from the ledger the 1 row(s) Inventory shows as acknowledged missing, "
        "and their 1 file correspondence(s).",
        "  The location, its other rows and its sync pairings stay. No file is touched.",
        f"  Warning: {PAIRED_WARNING}",
        "Type 'purge' to remove these 1 row(s) from the ledger, or press Enter to keep them: "
        f"Rows of location {an_id} kept; nothing was deleted.",
    ]

    # --json never reads standard input: it needs --review-only or --commit.
    code, usage = _json("purge", "--location-id", an_id, *databases)
    assert (code, usage["reason"], usage["reason_detail"]) == (
        EXIT_USAGE, "usage", "json-needs-review-only-or-commit")
    code, unreadable = _json("purge", "--location-id", an_id, "--commit", "not-a-token", *databases)
    assert (code, unreadable["reason_detail"]) == (EXIT_USAGE, "purge-token-unreadable")
    assert "not-a-token" not in json.dumps(unreadable)
    code, wrong = _json("purge", "--location-id", an_id, "--commit", "0" * 32, *databases)
    assert (code, wrong["reason"], wrong["reason_detail"]) == (EXIT_REFUSED, "purge-refused", "changed")
    assert "Nothing was deleted." in _texts(wrong)
    code, unknown = _json("purge", "--location-id", "999", "--review-only", *databases)
    assert (code, unknown["reason"]) == (EXIT_USAGE, "unknown-location")
    assert _dump(tmp_path) == before

    code, reviewed = _json("purge", "--location-id", an_id, "--review-only", *databases)
    shown = reviewed["review"]
    assert (shown["rows"], shown["correspondence_pairs"], shown["source_paired_rows"],
            shown["history_problem"]) == (1, 1, 1, None)
    assert shown["paired_warning"] == PAIRED_WARNING
    assert f"Purge token: {shown['token']}" in _texts(reviewed)
    assert _dump(tmp_path) == before

    code, purged, errors = _cli("purge", "--location-id", an_id, *databases,
                                stdin=io.StringIO("purge\n"))
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert f"Purged 1 row(s) from location {an_id}: {source}." in purged
    after = _dump(tmp_path)
    [gone] = [row for row in before["inventory"] if row[1] == location and row[2] == "a.txt"]
    assert after["inventory"] == [row for row in before["inventory"] if row != gone]
    assert after["mapping_correspondence"] == [
        row for row in before["mapping_correspondence"] if row[1] != gone[0]]
    assert len(after["mapping_correspondence"]) == 2, "the other pairs stay"
    for table in ("locations", "mappings", "runs"):
        assert after[table] == before[table], table
    assert _foreign_keys_hold(tmp_path)
    assert (_tree(source), _tree(target)) == trees, "no file is touched"

    # Nothing left to purge: said, no prompt, nothing deleted or recorded;
    # a token of that empty review commits as a no-op.
    code, nothing, errors = _cli("purge", "--location-id", an_id, *databases)
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert ("  Inventory shows no acknowledged-missing row here; there is nothing to purge."
            in nothing)
    assert f"Nothing to purge in location {an_id}; nothing was deleted." in nothing
    code, empty = _json("purge", "--location-id", an_id, "--review-only", *databases)
    code, noop = _json("purge", "--location-id", an_id, "--commit", empty["review"]["token"], *databases)
    assert (code, noop["reason"]) == (EXIT_SUCCESS, "nothing-to-do")
    code, stale = _json("purge", "--location-id", an_id, "--commit", shown["token"], *databases)
    assert (code, stale["reason_detail"]) == (EXIT_REFUSED, "changed")
    assert _dump(tmp_path) == after
    assert [run.headline for run in _purge_runs(tmp_path)] == ["refused", "success", "refused"]


def test_history_shows_the_purge(tmp_path: Path) -> None:
    source, _target, databases = _synced(tmp_path)
    (source / "a.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases)
    run = _purge(location, databases)["history_run"]

    code, listing, errors = _cli("history", *databases)
    assert code == EXIT_SUCCESS, errors
    purge_line = next(line for line in listing.splitlines() if line.startswith(run))
    assert "  purge  success  " in purge_line
    code, detail, _errors = _cli("history", run, *databases)
    assert "Phase purge: status=completed; items=1/1;" in detail
    # A purge shows the path it recorded, also for a location still held.
    assert f"location={location}  (recorded at {source})" in purge_line
    assert f"Subject: location={location}  (recorded at {source})" in detail
    code, kinds = _json("history", "--kind", "purge", *databases)
    assert [item["run_token"] for item in kinds["runs"]] == [run]


def _acknowledged_source(tmp_path: Path) -> tuple[Path, tuple[str, ...], int]:
    source, _target, databases = _synced(tmp_path)
    (source / "a.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases)
    return source, databases, location


def test_a_restore_between_review_and_commit_refuses(tmp_path: Path) -> None:
    _source, databases, location = _acknowledged_source(tmp_path)
    code, backup = _real(tmp_path, "backup", *databases)
    assert code == EXIT_SUCCESS, backup
    ledger_backup = next(item["path"] for item in backup["backups"] if item["role"] == "ledger")
    code, reviewed = _real(tmp_path, "purge", "--location-id", str(location), "--review-only", *databases)
    assert code == EXIT_SUCCESS and reviewed["review"]["rows"] == 1, reviewed
    code, restored = _real(tmp_path, "restore", "ledger", ledger_backup, *databases)
    assert code == EXIT_SUCCESS, restored
    before = _dump(tmp_path)

    code, refused = _real(tmp_path, "purge", "--location-id", str(location), "--commit",
                          reviewed["review"]["token"], *databases)

    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, "purge-refused", "changed")
    assert "the ledger was restored or replaced" in _texts(refused)
    assert _dump(tmp_path) == before
    code, fresh = _real(tmp_path, "purge", "--location-id", str(location), "--review-only", *databases)
    assert fresh["review"]["token"] != reviewed["review"]["token"]
    code, purged = _real(tmp_path, "purge", "--location-id", str(location), "--commit",
                         fresh["review"]["token"], *databases)
    assert code == EXIT_SUCCESS, purged


def test_purge_refuses_while_another_process_holds_the_ledger(tmp_path: Path) -> None:
    _source, databases, location = _acknowledged_source(tmp_path)
    code, reviewed = _json("purge", "--location-id", str(location), "--review-only", *databases)
    before = _dump(tmp_path)
    child = Child(HOLD, "recorder", str(tmp_path / "ledger.db"), str(tmp_path / "history.db"))
    try:
        assert child.read() == "held"
        code, refused = _json("purge", "--location-id", str(location), "--commit",
                              reviewed["review"]["token"], *databases)
        after = _dump(tmp_path)
    finally:
        child.kill()
    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, "purge-refused", "ledger-in-use")
    assert "Purge refused: Other NamiSync work is using the ledger" in _texts(refused)
    assert after == before


_KILLED_INSIDE = r"""
import sys, time
import namisync.db.contracts as contracts

original = contracts.DatabaseConnectionOwner.open_writer


def open_writer(self, path, *args, **kwargs):
    connection = original(self, path, *args, **kwargs)

    def trace(statement):
        # Inside the transaction, after the digest matched.
        if statement.lstrip().startswith("DELETE FROM inventory"):
            print("inside", flush=True)
            time.sleep(120)

    connection.set_trace_callback(trace)
    return connection


contracts.DatabaseConnectionOwner.open_writer = open_writer
from namisync.interfaces.cli import main
sys.exit(main(sys.argv[1:]))
"""


def test_a_kill_inside_the_transaction_leaves_the_whole_ledger(tmp_path: Path) -> None:
    _source, databases, location = _acknowledged_source(tmp_path)
    code, reviewed = _real(tmp_path, "purge", "--location-id", str(location), "--review-only", *databases)
    token = reviewed["review"]["token"]
    before = _dump(tmp_path)
    process = subprocess.Popen(
        [sys.executable, "-c", _KILLED_INSIDE, "purge", "--location-id", str(location),
         "--commit", token, *databases],
        cwd=tmp_path, env=_environment(tmp_path), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        lines = []
        while (line := process.stdout.readline()) and line.strip() != "inside":
            lines.append(line)
        assert line.strip() == "inside", (lines, process.stderr.read())
    finally:
        process.kill()
        process.wait(WAIT_SECONDS)

    code, fresh = _real(tmp_path, "purge", "--location-id", str(location), "--review-only", *databases)
    assert (code, fresh["review"]["token"]) == (EXIT_SUCCESS, token)
    assert _dump(tmp_path) == before
    assert _foreign_keys_hold(tmp_path)
    [killed] = _purge_runs(tmp_path)
    assert killed.completion_status == "incomplete"
    code, purged = _real(tmp_path, "purge", "--location-id", str(location), "--commit", token, *databases)
    assert code == EXIT_SUCCESS, purged
    assert purged["purge"]["rows"] == 1


def test_history_that_cannot_record_is_a_warning_not_a_block(tmp_path: Path) -> None:
    from namisync.db.claims import acquire_database_claim

    _source, databases, location = _acknowledged_source(tmp_path)
    held = acquire_database_claim(tmp_path / "history.db", exclusive=True)
    try:
        code, review, errors = _cli("purge", "--location-id", str(location), *databases,
                                    stdin=io.StringIO("purge\n"))
    finally:
        held.release()
    assert code == EXIT_DEGRADED, (review, errors)
    assert ("  Warning: History cannot record this purge now (database maintenance holds "
            "History); it still proceeds if you confirm, and History will not list it.") in review
    assert f"Purged 1 row(s) from location {location}; History did not record it." in review
    assert "The purge stands." in errors
    assert _purge_runs(tmp_path) == []


def test_the_desktop_refuses_to_purge_a_location_its_tasks_use(tmp_path: Path) -> None:
    source, target, databases = _synced(tmp_path)
    (source / "a.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        shell = service.create_task_shell("c" * 32, lambda _task_id: None)
        started = service.start_task_setup_plan(
            shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
            service.read_setup_options(), command_id="d" * 32,
            signature=("start-plan", shell.task_id), delivery_factory=lambda _task: (lambda _u: None),
        )
        assert service.wait(started.start.session_id).state == "completed"
        before = _dump(tmp_path)
        review = service.review_purge(location)
        with pytest.raises(PurgeRefused) as refused:
            service.commit_purge(location, review.token)
        assert refused.value.refusal is ForgetRefusal.TASKS
        assert [(task.task_id, task.kind) for task in refused.value.tasks] == [(shell.task_id, "plan")]
        assert str(refused.value) == (
            f"1 open task(s) in this window use location {location}. Close them, then purge again.")
        assert _dump(tmp_path) == before


def test_no_plan_starts_in_this_window_while_a_purge_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, _target, databases = _synced(tmp_path)
    (source / "a.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    refused: list[BaseException] = []
    commit = runtime_module.commit_location_purge

    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        def starting_a_plan_inside(*args, **kwargs):
            try:
                service.start_plan(str(source), str(elsewhere))
            except Exception as error:
                refused.append(error)
            return commit(*args, **kwargs)

        monkeypatch.setattr(runtime_module, "commit_location_purge", starting_a_plan_inside)
        result = service.commit_purge(location, service.review_purge(location).token)
        assert (result.history.state, result.rows) == ("recorded", 1)
        assert [str(error) for error in refused] == [
            "A location's acknowledged-missing rows are being purged in this window. "
            "Plan again when it finishes."]
        monkeypatch.setattr(runtime_module, "commit_location_purge", commit)
        plan = service.start_plan(str(source), str(elsewhere))
        service.observe(plan.session_id, lambda _update: None)
        try:
            assert service.wait(plan.session_id).state == "completed"
        finally:
            service.unsubscribe(plan.session_id)


# --- what purge does to later plans (the planner assumption, B3a) -------------


def _later_plan(tmp_path: Path, change, side: str, purge: bool) -> tuple[dict, list, dict, dict]:
    """Sync, change, scan and acknowledge one side, purge it or not, then plan
    and execute again: the plan's counts, its destructive operations, and the
    source and target trees afterwards."""

    source, target, databases = _synced(tmp_path)
    change(source, target)
    location = _scan(source if side == "source" else target, databases)
    _acknowledge(location, databases)
    if purge:
        assert _purge(location, databases)["correspondence_pairs"] == 1
    review = _sync(source, target, databases)
    counts = {kind: value["count"] for kind, value in review["operations_by_kind"].items()}
    destructive = [(item["kind"], item["target_path"]) for item in review["destructive"]["operations"]]
    assert _foreign_keys_hold(tmp_path)
    return counts, destructive, _tree(source), _tree(target)


def _delete_source(source: Path, _target: Path) -> None:
    (source / "Sub" / "c.txt").unlink()


def _delete_target(_source: Path, target: Path) -> None:
    (target / "a.txt").unlink()


def _rename_target(_source: Path, target: Path) -> None:
    (target / "Sub" / "b.txt").rename(target / "Sub" / "b2.txt")


def _rename_source(source: Path, _target: Path) -> None:
    (source / "Sub" / "b.txt").rename(source / "Sub" / "b2.txt")


@pytest.mark.parametrize(("change", "side"), [
    (_delete_source, "source"), (_delete_target, "target"), (_rename_target, "target"),
])
def test_purge_does_not_change_a_later_plan(tmp_path: Path, change, side: str) -> None:
    kept = _later_plan(tmp_path / "kept", change, side, purge=False)
    purged = _later_plan(tmp_path / "purged", change, side, purge=True)
    assert purged == kept


def test_purging_a_renamed_files_old_row_turns_its_move_into_copy_and_trash(tmp_path: Path) -> None:
    # User decision (accept and warn): purge removes the rename evidence, and
    # the review's warning says so.
    kept = _later_plan(tmp_path / "kept", _rename_source, "source", purge=False)
    purged = _later_plan(tmp_path / "purged", _rename_source, "source", purge=True)
    assert kept[:2] == ({"move": 1, "noop": 2}, [])
    assert purged[:2] == ({"copy": 1, "noop": 2, "trash": 1}, [("trash", "Sub\\b.txt")])
    source_tree, target_tree = purged[2:]
    assert source_tree == kept[2] == {"a.txt": b"alpha", "Sub/b2.txt": b"beta", "Sub/c.txt": b"gamma"}
    # The final tree is unchanged; the old target file is recoverable from the trash.
    assert {path: data for path, data in target_tree.items()
            if not path.startswith(".synctrash/")} == kept[3] == source_tree
    assert {path: data for path, data in target_tree.items()
            if path.startswith(".synctrash/")} == {".synctrash/Sub/b.txt": b"beta"}


def _ambiguous_rename(tmp_path: Path, *, purge: bool, edit: bool) -> tuple[dict, dict, dict]:
    """Two pairings that share one source identity, then a rename of it.

    Under the additive policy, a rename whose move is refused (the old target
    file has a second link) is copied, and the old target file stays, so
    pairs a and b both carry the file's identity. Renamed again (and, with
    ``edit``, changed), the planner sees two candidates and copies. Purging the
    acknowledged old row a leaves pair b alone.
    """

    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir(parents=True)
    target.mkdir()
    databases = _databases(tmp_path)
    (source / "a.txt").write_text("alpha", encoding="utf-8")
    _sync(source, target, databases, "additive")
    link = tmp_path / "second-link.txt"
    os.link(target / "a.txt", link)
    (source / "a.txt").rename(source / "b.txt")
    assert {k: v["count"] for k, v in _sync(source, target, databases, "additive")[
        "operations_by_kind"].items()} == {"copy": 1}
    link.unlink()
    (source / "b.txt").rename(source / "c.txt")
    if edit:
        with open(source / "c.txt", "a", encoding="utf-8") as file:
            file.write(", edited")
    location = _scan(source, databases)
    _acknowledge(location, databases, "a.txt")
    if purge:
        assert _purge(location, databases)["rows"] == 1
    before = _tree(target)
    review = _sync(source, target, databases, "additive")
    assert _foreign_keys_hold(tmp_path)
    counts = {kind: value["count"] for kind, value in review["operations_by_kind"].items()}
    assert before == {"a.txt": b"alpha", "b.txt": b"alpha"}
    return counts, _tree(source), _tree(target)


@pytest.mark.parametrize("edit", [False, True], ids=["move", "move-update"])
def test_purging_one_of_two_ambiguous_pairs_lets_the_other_move(tmp_path: Path, edit: bool) -> None:
    # User decision: purge may remove historical correspondence ambiguity;
    # the planner still checks the current scans' ambiguity.
    kept = _ambiguous_rename(tmp_path / "kept", purge=False, edit=edit)
    purged = _ambiguous_rename(tmp_path / "purged", purge=True, edit=edit)
    current = b"alpha, edited" if edit else b"alpha"
    assert kept[1] == purged[1] == {"c.txt": current}
    # Without the purge: two candidates, so a copy; every target file stays.
    assert kept[0] == {"copy": 1}
    assert kept[2] == {"a.txt": b"alpha", "b.txt": b"alpha", "c.txt": current}
    # With it: the remaining pair's own target file moves, ending equal to the
    # current source file; a.txt is untouched, and a move-update keeps the
    # replaced content in the trash, as any update does.
    assert purged[0] == ({"move_update": 1} if edit else {"move": 1})
    expected = {"a.txt": b"alpha", "c.txt": current}
    if edit:
        expected[".synctrash/b.txt"] = b"alpha"
    assert purged[2] == expected


def test_the_warning_counts_rows_not_their_correspondence(tmp_path: Path) -> None:
    source, _target, databases = _synced(tmp_path)
    second = tmp_path / "second"
    second.mkdir()
    _sync(source, second, databases)  # the same source row, in a second pair
    (source / "a.txt").unlink()
    location = _scan(source, databases)
    _acknowledge(location, databases)
    code, reviewed = _json("purge", "--location-id", str(location), "--review-only", *databases)
    shown = reviewed["review"]
    assert (code, shown["rows"], shown["correspondence_pairs"], shown["source_paired_rows"]) == (
        EXIT_SUCCESS, 1, 2, 1)
    assert shown["paired_warning"] == PAIRED_WARNING
