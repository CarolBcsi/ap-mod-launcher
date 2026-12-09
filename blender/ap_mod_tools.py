"""AP Mod Tools: natural body sliders, jiggle zones with motion preview, part removal and
mod export for Azur Promilia characters.

Install: Edit > Preferences > Add-ons > (v) > Install from Disk... > pick this file > enable.
Use: in the 3D view press N, open the "AP Mod" tab, click "Start shaping".

Shaping model
- Chest (the 0.9.12 growth): above the game's size the surface inflates inside the region
  the game's skin weights mark as breast (plus a soft margin), every layer at a spot by one
  shared amount (trims and frames also in one shared direction). Upward-facing surface
  grows less, the lower half fills, and the outer part droops with size: Softness sets how
  heavily, Lift fights it. Depth projects the breast, Roundness spreads the growth from the
  tip over the whole breast, Fullness moves volume between the upper and lower part,
  Spread turns the breast about its base. Size goes to 2.2 (the 0.9.12 range); with
  Larger sizes on, beyond that the 2.2 shape grows as a whole. The breasts rest on the ribs
  and hang slightly apart, and the strip between them follows. Below the game's size the
  breast shrinks towards the chest wall under it (the body's surface around the breast,
  measured straight out of the upright chest, spanned across it like a membrane): near 1
  evenly in every direction, a smaller breast; the smaller, the more it flattens instead,
  down to flat on the wall at 0. Depth and Roundness shape the shrink. The ribs around it
  never move, and clothes keep their distance above the skin.
  Height lifts the breast with the chest between the breasts (on bodies without breast
  bones: the whole chest region evenly, so a top's band and cups rise together).
- Butt: a balloon pushed out from inside the pelvis, so a skirt over it moves with it; the
  back of the upper thigh fills out with it, less and less at large sizes (it never rolls
  over the thigh). Upper moves volume up or down at any size. The Thighs slider leaves the
  buttock to the butt.
- Belly: growing, the front of the abdomen takes a side profile between the hip-line fold
  and the underbust with its mass low: the upper belly runs back to the underbust along
  the body, the flap below hangs over the fold (Softness, Sag, Apron) and meets the body
  at an angle (Crease). More skin grows below the navel than above (Navel slides the skin
  round the navel along the surface); it rests on the hips and thighs. An optional roll
  adds a crease with a small roll above it.
- Pieces: hair, ears and tails are never reshaped. Loose cloth (capes, sleeves, hanging
  fabric) follows the body point under it, less the further it hangs from the body. Small
  ornaments (bells, bows, talismans: pieces on the outfit's own accessory bones) move as
  one with the body where their bone chain is attached. Hanging cloth and ornaments are
  pushed out of the shaped body where it grew into them. Accessories below the chest
  (belts, ropes, bags) ride on the surface they lie on.
- Skirt length: each skirt chain keeps its length above the skirt's top edge and is scaled
  by Length below it (down to 0.1: a tenth of the skirt is left), and no vertex rises above
  that edge, so a chain that starts at the waist never lifts the skirt into the torso; the
  mod builder scales the game's skirt bones by the same per-bone factors (mod.json
  skirt_factors).
- Thighs/waist change girth around the bone axis; hips widen sideways. Each thigh is the
  skin its own leg's bones carry, so inner thighs that touch never mix.
- Part removal (Accessories panel): outfit meshes that hold several separate pieces (ears
  in a cloak's mesh) list them; a removed piece is hidden here and removed in the game by
  the mod builder (every vertex hanging at least 30% on its bones).
- The displacement is smoothed over the mesh (seam-aware); skin, clothes and accessories
  lying on each other then move as one, and nothing may cross the body's centre line,
  which keeps the cleavage clean.
Results live in the shape key "AP_regions" (applied before the skeleton, like the game).

Jiggle model (the game's own chest physics, MagicaCloth2 BoneSpring). Flesh is anchored:
each zone gets a small jiggle bone under every body bone that carries its flesh (the leg's
twist/adjust bones for thighs and butt, hips and spine for the belly), and each vertex
hands part of its strongest carrier's weight to that bone's jiggle child. With no jiggle
the body moves exactly like the game's own skinning; the jiggle only adds a wobble on
top, so flesh shakes in place instead of detaching. "Impact reach" moves the point that
feels the motion further out along the carrying bone (a lever): when a foot lands and the
leg stops, that point is jolted harder, so firm flesh gets a short, strong shake along and
across the bone instead of a slow sway. In the game each zone has its own
spring component, so chest, butt, belly and thighs each have their own settings.
Per game physics step (90 per second) the point keeps its speed minus "Damping", feels
"Sway" of the body's own movement (the rest moves it rigidly), is pulled back by
"Firmness" and stays within "Max travel" of rest; "Limit" restricts one direction
(up/down, front/back or side to side). The game then shows "Strength" of the simulated
offset: the game's own physics use 20%. The preview computes exactly these steps, and
a playing preview is computed again when a setting changes.
Chest settings are the game's chest component, which also moves the ears. The Bust zone
adds a jiggle of its own on top of it (jiggle bones under the breast bones, or the spine
where the body has none), with its own settings and Impact reach.
"""

bl_info = {
    "name": "AP Mod Tools",
    "author": "AP-Modding",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D View > Sidebar (N) > AP Mod",
    "description": "Body sliders, jiggle zones, motion preview and mod export for Azur Promilia",
    "category": "Object",
}

import datetime  # noqa: E402
import glob  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import time  # noqa: E402

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

REGION_KEY = "AP_regions"
SCULPT_KEY = "AP_sculpt"
ORIG_ATTR = "ap_orig"
UP = np.array([0.0, 0.0, 1.0])
# game (Unity) space -> Blender space: x -> -x, up y -> z, forward z -> -y
C = np.array([[-1.0, 0, 0, 0], [0, 0, -1.0, 0], [0, 1.0, 0, 0], [0, 0, 0, 1.0]])
C_INV = C.T

# property -> (label, default, min, max, group, description). min..max is the slider's drag
# range; LIMITS lets typed values go further.
SLIDERS = {
    "chest_size": (
        "Size",
        1.0,
        0.0,
        2.2,
        "Chest",
        "Breast volume. 1: the game's size, 0: flat. For more than 2.2 turn on Larger",
    ),
    "chest_soft": (
        "Softness",
        0.5,
        0.0,
        1.0,
        "Chest",
        "How heavily the breasts hang. Firm: high and round. Soft: they droop lower and the "
        "lower part gets fuller. Strongest above the game's size",
    ),
    "chest_lift": (
        "Lift",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: heavier, hangs lower. Positive: perkier",
    ),
    "chest_shape": (
        "Depth",
        1.0,
        0.0,
        2.0,
        "Chest",
        "How far the breasts project. Low: shallow and wide. High: deep",
    ),
    "chest_round": (
        "Roundness",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: conical. Positive: full and round, also at the sides",
    ),
    "chest_fullness": (
        "Fullness",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: teardrop, fuller below. Positive: round, fuller above",
    ),
    "chest_spread": (
        "Spread",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: the tips point towards each other. Positive: they point outward",
    ),
    "chest_spacing": (
        "Spacing",
        0.0,
        -1.0,
        1.0,
        "Chest",
        "Negative: closer together. Positive: apart",
    ),
    "chest_height": ("Height", 0.0, -1.0, 1.0, "Chest", "Move both breasts up or down"),
    "butt_size": ("Size", 1.0, 0.6, 3.0, "Butt", "Buttock volume"),
    "butt_upper": (
        "Upper",
        0.0,
        -1.0,
        1.0,
        "Butt",
        "Where the volume sits, at any size. Negative: low and heavy. Positive: full up top, "
        "a high shelf",
    ),
    "butt_lift": (
        "Lift",
        0.0,
        -1.0,
        1.0,
        "Butt",
        "Negative: heavier. Positive: rounder and higher",
    ),
    "hips": ("Hip width", 1.0, 0.7, 2.0, "Body", "Pelvis width"),
    "thighs": ("Thighs", 1.0, 0.7, 2.0, "Body", "Thigh girth"),
    "waist": ("Waist", 1.0, 0.6, 1.6, "Body", "Waist girth"),
    "belly": ("Size", 1.0, 0.7, 4.0, "Belly", "Belly volume. Type a value for more than 4"),
    "belly_soft": (
        "Softness",
        0.4,
        0.0,
        1.0,
        "Belly",
        "How much the weight settles, at the same volume. Firm: high and round. Soft: sits "
        "lower and hangs further over the fold",
    ),
    "belly_apron": (
        "Apron",
        0.3,
        0.0,
        1.0,
        "Belly",
        "A flap of fat below the navel that hangs over the fold. 0: none. 1: a long apron",
    ),
    "belly_crease": (
        "Crease",
        0.5,
        0.0,
        1.0,
        "Belly",
        "How sharply the apron folds against the body. Low: open and rounded. High: a "
        "tight fold, the apron lies flat on the body below it",
    ),
    "belly_navel": (
        "Navel",
        0.0,
        -1.0,
        1.0,
        "Belly",
        "Moves the navel down towards the apron or up; the belly keeps its shape. Shows on a "
        "grown belly",
    ),
    "belly_sag": (
        "Sag",
        0.0,
        -1.0,
        1.0,
        "Belly",
        "Negative: fullest high up, round. Positive: fullest low down, heavy",
    ),
    "belly_width": ("Width", 1.0, 0.6, 2.0, "Belly", "Narrow or wide belly"),
    "belly_height": (
        "Height",
        0.0,
        -1.0,
        1.0,
        "Belly",
        "Where the belly is fullest: lower or higher",
    ),
    "belly_hipline": (
        "Fold height",
        0.0,
        -1.0,
        1.0,
        "Belly",
        "Where the apron fold sits: the line the belly hangs over",
    ),
    "belly_fold": (
        "Roll",
        0.0,
        0.0,
        1.0,
        "Belly",
        "A soft crease across the belly with a small roll above it",
    ),
    "belly_fold_height": ("Roll height", 0.0, -1.0, 1.0, "Belly", "Where the roll sits"),
    "skirt_length": (
        "Skirt length",
        1.0,
        0.1,
        1.6,
        "Clothes",
        "Shorter or longer skirt, from where the skirt begins. In the game the skirt's physics "
        "bones change with it",
    ),
}
LIMITS = {  # how far typed values may go, where that is beyond the slider's range
    "chest_size": (0.0, 6.0),  # beyond 2.2 only with Larger sizes on
    "chest_soft": (0.0, 2.0),
    "chest_lift": (-2.0, 2.0),
    "chest_shape": (0.0, 3.0),
    "chest_round": (-2.0, 2.0),
    "chest_fullness": (-2.0, 2.0),
    "chest_spread": (-2.0, 2.0),
    "chest_spacing": (-2.0, 2.0),
    "chest_height": (-2.0, 2.0),
    "butt_size": (0.3, 4.0),
    "hips": (0.5, 2.5),
    "thighs": (0.5, 2.5),
    "waist": (0.5, 2.0),
    "belly": (0.5, 6.0),
    "belly_width": (0.5, 2.5),
}
RENAMED = {"chest_tight": "chest_soft", "belly_tight": "belly_soft"}  # old key: 1 - value
GROUPS = ("Chest", "Butt", "Belly", "Body", "Clothes")

# zone -> (label, sides, parent bone pattern)
ZONES = {
    "bust": ("Bust", ("L", "R"), "Spine1"),  # extra chest jiggle on top of the game's own
    "butt": ("Butt", ("L", "R"), "Hips"),
    "belly": ("Belly", ("C",), "LowerBack"),
    "thighs": ("Thighs", ("L", "R"), "{side}UpLeg"),
}
SIDE_NAME = {"L": "Left", "R": "Right", "C": ""}

# physics setting -> (label, min, max, game field, description)
PHYSICS = {
    "spring": (
        "Firmness",
        0.005,
        0.4,
        "springPower",
        "How strongly the jiggle point is pulled back to rest. Lower = looser, slower bounce",
    ),
    "damping": (
        "Damping",
        0.0,
        0.6,
        "damping",
        "Speed lost per physics step. The game's chest uses 0.3: one soft sway, no bounce. "
        "0.05-0.1 bounces a few times, 0 never settles",
    ),
    "travel": (
        "Max travel",
        0.01,
        0.3,
        "limitDistance",
        "Furthest the jiggle point may move away from rest, in metres",
    ),
    "sway": (
        "Sway",
        0.0,
        1.0,
        "localInertia",
        "How much of the body's own movement is felt. The game's chest uses 0.1",
    ),
    "strength": (
        "Strength",
        0.05,
        1.0,
        "blendWeight",
        "How much of the simulated movement is shown. The game's own physics show 20%",
    ),
    "limit": (
        "Limit",
        0.0,
        1.0,
        "normalLimitRatio",
        "Travel allowed in the limited direction, compared to Max travel. Lower = little "
        "movement that way (e.g. thighs barely bounce up and down)",
    ),
    "gravity": ("Gravity", 0.0, 5.0, "gravity", "Downward pull on the jiggle point"),
    "reach": (
        "Impact reach",
        1.0,
        8.0,
        None,  # Blender only: where the jiggle bones sit
        "Moves the point that feels the motion further out along the bone. Higher = each "
        "footstep or stop hits harder, for a short strong shake (use with high Firmness)",
    ),
    "bounce": (
        "Up/down shake",
        0.0,
        1.0,
        None,  # Blender only: moves the thigh's jiggle point in front of the bone
        "Adds an up-and-down bounce to the thigh shake (visible from the front). "
        "0 = only front/back and sideways",
    ),
}
PHYSICS_PARTS = ("chest", "bust", "butt", "belly", "thighs")
CHEST_KEYS = tuple(k for k in PHYSICS if k not in ("limit", "reach", "bounce"))  # game's own bones
# limited direction -> (Blender direction, label, description)
LIMIT_AXES = {
    "UPDOWN": ((0.0, 0.0, 1.0), "Up/down", "Limit movement along the body's length"),
    "FRONTBACK": ((0.0, 1.0, 0.0), "Front/back", "Limit movement in and out of the body"),
    "SIDE": ((1.0, 0.0, 0.0), "Side to side", "Limit sideways movement"),
}
PART_AXIS = {
    "chest": "UPDOWN",
    "bust": "UPDOWN",
    "butt": "FRONTBACK",
    "belly": "UPDOWN",
    "thighs": "UPDOWN",
}
GAME_CHEST = {
    "spring": 0.04,
    "damping": 0.3,
    "travel": 0.10,
    "sway": 0.1,
    "strength": 0.2,
    "limit": 1.0,
    "gravity": 0.0,
    "reach": 1.0,
    "bounce": 0.0,
}
PART_DEFAULTS = {
    "chest": GAME_CHEST,
    # on top of the game's chest physics: a short bounce when a foot lands or the body stops
    "bust": {
        "spring": 0.2,
        "damping": 0.15,
        "travel": 0.04,
        "sway": 0.6,
        "strength": 0.8,
        "limit": 1.0,
        "gravity": 0.0,
        "reach": 3.0,
        "bounce": 0.0,
    },
    # firm muscle: short strong shake on impacts, no swaying (front/back limited)
    "butt": {
        "spring": 0.3,
        "damping": 0.12,
        "travel": 0.05,
        "sway": 1.0,
        "strength": 1.0,
        "limit": 0.5,
        "gravity": 0.0,
        "reach": 4.0,
        "bounce": 0.0,
    },
    "belly": {
        "spring": 0.12,
        "damping": 0.15,
        "travel": 0.03,
        "sway": 0.6,
        "strength": 0.7,
        "limit": 0.7,
        "gravity": 0.0,
        "reach": 1.0,
        "bounce": 0.0,
    },
    # flesh on a bone: shakes along and across the thigh when the foot lands
    "thighs": {
        "spring": 0.18,
        "damping": 0.2,
        "travel": 0.05,
        "sway": 1.0,
        "strength": 1.0,
        "limit": 1.0,
        "gravity": 0.0,
        "reach": 5.0,
        "bounce": 0.6,
    },
}
# very visible, for checking in the game that a part moves at all (Up/down is kept)
STRONG_TEST = {
    "spring": 0.03,
    "damping": 0.03,
    "travel": 0.15,
    "sway": 1.0,
    "strength": 1.0,
    "gravity": 0.0,
}
MESH_REGISTRY = "ap_known_meshes"  # scene property: every game mesh seen (JSON)

_cache: dict = {}
_capabilities: dict | None = None
_motions: dict = {}
_motion_items: list = []
_preview_info: dict = {}  # the playing preview: its motion and how far each part moves
_refresh = {"due": 0.0}  # when the playing preview is simulated again (settings changed)


# =========================================================================== helpers
def skeleton():
    return next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)


def game_meshes():
    return [o for o in bpy.data.objects if o.type == "MESH" and "ap_mesh_name" in o]


def shaped_meshes():
    return [o for o in game_meshes() if any(m.type == "ARMATURE" for m in o.modifiers)]


def bone_head(arm, name):
    bone = arm.data.bones.get(name)
    return np.array(arm.matrix_world @ bone.head_local) if bone else None


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def unit(v):
    return v / (np.linalg.norm(v) + 1e-12)


def mesh_data(obj):
    """Cached rest positions/normals (world), seam groups, edges and breast weights."""
    n = len(obj.data.vertices)
    entry = _cache.get(obj.name)
    if entry and entry["n"] == n:
        return entry
    key = obj.data.shape_keys.key_blocks["Basis"]
    co = np.empty(n * 3)
    key.data.foreach_get("co", co)
    m = np.array(obj.matrix_world)
    base = co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
    nrm = np.empty(n * 3)
    obj.data.vertices.foreach_get("normal", nrm)
    nrm = nrm.reshape(-1, 3) @ m[:3, :3].T
    # vertices split at UV seams share a position: treat them as one so nothing cracks
    _, group = np.unique(np.round(base, 5), axis=0, return_inverse=True)
    group = group.ravel()
    ngroups = int(group.max()) + 1
    summed = np.zeros((ngroups, 3))
    np.add.at(summed, group, nrm)
    nrm = summed[group]
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True) + 1e-12
    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
    obj.data.edges.foreach_get("vertices", edges)
    gedges = group[edges.reshape(-1, 2)]
    gedges = gedges[gedges[:, 0] != gedges[:, 1]]
    gedges = np.unique(np.sort(gedges, axis=1), axis=0) if len(gedges) else gedges
    weights = {}
    for side, names in (
        ("L", ("LeftInnerBreast", "LeftOuterBreast")),
        ("R", ("RightInnerBreast", "RightOuterBreast")),
    ):
        idx = {obj.vertex_groups[g].index for g in names if g in obj.vertex_groups}
        w = np.zeros(n)
        if idx:
            for v in obj.data.vertices:
                for g in v.groups:
                    if g.group in idx:
                        w[v.index] += g.weight
        weights[side] = np.clip(w, 0, 1)
    entry = {
        "n": n,
        "part": obj.get("ap_part", ""),
        "base": base,
        "nrm": nrm,
        "group": group,
        "ngroups": ngroups,
        "gedges": gedges,
        "w": weights,
        "inv": np.array(obj.matrix_world.inverted()),
    }
    _cache[obj.name] = entry
    return entry


# =========================================================================== body frames
class Mound:
    """A mass on the body wall: base point, outward normal, up/lateral axes, size."""

    def __init__(self, base, normal, lateral_hint, a, b, hmax, b_down=None):
        self.N = unit(np.asarray(normal, dtype=float))
        self.U = unit(UP - UP.dot(self.N) * self.N)
        lat = np.cross(self.U, self.N)
        self.L = lat if lat.dot(lateral_hint) >= 0 else -lat
        self.B = np.asarray(base, dtype=float)
        self.a, self.b, self.hmax = a, b, max(hmax, 0.02)
        self.b_down = b if b_down is None else b_down
        self.native = True  # from the body's breast weights (False: from its geometry)

    def coords(self, P):
        d = P - self.B
        return d @ self.N, d @ self.L, d @ self.U


def breast_mound(side, scale, lm=None):
    """Chest frame from native breast weights, or from torso geometry on simpler rigs."""
    pts, ws = [], []
    for obj in shaped_meshes():
        data = mesh_data(obj)
        w = data["w"][side]
        sel = w > 0.02
        pts.append(data["base"][sel])
        ws.append(w[sel])
    if not pts or sum(len(p) for p in pts) < 20:
        return geometric_breast_mound(side, scale, lm)
    pts, ws = np.concatenate(pts), np.concatenate(ws)
    rim = pts[(ws > 0.02) & (ws < 0.3)]
    core = pts[ws > 0.6] if (ws > 0.6).sum() > 10 else pts[ws > 0.3]
    c0 = rim.mean(axis=0)
    normal = np.linalg.svd(rim - c0, full_matrices=False)[2][2]
    if normal.dot([0, -1, 0]) < 0:  # characters face -Y in Blender
        normal = -normal
    normal = unit(normal + np.array([0, -0.6, 0]))
    centroid = core.mean(axis=0)
    base = centroid - (centroid - c0).dot(normal) * normal
    outward = np.array([1.0 if side == "L" else -1.0, 0, 0])
    m = Mound(base, normal, outward, 0.1, 0.1, 0.1)
    h, x, y = m.coords(pts[ws > 0.3])
    m.a = max(np.abs(x).max() * 1.15, 0.05 * scale)
    m.b = m.b_down = max(np.abs(y).max() * 1.3, 0.05 * scale)
    m.hmax = max(h.max(), 0.03 * scale)
    return m


def geometric_breast_mound(side, scale, lm=None):
    """Find a symmetric chest surface without relying on breast vertex groups.

    Bodies 01-03 are skinned to the torso only. Their spine landmarks still define the
    chest reliably; front-facing, body-weighted outfit vertices determine its depth. The
    same spatial frame then moves skin and clothing together.
    """
    lm = lm or landmarks()
    sx = 1.0 if side == "L" else -1.0
    spine1 = lm["spine1"]
    chest_z = spine1[2] - 0.018 * scale
    torso_y = (lm["spine"][1] + spine1[1]) * 0.5
    base = np.array([sx * 0.055 * scale, torso_y, chest_z])
    candidates = []
    for obj in shaped_meshes():
        if "_cloth_" not in obj.get("ap_part", ""):
            continue
        data = mesh_data(obj)
        P, N = data["base"], data["nrm"]
        body = body_fraction(obj)
        select = (
            (body > 0.5)
            & (sx * P[:, 0] > 0.012 * scale)
            & (sx * P[:, 0] < 0.15 * scale)
            & (np.abs(P[:, 2] - chest_z) < 0.085 * scale)
            & ((N @ np.array([0.0, -1.0, 0.0])) > 0.12)
        )
        if select.any():
            candidates.append(P[select])
    if not candidates:
        return None
    points = np.concatenate(candidates)
    depth = torso_y - points[:, 1]
    depth = depth[depth > 0.005 * scale]
    if len(depth) < 12:
        return None
    hmax = max(float(np.percentile(depth, 85)), 0.035 * scale)
    m = Mound(
        base,
        [0.0, -1.0, 0.05],
        [sx, 0.0, 0.0],
        0.075 * scale,
        0.075 * scale,
        hmax,
        b_down=0.065 * scale,
    )
    m.native = False
    return m


def landmarks():
    arm = skeleton()

    def g(name, fallback=None):
        v = bone_head(arm, name)
        return v if v is not None else fallback

    hips = g("Hips")
    lowback = g("LowerBack", hips + [0, 0, 0.07])
    spine = g("Spine", lowback + [0, 0, 0.1])
    spine1 = g("Spine1", spine + [0, 0, 0.1])
    neck = g("Neck", spine1 + [0, 0, 0.12])
    upleg = g("LeftUpLeg", hips + [0.08, 0, 0])
    knee = g("LeftLeg", upleg - [0, 0, 0.42])
    height = max(np.ptp(mesh_data(o)["base"][:, 2]) for o in shaped_meshes()) or 1.7
    return {
        "hips": hips,
        "lowback": lowback,
        "spine": spine,
        "spine1": spine1,
        "neck": neck,
        "upleg": upleg,
        "knee": knee,
        "k": height / 1.7,
    }


def body_frames():
    lm = landmarks()
    k = lm["k"]
    frames = {"lm": lm}
    for side in ("L", "R"):
        frames[f"chest_{side}"] = breast_mound(side, k, lm)
        sx = 1.0 if side == "L" else -1.0
        hips, upleg = lm["hips"], lm["upleg"]
        # the middle of the buttock (not its lower part): growth and the jiggle zone cover the
        # whole cheek and stop at the gluteal fold
        base = np.array([sx * abs(upleg[0]) * 0.85, hips[1] + 0.01 * k, hips[2] - 0.05 * k])
        normal = np.array([sx * 0.25, 1.0, -0.1])  # backward, a bit outward and down
        frames[f"butt_{side}"] = Mound(
            base, normal, [sx, 0, 0], 0.11 * k, 0.12 * k, 0.12 * k, b_down=0.095 * k
        )
    belly_base = np.array([0, lm["lowback"][1], (lm["hips"][2] + lm["lowback"][2]) / 2 + 0.02 * k])
    frames["belly"] = Mound(belly_base, [0, -1, 0], [1, 0, 0], 0.11 * k, 0.10 * k, 0.10 * k)
    return frames


def model_capabilities(refresh=False):
    """Features the opened outfit can actually support; UI and export share this."""
    global _capabilities
    if _capabilities is not None and not refresh:
        return _capabilities
    arm = skeleton()
    names = [b.name for b in arm.data.bones] if arm else []

    def removable(keyword):
        if any(removable_bone(name, keyword) for name in names):
            return True
        return any(
            keyword in obj.get("ap_mesh_name", "").lower()
            or any(removable_bone(group.name, keyword) for group in obj.vertex_groups)
            for obj in shaped_meshes()
        )

    frames = body_frames() if arm and shaped_meshes() else {}
    _capabilities = {
        "chest_shape": all(frames.get(f"chest_{side}") is not None for side in ("L", "R")),
        "native_chest": any(name in names for name in ("LeftInnerBreast", "RightInnerBreast")),
        "skirt": removable("skirt"),
        # skirt chains of more than one bone: single skirt bones (Katal's) have no length
        "skirt_length": any(_is_skirt(b) and _is_skirt(b.parent) for b in arm.data.bones)
        if arm
        else False,
        "tail": removable("tail"),
        "belly_roll": _belly_roll_moves(frames),
    }
    _capabilities["clothes"] = _capabilities["skirt"] or _capabilities["tail"]
    return _capabilities


def _belly_roll_moves(frames):
    """Does the belly Roll change anything on this body? It creases the front of the belly
    where it stands out of the body, and a flat belly (Peipei's) has none at any size."""
    m = frames.get("belly")
    if m is None:
        return False
    s = {"belly_fold": 1.0, "belly_fold_height": 0.0, "belly": 1.0}
    moved = 0
    for o in shaped_meshes():  # as recompute applies it: on flesh only
        fold = belly_fold(mesh_data(o)["base"], m, s, frames["lm"]["k"])
        fold *= smoothstep(0.5, 0.9, body_fraction(o))[:, None]
        moved += int((np.linalg.norm(fold, axis=1) > 5e-4).sum())
    return moved >= 10


def slider_shown(key, capabilities):
    """Is this slider offered for the opened outfit? One that cannot change it is left out."""
    if SLIDERS[key][4] == "Chest" and not capabilities["chest_shape"]:
        return False
    if key == "skirt_length":
        return capabilities["skirt_length"]
    if key in ("belly_fold", "belly_fold_height"):
        return capabilities["belly_roll"]
    return True


# =========================================================================== deformers
def footprint(P, m, scale=1.0):
    _, x, y = m.coords(P)
    b = np.where(y >= 0, m.b, m.b_down) * scale
    s2 = (x / (m.a * scale)) ** 2 + (y / b) ** 2
    return np.clip(1 - s2, 0, 1) ** 2


def plateau_footprint(P, m):
    """Where chest Height moves a body without breast bones: everything over the chest region
    alike, then less over as much again outside it, and the gap to the centre line closed.
    On a flat chest the region's middle is often a top's flared lower band; tapered from
    there, the band rose and the cups above it barely did, and the top folded into itself."""
    _, x, y = m.coords(P)
    gap = abs(float(m.B[0] * m.L[0]))
    x = np.where(x >= 0, x, np.where(x >= -gap, 0.0, x + gap))
    b = np.where(y >= 0, m.b, m.b_down)
    r = np.sqrt((x / m.a) ** 2 + (y / b) ** 2)  # 1 at the region's edge
    return 1 - smoothstep(1.0, 2.0, r)


def outline(P, m):
    """The mound's own area: 1 inside most of its footprint, 0 a quarter of its size beyond
    it (footprint falls off from the middle; bodies without breast bones have only this)."""
    _, x, y = m.coords(P)
    r = np.sqrt((x / m.a) ** 2 + (y / np.where(y >= 0, m.b, m.b_down)) ** 2)
    return 1.0 - smoothstep(0.85, 1.25, r)


def bridged_footprint(P, m, scale=1.0):
    """footprint with the gap between the breast and the body's centre line closed: the
    chest between the breasts counts like the breast's own middle."""
    _, x, y = m.coords(P)
    gap = abs(float(m.B[0] * m.L[0]))  # from the breast's middle to the centre line
    x = np.where(x >= 0, x, np.where(x >= -gap, 0.0, x + gap))  # x < 0: towards the centre
    b = np.where(y >= 0, m.b, m.b_down) * scale
    s2 = (x / (m.a * scale)) ** 2 + (y / b) ** 2
    return np.clip(1 - s2, 0, 1) ** 2


CHEST_MAX = 2.2  # chest Size's normal range (the 0.9.12 growth's); Larger sizes goes beyond


def _grow_0912(P, nrm, m, size, lift, depth, roundness, hs, soft, tip_h, h, y):
    """The 0.9.12 chest growth (unmasked) at one size."""
    grow = size - 1.0
    h_rel = np.clip(np.maximum(hs, 0) / max(tip_h or m.hmax, m.hmax), 0, 1.3)
    n_up, n_out, n_side = nrm @ m.U, nrm @ m.N, np.abs(nrm @ m.L)
    r = float(np.clip(roundness, *LIMITS["chest_round"]))
    base = max(0.45 + 0.3 * r, 0.05)  # growth at the base against the tip's (never inward)
    gain = base + (1 - base) * h_rel ** (2.0**-r)
    gain *= 1 - 0.8 * np.maximum(n_up, 0) + (0.3 + 0.4 * (soft - 0.5)) * np.maximum(-n_up, 0)
    gain *= 1 + 0.6 * (depth - 1) * np.maximum(n_out, 0) - 0.4 * (depth - 1) * n_side
    gain *= 1 + 0.25 * r * n_side  # round: full at the sides too
    amount = grow * m.hmax * 0.85 * gain
    d = amount[:, None] * nrm
    d += (grow * 0.25 * np.minimum(y, 0))[:, None] * m.U
    h_new = np.maximum(hs, 0) + amount * np.maximum(n_out, 0)
    droop = max(0.0, 0.36 * grow) + (soft - 0.5) * (0.4 * max(grow, 0.0) + 0.12) - 0.28 * lift
    tip = np.clip(h_new / (m.hmax * max(size, 0.5)), 0, 1.4)
    d -= (droop * h_new * tip)[:, None] * m.U
    return d


def grow_mound(
    P, nrm, m, mask, size, lift, depth=1.0, roundness=0.0, h_spot=None, soft=0.5, tip_h=None
):
    """Chest growth: the 0.9.12 growth up to its largest size (2.2): the breast inflates
    along its surface, the tip most and upward-facing surface least, the lower part fills
    and the outer part droops with size, so it hangs from the chest. Softness sets how
    heavily it droops and how full the lower part gets, Lift fights it. Depth projects it
    (or keeps it round and wide), Roundness goes from conical (growth at the tip) to full
    and round (growth over the whole breast). Beyond 2.2 (Larger sizes) the 2.2 shape grows
    as a whole (scaled about the base), so a very large breast keeps that round, hanging
    shape instead of stretching into a long, flat-fronted one. Below 1 the breast shrinks
    towards the chest wall (shrink_chest, with Depth and Roundness); here only Lift and
    Softness act, as at size 1 and fading with the size. `nrm`, `h_spot`: the direction and
    height shared by every layer at a spot, so the skin and the clothes on it grow alike;
    `tip_h`: that surface's tip height."""
    h, _, y = m.coords(P)
    mask = mask * smoothstep(-0.012, 0.012, h)
    soft = float(np.clip(soft, *LIMITS["chest_soft"]))
    if not mask.any() or abs(size - 1) < 1e-6 and abs(lift) < 1e-6 and abs(soft - 0.5) < 1e-6:
        return np.zeros_like(P)
    hs = h if h_spot is None else h_spot
    if size < 1.0:
        d = _grow_0912(P, nrm, m, 1.0, lift, depth, roundness, hs, soft, tip_h, h, y)
        return d * (mask * max(size, 0.0))[:, None]
    core = min(size, CHEST_MAX)
    d = _grow_0912(P, nrm, m, core, lift, depth, roundness, hs, soft, tip_h, h, y) * mask[:, None]
    if size > CHEST_MAX:
        scale = ((size - 1.0) / (CHEST_MAX - 1.0)) ** 0.45
        d += (scale - 1.0) * (P + d - m.B[None, :]) * mask[:, None]
    return d


def _bilinear(grid, cell, span, x, y):
    """Values of a grid over a frame's x, y (cell centres) at points."""
    n = grid.shape[0]
    fx = np.clip((x + span) / cell - 0.5, 0, n - 1.000001)
    fy = np.clip((y + span) / cell - 0.5, 0, n - 1.000001)
    ix, iy = fx.astype(int), fy.astype(int)
    ax, ay = fx - ix, fy - iy
    return (
        grid[ix, iy] * (1 - ax) * (1 - ay)
        + grid[ix + 1, iy] * ax * (1 - ay)
        + grid[ix, iy + 1] * (1 - ax) * ay
        + grid[ix + 1, iy + 1] * ax * ay
    )


def _wall_frame(breast, side):
    """The frame a chest wall is measured in: straight out of the upright chest, forward and
    to the breast's own side (the breast frame's normal without its up/down tilt, turned
    outward), at the breast's base. Every breast frame points so but Lan Xiangzi's: her
    heavy breasts tilt it up and towards the middle, and measured along that, the cleavage
    and the upper chest stood further out than the breast and the wall lay over it."""
    sign = 1.0 if side == "L" else -1.0
    normal = np.array([sign * abs(breast.N[0]), breast.N[1], 0.0])
    if np.linalg.norm(normal) < 0.3:  # a frame facing up or down: straight forward
        normal = np.array([0.0, -1.0, 0.0])
    return Mound(breast.B, normal, [sign, 0.0, 0.0], breast.a, breast.b, breast.hmax)


WALL_GAP = 0.02  # m: what lies this close to the body surface shapes the chest wall
WALL_ROUND = 0.015  # m: the most the body's rounding raises the wall under a breast


def _membrane(edge, known, inside, ring):
    """Grid values filled in over `inside` from the `known` cells around it: each inside
    cell the mean of its neighbours (a membrane spanned from its rim)."""
    use = (known | inside).astype(float)
    pu = np.pad(use, 1)
    count = pu[:-2, 1:-1] + pu[2:, 1:-1] + pu[1:-1, :-2] + pu[1:-1, 2:]
    value = np.where(known, edge, 0.0)
    value[inside] = edge[ring].mean() if ring.any() else edge[known].mean()
    for _ in range(1500):
        pv = np.pad(value * use, 1)
        mean = (pv[:-2, 1:-1] + pv[2:, 1:-1] + pv[1:-1, :-2] + pv[1:-1, 2:]) / np.maximum(count, 1)
        value = np.where(inside & (count > 0), mean, value)
    return value


def chest_walls(meshes, frames, links=None):
    """Per breast, the chest wall under it: the outermost surface lying on the body around
    the breast region, spanned across the breast like a membrane (heights straight out of
    the upright chest on a grid, filled in smoothly inside the region from the ring around
    it); around the breast itself the wall is that surface. "region": how much each spot
    belongs to the breast's region (the breast and a margin around it).
    Cloth hanging off the body has no say: the dress falling straight down from a large
    bust (Lan Xiangzi's) stood 14 cm out under the breast, and the wall lay over the breast.
    Below the game's size the breast shrinks towards the wall, so the ribs and the chest
    around it never move."""
    links = links or body_links(meshes)
    key = tuple(o.name for o in meshes)
    if _wall_cache.get("key") == key:
        return _wall_cache["value"]
    out = {}
    cell, span = 0.008, 0.3
    n = int(2 * span / cell)

    def neighbours(a, fill):
        p = np.pad(a, 1, constant_values=fill)
        return [p[1 + i : 1 + i + n, 1 + j : 1 + j + n] for i in (-1, 0, 1) for j in (-1, 0, 1)]

    for side in ("L", "R"):
        breast = frames.get(f"chest_{side}")
        if breast is None:
            continue
        m = _wall_frame(breast, side)
        top = np.full((n, n), -np.inf)
        region = np.zeros((n, n))
        mound = np.zeros((n, n))
        for obj in meshes:
            data = mesh_data(obj)
            if "_cloth_" not in data["part"]:
                continue
            P = data["base"]
            h, x, y = m.coords(P)
            front = (h > -0.03) & (_arm_share(obj) < 0.3) & (bone_shares(obj)[0] < 0.5)
            if not front.any():
                continue
            ix = np.clip(((x[front] + span) / cell).astype(int), 0, n - 1)
            iy = np.clip(((y[front] + span) / cell).astype(int), 0, n - 1)
            if obj.name in links["mesh"]:
                lying = links["mesh"][obj.name][1][front] <= WALL_GAP
                np.maximum.at(top, (ix[lying], iy[lying]), h[front][lying])
                breast_w = np.maximum(smoothstep(0.05, 0.5, data["w"][side]), outline(P, breast))
                np.maximum.at(mound, (ix[lying], iy[lying]), breast_w[front][lying])
            wide = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), footprint(P, breast, 1.6))
            np.maximum.at(region, (ix, iy), wide[front])
        for _ in range(2):  # vertices are 1-2 cm apart: fill the empty cells between them
            top = np.where(np.isfinite(top), top, np.max(neighbours(top, -np.inf), axis=0))
            region = np.where(region > 0, region, np.max(neighbours(region, 0.0), axis=0))
            mound = np.where(mound > 0, mound, np.max(neighbours(mound, 0.0), axis=0))
        for _ in range(3):  # soften the breast's outline (a max over vertices is blocky)
            mound = np.mean(neighbours(mound, 0.0), axis=0)
        # this side of the body only (the other breast is no chest wall for this one)
        centres = (np.arange(n) + 0.5) * cell - span
        gx, gy = np.meshgrid(centres, centres, indexing="ij")  # grid[ix, iy]
        world_x = m.B[0] + np.where(np.isfinite(top), top, 0.0) * m.N[0]
        world_x = world_x + gx * m.L[0] + gy * m.U[0]
        own = world_x * (1.0 if side == "L" else -1.0) > -0.015
        inside = (region > 0.05) & own
        known = np.isfinite(top) & ~inside & own
        if not inside.any() or not known.any():
            continue
        # the chest under the breast: each inside cell the mean of its neighbours (a membrane
        # from the ring of body around the breast), raised where the body around it is
        # rounded. A membrane sags behind a rounded rib cage, and below the breasts the chest
        # sank in at small sizes. The rounding comes from a curved surface (quadratic) fitted
        # to the body around the breast, on both sides of the centre line (the middle of the
        # belly stands furthest out) but not over the breasts: how far it bulges over its own
        # membrane, at most WALL_ROUND (a poor fit, around Lan Xiangzi's large breasts, may
        # never move the wall back, nor far out)
        ring = known & np.any(neighbours(inside, False), axis=0)
        grow = inside
        for _ in range(4):
            grow = np.any(neighbours(grow, False), axis=0)
        other = frames.get(f"chest_{'R' if side == 'L' else 'L'}")
        spot = m.B + np.where(np.isfinite(top), top, 0.0)[..., None] * m.N
        spot = spot + gx[..., None] * m.L + gy[..., None] * m.U
        clear = np.ones((n, n), dtype=bool)
        if other is not None:
            clear = outline(spot.reshape(-1, 3), other).reshape(n, n) < 0.05
        around = np.isfinite(top) & ~((region > 0.05) & own) & clear & grow
        wall = _membrane(np.where(np.isfinite(top), top, 0.0), known, inside, ring)
        if around.sum() >= 12:
            basis = [np.ones_like(gx), gx, gy, gx * gx, gx * gy, gy * gy]
            rows = np.stack([b[around] for b in basis], axis=1)
            coef = np.linalg.lstsq(rows, top[around], rcond=None)[0]
            curved = sum(c * b for c, b in zip(coef, basis, strict=True))
            rounding = np.clip(curved - _membrane(curved, known, inside, ring), 0.0, WALL_ROUND)
            wall = np.where(inside, wall + rounding, wall)
        valid = known | inside
        for _ in range(4):  # reach a few cells past the body's outline (for interpolation)
            vals = neighbours(np.where(valid, wall, 0.0), 0.0)
            cnts = neighbours(valid.astype(float), 0.0)
            total = np.sum(cnts, axis=0)
            wall = np.where(valid, wall, np.sum(vals, axis=0) / np.maximum(total, 1))
            valid = valid | (total > 0)
        wall = np.where(valid, wall, np.min(wall[valid]))
        # the membrane only under the breast itself: around it (the ribs below the breast,
        # the upper belly) the wall is the body's own surface. A membrane spanned over a
        # rounded rib cage lies behind it, and the chest there sank in at small sizes (a
        # crease under the breasts, Luruka's ribbon went behind her dress)
        body = np.isfinite(top) & (top > wall)
        wall = np.where(body, wall + (1.0 - np.clip(mound, 0, 1)) * (top - wall), wall)
        out[side] = {"m": m, "wall": wall, "region": region, "cell": cell, "span": span}
        out[side]["mound"] = np.clip(mound, 0.0, 1.0)
        out[side].update(_mound_on_wall(meshes, out[side], breast, side))
    _wall_cache["key"], _wall_cache["value"] = key, out
    return out


def _mound_on_wall(meshes, w, breast, side):
    """The breast over its wall: its middle on the wall ("centre", x and y in the wall's
    frame), how far it reaches from there ("extent": sideways, up and down) and its height
    above the wall ("tip"). From the body's own surface on the breast's side (the skin and
    what is tight on it): a dress hanging off the bust (Lan Xiangzi's) stands far out under
    the breast, and the player's top bridges the cleavage high over the wall."""
    m, cell, span = w["m"], w["cell"], w["span"]
    sign = 1.0 if side == "L" else -1.0
    hs, xs, ys = [], [], []
    for obj in meshes:
        data = mesh_data(obj)
        if "_cloth_" not in data["part"]:
            continue
        P = data["base"]
        h, x, y = m.coords(P)
        sel = (body_fraction(obj) > 0.95) & (_arm_share(obj) < 0.3) & (h > -0.03)
        sel &= (sign * P[:, 0] > 0.005) & (_bilinear(w["region"], cell, span, x, y) > 0.3)
        hs.append(h[sel] - _bilinear(w["wall"], cell, span, x[sel], y[sel]))
        xs.append(x[sel])
        ys.append(y[sel])
    H = np.concatenate(hs) if hs else np.zeros(0)
    x, y = (np.concatenate(xs), np.concatenate(ys)) if hs else (H, H)
    up = H > 0.002
    if up.sum() < 10:  # no mound (a flat chest): the frame's own base and size
        return {
            "centre": (0.0, 0.0),
            "extent": (breast.a, breast.b, breast.b_down),
            "tip": max(breast.hmax, 0.01),
        }
    tip = max(float(np.percentile(H[up], 98)), 0.005)
    weight = np.clip(H[up], 0, tip) ** 2  # the mound, not its low edges
    cx = float((weight * x[up]).sum() / weight.sum())
    cy = float((weight * y[up]).sum() / weight.sum())
    mound = H > 0.15 * tip
    dx, dy = x[mound] - cx, y[mound] - cy
    least = 0.4 * min(breast.a, breast.b)

    def reach(values):
        return max(float(np.percentile(values, 97)), least) if len(values) > 5 else breast.a

    extent = (reach(np.abs(dx)), reach(dy[dy > 0]), reach(-dy[dy < 0]))
    return {"centre": (cx, cy), "extent": extent, "tip": tip}


LAYER_LIFT = 0.01  # m: the most a layer keeps of its distance above the piece under it
LAYER_REACH = 0.015  # m: how far below a point the piece under it is looked for
LAYER_DEPTH = 0.0008  # m: what lies this much below a point is a layer under it
LAYER_KEEP = 0.001  # m: what a layer keeps above the one under it, however flat the chest


def layer_lift(meshes, walls):
    """Per mesh, how far each point of a breast region lies above the layer under it (a top
    on the skin, a clasp on a strap), at most LAYER_LIFT, along the wall's normal. The layer
    under a point is any surface straight below it along its own normal: LAYER_DEPTH or more
    below, within a 45 degree cone (the same surface around a point lies across it, and a
    top is often one piece with the skin it covers). The chest's shrink keeps that much
    apart: without it every layer met on the wall at Size 0, and skin and clothes showed
    through each other. (layer_pairs keeps their order where these distances disagree.)"""
    key = (tuple(o.name for o in meshes), id(walls))
    cached = _wall_cache.get("lift")
    if cached is not None and cached[0] == key:
        return cached[1]
    from mathutils.kdtree import KDTree

    left_normal = walls["L"]["m"].N if "L" in walls else None
    right_normal = walls["R"]["m"].N if "R" in walls else None
    pts, nrms, owners = [], [], []
    for obj in meshes:
        data = mesh_data(obj)
        P = data["base"]
        region = np.zeros(len(P))
        for w in walls.values():
            _h, x, y = w["m"].coords(P)
            region = np.maximum(region, _bilinear(w["region"], w["cell"], w["span"], x, y))
        sel = np.nonzero(region > 0.02)[0] if "_cloth_" in data["part"] else np.zeros(0, int)
        pts.append(P[sel])
        nrms.append(data["nrm"][sel])
        owners.append((obj.name, sel))
    out = {obj.name: np.zeros(len(mesh_data(obj)["base"])) for obj in meshes}
    every = np.concatenate(pts) if pts else np.zeros((0, 3))
    if len(every):
        normals = np.concatenate(nrms)
        tree = KDTree(len(every))
        for i, co in enumerate(every):
            tree.insert(co, i)
        tree.balance()

        def below(co, n, wall_n, reach):
            """The deepest layer under a point within `reach`, along the wall's normal."""
            found = tree.find_range(co, reach)
            if not found:
                return 0.0
            d = co - every[[i for _co, i, _dist in found]]
            depth = d @ n
            side = np.linalg.norm(d - depth[:, None] * n[None, :], axis=1)
            under = (depth > LAYER_DEPTH) & (side < depth)
            return float(max((d[under] @ wall_n).max(), 0.0)) if under.any() else 0.0

        start = 0
        for name, sel in owners:
            lift = out[name]
            for j, v in enumerate(sel):
                co, n = every[start + j], normals[start + j]
                wall_n = left_normal if co[0] >= 0 else right_normal
                if wall_n is None:
                    wall_n = left_normal if left_normal is not None else right_normal
                lift[v] = min(below(co, n, wall_n, LAYER_REACH), LAYER_LIFT)
            start += len(sel)
    _wall_cache["lift"] = (key, out)
    return out


CHEST_BASE_MIN = 0.7  # below the game's size the breast's base keeps this much of its size


def chest_scales(size, depth=1.0):
    """How a breast below the game's size shrinks: (f, g), the scale of its base (sideways
    and up and down) and of its height above the chest wall, at a volume f * f * g = size.
    Near 1 it shrinks evenly in every direction, like a smaller breast (f = g, about
    size ** (1/3)); the smaller, the more it flattens instead: the base stops shrinking at
    CHEST_BASE_MIN, so a small breast never becomes a ball on a flat chest, and at 0 it is
    flat. Depth shifts the split: deep keeps more height on a narrower base, shallow a wider
    base with less height. At 1 nothing changes, whatever the Depth."""
    s = float(np.clip(size, 0.0, 1.0))
    f = CHEST_BASE_MIN + (1.0 - CHEST_BASE_MIN) * s * s * (2.0 - s)
    f **= 1.6 ** (float(np.clip(depth, *LIMITS["chest_shape"])) - 1.0)
    return f, min(s / (f * f), 1.2)


def _round_profile(H, tip, g, roundness, size):
    """Heights above the wall after the shrink: g * H, reshaped by Roundness the more the
    breast shrinks: round keeps its sides full (a dome), conical keeps the height at its
    tip and lets the sides fall away. Layers keep their order (a rising function of H)."""
    r = float(np.clip(roundness, *LIMITS["chest_round"])) * (1.0 - float(np.clip(size, 0, 1)))
    if abs(r) < 1e-6:
        return g * H
    e = 2.0 ** (-0.8 * r)
    rel = H / tip
    return g * tip * np.where(rel < 1.0, np.clip(rel, 0.0, 1.0) ** e, rel)


def _shrink_side(P, w, size, f, g, roundness, lift=None):
    """One breast's shrink of points P (see shrink_to_wall): the move along the wall and
    the move straight out of it."""
    m, cell, span = w["m"], w["cell"], w["span"]
    h, x, y = m.coords(P)
    wall0 = _bilinear(w["wall"], cell, span, x, y)
    inside = smoothstep(0.02, 0.15, _bilinear(w["region"], cell, span, x, y))
    H = np.maximum(h - wall0 - (0.0 if lift is None else lift), 0.0)
    cx, cy = w["centre"]
    ax, ay_up, ay_down = w["extent"]
    dx, dy = x - cx, y - cy
    rho = np.sqrt((dx / ax) ** 2 + (dy / np.where(dy >= 0, ay_up, ay_down)) ** 2)
    near = smoothstep(-0.03, -0.005, h - wall0)  # on the chest, not its back
    # the base draws in towards the breast's middle: fully over its core, less towards its
    # rim and not at all half its size again beyond it (no fold: what lies further out
    # always moves less)
    pull = (f - 1.0) * (1.0 - smoothstep(0.6, 1.5, rho)) * near * inside
    # sideways less and less towards the body's centre line, where it stops: each side
    # drawn to its own breast, a ribbon down the middle (Luruka's) was pulled apart
    middle = abs(float((m.B + cx * m.L + cy * m.U)[0]))
    inner = (dx < 0) & (np.abs(P[:, 0]) < middle)
    dx = np.where(inner, dx * np.abs(P[:, 0]) / max(middle, 1e-6), dx)
    x1, y1 = x + pull * dx, y + pull * dy
    wall1 = _bilinear(w["wall"], cell, span, x1, y1)
    # each point keeps its place over the wall where it lands, its height above it shrunk
    dh = (wall1 - wall0) + inside * (_round_profile(H, w["tip"], g, roundness, size) - H)
    along = (pull * dx)[:, None] * m.L[None, :] + (pull * dy)[:, None] * m.U[None, :]
    return along, dh[:, None] * m.N[None, :]


def shrink_to_wall(P, walls, size, depth=1.0, roundness=0.0, lift=None):
    """Below the game's size the breast shrinks towards the chest wall under it: its base
    draws in towards its middle and its height above the wall shrinks (chest_scales), so
    it becomes a smaller breast and, towards 0, a flat chest. Points move along the wall
    and keep their height above it less the shrink, so nothing goes below the wall (the
    ribs never cave in), layers keep their order and the chest around the breast stays.
    Each point goes towards the wall of its own side of the body (both regions reach the
    middle, and the other side's wall there can lie lower). `lift`: how far each point lies
    above the piece under it (layer_lift); it stays that far above the wall. Returns the
    move along the wall and the move out of it (towards it: negative)."""
    f, g = chest_scales(size, depth)
    left = smoothstep(-0.01, 0.01, P[:, 0])  # the left breast's side (characters face -Y)
    along, out = np.zeros_like(P), np.zeros_like(P)
    for side, w in walls.items():
        a, b = _shrink_side(P, w, size, f, g, roundness, lift)
        share = (left if side == "L" else 1 - left)[:, None]
        along += a * share
        out += b * share
    return along, out


def layer_pairs(items, walls):
    """Per breast side, the layers lying on each other over the chest: (outer point, the
    point under it, their distance along the wall's normal), as positions in the items'
    concatenated points. Under means straight below along the wall's normal (within 3 mm
    sideways), up to 60 mm deeper: a top over the skin, a trim over the top, a ribbon on the
    dress (Luruka's lies 0.2 mm over it), the underside of a breast over the chest. A layer is
    another piece of mesh (0.1 mm or more deeper), or lies 0.5 mm or more under the point
    along the point's own normal (layer_lift's cone): points of one surface where it runs
    steeply back (the side of a breast) are not layers. Hair, arms and ornaments keep out of
    the shrink and have no say."""
    key = (tuple(obj.name for obj, *_rest in items), id(walls))
    cached = _wall_cache.get("pairs")
    if cached is not None and cached[0] == key:
        return cached[1]
    from mathutils.kdtree import KDTree

    P = np.concatenate([data["base"] for _obj, data, *_rest in items])
    normals = np.concatenate([data["nrm"] for _obj, data, *_rest in items])
    island = np.concatenate(
        [k * 1_000_000 + _islands(data) for k, (_obj, data, *_rest) in enumerate(items)]
    )
    usable = []
    for obj, data, *_rest in items:
        use = np.full(len(data["base"]), "_cloth_" in data["part"])
        use &= (free_share(obj) < 0.5) & (data["arm"] < 0.3)
        pieces = data.get("pieces")
        for sel, _anchor in pieces["ornaments"].values() if pieces else ():
            use[sel] = False
        usable.append(use)
    usable = np.concatenate(usable)
    out = {}
    for side, w in walls.items():
        h, x, y = w["m"].coords(P)
        own = (P[:, 0] >= 0) if side == "L" else (P[:, 0] < 0)
        region = _bilinear(w["region"], w["cell"], w["span"], x, y) > 0.02
        sel = np.nonzero(usable & own & region & (h > -0.06))[0]
        if not len(sel):
            continue
        tree = KDTree(len(sel))
        for i, (a, b) in enumerate(zip(x[sel], y[sel], strict=True)):
            tree.insert((a, b, 0.0), i)
        tree.balance()
        outer, inner = [], []
        for i, (a, b) in enumerate(zip(x[sel], y[sel], strict=True)):
            for _co, j, _dist in tree.find_range((a, b, 0.0), 0.003):
                if 0.0001 < h[sel[i]] - h[sel[j]] < 0.06:
                    outer.append(sel[i])
                    inner.append(sel[j])
        outer, inner = np.array(outer, dtype=np.int64), np.array(inner, dtype=np.int64)
        d = P[outer] - P[inner]
        depth = np.einsum("ij,ij->i", d, normals[outer])
        across = np.linalg.norm(d - depth[:, None] * normals[outer], axis=1)
        cone = (depth > 0.0005) & (across < depth)
        layer = cone | (island[outer] != island[inner])
        outer, inner = outer[layer], inner[layer]
        out[side] = (outer, inner, h[outer] - h[inner])
    _wall_cache["pairs"] = (key, out)
    return out


def keep_layers(items, walls, moves):
    """However flat the chest, each layer stays at least LAYER_KEEP (or its own distance,
    if less) above the layer under it (layer_pairs): an outer point that came closer is
    pushed back out along the wall's normal. Each point's own lift (layer_lift) is measured
    along its own normal, so on a stack of thin layers (the player's top and its trims)
    the lifts disagreed and the layers met or swapped at small sizes. `moves`: per item,
    the shrink's move, updated in place."""
    Q = np.concatenate([q for *_rest, q in items])
    F = Q + np.concatenate(moves)
    for side, (outer, inner, gap0) in layer_pairs(items, walls).items():
        if not len(outer):
            continue
        n = walls[side]["m"].N
        want = np.minimum(gap0, LAYER_KEEP)
        for _ in range(4):  # stacks of layers: what was pushed may push the one over it
            short = want - (F[outer] - F[inner]) @ n
            if short.max() <= 1e-6:
                break
            need = np.zeros(len(F))
            np.maximum.at(need, outer, short)
            F += np.maximum(need, 0.0)[:, None] * n[None, :]
    start = 0
    for k, (*_rest, q) in enumerate(items):
        moves[k] = F[start : start + len(q)] - q
        start += len(q)


def _room(P, walls, lift):
    """How far each point may go back towards the walls: its height above its side's wall
    (both walls blended across the middle, as shrink_to_wall), less its layer lift."""
    left = smoothstep(-0.01, 0.01, P[:, 0])
    room = np.zeros(len(P))
    for side, w in walls.items():
        h, x, y = w["m"].coords(P)
        wall = _bilinear(w["wall"], w["cell"], w["span"], x, y)
        room += np.maximum(h - wall - lift, 0.0) * (left if side == "L" else 1 - left)
    return room


def shrink_chest(items, walls, s):
    """The chest's shrink below the game's size (shrink_to_wall), after everything else:
    each point lands over the wall, at least its distance above the piece under it (so no
    layer is carried below the wall, and layers stay apart). Cloth hanging in front of the
    breast follows the breast under it; arms, hair, ears, tails and ornaments keep out of
    it (hold_pieces puts the last ones back)."""
    size = s["chest_size"]
    if not walls or size >= 1.0:
        return
    shape = (size, s.get("chest_shape", 1.0), s.get("chest_round", 0.0))
    lifts = layer_lift([obj for obj, *_rest in items], walls)
    moves = []
    for obj, data, P, _Q in items:
        moves.append(np.zeros_like(P))
        if "_cloth_" not in data["part"]:
            continue
        lift = lifts[obj.name]
        pieces = data.get("pieces")
        loose = pieces is not None and pieces["loose"].any()
        if loose:  # hanging cloth stays as far above the body as it hung, up to LAYER_LIFT
            hangs = pieces["loose"] > 0.01
            lift = np.where(hangs, np.maximum(lift, np.clip(pieces["gap"], 0, LAYER_LIFT)), lift)
        along, out = shrink_to_wall(P, walls, *shape, lift)
        move = along + out
        if loose:
            # hanging cloth comes back with the breast it rests on: as far as the body point
            # under it moves, or its own shrink if that is further (a dress falling straight
            # down from a large bust, Lan Xiangzi's, followed only the underbust under it and
            # stood out like a shelf)
            f_along, f_out = shrink_to_wall(pieces["S"], walls, *shape)
            reach = pieces["reach"][:, None]
            f_out = reach * f_out
            length = np.linalg.norm(f_out, axis=1)  # never below the wall (and its lift)
            f_out *= np.minimum(1.0, _room(P, walls, lift) / np.maximum(length, 1e-9))[:, None]
            follow = reach * f_along + f_out
            further = (follow * follow).sum(axis=1) > (move * move).sum(axis=1)
            a = pieces["loose"][:, None]
            move = (1 - a) * move + a * np.where(further[:, None], follow, move)
        moves[-1] = move * (1 - smoothstep(0.3, 0.6, data["arm"]))[:, None]
    keep_layers(items, walls, moves)
    for (_obj, _data, _P, Q), move in zip(items, moves, strict=True):
        Q += move


def shape_mound(P, nrm, m, mask, s):
    """Fullness (upper against lower part, at about the same volume) and Spread (the
    breast turns about its base, so the tip points in or out)."""
    full, spread = s.get("chest_fullness", 0.0), s.get("chest_spread", 0.0)
    if abs(full) < 1e-6 and abs(spread) < 1e-6:
        return np.zeros_like(P)
    h, x, y = m.coords(P)
    scale = math.sqrt(max(s["chest_size"], 0.0))
    yy = y / np.where(y >= 0, m.b, m.b_down)
    mound = mask * smoothstep(0.0, 0.5 * m.hmax, h)
    upper, lower = smoothstep(-0.3, 0.7, yy), smoothstep(0.3, -0.7, yy)
    d = (full * 0.35 * m.hmax * scale * mound * (upper - lower))[:, None] * nrm
    d += (spread * 0.3 * scale * np.maximum(h, 0.0) * mask)[:, None] * m.L[None, :]
    return d


def move_mound(P, m, mask, spacing, height):
    """Shift a mound sideways/vertically with a wide soft falloff (no folds)."""
    if abs(spacing) < 1e-9 and abs(height) < 1e-9:
        return np.zeros_like(P)
    shift = spacing * m.L + height * m.U
    return mask[:, None] * shift[None, :]


def grow_balloon(P, m, center, mask, size, lift, upper=0.0):
    """Push everything in the mask outward from an interior center (skirts follow). The
    whole buttock fills. Upper (at any size) moves volume up into a full, high shelf with a
    flatter lower part, or down into a heavy, low butt; with size it also steers the
    growth."""
    h, _, y = m.coords(P)
    mask = mask * smoothstep(-0.01, 0.02, h)
    if not mask.any() or abs(size - 1) < 1e-6 and abs(lift) < 1e-6 and abs(upper) < 1e-6:
        return np.zeros_like(P)
    grow = size - 1.0
    r = P - center
    dist = np.linalg.norm(r, axis=1, keepdims=True) + 1e-9
    up = (r / dist) @ m.U
    above, below = np.maximum(up, 0), np.maximum(-up, 0)
    gain = 1 + 0.9 * upper * above - (0.2 + 0.5 * upper) * below
    d = r * (grow * 0.9 * np.maximum(gain, 0.2))[:, None]
    reach = np.clip(np.maximum(h, 0) / m.hmax, 0, 1.5)
    if abs(upper) > 1e-6:
        yy = y / np.where(y >= 0, m.b, m.b_down)
        shelf = smoothstep(-0.3, 0.5, yy) - 0.7 * smoothstep(0.1, -0.7, yy)
        amount = (
            upper * 0.32 * m.hmax * math.sqrt(max(size, 0.3)) * shelf * smoothstep(0.0, 0.4, reach)
        )
        d += (
            amount[:, None] * (r / dist)
            + (upper * 0.1 * m.hmax * smoothstep(0.0, 0.6, reach))[:, None] * m.U
        )
    droop = max(0.0, 0.1 * grow) - 0.2 * lift
    d -= (droop * m.hmax * reach * reach)[:, None] * m.U
    return d * mask[:, None]


def grow_thigh_back(P, nrm, m, size, k):
    """Under a grown butt the back of the upper thigh fills out a little with it, so the
    butt blends into the thigh instead of ending in a step: a third of the butt's growth at
    first, less and less as the butt gets bigger (it then overhangs the thigh in a fold
    instead of fattening it), fading out 10 cm below the buttock."""
    grow = size - 1.0
    if abs(grow) < 1e-6:
        return np.zeros_like(P)
    h, x, y = m.coords(P)
    edge = -m.b_down  # the buttock's lower edge
    below = smoothstep(edge + 0.04 * k, edge - 0.01 * k, y) * (
        1 - smoothstep(edge - 0.03 * k, edge - 0.10 * k, y)
    )
    across = np.clip(1 - (x / (1.15 * m.a)) ** 2, 0, 1)
    back = smoothstep(0.0, 0.4, nrm @ m.N) * smoothstep(-0.04, 0.0, h)
    fill = grow / (1.0 + max(grow, 0.0))  # grows less and less with the butt
    amount = fill * 0.3 * m.hmax * below * across * back
    return amount[:, None] * nrm


def belly_params(s, k):
    """Centre height, half width and sag of the belly bump (from the belly sliders)."""
    return {
        "yc": (-0.01 + 0.05 * s.get("belly_height", 0.0)) * k,
        "wx": 0.08 * k * s.get("belly_width", 1.0),
        "sag": s.get("belly_sag", 0.0),
    }


def belly_mask(P, m, k, bp=None):
    bp = bp or belly_params({}, k)
    h, x, y = m.coords(P)
    sag = bp["sag"]
    below = 0.085 * k * max(1 + 0.4 * sag, 0.6)
    above = 0.06 * k * max(1 - 0.3 * sag, 0.6)
    dy = y - bp["yc"]
    sy = np.where(dy >= 0, above, below)
    bump = np.exp(-0.5 * ((x / bp["wx"]) ** 2 + (dy / sy) ** 2))
    return bump * smoothstep(-0.05, 0.03, h)


def fold_line(m, s, k):
    """Height of the hip-line fold: the belly mass sits above it and hangs over it (Fold
    height moves it)."""
    return m.B[2] - 0.055 * k + 0.04 * k * s.get("belly_hipline", 0.0)


def belly_top(m, s, k):
    """Height where the belly meets the underbust (Height moves it only a little: it moves
    the belly's fullest part, not the fat up under the breasts)."""
    return m.B[2] + 0.11 * k + 0.015 * k * s.get("belly_height", 0.0)


def belly_lateral(P, m, s, k):
    """Across the belly: Gaussian, front layer only; a bigger belly is also wider."""
    bp = belly_params(s, k)
    h, x, _ = m.coords(P)
    sigma = 1.3 * bp["wx"] * (1 + 0.12 * max(s.get("belly", 1.0) - 1.0, 0.0))
    return np.exp(-0.5 * (x / sigma) ** 2) * smoothstep(-0.05, 0.03, h)


def belly_fold_z(P, m, s, k):
    """Height of the belly's lower edge per vertex: the hip-line fold, rising towards the
    hips (a U, as the groin lines run up to the hip bones)."""
    bp = belly_params(s, k)
    _, x, _ = m.coords(P)
    return fold_line(m, s, k) + 0.035 * k * np.minimum((x / (1.45 * bp["wx"])) ** 4, 2.0)


def belly_region(P, m, s, k):
    """Where the belly mass is, 0..1: between the hip-line fold and the underbust."""
    z0, top = belly_fold_z(P, m, s, k), belly_top(m, s, k)
    v = P[:, 2] - z0
    inside = smoothstep(-0.004 * k, 0.02 * k, v) * (
        1 - smoothstep(top - z0 - 0.04 * k, top - z0, v)
    )
    return belly_lateral(P, m, s, k) * inside


def _bezier(P0, P1, P2, P3, n):
    t = np.linspace(0.0, 1.0, n)[:, None]
    return (1 - t) ** 3 * P0 + 3 * (1 - t) ** 2 * t * P1 + 3 * (1 - t) * t**2 * P2 + t**3 * P3


def belly_profile(p, H, vtip, hang, crease=0.5, top=0.0, n=48):
    """Side profile of a grown belly, from the hip-line fold (0, 0) to the underbust (0, H),
    as (forward, up) points evenly spaced along it, and the fraction of the length where the
    front-most point (p, vtip) is. The apron's underside leaves the fold in a straight line
    at an angle to the body (Crease: high, it runs down almost flat against the body, a
    tight V; low, it opens wide), then rounds under the bottom, `hang` below the fold, and
    comes up to the front-most point. Above it the upper belly runs back to the underbust
    almost along the body (`top` > 0 fills it out), so the mass sits low, not under the
    breasts. With p = 0 it is the straight original line, so small sizes change little."""
    theta = math.radians(68.0 - 60.0 * float(np.clip(crease, 0.0, 1.0)))  # from straight down
    A, F, T = np.zeros(2), np.array([p, vtip]), np.array([0.0, H])
    t0 = np.array([math.sin(theta), -math.cos(theta)])
    # the straight underside reaches about 60% of the hang (never past half the reach)
    ell = min(0.6 * hang / max(math.cos(theta), 1e-3), 0.5 * p / max(math.sin(theta), 1e-3))
    S = A + t0 * ell
    line = A + np.linspace(0.0, 1.0, n // 3)[:, None] * (S - A)
    # round bottom: from the straight part down to the lowest point (level there), then up
    # to the front-most point; two round arcs, so a long apron stays round, not pointed
    L = np.array([S[0] + 0.4 * max(p - S[0], 0.0), -hang])
    a = 0.55 * float(np.linalg.norm(L - S))
    low = _bezier(S, S + t0 * a, L - np.array([a, 0.0]), L, n // 2)[1:]
    ax, ay = 0.55 * (p - L[0]), 0.55 * (vtip + hang)
    rise = _bezier(L, L + np.array([ax, 0.0]), F - np.array([0.0, ay]), F, n // 2)[1:]
    bottom = np.concatenate([low, rise])
    span = H - vtip
    # a belly reaching far forward against its height keeps a round front, not a wedge
    full = 0.32 * float(smoothstep(0.6, 1.5, p / max(span, 1e-6)))
    C1 = F + np.array([0.0, (0.42 + full + 0.15 * top) * span])
    C2 = T + np.array([(0.12 + 0.2 * max(top, 0.0)) * p, -0.45 * span])
    upper = _bezier(F, C1, C2, T, n)[1:]
    pts = np.concatenate([line, bottom, upper])
    t = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    t /= max(t[-1], 1e-9)
    return t, pts, float(t[len(line) + len(bottom) - 1])


def _profile_area(pts):
    """Side area between a profile and the original line (its volume per width)."""
    f, v = pts[:, 0], pts[:, 1]
    return 0.5 * abs(float(np.sum(f[:-1] * v[1:] - f[1:] * v[:-1])))


def belly_shape(s, k, H):
    """Front-most reach, its height and the apron's hang below the fold of a grown belly.
    Apron adds a flap of fat low down: it hangs further over the fold, the fullest point
    drops and the bottom reaches further forward (more volume), while the upper belly stays.
    Gravity at constant volume: Softness or Sag let the mass sit lower and hang further, and
    the reach adjusts so the side area (volume) stays that of the firm belly with the same
    apron."""
    grow = max(s["belly"] - 1.0, 0.0)
    sag = s.get("belly_sag", 0.0)
    soft = s.get("belly_soft", 0.4)
    apron = s.get("belly_apron", 0.3)
    crease = s.get("belly_crease", 0.5)
    p0 = 0.058 * k * grow * (1.0 + 0.45 * (apron - 0.3))
    if p0 <= 0:
        return 0.0, 0.4 * H, 0.0

    def hang(p, soft, sag):  # a very large belly also hangs lower (it can't go up)
        big = 1.0 + 0.7 * float(smoothstep(0.4, 1.2, p / H))
        base = (0.15 + 0.9 * apron) * (0.7 + 0.6 * soft) + 0.1 * sag
        return p * float(np.clip(base * big, 0.05, 1.8))

    lift = 0.035 * k * s.get("belly_height", 0.0)  # Height moves the fullest part

    def front(soft, sag):
        return float(
            np.clip(H * (0.38 - 0.1 * sag - 0.12 * soft - 0.12 * apron) + lift, 0.14 * H, 0.62 * H)
        )

    target = _profile_area(
        belly_profile(p0, H, front(0.0, 0.0), hang(p0, 0.0, 0.0), crease, -sag)[1]
    )
    vtip = front(soft, sag)
    p = p0
    for _ in range(4):  # the reach that keeps the volume
        area = _profile_area(belly_profile(p, H, vtip, hang(p, soft, sag), crease, -sag)[1])
        p *= target / max(area, 1e-12)
    return p, vtip, hang(p, soft, sag)


def _belly_map(P, m, s, k):
    """Where each vertex goes on a grown belly's side profile: forward and up offsets, the
    profile's outward direction there (forward, up parts), the weight across, the reach."""
    top = belly_top(m, s, k)
    z0 = belly_fold_z(P, m, s, k)
    H0 = top - fold_line(m, s, k)
    p, vtip, hang = belly_shape(s, k, H0)
    t, pts, t_front = belly_profile(
        p, H0, vtip, hang, s.get("belly_crease", 0.5), -s.get("belly_sag", 0.0)
    )
    tan = np.gradient(pts, axis=0)
    tan /= np.linalg.norm(tan, axis=1, keepdims=True) + 1e-12
    H = np.maximum(top - z0, 0.03 * k)  # shorter towards the hips (the fold rises)
    v = P[:, 2] - z0
    s_v = np.clip(v / H, 0.0, 1.0)
    # more skin grows below the navel than above it: the skin from the fold to the navel
    # makes the whole underside and apron, so the navel sits at the front. None of this at
    # small sizes, where nothing hangs.
    s_n = np.clip((m.B[2] + NAVEL * k - z0) / H, 0.15, 0.85)
    grown = min(p / (0.03 * k), 1.0)
    a = np.clip(s_n + (t_front - s_n) * grown, 0.05, 0.95)
    sv = np.where(s_v < s_n, s_v / s_n * a, a + (s_v - s_n) / (1 - s_n) * (1 - a))
    navel = s.get("belly_navel", 0.0)
    if navel and grown > 0:
        # Navel slides the skin round the navel up or down along the surface; the skin
        # further away stays where it was, so the belly keeps its shape
        x = m.coords(P)[1]
        local = np.exp(-0.5 * ((sv - a) / 0.18) ** 2) * np.exp(-0.5 * (x / (0.07 * k)) ** 2)
        sv = np.clip(sv + 0.2 * navel * grown * local, 0.0, 1.0)  # (stays in order)
    fwd = np.interp(sv, t, pts[:, 0])
    up = (np.interp(sv, t, pts[:, 1]) / H0) * H - v
    out_f, out_u = np.interp(sv, t, tan[:, 1]), -np.interp(sv, t, tan[:, 0])
    w = belly_lateral(P, m, s, k) * (v > 0) * (v < H)
    return fwd, up, out_f, out_u, w, p


def grow_belly(P, m, s, k):
    """Belly size. Growing: the front of the abdomen between the hip-line fold and the
    underbust takes a ball's side profile, round at the bottom and hanging over the fold
    (more with Softness, Sag or Apron), fullest a little below the middle. Shrinking: a
    flatter front."""
    grow = s["belly"] - 1.0
    if abs(grow) < 1e-6:
        return np.zeros_like(P)
    bp = belly_params(s, k)
    h, x, y = m.coords(P)
    sag = bp["sag"]
    if grow < 0:
        w = belly_mask(P, m, k, bp)
        lower = np.clip(-(y - bp["yc"]) / (0.07 * k), -1.0, 1.0)  # +1 below the centre
        d = (grow * 0.055 * k * w * (1 + 0.35 * sag * lower))[:, None] * m.N
        d += (grow * 0.25 * s.get("belly_width", 1.0) * w * x)[:, None] * m.L
        droop = 0.1 + 0.25 * max(sag, 0.0) - 0.15 * max(-sag, 0.0)
        d -= (grow * droop * w * np.maximum(h, 0))[:, None] * m.U
        return d
    fwd, up, _, _, w, p = _belly_map(P, m, s, k)
    d = (w * fwd)[:, None] * m.N + (w * up)[:, None] * m.U
    # the sides fill out where the front does (round outline from the front, not a box)
    spread = grow * 0.25 * s.get("belly_width", 1.0) * w * fwd / max(p, 1e-9)
    d += (spread * x)[:, None] * m.L
    return d


def belly_fold(P, m, s, k):
    """A soft crease under the belly with a small roll of flesh above it (not smoothed, so
    it stays crisp; deeper on a bigger belly)."""
    fold = s.get("belly_fold", 0.0)
    if fold <= 0:
        return np.zeros_like(P)
    bp = belly_params(s, k)
    h, x, y = m.coords(P)
    yf = bp["yc"] + (0.01 + 0.07 * s.get("belly_fold_height", 0.0)) * k  # 0 = navel
    lat = np.exp(-0.5 * (x / (0.11 * k * s.get("belly_width", 1.0))) ** 2)
    front = smoothstep(0.02 * k, 0.07 * k, h)
    amount = fold * (1.0 + min(max(s["belly"] - 1.0, 0.0), 1.0)) * lat * front  # (0.9.16 range)
    crease = np.exp(-0.5 * ((y - yf) / (0.012 * k)) ** 2)
    roll = np.exp(-0.5 * ((y - yf - 0.03 * k) / (0.02 * k)) ** 2)
    d = (-0.02 * k * amount * crease)[:, None] * m.N
    d += (0.016 * k * amount * roll)[:, None] * (0.8 * m.N - 0.5 * m.U)
    return d


LEG_PARTS = ("Leg", "Foot", "Toe")


def leg_sides(obj):
    """Per vertex, how much of its skinning hangs on the left and on the right leg's bones,
    and both together (original game weights)."""
    data = mesh_data(obj)
    if "legs" not in data:
        names, idx, wts = weight_backup(obj)
        leg = [any(p in n for p in LEG_PARTS) for n in names]
        left = np.array([g and n.startswith("Left") for g, n in zip(leg, names, strict=True)])
        right = np.array([g and n.startswith("Right") for g, n in zip(leg, names, strict=True)])
        on_left = (wts * left[idx]).sum(axis=1) if len(names) else np.zeros(len(idx))
        on_right = (wts * right[idx]).sum(axis=1) if len(names) else np.zeros(len(idx))
        data["legs"] = (on_left, on_right, on_left + on_right)
    return data["legs"]


def leg_membership(P, legs, side_sign):
    """How much each vertex belongs to the thigh on one side (1: left, -1: right). Leg
    skinning decides: inner thighs that touch reach across the centre plane, and a side
    cut there left their upper part unchanged (a step in the thigh). Vertices that hang on
    no leg bone (skirts, the crotch of a garment) go by the side they lie on."""
    by_side = smoothstep(-0.003, 0.003, side_sign * P[:, 0])
    if legs is None:
        return by_side
    left, right, total = legs
    own = (left if side_sign > 0 else right) / np.maximum(total, 1e-9)
    trust = smoothstep(0.1, 0.3, total)
    return trust * own + (1 - trust) * by_side


def _leg_fields(obj, P):
    """For evening out the layers per leg: how much a vertex reads the left field (its own
    leg's; the rest of the body by the side it lies on), and how much it counts in the left
    and in the right field (a leg's vertices only in their own side's, the rest in both)."""
    left, _right, total = leg_sides(obj)
    trust = smoothstep(0.1, 0.3, total)
    own_left = left / np.maximum(total, 1e-9)
    read_left = trust * own_left + (1 - trust) * smoothstep(-0.01, 0.01, P[:, 0])
    return read_left, 1 - trust * (1 - own_left), 1 - trust * own_left


def thigh_mask(P, a0, a1, radius, side_w):
    axis = a1 - a0
    t = (P - a0) @ axis / axis.dot(axis)
    closest = a0 + np.clip(t, 0, 1)[:, None] * axis
    dist = np.linalg.norm(P - closest, axis=1)
    # soft tissue of the upper thigh: full near the top, fading out well above the knee
    w = smoothstep(-0.05, 0.12, t) * (1 - smoothstep(0.3, 0.7, t))
    w *= 1 - smoothstep(radius * 0.75, radius, dist)
    return w * side_w


def girth(P, a0, a1, factor, t_lo, t_hi, radius, side_w=None):
    """Scale distance from the a0->a1 axis by factor, faded along the axis and by distance;
    side_w: how much each vertex belongs to this limb (None: all)."""
    if abs(factor - 1) < 1e-6:
        return np.zeros_like(P)
    axis = a1 - a0
    t = (P - a0) @ axis / axis.dot(axis)
    closest = a0 + np.clip(t, 0, 1)[:, None] * axis
    r = P - closest
    dist = np.linalg.norm(r, axis=1)
    w = smoothstep(t_lo[0], t_lo[1], t) * (1 - smoothstep(t_hi[0], t_hi[1], t))
    w *= 1 - smoothstep(radius * 0.75, radius, dist)
    if side_w is not None:
        w *= side_w
    return r * (factor - 1) * w[:, None]


def chest_shared(meshes, frames):
    """Per breast, the growth mask shared by every layer at one spot (skin, bra cup, the
    cup's trim), and for pieces at an angle to the spot's surface (trims, frames, edges)
    also its growth direction and height. Each mesh has its own skin weights and normals,
    so per-vertex values grow the cup, its trim and the skin under it by different amounts
    in different directions: the trim cracks away from the cup, the skin pokes out between
    the cups and jewellery on the breast breaks up. Surfaces lying along the spot's surface
    keep their own direction (the breast keeps its round curvature), as do surfaces lying
    more than about 2 cm deeper (the underside of a breast). The shared direction is the
    outer surface's own (inner shells and the backs of trims face inward: averaged in, they
    would flatten the growth into a tube)."""
    key = tuple(o.name for o in meshes)
    if _shared_cache.get("key") == key:
        return _shared_cache["value"]
    out = {o.name: {} for o in meshes}
    for side in ("L", "R"):
        m = frames.get(f"chest_{side}")
        if m is None:
            continue
        f_mask, f_wide, f_nrm = _Field(m), _Field(m), _Field(m)
        top = np.full((f_mask.n, f_mask.n), -np.inf)  # outermost surface per spot
        own = {}
        for obj in meshes:
            data = mesh_data(obj)
            if "_cloth_" not in data["part"]:
                continue
            P = data["base"]
            front = m.coords(P)[0] > -0.012
            mask = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), 0.8 * footprint(P, m))
            wide = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), footprint(P, m, 1.6))
            own[obj.name] = (mask, wide, front)
            sel = front & (wide > 0.01)
            if sel.any():
                ones = np.ones(int(sel.sum()))
                np.maximum.at(top, f_mask._cells(P[sel]), m.coords(P[sel])[0])
                f_mask.add(P[sel], mask[sel], ones)
                f_wide.add(P[sel], wide[sel], ones)
        if f_mask.sum is None:
            continue
        f_mask.finish(1)
        f_wide.finish(1)
        pad = np.pad(top, 1, constant_values=-np.inf)
        n_ = f_mask.n
        top = np.max(
            [pad[1 + a : 1 + a + n_, 1 + b : 1 + b + n_] for a in (-1, 0, 1) for b in (-1, 0, 1)],
            axis=0,
        )
        inner = m.B - 0.5 * m.hmax * m.N  # inside the chest: outer surfaces face away from it
        for obj in meshes:
            if obj.name not in own:
                continue
            data = mesh_data(obj)
            P, nv = data["base"], data["nrm"]
            mask, wide, front = own[obj.name]
            outer = top[f_mask._cells(P)] - m.coords(P)[0] < 0.012
            facing = np.einsum("ij,ij->i", nv, P - inner) > 0
            sel = front & (wide > 0.01) & outer & facing
            if sel.any():
                f_nrm.add(P[sel], nv[sel], np.maximum(mask[sel], 0.05))
        if f_nrm.sum is None:
            continue
        f_nrm.finish(1)
        # the outermost layer's own tip height: growth is graded by height up to it (graded by
        # the skin's, a cup standing off the skin would grow evenly over its front: a tube)
        inside = (f_mask.grid > 0.5) & np.isfinite(top)
        tip = max(float(top[inside].max()) if inside.any() else m.hmax, m.hmax)
        for obj in meshes:
            if obj.name not in own:
                continue
            data = mesh_data(obj)
            P, n_own = data["base"], data["nrm"]
            mask, wide, front = own[obj.name]
            use = front & (f_mask.covered(P) > 0)
            n = f_nrm.at(P)
            n = n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)
            h_own = m.coords(P)[0]
            h_top = top[f_mask._cells(P)]
            deep = h_top - h_own  # how far below the outermost surface
            alike = (1 - smoothstep(0.015, 0.03, deep)) * use
            # a surface lying along the spot's surface keeps its own direction (the breast's
            # own curvature keeps it round); trims, frames and edges at an angle to it take
            # the shared one
            alike *= 1 - smoothstep(0.55, 0.85, np.einsum("ij,ij->i", n, n_own))
            n = n_own + alike[:, None] * (n - n_own)
            n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
            h_spot = np.where(np.isfinite(h_top), h_own + alike * (h_top - h_own), h_own)
            out[obj.name][side] = (
                np.where(use, f_mask.at(P), mask),
                np.where(use, f_wide.at(P), wide),
                n,
                h_spot,
                tip,
            )
    _shared_cache["key"], _shared_cache["value"] = key, out
    return out


def displacement(P, data, s, frames):
    """Every shape slider's change except the belly's (recompute smooths that one less)."""
    lm, k = frames["lm"], frames["lm"]["k"]
    N = data["nrm"]
    d = np.zeros_like(P)
    raised = []  # per breast: what chest Height moves (with the gap to the centre line)
    for side, sx in (("L", 1.0), ("R", -1.0)):
        chest = frames[f"chest_{side}"]
        if chest is not None and "_cloth_" in data["part"]:
            h = chest.coords(P)[0]
            shared = data.get("chest_shared", {}).get(side)
            if shared is not None:  # shared by the layers at each spot (chest_shared)
                mask, wide, nrm, h_spot, tip = shared
            else:
                mask = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), 0.8 * footprint(P, chest))
                wide = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), footprint(P, chest, 1.6))
                nrm, h_spot, tip = N, None, chest.hmax
            d += grow_mound(
                P,
                nrm,
                chest,
                mask,
                s["chest_size"],
                s["chest_lift"],
                s["chest_shape"],
                s.get("chest_round", 0.0),
                h_spot,
                s.get("chest_soft", 0.5),
                tip,
            )
            d += shape_mound(P, nrm, chest, mask, s)
            # Height and Spacing move what lies over the chest, faded deep inside it (the
            # back stays): faded near the surface, the upper chest curving back towards the
            # collarbone stayed while the breast moved, and the top's cups folded under it
            deep = smoothstep(-0.10 * k, -0.03 * k, h)
            d += move_mound(P, chest, wide * deep, s["chest_spacing"] * 0.025 * k, 0.0)
            if abs(s["chest_height"]) > 1e-9:
                if chest.native:
                    region = np.maximum(wide, bridged_footprint(P, chest, 1.6))
                else:  # a flat chest: the whole region moves alike (see plateau_footprint)
                    region = plateau_footprint(P, chest)
                raised.append((chest, region * deep))
        butt = frames[f"butt_{side}"]
        center = butt.B + butt.N * 0.03 * k
        fp = footprint(P, butt)
        side_w = leg_membership(P, data.get("legs"), sx)
        butt_args = (s["butt_size"], s["butt_lift"], s.get("butt_upper", 0.0))
        db = grow_balloon(P, butt, center, fp, *butt_args)
        db += grow_thigh_back(P, N, butt, s["butt_size"], k) * side_w[:, None]
        pieces = data.get("pieces")
        if pieces is not None and pieces["loose"].any() and np.abs(db).max() > 0:
            # cloth hanging away follows the body under it instead of being pushed by how
            # far out it hangs (clear_of_body keeps it out of the grown body)
            S, SN = pieces["S"], pieces["SN"]
            ds = grow_balloon(S, butt, center, footprint(S, butt), *butt_args)
            ds += (
                grow_thigh_back(S, SN, butt, s["butt_size"], k)
                * (leg_membership(S, None, sx)[:, None])
            )
            a = pieces["loose"][:, None]
            db = (1 - a) * db + a * pieces["reach"][:, None] * ds
        d += db
        up, kn = lm["upleg"] * [sx, 1, 1], lm["knee"] * [sx, 1, 1]
        # the thigh's girth, not the buttock over it (that is the butt's): faded only behind
        # the butt's base, where it grows. The outline alone also covers the front of the
        # upper inner thigh, which then kept its size: a step in the thigh
        behind = fp * smoothstep(-0.01, 0.02, butt.coords(P)[0])
        d += (
            girth(P, up, kn, s["thighs"], (-0.05, 0.12), (0.75, 1.0), 0.16 * k, side_w)
            * (1 - 0.85 * behind)[:, None]
        )
    if raised:
        # both breasts move up or down alike and the chest between them with them: one
        # region (not the sum of two, which reached the middle only partly, so the middle
        # of a top lagged behind its cups and they folded under it)
        up = sum(m.U for m, _ in raised)
        up = up / np.linalg.norm(up)
        reach = np.max([w for _, w in raised], axis=0)
        d += (reach * s["chest_height"] * 0.03 * k)[:, None] * up[None, :]
    hips = lm["hips"]
    if abs(s["hips"] - 1) > 1e-6:
        band = smoothstep(hips[2] - 0.2 * k, hips[2] - 0.1 * k, P[:, 2]) * (
            1 - smoothstep(hips[2] + 0.02 * k, hips[2] + 0.1 * k, P[:, 2])
        )
        band *= 1 - smoothstep(0.2 * k, 0.26 * k, np.abs(P[:, 0]))
        d[:, 0] += P[:, 0] * (s["hips"] - 1) * band
    waist_c = (lm["lowback"] + lm["spine"]) / 2
    top, bottom = waist_c + [0, 0, 0.12 * k], waist_c - [0, 0, 0.1 * k]
    d += girth(P, bottom, top, s["waist"], (0.0, 0.35), (0.65, 1.0), 0.22 * k)
    return d


def smooth_field(disp, data, iterations=6, lam=0.5):
    """Laplacian-smooth a displacement field over the mesh, treating seam twins as one."""
    group, gedges, n = data["group"], data["gedges"], data["ngroups"]
    if not len(gedges) or not np.any(disp):
        return disp
    cnt = np.bincount(group, minlength=n).astype(float)
    g = np.stack([np.bincount(group, disp[:, i], minlength=n) for i in range(3)], axis=1)
    g /= np.maximum(cnt, 1)[:, None]
    a, b = gedges[:, 0], gedges[:, 1]
    deg = np.bincount(a, minlength=n) + np.bincount(b, minlength=n)
    has = deg > 0
    for _ in range(iterations):
        acc = np.stack(
            [
                np.bincount(a, g[b, i], minlength=n) + np.bincount(b, g[a, i], minlength=n)
                for i in range(3)
            ],
            axis=1,
        )
        avg = np.where(has[:, None], acc / np.maximum(deg, 1)[:, None], g)
        g = g + lam * (avg - g)
    return g[group]


def _leg_crossers(obj, P):
    """Leg skin lying across the centre plane from its own leg: the inner thighs that touch
    reach over it (Nono's crotch). It moves with its leg, so keep_midline leaves it."""
    left, _right, total = leg_sides(obj)
    own_left = left / np.maximum(total, 1e-9)
    leg = np.where(own_left > 0.8, 1.0, np.where(own_left < 0.2, -1.0, 0.0)) * (total > 0.3)
    return leg * P[:, 0] < 0


def keep_midline(P, d, squeeze=True, free=None):
    """Nothing may cross the body's centre plane (keeps the cleavage from folding). Flesh
    pressed towards it is squeezed into a thin layer that rounds into the cleavage, not a
    flat wall. squeeze=False only stops actual crossing (after the layers were evened out,
    so they aren't squeezed differently). `free`: vertices it leaves alone (_leg_crossers:
    held at the plane, a thinner thigh's crossed-over skin stayed behind its leg)."""
    before = d[:, 0].copy() if free is not None and free.any() else None
    x0 = P[:, 0]
    ax0 = np.abs(x0)
    side = np.sign(x0)
    t = np.where(ax0 > 0.002, (x0 + d[:, 0]) * side, np.inf)  # distance on its own side
    if not squeeze:
        cross = t < 0.1 * ax0
        d[cross, 0] = (side * 0.1 * ax0 - x0)[cross]
    else:
        xc = np.minimum(ax0, 0.01)
        squeeze = t < xc
        if squeeze.any():
            scale = np.maximum(xc[squeeze], 1e-9)
            new = xc[squeeze] * np.exp(np.minimum(t[squeeze] / scale - 1, 0))
            d[squeeze, 0] = side[squeeze] * new - x0[squeeze]
    if before is not None:
        d[free, 0] = before[free]
    return d


def keep_rigid_off_midline(d, P, sel):
    """The final steps for an ornament (vertices `sel`): whatever they did to single
    vertices, it moves as one, and one off the centre plane stays off it as a whole: it is
    moved back as far as its vertex that would cross the most (keep_midline's rule)."""
    rigid(d, P, sel)
    if _centred(P, sel):
        return
    side = np.sign(P[sel, 0].mean())
    x0 = P[sel, 0]
    own = side * x0 > 0.002  # vertices across the plane already at rest stay as they are
    if own.any():
        over = 0.1 * np.abs(x0[own]) - side * (x0[own] + d[sel[own], 0])
        if over.max() > 0:
            d[sel, 0] += side * float(over.max())


SKIRT_ORNAMENTS = ("bell",)  # pieces hanging on a skirt chain that keep their place


def _is_skirt(bone):
    return bone is not None and "skirt" in bone.name.lower()


def _skirt_ornament(bone):
    """A bell hanging on a skirt chain (Anais's at her waist): not part of the skirt's
    length. It keeps its own offset and moves only with the skirt bone it hangs from."""
    low = bone.name.lower() if bone is not None else ""
    return "skirt" in low and any(word in low for word in SKIRT_ORNAMENTS)


def skirt_chains(arm):
    """Per skirt chain (its first bone's name), the chain's bones: the first and every skirt
    bone hanging from it (bells on the chain left out)."""
    chains = {}
    for b in arm.data.bones:
        if _is_skirt(b) and _is_skirt(b.parent) and not _skirt_ornament(b):
            root = b.parent
            while _is_skirt(root.parent):
                root = root.parent
            chains.setdefault(root.name, {root.name}).add(b.name)
    return chains


def _chain_shares(obj, chains):
    """Per chain, how much of each vertex of obj hangs on it."""
    names, idx, wts = weight_backup(obj)
    out = {}
    for root, bones in chains.items():
        on = np.array([n in bones for n in names] + [False])
        out[root] = (wts * on[np.minimum(idx, len(names))]).sum(axis=1)
    return out


def skirt_pivots(arm):
    """Per skirt chain (its first bone), the height where the skirt it carries begins: its
    top edge, the highest vertex hanging at least half on the chain, at most the chain's
    first bone. Skirt length scales the skirt from there, so at 0.1 a tenth of it is left.
    (Up to 0.9.23 it began where the vertices hang at least half on the bones that move:
    on the player's skirt 10-14 cm lower, and 0.1 left most of the skirt.) A chain can
    start above the skirt (Terara's start at the waist): skirt_displacement keeps the top
    edge from rising into the torso."""
    if "skirt_pivots" in _cache:
        return _cache["skirt_pivots"]
    mw = arm.matrix_world
    chains = skirt_chains(arm)
    tops = {}
    for obj in shaped_meshes():
        z = mesh_data(obj)["base"][:, 2]
        for root, share in _chain_shares(obj, chains).items():
            if (share >= 0.5).any():
                tops[root] = max(tops.get(root, -np.inf), float(z[share >= 0.5].max()))
    out = {}
    for root in chains:
        head = float((mw @ arm.data.bones[root].head_local)[2])
        out[root] = min(tops.get(root, head), head)
    _cache["skirt_pivots"] = out
    return out


def skirt_factors(arm, length):
    """How much of each moving skirt bone's offset from its parent stays: the part of the
    chain above the skirt's top keeps its length, the rest is scaled by `length`. The mod
    builder scales the game's skirt bones by the same factors (mod.json skirt_factors)."""
    if arm is None or abs(length - 1.0) < 1e-6:
        return {}
    pivots = skirt_pivots(arm)
    mw = arm.matrix_world
    out = {}
    for b in arm.data.bones:
        if not (_is_skirt(b) and _is_skirt(b.parent)):
            continue
        if _skirt_ornament(b):  # listed, so the mod builder keeps it too
            out[b.name] = 1.0
            continue
        root = b.parent
        while _is_skirt(root.parent):
            root = root.parent
        cut = pivots.get(root.name)
        z0 = float((mw @ b.parent.head_local)[2])  # the segment from the parent's head ...
        z1 = float((mw @ b.head_local)[2])  # ... down to this bone's head
        if z0 <= z1 + 1e-6:
            kept = 1.0  # runs level or up from its parent (Metsa's): no length to shorten
        elif cut is None or z0 <= cut + 1e-6:
            kept = 0.0  # the whole segment hangs below the skirt's top
        elif z1 >= cut:
            kept = 1.0  # above the skirt's top
        else:
            kept = (z0 - cut) / (z0 - z1)
        out[b.name] = kept + (1.0 - kept) * length
    return out


def skirt_deltas(arm, length):
    """Rest-position change of every skirt bone when the skirt chains are scaled by
    skirt_factors (the same change the mod builder makes to the game's skirt bones)."""
    factors = skirt_factors(arm, length)
    if not factors:
        return {}
    mw = arm.matrix_world
    out = {}

    def delta(b):
        if b.name not in out:
            if b.name in factors:
                seg = np.array(mw @ b.head_local) - np.array(mw @ b.parent.head_local)
                out[b.name] = delta(b.parent) + (factors[b.name] - 1.0) * seg
            else:
                out[b.name] = np.zeros(3)
        return out[b.name]

    for b in arm.data.bones:
        if b.name in factors:
            delta(b)
    return {name: d for name, d in out.items() if name in factors}


def skirt_displacement(obj, deltas, arm=None, length=1.0):
    """Vertices follow their skirt bones' rest change by their original skin weights; their
    height on the skirt is scaled by `length` from the skirt's top edge (skirt_pivots), so
    at 0.1 a tenth of the skirt is left. Following the bones alone, a hem hanging 10 cm
    below the last bone that carries it (the player's) kept those 10 cm, and 0.1 left half
    the skirt. No vertex rises above the top edge, or above where it was if it lies higher:
    a vertex at the top hanging partly on a bone that moves up (Terara's waist) would lift
    the skirt into the torso."""
    names, idx, wts = weight_backup(obj)
    table = np.zeros((len(names), 3))
    for j, name in enumerate(names):
        if name in deltas:
            table[j] = deltas[name]
    d = np.einsum("nk,nkc->nc", wts, table[idx])
    if arm is None or not d.any():
        return d
    pivots = skirt_pivots(arm)
    z = mesh_data(obj)["base"][:, 2]
    top = np.full(len(z), -np.inf)
    on = np.zeros(len(z))
    for root, share in _chain_shares(obj, skirt_chains(arm)).items():
        if root in pivots:
            top = np.where(share > 0.05, np.maximum(top, pivots[root]), top)
            on += share
    skirt = np.isfinite(top)
    below = skirt & (z < top)
    a = np.clip(on, 0.0, 1.0)
    scaled = np.where(below, top - length * (top - z) - z, 0.0)  # height scaled from the top
    dz = np.where(below, a * scaled + (1.0 - a) * d[:, 2], d[:, 2])
    limit = np.where(skirt, np.maximum(z, top), np.inf)
    d[:, 2] = np.minimum(z + dz, limit) - z
    return d


# =========================================================================== pieces
# Only the body and what lies on it are reshaped.
# - Hair, ears and tails follow their own bones and keep their shape, also where they are
#   part of the outfit's mesh (Luruka's braid rings, ears in a cloak's mesh).
# - Cloth hanging away from the body (a flared skirt, coat tails, a cloak) is not pushed by
#   how far out it hangs: it follows the body surface under it, less the further away it
#   is, and is pushed out only where the shaped body would reach it.
# - Small ornaments on their own cloth bones (a talisman, bells, charms) move as one, with
#   the body where their bone chain is attached, and are pushed out only where the shaped
#   body would reach them.
# - Pieces on their own cloth bones don't take part in evening out the layers, so they
#   never hold the skin back (FMC's talisman plate stretched the breast).
FREE_BONES = ("hair", "tail", "weiba")  # weiba: tail
LOOSE_GAP = (0.015, 0.04)  # m from the body surface: lying on it below, hanging away above
FOLLOW_REACH = (0.03, 0.12)  # m: how far away the body's change still carries cloth
CLEARANCE = 0.004  # m: what a piece keeps from the shaped body (if it had that much)
ORNAMENT_SIZE = 0.15  # m (times the body scale): larger accessories hang like cloth
_links_cache: dict = {}


def _is_accessory_bone(bone):
    low = bone.name.lower() if bone is not None else ""
    return "cloth" in low and "skirt" not in low and not any(k in low for k in FREE_BONES)


def bone_shares(obj):
    """Per vertex, the share of its skinning on hair and tail bones (pieces that follow
    their own bones), and on the outfit's own cloth bones other than skirts (accessories)."""
    data = mesh_data(obj)
    if "shares" not in data:
        names, idx, wts = weight_backup(obj)
        low = [n.lower() for n in names]
        free = np.array([any(k in n for k in FREE_BONES) for n in low], dtype=bool)
        cloth = np.array(["cloth" in n and "skirt" not in n for n in low], dtype=bool) & ~free
        if len(names):
            data["shares"] = ((wts * free[idx]).sum(axis=1), (wts * cloth[idx]).sum(axis=1))
        else:
            data["shares"] = (np.zeros(len(idx)), np.zeros(len(idx)))
    return data["shares"]


def free_share(obj):
    """1 where a vertex follows its own hair or tail bones and is never reshaped; a vertex
    partly on them (where hair meets the head) is reshaped in part. Shares above 0.99 count
    as whole: the rest of such a vertex's skinning is weight-painting noise."""
    share = smoothstep(0.3, 0.6, bone_shares(obj)[0])
    return np.where(share > 0.99, 1.0, share)


def body_links(meshes):
    """What every vertex lies on: the nearest point of the body surface in the original
    pose (the outfit's body-skinned vertices: the skin and clothes tight on it), its
    position and normal, and the distance to it."""
    key = tuple((o.name, len(o.data.vertices)) for o in meshes)
    if _links_cache.get("key") == key:
        return _links_cache["value"]
    from mathutils.kdtree import KDTree

    pts, nrms, owner = [], [], []
    for obj in meshes:
        data = mesh_data(obj)
        if "_cloth_" in data["part"]:
            sel = np.nonzero(body_fraction(obj) > 0.95)[0]
            pts.append(data["base"][sel])
            nrms.append(data["nrm"][sel])
            owner.append((obj.name, sel))
    S = np.concatenate(pts) if pts else np.zeros((0, 3))
    value = {"S": S, "SN": np.concatenate(nrms) if nrms else S, "owner": owner, "mesh": {}}
    if len(S):
        tree = KDTree(len(S))
        for i, co in enumerate(S):
            tree.insert(co, i)
        tree.balance()
        for obj in meshes:
            P = mesh_data(obj)["base"]
            idx = np.empty(len(P), dtype=np.int64)
            dist = np.empty(len(P))
            for i, co in enumerate(P):
                _, idx[i], dist[i] = tree.find(co)
            value["mesh"][obj.name] = (idx, dist)
    _links_cache["key"], _links_cache["value"] = key, value
    return value


def _ornaments(obj, links, k):
    """The small ornaments of a mesh: separate pieces hanging on the outfit's own cloth
    bones (not the garment itself), grouped by the bone chain they hang on, each no larger
    than ORNAMENT_SIZE. Per ornament: its vertices and the body vertex nearest to where its
    chain is attached (it moves with that)."""
    arm = skeleton()
    data = mesh_data(obj)
    names, idx, wts = weight_backup(obj)
    if arm is None or not len(names) or not len(links["S"]):
        return {}
    cloth = bone_shares(obj)[1]
    isl = _islands(data)
    ids, inv, cnt = np.unique(isl, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    mw = arm.matrix_world
    groups: dict = {}
    for i in range(len(ids)):
        if cnt[i] > 0.08 * len(isl):  # the garment itself, not an ornament
            continue
        sel = np.nonzero(inv == i)[0]
        if cloth[sel].mean() < 0.8:
            continue
        per_bone = np.bincount(idx[sel].ravel(), wts[sel].ravel(), minlength=len(names))
        bone = arm.data.bones.get(names[int(np.argmax(per_bone))])
        if not _is_accessory_bone(bone):
            continue
        while _is_accessory_bone(bone.parent):  # up to where the chain is attached
            bone = bone.parent
        groups.setdefault(bone.name, []).append(sel)
    out = {}
    P = data["base"]
    for root, parts in groups.items():
        sel = np.concatenate(parts)
        if np.ptp(P[sel], axis=0).max() > ORNAMENT_SIZE * k:
            continue  # a long piece (a cloak's panel, a ribbon): it hangs like cloth
        attach = np.array(mw @ arm.data.bones[root].head_local)
        anchor = int(np.argmin(np.linalg.norm(links["S"] - attach, axis=1)))
        out[root] = (sel, anchor)
    return out


def piece_setup(obj, links, k):
    """data["pieces"]: how loose each vertex hangs (0: on the body), how much of the body's
    change still carries it, the body point under it (position, normal, original gap to it),
    the ornaments, and which vertices keep their own change when the layers are evened out."""
    data = mesh_data(obj)
    if "pieces" in data:
        return data["pieces"]
    if obj.name not in links["mesh"]:
        data["pieces"] = None
        return None
    idx, dist = links["mesh"][obj.name]
    ornaments = _ornaments(obj, links, k)
    whole = np.zeros(len(dist), dtype=bool)
    for sel, _anchor in ornaments.values():
        whole[sel] = True
    loose = smoothstep(LOOSE_GAP[0], LOOSE_GAP[1], dist) * (1 - free_share(obj)) * ~whole
    S, SN = links["S"][idx], links["SN"][idx]
    data["pieces"] = {
        "loose": loose,
        "reach": 1 - smoothstep(FOLLOW_REACH[0], FOLLOW_REACH[1], dist),
        "S": S,
        "SN": SN,
        "skin": idx,
        "gap": np.einsum("ij,ij->i", data["base"] - S, SN),
        "ornaments": ornaments,
        "held": (bone_shares(obj)[1] >= 0.7) | whole,  # keeps its own change (not averaged)
    }
    return data["pieces"]


def _shaped_skin(items, links):
    """The body surface's points (links["S"]) as shaped now."""
    S_new = links["S"].copy()
    offset = 0
    for name, sel in links["owner"]:
        found = next((Q for obj, _data, _P, Q in items if obj.name == name), None)
        if found is not None:
            S_new[offset : offset + len(sel)] = found[sel]
        offset += len(sel)
    return S_new


def _centred(P, sel):
    """Does this ornament sit across the body's centre plane (a ribbon or a bell in the
    middle of the chest)? It then stays there: the body under one half of it may move
    sideways, the ornament does not."""
    lo, hi = float(P[sel, 0].min()), float(P[sel, 0].max())
    return lo < 0.0 < hi and abs(lo + hi) < 0.25 * (hi - lo)


def rigid(d, P, sel):
    """One shared change for an ornament's vertices `sel` (in place): their mean, without
    the sideways part for an ornament across the centre plane."""
    d[sel] = d[sel].mean(axis=0)
    if _centred(P, sel):
        d[sel, 0] = 0.0


def hold_pieces(items, links):
    """Hair, ears and tails keep their shape; ornaments move as one, with the body where
    their chain is attached."""
    S_new = _shaped_skin(items, links)
    for obj, data, P, Q in items:
        free = free_share(obj)
        if free.any():
            Q -= free[:, None] * (Q - P)
        pieces = data.get("pieces")
        for sel, anchor in pieces["ornaments"].values() if pieces else ():
            move = S_new[anchor] - links["S"][anchor]
            if _centred(P, sel):
                move = move * [0.0, 1.0, 1.0]
            Q[sel] = P[sel] + move


def clear_of_body(items, links):
    """Hanging cloth and ornaments keep out of the shaped body: where the body under them
    moved out into them, they are pushed out along its normal (cloth smoothly over the
    piece, ornaments as one), keeping what they had of CLEARANCE."""
    S_new = _shaped_skin(items, links)
    for _obj, data, P, Q in items:
        pieces = data.get("pieces")
        if pieces is None:
            continue
        n = pieces["SN"]
        gap = np.einsum("ij,ij->i", Q - S_new[pieces["skin"]], n)
        need = np.minimum(pieces["gap"], CLEARANCE) - gap
        out = np.zeros_like(Q)
        loose = pieces["loose"] > 0.01
        push = np.where(loose & (need > 0), need, 0.0)
        if push.any():
            # spread over the cloth around it (no dents), never less than needed
            spread = smooth_field(np.repeat(push[:, None], 3, axis=1), data, iterations=4)[:, 0]
            push = np.where(loose, np.maximum(push, spread), 0.0)
            out = push[:, None] * n
        for sel, _anchor in pieces["ornaments"].values():
            j = sel[int(np.argmax(need[sel]))]
            out[sel] = max(float(need[j]), 0.0) * n[j]
            rigid(out, P, sel)
        Q += out


# =========================================================================== soft tissue
# After the shape sliders:
# - heavy breasts hang slightly apart; the strip between them follows them
# - resting: flesh that sinks into the ribs (breasts) or the hips and thighs (belly) rests
#   on them instead; only new contact counts, so the original shape is kept exactly
# - layers: skin, clothes and accessories lying on each other move as one
# - accessories (belts, ropes, bags) ride on the surface they lie on
NAVEL = 0.03  # navel height above the belly frame's base, times the body scale
LAYER_RADIUS = 0.012  # m: surfaces this close in the original pose move as one
_phys: dict = {}
_shared_cache: dict = {}
_wall_cache: dict = {}
_grid_cache: dict = {}


def _mesh_triangles(obj):
    me = obj.data
    me.calc_loop_triangles()
    t = np.empty(len(me.loop_triangles) * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", t)
    return t.reshape(-1, 3)


class _HeightMap:
    """The outermost surface of some points along a frame's normal: what flesh rests on."""

    def __init__(self, m, pts, cell=0.006, span=(-0.4, 0.4, -0.7, 0.4)):
        self.m, self.cell = m, cell
        self.x0, x1, self.y0, y1 = span
        self.nx, self.ny = int((x1 - self.x0) / cell), int((y1 - self.y0) / cell)
        grid = np.full((self.nx, self.ny), -np.inf)
        h, x, y = m.coords(pts)
        ix, iy = ((x - self.x0) / cell).astype(int), ((y - self.y0) / cell).astype(int)
        ok = (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny)
        np.maximum.at(grid, (ix[ok], iy[ok]), h[ok])
        for _ in range(2):  # vertices are 1-2 cm apart: the front-most within ~1.2 cm
            pad = np.pad(grid, 1, constant_values=-np.inf)
            grid = np.max(
                [
                    pad[1 + a : 1 + a + self.nx, 1 + b : 1 + b + self.ny]
                    for a in (-1, 0, 1)
                    for b in (-1, 0, 1)
                ],
                axis=0,
            )
        self.grid = grid

    def depth(self, X):
        """How far points are behind the surface (positive: inside the body)."""
        h, x, y = self.m.coords(X)
        ix, iy = ((x - self.x0) / self.cell).astype(int), ((y - self.y0) / self.cell).astype(int)
        ok = (ix >= 0) & (ix < self.nx) & (iy >= 0) & (iy < self.ny)
        S = np.where(
            ok, self.grid[np.clip(ix, 0, self.nx - 1), np.clip(iy, 0, self.ny - 1)], -np.inf
        )
        return np.where(np.isfinite(S), S - h, -np.inf)


def _arm_share(obj):
    names, idx, wts = weight_backup(obj)
    arm = np.array([any(k in n for k in ("Arm", "Hand", "Sleeve")) for n in names])
    return (wts * arm[idx]).sum(axis=1)


def _islands(data):
    """Connected piece of the mesh each vertex belongs to (seam twins joined)."""
    group, gedges, n = data["group"], data["gedges"], data["ngroups"]
    label = np.arange(n)
    if len(gedges):
        a, b = gedges[:, 0], gedges[:, 1]
        while True:
            low = np.minimum(label[a], label[b])
            new = label.copy()
            np.minimum.at(new, a, low)
            np.minimum.at(new, b, low)
            new = new[new]  # jump to the representative's label
            if np.array_equal(new, label):
                break
            label = new
    return label[group]


def _belt_like(P, data, z0, k):
    """Small separate pieces lying across the hip line in front, as a band (belts, buckles):
    not belly flesh (the belly rests on them) and not averaged with the layers under them
    (they ride on the surface, see _carry)."""
    isl = _islands(data)
    out = np.zeros(len(P), dtype=bool)
    ids, counts = np.unique(isl, return_counts=True)
    for i, cnt in zip(ids, counts, strict=True):
        if cnt > 0.08 * len(P):  # the body itself, not an accessory
            continue
        sel = isl == i
        z = P[sel, 2]
        if not (z.min() < z0 + 0.03 * k and z.max() > z0 - 0.04 * k and (P[sel, 1] < 0).any()):
            continue
        X = P[sel] - P[sel].mean(axis=0)
        small = np.ptp(P[sel], axis=0).max() < 0.08 * k  # a buckle, a loop
        axis = np.linalg.eigh(X.T @ X)[1][:, -1]  # the piece's long direction
        if small or abs(axis[2]) < 0.5:  # a band round the hips, not a strip down the body
            out |= sel
    return out


def _shared_weights(m, meshes, regions):
    """Region weights shared by every layer at one spot (skin, bra, straps): the meshes
    have their own skin weights, so per-vertex weights would move the bra and the skin
    under it by different amounts and the skin would show through."""
    field = _Field(m)
    for obj in meshes:
        w = regions[obj.name]
        sel = w > 0.01
        if sel.any():
            field.add(mesh_data(obj)["base"][sel], w[sel], np.ones(int(sel.sum())))
    if field.sum is None:
        return regions
    field.finish(1)
    out = {}
    for obj in meshes:
        w = regions[obj.name]
        out[obj.name] = field.at(mesh_data(obj)["base"]) * np.minimum(w / 0.05, 1.0)
    return out


def _physics_setup(frames, meshes):
    """What never changes for this character: triangles, vertex areas, the breast regions,
    the surfaces flesh rests on, where the outfit's cups are and what accessories lie on."""
    key = tuple(o.name for o in meshes)
    if _phys.get("key") == key:
        return _phys
    _phys.clear()
    _phys["key"] = key
    k = frames["lm"]["k"]
    per = {}
    for obj in meshes:
        P = mesh_data(obj)["base"]
        tris = _mesh_triangles(obj)
        cross = np.cross(P[tris[:, 1]] - P[tris[:, 0]], P[tris[:, 2]] - P[tris[:, 0]])
        area = np.zeros(len(P))
        for c in range(3):
            np.add.at(area, tris[:, c], np.linalg.norm(cross, axis=1) / 6.0)
        per[obj.name] = {
            "tris": tris,
            "area": area,
            "arm": _arm_share(obj),
            "bf": body_fraction(obj),
        }
    _phys["mesh"] = per
    # the breasts: region per side (the shaping's own mask), surface without both breasts
    chest = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        m = frames[f"chest_{side}"]
        if m is None:
            continue
        regions = {}
        for obj in meshes:
            data = mesh_data(obj)
            P = data["base"]
            h = m.coords(P)[0]
            w = np.maximum(smoothstep(0.0, 0.5, data["w"][side]), 0.8 * footprint(P, m))
            w = w * smoothstep(-0.012, 0.012, h) * (1 - smoothstep(0.3, 0.6, per[obj.name]["arm"]))
            w = w * smoothstep(-0.005, 0.01, sx * P[:, 0])
            if "_cloth_" not in data["part"]:
                w = w * 0.0
            regions[obj.name] = w
        chest[side] = {"m": m, "w": _shared_weights(m, meshes, regions)}
    pts = []
    for obj in meshes:
        P = mesh_data(obj)["base"]
        keep = (per[obj.name]["bf"] > 0.5) & (per[obj.name]["arm"] < 0.4)
        for side in chest:
            keep &= footprint(P, chest[side]["m"], 1.25) <= 0  # whole columns under the breasts
        pts.append(P[keep])
    body_no_breasts = np.concatenate(pts)
    for side in chest:
        c = chest[side]
        c["surface"] = _HeightMap(c["m"], body_no_breasts)
        c["depth0"] = {o.name: c["surface"].depth(mesh_data(o)["base"]) for o in meshes}
    _phys["chest"] = chest
    # the belly rests on the hips, pubis and thighs: the body without the belly region
    mb = frames["belly"]
    wide = {"yc": 0.0, "wx": 0.13 * k, "sag": 1.0}
    pts = []
    for obj in meshes:
        P = mesh_data(obj)["base"]
        keep = (per[obj.name]["bf"] > 0.5) & (per[obj.name]["arm"] < 0.4)
        above = P[:, 2] > fold_line(mb, {}, k)  # the belly mass; below it: what it rests on
        keep &= ~((belly_mask(P, mb, k, wide) > 0.03) & above)
        for side in chest:
            keep &= footprint(P, chest[side]["m"], 1.25) <= 0
        pts.append(P[keep])
    belts = {}
    extra = []
    for obj in meshes:
        data = mesh_data(obj)
        belts[obj.name] = _belt_like(data["base"], data, fold_line(mb, {}, k), k)
        extra.append(data["base"][belts[obj.name]])  # the belly rests on them too
    surf = _HeightMap(mb, np.concatenate(pts + extra))
    _phys["belly"] = {
        "belts": belts,
        "surface": surf,
        "depth0": {o.name: surf.depth(mesh_data(o)["base"]) for o in meshes},
    }
    _phys["links"] = _accessory_links(frames, meshes, per)
    return _phys


def _accessory_links(frames, meshes, per):
    """For keeping accessories on the shaped body: the small separate pieces of the outfit
    below the chest (belts, buckles, ropes, bags, bows, frills), each vertex tied to the
    body or garment surface under it in the original pose: its 4 nearest vertices there
    (within 5 cm), their weights, the surface's direction there and the vertex's offset
    from it."""
    from mathutils.kdtree import KDTree

    lm = frames["lm"]
    lows = [
        frames[f"chest_{s}"].B[2] - frames[f"chest_{s}"].b_down
        for s in "LR"
        if frames.get(f"chest_{s}") is not None
    ]
    top = min(lows) if lows else lm["spine1"][2]
    names, b_mesh, b_vert, acc = [], [], [], {}
    for obj in meshes:
        data = mesh_data(obj)
        if "_cloth_" not in data["part"]:
            continue
        P = data["base"]
        isl = _islands(data)
        _, inv, cnt = np.unique(isl, return_inverse=True, return_counts=True)
        small = (cnt <= 0.08 * len(P))[inv.ravel()]  # not the body itself (as for belts)
        zone = (P[:, 2] > lm["knee"][2]) & (P[:, 2] < top) & (per[obj.name]["arm"] < 0.4)
        body = zone & ~small & (per[obj.name]["bf"] > 0.5)
        names.append(obj.name)
        b_mesh.append(np.full(int(body.sum()), len(names) - 1))
        b_vert.append(np.nonzero(body)[0])
        acc[obj.name] = np.nonzero(zone & small)[0]
    if not names or not sum(len(v) for v in b_vert):
        return None
    b_mesh, b_vert = np.concatenate(b_mesh), np.concatenate(b_vert)
    Pb = np.zeros((len(b_vert), 3))
    Nb = np.zeros((len(b_vert), 3))
    for i, name in enumerate(names):
        sel = b_mesh == i
        obj = bpy.data.objects[name]
        data = mesh_data(obj)
        Pb[sel] = data["base"][b_vert[sel]]
        Nb[sel] = _normals(obj, data["base"], data)[b_vert[sel]]  # as computed when shaped
    tree = KDTree(len(Pb))
    for i, co in enumerate(Pb):
        tree.insert(co, i)
    tree.balance()
    links = {}
    for name, ai in acc.items():
        if not len(ai):
            continue
        P = mesh_data(bpy.data.objects[name])["base"]
        idx = np.zeros((len(ai), 4), dtype=np.int64)
        dist = np.full((len(ai), 4), np.inf)
        for j, a in enumerate(ai):
            for c, (_, i, dd) in enumerate(tree.find_n(P[a], 4)):
                idx[j, c], dist[j, c] = i, dd
        near = dist[:, 0] < 0.05
        ai, idx, dist = ai[near], idx[near], dist[near]
        if not len(ai):
            continue
        w = 1.0 / np.maximum(dist, 0.002)
        w = np.where(np.isfinite(dist), w, 0.0)
        w /= w.sum(axis=1, keepdims=True)
        anchor = np.einsum("nc,ncx->nx", w, Pb[idx])
        n0 = np.einsum("nc,ncx->nx", w, Nb[idx])
        n0 /= np.linalg.norm(n0, axis=1, keepdims=True) + 1e-12
        reach = 1 - smoothstep(0.03, 0.05, dist[:, 0])  # far from the body: less carried
        links[name] = (ai, idx, w, P[ai] - anchor, n0, reach)
    return {"names": names, "mesh": b_mesh, "vert": b_vert, "Pb": Pb, "acc": links}


def _rotate(v, a, b):
    """Rotate vectors v by the rotations that take unit vectors a onto unit vectors b."""
    c = np.einsum("ij,ij->i", a, b)
    axis = np.cross(a, b)
    s = np.linalg.norm(axis, axis=1)
    k = axis / np.maximum(s, 1e-12)[:, None]
    kv = np.einsum("ij,ij->i", k, v)
    return v * c[:, None] + np.cross(k, v) * s[:, None] + k * (kv * (1 - c))[:, None]


def _carry(items):
    """Accessories ride on the shaped body: each vertex moves with the surface it lay on
    (its 4 nearest body vertices) and keeps its offset from it, turned with the surface. So
    a belt, rope or bag follows the belly and hips and is never swallowed by them; a belt
    under a hanging belly goes with the skin into the fold beneath it."""
    links = _phys.get("links")
    if not links or not links["acc"]:
        return
    byname = {obj.name: (obj, data, P, Q) for obj, data, P, Q in items}
    names, b_mesh, b_vert = links["names"], links["mesh"], links["vert"]
    Qb, Nb = links["Pb"].copy(), np.zeros_like(links["Pb"])
    for i, name in enumerate(names):
        sel = b_mesh == i
        if not sel.any() or name not in byname:
            continue
        obj, data, P, Q = byname[name]
        Qb[sel] = Q[b_vert[sel]]
    moved = np.linalg.norm(Qb - links["Pb"], axis=1) > 5e-4
    if not moved.any():
        return
    for i, name in enumerate(names):
        sel = b_mesh == i
        if sel.any() and moved[sel].any():
            obj, data, P, Q = byname[name]
            Nb[sel] = _normals(obj, Q, data)[b_vert[sel]]
    for name, (ai, idx, w, offset, n0, reach) in links["acc"].items():
        if name not in byname:
            continue
        obj, data, P, Q = byname[name]
        use = moved[idx].any(axis=1)
        if not use.any():
            continue
        a, ix, ww = ai[use], idx[use], w[use]
        anchor = np.einsum("nc,ncx->nx", ww, Qb[ix])
        n1 = np.einsum(
            "nc,ncx->nx", ww, np.where(moved[ix][:, :, None], Nb[ix], n0[use][:, None, :])
        )
        n1 /= np.linalg.norm(n1, axis=1, keepdims=True) + 1e-12
        target = anchor + _rotate(offset[use], n0[use], n1)
        Q[a] += reach[use][:, None] * (target - Q[a])


def _normals(obj, X, data):
    """Vertex normals of a shape (seam twins averaged, lightly smoothed)."""
    tris = _phys["mesh"][obj.name]["tris"]
    face = np.cross(X[tris[:, 1]] - X[tris[:, 0]], X[tris[:, 2]] - X[tris[:, 0]])
    n = np.zeros_like(X)
    for c in range(3):
        np.add.at(n, tris[:, c], face)
    n = smooth_field(n, data, iterations=3, lam=0.5)
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)


def _rest_on(items, surface, depth0, weights, margin=0.002, most=0.035):
    """Flesh that sank into the surface below it rests on it (pushed back out along the
    frame's normal; only contact the original shape did not have, at most `most`)."""
    for obj, _data, _P, Q in items:
        w = weights[obj.name]
        sel = w > 0.1
        if not sel.any():
            continue
        extra = surface.depth(Q) + margin - np.maximum(depth0[obj.name] + margin, 0.0)
        push = np.where(sel & np.isfinite(extra) & (extra > 0) & (extra < most), extra, 0.0)
        Q += (push * w)[:, None] * surface.m.N[None, :]


class _Field:
    """One value per spot of a mass, shared by every layer there: values of all vertices
    are averaged into cells across the mass (frame x, y of the original shape) and blurred,
    then read back. So skin and the clothes on it always move together (no gaps). Values
    are numbers or vectors."""

    def __init__(self, m, cell=0.008, span=0.3):
        self.m, self.cell, self.span = m, cell, span
        self.n = int(2 * span / cell)
        self.sum = None
        self.cnt = np.zeros((self.n, self.n))

    def _cells(self, P):
        _, x, y = self.m.coords(P)
        ix = np.clip(((x + self.span) / self.cell).astype(int), 0, self.n - 1)
        iy = np.clip(((y + self.span) / self.cell).astype(int), 0, self.n - 1)
        return ix, iy

    def add(self, P, values, weight):
        ix, iy = self._cells(P)
        if self.sum is None:
            self.sum = np.zeros((self.n, self.n) + values.shape[1:])
        np.add.at(self.sum, (ix, iy), values * weight.reshape((-1,) + (1,) * (values.ndim - 1)))
        np.add.at(self.cnt, (ix, iy), weight)

    def finish(self, blur):
        n = self.n
        s = self.sum if self.sum is not None else np.zeros((n, n))
        extra = (1,) * (s.ndim - 2)
        cnt = self.cnt.reshape(self.cnt.shape + extra)
        g = np.where(cnt > 1e-9, s / np.maximum(cnt, 1e-9), 0.0)
        c = (self.cnt > 1e-9).astype(float)
        padw = ((1, 1), (1, 1)) + ((0, 0),) * len(extra)
        for _ in range(blur):  # blur the values where there are some (normalised)
            pg, pc = np.pad(g * c.reshape(c.shape + extra), padw), np.pad(c, 1)
            sg = sum(
                pg[1 + a : 1 + a + n, 1 + b : 1 + b + n] for a in (-1, 0, 1) for b in (-1, 0, 1)
            )
            sc = sum(
                pc[1 + a : 1 + a + n, 1 + b : 1 + b + n] for a in (-1, 0, 1) for b in (-1, 0, 1)
            )
            sce = sc.reshape(sc.shape + extra)
            g = np.where(sce > 0, sg / np.maximum(sce, 1e-9), 0.0)
            c = np.minimum(sc, 1.0)
        self.grid, self.cover = g, c

    def at(self, P):
        ix, iy = self._cells(P)
        return self.grid[ix, iy]

    def covered(self, P):
        ix, iy = self._cells(P)
        return self.cover[ix, iy]


def _cleavage(items, chest, m, k, share=0.9):
    """The skin and cloth between the breasts follow the breasts' inner sides (forward and
    up, never sideways), so no canyon opens between the cups: near the centre line, what
    has little breast weight moves as the breast tissue beside it does."""
    if not chest:
        return
    sides = list(chest.values())
    Bz = float(np.mean([c["m"].B[2] for c in sides]))
    B = np.mean([c["m"].B for c in sides], axis=0)
    N = np.mean([c["m"].N for c in sides], axis=0)
    N /= np.linalg.norm(N)
    field = _Field(m, cell=0.006, span=0.4)
    wsum, moved = {}, False
    for obj, _data, P, Q in items:
        w = sum(c["w"][obj.name] for c in sides)
        wsum[obj.name] = w
        sel = w > 0.05
        if sel.any():
            moved |= bool(np.abs(Q[sel] - P[sel]).max() > 1e-7)
            field.add(P[sel], (Q - P)[sel], (w * w)[sel])
    if field.sum is None or not moved:
        return
    field.finish(5)
    for obj, _data, P, Q in items:
        w = np.minimum(wsum[obj.name], 1.0)
        near = 1 - smoothstep(0.012 * k, 0.035 * k, np.abs(P[:, 0]))
        b = (1 - w) * near * smoothstep(Bz - 0.09 * k, Bz - 0.03 * k, P[:, 2])
        b *= smoothstep(-0.05, -0.02, (P - B) @ N) * field.covered(P)
        sel = b > 1e-3
        if not sel.any():
            continue
        D = field.at(P[sel])
        cur = Q[sel] - P[sel]
        D[:, 0] = cur[:, 0]  # never sideways
        Q[sel] += (share * b[sel])[:, None] * (D - cur)


def _apart(items, c):
    """Heavy breasts don't grow into each other: on the curved chest wall they hang
    slightly apart, so most of the lower part's growth towards the centre line turns
    forward and down instead and the lower poles separate. The upper half still meets in the
    cleavage."""
    m = c["m"]
    out = np.array([1.0 if m.B[0] >= 0 else -1.0, 0.0, 0.0])  # away from the centre line
    sink = m.N - 0.6 * m.U  # into the hanging lower part: forward and down
    sink /= np.linalg.norm(sink)
    for obj, _data, P, Q in items:
        w = c["w"][obj.name]
        sel = w > 1e-3
        if not sel.any():
            continue
        d = Q[sel] - P[sel]
        inward = np.minimum(d[:, 0] * out[0], 0.0)  # towards the centre line
        y = m.coords(P[sel])[2]
        share = 0.85 * smoothstep(-0.2, -0.8, y / m.b)  # lower part only
        a = -inward * share * w[sel]
        Q[sel] += a[:, None] * out[None, :] + (0.7 * a)[:, None] * sink[None, :]


def soft_tissue(items, s, frames):
    """Resting, layers and accessories, on positions items[i][3] (in place)."""
    meshes = [obj for obj, *_ in items]
    phys = _physics_setup(frames, meshes)
    k = frames["lm"]["k"]
    size = s["chest_size"]
    for c in phys["chest"].values():
        if size > 1.0:
            _apart(items, c)
            _rest_on(items, c["surface"], c["depth0"], c["w"])
    mb = frames["belly"]
    if size > 1.0:
        _cleavage(items, phys["chest"], mb, k)
    arm = {obj.name: phys["mesh"][obj.name]["arm"] for obj in meshes}
    belts = phys["belly"]["belts"]
    wb = {
        obj.name: belly_region(P, mb, s, k)
        * (1 - smoothstep(0.3, 0.6, arm[obj.name]))
        * (~belts[obj.name])
        for obj, data, P, Q in items
    }
    _rest_on(items, phys["belly"]["surface"], phys["belly"]["depth0"], wb)
    for obj, _data, P, Q in items:  # squeeze at the centre line, then even out the layers
        Q[:] = P + keep_midline(P, Q - P, free=_leg_crossers(obj, P))
    keep = {}  # belts and buckles, and pieces that keep their own shape: not averaged
    for obj, data, _P, _Q in items:
        held = belts[obj.name] | (free_share(obj) > 0.5)
        pieces = data.get("pieces")
        if pieces is not None:
            held |= pieces["held"]
        keep[obj.name] = held
    _layers_as_one(items, frames, keep=keep)
    _carry(items)


def _layer_grid(items, frames):
    """The sparse 3D grid the layers are averaged on, once per character: per part (body,
    arms) the occupied cells, each cell's 27 neighbours with [1 2 1]-blur weights, and for
    each vertex the 8 cells it reads back from (trilinear, cell centres)."""
    key = tuple((obj.name, len(P)) for obj, data, P, Q in items)
    if _grid_cache.get("key") == key:
        return _grid_cache["value"]
    P = np.concatenate([P for obj, data, P, Q in items])
    arm = np.concatenate([_phys["mesh"][obj.name]["arm"] for obj, *_ in items]) > 0.5
    cell = LAYER_RADIUS / 1.5
    origin = P.min(axis=0) - 3 * cell
    dims = np.ceil((P.max(axis=0) - origin) / cell).astype(np.int64) + 4

    def code(ijk):
        return (ijk[:, 0] * dims[1] + ijk[:, 1]) * dims[2] + ijk[:, 2]

    offsets = np.array([(a, b, c) for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)])
    blur = np.prod(np.where(offsets == 0, 0.5, 0.25), axis=1)
    below_neck = P[:, 2] < frames["lm"]["neck"][2]
    outfit = np.concatenate(
        [np.full(len(P_), "_cloth_" in data["part"]) for obj, data, P_, Q in items]
    )
    parts = []
    for part in (False, True):  # body, arms: they don't mix
        sel = np.nonzero(below_neck & outfit & (arm == part))[0]
        if not len(sel):
            continue
        g = (P[sel] - origin) / cell
        own = code(np.floor(g).astype(np.int64))
        cells, vox = np.unique(own, return_inverse=True)
        n = len(cells)

        def find(codes, cells=cells, n=n):  # cell index, or n (an empty cell)
            pos = np.clip(np.searchsorted(cells, codes), 0, n - 1)
            return np.where(cells[pos] == codes, pos, n)

        ijk = np.stack(
            [cells // (dims[1] * dims[2]), (cells // dims[2]) % dims[1], cells % dims[2]], 1
        )
        nb = np.stack([find(code(ijk + o)) for o in offsets], axis=1)
        f = g - 0.5
        j = np.floor(f).astype(np.int64)
        fr = f - j
        corners, weights = [], []
        for o in offsets[(offsets >= 0).all(axis=1)]:
            corners.append(find(code(j + o)))
            weights.append(np.prod(np.where(o == 1, fr, 1 - fr), axis=1))
        parts.append((sel, vox.ravel(), n, nb, np.stack(corners, 1), np.stack(weights, 1)))
    value = (parts, blur)
    _grid_cache["key"], _grid_cache["value"] = key, value
    return value


def _layers_as_one(items, frames, keep=None, passes=2):
    """Everything lying on the skin moves with it: each vertex's change becomes the average
    change of everything within about LAYER_RADIUS of it in the original pose (any mesh;
    larger movements count more, so a little-moved accessory doesn't hold the skin under it
    back). Skin, clothes, trims, frills and jewellery on the surface then move together,
    while surfaces further apart (the front and underside of a breast) keep their own
    motion. Arms and the body don't mix; only the outfit's meshes (body and clothes) take
    part, below the neck (hair and head parts keep their own shape); vertices in
    `keep` (belts and buckles) keep their own change. Averaged on a sparse 3D grid,
    blurred and read back smoothly."""
    D = np.concatenate([Q - P for obj, data, P, Q in items])
    if not (np.abs(D) > 1e-7).any():
        return
    parts, blur = _layer_grid(items, frames)
    fixed = np.concatenate(
        [
            keep.get(obj.name, np.zeros(len(P), dtype=bool))
            if keep
            else np.zeros(len(P), dtype=bool)
            for obj, data, P, Q in items
        ]
    )
    # The thighs never average with each other: where the inner thighs nearly touch, each
    # held the other in place (a notch when they were made thinner). Two fields, one without
    # the right leg's vertices and one without the left's; a leg reads its own side's, the
    # rest of the body the one of the side it lies on.
    legs = [_leg_fields(obj, P) for obj, data, P, Q in items]
    left = np.concatenate([read for read, _, _ in legs])
    fields = (
        np.concatenate([in_left for _, in_left, _ in legs]),
        np.concatenate([in_right for _, _, in_right in legs]),
    )

    def averaged(sel, vox, n, nb, corners, weights, w):
        acc = np.zeros((n + 1, 4))
        for c in range(3):
            acc[:n, c] = np.bincount(vox, w * D[sel, c], minlength=n)
        acc[:n, 3] = np.bincount(vox, w, minlength=n)
        smooth = np.zeros((n + 1, 4))
        for k in range(len(blur)):
            smooth[:n] += blur[k] * acc[nb[:, k]]
        val = np.zeros((len(sel), 4))
        for c in range(corners.shape[1]):
            val += weights[:, c : c + 1] * smooth[corners[:, c]]
        ok = val[:, 3] > 1e-9
        return np.where(ok[:, None], val[:, :3] / np.maximum(val[:, 3:4], 1e-12), 0.0), ok

    for _ in range(passes):
        new = D.copy()
        for sel, vox, n, nb, corners, weights in parts:
            w = (np.linalg.norm(D[sel], axis=1) + 0.001) * ~fixed[sel]
            (d_l, ok_l), (d_r, ok_r) = (
                averaged(sel, vox, n, nb, corners, weights, w * f[sel]) for f in fields
            )
            w_l, w_r = left[sel] * ok_l, (1 - left[sel]) * ok_r
            total = w_l + w_r
            ok = (total > 1e-9) & ~fixed[sel]
            mixed = (w_l[:, None] * d_l + w_r[:, None] * d_r) / np.maximum(total, 1e-12)[:, None]
            new[sel[ok]] = mixed[ok]
        D = new
    start = 0
    for _obj, _data, P, Q in items:
        Q[:] = P + D[start : start + len(P)]
        start += len(P)


def recompute(context=None):
    scene = bpy.context.scene
    meshes = [
        o
        for o in shaped_meshes()
        if o.data.shape_keys and REGION_KEY in o.data.shape_keys.key_blocks
    ]
    if not meshes:
        return
    s = {key: getattr(scene, f"ap_{key}") for key in SLIDERS}
    frames = body_frames()
    deltas = skirt_deltas(skeleton(), s["skirt_length"])
    items = []
    shared = chest_shared(meshes, frames)
    links = body_links(meshes)
    walls = chest_walls(meshes, frames, links) if s["chest_size"] < 1.0 else None
    for obj in meshes:
        data = mesh_data(obj)
        data["chest_shared"] = shared[obj.name]
        if "arm" not in data:
            data["arm"] = _arm_share(obj)
        leg_sides(obj)  # data["legs"]: which thigh each vertex belongs to
        piece_setup(obj, links, frames["lm"]["k"])  # data["pieces"]: what hangs off the body
        P = data["base"]
        d = smooth_field(displacement(P, data, s, frames), data)
        # the belly only lightly: its fold under the apron keeps its angle
        d += smooth_field(grow_belly(P, frames["belly"], s, frames["lm"]["k"]), data, iterations=2)
        d = keep_midline(P, d, free=_leg_crossers(obj, P))
        items.append((obj, data, P, P + d))
    hold_pieces(items, links)
    soft_tissue(items, s, frames)
    shrink_chest(items, walls, s)
    hold_pieces(items, links)
    clear_of_body(items, links)
    for obj, data, P, Q in items:
        d = keep_midline(P, Q - P, squeeze=False, free=_leg_crossers(obj, P))
        fold = belly_fold(P, frames["belly"], s, frames["lm"]["k"])
        if fold.any():  # flesh only: belts and buckles in front keep their shape
            d += fold * smoothstep(0.5, 0.9, body_fraction(obj))[:, None]
        if deltas:
            d += skirt_displacement(obj, deltas, skeleton(), s["skirt_length"])
        pieces = data.get("pieces")
        for sel, _anchor in pieces["ornaments"].values() if pieces else ():
            keep_rigid_off_midline(d, P, sel)
        moved = P + d
        inv = data["inv"]
        local = moved @ inv[:3, :3].T + inv[:3, 3]
        obj.data.shape_keys.key_blocks[REGION_KEY].data.foreach_set("co", local.ravel())
        obj.data.update()


def _slider_update(self, context):
    recompute()


def _chest_size_update(self, context):
    if not self.ap_chest_large and self.ap_chest_size > CHEST_MAX + 1e-6:
        self.ap_chest_size = CHEST_MAX  # (this runs again, then recomputes)
        return
    recompute()


def _chest_large_update(self, context):
    if not self.ap_chest_large and self.ap_chest_size > CHEST_MAX + 1e-6:
        self.ap_chest_size = CHEST_MAX


def _get_chest_size(self):
    return self.ap_chest_size


def _set_chest_size(self, value):
    self.ap_chest_size = value


def ensure_keys(obj):
    if obj.data.shape_keys is None:
        obj.shape_key_add(name="Basis", from_mix=False)
    keys = obj.data.shape_keys.key_blocks
    for name in (REGION_KEY, SCULPT_KEY):
        if name not in keys:
            obj.shape_key_add(name=name, from_mix=False).value = 1.0
    if ORIG_ATTR not in obj.data.attributes:
        attr = obj.data.attributes.new(ORIG_ATTR, "FLOAT_VECTOR", "POINT")
        co = np.empty(len(obj.data.vertices) * 3)
        keys["Basis"].data.foreach_get("co", co)
        attr.data.foreach_set("vector", co)


def _keep_update(self, context):
    self.hide_set(not self.ap_keep)


# =========================================================================== jiggle zones
def bone_name(zone, side):
    return f"AP_{ZONES[zone][0]}_{side}"


def zone_specs():
    """Spring point, direction and area (0..1 per vertex) of every zone side."""
    frames = body_frames()
    lm, k = frames["lm"], frames["lm"]["k"]
    scene = bpy.context.scene
    s = {key: getattr(scene, f"ap_{key}") for key in SLIDERS}
    specs = {}
    for side, sx in (("L", 1.0), ("R", -1.0)):
        m = frames.get(f"chest_{side}")
        if m is None:  # no chest frame: the zone covers nothing
            specs[("bust", side)] = {
                "pivot": lm["spine"],
                "head": lm["spine1"],
                "dir": np.array([0.0, -1.0, 0.0]),
                "mask": lambda P, obj=None: np.zeros(len(P)),
            }
        else:
            specs[("bust", side)] = {
                "pivot": lm["spine"],  # the upper body sways about the lower spine
                "head": m.B + m.N * 0.5 * m.hmax,
                "dir": m.N,
                "mask": lambda P, obj=None, m=m, sx=sx: (
                    footprint(P, m, 1.1)
                    * smoothstep(-0.012, 0.012, m.coords(P)[0])
                    * smoothstep(-0.005, 0.01, sx * P[:, 0])
                ),
            }
        b = frames[f"butt_{side}"]
        specs[("butt", side)] = {
            "pivot": lm["upleg"] * [sx, 1, 1],  # the leg swings about the hip joint
            "head": b.B + b.N * 0.06 * k,
            "dir": b.N,
            "mask": lambda P, obj=None, b=b: (
                footprint(P, b) * smoothstep(-0.01, 0.02, b.coords(P)[0])
            ),
        }
        up, kn = lm["upleg"] * [sx, 1, 1], lm["knee"] * [sx, 1, 1]
        # Chibi bodies have short overall height but relatively thick legs, so height alone
        # can put the entire thigh surface outside the zone.  The upper-leg bone length is
        # a second scale reference that keeps those proportions inside the soft-tissue mask.
        thigh_radius = max(0.14 * k, 0.35 * np.linalg.norm(kn - up))
        specs[("thighs", side)] = {
            "pivot": up,
            # in front of the bone: the leg's stop then also throws the flesh up/down
            "head": up
            + (kn - up) * 0.4
            + np.array([0.0, -0.17 * k * scene.ap_phys_thighs_bounce, 0.0]),
            "dir": unit(np.array([sx * 0.5, 0.85, 0.0])),
            "mask": lambda P, obj=None, up=up, kn=kn, radius=thigh_radius, sx=sx: thigh_mask(
                P, up, kn, radius, leg_membership(P, leg_sides(obj) if obj else None, sx)
            ),
        }
    belly = frames["belly"]
    bp = belly_params(s, k)
    specs[("belly", "C")] = {
        "pivot": lm["hips"],
        "head": belly.B + belly.N * 0.06 * k + belly.U * (bp["yc"] + 0.01 * k),
        "dir": belly.N,
        "mask": lambda P, obj=None, m=belly: belly_mask(P, m, k, bp),
    }
    return specs


def _edit_bones(arm, fn):
    was_hidden = arm.hide_get()
    arm.hide_set(False)
    view_layer = bpy.context.view_layer
    prev_active = view_layer.objects.active
    view_layer.objects.active = arm
    prev_mode = bpy.context.object.mode if bpy.context.object else "OBJECT"
    if prev_mode != "OBJECT":
        bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        fn(arm.data.edit_bones)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
        view_layer.objects.active = prev_active
        arm.hide_set(was_hidden)


def zone_bones(arm, group):
    """Jiggle bones of a zone side: <group>_<carrier>, one per carrying body bone."""
    prefix = group + "_"
    return [b for b in arm.data.bones if b.name.startswith(prefix)]


def is_body_bone(name):
    return not name.startswith("AP_") and not any(k in name.lower() for k in NON_BODY)


CARRIER_MIN_SHARE = 0.04


def carriers_for(z_by_obj):
    """Body bones carrying a zone's flesh: each vertex's strongest body influence, kept
    when it carries at least 4% of the zone (vertices fall back to their next carrier)."""
    mass = {}
    for obj, z in z_by_obj:
        names, idx, wts = weight_backup(obj)
        body = np.array([is_body_bone(n) for n in names])
        w = np.where(body[idx], wts, 0.0)
        best = np.argmax(w, axis=1)
        for i in np.nonzero((z > 0) & (w.max(axis=1) > 0))[0]:
            name = names[idx[i, best[i]]]
            mass[name] = mass.get(name, 0.0) + float(z[i] * w[i, best[i]])
    total = sum(mass.values())
    return sorted(n for n, v in mass.items() if total and v >= CARRIER_MIN_SHARE * total)


def set_zone_bones(group, spec, carriers, reach=1.0):
    """Create or move the zone side's jiggle bones (children of their carriers) and delete
    bones no longer wanted. Each bone sits on the line from its carrier's joint through
    the zone's spring point from the joint the zone swings about (hip joint for legs and
    butt, hips for the belly), `reach` times as far out (a lever for impacts), a few mm
    apart so the game keeps them as separate points."""
    arm = skeleton()
    mw = arm.matrix_world
    inv = mw.inverted()
    wanted = {f"{group}_{c}": c for c in carriers}

    def edit(edit_bones):
        for eb in list(edit_bones):
            if eb.name == group or (eb.name.startswith(group + "_") and eb.name not in wanted):
                edit_bones.remove(eb)
        for j, (name, carrier) in enumerate(sorted(wanted.items())):
            parent = edit_bones.get(carrier)
            if parent is None:
                continue
            pivot = spec["pivot"]
            head = pivot + (spec["head"] - pivot) * reach + spec["dir"] * 0.004 * j
            eb = edit_bones.get(name) or edit_bones.new(name)
            eb.head = inv @ Vector(head)
            eb.tail = inv @ Vector(head + spec["dir"] * 0.05)
            eb.parent = parent
            eb.use_connect = False
            eb.use_deform = True

    _edit_bones(arm, edit)


def place_zone_bones(zone):
    """Move an active zone's jiggle bones after its Impact reach changed (weights stay)."""
    scene = bpy.context.scene
    arm = skeleton()
    if arm is None or not getattr(scene, f"ap_jz_{zone}"):
        return
    specs = zone_specs()
    reach = getattr(scene, f"ap_phys_{zone}_reach")
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        carriers = [b.parent.name for b in zone_bones(arm, group) if b.parent]
        if carriers:
            set_zone_bones(group, specs[(zone, side)], carriers, reach)


def _reach_update(self, context):
    for zone in ZONES:
        place_zone_bones(zone)
    schedule_preview_refresh()


def read_attr(obj, name):
    attr = obj.data.attributes.get(name)
    if attr is None:
        return None
    values = np.empty(len(obj.data.vertices), dtype=np.float32)
    attr.data.foreach_get("value", values)
    return values


W0_SLOTS = 4  # game meshes have at most 4 influences per vertex
W0_NAMES = "ap_w0_names"


def weight_backup(obj):
    """The original (game) skin weights: group names, (n x 4) group indices and weights.
    Stored on the mesh, so jiggle zones can be added and removed any number of times
    without changing them. Older sessions may already have lost weights where a zone had
    full amount (the zone took everything); those vertices take the weights of the
    nearest intact vertex."""
    data = mesh_data(obj)
    if "w0" in data:
        return data["w0"]
    n = len(obj.data.vertices)
    attrs = obj.data.attributes
    idx = np.zeros((n, W0_SLOTS), dtype=np.int32)
    wts = np.zeros((n, W0_SLOTS), dtype=np.float32)
    if W0_NAMES in obj and attrs.get("ap_w0_g0") is not None:
        names = json.loads(obj[W0_NAMES])
        for k in range(W0_SLOTS):
            col_i = np.empty(n, dtype=np.int32)
            col_w = np.empty(n, dtype=np.float32)
            attrs[f"ap_w0_g{k}"].data.foreach_get("value", col_i)
            attrs[f"ap_w0_w{k}"].data.foreach_get("value", col_w)
            idx[:, k], wts[:, k] = col_i, col_w
        data["w0"] = (names, idx, wts)
        return data["w0"]
    names = [g.name for g in obj.vertex_groups]
    ap = {g.index for g in obj.vertex_groups if g.name.startswith("AP_")}
    keep = np.ones(n)
    for attr in attrs:
        if attr.name.startswith("apjw_"):
            w = np.empty(n, dtype=np.float32)
            attr.data.foreach_get("value", w)
            keep *= 1.0 - w
    valid = np.zeros(n, dtype=bool)
    for v in obj.data.vertices:
        i = v.index
        if keep[i] < 1e-3:
            continue
        row = sorted(
            ((g.group, g.weight) for g in v.groups if g.group not in ap), key=lambda x: -x[1]
        )
        row = row[:W0_SLOTS]
        total = sum(w for _, w in row)
        if total <= 1e-6:
            continue
        for k, (g, w) in enumerate(row):
            idx[i, k], wts[i, k] = g, w / total
        valid[i] = True
    bad = np.nonzero(~valid)[0]
    if len(bad) and valid.any():
        source = repair_sources(obj, data, valid)
        idx[bad], wts[bad] = idx[source[bad]], wts[source[bad]]
        print(f"AP Mod Tools: repaired lost skin weights of {len(bad)} vertices in {obj.name}")
    obj[W0_NAMES] = json.dumps(names)
    for k in range(W0_SLOTS):
        for name, kind, col in (
            (f"ap_w0_g{k}", "INT", idx[:, k]),
            (f"ap_w0_w{k}", "FLOAT", wts[:, k]),
        ):
            if attrs.get(name) is not None:
                attrs.remove(attrs[name])
            attrs.new(name, kind, "POINT").data.foreach_set("value", col)
    data["w0"] = (names, idx, wts)
    return data["w0"]


def repair_sources(obj, data, valid):
    """For every vertex: the nearest vertex with intact weights, walking along the surface
    (mesh edges and seam twins), so a thigh vertex never borrows from the skirt above it.
    Vertices on islands without intact weights fall back to the nearest one in space."""
    n = len(obj.data.vertices)
    edges = np.empty(len(obj.data.edges) * 2, dtype=np.int64)
    obj.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    group = data["group"]  # vertices split at UV seams share a position group
    rep = np.full(data["ngroups"], -1, dtype=np.int64)
    rep[group[::-1]] = np.arange(n)[::-1]
    twins = np.stack([np.arange(n), rep[group]], axis=1)
    links = np.concatenate([edges, twins[twins[:, 0] != twins[:, 1]]])
    links = np.concatenate([links, links[:, ::-1]])
    links = links[np.argsort(links[:, 0], kind="stable")]
    starts = np.searchsorted(links[:, 0], np.arange(n + 1))
    source = np.where(valid, np.arange(n), -1)
    frontier = list(np.nonzero(valid)[0])
    while frontier:
        nxt = []
        for v in frontier:
            for u in links[starts[v] : starts[v + 1], 1]:
                if source[u] < 0:
                    source[u] = source[v]
                    nxt.append(u)
        frontier = nxt
    left = np.nonzero(source < 0)[0]
    if len(left):
        from mathutils.kdtree import KDTree

        good = np.nonzero(valid)[0]
        tree = KDTree(len(good))
        for j, i in enumerate(good):
            tree.insert(data["base"][i], j)
        tree.balance()
        for i in left:
            source[i] = good[tree.find(data["base"][i])[1]]
    return source


def split_info(obj):
    """Active zone sides of a mesh: [(share z per vertex, {carrier group: jiggle group})]."""
    arm = skeleton()
    groups = obj.vertex_groups
    out = []
    for name in [a.name for a in obj.data.attributes if a.name.startswith("apjw_")]:
        pairs = {}
        for b in zone_bones(arm, name[5:]):
            carrier = groups.get(b.parent.name) if b.parent else None
            if carrier is None:
                continue
            jiggle = groups.get(b.name) or groups.new(name=b.name)
            pairs[carrier.index] = jiggle.index
        if pairs:
            out.append((read_attr(obj, name), pairs))
    return out


def rebuild_weights(obj, verts):
    """Skin weights of `verts`: the original weights, except that each active zone moves
    z of the vertex's strongest carrier's weight onto that carrier's jiggle bone (the same
    rule the mod builder uses in the game)."""
    names, idx, wts = weight_backup(obj)
    groups = obj.vertex_groups
    current = [groups.get(name) for name in names]
    splits = split_info(obj)
    jiggle_groups = {j for _, pairs in splits for j in pairs.values()}
    ap = {g.index for g in groups if g.name.startswith("AP_")}
    for i in verts:
        i = int(i)
        orig = {}
        for k in range(W0_SLOTS):
            g = current[idx[i, k]] if wts[i, k] > 0 else None
            if g is not None:
                orig[g.index] = orig.get(g.index, 0.0) + float(wts[i, k])
        takes, load = [], {}
        for z, pairs in splits:
            zi = float(z[i])
            cands = [g for g in orig if g in pairs]
            if zi <= 0 or not cands:
                continue
            c = max(cands, key=orig.get)
            takes.append((c, pairs[c], zi))
            load[c] = load.get(c, 0.0) + zi
        final = dict(orig)
        for c, j, zi in takes:
            moved = orig[c] * zi / max(load[c], 1.0)
            final[c] -= moved
            final[j] = final.get(j, 0.0) + moved
        member = set()
        for g in obj.data.vertices[i].groups:
            member.add(g.group)
            if g.group in jiggle_groups or g.group not in ap:
                g.weight = max(final.get(g.group, 0.0), 0.0)
        for gi, w in final.items():
            if gi not in member and w > 0:
                groups[gi].add([i], w, "REPLACE")


def drop_zone_groups(obj, group, keep=()):
    """Remove a zone side's vertex groups (old single-bone ones too) except `keep`."""
    for g in list(obj.vertex_groups):
        if g.name == group or (g.name.startswith(group + "_") and g.name not in keep):
            obj.vertex_groups.remove(g)


def legacy_zones():
    """Zones made by add-on 0.3/0.4 (one bone named like the zone side)."""
    arm = skeleton()
    return [
        zone
        for zone, (_, sides, _) in ZONES.items()
        if arm and any(bone_name(zone, s) in arm.data.bones for s in sides)
    ]


NON_BODY = ("cloth", "skirt", "hair", "tail", "ear", "weapon", "sleeve", "ribbon", "cape", "furry")


PIECES_MASK = "AP_removed_pieces"
PIECES_MODIFIER = "AP removed pieces"
PIECE_NAMES = {  # the last word of a bone family -> how the Accessories list names it
    "Ear": "Ears",
    "Cloak": "Cloak",
    "Cape": "Cape",
    "Wing": "Wings",
    "Ribbon": "Ribbons",
    "Bracelet": "Bracelets",
    "Necklace": "Necklace",
    "Chest": "Chest ornament",
    "Yaodai": "Sash",
    "Armor": "Armour",
    "Sleeve": "Sleeves",
    "Clip": "Hair clip",
    "Bell": "Bells",
    "Belt": "Belt",
}
ACCESSORY_WORDS = {"cloth", "skirt", "hair", "tail", "ear", "weapon", "sleeve", "ribbon", "cape"}
ACCESSORY_WORDS |= {"furry", "weiba"}


def bone_family(name):
    """The accessory a bone belongs to ('MidClothCloakE03' -> 'ClothCloak', 'LeftHairEarA02'
    -> 'HairEar'); None for the body's own bones (by whole words: 'ForeArm' is no ear)."""
    if name.startswith("AP_"):
        return None
    for side in ("Left", "Right", "Mid"):
        if name.startswith(side):
            name = name[len(side) :]
            break
    family = re.sub(r"[A-Z]?\d*$", "", name)
    words = {w.lower() for w in re.findall(r"[A-Z][a-z]*", family)}
    return family if family and words & ACCESSORY_WORDS else None


def piece_label(family):
    """'ClothCloak' -> 'Cloak', 'HairEar' -> 'Ears', 'ClothArmRibbon' -> 'Arm ribbons'."""
    words = re.findall(r"[A-Z][a-z]*", family) or [family]
    if words[0] == "Cloth" and len(words) > 1:
        words = words[1:]
    if words[-1] in PIECE_NAMES:
        last = PIECE_NAMES[words[-1]]
        rest = " ".join(w.lower() for w in words[:-1] if w != "Hair" or len(words) == 1)
        return f"{rest} {last.lower()}".capitalize() if rest else last
    return " ".join(words).capitalize()


def mesh_pieces(obj):
    """The pieces of an outfit mesh that can be removed on their own, where it holds more than
    one (Luruka's ears are in her cloak's mesh): family -> (label, its bones). A piece is the
    bones of one accessory that carry at least one separate part of the mesh. Skirts and tails
    have their own switches."""
    data = mesh_data(obj)
    if "removable" in data:
        return data["removable"]
    pieces = {}
    if "_cloth_" in data["part"]:
        names, idx, wts = weight_backup(obj)
        families = [bone_family(n) for n in names]
        kinds = sorted({f for f in families if f}, key=str)
        column = np.array([kinds.index(f) + 1 if f else 0 for f in families] + [0])
        isl = _islands(data)
        carried, body = set(), False
        for label in np.unique(isl):
            sel = isl == label
            per = np.bincount(
                column[np.minimum(idx[sel], len(names))].ravel(),
                wts[sel].ravel(),
                minlength=len(kinds) + 1,
            )
            top = int(np.argmax(per))
            if top == 0:
                body = True
            else:
                carried.add(kinds[top - 1])
        carried = {f for f in carried if not any(k in f.lower() for k in ("skirt", "tail"))}
        if len(carried) + body >= 2:
            pieces = {
                f: (
                    piece_label(f),
                    sorted(n for n, g in zip(names, families, strict=True) if g == f),
                )
                for f in carried
            }
    data["removable"] = pieces
    return pieces


def removed_pieces(obj):
    try:
        return list(json.loads(obj.get("ap_removed_pieces", "[]")))
    except ValueError:
        return []


def apply_piece_mask(obj):
    """Hide the removed pieces in Blender as the mod builder removes them in the game: every
    vertex hanging at least 30% on their bones."""
    pieces = mesh_pieces(obj)
    removed = [f for f in removed_pieces(obj) if f in pieces]
    group = obj.vertex_groups.get(PIECES_MASK)
    if group is not None:
        obj.vertex_groups.remove(group)
    modifier = obj.modifiers.get(PIECES_MODIFIER)
    if removed:
        bones = {b for f in removed for b in pieces[f][1]}
        names, idx, wts = weight_backup(obj)
        hit = np.array([n in bones for n in names] + [False])
        share = (wts * hit[np.minimum(idx, len(names))]).sum(axis=1)
        group = obj.vertex_groups.new(name=PIECES_MASK)
        group.add([int(i) for i in np.nonzero(share >= 0.3)[0]], 1.0, "REPLACE")
        if modifier is None:
            modifier = obj.modifiers.new(PIECES_MODIFIER, "MASK")
            modifier.invert_vertex_group = True
        modifier.vertex_group = PIECES_MASK
    if modifier is not None:
        modifier.show_viewport = modifier.show_render = bool(removed)


def draw_parts(layout):
    """The Accessories list: every mesh, and the pieces of meshes that hold several."""
    for obj in sorted(game_meshes(), key=lambda o: o.name):
        layout.prop(obj, "ap_keep", text=obj["ap_mesh_name"])
        if not obj.ap_keep or not (
            obj.data.shape_keys and REGION_KEY in obj.data.shape_keys.key_blocks
        ):
            continue
        removed = removed_pieces(obj)
        for family, (label, _bones) in sorted(mesh_pieces(obj).items(), key=lambda t: t[1][0]):
            row = layout.row()
            row.separator(factor=2.5)
            gone = family in removed
            op = row.operator(
                "ap.piece_toggle", text=label, icon="CHECKBOX_DEHLT" if gone else "CHECKBOX_HLT"
            )
            op.mesh, op.piece = obj.name, family


def body_fraction(obj):
    """Share of each vertex's original skinning that comes from body bones. Cloth, hair and
    tail bones already have their own physics in the game, so jiggle zones leave them."""
    data = mesh_data(obj)
    if "body_frac" in data:
        return data["body_frac"]
    names, idx, wts = weight_backup(obj)
    is_body = np.array(
        [not any(k in n.lower() for k in NON_BODY) and not n.startswith("AP_") for n in names]
    )
    body = (wts * is_body[idx]).sum(axis=1)
    total = wts.sum(axis=1)
    data["body_frac"] = np.where(total > 0, body / np.maximum(total, 1e-9), 0.0)
    return data["body_frac"]


def apply_zone(zone):
    """(Re)build a zone: share per vertex (amount x area), carriers, jiggle bones, weights."""
    scene = bpy.context.scene
    amount = getattr(scene, f"ap_ja_{zone}")
    specs = zone_specs()
    meshes = shaped_meshes()
    for obj in meshes:
        weight_backup(obj)  # before anything changes
    count = 0
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        spec = specs[(zone, side)]
        z_by_obj = []
        for obj in meshes:  # the outfit mesh holds the body; hair and head never jiggle
            mask = spec["mask"](mesh_data(obj)["base"], obj)
            z = amount * mask
            if "_cloth_" not in obj.get("ap_part", ""):
                mask = np.zeros_like(mask)
                z = np.zeros_like(z)
            # Intensity controls only how much weight moves to the jiggle bone.  Applying
            # the footprint cutoff after intensity made low settings progressively lose
            # vertices and, on smaller bodies, every viable carrier bone.
            z_by_obj.append((obj, np.where(mask > 0.005, z, 0.0).astype(np.float32)))
        carriers = carriers_for(z_by_obj)
        wanted = {f"{group}_{c}" for c in carriers}
        touched = []
        for obj, z in z_by_obj:
            old = read_attr(obj, f"apjw_{group}")
            affected = z > 0 if old is None else (z > 0) | (old > 0)
            if old is not None:
                obj.data.attributes.remove(obj.data.attributes[f"apjw_{group}"])
            drop_zone_groups(obj, group, keep=wanted)
            obj.data.attributes.new(f"apjw_{group}", "FLOAT", "POINT").data.foreach_set("value", z)
            touched.append((obj, np.nonzero(affected)[0]))
            count += int((z > 0).sum())
        set_zone_bones(group, spec, carriers, getattr(scene, f"ap_phys_{zone}_reach"))
        for obj, verts in touched:
            rebuild_weights(obj, verts)
    return count


def remove_zone(zone):
    meshes = shaped_meshes()
    for obj in meshes:
        weight_backup(obj)
    for side in ZONES[zone][1]:
        group = bone_name(zone, side)
        for obj in meshes:
            old = read_attr(obj, f"apjw_{group}")
            if old is not None:
                obj.data.attributes.remove(obj.data.attributes[f"apjw_{group}"])
            drop_zone_groups(obj, group)
            if old is not None:
                rebuild_weights(obj, np.nonzero(old > 0)[0])
        set_zone_bones(group, None, [])


def migrate_zones():
    """Rebuild zones made by older versions of the add-on with anchored jiggle bones."""
    scene = bpy.context.scene
    for zone in legacy_zones():
        if getattr(scene, f"ap_jz_{zone}"):
            apply_zone(zone)
        else:
            remove_zone(zone)


def _amount_update(self, context):
    for zone in ZONES:
        if getattr(self, f"ap_jz_{zone}"):
            apply_zone(zone)
    schedule_preview_refresh()


SKIRT_MASK = "AP_view_skirt"
SKIRT_MODIFIER = "AP hide skirt"
KEEP_TEXT = {  # ap_keep_skirt / ap_keep_tail: exceptions to the launcher's switches
    "skirt": "Keep skirt with \"Remove skirts on every edit\"",
    "tail": "Keep tail with \"Remove tails on every edit\"",
}


def removable_bone(name, keyword):
    low = name.lower()
    return keyword in low and not (keyword == "tail" and "hair" in low)  # not ponytails


def _hide_skirt_update(self, context):
    """Hide skirt/tail in Blender (a Mask modifier). "Hide skirt" is for viewing only;
    "Remove ... in game" also removes them in the game (the same vertices: 30% or more on
    skirt/tail bones)."""
    hidden = [
        k
        for k, on in (
            ("skirt", self.ap_hide_skirt or self.ap_remove_skirt),
            ("tail", self.ap_remove_tail),
        )
        if on
    ]
    for obj in shaped_meshes():
        modifier = obj.modifiers.get(SKIRT_MODIFIER)
        group = obj.vertex_groups.get(SKIRT_MASK)
        if group is not None:
            obj.vertex_groups.remove(group)
        if hidden:
            names, idx, wts = weight_backup(obj)
            hit = np.array([any(removable_bone(n, k) for k in hidden) for n in names])
            share = (wts * hit[idx]).sum(axis=1)
            group = obj.vertex_groups.new(name=SKIRT_MASK)
            group.add([int(i) for i in np.nonzero(share >= 0.3)[0]], 1.0, "REPLACE")
            if modifier is None:
                modifier = obj.modifiers.new(SKIRT_MODIFIER, "MASK")
                modifier.invert_vertex_group = True
            modifier.vertex_group = SKIRT_MASK
        if modifier is not None:
            modifier.show_viewport = modifier.show_render = bool(hidden)


# =========================================================================== motion preview
def physics_params(scene, part):
    return {key: getattr(scene, f"ap_phys_{part}_{key}") for key in PHYSICS}


def game_physics(scene, part, keys=None):
    """mod.json settings of a part (Blender-only settings such as reach left out)."""
    return {
        PHYSICS[k][3]: getattr(scene, f"ap_phys_{part}_{k}")
        for k in (keys or PHYSICS)
        if PHYSICS[k][3]
    }


def spring_feel(spring, damping):
    """What the spring settings look like: shakes per second and time to settle."""
    keep = 1.0 - min(damping, 0.999)
    if keep >= 0.999999:
        settle = "never settles"
    else:
        seconds = math.log(0.1) / (GAME_STEPS * math.log(math.sqrt(keep)))
        settle = f"settles in {seconds:.2f} s"
    c = (2.0 - damping - spring) / (2.0 * math.sqrt(keep))
    if c >= 1.0:
        return f"no bounce (one soft sway), {settle}"
    return f"about {math.acos(c) * GAME_STEPS / (2 * math.pi):.0f} shakes per second, {settle}"


GAME_STEPS = 90.0  # MagicaCloth2 simulation steps per second (the game's setting)


def simulate(base, fps, p, axis=None):
    """The game's BoneSpring steps for one jiggle point following `base` (F x 3, metres,
    sampled at `fps`), always at the game's 90 steps per second, so slow motion shows the
    same movement. Per step: speed *= 1 - damping; (1 - sway) of the body's own movement
    moves the point rigidly; it is pulled back by `spring`; it stays within `travel` of
    rest, and within travel * limit along `axis` (F x 3, the zone's limited direction).
    Returns the offsets the game shows at each frame: `strength` of the simulated ones."""
    frames = len(base)
    steps = int(math.ceil((frames - 1) / fps * GAME_STEPS)) + 1
    ft = np.minimum(np.arange(steps) * fps / GAME_STEPS, frames - 1)
    f0 = np.floor(ft).astype(int)
    f1 = np.minimum(f0 + 1, frames - 1)
    a = (ft - f0)[:, None]
    b_steps = base[f0] * (1 - a) + base[f1] * a
    along_max = p["travel"] * p.get("limit", 1.0)
    ax = None
    if axis is not None and along_max < p["travel"]:
        ax = axis[f0] * (1 - a) + axis[f1] * a
        ax /= np.linalg.norm(ax, axis=1, keepdims=True)
    pull, keep, carry = p["spring"], 1 - min(p["damping"], 0.999), 1 - p["sway"]
    grav = np.array([0.0, 0.0, -p["gravity"]]) / GAME_STEPS**2
    travel = p["travel"]
    pos = b_steps[0].copy()
    prev = pos.copy()
    last = pos.copy()
    sim = np.zeros_like(b_steps)
    for k in range(steps):
        b = b_steps[k]
        move = (b - last) * carry
        last = b
        pos += move
        prev += move
        vel = (pos - prev) * keep
        prev = pos.copy()
        pos = pos + vel + grav
        pos += (b - pos) * pull
        off = pos - b
        if ax is not None:
            along = float(off @ ax[k])
            if abs(along) > along_max:
                off = off - ax[k] * (along - math.copysign(along_max, along))
        dist = np.linalg.norm(off)
        if dist > travel:
            off = off / dist * travel
        pos = b + off
        sim[k] = off
    st = np.arange(frames) / fps * GAME_STEPS
    k0 = np.minimum(np.floor(st).astype(int), steps - 1)
    k1 = np.minimum(k0 + 1, steps - 1)
    w = (st - k0)[:, None]
    return (sim[k0] * (1 - w) + sim[k1] * w) * p["strength"]


def rest_matrices(arm):
    return {b.name: np.array(b.matrix_local) for b in arm.data.bones}


def _rotation_between(source, target):
    """Smallest 3x3 rotation taking one direction to another."""
    a, b = unit(np.asarray(source, dtype=float)), unit(np.asarray(target, dtype=float))
    v = np.cross(a, b)
    c = float(np.clip(a @ b, -1.0, 1.0))
    s = np.linalg.norm(v)
    if s < 1e-8:
        if c > 0:
            return np.eye(3)
        helper = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
        v = unit(np.cross(a, helper))
        return -np.eye(3) + 2.0 * np.outer(v, v)
    k = np.array([[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]])
    return np.eye(3) + k + k @ k * ((1.0 - c) / (s * s))


def normalize_target_orientation(poses, rest):
    """Align a globally sideways source clip without changing its articulated pose."""
    if "Hips" not in poses or "Head" not in poses:
        return poses
    rest_axis = rest["Head"][:3, 3] - rest["Hips"][:3, 3]
    first_axis = poses["Head"][0, :3, 3] - poses["Hips"][0, :3, 3]
    if unit(rest_axis) @ unit(first_axis) >= 0.5:
        return poses
    turn = _rotation_between(first_axis, rest_axis)
    pivots = poses["Hips"][:, :3, 3].copy()
    for name, mats in list(poses.items()):
        fixed = mats.copy()
        fixed[:, :3, 3] = np.einsum("ij,fj->fi", turn, fixed[:, :3, 3] - pivots) + pivots
        fixed[:, :3, :3] = np.einsum("ij,fjk->fik", turn, fixed[:, :3, :3])
        poses[name] = fixed
    return poses


def motion_poses(arm, motion, loops):
    """Map each source bone's world-space animation delta onto the target rest pose.

    The exported game matrices use a common world basis. Rebuilding them recursively as
    local deltas changes the axes of articulated bones: forward leg motion becomes lateral
    motion, and arms inherit leg-like rotations. Preserve the proven per-bone world delta,
    then apply one rigid whole-body correction only when a clip is globally sideways (the
    body-01 case). That correction cannot distort the pose or swap limb axes.
    """
    rest = rest_matrices(arm)
    names = [str(n) for n in motion["names"]]
    index = {n: i for i, n in enumerate(names)}
    world = np.tile(motion["world"], (loops, 1, 1, 1))
    frames = len(world)
    poses = {}
    order = []

    def visit(bone):
        order.append(bone)
        for child in bone.children:
            visit(child)

    for bone in arm.data.bones:
        if bone.parent is None:
            visit(bone)
    for bone in order:
        i = index.get(bone.name)
        if i is not None:
            source_rest = C @ motion["rest_world"][i] @ C_INV
            source_anim = np.einsum("ij,fjk,kl->fil", C, world[:, i], C_INV)
            poses[bone.name] = source_anim @ np.linalg.inv(source_rest) @ rest[bone.name]
        elif bone.parent is not None and bone.parent.name in poses:
            rel = np.linalg.inv(rest[bone.parent.name]) @ rest[bone.name]
            poses[bone.name] = poses[bone.parent.name] @ rel
        else:
            poses[bone.name] = np.tile(rest[bone.name], (frames, 1, 1))
    return normalize_target_orientation(poses, rest), frames, order


def validate_poses(poses, rest):
    """Reject a broken retarget instead of writing a sideways/detached preview action."""
    if not poses or any(not np.isfinite(mats).all() for mats in poses.values()):
        raise ValueError("Motion contains invalid transforms")
    if "Hips" not in poses or "Head" not in poses:
        return
    rest_axis = rest["Head"][:3, 3] - rest["Hips"][:3, 3]
    rest_height = np.linalg.norm(rest_axis)
    if rest_height < 1e-5:
        return
    axis = poses["Head"][:, :3, 3] - poses["Hips"][:, :3, 3]
    distance = np.linalg.norm(axis, axis=1)
    upright = axis @ unit(rest_axis) / np.maximum(distance, 1e-9)
    if distance.min() < 0.55 * rest_height or distance.max() > 1.55 * rest_height:
        raise ValueError("Motion separates the head from the body")
    # A jump/evade may intentionally turn later; the first frame is the retarget sanity
    # check that catches the body-01 sideways-at-open failure.
    if upright[0] < 0.2:
        raise ValueError("Motion retarget starts away from this body's rest orientation")


TEST_MOTIONS = {
    "BOUNCE": ("Test: gentle bounce", "Soft up-down bob, like walking in place"),
    "SWAY": ("Test: hip sway", "Hips sway side to side (good for thighs and butt)"),
    "LAND": ("Test: jump down and land", "Short fall, landing, then standing still to settle"),
    "STOP": ("Test: run and stop", "Runs forward and stops suddenly"),
    "HOP": ("Test: hop", "Fast hops with hard landings"),
    "SHAKE": ("Test: twist", "Quick left-right twist"),
}


def test_motion(arm, kind, fps):
    """Procedural whole-body test motions (armature space, Z up, front -Y)."""
    rest = rest_matrices(arm)
    seconds = 4.0
    frames = int(fps * seconds)
    t = np.arange(frames) / fps
    offsets = np.tile(np.eye(4), (frames, 1, 1))
    hips = rest.get("Hips", np.eye(4))[:3, 3]

    def about(axis, ang):  # rotation about the hips, per frame
        c, s = np.cos(ang), np.sin(ang)
        rot = np.tile(np.eye(4), (frames, 1, 1))
        i, j = {"z": (0, 1), "y": (2, 0)}[axis]
        rot[:, i, i], rot[:, i, j], rot[:, j, i], rot[:, j, j] = c, -s, s, c
        pivot, back = np.eye(4), np.eye(4)
        pivot[:3, 3], back[:3, 3] = hips, -hips
        return pivot @ rot @ back

    if kind == "HOP":
        offsets[:, 2, 3] = 0.09 * np.abs(np.sin(np.pi * 1.6 * t))
    elif kind == "SHAKE":
        offsets = about("z", np.radians(14) * np.sin(2 * np.pi * 1.3 * t))
        offsets[:, 2, 3] += 0.03 * np.abs(np.sin(2 * np.pi * 2.6 * t))
    elif kind == "BOUNCE":
        offsets[:, 2, 3] = 0.03 * (1 - np.cos(2 * np.pi * 1.5 * t)) / 2
    elif kind == "SWAY":
        offsets = about("y", np.radians(4) * np.sin(2 * np.pi * 0.9 * t))
        offsets[:, 0, 3] += 0.045 * np.sin(2 * np.pi * 0.9 * t)
    elif kind == "LAND":
        g, h = 9.81, 0.35
        t_land = math.sqrt(2 * h / g)
        z = np.where(t < t_land, h - 0.5 * g * t**2, 0.0)
        after = np.clip(t - t_land, 0, None)
        z -= 0.06 * np.sin(np.pi * np.clip(after / 0.35, 0, 1)) * (t >= t_land)  # knees give
        offsets[:, 2, 3] = z
    elif kind == "STOP":
        v, t_stop, brake = 2.5, 1.4, 0.12
        ramp = np.clip(t / 0.5, 0, 1)
        speed = v * ramp * ramp * (3 - 2 * ramp) * np.clip((t_stop + brake - t) / brake, 0, 1)
        offsets[:, 1, 3] = -np.cumsum(speed) / fps  # forward is -Y
    poses = {name: offsets @ m for name, m in rest.items()}
    order = []

    def visit(bone):
        order.append(bone)
        for child in bone.children:
            visit(child)

    for bone in arm.data.bones:
        if bone.parent is None:
            visit(bone)
    return poses, frames, order


def jiggle_bones(arm, scene):
    """(bone, physics part) for the chest and every active zone's jiggle bones."""
    out = [(n, "chest") for n in ("LeftInnerBreast", "RightInnerBreast") if n in arm.data.bones]
    for zone, (_, sides, _) in ZONES.items():
        if getattr(scene, f"ap_jz_{zone}"):
            for s in sides:
                out += [(b.name, zone) for b in zone_bones(arm, bone_name(zone, s))]
    return out


def _quats(rot):
    """(F x 3 x 3) rotation matrices -> (F x 4) unit quaternions (w, x, y, z), sign-continuous.
    Shepperd's method: robust for any angle (bones pointing down are ~180 degrees turned)."""
    m = rot
    tr = m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]
    q = np.empty((len(m), 4))
    cases = (
        tr > 0,
        (m[:, 0, 0] >= m[:, 1, 1]) & (m[:, 0, 0] >= m[:, 2, 2]),
        m[:, 1, 1] >= m[:, 2, 2],
    )
    done = np.zeros(len(m), dtype=bool)
    for c, pick in enumerate(cases + (np.ones(len(m), dtype=bool),)):
        sel = pick & ~done
        done |= sel
        if not sel.any():
            continue
        r = m[sel]
        if c == 0:
            s = np.sqrt(1 + tr[sel]) * 2
            vals = (
                0.25 * s,
                (r[:, 2, 1] - r[:, 1, 2]) / s,
                (r[:, 0, 2] - r[:, 2, 0]) / s,
                (r[:, 1, 0] - r[:, 0, 1]) / s,
            )
        elif c == 1:
            s = np.sqrt(np.maximum(1 + r[:, 0, 0] - r[:, 1, 1] - r[:, 2, 2], 1e-12)) * 2
            vals = (
                (r[:, 2, 1] - r[:, 1, 2]) / s,
                0.25 * s,
                (r[:, 0, 1] + r[:, 1, 0]) / s,
                (r[:, 0, 2] + r[:, 2, 0]) / s,
            )
        elif c == 2:
            s = np.sqrt(np.maximum(1 + r[:, 1, 1] - r[:, 0, 0] - r[:, 2, 2], 1e-12)) * 2
            vals = (
                (r[:, 0, 2] - r[:, 2, 0]) / s,
                (r[:, 0, 1] + r[:, 1, 0]) / s,
                0.25 * s,
                (r[:, 1, 2] + r[:, 2, 1]) / s,
            )
        else:
            s = np.sqrt(np.maximum(1 + r[:, 2, 2] - r[:, 0, 0] - r[:, 1, 1], 1e-12)) * 2
            vals = (
                (r[:, 1, 0] - r[:, 0, 1]) / s,
                (r[:, 0, 2] + r[:, 2, 0]) / s,
                (r[:, 1, 2] + r[:, 2, 1]) / s,
                0.25 * s,
            )
        q[sel] = np.stack(vals, axis=1)
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    for f in range(1, len(q)):
        if q[f] @ q[f - 1] < 0:
            q[f] = -q[f]
    return q


def _rotations(q):
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    return np.stack(
        [
            np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], 1),
            np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], 1),
            np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], 1),
        ],
        axis=1,
    )


def resample(mats, times):
    """Pose matrices (F x 4 x 4) at fractional frame positions (rotation by normalised
    quaternion blend, translation and scale linearly)."""
    f0 = np.floor(times).astype(int)
    f1 = np.minimum(f0 + 1, len(mats) - 1)
    a = (times - f0)[:, None]
    scale = np.linalg.norm(mats[:, :3, :3], axis=1)  # column lengths
    q = _quats(mats[:, :3, :3] / scale[:, None, :])
    qi = q[f0] * (1 - a) + q[f1] * a
    qi /= np.linalg.norm(qi, axis=1, keepdims=True)
    out = np.tile(np.eye(4), (len(times), 1, 1))
    out[:, :3, :3] = _rotations(qi) * (scale[f0] * (1 - a) + scale[f1] * a)[:, None, :]
    out[:, :3, 3] = mats[f0, :3, 3] * (1 - a) + mats[f1, :3, 3] * a
    return out


def bake_preview(arm, scene, motion_key):
    fps = 30.0
    if motion_key in TEST_MOTIONS:
        poses, frames, order = test_motion(arm, motion_key, fps)
    else:
        motion = _motions[motion_key]
        fps = float(motion["fps"])
        world = motion["world"]
        if np.abs(world[0, :, :3, 3] - world[-1, :, :3, 3]).max() < 0.03:  # a loop
            loops = max(1, int(math.ceil(4.0 * fps / len(world))))
        else:  # a one-off action: play once, then hold the last pose so the jiggle settles
            hold = np.repeat(world[-1:], int(1.5 * fps), axis=0)
            motion = dict(motion, world=np.concatenate([world, hold]))
            loops = 1
        poses, frames, order = motion_poses(arm, motion, loops)
    validate_poses(poses, rest_matrices(arm))
    speed = scene.ap_preview_speed
    if speed < 0.999:  # slow motion: same physics, sampled finer, played at the same fps
        out_frames = int(round((frames - 1) / speed)) + 1
        times = np.minimum(np.arange(out_frames) * speed, frames - 1)
        poses = {name: resample(m, times) for name, m in poses.items()}
        frames = out_frames
    sim_fps = fps / speed if speed < 0.999 else fps
    rest = rest_matrices(arm)
    animated = dict(poses)  # poses before jiggle: children stay relative to these
    moves = {}  # part -> largest jiggle shown (metres)
    for name, part in jiggle_bones(arm, scene):
        params = physics_params(scene, part)
        if part == "chest":
            params["limit"] = 1.0
        axis = None
        parent = arm.data.bones[name].parent
        if parent is not None and parent.name in animated and params["limit"] < 1.0:
            turn = animated[parent.name][:, :3, :3] @ np.linalg.inv(rest[parent.name][:3, :3])
            axis = turn @ np.array(LIMIT_AXES[getattr(scene, f"ap_phys_{part}_axis")][0])
            axis /= np.linalg.norm(axis, axis=1, keepdims=True)
        offsets = simulate(poses[name][:, :3, 3], sim_fps, params, axis)
        moves[part] = max(moves.get(part, 0.0), float(np.linalg.norm(offsets, axis=1).max()))
        poses[name] = poses[name].copy()
        poses[name][:, :3, 3] += offsets
    basis = {}
    for bone in order:
        pose = poses[bone.name]
        if bone.parent is None:
            basis[bone.name] = np.linalg.inv(rest[bone.name]) @ pose
        else:
            rel = np.linalg.inv(rest[bone.name]) @ rest[bone.parent.name]
            basis[bone.name] = rel @ np.linalg.inv(animated[bone.parent.name]) @ pose
    write_action(arm, "AP_preview", basis, frames)
    _preview_info.clear()
    _preview_info.update(motion=motion_key, moves=moves)
    scene.render.fps = int(round(fps))
    scene.frame_start, scene.frame_end = 1, frames
    scene.frame_set(1)
    return frames


def preview_running(arm):
    action = arm.animation_data.action if arm is not None and arm.animation_data else None
    return action is not None and action.name == "AP_preview"


def schedule_preview_refresh(delay=0.3):
    """Simulate a playing preview again once the settings stop changing: a slider drag
    changes them many times a second, and one simulation takes up to half a second."""
    if not preview_running(skeleton()):
        return
    _refresh["due"] = time.monotonic() + delay
    if not bpy.app.timers.is_registered(_refresh_when_due):
        bpy.app.timers.register(_refresh_when_due, first_interval=delay)


def _refresh_when_due():
    wait = _refresh["due"] - time.monotonic()
    if wait > 0.01:
        return wait  # still changing
    refresh_preview()
    return None


def refresh_preview(scene=None):
    """Simulate the playing preview again with the current settings and keep playing from
    the same frame. A motion that cannot be simulated keeps the last good preview."""
    scene = scene or getattr(bpy.context, "scene", None) or bpy.data.scenes[0]
    arm = skeleton()
    key = scene.ap_motion
    if not preview_running(arm) or (key not in TEST_MOTIONS and key not in _motions):
        return False
    frame = scene.frame_current
    try:
        frames = bake_preview(arm, scene, key)
    except (ValueError, np.linalg.LinAlgError):
        return False
    scene.frame_set(min(frame, frames))
    wm = getattr(bpy.context, "window_manager", None)
    for window in wm.windows if wm else ():
        for area in window.screen.areas:
            area.tag_redraw()
    return True


def preview_motion_text(part):
    """How far the part moved in the playing preview, e.g. 'In Run: moves up to 0.9 mm'."""
    moves = _preview_info.get("moves", {})
    if part not in moves:
        return None
    key = _preview_info["motion"]
    name = TEST_MOTIONS[key][0] if key in TEST_MOTIONS else key
    mm = moves[part] * 1000.0
    amount = f"{mm:.1f}" if mm < 10 else f"{mm:.0f}"
    return f"In {name}: moves up to {amount} mm"


def _preview_settings_update(self, context):
    schedule_preview_refresh()


def _channelbag(action, arm):
    if hasattr(action, "layers"):  # Blender 4.4+ layered actions
        slot = action.slots.new(id_type="OBJECT", name=arm.name)
        layer = action.layers.new("Layer")
        strip = layer.strips.new(type="KEYFRAME")
        return strip.channelbag(slot, ensure=True), slot
    return action, None


def write_action(arm, name, basis, frames):
    old = bpy.data.actions.get(name)
    if old:
        bpy.data.actions.remove(old)
    action = bpy.data.actions.new(name)
    bag, slot = _channelbag(action, arm)
    xs = np.arange(1, frames + 1, dtype=np.float64)
    for bone_name_, mats in basis.items():
        pb = arm.pose.bones.get(bone_name_)
        if pb is None:
            continue
        pb.rotation_mode = "QUATERNION"
        locs, quats, scales = [], [], []
        prev = None
        for m in mats:
            loc, rot, sca = Matrix(m.tolist()).decompose()
            q = np.array([rot.w, rot.x, rot.y, rot.z])
            if prev is not None and q.dot(prev) < 0:
                q = -q
            prev = q
            locs.append(loc)
            quats.append(q)
            scales.append(sca)
        channels = (
            ("location", np.array(locs)),
            ("rotation_quaternion", np.array(quats)),
            ("scale", np.array(scales)),
        )
        for prop, values in channels:
            path = f'pose.bones["{bone_name_}"].{prop}'
            for i in range(values.shape[1]):
                fc = bag.fcurves.new(path, index=i)
                fc.keyframe_points.add(frames)
                co = np.empty(frames * 2)
                co[0::2], co[1::2] = xs, values[:, i]
                fc.keyframe_points.foreach_set("co", co)
                fc.keyframe_points.foreach_set("interpolation", [1] * frames)  # LINEAR
                fc.update()
    arm.animation_data_create()
    arm.animation_data.action = action
    if slot is not None:
        arm.animation_data.action_slot = slot


def stop_preview(arm):
    if arm is None:
        _preview_info.clear()
        return
    if arm.animation_data and arm.animation_data.action:
        if arm.animation_data.action.name != "AP_preview":
            return
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    action = bpy.data.actions.get("AP_preview")
    if action:
        bpy.data.actions.remove(action)
    _preview_info.clear()


def load_motions(directory):
    _motions.clear()
    _motion_items.clear()
    for path in sorted(glob.glob(os.path.join(directory, "**", "*.npz"), recursive=True)):
        data = np.load(path)
        if "world" not in data:
            continue
        key = os.path.splitext(os.path.basename(path))[0]
        _motions[key] = {k: data[k] for k in ("names", "rest_world", "world", "fps")}
    return len(_motions)


GAME_FIRST = ("Walk", "SlowWalk_Loop", "Run", "FastRun", "RunStart", "Idle", "Jump")


def autoload_motions(reload=False):
    """Load the game motions from the panel's motion folder (exported with `apmod motions`)."""
    scene = bpy.context.scene
    if scene is None or not bpy.data.filepath or (_motions and not reload):
        return len(_motions)
    folder = bpy.path.abspath(scene.ap_motion_dir)
    if not os.path.isdir(folder):
        _motions.clear()
        return 0
    return load_motions(folder)


@bpy.app.handlers.persistent
def _on_file_loaded(_dummy=None):
    global _capabilities
    for cache in (_cache, _phys, _shared_cache, _grid_cache, _links_cache, _wall_cache):
        cache.clear()
    _capabilities = None
    stop_preview(skeleton())
    autoload_motions(reload=True)
    scene = bpy.context.scene
    if getattr(scene, "ap_chest_size", 1.0) > CHEST_MAX + 1e-6:
        scene.ap_chest_large = True


def _autoload_soon():
    autoload_motions()
    return None  # once


def _motion_enum(self, context):
    _motion_items.clear()
    ranked = sorted(_motions, key=lambda k: (GAME_FIRST.index(k) if k in GAME_FIRST else 99, k))
    for key in ranked:
        _motion_items.append((key, f"Game: {key}", f"The game's own {key} animation"))
    for key, (label, desc) in TEST_MOTIONS.items():
        _motion_items.append((key, label, desc))
    return _motion_items


# =========================================================================== export
def to_game(points):
    """Blender world (Z up, front -Y) -> game mesh space (Unity: Y up, left-handed)."""
    points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    return np.stack([-points[:, 0], points[:, 2], -points[:, 1]], axis=1).astype(np.float32)


def remember_meshes(scene):
    """Every game mesh this scene has had (so a deleted one can still be removed)."""
    known = {(e["part"], e["mesh"]): e for e in json.loads(scene.get(MESH_REGISTRY, "[]"))}
    for obj in game_meshes():
        known[(obj["ap_part"], obj["ap_mesh_name"])] = {
            "part": obj["ap_part"],
            "mesh": obj["ap_mesh_name"],
            "mesh_cab": obj.get("ap_mesh_cab"),
            "mesh_path_id": str(obj.get("ap_mesh_path_id")),
            "vertex_count": int(obj.get("ap_vertex_count", 0)),
        }
    scene[MESH_REGISTRY] = json.dumps(list(known.values()))
    return list(known.values())


def export_mod(name, out_root):
    scene = bpy.context.scene
    arm = skeleton()
    migrate_zones()
    masks = [
        m
        for o in game_meshes()
        for m in o.modifiers
        if m.name in (SKIRT_MODIFIER, PIECES_MODIFIER) and m.show_viewport
    ]
    for m in masks:  # hidden skirt or pieces: export the real vertices
        m.show_viewport = False
    old_pose = arm.data.pose_position
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    final = os.path.join(out_root, name)
    out = final + ".saving"  # written here first; the old edit stays whole until the end
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(out)
    edits, parts = [], set()
    known = remember_meshes(scene)
    present = {(o["ap_part"], o["ap_mesh_name"]) for o in game_meshes()}
    for entry in known:  # game meshes deleted in Blender: remove them in the game too
        if (entry["part"], entry["mesh"]) not in present:
            parts.add(entry["part"])
            edits.append({**entry, "action": "remove"})
    zone_groups = [
        (zone, side, bone_name(zone, side))
        for zone, (_, sides, _) in ZONES.items()
        if getattr(scene, f"ap_jz_{zone}")
        for side in sides
        if zone_bones(arm, bone_name(zone, side))
    ]
    try:
        for obj in game_meshes():
            parts.add(obj["ap_part"])
            entry = {
                "part": obj["ap_part"],
                "mesh": obj["ap_mesh_name"],
                "mesh_cab": obj.get("ap_mesh_cab"),
                "mesh_path_id": str(obj.get("ap_mesh_path_id")),
                "vertex_count": int(obj.get("ap_vertex_count", 0)),
            }
            if not obj.ap_keep:
                edits.append({**entry, "action": "remove"})
                continue
            pieces = mesh_pieces(obj) if obj.data.shape_keys else {}
            gone = [f for f in removed_pieces(obj) if f in pieces]
            if gone:
                edits.append(
                    {
                        **entry,
                        "action": "remove_pieces",
                        "bones": sorted({b for f in gone for b in pieces[f][1]}),
                        "labels": sorted(pieces[f][0] for f in gone),
                    }
                )
            if ORIG_ATTR not in obj.data.attributes:
                continue
            m = np.array(obj.matrix_world)
            orig = np.empty(len(obj.data.vertices) * 3)
            obj.data.attributes[ORIG_ATTR].data.foreach_get("vector", orig)
            orig = orig.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            evaluated = obj.evaluated_get(depsgraph)
            new = np.empty(len(evaluated.data.vertices) * 3)
            evaluated.data.vertices.foreach_get("co", new)
            new = new.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]
            changed = np.linalg.norm(new - orig, axis=1) > 1e-6
            if changed.any():
                fname = f"{obj['ap_mesh_name']}.npz"
                np.savez_compressed(
                    os.path.join(out, fname), orig=to_game(orig[changed]), new=to_game(new[changed])
                )
                edits.append(
                    {**entry, "action": "shape", "file": fname, "changed": int(changed.sum())}
                )
            columns, names = [], []
            for _, _, group in zone_groups:
                z = read_attr(obj, f"apjw_{group}")
                if z is not None:
                    columns.append(z)
                    names.append(group)
            weights = np.stack(columns, axis=1) if columns else np.zeros((0, 0))
            used = weights.max(axis=1) > 0 if columns else np.zeros(0, dtype=bool)
            if used.any():
                fname = f"{obj['ap_mesh_name']}_jiggle.npz"
                np.savez_compressed(
                    os.path.join(out, fname),
                    orig=to_game(orig[used]),
                    weights=weights[used],
                    groups=np.array(names),
                )
                edits.append({**entry, "action": "skin", "file": fname, "changed": int(used.sum())})
    finally:
        arm.data.pose_position = old_pose
        for m in masks:
            m.show_viewport = True
    jiggle = []
    for zone, side, group in zone_groups:
        for bone in zone_bones(arm, group):
            head = arm.matrix_world @ bone.head_local
            jiggle.append(
                {
                    "zone": zone,
                    "side": side,
                    "group": group,
                    "bone": bone.name,
                    "parent": bone.parent.name,
                    "head": to_game(np.array(head))[0].tolist(),
                    "amount": getattr(scene, f"ap_ja_{zone}"),
                }
            )
    capabilities = model_capabilities()
    physics = {}
    chest = {k: getattr(scene, f"ap_phys_chest_{k}") for k in CHEST_KEYS}
    if capabilities["native_chest"] and any(
        abs(v - GAME_CHEST[k]) > 1e-6 for k, v in chest.items()
    ):
        physics["chest"] = game_physics(scene, "chest", CHEST_KEYS)
    for zone in ZONES:
        if any(z == zone for z, _, _ in zone_groups):
            physics[zone] = game_physics(scene, zone)
            physics[zone]["limitAxis"] = getattr(scene, f"ap_phys_{zone}_axis").lower()
    manifest = {
        "format": 4,
        "name": name,
        "created": datetime.datetime.now().isoformat(timespec="seconds"),
        "source_blend": bpy.data.filepath,
        "parts": sorted(parts),
        # meshes still in the scene per part: the builder removes the others (deleted here)
        "present_meshes": {
            part: sorted(o["ap_mesh_name"] for o in game_meshes() if o["ap_part"] == part)
            for part in sorted(parts)
        },
        "sliders": {k: getattr(scene, f"ap_{k}") for k in SLIDERS},
        "edits": edits,
        "jiggle": jiggle,
        "physics": physics,
    }
    if capabilities["skirt_length"] and abs(scene.ap_skirt_length - 1.0) > 1e-6:
        manifest["skirt_length"] = scene.ap_skirt_length
        # the builder scales the game's skirt bones exactly as the preview did
        manifest["skirt_factors"] = skirt_factors(skeleton(), scene.ap_skirt_length)
    for keyword in ("skirt", "tail"):
        if capabilities[keyword] and getattr(scene, f"ap_remove_{keyword}"):
            manifest[f"remove_{keyword}"] = True
        elif capabilities[keyword] and getattr(scene, f"ap_keep_{keyword}"):
            manifest[f"keep_{keyword}"] = True  # the launcher's switch leaves it on
    with open(os.path.join(out, "mod.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    old = final + ".old"
    if os.path.isdir(old):
        shutil.rmtree(old)
    if os.path.isdir(final):
        os.replace(final, old)
    os.replace(out, final)
    shutil.rmtree(old, ignore_errors=True)
    return final, manifest


# =========================================================================== presets
def preset_folder(scene):
    """Where presets live: the panel's folder, else <workspace>/presets next to the
    character library, else a presets folder beside this .blend."""
    if scene.ap_preset_dir:
        return bpy.path.abspath(scene.ap_preset_dir)
    here = bpy.path.abspath("//") or os.getcwd()
    parts = os.path.normpath(here).split(os.sep)
    if "workspace" in parts:
        return os.sep.join(parts[: parts.index("workspace") + 1] + ["presets"])
    return os.path.join(here, "presets")


def preset_data(scene):
    """Everything a preset carries: shape sliders, jiggle zones, physics per part."""
    return {
        "format": 1,
        "sliders": {k: getattr(scene, f"ap_{k}") for k in SLIDERS},
        "zones": {
            z: {"on": getattr(scene, f"ap_jz_{z}"), "amount": getattr(scene, f"ap_ja_{z}")}
            for z in ZONES
        },
        "physics": {
            p: {
                **{k: getattr(scene, f"ap_phys_{p}_{k}") for k in PHYSICS},
                "axis": getattr(scene, f"ap_phys_{p}_axis"),
            }
            for p in PHYSICS_PARTS
        },
    }


def apply_preset_data(scene, data):
    """Set every value of a preset on this character and rebuild shape and zones."""
    sliders = dict(data.get("sliders", {}))
    for old, new in RENAMED.items():  # older Tightness is 1 - Softness
        if old in sliders and new not in sliders:
            sliders[new] = 1.0 - sliders.pop(old)
    if sliders.get("chest_size", 1.0) > CHEST_MAX + 1e-6:
        scene.ap_chest_large = True  # a preset made with Larger sizes
    for key, value in sliders.items():
        if key in SLIDERS:
            setattr(scene, f"ap_{key}", value)
    for part, values in data.get("physics", {}).items():
        if part not in PHYSICS_PARTS:
            continue
        for key, value in values.items():
            if key == "axis" and value in LIMIT_AXES:
                setattr(scene, f"ap_phys_{part}_axis", value)
            elif key in PHYSICS:
                setattr(scene, f"ap_phys_{part}_{key}", value)
    zones = data.get("zones", {})
    for zone in ZONES:  # switch zones first, so amount changes rebuild only active ones
        want = bool(zones.get(zone, {}).get("on", False))
        if not want and getattr(scene, f"ap_jz_{zone}"):
            remove_zone(zone)
            setattr(scene, f"ap_jz_{zone}", False)
    for zone in ZONES:
        cfg = zones.get(zone, {})
        if "amount" in cfg:
            setattr(scene, f"ap_ja_{zone}", cfg["amount"])
        if cfg.get("on"):
            setattr(scene, f"ap_jz_{zone}", True)
            apply_zone(zone)
    recompute()
    schedule_preview_refresh()


def settings_changes(before, after, tolerance=1e-6):
    """The values that differ between two preset_data snapshots, as a partial preset
    (only changed sliders, zone settings and physics values)."""

    def differs(a, b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) > tolerance
        return a != b

    out = {}
    sliders = {
        k: v
        for k, v in after.get("sliders", {}).items()
        if k not in before.get("sliders", {}) or differs(before["sliders"][k], v)
    }
    if sliders:
        out["sliders"] = sliders
    for section in ("zones", "physics"):
        changed = {}
        for name, values in after.get(section, {}).items():
            old = before.get(section, {}).get(name, {})
            diff = {k: v for k, v in values.items() if k not in old or differs(old[k], v)}
            if diff:
                changed[name] = diff
        if changed:
            out[section] = changed
    return out


def apply_changes(scene, changes):
    """Set only the values a partial preset names (settings_changes) and rebuild shape and
    the zones they touch; every other setting of this character keeps its value."""
    sliders = dict(changes.get("sliders", {}))
    for old, new in RENAMED.items():
        if old in sliders and new not in sliders:
            sliders[new] = 1.0 - sliders.pop(old)
    if sliders.get("chest_size", 1.0) > CHEST_MAX + 1e-6:
        scene.ap_chest_large = True
    for key, value in sliders.items():
        if key in SLIDERS:
            setattr(scene, f"ap_{key}", value)
    touched = set()
    for part, values in changes.get("physics", {}).items():
        if part not in PHYSICS_PARTS:
            continue
        for key, value in values.items():
            if key == "axis" and value in LIMIT_AXES:
                setattr(scene, f"ap_phys_{part}_axis", value)
            elif key in PHYSICS:
                setattr(scene, f"ap_phys_{part}_{key}", value)
        touched.add(part)  # e.g. Impact reach moves a zone's jiggle bones
    for zone, cfg in changes.get("zones", {}).items():
        if zone not in ZONES:
            continue
        if "on" in cfg and not cfg["on"] and getattr(scene, f"ap_jz_{zone}"):
            remove_zone(zone)
            setattr(scene, f"ap_jz_{zone}", False)
        if "amount" in cfg:
            setattr(scene, f"ap_ja_{zone}", cfg["amount"])
        if cfg.get("on"):
            setattr(scene, f"ap_jz_{zone}", True)
        touched.add(zone)
    for zone in ZONES:
        if zone in touched and getattr(scene, f"ap_jz_{zone}"):
            apply_zone(zone)
    recompute()
    schedule_preview_refresh()


def save_preset(scene, name):
    folder = preset_folder(scene)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{bpy.path.clean_name(name)}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(preset_data(scene), fh, indent=2)
    return path


def load_preset(scene, path):
    with open(path, encoding="utf-8") as fh:
        apply_preset_data(scene, json.load(fh))


_preset_items: list = []


def _preset_enum(self, context):
    _preset_items.clear()
    folder = preset_folder(context.scene) if context and context.scene else ""
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        name = os.path.splitext(os.path.basename(path))[0]
        _preset_items.append((path, name, path))
    if not _preset_items:
        _preset_items.append(("", "(no presets yet)", "Save one first"))
    return _preset_items


# =========================================================================== operators
class AP_OT_preset_save(bpy.types.Operator):
    bl_idname = "ap.preset_save"
    bl_label = "Save preset"
    bl_description = "Save the body sliders, skirt length, jiggle zones and physics as a preset"

    def execute(self, context):
        name = context.scene.ap_preset_name.strip()
        if not name:
            self.report({"ERROR"}, "Type a preset name first")
            return {"CANCELLED"}
        path = save_preset(context.scene, name)
        self.report({"INFO"}, f"Saved preset {path}")
        return {"FINISHED"}


class AP_OT_preset_apply(bpy.types.Operator):
    bl_idname = "ap.preset_apply"
    bl_label = "Apply preset"
    bl_description = "Set this character to the chosen preset (shape, skirt, jiggle, physics)"

    def execute(self, context):
        scene = context.scene
        path = scene.ap_preset
        if not path or not os.path.exists(path):
            self.report({"ERROR"}, "Choose a preset first")
            return {"CANCELLED"}
        if not scene.ap_ready:
            bpy.ops.ap.setup_shaping()
        migrate_zones()
        load_preset(scene, path)
        self.report({"INFO"}, f"Applied preset {os.path.basename(path)}")
        return {"FINISHED"}


class AP_OT_setup(bpy.types.Operator):
    bl_idname = "ap.setup_shaping"
    bl_label = "Start shaping"
    bl_description = "Prepare the character for the body sliders"

    def execute(self, context):
        global _capabilities
        if skeleton() is None or not shaped_meshes():
            self.report({"ERROR"}, "Open an exported character first")
            return {"CANCELLED"}
        for obj in list(bpy.data.objects):  # remove bubbles from version 0.1
            if "ap_region" in obj:
                bpy.data.objects.remove(obj, do_unlink=True)
        for obj in shaped_meshes():
            ensure_keys(obj)
        _cache.clear()
        _capabilities = None
        remember_meshes(context.scene)
        migrate_zones()
        context.scene.ap_ready = True
        recompute()
        if not model_capabilities()["native_chest"] and context.scene.ap_phys_part == "chest":
            context.scene.ap_phys_part = "butt"
        return {"FINISHED"}


def draw_slider(layout, scene, key):
    """One shape slider; chest Size gets the Larger toggle beside it (with it on, the
    slider goes beyond 2.2)."""
    if key != "chest_size":
        layout.prop(scene, f"ap_{key}", text=SLIDERS[key][0], slider=True)
        return
    row = layout.row(align=True)
    prop = "ap_chest_size_large" if scene.ap_chest_large else "ap_chest_size"
    row.prop(scene, prop, text=SLIDERS[key][0], slider=True)
    row.prop(scene, "ap_chest_large", text="Larger", toggle=True)


class AP_OT_reset(bpy.types.Operator):
    bl_idname = "ap.reset_sliders"
    bl_label = "Reset shape"
    bl_description = "Set every shape slider back to the original body"

    def execute(self, context):
        for key, spec in SLIDERS.items():
            setattr(context.scene, f"ap_{key}", spec[1])
        context.scene.ap_chest_large = False
        recompute()
        return {"FINISHED"}


def reset_group(scene, group):
    """Every slider of one section (Chest, Butt, Belly, Body, Clothes) back to the original
    body; the chest's Larger range too."""
    for key, spec in SLIDERS.items():
        if spec[4] == group:
            setattr(scene, f"ap_{key}", spec[1])
    if group == "Chest":
        scene.ap_chest_large = False


class AP_OT_reset_group(bpy.types.Operator):
    bl_idname = "ap.reset_group"
    bl_label = "Reset section"
    bl_description = "Set this section's sliders back to the original body"

    group: bpy.props.StringProperty()

    @classmethod
    def description(cls, context, properties):
        return f"Set the {properties.group} sliders back to the original body"

    def execute(self, context):
        if self.group not in GROUPS:
            return {"CANCELLED"}
        reset_group(context.scene, self.group)
        recompute()
        return {"FINISHED"}


class AP_OT_jiggle_toggle(bpy.types.Operator):
    bl_idname = "ap.jiggle_toggle"
    bl_label = "Toggle jiggle zone"
    bl_description = "Add or remove a jiggle bone (with automatic weights) for this zone"
    zone: bpy.props.StringProperty()

    def execute(self, context):
        scene = context.scene
        remember_meshes(scene)
        migrate_zones()
        prop = f"ap_jz_{self.zone}"
        if getattr(scene, prop):
            remove_zone(self.zone)
            setattr(scene, prop, False)
            self.report({"INFO"}, f"Removed {ZONES[self.zone][0]} jiggle")
        else:
            setattr(scene, prop, True)
            count = apply_zone(self.zone)
            self.report({"INFO"}, f"{ZONES[self.zone][0]} jiggle: {count} vertices weighted")
        schedule_preview_refresh()
        return {"FINISHED"}


class AP_OT_piece_toggle(bpy.types.Operator):
    bl_idname = "ap.piece_toggle"
    bl_label = "Keep or remove this piece"
    bl_description = (
        "Keep or remove this piece of the mesh in the game; the rest of the mesh stays (for "
        "example a cloak without the ears in the same mesh)"
    )
    mesh: bpy.props.StringProperty()
    piece: bpy.props.StringProperty()

    def execute(self, context):
        obj = bpy.data.objects.get(self.mesh)
        if obj is None:
            return {"CANCELLED"}
        removed = removed_pieces(obj)
        if self.piece in removed:
            removed.remove(self.piece)
        else:
            removed.append(self.piece)
        obj["ap_removed_pieces"] = json.dumps(sorted(removed))
        apply_piece_mask(obj)
        return {"FINISHED"}


class AP_OT_physics_default(bpy.types.Operator):
    bl_idname = "ap.physics_default"
    bl_label = "Default"
    bl_description = "Default settings for this part (for the chest: the game's own)"

    def execute(self, context):
        part = context.scene.ap_phys_part
        for key, value in PART_DEFAULTS[part].items():
            setattr(context.scene, f"ap_phys_{part}_{key}", value)
        setattr(context.scene, f"ap_phys_{part}_axis", PART_AXIS[part])
        return {"FINISHED"}


class AP_OT_physics_strong(bpy.types.Operator):
    bl_idname = "ap.physics_strong"
    bl_label = "Strong test"
    bl_description = "Very visible jiggle for this part, to check in the game that it moves"

    def execute(self, context):
        part = context.scene.ap_phys_part
        for key, value in STRONG_TEST.items():
            setattr(context.scene, f"ap_phys_{part}_{key}", value)
        return {"FINISHED"}


class AP_OT_load_motions(bpy.types.Operator):
    bl_idname = "ap.load_motions"
    bl_label = "Load game motions"
    bl_description = "Load motion files exported with `apmod motions` (folder of .npz files)"

    def execute(self, context):
        folder = bpy.path.abspath(context.scene.ap_motion_dir)
        count = load_motions(folder)
        self.report({"INFO"}, f"Loaded {count} motions from {folder}")
        return {"FINISHED"}


class AP_OT_preview(bpy.types.Operator):
    bl_idname = "ap.preview_motion"
    bl_label = "Preview"
    bl_description = "Simulate the jiggle on the chosen motion and play it"

    def execute(self, context):
        scene = context.scene
        autoload_motions()
        migrate_zones()
        key = scene.ap_motion
        if key not in TEST_MOTIONS and key not in _motions:
            self.report({"ERROR"}, "Load game motions first")
            return {"CANCELLED"}
        arm = skeleton()
        try:
            frames = bake_preview(arm, scene, key)
        except (ValueError, np.linalg.LinAlgError) as exc:
            stop_preview(arm)
            self.report({"ERROR"}, f"Motion cannot be previewed safely: {exc}")
            return {"CANCELLED"}
        if not bpy.app.background and context.screen and not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        self.report({"INFO"}, f"Previewing {frames} frames")
        return {"FINISHED"}


class AP_OT_stop(bpy.types.Operator):
    bl_idname = "ap.stop_preview"
    bl_label = "Stop"
    bl_description = "Stop the preview and return to the rest pose"

    def execute(self, context):
        if not bpy.app.background and context.screen and context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        stop_preview(skeleton())
        context.scene.frame_set(1)
        return {"FINISHED"}


class AP_OT_export(bpy.types.Operator):
    bl_idname = "ap.export_mod"
    bl_label = "Export mod"
    bl_description = "Write shape changes, removed parts and jiggle zones as a mod folder"

    def execute(self, context):
        scene = context.scene
        root = bpy.path.abspath(scene.ap_mod_dir)
        name = bpy.path.clean_name(scene.ap_mod_name) or "my_mod"
        out, manifest = export_mod(name, root)
        counts = {a: sum(e["action"] == a for e in manifest["edits"]) for a in ("shape", "remove")}
        self.report(
            {"INFO"},
            f"Exported {counts['shape']} reshaped, {counts['remove']} removed meshes and "
            f"{len(manifest['jiggle'])} jiggle bones to {out}",
        )
        return {"FINISHED"}


class AP_PT_panel(bpy.types.Panel):
    bl_label = "AP Mod Tools"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AP Mod"

    def draw(self, context):
        scene = context.scene
        layout = self.layout
        if not game_meshes():
            layout.label(text="Open an exported character .blend")
            return
        if not scene.ap_ready:
            layout.operator("ap.setup_shaping", icon="PLAY")
            return
        capabilities = model_capabilities()
        box = layout.box()
        box.label(text="Presets", icon="PRESET")
        row = box.row(align=True)
        row.prop(scene, "ap_preset", text="")
        row.operator("ap.preset_apply", text="Apply", icon="CHECKMARK")
        row = box.row(align=True)
        row.prop(scene, "ap_preset_name", text="")
        row.operator("ap.preset_save", text="Save", icon="FILE_TICK")
        for group in GROUPS:
            box = layout.box()
            header = box.row()
            header.label(text=group, icon="MOD_SMOOTH")
            header.operator("ap.reset_group", text="", icon="LOOP_BACK", emboss=False).group = group
            if group == "Chest" and not capabilities["chest_shape"]:
                box.label(text="Chest shaping is unavailable for this outfit", icon="INFO")
                continue
            for key, spec in SLIDERS.items():
                if spec[4] == group and slider_shown(key, capabilities):
                    draw_slider(box, scene, key)
            if group == "Clothes":
                if capabilities["skirt"]:
                    box.prop(scene, "ap_hide_skirt", text="Hide skirt (Blender only)")
                    box.prop(scene, "ap_remove_skirt", text="Remove skirt in game")
                    if not scene.ap_remove_skirt:
                        box.prop(scene, "ap_keep_skirt", text=KEEP_TEXT["skirt"])
                else:
                    box.label(text="This outfit has no skirt controls", icon="INFO")
                if capabilities["tail"]:
                    box.prop(scene, "ap_remove_tail", text="Remove tail in game")
                    if not scene.ap_remove_tail:
                        box.prop(scene, "ap_keep_tail", text=KEEP_TEXT["tail"])
                if not capabilities["clothes"]:
                    box.label(text="No removable skirt or tail was found", icon="INFO")
        layout.operator("ap.reset_sliders", icon="LOOP_BACK")

        box = layout.box()
        box.label(text="Jiggle zones", icon="FORCE_HARMONIC")
        if capabilities["native_chest"]:
            box.label(text="Chest physics: built into the game", icon="CHECKMARK")
        else:
            box.label(text="This outfit has no native chest physics", icon="INFO")
        for zone, (label, _, _) in ZONES.items():
            on = getattr(scene, f"ap_jz_{zone}")
            row = box.row(align=True)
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
        sub = box.box()
        sub.label(text="Physics (each part has its own)")
        sub.row().prop(scene, "ap_phys_part", expand=True)
        part = scene.ap_phys_part
        supported_physics = part != "chest" or capabilities["native_chest"]
        controls = sub.column()
        controls.enabled = supported_physics
        for key, spec in PHYSICS.items():
            if part == "chest" and key in ("limit", "reach"):
                continue
            if key == "bounce" and part != "thighs":
                continue
            if key == "limit":
                controls.prop(scene, f"ap_phys_{part}_axis", text="Limit")
                controls.prop(scene, f"ap_phys_{part}_limit", text="Allowed", slider=True)
                continue
            controls.prop(scene, f"ap_phys_{part}_{key}", text=spec[0], slider=True)
        if part == "chest" and not supported_physics:
            sub.label(text="Chest physics is unavailable on this rig", icon="INFO")
        elif part == "chest":
            sub.label(text="Chest settings also move the ears", icon="INFO")
        elif not getattr(scene, f"ap_jz_{part}"):
            sub.label(text=f"{part.capitalize()} jiggle is off", icon="INFO")
        elif part == "bust":
            sub.label(text="Adds to the game's own chest physics", icon="INFO")
        if supported_physics:
            feel = spring_feel(
                getattr(scene, f"ap_phys_{part}_spring"),
                getattr(scene, f"ap_phys_{part}_damping"),
            )
            sub.label(text=feel, icon="FORCE_HARMONIC")
            moved = preview_motion_text(part)
            if moved:
                sub.label(text=moved, icon="PLAY")
        row = sub.row(align=True)
        row.enabled = supported_physics
        row.operator("ap.physics_default", icon="LOOP_BACK")
        row.operator("ap.physics_strong", icon="FORCE_HARMONIC")

        box = layout.box()
        box.label(text="Motion preview", icon="PLAY")
        row = box.row(align=True)
        row.prop(scene, "ap_motion_dir", text="")
        row.operator("ap.load_motions", text="Load", icon="IMPORT")
        if not _motions:
            box.label(text="No game motions loaded: run `apmod motions <id>`", icon="INFO")
        box.prop(scene, "ap_motion", text="")
        box.prop(scene, "ap_preview_speed", slider=True)
        row = box.row(align=True)
        row.operator("ap.preview_motion", icon="PLAY")
        row.operator("ap.stop_preview", icon="PAUSE")

        box = layout.box()
        box.label(text="Parts (untick to remove)", icon="OUTLINER_OB_MESH")
        draw_parts(box)
        box = layout.box()
        box.label(text="Export", icon="EXPORT")
        box.prop(scene, "ap_mod_name", text="Name")
        box.prop(scene, "ap_mod_dir", text="Folder")
        box.operator("ap.export_mod", icon="CHECKMARK")


CLASSES = (
    AP_OT_preset_save,
    AP_OT_preset_apply,
    AP_OT_setup,
    AP_OT_reset,
    AP_OT_reset_group,
    AP_OT_jiggle_toggle,
    AP_OT_piece_toggle,
    AP_OT_physics_default,
    AP_OT_physics_strong,
    AP_OT_load_motions,
    AP_OT_preview,
    AP_OT_stop,
    AP_OT_export,
    AP_PT_panel,
)


def register():
    S = bpy.types.Scene
    for key, (label, default, lo, hi, _, desc) in SLIDERS.items():
        hard_lo, hard_hi = LIMITS.get(key, (lo, hi))
        setattr(
            S,
            f"ap_{key}",
            bpy.props.FloatProperty(
                name=label,
                description=desc,
                default=default,
                min=hard_lo,
                max=hard_hi,
                soft_min=lo,
                soft_max=hi,
                update=_chest_size_update if key == "chest_size" else _slider_update,
            ),
        )
    S.ap_chest_large = bpy.props.BoolProperty(
        name="Larger sizes",
        description="Chest sizes above 2.2: the slider then goes up to 4 (type up to 6)",
        default=False,
        update=_chest_large_update,
    )
    S.ap_chest_size_large = bpy.props.FloatProperty(  # the same value, a longer slider
        name="Size",
        description="Breast volume. 1: the game's size. Type a value for more than 4",
        min=LIMITS["chest_size"][0],
        max=LIMITS["chest_size"][1],
        soft_min=SLIDERS["chest_size"][2],
        soft_max=4.0,
        get=_get_chest_size,
        set=_set_chest_size,
    )
    for zone, (label, _, _) in ZONES.items():
        setattr(S, f"ap_jz_{zone}", bpy.props.BoolProperty(default=False))
        setattr(
            S,
            f"ap_ja_{zone}",
            bpy.props.FloatProperty(
                name=f"{label} amount",
                description="How much of the flesh follows the jiggle bone",
                default=0.7,
                min=0.1,
                max=1.0,
                update=_amount_update,
            ),
        )
    for part in PHYSICS_PARTS:
        for key, (label, lo, hi, _, desc) in PHYSICS.items():
            moves_bones = key in ("reach", "bounce")
            setattr(
                S,
                f"ap_phys_{part}_{key}",
                bpy.props.FloatProperty(
                    name=label,
                    description=desc,
                    default=PART_DEFAULTS[part][key],
                    min=lo,
                    max=hi,
                    update=_reach_update if moves_bones else _preview_settings_update,
                ),
            )
    axes = [(key, label, desc) for key, (_, label, desc) in LIMIT_AXES.items()]
    for part in PHYSICS_PARTS:
        setattr(
            S,
            f"ap_phys_{part}_axis",
            bpy.props.EnumProperty(
                name="Limit", items=axes, default=PART_AXIS[part], update=_preview_settings_update
            ),
        )
    S.ap_preset = bpy.props.EnumProperty(name="Preset", items=_preset_enum)
    S.ap_preset_name = bpy.props.StringProperty(name="Preset name", default="my_preset")
    S.ap_preset_dir = bpy.props.StringProperty(
        name="Preset folder",
        description="Empty: <workspace>/presets next to the character library",
        default="",
        subtype="DIR_PATH",
    )
    S.ap_remove_skirt = bpy.props.BoolProperty(
        name="Remove skirt in game",
        description="Take the skirt off this outfit in the game (decorative skirts)",
        default=False,
        update=_hide_skirt_update,
    )
    S.ap_remove_tail = bpy.props.BoolProperty(
        name="Remove tail in game",
        description="Take the tail off in the game, also when it is part of the outfit mesh",
        default=False,
        update=_hide_skirt_update,
    )
    for keyword in ("skirt", "tail"):  # exceptions to the launcher's "on every edit" switches
        setattr(
            S,
            f"ap_keep_{keyword}",
            bpy.props.BoolProperty(
                name=f"Keep {keyword}",
                description=(
                    f"Keep this {keyword} in the game also when the launcher's "
                    f"\"Remove {keyword}s on every edit\" is on"
                ),
                default=False,
            ),
        )
    S.ap_hide_skirt = bpy.props.BoolProperty(
        name="Hide skirt",
        description="Hide the skirt in Blender to see the body move (not exported)",
        default=False,
        update=_hide_skirt_update,
    )
    S.ap_phys_part = bpy.props.EnumProperty(
        name="Part",
        items=[(p, p.capitalize(), f"Physics settings for the {p}") for p in PHYSICS_PARTS],
    )
    S.ap_preview_speed = bpy.props.FloatProperty(
        name="Speed",
        description="Preview playback speed. The physics is computed at game speed and shown "
        "in slow motion",
        default=1.0,
        min=0.1,
        max=1.0,
        update=_preview_settings_update,
    )
    S.ap_ready = bpy.props.BoolProperty(default=False)
    S.ap_mod_name = bpy.props.StringProperty(default="my_mod")
    S.ap_mod_dir = bpy.props.StringProperty(default="//../mods", subtype="DIR_PATH")
    S.ap_motion_dir = bpy.props.StringProperty(default="//motions", subtype="DIR_PATH")
    S.ap_motion = bpy.props.EnumProperty(
        name="Motion", items=_motion_enum, update=_preview_settings_update
    )
    bpy.types.Object.ap_keep = bpy.props.BoolProperty(default=True, update=_keep_update)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.app.handlers.load_post.append(_on_file_loaded)
    bpy.app.timers.register(_autoload_soon, first_interval=0.5)  # file already open


def unregister():
    if _on_file_loaded in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_file_loaded)
    if bpy.app.timers.is_registered(_refresh_when_due):
        bpy.app.timers.unregister(_refresh_when_due)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    S = bpy.types.Scene
    for key in SLIDERS:
        delattr(S, f"ap_{key}")
    delattr(S, "ap_chest_size_large")
    delattr(S, "ap_chest_large")
    for zone in ZONES:
        delattr(S, f"ap_jz_{zone}")
        delattr(S, f"ap_ja_{zone}")
    for part in PHYSICS_PARTS:
        for key in PHYSICS:
            delattr(S, f"ap_phys_{part}_{key}")
        delattr(S, f"ap_phys_{part}_axis")
    delattr(S, "ap_hide_skirt")
    delattr(S, "ap_remove_skirt")
    delattr(S, "ap_remove_tail")
    delattr(S, "ap_keep_skirt")
    delattr(S, "ap_keep_tail")
    for prop in ("ap_preset", "ap_preset_name", "ap_preset_dir"):
        delattr(S, prop)
    for prop in (
        "ap_phys_part",
        "ap_preview_speed",
        "ap_ready",
        "ap_mod_name",
        "ap_mod_dir",
        "ap_motion_dir",
        "ap_motion",
    ):
        delattr(S, prop)
    del bpy.types.Object.ap_keep
