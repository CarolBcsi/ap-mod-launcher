"""Make a new version of the translation database (translation/) from new lines.

    uv run --no-sync python tools/merge_translation.py LINES.jsonl [LINES2.jsonl ...]
        --version 2026.12.20.1 [--game 3400000] [--replace] [--db translation]
        [--lore LORE.jsonl ...]

LINES are files in the database's own format (english.jsonl), e.g. a PC's
workspace/translation/local.jsonl after "Translate missing lines". A line whose Japanese
the database does not have yet is added. A line it has is kept unless --replace is given
(then the new English replaces it, e.g. after a review). Lines with status "skip" are
added too, so the scan stops listing them.

LORE are that PC's workspace/translation/lore-local.jsonl: what its translator read into
the lore book before translating (translators.read_new). Each reading's new names go into
lore/glossary.jsonl, its scenes into lore/scenes.jsonl and, under a dated heading, into
lore/story.md, and its Markdown on characters and the world into lore/characters.md and
lore/world.md. Then english.jsonl and manifest.json (which lists the lore book's files) are
written with the new version; commit and push translation/ to main to publish.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from ap_modding import translation_db  # noqa: E402


def merge(
    entries: dict[str, translation_db.Entry],
    new: dict[str, translation_db.Entry],
    replace: bool,
) -> tuple[int, int]:
    """Add (and with `replace`, update) lines; returns (added, replaced)."""
    added = replaced = 0
    for jp, entry in new.items():
        old = entries.get(jp)
        if old is None:
            entries[jp] = entry
            added += 1
        elif replace and (old.en, old.status, old.keys) != (entry.en, entry.status, entry.keys):
            entry.where = sorted(set(old.where) | set(entry.where))
            entries[jp] = entry
            replaced += 1
    return added, replaced


def fold_lore(folder: Path, updates: list[dict]) -> dict:
    """Add readings (lore-local.jsonl rows) to the lore book in `folder`/lore; a name the
    glossary has keeps its English. Returns the counts."""
    lore = Path(folder) / translation_db.LORE_DIR
    lore.mkdir(parents=True, exist_ok=True)
    glossary_path = lore / "glossary.jsonl"
    glossary = {}
    if glossary_path.exists():
        for row in glossary_path.read_text(encoding="utf-8").split("\n"):
            if row.strip():
                entry = json.loads(row)
                glossary[entry["jp"]] = entry
    names = scenes = 0
    story, characters, world = [], [], []
    with (lore / "scenes.jsonl").open("a", encoding="utf-8", newline="\n") as fh:
        for update in updates:
            for n in update.get("names", []):
                if n.get("jp") and n.get("en") and n["jp"] not in glossary:
                    glossary[n["jp"]] = {k: n.get(k, "") for k in ("jp", "en", "type", "about")}
                    names += 1
            for s in update.get("scenes", []):
                fh.write(
                    json.dumps(
                        {"kind": "added", "title": s["title"], "summary": s["summary"]},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                story.append(f"- **{s['title']}**: {s['summary']}")
                scenes += 1
            characters += [update["characters"]] if update.get("characters") else []
            world += [update["world"]] if update.get("world") else []
    with glossary_path.open("w", encoding="utf-8", newline="\n") as fh:
        for entry in sorted(glossary.values(), key=lambda e: e["jp"]):
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    day = max((u.get("made", "") for u in updates), default="")
    for name, parts in (("story.md", story), ("characters.md", characters), ("world.md", world)):
        if parts:
            path = lore / name
            text = path.read_text(encoding="utf-8").rstrip() if path.exists() else ""
            text += f"\n\n## Added {day}\n\n" + "\n\n".join(parts) + "\n"
            path.write_text(text.lstrip(), encoding="utf-8", newline="\n")
    return {"names": names, "scenes": scenes}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("lines", nargs="+", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--game", default=None, help="the game content (default: unchanged)")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--db", type=Path, default=REPO / "translation")
    parser.add_argument("--lore", type=Path, action="append", default=[])
    args = parser.parse_args()
    copy = translation_db.read_copy(args.db, "program")
    if copy is None:
        raise SystemExit(f"No complete translation in {args.db}")
    if translation_db.version_key(args.version) <= copy.key:
        raise SystemExit(f"--version must be higher than {copy.version}")
    entries = translation_db.parse(copy.data.read_bytes())
    for path in args.lines:
        added, replaced = merge(entries, translation_db.parse(path.read_bytes()), args.replace)
        print(f"{path}: {added:,} lines added, {replaced:,} replaced")
    for path in args.lore:
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x.strip()]
        counts = fold_lore(args.db, rows)
        print(f"{path}: {counts['names']:,} names and {counts['scenes']:,} scenes added")
    manifest = translation_db.write(
        args.db, entries.values(), args.version, args.game or copy.manifest.get("game", "")
    )
    print(f"Translation {manifest['version']}: {manifest['entries']:,} lines {manifest['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
