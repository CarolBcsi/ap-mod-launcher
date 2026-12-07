"""Read or change the settings of a character .blend in the background (packs, groups,
Change for all, the editor's Apply to other edits).

Run headless:
  blender --background --factory-startup CHAR.blend --python blender/edit_settings.py
      -- ap_mod_tools.py read
      -- ap_mod_tools.py changes CHANGES.json NAME MODS_DIR [--save-as EDIT.blend]
      -- ap_mod_tools.py preset PRESET.json NAME MODS_DIR [--save-as EDIT.blend]
read: prints "AP SETTINGS {json}" (the preset data of this character).
changes: sets only the values in CHANGES.json (a partial preset), the rest stays.
preset: sets everything to the preset (a group's template), as Apply preset does.
Both then save the .blend (or a copy at --save-as, e.g. a new edit made from a library
character) and export the edit NAME into MODS_DIR. "AP FAILED ..." on errors.
"""

import importlib.util
import json
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1 :]
addon_path, mode = args[:2]
spec = importlib.util.spec_from_file_location("ap_mod_tools", addon_path)
tools = importlib.util.module_from_spec(spec)
sys.modules["ap_mod_tools"] = tools
spec.loader.exec_module(tools)
tools.register()
bpy.context.preferences.filepaths.save_version = 0  # no .blend1 copies
scene = bpy.context.scene

if mode == "read":
    if not scene.ap_ready:
        print("AP FAILED this file is not set up for editing")
        sys.exit(1)
    print("AP SETTINGS " + json.dumps(tools.preset_data(scene)))
    sys.exit(0)

if mode not in ("changes", "preset"):
    print(f"AP FAILED unknown mode {mode}")
    sys.exit(1)
source, name, mods_dir = args[2:5]
save_as = args[args.index("--save-as") + 1] if "--save-as" in args else None
if not scene.ap_ready and bpy.ops.ap.setup_shaping() != {"FINISHED"}:
    print("AP FAILED no game character in this file")
    sys.exit(1)
tools.migrate_zones()
with open(source, encoding="utf-8") as fh:
    data = json.load(fh)
if mode == "changes":
    tools.apply_changes(scene, data)
else:
    tools.apply_preset_data(scene, data)
scene.ap_mod_name = name
if save_as:
    bpy.ops.wm.save_as_mainfile(filepath=save_as)
else:
    bpy.ops.wm.save_mainfile()
out, manifest = tools.export_mod(name, mods_dir)
print(f"AP {name}: saved and exported ({len(manifest['edits'])} meshes)")
