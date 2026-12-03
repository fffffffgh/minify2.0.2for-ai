import base64
import json
import os
import shutil
from typing import Any, Dict, List, Optional

import vpk
from core import base, categories, config, fs, localization, mods_shared, utils

# Folder name of a regular Minify install (scripts/installer.iss: {localappdata}\{#AppName}).
REGULAR_MINIFY_DIR_NAME = "Dota2-Minify"
# Environment variables / user folders that may hold a regular Minify install.
_INSTALL_ENV_DIRS = ("LOCALAPPDATA", "APPDATA", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432")
_SCAN_ENV_DIRS = ("LOCALAPPDATA", "APPDATA")
_SCAN_USER_SUBDIRS = ("Desktop", "Downloads", "Documents")
_SCAN_MAX_DEPTH = 3
_SCAN_MAX_DIRS = 4000
# Folder names never descended into while scanning.
_SCAN_SKIP = {"node_modules", "__pycache__", "windows", "temp", "tmp", "package cache", "microsoft", "packages"}


class ModService:
    @staticmethod
    def get_categories() -> List[Dict[str, str]]:
        """Ordered category definitions; display names come from ``name_key``."""
        return categories.get_categories()

    @staticmethod
    def set_mod_categories(mod_name: str, cats: Any) -> Dict[str, Any]:
        """Stores a user override for a mod. Pass None/[] to reset to the manifest value."""
        from patch import manifest_utils

        mod_path = os.path.join(base.mods_dir, mod_name)
        cfg = manifest_utils.get_mod(mod_path) if os.path.isdir(mod_path) else {}
        categories.set_override(mod_name, cats if isinstance(cats, (list, tuple)) else None)
        resolved, source = categories.resolve(mod_name, cfg, mod_path=mod_path)
        return {"name": mod_name, **categories.describe(resolved, source)}

    @staticmethod
    def get_mod_preview(mod_path: str) -> str | None:
        if not os.path.isdir(mod_path):
            return None
        for filename in os.listdir(mod_path):
            if filename.lower() in (
                "preview.jpg",
                "preview.jpeg",
                "preview.png",
                "preview.webp",
                "preview.gif",
            ):
                p_path = os.path.join(mod_path, filename)
                ext = filename.lower().rsplit(".", 1)[-1]
                mime_type = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
                with open(p_path, "rb") as img_file:
                    encoded = base64.b64encode(img_file.read()).decode("utf-8")
                    return f"data:{mime_type};base64,{encoded}"
        return None

    def get_mods(self) -> List[Dict[str, Any]]:
        mods_shared.scan_mods()
        import conditions
        from patch import manifest_utils

        if not conditions.workshop_installed:
            conditions.disable_workshop_mods()

        mod_list = mods_shared.visually_available_mods
        overrides = categories.read_overrides()
        mods_data = []
        for mod in mod_list:
            mod_path = os.path.join(base.mods_dir, mod)
            always = False
            untickable = False
            display_name = mod
            cfg: Dict[str, Any] = {}
            if os.path.isdir(mod_path):
                cfg = manifest_utils.get_mod(mod_path)
                always = bool(cfg.get("always", False))
                if isinstance(cfg, dict) and cfg.get("name"):
                    display_name = str(cfg["name"])
                if not conditions.workshop_installed and conditions.is_workshop_required_mod(mod_path, cfg):
                    untickable = True
            preview = self.get_mod_preview(mod_path)
            resolved, source = categories.resolve(mod, cfg, overrides, mod_path)
            mods_data.append(
                {
                    "name": mod,
                    "display_name": display_name,
                    "enabled": not untickable and (always or mods_shared.get_state(mod)),
                    "always": always,
                    "untickable": untickable,
                    # Mods bundled with Minify itself; "Clear all" never deletes them.
                    "builtin": bool(cfg.get("builtin", False)),
                    "preview": preview,
                    **categories.describe(resolved, source),
                }
            )
        return mods_data

    @staticmethod
    def _build_directory_tree(dir_path: str) -> Dict[str, Any]:
        dir_name = os.path.basename(dir_path)

        def _scan(current_path: str, rel_path: str) -> Dict[str, Any]:
            children = []
            entries = sorted(
                os.listdir(current_path),
                key=lambda x: (not os.path.isdir(os.path.join(current_path, x)), x.lower()),
            )
            for entry in entries:
                if entry.startswith((".", "_")) or entry == "__pycache__":
                    continue
                full_entry_path = os.path.join(current_path, entry)
                entry_rel = os.path.join(rel_path, entry).replace("\\", "/") if rel_path else entry
                if os.path.isdir(full_entry_path):
                    children.append(_scan(full_entry_path, entry_rel))
                else:
                    children.append(
                        {
                            "name": entry,
                            "type": "file",
                            "path": entry_rel,
                            "size": os.path.getsize(full_entry_path),
                        }
                    )
            return {
                "name": os.path.basename(current_path) if rel_path else dir_name,
                "type": "directory",
                "path": rel_path,
                "children": children,
            }

        return _scan(dir_path, "")

    @staticmethod
    def _count_tree_files(node: Dict[str, Any]) -> int:
        if node.get("type") == "file":
            return 1
        return sum(ModService._count_tree_files(child) for child in node.get("children", []))

    @staticmethod
    def _build_vpk_tree(mod_name: str, vpk_path: str) -> Dict[str, Any]:
        root: Dict[str, Any] = {
            "name": mod_name,
            "type": "directory",
            "path": "",
            "children": [],
        }
        pak = vpk.open(vpk_path)
        for path_str in sorted(pak):
            parts = path_str.replace("\\", "/").strip("/").split("/")
            curr = root
            curr_path = ""
            for i, part in enumerate(parts):
                curr_path = f"{curr_path}/{part}" if curr_path else part
                is_file = i == len(parts) - 1
                found = None
                for child in curr["children"]:
                    if child["name"] == part and child["type"] == ("file" if is_file else "directory"):
                        found = child
                        break
                if not found:
                    found = {
                        "name": part,
                        "type": "file" if is_file else "directory",
                        "path": curr_path,
                    }
                    if not is_file:
                        found["children"] = []
                    curr["children"].append(found)
                curr = found

        def _sort(node: Dict[str, Any]) -> None:
            if "children" in node:
                node["children"].sort(key=lambda x: (0 if x["type"] == "directory" else 1, x["name"].lower()))
                for c in node["children"]:
                    _sort(c)

        _sort(root)
        return root

    @staticmethod
    def _format_json(raw_text: str) -> str:
        trimmed = raw_text.strip()
        if "\n" in trimmed:
            return trimmed
        return json.dumps(json.loads(trimmed), indent=2)

    def get_mod_methods(self, mod_name: str, mod_path: str) -> List[Dict[str, Any]]:
        methods: List[Dict[str, Any]] = []

        if mod_name.endswith(".vpk") and os.path.isfile(mod_path):
            vpk_tree = self._build_vpk_tree(mod_name, mod_path)
            count = self._count_tree_files(vpk_tree)
            methods.append(
                {
                    "name": mod_name,
                    "type": "tree",
                    "tree": vpk_tree,
                    "badge": f"{count} file" if count == 1 else f"{count} files",
                }
            )
            return methods

        if not os.path.isdir(mod_path):
            return methods

        # 1. files directory
        files_dir = os.path.join(mod_path, "files")
        if os.path.isdir(files_dir):
            tree = self._build_directory_tree(files_dir)
            count = self._count_tree_files(tree)
            methods.append(
                {
                    "name": "files",
                    "type": "tree",
                    "tree": tree,
                    "badge": f"{count} file" if count == 1 else f"{count} files",
                }
            )

        # 2. files_uncompiled directory
        files_uncompiled_dir = os.path.join(mod_path, "files_uncompiled")
        if os.path.isdir(files_uncompiled_dir):
            tree = self._build_directory_tree(files_uncompiled_dir)
            count = self._count_tree_files(tree)
            methods.append(
                {
                    "name": "files_uncompiled",
                    "type": "tree",
                    "tree": tree,
                    "badge": f"{count} file" if count == 1 else f"{count} files",
                }
            )

        # 3. blacklist.txt
        blacklist_path = os.path.join(mod_path, "blacklist.txt")
        if os.path.isfile(blacklist_path):
            with utils.open_utf8(blacklist_path) as f:
                bl_content = f.read()
            lines = bl_content.splitlines()
            methods.append(
                {
                    "name": "blacklist.txt",
                    "type": "blacklist",
                    "content": bl_content,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 4. xml.json
        xml_path = os.path.join(mod_path, "xml.json")
        if os.path.isfile(xml_path):
            with utils.open_utf8(xml_path) as f:
                raw_xml = f.read()
            fmt_xml = self._format_json(raw_xml)
            lines = fmt_xml.splitlines()
            methods.append(
                {
                    "name": "xml.json",
                    "type": "json",
                    "content": fmt_xml,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 5. replacer.json
        replacer_path = os.path.join(mod_path, "replacer.json")
        if os.path.isfile(replacer_path):
            with utils.open_utf8(replacer_path) as f:
                raw_replacer = f.read()
            fmt_replacer = self._format_json(raw_replacer)
            lines = fmt_replacer.splitlines()
            methods.append(
                {
                    "name": "replacer.json",
                    "type": "json",
                    "content": fmt_replacer,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 6. styling.css
        styling_path = os.path.join(mod_path, "styling.css")
        if os.path.isfile(styling_path):
            with utils.open_utf8(styling_path) as f:
                css_content = f.read()
            lines = css_content.splitlines()
            methods.append(
                {
                    "name": "styling.css",
                    "type": "css",
                    "content": css_content,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 7. Python scripts
        script_priority = [
            "script_initial.py",
            "script.py",
            "script_after_decompile.py",
            "script_after_recompile.py",
            "script_after_patch.py",
            "script_prelaunch.py",
            "script_uninstall.py",
            "script_utility.py",
        ]
        script_files = [
            f
            for f in os.listdir(mod_path)
            if f.startswith("script") and f.endswith(".py") and os.path.isfile(os.path.join(mod_path, f))
        ]
        script_files.sort(key=lambda x: (script_priority.index(x) if x in script_priority else 999, x.lower()))
        for s_file in script_files:
            s_path = os.path.join(mod_path, s_file)
            with utils.open_utf8(s_path) as f:
                py_content = f.read()
            lines = py_content.splitlines()
            methods.append(
                {
                    "name": s_file,
                    "type": "python",
                    "content": py_content,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 8. manifest.json
        manifest_path = os.path.join(mod_path, "manifest.json")
        if os.path.isfile(manifest_path):
            with utils.open_utf8(manifest_path) as f:
                raw_manifest = f.read()
            fmt_manifest = self._format_json(raw_manifest)
            lines = fmt_manifest.splitlines()
            methods.append(
                {
                    "name": "manifest.json",
                    "type": "json",
                    "content": fmt_manifest,
                    "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                }
            )

        # 9. Other custom files
        known_files = {
            "notes.md",
            "preview.jpg",
            "preview.jpeg",
            "preview.png",
            "preview.webp",
            "preview.gif",
            "blacklist.txt",
            "xml.json",
            "replacer.json",
            "styling.css",
            "manifest.json",
            "files",
            "files_uncompiled",
            "__pycache__",
        }
        for item in sorted(os.listdir(mod_path), key=str.lower):
            if item.lower() in known_files or item.startswith(("script", ".", "_")):
                continue
            item_path = os.path.join(mod_path, item)
            if os.path.isfile(item_path):
                ext = item.lower().rsplit(".", 1)[-1] if "." in item else ""
                type_str = "text"
                if ext == "json":
                    type_str = "json"
                elif ext in ("xml", "vxml"):
                    type_str = "xml"
                elif ext == "css":
                    type_str = "css"
                elif ext == "py":
                    type_str = "python"
                with utils.open_utf8(item_path) as f:
                    other_content = f.read()
                lines = other_content.splitlines()
                methods.append(
                    {
                        "name": item,
                        "type": type_str,
                        "content": other_content,
                        "badge": f"{len(lines)} line" if len(lines) == 1 else f"{len(lines)} lines",
                    }
                )

        return methods

    def get_mod_details(self, mod_name: str, lang: str | None = None) -> Dict[str, Any]:
        if not lang:
            lang = config.get("locale") or "EN"
        mod_path = os.path.join(base.mods_dir, mod_name)
        methods = self.get_mod_methods(mod_name, mod_path)

        display_name = mod_name
        cfg: Dict[str, Any] = {}
        if os.path.isdir(mod_path):
            from patch import manifest_utils

            cfg = manifest_utils.get_mod(mod_path)
            if isinstance(cfg, dict) and cfg.get("name"):
                display_name = str(cfg["name"])

        category_info = categories.describe(*categories.resolve(mod_name, cfg, mod_path=mod_path))

        if not os.path.isdir(mod_path):
            return {
                "name": mod_name,
                "display_name": display_name,
                "notes": None,
                "preview": None,
                "has_notes": False,
                "has_preview": False,
                "methods": methods,
                **category_info,
            }

        notes_path = os.path.join(mod_path, "notes.md")
        notes_content = None
        if os.path.exists(notes_path):
            with utils.open_utf8(notes_path) as f:
                raw_notes = f.read()
            notes_content = localization.parse_notes_for_locale(raw_notes, lang)

        preview_data_url = self.get_mod_preview(mod_path)

        return {
            "name": mod_name,
            "display_name": display_name,
            "notes": notes_content,
            "preview": preview_data_url,
            "has_notes": bool(notes_content),
            "has_preview": bool(preview_data_url),
            "methods": methods,
            **category_info,
        }

    def set_mods(self, data: Dict[str, bool]) -> bool:
        import conditions
        from patch import manifest_utils

        for mod_name, enabled in data.items():
            mod_path = os.path.join(base.mods_dir, mod_name)
            if os.path.isdir(mod_path):
                cfg = manifest_utils.get_mod(mod_path)
                if cfg.get("always", False):
                    continue
                if not conditions.workshop_installed and conditions.is_workshop_required_mod(mod_path, cfg):
                    continue
            mods_shared.set_state(mod_name, bool(enabled))
        return True

    @staticmethod
    def _registry_install_locations() -> List[str]:
        """Install folders the regular Minify installer (Inno Setup) registered for uninstalling."""
        locations: List[str] = []
        if os.name != "nt":
            return locations
        try:
            import winreg
        except ImportError:
            return locations
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\Uninstall") as key:
                    index = 0
                    while True:
                        try:
                            sub_name = winreg.EnumKey(key, index)
                        except OSError:
                            break
                        index += 1
                        if "minify" not in sub_name.lower():
                            continue
                        try:
                            with winreg.OpenKey(key, sub_name) as sub:
                                for value_name in ("InstallLocation", "Inno Setup: App Path"):
                                    try:
                                        value, _ = winreg.QueryValueEx(sub, value_name)
                                    except OSError:
                                        continue
                                    if value:
                                        locations.append(str(value))
                        except OSError:
                            continue
            except OSError:
                continue
        return locations

    @staticmethod
    def regular_install_dirs() -> List[str]:
        """Known and likely folders of a regular Minify install, most likely first."""
        dirs: List[str] = []

        def add(path: Optional[str]) -> None:
            if path and path not in dirs:
                dirs.append(path)

        for location in ModService._registry_install_locations():
            add(location)
        for env in _INSTALL_ENV_DIRS:
            value = os.environ.get(env)
            if value:
                add(os.path.join(value, REGULAR_MINIFY_DIR_NAME))
                add(os.path.join(value, "Programs", REGULAR_MINIFY_DIR_NAME))
        profile = os.environ.get("USERPROFILE")
        if profile:
            for sub in _SCAN_USER_SUBDIRS:
                add(os.path.join(profile, sub, REGULAR_MINIFY_DIR_NAME))
        return dirs

    @staticmethod
    def scan_roots() -> List[str]:
        """Folders searched recursively for an install in a non-standard place (portable zip etc.)."""
        roots: List[str] = []
        for env in _SCAN_ENV_DIRS:
            value = os.environ.get(env)
            if value and os.path.isdir(value):
                roots.append(value)
        profile = os.environ.get("USERPROFILE")
        if profile:
            for sub in _SCAN_USER_SUBDIRS:
                path = os.path.join(profile, sub)
                if os.path.isdir(path):
                    roots.append(path)
        return roots

    @staticmethod
    def _install_candidates(folder: str) -> List[str]:
        return [os.path.join(folder, "config", "mods.json"), os.path.join(folder, "Minify", "config", "mods.json")]

    @staticmethod
    def _find_install_below(root: str, max_depth: int = _SCAN_MAX_DEPTH) -> Optional[str]:
        """
        Depth-first search for a folder whose name contains 'minify' and that holds
        ``config/mods.json``. Only directories are listed, so the walk stays cheap.
        """
        visited = 0
        stack = [(root, 0)]
        while stack:
            path, depth = stack.pop()
            visited += 1
            if visited > _SCAN_MAX_DIRS:
                return None
            try:
                with os.scandir(path) as entries:
                    children = [entry for entry in entries if entry.is_dir(follow_symlinks=False)]
            except OSError:
                continue
            for entry in children:
                name = entry.name
                if name.startswith((".", "$")) or name.lower() in _SCAN_SKIP:
                    continue
                if "minify" in name.lower():
                    for candidate in ModService._install_candidates(entry.path):
                        if os.path.isfile(candidate):
                            return candidate
                if depth + 1 < max_depth:
                    stack.append((entry.path, depth + 1))
        return None

    @staticmethod
    def find_selection_file(folder: Optional[str]) -> Optional[str]:
        """
        ``config/mods.json`` of a regular Minify install. With a folder: the install folder (with
        or without a ``Minify`` sub folder), its ``config`` folder, the ``mods.json`` file itself
        (surrounding quotes are tolerated) or any folder above such an install. Without: the
        registry entry and standard folders first, then a recursive search of the user folders.
        """
        if not folder:
            for root in ModService.regular_install_dirs():
                for candidate in ModService._install_candidates(root):
                    if os.path.isfile(candidate):
                        return candidate
            for root in ModService.scan_roots():
                found = ModService._find_install_below(root)
                if found:
                    return found
            return None

        folder = folder.strip().strip('"').strip()
        if os.path.isfile(folder):
            return folder if os.path.basename(folder).lower() == "mods.json" else None
        for candidate in [*ModService._install_candidates(folder), os.path.join(folder, "mods.json")]:
            if os.path.isfile(candidate):
                return candidate
        return ModService._find_install_below(folder, max_depth=_SCAN_MAX_DEPTH + 1)

    @staticmethod
    def _read_selection(path: str) -> Optional[Dict[str, bool]]:
        """``{mod folder name: enabled}`` from a regular Minify install; None when the file is unusable."""
        data = config.read_json_file(path)
        if not isinstance(data, dict):
            return None
        if not data:
            # read_json_file swallows parse errors: tell a broken file apart from an empty one
            try:
                with open(path, encoding="utf-8", errors="replace") as file:
                    raw = file.read().strip()
            except OSError:
                raw = ""
            if raw not in ("", "{}"):
                return None
        return {
            str(name): bool(value)
            for name, value in data.items()
            if isinstance(name, str) and not mods_shared.is_system_mod(name)
        }

    @staticmethod
    def _copy_mod(source_mods_dir: str, name: str) -> bool:
        """Copies one mod (folder or ``.vpk`` file) from the regular Minify mods folder into ours."""
        source = os.path.join(source_mods_dir, name)
        destination = os.path.join(base.mods_dir, name)
        if not os.path.exists(source) or os.path.exists(destination):
            return False
        try:
            fs.create_dirs(base.mods_dir)
            if os.path.isdir(source):
                shutil.copytree(source, destination)
            else:
                shutil.copy2(source, destination)
        except (OSError, shutil.Error):
            fs.remove_path(destination)
            return False
        return True

    @staticmethod
    def import_selection(folder: Optional[str] = None) -> Dict[str, Any]:
        """
        Carries a regular Minify install over to this one. ``config/mods.json`` of that install
        (``{mod folder name: enabled}``) is mirrored onto the mods installed here: enabled there ->
        enabled here, disabled there -> disabled here. Every mod that is enabled there but missing
        here is copied over from that install's ``mods`` folder. Mods that stay missing are only
        reported, nothing is deleted. System (``#``) mods are ignored. ``folder`` may be None to
        use the standard install locations.
        """
        result: Dict[str, Any] = {
            "status": "ok",
            "source": None,
            "searched": [],
            "matched": 0,
            "enabled": [],
            "disabled": [],
            "copied": [],
            "unmatched": [],
            "failed": [],
        }
        source = ModService.find_selection_file(folder)
        if source is None:
            result["status"] = "not_found"
            result["searched"] = (
                [folder.strip().strip('"')]
                if folder
                else [
                    path for path in ModService.regular_install_dirs() + ModService.scan_roots() if os.path.isdir(path)
                ]
            )
            return result
        selection = ModService._read_selection(source)
        if selection is None:
            result.update(status="invalid", source=source)
            return result

        mods_shared.scan_mods()
        installed = {mod for mod in mods_shared.mods_alphabetical if not mods_shared.is_system_mod(mod)}
        matched = {name: enabled for name, enabled in selection.items() if name in installed}
        source_mods_dir = os.path.join(os.path.dirname(os.path.dirname(source)), "mods")

        copied: List[str] = []
        failed: List[str] = []
        unmatched: List[str] = []
        for name, enabled in selection.items():
            if name in installed:
                continue
            if not enabled:
                unmatched.append(name)
            elif ModService._copy_mod(source_mods_dir, name):
                copied.append(name)
            elif os.path.exists(os.path.join(source_mods_dir, name)):
                failed.append(name)
            else:
                unmatched.append(name)

        states = dict(matched)
        states.update({name: True for name in copied})
        if states:
            mods_shared.scan_mods()
            ModService().set_mods(states)

        result.update(
            source=source,
            matched=len(matched),
            enabled=sorted(name for name, enabled in matched.items() if enabled),
            disabled=sorted(name for name, enabled in matched.items() if not enabled),
            copied=sorted(copied),
            unmatched=sorted(unmatched),
            failed=sorted(failed),
        )
        return result

    @staticmethod
    def current_selection() -> Dict[str, bool]:
        """``{mod folder name: enabled}`` of every installed mod — the ``config/mods.json`` format regular Minify reads."""
        mods_shared.scan_mods()
        states = config.read_json_file(base.mods_config_dir)
        return {
            name: bool(states.get(name, False))
            for name in mods_shared.mods_alphabetical
            if not mods_shared.is_system_mod(name)
        }

    @staticmethod
    def export_target(folder: Optional[str]) -> Optional[str]:
        """The file ``export_selection`` writes for a typed path: a ``.json`` file as is, anything else gets ``mods.json`` inside."""
        if not folder:
            return None
        path = folder.strip().strip('"')
        if path.lower().endswith(".json"):
            return os.path.abspath(path)
        return os.path.abspath(os.path.join(path, "mods.json"))

    @staticmethod
    def export_selection(folder: Optional[str] = None) -> Dict[str, Any]:
        """
        Saves the current checkboxes as ``mods.json`` — the file a regular Minify install reads its selection
        from (``Dota2-Minify\\config\\mods.json``) — so that install can be given the same selection.
        ``folder`` is the file to write or a folder to create it in; None means the user picked no location
        (``Api.export_mod_selection`` asks when no path is typed). Nothing is read from the other install.
        """
        result: Dict[str, Any] = {"status": "ok", "target": None, "located": None, "exported": 0, "enabled": 0}
        target = ModService.export_target(folder)
        if target is None:
            result["status"] = "cancelled"
            return result
        selection = ModService.current_selection()
        try:
            fs.create_dirs(os.path.dirname(target))
            with open(target, "w", encoding="utf-8") as file:
                json.dump(dict(sorted(selection.items())), file, indent=2, ensure_ascii=False)
        except OSError as error:
            result.update(status="failed", target=target, error=str(error))
            return result
        result.update(target=target, exported=len(selection), enabled=sum(selection.values()))
        return result

    @staticmethod
    def clear_mods() -> Dict[str, Any]:
        """
        Deletes every mod the user added to the mods folder, i.e. everything visible in the UI whose
        manifest.json has no ``"builtin": true`` marker (mods bundled with Minify). System (``#``)
        and hidden folders are never touched. Checkbox states of the deleted mods are dropped too.
        """
        from patch import manifest_utils

        mods_shared.scan_mods()
        removed: List[str] = []
        skipped: List[str] = []
        failed: List[str] = []
        states = config.read_json_file(base.mods_config_dir)

        for mod in mods_shared.visually_available_mods:
            mod_path = os.path.join(base.mods_dir, mod)
            if mods_shared.is_system_mod(mod) or mods_shared.is_ignored_folder(mod):
                continue
            cfg = manifest_utils.get_mod(mod_path) if os.path.isdir(mod_path) else {}
            if cfg.get("builtin", False):
                skipped.append(mod)
                continue

            fs.remove_path(mod_path)
            if os.path.exists(mod_path):
                failed.append(mod)
                continue
            removed.append(mod)
            states.pop(mod, None)

        if removed:
            config.write_json_file(base.mods_config_dir, dict(sorted(states.items())))
        mods_shared.scan_mods()
        return {"removed": removed, "skipped": skipped, "failed": failed}
