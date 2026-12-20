"""Ordinary BR-G-32 evidence for bounded folder-slot authority."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from itertools import count
from threading import Event, Lock, Thread

import pytest

from namisync.core.models import VolumeId
from namisync.interfaces.web.slots import FolderSlotTable, SlotUnavailableError
from namisync.workflows import (
    LocationBinding,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
    VolumeResolution,
    VolumeResolutionState,
)


# Sized for realistic use under applied presets (M2-B19).
CAPACITY = 128


def _token(value: int) -> str:
    return f"{value:032x}"


class _Clock:
    def __init__(self, now: float = 0.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


def _tokens(start: int = 0):
    values = count(start)
    return lambda: _token(next(values))


def _ambiguous(path: str = r"C:\source") -> tuple[LocationCandidate, LocationCandidateResult]:
    candidate = LocationCandidate.literal(path)
    binding = LocationBinding(
        VolumeId("serial", "NTFS"), "folder", "C:\\", ("C:\\", "D:\\"), True
    )
    resolution = VolumeResolution(
        VolumeResolutionState.AMBIGUOUS,
        binding,
        candidates=("C:\\", "D:\\"),
        detail="Choose a current mount",
    )
    return candidate, LocationCandidateResult(
        candidate,
        LocationCandidateState.AMBIGUOUS,
        binding,
        None,
        ("C:\\", "D:\\"),
        "Choose a current mount",
        resolution,
    )


def test_br_g_32_slots_are_opaque_nonconsuming_and_purpose_bound() -> None:
    table = FolderSlotTable(token=_tokens())
    source_id, source_display = table.store(
        LocationCandidate.literal("C:\\private\\source U0001f30a"),
        purpose="source",
    )
    target_id, target_display = table.store(
        LocationCandidate.literal("D:\\private\\target"),
        purpose="target",
    )

    assert source_id == "slot-" + _token(0)
    assert target_id == "slot-" + _token(1)
    assert source_display == "C:\\private\\source U0001f30a"
    assert target_display == "D:\\private\\target"
    assert table.resolve_pair(source_id, target_id) == (
        LocationCandidate.literal("C:\\private\\source U0001f30a"),
        LocationCandidate.literal("D:\\private\\target"),
    )
    assert table.resolve_pair(source_id, target_id) == (
        LocationCandidate.literal("C:\\private\\source U0001f30a"),
        LocationCandidate.literal("D:\\private\\target"),
    )

    with pytest.raises(SlotUnavailableError):
        table.resolve_pair("slot-" + _token(31), target_id)
    with pytest.raises(SlotUnavailableError):
        table.resolve_pair(target_id, source_id)


def test_slots_reject_raw_paths_without_mutation() -> None:
    table = FolderSlotTable(token=_tokens())

    with pytest.raises(TypeError, match="candidate"):
        table.store("path", purpose="source")  # type: ignore[arg-type]

    assert table._entries == {}


def test_br_g_32_slots_reject_non_string_purpose_without_mutation() -> None:
    table = FolderSlotTable(token=_tokens())

    with pytest.raises(ValueError, match="purpose"):
        table.store(LocationCandidate.literal("path"), purpose=[])  # type: ignore[arg-type]

    assert table._entries == {}


def test_br_g_32_slot_expiry_is_fixed_at_the_exact_thirty_minute_edge() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    source_id, _ = table.store(LocationCandidate.literal("source"), purpose="source")
    target_id, _ = table.store(LocationCandidate.literal("target"), purpose="target")

    clock.now = 1_799.999
    assert table.resolve_pair(source_id, target_id) == (LocationCandidate.literal("source"), LocationCandidate.literal("target"))

    clock.now = 1_800.0
    with pytest.raises(SlotUnavailableError):
        table.resolve_pair(source_id, target_id)


def test_br_g_32_slot_past_capacity_evicts_lru_with_slot_id_tiebreak() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    source_ids = [
        table.store(LocationCandidate.literal(f"source-{index}"), purpose="source")[0]
        for index in range(CAPACITY - 1)
    ]
    target_id, _ = table.store(LocationCandidate.literal("target"), purpose="target")

    clock.now = 1.0
    assert table.resolve_pair(source_ids[0], target_id) == (
        LocationCandidate.literal("source-0"),
        LocationCandidate.literal("target"),
    )

    clock.now = 2.0
    table.store(LocationCandidate.literal("source-new"), purpose="source")

    assert table.resolve_pair(source_ids[0], target_id) == (
        LocationCandidate.literal("source-0"),
        LocationCandidate.literal("target"),
    )
    with pytest.raises(SlotUnavailableError):
        table.resolve_pair(source_ids[1], target_id)

    tied = FolderSlotTable(clock=_Clock(), token=_tokens())
    tied_sources = [
        tied.store(LocationCandidate.literal(f"tied-{index}"), purpose="source")[0]
        for index in range(CAPACITY - 1)
    ]
    tied_target, _ = tied.store(LocationCandidate.literal("target"), purpose="target")
    tied.store(LocationCandidate.literal("replacement"), purpose="source")
    with pytest.raises(SlotUnavailableError):
        tied.resolve_pair(tied_sources[0], tied_target)
    assert tied.resolve_pair(tied_sources[1], tied_target) == (
        LocationCandidate.literal("tied-1"),
        LocationCandidate.literal("target"),
    )


def test_br_g_32_expired_slots_are_swept_before_capacity_eviction() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    old_ids = [
        table.store(LocationCandidate.literal(f"old-{index}"), purpose="source")[0]
        for index in range(CAPACITY)
    ]

    clock.now = 1_800.0
    current_id, _ = table.store(LocationCandidate.literal("current"), purpose="source")

    assert set(table._entries) == {current_id}
    assert not set(old_ids) & set(table._entries)


def test_br_g_32_failed_pair_resolution_touches_neither_slot() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    source_ids = [
        table.store(LocationCandidate.literal(f"source-{index}"), purpose="source")[0]
        for index in range(CAPACITY - 1)
    ]
    target_id, _ = table.store(LocationCandidate.literal("target"), purpose="target")

    clock.now = 1.0
    with pytest.raises(SlotUnavailableError):
        table.resolve_pair(source_ids[0], "slot-" + _token(99))
    assert table._entries[source_ids[0]].last_used == 0.0
    assert table._entries[target_id].last_used == 0.0

    clock.now = 2.0
    table.store(LocationCandidate.literal("replacement"), purpose="source")

    with pytest.raises(SlotUnavailableError):
        table.resolve_pair(source_ids[0], target_id)


def test_br_g_32_successful_pair_resolution_touches_both_slots() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    source_id, _ = table.store(LocationCandidate.literal("source"), purpose="source")
    target_id, _ = table.store(LocationCandidate.literal("target"), purpose="target")
    for index in range(CAPACITY - 2):
        table.store(LocationCandidate.literal(f"filler-{index}"), purpose="source")

    clock.now = 1.0
    assert table.resolve_pair(source_id, target_id) == (LocationCandidate.literal("source"), LocationCandidate.literal("target"))
    clock.now = 2.0
    table.store(LocationCandidate.literal("replacement"), purpose="source")

    assert table.resolve_pair(source_id, target_id) == (LocationCandidate.literal("source"), LocationCandidate.literal("target"))


def test_br_g_32_slot_id_collision_remints_without_overwriting() -> None:
    candidates = iter((_token(7), _token(7), _token(8)))
    table = FolderSlotTable(token=lambda: next(candidates))

    first, _ = table.store(LocationCandidate.literal("first"), purpose="source")
    second, _ = table.store(LocationCandidate.literal("second"), purpose="target")

    assert first == "slot-" + _token(7)
    assert second == "slot-" + _token(8)
    assert table.resolve_pair(first, second) == (LocationCandidate.literal("first"), LocationCandidate.literal("second"))


def test_br_g_32_slot_capacity_is_bounded_under_concurrent_insertion() -> None:
    table = FolderSlotTable(token=_tokens())

    with ThreadPoolExecutor(max_workers=16) as workers:
        results = tuple(
            workers.map(
                lambda index: table.store(
                    LocationCandidate.literal(f"path-{index}"),
                    purpose="source",
                )[0],
                range(4 * CAPACITY),
            )
        )

    assert len(results) == 4 * CAPACITY
    assert len(set(results)) == 4 * CAPACITY
    assert len(table._entries) == CAPACITY


def test_br_g_32_ambiguity_continuation_shares_capacity_and_is_not_startable() -> None:
    table = FolderSlotTable(token=_tokens())
    candidate, result = _ambiguous()
    admissions = []
    continuation = table.store_continuation(
        candidate,
        result,
        purpose="source",
        admit=lambda slot_id, retained: (
            admissions.append((slot_id, retained)) or retained
        ),
    )

    with pytest.raises(SlotUnavailableError):
        table.resolve(continuation, purpose="source")
    with pytest.raises(SlotUnavailableError):
        table.resolve_continuation(
            continuation, purpose="target", mount_index=0
        )
    assert table.resolve_continuation(
        continuation, purpose="source", mount_index=1
    ) == (candidate, result.binding, result.candidates, "D:\\")
    assert admissions == [(continuation, {
        "candidate": {
            "kind": "literal_path",
            "path": r"C:\source",
            "location_id": None,
            "selected_mount": None,
            "ledger_instance": None,
        },
        "binding": {
            "volume_id": {"serial": "serial", "fs_type": "NTFS"},
            "volume_relative_path": "folder",
            "selected_mount": "C:\\",
            "expected_mounts": ("C:\\", "D:\\"),
            "explicit_ambiguity_choice": True,
            "location_id": None,
        },
        "candidates": ("C:\\", "D:\\"),
    })]


def test_a_remembered_choice_keeps_the_ledger_its_id_came_from() -> None:
    table = FolderSlotTable(token=_tokens())
    old, new = (LocationCandidate.remembered(7, ledger_instance=digit * 32) for digit in "ab")
    first, _ = table.store(old, purpose="source", display="C:\\a")
    second, _ = table.store(new, purpose="source", display="C:\\a")
    _, result = _ambiguous()
    continued = table.store_continuation(
        old, replace(result, candidate=old), purpose="source", admit=lambda _id, kept: kept,
    )

    assert first != second
    assert table.resolve(first, purpose="source").ledger_instance == "a" * 32
    assert table.resolve(second, purpose="source").ledger_instance == "b" * 32
    assert table.resolve_continuation(continued, purpose="source", mount_index=0)[0] == old


def test_br_g_32_continuation_response_admission_precedes_eviction() -> None:
    table = FolderSlotTable(token=_tokens())
    retained = [table.store(LocationCandidate.literal(f"path-{index}"), purpose="source")[0] for index in range(CAPACITY)]
    candidate, result = _ambiguous()

    with pytest.raises(RuntimeError, match="too large"):
        table.store_continuation(
            candidate,
            result,
            purpose="source",
            admit=lambda _slot_id, _retained: (
                _ for _ in ()
            ).throw(RuntimeError("too large")),
        )

    assert set(table._entries) == set(retained)


def test_br_g_32_concurrent_resolution_and_churn_is_atomic_and_bounded() -> None:
    table = FolderSlotTable(token=_tokens())
    pair_lock = Lock()
    pairs: list[tuple[str, str, str, str]] = []
    for index in range(16):
        source_path = f"source-{index}"
        target_path = f"target-{index}"
        source_id, _ = table.store(LocationCandidate.literal(source_path), purpose="source")
        target_id, _ = table.store(LocationCandidate.literal(target_path), purpose="target")
        pairs.append((source_id, target_id, source_path, target_path))

    start = Event()
    observations: list[str] = []
    failures: list[BaseException] = []
    result_lock = Lock()

    def churn() -> None:
        try:
            assert start.wait(1.0)
            for index in range(16, 144):
                source_path = f"source-{index}"
                target_path = f"target-{index}"
                source_id, _ = table.store(LocationCandidate.literal(source_path), purpose="source")
                target_id, _ = table.store(LocationCandidate.literal(target_path), purpose="target")
                with pair_lock:
                    pairs.append(
                        (source_id, target_id, source_path, target_path)
                    )
        except BaseException as error:
            with result_lock:
                failures.append(error)

    def resolve(offset: int) -> None:
        try:
            assert start.wait(1.0)
            for turn in range(400):
                with pair_lock:
                    candidate = pairs[(turn + offset) % len(pairs)]
                source_id, target_id, source_path, target_path = candidate
                try:
                    resolved = table.resolve_pair(source_id, target_id)
                except SlotUnavailableError:
                    outcome = "unavailable"
                else:
                    assert resolved == (
                        LocationCandidate.literal(source_path),
                        LocationCandidate.literal(target_path),
                    )
                    outcome = "complete"
                with result_lock:
                    observations.append(outcome)
        except BaseException as error:
            with result_lock:
                failures.append(error)

    threads = [Thread(target=churn, daemon=True)] + [
        Thread(target=resolve, args=(offset,), daemon=True)
        for offset in range(8)
    ]
    for thread in threads:
        thread.start()
    start.set()
    for thread in threads:
        thread.join(5.0)

    assert not [thread for thread in threads if thread.is_alive()]
    assert failures == []
    assert observations
    assert set(observations) <= {"complete", "unavailable"}
    assert len(table._entries) == CAPACITY

def test_slot_capacity_is_sized_for_applied_presets() -> None:
    table = FolderSlotTable(token=_tokens())
    ids = [
        table.store(LocationCandidate.literal(f"path-{index}"), purpose="source")[0]
        for index in range(CAPACITY + 1)
    ]

    assert len(table._entries) == CAPACITY == 128
    assert ids[0] not in table._entries
    assert set(ids[1:]) == set(table._entries)


def test_storing_a_live_choice_again_returns_its_slot_and_renews_it() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    chosen, display = table.store(LocationCandidate.literal("C:\\a"), purpose="source")

    clock.now = 1_000.0
    assert table.store(LocationCandidate.literal("C:\\a"), purpose="source") == (chosen, display)
    assert len(table._entries) == 1
    entry = table._entries[chosen]
    # Renewed as an insertion: a full lifetime and current recency.
    assert (entry.expires_at, entry.last_used) == (2_800.0, 1_000.0)
    clock.now = 2_799.999
    assert table.resolve(chosen, purpose="source") == LocationCandidate.literal("C:\\a")
    clock.now = 2_800.0
    with pytest.raises(SlotUnavailableError):
        table.resolve(chosen, purpose="source")


def test_a_reused_slot_is_the_most_recent_for_eviction() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    first, _ = table.store(LocationCandidate.literal("first"), purpose="source")
    for index in range(CAPACITY - 1):
        table.store(LocationCandidate.literal(f"filler-{index}"), purpose="target")

    clock.now = 1.0
    assert table.store(LocationCandidate.literal("first"), purpose="source")[0] == first
    clock.now = 2.0
    table.store(LocationCandidate.literal("new"), purpose="source")

    assert table.resolve(first, purpose="source") == LocationCandidate.literal("first")
    assert len(table._entries) == CAPACITY


@pytest.mark.parametrize(("candidate", "purpose", "display"), [
    (LocationCandidate.literal("C:\\a"), "target", None),
    (LocationCandidate.literal("C:\\a"), "inventory", None),
    (LocationCandidate.literal("C:\\A"), "source", None),
    (LocationCandidate.literal("C:\\a", selected_mount="D:\\"), "source", None),
    (LocationCandidate.remembered(7), "source", "C:\\a"),
    (LocationCandidate.literal("C:\\a"), "source", "C:\\a\\"),
])
def test_only_the_same_purpose_candidate_and_display_reuse_a_slot(
    candidate: LocationCandidate, purpose: str, display: str | None,
) -> None:
    table = FolderSlotTable(token=_tokens())
    held, _ = table.store(LocationCandidate.literal("C:\\a"), purpose="source")

    other, shown = table.store(candidate, purpose=purpose, display=display)

    assert other != held
    assert shown == (display if display is not None else candidate.path)
    assert len(table._entries) == 2
    assert table.resolve(held, purpose="source") == LocationCandidate.literal("C:\\a")


def test_an_expired_choice_is_never_reused() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    old, _ = table.store(LocationCandidate.literal("C:\\a"), purpose="source")

    clock.now = 1_800.0
    new, _ = table.store(LocationCandidate.literal("C:\\a"), purpose="source")

    assert new != old
    assert set(table._entries) == {new}


def test_continuations_are_never_shared_with_choices_or_each_other() -> None:
    table = FolderSlotTable(token=_tokens())
    candidate, result = _ambiguous()
    admit = lambda _slot_id, retained: retained  # noqa: E731
    first = table.store_continuation(candidate, result, purpose="source", admit=admit)
    second = table.store_continuation(candidate, result, purpose="source", admit=admit)
    chosen, _ = table.store(candidate, purpose="source", display=candidate.path)

    assert len({first, second, chosen}) == 3
    assert table.resolve(chosen, purpose="source") == candidate
    for continuation in (first, second):
        with pytest.raises(SlotUnavailableError):
            table.resolve(continuation, purpose="source")
    # A later choice of the same folder reuses the startable slot only.
    assert table.store(candidate, purpose="source", display=candidate.path)[0] == chosen


def test_a_refused_pair_names_each_unavailable_member() -> None:
    clock = _Clock()
    table = FolderSlotTable(clock=clock, token=_tokens())
    source, _ = table.store(LocationCandidate.literal("source"), purpose="source")
    target, _ = table.store(LocationCandidate.literal("target"), purpose="target")
    missing = "slot-" + _token(99)

    for pair, purposes in (
        ((missing, target), ("source",)),
        ((source, missing), ("target",)),
        ((target, source), ("source", "target")),
        (("not-a-slot", target), ("source",)),
        ((source, 5), ("target",)),
    ):
        with pytest.raises(SlotUnavailableError) as refused:
            table.resolve_pair(*pair)
        assert refused.value.purposes == purposes, pair

    clock.now = 1_800.0
    with pytest.raises(SlotUnavailableError) as expired:
        table.resolve_pair(source, target)
    assert expired.value.purposes == ("source", "target")
