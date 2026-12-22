"""What `resourcecompiler` made of the staged sources, kept between patch runs.

The compile step hands the compiler the whole staged tree every run, and the compiler rebuilds
every source in it - a few seconds of a warm patch that usually has nothing new to do. What it
makes of a source depends only on that source's bytes, on the sources next to it that it names
(a model reads its .dmx meshes) and on the compiler itself, so the answers are kept in
`cache/compiled`. The scan hashes every source once, and the neighbours ride in the key by
content as well as name, so a mesh that changes under a model recompiles the model instead
of restoring what the old mesh made of it.

The compile step puts back the answers it recognises, removes those sources from the input,
and hands the compiler only what is left. Every answer is an entry of its own, written last
like every other entry in the cache, so a run cancelled halfway costs nothing more than
compiling again next time.

What is left matters as much as what was taken out: the compiler scans its whole input
before it compiles anything, so a run with one changed source still paid for looking at
every mesh beside the restored ones. `trim_input` therefore also takes out the inert files
of folders whose compilable sources were all restored, and puts copy-through files (and
already-compiled files a mod shipped) in the output itself, in every run.
"""

import hashlib
import os
import shutil

from core import base, constants, fs
from patch import file_cache

# Bump when the layout or the meaning of a key changes; old entries are then simply missed.
CACHE_VERSION = "2"
ROOT = "compiled"
# The suffix `resourcecompiler` adds to what it compiles: `models/a.vmdl` -> `models/a.vmdl_c`.
COMPILED_SUFFIX = "_c"
# A source larger than this is compiled every run: hashing it would cost what compiling it
# saves. Models, materials and particles are small; their meshes ride along as companions.
MAX_SOURCE_BYTES = 8 * 1024 * 1024
# What one patch's worth of compiled sources may take on disk.
MAX_CACHE_BYTES = 3 * 1024 * 1024 * 1024

# Extensions the compiler turns into a compiled file of its own. A source with one of these
# that produced nothing is a compile that went wrong, not a file the compiler ignores, so
# it is never marked inert below: forgetting it would silently drop a model.
COMPILES_EXTENSIONS = frozenset(
    {
        ".vmdl",
        ".vmat",
        ".vtex",
        ".vpcf",
        ".vdata",
        ".vanim",
        ".vanimgraph",
        ".vsnd",
        ".vxml",
        ".vcss",
        ".vjs",
        ".vmap",
        ".xml",
        ".css",
        ".js",
        ".png",
        ".jpg",
        ".jpeg",
        ".tga",
        ".bmp",
        ".gif",
        ".psd",
        ".hdr",
        ".exr",
        ".wav",
        ".mp3",
        ".ogg",
        ".bin",
        ".kv",
        ".kv3",
    }
)

# Extensions the compiler renames rather than suffixes: a `.css` source becomes a `.vcss_c`,
# an `.xml` one a `.vxml_c`, a picture a `.vtex_c`. Looking for the output as
# `source + "_c"` missed every one of those, so they were recompiled on every run while the
# rest of the tree was restored - on one machine, about a second and a half of every
# changed patch. The naive name stays a fallback candidate in `_produced_relative`, so a
# wrong guess here costs nothing.
COMPILED_RENAMES = {
    ".css": ".vcss_c",
    ".js": ".vjs_c",
    ".xml": ".vxml_c",
    ".png": ".vtex_c",
    ".jpg": ".vtex_c",
    ".jpeg": ".vtex_c",
    ".tga": ".vtex_c",
    ".bmp": ".vtex_c",
    ".gif": ".vtex_c",
    ".psd": ".vtex_c",
    ".hdr": ".vtex_c",
    ".exr": ".vtex_c",
    ".wav": ".vsnd_c",
    ".mp3": ".vsnd_c",
    ".ogg": ".vsnd_c",
}


def _compiled_candidates(relative: str) -> list[str]:
    """Where the compiler's answer for this source would be, renamed first, naive second."""
    stem, ext = os.path.splitext(relative)
    candidates = []
    renamed = COMPILED_RENAMES.get(ext.lower())
    if renamed is not None:
        candidates.append(stem + renamed)
    if stem + ext + COMPILED_SUFFIX not in candidates:
        candidates.append(stem + ext + COMPILED_SUFFIX)
    return candidates


def _produced_relative(relative: str, output_dir) -> str | None:
    """The compiled file this source actually produced, or `None` when it produced none."""
    for candidate in _compiled_candidates(relative):
        if os.path.isfile(os.path.join(output_dir, candidate)):
            return candidate
    return None


# The two notes a source can earn from a compile that made nothing of it: the compiler only
# reads it (a model's .dmx meshes), or it copies it through unchanged. Either way the answer
# is kept, because all a warm run would do with the file is start the compiler to learn it
# again - a second and a half of scanning on the machine this was measured on.
INERT = "inert"
COPY_THROUGH = "copy-through"


def rescomp_stamp() -> str:
    """Identifies the compiler a cached output came out of."""
    return file_cache.stamp(constants.dota_resource_compiler_path)


def prune(max_age_days: int = file_cache.CACHE_DAYS) -> None:
    file_cache.prune(ROOT, max_age_days, MAX_CACHE_BYTES)


def scan(input_dir) -> dict[str, tuple[str, str, str | None]]:
    """Every source in a staged tree, with what a compile of it depends on: the other sources
    in its folder, by name, size and content, and the source's own content digest.

    The snapshot is taken before anything is restored, because restoring takes sources out of
    the tree: a key that moved whenever a sibling was restored would never be found again on
    the next run.

    Each source is read once, here. Reading it again in `restore`, `pending` and `collect`
    measured half a second on a warm patch - most of what the compiled cache phase cost once
    the compiler itself was skipped. A source too large to hash keeps a `None` digest and is
    compiled every run, as before.
    """
    folders: dict[str, list[str]] = {}
    for folder, _, names in os.walk(input_dir):
        for name in names:
            if name.endswith(COMPILED_SUFFIX):
                # Already compiled: the compiler copies these through and they are not what
                # it reads to compile anything else.
                continue
            folders.setdefault(folder, []).append(os.path.join(folder, name))

    sources: dict[str, tuple[str, str, str | None]] = {}
    for paths in folders.values():
        described: dict[str, tuple[str, str | None]] = {}
        companions = []
        for path in paths:
            relative = os.path.relpath(path, input_dir)
            try:
                size = os.path.getsize(path)
            except OSError:
                size, digest = 0, None
            else:
                digest = _digest(path, size)
            described[path] = (relative, digest)
            companions.append(f"{relative}:{size}:{digest if digest is not None else size}")
        joined = "\n".join(sorted(companions))
        for path, (relative, digest) in described.items():
            sources[path] = (relative, joined, digest)
    return sources


def _digest(path, size) -> str | None:
    """The content hash a source is keyed by, or `None` when it is not worth hashing."""
    if size > MAX_SOURCE_BYTES:
        return None
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as file:
            for block in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        return None
    return digest.hexdigest()


def _key(relative: str, companions: str, digest: str, stamp: str) -> str:
    return file_cache.key(CACHE_VERSION, ROOT, relative, digest, companions, stamp)


def restore(sources, output_dir, stamp=None) -> int:
    """Puts back what the compiler made of unchanged sources, and returns how many.

    A source that was restored is removed from the input folder, so the compiler is not asked
    for it again. Nothing in the output folder is touched except the restored compiled files:
    what a mod brought already compiled is not ours to move.
    """
    stamp = rescomp_stamp() if stamp is None else stamp
    restored = 0
    for path, (relative, companions, digest) in sources.items():
        if digest is None:
            continue
        key = _key(relative, companions, digest, stamp)
        if not file_cache.read_tree(ROOT, key, output_dir):
            continue
        fs.remove_path(path)
        restored += 1
    return restored


def collect(sources, output_dir, stamp=None) -> int:
    """Keeps what the compiler just made of each source it compiled, and returns how many."""
    stamp = rescomp_stamp() if stamp is None else stamp
    stored = 0
    for path, (relative, companions, digest) in sources.items():
        if not os.path.isfile(path):
            # Restored from the cache on this run: its answer is already kept.
            continue
        produced_relative = _produced_relative(relative, output_dir)
        if produced_relative is not None:
            produced = os.path.join(output_dir, produced_relative)
            if digest is None:
                continue
            key = _key(relative, companions, digest, stamp)
            if file_cache.has(ROOT, key):
                continue
            staging = os.path.join(base.cache_dir, "compile-staging", key)
            try:
                target = os.path.join(staging, produced_relative)
                fs.create_dirs(os.path.dirname(target))
                shutil.copy2(produced, target)
                file_cache.store_tree(ROOT, key, staging)
            except OSError:
                continue
            finally:
                fs.remove_path(staging)
            stored += 1
            continue
        # The compiler made nothing of this source. For most extensions that is exactly
        # what it does with a file it only reads, and for a few it copies the file through
        # unchanged instead; either answer is learned from this compile and kept, so the
        # next run does not start the compiler just to scan the file again. An extension
        # the compiler is known to compile is the exception: no output from one of those
        # means something went wrong, and marking it would forget the source for good.
        if os.path.splitext(path)[1].lower() in COMPILES_EXTENSIONS:
            continue
        if digest is None:
            continue
        key = _key(relative, companions, digest, stamp)
        if file_cache.marked(ROOT, key, INERT) or file_cache.marked(ROOT, key, COPY_THROUGH):
            continue
        if os.path.isfile(os.path.join(output_dir, relative)):
            file_cache.mark(ROOT, key, COPY_THROUGH)
        else:
            file_cache.mark(ROOT, key, INERT)
    return stored


def pending(sources, stamp=None) -> int:
    """How many of the sources left in the input the compiler still has something to do with.

    A restored source is no longer in the input and does not count. Neither does one a
    previous compile made nothing of and copied nothing for (`INERT`), or copied through
    (`COPY_THROUGH`): those bytes have had their answer, and starting the compiler to scan
    them again is most of what a warm compile cost. A source too large to key counts, as
    does anything never compiled: when in doubt the compiler is asked.
    """
    stamp = rescomp_stamp() if stamp is None else stamp
    count = 0
    for path, (relative, companions, digest) in sources.items():
        if not os.path.isfile(path):
            continue
        if digest is None:
            count += 1
            continue
        key = _key(relative, companions, digest, stamp)
        if file_cache.marked(ROOT, key, INERT) or file_cache.marked(ROOT, key, COPY_THROUGH):
            continue
        count += 1
    return count


def _copy_if_missing(path, output_dir, relative) -> bool:
    destination = os.path.join(output_dir, relative)
    if os.path.exists(destination):
        return False
    try:
        fs.create_dirs(os.path.dirname(destination))
        shutil.copy2(path, destination)
    except OSError:
        return False
    return True


def copy_throughs(sources, input_dir, output_dir, stamp=None) -> int:
    """Puts back, without the compiler, what it would only have copied through unchanged.

    For the run that skips the compiler: the files still in the input are ones it makes
    nothing of, ones it copies through, and any already-compiled file a mod shipped. The
    compiled files and the copy-throughs belong in the output beside the restored answers,
    and are put there only where the output has nothing yet, so a restored answer always
    wins over a shipped one.
    """
    stamp = rescomp_stamp() if stamp is None else stamp
    copied = 0
    for path, (relative, companions, digest) in sources.items():
        if not os.path.isfile(path):
            continue
        if digest is None:
            continue
        key = _key(relative, companions, digest, stamp)
        if not file_cache.marked(ROOT, key, COPY_THROUGH):
            continue
        if _copy_if_missing(path, output_dir, relative):
            copied += 1
    for folder, _, names in os.walk(input_dir):
        for name in names:
            if not name.endswith(COMPILED_SUFFIX):
                continue
            path = os.path.join(folder, name)
            if _copy_if_missing(path, output_dir, os.path.relpath(path, input_dir)):
                copied += 1
    return copied


def _compilable(path) -> bool:
    return os.path.splitext(path)[1].lower() in COMPILES_EXTENSIONS


def trim_input(sources, input_dir, output_dir, stamp=None) -> int:
    """Takes out of the compiler's input everything this run has already answered for.

    Three kinds of file leave, and the count returned is how many did:

    - A copy-through file is put in the output here, where the output has nothing yet, and
      taken out: the compiler would only have copied it unchanged on its way past.
    - An inert file leaves when every compilable source in its folder was restored. It is
      only ever read while compiling a neighbour in that folder, and none of them is being
      compiled. In a folder still waiting on the compiler it stays, meshes and all.
    - An already-compiled file a mod shipped is put in the output and taken out, unless
      its source is still in the input waiting to be compiled: then it stays, and which of
      the two the output ends up with is the compiler's call, as it always was.

    A file that could not be put in the output stays in the input for the compiler. The
    compiler scans its whole input before compiling anything - on the machine this was
    measured on, that scan was most of a changed run's compile - so what leaves here is
    what a one-file change no longer pays for.
    """
    stamp = rescomp_stamp() if stamp is None else stamp
    present = {relative for path, (relative, _, _) in sources.items() if os.path.isfile(path)}
    # A shipped compiled file belongs to a present source under any of its candidate names:
    # `styles.css` pending means `styles.vcss_c` in the input stays the compiler's business.
    present_compiled = {candidate for relative in present for candidate in _compiled_candidates(relative)}
    settled: set[str] = set()
    folders: dict[str, list[str]] = {}
    for path in sources:
        folders.setdefault(os.path.dirname(path), []).append(path)
    for folder, paths in folders.items():
        compilable = [path for path in paths if _compilable(path)]
        if compilable and all(not os.path.isfile(path) for path in compilable):
            settled.add(folder)

    trimmed = 0
    for path, (relative, companions, digest) in sources.items():
        if not os.path.isfile(path) or digest is None:
            continue
        key = _key(relative, companions, digest, stamp)
        if file_cache.marked(ROOT, key, COPY_THROUGH):
            _copy_if_missing(path, output_dir, relative)
            if os.path.exists(os.path.join(output_dir, relative)):
                fs.remove_path(path)
                trimmed += 1
        elif file_cache.marked(ROOT, key, INERT) and os.path.dirname(path) in settled:
            fs.remove_path(path)
            trimmed += 1

    for folder, _, names in os.walk(input_dir):
        for name in names:
            if not name.endswith(COMPILED_SUFFIX):
                continue
            path = os.path.join(folder, name)
            relative = os.path.relpath(path, input_dir)
            if relative in present_compiled:
                continue
            _copy_if_missing(path, output_dir, relative)
            if os.path.exists(os.path.join(output_dir, relative)):
                fs.remove_path(path)
                trimmed += 1
    return trimmed
