## AP Mod Launcher 1.0.0

1.0 is the clean translation rework: the launcher has one English translation of its own,
keeps it up to date, and applies it in the game files or in the game itself, where it can
also translate new text while you play.

On 0.9.22 or newer, press **Update** in the banner at the top of the launcher. On 0.9.21
or older, download `AP-Mod-Launcher-1.0.0.zip` and drag your launcher folder onto
`Update existing install.bat` in it.

### One English translation, kept up to date

- **The launcher's own translation database** (folder `translation` of the launcher's
  GitHub repository): acedus's and phist_'s translations, the game's own English for
  start-up messages and the account screens, and everything the game added since. When a
  new version is out, for example after a game update, the launcher downloads it when it
  starts. Settings > Translation shows the version; there you can switch that off or
  press **Check now**.
- **The new content is in English**: the lines added since the curated patch was made
  (the Fleece chapters, events, training, new menus), translated with a lore book of the
  whole game so names, voices and story fit. They are marked as machine translations
  until they are reviewed.
- **Account, login and payment screens in English.**
- **Furigana in English**: the small text above the Beastfolk and Elvish sentences (what
  they mean) and above some names.
- **Fixes**: dates that all read "December 15" (character birthdays among them), dots shown
  as `\xB7`, "Kibo Kibo", wrong numbers, dialogue in Title Case, 20 menu labels with stray
  quotes, Japanese quote brackets in 81 English lines, and more.
- **Better than the Azur EN Patch's translation** in a blind test: Claude Opus 5.5 compared
  600 random lines where the two translations differ, without knowing which was which. It
  preferred ours 38% of the time and the Azur EN Patch's 26% (the rest it rated equal).
  Ours leads in dialogue, menus and the new content; in item and story descriptions the
  Azur EN Patch's wording was preferred a little more often (38% to 29%).

### English in the game files or in the game

- The English choice is **Game files** (patched into the game files while you play) or
  **In-game**.
- **In-game is now the launcher's own English DLL**, a fork of the Azur EN Patch by
  kowa-lski (GNU AGPLv3; source, licence and notice in the `english-dll` folder). It uses
  the same translation and also covers text the game puts together itself. It updates with
  the launcher; there is no separate download any more, and the first Start deletes the
  Azur EN Patch files earlier versions downloaded. F9 switches English and Japanese.
  The game's anti-cheat (ACE) could detect a DLL loaded into the game: use it at your own
  risk.
- **Live translation** (Settings > Translation, In-game only): text the translation lacks
  is sent to your translator while you play and shows in English the next time the game
  shows it.

### Translate new lines yourself

- **Settings > Translation > Scan game text** lists the game's lines the translation does
  not have yet.
- Choose a **translator**: Claude (Anthropic API key), ChatGPT or a local model (any server
  with the OpenAI chat API, such as Ollama or LM Studio), DeepL or Google Translate. Then
  **Translate missing lines**: the launcher says how many lines, and for Claude about what
  it costs, before it sends anything. Keys are stored encrypted for your Windows account.

### Editor

- **Reset a section**: each slider section (Chest, Butt, Belly, Body, Clothes) has its own
  reset button next to its name; Reset shape still resets everything.

The first Start after the update builds the game files again, which takes a few minutes.

All changes from 0.9.17 to 0.9.24 remain included.
