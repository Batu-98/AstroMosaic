# Camera RAW Import Implementation Plan

> **For agentic workers:** Executed with the project's lead and coder workflow ([CLAUDE.md](../../../CLAUDE.md)): the lead writes the tasks marked *(lead)*, agy codes the tasks marked *(agy)* from briefs built on them through the `agy-team` skill, and the lead reviews every diff. agy Neon High also reviews the lead's own tasks before each commit (owner, 2026-12-23): `review.py <changed paths> --brief <task brief>`; the lead confirms each finding before acting on it. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A project uses NEF, ARW and other camera RAW files directly as panels, with values below black kept.

**Architecture:** A new Qt-free reader `astromosaic.io.raw` develops each file once with LibRaw into a `raw-<key>` folder of the decode cache and serves linear sRGB tiles through `PanelSource`. The rest of the application sees a RAW panel as an RGB panel on the 0-65535 scale whose color is known. `TiffPhotoMetadata.raw` carries what cache keys and labels need, because every source wrapper already forwards `photo_metadata`.

**Tech Stack:** Python 3.13, rawpy 0.28 (LibRaw 0.22), numpy, tifffile, PySide6, pytest.

**Spec:** [2026-12-23-raw-import-design.md](../specs/2026-12-23-raw-import-design.md), approved by the owner on 2026-12-23.

## Global Constraints

- Processing and CLI code stay Qt-free. `rawpy` is imported inside functions only, never at module import.
- The original file is never written. GPS, capture time and lens name are never read, stored or logged.
- TIFF, FITS and XISF projects do not change: their cache keys, manifests and pixels stay identical.
- Accepted suffixes, any letter case: `.nef .arw .cr2 .cr3 .dng .raf .orf .rw2 .pef`. Tested cameras: `NIKON D5300`, `ILCE-7R`.
- Self-check limit: the largest of 1% of the mean with the black level included, 4 raw counts and 15% of the pixel noise (measured in Task 2). A development reserves 20 bytes per pixel.
- Errors shown to the user are `ValueError` or `OSError` and name the file. `rawpy.LibRawError` is neither, so the reader converts it.
- Work on branch `raw-import`. Tools run from `.venv\Scripts\`. Scoped tests per task, the full suite once in Task 8. Do not push or merge without the owner's OK.

## Review Focus

1. **A damaged file** (a copy cut off halfway): the message names the file, no cache entry is left, and it is not read as FITS. Task 3, `test_truncated_file_names_the_file_and_leaves_no_entry`.
2. **A folder or file name with Turkish characters:** the panel opens and develops. Task 3, `test_non_ascii_path_opens`.
3. **The same file opened by several threads at once** (sky set, ground set, thumbnails): it is developed once. Task 3, `test_parallel_reads_develop_once`.
4. **A full disk during development:** the job stops with the folder and the space needed, and leaves no partial entry. Task 3, `test_failed_write_reports_folder_and_leaves_no_entry`.
5. **The panel that supplied the as-shot white balance is removed:** the colors stay, because the project stores the values. Task 7, `test_white_balance_survives_removing_its_panel`.

## File Structure

| File | Responsibility |
|---|---|
| Create `src/astromosaic/core/raw.py` | `RawWhiteBalance`, the saved white balance value |
| Create `src/astromosaic/io/raw.py` | Metadata, development, conversion to linear sRGB |
| Create `src/astromosaic/io/raw_source.py` | Developed entries in the cache, `RawTileSource`, `develop_files` |
| Modify `src/astromosaic/io/__init__.py` | Suffixes, dispatch, `clipped_samples` |
| Modify `io/tiff_metadata.py`, `pipeline/photo_color.py`, `pipeline/photo_preparation.py`, `pipeline/mosaic.py`, `pipeline/horizon_gap.py`, `pipeline/enhancement.py`, `pipeline/project_enhancement.py`, `alignment/graph.py` | Pipeline integration |
| Modify `photometry/photo_settings.py`, `storage/project.py`, `cli/project.py` | White balance setting, labels, manifest 22 |
| Modify `ui/project_settings.py`, `ui/project_window.py`, `ui/panel_inspector.py` | Desktop |
| Create `tests/raw_dng.py` | Writes the synthetic Bayer DNG that the tests share |

---

### Task 1: Records, dependency and test file writer *(lead)*

**Files:** Create `docs/adr/0045-camera-raw-import.md`, `tests/raw_dng.py`, `tests/numerical/test_raw_import.py`. Modify `pyproject.toml`, `poetry.lock`, `docs/core_base_update.md` (Section 4), the spec's status line, `progression.md`.

**Interfaces - Produces:**

```python
# tests/raw_dng.py, imported as `from raw_dng import write_dng`, like composition_scene
def write_dng(
    path: Path, mosaic: NDArray[np.uint16], *, model: str = "NIKON D5300",
    make: str = "NIKON CORPORATION", black: tuple[int, int, int, int] = (600, 600, 600, 600),
    white: int = 16383, orientation: int = 1, as_shot: tuple[float, float, float] = (2.0, 1.0, 1.43),
) -> None: ...
```

- [ ] **Step 1:** Add `rawpy (>=0.28,<0.29)` to the main dependencies with Poetry, sync `.venv`, and run `poetry check --lock`. Expected: no error, and only rawpy is new in the lock file.
- [ ] **Step 2:** Write `write_dng` with `tifffile.imwrite(photometric=32803, metadata=None, extratags=...)` and the tags 271, 272, 274, 33421, 33422 (RGGB), 33434 (10 s), 33437 (f/4), 37386 (24 mm), 50706, 50708, 50713, 50714, 50717, 50728 and 50778. LibRaw takes the matrix and daylight values from the D5300 name; another name gives a zero matrix.
- [ ] **Step 3:** Test that `rawpy` reads a written file: size 96 x 64, black 600, white 16383, nonzero `rgb_xyz_matrix`, and `sizes.flip` 6 for orientation 6. Run it. Expected: PASS.
- [ ] **Step 4:** ADR-0045 records approach A, the pedestal, `HighlightMode.Ignore`, the per-user cache and the LibRaw license choice (LGPL-2.1). Change plan Section 4 as the spec's Section 11 lists: clipped pixels stay valid, daylight is the default, GPS, time and lens are left out. Mark the spec approved.
- [ ] **Step 5:** Commit `Add rawpy and record the camera RAW decision`.

### Task 2: Metadata and development *(lead)*

**Files:** Create `src/astromosaic/core/raw.py`, `src/astromosaic/io/raw.py`. Test: `tests/numerical/test_raw_import.py`.

**Interfaces - Produces:**

```python
# core/raw.py
@dataclass(frozen=True, slots=True)
class RawWhiteBalance:
    multipliers: tuple[float, float, float]  # red, green, blue; finite, positive, smallest is 1
    camera: str  # model the values belong to
    panel: str   # file name they came from, shown to the user

# io/raw.py
type Triple = tuple[float, float, float]
TESTED_CAMERAS = frozenset({"NIKON D5300", "ILCE-7R"})
DEVELOPMENT_BYTES_PER_PIXEL = 20

@dataclass(frozen=True, slots=True)
class RawInfo:
    width: int; height: int           # after the camera's rotation
    make: str | None; camera: str | None
    seconds: float | None; f_number: float | None; iso: float | None
    focal_length_mm: float | None
    daylight: Triple                  # smallest is 1
    as_shot: Triple | None            # smallest is 1
    camera_to_srgb: tuple[Triple, Triple, Triple]

@dataclass(frozen=True, slots=True)
class RawLevels:
    black: Triple; white: int; multipliers: Triple  # multipliers: largest is 1

def read_raw_info(path: Path) -> RawInfo: ...
def development_version() -> str: ...  # "raw-v1|rawpy 0.28.0|libraw 0.22.2"
def develop(path: Path) -> tuple[NDArray[np.uint16], RawLevels]: ...
def to_linear_srgb(
    stored: NDArray[np.uint16], levels: RawLevels, white_balance: Triple,
    camera_to_srgb: tuple[Triple, Triple, Triple],
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]: ...  # pixels, clipped
```

- [ ] **Step 1: Write the failing tests.** `noisy(mean, sigma=60)` is a 256 x 384 mosaic of black + Gaussian noise with a fixed seed.

```python
def test_info_gives_size_after_rotation_and_exposure(tmp_path):   # orientation 6, 96 x 64 mosaic
    assert (info.width, info.height) == (64, 96)
    assert (info.camera, info.seconds, info.f_number, info.focal_length_mm) == ("NIKON D5300", 10, 4, 24)
    assert min(info.daylight) == 1 and info.daylight[0] == pytest.approx(2.393, abs=1e-3)

def test_values_below_black_survive(tmp_path):                    # noisy(40)
    raw = stored * levels.white / (65535 * np.array(levels.multipliers)) - levels.black
    np.testing.assert_allclose(raw.mean((0, 1)), 40, atol=1.5)
    assert (raw < 0).mean() > 0.1 and (stored == 0).mean() < 1e-4

def test_black_level_per_channel(tmp_path):                       # black=(600, 610, 620, 640)
    assert levels.black == (600, 615, 640)                        # greens averaged; means as above

def test_rotation_moves_the_bright_corner(tmp_path):              # bright top-left block
    # orientation 6: bright block at the top right; orientation 8: at the bottom left

def test_neutral_stays_neutral_and_clipped_is_white():
    # raw proportional to 1 / white_balance -> equal R, G, B within 1e-3 relative
    # every channel at the sensor limit -> 65535 +/- 1 in R, G, B, clipped True
    # as-shot and daylight both reach 65535 from the same saturated raw values

def test_only_green_saturated_is_clipped(tmp_path):               # flat patch: green 16383, red and blue 3000
    # to_linear_srgb(develop(...)) flags the inside of the patch and nothing far from it

def test_dark_panel_passes_and_lost_black_is_refused(tmp_path, monkeypatch):
    develop(dark)                                                 # noisy(10): accepted, also with black 0
    # postprocess patched to use user_black=600 -> ValueError matching "black level"

@pytest.mark.parametrize("case", ["unknown matrix", "garbage", "empty"])
def test_unusable_files_are_refused_by_name(case, tmp_path):
    with pytest.raises(ValueError, match="panel.dng"): read_raw_info(path)
```

- [ ] **Step 2:** Run `pytest tests/numerical/test_raw_import.py -q`. Expected: the new tests FAIL on the missing module.
- [ ] **Step 3: Implement `read_raw_info`.** rawpy decodes the sensor data before it gives the matrix, the multipliers or the exposure (0.34 s for the NEF), so cache the result in the process by resolved path, size and modification time. The full check then runs when a file is added and also finds truncated files. Make and Model come from tifffile's first page, `None` when tifffile cannot read the file. Refuse with a reason when `raw_type` is not `Flat`, `num_colors` is not 3, `color_desc` is not `b"RGBG"`, or the matrix is zero. Zero ISO, aperture, time or focal length becomes `None`. The matrix is `inv(row_normalized(rgb_xyz_matrix[:3] @ XYZ_FROM_SRGB))` in float64.
- [ ] **Step 4: Implement `develop` and `to_linear_srgb`** with the recipe and formula of spec Section 5: AHD, `output_color=raw`, `output_bps=16`, `gamma=(1, 1)`, `no_auto_bright=True`, `adjust_maximum_thr=0`, `user_wb` = daylight with green repeated, `HighlightMode.Ignore`, `user_black=0`, `user_sat=white`, default flip. Read the levels after unpacking and before `postprocess`. A pixel is clipped when any channel reaches 99.9% of the ceiling before the matrix. Without that margin, rounding hides pixels where only green is saturated: 17% of the 437 such pixels in the test NEF. The self-check:

```text
half     = central half of the mosaic (rows h/4..3h/4, columns w/4..3w/4)
clipped  = maximum_filter(half >= white, size=7)
turn     = {0: 0, 3: 2, 5: 1, 6: 3}[flip]            # np.rot90 steps into the developed frame
skip the check when more than half of the block is clipped
expected = mean of the unclipped mosaic samples per color (greens together)
actual   = mean of raw[c] = D * W / (65535 * m[c]) over the same unclipped pixels
noise    = 1.4826 / sqrt(2) * median |mosaic[row + 6] - mosaic[row]| per color
refuse when any |actual - expected| > max(0.01 * expected, 4, 0.15 * noise)
```

- [ ] **Step 5:** Run the tests. Expected: PASS. Then compare one NEF and one ARW with their mosaics in a local test marked to skip without `data/`: center and corner means within 1.5% after black subtraction, at most 0.01% zeros, and every mosaic site at the white level flagged as clipped. Expected: about 0.9%, as in the spec.
- [ ] **Step 6:** Commit `Develop camera RAW files with values below black`.

### Task 3: Developed entries, tile source and opening *(lead)*

**Files:** Create `src/astromosaic/io/raw_source.py`. Modify `src/astromosaic/io/__init__.py`, `src/astromosaic/io/tiff_metadata.py`, `src/astromosaic/io/decode_cache.py` (`trim`). Test: `tests/numerical/test_raw_source.py`.

**Interfaces - Consumes:** Task 2. **Produces:**

```python
# io/tiff_metadata.py
@dataclass(frozen=True, slots=True)
class RawOrigin:
    entry: str      # "raw-<32 hex digits>", the folder in the decode cache
    settings: str   # development_version() and the multipliers in use, for cache keys
    tested: bool
# TiffPhotoMetadata gains the last field: raw: RawOrigin | None = None

# io/__init__.py
RAW_SUFFIXES: frozenset[str]
def open_panel(path, *, ..., raw_white_balance: RawWhiteBalance | None = None): ...
def clipped_samples(source: PanelSource, region: Region) -> NDArray[np.bool_] | None: ...

# io/raw_source.py
class RawTileSource:  # PanelSource
    def clipped_samples(self, region: Region) -> NDArray[np.bool_]: ...
def open_raw_panel(
    path: Path, *, max_tile_bytes: int, sky_mask: Path | None,
    white_balance: RawWhiteBalance | None,
) -> AbstractContextManager[RawTileSource]: ...
def develop_files(paths: Sequence[Path], working_bytes: int, context: JobContext) -> None: ...
```

Decisions:

- Descriptor: `channel_layout="rgb"`, `bitpix=-32`, no unit, WCS or ICC. Header: `FOCALLEN`, `INSTRUME`, then `add_catalog_pixel_size`. Metadata: `uint16_rgb=True` (it means RGB on the 0-65535 scale), `exif_srgb=False`, exposure with make and model casefolded as for TIFF.
- `white_balance` applies only when its `camera` equals the file's model; otherwise daylight.
- Entry folder: `pixels.npy` (uint16) and `entry.json` with schema, size, `RawLevels` and `RawInfo`. When the entry exists, opening reads `RawInfo` from it and does not call LibRaw. The key hashes resolved path, size, modification time and `development_version()`. Publish as `DecodeCache._build_group` does (`.part` folder, then rename) and touch `entry.json` on each open.
- `DecodeCache.trim` deletes a folder in place today. With an open memory map on Windows that removes `entry.json` and leaves `pixels.npy` (checked). Rename the folder to a `.part` name first and skip it when the rename fails, as `EnhancementCache.trim` does.
- Nothing is developed on open. The first `read_tile` finds or builds the entry. One process-wide lock runs these lazy developments one at a time.
- `develop_files` prepares missing entries ahead: up to five at once while their 20 bytes per pixel fit `working_bytes`. It checks for cancellation before each file and reports `Developing camera RAW 3 of 23` through `on_stage`. It raises when one file alone does not fit, naming the MiB needed, also when the cache is off. With the cache off it develops nothing.
- Cache off: the entry goes to a `tempfile` folder with the prefix `astromosaic-raw-`, removed when the panel closes. Release the memory map first; Windows cannot delete a mapped file.

- [ ] **Step 1: Write the failing tests** (cache folder from `ASTROMOSAIC_DECODE_CACHE` in `tmp_path`, a counter patched around `develop`).

```python
def test_opening_develops_nothing(): ...           # with open_panel(...): developed == 0
def test_tiles_match_the_whole_frame(): ...        # read_tile(region, halo=2) equals the slice; float32
def test_second_open_reuses_the_entry(): ...       # developed == 1 after two opens; the second, with the
                                                   # process cache cleared, does not call read_raw_info
def test_changed_file_develops_again(): ...        # rewritten with another mtime: developed == 2
def test_white_balance_changes_settings_not_entry(): ...  # raw.entry equal, raw.settings differ
def test_other_camera_keeps_daylight(): ...        # camera="ILCE-7R" on a D5300 file: same pixels
def test_cache_off_uses_a_temporary_folder(): ...  # equal pixels; no astromosaic-raw-* folder after close
def test_trim_keeps_raw_entries_within_the_limit(): ...   # DecodeCache.trim() leaves raw-<key>
def test_trim_leaves_an_open_entry_whole(): ...    # limit 0, not in keep, panel open: both files stay;
                                                   # closed: the folder goes. Also for a level entry
def test_develop_files_reports_cancels_and_checks_memory(): ...
    # stages "Developing camera RAW 1 of 2", "... 2 of 2"; cancelled before file 2: one entry
    # working_bytes=1000 -> ValueError with the file name and "MiB"
def test_upper_case_suffix_opens_and_tiff_is_unchanged(): ...
def test_truncated_file_names_the_file_and_leaves_no_entry(): ...
def test_non_ascii_path_opens(): ...               # "dsç_ışık.dng"
def test_parallel_reads_develop_once(): ...        # 8 threads, two sources of one file
def test_failed_write_reports_folder_and_leaves_no_entry(): ...  # np.save patched: OSError(ENOSPC)
```

- [ ] **Step 2:** Run `pytest tests/numerical/test_raw_source.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement `raw_source.py`, the dispatch and `clipped_samples` (it calls the source's own method when it has one, else returns `None`). `_ContentSelectedSource` forwards the method.
- [ ] **Step 4:** Run the new tests with `test_decode_cache.py`, `test_fits.py` and `tests/integration/test_tiff_optics.py`. Expected: PASS.
- [ ] **Step 5:** Commit `Open camera RAW files as panels`.

### Task 4: Pipeline integration *(lead)*

**Files:** Modify the pipeline files in the table above and `storage/project.py` (`_PanelInputs`, `inspect_project_panel`). Test: `tests/numerical/test_raw_pipeline.py`.

**Interfaces - Consumes:** `RawOrigin`, `clipped_samples`, `develop_files`, `open_panel(raw_white_balance=...)`. **Produces:** `raw_white_balance: RawWhiteBalance | None = None` on the five functions in `pipeline/mosaic.py` that take `photo_inputs`; the same key in `_PanelInputs`; `open_raw(panel, max_tile_bytes, white_balance=None)`; `entry_key(..., raw_settings: str | None = None)`.

- [ ] **Step 1: Write the failing tests.** The reference is a uint16 TIFF holding the same linear values, rounded, with the profile `linear-srgb` assigned. The scene for that comparison stays above black and below clipping, because the TIFF cannot hold other values.

```python
def test_raw_resolves_to_camera_raw_for_every_assignment(): ...
    # auto, srgb and icc assignments all give PhotoColor("linear-srgb", "camera-raw")
def test_raw_and_linear_tiff_render_alike(): ...   # preview and photo export, difference <= 1 / 65535
def test_scientific_render_accepts_raw(): ...      # render_project to an RGB TIFF
def test_photometry_excludes_clipped_stars(): ...  # read_photometry_tile invalid around a clipped star,
                                                   # also through a sky mask and a gap-filled source
def test_white_balance_rebuilds_levels_not_the_development(): ...
def test_enhancement_key_follows_raw_settings(): ...  # changes with white balance; TIFF key equals a
                                                      # literal recorded before this task
def test_cache_keys_of_tiff_panels_are_unchanged(): ...  # decode_settings literals, photo and linear
def test_enhanced_panels_are_not_developed(): ...
def test_panel_label_names_the_camera_state(): ...
    # "Camera RAW (linear)" / "Camera RAW (linear), camera not tested" /
    # "Camera RAW (linear), unknown camera, not tested"
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `resolve_photo_profile` returns the camera RAW color first when `metadata.raw` is set. The preview gate in `prepare_panels` also opens for a RAW source.
  - `PhotoTileSource.decode_settings` and `_decode_settings` append `raw.settings` only when `raw` is set.
  - `_read(photometry=True)` uses `clipped_samples` and falls back to the `== 65535` test. `GapFilledSource` forwards the method. `EnhancedPanelSource` does not, so an enhanced panel is never developed for it.
  - `_decoded_panels` adds each panel's `raw.entry` to the names that `trim` keeps, before the branches that skip a panel.
  - `_open_sky_mosaic` calls `develop_files` for the RAW paths without an enhancement before `_fit_gap_models`. The panel graph in `alignment/graph.py` does the same before feature detection.
  - The three `open_panel` calls in `mosaic.py` and `open_raw` pass the white balance. Align, thumbnails and masks stay on daylight, so a white balance change leaves the alignment valid.
- [ ] **Step 4:** Run the new tests with `test_mosaic.py`, `test_enhancement.py`, `test_photo_corrections.py`, `test_horizon_gap.py` and `test_decode_cache.py`, in parallel processes. Expected: PASS.
- [ ] **Step 5:** Commit `Render, align and enhance camera RAW panels`.

### Task 5: CLI and the real sets *(lead)*

**Files:** Modify `src/astromosaic/cli/project.py` (`_create`), `src/astromosaic/cli/__init__.py` (`inspect`). Test: `tests/integration/test_raw_project.py`.

- [ ] **Step 1: Write the failing tests.** `inspect x.dng --json` reports `camera_model`, focal length and `"camera_raw": true`; the key is absent for a TIFF. `project create` with an unusable RAW file exits nonzero, names the file and writes no project. A RAW project saved without a white balance has the same manifest version as the TIFF project.
- [ ] **Step 2:** Run (FAIL), implement (`_create` opens each RAW path with `open_panel` before adding it), run (PASS). Commit `Accept camera RAW panels in the CLI`.
- [ ] **Step 3: Run both real sets** from new projects in `output/raw-import/`, with the commands in [regression-set.md](../../regression-set.md), once from the RAW files and once from the prepared TIFFs. Record size, orientation, exposure and focal length of all 28 files, SHA-256 before and after, development time per file and in total (limit 30 s for `panaroma1`), a second open with 0 developments, linked panels RAW against TIFF, and peak memory.
- [ ] **Step 4: Repeat the Q-075 measurement** on the RAW panels with the scripts in `output/r5b-spike/`, unchanged except for the project path. Record the corner residual per color beside the TIFF values. Do not change the vignetting model.
- [ ] **Step 5:** Record the results in `progression.md` and Q-075, and commit. If a limit in spec Section 9 fails, stop and report before Task 6.

### Task 6: Desktop panels *(agy)*

**Files:** Modify `ui/project_settings.py`, `ui/project_window.py`. Test: `tests/integration/test_raw_desktop.py`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_file_dialog_and_drop_accept_raw(): ...
    # PANEL_FILES == "Image panels (*.fits *.fit *.fts *.tif *.tiff *.xisf *.nef *.arw *.cr2 *.cr3
    #                 *.dng *.raf *.orf *.rw2 *.pef);;All files (*)"; _PANEL_SUFFIXES >= RAW_SUFFIXES
def test_adding_an_unusable_raw_file_is_refused(): ...  # through the dialog path: message names the file,
                                                        # the project has no new panel
def test_raw_panel_profile_is_fixed(): ...
    # PanelSettings of a RAW panel: the profile field shows "Camera RAW (linear)", disabled;
    # accepting keeps panel.photo_profile unchanged; a TIFF panel's field is as before
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Build both suffix lists from `RAW_SUFFIXES`. `_add` sends a selection that contains a RAW file through `PanelIntakeJob`, as a drop does; other selections stay as they are. The drop message becomes "Drop an AstroMosaic project or FITS, TIFF, XISF or camera RAW panels." The source color label comes from `photo_color_hint` (Task 4).
- [ ] **Step 4:** Run the new tests with `test_desktop_project.py` and `test_panel_inspection.py`. Expected: PASS. Commit `Add camera RAW panels in the desktop`.

### Task 7: White balance choice *(lead: model and manifest; agy: CLI and desktop)*

**Files:** Modify `photometry/photo_settings.py`, `storage/project.py`, `cli/project.py`, `ui/project_settings.py`, `ui/panel_inspector.py`. Test: `tests/integration/test_raw_white_balance.py`.

**Interfaces - Produces:**

```python
# photo_settings.py: PhotoSettings gains the last field raw_white_balance: RawWhiteBalance | None = None
def raw_white_balance_note(settings: PhotoSettings, camera: str | None) -> str: ...
# "Daylight" / "As shot, from DSC07217.ARW" / "Daylight (the as-shot values are from another camera)"

# io/raw.py; ValueError when the file has no as-shot values or no camera model
def as_shot_white_balance(path: Path) -> RawWhiteBalance: ...
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_manifest_22_only_with_a_white_balance(): ...
    # saved: data["version"] == 22 and data["photo"]["raw_white_balance"] ==
    #   {"multipliers": [...], "camera": "NIKON D5300", "panel": "a.dng"}; round trip is equal
    # None: version and "photo" block as before; version 21 with the key: ValueError
def test_render_uses_the_saved_white_balance(): ...  # photo, preview and scientific renders all change;
                                                     # sky and ground sets agree; alignment stays current
def test_enhanced_raw_panel_becomes_stale(): ...
def test_white_balance_survives_removing_its_panel(): ...
def test_cli_white_balance(): ...                    # --raw-white-balance as-shot:2, then daylight;
                                                     # as-shot:9 and a TIFF panel are refused
def test_desktop_choice(): ...                       # hidden without RAW panels; lists "Daylight" and
                                                     # "As shot, from panel N (name)"; undo restores
```

- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3 (lead):** Add the setting, `_RAW_SCHEMA_VERSION = 22`, encoding, decoding and the value in both `_PanelInputs` builders. Run the first four tests. Expected: PASS. Commit `Save a white balance for camera RAW panels`.
- [ ] **Step 4 (agy):** Add `--raw-white-balance` to `_add_photo_options`, the combo box to the Photo tab of `ProjectSettings` and the note to the panel inspector. Keep a saved choice whose panel is gone as its own entry, "As shot, from DSC07217.ARW". Run all tests of this task with `test_project.py` and `test_preview_settings_panel.py`. Expected: PASS. Commit `Choose the camera RAW white balance`.

### Task 8: Package, acceptance and beta *(lead)*

**Files:** Modify `packaging/build-windows.ps1`, `packaging/write-windows-notices.py`, `packaging/check-windows-cli.py`, `docs/guide.md`, `docs/windows-release.md`, `pyproject.toml`, the records.

- [ ] **Step 1:** Add `rawpy` to the build script's import check. In the notices script add `vcomp140` to `MICROSOFT_RUNTIME` and a LibRaw section for both bundles: used under LGPL-2.1 as the unmodified `raw_r.dll`, replaceable, with the source link for the bundled LibRaw version. Read the wheel's `LICENSE.LibRaw` for further notices it requires. Add a notices test beside the existing ones, or in `tests/portability` when there are none.
- [ ] **Step 2:** Run the full test suite split into parallel parts, `ruff check`, `ruff format --check` and `mypy`. Expected: no failure.
- [ ] **Step 3:** Export both real sets from the desktop and the CLI, then again from the CLI after deleting the test cache. Expected: bit-identical pixels.
- [ ] **Step 4:** Document RAW import, the cache size and the white balance choice in `docs/guide.md`. Update Q-009, Q-075, `core_base_update.md` and `progression.md`. Commit.
- [ ] **Step 5:** Build beta `0.5.0b1` with the `windows-beta-handoff` skill. Open one NEF and one ARW with the packaged CLI and desktop, and check the notices folder.
- [ ] **Step 6:** Give the owner the beta and the RAW and TIFF exports of both sets for the comparison by eye (spec Section 9, item 7). Ask before merging into `main` or pushing.
