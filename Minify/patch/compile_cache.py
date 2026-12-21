"""What `resourcecompiler` made of the staged sources, kept between patch runs.

The compile step hands the compiler the whole staged tree every run, and the compiler rebuilds
every source in it - a few seconds of a warm patch that usually has nothing new to do. What it
makes of a source depends only on that source's bytes, on the sources next to it that it names
(a model reads its .dmx meshes) and on the compiler itself, so the answers are kept in
`cache/compiled`.

The compile step puts back the answers it recognises, removes those sources from the input,
and hands the compiler only what is left. Every answer is an entry of its own, written last
like every other entry in the cache, so a run cancelled halfway costs nothing more than
compiling again next time.
"""

import os
import shutil

from core import base, constants, fs
from patch import file_cache

# Bump when the layout or the meaning of a key changes; old entries are then simply missed.
CACHE_VERSION = "1"
ROOT = "compiled"
# The suffix `resourcecompiler` adds to what it compiles: `models/a.vmdl` -> `models/a.vmdl_c`.
COMPILED_SUFFIX = "_c"
# A source larger than this is compiled every run: hashing it would cost what compiling it
# saves. Models, materials and particles are small; their meshes ride along as companions.
MAX_SOURCE_BYTES = 8 * 1024 * 1024
# What one patch's worth of compiled sources may take on disk.
MAX_CACHE_BYTES = 3 * 1024 * 1024 * 1024


def rescomp_stamp() -> str:
    """Identifies the compiler a cached output came out of."""
    return file_cache.stamp(constants.dota_resource_compiler_path)


def prune(max_age_days: int = file_cache.CACHE_DAYS) -> None:
    file_cache.prune(ROOT, max_age_days, MAX_CACHE_BYTES)


def scan(input_dir) -> dict[str, tuple[str, str]]:
    """Every source in a staged tree, with what a compile of it depends on: the other sources
    in its folder, by name and size.

    The snapshot is taken before anything is restored, because restoring takes sources out of
    the tree: a key that moved whenever a sibling was restored would never be found again on
    the next run.
    """
    sources: dict[str, tuple[str, str]] = {}
    folders: dict[str, list[str]] = {}
    for folder, _, names in os.walk(input_dir):
        for name in names:
            if name.endswith(COMPILED_SUFFIX):
                # Already compiled: the compiler copies these through and they are not what
                # it reads to compile anything else.
                continue
            folders.setdefault(folder, []).append(os.path.join(folder, name))

    for paths in folders.values():
        companions = []
        for path in paths:
            try:
                companions.append(f"{os.path.relpath(path, input_dir)}:{os.path.getsize(path)}")
            except OSError:
                continue
        joined = "\n".join(sorted(companions))
        for path in paths:
            sources[path] = (os.path.relpath(path, input_dir), joined)
    return sources


def _readable(path) -> bytes | None:
    try:
        if os.path.getsize(path) > MAX_SOURCE_BYTES:
            return None
        with open(path, "rb") as file:
            return file.read()
    except OSError:
        return None


def _key(relative: str, companions: str, data: bytes, stamp: str) -> str:
    return file_cache.key(CACHE_VERSION, ROOT, relative, data, companions, stamp)


def restore(sources, output_dir, stamp=None) -> int:
    """Puts back what the compiler made of unchanged sources, and returns how many.

    A source that was restored is removed from the input folder, so the compiler is not asked
    for it again. Nothing in the output folder is touched except the restored compiled files:
    what a mod brought already compiled is not ours to move.
    """
    stamp = rescomp_stamp() if stamp is None else stamp
    restored = 0
    for path, (relative, companions) in sources.items():
        data = _readable(path)
        if data is None:
            continue
        if not file_cache.read_tree(ROOT, _key(relative, companions, data, stamp), output_dir):
            continue
        fs.remove_path(path)
        restored += 1
    return restored


def collect(sources, output_dir, stamp=None) -> int:
    """Keeps what the compiler just made of each source it compiled, and returns how many."""
    stamp = rescomp_stamp() if stamp is None else stamp
    stored = 0
    for path, (relative, companions) in sources.items():
        if not os.path.isfile(path):
            # Restored from the cache on this run: its answer is already kept.
            continue
        produced = os.path.join(output_dir, relative + COMPILED_SUFFIX)
        if not os.path.isfile(produced):
            # The compiler made nothing of it: it is not a source it compiles, and next run
            # it is handed over again, which costs nothing.
            continue
        data = _readable(path)
        if data is None:
            continue
        key = _key(relative, companions, data, stamp)
        if file_cache.has(ROOT, key):
            continue
        staging = os.path.join(base.cache_dir, "compile-staging", key)
        try:
            target = os.path.join(staging, relative + COMPILED_SUFFIX)
            fs.create_dirs(os.path.dirname(target))
            shutil.copy2(produced, target)
            file_cache.store_tree(ROOT, key, staging)
        except OSError:
            continue
        finally:
            fs.remove_path(staging)
        stored += 1
    return stored


def pending(input_dir) -> int:
    """How many sources the compiler would still have something to do with."""
    count = 0
    for _, _, names in os.walk(input_dir):
        for name in names:
            if not name.endswith(COMPILED_SUFFIX):
                count += 1
    return count
