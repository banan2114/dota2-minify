import fnmatch
import os
import re
import subprocess

try:
    import jsonc as json
except ImportError:
    import json

import conditions
from core import base, constants, fs, log, output, parallel, utils
from patch import manifest_utils, vpk_native

# `fnmatch.fnmatch` normalizes case on Windows; matching the translated pattern does the
# same job against a pattern compiled once instead of once per pak entry.
_CASE_INSENSITIVE = os.name == "nt"

# Where the helper unpacks the assets a remap targets before they are read. One patch at a
# time owns it: it is emptied when a remap starts and when the last one is done with it.
SCRATCH_DIR = os.path.join(base.cache_dir, "remap-scratch")


def _compile_matcher(pattern: str):
    """A compiled matcher for one pak path pattern."""
    if _CASE_INSENSITIVE:
        pattern = pattern.lower()
    return re.compile(fnmatch.translate(pattern)).match


def _match(matcher, filepath: str) -> bool:
    return matcher(filepath.lower() if _CASE_INSENSITIVE else filepath) is not None


def _unpack_targets(dota_pak_contents, paths) -> dict[str, str]:
    """Unpacks the listed pak entries with the helper: pak path -> file on disk.

    An empty answer means "read them from the pak instead"; the helper refuses a set with
    an entry it cannot find, and the caller's own reader reports those one by one.
    """
    if not paths:
        return {}
    pak_path = getattr(dota_pak_contents, "vpk_path", None)
    if os.path.isdir(SCRATCH_DIR):
        fs.remove_path(SCRATCH_DIR)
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

        target_paths = []
        if any(c in target_pattern for c in ("*", "?", "[")):
            matcher = _compile_matcher(target_pattern)
            for filepath in dota_pak_contents:
                if _match(matcher, filepath):
                    target_paths.append(filepath)
        else:
            target_paths.append(target_pattern)

        if not target_paths:
            log.write_warning(f"No assets found matching '{target_pattern}' in remap.json for {folder}")
            continue

        # Reading the game VPK happens here, on this thread: the pak handle is shared with
        # the rest of the run and its reads are not independent. What is slow - one
        # Source2Viewer process per compiled file, each unpacking and decompiling - is the
        # only part worth handing to a pool, and a mod with a broad pattern can need a
        # dozen of them back to back.
        clean_paths = [path.strip().strip('"').strip("'").replace("\\", "/").lstrip("/") for path in target_paths]
        # The compiled assets come out of the pak one 64 KiB read at a time in Python; the
        # helper unpacks the whole set in native code, so the slow part of a broad pattern
        # is done once instead of per file.
        from_pak = [
            path
            for path in clean_paths
            if not os.path.exists(os.path.join(constants.minify_dota_compile_output_path, path))
        ]
        unpacked = _unpack_targets(dota_pak_contents, from_pak)

        jobs: list[tuple[str, bytes]] = []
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
                if not any(src.encode("utf-8") in data for src in redirect_map.keys()):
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
            fs.create_dirs(os.path.dirname(out_source))

            temp_c = os.path.join(base.build_dir, clean_path)
            fs.create_dirs(os.path.dirname(temp_c))
            with open(temp_c, "wb") as f:
                f.write(data)

            res = subprocess.run(
                [constants.s2v_exec_path, "-i", temp_c, "-d", "-o", out_source],
                capture_output=True,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if base.is_win else 0,
            )
            fs.remove_path(temp_c)

            if res.returncode != 0 or not os.path.exists(out_source):
                log.write_warning(f"Failed to decompile '{clean_path}' for {folder}")
                return

            with utils.open_utf8(out_source) as f:
                source_content = f.read()

            for src_ref, dst_ref in redirect_map.items():
                source_content = source_content.replace(src_ref, dst_ref)

            with utils.open_utf8(out_source, "w") as f:
                f.write(source_content)

            output.add_text(f"Remapped references in {clean_path}", indent=True)

        decompiles = [(path, data) for path, data in jobs if path.endswith("_c") and conditions.workshop_installed]
        if decompiles:
            # Four at a time: these are whole programs, and the ones here are short-lived.
            parallel.run_parallel(remap_one, decompiles, "Remap decompile", workers=4)
