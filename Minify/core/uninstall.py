"""Removing Minify itself: what it left in Dota 2 and Steam, its data folders and the program folder."""

import base64
import glob
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import psutil
import vdf

from core import base, config, constants, fs, log, output, steam, utils

# user data and build leftovers, relative to the data root (next to the executable when frozen, the package folder otherwise)
DATA_DIRS = (
    base.config_dir,
    base.logs_dir,
    base.cache_dir,
    base.mods_dir,
    base.build_dir,
    base.replace_dir,
    base.merge_dir,
    "backup",
)
DATA_GLOBS = ("mods_old_*", "minify_debug_*")
# tools downloaded at runtime next to the executable
RUNTIME_FILES = ("Source2Viewer-CLI.exe", "Source2Viewer-CLI", "rg.exe", "rg")
# working folders Minify creates inside Dota 2 while patching; a crashed patch may leave them behind
GAME_WORK_DIRS = (constants.minify_dota_compile_input_path, constants.minify_dota_compile_output_path)

UNINSTALL_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
APP_NAMES = ("Dota2-Minify", "Minify")
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200

# ``"<Minify executable>" prelaunch`` / ``bash -c "<Minify executable> prelaunch" &&`` — see steam.add_prelaunch_to_launch_options
_WINDOWS_PRELAUNCH = re.compile(r'^\s*"([^"]+)"\s+prelaunch(?=\s|$)', re.IGNORECASE)
_POSIX_PRELAUNCH = re.compile(r'^\s*bash\s+-c\s+"([^"]+)"\s*&&\s*', re.IGNORECASE)


def data_root() -> str:
    """The folder holding ``config``, ``mods``, ``logs``…: next to the executable when frozen, the ``Minify`` package folder otherwise."""
    if base.FROZEN:
        return os.path.dirname(os.path.abspath(sys.executable))
    return base.base_dir


def install_root() -> str:
    """The folder Minify was installed to — data included — that the uninstall removes."""
    if base.FROZEN:
        return data_root()
    return os.path.dirname(base.base_dir)


def is_safe_root(root: str) -> bool:
    """True when ``root`` is a folder dedicated to Minify: not a drive, system or user folder and recognisable as an install."""
    root = os.path.abspath(root)
    if os.path.dirname(root) == root or _norm(root) in _protected_dirs():
        return False
    if base.FROZEN:
        return os.path.isdir(os.path.join(root, "_internal")) or "minify" in os.path.basename(root).lower()
    return os.path.isfile(os.path.join(root, "Minify", "core", "base.py"))


def data_paths(root: str) -> List[str]:
    """Configs, logs, cache, mods, build leftovers and downloaded tools below ``root`` (whether they exist or not)."""
    paths = [os.path.join(root, name) for name in DATA_DIRS]
    paths += [os.path.join(root, name) for name in RUNTIME_FILES]
    for pattern in DATA_GLOBS:
        paths.extend(glob.glob(os.path.join(root, pattern)))
    return paths


def registry_uninstall_key(root: str) -> Optional[str]:
    """Name of the uninstall entry the setup created for this install (``HKCU\\...\\Uninstall\\Dota2-Minify_is1``), if any."""
    if not base.is_win:
        return None
    try:
        import winreg
    except ImportError:
        return None

    target = _norm(root)
    target_text = os.path.normcase(os.path.normpath(root))
    for hive, label in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
        for view in (0, winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive, UNINSTALL_SUBKEY, 0, winreg.KEY_READ | view) as key:
                    index = 0
                    while True:
                        try:
                            name = winreg.EnumKey(key, index)
                        except OSError:
                            break
                        index += 1
                        values = {}
                        try:
                            with winreg.OpenKey(key, name) as sub:
                                for value_name in ("InstallLocation", "DisplayName", "UninstallString"):
                                    try:
                                        values[value_name] = winreg.QueryValueEx(sub, value_name)[0]
                                    except OSError:
                                        pass
                        except OSError:
                            continue
                        location = str(values.get("InstallLocation", "")).rstrip("\\/")
                        display = str(values.get("DisplayName", ""))
                        command = os.path.normcase(str(values.get("UninstallString", "")))
                        if (location and _norm(location) == target) or (
                            display in APP_NAMES and target_text in command
                        ):
                            return f"{label}\\{UNINSTALL_SUBKEY}\\{name}"
            except OSError:
                continue
    return None


def remove_prelaunch(check_only: bool = False) -> List[str]:
    """
    Drops the ``patch_on_launch`` prefix (``"<Minify> prelaunch"``) from Dota's Steam launch options, which would
    point at a deleted executable afterwards. Returns the Steam ids whose options were (or would be) changed.
    """
    changed: List[str] = []
    for steam_id, path, data, entry in _launch_option_entries():
        options = entry.get("LaunchOptions")
        if not isinstance(options, str) or "prelaunch" not in options:
            continue
        stripped = _strip_prelaunch(options)
        if stripped == options:
            continue
        if check_only:
            return [steam_id]
        entry["LaunchOptions"] = stripped
        with utils.open_utf8(path, "w") as file:
            vdf.dump(data, file, pretty=True)
        changed.append(steam_id)
    return changed


def clean_game() -> Dict[str, Any]:
    """
    Removes what Minify left in Dota 2 and Steam: its paks and the language switch (``patch.unins.uninstall``),
    the prelaunch entry and the patching working folders. Whatever is already gone is skipped.
    """
    removed: List[str] = []
    errors: List[str] = []

    def _cleanup() -> None:
        try:
            from patch import unins

            unins.uninstall()
        except Exception as error:
            errors.append(str(error))
            log.write_warning("uninstall: mods", error)
        try:
            steam_ids = remove_prelaunch()
            if steam_ids:
                output.add_text("&uninstall_app_launch_options", ", ".join(steam_ids))
        except Exception as error:
            errors.append(str(error))
            log.write_warning("uninstall: launch options", error)

    # Steam rewrites localconfig.vdf from memory when it quits: edit the launch options with it closed
    steam_closed = False
    try:
        if base.is_win and _launch_options_need_edit() and _steam_running():
            output.add_text("&uninstall_app_closing_steam")
            fs.open_thing(steam.steam_executable_path, "-exitsteam")
            steam_closed = True
            for _ in range(10):
                if not _steam_running():
                    break
                time.sleep(1)
    except Exception as error:
        errors.append(str(error))
    _cleanup()
    if steam_closed:
        try:
            fs.open_thing(steam.steam_executable_path)
        except Exception:
            pass

    for path in GAME_WORK_DIRS:
        if not os.path.isdir(path):
            continue
        fs.remove_path(path)
        (removed if not os.path.exists(path) else errors).append(path)
    return {"removed": removed, "errors": errors}


def remove_data(root: str) -> Dict[str, List[str]]:
    """Deletes the data folders and files below ``root``; returns what went and what stayed (in use)."""
    removed: List[str] = []
    failed: List[str] = []
    for path in data_paths(root):
        if not os.path.exists(path):
            continue
        fs.remove_path(path)
        (removed if not os.path.exists(path) else failed).append(path)
    if removed:
        output.add_text("&uninstall_app_data", ", ".join(os.path.relpath(path, root) for path in removed))
    if failed:
        output.add_text(
            "&uninstall_app_data_failed", ", ".join(os.path.relpath(path, root) for path in failed), msg_type="error"
        )
    return {"removed": removed, "failed": failed}


def spawn_deleter(paths: List[str], registry_key: Optional[str] = None) -> bool:
    """
    Starts a detached helper that waits for this process to exit and then deletes ``paths`` and the registry
    entry: a running program cannot remove its own folder on Windows. False when no helper could be started.
    """
    if not paths and not registry_key:
        return False
    if base.is_win:
        powershell = shutil.which("powershell") or shutil.which("powershell.exe")
        if not powershell:
            return False
        script = _windows_deleter_script(paths, registry_key, os.getpid())
        encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
        subprocess.Popen(
            [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            cwd=tempfile.gettempdir(),
            creationflags=CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        return True

    script = "sleep 2; " + "; ".join(f"rm -rf -- {shlex.quote(path)}" for path in paths)
    subprocess.Popen(
        ["/bin/sh", "-c", script],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        cwd=tempfile.gettempdir(),
        start_new_session=True,
        close_fds=True,
    )
    return True


def plan() -> Dict[str, Any]:
    """What ``run`` removes, without touching anything."""
    root = install_root()
    data = data_root()
    safe = is_safe_root(root)
    # a dedicated folder goes as a whole; otherwise only the data and (frozen) the executable are removed
    deleter_paths = [root] if safe else data_paths(data) + ([sys.executable] if base.FROZEN else [])
    return {
        "root": root,
        "data_root": data,
        "safe_root": safe,
        "data_paths": [path for path in data_paths(data) if os.path.exists(path)],
        "game_work_dirs": [path for path in GAME_WORK_DIRS if os.path.isdir(path)],
        "deleter_paths": [path for path in deleter_paths if os.path.exists(path)],
        "registry_key": registry_uninstall_key(root),
    }


def run() -> Dict[str, Any]:
    """
    The whole removal. Dota 2 and Steam come first (they need our config), then the data folders, then the
    program folder — by the detached helper, once this process has exited. A program running from source
    only cleans up the game: its checkout is not removed. ``status`` is ``failed`` when the folder has to be
    removed by hand.
    """
    steps = plan()
    result: Dict[str, Any] = {
        "status": "failed",
        "root": steps["root"],
        "safe_root": steps["safe_root"],
        "game": clean_game(),
        "data": {"removed": [], "failed": []},
        "registry_key": steps["registry_key"],
    }
    if not base.FROZEN:
        output.add_text("&uninstall_app_program_manual", steps["root"], msg_type="warning")
        return result

    result["data"] = remove_data(steps["data_root"])
    if steps["safe_root"]:
        output.add_text("&uninstall_app_program", steps["root"])
    else:
        output.add_text("&uninstall_app_program_manual", steps["root"], msg_type="warning")
    if spawn_deleter(steps["deleter_paths"], steps["registry_key"]):
        result["status"] = "ok"
    else:
        output.add_text("&uninstall_app_no_deleter", msg_type="error")
    return result


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _protected_dirs() -> set:
    env = os.environ
    windows = env.get("SystemRoot") or env.get("Windir") or r"C:\Windows"
    paths = [
        env.get(name)
        for name in (
            "ProgramFiles",
            "ProgramFiles(x86)",
            "ProgramW6432",
            "ProgramData",
            "USERPROFILE",
            "HOME",
            "LOCALAPPDATA",
            "APPDATA",
            "TEMP",
            "TMP",
        )
    ]
    paths += [windows, os.path.join(windows, "System32"), os.path.join(windows, "SysWOW64")]
    home = env.get("USERPROFILE") or env.get("HOME") or os.path.expanduser("~")
    paths += [
        os.path.join(home, name)
        for name in ("Desktop", "Documents", "Downloads", "Music", "Pictures", "Videos", ".local", ".config")
    ]
    paths += ["/usr", "/usr/local", "/opt", "/etc", "/var", "/bin", "/sbin", "/lib"]
    return {_norm(path) for path in paths if path}


def _launch_option_entries() -> List[Tuple[str, str, Dict[str, Any], Dict[str, Any]]]:
    """``(steam id, localconfig.vdf, parsed file, Dota app entry)`` for every account whose launch options Minify manages."""
    steam_ids = (
        [account["id"] for account in steam.get_steam_accounts()]
        if config.get("apply_for_all")
        else [config.get("steam_id")]
    )
    root = config.get("steam_root")
    entries = []
    for steam_id in steam_ids:
        if not steam_id or not root:
            continue
        path = os.path.join(root, "userdata", str(steam_id), "config", "localconfig.vdf")
        if not os.path.isfile(path):
            continue
        try:
            with utils.open_utf8R(path) as file:
                data = vdf.load(file)
            entry = data["UserLocalConfigStore"]["Software"]["Valve"]["Steam"]["apps"][base.STEAM_DOTA_ID]
        except Exception:
            continue
        entries.append((str(steam_id), path, data, entry))
    return entries


def _launch_options_need_edit() -> bool:
    if remove_prelaunch(check_only=True):
        return True
    if config.get("output_locale") != "english":
        return False
    return any("-language" in str(entry.get("LaunchOptions", "")) for _, _, _, entry in _launch_option_entries())


def _is_minify_executable(path: str) -> bool:
    if not path:
        return False
    return _norm(path) == _norm(sys.executable) or os.path.basename(path.replace(chr(92), "/")).lower().startswith(
        "minify"
    )


def _strip_prelaunch(options: str) -> str:
    for pattern, posix in ((_WINDOWS_PRELAUNCH, False), (_POSIX_PRELAUNCH, True)):
        match = pattern.match(options)
        if not match:
            continue
        target = match.group(1).rsplit(" ", 1)[0] if posix else match.group(1)
        if _is_minify_executable(target):
            return options[match.end() :].strip()
    return options


def _steam_running() -> bool:
    executable = os.path.basename(steam.steam_executable_path).lower()
    return any(
        (process.info.get("name") or "").lower() == executable for process in psutil.process_iter(attrs=["name"])
    )


def _windows_deleter_script(paths: List[str], registry_key: Optional[str], pid: int) -> str:
    """PowerShell run by the helper: wait for us, drop the shortcuts of the setup, delete ``paths`` and the registry entry."""
    quoted = ", ".join(_ps_literal(path) for path in paths)
    lines = [
        "$ErrorActionPreference = 'SilentlyContinue'",
        f"Wait-Process -Id {pid} -ErrorAction SilentlyContinue",
        "Start-Sleep -Seconds 2",
        "$sh = New-Object -ComObject WScript.Shell",
        "$programs = Join-Path ([Environment]::GetFolderPath('Programs')) 'Dota2-Minify'",
        "$links = @((Join-Path $programs 'Dota2-Minify.lnk'), (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Dota2-Minify.lnk'))",
        "foreach ($link in $links) {",
        f"  if ((Test-Path -LiteralPath $link) -and ($sh.CreateShortcut($link).TargetPath -ieq {_ps_literal(sys.executable)})) {{",
        "    Remove-Item -LiteralPath $link -Force",
        "  }",
        "}",
        "if ((Test-Path -LiteralPath $programs) -and -not (Get-ChildItem -LiteralPath $programs -Force)) { Remove-Item -LiteralPath $programs -Force }",
        f"foreach ($p in @({quoted})) {{ if (Test-Path -LiteralPath $p) {{ Remove-Item -LiteralPath $p -Recurse -Force }} }}",
        "Start-Sleep -Seconds 3",
        f"foreach ($p in @({quoted})) {{ if (Test-Path -LiteralPath $p) {{ Remove-Item -LiteralPath $p -Recurse -Force }} }}",
    ]
    if registry_key:
        lines.append(f"reg.exe delete {_ps_literal(registry_key)} /f | Out-Null")
    return "\n".join(lines) + "\n"


def _ps_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
