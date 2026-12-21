"""Blanking files, the most repeated work of a patch run.

A directory rule names every file under it, two mods hide the same tree models, and the
shipped mods carry over a hundred such rules between them - so the same file is asked for
again and again. Blanking is idempotent: the second rule is a no-op. What a rule records
is the entry the pak has to carry, not a file on disk: thousands of blank copies cost more
to write, read and delete than the archive they end up in.
"""

import pytest

from core import base, constants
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


def write_blacklist(tmp_path, name, lines):
    folder = tmp_path / name
    folder.mkdir()
    path = folder / "blacklist.txt"
    path.write_text("\n".join(lines) + "\n")
    return str(path)


def test_a_blanked_file_becomes_an_entry_the_pak_carries(paths):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    blanks = blacklist.pak_blanks()
    assert list(blanks) == ["materials/a.vmat_c"]
    assert blanks["materials/a.vmat_c"].endswith("blank.vmat_c")
    assert not (paths / "materials" / "a.vmat_c").exists()


def test_the_same_line_twice_is_one_entry(paths):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c", "materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert list(blacklist.pak_blanks()) == ["materials/a.vmat_c"]


def test_another_mod_blanking_the_same_file_is_not_work(paths):
    first = write_blacklist(paths.parent, "one", ["materials/a.vmat_c"])
    second = write_blacklist(paths.parent, "two", ["materials/a.vmat_c"])

    blacklist.process(first, "one", (".vmat_c", ".vmdl_c", ".txt"))
    blacklist.process(second, "two", (".vmat_c", ".vmdl_c", ".txt"))

    assert list(blacklist.pak_blanks()) == ["materials/a.vmat_c"]


def test_a_new_run_blanks_again(paths):
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])
    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))
    blacklist.pak_blanks()["materials/a.vmat_c"] = "gone"

    blacklist.reset()
    assert blacklist.pak_blanks() == {}
    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert list(blacklist.pak_blanks()) == ["materials/a.vmat_c"]


def test_a_directory_rule_reaches_every_file(paths, monkeypatch):
    monkeypatch.setattr(blacklist.pak_cache, "lookup", lambda line: ["materials/x/a.vmat_c", "materials/x/b.vmdl_c"])
    source = write_blacklist(paths.parent, "mod", [">>materials/x"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert sorted(blacklist.pak_blanks()) == ["materials/x/a.vmat_c", "materials/x/b.vmdl_c"]


def test_a_staged_file_the_rule_hides_is_dropped(paths):
    """The mod shipped the file and then hid it: the entry has to win, not the copy."""
    staged = paths / "materials" / "a.vmat_c"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"a texture the mod brought itself")

    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])
    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert not staged.exists()
    assert list(blacklist.pak_blanks()) == ["materials/a.vmat_c"]


def test_an_extension_with_no_blank_file_warns_once(paths, monkeypatch):
    """A directory rule over a folder of files we ship no blank for would otherwise warn
    about the same missing blank once per file."""

    warnings = []
    monkeypatch.setattr(blacklist.log, "write_warning", warnings.append)
    monkeypatch.setattr(blacklist.pak_cache, "lookup", lambda line: [f"{line}/a.psd", f"{line}/b.psd"])
    source = write_blacklist(paths.parent, "mod", [">>materials/x"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert len(warnings) == 1
    assert "Invalid Extension" in warnings[0]
    assert blacklist.pak_blanks() == {}


def test_the_blank_file_of_each_extension_is_named_not_read(paths):
    """Nothing is copied, so nothing has to be opened: only the path is remembered."""
    source = write_blacklist(
        paths.parent, "mod", [f"materials/{index}.{ext}" for index, ext in enumerate(["vmat_c"] * 50)]
    )
    source_two = write_blacklist(paths.parent, "mod2", ["materials/b.vmdl_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))
    blacklist.process(source_two, "mod2", (".vmat_c", ".vmdl_c", ".txt"))

    blanks = blacklist.pak_blanks()
    assert len(blanks) == 51
    assert set(blanks.values()) == {
        str(paths.parent / "blanks" / "blank.vmat_c"),
        str(paths.parent / "blanks" / "blank.vmdl_c"),
    }


def test_a_staged_copy_of_a_hidden_file_is_removed(paths):
    staged = paths / "materials" / "a.vmat_c"
    staged.parent.mkdir(parents=True)
    staged.write_bytes(b"a mod staged this before the rule hid it")
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert not staged.exists()
    assert "materials/a.vmat_c" in blacklist.pak_blanks()


def test_a_file_beside_a_hidden_one_is_left_alone(paths):
    """The unstage step lists directories; it may only drop the paths this run blanked."""
    keeper = paths / "materials" / "keep.vmat_c"
    hidden = paths / "materials" / "a.vmat_c"
    keeper.parent.mkdir(parents=True)
    keeper.write_bytes(b"a mod that came later")
    hidden.write_bytes(b"staged before the rule")
    source = write_blacklist(paths.parent, "mod", ["materials/a.vmat_c"])

    blacklist.process(source, "mod", (".vmat_c", ".vmdl_c", ".txt"))

    assert keeper.read_bytes() == b"a mod that came later"
    assert not hidden.exists()
