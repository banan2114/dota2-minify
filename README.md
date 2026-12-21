# Minify — banan2114 build

This is the separately maintained `banan2114` build line of [Dota2 Minify by
Egezenn](https://github.com/Egezenn/dota2-minify), with its own releases and updater,
distributed under GPL-3.0-or-later.

**What these builds change**

- **Your data survives updates.** Updating, reinstalling and uninstalling keep `mods/`, your
  `config/` and the tools the app downloads. The uninstaller honours "keep my data".
- **Updates are verifiable.** They come from this repository only, the SHA-256 GitHub reports
  for the asset is checked before the installer runs, and the install happens in place.
- **You can stop a patch.** The run stops between steps, kills the helper and leaves the game
  files untouched.
- **Faster patching.** A Rust helper does the VPK work (with the Python code as a fallback),
  and the base pak lookups are cached per Dota version instead of re-searched on every run.
- **The built pak is checked** before the game sees it: missing files, wrong sizes or
  leftover temporary files are reported instead of shipping a broken addon.
- **Complete translations** for Russian, Ukrainian, Spanish and Turkish, guarded by a test.

**Versioning**

`3.x` is this line's own number, not upstream's. Community mods declare which Minify version
they support using the upstream numbering, so the compatibility check keeps using that
(`COMPAT_VERSION = 2.0.2`) — see [docs/upstream.md](docs/upstream.md) and
[CHANGELOG.md](CHANGELOG.md).

**Updates**

The app checks this repository on launch and offers the new build itself. One click on
**Update & Restart** downloads it, checks the SHA-256, closes Minify, installs silently and
opens the app again. The setup is started by a small script that waits until no `Minify.exe`
is running, so it never has to fight the copy it is replacing; if it fails, the app comes
back on the version it had and says so on the next start, naming `logs/update_*.log`.
Portable copies and other platforms get a link to the
[releases page](https://github.com/banan2114/dota2-minify/releases/latest) instead, because
there is nothing to install over.

Run the setup by hand and it recognises the copy already on the machine: it names the version
it found and asks whether to update in place, reinstall over clean program files (leftover
files from an older build are the usual reason a reinstall is needed) or hand over to the
uninstaller. Your `mods/`, `config/` and downloaded tools are kept in all three cases; only
the uninstaller asks whether to delete them. The app's own update runs silently and always
takes the in-place path.

GitHub Issues and Discussions are currently disabled. For help with this build, check the
[repository owner's profile](https://github.com/banan2114); please do not report fork-specific
problems to upstream.

---

[![Latest release](https://img.shields.io/github/v/release/banan2114/dota2-minify?style=for-the-badge)](https://github.com/banan2114/dota2-minify/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/banan2114/dota2-minify/ci.yml?branch=main&style=for-the-badge)](https://github.com/banan2114/dota2-minify/actions/workflows/ci.yml)
[![Downloads](https://img.shields.io/github/downloads/banan2114/dota2-minify/total?style=for-the-badge)](https://github.com/banan2114/dota2-minify/releases)

[Development guide](./docs/wiki/development.md) · [Included mods](https://github.com/banan2114/dota2-minify/tree/main/Minify/mods) · [Releases](https://github.com/banan2114/dota2-minify/releases)

## Features

- **Cross-platform**: Native WebView UI and CLI support on Windows and Linux (partial macOS)
- **Clean, reversible and patch-proof**: Everything gets compiled into a single `pak66_dir.vpk` without modifying original game files
- **Powerful modding API**: CSS hijacks, programmatic XML insertions, replacements, Python hooks and more to create anything you can imagine
- **Plugin friendly**: Develop plugins on `plugins/` that can work alongside the base application
- **Theming support**: Create a new look for the application with a stylesheet on `themes/`

## License

Contents of this repository are licensed under [GPL-3.0](LICENSE).

> [!NOTE]
> The project logo and some assets in `Minify/mods/*/files` originate from Dota 2 (Valve Corporation).
