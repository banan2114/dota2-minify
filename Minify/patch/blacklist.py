import os

from core import base, constants, log, timing, utils
from patch import manifest_utils, pak_cache

# Blanking is idempotent, and it is the most repeated work of a patch run: a directory rule
# names every file under it, two mods hide the same tree models, and the shipped mods carry
# over a hundred such rules between them. What has already been blanked in this run is
# remembered so the second rule for the same file costs nothing.
#
# The blank files themselves are not written out. A patch hides tens of thousands of game
# files, and creating that many files - a few hundred bytes each, in the game folder, with
# an antivirus looking at every one of them - was a third of the time the mods stage took;
# they also had to be read back by the packer and deleted again afterwards. The pak carries
# the entry instead, built from the same blank file by whichever packer runs.
_blanked: set[str] = set()
_templates: dict[str, str] = {}


def reset() -> None:
    """A new run starts with nothing blanked."""
    _blanked.clear()
    _templates.clear()


def pak_blanks() -> dict[str, str]:
    """What the pak has to carry in place of a file: pak path -> the blank file it holds.

    A path a mod stages *after* the rule that hid it is dropped by the packer in favour of
    the file - see `vpk_utils.pack`, where the last writer wins.
    """
    return dict(_templates)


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

        # One warning per extension, not one per file: a directory rule over a folder with
        # an extension we ship no blank for would otherwise write the same line again and
        # again. Every entry of an extension shares one blank file, so this is a handful of
        # checks no matter how many entries there are.
        missing: dict[str, str] = {}
        for line in pending:
            extension = os.path.splitext(line)[1]
            if extension in missing:
                continue
            template = os.path.join(base.blank_files_dir, f"blank{extension}")
            if os.path.isfile(template):
                _templates[line] = template
            else:
                missing[extension] = line

    for extension, line in missing.items():
        log.write_warning(
            f"[Invalid Extension] '{line}' in 'mods/{os.path.basename(folder)}/blacklist.txt' does not end in one of the valid extensions -> {blank_file_extensions}"
        )

    with timing.phase("blacklist unstage"):
        # A file a mod staged before this rule hid it is the one that would have been
        # overwritten: drop it, so the blank entry is what the pak carries. Asking the file
        # system about each hidden path on its own is what this used to do, and on Windows a
        # delete attempt on a file that is not there is a full round trip - tens of
        # thousands of them. One listing per directory answers the same question.
        for directory, names in _hidden_by_directory(pending).items():
            try:
                present = set(os.listdir(directory))
            except OSError:
                continue
            for name in names & present:
                try:
                    os.remove(os.path.join(directory, name))
                except OSError:
                    pass


def _hidden_by_directory(pending) -> dict[str, set[str]]:
    """The hidden paths this run blanked, grouped as directory -> file names in the output."""
    grouped: dict[str, set[str]] = {}
    for line in pending:
        if line not in _templates:
            continue
        directory, _, name = line.replace("\\", "/").rpartition("/")
        target = os.path.join(constants.minify_dota_compile_output_path, *directory.split("/"))
        grouped.setdefault(target, set()).add(name)
    return grouped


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
