# Development Guide

This guide applies to the `banan2114/dota2-minify` build line. It is maintained separately from [upstream](https://github.com/Egezenn/dota2-minify), so clone this repository when developing for this build. The app, mods, and their formats retain upstream attribution and the same license.

GitHub Issues and Discussions are disabled for this repository. For questions or contributor-access coordination, see the support note in the [repository README](https://github.com/banan2114/dota2-minify#readme); do not report fork-specific problems to upstream.

## Running from source

Prerequisites: Git, Python 3.13+, [`uv`](https://docs.astral.sh/uv/), and Node.js 20+ with npm for frontend work.

```shell
git clone https://github.com/banan2114/dota2-minify.git
cd dota2-minify
uv sync --group dev
npm --prefix Minify/ui/web ci
npm --prefix Minify/ui/web run build
uv run Minify
```

On Linux, install the optional GTK dependencies as well:

```shell
uv sync --group dev --extra linux
```

## Creating mods

Minify supports many modifications declaratively. When no built-in mechanism fits, place files in `Minify/mods/<mod_name>/files` to include them in the generated pak, or add a Python script for custom behavior.

| Modification | Refresh required for changes | Workshop requirement |
| --- | --- | --- |
| [`files`](development/mod-structure.md#filesfiles_uncompiled-directory) | No | No |
| [`files_uncompiled`](development/mod-structure.md#filesfiles_uncompiled-directory) | No | Yes |
| [`manifest.json`](development/mod-structure.md#manifestjson) | Yes<sup>1</sup> | - |
| [`notes.md`](development/mod-structure.md#notesmd) | No | - |
| `preview.webp`, `preview.gif`, `preview.jpg`, or `preview.png` | Yes | - |
| [`blacklist.txt`](development/mod-structure.md#blacklisttxt) | No | No |
| [`replacer.json`](development/mod-structure.md#replacerjson) | No | No |
| [`remap.json`](development/mod-structure.md#remapjson) | No | Yes |
| [`script.py`](development/scripting.md#scriptpy-template) | No<sup>2</sup> | No |
| [`styling.css`](development/ui-modding.md#stylingcss) | No | Yes |
| [`xml.json`](development/ui-modding.md#xmljson) | No | Yes |
| `*.vpk` | No | No |

<sup>1</sup> The build engine reads `always` and `dependencies` dynamically when patching starts. Settings structure and other UI metadata are read during the initial scan; use **Refresh** in Settings or restart Minify after changing them.

<sup>2</sup> This applies to initial scripts (`script_initial.py`).

For more detail, see [Mod Structure](development/mod-structure.md), [Scripting](development/scripting.md), and [UI Modding](development/ui-modding.md). For Dota 2 internals, see the [Dota Modding Community documentation](https://dota-modding-community.github.io/dota2-docs).

### Distribution

To submit a mod, plugin, or theme to the Community registry, follow the instructions in the [registry repository](https://github.com/Dota-Modding-Community/community).
