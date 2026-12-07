# AP Mod Launcher

Edit the playable characters of **Azur Promilia (JP)** in a simplified Blender and play
in English. Your edits are patched into the game files when you press **Start**, and the
original files are restored when the game closes. Nothing is loaded into the running game,
unless you choose the In-game English.

## Download

Download the [latest release](https://github.com/ph1-st/ap-mod-launcher/releases/latest)
for Windows 10/11. Extract it to a writable folder and run `AP Mod Launcher.exe`.
Python, a portable Blender, the editor, and the English (both ways) are included.
Characters are built from your installed game; no game models are distributed.

From 0.9.22 on, the launcher updates itself. When a new release is out, a banner at the top
shows **Update**. Press it to download only the changed program files, check every file and
restart. The launcher's check asks GitHub for the latest release and sends nothing about
you. You can switch the check off under Settings > Launcher updates.

To update 0.9.21 or older, extract the new release to a temporary folder. Then drag the
existing launcher folder onto `Update existing install.bat`.

Either way, only changed program files are replaced. Everything under `workspace` is
preserved: prepared characters, edits, mods, presets, backgrounds and settings.

## What it does

- **Character editor**: natural body sliders, capability-aware skirt/tail controls,
  jiggle physics, safe previews of the game's animations, and reusable presets. Bodies
  01-03 use a geometry-based chest rig when the game model has no breast bones.
- **English translation**, applied one of two ways:
  - **Game files**: the launcher's translation database ([translation/](translation/),
    by acedus and phist_, with the game's own English for start-up messages and account
    screens) patched into the game text, menus, buttons, start-up messages, and account
    and payment screens. The database comes with the lore book it was made with (the
    whole story, every character and how they speak, the world, every name), and the
    launcher downloads each new version of both from this repository by itself, or from
    another source you choose. **Scan game text** lists the lines it does not have yet,
    and a translator of your choice fills them on your PC: Claude, ChatGPT or a local
    model first read the new lines into the lore book, then translate them with it (the
    way the database was made); DeepL and Google translate line by line. Keys are stored
    encrypted for your Windows account. Your new lines and lore can be sent in here, so
    every launcher gets them.
  - **In-game**: the same translation in the launcher's own English DLL ([dll/](dll/), a
    fork of the [Azur EN Patch by kowa-lski](https://gitlab.com/kowa-lski/azur-en-patch)),
    loaded into the game while it runs; the game files stay original. It also covers
    text the game puts together itself, and with **live translation** it sends lines
    the translation lacks to your translator while you play; such a line shows in English
    the next time the game shows it (so not for dialogue, which is shown once).
    The launcher starts the game as administrator, as the official launcher does
    (Windows asks once per start), and loads the DLL (DLL injection, as XXMI mods are
    loaded). Anti-cheat software may detect a DLL loaded into the game; use it at your
    own risk.
- **Packs and groups**: a pack is a set of edits of its own (switch packs with the arrows
  next to its name), for example a mild one and a strong one. A **group** gives many
  characters of a pack the settings of one template edit (for example one group per body
  type); later changes of the template reach the members without undoing their own tweaks.
  **Change for all** sets a few chosen settings (say, chest damping) in many edits at
  once, and the editor's **Apply to other edits** sends what you changed in one edit to
  others. Start builds several edits at a time and only those that changed.
- **Character Transparency**: one global switch keeps every character visible when the
  camera looks up, including characters not available in the editor.
- **Performance overlay** (off by default): FPS, CPU/GPU load, and temperature in a
  separate window. Anti-cheat software may detect overlays; use it at your own risk.

## How to use it

1. On first start, choose `AzurPromiliaJP.exe`. The launcher reads the game files and
   prepares editable characters. This initial setup takes about 15 minutes once.
2. Pick an alphabetically sorted character and outfit, press **Edit**, change the sliders,
   name the edit, and press **Save**.
3. Enable the edits and options you want, then press **Start**. Keep the launcher open so
   it can restore the original files when the game closes.
4. Optional: **New pack** copies the ticked edits into a pack of their own; **Groups**
   and **Change for all** change many edits at once.

Launcher-only updates do not rescan the game or rebuild the character library. A scan is
required only after the installed game data changes.

## Game updates

Always update the game with the official launcher while it is not running through AP Mod
Launcher. On the next start, changed game data is indexed and affected characters are
rebuilt. Existing edits and presets stay in the workspace.

## Safety and scope

The launcher changes files only while the game is closed. It creates patched copies,
keeps the originals, and restores them after play. It does not change gameplay systems or
modify entitlements. Its only code in the game is the In-game English DLL, and only when
the player chooses it. The publisher has not approved these tools;
use them at your own discretion.

## Building from source

Requirements: Windows, [uv](https://docs.astral.sh/uv/), and Blender 5.3.

```powershell
uv sync --extra dev
uv run pytest
powershell -ExecutionPolicy Bypass -File launcher\build.ps1
uv run python tools\build_release.py
```

The public source checkout includes the translation database the launcher ships
([translation/](translation/)); [docs/TRANSLATION_PLAN.md](docs/TRANSLATION_PLAN.md)
describes where it is going. Development details are in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Licence and credits

The mod tools are [MIT](LICENSE). The launcher window (`launcher/`) is adapted from
[kowa-lski's Azur Promilia English patch launcher](https://gitlab.com/kowa-lski/azur-en-patch)
and is GNU AGPL v3 ([launcher/LICENSE](launcher/LICENSE)). Translation by acedus (acedy)
and phist_ (ph1st). The In-game English DLL ([dll/](dll/)) is a modified version of the
Azur EN Patch by kowa-lski (GNU AGPL v3, see [dll/NOTICE](dll/NOTICE)), loaded with
3dmloader from [XXMI](https://github.com/SpectrumQT/XXMI-Libs-Package) (GNU GPL v3). Blender is
distributed under the GPL. Azur Promilia and its content belong to their respective owners.
