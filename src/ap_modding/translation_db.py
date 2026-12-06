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
  and the size and SHA-256 of english.jsonl and of each file of the lore book.
- lore/: the lore book, the translation's context, made by reading the game's whole
  Japanese text: story.md, characters.md, world.md and style.md (what a translation model
  reads before it translates), glossary.jsonl (every name: "jp", "en", "type", "about") and
  scenes.jsonl (the story scene by scene: "kind", "title", "summary"). It comes with the
  database and changes with it (translators.py adds to it on this PC).

workspace/translation/local.jsonl, in the same format, holds lines translated on this PC
(step 2 of docs/TRANSLATION_PLAN.md). They fill gaps: the database wins.

The database comes from ph1st's repository unless the player chooses another source
(Settings > Translation): another GitHub repository with the same translation/ folder, or
any HTTPS folder with these files. A copy downloaded from another source is used even when
its version is lower than the shipped one (workspace/translation/origin.json says where it
came from).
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
ORIGIN = "origin.json"  # where the downloaded copy came from
LORE_DIR = "lore"
LORE_BOOK = ("style.md", "characters.md", "world.md", "story.md")  # in the order read
LORE_FILES = LORE_BOOK + ("glossary.jsonl", "scenes.jsonl")
STATUSES = ("reviewed", "official", "machine", "skip")
PLACES = ("game", "menu", "startup", "sdk")
MAX_MANIFEST = 64 * 1024
MAX_DATA = 128 * 1024 * 1024
MAX_LORE = 32 * 1024 * 1024  # one file of the lore book
_DIGEST = re.compile(r"[0-9a-f]{64}")
_REPO = re.compile(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:@([A-Za-z0-9_./-]+))?")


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


def manifest_for(data: bytes, version: str, game: str, folder: Path | None = None) -> dict:
    """The manifest of an english.jsonl (`game`: the game content it was made for), with
    the lore book's files that `folder`/lore holds."""
    entries = parse(data)
    counts = Counter(entry.status for entry in entries.values())
    manifest = {
        "schema": SCHEMA,
        "version": version,
        "game": game,
        "file": DATA,
        "size": len(data),
        "sha256": sha256(data),
        "entries": len(entries),
        "status": {status: counts[status] for status in STATUSES if counts[status]},
    }
    if folder is not None:
        lore = {}
        for name in LORE_FILES:
            path = Path(folder) / LORE_DIR / name
            if path.is_file():
                blob = path.read_bytes()
                lore[name] = {"size": len(blob), "sha256": sha256(blob)}
        if lore:
            manifest["lore"] = lore
    return manifest


def valid_lore(manifest: dict) -> dict:
    """The lore book's files a manifest lists, {name: {"size", "sha256"}} (only known names
    with a sane size and digest; a manifest without a lore book lists none)."""
    lore = manifest.get("lore")
    if not isinstance(lore, dict):
        return {}
    return {
        name: info
        for name, info in lore.items()
        if name in LORE_FILES
        and isinstance(info, dict)
        and isinstance(info.get("size"), int)
        and 0 < info["size"] <= MAX_LORE
        and isinstance(info.get("sha256"), str)
        and bool(_DIGEST.fullmatch(info["sha256"]))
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
    """Write english.jsonl and its manifest, which also lists the lore book in
    `folder`/lore (manifest last: a half-written copy is not used, read_copy checks the
    size)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    data = dump(entries)
    manifest = manifest_for(data, version, game, folder)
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

    def lore_files(self) -> dict[str, Path]:
        """The lore book's files of this copy that are there whole (size as listed)."""
        found = {}
        for name, info in valid_lore(self.manifest).items():
            path = self.folder / LORE_DIR / name
            try:
                if path.stat().st_size == info["size"]:
                    found[name] = path
            except OSError:
                continue
        return found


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
    """The newest complete copy (the shipped one when both have the same version); a copy
    downloaded from a source the player chose instead of ph1st's is used in any case."""
    shipped = read_copy(program, "program")
    downloaded = read_copy(workspace, "downloaded")
    if downloaded is not None and origin(workspace) != RAW:
        return downloaded
    copies = [c for c in (shipped, downloaded) if c is not None]
    if not copies:
        return None
    return max(copies, key=lambda c: (c.key, c.source == "program"))


def lore_files(program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR) -> dict[str, Path]:
    """The lore book of the copy in use; the other copy's if that one has none (a source
    that publishes only lines still gets the shipped lore book)."""
    copy = current(program, workspace)
    if copy is None:
        return {}
    found = copy.lore_files()
    if found:
        return found
    other = (
        read_copy(workspace, "downloaded")
        if copy.source == "program"
        else read_copy(program, "program")
    )
    return other.lore_files() if other is not None else {}


def source_url(text: str = "") -> str:
    """The folder a database is downloaded from: ph1st's (empty), a GitHub repository
    ("owner/repo", "owner/repo@branch" or its github.com address) whose translation/ folder
    has it, or any https:// folder with manifest.json in it."""
    text = (text or "").strip()
    if not text:
        return RAW
    github = re.fullmatch(
        r"https://github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?(?:/tree/([^\s]+?))?/?", text
    )
    if github:
        owner, repo, branch = github.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch or 'main'}/translation/"
    if text.lower().startswith("https://"):
        return text if text.endswith("/") else text + "/"
    short = _REPO.fullmatch(text)
    if short and not text.lower().startswith("http"):
        owner, repo, branch = short.groups()
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch or 'main'}/translation/"
    raise DatabaseError(
        "The source must be a GitHub repository (owner/name) or an https:// address."
    )


def origin(workspace: Path = WORKSPACE_DIR) -> str:
    """Where the downloaded copy came from (ph1st's repository unless the player chose
    another source)."""
    try:
        found = json.loads((Path(workspace) / ORIGIN).read_text(encoding="utf-8"))["source"]
        return found if isinstance(found, str) and found.startswith("https://") else RAW
    except (OSError, ValueError, KeyError, TypeError):
        return RAW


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
    source: str = "",
) -> dict:
    """Download the source's translation (ph1st's unless another is given) with its lore
    book if it is newer than the newest copy here, or in any case when the copy here came
    from another source. Nothing changes unless every file arrived and matches the manifest."""
    source = source_url(source)
    workspace = Path(workspace)
    have = current(program, workspace)
    switched = origin(workspace) != source and (
        source != RAW or read_copy(workspace, "downloaded") is not None
    )
    try:
        remote = json.loads(get(source + MANIFEST, MAX_MANIFEST).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise DatabaseError("The translation's manifest is unreadable.") from exc
    if isinstance(remote, dict) and isinstance(remote.get("schema"), int):
        if remote["schema"] > SCHEMA:
            return {
                "updated": False,
                "version": have.version if have else "",
                "message": "A newer translation is out; it needs a newer launcher.",
            }
    if not valid_manifest(remote):
        raise DatabaseError("The translation's manifest is unreadable.")
    if have is not None and not switched and version_key(remote["version"]) <= have.key:
        return {
            "updated": False,
            "version": have.version,
            "message": f"The translation is up to date ({have.version}).",
        }
    log(f"Downloading translation {remote['version']} ...")
    data = get(source + remote["file"], remote["size"])
    if len(data) != remote["size"] or sha256(data) != remote["sha256"]:
        raise DatabaseError(
            "The downloaded translation does not match its manifest (it may still be "
            "being published); try again in a few minutes."
        )
    if len(parse(data)) != remote["entries"]:
        raise DatabaseError("The downloaded translation is incomplete; try again later.")
    lore = {}
    for name, info in valid_lore(remote).items():
        blob = get(source + LORE_DIR + "/" + name, info["size"])
        if len(blob) != info["size"] or sha256(blob) != info["sha256"]:
            raise DatabaseError(
                "The downloaded lore book does not match its manifest; try again in a few minutes."
            )
        lore[name] = blob
    workspace.mkdir(parents=True, exist_ok=True)
    folder = workspace / LORE_DIR
    if lore:
        folder.mkdir(exist_ok=True)
    for name in LORE_FILES:  # the copy's lore book is exactly the manifest's
        if name in lore:
            _write_atomic(folder / name, lore[name])
        else:
            (folder / name).unlink(missing_ok=True)
    _write_atomic(workspace / DATA, data)
    _write_atomic(workspace / MANIFEST, (json.dumps(remote, indent=2) + "\n").encode("utf-8"))
    _write_atomic(workspace / ORIGIN, (json.dumps({"source": source}) + "\n").encode("utf-8"))
    book = " with its lore book" if lore else ""
    return {
        "updated": True,
        "version": remote["version"],
        "message": (
            f"Translation {remote['version']} downloaded ({remote['entries']:,} lines){book}."
        ),
    }


def status(program: Path = PROGRAM_DIR, workspace: Path = WORKSPACE_DIR) -> dict:
    """What Settings shows: the version in use, its line counts and where it came from."""
    copy = current(program, workspace)
    if copy is None:
        return {"version": "", "entries": 0, "source": "", "status": {}, "lore": 0}
    return {
        "version": copy.version,
        "entries": copy.manifest["entries"],
        "source": copy.source,
        "status": copy.manifest.get("status", {}),
        "game": copy.manifest.get("game", ""),
        "lore": len(copy.lore_files()),
        "from": origin(workspace) if copy.source == "downloaded" else RAW,
    }


def gzip_size(data: bytes) -> int:
    """How much a download of `data` from GitHub takes (it sends text gzip-packed)."""
    return len(gzip.compress(data, 6))
