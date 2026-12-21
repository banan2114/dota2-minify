"""Folders of files an external tool produced, kept between runs.

Two things a patch asks of an outside program - Source2Viewer's decompiles and
`resourcecompiler`'s compiled outputs - cost seconds and depend only on the bytes they were
given and on the tool itself. Both keep their answers here.

An entry is a folder, not a file: one input can produce several outputs (a model arrives
with the .dmx meshes and animations it names, and the compiler reads them next to it). It is
only ever trusted as a whole, because the manifest is written last: a run that was cancelled
halfway leaves an entry nobody reads instead of a half-restored build.
"""

import hashlib
import os
import shutil
import time

from core import base, fs, utils

MANIFEST = "manifest.txt"
CACHE_DAYS = 30


def key(*parts) -> str:
    """A cache key from the things a result depends on: paths, bytes, tool stamps."""
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part.encode("utf-8") if isinstance(part, str) else part)
        digest.update(b"\0")
    return digest.hexdigest()


def cache_dir(root: str) -> str:
    """Where one kind of cached answer lives, under the run's cache folder."""
    return os.path.join(base.cache_dir, root)


def stamp(path) -> str:
    """Size and modification time of a tool, as a string that changes when they do."""
    try:
        stat = os.stat(path)
    except OSError:
        return "unknown"
    return f"{stat.st_size}:{stat.st_mtime_ns}"


def _entry(root: str, cache_key: str) -> str:
    return os.path.join(cache_dir(root), "tree", cache_key[:2], cache_key[2:])


def _names(folder: str) -> list[str]:
    """The files an entry holds, from its manifest; empty when there is no usable entry."""
    try:
        with utils.open_utf8(os.path.join(folder, MANIFEST)) as file:
            return [line for line in file.read().split("\n") if line]
    except (OSError, UnicodeDecodeError):
        return []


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


def has(root: str, cache_key: str) -> bool:
    """Whether a complete entry for this key is already kept."""
    folder = _entry(root, cache_key)
    names = _names(folder)
    return bool(names) and all(os.path.isfile(os.path.join(folder, "files", name)) for name in names)


def mark(root: str, cache_key: str, name: str) -> None:
    """Leaves a named note in an entry folder: a result for this key was a known nothing.

    Some answers are "the tool made nothing" - a source the resource compiler only reads
    while compiling its neighbour, for instance. The note is a file of its own, replaced
    atomically and written beside where a manifest would go, so `read_tree` ignores the
    folder exactly as it ignores a half-written entry.
    """
    folder = _entry(root, cache_key)
    temporary = os.path.join(folder, f".{name}.tmp-{os.getpid()}")
    try:
        fs.create_dirs(folder)
        with utils.open_utf8(temporary, "w") as file:
            file.write(name)
        os.replace(temporary, os.path.join(folder, name))
    except OSError:
        pass


def marked(root: str, cache_key: str, name: str) -> bool:
    """Whether an earlier run left this note for this key."""
    return os.path.isfile(os.path.join(_entry(root, cache_key), name))


def read_tree(root: str, cache_key: str, target_dir: str) -> bool:
    """Puts a kept folder back into `target_dir`, if this exact result is cached."""
    folder = _entry(root, cache_key)
    names = _names(folder)
    if not names:
        return False
    # A half-written entry is produced again rather than restored as a partial result.
    for name in names:
        if not os.path.isfile(os.path.join(folder, "files", name)):
            return False
    return copy_tree(os.path.join(folder, "files"), target_dir)


def store_tree(root: str, cache_key: str, source_dir: str) -> None:
    """Keeps a whole output folder, with the manifest written last."""
    folder = _entry(root, cache_key)
    files_dir = os.path.join(folder, "files")
    names = []
    try:
        shutil.rmtree(folder, ignore_errors=True)
        fs.create_dirs(files_dir)
        for current, _, entries in os.walk(source_dir):
            for name in entries:
                path = os.path.join(current, name)
                relative = os.path.relpath(path, source_dir)
                fs.create_dirs(os.path.dirname(os.path.join(files_dir, relative)))
                shutil.copy2(path, os.path.join(files_dir, relative))
                names.append(relative)
        if not names:
            shutil.rmtree(folder, ignore_errors=True)
            return
        # Written last on purpose: an interrupted copy leaves an entry `read_tree` rejects.
        with utils.open_utf8(os.path.join(folder, MANIFEST), "w") as file:
            file.write("\n".join(sorted(names)))
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)


def _entry_size(folder: str) -> int:
    """What an entry takes on disk, measured in one scandir walk without path joins."""
    total = 0
    stack = [folder]
    while stack:
        try:
            entries = os.scandir(stack.pop())
        except OSError:
            continue
        with entries:
            for entry in entries:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
                    else:
                        total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    return total


def prune(root: str, max_age_days: int = CACHE_DAYS, max_bytes: int | None = None) -> None:
    """Drops entries from runs so old that the game has long since changed.

    `max_bytes` caps what one root keeps: the cache holds whole output folders, and a game
    that updates a few times would otherwise leave every version behind.
    """
    root_dir = cache_dir(root)
    if not os.path.isdir(root_dir):
        return
    deadline = time.time() - max_age_days * 86400
    entries = []
    for kind in os.listdir(root_dir):
        kind_path = os.path.join(root_dir, kind)
        if not os.path.isdir(kind_path):
            continue
        for prefix in os.listdir(kind_path):
            prefix_path = os.path.join(kind_path, prefix)
            if not os.path.isdir(prefix_path):
                continue
            for name in os.listdir(prefix_path):
                entry = os.path.join(prefix_path, name)
                if not os.path.isdir(entry):
                    continue
                try:
                    modified = os.path.getmtime(entry)
                except OSError:
                    continue
                if modified < deadline:
                    shutil.rmtree(entry, ignore_errors=True)
                    continue
                entries.append((modified, entry))
            # An emptied prefix folder is noise in a listing that is walked on every run.
            try:
                os.rmdir(prefix_path)
            except OSError:
                pass

    if max_bytes is None:
        return
    # Every entry is measured once, here: measuring again while evicting walked the
    # whole cache a second time for however many entries had to go.
    sized = [(modified, entry, _entry_size(entry)) for modified, entry in entries]
    kept = sum(size for _, _, size in sized)
    for _, entry, size in sorted(sized):
        if kept <= max_bytes:
            break
        kept -= size
        shutil.rmtree(entry, ignore_errors=True)
