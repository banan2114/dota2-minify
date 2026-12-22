"""Whether the pak already on disk is exactly what this run would build again.

A warm patch still walked every mod, decompiled, compiled and packed the same bytes as
last time - several seconds to arrive where it started. Everything a build depends on is
fingerprinted before the mods loop: the selected mods and their settings, the contents
of their folders, the plugins and the code that stages them, the blank files, the tools'
stamps, the game version and the archives' stamps, the build's own options. When the
fingerprint matches the one a successful patch recorded - and every file of that pak
family is still there at the size it was recorded with - the run keeps the pak and is
done. Anything the fingerprint cannot see, it errs towards rebuilding: a hash computed
over a missing file is a marker, not a guess, and a fingerprint that cannot be read
matches nothing.

The record is written only by a patch whose self-check came back clean, and is dropped
by one whose did not, so a pak that lost files while being built is rebuilt next time
instead of being kept forever. `force_rebuild` in the patcher (the setting, or
`--force-rebuild` on the command line) ignores the record entirely.
"""

import hashlib
import json
import os

from core import base, fs, utils

FINGERPRINT_NAME = "patch-fingerprint.json"
# Folders and files a build never reads: bytecode caches and version control noise change
# whenever anything runs, and hashing them would rebuild the pak for no reason.
SKIPPED_DIRS = {"__pycache__", ".git", ".hg", ".svn"}
SKIPPED_SUFFIXES = (".pyc", ".pyo")
READ_BLOCK = 1024 * 1024


def _stored_path() -> str:
    return os.path.join(base.cache_dir, FINGERPRINT_NAME)


def _hash_file(hasher, path) -> None:
    try:
        size = os.path.getsize(path)
    except OSError:
        hasher.update(b"absent\0")
        return
    hasher.update(f"{size}\0".encode())
    try:
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(READ_BLOCK), b""):
                hasher.update(block)
    except OSError:
        hasher.update(b"unreadable\0")


def _hash_tree(hasher, root) -> None:
    """Feeds one file or folder into the hasher, in a stable order."""
    if os.path.isfile(root):
        _hash_file(hasher, root)
        return
    if not os.path.isdir(root):
        hasher.update(b"absent\0")
        return
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(name for name in dirs if name not in SKIPPED_DIRS)
        for name in sorted(names):
            if name.endswith(SKIPPED_SUFFIXES):
                continue
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            hasher.update(relative.encode("utf-8"))
            hasher.update(b"\0")
            _hash_file(hasher, path)


def fingerprint(parts: dict, roots: list) -> str:
    """One digest over the build's settings catalogue and the trees it is built from."""
    hasher = hashlib.sha256()
    hasher.update(json.dumps(parts, sort_keys=True, default=str, separators=(",", ":")).encode())
    hasher.update(b"\0")
    for root in roots:
        hasher.update(str(root).encode())
        hasher.update(b"\0")
        _hash_tree(hasher, root)
    return hasher.hexdigest()


def load() -> dict | None:
    """The last successful patch's record, or `None` when there is no usable one."""
    try:
        with utils.open_utf8(_stored_path()) as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _pak_family(pak_path) -> list[dict]:
    """Every file of the pak at `pak_path`: the directory file and its numbered chunks."""
    folder = os.path.dirname(pak_path) or "."
    stem = os.path.basename(pak_path)
    if stem.endswith("_dir.vpk"):
        prefix = stem[: -len("_dir.vpk")]
    elif stem.endswith(".vpk"):
        prefix = stem[: -len(".vpk")]
    else:
        prefix = stem
    family = []
    try:
        names = os.listdir(folder)
    except OSError:
        return family
    for name in names:
        if name == stem:
            pass
        elif name.startswith(prefix + "_") and name.endswith(".vpk"):
            number = name[len(prefix) + 1 : -len(".vpk")]
            if len(number) != 3 or not number.isdigit():
                continue
        else:
            continue
        try:
            family.append({"name": name, "size": os.path.getsize(os.path.join(folder, name))})
        except OSError:
            continue
    return sorted(family, key=lambda entry: entry["name"])


def _family_intact(stored: dict, pak_path) -> bool:
    """Whether every file of the recorded pak family is there at its recorded size."""
    family = stored.get("pak_files")
    if not isinstance(family, list) or not family:
        return False
    folder = os.path.dirname(pak_path) or "."
    if os.path.basename(pak_path) not in {entry.get("name") for entry in family if isinstance(entry, dict)}:
        return False
    for entry in family:
        if not isinstance(entry, dict):
            return False
        try:
            if os.path.getsize(os.path.join(folder, entry["name"])) != entry["size"]:
                return False
        except (OSError, KeyError, TypeError):
            return False
    return True


def matches(candidate: str, pak_path) -> bool:
    """Whether the recorded patch used these exact inputs and its pak is intact."""
    stored = load()
    if not stored or stored.get("fingerprint") != candidate:
        return False
    return _family_intact(stored, pak_path)


def present(pak_path) -> bool:
    """Whether the last recorded pak is still on disk, whatever inputs a run would use.

    For the prelaunch path, which decides from the game version alone: that stamp cannot
    tell a deleted pak from a patched game, and launching into the latter without the
    former is exactly the confusion a missing pak causes.
    """
    stored = load()
    return bool(stored) and _family_intact(stored, pak_path)


def record(candidate: str, pak_path) -> None:
    """Keeps this patch's fingerprint with the sizes of the pak it produced."""
    family = _pak_family(pak_path)
    if not family:
        return
    try:
        fs.create_dirs(base.cache_dir)
        with utils.atomic_write_utf8(_stored_path()) as file:
            json.dump({"fingerprint": candidate, "pak_files": family}, file)
    except (OSError, TypeError, ValueError):
        pass


def invalidate() -> None:
    """Drops the record: what is on disk now is not a pak that passed its self-check."""
    fs.remove_path(_stored_path())
