"""The registration belongs to the desktop, the choices to a local root."""

from contextlib import nullcontext
from pathlib import Path
import winreg

import pytest

from namisync.interfaces.web import notification_preferences as preferences


_ID = "NamiSync.Test.Notifications"
_KEY = rf"Software\Classes\AppUserModelId\{_ID}"
_DEFAULTS = ["sync-execution", "baseline", "verify", "rebaseline"]


class _Registry:
    HKEY_CURRENT_USER = winreg.HKEY_CURRENT_USER
    KEY_QUERY_VALUE = winreg.KEY_QUERY_VALUE
    KEY_SET_VALUE = winreg.KEY_SET_VALUE
    REG_SZ = winreg.REG_SZ

    def __init__(self):
        self.values = None
        self.children = 0
        self.writes = []

    def OpenKey(self, hive, name):
        assert (hive, name) == (self.HKEY_CURRENT_USER, _KEY)
        if self.values is None:
            raise FileNotFoundError
        return nullcontext(self.values)

    def QueryInfoKey(self, key):
        return self.children, len(key), 0

    def QueryValueEx(self, key, name):
        if name not in key:
            raise FileNotFoundError
        return key[name]

    def CreateKeyEx(self, hive, name, reserved, access):
        assert reserved == 0 and access == self.KEY_QUERY_VALUE | self.KEY_SET_VALUE
        self.writes.append("create")
        if self.values is None:
            self.values = {}
        return self.OpenKey(hive, name)

    def SetValueEx(self, key, name, reserved, kind, value):
        self.writes.append("set")
        key[name] = value, kind

    def DeleteKey(self, hive, name):
        assert (hive, name) == (self.HKEY_CURRENT_USER, _KEY)
        self.writes.append("delete")
        self.values = None


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    registry = _Registry()
    monkeypatch.setattr(preferences, "winreg", registry)
    return registry


def test_registration_is_opt_in_and_the_selection_survives_opt_out(tmp_path, registry):
    path = tmp_path / "notifications.json"
    changes = []
    owner = preferences.NotificationPreferences(_ID, path, changes.append)
    off = {"enabled": False, "kinds": _DEFAULTS, "issue": None}
    assert owner.read() == owner.save({"enabled": False}) == off
    assert not path.exists() and registry.writes == []
    assert owner.save({"enabled": True}) == {**off, "enabled": True}
    assert registry.values == {"DisplayName": ("NamiSync", winreg.REG_SZ)}
    assert changes[-1] == frozenset(_DEFAULTS)
    selected = {"enabled": True, "kinds": ["verify", "storage", "sync-verify-started"], "issue": None}
    assert owner.save({"kinds": ["storage", "sync-verify-started", "verify"]}) == selected
    reopened = preferences.NotificationPreferences(_ID, path, changes.append)
    assert reopened.read() == selected
    assert changes[-1] == {"verify", "storage", "sync-verify-started"}
    assert reopened.save({"enabled": False}) == {**selected, "enabled": False}
    assert changes[-1] == frozenset()
    assert registry.values is None
    assert owner.read() == {**selected, "enabled": False}
    assert owner.save({"kinds": []}) == {**off, "kinds": []}
    assert registry.writes == ["create", "set", "delete"]
    assert reopened.save({"enabled": True}) == {**selected, "kinds": []}
    assert changes[-1] == frozenset()


@pytest.mark.parametrize(("values", "children"), [
    ({}, 0),
    ({"other": ("NamiSync", winreg.REG_SZ)}, 0),
    ({"DisplayName": ("foreign", winreg.REG_SZ)}, 0),
    ({"DisplayName": ("NamiSync", winreg.REG_EXPAND_SZ)}, 0),
    ({"DisplayName": ("NamiSync", winreg.REG_SZ), "other": ("", winreg.REG_SZ)}, 0),
    ({"DisplayName": ("NamiSync", winreg.REG_SZ)}, 1),
])
def test_conflicting_registration_is_never_adopted_or_removed(
    tmp_path, registry, values, children,
):
    registry.values = values
    registry.children = children
    changes = []
    owner = preferences.NotificationPreferences(_ID, tmp_path / "choices", changes.append)
    assert owner.read()["issue"] == "registration"
    for patch in ({"enabled": True}, {"enabled": False}, {"kinds": []}):
        assert owner.save(patch)["issue"] == "registration"
    assert not any(changes)
    assert registry.writes == [] and not list(tmp_path.iterdir())


def test_missing_identity_does_not_touch_even_the_test_registration(tmp_path, registry):
    registry.values = {"DisplayName": ("NamiSync", winreg.REG_SZ)}
    changes = []
    owner = preferences.NotificationPreferences(None, tmp_path / "choices", changes.append)
    assert owner.read()["issue"] == "registration"
    assert owner.save({"enabled": False})["issue"] == "registration"
    assert not any(changes) and registry.writes == []


@pytest.mark.parametrize("data", [
    b"\xff", b"{", b'["unknown"]', b'["verify","verify"]', b"[[]]", b"[]" + b" " * 1024,
])
def test_bad_choices_allow_opt_out_and_require_explicit_repair(tmp_path, registry, data):
    path = tmp_path / "choices"
    path.write_bytes(data)
    registry.values = {"DisplayName": ("NamiSync", winreg.REG_SZ)}
    changes = []
    owner = preferences.NotificationPreferences(_ID, path, changes.append)
    bad = {"enabled": True, "kinds": _DEFAULTS, "issue": "selection"}
    assert owner.read() == bad
    assert owner.save({"enabled": False}) == {**bad, "enabled": False}
    assert owner.save({"enabled": True}) == {**bad, "enabled": False}
    assert registry.writes == ["delete"] and not any(changes)
    assert path.read_bytes() == data
    assert owner.save({"kinds": _DEFAULTS}) == {**bad, "enabled": False, "issue": None}
    assert owner.save({"enabled": True}) == {**bad, "issue": None}
    assert changes[-1] == frozenset(_DEFAULTS)


def test_failed_replace_preserves_saved_choices_and_cleans_up(tmp_path, registry, monkeypatch):
    path = tmp_path / "choices"
    registry.values = {"DisplayName": ("NamiSync", winreg.REG_SZ)}
    changes = []
    owner = preferences.NotificationPreferences(_ID, path, changes.append)
    saved = owner.save({"kinds": ["inventory"]})

    def refuse_replace(source, target):
        assert Path(source).parent == tmp_path and target == path
        raise PermissionError

    monkeypatch.setattr(preferences.os, "replace", refuse_replace)
    assert owner.save({"kinds": []}) == {**saved, "issue": "save"}
    assert changes[-1] == {"inventory"}
    assert list(tmp_path.iterdir()) == [path]
    assert owner.read() == saved


def test_failed_enable_rolls_back_empty_key_and_failed_disable_is_retryable(
    tmp_path, registry, monkeypatch,
):
    changes = []
    owner = preferences.NotificationPreferences(_ID, tmp_path / "choices", changes.append)

    def denied(*args):
        raise PermissionError

    with monkeypatch.context() as patch:
        patch.setattr(registry, "SetValueEx", denied)
        assert owner.save({"enabled": True}) == {
            "enabled": False, "kinds": _DEFAULTS, "issue": "save",
        }
        assert registry.values is None
    assert owner.save({"enabled": True})["enabled"]
    with monkeypatch.context() as patch:
        patch.setattr(registry, "DeleteKey", denied)
        assert owner.save({"enabled": False}) == {
            "enabled": True, "kinds": _DEFAULTS, "issue": "save",
        }
        assert changes[-2:] == [frozenset(), frozenset(_DEFAULTS)]
    assert owner.save({"enabled": False})["issue"] is None
    assert registry.values is None and not changes[-1]
    monkeypatch.setattr(registry, "OpenKey", denied)
    assert owner.save({"enabled": True})["issue"] == "registration"
    assert registry.writes == ["create", "delete", "create", "set", "delete"]
