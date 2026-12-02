from typing import Any, Dict, List, Optional

from core import profiles
from ui.services.mod_service import ModService


class ProfileService:
    """Bridges the profiles store with the mods grid.

    Profiles store which mods are enabled; applying one goes through
    ``ModService.set_mods`` so the same rules as the UI checkboxes apply
    (``always`` and workshop-locked mods are never forced on).
    """

    def __init__(self, mod_service: Optional[ModService] = None) -> None:
        self.mod_service = mod_service or ModService()

    def _installed_mods(self) -> List[str]:
        from core import mods_shared

        mods_shared.scan_mods()
        return list(mods_shared.mods_alphabetical)

    def get_profiles(self) -> Dict[str, Any]:
        installed = self._installed_mods()
        entries = []
        for profile in profiles.list_profiles():
            entry = dict(profile)
            entry["mods"] = profiles.merge_selection(profile["mods"], installed)
            entry["missing"] = profiles.missing_mods(profile["mods"], installed)
            entries.append(entry)
        return {"active": profiles.get_active_id(), "profiles": entries}

    def save_profile(self, name: str = "", profile_id: Optional[str] = None) -> Dict[str, Any]:
        """Stores the current selection as a new profile or updates an existing one."""
        installed = self._installed_mods()
        selection = profiles.read_current_selection(installed)

        if profile_id:
            profile = profiles.update_profile(profile_id, mods=selection, name=name or None)
            if profile is None:
                raise ValueError(f"Profile not found: {profile_id}")
        else:
            profile = profiles.create_profile(name, selection)

        profiles.set_active(profile["id"])
        return self.get_profiles()

    def rename_profile(self, profile_id: str, name: str) -> Dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Profile name must not be empty")
        if profiles.update_profile(profile_id, name=name) is None:
            raise ValueError(f"Profile not found: {profile_id}")
        return self.get_profiles()

    def delete_profile(self, profile_id: str) -> Dict[str, Any]:
        if not profiles.delete_profile(profile_id):
            raise ValueError(f"Profile not found: {profile_id}")
        return self.get_profiles()

    def clear_profiles(self) -> Dict[str, Any]:
        profiles.clear()
        return self.get_profiles()

    def apply_profile(self, profile_id: str) -> Dict[str, Any]:
        profile = profiles.get_profile(profile_id)
        if profile is None:
            raise ValueError(f"Profile not found: {profile_id}")

        installed = self._installed_mods()
        selection = profiles.merge_selection(profile["mods"], installed)
        self.mod_service.set_mods(selection)
        profiles.set_active(profile_id)
        return self.get_profiles()
