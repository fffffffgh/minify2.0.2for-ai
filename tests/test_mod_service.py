import json
import os

from core import base, fs
from ui import Api
from ui.services.mod_service import ModService


def _mods_dir(tmp_path, monkeypatch):
    """Points the mods folder and config/mods.json at a temporary location."""
    mods = tmp_path / "mods"
    mods.mkdir()
    monkeypatch.setattr(base, "mods_dir", str(mods))
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    monkeypatch.setattr(base, "mods_config_dir", str(cfg_dir / "mods.json"))
    # conftest fakes os.listdir() for base.mods_dir (returns []), use the real listing instead
    monkeypatch.setattr(os, "listdir", lambda path=".": [entry.name for entry in os.scandir(path)])
    return mods, cfg_dir


def _mod(mods, name, manifest=None):
    folder = mods / name
    folder.mkdir()
    cfg = dict(manifest or {})
    (folder / "manifest.json").write_text(json.dumps(cfg), encoding="utf-8")
    return folder


def _states(cfg_dir):
    return json.loads((cfg_dir / "mods.json").read_text(encoding="utf-8"))


def test_clear_mods_deletes_only_user_added_mods(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    bundled = _mod(mods, "Bundled Mod", {"builtin": True})
    user_mod = _mod(mods, "User Mod")
    user_vpk = mods / "user.vpk"
    user_vpk.write_bytes(b"")
    system = _mod(mods, "#base", {"builtin": True, "visual": False})
    hidden = _mod(mods, "_hidden")
    invisible = _mod(mods, "Invisible Mod", {"visual": False})
    (cfg_dir / "mods.json").write_text(
        json.dumps({"Bundled Mod": True, "User Mod": True, "user.vpk": False}), encoding="utf-8"
    )

    result = ModService.clear_mods()

    assert set(result["removed"]) == {"User Mod", "user.vpk"}
    assert result["skipped"] == ["Bundled Mod"]
    assert result["failed"] == []
    assert not user_mod.exists() and not user_vpk.exists()
    # bundled, system (#), hidden (_) and not shown in the UI mods are left alone
    assert bundled.exists() and system.exists() and hidden.exists() and invisible.exists()
    assert _states(cfg_dir) == {"Bundled Mod": True}


def test_clear_mods_reports_what_it_could_not_delete(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    user_mod = _mod(mods, "User Mod")
    (cfg_dir / "mods.json").write_text(json.dumps({"User Mod": True}), encoding="utf-8")
    monkeypatch.setattr(fs, "remove_path", lambda *paths: None)  # simulate a locked folder

    result = ModService.clear_mods()

    assert result == {"removed": [], "skipped": [], "failed": ["User Mod"]}
    assert user_mod.exists()
    assert _states(cfg_dir) == {"User Mod": True}


def test_get_mods_exposes_builtin_flag(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Bundled Mod", {"builtin": True})
    _mod(mods, "User Mod")
    (mods / "user.vpk").write_bytes(b"")

    flags = {mod["name"]: mod["builtin"] for mod in ModService().get_mods()}

    assert flags == {"Bundled Mod": True, "User Mod": False, "user.vpk": False}


def test_api_clear_mods_refuses_while_patching(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    user_mod = _mod(mods, "User Mod")
    api = Api()
    monkeypatch.setattr(api.patch_service, "is_patching", lambda: True)

    assert api.clear_mods() == {"status": "already_running", "removed": [], "skipped": [], "failed": []}
    assert user_mod.exists()

    monkeypatch.setattr(api.patch_service, "is_patching", lambda: False)
    assert api.clear_mods() == {"status": "ok", "removed": ["User Mod"], "skipped": [], "failed": []}
    assert not user_mod.exists()
