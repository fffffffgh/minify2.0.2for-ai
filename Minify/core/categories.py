"""Mod categories for the UI.

Categories describe which kind of game resources a mod changes and are used only
to filter the mods grid. They are an application-level concept and have nothing
to do with the patcher. Do not confuse them with the legacy ``category`` manifest
key, which marks mutually exclusive mods (conflict groups, see
``mods_shared.CATEGORY_CONFLICTS``) and is also used by the D2PFX plugin.

Resolution order for a mod (first match wins):

1. User override stored in ``config/mod_categories.json`` (keyed by mod folder
   name, so it survives mod updates that rewrite ``manifest.json``).
2. ``categories`` in the mod's ``manifest.json``. It is an ordered list: the
   first entry is the primary category used for filtering, the rest are tags.
3. The default category (``other``) when nothing is declared.
"""

import os
from typing import Any, Dict, List, Optional, Tuple

from core import base, config

# Ordered exactly as they should appear in the UI. Names are resolved through
# the localization dictionaries using ``name_key``.
CATEGORIES: List[Dict[str, str]] = [
    {"id": "heroes", "name_key": "category_heroes"},
    {"id": "creeps_radiant", "name_key": "category_creeps_radiant"},
    {"id": "creeps_dire", "name_key": "category_creeps_dire"},
    {"id": "wards", "name_key": "category_wards"},
    {"id": "roshan", "name_key": "category_roshan"},
    {"id": "environment", "name_key": "category_environment"},
    {"id": "effects", "name_key": "category_effects"},
    {"id": "sounds", "name_key": "category_sounds"},
    {"id": "interface", "name_key": "category_interface"},
    {"id": "items_buildings", "name_key": "category_items_buildings"},
    {"id": "other", "name_key": "category_other"},
]

CATEGORY_IDS = tuple(category["id"] for category in CATEGORIES)
DEFAULT_CATEGORY = "other"

SOURCE_OVERRIDE = "override"
SOURCE_MANIFEST = "manifest"
SOURCE_DEFAULT = "default"


def get_categories() -> List[Dict[str, str]]:
    """Returns the ordered category definitions (copies, safe to mutate)."""
    return [dict(category) for category in CATEGORIES]


def normalize(value: Any) -> List[str]:
    """Turns a manifest/override value into an ordered list of known category ids.

    Accepts a single id or a list. Unknown ids, non-strings and duplicates are
    dropped, matching is case-insensitive and the original order is kept.
    """
    if value is None:
        return []
    if isinstance(value, str):
        raw_items = [value]
    elif isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    else:
        return []

    result: List[str] = []
    for item in raw_items:
        if not isinstance(item, str):
            continue
        category_id = item.strip().lower()
        if category_id in CATEGORY_IDS and category_id not in result:
            result.append(category_id)
    return result


def primary(categories: List[str]) -> str:
    """The category a mod is filtered by."""
    return categories[0] if categories else DEFAULT_CATEGORY


def tags(categories: List[str]) -> List[str]:
    """Additional categories a mod also fits."""
    return list(categories[1:])


def read_overrides() -> Dict[str, List[str]]:
    data = config.read_json_file(base.mod_categories_file_dir)
    if not isinstance(data, dict):
        return {}

    overrides: Dict[str, List[str]] = {}
    for mod_name, value in data.items():
        if not isinstance(mod_name, str):
            continue
        normalized = normalize(value)
        if normalized:
            overrides[mod_name] = normalized
    return overrides


def write_overrides(overrides: Dict[str, List[str]]) -> None:
    os.makedirs(base.config_dir, exist_ok=True)
    config.write_json_file(base.mod_categories_file_dir, dict(sorted(overrides.items())))


def get_override(mod_name: str) -> Optional[List[str]]:
    overrides = read_overrides()
    return overrides.get(mod_name)


def set_override(mod_name: str, categories: Optional[List[str]]) -> List[str]:
    """Stores a user override for a mod. An empty/None value removes the override."""
    overrides = read_overrides()
    normalized = normalize(categories)
    if normalized:
        overrides[mod_name] = normalized
    else:
        overrides.pop(mod_name, None)
    write_overrides(overrides)
    return overrides.get(mod_name, [])


def resolve(
    mod_name: str,
    cfg: Optional[Dict[str, Any]],
    overrides: Optional[Dict[str, List[str]]] = None,
) -> Tuple[List[str], str]:
    """Resolves the categories of a mod and where they came from.

    ``overrides`` may be passed to avoid re-reading the override file per mod.
    """
    if overrides is None:
        overrides = read_overrides()

    override = overrides.get(mod_name)
    if override is not None:
        return list(override), SOURCE_OVERRIDE

    declared = normalize(cfg.get("categories")) if isinstance(cfg, dict) else []
    if declared:
        return declared, SOURCE_MANIFEST

    return [DEFAULT_CATEGORY], SOURCE_DEFAULT


def describe(categories: List[str], source: str) -> Dict[str, Any]:
    """Shape used by the UI API for a single mod."""
    return {"categories": list(categories), "category_source": source}
