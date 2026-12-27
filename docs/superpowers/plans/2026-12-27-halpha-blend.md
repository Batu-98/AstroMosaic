# H-alpha Blend in Mosaic Projects Implementation Plan

> **For agentic workers:** Executed with the project's lead and coder workflow ([CLAUDE.md](../../../CLAUDE.md)): the lead writes the tasks marked *(lead)*, agy codes the tasks marked *(agy)* from briefs built on them through the `agy-team` skill, and the lead reviews every diff. agy Neon High also reviews the lead's own tasks before each commit. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user marks H-alpha frames in an ordinary mosaic project and adds their light to the red channel with an adjustable strength, in the preview, the desktop export and the CLI.

**Architecture:** H-alpha panels join Align but stay out of the color picture. Each whole frame is fitted once against the color picture; a second tiled mosaic then renders the H-alpha layer next to every color tile. One blend function adds the layer to red after the gains and neutral shadows and before the levels.

**Tech Stack:** Python 3.13, NumPy, SciPy, OpenCV, PySide6, pytest. No new dependency.

**Spec:** [Design, Section 5.5](../specs/2026-12-25-panorama-reference-design.md#55-h-alpha-blend) with the [trial](../specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27), and [ADR-0056](../../adr/0056-halpha-layer.md).

## Global Constraints

- Projects without a marked panel, and exports at strength 0, give files and alignment reports identical to today's.
- Green, blue and the ground keep their values before the levels at any strength. Red never falls and never passes `white` because of the blend.
- `core`, `io`, `photometry`, `pipeline` and `cli` stay Qt-free. Numerical code does not go into widgets.
- The fit always uses the whole H-alpha frame. It never sees the view, a crop, a tile or a detail window, and it reads the same reduced cache levels for previews and exports, so both get the same numbers.
- Values: fit clipping +2 and -3 robust sigma, 20 rounds; fit grid 3,000 px along the frame diagonal with 8 × 8 block medians; star window 7 and smoothing sigma 2.5 pixels of the H-alpha frame; star hit 3 sigma, color star 5 sigma. *Strength* 0 to 100 %, default 50; *Noise threshold* 0 to 5 in steps of 0.5, default 1; *Star light* -100 to 100, default 0.
- UI names, exactly: `H-alpha`, `Strength`, `Noise threshold`, `Star light`, `Show H-alpha only`.
- Manifest version 26, written only when a panel is marked or turned.
- Real data only for acceptance: the Bolu set. **Reference (owner, 2026-12-27): the camera RAW H-alpha frame `SHZ_3630.NEF`** with the two color stacks. Gates and tuning (*Strength*, *Noise threshold*, star step) are judged on it first; the two H-alpha stacks are the second case. Scoped tests per task, the full suite once in Task 9, in parts that run at the same time. Raise a step's version whenever its code changes.
- Work on branch `halpha-blend`. No push or merge without the owner's word. Scripts never save a project of the owner or write into the owner's folder.
- Branch `export-shrink` reached `main` on 2026-12-27 and was merged into this branch before Task 1.

## Review Focus

1. **No common sky:** an H-alpha frame that barely touches the color picture. Expected: the picture without its layer, and a message that names the panel. Test in Task 4.
2. **Panel outside the frame:** a marked panel that Align could not place. Expected: as above, not silence. Test in Task 4.
3. **H-alpha only:** every panel is marked. Expected: a message that color panels are needed, no crash. Test in Task 2.
4. **Trees in the H-alpha frame:** a sky mask cuts the frame inside the picture. Expected: the red fades out at the mask without an edge. Test in Task 4.
5. **No nebula:** an H-alpha frame with empty sky. Expected: noise is not turned into red blotches, because the gain has a floor. Test in Task 3.

## Decisions made while planning

1. **Scope:** the frame needs three channels. Mono H-alpha frames are refused with a message, because there is no real one to test with. O III stays out ([Q-089](../../../questions_open_topics.md#q-089---o-iii-light-of-a-duoband-filter)), and so do starless copies of H-alpha frames ([Q-090](../../../questions_open_topics.md#q-090---starless-copies-of-h-alpha-frames)).
2. **`sky_indices()`** keeps its meaning, the panels in Align. Its callers are split in Task 2.
3. **Gain and noise** come from the reference frame, the one with the most fitted blocks, after the others were brought to its brightness. At 100 % the 99.5th percentile of its layer gets `x = 0.36`, about twice the strength the lead chose by eye in the trial. The percentile is never taken below 10 times the noise. The owner tunes this number in Task 9.
4. **One color panel** plus H-alpha frames works. The brightness match and *Auto color* then stay unavailable, as they are today for one panel.
5. **Smoothing** of 2.5 frame pixels is what the trial used. Task 9 compares it with 1.0 at full resolution.
6. **Reference for "nothing changes":** the render of `main` from the same project with the same saved alignment, the color panels labeled with `band_override` and chosen with `band=`. Removing the H-alpha panels instead would discard the alignment, and a new one differs slightly. Pixels and levels are compared, not header bytes.

---

## Part A: turned frames (closes Q-088)

### Task 1: Landscape and portrait frames in one lens group *(lead)*

**Files:**
- Create: `src/astromosaic/alignment/turns.py`
- Modify: `src/astromosaic/alignment/graph.py` (`PanelFeatures`, `lens_groups`, `link_panels`, `build_panel_graph`), `alignment/solution.py`, `pipeline/alignment.py`, `storage/project.py` (manifest version)
- Test: `tests/numerical/test_turned_frames.py`

**Interfaces:**
- Produces:
  - `turn_points(x, y, width, height, turns: int) -> tuple[FloatArray, FloatArray]`; `turns` counts counterclockwise quarter turns as `np.rot90` does, so one turn is `(y, width - 1 - x)`.
  - `turned_camera(camera: PanelCamera, turns: int) -> PanelCamera`: the camera of the original pixels, given the camera of the turned ones.
  - `PanelFeatures.turns: int = 0`, `PanelPlacement.turns: int = 0`. The methods of `AlignmentSolution` that build new placements (`with_sky_panels`, `with_sky_frame`, `with_catalog_adjustment`, `from_json`) keep it. `AlignmentSolution.camera(index)` applies the turn. `SOLUTION_FORMAT = 4` is written only when a turn is not 0, and `geometry_key()` adds the turns only then.
  - `_HALPHA_SCHEMA_VERSION = 26` in `storage/project.py`, reader and writer, used here for turned solutions.

- [x] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("turns", [1, 3])
def test_turned_camera_sees_the_same_sky(turns):
    lens = LensIntrinsics(4040, 6064, 8300.0, k1=0.02, cx=12.0, cy=-7.0)
    camera = PanelCamera(lens, (0.1, -0.4, 0.2))
    x, y = np.array([0.0, 5000.0, 300.0]), np.array([0.0, 100.0, 4039.0])  # landscape pixels
    original = turned_camera(camera, turns)
    assert (original.intrinsics.width, original.intrinsics.height) == (6064, 4040)
    expected, _ = camera.pixels_to_vectors(*turn_points(x, y, 6064, 4040, turns))
    np.testing.assert_allclose(original.pixels_to_vectors(x, y)[0], expected, atol=1e-12)

def test_mixed_orientations_form_one_group():
    # composition scene with one frame rotated by np.rot90 and its focal length given
    solution = align(mixed_project).solution
    assert [p.status for p in solution.panels].count("unplaced") == 0
    assert solution.panels[2].turns in (1, 3)

def test_one_orientation_keeps_its_solution():
    assert "turns" not in json.dumps(align(plain_project).solution.to_json())
    assert align(plain_project).solution.geometry_key() == KEY_BEFORE  # recorded on main
```

- [x] **Step 2: Run them.** `pytest tests/numerical/test_turned_frames.py -v`. Expected: import error for `turns`.
- [x] **Step 3: Implement.** The first panel's orientation in the majority leads the group; a tie goes to the lowest panel. Star places and the lens of a turned panel are converted right after detection, so links, adjustment and catalog matching see one orientation. Named groups follow the same rule. Every place that reads original pixels, masks or files (`anchors.py`, `anchor_solve.py`, `ground_links.py`, `ground_align.py`, control pairs, WCS sidecars) gets the camera of `turned_camera`; list them with `graphify query "PanelFeatures stars lens"` and check each one. `_verified_ground_inputs` compares the mask size with `alignment.frames[frame].lens`; it needs the lens of the panel's own camera.
- [x] **Step 4: Choose the direction.** Adjust with one turn; if the group fits `cx` or `cy`, adjust with three turns as well and keep the smaller median residual.
  Done differently: the other direction is tried when the adjustment tested the lens center, not only when it kept it, because the wrong direction can hide it.
- [x] **Step 5: Run** the new tests and `pytest tests/numerical/test_alignment_solution.py tests/numerical/test_place_panels.py tests/numerical/test_focal_search.py tests/integration/test_desktop_align.py tests/integration/test_ground_align.py`. Expected: all pass.
- [x] **Step 6: Gate on real data.** Align the reference set, the two color stacks (portrait) with `SHZ_3630.NEF` (landscape). Expected: three placed panels, median at most 0.7 px. Then the four original stacks. Expected: four placed panels, median at most 0.7 px (0.575 with the turned copy). Align `pano16` on `main` and here. Expected: identical reports apart from times.
- [x] **Step 7: Commit** `Link landscape and portrait frames of one lens (Q-088)`.

---

## Part B: the blend

### Task 2: Mark panels as H-alpha *(agy, lead reviews the caller table)*

**Files:**
- Modify: `src/astromosaic/storage/project.py`, `storage/placement.py`, `ui/project_window.py` (callers only)
- Create: `src/astromosaic/photometry/halpha_settings.py`
- Test: `tests/integration/test_halpha_project.py`

**Interfaces:**
- Produces:
  - `HalphaSettings(strength: int = 50, threshold: float = 1.0, star_light: int = 0)`, validated against the ranges above.
  - `ProjectPanel.halpha: bool = False`; `MosaicProject.halpha: HalphaSettings`; `MosaicProject.color_indices() -> tuple[int, ...]`, `MosaicProject.halpha_indices() -> tuple[int, ...]`.
  - `suggests_halpha(file_name: str, filter_name: str | None) -> bool`.

Callers of `sky_indices()`:

| Keep (Align and plate solving) | Change to `color_indices()` |
| --- | --- |
| `alignment/graph.py:530`, `pipeline/alignment.py:290`, `pipeline/workflow.py:156`, `cli/__init__.py:65`, `cli/project.py:770`, `storage/project.py:610`, `ui/mosaic_job.py:352`, `ui/project_window.py:1937, 2076, 2087, 2630, 3544, 3590, 3595, 3685` | `storage/project.py:741, 766, 862, 877, 1154, 1200, 1237, 1241`, `storage/placement.py:46`, `ui/project_window.py:1771, 1804, 1834, 3114, 4008` |

Line numbers are those of `c59ba45`. A marked panel has the role `sky` and is left out of `foreground_inputs()`.

Some of these places then take every camera of the frame from `render_cameras(frame)`, so the new index list alone does not keep H-alpha out:

| Place | Rule |
| --- | --- |
| `with_panorama_grid` (`storage/project.py:865`), `ground_level_frame` (`:880`), `_share_tone` (`:1240`) | Use the cameras of `color_indices()` only |
| `_verified_ground_inputs` (`:898`) | Color cameras only. The ground candidates also skip marked panels, because they are chosen by their mask labels and not by `foreground_inputs()`. |
| `_verified_inputs` (`:780`), `storage/placement.py:50` | Already filtered by the index list |
| `alignment/*`, `derived_wcs.py:289` | Unchanged, all panels |

In an unanchored frame, `render_cameras` levels the view from all panels. That stays, so marking a panel does not turn the picture.

A missing or changed H-alpha file stops an export with a message that names it; the preview shows the color picture and the reason.

- [x] **Step 1: Write the failing tests**

```python
def test_marked_panel_leaves_the_color_picture(scene):          # four sky panels, panel 4 marked
    marked = mark(scene, 3)
    assert marked.sky_indices() == (0, 1, 2, 3)
    assert marked.color_indices() == (0, 1, 2)
    assert marked.halpha_indices() == (3,)
    assert marked.alignment_sources_key() == scene.alignment_sources_key()

def test_color_render_equals_the_band_render(scene):          # decision 6
    # the same project and alignment; the panels carry the bands COLOR and HA
    marked, reference = export(mark(scene, 3), strength=0), export(scene, band="COLOR")
    np.testing.assert_array_equal(marked.pixels, reference.pixels)
    assert marked.levels == reference.levels

def test_marking_does_not_turn_the_view(unanchored_scene): ...  # equal grid and level pose
def test_changed_halpha_file_stops_the_export(scene): ...        # ValueError names the file

def test_marked_panel_never_joins_the_ground(sky_ground_scene):   # panel 4 has a tree mask
    assert 3 not in dict(mark(sky_ground_scene, 3).foreground_inputs())
    assert mark(sky_ground_scene, 3).panels[3].role == "sky"
    assert 3 not in ground_render_indices(mark(sky_ground_scene, 3))

def test_only_halpha_panels_are_refused(scene):
    with pytest.raises(ValueError, match="color panel"):
        render(mark(scene, 0, 1, 2, 3))

def test_manifest(scene, tmp_path):
    assert saved_version(scene) < 26
    assert saved_version(mark(scene, 3)) == 26
    assert load_project(save(mark(scene, 3))) == mark(scene, 3)

@pytest.mark.parametrize(("name", "band", "expected"), [
    ("Halpha_50mm_p1.tif", None, True), ("M8_Ha_01.fit", None, True), ("x.fit", "H-alpha", True),
    ("Hawaii.tif", None, False), ("Shadow.tif", "R", False), ("s50_p1.tif", None, False)])
def test_suggestion(name, band, expected):
    assert suggests_halpha(name, band) is expected
```

- [x] **Step 2: Run them.** Expected: `ProjectPanel` has no field `halpha`.
- [x] **Step 3: Implement** the model, its part of the manifest (version 26 of Task 1) and both caller tables.
- [x] **Step 4: Run** the new tests, `tests/integration/test_project.py`, `test_sky_ground_project.py`, `test_cli_flow.py` and `tests/numerical/test_project_bands.py`. Expected: all pass.
- [x] **Step 5: Commit** `Mark panels as H-alpha and keep them out of the color picture`.

### Task 3: The numbers of the blend *(lead)*

**Files:**
- Create: `src/astromosaic/photometry/halpha.py`
- Test: `tests/numerical/test_halpha.py`

**Interfaces:**
- Consumes: `HalphaSettings`.
- Produces:
  - `HalphaFit(green: float, red: float, plane: tuple[float, float, float], noise: float, blocks: int)`
  - `fit_frame(own_red, own_green, color_red, x, y, star_light: int = 0) -> HalphaFit | None`, on 1-D block medians. `x` and `y` are frame pixels from the center, divided by the frame width. None below 2,000 blocks. `star_light` multiplies `red` by `1 + star_light / 100`, then green and plane are fitted again with it held.
  - `frame_ratio(reference, other, noise) -> float`: median of the ratio over blocks where both exceed 5 noise; 1.0 below 50 such blocks.
  - `clean_stars(layer, guide, valid, window, layer_sigma, guide_sigma) -> NDArray[np.float32]`
  - `smooth_layer(layer, valid, sigma) -> NDArray[np.float32]`, normalized by the valid weight.
  - `layer_gain(p995: float, noise: float) -> float` = `0.36 / max(p995, 10 * noise)`
  - `HalphaTone(strength: int, threshold: float, gain: float, noise: float)`
  - `add_halpha(pixels, layer, tone: HalphaTone, white: float) -> None`, in place. `layer` is `(height, width, 2)` with the H-alpha light and the weight `w`; NaN light counts as none.

- [x] **Step 1: Write the failing tests**

```python
def test_fit_finds_the_other_light():
    # own_red = 0.9 green + 0.12 color + plane + 3 % of blocks with a bright nebula
    fit = fit_frame(own_red, green, color, x, y)
    assert fit.green == pytest.approx(0.9, abs=0.02) and fit.red == pytest.approx(0.12, abs=0.02)

def test_blend_formula_and_limits():
    before = pixels.copy(); add_halpha(pixels, layer, tone, white=0.5)
    np.testing.assert_array_equal(pixels[..., 1:], before[..., 1:])
    assert (pixels[..., 0] >= before[..., 0]).all()
    assert (pixels[..., 0] <= np.maximum(before[..., 0], 0.5)).all()
    x = tone.gain * 0.5 * w * max(0.0, light - tone.threshold * tone.noise)   # strength 50
    assert pixels[0, 0, 0] == pytest.approx(r + (0.5 - r) * (1 - exp(-x)), rel=1e-6)

def test_strength_zero_changes_nothing(): ...  # assert_array_equal(pixels, before)
def test_red_above_white_stays(): ...          # r = 0.8, white = 0.5 -> 0.8

def test_star_step_needs_a_star_in_the_color_picture():
    out = clean_stars(layer, guide, valid, 7, sigma, guide_sigma)
    assert abs(out[star]) < 3 * sigma          # spike in both
    assert out[knot] == layer[knot]            # small bright knot only in H-alpha

def test_empty_sky_gets_no_gain():             # Review Focus 5
    assert layer_gain(p995=1e-3, noise=8e-4) == pytest.approx(0.36 / 8e-3)
```

- [x] **Step 2: Run them.** Expected: module not found.
- [x] **Step 3: Implement.** `clean_stars` uses `scipy.ndimage.median_filter`; the guide is the green of the color picture, and its hits are grown by one pixel. The sigmas come from the caller, so tiles agree.
- [x] **Step 4: Run** `pytest tests/numerical/test_halpha.py -v`. Expected: pass.
- [x] **Step 5: Commit** `Add the H-alpha fit, star step and blend`.

### Task 4: The layer as a tiled render *(lead)*

**Files:**
- Create: `src/astromosaic/pipeline/halpha.py`
- Modify: `src/astromosaic/pipeline/mosaic.py` (`_Panel.fade`, `_try_tile`, `_RenderedTile.halpha`, `_PreparedMosaic.halpha`, `raster()`), `pipeline/composition.py`, `storage/project.py` (`_halpha_inputs`)
- Test: `tests/numerical/test_halpha_layer.py`

**Interfaces:**
- Consumes: Tasks 2 and 3; `StepStore`, `Step`.
- Produces:
  - `FadeMap(values: NDArray[np.float32], step: float)` with `__call__(x, y)`, at most 1,024 values on the long side, never below `FEATHER_FLOOR`. Its value rises from the edge of the frame or its sky mask over `feather_width(...)`. `_try_tile` multiplies the panel weight by it.
  - `HalphaCorrection.apply(values, x, y, width, height)`: turns RGB into `ratio * (red - green_share * green - plane)`, `ratio * red_share` and the fade. It first applies the panel's own correction, which holds the photo EV, and passes on its `shift`.
  - `HalphaLayer(mosaic, gain, noise, source_arcsec, sigmas, left_out)` with `tile(color, region, scale, budget, context) -> NDArray[np.float32]` of the shape `(height, width, 2)`.
  - `prepare_halpha(color, inputs, settings, context, store) -> HalphaLayer | None`
  - `HalphaReport(panels, left_out: tuple[tuple[int, str], ...])` on the raster plan and `PreviewFrame`.

How it works:

- **Fit grid:** ZEA around the frame's center, the diagonal on 3,000 px. The prepared color set and the single H-alpha frame are rendered on it in tiles of a multiple of 8. Both read the reduced cache levels whatever the intent, because an export would otherwise read original pixels and store other numbers than a preview. The panels' `footprint` belongs to the old grid and is dropped. Of the render only block medians, the smoothed layer and its percentile stay. The result is a `Step("halpha-fit", 1, ...)`, keyed by the inputs of the color set, the panel, its mask and geometry, and `star_light`.
- **Ratio:** the frame with the most blocks is the reference. Others follow through shared sky, one after the other.
- **Tile:** render the color set and the H-alpha set on the region grown by half the star window plus three smoothing sigmas. Then `E = A - B * color_red`, star step, smoothing, crop. Window and sigma are converted with `source_arcsec / output_arcsec`; below 2 px the star step is skipped, below 0.3 px the smoothing.
- **Sigmas** of the star step are measured once per raster scale on eight windows of 256 × 256 px at fixed places of the H-alpha frame, so a crop or a detail window does not change them. They are stored as `Step("halpha-noise", 1, ...)`.
- **The H-alpha set** is prepared with brightness, exposure match and *Auto color* off. The photo EV of a panel still counts.
- ***Sky + Ground*:** `_LayerRender` takes the layer from the sky set and multiplies `w` by `1 - ground_weight`.

- [x] **Step 1: Write the failing tests** on a composition scene with a known H-alpha blob in one extra frame.

```python
def test_layer_finds_the_blob_and_nothing_else(): ...   # peak within 5 %, empty sky median < 1 noise
def test_layer_does_not_depend_on_tiles():              # tile size 256 and 1024
    np.testing.assert_allclose(layer_at(256), layer_at(1024), atol=1e-6)
def test_fit_does_not_depend_on_the_view():             # full grid, crop, other projection
    assert fit(full) == fit(crop) == fit(mercator)
def test_fit_does_not_depend_on_the_intent():           # empty store each time
    assert fit_after(preview_first) == fit_after(export_first)
def test_star_sigmas_do_not_depend_on_the_crop(): ...
def test_photo_ev_counts_once(): ...                    # +1 EV on a lone H-alpha frame doubles its light
def test_mask_edge_fades():                             # Review Focus 4
    assert np.abs(np.diff(weight_across_mask_edge)).max() < 0.1
def test_too_little_common_sky_is_named():              # Review Focus 1
    assert report.left_out == ((3, "Too little sky in common with the color panels"),)
def test_unplaced_panel_is_named():                     # Review Focus 2
    assert report.left_out == ((3, "Not aligned with the color panels"),)
def test_missing_sky_mask_is_named():                   # tagged mixed or uncertain, no mask
    assert report.left_out == ((3, "Needs a sky mask or the role Sky"),)
def test_mono_frame_is_named():
    assert report.left_out == ((3, "H-alpha needs a color frame"),)
def test_color_tile_is_untouched(): ...                 # tile.pixels identical with and without the layer
def test_ground_gets_no_halpha(): ...                   # w == 0 where ground_weight == 1
def test_second_run_reads_the_store(): ...              # step_counts: halpha-fit computed 0
```

- [x] **Step 2: Run them.** Expected: module not found.
- [x] **Step 3: Implement.**
- [x] **Step 4: Run** the new tests, `tests/numerical/test_composition.py`, `tests/integration/test_detail_tiles.py` and `tests/integration/test_real_composition.py`. Expected: all pass.
- [x] **Step 5: Commit** `Render the H-alpha layer in tiles`.

### Task 5: Export *(lead)*

**Files:**
- Modify: `src/astromosaic/photometry/photo.py` (`PhotoTone`, `encode_photo_tile`), `pipeline/mosaic.py` (`_resolve_photo`, `_write_raster`), `pipeline/export_processes.py` if a reducer is missing, `io/fits_export.py`, `storage/project.py` (`_colored`), the GPU export switch
- Test: `tests/numerical/test_halpha_export.py`

**Interfaces:**
- Consumes: `HalphaTone`, `add_halpha`, `_RenderedTile.halpha`.
- Produces: `PhotoTone.halpha: HalphaTone | None = None`; `encode_photo_tile(tile, tone, bit_depth=16, halpha=None)`. `_colored` adds the project's strength and threshold, so the desktop and the CLI share one path.

- [x] **Step 1: Write the failing tests**

```python
def test_levels_ignore_halpha(): ...             # resolved levels equal at strength 0 and 100
def test_zero_strength_gives_the_same_file(): ...      # bytes equal to the unmarked project
def test_processes_and_threads_agree(): ...            # sha256 of both TIFFs equal, strength 55
def test_linear_fits_cube_has_no_halpha(): ...         # data equal; extension "HALPHA" present
def test_preserve_tone_uses_white_one(): ...           # midtones None -> red limit 1.0
def test_gpu_export_falls_back_with_a_reason(): ...    # backend "cpu", reason names H-alpha
```

- [x] **Step 2: Run them.** Expected: `PhotoTone` has no field `halpha`.
- [x] **Step 3: Implement.** The blend goes between `neutralize_shadows` and `normalize_levels`, with `white` = the white level, or 1 without levels. Header keys: `HASTREN` (percent), `HATHRESH`, `HAPANELS`.
- [x] **Step 4: Run** the new tests, `test_photo_formats.py`, `test_export_processes.py`, `test_photo_corrections.py` and `test_panorama_color.py`. Expected: all pass.
- [x] **Step 5: Commit** `Blend H-alpha into photo exports`.

### Task 6: Preview *(lead)*

**Files:**
- Modify: `src/astromosaic/pipeline/mosaic.py` (`PreviewFrame`, `_preview_raster`, `_preview_detail`, no GPU scene), `display.py`, `ui/sky_viewport.py` (`_toned`, `_detail.add`), `ui/preview_state.py`
- Test: `tests/numerical/test_halpha_preview.py`, `tests/integration/test_preview_worker.py`

**Interfaces:**
- Produces: `PreviewFrame.halpha` and `DisplayFrame.halpha: NDArray[np.float32] | None`, `DisplayFrame.halpha_scale: tuple[float, float] | None` (gain, noise); `halpha_frame(frame, settings: HalphaSettings, *, only: bool = False) -> DisplayFrame`. `PreviewSelection` leaves out `strength` and `threshold`, but not `star_light` or the marks.

- [x] **Step 1: Write the failing tests**

```python
def test_preview_matches_the_export(): ...       # same grid, 8-bit difference at most 1
def test_blend_starts_from_the_untouched_frame():      # 80, then 20, equals 20 directly
    assert same(halpha_frame(frame, at(20)), halpha_frame(frame, at(20)))
def test_strength_starts_no_job(): ...                 # selections equal; star_light: not equal
def test_detail_tile_matches_the_overview_tone(): ...
def test_no_gpu_scene_with_active_halpha(): ...
def test_worker_carries_the_layer(): ...               # answer equals the in-process answer
```

- [x] **Step 2: Run them.** Expected: no field `halpha`.
- [x] **Step 3: Implement.** `halpha_frame` runs after `neutral_frame`, on the preserved linear pixels, and normalizes only the changed ones, as `neutral_frame` does. *Show H-alpha only* gives gray values `1 - exp(-x)`.
- [x] **Step 4: Run** the new tests, `test_preview.py`, `test_preview_request.py`, `test_desktop_preview_state.py`, `test_photo_color_ui.py`. Expected: all pass.
- [x] **Step 5: Commit** `Show the H-alpha blend in the preview`.

### Task 7: CLI *(agy)*

**Files:**
- Modify: `src/astromosaic/cli/project.py`
- Test: `tests/integration/test_cli_halpha.py`

**Interfaces:**
- Produces: `project set-halpha PATH [--panel N]... [--remove N]... [--strength P] [--threshold T] [--star-light S] -o OUTPUT [--json]`, modeled on `set-lens-group`. `project validate` and `export-photo --json` list the H-alpha panels and the ones left out with the reason.

- [ ] **Step 1: Write the failing tests:** marking and unmarking panels 3 and 4; strength 101 refused with exit code 2; a panel that is both added and removed is refused; an existing output is not overwritten; the JSON of `export-photo` has `"halpha": {"panels": [3], "left_out": [{"panel": 4, "reason": "Not aligned with the color panels"}], "strength": 55}`.
- [ ] **Step 2: Run them.** Expected: invalid choice `set-halpha`.
- [ ] **Step 3: Implement.** No new numerical code.
- [ ] **Step 4: Run** the new tests and `test_cli_flow.py`. Expected: all pass.
- [ ] **Step 5: Commit** `Add project set-halpha`.

### Task 8: Desktop *(agy)*

**Files:**
- Modify: `src/astromosaic/ui/panel_inspector.py`, `ui/panel_table.py`, `ui/preview_settings_panel.py`, `ui/project_window.py`, `ui/export_review.py`
- Test: `tests/integration/test_halpha_ui.py`

**Interfaces:**
- Consumes: Tasks 2 and 6.
- Produces: a check box *H-alpha* in the panel inspector, `H-alpha` in the table's Role column, and a section *H-alpha* in the preview settings, visible as soon as one panel is marked.

- [ ] **Step 1: Write the failing tests:** marking is one undo step; the section appears and disappears with the mark; moving *Strength* repaints and starts no job; releasing it is one undo step; *Star light* starts a preview; a panel with `suggests_halpha` shows *Looks like an H-alpha frame* beside the check box and stays unmarked; a left-out panel shows its reason in the table; the export summary has the line `H-alpha 55 % · 2 panels`; *Show H-alpha only* is not saved and does not reach the export.
- [ ] **Step 2: Run them.** Expected: no such widget.
- [ ] **Step 3: Implement.** The sliders follow `PhotoColorFields`: a slider with a number beside it, `color_moved` style signals for repainting, and the change saved on release.
- [ ] **Step 4: Run** the new tests, `test_preview_settings_panel.py`, `test_panel_table.py`, `test_export_dialog.py`, `test_desktop_project_history.py`. Expected: all pass.
- [ ] **Step 5: Commit** `Add the H-alpha controls to the desktop`.

### Task 9: Acceptance and records *(lead)*

**Files:**
- Modify: `docs/guide.md`, `progression.md`, `questions_open_topics.md`, `docs/core_base_update.md`, the design and ADR-0056

- [ ] **Step 1: Full suite** once, split into parts that run at the same time.
- [ ] **Step 2: Real data, Bolu set.** The reference project first, the two color stacks with `SHZ_3630.NEF` marked as H-alpha, then the four original stacks with the two H-alpha stacks marked. Sky masks for the trees. In both projects:
  - all panels placed; held-out stars between color and H-alpha frames within the limits of [Section 5.3](../specs/2026-12-25-panorama-reference-design.md#53-acceptance-limits);
  - the file at 0 % has the pixels and levels of the reference of decision 6;
  - the CLI and the desktop write the same file; the preview matches it;
  - time and peak memory of preview and export, with and without H-alpha.
- [ ] **Step 3: Other sets.** `pano16` and `panaroma1`: alignment report and export identical to `main`.
- [ ] **Step 4: Smoothing and scale.** Compare the overview with a downsized full export for star color and red in empty sky, because the overview skips the star step below 2 px and noise is cut at zero on a finer scale. Then the same crop at 1.0 and 2.5 frame pixels, side by side for the owner.
- [ ] **Step 5: Beta** with the `windows-beta-handoff` skill, on the owner's word. The owner judges frame edges, stars, dust lanes, bulge and the range of *Strength*.
- [ ] **Step 6: Records.** Close Q-088, update Q-079 and Q-089, set ADR-0056 to *Implemented*, write the guide section, append to `progression.md`.
- [ ] **Step 7: Commit** `Record the H-alpha acceptance`.
