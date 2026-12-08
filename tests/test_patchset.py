import struct
import types
import zlib
from pathlib import Path

import pytest

from ap_modding import patchset, yoo_manifest


def test_splice_leaves_out_bytes_no_bundle_refers_to(monkeypatch):
    manifest = bytearray(200)  # bundle records at 0 and 64, the pack's record at 128
    for rec, size, offset in ((0, 4, 2), (64, 3, 10)):
        struct.pack_into("<q", manifest, rec, size)
        struct.pack_into("<q", manifest, rec + 36, offset)
    fake = types.SimpleNamespace(
        pack_index=lambda stem: 0,
        bundles_in_pack=lambda pack: [(2, 4, 0), (10, 3, 64)],
        packs=types.SimpleNamespace(at=lambda index: 128),
    )
    monkeypatch.setattr(yoo_manifest.Manifest, "parse", classmethod(lambda cls, data: fake))
    pack = b"XXabcdYYYYefgZZ"  # bytes no bundle refers to around and between the two
    new_pack, new_manifest = yoo_manifest.splice_pack(bytes(manifest), "p", pack, {10: b"EFGH"})
    assert new_pack == b"abcdEFGH"
    assert struct.unpack_from("<q", new_manifest, 36)[0] == 0
    assert struct.unpack_from("<qIq", new_manifest, 64)[0] == 4  # the new bundle's size
    assert struct.unpack_from("<q", new_manifest, 64 + 36)[0] == 4  # and offset
    assert struct.unpack_from("<q", new_manifest, 128 + 32)[0] == 8
    assert struct.unpack_from("<I", new_manifest, 128 + 44)[0] == zlib.crc32(b"abcdEFGH")
    with pytest.raises(ValueError, match="does not match"):  # a bundle beyond the file
        yoo_manifest.splice_pack(bytes(manifest), "p", b"short", {})


def test_patching_refuses_a_pack_the_game_has_not_updated_yet(tmp_path: Path, monkeypatch):
    pack, manifest = tmp_path / "p.r", tmp_path / "catalog.bytes"
    pack.write_bytes(b"old pack")
    manifest.write_bytes(b"catalog")
    listed = {"p": (len(b"new pack!"), zlib.crc32(b"new pack!"))}
    monkeypatch.setattr(patchset, "original_path", lambda install, path: path)
    monkeypatch.setattr(
        patchset.Manifest,
        "parse",
        classmethod(lambda cls, data: types.SimpleNamespace(pack_fingerprints=lambda: listed)),
    )
    monkeypatch.setattr(patchset, "splice_pack", lambda *args: (b"spliced", b"catalog 2"))
    with pytest.raises(patchset.GameNotUpdated, match="not finished updating"):
        patchset.PatchSet(None).splice(manifest, pack, {0: b"x"}, owner="test")
    pack.write_bytes(b"new pack!")  # the game downloaded the listed one
    patch = patchset.PatchSet(None)
    patch.splice(manifest, pack, {0: b"x"}, owner="test")
    assert patch.files[pack] == b"spliced"


def test_patching_a_pack_the_game_no_longer_lists_is_not_a_pending_update(
    tmp_path: Path, monkeypatch
):
    pack, manifest = tmp_path / "old.r", tmp_path / "catalog.bytes"
    pack.write_bytes(b"left behind by an update")
    manifest.write_bytes(b"catalog")
    monkeypatch.setattr(patchset, "original_path", lambda install, path: path)
    monkeypatch.setattr(
        patchset.Manifest,
        "parse",
        classmethod(lambda cls, data: types.SimpleNamespace(pack_fingerprints=lambda: {})),
    )
    with pytest.raises(RuntimeError, match="not one of the game's files any more") as raised:
        patchset.PatchSet(None).splice(manifest, pack, {0: b"x"}, owner="test")
    assert not isinstance(raised.value, patchset.GameNotUpdated)
