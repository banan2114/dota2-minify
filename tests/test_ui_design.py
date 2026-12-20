"""Design guard for the web UI.

The interface is deliberately flat: no rounding, no soft shadows, no gradients,
black borders, one pale yellow accent. These tests keep it that way and catch the
drift that nobody notices while editing a single component:

* design tokens have one definition and every theme carries the full set;
* text and background pairs keep a readable contrast in both themes;
* icons come from the icon set instead of emoji or stray glyphs;
* buttons and links keep an accessible name;
* type sizes stay on the scale.

Everything is static: the tests read the sources, they do not need a browser.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "Minify" / "ui" / "web" / "src"
THEMES = ROOT / "Minify" / "themes"
APP_CSS = WEB / "app.css"
SOURCES = sorted(WEB.rglob("*.svelte")) + sorted(WEB.rglob("*.ts")) + [APP_CSS]
STYLED = sorted(WEB.rglob("*.svelte")) + [APP_CSS]

TOKEN = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
TOKEN_USE = re.compile(r"var\((--[a-z0-9-]+)")
# A colour written twice, once as a token and once as a fallback next to it, is how the
# palettes drifted apart. Non-colour fallbacks (font stacks, local lengths) stay allowed.
COLOUR_FALLBACK = re.compile(r"var\(--[a-z0-9-]+\s*,\s*(?:#[0-9a-fA-F]{3,8}|rgba?\(|white|black|transparent)")

# Colour pairs that have to stay readable, with the WCAG ratio they need. Muted text
# is small print next to real content, so it is held to the 3:1 non-text minimum.
CONTRAST_PAIRS = [
    ("--text-primary", "--bg-secondary", 4.5),
    ("--text-secondary", "--bg-secondary", 4.5),
    ("--text-muted", "--bg-secondary", 3.0),
    ("--text-primary", "--card-bg", 4.5),
    ("--text-primary", "--modal-bg", 4.5),
    ("--btn-text", "--btn-bg", 4.5),
    ("--btn-active-text", "--btn-active-bg", 4.5),
    ("--accent-text", "--accent", 4.5),
    ("--accent-ink", "--bg-secondary", 4.5),
    ("--accent-ink", "--card-bg", 4.5),
    ("--input-text", "--input-bg", 4.5),
    ("--terminal-text", "--terminal-bg", 4.5),
    ("--log-error", "--terminal-bg", 4.5),
    ("--log-warning", "--terminal-bg", 3.0),
    ("--code-keyword", "--card-bg", 4.5),
    ("--code-string", "--card-bg", 4.5),
    ("--code-number", "--card-bg", 4.5),
    ("--code-constant", "--card-bg", 4.5),
]

TYPE_SCALE = {"10px", "11px", "12px", "13px", "14px", "16px", "18px", "32px", "inherit"}
ALLOWED_RADIUS = {"0", "50%"}
ALLOWED_TRANSITIONS = ("transform", "border-color", "width", "opacity")
ALLOWED_ANIMATIONS = ("spin",)

# Pictographs, arrows, geometric shapes and dingbats: the app draws its icons with
# lucide, so any of these in the source is either an emoji or a stray glyph.
GLYPHS = re.compile("[\u2190-\u21ff\u25a0-\u25ff\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]")


def tokens_of(*paths):
    found = {}
    for path in paths:
        found.update({name: value.strip() for name, value in TOKEN.findall(Path(path).read_text())})
    return found


def theme_tokens(name):
    return tokens_of(APP_CSS, THEMES / f"{name}.css")


def luminance(color):
    value = color.lstrip("#")
    if len(value) == 3:
        value = "".join(char * 2 for char in value)
    channels = [int(value[index : index + 2], 16) / 255 for index in (0, 2, 4)]

    def linear(channel):
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(foreground, background):
    high, low = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def relative(path):
    return path.relative_to(ROOT)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_every_theme_carries_the_full_token_set(theme):
    base = set(tokens_of(APP_CSS))
    themed = set(tokens_of(THEMES / f"{theme}.css"))
    assert base == themed, f"{theme}.css differs from app.css: {base ^ themed}"


def test_components_only_reference_defined_tokens():
    base = set(tokens_of(APP_CSS))
    missing = {}
    for path in STYLED:
        text = path.read_text()
        local = set(TOKEN.findall(text))
        local_names = {name for name, _ in local}
        for name in TOKEN_USE.findall(text):
            if name not in base and name not in local_names:
                missing.setdefault(name, []).append(relative(path).name)
    assert not missing, f"undefined tokens: {missing}"


def test_colour_tokens_have_no_duplicated_fallbacks():
    offenders = {}
    for path in STYLED:
        for match in COLOUR_FALLBACK.finditer(path.read_text()):
            offenders.setdefault(relative(path).name, []).append(match.group(0))
    assert not offenders, f"var() with a hardcoded fallback: {offenders}"


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_stays_readable(theme):
    values = theme_tokens(theme)
    failures = []
    for foreground, background, needed in CONTRAST_PAIRS:
        ratio = contrast(values[foreground], values[background])
        if ratio < needed:
            failures.append(f"{theme}: {foreground} on {background} is {ratio:.2f}, needs {needed}")
    assert not failures, "\n".join(failures)


def test_no_pictographic_glyphs_in_the_sources():
    offenders = []
    for path in SOURCES:
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if GLYPHS.search(line):
                offenders.append(f"{relative(path)}:{number}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_no_inline_colour_styles():
    offenders = []
    for path in STYLED:
        for match in re.finditer(r'style="([^"]*)"', path.read_text()):
            if re.search(r"colou?r|background|border", match.group(1)):
                offenders.append(f"{relative(path)}: {match.group(1)}")
    assert not offenders, "\n".join(offenders)


def test_flat_design_language_is_kept():
    offenders = []
    for path in STYLED:
        text = path.read_text()
        if "gradient" in text:
            offenders.append(f"{relative(path)}: gradient")
        for radius in re.findall(r"border-radius:\s*([^;]+);", text):
            if radius.strip() not in ALLOWED_RADIUS:
                offenders.append(f"{relative(path)}: border-radius {radius}")
        for shadow in re.findall(r"box-shadow:\s*([^;]+);", text):
            value = shadow.strip()
            if value != "none" and not re.fullmatch(r"\d+px \d+px 0 rgba?\([^)]*\)", value):
                offenders.append(f"{relative(path)}: box-shadow {value}")
        for transition in re.findall(r"transition:\s*([^;]+);", text):
            if transition.strip() != "none" and not transition.strip().startswith(ALLOWED_TRANSITIONS):
                offenders.append(f"{relative(path)}: transition {transition}")
        for animation in re.findall(r"animation:\s*([^;]+);", text):
            if animation.strip() != "none" and not animation.strip().startswith(ALLOWED_ANIMATIONS):
                offenders.append(f"{relative(path)}: animation {animation}")
    assert not offenders, "\n".join(offenders)


def test_type_sizes_stay_on_the_scale():
    sizes = set()
    for path in STYLED:
        sizes |= {value.strip() for value in re.findall(r"font-size:\s*([^;]+);", path.read_text())}
    stray = sizes - TYPE_SCALE
    assert not stray, f"off-scale font sizes: {sorted(stray)}; add them to TYPE_SCALE on purpose"


def _visible_text(markup):
    without_tags = re.sub(r"<[^>]+>", "", markup)
    return without_tags.strip()


def _unnamed(text, tag):
    offenders = []
    pattern = re.compile(rf"<{tag}\b([^>]*)>(.*?)</{tag}>", re.DOTALL)
    for match in pattern.finditer(text):
        attributes, inner = match.group(1), match.group(2)
        named = re.search(r"aria-label=|aria-labelledby=|title=", attributes)
        if not named and not _visible_text(inner):
            body = re.sub(r"\s+", " ", match.group(0))[:110]
            offenders.append(body)
    return offenders


@pytest.mark.parametrize("tag", ["button", "a"])
def test_interactive_elements_have_a_name(tag):
    offenders = []
    for path in STYLED:
        offenders += [f"{relative(path)}: {item}" for item in _unnamed(path.read_text(), tag)]
    assert not offenders, "\n".join(offenders)


def test_images_describe_themselves():
    offenders = []
    for path in STYLED:
        for image in re.findall(r"<img\b[^>]*>", path.read_text()):
            if "alt=" not in image:
                offenders.append(f"{relative(path)}: {image}")
    assert not offenders, "\n".join(offenders)
