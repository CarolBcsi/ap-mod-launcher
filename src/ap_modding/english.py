"""English in the game files: the launcher's translation database (translation_db.py)
patched into the game's text, so it can be toggled together with model mods. The approach
(asset replacement) is acedus's, ported from his Rust patcher (repack.rs). The game keeps
its Japanese text in these places, and every line is found by its exact Japanese text:

- Game text (dialogue, quests, items, skills ...): one VStringPool file in raw_base_package
  (an MMap container: AES-wrapped key block, then a per-4 KB XOR stream). The pool is
  decrypted, every string that has a translation is replaced (strings may change length:
  the offset table and records are rebuilt), re-encrypted with the file's own key block,
  and the raw_base catalog entry is updated. Matching by text makes the translation fit
  later game versions too; a line whose numbers changed in an update reuses the
  translation of the same line (same numbers in the same order in both).
- Menu and button labels: one key -> text table in a UI bundle. Its values are replaced
  (with the English for that key where the database has one), and the bundle is
  re-encrypted and spliced into its pack with the catalog updated, as for a model mod.
- Start-up messages (loading, download and error dialogs): a CSV TextAsset in
  resources.assets. Its Japanese column gets the database's English, else the CSV's own.
- Account and payment screens (the Yostar SDK): its "ja" key=value TextAsset, also in
  resources.assets. Only these two objects of that file change.
"""

from __future__ import annotations

import hashlib
import json
import re
import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ap_modding import translation_db
from ap_modding.catalog import current_manifest
from ap_modding.installation import GameInstall
from ap_modding.installer import original_path
from ap_modding.mmap_container import decode_mmap_bytes, xor_mmap_in_place
from ap_modding.patchset import rebuild_bundles
from ap_modding.yoo_manifest import Manifest

NULL_LEN = 0xFFFFFFFF
OWNER = "English"
UI_TEXT = "Assets/ResourcesLang/jp/UI/StaticText/ast_staticTextKeyConfig.asset"
STARTUP_TEXT = "builtInLangString"  # TextAsset in resources.assets
SDK_TEXT = "ja"  # the Yostar SDK's Japanese strings, a TextAsset in resources.assets
NUMBER = re.compile(rb"\d+(?:\.\d+)?")
WHITESPACE = re.compile(rb"\s+")
FORMAT_CODE = re.compile(r"\{[^{}]*\}|%[-+0-9.]*[sdfi]")
POSITIONAL_CODE = re.compile(r"\{\d+[^{}]*\}|%[-+0-9.]*[sdfi]")
NAMED_CODE = re.compile(r"\{([A-Za-z_]\w*)\}")
POOL_MIN_BYTES = 10_000_000  # the text pack is over 100 MB; smaller packs are not read


@dataclass(frozen=True)
class TranslationStatus:
    """The translation copy selected for this installation."""

    path: Path | None
    available: bool
    compatible: bool
    reason: str
    source: str  # "program" (shipped with the launcher) or "downloaded"
    version: str = ""

    @property
    def enabled(self) -> bool:
        return self.available and self.compatible


def resolve(
    install: GameInstall | None = None,
    program: Path = translation_db.PROGRAM_DIR,
    workspace: Path = translation_db.WORKSPACE_DIR,
) -> TranslationStatus:
    """The newest translation copy, and whether it can be applied to this game (its text
    file is found)."""
    copy = translation_db.current(program, workspace)
    if copy is None:
        return TranslationStatus(
            None,
            False,
            False,
            "The translation is missing: press Settings > Translation > Check now, or "
            "download the launcher again.",
            "",
        )
    if install is not None and not matches(install, workspace):
        return TranslationStatus(
            copy.folder,
            True,
            False,
            "The game's text file was not found. Let a game update finish or undo other "
            "English patches.",
            copy.source,
            copy.version,
        )
    return TranslationStatus(
        copy.folder, True, True, f"Translation {copy.version}", copy.source, copy.version
    )


class StringPool:
    """VStringHashWR pool over a decrypted payload (offsets are file offsets, base = DATA)."""

    def __init__(self, data: bytes, base: int):
        self.data, self.base = data, base
        a_total, a_start, bucket_start, node_start, n_buckets, n = struct.unpack_from(
            "<6i", data, 0
        )
        if (
            a_start != base
            or bucket_start != base + 24
            or node_start != bucket_start + 4 * n_buckets
        ):
            raise ValueError("string pool: section A header mismatch")
        self.b_bin = a_total
        b_total, b_start, off_start, data_start, count = struct.unpack_from("<5i", data, a_total)
        if (
            b_start != a_total + base
            or off_start != b_start + 20
            or data_start != off_start + 4 * count
            or count != n
            or a_total + b_total != len(data)
        ):
            raise ValueError("string pool: section B header mismatch")
        self.b_start, self.off_start, self.data_start, self.n = b_start, off_start, data_start, n
        offs = np.frombuffer(data, "<i4", n, off_start - base).astype(np.int64) - base
        u8 = np.frombuffer(data, np.uint8)
        self.pos = offs
        self.lens = (
            u8[offs].astype(np.uint32)
            | u8[offs + 1].astype(np.uint32) << 8
            | u8[offs + 2].astype(np.uint32) << 16
            | u8[offs + 3].astype(np.uint32) << 24
        )

    def raw(self, i: int) -> bytes:
        n = int(self.lens[i])
        if n == NULL_LEN:
            return b""
        p = int(self.pos[i]) + 4
        return self.data[p : p + n]

    def rebuild(self, edits: dict[int, bytes]) -> bytes:
        """Pool with strings replaced by index; section A (hash table) is kept verbatim."""
        records = []
        for i in range(self.n):
            p, n = int(self.pos[i]), int(self.lens[i])
            if n == NULL_LEN:
                records.append(self.data[p : p + 4])
            elif i in edits and edits[i] != self.data[p + 4 : p + 4 + n]:
                records.append(struct.pack("<I", len(edits[i])) + edits[i])
            else:
                records.append(self.data[p : p + 4 + n])
        sizes = np.array([len(r) for r in records], dtype=np.int64)
        total = int(sizes.sum())
        b_total = (self.data_start - self.b_start) + total
        if self.b_start + b_total > 0x7FFFFFFF:
            raise ValueError("rebuilt pool exceeds the int32 offset range")
        offsets = self.data_start + np.concatenate([[0], np.cumsum(sizes)[:-1]])
        header = struct.pack("<5i", b_total, self.b_start, self.off_start, self.data_start, self.n)
        return b"".join(
            [self.data[: self.b_bin], header, offsets.astype("<i4").tobytes(), *records]
        )


def translation_table(pairs) -> dict[bytes, bytes]:
    """Japanese -> English (UTF-8) for the game text, from (Japanese, English) pairs (the
    first pair of a Japanese text counts), plus aliases for split and re-spaced lines."""
    table = {}
    for jp, en in pairs:
        if en and en != jp:
            table.setdefault(jp.encode(), en.encode())
    # Client updates sometimes split a dialogue paragraph into one string per line, or
    # change a stored line break to spaces. Add only aliases that have one unambiguous
    # English result across the complete translation set; canonical entries always win.
    aliases: dict[bytes, set[bytes]] = {}
    for jp, en in tuple(table.items()):
        normalized_jp = WHITESPACE.sub(b" ", jp.strip())
        normalized_en = WHITESPACE.sub(b" ", en.strip())
        if normalized_jp and normalized_jp != jp:
            aliases.setdefault(normalized_jp, set()).add(normalized_en)
        jp_lines = [line.strip() for line in jp.splitlines() if line.strip()]
        en_lines = [line.strip() for line in en.splitlines() if line.strip()]
        if len(jp_lines) > 1 and len(jp_lines) == len(en_lines):
            for jp_line, en_line in zip(jp_lines, en_lines, strict=True):
                aliases.setdefault(jp_line, set()).add(en_line)
    for jp, choices in aliases.items():
        if jp not in table and len(choices) == 1:
            table[jp] = next(iter(choices))
    return table


def number_templates(table: dict[bytes, bytes]) -> dict[bytes, bytes]:
    """Japanese with its numbers blanked -> English blanked the same way, from lines whose
    English has the same numbers in the same order (only where that English is unique)."""
    found: dict[bytes, set[bytes]] = {}
    for jp, en in table.items():
        numbers = NUMBER.findall(jp)
        if numbers and b"\0" not in jp and numbers == NUMBER.findall(en):
            found.setdefault(NUMBER.sub(b"\0", jp), set()).add(NUMBER.sub(b"\0", en))
    return {jp: ens.pop() for jp, ens in found.items() if len(ens) == 1}


def translate(raw: bytes, table: dict, templates: dict) -> tuple[bytes | None, bool]:
    """English for one game string (None: no translation); True if reused by numbers."""
    en = table.get(raw)
    if en is not None:
        return en, False
    core = raw.strip()
    if core and core != raw and core in table:  # the game's spaces or breaks around the text
        start = raw.index(core)
        return raw[:start] + table[core].strip() + raw[start + len(core) :], False
    normalized = WHITESPACE.sub(b" ", core)
    if normalized and normalized != core and normalized in table:
        start = raw.index(core)
        return raw[:start] + table[normalized].strip() + raw[start + len(core) :], False
    if templates and b"\0" not in raw and NUMBER.search(raw):
        english = templates.get(NUMBER.sub(b"\0", raw))
        if english is not None:
            numbers = iter(NUMBER.findall(raw))
            return re.sub(b"\0", lambda _: next(numbers), english), True
    return None, False


def apply_english(
    install: GameInstall,
    db: translation_db.Database,
    patch,
    log=print,
    loader=None,
    cache: Path = translation_db.WORKSPACE_DIR,
) -> dict:
    """Game text, plus menu labels (needs the asset loader), start-up messages and the
    account screens. `cache`: where find_pool keeps what it found."""
    pool_path = find_pool(install, cache)
    if pool_path is None:
        raise RuntimeError("The game's text file was not found (unknown game version).")
    pool_bytes = original_path(install, pool_path).read_bytes()
    decoded = decode_mmap_bytes(pool_bytes)
    base = decoded.content_start
    plain = bytes(decoded.content)
    pool = StringPool(plain, base)
    table = translation_table(db.pairs())
    templates = number_templates(table)
    edits, by_number = {}, 0
    for i in range(pool.n):
        raw = pool.raw(i)
        if raw:
            en, reused = translate(raw, table, templates)
            if en is not None and en != raw:
                edits[i] = en
                by_number += reused
    new_plain = pool.rebuild(edits)
    StringPool(new_plain, base)  # must parse again
    buf = bytearray(pool_bytes[:base]) + bytearray(new_plain)
    xor_mmap_in_place(buf, base, decoded_key(pool_bytes))
    raw_manifest = current_manifest_for(install, "raw-base")
    patch.splice(raw_manifest, pool_path, {0: bytes(buf)}, owner=OWNER)
    reused = f" ({by_number} with other numbers than the translated line)" if by_number else ""
    log(f"English: {len(edits)} of {pool.n} game strings translated{reused}")
    menus = apply_ui_text(loader, db, patch, log) if loader is not None else 0
    startup, sdk = apply_resources_text(install, db, patch, log)
    return {
        "strings": len(edits),
        "by_number": by_number,
        "menus": menus,
        "startup": startup,
        "sdk": sdk,
    }


def format_codes(text: str) -> list[str]:
    """The {0} / %s style codes the game fills in: a translation must keep exactly these."""
    return sorted(FORMAT_CODE.findall(text))


def fits(en: str | None, jp: str) -> bool:
    """Can `en` replace `jp`? It must differ and keep the codes the game fills in by position
    ({0}, {1:N0}, %s) exactly, or the game's formatting fails. Named ones ({playerName},
    {highlight}) are replaced wherever they stand: the English may use them more or less
    often, but only names the Japanese has."""
    if not (en and en.strip()) or en == jp:
        return False
    if sorted(POSITIONAL_CODE.findall(en)) != sorted(POSITIONAL_CODE.findall(jp)):
        return False
    return set(NAMED_CODE.findall(en)) <= set(NAMED_CODE.findall(jp))


def apply_ui_text(loader, db: translation_db.Database, patch, log=print) -> int:
    """Menu and button labels: each value of the game's UI text table in English (the
    English for that key where the database has one)."""
    try:
        objects = loader.objects_at(UI_TEXT, "MonoBehaviour")
    except KeyError:
        objects = []
    table = next((o for o in objects if o.tree().get("m_Name") == Path(UI_TEXT).stem), None)
    if table is None:
        log("English: menu texts skipped (not found in this client)")
        return 0
    tree = table.tree()
    changed = 0
    for entry in tree.get("list", []):
        jp = entry.get("value")
        if not isinstance(jp, str):
            continue
        en = db.english(jp, f"menu/{entry.get('key')}")
        if fits(en, jp):
            entry["value"] = en
            changed += 1
    if changed:
        table.reader.save_typetree(tree)
        ref = loader.ref_of(table.sfile)
        data = rebuild_bundles(loader, [ref])[ref]
        install = loader.install
        patch.splice(current_manifest(install), ref.file(install), {ref.offset: data}, owner=OWNER)
    log(f"English: {changed} menu and button texts translated")
    return changed


def apply_resources_text(
    install: GameInstall, db: translation_db.Database, patch, log=print
) -> tuple[int, int]:
    """Start-up messages and account screens, two TextAssets in resources.assets (only those
    two objects of the file change). Returns how many lines of each were translated."""
    target = install.data_dir / "resources.assets"
    if not target.exists():
        return 0, 0
    original = data = original_path(install, target).read_bytes()
    counts = []
    for name, english_of, what in (
        (STARTUP_TEXT, startup_english, "start-up messages"),
        (SDK_TEXT, sdk_english, "account and payment screen texts"),
    ):
        found = find_text_asset(data, name)
        if found is None:
            log(f"English: {what} skipped (not found in this client)")
            counts.append(0)
            continue
        path_id, start, size, script = found
        text, count = english_of(script.decode("utf-8"), db.english)
        if count:
            new_object = text_asset_bytes(name.encode(), text.encode("utf-8"))
            data = replace_object(data, path_id, start, size, new_object)
        log(f"English: {count} {what} translated")
        counts.append(count)
    if data != original:
        patch.replace(target, data, OWNER)
    return counts[0], counts[1]


def startup_english(text: str, english_of) -> tuple[str, int]:
    """The start-up CSV with its Japanese column in English: the database's
    (`english_of(jp, "startup/<key>")`), else the CSV's own English column. Every other field
    keeps its exact text."""
    records = _csv_records(text)
    if not records:
        return text, 0
    head = [_csv_value(text[a:b]).lstrip("﻿") for a, b in records[0]]
    if not {"key", "en", "jp"} <= set(head):
        return text, 0
    k, e, j = head.index("key"), head.index("en"), head.index("jp")
    out, last, count = [], 0, 0
    for fields in records[1:]:
        if len(fields) <= max(k, e, j):
            continue
        jp = _csv_value(text[slice(*fields[j])])
        en = english_of(jp, "startup/" + _csv_value(text[slice(*fields[k])]))
        if not fits(en, jp):
            en = _csv_value(text[slice(*fields[e])])
        if not jp.strip() or not fits(en, jp):
            continue
        a, b = fields[j]
        out += [text[last:a], _csv_field(en)]
        last = b
        count += 1
    out.append(text[last:])
    return "".join(out), count


def sdk_english(text: str, english_of) -> tuple[str, int]:
    """The SDK's key=value strings with the values in English (`english_of(value,
    "sdk/<key>")`). Comments ("//"), keys, line breaks and every other byte stay as they are."""
    out, count = [], 0
    for line in text.split("\n"):
        body = line[:-1] if line.endswith("\r") else line
        if "=" in body and not body.lstrip("﻿").lstrip().startswith("//"):
            key, jp = body.split("=", 1)
            en = english_of(jp, "sdk/" + key.strip())
            if fits(en, jp) and "\n" not in en and "\r" not in en:
                line = f"{key}={en}" + line[len(body) :]
                count += 1
        out.append(line)
    return "\n".join(out), count


def _csv_records(text: str) -> list[list[tuple[int, int]]]:
    """Records of a CSV text as (start, end) spans of each raw field (quotes included)."""
    records, fields, start, quoted = [], [], 0, False
    for i, c in enumerate(text):
        if c == '"':
            quoted = not quoted  # a doubled "" inside quotes toggles twice
        elif not quoted and c == ",":
            fields.append((start, i))
            start = i + 1
        elif not quoted and c == "\n":
            end = i - 1 if i > start and text[i - 1] == "\r" else i
            fields.append((start, end))
            records.append(fields)
            fields, start = [], i + 1
    if start < len(text) or fields:
        fields.append((start, len(text)))
        records.append(fields)
    return records


def _csv_value(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == raw[-1] == '"':
        return raw[1:-1].replace('""', '"')
    return raw


def _csv_field(value: str) -> str:
    if any(c in value for c in ',"\r\n '):
        return '"' + value.replace('"', '""') + '"'
    return value


def _string(data: bytes) -> bytes:
    """A serialized Unity string: length, bytes, padding to 4."""
    return struct.pack("<i", len(data)) + data + bytes(-len(data) % 4)


def text_asset_bytes(name: bytes, script: bytes) -> bytes:
    return _string(name) + _string(script)


def find_text_asset(data: bytes, name: str) -> tuple[int, int, int, bytes] | None:
    """(path id, data start, data size, text) of a TextAsset in a serialized file."""
    import UnityPy

    env = UnityPy.load(data)
    for sfile in env.files.values():
        for obj in getattr(sfile, "objects", {}).values():
            if obj.type.name != "TextAsset":
                continue
            raw = obj.get_raw_data()
            n = struct.unpack_from("<i", raw)[0]
            if raw[4 : 4 + n] != name.encode():
                continue
            at = 4 + n + (-n % 4)
            m = struct.unpack_from("<i", raw, at)[0]
            script = raw[at + 4 : at + 4 + m]
            if text_asset_bytes(name.encode(), script) != raw:
                return None  # a layout this code does not know: leave the file alone
            return obj.path_id, obj.byte_start, obj.byte_size, script
    return None


def replace_object(data: bytes, path_id: int, start: int, size: int, new: bytes) -> bytes:
    """A Unity serialized file (format 22+, little-endian metadata) with one object's data
    replaced: written in place when it fits, else appended at the end. Only that object's
    entry in the object table and the header's file size change."""
    version = struct.unpack_from(">I", data, 8)[0]
    file_size, data_offset = struct.unpack_from(">QQ", data, 24)
    if version < 22 or data[16] != 0 or file_size != len(data):
        raise ValueError("not a serialized file this code knows")
    entry = struct.pack("<qqI", path_id, start - data_offset, size)
    at = data.find(entry, 48, data_offset)
    if at < 0 or data.find(entry, at + 1, data_offset) >= 0:
        raise ValueError(f"object {path_id} not found in the object table")
    out = bytearray(data)
    if len(new) <= size:
        out[start : start + size] = new + bytes(size - len(new))
    else:
        start = -(-len(out) // 8) * 8
        out += bytes(start - len(out)) + new
    struct.pack_into("<qI", out, at + 8, start - data_offset, len(new))
    struct.pack_into(">Q", out, 24, len(out))
    return bytes(out)


def decoded_key(container: bytes) -> bytes:
    """The 4 KB XOR key of an MMap container (re-derived from its header)."""
    from ap_modding.mmap_container import _read_key_blob

    return _read_key_blob(container)[1]


def current_manifest_for(install: GameInstall, package: str) -> Path:
    manifests = install.manifests(package)
    if not manifests:
        raise FileNotFoundError(f"no {package} catalog in the client cache")
    return manifests[-1]


def _pack_stamp(path: Path | None) -> list | None:
    """Stable, cheap identity across backup/restore copies of a large text pack."""
    if path is None or not path.exists():
        return None
    size = path.stat().st_size
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        digest.update(fh.read(1 << 16))
        if size > 1 << 16:
            fh.seek(max(0, size - (1 << 16)))
            digest.update(fh.read(1 << 16))
    return [path.name, size, digest.hexdigest()]


def _packs_stamp(install: GameInstall, folder: Path, live: set[str]) -> list:
    """Size and time of every pack the catalog lists, as a scan sees them (the file and
    the copy it reads). A "not found" answer holds only while none of them changes."""
    stamp = []
    for name in sorted(live):
        path = folder / f"{name}.r"
        source = original_path(install, path)
        entry: list = [name]
        for file in (path,) if source == path else (path, source):
            try:
                stat = file.stat()
                entry += [stat.st_size, stat.st_mtime_ns]
            except OSError:
                entry += [None, None]
        stamp.append(entry)
    return stamp


def find_pool(install: GameInstall, cache_dir: Path) -> Path | None:
    """The pack that holds the game's text today. Game updates move the text into a new
    pack (the old one can stay on disk), so the current raw_base catalog decides: the pack
    the translation was made for if it is still listed, else the listed pack that reads as
    the text pool. The translation matches lines by their Japanese text, so it fits a new
    game version too; lines new in an update stay Japanese. Cached (decoding 130 MB is
    slow): a found pack while it and the catalog stay the same; "not found" while no
    listed pack changes. The game writes a new catalog before it downloads the packs, so
    a scan in between finds nothing until the download is done. `cache_dir` keeps that
    answer (.text-pack.json)."""
    cache_dir = Path(cache_dir)
    manifest = current_manifest_for(install, "raw-base")
    folder = install.bundle_dir("raw-base")
    live = set(Manifest.load(manifest).pack_names())
    stamp = [manifest.name, manifest.stat().st_size, manifest.stat().st_mtime_ns]
    packs = _packs_stamp(install, folder, live)  # before the scan: a later change counts
    cache = cache_dir / ".text-pack.json"
    try:
        known = json.loads(cache.read_text(encoding="utf-8"))
        if known["stamp"] == stamp:
            if known["pack"]:
                cached = folder / known["pack"]
                source_stamp = _pack_stamp(original_path(install, cached))
                if (
                    cached.stem in live
                    and source_stamp is not None
                    and known.get("pack_stamp") == source_stamp
                ):
                    return cached
            elif known.get("packs") == packs:
                return None
    except (OSError, ValueError, KeyError):
        pass
    preferred = []
    payload = next(cache_dir.glob("client-*.json"), None)
    if payload is not None:
        files = json.loads(payload.read_text(encoding="utf-8"))["files"]
        preferred = [Path(f).stem for f in files if f.endswith(".r") and "raw_base" in f]
    candidates = [folder / f"{s}.r" for s in preferred if s in live]
    others = [folder / f"{s}.r" for s in live if s not in preferred]
    others = sorted((f for f in others if f.exists()), key=lambda f: -f.stat().st_size)
    found, unread = None, False
    for path in candidates + others:
        if not path.exists() or path.stat().st_size < POOL_MIN_BYTES:
            continue
        try:
            data = original_path(install, path).read_bytes()
        except OSError:  # in use or still being written
            unread = True
            continue
        try:
            decoded = decode_mmap_bytes(data)
            StringPool(bytes(decoded.content), decoded.content_start)
        except Exception:  # not the text pool
            continue
        found = path
        break
    if found is None and unread:
        return None  # not cached: the next look reads that pack again
    try:
        if found is not None:
            entry = {
                "stamp": stamp,
                "pack": found.name,
                "pack_stamp": _pack_stamp(original_path(install, found)),
            }
        else:
            entry = {"stamp": stamp, "pack": "", "packs": packs}
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(entry), encoding="utf-8")
    except OSError:
        pass
    return found


def matches(install: GameInstall, cache: Path = translation_db.WORKSPACE_DIR) -> bool:
    """Can the translation be applied to this game version (its text pack is found)?"""
    try:
        return find_pool(install, cache) is not None
    except (OSError, ValueError, KeyError):
        return False


def credits(folder: Path) -> str:
    """The "## Credits" part of the translation's README.md."""
    readme = Path(folder) / "README.md"
    if not readme.exists():
        return ""
    text = readme.read_text(encoding="utf-8")
    match = re.search(r"## Credits\s+(.*?)\n## ", text, re.S)
    return match.group(1).strip() if match else ""
