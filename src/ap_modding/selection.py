"""Build one installable set from any combination of model mods plus the English layer."""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path

from ap_modding import translation_db
from ap_modding.assets import AssetLoader
from ap_modding.catalog import BundleRef, current_manifest
from ap_modding.english import apply_english, resolve
from ap_modding.installation import GameInstall
from ap_modding.modbuild import ModBuilder
from ap_modding.patchset import PatchSet, rebuild_bundles

WORKSPACE = Path("workspace")
DEFAULT_CATALOG = WORKSPACE / "catalog.sqlite"
DEFAULT_MODS = WORKSPACE / "mods"
DEFAULT_STAGING = WORKSPACE / "staging" / "current"
DEFAULT_MODEL_CACHE = WORKSPACE / "cache" / "model-builds"
# Stored with every build: a build made by an older version of these tools is never reused
# (raise it whenever the files the builder writes change).
BUILDER = 6


def list_mods(mods_dir: Path = DEFAULT_MODS) -> list[Path]:
    """Every edit (mod folder); not the editor's half-swapped <name>.saving / <name>.old."""
    return sorted(
        p
        for p in Path(mods_dir).glob("*")
        if (p / "mod.json").exists() and p.suffix not in (".saving", ".old")
    )


def edited_parts(mod: dict) -> set[str]:
    """Parts a mod changes (not merely shows): edits, jiggle bones and skirt go to the outfit."""
    parts = {e["part"] for e in mod.get("edits", [])}
    if mod.get("jiggle") or mod.get("skirt_length"):
        parts |= {p for p in mod.get("parts", []) if "_cloth_" in p}
    return parts


def share_parts(builder, owners: dict, log=print) -> None:
    """Two mods may not change the same outfit. Face and hair parts are shared by a
    character's skins: the first mod that changes one keeps it, later ones leave it."""
    mod = builder.mod
    for part in sorted(edited_parts(mod) & set(owners)):
        if "_cloth_" in part:
            raise ValueError(f"{builder.dir.name} and {owners[part]} both change {part}")
        mod["edits"] = [e for e in mod["edits"] if e["part"] != part]
        mod.get("present_meshes", {}).pop(part, None)
        name = part.rsplit("/", 1)[-1].replace("_lod0.asset", "")
        log(f"  {name} is shared with {owners[part]}: using that mod's version")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _model_source_key(builder: ModBuilder) -> str:
    """Content key for one effective edit after shared parts/global switches are resolved."""
    digest = hashlib.sha256(f"model-builder-{BUILDER}\0".encode())
    digest.update(json.dumps(builder.mod, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    files = sorted({e.get("file") for e in builder.mod.get("edits", []) if e.get("file")})
    for relative in files:
        digest.update(b"\0" + relative.encode("utf-8") + b"\0")
        with (builder.dir / relative).open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
    return digest.hexdigest()


def _cache_slot(name: str, cache_root: Path = DEFAULT_MODEL_CACHE) -> Path:
    # Edit names may contain path punctuation; a digest also prevents case collisions.
    return Path(cache_root) / hashlib.sha256(name.encode("utf-8")).hexdigest()[:24]


def _ref_record(ref: BundleRef) -> dict:
    return {
        "src": ref.src,
        "pack": ref.pack,
        "offset": ref.offset,
        "size": ref.size,
    }


def _record_ref(record: dict) -> BundleRef:
    src, pack = record["src"], record["pack"]
    if src not in ("buildin", "cache") or pack != Path(pack).name:
        raise ValueError("unsafe bundle reference in model cache")
    return BundleRef(src, pack, int(record["offset"]), int(record["size"]))


def _load_model_cache(install: GameInstall, slot: Path, source_key: str) -> dict | None:
    """Previously rebuilt bundles, only if inputs and their original game bytes still match."""
    try:
        meta = json.loads((slot / "cache.json").read_text(encoding="utf-8"))
        if meta.get("schema") != 1 or meta.get("source") != source_key:
            return None
        out = {}
        for item in meta["bundles"]:
            ref = _record_ref(item["ref"])
            if _sha256(ref.read(install)) != item["original_sha256"]:
                return None
            name = item["file"]
            if name != Path(name).name or not name.startswith("bundle-"):
                return None
            data = (slot / name).read_bytes()
            if len(data) != item["bytes"] or _sha256(data) != item["sha256"]:
                return None
            out[ref] = data
        return out
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _save_model_cache(
    install: GameInstall, slot: Path, source_key: str, bundles: dict[BundleRef, bytes]
) -> None:
    """Replace one edit's disposable cache only after its complete new copy is written."""
    slot.parent.mkdir(parents=True, exist_ok=True)
    temporary = slot.with_name(slot.name + ".saving")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir()
    records = []
    ordered = sorted(bundles.items(), key=lambda item: tuple(_ref_record(item[0]).values()))
    for i, (ref, data) in enumerate(ordered):
        name = f"bundle-{i:04d}.bin"
        (temporary / name).write_bytes(data)
        records.append(
            {
                "ref": _ref_record(ref),
                "file": name,
                "bytes": len(data),
                "sha256": _sha256(data),
                "original_sha256": _sha256(ref.read(install)),
            }
        )
    (temporary / "cache.json").write_text(
        json.dumps({"schema": 1, "source": source_key, "bundles": records}, indent=2),
        encoding="utf-8",
    )
    if slot.exists():
        shutil.rmtree(slot)
    temporary.replace(slot)


def _log_report(builder: ModBuilder, log=print) -> None:
    for note in builder.report.meshes:
        flags = ", ".join(
            k if isinstance(note[k], bool) else f"{k} {note[k]}"
            for k in ("moved", "skinned", "removed")
            if k in note
        )
        log(f"  {note['part']}: {note['mesh']} ({flags})")
    for note in builder.report.notes:
        log(f"  {note}")


def _build_one_cached(
    install: GameInstall,
    catalog: Path,
    planned: ModBuilder,
    cache_name: str,
    log=print,
) -> dict[BundleRef, bytes]:
    """Build one edit against originals, or reuse its validated encrypted bundles."""
    source_key = _model_source_key(planned)
    slot = _cache_slot(cache_name)
    cached = _load_model_cache(install, slot, source_key)
    if cached is not None:
        log(f"Reusing unchanged {cache_name} ({len(cached)} bundles).")
        return cached
    loader = AssetLoader(install, catalog)
    builder = ModBuilder(loader, planned.dir, copy.deepcopy(planned.mod))
    log(f"Building {cache_name} ...")
    builder.build()
    _log_report(builder, log)
    refs = builder.save_trees()
    log(f"Re-encrypting {len(refs)} bundles for {cache_name} ...")
    bundles = rebuild_bundles(loader, refs)
    try:  # Cache failure must never prevent a correct build/install.
        _save_model_cache(install, slot, source_key, bundles)
    except OSError as exc:
        log(f"  Could not save build cache: {exc}")
    return bundles


def _overlap_groups(built: list[tuple[str, dict]]) -> list[list[int]]:
    """Edits that change the same game bundle, grouped (indices into `built`, in their
    order; also through a third edit); an edit sharing nothing is a group of its own."""
    parent = list(range(len(built)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict = {}  # bundle -> the first edit that changes it
    for i, (_, bundles) in enumerate(built):
        for ref in bundles:
            if ref in first:
                parent[root(i)] = root(first[ref])
            else:
                first[ref] = i
    groups: dict[int, list[int]] = {}
    for i in range(len(built)):
        groups.setdefault(root(i), []).append(i)
    return sorted(groups.values())


def _build_together_cached(
    install: GameInstall, catalog: Path, planned: list[tuple[str, ModBuilder]], log=print
) -> dict[BundleRef, bytes]:
    """Edits sharing game bundles, built together, then reused while none of them (nor
    the original game bundles) changed."""
    digest = hashlib.sha256(b"together\0")
    for name, builder in planned:
        digest.update(f"{name}\0{_model_source_key(builder)}\0".encode())
    names = " + ".join(name for name, _ in planned)
    slot = _cache_slot("together: " + names)
    cached = _load_model_cache(install, slot, digest.hexdigest())
    if cached is not None:
        log(f"Reusing unchanged {names}, built together ({len(cached)} bundles).")
        return cached
    bundles = _build_together(install, catalog, planned, log)
    try:  # Cache failure must never prevent a correct build/install.
        _save_model_cache(install, slot, digest.hexdigest(), bundles)
    except OSError as exc:
        log(f"  Could not save build cache: {exc}")
    return bundles


def _build_together(
    install: GameInstall, catalog: Path, planned: list[tuple[str, ModBuilder]], log=print
) -> dict[BundleRef, bytes]:
    """Edits that modify objects in the same Unity bundle, built on one loader."""
    loader = AssetLoader(install, catalog)
    builders = []
    for name, source in planned:
        log(f"Building {name} ...")
        builder = ModBuilder(loader, source.dir, copy.deepcopy(source.mod))
        builder.build()
        _log_report(builder, log)
        builders.append(builder)
    refs = set()
    for builder in builders:
        refs |= builder.save_trees()
    log(f"Re-encrypting {len(refs)} shared bundles ...")
    return rebuild_bundles(loader, refs)


def _combine(
    install: GameInstall,
    catalog: Path,
    planned: list[tuple[str, ModBuilder]],
    built: list[tuple[str, dict]],
    log=print,
    together=_build_together_cached,
) -> dict[BundleRef, bytes]:
    """All rebuilt bundles of the selection. Edits sharing a game bundle are built
    together; only those, so one overlap (e.g. two outfits of the player) does not build
    every other edit again."""
    out: dict[BundleRef, bytes] = {}
    for group in _overlap_groups(built):
        if len(group) == 1:
            bundles = built[group[0]][1]
        else:
            members = [planned[i] for i in group]
            log("Shared game bundles; building together: " + ", ".join(n for n, _ in members))
            bundles = together(install, catalog, members, log)
        if set(bundles) & set(out):  # cannot happen; if it does, the old way: all at once
            log("Shared game bundles across groups; building all edits together")
            return _build_together(install, catalog, planned, log)
        out.update(bundles)
    return out


def build_selection(
    install: GameInstall,
    mod_dirs: list[Path],
    english: bool,
    staging: Path = DEFAULT_STAGING,
    catalog: Path = DEFAULT_CATALOG,
    log=print,
    remove: tuple = (),
    translation: tuple[Path, Path] = (translation_db.PROGRAM_DIR, translation_db.WORKSPACE_DIR),
) -> dict:
    """remove: "skirt" and/or "tail" to take them off every mod in this selection, "fade"
    to keep every character visible when the camera looks up from below. translation: the
    shipped and the downloaded translation folders (the newer copy is used)."""
    loader = AssetLoader(install, catalog)
    patch = PatchSet(install)
    planned: list[tuple[str, ModBuilder]] = []
    parts_owner = {}
    for mod_dir in mod_dirs:
        builder = ModBuilder(loader, mod_dir)
        # Character Transparency is the launcher's one switch (below), never set per edit
        builder.mod.pop("remove_fade", None)
        for keyword in remove:
            if keyword != "fade":
                builder.mod[f"remove_{keyword}"] = True
        share_parts(builder, parts_owner, log)
        for part in edited_parts(builder.mod):
            parts_owner.setdefault(part, mod_dir.name)
        planned.append((mod_dir.name, builder))
    if "fade" in remove:  # One global switch, independent of editable body types.
        everyone = ModBuilder(
            loader,
            None,
            {"name": "no transparency", "parts": [], "edits": [], "remove_fade": True},
        )
        planned.append(("global transparency settings", everyone))
    if planned:
        built = [
            (name, _build_one_cached(install, catalog, builder, name, log))
            for name, builder in planned
        ]
        new_bundles = _combine(install, catalog, planned, built, log)
        packs: dict = {}
        for ref, data in new_bundles.items():
            packs.setdefault(ref.file(install), {})[ref.offset] = data
        for target, replacements in packs.items():
            patch.splice(current_manifest(install), target, replacements, owner="model mods")
    used = ""
    if english:
        program, downloaded = translation
        status = resolve(install, program, downloaded)
        db = translation_db.load(program, downloaded, log) if status.enabled else None
        if db is None:
            raise RuntimeError(status.reason)
        used = translation_db.fingerprint(program, downloaded)
        local = f" and {db.local:,} lines translated on this PC" if db.local else ""
        log(f"Applying the English translation {db.version}{local} ...")
        apply_english(install, db, patch, log=log, loader=loader, cache=downloaded)
    if staging.exists():
        shutil.rmtree(staging)
    selection = {
        "mods": [d.name for d in mod_dirs],
        "english": english,
        "remove": list(remove),
        "builder": BUILDER,
        "translation": used,  # the translation version (a new one means building again)
    }
    plan = patch.stage(staging, selection)
    log(f"Staged {len(plan['files'])} files.")
    return plan
