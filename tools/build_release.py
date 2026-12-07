"""Build the AP Mod Launcher release: one folder and one zip with everything needed to edit
characters and play with the edits, but no game files (characters are built from the
player's own game on first use).

  python tools/build_release.py [--version 0.9.9] [--blender BLENDER_FOLDER] [--dist OUT]

Contents: AP Mod Launcher.exe (+ launcher/), a standalone Python 3.13 with the project's
dependencies (python/), the mod tools (src/), the editor scripts and a portable Blender
(blender/), the English translation database (translation/), the in-game English DLL built
from dll/ with its source (english-dll/), the character names (workspace/), README.txt and
the licences.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
_version_ns: dict = {}
exec((REPO / "src" / "ap_modding" / "version.py").read_text(encoding="utf-8"), _version_ns)
VERSION = _version_ns["VERSION"]
BLENDER_SCRIPTS = (
    "ap_mod_tools.py",
    "ap_editor.py",
    "prepare_character.py",
    "open_character.py",
    "bake_walk.py",
    "apply_preset.py",
    "edit_settings.py",
    "validate_character.py",
)
BLENDER_SKIP = ("blender.pdb",)  # debug symbols (blender.exe links every DLL: keep them)
# The bundled runtime, pinned so that it stays byte for byte the same from release to
# release: the launcher's updates then only download the update zip (no python/ in it).
# Change these only on purpose (an update after that downloads the full zip once).
PYTHON = "3.13.16"
RUNTIME = (
    "numpy==2.5.5",
    "pycryptodome==4.7.0",
    "UnityPy==1.25.4",
    "archspec==0.2.8",
    "astc-encoder-py==0.1.12",
    "attrs==26.1.0",
    "brotli==1.2.1",
    "etcpak==0.9.15",
    "fmod-toolkit==0.1.3",
    "fsspec==2026.9.0",
    "lz4==4.4.5",
    "pillow==13.0.0",
    "pyfmodex==0.7.2",
    "texture2ddecoder==1.0.6",
    "tpk-ar==0.2.4",
)
RUNTIMES = ("python/", "blender/app/")  # not in the update zip (selfupdate.py)
LAUNCHER_FILES = (  # the launcher's source ships with it (GNU AGPLv3, launcher/LICENSE)
    "App.cs",
    "Overlay.cs",
    "Packs.cs",
    "MainWindow.xaml",
    "app.manifest",
    "build.ps1",
    "App.ico",
    "LICENSE",
)
FMOD_STUB = '''"""Stand-in for fmod_toolkit in AP Mod Launcher.

UnityPy imports fmod_toolkit for audio export, which these tools never use. The real
package loads the FMOD library (proprietary, under its own licence), which is not shipped.
"""

__version__ = "0.0-stub"


def _unavailable(*args, **kwargs):
    raise RuntimeError("Audio export is not available in AP Mod Launcher (no FMOD library).")


get_pyfmodex_system_instance = raw_to_wav = sound_to_wav = subsound_to_wav = _unavailable
'''


def run(*cmd: str, cwd: Path | None = None) -> str:
    print("  >", " ".join(cmd))
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}  # not the dev venv
    proc = subprocess.run(
        cmd, capture_output=True, text=True, cwd=cwd or Path.home(), env=env, check=False
    )
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed:\n{proc.stdout}\n{proc.stderr}")
    return proc.stdout.strip()


def copy_python(out: Path) -> None:
    """A relocatable CPython 3.13 (python-build-standalone, via uv) with the dependencies."""
    run("uv", "python", "install", PYTHON)
    exe = Path(run("uv", "python", "find", "--managed-python", "--no-project", PYTHON))
    if "uv" not in exe.parts or exe.parent.name == "Scripts":
        raise RuntimeError(f"expected uv's standalone Python, got {exe}")
    shutil.copytree(exe.parent, out, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (out / "EXTERNALLY-MANAGED").unlink(missing_ok=True)
    for marker in out.glob("Lib/EXTERNALLY-MANAGED"):
        marker.unlink()
    run(
        "uv", "pip", "install", "--break-system-packages", "--python", str(out / "python.exe"),
        *RUNTIME,
    )  # fmt: skip
    # the packages' command-line launchers hold this build's folder in them (so they changed
    # with every release); the tools never use them
    for launcher in (out / "Scripts").glob("*.exe"):
        launcher.unlink()
    for record in (out / "Lib" / "site-packages").glob("*.dist-info/RECORD"):
        lines = record.read_text(encoding="utf-8").splitlines(keepends=True)
        record.write_text(
            "".join(line for line in lines if not line.startswith("../../Scripts/")),
            encoding="utf-8",
        )
    site = out / "Lib" / "site-packages"
    for package in ("fmod_toolkit", "pyfmodex"):  # FMOD's library: not ours to ship, never used
        shutil.rmtree(site / package, ignore_errors=True)
    (site / "fmod_toolkit").mkdir()
    (site / "fmod_toolkit" / "__init__.py").write_text(FMOD_STUB, encoding="utf-8")
    run(
        str(out / "python.exe"),
        "-c",
        "import UnityPy, fmod_toolkit; print(fmod_toolkit.__version__)",
    )
    if list(out.rglob("*fmod*.dll")):
        raise RuntimeError("an FMOD library is still in the Python copy")
    for cache in out.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)


def copy_blender(source: Path, out: Path) -> None:
    def skip(folder, names):
        return [n for n in names if n in BLENDER_SKIP or n.endswith(".lib") or n == "__pycache__"]

    shutil.copytree(source, out, ignore=skip)
    (out / "portable").mkdir(exist_ok=True)  # Blender keeps its settings here, not in AppData


CLIENT = "JP 1.0.2 (game 1.0.0.16, revision 3273853)"  # the build dll/ supports
DLL_SOURCES = ("build.zig", "build.zig.zon", "config.zon", "LICENSE", "NOTICE", "README.md")


def zig() -> str:
    """Zig 0.16.0: ZIG, the copy in build-tools/, or one on the PATH."""
    found = os.environ.get("ZIG")
    if found:
        return found
    local = REPO / "build-tools" / "zig-x86_64-windows-0.16.0" / "zig.exe"
    return str(local) if local.is_file() else "zig"


def build_ingame(out: Path) -> None:
    """The in-game English: dll/ (our fork of the Azur EN Patch, GNU AGPLv3) tested and built,
    with 3dmloader, the licences, its complete source and ingame.json (what the launcher
    checks before it loads them)."""
    source = REPO / "dll"
    run(zig(), "build", "test", cwd=source)
    run(zig(), "build", "dll", "-Doptimize=ReleaseSmall", cwd=source)
    out.mkdir()
    shutil.copy2(source / "zig-out" / "bin" / "ap-english.dll", out / "ap-english.dll")
    loader = source / "vendor" / "3dmloader"
    shutil.copy2(loader / "3dmloader.dll", out / "3dmloader.dll")
    for name in ("LICENSE", "NOTICE", "README.md"):
        shutil.copy2(source / name, out / name)
    (out / "3dmloader").mkdir()
    for name in ("LICENSE.GPL.txt", "COPYING.txt", "AUTHORS.txt", "PROVENANCE.md"):
        shutil.copy2(loader / name, out / "3dmloader" / name)
    with zipfile.ZipFile(out / "ap-english-source.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        files = [source / name for name in DLL_SOURCES]
        for folder in ("src", "assets", "vendor"):
            files += [f for f in sorted((source / folder).rglob("*")) if f.is_file()]
        for path in files:
            archive.write(path, path.relative_to(source).as_posix())
    sys.path.insert(0, str(REPO / "src"))
    from ap_modding import english_dll

    info = {
        "version": VERSION,
        "client": CLIENT,
        "dll_sha256": _sha256(out / "ap-english.dll"),
        "loader_sha256": _sha256(out / "3dmloader.dll"),
    }
    if info["loader_sha256"] != english_dll.LOADER_SHA256:
        raise RuntimeError("dll/vendor/3dmloader/3dmloader.dll is not the pinned loader build")
    (out / "ingame.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    english_dll.shipped(out)  # what the launcher checks
    print(f"  ap-english.dll {info['dll_sha256'][:12]} for {CLIENT}")


def _sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def write_manifest(root: Path, version: str) -> Path:
    """Hash every program-owned file. Workspace is deliberately outside the update set."""
    files = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name == "release.json":
            continue
        relative = path.relative_to(root)
        if relative.parts[0].casefold() == "workspace":
            continue
        files.append(
            {"path": relative.as_posix(), "size": path.stat().st_size, "sha256": _sha256(path)}
        )
    target = root / "release.json"
    target.write_text(
        json.dumps({"schema": 1, "version": version, "files": files}, indent=2) + "\n",
        encoding="utf-8",
    )
    return target


def validate_release(root: Path, version: str) -> None:
    """Fail closed on missing runtime data, leaked workspace data, or corrupt hashes."""
    allowed_workspace = {Path("workspace/characters/names.json")}
    workspace_files = {
        path.relative_to(root) for path in (root / "workspace").rglob("*") if path.is_file()
    }
    leaked = sorted(workspace_files - allowed_workspace)
    if leaked:
        raise RuntimeError("release contains user workspace files: " + ", ".join(map(str, leaked)))
    required = (
        root / "AP Mod Launcher.exe",
        root / "translation" / "english.jsonl",
        root / "translation" / "manifest.json",
        root / "translation" / "README.md",
        root / "english-dll" / "ap-english.dll",
        root / "english-dll" / "3dmloader.dll",
        root / "english-dll" / "ingame.json",
        root / "english-dll" / "LICENSE",
        root / "english-dll" / "NOTICE",
        root / "english-dll" / "ap-english-source.zip",
        root / "Update existing install.bat",
        root / "tools" / "update_install.py",
    )
    missing = [str(path.relative_to(root)) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError("release is missing: " + ", ".join(missing))
    sys.path.insert(0, str(REPO / "src"))
    from ap_modding import translation_db

    if translation_db.read_copy(root / "translation", "program") is None:
        raise RuntimeError("the release's translation does not match its manifest")
    shipped = (root / "translation" / "english.jsonl").read_bytes()
    listed = json.loads((root / "translation" / "manifest.json").read_text(encoding="utf-8"))
    if translation_db.sha256(shipped) != listed["sha256"]:
        raise RuntimeError("the release's translation does not match its SHA-256")
    lore = translation_db.valid_lore(listed)
    if set(lore) != set(translation_db.LORE_FILES):
        raise RuntimeError("the release's translation lacks parts of its lore book")
    for name, info in lore.items():
        blob = (root / "translation" / "lore" / name).read_bytes()
        if translation_db.sha256(blob) != info["sha256"]:
            raise RuntimeError(f"the release's lore book does not match its manifest: {name}")
    manifest = json.loads((root / "release.json").read_text(encoding="utf-8"))
    if manifest.get("version") != version:
        raise RuntimeError("release manifest has the wrong version")
    for entry in manifest["files"]:
        relative = Path(*Path(entry["path"]).parts)
        if relative.parts[0].casefold() == "workspace":
            raise RuntimeError(f"release update manifest targets workspace: {relative}")
        path = root / relative
        if path.stat().st_size != entry["size"] or _sha256(path) != entry["sha256"]:
            raise RuntimeError(f"release manifest verification failed: {relative}")


def build(version: str, blender: Path, dist: Path = REPO / "dist") -> Path:
    if version != VERSION:
        raise ValueError(f"release version is {VERSION}; refusing mismatched build {version}")
    name = f"AP-Mod-Launcher-{version}"
    root = dist / name
    if root.exists():
        used = [
            p for p in ("workspace/catalog.sqlite", "workspace/index.jsonl") if (root / p).exists()
        ]
        used += [str(p.relative_to(root)) for p in (root / "workspace/mods").glob("*/mod.json")]
        if used:  # someone runs this copy: never delete their catalog or edits
            raise SystemExit(
                f"{root} is in use ({', '.join(used[:3])}). Move it out of dist or delete it "
                "yourself, then build again."
            )
        shutil.rmtree(root)
    root.mkdir(parents=True)

    print("launcher")
    subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(REPO / "launcher" / "build.ps1"),
            "-Output",
            str(root / "AP Mod Launcher.exe"),
        ],
        check=True,
    )
    (root / "launcher").mkdir()
    for f in LAUNCHER_FILES:
        shutil.copy2(REPO / "launcher" / f, root / "launcher" / f)

    print("mod tools")
    shutil.copytree(
        REPO / "src" / "ap_modding",
        root / "src" / "ap_modding",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (root / "blender").mkdir()
    for script in BLENDER_SCRIPTS:
        shutil.copy2(REPO / "blender" / script, root / "blender" / script)

    print("translation")
    # next to the program, not in the workspace (people copy their old workspace into a
    # new version); newer versions are downloaded into workspace/translation
    (root / "translation" / "lore").mkdir(parents=True)
    for file_name in ("english.jsonl", "manifest.json", "README.md"):
        shutil.copy2(REPO / "translation" / file_name, root / "translation" / file_name)
    for lore_file in sorted((REPO / "translation" / "lore").glob("*")):  # the lore book
        shutil.copy2(lore_file, root / "translation" / "lore" / lore_file.name)
    print("in-game English (dll/)")
    build_ingame(root / "english-dll")

    print("workspace (no game files)")
    ws = root / "workspace"
    (ws / "characters").mkdir(parents=True)
    shutil.copy2(REPO / "workspace" / "characters" / "names.json", ws / "characters")
    for folder in ("mods", "edits", "presets", "launcher"):
        (ws / folder).mkdir(exist_ok=True)

    print("python")
    copy_python(root / "python")
    print("blender")
    copy_blender(blender, root / "blender" / "app" / blender.name)

    for f in ("LICENSE",):
        shutil.copy2(REPO / f, root / f)
    shutil.copy2(REPO / "tools" / "release" / "README.txt", root / "README.txt")
    shutil.copy2(REPO / "tools" / "release" / "THIRD-PARTY.txt", root / "THIRD-PARTY.txt")
    (root / "tools").mkdir()
    shutil.copy2(REPO / "tools" / "update_install.py", root / "tools" / "update_install.py")
    shutil.copy2(REPO / "tools" / "release" / "UPDATE.bat", root / "Update existing install.bat")
    write_manifest(root, version)
    validate_release(root, version)

    print("zip")
    archive = dist / f"{name}.zip"
    write_zip(root, name, archive)
    print(f"{archive} ({archive.stat().st_size / 2**20:.0f} MB)")
    # for the launcher's own updates (selfupdate.py): every program file but the runtimes
    # (the files release.json lists; never the workspace), and the release's file list on
    # its own
    update = dist / f"{name}-update.zip"
    write_zip(
        root,
        name,
        update,
        lambda rel: not rel.startswith((*RUNTIMES, "workspace/")) and rel != "release.json",
    )
    print(f"{update} ({update.stat().st_size / 2**20:.0f} MB)")
    shutil.copy2(root / "release.json", dist / f"{name}-release.json")
    return archive


def write_zip(root: Path, name: str, archive: Path, keep=lambda relative: True) -> None:
    """Zip the release folder under `name/`; `keep(path)` (posix, relative) picks files."""
    archive.unlink(missing_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(root.rglob("*")):
            relative = path.relative_to(root).as_posix()
            arc = f"{name}/{relative}"
            if path.is_dir():
                if not any(path.iterdir()) and keep(relative + "/"):
                    zf.writestr(arc + "/", "")
            elif keep(relative):
                zf.write(path, arc)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default=VERSION)
    parser.add_argument(
        "--blender", type=Path, default=Path("C:/Program Files/Blender Foundation/Blender 5.3")
    )
    parser.add_argument(
        "--dist", type=Path, default=REPO / "dist", help="output folder (default: dist)"
    )
    args = parser.parse_args()
    if not (args.blender / "blender.exe").exists():
        print(f"Blender not found: {args.blender}")
        return 1
    build(args.version, args.blender, args.dist.resolve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
