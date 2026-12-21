import os

from core import base, constants, fs, log, parallel, timing, utils
from patch import manifest_utils, pak_cache

# Blanking is idempotent, and it is the most repeated work of a patch run: a directory rule
# names every file under it, two mods hide the same tree models, and the shipped mods carry
# over a hundred such rules between them. What has already been blanked in this run is
# remembered so the second copy is not made, and the blank file itself is read once per
# extension instead of once per copy - tens of thousands of copies of a few hundred bytes.
_blanked: set[str] = set()
_made_dirs: set[str] = set()
FILE_WRITE_BATCH_SIZE = 32


def reset() -> None:
    """A new run starts with nothing blanked and no directory made."""
    _blanked.clear()
    _made_dirs.clear()


def process(blacklist_txt, folder, blank_file_extensions, mod_cfg=None, mod_settings=None):
    with timing.phase("blacklist rules"):
        with utils.open_utf8(blacklist_txt) as file:
            raw_lines = file.readlines()

        settings = manifest_utils.get_effective_settings(mod_cfg, mod_settings)
        lines = manifest_utils.process_blacklist_lines(raw_lines, settings)

        blacklist_data = []
        blacklist_data_exclusions = set()
        blank_exts = tuple(blank_file_extensions)

        for index, line in enumerate(lines):
            line = line.strip()

            if not line or line.startswith("#"):
                continue

            elif line.startswith((">>", "**")):
                blacklist_data.extend(process_dir(index, line, folder))

            elif line.startswith("*-"):
                blacklist_data_exclusions.update(process_dir(index, line, folder))

            elif line.startswith("--"):
                blacklist_data_exclusions.add(line[2:])

            else:
                if line.endswith(blank_exts):
                    blacklist_data.append(line)
                else:
                    log.write_warning(
                        f"[Invalid Extension] '{line}' in 'mods/{folder}/blacklist.txt' [line: {index + 1}] does not end in one of the valid extensions -> {blank_file_extensions}"
                    )

        blacklist_data = [item for item in blacklist_data if item not in blacklist_data_exclusions]

    with timing.phase("blacklist deduplicate"):
        pending = []
        for line in blacklist_data:
            line = line.strip()
            if not line or line in _blanked:
                continue
            _blanked.add(line)
            pending.append(line)

    with timing.phase("blacklist blank data"):
        blank_bytes: dict[str, bytes] = {}
        missing: dict[str, str] = {}
        for line in pending:
            extension = os.path.splitext(line)[1]
            if extension in blank_bytes or extension in missing:
                continue
            try:
                with open(os.path.join(base.blank_files_dir, f"blank{extension}"), "rb") as source:
                    blank_bytes[extension] = source.read()
            except OSError:
                missing[extension] = line

    # One warning per extension, not one per file: a directory rule over a folder with an
    # extension we ship no blank for would otherwise write the same line thousands of times.
    for extension, line in missing.items():
        log.write_warning(
            f"[Invalid Extension] '{line}' in 'mods/{os.path.basename(folder)}/blacklist.txt' does not end in one of the valid extensions -> {blank_file_extensions}"
        )

    with timing.phase("blacklist file preparation"):
        groups: dict[str, list[tuple[str, str, bytes]]] = {}
        for line in pending:
            _, extension = os.path.splitext(line)
            if extension not in blank_bytes:
                continue
            target_path = os.path.join(constants.minify_dota_compile_output_path, line)
            target_dir = os.path.dirname(target_path)
            groups.setdefault(target_dir, []).append((line, target_path, blank_bytes[extension]))

        failed_dirs = set()
        for target_dir in groups:
            if target_dir in _made_dirs:
                continue
            try:
                fs.create_dirs(target_dir)
                _made_dirs.add(target_dir)
            except Exception:
                failed_dirs.add(target_dir)

        batches = [
            (target_dir, group[index : index + FILE_WRITE_BATCH_SIZE])
            for target_dir, group in groups.items()
            for index in range(0, len(group), FILE_WRITE_BATCH_SIZE)
        ]

    def copy_blank_batch(batch):
        target_dir, entries = batch
        for line, target_path, contents in entries:
            if target_dir in failed_dirs:
                log.write_warning(f"Blank file failed for {line}")
                continue
            try:
                with open(target_path, "wb") as target:
                    target.write(contents)
            except Exception:
                log.write_warning(f"Blank file failed for {line}")

    with timing.phase("blacklist file writes"):
        parallel.run_parallel(copy_blank_batch, batches, "Blank file")


def process_dir(index, line, folder):
    data = []

    line = line[2:] if line.startswith("**") or line.startswith("*-") else line
    line = line + "/" if line.startswith(">>") else line
    line = line[2:] if line.startswith(">>") else line

    data = pak_cache.lookup(line)

    if not data:
        log.write_warning(
            f"[Directory Not Found] Could not find '{line}' in pak01_dir.vpk -> mods/{folder}/blacklist.txt [line: {index + 1}]"
        )

    return data
