import os
import re

import helper
from core import constants, fs, output, registry, steam

from patch import vpk_utils

PAK_DIR_PATTERN = re.compile(r"^pak\d{2}_dir\.vpk$")


def _remove_minify_paks(directory: str) -> bool:
    """Deletes the paks Minify built in one game folder. True if anything went."""
    removed = False

    maps_vpk_path = os.path.join(directory, "maps", "dota.vpk")
    if os.path.isfile(maps_vpk_path) and vpk_utils.is_minify_pak(maps_vpk_path):
        fs.remove_path(os.path.join(directory, "maps"))
        removed = True

    for item in os.listdir(directory):
        pak_path = os.path.join(directory, item)
        if not os.path.isfile(pak_path) or not PAK_DIR_PATTERN.match(item):
            continue
        if not vpk_utils.is_minify_pak(pak_path):
            continue
        # Chunks are named after the pak they belong to: pak66_dir.vpk -> pak66_000.vpk
        prefix = item.split("_")[0]
        for sibling in os.listdir(directory):
            if sibling.startswith(f"{prefix}_") and sibling.endswith(".vpk"):
                fs.remove_path(os.path.join(directory, sibling))
                removed = True

    return removed


def uninstall():
    output.clean()

    for path in constants.minify_dota_possible_language_output_paths:
        if os.path.isdir(path):
            _remove_minify_paks(path)

    steam.remove_minify_lang()
    steam.restore_boot_language()

    for plugin in registry.get_plugins():
        if hasattr(plugin, "on_uninstall"):
            plugin.on_uninstall()

    helper.bulk_exec_script("uninstall")
    output.add_text("&mods_removed_terminal")


def wipe():
    """Uninstall, then drop the language folders Minify left behind.

    `game/dota_<lang>` holds Steam's own localised files as well, so a folder only goes
    away once it is empty: removing it wholesale would take Dota's content with it.
    """
    output.clean()
    uninstall()
    for path in constants.minify_dota_possible_language_output_paths:
        if not os.path.isdir(path) or os.listdir(path):
            continue
        try:
            os.rmdir(path)
        except OSError:
            continue
        output.add_text("&clean_lang_dirs", path)
