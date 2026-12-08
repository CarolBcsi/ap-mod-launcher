## AP Mod Launcher 1.1.1

On 0.9.22 or newer, press **Update** in the banner at the top of the launcher. On 0.9.21
or older, download `AP-Mod-Launcher-1.1.1.zip` and drag your launcher **folder** onto
`Update existing install.bat` in it.

- **Start failed after a game update with "The game has not finished updating"** even
  though the game was up to date. Game updates can move a character's files to a new game
  file and leave the old one on disk. The launcher then reused edits it had built from
  the old file, which the game no longer reads. Now a saved build is used only while its
  game files are still the ones the game uses. Otherwise the edit is built again, once.
- **Start sent a pack's edits as My edits** ("Edit not found in the pack My edits").
  After Start, after the game closed, or when you switched packs just as the window came
  back into focus, the launcher quietly switched back to My edits while still showing
  your pack. It now stays on the pack you chose, and Start always sends the pack whose
  edits you see.
- **Updating with `Update existing install.bat`** failed with "Cannot create a file when
  that file already exists" when `AP Mod Launcher.exe` was dropped onto it instead of
  its folder. The exe now works too. Anything else dropped on it gets a message saying
  which folder to drop.

All changes of 1.1.0 remain included.
