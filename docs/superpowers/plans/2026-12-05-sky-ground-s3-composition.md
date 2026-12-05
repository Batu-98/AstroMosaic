# Sky and Ground S3 (Two-Layer Composition) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Render a Sky + Ground project as two layers, the sky layer and the ground layer placed by one automatic rotation `G`, blended with an edge-refined `α`, with the horizon gap filled, in the CPU renderer and the GPU viewer, and export it (`--layer composition|ground|sky`, plus the `α` TIFF).

**Architecture:** The CPU renderer prepares two `_PreparedMosaic` sets on one output grid (sky contributors with sky rotations and sky-labelled pixels; ground contributors with `G · R_ground` and ground-labelled pixels) and blends them per tile, as `layers.composition_raster` does for the 2D path. The ground rotations come from the S2 ground solution; `G` is derived at render time, so S3 adds no manifest field (manifest stays 17). Part A is the CPU path to an owner-visible composition; Part B adds the GPU compositor and the layer views.

**Tech Stack:** Python 3.13, NumPy, SciPy (`ndimage` box filters for the guided filter and `α`), PySide6 + OpenGL (Part B), pytest. Run tools from `.venv\Scripts\`.

**Spec:** [`docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md`](../specs/2026-12-04-sky-ground-workflow-design.md) sections 6.2, 8.1–8.3, 9, 10 (CLI parity), 11 (S3). Earlier plans: [S1](2026-12-05-sky-ground-s1-roles-and-masks.md), [S2](2026-12-05-sky-ground-s2-ground-stitch.md).

## Global Constraints

- Processing code and the CLI stay free of Qt and the GPU; numerical algorithms do not go into widgets (AGENTS §4).
- float32 pixels, float64 geometry; validity masks stay separate from intensity (AGENTS §5).
- Tile-based rendering with explicit memory and worker limits, progress and cancellation. "Buffers are per tile. No full output-sized buffer per layer." (spec §9). The CPU path always works.
- Source panels are never modified; the refined mask and the gap fill are rebuildable and are not saved in the project.
- Acceptance numbers (spec §11 S3): no doubled ridge, no doubled stars and no gap at 100% along the whole horizon on `pano16-denoise` (owner judges); preview and export agree within 0.05 px in TAN, ZEA and CAR; export time within 1.6× of the sky-only export.
- Real observational data only for acceptance (AGENTS §7): `data/pano16_denoise` (see `tests/integration/test_real_ground_align.py::_require`). Synthetic scenes are for unit tests.
- Product first: the held-out 1.5 px S2 target stays a reported number. The S3 owner check decides whether the 11.6 px ground residual is good enough (Q-055).
- Keep each file's line endings (many files are CRLF). Format only the files you touch with `.venv\Scripts\ruff.exe format <files>`. Baseline: mypy 26 errors, ruff clean.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Test windows open on the second monitor.
- Known failures that are not yours: `tests/numerical/test_panel_links.py::test_star_lists_round_trip_and_turn_into_a_control_frame`, and 7 collection errors (`ModuleNotFoundError: tools`). Run the suite with `--continue-on-collection-errors`.

## Decisions made in this plan (my calls; each is recorded in Task 11)

- `G` is not stored in S3. It is computed from the sky and ground solutions each render. S4 adds the saved user offset and *Ground exposure*. Consequence: GPU `G` is baked into the ground panels' node grids; S4 turns it into a uniform.
- One `G` per ground group (S2 can return several groups). Panels of other sky frames than the rendered one are left out and reported.
- `Layer` gains `"ground"`. In a project whose workflow is `sky-ground`, `composition` means the new rotation composition. The old 2D `foreground` layer stays untouched until S5 retires it.
- `α` is the ground tile's validity, smoothed with a Gaussian (`ALPHA_SIGMA_PX = 1.5` output px, computed on a tile with a halo). Edge refinement sharpens the labels themselves, so `α` stays simple.
- Gap noise is a hash of the absolute source pixel position, so preview, export and any tiling see the same pixels.
- Columns without a sky/ground boundary are left with the hard labels. Flagging such masks *Review* (spec §6.2) is deferred and recorded as Q-060.

## Review Focus

Inputs the spec implies but its S3 section does not test; each has a test in the owning task.

1. A ground group without any *Sky + Ground* panel (a *Ground*-only set): `G` falls back to the sky view centre; render and report must say so (Task 1).
2. A stale or missing ground solution, or one with every panel unplaced: export must refuse with the align hint, never silently export the sky layer alone (Task 6).
3. A mask with no ground label, or a panel that is all ground: `α` is 0 or 1 everywhere, no NaN, no hole (Tasks 4, 7).
4. A boundary with too few star-free samples to fit the gap fill (a starless strip): the fill falls back to copying the nearest sky row and the report says so (Task 5).
5. A project whose panels sit in two sky frames, or mix mono and RGB: the composition uses the largest frame, reports the left-out panels, and rejects mixed channel layouts with a clear message (Tasks 3, 6).

---

## Part A — CPU composition

### Task 1: Automatic ground placement (`G`)

**Files:**
- Create: `src/astromosaic/alignment/ground_placement.py`
- Test: `tests/numerical/test_ground_placement.py`

**Interfaces:**
- Consumes: `GroundSolution`, `GroundPlacement.rotation_vector` (camera rays → group frame) from `alignment/ground_solution.py`; sky matrices `PanelCamera.matrix` (camera → render frame, from `alignment.render_cameras(frame)`); `PanelRole` from `core/masks.py`.
- Produces:
  - `@dataclass(frozen=True, slots=True) class GroundLayerPlacement` with `rotations: Mapping[int, tuple[float, float, float]]` (project panel index → camera-to-render rotation vector of each placed ground panel), `references: Mapping[int, int]` (group → reference panel index, absent for fallback groups), `fallback_groups: frozenset[int]`, `drift_deg: float` (largest angle between the automatic `G` candidates of one group, 0 with one candidate).
  - `place_ground_layer(sky: Mapping[int, FloatArray], solution: GroundSolution, roles: Mapping[int, PanelRole]) -> GroundLayerPlacement`
  - `gap_band_px(placement: GroundLayerPlacement, focal_px: float, margin_px: float = 8.0) -> int`

- [ ] **Step 1: Write the failing tests** in `test_ground_placement.py`:
  - `test_reference_panel_gets_its_own_sky_rotation`: three *Sky + Ground* panels with known sky matrices and ground rotations `R_g(i) = G_true⁻¹ · R_sky(i)` (same `G_true`); every placed panel's rotation equals `R_sky(i)` within 1e-9.
  - `test_reference_is_the_panel_nearest_the_panorama_middle`: five panels along yaw; `references[group]` is the third.
  - `test_drift_is_the_largest_pairwise_angle_between_candidates`: candidates differing by 0.5° and 0.8° give `drift_deg ≈ 0.8` (1e-6).
  - `test_group_without_sky_ground_panel_falls_back_to_the_sky_view_centre`: roles all `"ground"`; the group id is in `fallback_groups`, the mean boresight of its rotations equals the mean boresight of the sky matrices (1e-9), no reference.
  - `test_unplaced_panels_have_no_rotation`.
  - `test_gap_band_px_covers_the_drift_plus_margin`: `focal_px=3000`, `drift_deg=0.8` gives `ceil(3000 * radians(0.8)) + 8`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_ground_placement.py -v`; expected FAIL (module missing).
- [ ] **Step 3: Implement** the module. Candidate for panel i of a group: `G_i = R_sky(i) · R_g(i)ᵀ`; the reference panel k is the *Sky + Ground* panel of the group whose boresight (`matrix[:, 2]`) is nearest the normalized mean boresight of all sky matrices; `G = G_k`; each placed panel's rotation is `G · R_g(i)` as a rotation vector. Fallback: `G` is the shortest rotation taking the group's mean boresight to the sky mean boresight.
- [ ] **Step 4: Run the tests**; expected PASS.
- [ ] **Step 5: Commit** `feat: automatic ground layer placement`.

### Task 2: Ground contributors in the render inputs

**Files:**
- Modify: `src/astromosaic/pipeline/mosaic.py` (`_open_sky_mosaic`, `_prepare_mosaic`: new `ground_masks: Mapping[int, SourceMask] | None = None`, passed as `open_panel(..., foreground_mask=...)`), `src/astromosaic/storage/project.py` (new `_verified_ground_inputs`).
- Test: `tests/integration/test_ground_render_inputs.py`

**Interfaces:**
- Consumes: Task 1 `place_ground_layer`, `alignment.render_cameras(frame)`, `project.current_ground_solution()`, `ground_align._lens_for`-style lens lookup (promote the helper to a public `lens_for(project, size)` in `pipeline/ground_align.py` and keep the old name as an alias only if other code imports it).
- Produces: `_verified_ground_inputs(project: MosaicProject, context: JobContext, sky_indices: tuple[int, ...]) -> _PanelInputs | None`, the same keys as `_verified_inputs` (`paths`, `weights`, `cameras`, `ground_masks`, …) for the ground contributors in render order, or `None` when the project has no current ground solution with a placed panel. `CameraGeometry(PanelCamera(lens, rotation, mirrored), anchored)` per ground panel, `mirrored` and `anchored` taken from the sky frame being rendered. The sky contributors of a `sky-ground` project are `project.sky_indices()` filtered to the roles `sky` and `sky-ground`; ground contributors are the placed panels of roles `sky-ground` and `ground`.

- [ ] **Step 1: Write the failing tests:**
  - `test_ground_camera_of_a_sky_ground_panel_matches_its_sky_camera_at_the_reference`: synthetic 3-panel project with a hand-built `SkyAlignment` and `GroundSolution`; the reference panel's ground camera matrix equals its sky camera matrix (1e-9).
  - `test_stale_ground_solution_gives_none`: edit a mask after the ground solution; `_verified_ground_inputs(...)` is `None`.
  - `test_panels_of_other_sky_frames_are_left_out_and_named`: the helper returns the left-out panel numbers (add a `left_out: tuple[int, ...]` key to the returned dict).
  - `test_ground_masks_make_only_ground_pixels_valid`: open the ground contributor with `_open_sky_mosaic`; a source tile is valid only under `FOREGROUND` cells.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_ground_render_inputs.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the three changes above. The ground contributors reuse the ground solution's lens (`lens_for`). Mixed mono/RGB between layers raises `ValueError("The sky and ground layers need the same channel layout.")`.
- [ ] **Step 4: Run the tests** and `.venv\Scripts\pytest.exe tests/numerical/test_camera_rendering.py tests/numerical/test_mosaic.py -q`; expected PASS (sky behaviour unchanged).
- [ ] **Step 5: Commit** `feat: ground contributors for the layered render`.

### Task 3: Two-layer tile composition

**Files:**
- Create: `src/astromosaic/pipeline/composition.py`
- Modify: `src/astromosaic/pipeline/mosaic.py` (`MosaicResult.layers: LayerReport | None = None`; contribution code bit 4 below)
- Test: `tests/numerical/test_composition.py`

**Interfaces:**
- Consumes: `_PreparedMosaic.try_tile` (sky and ground sets on the same `spec`), `_RasterPlan`, `_RenderedTile`, `_WorkingBudget` from `pipeline/mosaic.py`.
- Produces:
  - `ALPHA_SIGMA_PX = 1.5`
  - `type LayerView = Literal["composite", "sky", "ground", "horizon-check", "alpha"]`
  - `ground_alpha(valid: NDArray[np.bool_], sigma: float = ALPHA_SIGMA_PX) -> NDArray[np.float32]` (Gaussian-smoothed ground validity, 1 well inside, 0 well outside)
  - `blend_layers(sky: _RenderedTile, ground: _RenderedTile, alpha: NDArray[np.float32]) -> _RenderedTile`: ground only where sky is invalid; sky only where ground is invalid; `α·ground + (1−α)·sky` where both are valid. Contribution codes: 1 sky, 2 ground, 3 both (existing), 4 = sky pixel taken from the gap fill with no ground behind it (set by Task 4's source via a marker, see there).
  - `layered_raster(sky: _PreparedMosaic, ground: _PreparedMosaic, *, view: LayerView = "composite") -> _RasterPlan`. Each tile renders the ground tile on the region grown by `ceil(3 * ALPHA_SIGMA_PX)` and crops it after computing `α`; `view="alpha"` returns `α` as a mono raster (`channels=1`); `"horizon-check"` shows the ground at 50% over the sky and keeps the contribution codes; the header lists both layers' HISTORY lines and `LAYERS = True`.
  - `@dataclass(frozen=True, slots=True) class LayerReport: ground_panels: int; left_out: tuple[int, ...]; fallback_groups: tuple[int, ...]; max_gap_px: int; filled_px: int`.

- [ ] **Step 1: Write the failing tests:**
  - `test_alpha_is_one_inside_zero_outside_and_monotone_across_an_edge` (a half-plane validity; `α` rises across about `2·ALPHA_SIGMA_PX` pixels; no value outside [0, 1]).
  - `test_blend_takes_one_layer_where_the_other_is_invalid`.
  - `test_overlap_is_the_alpha_weighted_mean` (constant tiles 10 and 20, `α=0.25` gives 12.5).
  - `test_an_all_ground_and_an_all_sky_tile_have_no_nan` (Review Focus 3).
  - `test_layered_raster_has_no_doubled_ridge`: a synthetic scene whose sky panels and ground panels are rendered from one known sky-plus-ridge image through cameras with a 0.4° drift between layers; the composite's ridge row (found by gradient) is within 0.5 px of the ground layer's ridge row at every column.
  - `test_tiles_and_cancellation`: a 2×2 tiling equals the single-tile render exactly; `JobContext` cancellation raises `MosaicCancelled`; peak reserved bytes stay below `working_bytes`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_composition.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the module following `layers.composition_raster`'s pattern (reserve blend bytes, render both tiles on a shared sub-budget, merge `_RenderedTile` seconds with `_add_seconds`).
- [ ] **Step 4: Run the tests**; expected PASS.
- [ ] **Step 5: Commit** `feat: two-layer tile composition and alpha`.

### Task 4: Horizon gap fill

**Files:**
- Create: `src/astromosaic/pipeline/horizon_gap.py`
- Modify: `src/astromosaic/pipeline/mosaic.py` (`_open_sky_mosaic` wraps the sky-label source of a *Sky + Ground* panel when `gap_band_px > 0`; new parameter `gap_band_px: int = 0`)
- Test: `tests/numerical/test_horizon_gap.py`

**Interfaces:**
- Consumes: `SourceMask` (`read_labels(region)`, `grid()`), a `PanelSource` opened with the sky mask, `gap_band_px` from Task 1.
- Produces:
  - `@dataclass(frozen=True, slots=True) class GapModel` (per-channel low-order polynomial surface in source pixel coordinates, fitted star-masked sky level and noise sigma, `fallback: bool`).
  - `fit_gap_model(source: PanelSource, mask: SourceMask, band_px: int, budget: int, context: JobContext) -> GapModel | None`: reads a reduced level near the boundary, drops star pixels (above 5 sigma of the strip's median), fits a surface of order 2 to the sky samples in the `band_px`-high strip above the boundary. Boundary row of a column = the first row from the top below which every row is ground. `None` when the panel has no ground label. `fallback=True` (copy the nearest sky row) when fewer than 200 star-free samples remain.
  - `class GapFilledSource` implementing `PanelSource`: sky-label pixels as before, plus `band_px` rows below each column's boundary filled with `model` plus noise `sigma · hash_normal(x, y)` (a deterministic function of absolute source pixel position). `descriptor.mask_provenance` gains `f"horizon-gap-{band_px}"` so the decode cache keys differ.
  - Tile contributions: `GapFilledSource.read_tile` marks gap pixels in a `gap` attribute of the returned `Tile` (add an optional `Tile.extra: dict[str, NDArray] | None` only if no equivalent exists; otherwise expose `gap_mask(region)` on the source). The renderer turns visible gap pixels into contribution bit 4 and `LayerReport.filled_px`; `max_gap_px` is the widest run of bit-4 pixels in a column.

- [ ] **Step 1: Write the failing tests:**
  - `test_fill_continues_the_sky_gradient_within_noise`: sky with a linear gradient and noise, a ridge at row 800; filled rows 800..800+band have mean within 1 sigma of the gradient and a standard deviation within 20% of the sky noise.
  - `test_stars_do_not_pull_the_fit`: 50 bright stars in the strip move the fitted level by under 0.5 sigma.
  - `test_fill_is_identical_for_any_tiling`: two different tile decompositions read identical pixels (hash noise).
  - `test_starless_strip_falls_back_to_the_nearest_row_and_says_so` (Review Focus 4): `model.fallback` is True, no NaN.
  - `test_panel_without_ground_gets_no_model`.
  - `test_fill_is_used_only_where_the_ground_layer_does_not_cover`: through `layered_raster`, `filled_px` counts only pixels without ground and equals the visible gap in a synthetic 12-px drift scene; `max_gap_px` is 12 within 1.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_horizon_gap.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the module and the wrapper in `_open_sky_mosaic`. The default band comes from `gap_band_px(placement, focal_px)` (Task 1) and is capped at a quarter of the frame height.
- [ ] **Step 4: Run the tests** plus `.venv\Scripts\pytest.exe tests/numerical/test_composition.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: horizon gap fill for the sky layer`.

### Task 5: Edge refinement of the sky/ground labels

**Files:**
- Create: `src/astromosaic/pipeline/edge_refine.py`
- Modify: `src/astromosaic/io/__init__.py` (`_ContentSelectedSource`: refine the labels it selects with when given `refine=True`), `src/astromosaic/pipeline/mosaic.py` (pass it for the layered render only)
- Test: `tests/numerical/test_edge_refine.py`

**Interfaces:**
- Consumes: pixel-resolution labels from `SourceMask.read_labels(region)` (`SKY=1`, `FOREGROUND=2`), the tile's luminance.
- Produces:
  - `EDGE_BAND_CELLS = 2`
  - `refine_labels(luma: NDArray[np.float32], labels: NDArray[np.uint8], band_px: int, radius: int, eps: float) -> NDArray[np.uint8]`: inside the band of `band_px` pixels around every label change, replace each pixel's label with the thresholded (0.5) guided filter (box radius `radius`, regularization `eps`, guide = `luma`) of the ground indicator; outside the band labels are unchanged. Columns with labels of one kind only are returned unchanged.
  - `refinement_halo(band_px: int, radius: int) -> int`, the halo a tile read needs so the result does not depend on the tiling.

- [ ] **Step 1: Write the failing tests:**
  - `test_refined_ridge_is_within_two_pixels_of_a_known_ridge`: a synthetic sinusoidal ridge (dark ground below a lit sky line) with labels from a 19-pixel-cell grid; coarse labels are off by up to ~10 px, refined labels by at most 2 px in 95% of columns.
  - `test_labels_outside_the_band_are_unchanged`.
  - `test_columns_without_a_boundary_are_unchanged` (Review Focus 3).
  - `test_result_is_independent_of_tiling`: whole frame equals a 3×3 tiling read with `refinement_halo`.
  - `test_tree_line_with_gaps`: a comb-like tree line; refined area error below the coarse error.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_edge_refine.py -v`; expected FAIL.
- [ ] **Step 3: Implement** with `scipy.ndimage.uniform_filter` box sums; `band_px = EDGE_BAND_CELLS × source pixels per mask cell`, `radius = source pixels per cell // 2`, `eps = 1e-3 × luma variance in the band`. Both layers of one panel read the same refined labels, so sky and ground stay complementary.
- [ ] **Step 4: Run the tests** and `.venv\Scripts\pytest.exe tests/numerical/test_composition.py tests/integration/test_sky_ground_project.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: guided-filter edge refinement of the mask labels`.

### Task 6: Project, CLI and export wiring

**Files:**
- Modify: `src/astromosaic/storage/project.py` (`Layer = Literal["sky", "foreground", "composition", "ground"]`; `render_project_layer`, `preview_project_layer`, `inspect_project_export`, `_project_layer` route `ground` and, for `workflow == "sky-ground"`, `composition` to `layered_raster`), `src/astromosaic/cli/project.py` (`export --layer`, new `--alpha-output PATH`, JSON `layers` report), `src/astromosaic/ui/mosaic_job.py` and the export dialog (the layer choice lists Composition / Sky / Ground in Sky + Ground mode)
- Test: `tests/integration/test_composition_export.py`

**Interfaces:**
- Consumes: Tasks 1–5; `_write_raster`; `LayerReport`.
- Produces:
  - `render_project_layer(project, layer, destination, context, *, band=None, alpha_destination: Path | None = None) -> MosaicResult` with `MosaicResult.layers` set. `alpha_destination` writes the `α` raster (`LayerView "alpha"`) as a float32 mono TIFF on the same grid.
  - CLI: `project export PROJECT -o OUT --layer composition|ground|sky [--alpha-output ALPHA.tif]`; the JSON gains `"layers": {"ground_panels", "left_out", "fallback_groups", "max_gap_px", "filled_px"}`. Errors (JSON `{"error": ...}`, exit 1): a missing, stale or fully unplaced ground solution → `"The ground solution is missing or stale; run Align."` (Review Focus 2); a `composition` request outside `sky-ground` mode keeps the old 2D behaviour.

- [ ] **Step 1: Write the failing tests** (synthetic 3-panel project, real files in `tmp_path`):
  - `test_cli_exports_composition_ground_and_sky_layers`: three outputs exist, composition has finite pixels where either layer has data, the JSON carries the `layers` keys.
  - `test_alpha_export_matches_the_composition_grid`: `α` TIFF has the composition's size, values in [0, 1].
  - `test_missing_or_stale_ground_solution_refuses` (edit a mask after the solution; message above; no file written).
  - `test_two_sky_frames_use_the_largest_and_report_the_rest` and `test_mixed_channel_layouts_are_rejected` (Review Focus 5).
  - `test_simple_mode_export_is_unchanged`: the sky export of a `simple` project is byte-identical to the export from `main` before this task (compare against a reference written by the sky-only path in the same test).
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_composition_export.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the wiring. The sky set is prepared first with its resolved `spec`, then the ground set with that `spec` and `auto_frame=False` so both share one grid. Keep each CLI JSON change backward compatible (new keys only).
- [ ] **Step 4: Run the tests** and `.venv\Scripts\pytest.exe tests/integration/test_project.py tests/integration/test_sky_ground_project.py tests/integration/test_mosaic_job.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: composition, ground and alpha export`.

### Task 7: Real-data acceptance of the CPU composition

**Files:**
- Create: `tests/integration/test_real_composition.py`
- Test only; no source changes unless a defect is found (then fix it under its own failing test in the owning task's file).

**Interfaces:**
- Consumes: Tasks 1–6 and the `pano16-denoise` set, with the same `_require()` skip as `test_real_ground_align.py`.
- Produces: a report JSON (`ASTROMOSAIC_COMPOSITION_REPORT` or the temp folder) with the layer report, `seconds` for the sky-only and the composition export and their ratio, and the folder of owner-review crops below.

- [ ] **Step 1: Write the test** `test_pano16_denoise_composition`: load the project, estimate masks, align sky and ground exactly as the S2 real test does, export `sky` and `composition` with `render_project_layer`, assert the composition has no NaN inside its coverage, `layers.ground_panels == 5`, `layers.left_out == ()`, and record the time ratio (assert `<= 1.6` only after the owner accepts the ratio; first run records it).
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_real_composition.py -v -s`; expected PASS or skip without the data.
- [ ] **Step 3: Write owner-review crops**: save the composition TIFF, a 100% crop along the whole horizon in strips, the `horizon-check` view and the `α` raster to a folder, and send the folder's key files to the owner with `SendUserFile`.
- [ ] **Step 4: Owner gate.** Stop and ask the owner to judge: no doubled ridge, no doubled stars, no gap at 100%. If the ridge doubles, record the cause in Q-055 (the S2 11.6 px residual is the first suspect) and decide with the owner whether to revisit the S2 matching view before Part B. Do not start Part B before this answer.
- [ ] **Step 5: Commit** `test: real-data acceptance of the CPU composition`.

---

## Part B — GPU compositor and layer views

### Task 8: Layered GPU scene

**Files:**
- Modify: `src/astromosaic/pipeline/gpu_scene.py` (`GpuPanel.layer: int = 0`, `GpuScene.layers: tuple[int, ...]`, `GpuScene.alpha_sigma: float = ALPHA_SIGMA_PX`), `src/astromosaic/pipeline/mosaic.py` (`_gpu_scene` builds the panels of both prepared sets; `preview_mosaic` accepts the ground set)
- Test: `tests/numerical/test_gpu_scene.py` (extend)

**Interfaces:**
- Consumes: Task 3 `layered_raster`, `_PreparedMosaic` pairs; the existing `GpuPanel.valid` texture carries each layer's valid mask (sky label for layer 0, ground label for layer 1; refined labels from Task 5 enter through the decode cache).
- Produces: `GpuPanel.layer` (0 sky, 1 ground), `_gpu_scene(sky, raster, context, ground=None, byte_limit=...)`.

- [ ] **Step 1: Write the failing tests:** `test_scene_holds_both_layers_with_their_ids`; `test_scene_without_a_ground_set_is_unchanged` (existing tests keep passing); `test_scene_bytes_include_ground_panels_and_respect_the_limit`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_gpu_scene.py -v`; expected FAIL on the new tests.
- [ ] **Step 3: Implement** the fields and the two-set scene build.
- [ ] **Step 4: Run** `.venv\Scripts\pytest.exe tests/numerical/test_gpu_scene.py tests/numerical/test_gpu_detail.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: layered GPU scene`.

### Task 9: GPU compositor, two passes and the `α` blend

**Files:**
- Modify: `src/astromosaic/ui/gpu_mosaic.py` (`GpuMosaicCompositor.accumulate`/`render`), shader sources in the same module
- Test: `tests/numerical/test_gpu_mosaic.py` (extend; GL-dependent tests keep the module's existing skip when no GL is available)

**Interfaces:**
- Consumes: Task 8 scene; `accumulation_target()`; `offscreen_compositor()`.
- Produces: `GpuMosaicCompositor.render(..., view: LayerView = "composite")`: the sky pass and the ground pass draw into two accumulation targets; a final pass computes `α` as the Gaussian-smoothed ground coverage and blends as in `blend_layers`, honouring `view`.

- [ ] **Step 1: Write the failing tests** with `offscreen_compositor()`: `test_gpu_composite_matches_cpu_composite` (synthetic two-layer scene; mean absolute difference ≤ 1e-3 of the signal range, as the module's existing CPU-vs-GPU tests do); `test_star_centroids_agree_within_0_05_px_in_tan_zea_and_car` (bright synthetic stars, GPU vs CPU centroid shift ≤ 0.05 px in each projection); `test_view_switch_returns_each_layer_alone`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_gpu_mosaic.py -v`; expected FAIL on the new tests (or skip without GL; then run on the owner's machine before the gate).
- [ ] **Step 3: Implement** the two targets and the blend shader; keep the single-layer path untouched when `scene.layers == (0,)`.
- [ ] **Step 4: Run** `.venv\Scripts\pytest.exe tests/numerical/test_gpu_mosaic.py tests/integration/test_gpu_settings.py -q`; expected PASS.
- [ ] **Step 5: Commit** `feat: GPU two-layer compositor`.

### Task 10: Layer views in the desktop

**Files:**
- Modify: `src/astromosaic/ui/sky_viewport.py` (view state and the *Composite / Sky only / Ground only / Horizon check* switch), `src/astromosaic/ui/project_window.py` (the switch's menu entry, enabled only with a current ground solution), a new small widget module `src/astromosaic/ui/layer_view.py` for the switch and the gap-report label, so `project_window.py` (3310 lines, review finding F1) does not grow
- Test: `tests/integration/test_desktop_layer_view.py`

**Interfaces:**
- Consumes: `LayerView`, `LayerReport` (the gap report appears in the layer view), `preview_project_layer`.
- Produces: `LayerViewBar(QWidget)` with `view_changed = Signal(str)` and `set_report(report: LayerReport | None)`. The view is a preview aid and never reaches an export (spec §8.4).

- [ ] **Step 1: Write the failing tests** (offscreen Qt, as `test_desktop_sky_ground.py` does): `test_view_switch_is_disabled_without_a_ground_solution`; `test_switching_the_view_requests_that_layer`; `test_export_ignores_the_preview_view`; `test_gap_report_label_shows_the_widest_gap_and_filled_area`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_desktop_layer_view.py -v`; expected FAIL.
- [ ] **Step 3: Implement** the widget and the two small hooks in the project window and the viewport.
- [ ] **Step 4: Run** `.venv\Scripts\pytest.exe tests/integration/test_desktop_layer_view.py tests/integration/test_desktop_sky_ground.py -q`; expected PASS. Open the window on the second monitor and check the four views on `pano16-denoise` by eye.
- [ ] **Step 5: Commit** `feat: layer views in the sky viewer`.

### Task 11: Records, graph and the S3 close

**Files:**
- Modify: `docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md` (S3 result under §11), `progression.md`, `questions_open_topics.md` (Q-055 update from the owner gate, new Q-060 for columns without a boundary, the manifest-17 note that `G` is not stored), `docs/core_base_update.md`, `graphify-out` via `.tooling\graphify-venv\Scripts\graphify.exe update .`
- Test: none (documentation); run the full suite.

- [ ] **Step 1: Run** `.venv\Scripts\pytest.exe --continue-on-collection-errors -q`; expected: only the known failure and the 7 known collection errors. Run `.venv\Scripts\ruff.exe check src tests` (clean) and `.venv\Scripts\mypy.exe` (not above 26 errors).
- [ ] **Step 2: Write the records.** Spec §11 S3 *Result* with the measured numbers (owner verdict, ratio, centroid agreement), the decisions list above, and what moved to S4. `progression.md` entry and Current State.
- [ ] **Step 3: Review the branch** with a fresh reviewer on the whole diff; fix findings in one wave.
- [ ] **Step 4: Commit** `docs: S3 composition records`, then finish with `superpowers:finishing-a-development-branch`.

## Self-review notes

- Spec coverage: §8.1 → Task 1; §8.2 → Task 4; §8.3 and `α` → Task 3 (with refinement in Task 5); §9 CPU → Tasks 2, 3; §9 GPU → Tasks 8, 9; §8.4 layer views → Task 10; §9 exports and §10 CLI → Task 6; §11 S3 acceptance → Tasks 7, 9. Not in S3 by design: drag target, typed offsets, *Ground exposure*, `set-ground-offset` (S4), ground tonal solve (S5), retirement of the 2D path (S5).
- Names used across tasks: `GroundLayerPlacement`, `place_ground_layer`, `gap_band_px`, `_verified_ground_inputs`, `LayerView`, `layered_raster`, `ground_alpha`, `blend_layers`, `LayerReport`, `GapModel`, `GapFilledSource`, `refine_labels`, `refinement_halo`, `ALPHA_SIGMA_PX`.
- Sizing: eleven tasks. Part A (Tasks 1–7) ends in an owner-visible composition and a real decision point; if the owner gate shows doubling, only Part A work is at stake.
