"""The game pak's file list: the text file a run reads, and what rebuilding it costs."""

from unittest.mock import patch as mock_patch

import pytest
from patch import vpk_native, vpk_utils


@pytest.fixture
def listing(tmp_path):
    """A listing file of our own, away from the real cache."""
    return tmp_path / "cache" / "gamepakcontents.txt"


@pytest.fixture
def said(monkeypatch):
    """What the run told the terminal, instead of a warning that ends a good patch."""
    with mock_patch.object(vpk_utils.output, "add_text") as add_text:
        yield add_text


def _no_python_parse(monkeypatch):
    """Any use of the Python parser is a test failure: the helper was supposed to answer."""
    monkeypatch.setattr(vpk_utils, "load_index", lambda pak: pytest.fail("the archive was parsed in Python"))


def test_a_rebuilt_list_is_written_once_and_read_back_without_touching_the_archive(monkeypatch, tmp_path, listing):
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["a/b.vtex_c", "c/d.vmdl_c"])

    first = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "version-1")
    assert list(first) == ["a/b.vtex_c", "c/d.vmdl_c"]

    _no_python_parse(monkeypatch)
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: pytest.fail("the helper was asked again"))
    second = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "version-1")

    assert list(second) == ["a/b.vtex_c", "c/d.vmdl_c"]
    assert listing.read_text(encoding="utf-8") == "a/b.vtex_c\nc/d.vmdl_c\n"


def test_the_helper_lists_the_archive_so_python_does_not_have_to(monkeypatch, tmp_path, listing):
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["a/b.vtex_c"])
    _no_python_parse(monkeypatch)

    index = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing))

    assert list(index) == ["a/b.vtex_c"]
    assert index._pak is None


def test_a_helper_that_declines_falls_back_to_the_python_parser(monkeypatch, tmp_path, listing):
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: None)
    monkeypatch.setattr(vpk_utils.vpk, "open", lambda path: _FakePak(["x/y.vtex_c"]))

    index = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing))

    assert list(index) == ["x/y.vtex_c"]


def test_a_list_written_for_another_install_says_which_stamp_went_stale(monkeypatch, tmp_path, listing, said):
    listing.parent.mkdir(parents=True)
    listing.write_text("old/a.vtex_c\n", encoding="utf-8")
    (tmp_path / "cache" / "gamepakcontents.txt.stamp").write_text("1:2:old-version", encoding="utf-8")
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["new/a.vtex_c"])

    index = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "new-version")

    assert list(index) == ["new/a.vtex_c"]
    message = said.call_args.args[0]
    assert "1:2:old-version" in message
    assert "new-version" in message


def test_a_list_that_is_merely_missing_is_rebuilt_quietly(monkeypatch, tmp_path, listing, said):
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["a/b.vtex_c"])

    vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing))

    assert not said.called


def test_a_version_that_ends_with_a_newline_is_the_same_version(monkeypatch, tmp_path, listing, said):
    """`steam.inf` may or may not end with a newline; the file list must not care.

    The stamp is written to a text file and read back trimmed, so a version carrying a
    newline never matched its own stamp: the list, and the pak lookups keyed on it, were
    rebuilt on every single run.
    """
    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["a/b.vtex_c"])
    vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "ClientVersion=1\nappID=570\n")

    rebooted = mock_patch.object(vpk_native, "list_paths", side_effect=AssertionError("rebuilt again"))
    with rebooted:
        index = vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "ClientVersion=1\nappID=570")

    assert list(index) == ["a/b.vtex_c"]
    assert not said.called


class _FakePak:
    """Just enough of a `vpk` archive for the parser path."""

    def __init__(self, paths):
        self._paths = list(paths)
        self.tree = {}

    def __iter__(self):
        return iter(self._paths)


def test_the_rebuild_is_reported_apart_from_reading_the_cache(monkeypatch, tmp_path, listing):
    """A cache that is rebuilt on every run has to be visible in the timing report."""
    from core import timing

    monkeypatch.setattr(vpk_native, "list_paths", lambda path: ["a/b.vtex_c"])
    timing.reset()
    with timing.phase("game pak index"):
        vpk_utils.open_game_pak(str(tmp_path / "pak01_dir.vpk"), str(listing), "v")

    report = "\n".join(timing.write_report(str(tmp_path / "timings.log")))
    assert "game pak index" in report
    assert "game pak index rebuild" in report
