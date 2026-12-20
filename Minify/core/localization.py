"Dynamic localization handling"

import os

import jsonc

from core import base, config, log, utils

locale = ""
localization_dict = {}
localizations = []

# Native names, so the language picker does not show bare codes like "es".
LANGUAGE_NAMES = {
    "en": "English",
    "es": "Español",
    "ru": "Русский",
    "tr": "Türkçe",
    "uk": "Українська",
}


def _load_dict(locales_dir: str, lang: str = "en") -> dict:
    if not locales_dir or not os.path.isdir(locales_dir):
        return {}
    result = {}
    # 1. Base English fallback
    result.update(_read_locale_file(os.path.join(locales_dir, "en.json")))

    # 2. Overlay target language
    lang = (lang or "en").lower()
    if lang != "en":
        result.update(_read_locale_file(os.path.join(locales_dir, f"{lang}.json")))

    return result


def _read_locale_file(path: str) -> dict:
    """One locale file, with a broken file reported instead of silently turning English."""
    if not os.path.isfile(path):
        return {}
    try:
        with utils.open_utf8(path) as file:
            data = jsonc.load(file)
    except Exception as error:
        log.write_warning(f"Could not read the locale file {os.path.basename(path)}: {error}")
        return {}
    if not isinstance(data, dict):
        log.write_warning(f"The locale file {os.path.basename(path)} is not an object of strings.")
        return {}
    return data


def _merge_plugin_localizations(target_dict: dict, lang: str = "en"):
    for locales_dir in _plugin_locale_dirs():
        target_dict.update(_load_dict(locales_dir, lang))


def load_headless():
    global localization_dict, locale
    raw_locale = config.get("locale", "en")
    locale = (raw_locale if isinstance(raw_locale, str) else "en").lower()
    localization_dict = _load_dict(base.locales_dir, locale)
    _merge_plugin_localizations(localization_dict, locale)


def _languages_in(locales_dir: str) -> set[str]:
    """Language codes found in one `locales` folder, taken from the file names."""
    if not locales_dir or not os.path.isdir(locales_dir):
        return set()
    return {name[:-5].lower() for name in os.listdir(locales_dir) if name.endswith(".json") and len(name) > 5}


def _plugin_locale_dirs() -> list[str]:
    plugins_dir = getattr(base, "plugins_dir", None)
    if not plugins_dir or not os.path.isdir(plugins_dir):
        return []
    return [
        os.path.join(plugins_dir, plugin, "locales")
        for plugin in sorted(os.listdir(plugins_dir))
        if os.path.isdir(os.path.join(plugins_dir, plugin, "locales"))
    ]


def get_available() -> list[str]:
    """Every language the interface can show, English first, then the rest by code."""
    global localizations
    langs = _languages_in(getattr(base, "locales_dir", ""))
    for locales_dir in _plugin_locale_dirs():
        langs |= _languages_in(locales_dir)

    rest = sorted(lang for lang in langs if lang != "en")
    localizations = ["en", *rest] if "en" in langs else rest
    return localizations


def get_language_choices() -> list[dict[str, str]]:
    """Available languages as picker entries: the code stays the value, the label is native."""
    return [{"value": lang, "label": LANGUAGE_NAMES.get(lang, lang.upper())} for lang in get_available()]


def get_for_locale(lang: str = "en") -> dict:
    lang = (lang or "en").lower()
    result = _load_dict(base.locales_dir, lang)
    _merge_plugin_localizations(result, lang)
    return result


def get_for_plugin(plugin_id: str, lang: str = "en") -> dict:
    plugins_dir = getattr(base, "plugins_dir", None)
    if not plugins_dir:
        return {}
    return _load_dict(os.path.join(plugins_dir, plugin_id, "locales"), (lang or "en").lower())


def parse_notes_for_locale(notes_text: str, lang: str = "en") -> str:
    """Return only the requested language section from ``<!-- lang:xx -->`` marked notes."""
    if not notes_text or "<!-- lang:" not in notes_text.lower():
        return notes_text.strip()

    sections: dict[str, str] = {}
    current_lang: str | None = None
    lines: list[str] = []

    marker = "<!-- lang:"
    for line in notes_text.splitlines():
        trimmed = line.strip()
        if trimmed.lower().startswith(marker) and trimmed.endswith("-->"):
            if current_lang:
                sections[current_lang] = "\n".join(lines).strip()
            current_lang = trimmed[len(marker) : -len("-->")].strip().lower()
            lines = []
        else:
            lines.append(line)
    if current_lang:
        sections[current_lang] = "\n".join(lines).strip()

    target_lang = (lang or "en").lower()
    if target_lang in sections:
        return sections[target_lang]
    if "en" in sections:
        return sections["en"]
    if sections:
        return next(iter(sections.values()))

    return notes_text.strip()
