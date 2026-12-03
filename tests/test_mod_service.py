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


def _regular_minify(tmp_path, mods_json, mods=()):
    """A fake regular Minify install (installer layout): <root>/config/mods.json and <root>/mods/."""
    root = tmp_path / "regular" / "Dota2-Minify"
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "mods").mkdir(exist_ok=True)
    (root / "config" / "mods.json").write_text(mods_json, encoding="utf-8")
    for name in mods:
        if name.endswith(".vpk"):
            (root / "mods" / name).write_bytes(b"vpk")
        else:
            (root / "mods" / name / "files").mkdir(parents=True)
            (root / "mods" / name / "files" / "hero.vmat").write_text("x", encoding="utf-8")
    return root


def test_import_selection_mirrors_regular_minify_selection(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    _mod(mods, "Beta", {"always": True})
    _mod(mods, "#base")
    (cfg_dir / "mods.json").write_text(json.dumps({"Alpha": False, "Beta": True, "#base": False}), encoding="utf-8")
    root = _regular_minify(
        tmp_path,
        json.dumps({"Alpha": True, "Beta": False, "#base": True, "Ghost Mod": True, "Loose.vpk": True}),
    )

    result = ModService.import_selection(str(root))

    assert result["status"] == "ok"
    assert result["source"] == str(root / "config" / "mods.json")
    assert result["matched"] == 2
    assert result["enabled"] == ["Alpha"]
    assert result["disabled"] == ["Beta"]
    assert result["copied"] == []  # nothing to copy: not present in that mods folder either
    assert result["unmatched"] == ["Ghost Mod", "Loose.vpk"]
    assert result["failed"] == []
    states = _states(cfg_dir)
    assert states["Alpha"] is True
    assert states["Beta"] is True  # always-on mods are never switched off, same as in the grid
    assert states["#base"] is False  # system mods are not imported
    assert not (mods / "Ghost Mod").exists()

    # the config folder, the mods.json file itself and a quoted "Copy as path" value are accepted
    assert ModService.find_selection_file(str(root / "config")).endswith("mods.json")
    assert ModService.find_selection_file(str(root / "config" / "mods.json")).endswith("mods.json")
    assert ModService.find_selection_file(f'"{root}"').endswith("mods.json")
    assert ModService.find_selection_file(str(root / "config" / "other.json")) is None


def test_import_selection_copies_enabled_mods_missing_here(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    root = _regular_minify(
        tmp_path,
        json.dumps({"Alpha": True, "New Hero Mod": True, "New Sounds.vpk": True, "Off Mod": False, "Ghost": True}),
        mods=("New Hero Mod", "New Sounds.vpk", "Off Mod"),
    )

    result = ModService.import_selection(str(root))

    assert result["status"] == "ok"
    assert result["copied"] == ["New Hero Mod", "New Sounds.vpk"]
    assert result["enabled"] == ["Alpha"]
    assert result["unmatched"] == ["Ghost", "Off Mod"]  # no folder there / disabled there
    assert result["failed"] == []
    assert (mods / "New Hero Mod" / "files" / "hero.vmat").read_text(encoding="utf-8") == "x"
    assert (mods / "New Sounds.vpk").read_bytes() == b"vpk"
    assert not (mods / "Off Mod").exists() and not (mods / "Ghost").exists()
    assert (root / "mods" / "New Hero Mod").exists()  # the source is left untouched
    states = _states(cfg_dir)
    assert states == {"Alpha": True, "New Hero Mod": True, "New Sounds.vpk": True}
    assert {mod["name"] for mod in ModService().get_mods()} >= {"Alpha", "New Hero Mod", "New Sounds.vpk"}


def test_import_selection_reports_copy_failures(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    root = _regular_minify(tmp_path, json.dumps({"Locked Mod": True}), mods=("Locked Mod",))

    def _locked(*args, **kwargs):
        raise OSError("locked")

    monkeypatch.setattr("shutil.copytree", _locked)

    result = ModService.import_selection(str(root))

    assert result["status"] == "ok"
    assert result["copied"] == [] and result["unmatched"] == []
    assert result["failed"] == ["Locked Mod"]
    assert not (mods / "Locked Mod").exists()  # no half-copied folder is left behind


def test_import_selection_finds_a_standard_install_and_reports_where_it_looked(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "regular"))
    root = _regular_minify(tmp_path, json.dumps({"Alpha": True}))

    dirs = ModService.regular_install_dirs()
    assert dirs[0] == str(tmp_path / "regular" / "Dota2-Minify")
    assert str(tmp_path / "regular" / "Programs" / "Dota2-Minify") in dirs
    assert ModService.find_selection_file(None) == str(root / "config" / "mods.json")
    assert ModService.import_selection(None)["enabled"] == ["Alpha"]

    # an install in a non-standard place (portable zip in Downloads) is found by the recursive search
    (root / "config" / "mods.json").unlink()
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    downloads = tmp_path / "profile" / "Downloads"
    portable = downloads / "Dota2-Minify-Portable-2.0.3"
    (portable / "Minify" / "config").mkdir(parents=True)
    (portable / "Minify" / "config" / "mods.json").write_text(json.dumps({"Alpha": True}), encoding="utf-8")
    (downloads / "node_modules" / "Dota2-Minify" / "config").mkdir(parents=True)  # never descended into
    (downloads / "node_modules" / "Dota2-Minify" / "config" / "mods.json").write_text("{}", encoding="utf-8")
    (downloads / "minify_notes").mkdir()  # name matches but no config/mods.json inside
    assert ModService.find_selection_file(None) == str(portable / "Minify" / "config" / "mods.json")
    # a typed folder above the install works as well
    assert ModService.find_selection_file(str(downloads)) == str(portable / "Minify" / "config" / "mods.json")
    assert ModService.find_selection_file(str(tmp_path / "profile")) == str(
        portable / "Minify" / "config" / "mods.json"
    )

    (portable / "Minify" / "config" / "mods.json").unlink()
    missing = ModService.import_selection(None)
    assert missing["status"] == "not_found"
    assert missing["searched"][0] == str(tmp_path / "regular" / "Dota2-Minify")
    assert str(downloads) in missing["searched"]
    typed = ModService.import_selection(str(tmp_path / "nowhere"))
    assert typed["status"] == "not_found" and typed["searched"] == [str(tmp_path / "nowhere")]


def test_import_selection_tolerates_broken_selection(tmp_path):
    root = _regular_minify(tmp_path, "{broken")
    assert ModService.import_selection(str(root))["status"] == "invalid"
    assert ModService.import_selection(str(_regular_minify(tmp_path, "[]")))["status"] == "invalid"
    empty_selection = ModService.import_selection(str(_regular_minify(tmp_path, "{}")))
    assert empty_selection["status"] == "ok" and empty_selection["matched"] == 0


def test_api_import_selection_searches_first_and_asks_only_when_needed(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "regular"))
    root = _regular_minify(tmp_path, json.dumps({"Alpha": True}))
    api = Api()

    def _no_dialog(title):
        raise AssertionError("the folder dialog must not open when the install is found")

    monkeypatch.setattr(api.dialog_service, "pick_folder", _no_dialog)
    assert api.import_mod_selection()["enabled"] == ["Alpha"]

    (root / "config" / "mods.json").unlink()
    asked = []
    monkeypatch.setattr(api.dialog_service, "pick_folder", lambda title: asked.append(title) or None)
    missing = api.import_mod_selection()
    assert missing["status"] == "not_found" and asked and isinstance(asked[0], str)

    monkeypatch.setattr(api.dialog_service, "pick_folder", lambda title: str(root))
    (root / "config" / "mods.json").write_text(json.dumps({"Alpha": False}), encoding="utf-8")
    assert api.import_mod_selection()["disabled"] == ["Alpha"]
    assert api.import_mod_selection(str(root))["matched"] == 1  # an explicit path skips the search


def test_export_selection_writes_the_regular_minify_mods_json(tmp_path, monkeypatch):
    mods, cfg_dir = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    _mod(mods, "Beta")
    _mod(mods, "#base", {"builtin": True})
    (cfg_dir / "mods.json").write_text(
        json.dumps({"Alpha": True, "Beta": False, "#base": True, "Gone": True}), encoding="utf-8"
    )

    result = ModService.export_selection(str(tmp_path / "out" / "backup.json"))

    assert result == {
        "status": "ok",
        "target": str(tmp_path / "out" / "backup.json"),
        "located": None,
        "exported": 2,
        "enabled": 1,
    }
    # installed mods only (no system mods, nothing stale), in the regular Minify format
    saved = json.loads((tmp_path / "out" / "backup.json").read_text(encoding="utf-8"))
    assert saved == {"Alpha": True, "Beta": False}
    assert list(saved) == ["Alpha", "Beta"]

    # a folder (also in quotes) gets mods.json inside it
    result = ModService.export_selection(f'"{tmp_path / "out"}"')
    assert result["target"] == str(tmp_path / "out" / "mods.json")
    assert json.loads((tmp_path / "out" / "mods.json").read_text(encoding="utf-8")) == saved

    # no location chosen: nothing is written
    assert ModService.export_selection(None)["status"] == "cancelled"


def test_export_selection_reports_an_unwritable_target(tmp_path, monkeypatch):
    mods, _ = _mods_dir(tmp_path, monkeypatch)
    _mod(mods, "Alpha")
    blocker = tmp_path / "blocked.json"
    blocker.mkdir()  # a folder where the file should go

    result = ModService.export_selection(str(blocker))

    assert result["status"] == "failed"
    assert result["target"] == str(blocker)
    assert result["error"]
