"""Current-source drift guard for SH-G-8 transport custody."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace

import pytest


PARENT = Path(__file__).parents[2] / "bridge_transport_custody.py"
CHILD = Path(__file__).with_name("_bridge_transport_custody.py")
TESTED_COMMIT = "0" * 40
VARIANT = "calibration-a"

# Frozen v1 authority, closed in evidence/EV-0054: the ceiling derived from the
# calibration maximum and the calibration-a corpus it was measured on.
_CEILING_BYTES = 1_966_080
_CALIBRATION_CORPUS_SHA256 = (
    "a80d908babaff50872cb15bf4f9fa23eb2a054b982a25ac607223208a80787ec"
)


def _module(path: Path, name: str):
    specification = importlib.util.spec_from_file_location(name, path)
    assert specification is not None and specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    sys.modules[name] = module
    specification.loader.exec_module(module)
    return module


def _child_module():
    return _module(CHILD, "bridge_transport_custody_live_child")


def _parent_module():
    return _module(PARENT, "bridge_transport_custody_live_parent")


def _artifact_source_authority(artifact: dict[str, object]) -> dict[str, object]:
    hashes = artifact["hashes"]
    return {
        "tested_commit": artifact["tested_commit"],
        "source_files": copy.deepcopy(hashes["source_files"]),
        "source_sha256": hashes["source_sha256"],
        "instrument_sha256": hashes["instrument_sha256"],
    }


def _artifact_dependency_authority(
    artifact: dict[str, object],
) -> dict[str, object]:
    return copy.deepcopy(artifact["dependency_authority"])


def _artifact_pycache_prefix(artifact: dict[str, object]) -> Path:
    return Path(artifact["runtime"]["pycache_prefix"])


def test_current_v5_ordinary_fixture_models_attempt_and_settlement() -> None:
    child = _child_module()
    events = []

    class PassGate:
        def wait(self) -> None:
            return None

        def set(self) -> None:
            return None

    class StopAfterFirstTick:
        def wait(self) -> None:
            raise RuntimeError("stop after first logical tick")

    state = SimpleNamespace(
        task_index=0,
        variant=VARIANT,
        ordinary_releases=(PassGate(), StopAfterFirstTick()),
        ordinary_done=(PassGate(),),
        ordinary_continue=(PassGate(),),
    )
    invocation = child._CustodyInvocation(state)
    context = SimpleNamespace(emit=events.append)

    with pytest.raises(RuntimeError, match="stop after first logical tick"):
        invocation._run_ordinary(context)

    progress = events[:25]
    outcomes = events[25:]
    assert len(progress) == 25
    assert len(outcomes) == 3
    assert {event.phase for event in progress} == {"execute"}
    assert {event.items_done for event in progress} == {0}
    assert {event.items_total for event in progress} == {150}
    assert [event.bytes_done for event in progress] == list(range(1, 26))
    assert {event.bytes_total for event in progress} == {1_500}
    assert {event.item_type for event in progress} == {"operation"}
    assert {event.item_id for event in progress} == {outcomes[0].item_id}
    assert len({event.item_attempt_id for event in progress}) == 1
    assert len(progress[0].item_attempt_id) == 32
    assert [event.item_bytes_done for event in progress] == list(range(1, 26))
    assert {event.item_bytes_total for event in progress} == {25}
    assert len({outcome.item_id for outcome in outcomes}) == 3
    assert {outcome.recording.value for outcome in outcomes} == {"degraded"}
    assert all(outcome.recording_reason is not None for outcome in outcomes)
    assert {
        (item.outcome.value, item.recording_reason.value) for item in outcomes
    } == {("failed", "unrecorded-mutation")}


def test_current_v5_maximum_fixture_has_valid_recording_truth() -> None:
    child = _child_module()
    state = SimpleNamespace(task_index=0, variant=VARIANT)
    invocation = child._CustodyInvocation(state)
    events = []
    context = SimpleNamespace(emit=events.append)

    for ordinal in range(3):
        invocation._emit_maximum(context, ordinal)

    assert len(events) == 3
    assert {
        (item.outcome.value, item.recording.value, item.recording_reason.value)
        for item in events
    } == {("failed", "degraded", "unrecorded-mutation")}


def test_current_v5_progress_representation_overlay_is_complete() -> None:
    child = _child_module()
    from namisync.core.events import Envelope, Progress
    from namisync.workflows.views import SessionEventView

    overlay = child.CURRENT_TRANSPORT_REPRESENTATION
    assert set(overlay) == {
        "scope",
        "host_state",
        "typed_envelope",
        "session_event_view",
        "progress_body",
        "mapping_families",
        "reliable_bodies",
        "maximum_no_gap",
        "aliasing",
    }
    assert set(overlay["host_state"]) == {
        "presentation_state", "terminal_event", "terminal_record",
    }
    assert set(overlay["typed_envelope"]["fields"]) == {
        field.name for field in fields(Envelope)
    }
    assert set(overlay["session_event_view"]["fields"]) == {
        field.name for field in fields(SessionEventView)
    }
    assert set(overlay["progress_body"]) == {
        field.name for field in fields(Progress)
    }
    assert set(overlay["reliable_bodies"]) == {
        "StateChanged",
        "ItemOutcome",
        "Terminal",
        "Gap",
    }
    assert set(overlay["maximum_no_gap"]) == {
        "Progress",
        "Envelope.schema_version",
        "SessionEventView.schema_version",
        "ItemOutcome",
    }
    for family in (
        overlay["host_state"],
        overlay["typed_envelope"]["fields"],
        overlay["session_event_view"]["fields"],
        overlay["progress_body"],
        overlay["mapping_families"],
        overlay["reliable_bodies"],
        overlay["maximum_no_gap"],
        overlay["aliasing"],
    ):
        assert all(
            type(description) is str and description
            for description in family.values()
        )


@pytest.mark.parametrize("variant", ["calibration-a", "holdout-b"])
def test_custody_corpus_has_exact_lengths_depth_alphabets_and_unique_values(
    variant: str,
) -> None:
    child = _child_module()
    profiles = (
        (600, (570, 24, 6), "ordinary-item"),
        (516, (490, 21, 5), "maximum-item"),
        (6_000, (5_700, 240, 60), "ordinary-progress"),
    )
    for population, counts, kind in profiles:
        paths = [
            child._payload_path(
                kind,
                ordinal,
                child._length_for(ordinal, population, counts, variant),
                variant,
            )
            for ordinal in range(population)
        ]
        assert len(set(paths)) == population
        assert len({id(path) for path in paths}) == population
        assert Counter(map(child._utf16_units, paths)) == {
            240: counts[0],
            1_024: counts[1],
            4_096: counts[2],
        }
        assert Counter(
            "ascii"
            if path.isascii()
            else "non_bmp"
            if any(ord(character) > 0xFFFF for character in path)
            else "bmp"
            for path in paths
        ) == {
            "ascii": population // 2,
            "bmp": population // 4,
            "non_bmp": population // 4,
        }
        assert all(path.count("\\") == 31 for path in paths)

    contracts = (
        (
            "copy",
            "failed",
            "io-error",
            {
                "error_type",
                "message",
                "cleanup_error",
                "publish_state",
                "published_path",
                "durable_state",
                "state_error_type",
                "state_error",
                "recording",
                "recording_error",
            },
        ),
        (
            "move_update",
            "failed",
            "recorder-failed",
            {
                "error_type",
                "message",
                "target_state",
                "publish_state",
                "published_path",
                "prior_path",
                "trash_path",
                "durable_state",
                "recording",
                "recording_error",
            },
        ),
        (
            "update",
            "failed",
            "io-error",
            {
                "error_type",
                "message",
                "publish_state",
                "mutation_state",
                "durable_state",
                "mutation_state_error",
                "recording",
                "recording_error",
            },
        ),
    )
    dynamic = []
    subjects = []
    marker = f"x{variant.replace('-', 'x')}x"
    for length_index, length in enumerate((240, 1_024, 4_096)):
        for family, (kind, outcome, reason, keys) in enumerate(contracts):
            ordinal = family + length_index * 3
            actual_kind, actual_outcome, actual_reason = child._item_contract(
                ordinal
            )
            subject = child._payload_path(
                "ordinary-item", ordinal, length, variant
            )
            detail = child._detail(
                ordinal, length, "ordinary", variant, subject
            )
            subjects.append(subject)
            assert (
                actual_kind,
                actual_outcome.value,
                actual_reason,
            ) == (kind, outcome, reason)
            assert set(detail) == keys
            assert detail["recording"] == "degraded"
            if family == 0:
                assert detail["published_path"] is subject
                assert detail["error_type"] == "PermissionError"
                assert detail["publish_state"] == "unverified"
                assert detail["durable_state"] == "publication-unverified"
                assert detail["state_error_type"] == "PermissionError"
                assert detail["recording_error"] == (
                    "filesystem mutation may have published but durable state "
                    "could not be verified"
                )
            elif family == 1:
                assert detail["published_path"] is subject
                assert detail["error_type"] == "OperationFailure"
                assert detail["target_state"] == "published"
                assert detail["publish_state"] == "published"
                assert detail["durable_state"] == "new-and-old"
                assert detail["recording_error"] == (
                    "published filesystem mutation failed before ledger "
                    "settlement"
                )
                prefix, run_id, prior_path = detail["trash_path"].split(
                    "\\", 2
                )
                assert prefix == ".synctrash"
                assert re.fullmatch(r"[0-9a-f]{32}", run_id)
                assert prior_path is not detail["prior_path"]
                assert prior_path == detail["prior_path"]
            else:
                assert "published_path" not in detail
                assert detail["error_type"] == "PermissionError"
                assert detail["publish_state"] == "not-published"
                assert detail["mutation_state"] == "unverified"
                assert detail["durable_state"] == "update-state-unverified"
                assert detail["recording_error"] == (
                    "filesystem mutation may have committed before ledger "
                    "settlement"
                )
            warnings = detail.get("durability_warnings", ())
            assert len(warnings) == 0
            assert all(
                warning.startswith("parent directory flush unsupported: ")
                for warning in warnings
            )
            values = [
                value
                for value in (*detail.values(), *warnings)
                if isinstance(value, str) and "\\" in value
            ]
            for value in values:
                embedded = value[value.index(marker) :]
                child._validate_path(embedded, length)
            dynamic.extend(values)
            assert "mutation_destination" not in detail
            assert "source_state" not in detail
            assert "destination_state" not in detail
            assert "backup_path" not in detail
            assert "backup_state" not in detail
    assert len(subjects) == len(set(subjects)) == len({id(value) for value in subjects})
    assert len(dynamic) == len(set(dynamic)) == len({id(value) for value in dynamic})
    assert child.CORPUS_SPEC["detail_families"] == {
        "publication": {
            "kind": "copy",
            "outcome": "failed",
            "reason": "io-error",
            "durability_warnings": 0,
        },
        "move_update": {
            "kind": "move_update",
            "outcome": "failed",
            "reason": "recorder-failed",
            "durability_warnings": 0,
        },
        "mutation": {
            "kind": "update",
            "outcome": "failed",
            "reason": "io-error",
            "durability_warnings": 0,
        },
    }
    assert child.CORPUS_SPEC["identity_aliases"] == {
        "copy_published_path": "ItemOutcome.path",
        "move_update_published_path": "ItemOutcome.path",
    }


def test_calibration_and_holdout_dynamic_corpora_are_disjoint() -> None:
    child = _child_module()
    calibration = {
        child._payload_path(
            "ordinary-item",
            ordinal,
            child._length_for(ordinal, 600, (570, 24, 6), "calibration-a"),
            "calibration-a",
        )
        for ordinal in range(600)
    }
    holdout = {
        child._payload_path(
            "ordinary-item",
            ordinal,
            child._length_for(ordinal, 600, (570, 24, 6), "holdout-b"),
            "holdout-b",
        )
        for ordinal in range(600)
    }
    assert calibration.isdisjoint(holdout)
    calibration_order = [
        child._length_for(item, 600, (570, 24, 6), "calibration-a")
        for item in range(600)
    ]
    holdout_order = [
        child._length_for(item, 600, (570, 24, 6), "holdout-b")
        for item in range(600)
    ]
    assert calibration_order != holdout_order
    assert child._canonical_hash(
        child._structural_facts("calibration-a")
    ) != child._canonical_hash(child._structural_facts("holdout-b"))
    item_ids = {
        variant: {
            child._item_id(variant, fixture, task, local)
            for fixture, count in (("ordinary", 150), ("maximum", 129))
            for task in range(4)
            for local in range(count)
        }
        for variant in ("calibration-a", "holdout-b")
    }
    assert item_ids["calibration-a"].isdisjoint(item_ids["holdout-b"])
    assert all(
        re.fullmatch(r"[0-9a-f]{32}", item_id)
        for values in item_ids.values()
        for item_id in values
    )
    assert all(len(values) == (150 + 129) * 4 for values in item_ids.values())


def test_module_origin_check_rejects_shadowed_project_code(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    child = _child_module()
    shadow = tmp_path / "event_bus.py"
    shadow.write_text("# shadow\n", encoding="utf-8")
    monkeypatch.setitem(
        sys.modules,
        "namisync.dispatcher.event_bus",
        SimpleNamespace(__file__=str(shadow)),
    )
    with pytest.raises(RuntimeError, match="outside tested source"):
        child._module_origins(
            child._dependency_authority(
                Path(sys.executable).resolve().parent.parent
                / "Lib"
                / "site-packages"
            )
        )


@pytest.fixture(scope="module")
def custody_execution(tmp_path_factory: pytest.TempPathFactory):
    parent = _parent_module()
    root = tmp_path_factory.mktemp("bridge-custody-parent")
    output = root / "current-source-custody.json"
    completed = parent._run_child(
        root / "fixture",
        output,
        variant=VARIANT,
        tested_commit=TESTED_COMMIT,
        dependency_root=parent._dependency_root(),
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    artifact = json.loads(output.read_text(encoding="utf-8"))
    receipt = parent._read_child_receipt(
        completed.stdout,
        variant=VARIANT,
        tested_commit=TESTED_COMMIT,
    )
    parent._validate_child_receipt(receipt, artifact)
    return artifact, receipt


@pytest.fixture(scope="module")
def custody_run(custody_execution):
    return custody_execution[0]


def _validate_live_run(parent, child, artifact, original=None) -> None:
    authority = artifact if original is None else original
    parent._validate_run_artifact(
        artifact,
        child,
        variant=VARIANT,
        source_authority=_artifact_source_authority(authority),
        dependency_authority=_artifact_dependency_authority(authority),
        expected_pycache_prefix=_artifact_pycache_prefix(authority),
    )


def test_current_source_transport_custody_stays_within_frozen_ceiling(
    custody_run,
) -> None:
    parent = _parent_module()
    child = _child_module()
    assert parent._canonical_hash(child._structural_facts(VARIANT)) == (
        _CALIBRATION_CORPUS_SHA256
    )
    artifact = custody_run
    _validate_live_run(parent, child, artifact)
    assert artifact["hashes"]["corpus_sha256"] == _CALIBRATION_CORPUS_SHA256

    ceiling = _CEILING_BYTES
    measurements = {
        "ordinary": artifact["ordinary"]["ordinary_quiescent_peak"][
            "transport_custody_bytes"
        ],
        "maximum-no-Gap": artifact["maximum_no_gap"]["custody"][
            "transport_custody_bytes"
        ],
    }
    for name, measured in measurements.items():
        assert measured <= ceiling, (
            f"{name} current-source transport custody {measured:,} bytes "
            f"exceeds the frozen {ceiling:,}-byte ceiling"
        )


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("version_info", [3, 13, 17, "final", 0]),
        ("with_pymalloc_config", 0),
        ("python_malloc", "default"),
        ("no_site", 0),
        ("safe_path", False),
        ("platform", "Linux-qualifier-lookalike"),
    ],
)
def test_windows_pymalloc_qualifier_rejects_ambiguous_profiles(
    custody_run,
    field: str,
    value: object,
) -> None:
    parent = _parent_module()
    child = _child_module()
    artifact = copy.deepcopy(custody_run)
    artifact["runtime"][field] = value
    artifact["hashes"]["runtime_sha256"] = parent._canonical_hash(
        artifact["runtime"]
    )
    artifact["hashes"]["runtime_qualifier_sha256"] = parent._canonical_hash(
        parent._runtime_qualifier(artifact["runtime"])
    )
    with pytest.raises(ValueError, match="frozen qualifier"):
        _validate_live_run(parent, child, artifact, custody_run)


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda artifact: artifact.update(schema_version=1),
        lambda artifact: artifact["hashes"].update(runtime_sha256="0" * 64),
        lambda artifact: artifact["hashes"].update(
            runtime_qualifier_sha256="0" * 64
        ),
        lambda artifact: artifact["dependency_authority"].update(
            sha256="0" * 64
        ),
        lambda artifact: artifact["structural_facts"].update(task_count=3),
        lambda artifact: artifact["ordinary"]["delivered"].update(outcomes=599),
        lambda artifact: artifact["ordinary"].update(host_states=3),
        lambda artifact: artifact["maximum_no_gap"]["queue_lengths"].update(
            replay=[127, 128, 128, 128]
        ),
        lambda artifact: artifact["maximum_no_gap"]["cleanup_delivery"].update(
            outcomes=515
        ),
        lambda artifact: artifact["maximum_no_gap"]["custody"].update(
            unknown_bytes=1
        ),
        lambda artifact: artifact["ordinary"]["ordinary_quiescent_peak"].update(
            transport_custody_bytes=1
        ),
        lambda artifact: artifact.update(acceptance=True),
    ],
)
def test_transport_custody_artifact_schema_rejects_corruption(
    custody_run,
    corrupt,
) -> None:
    parent = _parent_module()
    child = _child_module()
    artifact = copy.deepcopy(custody_run)
    corrupt(artifact)
    with pytest.raises(ValueError):
        _validate_live_run(parent, child, artifact, custody_run)


def test_transport_custody_artifact_rejects_rehashed_implausible_measurement(
    custody_run,
) -> None:
    parent = _parent_module()
    child = _child_module()
    artifact = copy.deepcopy(custody_run)
    artifact["ordinary"]["ordinary_quiescent_peak"][
        "transport_custody_bytes"
    ] = 1
    artifact["hashes"]["evidence_sha256"] = parent._canonical_hash(
        {
            "ordinary": artifact["ordinary"],
            "maximum_no_gap": artifact["maximum_no_gap"],
        }
    )
    with pytest.raises(ValueError, match="density|accounting"):
        _validate_live_run(parent, child, artifact, custody_run)


def test_child_receipt_rejects_plausible_rehashed_artifact_edit(
    custody_execution,
) -> None:
    parent = _parent_module()
    child = _child_module()
    original, receipt = custody_execution
    artifact = copy.deepcopy(original)
    artifact["maximum_no_gap"]["custody"]["transport_custody_bytes"] += 64
    artifact["hashes"]["evidence_sha256"] = parent._canonical_hash(
        {
            "ordinary": artifact["ordinary"],
            "maximum_no_gap": artifact["maximum_no_gap"],
        }
    )
    _validate_live_run(parent, child, artifact, original)
    with pytest.raises(ValueError, match="receipt does not match"):
        parent._validate_child_receipt(receipt, artifact)


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda receipt: receipt.update(extra=True),
        lambda receipt: receipt.update(dataset_variant="holdout-b"),
        lambda receipt: receipt.update(artifact_sha256="z" * 64),
    ],
)
def test_child_receipt_schema_rejects_corruption(
    custody_execution,
    corrupt,
) -> None:
    parent = _parent_module()
    receipt = copy.deepcopy(custody_execution[1])
    corrupt(receipt)
    with pytest.raises(ValueError, match="receipt fields"):
        parent._read_child_receipt(
            json.dumps(receipt),
            variant=VARIANT,
            tested_commit=TESTED_COMMIT,
        )


def test_child_process_environment_is_sanitized(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    parent = _parent_module()
    captured = {}

    def run(*_args, **kwargs):
        captured["arguments"] = _args[0]
        captured.update(kwargs)
        return subprocess.CompletedProcess([], 0, "", "")

    sanitized = {
        "PYTHONASYNCIODEBUG",
        "PYTHONDEVMODE",
        "PYTHONFAULTHANDLER",
        "PYTHONHOME",
        "PYTHONINSPECT",
        "PYTHONOPTIMIZE",
        "PYTHONPATH",
        "PYTHONPROFILEIMPORTTIME",
        "PYTHONTRACEMALLOC",
        "PYTHONUSERBASE",
        "PYTHONWARNINGS",
        "PYTHON_FUTURE_CONTAMINATION",
    }
    for name in sanitized:
        monkeypatch.setenv(name, "host-contamination")
    monkeypatch.setattr(parent.subprocess, "run", run)
    parent._run_child(
        tmp_path / "root",
        tmp_path / "output.json",
        variant=VARIANT,
        tested_commit=TESTED_COMMIT,
        dependency_root=parent._dependency_root(),
    )

    environment = captured["env"]
    assert captured["arguments"][:4] == [
        sys.executable,
        "-P",
        "-S",
        str(parent.CHILD),
    ]
    assert sanitized.isdisjoint(environment)
    pycache_prefix = parent._child_pycache_prefix(tmp_path / "root")
    assert {
        name: value
        for name, value in environment.items()
        if name.upper().startswith("PYTHON")
    } == {
        "PYTHONHASHSEED": "0",
        "PYTHONMALLOC": "pymalloc",
        "PYTHONNOUSERSITE": "1",
        "PYTHONUTF8": "1",
        "PYTHONPYCACHEPREFIX": str(pycache_prefix),
    }
    assert pycache_prefix.is_dir()
    assert not any(pycache_prefix.iterdir())
    dependency_index = captured["arguments"].index("--dependency-root")
    assert Path(captured["arguments"][dependency_index + 1]) == (
        parent._dependency_root()
    )
