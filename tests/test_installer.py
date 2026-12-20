"""The installer has to behave differently on an update than on a first install.

Inno Setup only compiles on Windows, so these tests read `scripts/installer.iss` and
check the things a compiler cannot: that the choice page appears only when something is
installed, that a reinstall wipes program files and nothing else, and that the uninstall
path runs the uninstaller at a point where Setup can still walk away from it.

One of those is a real trap: `Abort` does nothing when it is called from a page handler
like `NextButtonClick`, so an uninstall started from there would have been followed by a
full install right on top.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "installer.iss"
SOURCE = SCRIPT.read_text(encoding="utf-8")

PLACEHOLDER = re.compile(r"%\d+")
# Messages that ship inside Inno Setup's own .isl files rather than this script.
BUILTIN_MESSAGES = {"CreateDesktopIcon", "AdditionalIcons", "LaunchProgram"}
SECTION = re.compile(r"^\[([A-Za-z]+)\]$", re.MULTILINE)


def section(name):
    """The lines of one [Section], comments stripped."""
    start = re.search(rf"^\[{name}\]$", SOURCE, re.MULTILINE)
    assert start, f"no [{name}] section"
    rest = SOURCE[start.end() :]
    end = SECTION.search(rest)
    body = rest[: end.start()] if end else rest
    lines = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            continue
        lines.append(stripped)
    return lines


def custom_messages():
    """{language: {key: text}} straight out of [CustomMessages]."""
    messages = {}
    for line in section("CustomMessages"):
        language, rest = line.split(".", 1)
        key, text = rest.split("=", 1)
        messages.setdefault(language.strip(), {})[key.strip()] = text.strip()
    return messages


def languages():
    return [re.search(r'Name:\s*"([^"]+)"', line).group(1) for line in section("Languages")]


def routine(name):
    """The body of one top-level function or procedure, up to the next declaration."""
    pattern = re.compile(rf"^(?:function|procedure)\s+{name}\b.*?^end;$", re.MULTILINE | re.DOTALL)
    match = pattern.search(SOURCE)
    assert match, f"{name} is not defined"
    return match.group(0)


def test_the_installer_asks_only_when_there_is_an_installation_to_act_on():
    init = routine("InitializeWizard")

    assert "DetectPreviousInstall" in init
    assert re.search(r"if HasPreviousInstall then\s+CreateActionPage", init)


def test_the_choice_page_offers_update_reinstall_and_uninstall():
    page = routine("CreateActionPage")

    for caption in ("ActionUpdate", "ActionReinstall", "ActionUninstall"):
        assert f"CustomMessage('{caption}')" in page, caption

    # The update is the default: pressing Next without reading the page must not wipe
    # anything.
    assert "ActionUpdate.Checked := True" in page
    assert "CreateCustomPage(wpWelcome" in page


def test_a_silent_update_never_sees_the_page():
    """The app updates itself with /VERYSILENT; a page nobody can answer would either
    hang that or silently pick the wrong action."""

    assert "WizardSilent" in routine("ShouldSkipPage")


def test_a_ghost_registry_entry_does_not_make_it_an_update():
    detect = routine("DetectPreviousInstall")

    assert "Minify.exe" in detect
    assert "FileExists" in detect


def test_the_uninstaller_starts_before_anything_is_written():
    step = routine("CurStepChanged")

    assert "ssInstall" in step
    assert "RunUninstaller" in step
    assert "Abort" in step


def test_abort_is_not_used_where_inno_ignores_it():
    """`Abort` only ends Setup from a few callbacks; from `NextButtonClick` it is
    swallowed and the installation continues after the uninstall was started."""

    assert "Abort" not in routine("NextButtonClick")
    assert not re.search(r"^\s*WizardForm\.Close;", SOURCE, re.MULTILINE)


def test_a_reinstall_removes_program_files_and_keeps_user_data():
    user_folders = ("mods", "config", "cache", "logs", "backup")
    reinstall = [line for line in section("InstallDelete") if "Check: ReinstallChosen" in line]

    assert reinstall, "a reinstall would keep the leftovers it is meant to remove"
    assert any("_internal" in line for line in reinstall)
    for line in reinstall:
        lowered = line.lower()
        assert not any(f"\\{folder}" in lowered for folder in user_folders), line


def test_the_uninstall_entry_key_follows_the_app_name():
    assert "{#AppName}_is1" in SOURCE
    assert "PrivilegesRequired=lowest" in SOURCE


@pytest.mark.parametrize("language", languages())
def test_every_language_has_every_prompt(language):
    messages = custom_messages()

    assert language in messages, f"{language} has no strings at all"
    used = set(re.findall(r"\{cm:([A-Za-z0-9_]+)", SOURCE)) - BUILTIN_MESSAGES
    missing = sorted(used - set(messages[language]))
    assert not missing, f"{language}: {missing}"


def test_no_prompt_is_defined_for_a_language_that_does_not_exist():
    stray = sorted(set(custom_messages()) - set(languages()))

    assert not stray, f"defined but never shown: {stray}"


def test_translations_keep_the_same_placeholders():
    messages = custom_messages()
    broken = {}
    for key in sorted(set().union(*[set(m) for m in messages.values()])):
        expected = None
        for language, table in messages.items():
            placeholders = sorted(PLACEHOLDER.findall(table.get(key, "")))
            if expected is None:
                expected = placeholders
            elif placeholders != expected:
                broken.setdefault(key, []).append(f"{language}: {placeholders} != {expected}")

    assert not broken, broken


def code_section():
    start = re.search(r"^\[Code\]$", SOURCE, re.MULTILINE)
    assert start, "no [Code] section"
    return SOURCE[start.end() :]


def test_comments_in_code_use_pascal_syntax():
    """`;` starts a comment in the [Setup] sections but separates statements in [Code],
    where a comment is `{...}`. Both mistakes cost a Windows round trip to find."""

    offenders = [
        f"{number}: {line.strip()}"
        for number, line in enumerate(code_section().splitlines(), 1)
        if line.strip().startswith(";")
    ]

    assert not offenders, offenders


def test_a_comment_does_not_open_a_second_one():
    """`{app}` inside a `{ ... }` comment closes it halfway and the rest becomes code."""

    text = re.sub(r"'[^'\n]*'", "", code_section())
    depth = 0
    for offset, char in enumerate(text):
        if char == "{":
            if depth:
                line = text.count("\n", 0, offset) + 1
                raise AssertionError(f"a brace comment is opened inside another one at code line {line}")
            depth = 1
        elif char == "}":
            depth = 0


def test_a_silent_install_does_not_start_the_app_itself():
    """The updater runs the setup with /VERYSILENT while the app is closed and starts it
    again from its own script; without `skipifsilent` the setup would open a second one."""

    runs = section("Run")

    assert runs, "no [Run] section"
    launch = [line for line in runs if "Minify.exe" in line]
    assert launch, "the setup does not start the app after a manual install"
    assert all("skipifsilent" in line for line in launch)


def test_no_custom_message_is_expanded_as_a_constant():
    """`ExpandConstant('{cm:Key,Arg}')` re-parses its argument, so a value taken from the
    registry becomes part of the expression: a brace in it ends Setup at startup with
    "Internal error: Unclosed constant", which is invisible in a silent update."""

    code = section("Code")

    assert not [line for line in code if "ExpandConstant('{cm:" in line]
    assert [line for line in code if "CustomMessage(" in line]


def test_the_update_page_cannot_cost_the_install():
    """Everything the page needs happens at startup, before a single file is written."""

    code = section("Code")
    start = next(index for index, line in enumerate(code) if line.startswith("procedure InitializeWizard;"))
    body = "\n".join(code[start : start + 25])

    assert "try" in body and "except" in body
    assert "CreateActionPage" in body
    assert "GetExceptionMessage" in body, "a swallowed exception with no log is the bug again"
