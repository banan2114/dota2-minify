"""Guards the translation files.

A locale that is missing a key does not break anything: the loader falls back to
English. That is exactly why the gaps went unnoticed — Spanish and Ukrainian shipped
empty, Russian and Turkish were a dozen keys behind. These tests make the gaps loud.
"""

import ast
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MAIN_LOCALES = ROOT / "Minify" / "locales"
PLUGINS = ROOT / "Minify" / "plugins"
WEB = ROOT / "Minify" / "ui" / "web" / "src"

LOCALE_DIRS = [MAIN_LOCALES] + sorted(
    directory for directory in PLUGINS.glob("*/locales") if (directory / "en.json").is_file()
)

PLACEHOLDER = re.compile(r"\{\d+\}")
UI_KEY = re.compile(r'(?<![\w$])\$?t\("([a-z0-9_]+)"\)')


def load(directory, name):
    return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))


def locale_names(directory):
    return sorted(path.stem for path in directory.glob("*.json"))


def case_id(directory):
    return directory.parent.name if directory != MAIN_LOCALES else "app"


@pytest.mark.parametrize("directory", LOCALE_DIRS, ids=case_id)
def test_every_locale_has_the_english_keys(directory):
    english = set(load(directory, "en"))
    assert english, f"{directory} has no reference strings"
    broken = {}
    for name in locale_names(directory):
        if name == "en":
            continue
        keys = set(load(directory, name))
        if keys != english:
            broken[name] = {
                "missing": sorted(english - keys),
                "unknown": sorted(keys - english),
            }
    assert not broken, f"{directory}: {broken}"


@pytest.mark.parametrize("directory", LOCALE_DIRS, ids=case_id)
def test_translations_are_filled_in(directory):
    empty = {}
    for name in locale_names(directory):
        for key, value in load(directory, name).items():
            if not isinstance(value, str) or not value.strip():
                empty.setdefault(name, []).append(key)
    assert not empty, f"empty strings: {empty}"


@pytest.mark.parametrize("directory", LOCALE_DIRS, ids=case_id)
def test_placeholders_survive_translation(directory):
    english = load(directory, "en")
    broken = {}
    for name in locale_names(directory):
        if name == "en":
            continue
        for key, value in load(directory, name).items():
            if key not in english:
                continue
            expected = set(PLACEHOLDER.findall(english[key]))
            actual = set(PLACEHOLDER.findall(value))
            if expected != actual:
                broken.setdefault(name, []).append(f"{key}: {sorted(expected)} -> {sorted(actual)}")
    assert not broken, f"placeholders changed: {broken}"


@pytest.mark.parametrize("directory", LOCALE_DIRS, ids=case_id)
def test_locale_names_are_language_codes(directory):
    odd = [name for name in locale_names(directory) if not re.fullmatch(r"[a-z]{2}", name)]
    assert not odd, f"{directory}: {odd} would show up as a language in the interface"


def test_every_language_has_a_native_name():
    source = (ROOT / "Minify" / "core" / "localization.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "LANGUAGE_NAMES" for target in node.targets
        ):
            names = ast.literal_eval(node.value)
    assert names, "LANGUAGE_NAMES is gone, the picker would show bare codes again"
    missing = [name for name in locale_names(MAIN_LOCALES) if name not in names]
    assert not missing, f"no native name for {missing} in LANGUAGE_NAMES"


UI_SOURCES = [(MAIN_LOCALES, WEB)] + [
    (directory, directory.parent / "src")
    for directory in LOCALE_DIRS
    if directory != MAIN_LOCALES and (directory.parent / "src").is_dir()
]


@pytest.mark.parametrize("directory, sources", UI_SOURCES, ids=[case_id(d) for d, _ in UI_SOURCES])
def test_interface_keys_exist(directory, sources):
    english = set(load(directory, "en"))
    used = set()
    for path in sources.rglob("*"):
        if path.suffix in {".svelte", ".ts", ".js"}:
            used |= set(UI_KEY.findall(path.read_text(encoding="utf-8")))
    assert used, f"{sources}: no interface strings were found, the pattern is stale"
    missing = sorted(used - english)
    assert not missing, f"the interface asks for keys that do not exist: {missing}"


@pytest.mark.parametrize("directory", LOCALE_DIRS, ids=case_id)
def test_translations_format(directory):
    broken = {}
    for name in locale_names(directory):
        for key, value in load(directory, name).items():
            try:
                value.format(*range(10))
            except (IndexError, KeyError, ValueError) as error:
                broken.setdefault(name, []).append(f"{key}: {error}")
    assert not broken, f"a translated string cannot be formatted: {broken}"
