import json
from pathlib import Path
from types import SimpleNamespace

from ap_modding import selection
from ap_modding.catalog import BundleRef
from ap_modding.installation import GameInstall
from ap_modding.selection import (
    _combine,
    _load_model_cache,
    _model_source_key,
    _overlap_groups,
    _save_model_cache,
)


def _ref(n: int) -> BundleRef:
    return BundleRef("buildin", "pack.r", n, 1)


def _catalog(folder: Path, *refs: BundleRef) -> Path:
    """A game catalog listing these bundles (where the game reads them now)."""
    import sqlite3

    from ap_modding.catalog import SCHEMA

    path = folder / "catalog.sqlite"
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.executemany(
        "INSERT INTO bundle (src, pack, offset, size) VALUES (?, ?, ?, ?)",
        [(r.src, r.pack, r.offset, r.size) for r in refs],
    )
    db.commit()
    db.close()
    return path


def test_model_cache_is_per_edit_and_invalidated_by_its_own_file(tmp_path: Path):
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.mkdir()
    second.mkdir()
    (first / "mesh.npz").write_bytes(b"first-v1")
    (second / "mesh.npz").write_bytes(b"second-v1")
    mod = {"parts": [], "edits": [{"file": "mesh.npz"}]}
    a = SimpleNamespace(dir=first, mod=mod)
    b = SimpleNamespace(dir=second, mod=mod)
    a_before, b_before = _model_source_key(a), _model_source_key(b)

    (first / "mesh.npz").write_bytes(b"first-v2")

    assert _model_source_key(a) != a_before
    assert _model_source_key(b) == b_before


def test_model_cache_checks_the_original_game_bundle(tmp_path: Path):
    install = GameInstall(tmp_path)
    pack = install.data_dir / "StreamingAssets" / ".res" / "default_package" / "pack.r"
    pack.parent.mkdir(parents=True)
    pack.write_bytes(b"xORIGINALy")
    ref = BundleRef("buildin", "pack.r", 1, 8)
    slot = tmp_path / "cache"

    _save_model_cache(install, slot, "source-key", {ref: b"rebuilt"})
    assert _load_model_cache(install, slot, "source-key") == {ref: b"rebuilt"}
    assert _load_model_cache(install, slot, "different-source") is None

    pack.write_bytes(b"xUPDATED!y")
    assert _load_model_cache(install, slot, "source-key") is None


def test_overlap_groups_join_only_edits_sharing_a_bundle():
    built = [
        ("Maple", {_ref(1): b""}),
        ("Player", {_ref(2): b"", _ref(3): b""}),
        ("Terara", {_ref(4): b""}),
        ("PlayerMaid", {_ref(3): b"", _ref(5): b""}),
        ("Hat", {_ref(5): b""}),  # shares only with PlayerMaid: joins through it
    ]
    assert _overlap_groups(built) == [[0], [1, 3, 4], [2]]


def test_combine_builds_together_only_the_overlapping_edits():
    planned = [("Maple", "m"), ("Player", "p"), ("Terara", "t"), ("PlayerMaid", "pm")]
    built = [
        ("Maple", {_ref(1): b"maple"}),
        ("Player", {_ref(2): b"player"}),
        ("Terara", {_ref(4): b"terara"}),
        ("PlayerMaid", {_ref(2): b"maid", _ref(5): b"maid"}),
    ]
    asked = []

    def together(install, catalog, members, log):
        asked.append([name for name, _ in members])
        return {_ref(2): b"both", _ref(5): b"both"}

    out = _combine(None, None, planned, built, log=lambda _: None, together=together)

    assert asked == [["Player", "PlayerMaid"]]
    assert out == {
        _ref(1): b"maple",
        _ref(2): b"both",
        _ref(4): b"terara",
        _ref(5): b"both",
    }


def test_edits_built_together_are_reused_until_one_changes(tmp_path: Path, monkeypatch):
    install = GameInstall(tmp_path)
    pack = install.data_dir / "StreamingAssets" / ".res" / "default_package" / "pack.r"
    pack.parent.mkdir(parents=True)
    pack.write_bytes(b"xORIGINALy")
    folders = {}
    for name in ("Player", "PlayerMaid"):
        folders[name] = tmp_path / name
        folders[name].mkdir()
        (folders[name] / "mesh.npz").write_bytes(name.encode())
    mod = {"parts": [], "edits": [{"file": "mesh.npz"}]}
    planned = [(n, SimpleNamespace(dir=d, mod=mod)) for n, d in folders.items()]
    builds = []

    def build(install, catalog, members, log):
        builds.append(len(builds))
        return {BundleRef("buildin", "pack.r", 1, 8): b"rebuilt %d" % len(builds)}

    monkeypatch.setattr(selection, "_build_together", build)
    slot = lambda name: tmp_path / "cache" / name.replace(":", "")  # noqa: E731
    monkeypatch.setattr(selection, "_cache_slot", slot)
    quiet = lambda _: None  # noqa: E731
    catalog = _catalog(tmp_path, BundleRef("buildin", "pack.r", 1, 8))

    first = selection._build_together_cached(install, catalog, planned, quiet)
    assert selection._build_together_cached(install, catalog, planned, quiet) == first
    assert len(builds) == 1  # the second start reused it

    (folders["PlayerMaid"] / "mesh.npz").write_bytes(b"changed")
    selection._build_together_cached(install, catalog, planned, quiet)
    assert len(builds) == 2


def test_a_copy_of_an_edit_reuses_its_build(tmp_path: Path):
    from ap_modding.selection import _content_key, _reuse

    install = GameInstall(tmp_path)
    pack = install.data_dir / "StreamingAssets" / ".res" / "default_package" / "pack.r"
    pack.parent.mkdir(parents=True)
    pack.write_bytes(b"xORIGINALy")
    ref = BundleRef("buildin", "pack.r", 1, 8)
    folders = {}
    for name in ("mine", "copy"):
        folders[name] = tmp_path / name
        folders[name].mkdir()
        (folders[name] / "mesh.npz").write_bytes(b"same mesh")
    mine = SimpleNamespace(
        dir=folders["mine"],
        mod={"name": "Maple", "source_blend": "a.blend", "edits": [{"file": "mesh.npz"}]},
    )
    copy = SimpleNamespace(
        dir=folders["copy"],
        mod={"name": "Maple", "source_blend": "packs/b.blend", "edits": [{"file": "mesh.npz"}]},
    )
    assert _model_source_key(mine) != _model_source_key(copy)
    assert _content_key(mine) == _content_key(copy)
    cache = tmp_path / "cache"
    _save_model_cache(
        install, cache / "mine", _model_source_key(mine), {ref: b"built"}, _content_key(mine)
    )

    bundles, copied = _reuse(install, cache / "copy", _model_source_key(copy), _content_key(copy))
    assert bundles == {ref: b"built"} and copied
    bundles, copied = _reuse(install, cache / "copy", _model_source_key(copy), _content_key(copy))
    assert bundles == {ref: b"built"} and not copied  # it has its own now

    (folders["copy"] / "mesh.npz").write_bytes(b"changed in the pack")
    assert _reuse(install, cache / "copy", _model_source_key(copy), _content_key(copy))[0] is None


def test_cache_names_are_by_name_except_for_edits_of_a_pack(tmp_path: Path, monkeypatch):
    from ap_modding.selection import _cache_name

    monkeypatch.chdir(tmp_path)
    for folder in ("workspace/mods/Maple", "workspace/packs/Mild/mods/Maple"):
        Path(folder).mkdir(parents=True)
        (Path(folder) / "mod.json").write_text("{}", encoding="utf-8")
    switch = SimpleNamespace(dir=Path("."), mod={})  # the transparency switch: no folder
    assert _cache_name("global transparency settings", switch) == "global transparency settings"
    mine = SimpleNamespace(dir=Path("workspace/mods/Maple"), mod={})
    assert _cache_name("Maple", mine) == "Maple"
    copy = SimpleNamespace(dir=Path("workspace/packs/Mild/mods/Maple"), mod={})
    expected = Path("workspace/packs/Mild/mods/Maple").resolve().as_posix()
    assert _cache_name("Maple", copy) == expected


def test_cached_build_of_a_pack_the_game_moved_away_from_is_not_reused(tmp_path: Path):
    import sqlite3

    from ap_modding.catalog import SCHEMA
    from ap_modding.selection import _InCatalog, _reuse

    install = GameInstall(tmp_path)
    folder = install.data_dir / "StreamingAssets" / ".res" / "default_package"
    folder.mkdir(parents=True)
    (folder / "old.r").write_bytes(b"xORIGINALy")  # left on disk, unchanged, by an update
    ref = BundleRef("buildin", "old.r", 1, 8)
    slot = tmp_path / "cache" / "abby"
    _save_model_cache(install, slot, "source-key", {ref: b"rebuilt"}, "content")
    catalog = tmp_path / "catalog.sqlite"
    db = sqlite3.connect(catalog)
    db.executescript(SCHEMA)
    db.execute("INSERT INTO bundle (src, pack, offset, size) VALUES ('buildin', 'old.r', 1, 8)")
    db.commit()

    assert _reuse(install, slot, "source-key", "content", _InCatalog(catalog))[0] == {
        ref: b"rebuilt"
    }

    db.execute("DELETE FROM bundle")  # the game update: the assets are in a new pack now
    db.execute("INSERT INTO bundle (src, pack, offset, size) VALUES ('cache', 'new.r', 0, 8)")
    db.commit()
    db.close()
    assert _reuse(install, slot, "source-key", "content", _InCatalog(catalog))[0] is None
    copy = tmp_path / "cache" / "abby-copy"  # nor through a copy of the same content
    assert _reuse(install, copy, "other-key", "content", _InCatalog(catalog))[0] is None


def test_the_launchers_remove_switches_skip_edits_that_keep_theirs(tmp_path: Path):
    from ap_modding.selection import _plan

    dirs = []
    for name, extra in (("Terara", {}), ("Mitty", {"keep_tail": True})):
        folder = tmp_path / name
        folder.mkdir()
        mod = {"name": name, "parts": [], "edits": [], **extra}
        (folder / "mod.json").write_text(json.dumps(mod), encoding="utf-8")
        dirs.append(folder)

    planned = dict(_plan(None, dirs, ("skirt", "tail", "fade"), lambda _: None))

    assert planned["Terara"].mod["remove_tail"] and planned["Terara"].mod["remove_skirt"]
    assert "remove_tail" not in planned["Mitty"].mod  # kept: built with its tail
    assert planned["Mitty"].mod["remove_skirt"]  # the skirt switch still applies
