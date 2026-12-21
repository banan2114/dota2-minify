"The universe"

import os
import shutil
import subprocess
import time
from typing import Optional

import jsonc
import vpk

# isort: split

import conditions
import helper
from core import (
    base,
    cancel,
    config,
    constants,
    fs,
    log,
    mods_shared,
    output,
    parallel,
    registry,
    steam,
    steps,
    timing,
    utils,
)

from patch import (
    blacklist,
    compile_cache,
    decompile_cache,
    file_cache,
    manifest_utils,
    pak_cache,
    rebuild_cache,
    util as patch_utils,
    remap_processor,
    replacer,
    styling,
    unins,  # noqa: F401  (reached as patch.unins by the interface and the uninstaller)
    validators,
    vpk_native,
    vpk_utils,
    xml_utils,
)

dota_version_changed = False


def clean_build_dirs():
    """Deletes the folders a run stages its work in.

    It happens at the end of a good run and at the end of a cancelled one, and it was the
    largest part of what the timing report could not account for.
    """
    with timing.phase("cleanup"):
        # The helper kept for the run's VPK jobs goes with the folders it worked in. It ends
        # on its own when this process does, even badly, but not before the exits are tidy.
        vpk_native.close_daemon()
        fs.remove_path(
            constants.minify_dota_compile_input_path,
            constants.minify_dota_compile_output_path,
            base.build_dir,
            base.replace_dir,
            base.merge_dir,
        )


def _names_list(names, limit: int = vpk_utils.VERIFY_REPORT_LIMIT) -> str:
    """First few paths for a message, so a broken pak does not flood the terminal."""
    shown = ", ".join(names[:limit])
    if len(names) > limit:
        shown = f"{shown}, +{len(names) - limit}"
    return shown


def _rebuild_fingerprint(number, explicit_mods, dota_version, mod_list, is_mod_active) -> str:
    """Everything the pak on disk was built from, as one digest.

    The active mods are settled the same way the mods loop settles them - the manifest's
    `always` against the checkbox or the explicit list - and their settings ride along,
    because a settings change rebuilds under the same folders. Between them they cover
    what a patch reads: the mods' own trees, the plugins, this package and the core it
    stages with, the blank files, and the stamps of the tools and archives.
    """
    active = []
    settings = {}
    for folder in mod_list:
        mod_cfg = manifest_utils.get_mod(os.path.join(base.mods_dir, folder))
        if is_mod_active(folder, mod_cfg.get("always", False)):
            active.append(folder)
            settings[folder] = config.get_mod(folder)

    here = os.path.dirname(os.path.abspath(__file__))
    helper_binary = vpk_native.binary_path()
    parts = {
        "version": base.VERSION,
        "dota_version": dota_version,
        "workshop": conditions.workshop_installed,
        "explicit_mods": sorted(set(explicit_mods)) if explicit_mods is not None else None,
        "number": number,
        "output_path": helper.output_path,
        "non_chunked_vpk": bool(config.get("non_chunked_vpk")),
        "opt_out_vpk_metadata": bool(config.get("opt_out_vpk_metadata")),
        "active_mods": active,
        "mod_settings": settings,
        "tools": {
            "resourcecompiler": compile_cache.rescomp_stamp(),
            "source2viewer": decompile_cache.decompiler_stamp(),
            "helper": file_cache.stamp(helper_binary) if helper_binary else "absent",
            "game_pak": vpk_utils.pak_stamp(constants.dota_game_pak_path),
            "core_pak": vpk_utils.pak_stamp(constants.dota_core_pak_path),
        },
    }
    roots = [os.path.join(base.mods_dir, folder) for folder in active]
    roots += [
        here,
        os.path.join(base.base_dir, "core"),
        os.path.join(base.base_dir, "helper.py"),
        os.path.join(base.base_dir, "conditions.py"),
        base.plugins_dir,
        base.blank_files_dir,
    ]
    return rebuild_cache.fingerprint(parts, roots)


def _finish_success(script_mods) -> None:
    """The tail of a good run: the steam options, the after-patch scripts, the report.

    A run that kept the pak already on disk ends here too: what it skipped was building,
    not the parts that leave the game the way the user configured it.
    """
    # handle language option automatically
    with timing.phase("steam options"):
        if config.get("fix_options"):
            steam.fix_boot_language()
            launch_needs_fix = bool(steam.fix_launch_options(check_only=True))
            prelaunch_needs_fix = bool(steam.add_prelaunch_to_launch_options(check_only=True))

            if launch_needs_fix or prelaunch_needs_fix:
                import psutil  # local on purpose: only this check asks for it

                steam_name = os.path.basename(steam.steam_executable_path)
                steam_running = any(p.info.get("name") == steam_name for p in psutil.process_iter(attrs=["name"]))

                if steam_running:
                    if base.is_win:
                        fs.open_thing(steam.steam_executable_path, "-exitsteam")
                    else:
                        subprocess.Popen(
                            ["bash", "-c", "steam -exitsteam"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )

                    steam_close_retries = 0
                    while any(p.info.get("name") == steam_name for p in psutil.process_iter(attrs=["name"])):
                        if steam_close_retries >= 3:
                            output.add_text("&failed_steam_close", 3, msg_type="error", indent=True)
                            break
                        output.add_text("&waiting_steam_to_close", indent=True)
                        time.sleep(2)
                        steam_close_retries += 1
                    time.sleep(1)

                launch_fixed = bool(steam.fix_launch_options())
                prelaunch_added = steam.add_prelaunch_to_launch_options()

                if steam_running and (launch_fixed or prelaunch_added or steam_close_retries < 3):
                    if base.is_win:
                        fs.open_thing(steam.steam_executable_path)
                    else:
                        subprocess.Popen(
                            ["bash", "-c", "steam"],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )

    with timing.phase("post-patch scripts"):
        helper.bulk_exec_script("after_patch", False, mods=script_mods)

    output.add_separator()
    output.add_text("&success_terminal", msg_type="success")
    output.add_text("&launch_option", config.get_locale(), msg_type="warning")

    if os.path.exists(base.log_warnings) and os.path.getsize(base.log_warnings) != 0:
        output.add_text("&minify_encountered_errors_terminal", msg_type="warning")


def patcher(number: int = 66, mods_string: Optional[str] = None, force_rebuild: bool = False):
    global dota_version_changed

    cancel.reset()
    pak_cache.reset()
    blacklist.reset()
    steps.reset()

    with timing.phase("checks"):
        if conditions.is_dota_running("&close_dota_terminal", "warning"):
            return

    steps.begin("prepare")
    with timing.phase("checks"):
        if not conditions.check_binaries():
            with timing.phase("dependencies"):
                conditions.resolve_dependencies()
            if not conditions.check_binaries():
                output.add_text("&failure_terminal", msg_type="error")
                return

    try:
        mod_list = constants.mods_with_order
        explicit_mods = None
        explicit_mods_set = set()

        if mods_string is not None:
            requested_mods = patch_utils.parse_mods_string(mods_string)
            if not requested_mods:
                output.add_text("No mods specified in --mods-string.", msg_type="error")
                return

            explicit_mods, missing_mods = patch_utils.select_mods(requested_mods, constants.mods_with_order)
            if missing_mods:
                output.add_text(f"Unknown mod(s) in --mods-string: {', '.join(missing_mods)}", msg_type="error")
                return

            explicit_mods_set = set(explicit_mods)
            mod_list = [mod for mod in constants.mods_with_order if mod in explicit_mods_set]
        else:
            mods_shared.enforce_locale_mod_states()

        script_mods = explicit_mods_set if explicit_mods is not None else None

        for item in os.listdir(base.logs_dir):
            # Update logs are kept: they are all that is left when an update goes wrong.
            if item.startswith("update_") and item.endswith(".log"):
                continue
            fs.remove_path(os.path.join(base.logs_dir, item))

        fs.create_dirs(
            base.cache_dir,
            base.build_dir,
            base.replace_dir,
            base.merge_dir,
            constants.minify_dota_compile_input_path,
            constants.minify_dota_tools_required_path,
        )

        blank_file_extensions = helper.get_blank_file_extensions()  # list of extensions in bin/blank-files

        # Trimmed: the file may or may not end with a newline, and that must not make an
        # unchanged game look like an updated one.
        current_dota_version = ""
        if os.path.exists(constants.dota_steam_inf_path):
            with utils.open_utf8(constants.dota_steam_inf_path) as f:
                current_dota_version = f.read().strip()

        cached_dota_version = ""
        if os.path.exists(base.dota_steam_inf_cache):
            with utils.open_utf8(base.dota_steam_inf_cache) as f:
                cached_dota_version = f.read().strip()

        # The cache is written where the data it guards gets refreshed: a cancelled or
        # crashed run must not leave a version stamp that hides stale contents next time.
        dota_version_changed = current_dota_version != cached_dota_version

        if explicit_mods is None:
            dependency_checkbox_states = [mods_shared.get_state(cb) for cb in mods_shared.mods_with_order]
            dependencies_resolved = False

            while not dependencies_resolved:
                for dependency_dict in constants.mod_dependencies_list:
                    for dependant, dependencies in dependency_dict.items():
                        if mods_shared.get_state(dependant):
                            for dependency in dependencies:
                                try:
                                    if not conditions.workshop_installed:
                                        workshop = False
                                        for method_path in conditions.workshop_required_methods:
                                            if os.path.exists(os.path.join(base.mods_dir, dependency, method_path)):
                                                workshop = True
                                                break
                                        if workshop:
                                            mods_shared.set_state(dependency, False)
                                        else:
                                            mods_shared.set_state(dependency, True)
                                    else:
                                        mods_shared.set_state(dependency, True)
                                except Exception:
                                    log.write_warning(
                                        f"Mod dependency {dependency} couldn't be resolved, might be that the mod doesn't exist."
                                    )
                new_states = [mods_shared.get_state(cb) for cb in mods_shared.mods_with_order]
                if sum(dependency_checkbox_states) == sum(new_states):
                    dependencies_resolved = True
                dependency_checkbox_states = new_states

        def is_mod_active(mod_name, always=False):
            if explicit_mods is not None:
                return mod_name in explicit_mods_set
            return always or mods_shared.get_state(mod_name)

        conflicts_found = mods_shared.find_conflicts(is_mod_active, mod_list)

        if conflicts_found:
            output.add_text("&conflicts_detected", msg_type="error")
            for conflict_mod, active_conflicts in conflicts_found.items():
                output.add_text(f"{conflict_mod} -> {', '.join(active_conflicts)}", msg_type="error")
            return
        cancel.checkpoint()

        # When nothing the pak is built from has changed since the last patch that passed
        # its self-check, the pak on disk already is this run's answer: staging, compiling
        # and packing it again would only arrive where it started. The fingerprint is the
        # guessing part, so it is kept honest by hashing the trees themselves, and the kept
        # pak is checked file by file against the sizes that patch recorded.
        rebuild_digest = None
        with timing.phase("rebuild check"):
            try:
                rebuild_digest = _rebuild_fingerprint(
                    number, explicit_mods, current_dota_version, mod_list, is_mod_active
                )
            except Exception:
                rebuild_digest = None
            pak_path = os.path.join(helper.output_path, f"pak{number:02d}_dir.vpk")
            unchanged = (
                not force_rebuild
                and not config.get("force_rebuild")
                and rebuild_digest is not None
                and rebuild_cache.matches(rebuild_digest, pak_path)
            )
        if unchanged:
            output.add_text(
                "Nothing has changed since the last successful patch: the pak already on "
                "disk was built from exactly these mods, settings and game files, so it "
                "was kept as it is. Pass --force-rebuild (or turn on the force rebuild "
                "setting) to build it again anyway.",
                indent=True,
            )
            _finish_success(script_mods)
            return
        # Reading the file list is the one expensive part of opening the game's pak, and
        # the run walks that list several times. It is kept in the cache the blacklist
        # lookups already read, and the archive itself is opened only if a file has to be
        # read in Python - the assets come out of it through the native helper.
        with timing.phase("game pak index"):
            dota_pak_contents = vpk_utils.open_game_pak(
                constants.dota_game_pak_path,
                base.gamepakcontents_file_dir,
                current_dota_version,
            )
        dota_extracts = []
        core_extracts = []

        if conditions.workshop_installed:
            styling_dictionary = {}
            xml_modifications = {}
        replacer_source_extracts = []
        replacer_targets = []

        # ---------------------------------- PRE-BUILD ------------------------------- #
        # ------------------------- Dump Base VPK Mods (Layer 1) --------------------- #
        # ---------------------------------------------------------------------------- #
        vpk_mods_to_merge = []
        for mod_name in mod_list:
            if mod_name.endswith(".vpk") and is_mod_active(mod_name):
                vpk_mods_to_merge.append(mod_name)

        if vpk_mods_to_merge:
            output.add_text("&merging_vpks")
            for mod_name in vpk_mods_to_merge:
                mod_path = os.path.join(base.mods_dir, mod_name)
                try:
                    mod_vpk = vpk.open(mod_path)
                    vpk_utils.dump(mod_vpk, constants.minify_dota_compile_output_path, check_exists=True)
                    output.add_text("&merged_mod", mod_name, indent=True)
                except Exception:
                    log.write_warning("&failed_merge_mod", mod_name)

        with timing.phase("plugins pre-build"):
            for plugin in registry.get_plugins():
                if hasattr(plugin, "on_pre_build"):
                    plugin.on_pre_build(mod_list)
        steps.end("prepare")

        steps.begin("mods")

        # The loop is where a patch spends most of its time, and "mods: 15.5s" says nothing
        # about which part of it: the blacklists, the file copies, the scripts each mod
        # runs, or the decompiles a remap asks for. Measured as children, the report shows
        # it, and the next optimisation has a number to aim at.
        game_contents_file_init = False
        with timing.phase("mods"):
            for folder in mod_list:
                cancel.checkpoint()
                mod_path = os.path.join(base.mods_dir, folder)
                mod_cfg = manifest_utils.get_mod(mod_path)
                always = mod_cfg.get("always", False)

                # ---------------------------------- STEP 1 ---------------------------------- #
                # ---------------- Colect mod data and extract necessary files --------------- #
                # ---------------------------------------------------------------------------- #
                try:
                    if is_mod_active(folder, always):
                        blacklist_txt = os.path.join(mod_path, "blacklist.txt")
                        if conditions.workshop_installed:
                            styling_css = os.path.join(mod_path, "styling.css")
                            xml_file = os.path.join(mod_path, "xml.json")
                            files_uncompiled_dir = os.path.join(mod_path, "files_uncompiled")
                            remap_file = os.path.join(mod_path, "remap.json")
                        script_file = os.path.join(mod_path, "script.py")
                        replacer_file = os.path.join(mod_path, "replacer.json")
                        files_dir = os.path.join(mod_path, "files")

                        with timing.phase("mod scripts"):
                            helper.exec_script(script_file, folder, "loop")
                        output.add_text("&installing_terminal", folder)
                        with timing.phase("mod files"):
                            if conditions.workshop_installed:
                                if os.path.exists(files_uncompiled_dir):
                                    shutil.copytree(
                                        files_uncompiled_dir,
                                        constants.minify_dota_compile_input_path,
                                        dirs_exist_ok=True,
                                    )
                            if os.path.exists(files_dir):
                                shutil.copytree(
                                    files_dir,
                                    constants.minify_dota_compile_output_path,
                                    dirs_exist_ok=True,
                                )

                        if conditions.workshop_installed and xml_file and os.path.exists(xml_file):
                            with timing.phase("mod xml"):
                                with utils.open_utf8(xml_file) as file:
                                    mod_xml = jsonc.load(file)
                                effective_settings = manifest_utils.get_effective_settings(
                                    mod_cfg, config.get_mod(folder)
                                )
                                processed_xml = xml_utils.process_mod_xml(mod_xml, effective_settings)
                                for path, mods in processed_xml.items():
                                    xml_modifications.setdefault(path, []).extend(mods)

                        # The stamp says which game version the mods were compiled for, so
                        # it is written here, by the first mod that actually runs: a run
                        # cancelled before this point has to patch again next time.
                        if not game_contents_file_init:
                            if dota_version_changed and current_dota_version:
                                with utils.open_utf8(base.dota_steam_inf_cache, "w") as file:
                                    file.write(current_dota_version)
                            game_contents_file_init = True

                        # ------------------------------- blacklist.txt ------------------------------ #
                        if os.path.exists(blacklist_txt):
                            with timing.phase("mod blacklist"):
                                blacklist.process(
                                    blacklist_txt,
                                    folder,
                                    blank_file_extensions,
                                    mod_cfg=mod_cfg,
                                    mod_settings=config.get_mod(folder),
                                )

                        # --------------------------------- styling.css --------------------------------- #
                        if conditions.workshop_installed and os.path.exists(styling_css):
                            with timing.phase("mod styling"):
                                styling.parse_styling_file(
                                    styling_css,
                                    mod_cfg,
                                    folder,
                                    config.get_mod(folder),
                                    styling_dictionary,
                                    core_extracts,
                                    dota_extracts,
                                )

                        # --------------------------------- replacer.csv --------------------------------- #
                        with timing.phase("mod replacer"):
                            replacer.process(
                                replacer_file,
                                folder,
                                replacer_source_extracts,
                                replacer_targets,
                                mod_cfg=mod_cfg,
                                mod_settings=config.get_mod(folder),
                            )

                        # ---------------------------------- remap.json --------------------------------- #
                        if conditions.workshop_installed and os.path.exists(remap_file):
                            with timing.phase("mod remap"):
                                remap_processor.process(
                                    remap_file,
                                    folder,
                                    dota_pak_contents,
                                    mod_cfg=mod_cfg,
                                    mod_settings=config.get_mod(folder),
                                )

                except Exception:
                    log.write_warning()

                # Extract XMLs to be modified (assume they are in game VPK)
                if conditions.workshop_installed:
                    for path in xml_modifications.keys():
                        compiled = path.replace(".xml", ".vxml_c")
                        dota_extracts.append(compiled)

        # Hand the mods' pak lookups to the next run: they depend on the game's file
        # list, not on the mods, so a patch on the same Dota version skips the searches.
        with timing.phase("pak cache"):
            pak_cache.flush()
        steps.end("mods")

        if conditions.workshop_installed:
            core_extracts = list(set(core_extracts))
            dota_extracts = list(set(dota_extracts))
            # ---------------------------------- STEP 2 ---------------------------------- #
            # ------------------- Decompile all files to "build" folder ------------------ #
            # ---------------------------------------------------------------------------- #
            cancel.checkpoint()
            output.add_text("&decompiling_terminal")
            steps.begin("decompile")

            jobs = [
                (pak_path, extracts)
                for pak_path, extracts in (
                    (constants.dota_core_pak_path, core_extracts),
                    (constants.dota_game_pak_path, dota_extracts),
                )
                if extracts
            ]
            # What these decompiles produce depends on the archives and the file lists, so a
            # game that has not updated hands the next run the same sources: they are kept,
            # and a warm run skips the decompiler entirely.
            decompile_key = decompile_cache.key(
                decompile_cache.decompiler_stamp(),
                *[f"{vpk_utils.pak_stamp(pak_path)}:{','.join(sorted(extracts))}" for pak_path, extracts in jobs],
            )

            with timing.phase("decompile"), open(base.log_s2v, "wb") as file:
                if jobs and not decompile_cache.read_tree(decompile_key, base.build_dir):
                    decompile_cache.prune()
                    # The decompiles go into a folder of their own: what they produce is
                    # exactly what the cache keeps, and it is copied into the build the
                    # same way a cached one is.
                    staging = os.path.join(base.cache_dir, "decompile-staging")
                    fs.remove_path(staging)
                    fs.create_dirs(staging)
                    for pak_path, extracts in jobs:
                        res = cancel.run(
                            [
                                constants.s2v_exec_path,
                                "--input",
                                pak_path,
                                "--vpk_decompile",
                                "--vpk_filepath",
                                ",".join(extracts),
                                "--output",
                                staging,
                            ],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT,
                            creationflags=subprocess.CREATE_NO_WINDOW if base.is_win else 0,
                        )
                        file.write(res.stdout)
                        validators.source2viewer(res.returncode, res.stdout)
                    if jobs:
                        decompile_cache.store_tree(decompile_key, staging)
                        decompile_cache.copy_tree(staging, base.build_dir)
                    fs.remove_path(staging)

            xml_mod_args = [(os.path.join(base.build_dir, path), mods) for path, mods in xml_modifications.items()]
            parallel.run_parallel(lambda args: xml_utils.apply_modifications(*args), xml_mod_args, "XML changes")
            helper.bulk_exec_script("after_decompile", mods=script_mods)
            steps.end("decompile")
            # ---------------------------------- STEP 3 ---------------------------------- #
            # ---------------------------- CSS resourcecompile --------------------------- #
            # ---------------------------------------------------------------------------- #
            cancel.checkpoint()
            steps.begin("compile")
            styles_by_file = {}
            for path, style in styling_dictionary.values():
                sanitized_path = path[1:] if path.startswith("!") else path
                css_file_path = os.path.join(base.build_dir, f"{sanitized_path}.css")
                if css_file_path not in styles_by_file:
                    styles_by_file[css_file_path] = []
                styles_by_file[css_file_path].append(style)

            parallel.run_parallel(styling.apply_styles_to_file, styles_by_file.items(), "Styling")

            with timing.phase("stage compile input"):
                shutil.copytree(
                    base.build_dir,
                    constants.minify_dota_compile_input_path,
                    dirs_exist_ok=True,
                )

            # What the compiler already made of an unchanged source is kept between runs:
            # restoring it and taking that source out of the input is what lets a warm patch
            # skip the compile instead of rebuilding the same files every time.
            with timing.phase("compiled cache"):
                compile_cache.prune()
                # The snapshot is taken before anything is restored: a restored source leaves
                # the input, and a key that changed because of that would never be found again.
                sources = compile_cache.scan(constants.minify_dota_compile_input_path)
                restored = compile_cache.restore(sources, constants.minify_dota_compile_output_path)
                # The compiler scans its whole input before compiling anything, so a run
                # with one changed source would still pay to look at every answered-for
                # file beside it. Inert meshes of restored folders and copy-through files
                # leave here, in this run too, not only on the ones that skip the compiler.
                compile_cache.trim_input(
                    sources,
                    constants.minify_dota_compile_input_path,
                    constants.minify_dota_compile_output_path,
                )
                remaining = compile_cache.pending(sources)

            if remaining:
                output.add_text("&compiling_resource_terminal")
                with timing.phase("resourcecompiler"):
                    helper.compile()
                with timing.phase("compiled cache"):
                    compile_cache.collect(sources, constants.minify_dota_compile_output_path)
            else:
                # Every source was compiled before, byte for byte: the compiler has nothing
                # to do, and starting it would only rewrite what the cache just put back.
                # What it would only have copied through was put in the output by the trim
                # above, alongside the restored answers.
                output.add_text(
                    f"Nothing to compile: {restored} compiled file(s) restored from the cache.",
                    indent=True,
                )
        with timing.phase("post-recompile scripts"):
            helper.bulk_exec_script("after_recompile", mods=script_mods)

        cancel.checkpoint()
        if replacer_source_extracts:
            vpk_utils.extract(dota_pak_contents, replacer_source_extracts, base.replace_dir)
            parallel.run_parallel(replacer.process_replacer, replacer_targets, "Replacing")

        # ---------------------------------- STEP 4 ---------------------------------- #
        # ------------------------ Run Plugin Override Hooks ------------------------- #
        # ---------------------------------------------------------------------------- #
        with timing.phase("plugins post-build"):
            for plugin in registry.get_plugins():
                if hasattr(plugin, "on_post_build"):
                    plugin.on_post_build(mod_list)
        steps.end("compile")

        # ---------------------------------- STEP 5 ---------------------------------- #
        # -------- Create VPK from game folder and save into Minify directory -------- #
        # ---------------------------------------------------------------------------- #

        cancel.checkpoint()
        if explicit_mods is None:
            vpk_utils.dump_metadata(constants.minify_dota_compile_output_path)

        fs.create_dirs(helper.output_path)
        output.add_text("&compiling_terminal")
        pak_path = os.path.join(helper.output_path, f"pak{number:02d}_dir.vpk")
        # The files the mods hid are not on disk: the packer builds their entries from the
        # blank files, which saves writing (and reading, and deleting) tens of thousands of
        # a few hundred bytes each.
        blanks = blacklist.pak_blanks()
        steps.begin("pack")
        with timing.phase("vpk pack"):
            vpk_utils.pack(
                constants.minify_dota_compile_output_path,
                pak_path,
                chunk_size=None if config.get("non_chunked_vpk") else vpk_utils.DEFAULT_VPK_CHUNK_SIZE,
                blanks=blanks,
            )
        steps.end("pack")

        # ---------------------------------- STEP 6 ---------------------------------- #
        # ------------------- Check the pak before the game sees it ------------------ #
        # ---------------------------------------------------------------------------- #
        # A pak that lost files while being built looks exactly like a working one from
        # the outside: the game just keeps the old cosmetics and the user is left
        # wondering why nothing changed. Compare what was packed with what was staged.
        cancel.checkpoint()
        steps.begin("verify")
        verify_clean = False
        with timing.phase("self-check"):
            try:
                checked, missing, wrong_size, leftovers = vpk_utils.verify_pack(
                    pak_path, constants.minify_dota_compile_output_path, blanks=blanks
                )
            except vpk_utils.PackUnverifiable as error:
                # The archive could not be looked at - a locked file, a handle limit. That
                # is not evidence against the pak, so it stays and the run carries on.
                output.add_text("&pak_verify_skipped", str(error), msg_type="warning")
            except RuntimeError as error:
                rebuild_cache.invalidate()
                vpk_utils.remove_pak_family(pak_path)
                output.add_text("&pak_verify_broken", str(error), msg_type="error")
                clean_build_dirs()
                steps.end("verify")
                return

            if missing:
                output.add_text("&pak_verify_missing", _names_list(missing), msg_type="warning")
            if wrong_size:
                output.add_text("&pak_verify_wrong_size", _names_list(wrong_size), msg_type="warning")
            if leftovers:
                output.add_text("&pak_verify_leftovers", _names_list(leftovers), msg_type="warning")
            if not config.get("opt_out_vpk_metadata") and not vpk_utils.is_minify_pak(pak_path):
                output.add_text("&pak_verify_unmarked", msg_type="warning")
            if not (missing or wrong_size or leftovers):
                output.add_text("&pak_verified", checked)
                verify_clean = True
        steps.end("verify")

        # ---------------------------------- STEP 7 ---------------------------------- #
        # -------------------------- Clean paths and inform -------------------------- #
        # ---------------------------------------------------------------------------- #

        # The fingerprint is kept only with a pak that passed its self-check. One that did
        # not - or could not be checked - drops the old record instead, so the next run
        # rebuilds rather than quietly keeping this one.
        if verify_clean and rebuild_digest:
            rebuild_cache.record(rebuild_digest, pak_path)
        elif rebuild_digest:
            rebuild_cache.invalidate()

        clean_build_dirs()

        _finish_success(script_mods)

    # Ctrl+C from the command line means the same thing as the stop button.
    except (cancel.PatchCancelled, KeyboardInterrupt):
        clean_build_dirs()
        output.add_separator()
        output.add_text("&patch_cancelled_terminal", msg_type="warning")

    except Exception:
        log.write_crashlog()

        output.add_separator()
        output.add_text("&failure_terminal", msg_type="error")
        output.add_text("&check_logs_terminal", msg_type="warning")
