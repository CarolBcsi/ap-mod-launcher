import json
import sys
from pathlib import Path

import pytest

from ap_modding import translation_db, translators
from ap_modding.textscan import Line
from ap_modding.translation_db import Entry
from ap_modding.translators import TranslatorError

windows = pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows only")


@windows
def test_keys_are_stored_encrypted_per_translator_and_never_shown(tmp_path: Path):
    public = translators.save_settings(
        "claude", "claude-opus-5-5", "", "sk-test-1", workspace=tmp_path
    )
    assert public["has_key"] and "keys" not in public
    stored = (tmp_path / translators.SETTINGS_FILE).read_text(encoding="utf-8")
    assert "sk-test-1" not in stored  # DPAPI-encrypted
    assert translators._key(translators.load_settings(tmp_path)) == "sk-test-1"
    translators.save_settings("claude", "claude-opus-5-5", "", "", workspace=tmp_path)
    assert translators.public(tmp_path)["has_key"]  # an empty key keeps the stored one
    translators.save_settings("deepl", "", "", "abc:fx", workspace=tmp_path)
    translators.save_settings("claude", "", "", "", workspace=tmp_path)
    assert translators._key(translators.load_settings(tmp_path)) == "sk-test-1"  # each its own
    translators.save_settings("claude", "", "", "", clear_key=True, workspace=tmp_path)
    assert not translators.public(tmp_path)["has_key"]


def test_unknown_translators_and_bad_addresses_are_refused(tmp_path: Path):
    with pytest.raises(TranslatorError):
        translators.save_settings("babelfish", workspace=tmp_path)
    with pytest.raises(TranslatorError, match="https://"):
        translators.save_settings("openai", "qwen3", "localhost:11434", workspace=tmp_path)


def test_english_lines_are_checked_before_they_are_kept():
    jp = "<color=#ef903d>{0}</color>個の<ruby=きずな>星絆</ruby>"
    assert translators.problems(jp, "<color=#ef903d>{0}</color> <ruby=Bond>Star Links</ruby>") == []
    assert "placeholders" in translators.problems(jp, "<color=#ef903d></color> Star Links")
    assert "tags" in translators.problems(jp, "{0} <ruby=Bond>Star Links</ruby>")
    assert "Japanese left" in translators.problems(
        jp, "<color=#ef903d>{0}</color> <ruby=きずな>Star</ruby>"
    )


def test_masking_keeps_tags_placeholders_and_breaks_and_lifts_out_furigana():
    jp = "<ruby=くそっ>クーカ</ruby>！{playerName}、\n<color=#fff>急いで</color>"
    masked, parts, furigana = translators.mask(jp)
    assert furigana == ["くそっ"] and "<" not in masked and "{" not in masked and "\n" not in masked
    english = (
        masked.replace("クーカ", "Kuka")
        .replace("！", "! ")
        .replace("、", ", ")
        .replace("急いで", "Hurry")
    )
    assert translators.unmask(english, parts, ["Damn"]) == (
        "<ruby=Damn>Kuka</ruby>! {playerName}, \n<color=#fff>Hurry</color>"
    )


def _workspace(tmp_path: Path, provider: str, **settings) -> Path:
    (tmp_path / translators.SETTINGS_FILE).write_text(
        json.dumps({"provider": provider, "keys": {}, **settings}), encoding="utf-8"
    )
    lines = [
        {
            "source": "game",
            "key": "1",
            "jp": "テララ、待って！",
            "kind": "japanese",
            "before": [["行くぞ！", "Let's go!"]],
            "after": [],
        },
        {
            "source": "game",
            "key": "2",
            "jp": "普攻12%",
            "kind": "japanese",
            "before": [],
            "after": [],
        },
        {
            "source": "game",
            "key": "3",
            "jp": "{0}個",
            "kind": "japanese",
            "before": [],
            "after": [],
        },
    ]
    (tmp_path / translators.MISSING_FILE).write_text(
        "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8"
    )
    return tmp_path


def _program_with_lore(tmp_path: Path) -> Path:
    """A shipped database whose lore book knows Lumi but not Terara."""
    program = tmp_path / "program"
    (program / "lore").mkdir(parents=True)
    (program / "lore" / "style.md").write_text("# Style guide\n\nKeep it short.", encoding="utf-8")
    (program / "lore" / "characters.md").write_text(
        "# Characters\n\n## Lumi (ルミィ)\n\nA Kibo who follows the Starborn.\n\n"
        "## Terara (テララ)\n\nA Beastfolk girl; says にゃ.",
        encoding="utf-8",
    )
    (program / "lore" / "glossary.jsonl").write_text(
        '{"jp": "ルミィ", "en": "Lumi", "type": "character", "about": "A Kibo"}\n',
        encoding="utf-8",
    )
    translation_db.write(program, [Entry("行くぞ！", "Let's go!")], "2026.12.06.1", "")
    return program


def _claude_answer(payload: dict, usage=None) -> dict:
    return {
        "stop_reason": "end_turn",
        "content": [
            {"type": "thinking", "thinking": "..."},
            {"type": "text", "text": json.dumps(payload, ensure_ascii=False)},
        ],
        "usage": usage or {"input_tokens": 1000, "output_tokens": 500},
    }


READING = {
    "names": [
        {"jp": "テララ", "en": "Terara", "type": "character", "about": "A Beastfolk girl"},
        {"jp": "ガルド", "en": "Gard", "type": "character", "about": "not in the lines"},
    ],
    "scenes": [{"title": "Wait for me", "summary": "Someone calls after Terara."}],
    "characters": "",
    "world": "",
}


def test_claude_requests_use_the_documented_http_api_and_answers_are_checked(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path, "claude", model="claude-opus-5-5")
    monkeypatch.setattr(translators, "_key", lambda data: "sk-test")
    program = _program_with_lore(tmp_path)
    sent = []

    def post(url, body, headers):
        sent.append((url, body, headers))
        if any(b["text"] == translators.READ_RULES for b in body["system"]):
            return _claude_answer(READING)
        answer = {
            "lines": [
                {"n": 1, "en": "Terara, wait!", "skip": False},
                {"n": 2, "en": "", "skip": True},
                {"n": 3, "en": "pieces", "skip": False},
            ]
        }  # lost its {0}
        return _claude_answer(answer)

    result = translators.translate_missing(workspace, lambda text: None, post, program)
    assert len(sent) == 2  # the new lines are read into the lore book first, then translated
    url, body, headers = sent[1]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["anthropic-version"] == "2026-10-21" and headers["x-api-key"] == "sk-test"
    assert body["model"] == "claude-opus-5-5" and "temperature" not in body
    assert body["output_config"]["format"]["type"] == "json_schema"
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}  # the lore book, first
    assert "## Terara (テララ)" in body["system"][0]["text"]
    assert body["system"][1]["text"] == translators.RULES
    assert "Wait for me: Someone calls after Terara." in body["system"][2]["text"]  # just read
    assert "cache_control" not in body["system"][2]
    content = body["messages"][0]["content"]
    assert "Let's go!" in content  # the lines around it
    assert "テララ = Terara (A Beastfolk girl)" in content  # a name the reading found
    assert result == {"translated": 1, "skipped": 1, "failed": 1, "usd": 0.03, "names": 1}
    local = translation_db.parse(translation_db.local_path(workspace).read_bytes())
    assert (
        local["テララ、待って！"].en == "Terara, wait!"
        and local["テララ、待って！"].status == "machine"
    )
    assert local["普攻12%"].status == "skip" and "{0}個" not in local
    (update,) = translators.local_updates(workspace)
    assert [n["jp"] for n in update["names"]] == ["テララ"]  # Gard is not in the lines
    assert update["version"] == "2026.12.06.1" and len(update["lines"]) == 3


def test_lines_read_before_are_not_read_again(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path, "claude")
    monkeypatch.setattr(translators, "_key", lambda data: "sk-test")
    program = _program_with_lore(tmp_path)
    reads = []

    def post(url, body, headers):
        if any(b["text"] == translators.READ_RULES for b in body["system"]):
            reads.append(body)
            return _claude_answer(READING)
        return _claude_answer({"lines": [{"n": n, "en": "", "skip": True} for n in (1, 2, 3)]})

    translators.translate_missing(workspace, lambda text: None, post, program)
    translators.translate_missing(workspace, lambda text: None, post, program)
    assert len(reads) == 1 and len(translators.local_updates(workspace)) == 1


def test_what_this_pc_added_drops_out_once_the_database_has_the_lines(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path, "claude")
    monkeypatch.setattr(translators, "_key", lambda data: "sk-test")
    program = _program_with_lore(tmp_path)

    def post(url, body, headers):
        if any(b["text"] == translators.READ_RULES for b in body["system"]):
            return _claude_answer(READING)
        return _claude_answer({"lines": [{"n": n, "en": "", "skip": True} for n in (1, 2, 3)]})

    translators.translate_missing(workspace, lambda text: None, post, program)
    lore = translators.load_lore(program, workspace)
    assert lore.added and lore.names["テララ"].startswith("Terara")
    entries = [Entry(x, "", "skip") for x in ("テララ、待って！", "普攻12%", "{0}個")]
    translation_db.write(program, entries, "2026.12.07.1", "")  # the maintainer merged them
    lore = translators.load_lore(program, workspace)
    assert not lore.added and "テララ" not in lore.names


def test_a_model_on_this_pc_gets_the_parts_of_the_lore_book_its_lines_need(tmp_path):
    workspace = _workspace(tmp_path, "openai", model="qwen3", url="http://localhost:11434/v1")
    program = _program_with_lore(tmp_path)
    sent = []

    def post(url, body, headers):
        sent.append(body["messages"][0]["content"])
        if translators.READ_RULES in body["messages"][0]["content"]:
            return {"choices": [{"message": {"content": json.dumps(READING)}}]}
        lines = [{"n": n, "en": "", "skip": True} for n in (1, 2, 3)]
        return {"choices": [{"message": {"content": json.dumps({"lines": lines})}}]}

    translators.translate_missing(workspace, lambda text: None, post, program)
    system = sent[-1]
    assert "## Terara (テララ)" in system and "## Lumi (ルミィ)" not in system  # only its lines'
    assert "Keep it short." in system and len(system) < translators.COMPACT + 2000
    assert translators.is_local({"provider": "openai", "url": "http://192.168.1.5:1234/v1"})
    assert not translators.is_local({"provider": "openai", "url": "https://api.openai.com/v1"})


def test_openai_style_servers_need_no_key_and_may_lack_json_mode(tmp_path):
    workspace = _workspace(tmp_path, "openai", model="qwen3", url="http://localhost:11434/v1/")
    sent = []

    def post(url, body, headers):
        sent.append((url, dict(body), headers))
        if "response_format" in body:
            raise TranslatorError("The translator answered 400: unknown field response_format")
        text = (
            'Sure! {"lines": [{"n": 1, "en": "Terara, wait!", "skip": false}, '
            '{"n": 2, "en": "", "skip": true}, {"n": 3, "en": "{0} pcs", "skip": false}]}'
        )
        return {"choices": [{"message": {"content": text}}]}

    result = translators.translate_missing(workspace, lambda text: None, post, tmp_path / "none")
    assert sent[0][0] == "http://localhost:11434/v1/chat/completions"
    assert "authorization" not in sent[0][2] and "response_format" not in sent[1][1]
    assert result["translated"] == 2 and result["skipped"] == 1


def test_deepl_gets_masked_text_and_its_free_api_for_free_keys(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path, "deepl")
    monkeypatch.setattr(translators, "_key", lambda data: "abc:fx")
    sent = []

    def post(url, body, headers):
        sent.append((url, body, headers))
        out = []
        for text in body["text"]:
            assert "{0}" not in text
            out.append(
                {
                    "text": text.replace("テララ、待って！", "Terara, wait!")
                    .replace("普攻12%", "Normal attack 12%")
                    .replace("個", " pcs")
                }
            )
        return {"translations": out}

    result = translators.translate_missing(workspace, lambda text: None, post, tmp_path / "none")
    url, body, headers = sent[0]
    assert url == "https://api-free.deepl.com/v2/translate"
    assert headers["authorization"] == "DeepL-Auth-Key abc:fx" and body["tag_handling"] == "xml"
    assert body["text"][2] == '<m i="0"/>個'
    local = translation_db.parse(translation_db.local_path(workspace).read_bytes())
    assert local["{0}個"].en == "{0} pcs" and result["translated"] == 3


def test_google_answers_are_unescaped_and_placeholders_restored(tmp_path, monkeypatch):
    workspace = _workspace(tmp_path, "google")
    monkeypatch.setattr(translators, "_key", lambda data: "g-key")

    def post(url, body, headers):
        assert url.endswith("/language/translate/v2?key=g-key") and body["format"] == "html"
        out = []
        for text in body["q"]:
            t = text.replace("テララ、待って！", "Terara, wait! It&#39;s me").replace(
                "普攻12%", "x"
            )
            t = t.replace(
                '<span translate="no" data-i="0"></span>個',
                '<span data-i="0" translate="no"></span> pcs',
            )
            out.append({"translatedText": t})
        return {"data": {"translations": out}}

    translators.translate_missing(workspace, lambda text: None, post, tmp_path / "none")
    local = translation_db.parse(translation_db.local_path(workspace).read_bytes())
    assert (
        local["テララ、待って！"].en == "Terara, wait! It's me" and local["{0}個"].en == "{0} pcs"
    )


def test_a_scan_keeps_the_lines_around_each_missing_line(tmp_path: Path):
    translation_db.write(tmp_path / "db", [Entry("行くぞ！", "Let's go!")], "2026.12.06.1", "")
    db = translation_db.load(tmp_path / "db", tmp_path / "none")
    lines = [
        Line("game", "1", "行くぞ！"),
        Line("game", "2", "テララ、待って！"),
        Line("game", "3", "はい"),
        Line("menu", "k", "確定"),
    ]
    missing = [lines[1], lines[3]]
    path = tmp_path / translators.MISSING_FILE
    translators.write_missing(lines, missing, db, path)
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["before"] == [["行くぞ！", "Let's go!"]] and rows[0]["after"] == [["はい", ""]]
    assert rows[1]["before"] == [] and rows[1]["source"] == "menu"


def test_nothing_runs_without_a_translator_or_a_scan(tmp_path: Path):
    with pytest.raises(TranslatorError, match="Scan"):
        translators.estimate(tmp_path)
    workspace = _workspace(tmp_path, "")
    with pytest.raises(TranslatorError, match="Choose a translator"):
        translators.translate_missing(workspace, log=lambda text: None, post=None)


def test_requests_carry_the_databases_names_for_their_lines(tmp_path: Path, monkeypatch):
    workspace = _workspace(tmp_path, "claude")
    monkeypatch.setattr(translators, "_key", lambda data: "sk-test")
    program = tmp_path / "program"
    names = [Entry("テララ", "Terara"), Entry("星絆", "Star Link"), Entry("確定ボタン", "OK")]
    translation_db.write(program, names, "2026.12.06.1", "")
    sent = []

    def post(url, body, headers):
        sent.append(body["messages"][0]["content"])
        lines = [{"n": n, "en": "x", "skip": True} for n in (1, 2, 3)]
        return {
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": json.dumps({"lines": lines})}],
            "usage": {},
        }

    translators.translate_missing(workspace, lambda text: None, post, program)
    assert "テララ = Terara" in sent[-1] and "星絆" not in sent[-1]  # only names these lines use
