# AP Mod Launcher: development notes

AP-Modding is a cosmetic 3D mod toolkit for the PC release of Azur Promilia:
export a character to Blender, reshape the body with natural sliders, remove
parts, add jiggle zones and preview them on the game's own animations, then
write the result into the game files as a patch with a full backup and
one-command restore. It is a file patch applied while the game is closed; it
does not inject into or interfere with the running game or its anti-cheat.

Body edits are limited to the supported characters (`characters.SUPPORTED_BODY_TYPES`).

This repository is separate from AP-AutoTranslate. It does not contain game
assets or generated exports; mods store only differences from the original.

## Workflow

```powershell
# once: index the client (about 10 minutes) and build the catalog
apmod build-catalog workspace\catalog-1.0.2-3219598.jsonl

apmod characters                 # supported characters and their parts
apmod export 108001              # -> workspace\exports\char_108001.glb
blender --background --factory-startup --python blender\open_character.py `
  -- workspace\exports\char_108001.glb workspace\exports\char_108001.blend
apmod motions 108001             # game animations for the Blender preview
```

### Character library

```powershell
apmod prepare list           # playable characters, their skins, locked body types
apmod prepare all            # every supported playable character and skin
apmod prepare 108001         # one character (id or name), e.g. after an update
apmod prepare all --rename   # after editing workspace\characters\names.json
```

This writes `workspace\characters\<Name> (<id>)\<name>_<outfit>.blend` (with
"Start shaping" done and every slider and jiggle zone checked on that body) and
the character's own game animations in `motions\`. Export mod writes to
`workspace\mods`. Playable means the character has combat animations (NPCs
don't); unsupported body types are skipped.

### Presets

In Blender, **Presets** saves the body sliders, skirt length, jiggle zones and
physics of the open character (`workspace\presets\<name>.json`) and applies a
preset to another character. To give every character the same buff:

```powershell
apmod preset <name> all --export     # apply to every prepared character, export mods
apmod preset <name> Terara Mitty     # only some characters (names or ids)
```

Fine-tune single characters afterwards in Blender and use **Export mod** again.

### Packs and groups

`src\ap_modding\packs.py`: a pack is a set of edits of its own. "My edits" is
`workspace\mods` + `workspace\edits`; every other pack has `workspace\packs\<pack>\mods`,
`\edits` and `pack.json` (its groups). The launcher passes `--pack` with every call;
`apply` records the pack in the build's selection, `edit` opens the editor with the
pack's folders and `--pack-file`.

- Settings are read and set in background Blender (`blender\edit_settings.py`: `read`,
  `changes` = only the values named, `preset` = everything), several edits at once;
  edits made from one .blend run one after another.
- A group: a template edit and members. A member that has not had the template yet gets
  all of it; the others get only what changed in the template since the last update
  (`sent` snapshot, `synced` members), so their own tweaks stay.
- Change for all (`launcher_api change-all`, settings on stdin) and the editor's
  **Apply to other edits** (changes since the edit was opened) send partial settings.
- Builds: `selection.build_selection` builds the edits without a valid cache in
  parallel processes first (`build_workers`: cores and free memory). Caches are by
  edit name in My edits and by folder in other packs, and each also carries a content
  key without the name, date and .blend path, so a pack's copies reuse the builds of
  their originals (`remember_contents` when a pack is made).

In Blender, install `blender\ap_mod_tools.py` (Preferences > Add-ons > Install
from Disk), open the .blend, press N and use the **AP Mod** tab:

- **Chest / Butt / Belly / Body**: shape sliders. Chest: size (0 = flat to 2.2; the
  **Larger** toggle allows more; below the game's size the breast shrinks towards the
  chest wall under it: near 1 evenly in every direction, flattening more and more towards
  0. The wall is measured straight out of the upright chest from what lies on the body: a
  curved surface under the breast, the body's own surface around it. Clothes keep their
  distance above the skin and layers keep their order, `keep_layers`), softness, lift,
  depth, roundness (depth and roundness also shape a smaller breast), fullness, spread,
  spacing, height.
  Belly: size, softness, apron, crease, navel, sag, width, height, fold height, roll and
  roll height. Butt: size, upper, lift. Hips, thighs (each thigh is the skin its own leg
  carries, so touching thighs never mix), waist. Sliders can be typed beyond their drag
  range (`LIMITS` in `ap_mod_tools.py`). Skin, clothes and accessories lying on each other
  move together, and accessories (belts, ropes, bags) ride on the surface they lie on.
  Hair, ears and tails are never reshaped, loose cloth follows the body under it, small
  ornaments (bells, bows, talismans) move as one, and hanging pieces are pushed out of the
  grown body. `blender/validate_character.py` checks every slider on a character.
- **Clothes**: skirt length (0.1 to 2; the skirt is scaled from its top edge, so 0.1 leaves
  a tenth of it, and nothing rises above that edge; the game's skirt physics bones are
  scaled by the same per-bone factors, `skirt_factors` in mod.json; a bell hanging on a
  skirt chain keeps its place),
  **Hide skirt** (Blender only, to watch the body move) and **Remove skirt / tail in game**
  (also when they are part of the outfit mesh). Sliders that cannot change the opened
  outfit are left out (`slider_shown`): skirt length without skirt chains of more than one
  bone, the belly roll on a belly with no front to crease.
- **Accessories**: every mesh of the outfit (untick to remove it), and under meshes that
  hold several separate pieces (Luruka's ears in her cloak's mesh) each piece on its own.
  A removed piece is hidden in Blender and removed in the game by the mod builder
  (`remove_pieces` in mod.json: every triangle of a vertex hanging at least 30% on the
  piece's bones).
- **Jiggle zones**: bust, butt, belly and thighs. The jiggle is anchored to the bones
  that already carry the flesh (for example the leg's twist and adjust bones; the
  breast bones for the bust, which then jiggles on top of the game's own chest
  physics), so without jiggle the body moves exactly like the game's own skinning and
  the flesh only shakes in place on top of it.
- **Physics**: settings per part (chest, bust, butt, belly, thighs): firmness,
  damping, max travel, sway, strength and gravity, plus a limit for one
  direction per zone (up/down, front/back or side to side) and **Impact reach**
  (a lever: the point that feels the motion sits further out along the leg, so
  each footstep gives firm flesh a short strong shake instead of a slow sway;
  thighs and butt default to this impact style; thighs also have **Up/down
  shake**, which adds a bounce visible from the front). A readout shows how many times
  per second the part shakes and how fast it settles. Each zone gets its
  own spring component in the game; chest settings are the game's own chest
  component, which also moves the ears. **Strong test** makes a part very
  visible for checking in the game.
- **Motion preview**: the game's own animations (walk, run, jumps, character
  poses; loaded automatically from the motions folder) and procedural tests
  (bounce, hip sway, landing, sudden stop, hop, twist). The preview computes the
  game's physics steps (90 per second, same damping, strength and limits), and
  **Speed** plays it in slow motion without changing the result. While it plays,
  changed physics settings, zones, motion or speed show up after a moment, and the
  physics panel shows how far the selected part moves in that motion.
- **Parts**: untick a mesh to remove it (a mesh deleted in Blender is removed
  too). **Export mod** writes `workspace\mods\<name>`.

The game's own physics show only 20% of their simulated movement and the chest
uses heavy damping (0.3 per step, 0.1 sway), which is why its jiggle is subtle.

### Launcher

Build the launcher window once (it uses the C# compiler that comes with Windows):

```powershell
powershell -ExecutionPolicy Bypass -File launcher\build.ps1   # -> AP Mod Launcher.exe
```

**AP Mod Launcher.exe** (or **AP Mod Launcher.bat**):

- **Your edits**: switch on the edits (model mods) to load; one per outfit. The pencil
  reopens an edit in the editor.
- **English translation**, applied one of two ways: **Game files** (the translation
  database in `translation\`, patched into the game files) or **In-game** (the same
  translation in our English DLL, loaded into the game, see below). **Remove skirts / tails
  on every edit**. Settings > Translation shows the database version, downloads newer
  ones with their lore book (at start and with **Check now**; from ph1st's repository or
  the **Source** the player sets: `translation_db.source_url`), has **Scan game text**,
  and a translator (Claude, ChatGPT or a local model, DeepL, Google) with **Translate
  missing lines**: a language model first reads the new lines into the lore book
  (`translators.read_new`, kept in `workspace\translation\lore-local.jsonl`), then
  translates them with it (`docs/TRANSLATION_PLAN.md`).
- **Start** (or **Apply & Start** when the choice changed) patches the game files
  (with backup) and starts the game normally. Settings has **Restore original game
  files**, the folders, the log and the background picker.
- **Edit a character**: choose a character outfit and select **Edit**. The editor is
  Blender reduced to one view and the AP sliders (`blender\ap_editor.py`): right drag
  rotates, left drag pans, the wheel zooms; body, clothes, jiggle, a test animation,
  presets and **Save** (Ctrl+S). Saved edits go to `workspace\edits` and appear in
  the launcher. A character that is not prepared yet is prepared from the game first.

The backgrounds are the characters' art from your own game files
(`workspace\launcher\backgrounds`, saved by `python -m ap_modding.launcher_api art`).
The window's design is adapted from kowa-lski's English patch launcher
(<https://gitlab.com/kowa-lski/azur-en-patch>, GNU AGPLv3); the `launcher` folder is
under that licence, the rest of the project stays MIT.

**In-game English** (`src/ap_modding/english_dll.py`, the DLL in `dll\`): our fork of the
Azur EN Patch by kowa-lski (GNU AGPLv3; `dll\NOTICE` lists the changes), one DLL that hooks
the game's text functions while the game runs, so the game files stay original. Its English
is the launcher's translation database, not a table built into it:

- `tools\build_release.py` tests and builds it with Zig 0.16 (`zig build test`, `zig build
  dll -Doptimize=ReleaseSmall` in `dll\`; a copy of Zig is in `build-tools\`) and ships
  `english-dll\`: `ap-english.dll`, 3dmloader.dll (XXMI-Libs-Package v1.3.3, pinned by its
  SHA-256), the licences, the complete source (`ap-english-source.zip`) and `ingame.json`
  (both files' SHA-256 and the game build the DLL supports).
- `apply --english-dll` checks both files against `ingame.json` and prepares
  `workspace\english-dll\run\`: the DLL, the loader and the translation as the DLL reads
  it, written from the database and this PC's local lines (`ap-english-jp.bin`, the
  account screens in `ap-english-native-jp.bin`, live lines in `ap-english-live-jp.bin`;
  the catalog format is in `dll\src\english-jp.zig`). The catalogs are written again only
  when the translation's fingerprint changes. Every Start also removes what launchers
  before 1.0 kept in `workspace\english-dll\` of the Azur EN Patch (its downloads and
  unpacked releases, `english_dll.retire_azur_en_patch`).
- The game wants administrator rights: its protection shell (`AzurPromiliaJPBase.dll`,
  TenProtect) restarts a game started without them with `runas` and ends the first
  process, and a DLL loaded into that first process is lost. So `apply ... --launch` runs
  `AP Mod Launcher.exe --english-start <game> <result> <progress>` with ShellExecuteEx
  `runas` (`english_dll.run_elevated`, one Windows prompt). That copy (`EnglishStart` in
  `App.cs`) runs `launcher_api english-start`: it checks the prepared DLL again, starts
  the game, finds its process by the exe's full path and calls `Inject(pid, dll, 15)` of
  3dmloader.dll (XXMI's direct mode). Progress lines and the result come back through two
  files in `workspace\launcher`.
- If the prompt is declined or the step fails, the game is started normally, in Japanese.
  If the game moves to a new process, the DLL is loaded into the new one (up to three).
  The launcher checks whether the game runs in the process list, not through a process
  handle (the anti-cheat can take a handle's rights away). The DLL writes
  `ap-english-status-<pid>.json` (ready, or an error code such as `UnsupportedClient` or
  `TranslationMissing`), `ap-english.log` and `ap-english-missing.utf16` (text it found no
  English for) beside itself. A problem never fails the start.
- Live translation (Settings > Translation, off by default): after a start with the DLL,
  the window runs `launcher_api live-translate` (`english_dll.live_session`) until the
  game closes. It translates what the DLL lists with the chosen translator, keeps it in
  `workspace\translation\live.jsonl` and rewrites the live catalog, which the DLL reads
  again within two seconds; such a line is English the next time the game shows it (the
  DLL does not redraw text on screen, so dialogue, shown once, stays Japanese).
- The DLL supports one client revision (`dll\src\text_compatibility.zig`); a game update
  that changes the game's code needs its addresses updated (`dll\README.md`).
- The game's anti-cheat (ACE) could detect an injected DLL; the In-game choice's tooltip
  says so (no prompt). F9 switches English/Japanese in the game.

**Start** patches the game files and starts the game; when the game closes, the launcher
puts the original files back (and does so at its next start if it was closed while the game
ran). Update the game only with the official launcher, never while it runs from here.

**Packs the game has not downloaded yet.** A resource update can replace a pack under the
same name. The new manifest is on disk at once, but the game downloads some of the new
packs only at its next start. Until then the file in `BundleFiles` is the old one.

- `PatchSet.splice` checks each pack's size and CRC32 against the original manifest's pack
  record before splicing. A pack that does not match raises `GameNotUpdated`, which says
  how to let the game finish its download.
- The index records each pack file's size (`file_size`, catalog table `packfile`).
  `reconcile_index` and `catalog_current` therefore read a pack again once the game has
  replaced it.
- `splice_pack` accepts bytes that no bundle refers to (gaps) and leaves them out.

**Launcher updates** (`src/ap_modding/selfupdate.py`, `SelfUpdate` in `launcher/App.cs`):

1. At start (Settings > Launcher updates, on by default) `launcher_api update-check` asks
   `api.github.com/repos/ph1-st/ap-mod-launcher/releases/latest` for the newest release. It
   sends no account and no personal data. A newer version shows the **Update** banner. Only
   an installed release (one with `release.json`) can update itself.
2. **Update** runs `update-prepare`. It loads the new release's file list
   (`AP-Mod-Launcher-<v>-release.json`) and compares it with the installed `release.json`.
   A listed file that is missing or has another size on disk counts as changed.
3. It downloads `-update.zip`, which holds every program file except `python/` and
   `blender/app/`. When one of those runtimes changed it downloads the full zip instead.
4. It unpacks only the changed files into `.ap-update/files`, checks each file's size and
   SHA-256 against the list, and writes `.ap-update/plan.json` (files to place, files to
   retire). The program and the workspace are not touched. A failure removes
   `.ap-update`.
5. The launcher copies its exe to `%TEMP%`, starts the copy with
   `--apply-update <root> <pid>` and closes.
6. The copy waits for the launcher to exit, then moves every target into
   `.ap-update/backup` and the staged file into place, checking the hash again. It retires
   obsolete files the same way and replaces `release.json` last. Locked files are retried
   for 10 s.
7. On any failure it undoes every step in reverse and starts the old launcher. If a file
   cannot be put back, the originals are kept in `.ap-update-kept-<time>`. On success it
   deletes the stage and starts the new launcher. Either way it notes the result in
   `launcher.log`. `--quiet` (tests) skips the message and the restart.

### Release

```powershell
python tools\build_release.py   # version.py -> dist\AP-Mod-Launcher-<version>(.zip)
```

One folder with the launcher, a standalone Python with the dependencies, the mod tools, the
editor scripts, a portable Blender, the English translation and `tools\release\README.txt`.
No character models or other game assets: the first start indexes the player's own game
(`launcher_api setup`) and each character is built from it on its first Edit.

The build writes three files to `dist`:

- `AP-Mod-Launcher-<v>.zip`: the full release.
- `AP-Mod-Launcher-<v>-update.zip`: everything except `python/` and `blender/app/`, for the
  launcher's own updates.
- `AP-Mod-Launcher-<v>-release.json`: the release's file list.

The Python runtime is pinned (`PYTHON`, `RUNTIME` in `build_release.py`), and the build
strips the per-build `Scripts\*.exe` launchers. As a result `python/` stays byte for byte
the same between releases and updates use the small zip. Change the pins only on purpose:
the next update then downloads the full zip once. Publish all three files, in this order:

```powershell
python tools\publish_release.py --asset dist\AP-Mod-Launcher-<v>-release.json `
  --asset dist\AP-Mod-Launcher-<v>-update.zip --asset dist\AP-Mod-Launcher-<v>.zip
```

`publish_release.py` keeps a new release as a draft until every file is uploaded. The
launchers' update check only sees published releases.

The older Tk launcher is still there: `apmod gui`. Tick the model mods and,
optionally, **English** (the launcher's translation database, in the game
files), then **Apply & Launch**. Applying a different
selection builds it first (from the original files) and then swaps it in;
**Restore originals** undoes everything. Only one mod per outfit can be
ticked. New exports appear in the list automatically. **Remove skirts** and
**Remove tails** take them off every applied mod (`--remove-skirts`,
`--remove-tails` on the command line).

The same from the command line:

```powershell
apmod mod build workspace\mods\<name> [more mods] [--english]   # stage only
apmod mod install workspace\mods\<name> [--english]             # build + install
apmod mod status
apmod mod restore                         # always before a game update
apmod launch
```

## Quick start

```powershell
cd D:\AP-Modding
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"

apmod --game-root "C:\Games\YostarGames\AZUPRO_JP" inspect
```

To inspect a specific Unity bundle without exporting it:

```powershell
apmod probe-bundle `
  "C:\Games\YostarGames\AZUPRO_JP\AzurPromiliaJP_Data\.res\default_package\BundleFiles\BUNDLE_FILE.r"
```

`AP_GAME_ROOT` may be set instead of passing `--game-root` every time.

## Proposed workflow

```text
installed client (read-only)
        -> asset catalog and dependency graph
        -> reference export (glTF)
        -> Blender editing
        -> rig/material/LOD validation
        -> standalone preview
        -> .apmod delta package
        -> transactional apply or restore
```

An `.apmod` package should contain only original user work, metadata, and the
minimum binary delta needed to reproduce an edit. It must not redistribute the
game's original meshes, textures, audio, or other assets.

## Roadmap

### 1. Asset catalog

- Parse package manifests and map logical asset paths to bundle files.
- Find character prefabs, `SkinnedMeshRenderer` objects, avatars, animations,
  materials, textures, shaders, LOD groups, cloth, and secondary-motion data.
- Produce a stable character/dependency report keyed by client version and file
  hashes.

### 2. Blender round trip

- Export a selected character to glTF with skeleton, skin weights, blendshapes,
  material slots, and reference textures.
- Provide a Blender add-on that retains AP asset identifiers in custom
  properties.
- Re-import a modified mesh without changing animation bindings.

### 3. Validation and preview

- Check bone names, bind poses, weight limits, blendshape names, vertex limits,
  material slots, LOD ordering, and bounds.
- Keep gameplay colliders and gameplay data outside the editable surface.
- Preview the result with representative animations in a standalone Unity
  viewer before creating a patch.

### 4. Mod format and patch transactions

- Define a versioned `.apmod` manifest and content-addressed payloads.
- Restrict the format to cosmetic mesh, texture, and material changes.
- Require exact source hashes before applying a delta.
- Back up every target, apply atomically, verify the result, and support a full
  restore before launcher repair or game updates.
- Reject executable, metadata, account, economy, unlock, skin-entitlement, and
  gameplay-table changes.

### 5. Compatibility research

- Measure what the official launcher repairs or replaces.
- Keep runtime injection and anti-cheat interference out of scope.
- Treat live-client use as experimental unless the publisher provides an
  approved modding path.

## Repository layout

```text
src/ap_modding/
  installation.py   installed-client discovery and paths
  mmap_container.py read-only MMap container access
  metadata.py       current client metadata access and bundle-key recovery
  unity_access.py   UnityPy setup and bundle summaries
  unitycn.py        byte-exact read/write of the client's encrypted bundles
  yoo_manifest.py   YooAsset catalog parsing and pack splicing
  catalog.py        asset path / CAB -> bundle lookup (SQLite)
  assets.py         object loading across bundles
  characters.py     character -> parts, supported body types
  export_gltf.py    character export to .glb (skeleton, skin, textures)
  anim.py           AnimationClip decoding for motion previews
  modbuild.py       apply a mod to every detail level, stage patched packs
  patchset.py       combine changes from several sources into one install
  translation_db.py the translation database (translation\ in the repository) and its
                    lore book (lore\): format, the copy in use (shipped or downloaded,
                    from ph1st's or another source), local lines, updates
  textscan.py       every Japanese line of the game, as the game stores it; coverage
  translators.py    translators for missing lines (Claude, OpenAI-style, DeepL, Google):
                    the lore book and what this PC read into it, keys stored with DPAPI,
                    checks, workspace\translation\local.jsonl and lore-local.jsonl
  english.py        English in the game files: game text, menu labels, start-up
                    messages, account screens (from the database)
  english_dll.py    the In-game English: our DLL (dll\) prepared with the translation,
                    loaded into the game after it starts; live translation
  selection.py      build any combination of mods + English (in parallel, cached)
  packs.py          packs of edits, groups with a template, Change for all
  installer.py      install with backup, status, restore, launch
  launcher_api.py   back end of the launcher window (launcher\App.cs)
  launcher.py       the simple Tk launcher
  cli.py            `apmod` commands
blender/
  open_character.py headless .glb -> ready-to-edit .blend
  ap_mod_tools.py   Blender add-on: sliders, jiggle zones, preview, export
tests/               synthetic unit tests; no game assets
```

## Development rules

- The installed game is read-only during research and tests.
- Fixtures and tests must not contain copyrighted game assets.
- Never distribute original client content or recovered keys in reports.
- Every future write operation must support dry-run, backup, verification, and
  restore.
- Cosmetic changes must remain separate from gameplay systems and entitlements.

