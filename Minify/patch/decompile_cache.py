"""Sources Source2Viewer decompiled, kept between patch runs.

Decompiling is the slowest thing a patch run asks of an external tool - a second or two per
compiled asset - and what comes out depends only on the bytes it was given and on the
decompiler itself. A game that has not updated, and a mods folder that has not changed, hand
the next run exactly the same inputs, so the sources are kept in `cache/decompiled` and
reused: a remap that cost a second costs nothing of its own, and the files a run decompiles
out of the game's paks do not have to be decompiled again either.

An entry is only ever trusted as a whole: the manifest is written last, so a run that was
cancelled halfway leaves a cache nobody reads instead of a half-restored build.
"""

import hashlib
import os
import shutil
import time

from core import base, constants, fs, utils

# Bump when the layout or the meaning of a key changes; old entries are then simply missed.
CACHE_VERSION = "1"
CACHE_DAYS = 30
MANIFEST = "manifest.txt"


def cache_dir() -> str:
    return os.path.join(base.cache_dir, "decompiled")


def decompiler_stamp() -> str:
    """Identifies the decompiler a cached source came out of."""
    try:
        stat = os.stat(constants.s2v_exec_path)
    except OSError:
        return "unknown"
    return f"{stat.st_size}:{stat.st_mtime_ns}"


def key(*parts) -> str:
    """A cache key from the things a decompile depends on: paths, bytes, tool stamps."""
    digest = hashlib.sha256(CACHE_VERSION.encode("utf-8"))
    for part in parts:
        digest.update(part.encode("utf-8") if isinstance(part, str) else part)
        digest.update(b"\0")
    return digest.hexdigest()


def _entry(kind: str, cache_key: str) -> str:
    return os.path.join(cache_dir(), kind, cache_key[:2], cache_key[2:])


def read_source(cache_key: str):
    """The decompiled source of one asset, or None when it has not been seen before."""
    try:
        with utils.open_utf8(os.path.join(_entry("source", cache_key), "source.txt")) as file:
            return file.read()
    except (OSError, UnicodeDecodeError):
        return None


def write_source(cache_key: str, source: str) -> None:
    folder = _entry("source", cache_key)
    try:
        fs.create_dirs(folder)
        path = os.path.join(folder, "source.txt")
        with utils.open_utf8(path, "w") as file:
            file.write(source)
        os.utime(path, None)
    except OSError:
        # A cache that cannot be written costs the next run a decompile, nothing more.
        return


def copy_tree(source: str, target: str) -> bool:
    """Copies every file under `source` into `target`, keeping the paths between them."""
    copied = False
    for folder, _, names in os.walk(source):
        for name in names:
            path = os.path.join(folder, name)
            destination = os.path.join(target, os.path.relpath(path, source))
            try:
                fs.create_dirs(os.path.dirname(destination))
                shutil.copy2(path, destination)
            except OSError:
                return False
            copied = True
    return copied


def read_tree(cache_key: str, target_dir: str) -> bool:
    """Restores a decompile that touched several files, if this exact one is cached."""
    folder = _entry("tree", cache_key)
    try:
        with utils.open_utf8(os.path.join(folder, MANIFEST)) as file:
            names = [line for line in file.read().split("\n") if line]
    except (OSError, UnicodeDecodeError):
        return False
    if not names:
        return False
    # A half-written entry is decompiled again rather than restored as a partial build.
    for name in names:
        if not os.path.isfile(os.path.join(folder, "files", name)):
            return False
    return copy_tree(os.path.join(folder, "files"), target_dir)


def store_tree(cache_key: str, source_dir: str) -> None:
    """Keeps a whole decompile output folder, with the manifest written last."""
    folder = _entry("tree", cache_key)
    files_dir = os.path.join(folder, "files")
    names = []
    try:
        shutil.rmtree(folder, ignore_errors=True)
        fs.create_dirs(files_dir)
        for root, _, entries in os.walk(source_dir):
            for name in entries:
                path = os.path.join(root, name)
                relative = os.path.relpath(path, source_dir)
                fs.create_dirs(os.path.dirname(os.path.join(files_dir, relative)))
                shutil.copy2(path, os.path.join(files_dir, relative))
                names.append(relative)
        if not names:
            shutil.rmtree(folder, ignore_errors=True)
            return
        # Written last on purpose: an interrupted copy leaves an entry read_tree rejects.
        with utils.open_utf8(os.path.join(folder, MANIFEST), "w") as file:
            file.write("\n".join(sorted(names)))
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)


def prune(max_age_days: int = CACHE_DAYS) -> None:
    """Drops entries from runs so old that the game has long since changed."""
    root = cache_dir()
    if not os.path.isdir(root):
        return
    deadline = time.time() - max_age_days * 86400
    for kind in os.listdir(root):
        kind_path = os.path.join(root, kind)
        if not os.path.isdir(kind_path):
            continue
        for folder in os.listdir(kind_path):
            folder_path = os.path.join(kind_path, folder)
            if not os.path.isdir(folder_path):
                continue
            for name in os.listdir(folder_path):
                entry = os.path.join(folder_path, name)
                try:
                    if os.path.getmtime(entry) < deadline:
                        shutil.rmtree(entry, ignore_errors=True)
                except OSError:
                    continue
