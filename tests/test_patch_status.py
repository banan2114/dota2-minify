"""Tests the patch-state reporting that the mods grid banner relies on."""

import sys
from pathlib import Path

import pytest

from core import base, constants
from patch import status


@pytest.fixture
def game(tmp_path, monkeypatch):
    """A fake Dota 2 install with one language folder and a steam.inf."""
    game_dir = tmp_path / "dota 2 beta" / "game"
    language_dir = game_dir / "dota_english"
    language_dir.mkdir(parents=True)
    steam_inf = game_dir / "dota" / "steam.inf"
    steam_inf.parent.mkdir(parents=True)
    steam_inf.write_text("ClientVersion=6420\n", encoding="utf-8")

    monkeypatch.setattr(constants, "dota_game_pak_path", str(game_dir / "dota" / "pak01_dir.vpk"))
    monkeypatch.setattr(constants, "dota_steam_inf_path", str(steam_inf))
    monkeypatch.setattr(constants, "minify_dota_possible_language_output_paths", [str(language_dir)])
    monkeypatch.setattr(status, "_candidate_directories", lambda: [str(language_dir)])
    monkeypatch.setattr(status, "count_enabled_mods", lambda: 3)

    cache = tmp_path / "cache" / "steam.inf"
    cache.parent.mkdir()
    monkeypatch.setattr(base, "dota_steam_inf_cache", str(cache))

    return game_dir, language_dir, cache


def _touch(path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("pak", encoding="utf-8")
    return str(path)


def test_a_stock_game_reports_an_unapplied_patch(game):
    game_dir, language_dir, _ = game
    _touch(language_dir / "pak01_dir.vpk")

    result = status.build_status(is_minify_pak=lambda path: False)

    assert result["game_found"] is True
    assert result["patched"] is False
    assert result["paks"] == 0
    assert result["enabled_mods"] == 3


def test_a_minify_pak_marks_the_patch_as_applied(game):
    _, language_dir, _ = game
    patched = _touch(language_dir / "pak02_dir.vpk")
    _touch(language_dir / "pak01_dir.vpk")

    result = status.build_status(is_minify_pak=lambda path: path == patched)

    assert result["patched"] is True
    assert result["paks"] == 1


def test_a_patched_maps_vpk_also_counts(game):
    _, language_dir, _ = game
    patched_maps = _touch(language_dir / "maps" / "dota.vpk")

    result = status.build_status(is_minify_pak=lambda path: path == patched_maps)

    assert result["paks"] == 1
    assert result["patched"] is True


def test_a_removed_game_is_not_reported_as_broken(game, monkeypatch):
    game_dir, _, _ = game
    missing = game_dir.parents[1] / "missing" / "dota 2 beta" / "game"
    monkeypatch.setattr(constants, "dota_game_pak_path", str(missing / "dota" / "pak01_dir.vpk"))

    result = status.build_status(is_minify_pak=lambda path: True)

    assert result["game_found"] is False
    assert result["patched"] is False
    assert result["paks"] == 0


def test_a_game_update_is_detected_from_the_cached_version(game):
    _, _, cache = game
    cache.write_text("ClientVersion=6410\n", encoding="utf-8")

    assert status.build_status(is_minify_pak=lambda path: False)["game_updated"] is True

    cache.write_text("ClientVersion=6420\n", encoding="utf-8")
    assert status.build_status(is_minify_pak=lambda path: False)["game_updated"] is False


def test_a_first_patch_run_is_not_a_game_update(game):
    _, _, cache = game
    assert not cache.exists()

    assert status.build_status(is_minify_pak=lambda path: False)["game_updated"] is False


def test_the_status_cache_is_reused_until_invalidated(monkeypatch):
    calls = []

    def fake_build(is_minify_pak=None):
        calls.append(1)
        return {"patched": bool(calls), "paks": 0, "game_found": True, "game_updated": False, "enabled_mods": 1}

    monkeypatch.setattr(status, "build_status", fake_build)
    status.invalidate()

    assert status.get_status() == status.get_status()
    assert len(calls) == 1

    status.invalidate()
    status.get_status()
    assert len(calls) == 2

    status.get_status(refresh=True)
    assert len(calls) == 3
