# Agent Instructions

These rules apply to the whole AstroMosaic project. Keep development focused, understandable, and easy to continue.

## 1. Language and Plan

- Write all project Markdown, code identifiers, comments, logs, and default UI text in English. Conversation may follow the user's language.
- Follow [the Python-first plan](astro_mosaic_python_first_architecture_en.md), revision 4.0, with its detailed [nightscape reorientation plan](docs/core_base_update.md). The earlier .NET/Avalonia plan is historical.
- Use the plan for detailed technical requirements and phase acceptance criteria. Follow explicit owner instructions and keep affected documentation consistent.
- When drafting a phase in the project plan, describe its scope and acceptance criteria in detail. Assess its impact on the rest of the project and consider potential improvements related to the phase as you draft it.

## 2. Before Starting

- Read this file, the latest state in [progression.md](progression.md), and relevant entries in [questions_open_topics.md](questions_open_topics.md).
- Check the relevant plan sections, decisions in `docs/adr/`, and actual project files. Preserve existing user changes.
- Choose a small, clear task within the requested scope and identify how to check its result.

## 3. Working Style

- Follow the planned phases and build useful functionality in small steps.
- Prefer simple solutions. Add abstractions, dependencies, and optimizations only when needed.
- Make routine, reversible decisions independently. Ask when a missing decision materially affects scope or behavior; continue unaffected work.
- Investigate errors instead of hiding them. Record unresolved problems and assumptions promptly.

## 4. Code Structure

- Use the plan's Python scientific stack and PySide6 UI. Keep dependency versions in one authoritative configuration and lock file.
- Keep processing and CLI code independent of Qt and the GPU. The UI calls the processing pipeline; numerical algorithms do not belong in widgets.
- Use clear names, small functions, type hints, and explicit error handling. Avoid side effects such as starting workers or downloading data during imports.
- Keep long operations off the UI thread. Add acceleration only after measuring a real need.

## 5. Image Data and Accuracy

- Preserve original input files. Store corrections and solved WCS separately until export.
- Use float32 image data and float64 geometry where specified by the plan. Preserve valid zero, negative, and above-one values; keep validity masks separate from intensity.
- Keep display stretch separate from scientific processing and export. Respect FITS scaling, units, and metadata.
- Use consistent WCS and coordinate conventions for preview and output. Final rendering samples original data using the composed transformation.
- Apply conservative registration and background corrections that protect stars and faint structures. Follow the plan's numerical and export requirements when implementing these features.

## 6. Resources and Reliability

- Process large images in tiles with explicit memory and worker limits. Avoid full output-sized buffers for every panel.
- Keep CPU processing available. Support progress reporting, cancellation, and cleanup of files, buffers, and workers.
- Target Windows 11 x64 for the initial release. Keep platform-specific behavior in adapters and report support only when tested.
- Save projects safely, keep caches rebuildable, and report failures clearly. Incomplete exports must not appear successful.

## 7. Simple Completion Checks

- Check that the change does what was requested and run the relevant existing tests, if available.
- Open test windows and dialogs on the second monitor when one is available.
- Add a focused test when new behavior or a bug fix needs one. Documentation-only edits need a content and link review, not application tests.
- Use real observational data exclusively for Phase 6 and 7 reproductions, regressions, benchmarks, and acceptance. Follow the [Phase 6 data requirement](docs/phase-6.md#test-data-requirement) and [Phase 7 real-data measurements](docs/phase-7.md#real-data-and-acceptance-measurements).
- Report what passed and what could not be checked. Fix failures or record the remaining issue; do not claim unverified success.
- Apply detailed numerical and platform checks when the relevant feature or phase requires them. Mark a phase complete only when its planned criteria are met.

## 8. Keep Records Current

- After each meaningful step and before handoff, append a short entry to `progression.md`: what changed, what was checked, and what comes next. Keep history intact; update the current-state summary as needed.
- Add problems, uncertainties, and missing decisions to `questions_open_topics.md`. Use its existing format and IDs, state the next action, and record the resolution when closed.
- Record significant architecture changes in a short decision record under `docs/adr/`. Routine edits do not need one.
- Finish with a brief summary of changes, checks, and remaining work. Keep records concise and in English.

## 9. Workspace Care

- Keep source images, catalogs, caches, generated output, environments, and secrets out of version control.
- Use open-source software dependencies for supported workflows. Check compatibility and notices before copying third-party code or distributing dependencies, catalogs, and fixtures.
- Clean up when a task is finished: remove its worktree, its merged branch, its build folder in `.tooling/` and its test output in `output/`. Keep anything an open topic or a regression baseline still needs. Look at the contents first, and ask the owner before deleting files that another task made.
- Do not upload user images implicitly, overwrite unrelated work, or include private data in logs.

## 10. Version Control and Releases

- Keep Git commits small and descriptive. Use short-lived branches for work that needs several commits and merge verified changes into `main`.
- Define the application version in [pyproject.toml](pyproject.toml). The desktop and CLI read the installed package metadata. Version `.astromosaic` project manifests and CLI JSON schemas independently of the application version.
- Use `MAJOR.MINOR.PATCH` for release versions. Increment `PATCH` for compatible fixes and `MINOR` for compatible features. Use a minor increment for incompatible changes during `0.x` and a major increment from `1.0.0` onward. Document compatibility changes and any migration steps in the release notes.
- Use the Python beta suffix and increment it for successive betas of the same target version, for example `0.1.0b1` and `0.1.0b2`. Mark beta releases as pre-releases on GitHub.
- Run `poetry check --lock` and the applicable tests before tagging the release commit with an annotated `v<version>` tag, such as `v0.1.0b2`. Keep published tags and artifacts fixed. Publish corrections under a new version.
- Create the source archive from the tag. Build any release packages from a clean checkout of the tagged commit using `poetry.lock`. Verify that the tag, `python -m astromosaic --version`, the desktop title when applicable, and the archive names report the same version. [Release procedure](docs/windows-release.md#record-a-release)
- Record the full commit ID, user-facing changes, known issues, and verification results in the GitHub release notes. Attach `SHA256SUMS.txt` and verify each release archive against it. Publish portable Windows packages after the [clean-machine checks](docs/phase-3f.md#pending-clean-machine-check) and [redistribution review](questions_open_topics.md#q-005---application-licensing-and-distribution-model) are complete for that build.

### Local Windows Build Handoff

- When the owner expects to run a changed workflow from a Windows executable, build and verify the updated package as part of the task. A Git commit or merge updates the source checkout. Report source and packaged verification separately.
- Build from a clean checkout of the verified commit using `poetry.lock`. Advance the beta version in `pyproject.toml` when handing off a new beta with changed application code or dependencies. Keep each beta in its own versioned folder with its matching `_internal` runtime. Keep the three newest versions in `dist/` and delete older ones after the new build is verified. Published versions stay on GitHub. [Windows build procedure](docs/windows-release.md#build-portable-windows-packages)
- Record the version, full source commit, build time with UTC offset, and launcher SHA-256 in `BUILD-INFO.json` beside the executable. Before recommending an EXE, check its recorded commit against the requested revision or fix and verify the launcher checksum.
- Check the window title or CLI `--version` and exercise the changed workflow using the packaged runtime. Give the owner the verified executable path and the version they should see. If the current work has only source verification, state that scope in the handoff.
