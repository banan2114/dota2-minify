import binascii
import hashlib
import os
import shutil
import struct
import threading

import vpk
from core import base, config, constants, fs, log, output, parallel, timing, utils

from patch import vpk_native

DEFAULT_VPK_CHUNK_SIZE = 100 * 1024 * 1024
VPK_ARCHIVE_MD5_CHUNK_SIZE = 1024 * 1024


def load_index(pak):
    """Parses an archive's file list once and returns the same object.

    `vpk.open` reads only the header: every `for path in pak` after that parses the whole
    tree again, which for the game's pak is a hundred thousand entries read a few bytes at
    a time. The patcher walks that list from more than one place (the pak contents cache,
    a remap pattern, the extract fallback), so it is parsed here, once, and the walks that
    follow are walks over a dict.
    """
    if getattr(pak, "tree", None) is None:
        pak.read_index()
    return pak


GAME_PAK_STAMP_SUFFIX = ".stamp"


class PakIndex:
    """The game pak's file list, and the archive itself only when its bytes are asked for.

    Parsing that list costs about a second for the game's hundred thousand entries, and a
    run needs the names long before it needs any bytes: the assets a mod hides, a remap
    targets or a replacer points at are listed here, and the files themselves come out of
    the archive through the native helper, which opens it on its own. So the list is kept
    in `cache/gamepakcontents.txt` - the file the blacklist lookups already read - and the
    archive is opened on the first `get_file`.
    """

    def __init__(self, pak_path, paths, pak=None):
        self.vpk_path = pak_path
        self._paths = paths
        self._pak = pak

    def __iter__(self):
        return iter(self._paths)

    def __len__(self):
        return len(self._paths)

    def get_file(self, path):
        return self.open_pak().get_file(path)

    def open_pak(self):
        """The archive behind the list, parsed on first use."""
        if self._pak is None:
            self._pak = load_index(vpk.open(self.vpk_path))
        return self._pak


def _pak_stamp(pak_path, version) -> str:
    """Identifies the install a cached list belongs to.

    The version is `steam.inf`, a text file that may or may not end with a newline, and the
    stamp is stored in a file and read back trimmed: leaving the newline in the middle of
    the stamp made a list that described this exact install look like one from another, so
    the list - and the pak lookups keyed on it - were rebuilt on every run.
    """
    try:
        stat = os.stat(pak_path)
        size, mtime = stat.st_size, stat.st_mtime_ns
    except OSError:
        size, mtime = 0, 0
    return f"{size}:{mtime}:{str(version).strip()}"


def pak_stamp(pak_path) -> str:
    """Size and modification time of an archive, as a string that changes when they do."""
    return _pak_stamp(pak_path, "")


def _cached_listing(listing_path, stamp):
    """The cached list and the stamp it was stored under (empty when there is none)."""
    stamp_path = listing_path + GAME_PAK_STAMP_SUFFIX
    try:
        with utils.open_utf8(stamp_path) as file:
            stored = file.read().strip()
    except OSError:
        return None, ""
    if stored != stamp:
        return None, stored
    try:
        with utils.open_utf8(listing_path) as file:
            paths = file.read().split("\n")
    except OSError:
        return None, stored
    if paths and not paths[-1]:
        paths.pop()
    return (paths or None), stored


def _list_archive(pak_path) -> list[str]:
    """Every entry name of an archive, read by the native helper when it is installed."""
    listed = vpk_native.list_paths(pak_path)
    if listed:
        return listed
    return list(load_index(vpk.open(pak_path)))


def open_game_pak(pak_path, listing_path, version="") -> PakIndex:
    """The game pak's file list, parsed only when the cache no longer describes this install.

    An updated game, a moved install or a deleted cache all change the stamp, and the list
    is rebuilt from the archive; otherwise the run reads a text file instead of walking a
    hundred thousand entries out of the pak. A rebuild asks the native helper first, which
    reads the same index in a fraction of the time, and says which stamp went stale - a
    cache that is rebuilt on every run is a bug worth seeing in the log.
    """
    stamp = _pak_stamp(pak_path, version)
    cached, stored = _cached_listing(listing_path, stamp)
    if cached:
        return PakIndex(pak_path, cached)

    if stored:
        # A line of its own rather than a warning: a game that just updated rebuilds this
        # once, and a warning would end a successful patch with "Minify encountered errors".
        output.add_text(
            f"The game pak's file list is rebuilt: the cached one was written for {stored!r}, "
            f"the archive now reports {stamp!r}."
        )

    with timing.phase("game pak index rebuild"):
        paths = _list_archive(pak_path)
        fs.create_dirs(os.path.dirname(listing_path))
        with utils.open_utf8(listing_path, "w") as file:
            file.write("".join(f"{path}\n" for path in paths))
        with utils.open_utf8(listing_path + GAME_PAK_STAMP_SUFFIX, "w") as file:
            file.write(stamp)
    return PakIndex(pak_path, paths)


def usable_blanks(blanks) -> dict[str, str]:
    """The blank entries whose blank file is still shipped: pak path -> blank file.

    Every entry of an extension shares one blank file, so this is a handful of checks no
    matter how many entries there are.
    """
    if not blanks:
        return {}
    known: dict[str, bool] = {}
    usable = {}
    for path, template in blanks.items():
        if template not in known:
            known[template] = os.path.isfile(template)
        if known[template]:
            usable[path] = template
    return usable


def _blank_entry(path: str):
    """Splits a hidden path the way the pak tree stores it: (extension, directory, name)."""
    filename = path.rsplit("/", 1)[-1]
    directory = path[: len(path) - len(filename)].rstrip("/") or " "
    if "." in filename:
        name, extension = filename.rsplit(".", 1)
    else:
        name, extension = filename, " "
    return extension, directory, name


def pack(
    source_dir,
    output_vpk_dir_path,
    chunk_size: int | None = DEFAULT_VPK_CHUNK_SIZE,
    blanks=None,
):
    """
    Packs source_dir into a VPK v2 archive (e.g. pak66_dir.vpk + pak66_000.vpk, ...).
    Each external archive is capped at chunk_size bytes. When chunk_size is None,
    file data is embedded in the directory VPK.

    `blanks` maps pak paths to the blank file their entry stands for: the files the mods
    hid, which are carried by the archive instead of being written out and packed. A file
    on disk wins over an entry - a mod can stage one after another mod's rule hid it, and
    the last writer is what the game should see.
    """
    hidden = usable_blanks(blanks)
    # The Rust helper takes the whole job when it can; on any refusal the code below
    # builds the same archive family in Python.
    if vpk_native.pack(source_dir, output_vpk_dir_path, chunk_size, hidden):
        return

    base_name = os.path.splitext(output_vpk_dir_path)[0]
    chunk_prefix = base_name[:-4] if base_name.endswith("_dir") else base_name
    output_dir = os.path.dirname(output_vpk_dir_path) or "."
    fs.create_dirs(output_dir)

    # Clean up any existing dir and chunk files for this prefix
    prefix_filename = os.path.basename(chunk_prefix)
    if os.path.isdir(output_dir):
        for item in os.listdir(output_dir):
            if item.startswith(f"{prefix_filename}_") and item.endswith(".vpk"):
                fs.remove_path(os.path.join(output_dir, item))

    # Collect files into extension -> relpath -> [(name, filename, file_to_read, pak_path)]
    # The pak path is the key of `file_entries_meta`: empty files share one blank file, so
    # the source path is not unique.
    tree = {}
    on_disk = set()
    for root, _, filenames in os.walk(source_dir):
        rel = os.path.relpath(root, source_dir).replace("\\", "/")
        if rel == ".":
            rel = " "

        for filename in filenames:
            parts = filename.rsplit(".", 1)
            if len(parts) == 1:
                name, ext = parts[0], " "
            else:
                name, ext = parts[0], parts[1]

            key = filename if rel == " " else f"{rel}/{filename}"
            on_disk.add(key)
            tree.setdefault(ext, {}).setdefault(rel, []).append((name, filename, os.path.join(root, filename), key))

    # The files the mods hid are not on disk: the archive carries their entries, built from
    # the blank file each extension uses. The walk above already knows which paths a file
    # was packed from, so no entry is looked at twice.
    for path, template in hidden.items():
        normalized = path.replace("\\", "/")
        if normalized in on_disk:
            continue
        ext, rel, name = _blank_entry(normalized)
        tree.setdefault(ext, {}).setdefault(rel, []).append((name, normalized.rsplit("/", 1)[-1], template, normalized))

    # Calculate tree length in bytes
    tree_length = 0
    for ext, relpaths in tree.items():
        tree_length += len(ext.encode("utf-8")) + 2
        for relpath, file_entries in relpaths.items():
            tree_length += len(relpath.encode("utf-8")) + 2
            for name, _, _, _ in file_entries:
                tree_length += len(name.encode("utf-8")) + 1 + 18
    tree_length += 1

    # Write chunk data files
    file_entries_meta = {}  # abs_path -> (crc, archive_idx, offset, length)
    current_chunk_idx = 0
    current_chunk_size = 0
    current_chunk_file = None
    embedded_data_offset = 28 + tree_length
    embedded = chunk_size is None

    def open_chunk_file(idx):
        return open(f"{chunk_prefix}_{idx:03d}.vpk", "wb")

    try:
        if embedded:
            current_chunk_idx = 0x7FFF
            current_chunk_file = open(output_vpk_dir_path, "w+b")
            current_chunk_file.seek(embedded_data_offset)
        else:
            current_chunk_file = open_chunk_file(current_chunk_idx)
        for ext, relpaths in tree.items():
            for relpath, file_entries in relpaths.items():
                for name, full_name, src_path, key in file_entries:
                    file_size = os.path.getsize(src_path)
                    if (
                        chunk_size is not None
                        and current_chunk_size > 0
                        and current_chunk_size + file_size > chunk_size
                    ):
                        current_chunk_file.close()
                        current_chunk_idx += 1
                        current_chunk_size = 0
                        current_chunk_file = open_chunk_file(current_chunk_idx)

                    crc = 0
                    file_offset = (
                        current_chunk_file.tell() - embedded_data_offset if embedded else current_chunk_file.tell()
                    )
                    with open(src_path, "rb") as f:
                        while chunk := f.read(65536):
                            crc = binascii.crc32(chunk, crc)
                            current_chunk_file.write(chunk)

                    current_chunk_size += file_size
                    file_entries_meta[key] = (crc & 0xFFFFFFFF, current_chunk_idx, file_offset, file_size)
    finally:
        if current_chunk_file:
            current_chunk_file.close()

    archive_md5_entries = bytearray()
    if not embedded:
        for archive_idx in range(current_chunk_idx + 1):
            archive_path = f"{chunk_prefix}_{archive_idx:03d}.vpk"
            archive_size = os.path.getsize(archive_path)
            with open(archive_path, "rb") as archive_file:
                for offset in range(0, archive_size, VPK_ARCHIVE_MD5_CHUNK_SIZE):
                    data = archive_file.read(VPK_ARCHIVE_MD5_CHUNK_SIZE)
                    archive_md5_entries.extend(
                        struct.pack(
                            "HHII16s",
                            archive_idx,
                            0,
                            offset,
                            len(data),
                            hashlib.md5(data).digest(),
                        )
                    )

    # Write _dir.vpk directory file
    with open(output_vpk_dir_path, "r+b" if embedded else "w+b") as f:
        # VPK2 header: signature (0x55aa1234), version (2), tree_length,
        # embed_chunk_len, archive_md5_len, self_hashes_len (48), sig_len (0)
        embed_chunk_length = current_chunk_size if embedded else 0
        f.write(struct.pack("3I4I", 0x55AA1234, 2, tree_length, embed_chunk_length, len(archive_md5_entries), 48, 0))
        header_len = f.tell()

        tree_bytes = bytearray()
        for ext, relpaths in tree.items():
            tree_bytes.extend(ext.encode("utf-8") + b"\x00")
            for relpath, file_entries in relpaths.items():
                tree_bytes.extend(relpath.encode("utf-8") + b"\x00")
                for name, full_name, src_path, key in file_entries:
                    tree_bytes.extend(name.encode("utf-8") + b"\x00")
                    crc, archive_idx, offset, length = file_entries_meta[key]
                    tree_bytes.extend(struct.pack("IHHIIH", crc, 0, archive_idx, offset, length, 0xFFFF))
                tree_bytes.extend(b"\x00")
            tree_bytes.extend(b"\x00")
        tree_bytes.extend(b"\x00")

        assert len(tree_bytes) == tree_length, f"Tree length mismatch: expected {tree_length}, got {len(tree_bytes)}"
        f.write(tree_bytes)
        if embedded:
            f.seek(header_len + tree_length + embed_chunk_length)
        f.write(archive_md5_entries)

        # Hashes: tree_checksum, archive_md5_entries_checksum, file_checksum
        tree_checksum = hashlib.md5(tree_bytes).digest()
        archive_md5_checksum = hashlib.md5(archive_md5_entries).digest()

        file_checksum = hashlib.md5()
        f.seek(0)
        data_length = header_len + tree_length + embed_chunk_length + len(archive_md5_entries)
        file_checksum.update(f.read(data_length))
        file_checksum.update(tree_checksum)
        file_checksum.update(archive_md5_checksum)

        f.seek(data_length)
        f.write(tree_checksum)
        f.write(archive_md5_checksum)
        f.write(file_checksum.digest())


@timing.timed("vpk extract")
def extract(vpk_to_extract_from, paths, path_to_extract_to=base.build_dir):
    if isinstance(paths, str):
        paths = [paths]

    # The Rust helper takes the whole job when it can; anything it refuses (a path that
    # is not in the archive, a binary that is older than the archive) falls back to the
    # Python reader below, which also reports the missing entries.
    pending = [path for path in paths if not os.path.exists(os.path.join(path_to_extract_to, path))]
    if pending and vpk_native.extract(getattr(vpk_to_extract_from, "vpk_path", None), path_to_extract_to, paths):
        for path in pending:
            output.add_text("&extracting_terminal", path, indent=True)
        return

    # A refused job may have written some of the files before giving up. They did not
    # exist before this call, so dropping them costs nothing and stops the reader below
    # from skipping a half-written file just because something with that name is there.
    for path in pending:
        fs.remove_path(os.path.join(path_to_extract_to, path))

    vpk_lock = threading.Lock()

    def extract_file(path):
        if not os.path.exists(full_path := os.path.join(path_to_extract_to, path)):  # extract files from VPK only once
            output.add_text("&extracting_terminal", path, indent=True)
            with vpk_lock:
                pakfile = vpk_to_extract_from.get_file(path)

            if pakfile:
                fs.create_dirs(os.path.dirname(full_path))
                pakfile.save(full_path)
            else:
                log.write_warning(f"File not found in VPK: {path}")

    parallel.run_parallel(extract_file, paths, "Extraction")


@timing.timed("vpk dump")
def dump(vpk_obj, output_dir, check_exists=True):
    # Unpacking a whole archive is exactly what the helper is for; `check_exists` decides
    # whether the entries it finds already there are left alone. A refusal (a path it will
    # not write, a pak it cannot read) falls through to the reader below.
    if vpk_native.extract(
        getattr(vpk_obj, "vpk_path", None),
        output_dir,
        None,
        force=not check_exists,
        timing_parent="vpk dump",
    ):
        return

    for filepath in vpk_obj:
        # Sanitize filepath to prevent invalid characters or quotes
        clean_path = filepath.strip().strip('"').strip("'").replace("\\", "/").lstrip("/")
        if not clean_path:
            continue

        full_path = os.path.join(output_dir, clean_path)
        if check_exists and os.path.exists(full_path):
            continue

        fs.create_dirs(os.path.dirname(full_path))
        vpk_obj.get_file(filepath).save(full_path)


VERIFY_REPORT_LIMIT = 5
VERIFY_JUNK_SUFFIXES = (".tmp", ".partial", ".download", ".crdownload")


class PackUnverifiable(RuntimeError):
    """The archive could not be inspected at all, which says nothing about its content.

    Opening a pak can fail for reasons that have nothing to do with the pak - a locked
    file, a handle limit - and reporting those as "the pak is broken" would throw away a
    perfectly good build.
    """


def _entry_length(meta) -> int:
    """Bytes an index entry stands for: preloaded data plus the part in a chunk file."""
    if isinstance(meta, dict):
        return (meta.get("preload_length", 0) or 0) + (meta.get("file_length", 0) or 0)
    # read_index_iter() yields (preload, crc32, preload_length, archive, offset, length)
    preload_length, file_length = meta[2], meta[5]
    return (preload_length or 0) + (file_length or 0)


# The pak built by this run is looked at more than once - the self-check compares it with
# the folder, the marker check asks whether it is Minify's - and reading an index of
# thousands of entries twice is a large part of the self-check. One archive is kept here.
_entries_cache: tuple[tuple, dict] | None = None


def _pak_sizes(pak_path) -> dict:
    """Entry sizes of an archive, parsed once per run for a given file.

    The index is read in one pass on purpose. `VPK.get_file()` opens a file handle per
    entry and keeps it open, so asking it about every entry of a real pak - thousands of
    files - runs the process out of descriptors on Windows (CRT limit: 512).
    """
    global _entries_cache
    try:
        stat = os.stat(pak_path)
    except OSError:
        stat = None
    key = (str(pak_path), getattr(stat, "st_mtime_ns", 0), getattr(stat, "st_size", 0))
    if _entries_cache is not None and _entries_cache[0] == key:
        return _entries_cache[1]

    pak = load_index(vpk.open(pak_path))
    sizes = {filepath: _entry_length(meta) for filepath, meta in pak.items()}
    _entries_cache = (key, sizes)
    return sizes


def _folder_entries(root_dir):
    """`(pak path, size)` for every file under a folder.

    `os.walk` plus `os.path.getsize` asks the filesystem about every file a second time;
    the size is already in the directory listing the walk just read.
    """
    stack = [(root_dir, "")]
    while stack:
        directory, prefix = stack.pop()
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    stack.append((entry.path, f"{prefix}{entry.name}/"))
                    continue
                yield f"{prefix}{entry.name}", entry.stat(follow_symlinks=False).st_size


def verify_pack(pak_path, source_dir, blanks=None):
    """Self-check of a freshly built pak against the folder it was built from.

    Returns `(checked, missing, wrong_size, leftovers)`. A pak that cannot be read or
    holds nothing raises: `PackUnverifiable` when the archive could not be inspected,
    `RuntimeError` when it is genuinely empty.

    `blanks` are the entries the pak carries in place of a file on disk; they are checked
    like the rest, which is the only way to notice a build that dropped them.
    """
    try:
        sizes = _pak_sizes(pak_path)
    except OSError as error:
        raise PackUnverifiable(str(error)) from error
    except Exception as error:
        raise RuntimeError(str(error)) from error
    if not sizes:
        raise RuntimeError("the pak holds no files")

    missing = []
    wrong_size = []
    leftovers = []
    checked = 0
    packed_from_disk = set()
    for relative, size in _folder_entries(source_dir):
        packed_from_disk.add(relative)
        checked += 1
        if relative.lower().endswith(VERIFY_JUNK_SUFFIXES):
            leftovers.append(relative)
        packed = sizes.get(relative)
        if packed is None:
            missing.append(relative)
            continue
        if packed != size:
            wrong_size.append(f"{relative} ({packed} != {size})")

    for path, template in usable_blanks(blanks).items():
        if path in packed_from_disk:
            continue
        checked += 1
        packed = sizes.get(path)
        if packed is None:
            missing.append(path)
            continue
        expected = os.path.getsize(template)
        if packed != expected:
            wrong_size.append(f"{path} ({packed} != {expected})")

    return checked, sorted(missing), sorted(wrong_size), sorted(leftovers)


def remove_pak_family(pak_dir_path):
    """Deletes a directory pak and its chunk files (pak66_dir.vpk, pak66_000.vpk, ...)."""
    base_name = os.path.splitext(pak_dir_path)[0]
    prefix = os.path.basename(base_name[:-4] if base_name.endswith("_dir") else base_name)
    directory = os.path.dirname(pak_dir_path) or "."
    if not os.path.isdir(directory):
        return
    for item in os.listdir(directory):
        if item.startswith(f"{prefix}_") and item.endswith(".vpk"):
            fs.remove_path(os.path.join(directory, item))


def is_minify_pak(vpk_path):
    """
    Determines whether a VPK file was generated by Minify by checking for the
    metadata marker files that dump_metadata() packs into created Paks.
    """
    marker_files = ["minify_mods.json", "minify_vpk_mods.txt", "minify_version.txt"]

    try:
        entries = _pak_sizes(vpk_path)
    except Exception:
        return False
    return any(marker in entries for marker in marker_files)


def dump_metadata(target_dir, mod_name=None, vpk_mods=None, extra_lists=None):
    """
    Standardizes metadata files for generated Paks.
    - target_dir: Where to dump.
    - mod_name: If provided, creates {mod_name}.txt (for single mod patches).
    - vpk_mods: List of VPK mod names for minify_vpk_mods.txt.
    - extra_lists: Dict of {filename: [lines]} for additional metadata files.
    """
    if config.get("opt_out_vpk_metadata"):
        return

    # 1. Base Info
    if mod_name is None:
        shutil.copy(base.mods_config_dir, os.path.join(target_dir, "minify_mods.json"))
    else:
        open(os.path.join(target_dir, f"{mod_name}.txt"), "w").close()

    # 2. Lists
    if vpk_mods:
        with utils.open_utf8(os.path.join(target_dir, "minify_vpk_mods.txt"), "w") as f:
            f.write("\n".join(vpk_mods))

    if extra_lists:
        for filename, lines in extra_lists.items():
            with utils.open_utf8(os.path.join(target_dir, filename), "w") as f:
                f.write("\n".join(lines))

    # 3. Minify Version
    with utils.open_utf8(os.path.join(target_dir, "minify_version.txt"), "w") as f:
        f.write(base.VERSION)

    # 4. Dota Version (steam.inf)
    if os.path.exists(constants.dota_steam_inf_path):
        shutil.copy(constants.dota_steam_inf_path, os.path.join(target_dir, "steam.inf"))
