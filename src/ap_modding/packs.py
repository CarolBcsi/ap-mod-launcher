"""Packs: named sets of edits to play with, each with its own copy of every edit, and groups
inside a pack whose members get the settings of one template edit.

  workspace/mods, workspace/edits         the first pack, "My edits" (as always)
  workspace/packs/<pack>/mods, /edits     every other pack's own edits
  workspace/packs/<pack>/pack.json        its groups ("My edits": packs/My edits/pack.json)

Settings are read and changed in Blender (blender/edit_settings.py), several edits at once.
A group's first update makes every member match the template; later updates send only the
template settings that changed since the last one, so individual tweaks of a member stay
(the same as Change for all, which sends only the settings chosen)."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

WORKSPACE = Path("workspace")
PACKS = WORKSPACE / "packs"
DEFAULT = "My edits"
_NAME = re.compile(r"[^\\/:*?\"<>|\x00-\x1f]{1,40}")


@dataclass(frozen=True)
class Pack:
    name: str

    @property
    def default(self) -> bool:
        return self.name == DEFAULT

    @property
    def root(self) -> Path:
        return PACKS / self.name

    @property
    def mods(self) -> Path:
        return WORKSPACE / "mods" if self.default else self.root / "mods"

    @property
    def edits(self) -> Path:
        return WORKSPACE / "edits" if self.default else self.root / "edits"

    @property
    def file(self) -> Path:
        return self.root / "pack.json"

    def load(self) -> dict:
        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        data.setdefault("format", 1)
        data.setdefault("groups", [])
        return data

    def save(self, data: dict) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.file.with_suffix(".json.saving")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(self.file)

    def edit_names(self) -> list[str]:
        from ap_modding.selection import list_mods

        return [d.name for d in list_mods(self.mods)] if self.mods.is_dir() else []

    def blend(self, edit: str) -> Path:
        """The .blend an edit of this pack is made from: its own <edit>.blend (the editor
        keeps one per saved name), else the file its mod.json names (an edit saved under a
        new name from another edit's file may name that one)."""
        own = self.edits / f"{edit}.blend"
        if own.exists():
            return own
        try:
            mod = json.loads((self.mods / edit / "mod.json").read_text(encoding="utf-8"))
            source = Path(mod.get("source_blend", ""))
            if source.name and source.exists():
                return source
        except (OSError, ValueError):
            pass
        return own


def clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not _NAME.fullmatch(name) or name in (".", "..") or name.endswith("."):
        raise ValueError('A pack name may have up to 40 letters, no \\ / : * ? " < > |')
    return name


def list_packs() -> list[Pack]:
    others = sorted(
        (
            d.name
            for d in PACKS.glob("*")
            if d.is_dir() and d.name != DEFAULT and (d / "mods").is_dir()
        ),
        key=str.casefold,
    )
    return [Pack(DEFAULT)] + [Pack(n) for n in others]


def get(name: str | None) -> Pack:
    if not name or name == DEFAULT:
        return Pack(DEFAULT)
    pack = Pack(clean_name(name))
    if not pack.mods.is_dir():
        raise RuntimeError(f"There is no pack {name}.")
    return pack


def copy_edit(source: Pack, edit: str, target: Pack) -> None:
    """Copy one edit (its mod folder and its .blend) into another pack."""
    blend = source.blend(edit)
    target.edits.mkdir(parents=True, exist_ok=True)
    new_blend = target.edits / blend.name
    if blend.exists() and not new_blend.exists():
        shutil.copy2(blend, new_blend)
    destination = target.mods / edit
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source.mods / edit, destination)
    manifest = destination / "mod.json"
    mod = json.loads(manifest.read_text(encoding="utf-8"))
    mod["source_blend"] = str(new_blend.resolve())
    manifest.write_text(json.dumps(mod, indent=2), encoding="utf-8")


def create(name: str, copy_from: str | None = None, edits: list[str] | None = None) -> Pack:
    """A new pack, starting with copies of some edits of another pack (or empty)."""
    pack = Pack(clean_name(name))
    if pack.default or pack.root.exists():
        raise RuntimeError(f"A pack named {pack.name} exists already.")
    source = get(copy_from) if copy_from is not None else None
    pack.mods.mkdir(parents=True)
    pack.edits.mkdir(parents=True)
    for edit in edits or []:
        copy_edit(source, edit, pack)
    data = pack.load()
    if source is not None:  # groups whose template and members all came along
        copied = set(edits or [])
        data["groups"] = [
            g
            for g in source.load()["groups"]
            if g["template"] in copied and set(g["members"]) <= copied
        ]
    pack.save(data)
    return pack


def delete(name: str) -> None:
    pack = get(name)
    if pack.default:
        raise RuntimeError(f"{DEFAULT} cannot be deleted.")
    shutil.rmtree(pack.root)


# ------------------------------------------------------------------------------ groups
def save_group(pack_name: str, name: str, template: str, members: list[str]) -> dict:
    """Create or change a group (its template edit and its members). Nothing is sent to
    the members until update_group."""
    pack = get(pack_name)
    name = " ".join(name.split())
    if not name:
        raise RuntimeError("Give the group a name.")
    known = set(pack.edit_names())
    if template not in known:
        raise RuntimeError(f"The template {template} is not an edit of this pack.")
    data = pack.load()
    group = next((g for g in data["groups"] if g["name"] == name), None)
    if group is None:
        group = {"name": name}
        data["groups"].append(group)
    if group.get("template") != template:  # another template: the next update sends all
        group.pop("sent", None)
        group.pop("synced", None)
    group["template"] = template
    group["members"] = [m for m in dict.fromkeys(members) if m != template]
    group["synced"] = [m for m in group.get("synced", []) if m in group["members"]]
    pack.save(data)
    return group


def _new_edit_name(pack: Pack, base: str) -> str:
    taken = {n.casefold() for n in pack.edit_names()}
    taken |= {f.stem.casefold() for f in pack.edits.glob("*.blend")}
    name, number = base, 2
    while name.casefold() in taken:
        name, number = f"{base}_{number}", number + 1
    return name


def add_characters(
    pack_name: str, characters: list[dict], log=print, workers: int | None = None
) -> list[str]:
    """New edits in a pack for characters it has no edit of yet, each made from the
    prepared library character (unchanged; a group update then gives it the template).
    characters: entries of launcher_api.characters ({id, name, skin, file}).
    Returns the new edit names."""
    from ap_modding.selection import build_workers

    pack = get(pack_name)
    pack.edits.mkdir(parents=True, exist_ok=True)
    pack.mods.mkdir(parents=True, exist_ok=True)
    jobs = []
    for c in characters:
        base = Path(c["file"])
        if not base.exists():
            raise RuntimeError(f"{c['name']} is not prepared yet: open it once with Edit.")
        slug = base.name[: -len(f"_{c['skin']}.blend")]
        name = _new_edit_name(pack, f"{slug}_{c['skin'].split('_')[-1]}")
        jobs.append((base, name))
        (pack.edits / f"{name}.blend").touch()  # the name is taken from now on
    with tempfile.TemporaryDirectory(prefix="ap-settings-") as tmp:
        empty = Path(tmp) / "none.json"
        empty.write_text("{}", encoding="utf-8")

        def one(job):
            base, name = job
            target = (pack.edits / f"{name}.blend").resolve()
            try:
                _blender_job(
                    base,
                    [_addon(), "changes", empty, name, pack.mods.resolve(), "--save-as", target],
                )
                return name, None
            except Exception as exc:
                target.unlink(missing_ok=True)
                return name, str(exc)

        made = []
        if jobs:
            log(f"Adding {len(jobs)} characters to {pack.name} ...")
            with ThreadPoolExecutor(min(build_workers(workers), len(jobs))) as pool:
                for name, error in pool.map(one, jobs):
                    if error:
                        log(f"  {name}: FAILED {error}")
                    else:
                        made.append(name)
                        log(f"  added {name}")
    return made


def delete_group(pack_name: str, name: str) -> None:
    pack = get(pack_name)
    data = pack.load()
    data["groups"] = [g for g in data["groups"] if g["name"] != name]
    pack.save(data)


def changes_between(before: dict, after: dict, tolerance: float = 1e-6) -> dict:
    """The settings that differ between two snapshots (blender: settings_changes)."""

    def differs(a, b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(a - b) > tolerance
        return a != b

    out: dict = {}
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


def describe(changes: dict) -> str:
    bits = [k.replace("_", " ") for k in changes.get("sliders", {})]
    for section in ("physics", "zones"):
        for part, values in changes.get(section, {}).items():
            bits += [f"{part} {k}" for k in values]
    return ", ".join(bits[:8]) + (f" and {len(bits) - 8} more" if len(bits) > 8 else "")


def _blender_job(blend: Path, args: list) -> str:
    from ap_modding import library

    return library._run(library.find_blender(), blend.resolve(), "edit_settings.py", args)


def _addon() -> Path:
    from ap_modding.library import REPO

    return REPO / "blender" / "ap_mod_tools.py"


def read_settings(blend: Path) -> dict:
    """The settings of one edit (its sliders, jiggle zones and physics), from its .blend."""
    report = _blender_job(blend, [_addon(), "read"])
    marker = "SETTINGS "  # _run drops the "AP " in front
    for part in report.split("; "):
        if part.startswith(marker):
            return json.loads(part[len(marker) :])
    raise RuntimeError(f"could not read the settings of {blend.name}")


def send(
    pack: Pack,
    edits: list[str],
    settings: dict,
    whole: bool = False,
    log=print,
    workers: int | None = None,
) -> list[str]:
    """Write settings into these edits of a pack (each .blend saved and its edit exported),
    several at once. whole: set everything (a template), else only the values named.
    Returns the edits that failed."""
    from ap_modding.selection import build_workers

    if not edits:
        return []
    with tempfile.TemporaryDirectory(prefix="ap-settings-") as tmp:
        data_file = Path(tmp) / "settings.json"
        data_file.write_text(json.dumps(settings), encoding="utf-8")
        mode = "preset" if whole else "changes"
        by_file: dict[str, list[str]] = {}  # edits made from the same .blend: one after another
        for edit in edits:
            by_file.setdefault(str(pack.blend(edit).resolve()).casefold(), []).append(edit)

        def one(names: list[str]):
            results = []
            for edit in names:
                try:
                    _blender_job(
                        pack.blend(edit), [_addon(), mode, data_file, edit, pack.mods.resolve()]
                    )
                    results.append((edit, None))
                except Exception as exc:  # the others go on
                    results.append((edit, str(exc)))
            return results

        failed = []
        workers = min(build_workers(workers), len(by_file))
        log(f"Changing {len(edits)} edits, {workers} at a time ...")
        done = 0
        with ThreadPoolExecutor(workers) as pool:
            for results in pool.map(one, by_file.values()):
                for edit, error in results:
                    done += 1
                    if error:
                        failed.append(edit)
                        log(f"  {edit}: FAILED {error}")
                    log(f"Edits changed: {done} of {len(edits)}")
    return failed


def update_group(pack_name: str, name: str, log=print, workers: int | None = None) -> dict:
    """Send the template's settings to the group's members. A member that has not had
    them yet (new in the group, or the first update) gets every setting of the template;
    the others get only what changed in the template since the last update, so their
    own tweaks of other settings stay."""
    pack = get(pack_name)
    data = pack.load()
    group = next((g for g in data["groups"] if g["name"] == name), None)
    if group is None:
        raise RuntimeError(f"There is no group {name} in {pack.name}.")
    known = set(pack.edit_names())
    members = [m for m in group["members"] if m in known]
    log(f"Reading the template {group['template']} ...")
    now = read_settings(pack.blend(group["template"]))
    sent = group.get("sent")
    synced = set(group.get("synced", [])) if sent is not None else set()
    fresh = [m for m in members if m not in synced]
    changes = changes_between(sent, now) if sent is not None else {}
    current = [m for m in members if m in synced] if changes else []
    failed: list[str] = []
    if fresh:
        log(f"Giving {len(fresh)} edits every setting of {group['template']} ...")
        failed += send(pack, fresh, now, whole=True, log=log, workers=workers)
    if current:
        log(f"Sending {describe(changes)} to {len(current)} edits ...")
        failed += send(pack, current, changes, log=log, workers=workers)
    if not fresh and not current:
        log("Every member has the template's settings already.")
    group["sent"] = now
    group["synced"] = [m for m in members if m not in failed]  # failed: all again next time
    pack.save(data)
    return {
        "group": name,
        "changed": [m for m in fresh + current if m not in failed],
        "failed": failed,
        "settings": describe(changes) if current else "",
    }


def change_all(
    pack_name: str, edits: list[str], changes: dict, log=print, workers: int | None = None
) -> dict:
    """Change for all: set the chosen values in these edits; everything else stays."""
    pack = get(pack_name)
    known = set(pack.edit_names())
    unknown = [e for e in edits if e not in known]
    if unknown:
        raise RuntimeError("Not in this pack: " + ", ".join(unknown))
    if not changes:
        raise RuntimeError("Choose at least one setting to change.")
    log(f"Setting {describe(changes)} ...")
    failed = send(pack, edits, changes, log=log, workers=workers)
    return {"changed": [e for e in edits if e not in failed], "failed": failed}


def settings_spec(addon: Path | None = None) -> list[dict]:
    """Every setting Change for all offers: the body sliders and the physics values of each
    part, with labels and ranges, read from the editor's tables (blender/ap_mod_tools.py)
    without Blender."""
    import ast

    tree = ast.parse((addon or _addon()).read_text(encoding="utf-8"))
    tables = {}
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id in ("SLIDERS", "PHYSICS", "PHYSICS_PARTS")
        ):
            tables[node.targets[0].id] = ast.literal_eval(node.value)
    out = []
    for key, s in tables["SLIDERS"].items():
        out.append(
            {"section": "sliders", "part": "", "key": key, "label": f"{s[4]} · {s[0]}",
             "min": s[2], "max": s[3], "default": s[1], "about": s[5]}
        )  # fmt: skip
    for part in tables["PHYSICS_PARTS"]:
        for key, (label, low, high, _field, about) in tables["PHYSICS"].items():
            if part == "chest" and key in ("limit", "reach", "bounce"):
                continue  # the game's own chest bones (ap_mod_tools.CHEST_KEYS)
            out.append(
                {"section": "physics", "part": part, "key": key,
                 "label": f"{part.capitalize()} jiggle · {label}",
                 "min": low, "max": high, "about": about}
            )  # fmt: skip
    return out


def info(pack: Pack) -> dict:
    data = pack.load()
    return {
        "name": pack.name,
        "default": pack.default,
        "edits": len(pack.edit_names()),
        "groups": [
            {
                "name": g["name"],
                "template": g["template"],
                "members": g["members"],
                "waiting": [m for m in g["members"] if m not in g.get("synced", [])],
            }
            for g in data["groups"]
        ],
    }
