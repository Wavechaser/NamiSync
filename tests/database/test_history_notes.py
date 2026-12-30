"""One run's note: its text rule, its compare-and-set, and what it leaves alone."""

from contextlib import closing
from pathlib import Path
import sqlite3
from threading import Barrier, Thread
from unittest.mock import patch

import pytest

from namisync.core.events import CORE_EVENT_SCHEMA_VERSION, Envelope, ItemOutcome
from namisync.core.evidence import Outcome
from namisync.core.session import OperationResult, SessionId, SessionRecord, SessionState
from namisync.db import prune
from namisync.db.claims import acquire_database_claim
from namisync.db.connections import connect_history_reader
from namisync.db.contracts import DatabaseConnectionOwner
from namisync.db.history import (
    HistoryContext, HistoryNoteCheck, HistoryNoteInvalid, HistoryNoteSave, HistoryRepository,
    HistoryStore, normalize_history_note,
)
from namisync.db.prune import PruneCheck, commit_history_prune, review_history_prune
from namisync.db.schema import HISTORY_NOTE_CHARACTERS

from _db_fixtures import FakeClock, NOW, snapshot_query


SAVED, CHANGED, UNKNOWN = (
    HistoryNoteCheck.SAVED, HistoryNoteCheck.CHANGED, HistoryNoteCheck.UNKNOWN_RUN,
)
FINISHED, UNFINISHED = "a" * 32, "b" * 32
RUNS = "SELECT * FROM history_runs ORDER BY id"
EVENTS = "SELECT * FROM history_events ORDER BY run_id, event_seq"
NOTES = "SELECT run_token, note FROM history_notes ORDER BY run_token"
# Every Unicode Cc character: C0, DEL and C1.
CONTROLS = [chr(code) for code in (*range(0x20), *range(0x7F, 0xA0))]


def _record(path: Path, token: str, *, final: bool) -> None:
    record = SessionRecord(
        SessionId(token), "sync", SessionState.PENDING, (), b"payload", True, 2, NOW,
    )
    with HistoryStore(path, clock=FakeClock()) as store:
        context = HistoryContext(token, "host", activity_kind="sync")
        with closing(store.observer(record, context)) as observer:
            for number, kind in enumerate(("noop", "copy"), 1):
                item = ItemOutcome(f"{number:032x}", kind, f"{kind}.txt", Outcome.SUCCEEDED)
                observer.on_event(Envelope(
                    record.session_id, number, NOW, CORE_EVENT_SCHEMA_VERSION, item,
                ))
            if final:
                observer.finalize(OperationResult(SessionState.COMPLETED))


@pytest.fixture
def path(tmp_path: Path) -> Path:
    history = tmp_path / "data" / "history.db"
    history.parent.mkdir()
    _record(history, FINISHED, final=True)
    _record(history, UNFINISHED, final=False)
    return history


@pytest.fixture
def store(path: Path):
    with HistoryStore(path, clock=FakeClock()) as value:
        yield value


@pytest.mark.parametrize(("text", "note"), (
    ("  two words\u3000", "two words"),
    ("\r\n kept \t", "kept"),
    ("\ufeffbom", "\ufeffbom"),
    ("", None), (" \t\r\n\u2003", None), (None, None),
    ("x" * HISTORY_NOTE_CHARACTERS, "x" * HISTORY_NOTE_CHARACTERS),
    ("\U0001f30a" * HISTORY_NOTE_CHARACTERS, "\U0001f30a" * HISTORY_NOTE_CHARACTERS),
    (" " * 300 + "x" * HISTORY_NOTE_CHARACTERS + " ", "x" * HISTORY_NOTE_CHARACTERS),
), ids=lambda value: ascii(value)[:20])
def test_a_note_is_trimmed_bounded_text_and_blank_is_no_note(store, text, note) -> None:
    assert normalize_history_note(text) == note
    assert store.save_note(FINISHED, None, text) == HistoryNoteSave(SAVED, note)
    assert snapshot_query(store.path, NOTES) == ([] if note is None else [(FINISHED, note)])


@pytest.mark.parametrize("text", (
    *(f"a{character}b" for character in CONTROLS),
    # SQLite's length() stops at the NUL, so the table's CHECK accepts this one.
    "a\0" + "x" * 10_000,
    "x" * (HISTORY_NOTE_CHARACTERS + 1),
    "\U0001f30a" * (HISTORY_NOTE_CHARACTERS + 1),
    "lone \ud800 surrogate",
    7, b"bytes",
), ids=lambda value: ascii(value)[:20])
def test_text_outside_the_rule_is_refused_and_nothing_is_written(store, text) -> None:
    assert store.save_note(FINISHED, None, "kept").check is SAVED
    with pytest.raises(HistoryNoteInvalid):
        store.save_note(FINISHED, "kept", text)
    assert snapshot_query(store.path, NOTES) == [(FINISHED, "kept")]


def test_the_table_alone_accepts_a_long_note_behind_a_nul(path: Path) -> None:
    # Why the store holds the rule itself.
    long = "a\0" + "x" * 10_000
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("INSERT INTO history_notes VALUES (?, ?)", (FINISHED, long))
    assert snapshot_query(path, NOTES) == [(FINISHED, long)]


@pytest.mark.parametrize("token", (FINISHED, UNFINISHED))
@pytest.mark.parametrize(("stored", "expected", "new", "check", "after"), (
    (None, None, "new", SAVED, "new"),
    (None, None, None, SAVED, None),
    (None, "gone", "new", CHANGED, None),
    (None, "gone", " ", SAVED, None),
    ("old", "old", "new", SAVED, "new"),
    ("old", "old", " ", SAVED, None),
    ("old", None, "new", CHANGED, "old"),
    ("old", "other", None, CHANGED, "old"),
    # Compared as it is: text no reader returned matches nothing.
    ("old", " old ", "new", CHANGED, "old"),
    # Already so, whatever was expected: the retry after a lost reply.
    ("old", None, " old ", SAVED, "old"),
))
def test_a_save_compares_with_the_stored_note(
    store, token, stored, expected, new, check, after,
) -> None:
    store.save_note(token, None, stored)
    assert store.save_note(token, expected, new) == HistoryNoteSave(check, after)
    assert snapshot_query(store.path, NOTES) == ([] if after is None else [(token, after)])


@pytest.mark.parametrize("note", ("text", None))
def test_an_unknown_run_takes_no_note(store, note) -> None:
    assert store.save_note("c" * 32, None, note) == HistoryNoteSave(UNKNOWN, None)
    assert snapshot_query(store.path, NOTES) == []


def test_only_a_changed_note_is_written(store) -> None:
    changes = store._writer._connection
    counts = [changes.total_changes]
    for expected, note in (
        (None, "one"), (None, "one"), ("one", " one "), ("other", "two"),
        ("one", None), ("one", None), (None, None),
    ):
        store.save_note(FINISHED, expected, note)
        counts.append(changes.total_changes)
    assert [after - before for before, after in zip(counts, counts[1:])] == [1, 0, 0, 0, 1, 0, 0]


@pytest.mark.parametrize("base", (None, "base"))
def test_two_writers_from_one_base_save_once_and_show_the_winner(path: Path, base) -> None:
    for turn in range(10):
        with HistoryStore(path, clock=FakeClock()) as first, HistoryStore(path, clock=FakeClock()) as second:
            stored = snapshot_query(path, NOTES)
            first.save_note(FINISHED, stored[0][1] if stored else None, base)
            barrier, results = Barrier(2), {}

            def save(store: HistoryStore, text: str) -> None:
                barrier.wait(10)
                results[text] = store.save_note(FINISHED, base, text)

            threads = [
                Thread(target=save, args=(store, f"{name} {turn}"))
                for store, name in ((first, "first"), (second, "second"))
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(20)
            assert len(results) == 2, "a save did not finish"
            (winner,) = [text for text, saved in results.items() if saved.check is SAVED]
            (loser,) = set(results) - {winner}
            assert results[winner] == HistoryNoteSave(SAVED, winner)
            assert results[loser] == HistoryNoteSave(CHANGED, winner)
            assert snapshot_query(path, NOTES) == [(FINISHED, winner)]


def test_notes_change_no_recorded_fact_and_no_prune_token(path: Path) -> None:
    def facts():
        with closing(connect_history_reader(path)) as connection:
            token = review_history_prune(connection, NOW, NOW).token
        return snapshot_query(path, RUNS), snapshot_query(path, EVENTS), token

    before = facts()
    with HistoryStore(path, clock=FakeClock()) as store:
        for token in (FINISHED, UNFINISHED):
            store.save_note(token, None, "one")
            assert facts() == before
            store.save_note(token, "one", "two")
            assert facts() == before
            store.save_note(token, "two", None)
            assert facts() == before


def test_both_prune_stages_keep_a_note_edited_after_review(path: Path) -> None:
    with HistoryStore(path, clock=FakeClock()) as store:
        store.save_note(FINISHED, None, "original")
    later = NOW.replace(year=NOW.year + 1)
    for cutoffs, stage, before, after in (
        ((later, NOW), 1, "original", "edited"),
        ((later, later), 2, "edited", "kept"),
    ):
        with closing(connect_history_reader(path)) as connection:
            review = review_history_prune(connection, *cutoffs)
        with HistoryStore(path, clock=FakeClock()) as store:
            assert store.save_note(FINISHED, before, after) == HistoryNoteSave(SAVED, after)
        with (
            closing(DatabaseConnectionOwner(path, history=True)) as database,
            acquire_database_claim(path, exclusive=True) as claim,
            patch.object(prune, "datetime") as clock,
        ):
            clock.now.return_value = later
            result = commit_history_prune(
                path, database=database, claim=claim, token=review.token,
                cutoff_a=cutoffs[0], cutoff_b=cutoffs[1],
            )
        assert result.check is PruneCheck.PRUNED
        with HistoryRepository(path) as repository:
            summary = repository.get_summary(FINISHED)
        assert (summary.prune_stage, summary.note) == (stage, after)


def test_summaries_read_the_note_in_their_own_snapshot(path: Path) -> None:
    with HistoryStore(path, clock=FakeClock()) as store, HistoryRepository(path) as repository:
        store.save_note(FINISHED, None, "first")
        # A save committed after a read's snapshot began does not reach that read.
        begin = repository._begin_read

        def begin_then_save() -> None:
            begin()
            repository._connection.execute("SELECT count(*) FROM history_runs").fetchone()
            store.save_note(FINISHED, "first", "second")

        with patch.object(repository, "_begin_read", begin_then_save):
            assert repository.get_summary(FINISHED).note == "first"
        assert repository.get_summary(FINISHED).note == "second"
        store.save_note(FINISHED, "second", "first")
        with patch.object(repository, "_begin_read", begin_then_save):
            listed = {run.run_token: run.note for run in repository.list_summaries()}
        assert listed == {FINISHED: "first", UNFINISHED: None}
        listed = {run.run_token: run.note for run in repository.list_summaries()}
        assert listed == {FINISHED: "second", UNFINISHED: None}
