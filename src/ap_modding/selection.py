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


# mod.json fields that do not change what is built: the edit's name, when it was saved and
# its .blend (two copies of an edit, e.g. in two packs, differ only there)
NOT_BUILT = ("name", "created", "source_blend")


def _content_key(builder) -> str:
    """Like _model_source_key, without NOT_BUILT: the same for every copy of an edit."""
    from types import SimpleNamespace

    mod = {k: v for k, v in builder.mod.items() if k not in NOT_BUILT}
    return _model_source_key(SimpleNamespace(dir=builder.dir, mod=mod))


def _remember_content(slot: Path, content: str) -> None:
    """Note the content key in a cache made before content keys (so copies find it)."""
    meta_file = slot / "cache.json"
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        if meta.get("content") == content:
            return
        meta["content"] = content
        temporary = meta_file.with_suffix(".json.saving")
        temporary.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        temporary.replace(meta_file)
    except (OSError, ValueError):
        pass  # only a shortcut for copies


class _InCatalog:
    """Whether bundles are where the game's catalog has them now (the catalog is read again
    after every game update). A game update can move assets to a new pack and leave the old
    pack on disk unchanged: a build cached from the old pack must not be used then (the game
    no longer reads it). Packs are looked up once each."""

    def __init__(self, catalog: Path):
        self.catalog = Path(catalog)
        self.known: dict[str, set] = {}

    def __call__(self, refs) -> bool:
        refs = list(refs)
        new = sorted({ref.pack for ref in refs} - self.known.keys())
        if new:
            if not self.catalog.is_file():
                return False
            import sqlite3

            db = sqlite3.connect(self.catalog)
            try:
                for start in range(0, len(new), 500):
                    chunk = new[start : start + 500]
                    found = {pack: set() for pack in chunk}
                    rows = db.execute(
                        "SELECT src, pack, offset, size FROM bundle WHERE pack IN "
                        f"({','.join('?' * len(chunk))})",
                        chunk,
                    )
                    for src, pack, offset, size in rows:
                        found[pack].add((src, offset, size))
                    self.known.update(found)
            finally:
                db.close()
        return all((ref.src, ref.offset, ref.size) in self.known[ref.pack] for ref in refs)


def _reuse(
    install: GameInstall, slot: Path, source_key: str, content: str, current=None
) -> tuple[dict | None, bool]:
    """Bundles for this build from its own cache, else from a cache of the same content
    (copied into its own). (bundles or None, whether copied). current: _InCatalog, to
    reuse only builds of bundles the game still reads."""
    cached = _load_model_cache(install, slot, source_key, current)
    if cached is not None:
        _remember_content(slot, content)
        return cached, False
    if slot.parent.is_dir():
        for other in sorted(slot.parent.iterdir()):
            if other == slot or other.name.endswith(".saving"):
                continue
            try:
                meta = json.loads((other / "cache.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if meta.get("content") != content:
                continue
            bundles = _load_model_cache(install, other, meta.get("source", ""), current)
            if bundles is None:
                continue
            try:
                _save_model_cache(install, slot, source_key, bundles, content)
            except OSError:
                pass
            return bundles, True
    return None, False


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


def _load_model_cache(
    install: GameInstall, slot: Path, source_key: str, current=None
) -> dict | None:
    """Previously rebuilt bundles, only if inputs and their original game bytes still match
    (and, with current, the bundles are still where the game's catalog has them)."""
    try:
        meta = json.loads((slot / "cache.json").read_text(encoding="utf-8"))
        if meta.get("schema") != 1 or meta.get("source") != source_key:
            return None
        if current is not None and not current(_record_ref(i["ref"]) for i in meta["bundles"]):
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
    install: GameInstall,
    slot: Path,
    source_key: str,
    bundles: dict[BundleRef, bytes],
    content: str = "",
) -> None:
    """Replace one edit's disposable cache only after its complete new copy is written.
    content: its _content_key, so copies of the edit can use it too."""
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
    meta = {"schema": 1, "source": source_key, "bundles": records}
    if content:
        meta["content"] = content
    (temporary / "cache.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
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
    bundle_workers: int | None = None,
) -> dict[BundleRef, bytes]:
    """Build one edit against originals, or reuse its validated encrypted bundles.
    bundle_workers: processes re-encrypting its bundles (None: as many as fit)."""
    source_key, content = _model_source_key(planned), _content_key(planned)
    slot = _cache_slot(_cache_name(cache_name, planned))
    cached, copied = _reuse(install, slot, source_key, content, _InCatalog(catalog))
    if cached is not None:
        how = "the same build of" if copied else "unchanged"
        log(f"Reusing {how} {cache_name} ({len(cached)} bundles).")
        return cached
    loader = AssetLoader(install, catalog)
    builder = ModBuilder(loader, planned.dir, copy.deepcopy(planned.mod))
    log(f"Building {cache_name} ...")
    builder.build()
    _log_report(builder, log)
    refs = builder.save_trees()
    log(f"Re-encrypting {len(refs)} bundles for {cache_name} ...")
    bundles = rebuild_bundles(loader, refs, workers=bundle_workers)
    try:  # Cache failure must never prevent a correct build/install.
        _save_model_cache(install, slot, source_key, bundles, content)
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


def _together_keys(planned: list[tuple[str, ModBuilder]]) -> tuple[Path, str, str]:
    """The cache of edits built together: its folder, source key and content key."""
    digest = hashlib.sha256(b"together\0")
    content = hashlib.sha256(b"together\0")  # the same for copies (another pack)
    for name, builder in planned:
        digest.update(f"{name}\0{_model_source_key(builder)}\0".encode())
        content.update(f"{_content_key(builder)}\0".encode())
    slot = _cache_slot("together: " + " + ".join(_cache_name(n, b) for n, b in planned))
    return slot, digest.hexdigest(), content.hexdigest()


def remember_contents(
    install: GameInstall, mod_dirs: list[Path], remove: tuple = (), catalog: Path = DEFAULT_CATALOG
) -> int:
    """Note the content key in the caches of these edits (and of those built together), so
    their copies (a new pack) reuse the builds at once; caches made before content keys
    get it only when used otherwise. remove: the switches they were built with. Returns
    how many caches it noted."""
    loader = AssetLoader(install, catalog)
    planned = _plan(loader, mod_dirs, tuple(r for r in remove if r != "fade"), lambda _: None)
    noted, refs = 0, []
    for name, builder in planned:
        slot = _cache_slot(_cache_name(name, builder))
        try:
            meta = json.loads((slot / "cache.json").read_text(encoding="utf-8"))
            built = {_record_ref(b["ref"]): b"" for b in meta.get("bundles", [])}
        except (OSError, ValueError, KeyError):
            meta, built = {}, {}
        if meta.get("source") != _model_source_key(builder):
            refs.append((name, {}))
            continue
        _remember_content(slot, _content_key(builder))
        noted += 1
        refs.append((name, built))
    for group in _overlap_groups(refs):
        if len(group) < 2:
            continue
        slot, digest, content = _together_keys([planned[i] for i in group])
        try:
            meta = json.loads((slot / "cache.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if meta.get("source") == digest:
            _remember_content(slot, content)
            noted += 1
    return noted


def _build_together_cached(
    install: GameInstall, catalog: Path, planned: list[tuple[str, ModBuilder]], log=print
) -> dict[BundleRef, bytes]:
    """Edits sharing game bundles, built together, then reused while none of them (nor
    the original game bundles) changed."""
    slot, digest, content = _together_keys(planned)
    names = " + ".join(name for name, _ in planned)
    cached, copied = _reuse(install, slot, digest, content, _InCatalog(catalog))
    if cached is not None:
        how = "the same build of" if copied else "unchanged"
        log(f"Reusing {how} {names}, built together ({len(cached)} bundles).")
        return cached
    bundles = _build_together(install, catalog, planned, log)
    try:  # Cache failure must never prevent a correct build/install.
        _save_model_cache(install, slot, digest, bundles, content)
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


def _plan(loader, mod_dirs: list[Path], remove: tuple, log=print) -> list[tuple[str, ModBuilder]]:
    """The effective edits of a selection, in order (shared parts resolved, global switches
    applied). The parallel workers plan the same way, so their cache keys match."""
    planned: list[tuple[str, ModBuilder]] = []
    parts_owner: dict = {}
    for mod_dir in mod_dirs:
        builder = ModBuilder(loader, mod_dir)
        # Character Transparency is the launcher's one switch (below), never set per edit
        builder.mod.pop("remove_fade", None)
        for keyword in remove:  # an edit can keep its skirt or tail (the editor's Clothes)
            if keyword != "fade" and not builder.mod.get(f"keep_{keyword}"):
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
    return planned


def _cache_name(name: str, builder) -> str:
    """Which cache an edit uses: an edit in workspace/mods by its name (as always); an edit
    elsewhere (a pack's own copy) by its folder, so the same character in two packs keeps
    two caches."""
    folder = getattr(builder, "dir", None)
    if folder is None or not (Path(folder) / "mod.json").exists():
        return name  # not an edit folder (the transparency switch has Path("."))
    folder = Path(folder).resolve()
    if folder.parent == DEFAULT_MODS.resolve():
        return name
    return folder.as_posix()


def build_workers(wanted: int | None = None) -> int:
    """Edits built at once: each build takes one core and up to ~1.5 GB of memory."""
    if wanted:
        return max(1, wanted)
    import os

    cores = max(1, (os.cpu_count() or 2) // 2)
    free_gb = 8.0
    try:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        status = Status()
        status.dwLength = ctypes.sizeof(Status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            free_gb = status.ullAvailPhys / 2**30
    except (AttributeError, OSError):  # not Windows: assume enough
        pass
    return max(1, min(6, cores, int((free_gb - 1.0) / 1.5)))


def _build_worker(job: tuple) -> tuple[str, list[str]]:
    """Worker process: plan the selection exactly as build_selection does, build edit
    number `index` into its cache. The main process then reuses it."""
    import warnings

    warnings.filterwarnings("ignore")
    root, catalog, mod_dirs, remove, index, cwd = job
    import os

    os.chdir(cwd)  # workspace paths are relative to the launcher folder
    lines: list[str] = []
    name = f"edit {index + 1}"
    try:
        install = GameInstall(Path(root))
        planned = _plan(AssetLoader(install, Path(catalog)), mod_dirs, remove, lambda _: None)
        name, builder = planned[index]
        # several edits run at once: each re-encrypts with 2 processes, not one per core
        _build_one_cached(install, Path(catalog), builder, name, lines.append, bundle_workers=2)
    except Exception as exc:  # the main process builds it again, one by one
        lines.append(f"could not build {name} here ({exc}); building it afterwards")
    return name, lines


def _build_missing_in_parallel(
    install: GameInstall,
    catalog: Path,
    mod_dirs: list[Path],
    remove: tuple,
    planned: list[tuple[str, ModBuilder]],
    log=print,
    workers: int | None = None,
) -> None:
    """Build the edits without a valid cache several at a time (each in its own process).
    Anything that fails here is simply built afterwards in the usual one-by-one pass."""
    current = _InCatalog(catalog)
    missing = [
        i
        for i, (name, builder) in enumerate(planned)
        if _reuse(
            install,
            _cache_slot(_cache_name(name, builder)),
            _model_source_key(builder),
            _content_key(builder),
            current,
        )[0]
        is None
    ]
    workers = min(build_workers(workers), len(missing))
    if workers < 2:
        return
    import multiprocessing
    import os
    import sys
    from concurrent.futures import ProcessPoolExecutor, as_completed

    windowless = Path(sys.executable).with_name("pythonw.exe")
    if windowless.exists() and sys.prefix == sys.base_prefix:  # no console window per worker
        multiprocessing.set_executable(str(windowless))
    log(f"Building {len(missing)} edits, {workers} at a time ...")
    cwd = os.getcwd()
    jobs = [
        (str(install.root), str(Path(catalog).resolve()), mod_dirs, tuple(remove), i, cwd)
        for i in missing
    ]
    with ProcessPoolExecutor(workers) as pool:
        futures = [pool.submit(_build_worker, job) for job in jobs]
        for done, future in enumerate(as_completed(futures), 1):
            try:
                name, lines = future.result()
            except Exception as exc:  # a worker died: that edit is built afterwards
                name, lines = None, [f"a build process stopped ({exc}); building it afterwards"]
            for line in lines:
                if not line.startswith(("Building ", "Re-encrypting ", "  ")):
                    log("  " + line)
            log(f"Edits built: {done} of {len(missing)}" + (f" ({name})" if name else ""))


def build_selection(
    install: GameInstall,
    mod_dirs: list[Path],
    english: bool,
    staging: Path = DEFAULT_STAGING,
    catalog: Path = DEFAULT_CATALOG,
    log=print,
    remove: tuple = (),
    translation: tuple[Path, Path] = (translation_db.PROGRAM_DIR, translation_db.WORKSPACE_DIR),
    workers: int | None = None,
    pack: str = "",
) -> dict:
    """remove: "skirt" and/or "tail" to take them off every mod in this selection, "fade"
    to keep every character visible when the camera looks up from below. translation: the
    shipped and the downloaded translation folders (the newer copy is used). workers: how
    many edits are built at once (None: as many as this PC manages, 1: one by one)."""
    loader = AssetLoader(install, catalog)
    patch = PatchSet(install)
    planned = _plan(loader, mod_dirs, remove, log)
    if planned:
        _build_missing_in_parallel(install, catalog, mod_dirs, remove, planned, log, workers)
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
    if pack:  # a pack's edits (My edits: none, as before packs)
        selection["pack"] = pack
    plan = patch.stage(staging, selection)
    log(f"Staged {len(plan['files'])} files.")
    return plan
