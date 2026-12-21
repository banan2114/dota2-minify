"""Guards the content the mods ship: the words a person actually reads.

The code tests protect behaviour; nothing protected the content, and it drifted the way
content does - two mods introduced in English only, four more that never got a Russian
description, and fifty-three settings captions that were English and only English, in an
interface that has four other languages and a mechanism for translating them.

Russian is the floor here, not the ceiling: a `text_ru` that is present must be Russian,
and its absence is the failure. Other languages are allowed to be missing - an interface
falls back to English, which is what it did before - but they are never allowed to be
English pretending to be something else.
"""

import json
import re
from pathlib import Path

import pytest

from ui.services.config_service import ConfigService

ROOT = Path(__file__).resolve().parents[1]
MODS = ROOT / "Minify" / "mods"
INTERNAL_MODS = {"#DevTools", "#English Fix", "#base"}
LANG_MARKER = re.compile(r"<!--\s*lang:([a-z]{2})\s*-->")
CYRILLIC = re.compile(r"[а-яА-ЯёЁ]")


def mod_folders():
    return [path for path in sorted(MODS.iterdir()) if path.is_dir() and path.name not in INTERNAL_MODS]


def manifests():
    """A mod without `manifest.json` simply has no settings; it is not a broken mod."""
    return [
        (path.name, json.loads((path / "manifest.json").read_text(encoding="utf-8")))
        for path in mod_folders()
        if (path / "manifest.json").is_file()
    ]


def notes_languages(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    parts = LANG_MARKER.split(text)
    # split() interleaves: '', 'en', body, 'ru', body, ...
    return {parts[index]: parts[index + 1].strip() for index in range(1, len(parts) - 1, 2)}


def test_every_mod_has_a_description():
    missing = [path.name for path in mod_folders() if not (path / "notes.md").is_file()]

    assert not missing, f"mods with no notes.md: {missing}"


def test_every_description_is_in_english_and_russian():
    """The two the interface guarantees: English is the source, Russian is who this fork is
    for. A mod that is only in English is a mod half the users cannot read."""

    gaps = {}
    for path in mod_folders():
        languages = notes_languages(path / "notes.md")
        missing = {"en", "ru"} - set(languages)
        empty = {name for name, body in languages.items() if not body}
        if missing or empty:
            gaps[path.name] = {"missing": sorted(missing), "empty": sorted(empty)}

    assert not gaps, f"descriptions without both languages: {gaps}"


def test_the_russian_description_is_russian():
    """A copied English paragraph under `<!-- lang:ru -->` is worse than none: it tells the
    reader the mod was translated when it was not."""

    wrong = {}
    for path in mod_folders():
        body = notes_languages(path / "notes.md").get("ru", "")
        # Mod names, file names and setting keys inside backticks are legitimately Latin.
        prose = re.sub(r"`[^`]*`", "", body)
        if prose.strip() and not CYRILLIC.search(prose):
            wrong[path.name] = body[:60]

    assert not wrong, f"`lang:ru` blocks with no Russian in them: {wrong}"


def test_every_setting_caption_has_a_russian_label():
    gaps = {}
    for name, manifest in manifests():
        for setting in manifest.get("settings") or []:
            text = setting.get("text")
            if not text:
                gaps.setdefault(name, []).append(f"{setting.get('key')}: no text")
            elif not setting.get("text_ru"):
                gaps.setdefault(name, []).append(f"{setting.get('key')}: no text_ru")

    assert not gaps, f"settings without a Russian caption: {gaps}"


def test_the_russian_captions_are_russian_and_not_copies():
    wrong = {}
    for name, manifest in manifests():
        for setting in manifest.get("settings") or []:
            english = setting.get("text") or ""
            russian = setting.get("text_ru") or ""
            if not CYRILLIC.search(russian):
                wrong.setdefault(name, []).append(f"{setting.get('key')}: no Cyrillic")
            elif russian.strip() == english.strip():
                wrong.setdefault(name, []).append(f"{setting.get('key')}: identical to English")

    assert not wrong, f"captions that are not really translated: {wrong}"


def test_the_settings_schema_carries_the_translations():
    """The manifest is content; the schema is what the window receives. A translation that
    stops at the file is a translation nobody sees."""

    item = {
        "key": "remove_hero_portraits",
        "type": "checkbox",
        "text": "Remove hero portraits",
        "text_ru": "Убрать портреты героев",
    }
    parsed = ConfigService.parse_setting_item(item, mod_folder="Random Tweaks")

    assert parsed["texts"] == {"ru": "Убрать портреты героев"}
    assert parsed["text"] == "Remove hero portraits"


@pytest.mark.parametrize("field", ["text_ru", "text_de", "text_en"])
def test_two_letter_languages_are_recognised(field):
    item = {"key": "k", "type": "checkbox", "text": "Text", field: "что-то"}
    parsed = ConfigService.parse_setting_item(item)

    assert parsed["texts"] == {field[5:]: "что-то"}


def test_other_fields_are_not_mistaken_for_languages():
    item = {"key": "k", "type": "checkbox", "text": "Text", "text_something": "not a language", "textx_ru": "nope"}
    parsed = ConfigService.parse_setting_item(item)

    assert "texts" not in parsed


def test_an_empty_translation_is_not_carried():
    """An empty string would reach the interface as a blank caption; the English one is the
    better answer, and leaving the key out is how it gets used."""

    item = {"key": "k", "type": "checkbox", "text": "Text", "text_ru": "   "}
    parsed = ConfigService.parse_setting_item(item)

    assert "texts" not in parsed


def test_the_mods_page_shows_the_mods_the_app_shows():
    """The site kept a filter from when `Random Tweaks` was only a scratch styling file and
    left it out - while listing `#DevTools` and `#English Fix`, which the app hides with
    `"visual": false`. Exactly backwards, and nobody noticed because nothing compared the
    two lists."""

    source = (ROOT / "docs" / "mods.js").read_text(encoding="utf-8")
    hidden_by_name = set(re.findall(r'item\.name !== "([^"]+)"', source))
    hides_system_mods = '!item.name.startsWith("#")' in source

    wrong = {}
    for path in mod_folders():
        manifest_path = path / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
        shown_in_app = manifest.get("visual", True) is not False
        shown_on_site = path.name not in hidden_by_name and not (path.name.startswith("#") and hides_system_mods)
        if shown_in_app != shown_on_site:
            wrong[path.name] = {"app": shown_in_app, "site": shown_on_site}

    assert not wrong, f"the site and the app disagree about which mods exist: {wrong}"
