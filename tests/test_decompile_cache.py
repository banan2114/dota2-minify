"""The cache that keeps Source2Viewer's answers between patch runs."""

import os
import time

from core import base
from patch import decompile_cache


def use_cache(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir(exist_ok=True)
    monkeypatch.setattr(base, "cache_dir", str(cache))
    monkeypatch.setattr(decompile_cache.constants, "s2v_exec_path", str(tmp_path / "s2v"))
    return cache


def test_a_decompiled_source_round_trips(tmp_path, monkeypatch):
    use_cache(tmp_path, monkeypatch)
    key = decompile_cache.key("models/a.vmdl_c", b"compiled bytes", "tool")

    assert decompile_cache.read_source(key) is None
    decompile_cache.write_source(key, "resource { }")
    assert decompile_cache.read_source(key) == "resource { }"


def test_the_same_asset_and_tool_is_the_same_key(tmp_path, monkeypatch):
    """Every part of the key changes the answer, so every part has to move the key."""
    use_cache(tmp_path, monkeypatch)
    base_key = decompile_cache.key("models/a.vmdl_c", b"bytes", "tool")

    assert base_key == decompile_cache.key("models/a.vmdl_c", b"bytes", "tool")
    assert base_key != decompile_cache.key("models/b.vmdl_c", b"bytes", "tool")
    assert base_key != decompile_cache.key("models/a.vmdl_c", b"other bytes", "tool")
    assert base_key != decompile_cache.key("models/a.vmdl_c", b"bytes", "newer tool")


def test_a_decompile_output_folder_is_stored_and_restored(tmp_path, monkeypatch):
    use_cache(tmp_path, monkeypatch)
    staging = tmp_path / "staging"
    (staging / "materials").mkdir(parents=True)
    (staging / "materials" / "a.vmat").write_text("a", encoding="utf-8")
    (staging / "root.xml").write_text("xml", encoding="utf-8")
    key = decompile_cache.key("pak", "list")

    decompile_cache.store_tree(key, str(staging))
    restored = tmp_path / "restored"
    restored.mkdir()

    assert decompile_cache.read_tree(key, str(restored))
    assert (restored / "materials" / "a.vmat").read_text(encoding="utf-8") == "a"
    assert (restored / "root.xml").read_text(encoding="utf-8") == "xml"


def test_a_half_written_tree_is_not_restored(tmp_path, monkeypatch):
    """A run cancelled while filling the cache must not hand back a partial build."""
    use_cache(tmp_path, monkeypatch)
    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / "a.vmat").write_text("a", encoding="utf-8")
    (staging / "b.vmat").write_text("b", encoding="utf-8")
    key = decompile_cache.key("pak", "list")
    decompile_cache.store_tree(key, str(staging))

    entry = os.path.join(decompile_cache.cache_dir(), "tree", key[:2], key[2:])
    os.remove(os.path.join(entry, "files", "b.vmat"))

    target = tmp_path / "target"
    target.mkdir()
    assert not decompile_cache.read_tree(key, str(target))
    assert not list(target.rglob("*"))


def test_an_empty_decompile_stores_nothing(tmp_path, monkeypatch):
    use_cache(tmp_path, monkeypatch)
    staging = tmp_path / "staging"
    staging.mkdir()

    key = decompile_cache.key("pak", "list")
    decompile_cache.store_tree(key, str(staging))

    assert not decompile_cache.read_tree(key, str(tmp_path))
    assert not list((tmp_path / "cache").rglob(decompile_cache.MANIFEST))


def test_pruning_drops_entries_from_old_runs(tmp_path, monkeypatch):
    use_cache(tmp_path, monkeypatch)
    key = decompile_cache.key("models/a.vmdl_c", b"bytes", "tool")
    decompile_cache.write_source(key, "resource { }")
    entry = os.path.join(decompile_cache.cache_dir(), "source", key[:2], key[2:])
    old = time.time() - 40 * 86400
    os.utime(os.path.join(entry, "source.txt"), (old, old))
    os.utime(entry, (old, old))

    decompile_cache.prune(max_age_days=30)

    assert decompile_cache.read_source(key) is None
