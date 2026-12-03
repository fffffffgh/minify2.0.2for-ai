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


def _regular_minify(tmp_path, mods_json):
    """A fake regular Minify install: <root>/Minify/config/mods.json."""
    config_dir = tmp_path / "regular" / "Minify" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "mods.json").write_text(mods_json, encoding="utf-8")
    return tmp_path / "regular"


def test_import_selection_mirrors_regular_minify_selection(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    _mod(mods, "Beta", {"always": True})
    _mod(mods, "#base")
    (cfg_dir / "mods.json").write_text(json.dumps({"Alpha": False, "Beta": True, "#base": False}), encoding="utf-8")
    regular = _regular_minify(
        tmp_path, json.dumps({"Alpha": True, "Beta": False, "#base": True, "Ghost Mod": True, "Loose.vpk": True})
    )

    result = ModService.import_selection(str(regular))

    assert result["status"] == "ok"
    assert result["source"] == str(regular / "Minify" / "config" / "mods.json")
    assert result["matched"] == 2
    assert result["enabled"] == ["Alpha"]
    assert result["disabled"] == ["Beta"]
    assert result["unmatched"] == ["Ghost Mod", "Loose.vpk"]
    states = _states(cfg_dir)
    assert states["Alpha"] is True
    assert states["Beta"] is True  # always-on mods are never switched off, same as in the grid
    assert states["#base"] is False  # system mods are not imported
    assert (mods / "Alpha").exists() and not (mods / "Ghost Mod").exists()  # nothing installed or deleted

    # the Minify folder itself is accepted as well
    assert ModService.import_selection(str(regular / "Minify"))["matched"] == 2


def test_import_selection_tolerates_missing_or_broken_selection(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert ModService.import_selection(str(empty))["status"] == "not_found"
    assert ModService.import_selection(str(tmp_path / "nowhere"))["status"] == "not_found"

    assert ModService.import_selection(str(_regular_minify(tmp_path, "{broken")))["status"] == "invalid"
    assert ModService.import_selection(str(_regular_minify(tmp_path, "[]")))["status"] == "invalid"
    empty_selection = ModService.import_selection(str(_regular_minify(tmp_path, "{}")))
    assert empty_selection["status"] == "ok" and empty_selection["matched"] == 0


def test_api_import_selection_asks_for_a_folder_when_none_given(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    regular = _regular_minify(tmp_path, json.dumps({"Alpha": True}))
    api = Api()

    monkeypatch.setattr(api.dialog_service, "pick_folder", lambda title: None)
    assert api.import_mod_selection()["status"] == "cancelled"

    asked = []
    monkeypatch.setattr(api.dialog_service, "pick_folder", lambda title: asked.append(title) or str(regular))
    assert api.import_mod_selection()["enabled"] == ["Alpha"]
    assert asked and isinstance(asked[0], str)

    assert api.import_mod_selection(str(regular))["status"] == "ok"
