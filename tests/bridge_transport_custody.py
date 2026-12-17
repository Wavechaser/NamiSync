"""Run and validate one fresh-process SH-G-8 custody child for the live guard."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType


REPOSITORY_ROOT = Path(__file__).parents[1]
CHILD = Path(__file__).parent / "interfaces" / "web" / "_bridge_transport_custody.py"
LIVE_PYTHON = (3, 15, 2)
MEASUREMENT_KEYS = {
    "host_state_bytes",
    "host_state_objects",
    "replay_queue_bytes",
    "replay_queue_objects",
    "subscriber_queue_bytes",
    "subscriber_queue_objects",
    "terminal_artifact_bytes",
    "terminal_artifact_objects",
    "transport_custody_bytes",
    "transport_custody_objects",
}


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _dependency_root() -> Path:
    root = (
        Path(sys.executable).resolve().parent.parent / "Lib" / "site-packages"
    ).resolve()
    if not root.is_dir():
        raise RuntimeError("custody dependency root is not the active venv")
    return root


def _runtime_qualifier(runtime: dict[str, object]) -> dict[str, object]:
    normalized = dict(runtime)
    normalized["pycache_prefix"] = "<fresh-per-child>"
    environment = dict(runtime["qualifier_environment"])
    environment["PYTHONPYCACHEPREFIX"] = "<fresh-per-child>"
    normalized["qualifier_environment"] = environment
    return normalized


def _read_child_receipt(
    stdout: str,
    *,
    variant: str,
    tested_commit: str,
) -> dict[str, object]:
    try:
        receipt = json.loads(stdout)
    except json.JSONDecodeError as error:
        raise ValueError("custody child receipt is unreadable") from error
    if (
        type(receipt) is not dict
        or set(receipt)
        != {
            "schema_version",
            "gate",
            "dataset_variant",
            "tested_commit",
            "process_id",
            "evidence_sha256",
            "artifact_sha256",
        }
        or receipt["schema_version"] != 1
        or receipt["gate"] != "SH-G-8 transport custody"
        or receipt["dataset_variant"] != variant
        or receipt["tested_commit"] != tested_commit
        or type(receipt["process_id"]) is not int
        or receipt["process_id"] <= 0
        or any(
            type(receipt[name]) is not str
            or len(receipt[name]) != 64
            or any(character not in "0123456789abcdef" for character in receipt[name])
            for name in ("evidence_sha256", "artifact_sha256")
        )
    ):
        raise ValueError("custody child receipt fields do not match schema")
    return receipt


def _validate_child_receipt(
    receipt: dict[str, object],
    artifact: dict[str, object],
) -> None:
    if (
        receipt["process_id"] != artifact["process_id"]
        or receipt["evidence_sha256"]
        != artifact["hashes"]["evidence_sha256"]
        or receipt["artifact_sha256"] != _canonical_hash(artifact)
    ):
        raise ValueError("custody child receipt does not match its artifact")


def _validate_measurement(
    measurement: object,
    *,
    preterminal: bool,
    strict_shared: bool,
) -> None:
    if (
        type(measurement) is not dict
        or set(measurement) != MEASUREMENT_KEYS
        or any(type(item) is not int or item < 0 for item in measurement.values())
    ):
        raise ValueError("custody byte/object measurements are invalid")
    for prefix in (
        "host_state",
        "replay_queue",
        "subscriber_queue",
        "terminal_artifact",
        "transport_custody",
    ):
        byte_count = measurement[f"{prefix}_bytes"]
        object_count = measurement[f"{prefix}_objects"]
        if (object_count == 0 and byte_count != 0) or (
            object_count > 0 and byte_count < object_count * 16
        ):
            raise ValueError("custody byte/object density is implausible")
    if measurement["transport_custody_bytes"] <= 0:
        raise ValueError("transport custody measurement is missing")
    component_bytes = [
        measurement["host_state_bytes"],
        measurement["replay_queue_bytes"],
        measurement["subscriber_queue_bytes"],
    ]
    union_bytes = measurement["transport_custody_bytes"]
    if (
        measurement["host_state_objects"] < 4
        or union_bytes < max(component_bytes)
        or union_bytes > sum(component_bytes)
        or (strict_shared and union_bytes >= sum(component_bytes))
    ):
        raise ValueError("transport custody identity accounting drifted")
    terminal_bytes = measurement["terminal_artifact_bytes"]
    terminal_objects = measurement["terminal_artifact_objects"]
    if preterminal:
        if terminal_bytes != 0 or terminal_objects != 0:
            raise ValueError("preterminal custody contains terminal artifacts")
    elif (
        terminal_bytes <= 0
        or terminal_objects <= 0
        or union_bytes >= terminal_bytes
    ):
        raise ValueError("terminal-result path-cut witness is invalid")


def _validate_run_artifact(
    value: object,
    contract: ModuleType,
    *,
    variant: str,
    source_authority: dict[str, object],
    dependency_authority: dict[str, object],
    expected_pycache_prefix: Path,
) -> None:
    if set(source_authority) != {
        "tested_commit",
        "source_files",
        "source_sha256",
        "instrument_sha256",
    }:
        raise ValueError("custody source authority fields do not match schema")
    if type(value) is not dict:
        raise ValueError("custody run artifact must be an object")
    required = {
        "schema_version",
        "gate",
        "corpus_version",
        "dataset_variant",
        "tested_commit",
        "headroom_policy",
        "process_id",
        "module_origins",
        "dependency_authority",
        "runtime",
        "hashes",
        "structural_facts",
        "ordinary",
        "maximum_no_gap",
    }
    if set(value) != required:
        raise ValueError("custody run artifact fields do not match schema")
    if value["schema_version"] != 2:
        raise ValueError("custody run artifact schema version is unsupported")
    if value["gate"] != "SH-G-8 transport custody":
        raise ValueError("custody run artifact gate is invalid")
    if value["corpus_version"] != contract.CORPUS_VERSION:
        raise ValueError("custody run artifact corpus version is invalid")
    if value["dataset_variant"] != variant:
        raise ValueError("custody run artifact dataset variant is invalid")
    if value["tested_commit"] != source_authority.get("tested_commit"):
        raise ValueError("custody run artifact tested commit is invalid")
    if value["headroom_policy"] != contract.HEADROOM_POLICY:
        raise ValueError("custody run artifact headroom policy drifted")
    structural_facts = contract._structural_facts(variant)
    if value["structural_facts"] != structural_facts:
        raise ValueError("custody run artifact structural facts drifted")
    if type(value["process_id"]) is not int or value["process_id"] <= 0:
        raise ValueError("custody run artifact process id is invalid")
    if (
        type(dependency_authority) is not dict
        or set(dependency_authority) != {"root", "files", "sha256"}
        or type(dependency_authority["root"]) is not str
        or type(dependency_authority["files"]) is not dict
        or type(dependency_authority["sha256"]) is not str
        or value["dependency_authority"] != dependency_authority
        or dependency_authority["sha256"]
        != _canonical_hash(dependency_authority["files"])
    ):
        raise ValueError("custody run dependency authority drifted")
    dependency_files = dependency_authority["files"]
    extension_files = (
        {
            name
            for name in dependency_files
            if name.startswith("xxhash/_xxhash") and name.endswith(".pyd")
        }
        if type(dependency_files) is dict
        else set()
    )
    if (
        type(dependency_files) is not dict
        or len(extension_files) != 1
        or set(dependency_files)
        != {"xxhash/__init__.py", "xxhash/version.py"} | extension_files
        or any(
            type(digest) is not str
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            for digest in dependency_files.values()
        )
    ):
        raise ValueError("custody run dependency manifest is invalid")
    expected_origins = {
        name: str((contract._ROOT / relative).resolve())
        for name, relative in contract._MODULE_PATHS.items()
    }
    extension = next(
        name for name in dependency_files if name.startswith("xxhash/_xxhash")
    )
    dependency_root = Path(dependency_authority["root"])
    expected_origins.update(
        {
            "xxhash": str((dependency_root / "xxhash/__init__.py").resolve()),
            "xxhash.version": str(
                (dependency_root / "xxhash/version.py").resolve()
            ),
            "xxhash._xxhash": str((dependency_root / extension).resolve()),
        }
    )
    if value["module_origins"] != expected_origins:
        raise ValueError("custody run module origins drifted")

    runtime = value["runtime"]
    hashes = value["hashes"]
    if type(runtime) is not dict or type(hashes) is not dict:
        raise ValueError("custody run runtime/hash evidence is invalid")
    if set(hashes) != {
        "runtime_sha256",
        "runtime_qualifier_sha256",
        "source_sha256",
        "source_files",
        "corpus_sha256",
        "instrument_sha256",
        "evidence_sha256",
    }:
        raise ValueError("custody run hash fields do not match schema")
    if hashes["runtime_sha256"] != _canonical_hash(runtime):
        raise ValueError("custody run runtime hash does not match")
    if hashes["runtime_qualifier_sha256"] != _canonical_hash(
        _runtime_qualifier(runtime)
    ):
        raise ValueError("custody run runtime qualifier hash does not match")
    if hashes["corpus_sha256"] != _canonical_hash(structural_facts):
        raise ValueError("custody run corpus hash does not match")
    if set(runtime) != {
        "python",
        "version_info",
        "implementation",
        "platform",
        "executable",
        "pointer_bits",
        "py_debug",
        "with_pymalloc_config",
        "allocator_predicate",
        "python_hash_seed",
        "python_malloc",
        "no_site",
        "safe_path",
        "pycache_prefix",
        "pycache_prefix_role",
        "dependency_root",
        "optimize",
        "dev_mode",
        "tracemalloc",
        "qualifier_environment",
        "allocation_method",
    }:
        raise ValueError("custody run runtime fields do not match schema")
    version_info = runtime["version_info"]
    if (
        runtime["implementation"] != "CPython"
        or runtime["python"] != contract.sys.version
        or type(version_info) is not list
        or len(version_info) != 5
        or version_info[:len(LIVE_PYTHON)] != list(LIVE_PYTHON)
        or version_info[3:] != ["final", 0]
        or runtime["pointer_bits"] != 64
        or runtime["py_debug"] != 0
        or not runtime["platform"].startswith("Windows-")
        or runtime["executable"] != str(Path(sys.executable).resolve())
        or runtime["with_pymalloc_config"] is not None
        or runtime["allocator_predicate"]
        != "explicit-pymalloc-on-qualified-Windows-CPython"
        or runtime["python_hash_seed"] != "0"
        or runtime["python_malloc"] != "pymalloc"
        or runtime["no_site"] != 1
        or runtime["safe_path"] is not True
        or runtime["pycache_prefix"]
        != str(expected_pycache_prefix.resolve())
        or runtime["pycache_prefix_role"]
        != "fresh-empty-per-child-outside-source-tree"
        or runtime["dependency_root"] != dependency_authority["root"]
        or runtime["optimize"] != 0
        or runtime["dev_mode"] is not False
        or runtime["tracemalloc"] is not False
        or runtime["qualifier_environment"]
        != {
            "PYTHONHASHSEED": "0",
            "PYTHONMALLOC": "pymalloc",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUTF8": "1",
            "PYTHONPYCACHEPREFIX": str(expected_pycache_prefix.resolve()),
        }
        or runtime["allocation_method"] != contract.ALLOCATION_METHOD
    ):
        raise ValueError(
            "custody run runtime is outside the frozen qualifier: "
            f"{runtime!r}"
        )
    source_files = hashes["source_files"]
    if type(source_files) is not dict or hashes["source_sha256"] != _canonical_hash(
        source_files
    ):
        raise ValueError("custody run source manifest does not match")
    if source_files != source_authority.get("source_files"):
        raise ValueError("custody run source files do not match authority")
    if hashes["source_sha256"] != source_authority.get("source_sha256"):
        raise ValueError("custody run source hash does not match authority")
    if hashes["instrument_sha256"] != source_authority.get(
        "instrument_sha256"
    ):
        raise ValueError("custody run instrument hash does not match")

    ordinary = value["ordinary"]
    maximum = value["maximum_no_gap"]
    if type(ordinary) is not dict or type(maximum) is not dict:
        raise ValueError("custody run fixtures are invalid")
    if hashes["evidence_sha256"] != _canonical_hash(
        {"ordinary": ordinary, "maximum_no_gap": maximum}
    ):
        raise ValueError("custody run evidence hash does not match")
    if set(ordinary) != {
        "emissions",
        "root_container_type",
        "host_states",
        "delivered",
        "no_gap",
        "progress_per_task",
        "ordering",
        "observed_checkpoint_peak",
        "custody_sampling",
        "ordinary_quiescent_peak",
        "terminal_path_cut_witness",
    } or set(maximum) != {
        "emissions",
        "root_container_type",
        "host_states",
        "no_gap",
        "queue_lengths",
        "observed_queue_high_water",
        "custody_sampling",
        "custody",
        "cleanup_delivery",
    }:
        raise ValueError("custody fixture fields do not match schema")
    if ordinary["host_states"] != 4 or maximum["host_states"] != 4:
        raise ValueError("custody host state count drifted")
    if ordinary["root_container_type"] != "collections.deque" or maximum[
        "root_container_type"
    ] != "collections.deque":
        raise ValueError("custody roots are not built-in deques")
    if ordinary["custody_sampling"] != (
        "60 producer-quiescent host snapshots plus terminal projection"
    ) or maximum["custody_sampling"] != (
        "exact producer-quiescent maximum no-Gap shape"
    ):
        raise ValueError("custody sampling description drifted")
    if ordinary.get("emissions") != {"progress": 6_000, "outcomes": 600}:
        raise ValueError("ordinary custody emission facts drifted")
    if ordinary.get("delivered") != {
        "progress": 240,
        "outcomes": 600,
        "terminal_events": 4,
        "terminal_records": 4,
    }:
        raise ValueError("ordinary custody delivery facts drifted")
    if ordinary.get("progress_per_task") != [60, 60, 60, 60]:
        raise ValueError("ordinary custody progress cadence drifted")
    if ordinary.get("ordering") != {
        "event_sequences_strict": True,
        "reliable_ids_exact": True,
        "terminal_order_exact": True,
    }:
        raise ValueError("ordinary custody ordering drifted")
    if ordinary.get("no_gap") is not True:
        raise ValueError("ordinary custody run contains a Gap")
    if maximum.get("emissions") != {"outcomes": 516}:
        raise ValueError("maximum custody emission facts drifted")
    exact_shape = {
        "replay": [128, 128, 128, 128],
        "subscriber": [64, 64, 64, 64],
    }
    if maximum.get("queue_lengths") != exact_shape:
        raise ValueError("maximum custody queue shape drifted")
    if maximum.get("no_gap") is not True:
        raise ValueError("maximum custody run contains a Gap")
    if maximum.get("cleanup_delivery") != {
        "outcomes": 516,
        "outcomes_per_task": [129, 129, 129, 129],
        "terminal_events": 4,
        "terminal_records": 4,
        "terminal_order_exact": True,
        "failed_state_headline_records": 4,
    }:
        raise ValueError("maximum custody cleanup delivery drifted")
    for fixture, field in (
        (ordinary, "observed_checkpoint_peak"),
        (maximum, "observed_queue_high_water"),
    ):
        queue_high_water = fixture.get(field)
        if type(queue_high_water) is not dict or set(queue_high_water) != {
            "replay",
            "subscriber",
        }:
            raise ValueError("custody queue high-water schema drifted")
        for role, expected_maximum in (
            ("replay", 128),
            ("subscriber", 64),
        ):
            evidence = queue_high_water[role]
            if (
                type(evidence) is not dict
                or set(evidence) != {"per_queue", "maximum"}
                or type(evidence["per_queue"]) is not list
                or len(evidence["per_queue"]) != 4
                or any(
                    type(item) is not int or not 0 <= item <= expected_maximum
                    for item in evidence["per_queue"]
                )
                or evidence["maximum"] != max(evidence["per_queue"])
            ):
                raise ValueError("custody queue high-water evidence drifted")
    if maximum["observed_queue_high_water"] != {
        role: {"per_queue": values, "maximum": max(values)}
        for role, values in exact_shape.items()
    }:
        raise ValueError("maximum custody high-water shape drifted")
    if ordinary["observed_checkpoint_peak"] != {
        "replay": {"per_queue": [128, 128, 128, 128], "maximum": 128},
        "subscriber": {"per_queue": [0, 0, 0, 0], "maximum": 0},
    }:
        raise ValueError("ordinary custody checkpoint shape drifted")
    for fixture, field, strict_shared in (
        (ordinary, "ordinary_quiescent_peak", False),
        (maximum, "custody", True),
    ):
        measurement = fixture.get(field)
        _validate_measurement(
            measurement,
            preterminal=True,
            strict_shared=strict_shared,
        )
    witness = ordinary.get("terminal_path_cut_witness")
    if (
        type(witness) is not dict
        or set(witness)
        != {
            "authority",
            "transport_result_exclusion_exercised",
            "measurement",
        }
        or witness["authority"] != "BR-G-45-nonnormative"
        or witness["transport_result_exclusion_exercised"] is not True
    ):
        raise ValueError("terminal-result path-cut witness schema drifted")
    _validate_measurement(
        witness["measurement"],
        preterminal=False,
        strict_shared=False,
    )


def _run_child(
    root: Path,
    output: Path,
    *,
    variant: str,
    tested_commit: str,
    dependency_root: Path,
) -> subprocess.CompletedProcess[str]:
    pycache_prefix = _child_pycache_prefix(root)
    try:
        pycache_prefix.relative_to(REPOSITORY_ROOT.resolve())
    except ValueError:
        pass
    else:
        raise RuntimeError("custody child pycache prefix enters source tree")
    pycache_prefix.mkdir(parents=False, exist_ok=False)
    if any(pycache_prefix.iterdir()):
        raise RuntimeError("custody child pycache prefix is not fresh and empty")
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.upper().startswith("PYTHON")
    }
    environment.update(
        {
            "PYTHONHASHSEED": "0",
            "PYTHONMALLOC": "pymalloc",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUTF8": "1",
            "PYTHONPYCACHEPREFIX": str(pycache_prefix),
        }
    )
    return subprocess.run(
        [
            sys.executable,
            "-P",
            "-S",
            str(CHILD),
            "--root",
            str(root),
            "--output",
            str(output),
            "--variant",
            variant,
            "--tested-commit",
            tested_commit,
            "--dependency-root",
            str(dependency_root.resolve()),
        ],
        cwd=REPOSITORY_ROOT,
        env=environment,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def _child_pycache_prefix(root: Path) -> Path:
    return (root.parent / f"{root.name}-pycache").resolve()
