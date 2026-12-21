"""Optional Rust helper for VPK work.

The helper is built from `rust/minify-vpk`. When its binary is installed it takes over
the heavy parts and every caller keeps the pure Python code as a fallback: a missing,
older or broken binary must never stop a patch, it just makes it slower.
"""

import os
import subprocess
import time

from core import base, fs, log, timing, utils

HELPER_NAME = "minify-vpk.exe" if os.name == "nt" else "minify-vpk"
HELPER_TIMEOUT = 1800
EXTRACT_TIMING = "rust helper"
PACK_TIMING = "rust helper"
EXTRACT_PARENT = "vpk extract"
PACK_PARENT = "vpk pack"


def binary_path():
    """Path of the helper binary, or None when it is not installed."""
    override = os.environ.get("MINIFY_VPK_BIN")
    if override:
        return override if os.path.isfile(override) else None
    packaged = os.path.join(base.bin_dir, HELPER_NAME)
    return packaged if os.path.isfile(packaged) else None


def _run(*args):
    binary = binary_path()
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=HELPER_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write_warning(f"minify-vpk could not run ({error}), using the Python VPK code instead")
        return None
    if result.returncode != 0:
        reason = (result.stderr or "").strip() or f"exit code {result.returncode}"
        log.write_warning(f"minify-vpk refused the job ({reason}), using the Python VPK code instead")
        return None
    return result


def extract(pak_path, target_dir, paths, force=False, timing_parent=EXTRACT_PARENT):
    """Extract the listed entries with the helper. False means "do it in Python".

    Without `paths` the whole archive is unpacked, which is what a dump asks for. Existing
    files are skipped unless `force` is set.
    """
    if not pak_path:
        return False
    args = ["extract", str(pak_path), str(target_dir)]
    for path in paths or ():
        args += ["--only", str(path)]
    if force:
        args.append("--force")
    started = time.perf_counter()
    if _run(*args) is None:
        return False
    timing.record(EXTRACT_TIMING, time.perf_counter() - started, parent=timing_parent)
    return True


def blank_list_path():
    """Where this run hands the helper the entries it has to build itself."""
    return os.path.join(base.cache_dir, "blank-list.txt")


def write_blank_list(blanks) -> str:
    """Writes `pak path<TAB>blank file` lines and returns the path of the list.

    The helper takes a blank entry from the file it names, so tens of thousands of tiny
    files never have to exist on disk at all.
    """
    path = blank_list_path()
    fs.create_dirs(os.path.dirname(path))
    with utils.open_utf8(path, "w") as file:
        # One write: a patch hides tens of thousands of files, and handing each line over on
        # its own costs more than the text it writes.
        file.write("\n".join(f"{pak_path}\t{template}" for pak_path, template in blanks.items()))
    return path


def pack(source_dir, output_vpk_dir_path, chunk_size, blanks=None):
    """Build the archive family with the helper. False means "do it in Python"."""
    args = ["create", str(source_dir), str(output_vpk_dir_path), "--force"]
    if chunk_size is not None:
        args += ["--chunk-size", str(chunk_size)]
    if blanks:
        try:
            args += ["--blank-list", write_blank_list(blanks)]
        except OSError as error:
            # The Python packer below builds the same entries and needs no list.
            log.write_warning(f"minify-vpk could not be handed the blank entries ({error}), using the Python VPK code")
            return False
    started = time.perf_counter()
    if _run(*args) is None:
        return False
    timing.record(PACK_TIMING, time.perf_counter() - started, parent=PACK_PARENT)
    return True


def list_paths(pak_path):
    """Every entry name of an archive, or None to let the Python parser do it.

    The helper reads an index far faster than `vpk` does: the game's hundred thousand
    entries take about a second in Python and a fraction of that here, which is what a
    rebuilt file list costs.
    """
    if not pak_path:
        return None
    binary = binary_path()
    if binary is None:
        return None
    try:
        result = subprocess.run(
            [binary, "list", str(pak_path)],
            capture_output=True,
            check=False,
            timeout=HELPER_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as error:
        log.write_warning(f"minify-vpk could not list an archive ({error}), using the Python VPK code instead")
        return None
    if result.returncode != 0:
        reason = (result.stderr or b"").decode("utf-8", "replace").strip() or f"exit code {result.returncode}"
        log.write_warning(f"minify-vpk refused to list an archive ({reason}), using the Python VPK code instead")
        return None

    paths = []
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        # Each line is `path size crc32`, and a path may contain spaces.
        name = line.rsplit(" ", 2)[0].strip()
        if name:
            paths.append(name)
    return paths or None
