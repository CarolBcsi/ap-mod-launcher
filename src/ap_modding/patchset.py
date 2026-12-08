"""Collect file changes from several sources (model mods, English patch) into one staged,
installable set: patched packs, updated catalogs (+ .hash) and a plan with checksums."""

from __future__ import annotations

import hashlib
import json
import zlib
from pathlib import Path

from ap_modding import unitycn
from ap_modding.installation import GameInstall
from ap_modding.installer import original_path
from ap_modding.metadata import decode_global_metadata, recover_bundle_key
from ap_modding.unity_access import UNITY3D_SIGNATURE
from ap_modding.yoo_manifest import Manifest, splice_pack


class GameNotUpdated(RuntimeError):
    """A game file that is not the version the game's catalog lists: right after a game
    update the catalog is new while some packs are still the old ones (an update replaces a
    pack under the same name), and the game downloads them on its next start."""

    def __init__(self, path: Path):
        super().__init__(
            f"The game has not finished updating: {path.name} is not yet the version the "
            "game lists. Switch off your edits and the English translation, press Start (or "
            "start the game from the official launcher), wait at the title screen until its "
            "download is done, close the game, then switch them on and press Start again."
        )


class PatchSet:
    def __init__(self, install: GameInstall):
        self.install = install
        self.files: dict[Path, bytes] = {}  # target -> new content
        self.manifests: dict[Path, bytes] = {}  # catalog -> working copy
        self.owners: dict[Path, str] = {}  # target -> which change wrote it
        self.notes: list[str] = []
        self._listed: dict[Path, dict] = {}  # catalog -> its packs' (size, CRC32)

    def manifest(self, path: Path) -> bytes:
        if path not in self.manifests:
            self.manifests[path] = original_path(self.install, path).read_bytes()
        return self.manifests[path]

    def _claim(self, path: Path, owner: str) -> None:
        if path in self.owners and self.owners[path] != owner:
            raise ValueError(f"{path.name} is changed by both {self.owners[path]} and {owner}")
        self.owners[path] = owner

    def splice(
        self, manifest_path: Path, pack_path: Path, replacements: dict[int, bytes], owner: str
    ):
        """Replace bundles (keyed by original offset) in a pack and update the catalog. The
        pack must be the one the game's catalog lists (GameNotUpdated otherwise)."""
        self._claim(pack_path, owner)
        pack = original_path(self.install, pack_path).read_bytes()
        if manifest_path not in self._listed:  # the original catalog, not the working copy
            original = original_path(self.install, manifest_path).read_bytes()
            self._listed[manifest_path] = Manifest.parse(original).pack_fingerprints()
        listed = self._listed[manifest_path].get(pack_path.stem)
        if listed is None:  # not waiting for a download: the game no longer uses this file
            raise RuntimeError(
                f"{pack_path.name} is not one of the game's files any more (a game update "
                "replaced it), but a build still uses it. Please report this with the "
                "launcher log (Settings > Launcher log)."
            )
        if listed != (len(pack), zlib.crc32(pack)):
            raise GameNotUpdated(pack_path)
        new_pack, new_manifest = splice_pack(
            self.manifest(manifest_path), pack_path.stem, pack, replacements
        )
        self.files[pack_path] = new_pack
        self.manifests[manifest_path] = new_manifest

    def replace(self, path: Path, data: bytes, owner: str) -> None:
        """Replace a whole file without touching any catalog."""
        self._claim(path, owner)
        self.files[path] = data

    def stage(self, out_dir: Path, selection: dict) -> dict:
        root = self.install.root
        outputs = dict(self.files)
        for path, data in self.manifests.items():
            outputs[path] = data
            outputs[path.with_suffix(".hash")] = hashlib.md5(data).hexdigest().encode()
        plan = {"mod": " + ".join(selection_names(selection)), "selection": selection, "files": []}
        out_dir.mkdir(parents=True, exist_ok=True)
        for target, new in outputs.items():
            original = original_path(self.install, target).read_bytes()
            if original == new:
                continue
            rel = target.relative_to(root).as_posix()
            staged = out_dir / rel
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(new)
            plan["files"].append(
                {
                    "path": rel,
                    "sha256_original": hashlib.sha256(original).hexdigest(),
                    "sha256_new": hashlib.sha256(new).hexdigest(),
                    "bytes": len(new),
                }
            )
        (out_dir / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
        return plan


def selection_names(selection: dict) -> list[str]:
    names = list(selection.get("mods", []))
    if len(names) > 3:
        names = [f"{len(names)} model mods"]
    if selection.get("english"):
        names.append("English")
    names += ["no transparency" if k == "fade" else f"no {k}s" for k in selection.get("remove", [])]
    return names or ["nothing"]


def _build_bundle(job) -> bytes:
    """Compress and encrypt one bundle (the slow part: the cipher walks every LZ4 sequence)."""
    template, key, nodes = job
    cipher = unitycn.BlockCipher(template.cn_blob, key, UNITY3D_SIGNATURE)
    return unitycn.build(template, cipher, nodes)


def rebuild_bundles(loader, refs, workers: int = 0) -> dict:
    """Re-encrypt every bundle whose objects were modified in the loader's environments.

    The modified files are written out here (the objects live in this process); compressing
    and encrypting them runs on several processes at once (the same result, much sooner)."""
    import dataclasses
    import multiprocessing
    import os
    import sys
    from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

    install = loader.install
    key = recover_bundle_key(decode_global_metadata(install.metadata_path))

    def jobs():
        for ref in refs:
            env = loader.bundle(ref)
            template = unitycn.parse(ref.read(install))
            bundle_file = getattr(env, "file", None) or next(iter(env.files.values()))
            nodes = []
            for node in template.nodes:
                f = bundle_file.files[node.path]
                data = f.save() if hasattr(f, "save") else bytes(f.bytes)
                nodes.append((node.path, node.flags, data))
            yield ref, (dataclasses.replace(template, raw_blocks=[]), key, nodes)

    refs = list(refs)
    workers = workers or max(1, min(8, (os.cpu_count() or 2) - 1))
    if workers == 1 or len(refs) < 8:
        return {ref: _build_bundle(job) for ref, job in jobs()}
    windowless = Path(sys.executable).with_name("pythonw.exe")
    if windowless.exists() and sys.prefix == sys.base_prefix:  # no console windows (not a venv)
        multiprocessing.set_executable(str(windowless))
    out, running = {}, {}
    with ProcessPoolExecutor(workers) as pool:
        for ref, job in jobs():  # a few bundles in flight at a time: memory stays small
            running[pool.submit(_build_bundle, job)] = ref
            if len(running) >= workers * 3:
                done, _ = wait(running, return_when=FIRST_COMPLETED)
                for future in done:
                    out[running.pop(future)] = future.result()
        for future, ref in running.items():
            out[ref] = future.result()
    return out
