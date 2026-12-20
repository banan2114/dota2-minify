"""Tests for the self-check of a freshly built pak.

A pak that lost files while being built looks like a working one from the outside: the
game keeps the old cosmetics and the user is left wondering why nothing changed.
"""

import pytest
import vpk
from patch import vpk_utils


def build_pak(tmp_path):
    """A small archive with a nested folder, plus the folder it was built from."""
    source = tmp_path / "staging"
    (source / "materials").mkdir(parents=True)
    (source / "materials" / "a.vmat_c").write_bytes(b"hello")
    (source / "root.txt").write_text("root", encoding="utf-8")

    pak_path = tmp_path / "pak66_dir.vpk"
    vpk.new(str(source)).save(str(pak_path))
    return source, pak_path


def test_a_complete_pak_passes(tmp_path):
    source, pak_path = build_pak(tmp_path)

    checked, missing, wrong_size, leftovers = vpk_utils.verify_pack(str(pak_path), str(source))

    assert checked == 2
    assert missing == []
    assert wrong_size == []
    assert leftovers == []


def test_a_file_that_never_made_it_into_the_pak_is_named(tmp_path):
    source, pak_path = build_pak(tmp_path)
    (source / "late.txt").write_text("late", encoding="utf-8")

    _, missing, _, _ = vpk_utils.verify_pack(str(pak_path), str(source))

    assert missing == ["late.txt"]


def test_a_truncated_entry_is_named(tmp_path):
    source, pak_path = build_pak(tmp_path)
    (source / "root.txt").write_text("root and then some", encoding="utf-8")

    _, _, wrong_size, _ = vpk_utils.verify_pack(str(pak_path), str(source))

    assert wrong_size and wrong_size[0].startswith("root.txt (")


def test_temporary_leftovers_are_named(tmp_path):
    source, pak_path = build_pak(tmp_path)
    (source / "half.vmat_c.tmp").write_bytes(b"partial")
    vpk.new(str(source)).save(str(pak_path))

    _, _, _, leftovers = vpk_utils.verify_pack(str(pak_path), str(source))

    assert leftovers == ["half.vmat_c.tmp"]


def test_an_unreadable_pak_raises_instead_of_passing(tmp_path):
    source, _ = build_pak(tmp_path)
    broken = tmp_path / "broken_dir.vpk"
    broken.write_bytes(b"not a vpk at all")

    with pytest.raises(RuntimeError):
        vpk_utils.verify_pack(str(broken), str(source))


def test_an_empty_pak_raises(tmp_path):
    source = tmp_path / "staging"
    source.mkdir()
    empty = tmp_path / "empty_dir.vpk"
    vpk.new(str(source)).save(str(empty))

    with pytest.raises(RuntimeError):
        vpk_utils.verify_pack(str(empty), str(source))


def test_remove_pak_family_leaves_the_neighbours_alone(tmp_path):
    family = [
        tmp_path / "pak66_dir.vpk",
        tmp_path / "pak66_000.vpk",
    ]
    neighbour = tmp_path / "pak01_dir.vpk"
    for path in [*family, neighbour]:
        path.write_bytes(b"x")

    vpk_utils.remove_pak_family(str(family[0]))

    assert not any(path.exists() for path in family)
    assert neighbour.exists()


def test_the_check_does_not_hold_a_handle_per_entry(tmp_path, monkeypatch):
    """`VPK.get_file()` keeps a file open per entry: thousands of them exhaust Windows."""

    def refuse(self, path):
        raise AssertionError("get_file() opens a handle per entry")

    source, pak_path = build_pak(tmp_path)
    monkeypatch.setattr(vpk.VPK, "get_file", refuse)

    checked, missing, wrong_size, leftovers = vpk_utils.verify_pack(str(pak_path), str(source))

    assert (checked, missing, wrong_size, leftovers) == (2, [], [], [])


def test_a_pak_that_cannot_be_opened_is_unverifiable_not_broken(tmp_path, monkeypatch):
    source, pak_path = build_pak(tmp_path)

    def no_descriptors(*args, **kwargs):
        raise OSError(24, "Too many open files")

    monkeypatch.setattr(vpk, "open", no_descriptors)

    with pytest.raises(vpk_utils.PackUnverifiable):
        vpk_utils.verify_pack(str(pak_path), str(source))
