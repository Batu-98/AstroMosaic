# AstroMosaic

Free, open-source mosaic software for nightscape and deep-sky astrophotography on Windows. Stitch Milky Way panoramas over a foreground, or deep-sky panels, from camera RAW files or calibrated FITS, TIFF and XISF files. The sky is aligned by its stars against a built-in star catalog, so wide-field panels need no external plate solver, and the ground by its features, as separate layers, with a GPU preview.

**[Download AstroMosaic 0.4.0 for Windows 11 x64](https://github.com/Batu-98/AstroMosaic/releases/latest)** · [Beta 0.5.0b6 with camera RAW import](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.5.0b6) · [User guide](docs/guide.md) · [Report an issue or ask a question](https://github.com/Batu-98/AstroMosaic/issues)

## Install

1. Download `AstroMosaic-<version>-windows-x64.zip` from the [latest release](https://github.com/Batu-98/AstroMosaic/releases/latest) and, optionally, check it against `SHA256SUMS.txt`.
2. Extract the whole folder and open `AstroMosaic.exe`. A command-line version is in the separate `astromosaic-cli` ZIP.
3. Nothing else is needed for nightscapes: the star catalog comes with the app. Install [ASTAP](https://sourceforge.net/projects/astap-program/) and a star database only for narrow deep-sky fields (panels under about 8° across).

The builds are not code-signed yet. SmartScreen may show "Windows protected your PC": choose **More info › Run anyway**. On Windows 11 with **Smart App Control** turned on, Windows blocks unsigned apps and AstroMosaic does not start. [Details](docs/guide.md#quick-start)

## What it does

- **Guided flow:** add panels, Align, preview and export, in the desktop or with `astromosaic mosaic <project>`.
- **Built-in wide-field star catalog:** Gaia DR4 and Hipparcos, 474,790 stars to magnitude G 10, with a four-star pattern index. Panels 8° and wider are placed on the sky in under a second each, with no ASTAP install.
- **Sky + Ground:** automatic sky masks, star-linked sky and feature-linked ground on one camera model, ground offset and exposure, two-layer composition.
- **Alignment you can rescue:** manual star or ground control points when an automatic link fails, and lens groups.
- **Projections:** TAN, ZEA, stereographic, equirectangular, cylindrical equal area, Mercator and Panini, with drag-to-rotate, rulers and guides.
- **Seams and tone:** joint tonal correction and feathered blending.
- **Optional RC Astro enhancement:** run BlurXTerminator and NoiseXTerminator on the panels before Align, through your own installed and licensed RC Astro command-line tool. AstroMosaic does not include it and works fully without it. [Setup](docs/guide.md#enhance-panels-with-rc-astro-optional)
- **Science-friendly output:** float32 FITS, TIFF and XISF exports with WCS, and photos as TIFF, PNG, JPEG or FITS.

Feedback from real panorama sets is the most useful help right now: open an issue with what worked and what did not.

## Support the Work

If AstroMosaic helps with your mosaics, you can support its development with a coffee. [Buy Me a Coffee](https://buymeacoffee.com/batuhanozmen)

## License

AstroMosaic is open source under the GNU General Public License version 3 (`GPL-3.0-only`). [Full license](LICENSE) The bundled star catalog is data under CC BY-NC 3.0 IGO (credit: ESA, Gaia DPAC), see `catalog/LICENSE-DATA.txt`.

## Run From Source

Windows 11 x64 is the tested platform.

[Desktop setup](docs/guide.md#run-the-desktop-app) · [CLI setup](docs/guide.md#run-the-headless-cli) · [Full guide](docs/guide.md)

## Key Capabilities & Processing Highlights

- **Camera RAW Import:** Develops NEF, ARW and other RAW files once into linear RGB with LibRaw, without a separate RAW converter ([Camera RAW panels](docs/guide.md#camera-raw-panels)).
- **Linear Multi-Format Support:** Ingests and exports monochrome FITS, linear 16-bit and 32-bit mono/RGB TIFF, and uncompressed XISF, preserving float32 intensity values, validity masks, and world coordinate system (WCS) metadata ([FITS and TIFF workflow](docs/adr/0006-dual-fits-and-tiff-workflow.md), [XISF interchange](docs/phase-5a.md)).
- **Astrometric Plate Solving:** Wide-field panels are matched first against the built-in catalog's four-star patterns and accepted only above a log-odds threshold against chance matches ([R8 design](docs/superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md)). Narrower panels use offline blind solving via local ASTAP (`astap_cli.exe`) with automatic database resolution and polynomial distortion (SIP) correction, with fallback to local Gaia DR3 catalogs ([Phase 3.6 results](docs/phase-36-results.md)).
- **Sky + Ground Composition:** Aligns the sky by star links and the ground by feature links on one camera sphere model, with automatic sky masks, a guided flow from import to export, manual control points for panels that do not link and lens groups ([nightscape plan](docs/core_base_update.md), [user guide](docs/guide.md)).
- **Sky Projections & Band Separation:** Projects sky mosaics onto seven grids, from gnomonic (TAN) and zenithal equal area (ZEA) to Mercator and Panini, with relative star flux scaling, background gradient leveling, and band-specific multi-filter extraction ([ZEA workflow](docs/phase-5b.md), [Per-band workflow](docs/phase-5c.md)).
- **Dual Presentation Surfaces:** Provides an interactive PySide6 graphical interface with GPU (OpenGL) and CPU preview modes, stretch functions, and an embedded Command Panel, alongside a standalone CLI for headless batch execution ([Guide](docs/guide.md)).

## System Design & Processing Pipeline

- **Strict Layer Decoupling:** Numerical algorithms, geometric transformations, and batch pipelines are completely independent of Qt and graphical display contexts. The UI layer purely orchestrates and visualizes engine tasks.
- **Non-Destructive Operations:** Original calibrated panels are treated as read-only. Transformations, background corrections, solved WCS headers, and mask edits are stored separately in project manifests until the final export.
- **Bounded Resource Streaming:** Large mosaics are rendered in streamed memory tiles with explicit buffer budgets, avoiding full-image intermediate allocations and preventing out-of-memory failures.
- **Responsive Background Execution:** Intensive numerical workloads run on worker threads off the main UI loop, ensuring smooth interface interaction, live progress reporting, and safe task cancellation.

## Codebase Organization & Directory Layout

- `src/astromosaic/`: Primary Python source package.
  - `astrometry/`: Built-in star catalog and pattern index, local ASTAP integration, Gaia query adapters, and WCS extraction routines.
  - `cli/`: Headless CLI command structure, option parsers, and command dispatchers.
  - `core/`: Fundamental data types, project models, and coordinate definitions.
  - `geometry/`: Astrometric projection models, distortion calculators, and coordinate transforms.
  - `io/`: Scientific image format adapters (FITS, TIFF, XISF, camera RAW) and metadata extractors.
  - `photometry/`: Star flux measurements, background gradient estimation, and relative gain fitting.
  - `pipeline/`: Mosaic assembly engines, tile-based processors, and export builders.
  - `resampling/`: Reprojection algorithms, interpolation kernels, and blend weight calculations.
  - `storage/`: Project file serialization (`.astromosaic`) and cache management.
  - `ui/`: PySide6 desktop application, OpenGL viewports, property dialogs, and embedded command console.
- `tests/`: Automated test suite covering unit tests, numerical contracts, offscreen GUI probes, and regression fixtures.
- `docs/`: Technical documentation, architectural decision records (`docs/adr/`), user instructions (`docs/guide.md`), and delivery phase reports.
- `packaging/`: PyInstaller specification files, build automation scripts, and license notices for Windows executables.
- `data/` & `output/`: Local git-ignored workspaces for input observation panels, intermediate caches, and exported mosaics.

## Astronomical Reference Data & Solving Engines

- **Built-in Star Catalog:** A separately licensed data component in `catalog/` beside the launchers: Gaia DR4 `gaia_source` to G 10 plus Hipparcos new-reduction bright stars, 12.5 MB, built reproducibly by `tools/build_star_catalog.py` from the ESA Gaia archive; `manifest.json` records the queries, epochs and file hashes. License CC BY-NC 3.0 IGO, credit "ESA, Gaia DPAC"; it is not covered by the GPL.
- **ASTAP Solving System:** Connects to a locally installed ASTAP executable (`astap_cli.exe`) alongside standard star database files (e.g. D05, D20, D50, or H18/H17). Provides fast offline field identification, optical scale recovery, and SIP distortion verification within configurable time limits.
- **Gaia DR3 Star Catalogs:** Supports offline Gaia DR3 binary files through the optional `seiza` component for high-precision astrometric reference validation.
- **Testing & Verification Data:** Synthetic fixtures in `tests/fixtures/` provide analytical ground truth for automated testing, while real observational datasets validate large-scale mosaics and terrain registrations.

## Package Ecosystem & Dependency Specifications

- **Python Runtime:** Managed via [Poetry](https://python-poetry.org/) and pinned in [poetry.lock](poetry.lock), targeting CPython 3.13 on Windows 11 x64.
- **Core Scientific Stack:**
  - `numpy` (>=2.0) and `scipy`: Fundamental numerical algorithms and spatial computations.
  - `astropy` and `reproject`: Astronomical coordinates, WCS handling, and image reprojection.
  - `sep`: Source extraction and stellar photometry.
  - `rawpy` (LibRaw): Camera RAW decoding and demosaicing.
  - `tifffile` and `imagecodecs`: High-performance scientific TIFF decoding and encoding.
- **Optional Feature Extras:**
  - `desktop`: PySide6-Essentials for the graphical user interface.
  - `gaia`: `seiza` for local Gaia DR3 database access.
- **Development Tooling:**
  - `dev` group: `pytest` (test harness), `ruff` (linter/formatter), `mypy` (strict type analysis), and `fitsio`.
  - `build` group: `pyinstaller` for assembling standalone binaries.

## Developer Environment & Quality Verification

1. **Initialize the Environment:**
   ```powershell
   poetry env use 3.13
   poetry sync --only main -E desktop
   ```

2. **Run Quality & Linting Checks:**
   ```powershell
   poetry check --lock
   poetry run ruff check src tests
   poetry run mypy
   ```

3. **Execute Test Suite & Probes:**
   ```powershell
   poetry run pytest
   poetry run python -m astromosaic smoke --spawn
   poetry run python -m astromosaic.ui.viewport_probe --backend gpu
   poetry run python -m astromosaic.ui.viewport_probe --backend cpu
   ```

## Portable Distribution & Release Bundling

- **Self-Contained Windows Executables:** PyInstaller scripts package the desktop and CLI applications into standalone portable bundles under `dist/AstroMosaic-<version>-windows-x64/` and `dist/astromosaic-cli-<version>-windows-x64/`.
- **Runtime Isolation:** Each distribution includes an internal Python environment (`_internal/`), precluding the need for external runtime installations on target machines.
- **Build Provenance & Verification:** Generated packages produce a `BUILD-INFO.json` file recording the Git commit hash, build timestamp, and launcher SHA-256 checksums.
- **Release Guidelines:** Refer to the [Windows Release Guide](docs/windows-release.md) for complete packaging steps and redistribution checklist requirements.
