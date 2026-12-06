"""Find every Japanese line the game holds, exactly as the game stores it.

The game keeps its text in four places, the same four the other English patches read:

- "game": the string pool (VStringPool in raw_base, english.find_pool): dialogue, quests,
  items, skills ... Keyed by the string's position in the pool.
- "menu": the menu and button table (ast_staticTextKeyConfig): key -> text.
- "startup": the start-up messages, two CSV tables with a column per language:
  builtInLangString (resources.assets) and updatableBuiltInLangString.csv (static_package,
  which a game update can replace). Key -> the "jp" column.
- "sdk": the account and payment screens of the Yostar SDK, a key=value text file "ja"
  in resources.assets.

Every line keeps its exact text: line breaks, colour tags, {0} placeholders and spaces are
part of it, because the translation database finds a line by its text (the same SHA-256 of
the UTF-8 text the CPDD patch uses). A line found in several places is listed once per place.

Pool strings are sorted by script (kind_of):
- "japanese": the string has kana; or kanji only, all of them kanji the game's Japanese
  lines use (炎刃); or all Japanese characters (JIS X 0213) without developer markup
  (勇往邁進Ⅰ).
- "chinese": kanji only, with simplified forms Japanese does not have (龙, 剧), or with
  developer markup (Latin letters, "_", a leading 【tag】: 普攻4 hit5). These are the
  developers' labels left in the pool; the game shows very few of them. They are listed, so
  nothing is lost, but they are not Japanese text.
Kanji-only labels that pass as Japanese stay "japanese": a translation pass marks them
"skip". Strings without kana or kanji (English, numbers, file names) are not listed.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from ap_modding import english
from ap_modding.installation import GameInstall
from ap_modding.installer import original_path
from ap_modding.mmap_container import decode_mmap_bytes

KANA = re.compile(r"[぀-ヿㇰ-ㇿｦ-ﾟ]")
KANJI = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
MENU_TABLE = english.UI_TEXT
STARTUP_ASSET = english.STARTUP_TEXT  # builtInLangString, in resources.assets
UPDATABLE_STARTUP = "Assets/ResourcesAssets/UI/StaticPages/updatableBuiltInLangString.csv"
SDK_ASSET = "ja"  # the Yostar SDK's Japanese strings, in resources.assets
SOURCES = ("game", "menu", "startup", "sdk")


@dataclass(frozen=True)
class Line:
    """One Japanese line: where it is, its key there, its exact text and its script."""

    source: str
    key: str
    jp: str
    kind: str = "japanese"

    @property
    def sha256(self) -> str:
        return text_hash(self.jp)


def text_hash(text: str) -> str:
    """The key of a line in the translation database: SHA-256 of its UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def has_japanese(text: str) -> bool:
    return bool(KANA.search(text) or KANJI.search(text))


def japanese_kanji(texts: Iterable[str]) -> set[str]:
    """Every kanji the Japanese lines use (lines with kana: no Chinese text has kana)."""
    found: set[str] = set()
    for text in texts:
        if KANA.search(text):
            found.update(KANJI.findall(text))
    return found


DEVELOPER_LABEL = re.compile(r"[A-Za-z_|=]|^\s*【[^】]*】|\d+\s*[fF]\b|-\s*\d")


def japanese_character(ch: str) -> bool:
    """A kanji Japanese writing has (JIS X 0213); simplified forms such as 龙 or 剧 are not."""
    try:
        ch.encode("euc_jis_2004")
    except UnicodeEncodeError:
        return False
    return True


def kind_of(text: str, kanji: set[str]) -> str:
    """Whether a pool string is "japanese" or "chinese" (see the module). Kanji-only text is
    Japanese when every kanji is one the game's Japanese lines use, or when every kanji is
    a Japanese character and the text has no developer markup (Latin letters, "_", "|",
    a leading 【tag】, frame counts): rare kanji in names such as 勇往邁進 or 火炎焱 are not
    in the game's other lines. Measured on client 1.0.2 against the lines the CPDD patch
    translates (the ones the game's tables use): of 3,089 kanji-only lines, one is called
    Chinese (水沝淼！, 沝 is not a JIS character) besides 82 developer placeholders."""
    if KANA.search(text):
        return "japanese"
    found = KANJI.findall(text)
    if all(ch in kanji for ch in found):
        return "japanese"
    if all(ch in kanji or japanese_character(ch) for ch in found):
        return "chinese" if DEVELOPER_LABEL.search(text) else "japanese"
    return "chinese"


# --------------------------------------------------------------------------- the pool
def pool_strings(install: GameInstall, english_dir: Path) -> list[str]:
    """Every string of the game's text pool, by position (decoded as UTF-8)."""
    path = english.find_pool(install, english_dir)
    if path is None:
        raise RuntimeError("The game's text file was not found: let a game download finish.")
    decoded = decode_mmap_bytes(original_path(install, path).read_bytes())
    pool = english.StringPool(bytes(decoded.content), decoded.content_start)
    return [pool.raw(i).decode("utf-8", "replace") for i in range(pool.n)]


def game_lines(strings: list[str]) -> list[Line]:
    """The pool's Japanese-script strings, each once (at its first position)."""
    kanji = japanese_kanji(strings)
    seen: set[str] = set()
    out = []
    for i, text in enumerate(strings):
        if text and text not in seen and has_japanese(text):
            seen.add(text)
            out.append(Line("game", str(i), text, kind_of(text, kanji)))
    return out


# --------------------------------------------------------------------------- tables
def menu_lines(entries: Iterable[dict]) -> list[Line]:
    """The menu table's entries ({"key", "value"}) with Japanese in them."""
    return [
        Line("menu", str(e.get("key", "")), e["value"])
        for e in entries
        if isinstance(e.get("value"), str) and has_japanese(e["value"])
    ]


def csv_rows(text: str) -> list[dict[str, str]]:
    """The records of a start-up CSV (header key,chs,cht,en,jp,kr) as column -> exact text
    (a short record has only its first columns)."""
    records = english._csv_records(text)
    if not records:
        return []
    head = [english._csv_value(text[a:b]).lstrip("﻿") for a, b in records[0]]
    return [
        {
            name: english._csv_value(text[slice(*span)])
            for name, span in zip(head, fields, strict=False)
        }
        for fields in records[1:]
    ]


def csv_lines(text: str, table: str) -> list[Line]:
    """The "jp" column of a start-up CSV, keyed "table/key"."""
    return [
        Line("startup", f"{table}/{row['key']}", row["jp"])
        for row in csv_rows(text)
        if "key" in row and has_japanese(row.get("jp", ""))
    ]


def sdk_pairs(text: str) -> list[tuple[str, str]]:
    """(key, value) of the SDK's key=value string files ("//" starts a comment line)."""
    out = []
    for raw in text.lstrip("\ufeff").split("\n"):
        line = raw[:-1] if raw.endswith("\r") else raw
        if not line or line.lstrip().startswith("//") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out.append((key.strip(), value))
    return out


def sdk_lines(text: str) -> list[Line]:
    """The SDK's Japanese strings."""
    return [Line("sdk", key, value) for key, value in sdk_pairs(text) if has_japanese(value)]


# --------------------------------------------------------------------------- the game
def text_assets(data: bytes, names: set[str]) -> dict[str, str]:
    """TextAssets of a serialized file by name (UTF-8 text)."""
    import UnityPy

    env = UnityPy.load(data)
    found = {}
    for sfile in env.files.values():
        for obj in getattr(sfile, "objects", {}).values():
            if obj.type.name != "TextAsset":
                continue
            asset = obj.read()
            if asset.m_Name in names and asset.m_Name not in found:
                script = asset.m_Script
                found[asset.m_Name] = (
                    script if isinstance(script, str) else script.decode("utf-8", "replace")
                )
    return found


def static_package_bundles(install: GameInstall) -> list[Path]:
    """The static package's bundles: downloaded copies first, then those in the build."""
    downloaded = install.bundle_dir("static")
    built_in = install.data_dir / "StreamingAssets" / ".res" / "static_package"
    out = []
    for folder in (downloaded, built_in):
        if folder.is_dir():
            out += sorted(folder.glob("*.r"))
    return out


def updatable_startup_text(install: GameInstall) -> str | None:
    """updatableBuiltInLangString.csv from the static package (None if not found)."""
    from ap_modding.unity_access import configure_unitypy

    unitypy, _ = configure_unitypy(install.metadata_path)
    for path in static_package_bundles(install):
        try:
            env = unitypy.load(original_path(install, path).read_bytes())
        except Exception:  # not a bundle this reader knows
            continue
        container = dict(env.container.items())
        obj = container.get(UPDATABLE_STARTUP) or container.get(UPDATABLE_STARTUP.lower())
        if obj is not None:
            script = obj.read().m_Script
            return script if isinstance(script, str) else script.decode("utf-8", "replace")
    return None


def scan(
    install: GameInstall,
    english_dir: Path,
    loader=None,
    sources: Iterable[str] = SOURCES,
    log=print,
) -> list[Line]:
    """Every Japanese line of the installed game (read only). `loader` (an AssetLoader)
    is needed for the menu table; without it the menus are left out."""
    sources = set(sources)
    lines: list[Line] = []
    if "game" in sources:
        found = game_lines(pool_strings(install, english_dir))
        lines += found
        chinese = sum(1 for line in found if line.kind == "chinese")
        log(f"Game text: {len(found) - chinese} Japanese lines ({chinese} Chinese labels)")
    if "menu" in sources:
        if loader is None:
            log("Menus: skipped (no asset loader)")
        else:
            objects = loader.objects_at(MENU_TABLE, "MonoBehaviour")
            table = next(
                (o for o in objects if o.tree().get("m_Name") == Path(MENU_TABLE).stem), None
            )
            found = menu_lines(table.tree().get("list", [])) if table is not None else []
            lines += found
            log(f"Menus: {len(found)} lines")
    resources = None
    if sources & {"startup", "sdk"}:
        data = original_path(install, install.data_dir / "resources.assets").read_bytes()
        resources = text_assets(data, {STARTUP_ASSET, SDK_ASSET})
    if "startup" in sources:
        found = csv_lines(resources.get(STARTUP_ASSET, ""), STARTUP_ASSET)
        updatable = updatable_startup_text(install)
        if updatable is not None:
            found += csv_lines(updatable, "updatableBuiltInLangString")
        lines += found
        log(f"Start-up messages: {len(found)} lines")
    if "sdk" in sources:
        found = sdk_lines(resources.get(SDK_ASSET, ""))
        lines += found
        log(f"Account and payment screens: {len(found)} lines")
    return lines


def coverage(lines: Iterable[Line], db) -> tuple[dict, list[Line], list[Line]]:
    """Which of the game's lines the translation database (translation_db.Database) gives
    English, as file mode applies it (game text also through lines with other spacing or
    numbers). Returns per place {"japanese", "translated", "chinese"}, the Japanese lines
    without English and the Chinese labels without English (each text once per place)."""
    table = english.translation_table(db.pairs())
    templates = english.number_templates(table)
    counts = {place: {"japanese": 0, "translated": 0, "chinese": 0} for place in SOURCES}
    missing: list[Line] = []
    labels: list[Line] = []
    seen: set[tuple[str, str]] = set()
    for line in lines:
        if (line.source, line.jp) in seen:
            continue
        seen.add((line.source, line.jp))
        done = db.english(line.jp) is not None
        if not done and line.source == "game":
            done = english.translate(line.jp.encode(), table, templates)[0] is not None
        place = counts.setdefault(line.source, {"japanese": 0, "translated": 0, "chinese": 0})
        if line.kind == "chinese":
            place["chinese"] += 1
            if not done:
                labels.append(line)
            continue
        place["japanese"] += 1
        if done:
            place["translated"] += 1
        else:
            missing.append(line)
    return counts, missing, labels


def write_lines(lines: Iterable[Line], path: Path) -> None:
    """One JSON object per line: source, key, jp, kind, sha256."""
    with Path(path).open("w", encoding="utf-8", newline="\n") as fh:
        for line in lines:
            fh.write(json.dumps({**asdict(line), "sha256": line.sha256}, ensure_ascii=False) + "\n")


def read_lines(path: Path) -> Iterator[Line]:
    with Path(path).open(encoding="utf-8") as fh:
        for raw in fh:
            if raw.strip():
                entry = json.loads(raw)
                yield Line(
                    entry["source"], entry["key"], entry["jp"], entry.get("kind", "japanese")
                )
