import json
from pathlib import Path

import pytest

from ap_modding import packs


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch):
    ws = tmp_path / "workspace"
    monkeypatch.setattr(packs, "WORKSPACE", ws)
    monkeypatch.setattr(packs, "PACKS", ws / "packs")
    for name in ("Maple", "Terara", "Abby"):
        mod = ws / "mods" / name
        mod.mkdir(parents=True)
        blend = ws / "edits" / f"{name}.blend"
        blend.parent.mkdir(parents=True, exist_ok=True)
        blend.write_bytes(name.encode())
        (mod / "mod.json").write_text(
            json.dumps({"name": name, "source_blend": str(blend), "edits": []}), encoding="utf-8"
        )
    return ws


def test_my_edits_is_the_workspace_and_always_first(workspace):
    first = packs.list_packs()[0]
    assert first.name == packs.DEFAULT
    assert first.mods == workspace / "mods" and first.edits == workspace / "edits"
    assert first.edit_names() == ["Abby", "Maple", "Terara"]


def test_a_new_pack_has_its_own_copies(workspace):
    pack = packs.create("Vanilla", packs.DEFAULT, ["Maple", "Abby"])
    assert [p.name for p in packs.list_packs()] == [packs.DEFAULT, "Vanilla"]
    assert pack.edit_names() == ["Abby", "Maple"]
    copied = json.loads((pack.mods / "Maple" / "mod.json").read_text(encoding="utf-8"))
    assert Path(copied["source_blend"]) == (pack.edits / "Maple.blend").resolve()
    assert (pack.edits / "Maple.blend").read_bytes() == b"Maple"
    (pack.edits / "Maple.blend").write_bytes(b"changed in the pack")
    assert (workspace / "edits" / "Maple.blend").read_bytes() == b"Maple"  # untouched


def test_pack_names_and_deleting(workspace):
    with pytest.raises(ValueError):
        packs.create("a/b")
    packs.create("Thicc")
    with pytest.raises(RuntimeError):
        packs.create("Thicc")
    with pytest.raises(RuntimeError):
        packs.delete(packs.DEFAULT)
    packs.delete("Thicc")
    assert [p.name for p in packs.list_packs()] == [packs.DEFAULT]


def test_changes_between_lists_only_what_changed():
    before = {
        "sliders": {"chest_size": 1.2, "hips": 1.0},
        "zones": {"belly": {"on": True, "amount": 1.0}},
        "physics": {"chest": {"damping": 0.04, "spring": 0.06}},
    }
    after = json.loads(json.dumps(before))
    after["sliders"]["hips"] = 1.1
    after["physics"]["chest"]["damping"] = 0.08
    assert packs.changes_between(before, after) == {
        "sliders": {"hips": 1.1},
        "physics": {"chest": {"damping": 0.08}},
    }
    assert packs.changes_between(before, before) == {}


def _fake_blender(monkeypatch, template_settings):
    sent = []
    monkeypatch.setattr(packs, "read_settings", lambda blend: template_settings[0])
    monkeypatch.setattr(
        packs,
        "send",
        lambda pack, edits, settings, whole=False, log=print, workers=None: (
            sent.append((sorted(edits), settings, whole)) or []
        ),
    )
    return sent


def test_group_update_sends_everything_first_then_only_changes(workspace, monkeypatch):
    template = [{"sliders": {"hips": 1.0, "waist": 1.0}}]
    sent = _fake_blender(monkeypatch, template)
    packs.save_group(packs.DEFAULT, "Normal", "Maple", ["Terara"])

    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    assert sent == [(["Terara"], {"sliders": {"hips": 1.0, "waist": 1.0}}, True)]

    template[0] = {"sliders": {"hips": 1.2, "waist": 1.0}}
    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    assert sent[-1] == (["Terara"], {"sliders": {"hips": 1.2}}, False)

    # a member joining later gets everything; the others only the new change
    packs.save_group(packs.DEFAULT, "Normal", "Maple", ["Terara", "Abby"])
    template[0] = {"sliders": {"hips": 1.2, "waist": 0.9}}
    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    assert sent[-2:] == [
        (["Abby"], {"sliders": {"hips": 1.2, "waist": 0.9}}, True),
        (["Terara"], {"sliders": {"waist": 0.9}}, False),
    ]

    sent.clear()
    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    assert sent == []  # nothing changed


def test_a_new_template_sends_everything_again(workspace, monkeypatch):
    sent = _fake_blender(monkeypatch, [{"sliders": {"hips": 1.0}}])
    packs.save_group(packs.DEFAULT, "Normal", "Maple", ["Terara", "Abby"])
    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    packs.save_group(packs.DEFAULT, "Normal", "Terara", ["Abby", "Maple"])
    packs.update_group(packs.DEFAULT, "Normal", log=lambda _: None)
    assert sent[-1] == (["Abby", "Maple"], {"sliders": {"hips": 1.0}}, True)


def test_groups_come_along_when_all_their_edits_do(workspace, monkeypatch):
    _fake_blender(monkeypatch, [{"sliders": {"hips": 1.0}}])
    packs.save_group(packs.DEFAULT, "Normal", "Maple", ["Terara"])
    packs.save_group(packs.DEFAULT, "Small", "Abby", [])
    pack = packs.create("Vanilla", packs.DEFAULT, ["Maple", "Terara"])
    assert [g["name"] for g in pack.load()["groups"]] == ["Normal"]


def test_edits_of_one_blend_are_changed_one_after_another(workspace, monkeypatch):
    import threading
    import time

    shared = workspace / "edits" / "Maple.blend"  # Terara's mod.json names Maple's file
    (workspace / "edits" / "Terara.blend").unlink()
    manifest = workspace / "mods" / "Terara" / "mod.json"
    mod = json.loads(manifest.read_text(encoding="utf-8"))
    mod["source_blend"] = str(shared)
    manifest.write_text(json.dumps(mod), encoding="utf-8")
    pack = packs.get(packs.DEFAULT)
    assert pack.blend("Terara") == shared and pack.blend("Maple") == shared
    assert pack.blend("Abby") == workspace / "edits" / "Abby.blend"  # its own file first

    running, overlaps, calls = set(), [], []
    lock = threading.Lock()

    def job(blend, args):
        with lock:
            if blend in running:
                overlaps.append(blend)
            running.add(blend)
            calls.append(args[3])
        time.sleep(0.05)
        with lock:
            running.discard(blend)
        return ""

    monkeypatch.setattr(packs, "_blender_job", job)
    failed = packs.send(pack, ["Maple", "Terara", "Abby"], {}, log=lambda _: None, workers=3)
    assert failed == [] and sorted(calls) == ["Abby", "Maple", "Terara"]
    assert overlaps == []
