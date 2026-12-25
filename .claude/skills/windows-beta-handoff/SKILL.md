---
name: windows-beta-handoff
description: Build, verify and hand off a portable Windows beta of AstroMosaic (versioned folder, BUILD-INFO.json, launcher SHA-256). Use when the owner expects to run a changed workflow from an EXE or asks for a new beta build.
---

Follow AGENTS.md "Local Windows Build Handoff" and docs/windows-release.md "Build portable Windows packages". Do not skip steps.

1. Confirm the source change is committed and verified (`.venv\Scripts\pytest.exe`, `ruff check`, `mypy`). Record the full commit ID (`git rev-parse HEAD`).
2. If application code or dependencies changed, advance the beta suffix in `pyproject.toml` (for example `0.1.0b36` to `0.1.0b37`) and commit it.
3. Build from a clean checkout of that commit (`git worktree add` or a fresh clone), never the dirty working tree:
   `poetry env use 3.13`, `poetry sync --only main,build -E desktop -E gaia`, `.\packaging\build-windows.ps1`.
4. Copy the result into its own versioned folders `dist/AstroMosaic-<version>-windows-x64/` and `dist/astromosaic-cli-<version>-windows-x64/` with the matching `_internal`. Keep earlier builds until step 9.
5. Write `BUILD-INFO.json` beside each executable: version, full source commit, build time with UTC offset, launcher SHA-256 (`Get-FileHash -Algorithm SHA256`).
6. Verify with the packaged runtime: `--version` (CLI) or window title (desktop) shows the expected version, and exercise the changed workflow. Open test windows on the second monitor.
7. Check BUILD-INFO.json commit against the requested revision and re-verify the launcher checksum before recommending the EXE.
8. Append a `progression.md` entry (version, commit, checks, next steps) and report source and packaged verification separately, with the verified executable path and the version the owner should see.
9. Clean up after the new build is verified: remove the Poetry environment of the build (`poetry env remove --all` inside the build worktree), then the worktree (`git worktree remove`), and keep only the three newest versions in `dist/` (desktop, CLI and `release-<version>` folders). Check first that the older folders hold no files added after the build, and that the source commit is in `main`.
