# Minify — builds from the `banan2114` line

These are builds of [Dota2 Minify](https://github.com/Egezenn/dota2-minify) published from
this repository, with a version line of their own (`3.x`). The original application, the
mods, the wiki and the artwork are the work of [Egezenn](https://github.com/Egezenn); this
line carries fixes and speed work on top of it and is released under the same licence
(GPL-3.0-or-later).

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

GitHub Issues and Discussions are currently disabled for this repository, so there is no
in-repository bug-report form. For help with these builds, check the [repository owner's
profile](https://github.com/banan2114) for available contact options; please do not report
fork-specific problems to upstream, which is maintained separately. The Support section
below contains links for those who wish to support the original author.

---

<div align="center">

# [Dota 2 Minify — banan2114 build](https://github.com/banan2114/dota2-minify)

[![logo](./docs/assets/logo.jpg)](https://github.com/banan2114/dota2-minify)

[![Latest release](https://img.shields.io/github/v/release/banan2114/dota2-minify?style=for-the-badge)](https://github.com/banan2114/dota2-minify/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/banan2114/dota2-minify/ci.yml?branch=main&style=for-the-badge)](https://github.com/banan2114/dota2-minify/actions/workflows/ci.yml)
[![Total downloads](https://img.shields.io/github/downloads/banan2114/dota2-minify/total?style=for-the-badge)](https://github.com/banan2114/dota2-minify/releases)
[![Latest downloads](https://img.shields.io/github/downloads/banan2114/dota2-minify/latest/total?style=for-the-badge)](https://github.com/banan2114/dota2-minify/releases/latest)

[![Windows](https://img.shields.io/badge/Windows-0078D6?style=for-the-badge&logo=windows11&logoColor=white)](https://github.com/banan2114/dota2-minify/releases/latest)
[![Linux portable](https://img.shields.io/badge/Linux%20Portable-FCC624?style=for-the-badge&logo=linux&logoColor=black)](https://github.com/banan2114/dota2-minify/releases/latest)

[![Development guide](https://img.shields.io/badge/Development%20Guide-181717?style=for-the-badge&logo=github&logoColor=white)](./docs/wiki/development.md)
[![Included mods](https://img.shields.io/badge/Included%20Mods-1D1D1E?style=for-the-badge&logo=github&logoColor=white)](https://github.com/banan2114/dota2-minify/tree/main/Minify/mods)

![Screenshot](./docs/assets/screenshot-1.jpg)

<table>
  <tbody>
    <tr>
      <td>
        <img src="./docs/assets/screenshot-2.png" alt="Minify interface screenshot 2">
      </td>
      <td>
        <img src="./docs/assets/screenshot-3.png" alt="Minify interface screenshot 3">
      </td>
    </tr>
    <tr>
      <td>
        <img src="./docs/assets/screenshot-4.png" alt="Minify interface screenshot 4">
      </td>
      <td>
        <img src="./docs/assets/screenshot-5.png" alt="Minify interface screenshot 5">
      </td>
    </tr>
  </tbody>
</table>
</div>

</div>

## Features

- **Cross-platform**: Native WebView UI and CLI support on Windows and Linux (partial macOS)
- **Clean, reversible and patch-proof**: Everything gets compiled into a single `pak66_dir.vpk` without modifying original game files
- **Powerful modding API**: CSS hijacks, programmatic XML insertions, replacements, Python hooks and more to create anything you can imagine
- **Plugin friendly**: Develop plugins on `plugins/` that can work alongside the base application
- **Theming support**: Create a new look for the application with a stylesheet on `themes/`

## Support

Dota 2 Minify is free forever and has no exclusive or premium features.

This fork is maintained separately by `banan2114`; it is not the upstream author's release channel. If you would like to support the original project and its author, use their [GitHub Sponsors](https://github.com/sponsors/Egezenn) or [Buy Me a Coffee](https://buymeacoffee.com/egezenn) pages. Those donations support upstream, not this fork.

## Thanks

This project wouldn't be available without the work of the community. Thanks to everyone that has contributed to the project over at GitHub and Discord!

## Special thanks to

![contributors](https://contrib.rocks/image?repo=egezenn/dota2-minify)

| Mod                                                                                       | Author                                             | Other                                                                                                        |
| ----------------------------------------------------------------------------------------- | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| [`#base`](./Minify/mods/#base)                                                            | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`#DevTools`](./Minify/mods/#DevTools)                                                    | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`#English Fix`](./Minify/mods/#English%20Fix)                                            | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Auto Accept Match`](./Minify/mods/Auto%20Accept%20Match)                                | [MeGaNeKoS](https://github.com/MeGaNeKoS)          |                                                                                                              |
| [`Custom Background Image`](./Minify/mods/Custom%20Background%20Image)                    | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Custom Background Video`](./Minify/mods/Custom%20Background%20Video)                    | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Custom Fonts`](./Minify/mods/Custom%20Fonts)                                            | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Custom Hero Grids`](./Minify/mods/Custom%20Hero%20Grids)                                | [Egezenn](https://github.com/Egezenn)              | [Project](https://github.com/Egezenn/dota2-precompiled-grids)                                                |
| [`Dark Terrain`](./Minify/mods/Dark%20Terrain)                                            | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Minify Base Attacks`](./Minify/mods/Minify%20Base%20Attacks)                            | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Minify Spells & Items`](./Minify/mods/Minify%20Spells%20&%20Items)                      | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Misc Optimization`](./Minify/mods/Misc%20Optimization)                                  | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Mute Ambient Sounds`](./Minify/mods/Mute%20Ambient%20Sounds)                            | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Mute Default Announcer`](./Minify/mods/Mute%20Default%20Announcer)                      | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Mute Default Kill Spree Sounds`](./Minify/mods/Mute%20Default%20Kill%20Spree%20Sounds/) | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Mute Taunt Sounds`](./Minify/mods/Mute%20Taunt%20Sounds)                                | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Mute Voice Line Sounds`](./Minify/mods/Mute%20Voice%20Line%20Sounds)                    | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`OpenDotaGuides Guides`](./Minify/mods/OpenDotaGuides%20Guides)                          | [Egezenn](https://github.com/Egezenn)              | [Project](https://github.com/Egezenn/OpenDotaGuides)                                                         |
| [`Random Tweaks`](./Minify/mods/Random%20Tweaks)                                          | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Remove Foliage`](./Minify/mods/Remove%20Foliage)                                        | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Remove Hero Renders`](./Minify/mods/Remove%20Hero%20Renders)                            | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Remove Main Menu Background`](./Minify/mods/Remove%20Main%20Menu%20Background)          | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Remove Pings`](./Minify/mods/Remove%20Pings)                                            | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Remove River`](./Minify/mods/Remove%20River)                                            | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Remove Showcases`](./Minify/mods/Remove%20Showcases)                                    | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Remove Sprays`](./Minify/mods/Remove%20Sprays)                                          | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Remove Weather Effects`](./Minify/mods/Remove%20Weather%20Effects)                      | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Repopulate Unit Query HUD`](./Minify/mods/Repopulate%20Unit%20Query%20HUD)              | [MeGaNeKoS](https://github.com/MeGaNeKoS)          |                                                                                                              |
| [`Reposition & Rescale HUD`](./Minify/mods/Reposition%20&%20Rescale%20HUD)                | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |
| [`Revamp Hero Grid Layout`](./Minify/mods/Revamp%20Hero%20Grid%20Layout)                  | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Revert Ping Sounds`](./Minify/mods/Revert%20Ping%20Sounds)                              | [Egezenn](https://github.com/Egezenn)              |                                                                                                              |
| [`Show NetWorth`](./Minify/mods/Show%20NetWorth)                                          | [MeGaNeKoS](https://github.com/MeGaNeKoS)          |                                                                                                              |
| [`Stat Site Buttons`](./Minify/mods/Stat%20Site%20Buttons)                                | [Egezenn](https://github.com/Egezenn)              | Generalized off of `Dotabuff in Profiles` by [yujin sharingan](https://discord.com/users/234341830647480321) |
| [`Transparent HUD`](./Minify/mods/Transparent%20HUD)                                      | [ZerdacK](https://github.com/DotaModdingCommunity) | [Egezenn](https://github.com/Egezenn)                                                                        |
| [`Tree Mod`](./Minify/mods/Tree%20Mod)                                                    | [robbyz512](https://github.com/robbyz512)          |                                                                                                              |

| Mod Depots                                                            | Author                                | Other                                                                                                                                                                                                                                  |
| --------------------------------------------------------------------- | ------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Community Mods](https://github.com/Dota-Modding-Community/community) | [Egezenn](https://github.com/Egezenn) | Available thanks to mod authors and maintainers                                                                                                                                                                                        |
| [D2PFX](https://github.com/h6rd/Dota2PornFxWeb)                       | [rotten](https://github.com/h6rd)     | Thanks to [rotten](https://github.com/h6rd) for unifying/maintaining/creating a large collection of VPK mods and [mod authors](https://github.com/h6rd/Dota2PornFxWeb#credits), integrated in by [Egezenn](https://github.com/Egezenn) |

## Dependencies

### Binaries

| Name                                                                          | Usage                        | License                                                                                                                                                 |
| ----------------------------------------------------------------------------- | ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [Inno Setup](https://jrsoftware.org/isinfo.php)                               | Windows Installer generation | [Inno Setup License](https://jrsoftware.org/islicense.php)                                                                                              |
| [PyInstaller](https://pyinstaller.org)                                        | Compilation                  | [GPLv2 or later + additional properties](https://github.com/pyinstaller/pyinstaller/blob/develop/COPYING.txt)                                           |
| [Python](https://www.python.org)                                              | Core language                | [PSFL license](https://github.com/python/cpython/blob/main/LICENSE)                                                                                     |
| [ripgrep](https://github.com/BurntSushi/ripgrep)                              | RegExp patterns              | [Unlicense](https://github.com/BurntSushi/ripgrep/blob/master/UNLICENSE) & [MIT license](https://github.com/BurntSushi/ripgrep/blob/master/LICENSE-MIT) |
| [Source 2 Viewer](https://github.com/ValveResourceFormat/ValveResourceFormat) | Asset decompilation          | [MIT license](https://github.com/ValveResourceFormat/ValveResourceFormat/blob/master/LICENSE)                                                           |

### Python packages

| Name                                                                   | Usage                                     | License                                                                              |
| ---------------------------------------------------------------------- | ----------------------------------------- | ------------------------------------------------------------------------------------ |
| [defusedxml](https://github.com/tiran/defusedxml)                      | Secure XML parsing                        | [PSFL license](https://github.com/tiran/defusedxml/blob/main/LICENSE)                |
| [json-with-comments](https://github.com/n-takumasa/json-with-comments) | JSON parsing with comments                | [MIT license](https://github.com/n-takumasa/json-with-comments/blob/main/LICENSE)    |
| [psutil](https://github.com/giampaolo/psutil)                          | Checking processes existences             | [BSD-3-Clause license](https://github.com/giampaolo/psutil/blob/master/LICENSE)      |
| [pycairo](https://github.com/pygobject/pycairo)                        | Cairo graphics bindings for GTK           | [LGPL-2.1 / MPL-1.1 license](https://github.com/pygobject/pycairo/blob/main/COPYING) |
| [pygobject](https://gitlab.gnome.org/GNOME/pygobject)                  | GObject GTK bindings                      | [LGPL-2.1 license](https://gitlab.gnome.org/GNOME/pygobject/-/blob/main/COPYING)     |
| [pywebview](https://pywebview.flowrl.com)                              | Webview GUI window framework              | [BSD-3-Clause license](https://github.com/r00t2/pywebview/blob/master/LICENSE)       |
| [requests](https://github.com/psf/requests)                            | Downloading/querying project dependencies | [Apache-2.0 license](https://github.com/psf/requests/blob/main/LICENSE)              |
| [typer](https://github.com/fastapi/typer)                              | CLI framework                             | [MIT license](https://github.com/fastapi/typer/blob/master/LICENSE)                  |
| [vdf](https://github.com/ValvePython/vdf)                              | Serializing VDFs                          | [MIT license](https://github.com/ValvePython/vdf/blob/master/LICENSE)                |
| [vpk](https://github.com/ValvePython/vpk)                              | VPK interaction                           | [MIT license](https://github.com/ValvePython/vpk/blob/master/LICENSE)                |

### Web Frontend dependencies

| Name                                         | Usage                            | License                                                             |
| -------------------------------------------- | -------------------------------- | ------------------------------------------------------------------- |
| [Svelte](https://github.com/sveltejs/svelte) | Reactive UI framework            | [MIT license](https://github.com/sveltejs/svelte/blob/main/LICENSE) |
| [Vite](https://github.com/vitejs/vite)       | Frontend build tool & dev server | [MIT license](https://github.com/vitejs/vite/blob/main/LICENSE)     |

### Development dependencies

| Name                                           | Usage                | License                                                               |
| ---------------------------------------------- | -------------------- | --------------------------------------------------------------------- |
| [pytest](https://github.com/pytest-dev/pytest) | Testing framework    | [MIT license](https://github.com/pytest-dev/pytest/blob/main/LICENSE) |
| [ruff](https://github.com/astral-sh/ruff)      | Linter and formatter | [MIT license](https://github.com/astral-sh/ruff/blob/main/LICENSE)    |

<div align="center">

## Sponsors

<table align="center">
  <tbody>
    <tr>
      <td align="center">
        <a href="https://weblate.org">
          <img src="https://s.weblate.org/cdn/Logo-Darktext-borders.png" width="200" alt="Weblate">
        </a>
      </td>
      <td>
        Thanks to <a href="https://weblate.org">Weblate</a> for powering our translations and providing Libre Hosting!
      </td>
    </tr>
    <tr>
      <td align="center">
        <a href="https://signpath.io/?utm_source=foundation&utm_medium=github&utm_campaign=dota2-minify">
          <img src="https://github.com/SignPath/fdn-website/raw/main/docs/assets/logo.svg" width="200" alt="SignPath">
        </a>
      </td>
      <td>
        Free code signing on Windows provided by <a href="https://signpath.io/?utm_source=foundation&utm_medium=github&utm_campaign=dota2-minify">SignPath.io</a>, certificate by <a href="https://signpath.org/?utm_source=foundation&utm_medium=github&utm_campaign=dota2-minify">SignPath Foundation</a>.
      </td>
    </tr>
  </tbody>
</table>
</div>

## License

Contents of this repository are licensed under [GPL-3.0](LICENSE).

> [!NOTE]
> The project logo and some assets in `Minify/mods/*/files` originate from Dota 2 (Valve Corporation).
