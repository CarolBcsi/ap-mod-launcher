import json
import os
import struct
from pathlib import Path

import pytest

from ap_modding import english_dll, translation_db
from ap_modding.english_dll import ReleaseError
from ap_modding.translation_db import Entry


def _status(folder: Path, pid: int, state: str, code: str = "") -> None:
    report = {"application": "ap-english-status-v1", "pid": pid, "state": state, "code": code}
    (folder / f"ap-english-status-{pid}.json").write_text(json.dumps(report), "utf-8")


# --------------------------------------------------------------------------- catalogs
def test_many_hashes_at_once_equal_the_simple_hash():
    blobs = [b"", b"a", "ペイペイ".encode("utf-16-le"), bytes(range(256)) * 9, b"\x00\xff" * 3]
    assert english_dll._hashes(blobs) == [english_dll.fnv1a64(b) for b in blobs]
    assert english_dll.fnv1a64(b"") == english_dll.FNV_OFFSET


def test_a_catalog_is_written_in_the_dlls_format_and_found_like_the_dll_finds_it():
    pairs = [("ペイペイ", "Peipei"), ("{0}秒", "{0} sec"), ("行商ラビン\n次の行", "Rabin\nNext")]
    data = english_dll.catalog_bytes(pairs)
    assert data[:8] == b"AZEN0001" and struct.unpack_from("<I", data, 8)[0] == 3
    keys = [struct.unpack_from("<Q", data, 12 + 24 * i)[0] for i in range(3)]
    assert keys == sorted(keys)  # the DLL searches them in halves
    for i in range(3):  # every text inside the catalog, as english-jp.zig's check wants
        _, s_at, s_len, e_at, e_len = struct.unpack_from("<QIIII", data, 12 + 24 * i)
        assert s_at + s_len <= len(data) and e_at + e_len <= len(data) and s_len % 2 == 0
    for jp, en in pairs:
        assert english_dll.catalog_lookup(data, jp) == en
    assert english_dll.catalog_lookup(data, "知らない") is None
    assert english_dll.catalog_bytes([]) == b"AZEN0001" + bytes(4)


def _program(folder: Path, client="JP 1.0.2 (revision 3273853)") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / english_dll.DLL).write_bytes(b"MZ our dll")
    loader = folder / english_dll.LOADER
    loader.write_bytes(b"MZ loader")
    info = {
        "version": "1.0.0",
        "client": client,
        "dll_sha256": english_dll._sha256(folder / english_dll.DLL),
        "loader_sha256": english_dll.LOADER_SHA256,
    }
    (folder / english_dll.INFO).write_text(json.dumps(info), encoding="utf-8")
    return folder


@pytest.fixture
def shipped(tmp_path, monkeypatch):
    """A launcher's english-dll folder (the loader's hash pinned to the test file's)."""
    program = _program(tmp_path / "english-dll")
    monkeypatch.setattr(
        english_dll, "LOADER_SHA256", english_dll._sha256(program / "3dmloader.dll")
    )
    info = json.loads((program / english_dll.INFO).read_text(encoding="utf-8"))
    info["loader_sha256"] = english_dll.LOADER_SHA256
    (program / english_dll.INFO).write_text(json.dumps(info), encoding="utf-8")
    return program


def test_the_shipped_dll_and_loader_are_checked(shipped):
    assert english_dll.shipped(shipped)["client"].startswith("JP 1.0.2")
    status = english_dll.status(shipped)
    assert status["available"] and status["release"] == "1.0.0"
    assert "kowa-lski" in status["credits"]
    (shipped / english_dll.DLL).write_bytes(b"MZ changed")
    with pytest.raises(ReleaseError, match="differ"):
        english_dll.shipped(shipped)
    assert english_dll.status(shipped)["available"] is False
    with pytest.raises(ReleaseError, match="missing"):
        english_dll.shipped(shipped.parent / "nowhere")


def _translation(tmp_path: Path) -> tuple[Path, Path]:
    program, workspace = tmp_path / "translation", tmp_path / "workspace" / "translation"
    entries = [
        Entry("確定", "OK", where=["game", "menu"]),
        Entry("ログイン", "Log in", "official", "game", ["sdk"]),
        Entry("剧情", "", "skip"),
        Entry("同じ", "同じ"),
    ]
    translation_db.write(program, entries, "2026.12.06.1", "3330236")
    workspace.mkdir(parents=True)
    return program, workspace


def test_a_start_gets_the_dll_and_the_translation_as_the_dll_reads_it(tmp_path, shipped):
    program, workspace = _translation(tmp_path)
    live = [Entry("新しいイベント", "New event", "machine", "claude-opus-5-5", ["game"])]
    (workspace / english_dll.LIVE_LINES).write_bytes(translation_db.dump(live))
    run_root = tmp_path / "workspace" / "english-dll"
    run = english_dll.run_folder(run_root)
    run.mkdir(parents=True)
    (run / english_dll.MISSING).write_bytes("前回".encode("utf-16-le") + b"\x00\x00")
    folder = english_dll.prepare(shipped, run_root, (program, workspace), log=lambda _: None)
    assert folder == run and (run / english_dll.DLL).read_bytes() == b"MZ our dll"
    main = (run / english_dll.MAIN_CATALOG).read_bytes()
    native = (run / english_dll.NATIVE_CATALOG).read_bytes()
    assert english_dll.catalog_lookup(main, "確定") == "OK"
    assert english_dll.catalog_lookup(main, "ログイン") == "Log in"
    assert english_dll.catalog_lookup(main, "剧情") is None  # skipped lines stay as they are
    assert english_dll.catalog_lookup(main, "同じ") is None
    assert english_dll.catalog_lookup(native, "ログイン") == "Log in"
    assert english_dll.catalog_lookup(native, "確定") is None
    live_data = (run / english_dll.LIVE_CATALOG).read_bytes()
    assert english_dll.catalog_lookup(live_data, "新しいイベント") == "New event"
    assert not (run / english_dll.MISSING).exists()  # each session lists its own
    english_dll.check_run(run, shipped)
    # the same translation again: the catalogs are not written again
    written = (run / english_dll.MAIN_CATALOG).stat().st_mtime_ns
    os.utime(run / english_dll.MAIN_CATALOG, ns=(written - 10**9, written - 10**9))
    english_dll.prepare(shipped, run_root, (program, workspace), log=lambda _: None)
    assert (run / english_dll.MAIN_CATALOG).stat().st_mtime_ns == written - 10**9
    (run / english_dll.DLL).write_bytes(b"MZ tampered")
    with pytest.raises(ReleaseError):
        english_dll.check_run(run, shipped)


def test_a_start_without_a_translation_is_refused(tmp_path, shipped):
    with pytest.raises(ReleaseError, match="No translation"):
        english_dll.prepare(shipped, tmp_path / "w", (tmp_path / "a", tmp_path / "b"), log=print)


def test_the_azur_en_patch_downloads_of_older_launchers_are_removed(tmp_path):
    workspace = tmp_path / "english-dll"
    assert english_dll.retire_azur_en_patch(workspace) == 0  # no folder yet
    (workspace / "downloads").mkdir(parents=True)
    (workspace / "downloads" / "release.zip").write_bytes(b"PK")
    (workspace / "highest-signed-release.json").write_text("{}")
    (workspace / "ec08251fd8180bef" / "vendor").mkdir(parents=True)
    (workspace / "ec08251fd8180bef" / "azur-en-patch.dll").write_bytes(b"MZ")
    (workspace / "0123456789abcdef").mkdir()  # not an unpacked release: kept
    (workspace / english_dll.RUN).mkdir()
    (workspace / english_dll.RUN / english_dll.DLL).write_bytes(b"MZ")
    assert english_dll.retire_azur_en_patch(workspace) == 3
    assert sorted(p.name for p in workspace.iterdir()) == ["0123456789abcdef", english_dll.RUN]
    assert english_dll.retire_azur_en_patch(workspace) == 0


# --------------------------------------------------------------------------- live
def test_the_dlls_missing_list_is_read_text_by_text(tmp_path):
    path = tmp_path / english_dll.MISSING
    first = "行商ラビン\n次の行".encode("utf-16-le") + b"\x00\x00"
    second = "\U0001f600ふふ".encode("utf-16-le") + b"\x00\x00"
    path.write_bytes(
        first + second + "途中".encode("utf-16-le")
    )  # the last one still being written
    texts, offset = english_dll.read_missing(path)
    assert texts == ["行商ラビン\n次の行", "\U0001f600ふふ"] and offset == len(first + second)
    assert english_dll.read_missing(path, offset) == ([], offset)
    with path.open("ab") as handle:
        handle.write(b"\x00\x00")
    assert english_dll.read_missing(path, offset)[0] == ["途中"]
    assert english_dll.read_missing(tmp_path / "none") == ([], 0)


def test_live_translation_follows_the_game_and_feeds_the_dll(tmp_path, monkeypatch):
    program, workspace = _translation(tmp_path)
    (workspace / "translator.json").write_text(
        json.dumps({"provider": "deepl", "keys": {}}), encoding="utf-8"
    )
    from ap_modding import translators

    monkeypatch.setattr(translators, "_key", lambda data: "abc:fx")
    run = tmp_path / "run"
    run.mkdir()
    missing = run / english_dll.MISSING
    texts = ["新しいイベント", "確定", "{0}個", "开发"]  # 確定 is in the database already
    missing.write_bytes(b"".join(t.encode("utf-16-le") + b"\x00\x00" for t in texts))
    asked = []

    def translate(settings, key, group, book, names=None):
        asked.append([line["jp"] for line in group])
        out = {}
        for n, line in enumerate(group, 1):
            if line["jp"] == "新しいイベント":
                out[n] = {"n": n, "en": "New event", "skip": False}
            elif line["jp"] == "{0}個":
                out[n] = {"n": n, "en": "pieces", "skip": False}  # lost its {0}
            else:
                out[n] = {"n": n, "en": "", "skip": True}
        return out, 0.0

    alive = iter([True, False])
    result = english_dll.live_session(
        tmp_path / "AzurPromiliaJP.exe",
        run,
        workspace,
        program,
        log=lambda _: None,
        running=lambda: next(alive, False),
        translate=translate,
        sleep=lambda _: None,
    )
    assert asked == [["新しいイベント", "{0}個", "开发"]]
    assert result == {"translated": 1, "failed": 1, "usd": 0.0}
    lines = translation_db.parse((workspace / english_dll.LIVE_LINES).read_bytes())
    assert lines["新しいイベント"].en == "New event" and lines["开发"].status == "skip"
    live = (run / english_dll.LIVE_CATALOG).read_bytes()
    assert english_dll.catalog_lookup(live, "新しいイベント") == "New event"


def test_live_translation_needs_a_translator(tmp_path):
    program, workspace = _translation(tmp_path)
    result = english_dll.live_session(Path("x.exe"), tmp_path, workspace, program, log=print)
    assert result["translated"] == 0 and "No translator" in result["message"]


# --------------------------------------------------------------------------- the game
def test_wait_status_follows_the_dlls_report(tmp_path):
    _status(tmp_path, 7, "waiting")
    steps = iter([lambda: _status(tmp_path, 7, "ready")])

    def sleep(_):
        next(steps, lambda: None)()

    report = english_dll.wait_status(tmp_path, 7, 5, alive=lambda pid: True, sleep=sleep)
    assert report["state"] == "ready"
    assert english_dll.describe(report)["ok"] is True
    _status(tmp_path, 8, "error", "UnsupportedClient")
    failed = english_dll.describe(english_dll.wait_status(tmp_path, 8, 5, alive=lambda p: True))
    assert failed["ok"] is False and "not supported" in failed["message"]
    _status(tmp_path, 9, "ready")
    (tmp_path / "ap-english-status-9.json").write_text('{"pid": 9, "state": "ready"}', "utf-8")
    gone = english_dll.wait_status(tmp_path, 9, 5, alive=lambda pid: False, sleep=lambda _: None)
    assert gone["code"] == "GameExited"  # a report without the DLL's application is ignored
    late = english_dll.wait_status(tmp_path, 10, 0, alive=lambda pid: True)
    assert late["code"] == "HookStatusTimeout"
    missing = english_dll.describe({"state": "error", "code": "TranslationMissing"})
    assert "no translation" in missing["message"]


def test_attach_loads_into_the_started_game_and_reports(tmp_path, monkeypatch):
    _status(tmp_path, 41, "ready")  # stale, from an earlier session
    loaded = []
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: [42])

    def inject(loader, dll, pid, timeout=15):
        assert not list(tmp_path.glob("ap-english-status-*.json"))
        loaded.append((loader.name, dll.name, pid))
        _status(tmp_path, pid, "ready")

    monkeypatch.setattr(english_dll, "inject", inject)
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None)
    assert result["ok"] is True
    assert loaded == [("3dmloader.dll", "ap-english.dll", 42)]

    def refused(loader, dll, pid, timeout=15):
        raise ReleaseError("Cannot open the game process (loader code 100).")

    monkeypatch.setattr(english_dll, "inject", refused)
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None)
    assert result == {
        "ok": False,
        "message": "In-game English not loaded: Cannot open the game process (loader code 100).",
    }
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: [])
    result = english_dll.attach(tmp_path / "x.exe", tmp_path, log=lambda _: None, start_timeout=0)
    assert result["ok"] is False and "did not start" in result["message"]


def test_a_failure_while_loading_never_fails_the_start(monkeypatch):
    from ap_modding import launcher_api

    def broken(*args, **kwargs):
        raise KeyError("bug")

    monkeypatch.setattr(english_dll, "attach", broken)

    class Install:
        root = Path("game")

    result = launcher_api._load_english_dll(Install(), Path("f"), log=lambda _: None)
    assert result["ok"] is False and "bug" in result["message"]


def test_a_running_game_is_seen_in_the_process_list_only(monkeypatch):
    import subprocess
    import sys

    assert english_dll.process_alive(os.getpid())
    finished = subprocess.Popen([sys.executable, "-c", "pass"])
    finished.wait()
    assert not english_dll.process_alive(finished.pid)
    # the anti-cheat can refuse every handle to the game: none is asked for
    monkeypatch.setattr(english_dll, "_kernel32", lambda: _NoHandles())
    monkeypatch.setattr(english_dll, "_snapshot", lambda: [(42, "AzurPromiliaJP.exe")])
    assert english_dll.process_alive(42) and not english_dll.process_alive(43)


class _NoHandles:
    def __getattr__(self, name):
        raise AssertionError(f"no handle may be needed ({name})")


def test_attach_follows_the_game_into_its_new_process(tmp_path, monkeypatch):
    # started without administrator rights the game ends its first process and starts again
    running = {"pids": [100]}
    loaded = []
    monkeypatch.setattr(english_dll, "game_processes", lambda exe: list(running["pids"]))

    def inject(loader, dll, pid, timeout=15):
        loaded.append(pid)

    def wait_status(folder, pid, timeout):
        if pid == 100:
            running["pids"] = [200]  # the first process closed, the game went on in 200
            return {"state": "error", "code": "GameExited"}
        return {"state": "ready"}

    monkeypatch.setattr(english_dll, "inject", inject)
    monkeypatch.setattr(english_dll, "wait_status", wait_status)
    lines = []
    result = english_dll.attach(tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lines.append)
    assert result["ok"] is True and loaded == [100, 200]
    assert any("new process (200)" in line for line in lines)

    running["pids"], loaded[:] = [100], []
    monkeypatch.setattr(english_dll, "wait_status", lambda folder, pid, timeout: _gone(running))
    result = english_dll.attach(
        tmp_path / "AzurPromiliaJP.exe", tmp_path, log=lambda _: None, restart_timeout=0.2
    )
    assert loaded == [100] and result["ok"] is False and "closed" in result["message"]


def _gone(running):
    running["pids"] = []
    return {"state": "error", "code": "GameExited"}


def test_run_elevated_waits_and_passes_on_the_progress(tmp_path):
    import sys

    progress = tmp_path / "progress.log"
    script = (
        "import sys, time\n"
        "with open(sys.argv[1], 'a', encoding='utf-8') as f:\n"
        "    f.write('Starting the game ...\\n'); f.flush(); time.sleep(0.5)\n"
        "    f.write('In-game English active\\n')\n"
        "sys.exit(3)\n"
    )
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    program = pythonw if pythonw.exists() else Path(sys.executable)
    lines = []
    code = english_dll.run_elevated(
        program, ["-c", script, str(progress)], progress, lines.append, timeout=30, verb="open"
    )
    assert code == 3
    assert lines == ["Starting the game ...", "In-game English active"]
