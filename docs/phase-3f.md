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

### 0.1.0 published-release recheck (2026-12-11): blocked by Smart App Control

On 2026-12-11 the check was repeated on the published GitHub release `v0.1.0` in Windows Sandbox on the owner workstation (host Windows 11 Pro 10.0.26300). The sandbox ran Windows 11 Enterprise 24H2, build 26100.10248, with no Python, no Visual C++ Redistributable key and no `vcruntime140.dll` or `msvcp140.dll` in System32.

- **Hashes:** The desktop ZIP the owner downloaded with a browser and the console ZIP fetched with `gh release download` both match the release `SHA256SUMS.txt` (`5220aafc…f3a8` and `76e680a6…6d84b`, as above).
- **Mark of the Web:** The owner's desktop ZIP carries `ZoneId=3` with the release page as referrer, and the stream survived the copy into the sandbox. The console ZIP and `SHA256SUMS.txt` came through `gh` and had no stream on the host; the console ZIP's `ZoneId=3` inside the sandbox was written by the check script. `Expand-Archive` did not carry the stream onto the extracted executables.
- **Extraction:** Both ZIPs extracted to `C:\Users\WDAGUtilityAccount\Masaüstü\Astro Mosaic` in about 50 s. The desktop bundle contains `_internal\PySide6\opengl32sw.dll`.
- **Launch: failed.** Every start of `astromosaic-cli.exe`, `AstroMosaic.exe` and the frozen desktop probe was refused with "An Application Control policy has blocked this file". The Code Integrity log shows events 3033 and 3077 (the file "did not meet the Enterprise signing level requirements") under policy `{0283ac0f-fff1-49ae-ada1-8a933130cad6}`, each followed by event 3118 "Smart App Control Block Details". Inside the sandbox `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy\VerifiedAndReputablePolicyState` is 1 (Smart App Control on); on the host it is 0. The block repeated in three configurations: vGPU and networking disabled, vGPU disabled with networking, and the default configuration of the 2026-12-09 run (host RTX 4070 passed through, networking on). No missing DLL or dependency error was reached.
- **Not reached:** `--version`, `--help`, the FITS and TIFF exports, the desktop title, and the CPU and software OpenGL probes. Host reference exports from the same v0.1.0 console package were made (4,224 covered pixels for FITS and TIFF), but there was no sandbox export to compare them with.

Conclusion: the unsigned 0.1.0 launchers do not start on a fresh Windows 11 installation with Smart App Control on, and Smart App Control offers no per-app override. The 2026-12-09 pass ran on the same sandbox build; its Smart App Control state was not recorded, so why it was not blocked then is unknown. A rerun with Smart App Control off was not possible: the Windows Security app does not open inside the sandbox, so it could not be turned off there by hand, and the scripted change was not run. The no-GPU OpenGL path stays untested. Follow-up in [Q-065](../questions_open_topics.md#q-065---smart-app-control-blocks-the-unsigned-windows-launchers).
