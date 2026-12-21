# Guidance for coding agents

This checkout is the `banan2114/dota2-minify` fork. Follow the user's task and this repository's conventions; do not assume the upstream repository is the destination for changes.

## Working in this fork

- Work on the current branch and keep changes within the requested scope. Do not switch branches.
- Preserve upstream attribution and the GPL-3.0-or-later license. This fork has its own version, release channel, and updater; read [`docs/upstream.md`](docs/upstream.md) before changing versioning, release behavior, or porting upstream changes.
- Do not merge upstream wholesale. Port only the changes needed, and note the source commit when relevant. Record user-visible changes in `CHANGELOG.md` under `Unreleased` when appropriate.
- Do not require an upstream issue or maintainer approval before doing work requested by the owner of this fork. GitHub Issues may be disabled here; do not send users to an unavailable issue tracker.
- Do not perform external actions such as publishing releases or opening pull requests unless the user explicitly requests them. Before opening a pull request, check `.github/contrib.txt`: the repository workflow automatically closes pull requests from accounts not on that allowlist. Coordinate with the owner if access needs to change.

## Setup and verification

The project requires Python 3.13 or newer and uses `uv`:

```shell
uv sync --group dev
```

For web UI changes, install locked Node dependencies and build the frontend:

```shell
npm --prefix Minify/ui/web ci
npm --prefix Minify/ui/web run build
```

The local precommit suite is:

```shell
bash scripts/precommit.sh
```

It covers Python formatting, web formatting/type/Svelte checks, Python lint, and pytest. CI additionally checks the Rust helper and Windows-specific behavior/installers; consult `.github/workflows/ci.yml` when changes touch those areas. State which checks were run and report any verification limits; do not imply the precommit script covers CI-only checks.

For a source run, use `uv run Minify` (Linux may need `uv sync --extra linux --group dev`). Build with `uv run scripts/build.py`; see `CONTRIBUTING.md` for options.
