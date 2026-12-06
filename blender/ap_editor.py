"""AP Editor: Blender reduced to one character view and the AP sliders.

Started by the AP Mod Launcher (Edit):
  blender --factory-startup CHARACTER.blend --python blender/ap_editor.py --
      --name NAME --mods DIR --presets DIR --edits DIR [--motions DIR] [--title TEXT]

- Right mouse drag rotates, left mouse drag pans, the wheel zooms. Nothing can be selected,
  moved or deleted by accident; every other bar, menu and panel is hidden.
- The sidebar has the body sliders, clothes (skirt length, skirt/tail removal), jiggle,
  a test animation, presets and Save. Save keeps the edit as a .blend in DIR of --edits and
  writes it as an edit (mod folder) the launcher lists.
--factory-startup keeps the editor apart from the user's own Blender settings and add-ons.
"""

import argparse
import importlib.util
import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))


def _parse():
    parser = argparse.ArgumentParser()
    for name in ("name", "mods", "presets", "edits", "motions", "title"):
        parser.add_argument(f"--{name}", default="")
    return parser.parse_known_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    )[0]


ARGS = _parse()

if "ap_mod_tools" in sys.modules:
    tools = sys.modules["ap_mod_tools"]
else:
    spec = importlib.util.spec_from_file_location(
        "ap_mod_tools", os.path.join(HERE, "ap_mod_tools.py")
    )
    tools = importlib.util.module_from_spec(spec)
    sys.modules["ap_mod_tools"] = tools
    spec.loader.exec_module(tools)
    tools.register()

CATEGORY = "AP Editor"


# =========================================================================== save
class AP_OT_editor_save(bpy.types.Operator):
    bl_idname = "ap.editor_save"
    bl_label = "Save edit"
    bl_description = "Save this edit (it then appears in the launcher, ready to load in the game)"

    def execute(self, context):
        scene = context.scene
        name = bpy.path.clean_name(scene.ap_mod_name.strip())
        if not name or not ARGS.edits:
            self.report({"ERROR"}, "Type a name for the edit first")
            return {"CANCELLED"}
        if name_taken(scene, name):
            self.report({"ERROR"}, f"An edit called {name} already exists: choose another name")
            return {"CANCELLED"}
        os.makedirs(ARGS.edits, exist_ok=True)
        scene.ap_mod_name = name
        SAVING[0] = True  # Blender's save handler below must not export a second time
        try:
            bpy.ops.wm.save_as_mainfile(filepath=edit_file(name), copy=False)
        finally:
            SAVING[0] = False
        tools.export_mod(name, bpy.path.abspath(scene.ap_mod_dir))
        OWNED.add(name)
        self.report({"INFO"}, f"Saved {name}. Switch it on in the launcher to load it in the game.")
        return {"FINISHED"}


SAVING = [False]
OWNED = set()  # edit names this editor session has saved: saving them again is fine


def edit_file(name):
    return os.path.join(ARGS.edits, name + ".blend")


def same_file(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def name_taken(scene, name):
    """Another edit already has this name (its .blend or its mod folder exists, and it is
    not the file open now): saving would overwrite it."""
    if name in OWNED:
        return False
    mods = bpy.path.abspath(scene.ap_mod_dir)
    exists = os.path.exists(edit_file(name)) or os.path.exists(os.path.join(mods, name, "mod.json"))
    return exists and not (bpy.data.filepath and same_file(edit_file(name), bpy.data.filepath))


@bpy.app.handlers.persistent
def save_with_blender(filepath, *_):
    """Blender's own Save (Ctrl+S, or Save when closing the window) keeps the edit as well:
    the file is copied to the edits folder and the edit is written for the launcher. A name
    that belongs to another edit gets a number added instead of overwriting it."""
    if not isinstance(filepath, str) or not filepath:
        filepath = bpy.data.filepath
    if SAVING[0] or not ARGS.edits or not filepath or not tools.game_meshes():
        return
    edits = os.path.normcase(os.path.abspath(ARGS.edits))
    if not os.path.normcase(os.path.abspath(filepath)).startswith(edits):
        return  # saved somewhere else on purpose
    scene = bpy.context.scene
    base = (
        bpy.path.clean_name(scene.ap_mod_name.strip())
        or os.path.splitext(os.path.basename(filepath))[0]
    )
    name, number = base, 2
    while name_taken(scene, name):
        name, number = f"{base}_{number}", number + 1
    scene.ap_mod_name = name
    try:
        if not same_file(edit_file(name), filepath):
            import shutil

            shutil.copyfile(filepath, edit_file(name))
        tools.export_mod(name, bpy.path.abspath(scene.ap_mod_dir))
        OWNED.add(name)
        print(f"AP editor: saved {name}")
    except Exception as exc:  # never break Blender's own save
        print(f"AP editor: could not keep the edit {name}: {exc}")


# =========================================================================== panels
class EditorPanel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY

    @classmethod
    def poll(cls, context):
        return bool(tools.game_meshes()) and context.scene.ap_ready


class AP_PT_editor(EditorPanel, bpy.types.Panel):
    bl_label = "Edit"

    @classmethod
    def poll(cls, context):
        return True

    def draw_header(self, context):
        self.layout.label(text=ARGS.title or "")

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        if not tools.game_meshes():
            layout.label(text="This file has no character", icon="ERROR")
            return
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.prop(scene, "ap_mod_name", text="")
        row.operator("ap.editor_save", text="Save", icon="FILE_TICK")
        box = layout.box()
        box.label(text="Presets", icon="PRESET")
        row = box.row(align=True)
        row.prop(scene, "ap_preset", text="")
        row.operator("ap.preset_apply", text="Apply")
        row = box.row(align=True)
        row.prop(scene, "ap_preset_name", text="")
        row.operator("ap.preset_save", text="Save preset")


class AP_PT_editor_shape(EditorPanel, bpy.types.Panel):
    bl_label = "Body"

    def draw(self, context):
        scene = context.scene
        capabilities = tools.model_capabilities()
        for group in tools.GROUPS:
            if group == "Clothes":
                continue
            col = self.layout.column(align=True)
            header = col.row()
            header.label(text=group)
            if group == "Chest" and not capabilities["chest_shape"]:
                col.label(text="Chest shaping is unavailable for this outfit", icon="INFO")
                continue
            reset = header.operator("ap.reset_group", text="", icon="LOOP_BACK", emboss=False)
            reset.group = group  # this section's sliders back to the original body
            for key, spec in tools.SLIDERS.items():
                if spec[4] == group and tools.slider_shown(key, capabilities):
                    tools.draw_slider(col, scene, key)
        self.layout.operator("ap.reset_sliders", text="Reset body", icon="LOOP_BACK")


class AP_PT_editor_clothes(EditorPanel, bpy.types.Panel):
    bl_label = "Clothes"

    def draw(self, context):
        scene = context.scene
        capabilities = tools.model_capabilities()
        col = self.layout.column(align=True)
        if capabilities["skirt"]:
            if capabilities["skirt_length"]:
                row = col.row(align=True)
                row.prop(scene, "ap_skirt_length", text="Skirt length", slider=True)
                reset = row.operator("ap.reset_group", text="", icon="LOOP_BACK", emboss=False)
                reset.group = "Clothes"
            col.prop(scene, "ap_remove_skirt", text="Remove skirt in the game")
            col.prop(scene, "ap_hide_skirt", text="Hide skirt here (to watch the body)")
        else:
            col.label(text="This outfit has no skirt controls", icon="INFO")
        if capabilities["tail"]:
            col.prop(scene, "ap_remove_tail", text="Remove tail in the game")
        if not capabilities["clothes"]:
            col.label(text="No removable skirt or tail was found", icon="INFO")


class AP_PT_editor_jiggle(EditorPanel, bpy.types.Panel):
    bl_label = "Jiggle"

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        capabilities = tools.model_capabilities()
        if capabilities["native_chest"]:
            layout.label(text="Chest physics: built into the game", icon="CHECKMARK")
        else:
            layout.label(text="This outfit has no native chest physics", icon="INFO")
        for zone, (label, _, _) in tools.ZONES.items():
            on = getattr(scene, f"ap_jz_{zone}")
            row = layout.row(align=True)
            op = row.operator(
                "ap.jiggle_toggle",
                text=label,
                icon="CHECKBOX_HLT" if on else "CHECKBOX_DEHLT",
                depress=on,
            )
            op.zone = zone
            sub = row.row(align=True)
            sub.enabled = on
            sub.prop(scene, f"ap_ja_{zone}", text="Amount", slider=True)
        box = layout.box()
        box.row().prop(scene, "ap_phys_part", expand=True)
        part = scene.ap_phys_part
        if part == "chest" and not capabilities["native_chest"]:
            box.label(text="Chest physics is unavailable on this rig", icon="INFO")
            return
        for key, spec in tools.PHYSICS.items():
            if part == "chest" and key in ("limit", "reach"):
                continue
            if key == "bounce" and part != "thighs":
                continue
            if key == "limit":
                box.prop(scene, f"ap_phys_{part}_axis", text="Limit")
                box.prop(scene, f"ap_phys_{part}_limit", text="Allowed", slider=True)
                continue
            box.prop(scene, f"ap_phys_{part}_{key}", text=spec[0], slider=True)
        if part != "chest" and not getattr(scene, f"ap_jz_{part}"):
            box.label(text=f"{part.capitalize()} jiggle is off", icon="INFO")
        elif part == "bust":
            box.label(text="Adds to the game's own chest physics", icon="INFO")
        feel = tools.spring_feel(
            getattr(scene, f"ap_phys_{part}_spring"), getattr(scene, f"ap_phys_{part}_damping")
        )
        box.label(text=feel)
        moved = tools.preview_motion_text(part)
        if moved:
            box.label(text=moved, icon="PLAY")
        box.operator("ap.physics_default", text="Default for this part", icon="LOOP_BACK")


class AP_PT_editor_motion(EditorPanel, bpy.types.Panel):
    bl_label = "Test animation"

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        layout.prop(scene, "ap_motion", text="")
        layout.prop(scene, "ap_preview_speed", text="Speed", slider=True)
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("ap.preview_motion", text="Play", icon="PLAY")
        row.operator("ap.stop_preview", text="Stop", icon="PAUSE")


class AP_PT_editor_parts(EditorPanel, bpy.types.Panel):
    bl_label = "Accessories"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        self.layout.label(text="Untick a part to remove it in the game")
        tools.draw_parts(self.layout)


CLASSES = (
    AP_OT_editor_save,
    AP_PT_editor,
    AP_PT_editor_shape,
    AP_PT_editor_clothes,
    AP_PT_editor_jiggle,
    AP_PT_editor_motion,
    AP_PT_editor_parts,
)


# =========================================================================== the window
def _all_subclasses(cls):
    for sub in cls.__subclasses__():
        yield sub
        yield from _all_subclasses(sub)


def hide_other_panels():
    """Only the editor's panels stay in the 3D view's sidebar."""
    for cls in list(_all_subclasses(bpy.types.Panel)):
        if cls in CLASSES or not getattr(cls, "is_registered", False):
            continue
        if getattr(cls, "bl_space_type", "") == "VIEW_3D" and getattr(
            cls, "bl_region_type", ""
        ) in ("UI", "TOOLS", "HUD"):
            try:
                bpy.utils.unregister_class(cls)
            except RuntimeError:
                pass


# keymaps whose every item is switched off: selecting, transforming, editing, tools
QUIET_KEYMAPS = (
    "3D View",
    "3D View Generic",
    "Object Mode",
    "Object Non-modal",
    "Pose",
    "Armature",
    "Mesh",
    "Frames",
    "Animation",
    "Outliner",
)


def _plain(item):
    return not (item.shift or item.ctrl or item.alt or item.oskey)


def set_controls():
    """Right drag: rotate. Left drag: pan. Wheel: zoom. Space: play/stop. Ctrl+S: save.

    Blender's own navigation items are switched to these buttons in the active (user)
    keymap; items added through the add-on keyconfig are not picked up at start-up."""
    user = bpy.context.window_manager.keyconfigs.user
    for km in user.keymaps:
        if km.name in QUIET_KEYMAPS or km.name.startswith("3D View Tool"):
            for item in km.keymap_items:
                item.active = False
    view = user.keymaps["3D View"]
    for item in view.keymap_items:
        if item.idname == "view3d.rotate" and item.type == "MIDDLEMOUSE" and _plain(item):
            item.type, item.active = "RIGHTMOUSE", True
        elif item.idname == "view3d.move" and item.type == "MIDDLEMOUSE" and item.shift:
            item.type, item.shift, item.active = "LEFTMOUSE", False, True
        elif item.idname == "view3d.zoom" and item.type in ("WHEELINMOUSE", "WHEELOUTMOUSE"):
            item.active = _plain(item)
        elif item.idname == "view3d.view_all" and item.type == "HOME" and _plain(item):
            item.active = True
    view.keymap_items.new("view3d.move", "MIDDLEMOUSE", "PRESS")
    for item in user.keymaps["Frames"].keymap_items:
        if item.idname == "screen.animation_play" and item.type == "SPACE" and _plain(item):
            item.active = True
    window_km = user.keymaps["Window"]
    for item in window_km.keymap_items:
        if item.idname in (
            "wm.save_mainfile",
            "wm.save_as_mainfile",
            "wm.open_mainfile",
            "wm.read_homefile",
            "wm.link",
            "wm.append",
            "wm.call_menu",
        ):
            item.active = False
    window_km.keymap_items.new("ap.editor_save", "S", "PRESS", ctrl=True)


def tidy_view(space):
    space.show_region_toolbar = False
    space.show_region_header = False
    space.show_region_tool_header = False
    space.show_region_ui = True
    space.show_gizmo = False
    overlay = space.overlay
    overlay.show_overlays = True
    for flag in (
        "show_bones",
        "show_extras",
        "show_outline_selected",
        "show_object_origins",
        "show_relationship_lines",
        "show_cursor",
        "show_text",
        "show_stats",
        "show_axis_x",
        "show_axis_y",
    ):
        if hasattr(overlay, flag):
            setattr(overlay, flag, False)
    shading = space.shading
    if shading.type == "WIREFRAME":
        shading.type = "SOLID"
    if shading.type == "SOLID":
        shading.color_type = "TEXTURE"
        shading.light = "STUDIO"


def simplify_window():
    """One big character view with the sidebar; top bar, status bar and other editors gone."""
    wm = bpy.context.window_manager
    if not wm.windows:
        return 0.2
    window = wm.windows[0]
    screen = window.screen
    if not screen.show_fullscreen:
        area = max(screen.areas, key=lambda a: a.width * a.height)
        if area.type != "VIEW_3D":
            views = [a for a in screen.areas if a.type == "VIEW_3D"]
            area = views[0] if views else area
            area.type = "VIEW_3D"
        region = next(r for r in area.regions if r.type == "WINDOW")
        with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
            bpy.ops.screen.screen_full_area(use_hide_panels=True)
    for area in window.screen.areas:
        if area.type != "VIEW_3D":
            continue
        tidy_view(area.spaces.active)
        for region in area.regions:
            if region.type == "UI" and hasattr(region, "active_panel_category"):
                try:
                    region.active_panel_category = CATEGORY
                except (AttributeError, TypeError):
                    pass
        region = next(r for r in area.regions if r.type == "WINDOW")
        screen = window.screen
        with bpy.context.temp_override(window=window, screen=screen, area=area, region=region):
            bpy.ops.view3d.view_all(center=False)
        area.tag_redraw()
    return None


def prepare_scene():
    scene = bpy.context.scene
    prefs = bpy.context.preferences
    prefs.filepaths.save_version = 0  # no .blend1 copies
    prefs.view.show_splash = False
    if ARGS.motions:
        scene.ap_motion_dir = ARGS.motions
    if ARGS.mods:
        scene.ap_mod_dir = ARGS.mods
    if ARGS.presets:
        scene.ap_preset_dir = ARGS.presets
    if ARGS.name:
        scene.ap_mod_name = ARGS.name
    if tools.game_meshes():
        tools.stop_preview(tools.skeleton())
        scene.frame_set(1)
        if not scene.ap_ready:
            bpy.ops.ap.setup_shaping()
        elif not tools.model_capabilities(refresh=True)["native_chest"]:
            scene.ap_phys_part = "butt"
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    bpy.context.view_layer.objects.active = None  # Blender's own Item tab has nothing to show
    tools.autoload_motions(reload=True)


def main():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    hide_other_panels()
    prepare_scene()
    if save_with_blender not in bpy.app.handlers.save_post:
        bpy.app.handlers.save_post.append(save_with_blender)
    if not bpy.app.background:
        set_controls()
        bpy.app.timers.register(simplify_window, first_interval=0.05)
    print("AP editor ready")


main()
