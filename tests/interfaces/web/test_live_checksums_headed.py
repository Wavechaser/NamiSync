"""Installed checksum cells and open item details before terminal publication."""

import json
from pathlib import Path
from uuid import uuid4

import pytest
import xxhash

from _headed_native import require_absolute_local_test_root, scenario_deadline
from _page_journey import installed_page
from namisync.core.integrity import RecordDisposition
from namisync.interfaces.service import NamiSyncService
from namisync.interfaces.web.paths import AppPaths
from tests.conftest import HeadedInstalledWheel
from tests.interfaces.web._drain_fixtures import _wait_terminal


@pytest.mark.headed
@pytest.mark.background_headed
@pytest.mark.parametrize("mode", ["copy", "update", "baseline", "verify", "rebaseline"])
def test_installed_live_checksums(
    headed_installed_wheel: HeadedInstalledWheel, tmp_path: Path, mode: str,
) -> None:
    data, evidence, source, target = (
        require_absolute_local_test_root(tmp_path.resolve() / name)
        for name in ("data", "evidence", "source", "target")
    )
    for folder in (data, evidence, source, target):
        folder.mkdir()
    paths = AppPaths.from_root(data)
    if mode in {"update", "rebaseline"}:
        root = target if mode == "update" else source
        (root / "item.txt").write_bytes(b"old")
        with NamiSyncService(paths.ledger, paths.history) as service:
            seed = service.start_baseline(root_path=str(root))
            _wait_terminal(service._dispatcher, seed.session_id)
            item, = service._dispatcher.get(seed.session_id).result.items
            assert item.record_disposition is RecordDisposition.APPLIED
            service.close_session(seed.session_id)

    content = b"new contents"
    (source / "item.txt").write_bytes(content)
    digest = xxhash.xxh3_128_hexdigest(content)
    token = uuid4().hex
    title = f"NamiSync Live Checksums {token}"
    args = (
        headed_installed_wheel.python, Path(__file__).with_name("_live_checksums_headed_child.py"),
        "--data-dir", data, "--evidence-dir", evidence, "--screenshot-dir", evidence,
        "--paths", json.dumps({"source": str(source), "target": str(target), "mode": mode,
                               "digest": digest, "ledger": str(paths.ledger)}),
        "--mutex", rf"Local\NamiSync.LiveChecksums.{token}", "--title", title,
    )
    with installed_page(headed_installed_wheel, args, title, evidence, scenario_deadline(90)) as (_, initial):
        report = initial["report"]
    if mode == "rebaseline":
        old = xxhash.xxh3_128_hexdigest(b"old")
        assert report["before"] == {"cell": old[:8], "detail": old}
    else:
        assert report["before"]["cell"] != digest[:8] and report["before"]["detail"] != digest
    assert report["live"] == {"cell": digest[:8], "detail": digest, "selected": True}
    sync = mode in {"copy", "update"}
    assert report["finish"] == {"phase": "execute" if sync else mode, "stored": [digest]}
    if sync:
        assert (target / "item.txt").read_bytes() == content
