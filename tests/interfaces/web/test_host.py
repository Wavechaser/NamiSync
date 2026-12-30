"""Product desktop host startup-order and refusal tests."""

from __future__ import annotations

import ast
import inspect
import json
import re
from pathlib import Path
from textwrap import dedent
from threading import Condition, Event, Lock, Thread, current_thread
from time import monotonic
from types import MappingProxyType, SimpleNamespace

import pytest


from _command_catalog import COMMAND_NAMES
from _startup_test_support import (
    StartupHandshakeDocumentChannel,
    drive_startup_handshake,
    headed_command_extension,
)

import namisync.interfaces.web.host as host
from namisync.interfaces.task_port import BulkTaskCloseItemView, BulkTaskCloseView
from namisync.interfaces.service import DesktopExit
from namisync.interfaces.web.drain import TaskCloseRequestView, TaskSessionReleaseView
from namisync.core.models import VolumeId
from namisync.db.schema import HISTORY_SCHEMA_VERSION
from namisync.interfaces.web.bridge import AdmissionRefused, BridgeDispatcher, NativeFolderDrops
from namisync.interfaces.web.commands import (
    CommandSpec,
    CommandResponsePolicy,
    PickerUnavailableError,
)
from namisync.interfaces.web.document_channel import (
    DocumentChannel,
    DocumentPostKind,
)
from namisync.interfaces.web.host import (
    DesktopInstanceAdmission,
    DesktopInstanceIdentity,
    DesktopInstanceLease,
    run_desktop,
)
from namisync.interfaces.web.paths import AppPaths
from namisync.interfaces.web.readiness import (
    CommandPhase,
    DesktopReadinessGate,
    DesktopStartupError,
    ReadinessContext,
)
from namisync.workflows import (
    LocationBinding,
    LocationCandidate,
    LocationCandidateResult,
    LocationCandidateState,
)


@pytest.mark.parametrize("command,disposition,collects", [
    ("release_terminal_session", None, True),
    ("close_task", "closed", True),
    ("close_task", "pending", False),
])
@pytest.mark.parametrize("collection_fails", [False, True])
def test_native_collection_follows_only_successful_settlement(
    command, disposition, collects, collection_fails,
) -> None:
    task_id, session_id = "task-" + "1" * 32, "2" * 32
    calls = []
    result = (TaskSessionReleaseView(task_id, session_id)
              if command == "release_terminal_session"
              else TaskCloseRequestView(task_id, session_id, disposition))

    def settle(*identity):
        assert identity == ((task_id, session_id, 1) if command == "release_terminal_session" else (task_id, session_id))
        calls.append("settled")
        return result

    def collect():
        calls.append("collect")
        if collection_fails:
            raise RuntimeError("native collection failed")

    commands = host._production_commands(
        picker=lambda: None, slots=host._folder_slots(),
        service=object(),
        registry=SimpleNamespace(release_terminal_session=settle, request_task_close=settle),
        cosmetics=_unused_cosmetics(), startup_gate=_startup_gate(), task_settled=collect,
    )
    observed = commands[command].invoke(
        {"task_id": task_id, "session_id": session_id,
         **({"terminal_revision": 1} if command == "release_terminal_session" else {})}, context=_OPEN_CONTEXT,
    )
    assert observed is result
    assert calls == (["settled", "collect"] if collects else ["settled"])


@pytest.mark.parametrize("command", ["release_terminal_session", "close_task"])
def test_failed_settlement_does_not_collect(command: str) -> None:
    def fail(*_identity):
        raise RuntimeError("settlement remains pending")

    commands = host._production_commands(
        picker=lambda: None, slots=host._folder_slots(),
        service=object(),
        registry=SimpleNamespace(release_terminal_session=fail, request_task_close=fail),
        cosmetics=_unused_cosmetics(), startup_gate=_startup_gate(),
        task_settled=lambda: pytest.fail("failed settlement collected"),
    )
    with pytest.raises(RuntimeError, match="settlement remains pending"):
        commands[command].invoke(
            {"task_id": "task-" + "1" * 32, "session_id": "2" * 32,
             **({"terminal_revision": 1} if command == "release_terminal_session" else {})},
            context=_OPEN_CONTEXT,
        )


@pytest.mark.parametrize("dispositions,collects", [
    (("closed", "kept", "closed", "failed"), True),
    (("kept", "failed"), False),
])
def test_bulk_close_collects_once_however_many_tasks_it_closed(dispositions, collects) -> None:
    proposed = tuple((f"task-{index:032x}", None) for index in range(len(dispositions)))
    calls = []

    def close(tasks):
        assert tasks == proposed
        calls.append("settled")
        return BulkTaskCloseView(tuple(
            BulkTaskCloseItemView(*task, disposition)
            for task, disposition in zip(tasks, dispositions, strict=True)))

    commands = host._production_commands(
        picker=lambda: None, slots=host._folder_slots(), service=object(), registry=SimpleNamespace(close_tasks=close),
        cosmetics=_unused_cosmetics(), startup_gate=_startup_gate(),
        task_settled=lambda: calls.append("collect"),
    )
    commands["close_tasks"].invoke(
        {"tasks": [{"task_id": task_id, "session_id": None} for task_id, _ in proposed]},
        context=_OPEN_CONTEXT)
    assert calls == ["settled", *(["collect"] if collects else [])]


def test_packaged_app_icon_frames_decode_on_windows() -> None:
    import ctypes
    import struct

    icon = Path(__file__).parents[3] / "namisync/interfaces/branding/namisync.ico"
    data = icon.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    expected = {16, 20, 24, 32, 40, 48, 64, 128, 256}
    sizes = set()
    native = ctypes.WinDLL("user32", use_last_error=True)
    native.CreateIconFromResourceEx.argtypes = (
        ctypes.c_void_p, ctypes.c_ulong, ctypes.c_bool, ctypes.c_ulong,
        ctypes.c_int, ctypes.c_int, ctypes.c_uint,
    )
    native.CreateIconFromResourceEx.restype = ctypes.c_void_p
    native.DestroyIcon.argtypes = (ctypes.c_void_p,)
    for index in range(count):
        width, height, _, _, _, _, length, offset = struct.unpack_from(
            "<BBBBHHII", data, 6 + index * 16,
        )
        width, height = width or 256, height or 256
        assert width == height
        assert offset >= 6 + count * 16 and offset + length <= len(data)
        frame = ctypes.create_string_buffer(data[offset:offset + length])
        handle = native.CreateIconFromResourceEx(
            frame, length, True, 0x00030000, width, height, 0,
        )
        assert handle, ctypes.get_last_error()
        native.DestroyIcon(handle)
        sizes.add(width)
    assert count == len(expected)
    assert sizes == expected


def test_host_passes_reviewed_icon_to_native_start(monkeypatch: pytest.MonkeyPatch) -> None:
    from namisync.interfaces.web import bridge

    captured = {}
    monkeypatch.setattr(bridge, "start_edge_chromium", lambda module, **kw: captured.update(kw))
    host._start_webview(object(), on_initialized=lambda: None, storage_path="isolated")
    assert Path(captured["icon"]).name == "namisync.ico"
    assert Path(captured["icon"]).is_file()
    assert captured["storage_path"] == "isolated"


def test_shell_identity_is_set_before_host_preparation(monkeypatch: pytest.MonkeyPatch) -> None:
    from namisync.interfaces.web import bridge

    calls = []

    class SetIdentity:
        def __call__(self, value):
            calls.append(value)
            return 0

    native = SimpleNamespace(SetCurrentProcessExplicitAppUserModelID=SetIdentity())
    monkeypatch.setattr(host.ctypes, "WinDLL", lambda name: native)
    monkeypatch.setattr(bridge, "prepare_pywebview_host", lambda module: calls.append("prepare"))
    host._prepare_webview_host(object())
    assert calls == ["NamiSync.Desktop", "prepare"]

_OPEN_CONTEXT = ReadinessContext(CommandPhase.OPEN, 0)
_REAL_CONFIGURE_WINDOW_FRAME = host._configure_window_frame


def test_task_registry_composition_preserves_one_argument_constructor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import namisync.interfaces.web.drain as drain_module

    registry = object()
    service = object()
    constructed: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setenv("PYTHONMALLOC", "malloc")

    def construct(*args, **kwargs) -> object:
        constructed.append((args, kwargs))
        return registry

    monkeypatch.setattr(
        drain_module,
        "TaskRegistry",
        construct,
    )

    assert host._task_registry(service) is registry
    assert constructed == [((service,), {})]


def test_desktop_service_uses_no_adapter_attachment_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.interfaces import service as service_module

    constructed: list[tuple[tuple[object, ...], dict[str, object]]] = []
    sentinel = object()

    def construct(*args, **kwargs):
        constructed.append((args, kwargs))
        return sentinel

    monkeypatch.setattr(service_module, "NamiSyncService", construct)
    paths = AppPaths.from_root(tmp_path / "app")

    assert host._create_service(paths) is sentinel
    assert constructed == [
        (
            (paths.ledger, paths.history),
            {
                "settings_path": paths.settings,
            },
        )
    ]


class _Hook:
    def __init__(self) -> None:
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self

    def emit(self) -> list[object]:
        return [handler() for handler in tuple(self.handlers)]


class _Window:
    def __init__(self) -> None:
        self.real_url = "http://127.0.0.1:41700/assets/index.html"
        self._callbacks: dict[str, object] = {}
        self.events = SimpleNamespace(
            before_load=_Hook(),
            before_show=_Hook(),
            closing=_Hook(),
            loaded=_Hook(),
        )
        self.destroy_count = 0
        self.destroyed = Event()
        self.exposed_functions: tuple[object, ...] = ()
        self.evaluate_js = lambda *_args, **_kwargs: None
        self.run_js = lambda *_args, **_kwargs: None

    def expose(self, *functions: object) -> None:
        self.exposed_functions = functions

    def destroy(self) -> None:
        self.destroy_count += 1
        self.destroyed.set()


class _Webview:
    def __init__(self, order: list[object]) -> None:
        self.order = order
        self.window = _Window()

    def create_window(
        self,
        title: str,
        url: str,
        *,
        js_api: object,
        background_color: str,
        transparent: bool,
        width: int,
        height: int,
        min_size: tuple[int, int],
    ):
        self.order.append(
            (
                "create_window",
                title,
                url,
                js_api,
                background_color,
                transparent,
                width,
                height,
                min_size,
            )
        )
        return self.window


class _Document:
    def __init__(self) -> None:
        self.is_attached = False
        self.attachment_error: str | None = None
        self.replacement_handler = None

    def _set_replacement_handler(self, handler) -> None:
        self.replacement_handler = handler

    def emit_replacement(self) -> None:
        assert self.replacement_handler is not None
        self.replacement_handler()


class _Service:
    def prepare_desktop_exit(self):
        return DesktopExit()

    def quiesce_queue(self):
        pass

    def prepare_recovery(self, path, confirm, order):
        return lambda: None

    def discard_repair_blockers(self, confirm):
        pass

    def restore_tasks(self):
        return ()

    def save_task_release(self, *args):
        pass

    def __init__(
        self,
        order: list[object],
        *,
        state: str = "ready",
        close_error: Exception | None = None,
    ) -> None:
        self.order = order
        self.state = state
        self.close_error = close_error

    def validate_database_contracts(self):
        self.order.append("validate_databases")
        return self._contract()

    def adopt_database_contracts(self):
        self.order.append("adopt_databases")
        return self._contract()

    def _contract(self):
        return SimpleNamespace(
            state=self.state,
            reason="history-contract" if self.state == "refused" else None,
            guidance=(
                "Reset both database files together."
                if self.state == "refused"
                else None
            ),
        )

    def initialize_database_contracts(self):
        self.order.append("initialize_databases")
        self.state = "ready"
        return SimpleNamespace(state="ready", reason=None, guidance=None)

    def desktop_refusal(self, contract):
        return contract.guidance or ""

    def finish_maintenance(self, waiting):
        """No database work runs here."""

    def start_auto_prune(self):
        """No History in this host double."""

    def admit_location_candidate(self, candidate):
        root = candidate.path
        assert root is not None
        return LocationCandidateResult(
            candidate,
            LocationCandidateState.RESOLVED,
            LocationBinding(VolumeId("serial", "NTFS"), "", root, (root,), False),
            root,
        )

    def close(self):
        self.order.append("service.close")
        if self.close_error is not None:
            raise self.close_error
        return SimpleNamespace(complete=True, unfinished=(), custody_released=True)


class _LeaseNative:
    def __init__(
        self,
        order: list[object],
        error: Exception | None = None,
    ) -> None:
        self.order = order
        self.error = error

    def close_handle(self, handle: object) -> None:
        self.order.append(("lease.close", handle))
        if self.error is not None:
            raise self.error


def _identity() -> DesktopInstanceIdentity:
    return DesktopInstanceIdentity(
        r"Local\NamiSync.Test.Host",
        "NamiSync Test Host",
    )


def _primary(
    order: list[object],
    lease_error: Exception | None = None,
) -> DesktopInstanceAdmission:
    lease = DesktopInstanceLease("owned", _LeaseNative(order, lease_error))
    return DesktopInstanceAdmission(lease, False, None)


def _startup_gate() -> DesktopReadinessGate:
    return DesktopReadinessGate(lambda _seconds, _callback: lambda: None)


def _unused_cosmetics() -> object:
    return SimpleNamespace(
        read_section=lambda *_args, **_kwargs: pytest.fail(
            "unexpected cosmetic state read"
        ),
        replace_section=lambda *_args, **_kwargs: pytest.fail(
            "unexpected cosmetic state replacement"
        ),
    )


def test_shared_host_handshake_driver_owns_one_complete_generation() -> None:
    gate = _startup_gate()
    window = _Window()
    window.startup_gate = gate
    order: list[str] = []
    opened: list[bool] = []
    original_shell = gate.acknowledge_shell
    original_echo = gate.acknowledge_echo
    gate.acknowledge_shell = lambda generation: (
        order.append("shell"),
        original_shell(generation),
    )[-1]
    gate.acknowledge_echo = lambda generation, challenge: (
        order.append("echo"),
        original_echo(generation, challenge),
    )[-1]
    window.events.before_load += lambda: order.append("before_load")
    window.events.before_load += gate.begin_generation
    window.events.before_load += lambda: StartupHandshakeDocumentChannel(window)
    window.events.loaded += lambda: order.append("loaded")
    window.events.loaded += gate.native_loaded
    gate.bind(
        request_surface_settlement=lambda callback: callback(None),
        request_challenge_post=lambda _generation, challenge, callback: (
            order.append("challenge_post"),
            window._startup_test_channel.post(
                {"kind": "namisync.readiness.v1", "challenge": challenge},
                still_current=lambda: True,
                completion=callback,
            ),
        )[-1],
        open_desktop=lambda _generation: (
            order.append("open") or opened.append(True) or True
        ),
        refuse_desktop=lambda error: pytest.fail(str(error)),
    )

    drive_startup_handshake(window)

    channel = window._startup_test_channel
    assert type(channel) is StartupHandshakeDocumentChannel
    assert len(channel.posts) == 1
    assert opened == [True]
    assert order == [
        "before_load",
        "shell",
        "loaded",
        "challenge_post",
        "echo",
        "open",
    ]
    assert gate.is_open()


def test_shared_host_handshake_channel_rejects_nonreadiness_and_extra_posts() -> None:
    window = SimpleNamespace()
    channel = StartupHandshakeDocumentChannel(window)

    with pytest.raises(AssertionError, match="non-readiness"):
        channel.post(
            {"kind": "namisync.appearance.v2", "challenge": "a" * 32},
            still_current=lambda: pytest.fail("unexpected currentness check"),
            completion=lambda _error: pytest.fail("unexpected completion"),
        )
    channel.post(
        {"kind": "namisync.readiness.v1", "challenge": "a" * 32},
        still_current=lambda: True,
        completion=lambda error: error is None,
    )
    with pytest.raises(AssertionError, match="more than one"):
        channel.post(
            {"kind": "namisync.readiness.v1", "challenge": "b" * 32},
            still_current=lambda: True,
            completion=lambda _error: pytest.fail("unexpected completion"),
        )
    assert channel.take()["challenge"] == "a" * 32


def test_shared_host_rpc_driver_uses_fresh_workers_and_propagates_errors() -> None:
    from _startup_test_support import _dispatch

    workers = []
    receipts = []

    def dispatch(command_json):
        if command_json.startswith("ack:"):
            receipts.append(command_json[4:])
            return True
        workers.append(current_thread())
        return {
            "transport_version": 1,
            "response_token": "f" * 32,
            "response": json.loads(command_json)["command"],
        }

    for command in ("shell_ready", "readiness_echo"):
        assert _dispatch(
            dispatch, request_id="a" * 32, command=command, payload={}
        ) == command
    assert len(set(workers)) == 2
    assert all(type(worker) is Thread and not worker.is_alive() for worker in workers)
    assert receipts == ["f" * 32, "f" * 32]

    original = RuntimeError("fixture failure")

    def fail(_command_json):
        raise original

    with pytest.raises(RuntimeError) as caught:
        _dispatch(fail, request_id="b" * 32, command="shell_ready", payload={})
    assert caught.value is original


def test_shared_headed_composition_preserves_specs_gate_and_immutability() -> None:
    production_spec = object()
    extension_spec = object()
    production = {"production": production_spec}
    picker = object()
    slots = object()
    registry = object()
    service = object()
    cosmetics = object()
    gate = object()
    document = object()
    calls: list[tuple[object, ...]] = []
    combined_holder: list[object] = []

    def production_commands(**dependencies: object) -> object:
        calls.append(("commands", dependencies))
        return production

    def bridge_dispatcher(
        actual_document: object,
        commands: object,
        startup_gate: object,
    ) -> object:
        calls.append(("dispatcher", actual_document, commands, startup_gate))
        combined_holder.append(commands)
        return "dispatcher"

    host_seam = SimpleNamespace(
        _production_commands=production_commands,
        _bridge_dispatcher=bridge_dispatcher,
    )
    with headed_command_extension(
        host_seam,
        lambda actual_document, actual_registry: (
            calls.append(("extension", actual_document, actual_registry))
            or {"test_probe": extension_spec}
        ),
    ):
        observed = host_seam._production_commands(
            picker=picker,
            slots=slots,
            service=service,
            registry=registry,
            cosmetics=cosmetics,
            startup_gate=gate,
        )
        assert observed is production
        assert host_seam._bridge_dispatcher(document, observed, gate) == "dispatcher"

    combined = combined_holder[0]
    assert type(combined) is MappingProxyType
    assert combined["production"] is production_spec
    assert combined["test_probe"] is extension_spec
    with pytest.raises(TypeError):
        combined["unexpected"] = object()
    assert calls == [
        (
            "commands",
            {
                "picker": picker,
                "slots": slots,
                "registry": registry,
                "service": service,
                "cosmetics": cosmetics,
                "startup_gate": gate,
            },
        ),
        ("extension", document, registry),
        ("dispatcher", document, combined, gate),
    ]


def test_shared_headed_composition_refuses_collision_before_dispatch() -> None:
    production = {"test_probe": object()}
    dispatched: list[bool] = []
    gate = object()
    host_seam = SimpleNamespace(
        _production_commands=lambda **_dependencies: production,
        _bridge_dispatcher=lambda *_args: dispatched.append(True),
    )
    with headed_command_extension(
        host_seam,
        lambda _document, _registry: {"test_probe": object()},
    ):
        observed = host_seam._production_commands(
            picker=object(),
            slots=object(),
            service=object(),
            registry=object(),
            cosmetics=object(),
            startup_gate=gate,
        )
        with pytest.raises(RuntimeError, match="collides with production"):
            host_seam._bridge_dispatcher(object(), observed, gate)

    assert dispatched == []


_DATABASE_STEPS = frozenset({
    "validate_databases",
    "initialize_databases",
    "upgrade_databases",
    "path_lease.bind_databases",
    "adopt_databases",
})


def _database_steps(labels: list[object]) -> list[object]:
    """The startup database worker's steps, in their order."""

    return [label for label in labels if label in _DATABASE_STEPS]


def _patch_primary(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    database_state: str = "ready",
    configure_security=None,
    start=None,
    close_error: Exception | None = None,
    lease_error: Exception | None = None,
) -> tuple[AppPaths, list[object], _Webview, _Document, list[str]]:
    paths = AppPaths.from_root(tmp_path / "app")
    monkeypatch.setattr(host, "_has_standard_process_token", lambda: True)
    order: list[object] = []
    reports: list[str] = []
    webview = _Webview(order)
    monkeypatch.setattr(host, "_exit_page", lambda *_args, **_kwargs: SimpleNamespace(
        Wait=lambda _ms: True, Result="0",
    ))
    document = _Document()
    path_lease = SimpleNamespace(
        bind_databases=lambda: order.append("path_lease.bind_databases"),
        close=lambda: order.append("path_lease.close"),
    )
    monkeypatch.setattr(
        AppPaths,
        "acquire_lease",
        lambda self: order.append("path_lease.acquire") or path_lease,
    )
    service = _Service(
        order,
        state=database_state,
        close_error=close_error,
    )

    class Cosmetics:
        def __init__(self) -> None:
            self.closed = False

        def close(self) -> None:
            self.closed = True
            order.append("cosmetics.close")

    cosmetics = Cosmetics()
    webview.cosmetics = cosmetics
    monkeypatch.setattr(
        host,
        "acquire_desktop_instance",
        lambda identity, native=None: order.append(("acquire", identity, native))
        or _primary(order, lease_error),
    )
    monkeypatch.setattr(
        host,
        "_configure_logging",
        lambda actual: order.append(("configure_logging", actual)),
    )
    monkeypatch.setattr(
        host,
        "_load_webview",
        lambda: order.append("import_webview") or webview,
    )
    monkeypatch.setattr(
        host,
        "_log_startup_dependencies",
        lambda: order.append("log_dependencies"),
    )
    monkeypatch.setattr(
        host,
        "_prepare_webview_host",
        lambda actual: order.append(("prepare_webview", actual)),
    )
    monkeypatch.setattr(
        host,
        "_create_service",
        lambda actual: order.append(("create_service", actual)) or service,
    )
    monkeypatch.setattr(
        host,
        "_ui_state_owner",
        lambda actual: order.append(("ui_state_owner", actual, cosmetics))
        or cosmetics,
    )
    initial_appearance = object()
    monkeypatch.setattr(
        host,
        "_read_initial_appearance",
        lambda actual: order.append(
            ("read_initial_appearance", actual, initial_appearance)
        )
        or initial_appearance,
    )
    monkeypatch.setattr(
        host,
        "_pending_document",
        lambda: order.append("pending_document") or document,
    )
    slots = SimpleNamespace()
    registry = SimpleNamespace(
        set_feedback=lambda feedback: setattr(registry, "feedback", feedback),
        bind_recovery_order=lambda saved: lambda: saved,
        restore_tasks=lambda: setattr(registry, "at_restore", registry.feedback),
        begin_close=lambda: order.append("registry.begin_close"),
    )
    commands = SimpleNamespace()
    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("reject_dispatch"),
        wait_for_handlers=lambda: order.append("wait_handlers"),
        _bind_document_channel=lambda channel: order.append(
            ("bind_document_channel", channel)
        ),
        _retire_document_responses=lambda: order.append(
            "retire_document_responses"
        ),
        dispatch=lambda _body: None,
    )

    class Picker:
        def __init__(self, actual_webview: object) -> None:
            order.append(("native_picker", actual_webview))

        def bind(self, window: object) -> None:
            order.append(("bind_picker", window))

    monkeypatch.setattr(
        host,
        "_folder_slots",
        lambda: order.append(("folder_slots", slots)) or slots,
    )
    monkeypatch.setattr(
        host,
        "_task_registry",
        lambda actual: order.append(("task_registry", actual, registry))
        or registry,
    )
    monkeypatch.setattr(host, "_NativeFolderPicker", Picker)
    monkeypatch.setattr(NativeFolderDrops, "attach", lambda _self, _window, _url: None)
    monkeypatch.setattr(
        host,
        "_production_commands",
        lambda **dependencies: (
            setattr(webview, "startup_gate", dependencies["startup_gate"]),
            setattr(webview.window, "startup_gate", dependencies["startup_gate"]),
            order.append(("production_commands", dependencies, commands)),
            commands,
        )[-1],
    )
    monkeypatch.setattr(
        host,
        "_bridge_dispatcher",
        lambda actual_document, actual_commands, _startup_gate: order.append(
            (
                "bridge_dispatcher",
                actual_document,
                actual_commands,
                dispatcher,
            )
        )
        or dispatcher,
    )
    monkeypatch.setattr(
        host,
        "_packaged_index_path",
        lambda: order.append("packaged_index") or "installed/assets/index.html",
    )
    monkeypatch.setattr(
        host,
        "_opaque_window_background",
        lambda actual: order.append(
            ("opaque_background", actual)
        )
        or "#F3F3F3",
    )

    def default_security(window, url, actual_document, renderer_callback):
        order.append(("configure_security", window, url, actual_document))
        actual_document.is_attached = True
        renderer_callback("150.0.0.0")

    monkeypatch.setattr(
        host,
        "_configure_window_security",
        default_security if configure_security is None else configure_security,
    )

    class Appearance:
        def request_initial_surface_settlement(self, callback) -> None:
            callback(None)

        def close(self) -> None:
            order.append("appearance.close")

    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda window, actual_cosmetics, actual_initial: order.append(
            (
                "configure_appearance",
                window,
                actual_cosmetics,
                actual_initial,
            )
        )
        or Appearance(),
    )
    monkeypatch.setattr(
        host,
        "_configure_window_frame",
        lambda window, appearance: order.append(
            ("configure_frame", window, appearance)
        )
        or object(),
    )

    monkeypatch.setattr(host, "_document_channel", StartupHandshakeDocumentChannel)
    monkeypatch.setattr(
        host,
        "_bind_document_origin",
        lambda actual, url: order.append(("bind_origin", actual, url)),
    )
    monkeypatch.setattr(
        host,
        "_log_startup_renderer",
        lambda value: order.append(("renderer", value)),
    )

    def default_start(
        actual_webview,
        *,
        on_initialized,
        storage_path,
    ) -> None:
        order.append(("start", actual_webview, storage_path))
        on_initialized()

    monkeypatch.setattr(
        host,
        "_start_webview",
        default_start if start is None else start,
    )
    monkeypatch.setattr(
        host,
        "_shutdown_logging",
        lambda: order.append("shutdown_logging"),
    )
    monkeypatch.setattr(
        host,
        "_render_close_status",
        lambda _window, phase: order.append(("close_status", phase.value)),
    )
    monkeypatch.setattr(
        host,
        "_show_retry_close_prompt",
        lambda _title: pytest.fail("unexpected close retry prompt"),
    )
    monkeypatch.setattr(
        host,
        "_log_cleanup_failure",
        lambda event, error, **options: order.append(
            (
                "cleanup_failure",
                event,
                type(error).__name__,
                options.get("log_path"),
            )
        ),
    )
    return paths, order, webview, document, reports


def test_host_prepares_before_create_and_starts_only_edge(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, order, webview, document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        database_state="fresh",
    )
    identity = _identity()

    result = run_desktop(paths, identity, startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert document.is_attached
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    # The database worker starts just before the webview and overlaps its
    # initialization, so its steps are checked apart from the host's order.
    assert _database_steps(labels) == [
        "validate_databases",
        "initialize_databases",
        "path_lease.bind_databases",
        "adopt_databases",
    ]
    database_indexes = [
        index for index, label in enumerate(labels) if label in _DATABASE_STEPS
    ]
    assert labels.index("bind_picker") < database_indexes[0]
    assert database_indexes[-1] < labels.index("reject_dispatch")
    assert [label for label in labels if label not in _DATABASE_STEPS] == [
        "acquire",
        "path_lease.acquire",
        "configure_logging",
        "import_webview",
        "log_dependencies",
        "prepare_webview",
        "create_service",
        "task_registry",
        "ui_state_owner",
        "read_initial_appearance",
        "pending_document",
        "folder_slots",
        "native_picker",
        "production_commands",
        "bridge_dispatcher",
        "packaged_index",
        "opaque_background",
        "create_window",
        "bind_picker",
        "start",
        "bind_origin",
        "configure_security",
        "renderer",
        "configure_appearance",
        "configure_frame",
        "reject_dispatch",
        "registry.begin_close",
        "wait_handlers",
        "service.close",
        "appearance.close",
        "cosmetics.close",
        "shutdown_logging",
        "path_lease.close",
        "lease.close",
    ]
    created = next(item for item in order if isinstance(item, tuple) and item[0] == "create_window")
    assert created[1] == identity.window_title
    assert created[2] == "installed/assets/index.html"
    slots_entry = next(item for item in order if item[0] == "folder_slots")
    commands_entry = next(
        item for item in order if item[0] == "production_commands"
    )
    bridge_entry = next(
        item for item in order if item[0] == "bridge_dispatcher"
    )
    assert commands_entry[1]["slots"] is slots_entry[1]
    _, service, registry = next(item for item in order if item[0] == "task_registry")
    assert registry.at_restore is registry.feedback
    assert commands_entry[1]["registry"] is registry
    assert commands_entry[1]["service"] is service
    owner_entry = next(item for item in order if item[0] == "ui_state_owner")
    initial_entry = next(
        item for item in order if item[0] == "read_initial_appearance"
    )
    background_entry = next(
        item for item in order if item[0] == "opaque_background"
    )
    appearance_entry = next(
        item for item in order if item[0] == "configure_appearance"
    )
    assert owner_entry[1] == paths.ui_state
    assert commands_entry[1]["cosmetics"] is owner_entry[2]
    assert initial_entry[1] is owner_entry[2]
    assert background_entry[1] is initial_entry[2]
    assert appearance_entry[2] is owner_entry[2]
    assert appearance_entry[3] is initial_entry[2]
    assert bridge_entry[2] is commands_entry[2]
    assert created[3] is None
    assert created[4] == "#F3F3F3"
    assert created[5] is False
    assert created[6] == 1280
    assert created[7] == 800
    assert created[8] == (1024, 640)
    assert len(webview.window.exposed_functions) == 1
    exposed_dispatch = webview.window.exposed_functions[0]
    assert exposed_dispatch.__name__ == "dispatch"
    started = next(item for item in order if isinstance(item, tuple) and item[0] == "start")
    assert started[1] is webview
    assert started[2] == str(paths.webview2)


def test_br_g_32_native_folder_picker_is_late_bound_and_uses_public_api() -> None:
    folder_kind = object()
    calls: list[tuple[object, ...]] = []
    selected: object = (r"C:\private\selected",)

    def create_file_dialog(kind: object, *, allow_multiple: bool) -> object:
        calls.append((kind, allow_multiple))
        return selected

    window = SimpleNamespace(create_file_dialog=create_file_dialog)
    webview = SimpleNamespace(FileDialog=SimpleNamespace(FOLDER=folder_kind))
    picker = host._NativeFolderPicker(webview)

    with pytest.raises(RuntimeError, match="not bound"):
        picker()

    picker.bind(window)
    assert picker() == (r"C:\private\selected",)
    assert calls == [(folder_kind, False)]

    selected = None
    assert picker() is None
    assert calls == [(folder_kind, False), (folder_kind, False)]
    with pytest.raises(RuntimeError, match="already bound"):
        picker.bind(window)

    source = Path(host.__file__).read_text(encoding="utf-8")
    assert "webview.platforms" not in source
    assert "webview.platforms.edgechromium" not in source


def test_br_g_32_native_folder_picker_is_nonblocking_single_flight() -> None:
    from dataclasses import replace

    entered = Event()
    release = Event()
    active_lock = Lock()
    active = 0
    maximum_active = 0
    calls = 0

    def create_file_dialog(kind: object, *, allow_multiple: bool):
        nonlocal active, maximum_active, calls
        assert kind is folder_kind
        assert allow_multiple is False
        with active_lock:
            calls += 1
            active += 1
            maximum_active = max(maximum_active, active)
        try:
            entered.set()
            if calls == 1:
                assert release.wait(2.0)
            return (r"C:\private\selected",)
        finally:
            with active_lock:
                active -= 1

    class Slots:
        def store(self, candidate, *, purpose: str, display=None) -> tuple[str, str]:
            assert candidate == replace(LocationCandidate.literal(r"C:\private\selected"),
                                        expected_location=(VolumeId("serial", "NTFS"), ""))
            assert purpose == "source"
            assert display == r"C:\private\selected"
            return "slot-" + "1" * 32, display

        def resolve_pair(self, source_id: str, target_id: str):
            raise AssertionError((source_id, target_id))

    folder_kind = object()
    webview = SimpleNamespace(FileDialog=SimpleNamespace(FOLDER=folder_kind))
    picker = host._NativeFolderPicker(webview)
    picker.bind(SimpleNamespace(create_file_dialog=create_file_dialog))
    service = _Service([])
    commands = host._production_commands(
        picker=picker,
        slots=Slots(),
        service=service,
        registry=host._task_registry(service),
        cosmetics=_unused_cosmetics(),
        startup_gate=_startup_gate(),
    )
    first: list[object] = []
    worker = Thread(
        target=lambda: first.append(
            commands["pick_folder"].invoke(
                {"purpose": "source"},
                context=_OPEN_CONTEXT,
            )
        )
    )
    worker.start()
    assert entered.wait(1.0)

    with pytest.raises(PickerUnavailableError):
        commands["pick_folder"].invoke(
            {"purpose": "source"},
            context=_OPEN_CONTEXT,
        )
    assert maximum_active == 1

    release.set()
    worker.join(2.0)
    assert not worker.is_alive()
    assert first == [{
        "purpose": "source",
        "state": "resolved",
        "choice_id": "slot-" + "1" * 32,
        "continuation_id": None,
        "display": r"C:\private\selected",
        "location_id": None,
        "candidates": [],
        "detail": None,
    }]

    assert commands["pick_folder"].invoke(
        {"purpose": "source"},
        context=_OPEN_CONTEXT,
    ) == {
        "purpose": "source",
        "state": "resolved",
        "choice_id": "slot-" + "1" * 32,
        "continuation_id": None,
        "display": r"C:\private\selected",
        "location_id": None,
        "candidates": [],
        "detail": None,
    }
    assert calls == 2
    assert maximum_active == 1


@pytest.mark.parametrize(
    "outcome",
    [None, SystemExit("private native termination")],
)
def test_br_g_32_native_folder_picker_releases_single_flight_on_every_exit(
    outcome: object,
) -> None:
    calls = 0
    folder_kind = object()

    def create_file_dialog(kind: object, *, allow_multiple: bool):
        nonlocal calls
        assert kind is folder_kind
        assert allow_multiple is False
        calls += 1
        if calls == 1:
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        return (r"C:\private\later",)

    picker = host._NativeFolderPicker(
        SimpleNamespace(FileDialog=SimpleNamespace(FOLDER=folder_kind))
    )
    picker.bind(SimpleNamespace(create_file_dialog=create_file_dialog))

    if isinstance(outcome, BaseException):
        with pytest.raises(type(outcome)):
            picker()
    else:
        assert picker() is None
    assert picker() == (r"C:\private\later",)
    assert calls == 2


def test_br_g_32_host_exposes_only_dispatch_through_function_table() -> None:
    document = SimpleNamespace(require_trusted=lambda: None)
    slots = host._folder_slots()
    service = _Service([])
    commands = host._production_commands(
        picker=lambda: None,
        slots=slots,
        service=service,
        registry=host._task_registry(service),
        cosmetics=_unused_cosmetics(),
        startup_gate=_startup_gate(),
    )
    dispatcher = host._bridge_dispatcher(
        document,
        commands,
        _startup_gate(),
    )

    assert tuple(commands) == COMMAND_NAMES
    assert tuple(dispatcher._commands) == COMMAND_NAMES
    window = SimpleNamespace(
        _js_api=None,
        _functions={},
        _callbacks={},
        evaluate_js=lambda *_args, **_kwargs: None,
        expose=lambda *functions: window._functions.update(
            {function.__name__: function for function in functions}
        ),
    )

    host._expose_bridge_api(window, dispatcher)

    assert window._js_api is None
    assert tuple(window._functions) == ("dispatch",)
    responses = []
    worker = Thread(
        target=lambda: responses.append(window._functions["dispatch"]("{}"))
    )
    worker.start()
    worker.join(1.0)
    assert not worker.is_alive()
    assert len(responses) == 1
    native_response = responses[0]
    assert native_response["transport_version"] == 1
    assert native_response["response"] == dispatcher.dispatch("{}")
    response_token = native_response["response_token"]
    assert isinstance(response_token, str)
    assert window._functions["dispatch"](f"ack:{response_token}") is True
    dispatcher.wait_for_handlers(1.0)
    assert set(window._functions) == {"dispatch"}


def test_pywebview_synchronous_callback_cells_are_not_retained() -> None:
    from webview.util import js_bridge_call
    from webview.window import Window

    window = SimpleNamespace(
        _callbacks={},
        _functions={},
        _js_api=None,
        gui=SimpleNamespace(renderer="edgechromium", evaluate_js=lambda *_args: None),
        uid="callback-test",
        evaluate_js=lambda *_args, **_kwargs: None,
        expose=lambda *_functions: None,
    )
    host._expose_bridge_api(window, object())
    evaluate = inspect.unwrap(Window.evaluate_js)

    for _ in range(128):
        assert evaluate(window, "null") is None
    assert window._callbacks == {}

    observed = []
    assert evaluate(window, "Promise.resolve(null)", callback=observed.append) is None
    assert len(window._callbacks) == 1
    callback_id = next(iter(window._callbacks))
    js_bridge_call(window, "pywebviewAsyncCallback", '{"value":1}', callback_id)
    assert observed == [{"value": 1}]
    assert window._callbacks == {}

    def failed_evaluation(*_args) -> None:
        raise RuntimeError("native evaluation failed")

    window.gui.evaluate_js = failed_evaluation
    with pytest.raises(RuntimeError, match="native evaluation failed"):
        evaluate(window, "null")
    assert window._callbacks == {}


def test_native_return_wrapper_skips_one_stale_evaluation_only() -> None:
    evaluations: list[str] = []

    class Dispatcher:
        marker: int | None = 4
        generation = 5

        def _claim_native_return_generation(self) -> int | None:
            marker = self.marker
            self.marker = None
            return marker

        def _is_document_generation_current(self, generation: int) -> bool:
            return generation == self.generation

    window = SimpleNamespace(
        evaluate_js=lambda script: evaluations.append(script) or "evaluated"
    )
    host._contain_obsolete_native_returns(window, Dispatcher())

    assert window.evaluate_js("stale return") is None
    assert window.evaluate_js("ordinary call") == "evaluated"
    assert evaluations == ["ordinary call"]


def test_native_return_wrapper_contains_only_javascript_failure_after_reload() -> None:
    from webview.errors import JavascriptException

    class Dispatcher:
        marker: int | None = 7
        generation = 7

        def _claim_native_return_generation(self) -> int | None:
            marker = self.marker
            self.marker = None
            return marker

        def _is_document_generation_current(self, generation: int) -> bool:
            return generation == self.generation

    dispatcher = Dispatcher()

    def evaluate(_script: str) -> None:
        dispatcher.generation += 1
        raise JavascriptException({"name": "TypeError"})

    window = SimpleNamespace(evaluate_js=evaluate)
    host._contain_obsolete_native_returns(window, dispatcher)

    assert window.evaluate_js("retired callback") is None


def test_native_return_wrapper_keeps_current_javascript_failure_visible() -> None:
    from webview.errors import JavascriptException

    class Dispatcher:
        marker: int | None = 9

        def _claim_native_return_generation(self) -> int | None:
            marker = self.marker
            self.marker = None
            return marker

        def _is_document_generation_current(self, generation: int) -> bool:
            return generation == 9

    failure = JavascriptException({"name": "TypeError"})
    window = SimpleNamespace(
        evaluate_js=lambda _script: (_ for _ in ()).throw(failure)
    )
    host._contain_obsolete_native_returns(window, Dispatcher())

    with pytest.raises(JavascriptException) as raised:
        window.evaluate_js("current callback")
    assert raised.value is failure


def test_native_return_wrapper_keeps_unmarked_javascript_failure_visible() -> None:
    from webview.errors import JavascriptException

    class Dispatcher:
        def _claim_native_return_generation(self) -> None:
            return None

    failure = JavascriptException({"name": "TypeError"})
    window = SimpleNamespace(
        evaluate_js=lambda _script: (_ for _ in ()).throw(failure)
    )
    host._contain_obsolete_native_returns(window, Dispatcher())

    with pytest.raises(JavascriptException) as raised:
        window.evaluate_js("handler-owned evaluation")
    assert raised.value is failure


def test_native_return_wrapper_keeps_non_javascript_failure_visible_after_reload() -> None:
    class Dispatcher:
        marker: int | None = 11
        generation = 11

        def _claim_native_return_generation(self) -> int | None:
            marker = self.marker
            self.marker = None
            return marker

        def _is_document_generation_current(self, generation: int) -> bool:
            return generation == self.generation

    dispatcher = Dispatcher()
    failure = RuntimeError("native evaluation failed")

    def evaluate(_script: str) -> None:
        dispatcher.generation += 1
        raise failure

    window = SimpleNamespace(evaluate_js=evaluate)
    host._contain_obsolete_native_returns(window, dispatcher)

    with pytest.raises(RuntimeError, match="native evaluation failed") as raised:
        window.evaluate_js("retired callback")
    assert raised.value is failure


def test_pinned_pywebview_none_callback_has_no_async_reader() -> None:
    from webview.util import js_bridge_call
    from webview.window import Window

    evaluate = ast.parse(dedent(inspect.getsource(Window.evaluate_js))).body[0]
    statements = [ast.unparse(node) for node in evaluate.body]
    assert "self._callbacks[unique_id] = callback" in statements
    async_branch = next(
        node for node in evaluate.body
        if isinstance(node, ast.If) and ast.unparse(node.test) == "callback"
    )
    assert "pywebview._asyncCallback" in ast.unparse(async_branch.body)
    assert "pywebview._asyncCallback" not in ast.unparse(async_branch.orelse)
    receiver = ast.parse(inspect.getsource(js_bridge_call)).body[0]
    callback_branch = next(
        node for node in receiver.body
        if isinstance(node, ast.If)
        and ast.unparse(node.test) == "func_name == 'pywebviewAsyncCallback'"
    )
    assert "del window._callbacks[value_id]" in ast.unparse(callback_branch)


def test_host_admission_uses_the_final_composed_command_mapping() -> None:
    gate = _startup_gate()
    publications: list[object] = []
    posts: list[tuple[int, str, object]] = []
    gate.bind(
        request_surface_settlement=publications.append,
        request_challenge_post=lambda generation, challenge, callback: posts.append(
            (generation, challenge, callback)
        ),
        open_desktop=lambda _generation: True,
        refuse_desktop=lambda error: pytest.fail(str(error)),
    )
    gate.acknowledge_shell(0)
    gate.native_loaded()
    publications[0](None)
    posts[0][2](None)
    assert gate.acknowledge_echo(posts[0][0], posts[0][1])

    commands = {
        "headed_probe": CommandSpec(
            validate_payload=lambda payload: payload,
            handler=lambda payload: {"seen": payload["value"]},
            response_policy=CommandResponsePolicy.INTERACTIVE,
        )
    }
    dispatcher = host._bridge_dispatcher(
        SimpleNamespace(require_trusted=lambda: None),
        commands,
        gate,
    )
    commands.clear()

    response = dispatcher.dispatch(
        json.dumps(
            {
                "schema_version": 1,
                "request_id": "a1" * 16,
                "command": "headed_probe",
                "payload": {"value": "ready"},
            }
        )
    )

    assert response["ok"] is True
    assert response["result"] == {"seen": "ready"}


def test_open_composition_admits_only_exact_readiness_echo_replay() -> None:
    gate = _startup_gate()
    surfaces: list[object] = []
    posts: list[tuple[int, str, object]] = []
    gate.bind(
        request_surface_settlement=surfaces.append,
        request_challenge_post=lambda generation, challenge, callback: posts.append(
            (generation, challenge, callback)
        ),
        open_desktop=lambda _generation: True,
        refuse_desktop=lambda error: pytest.fail(str(error)),
    )
    gate.native_loaded()
    gate.acknowledge_shell(0)
    surfaces[0](None)
    posts[0][2](None)
    assert gate.acknowledge_echo(posts[0][0], posts[0][1])
    service = _Service([])
    commands = host._production_commands(
        picker=lambda: None,
        slots=host._folder_slots(),
        service=service,
        registry=host._task_registry(service),
        cosmetics=_unused_cosmetics(),
        startup_gate=gate,
    )
    dispatcher = host._bridge_dispatcher(
        SimpleNamespace(require_trusted=lambda: None),
        commands,
        gate,
    )

    replay = dispatcher.dispatch(
        json.dumps(
            {
                "schema_version": 1,
                "request_id": "a2" * 16,
                "command": "readiness_echo",
                "payload": {"challenge": posts[0][1]},
            }
        )
    )
    stale = dispatcher.dispatch(
        json.dumps(
            {
                "schema_version": 1,
                "request_id": "a3" * 16,
                "command": "readiness_echo",
                "payload": {"challenge": "f" * 32},
            }
        )
    )
    shell = dispatcher.dispatch(
        json.dumps(
            {
                "schema_version": 1,
                "request_id": "a4" * 16,
                "command": "shell_ready",
                "payload": {},
            }
        )
    )

    assert replay["result"] == {"acknowledged": True}
    assert stale["result"] == {"acknowledged": False}
    assert shell["error"]["code"] == "bridge_unavailable"


def test_host_accepts_only_a_construction_injected_local_index(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
    )
    index = tmp_path / "headed-probe.html"
    index.write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.setattr(
        host,
        "_packaged_index_path",
        lambda: pytest.fail("injected host resolved the packaged index"),
    )

    result = run_desktop(
        paths,
        _identity(),
        startup_error=reports.append,
        index_path=index,
    )

    assert result == 0
    assert reports == []
    created = next(
        item
        for item in order
        if isinstance(item, tuple) and item[0] == "create_window"
    )
    assert created[2] == str(index.resolve())


def test_host_rejects_an_invalid_construction_index_before_window_creation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
    )

    result = run_desktop(
        paths,
        _identity(),
        startup_error=reports.append,
        index_path="relative-headed-probe.html",
    )

    assert result == 1
    assert len(reports) == 1
    assert "absolute local path" in reports[0]
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "create_window" not in labels
    assert "start" not in labels


def test_br_g_19_desktop_host_preserves_the_interface_boundary() -> None:
    source = Path(host.__file__).read_text(encoding="utf-8")

    assert "namisync.core" not in source
    assert "namisync.modules" not in source
    assert "namisync.db" not in source
    assert "NamiSyncService(" in source

    package_root = Path(host.__file__).parents[2]
    interfaces_root = package_root / "interfaces"
    pathing_tree = ast.parse(
        (package_root / "core" / "pathing.py").read_text(encoding="utf-8")
    )
    path_helpers = {
        node.name
        for node in pathing_tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }
    forbidden_calls: list[tuple[str, int, str]] = []
    for interface_source in interfaces_root.rglob("*.py"):
        tree = ast.parse(
            interface_source.read_text(encoding="utf-8"),
            filename=str(interface_source),
        )
        imported_aliases = {
            alias.asname or alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            and node.module == "namisync.core.pathing"
            for alias in node.names
            if alias.name in path_helpers
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            called = node.func
            name = (
                called.id
                if isinstance(called, ast.Name)
                else called.attr
                if isinstance(called, ast.Attribute)
                else None
            )
            if name in path_helpers or name in imported_aliases:
                forbidden_calls.append(
                    (
                        str(interface_source.relative_to(package_root)),
                        node.lineno,
                        name,
                    )
                )

    assert forbidden_calls == []


@pytest.mark.parametrize(
    ("elevated", "rid", "failed_query", "error_text"),
    [
        (0, 0x2000, None, None),
        (1, 0x2000, None, "requires standard Windows permissions"),
        (0, 0x2100, None, "requires standard Windows permissions"),
        (0, 0x3000, None, "requires standard Windows permissions"),
        (0, 0x4000, None, "requires standard Windows permissions"),
        (0, 0x1000, None, "requires standard Windows permissions"),
        (0, 0x2000, 20, "could not verify its Windows process permissions"),
        (0, 0x2000, 25, "could not verify its Windows process permissions"),
    ],
    ids=[
        "standard", "elevated", "medium-plus", "high", "system", "low",
        "no-elevation-fact", "no-integrity-fact",
    ],
)
def test_desktop_token_admission_precedes_singleton_and_app_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    elevated: int,
    rid: int,
    failed_query: int | None,
    error_text: str | None,
) -> None:
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    def get_token_information(token, kind, output, capacity, return_size):
        assert token == -4  # GetCurrentProcessToken()
        if kind == failed_query:
            ctypes.set_last_error(5)
            return 0
        if kind == 20:  # TokenElevation
            size = ctypes.sizeof(wintypes.DWORD)
            assert capacity == size
            ctypes.cast(output, ctypes.POINTER(wintypes.DWORD)).contents.value = elevated
        else:
            assert kind == 25  # TokenIntegrityLevel
            # SID revision 1, one subauthority, SECURITY_MANDATORY_LABEL_AUTHORITY.
            sid = b"\x01\x01\x00\x00\x00\x00\x00\x10" + rid.to_bytes(4, "little")
            offset = ctypes.sizeof(host._TokenMandatoryLabel)
            size = offset + len(sid)
            assert capacity >= size
            address = ctypes.addressof(output) + offset
            ctypes.memmove(address, sid, len(sid))
            host._TokenMandatoryLabel.from_buffer(output).sid = address
        ctypes.cast(return_size, ctypes.POINTER(wintypes.DWORD)).contents.value = size
        return 1

    paths = AppPaths.from_root(tmp_path / "not-created")
    reports: list[str] = []
    identities: list[DesktopInstanceIdentity] = []

    def load_library(name, *, use_last_error):
        assert name == "advapi32" and use_last_error
        return SimpleNamespace(
            GetTokenInformation=get_token_information,
            IsWellKnownSid=advapi32.IsWellKnownSid,
        )

    def acquire(identity, *, native):
        identities.append(identity)
        return DesktopInstanceAdmission(None, True, None)

    def forbidden(*_args, **_kwargs):
        pytest.fail("token probe touched primary desktop state")

    monkeypatch.setattr(ctypes, "WinDLL", load_library)
    monkeypatch.setattr(host, "acquire_desktop_instance", acquire)
    monkeypatch.setattr(AppPaths, "acquire_lease", forbidden)
    monkeypatch.setattr(host, "_configure_logging", forbidden)
    monkeypatch.setattr(host, "_load_webview", forbidden)
    identity = _identity()

    result = run_desktop(paths, identity, startup_error=reports.append)

    assert not paths.root.exists()
    if error_text is None:
        assert result == 0 and identities == [identity] and reports == []
    else:
        assert result == 1 and identities == []
        assert len(reports) == 1 and error_text in reports[0]
        assert "reopen NamiSync normally" in reports[0]


def test_losing_instance_exits_before_logging_or_webview_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths = AppPaths.from_root(tmp_path / "not-created")
    reports: list[str] = []
    monkeypatch.setattr(host, "_has_standard_process_token", lambda: True)
    monkeypatch.setattr(
        host,
        "acquire_desktop_instance",
        lambda identity, native=None: DesktopInstanceAdmission(
            None,
            False,
            "Existing window is still starting.",
        ),
    )
    monkeypatch.setattr(
        host,
        "_configure_logging",
        lambda _paths: pytest.fail("loser configured logging"),
    )
    monkeypatch.setattr(
        host,
        "_load_webview",
        lambda: pytest.fail("loser imported webview"),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == ["Existing window is still starting."]
    assert not paths.root.exists()


def _record_window_destroy(webview: _Webview, order: list[object]) -> None:
    window = webview.window
    destroy = window.destroy

    def recorded() -> None:
        order.append("window.destroy")
        destroy()

    window.destroy = recorded


def _loading_start(order: list[object]):
    """A webview start whose one document loads, then waits for its close."""

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        order.append("start")
        on_initialized()
        webview.window.events.before_load.emit()
        webview.window.events.loaded.emit()
        assert webview.window.destroyed.wait(5.0)

    return start


def test_database_refusal_finalizes_before_visible_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Re-authored for B21 O2b-1: the window now opens before any database
    # work, so a refusal creates it, closes it through the startup refusal
    # path, finalizes the pair and only then shows the unchanged dialog text.
    # The UI state owner now exists at refusal and closes with the rest.
    paths, order, webview, _document, _reports = _patch_primary(
        monkeypatch,
        tmp_path,
        database_state="refused",
    )
    monkeypatch.setattr(host, "_start_webview", _loading_start(order))
    _record_window_destroy(webview, order)

    def report(message: str) -> None:
        order.append(("report", message))

    result = run_desktop(paths, _identity(), startup_error=report)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert labels.index("create_window") < labels.index("validate_databases")
    assert labels.index("validate_databases") < labels.index("window.destroy")
    assert labels.index("window.destroy") < labels.index("service.close")
    assert labels.count("window.destroy") == 1
    assert labels[-6:] == [
        "service.close",
        "cosmetics.close",
        "shutdown_logging",
        "path_lease.close",
        "lease.close",
        "report",
    ]
    assert order[-1][1] == (
        "NamiSync database pair refused (history-contract). "
        "Reset both database files together."
    )


class _BlockedUpgradeService(_Service):
    """A service whose startup upgrade waits until the test releases it."""

    def __init__(self, order: list[object], *, refused: bool = False) -> None:
        super().__init__(order, state="migration-required")
        self.entered = Event()
        self.release = Event()
        self.refused = refused

    def upgrade_database_contracts(self, *, create: bool, report=None):
        assert create
        self.order.append("upgrade_databases")
        if report is not None:
            # As the real upgrade reports its first phases before it works.
            report("checking", None)
            report("backing-up", "ledger")
        self.entered.set()
        # Bounded, so the pre-O2b host (which upgrades before its window)
        # fails the order assertions instead of hanging.
        if not self.release.wait(2.0):
            self.order.append("upgrade_timed_out")
        self.order.append("upgrade_returned")
        self.state = "refused" if self.refused else "ready"
        contract = SimpleNamespace(
            state=self.state,
            reason="history-contract" if self.refused else None,
            guidance="Reset both database files together." if self.refused else None,
        )
        return contract, (), ()


def _blocked_upgrade(
    monkeypatch: pytest.MonkeyPatch,
    order: list[object],
    *,
    refused: bool = False,
) -> _BlockedUpgradeService:
    service = _BlockedUpgradeService(order, refused=refused)
    monkeypatch.setattr(
        host,
        "_create_service",
        lambda actual: order.append(("create_service", actual)) or service,
    )
    original = DesktopReadinessGate.native_loaded

    def native_loaded(gate: DesktopReadinessGate) -> None:
        order.append("native_loaded")
        original(gate)

    monkeypatch.setattr(DesktopReadinessGate, "native_loaded", native_loaded)
    return service


def test_startup_database_work_is_ready_only_when_it_returns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    class Interrupted(BaseException):
        pass

    def interrupted() -> None:
        raise Interrupted

    refused = DesktopStartupError("refused")

    def refuse() -> None:
        raise refused

    escaped: list[type[BaseException]] = []
    monkeypatch.setattr(
        threading, "excepthook", lambda arguments: escaped.append(arguments.exc_type),
    )
    outcomes = []
    for work in (lambda: None, refuse, interrupted):
        databases = host._StartupDatabases(work)
        databases.start()
        databases.join()
        outcomes.append(databases.wait())

    assert outcomes[0] is None
    assert outcomes[1] is refused
    assert type(outcomes[2]) is DesktopStartupError
    assert escaped == [Interrupted]


@pytest.mark.parametrize("close_during_work", (False, True))
def test_window_and_webview_start_before_a_blocked_upgrade_returns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    close_during_work: bool,
) -> None:
    deadlines: list[object] = []

    def schedule(_delay: float, callback: object) -> object:
        order.append("deadline_scheduled")
        deadlines.append(callback)
        return lambda: None

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        order.append("start")
        assert service.entered.wait(5.0)
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        gate = window.startup_gate
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        loaded = Thread(target=window.events.loaded.emit, name="test-loaded")
        loaded.start()
        loaded.join(0.3)
        # The page has loaded, but readiness waits for the databases.
        assert loaded.is_alive()
        assert "native_loaded" not in order and deadlines == []
        assert gate.command_context().phase is CommandPhase.BOOTSTRAP
        if close_during_work:
            assert window.events.closing.emit() == [False]
            assert not window.destroyed.wait(0.1)
        service.release.set()
        loaded.join(5.0)
        assert not loaded.is_alive()
        challenge = window._startup_test_channel.take()["challenge"]
        if close_during_work:
            # The vetoed close is honoured only once the work has finished.
            assert not gate.acknowledge_echo(generation, challenge)
        else:
            assert gate.acknowledge_echo(generation, challenge)
            assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(5.0)

    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    service = _blocked_upgrade(monkeypatch, order)

    result = run_desktop(
        paths,
        _identity(),
        startup_error=reports.append,
        startup_deadline_scheduler=schedule,
    )

    assert (result, reports) == (0, [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_timed_out" not in labels
    assert labels.index("create_window") < labels.index("upgrade_returned")
    assert labels.index("start") < labels.index("upgrade_returned")
    assert _database_steps(labels) == [
        "validate_databases",
        "upgrade_databases",
        "path_lease.bind_databases",
        "adopt_databases",
    ]
    last_database_step = max(
        index for index, label in enumerate(labels) if label in _DATABASE_STEPS
    )
    assert last_database_step < labels.index("native_loaded")
    assert labels.index("native_loaded") < labels.index("deadline_scheduled")
    assert labels.count("native_loaded") == 1
    assert labels.index("native_loaded") < labels.index("service.close")
    assert labels.count("service.close") == 1


def test_a_database_refusal_after_a_delay_closes_the_window_then_shows_the_dialog(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        order.append("start")
        assert service.entered.wait(5.0)
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        loaded = Thread(target=window.events.loaded.emit, name="test-loaded")
        loaded.start()
        # A close during the work is vetoed; the refusal still closes.
        assert window.events.closing.emit() == [False]
        service.release.set()
        loaded.join(5.0)
        assert not loaded.is_alive()
        assert window.destroyed.wait(5.0)

    paths, order, webview, _document, _reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    service = _blocked_upgrade(monkeypatch, order, refused=True)
    _record_window_destroy(webview, order)
    logged: list[object] = []
    monkeypatch.setattr(host, "_log_startup_failure", logged.append)

    def report(message: str) -> None:
        order.append(("report", message))

    result = run_desktop(paths, _identity(), startup_error=report)

    assert result == 1
    # The reported database refusal is logged once, not again as outranked.
    assert len(logged) == 1 and str(logged[0]) == order[-1][1]
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_timed_out" not in labels
    assert labels.index("start") < labels.index("upgrade_returned")
    assert labels.index("upgrade_returned") < labels.index("window.destroy")
    assert labels.index("window.destroy") < labels.index("service.close")
    assert "native_loaded" not in labels
    assert "path_lease.bind_databases" not in labels
    assert labels.count("service.close") == 1
    assert labels[-6:] == [
        "service.close",
        "cosmetics.close",
        "shutdown_logging",
        "path_lease.close",
        "lease.close",
        "report",
    ]
    assert order[-1][1] == (
        "NamiSync database pair refused (history-contract). "
        "Reset both database files together."
    )


def test_finalization_waits_for_the_database_worker_after_a_failed_start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Timer

    def start(webview, *, on_initialized, storage_path) -> None:
        del webview, on_initialized, storage_path
        order.append("start")
        assert service.entered.wait(5.0)
        release = Timer(0.2, service.release.set)
        release.daemon = True
        release.start()
        raise RuntimeError("WebView2 did not start")

    paths, order, _webview, _document, _reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    service = _blocked_upgrade(monkeypatch, order)

    def report(message: str) -> None:
        order.append(("report", message))

    result = run_desktop(paths, _identity(), startup_error=report)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_timed_out" not in labels
    assert labels.index("start") < labels.index("upgrade_returned")
    # The service is closed and the mutex released only after the worker.
    last_database_step = max(
        index for index, label in enumerate(labels) if label in _DATABASE_STEPS
    )
    assert last_database_step < labels.index("service.close")
    assert labels.index("service.close") < labels.index("lease.close")
    assert order[-1] == ("report", "WebView2 did not start")


def test_an_outranked_database_refusal_is_still_logged_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from threading import Timer

    def start(webview, *, on_initialized, storage_path) -> None:
        del webview, on_initialized, storage_path
        order.append("start")
        assert service.entered.wait(5.0)
        release = Timer(0.2, service.release.set)
        release.daemon = True
        release.start()
        raise RuntimeError("WebView2 did not start")

    paths, order, _webview, _document, _reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    service = _blocked_upgrade(monkeypatch, order, refused=True)
    monkeypatch.setattr(
        host,
        "_log_startup_failure",
        lambda error: order.append(("startup.failed", str(error))),
    )

    def report(message: str) -> None:
        order.append(("report", message))

    result = run_desktop(paths, _identity(), startup_error=report)

    assert result == 1
    assert order[-1] == ("report", "WebView2 did not start")
    logged = [entry[1] for entry in order if entry[0] == "startup.failed"]
    assert logged == [
        "WebView2 did not start",
        "NamiSync database pair refused (history-contract). "
        "Reset both database files together.",
    ]
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    last_logged = max(
        index for index, label in enumerate(labels) if label == "startup.failed"
    )
    assert labels.index("upgrade_returned") < last_logged
    assert last_logged < labels.index("shutdown_logging")


def test_a_replaced_document_close_waits_for_the_database_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        order.append("start")
        assert service.entered.wait(5.0)
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        document.emit_replacement()
        window.events.before_load.emit()
        window.events.loaded.emit()
        assert status.text == host._RELOADED_WINDOW_MESSAGE
        # The replacement ends the startup veto, but close waits for the work.
        assert window.events.closing.emit() == [False]
        assert not window.destroyed.wait(0.3)
        assert "service.close" not in order
        service.release.set()
        assert window.destroyed.wait(5.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    status = SimpleNamespace(text="Starting...", attributes={})
    webview.window.dom = SimpleNamespace(get_element=lambda _selector: status)
    service = _blocked_upgrade(monkeypatch, order)

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert (result, reports) == (0, [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_timed_out" not in labels
    assert labels.index("start") < labels.index("upgrade_returned")
    last_database_step = max(
        index for index, label in enumerate(labels) if label in _DATABASE_STEPS
    )
    assert last_database_step < labels.index("service.close")
    assert labels.count("service.close") == 1


class _RecordedService:
    """A real service whose database admission calls join the startup order."""

    def __init__(self, paths: AppPaths, order: list[object]) -> None:
        from namisync.interfaces.service import NamiSyncService

        self._service = NamiSyncService(paths.ledger, paths.history, settings_path=paths.settings)
        self._order = order

    def prepare_recovery(self, *args):
        return self._service.prepare_recovery(*args)

    def prepare_desktop_exit(self):
        return self._service.prepare_desktop_exit()

    def discard_repair_blockers(self, confirm):
        self._service.discard_repair_blockers(confirm)

    def save_task_release(self, *args):
        self._service.save_task_release(*args)

    def quiesce_queue(self):
        self._service.quiesce_queue()

    def restore_tasks(self):
        return self._service.restore_tasks()

    def validate_database_contracts(self):
        self._order.append("validate_databases")
        return self._service.validate_database_contracts()

    def adopt_database_contracts(self):
        self._order.append("adopt_databases")
        return self._service.adopt_database_contracts()

    def upgrade_database_contracts(self, *, create, report=None):
        assert create  # Desktop startup may create a missing database.
        self._order.append("upgrade_databases")
        return self._service.upgrade_database_contracts(create=create, report=report)

    def desktop_refusal(self, contract):
        return self._service.desktop_refusal(contract)

    def finish_maintenance(self, waiting):
        self._service.finish_maintenance(waiting)

    def start_auto_prune(self):
        self._service.start_auto_prune()

    def close(self):
        self._order.append("service.close")
        return self._service.close()


def _released_desktop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> tuple[AppPaths, list[object], list[str]]:
    from _released_fixture import copy_released_pair

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    copy_released_pair(paths.root)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )
    return paths, order, reports


def test_failed_startup_keeps_recovery_exclusive_through_service_cleanup(tmp_path, monkeypatch):
    from contextlib import closing
    from namisync.db.claims import DatabaseInUse
    from namisync.db.recovery import DesktopRecovery

    paths, order, reports = _released_desktop(monkeypatch, tmp_path)
    close = _RecordedService.close

    def refuse():
        raise RuntimeError("startup stopped after recovery")

    def cleanup(service):
        with pytest.raises(DatabaseInUse), closing(DesktopRecovery(paths.recovery)):
            pytest.fail("another desktop took ownership during failed startup")
        order.append("still-owned")
        return close(service)

    monkeypatch.setattr(host, "_task_registry", lambda service: SimpleNamespace(
        set_feedback=lambda feedback: None,
        bind_recovery_order=lambda saved: lambda: saved, restore_tasks=refuse, begin_close=lambda: None,
    ))
    monkeypatch.setattr(_RecordedService, "close", cleanup)
    assert run_desktop(paths, _identity(), startup_error=reports.append) == 1
    assert "still-owned" in order and "adopt_databases" in order
    with closing(DesktopRecovery(paths.recovery)) as owner:
        assert owner.read() == ()


@pytest.mark.parametrize("rejected", [True, False])
def test_repair_before_readiness_discards_only_confirmed_work(tmp_path, monkeypatch, rejected):
    from contextlib import closing
    from dataclasses import replace
    from namisync.core.models import VolumeId
    from namisync.core.recovery import RecoveryFolder, RecoveryTask
    from namisync.db import recovery
    from namisync.db.schema import initialize_history

    paths, order, _, _, reports = _patch_primary(monkeypatch, tmp_path)
    paths.root.mkdir()
    initialize_history(paths.history)
    history = paths.history.read_bytes()
    paths.ledger.write_bytes(b"damaged ledger")
    prompts = []
    monkeypatch.setattr(host, "_create_service", lambda actual: _RecordedService(actual, order))
    monkeypatch.setattr(
        host, "_confirm_recovery_discard", lambda title, message: prompts.append(message) or True,
    )
    if rejected:
        paths.recovery.write_bytes(b"rejected")
    else:
        task = RecoveryTask("task-" + "a"*32, (RecoveryFolder(VolumeId("1", "NTFS"), ""),),
                            None, "inventory", "2"*32, "3"*32, False)
        blocked = replace(task, task_id="task-" + "b"*32, request_id="4"*32, session_id="5"*32)
        with closing(recovery.DesktopRecovery(paths.recovery)) as owner:
            owner.prepare(lambda item: None, pytest.fail)
            owner.publish()
            owner.commit((), (task, blocked))
        # This schema has no held review. Exercise the exact repair predicate
        # with a single blocker without inventing a production state.
        monkeypatch.setattr(recovery, "_blocks", lambda item, location: item == blocked)
    assert run_desktop(paths, _identity(), startup_error=reports.append) == 1
    assert len(prompts) == 1 and ("ALL" in prompts[0]) == rejected
    assert paths.history.read_bytes() == history
    assert paths.ledger.read_bytes() == b"damaged ledger"
    with closing(recovery.DesktopRecovery(paths.recovery)) as owner:
        assert owner.read() == (() if rejected else (task,))


def test_repair_discard_reloads_the_surviving_rail_before_its_next_write(tmp_path):
    from namisync.interfaces.service import NamiSyncService
    from namisync.interfaces.web.drain import TaskRegistry
    from tests.interfaces.web._drain_fixtures import (
        _open_saved_tasks, _queue_blocked, _release_terminal, _start, _wait_terminal_snapshot,
    )

    paths = AppPaths.from_root(tmp_path / "data")
    paths.root.mkdir()
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    (source / "one").write_bytes(b"data")

    def plan(number):
        start = _start(registry, f"{number:032x}", source=str(source), target=str(target))
        _wait_terminal_snapshot(registry, start.task_id, start.session_id)
        _release_terminal(registry, start.task_id, start.session_id)
        return start

    with NamiSyncService(paths.ledger, paths.history) as service:
        service.initialize_database_contracts()
        registry = TaskRegistry(service)
        store = _open_saved_tasks(service, registry, paths.recovery)
        kept, blocked = plan(1), plan(2)
        with _queue_blocked(service):
            registry.start_execution(blocked.task_id, request_id=blocked.request_id, expected_revision=0,
                destructive_acknowledged=False, command_id="7"*32, wire_intent=("execute",))
            assert registry.control_all_tasks("pause").held == 1
        retained, _ = store.read()
        registry.begin_close()
    with NamiSyncService(paths.ledger, paths.history) as service:
        registry = TaskRegistry(service)
        publish = service.prepare_recovery(paths.recovery, pytest.fail, registry.bind_recovery_order)
        service.discard_repair_blockers(lambda message: True)
        publish()
        assert service.adopt_database_contracts().state == "ready"
        registry.save_release = service.save_task_release
        registry.restore_tasks()
        assert registry.recovery_order() == (kept.task_id,)
        fresh = plan(3)
        saved = service._recovery.store.read()
        assert saved[:-1] == (retained,) and saved[-1].task_id == fresh.task_id


def test_startup_migrates_a_released_pair_before_binding_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    paths, order, reports = _released_desktop(monkeypatch, tmp_path)

    with caplog.at_level("INFO", logger="namisync"):
        result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert (result, reports) == (0, [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert _database_steps(labels) == [
        "validate_databases",
        "upgrade_databases",
        "path_lease.bind_databases",
        "adopt_databases",
    ]
    backups = sorted(path.name for path in paths.root.glob("*.backup-*"))
    assert [name[:20] for name in backups] == ["history.db.backup-v8", "ledger.db.backup-v4-"]
    logged = [record.getMessage() for record in caplog.records]
    # Roles and source versions only: GUI logging records no paths.
    assert "startup.databases_migrated ledger=v4 history=v8" in logged
    assert not any(
        str(paths.root) in message or "backup" in message for message in logged
    )


def test_startup_migrates_a_v5_ledger_and_v9_history_before_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    from _v5_fixture import copy_v5_pair

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    copy_v5_pair(paths.root)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )

    with caplog.at_level("INFO", logger="namisync"):
        result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert (result, reports) == (0, [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert _database_steps(labels)[:3] == [
        "validate_databases", "upgrade_databases", "path_lease.bind_databases",
    ]
    backups = [path.name for path in paths.root.glob("*.backup-*")]
    assert sorted(name.split("-")[0:2] for name in backups) == [
        ["history.db.backup", "v9"], ["ledger.db.backup", "v5"],
    ]
    logged = [record.getMessage() for record in caplog.records]
    assert "startup.databases_migrated ledger=v5 history=v9" in logged


# B21 O2b-2 and O2b-3: the startup notice the host writes into the page.

_NOTICE = "#startup-notice"
_NOTICE_HEADING = "#startup-notice-heading"
_NOTICE_STATUS = "#startup-notice-status"
_NOTICE_ADVISORY = "#startup-notice-advisory"
_NOTICE_SELECTORS = (_NOTICE, _NOTICE_HEADING, _NOTICE_STATUS, _NOTICE_ADVISORY)


def _notice_text_pattern() -> re.Pattern[str]:
    # The script's behavior is the Node probe's; this only reads its values.
    literal = r'"(?:[^"\\]|\\.)*"'
    script = host._NOTICE_TEXT_SCRIPT.format(selector="SELECTORSLOT", text="TEXTSLOT")
    pattern = re.escape(script).replace("SELECTORSLOT", f"(?P<selector>{literal})", 1)
    pattern = pattern.replace("TEXTSLOT", f"(?P<text>{literal})", 1)
    return re.compile(pattern.replace("TEXTSLOT", "(?P=text)"))


class _NoticePage:
    """A loaded page whose elements record every host write, in order.

    Text arrives only as the host's in-place text script; pywebview's text
    setter replaces the line's text node, which reads empty meanwhile.
    """

    def __init__(self) -> None:
        self.lock = Lock()
        self.writes: list[tuple[str, str, object]] = []
        self.revealed = Event()
        self.changed = Condition(self.lock)
        self._text_script = _notice_text_pattern()

    def get_element(self, selector: str) -> object:
        page = self

        class Attributes:
            def __setitem__(self, key: str, value: object) -> None:
                page.record(selector, key, value)

        class Element:
            attributes = Attributes()

            @property
            def text(self) -> str:
                raise AssertionError("the host never reads page text")

            @text.setter
            def text(self, value: str) -> None:
                raise AssertionError("text written by replacing its node")

        return Element()

    def run_js(self, script: str) -> None:
        match = self._text_script.fullmatch(script)
        assert match is not None, script
        self.record(json.loads(match["selector"]), "text", json.loads(match["text"]))

    def attach(self, window: object) -> object:
        window.dom = self
        window.run_js = self.run_js
        return window

    def record(self, selector: str, key: str, value: object) -> None:
        with self.changed:
            self.writes.append((selector, key, value))
            self.changed.notify_all()
        if (selector, key, value) == (_NOTICE, "hidden", None):
            self.revealed.set()

    def texts(self, selector: str) -> list[object]:
        with self.lock:
            return [
                value for actual, key, value in self.writes
                if actual == selector and key == "text"
            ]

    def wait_for_text(self, selector: str, text: str) -> None:
        with self.changed:
            assert self.changed.wait_for(
                lambda: (selector, "text", text) in self.writes, 5.0,
            ), (selector, text, self.writes)


def _synchronous_notice(monkeypatch: pytest.MonkeyPatch) -> None:
    # Production renders on a short-lived worker; rendering in the reporting
    # thread makes every report's write observable in order.
    monkeypatch.setattr(
        host._StartupNotice, "_start_render", lambda notice: notice._render(),
    )


def test_the_notice_wording_is_fixed_text_for_every_database_phase() -> None:
    from namisync.core.database_work import DatabaseWorkPhase

    phases = {phase for phase, _role in host._NOTICE_STATUS}
    assert phases == {phase.value for phase in DatabaseWorkPhase}
    assert set(host._NOTICE_UPDATE_PHASES) < phases
    # The notice writes any wording as a JSON literal (the Node probe proves
    # it); the close status also reaches #host-status through pywebview's
    # text setter, which writes it inside single quotes.
    assert all(
        "'" not in text and "\\" not in text
        for text in host._CLOSE_STATUS_MESSAGES.values()
    )


def test_the_notice_text_script_changes_the_line_in_place(tmp_path: Path) -> None:
    # B21 O2b-3 review: the real script, run in Node against a fake DOM.
    from _frontend_test_support import _node_executable, run_node_probe

    node = _node_executable()
    assert node is not None, "Node.js is required for the notice text witness"
    scripts: list[str] = []
    notice = host._StartupNotice(SimpleNamespace(run_js=scripts.append))
    texts = (
        host._NOTICE_UPDATING_HEADING,
        host._NOTICE_STATUS[("checking", None)],
        "quote ' double \" backslash \\ newline \n separator \u2028 end </script>",
    )
    for text in texts:
        notice._write_text("#startup-notice-status", text)
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps([
        {"selector": "#startup-notice-status", "text": text, "script": script}
        for text, script in zip(texts, scripts, strict=True)
    ]), encoding="utf-8")

    completed = run_node_probe([
        node,
        Path(__file__).parents[2] / "assets" / "startup_notice_text_probe.mjs",
        cases,
    ], timeout=10)

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert completed.stdout == "ok\n"
    assert completed.stderr == ""


def test_the_notice_shows_only_once_loaded_and_follows_each_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _synchronous_notice(monkeypatch)
    page = _NoticePage()
    notice = host._StartupNotice(page.attach(SimpleNamespace()))

    notice.report("checking", None)
    notice.report("backing-up", "ledger")
    notice.report("no-such-phase", None)
    notice.report("checking", "ledger")
    assert page.writes == []
    notice.loaded()
    # Text first, the notice revealed last, so no placeholder ever shows;
    # each status is written no later than its heading.
    assert page.writes == [
        (_NOTICE_STATUS, "text", "Creating a backup of the ledger…"),
        (_NOTICE_HEADING, "text", "Updating the databases"),
        (_NOTICE_ADVISORY, "text", "NamiSync opens when the update finishes."),
        (_NOTICE_ADVISORY, "hidden", None),
        (_NOTICE, "hidden", None),
    ]
    del page.writes[:]
    notice.request_close()
    notice.request_close()
    notice.report("checking", None)
    notice.open()
    notice.report("updating", "history")
    assert page.writes == [
        (_NOTICE_ADVISORY, "text", "NamiSync closes when the update finishes."),
        (_NOTICE_STATUS, "text", "Checking the databases…"),
        (_NOTICE_STATUS, "text", "Opening NamiSync…"),
        (_NOTICE_HEADING, "text", "Starting NamiSync"),
        (_NOTICE_ADVISORY, "text", "NamiSync closes when startup finishes."),
    ]
    notice.show_close_status("Closing safely…")
    assert page.writes[-3:] == [
        (_NOTICE_STATUS, "text", "Closing safely…"),
        (_NOTICE_HEADING, "text", "Closing NamiSync"),
        (_NOTICE_ADVISORY, "hidden", ""),
    ]
    del page.writes[:]
    notice.retire()
    notice.request_close()
    notice.open()
    notice.show_close_status("Closing safely…")
    assert page.writes == []


def test_a_failed_notice_write_is_logged_without_detail_and_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    _synchronous_notice(monkeypatch)

    def missing(_selector: str) -> None:
        raise RuntimeError("C:\\private\\path")

    notice = host._StartupNotice(SimpleNamespace(dom=SimpleNamespace(get_element=missing)))
    notice.loaded()
    with caplog.at_level("ERROR", logger="namisync"):
        notice.report("checking", None)

    assert "startup.notice_render_failed exception_type=RuntimeError" in caplog.text
    assert "private" not in caplog.text


def test_a_notice_the_opened_page_already_removed_is_left_quietly(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    # When the databases are ready before the page loads, the page opens and
    # removes its notice before the first write looks for it.
    _synchronous_notice(monkeypatch)
    removed = SimpleNamespace(dom=SimpleNamespace(get_element=lambda _selector: None))
    opened = host._StartupNotice(removed)
    opened.report("checking", None)
    opened.open()
    with caplog.at_level("ERROR", logger="namisync"):
        opened.loaded()
    assert caplog.records == []

    # Before opening, a missing notice is still a failure worth logging.
    starting = host._StartupNotice(removed)
    starting.report("checking", None)
    with caplog.at_level("ERROR", logger="namisync"):
        starting.loaded()
    assert "startup.notice_render_failed exception_type=RuntimeError" in caplog.text


class _GatedService:
    """Holds the first classification until the page has shown its notice."""

    def __init__(self, inner: object, release: Event) -> None:
        self._inner = inner
        self._release = release

    def validate_database_contracts(self):
        assert self._release.wait(5.0), "the notice never showed"
        return self._inner.validate_database_contracts()

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)


def test_automatic_prune_starts_after_open_and_does_not_hold_readiness(tmp_path, monkeypatch):
    from threading import current_thread
    from namisync.db import prune
    from namisync.db.schema import initialize_ledger
    from namisync.db.settings import SemanticSettingsStore
    from namisync.interfaces.service import NamiSyncService
    from _db_fixtures import seed_prunable_run

    entered, release, collected = Event(), Event(), Event()
    observed = []
    remove = prune._remove_run

    def hold(connection, run):
        observed.append((webview.window.startup_gate.command_context().phase, current_thread()))
        entered.set()
        assert release.wait(10)
        return remove(connection, run)

    def start(webview, *, on_initialized, storage_path):
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        gate = window.startup_gate
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        window.events.loaded.emit()
        challenge = window._startup_test_channel.take()["challenge"]
        assert not entered.is_set()
        try:
            assert gate.acknowledge_echo(generation, challenge)
            assert entered.wait(5)
            assert gate.command_context().phase is CommandPhase.OPEN
            assert observed[0][0] is CommandPhase.OPEN and observed[0][1] is not current_thread()
            window.native = SimpleNamespace(browser=SimpleNamespace(collect_garbage=collected.set))
            settle = next(item[1]["task_settled"] for item in order if item[0] == "production_commands")
            settle()
            assert service.prune_status()[0] and not collected.is_set()
        finally:
            release.set()
        assert collected.wait(5)
        observed[0][1].join(5)
        service.disable_auto_prune()
        SemanticSettingsStore(paths.settings).set_auto_prune((30, 365))
        seed_prunable_run(paths.history, 61)
        entered.clear()
        collected.clear()
        release.clear()
        try:
            settle()
            assert collected.is_set() and service.prune_status()[0]
            assert entered.wait(5)
        finally:
            release.set()
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(5)

    paths, order, webview, _, reports = _patch_primary(monkeypatch, tmp_path, start=start)
    paths.root.mkdir(parents=True, exist_ok=True)
    initialize_ledger(paths.ledger)
    seed_prunable_run(paths.history)
    SemanticSettingsStore(paths.settings).set_auto_prune((30, 365))
    monkeypatch.setattr(prune, "_remove_run", hold)
    service = NamiSyncService(paths.ledger, paths.history, settings_path=paths.settings)
    monkeypatch.setattr(host, "_create_service", lambda p: service)
    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert not reports


@pytest.mark.parametrize("scenario", ("ready", "fresh", "v5"))
def test_every_start_shows_its_database_work_in_the_notice_until_it_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str,
) -> None:
    _synchronous_notice(monkeypatch)
    page = _NoticePage()
    release = Event()

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        gate = window.startup_gate
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        loaded = Thread(target=window.events.loaded.emit, name="test-loaded")
        loaded.start()
        assert page.revealed.wait(5.0)
        release.set()
        loaded.join(30.0)
        assert not loaded.is_alive()
        challenge = window._startup_test_channel.take()["challenge"]
        assert gate.acknowledge_echo(generation, challenge)
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(5.0)

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
        database_state="fresh" if scenario == "fresh" else "ready",
    )
    page.attach(webview.window)
    if scenario == "v5":
        from _v5_fixture import copy_v5_pair

        copy_v5_pair(paths.root)
        monkeypatch.setattr(
            host, "_create_service",
            lambda actual: _GatedService(_RecordedService(actual, order), release),
        )
    else:
        create_service = host._create_service
        monkeypatch.setattr(
            host, "_create_service",
            lambda actual: _GatedService(create_service(actual), release),
        )

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert reports == []

    checking, opening = "Checking the databases…", "Opening NamiSync…"
    assert page.texts(_NOTICE_STATUS) == {
        "ready": [checking, opening],
        "fresh": [checking, "Creating the databases…", checking, opening],
        "v5": [
            checking,
            "Creating a backup of the ledger…",
            "Checking the backup…",
            "Updating the ledger…",
            "Checking the updated ledger…",
            "Creating a backup of History…",
            "Checking the backup…",
            "Updating History…",
            "Checking the updated History…",
            checking,
            opening,
        ],
    }[scenario]
    upgraded = scenario == "v5"
    assert page.texts(_NOTICE_HEADING) == (
        ["Starting NamiSync", "Updating the databases", "Starting NamiSync"]
        if upgraded else ["Starting NamiSync"]
    )
    assert page.texts(_NOTICE_ADVISORY) == (
        ["NamiSync opens when the update finishes."] if upgraded else []
    )
    assert [entry for entry in page.writes if entry[0] == _NOTICE] == [
        (_NOTICE, "hidden", None),
    ]
    # Only fixed text reaches the page: never a path.
    assert not any(str(tmp_path) in str(value) for *_rest, value in page.writes)


def test_a_close_during_the_upgrade_says_when_it_closes_and_is_honoured_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _synchronous_notice(monkeypatch)
    page = _NoticePage()

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        assert service.entered.wait(5.0)
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        gate = window.startup_gate
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        loaded = Thread(target=window.events.loaded.emit, name="test-loaded")
        loaded.start()
        page.wait_for_text(_NOTICE_STATUS, "Creating a backup of the ledger…")
        # Vetoed while the databases update, and the notice says so.
        assert window.events.closing.emit() == [False]
        page.wait_for_text(_NOTICE_ADVISORY, "NamiSync closes when the update finishes.")
        assert not window.destroyed.wait(0.1)
        assert "service.close" not in order
        service.release.set()
        loaded.join(5.0)
        assert not loaded.is_alive()
        challenge = window._startup_test_channel.take()["challenge"]
        # The held close is honoured once the work has finished.
        assert not gate.acknowledge_echo(generation, challenge)
        assert window.destroyed.wait(5.0)

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    page.attach(webview.window)
    service = _blocked_upgrade(monkeypatch, order)

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert reports == []
    assert page.texts(_NOTICE_ADVISORY) == [
        "NamiSync opens when the update finishes.",
        "NamiSync closes when the update finishes.",
        "NamiSync closes when startup finishes.",
    ]
    # Once the held close runs, the notice says so instead of promising more.
    assert page.texts(_NOTICE_STATUS)[-2:] == ["Opening NamiSync…", "Closing safely…"]
    notice_writes = [entry for entry in page.writes if entry[0] in _NOTICE_SELECTORS]
    assert notice_writes[-3:] == [
        (_NOTICE_STATUS, "text", "Closing safely…"),
        (_NOTICE_HEADING, "text", "Closing NamiSync"),
        (_NOTICE_ADVISORY, "hidden", ""),
    ]
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert labels.index("upgrade_returned") < labels.index("service.close")
    assert labels.count("service.close") == 1


def test_a_replaced_document_gets_no_more_notice_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    _synchronous_notice(monkeypatch)
    page = _NoticePage()
    marks: list[int] = []

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        assert service.entered.wait(5.0)
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        window.startup_gate.acknowledge_shell(
            window.startup_gate.command_context().generation,
        )
        loaded = Thread(target=window.events.loaded.emit, name="test-loaded")
        loaded.start()
        assert page.revealed.wait(5.0)
        document.emit_replacement()
        window.events.before_load.emit()
        with page.lock:
            marks.append(len(page.writes))
        # The successor has no notice: neither the close held while the work
        # runs, the work finishing, nor the close itself writes one.
        assert window.events.closing.emit() == [False]
        service.release.set()
        loaded.join(5.0)
        assert not loaded.is_alive()
        assert window.destroyed.wait(5.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    page.attach(webview.window)
    service = _blocked_upgrade(monkeypatch, order)

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert reports == []
    assert marks and page.writes[:marks[0]]
    assert [
        entry for entry in page.writes[marks[0]:] if entry[0] in _NOTICE_SELECTORS
    ] == []


@pytest.mark.parametrize("operation", ("restore", "reset"))
@pytest.mark.parametrize("nth", (1, 2))
def test_startup_and_commands_refuse_a_split_wal_until_manual_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str, nth: int,
) -> None:
    from contextlib import closing
    import sqlite3

    from _child_process import Child
    from _db_fixtures import snapshot_query
    from _maintenance_children import RESTORE
    from namisync.workflows.database_pair import initialize_database_pair
    from tests.interfaces._location_cli import (
        _cli, _databases, _json, run_recovery_commands, seed_acknowledged_location,
    )

    # Keep the window double, with the real path lease, startup and service.
    create, lease = host._create_service, AppPaths.acquire_lease
    paths, _, _, _, reports = _patch_primary(monkeypatch, tmp_path / "Pat's data [1]")
    monkeypatch.setattr(host, "_create_service", create)
    monkeypatch.setattr(AppPaths, "acquire_lease", lease)
    paths.ensure_directories()
    ledger, history = paths.ledger, paths.history
    options = _databases(paths.root)
    assert initialize_database_pair(ledger, history).state == "ready"
    seed_acknowledged_location(ledger)
    backup = _json("backup", *options)[1]["backups"][0]["path"]
    old_kind = "replaced-reset" if operation == "restore" else "replaced"
    older = paths.root / f"ledger.db.{old_kind}-20200101T010203000000Z"
    older.write_bytes(ledger.read_bytes())
    # Both the additional rows and the only fault are in the WAL.
    with closing(sqlite3.connect(ledger)) as db, db:
        db.setconfig(sqlite3.SQLITE_DBCONFIG_NO_CKPT_ON_CLOSE, True)
        db.execute("PRAGMA foreign_keys=OFF")
        db.executemany(
            "INSERT INTO locations(volume_id, volume_relative_path, volume_relative_path_key, "
            "created_at, last_seen_at) SELECT ?, ?, ?, created_at, last_seen_at FROM locations WHERE id=1",
            [(i, str(i), str(i)) for i in range(2, 7)],
        )
    query = "SELECT * FROM locations ORDER BY id"
    rows = snapshot_query(ledger, query)
    assert len(rows) == 6
    files = {s: Path(f"{ledger}{s}").read_bytes() for s in ("", "-wal", "-shm")}
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "child"))
    child = Child(RESTORE, str(ledger), str(history), "ledger",
                  backup if operation == "restore" else "", "renamed", str(nth))
    try:
        assert child.read() == "ready"
        assert child.read() == "stopped"
    finally:
        child.kill()
    assert not ledger.exists()
    originals = {file: file.read_bytes() for file in paths.root.glob("ledger.db.replaced-*")}
    kept, = (file for file in originals if file != older and file.name.endswith("Z"))
    assert run_desktop(paths, _identity(), startup_error=reports.append) == 1
    report, = reports
    assert "inconsistent-pair" in report and " check " in report
    assert "files beside it may hold its records" in report and "permissions" not in report
    assert all(str(path).replace("'", "''") in report for path in (ledger, history))
    source, target = tmp_path / "source", tmp_path / "target"
    source.mkdir()
    target.mkdir()
    code, _, error = _cli("sync", str(source), str(target), *options)
    assert code == 3 and "inconsistent-pair" in error and "namisync check" in error, error
    assert all(str(path).replace("'", "''") in error for path in (ledger, history))
    code, check, _ = _cli("check", *options)
    assert code == 4 and "ledger: missing" in check
    commands = [line for line in check.splitlines() if line.startswith(("Copy-Item ", "namisync check "))]
    assert len(commands) == nth + 1 and "restore or reset was interrupted" in check
    assert all(older.name not in line and "[[1]" not in line for line in commands)
    assert kept.name + "'" in commands[-2] and "ledger.db'" in commands[-2]
    if nth == 2:
        assert kept.name + "-wal'" in commands[0] and "ledger.db-wal'" in commands[0]
    assert all(str(path).replace("'", "''") in commands[-1] for path in (ledger, history))
    for command in (("restore", "ledger", backup), ("reset", "ledger", "--review-only")):
        code, _, error = _cli(*command, *options)
        assert code == 3 and "target-inconsistent" in error and "\n".join(commands) in error, error
    assert "ledger: foreign-key-violations" in run_recovery_commands(tmp_path, check)
    assert {s: Path(f"{ledger}{s}").read_bytes() for s in files} == files
    assert snapshot_query(ledger, query) == rows
    assert {file: file.read_bytes() for file in originals} == originals


@pytest.mark.parametrize("present", ("current-ledger", "released-history"))
def test_startup_completes_a_one_present_pair_before_binding_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    present: str,
) -> None:
    from _released_fixture import copy_released_role
    from namisync.db.schema import initialize_ledger

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    if present == "current-ledger":
        initialize_ledger(paths.ledger)
    else:
        copy_released_role(paths.root, history=True, name=paths.history.name)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )

    with caplog.at_level("INFO", logger="namisync"):
        result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert (result, reports) == (0, [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert _database_steps(labels) == [
        "validate_databases",
        "upgrade_databases",
        "path_lease.bind_databases",
        "adopt_databases",
    ]
    assert paths.ledger.exists() and paths.history.exists()
    logged = [record.getMessage() for record in caplog.records]
    created = "history" if present == "current-ledger" else "ledger"
    assert f"startup.database_created role={created} reason=missing" in logged
    assert ("startup.databases_migrated history=v8" in logged) == (
        present == "released-history"
    )
    # Roles only: GUI logging records no paths.
    assert not any(
        str(paths.root) in message or ".db" in message for message in logged
    )


@pytest.mark.parametrize("refusal", ("in-use", "newer"))
def test_startup_surfaces_a_migration_or_newer_refusal_before_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal: str,
) -> None:
    import sqlite3
    from contextlib import ExitStack, closing

    from namisync.db.claims import acquire_database_claim

    paths, order, reports = _released_desktop(monkeypatch, tmp_path)
    with ExitStack() as held:
        if refusal == "in-use":
            held.enter_context(acquire_database_claim(paths.history, exclusive=False))
        else:
            with closing(sqlite3.connect(paths.history)) as connection:
                with connection:
                    # A newer history names its role; a role-less one is unsupported.
                    connection.execute(
                        f"UPDATE schema_metadata SET value = '{HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
                    )
                    connection.execute(
                        "INSERT INTO schema_metadata(key, value) VALUES ('role', 'history')"
                    )
        before = {
            path.name: path.read_bytes() for path in paths.root.iterdir()
            if path.is_file() and not path.name.endswith(".claim")
        }
        result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "path_lease.bind_databases" not in labels
    # The window opens before any database work (B21 O2b-1).
    assert labels.index("create_window") < labels.index("validate_databases")
    assert len(reports) == 1
    if refusal == "in-use":
        assert "upgrade_databases" in labels
        assert "NamiSync database pair refused (database-in-use)" in reports[0]
        assert "is in use by NamiSync work" in reports[0]
    else:
        assert "upgrade_databases" not in labels
        assert "NamiSync database pair refused (history-newer)" in reports[0]
        assert f"written by a newer NamiSync (schema version {HISTORY_SCHEMA_VERSION + 1})" in reports[0]
    assert "delete" not in reports[0].lower()
    assert {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and not path.name.endswith(".claim")
    } == before


def test_startup_refuses_a_ledger_backup_copied_into_place_before_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from _db_fixtures import NOW, add_ledger_lineage, stored_ledger_instance
    from namisync.db.schema import initialize_history, initialize_ledger

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    initialize_ledger(paths.ledger)
    initialize_history(paths.history)
    add_ledger_lineage(paths.ledger, "backup-cut", stored_ledger_instance(paths.ledger), NOW)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )
    before = {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    }

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_databases" not in labels
    assert "path_lease.bind_databases" not in labels
    # The window opens before any database work (B21 O2b-1).
    assert labels.index("create_window") < labels.index("validate_databases")
    assert len(reports) == 1
    assert "NamiSync database pair refused (ledger-is-backup)" in reports[0]
    assert f" check --database '{paths.ledger}' --history-database" in reports[0]
    assert reports[0].count(" --history-database ") == 1
    assert not any(word in reports[0].lower() for word in ("delete", "archive", "reset"))
    assert {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    } == before


@pytest.mark.parametrize("version", ("v4", "v5"))
def test_startup_refuses_a_damaged_older_ledger_with_the_damaged_direction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str,
) -> None:
    # B21 closure: the update met SQLite's corrupt error under its claims and
    # the dialog named an access failure; it now gives check's direction.
    from _db_fixtures import damage_table_pages
    from _released_fixture import copy_released_pair
    from _v5_fixture import copy_v5_pair

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    (copy_released_pair if version == "v4" else copy_v5_pair)(paths.root)
    damage_table_pages(paths.ledger)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "upgrade_databases" in labels
    assert "path_lease.bind_databases" not in labels
    assert len(reports) == 1
    assert "NamiSync database pair refused (database-damaged)" in reports[0]
    assert f" check --database '{paths.ledger}' --history-database" in reports[0]
    assert "how to put a backup in its place" not in reports[0]
    assert reports[0].count(" --history-database ") == 1
    assert "could not be safely read" not in reports[0]
    assert not list(paths.root.glob("*.backup-v*"))


@pytest.mark.parametrize(("broken", "reason"), (
    ("damaged", "database-damaged"),
    ("is-backup", "ledger-is-backup"),
    ("unusable", "ledger-contract"),
))
def test_following_the_startup_dialog_repairs_the_windows_own_pair(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, broken: str, reason: str,
) -> None:
    # M2-B23: the dialog named no database, so following it for a pair of
    # --data-dir checked and restored the healthy default pair.
    from contextlib import closing
    import sqlite3

    from _db_fixtures import maintenance_file_bytes
    from _desktop_commands import DefaultPair, commands_in, printed_command
    from namisync.interfaces.service import NamiSyncService

    default = DefaultPair(tmp_path, monkeypatch)
    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    with NamiSyncService(paths.ledger, paths.history) as service:
        assert service.initialize_database_contracts().state == "ready"
        backup = service.backup_databases().backups[0].path
    if broken == "unusable":
        with closing(sqlite3.connect(paths.ledger, isolation_level=None)) as connection:
            connection.execute("DELETE FROM schema_metadata WHERE key = 'format.numeric'")
    else:
        paths.ledger.write_bytes(
            backup.read_bytes() if broken == "is-backup" else b"not SQLite" * 99
        )
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 1

    assert f"NamiSync database pair refused ({reason})" in reports[0]
    (command,) = commands_in(reports[0])
    assert reports[0].endswith("press Ctrl+C.")
    before = maintenance_file_bytes(paths.root)
    checked = default.run(command)
    assert maintenance_file_bytes(paths.root) == before
    ran = default.run(printed_command(
        checked.stdout, "namisync restore ledger <backup file>", command, backup,
    ))
    assert ran.returncode == 0, (checked.stdout, ran.stderr)
    with NamiSyncService(paths.ledger, paths.history) as service:
        assert service.adopt_database_contracts().state == "ready"


def test_startup_directs_discarding_only_an_empty_history_beside_a_healthy_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.db.schema import initialize_ledger

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    initialize_ledger(paths.ledger)
    paths.history.touch()
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )
    before = {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    }

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert "path_lease.bind_databases" not in labels
    assert len(reports) == 1
    assert "NamiSync database pair refused (history-contract)" in reports[0]
    ledger, history = paths.ledger.resolve(), paths.history.resolve()
    assert f"archive or delete the history database file {history} and its" in reports[0]
    assert f"Keep the ledger database {ledger} as it is" in reports[0]
    assert all(
        str(ledger) not in sentence for sentence in re.split(r"\. |\n", reports[0])
        if "archive" in sentence or "delete" in sentence
    )
    assert {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    } == before


# B21 O2c: a ready start adopts both databases after binding them.


def _count_database_admission(
    monkeypatch: pytest.MonkeyPatch, paths: AppPaths,
) -> tuple[list[str], list[str]]:
    """Record each cold full read of a database main file, and each adoption."""

    from namisync.db import contracts

    names = {paths.ledger.name, paths.history.name}
    reads: list[str] = []
    adoptions: list[str] = []
    read_artifact = contracts._read_artifact
    adopt = contracts.DatabaseConnectionOwner.__init__

    def read(path, destination=None, *, expected=None):
        if Path(path).name in names:
            reads.append(Path(path).name)
        return read_artifact(path, destination, expected=expected)

    def owner(self, path, *, history):
        adoptions.append("history" if history else "ledger")
        adopt(self, path, history=history)

    monkeypatch.setattr(contracts, "_read_artifact", read)
    monkeypatch.setattr(contracts.DatabaseConnectionOwner, "__init__", owner)
    return reads, adoptions


def _database_files(paths: AppPaths) -> dict[str, bytes]:
    return {
        path.name: path.read_bytes() for path in paths.root.iterdir()
        if path.is_file() and path.name.startswith(("ledger.db", "history.db"))
        and not path.name.endswith(".claim")
    }


def test_a_ready_start_adopts_its_databases_and_the_first_commands_admit_nothing_cold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.db.schema import initialize_history, initialize_ledger

    seen: dict[str, tuple[list[str], list[str]]] = {}

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        gate = window.startup_gate
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        window.events.loaded.emit()
        challenge = window._startup_test_channel.take()["challenge"]
        assert gate.acknowledge_echo(generation, challenge)
        assert gate.is_open()
        seen["start"] = (list(reads), list(adoptions))
        # The first database-touching commands: a plan's pair check, then
        # ledger and History reads.
        inner = services[0]._service
        assert inner.validate_database_contracts().state == "ready"
        inner.remembered_locations()
        inner.list_history(10)
        seen["commands"] = (
            reads[len(seen["start"][0]):], adoptions[len(seen["start"][1]):],
        )
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(5.0)

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    _synchronous_notice(monkeypatch)
    page = _NoticePage()
    page.attach(webview.window)
    initialize_ledger(paths.ledger)
    initialize_history(paths.history)
    services: list[_RecordedService] = []
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: services.append(_RecordedService(actual, order)) or services[0],
    )
    reads, adoptions = _count_database_admission(monkeypatch, paths)

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert reports == []
    # One cold pair classification (snapshot, recheck and pair recheck of
    # each main), then each owner's own cold check (snapshot and recheck);
    # the pair is then validated live, with no further full read.
    start_reads, start_adoptions = seen["start"]
    assert sorted(start_reads) == ["history.db"] * 5 + ["ledger.db"] * 5
    assert start_adoptions == ["ledger", "history"]
    # After opening, the first commands neither classify cold nor adopt.
    assert seen["commands"] == ([], [])
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert _database_steps(labels) == [
        "validate_databases", "path_lease.bind_databases", "adopt_databases",
    ]
    # The notice still says what each check does.
    assert page.texts(_NOTICE_STATUS) == ["Checking the databases…", "Opening NamiSync…"]


@pytest.mark.parametrize("change", ("ledger-swapped", "history-edited"))
def test_a_database_changed_before_adoption_is_refused_with_the_cold_classification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str,
) -> None:
    import os
    import shutil
    import sqlite3
    from contextlib import closing

    from _db_fixtures import NOW, add_ledger_lineage, stored_ledger_instance
    from namisync.db.schema import initialize_history, initialize_ledger
    from namisync.interfaces.service import NamiSyncService

    paths, order, _webview, _document, reports = _patch_primary(monkeypatch, tmp_path)
    initialize_ledger(paths.ledger)
    initialize_history(paths.history)
    replacement = tmp_path / "replacement-ledger.db"
    shutil.copyfile(paths.ledger, replacement)
    add_ledger_lineage(replacement, "backup-cut", stored_ledger_instance(replacement), NOW)
    monkeypatch.setattr(
        host, "_create_service",
        lambda actual: order.append("create_service") or _RecordedService(actual, order),
    )
    changed: dict[str, bytes] = {}

    def change_then_bind() -> None:
        # After the first classification said ready, before the files are
        # bound and adopted.
        assert order.count("validate_databases") == 1
        if change == "ledger-swapped":
            os.replace(replacement, paths.ledger)
        else:
            with closing(sqlite3.connect(paths.history)) as connection:
                with connection:
                    connection.execute(
                        f"UPDATE schema_metadata SET value = '{HISTORY_SCHEMA_VERSION + 1}' WHERE key = 'schema_version'"
                    )
        changed.update(_database_files(paths))
        order.append("path_lease.bind_databases")

    monkeypatch.setattr(
        AppPaths, "acquire_lease",
        lambda self: order.append("path_lease.acquire") or SimpleNamespace(
            bind_databases=change_then_bind,
            close=lambda: order.append("path_lease.close"),
        ),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert _database_steps(labels) == [
        "validate_databases", "path_lease.bind_databases", "adopt_databases",
    ]
    # The dialog is exactly what a cold classification of the changed pair says.
    probe = NamiSyncService(paths.ledger, paths.history, settings_path=paths.settings)
    try:
        cold = probe.validate_database_contracts()
        refusal = probe.desktop_refusal(cold)
    finally:
        probe.close()
    assert cold.reason == {
        "ledger-swapped": "ledger-is-backup", "history-edited": "history-newer",
    }[change]
    assert reports == [
        f"NamiSync database pair refused ({cold.reason}). {refusal}" + (
            "\n\nTo copy this message, its commands included, press Ctrl+C."
            if "\n" in refusal else ""
        )
    ]
    after = _database_files(paths)
    assert {name: after[name] for name in changed} == changed
    # A ledger adopted before its History was refused keeps the empty
    # sidecars its read-only connection made, as after any first read.
    created = {name: after[name] for name in after.keys() - changed.keys()}
    assert created == (
        {"ledger.db-wal": b"", "ledger.db-shm": created.get("ledger.db-shm")}
        if change == "history-edited" else {}
    )


def test_startup_finalizer_quiesces_registry_before_service_close() -> None:
    order: list[str] = []
    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("reject"),
        wait_for_handlers=lambda: order.append("wait"),
    )
    registry = SimpleNamespace(
        begin_close=lambda: order.append("wake"),
    )
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    cosmetics = SimpleNamespace(close=lambda: order.append("cosmetics.close"))

    failure = host._finalize_primary(
        service,
        dispatcher=dispatcher,
        registry=registry,
        service_shutdown_complete=False,
        logging_configured=False,
        log_path=None,
        lease=None,
        cosmetics=cosmetics,
    )

    assert failure is None
    assert order == [
        "reject",
        "wake",
        "wait",
        "service.close",
        "cosmetics.close",
    ]


def test_startup_finalizer_keeps_cosmetics_open_until_handlers_quiesce() -> None:
    handler_wait_entered = Event()
    release_handler = Event()
    cosmetics_closed = Event()
    results: list[Exception | None] = []

    def wait_for_handlers() -> None:
        handler_wait_entered.set()
        assert release_handler.wait(2.0)

    dispatcher = SimpleNamespace(
        begin_close=lambda: None,
        wait_for_handlers=wait_for_handlers,
    )
    registry = SimpleNamespace(
        begin_close=lambda: None,
    )
    service = _ControllerService([], [_shutdown_view(complete=True)])
    cosmetics = SimpleNamespace(close=cosmetics_closed.set)
    worker = Thread(
        target=lambda: results.append(
            host._finalize_primary(
                service,
                dispatcher=dispatcher,
                registry=registry,
                service_shutdown_complete=False,
                logging_configured=False,
                log_path=None,
                lease=None,
                cosmetics=cosmetics,
            )
        )
    )

    worker.start()
    assert handler_wait_entered.wait(1.0)
    assert not cosmetics_closed.is_set()
    release_handler.set()
    worker.join(2.0)

    assert not worker.is_alive()
    assert cosmetics_closed.is_set()
    assert results == [None]


def test_startup_finalizer_preserves_quiesce_error_without_unsafe_service_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    first = RuntimeError("first cleanup failure")

    def fail_wake() -> None:
        order.append("wake")
        raise first

    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("reject"),
        wait_for_handlers=lambda: order.append("wait"),
    )
    registry = SimpleNamespace(
        begin_close=fail_wake,
    )
    service = _ControllerService(
        order,
        [RuntimeError("later service failure")],
    )
    logged: list[str] = []
    monkeypatch.setattr(
        host,
        "_log_cleanup_failure",
        lambda event, _error, **_options: logged.append(event),
    )

    path_lease = SimpleNamespace(close=lambda: order.append("path.close"))
    cosmetics = SimpleNamespace(close=lambda: order.append("cosmetics.close"))
    native = _LeaseNative(order)
    instance_lease = DesktopInstanceLease("owned", native)
    monkeypatch.setattr(
        host,
        "_shutdown_logging",
        lambda: order.append("logging.close"),
    )

    failure = host._finalize_primary(
        service,
        dispatcher=dispatcher,
        registry=registry,
        service_shutdown_complete=False,
        logging_configured=True,
        log_path=Path("NamiSync.log"),
        lease=instance_lease,
        path_lease=path_lease,
        cosmetics=cosmetics,
    )

    assert failure is first
    assert order == ["reject", "wake"]
    assert logged == ["startup.registry_wake_failed"]


@pytest.mark.parametrize(
    "first_kind",
    ["incomplete", "exception"],
)
def test_startup_finalizer_retains_every_owner_until_complete_retry(
    monkeypatch: pytest.MonkeyPatch,
    first_kind: str,
) -> None:
    order: list[object] = []
    logged: list[str] = []
    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("reject"),
        wait_for_handlers=lambda: order.append("wait"),
    )
    registry = SimpleNamespace(
        begin_close=lambda: order.append("wake"),
    )
    first_outcome = (
        _shutdown_view(complete=False)
        if first_kind == "incomplete"
        else RuntimeError("injected close failure")
    )
    service = _ControllerService(
        order,
        [first_outcome, _shutdown_view(complete=True)],
    )
    path_lease = SimpleNamespace(close=lambda: order.append("path.close"))
    instance_lease = DesktopInstanceLease("owned", _LeaseNative(order))
    monkeypatch.setattr(
        host,
        "_shutdown_logging",
        lambda: order.append("logging.close"),
    )
    monkeypatch.setattr(
        host,
        "_log_cleanup_failure",
        lambda event, _error, **_options: logged.append(event),
    )
    options = {
        "dispatcher": dispatcher,
        "registry": registry,
        "service_shutdown_complete": False,
        "logging_configured": True,
        "log_path": Path("NamiSync.log"),
        "lease": instance_lease,
        "path_lease": path_lease,
        "close_presentation": lambda: order.append("presentation.close"),
        "cosmetics": SimpleNamespace(
            close=lambda: order.append("cosmetics.close")
        ),
    }

    first_failure = host._finalize_primary(service, **options)

    assert first_failure is not None
    assert order == ["reject", "wake", "wait", "service.close"]

    retry_failure = host._finalize_primary(service, **options)

    assert retry_failure is None
    assert order == [
        "reject",
        "wake",
        "wait",
        "service.close",
        "reject",
        "wake",
        "wait",
        "service.close",
        "presentation.close",
        "cosmetics.close",
        "logging.close",
        "path.close",
        ("lease.close", "owned"),
    ]
    assert logged == (
        ["startup.service_cleanup_failed"]
        if first_kind == "exception"
        else []
    )


def test_initialized_refusal_aborts_without_destroy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_security(*_args) -> None:
        raise RuntimeError("origin was unavailable")

    paths, _order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=fail_security,
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert webview.window.destroy_count == 0
    assert webview.cosmetics.closed
    assert reports == ["origin was unavailable"]


def test_appearance_configuration_failure_keeps_opaque_safe_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        drive_startup_handshake(webview.window)

    paths, order, _webview, document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )
    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda _window, *_args: (_ for _ in ()).throw(
            RuntimeError("injected material failure")
        ),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert document.is_attached
    assert "service.close" in order
    assert "appearance.configuration_failed" in caplog.text


def test_frame_configuration_failure_keeps_the_stock_frame_and_starts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        drive_startup_handshake(webview.window)

    paths, order, _webview, document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )
    monkeypatch.setattr(
        host,
        "_configure_window_frame",
        lambda _window, _appearance: (_ for _ in ()).throw(
            RuntimeError("injected frame failure")
        ),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert document.is_attached
    assert "service.close" in order
    assert "frame.configuration_failed" in caplog.text


def test_frame_registers_at_before_show_and_follows_appearance_material(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from namisync.interfaces.web import frame

    paths, _order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
    )
    configured: list[object] = []
    observers: list[object] = []
    original = frame.configure_window_frame

    def configure(window: object) -> object:
        controller = original(window, native=object())
        configured.append(controller)
        return controller

    class _Appearance:
        def request_initial_surface_settlement(self, callback) -> None:
            callback(None)

        def observe_material(self, observer) -> None:
            observers.append(observer)

        def close(self) -> None:
            pass

    monkeypatch.setattr(frame, "configure_window_frame", configure)
    monkeypatch.setattr(host, "_configure_window_frame", _REAL_CONFIGURE_WINDOW_FRAME)
    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda _window, *_args: _Appearance(),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert len(configured) == 1
    assert observers == [configured[0].material_presented]
    events = webview.window.events
    session, feedback, caption = events.before_show.handlers
    assert feedback.__name__ == "bind_feedback"
    assert session.__qualname__ == "configure_session_end.<locals>.before_show"
    assert caption == configured[0]._before_show
    assert configured[0]._before_show not in events.before_load.handlers


def test_reload_reuses_the_single_document_channel_owner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channel_constructions = 0
    first_channel: StartupHandshakeDocumentChannel | None = None

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        drive_startup_handshake(webview.window)
        webview.window.events.before_load.emit()

    paths, _order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )

    def channel_factory(window: object) -> object:
        nonlocal channel_constructions, first_channel
        channel_constructions += 1
        if channel_constructions != 1:
            raise AssertionError("document channel was reconstructed on reload")
        first_channel = StartupHandshakeDocumentChannel(window)
        return first_channel

    monkeypatch.setattr(host, "_document_channel", channel_factory)

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert channel_constructions == 1
    assert first_channel is not None
    assert len(first_channel.posts) == 1


def test_replacement_before_initial_open_waits_for_user_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        document.emit_replacement()
        window.events.before_load.emit()
        window.events.loaded.emit()
        assert window.startup_gate.command_context() is None
        assert status.text == host._RELOADED_WINDOW_MESSAGE
        assert "service.close" not in order
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(1.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    status = SimpleNamespace(text="Starting...", attributes={})
    webview.window.dom = SimpleNamespace(get_element=lambda _selector: status)

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert order.count("service.close") == 1


def test_x_before_replacement_closes_without_successor_loaded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        assert window.events.closing.emit() == [False]
        assert "service.close" not in order
        document.emit_replacement()
        assert window.destroyed.wait(1.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )

    assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    assert reports == []
    assert order.count("service.close") == 1
    assert order.index("reject_dispatch") < order.index("wait_handlers")
    assert order.index("registry.begin_close") < order.index("wait_handlers")
    assert order.index("wait_handlers") < order.index("service.close")
    assert webview.window.destroy_count == 1


def test_x_after_replacement_closes_without_successor_loaded_or_late_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    deadlines: list[object] = []
    canceled: list[bool] = []

    def schedule(_delay: float, callback: object) -> object:
        deadlines.append(callback)
        return lambda: canceled.append(True)

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        window.events.loaded.emit()
        assert len(deadlines) == 1
        document.emit_replacement()
        assert canceled == [True]
        deadlines[0]()
        assert reports == []
        assert window.startup_gate.command_context() is None
        assert "service.close" not in order
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(1.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )

    assert run_desktop(
        paths,
        _identity(),
        startup_error=reports.append,
        startup_deadline_scheduler=schedule,
    ) == 0
    assert reports == []
    assert order.count("service.close") == 1
    assert order.index("reject_dispatch") < order.index("wait_handlers")
    assert order.index("registry.begin_close") < order.index("wait_handlers")
    assert order.index("wait_handlers") < order.index("service.close")
    assert webview.window.destroy_count == 1


def test_third_document_contains_a_held_refused_native_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    returned = Event()
    release_return = Event()
    responses: list[object] = []
    evaluations: list[object] = []
    failures: list[BaseException] = []
    inner_evaluations: list[str] = []
    worker: Thread | None = None

    def start(webview, *, on_initialized, storage_path) -> None:
        nonlocal worker
        del storage_path
        on_initialized()
        window = webview.window
        drive_startup_handshake(window)
        document.emit_replacement()
        window.events.before_load.emit()
        window.events.loaded.emit()
        assert dispatcher._document_generation == 2

        def delayed_return() -> None:
            try:
                response = window.exposed_functions[0](json.dumps({
                    "schema_version": 1,
                    "request_id": "a" * 32,
                    "command": "refused_probe",
                    "payload": {},
                }))
                responses.append(response)
                returned.set()
                assert release_return.wait(2.0)
                evaluations.append(window.evaluate_js("obsolete native return"))
            except BaseException as error:
                failures.append(error)
                returned.set()

        worker = Thread(target=delayed_return)
        worker.start()
        assert returned.wait(1.0)
        assert not failures
        assert responses[0]["response"]["error"]["code"] == "bridge_unavailable"
        assert dispatcher._admitted == 1

        document.emit_replacement()
        assert dispatcher._document_generation == 3
        window.events.before_load.emit()
        assert dispatcher._document_generation == 3
        window.events.loaded.emit()
        assert window.startup_gate.command_context() is None
        with dispatcher._handler_condition:
            custody = next(iter(dispatcher._native_responses.values()))
            assert custody.browser_released
            assert custody.completion_released
            assert custody.owner.is_alive()
            assert dispatcher._admitted == 1

        release_return.set()
        worker.join(1.0)
        assert not worker.is_alive()
        assert not failures
        assert evaluations == [None]
        assert inner_evaluations == []
        dispatcher.wait_for_handlers(1.0)

    paths, _order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    document.require_trusted = lambda: None
    webview.window.evaluate_js = (
        lambda script: inner_evaluations.append(script) or "evaluated"
    )
    status = SimpleNamespace(text="Starting...", attributes={})
    webview.window.dom = SimpleNamespace(get_element=lambda _selector: status)
    dispatcher = BridgeDispatcher(
        document=document,
        commands={"refused_probe": CommandSpec(
            validate_payload=lambda payload: payload,
            handler=lambda _payload: pytest.fail("retired command ran"),
            response_policy=CommandResponsePolicy.INTERACTIVE,
        )},
        admit=lambda _name: AdmissionRefused(),
    )
    dispatcher._bind_document_channel = lambda _channel: None
    monkeypatch.setattr(host, "_bridge_dispatcher", lambda *_args: dispatcher)

    try:
        assert run_desktop(paths, _identity(), startup_error=reports.append) == 0
    finally:
        release_return.set()
        if worker is not None:
            worker.join(1.0)
    assert reports == []


def test_host_readiness_acknowledgment_is_exact_and_reload_retires_prior_post(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Core:
        def __init__(self) -> None:
            self.encoded: list[str] = []

        def PostWebMessageAsJson(self, value: str) -> None:
            self.encoded.append(value)

    class RecordingChannel(DocumentChannel):
        def __init__(self, native_window: object) -> None:
            super().__init__(native_window, require_acknowledgment=True)
            self.acknowledgments: list[tuple[DocumentPostKind, object, bool]] = []

        def acknowledge(
            self,
            kind: DocumentPostKind,
            acknowledgment: object,
        ) -> bool:
            accepted = super().acknowledge(kind, acknowledgment)
            self.acknowledgments.append((kind, acknowledgment, accepted))
            return accepted

    core = Core()
    native_window = SimpleNamespace(
        InvokeRequired=False,
        browser=SimpleNamespace(
            webview=SimpleNamespace(CoreWebView2=core),
        ),
    )
    channel = RecordingChannel(native_window)
    captured: dict[str, object] = {}
    publication_openings: list[object] = []
    generation_order: list[str] = []

    original_replace_document = channel.replace_document

    def replace_document() -> None:
        generation_order.append("replace")
        original_replace_document()

    channel.replace_document = replace_document

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        gate = webview.window.startup_gate
        readiness_echo = captured["readiness_echo"]
        appearance_acknowledged = captured["appearance_acknowledged"]

        webview.window.events.before_load.emit()
        generation = gate.command_context().generation
        gate.acknowledge_shell(generation)
        webview.window.events.loaded.emit()
        challenge = json.loads(core.encoded[-1])["challenge"]
        wrong_challenge = ("0" if challenge[0] != "0" else "1") + challenge[1:]
        assert publication_openings == []

        appearance_acknowledged(generation)
        assert channel.acknowledgments[-1] == (
            DocumentPostKind.REPLACEABLE,
            generation,
            False,
        )
        assert not gate.is_open()
        assert not readiness_echo(generation, wrong_challenge)
        assert channel.acknowledgments[-1] == (
            DocumentPostKind.REQUIRED,
            (generation, wrong_challenge),
            False,
        )
        assert not gate.is_open()
        assert readiness_echo(generation, challenge)
        assert channel.acknowledgments[-1] == (
            DocumentPostKind.REQUIRED,
            (generation, challenge),
            True,
        )
        assert gate.is_open()
        assert publication_openings == [channel]

        document.emit_replacement()
        assert gate.command_context() is None
        assert generation_order[-2:] == ["revoke", "replace"]
        webview.window.events.before_load.emit()
        webview.window.events.loaded.emit()
        assert status.text == host._RELOADED_WINDOW_MESSAGE
        assert status.attributes["hidden"] is None
        assert len(core.encoded) == 1
        revocations = generation_order.count("revoke")
        retirements = _order.count("retire_document_responses")
        document.emit_replacement()
        assert generation_order.count("revoke") == revocations
        assert generation_order.count("replace") == 2
        assert _order.count("retire_document_responses") == retirements + 1
        webview.window.events.before_load.emit()
        assert generation_order.count("replace") == 2
        assert _order.count("retire_document_responses") == retirements + 1

        assert not readiness_echo(generation, challenge)
        assert channel.acknowledgments[-1] == (
            DocumentPostKind.REQUIRED,
            (generation, challenge),
            False,
        )
        assert not gate.is_open()
        assert publication_openings == [channel]
        assert "service.close" not in _order

    paths, _order, webview, document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )
    status = SimpleNamespace(text="Starting...", attributes={})
    webview.window.dom = SimpleNamespace(get_element=lambda _selector: status)
    original_commands = host._production_commands

    def capture_commands(**dependencies: object) -> object:
        captured.update(dependencies)
        return original_commands(**dependencies)

    class Appearance:
        def __init__(self) -> None:
            self.channel: object | None = None

        def _bind_document_channel(self, bound: object) -> None:
            self.channel = bound

        def request_initial_surface_settlement(self, callback: object) -> None:
            callback(None)

        def _open_document_publication(self, _generation: int) -> bool:
            publication_openings.append(self.channel)
            return True

        def _revoke_document_publication(self, _generation: int) -> None:
            generation_order.append("revoke")

        def close(self) -> None:
            return None

    monkeypatch.setattr(host, "_production_commands", capture_commands)
    monkeypatch.setattr(host, "_document_channel", lambda _window: channel)
    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda *_args: Appearance(),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert webview.window.destroy_count == 0


def test_initial_channel_bind_failure_uses_startup_refusal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        webview.window.events.before_load.emit()
        assert webview.window.destroyed.wait(1.0)

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )
    monkeypatch.setattr(
        host,
        "_document_channel",
        lambda _window: (_ for _ in ()).throw(RuntimeError("injected bind failure")),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["NamiSync could not bind its document channel"]
    assert webview.window.destroy_count == 1
    assert order.index("reject_dispatch") < order.index("appearance.close")


def test_appearance_cleanup_failure_is_nonfatal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
    )

    class Appearance:
        def request_initial_surface_settlement(self, callback) -> None:
            callback(None)

        def close(self) -> None:
            order.append("appearance.close")
            raise RuntimeError("injected appearance cleanup failure")

    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda _window, *_args: Appearance(),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert order.index("service.close") < order.index("appearance.close")
    assert "appearance.cleanup_failed" in caplog.text


def test_unsafe_window_surface_refuses_startup_before_open_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        webview.window.events.before_load.emit()
        webview.startup_gate.acknowledge_shell(1)
        webview.window.events.loaded.emit()

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=start,
    )

    class Appearance:
        def request_initial_surface_settlement(self, callback) -> None:
            callback(
                RuntimeError(
                    "NamiSync could not establish a readable window material"
                )
            )

        def close(self) -> None:
            order.append("appearance.close")

    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda _window, *_args: Appearance(),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["NamiSync could not establish a readable window material"]
    assert webview.window.destroy_count == 1
    assert order.count("appearance.close") == 1


def test_security_failure_never_attempts_appearance_configuration(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_security(*_args) -> None:
        raise RuntimeError("security failure")

    paths, _order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=fail_security,
    )
    configured: list[object] = []
    monkeypatch.setattr(
        host,
        "_configure_window_appearance",
        lambda window, *_args: configured.append(window),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["security failure"]
    assert configured == []


def test_close_hooks_quiesce_tasks_without_retiring_appearance() -> None:
    order: list[str] = []
    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("reject"),
        wait_for_handlers=lambda: order.append("wait"),
    )
    registry = SimpleNamespace(
        begin_close=lambda: order.append("wake"),
    )

    service = SimpleNamespace(finish_maintenance=lambda _waiting: order.append("maintenance"))

    hooks = host._desktop_close_hooks(dispatcher, registry, service)
    host._quiesce_desktop(hooks)

    assert order == [
        "reject",
        "wake",
        "maintenance",
        "wait",
    ]


def test_guard_or_loaded_refusal_destroys_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failed_attachment(window, url, document, renderer_callback) -> None:
        del window, url, renderer_callback
        document.attachment_error = "native event subscription failed"

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        original_destroy = webview.window.destroy

        def destroy() -> None:
            order.append("destroy")
            original_destroy()

        webview.window.destroy = destroy
        webview.window.events.loaded.emit()
        webview.window.events.loaded.emit()

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=failed_attachment,
        start=start,
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert webview.window.destroy_count == 1
    assert order.index("reject_dispatch") < order.index("appearance.close")
    assert order.index("registry.begin_close") < order.index("appearance.close")
    assert order.index("appearance.close") < order.index("destroy")
    assert reports == [
        "WebView2 security guards could not attach: "
        "native event subscription failed"
    ]


def test_original_startup_failure_survives_cleanup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_security(*_args) -> None:
        raise RuntimeError("original startup failure")

    paths, _order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=fail_security,
        close_error=RuntimeError("secondary cleanup failure"),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["original startup failure"]


def test_post_logging_startup_failure_is_recorded_once_before_finalization(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_after_initialization(
        webview,
        *,
        on_initialized,
        storage_path,
    ) -> None:
        del webview, storage_path
        on_initialized()
        raise RuntimeError("original startup failure")

    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=fail_after_initialization,
    )
    monkeypatch.setattr(
        host,
        "_log_startup_failure",
        lambda error: order.append(("startup.failed", type(error).__name__)),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["original startup failure"]
    labels = [entry[0] if isinstance(entry, tuple) else entry for entry in order]
    assert labels.count("startup.failed") == 1
    assert labels.index("startup.failed") < labels.index("service.close")
    assert labels.index("startup.failed") < labels.index("appearance.close")
    assert labels.index("startup.failed") < labels.index("shutdown_logging")
    assert labels.index("startup.failed") < labels.index("path_lease.close")
    assert labels.index("startup.failed") < labels.index("lease.close")


def test_pre_logging_failure_does_not_attempt_startup_diagnostic(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
    )
    monkeypatch.setattr(
        host,
        "_configure_logging",
        lambda _paths: (_ for _ in ()).throw(RuntimeError("logging unavailable")),
    )
    monkeypatch.setattr(
        host,
        "_log_startup_failure",
        lambda _error: pytest.fail("pre-logging failure was logged"),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["logging unavailable"]
    assert "path_lease.close" in order
    assert any(
        isinstance(entry, tuple) and entry[0] == "lease.close"
        for entry in order
    )


@pytest.mark.parametrize(
    "diagnostic_failure",
    [RuntimeError("diagnostic failure"), KeyboardInterrupt()],
)
def test_startup_diagnostic_failure_cannot_replace_original_or_skip_teardown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    diagnostic_failure: BaseException,
) -> None:
    def fail_after_initialization(
        webview,
        *,
        on_initialized,
        storage_path,
    ) -> None:
        del webview, storage_path
        on_initialized()
        raise RuntimeError("original startup failure")

    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=fail_after_initialization,
    )
    monkeypatch.setattr(
        host,
        "_log_startup_failure",
        lambda _error: (_ for _ in ()).throw(diagnostic_failure),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["original startup failure"]
    assert "service.close" in order
    assert "appearance.close" in order
    assert "shutdown_logging" in order
    assert "path_lease.close" in order
    assert any(
        isinstance(entry, tuple) and entry[0] == "lease.close"
        for entry in order
    )


@pytest.mark.parametrize("cleanup", ("cosmetics", "logging", "mutex"))
def test_original_failure_survives_and_records_late_cleanup_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cleanup: str,
) -> None:
    def fail_security(*_args) -> None:
        raise RuntimeError("original startup failure")

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=fail_security,
        lease_error=(
            RuntimeError("mutex release failed")
            if cleanup == "mutex"
            else None
        ),
    )
    if cleanup == "logging":
        monkeypatch.setattr(
            host,
            "_shutdown_logging",
            lambda: (_ for _ in ()).throw(
                RuntimeError("logging shutdown failed")
            ),
        )
    elif cleanup == "cosmetics":
        webview.cosmetics.close = lambda: (_ for _ in ()).throw(
            RuntimeError("cosmetic state shutdown failed")
        )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == ["original startup failure"]
    event = {
        "cosmetics": "startup.cosmetic_cleanup_failed",
        "logging": "startup.logging_cleanup_failed",
        "mutex": "startup.mutex_cleanup_failed",
    }[cleanup]
    assert (
        "cleanup_failure",
        event,
        "RuntimeError",
        None if cleanup == "cosmetics" else paths.log_file,
    ) in order


def test_loaded_watchdog_records_destroy_failure_without_raising(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failed_attachment(window, url, document, renderer_callback) -> None:
        del window, url, renderer_callback
        document.attachment_error = "guard attachment failed"

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        webview.window.destroy = lambda: (_ for _ in ()).throw(
            RuntimeError("destroy failed")
        )
        webview.window.events.loaded.emit()

    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=failed_attachment,
        start=start,
    )
    monkeypatch.setattr(
        host,
        "_post_native_window_close",
        lambda _window: order.append("native_close"),
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == [
        "WebView2 security guards could not attach: guard attachment failed"
    ]
    assert (
        "cleanup_failure",
        "startup.window_destroy_failed",
        "RuntimeError",
        None,
    ) in order
    assert order.index("reject_dispatch") < order.index("native_close")
    assert order.index("registry.begin_close") < order.index("native_close")


def test_loaded_refusal_closes_authority_before_destroy_fallback_and_unblocks_loop(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def failed_attachment(window, url, document, renderer_callback) -> None:
        del window, url, renderer_callback
        document.attachment_error = "guard attachment failed"

    dispatcher_holder: dict[str, object] = {}

    class Dispatcher:
        def __init__(self) -> None:
            self.closed = False

        def begin_close(self) -> None:
            order.append("reject_dispatch")
            self.closed = True

        def wait_for_handlers(self) -> None:
            order.append("wait_handlers")

        def _retire_document_responses(self) -> None:
            order.append("retire_document_responses")

        def _dispatch_native(self, _body: str) -> str:
            return "bridge_unavailable" if self.closed else "accepted"

    def make_dispatcher(
        _document: object,
        _commands: object,
        _startup_gate: object,
    ) -> Dispatcher:
        dispatcher = Dispatcher()
        dispatcher_holder["value"] = dispatcher
        return dispatcher

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()

        def refuse_public_destroy() -> None:
            order.append("destroy")
            raise RuntimeError("public destroy refused")

        webview.window.destroy = refuse_public_destroy
        webview.window.events.loaded.emit()
        exposed_dispatch = webview.window.exposed_functions[0]
        assert exposed_dispatch("{}") == "bridge_unavailable"
        webview.window.events.loaded.emit()
        assert webview.window.destroyed.wait(1.0)

    paths, order, webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        configure_security=failed_attachment,
        start=start,
    )
    monkeypatch.setattr(host, "_bridge_dispatcher", make_dispatcher)

    def native_close(window: object) -> None:
        dispatcher = dispatcher_holder["value"]
        assert dispatcher.closed
        assert "registry.begin_close" in order
        order.append("native_close")
        window.destroyed.set()

    monkeypatch.setattr(host, "_post_native_window_close", native_close)

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 1
    assert reports == [
        "WebView2 security guards could not attach: guard attachment failed"
    ]
    assert order.count("destroy") == 1
    assert order.count("native_close") == 1
    assert order.count("appearance.close") == 1
    assert order.index("reject_dispatch") < order.index("registry.begin_close")
    assert order.index("registry.begin_close") < order.index("appearance.close")
    assert order.index("appearance.close") < order.index("destroy")
    assert order.index("destroy") < order.index("native_close")


def test_destroy_once_uses_one_native_fallback_and_does_not_claim_success(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    state = host._StartupState()
    window = SimpleNamespace(
        destroy=lambda: order.append("destroy")
        or (_ for _ in ()).throw(RuntimeError("public refusal"))
    )
    logged: list[str] = []
    monkeypatch.setattr(
        host,
        "_post_native_window_close",
        lambda _window: order.append("native_close")
        or (_ for _ in ()).throw(RuntimeError("native refusal")),
    )
    monkeypatch.setattr(
        host,
        "_log_cleanup_failure",
        lambda event, _error, **_options: logged.append(event),
    )

    assert state.destroy_once(window) is False
    assert state.destroy_once(window) is False

    assert order == ["destroy", "native_close"]
    assert logged == [
        "startup.window_destroy_failed",
        "startup.native_window_close_failed",
    ]


def test_destroy_once_falls_back_when_public_destroy_silently_does_not_close(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []
    closed = Event()
    state = host._StartupState()
    window = SimpleNamespace(
        events=SimpleNamespace(closed=closed),
        destroy=lambda: order.append("destroy"),
    )
    logged: list[tuple[str, str]] = []

    def native_close(_window: object) -> None:
        order.append("native_close")
        closed.set()

    monkeypatch.setattr(host, "_post_native_window_close", native_close)
    monkeypatch.setattr(
        host,
        "_log_cleanup_failure",
        lambda event, error, **_options: logged.append(
            (event, str(error))
        ),
    )

    assert state.destroy_once(window) is True
    assert state.destroy_once(window) is False
    assert order == ["destroy", "native_close"]
    assert logged == [
        (
            "startup.window_destroy_failed",
            "public window destroy returned before closure",
        )
    ]


def test_native_close_posts_one_wm_close_to_the_public_native_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[int, int, int, int]] = []

    class PostMessage:
        argtypes: object = None
        restype: object = None

        def __call__(
            self,
            handle: int,
            message: int,
            word: int,
            long_value: int,
        ) -> bool:
            calls.append((handle, message, word, long_value))
            return True

    post_message = PostMessage()
    monkeypatch.setattr(
        host.ctypes,
        "WinDLL",
        lambda name, *, use_last_error: SimpleNamespace(
            PostMessageW=post_message,
            name=name,
            use_last_error=use_last_error,
        ),
    )
    handle = SimpleNamespace(ToInt64=lambda: 12345)

    host._post_native_window_close(
        SimpleNamespace(native=SimpleNamespace(Handle=handle))
    )

    assert calls == [(12345, host._WM_CLOSE, 0, 0)]
    assert post_message.argtypes == (
        host.wintypes.HWND,
        host.wintypes.UINT,
        host.wintypes.WPARAM,
        host.wintypes.LPARAM,
    )
    assert post_message.restype is host.wintypes.BOOL


@pytest.mark.parametrize("handle", (0, -1))
def test_native_close_rejects_an_invalid_handle(
    monkeypatch: pytest.MonkeyPatch,
    handle: int,
) -> None:
    monkeypatch.setattr(
        host.ctypes,
        "WinDLL",
        lambda *_args, **_kwargs: pytest.fail("invalid handle loaded user32"),
    )

    with pytest.raises(RuntimeError, match="no native close handle"):
        host._post_native_window_close(
            SimpleNamespace(native=SimpleNamespace(Handle=handle))
        )


def test_native_close_reports_a_failed_post(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class PostMessage:
        argtypes: object = None
        restype: object = None

        def __call__(self, *_args: object) -> bool:
            return False

    monkeypatch.setattr(
        host.ctypes,
        "WinDLL",
        lambda *_args, **_kwargs: SimpleNamespace(PostMessageW=PostMessage()),
    )
    monkeypatch.setattr(host.ctypes, "get_last_error", lambda: 5)

    with pytest.raises(OSError):
        host._post_native_window_close(
            SimpleNamespace(native=SimpleNamespace(Handle=12345))
        )


def _close_hooks(order: list[str]) -> host._DesktopCloseHooks:
    return host._DesktopCloseHooks(
        reject_dispatch=lambda: order.append("reject"),
        wake_waiters=lambda: order.append("wake"),
        finish_maintenance=lambda _waiting: None,
        wait_for_handlers=lambda: order.append("wait"),
    )


class _ControllerWindow:
    def __init__(self, order: list[str]) -> None:
        self.order = order
        self.controller: host._DesktopCloseController | None = None
        self.destroy_count = 0
        self.destroyed = Event()
        self.recursive_close_results: list[bool | None] = []

    def destroy(self) -> None:
        self.order.append("destroy")
        assert self.controller is not None
        result = self.controller._on_closing()
        self.recursive_close_results.append(result)
        if result is False:
            return
        self.destroy_count += 1
        self.destroyed.set()


class _ControllerService:
    def __init__(
        self,
        order: list[str],
        outcomes: list[object],
        *,
        entered: Event | None = None,
        release: Event | None = None,
    ) -> None:
        self.order = order
        self.outcomes = outcomes
        self.entered = entered
        self.release = release
        self.close_threads: list[object] = []
        self.close_count = 0

    def finish_maintenance(self, waiting):
        """No database work runs here."""

    def close(self):
        self.order.append("service.close")
        self.close_threads.append(current_thread())
        self.close_count += 1
        if self.entered is not None:
            self.entered.set()
        if self.release is not None:
            assert self.release.wait(2.0)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _shutdown_view(*, complete: bool):
    return SimpleNamespace(
        complete=complete,
        unfinished=() if complete else ("admitted",),
        custody_released=complete,
    )


def test_disc_b2_delivery_shutdown_wakes_reader_before_observer_release() -> None:
    from namisync.interfaces.task_port import (
        TaskShellView,
        TaskStartOutcome,
        TaskStartView,
    )
    from namisync.interfaces.web.drain import TaskRegistry
    from namisync.workflows import LocationCandidate
    from namisync.workflows.views import SessionEventView
    from tests.interfaces.web._drain_fixtures import SETUP_OPTIONS, _setup_folders

    task_id = "task-" + "a" * 32
    request_id = "b" * 32
    session_id = "c" * 32
    command_id = "d" * 32
    reader_waiting = Event()
    reader_finished = Event()
    reader_failures: list[BaseException] = []
    order: list[str] = []

    class ObservedCondition(Condition):
        def wait(self, timeout: float | None = None) -> bool:
            reader_waiting.set()
            return super().wait(timeout)

    class Lifecycle:
        sink: object | None = None

        def create_task_shell(self, command_id: str, delivery_factory) -> TaskShellView:
            del command_id
            delivery_factory(task_id)
            return TaskShellView(task_id)

        def start_task_setup_plan(
            self,
            shell_task_id: str,
            source,
            target,
            options,
            *,
            command_id: str,
            signature,
            delivery_factory,
        ) -> TaskStartOutcome:
            del command_id, signature
            self.sink = delivery_factory(shell_task_id)
            return TaskStartOutcome(
                TaskStartView(shell_task_id, request_id, session_id),
                "sync-plan", _setup_folders(source.path, target.path),
            )

        def finish_maintenance(self, waiting):
            """No database work runs here."""

        def close(self):
            order.append("service.close")
            assert reader_finished.wait(1.0)
            order.append("observer.release")
            return _shutdown_view(complete=True)

    lifecycle = Lifecycle()
    from namisync.interfaces.task_port import TaskUnavailableError

    registry = TaskRegistry(lifecycle)
    shell = registry.create_task_shell("f" * 32)
    started = registry.start_setup_plan(
        shell.task_id,
        LocationCandidate.literal("source"),
        LocationCandidate.literal("target"),
        SETUP_OPTIONS,
        command_id=command_id,
        wire_intent=("start-plan", shell.task_id, "source", "target"),
    )
    task = registry._tasks[started.task_id]
    task.condition = ObservedCondition()
    assert callable(lifecycle.sink)

    def event(sequence: int) -> SessionEventView:
        return SessionEventView(
            session_id,
            sequence,
            "2026-01-01T00:00:00+00:00",
            1,
            "StateChanged",
            MappingProxyType({"state": "running"}),
        )

    lifecycle.sink(event(1))
    snapshot = registry.read_task_snapshot(started.task_id, session_id, after_revision=None)
    assert snapshot["revision"] == 1

    def wait_for_snapshot() -> None:
        try:
            registry.read_task_snapshot(started.task_id, session_id, after_revision=snapshot["revision"])
        except TaskUnavailableError:
            pass
        except BaseException as error:
            reader_failures.append(error)
        finally:
            reader_finished.set()

    producer = Thread(target=wait_for_snapshot)
    producer.start()
    assert reader_waiting.wait(1.0)
    assert not reader_finished.is_set()

    real_begin_close = registry.begin_close

    def close_delivery() -> None:
        order.append("delivery.close")
        real_begin_close()

    registry.begin_close = close_delivery
    dispatcher = SimpleNamespace(
        begin_close=lambda: order.append("dispatch.reject"),
        wait_for_handlers=lambda: order.append("handlers.drained"),
    )
    window = _ControllerWindow(order)
    controller = host._DesktopCloseController(
        window,
        lifecycle,
        host._desktop_close_hooks(dispatcher, registry, lifecycle),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: pytest.fail("complete shutdown requested a retry"),
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    assert window.destroyed.wait(1.0)
    producer.join(1.0)

    assert not producer.is_alive()
    assert reader_failures == []
    assert order.index("dispatch.reject") < order.index("delivery.close")
    assert order.index("delivery.close") < order.index("handlers.drained")
    assert order.index("handlers.drained") < order.index("service.close")
    assert order.index("service.close") < order.index("observer.release")
    assert order.index("observer.release") < order.index("destroy")
    assert controller.service_shutdown_complete


def _wait_until(predicate, *, timeout: float = 2.0) -> None:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if predicate():
            return
        Event().wait(0.005)
    raise AssertionError("condition did not become true before timeout")


def test_startup_readiness_refusal_records_before_normal_service_close() -> None:
    order: list[str] = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: False,
    )
    window.controller = controller
    assert controller._mark_loaded() is True

    claimed = controller._begin_readiness_refusal(
        lambda: order.append("failure.recorded")
    )
    controller._wait_for_attempt()

    assert claimed is True
    assert order == [
        "failure.recorded",
        "reject",
        "wake",
        "wait",
        "service.close",
        "destroy",
    ]
    assert service.close_count == 1
    assert window.destroy_count == 1


def test_startup_readiness_refusal_does_not_override_close_in_flight() -> None:
    order: list[str] = []
    entered = Event()
    release = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(
        order,
        [_shutdown_view(complete=True)],
        entered=entered,
        release=release,
    )
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: pytest.fail("healthy close prompted for retry"),
    )
    window.controller = controller
    assert controller._mark_loaded() is True
    assert controller._on_closing() is False
    assert entered.wait(1.0)

    claimed = controller._begin_readiness_refusal(
        lambda: order.append("failure.recorded")
    )

    assert claimed is None
    assert "failure.recorded" not in order
    assert service.close_count == 1
    assert window.destroy_count == 0
    release.set()
    assert window.destroyed.wait(1.0)
    assert service.close_count == 1
    assert window.destroy_count == 1


def test_initial_handshake_opens_with_the_existing_close_controller() -> None:
    order: list[str] = []
    publications: list[object] = []
    posts: list[tuple[int, str, object]] = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: False,
    )
    window.controller = controller
    assert controller._mark_loaded() is True
    gate = _startup_gate()
    gate.bind(
        request_surface_settlement=publications.append,
        request_challenge_post=lambda generation, challenge, callback: posts.append(
            (generation, challenge, callback)
        ),
        open_desktop=lambda _generation: controller._mark_loaded(),
        refuse_desktop=pytest.fail,
    )
    gate.begin_generation()

    gate.native_loaded()
    gate.acknowledge_shell(1)
    publications[0](None)
    posts[0][2](None)
    assert gate.acknowledge_echo(posts[0][0], posts[0][1])

    assert gate.is_open()
    assert controller._is_open()
    assert service.close_count == 0


@pytest.mark.parametrize("pairs", ["-2", "49", "false", "1.0", "[]", "9" * 100, None])
def test_unusable_pair_count_never_claims_the_batch_is_empty(pairs):
    pending = SimpleNamespace(Wait=lambda _ms: True, Result=pairs)
    assert host._unsubmitted_pairs(None, 1, pending) is None
    question = host._exit_question(DesktopExit(), None)
    assert "Could not confirm the pair list" in question


def test_close_decision_waits_for_the_actual_pair_and_preserves_the_desktop_on_stay(monkeypatch):
    order = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    service.prepare_desktop_exit = lambda: order.append("pause") or DesktopExit(active=1, paused=1)
    service.stay_open = lambda: order.append("stay")
    answers = iter(["-1", "2", "0"])
    asked, release = Event(), Event()
    questions = []

    def page(owner, attempt, *, stay=False):
        assert owner is window
        order.append((attempt, stay))
        if not stay:
            return SimpleNamespace(Wait=lambda _ms: True, Result=next(answers))

    def confirm(title, question):
        assert title == "NamiSync Test"
        questions.append(question)
        asked.set()
        assert release.wait(3)
        return len(questions) == 2

    monkeypatch.setattr(host, "_exit_page", page)
    monkeypatch.setattr(host, "_confirm_recovery_discard", confirm)
    controller = window.controller = host._DesktopCloseController(
        window, service, _close_hooks(order), window_title="NamiSync Test",
        accept_close=lambda: order.append("accept"), render_status=lambda *_: None,
    )
    assert controller._mark_loaded()
    assert controller._on_closing() is False
    assert asked.wait(3)
    assert controller._mark_loaded(), "a replaced document still gets reopen guidance during review"
    assert controller._on_closing() is False
    assert order == [(1, False), "pause", (1, False)]
    assert "Unsubmitted pairs that will be lost: 2" in questions[0]
    assert "Saved for Resume: 1" in questions[0]
    release.set()
    assert controller._attempt_done.wait(3) and controller._is_open()
    assert order[3:] == ["stay", (1, True)]
    assert controller._on_closing() is False
    assert window.destroyed.wait(3)
    assert "Unsubmitted" not in questions[1]
    assert order[5:] == [(2, False), "pause", "accept", "reject", "wake", "wait", "service.close", "destroy"]


def test_predecision_worker_failure_preserves_review_and_renderer_loss_still_warns(monkeypatch):
    order = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=False), _shutdown_view(complete=True)])
    service.prepare_desktop_exit = lambda: order.append("pause") or DesktopExit(active=1, stopping=1)
    service.desktop_stopping_count = lambda: 1
    prompts = []
    controller = window.controller = host._DesktopCloseController(
        window, service, _close_hooks(order), window_title="NamiSync Test",
        accept_close=lambda: order.append("accept"), render_status=lambda *_: None,
    )
    assert controller._mark_loaded()

    def unavailable(**kwargs):
        raise RuntimeError("worker unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(host, "Thread", unavailable)
        assert controller._on_closing() is False
        assert controller._is_open() and not order
    monkeypatch.setattr(host, "_exit_page", lambda *_: SimpleNamespace(Wait=lambda _ms: False))
    monkeypatch.setattr(host, "_confirm_recovery_discard", lambda title, question: prompts.append(question) or True)
    assert controller._on_closing() is False
    assert window.destroyed.wait(3)
    assert len(prompts) == 1 and "Could not confirm the pair list" in prompts[0]
    assert order == ["pause", "accept", "reject", "wake", "wait", "service.close", "service.close", "destroy"]


def test_idle_exit_asks_only_for_work_at_risk():
    saved = DesktopExit(paused=3, held=1)
    assert host._exit_question(saved, 0) is None
    assert "Unsubmitted pairs that will be lost: 4" in host._exit_question(saved, 4)
    assert "only if you stay open" in host._exit_question(DesktopExit(unsaved=2), 0)
    assert "Unconfirmed saves: 1" in host._exit_question(DesktopExit(uncertain=1), 0)


def test_session_end_publishes_cutoff_before_waiting_for_window_close(monkeypatch):
    deadlines = []
    controller = host._DesktopCloseController(
        None, SimpleNamespace(limit_exit_audit=deadlines.append), _close_hooks([]),
        window_title="NamiSync Test", accept_close=lambda: None,
    )
    monkeypatch.setattr(host, "_SESSION_END_GRACE", 0.05)
    with controller._preparing:
        before = monotonic()
        controller._end_session()
        controller._prepared.set()
        assert before + 1 <= deadlines[0] <= monotonic() + 1


def test_session_end_does_not_wait_for_a_dialog_renderer_or_blocked_save(monkeypatch):
    entered, release = Event(), Event()
    calls = []

    def pause():
        calls.append("pause")
        entered.set()
        assert release.wait(3)

    monkeypatch.setattr(host, "_SESSION_END_GRACE", 0.05)
    deadlines = []
    controller = host._DesktopCloseController(
        None, SimpleNamespace(prepare_desktop_exit=pause, limit_exit_audit=deadlines.append),
        _close_hooks(calls),
        window_title="NamiSync Test", accept_close=lambda: calls.append("ordinary"),
    )
    assert controller._mark_loaded()
    before = monotonic()
    try:
        controller._end_session()
        assert before + 1 <= deadlines[0] <= monotonic() + 1
        assert monotonic() - before < 1.5
        assert entered.wait(1) and not controller._prepared.is_set()
        assert controller._on_closing() is False
    finally:
        release.set()
    assert controller._prepared.wait(1)
    assert calls == ["pause"]


def test_closing_status_counts_remaining_work_and_gives_priority_to_maintenance():
    closing = host._ClosePhase.CLOSING
    assert host._close_status_message(closing, stopping=3) == "Closing: waiting for 3 tasks to stop"
    assert host._close_status_message(closing, stopping=1) == "Closing: waiting for 1 task to stop"
    assert host._close_status_message(closing, "restore", 2) == "NamiSync closes when the restore finishes."


def test_close_callback_is_nonblocking_and_quiesces_in_exact_order() -> None:
    order: list[str] = []
    entered = Event()
    release = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(
        order,
        [_shutdown_view(complete=True)],
        entered=entered,
        release=release,
    )
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        close_appearance=lambda: order.append("appearance.close"),
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: pytest.fail("healthy close prompted for retry"),
    )
    window.controller = controller
    assert controller._mark_loaded() is True

    started = monotonic()
    assert controller._on_closing() is False
    elapsed = monotonic() - started

    assert elapsed < 0.1
    assert entered.wait(1.0)
    assert controller._on_closing() is False
    assert service.close_count == 1
    release.set()
    assert window.destroyed.wait(1.0)
    assert order == [
        "reject",
        "wake",
        "wait",
        "service.close",
        "appearance.close",
        "destroy",
    ]
    assert service.close_threads[0] is not current_thread()
    assert window.destroy_count == 1
    assert window.recursive_close_results == [None]
    assert controller.service_shutdown_complete


def test_incomplete_close_requires_explicit_retry_and_second_x_does_not_retry() -> None:
    order: list[str] = []
    prompts: list[int] = []
    prompt_lock = Lock()
    window = _ControllerWindow(order)
    service = _ControllerService(
        order,
        [_shutdown_view(complete=False), _shutdown_view(complete=True)],
    )

    def retry_prompt() -> bool:
        with prompt_lock:
            prompts.append(len(prompts) + 1)
            return len(prompts) == 2

    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        close_appearance=lambda: order.append("appearance.close"),
        render_status=lambda _window, phase: order.append(
            f"status.{phase.value}"
        ),
        retry_prompt=retry_prompt,
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    _wait_until(
        lambda: service.close_count == 1
        and prompts == [1]
        and not controller._prompt_active
    )
    assert window.destroy_count == 0
    assert not controller.service_shutdown_complete

    assert controller._on_closing() is False
    assert window.destroyed.wait(1.0)

    assert prompts == [1, 2]
    assert service.close_count == 2
    assert window.destroy_count == 1
    assert order.count("service.close") == 2
    first_close = order.index("service.close")
    second_close = order.index("service.close", first_close + 1)
    assert first_close < order.index("status.retryable") < second_close
    assert order.count("appearance.close") == 1
    assert second_close < order.index("appearance.close") < order.index("destroy")


def test_close_exception_uses_the_same_retry_path_without_force_destroy() -> None:
    order: list[str] = []
    prompted = Event()
    allow_retry = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(
        order,
        [RuntimeError("synthetic close failure"), _shutdown_view(complete=True)],
    )

    def retry_prompt() -> bool:
        prompted.set()
        return allow_retry.wait(1.0)

    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        close_appearance=lambda: order.append("appearance.close"),
        render_status=lambda _window, _phase: None,
        retry_prompt=retry_prompt,
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    assert prompted.wait(1.0)
    assert window.destroy_count == 0
    assert controller._on_closing() is False
    assert service.close_count == 1

    allow_retry.set()
    assert window.destroyed.wait(1.0)
    assert service.close_count == 2
    assert window.destroy_count == 1
    assert order.count("appearance.close") == 1
    assert order.index("appearance.close") < order.index("destroy")


def test_handler_wait_timeout_keeps_service_open_until_explicit_retry() -> None:
    order: list[str] = []
    prompts: list[int] = []
    waits = 0
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])

    def wait_for_handlers() -> None:
        nonlocal waits
        waits += 1
        order.append(f"wait.{waits}")
        if waits == 1:
            raise TimeoutError("synthetic admitted handler timeout")

    def retry_prompt() -> bool:
        prompts.append(len(prompts) + 1)
        return len(prompts) == 2

    controller = host._DesktopCloseController(
        window,
        service,
        host._DesktopCloseHooks(
            reject_dispatch=lambda: order.append("reject"),
            wake_waiters=lambda: order.append("wake"),
            finish_maintenance=lambda _waiting: None,
            wait_for_handlers=wait_for_handlers,
        ),
        window_title="NamiSync Test Close",
        close_appearance=lambda: order.append("appearance.close"),
        render_status=lambda _window, _phase: None,
        retry_prompt=retry_prompt,
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    _wait_until(lambda: prompts == [1] and not controller._prompt_active)
    assert service.close_count == 0
    assert window.destroy_count == 0

    assert controller._on_closing() is False
    assert window.destroyed.wait(1.0)
    assert prompts == [1, 2]
    assert service.close_count == 1
    assert order == [
        "reject",
        "wake",
        "wait.1",
        "reject",
        "wake",
        "wait.2",
        "service.close",
        "appearance.close",
        "destroy",
    ]


def test_bridge_rejection_precedes_a_blocked_close_status_render() -> None:
    order: list[str] = []
    rejected = Event()
    render_entered = Event()
    release_render = Event()
    release_service = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(
        order,
        [_shutdown_view(complete=True)],
        release=release_service,
    )
    hooks = host._DesktopCloseHooks(
        reject_dispatch=lambda: (order.append("reject"), rejected.set()),
        wake_waiters=lambda: order.append("wake"),
        finish_maintenance=lambda _waiting: None,
        wait_for_handlers=lambda: order.append("wait"),
    )

    def blocked_render(_window: object, _phase: host._ClosePhase) -> None:
        render_entered.set()
        assert release_render.wait(1.0)

    controller = host._DesktopCloseController(
        window,
        service,
        hooks,
        window_title="NamiSync Test Close",
        render_status=blocked_render,
        retry_prompt=lambda: False,
    )
    window.controller = controller
    controller._mark_loaded()

    started = monotonic()
    assert controller._on_closing() is False

    assert monotonic() - started < 0.1
    assert rejected.wait(0.2)
    assert render_entered.wait(0.2)
    _wait_until(lambda: service.close_count == 1)
    assert order[:4] == ["reject", "wake", "wait", "service.close"]
    release_service.set()
    assert window.destroyed.wait(1.0)
    release_render.set()


def test_closing_status_can_render_while_an_admitted_handler_is_still_waiting() -> None:
    order: list[str] = []
    waiting = Event()
    release_wait = Event()
    status_visible = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    hooks = host._DesktopCloseHooks(
        reject_dispatch=lambda: order.append("reject"),
        wake_waiters=lambda: order.append("wake"),
        finish_maintenance=lambda _waiting: None,
        wait_for_handlers=lambda: (
            waiting.set(),
            release_wait.wait(1.0),
            order.append("wait"),
        ),
    )
    controller = host._DesktopCloseController(
        window,
        service,
        hooks,
        window_title="NamiSync Test Close",
        render_status=lambda _window, phase: (
            order.append(f"status.{phase.value}"),
            status_visible.set(),
        ),
        retry_prompt=lambda: False,
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    assert waiting.wait(1.0)
    assert status_visible.wait(0.2)

    assert service.close_count == 0
    assert order[:2] == ["reject", "wake"]
    release_wait.set()
    assert window.destroyed.wait(1.0)


def test_retry_claim_registers_the_next_attempt_before_releasing_state() -> None:
    order: list[str] = []
    retry_entered = Event()
    release_retry = Event()
    service = _ControllerService(
        order,
        [_shutdown_view(complete=False), _shutdown_view(complete=True)],
    )
    window = _ControllerWindow(order)

    def retry_prompt() -> bool:
        retry_entered.set()
        assert release_retry.wait(1.0)
        return True

    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=retry_prompt,
    )
    window.controller = controller
    controller._mark_loaded()
    original_start = controller._start_attempt
    claim_observed = Event()
    release_start = Event()

    def paused_start() -> None:
        claim_observed.set()
        assert release_start.wait(1.0)
        original_start()

    controller._start_attempt = paused_start

    # Start the first attempt without pausing its worker creation.
    controller._start_attempt = original_start
    assert controller._on_closing() is False
    assert retry_entered.wait(1.0)
    controller._start_attempt = paused_start
    release_retry.set()
    assert claim_observed.wait(1.0)

    assert not controller._attempt_done.is_set()
    waiter_done = Event()
    waiter = host.Thread(
        target=lambda: (controller._wait_for_attempt(), waiter_done.set()),
        daemon=True,
    )
    waiter.start()
    assert not waiter_done.wait(0.05)

    release_start.set()
    assert waiter_done.wait(1.0)
    assert service.close_count == 2
    assert window.destroy_count == 1


def test_worker_start_failure_cannot_block_the_closing_callback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_thread = host.Thread
    attempts = 0

    class FailedThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            raise RuntimeError("synthetic thread-start failure")

    def first_start_fails(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return FailedThread()
        return real_thread(*args, **kwargs)

    order: list[str] = []
    prompt_visible = Event()
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    monkeypatch.setattr(host, "Thread", first_start_fails)
    monkeypatch.setattr(host, "_log_cleanup_failure", lambda *_args: None)
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, phase: order.append(
            f"status.{phase.value}"
        ),
        retry_prompt=lambda: prompt_visible.set() or False,
    )
    window.controller = controller
    controller._mark_loaded()

    started = monotonic()
    assert controller._on_closing() is False

    assert monotonic() - started < 0.1
    assert service.close_count == 0
    assert prompt_visible.wait(1.0)
    assert "status.retryable" in order


def test_user_close_during_startup_waits_for_loaded_guard_success() -> None:
    order: list[str] = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: False,
    )
    window.controller = controller

    assert controller._on_closing() is False
    assert service.close_count == 0
    assert window.destroy_count == 0

    assert controller._mark_loaded() is False
    assert window.destroyed.wait(1.0)
    assert service.close_count == 1


def test_user_close_during_startup_refusal_uses_the_startup_finalizer() -> None:
    order: list[str] = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: False,
    )
    window.controller = controller

    assert controller._on_closing() is False
    assert controller._mark_startup_refused()
    window.destroy()

    assert window.destroy_count == 1
    assert service.close_count == 0
    assert controller._on_closing() is None


def test_destroy_exception_after_complete_shutdown_never_retries_service() -> None:
    order: list[str] = []

    class FailedDestroyWindow(_ControllerWindow):
        def destroy(self) -> None:
            self.order.append("destroy")
            self.destroy_count += 1
            raise RuntimeError("synthetic destroy failure")

    window = FailedDestroyWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: pytest.fail("complete shutdown requested a retry"),
    )
    window.controller = controller
    controller._mark_loaded()

    assert controller._on_closing() is False
    controller._wait_for_attempt()

    assert controller.service_shutdown_complete
    assert controller._on_closing() is None
    assert service.close_count == 1
    assert window.destroy_count == 1


def test_startup_refused_close_bypasses_the_user_close_worker() -> None:
    order: list[str] = []
    window = _ControllerWindow(order)
    service = _ControllerService(order, [_shutdown_view(complete=True)])
    controller = host._DesktopCloseController(
        window,
        service,
        _close_hooks(order),
        window_title="NamiSync Test Close",
        render_status=lambda _window, _phase: None,
        retry_prompt=lambda: False,
    )
    window.controller = controller

    controller._mark_startup_refused()

    assert controller._on_closing() is None
    assert service.close_count == 0
    assert order == []


def test_normal_user_close_does_not_close_the_service_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def close_during_loop(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        drive_startup_handshake(webview.window)
        assert webview.window.events.closing.emit() == [False]
        assert webview.window.destroyed.wait(1.0)

    paths, order, _webview, _document, reports = _patch_primary(
        monkeypatch,
        tmp_path,
        start=close_during_loop,
    )

    result = run_desktop(paths, _identity(), startup_error=reports.append)

    assert result == 0
    assert reports == []
    assert order.count("service.close") == 1
    assert order.index("service.close") < order.index("shutdown_logging")


def test_close_status_uses_only_fixed_page_text() -> None:
    element = SimpleNamespace(text="Ready", attributes={"hidden": ""})
    selectors: list[str] = []
    window = SimpleNamespace(
        dom=SimpleNamespace(
            get_element=lambda selector: selectors.append(selector) or element
        )
    )

    host._render_close_status(window, host._ClosePhase.CLOSING)
    assert element.text == "Closing safely…"
    assert element.attributes["hidden"] is None
    element.attributes["hidden"] = ""
    host._render_close_status(window, host._ClosePhase.RETRYABLE)

    assert selectors == ["#host-status", "#host-status"]
    assert element.text == (
        "Close did not finish. Choose Retry in the close dialog to try again."
    )
    assert element.attributes["hidden"] is None


def test_host_status_writers_end_the_page_starting_marker_before_text() -> None:
    # The page shows its idle status at startup only while index.html's
    # starting marker remains; a host write ends it first, so the page
    # cannot replace the host's text. A close write marks the line closing,
    # which stops every later page write too, until the window is kept.
    events: list[str] = []

    class Attributes(dict):
        def __setitem__(self, key: str, value: object) -> None:
            events.append(f"{key}={value}")
            super().__setitem__(key, value)

    class Status:
        def __init__(self) -> None:
            self.attributes = Attributes({"data-state": "starting", "hidden": ""})

        @property
        def text(self) -> str:
            raise AssertionError("host writers do not read the status text")

        @text.setter
        def text(self, value: str) -> None:
            events.append("text")

    host._render_close_status_target(Status(), host._ClosePhase.CLOSING)
    assert events == ["data-state=closing", "text", "hidden=None"]
    events.clear()
    host._render_close_status_target(Status(), host._ClosePhase.RETRYABLE, held=False)
    assert events == ["data-state=None", "text", "hidden=None"]
    events.clear()
    status = Status()
    host._render_reloaded_window_status(
        SimpleNamespace(dom=SimpleNamespace(get_element=lambda _selector: status))
    )
    assert events == ["data-state=None", "text", "hidden=None"]


def _marking_window(
    root: object | None,
    selectors: list[str] | None = None,
) -> SimpleNamespace:
    seen = [] if selectors is None else selectors
    return SimpleNamespace(
        dom=SimpleNamespace(get_element=lambda selector: seen.append(selector) or root)
    )


def test_development_instance_marks_the_document_root_and_production_writes_nothing() -> None:
    root = SimpleNamespace(attributes={})
    selectors: list[str] = []

    host._publish_instance_kind(
        _marking_window(root, selectors), host.development_instance_identity(),
    )
    assert selectors == ["html"]
    assert root.attributes == {"data-instance": "development"}

    other = SimpleNamespace(attributes={})
    selectors.clear()
    host._publish_instance_kind(
        _marking_window(other, selectors), host.production_instance_identity(),
    )
    host._publish_instance_kind(_marking_window(other, selectors), _identity())
    assert selectors == [] and other.attributes == {}


def test_instance_kind_comes_from_the_identity_alone() -> None:
    assert host.development_instance_identity().development is True
    assert host.production_instance_identity().development is False
    assert _identity().development is False


@pytest.mark.parametrize("root", [None, "failing"])
def test_failed_instance_kind_write_is_logged_without_detail_and_raises_nothing(
    root: str | None,
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Failing:
        @property
        def attributes(self) -> object:
            raise RuntimeError(r"C:\private\marker-sentinel")

    caplog.set_level("ERROR", logger="namisync")

    host._publish_instance_kind(
        _marking_window(None if root is None else Failing()),
        host.development_instance_identity(),
    )

    assert "instance.kind_publish_failed exception_type=RuntimeError" in caplog.text
    assert "marker-sentinel" not in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


@pytest.mark.parametrize("development", [True, False])
def test_every_loaded_document_is_marked_only_for_a_development_instance(
    development: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marks: list[tuple[str, object]] = []

    class Attributes(dict):
        def __init__(self, selector: str) -> None:
            super().__init__()
            self.selector = selector

        def __setitem__(self, key: str, value: object) -> None:
            if key.startswith("data-instance"):
                marks.append((self.selector, value))
            super().__setitem__(key, value)

    elements = {
        selector: SimpleNamespace(text="Starting...", attributes=Attributes(selector))
        for selector in ("html", "#host-status")
    }

    def start(webview, *, on_initialized, storage_path) -> None:
        del storage_path
        on_initialized()
        window = webview.window
        window.events.before_load.emit()
        window.events.loaded.emit()
        first = list(marks)
        document.emit_replacement()
        window.events.before_load.emit()
        window.events.loaded.emit()
        assert first == ([("html", "development")] if development else [])
        assert marks == first * 2
        assert window.events.closing.emit() == [False]
        assert window.destroyed.wait(1.0)

    paths, order, webview, document, reports = _patch_primary(
        monkeypatch, tmp_path, start=start,
    )
    webview.window.dom = SimpleNamespace(get_element=elements.__getitem__)
    identity = DesktopInstanceIdentity(
        r"Local\NamiSync.Test.Host", "NamiSync Test Host", development=development,
    )

    assert run_desktop(paths, identity, startup_error=reports.append) == 0
    assert reports == []
    assert order.count("service.close") == 1


def test_close_status_binds_each_loaded_document_before_async_render() -> None:
    first = SimpleNamespace(text="first", attributes={"hidden": ""})
    second = SimpleNamespace(text="second", attributes={"hidden": ""})
    elements = iter((first, second))
    selectors: list[str] = []
    window = SimpleNamespace(
        dom=SimpleNamespace(
            get_element=lambda selector: selectors.append(selector)
            or next(elements)
        )
    )
    controller = host._DesktopCloseController(
        window,
        SimpleNamespace(),
        host._DesktopCloseHooks(
            reject_dispatch=lambda: None,
            wake_waiters=lambda: None,
            finish_maintenance=lambda _waiting: None,
            wait_for_handlers=lambda: None,
        ),
        window_title="NamiSync Test",
    )

    controller._bind_status_target()
    controller._mark_loaded()
    controller._bind_status_target()
    controller._mark_loaded()
    window.dom.get_element = lambda _selector: pytest.fail(
        "the close worker must not query a destroyed document"
    )
    with controller._lock:
        controller._phase = host._ClosePhase.CLOSING
    controller._show_status(host._ClosePhase.CLOSING)

    assert selectors == ["#host-status", "#host-status"]
    assert first.text == "first"
    assert first.attributes["hidden"] == ""
    assert second.text == "Closing safely\u2026"
    assert second.attributes["hidden"] is None


def test_close_status_write_failure_is_sanitized_and_does_not_change_truth(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class Attributes(dict):
        # Clearing the page's starting marker precedes the text write; only
        # visibility must stay untouched when that write fails.
        def __setitem__(self, key: str, value: object) -> None:
            if key != "data-state":
                pytest.fail("a failed text write must not change visibility")
            super().__setitem__(key, value)

    class FailedStatus:
        attributes = Attributes()

        @property
        def text(self) -> str:
            return "Ready"

        @text.setter
        def text(self, _value: str) -> None:
            raise RuntimeError(r"C:\private\status-sentinel")

    window = SimpleNamespace(
        dom=SimpleNamespace(get_element=lambda _selector: FailedStatus())
    )
    controller = host._DesktopCloseController(
        window,
        SimpleNamespace(),
        host._DesktopCloseHooks(
            reject_dispatch=lambda: None,
            wake_waiters=lambda: None,
            finish_maintenance=lambda _waiting: None,
            wait_for_handlers=lambda: None,
        ),
        window_title="NamiSync Test",
    )
    controller._bind_status_target()
    controller._mark_loaded()
    with controller._lock:
        controller._phase = host._ClosePhase.CLOSING
    caplog.set_level("ERROR", logger="namisync")

    controller._show_status(host._ClosePhase.CLOSING)

    record = next(
        item
        for item in caplog.records
        if item.getMessage().startswith("shutdown.status_render_failed")
    )
    assert record.exc_info is None
    assert "RuntimeError" in record.getMessage()
    assert "status-sentinel" not in caplog.text
    assert "Traceback" not in caplog.text
    with controller._lock:
        assert controller._phase is host._ClosePhase.CLOSING


def test_missing_bound_close_status_does_not_block_loaded_state(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level("ERROR", logger="namisync")
    controller = host._DesktopCloseController(
        SimpleNamespace(
            dom=SimpleNamespace(get_element=lambda _selector: None)
        ),
        SimpleNamespace(),
        host._DesktopCloseHooks(
            reject_dispatch=lambda: None,
            wake_waiters=lambda: None,
            finish_maintenance=lambda _waiting: None,
            wait_for_handlers=lambda: None,
        ),
        window_title="NamiSync Test",
    )

    controller._bind_status_target()
    controller._mark_loaded()

    with controller._lock:
        assert controller._phase is host._ClosePhase.OPEN
    assert "shutdown.status_target_unavailable" in caplog.text
    assert all(record.exc_info is None for record in caplog.records)


def test_native_retry_prompt_is_owned_and_has_no_force_close_choice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, ...]] = []
    user32 = SimpleNamespace(
        FindWindowW=lambda class_name, title: calls.append(
            ("find", class_name, title)
        )
        or 714,
        MessageBoxW=lambda *arguments: calls.append(("message", *arguments))
        or host._ID_RETRY,
    )
    monkeypatch.setattr(host.ctypes, "windll", SimpleNamespace(user32=user32))

    assert host._show_retry_close_prompt("NamiSync Fixed Title")
    assert calls[0] == ("find", None, "NamiSync Fixed Title")
    assert calls[1][1:4] == (
        714,
        host._CLOSE_INCOMPLETE_MESSAGE,
        host._CLOSE_INCOMPLETE_CAPTION,
    )
    assert calls[1][4] & host._MB_RETRYCANCEL
