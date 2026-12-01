import json
import os
import posix

import jsonc
import pytest

from core import base, categories
from ui.services.mod_service import ModService

MINIFY_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Minify")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Isolated mods/ and config/ directories with real filesystem access."""
    mods_dir = tmp_path / "mods"
    cfg_dir = tmp_path / "config"
    mods_dir.mkdir()
    cfg_dir.mkdir()

    monkeypatch.setattr(base, "mods_dir", str(mods_dir))
    monkeypatch.setattr(base, "config_dir", str(cfg_dir))
    monkeypatch.setattr(base, "mods_config_dir", str(cfg_dir / "mods.json"))
    monkeypatch.setattr(base, "mod_categories_file_dir", str(cfg_dir / "mod_categories.json"))
    # conftest stubs os.listdir for base.mods_dir; use the real one inside the sandbox
    monkeypatch.setattr(os, "listdir", posix.listdir)
    return mods_dir, cfg_dir


def _make_mod(mods_dir, name, manifest=None):
    mod_dir = mods_dir / name
    mod_dir.mkdir()
    if manifest is not None:
        (mod_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return mod_dir


def test_category_definitions_are_ordered_and_unique():
    ids = [category["id"] for category in categories.get_categories()]
    assert ids == list(categories.CATEGORY_IDS)
    assert ids[0] == "heroes"
    assert ids[-1] == "other"
    assert len(ids) == len(set(ids))
    for category in categories.get_categories():
        assert category["name_key"] == f"category_{category['id']}"


@pytest.mark.parametrize("lang_file", ["en.json", "ru.json"])
def test_localizations_define_every_category_name(lang_file):
    with open(os.path.join(MINIFY_DIR, "locales", lang_file), encoding="utf-8") as f:
        data = jsonc.load(f)
    for category in categories.CATEGORIES:
        assert isinstance(data.get(category["name_key"]), str) and data[category["name_key"]]


def test_normalize_accepts_string_or_list_and_drops_unknown_values():
    assert categories.normalize(None) == []
    assert categories.normalize(42) == []
    assert categories.normalize({"id": "effects"}) == []
    assert categories.normalize("Effects") == ["effects"]
    assert categories.normalize(["effects", "Effects", "nope", 5, "sounds"]) == ["effects", "sounds"]
    assert categories.normalize(("sounds",)) == ["sounds"]


def test_primary_and_tags_follow_list_order():
    assert categories.primary([]) == "other"
    assert categories.primary(["effects", "sounds"]) == "effects"
    assert categories.tags(["effects", "sounds"]) == ["sounds"]
    assert categories.tags(["effects"]) == []


def test_resolve_prefers_manifest_over_default_and_ignores_legacy_category(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "mod_categories_file_dir", str(tmp_path / "missing.json"))

    assert categories.resolve("Mod", None) == (["other"], "default")
    assert categories.resolve("Mod", {}) == (["other"], "default")
    # the legacy key marks conflict groups and is not a UI category
    assert categories.resolve("Mod", {"category": "backgrounds"}) == (["other"], "default")
    assert categories.resolve("Mod", {"categories": "unknown"}) == (["other"], "default")
    assert categories.resolve("Mod", {"categories": "sounds"}) == (["sounds"], "manifest")
    assert categories.resolve("Mod", {"categories": ["effects", "sounds"]}) == (["effects", "sounds"], "manifest")


def test_override_takes_precedence_and_can_be_reset(sandbox):
    mods_dir, cfg_dir = sandbox
    _make_mod(mods_dir, "Tagged", {"categories": ["effects"]})
    manifest = {"categories": ["effects"]}

    assert categories.resolve("Tagged", manifest) == (["effects"], "manifest")

    assert categories.set_override("Tagged", ["interface", "bogus"]) == ["interface"]
    assert categories.get_override("Tagged") == ["interface"]
    assert categories.resolve("Tagged", manifest) == (["interface"], "override")
    # persisted on disk, keyed by mod folder name, so manifest rewrites don't lose it
    stored = json.loads((cfg_dir / "mod_categories.json").read_text(encoding="utf-8"))
    assert stored == {"Tagged": ["interface"]}

    assert categories.set_override("Tagged", None) == []
    assert categories.get_override("Tagged") is None
    assert categories.resolve("Tagged", manifest) == (["effects"], "manifest")


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("{not json", {}),
        ("[]", {}),
        ('{"A": "nonsense", "B": ["effects", "effects"], "C": []}', {"B": ["effects"]}),
    ],
)
def test_malformed_override_entries_are_ignored(tmp_path, monkeypatch, content, expected):
    override_file = tmp_path / "mod_categories.json"
    override_file.write_text(content, encoding="utf-8")
    monkeypatch.setattr(base, "mod_categories_file_dir", str(override_file))

    assert categories.read_overrides() == expected
    assert categories.resolve("Mod", {"categories": ["effects"]}) == (["effects"], "manifest")


def test_mod_service_reports_categories_and_source_per_mod(sandbox):
    mods_dir, _ = sandbox
    _make_mod(mods_dir, "Tagged Mod", {"categories": ["effects", "sounds"]})
    _make_mod(mods_dir, "Legacy Mod", {"category": "backgrounds"})
    _make_mod(mods_dir, "No Manifest")
    (mods_dir / "Loose.vpk").write_bytes(b"")
    categories.set_override("No Manifest", ["interface"])

    service = ModService()
    mods = {mod["name"]: mod for mod in service.get_mods()}

    assert set(mods) == {"Tagged Mod", "Legacy Mod", "No Manifest", "Loose.vpk"}
    assert mods["Tagged Mod"]["categories"] == ["effects", "sounds"]
    assert mods["Tagged Mod"]["category_source"] == "manifest"
    assert mods["Legacy Mod"]["categories"] == ["other"]
    assert mods["Legacy Mod"]["category_source"] == "default"
    assert mods["No Manifest"]["categories"] == ["interface"]
    assert mods["No Manifest"]["category_source"] == "override"
    assert mods["Loose.vpk"]["categories"] == ["other"]
    assert mods["Loose.vpk"]["category_source"] == "default"

    details = service.get_mod_details("Tagged Mod")
    assert details["categories"] == ["effects", "sounds"]
    assert details["category_source"] == "manifest"
    missing = service.get_mod_details("Missing Mod")
    assert missing["categories"] == ["other"]
    assert missing["category_source"] == "default"


def test_set_mod_categories_updates_override_and_reset_returns_to_manifest(sandbox):
    mods_dir, _ = sandbox
    _make_mod(mods_dir, "Mod A", {"categories": ["effects"]})
    service = ModService()

    result = service.set_mod_categories("Mod A", ["sounds", "effects"])
    assert result == {"name": "Mod A", "categories": ["sounds", "effects"], "category_source": "override"}
    assert {mod["name"]: mod["categories"] for mod in service.get_mods()}["Mod A"] == ["sounds", "effects"]

    reset = service.set_mod_categories("Mod A", None)
    assert reset == {"name": "Mod A", "categories": ["effects"], "category_source": "manifest"}
    assert categories.get_override("Mod A") is None


def test_api_exposes_categories_in_ui_order():
    from ui import Api

    assert [category["id"] for category in Api().get_categories()] == list(categories.CATEGORY_IDS)
