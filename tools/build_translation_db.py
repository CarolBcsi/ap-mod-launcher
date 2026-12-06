"""Build the first version of the translation database (translation/) from the English data
the launcher used until now (english/) and the game's own English.

    uv run --no-sync python tools/build_translation_db.py --version 2026.12.06.1
        [--legacy english] [--out translation] [--catalog workspace/catalog.sqlite]

Every Japanese line of the installed game is listed (textscan.py), and gets:
- game text: acedus's and phist_'s English (english/strings.*.jsonl), as file mode applied
  it: lines whose spacing or numbers differ from a translated line get that line's English
  (noted in "note");
- menus: acedus's English by key (english/ui_text.json); where one Japanese text has
  other English in some places, those places get their own English ("keys");
- start-up messages: the game's own English (its CSV's en column), else phist_'s
  (english/startup_text.json);
- account and payment screens: the game's own English (the SDK's "en" file).
Lines of english/ that the game no longer has are kept (with no "where"). Nothing is
translated anew here: lines without English stay out (the scan lists them as missing).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from ap_modding import english, textscan, translation_db  # noqa: E402
from ap_modding.translation_db import Entry  # noqa: E402

TEXT_FILES = ("strings.translatable.jsonl", "strings.extra.jsonl")  # curated first
TRANSLATORS = {"acedy": "acedus", "acedus": "acedus", "phist": "phist"}


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line]


def legacy_lines(folder: Path) -> dict[str, tuple[str, str]]:
    """Japanese -> (English, translator) of the old game text files (the first one counts,
    as file mode had it)."""
    found: dict[str, tuple[str, str]] = {}
    for name in TEXT_FILES:
        for entry in read_jsonl(folder / name):
            jp, en = entry.get("jp", ""), entry.get("en", "")
            if jp and en and en != jp and jp not in found:
                found[jp] = (en, TRANSLATORS.get(entry.get("src", "phist"), "phist"))
    return found


def by_of(sources: set[str]) -> str:
    return "+".join(sorted(sources))


def derived_origins(legacy: dict[str, tuple[str, str]]):
    """Who translated the lines that file mode reused for other spacing or numbers:
    normalized Japanese -> translators, numbers-blanked Japanese -> translators."""
    spacing: dict[bytes, set[str]] = defaultdict(set)
    numbers: dict[bytes, set[str]] = defaultdict(set)
    for jp, (_, who) in legacy.items():
        raw = jp.encode()
        spacing[english.WHITESPACE.sub(b" ", raw.strip())].add(who)
        for line in raw.splitlines():
            if line.strip():
                spacing[line.strip()].add(who)
        if english.NUMBER.search(raw):
            numbers[english.NUMBER.sub(b"\0", raw)].add(who)
    return spacing, numbers


def game_entries(
    lines: list[textscan.Line], legacy: dict[str, tuple[str, str]], log
) -> dict[str, Entry]:
    table = english.translation_table((jp, en) for jp, (en, _) in legacy.items())
    templates = english.number_templates(table)
    spacing, numbers = derived_origins(legacy)
    entries: dict[str, Entry] = {}
    derived = Counter()
    for line in lines:
        if line.source != "game" or line.jp in entries:
            continue
        if line.jp in legacy:
            en, who = legacy[line.jp]
            entries[line.jp] = Entry(line.jp, en, "reviewed", who)
            continue
        raw = line.jp.encode()
        en, reused = english.translate(raw, table, templates)
        if en is None or en == raw:
            continue
        if reused:
            who = numbers.get(english.NUMBER.sub(b"\0", raw), set())
            note = "numbers changed from a translated line"
        else:
            core = english.WHITESPACE.sub(b" ", raw.strip())
            who = spacing.get(core, set()) or spacing.get(raw.strip(), set())
            note = "spacing or line breaks differ from a translated line"
        derived[note] += 1
        entries[line.jp] = Entry(line.jp, en.decode(), "reviewed", by_of(who), note=note)
    for note, count in derived.items():
        log(f"  game text: {count} lines with {note.split(' ')[0]} reused ({note})")
    return entries


def add_place(entries: dict[str, Entry], jp: str, place: str, english_by_key: dict, origin):
    """Give `jp` the English of each of its keys at `place` (menu, startup, sdk): the first
    entry of a Japanese text takes the most common English, other keys get their own."""
    entry = entries.get(jp)
    if entry is None:
        counts = Counter(english_by_key.values())
        en = max(english_by_key.values(), key=lambda e: counts[e])  # the first most common
        status, who = origin(en)
        entry = entries[jp] = Entry(jp, en, status, who)
    for key, en in english_by_key.items():
        if en != entry.en:
            entry.keys[f"{place}/{key}"] = en


def tidy_only(jp: str, en: str) -> bool:
    """English for a text without Japanese that only tidies it: full-width punctuation made
    plain (NEW RECORD！ -> NEW RECORD!) or a developer "jp" prefix dropped. Other changes
    of such labels in acedus's key list are left out: stray quotes ("lv:" -> "'lv:'") and
    letter-spaced titles squeezed (B  A  T  T  L  E   F  A  I  L  E  D)."""
    return unicodedata.normalize("NFKC", jp) == en or (jp.startswith("jp") and jp[2:] == en)


def place_entries(entries, rows, place: str, origin, log) -> None:
    """rows: (key, text, en or None) of one place; keys without English are left alone. A
    text without Japanese keeps its English only if it is the reviewed tidying (tidy_only)
    or the English is phist_'s own (start-up messages)."""
    by_jp: dict[str, dict[str, str]] = defaultdict(dict)
    untranslated_but_known = 0
    for key, jp, en in rows:
        if english.fits(en, jp):
            by_jp[jp][key] = en
        elif jp in entries and entries[jp].english() and english.fits(entries[jp].en, jp):
            untranslated_but_known += 1
    for jp, keys in by_jp.items():
        add_place(entries, jp, place, keys, origin)
        if place not in entries[jp].where:
            entries[jp].where.append(place)
    if untranslated_but_known:
        log(
            f"  {place}: {untranslated_but_known} entries had no English of their own and get "
            "the English of the same Japanese elsewhere"
        )


def game_version(install) -> str:
    stem = english.current_manifest_for(install, "raw-base").stem
    found = re.findall(r"\d+", stem)
    return found[-1] if found else ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--version", required=True, help="e.g. 2026.12.06.1")
    parser.add_argument("--legacy", type=Path, default=REPO / "english")
    parser.add_argument("--out", type=Path, default=REPO / "translation")
    parser.add_argument("--catalog", type=Path, default=REPO / "workspace" / "catalog.sqlite")
    parser.add_argument("--cache", type=Path, default=REPO / "workspace" / "translation")
    parser.add_argument("--game", default=None, help="the game folder (found if not given)")
    args = parser.parse_args()
    if not translation_db.version_key(args.version):
        raise SystemExit("--version needs numbers, e.g. 2026.12.06.1")

    from ap_modding.assets import AssetLoader
    from ap_modding.installation import GameInstall
    from ap_modding.installer import original_path

    install = GameInstall.discover(args.game) if args.game else GameInstall.discover()
    loader = AssetLoader(install, args.catalog)
    print(f"Game: {install.root} (content {game_version(install)})")
    lines = textscan.scan(install, args.cache, loader)
    legacy = legacy_lines(args.legacy)
    print(f"Old game text lines: {len(legacy):,}")
    entries = game_entries(lines, legacy, print)

    # menus: acedus's English by key (every value of the table, Japanese or not)
    ui = json.loads((args.legacy / "ui_text.json").read_text(encoding="utf-8"))
    objects = loader.objects_at(english.UI_TEXT, "MonoBehaviour")
    stem = Path(english.UI_TEXT).stem
    table = next(o for o in objects if o.tree().get("m_Name") == stem)
    menu_rows = []
    for item in table.tree().get("list", []):
        key, jp = str(item.get("key", "")), item.get("value")
        if isinstance(jp, str) and jp.strip():
            en = ui.get(key)
            if textscan.has_japanese(jp) or (en and tidy_only(jp, en)):
                menu_rows.append((key, jp, en))
    place_entries(entries, menu_rows, "menu", lambda en: ("reviewed", "acedus"), print)

    # start-up messages: the game's own English, else phist_'s
    data = original_path(install, install.data_dir / "resources.assets").read_bytes()
    assets = textscan.text_assets(data, {english.STARTUP_TEXT, english.SDK_TEXT, "en"})
    phist = json.loads((args.legacy / "startup_text.json").read_text(encoding="utf-8"))
    official: set[str] = set()
    startup_rows = []
    tables = [assets.get(english.STARTUP_TEXT, "")]
    updatable = textscan.updatable_startup_text(install)
    if updatable:
        tables.append(updatable)
    seen = set()
    for text in tables:
        for row in textscan.csv_rows(text):
            key, jp = row.get("key", ""), row.get("jp", "")
            if (key, jp) in seen or not jp.strip():
                continue
            seen.add((key, jp))
            en = row.get("en", "")
            if english.fits(en, jp):
                official.add(en)
            else:
                en = phist.get(key)
            startup_rows.append((key, jp, en))

    def startup_origin(en: str) -> tuple[str, str]:
        return ("official", "game") if en in official else ("reviewed", "phist")

    place_entries(entries, startup_rows, "startup", startup_origin, print)

    # account and payment screens: the SDK's own English
    sdk_en = dict(textscan.sdk_pairs(assets.get("en", "")))
    sdk_rows = [
        (key, jp, sdk_en.get(key))
        for key, jp in textscan.sdk_pairs(assets.get(english.SDK_TEXT, ""))
        if textscan.has_japanese(jp)
    ]
    place_entries(entries, sdk_rows, "sdk", lambda en: ("official", "game"), print)

    # where each line is shown
    for line in lines:
        entry = entries.get(line.jp)
        if entry is not None and line.source not in entry.where:
            entry.where.append(line.source)
    kept = 0
    for jp, (en, who) in legacy.items():
        if jp not in entries:
            entries[jp] = Entry(jp, en, "reviewed", who)
            kept += 1
    if kept:
        print(f"Old lines the game no longer has (kept): {kept:,}")

    manifest = translation_db.write(args.out, entries.values(), args.version, game_version(install))
    data = (args.out / translation_db.DATA).read_bytes()
    print(
        f"Wrote {args.out / translation_db.DATA}: {manifest['entries']:,} lines, "
        f"{manifest['size'] / 2**20:.1f} MB ({translation_db.gzip_size(data) / 2**20:.1f} MB "
        f"to download), {manifest['status']}"
    )
    report(lines, translation_db.parse(data))
    return 0


def report(lines: list[textscan.Line], entries: dict[str, Entry]) -> None:
    """How many of the game's lines have English, per place."""
    for place in textscan.SOURCES:
        here = [line for line in lines if line.source == place and line.kind == "japanese"]
        distinct = {line.jp for line in here}
        done = {jp for jp in distinct if jp in entries and entries[jp].english()}
        print(f"  {place}: {len(done):,} of {len(distinct):,} Japanese lines have English")


if __name__ == "__main__":
    sys.exit(main())
