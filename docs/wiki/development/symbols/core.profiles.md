# core.profiles

Named mod selection profiles.

A profile is a named snapshot of ``config/mods.json`` (which mods are enabled).
Applying a profile writes that snapshot back into ``config/mods.json`` - the
only file the patcher reads through ``mods_shared.get_state`` - so the patching
mechanism itself stays untouched. Per-mod settings (``modconf``) are not part of
a profile.

Storage: ``config/profiles.json``

    {
      "active": "<profile id>" | null,
      "profiles": {
        "<id>": {
          "name": "FPS",
          "created_at": 1760000000,
          "updated_at": 1760000000,
          "mods": {"Dark Terrain": true, "Remove Foliage": false}
        }
      }
    }

``active`` is the profile that was applied or saved last; it is only used by the
UI to show whether the current selection still matches it.

## `read()`

Returns the profiles store, tolerating a missing or malformed file.

<details open><summary>Source</summary>

```python
def read() -> Dict[str, Any]:
    """Returns the profiles store, tolerating a missing or malformed file."""
    data = config.read_json_file(base.profiles_file_dir)
    if not isinstance(data, dict):
        return {"active": None, "profiles": {}}

    profiles = data.get("profiles")
    if not isinstance(profiles, dict):
        profiles = {}

    active = data.get("active")
    if not isinstance(active, str) or active not in profiles:
        active = None

    return {"active": active, "profiles": profiles}
```

</details>

## `write(data)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def write(data: Dict[str, Any]) -> None:
    os.makedirs(base.config_dir, exist_ok=True)
    config.write_json_file(base.profiles_file_dir, data)
```

</details>

## `list_profiles()`

All profiles sorted by name, each entry including its ``id``.

<details open><summary>Source</summary>

```python
def list_profiles() -> List[Dict[str, Any]]:
    """All profiles sorted by name, each entry including its ``id``."""
    store = read()
    result = []
    for profile_id, entry in store["profiles"].items():
        profile = _normalize_profile(entry)
        if profile is not None:
            profile["id"] = profile_id
            result.append(profile)
    result.sort(key=lambda profile: (profile["name"].casefold(), profile["created_at"], profile["id"]))
    return result
```

</details>

## `get_profile(profile_id)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def get_profile(profile_id: str) -> Optional[Dict[str, Any]]:
    if not isinstance(profile_id, str):
        return None
    profile = _normalize_profile(read()["profiles"].get(profile_id))
    if profile is not None:
        profile["id"] = profile_id
    return profile
```

</details>

## `get_active_id()`

*No documentation available.*

<details open><summary>Source</summary>

```python
def get_active_id() -> Optional[str]:
    return read()["active"]
```

</details>

## `set_active(profile_id)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def set_active(profile_id: Optional[str]) -> None:
    store = read()
    store["active"] = profile_id if profile_id in store["profiles"] else None
    write(store)
```

</details>

## `create_profile(name, mods)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def create_profile(name: str, mods: Dict[str, bool]) -> Dict[str, Any]:
    name = (name or "").strip()
    now = int(time.time())
    profile_id = uuid.uuid4().hex[:12]
    store = read()
    store["profiles"][profile_id] = {
        "name": name,
        "created_at": now,
        "updated_at": now,
        "mods": {str(mod): bool(enabled) for mod, enabled in mods.items()},
    }
    write(store)
    profile = get_profile(profile_id)
    assert profile is not None
    return profile
```

</details>

## `update_profile(profile_id, mods, name)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def update_profile(
    profile_id: str,
    mods: Optional[Dict[str, bool]] = None,
    name: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    store = read()
    profile = _normalize_profile(store["profiles"].get(profile_id))
    if profile is None:
        return None

    if isinstance(name, str) and name.strip():
        profile["name"] = name.strip()
    if mods is not None:
        profile["mods"] = {str(mod): bool(enabled) for mod, enabled in mods.items()}
    profile["updated_at"] = int(time.time())

    store["profiles"][profile_id] = profile
    write(store)
    profile["id"] = profile_id
    return profile
```

</details>

## `delete_profile(profile_id)`

*No documentation available.*

<details open><summary>Source</summary>

```python
def delete_profile(profile_id: str) -> bool:
    store = read()
    if profile_id not in store["profiles"]:
        return False
    store["profiles"].pop(profile_id, None)
    if store["active"] == profile_id:
        store["active"] = None
    write(store)
    return True
```

</details>

## `read_current_selection(installed)`

Snapshot of ``config/mods.json`` limited to the currently installed mods.

<details open><summary>Source</summary>

```python
def read_current_selection(installed: List[str]) -> Dict[str, bool]:
    """Snapshot of ``config/mods.json`` limited to the currently installed mods."""
    states = config.read_json_file(base.mods_config_dir)
    if not isinstance(states, dict):
        states = {}
    return {mod: bool(states.get(mod, False)) for mod in installed}
```

</details>

## `merge_selection(profile_mods, installed)`

Profile entries restricted to installed mods, in profile order.

<details open><summary>Source</summary>

```python
def merge_selection(profile_mods: Dict[str, bool], installed: List[str]) -> Dict[str, bool]:
    """Profile entries restricted to installed mods, in profile order."""
    installed_set = set(installed)
    return {mod: bool(enabled) for mod, enabled in profile_mods.items() if mod in installed_set}
```

</details>

## `missing_mods(profile_mods, installed)`

Profile entries whose mods are no longer installed.

<details open><summary>Source</summary>

```python
def missing_mods(profile_mods: Dict[str, bool], installed: List[str]) -> List[str]:
    """Profile entries whose mods are no longer installed."""
    installed_set = set(installed)
    return sorted(mod for mod in profile_mods if mod not in installed_set)
```

</details>
