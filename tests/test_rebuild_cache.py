"""Keeping the last good patch's fingerprint, so an unchanged run can keep its pak."""

import json
import os
import time
from pathlib import Path

import pytest
from core import base
from patch import rebuild_cache

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def workspace(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()
    monkeypatch.setattr(base, "cache_dir", str(cache))
    return tmp_path


def make_mod(root):
    (root / "files").mkdir(parents=True, exist_ok=True)
    (root / "blacklist.txt").write_bytes(b"hide this\n")
    (root / "files" / "thing.vtex_c").write_bytes(b"bytes one")
    return str(root)


def make_pak(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pak66_dir.vpk").write_bytes(b"directory")
    (folder / "pak66_000.vpk").write_bytes(b"chunk zero")
    (folder / "pak66_001.vpk").write_bytes(b"chunk one")
    # Not part of this pak family: another number's chunk and a stray file.
    (folder / "pak67_000.vpk").write_bytes(b"other")
    (folder / "pak66_backup.vpk").write_bytes(b"stray")
    return str(folder / "pak66_dir.vpk")


def test_the_fingerprint_sees_a_mod_change(tmp_path):
    mod = make_mod(tmp_path / "mod")
    first = rebuild_cache.fingerprint({"v": 1}, [mod])

    assert rebuild_cache.fingerprint({"v": 1}, [mod]) == first

    (tmp_path / "mod" / "files" / "thing.vtex_c").write_bytes(b"bytes two")
    assert rebuild_cache.fingerprint({"v": 1}, [mod]) != first


def test_the_fingerprint_ignores_timestamps_and_bytecode(tmp_path):
    mod = make_mod(tmp_path / "mod")
    first = rebuild_cache.fingerprint({"v": 1}, [mod])

    target = tmp_path / "mod" / "blacklist.txt"
    later = time.time() + 3600
    os.utime(target, (later, later))
    cache_dir = tmp_path / "mod" / "__pycache__"
    cache_dir.mkdir()
    (cache_dir / "script.cpython-311.pyc").write_bytes(b"compiled noise")

    assert rebuild_cache.fingerprint({"v": 1}, [mod]) == first


def test_the_fingerprint_sees_a_settings_change(tmp_path):
    mod = make_mod(tmp_path / "mod")

    assert rebuild_cache.fingerprint({"v": 1}, [mod]) != rebuild_cache.fingerprint({"v": 2}, [mod])


def test_a_recorded_pak_matches_until_it_changes(tmp_path):
    pak = make_pak(tmp_path / "out")
    rebuild_cache.record("digest", pak)

    assert rebuild_cache.matches("digest", pak)
    assert not rebuild_cache.matches("someone elses digest", pak)

    (tmp_path / "out" / "pak66_001.vpk").write_bytes(b"chunk one, edited")
    assert not rebuild_cache.matches("digest", pak)


def test_a_missing_chunk_is_not_a_match(tmp_path):
    pak = make_pak(tmp_path / "out")
    rebuild_cache.record("digest", pak)

    os.remove(tmp_path / "out" / "pak66_000.vpk")

    assert not rebuild_cache.matches("digest", pak)


def test_invalidate_forgets_the_last_patch(tmp_path):
    pak = make_pak(tmp_path / "out")
    rebuild_cache.record("digest", pak)

    rebuild_cache.invalidate()

    assert not rebuild_cache.matches("digest", pak)


def test_nothing_recorded_matches_nothing(tmp_path):
    pak = make_pak(tmp_path / "out")

    assert not rebuild_cache.matches("digest", pak)


def test_the_force_rebuild_setting_is_offered():
    schema = json.loads((ROOT / "Minify" / "bin" / "settings.json").read_text(encoding="utf-8"))

    assert any(item.get("key") == "force_rebuild" for item in schema)


def test_a_kept_pak_is_decided_before_the_game_index_is_read():
    """The skip must not pay for the listing it never walks the mods against."""
    source = (ROOT / "Minify" / "patch" / "__init__.py").read_text(encoding="utf-8")

    assert source.index('timing.phase("rebuild check")') < source.index('timing.phase("game pak index")')


def test_present_tracks_the_recorded_pak(tmp_path):
    pak = make_pak(tmp_path / "out")

    assert not rebuild_cache.present(pak)

    rebuild_cache.record("digest", pak)
    assert rebuild_cache.present(pak)

    (tmp_path / "out" / "pak66_000.vpk").write_bytes(b"chunk zero, edited")
    assert not rebuild_cache.present(pak)


def test_present_is_false_without_a_record(tmp_path):
    pak = make_pak(tmp_path / "out")

    assert not rebuild_cache.present(pak)
