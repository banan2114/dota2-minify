"""The optional Rust helper and the Python fallback around it.

The helper tests need a built binary: point MINIFY_VPK_BIN at it, which the Rust CI job
does. Everything that does not need the binary runs everywhere.
"""

import os
from unittest.mock import MagicMock
from unittest.mock import patch as mock_patch

import pytest
import vpk
from patch import vpk_native, vpk_utils

BINARY = os.environ.get("MINIFY_VPK_BIN", "")

needs_binary = pytest.mark.skipif(
    not BINARY,
    reason="set MINIFY_VPK_BIN to a built minify-vpk binary",
)


def _extracted_lines(add_text):
    """The UI log lines for extracted files, without the warnings logged next to them."""
    return [call.args[1] for call in add_text.call_args_list if call.args[0] == "&extracting_terminal"]


def _package(tmp_path):
    source = tmp_path / "source"
    (source / "sub").mkdir(parents=True)
    (source / "a.txt").write_bytes(b"hello minify\n")
    (source / "sub" / "b.bin").write_bytes(b"BINARY\x00\x01\x02")
    pak = tmp_path / "python_dir.vpk"
    vpk.new(str(source)).save(str(pak))
    return pak


def test_binary_path_ignores_a_missing_override(monkeypatch, tmp_path):
    monkeypatch.setenv("MINIFY_VPK_BIN", str(tmp_path / "nowhere"))
    assert vpk_native.binary_path() is None


def test_binary_path_returns_the_override(monkeypatch):
    monkeypatch.setenv("MINIFY_VPK_BIN", __file__)
    assert vpk_native.binary_path() == __file__


def test_extract_without_a_binary_returns_false(monkeypatch, tmp_path):
    monkeypatch.delenv("MINIFY_VPK_BIN", raising=False)
    monkeypatch.setattr(vpk_native, "binary_path", lambda: None)
    assert vpk_native.extract("pak.vpk", tmp_path, ["a.txt"]) is False


def test_extract_without_paths_is_not_the_helper_s_job(monkeypatch, tmp_path):
    monkeypatch.setattr(vpk_native, "binary_path", lambda: __file__)
    assert vpk_native.extract("pak.vpk", tmp_path, []) is False


def test_failed_helper_falls_back_without_raising(monkeypatch, tmp_path):
    monkeypatch.setattr(vpk_native, "binary_path", lambda: __file__)
    with mock_patch("patch.vpk_native.log.write_warning") as warning:
        assert vpk_native.extract(__file__, tmp_path, ["a.txt"]) is False
    assert warning.called


@needs_binary
def test_helper_extracts_the_selected_entries(tmp_path):
    pak = _package(tmp_path)
    target = tmp_path / "out"

    assert vpk_native.extract(str(pak), str(target), ["a.txt"]) is True

    assert (target / "a.txt").read_bytes() == b"hello minify\n"
    assert not (target / "sub" / "b.bin").exists()


@needs_binary
def test_helper_reports_unknown_entries_so_the_caller_can_fall_back(tmp_path):
    pak = _package(tmp_path)
    target = tmp_path / "out"

    assert vpk_native.extract(str(pak), str(target), ["a.txt", "nope.bin"]) is False
    assert not target.exists()


@needs_binary
def test_vpk_utils_extract_uses_the_helper_and_keeps_the_ui_log(tmp_path):
    pak = _package(tmp_path)
    opened = vpk.open(str(pak))
    target = tmp_path / "out"

    with mock_patch("patch.vpk_utils.output.add_text") as add_text:
        vpk_utils.extract(opened, ["a.txt", "sub/b.bin"], str(target))

    assert (target / "a.txt").read_bytes() == b"hello minify\n"
    assert (target / "sub" / "b.bin").read_bytes() == b"BINARY\x00\x01\x02"
    assert _extracted_lines(add_text) == ["a.txt", "sub/b.bin"]


@needs_binary
def test_vpk_utils_extract_falls_back_when_the_helper_refuses(tmp_path):
    pak = _package(tmp_path)
    opened = vpk.open(str(pak))
    target = tmp_path / "out"

    with mock_patch("patch.vpk_utils.output.add_text") as add_text:
        vpk_utils.extract(opened, ["a.txt", "missing.txt"], str(target))

    # The Python reader announces every path it looks at and warns about the missing one.
    assert (target / "a.txt").read_bytes() == b"hello minify\n"
    assert _extracted_lines(add_text) == ["a.txt", "missing.txt"]


@needs_binary
def test_vpk_utils_extract_leaves_existing_files_alone(tmp_path):
    pak = _package(tmp_path)
    opened = vpk.open(str(pak))
    target = tmp_path / "out"
    target.mkdir()
    (target / "a.txt").write_bytes(b"local")

    with mock_patch("patch.vpk_utils.output.add_text") as add_text:
        vpk_utils.extract(opened, ["a.txt"], str(target))

    assert (target / "a.txt").read_bytes() == b"local"
    assert _extracted_lines(add_text) == []


def _section(path, offset, size):
    return path.read_bytes()[offset : offset + size]


def _header(path):
    import struct

    return struct.unpack("<7I", path.read_bytes()[:28])


@needs_binary
def test_helper_builds_an_archive_the_python_library_accepts(tmp_path):
    source = tmp_path / "tree"
    source.mkdir()
    (source / "a.txt").write_bytes(b"hello minify\n")
    (source / "b.bin").write_bytes(b"BINARY\x00\x01\x02")
    pak = tmp_path / "built_dir.vpk"

    assert vpk_native.pack(str(source), str(pak), 16) is True

    opened = vpk.open(str(pak))
    assert opened["a.txt"].read() == b"hello minify\n"
    assert opened["b.bin"].read() == b"BINARY\x00\x01\x02"
    assert opened.verify()


@needs_binary
def test_helper_writes_a_chunk_table_for_external_chunks(tmp_path):
    import hashlib
    import struct

    source = tmp_path / "tree"
    source.mkdir()
    (source / "a.bin").write_bytes(b"A" * 20)
    (source / "b.bin").write_bytes(b"B" * 20)
    pak = tmp_path / "chunks_dir.vpk"

    assert vpk_native.pack(str(source), str(pak), 20) is True

    _, _, tree_size, data_size, hash_size, _, _ = _header(pak)
    assert hash_size == 2 * 28
    table = _section(pak, 28 + tree_size + data_size, hash_size)
    for index, name in enumerate(["chunks_000.vpk", "chunks_001.vpk"]):
        record = table[index * 28 : (index + 1) * 28]
        archive, _, offset, length = struct.unpack_from("<HHII", record)
        assert (archive, offset, length) == (index, 0, 20)
        block = (tmp_path / name).read_bytes()[offset : offset + length]
        assert hashlib.md5(block).digest() == record[12:28]


@needs_binary
def test_helper_keeps_embedded_data_out_of_the_chunk_table(tmp_path):
    source = tmp_path / "tree"
    source.mkdir()
    (source / "a.bin").write_bytes(b"A" * 20)
    pak = tmp_path / "embedded_dir.vpk"

    assert vpk_native.pack(str(source), str(pak), None) is True

    _, _, _, data_size, hash_size, _, _ = _header(pak)
    assert data_size == 20
    assert hash_size == 0
    assert vpk.open(str(pak))["a.bin"].read() == b"A" * 20


@needs_binary
def test_helper_builds_the_entries_a_patch_hid(tmp_path, monkeypatch):
    """The hidden files are never written: the helper takes their content from the blank
    file the list names."""
    monkeypatch.setattr(vpk_native.base, "cache_dir", str(tmp_path / "cache"))
    (tmp_path / "cache").mkdir()
    source = tmp_path / "source"
    source.mkdir()
    (source / "kept.txt").write_bytes(b"real content")
    blank = tmp_path / "blank.vmat_c"
    blank.write_bytes(b"BLANK-VMAT")
    pak_path = str(tmp_path / "pak66_dir.vpk")

    assert vpk_native.pack(
        str(source),
        pak_path,
        None,
        {"materials/hidden/a.vmat_c": str(blank)},
    )

    pak = vpk.open(pak_path)
    assert pak["materials/hidden/a.vmat_c"].read() == b"BLANK-VMAT"
    assert pak["kept.txt"].read() == b"real content"
    pak.verify()


@needs_binary
def test_helper_dumps_a_whole_archive(tmp_path):
    """A dump is the helper's bulk extract, and it keeps the check_exists rule."""
    pak = _package(tmp_path)
    target = tmp_path / "out"

    assert vpk_native.extract(str(pak), str(target), []) is True
    assert (target / "a.txt").read_bytes() == b"hello minify\n"
    assert (target / "sub" / "b.bin").read_bytes() == b"BINARY\x00\x01\x02"

    (target / "a.txt").write_bytes(b"local")
    assert vpk_native.extract(str(pak), str(target), []) is True
    assert (target / "a.txt").read_bytes() == b"local"
    assert vpk_native.extract(str(pak), str(target), [], force=True) is True
    assert (target / "a.txt").read_bytes() == b"hello minify\n"


def test_list_paths_needs_a_binary(monkeypatch):
    monkeypatch.delenv("MINIFY_VPK_BIN", raising=False)
    monkeypatch.setattr(vpk_native, "binary_path", lambda: None)
    assert vpk_native.list_paths("pak.vpk") is None


def test_list_paths_reads_every_name_out_of_the_helper_s_columns(monkeypatch):
    monkeypatch.setattr(vpk_native, "binary_path", lambda: __file__)
    output = b"a/b.vtex_c 100 0a1b2c3d\nwith space/c.vmdl_c 20 deadbeef\n"
    with mock_patch("patch.vpk_native.subprocess.run") as run:
        run.return_value = MagicMock(returncode=0, stdout=output, stderr=b"")

        assert vpk_native.list_paths("pak.vpk") == ["a/b.vtex_c", "with space/c.vmdl_c"]
    assert run.call_args.args[0][1:] == ["list", "pak.vpk"]


def test_a_refused_list_falls_back_without_raising(monkeypatch):
    monkeypatch.setattr(vpk_native, "binary_path", lambda: __file__)
    with (
        mock_patch("patch.vpk_native.subprocess.run") as run,
        mock_patch("patch.vpk_native.log.write_warning") as warning,
    ):
        run.return_value = MagicMock(returncode=1, stdout=b"", stderr=b"not a pak")

        assert vpk_native.list_paths(__file__) is None
    assert "not a pak" in warning.call_args.args[0]


@needs_binary
def test_helper_lists_the_entries_of_an_archive(tmp_path):
    pak = _package(tmp_path)

    assert sorted(vpk_native.list_paths(str(pak))) == ["a.txt", "sub/b.bin"]
