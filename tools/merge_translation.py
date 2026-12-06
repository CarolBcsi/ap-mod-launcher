"""Make a new version of the translation database (translation/) from new lines.

    uv run --no-sync python tools/merge_translation.py LINES.jsonl [LINES2.jsonl ...]
        --version 2026.12.20.1 [--game 3400000] [--replace] [--db translation]

LINES are files in the database's own format (english.jsonl), e.g. a PC's
workspace/translation/local.jsonl after "Translate missing lines". A line whose Japanese
the database does not have yet is added. A line it has is kept unless --replace is given
(then the new English replaces it, e.g. after a review). Lines with status "skip" are
added too, so the scan stops listing them. Then english.jsonl and manifest.json are
written with the new version; commit and push them to main to publish.
"""

from __future__ import annotations

import argparse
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("lines", nargs="+", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--game", default=None, help="the game content (default: unchanged)")
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--db", type=Path, default=REPO / "translation")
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
    manifest = translation_db.write(
        args.db, entries.values(), args.version, args.game or copy.manifest.get("game", "")
    )
    print(f"Translation {manifest['version']}: {manifest['entries']:,} lines {manifest['status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
