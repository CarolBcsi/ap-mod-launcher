AP Mod Launcher - Azur Promilia (Japanese PC client)
====================================================

Edit the body shape, jiggle, skirt and outfit of the playable characters and play
in English. Your edits are patched into the game files when you press Start and the
original files are put back when the game closes. Nothing is loaded into the running
game, unless you choose the Azur EN Patch as your English translation (see ENGLISH).


FIRST START
1. Update the game with the official launcher.
2. Extract this zip to a folder you can write to (for example D:\AP-Mod-Launcher,
   not Program Files).
3. Run "AP Mod Launcher.exe". Windows may warn that the app is unknown:
   choose "More info" > "Run anyway".
4. Choose AzurPromiliaJP.exe in your AZUPRO_JP game folder.
5. The first start gets everything ready once: it reads the game files and builds every
   character for the editor (about 15 minutes; the backgrounds appear right away and the
   launcher shows how far it is).


UPDATING THE LAUNCHER
The launcher updates itself. When a new version is out, a banner at the top of the
launcher says so. Press Update. The launcher then:
- downloads only the program files that changed and checks every one;
- closes, puts the files in place and starts again, usually within a minute.
If anything goes wrong, nothing is changed. The workspace folder is never touched: it
holds your prepared characters, edits, mods, presets, backgrounds and settings. A
game-file scan or character rebuild only happens when the game itself changed.
Settings > Launcher updates shows your version. There you can switch off the check at
start, or press Check now. The check asks GitHub (github.com/ph1-st/ap-mod-launcher) for
the latest release and sends nothing about you.

To update by hand instead (for example from 0.9.21 or older, which cannot update
themselves):
1. Extract the new release to a temporary folder and close AP Mod Launcher.
2. Drag your existing AP Mod Launcher folder onto "Update existing install.bat" in the
   new folder.
3. Only changed program files are replaced; the workspace folder is preserved.


EDIT A CHARACTER
1. Choose a character and outfit under "Edit a character" and press Edit.
2. The editor opens:
     right mouse drag = rotate, left mouse drag = pan, mouse wheel = zoom
     sliders on the right: Body, Clothes, Jiggle, Test animation (Space plays it)
     Presets: save a look and apply it to other characters
3. Type a name at the top and press Save (or Ctrl+S). Close the editor when done.
   The pencil next to an edit in the launcher opens it again.
4. Apply to other edits (at the bottom of the editor): the settings you changed since
   opening this edit are set in the edits you tick (or a group's members) as well;
   everything else of theirs stays.


PACKS AND GROUPS
A pack is a set of edits of its own. My edits is the first; the arrows next to the
pack's name (or the mouse wheel there) switch packs, and Start plays the pack shown.
- New pack: copies of the ticked edits (or none). Changing them leaves the other packs
  as they are, so you can keep a mild pack and a strong one.
- Groups: one edit is the template, the members get its settings (body sliders, jiggle,
  physics), e.g. one group per body type. Members can be edits of the pack or characters
  without one (they become new edits). The first update gives the members everything;
  later, Update members sends only what you changed in the template since, so a member
  you tweaked by itself keeps its other settings.
- Change for all: pick settings and values (e.g. Chest jiggle Damping 0.08) and set them
  in the ticked edits or all edits of the pack. Nothing else changes.
Start builds several edits at a time, and only edits that changed.


PLAY
1. Switch your edits on in the pack shown on the right (one edit per outfit).
2. English translation, Remove skirts, Remove tails and Character Transparency apply to
   the whole session (for the two English translations see ENGLISH below).
   Character Transparency off: all characters no longer turn see-through
   when the camera looks up at them, including characters that are not available in the
   editor yet. The first Start with it off takes a few minutes longer; later Starts are
   quick until you change your choices.
3. Press Start. Keep the launcher open (minimised is fine) while you play: when the game
   closes it puts the original files back.


ENGLISH
Switch "English translation" on and choose how it is applied:
- Game files: the launcher's own translation, patched into the game files like your
  edits. It covers the game text, the menus and buttons, the start-up messages and the
  account and payment screens. It is one database on GitHub
  (github.com/ph1-st/ap-mod-launcher, folder translation), with the lore book it was
  made with (the whole story, every character and how they speak, the world, every
  name). When a new version is out, for example after a game update, the launcher
  downloads it with its lore book by itself when it starts. Settings > Translation shows
  the version; there you can switch that off or press Check now, and choose another
  Source (another GitHub repository with the same folder, or an https:// address). Lines
  a game update adds stay Japanese until a new version has them, or until you translate
  them yourself (TRANSLATING NEW LINES below).
- In-game: the same translation, loaded into the game while it runs by the launcher's
  own English DLL (english-dll folder; a fork of the Azur EN Patch by kowa-lski). It also
  covers text the game puts together itself (numbers filled in, names joined) and, with
  live translation, new lines (below). When you press Start, the launcher starts the game
  and loads the DLL into it (DLL injection, the way XXMI mods are loaded); the game files
  stay original. The game runs as administrator (the official launcher starts it that way
  too), so Windows asks once per Start whether AP Mod Launcher may make changes: choose
  Yes. F9 switches between English and Japanese while you play. The DLL is made for one
  game build and leaves the game Japanese on any other; a launcher update follows game
  updates (Game files keeps working meanwhile). Its log is
  workspace\english-dll\run\ap-english.log.
  WARNING: the game's anti-cheat (ACE) could detect a DLL loaded into the game. Use it
  at your own risk.


TRANSLATING NEW LINES
Settings > Translation > Scan game text reads every Japanese line of the game (about a
minute; nothing is changed) and lists the ones the translation does not have yet.
Choose a translator below it to translate them on this PC:
- Claude (an Anthropic API key), or ChatGPT or any server with the OpenAI chat API,
  including local models: Ollama (http://localhost:11434/v1), LM Studio
  (http://localhost:1234/v1) or llama.cpp. They work the way the translation was made:
  first they read the new lines into the lore book (new names, the story they tell, new
  characters and places), then they translate every line with the lore book, the lines
  around it and the translation's names. A local model gets the parts of the lore book
  its lines need.
- DeepL or Google Translate (Cloud Translation API key): line by line.
Press Save, then Translate missing lines: the launcher first says how many lines (and
for Claude about what it costs) and sends nothing until you agree. The English is kept
in workspace\translation\local.jsonl and what the lines added to the lore book in
lore-local.jsonl; they fill the translation's gaps from the next Start. Every line is
checked first (tags and placeholders kept, no Japanese left). To share your lines with
everyone, send both files to the translation's GitHub repository (an issue or a pull
request). Keys are stored encrypted for your Windows account and are only sent to the
translator you chose.
Live translation while I play (In-game English only): the text the game shows without
English is sent to that translator while you play, and appears in English the next time
the game shows that text: open the menu, window or quest again. A line on screen at that
moment stays as it is, so live translation does not help with dialogue, which the game
shows once; translate new story with Scan game text and Translate missing lines. Live
lines are kept in workspace\translation\live.jsonl.


GAME UPDATES - IMPORTANT
Always update or repair the game with the official launcher, and only while the game is
not running from here. The update checks every game file; patched files could fail that
check or be downloaded again. If the launcher was closed while you played, open it once
before updating: it puts the original files back first.
After an update the launcher catches up by itself the next time it opens (or when you
press Start): it reads the new game files and builds new and changed characters again,
usually in a minute or two. Your edits are applied to the new models. The launcher's
English translation finds every line by its Japanese text, so it still applies after an
update; lines the update adds stay Japanese until a new translation version has them.
The in-game English checks the game version itself.
If the launcher says the game has not finished updating, the game still has to download
some of its files. It does that the next time it starts:
1. Switch off your edits and the English translation.
2. Press Start, or start the game from the official launcher.
3. Wait at the title screen until the download is done, then close the game.
4. Switch your edits and the translation on again and press Start.


PERFORMANCE OVERLAY
The Performance overlay switch (under your edits) shows FPS, CPU and GPU load and
temperature in the top left corner of the game window while the game is in front. It is a
separate see-through window on top of the game and reads Windows' own counters.
WARNING: the overlay is off by default. Nothing is loaded into the game, but anti-cheat
software (ACE) might detect a window drawn on top of the game (cheat overlays work that
way too). Turn it on at your own risk.
- FPS needs Windows' permission to read frame timings (the same one the Xbox Game Bar
  asks for). Press "Allow FPS" in Settings: Windows asks for admin approval once; sign
  out of Windows and back in afterwards.
- CPU temperature comes from the sensor Windows reports. On some PCs that is the
  motherboard's sensor, or there is none (then it shows -).


GOOD TO KNOW
- The characters listed under "Edit a character" are the ones that can be edited. Editing
  works on the adult-sized body models the game builds its characters on: what decides is
  the size of a character's body model, not the figure. Character Transparency applies to
  every character.
- Your edits, presets and the characters built from your game live in the workspace folder.
  Keep that folder when you move to a new version of this launcher.
- Settings (gear icon): game folder, folders, launcher log, backgrounds,
  "Restore original game files".
- Use at your own risk: the publisher has not approved modding tools.
- New versions and the source code: https://github.com/ph1-st/ap-mod-launcher


CREDITS
Translation: acedus (acedy) and phist_ (ph1st), and the game's own English for start-up
messages and account screens. In-game English: a fork of the Azur EN Patch by
kowa-lski (GNU AGPLv3; its source, licence and notice are in the english-dll folder;
loaded with 3dmloader from XXMI by SpectrumQT, GNU GPLv3). Launcher window design adapted
from kowa-lski's azur-en-patch launcher. Editor: Blender (blender.org).
See THIRD-PARTY.txt for licences.
