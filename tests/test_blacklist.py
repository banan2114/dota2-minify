"""Blanking files, the most repeated work of a patch run.

A directory rule names every file under it, two mods hide the same tree models, and the
shipped mods carry over a hundred such rules between them - so the same copy is asked for
again and again. Blanking is idempotent: the second copy is the same file. These tests keep
the run from doing it twice, and keep the answer (the file that ends up on disk) the same.
"""

import pytest

from core import base, constants, parallel
from patch import blacklist


@pytest.fixture(autouse=True)
def clean_state():
    blacklist.reset()
    yield
    blacklist.reset()


@pytest.fixture
def paths(tmp_path, monkeypatch):
    blanks = tmp_path / "blanks"
    blanks.mkdir()
    for extension in (".vmat_c", ".vmdl_c", ".txt"):
        (blanks / f"blank{extension}").write_bytes(b"" if extension == ".txt" else b"BLANK")
    output = tmp_path / "out"
    output.mkdir()

    monkeypatch.setattr(base, "blank_files_dir", str(blanks))
    monkeypatch.setattr(constants, "minify_dota_compile_output_path", str(output))
    return output


@pytest.fixture
def handed_over(monkeypatch):
    """Records what each call actually asks the pool to do."""
    calls = []

    def fake_run(function, items, what, workers=None):
        items = list(items)
        calls.append(items)
        for item in items:
            function(item)

    monkeypatch.setattr(parallel, "run_parallel", fake_run)
    return calls


def handed_over_paths(calls):
    """Flattens directory batches back into the blacklist paths they contain."""
    return [[line for _, entries in call for line, _, _ in entries] for call in calls]


def write_blacklist(tmp_path, name, lines):
    folder = tmp_path / name
    folder.mkdir()
    path = folder / "blacklist.txt"
    path.write_text("\n".join(lines) + "\n")
    return str(path)


def test_a_blanked_file_lands_on_disk(paths, handed_over):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert (paths / "materials" / "a.vmat_c").read_bytes() == b"BLANK"


def test_the_same_line_twice_is_one_copy(paths, handed_over):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c", "materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert handed_over_paths(handed_over) == [["materials/a.vmat_c"]]


def test_another_mod_blanking_the_same_file_is_not_work(paths, handed_over):
    first = write_blacklist(paths.parent, "one", ["materials/a.vmat_c"])
    second = write_blacklist(paths.parent, "two", ["materials/a.vmat_c"])

    blacklist.process(first, "one", (".vmat_c", ".vmdl_c", ".txt"))
    blacklist.process(second, "two", (".vmat_c", ".vmdl_c", ".txt"))

    assert handed_over_paths(handed_over)[1] == []


def test_a_new_run_blanks_again(paths, handed_over):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])
    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    blacklist.reset()
    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert handed_over_paths(handed_over) == [["materials/a.vmat_c"], ["materials/a.vmat_c"]]


def test_a_directory_rule_reaches_every_file(paths, handed_over, monkeypatch):
    monkeypatch.setattr(blacklist.pak_cache, "lookup", lambda line: ["materials/x/a.vmat_c", "materials/x/b.vmdl_c"])
    source = write_blacklist(paths.parent, "mod", [">>materials/x"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert sorted(handed_over_paths(handed_over)[0]) == ["materials/x/a.vmat_c", "materials/x/b.vmdl_c"]
    assert (paths / "materials" / "x" / "b.vmdl_c").read_bytes() == b"BLANK"


def test_large_directory_is_split_into_file_batches(paths, handed_over):
    lines = [f"materials/batch/{index}.vmat_c" for index in range(70)]
    source = write_blacklist(paths.parent, "mod", lines)

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert len(handed_over[0]) == 3
    assert sorted(handed_over_paths(handed_over)[0]) == sorted(lines)
    assert sum(1 for _ in (paths / "materials" / "batch").glob("*.vmat_c")) == len(lines)


def test_a_directory_creation_failure_warns_for_each_file(paths, handed_over, monkeypatch):
    warnings = []

    def fail_create_dirs(path):
        raise OSError(path)

    monkeypatch.setattr(blacklist.fs, "create_dirs", fail_create_dirs)
    monkeypatch.setattr(blacklist.log, "write_warning", warnings.append)
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c", "materials/b.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert len(warnings) == 2
    assert all("Blank file failed" in warning for warning in warnings)


def test_an_extension_with_no_blank_file_warns_once(paths, handed_over, monkeypatch):
    """A directory rule over a folder of files we ship no blank for would otherwise write
    the same warning once per file."""

    warnings = []
    monkeypatch.setattr(blacklist.log, "write_warning", warnings.append)
    monkeypatch.setattr(blacklist.pak_cache, "lookup", lambda line: [f"{line}/a.psd", f"{line}/b.psd"])
    source = write_blacklist(paths.parent, "mod", [">>materials/x"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert len(warnings) == 1
    assert "Invalid Extension" in warnings[0]


def test_the_blank_file_is_read_once_per_extension(paths, handed_over, monkeypatch):
    reads = []
    real_open = open

    def counting_open(path, mode="r", *args, **kwargs):
        if str(path).endswith(".vmat_c") and "blanks" in str(path):
            reads.append(path)
        return real_open(path, mode, *args, **kwargs)

    monkeypatch.setattr("builtins.open", counting_open)
    source = write_blacklist(paths.parent, "mod", [f"materials/{index}.vmat_c" for index in range(50)])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert len(reads) == 1, reads
    assert sum(1 for path in paths.rglob("*.vmat_c")) == 50
