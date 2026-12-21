"""Where the interface sends people.

The header of the app had five buttons next to About and the config folder: the wiki of the
project this line came from, its Discord, its Telegram, and its author's tip jar. A reader
of these builds clicked "GitHub" and landed in someone else's repository, "Report an Issue"
and filed it against a project that had not built what they were using, and "Buy Me a
Coffee" and paid a stranger. None of that is wrong for the original project - it is simply
not this one.

These tests keep the answer to "where does this lead?" deliberate: an external link has to
be on the list, and adding one is an edit to the list. They also keep the dead weight gone -
the mirror of a different repository, the AUR package of a different build, the sponsor
badges of a different author.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "Minify" / "ui" / "web" / "src"
DOCS = ROOT / "docs"

URL = re.compile(r"https?://[^\s\"'`)+]+")

# Every external address the interface may open, and why.
APP_LINKS = {
    # this repository, for updates and releases
    "https://api.github.com/repos/banan2114/dota2-minify/releases",
    "https://github.com/banan2114/dota2-minify/releases",
    "https://github.com/banan2114/dota2-minify/releases/latest",
    "https://github.com/banan2114/dota2-minify/releases/tag",
    "https://raw.githubusercontent.com/banan2114/dota2-minify/main/docs/announcements.json",
    # a tool the app downloads and runs, not a place it sends the reader
    "https://github.com/Dota-Modding-Community/workshoptools/releases",
}

# The same, for the site: this repository, the community mod registry, and the two plugins
# this build ships (d2pfx, community).
DOCS_LINKS = {
    "https://raw.githubusercontent.com/banan2114/dota2-minify/main",
    "https://api.github.com/repos/banan2114/dota2-minify",
    "https://api.github.com/repos/banan2114/dota2-minify/contents",
    "https://api.github.com/repos/banan2114/dota2-minify/releases",
    "https://raw.githubusercontent.com/Dota-Modding-Community/community/main",
    "https://github.com/banan2114/dota2-minify#readme",
    "https://github.com/banan2114/dota2-minify",
    "https://github.com/banan2114",
    "https://github.com/banan2114/dota2-minify/releases",
    "https://github.com/Dota-Modding-Community/community",
    "https://discord.com/invite/PBvG8D9MxT",  # the d2pfx plugin's own server
    "https://h6rd.github.io/Dota2PornFxWeb/",  # the d2pfx plugin's own site
}

# Assets and services that are not links a person clicks.
CDN_HOSTS = ("cdn.jsdelivr.net", "unpkg.com", "img.shields.io")

# The project this line comes from. Its name belongs in the README as credit, not on a
# button in someone else's build.
UPSTREAM = ("egezenn", "Egezenn", "codeberg.org", "buymeacoffee.com", "hosted.weblate.org")


def urls_in(paths):
    found = set()
    for path in paths:
        found |= set(URL.findall(path.read_text(encoding="utf-8")))
    return {url.rstrip(".,;") for url in found}


@pytest.mark.parametrize(
    "sources, allowed",
    [
        (sorted(APP.rglob("*.svelte")) + sorted(APP.rglob("*.ts")), APP_LINKS),
        (sorted(DOCS.glob("*.html")) + sorted(DOCS.glob("*.js")), DOCS_LINKS),
    ],
    ids=["app", "site"],
)
def test_every_external_link_is_a_deliberate_one(sources, allowed):
    found = {url for url in urls_in(sources) if not any(host in url for host in CDN_HOSTS)}
    unexpected = sorted(found - allowed)

    assert not unexpected, (
        f"these links were added without deciding where they lead: {unexpected}. "
        "Add them to the list in this test if they belong, or drop them."
    )


@pytest.mark.parametrize(
    "sources",
    [
        sorted(APP.rglob("*.svelte")) + sorted(APP.rglob("*.ts")),
        sorted(DOCS.glob("*.html")) + sorted(DOCS.glob("*.js")) + [DOCS / "wiki" / "_navbar.md"],
    ],
    ids=["app", "site"],
)
def test_nothing_links_back_to_the_project_this_one_came_from(sources):
    """Credit for the original work lives in the README, where it reads as credit. A button
    does not read as credit: it reads as "this is where the thing you are using lives"."""

    guilty = {}
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for name in UPSTREAM:
            if name in text:
                guilty.setdefault(str(path.relative_to(ROOT)), []).append(name)

    assert not guilty, f"links that lead to another project: {guilty}"


def test_readme_badges_describe_this_fork():
    source = (ROOT / "README.md").read_text(encoding="utf-8").split("## Features", 1)[0]

    assert "github/v/release/banan2114/dota2-minify" in source
    assert "github/actions/workflow/status/banan2114/dota2-minify/ci.yml" in source
    assert "github.com/Egezenn/dota2-minify/releases" not in source
    assert "egezenn.github.io/dota2-minify" not in source


def test_readme_omits_upstream_promotions_and_contributor_lists():
    source = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "https://github.com/Egezenn/dota2-minify" in source  # concise origin credit remains
    for removed in (
        "github.com/sponsors/Egezenn",
        "buymeacoffee.com/egezenn",
        "contrib.rocks/image?repo=egezenn/dota2-minify",
        "## Special thanks to",
        "## Sponsors",
    ):
        assert removed not in source


def test_development_guide_uses_this_repository():
    source = (DOCS / "wiki" / "development.md").read_text(encoding="utf-8")

    assert "git clone https://github.com/banan2114/dota2-minify.git" in source
    assert "git clone https://github.com/Egezenn/dota2-minify" not in source


def test_site_does_not_advertise_the_disabled_issue_form():
    source = (DOCS / "index.html").read_text(encoding="utf-8")

    assert "/issues/new/choose" not in source
    assert 'href="https://github.com/banan2114"' in source


def test_the_site_offers_one_mirror_and_it_is_this_repository():
    """The mirror switcher was built for a project published in two places. Here there is
    one place, and the second entry pointed at another author's account."""

    source = (DOCS / "mirror.js").read_text(encoding="utf-8")

    assert source.count("hostname:") == 1
    assert "banan2114/dota2-minify" in source
    assert "codeberg" not in source.lower()
