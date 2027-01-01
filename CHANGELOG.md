# Changelog

All notable changes to the reusable workflows in this repository are
documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and releases follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
as described in [docs/VERSIONING.md](docs/VERSIONING.md).

A change that breaks callers pinned to the current major goes under a
`### Breaking` heading in **Unreleased**, and the next release must then be a
major bump. Breaking means: a workflow or input removed, an input's type
changed, an input or secret made required, an output removed, or a job
needing a permission it did not need before. The self-CI
(`check_contract.py`) fails a pull request that makes such a change without
that heading.

## [Unreleased]

## [1.39.1] - 2026-12-31

### Fixed

- `ru-build` with the native ESP-IDF install failed for a release tag such as v5.5.7 ("moved during the job"): it compared
  the id of the tag object with the commit of the clone. It now resolves the tag to its commit. Callers with espidf-tools
  1.1.0 need this, because these tools give `idf_ref: v5.5.7`.

## [1.39.0] - 2026-12-31

### Added

- `ru-vulnerabilities`: asks OSV about every third-party submodule and every `vendor.lock` entry a repository pins, and
  the Mbed TLS project's own list for Mbed TLS, and keeps one issue with the known advisories. For the weekly schedule
  the trigger policy already allows; see `docs/ru-vulnerabilities.md`.

### Fixed

- The documentation site of this repository gets a page for each release again; `latest` had stayed at 1.16. `release.yml`
  starts `ci-docs-publish.yml` on the tag it made, because a tag pushed with `GITHUB_TOKEN` starts no workflow. For this
  the trigger policy has one more narrow exception (`docs/triggers.md`), which holds only in this repository and which
  `check_triggers.py` enforces. Nothing changes for callers: their documentation workflow still may not have
  `workflow_dispatch`.

## [1.38.0] - 2026-12-31

### Changed

- `dco` and `ru-repo-checks`: only the genuine commits of the bots named in `tools/trusted_bots/bots.json` (Dependabot)
  need no sign-off, on the pull requests that bot opens: committed and signed by GitHub. Before, any commit that GitHub
  showed with a bot author was skipped, and anyone can put a bot's email on a commit. Commits of other bots
  (`github-actions` among them) now need a sign-off until they are added to the list.
- `ru-release-firmware`: a release fails when the requirements traceability of the tagged commit has a finding, or when
  a repository with `docs/requirements.yml` attaches no matrix. Requirements not yet approved are warned about and listed
  in the release notes.
- `ru-traceability`: `enforce` defaults to `false`, so a finding warns and does not block a merge.

## [1.37.4] - 2026-12-31

### Changed

- `ru-cmake-matrix`: the default container of esp-idf entries (`esp_idf_image`) is ESP-IDF v5.5.7, pinned by digest (was
  v5.5.6). It has Mbed TLS 3.6.8, which fixes 19 security advisories of 3.6.7, and the compiler GCC 14.4.0 (was
  14.2.0), so size and stack budgets of a caller can move. A caller that sets `esp_idf_image` sees no change.
- The site template `templates/mkdocs-site` starts new sites with `brand: 2`, and its figures are drawn with it. Sites that
  exist are not touched.

## [1.37.3] - 2026-12-31

### Fixed

- `ru-mkdocs-publish`: a versioned site is published as it was built and checked. The publish job built it a second
  time from the repository, without `check_commands`, so content those commands generate never reached the site, and the
  link check had looked at another build. The job now commits the site of the `build` job (`kokeb-docs
  publish-version`).
- Documentation theme, brand 2: the subset of IBM Plex is named KB Sans and KB Mono (`kb-*.woff2`). The font licence
  reserves the name Plex for unmodified files. The look is the same.

## [1.37.2] - 2026-12-31

### Fixed

- `ru-mkdocs-publish`: a release candidate no longer keeps the `latest` alias of a site. While no full release is
  published, `latest` is the development version, and it takes the alias back at the next build of the default branch.
  A full release takes the alias unless a newer full release is published, so building an older release again no longer
  moves it back. The rule is `kokeb-docs latest`, with tests.
- Documentation theme, brand 2: inline code in the dark banner of a start page is no longer a white box in light mode.

## [1.37.1] - 2026-12-31

### Fixed

- Documentation theme: a wide table no longer hides its last columns without a sign. Cells are tighter, long heads and
  code of several words wrap, and the table is as wide as the text column, so most tables fit on a desktop. A table that
  still scrolls sideways fades out on the side with more columns. A site shows this after its next build.
- `kokeb-docs` writes its files with LF line ends on Windows too.

### Changed

- This repository's own site uses brand 2 of the theme.

## [1.37.0] - 2026-12-31

### Added

- Documentation theme: a site can choose brand 2 (black, gold, ivory, IBM Plex) with `kokeb: {brand: 2}`. It covers the
  pages, figkit figures, the Doxygen pages and the root 404 page. The default stays brand 1: without the setting a site
  is built as before.

## [1.36.0] - 2026-12-30

### Added

- `traceability.py`: a requirement may say how hardware can show it (`hardware: bench`, `target` or `'none: <why>'`), and
  `results --bench LOG` fills the hardware column from the serial log of a bench run of the same commit (TRACE-014,
  TRACE-015). Without either, the generated pages are unchanged.

## [1.35.0] - 2026-12-30

### Added

- `ru-traceability`: the requirements of a component (`docs/requirements.yml`, handbook `docs/evidence.md`) traced to
  its code and host tests by comment tags, rules TRACE-001 to TRACE-013. It generates `docs/verification.md` and the
  promises of `docs/contract.md`, reads every linked test's result from the CTest JUnit files of the same run, and keeps
  the matrix as an artifact. The hardware column always says "not run".
- `ru-release-firmware`: `evidence_artifacts` attaches named verification reports of the tagged commit's CI run to the
  release, one zip each, listed in `SHA256SUMS` and the SBOM. A named report that is missing fails the release.
- `ru-mutation`: input `first_tests` (default empty: no change). A mutant builds and runs the test program of its own
  part first, and everything only when that program does not kill it.

### Changed

- `ru-build` and `ru-cmake-matrix`: a pull request restores the compiler cache but no longer saves one. The default
  branch's runs save it, so copies per pull request no longer push a repository over its 10 GB cache limit.
- `ru-mkdocs-publish`: a run of the default branch does not publish when the site already holds a newer commit, so a
  repository may let its main runs run side by side.
- `ru-host-quality`: the fuzz targets run in parallel, one per runner core, each for the same number of seconds as
  before and with its own log. Two targets with the same file name are now refused.
- `ru-host-quality`: apt runs only for a tool the runner image does not have, so an image that has them no longer
  waits on the Ubuntu mirrors.
- `ru-mutation`: the shards are balanced. Mutants are dealt out in source order instead of by a hash of their id, so
  every shard gets its share of the files that are slow to rebuild. Every mutant still runs, once.
- `ru-misra`: clang-tidy is given each source file once. A file the build compiles several times was analysed once
  per compile command for every compile command (k times k). The same commands are analysed and the findings are
  unchanged; the clang-tidy step is up to 6 times shorter.
- `ru-misra`: validated clang-tidy configurations that can share a call now do (30 configurations in 8 calls per
  file). The validation suite runs the same grouped calls and fails when a check reports anything different from what
  it reports alone, so this is a re-validation of the tool. A clang-tidy process killed by a signal now fails the scan.

### Fixed

- `ru-mutation`: a mutant that timed out could leave its test processes running, taking a core from every mutant after
  it. Each build and test command now runs in its own process group, which is killed when the command ends or times
  out. Verdicts do not change.

## [1.34.0] - 2026-12-29

### Fixed

- `ru-misra` with `cross: false` failed with "the host scan produced no results": a lone artifact is unpacked without
  its own folder. Each configuration is now downloaded into its own folder.
- `ru-host-quality`: a decimal `min_condition` (for example `96.1`) was silently not enforced, and a limit the checks
  could not read (`85%`, `15.5`) passed. Decimal coverage floors are now enforced, and any other unreadable limit
  fails the job.

### Added

- Documentation theme: the learning components ship with the theme and load on every page (`assets/kokeb/kb-learn.css`
  and `kb-learn.js`): a step-through tour with a linked layer stack, a filterable explorer, and a search for tables and
  glossaries. Each one adds controls to content that already reads in full without the script. Documented in the
  style guide under "Learning components" in `docs/DOCS-STYLE-GUIDE.md`.
- Every sequence figure (`seq` model) gets a closed "Step through this figure" under it: the participants as a layer
  stack and the model's steps one at a time, read from the same model as the drawing.

## [1.33.0] - 2026-12-13

### Changed

- `dco` and `ru-repo-checks`: the sign-off is now asked only of outside contributors. A pull request author whose
  GitHub association is `OWNER` or `MEMBER` needs no `Signed-off-by` on their own commits; commits by anyone else in
  that pull request, and every commit of an outside contributor or outside collaborator, are checked as before.
  New inputs `exempt_associations` (default `OWNER,MEMBER`) and `exempt_logins` (default `N3b3x`, the maintainer,
  because GitHub reports a member whose membership is private as `CONTRIBUTOR`), named `dco_exempt_associations`
  and `dco_exempt_logins` in `ru-repo-checks`. Setting both to `""` restores the old rule that everyone signs off.

## [1.32.0] - 2026-12-12

### Added

- `ru-handbook-check`: new kinds `software`, `robot` and `assets` (KB-REPO-028 to 031, ADR-0028, proposed; 031 checks that CAD and model files over 1 MiB are Git LFS objects): root folders `src/`, `tests/`, `docs/`,
  `examples/`, `tools/`, `packaging/`, `_config/`; known manifest files allowed; `src/` required. Draft, waits for the handbook ADR.
- `ru-handbook-check`: the layout check now covers `kind: hal` (KB-REPO-010) and `kind: firmware`, a product
  (KB-REPO-011), as ADR-0026 defines them. A HAL has `firmware/{CMakeLists.txt, api/, lib/, boards/}` and the
  submodule `firmware/kb-core`; a product has `firmware/{CMakeLists.txt, app/, images/, variants/}` and the HAL
  as a submodule `firmware/<hal-repo>/`, no `kb-core` of its own and no `deps/`. Neither root may hold the old
  top-level source folders. A HAL whose `firmware/` holds only `boards/` passes with a warning. Both rules are
  still `proposed`: findings are warnings until 2027-03-01. Drivers, libraries and templates are unchanged.

## [1.31.0] - 2026-12-10

### Added

- `ru-mutation`, `ru-cmake-matrix`, `ru-misra`, `ru-cross-build`: input `submodule_paths` (default empty: no change).
  After the checkout, each listed submodule path (space-separated, as in `.gitmodules`) is initialised with
  `git submodule update --init --depth 1`, so a job can take one submodule (for example `third_party/canopennode`)
  with `submodules: "false"` instead of all of them. It adds to `submodules` where a workflow has that input
  (`ru-misra` and `ru-cross-build` have not). The value reaches the script only through an environment variable; each
  word must match `^[A-Za-z0-9._/-]+$`, be relative and contain no `..`, and every word is checked before any is
  used, and must equal a path listed in `.gitmodules` exactly. The update runs with `protocol.allow=never` and
  `protocol.https.allow=always`, so only https submodules can be fetched, and without credentials (the checkout
  keeps none), so the listed submodules must be readable anonymously. A blank value counts as empty.
  `tools/submodule_paths/test_submodule_paths.py` (in the self-CI) checks that the four copies of the step
  agree and runs it against scratch repositories (a good path, `..`, absolute paths, shell metacharacters, globs).

## [1.30.1] - 2026-12-06

### Fixed

- `ru-mutation`, `ru-cpp-lint`: `fetch-depth: ${{ inputs.x && 0 || 1 }}` was always 1, because 0 is falsy in an
  expression, so a changed-only run could not diff against the base (`git diff <base>...HEAD failed: Invalid
  symmetric difference expression`). The value is now the string `'0'`. The self-CI fails an expression with a
  falsy value after `&&` (`check_falsy_ternary.py`).

## [1.30.0] - 2026-12-05

### Added

- **`ru-mutation`: changed code only.** New optional inputs `changed_only` (default `false`), `base_ref` and
  `changed_scope` (`lines` or `files`) keep only the mutants in the lines a pull request adds or modifies
  (`mutate.py list --changed-since REF`), score that subset, and print the counts. The shard count follows the
  subset (one per 40 mutants, at most `shards`) and no shard runs when it is empty. Defaults change nothing.

## [1.29.0] - 2026-12-02

### Added

- **Theme: `extra.kokeb.repo_facts`**, off by default; see Changed.

### Changed

- **Docs theme, no console errors**: Material's repository link no longer fetches the latest release, stars and forks
  from `api.github.com` (a repository with only a pre-release answered `releases/latest` with 404 on every page); set
  `extra.kokeb.repo_facts: true` to get them back. The older-version banner script resolves its scope against the page
  address (Material's `new URL(".")` threw `Invalid URL` on every page of a versioned site). The built-in `search`
  plugin no longer adds `search/main.js`, which threw `base_url is not defined`.
- **Self-test of the docs platform** (`ci-docs-publish.yml`) passes `cache: false`, so it also exercises the cache-free
  mode the scheduled vulnerability scan uses.

### Fixed

- **Docs theme accessibility**: a table wider than the column scrolls in a wrapper that is now a focusable region
  (`tabindex="0"`, `role="region"`, `aria-label` from the heading above the table), the fix for axe
  `scrollable-region-focusable`; it shows a focus ring for keyboard focus.
- **Docs theme layout**: the Latin Inter face is preloaded, which should shorten the window of the text reflowing
  when the font arrives, and the version chip is smaller on a phone so the site name is not cut to its first
  letter.

## [1.28.0] - 2026-12-02

### Added

- **Trigger policy: the weekly vulnerability scan** (`docs/triggers.md`, `check_triggers.py`). A file named exactly
  `weekly-vulnerabilities.yml` may use `schedule` and `workflow_dispatch`, and only while it is nothing but a call of
  `ci-vulnerabilities.yml` (the local file, or one pinned by a 40-hex SHA): top-level `permissions: {}`, the called job
  exactly `contents: write` and `issues: write`, no steps, no secrets, no `ref:` input. The reusable
  `ci-vulnerabilities.yml`, when present, fails the check on a cache step or `cache:` input, a checkout `ref`, a secret,
  an action not pinned by SHA, a job with `contents: write` that has no default-branch guard, or a call of `ci-docs.yml`
  that refreshes the vulnerability data without `cache: false`. The floor-compiler exception is unchanged and keeps
  `contents: read`; any other scheduled workflow still fails.
- **`ru-mkdocs-publish` input `cache`** (boolean, default `true`). `false` turns off every cache of the workflow (pip,
  the lychee binary, the Lighthouse and screenshot tools), for a scheduled run that must not write the Actions cache;
  the weekly vulnerability scan policy requires it where the scan republishes the site.

## [1.27.2] - 2026-11-28

### Fixed

- **`ru-floor-compilers`**: the test step ran `ctest --test-dir`, which the CMake 3.18 of the GCC 10 and Clang 13 floor
  images does not know, so a floor job could build and run no test. It now runs `cd build-floor && ctest
  --no-tests=error --output-on-failure`, and fails when the project registers no test.
- **`ru-mkdocs-publish`**: a push to a branch other than the default branch (a `release/*` or feature branch) with
  `deploy: true` failed the `Publish` job with "publishes only from main or a vX.Y[.Z] tag". The job is now skipped
  on such refs, and a `Publish (skipped)` job says why. Pull requests, `main` and `v*` tags behave as before.

## [1.27.1] - 2026-11-21

### Fixed

- **Docs theme accessibility**: the header search dialog (`<div class="md-search" role="dialog">`) now has an accessible
  name (`aria-label="Search"`, from a `partials/search.html` override of Material 9.8.0), which clears axe
  `aria-dialog-name` and the Lighthouse accessibility drop from 1.00 to 0.96. The version selector button's name now
  contains its visible text (`latest, Select version`), which clears axe `label-content-name-mismatch`.
- **Handbook check**: a library repository (kb-core) declares its language in `kb.yml`; the C++ standard that
  KB-CPP-001 checks the CMake target against is read from `kb.yml` `language.standard` when there is no `driver.yml`
  (`driver.yml` wins when both exist). Before, a library without `driver.yml` was held to C++20.
- **figkit `layered`**: cards of one rank whose heights (or widths, left to right) differ by an odd number of pixels
  were split into two ranks, because the rank key was the rounded centre. Centres are now compared with a 1.5 px
  tolerance. No layout lock changed.

## [1.27.0] - 2026-11-21

### Added

- **figkit `timing`**: bus waveforms and protocol transactions from a model file `docs/model/<id>.timing.yml`: SPI
  (with `mode: {cpol, cpha}`, checked against the clock's idle level), I2C, UART, RS-485, CAN, single-wire timing and
  register or frame transactions. A WaveDrom-like `wave` string per signal (`0 1 l h p n z x = . |`), brackets over
  slots (`groups`), intervals under a lane (`marks`) that each name a cited value, and a values table (symbol, min,
  typ, max, unit, datasheet section and page) drawn under the waveform and written as the table twin.
- **figkit `topology`**: several devices on one host, as a daisy chain (`style: chain`: data passes through each
  device, the last one may return to the host) or a shared bus (`style: bus`: I2C addresses, RS-485 and CAN nodes,
  a half-duplex line), with shared lines as rails, terminators (`ends`), pull-ups (`pullups`), a node that stands for
  the devices left out (`{more: true}`), the lines the host joins (`host_shared`) and the cited limits (`facts`). Drawn as a vertical stack so it reads on a
  phone.
- **Every number cites the datasheet** in both kinds: a param, an address, a terminator or a fact without a `ref`, a
  group label, note or detail that holds a number without one, an unknown ref, a `doc` that is not in
  `docs/datasheets.yml`, and a section still marked `TODO` fail the build. A name a model does not define under
  `refs` is taken from the repository's `docs/hardware.yml`.
- **The `phone` profile**: figures about 640 px wide whose smallest text is checked to be at least 7.8 px on a 360 px
  screen; `timing` and `topology` use it by default.
- `kokeb-docs figkit new --kind timing|topology` scaffolds both kinds.

### Changed

- The chip-first rollout items listed against figkit are covered by the releases since 1.20 (parts between the MCU
  and the chip, a hook list on one wire, a supply that reaches no chip pin, frames up to 128 bits, long names wrapped
  or ellipsised, "Inside the part", `applications_ref`, the protocol capability legend); this release adds no change
  to them, and the existing figures stay byte for byte as they were.

## [1.26.0] - 2026-11-20

### Changed

- **Mermaid is gone from the docs platform.** Every repository of the organisation now draws its diagrams with figkit
  (committed light and dark SVG that read on a phone), so the theme no longer loads Mermaid on demand, no longer
  registers the `mermaid` fence and ships no Mermaid styles; a stray fence renders as a plain code block.
  `kokeb-docs check` now bans Mermaid by default (a fence in any Markdown file, README files included, or a `.mmd`
  file is an error); a site that must keep one sets `extra: {no_mermaid: false}`. ADR 0001 and the style guide say so.
- The architecture diagram in `README.md` is a figkit matrix (`docs/model/workflow-use.matrix.yml`) instead of a Mermaid
  fence. No workflow changes.

## [1.25.1] - 2026-11-20

### Changed

- `figkit`: a figure whose SVG passes 52 KB merges adjacent paths of the same style into one path of several sub-paths.
  A chip application schematic has hundreds of single-segment wires and reached 64 to 68 KB, over the 60 KB budget that
  `kokeb-docs check` now enforces for sites with `no_mermaid`; it drops to about 40 KB and looks the same. Smaller
  figures are byte for byte as before, so no committed figure goes stale.

## [1.25.0] - 2026-11-20

### Added

- `kokeb-docs`: a site that sets `extra: {no_mermaid: true}` in its configuration fails `kokeb-docs check` on any
  `mermaid` fence (README files included) and any `.mmd` file; `kokeb-docs figures --lint --ban-mermaid` now covers the
  same. Mermaid does not render on phones and in mobile apps, so figures are figkit SVGs. Without the setting nothing
  changes (published-page fences are still a warning).
- `kokeb-docs figures`: Markdown under a `scaffold` folder (text a generator pastes into pages of another repository)
  keeps its empty figure markers instead of being filled with this repository's figure; the Mermaid ban still scans it.

## [1.24.0] - 2026-11-19

### Changed

- **`ru-repo-checks` also checks the trigger policy.** The handbook step group runs `check_triggers.py` over the caller's
  `.github/workflows/*.yml`, so a repository fails on any workflow started by `workflow_dispatch`, `schedule`,
  `workflow_run` or `pull_request_target`, except the narrow `weekly-floor-compilers.yml` caller. It is part of
  `run_handbook`; a caller that has such a workflow today and calls `ru-repo-checks` will fail until it is removed.

## [1.23.0] - 2026-11-19

### Changed

- **KB-CPP-001 reads the declared standard.** The `forbidden-patterns/cmake-cxx-standard` check of `ru-handbook-check`
  required `cxx_std_20` or `CMAKE_CXX_STANDARD 20` in the library's CMake files whatever the repository declared. It
  now requires the standard of `language.standard` in `driver.yml` (17, 20 or 23) and names it in the finding. A
  repository without the block, or with a malformed value, is held to C++20 as before, so no current caller changes
  result.

### Added

- **`ru-floor-compilers.yml`.** Builds and tests a CMake project with the oldest compilers it promises (the
  `compilers` of `driver.yml`: GCC 10 and Clang 13 for C++20), each in a container pinned by digest, and fails when
  the image is not the declared floor. A new reusable workflow with optional inputs only, so existing callers are
  unaffected. Self-tested on `tests/fixtures/floor`. It is the one workflow that may run on `schedule`:
  `docs/triggers.md` gets a narrow exception (a caller named `weekly-floor-compilers.yml` that only calls it, no cache
  or restore step, no checkout ref, nothing sensitive, actions pinned by SHA) and `check_triggers.py` enforces it and
  still fails any other scheduled workflow. Guide: `docs/ru-floor-compilers.md`.
- **Driver safety class.** `driver.schema.json` accepts `safety: {class: passive | sensing | actuating}` (what the
  chip path can do to the physical world: nothing a safety decision rests on, a measurement one may rest on, or
  moving, energising or switching something) and `hardware: {level: H0 | H1 | H2}`. Both are optional, so a pinned
  driver without them still passes.
- **Language standards registry and checker.** `tools/standards/standards.yml` lists the C++ profiles the organisation
  accepts (`KB-CPP20` current, `KB-CPP23` preview, `KB-CPP17` retired) with status, MISRA editions, CMake feature,
  flag and compiler floors. `tools/standards/check_standards.py` reads a driver's new `language:` block in
  `driver.yml` and fails when the profile is unknown or retired, the standard or a compiler floor does not belong to
  the profile, or the CMake files, clang-format, `__cplusplus` assertions, `-std` flags, workflow standards and README
  badge and text name another standard (codes LANG-001 to LANG-031). `--base-ref` adds LANG-040: raising the minimum standard or dropping a tested one needs a
  `### Breaking` entry in the driver's changelog. A driver without the block still passes with a
  note. Guide: `docs/language-standards.md`. Not a reusable workflow yet, so callers see no change and no release is cut.

## [1.22.0] - 2026-11-14

### Added

- **figkit figure kinds.** The theme package draws seven kinds of figure from a model file
  `docs/model/<id>.<kind>.yml`, with no figure module: `state` (states, orthogonal transitions with labels, loops on
  the side of a card for self transitions, initial and final states), `graph` (layered graph with optional transitive
  reduction), `seq` (sequence), `timeline` (swim lanes, spans, events, deadlines), `matrix` (status matrix and heat map,
  every cell carries text and a drawn mark, plus a table twin `<id>.table.html`), `bytes` (record layout and ring) and
  `pipeline` (columns of stages). A model is checked against its kind's schema and every error is listed at once. See
  `docs/figkit.md` and `docs/adr/0001-figure-toolchain.md`.
- **Layout locks.** The `state` and `graph` kinds take node positions from Graphviz `dot`, run only by the new
  `kokeb-docs figkit layout` command, and commit them as `docs/diagrams/<id>.layout.json`. `kokeb-docs figures` reads
  the lock and never runs Graphviz, so figure bytes do not depend on the Graphviz version (macOS and Linux agree);
  a missing or stale lock fails with the command to run. `figkit layout --check` reports, without failing, where the
  installed `dot` would change a lock.
- **Adaptive light and dark SVG.** A model figure also writes `<id>.adaptive.svg`, one file that follows the page theme
  (`data-theme`, Material's colour scheme, the reader's preference), uses system colours in forced-colors mode and has
  no script and no `style=` attribute; `kokeb-docs figkit css` writes the shared sheet for inline use under a strict
  content security policy.
- **Embedded font subset.** A model with `font: embed` carries a subset of Inter (at most 25 KB, SIL Open Font
  License 1.1 notice in the file) in its standalone SVGs. `kokeb-docs figkit font` makes it (extra
  `kokeb-mkdocs-theme[fonts]`: fonttools and brotli) and commits it as a lock, so rendering needs neither.
- **Palette 2.** `Fig(..., palette=2)` fixes the non-text tokens that failed WCAG 2.x 1.4.11 (`line` was 1.54:1,
  `stone.strong` 2.17:1, now 3:1 or more in both themes) and adds the `ok`, `warn`, `fail`, `na`, `planned` status
  tones and the `h0` to `h4` heat ramp. Model figures use palette 2; every other figure keeps palette 1 and its bytes.
- **Lints.** `kokeb-docs figures --lint` reports SVG defects (viewBox, role, title and description, script, event
  handler, `style=`, external reference, id prefix, size), alt text and long description rules, shape contrast and A4
  print fit (smallest text at least 7 pt), and Mermaid fences in published pages (`--ban-mermaid` makes them errors).
  Palette 2 figures fail the build on these; older figures see them as warnings.
- `kokeb-docs figkit new --kind K --id ID [--page PAGE]` scaffolds a model and its embed marker.
- ADR 0001 (`docs/adr/0001-figure-toolchain.md`): toolchain, directory contract, Mermaid policy (not on published
  pages; allowed in README files and pull requests), budgets.

### Changed

- The style guide sends sequences and state machines to figkit models instead of Mermaid fences on published pages.
- `kokeb-mkdocs-theme` 1.1.0. The output of every existing figure is unchanged, byte for byte.

## [1.21.0] - 2026-11-14

### Added

- `ru-cpp-lint`: input `timeout_minutes` (default 20). `ru-misra`: input `scan_timeout_minutes` (default 60). Large
  header-only drivers whose test suite instantiates every template need more time than the defaults.
- `ru-pin-hygiene`: input `ignore_paths` (space-separated globs). Submodules under those paths are SOUP, not
  driver pins, so they need no lock entry (PIN-001); their URL and branch rules still apply.
- `ru-build`: input `idf_scope` (default `auto`). A tag push, schedule, `workflow_dispatch`, `release` or
  `repository_dispatch` builds every version the app lists (except `ci: none` ones); every other event, pull
  requests and branch pushes included, builds one ESP-IDF version per app (the `ci: pr` version of espidf-tools'
  `idf_versions.yml`). Tools without `generate_matrix.py --ci-scope` build every version, as before, with a warning. The run
  summary lists the versions and apps of the run.
- `ru-build`: the native install clones the matrix entry's `idf_ref` when the tools give one (a tag listed under
  its release branch), else `idf_version` as before. The docker install still pulls the image of
  `idf_version_docker` (the release branch).

## [1.20.0] - 2026-11-14

### Added

- **Docs theme: the chip-first home page.** `kokeb-docs readme --site --check|--migrate` keeps `docs/index.md` in
  the README's order under the site's hero: chip summary and hero figure, What it does, Where it is used, Inside the
  chip, Pins and wiring (every wiring figure and the chip card), an optional Quick start, Driver coverage, then the
  rest of the home page. `--migrate` rewrites a template home page (the paragraph under the hero moves under Driver
  coverage, the chip card under Pins and wiring, a summary inside the hero under it). `kokeb-docs check` runs the
  site check once the page has a `chip-summary` region. The style guide describes the new home page.
- **Docs theme: parts between the MCU and the chip in the wiring figure.** A buffer, a transceiver, a level shifter
  or a load switch (an `ic` part with an MCU wire on one side and a chip pin on the other, directly or through one
  series part, or a chip supply pin for a load switch) is drawn as its own box with its wires in and out. A circuit
  in which no MCU signal reaches the chip gets no wiring figure, and `kokeb-docs figures` says so.
- **Docs theme: `docs/hardware.yml` keys.** A net `hook` may be a list (both hooks of a shared half-duplex wire) and
  may sit on an MCU net into a part; `overview.applications_ref` cites the applications list apart from `ref`, and
  `overview.applications_inferred` gives the "Uses inferred" footer; `overview.inside` picks the "Inside the ..."
  word, now also `part`; a capability register may be `{name, header}` (the datasheet's mnemonic, checked by its
  header constant); `driver.kind: protocol` words the capability legend and coverage table for a protocol driver
  and makes each supported capability name its host test (`tests`, checked to exist); frames up to 128 bits (the
  72-bit TMCL datagram), and `bit_order: lsb-first` for a UART datagram numbered from bit 0, the first bit sent.

### Fixed

- **Docs theme: `kokeb-docs readme --migrate`** finds a quick start under another heading ("In 30 seconds") by its
  wiring step or its snippet, and keeps a section it does not know in its place after Documentation instead of
  after License.
- **Docs theme: the wiring figure** names what a supply that reaches no chip pin feeds instead of an empty entry
  ("VBAT_SW: ·"), and shows every hook of a wire on its own line.
- **Docs theme: the wiring figure** names every pin of a part between the MCU and the chip that a wire reaches
  (`DE, RE` for a transceiver's tied enables), not only the first.
- **Docs theme: the capability map of a protocol driver** is titled "What the driver does": its cards are the
  protocol's functions, not one chip's.
- **Docs theme: the circuit figure** leaves room between a right-hand pin tied to ground and the pin under it tied
  to a supply, so the ground symbol and the supply's name no longer meet.
- **Docs theme: long names in the chip figures** (package strings, the chip name, section names under the hero
  tiles, register pills, block labels) wrap or are ellipsised instead of running out of their box.

## [1.19.0] - 2026-11-14

### Added

- **`ru-cmake-matrix`: a matrix of CMake configurations.** Entries as JSON (`matrix`), the MCU/RTOS pairs of a
  compatibility catalogue (`matrix_from`) and the cross product of `mcus`, `rtoses` and `presets`, each configured,
  built and, on the host, tested with ctest (JUnit in the artifact), with an optional install consumer. Host GCC and
  Clang and the Arm GNU toolchain come from `tools/misra/toolchain.json`; `esp-idf` entries build in the ESP-IDF
  v5.5 container, pinned by digest. `max_parallel` and `build_parallel` bound the parallelism; a ccache per
  configuration; compiler diagnostics as annotations; a `results` output for `ru-catalog`.
- **`ru-mutation`: mutation testing with a kill-rate gate.** The mutants of a catalogue in the drivers'
  `tools/mutants` format, or generated operators (relational, logical, arithmetic, negation, boolean and integer
  constants) over `mutate_paths`, built incrementally and tested in parallel shards and workers. `level: high` needs
  every mutant killed or recorded as equivalent with a reason; `standard` needs 80 %. Survivors are annotations; the
  report artifact holds Markdown, JSON per mutant and the mutation-testing-elements JSON.
- **`ru-pin-hygiene`: pins only at release and release-candidate tags.** PIN-001 to PIN-013: the lock file complete
  and equal to the gitlinks, each tag pointing at its commit, the required check passed there, no `branch =` entry,
  and each pin's `driver.yml` in agreement with the lock, the MCU gate table and this revision's version. API reads
  with the built-in token only; private pins only with `private_repos: true`. Annotations, SARIF, a table of pins.
- **`ru-layering`: include, platform and link layering by a rules file.** Zones and what each may include, SDK and
  RTOS headers only in listed boundary files, platform macros, forbidden keywords (`virtual`), the CMake target graph,
  an `nm` symbol lint, a private denylist from an optional secret, and a poison build in which every SDK header stops
  the build. The caller's fixtures (`good/`, `bad/<case>/expect.txt`) run first. Annotations, SARIF, a summary.
- **`ru-catalog`: the compatibility catalogue, SBOMs and a vulnerability scan.** `compat.yml` (schema 1) generated
  from each pinned driver's `driver.yml` at its commit, the gate table and integration results, validated against
  JSON schemas (bundled, or the caller's) and compared with the committed file; CycloneDX 1.6 and SPDX 2.3 SBOMs;
  OSV-Scanner 2.7.0, pinned by SHA-256, with SARIF. One artifact, and a GitHub Pages artifact with `pages: true`.

## [1.18.0] - 2026-11-13

### Added

- **ru-misra: `scan_parallel` input.** The CMake build that runs under the CodeQL tracer used an unbounded
  `cmake --build --parallel`, which starved the runner on projects with large test suites. It now runs with 2 jobs
  by default; set `scan_parallel` (or `CMAKE_BUILD_PARALLEL_LEVEL` for `tools/misra/scan.py`) to change it.

- **Docs theme: the chip-first README.** Four optional keys of `docs/hardware.yml` give a driver README its opening:
  `overview` (the chip in one sentence, its applications, headline numbers and system), `capabilities` (one entry
  per chip function with its icon, status, driver calls and registers, checked against the headers named under
  `driver`) and `frames` (a bus transfer bit by bit, with an optional SPI waveform and bit decode). New figures
  `chip-hero`, `chip-capabilities`, `chip-frame-<id>` and `chip-wiring-<id>` (a circuit reduced to what is wired by
  hand), new regions `chip-summary`, `chip-uses` and `chip-coverage`, and `kokeb-docs readme --check|--migrate`,
  which `kokeb-docs check` runs once the file has an `overview`. A repository without the keys gets no new figure
  and no new check. See docs/readme-chip-first.md.

## [1.17.0] - 2026-11-13

### Added

- **Docs theme: a circuit can give a pin a different hook.** A net in `docs/hardware.yml` takes an optional `hook`
  (the id of a hook under `hooks`) that replaces the chip pin's hook in that circuit's drawing and alt text only;
  `hook: null` shows no hook on that wire. The pin table and pinout keep the pin's own hook, and a net without the
  key renders as before, so existing files are unaffected. The check rejects an unknown hook id and a hook on a net
  with no chip pin.

### Fixed

- `release_assets.py` names a firmware zip the way GitHub stores it (a space becomes `.`), so the line in
  `SHA256SUMS` matches the downloaded file and `ru-attest-release` no longer fails with "No such file" for an
  artifact folder such as `fw-app-Debug Release`.

## [1.16.0] - 2026-11-11

### Added

- **Docs theme: the chip at a glance in the README.** `docs/hardware.yml` takes optional package data from the
  datasheet, so a driver's README can show the module view without opening the docs: `package.outline`
  (`length_mm`, `width_mm`, `height_mm`, `pitch_mm`, `ref`), `package.variants` (the other packages the chip is
  sold in: `id`, `type`, `pins`, `size`, `ordering`, `note`, `ref`) and `supply` (`name`, `min_v`, `max_v`,
  `ref`). `kokeb-docs hardware --check` refuses numbers that are not positive, a citation that does not resolve,
  a variant id listed twice, a supply range upside down and pins that do not fit their edge at the pitch.
- **Docs theme: the `chip-outline` figure.** When `package.outline` is given, `kokeb-docs figures` draws the
  package body from above to scale, light and dark, with the pads (the pinout's colours, numbers and pin-1 dot),
  arrows for length, width and pitch, a side view with the height and a size label. Leads reach out of a leaded
  package and sit inside a leadless one.
- **Docs theme: the `chip-card` region.** `<!-- generated: chip-card -->` in a README (written by
  `kokeb-docs gen`, checked by `kokeb-docs check`) holds a table of package, pin count, body size, pin pitch and
  supply range, and one of the other packages, each row with its datasheet citation. A chip without an outline or
  variants still builds: the card leaves those rows out. Existing files are unchanged: every new field is optional
  and the schema stays at 1.

## [1.15.3] - 2026-11-11

### Fixed

- **`ru-mkdocs-publish`: a pre-release as the first publish.** When a `vX.Y.Z-rc.N` tag was the first publish of
  a site, no version held the `latest` alias, so `mike set-default latest` failed and nothing was published. A
  pre-release now claims `latest` when no other version holds it, as a default-branch publish already does; it
  never takes `latest` from a version that holds it, and a final release still moves it.

## [1.15.2] - 2026-11-11

### Fixed

- **Docs theme: sibling organisations.** A repository owned by a sibling organisation named `<org>-*` (such as
  `kokeb-labs-drivers`) now gets the same defaults as one owned by the organisation: `site_url` on its owner's
  Pages host (`https://<owner>.github.io/<repo>/latest/`), the absolute "Go to the latest version" link of the
  older-version banner, and the organisation link. Before, these were left unset for such a repository, so the
  banner link was relative (`../..`), pointed outside the built site and failed the offline link check on every
  page, and the sitemap and canonical addresses were missing.

## [1.15.1] - 2026-11-10

### Fixed

- Chip circuit figures: a right-side lane is as tall as its parts and their labels draw, so a load's label no longer
  lands on the capacitor in the lane above. The layout check now reports any text on a symbol's strokes (parts,
  supply and ground symbols, pin stubs, no-connect crosses), so this cannot pass `kokeb-docs hardware --check`.
- Chip block diagrams: links into one face of a block spread over it, each toward its other end, and a link label
  is placed clear of every other link and pin wire; a line through another link's label is reported.
- Pin type colours: `analog`, `power-out` and `nc` get their own figkit tones (`magenta`, `brown`, `stone`), so
  every pin type has a distinct colour in light and dark (before, `analog` and `power-out` were the same and
  matched `open-drain` in dark).
- Package types with a vendor prefix or variant (`PG-DSO-36`, `P-DSO-20`, `TSDSO`, `HVQFN`, `WQFN`, `TQFN`) are
  recognised, so they no longer need an explicit `layout`.
- figkit cards: a title word too wide for its card breaks after a `/` or `-`, then shrinks, before it is a problem.

## [1.15.0] - 2026-11-10

### Added

- Chip hardware diagrams in the theme package (`kokeb_mkdocs_theme/hardware/`, guide: `docs/chip-diagrams.md`): a
  driver describes its chip once in `docs/hardware.yml` (package, every pin with its type, voltage domain, function
  and driver hook, the internal blocks, reference circuits, a datasheet section and page on every fact) and gets
  the figures `chip-pinout`, `chip-blocks` and `chip-circuit-<id>` (light and dark, drawn by a pure-Python
  orthogonal router with real schematic symbols, each MCU wire labelled with the port hook that drives it), the
  generated regions `chip-pins` and `chip-parts`, and `kokeb-docs hardware`: `--check` validates the schema, pin
  numbers, citations, hooks (against the port header when `source` and `symbol` are given) and every circuit
  endpoint, `--kicad-netlist OUT --circuit ID` exports a circuit as a deterministic KiCad netlist, `--svg DIR`
  writes the figures anywhere. `kokeb-docs check` runs the hardware check first, and `kokeb-docs figures --check`
  drift-checks the chip figures with the others. The template site shows the fictional XMPL100.
- figkit: `Fig.circle()`, `Fig.path()` and `Fig.text(rotate=-90)`.

## [1.14.2] - 2026-11-10

### Fixed

- `ru-mkdocs-publish`: the Lighthouse step no longer runs to its 20-minute timeout. 1.14.1 started
  `kokeb-docs serve` in the background with its output attached to the step, and the runner waits for every
  process holding that output; the server's output now goes to `/dev/null`, as the previous `http.server` line did.
- Every `apt-get update` and `apt-get install` in the reusable workflows is bounded and retried: an apt
  configuration sets `Acquire::Retries 3` and 20-second HTTP and HTTPS timeouts, `update` runs under
  `timeout 180` and `install` under `timeout 600`, and each install is tried three times. A stalled package mirror
  then costs minutes, not the job: a fuzz job sat in `apt-get update` for its whole hour.

## [1.14.1] - 2026-11-10

### Fixed

- `ru-mkdocs-publish`: Lighthouse measures the site as GitHub Pages serves it. The budget step served the built
  site with `python3 -m http.server`, which sends no compression, so each page was scored on two to three times
  the bytes a reader downloads (a quickstart page: 449 KiB instead of 173 KiB) and the performance score fell
  below 0.8 on a slow runner (0.75 to 0.78 on the same page that scores 0.98 compressed). The new
  `kokeb-docs serve SITE PORT` sends HTML, CSS, JavaScript, JSON, SVG and XML gzip-compressed, as Pages does;
  the budgets are unchanged.

## [1.14.0] - 2026-11-09

### Added

- `ru-release-firmware`: the firmware release of `ru-release-with-artifacts`, with the same inputs and behaviour,
  whose job asks for `actions: read` as well as `contents: write`. In a private repository the token without
  `actions: read` cannot list the build workflow's runs, so the release failed in the download step with
  `Resource not accessible by integration` (list workflow runs for a workflow). Callers grant
  `actions: read` and `contents: write`.

### Deprecated

- `ru-release-with-artifacts`: use `ru-release-firmware`; change the file name in `uses:` and grant `actions: read`
  next to `contents: write`. It keeps working for existing callers, in public repositories, until the next major.
  Its guide no longer claims that the token reads another run's artifacts without `actions: read`; that holds only
  for public repositories.

## [1.13.0] - 2026-11-09

### Added

- `ru-misra`: MISRA C++:2023 analysis with the CodeQL coding-standards pack (2.62.0, CLI 2.21.4) and the Kokeb C++20
  profile pack on traced host and Cortex-M builds, the handbook's deviation records applied through the pack's
  deviation mechanism (a marker must cite a record and deviate a finding of its guideline), clang-tidy's validated
  checks and cppcheck on the same compile databases, and a per-guideline report (step summary, SARIF, JSON keyed by
  guideline, CSV). Levels `high` and `safety`. Every scan analyses a canary and fails on incomplete extraction. The
  first job refuses private repositories without an Advanced Security licence (CodeQL terms). Needs `contents: read`.
- Tool validation of the MISRA toolchain (`docs/tool-validation/plan.md`): requirements derived from the compliance
  matrix and the pack, a seeded-violation and compliant case per requirement (`tests/misra-validation/`), a
  traceability page, an anomaly log, and a validation report attached to each release. The self-CI fails when a
  tool-decided guideline has no passing test, or when the toolchain changes without re-validation.
- `codeql/kokeb-cpp20`: the own C++20 profile query pack, with KB-CPP-046 (Result types are `[[nodiscard]]`).
- `ru-misra`: `open_source_prerelease` lets a private repository whose code is under the OSI licence in its LICENSE
  file, and is to be published, run the analysis; the job prints the declaration as a warning.
- Code scanning of ci-tools moves to an advanced setup (`.github/workflows/codeql.yml`, `security-and-quality`) that
  leaves out the test fixtures, which break rules on purpose and whose findings the self-CI asserts.
- `ru-misra` passes `cmake_args` and `paths` to its scanner as `--option=value`, so a value that starts with `-D`
  is not read as an option; the fixture self-test now passes one.
- `ru-misra` gives CodeQL an explicit heap (the runner's memory less 2 GiB); the analysis ran out of memory on the
  2-core runners of private repositories.
- A tool suppression must cite a deviation record only when it can silence a finding the matrix relies on (a
  cppcheck suppression, a bare `NOLINT`, or one naming a validated clang-tidy check); `NOLINTEND` never needs one.
- A validated clang-tidy claim can carry `message:`, a regex the diagnostic must match to count: a check that
  reports more than its guideline (cppcoreguidelines-macro-usage and object-like macros) decides only that part.
- `ru-misra`'s extraction check skips a unit the build defines but never compiles (no object file: a target outside
  `all`, such as a compile-fail test, or one the Cortex-M target does not build) and lists it as not analysed.
- `ru-misra` reads the tool validation's anomaly log: at the high level, findings of a rule with a recorded false
  positive are listed for review (with the anomaly ids) instead of failing the job; validated rules still fail.
- Tool validation: every seeded violation is marked (`// seeded`) and every claimed tool must report on that line,
  so a bad file that seeds several forms proves each detection; an independent review of all cases against the
  guidelines corrected the cases that tested the wrong thing and added the missing forms. New cases record the
  misreadings of class-template code found by the first driver scans. The CodeQL databases are traced with
  `-fno-exceptions -fno-rtti`, as the scans build; clang-tidy claims accept `known_misses`.

## [1.12.1] - 2026-11-08

### Fixed

- `ru-build`: the native build no longer downloads ccache on every run. The pinned, hash-checked binary is kept in
  the Actions cache by version; a download retries on every error with a delay, and one that still fails falls back
  to the runner's ccache package with a warning. GitHub release downloads returning HTTP 504 had failed whole
  ESP32 jobs.
- Self-CI caches its pinned shellcheck and actionlint by version and hash and retries their download on any
  error; `ru-cross-build` and `ru-docs-publish` retry their release downloads on any error (HTTP 5xx included).
- `ru-docs-linkcheck` and `ru-mkdocs-publish` run lychee 0.24.2 installed by the job (pinned, SHA-256-checked,
  kept in the Actions cache) instead of `lycheeverse/lychee-action`, which downloaded it from GitHub releases on every
  run. Same arguments, same failure rule; the link report goes to the step summary.
- `ru-docs-publish` (legacy): Doxygen 1.10.0 is kept in the Actions cache by version (falling back to the runner's
  package with a warning when GitHub releases fail), and its link check runs the same cached lychee.

## [1.12.0] - 2026-11-08

### Added

- `ru-build`: input `idf_install` (default `native`). The job installs ESP-IDF for the matrix target only (a shallow
  clone and `install.sh <target>`, about 1.1 GB) and keeps it in the Actions cache keyed by the commit the IDF
  version names, with a pinned, hash-checked ccache. A warm restore takes about 20 s, against 70 to 160 s to pull
  the 9.4 GB `espressif/idf` image; a Debug and Release build of one app dropped from 175 s to 93 s.
  `idf_install: docker` keeps the image and `espressif/esp-idf-ci-action`.

## [1.11.0] - 2026-11-08

### Added

- `ru-repo-checks`: DCO, the organisation standard, Markdown lint, the handbook rules, template drift, cppcheck and
  YAML lint as steps of one job, with the same scripts, pinned actions, failure rules and summaries as `dco`,
  `org-standard-check`, `ru-markdown-lint`, `ru-handbook-check`, `ru-template-drift`, `ru-cpp-analysis` and
  `ru-yaml-lint`. DCO runs first, before any checkout, and passes with nothing to check outside a pull request, so
  the gate needs no `allow_skipped` for it. Needs `contents: read` and `pull-requests: read`. The self-CI
  (`check_repo_checks.py`) fails when a copied step differs from its single workflow. The single workflows stay.
- `ru-cross-build`: input `per_core_jobs` (default `false`) keeps one job per core.
- `ru-host-quality`: input `separate_jobs` (default `false`) keeps one job per check.

- Trigger policy (`docs/triggers.md`), enforced by the self-CI (`check_triggers.py`): workflows
  start only from `push`, `pull_request`, `merge_group` and `workflow_call`, with `release.yml`'s `workflow_run` as
  the one exception.

### Changed

- The self-test callers (`ci-*.yml`) and the mkdocs-site template no longer have a `workflow_dispatch` trigger: a
  manual run is a re-run. A dispatched run executes in the default branch's context and can write the cache that
  runs on `main` restore, which made every checkout of a pinned ci-tools or driver-template commit a CodeQL
  `actions/cache-poisoning/poisonable-step` finding. The examples in the docs drop it too.
- `ru-cross-build`: every core is built in one job, one after the other, each in its own build directory and log
  group; a core that fails does not stop the others. The toolchain is downloaded once, and a private repository
  is billed one rounded-up job instead of four (the plan job and one per core).
- `ru-host-quality`: complexity, coverage and sanitizers run as steps of one job, each still running when another
  failed, with the same limits, summaries, artifacts and outputs; the `limits` job is gone (each job resolves the
  limits itself). Fuzzing stays a job of its own and no longer waits for the limits job. A private repository is
  billed one rounded-up job instead of four.

## [1.10.0] - 2026-11-08

### Added

- `ru-build`: input `group_build_types` (default `true`) builds every build type of an app and IDF version in one
  job, so the runner is prepared and the ESP-IDF image pulled once per app instead of once per build type. The job
  name and artifact name list the build types together (`Debug Release`).

### Changed

- `ru-build`: ccache's directory is now kept between runs (`actions/cache`, skipped with `clean_build`). Before,
  `IDF_CCACHE_ENABLE` left it inside the container and every build started cold.
- `ru-build`: the runner's unused SDKs are removed in parallel, and only when less than 30 GB is free.
- `ru-mkdocs-publish`: the Lighthouse and screenshots job caches pip's wheels, the `@lhci/cli` download and
  Playwright's Chromium.

## [1.9.1] - 2026-11-08

### Fixed

- `ru-template-drift`: with `enforce: false` the job failed instead of warning when the scaffold printed only to
  stderr (an empty report made the summary's `grep` fail). The scaffold's errors now reach the log and the summary.

## [1.9.0] - 2026-11-08

### Added

- `ru-template-drift`: compares the files driver-template manages (workflows, `_config/`, skills, CMake helpers)
  with what the template makes today from the caller's `.kokeb/template.yml`, using the template's own
  `scaffold.py --check-drift`. It warns by default; `enforce: true` fails on drift. The signed-release job had
  already drifted: two drivers had it and the template did not.

## [1.8.1] - 2026-11-07

### Fixed

- `ru-mkdocs-publish`: a pre-release tag (`vX.Y.Z-rc.N`) no longer takes the `latest` alias, and with
  `release_version: minor` no longer overwrites the docs of its minor; it publishes under its own tag. The first
  release candidate of driver-pcal9555 moved `latest` off `dev`, against the release standard.

## [1.8.0] - 2026-11-07

### Added

- `ru-attest-release`: signed build provenance (GitHub artifact attestation, SLSA, Sigstore) for every file of a
  published release, after the files are checked against its `SHA256SUMS`. Callers add it as a job after
  `ru-release` or `ru-release-with-artifacts` and grant `id-token: write` and `attestations: write`. Public
  repositories, or GitHub Enterprise Cloud.

## [1.7.0] - 2026-11-07

### Added

- `ru-release` and `ru-release-with-artifacts` attach supply-chain files to every release: a source archive with a
  stable checksum (`<name>-<version>.tar.gz`), an SPDX 2.3 SBOM (`<name>-<version>.spdx.json`: the repository,
  its licence and tagged commit, each git submodule at its pinned commit, each firmware zip) and `SHA256SUMS`.
  Built by the new `tools/release_assets/release_assets.py` (standard library only, unit-tested in the self-CI);
  the checksums also go to the run summary. Signed provenance waits for public repositories
  (`docs/ru-release-with-artifacts.md#provenance`).

### Changed

- `ru-release-with-artifacts` attaches one zip per firmware artifact, holding what flashes and debugs each ESP-IDF
  build (`flasher_args.json`, `flash_args`, the files they flash, the app `.elf` and `.map`), instead of every file
  of the build folders. The old upload sent about 2,900 files for a driver with a Debug and a Release build, past
  GitHub's limit of 1,000 per release, and files of the same name in Debug and Release overwrote each other.

## [1.6.0] - 2026-11-07

### Added

- `ru-host-quality`: a `fuzz` job. With `fuzz_cmake_args` set (for example `-DMYCHIP_BUILD_FUZZERS=ON`), it builds
  with clang 18 and libFuzzer, ASan and UBSan, and fuzzes every `fuzz_<name>` executable for `fuzz_seconds` (by
  level: 60, 120, 600 s). Each target starts from its committed seeds in `tests/fuzz/corpus/fuzz_<name>/` plus a
  corpus cached between runs. The step summary has runs, coverage edges and corpus size per target, and a failing
  input is uploaded as `<artifact_name>-fuzz-crashes`. Without `fuzz_cmake_args` nothing changes.

## [1.5.3] - 2026-11-07

### Changed

- `ru-handbook-check`: the rules snapshot follows the handbook's ADR-0021 (`EnsureInitialized()` is the one start-up
  entry point: KB-CPP-043, KB-CPP-058, KB-CPP-059) and the new datasheet-trail rule KB-DOC-065.

## [1.5.2] - 2026-11-07

### Fixed

- `ru-host-quality`: coverage merges the instances of a template (`gcovr --merge-lines`), so a line, branch or
  condition counts as covered when any instance ran it. A header-only driver is compiled once per port type, and an
  example's instance that runs only the happy path counted every failure path again, as uncovered: the AS5047U
  driver measured 73.8 % of branches instead of 94.5 %.

## [1.5.1] - 2026-11-07

### Fixed

- `ru-host-quality`: the complexity job now measures header-only implementation files (`.ipp`, `.tpp`, `.inl`).
  lizard picks the files of a directory by extension and skipped them, so a driver whose code lives in
  `src/<chip>.ipp` had its implementation unmeasured. The job lists every C and C++ file under `library_paths`
  itself; the self-test fixture has a too-complex function in an `.ipp` file as well and must report both.
- `ru-cpp-lint`: `extensions` defaults to `c,cpp,cc,cxx,h,hpp,ipp,tpp,inl`, so clang-format checks header-only
  implementation files. clang-tidy skips those files as translation units and reports on them through the
  sources that include them, as before. Callers that set `extensions` add `ipp` themselves.

## [1.5.0] - 2026-11-06

### Added

- `ru-handbook-check`: checks a repository against the Kokeb Labs handbook rules a script can decide. It reads the
  `.kokeb/handbook.yml` declaration (handbook version, kind, assurance level, waivers) and checks the root layout,
  `driver.yml` against the build settings, C++20 and no `file(GLOB)` in CMake, no heap, exceptions, RTTI or virtual
  functions in driver code, the target library subset of headers, and no committed `sdkconfig` or datasheet. Each
  finding names its rule, quotes its title and links to it; a rule still in its warning period warns, a waived
  rule is a notice, and an expired waiver fails. The checker (`tools/handbook_check/`) and its snapshot of the
  rules are fetched at this workflow's own commit; 15 unit tests and good and bad fixture repositories run under
  the CI gate.

### Fixed

- `tools/docs-migrate.py`: a character range listed twice in the emoji pattern (CodeQL `py/overly-large-range`).

## [1.4.0] - 2026-11-06

### Added

- `ru-cross-build`: builds one CMake target for Cortex-M0+, M3, M4F, M7F and M33F cores with Arm's GNU toolchain
  14.3.rel1 (pinned, SHA-256 checked; an Ubuntu mirror hung one install for 20 minutes), one job per core, with the caller's own warning and language flags, and reports
  the objects' code and data size. A driver proves its code compiles for a microcontroller, not only on the host.

## [1.3.0] - 2026-11-06

### Added

- `ru-release-with-artifacts` takes a `commit` input: the commit whose CI artifacts are released, for callers that
  release from a finished CI run (`workflow_run`), where `github.sha` is the default branch's head. It also checks
  that the release tag points to that commit before releasing. The guide shows a caller that releases only after
  CI passed on the tag.

### Fixed

- `ru-build` no longer fails pull requests from forks: their token cannot comment, so the size comment is skipped
  for them (and never fails the job), and the size table is always written to the run summary. On same-repository
  pull requests the comment is updated on each push instead of added again.

### Security

- `ru-yaml-lint` installs yamllint 1.38.0 pinned with SHA-256 hashes on `ubuntu-24.04`, instead of the latest
  yamllint from an unpinned `pip install`.
- `ru-host-ci` passes `artifact_name` through the environment instead of expanding it inside a shell command.
- `ru-markdown-lint` with `use_docker: true` pulled `markdownlint/markdownlint-cli2:latest`, an image that does not
  exist; it now uses the author's image `davidanson/markdownlint-cli2`, pinned to v0.23.3 by digest.

## [1.2.1] - 2026-11-06

### Changed

- `ru-cpp-lint` runs clang-format 20.1.8 and clang-tidy 20.1.0 itself, from LLVM's builds on PyPI pinned with their
  SHA-256, instead of cpp-linter-action. That action installed clang from LLVM's apt server, fetching and running its
  install script as root without a pinned version or checksum, and the install hung for 20 minutes several times
  a day. The job now needs only `contents: read`; `thread_comments` and `lines_changed_only` are accepted but
  ignored (whole files are checked). Findings are annotations and a run-summary table, as before.

### Security

- The `cpp-linter/cpp-linter-action` and `hustcer/setup-nu` actions are no longer used, so they can leave the
  organisation's allow-list.

## [1.2.0] - 2026-11-06

### Added

- `ru-host-quality`: complexity (lizard, modified cyclomatic complexity, length, parameters), coverage (GCC 14 and
  gcovr: lines, branches and MC/DC from `-fcondition-coverage`) and AddressSanitizer/UndefinedBehaviorSanitizer
  jobs, with the limits the Kokeb Labs handbook sets per assurance level (`level: standard | high | safety`). Tools
  are pinned and hash-checked. Its self-test runs under the CI gate, including a fixture over every complexity
  limit that must be reported.

## [1.1.0] - 2026-11-06

### Changed

- A release waits for the whole self-CI on the merged commit (`release.yml` runs on `workflow_run` of
  "🧪 Workflow Self-CI"). The self-tests of the reusable workflows (`ci-*.yml`) are now called from `ci-self.yml`, so
  the required "CI gate" covers them: a red reusable workflow can neither merge nor reach `@v1`. The Markdown lint
  self-test reports issues instead of fixing them in the runner.
- `ru-cpp-lint` fails the job when clang-format or clang-tidy reports a finding (`fail_on_findings`, default true);
  before, findings were only annotated and the job always passed. A new `cmake_args` input configures CMake with
  `compile_commands.json`, so clang-tidy sees the project's include paths; without it clang-tidy could not find
  the project's own headers. A `findings` output gives the count.
- `ru-cpp-analysis` runs cppcheck from Ubuntu's archive instead of the unpinned `ghcr.io/facthunder/cppcheck:latest`
  image, no longer ignores cppcheck's own exit status, counts findings from the XML report (`strict` used to fail
  on every run, because the report always has a header), defaults `std` to `c++20`, takes an `artifact_name`, and
  has a `findings` output.

- Releases of this repository are cut from `CHANGELOG.md`: a pull request that should be released moves the
  Unreleased entries to a new `## [X.Y.Z] - YYYY-MM-DD` section (`python .github/scripts/changelog.py bump patch`),
  and merging it tags that version, publishes the section as the release notes and moves `v1`. Before, every merge
  was tagged and the changelog was left behind. The self-CI checks that a new section is the next version, is
  dated, and is a major when it has `### Breaking`.

## [1.0.5] - 2026-11-06

### Fixed

- The bundled fonts' `@font-face` rules moved from `kokeb.css` to `assets/kokeb/fonts.css`, which loads without
  blocking the first paint (as Google Fonts did before). Referenced from the render-blocking stylesheet, the font
  files sat on Lighthouse's critical path and the portal's performance score fell from about 0.89 to 0.78.

## [1.0.4] - 2026-11-06

### Changed

- Bundled fonts used `font-display: optional` without a preload. This did not restore the Lighthouse score and was
  replaced in 1.0.5.

## [1.0.3] - 2026-11-06

### Changed

- The kokeb docs theme ships Inter and JetBrains Mono itself (variable woff2, SIL Open Font License) instead of
  loading them from Google Fonts, so no Kokeb page sends a reader's address to Google. `ru-mkdocs-publish` copies
  the fonts beside the Doxygen stylesheet for the API pages; the root 404 page uses system fonts.

### Security

- Mermaid, still loaded on demand from unpkg, is pinned to 11.17.2 and checked with Subresource Integrity, so a
  changed file on the CDN is refused instead of run.

## [1.0.2] - 2026-11-05

### Security

- `ru-docs-publish` installs Doxygen from its own release, checked against a pinned SHA-256, and Graphviz with
  apt, instead of two small third-party actions (`ssciwr/doxygen-install`, `tlylt/install-graphviz`).

## [1.0.1] - 2026-11-06

### Changed

- figkit draws in the Kokeb palette (copper on light, star gold on dark), and its legend can explain solid and
  dashed arrows. A region can put its caption on a second line.
- The workflow figure shows the push lane and the tag lane apart, with labelled arrows.
- The style guide says how a figure reads: one direction, a verb on every arrow, colour for ownership.

## [1.0.0] - 2026-11-05

First release of `kokeb-labs/ci-tools`.

### Added

- Reusable workflows for C/C++ (`ru-host-ci`, `ru-cpp-lint`, `ru-cpp-analysis`), documentation
  (`ru-mkdocs-publish`, `ru-docs-publish`, `ru-docs-linkcheck`), Markdown and YAML lint (`ru-markdown-lint`,
  `ru-yaml-lint`), releases (`ru-release`) and the single required check (`ru-ci-gate`).
- ESP-IDF firmware workflows in the same repository: `ru-build` (matrix build from `app_config.yml`, size report
  and budget) and `ru-release-with-artifacts` (release with the tested firmware), plus the
  `ensure-tools-directory` composite action. The build finds or clones
  [espidf-tools](https://github.com/kokeb-labs/espidf-tools).
- `dco.yml`: fails a pull request when a commit lacks a `Signed-off-by:` line matching its author.
- `org-standard-check.yml`: fails when `README.md`, `LICENSE`, `CHANGELOG.md` or `.github/CODEOWNERS` is missing,
  or when `LICENSE` is not the MIT licence.
- `packages/kokeb-mkdocs-theme`: the documentation theme (`theme: kokeb`), plugin (`plugins: [kokeb]`), figkit and
  the `kokeb-docs` command, with the pinned MkDocs toolchain. The colours sit in one palette block
  (`--kb-palette-*` in `assets/kokeb/kokeb.css`).
- Self-CI: actionlint and shellcheck (pinned, SHA-256 verified), shellcheck of the composite action, the
  permissions contract, the README inputs tables, breaking-change detection, unit tests of the checks (the CI gate,
  the DCO script and the organisation-standard script included), the theme package's tests and the template site.

### Security

- Every reusable workflow sets `permissions: {}` at the top and the least each job needs; the self-CI enforces
  both. Every checkout sets `persist-credentials: false` except the two jobs that push (the release tag and the
  documentation branch).
