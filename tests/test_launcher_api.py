import json
from pathlib import Path

from ap_modding.launcher_api import (
    art_id,
    library_outfits,
    mod_info,
    quick_art,
    sort_character_entries,
)


def test_character_list_is_alphabetical_and_alts_share_configured_art():
    entries = [
        {"id": "3", "name": "Nono", "skin": "01_cloth_016"},
        {"id": "1", "name": "abby", "skin": "02_cloth_004"},
        {"id": "2", "name": "Abby", "skin": "02_cloth_001"},
    ]
    assert [c["id"] for c in sort_character_entries(entries)] == ["2", "1", "3"]
    assert art_id("198004") == "104001"
    assert art_id("108001") == "108001"


def test_fresh_install_quick_art_accepts_pack_jobs_with_manifest_metadata(
    tmp_path: Path, monkeypatch
):
    from ap_modding import indexer, library

    class Install:
        data_dir = tmp_path

    monkeypatch.setattr(indexer, "_init", lambda metadata: None)
    monkeypatch.setattr(
        indexer,
        "pack_jobs",
        lambda install: [("cache", "not-listed.r", "not-listed.r", 123, 456)],
    )
    monkeypatch.setattr(library, "load_names", lambda: {})

    assert quick_art(Install(), out_dir=tmp_path / "art") == 0


def test_mod_info_names_character_and_changes(tmp_path: Path):
    blend = tmp_path / "chars" / "Terara (108001)" / "terara_04_cloth_014.blend"
    blend.parent.mkdir(parents=True)
    blend.write_bytes(b"")
    mod = tmp_path / "mods" / "buff"
    mod.mkdir(parents=True)
    (mod / "mod.json").write_text(
        json.dumps(
            {
                "parts": [
                    "Assets/X/ast_1_04_cloth_014_lod0.asset",
                    "Assets/X/ast_1_04_hair_006_lod0.asset",
                ],
                "edits": [{"action": "shape", "mesh": "mesh_cloth"}],
                "jiggle": [{}],
                "skirt_length": 0.8,
                "remove_tail": True,
                "source_blend": str(blend),
            }
        ),
        encoding="utf-8",
    )
    info = mod_info(mod, library_outfits(tmp_path / "chars"))
    assert info["character"] == "Terara" and info["id"] == "108001"
    assert info["outfit"] == ["Assets/X/ast_1_04_cloth_014_lod0.asset"]
    assert info["summary"] == "body shape, jiggle, skirt 0.80, no tail"
    assert info["source"] == str(blend)


def test_mod_info_survives_a_broken_manifest(tmp_path: Path):
    mod = tmp_path / "broken"
    mod.mkdir()
    (mod / "mod.json").write_text("{", encoding="utf-8")
    info = mod_info(mod, {})
    assert info["outfit"] == [] and "unreadable" in info["summary"] and info["source"] == ""


def test_a_missing_or_empty_catalog_is_not_created_or_trusted(tmp_path: Path):
    import pytest

    from ap_modding.catalog import Catalog

    missing = tmp_path / "catalog.sqlite"
    with pytest.raises(FileNotFoundError):
        Catalog(missing)
    assert not missing.exists()  # sqlite would have made an empty file here
    missing.write_bytes(b"")
    with pytest.raises(FileNotFoundError):
        Catalog(missing)


def test_a_build_from_an_older_version_is_not_reused(tmp_path: Path):
    from ap_modding import selection
    from ap_modding.launcher_api import _staged_selection

    plan = {"files": [], "selection": {"mods": [], "english": True, "remove": ["fade"]}}
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    want = {"mods": [], "english": True, "remove": ["fade"], "builder": selection.BUILDER}
    assert _staged_selection(tmp_path, []) != want  # made before builder versions existed
    plan["selection"]["builder"] = selection.BUILDER
    (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    assert _staged_selection(tmp_path, []) == want


def test_a_newer_translation_is_built_again_but_its_caches_do_not_count(tmp_path: Path):
    import os

    from ap_modding.launcher_api import _staged_selection

    staging, english = tmp_path / "staging", tmp_path / "english"
    staging.mkdir()
    english.mkdir()
    plan = {"files": [], "selection": {"mods": [], "english": True}}
    (staging / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
    built = (staging / "plan.json").stat().st_mtime
    (english / "strings.translatable.jsonl").write_text("", encoding="utf-8")
    (english / ".text-pack.json").write_text("{}", encoding="utf-8")
    os.utime(english / "strings.translatable.jsonl", (built - 60, built - 60))
    os.utime(english / ".text-pack.json", (built + 60, built + 60))  # a cache: ignored
    assert _staged_selection(staging, [english]) is not None
    os.utime(english / "strings.translatable.jsonl", (built + 60, built + 60))
    assert _staged_selection(staging, [english]) is None


def test_half_saved_edit_folders_are_not_listed(tmp_path: Path):
    from ap_modding.selection import list_mods

    for name in ("maple_buffed", "maple_buffed.old", "maple_buffed.saving", "terara.v2"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "mod.json").write_text("{}", encoding="utf-8")
    assert [p.name for p in list_mods(tmp_path)] == ["maple_buffed", "terara.v2"]


def test_new_supported_body_type_invalidates_the_character_cache(tmp_path: Path, monkeypatch):
    from ap_modding import launcher_api, library, selection
    from ap_modding.characters import SUPPORTED_BODY_TYPES

    catalog = tmp_path / "catalog.sqlite"
    catalog.write_bytes(b"catalog")
    character_dir = tmp_path / "characters"
    character_dir.mkdir()
    names = character_dir / "names.json"
    names.write_text("{}", encoding="utf-8")
    launcher = tmp_path / "launcher"
    launcher.mkdir()

    monkeypatch.setattr(selection, "DEFAULT_CATALOG", catalog)
    monkeypatch.setattr(library, "LIBRARY", character_dir)
    monkeypatch.setattr(launcher_api, "ART_DIR", launcher / "backgrounds")

    old_stamp = [
        catalog.stat().st_mtime,
        names.stat().st_mtime,
        sorted(SUPPORTED_BODY_TYPES - {"01"}),
    ]
    (launcher / "characters.json").write_text(
        json.dumps({"stamp": old_stamp, "characters": []}), encoding="utf-8"
    )
    assert launcher_api._unbuilt_characters()


def test_an_edit_of_a_pack_opens_with_that_packs_folders(tmp_path: Path, monkeypatch):
    import subprocess

    from ap_modding import launcher_api, library, packs

    monkeypatch.chdir(tmp_path)
    mod = Path("workspace/mods/Maple")
    mod.mkdir(parents=True)
    Path("workspace/edits").mkdir()
    Path("workspace/edits/Maple.blend").write_bytes(b"blend")
    (mod / "mod.json").write_text(
        json.dumps({"source_blend": str(Path("workspace/edits/Maple.blend").resolve())}),
        encoding="utf-8",
    )
    pack = packs.create("Mild", packs.DEFAULT, ["Maple"])
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **kw: started.append(command))
    monkeypatch.setattr(library, "find_blender", lambda: Path("blender.exe"))

    # the pencil passes the file: its pack follows from where the file is
    launcher_api.edit(None, file=str(pack.edits / "Maple.blend"), log=lambda _: None)
    command = started[-1]
    assert command[command.index("--mods") + 1] == str(pack.mods.resolve())
    assert command[command.index("--edits") + 1] == str(pack.edits.resolve())
    assert command[command.index("--pack-file") + 1] == str(pack.file.resolve())

    launcher_api.edit(None, file="workspace/edits/Maple.blend", log=lambda _: None)
    command = started[-1]
    assert command[command.index("--mods") + 1] == str(Path("workspace/mods").resolve())


def test_start_and_restore_answer_with_the_pack_they_were_for(monkeypatch):
    """The launcher shows the state these return: My edits' state while a pack is shown
    used to switch the launcher back to My edits (and Start then sent a pack's edits)."""
    from ap_modding import installer, launcher_api

    asked = []
    monkeypatch.setattr(launcher_api, "state", lambda install, pack="": asked.append(pack) or {})
    monkeypatch.setattr(installer, "status", lambda install: None)
    launcher_api.restore(None, lambda _: None, "Vanilla")
    assert asked == ["Vanilla"]


def test_mod_info_tells_an_edit_keeps_its_tail(tmp_path: Path):
    mod = tmp_path / "mods" / "keeps"
    mod.mkdir(parents=True)
    manifest = {"parts": [], "edits": [{"action": "shape", "mesh": "mesh_cloth"}]}
    manifest["keep_tail"] = True
    (mod / "mod.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert mod_info(mod, {})["summary"] == "body shape, keeps tail"
