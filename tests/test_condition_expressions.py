"""Conditions in mod files can now compare a setting's value, not only its truthiness.

The HUD themes used to be three separate mods because a styling file could only ask
"is this on?", never "which one did they pick?". A `combo` setting in the settings
window produces a word - graphite, crimson, toxic - and `if:key==value` is how a
file chooses its block by that word. These tests pin both halves: the comparison
itself, and the bundled HUD Theme mod staying in step with its own setting.
"""

import json
from pathlib import Path

import pytest

from patch.manifest_utils import evaluate_condition, get_effective_settings, process_css_content
from ui.services.config_service import ConfigService

ROOT = Path(__file__).resolve().parents[1]
THEME_MOD = ROOT / "Minify" / "mods" / "HUD Theme"
# The accent each palette paints its buy button with (see the curated rules in
# each block of the merged styling.css). A theme leaking into another theme's
# output shows up here as the wrong accent surviving.
ACCENTS = {"graphite": "#5aa2ff", "crimson": "#ff5566", "toxic": "#3ddc68"}


@pytest.mark.parametrize(
    "expr,settings,expected",
    [
        ("theme", {"theme": "crimson"}, True),
        ("theme", {"theme": ""}, False),
        ("theme", {}, False),
        ("flag", {"flag": True}, True),
        ("flag", {"flag": "false"}, False),
        ("theme==crimson", {"theme": "crimson"}, True),
        ("theme==crimson", {"theme": "graphite"}, False),
        ("theme==crimson", {}, False),
        ("theme!=crimson", {"theme": "graphite"}, True),
        ("theme!=crimson", {"theme": "crimson"}, False),
        ("theme!=crimson", {}, True),
        ("theme == crimson", {"theme": "crimson"}, True),
        ("flag==true", {"flag": True}, True),
        ("flag==false", {"flag": True}, False),
        ("count==2", {"count": 2}, True),
    ],
)
def test_evaluate_condition(expr, settings, expected):
    assert evaluate_condition(expr, settings) is expected


def test_non_string_conditions_are_unchanged():
    assert evaluate_condition(None, {}) is True
    assert evaluate_condition(True, {}) is True
    assert evaluate_condition(False, {}) is False


THREE_BLOCKS = """\
/* if:theme==graphite */
graphite
/* endif */
/* if:theme==crimson */
crimson
/* endif */
/* if:theme==toxic */
toxic
/* endif */
"""


@pytest.mark.parametrize("choice", ["graphite", "crimson", "toxic"])
def test_css_blocks_follow_the_chosen_value(choice):
    out = process_css_content(THREE_BLOCKS, {"theme": choice})
    for name in ACCENTS:
        assert (name in out) is (name == choice)


def test_css_blocks_without_a_setting_apply_nothing():
    assert process_css_content(THREE_BLOCKS, {}) == ""


def hud_theme_manifest():
    return json.loads((THEME_MOD / "manifest.json").read_text(encoding="utf-8"))


def test_the_hud_theme_setting_is_the_combo_the_blocks_expect():
    (setting,) = hud_theme_manifest()["settings"]
    assert setting["key"] == "hud_theme"
    assert setting["type"] == "combo"
    assert setting["default"] in ACCENTS
    assert [item["value"] for item in setting["items"]] == list(ACCENTS)

    parsed = ConfigService.parse_setting_item(setting, mod_folder="HUD Theme")
    # What reaches the window: the choices, the default, and every caption.
    assert [item["value"] for item in parsed["items"]] == list(ACCENTS)
    assert parsed["default"] == setting["default"]
    assert parsed["texts"] == {lang: setting[f"text_{lang}"] for lang in ("ru", "es", "tr", "uk")}


# Layout containers the stock HUD leaves transparent. Painting one exposes its
# whole box: #lower_hud became a slab across the bottom of the screen and the
# top-bar player boxes hung as two dark rectangles. The header comment in the
# stylesheet mentions these names in prose, so the guard looks for rules.
SLAB_SELECTORS = [
    "#lower_hud",
    "#minimap_container",
    "#center_with_stats",
    "#TopBarRadiantPlayersContainer",
    "#TopBarDirePlayersContainer",
    "#Main",
    "#NewPlayerShopConsumables",
    ".StatBranchCenter",
]


@pytest.mark.parametrize("theme", ACCENTS)
def test_no_theme_paints_a_layout_container(theme):
    manifest = hud_theme_manifest()
    css = (THEME_MOD / "styling.css").read_text(encoding="utf-8")
    out = process_css_content(css, get_effective_settings(manifest, {"hud_theme": theme}))
    for selector in SLAB_SELECTORS:
        assert f"{selector} {{" not in out, selector


@pytest.mark.parametrize("theme,accent", ACCENTS.items())
def test_each_theme_applies_only_its_own_block(theme, accent):
    manifest = hud_theme_manifest()
    css = (THEME_MOD / "styling.css").read_text(encoding="utf-8")
    out = process_css_content(css, get_effective_settings(manifest, {"hud_theme": theme}))

    assert out.count("/* g:") == 23
    for name, other in ACCENTS.items():
        assert (other in out) is (name == theme)


def test_the_default_theme_is_graphite():
    manifest = hud_theme_manifest()
    css = (THEME_MOD / "styling.css").read_text(encoding="utf-8")
    out = process_css_content(css, get_effective_settings(manifest, {}))
    assert ACCENTS["graphite"] in out
    assert ACCENTS["crimson"] not in out
