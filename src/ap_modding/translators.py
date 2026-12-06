"""Translators for the lines the translation database does not have (Settings > Translation >
Translate missing lines; later the in-game mode's live translation, docs/TRANSLATION_PLAN.md).

The player picks one:
- "claude": Claude through the Anthropic API (a key);
- "openai": ChatGPT, or any server that speaks the OpenAI chat API, such as a local model in
  Ollama (http://localhost:11434/v1), LM Studio (http://localhost:1234/v1) or llama.cpp; a
  key only where the server wants one;
- "deepl": DeepL (a key; free keys end in ":fx");
- "google": Google Cloud Translation (a key).

Claude and OpenAI-style models work the way the database was made: they first read the new
lines into the lore book that comes with the database (translation_db: lore/), adding the
names, story, characters and world they bring (kept in workspace/translation/
lore-local.jsonl until the database has those lines), then translate every line with the
lines around it in the game's text (and their English), the lore book and the names its
lines use, and answer in JSON; they leave the developers' labels out ("skip"). A model on
this PC or network gets only the parts of the lore book its lines need. DeepL and Google
translate line by line; tags, placeholders and line breaks are masked so they cannot be
changed, and furigana are translated on their own. Every English line is checked before it
is kept (english.fits, tags, no Japanese left); the results go to
workspace/translation/local.jsonl, where they fill the database's gaps.

The settings are in workspace/translation/translator.json. Keys are encrypted with Windows
DPAPI (only this Windows user can read them) and decrypted only in memory for a request.
The launcher's own Python cannot get new packages through a self-update, so the requests
use the standard library (Anthropic's HTTP API as documented, version 2026-10-21).
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from ap_modding import english, translation_db

SETTINGS_FILE = "translator.json"
MISSING_FILE = "missing.jsonl"
LORE_LOCAL = "lore-local.jsonl"  # what this PC read into the lore book
ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"
PROVIDERS = {
    "claude": {
        "label": "Claude (Anthropic API)",
        "model": "claude-opus-5-5",
        "url": "",
        "key": "required",
    },
    "openai": {
        "label": "ChatGPT or a local model (OpenAI API)",
        "model": "",
        "url": "https://api.openai.com/v1",
        "key": "optional",
    },
    "deepl": {"label": "DeepL", "model": "", "url": "", "key": "required"},
    "google": {
        "label": "Google Translate (Cloud Translation API)",
        "model": "",
        "url": "",
        "key": "required",
    },
}
LLM_LINES = 60  # lines per request to a language model
LOCAL_LINES = 20  # lines per request to a model on this PC or network
READ_CHARS = {"claude": 120_000, "openai": 40_000, "local": 8_000}  # per reading request
COMPACT = 12_000  # characters of the lore book for a model on this PC or network
MT_LINES = 50  # lines per request to DeepL or Google
OPUS_PRICE = {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0}  # per MTok
JAPANESE = re.compile(r"[぀-ヿ㐀-䶿一-鿿ｦ-ﾟ]")
TAG = re.compile(r"<[^<>]+>")
RUBY_OPEN = re.compile(r"<ruby=([^>]*)>")
PROTECTED = re.compile(r"<[^<>]+>|\{[^{}]*\}|%[-+0-9.]*[sdfi]|\n")

RULES = """\
You translate the Japanese text of Azur Promilia (アズールプロミリア, by Manjuu), Japanese
PC client, into English for the game's community translation (by acedus and phist_). Every
numbered line comes with the lines before and after it in the game's text and their English
where they have one: that English is the reference, so use its names and terms and match its
voice. The lore book given with these rules (if any) tells you who everyone is, how they
speak and what happens in the story; additions made since come after these rules.

Rules:
- Translate naturally, in the speaker's voice, not word for word; menus, buttons and
  objectives stay short.
- Keep exactly: tags such as <color=#...>...</color>, <size=...>, <b>; placeholders such as
  {0}, {1}, {playerName}, {highlight}; %s and %d. Translate the text inside <color> tags.
  Keep the line breaks.
- <ruby=FURIGANA>TEXT</ruby> shows FURIGANA above TEXT: write FURIGANA in English too (what
  an invented-language TEXT means, or the English of a reading).
- skip: true only for lines players never see as text: the developers' labels (usually
  Chinese, such as 普攻12%), test and placeholder text. A Japanese name written in kanji
  only is translated.
Return every numbered line exactly once."""

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["lines"],
    "properties": {
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["n", "en", "skip"],
                "properties": {
                    "n": {"type": "integer"},
                    "en": {"type": "string"},
                    "skip": {"type": "boolean"},
                },
            },
        }
    },
}


class TranslatorError(RuntimeError):
    """A translator that cannot be used or a request that failed (the message says why)."""


# --------------------------------------------------------------------------- the key
class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows DPAPI for the current user (CryptProtectData / CryptUnprotectData)."""
    if sys.platform != "win32":
        raise TranslatorError("Keys can only be stored on Windows.")
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buffer = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    call = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not call(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out)):
        raise TranslatorError("Windows could not read the stored key: enter it again.")
    try:
        return ctypes.string_at(blob_out.data, blob_out.size)
    finally:
        kernel32.LocalFree(ctypes.cast(blob_out.data, ctypes.c_void_p))


def protect(text: str) -> str:
    return base64.b64encode(_dpapi(text.encode("utf-8"), True)).decode("ascii")


def unprotect(blob: str) -> str:
    return _dpapi(base64.b64decode(blob), False).decode("utf-8")


# --------------------------------------------------------------------------- settings
def load_settings(workspace: Path = translation_db.WORKSPACE_DIR) -> dict:
    try:
        data = json.loads((Path(workspace) / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"provider": "", "model": "", "url": "", "keys": {}}
    return data if isinstance(data, dict) else {"provider": "", "keys": {}}


def public(workspace: Path = translation_db.WORKSPACE_DIR) -> dict:
    """What the window shows: the choice, and whether a key is stored (never the key)."""
    data = load_settings(workspace)
    provider = data.get("provider", "")
    return {
        "provider": provider,
        "model": data.get("model", ""),
        "url": data.get("url", ""),
        "has_key": bool(data.get("keys", {}).get(provider)),
        "providers": PROVIDERS,
    }


def save_settings(
    provider: str,
    model: str = "",
    url: str = "",
    key: str = "",
    clear_key: bool = False,
    workspace: Path = translation_db.WORKSPACE_DIR,
) -> dict:
    """Store the choice; a key given is stored encrypted for that translator (each keeps its
    own), an empty one keeps the stored key."""
    if provider and provider not in PROVIDERS:
        raise TranslatorError(f"Unknown translator: {provider}")
    url = url.strip()
    if provider == "openai" and not re.match(r"https?://", url):
        raise TranslatorError(
            "The server address must start with https:// (or http:// on this PC)."
        )
    data = load_settings(workspace)
    keys = dict(data.get("keys", {}))
    if clear_key:
        keys.pop(provider, None)
    elif key.strip():
        keys[provider] = protect(key.strip())
    out = {"provider": provider, "model": model.strip(), "url": url, "keys": keys}
    path = Path(workspace) / SETTINGS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return public(workspace)


def _key(data: dict) -> str:
    blob = data.get("keys", {}).get(data.get("provider", ""))
    return unprotect(blob) if blob else ""


# --------------------------------------------------------------------------- checks
def problems(jp: str, en: str) -> list[str]:
    """Why an English line cannot replace `jp` (empty: it can)."""
    found = []
    if not english.fits(en, jp):
        found.append("placeholders")

    def tags(text: str) -> list[str]:
        return sorted(RUBY_OPEN.sub("<ruby>", t) for t in TAG.findall(text))

    if tags(jp) != tags(en):
        found.append("tags")
    if JAPANESE.search(en or ""):
        found.append("Japanese left")
    return found


# --------------------------------------------------------------------------- the lines
def missing(workspace: Path = translation_db.WORKSPACE_DIR) -> list[dict]:
    """The lines the last scan found without English (with the lines around them)."""
    path = Path(workspace) / MISSING_FILE
    if not path.exists():
        raise TranslatorError("Scan the game text first (Settings > Translation > Scan game text).")
    return [json.loads(x) for x in path.read_text(encoding="utf-8").split("\n") if x.strip()]


def write_missing(lines, missing_lines, db, path: Path, around: int = 3) -> None:
    """missing.jsonl for the translators: each line with the game lines around it and their
    English (game text only; menus and messages have no order to speak of)."""
    table = english.translation_table(db.pairs())
    templates = english.number_templates(table)

    def english_of(jp: str) -> str:
        en = db.english(jp)
        if en is None:
            got = english.translate(jp.encode(), table, templates)[0]
            en = got.decode() if got is not None else ""
        return en

    game = [line for line in lines if line.source == "game"]
    at: dict[str, int] = {}
    for k, line in enumerate(game):
        at.setdefault(line.jp, k)
    with Path(path).open("w", encoding="utf-8", newline="\n") as fh:
        for line in missing_lines:
            row = {
                "source": line.source,
                "key": line.key,
                "jp": line.jp,
                "kind": line.kind,
                "sha256": line.sha256,
                "before": [],
                "after": [],
            }
            k = at.get(line.jp) if line.source == "game" else None
            if k is not None:
                row["before"] = [[g.jp, english_of(g.jp)] for g in game[max(0, k - around) : k]]
                row["after"] = [[g.jp, english_of(g.jp)] for g in game[k + 1 : k + 1 + around]]
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- requests
def _post(url: str, body: dict, headers: dict, timeout: float = 900.0) -> dict:
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise TranslatorError(f"The translator answered {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TranslatorError(f"Could not reach the translator: {exc}") from exc
    except ValueError as exc:
        raise TranslatorError("The translator's answer is not JSON.") from exc


# --------------------------------------------------------------------------- the lore book
def _line_id(jp: str) -> str:
    return hashlib.sha256(jp.encode("utf-8")).hexdigest()[:16]


def _sections(markdown: str) -> list[tuple[str, str]]:
    """(heading, text) of every "## " section of a Markdown file."""
    found, heading, body = [], "", []
    for row in markdown.split("\n"):
        if row.startswith("## "):
            if heading:
                found.append((heading, "\n".join(body)))
            heading, body = row[3:].strip(), [row]
        elif heading:
            body.append(row)
    if heading:
        found.append((heading, "\n".join(body)))
    return found


def _group_text(group: list[dict]) -> str:
    around = [pair[0] for line in group for pair in line.get("before", []) + line.get("after", [])]
    return "\n".join([line["jp"] for line in group] + around)


def is_local(data: dict) -> bool:
    """A model on this PC or network (Ollama, LM Studio ...): small context, so it gets the
    parts of the lore book its lines need and fewer lines per request."""
    if data.get("provider") != "openai":
        return False
    parsed = urllib.parse.urlparse(data.get("url", ""))
    host = (parsed.hostname or "").lower()
    return (
        parsed.scheme == "http"
        or host in ("localhost", "127.0.0.1", "::1")
        or host.endswith(".local")
        or bool(re.match(r"(10|127)\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.", host))
    )


@dataclass
class Lore:
    """What a translation model reads before it translates: the lore book that comes with
    the database (lore/), and what runs on this PC added since (lore-local.jsonl) while
    their lines are not in the database yet."""

    sections: dict[str, str] = field(default_factory=dict)  # story.md ... style.md
    names: dict[str, str] = field(default_factory=dict)  # Japanese -> "English (what it is)"
    added: list[dict] = field(default_factory=list)

    def base(self) -> str:
        return "\n\n".join(
            self.sections[n] for n in translation_db.LORE_BOOK if self.sections.get(n)
        )

    def added_text(self) -> str:
        if not self.added:
            return ""
        out = ["# Added since the lore book was written (new lines read on this PC)"]
        for update in self.added:
            out += [f"- {s['title']}: {s['summary']}" for s in update.get("scenes", [])]
            out += [update[k] for k in ("characters", "world") if update.get(k)]
        return "\n\n".join(out)

    def parts(self) -> list[str]:
        return [p for p in (self.base(), self.added_text()) if p]

    def compact(self, group: list[dict]) -> list[str]:
        """For a model on this PC: the start of the style guide, the characters the lines
        name, and the newest additions; at most COMPACT characters."""
        text = _group_text(group)
        parts = []
        style = self.sections.get("style.md", "")
        if style:
            parts.append(style[:3000])
        for heading, body in _sections(self.sections.get("characters.md", "")):
            names = [
                n.strip()
                for inside in re.findall(r"\(([^)]*)\)", heading)
                for n in inside.split("/")
            ]
            if any(n and not n.startswith("{") and n in text for n in names):
                parts.append(body[:1500])
        added = self.added_text()
        if added:
            parts.append(added[-3000:])
        joined = "\n\n".join(parts)
        return [joined[:COMPACT]] if joined else []

    def for_request(self, data: dict, group: list[dict]) -> list[str]:
        return self.compact(group) if is_local(data) else self.parts()


def local_updates(workspace: Path = translation_db.WORKSPACE_DIR) -> list[dict]:
    path = Path(workspace) / LORE_LOCAL
    if not path.exists():
        return []
    found = []
    for row in path.read_text(encoding="utf-8").split("\n"):
        try:
            update = json.loads(row) if row.strip() else None
        except ValueError:
            continue
        if isinstance(update, dict) and isinstance(update.get("lines"), list):
            found.append(update)
    return found


def load_lore(
    program: Path = translation_db.PROGRAM_DIR,
    workspace: Path = translation_db.WORKSPACE_DIR,
    db=None,
) -> Lore:
    """The lore book of the database in use (the other copy's when it has none), the names
    of its glossary and of the database (the database's English wins), and this PC's
    additions whose lines the database does not have yet."""
    files = translation_db.lore_files(program, workspace)
    lore = Lore()
    for name in translation_db.LORE_BOOK:
        if name in files:
            lore.sections[name] = files[name].read_text(encoding="utf-8")
    about: dict[str, str] = {}
    if "glossary.jsonl" in files:
        for row in files["glossary.jsonl"].read_text(encoding="utf-8").split("\n"):
            try:
                g = json.loads(row) if row.strip() else None
            except ValueError:
                continue
            if not isinstance(g, dict):
                continue
            jp, en = str(g.get("jp", "")).strip(), str(g.get("en", "")).strip().lstrip("~")
            if jp and en and len(jp) <= 40:
                lore.names[jp] = en
                if g.get("about"):
                    about[jp] = str(g["about"])[:120]
    updates = local_updates(workspace)
    central = set()
    copy = translation_db.current(program, workspace)
    if updates and copy is not None:
        central = {_line_id(jp) for jp in translation_db.parse(copy.data.read_bytes())}
    for update in updates:
        if all(line in central for line in update["lines"]):
            continue  # the database has these lines now (and its lore book what they added)
        lore.added.append(update)
        for n in update.get("names", []):
            lore.names.setdefault(n["jp"], n["en"])
            if n.get("about"):
                about.setdefault(n["jp"], n["about"][:120])
    lore.names.update(glossary(db))
    for jp, text in about.items():
        if jp in lore.names:
            lore.names[jp] = f"{lore.names[jp]} ({text})"
    return lore


NAME_MARKS = re.compile(r"[。、！？!?…「」{}<>/\n]")


def glossary(db) -> dict[str, str]:
    """Japanese -> English of the database's names (short lines without sentence marks):
    every request gets the ones its lines use, so names stay the database's."""
    if db is None:
        return {}
    return {
        jp: e.en
        for jp, e in db.entries.items()
        if e.english() and 2 <= len(jp) <= 16 and not NAME_MARKS.search(jp)
    }


def _names_in(group: list[dict], names: dict[str, str], limit: int = 150) -> list[str]:
    text = _group_text(group)
    found = sorted((jp for jp in names if jp in text), key=len, reverse=True)
    return [f"{jp} = {names[jp]}" for jp in found[:limit]]


def _user_text(group: list[dict], names: dict[str, str] | None = None) -> str:
    body = []
    for n, line in enumerate(group, 1):
        item = {"n": n, "where": line["source"], "jp": line["jp"]}
        if line.get("before") or line.get("after"):
            item["before"] = line.get("before", [])
            item["after"] = line.get("after", [])
        body.append(json.dumps(item, ensure_ascii=False))
    found = _names_in(group, names or {})
    head = ""
    if found:
        head = "Names in these lines (Japanese = English, use these):\n" + "\n".join(found) + "\n\n"
    return head + (
        "Translate the numbered lines (before/after: the game lines around each, as "
        "[Japanese, English]):\n" + "\n".join(body)
    )


def _json_object(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise TranslatorError("The translator did not answer in JSON.")
    try:
        data = json.loads(text[start : end + 1])
    except ValueError as exc:
        raise TranslatorError("The translator's JSON is not readable.") from exc
    if not isinstance(data, dict):
        raise TranslatorError("The translator's JSON is not the expected object.")
    return data


def _parse_lines(text: str) -> dict[int, dict]:
    data = _json_object(text)
    try:
        return {int(x["n"]): x for x in data["lines"]}
    except (ValueError, KeyError, TypeError) as exc:
        raise TranslatorError("The translator's JSON is not the expected list of lines.") from exc


def _book_parts(book) -> list[str]:
    if isinstance(book, str):
        return [book] if book else []
    return [part for part in book or [] if part]


LORE_INTRO = "Lore book of Azur Promilia's English translation (the task follows it):\n\n"


def _ask_claude(data: dict, key: str, rules: str, book, user: str, schema: dict, post):
    if not key:
        raise TranslatorError("Claude needs an API key (Settings > Translation).")
    # the lore book first, cached: every request of a kind reads it from the cache (reading
    # and translating have their own cache: another JSON format starts a new one)
    parts = _book_parts(book)
    system = []
    if parts:
        lore_block = {"type": "text", "text": LORE_INTRO + parts[0]}
        lore_block["cache_control"] = {"type": "ephemeral"}
        system.append(lore_block)
    system.append({"type": "text", "text": rules})
    system += [{"type": "text", "text": part} for part in parts[1:]]
    body = {
        "model": data.get("model") or PROVIDERS["claude"]["model"],
        "max_tokens": 32000,
        "system": system,
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": schema}},
        "messages": [{"role": "user", "content": user}],
    }
    headers = {
        "content-type": "application/json",
        "x-api-key": key,
        "anthropic-version": ANTHROPIC_VERSION,
    }
    answer = post(ANTHROPIC_URL, body, headers)
    if answer.get("stop_reason") != "end_turn":
        raise TranslatorError(f"Claude stopped early ({answer.get('stop_reason')}).")
    text = next(
        (b.get("text", "") for b in answer.get("content", []) if b.get("type") == "text"), ""
    )
    usage = answer.get("usage", {})
    usd = (
        usage.get("input_tokens", 0) * OPUS_PRICE["input"]
        + usage.get("output_tokens", 0) * OPUS_PRICE["output"]
        + (usage.get("cache_read_input_tokens") or 0) * OPUS_PRICE["cache_read"]
        + (usage.get("cache_creation_input_tokens") or 0) * OPUS_PRICE["cache_write"]
    ) / 1e6
    return text, usd


def _ask_openai(data: dict, key: str, rules: str, book, user: str, example: str, post):
    if not data.get("model"):
        raise TranslatorError("Enter the model's name (Settings > Translation).")
    parts = _book_parts(book)  # first, so a server that caches prompt starts can reuse it
    system = (LORE_INTRO + parts[0] + "\n\n") if parts else ""
    system += rules + f"\n\nAnswer with JSON only: {example}"
    if parts[1:]:
        system += "\n\n" + "\n\n".join(parts[1:])
    body = {
        "model": data["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "response_format": {"type": "json_object"},
    }
    headers = {"content-type": "application/json"}
    if key:
        headers["authorization"] = f"Bearer {key}"
    url = data.get("url", "").rstrip("/") + "/chat/completions"
    try:
        answer = post(url, body, headers)
    except TranslatorError as exc:
        if "response_format" not in str(exc):
            raise
        body.pop("response_format")  # a server without JSON mode
        answer = post(url, body, headers)
    try:
        return answer["choices"][0]["message"]["content"], 0.0
    except (KeyError, IndexError, TypeError) as exc:
        raise TranslatorError("The server's answer has no message.") from exc


def _claude(data: dict, key: str, group: list[dict], book, post, names=None):
    text, usd = _ask_claude(data, key, RULES, book, _user_text(group, names), SCHEMA, post)
    return _parse_lines(text), usd


def _openai(data: dict, key: str, group: list[dict], book, post, names=None):
    example = '{"lines": [{"n": 1, "en": "...", "skip": false}]}'
    text, usd = _ask_openai(data, key, RULES, book, _user_text(group, names), example, post)
    return _parse_lines(text), usd


# --------------------------------------------------------------------------- reading new lines
READ_RULES = """\
You keep the lore book of the English translation of Azur Promilia (アズールプロミリア, by
Manjuu), Japanese PC client: what a translator reads before translating new lines of the
game. The lore book so far is given with these rules (additions made since come after
them). Then come lines of the game's Japanese text that are new to it (added by a game
update), in the game's order where known.

Read the new lines and return only what they add, in English:
- names: every name or term in the new lines that the lore book lacks (characters, places,
  Kibo, items, skills, events, factions, titles): jp exactly as written in the lines; en in
  the style of the existing names (romanize katakana names the way the existing English
  does, translate meaningful names); type; about: one short line on who or what it is.
- scenes: the story the new lines tell, in order: a title and a summary for each (who,
  where, what happens and why; one to four sentences). Leave out menus, items and system
  text unless they tell story.
- characters: Markdown on new characters and new facts about known ones, a
  "### English (日本語)" heading for each; "" if none.
- world: Markdown on new places, peoples, factions and concepts; "" if none.
Never repeat what the lore book already says; empty lists and "" when the lines add nothing."""

READ_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["names", "scenes", "characters", "world"],
    "properties": {
        "names": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["jp", "en", "type", "about"],
                "properties": {
                    "jp": {"type": "string"},
                    "en": {"type": "string"},
                    "type": {"type": "string"},
                    "about": {"type": "string"},
                },
            },
        },
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["title", "summary"],
                "properties": {"title": {"type": "string"}, "summary": {"type": "string"}},
            },
        },
        "characters": {"type": "string"},
        "world": {"type": "string"},
    },
}
READ_EXAMPLE = (
    '{"names": [{"jp": "...", "en": "...", "type": "character", "about": "..."}], '
    '"scenes": [{"title": "...", "summary": "..."}], "characters": "", "world": ""}'
)


def _read_text(chunk: list[dict], names: dict[str, str]) -> str:
    found = _names_in(chunk, names, limit=300)
    head = ""
    if found:
        head = "Names the lore book has (Japanese = English):\n" + "\n".join(found) + "\n\n"
    rows = [
        f"{n}|{line['source']}|{line['jp'].replace(chr(10), ' / ')}"
        for n, line in enumerate(chunk, 1)
    ]
    return head + "New lines (number|where|Japanese; / is a line break):\n" + "\n".join(rows)


def _clean_read(found: dict, chunk: list[dict]) -> dict:
    """What a reading may add: names that occur in the lines and have English, scenes with a
    title and a summary, and the Markdown on characters and the world."""
    text = _group_text(chunk)
    names = []
    for x in found.get("names") or []:
        if not isinstance(x, dict):
            continue
        jp, en = str(x.get("jp", "")).strip(), str(x.get("en", "")).strip()
        if jp and en and len(jp) <= 40 and jp in text and not JAPANESE.search(en):
            kind = str(x.get("type") or "name").strip()[:30]
            names.append({"jp": jp, "en": en, "type": kind, "about": str(x.get("about", ""))[:300]})
    scenes = []
    for s in found.get("scenes") or []:
        if (
            isinstance(s, dict)
            and str(s.get("title", "")).strip()
            and str(s.get("summary", "")).strip()
        ):
            scenes.append(
                {
                    "title": str(s["title"]).strip()[:200],
                    "summary": str(s["summary"]).strip()[:2000],
                }
            )
    return {
        "names": names,
        "scenes": scenes,
        "characters": str(found.get("characters") or "").strip()[:20000],
        "world": str(found.get("world") or "").strip()[:20000],
    }


def _chunks(lines: list[dict], characters: int) -> list[list[dict]]:
    chunks, chunk, size = [], [], 0
    for line in lines:
        if chunk and size + len(line["jp"]) > characters:
            chunks.append(chunk)
            chunk, size = [], 0
        chunk.append(line)
        size += len(line["jp"])
    if chunk:
        chunks.append(chunk)
    return chunks


def read_new(
    data: dict,
    key: str,
    lines: list[dict],
    lore: Lore,
    post=_post,
    log=print,
    workspace: Path = translation_db.WORKSPACE_DIR,
    version: str = "",
) -> tuple[float, int]:
    """Step one of translating new lines: read them into the lore book (new names, the
    story they tell, new characters and world), so their translation knows them. Each
    reading is kept in lore-local.jsonl (and added to `lore`); lines read before are not
    read again. Returns the cost in USD where known and the number of new names."""
    seen = {line for update in local_updates(workspace) for line in update["lines"]}
    todo = [line for line in lines if _line_id(line["jp"]) not in seen]
    if not todo:
        return 0.0, 0
    size = READ_CHARS["local"] if is_local(data) else READ_CHARS[data["provider"]]
    chunks = _chunks(todo, size)
    path = Path(workspace) / LORE_LOCAL
    usd = 0.0
    for k, chunk in enumerate(chunks, 1):
        log(f"Reading the new lines into the lore book ({k} of {len(chunks)}) ...")
        book = lore.compact(chunk) if is_local(data) else lore.parts()
        user = _read_text(chunk, lore.names)
        if data["provider"] == "claude":
            text, cost = _ask_claude(data, key, READ_RULES, book, user, READ_SCHEMA, post)
        else:
            text, cost = _ask_openai(data, key, READ_RULES, book, user, READ_EXAMPLE, post)
        usd += cost
        update = {
            "made": time.strftime("%Y-%m-%d"),
            "version": version,
            "by": data.get("model") or data["provider"],
            "lines": [_line_id(line["jp"]) for line in chunk],
            **_clean_read(_json_object(text), chunk),
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(update, ensure_ascii=False) + "\n")
        lore.added.append(update)
        for n in update["names"]:
            about = f" ({n['about'][:120]})" if n.get("about") else ""
            lore.names.setdefault(n["jp"], n["en"] + about)
    added = sum(len(u["names"]) for u in lore.added[-len(chunks) :])
    log(f"The lore book knows the new lines now ({added:,} new names).")
    return usd, added


def mask(text: str) -> tuple[str, list[str], list[str]]:
    """For DeepL and Google: the text with every tag, placeholder and line break replaced by
    a marker, the replaced parts, and the furigana (translated on their own)."""
    furigana = RUBY_OPEN.findall(text)
    parts: list[str] = []

    def marker(match: re.Match) -> str:
        parts.append(match.group(0))
        return f"\x00{len(parts) - 1}\x00"

    return PROTECTED.sub(marker, text), parts, furigana


def unmask(text: str, parts: list[str], furigana: list[str]) -> str:
    english_furigana = iter(furigana)

    def back(match: re.Match) -> str:
        part = parts[int(match.group(1))]
        if part.startswith("<ruby="):
            return f"<ruby={next(english_furigana, '')}>"
        return part

    return re.sub(r"\x00(\d+)\x00", back, text)


def _machine(data: dict, key: str, group: list[dict], post, kind: str) -> tuple[dict, float]:
    if not key:
        raise TranslatorError(f"{PROVIDERS[kind]['label']} needs an API key.")
    masked, slots = [], []
    for line in group:
        text, parts, furigana = mask(line["jp"])
        slots.append((parts, len(masked) + 1, len(furigana)))
        masked.append(text)
        masked.extend(furigana)
    if kind == "deepl":
        xml = [
            re.sub(r"\x00(\d+)\x00", r'<m i="\1"/>', html.escape(t, quote=False)) for t in masked
        ]
        host = "https://api-free.deepl.com" if key.endswith(":fx") else "https://api.deepl.com"
        answer = post(
            host + "/v2/translate",
            {
                "text": xml,
                "source_lang": "JA",
                "target_lang": "EN-US",
                "tag_handling": "xml",
                "ignore_tags": ["m"],
            },
            {"content-type": "application/json", "authorization": f"DeepL-Auth-Key {key}"},
        )
        found = [t["text"] for t in answer.get("translations", [])]
        found = [html.unescape(re.sub(r'<m i="(\d+)"\s*/>', "\x00\\1\x00", t)) for t in found]
    else:
        tagged = [
            re.sub(
                r"\x00(\d+)\x00",
                r'<span translate="no" data-i="\1"></span>',
                html.escape(t, quote=False),
            )
            for t in masked
        ]
        answer = post(
            "https://translation.googleapis.com/language/translate/v2?key="
            + urllib.parse.quote(key),
            {"q": tagged, "source": "ja", "target": "en", "format": "html"},
            {"content-type": "application/json"},
        )
        found = [t["translatedText"] for t in answer.get("data", {}).get("translations", [])]
        found = [
            html.unescape(re.sub(r'<span\b[^>]*\bdata-i="(\d+)"[^>]*>\s*</span>', "\x00\\1\x00", t))
            for t in found
        ]
    if len(found) != len(masked):
        raise TranslatorError("The translator returned another number of lines.")
    out = {}
    for n, (parts, first, count) in enumerate(slots, 1):
        en = unmask(found[first - 1], parts, found[first : first + count])
        out[n] = {"n": n, "en": en, "skip": False}
    return out, 0.0


def translate_group(data: dict, key: str, group: list[dict], book, post=_post, names=None):
    """{n: {"en", "skip"}} for a group of lines, and the cost in USD where known. `book`:
    the Lore (a model on this PC gets the parts its lines need) or the lore book's text."""
    provider = data.get("provider", "")
    if isinstance(book, Lore):
        book = book.for_request(data, group)
    if provider == "claude":
        return _claude(data, key, group, book, post, names)
    if provider == "openai":
        return _openai(data, key, group, book, post, names)
    if provider in ("deepl", "google"):
        return _machine(data, key, group, post, provider)
    raise TranslatorError("Choose a translator first (Settings > Translation).")


# --------------------------------------------------------------------------- a run
def _groups(lines: list[dict], size: int) -> list[list[dict]]:
    return [lines[k : k + size] for k in range(0, len(lines), size)]


def estimate(
    workspace: Path = translation_db.WORKSPACE_DIR,
    program: Path = translation_db.PROGRAM_DIR,
) -> dict:
    """How much a run would read and translate, and its cost where it is known (Claude)."""
    data = load_settings(workspace)
    provider = data.get("provider", "")
    lines = missing(workspace)
    characters = sum(len(line["jp"]) for line in lines)
    out = {
        "provider": provider,
        "label": PROVIDERS.get(provider, {}).get("label", ""),
        "lines": len(lines),
        "characters": characters,
        "lore": provider in ("claude", "openai"),
        "usd": None,
    }
    if provider == "claude" and lines:
        book = len(load_lore(program, workspace).base()) / 4  # tokens: English, cached
        context = sum(len(json.dumps(line, ensure_ascii=False)) for line in lines) / 2
        requests = len(_groups(lines, LLM_LINES))
        reads = len(_chunks(lines, READ_CHARS["claude"]))
        tokens_in = context + characters + (requests + reads) * 900
        # the answers with the model's thinking (measured: about $0.004 a line in big runs)
        tokens_out = len(lines) * 120 + requests * 4000 + reads * 12000
        # reading and translating each write the lore book to the cache once (their JSON
        # formats differ), every later request reads it from there
        cache_reads = (requests - 1) + (reads - 1)
        out["usd"] = round(
            (
                tokens_in * OPUS_PRICE["input"]
                + book * 2 * OPUS_PRICE["cache_write"]
                + book * cache_reads * OPUS_PRICE["cache_read"]
                + tokens_out * OPUS_PRICE["output"]
            )
            / 1e6,
            2,
        )
    return out


def translate_missing(
    workspace: Path = translation_db.WORKSPACE_DIR,
    log=print,
    post=_post,
    program: Path = translation_db.PROGRAM_DIR,
) -> dict:
    """Translate the scan's missing lines and add what passes the checks to local.jsonl.
    A language model first reads them into the lore book (read_new), then translates them
    with it: the same way the database was made."""
    data = load_settings(workspace)
    provider = data.get("provider", "")
    if provider not in PROVIDERS:
        raise TranslatorError("Choose a translator first (Settings > Translation).")
    key = _key(data)
    lines = missing(workspace)
    db = translation_db.load(program, workspace, log=lambda text: None)
    llm = provider in ("claude", "openai")
    usd, learned = 0.0, 0
    if llm:
        book = load_lore(program, workspace, db)
        usd, learned = read_new(
            data, key, lines, book, post, log, workspace, db.version if db is not None else ""
        )
        names = book.names
    else:
        book, names = "", glossary(db)
    size = (LOCAL_LINES if is_local(data) else LLM_LINES) if llm else MT_LINES
    by = data.get("model") or provider if llm else provider
    local_path = translation_db.local_path(workspace)
    try:
        local = translation_db.parse(local_path.read_bytes()) if local_path.exists() else {}
    except translation_db.DatabaseError:
        local = {}
    done = skipped = failed = 0
    groups = _groups(lines, size)
    for k, group in enumerate(groups, 1):
        first = (k - 1) * size + 1
        log(f"Translating lines {first}-{first + len(group) - 1} of {len(lines)} ...")
        answered, cost = translate_group(data, key, group, book, post, names)
        usd += cost
        for n, line in enumerate(group, 1):
            x = answered.get(n)
            if x is None:
                failed += 1
            elif x.get("skip"):
                local[line["jp"]] = translation_db.Entry(
                    line["jp"], "", "skip", by, [line["source"]]
                )
                skipped += 1
            elif problems(line["jp"], x.get("en", "")):
                failed += 1
            else:
                local[line["jp"]] = translation_db.Entry(
                    line["jp"], x["en"], "machine", by, [line["source"]]
                )
                done += 1
        local_path.parent.mkdir(parents=True, exist_ok=True)
        local_path.write_bytes(translation_db.dump(local.values()))  # after every request
    note = f" (${usd:.2f})" if usd else ""
    log(
        f"Translated {done:,} lines, {skipped:,} developer labels left as they are, "
        f"{failed:,} failed the checks{note}."
    )
    result = {"translated": done, "skipped": skipped, "failed": failed, "usd": round(usd, 2)}
    return {**result, "names": learned} if llm else result
