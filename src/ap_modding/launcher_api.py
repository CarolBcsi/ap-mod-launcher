"""Back end of the AP Mod Launcher window (launcher/App.cs) and of the simple Tk launcher.

Each command prints `LOG <text>` lines while it works and ends with one `RESULT <json>`
line (or `FAIL <message>` and exit code 1), so any front end can drive it:

  python -m ap_modding.launcher_api state
  python -m ap_modding.launcher_api apply [--mods A B] [--english | --english-dll]
                                         [--remove skirt tail fade] [--launch]
  python -m ap_modding.launcher_api restore
  python -m ap_modding.launcher_api launch
  python -m ap_modding.launcher_api art        # backgrounds from the game's character art
  python -m ap_modding.launcher_api characters # characters that can be edited
  python -m ap_modding.launcher_api edit --id 108001 --skin 04_cloth_014 [--file X.blend]
  python -m ap_modding.launcher_api english-start    # (as administrator) game + in-game English
  python -m ap_modding.launcher_api live-translate   # while the game runs (english_dll.py)
  python -m ap_modding.launcher_api update-check     # is a newer launcher out?
  python -m ap_modding.launcher_api update-prepare   # download and check it (selfupdate.py)
  python -m ap_modding.launcher_api translation-update [--source owner/repo]
                                                      # a newer translation and lore book?
  python -m ap_modding.launcher_api translation-scan    # game lines the translation misses
  python -m ap_modding.launcher_api translator-save --provider claude [--model M] [--url U]
                                                      # (the key on stdin; translators.py)
  python -m ap_modding.launcher_api translation-estimate / translation-translate

Edits and the launcher's English translation are patched into the game files (with backup)
before the game starts, and the game is started normally. The other English choice, the
in-game English (--english-dll, english_dll.py), is the one thing loaded into the game: our
DLL with the same translation, right after the game starts.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ART_DIR = Path("workspace/launcher/backgrounds")
ART_PATH = "Assets/ResourcesAssets/UI/Texture/HeroGrade/tex_hero_grade_{id}_bg_unlock.png"
ART_ALIASES = {"198004": "104001"}  # Minamoto Chiyo (alt) uses regular Chiyo's art.


def art_id(cid: str) -> str:
    """Background art id for a character; alts may intentionally share base art."""
    return ART_ALIASES.get(str(cid), str(cid))


def sort_character_entries(entries: list[dict]) -> list[dict]:
    """Stable, human-facing order shared by every launcher front end."""
    return sorted(
        entries,
        key=lambda c: (c.get("name", "").casefold(), c.get("skin", "").casefold(), c["id"]),
    )


def mod_info(mod_dir: Path, characters: dict[str, tuple[str, str]]) -> dict:
    """What the launcher shows for one exported mod."""
    info = {
        "name": mod_dir.name,
        "outfit": [],
        "summary": "",
        "character": "",
        "id": "",
        "source": "",
    }
    try:
        mod = json.loads((mod_dir / "mod.json").read_text(encoding="utf-8"))
        info["mtime"] = (mod_dir / "mod.json").stat().st_mtime
    except (OSError, ValueError) as exc:
        info["summary"] = f"unreadable mod.json: {exc}"
        info["mtime"] = 0
        return info
    edits = mod.get("edits", [])
    bits = []
    if any(e.get("action") == "shape" for e in edits):
        bits.append("body shape")
    if mod.get("jiggle"):
        bits.append("jiggle")
    if abs(mod.get("skirt_length", 1.0) - 1.0) > 1e-3:
        bits.append(f"skirt {mod['skirt_length']:.2f}")
    removed = [e["mesh"].replace("mesh_", "") for e in edits if e.get("action") == "remove"]
    removed += [k for k in ("skirt", "tail") if mod.get(f"remove_{k}")]
    removed += [p for e in edits if e.get("action") == "remove_pieces" for p in e.get("labels", [])]
    if removed:
        bits.append("no " + ", ".join(sorted(set(removed))))
    kept = [k for k in ("skirt", "tail") if mod.get(f"keep_{k}")]
    if kept:  # with the launcher's "Remove ... on every edit" too
        bits.append("keeps " + ", ".join(kept))
    info["summary"] = ", ".join(bits) or "no changes"
    missing = [e["file"] for e in edits if e.get("file") and not (mod_dir / e["file"]).exists()]
    if missing:
        info["summary"] = "incomplete: open it with the pencil and press Save"
        info["broken"] = True
    info["outfit"] = sorted(p for p in mod.get("parts", []) if "_cloth_" in p)
    source = mod.get("source_blend", "")
    info["source"] = source if source and Path(source).exists() else ""
    for part in info["outfit"]:
        cloth = re.search(r"\d{2}_cloth_\d{3}", part)
        if cloth and cloth.group(0) in characters:
            info["character"], info["id"] = characters[cloth.group(0)]
            break
    info["art_id"] = art_id(info["id"]) if info["id"] else ""
    return info


def library_outfits(root: Path = Path("workspace/characters")) -> dict[str, tuple[str, str]]:
    """Outfit part (04_cloth_014) -> (character name, id), from the prepared library."""
    out = {}
    for blend in root.glob("*/*.blend"):
        cloth = re.search(r"\d{2}_cloth_\d{3}", blend.name)
        folder = re.fullmatch(r"(.*) \((\d+)\)", blend.parent.name)
        if cloth and folder:
            out[cloth.group(0)] = (folder.group(1), folder.group(2))
    return out


def state(install, pack_name: str = "") -> dict:
    from ap_modding import (
        english,
        english_dll,
        installer,
        packs,
        selection,
        translation_db,
        translators,
    )
    from ap_modding.version import VERSION

    try:
        pack = packs.get(pack_name)
    except (RuntimeError, ValueError):  # deleted meanwhile: the first pack
        pack = packs.Pack(packs.DEFAULT)
    outfits = library_outfits()
    mods = (
        [mod_info(d, outfits) for d in selection.list_mods(pack.mods)] if pack.mods.is_dir() else []
    )
    info = installer.status(install)
    installed = None
    if info is not None:
        installed = {
            "label": info["mod"],
            "selection": info.get("selection", {}),
            "changed": [p for p, s in info["state"] if s != "patched"],
        }
    translation = english.resolve(install)
    return {
        "version": VERSION,
        "game": str(install.root),
        "mods": mods,
        "pack": packs.info(pack),
        "packs": [p.name for p in packs.list_packs()],
        "installed": installed,
        "english": translation.enabled,
        "english_path": str(translation.path) if translation.path else "",
        "english_source": translation.source,
        "english_note": translation.reason,
        "credits": english.credits(translation.path) if translation.path else "",
        "translation": translation_db.status(),
        "translator": translators.public(),
        "english_dll": english_dll.status(),
        "running": installer.game_running(),
        "backgrounds": str((REPO / ART_DIR).resolve()),
        "setup_needed": not catalog_ready(install) or _unbuilt_characters(),
    }


def _unbuilt_characters() -> bool:
    """A stale character cache or an outfit whose .blend is not built yet."""
    cache = ART_DIR.parent / "characters.json"
    try:
        cached = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return False
    if cached.get("stamp") != _character_cache_stamp():
        return True
    listed = cached.get("characters", [])
    return any(not Path(c["file"]).exists() for c in listed)


def _character_cache_stamp() -> list:
    """Inputs that change which characters the editor supports."""
    from ap_modding import library
    from ap_modding.characters import SUPPORTED_BODY_TYPES
    from ap_modding.selection import DEFAULT_CATALOG

    names = library.LIBRARY / "names.json"
    return [
        DEFAULT_CATALOG.stat().st_mtime,
        names.stat().st_mtime if names.exists() else 0,
        sorted(SUPPORTED_BODY_TYPES),
    ]


def index_path() -> Path:
    """workspace/index.jsonl (older workspaces: the newest catalog-*.jsonl)."""
    index = Path("workspace/index.jsonl")
    if not index.exists():
        older = sorted(Path("workspace").glob("catalog-*.jsonl"))
        if older:
            return older[-1]
    return index


def catalog_ready(install) -> bool:
    from ap_modding.indexer import catalog_current
    from ap_modding.selection import DEFAULT_CATALOG

    return catalog_current(install, DEFAULT_CATALOG)


def setup(install, log=print, pack: str = "") -> dict:
    """First start, and after a game update: read the game's files into the catalog, then
    save the launcher backgrounds and the list of characters."""
    from ap_modding import catalog
    from ap_modding.indexer import index_game
    from ap_modding.selection import DEFAULT_CATALOG

    if not catalog_ready(install):
        if not any(ART_DIR.glob("*.jpg")):
            quick_art(install, log=log)
        log("Step 1 of 2: reading the game files ...")
        index_game(install, index_path(), log=log)
        log("Building the catalog ...")
        catalog.build(index_path(), install, DEFAULT_CATALOG)
    export_art(install, log=log)
    characters(install, log)
    prepare_all(install, log)
    log("Ready.")
    return state(install, pack)


def _prepare_entry(entry) -> tuple[str, list[str]]:
    """Worker process: build one character (all its missing outfits) from the game."""
    import warnings

    warnings.filterwarnings("ignore")
    from ap_modding import library
    from ap_modding.assets import AssetLoader
    from ap_modding.installation import GameInstall
    from ap_modding.selection import DEFAULT_CATALOG

    lines: list[str] = []
    loader = AssetLoader(GameInstall.discover(), DEFAULT_CATALOG)
    try:
        library.prepare(loader, entry, log=lines.append)
    except Exception as exc:  # one character failing must not stop the others
        lines.append(f"FAILED: {exc}")
    return entry.name, lines


def prepare_all(install, log=print, workers: int = 0) -> int:
    """Build every editable character that is not built yet (several at a time), so Edit
    opens at once. Runs at the end of the first start and after game updates."""
    import multiprocessing
    import os
    from concurrent.futures import ProcessPoolExecutor, as_completed

    from ap_modding import library
    from ap_modding.assets import AssetLoader
    from ap_modding.selection import DEFAULT_CATALOG

    loader = AssetLoader(install, DEFAULT_CATALOG)
    todo = []
    for entry in library.playable(loader.catalog, loader=loader):
        if not entry.editable:
            continue
        missing, changed = [], []
        for skin in entry.skins:
            blend = library.LIBRARY / entry.folder / f"{entry.slug()}_{skin}.blend"
            if not blend.exists():
                if library.has_mesh(loader, skin):
                    missing.append(skin)
            elif library.outdated(loader, entry, skin, blend):
                changed.append(skin)  # the game update changed this model: build it again
        for skin in changed:
            for old in (library.LIBRARY / entry.folder).glob(f"{entry.slug()}_{skin}*"):
                old.unlink()
        if changed:
            log(f"  {entry.name}: updated by the game, building again")
            motions = library.LIBRARY / entry.folder / "motions"
            for clip in motions.glob("*.npz"):  # animations may have changed too
                clip.unlink()
        if missing or changed:
            entry.skins = missing + changed
            todo.append(entry)
    if not todo:
        return 0
    workers = workers or max(1, min(4, (os.cpu_count() or 4) // 4))  # each runs Blender
    windowless = Path(sys.executable).with_name("pythonw.exe")
    if windowless.exists() and sys.prefix == sys.base_prefix:  # not inside a venv
        multiprocessing.set_executable(str(windowless))
    log(f"Step 2 of 2: building the characters: 0 of {len(todo)}")
    failed = []
    with ProcessPoolExecutor(workers) as pool:
        jobs = [pool.submit(_prepare_entry, entry) for entry in todo]
        for done, job in enumerate(as_completed(jobs), 1):
            name, lines = job.result()
            for line in lines:
                log("  " + line)
            if any(line.startswith("FAILED") for line in lines):
                failed.append(name)
            log(f"Step 2 of 2: building the characters: {done} of {len(todo)}")
    if failed:
        log("Could not build: " + ", ".join(failed) + " (Edit tries again)")
    return len(todo)


def check_game(folder: str) -> dict:
    """Is this the game folder (the one with AzurPromiliaJP.exe)?"""
    from ap_modding.installation import GameInstall

    try:
        install = GameInstall.discover(folder)
    except Exception as exc:  # the launcher shows the reason
        raise RuntimeError(f"This is not the Azur Promilia game folder ({exc}).") from exc
    return {"game": str(install.root)}


def _staged_selection(staging: Path, sources: list[Path]) -> dict | None:
    """The selection a still usable earlier build in `staging` was made for. `sources`:
    the folders it was built from (edits); a file there that is newer than the build means
    build anew (dot files are caches and do not count). The translation is in the
    selection by its version."""
    plan_file = staging / "plan.json"
    if not plan_file.exists():
        return None
    built = plan_file.stat().st_mtime
    for folder in sources:
        if any(
            f.stat().st_mtime > built
            for f in folder.iterdir()
            if f.is_file() and not f.name.startswith(".")
        ):
            return None
    plan = json.loads(plan_file.read_text(encoding="utf-8"))
    selection = plan.get("selection", {})
    return {**selection, "remove": selection.get("remove", [])}


def apply(install, want: dict, launch_after: bool, log=print) -> dict:
    """Install exactly the wanted selection (mods, English, removals), built from the
    original files; nothing selected restores the originals. want["english_dll"]: the
    in-game English (our DLL) instead of the file translation, loaded into the game once it
    started."""
    from ap_modding import english_dll, installer, selection

    if installer.game_running():
        raise RuntimeError("Close the game first.")
    if english_dll.retire_azur_en_patch():
        log("Removed the old Azur EN Patch downloads: the launcher has its own in-game English.")
    patch = None  # the folder the in-game English is loaded from
    loaded = None  # what became of it, for the window
    if want.get("english_dll"):
        want = {**want, "english": False}
        try:
            patch = english_dll.prepare(log=log)  # here, not in the administrator step
        except english_dll.ReleaseError as exc:
            loaded = {"ok": False, "message": f"In-game English skipped: {exc}"}
            log(loaded["message"])
    if not catalog_ready(install):  # the game was updated since the last start
        log("The game was updated: catching up first ...")
        setup(install, log)
    from ap_modding import english, packs, translation_db

    pack = packs.get(want.get("pack"))
    translation = english.resolve(install)
    if want.get("english") and not translation.enabled:
        log("English skipped: " + translation.reason)
        want = {**want, "english": False}
    want = {
        # the pack, so the same edit names of two packs are not taken for the same build
        **({"pack": pack.name} if not pack.default else {}),
        "mods": list(want.get("mods", [])),
        "english": bool(want.get("english")),
        "remove": [k for k in ("skirt", "tail", "fade") if k in want.get("remove", [])],
        "builder": selection.BUILDER,  # builds of older tool versions are made again
        # a new translation version (or new local lines) means building again
        "translation": translation_db.fingerprint() if want.get("english") else "",
    }
    info = installer.status(install)
    current = info.get("selection") if info is not None else None
    if current is not None:
        current = {**current, "remove": current.get("remove", [])}
    if info is not None and current == want and all(s == "patched" for _, s in info["state"]):
        log(f"Already applied: {info['mod']}")
    elif want["mods"] or want["english"] or "fade" in want["remove"]:  # fade: on its own too
        by_name = {d.name: d for d in selection.list_mods(pack.mods)}
        missing = [m for m in want["mods"] if m not in by_name]
        if missing:
            raise RuntimeError(f"Edit not found in the pack {pack.name}: " + ", ".join(missing))
        mod_dirs = [by_name[m] for m in want["mods"]]
        for mod_dir in mod_dirs:
            mod = json.loads((mod_dir / "mod.json").read_text(encoding="utf-8"))
            if any(
                e.get("file") and not (mod_dir / e["file"]).exists() for e in mod.get("edits", [])
            ):
                raise RuntimeError(
                    f"The edit {mod_dir.name} is incomplete (its last save was interrupted). "
                    "Open it with the pencil next to it and press Save, or switch it off."
                )
        plan = None
        if _staged_selection(selection.DEFAULT_STAGING, mod_dirs) == want:
            try:  # built before for exactly this choice and these game files
                plan = installer.install_mod(install, selection.DEFAULT_STAGING, replace=True)
            except (RuntimeError, OSError) as exc:  # game updated since: build anew
                log(f"Building again: {exc}")
        if plan is None:
            selection.build_selection(
                install,
                mod_dirs,
                want["english"],
                log=log,
                remove=tuple(want["remove"]),
                pack="" if pack.default else pack.name,
            )
            log("Patching the game files (the originals are kept) ...")
            plan = installer.install_mod(install, selection.DEFAULT_STAGING, replace=True)
        log(f"Applied: {plan['mod']}")
    elif info is not None:
        restore(install, log)
    else:
        log("Nothing selected: the game files are original.")
    if launch_after:
        if patch is not None:
            loaded = _start_with_english_dll(install, log)
        else:
            launch(install, log)
    elif patch is not None:
        log("The in-game English is loaded when the game starts from the launcher.")
    result = state(install, want.get("pack") or "")  # the pack shown, not My edits
    if loaded is not None:
        result["english_dll_result"] = loaded
    return result


ELEVATED_FILES = REPO / "workspace" / "launcher"  # english-start.json / .log


def _start_with_english_dll(install, log=print, run_elevated=None) -> dict:
    """Start the game with the in-game English (prepared by english_dll.prepare). The game
    wants administrator rights: started without them it closes its first process and starts
    again as administrator, and a DLL loaded into that first process is gone. The official
    launcher runs as administrator; so does this step (AP Mod Launcher.exe --english-start,
    one Windows prompt), which starts the game and loads the DLL (english_start). Problems
    become the result's message; the game is started either way."""
    from ap_modding import english_dll, installer

    run_elevated = run_elevated or english_dll.run_elevated
    result_file = ELEVATED_FILES / "english-start.json"
    progress = ELEVATED_FILES / "english-start.log"
    ELEVATED_FILES.mkdir(parents=True, exist_ok=True)
    for path in (result_file, progress):
        path.unlink(missing_ok=True)
    log("Starting the game as administrator, as the official launcher does, to load the")
    log("in-game English: allow AP Mod Launcher in Windows' prompt ...")
    arguments = ["--english-start", str(install.root), str(result_file), str(progress)]
    try:
        run_elevated(REPO / "AP Mod Launcher.exe", arguments, progress, log)
        loaded = json.loads(result_file.read_text(encoding="utf-8"))
    except english_dll.ElevationDeclined:
        loaded = {
            "ok": False,
            "message": "In-game English not loaded: Windows' administrator prompt was declined.",
        }
    except (english_dll.ReleaseError, OSError, ValueError) as exc:
        loaded = {"ok": False, "message": f"In-game English not loaded: {exc}"}
    if not loaded.get("started") and not installer.game_running():
        launch(install, log)  # the game starts all the same, in Japanese
    loaded = {"ok": bool(loaded.get("ok")), "message": str(loaded.get("message", ""))}
    log(loaded["message"])
    return loaded


def english_start(install, log=print) -> dict:
    """The administrator step of a start with the in-game English (see
    _start_with_english_dll): start the game, which then has administrator rights from the
    beginning, and load the DLL into it. The prepared DLL is checked here again."""
    from ap_modding import english_dll, installer

    if installer.game_running():
        return {"ok": False, "started": False, "message": "The game is already running."}
    folder = english_dll.run_folder()
    try:
        english_dll.check_run(folder)
    except english_dll.ReleaseError as exc:
        launch(install, log)
        return {"ok": False, "started": True, "message": f"In-game English not loaded: {exc}"}
    launch(install, log)
    return {**_load_english_dll(install, folder, log), "started": True}


def _load_english_dll(install, folder: Path, log=print) -> dict:
    """Load the in-game English into the game that was just started. The game runs either
    way and its patched files must still go back when it closes, so nothing here may fail
    the start: every problem becomes the result's message."""
    from ap_modding import english_dll
    from ap_modding.installer import GAME_EXE

    try:
        loaded = english_dll.attach(install.root / GAME_EXE, folder, log)
    except Exception as exc:  # a bug must not cost the restore after the game
        import traceback

        log(traceback.format_exc(limit=-6))
        loaded = {"ok": False, "message": f"In-game English not loaded: {exc}"}
    log(loaded["message"])
    return loaded


def live_translate(install, log=print) -> dict:
    """While the game started from here runs with the in-game English: translate the text it
    found no English for (english_dll.live_session). Started by the window after the start."""
    from ap_modding import english_dll
    from ap_modding.installer import GAME_EXE

    return english_dll.live_session(install.root / GAME_EXE, english_dll.run_folder(), log=log)


def translation_scan(install, log=print) -> dict:
    """Settings > Translation > Scan game text: the game's Japanese lines, how many the
    translation has, and the missing ones in workspace/translation/missing.jsonl (Chinese
    developer labels without English in labels.jsonl)."""
    from ap_modding import textscan, translation_db, translators
    from ap_modding.assets import AssetLoader
    from ap_modding.selection import DEFAULT_CATALOG

    if not catalog_ready(install):  # the menus are read through the game's current catalog
        log("The game was updated: catching up first ...")
        setup(install, log)
    db = translation_db.load(log=log)
    if db is None:
        raise RuntimeError("No translation on this PC: press Check now first.")
    log("Reading the game's text (about a minute) ...")
    loader = AssetLoader(install, DEFAULT_CATALOG)
    lines = textscan.scan(install, translation_db.WORKSPACE_DIR, loader, log=log)
    counts, missing, labels = textscan.coverage(lines, db)
    folder = translation_db.WORKSPACE_DIR
    folder.mkdir(parents=True, exist_ok=True)
    translators.write_missing(lines, missing, db, folder / translators.MISSING_FILE)
    textscan.write_lines(labels, folder / "labels.jsonl")
    characters = sum(len(line.jp) for line in missing)
    log(f"Missing: {len(missing):,} lines ({characters:,} characters)")
    return {
        "scan": {
            "places": counts,
            "missing": len(missing),
            "missing_characters": characters,
            "labels": len(labels),
            "list": str((folder / "missing.jsonl").resolve()),
        },
        **translation_db.status(),
    }


def restore(install, log=print, pack: str = "") -> dict:
    from ap_modding import installer

    if installer.game_running():
        raise RuntimeError("Close the game first.")
    if installer.status(install) is None:
        log("Nothing to restore: the game files are original.")
    else:
        restored, skipped = installer.restore_mod(install)
        log(f"Restored {len(restored)} original file(s).")
        for path in skipped:
            log(f"  left alone (changed by the game since): {path}")
    return state(install, pack)


def launch(install, log=print) -> dict:
    from ap_modding import installer

    if installer.game_running():
        log("The game is already running.")
    else:
        log("Starting the game ...")
        installer.launch(install)
    return {"started": True}


def export_art(install, out_dir: Path = ART_DIR, log=print) -> dict:
    """Save each character's art from the game (the background of its character page) as
    <id>_<Name>.jpg, for the launcher's backgrounds. Existing pictures are kept."""
    from ap_modding.assets import AssetLoader
    from ap_modding.library import load_names
    from ap_modding.selection import DEFAULT_CATALOG

    loader = AssetLoader(install, DEFAULT_CATALOG)
    names = load_names()
    out_dir.mkdir(parents=True, exist_ok=True)
    pattern = ART_PATH.format(id="%")
    saved = kept = 0
    for path in loader.catalog.search(pattern, 1000):
        cid = re.search(r"_(\d{6})_bg_unlock", path)
        if cid is None:
            continue
        target = _art_target(out_dir, cid.group(1), names)
        if target.exists():
            kept += 1
            continue
        objs = loader.objects_at(path, "Texture2D")
        if not objs:
            continue
        objs[0].read().image.convert("RGB").save(target, quality=88)
        saved += 1
        log(f"  {target.name}")
    log(f"Backgrounds: {saved} new, {kept} kept ({out_dir})")
    return {"saved": saved, "kept": kept, "folder": str(out_dir.resolve())}


def _art_target(out_dir: Path, cid: str, names: dict) -> Path:
    """<id>_<Name>.jpg; an older picture of a renamed character is renamed with it."""
    name = names.get(cid, cid)
    target = out_dir / f"{cid}_{re.sub(r'[^A-Za-z0-9]+', '_', name).strip('_')}.jpg"
    for old in out_dir.glob(f"{cid}_*.jpg"):
        if old != target:
            old.rename(target)
    return target


def quick_art(install, out_dir: Path = ART_DIR, log=print) -> int:
    """First start, before the catalog exists: read the character art straight from the
    packs known to hold it (data/art_packs.json, pack names only), so the launcher has its
    backgrounds within seconds instead of after the whole game is read. Art the list
    misses (a game update) is picked up by export_art once the catalog is built."""
    from ap_modding import indexer
    from ap_modding.library import load_names

    listed = json.loads((Path(__file__).parent / "data" / "art_packs.json").read_text("utf-8"))
    wanted = set(listed["packs"])
    names = load_names()
    out_dir.mkdir(parents=True, exist_ok=True)
    indexer._init(str(install.data_dir / "il2cpp_data" / "Metadata" / "global-metadata.dat"))
    saved = 0
    # Pack jobs gained manifest size/CRC fields in 0.9.14. Only the first three fields
    # belong to quick-art; tolerate future metadata fields as well.
    for _, path, read_from, *_ in indexer.pack_jobs(install):
        if Path(path).name not in wanted:
            continue
        try:
            raw = Path(read_from).read_bytes()
            for off, size, ok in indexer.bundle_spans(raw):
                if not ok:
                    continue
                for obj in indexer._unitypy.load(raw[off : off + size]).objects:
                    if obj.type.name != "Texture2D":
                        continue
                    texture = obj.read()
                    name = getattr(texture, "m_Name", "") or getattr(texture, "name", "")
                    cid = re.fullmatch(r"tex_hero_grade_(\d{6})_bg_unlock", name)
                    if cid is None:
                        continue
                    target = _art_target(out_dir, cid.group(1), names)
                    if not target.exists():
                        texture.image.convert("RGB").save(target, quality=88)
                        saved += 1
        except Exception as exc:  # backgrounds are a nicety: never stop the first start
            log(f"  art in {Path(path).name}: {exc}")
    log(f"Backgrounds ready: {saved} new")
    return saved


def characters(install, log=print) -> dict:
    """Every playable character the editor supports, one entry per outfit that has a
    model. Cached in workspace/launcher until the catalog or names change."""
    from ap_modding import library
    from ap_modding.assets import AssetLoader
    from ap_modding.selection import DEFAULT_CATALOG

    stamp = _character_cache_stamp()
    cache = ART_DIR.parent / "characters.json"
    try:
        cached = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cached = {}
    if cached.get("stamp") == stamp:
        out = cached["characters"]
    else:
        loader = AssetLoader(install, DEFAULT_CATALOG)
        out = []
        for entry in library.playable(loader.catalog, loader=loader):
            if not entry.editable:
                continue
            for skin in entry.skins:
                if library.has_mesh(loader, skin):
                    blend = library.LIBRARY / entry.folder / f"{entry.slug()}_{skin}.blend"
                    out.append(
                        {"id": entry.id, "name": entry.name, "skin": skin, "file": str(blend)}
                    )
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"stamp": stamp, "characters": out}), encoding="utf-8")
    for c in out:
        c["prepared"] = Path(c["file"]).exists()
        c["art_id"] = art_id(c["id"])
    return {"characters": sort_character_entries(out)}


def _edit_motions(blend: Path, mods: Path = Path("workspace/mods")) -> str:
    """The game animations of a saved edit's character in this copy of the launcher (an
    edit moved from an older copy still points at that copy's folder)."""
    outfits = library_outfits()
    for manifest in mods.glob("*/mod.json"):
        mod = json.loads(manifest.read_text(encoding="utf-8"))
        if Path(mod.get("source_blend", "")).name != blend.name:
            continue
        for part in mod.get("parts", []):
            cloth = re.search(r"\d{2}_cloth_\d{3}", part)
            if cloth and cloth.group(0) in outfits:
                name, cid = outfits[cloth.group(0)]
                folder = Path("workspace/characters") / f"{name} ({cid})" / "motions"
                if folder.is_dir():
                    return str(folder.resolve())
    return ""


def edit(install, cid: str = "", skin: str = "", file: str = "", log=print, pack: str = "") -> dict:
    """Open a character outfit in the editor (blender/ap_editor.py).

    A new edit starts from a working copy of the prepared character (prepared from the game
    first if needed), so the library files stay as the game made them. `file` reopens a
    saved edit. pack: where a new edit goes (empty: My edits); a saved edit stays in the
    pack its file is in."""
    import shutil
    import subprocess

    from ap_modding import library, packs

    chosen = packs.get(pack)
    motions = ""
    if file:
        blend = Path(file)
        if not blend.exists():
            raise RuntimeError(f"The edit file is missing: {blend}")
        folder = blend.resolve().parent
        chosen = next((p for p in packs.list_packs() if p.edits.resolve() == folder), chosen)
        name, title = blend.stem, blend.stem
        motions = _edit_motions(blend, chosen.mods)
    else:
        listed = next(
            (c for c in characters(install)["characters"] if (c["id"], c["skin"]) == (cid, skin)),
            None,
        )
        if listed is None:
            raise RuntimeError(f"No editable character {cid} with outfit {skin}.")
        base = Path(listed["file"])
        character = listed["name"]
        slug = base.name[: -len(f"_{skin}.blend")]
        if not base.exists():  # not built yet (setup builds them all): build it now
            from ap_modding.assets import AssetLoader
            from ap_modding.selection import DEFAULT_CATALOG

            loader = AssetLoader(install, DEFAULT_CATALOG)
            entry = next(e for e in library.playable(loader.catalog, loader=loader) if e.id == cid)
            log(f"Building {entry.name} from the game files (about a minute) ...")
            entry.skins = [skin]
            library.prepare(loader, entry, log=log)
        if not base.exists():
            raise RuntimeError(f"The game has no model for outfit {skin} yet.")
        motions = str((base.parent / "motions").resolve())
        name = f"{slug}_{skin.split('_')[-1]}"
        taken = {d.name for d in chosen.mods.glob("*")} | {
            f.stem for f in chosen.edits.glob("*.blend")
        }
        number = 2
        while name in taken:
            name = f"{slug}_{skin.split('_')[-1]}_{number}"
            number += 1
        work = chosen.edits / ".unsaved" / f"{name}.blend"
        work.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base, work)
        blend = work
        title = f"{character} · outfit {skin.split('_')[-1]}"
    if not chosen.default:
        title += f" · {chosen.name}"
    blender = library.find_blender()
    command = [
        str(blender),
        # OpenGL: Blender's Vulkan start-up crashes some graphics drivers (seen on a laptop
        # with Intel + NVIDIA graphics); Blender falls back by itself where OpenGL is missing
        "--gpu-backend",
        os.environ.get("AP_BLENDER_GPU", "opengl"),
        "--factory-startup",
        str(blend.resolve()),
        "--python",
        str(REPO / "blender" / "ap_editor.py"),
        "--",
        "--name", name,
        "--title", title,
        "--mods", str(chosen.mods.resolve()),
        "--presets", str(Path("workspace/presets").resolve()),
        "--edits", str(chosen.edits.resolve()),
        "--pack-file", str(chosen.file.resolve()),
    ]  # fmt: skip
    if motions:
        command += ["--motions", motions]
    log(f"Opening {title} in the editor ...")
    subprocess.Popen(
        command,
        cwd=str(blend.parent),
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP,
    )
    return {"file": str(blend.resolve()), "name": name}


PACK_COMMANDS = (
    "pack-new",
    "pack-delete",
    "group-save",
    "group-delete",
    "group-update",
    "change-all",
)


def _share_builds(source, names: list[str], log=print) -> None:
    """Let a new pack's copies reuse the builds of the edits they were copied from (built
    with the switches of the last Start), so its first Start does not build them again."""
    from ap_modding import selection
    from ap_modding.installation import GameInstall

    try:
        plan = json.loads((selection.DEFAULT_STAGING / "plan.json").read_text(encoding="utf-8"))
        remove = tuple(plan.get("selection", {}).get("remove", []))
    except (OSError, ValueError):
        remove = ()
    try:
        selection.remember_contents(
            GameInstall.discover(), [source.mods / n for n in names], remove
        )
    except Exception as exc:  # only a shortcut: the first Start builds what it has to
        log(f"(The first Start of the pack builds its edits: {exc})")


def pack_command(args, log=print) -> dict:
    """Packs and their groups (src/ap_modding/packs.py). Every answer carries the packs and
    the chosen pack's groups, so the window shows the new state at once."""
    from ap_modding import packs

    pack = args.pack
    result: dict = {}
    if args.command == "pack-new":
        made = packs.create(args.name, args.copy_from, args.mods)
        log(f"Pack {made.name} made with {len(args.mods)} edits.")
        pack = made.name
        if args.copy_from is not None and args.mods:
            _share_builds(packs.get(args.copy_from), args.mods, log)
    elif args.command == "pack-delete":
        packs.delete(args.name)
        log(f"Pack {args.name} deleted.")
        pack = packs.DEFAULT
    elif args.command == "group-save":
        members = list(args.mods)
        if args.add:
            from ap_modding.installation import GameInstall

            listed = {
                f"{c['id']}/{c['skin']}": c
                for c in characters(GameInstall.discover())["characters"]
            }
            wanted = [listed[a] for a in args.add if a in listed]
            members += packs.add_characters(pack, wanted, log)
        packs.save_group(pack, args.name, args.template, members)
        result = packs.update_group(pack, args.name, log)
    elif args.command == "group-delete":
        packs.delete_group(pack, args.name)
    elif args.command == "group-update":
        result = packs.update_group(pack, args.name, log)
    else:  # change-all: the settings come on stdin as one JSON line
        line = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.readline()
        result = packs.change_all(pack, args.mods, json.loads(line or "{}"), log)
    return {
        **result,
        "pack": packs.info(packs.get(pack)),
        "packs": [p.name for p in packs.list_packs()],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ap_modding.launcher_api")
    parser.add_argument(
        "command",
        choices=[
            "state",
            "apply",
            "restore",
            "launch",
            "art",
            "characters",
            "edit",
            "setup",
            "check-game",
            "live-translate",
            "update-check",
            "update-prepare",
            "english-start",
            "translation-update",
            "translation-scan",
            "translator-save",
            "translation-estimate",
            "translation-translate",
            "pack-new",
            "pack-delete",
            "group-save",
            "group-delete",
            "group-update",
            "change-all",
            "settings-spec",
        ],
    )
    parser.add_argument("--pack", default="", help="the pack (empty: My edits)")
    parser.add_argument("--name", default="", help="a pack's or a group's name")
    parser.add_argument("--copy-from", default=None, help="pack-new: copy edits of this pack")
    parser.add_argument("--template", default="", help="group-save: the template edit")
    parser.add_argument("--add", nargs="*", default=[], help="group-save: new id/skin members")
    parser.add_argument("--mods", nargs="*", default=[])
    english = parser.add_mutually_exclusive_group()
    english.add_argument("--english", action="store_true")
    english.add_argument("--english-dll", action="store_true")
    parser.add_argument("--remove", nargs="*", default=[], choices=["skirt", "tail", "fade"])
    parser.add_argument("--launch", action="store_true")
    parser.add_argument("--id", default="")
    parser.add_argument("--skin", default="")
    parser.add_argument("--file", default="")
    parser.add_argument("--provider", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--url", default="")
    parser.add_argument("--clear-key", action="store_true")
    parser.add_argument("--source", default="", help="where the translation comes from")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    os.chdir(REPO)
    import warnings

    warnings.filterwarnings("ignore")

    def log(text: str) -> None:
        for line in str(text).splitlines() or [""]:
            print("LOG " + line, flush=True)

    try:
        from ap_modding.installation import GameInstall

        if args.command == "check-game":
            print("RESULT " + json.dumps(check_game(args.file)), flush=True)
            return 0
        if args.command in ("translator-save", "translation-estimate", "translation-translate"):
            from ap_modding import translators  # no game needed

            if args.command == "translator-save":  # the key comes on stdin, never as an argument
                key = (
                    "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.readline().strip()
                )
                result = translators.save_settings(
                    args.provider, args.model, args.url, key, args.clear_key
                )
            elif args.command == "translation-estimate":
                result = translators.estimate()
            else:
                result = translators.translate_missing(log=log)
            print("RESULT " + json.dumps(result), flush=True)
            return 0
        if args.command == "translation-update":  # no game needed
            from ap_modding import translation_db

            checked = translation_db.update(log=log, source=args.source)
            print("RESULT " + json.dumps({**checked, **translation_db.status()}), flush=True)
            return 0
        if args.command in ("update-check", "update-prepare"):  # no game needed
            from ap_modding import selfupdate
            from ap_modding.version import VERSION

            if args.command == "update-check":
                result = selfupdate.check(REPO, VERSION)
            else:
                result = selfupdate.prepare(REPO, VERSION, log)
            print("RESULT " + json.dumps(result), flush=True)
            return 0
        if args.command == "settings-spec":  # what Change for all offers (no game needed)
            from ap_modding import packs

            print("RESULT " + json.dumps({"settings": packs.settings_spec()}), flush=True)
            return 0
        if args.command in PACK_COMMANDS:  # no game needed
            print("RESULT " + json.dumps(pack_command(args, log)), flush=True)
            return 0
        install = GameInstall.discover()
        if args.command == "state":
            result = state(install, args.pack)
        elif args.command == "apply":
            want = {
                "mods": args.mods,
                "english": args.english,
                "english_dll": args.english_dll,
                "remove": args.remove,
                "pack": args.pack,
            }
            result = apply(install, want, args.launch, log)
        elif args.command == "restore":
            result = restore(install, log, args.pack)
        elif args.command == "launch":
            result = launch(install, log)
        elif args.command == "characters":
            result = characters(install, log)
        elif args.command == "setup":
            result = setup(install, log, args.pack)
        elif args.command == "translation-scan":
            result = translation_scan(install, log)
        elif args.command == "english-start":  # as administrator (_start_with_english_dll)
            result = english_start(install, log)
        elif args.command == "live-translate":
            result = live_translate(install, log)
        elif args.command == "edit":
            result = edit(install, args.id, args.skin, args.file, log, pack=args.pack)
        else:
            result = export_art(install, log=log)
    except Exception as exc:  # the window shows the message
        import traceback

        log(traceback.format_exc(limit=-12))
        print("FAIL " + (str(exc) or type(exc).__name__).replace("\n", " "), flush=True)
        return 1
    print("RESULT " + json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
