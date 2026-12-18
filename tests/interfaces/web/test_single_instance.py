"""Per-logon desktop single-instance identity tests."""

from __future__ import annotations

import ast
from pathlib import Path
from time import monotonic
from uuid import uuid4

import pytest

from namisync.interfaces import launcher
import namisync.interfaces.web.host as host_module
from namisync.interfaces.web.host import (
    DesktopInstanceIdentity,
    WindowsInstanceNative,
    acquire_desktop_instance,
    development_instance_identity,
    production_instance_identity,
)


class FakeNative:
    def __init__(
        self,
        *,
        already_exists: bool,
        window: object | None = object(),
        foregrounded: bool = True,
        authentic_window: bool = True,
    ) -> None:
        self.already_exists = already_exists
        self.window = window
        self.foregrounded = foregrounded
        self.authentic_window = authentic_window
        self.created: list[str] = []
        self.closed: list[object] = []
        self.found: list[str] = []
        self.restored: list[object] = []
        self.authenticated: list[object] = []

    def create_mutex(self, name: str) -> tuple[object, bool]:
        self.created.append(name)
        return "mutex-handle", self.already_exists

    def close_handle(self, handle: object) -> None:
        self.closed.append(handle)

    def find_window(self, title: str) -> object | None:
        self.found.append(title)
        return self.window

    def window_belongs_to_current_executable(self, window: object) -> bool:
        self.authenticated.append(window)
        return self.authentic_window

    def restore_window(self, window: object) -> None:
        self.restored.append(window)

    def foreground_window(self, window: object) -> bool:
        assert window is self.window
        return self.foregrounded


def _test_identity() -> DesktopInstanceIdentity:
    token = uuid4().hex
    return DesktopInstanceIdentity(
        mutex_name=rf"Local\NamiSync.Test.{token}",
        window_title=f"NamiSync Test {token}",
    )


def test_production_identity_is_fixed_and_version_independent() -> None:
    first = production_instance_identity()
    second = production_instance_identity()

    assert first == second == DesktopInstanceIdentity(
        mutex_name=r"Local\NamiSync.Desktop",
        window_title="NamiSync",
    )
    assert "0.1.0" not in first.mutex_name


def test_development_identity_is_fixed_and_distinct_from_production() -> None:
    development = development_instance_identity()

    assert development == DesktopInstanceIdentity(
        mutex_name=r"Local\NamiSync.Development.Desktop",
        window_title="NamiSync [Development]",
        development=True,
    )
    assert development != production_instance_identity()
    assert production_instance_identity().development is False


def test_sh_g_10_production_namespace_has_no_external_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for arguments in (
        ["--mutex", r"Local\NamiSync.Test.Override"],
        ["--window-title", "NamiSync Test Override"],
        ["--instance-identity", "override"],
        ["--data-dir", r"C:\isolated", "--mutex=override"],
    ):
        with pytest.raises(launcher.GuiArgumentError):
            launcher._parse_gui_arguments(arguments)

    for name in (
        "NAMISYNC_MUTEX",
        "NAMISYNC_WINDOW_TITLE",
        "NAMISYNC_INSTANCE_IDENTITY",
    ):
        monkeypatch.setenv(name, "override")
    assert production_instance_identity() == DesktopInstanceIdentity(
        mutex_name=r"Local\NamiSync.Desktop",
        window_title="NamiSync",
    )

    project_root = Path(__file__).parents[3]
    launcher_source = Path(launcher.__file__).read_text(encoding="utf-8")
    host_source = (project_root / "namisync/interfaces/web/host.py").read_text(
        encoding="utf-8"
    )
    assert "os.environ" not in launcher_source + host_source
    assert "os.getenv" not in launcher_source + host_source

    launcher_tree = ast.parse(launcher_source)
    host_calls = [
        node
        for node in ast.walk(launcher_tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "run_desktop"
    ]
    assert len(host_calls) == 1
    identity_argument = host_calls[0].args[1]
    assert isinstance(identity_argument, ast.Name)
    # Exactly one binding of that name, an if-expression choosing between the
    # zero-argument production and development constructors; the launcher never
    # builds an identity itself.
    bindings = [
        node
        for node in ast.walk(launcher_tree)
        if (
            isinstance(node, ast.Name)
            and node.id == identity_argument.id
            and isinstance(node.ctx, (ast.Store, ast.Del))
        )
    ]
    assert len(bindings) == 1
    assignments = [
        node
        for node in ast.walk(launcher_tree)
        if isinstance(node, ast.Assign)
        and [target.id for target in node.targets if isinstance(target, ast.Name)]
        == [identity_argument.id]
    ]
    assert len(assignments) == 1
    chosen = assignments[0].value
    assert isinstance(chosen, ast.IfExp)
    assert {
        branch.func.id
        for branch in (chosen.body, chosen.orelse)
        if isinstance(branch, ast.Call)
        and isinstance(branch.func, ast.Name)
        and not branch.args
        and not branch.keywords
    } == {"production_instance_identity", "development_instance_identity"}
    assert "DesktopInstanceIdentity" not in launcher_source

    browser_surface = (
        project_root / "namisync/interfaces/web/bridge.py"
    ).read_text(encoding="utf-8")
    assets = project_root / "namisync/interfaces/web/assets"
    browser_surface += "".join(
        path.read_text(encoding="utf-8")
        for path in sorted(assets.iterdir())
        if path.is_file()
    )
    for forbidden in (
        r"Local\NamiSync.Desktop",
        "DesktopInstanceIdentity",
        "instance_identity",
        "mutex_name",
        "window_title",
    ):
        assert forbidden not in browser_surface


def test_primary_holds_one_mutex_until_idempotent_release() -> None:
    native = FakeNative(already_exists=False)
    identity = _test_identity()

    admission = acquire_desktop_instance(identity, native=native)

    assert admission.is_primary
    assert native.created == [identity.mutex_name]
    assert native.closed == []
    assert admission.lease is not None
    admission.lease.close()
    admission.lease.close()
    assert native.closed == ["mutex-handle"]


def test_primary_retries_mutex_release_after_native_close_failure() -> None:
    class RetryNative(FakeNative):
        def __init__(self) -> None:
            super().__init__(already_exists=False)
            self.attempts = 0

        def close_handle(self, handle: object) -> None:
            self.attempts += 1
            if self.attempts == 1:
                raise OSError("injected close failure")
            super().close_handle(handle)

    native = RetryNative()
    admission = acquire_desktop_instance(_test_identity(), native=native)
    assert admission.lease is not None

    with pytest.raises(OSError, match="injected close failure"):
        admission.lease.close()
    admission.lease.close()

    assert native.attempts == 2
    assert native.closed == ["mutex-handle"]


def test_losing_instance_activates_using_the_same_injected_identity() -> None:
    native = FakeNative(already_exists=True)
    identity = _test_identity()

    admission = acquire_desktop_instance(identity, native=native)

    assert not admission.is_primary
    assert admission.activated
    assert admission.activation_error is None
    assert native.created == [identity.mutex_name]
    assert native.closed == ["mutex-handle"]
    assert native.found == [identity.window_title]
    assert native.restored == [native.window]


class _LateWindowNative(FakeNative):
    """The holder's window appears only after ``misses`` searches."""

    def __init__(self, misses: int | None) -> None:
        super().__init__(already_exists=True)
        self.misses = misses

    def find_window(self, title: str) -> object | None:
        super().find_window(title)
        if self.misses is None or len(self.found) <= self.misses:
            return None
        return self.window


def test_a_launch_while_the_holder_starts_foregrounds_its_window_once_it_appears(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # B21 O2b-3: the holder takes the mutex before it creates its window, so a
    # second launch in that gap waits for the window instead of giving up.
    monkeypatch.setattr(host_module, "_ACTIVATION_POLL_SECONDS", 0.01, raising=False)
    native = _LateWindowNative(misses=3)
    identity = _test_identity()

    admission = acquire_desktop_instance(identity, native=native)

    assert (admission.is_primary, admission.activated) == (False, True)
    assert admission.activation_error is None
    assert native.found == [identity.window_title] * 4
    assert native.restored == [native.window]


def test_activation_failure_is_typed_and_still_a_losing_admission(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(host_module, "_ACTIVATION_WAIT_SECONDS", 0.2, raising=False)
    monkeypatch.setattr(host_module, "_ACTIVATION_POLL_SECONDS", 0.01, raising=False)
    native = _LateWindowNative(misses=None)
    identity = _test_identity()

    started = monotonic()
    admission = acquire_desktop_instance(identity, native=native)

    assert monotonic() - started >= 0.2
    assert len(native.found) > 1
    assert not admission.is_primary
    assert not admission.activated
    assert admission.activation_error == (
        "Another NamiSync is starting or closing. Wait for it to finish, then try again."
    )
    assert native.restored == []
    # The mutex was asked for once more after the wait and released again.
    assert native.created == [identity.mutex_name] * 2
    assert native.closed == ["mutex-handle"] * 2


def test_a_launch_takes_the_mutex_when_the_holder_exits_during_the_wait(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # B21 O2b-3: a holder that was closing, or whose window went away, may
    # release the mutex while a second launch waits; that launch then starts.
    monkeypatch.setattr(host_module, "_ACTIVATION_WAIT_SECONDS", 0.05, raising=False)
    monkeypatch.setattr(host_module, "_ACTIVATION_POLL_SECONDS", 0.01, raising=False)

    class ReleasedNative(_LateWindowNative):
        def create_mutex(self, name: str) -> tuple[object, bool]:
            super().create_mutex(name)
            return "mutex-handle", len(self.created) == 1

    native = ReleasedNative(misses=None)
    identity = _test_identity()

    admission = acquire_desktop_instance(identity, native=native)

    assert admission.is_primary
    assert admission.activation_error is None
    assert native.created == [identity.mutex_name] * 2
    assert native.closed == ["mutex-handle"]
    assert native.restored == []
    assert admission.lease is not None
    admission.lease.close()
    assert native.closed == ["mutex-handle"] * 2


def test_the_activation_wait_is_about_two_seconds() -> None:
    assert host_module._ACTIVATION_WAIT_SECONDS == 2.0
    assert 0 < host_module._ACTIVATION_POLL_SECONDS <= 0.1


def test_losing_instance_refuses_a_title_only_spoof_window() -> None:
    native = FakeNative(already_exists=True, authentic_window=False)

    admission = acquire_desktop_instance(_test_identity(), native=native)

    assert not admission.is_primary
    assert not admission.activated
    assert admission.activation_error == (
        "The existing NamiSync window could not be authenticated."
    )
    assert native.authenticated == [native.window]
    assert native.restored == []


def test_distinct_injected_identities_hold_independent_real_mutexes() -> None:
    native = WindowsInstanceNative()
    first = acquire_desktop_instance(_test_identity(), native=native)
    second = acquire_desktop_instance(_test_identity(), native=native)
    try:
        assert first.is_primary
        assert second.is_primary
    finally:
        if first.lease is not None:
            first.lease.close()
        if second.lease is not None:
            second.lease.close()
