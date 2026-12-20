"""M2-B3a O3: namisync forget, its refusals, and a plan reviewed before a forget."""

from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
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
from namisync.interfaces.service import ForgetRefusal, ForgetRefused, NamiSyncService
from namisync.interfaces.task_port import TaskTerminalDelivery
from namisync.workflows import LocationCandidate
from namisync.workflows.runtime import LocalWorkflowRuntime

from _child_process import Child, WAIT_SECONDS
from _maintenance_children import HOLD


_REPOSITORY = Path(__file__).parents[2]
_TABLES = ("locations", "mappings", "inventory", "mapping_correspondence", "runs")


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


def _synced(tmp_path: Path) -> tuple[Path, Path, tuple[str, ...]]:
    source, target = tmp_path / "source", tmp_path / "target"
    (source / "Sub").mkdir(parents=True)
    target.mkdir()
    for name, text in (("a.txt", "alpha"), ("Sub/b.txt", "beta"), ("Sub/c.txt", "gamma")):
        (source / name).write_text(text, encoding="utf-8")
    databases = _databases(tmp_path)
    code, planned = _json("sync", str(source), str(target), "--plan-only", *databases)
    assert code == EXIT_SUCCESS, planned
    code, committed = _json("sync", str(source), str(target), "--commit", planned["token"], *databases)
    assert code == EXIT_SUCCESS, committed
    return source, target, databases


def _target_id(target: Path, databases: tuple[str, ...]) -> int:
    code, inventory = _json("inventory", str(target), *databases)
    assert code == EXIT_SUCCESS, inventory
    return inventory["location"]["location_id"]


def _dump(tmp_path: Path) -> dict[str, list[tuple]]:
    with closing(connect_ledger_reader(tmp_path / "ledger.db")) as c:
        return {table: [tuple(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in _TABLES}


def _settle(service: NamiSyncService, session_id: str):
    service.observe(session_id, lambda _update: None)
    try:
        return service.wait(session_id)
    finally:
        service.unsubscribe(session_id)


def _trash(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.relative_to(root).parts[0].upper() == ".SYNCTRASH"
    }


def _tree(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.relative_to(root).parts[0].upper() != ".SYNCTRASH"
    }


def test_forget_reviews_prompts_and_commits(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))

    code, review, errors = _cli("forget", "--location-id", location, *databases,
                                stdin=io.StringIO("\n"))
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert review.splitlines()[:5] == [
        f"Forget location {location}: {target}  [volume {review.split('[volume ')[1].split(']')[0]}]",
        "  Removes from the ledger 4 inventory row(s), 1 sync pairing(s) using it, and "
        "their 3 file correspondence(s).",
        "  1 recorded run(s) keep their other side, with this location cleared.",
        "  No file is touched, here or on the other side of a pairing.",
        f"Type 'forget' to remove location {location} from the ledger, or press Enter to keep "
        f"it: Location {location} kept; nothing was deleted.",
    ]
    before = _dump(tmp_path)
    tree = _tree(target)

    # --json never reads standard input: it needs --review-only or --commit.
    code, usage = _json("forget", "--location-id", location, *databases)
    assert (code, usage["reason"], usage["reason_detail"]) == (
        EXIT_USAGE, "usage", "json-needs-review-only-or-commit")
    code, unreadable = _json("forget", "--location-id", location, "--commit", "not-a-token", *databases)
    assert (code, unreadable["reason_detail"]) == (EXIT_USAGE, "forget-token-unreadable")
    assert "not-a-token" not in json.dumps(unreadable)
    code, wrong = _json("forget", "--location-id", location, "--commit", "0" * 32, *databases)
    assert (code, wrong["reason"], wrong["reason_detail"]) == (EXIT_REFUSED, "forget-refused", "changed")
    assert "Nothing was deleted." in _texts(wrong)
    code, unknown = _json("forget", "--location-id", "999", "--review-only", *databases)
    assert (code, unknown["reason"]) == (EXIT_USAGE, "unknown-location")
    assert _dump(tmp_path) == before

    code, reviewed = _json("forget", "--location-id", location, "--review-only", *databases)
    assert code == EXIT_SUCCESS
    shown = reviewed["review"]
    assert (shown["inventory_rows"], shown["mappings"], shown["correspondence_pairs"],
            shown["run_rows"], shown["history_problem"]) == (4, 1, 3, 1, None)
    assert f"Forget token: {shown['token']}" in _texts(reviewed)
    assert _dump(tmp_path) == before

    code, forgot, errors = _cli("forget", "--location-id", location, *databases,
                                stdin=io.StringIO("forget\n"))
    assert (code, errors) == (EXIT_SUCCESS, "")
    assert f"Forgot location {location} (4 row(s)): {target}." in forgot
    after = _dump(tmp_path)
    assert [row[0] for row in after["locations"]] == [1]
    assert after["inventory"] == [row for row in before["inventory"] if str(row[1]) != location]
    assert after["mappings"] == after["mapping_correspondence"] == []
    assert _tree(target) == tree, "no file is touched"
    code, again = _json("forget", "--location-id", location, "--commit", shown["token"], *databases)
    assert (code, again["reason"]) == (EXIT_USAGE, "unknown-location")


def test_history_shows_the_forgotten_location_and_the_forget(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))
    # An inventory by ledger id records that id as its subject (by path, a volume key).
    code, _rescanned = _json("inventory", "--location-id", location, *databases)
    assert code == EXIT_SUCCESS
    code, reviewed = _json("forget", "--location-id", location, "--review-only", *databases)
    code, forgot = _json("forget", "--location-id", location, "--commit",
                         reviewed["review"]["token"], *databases)
    assert code == EXIT_SUCCESS, forgot
    run = forgot["forget"]["history_run"]

    code, listing, errors = _cli("history", *databases)
    assert code == EXIT_SUCCESS, errors
    lines = listing.splitlines()
    # The inventory's location is forgotten; the forget shows the path it recorded.
    assert sum(f"location={location}  (forgotten, was {target})" in line for line in lines) == 1, lines
    forget_line = next(line for line in lines if line.startswith(run))
    assert "  forget  success  " in forget_line
    assert f"location={location}  (recorded at {target})" in forget_line
    code, detail, _errors = _cli("history", run, *databases)
    assert f"Subject: location={location}  (recorded at {target})" in detail
    assert "\nForget: " not in detail, "a finished forget has no verdict to add"
    assert "Phase forget: status=completed; items=4/4;" in detail


def test_a_restore_between_review_and_commit_refuses(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))
    code, backup = _real(tmp_path, "backup", *databases)
    assert code == EXIT_SUCCESS, backup
    ledger_backup = next(item["path"] for item in backup["backups"] if item["role"] == "ledger")
    code, reviewed = _real(tmp_path, "forget", "--location-id", location, "--review-only", *databases)
    assert code == EXIT_SUCCESS, reviewed
    code, restored = _real(tmp_path, "restore", "ledger", ledger_backup, *databases)
    assert code == EXIT_SUCCESS, restored
    before = _dump(tmp_path)
    assert any(str(row[0]) == location for row in before["locations"]), "the restore kept it"

    code, refused = _real(tmp_path, "forget", "--location-id", location, "--commit",
                          reviewed["review"]["token"], *databases)

    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, "forget-refused", "changed")
    assert "the ledger was restored or replaced" in _texts(refused)
    assert _dump(tmp_path) == before
    # A fresh review of the restored ledger commits.
    code, fresh = _real(tmp_path, "forget", "--location-id", location, "--review-only", *databases)
    assert fresh["review"]["token"] != reviewed["review"]["token"]
    code, forgot = _real(tmp_path, "forget", "--location-id", location, "--commit",
                         fresh["review"]["token"], *databases)
    assert code == EXIT_SUCCESS, forgot


def test_forget_refuses_while_another_process_holds_the_ledger(tmp_path: Path) -> None:
    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))
    code, reviewed = _json("forget", "--location-id", location, "--review-only", *databases)
    before = _dump(tmp_path)
    child = Child(HOLD, "recorder", str(tmp_path / "ledger.db"), str(tmp_path / "history.db"))
    try:
        assert child.read() == "held"
        code, refused = _json("forget", "--location-id", location, "--commit",
                              reviewed["review"]["token"], *databases)
        # Read while the holder lives: after a kill this process's next
        # read-only open may meet the holder's WAL unrecovered.
        after = _dump(tmp_path)
    finally:
        child.kill()
    assert (code, refused["reason"], refused["reason_detail"]) == (
        EXIT_REFUSED, "forget-refused", "ledger-in-use")
    assert "Forget refused: Other NamiSync work is using the ledger" in _texts(refused)
    assert after == before


_KILLED_INSIDE = r"""
import sys, time
import namisync.db.contracts as contracts

original = contracts.DatabaseConnectionOwner.open_writer


def open_writer(self, path, *args, **kwargs):
    connection = original(self, path, *args, **kwargs)

    def trace(statement):
        # Runs, pairings and pairs are already changed in the open transaction.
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
    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))
    code, reviewed = _real(tmp_path, "forget", "--location-id", location, "--review-only", *databases)
    token = reviewed["review"]["token"]
    before = _dump(tmp_path)
    process = subprocess.Popen(
        [sys.executable, "-c", _KILLED_INSIDE, "forget", "--location-id", location,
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

    # The next open, a fresh process as the user's next command, sees the
    # whole old ledger: the digest over every row it covers is unchanged.
    code, fresh = _real(tmp_path, "forget", "--location-id", location, "--review-only", *databases)
    assert (code, fresh["review"]["token"]) == (EXIT_SUCCESS, token)
    assert _dump(tmp_path) == before
    with closing(sqlite3.connect(tmp_path / "ledger.db")) as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    # History holds the killed forget unfinished, and says it removed nothing.
    def killed() -> tuple[str, str, str, str]:
        code, listing = _real(tmp_path, "history", "--kind", "forget", *databases)
        assert code == EXIT_SUCCESS, listing
        run = listing["runs"][-1]
        assert run["completion_status"] == "incomplete"
        code, detail, errors = _cli("history", run["run_token"], *databases)
        assert code == EXIT_SUCCESS, errors
        assert f"\nForget: {run['unfinished']['text']}\n" in detail
        return (run["subject_location"]["state"], run["subject_location"]["text"],
                run["unfinished"]["outcome"], run["unfinished"]["text"])

    assert killed() == (
        "recorded", str(target), "still-tracked",
        "History has no recorded end for this forget. The ledger still holds the location, so "
        "nothing was removed.")
    code, forgot = _real(tmp_path, "forget", "--location-id", location, "--commit", token, *databases)
    assert code == EXIT_SUCCESS, forgot
    # A later forget that removed it never makes the killed one read as if it had.
    assert killed() == (
        "recorded", str(target), "superseded",
        "This forget did not finish and removed nothing: a later forget still found the location "
        "and removed it.")


def test_history_that_cannot_record_is_a_warning_not_a_block(tmp_path: Path) -> None:
    from namisync.db.claims import acquire_database_claim

    _source, target, databases = _synced(tmp_path)
    location = str(_target_id(target, databases))
    held = acquire_database_claim(tmp_path / "history.db", exclusive=True)
    try:
        code, review, errors = _cli("forget", "--location-id", location, *databases,
                                    stdin=io.StringIO("forget\n"))
    finally:
        held.release()
    assert code == EXIT_DEGRADED, (review, errors)
    assert ("  Warning: History cannot record this forget now (database maintenance holds "
            "History); it still proceeds if you confirm, and History will not list it.") in review
    assert f"Forgot location {location} (4 row(s)); History did not record it." in review
    assert "The forget stands." in errors
    assert all(str(row[0]) != location for row in _dump(tmp_path)["locations"])


def _changed_source(source: Path) -> None:
    (source / "a.txt").write_text("alpha, edited", encoding="utf-8")
    (source / "Sub" / "c.txt").unlink()
    (source / "Sub" / "b.txt").rename(source / "Sub" / "b2.txt")
    (source / "d.txt").write_text("delta", encoding="utf-8")


def _forget_in_another_process(tmp_path: Path, location: int) -> None:
    code, reviewed = _real(tmp_path, "forget", "--location-id", str(location), "--review-only",
                           *_databases(tmp_path))
    assert code == EXIT_SUCCESS, reviewed
    code, forgot = _real(tmp_path, "forget", "--location-id", str(location), "--commit",
                         reviewed["review"]["token"], *_databases(tmp_path))
    assert code == EXIT_SUCCESS, forgot


@pytest.mark.parametrize("forgotten", ["target", "source"])
def test_a_plan_reviewed_before_a_forget_does_no_wrong_filesystem_action(
    tmp_path: Path, forgotten: str,
) -> None:
    # User-required cell: the desktop holds a reviewed plan (no claim); another
    # process forgets one of its locations; the plan is executed afterwards.
    source, target, databases = _synced(tmp_path)
    ids = {"source": 1, "target": _target_id(target, databases)}
    _changed_source(source)
    source_tree = _tree(source)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        plan = service.start_plan(str(source), str(target))
        planned = _settle(service, plan.session_id)
        assert planned.state == "completed", planned
        preview = service.preview_selection(plan.request_id)
        review = service.get_plan_review(plan.request_id)
        operations = sorted((item.kind, item.target_path) for item in review.operations)

        _forget_in_another_process(tmp_path, ids[forgotten])

        execution = service.start_execution(
            plan.request_id, expected_revision=preview.revision, destructive_acknowledged=True,
        )
        executed = _settle(service, execution.session_id)
    assert _tree(source) == source_tree, "the source is never written"
    assert operations == [("copy", "d.txt"), ("move", "Sub\\b2.txt"), ("trash", "Sub\\c.txt"),
                          ("update", "a.txt")]
    assert executed.state == "completed", executed.result
    # Exactly what the plan said: the target mirrors the source, and the
    # replaced and removed files are in this run's trash.
    assert _tree(target) == source_tree
    assert {path.split("/", 2)[2]: data for path, data in _trash(target).items()} == {
        "a.txt": b"alpha", "Sub/c.txt": b"gamma"}
    after = _dump(tmp_path)
    with closing(sqlite3.connect(tmp_path / "ledger.db")) as c:
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    # The run re-recorded the forgotten side as a fresh location.
    assert max(row[0] for row in after["locations"]) > max(ids.values())


def test_a_commit_token_printed_before_a_forget(tmp_path: Path) -> None:
    source, target, databases = _synced(tmp_path)
    location = _target_id(target, databases)
    _changed_source(source)
    source_tree = _tree(source)
    code, planned = _json("sync", str(source), str(target), "--plan-only", *databases)
    assert code == EXIT_SUCCESS, planned

    _forget_in_another_process(tmp_path, location)
    target_tree = _tree(target)

    # --commit plans again: without the forgotten pairs a rename is no longer a
    # move, so the plan differs from the reviewed one and nothing runs.
    code, committed = _json("sync", str(source), str(target), "--commit", planned["token"], *databases)
    assert (code, committed["reason"], committed["commit"]["difference"]) == (
        EXIT_REFUSED, "commit-mismatch", "plan-fingerprint")
    assert _tree(target) == target_tree and _trash(target) == {}
    assert _tree(source) == source_tree


def test_the_desktop_refuses_to_forget_a_location_its_tasks_use(tmp_path: Path) -> None:
    source, target, databases = _synced(tmp_path)
    ids = {"source": 1, "target": _target_id(target, databases)}
    other = tmp_path / "other"
    other.mkdir()
    ids["other"] = _target_id(other, databases)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        shell = service.create_task_shell("c" * 32, lambda _task_id: None)
        started = service.start_task_setup_plan(
            shell.task_id, LocationCandidate.literal(str(source)), LocationCandidate.literal(str(target)),
            service.read_setup_options(), command_id="d" * 32,
            signature=("start-plan", shell.task_id), delivery_factory=lambda _task: (lambda _u: None),
        )
        assert service.wait(started.start.session_id).state == "completed"
        before = _dump(tmp_path)
        for side in ("source", "target"):
            review = service.review_forget(ids[side])
            with pytest.raises(ForgetRefused) as refused:
                service.commit_forget(ids[side], review.token)
            assert refused.value.refusal is ForgetRefusal.TASKS
            assert [(task.task_id, task.kind) for task in refused.value.tasks] == [
                (shell.task_id, "plan")]
            assert str(refused.value) == (
                f"1 open task(s) in this window use location {ids[side]}. Close them, then "
                "forget again.")
        assert _dump(tmp_path) == before
        # A location no task uses is forgotten.
        result = service.commit_forget(ids["other"], service.review_forget(ids["other"]).token)
        assert result.history.state == "recorded"


def _refused_tasks(service: NamiSyncService, location: int) -> tuple[list[tuple], str]:
    with pytest.raises(ForgetRefused) as refused:
        service.commit_forget(location, service.review_forget(location).token)
    assert refused.value.refusal is ForgetRefusal.TASKS
    return [(task.task_id, task.kind) for task in refused.value.tasks], str(refused.value)


@pytest.mark.parametrize("started", ["outside-a-task", "task"])
def test_the_desktop_refuses_while_a_plan_of_the_location_is_being_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started: str,
) -> None:
    # Review finding: a plan session holds no ledger claim and is retained
    # only when it saves, so a plan still scanning was not seen.
    source, target, databases = _synced(tmp_path)
    location = _target_id(target, databases)
    gate, reached = threading.Event(), threading.Event()
    save_plan = LocalWorkflowRuntime.save_plan

    def held_save_plan(self, artifact):
        reached.set()
        assert gate.wait(WAIT_SECONDS)
        return save_plan(self, artifact)

    monkeypatch.setattr(LocalWorkflowRuntime, "save_plan", held_save_plan)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        if started == "task":
            shell = service.create_task_shell("c" * 32, lambda _task_id: None)
            start = service.start_task_setup_plan(
                shell.task_id, LocationCandidate.literal(str(source)),
                LocationCandidate.literal(str(target)), service.read_setup_options(),
                command_id="d" * 32, signature=("start-plan", shell.task_id),
                delivery_factory=lambda _task: (lambda _u: None),
            ).start
            session_id, request_id, named = start.session_id, start.request_id, shell.task_id
        else:
            plan = service.start_plan(str(source), str(target))
            session_id, request_id, named = plan.session_id, plan.request_id, None
        try:
            assert reached.wait(WAIT_SECONDS)
            before = _dump(tmp_path)
            assert _refused_tasks(service, location)[0] == [(named, "plan")]
            assert _dump(tmp_path) == before
        finally:
            gate.set()
        settled = service.wait(session_id) if named else _settle(service, session_id)
        assert settled.state == "completed"
        # Retained once made, with or without a task.
        tasks, message = _refused_tasks(service, location)
        assert tasks == [(named, "plan")]
        if named is None:
            assert message == (
                f"1 other plan(s) or scan(s) in this window may use location {location}. "
                "Let them finish, close or discard them, then forget again.")
            service.drop_plan(request_id)
            assert service.commit_forget(location, service.review_forget(location).token)


def test_no_plan_starts_in_this_window_while_a_forget_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target, databases = _synced(tmp_path)
    location = _target_id(target, databases)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    refused: list[BaseException] = []
    commit = runtime_module.commit_location_forget

    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        def starting_a_plan_inside(*args, **kwargs):
            try:
                service.start_plan(str(source), str(elsewhere))
            except Exception as error:
                refused.append(error)
            return commit(*args, **kwargs)

        monkeypatch.setattr(runtime_module, "commit_location_forget", starting_a_plan_inside)
        result = service.commit_forget(location, service.review_forget(location).token)
        assert result.history.state == "recorded"
        assert [str(error) for error in refused] == [
            "A location is being forgotten in this window. Plan again when it finishes."]
        # Once the forget ends, plans start again.
        monkeypatch.setattr(runtime_module, "commit_location_forget", commit)
        plan = service.start_plan(str(source), str(elsewhere))
        assert _settle(service, plan.session_id).state == "completed"


def test_the_desktop_refuses_while_a_plan_is_being_admitted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source, target, databases = _synced(tmp_path)
    location = _target_id(target, databases)
    prepare_plan = LocalWorkflowRuntime.prepare_plan
    seen: list[list[tuple]] = []
    services: list[NamiSyncService] = []

    def forgetting_while_admitted(self, request):
        # Inside admission: the dispatcher holds no record of the plan yet.
        seen.append(_refused_tasks(services[0], location)[0])
        return prepare_plan(self, request)

    # Before the service binds its dispatcher registrations.
    monkeypatch.setattr(LocalWorkflowRuntime, "prepare_plan", forgetting_while_admitted)
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        services.append(service)
        review = service.review_forget(location)
        plan = service.start_plan(str(source), str(target))
        assert seen == [[(None, "plan")]]
        assert _settle(service, plan.session_id).state == "completed"
        assert service.review_forget(location).token == review.token


def _release(service: NamiSyncService, task_id: str, session_id: str, updates: list) -> None:
    record = [u for u in updates if type(u).__name__ == "SessionRecordView"
              and u.session_id == session_id][-1]
    terminal = [u for u in updates if type(u).__name__ == "SessionEventView"
                and u.session_id == session_id and u.body_type == "Terminal"]
    service.release_task_session(
        task_id, session_id, TaskTerminalDelivery(record, terminal[-1] if terminal else None))


def test_the_desktop_names_an_inventory_task_and_its_integrity_result(tmp_path: Path) -> None:
    source, target, databases = _synced(tmp_path)
    location = _target_id(target, databases)
    updates: list = []
    with NamiSyncService(tmp_path / "ledger.db", tmp_path / "history.db") as service:
        shell = service.create_task_shell("c" * 32, lambda _task_id: None)
        start = service.start_task_setup_inventory(
            shell.task_id, LocationCandidate.literal(str(target)), command_id="d" * 32,
            signature=("inventory", shell.task_id), delivery_factory=lambda _task: updates.append,
        ).start
        assert service.wait(start.session_id).state == "completed"
        before = _dump(tmp_path)
        # Finished but not yet settled into the task: the runtime holds its view.
        assert _refused_tasks(service, location)[0] == [(shell.task_id, "inventory")]
        _release(service, shell.task_id, start.session_id, updates)
        # Settled: the task holds the view.
        assert _refused_tasks(service, location)[0] == [(shell.task_id, "inventory")]
        integrity = service.start_task_inventory_integrity(
            shell.task_id, start.request_id, location_id=location, selected_paths=("a.txt",),
            mode="baseline", accept_current_evidence=False, command_id="e" * 32,
            signature=("baseline", shell.task_id), delivery_factory=lambda _task: updates.append,
        )
        assert service.wait(integrity.session_id).state == "completed"
        _release(service, shell.task_id, integrity.session_id, updates)
        before = _dump(tmp_path)  # the baseline recorded its evidence
        assert _refused_tasks(service, location)[0] == [(shell.task_id, "baseline")]
        assert _dump(tmp_path) == before
