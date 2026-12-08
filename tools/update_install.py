"""Transactionally update program files while preserving the entire workspace.

Usage from a newly extracted release:
  python tools/update_install.py NEW_RELEASE EXISTING_INSTALL [--dry-run]

The source release's release.json is authoritative. No path under workspace is accepted,
copied, removed, or inspected by the transaction.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath

MANIFEST = "release.json"


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def safe_relative(value: str) -> Path:
    posix = PurePosixPath(value)
    if (
        posix.is_absolute()
        or not posix.parts
        or any(part in ("", ".", "..") for part in posix.parts)
    ):
        raise ValueError(f"unsafe release path: {value!r}")
    if posix.parts[0].casefold() == "workspace":
        raise ValueError(f"release manifest may not update workspace: {value}")
    return Path(*posix.parts)


def inside(root: Path, relative: Path) -> Path:
    root = root.resolve()
    target = (root / relative).resolve()
    target.relative_to(root)
    return target


def load_manifest(root: Path, required: bool = True) -> dict | None:
    path = root / MANIFEST
    if not path.is_file():
        if required:
            raise FileNotFoundError(
                f"{path} is missing; choose an extracted AP Mod Launcher release"
            )
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("files"), list):
        raise ValueError(f"unsupported release manifest: {path}")
    seen = set()
    for entry in data["files"]:
        relative = safe_relative(entry["path"])
        key = relative.as_posix().casefold()
        if key in seen:
            raise ValueError(f"duplicate release path: {relative}")
        seen.add(key)
    return data


def verify_metadata(root: Path, manifest: dict) -> None:
    """Cheaply reject incomplete releases before hashing any existing-install files."""
    for entry in manifest["files"]:
        relative = safe_relative(entry["path"])
        path = inside(root, relative)
        if not path.is_file() or path.stat().st_size != entry["size"]:
            raise ValueError(f"release file failed verification: {relative}")


def progress(log, label: str, completed: int, total: int) -> None:
    interval = max(1, total // 20)
    if completed == total or completed % interval == 0:
        log(f"{label}: {completed}/{total}")


def install_folder(target: Path) -> Path:
    """The existing install a dropped path means: the folder itself, or, for a file dropped
    from it (usually AP Mod Launcher.exe), its folder."""
    target = target.resolve()
    if target.is_dir():
        return target
    folder = target.parent
    if target.is_file() and (
        (folder / MANIFEST).is_file() or (folder / "AP Mod Launcher.exe").is_file()
    ):
        return folder
    raise ValueError(
        f"{target} is not a launcher folder; drop the folder that holds AP Mod Launcher.exe "
        "and workspace (not a file or a shortcut) onto Update existing install.bat"
    )


def update(source: Path, target: Path, dry_run: bool = False, log=print) -> dict:
    source, target = source.resolve(), install_folder(target)
    if source == target:
        raise ValueError("source and existing install must be different folders")
    log("Reading update information...")
    manifest = load_manifest(source)
    verify_metadata(source, manifest)
    old = load_manifest(target, required=False)
    all_new_paths = [safe_relative(entry["path"]) for entry in manifest["files"]]
    expected = {safe_relative(entry["path"]): entry for entry in manifest["files"]}
    new_paths = []
    log(f"Checking existing install: 0/{len(all_new_paths)}")
    for number, relative in enumerate(all_new_paths, 1):
        path, entry = inside(target, relative), expected[relative]
        if (
            not path.is_file()
            or path.stat().st_size != entry["size"]
            or digest(path) != entry["sha256"]
        ):
            new_paths.append(relative)
        progress(log, "Checking existing install", number, len(all_new_paths))
    log(f"Verifying update files: 0/{len(new_paths)}")
    for number, relative in enumerate(new_paths, 1):
        entry = expected[relative]
        if digest(inside(source, relative)) != entry["sha256"]:
            raise ValueError(f"release file failed verification: {relative}")
        progress(log, "Verifying update files", number, len(new_paths))
    old_paths = [safe_relative(entry["path"]) for entry in old["files"]] if old else []
    obsolete = sorted(set(old_paths) - set(all_new_paths), key=lambda p: p.as_posix())
    log(
        f"AP Mod Launcher {manifest['version']}: {len(new_paths)} changed of "
        f"{len(all_new_paths)} program files"
    )
    log(f"Workspace preserved: {inside(target, Path('workspace'))}")
    for relative in new_paths:
        log(f"  replace {relative}")
    for relative in obsolete:
        log(f"  retire  {relative}")
    if dry_run:
        return {
            "version": manifest["version"],
            "replaced": len(new_paths),
            "retired": len(obsolete),
        }

    token = f"{os.getpid()}"
    staging = inside(target, Path(f".ap-update-staging-{token}"))
    backup = inside(target, Path(f".ap-update-backup-{token}"))
    if staging.exists() or backup.exists():
        raise FileExistsError("an update staging folder already exists")
    installed: list[Path] = []
    backed_up: list[Path] = []
    try:
        staging.mkdir(parents=True)
        backup.mkdir(parents=True)
        log(f"Staging update files: 0/{len(new_paths)}")
        for number, relative in enumerate(new_paths, 1):
            staged = inside(staging, relative)
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(inside(source, relative), staged)
            if digest(staged) != expected[relative]["sha256"]:
                raise OSError(f"staged file failed verification: {relative}")
            progress(log, "Staging update files", number, len(new_paths))
        staged_manifest = inside(staging, Path(MANIFEST))
        shutil.copy2(source / MANIFEST, staged_manifest)
        transaction_paths = [*new_paths, Path(MANIFEST)]
        for relative in transaction_paths:
            destination = inside(target, relative)
            saved = inside(backup, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                if destination.is_dir():
                    raise IsADirectoryError(f"program file is unexpectedly a folder: {relative}")
                saved.parent.mkdir(parents=True, exist_ok=True)
                os.replace(destination, saved)
                backed_up.append(relative)
            os.replace(inside(staging, relative), destination)
            installed.append(relative)
        for relative in obsolete:
            destination = inside(target, relative)
            if destination.is_file():
                saved = inside(backup, relative)
                saved.parent.mkdir(parents=True, exist_ok=True)
                os.replace(destination, saved)
                backed_up.append(relative)
    except Exception:
        for relative in reversed(installed):
            destination = inside(target, relative)
            if destination.is_file():
                destination.unlink()
        for relative in reversed(backed_up):
            saved = inside(backup, relative)
            if saved.is_file():
                destination = inside(target, relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                os.replace(saved, destination)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(backup, ignore_errors=True)
    return {"version": manifest["version"], "replaced": len(new_paths), "retired": len(obsolete)}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        result = update(
            args.source,
            args.target,
            args.dry_run,
            log=lambda message: print(message, flush=True),
        )
    except Exception as exc:
        print(f"Update failed: {exc}", file=sys.stderr)
        if isinstance(exc, OSError):
            print("Close AP Mod Launcher and try again.", file=sys.stderr)
        print("Your workspace was not touched.", file=sys.stderr)
        return 1
    verb = "would update" if args.dry_run else "updated"
    print(f"Successfully {verb} to {result['version']}; workspace preserved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
