# Contributing to this fork

This repository publishes the `banan2114` build line of Dota2 Minify. It is maintained separately from [upstream](https://github.com/Egezenn/dota2-minify), with its own version, releases, and updater. Please report or discuss changes for this build here rather than sending users to upstream.

GitHub Issues are currently disabled. For a question or to coordinate contributor access, contact the repository owner through a channel they have provided. You do not need to create an upstream issue before working on this fork.

## Contributor access

The pull-request workflow accepts only accounts listed in [`.github/contrib.txt`](.github/contrib.txt). A pull request from an unlisted account is closed automatically. If you want to contribute and are not listed, ask the repository owner to coordinate access before opening a pull request. Do not open a test PR to check whether the workflow will allow it.

## Development setup

Requirements: Python 3.13+, `uv`, and Node.js 20+ for web UI work.

```shell
uv sync --group dev
```

For web UI work, install the lockfile dependencies:

```shell
npm --prefix Minify/ui/web ci
```

Run the application from the repository root with:

```shell
uv run Minify
```

Linux may require the optional GTK dependencies:

```shell
uv sync --extra linux --group dev
```

## Checks

Run the local precommit suite before submitting:

```shell
bash scripts/precommit.sh
```

This checks Python formatting, web formatting, TypeScript and Svelte, Python lint, and pytest. CI also covers Rust formatting/lint/tests, Python↔Rust VPK cross-checks, and Windows-specific behavior and installer compilation. If your change touches Rust or Windows packaging, review and run the relevant checks in [`.github/workflows/ci.yml`](.github/workflows/ci.yml) where your environment permits. Mention any checks that could not be run.

For focused Python tests, use `uv run pytest path/to/test_file.py`. For web UI changes, also run:

```shell
npm --prefix Minify/ui/web run build
```

## Changes to this fork

- Keep user data and downloaded tools safe across update, reinstall, and uninstall paths.
- Keep update and release URLs pointed at this repository unless a task explicitly requires otherwise.
- Follow the separate version and compatibility rules in [`docs/upstream.md`](docs/upstream.md). In particular, `VERSION` and `COMPAT_VERSION` serve different purposes.
- For user-visible changes, add a concise entry under `Unreleased` in `CHANGELOG.md`.
- When porting upstream work, port the necessary changes deliberately rather than merging upstream wholesale; note the source commit in the change description.
- Preserve upstream attribution and the GPL-3.0-or-later license.

## Mod development

See the local [development guide](docs/wiki/development.md) for mod structure and scripting. Features that require network access should fail safely for offline users. Keep highly specific or complex mod behavior in a script within that mod's folder.

## Build

Build the application with:

```shell
uv run scripts/build.py
```

Useful options include `-s` (symlink source files), `--no-plugins`, `--clean`, `--skip-npm`, `--skip-pyinstaller`, and `--setup`. Run `uv run scripts/build.py --help` for the complete current option list.
