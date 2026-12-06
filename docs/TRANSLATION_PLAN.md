# One English translation, owned by the launcher

Status (December 2026): all four steps done; published in 1.0.0, the lore book and the
two-step pipeline in the launcher with 1.0.1.

## Goal

- One translation database, maintained by ph1st in the launcher's GitHub repository. It
  maps every Japanese line the game holds to English.
- Two ways to apply it: **game files** (patched at Start, restored when the game closes,
  as today) or **in-game** (a DLL that replaces text while the game runs and translates
  lines that are not in the database).
- The launcher downloads new database versions by itself, like launcher updates.
- The database comes with its lore book (`translation/lore/`): the global context it was
  made with, written by reading all of the game's Japanese text (the whole story, every
  character and how they speak, the world, every name). It is downloaded and updated with
  the database, so every translator has the same clean context.
- The pipeline, the same for the whole game and for an update: read the Japanese text into
  the lore book, then translate it with the lore book. A scan finds the lines the database
  does not have; a language model reads them into the lore book (new names, scenes,
  characters, world), then translates them. ph1st makes new database versions this way
  after a game update; anyone can, and send their lines and lore additions in.
- The source is ph1st's repository by default; a launcher can be pointed at another one
  (a fork, or after ph1st stops), so the translation can go on indefinitely.
- kowa-lski's and CPDD's databases are no longer used.
- Live translation works with any translator: a local model, an LLM API with the lore
  book, or Google Translate.

## Step 0: reading the game's Japanese lines (done)

`src/ap_modding/textscan.py` lists every Japanese line, exactly as the game stores it
(line breaks, colour tags, `{0}` placeholders and spaces included). A line's key is the
SHA-256 of its UTF-8 text, as in the CPDD patch. Sources:

| source | where | lines (game content 3330236) |
|---|---|---|
| game | the string pool (VStringPool, raw_base) | 80,520 Japanese, 23,729 Chinese labels |
| menu | `ast_staticTextKeyConfig` (key -> text) | 2,868 distinct |
| startup | `builtInLangString` (resources.assets), `updatableBuiltInLangString.csv` (static_package) | 106 distinct |
| sdk | the Yostar SDK's `ja` key=value file (resources.assets); the SDK ships its own `en` file | 213 distinct |

Checked against the other two patches on the installed game:

- CPDD (data 20261205): all 68,632 game, 2,969 menu, 106 start-up and 213 SDK lines
  are found, byte for byte.
- kowa-lski (release 25): 77,843 of 80,447 lines are found. The other 2,604 exist only
  while the game runs:
  - news and event announcements from the server;
  - text the game assembles (numbers filled into templates, names joined with "·",
    for which the DLL keeps the parts);
  - Chinese text left in menu screens.
  The in-game mode's live translation is what covers these.
- Our curated translation: all 73,953 lines are found.

Pool strings are sorted into "japanese" and "chinese" (the developers' labels) by their
characters, see `kind_of`. Of CPDD's 3,089 kanji-only lines, one is called Chinese, plus
82 developer placeholders. Every line is listed either way. The Claude pass marks
leftover developer labels as "skip", so they are not listed again.

Today's coverage by our translation, with the game's own English for start-up and SDK
texts: game 73,982 of 80,520, menus all, start-up 176 of 218, SDK 185 of 228. The 2,225
missing game lines with kana are mostly content added since client 1.0.2. In all, the
missing lines are about 182,000 characters.

## Step 1: the database and file mode (done)

- `translation/english.jsonl` and `translation/manifest.json` in the repository
  (`src/ap_modding/translation_db.py`; format in `translation/README.md`): one entry per
  Japanese text, sorted by the Japanese, with `en`, `status` (reviewed, official, machine,
  skip), `by`, `where` (game, menu, startup, sdk) and `keys` (English for one place, e.g.
  a menu entry).
- Version 2026.12.05.1 (`tools/build_translation_db.py`): 76,560 lines from acedus's and
  phist_'s translations, the menu texts by key, phist_'s start-up messages and the game's
  own English for start-up messages and account screens. 17.6 MB, 4.2 MB to download.
  Coverage of game content 3330236: game text 74,016 of 80,520 Japanese lines, menus all
  2,868, start-up messages all 106, account screens 169 of 213.
- Checked line by line against the old english/ data: the game text is the same (4 more
  lines get English, from the menus); start-up messages are the same. Menus are the same
  except 20 labels without Japanese that acedus's key list broke (stray quotes such as
  `'lv:'`, squeezed letter-spaced titles), which now stay as the game has them.
- File mode reads the database: game text by its Japanese (lines with other spacing or
  numbers reuse a translation, as before), menus by their Japanese with per-key English,
  the start-up messages (database first, then the CSV's own English), and new: the
  account and payment screens (the SDK's `ja` file). A new version (or new local lines)
  makes the next Start build the game files again.
- Updates: at start (Settings > Translation, on by default) and with "Check now", the
  launcher reads `translation/manifest.json` from the repository's main branch
  (raw.githubusercontent.com). A newer version is downloaded, checked against its size
  and SHA-256, and placed in `workspace/translation/`; the newer of that and the copy the
  release ships is used. A manifest with a newer schema waits for a newer launcher.
- The launcher's English choice is "Game files" or "In-game" (for now the Azur EN Patch).
- `tools/merge_translation.py` adds new lines and writes a new version; a push to main
  publishes it to every launcher.
- Open: the game also has the start-up messages as `updatableBuiltInLangString.csv` in
  its built-in static_package (same keys and text as builtInLangString). CPDD patches
  both; file mode patches only builtInLangString so far.

## Step 2: scan, translators and the lore book (done)

- Settings > Translation (`src/ap_modding/translators.py`):
  - "Scan game text" lists the game's lines, how many the database has, and the missing
    ones in `workspace/translation/missing.jsonl`, each with the game lines around it and
    their English (Chinese labels without English apart, in `labels.jsonl`);
  - a translator, chosen freely: Claude (Anthropic API), ChatGPT or any server that speaks
    the OpenAI chat API, including local models (Ollama, LM Studio, llama.cpp), DeepL or
    Google Cloud Translation. Keys are stored per translator, encrypted with Windows DPAPI;
    the window hands a key to the tools on their standard input, never as an argument;
  - "Translate missing lines": first the number of lines and characters, and for Claude
    about what it costs; nothing is sent before the player says yes.
- Language models first read the new lines into the lore book (`translators.read_new`:
  new names with their English, the scenes they tell, new characters and world, kept in
  `workspace/translation/lore-local.jsonl` until the database has those lines), then get
  each line with the lines around it, the lore book (`translation/lore/`, cached), the
  additions and the English of every name the lines use (with what it is); they answer in
  JSON and mark developer labels `skip`. A model on the player's PC or network gets the
  parts of the lore book its lines need (style guide, the characters they name, the
  additions) and 20 lines per request. DeepL and Google get the
  text with tags, placeholders and line breaks masked, and the furigana on their own.
  Every answer is checked (english.fits, tags, no Japanese left); what passes goes to
  `workspace/translation/local.jsonl` (status `machine`), where it fills the database's
  gaps from the next Start.
- The launcher's Python gets no new packages through a self-update, so the requests use
  the standard library (Anthropic's documented HTTP API, version 2026-10-21).
- The lore book (`translation/lore/`, made with ph1st's tools in `lorebook/`): Claude Opus
  5.5 read the whole Japanese text in the game's order (80,520 lines, 3.7M tokens, with the
  speaker of 20,743 dialogue lines from the game's dialogue table). It has characters
  (identity, relationships, Japanese speech markers and their English voice), the story
  chapter by chapter with the character stories, side stories, events and quest lines, the
  world, a style guide, 994 scene summaries and a glossary of 18,153 names. The published
  book is written from this reading alone (`lorebook/tools/book.py --own`; a first version
  also used the wiki project's bible, which comes from a private archive and is not
  published).
- With it, all 6,548 lines the database lacked were translated (2,307 lines, 4,241 developer
  labels marked skip) and the furigana of 313 lines made English; every line passed the
  checks. Version 2026.12.06.1 of the database has them (status `machine`), for review.
  Cost of the lore book and these passes: $24.52.
- After a game update: scan, translate the missing lines (the launcher reads them into
  the lore book first), review, `tools/merge_translation.py local.jsonl --lore
  lore-local.jsonl --version ...` (the lines into the database, the readings into
  `lore/`), push.

## Step 3: in-game mode with our DLL (done)

- Our fork of kowa-lski's engine (AGPL-3.0) is `dll/`: its source keeps kowa-lski's notices
  and licence, `dll/NOTICE` lists what changed, and every release ships the complete
  source. The translations built into the original are gone: the DLL reads the database,
  which the launcher writes beside it at Start (`english_dll.prepare`, the format in
  `dll/src/english-jp.zig`). kowa-lski's signed-release download is gone too; the DLL
  updates with the launcher. The launcher window design stays credited to kowa-lski.
- The hooks are kowa-lski's: the game's text tables in memory, menu and button texts and
  the text components that show everything else, and text the game assembles (numbers
  filled into templates, names joined with "·") from the database's lines.
- The English choice is Game files or In-game. The DLL supports one game build; after a
  game update that changes the game's code its addresses must follow (`dll/README.md`).
- Checked: the DLL's catalog tests, and the real DLL in a stand-in process with the
  launcher's catalogs (it reads all 78,867 lines, and refuses a damaged catalog). In the
  game: ph1st's test.

## Step 4: live translation (done)

- The DLL lists the text it finds no English for beside itself
  (`ap-english-missing.utf16`). While the game runs, `english_dll.live_session` translates
  new lines with the translator chosen in Settings (any of them: a local model, Claude or
  ChatGPT with the lore book and the database's names, DeepL or Google), keeps them in
  `workspace/translation/live.jsonl` and rewrites `ap-english-live-jp.bin`, which the DLL
  reads again within two seconds. The DLL never goes online and no key enters the game.
- A line is English the next time the game shows it: the DLL does not redraw text already
  on screen (a label could have been destroyed meanwhile). The player opens the menu,
  window or quest again to see it; dialogue, which the game shows once, stays Japanese, so
  new story is translated beforehand (scan, Translate missing lines).
- Live lines can be merged into the database like local lines
  (`tools/merge_translation.py workspace/translation/live.jsonl ...`).

## Quality against kowa-lski's translation

A blind comparison by Claude Opus 5.5 (`lorebook/tools/judge.py`): 600 lines where both
translations exist and differ, 120 of each kind, the two shown as A and B in random order.
Before the fixes below, ours was preferred in 37.2% and kowa-lski's in 25.5% (ties 37.3%).
The comparison and rule checks found faults that were then fixed in version 2026.12.06.2
(`lorebook/tools/qa_fix.py`, without ever showing the model kowa-lski's translation): 25
dates that all read "December 15", 32 dots written as a literal `\xB7`, "Kibo Kibo" in 18
class names, line-break escapes, wrong numbers, dialogue in Title Case and the lines the
judge preferred the other translation for.

The result to go by is a second sample drawn after those fixes: 600 other lines, none of
them judged or fixed before. Ours was preferred in 37.7%, kowa-lski's in 26.2% (ties
36.2%), clearly better 32 times against 16. By kind (ours / kowa-lski's):

| Kind | Ours | kowa-lski's | Tie |
| --- | --- | --- | --- |
| dialogue | 45.8% | 31.7% | 22.5% |
| menus and system | 37.5% | 26.7% | 35.8% |
| names and labels | 27.5% | 24.2% | 48.3% |
| new lines (ours: Opus with the lore book) | 48.3% | 10.8% | 40.8% |
| descriptions and other text | 29.2% | 37.5% | 33.3% |

Descriptions are the one kind where kowa-lski's lines were preferred more often, almost
always by a slight margin (wording). The one fault there that rules can find, Japanese
quote brackets 「」『』 left in 81 English lines, was fixed in version 2026.12.06.3
(`lorebook/tools/fix_brackets.py`).

## Costs with Claude Opus 5.5 ($4 / $20 per million tokens, cache reads $0.20, Batches -50%)

- Today's missing lines (about 182,000 characters): about $5-15.
- One full re-translation (75,000 lines): about $80 (Batches) to $160.
- A game patch (about 2,000 lines): $2-5.
- Building the Japanese part of the lore book once: about $20-40.
- Live: about 1 cent per line, plus about 20 cents for the first request of a session.
  Google Translate and DeepL are free within their limits; a local model costs
  nothing.
