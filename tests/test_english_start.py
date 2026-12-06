"""Starting the game with the in-game English: as administrator (launcher_api, App.cs
--english-start), because the game started without administrator rights ends its first
process and starts again, and a DLL loaded into that first process is lost."""

import json
from pathlib import Path

import pytest

from ap_modding import english_dll, installer, launcher_api


class Install:
    root = Path("C:/Games/AZUPRO_JP")


@pytest.fixture
def started(tmp_path, monkeypatch):
    """The launcher's files in tmp_path; records the plain game starts."""
    monkeypatch.setattr(launcher_api, "ELEVATED_FILES", tmp_path)
    monkeypatch.setattr(installer, "game_running", lambda: False)
    starts = []
    monkeypatch.setattr(launcher_api, "launch", lambda install, log=print: starts.append(1))
    return starts


def test_the_administrator_step_starts_the_game_and_loads_the_patch(tmp_path, started):
    calls = []

    def run_elevated(program, arguments, progress, log):
        calls.append((program.name, arguments))
        assert arguments[:2] == ["--english-start", str(Install.root)]
        Path(arguments[2]).write_text(
            json.dumps({"ok": True, "message": "In-game English active.", "started": True}),
            encoding="utf-8",
        )
        return 0

    lines = []
    result = launcher_api._start_with_english_dll(Install(), lines.append, run_elevated)
    assert result == {"ok": True, "message": "In-game English active."}
    assert calls[0][0] == "AP Mod Launcher.exe"
    assert calls[0][1][2:] == [
        str(tmp_path / "english-start.json"),
        str(tmp_path / "english-start.log"),
    ]
    assert started == []  # the administrator step started the game
    assert any("Windows' prompt" in line for line in lines)


def test_a_declined_prompt_starts_the_game_without_the_patch(started):
    def declined(program, arguments, progress, log):
        raise english_dll.ElevationDeclined("Windows' administrator prompt was declined.")

    result = launcher_api._start_with_english_dll(Install(), lambda _: None, declined)
    assert result["ok"] is False and "declined" in result["message"]
    assert started == [1]


def test_a_failed_administrator_step_still_starts_the_game_once(tmp_path, started, monkeypatch):
    def failed(program, arguments, progress, log):
        Path(arguments[2]).write_text(
            json.dumps({"ok": False, "message": "In-game English not loaded: bug"}), "utf-8"
        )
        return 1

    result = launcher_api._start_with_english_dll(Install(), lambda _: None, failed)
    assert result["ok"] is False and started == [1]  # it never started the game
    started.clear()
    monkeypatch.setattr(installer, "game_running", lambda: True)  # it did, then failed
    launcher_api._start_with_english_dll(Install(), lambda _: None, failed)
    assert started == []

    def silent(program, arguments, progress, log):  # no result at all
        return 2

    monkeypatch.setattr(installer, "game_running", lambda: False)
    result = launcher_api._start_with_english_dll(Install(), lambda _: None, silent)
    assert result["ok"] is False and started == [1]


def test_english_start_checks_the_dll_again_starts_the_game_and_loads(started, monkeypatch):
    monkeypatch.setattr(english_dll, "run_folder", lambda: Path("run"))
    monkeypatch.setattr(english_dll, "check_run", lambda folder: None)
    loads = []

    def load(install, folder, log=print):
        loads.append(folder)
        return {"ok": True, "message": "In-game English active."}

    monkeypatch.setattr(launcher_api, "_load_english_dll", load)
    result = launcher_api.english_start(Install(), lambda _: None)
    assert result["ok"] is True and result["started"] is True
    assert started == [1] and loads == [Path("run")]

    def missing(folder):
        raise english_dll.ReleaseError("not prepared")

    monkeypatch.setattr(english_dll, "check_run", missing)
    result = launcher_api.english_start(Install(), lambda _: None)
    assert result["ok"] is False and result["started"] is True and started == [1, 1]
    monkeypatch.setattr(installer, "game_running", lambda: True)
    assert launcher_api.english_start(Install(), lambda _: None)["started"] is False
