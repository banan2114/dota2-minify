"""Conditions in mod files can compare a setting's value, not only its truthiness.

The original conditions asked only "is this on?" - enough for checkboxes. A `combo`
setting in the settings window produces a word instead, and `if:key==value` is how a
file gates a block on that word. The HUD theme mod that first needed this was later
removed for looking wrong in game; the comparison stays, as a general tool, and these
tests pin it.
"""

import pytest

from patch.manifest_utils import evaluate_condition, process_css_content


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


CHOICES = ("graphite", "crimson", "toxic")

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


@pytest.mark.parametrize("choice", CHOICES)
def test_css_blocks_follow_the_chosen_value(choice):
    out = process_css_content(THREE_BLOCKS, {"theme": choice})
    for name in CHOICES:
        assert (name in out) is (name == choice)


def test_css_blocks_without_a_setting_apply_nothing():
    assert process_css_content(THREE_BLOCKS, {}) == ""
