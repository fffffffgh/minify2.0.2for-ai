import json
import os

import pytest

from core import base, mods_shared, profiles
from ui.services.profile_service import ProfileService


@pytest.fixture
def cfg_dir(tmp_path, monkeypatch):
    cfg = tmp_path / "config"
    cfg.mkdir()
    monkeypatch.setattr(base, "config_dir", str(cfg))
    monkeypatch.setattr(base, "profiles_file_dir", str(cfg / "profiles.json"))
    monkeypatch.setattr(base, "mods_config_dir", str(cfg / "mods.json"))
    return cfg


def _write_mods_file(cfg_dir, states):
    (cfg_dir / "mods.json").write_text(json.dumps(states), encoding="utf-8")


class _FakeModService:
    def __init__(self):
        self.calls = []

    def set_mods(self, data):
        self.calls.append(dict(data))
        return True


def _service(monkeypatch, installed):
    fake = _FakeModService()
    monkeypatch.setattr(mods_shared, "scan_mods", lambda: None)
    monkeypatch.setattr(mods_shared, "mods_alphabetical", list(installed))
    return ProfileService(fake), fake


def test_store_tolerates_missing_or_malformed_file(cfg_dir):
    assert profiles.read() == {"active": None, "profiles": {}}
    assert profiles.list_profiles() == []

    (cfg_dir / "profiles.json").write_text("{broken", encoding="utf-8")
    assert profiles.read() == {"active": None, "profiles": {}}

    (cfg_dir / "profiles.json").write_text(
        json.dumps({"active": "ghost", "profiles": {"x": {"name": 1}, "y": {"name": "ok"}}}),
        encoding="utf-8",
    )
    assert profiles.read()["active"] is None  # dangling active id is dropped
    assert [p["name"] for p in profiles.list_profiles()] == []  # entries without mods are skipped


def test_create_update_rename_delete(cfg_dir):
    created = profiles.create_profile("  FPS  ", {"A": True, "B": False})
    assert created["name"] == "FPS"
    assert created["mods"] == {"A": True, "B": False}
    assert created["created_at"] > 0
    assert created["updated_at"] == created["created_at"]

    listed = profiles.list_profiles()
    assert len(listed) == 1
    assert listed[0]["id"] == created["id"]

    updated = profiles.update_profile(created["id"], mods={"A": False}, name="FPS Max")
    assert updated["mods"] == {"A": False}
    assert updated["name"] == "FPS Max"
    assert profiles.update_profile("missing", mods={}) is None

    assert profiles.delete_profile(created["id"]) is True
    assert profiles.delete_profile(created["id"]) is False
    assert profiles.list_profiles() == []


def test_profiles_are_sorted_by_name(cfg_dir):
    profiles.create_profile("zed", {})
    profiles.create_profile("Alpha", {})
    profiles.create_profile("beta", {})
    assert [p["name"] for p in profiles.list_profiles()] == ["Alpha", "beta", "zed"]


def test_active_profile_tracking(cfg_dir):
    first = profiles.create_profile("First", {"A": True})
    second = profiles.create_profile("Second", {"B": True})

    profiles.set_active(first["id"])
    assert profiles.get_active_id() == first["id"]

    profiles.set_active("missing")
    assert profiles.get_active_id() is None

    profiles.set_active(second["id"])
    profiles.delete_profile(second["id"])
    assert profiles.get_active_id() is None  # deleting the active profile clears it


def test_selection_helpers_only_cover_installed_mods(cfg_dir):
    _write_mods_file(cfg_dir, {"A": True, "B": False, "Stale": True})

    selection = profiles.read_current_selection(["A", "B", "C"])
    assert selection == {"A": True, "B": False, "C": False}  # stale entry dropped, absent mod defaults to False
    assert profiles.merge_selection({"A": True, "Stale": True}, ["A", "B"]) == {"A": True}
    assert profiles.missing_mods({"A": True, "Stale": True, "Zed": False}, ["A"]) == ["Stale", "Zed"]


def test_service_saves_current_selection_and_applies_only_installed_mods(cfg_dir, monkeypatch):
    _write_mods_file(cfg_dir, {"A": True, "B": False, "Stale": True})
    service, fake = _service(monkeypatch, ["A", "B", "C"])

    payload = service.save_profile("FPS")
    assert len(payload["profiles"]) == 1
    profile = payload["profiles"][0]
    assert profile["name"] == "FPS"
    assert profile["mods"] == {"A": True, "B": False, "C": False}
    assert profile["missing"] == []
    assert payload["active"] == profile["id"]

    # B gets uninstalled afterwards: reported as missing and never applied
    monkeypatch.setattr(mods_shared, "mods_alphabetical", ["A", "C"])
    payload = service.get_profiles()
    assert payload["profiles"][0]["mods"] == {"A": True, "C": False}
    assert payload["profiles"][0]["missing"] == ["B"]

    payload = service.apply_profile(profile["id"])
    assert fake.calls == [{"A": True, "C": False}]
    assert payload["active"] == profile["id"]


def test_service_overwrite_rename_and_delete(cfg_dir, monkeypatch):
    _write_mods_file(cfg_dir, {"A": True, "B": False})
    service, fake = _service(monkeypatch, ["A", "B"])

    payload = service.save_profile("Draft")
    profile_id = payload["active"]

    _write_mods_file(cfg_dir, {"A": False, "B": True})
    payload = service.save_profile("Draft", profile_id)
    assert payload["profiles"][0]["mods"] == {"A": False, "B": True}
    assert len(payload["profiles"]) == 1

    payload = service.rename_profile(profile_id, "Ranked")
    assert payload["profiles"][0]["name"] == "Ranked"

    with pytest.raises(ValueError):
        service.rename_profile(profile_id, "   ")
    with pytest.raises(ValueError):
        service.rename_profile("missing", "x")
    with pytest.raises(ValueError):
        service.save_profile("x", "missing")

    payload = service.delete_profile(profile_id)
    assert payload == {"active": None, "profiles": []}
    with pytest.raises(ValueError):
        service.delete_profile(profile_id)
    with pytest.raises(ValueError):
        service.apply_profile(profile_id)

    assert fake.calls == []  # saving/renaming/deleting never touches mod states


def test_profile_endpoints_are_exposed_by_the_ui_api(cfg_dir, monkeypatch):
    from ui import Api

    _service(monkeypatch, ["A"])
    _write_mods_file(cfg_dir, {"A": True})
    api = Api()
    api.profile_service = ProfileService(_FakeModService())

    assert api.get_profiles() == {"active": None, "profiles": []}

    payload = api.save_profile("Solo")
    assert [p["name"] for p in payload["profiles"]] == ["Solo"]
    assert payload["profiles"][0]["mods"] == {"A": True}

    assert api.apply_profile(payload["active"])["active"] == payload["active"]
    assert api.delete_profile(payload["active"]) == {"active": None, "profiles": []}


def test_profile_store_is_kept_inside_the_config_directory():
    assert base.profiles_file_dir == os.path.join(base.config_dir, "profiles.json")
    assert base.mod_categories_file_dir == os.path.join(base.config_dir, "mod_categories.json")


def test_clear_removes_every_profile_and_the_active_id(cfg_dir, monkeypatch):
    from ui import Api

    _write_mods_file(cfg_dir, {"A": True})
    service, fake = _service(monkeypatch, ["A"])
    service.save_profile("First")
    service.save_profile("Second")
    assert len(profiles.list_profiles()) == 2

    assert profiles.clear() == 2
    assert profiles.read() == {"active": None, "profiles": {}}
    assert service.get_profiles() == {"active": None, "profiles": []}
    assert profiles.clear() == 0

    api = Api()
    api.profile_service = ProfileService(_FakeModService())
    payload = api.save_profile("Again")
    assert payload["active"] is not None
    assert api.clear_profiles() == {"active": None, "profiles": []}
    assert fake.calls == []
