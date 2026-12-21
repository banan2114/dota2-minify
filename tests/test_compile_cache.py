"""Keeping what `resourcecompiler` made of a source, so a warm patch can skip it."""

import os

import pytest
from core import base, constants
from patch import compile_cache


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(base, "cache_dir", str(cache))
    monkeypatch.setattr(constants, "dota_resource_compiler_path", str(tmp_path / "resourcecompiler.exe"))
    (tmp_path / "resourcecompiler.exe").write_bytes(b"compiler")
    return tmp_path


def stage(root, files):
    """Writes {relative path: bytes} under `root` and returns the folder as a string."""
    root = root if hasattr(root, "mkdir") else root
    for relative, content in files.items():
        path = os.path.join(str(root), relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(content)
    return str(root)


COMPILED_EXTENSIONS = (".vmdl", ".vmat", ".vtex", ".vpcf", ".vdata")


def compile_it(input_dir, output_dir):
    """Stands in for the compiler: a source it understands becomes a `_c` file next to it."""
    for folder, _, names in os.walk(input_dir):
        for name in names:
            if name.endswith(compile_cache.COMPILED_SUFFIX) or not name.endswith(COMPILED_EXTENSIONS):
                continue
            source = os.path.join(folder, name)
            relative = os.path.relpath(source, input_dir)
            target = os.path.join(output_dir, relative + compile_cache.COMPILED_SUFFIX)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(b"compiled:" + open(source, "rb").read())


def test_a_compiled_source_is_not_compiled_again(tmp_path):
    """The whole point: the second run restores the answer and takes the source away."""
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"old/path.vmdl"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)

    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 1

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"old/path.vmdl"})
    second_output = stage(tmp_path / "game2", {})

    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 1
    with open(os.path.join(second_output, "models", "tree_a.vmdl_c"), "rb") as handle:
        assert handle.read() == b"compiled:old/path.vmdl"
    assert not os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl"))
    assert compile_cache.pending(second_input) == 0


def test_a_changed_source_is_compiled_again(tmp_path):
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"version one"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"version two"})
    second_output = stage(tmp_path / "game2", {})

    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 0
    assert compile_cache.pending(second_input) == 1


def test_a_model_is_compiled_again_when_the_meshes_beside_it_change(tmp_path):
    """A model names its .dmx meshes; the compiler reads them, so they belong to the key."""
    input_dir = stage(
        tmp_path / "content",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh-one"},
    )
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh-two-longer"},
    )
    second_output = stage(tmp_path / "game2", {})

    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 0


def test_a_source_the_compiler_made_nothing_of_is_not_kept(tmp_path):
    input_dir = stage(tmp_path / "content", {"sound/a.vsndevts": b"not a compiled source"})
    output_dir = stage(tmp_path / "game", {})

    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 0


def test_files_a_mod_brought_already_compiled_are_not_touched(tmp_path):
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"model"})
    output_dir = stage(tmp_path / "game", {"models/from_mod.vmdl_c": b"shipped by a mod"})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"model"})
    second_output = stage(tmp_path / "game2", {"models/from_mod.vmdl_c": b"shipped by a mod"})
    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 1
    # Restoring the compiled model wrote over nothing that a mod had put there.
    with open(os.path.join(second_output, "models", "from_mod.vmdl_c"), "rb") as handle:
        assert handle.read() == b"shipped by a mod"


def test_a_newer_compiler_compiles_again(tmp_path, monkeypatch):
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"model"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"model"})
    second_output = stage(tmp_path / "game2", {})

    monkeypatch.setattr(constants, "dota_resource_compiler_path", str(tmp_path / "newer.exe"))
    (tmp_path / "newer.exe").write_bytes(b"a newer compiler")

    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 0


def test_a_source_too_large_to_hash_is_compiled_every_run(tmp_path, monkeypatch):
    monkeypatch.setattr(compile_cache, "MAX_SOURCE_BYTES", 4)
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"a model bigger than four bytes"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)

    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 0
    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"a model bigger than four bytes"})
    assert compile_cache.restore(compile_cache.scan(second_input), stage(tmp_path / "game2", {})) == 0


def test_a_half_written_entry_is_not_restored(tmp_path):
    import shutil

    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"model"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    for entry in (tmp_path / "cache" / compile_cache.ROOT).rglob("files"):
        shutil.rmtree(entry)

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"model"})
    assert compile_cache.restore(compile_cache.scan(second_input), stage(tmp_path / "game2", {})) == 0


def test_old_entries_are_pruned(tmp_path):
    import time

    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"model"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    old = time.time() - 40 * 86400
    for entry in (tmp_path / "cache" / compile_cache.ROOT).rglob("manifest.txt"):
        os.utime(entry, (old, old))
    for entry in (tmp_path / "cache" / compile_cache.ROOT).rglob("*"):
        if entry.is_dir():
            os.utime(entry, (old, old))

    compile_cache.prune()

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"model"})
    assert compile_cache.restore(compile_cache.scan(second_input), stage(tmp_path / "game2", {})) == 0


def test_the_meshes_beside_a_model_stay_for_the_compiler(tmp_path):
    """Only sources whose compiled file was restored leave the input.

    A `.dmx` produces nothing on its own, so it is handed to the compiler again - it costs a
    scan, not a compile, and keeping it is what tells a model what to read.
    """
    input_dir = stage(
        tmp_path / "content",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh"},
    )
    output_dir = stage(tmp_path / "game", {})
    for relative in ("models/tree_a.vmdl",):
        target = os.path.join(output_dir, relative + compile_cache.COMPILED_SUFFIX)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as handle:
            handle.write(b"compiled")
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh"},
    )
    second_output = stage(tmp_path / "game2", {})

    assert compile_cache.restore(compile_cache.scan(second_input), second_output) == 1
    assert not os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl"))
    assert os.path.exists(os.path.join(second_input, "models", "tree_a_model.dmx"))
    assert compile_cache.pending(second_input) == 1
