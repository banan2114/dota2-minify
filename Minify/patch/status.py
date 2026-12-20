"""Reports whether the installed game still carries a Minify patch."""

import os
import re
import threading
import time

from core import base, config, constants, mods_shared, utils

PAK_NAME_PATTERN = re.compile(r"^pak\d{2}_dir\.vpk$")
CACHE_TTL_SECONDS = 5.0

_lock = threading.Lock()
_cache: dict | None = None
_cache_time = 0.0


def invalidate() -> None:
    """Drops the cached status, so the next call reads the game folder again."""
    global _cache, _cache_time
    with _lock:
        _cache = None
        _cache_time = 0.0


def _is_minify_pak(path: str) -> bool:
    from patch import vpk_utils

    try:
        return vpk_utils.is_minify_pak(path)
    except Exception:
        return False


def count_minify_paks(directory: str, is_minify_pak=None) -> int:
    """Counts the paks Minify built inside one game directory."""
    if not directory or not os.path.isdir(directory):
        return 0

    check = is_minify_pak or _is_minify_pak
    found = 0
    try:
        entries = os.listdir(directory)
    except OSError:
        return 0

    for entry in entries:
        pak_path = os.path.join(directory, entry)
        if PAK_NAME_PATTERN.match(entry) and os.path.isfile(pak_path) and check(pak_path):
            found += 1

    maps_pak = os.path.join(directory, "maps", "dota.vpk")
    if os.path.isfile(maps_pak) and check(maps_pak):
        found += 1

    return found


def game_directory() -> str:
    """The `game` folder of the Dota 2 installation, or an empty string when unknown."""
    pak_path = getattr(constants, "dota_game_pak_path", "") or ""
    if not pak_path:
        return ""
    return os.path.dirname(os.path.dirname(pak_path))


def _candidate_directories() -> list:
    directories = []
    configured = config.get("output_path")
    if isinstance(configured, str) and configured:
        directories.append(configured)
    for path in getattr(constants, "minify_dota_possible_language_output_paths", []):
        if path not in directories:
            directories.append(path)
    return directories


def _read_game_version() -> tuple:
    current = ""
    cached = ""
    for path, target in (
        (getattr(constants, "dota_steam_inf_path", ""), "current"),
        (getattr(base, "dota_steam_inf_cache", ""), "cached"),
    ):
        if not path or not os.path.exists(path):
            continue
        try:
            with utils.open_utf8(path) as file:
                value = file.read().strip()
        except OSError:
            continue
        if target == "current":
            current = value
        else:
            cached = value
    return current, cached


def count_enabled_mods() -> int:
    if not os.path.isdir(getattr(base, "mods_dir", "")):
        return 0
    if not mods_shared.mods_with_order:
        try:
            mods_shared.scan_mods()
        except SystemExit:
            return 0
    return sum(1 for mod in mods_shared.mods_with_order if mods_shared.is_mod_enabled(mod))


def build_status(is_minify_pak=None) -> dict:
    """Collects the patch state from the game folder without consulting the cache."""
    game_dir = game_directory()
    game_found = bool(game_dir) and os.path.isdir(game_dir)

    paks = 0
    if game_found:
        for directory in _candidate_directories():
            paks += count_minify_paks(directory, is_minify_pak)

    current_version, cached_version = _read_game_version()
    game_updated = bool(cached_version) and current_version != cached_version

    return {
        "game_found": game_found,
        "patched": paks > 0,
        "paks": paks,
        "game_updated": game_updated,
        "enabled_mods": count_enabled_mods(),
    }


def get_status(refresh: bool = False) -> dict:
    """Cached wrapper around build_status(); the patch operation calls invalidate()."""
    global _cache, _cache_time

    with _lock:
        if not refresh and _cache is not None and time.monotonic() - _cache_time < CACHE_TTL_SECONDS:
            return dict(_cache)

    status = build_status()

    with _lock:
        _cache = dict(status)
        _cache_time = time.monotonic()
    return status
