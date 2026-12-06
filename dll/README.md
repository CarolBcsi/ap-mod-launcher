# In-game English DLL (ap-english.dll)

The DLL the AP Mod Launcher loads into the game for its **In-game** English: it hooks the
game's text functions while the game runs, so the game files stay original. Its English is
the launcher's translation database (`../translation/`), which the launcher writes beside
the DLL before every start; text it finds no English for is listed for live translation.
See `src/ap_modding/english_dll.py` for the launcher's side and `NOTICE` for where this
comes from (a fork of the Azur EN Patch by kowa-lski, GNU AGPLv3).

## Build

Zig 0.16.0 (`../build-tools/` holds a copy; https://ziglang.org/download/):

    zig build test                          # the catalog and display checks
    zig build dll -Doptimize=ReleaseSmall   # zig-out/bin/ap-english.dll

`tools/build_release.py` does both and ships the DLL with 3dmloader, the licences and this
source in `english-dll/`.

## Files beside the DLL

| File | Written by | What |
|---|---|---|
| `ap-english-jp.bin` | launcher | the game's text (catalog format in `src/english-jp.zig`) |
| `ap-english-native-jp.bin` | launcher | the account and payment screens |
| `ap-english-live-jp.bin` | launcher | lines translated while the game runs (read again when it changes) |
| `ap-english-missing.utf16` | DLL | text without English, UTF-16LE, each ended by a 0 unit |
| `ap-english-status-<pid>.json` | DLL | whether the text hooks went in |
| `ap-english.log` | DLL | what happened |

## Game updates

The DLL supports one client revision (`src/text_compatibility.zig` checks the game
functions it hooks by their first bytes; JP 1.0.2, revision 3273853 today). When a game
update changes the game's code, the addresses in `src/text_compatibility.zig`,
`src/ui_english.zig` and the other `jp_*.zig` files must follow; until then the DLL refuses
to start and the launcher's Game files English still works.
