"""The launcher's English translation: one database that maps the Japanese lines of the game
to English. ph1st maintains it in the launcher's GitHub repository (translation/ there);
the launcher downloads every new version by itself.

Files of one copy (translation/ next to the program is the version the release carries; a
newer one is downloaded into workspace/translation/, and the higher version is used):

- english.jsonl: one JSON object per line, one per Japanese text, sorted by the Japanese:
  - "jp": the exact text the game holds (textscan.py lists them), "en": its English;
  - "status": "reviewed" (translated by a person), "official" (the game's own English),
    "machine" (by a translation model, not reviewed yet) or "skip" (not shown to players,
    left as it is);
  - "by": who made the English (acedus, phist, game, claude-opus-5-5, ...);
  - "where": where the game shows the text (game, menu, startup, sdk);
  - "keys": English for one place only, where it must differ from "en" there, by
    "<where>/<key>" (the menu entry 閉じる that means "Off": {"menu/<key>": "Off"});
  - "note": optional, e.g. which line a translation was taken from.
- manifest.json: schema, version, the game content it was made for, the number of entries,
  and the size and SHA-256 of english.jsonl.

workspace/translation/local.jsonl, in the same format, holds lines translated on this PC
(step 2 of docs/TRANSLATION_PLAN.md). They fill gaps: the database wins.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA = 1
DATA = "english.jsonl"
MANIFEST = "manifest.json"
LOCAL = "local.jsonl"
PROGRAM_DIR = Path("translation")  # shipped with the launcher
WORKSPACE_DIR = Path("workspace/translation")  # newer downloads, local lines, caches
REPOSITORY = "ph1-st/ap-mod-launcher"
RAW = f"https://raw.githubusercontent.com/{REPOSITORY}/main/translation/"
STATUSES = ("reviewed", "official", "machine", "skip")
PLACES = ("game", "menu", "startup", "sdk")
MAX_MANIFEST = 64 * 1024
MAX_DATA = 128 * 1024 * 1024
_DIGEST = re.compile(r"[0-9a-f]{64}")


class DatabaseError(RuntimeError):
    """A translation copy or download that cannot be used (the message says why)."""


@dataclass
class Entry:
    jp: str
    en: str
    status: str = "reviewed"
    by: str = ""
    where: list[str] = field(default_factory=list)
    keys: dict[str, str] = field(default_factory=dict)
    note: str = ""

    def english(self, place: str | None = None) -> str | None:
        """The English shown at `place` ("menu/<key>"), None for none or a skipped line."""
        if self.status == "skip":
            return None
        if place is not None and place in self.keys:
            return self.keys[place] or None
        return self.en or None

    def to_dict(self) -> dict:
        out: dict = {"jp": self.jp, "en": self.en, "status": self.status}
        if self.by:
            out["by"] = self.by
        if self.where:
            out["where"] = sorted(set(self.where), key=_place_order)
        if self.keys:
            out["keys"] = dict(sorted(self.keys.items()))
        if self.note:
            out["note"] = self.note
        return out

    @classmethod
    def from_dict(cls, data: dict) -> Entry:
        jp, en = data.get("jp"), data.get("en", "")
        status = data.get("status", "reviewed")
        where = data.get("where", [])
        keys = data.get("keys", {})
        if (
            not isinstance(jp, str)
            or not jp
            or not isinstance(en, str)
            or status not in STATUSES
            or not isinstance(where, list)
            or not all(isinstance(w, str) for w in where)
            or not isinstance(keys, dict)
            or not all(isinstance(k, str) and isinstance(v, str) for k, v in keys.items())
        ):
            raise ValueError("not a translation entry")
        return cls(
            jp,
            en,
            status,
            str(data.get("by", "")),
            list(where),
            dict(keys),
            str(data.get("note", "")),
        )


def _place_order(place: str) -> tuple[int, str]:
    return (PLACES.index(place) if place in PLACES else len(PLACES), place)


def version_key(version: str) -> tuple[int, ...]:
    """Versions compare by their numbers: "2026.12.06.1" -> (2026, 12, 6, 1)."""
    return tuple(int(n) for n in re.findall(r"\d+", str(version)))


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --------------------------------------------------------------------------- the file
def parse(data: bytes) -> dict[str, Entry]:
    """Entries of an english.jsonl by their Japanese (DatabaseError if one is unreadable).
    Lines end with "\\n" only: the text may hold other line separators (U+2028)."""
    entries: dict[str, Entry] = {}
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DatabaseError("The translation is not UTF-8 text.") from exc
    for number, raw in enumerate(text.split("\n"), 1):
        if not raw.strip():
            continue
        try:
            entry = Entry.from_dict(json.loads(raw))
        except (ValueError, TypeError, AttributeError) as exc:
            raise DatabaseError(f"Line {number} of the translation is unreadable.") from exc
        if entry.jp in entries:
            raise DatabaseError(f"Line {number} of the translation repeats a Japanese text.")
        entries[entry.jp] = entry
    return entries


def dump(entries: Iterable[Entry]) -> bytes:
    """english.jsonl: sorted by the Japanese, so a new version is a readable diff."""
    lines = [
        json.dumps(entry.to_dict(), ensure_ascii=False)
        for entry in sorted(entries, key=lambda e: e.jp)
    ]
    return ("\n".join(lines) + "\n").encode("utf-8") if lines else b""


def manifest_for(data: bytes, version: str, game: str) -> dict:
    """The manifest of an english.jsonl (`game`: the game content it was made for)."""
    entries = parse(data)
    counts = Counter(entry.status for entry in entries.values())
    return {
        "schema": SCHEMA,
        "version": version,
        "game": game,
        "file": DATA,
        "size": len(data),
        "sha256": sha256(data),
        "entries": len(entries),
        "status": {status: counts[status] for status in STATUSES if counts[status]},
    }


def valid_manifest(manifest) -> bool:
    return (
        isinstance(manifest, dict)
        and manifest.get("schema") == SCHEMA
        and isinstance(manifest.get("version"), str)
        and bool(version_key(manifest["version"]))
        and manifest.get("file") == DATA
        and isinstance(manifest.get("size"), int)
        and 0 < manifest["size"] <= MAX_DATA
        and isinstance(manifest.get("sha256"), str)
        and bool(_DIGEST.fullmatch(manifest["sha256"]))
        and isinstance(manifest.get("entries"), int)
    )


def write(folder: Path, entries: Iterable[Entry], version: str, game: str) -> dict:
    """Write english.jsonl and its manifest (manifest last: a half-written copy is not
    used, read_copy checks the size)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    data = dump(entries)
    manifest = manifest_for(data, version, game)
    _write_atomic(folder / DATA, data)
    _write_atomic(folder / MANIFEST, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    return manifest


def _write_atomic(path: Path, data: bytes) -> None:
    partial = path.with_name(path.name + ".part")
    try:
        partial.write_bytes(data)
        os.replace(partial, path)
    finally:
        partial.unlink(missing_ok=True)


# --------------------------------------------------------------------------- copies
@dataclass(frozen=True)
class Copy:
    """One complete copy of the database: its folder, manifest and where it came from."""

    folder: Path
    manifest: dict
    source: str  # "program" (shipped) or "downloaded"

    @property
    def version(self) -> str:
        return self.manifest["version"]

    @property
    def key(self) -> tuple[int, ...]:
        return version_key(self.version)

    @property
    def data(self) -> Path:
        return self.folder / DATA


def read_copy(folder: Path, source: str) -> Copy | None:
    """The copy in `folder`, if its manifest is readable and the file has its size (the
    SHA-256 is checked when a copy is downloaded; reading 30 MB on every look is slow)."""
    folder = Path(folder)
    try:
        manifest = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        if not valid_manifest(manifest) or (folder / DATA).stat().st_size != manifest["size"]:
            return None
    except (OSError, ValueError):
        return None
    return Copy(folder, manifest, source)


def current(program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR) -> Copy | None:
    """The newest complete copy (the shipped one when both have the same version)."""
    copies = [
        c
        for c in (read_copy(program, "program"), read_copy(workspace, "downloaded"))
        if c is not None
    ]
    if not copies:
        return None
    return max(copies, key=lambda c: (c.key, c.source == "program"))


def local_path(workspace: Path = WORKSPACE_DIR) -> Path:
    return Path(workspace) / LOCAL


def fingerprint(program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR) -> str:
    """What a game-file build used: the version, and the local lines if there are any (a
    change to either means building again)."""
    copy = current(program, workspace)
    if copy is None:
        return ""
    local = local_path(workspace)
    try:
        extra = local.read_bytes()
    except OSError:
        extra = b""
    return copy.version + (f"+local-{sha256(extra)[:12]}" if extra.strip() else "")


@dataclass
class Database:
    entries: dict[str, Entry]
    copy: Copy
    local: int = 0  # lines from local.jsonl that the database does not have

    @property
    def version(self) -> str:
        return self.copy.version

    def english(self, jp: str, place: str | None = None) -> str | None:
        entry = self.entries.get(jp)
        return entry.english(place) if entry is not None else None

    def pairs(self) -> Iterator[tuple[str, str]]:
        """(Japanese, English) of every line shown in English."""
        for entry in self.entries.values():
            en = entry.english()
            if en is not None and en != entry.jp:
                yield entry.jp, en

    def __len__(self) -> int:
        return len(self.entries)


def load(
    program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR, log=print
) -> Database | None:
    """The newest copy, with this PC's local lines filling its gaps (None: no copy)."""
    copy = current(program, workspace)
    if copy is None:
        return None
    entries = parse(copy.data.read_bytes())
    added = 0
    local = local_path(workspace)
    if local.exists():
        try:
            for jp, entry in parse(local.read_bytes()).items():
                if jp not in entries:
                    entries[jp] = entry
                    added += 1
        except (OSError, DatabaseError) as exc:  # the database alone still works
            log(f"Local translation lines skipped: {exc}")
    return Database(entries, copy, added)


# --------------------------------------------------------------------------- updates
class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise DatabaseError("The download was redirected away from HTTPS.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, limit: int, timeout: float = 60.0) -> bytes:
    """A file over HTTPS, at most `limit` bytes (gzip accepted: GitHub sends text packed)."""
    if not url.startswith("https://"):
        raise DatabaseError("Downloads must use HTTPS.")
    request = urllib.request.Request(
        url, headers={"User-Agent": "AP-Mod-Launcher", "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.build_opener(_HttpsOnly).open(request, timeout=timeout) as response:
            data = response.read(limit + 1)
            packed = response.headers.get("Content-Encoding", "").lower() == "gzip"
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise DatabaseError("GitHub is busy; try again later.") from exc
        raise DatabaseError(f"GitHub answered {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DatabaseError("Could not reach GitHub: check the internet connection.") from exc
    if len(data) > limit:
        raise DatabaseError("The download is larger than allowed.")
    if packed:
        try:
            unpacker = zlib.decompressobj(16 + zlib.MAX_WBITS)
            data = unpacker.decompress(data, limit + 1)
        except zlib.error as exc:
            raise DatabaseError("The download is damaged; try again.") from exc
        if len(data) > limit:
            raise DatabaseError("The download is larger than allowed.")
        if not unpacker.eof:
            raise DatabaseError("The download was cut off; try again.")
    return data


def update(
    program: Path = PROGRAM_DIR,
    workspace: Path = WORKSPACE_DIR,
    get: Callable[[str, int], bytes] = fetch,
    log=print,
) -> dict:
    """Download the repository's translation if it is newer than the newest copy here.
    Nothing changes unless the whole file arrived and matches its manifest."""
    have = current(program, workspace)
    try:
        remote = json.loads(get(RAW + MANIFEST, MAX_MANIFEST).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise DatabaseError("The translation's manifest on GitHub is unreadable.") from exc
    if isinstance(remote, dict) and isinstance(remote.get("schema"), int):
        if remote["schema"] > SCHEMA:
            return {
                "updated": False,
                "version": have.version if have else "",
                "message": "A newer translation is out; it needs a newer launcher.",
            }
    if not valid_manifest(remote):
        raise DatabaseError("The translation's manifest on GitHub is unreadable.")
    if have is not None and version_key(remote["version"]) <= have.key:
        return {
            "updated": False,
            "version": have.version,
            "message": f"The translation is up to date ({have.version}).",
        }
    log(f"Downloading translation {remote['version']} ...")
    data = get(RAW + remote["file"], remote["size"])
    if len(data) != remote["size"] or sha256(data) != remote["sha256"]:
        raise DatabaseError(
            "The downloaded translation does not match its manifest (GitHub may still be "
            "publishing it); try again in a few minutes."
        )
    if len(parse(data)) != remote["entries"]:
        raise DatabaseError("The downloaded translation is incomplete; try again later.")
    workspace = Path(workspace)
    workspace.mkdir(parents=True, exist_ok=True)
    _write_atomic(workspace / DATA, data)
    _write_atomic(workspace / MANIFEST, (json.dumps(remote, indent=2) + "\n").encode("utf-8"))
    return {
        "updated": True,
        "version": remote["version"],
        "message": f"Translation {remote['version']} downloaded ({remote['entries']:,} lines).",
    }


def status(program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR) -> dict:
    """What Settings shows: the version in use, its line counts and where it came from."""
    copy = current(program, workspace)
    if copy is None:
        return {"version": "", "entries": 0, "source": "", "status": {}}
    return {
        "version": copy.version,
        "entries": copy.manifest["entries"],
        "source": copy.source,
        "status": copy.manifest.get("status", {}),
        "game": copy.manifest.get("game", ""),
    }


def gzip_size(data: bytes) -> int:
    """How much a download of `data` from GitHub takes (it sends text gzip-packed)."""
    return len(gzip.compress(data, 6))
