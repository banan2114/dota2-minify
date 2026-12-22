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

    sources = compile_cache.scan(second_input)
    assert compile_cache.restore(sources, second_output) == 1
    with open(os.path.join(second_output, "models", "tree_a.vmdl_c"), "rb") as handle:
        assert handle.read() == b"compiled:old/path.vmdl"
    assert not os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl"))
    assert compile_cache.pending(sources) == 0


def test_a_changed_source_is_compiled_again(tmp_path):
    input_dir = stage(tmp_path / "content", {"models/tree_a.vmdl": b"version one"})
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(tmp_path / "content2", {"models/tree_a.vmdl": b"version two"})
    second_output = stage(tmp_path / "game2", {})

    sources = compile_cache.scan(second_input)
    assert compile_cache.restore(sources, second_output) == 0
    assert compile_cache.pending(sources) == 1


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

    A `.dmx` produces nothing on its own, so it stays in the input for the compiler to read
    when a model beside it does need compiling - but once a compile has made nothing of it,
    that answer is kept: a warm run restores the model and no longer starts the compiler
    just to scan the mesh again, which is what most of a warm compile cost.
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

    sources = compile_cache.scan(second_input)
    assert compile_cache.restore(sources, second_output) == 1
    assert not os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl"))
    assert os.path.exists(os.path.join(second_input, "models", "tree_a_model.dmx"))
    assert compile_cache.pending(sources) == 0


def test_a_compilable_source_that_produced_nothing_is_not_forgotten(tmp_path):
    """No output from a known compilable extension means a failed compile, not an inert file.

    Marking it inert would take the source out of every later compile: the model would
    silently stop reaching the pak.
    """
    input_dir = stage(tmp_path / "content", {"materials/tree_a.vmat": b"material"})
    output_dir = stage(tmp_path / "game", {})

    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 0

    second_input = stage(tmp_path / "content2", {"materials/tree_a.vmat": b"material"})
    assert compile_cache.pending(compile_cache.scan(second_input)) == 1


def test_a_file_copied_through_is_put_back_without_the_compiler(tmp_path):
    """The compiler passes some files unchanged; a warm run copies those itself."""
    files = {"models/tree_a.vmdl": b"model", "data/notes.txt": b"plain text"}
    input_dir = stage(tmp_path / "content", files)
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    # What the real compiler does with a file it does not compile but copies through.
    os.makedirs(os.path.join(output_dir, "data"))
    with open(os.path.join(output_dir, "data", "notes.txt"), "wb") as handle:
        handle.write(b"plain text")

    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 1

    second_input = stage(tmp_path / "content2", files)
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 1
    assert compile_cache.pending(sources) == 0
    assert compile_cache.copy_throughs(sources, second_input, second_output) == 1
    with open(os.path.join(second_output, "data", "notes.txt"), "rb") as handle:
        assert handle.read() == b"plain text"


def test_a_compiled_file_a_mod_shipped_is_copied_through(tmp_path):
    """An already-compiled file in the input reaches the output even when nothing compiles."""
    input_dir = stage(
        tmp_path / "content",
        {"models/tree_a.vmdl": b"model", "models/from_mod.vmdl_c": b"shipped by a mod"},
    )
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model", "models/from_mod.vmdl_c": b"shipped by a mod"},
    )
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 1
    assert compile_cache.pending(sources) == 0
    compile_cache.copy_throughs(sources, second_input, second_output)

    with open(os.path.join(second_output, "models", "from_mod.vmdl_c"), "rb") as handle:
        assert handle.read() == b"shipped by a mod"


def test_a_model_is_compiled_again_when_a_mesh_changes_under_it(tmp_path):
    """Companions ride in the key by content, not size alone.

    A mesh rewritten at exactly the same length used to restore what the old mesh made of
    the model. The scan hashes the neighbours now, so the model is compiled again.
    """
    input_dir = stage(
        tmp_path / "content",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh-one"},
    )
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh-two"},
    )
    second_output = stage(tmp_path / "game2", {})

    sources = compile_cache.scan(second_input)
    assert compile_cache.restore(sources, second_output) == 0
    # The model and the changed mesh itself: its inert note was for the old mesh's bytes.
    assert compile_cache.pending(sources) == 2


def _model_with_mesh(tmp_path, model, mesh):
    """A first compile that made the model and nothing of its mesh: the mesh is inert."""
    input_dir = stage(
        tmp_path / "content",
        {"models/tree_a.vmdl": model, "models/tree_a_model.dmx": mesh},
    )
    output_dir = stage(tmp_path / "game", {})
    target = os.path.join(output_dir, "models", "tree_a.vmdl_c")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as handle:
        handle.write(b"compiled")
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)
    return output_dir


def test_inert_meshes_leave_the_input_with_their_restored_model(tmp_path):
    """The compiler scans its whole input first: a restored model's meshes go with it."""
    _model_with_mesh(tmp_path, b"model", b"mesh")

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model", "models/tree_a_model.dmx": b"mesh"},
    )
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 1
    assert compile_cache.trim_input(sources, second_input, second_output) == 1
    assert not os.path.exists(os.path.join(second_input, "models", "tree_a_model.dmx"))
    assert compile_cache.pending(sources) == 0


def test_inert_meshes_stay_when_their_model_still_needs_compiling(tmp_path):
    """A mesh is only read while compiling its model: pending models keep theirs."""
    _model_with_mesh(tmp_path, b"model", b"mesh")

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model changed", "models/tree_a_model.dmx": b"mesh"},
    )
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 0
    assert compile_cache.trim_input(sources, second_input, second_output) == 0
    assert os.path.exists(os.path.join(second_input, "models", "tree_a_model.dmx"))
    assert os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl"))


def test_a_copy_through_leaves_the_input_even_when_something_compiles(tmp_path):
    """Copy-throughs are put in the output by the patch itself, compiler run or not."""
    files = {"models/tree_a.vmdl": b"model", "data/notes.txt": b"plain text"}
    input_dir = stage(tmp_path / "content", files)
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    os.makedirs(os.path.join(output_dir, "data"))
    with open(os.path.join(output_dir, "data", "notes.txt"), "wb") as handle:
        handle.write(b"plain text")
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model changed", "data/notes.txt": b"plain text"},
    )
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 0
    assert compile_cache.trim_input(sources, second_input, second_output) == 1
    assert not os.path.exists(os.path.join(second_input, "data", "notes.txt"))
    assert compile_cache.pending(sources) == 1
    with open(os.path.join(second_output, "data", "notes.txt"), "rb") as handle:
        assert handle.read() == b"plain text"


def test_a_shipped_compiled_file_leaves_the_input_once_its_source_is_restored(tmp_path):
    files = {"models/tree_a.vmdl": b"model", "models/from_mod.vmdl_c": b"shipped by a mod"}
    input_dir = stage(tmp_path / "content", files)
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(tmp_path / "content2", files)
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 1
    assert compile_cache.trim_input(sources, second_input, second_output) == 1
    assert not os.path.exists(os.path.join(second_input, "models", "from_mod.vmdl_c"))
    with open(os.path.join(second_output, "models", "from_mod.vmdl_c"), "rb") as handle:
        assert handle.read() == b"shipped by a mod"


def test_a_shipped_compiled_file_stays_while_its_source_compiles(tmp_path):
    """Which of a pending source and a shipped compiled file wins is the compiler's call."""
    files = {"models/tree_a.vmdl": b"model", "models/tree_a.vmdl_c": b"shipped by a mod"}
    input_dir = stage(tmp_path / "content", files)
    output_dir = stage(tmp_path / "game", {})
    compile_it(input_dir, output_dir)
    compile_cache.collect(compile_cache.scan(input_dir), output_dir)

    second_input = stage(
        tmp_path / "content2",
        {"models/tree_a.vmdl": b"model changed", "models/tree_a.vmdl_c": b"shipped by a mod"},
    )
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 0
    assert compile_cache.trim_input(sources, second_input, second_output) == 0
    assert os.path.exists(os.path.join(second_input, "models", "tree_a.vmdl_c"))


def test_sources_the_compiler_renames_are_cached_under_their_real_names(tmp_path):
    """`.css` compiles to `.vcss_c`, not `.css_c`: that output was never found, so those
    sources were recompiled on every run while the rest of the tree came from the cache.
    """
    renames = {".css": ".vcss_c", ".xml": ".vxml_c", ".png": ".vtex_c"}
    files = {
        "panorama/styles/dashboard.css": b"css body",
        "panorama/layout/menu.xml": b"<xml/>",
        "materials/icon.png": b"png bytes",
        "models/tree_a.vmdl": b"model",
    }
    input_dir = stage(tmp_path / "content", files)
    output_dir = stage(tmp_path / "game", {})

    def renaming_compile():
        for folder, _, names in os.walk(input_dir):
            for name in names:
                source = os.path.join(folder, name)
                relative = os.path.relpath(source, input_dir)
                stem, ext = os.path.splitext(relative)
                produced = os.path.join(output_dir, stem + renames.get(ext, ext + "_c"))
                os.makedirs(os.path.dirname(produced), exist_ok=True)
                with open(produced, "wb") as handle:
                    handle.write(b"compiled:" + open(source, "rb").read())

    renaming_compile()
    assert compile_cache.collect(compile_cache.scan(input_dir), output_dir) == 4

    second_input = stage(tmp_path / "content2", files)
    second_output = stage(tmp_path / "game2", {})
    sources = compile_cache.scan(second_input)

    assert compile_cache.restore(sources, second_output) == 4
    assert compile_cache.pending(sources) == 0
    for expected in (
        "panorama/styles/dashboard.vcss_c",
        "panorama/layout/menu.vxml_c",
        "materials/icon.vtex_c",
        "models/tree_a.vmdl_c",
    ):
        assert os.path.isfile(os.path.join(second_output, expected)), expected
