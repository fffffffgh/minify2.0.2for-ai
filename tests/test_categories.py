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


def _write_file(mod_dir, relative):
    path = mod_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "relative, expected",
    [
        ("files/materials/models/heroes/axe/axe.vmat", ["heroes"]),
        ("files_uncompiled/panorama/images/heroes/icons/axe.png", ["heroes"]),
        ("files/models/heroes/axe/axe.vmdl", ["heroes"]),
        ("files/sounds/vo/axe/axe_01.vsnd_c", []),
        ("files/models/creeps/laneradiant/ranged/ranged.vmdl", []),
        ("files/materials/models/heroes_old/axe.vmat", []),
        ("files/panorama/images/hud/hero_portraits.png", []),
    ],
)
def test_detect_recognises_hero_mods_by_game_paths(tmp_path, relative, expected):
    mod_dir = tmp_path / "Some Hero Mod"
    mod_dir.mkdir()
    _write_file(mod_dir, relative)

    assert categories.detect(str(mod_dir)) == expected


def test_detect_reads_path_list_files_and_tolerates_missing_folders(tmp_path):
    blacklist = tmp_path / "Hero Blacklist"
    blacklist.mkdir()
    (blacklist / "blacklist.txt").write_text("materials/models/heroes/juggernaut/*\n", encoding="utf-8")
    assert categories.detect(str(blacklist)) == ["heroes"]

    replacer = tmp_path / "Hero Replacer"
    replacer.mkdir()
    (replacer / "replacer.json").write_text(
        '{"materials\\\\models\\\\heroes\\\\axe\\\\axe.vmat": "files/axe.vmat"}', encoding="utf-8"
    )
    assert categories.detect(str(replacer)) == ["heroes"]

    assert categories.detect(str(tmp_path / "missing")) == []
    assert categories.detect(None) == []


def test_detect_reads_single_file_vpk_mods(tmp_path):
    import vpk

    source = tmp_path / "vpk_source"
    _write_file(source, "materials/models/heroes/wisp/wisp.vmat")
    hero_vpk = tmp_path / "IO Purple.vpk"
    vpk.new(str(source)).save(str(hero_vpk))
    assert categories.detect(str(hero_vpk)) == ["heroes"]

    sound_source = tmp_path / "vpk_sound_source"
    _write_file(sound_source, "sounds/vo/wisp/wisp_01.vsnd_c")
    sound_vpk = tmp_path / "Io Voice.vpk"
    vpk.new(str(sound_source)).save(str(sound_vpk))
    assert categories.detect(str(sound_vpk)) == []

    broken = tmp_path / "Broken.vpk"
    broken.write_bytes(b"not a vpk")
    assert categories.detect(str(broken)) == []


def test_detect_handles_d2pfx_browser_installs(tmp_path):
    import vpk

    # a D2PFX install is a folder holding the downloaded .vpk plus a manifest.json
    source = tmp_path / "d2pfx_source"
    _write_file(source, "materials/models/heroes/wisp/wisp.vmat")
    mod_dir = tmp_path / "D2PFX HEROES - IO Purple"
    mod_dir.mkdir()
    vpk.new(str(source)).save(str(mod_dir / "io_purple.vpk"))
    (mod_dir / "manifest.json").write_text(
        json.dumps({"browser": "d2pfx", "name": "IO Purple", "category": "heroes"}), encoding="utf-8"
    )
    assert categories.detect(str(mod_dir), {"browser": "d2pfx", "category": "heroes"}) == ["heroes"]
    assert categories.detect(str(mod_dir)) == ["heroes"]  # from the archive alone

    # the D2PFX category alone is enough when the archive has no hero paths (e.g. voice lines)
    voice_source = tmp_path / "d2pfx_voice"
    _write_file(voice_source, "sounds/vo/wisp/wisp_01.vsnd_c")
    voice_dir = tmp_path / "D2PFX HEROES - IO Voice"
    voice_dir.mkdir()
    vpk.new(str(voice_source)).save(str(voice_dir / "io_voice.vpk"))
    assert categories.detect(str(voice_dir), {"browser": "d2pfx", "category": "heroes"}) == ["heroes"]
    assert categories.detect(str(voice_dir), {"browser": "d2pfx", "category": "wards"}) == []
    assert categories.detect(str(voice_dir), {"category": "heroes"}) == []  # only D2PFX declares it
    assert categories.resolve("IO Voice", {"browser": "d2pfx", "category": "heroes"}, {}, str(voice_dir)) == (
        ["heroes"],
        "auto",
    )


def test_resolve_detects_heroes_only_without_override_or_manifest(sandbox):
    mods_dir, _ = sandbox
    hero = _make_mod(mods_dir, "Axe Skin")
    _write_file(hero, "files/materials/models/heroes/axe/axe.vmat")
    voice = _make_mod(mods_dir, "Axe Voice")
    _write_file(voice, "files/sounds/vo/axe/axe_01.vsnd_c")
    declared = _make_mod(mods_dir, "Declared", {"categories": ["sounds"]})
    _write_file(declared, "files/materials/models/heroes/axe/axe.vmat")
    hero_path = str(hero)

    assert categories.resolve("Axe Skin", {}, mod_path=hero_path) == (["heroes"], "auto")
    assert categories.resolve("Axe Skin", {}) == (["other"], "default")  # no folder -> no guessing
    assert categories.resolve("Axe Voice", {}, mod_path=str(voice)) == (["other"], "default")
    assert categories.resolve("Declared", {"categories": ["sounds"]}, mod_path=str(declared)) == (
        ["sounds"],
        "manifest",
    )
    assert categories.resolve("Axe Skin", {}, {"Axe Skin": ["interface"]}, hero_path) == (["interface"], "override")

    service = ModService()
    mods = {mod["name"]: mod for mod in service.get_mods()}
    assert (mods["Axe Skin"]["categories"], mods["Axe Skin"]["category_source"]) == (["heroes"], "auto")
    assert mods["Axe Voice"]["category_source"] == "default"
    details = service.get_mod_details("Axe Skin")
    assert (details["categories"], details["category_source"]) == (["heroes"], "auto")

    # a user decision still wins, and resetting falls back to the detected category
    assert service.set_mod_categories("Axe Skin", ["effects"])["category_source"] == "override"
    assert service.set_mod_categories("Axe Skin", None)["category_source"] == "auto"
