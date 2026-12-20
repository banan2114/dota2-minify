"""Config reads and writes: no hidden writes, no lost keys."""

import importlib
import json
import threading

from core import config


def test_update_json_file_round_trips(tmp_path):
    path = tmp_path / "config.json"

    config.update_json_file(str(path), "theme", "dark")

    assert json.loads(path.read_text(encoding="utf-8")) == {"theme": "dark"}
    assert config.read_json_file(str(path))["theme"] == "dark"


def test_a_broken_config_file_reads_as_empty(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")

    assert config.read_json_file(str(path)) == {}


def test_parallel_writers_do_not_lose_keys(tmp_path):
    path = str(tmp_path / "config.json")

    def write(index):
        config.update_json_file(path, f"key{index}", index)

    threads = [threading.Thread(target=write, args=(index,)) for index in range(25)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert config.read_json_file(path) == {f"key{index}": index for index in range(25)}


def test_get_returns_the_default_without_writing_the_file(tmp_path, monkeypatch):
    """`get` used to store the default, turning a read into a read-modify-write."""
    saved = (config.get, config.set)
    reloaded = importlib.reload(config)
    try:
        monkeypatch.setattr(reloaded.base, "main_config_file_dir", str(tmp_path / "minify_config.json"))
        monkeypatch.setattr(reloaded.base, "settings_file_dir", str(tmp_path / "settings.json"))
        (tmp_path / "settings.json").write_text('[{"key": "theme", "default": "light"}]', encoding="utf-8")

        assert reloaded.get("theme") == "light"
        assert reloaded.get("never_set", "fallback") == "fallback"
        assert not (tmp_path / "minify_config.json").exists()
    finally:
        config.get, config.set = saved
