"""The in-game English: our DLL, loaded into the game right after it starts, with its English
from the launcher's translation database (translation_db.py).

The DLL (dll/ in the repository: a fork of the Azur EN Patch by kowa-lski, GNU AGPLv3, built
with Zig) hooks the game's text functions while the game runs, so the game files stay
original. It is loaded with 3dmloader.dll from XXMI (GPLv3): Inject(pid, path, timeout) as
soon as the game process appears, as kowa-lski's launcher does.

- The release ships english-dll/: ap-english.dll, 3dmloader.dll, ingame.json (their SHA-256
  and the game build the DLL is made for), the licences and the DLL's source.
- `prepare` makes workspace/english-dll/run/ for a start: the DLL and the loader (checked
  against ingame.json) and the translation in the form the DLL reads, written from the
  database and this PC's lines: ap-english-jp.bin (the game's text),
  ap-english-native-jp.bin (the account and payment screens) and ap-english-live-jp.bin
  (lines translated while playing). The DLL writes its status file
  (ap-english-status-<pid>.json), its log (ap-english.log) and the text it found no English
  for (ap-english-missing.utf16) there.
- `attach` runs after the game was started: it finds the game process by its full path,
  loads the DLL and waits for its report.
- `live_session` runs while the game does (Settings > Translation > live translation): it
  translates the text the DLL found no English for with the chosen translator
  (translators.py), keeps it in workspace/translation/live.jsonl and writes the live
  catalog, which the DLL reads again within two seconds. The next time the game shows such a
  line, it is in English.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

from ap_modding import translation_db

PROGRAM = Path("english-dll")  # shipped with the launcher (program files)
WORKSPACE = Path("workspace/english-dll")  # the folder a start loads the DLL from
RUN = "run"
DLL = "ap-english.dll"
LOADER = "3dmloader.dll"
INFO = "ingame.json"
MAIN_CATALOG = "ap-english-jp.bin"
NATIVE_CATALOG = "ap-english-native-jp.bin"
LIVE_CATALOG = "ap-english-live-jp.bin"
MISSING = "ap-english-missing.utf16"
LIVE_LINES = "live.jsonl"  # in workspace/translation
STAMP = "catalog.json"
# 3dmloader.dll of XXMI-Libs-Package v1.3.3 (dll/vendor/3dmloader/PROVENANCE.md)
LOADER_SHA256 = "9ceda59fe398659dc804189ccc5e55db64284de7515679a067061e2512bb74cd"
MAGIC = b"AZEN0001"
FNV_OFFSET, FNV_PRIME = 14695981039346656037, 1099511628211
CREDITS = (
    "The launcher's in-game English: a fork of the Azur EN Patch by kowa-lski "
    "(gitlab.com/kowa-lski/azur-en-patch, GNU AGPLv3, source included), loaded with "
    "3dmloader from XXMI by SpectrumQT (GPLv3)."
)
# Inject's return codes, as kowa-lski's scripts explain them
LOADER_ERRORS = {
    100: "Cannot open the game process",
    110: "Invalid DLL path",
    120: "Cannot find kernel32.dll",
    130: "Cannot find LoadLibraryW",
    200: "Cannot allocate memory",
    300: "Cannot write the DLL path",
    400: "Cannot create the loading thread",
    500: "Loading timed out",
    510: "Cannot wait for the loading thread",
    600: "Windows could not load the in-game English DLL",
    700: "Cannot read the loading result",
}
# The DLL's status codes (ap-english-status-<pid>.json)
STATUS_MESSAGES = {
    "UnsupportedClient": "This game version is not supported by the in-game English yet (a "
    "launcher update follows game updates); use Game files meanwhile.",
    "TranslationMissing": "The in-game English found no translation beside it; press Start again.",
    "NativeTextHookFailed": "The in-game English could not install its UI text hooks.",
    "LanguageHookFailed": "The in-game English could not hook the translation table.",
    "MissingStringFactory": "The game is missing a text function the in-game English needs.",
    "LauncherAlreadyTranslating": "Another English patch is already active in the game.",
    "GameAssemblyTimeout": "The game's code did not load in time, so the English text hooks "
    "were not installed.",
    "GameExited": "The game closed before the in-game English confirmed its text hooks.",
    "HookStatusTimeout": "The in-game English loaded but did not confirm its text hooks in time.",
}


class ReleaseError(RuntimeError):
    """The in-game English cannot be used (the message says why)."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    partial = path.with_name(path.name + ".part")
    try:
        partial.write_bytes(data)
        for attempt in range(20):  # the DLL may be reading the old file this moment
            try:
                os.replace(partial, path)
                return
            except PermissionError:
                time.sleep(0.05 * (attempt + 1))
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


# --------------------------------------------------------------------------- catalogs
def fnv1a64(data: bytes) -> int:
    value = FNV_OFFSET
    for byte in data:
        value = ((value ^ byte) * FNV_PRIME) & 0xFFFFFFFFFFFFFFFF
    return value


def _hashes(blobs: list[bytes]) -> list[int]:
    """FNV-1a (64 bit) of many byte strings at once: one step per byte position for all the
    strings that long (numpy), about a second for the whole game's text."""
    import numpy as np

    if not blobs:
        return []
    order = sorted(range(len(blobs)), key=lambda i: len(blobs[i]), reverse=True)
    lengths = np.array([len(blobs[i]) for i in order], dtype=np.int64)
    flat = np.frombuffer(b"".join(blobs[i] for i in order), dtype=np.uint8)
    starts = np.concatenate(([0], np.cumsum(lengths)[:-1]))
    hashes = np.full(len(blobs), FNV_OFFSET, dtype=np.uint64)
    prime = np.uint64(FNV_PRIME)
    active = len(blobs)
    with np.errstate(over="ignore"):
        for position in range(int(lengths[0])):
            while active and lengths[active - 1] <= position:
                active -= 1
            step = flat[starts[:active] + position].astype(np.uint64)
            hashes[:active] = (hashes[:active] ^ step) * prime
    out = [0] * len(blobs)
    for rank, index in enumerate(order):
        out[index] = int(hashes[rank])
    return out


def catalog_bytes(pairs) -> bytes:
    """A catalog the DLL reads (dll/src/english-jp.zig): "AZEN0001", the count, entries of
    (FNV-1a 64 of the UTF-16LE source, source offset and length, English offset and length)
    sorted by hash, then the texts as UTF-16LE."""
    items = [(jp.encode("utf-16-le"), en.encode("utf-16-le")) for jp, en in pairs]
    keys = _hashes([source for source, _ in items])
    base = len(MAGIC) + 4 + 24 * len(items)
    table, texts = bytearray(), bytearray()
    for index in sorted(range(len(items)), key=lambda i: keys[i]):
        source, english = items[index]
        source_at = base + len(texts)
        texts += source
        english_at = base + len(texts)
        texts += english
        table += struct.pack(
            "<QIIII", keys[index], source_at, len(source), english_at, len(english)
        )
    return MAGIC + struct.pack("<I", len(items)) + bytes(table) + bytes(texts)


def catalog_lookup(data: bytes, jp: str) -> str | None:
    """The English a catalog gives `jp`, the way the DLL finds it (for checks and tests)."""
    source = jp.encode("utf-16-le")
    key = fnv1a64(source)
    count = struct.unpack_from("<I", data, 8)[0]
    lo, hi = 0, count
    while lo < hi:
        mid = (lo + hi) // 2
        if struct.unpack_from("<Q", data, 12 + 24 * mid)[0] < key:
            lo = mid + 1
        else:
            hi = mid
    while lo < count:
        found, s_at, s_len, e_at, e_len = struct.unpack_from("<QIIII", data, 12 + 24 * lo)
        if found != key:
            return None
        if data[s_at : s_at + s_len] == source:
            return data[e_at : e_at + e_len].decode("utf-16-le")
        lo += 1
    return None


def catalog_pairs(db) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(Japanese, English) of the game's text, and of the account and payment screens (the
    SDK's own windows, which the DLL asks first for such text)."""
    main, native = [], []
    for entry in db.entries.values():
        english = entry.english()
        if english is None or english == entry.jp:
            continue
        main.append((entry.jp, english))
        if "sdk" in entry.where:
            native.append((entry.jp, english))
    return main, native


def _read_lines(path: Path) -> dict:
    try:
        return translation_db.parse(Path(path).read_bytes()) if Path(path).exists() else {}
    except (OSError, translation_db.DatabaseError):
        return {}


def write_live_catalog(run: Path, translation: Path = translation_db.WORKSPACE_DIR) -> int:
    """The live catalog from workspace/translation/live.jsonl; how many lines it has."""
    pairs = [
        (jp, e.english())
        for jp, e in _read_lines(Path(translation) / LIVE_LINES).items()
        if e.english() and e.english() != jp
    ]
    _write_atomic(Path(run) / LIVE_CATALOG, catalog_bytes(pairs))
    return len(pairs)


# --------------------------------------------------------------------------- a start
def shipped(program: Path = PROGRAM) -> dict:
    """ingame.json of this launcher, its DLL and loader checked against it."""
    program = Path(program)
    try:
        info = json.loads((program / INFO).read_text(encoding="utf-8"))
        intact = (
            info.get("loader_sha256") == LOADER_SHA256
            and _sha256(program / DLL) == info.get("dll_sha256")
            and _sha256(program / LOADER) == LOADER_SHA256
        )
    except (OSError, ValueError, AttributeError) as exc:
        raise ReleaseError(
            "The in-game English is missing from this launcher: download the launcher again."
        ) from exc
    if not intact:
        raise ReleaseError(
            "The in-game English files differ from the ones this launcher was built with: "
            "download the launcher again."
        )
    return info


def run_folder(workspace: Path = WORKSPACE) -> Path:
    return Path(workspace) / RUN


def retire_azur_en_patch(workspace: Path = WORKSPACE) -> int:
    """Remove what launchers before 1.0 kept of the Azur EN Patch here (its downloads and
    unpacked releases, with their own translation): the launcher no longer uses them.
    Returns how many were removed; one still in use (a game running) is left for later."""
    root = Path(workspace)
    if not root.is_dir():
        return 0
    removed = 0
    for item in root.iterdir():
        unpacked = (
            item.is_dir()
            and len(item.name) == 16
            and all(c in "0123456789abcdef" for c in item.name)
            and (item / "azur-en-patch.dll").exists()
        )
        if not (unpacked or item.name in ("downloads", "highest-signed-release.json")):
            continue
        try:
            if item.is_dir():
                shutil.rmtree(item)
            else:
                item.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def prepare(
    program: Path = PROGRAM,
    workspace: Path = WORKSPACE,
    translation: tuple[Path, Path] = (translation_db.PROGRAM_DIR, translation_db.WORKSPACE_DIR),
    log=print,
) -> Path:
    """The folder a start loads the DLL from: the DLL and the loader, checked, and the
    translation as the DLL reads it (written again only when the translation changed)."""
    info = shipped(program)
    run = run_folder(workspace)
    run.mkdir(parents=True, exist_ok=True)
    for name, digest in ((DLL, info["dll_sha256"]), (LOADER, LOADER_SHA256)):
        target = run / name
        if target.exists() and _sha256(target) == digest:
            continue
        try:
            shutil.copy2(Path(program) / name, target)
        except OSError as exc:
            raise ReleaseError(
                "The in-game English is still loaded in a running game: close the game first."
            ) from exc
    db = translation_db.load(*translation, log=log)
    if db is None:
        raise ReleaseError("No translation on this PC: Settings > Translation > Check now.")
    fingerprint = translation_db.fingerprint(*translation)
    try:
        known = json.loads((run / STAMP).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    if (
        known.get("fingerprint") != fingerprint
        or not (run / MAIN_CATALOG).exists()
        or not (run / NATIVE_CATALOG).exists()
    ):
        main, native = catalog_pairs(db)
        log(f"Writing the in-game English ({len(main):,} lines) ...")
        _write_atomic(run / MAIN_CATALOG, catalog_bytes(main))
        _write_atomic(run / NATIVE_CATALOG, catalog_bytes(native))
        (run / STAMP).write_text(
            json.dumps({"fingerprint": fingerprint, "lines": len(main)}), encoding="utf-8"
        )
    write_live_catalog(run, translation[1])
    (run / MISSING).unlink(missing_ok=True)  # each session lists its own
    return run


def check_run(folder: Path, program: Path = PROGRAM) -> None:
    """The administrator step loads only a DLL that is still the shipped one."""
    info = shipped(program)
    try:
        intact = (
            _sha256(Path(folder) / DLL) == info["dll_sha256"]
            and _sha256(Path(folder) / LOADER) == LOADER_SHA256
        )
    except OSError:
        intact = False
    if not intact or not (Path(folder) / MAIN_CATALOG).exists():
        raise ReleaseError("The in-game English was not prepared: press Start again.")


def status(program: Path = PROGRAM) -> dict:
    """For the launcher window: is the in-game English here, and what it is made for."""
    try:
        info = shipped(program)
    except ReleaseError as exc:
        return {
            "available": False,
            "release": "",
            "client": "",
            "note": str(exc),
            "credits": CREDITS,
            "folder": "",
        }
    return {
        "available": True,
        "release": info.get("version", ""),
        "client": info.get("client", ""),
        "note": "Loaded into the game while it runs, with the launcher's translation. "
        "F9 switches English and Japanese.",
        "credits": CREDITS,
        "folder": str(Path(program).resolve()),
    }


# --------------------------------------------------------------------------- live
def read_missing(path: Path, offset: int = 0) -> tuple[list[str], int]:
    """Texts the DLL added to its list since `offset` (whole texts only: each ends with a 0
    unit), and the offset after them."""
    try:
        with open(path, "rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return [], offset
    text = data[: len(data) - len(data) % 2].decode("utf-16-le", "surrogatepass")
    last = text.rfind("\x00")
    if last < 0:
        return [], offset
    complete = text[: last + 1]
    texts = [t for t in complete.split("\x00")[:-1] if t.strip()]
    return texts, offset + len(complete.encode("utf-16-le", "surrogatepass"))


def live_session(
    exe: Path,
    run: Path,
    translation: Path = translation_db.WORKSPACE_DIR,
    program_translation: Path = translation_db.PROGRAM_DIR,
    log=print,
    running=None,
    translate=None,
    poll: float = 3.0,
    batch: int = 40,
    start_timeout: float = 120.0,
    sleep=time.sleep,
) -> dict:
    """While the game started from `exe` runs: translate the text the DLL found no English
    for with the chosen translator, keep it in live.jsonl and give the DLL a new live
    catalog after every batch. Ends when the game has closed and its last text is done."""
    from ap_modding import translators

    settings = translators.load_settings(translation)
    provider = settings.get("provider", "")
    if provider not in translators.PROVIDERS:
        return {"translated": 0, "failed": 0, "usd": 0.0, "message": "No translator chosen."}
    key = translators._key(settings)
    db = translation_db.load(program_translation, translation, log=lambda text: None)
    if provider in ("claude", "openai"):  # the lore book, with what this PC added to it
        book = translators.load_lore(program_translation, translation, db)
        names = book.names
    else:
        book, names = "", translators.glossary(db)
    translate = translate or translators.translate_group
    by = (settings.get("model") or provider) if provider in ("claude", "openai") else provider
    live_path = Path(translation) / LIVE_LINES
    live = _read_lines(live_path)
    known = set(live) | (set(db.entries) if db is not None else set())
    running = running or (lambda: bool(game_processes(Path(exe))))
    offset, done, failed, usd = 0, 0, 0, 0.0
    started, seen_game = time.monotonic(), False
    while True:
        alive = running()
        seen_game = seen_game or alive
        texts, offset = read_missing(Path(run) / MISSING, offset)
        pending = []
        for text in texts:
            if text not in known:
                known.add(text)
                pending.append(text)
        for first in range(0, len(pending), batch):
            group = [
                {"source": "game", "jp": t, "before": [], "after": []}
                for t in pending[first : first + batch]
            ]
            try:
                answered, cost = translate(settings, key, group, book, names=names)
            except translators.TranslatorError as exc:
                log(f"Live translation: {exc}")
                failed += len(group)
                continue
            usd += cost
            for n, line in enumerate(group, 1):
                x = answered.get(n)
                if x is not None and x.get("skip"):
                    live[line["jp"]] = translation_db.Entry(line["jp"], "", "skip", by, ["game"])
                elif x is not None and not translators.problems(line["jp"], x.get("en", "")):
                    live[line["jp"]] = translation_db.Entry(
                        line["jp"], x["en"], "machine", by, ["game"]
                    )
                    done += 1
                else:
                    failed += 1
            live_path.parent.mkdir(parents=True, exist_ok=True)
            _write_atomic(live_path, translation_db.dump(live.values()))
            write_live_catalog(run, translation)
            log(f"Live translation: {done:,} lines translated so far")
        if not alive and (seen_game or time.monotonic() - started > start_timeout):
            break
        sleep(poll)
    return {"translated": done, "failed": failed, "usd": round(usd, 2)}


# --------------------------------------------------------------------------- the game
if sys.platform == "win32":
    from ctypes import wintypes

    class _ProcessEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", ctypes.c_wchar * 260),
        ]


@functools.lru_cache(maxsize=1)
def _kernel32():
    """kernel32 with its own prototypes (not the shared ctypes.windll one)."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    handle, dword, boolean = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    entry, size = ctypes.POINTER(_ProcessEntry), ctypes.POINTER(dword)
    prototypes = {
        "CreateToolhelp32Snapshot": ([dword, dword], handle),
        "Process32FirstW": ([handle, entry], boolean),
        "Process32NextW": ([handle, entry], boolean),
        "OpenProcess": ([dword, boolean, dword], handle),
        "QueryFullProcessImageNameW": ([handle, dword, wintypes.LPWSTR, size], boolean),
        "WaitForSingleObject": ([handle, dword], dword),
        "GetExitCodeProcess": ([handle, size], boolean),
        "CloseHandle": ([handle], boolean),
        "FreeLibrary": ([wintypes.HMODULE], boolean),
    }
    for name, (args, result) in prototypes.items():
        function = getattr(k, name)
        function.argtypes, function.restype = args, result
    return k


def _snapshot() -> list[tuple[int, str]]:
    """(id, exe name) of every running process."""
    k = _kernel32()
    snapshot = k.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snapshot in (None, wintypes.HANDLE(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    found = []
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        more = k.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found.append((int(entry.th32ProcessID), entry.szExeFile))
            more = k.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        k.CloseHandle(snapshot)
    return found


def _processes(exe_name: str) -> list[int]:
    """Ids of the processes with this exe name (a snapshot of all processes)."""
    return [pid for pid, name in _snapshot() if name.casefold() == exe_name.casefold()]


def running_games() -> list[int]:
    from ap_modding.installer import GAME_EXE

    return _processes(GAME_EXE)


def image_path(pid: int) -> str | None:
    """The full path of the exe of process `pid`; None when the process is gone."""
    k = _kernel32()
    process = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        error = ctypes.get_last_error()
        if error == 87:  # ERROR_INVALID_PARAMETER: no such process (any more)
            return None
        raise ReleaseError(
            "Cannot read the game process. Start the AP Mod Launcher the same way as the game "
            "(not one of them as administrator)."
        )
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not k.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size)):
            return None
        return buffer.value
    finally:
        k.CloseHandle(process)


def _same_file(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def game_processes(exe: Path) -> list[int]:
    """The running processes started from exactly this exe: the full path is compared, so
    another copy of the game is never touched."""
    found = []
    for pid in _processes(Path(exe).name):
        path = image_path(pid)
        if path is not None and _same_file(path, str(exe)):
            found.append(pid)
    return found


def process_alive(pid: int) -> bool:
    """Is process `pid` still in Windows' process list? No handle to it is asked for: the
    game's anti-cheat can take the rights away from one, and a wait on such a handle fails
    as if the game had closed."""
    return any(found == pid for found, _ in _snapshot())


def inject(loader: Path, dll: Path, pid: int, timeout: int = 15) -> None:
    """Load `dll` into process `pid` with 3dmloader's Inject(pid, path, timeout), the direct
    loading of XXMI's launcher. The loader is loaded from its own folder and System32 only."""
    if sys.maxsize <= 2**32:
        raise ReleaseError("Loading the in-game English needs the 64-bit Python of the launcher.")
    loader, dll = Path(loader).resolve(), Path(dll).resolve()
    if not dll.is_file():
        raise ReleaseError(f"The in-game English DLL is missing: {dll}")
    # LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32
    module = ctypes.CDLL(str(loader), winmode=0x100 | 0x800)
    try:
        function = module.Inject
        function.argtypes = [wintypes.DWORD, ctypes.c_wchar_p, ctypes.c_int]
        function.restype = ctypes.c_int
        code = function(pid, str(dll), timeout)
    finally:
        _kernel32().FreeLibrary(module._handle)
    if code != 0:
        reason = LOADER_ERRORS.get(code, "Unknown loader error")
        raise ReleaseError(f"{reason} (loader code {code}).")


def read_status(folder: Path, pid: int) -> dict | None:
    """The DLL's own report for process `pid` (written beside it), if complete."""
    try:
        report = json.loads(
            (Path(folder) / f"ap-english-status-{pid}.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):  # not written yet, or being written
        return None
    if (
        isinstance(report, dict)
        and report.get("application") == "ap-english-status-v1"
        and report.get("pid") == pid
        and report.get("state") in ("waiting", "ready", "error")
    ):
        return report
    return None


def wait_status(
    folder: Path, pid: int, timeout: float = 60.0, alive=process_alive, sleep=time.sleep
) -> dict:
    """Wait until the DLL reports "ready" or "error" for process `pid`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        report = read_status(folder, pid)
        if report is not None and report["state"] != "waiting":
            return report
        if not alive(pid):
            return {"state": "error", "code": "GameExited"}
        sleep(0.1)
    return {"state": "error", "code": "HookStatusTimeout"}


def describe(report: dict) -> dict:
    """The DLL's report as the launcher shows it: {"ok", "message"}."""
    if report.get("state") == "ready":
        return {"ok": True, "message": "In-game English active (F9 switches English and Japanese)."}
    code = str(report.get("code") or "")
    reason = STATUS_MESSAGES.get(code, f"The in-game English reported a problem ({code}).")
    return {
        "ok": False,
        "message": reason + " Details: ap-english.log in workspace\\english-dll\\run.",
    }


def attach(
    exe: Path,
    folder: Path,
    log=print,
    start_timeout: float = 60.0,
    hook_timeout: float = 60.0,
    restart_timeout: float = 20.0,
    attempts: int = 3,
) -> dict:
    """After the game was started: find its process, load the DLL into it and wait for the
    DLL's report. The game runs either way, so problems come back as the result
    ({"ok": False, "message": ...}) instead of an error."""
    folder = Path(folder)
    tried: list[int] = []  # game processes the DLL went into
    try:
        for old in folder.glob("ap-english-status-*.json"):
            old.unlink(missing_ok=True)
        while True:
            # The game can end its first process and go on in a new one (it does to get
            # administrator rights when it has none): the DLL then goes into the new one.
            wait = start_timeout if not tried else restart_timeout
            deadline = time.monotonic() + wait
            found = [p for p in game_processes(exe) if p not in tried]
            while not found and time.monotonic() < deadline:
                time.sleep(0.1)
                found = [p for p in game_processes(exe) if p not in tried]
            if not found:
                if tried:
                    return describe({"state": "error", "code": "GameExited"})
                return {
                    "ok": False,
                    "message": "In-game English not loaded: the game did not start.",
                }
            pid = found[0]
            if tried:
                log(f"The game went on in a new process ({pid}): loading the English again ...")
            else:
                log("Loading the in-game English ...")
            inject(folder / LOADER, folder / DLL, pid)
            tried.append(pid)
            log("Waiting for the in-game English to hook the game's text ...")
            report = wait_status(folder, pid, hook_timeout)
            if report.get("code") != "GameExited" or len(tried) >= attempts:
                return describe(report)
    except (ReleaseError, OSError) as exc:
        return {"ok": False, "message": f"In-game English not loaded: {exc}"}


class ElevationDeclined(ReleaseError):
    """Windows' administrator prompt was answered with No."""


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def _forward(progress: Path, offset: int, log) -> int:
    """Log the complete lines added to `progress` since `offset`; the new offset."""
    try:
        with open(progress, "rb") as handle:
            handle.seek(offset)
            data = handle.read()
    except OSError:
        return offset
    end = data.rfind(b"\n") + 1
    for line in data[:end].decode("utf-8", "replace").splitlines():
        if line.strip():
            log(line.strip())
    return offset + end


def run_elevated(
    program: Path,
    arguments: list[str],
    progress: Path,
    log=print,
    timeout: float = 420.0,  # the game's start, up to three loads and their reports
    verb: str = "runas",
) -> int:
    """Run `program` as administrator (Windows asks the user) and wait for it; the lines it
    writes to `progress` are logged meanwhile. Its exit code; ElevationDeclined when the
    user said No. `verb` "open" runs it without the prompt (tests)."""
    info = _ShellExecuteInfo()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = 0x40 | 0x100 | 0x400  # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    info.hwnd = user32.GetForegroundWindow()  # the prompt comes up in front of the launcher
    info.lpVerb = verb
    info.lpFile = str(program)
    info.lpParameters = subprocess.list2cmdline([str(a) for a in arguments])
    info.lpDirectory = str(Path(program).parent)
    info.nShow = 1  # SW_SHOWNORMAL
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        error = ctypes.get_last_error()
        if error == 1223:  # ERROR_CANCELLED
            raise ElevationDeclined("Windows' administrator prompt was declined.")
        raise ctypes.WinError(error)
    if not info.hProcess:
        raise ReleaseError("Windows did not start the administrator step.")
    k = _kernel32()
    try:
        deadline, offset = time.monotonic() + timeout, 0
        while True:
            finished = k.WaitForSingleObject(info.hProcess, 200) == 0  # WAIT_OBJECT_0
            offset = _forward(progress, offset, log)
            if finished:
                break
            if time.monotonic() > deadline:
                raise ReleaseError("The administrator step did not finish in time.")
        code = wintypes.DWORD()
        if not k.GetExitCodeProcess(info.hProcess, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        return int(code.value)
    finally:
        k.CloseHandle(info.hProcess)
