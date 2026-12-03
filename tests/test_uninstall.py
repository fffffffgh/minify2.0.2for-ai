import json
import os
import sys
import types
from pathlib import Path
from unittest.mock import patch

from core import base, uninstall
from ui import Api
from ui.services.mod_service import ModService

import vdf


def _fake_frozen_install(tmp_path, monkeypatch, name="Dota2-Minify", internal=True):
    """A frozen build (Minify.exe next to its data) in a dedicated folder; returns (root, exe)."""
    root = tmp_path / "elsewhere" / name
    root.mkdir(parents=True)
    if internal:
        (root / "_internal").mkdir()
    exe = root / "Minify.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(base, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(exe))
    return root, exe


def _options(vdf_path):
    with open(vdf_path, encoding="utf-8") as file:
        return vdf.load(file)["UserLocalConfigStore"]["Software"]["Valve"]["Steam"]["apps"]["570"]["LaunchOptions"]


def _account(tmp_path, steam_id, launch_options):
    vdf_path = tmp_path / "userdata" / steam_id / "config" / "localconfig.vdf"
    vdf_path.parent.mkdir(parents=True)
    apps = {"570": {"LaunchOptions": launch_options}} if launch_options is not None else {"570": {"other": "1"}}
    with open(vdf_path, "w", encoding="utf-8") as file:
        vdf.dump({"UserLocalConfigStore": {"Software": {"Valve": {"Steam": {"apps": apps}}}}}, file, pretty=True)
    return vdf_path


def test_frozen_install_folder_is_recognised_and_removed_as_a_whole(tmp_path, monkeypatch):
    root, _ = _fake_frozen_install(tmp_path, monkeypatch)
    (root / "config").mkdir()

    assert uninstall.data_root() == str(root)
    assert uninstall.install_root() == str(root)
    assert uninstall.is_safe_root(str(root)) is True

    plan = uninstall.plan()
    assert plan["safe_root"] is True
    assert plan["deleter_paths"] == [str(root)]
    assert plan["data_paths"] == [str(root / "config")]
    assert plan["registry_key"] is None  # no winreg outside Windows


def test_a_folder_that_merely_holds_minify_is_kept(tmp_path, monkeypatch):
    root, exe = _fake_frozen_install(tmp_path, monkeypatch, name="Tools", internal=False)
    (root / "mods").mkdir()

    plan = uninstall.plan()

    assert plan["safe_root"] is False
    assert str(root) not in plan["deleter_paths"]
    # only the data and the executable go
    assert sorted(plan["deleter_paths"]) == sorted([str(root / "mods"), str(exe)])


def test_user_system_and_drive_folders_are_never_removed(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    downloads = profile / "Downloads"
    downloads.mkdir(parents=True)
    (downloads / "_internal").mkdir()
    monkeypatch.setenv("USERPROFILE", str(profile))
    monkeypatch.setenv("HOME", str(profile))
    monkeypatch.setattr(base, "FROZEN", True)
    monkeypatch.setattr(sys, "executable", str(downloads / "Minify.exe"))

    assert uninstall.is_safe_root(str(downloads)) is False
    assert uninstall.is_safe_root(str(profile)) is False
    assert uninstall.is_safe_root(os.path.abspath(os.sep)) is False


def test_running_from_source_takes_the_checkout_as_install_root(monkeypatch):
    monkeypatch.setattr(base, "FROZEN", False)

    assert uninstall.data_root() == base.base_dir
    assert uninstall.install_root() == os.path.dirname(base.base_dir)
    # the checkout carries Minify/core/base.py, which is what makes a folder recognisable as ours
    assert uninstall.is_safe_root(uninstall.install_root()) is True
    assert uninstall.is_safe_root(base.base_dir) is False


def test_remove_data_deletes_only_the_minify_folders(tmp_path):
    root = tmp_path / "app"
    for name in ("config", "logs", "mods", "vpk_build", "mods_old_20260101"):
        (root / name).mkdir(parents=True)
    (root / "rg.exe").write_bytes(b"")
    (root / "Minify.exe").write_bytes(b"")
    (root / "keep.txt").write_text("x", encoding="utf-8")

    result = uninstall.remove_data(str(root))

    assert sorted(Path(path).name for path in result["removed"]) == [
        "config",
        "logs",
        "mods",
        "mods_old_20260101",
        "rg.exe",
        "vpk_build",
    ]
    assert result["failed"] == []
    assert sorted(entry.name for entry in root.iterdir()) == ["Minify.exe", "keep.txt"]
    # nothing left: nothing to report
    assert uninstall.remove_data(str(root)) == {"removed": [], "failed": []}


def test_remove_prelaunch_drops_only_the_minify_prefix(tmp_path, monkeypatch):
    monkeypatch.setattr(
        uninstall.steam, "get_steam_accounts", lambda: [{"id": "123"}, {"id": "456"}, {"id": "789"}, {"id": "000"}]
    )
    settings = {"apply_for_all": True, "steam_root": str(tmp_path)}
    monkeypatch.setattr(uninstall.config, "get", lambda key, default=None: settings.get(key, default))
    exe = str(tmp_path / "Minify.exe")
    monkeypatch.setattr(sys, "executable", exe)
    ours = _account(tmp_path, "123", f'"{exe}" prelaunch %command% -novid')
    moved = _account(
        tmp_path,
        "456",
        '"C:' + chr(92) + "Games" + chr(92) + "Dota2-Minify" + chr(92) + 'Minify.exe" prelaunch %command%',
    )
    foreign = _account(tmp_path, "789", '"C:' + chr(92) + "Tools" + chr(92) + 'other.exe" prelaunch %command%')
    linux = _account(tmp_path, "000", 'bash -c "/opt/minify/Minify prelaunch" && %command% -novid')

    assert uninstall.remove_prelaunch(check_only=True) == ["123"]
    assert "%command%" in _options(ours) and "prelaunch" in _options(ours)  # check_only wrote nothing

    assert uninstall.remove_prelaunch() == ["123", "456", "000"]
    assert _options(ours) == "%command% -novid"
    assert _options(moved) == "%command%"
    assert _options(foreign) == '"C:' + chr(92) + "Tools" + chr(92) + 'other.exe" prelaunch %command%'
    assert _options(linux) == "%command% -novid"
    assert uninstall.remove_prelaunch() == []


def test_remove_prelaunch_only_touches_the_configured_account(tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall.steam, "get_steam_accounts", lambda: [{"id": "123"}, {"id": "456"}])
    settings = {"apply_for_all": False, "steam_id": "456", "steam_root": str(tmp_path)}
    monkeypatch.setattr(uninstall.config, "get", lambda key, default=None: settings.get(key, default))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Minify.exe"))
    prefix = f'"{tmp_path / "Minify.exe"}" prelaunch %command%'
    _account(tmp_path, "123", prefix)
    other = _account(tmp_path, "456", prefix)
    _account(tmp_path, "999", prefix)  # not even listed

    assert uninstall.remove_prelaunch() == ["456"]
    assert _options(other) == "%command%"


def test_clean_game_removes_leftovers_and_tolerates_errors(tmp_path, monkeypatch):
    work = tmp_path / "game" / "addons" / "minify"
    work.mkdir(parents=True)
    (work / "leftover.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(uninstall, "GAME_WORK_DIRS", (str(work), str(tmp_path / "game" / "content" / "minify")))
    monkeypatch.setattr(uninstall, "_launch_options_need_edit", lambda: False)

    with patch("patch.unins.uninstall") as mods_uninstall:
        result = uninstall.clean_game()
    mods_uninstall.assert_called_once()
    assert result == {"removed": [str(work)], "errors": []}
    assert not work.exists()

    # everything already gone: nothing touched; a failing mods cleanup is reported, the rest still runs
    with patch("patch.unins.uninstall", side_effect=RuntimeError("pak locked")):
        result = uninstall.clean_game()
    assert result == {"removed": [], "errors": ["pak locked"]}


def test_clean_game_closes_steam_only_when_launch_options_need_an_edit(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(uninstall.fs, "open_thing", lambda path, args="": calls.append(args or "open"))
    running = iter([True])  # running when asked to close, gone afterwards
    monkeypatch.setattr(uninstall, "_steam_running", lambda: next(running, False))
    monkeypatch.setattr(uninstall, "_launch_options_need_edit", lambda: False)
    monkeypatch.setattr(base, "is_win", True)
    monkeypatch.setattr(uninstall, "GAME_WORK_DIRS", ())

    with patch("patch.unins.uninstall"), patch.object(uninstall, "remove_prelaunch", return_value=[]):
        uninstall.clean_game()
    assert calls == []

    monkeypatch.setattr(uninstall, "_launch_options_need_edit", lambda: True)
    with patch("patch.unins.uninstall"), patch.object(uninstall, "remove_prelaunch", return_value=["123"]):
        uninstall.clean_game()
    assert calls == ["-exitsteam", "open"]


def test_windows_deleter_waits_for_us_then_deletes_the_quoted_paths():
    script = uninstall._windows_deleter_script(
        ["C:" + chr(92) + "Games" + chr(92) + "Dota2-Minify", "C:" + chr(92) + "it's"],
        "HKCU" + chr(92) + uninstall.UNINSTALL_SUBKEY + chr(92) + "Dota2-Minify_is1",
        4242,
    )

    assert "Wait-Process -Id 4242 -ErrorAction SilentlyContinue" in script
    assert "'C:" + chr(92) + "Games" + chr(92) + "Dota2-Minify'" in script
    assert "'C:" + chr(92) + "it''s'" in script  # embedded quote doubled
    assert "reg.exe delete 'HKCU" + chr(92) + uninstall.UNINSTALL_SUBKEY + chr(92) + "Dota2-Minify_is1' /f" in script
    # a second pass for files that were still in use
    assert script.count("Remove-Item -LiteralPath $p -Recurse -Force") == 2
    assert "unins000" not in script  # the setup's own uninstaller is not run


def test_run_cleans_the_game_then_the_data_and_hands_the_root_to_the_helper(tmp_path, monkeypatch):
    root, _ = _fake_frozen_install(tmp_path, monkeypatch)
    (root / "config").mkdir()
    (root / "config" / "mods.json").write_text("{}", encoding="utf-8")
    key = "HKCU" + chr(92) + uninstall.UNINSTALL_SUBKEY + chr(92) + "Dota2-Minify_is1"
    monkeypatch.setattr(uninstall, "clean_game", lambda: {"removed": [], "errors": []})
    monkeypatch.setattr(uninstall, "registry_uninstall_key", lambda root_: key)
    spawned = {}

    def fake_spawn(paths, registry_key=None):
        spawned["paths"], spawned["key"] = paths, registry_key
        return True

    monkeypatch.setattr(uninstall, "spawn_deleter", fake_spawn)

    result = uninstall.run()

    assert result["status"] == "ok"
    assert result["safe_root"] is True and result["registry_key"] == key
    assert not (root / "config").exists()  # data removed right away
    assert spawned == {"paths": [str(root)], "key": key}  # the folder itself by the helper


def test_run_reports_when_no_helper_could_be_started(tmp_path, monkeypatch):
    root, _ = _fake_frozen_install(tmp_path, monkeypatch)
    monkeypatch.setattr(uninstall, "clean_game", lambda: {"removed": [], "errors": []})
    monkeypatch.setattr(uninstall, "spawn_deleter", lambda paths, registry_key=None: False)

    assert uninstall.run()["status"] == "failed"


def test_spawn_deleter_starts_a_detached_helper(tmp_path, monkeypatch):
    started = {}

    class _Popen:
        def __init__(self, args, **kwargs):
            started["args"], started["kwargs"] = args, kwargs

    monkeypatch.setattr(uninstall.subprocess, "Popen", _Popen)
    monkeypatch.setattr(base, "is_win", True)
    monkeypatch.setattr(
        uninstall.shutil, "which", lambda name: r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    )
    monkeypatch.setattr(uninstall.base64, "b64encode", lambda raw: b"ENCODED")

    assert uninstall.spawn_deleter([r"C:\Games\Dota2-Minify"], "HKCU" + chr(92) + "key") is True

    assert started["args"][-2:] == ["-EncodedCommand", "ENCODED"]
    assert "-NonInteractive" in started["args"] and "-WindowStyle" not in started["args"]
    assert started["kwargs"]["cwd"] and started["kwargs"]["creationflags"] & uninstall.CREATE_NO_WINDOW
    assert uninstall.spawn_deleter([]) is False  # nothing to do


def test_registry_key_is_found_by_install_location_or_name(monkeypatch):
    entries = {
        "Dota2-Minify_is1": {
            "InstallLocation": "C:" + chr(92) + "Games" + chr(92) + "Dota2-Minify" + chr(92),
            "DisplayName": "Dota2-Minify",
            "UninstallString": '"C:' + chr(92) + "Games" + chr(92) + "Dota2-Minify" + chr(92) + 'unins000.exe"',
        },
        "Other_is1": {
            "InstallLocation": "C:" + chr(92) + "Other",
            "DisplayName": "Other",
            "UninstallString": '"C:' + chr(92) + "Other" + chr(92) + 'unins000.exe"',
        },
        "Minify_old_is1": {  # installed elsewhere, but its uninstaller lives in our folder
            "DisplayName": "Minify",
            "UninstallString": '"D:' + chr(92) + "Minify" + chr(92) + 'unins000.exe"',
        },
    }

    class _Handle:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def _open_key(handle, subkey, reserved=0, access=0):
        if isinstance(handle, int):  # hive -> the Uninstall key: its "values" are the subkey names
            return _Handle(list(entries) if handle == 1 else [])
        return _Handle(entries.get(subkey, {}))

    def _enum_key(handle, index):
        if index >= len(handle.values):
            raise OSError
        return handle.values[index]

    def _query_value_ex(handle, name):
        if name not in handle.values:
            raise OSError
        return handle.values[name], 1

    fake_winreg = types.ModuleType("winreg")
    fake_winreg.HKEY_CURRENT_USER, fake_winreg.HKEY_LOCAL_MACHINE = 1, 2
    fake_winreg.KEY_READ, fake_winreg.KEY_WOW64_32KEY, fake_winreg.KEY_WOW64_64KEY = 0x20019, 0x200, 0x100
    fake_winreg.OpenKey, fake_winreg.EnumKey, fake_winreg.QueryValueEx = _open_key, _enum_key, _query_value_ex
    monkeypatch.setitem(sys.modules, "winreg", fake_winreg)
    monkeypatch.setattr(base, "is_win", True)

    prefix = "HKCU" + chr(92) + uninstall.UNINSTALL_SUBKEY + chr(92)
    assert (
        uninstall.registry_uninstall_key("C:" + chr(92) + "Games" + chr(92) + "Dota2-Minify")
        == prefix + "Dota2-Minify_is1"
    )
    assert uninstall.registry_uninstall_key("D:" + chr(92) + "Minify") == prefix + "Minify_old_is1"
    assert uninstall.registry_uninstall_key("C:" + chr(92) + "Nowhere") is None


def test_api_uninstall_app_closes_the_program_only_when_the_helper_started(monkeypatch):
    api = Api()
    exits = []
    monkeypatch.setattr(Api, "_exit_later", lambda self, delay=1.5: exits.append(delay))
    monkeypatch.setattr(
        uninstall,
        "run",
        lambda: {"status": "failed", "root": "x", "safe_root": False, "game": {}, "data": {}, "registry_key": None},
    )
    assert api.uninstall_app()["status"] == "failed"
    assert exits == []  # the user has to delete the rest by hand: keep the window (and the message) open

    monkeypatch.setattr(uninstall, "run", lambda: {"status": "ok"})
    assert api.uninstall_app()["status"] == "ok"
    assert exits == [1.5]

    monkeypatch.setattr(api.patch_service, "is_patching", lambda: True)
    assert api.uninstall_app()["status"] == "already_running"
    assert exits == [1.5]


def test_api_export_selection_asks_where_and_opens_in_the_regular_config_folder(tmp_path, monkeypatch):
    regular = tmp_path / "regular" / "Dota2-Minify"
    (regular / "config").mkdir(parents=True)
    source = regular / "config" / "mods.json"
    source.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(ModService, "find_selection_file", staticmethod(lambda folder: str(source)))
    monkeypatch.setattr(ModService, "current_selection", staticmethod(lambda: {"Alpha": True}))
    api = Api()
    calls = []

    def fake_pick(title, default_filename="", initial_dir=None, file_types=()):
        calls.append((default_filename, initial_dir, file_types))
        return str(tmp_path / "chosen" / "selection")  # typed without extension

    monkeypatch.setattr(api.dialog_service, "pick_save_file", fake_pick)

    result = api.export_mod_selection()

    assert calls == [("mods.json", str(regular / "config"), ("JSON (*.json)",))]
    assert result["status"] == "ok" and result["located"] == str(source)
    assert result["target"] == str(tmp_path / "chosen" / "selection.json")
    assert json.loads(Path(result["target"]).read_text(encoding="utf-8")) == {"Alpha": True}

    monkeypatch.setattr(api.dialog_service, "pick_save_file", lambda *args, **kwargs: None)
    assert api.export_mod_selection()["status"] == "cancelled"

    # a typed path is where the user wants it: no search, no dialog
    calls.clear()
    result = api.export_mod_selection(str(tmp_path / "typed"))
    assert calls == [] and result["located"] is None
    assert (tmp_path / "typed" / "mods.json").exists()


def test_run_from_source_only_cleans_up_the_game(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    (checkout / "Minify" / "core").mkdir(parents=True)
    (checkout / "Minify" / "core" / "base.py").write_text("", encoding="utf-8")
    (checkout / "Minify" / "mods").mkdir()
    monkeypatch.setattr(base, "FROZEN", False)
    monkeypatch.setattr(base, "base_dir", str(checkout / "Minify"))
    monkeypatch.setattr(uninstall, "clean_game", lambda: {"removed": ["x"], "errors": []})
    spawned = []
    monkeypatch.setattr(uninstall, "spawn_deleter", lambda paths, registry_key=None: spawned.append(paths) or True)

    result = uninstall.run()

    assert result["status"] == "failed" and result["game"] == {"removed": ["x"], "errors": []}
    assert (checkout / "Minify" / "mods").exists()  # the checkout is the developer's
    assert spawned == []
