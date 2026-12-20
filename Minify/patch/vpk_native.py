"""Optional Rust helper for VPK work.

The helper is built from `rust/minify-vpk`. When its binary is installed it takes over
the heavy parts and every caller keeps the pure Python code as a fallback: a missing,
older or broken binary must never stop a patch, it just makes it slower.
"""

import os
import subprocess
import time

from core import base, log, timing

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


def extract(pak_path, target_dir, paths):
    """Extract the listed entries with the helper. False means "do it in Python"."""
    if not pak_path or not paths:
        return False
    args = ["extract", str(pak_path), str(target_dir)]
    for path in paths:
        args += ["--only", str(path)]
    started = time.perf_counter()
    if _run(*args) is None:
        return False
    timing.record(EXTRACT_TIMING, time.perf_counter() - started, parent=EXTRACT_PARENT)
    return True


def pack(source_dir, output_vpk_dir_path, chunk_size):
    """Build the archive family with the helper. False means "do it in Python"."""
    args = ["create", str(source_dir), str(output_vpk_dir_path), "--force"]
    if chunk_size is not None:
        args += ["--chunk-size", str(chunk_size)]
    started = time.perf_counter()
    if _run(*args) is None:
        return False
    timing.record(PACK_TIMING, time.perf_counter() - started, parent=PACK_PARENT)
    return True
