import gzip
import json
from pathlib import Path

import pytest

from ap_modding import translation_db
from ap_modding.translation_db import DatabaseError, Entry


def _write(folder: Path, entries, version="2026.12.06.1"):
    return translation_db.write(folder, entries, version, "3330236")


def test_entries_are_written_sorted_and_read_back_exactly(tmp_path: Path):
    entries = [
        Entry("閉じる", "Close", "reviewed", "acedus", ["menu", "game"], {"menu/k1": "Off"}),
        Entry("行商ラビン\n次の行 ", "Rabin\nNext line ", "machine", "claude-opus-5-5"),
        Entry("剧情", "", "skip"),
    ]
    manifest = _write(tmp_path, entries)
    data = (tmp_path / "english.jsonl").read_bytes()
    assert data.count(b"\n") == 3  # one line per entry, even with U+2028 in the text
    assert [json.loads(line)["jp"] for line in data.splitlines()] == sorted(e.jp for e in entries)
    assert json.loads(data.splitlines()[-1])["where"] == ["game", "menu"]  # fixed order
    read = translation_db.parse(data)
    assert {jp: e.to_dict() for jp, e in read.items()} == {e.jp: e.to_dict() for e in entries}
    assert read["閉じる"].where == ["game", "menu"]
    assert manifest["entries"] == 3 and manifest["size"] == len(data)
    assert manifest["sha256"] == translation_db.sha256(data)
    assert manifest["status"] == {"reviewed": 1, "machine": 1, "skip": 1}


def test_english_for_one_place_and_skipped_lines():
    entry = Entry("閉じる", "Close", keys={"menu/k1": "Off"})
    assert entry.english() == "Close" and entry.english("menu/k2") == "Close"
    assert entry.english("menu/k1") == "Off"
    assert Entry("剧情", "Story", "skip").english() is None
    assert Entry("確定", "").english() is None


@pytest.mark.parametrize(
    "line",
    [
        "not json",
        '{"en": "no Japanese"}',
        '{"jp": "確定", "en": "OK", "status": "great"}',
        '{"jp": "確定", "en": "OK", "keys": {"menu/a": 1}}',
        '{"jp": "確定", "en": "OK"}\n{"jp": "確定", "en": "Confirm"}',
    ],
)
def test_an_unreadable_file_is_refused(line: str):
    with pytest.raises(DatabaseError):
        translation_db.parse(line.encode())


def test_the_newest_complete_copy_is_used(tmp_path: Path):
    program, downloaded = tmp_path / "program", tmp_path / "downloaded"
    assert translation_db.current(program, downloaded) is None
    _write(program, [Entry("確定", "OK")], "2026.12.6.2")
    _write(downloaded, [Entry("確定", "Confirm")], "2026.12.06.10")
    assert translation_db.current(program, downloaded).folder == downloaded  # 10 > 2
    _write(downloaded, [Entry("確定", "Confirm")], "2026.12.06.2")
    assert translation_db.current(program, downloaded).source == "program"  # same: shipped
    (program / "english.jsonl").write_bytes(b"cut off")
    assert translation_db.current(program, downloaded).folder == downloaded


def test_local_lines_fill_gaps_and_the_database_wins(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")])
    workspace.mkdir()
    before = translation_db.fingerprint(program, workspace)
    local = translation_db.dump([Entry("確定", "Yes"), Entry("新しい", "New", "machine")])
    translation_db.local_path(workspace).write_bytes(local)
    db = translation_db.load(program, workspace)
    assert db.english("確定") == "OK" and db.english("新しい") == "New" and db.local == 1
    assert translation_db.fingerprint(program, workspace) != before
    translation_db.local_path(workspace).write_bytes(b"broken")
    logged = []
    db = translation_db.load(program, workspace, logged.append)
    assert len(db) == 1 and logged  # a broken local file is skipped, the database works


def _remote(entries, version):
    data = translation_db.dump(entries)
    manifest = translation_db.manifest_for(data, version, "3330236")
    files = {
        translation_db.RAW + "manifest.json": json.dumps(manifest).encode(),
        translation_db.RAW + "english.jsonl": data,
    }
    asked = []

    def get(url, limit):
        asked.append(url)
        body = files[url]
        assert len(body) <= limit
        return body

    return get, asked, files


def test_a_newer_version_on_github_is_downloaded_and_checked(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")], "2026.12.06.1")
    get, asked, _ = _remote([Entry("確定", "OK"), Entry("新規", "New")], "2026.12.07.1")
    result = translation_db.update(program, workspace, get, log=lambda text: None)
    assert result["updated"] and result["version"] == "2026.12.07.1"
    copy = translation_db.current(program, workspace)
    assert copy.source == "downloaded" and copy.manifest["entries"] == 2
    result = translation_db.update(program, workspace, get, log=lambda text: None)
    assert not result["updated"] and len(asked) == 3  # up to date: only the manifest asked


def test_a_download_that_does_not_match_its_manifest_changes_nothing(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")], "2026.12.06.1")
    get, _, files = _remote([Entry("確定", "OK"), Entry("新規", "New")], "2026.12.07.1")
    files[translation_db.RAW + "english.jsonl"] = files[translation_db.RAW + "english.jsonl"][:-3]
    with pytest.raises(DatabaseError, match="does not match"):
        translation_db.update(program, workspace, get, log=lambda text: None)
    assert not workspace.exists()
    assert translation_db.current(program, workspace).version == "2026.12.06.1"


def _remote_with_lore(tmp_path: Path, entries, version, base=translation_db.RAW):
    """A source's files: the database and a lore book, listed in its manifest."""
    folder = tmp_path / f"remote-{version}"
    (folder / "lore").mkdir(parents=True)
    (folder / "lore" / "story.md").write_text("# Story\n\nTerara joins.", encoding="utf-8")
    (folder / "lore" / "glossary.jsonl").write_text(
        '{"jp": "テララ", "en": "Terara", "type": "character", "about": "A Beastfolk girl"}\n',
        encoding="utf-8",
    )
    manifest = translation_db.write(folder, entries, version, "3330236")
    files = {
        base + "manifest.json": json.dumps(manifest).encode(),
        base + "english.jsonl": (folder / "english.jsonl").read_bytes(),
        base + "lore/story.md": (folder / "lore" / "story.md").read_bytes(),
        base + "lore/glossary.jsonl": (folder / "lore" / "glossary.jsonl").read_bytes(),
    }
    asked = []

    def get(url, limit):
        asked.append(url)
        body = files[url]
        assert len(body) <= limit
        return body

    return get, asked, files, manifest


def test_the_lore_book_is_listed_in_the_manifest_and_comes_with_the_database(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")], "2026.12.06.1")
    assert "lore" not in json.loads((program / "manifest.json").read_text(encoding="utf-8"))
    get, asked, files, manifest = _remote_with_lore(tmp_path, [Entry("確定", "OK")], "2026.12.07.1")
    assert set(manifest["lore"]) == {"story.md", "glossary.jsonl"}
    result = translation_db.update(program, workspace, get, log=lambda text: None)
    assert result["updated"] and "lore book" in result["message"]
    found = translation_db.lore_files(program, workspace)
    assert set(found) == {"story.md", "glossary.jsonl"}
    assert found["story.md"].read_text(encoding="utf-8").endswith("Terara joins.")
    assert translation_db.status(program, workspace)["lore"] == 2


def test_a_damaged_lore_book_download_changes_nothing(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")], "2026.12.06.1")
    get, _, files, _ = _remote_with_lore(tmp_path, [Entry("確定", "OK")], "2026.12.07.1")
    files[translation_db.RAW + "lore/story.md"] = b"# Story\n\nsomething else"
    with pytest.raises(DatabaseError, match="lore book"):
        translation_db.update(program, workspace, get, log=lambda text: None)
    assert translation_db.current(program, workspace).version == "2026.12.06.1"


def test_a_source_can_be_a_repository_or_an_https_folder():
    raw = "https://raw.githubusercontent.com/"
    assert translation_db.source_url("") == translation_db.RAW
    assert translation_db.source_url("ph1-st/ap-mod-launcher") == translation_db.RAW
    assert translation_db.source_url("someone/fork") == raw + "someone/fork/main/translation/"
    assert translation_db.source_url("someone/fork@dev") == raw + "someone/fork/dev/translation/"
    assert (
        translation_db.source_url("https://github.com/someone/fork/tree/next")
        == raw + "someone/fork/next/translation/"
    )
    assert translation_db.source_url("https://example.org/db") == "https://example.org/db/"
    for bad in ("http://example.org/db", "not a source", "ftp://x/y"):
        with pytest.raises(DatabaseError):
            translation_db.source_url(bad)


def test_a_database_from_another_source_is_used_even_with_a_lower_version(tmp_path: Path):
    program, workspace = tmp_path / "program", tmp_path / "workspace"
    _write(program, [Entry("確定", "OK")], "2026.12.06.5")
    fork = translation_db.source_url("someone/fork")
    get, _, _, _ = _remote_with_lore(tmp_path, [Entry("確定", "Confirm")], "2026.1.1.1", fork)
    result = translation_db.update(program, workspace, get, log=lambda text: None, source=fork)
    assert result["updated"] and translation_db.origin(workspace) == fork
    db = translation_db.load(program, workspace)
    assert db.version == "2026.1.1.1" and db.english("確定") == "Confirm"
    again = translation_db.update(program, workspace, get, log=lambda text: None, source=fork)
    assert not again["updated"]  # the same source: only a newer version is downloaded
    get, _, _, _ = _remote_with_lore(tmp_path, [Entry("確定", "OK!")], "2026.12.06.2")
    back = translation_db.update(program, workspace, get, log=lambda text: None)
    assert back["updated"]  # back to ph1st's: downloaded although older than the shipped one
    assert translation_db.origin(workspace) == translation_db.RAW
    assert translation_db.current(program, workspace).version == "2026.12.06.5"  # newest wins


def test_a_newer_schema_waits_for_a_newer_launcher(tmp_path: Path):
    def get(url, limit):
        return json.dumps({"schema": translation_db.SCHEMA + 1, "version": "2030.1.1.1"}).encode()

    result = translation_db.update(tmp_path / "p", tmp_path / "w", get, log=lambda text: None)
    assert not result["updated"] and "newer launcher" in result["message"]


def test_gzip_answers_are_unpacked(monkeypatch):
    body = gzip.compress(b'{"schema": 1}')

    class Response:
        headers = {"Content-Encoding": "gzip"}

        def read(self, n):
            return body[:n]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class Opener:
        def open(self, request, timeout):
            assert request.get_header("Accept-encoding") == "gzip"
            return Response()

    monkeypatch.setattr(translation_db.urllib.request, "build_opener", lambda *a: Opener())
    assert translation_db.fetch("https://example.invalid/m.json", 100) == b'{"schema": 1}'
    with pytest.raises(DatabaseError, match="larger"):
        translation_db.fetch("https://example.invalid/m.json", 5)
    with pytest.raises(DatabaseError, match="HTTPS"):
        translation_db.fetch("http://example.invalid/m.json", 100)
