## AP Mod Launcher 1.0.1

The translation now comes with its lore book, and translating new lines works the way the
translation was made.

On 0.9.22 or newer, press **Update** in the banner at the top of the launcher. On 0.9.21
or older, download `AP-Mod-Launcher-1.0.1.zip` and drag your launcher folder onto
`Update existing install.bat` in it.

### The lore book comes with the translation

- The translation database now includes its **lore book** (folder `translation/lore` of
  the launcher's GitHub repository): the whole story and everything that happens in it,
  every character and how they speak, the world, and over 18,000 names with their English.
  Claude Opus 5.5 wrote it by reading all of the game's Japanese text. The launcher
  downloads it with every new version of the translation.
- **Translate missing lines** with Claude, ChatGPT or a local model now works the way the
  translation was made: it first reads the new lines into the lore book (new names, the
  story they tell, new characters and places), then translates them with it. A local model
  gets the parts of the lore book its lines need. The cost shown before you start includes
  the reading. Live translation uses the lore book too.
- Your new lines and what they added to the lore book stay on your PC
  (`workspace\translation\local.jsonl` and `lore-local.jsonl`) and are used from the next
  Start. To share them with everyone, send both files to the launcher's GitHub repository
  (an issue or a pull request); once they are merged, every launcher downloads them.
- **Source** (Settings > Translation): download the translation and its lore book from
  another GitHub repository with the same folder (`owner/name`), or from any https://
  address. Empty means ph1st's. So the translation can go on whoever keeps it.

### Live translation

- A live line shows in English the next time the game shows that text: open the menu,
  window or quest again. Dialogue is shown only once, so live translation does not help
  there; translate new story beforehand with **Scan game text** and **Translate missing
  lines**. The launcher now says so under the switch.

All changes of 1.0.0 remain included.
