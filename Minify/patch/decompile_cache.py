"""Sources Source2Viewer decompiled, kept between patch runs.

Decompiling is the slowest thing a patch run asks of an external tool - a second or two per
compiled asset - and what comes out depends only on the bytes it was given and on the
decompiler itself. A game that has not updated, and a mods folder that has not changed, hand
the next run exactly the same inputs, so the sources are kept in `cache/decompiled` and
reused: a remap that cost a second costs nothing of its own, and the files a run decompiles
out of the game's paks do not have to be decompiled again either.

A decompile is kept as the folder it filled, not as one file: a model comes with the .dmx
meshes and animations it names, and the compiler reads them next to it.
"""

from core import constants
from patch import file_cache

# Bump when the layout or the meaning of a key changes; old entries are then simply missed.
CACHE_VERSION = "2"
CACHE_DAYS = file_cache.CACHE_DAYS
MANIFEST = file_cache.MANIFEST
ROOT = "decompiled"


def cache_dir() -> str:
    return file_cache.cache_dir(ROOT)


def decompiler_stamp() -> str:
    """Identifies the decompiler a cached source came out of."""
    return file_cache.stamp(constants.s2v_exec_path)


def key(*parts) -> str:
    """A cache key from the things a decompile depends on: paths, bytes, tool stamps."""
    return file_cache.key(CACHE_VERSION, *parts)


def copy_tree(source: str, target: str) -> bool:
    return file_cache.copy_tree(source, target)


def has(cache_key: str) -> bool:
    return file_cache.has(ROOT, cache_key)


def read_tree(cache_key: str, target_dir: str) -> bool:
    """Restores a decompile that touched several files, if this exact one is cached."""
    return file_cache.read_tree(ROOT, cache_key, target_dir)


def store_tree(cache_key: str, source_dir: str) -> None:
    """Keeps a whole decompile output folder, with the manifest written last."""
    file_cache.store_tree(ROOT, cache_key, source_dir)


def prune(max_age_days: int = CACHE_DAYS) -> None:
    """Drops entries from runs so old that the game has long since changed."""
    file_cache.prune(ROOT, max_age_days)
