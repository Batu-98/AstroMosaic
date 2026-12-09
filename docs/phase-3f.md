# Phase 3F Windows Package Acceptance

## Build

Build with the locked Python 3.13 `main,build` groups in a dedicated Windows x64 environment. The desktop extra supplies Qt. The Gaia extra supplies the local Seiza binding for the desktop and CLI bundles.

```powershell
poetry sync --only main,build -E desktop -E gaia
.\packaging\build-windows.ps1
.\packaging\build-windows.ps1 -DesktopCheck
```

The desktop launcher is `dist/windows/AstroMosaic/AstroMosaic.exe`. The console launcher is `dist/windows/astromosaic-cli/astromosaic-cli.exe`. Keep each executable with its `_internal` directory. The acceptance executable in `build/windows/checks` is a development artifact. The portable builds include the application license and a generated third-party notice inventory. [Build script](../packaging/build-windows.ps1) · [Windows release preparation](windows-release.md)

## Background Checks

Run the commands from the development environment with the desktop extra and the development dependencies. Each check copies a bundle to a temporary working directory and limits `PATH` to the Windows directories. The desktop check copies only the acceptance executable into that directory alongside the deployed launcher and `_internal` libraries. It uses the same application modules built from the current source. The check provides file paths directly to the dialog entry points and exercises the project window and job handlers.

```powershell
poetry run python packaging/check-windows-cli.py dist/windows/astromosaic-cli
poetry run python packaging/check-windows-desktop.py dist/windows/AstroMosaic build/windows/checks/astromosaic-desktop-check/astromosaic-desktop-check.exe
poetry run python packaging/check-windows-desktop.py dist/windows/AstroMosaic build/windows/checks/astromosaic-desktop-check/astromosaic-desktop-check.exe --backend OpenGL
```

The CPU check uses Qt's offscreen platform with the application's ordinary backend selection. The OpenGL check uses a hidden window with the native Windows driver and reads its framebuffer. Use `--test-secondary-screen` on the desktop launcher for a visible test when a second monitor is available. [Desktop checker](../packaging/check-windows-desktop.py) · [CLI checker](../packaging/check-windows-cli.py)

The desktop check drives the current window: a Simple sky project (open, relink, failed save, preview, the one-step export dialog for FITS, TIFF and XISF, cancel and retry, the preview side panel's ZEA projection, an XISF input and bands), a Sky + Ground project (Align with the real ground stage, the Composition preview and export with the alpha raster), the command panel and the solver settings. The sky stage of that Align returns the fixture's known alignment, because no synthetic star field passes the real sky stage; real sky alignment is covered by the real-data runs. To run the same checks from a source checkout without a bundle, use `poetry run python packaging/check-windows-desktop.py --in-process` (CPU, offscreen).

To include the real desktop plate solve acceptance cases, add `--solve-fixtures .tooling` to either desktop check. The fixture directory supplies `phase2-solve-evidence/m13-primary.fits`, `phase2-gaia/stars-gaia.bin`, `astap/cli/astap_cli.exe`, and `astap/catalog`. The checker creates project inputs from the reference image in its scratch workspace. [M13 reference and catalog setup](phase-2.md#offline-solvers)

## Windows Evidence

The checks passed on Windows 11 Pro x64, build 26200. Both desktop modes aligned the mixed FITS and Deflate TIFF project, relinked the moved source, preserved the saved manifest after a simulated publication failure, and reopened the edited composition. Both cancelled a running render after it reported tile progress, removed its temporary output, and successfully retried to the same filename. Preview samples and coverage matched the reopened exports. The sky FITS retained its WCS, and the composition TIFF contained all four layer contribution codes.

| Desktop check | Sky covered pixels | Foreground covered pixels | Composition covered pixels |
| --- | ---: | ---: | ---: |
| Offscreen CPU | 3,347 | 5,073 | 7,574 |
| Hidden native OpenGL | 3,347 | 5,073 | 7,574 |

The regular packaged desktop launcher also opened on the second monitor, showed the native file chooser, relinked a moved TIFF, and displayed the mixed project's foreground with OpenGL. The packaged CLI spawned a worker and passed FITS, LZW, Deflate RGB, and PackBits TIFF exports. Its hinted Gaia DR3 and ASTAP solves passed with separately installed local catalogs. The offscreen source suite passed 73 tests and skipped the source suite's native viewport test.

## Pending Clean-Machine Check

The checks used copied runtime files on the development host. A separate Windows 11 x64 installation check remains open. Windows Sandbox and Hyper-V were disabled on the available host. Repeat the portable launch and export on a fresh Windows installation to check for system dependencies that might already exist on the development host.

The beta 9 copied-runtime checks also ran on the development host. Use the same candidate for the clean-machine [6E lifecycle](phase-6.md#6e-verify-native-lifecycle-and-windows-packages) and [7F terrain review](phase-7.md#7f-ship-the-review-workflow-and-verify-windows) checks.

### Clean-machine procedure

Use Windows Sandbox (Windows 11 Pro with virtualization enabled), a Hyper-V VM from the Windows 11 evaluation image, or a freshly reset PC. A hosted CI runner is not clean because it ships Visual C++ runtimes and developer tools.

1. Confirm that the machine has no Python and no Visual C++ Redistributable (`HKLM\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64` is absent).
2. Download both release ZIPs and `SHA256SUMS.txt` through a browser so Windows marks them as downloaded. Verify the hashes with `Get-FileHash` and record the SmartScreen prompt for the unsigned launchers.
3. Extract to a path with a space and a non-ASCII character, such as `C:\Users\Test\Masaüstü\Astro Mosaic`.
4. Run `astromosaic-cli.exe --version` and `--help`. Validate and export a mixed FITS and TIFF fixture project to FITS and TIFF, then compare the samples on the development host.
5. Open `AstroMosaic.exe`, check the title version, open the same project, build the preview on CPU and OpenGL, export a photo TIFF, and cancel and retry one export. Without a GPU driver, the OpenGL check exercises the bundled software renderer.
6. If a launcher fails to start, capture missing DLLs with Process Monitor (`NAME NOT FOUND` on `.dll`).
7. Record the OS build, ZIP hashes and results here, then close this check.

### 0.1.0 clean-machine result

Closed on 2026-12-09 for release 0.1.0 (commit `32ddaa86c8fe27d3fe1e2937cc80df46394a235d`). Windows Sandbox on the owner workstation ran Windows 11 Enterprise 24H2, build 26100.10248, with no Python and no Visual C++ Redistributable (`vcruntime140.dll` and `msvcp140.dll` absent from System32). The desktop ZIP SHA-256 is `5220aafc34ce34f288dcbca4ab1718dd41399c477fb1317442f174474640f3a8` and the console ZIP SHA-256 is `76e680a6f1bfa3c769e80fd2b47e77371c5ff974fb6c585c4cf7e0de6bb6d84b`. Both carried a `ZoneId=3` stream, matched `SHA256SUMS.txt` and extracted to `Masaüstü\Astro Mosaic`. The console printed 0.1.0 and its help. It created, validated and exported a mixed FITS and TIFF project. The FITS and TIFF samples, the 4,224-pixel coverage and the WCS were identical to the same exports from the host bundle. The desktop started with the title `Untitled — AstroMosaic 0.1.0` and showed no error dialogs. The frozen desktop probe passed on CPU and OpenGL with the host's numbers. Not covered: the sandbox passes the host RTX 4070 through, so OpenGL without a GPU driver was not tested. The SmartScreen prompt after extracting with Explorer was not exercised either.
