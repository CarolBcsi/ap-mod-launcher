import hashlib
import json
from pathlib import Path

from ap_modding import translation_db
from ap_modding.translation_db import Entry
from tools.build_release import validate_release, write_manifest
from tools.update_install import update


def _release(root: Path, version: str, files: dict[str, bytes]) -> None:
    entries = []
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        entries.append(
            {
                "path": relative.replace("\\", "/"),
                "size": len(content),
                "sha256": hashlib.sha256(content).hexdigest(),
            }
        )
    (root / "release.json").write_text(
        json.dumps({"schema": 1, "version": version, "files": entries}), encoding="utf-8"
    )


def test_update_replaces_only_program_files_and_preserves_workspace(tmp_path: Path):
    source, target = tmp_path / "new", tmp_path / "old"
    source.mkdir()
    target.mkdir()
    _release(source, "0.9.10", {"src/tool.py": b"new", "AP Mod Launcher.exe": b"exe"})
    _release(target, "0.9.9", {"src/tool.py": b"old", "obsolete.txt": b"old"})
    edit = target / "workspace" / "edits" / "maple_buffed.blend"
    edit.parent.mkdir(parents=True)
    edit.write_bytes(b"user edit")

    result = update(source, target)

    assert result == {"version": "0.9.10", "replaced": 2, "retired": 1}
    assert (target / "src" / "tool.py").read_bytes() == b"new"
    assert not (target / "obsolete.txt").exists()
    assert edit.read_bytes() == b"user edit"


def test_update_reports_progress_while_checking_files(tmp_path: Path):
    source, target = tmp_path / "new", tmp_path / "old"
    source.mkdir()
    target.mkdir()
    _release(source, "0.9.16", {"src/tool.py": b"new"})
    messages = []

    update(source, target, dry_run=True, log=messages.append)

    assert messages[0] == "Reading update information..."
    assert "Checking existing install: 0/1" in messages
    assert "Checking existing install: 1/1" in messages
    assert "Verifying update files: 1/1" in messages


def test_update_rejects_a_manifest_that_targets_workspace(tmp_path: Path):
    source, target = tmp_path / "new", tmp_path / "old"
    source.mkdir()
    target.mkdir()
    _release(source, "0.9.10", {"workspace/edits/bad.blend": b"bad"})
    try:
        update(source, target)
    except ValueError as exc:
        assert "may not update workspace" in str(exc)
    else:
        raise AssertionError("workspace path was accepted")


def test_release_manifest_excludes_workspace_and_release_validation_rejects_leaks(
    tmp_path: Path,
):
    lore = tmp_path / "translation" / "lore"
    lore.mkdir(parents=True)
    for name in translation_db.LORE_FILES:  # the lore book comes with the translation
        (lore / name).write_text(f"lore: {name}", encoding="utf-8")
    translation_db.write(tmp_path / "translation", [Entry("確定", "OK")], "2026.12.05.1", "1")
    required = {
        "AP Mod Launcher.exe": b"exe",
        "translation/README.md": b"credits",
        "english-dll/ap-english.dll": b"dll",
        "english-dll/3dmloader.dll": b"loader",
        "english-dll/ingame.json": b"{}",
        "english-dll/LICENSE": b"agpl",
        "english-dll/NOTICE": b"notice",
        "english-dll/ap-english-source.zip": b"zip",
        "Update existing install.bat": b"update",
        "tools/update_install.py": b"update",
        "workspace/characters/names.json": b"{}",
    }
    for relative, content in required.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    write_manifest(tmp_path, "0.9.10")
    validate_release(tmp_path, "0.9.10")
    manifest = json.loads((tmp_path / "release.json").read_text(encoding="utf-8"))
    assert not any(entry["path"].startswith("workspace/") for entry in manifest["files"])
    leak = tmp_path / "workspace" / "edits" / "private.blend"
    leak.parent.mkdir(parents=True)
    leak.write_bytes(b"private")
    try:
        validate_release(tmp_path, "0.9.10")
    except RuntimeError as exc:
        assert "workspace" in str(exc)
    else:
        raise AssertionError("private workspace file was accepted")


def test_windows_update_wrapper_does_not_quote_a_trailing_backslash():
    wrapper = Path("tools/release/UPDATE.bat").read_text(encoding="utf-8")
    assert '"%~dp0." "%~f1"' in wrapper
    assert '"%~dp0" "%~1"' not in wrapper
    assert "This can take a few minutes" in wrapper


def test_release_ships_every_blender_script():
    from tools.build_release import BLENDER_SCRIPTS, REPO

    scripts = {path.name for path in (REPO / "blender").glob("*.py")}
    assert scripts <= set(BLENDER_SCRIPTS)
