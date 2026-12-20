"""Tests the early conflict detection that mirrors the patcher's pre-flight check."""

from core import mods_shared


def test_find_conflicts_reports_only_active_pairs(monkeypatch):
    monkeypatch.setattr(mods_shared, "mods_with_order", ["HUD A", "HUD B", "River"])
    monkeypatch.setattr(mods_shared, "mod_conflicts_list", [{"HUD A": ["HUD B"]}])

    active = {"HUD A", "HUD B"}
    assert mods_shared.find_conflicts(lambda mod: mod in active) == {"HUD A": ["HUD B"]}
    assert mods_shared.find_conflicts(lambda mod: mod == "HUD A") == {}
    assert mods_shared.find_conflicts(lambda mod: mod == "HUD B") == {}


def test_find_conflicts_ignores_mods_outside_the_scope(monkeypatch):
    monkeypatch.setattr(mods_shared, "mods_with_order", ["HUD A", "HUD B"])
    monkeypatch.setattr(mods_shared, "mod_conflicts_list", [{"HUD A": ["HUD B", "Uninstalled HUD"]}])

    found = mods_shared.find_conflicts(lambda mod: True, ["HUD A", "HUD B"])

    assert found == {"HUD A": ["HUD B"]}


def test_find_conflicts_tracks_the_given_mod_list(monkeypatch):
    monkeypatch.setattr(mods_shared, "mods_with_order", ["HUD A", "HUD B"])
    monkeypatch.setattr(mods_shared, "mod_conflicts_list", [{"HUD A": ["HUD B"]}])

    assert mods_shared.find_conflicts(lambda mod: True) == {"HUD A": ["HUD B"]}
    assert mods_shared.find_conflicts(lambda mod: True, ["HUD A"]) == {}


def test_conflicts_map_merges_duplicate_declarations(monkeypatch):
    monkeypatch.setattr(
        mods_shared,
        "mod_conflicts_list",
        [{"HUD A": ["HUD B"]}, {"HUD A": ["HUD B", "River"]}],
    )

    assert mods_shared.get_conflicts_map() == {"HUD A": ["HUD B", "River"]}


def test_find_conflicts_without_declared_conflicts(monkeypatch):
    monkeypatch.setattr(mods_shared, "mods_with_order", ["River"])
    monkeypatch.setattr(mods_shared, "mod_conflicts_list", [])

    assert mods_shared.find_conflicts(lambda mod: True) == {}
