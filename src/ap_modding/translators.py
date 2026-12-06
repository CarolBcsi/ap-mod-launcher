"""Translators for the lines the translation database does not have (Settings > Translation >
Translate missing lines; later the in-game mode's live translation, docs/TRANSLATION_PLAN.md).

The player picks one:
- "claude": Claude through the Anthropic API (a key);
- "openai": ChatGPT, or any server that speaks the OpenAI chat API, such as a local model in
  Ollama (http://localhost:11434/v1), LM Studio (http://localhost:1234/v1) or llama.cpp; a
  key only where the server wants one;
- "deepl": DeepL (a key; free keys end in ":fx");
- "google": Google Cloud Translation (a key).

Claude and OpenAI-style models get every line with the lines around it in the game's text
(and their English), plus the lore book if workspace/translation/context/ has one (*.md),
and answer in JSON; they leave the developers' labels out ("skip"). DeepL and Google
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
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from ap_modding import english, translation_db

SETTINGS_FILE = "translator.json"
MISSING_FILE = "missing.jsonl"
CONTEXT_DIR = "context"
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
voice. A lore book may follow these rules: it tells you who everyone is, how they speak and
what happens in the story.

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


def lore(workspace: Path = translation_db.WORKSPACE_DIR) -> str:
    folder = Path(workspace) / CONTEXT_DIR
    if not folder.is_dir():
        return ""
    return "\n\n".join(p.read_text(encoding="utf-8") for p in sorted(folder.glob("*.md")))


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
    around = [pair[0] for line in group for pair in line.get("before", []) + line.get("after", [])]
    text = "\n".join([line["jp"] for line in group] + around)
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


def _parse_lines(text: str) -> dict[int, dict]:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise TranslatorError("The translator did not answer in JSON.")
    try:
        data = json.loads(text[start : end + 1])
        return {int(x["n"]): x for x in data["lines"]}
    except (ValueError, KeyError, TypeError) as exc:
        raise TranslatorError("The translator's JSON is not the expected list of lines.") from exc


def _claude(data: dict, key: str, group: list[dict], book: str, post, names=None):
    if not key:
        raise TranslatorError("Claude needs an API key (Settings > Translation).")
    system = [{"type": "text", "text": RULES}]
    if book:
        system.append(
            {
                "type": "text",
                "text": "Lore book:\n\n" + book,
                "cache_control": {"type": "ephemeral"},
            }
        )
    body = {
        "model": data.get("model") or PROVIDERS["claude"]["model"],
        "max_tokens": 32000,
        "system": system,
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": _user_text(group, names)}],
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
    return _parse_lines(text), usd


def _openai(data: dict, key: str, group: list[dict], book: str, post, names=None):
    if not data.get("model"):
        raise TranslatorError("Enter the model's name (Settings > Translation).")
    system = RULES + (
        '\n\nAnswer with JSON only: {"lines": [{"n": 1, "en": "...", "skip": false}]}'
    )
    if book:
        system += "\n\nLore book:\n\n" + book
    body = {
        "model": data["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": _user_text(group, names)},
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
        text = answer["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise TranslatorError("The server's answer has no message.") from exc
    return _parse_lines(text), 0.0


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


def translate_group(data: dict, key: str, group: list[dict], book: str, post=_post, names=None):
    """{n: {"en", "skip"}} for a group of lines, and the cost in USD where known."""
    provider = data.get("provider", "")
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


def estimate(workspace: Path = translation_db.WORKSPACE_DIR) -> dict:
    """How much a run would translate, and its cost where it is known (Claude)."""
    data = load_settings(workspace)
    provider = data.get("provider", "")
    lines = missing(workspace)
    characters = sum(len(line["jp"]) for line in lines)
    out = {
        "provider": provider,
        "label": PROVIDERS.get(provider, {}).get("label", ""),
        "lines": len(lines),
        "characters": characters,
        "usd": None,
    }
    if provider == "claude":
        context = sum(len(json.dumps(line, ensure_ascii=False)) for line in lines)
        requests = len(_groups(lines, LLM_LINES))
        book = len(lore(workspace))
        tokens_in = context + requests * (900 + book * 0.05)  # the book is read from the cache
        tokens_out = len(lines) * 80
        out["usd"] = round(
            (
                tokens_in * OPUS_PRICE["input"]
                + book * OPUS_PRICE["cache_write"]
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
    """Translate the scan's missing lines and add what passes the checks to local.jsonl."""
    data = load_settings(workspace)
    provider = data.get("provider", "")
    if provider not in PROVIDERS:
        raise TranslatorError("Choose a translator first (Settings > Translation).")
    key = _key(data)
    lines = missing(workspace)
    book = lore(workspace) if provider in ("claude", "openai") else ""
    names = glossary(translation_db.load(program, workspace, log=lambda text: None))
    size = LLM_LINES if provider in ("claude", "openai") else MT_LINES
    by = data.get("model") or provider if provider in ("claude", "openai") else provider
    local_path = translation_db.local_path(workspace)
    try:
        local = translation_db.parse(local_path.read_bytes()) if local_path.exists() else {}
    except translation_db.DatabaseError:
        local = {}
    done = skipped = failed = 0
    usd = 0.0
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
    return {"translated": done, "skipped": skipped, "failed": failed, "usd": round(usd, 2)}
