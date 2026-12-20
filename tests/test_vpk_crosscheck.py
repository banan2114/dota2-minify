"""Cross-checks the Rust VPK helper against the Python library the app uses today.

The test only runs when a built `minify-vpk` binary is pointed at by
MINIFY_VPK_BIN, so a normal `pytest` run skips it.
"""

import json
import os
import subprocess
import zlib
from pathlib import Path

import pytest
import vpk

BINARY = os.environ.get("MINIFY_VPK_BIN", "")

# A missing binary is only tolerated when nobody asked for the cross-check: with the
# variable set, a wrong path has to fail instead of quietly skipping every test.
pytestmark = pytest.mark.skipif(
    not BINARY,
    reason="set MINIFY_VPK_BIN to a built minify-vpk binary",
)


def _run(*args):
    binary = Path(BINARY)
    assert binary.is_file(), f"no minify-vpk binary at {binary}"
    return subprocess.run([BINARY, *args], capture_output=True, text=True, check=False)


def _write_tree(root: Path) -> dict:
    files = {
        "a/b.txt": b"hello minify\n",
        "c/d/e.bin": b"BINARY\x00\x01\x02",
        "empty.dat": b"",
    }
    for name, data in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    return files


def _python_pak(tmp_path: Path) -> tuple:
    source = tmp_path / "source"
    files = _write_tree(source)
    pak = tmp_path / "python_dir.vpk"
    vpk.new(str(source)).save(str(pak))
    return pak, files


def test_lists_a_package_built_by_the_python_library(tmp_path):
    pak, files = _python_pak(tmp_path)

    result = _run("list", str(pak), "--json")

    assert result.returncode == 0, result.stderr
    entries = {item["path"]: item for item in json.loads(result.stdout)}
    assert set(entries) == set(files)
    for name, data in files.items():
        assert entries[name]["size"] == len(data)
        assert entries[name]["crc32"] == f"{zlib.crc32(data):08x}"


def test_extracts_a_package_built_by_the_python_library(tmp_path):
    pak, files = _python_pak(tmp_path)
    target = tmp_path / "extracted"

    result = _run("extract", str(pak), str(target))

    assert result.returncode == 0, result.stderr
    for name, data in files.items():
        assert (target / name).read_bytes() == data


# A version 2 package carries a 48-byte table of MD5 sums; the writer does not emit it
# yet, so the Python reader rejects what the crate builds. Drop the marker once it does.
@pytest.mark.xfail(reason="the writer does not emit the self hashes section yet")
def test_the_python_library_reads_a_package_built_by_rust(tmp_path):
    source = tmp_path / "tree"
    files = _write_tree(source)
    pak = tmp_path / "rust_dir.vpk"

    assert _run("create", str(source), str(pak)).returncode == 0

    opened = vpk.open(str(pak))
    assert {name: opened[name].read() for name in opened} == files
    assert opened.verify()


@pytest.mark.xfail(reason="the writer does not emit the self hashes section yet")
def test_chunked_packages_interoperate(tmp_path):
    source = tmp_path / "tree"
    files = _write_tree(source)
    pak = tmp_path / "chunked_dir.vpk"

    # The crate refuses to split a file across chunks, so the chunk has to hold
    # the largest file of the tree.
    result = _run("create", str(source), str(pak), "--chunk-size", "16")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "chunked_000.vpk").exists()

    opened = vpk.open(str(pak))
    assert {name: opened[name].read() for name in opened} == files
