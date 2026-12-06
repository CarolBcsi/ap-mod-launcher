# English translation database

The English translation the AP Mod Launcher applies to the Japanese PC client of Azur
Promilia. ph1st maintains it. Every launcher downloads a new version by itself: it reads
`manifest.json` here (on the `main` branch) when it starts and in Settings > Translation
> Check now.

## Credits

- **acedus** (acedy): his English translations of the game text and the menu and button
  texts, and the asset replacer approach the launcher's game-file mode is built on.
- **phist_** (ph1st): his English translations, the start-up messages and the GTHud HUD
  translation tool (MIT license).
- The start-up messages and the account and payment screens use the game's own English
  where it has one.
- Lines marked `machine` were translated by Claude Opus 5.5 with a lore book of the whole
  game (characters, story, world, style) and the lines around each line, and are not
  reviewed yet; so were the English furigana (ruby) of the existing lines.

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
- `manifest.json`: the version, the game content it was made for, the number of lines
  per status, and the size and SHA-256 of `english.jsonl`.

In `<ruby=FURIGANA>TEXT</ruby>` the game shows FURIGANA in small letters above TEXT: the
meaning of the Beastfolk and Elvish sentences, or the reading of a name. The English has
English furigana.

## Adding lines

Anyone can translate the lines the database does not have yet, in the launcher: Settings >
Translation > **Scan game text**, then **Translate missing lines** (or **Live translation**
while playing with the In-game English). The new English stays on that PC, in this same
format: `workspace\translation\local.jsonl` (live lines: `live.jsonl`), and is used there
from the next Start. To share it with everyone, send that file in an issue or a pull
request on this repository.

A new version: `tools/merge_translation.py NEW_LINES.jsonl --version YYYY.MM.DD.N` adds
lines (`--replace` updates existing ones) and writes the manifest; commit and push both
files to `main`, and every launcher downloads the new version.
