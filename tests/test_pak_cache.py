"""Tests for the pak lookup cache that keeps blacklist rules from re-running ripgrep."""

import json
import os

import pytest
from core import base
from patch import pak_cache


class FakeSearch:
    """Stands in for ripgrep, remembering what it was asked."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, command, **kwargs):
        self.calls.append(command)

        class Result:
            def __init__(self, stdout):
                self.stdout = stdout
                self.returncode = 0

        pattern = command[-2]
        return Result("\n".join(self.answers.get(pattern, [])))


@pytest.fixture
def contents(tmp_path, monkeypatch):
    """A pak contents list and a cache file of our own, away from the real cache."""
    listing = tmp_path / "gamepakcontents.txt"
    listing.write_text("sound/vo/a.vsnd_c\nsound/vo/b.vsnd_c\n", encoding="utf-8")
    monkeypatch.setattr(base, "gamepakcontents_file_dir", str(listing))
    monkeypatch.setattr(pak_cache, "PAK_LOOKUPS_FILE", str(tmp_path / "cache" / "pak_lookups.json"))
    monkeypatch.setattr(base, "cache_dir", str(tmp_path / "cache"))
    pak_cache.reset()
    yield listing, tmp_path / "cache" / "pak_lookups.json"
    pak_cache.reset()


def test_a_miss_is_searched_once_and_reused(contents, monkeypatch):
    search = FakeSearch({"sound/vo": ["sound/vo/a.vsnd_c", "sound/vo/b.vsnd_c"]})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    first = pak_cache.lookup("sound/vo")
    second = pak_cache.lookup("sound/vo")

    assert first == ["sound/vo/a.vsnd_c", "sound/vo/b.vsnd_c"]
    assert second == first
    assert len(search.calls) == 1


def test_the_next_run_reads_the_cache_instead_of_searching(contents, monkeypatch):
    listing, cache_file = contents
    search = FakeSearch({"sound/vo": ["sound/vo/a.vsnd_c"]})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    pak_cache.lookup("sound/vo")
    pak_cache.flush()
    pak_cache.reset()

    assert pak_cache.lookup("sound/vo") == ["sound/vo/a.vsnd_c"]
    assert len(search.calls) == 1
    assert json.loads(cache_file.read_text(encoding="utf-8"))["lookups"]["sound/vo"] == ["sound/vo/a.vsnd_c"]


def test_a_rewritten_pak_list_invalidates_the_cache(contents, monkeypatch):
    listing, cache_file = contents
    search = FakeSearch({"sound/vo": ["sound/vo/a.vsnd_c"]})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    pak_cache.lookup("sound/vo")
    pak_cache.flush()

    # A Dota update rewrites the list: the stored answers are from the previous one.
    listing.write_text("sound/vo/c.vsnd_c\n", encoding="utf-8")
    os.utime(str(listing), (1_000_000, 1_000_000))
    pak_cache.reset()

    pak_cache.lookup("sound/vo")
    assert len(search.calls) == 2


def test_a_broken_cache_file_is_rebuilt_instead_of_crashing(contents, monkeypatch):
    _, cache_file = contents
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text("{not json", encoding="utf-8")
    search = FakeSearch({"sound/vo": ["sound/vo/a.vsnd_c"]})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    assert pak_cache.lookup("sound/vo") == ["sound/vo/a.vsnd_c"]
    assert len(search.calls) == 1


def test_a_huge_result_is_not_stored(contents, monkeypatch):
    _, cache_file = contents
    huge = [f"sound/vo/{index}.vsnd_c" for index in range(pak_cache.MAX_CACHED_LINES + 1)]
    search = FakeSearch({"sound/vo": huge})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    assert len(pak_cache.lookup("sound/vo")) == len(huge)
    pak_cache.flush()

    assert not cache_file.exists()


def test_the_caller_cannot_spoil_the_cache(contents, monkeypatch):
    search = FakeSearch({"sound/vo": ["sound/vo/a.vsnd_c"]})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    pak_cache.lookup("sound/vo").clear()

    assert pak_cache.lookup("sound/vo") == ["sound/vo/a.vsnd_c"]
    assert len(search.calls) == 1


def test_a_missing_pak_list_is_not_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(base, "gamepakcontents_file_dir", str(tmp_path / "absent.txt"))
    monkeypatch.setattr(pak_cache, "PAK_LOOKUPS_FILE", str(tmp_path / "pak_lookups.json"))
    monkeypatch.setattr(base, "cache_dir", str(tmp_path))
    pak_cache.reset()
    search = FakeSearch({"sound/vo": []})
    monkeypatch.setattr(pak_cache.subprocess, "run", search)

    pak_cache.lookup("sound/vo")
    pak_cache.flush()

    assert len(search.calls) == 1
    assert not (tmp_path / "pak_lookups.json").exists()
