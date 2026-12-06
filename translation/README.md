# English translation database

The English translation the AP Mod Launcher applies to the Japanese PC client of Azur
Promilia, with the lore book it was made with. ph1st maintains it. Every launcher downloads
a new version by itself: it reads `manifest.json` here (on the `main` branch) when it starts
and in Settings > Translation > Check now.

## Credits

- **acedus** (acedy): his English translations of the game text and the menu and button
  texts, and the asset replacer approach the launcher's game-file mode is built on.
- **phist_** (ph1st): his English translations, the start-up messages and the GTHud HUD
  translation tool (MIT license).
- The start-up messages and the account and payment screens use the game's own English
  where it has one.
- Lines marked `machine` were translated by Claude Opus 5.5 with the lore book below and
  the lines around each line, and are not reviewed yet; so were the English furigana
  (ruby) of the existing lines.
- The lore book was written by Claude Opus 5.5, which read the game's whole Japanese text
  in order with this database's English next to it (ph1st's pass).

## How it is made

1. Read all of the game's Japanese text, in the game's order, and write the lore book: the
   whole story and everything that happens in it, every character and how they speak, the
   world, and every name with its English.
2. Translate every line with the lore book as context, so names, voices and story fit.

When the game adds text, the same two steps run on the new lines only: they are read into
the lore book (new names, the story they tell, new characters and places), then translated
with it. The launcher does both (Settings > Translation > Translate missing lines, with
Claude, ChatGPT or a local model).

## Files

- `english.jsonl`: one JSON object per line, one per Japanese text, sorted by the
  Japanese:
  - `jp`: the exact text the game holds (line breaks, colour tags and `{0}` placeholders
    included); `en`: its English;
  - `status`: `reviewed` (translated by a person), `official` (the game's own English),
    `machine` (by a translation model, not reviewed yet) or `skip` (not shown to players,
    such as the developers' Chinese labels; left as it is);
  - `by`: who made the English;
  - `where`: where the game shows the text: `game` (dialogue, quests, items, skills ...),
    `menu` (menus and buttons), `startup` (start-up messages), `sdk` (account and payment
    screens);
  - `keys`: English for one place only, where it differs there (`"menu/<key>": "Off"`);
  - `note`: optional, e.g. which line a translation was taken from.
- `lore/`: the lore book, which every translation model reads first:
  - `story.md`: the main story chapter by chapter, the character stories, side stories,
    events and quest lines;
  - `characters.md`: every major character (role, relationships, personality, how they
    speak in Japanese and how their English renders it), and a line on everyone else;
  - `world.md`: places, peoples, factions, Kibo, lore concepts and game systems;
  - `style.md`: how to translate each kind of text, and the tags and placeholders to keep;
  - `glossary.jsonl`: every name and term (`jp`, `en`, `type`, `about`);
  - `scenes.jsonl`: the story scene by scene in the game's order (`kind`, `title`,
    `summary`).
- `manifest.json`: the version, the game content it was made for, the number of lines per
  status, and the size and SHA-256 of `english.jsonl` and of each file in `lore/`.

In `<ruby=FURIGANA>TEXT</ruby>` the game shows FURIGANA in small letters above TEXT: the
meaning of the Beastfolk and Elvish sentences, or the reading of a name. The English has
English furigana.

## Adding lines

Anyone can translate the lines the database does not have yet, in the launcher: Settings >
Translation > **Scan game text**, then **Translate missing lines**. The new English stays
on that PC, in this same format, and is used there from the next Start:

- `workspace\translation\local.jsonl`: the new lines;
- `workspace\translation\lore-local.jsonl`: what they added to the lore book (one reading
  per line of the file: new names, scenes, characters, world);
- `workspace\translation\live.jsonl`: lines translated live while playing.

To share them with everyone, send these files in an issue or a pull request on this
repository. A new version: `tools/merge_translation.py local.jsonl --lore lore-local.jsonl
--version YYYY.MM.DD.N` adds the lines (`--replace` updates existing ones), folds the
readings into `lore/` and writes the manifest; commit and push `translation/` to `main`,
and every launcher downloads the new version with its lore book.

## Another source

Settings > Translation > **Source** can point a launcher at another copy: a GitHub
repository with the same `translation/` folder (`owner/name`, or `owner/name@branch`), or
any `https://` folder with `manifest.json`, `english.jsonl` and `lore/` in it. Then that
copy is used, also when its version number is lower. Empty means this repository.
