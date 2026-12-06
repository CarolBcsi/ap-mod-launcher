import importlib.util
import json
from pathlib import Path

from ap_modding import translation_db
from ap_modding.translation_db import Entry

_spec = importlib.util.spec_from_file_location(
    "merge_translation", Path(__file__).resolve().parents[1] / "tools" / "merge_translation.py"
)
merge_translation = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(merge_translation)


def test_readings_from_a_pc_are_folded_into_the_lore_book(tmp_path: Path):
    db = tmp_path / "translation"
    (db / "lore").mkdir(parents=True)
    (db / "lore" / "story.md").write_text("# Story\n\nThe start.\n", encoding="utf-8")
    (db / "lore" / "glossary.jsonl").write_text(
        '{"jp": "テララ", "en": "Terara", "type": "character", "about": "A girl"}\n',
        encoding="utf-8",
    )
    reading = {
        "made": "2026-12-20",
        "lines": ["0123456789abcdef"],
        "names": [
            {"jp": "テララ", "en": "Terrara", "type": "character", "about": "other spelling"},
            {"jp": "ガルド", "en": "Gard", "type": "character", "about": "A smith"},
        ],
        "scenes": [{"title": "The smith", "summary": "Gard meets Terara."}],
        "characters": "### Gard (ガルド)\n\nA smith in Fleece.",
        "world": "",
    }
    counts = merge_translation.fold_lore(db, [reading])
    assert counts == {"names": 1, "scenes": 1}
    glossary = [
        json.loads(x)
        for x in (db / "lore" / "glossary.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [(g["jp"], g["en"]) for g in glossary] == [("ガルド", "Gard"), ("テララ", "Terara")]
    story = (db / "lore" / "story.md").read_text(encoding="utf-8")
    assert story.startswith("# Story") and "## Added 2026-12-20" in story
    assert "- **The smith**: Gard meets Terara." in story
    assert "### Gard (ガルド)" in (db / "lore" / "characters.md").read_text(encoding="utf-8")
    assert not (db / "lore" / "world.md").exists()
    scene = json.loads((db / "lore" / "scenes.jsonl").read_text(encoding="utf-8"))
    assert scene == {"kind": "added", "title": "The smith", "summary": "Gard meets Terara."}
    manifest = translation_db.write(db, [Entry("確定", "OK")], "2026.12.20.1", "")
    assert set(manifest["lore"]) == {"story.md", "glossary.jsonl", "characters.md", "scenes.jsonl"}
