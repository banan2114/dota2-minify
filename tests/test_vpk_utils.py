import hashlib
import os
import struct
from unittest.mock import patch

import vpk
from patch import vpk_utils


def test_dump_metadata_default_behavior(tmp_path):
    target_dir = str(tmp_path / "output")
    os.makedirs(target_dir, exist_ok=True)

    # Mock config.get to return False for opt_out_vpk_metadata
    def mock_get(key, default=None):
        if key == "opt_out_vpk_metadata":
            return False
        return default

    with patch("core.config.get", side_effect=mock_get):
        # Mock shutil.copy and utils.open_utf8 to avoid hitting real steam.inf or mods.json
        with patch("shutil.copy") as _, patch("patch.vpk_utils.utils.open_utf8") as mock_open:
            vpk_utils.dump_metadata(target_dir, mod_name="test_mod")

            # Since mod_name is provided, it should create {mod_name}.txt
            assert os.path.exists(os.path.join(target_dir, "test_mod.txt"))

            # Should have called open_utf8 to write minify_version.txt
            mock_open.assert_any_call(os.path.join(target_dir, "minify_version.txt"), "w")


def test_dump_metadata_opt_out(tmp_path):
    target_dir = str(tmp_path / "output")
    os.makedirs(target_dir, exist_ok=True)

    # Mock config.get to return True for opt_out_vpk_metadata
    def mock_get(key, default=None):
        if key == "opt_out_vpk_metadata":
            return True
        return default

    with patch("core.config.get", side_effect=mock_get):
        with patch("shutil.copy") as mock_copy, patch("patch.vpk_utils.utils.open_utf8") as mock_open:
            vpk_utils.dump_metadata(target_dir, mod_name="test_mod")

            # Since we opted out, it should return early:
            # {mod_name}.txt should NOT be created, and copy/open should NOT be called.
            assert not os.path.exists(os.path.join(target_dir, "test_mod.txt"))
            mock_copy.assert_not_called()
            mock_open.assert_not_called()


def test_is_minify_pak_detects_metadata_marker(tmp_path):
    pak_dir = tmp_path / "pak"
    pak_dir.mkdir()
    (pak_dir / "minify_version.txt").write_text("1.0.0")
    pak_path = str(tmp_path / "test_dir.vpk")
    vpk_utils.pack(str(pak_dir), pak_path)

    assert vpk_utils.is_minify_pak(pak_path) is True


def test_is_minify_pak_rejects_foreign_pak(tmp_path):
    pak_dir = tmp_path / "pak"
    pak_dir.mkdir()
    (pak_dir / "random.txt").write_text("test")
    pak_path = str(tmp_path / "test_dir.vpk")
    vpk_utils.pack(str(pak_dir), pak_path)

    assert vpk_utils.is_minify_pak(pak_path) is False


def test_is_minify_pak_missing_file(tmp_path):
    assert vpk_utils.is_minify_pak(str(tmp_path / "missing_dir.vpk")) is False


def test_is_minify_pak_rejects_non_vpk_file(tmp_path):
    invalid_path = tmp_path / "fake_dir.vpk"
    invalid_path.write_text("not a vpk")

    assert vpk_utils.is_minify_pak(str(invalid_path)) is False


def test_pack_chunked_and_read(tmp_path):
    source_dir = tmp_path / "source"
    (source_dir / "subdir").mkdir(parents=True)
    (source_dir / "root_file.txt").write_text("Root file content")
    (source_dir / "subdir" / "nested.txt").write_text("Nested file content " * 50)
    (source_dir / "subdir" / "other.bin").write_bytes(b"\x01\x02\x03\x04" * 100)

    out_dir = tmp_path / "out"
    dir_vpk_path = str(out_dir / "pak66_dir.vpk")

    # Use a small chunk size of 300 bytes so multiple chunks are generated
    vpk_utils.pack(str(source_dir), dir_vpk_path, chunk_size=300)

    # Check chunk files exist
    chunk_0 = out_dir / "pak66_000.vpk"
    chunk_1 = out_dir / "pak66_001.vpk"
    assert os.path.exists(dir_vpk_path)
    assert chunk_0.exists()
    assert chunk_1.exists()

    # Validate the VPK v2 checksums against the generated external archives.
    with open(dir_vpk_path, "rb") as f:
        header = struct.unpack("<7I", f.read(28))
        _, _, tree_length, file_data_length, archive_md5_length, other_md5_length, _ = header
        tree = f.read(tree_length)
        archive_md5_entries = f.read(archive_md5_length)
        checksums = f.read(other_md5_length)

    assert archive_md5_length > 0
    assert archive_md5_length % 28 == 0
    assert hashlib.md5(tree).digest() == checksums[:16]
    assert hashlib.md5(archive_md5_entries).digest() == checksums[16:32]
    with open(dir_vpk_path, "rb") as f:
        whole_file_data = f.read(28 + tree_length + file_data_length + archive_md5_length + 32)
    assert hashlib.md5(whole_file_data).digest() == checksums[32:48]

    archive_coverage = {}
    for offset in range(0, archive_md5_length, 28):
        archive_idx, hash_type, chunk_offset, length, checksum = struct.unpack_from(
            "<HHII16s", archive_md5_entries, offset
        )
        assert hash_type == 0
        chunk_path = out_dir / f"pak66_{archive_idx:03d}.vpk"
        with open(chunk_path, "rb") as chunk_file:
            chunk_file.seek(chunk_offset)
            assert hashlib.md5(chunk_file.read(length)).digest() == checksum
        archive_coverage.setdefault(archive_idx, []).append((chunk_offset, length))

    for archive_idx, ranges in archive_coverage.items():
        chunk_size = os.path.getsize(out_dir / f"pak66_{archive_idx:03d}.vpk")
        assert ranges[0][0] == 0
        assert sum(length for _, length in ranges) == chunk_size

    # Read back with standard vpk reader
    pak = vpk.open(dir_vpk_path)
    assert pak.get_file("root_file.txt").read().decode("utf-8") == "Root file content"
    assert pak.get_file("subdir/nested.txt").read().decode("utf-8") == "Nested file content " * 50
    assert pak.get_file("subdir/other.bin").read() == b"\x01\x02\x03\x04" * 100


def test_pack_non_chunked_and_read(tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "file.txt").write_text("Single archive content")
    (source_dir / "second.txt").write_text("Another file")

    out_dir = tmp_path / "out"
    dir_vpk_path = str(out_dir / "pak66_dir.vpk")

    vpk_utils.pack(str(source_dir), dir_vpk_path, chunk_size=1)
    assert (out_dir / "pak66_001.vpk").exists()

    vpk_utils.pack(str(source_dir), dir_vpk_path, chunk_size=None)

    assert sorted(path.name for path in out_dir.iterdir()) == ["pak66_dir.vpk"]

    with open(dir_vpk_path, "rb") as f:
        header = struct.unpack("<7I", f.read(28))
    assert header[3] == len("Single archive content") + len("Another file")

    pak = vpk.open(dir_vpk_path)
    assert pak["file.txt"].archive_index == 0x7FFF
    assert pak.verify()
    assert pak.get_file("file.txt").read().decode("utf-8") == "Single archive content"
    assert pak.get_file("second.txt").read().decode("utf-8") == "Another file"


def test_pack_cleans_stale_chunks(tmp_path):
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "file1.txt").write_text("A" * 500)
    (source_dir / "file2.txt").write_text("B" * 500)

    out_dir = tmp_path / "out"
    dir_vpk_path = str(out_dir / "pak66_dir.vpk")

    # First pack with 300 byte chunks creates multiple chunks
    vpk_utils.pack(str(source_dir), dir_vpk_path, chunk_size=300)
    assert (out_dir / "pak66_001.vpk").exists()

    # Second pack with 10MB chunk fits in a single chunk (_000.vpk)
    vpk_utils.pack(str(source_dir), dir_vpk_path, chunk_size=10 * 1024 * 1024)
    assert (out_dir / "pak66_000.vpk").exists()
    assert not (out_dir / "pak66_001.vpk").exists()


def _blanking_workspace(tmp_path):
    """A staging folder, two blank files, and the entries a patch would hide."""
    source = tmp_path / "staging"
    (source / "materials").mkdir(parents=True)
    (source / "materials" / "kept.vmat_c").write_bytes(b"real content")

    blanks = tmp_path / "blanks"
    blanks.mkdir()
    (blanks / "blank.vmat_c").write_bytes(b"BLANK-VMAT")
    (blanks / "blank.vmdl_c").write_bytes(b"B")

    hidden = {
        "materials/hidden/a.vmat_c": str(blanks / "blank.vmat_c"),
        "materials/hidden/deep/nested/b.vmdl_c": str(blanks / "blank.vmdl_c"),
    }
    return source, hidden


def test_the_pak_carries_the_entries_the_mods_hid(tmp_path):
    source, hidden = _blanking_workspace(tmp_path)
    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")

    vpk_utils.pack(str(source), pak_path, blanks=hidden)

    pak = vpk.open(pak_path)
    assert pak["materials/hidden/a.vmat_c"].read() == b"BLANK-VMAT"
    assert pak["materials/hidden/deep/nested/b.vmdl_c"].read() == b"B"
    assert pak["materials/kept.vmat_c"].read() == b"real content"
    assert sorted(pak) == [
        "materials/hidden/a.vmat_c",
        "materials/hidden/deep/nested/b.vmdl_c",
        "materials/kept.vmat_c",
    ]


def test_the_pak_carries_hidden_entries_in_chunks_too(tmp_path):
    source, hidden = _blanking_workspace(tmp_path)
    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")

    vpk_utils.pack(str(source), pak_path, chunk_size=4, blanks=hidden)

    pak = vpk.open(pak_path)
    assert pak["materials/hidden/a.vmat_c"].read() == b"BLANK-VMAT"
    assert pak["materials/hidden/deep/nested/b.vmdl_c"].read() == b"B"
    assert pak.verify()


def test_the_pak_carries_hidden_entries_embedded_too(tmp_path):
    source, hidden = _blanking_workspace(tmp_path)
    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")

    vpk_utils.pack(str(source), pak_path, chunk_size=None, blanks=hidden)

    pak = vpk.open(pak_path)
    assert pak["materials/hidden/a.vmat_c"].read() == b"BLANK-VMAT"
    assert pak.verify()


def test_a_file_staged_after_the_rule_is_what_gets_packed(tmp_path):
    """A later mod can put the file back; the last writer is what the game sees."""
    source, hidden = _blanking_workspace(tmp_path)
    staged = source / "materials" / "hidden" / "a.vmat_c"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"staged later")

    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")
    vpk_utils.pack(str(source), pak_path, blanks=hidden)
    assert vpk.open(pak_path)["materials/hidden/a.vmat_c"].read() == b"staged later"


def test_a_hidden_entry_that_never_made_it_into_the_pak_is_named(tmp_path):
    source, hidden = _blanking_workspace(tmp_path)
    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")
    vpk_utils.pack(str(source), pak_path, blanks={})

    checked, missing, wrong_size, leftovers = vpk_utils.verify_pack(str(pak_path), str(source), blanks=hidden)

    assert checked == 3
    assert missing == ["materials/hidden/a.vmat_c", "materials/hidden/deep/nested/b.vmdl_c"]
    assert wrong_size == [] and leftovers == []


def test_a_hidden_entry_of_the_wrong_size_is_named(tmp_path):
    source, hidden = _blanking_workspace(tmp_path)
    pak_path = str(tmp_path / "out" / "pak66_dir.vpk")
    vpk_utils.pack(str(source), pak_path, blanks=hidden)

    (tmp_path / "blanks" / "blank.vmat_c").write_bytes(b"a longer blank file")
    _, _, wrong_size, _ = vpk_utils.verify_pack(str(pak_path), str(source), blanks=hidden)

    assert len(wrong_size) == 1
    assert wrong_size[0].startswith("materials/hidden/a.vmat_c (")


class FakePak:
    """Just enough of the game pak: a file list and a parses-it counter."""

    def __init__(self, paths, tree=None):
        self.paths = list(paths)
        self.tree = tree
        self.reads = 0

    def __iter__(self):
        return iter(self.paths)

    def read_index(self):
        self.reads += 1
        self.tree = {}

    def get_file(self, path):
        return ("bytes of " + path) if path in self.paths else None


def _pak_file(tmp_path, size=4096):
    pak = tmp_path / "pak01_dir.vpk"
    pak.write_bytes(b"\0" * size)
    return str(pak)


def test_the_game_pak_list_is_read_once_and_reused(tmp_path, monkeypatch):
    """The list is parsed from the archive the first time and read from the cache after."""
    pak_path = _pak_file(tmp_path)
    listing = str(tmp_path / "gamepakcontents.txt")
    opened = []

    def fake_open(path):
        opened.append(path)
        return FakePak(["materials/a.vmat_c", "models/b.vmdl_c"])

    monkeypatch.setattr(vpk_utils.vpk, "open", fake_open)

    first = vpk_utils.open_game_pak(pak_path, listing, "1234")
    second = vpk_utils.open_game_pak(pak_path, listing, "1234")

    assert list(first) == ["materials/a.vmat_c", "models/b.vmdl_c"]
    assert list(second) == list(first)
    # The second run never opened the archive: that is the second it saves.
    assert opened == [pak_path]
    assert len(second) == 2


def test_a_changed_game_version_or_archive_rebuilds_the_list(tmp_path, monkeypatch):
    pak_path = _pak_file(tmp_path)
    listing = str(tmp_path / "gamepakcontents.txt")
    opened = []
    monkeypatch.setattr(vpk_utils.vpk, "open", lambda path: opened.append(path) or FakePak(["old/path.vmat_c"]))

    vpk_utils.open_game_pak(pak_path, listing, "1234")
    vpk_utils.open_game_pak(pak_path, listing, "5678")

    with open(pak_path, "r+b") as file:
        file.truncate(8192)
    vpk_utils.open_game_pak(pak_path, listing, "5678")

    assert len(opened) == 3


def test_the_archive_is_opened_only_when_a_file_is_read(tmp_path, monkeypatch):
    pak_path = _pak_file(tmp_path)
    listing = str(tmp_path / "gamepakcontents.txt")
    monkeypatch.setattr(vpk_utils.vpk, "open", lambda path: FakePak(["materials/a.vmat_c"]))
    vpk_utils.open_game_pak(pak_path, listing, "1234")  # the run that fills the cache

    opened = []
    monkeypatch.setattr(vpk_utils.vpk, "open", lambda path: opened.append(path) or FakePak(["materials/a.vmat_c"]))
    cached = vpk_utils.open_game_pak(pak_path, listing, "1234")

    assert list(cached) == ["materials/a.vmat_c"]
    assert opened == []
    assert cached.get_file("materials/a.vmat_c") == "bytes of materials/a.vmat_c"
    assert opened == [pak_path]
