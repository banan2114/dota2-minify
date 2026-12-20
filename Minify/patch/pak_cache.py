"""Lookups over the base pak's file list, kept between patch runs.

Patching spends most of its time in the mods loop, and a good part of that is the
directory rules in the blacklists (`>>dir`, `**pattern`, `*-pattern`): each one runs
`ripgrep` over the whole pak contents list, and one shipped mod carries 134 of them.

The answer only depends on the game's file list, which stays the same between patches
and is rewritten when Dota updates, so it is stored in `cache/pak_lookups.json` next to
`cache/gamepakcontents.txt` and thrown away with it.
"""

import json
import os
import subprocess
import time

from core import base, constants, fs, log, timing, utils

PAK_LOOKUPS_FILE = os.path.join(base.cache_dir, "pak_lookups.json")
CACHE_VERSION = 1
# A rule that matches most of the pak is cheaper to run again than to keep around.
MAX_CACHED_LINES = 20000
SEARCH_TIMING = "pak lookups"

_lookups: dict[str, list[str]] | None = None
_stamp: str = ""
_dirty = False


def reset() -> None:
    """Drops what this process has loaded, so a rewritten file list is noticed."""
    global _lookups, _stamp, _dirty
    _lookups = None
    _stamp = ""
    _dirty = False


def _contents_stamp() -> str:
    """Identifies the pak contents list the cached answers belong to."""
    try:
        stat = os.stat(base.gamepakcontents_file_dir)
    except OSError:
        return ""
    return f"{stat.st_size}:{int(stat.st_mtime)}"


def _load() -> dict[str, list[str]]:
    global _lookups, _stamp
    if _lookups is not None:
        return _lookups

    _stamp = _contents_stamp()
    if not _stamp:
        # The list is written by the first mod of this run; asking again is cheap and
        # lets a cache warm up later in the same patch instead of staying empty.
        return {}
    _lookups = {}

    try:
        with utils.open_utf8R(PAK_LOOKUPS_FILE) as file:
            stored = json.load(file)
    except FileNotFoundError:
        return _lookups
    except Exception as error:
        log.write_warning(f"Could not read the pak lookup cache, rebuilding it ({error})")
        return _lookups

    if not isinstance(stored, dict) or stored.get("version") != CACHE_VERSION:
        return _lookups
    if stored.get("stamp") != _stamp:
        return _lookups

    entries = stored.get("lookups")
    if isinstance(entries, dict):
        _lookups = {
            str(pattern): [str(path) for path in paths] for pattern, paths in entries.items() if isinstance(paths, list)
        }
    return _lookups


def _run_search(pattern: str) -> list[str]:
    """Ask ripgrep which pak entries match a rule, exactly like the caller used to."""
    command = [
        constants.rg_exec_path,
        "--no-filename",
        "--no-line-number",
        "--color=never",
    ]
    if base.is_win:
        command.append("--crlf")
    command += [pattern, base.gamepakcontents_file_dir]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if base.is_win else 0,
    )
    return result.stdout.splitlines()


def lookup(pattern: str) -> list[str]:
    """Pak entries matching `pattern`, searched only when it is not cached yet."""
    lookups = _load()
    cached = lookups.get(pattern)
    if cached is not None:
        return list(cached)

    started = time.perf_counter()
    matches = _run_search(pattern)
    timing.record(SEARCH_TIMING, time.perf_counter() - started, parent="mods")

    global _dirty
    if len(matches) <= MAX_CACHED_LINES:
        lookups[pattern] = matches
        _dirty = True
    return list(matches)


def flush() -> None:
    """Stores what this run learned, if anything, next to the rest of the cache."""
    global _dirty
    if not _dirty or _lookups is None or not _stamp:
        return

    payload = {"version": CACHE_VERSION, "stamp": _stamp, "lookups": _lookups}
    try:
        fs.create_dirs(base.cache_dir)
        with utils.atomic_write_utf8(PAK_LOOKUPS_FILE) as file:
            json.dump(payload, file, ensure_ascii=False)
    except Exception as error:
        log.write_warning(f"Could not save the pak lookup cache ({error})")
    else:
        _dirty = False
