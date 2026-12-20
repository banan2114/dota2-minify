"""Uninstall deletes what Minify wrote and nothing else."""

import pytest

from patch import unins


@pytest.fixture
def game_folder(tmp_path, monkeypatch):
    """One `game/dota_<lang>` folder, with the plugin and steam side effects stubbed."""
    folder = tmp_path / "dota_russian"
    folder.mkdir()

    monkeypatch.setattr(unins.constants, "minify_dota_possible_language_output_paths", [str(folder)])
    monkeypatch.setattr(unins.steam, "remove_minify_lang", lambda: None)
    monkeypatch.setattr(unins.steam, "restore_boot_language", lambda: None)
    monkeypatch.setattr(unins.registry, "get_plugins", list)
    monkeypatch.setattr(unins.helper, "bulk_exec_script", lambda *args, **kwargs: None)
    monkeypatch.setattr(unins.vpk_utils, "is_minify_pak", lambda path: "pak66" in path)
    return folder


def test_the_pak_and_its_chunks_go(game_folder):
    (game_folder / "pak66_dir.vpk").write_bytes(b"minify")
    (game_folder / "pak66_000.vpk").write_bytes(b"chunk")

    unins.uninstall()

    assert not (game_folder / "pak66_dir.vpk").exists()
    assert not (game_folder / "pak66_000.vpk").exists()


def test_a_pak_that_is_not_minify_s_stays(game_folder):
    (game_folder / "pak01_dir.vpk").write_bytes(b"steam")

    unins.uninstall()

    assert (game_folder / "pak01_dir.vpk").exists()


def test_wipe_keeps_a_folder_that_still_holds_steam_content(game_folder):
    (game_folder / "pak01_dir.vpk").write_bytes(b"steam")
    (game_folder / "pak66_dir.vpk").write_bytes(b"minify")

    unins.wipe()

    assert game_folder.is_dir()
    assert (game_folder / "pak01_dir.vpk").exists()
    assert not (game_folder / "pak66_dir.vpk").exists()


def test_wipe_drops_a_folder_minify_left_empty(game_folder):
    (game_folder / "pak66_dir.vpk").write_bytes(b"minify")

    unins.wipe()

    assert not game_folder.exists()
