# Upstream and this line

These builds descend from [Egezenn/dota2-minify](https://github.com/Egezenn/dota2-minify)
(GPL-3.0-or-later). The original code, the mods, the wiki and the artwork are his work, and
none of that changes here.

This line has its own version number, its own release channel and its own updater. Upstream
is a source of changes, not a branch we merge blindly.

## Numbers

| Constant | Meaning |
| --- | --- |
| `VERSION` in `Minify/core/base.py` | Our own line: what the build calls itself, what release tags carry (`v3.0.0`), what the updater compares. |
| `COMPAT_VERSION` | Upstream numbering that community mods declare support for. The community catalogue matches against this, never against `VERSION`. |
| `UPSTREAM_VERSION` | The upstream release this line derives from, shown in the about dialog and the README. |
| `BUILD_TAG` | Channel marker, `-rc.N` or `-beta.N` for a candidate. A tag with a marker is published as a pre-release on GitHub; an empty marker means a stable release. |

Bump `VERSION` for our own changes. Touch `COMPAT_VERSION` only when the set of supported
community mods actually changes — for example after adopting an upstream release that mods
start supporting.

## Pulling changes from upstream

- No `git merge upstream/main`. Past merges produced conflicts in exactly the files this
  line has to keep changing (`patch/__init__.py`, `ui/app.py`, `core/fs.py`,
  `scripts/*.iss`), and resolving them silently is how regressions get in.
- Instead: read what upstream changed, port what is needed by hand (preferably as a new
  module rather than an edit to an upstream file), and mention the upstream commit in the
  commit message.
- Record user-visible consequences of a port in `CHANGELOG.md` under `Unreleased`.
- Keep the fork attribution and the GPL-3.0 licence intact; the README credits upstream and
  links to it.

## Releasing

1. Bump `VERSION` (and `BUILD_TAG` only for a candidate) in `Minify/core/base.py`.
2. Add the `CHANGELOG.md` entry.
3. Merge to `main`, then tag `v{VERSION}` or `v{VERSION}-{BUILD_TAG}` — the release workflow
   refuses a tag that disagrees with `base.py`.
4. The workflow builds the Windows installer and portable package and publishes them from
   this repository, marking the release pre-release only when the tag carries a channel
   marker.
5. The `CHANGELOG.md` section for that version becomes the release notes, so the changelog
   entry is what users read on the release page.
