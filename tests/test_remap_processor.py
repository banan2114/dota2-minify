"""Remapping references, one decompile at a time.

A remap rule is matched against the game's file list, and every file it names has to be
decompiled by Source2Viewer before the reference inside it can be rewritten - the same
program, started once per file, which is the slowest thing the mods stage does. The reads
of the game pak stay on the calling thread (the handle is shared with the rest of the run);
the decompiles are what go to the pool. Both halves are checked here.
"""

import json
import os

import pytest

from core import base, constants
from patch import remap_processor
import conditions


class Pak:
    """Just enough of the game pak: names to match, and the bytes behind them."""

    def __init__(self, files):
        self.files = files

    def __iter__(self):
        return iter(self.files)

    def get_file(self, path):
        data = self.files.get(path)
        if data is None:
            return None

        class Handle:
            def read(self):
                return data

        return Handle()


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    output = tmp_path / "out"
    output.mkdir()
    build = tmp_path / "build"
    build.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(constants, "minify_dota_compile_output_path", str(output))
    monkeypatch.setattr(base, "build_dir", str(build))
    # Decompiled sources are kept between runs; each test gets its own cache.
    monkeypatch.setattr(base, "cache_dir", str(cache))
    monkeypatch.setattr(conditions, "workshop_installed", True)
    monkeypatch.setattr(base, "is_win", False)
    return output, build


@pytest.fixture
def decompiled(monkeypatch):
    """Source2Viewer, replaced: writes what a decompile of the model would contain."""
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        destination = command[command.index("-o") + 1]
        with open(destination, "w", encoding="utf-8") as handle:
            handle.write('resource "old/path.vmdl" { ref "old/path.vmdl" }\n')

        class Result:
            returncode = 0
            stdout = b""

        return Result()

    monkeypatch.setattr(remap_processor.subprocess, "run", fake_run)
    return calls


def write_remap(tmp_path, rules):
    path = tmp_path / "remap.json"
    path.write_text(json.dumps(rules), encoding="utf-8")
    return str(path)


def test_every_matching_file_is_decompiled_and_rewritten(workspace, decompiled, tmp_path):
    _, build = workspace
    pak = Pak({f"models/tree_{index}.vmdl_c": b"old/path.vmdl" for index in range(3)})
    rules = {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert len(decompiled) == 3
    for index in range(3):
        rewritten = (build / f"models/tree_{index}.vmdl").read_text(encoding="utf-8")
        assert "new/path.vmdl" in rewritten
        assert "old/path.vmdl" not in rewritten


def test_the_temporary_compile_file_is_removed(workspace, decompiled, tmp_path):
    _, build = workspace
    pak = Pak({"models/tree_a.vmdl_c": b"old/path.vmdl"})

    remap_processor.process(
        write_remap(tmp_path, {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}), "mod", pak
    )

    assert not list(build.rglob("*_c"))


def test_a_file_without_the_reference_is_not_decompiled(workspace, decompiled, tmp_path):
    pak = Pak({"models/tree_a.vmdl_c": b"something else entirely"})

    remap_processor.process(
        write_remap(tmp_path, {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}), "mod", pak
    )

    assert decompiled == []


def test_a_failed_decompile_is_a_warning_not_the_end(workspace, monkeypatch, tmp_path):
    warnings = []
    monkeypatch.setattr(remap_processor.log, "write_warning", warnings.append)

    def failing_run(command, **kwargs):
        destination = command[command.index("-o") + 1]
        with open(destination, "w", encoding="utf-8") as handle:
            handle.write("untouched\n")

        class Result:
            returncode = 1
            stdout = b"no such resource"

        return Result()

    monkeypatch.setattr(remap_processor.subprocess, "run", failing_run)
    pak = Pak({"models/tree_a.vmdl_c": b"old/path.vmdl", "models/tree_b.vmdl_c": b"old/path.vmdl"})

    remap_processor.process(
        write_remap(tmp_path, {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}), "mod", pak
    )

    assert len(warnings) == 2
    assert all("Failed to decompile" in warning for warning in warnings)


def test_the_pak_is_not_read_from_a_worker(workspace, tmp_path, monkeypatch):
    """The pak handle is shared with the rest of the run, so the reads stay on the
    calling thread and only the decompiles are pooled."""
    import threading

    reader = threading.get_ident()
    reads = []

    class Watched(Pak):
        def get_file(self, path):
            reads.append(threading.get_ident())
            return super().get_file(path)

    def fake_run(command, **kwargs):
        destination = command[command.index("-o") + 1]
        with open(destination, "w", encoding="utf-8") as handle:
            handle.write("old/path.vmdl")

        class Result:
            returncode = 0
            stdout = b""

        return Result()

    monkeypatch.setattr(remap_processor.subprocess, "run", fake_run)
    pak = Watched({f"models/tree_{index}.vmdl_c": b"old/path.vmdl" for index in range(4)})

    remap_processor.process(
        write_remap(tmp_path, {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}), "mod", pak
    )

    assert reads and set(reads) == {reader}


@pytest.fixture
def unpacked(monkeypatch):
    """The native unpacker, replaced: records what it was asked for and writes the files."""
    import os

    calls = []

    def fake_extract(pak_path, target_dir, paths, **kwargs):
        calls.append(list(paths))
        for path in paths:
            local = os.path.join(target_dir, *path.split("/"))
            os.makedirs(os.path.dirname(local), exist_ok=True)
            with open(local, "wb") as handle:
                # Different bytes per entry, like the real assets: the decompile cache is
                # keyed by what the asset holds.
                handle.write(f'resource "{path}" {{ ref "old/path.vmdl" }}'.encode())
        return True

    monkeypatch.setattr(remap_processor.vpk_native, "extract", fake_extract)
    remap_processor._drop_scratch()
    return calls


def test_two_rules_share_one_unpack_of_the_game_pak(workspace, decompiled, unpacked, tmp_path):
    """Opening the game's pak costs about a second, so the rules' assets are unpacked together."""
    pak = Pak({"models/a.vmdl_c": b"a", "models/b.vmdl_c": b"b"})
    rules = {
        "models/a.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
        "models/b.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
    }

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert unpacked == [["models/a.vmdl_c", "models/b.vmdl_c"]]
    assert len(decompiled) == 2


def test_a_set_too_large_for_one_command_line_is_unpacked_rule_by_rule(
    workspace, decompiled, unpacked, tmp_path, monkeypatch
):
    monkeypatch.setattr(remap_processor, "MAX_BATCHED_UNPACK_CHARS", 30)
    pak = Pak({"models/a.vmdl_c": b"a", "models/b.vmdl_c": b"b"})
    rules = {
        "models/a.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
        "models/b.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
    }

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert unpacked == [["models/a.vmdl_c"], ["models/b.vmdl_c"]]
    assert len(decompiled) == 2


def test_an_asset_a_mod_already_staged_is_not_unpacked(workspace, decompiled, unpacked, tmp_path):
    output, _ = workspace
    staged = output / "models" / "a.vmdl_c"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b'resource "old/path.vmdl" { ref "old/path.vmdl" }')
    pak = Pak({"models/a.vmdl_c": b"the game's own copy", "models/b.vmdl_c": b"b"})
    rules = {
        "models/a.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
        "models/b.vmdl_c": {"old/path.vmdl": "new/path.vmdl"},
    }

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert unpacked == [["models/b.vmdl_c"]]
    assert len(decompiled) == 2


def test_a_decompiled_asset_is_not_decompiled_again(workspace, decompiled, tmp_path):
    """Source2Viewer takes a second or two per file; its output only depends on the bytes."""
    pak = Pak({"models/tree_a.vmdl_c": b"old/path.vmdl inside a compiled model"})
    rules = {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)
    first = len(decompiled)
    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert first == 1
    assert len(decompiled) == 1
    _, build = workspace
    assert "new/path.vmdl" in (build / "models" / "tree_a.vmdl").read_text(encoding="utf-8")


def test_a_changed_asset_is_decompiled_again(workspace, decompiled, tmp_path):
    rules = {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}

    remap_processor.process(write_remap(tmp_path, rules), "mod", Pak({"models/tree_a.vmdl_c": b"old/path.vmdl v1"}))
    remap_processor.process(write_remap(tmp_path, rules), "mod", Pak({"models/tree_a.vmdl_c": b"old/path.vmdl v2"}))

    assert len(decompiled) == 2


def test_a_decompile_that_failed_is_not_cached(workspace, tmp_path, monkeypatch):
    warnings = []
    monkeypatch.setattr(remap_processor.log, "write_warning", warnings.append)

    def failing_run(command, **kwargs):
        destination = command[command.index("-o") + 1]
        with open(destination, "w", encoding="utf-8") as handle:
            handle.write("partial\n")

        class Result:
            returncode = 1
            stdout = b"no such resource"

        return Result()

    monkeypatch.setattr(remap_processor.subprocess, "run", failing_run)
    pak = Pak({"models/tree_a.vmdl_c": b"old/path.vmdl in a model"})
    rules = {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}

    remap_processor.process(write_remap(tmp_path, rules), "mod", pak)

    assert warnings and "Failed to decompile" in warnings[0]
    assert not list((tmp_path / "cache" / "decompiled").rglob("*.txt"))


def test_a_warm_decompile_puts_back_the_files_that_came_with_the_model(workspace, monkeypatch, tmp_path):
    """A model arrives with the .dmx meshes it names, and the compile step reads them.

    Keeping only the model's text in the cache left the meshes out of the build on the
    second run, and the resource compiler stopped with "DMX file does not exist".
    """
    _, build = workspace
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        destination = command[command.index("-o") + 1]
        with open(destination, "w", encoding="utf-8") as handle:
            handle.write('resource "old/path.vmdl" { ref "old/path.vmdl" }\n')
        sibling = os.path.join(os.path.dirname(destination), "tree_a_model.dmx")
        with open(sibling, "w", encoding="utf-8") as handle:
            handle.write("mesh\n")

        class Result:
            returncode = 0
            stdout = b""

        return Result()

    monkeypatch.setattr(remap_processor.subprocess, "run", fake_run)
    pak = Pak({"models/tree_a.vmdl_c": b"old/path.vmdl in a compiled model"})
    rules = {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}
    remap_file = write_remap(tmp_path, rules)

    remap_processor.process(remap_file, "mod", pak)
    assert (build / "models" / "tree_a_model.dmx").exists()

    # A fresh build, the same game: the second run must restore the mesh as well.
    build.rename(tmp_path / "build-first-run")
    build.mkdir()
    remap_processor.process(remap_file, "mod", pak)

    assert len(calls) == 1
    assert (build / "models" / "tree_a_model.dmx").read_text(encoding="utf-8") == "mesh\n"
    assert "new/path.vmdl" in (build / "models" / "tree_a.vmdl").read_text(encoding="utf-8")


def test_the_decompiled_folder_is_not_kept_in_the_build(workspace, decompiled, tmp_path):
    """What the cache keeps is the decompile's own folder, not a copy inside the build."""
    _, build = workspace

    remap_processor.process(
        write_remap(tmp_path, {"models/tree_*.vmdl_c": {"old/path.vmdl": "new/path.vmdl"}}),
        "mod",
        Pak({"models/tree_a.vmdl_c": b"old/path.vmdl"}),
    )

    assert not (build / "decompile").exists()
    assert list(build.rglob("*.vmdl")) == [build / "models" / "tree_a.vmdl"]
