# Changelog

All notable changes to these builds. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html) on its own
line: `VERSION` is what this build calls itself, `COMPAT_VERSION` is the upstream numbering
that community mods declare support for (see [docs/upstream.md](docs/upstream.md)).

## [3.5.1] - 2026-12-22

### Added

- The Mods tab can filter by enabled or disabled mods (with counts), sort by name,
  enabled-first or category, and switch tile size between large, medium and small.
  The choice is remembered between runs.

## [3.5.0] - 2026-12-22

### Removed

- The HUD Theme mod (and the Graphite/Crimson/Toxic presets before it). The flat
  recolors looked wrong in game no matter how they were packaged - repainting
  panels shades in slabs - so the mod is gone rather than reshaped again.

## [3.4.10] - 2026-12-22

### Changed

- The three HUD theme mods (Graphite, Crimson, Toxic) are now a single `HUD Theme`
  mod: enable it and pick the palette in Settings, under the mod's name, instead of
  switching three mods on and off. Mod style files can now also gate a block on a
  setting's exact value (`/* if:key==value */`), which is what the choice uses. The
  themes paint only panels that carry a background in the stock HUD - whole layout
  containers (#lower_hud, the top-bar player boxes) stay transparent, where painting
  them showed up as giant slabs.

## [3.4.9] - 2026-12-22

### Changed

- The update window now says what will actually be downloaded - the small update pack
  when one applies, the full setup, or the portable build - with its size on the
  button, and the download line shows the file the app is really fetching instead of
  the setup's name. Release notes render as formatted Markdown (headings, lists,
  links, code) instead of raw text, and stay readable while the download runs.

## [3.4.8] - 2026-12-22

### Added

- HUD Themes: three recolor presets for the main HUD panels - Graphite (blue accent),
  Crimson and Toxic. The rules reuse selectors already proven in Transparent HUD,
  Reposition & Rescale HUD and Random Tweaks, remapping their colors into each
  theme's ramp so gameplay colors (health, mana, gold) keep their hue. Enable only
  one theme at a time.

## [3.4.7] - 2026-12-22

### Fixed

- 3.4.6 does not start at all: it dies in a PyInstaller runtime hook with "No module
  named 'inspect'" before any window appears. The loose-bytecode split introduced in
  3.4.6 misclassified every standard-library module built on another drive (C: vs the
  checkout's D: on the build runners) as an application module and dropped it from the
  archive. Affected installs cannot update themselves - please download the 3.4.7
  setup from the releases page instead.

## [3.4.6] - 2026-12-21

### Added

- Differential update packs. A release now also ships a small pack holding only the files
  that changed since the previous one, and an installed build updates from it - verified
  against the manifest it carries - instead of downloading the whole setup again. When
  there is no pack for the running version, or anything about it does not check out, the
  update falls back to the setup exactly as before. The application's modules ship as
  loose bytecode rather than one archive, which is what makes a code-only fix a small
  pack instead of a large one.

### Fixed

- Sources the compiler renames - `.css` to `.vcss_c`, `.xml` to `.vxml_c`, pictures to
  `.vtex_c` - are now actually kept by the compiled cache. The cache looked for the output
  under `source + "_c"`, never found it for those extensions, and recompiled them on every
  run: about a second and a half of every changed patch.
- Launching the game through the prelaunch path now patches again when the pak is gone,
  even if Dota's version has not changed. The version stamp cannot tell a deleted pak from
  a patched game, and that path never opens the window whose banner would say so.

### Changed

- The "nothing has changed" and "nothing to compile" messages now go through the
  localization dictionary like the rest of the terminal output, instead of being hardcoded
  English.

## [3.4.5] - 2026-12-21

### Changed

- A run that does compile no longer hands the compiler the files already answered for. The
  compiler scans its whole input before compiling anything, and in a one-mod change that
  scan - over every mesh beside the restored models, every copy-through file and every
  already-compiled file a mod shipped - was 1.6 s of a 6.9 s patch. Inert files now leave
  the input with the restored sources of their folder, and copy-through files are put in
  the output by the patch itself on every run, compiler or not. A shipped compiled file
  whose source is still waiting to compile stays in the input, where which of the two wins
  remains the compiler's call.
- The rebuild check now runs before the game pak's file list is read, so a patch that
  keeps the pak it already built does not pay for the listing either.

## [3.4.4] - 2026-12-21

### Changed

- A warm patch no longer starts `resourcecompiler` just to scan the files it makes nothing
  of. Restoring a model's compiled file leaves its `.dmx` meshes in the compiler's input, and
  the compiler was being launched every run to look at them and do nothing - about 1.5 s of
  a 6.6 s warm patch. What a compile made of each source is now kept with the answer: a file
  it only reads is marked inert for those exact bytes, and a file it copies through unchanged
  is put in the output by the patch itself on the runs that skip the compiler, as is an
  already-compiled file a mod shipped. Extensions the compiler is known to compile are never
  marked - no output from one of those means a failed compile, and forgetting it would drop
  the file from the pak.
- The Rust helper opens the game pak's index from memory instead of a byte at a time, checks
  an extraction's folders once however many files live in them, reuses the chunk file it is
  reading, and checksums eight bytes at a time through eight tables instead of one. Opening
  the game's hundred-thousand-entry index was most of a remap's unpack, and the checksum is
  computed over every byte of a build twice.
- A chunked pak is now written in one pass over its sources instead of two. The tree's size
  and layout depend only on names and sizes, so the directory file reserves the tree, the
  data streams into the chunk files with its checksum taken as it goes, and the tree is
  patched in place afterwards. Sizes come from metadata; contents are read once. An
  unchunked archive keeps the checksum pass ahead of the write, because its whole-file hash
  covers the tree and the embedded data in file order and could not be patched in after.
- The compiled cache's scan now reads each staged source once and hashes it, and the
  neighbours a model names ride in its key by content rather than by size alone. Reading
  every source again to restore, to count what was left and to collect was most of what the
  `compiled cache` phase cost once the compiler itself was skipped, and a mesh rewritten at
  the same length now recompiles its model instead of restoring the old mesh's answer.
- A patch whose inputs are unchanged since the last successful one keeps the pak it already
  built. The active mods and their settings, their folders' contents, the plugins and the
  patcher's own code, the blank files, the tools' stamps and the game's version are
  fingerprinted before anything is staged (`rebuild check` in the timing report); when the
  digest matches the last clean patch's and every file of that pak family is still there at
  the recorded size, the run ends there - the steam options and after-patch scripts still
  run. The fingerprint is recorded only by a patch whose self-check passed, and dropped by
  one whose did not. `--force-rebuild` on the command line, or the new advanced
  `force_rebuild` setting, builds anyway. A mod script that reads files outside its own
  folder is not fingerprinted: keep such a mod's inputs inside it, or force the rebuild.

## [3.4.3] - 2026-12-21

### Changed

- A warm patch no longer rebuilds what the resource compiler has already compiled. The compile
  step hands `resourcecompiler` the whole staged tree every run and it recompiles every source
  in it - about three seconds that usually have nothing new to do. What it makes of a source
  depends only on that source's bytes, on the sources next to it that it names (a model reads
  its `.dmx` meshes) and on the compiler itself, so the answers are now kept in
  `cache/compiled`: a source whose bytes have not changed gets its compiled file back and is
  taken out of the compiler's input, and the compiler is left only with what is actually new.
  The cache is written last-manifest-last like the decompile cache, is capped at 3 GiB, and
  `cache/decompiled` now uses the same shared machinery (`patch/file_cache.py`).
- The Rust helper is started once per run instead of once per job. A patch unpacks a dozen
  archives for its plugins and packs one, and on Windows starting the binary cost more than
  unpacking a small archive did. The helper now serves jobs over its standard input
  (`minify-vpk --server`): a request is one line, an answer is `ok` or `err<TAB>message`, and
  the loop ends when the pipe closes - which it does on its own if the patch exits, a crash
  included, so no process is left holding the binary an update wants to replace. A helper that
  cannot be started or stops answering falls back to one process per job, and a job it refuses
  falls back to the Python code exactly as before.
- The packer's checksum pass now reads the sources on every core instead of one. It is the
  pass that only reads: a byte-wise CRC table over a whole build on a single thread was the
  largest part of `vpk pack` that was not the write itself.

## [3.4.2] - 2026-12-21

### Fixed

- A warm run no longer rebuilds the game pak's file list, and no longer repeats every
  blacklist search. `steam.inf` may or may not end with a newline, and the stamp that says
  which install a cached list belongs to kept that newline inside the stamp while the file it
  was stored in was read back trimmed - so a list written for this exact install looked like
  one from another, and both `cache/gamepakcontents.txt` and the `cache/pak_lookups.json`
  keyed on it were rebuilt on every run (1.4 s and 0.9 s of a warm patch). The version is
  trimmed where it is read and in the stamp, and the cached `steam.inf` comparison uses the
  same trimmed text.
- The rebuild notice is a line of its own rather than a warning: a warning ends an otherwise
  successful patch with "Minify encountered errors".

## [3.4.1] - 2026-12-21

### Fixed

- 3.4.0 could not start. The frozen build collects modules by reading the code, and
  `requests` and `psutil` - left out of the interface's start-up by naming them in a string -
  were not collected at all, so the first check of the process list stopped the application
  with "module 'psutil' has no attribute 'process_iter'" (and the RAM line of the
  diagnostics file said "unknown"). Both are imported where they are used again, which the
  bundler can read, and both are named in the spec's `hiddenimports` so a later rewrite
  cannot drop them quietly. Starting the interface still costs about 110 ms and 29 MB
  instead of the 152 ms and 36 MB it took before this work.
- A second patch of the same game failed to compile. A remapped model is decompiled together
  with the `.dmx` meshes and animations it names, and the cache kept only the model's text:
  a warm run put the model back without them and `resourcecompiler` stopped with "DMX file
  does not exist". The cache keeps the whole folder a decompile fills now, and puts all of it
  back. Its `CACHE_VERSION` moved to 2, so the entries 3.4.0 wrote are ignored and the first
  run after this update decompiles again.

## [3.4.0] - 2026-12-21

### Changed

- The window opens sooner. `requests` and `psutil` were imported before the interface
  existed, and only a download and a process check ever use them; they are now imported the
  first time something asks for them. Starting the backend takes about 88 ms instead of
  135 ms and holds about 29 MB instead of 36 MB.
- A rebuilt file list of the game's pak is asked of the native helper, which reads the same
  index far faster than the Python parser: that step was 1.4 s whenever the cached list no
  longer described the install, and it is now a fraction of that. It is also measured apart
  from reading the cached list, so a listing that is rebuilt on every run shows up instead
  of looking like a slow disk.

### Fixed

- A failed `resourcecompiler` or Source2Viewer run says what it said. The error used to be
  "exited with code 1, see the log" - a log the person reading the crashlog does not have -
  so the last lines of the tool's own output now travel with the message.
- The diagnostics zip is timed. Collecting it after a failure (it queries the driver and the
  system) took seconds that the timing report showed as "not measured", which read like a
  patch that had lost time somewhere. The GPU query also asks the registry before WMI now,
  which answers in milliseconds instead of starting PowerShell.

## [3.3.10] - 2026-12-21

### Changed

- The native helper opens an archive once when it is asked for selected entries. It used to
  read the pak's index to check that those entries exist and then open the same file again to
  extract them, so unpacking a remap's two assets read the game's hundred-thousand-entry index
  twice - most of what that step cost.

## [3.3.9] - 2026-12-21

### Changed

- Source2Viewer's answers are kept between runs. Decompiling a compiled asset costs a second
  or two, and what comes out depends only on the asset's bytes and on the decompiler, so a
  remap of game files that have not changed reuses the source an earlier run produced instead
  of starting Source2Viewer again - `remap decompile` was the largest remaining phase of a
  patch. The files a run decompiles out of the game's paks are kept the same way, keyed by the
  archives and the file lists, so a warm run skips that step as well. The cache lives in
  `cache/decompiled`, is only trusted as a whole, and drops what is a month old.

## [3.3.8] - 2026-12-21

### Changed

- A remap's target assets are unpacked from the game's pak in one helper call instead of one
  call per rule: opening that archive costs about a second, and a mod with two rules paid it
  twice. A set too large to fit on one command line is still unpacked rule by rule.
- Blanking no longer asks the file system about every hidden path on its own. The paths are
  grouped by directory and each directory is listed once, which answers the same question for
  tens of thousands of paths in a few thousand calls - on Windows a delete attempt on a file
  that is not there is a full round trip, and that step was most of the blacklist's time.
- A remap pattern is matched with a compiled pattern and case-insensitive matching instead of
  `fnmatch.filter`, which normalizes every one of the game's hundred thousand paths first.
- The game's file list is read from `cache/gamepakcontents.txt` when the stamp beside it still
  describes the installed pak and game version, so the second spent parsing the archive's
  index is paid when Dota updates instead of on every run. The archive itself is opened only
  if a file has to be read through Python; the mods' assets come out of it through the helper.
- The timing report nests a phase's breakdown under the phase it actually ran in: the same
  name under two parents (`vpk dump` runs under both plugin hooks) showed the same summed
  children twice, which is how a 0.1s phase came to report a child worth 1067% of it.

## [3.3.7] - 2026-12-21

### Fixed

- The website no longer sends visitors to the repository's disabled Issues form; its support
  link now points to the maintainer profile, and the README explains that no in-repository
  bug-report form is available.
- README release/download/CI links now target this fork, and its logo/screenshots load from
  repository assets; upstream-only service and package badges were removed. The development
  guide now clones this repository and links to fork-specific setup guidance.

### Changed

- Patching is noticeably faster. A hidden game file is no longer written to disk as a copy of a
  blank one, read back by the packer and deleted again: the mods record what they hid and the pak
  carries those entries, which removes tens of thousands of tiny file writes from every run. The
  game's pak file list is parsed once instead of once per walk over it, the two files a remap
  decompiles are decompiled at the same time, a remap's target assets are unpacked by the native
  helper instead of one socket-sized read at a time in Python, and the self-check reads the built
  pak once instead of twice. The timing report a run writes to `logs/timings.log` also accounts
  for the parts it used to leave out (the build folders being deleted, the Steam launch options,
  the post-patch scripts and the game pak index), so a slow run points at what is slow.
- The per-phase breakdown from 3.3.4-3.3.6 is kept and still nests under its parent: the blacklist
  sub-phases now report rule handling and staging (there are no placeholder writes left to time),
  and the remap sub-phases report target matching, asset reads and decompiles.
- Replace inherited upstream contribution instructions with fork-specific setup, verification,
  and contributor-access guidance. `AGENTS.md` now contains agent workflow guidance separately.
- Trim the README to this fork's information and required source/license credit; remove the
  unrelated upstream donation, contributor-roll, sponsor, and dependency-table sections.

## [3.3.6] - 2026-12-21

### Changed

- Batch blacklist placeholder writes by output directory and pre-create each directory once,
  reducing repeated path checks while keeping file writes parallel in small groups.

## [3.3.5] - 2026-12-21

### Fixed

- Keep nested phase timings under their parent instead of promoting them to top-level totals,
  which had double-counted subphases and made measured time exceed wall-clock time.

### Changed

- Use `fnmatch.filter` to match wildcard remap targets while compiling and normalizing each
  pattern once for the full pak listing.

## [3.3.4] - 2026-12-21

### Added

- Add detailed timing breakdowns within blacklist and remap processing so patch runs can
  identify whether rule handling, file writes, asset reads, or Source2Viewer decompilation
  is the remaining bottleneck.

### Changed

- Reuse pre-encoded remap source references while checking target assets.

## [3.3.3] - 2026-12-21

### Changed

- The header of the app stops sending people somewhere else. Five buttons sat next to About
  and the config folder - the wiki of the project this line came from, its Discord, its
  Telegram, and its author's tip jar - so a reader of these builds clicked "GitHub" and
  landed in a repository that had not built what they were using, and "Support the original
  author" and paid someone they had never heard of. About, the config folder and this
  repository's releases remain; where to report a bug is in the About window, taken from
  the README, which is where credit and its links belong.
- The update window, when it has no updater to hand a download to, opens this
  repository's releases page instead of the site of the project it came from.

### Removed

- From the site: the Discord and Telegram of another community, its Codeberg mirror, its
  wiki, its GitHub Sponsors and Buy Me a Coffee, its Weblate and its SignPath badges, and
  the AUR package - `yay -S dota2-minify-bin` installs a build of the upstream line, not
  this one. `Report an Issue`, `Past Releases` and `GitHub` point at this repository. The
  D2PFX links stay: that plugin ships here.
- The mirror switcher has one mirror now - this repository - instead of a second entry in
  another author's account, and the deploy workflow no longer pushes the site into it.
- The wiki's own navigation bar and the sentence in its FAQ about the only valid place to
  download from now name this repository; the tutorial and front matter follow.
- Four icon assets (`discord.svg`, `telegram.png`, `wiki.ico`, `buymeacoffee.svg`) and two
  of the site's (`codeberg.png`, `telegram.png`), plus the CSS rules for the buttons they
  belonged to.

### Tests

- `tests/test_interface_links.py` makes the list of external links something a person
  decides: every address the interface or the site can open is on it, anything new fails the
  build until it is added on purpose, nothing points back at the project this one came from,
  and the site has exactly one mirror.

## [3.3.2] - 2026-12-20

### Changed

- The settings of a mod speak the interface's language. Fifty-three captions - "Remove
  hero portraits", "Stretch video width", "Top bar scale" - were English and only English,
  in an interface that ships Russian, Ukrainian, Spanish and Turkish. A mod now keeps its
  own translation in its manifest (`"text_ru"` beside `"text"`), the window picks the one
  that matches the interface, and English stays the fallback.

### Added

- Russian descriptions for `Custom Background Image` and `Custom Background Video`, which
  shipped in English only, and for the settings captions of every mod that has them.

### Fixed

- The mods page of the site listed the two mods the app hides (`#DevTools`,
  `#English Fix` - `"visual": false`) and hid `Random Tweaks`, which the app shows and
  which has had a manifest, notes and seventeen settings for a while. The filter is now the
  app's rule instead of a list someone edited by hand.
- A mod without a `preview.jpg` left a card with a hole in it. Twelve mods are in that
  position; the card now shows a tile with the mod's initial instead of nothing.

### Tests

- `tests/test_mod_content.py` guards the words rather than the code: every mod has a
  description in English and in Russian, a `lang:ru` block that contains Russian, every
  settings caption has a Russian label that is not a copy of the English one, the schema
  carries the translations through to the window, and the site and the app agree about
  which mods exist.

## [3.3.1] - 2026-12-19

### Fixed

- The update happens. It has never happened, and the first reason is one line: the
  handover script waited for the old window with `tasklist | find`, and a pipe in a process
  that has no console hangs. The app started that script detached, the script blocked on
  its first command, and everything behind it - the setup, the exit code, the window coming
  back - never ran. A cmd process that starts and does nothing is exactly what that looks
  like from outside. The wait loop writes `tasklist` to a file in `%TEMP%` and searches the
  file, and the script is started with a console of its own that nobody can see instead of
  with none at all.
- The exit code the setup returned was never written down. The line read
  `echo exit=%result%>"...result"`, and a digit right before `>` is not text to `cmd`: it is
  a redirect of handle 0, 1, 2 - here handle 0 or 5. The file was created empty every time
  and the code went to a console that no longer existed, so a setup that failed and a setup
  that never ran were indistinguishable. The redirect comes first now.
- A setup that meets a file it cannot replace stops without asking when it is run silently,
  and does not retry. The files it trips over here are ours - a second copy of the app, a
  Source2Viewer a patch left behind - so the handover passes `/FORCECLOSEAPPLICATIONS`, and
  `/DIR`, so the setup installs over the copy that is running rather than over whatever the
  registry remembers. It also waits three seconds after `Minify.exe` disappears: a process
  that has exited has not released its files at the instant the setup looks at them.
- The setup is started with `call`, so a setup that is not an executable - a wrapper, or the
  batch file the tests use in its place - returns here instead of taking the rest of the
  script with it.

### Added

- When the update does not take, the window says so instead of quietly reappearing on the
  old version: what the setup returned, the end of the setup's own log, which names the
  actual reason ("Unable to close applications", "Access is denied"), and a button that runs
  the same setup again with `/SILENT` instead of `/VERYSILENT`, where the dialog the setup
  wants to show can be shown. The download is kept for that retry. A setup that never ran
  and a download a temp cleaner removed are told apart from a setup that failed.

### Tests

- The handover runs for real, on Windows in CI: a batch file waiting for a real process
  named `Minify.exe`, a stand-in installer that records that it ran, a failing one whose
  exit code has to survive the trip into the result file, a missing one, the visible retry,
  and the window coming back in every case. Compiling the setup and checking the strings it
  is built from is what passed while the update did nothing.

## [3.3.0] - 2026-12-20

### Changed

- The mods stage reports where its time goes: `mods` now has children for the scripts a mod
  runs, its file copies, xml, blacklist, styling, replacer and remap. "mods: 15.5s" said
  nothing about which of those to look at.

### Performance

- Blanking files is the most repeated work of a patch run, and it was paying for it twice.
  A directory rule names every file under it and the shipped mods carry over a hundred such
  rules, so the same file was blanked by more than one mod; the copy now happens once per
  run, the blank file is read once per extension instead of once per copy, and the copies
  no longer cost a future, a lock and a round trip through the GIL each: they are handed to
  the pool in chunks. 31,800 blank files: 6.6s before, 2.0s after.
- A remap rule decompiles one file per match, and those ran one after another: a mod whose
  pattern matched nine models waited nine Source2Viewer startups in a row inside the mods
  stage. They run four at a time now - four, because each one is a whole program. 100 files
  of 0.3s: 30s before, 8.2s after. Reading the game pak stays on the calling thread, since
  its handle is shared with the rest of the run.
- A directory rule over files we ship no blank for writes one warning per extension instead
  of one per file.

## [3.2.3] - 2026-12-20

### Fixed

- The time under the step that is running counts up now. It sat on 0.0s for the whole stage
  and jumped to the real number when the step ended: the component kept a clock, but the
  template called a formatter that read that clock inside itself, and Svelte redraws an
  expression only when a variable the expression mentions changes - the ticking value was
  named nowhere. The template passes it in, so a fifteen-second stage is timed while it
  runs, and the finished number still comes from the run itself.

## [3.2.2] - 2026-12-20

### Fixed

- The setup no longer dies at startup on a machine that already has Minify. The update page
  expanded its text with `ExpandConstant`, which re-parses whatever it is given - the
  installed version comes from the registry, so it became part of the expression and a
  brace in it ended Setup with "Internal error: Unclosed constant" before it wrote a single
  file. The page is now built with `CustomMessage`/`FmtMessage`, which only substitute the
  numbers.
- Anything else that goes wrong while building the page is caught and logged instead of
  ending the run: without the page the setup does exactly what it did before the page
  existed, which is update in place. This is the failure a silent update cannot show -
  `/SUPPRESSMSGBOXES` turns the dialog into a setup that starts, does nothing and exits.
- CI runs the setup instead of only compiling it: a silent first install, then a silent
  update over it (the pass that builds the update page), with the setup's own log turned
  into annotations.

## [3.2.1] - 2026-12-20

### Fixed

- Updating from the app no longer leaves the old version running. The setup used to be
  started while Minify was still closing, then given 1.5 seconds and left to whatever it
  decided; when it could not have the files it exited without a window, and nothing said
  so. A small batch file now waits until no `Minify.exe` is running, installs silently,
  writes the setup's exit code and log to `logs/`, and starts the app again - the new one
  on success, the old one when the install failed. The setup's own `[Run]` entry no longer
  starts a second copy in silent mode.
- A start that follows an update which did not take reports it once, in the terminal, with
  the setup's exit code and the name of its log.

### Changed

- The update button says what it does now: **Update & Restart**.

## [3.2.0] - 2026-12-20

### Added

- Running the setup by hand on a machine that already has Minify now starts with a choice
  instead of pretending to be a first install: the page names the installed version and
  offers **update** (replace the program files, keep mods, settings and downloaded tools),
  **reinstall** (remove the program files first, then install again — the way out of
  leftovers from an older build) or **uninstall** (hand over to the uninstaller and close).
  A first install, and the app's own silent update, look exactly as before.
- The installer speaks Russian as well as English and follows the Windows display language.

## [3.1.0] - 2026-12-20

### Added

- The patch run shows where it is: a row of steps above the terminal (preparing, mods,
  decompiling, compiling, packing, checking the pak) with the current one highlighted, how
  long each took and which ones this run skipped. Stopped steps stay visible after the run
  instead of leaving a spinner behind, in the installed languages.

## [3.0.0] - 2026-12-20

The first release of this line. Everything below sits on top of upstream Minify 2.0.2 and
is published from this repository only.

### Added

- Patch run can be stopped: the pipeline checks between steps, kills the running helper and
  leaves the game files untouched. Cancelling twice in a row is safe.
- The built pak is checked before the game sees it: every staged file has to be present with
  the size the archive promises, no temporary leftovers, and the pak has to carry its Minify
  markers. A broken archive is removed and the run stops; an archive that cannot be inspected
  is reported and kept.
- Rust helper (`rust/minify-vpk`) for VPK extraction and packing, with the Python
  implementation as an automatic fallback. CI cross-checks both against each other.
- Stage timings for the whole patch pipeline (`logs/timings.log`): dependencies, mods,
  decompilation, resource compilation, packing, plugin hooks, self-check — plus the part of
  the run that was *not* measured, so the report adds up to the wall clock.
- Blacklist lookups over the base pak are cached per Dota version
  (`cache/pak_lookups.json`): one shipped mod alone carries 134 directory rules, each of
  which used to spawn its own `ripgrep`.
- Translations for Russian, Ukrainian, Spanish and Turkish are complete, and a test fails if
  any locale drifts away from the English key set.
- A warning when a mod would conflict with another enabled mod, before patching starts.
- An explicit message when a patch could not be applied, instead of a silent no-op.

### Changed

- Updating and uninstalling keep `mods/`, `config/` and downloaded tools. Uninstall honours
  the "keep my data" answer.
- Updates download from this repository, verify the SHA-256 GitHub reports for the asset and
  install in place.
- The web interface uses a single set of design tokens (`app.css`), lucide icons only and a
  test that guards the invariants.
- Config, state and download writes go through an atomic replace, so a crash cannot leave a
  half-written file behind.

### Fixed

- A module import could open the "where is Steam?" dialog and block forever — it broke
  headless use and stalled the frozen build in PyInstaller's dependency scan.
- Reading a large pak no longer opens one file handle per entry, which ran Windows out of
  descriptors.
- Version comparison understood `2.0.2-patched.10` as older than `2.0.2-patched.9`.
- The Windows release build is split into time-boxed stages, so a stall fails in minutes and
  names the stage instead of occupying a runner for an hour.
- A tag that disagrees with `VERSION`/`BUILD_TAG` in `Minify/core/base.py` is rejected before
  anything is built.
