"""Guards the version model of this build.

Two numbers live side by side on purpose:

- `VERSION` is our own line - what the application calls itself, what release tags carry
  and what the updater compares.
- `COMPAT_VERSION` is the upstream numbering that community mods declare support for.

They must not be confused: putting our own line into the compatibility check would hide
every community mod from the catalogue.
"""

import re

from core import base
from plugins.community import api as community_api

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def test_our_version_is_a_plain_semver(monkeypatch):
    # A build marker is a channel, not part of the released number.
    assert SEMVER.match(base.VERSION), base.VERSION


def test_the_upstream_release_is_recorded_separately():
    assert SEMVER.match(base.COMPAT_VERSION), base.COMPAT_VERSION
    assert base.UPSTREAM_VERSION == base.COMPAT_VERSION


def test_the_displayed_version_is_the_release_or_its_marker():
    assert base.DISPLAY_VERSION == base.VERSION or base.DISPLAY_VERSION.startswith(f"{base.VERSION}-")


def test_the_window_title_names_the_build():
    assert base.TITLE.startswith(base.APP_NAME)
    assert base.DISPLAY_VERSION in base.TITLE


def test_community_mods_are_matched_against_the_upstream_number(monkeypatch):
    """Our own line moving must not make every community mod look incompatible."""
    monkeypatch.setattr(base, "VERSION", "9.9.9")
    monkeypatch.setattr(base, "COMPAT_VERSION", "2.0.2")

    item = {"releases": {"1.0.0": ["2.0.2"]}}

    assert community_api._tag_is_compatible(item, "1.0.0") is True
    assert community_api._enrich_entry(item | {"name": "Example", "type": "mod"}, {}) is not None
