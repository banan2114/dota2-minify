import fnmatch
import os
import re
import subprocess

try:
    import jsonc as json
except ImportError:
    import json

import conditions
from core import base, constants, fs, log, output, parallel, timing, utils
from patch import decompile_cache, manifest_utils, vpk_native

# Where the helper unpacks the assets a remap targets before they are read. One patch at a
# time owns it: it is emptied when a remap starts and when the last one is done with it.
SCRATCH_DIR = os.path.join(base.cache_dir, "remap-scratch")

# The helper is handed its paths on the command line, and Windows stops at 32767 characters:
# a set that fits is unpacked in one call, a set that does not is unpacked rule by rule.
MAX_BATCHED_UNPACK_CHARS = 24000

# `fnmatch.filter` normalizes case on Windows (`normcase`, per entry); a pattern translated
# once and matched with the same case handling does the same job without touching each of
# the hundred thousand paths in the game's listing.
_CASE_INSENSITIVE = os.name == "nt"


def _compile_matcher(pattern: str):
    """A matcher for one pak path pattern, compiled once for the whole listing."""
    return re.compile(fnmatch.translate(pattern), re.IGNORECASE if _CASE_INSENSITIVE else 0).match


def _fits_one_command_line(paths) -> bool:
    """Whether the helper can be handed all of these paths at once."""
    budget = MAX_BATCHED_UNPACK_CHARS
    for path in paths:
        budget -= len(path) + len(" --only ")
        if budget < 0:
            return False
    return True


def _reset_scratch() -> None:
    """Empties what an earlier run left behind: this run's unpacking goes into a clean one."""
    if os.path.isdir(SCRATCH_DIR):
        fs.remove_path(SCRATCH_DIR)


def _unpack_targets(dota_pak_contents, paths) -> dict[str, str]:
    """Unpacks the listed pak entries with the helper: pak path -> file on disk.

    An empty answer means "read them from the pak instead"; the helper refuses a set with
    an entry it cannot find, and the caller's own reader reports those one by one.
    """
    if not paths:
        return {}
    pak_path = getattr(dota_pak_contents, "vpk_path", None)
    if not vpk_native.extract(pak_path, SCRATCH_DIR, paths, timing_parent="mod remap"):
        return {}

    unpacked = {}
    for path in paths:
        local = os.path.join(SCRATCH_DIR, *path.split("/"))
        if os.path.isfile(local):
            unpacked[path] = local
    return unpacked


def _drop_scratch() -> None:
    if os.path.isdir(SCRATCH_DIR):
        fs.remove_path(SCRATCH_DIR)


def process(remap_file: str, folder: str, dota_pak_contents, mod_cfg=None, mod_settings=None) -> None:
    """Processes remap.json for a mod: match targeted compiled resources and remap the
    references in their decompiled source."""
    if not os.path.exists(remap_file):
        return
    decompile_cache.prune()
    try:
        _apply(remap_file, dota_pak_contents, folder, mod_cfg, mod_settings)
    finally:
        _drop_scratch()


def _apply(remap_file: str, dota_pak_contents, folder: str, mod_cfg, mod_settings) -> None:
    try:
        with utils.open_utf8(remap_file) as file:
            rules: dict = json.load(file)
    except Exception as e:
        log.write_warning(f"Failed to parse remap.json for {folder}: {e}")
        return

    settings = manifest_utils.get_effective_settings(mod_cfg, mod_settings)

    # Rules are resolved first and their assets unpacked in one go: opening the game's pak
    # in the helper costs about a second, which used to be paid once per rule - two rules
    # were most of a remap's time before any file was read.
    plans: list[tuple[dict[str, str], list[str]]] = []

    for target_pattern, rule_val in rules.items():
        if not target_pattern or not rule_val or not isinstance(rule_val, dict):
            continue

        target_pattern = manifest_utils.interpolate_variables(target_pattern, settings)

        cond = rule_val.get("if") or rule_val.get("condition")
        if cond is not None and not manifest_utils.evaluate_condition(cond, settings):
            continue

        raw_redirects = (
            rule_val.get("redirects")
            if "redirects" in rule_val and isinstance(rule_val["redirects"], dict)
            else rule_val
        )

        redirect_map: dict[str, str] = {}
        for src_ref, dst_ref in raw_redirects.items():
            if src_ref in ("if", "condition", "redirects"):
                continue
            if isinstance(dst_ref, str):
                src_clean = manifest_utils.interpolate_variables(src_ref, settings)
                dst_clean = manifest_utils.interpolate_variables(dst_ref, settings)
                redirect_map[src_clean] = dst_clean
            elif isinstance(dst_ref, dict):
                sub_cond = dst_ref.get("if") or dst_ref.get("condition")
                if sub_cond is not None and not manifest_utils.evaluate_condition(sub_cond, settings):
                    continue
                target_str = dst_ref.get("target") or dst_ref.get("dst") or dst_ref.get("to")
                if target_str:
                    src_clean = manifest_utils.interpolate_variables(src_ref, settings)
                    dst_clean = manifest_utils.interpolate_variables(str(target_str), settings)
                    redirect_map[src_clean] = dst_clean

        if not redirect_map:
            continue

        with timing.phase("remap target matching"):
            if any(c in target_pattern for c in ("*", "?", "[")):
                matcher = _compile_matcher(target_pattern)
                target_paths = [path for path in dota_pak_contents if matcher(path)]
            else:
                target_paths = [target_pattern]

        if not target_paths:
            log.write_warning(f"No assets found matching '{target_pattern}' in remap.json for {folder}")
            continue

        clean_paths = [path.strip().strip('"').strip("'").replace("\\", "/").lstrip("/") for path in target_paths]
        plans.append((redirect_map, clean_paths))

    if not plans:
        return

    # The compiled assets come out of the pak one 64 KiB read at a time in Python; the
    # helper unpacks a whole set in native code, so the slow part of a broad pattern is
    # done once instead of per file.
    unpacked: dict[str, str] = {}
    from_pak: list[str] = []
    seen: set[str] = set()
    for _, clean_paths in plans:
        for path in clean_paths:
            if path in seen:
                continue
            seen.add(path)
            if not os.path.exists(os.path.join(constants.minify_dota_compile_output_path, path)):
                from_pak.append(path)

    if from_pak:
        _reset_scratch()
        if _fits_one_command_line(from_pak):
            unpacked = _unpack_targets(dota_pak_contents, from_pak)
    from_pak_set = set(from_pak)

    stamp = decompile_cache.decompiler_stamp()

    for redirect_map, clean_paths in plans:
        # A set too large for one command line is unpacked rule by rule, the way it was
        # always done, so the helper is never asked for more than it can carry.
        missing = [path for path in clean_paths if path in from_pak_set and path not in unpacked]
        if missing:
            unpacked.update(_unpack_targets(dota_pak_contents, missing))

        jobs: list[tuple[str, bytes]] = []
        encoded_sources = tuple(src.encode("utf-8") for src in redirect_map)
        with timing.phase("remap asset reads"):
            for clean_path in clean_paths:
                try:
                    dest_file = os.path.join(constants.minify_dota_compile_output_path, clean_path)
                    if os.path.exists(dest_file):
                        with open(dest_file, "rb") as f:
                            data = f.read()
                    elif clean_path in unpacked:
                        with open(unpacked[clean_path], "rb") as f:
                            data = f.read()
                    else:
                        pakfile = dota_pak_contents.get_file(clean_path)
                        if not pakfile:
                            log.write_warning(f"Target asset '{clean_path}' not found in game VPK for {folder}")
                            continue
                        data = pakfile.read()

                    # Quick pre-check: only process if at least one redirect target is present
                    if not any(src in data for src in encoded_sources):
                        continue

                    jobs.append((clean_path, data))
                except Exception as e:
                    log.write_warning(f"Failed to process remap for '{clean_path}' in {folder}: {e}")

        def remap_one(job):
            clean_path, data = job
            try:
                remap_file_contents(clean_path, data)
            except Exception as e:
                log.write_warning(f"Failed to process remap for '{clean_path}' in {folder}: {e}")

        def remap_file_contents(clean_path, data):
            source_rel = clean_path.removesuffix("_c")
            out_source = os.path.join(base.build_dir, source_rel)
            key = decompile_cache.key(clean_path, data, stamp)

            fs.create_dirs(os.path.dirname(out_source))

            # A decompiled asset is not one file. A model arrives with the .dmx meshes and
            # animations it names, and the resource compiler reads them next to the model:
            # keeping only the model's text restored a build without them on every warm run,
            # and the compile failed with "DMX file does not exist". The cache keeps the
            # whole folder Source2Viewer filled and puts all of it back.
            if not decompile_cache.read_tree(key, base.build_dir):
                staging = os.path.join(SCRATCH_DIR, "decompile", key)
                fs.remove_path(staging)
                try:
                    temp_c = os.path.join(staging, clean_path)
                    fs.create_dirs(os.path.dirname(temp_c))
                    with open(temp_c, "wb") as f:
                        f.write(data)

                    staged_source = os.path.join(staging, source_rel)
                    res = subprocess.run(
                        [constants.s2v_exec_path, "-i", temp_c, "-d", "-o", staged_source],
                        capture_output=True,
                        text=True,
                        creationflags=subprocess.CREATE_NO_WINDOW if base.is_win else 0,
                    )
                    fs.remove_path(temp_c)

                    if res.returncode != 0 or not os.path.exists(staged_source):
                        log.write_warning(f"Failed to decompile '{clean_path}' for {folder}")
                        return

                    decompile_cache.store_tree(key, staging)
                    if not decompile_cache.copy_tree(staging, base.build_dir):
                        log.write_warning(f"Could not stage the decompiled files of '{clean_path}' for {folder}")
                        return
                finally:
                    fs.remove_path(staging)

            with utils.open_utf8(out_source) as f:
                source_content = f.read()

            for src_ref, dst_ref in redirect_map.items():
                source_content = source_content.replace(src_ref, dst_ref)

            with utils.open_utf8(out_source, "w") as f:
                f.write(source_content)

            output.add_text(f"Remapped references in {clean_path}", indent=True)

        decompiles = [(path, data) for path, data in jobs if path.endswith("_c") and conditions.workshop_installed]
        if decompiles:
            # Keep the pool at four until a real run shows that more subprocesses help:
            # Source2Viewer jobs can compete for CPU and filesystem bandwidth.
            with timing.phase("remap decompile"):
                parallel.run_parallel(remap_one, decompiles, "Remap decompile", workers=4)
