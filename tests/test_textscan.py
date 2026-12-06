import hashlib
import struct
from pathlib import Path
from types import SimpleNamespace

from Crypto.Cipher import AES

from ap_modding import english, textscan
from ap_modding.installation import GameInstall
from ap_modding.mmap_container import AES_IV, AES_KEY, xor_mmap_in_place
from ap_modding.textscan import Line


def _text_pack(texts: list[str]) -> bytes:
    """A real-format text pack: a VStringPool of `texts` in the game's MMap container."""
    key = bytes(range(256)) * 16
    wrapped = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(key + bytes([16]) * 16)
    header = struct.pack("<II", 1, len(wrapped)) + wrapped
    base, n = len(header), len(texts)
    records = [struct.pack("<I", len(t.encode())) + t.encode() for t in texts]
    b_start = base + 24
    data_start = b_start + 20 + 4 * n
    offsets, at = [], data_start
    for record in records:
        offsets.append(at)
        at += len(record)
    section_a = struct.pack("<6i", 24, base, base + 24, base + 24, 0, n)
    b_total = 20 + 4 * n + sum(len(r) for r in records)
    section_b = struct.pack("<5i", b_total, b_start, b_start + 20, data_start, n)
    body = section_a + section_b + struct.pack(f"<{n}i", *offsets) + b"".join(records)
    data = bytearray(header + body)
    xor_mmap_in_place(data, base, key)
    return bytes(data)


def test_a_line_is_keyed_by_the_sha256_of_its_exact_text():
    line = Line("game", "7", "テキスト\n<color=#fff>{0}</color>")
    assert line.sha256 == hashlib.sha256(line.jp.encode("utf-8")).hexdigest()
    assert textscan.text_hash("a") != textscan.text_hash("a ")  # spaces are part of a line


def test_pool_strings_are_read_exactly_from_the_games_text_pack(tmp_path: Path, monkeypatch):
    install = GameInstall(tmp_path / "game")
    install.manifest_dir("raw-base").mkdir(parents=True)
    install.bundle_dir("raw-base").mkdir(parents=True)
    (install.manifest_dir("raw-base") / "0release_raw_base_package_1.bytes").write_bytes(b"1")
    texts = ["", "ログイン", "行商ラビン\n次の行", "<color=#bd5576>20</color>個", "hit5"]
    (install.bundle_dir("raw-base") / "textpack.r").write_bytes(_text_pack(texts))
    catalog = SimpleNamespace(pack_names=lambda: ["textpack"])
    monkeypatch.setattr(english, "Manifest", SimpleNamespace(load=lambda path: catalog))
    monkeypatch.setattr(english, "POOL_MIN_BYTES", 0)
    (tmp_path / "english").mkdir()
    assert textscan.pool_strings(install, tmp_path / "english") == texts


def test_game_lines_list_each_japanese_string_once_at_its_first_position():
    strings = ["", "Retry", "ログイン", "炎刃", "ログイン", "12345", "Assets/a.png"]
    found = textscan.game_lines(strings)
    assert [(line.key, line.jp) for line in found] == [("2", "ログイン"), ("3", "炎刃")]


def test_kanji_only_lines_are_japanese_unless_their_characters_say_chinese():
    # the game's Japanese lines (with kana) tell which kanji Japanese text uses
    japanese = ["炎の刃で攻撃する", "破れた勢い", "攻撃を受けた"]
    kanji = textscan.japanese_kanji(japanese)
    assert textscan.kind_of("炎刃", kanji) == "japanese"  # kanji the Japanese lines use
    assert textscan.kind_of("勇往邁進Ⅰ", kanji) == "japanese"  # rare, but Japanese characters
    assert textscan.kind_of("剧情", kanji) == "chinese"  # simplified forms (not JIS X 0213)
    assert textscan.kind_of("攻击", kanji) == "chinese"
    assert textscan.kind_of("普攻4 hit5", kanji) == "chinese"  # a developer label
    assert textscan.kind_of("【実装対象外】風", kanji) == "chinese"  # a developer placeholder
    assert textscan.kind_of("ログイン", kanji) == "japanese"  # kana: always Japanese


def test_menu_lines_are_the_tables_values_with_japanese():
    entries = [
        {"key": "btn_ok", "value": "確定"},
        {"key": "btn_hp", "value": "HP"},
        {"key": "n", "value": None},
        {"key": "fmt", "value": "{0}個"},
    ]
    found = textscan.menu_lines(entries)
    assert [(line.source, line.key, line.jp) for line in found] == [
        ("menu", "btn_ok", "確定"),
        ("menu", "fmt", "{0}個"),
    ]


def test_startup_csv_lines_keep_quoted_text_exactly():
    text = (
        "﻿key,chs,cht,en,jp,kr\n"
        "alert_title,提醒,提醒,Alert,警告,경고\r\n"
        'size,a,b,"{0}, {1}","{0}Gの基礎リソース,\n2行目",x\n'
        "empty,a,b,c,,d\n"
        "short,a\n"
    )
    found = textscan.csv_lines(text, "builtInLangString")
    assert [(line.key, line.jp) for line in found] == [
        ("builtInLangString/alert_title", "警告"),
        ("builtInLangString/size", "{0}Gの基礎リソース,\n2行目"),
    ]


def test_a_csv_without_a_jp_column_gives_nothing():
    assert textscan.csv_lines("key,en\na,b\n", "t") == []
    assert textscan.csv_lines("", "t") == []


def test_sdk_lines_are_key_value_lines_without_comments():
    text = (
        "﻿\n///初始化\n"
        "Init_Initialization_failed=初期化に失敗しました。再度お試しください\n"
        "//联系客服\n"
        "login_last=前回のログイン {0}分前\r\n"
        "login_account_recovery=계정 찾기\n"
        "pay_note=お支払い=確定\n"
        "no separator line\n"
    )
    found = textscan.sdk_lines(text)
    assert [(line.key, line.jp) for line in found] == [
        ("Init_Initialization_failed", "初期化に失敗しました。再度お試しください"),
        ("login_last", "前回のログイン {0}分前"),
        ("pay_note", "お支払い=確定"),
    ]


def test_coverage_counts_lines_as_file_mode_translates_them(tmp_path: Path):
    from ap_modding import translation_db
    from ap_modding.translation_db import Entry

    entries = [
        Entry("攻撃力が20上昇", "ATK +20"),
        Entry("確定", "OK"),
        Entry("剧情", "", "skip"),
    ]
    translation_db.write(tmp_path, entries, "2026.12.05.1", "")
    db = translation_db.load(tmp_path, tmp_path / "none")
    lines = [
        Line("game", "1", "攻撃力が35上昇"),  # other numbers: file mode reuses the line
        Line("game", "2", "新しい台詞"),
        Line("game", "3", "新しい台詞"),  # the same text again
        Line("game", "4", "剧情", "chinese"),  # skipped: a label without English
        Line("game", "5", "开发", "chinese"),
        Line("menu", "k", "確定"),
        Line("menu", "m", "未訳"),
    ]
    counts, missing, labels = textscan.coverage(lines, db)
    assert counts["game"] == {"japanese": 2, "translated": 1, "chinese": 2}
    assert counts["menu"] == {"japanese": 2, "translated": 1, "chinese": 0}
    assert [line.jp for line in missing] == ["新しい台詞", "未訳"]
    assert [line.jp for line in labels] == ["剧情", "开发"]


def test_lines_written_and_read_back_are_the_same(tmp_path: Path):
    lines = [
        Line("game", "1", "行商ラビン\n次の行"),
        Line("menu", "k", "確定"),
        Line("game", "9", "剧情", "chinese"),
    ]
    path = tmp_path / "lines.jsonl"
    textscan.write_lines(lines, path)
    assert list(textscan.read_lines(path)) == lines
    first = path.read_text(encoding="utf-8").splitlines()[0]
    assert textscan.text_hash("行商ラビン\n次の行") in first
