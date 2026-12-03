# core.categories

Mod categories for the UI.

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
3. A category detected from the game resource paths the mod changes (see
   ``detect``: currently hero mods). Nothing is written for this, so a later
   manifest or override still wins.
4. The default category (``other``) when nothing is declared or detected.

## `get_categories()`

Returns the ordered category definitions (copies, safe to mutate).

<details open><summary>Source</summary>

```python
def get_categories() -> List[Dict[str, str]]:
    """Returns the ordered category definitions (copies, safe to mutate)."""
    return [dict(category) for category in CATEGORIES]
```

</details>

## `normalize(value)`

Turns a manifest/override value into an ordered list of known category ids.

Accepts a single id or a list. Unknown ids, non-strings and duplicates are
dropped, matching is case-insensitive and the original order is kept.

<details open><summary>Source</summary>

```python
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
```

</details>

## `primary(categories)`

The category a mod is filtered by.

<details open><summary>Source</summary>

```python
def primary(categories: List[str]) -> str:
    """The category a mod is filtered by."""
    return categories[0] if categories else DEFAULT_CATEGORY
```

</details>

## `tags(categories)`

Additional categories a mod also fits.

<details open><summary>Source</summary>

```python
def tags(categories: List[str]) -> List[str]:
    """Additional categories a mod also fits."""
    return list(categories[1:])
```

</details>

## `read_overrides()`

*No documentation available.*

<details open><summary>Source</summary>

```python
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
```

</details>

## `write_overrides(overrides)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def write_overrides(overrides: Dict[str, List[str]]) -> None:
    os.makedirs(base.config_dir, exist_ok=True)
    config.write_json_file(base.mod_categories_file_dir, dict(sorted(overrides.items())))
```

</details>

## `get_override(mod_name)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def get_override(mod_name: str) -> Optional[List[str]]:
    overrides = read_overrides()
    return overrides.get(mod_name)
```

</details>

## `set_override(mod_name, categories)`

Stores a user override for a mod. An empty/None value removes the override.

<details open><summary>Source</summary>

```python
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
```

</details>

## `detect(mod_path, cfg)`

Category ids guessed from the game resource paths a mod changes.

Used only when neither a user override nor ``categories`` in manifest.json exists.
A ``heroes`` path segment anywhere in ``files/``, ``files_uncompiled/``,
``blacklist.txt``, ``replacer.json`` or ``remap.json``, in the file index of a
``.vpk`` mod or of a ``.vpk`` archive inside the mod folder (D2PFX browser installs)
makes the mod a hero mod. Mods installed by the D2PFX browser also count as hero mods
when their manifest declares its ``heroes`` category. Returns an empty list when
nothing is recognised; never raises for a missing or unreadable mod.

<details open><summary>Source</summary>

```python
def detect(mod_path: Optional[str], cfg: Optional[Dict[str, Any]] = None) -> List[str]:
    """Category ids guessed from the game resource paths a mod changes.

    Used only when neither a user override nor ``categories`` in manifest.json exists.
    A ``heroes`` path segment anywhere in ``files/``, ``files_uncompiled/``,
    ``blacklist.txt``, ``replacer.json`` or ``remap.json``, in the file index of a
    ``.vpk`` mod or of a ``.vpk`` archive inside the mod folder (D2PFX browser installs)
    makes the mod a hero mod. Mods installed by the D2PFX browser also count as hero mods
    when their manifest declares its ``heroes`` category. Returns an empty list when
    nothing is recognised; never raises for a missing or unreadable mod.
    """
    if not mod_path or not os.path.exists(mod_path):
        return []
    for candidate in _resource_paths(mod_path):
        if _HERO_SEGMENT.search(candidate.replace("\\", "/").lower()):
            return ["heroes"]
    if isinstance(cfg, dict) and cfg.get("browser") == "d2pfx":
        if str(cfg.get("category", "")).strip().lower() == "heroes":
            return ["heroes"]
    return []
```

</details>

## `resolve(mod_name, cfg, overrides, mod_path)`

Resolves the categories of a mod and where they came from.

``overrides`` may be passed to avoid re-reading the override file per mod.
``mod_path`` enables content based detection (see ``detect``) for mods that
declare nothing; without it the default category is used.

<details open><summary>Source</summary>

```python
def resolve(
    mod_name: str,
    cfg: Optional[Dict[str, Any]],
    overrides: Optional[Dict[str, List[str]]] = None,
    mod_path: Optional[str] = None,
) -> Tuple[List[str], str]:
    """Resolves the categories of a mod and where they came from.

    ``overrides`` may be passed to avoid re-reading the override file per mod.
    ``mod_path`` enables content based detection (see ``detect``) for mods that
    declare nothing; without it the default category is used.
    """
    if overrides is None:
        overrides = read_overrides()

    override = overrides.get(mod_name)
    if override is not None:
        return list(override), SOURCE_OVERRIDE

    declared = normalize(cfg.get("categories")) if isinstance(cfg, dict) else []
    if declared:
        return declared, SOURCE_MANIFEST

    detected = detect(mod_path, cfg)
    if detected:
        return detected, SOURCE_AUTO

    return [DEFAULT_CATEGORY], SOURCE_DEFAULT
```

</details>

## `describe(categories, source)`

Shape used by the UI API for a single mod.

<details open><summary>Source</summary>

```python
def describe(categories: List[str], source: str) -> Dict[str, Any]:
    """Shape used by the UI API for a single mod."""
    return {"categories": list(categories), "category_source": source}
```

</details>
