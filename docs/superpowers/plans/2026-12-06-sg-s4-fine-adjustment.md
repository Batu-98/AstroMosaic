# SG S4 — Layered GPU Viewport and Ground Fine Adjustment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Sky + Ground composition fast and live in the GPU viewport (S4a), then let the owner drag, type and reset a ground-layer offset and a ground exposure, in the desktop and the CLI (S4b).

**Architecture:** S4a feeds the existing layered `GpuScene` (`_gpu_scene(..., ground=...)`, `GpuMosaicCompositor._render_layers`) to the interactive `OpenGLPreview` and removes the dominant composition cost found by profiling. S4b stores a user offset `ΔG` (yaw, pitch, roll in degrees) and a ground EV in the project (manifest 18). `ΔG` left-multiplies the automatic ground rotations inside `_verified_ground_inputs`, so CPU export and preview agree; the GPU viewer applies the same `ΔG` and EV as uniforms during a drag, with no rebuild.

**Tech Stack:** Python 3.13 (`.venv`), PySide6 / QOpenGLWidget, NumPy, SciPy `Rotation`, pytest, Ruff, mypy. Tools run from `.venv\Scripts\`.

**Spec:** [2026-12-06-sg-s4-fine-adjustment-design.md](../specs/2026-12-06-sg-s4-fine-adjustment-design.md); parent [2026-12-04-sky-ground-workflow-design.md](../specs/2026-12-04-sky-ground-workflow-design.md) Sections 8.4, 8.5, 9.

## Global Constraints

- Use `.venv\Scripts\python.exe` (3.13), never system `python`.
- Processing and CLI code stay Qt-free; no numerics in widgets (AGENTS.md section 4).
- CPU path stays available and is the reference; GPU falls back to CPU on failure.
- float32 image data, float64 geometry; no full output-sized buffer per layer; tiled, cancellable.
- Simple-mode exports stay byte-identical to the previous build apart from the version stamp.
- `_GROUND_SCHEMA_VERSION = 17` already exists (ground solution). The ground offset is **manifest version 18**; older manifests open with zero offset and zero EV. (The design doc says 17; this plan supersedes it: Task 0 fixes the doc.)
- Targets: composition export time ≤ 2x the sky-only export (warm cache); P95 frame time ≤ 33 ms while dragging the ground layer on `pano16-denoise`; typed vs dragged offset within 1e-6°; preview vs export within 0.05 px in TAN, ZEA, CAR.
- Real data for acceptance numbers: `pano16-denoise` (master), `pano16`, `panaroma1` ([regression set](../../regression-set.md)). Synthetic scenes (`tests/composition_scene.py::scene_project`) for unit tests.
- Open test windows on the second monitor when available. Commits are small; end messages with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Records (AGENTS.md section 8): append a `progression.md` entry per stage, update Q-060, update the "Current State" block.

## Review Focus

- A project with a ground solution but a zero offset and zero EV must render exactly as S3 did (byte-identical composition TIFF).
- An offset of exactly 360° or a roll of ±180° must not break the quaternion math or the saved value (normalized, round-trips).
- Dragging while a ground-only frame or panel is left out (other sky frame) must not crash; left-out panels stay left out.
- A project in *Simple* mode, or with no current ground solution, must refuse `set-ground-offset` with a clear error and show no ground drag target.
- Cancelling a drag (Esc) or an undo after reopening a saved project must restore the saved offset, not the automatic one.
- GPU unavailable or scene too large: the layer switch and the drag must fall back to the CPU preview without a stack trace.

---

## Stage S4a — Layered GPU viewport and composition speed

### Task 0: Correct the design doc and record the plan

**Files:**
- Modify: `docs/superpowers/specs/2026-12-06-sg-s4-fine-adjustment-design.md` (every "manifest version 17" → "18", and note that 17 holds the ground solution)
- Modify: `questions_open_topics.md` (Q-060 next action: "S4a/S4b plan: docs/superpowers/plans/2026-12-06-sg-s4-fine-adjustment.md")

- [ ] **Step 1: Edit the design doc** — replace "version 17" with "version 18" in Sections 3, 6, 7 and add the sentence "Version 17 already stores the ground solution." to Section 3.
- [ ] **Step 2: Edit Q-060** next action to link this plan.
- [ ] **Step 3: Commit** `docs: SG S4 plan, offset stored in manifest 18`.

### Task 1: Composition timing harness

**Files:**
- Create: `tools/composition_benchmark.py`
- Test: `tests/numerical/test_composition_benchmark.py`

**Interfaces:**
- Produces: `def time_exports(project_path: Path, work_dir: Path, *, repeats: int = 1) -> dict[str, float]` returning wall seconds for keys `"sky"`, `"composition"`, `"ratio"` (composition / sky), each export run twice and the warm (second) run reported. CLI: `python tools/composition_benchmark.py PROJECT.astromosaic --work-dir DIR`, prints one JSON object.
- Consumes: `astromosaic.storage.project` export functions already used by `astromosaic project export` (`render_project_layer`).

- [ ] **Step 1: Write the failing test** `test_time_exports_reports_both_layers_and_a_ratio`: build `scene_project(tmp_path)` from `tests/composition_scene.py`, save it, call `time_exports`, assert keys `{"sky","composition","ratio"}`, all > 0, and `ratio == pytest.approx(composition / sky)`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_composition_benchmark.py -v`; expect FAIL (module missing).
- [ ] **Step 3: Implement** `time_exports` using `time.perf_counter` around `render_project_layer(project, layer, destination, JobContext…)` for `"sky"` then `"composition"`, warm cache = second run of each. Add the `argparse` entry point.
- [ ] **Step 4: Run test; expect PASS.**
- [ ] **Step 5: Measure the baseline** on `pano16-denoise` (path in `docs/regression-set.md`): `.venv\Scripts\python.exe tools/composition_benchmark.py <project> --work-dir <scratch>`. Write the three numbers into the S4a section of `progression.md` (baseline).
- [ ] **Step 6: Commit** `feat: composition vs sky export timing harness`.

### Task 2: Profile and remove the dominant composition cost

**Files:**
- Modify (decided by the profile): most likely `src/astromosaic/pipeline/composition.py` (`layered_raster.render`: the second `sky.try_tile(..., plain=True)` per horizon tile, the halo-grown ground `try_tile`), `src/astromosaic/pipeline/horizon_gap.py`, `src/astromosaic/storage/project.py` (`_layer_sets`, repeated cache work)
- Test: `tests/numerical/test_composition.py`

**Interfaces:**
- Consumes: `time_exports` (Task 1).
- Produces: unchanged public signatures (`layered_raster(sky, ground, *, view)`); output pixels unchanged.

- [ ] **Step 1: Profile one composition export** of `pano16-denoise` with `cProfile` (`-m cProfile -o profile.out`) from the benchmark; write the top 15 cumulative entries and the per-phase seconds (prepare, sky tiles, ground tiles, blend, gap-fill re-render) in the `progression.md` entry. Do not guess; the fix follows the largest entry.
- [ ] **Step 2: Write the failing test** that pins the saving the profile points to, in the form "work count": e.g. `test_gap_plain_render_runs_only_for_tiles_the_gap_can_touch` counting `sky.try_tile` calls with `plain=True` on `scene_project` and asserting it equals the number of tiles that straddle the horizon (adapt the assertion to the actual fix). Also keep `test_layered_raster_has_a_single_ridge_edge_in_every_column` and the whole `tests/numerical/test_composition.py` green.
- [ ] **Step 3: Run; expect FAIL** on the new count test.
- [ ] **Step 4: Implement the fix** the profile selected. The composited output must stay equal to before: add `test_fix_keeps_pixels_identical` comparing `layered_raster` output (all views) against a stored reference array generated from the pre-fix code on `scene_project` (commit the reference in `tests/fixtures/` only if under 200 KB, otherwise compare against a re-render with the optimization disabled via an internal flag).
- [ ] **Step 5: Run** `.venv\Scripts\pytest.exe tests/numerical/test_composition.py tests/integration/test_composition_export.py -v`; expect PASS.
- [ ] **Step 6: Re-measure** with the harness. If the ratio is still above 2.0, repeat steps 1 to 5 on the next-largest entry; stop only at ≤ 2.0 or when the owner accepts a recorded exception. Record before/after in `progression.md` and update Q-060 item 2.
- [ ] **Step 7: Commit** `perf: composition export within 2x of the sky export`.

### Task 3: Layered scene in the preview job

**Files:**
- Modify: `src/astromosaic/storage/project.py` (`preview_project_layer`: add `gpu_scene: bool = False`; for `layer == "composition"` in a sky-ground project pass `make_scene=partial(_gpu_scene, sky, raster, context, ground=ground_set)` to `_preview_raster`)
- Modify: `src/astromosaic/ui/mosaic_job.py:377` (`preview_project_layer(..., gpu_scene=self.gpu_scene)`)
- Test: `tests/integration/test_composition_export.py` (or new `tests/integration/test_layered_scene.py`)

**Interfaces:**
- Consumes: `_gpu_scene(mosaic, raster, context, byte_limit, *, ground)`; `_layer_sets(project, context, photo=...)` yielding `(sky, ground_set, ground)`.
- Produces: `PreviewFrame.gpu_scene` is a `GpuScene` with `scene.layers == (0, …, 1, …)` for a composition preview with `gpu_scene=True`; `None` for views that are not the composition layer (ground-only layer preview keeps the CPU frame).

- [ ] **Step 1: Write the failing test** `test_composition_preview_carries_a_two_layer_scene`: `scene_project` (needs decode caches; use the fixture helper the existing GPU scene tests use), call `preview_project_layer(project, "composition", ctx, gpu_scene=True)`; assert `frame.gpu_scene is not None` and `set(frame.gpu_scene.layers) == {0, 1}`.
- [ ] **Step 2: Run; expect FAIL** (`unexpected keyword gpu_scene`).
- [ ] **Step 3: Implement** the parameter and `make_scene`; scene stays `None` when `_gpu_scene` returns `None` (byte limit, missing pyramid), keeping the CPU display.
- [ ] **Step 4: Run test; PASS.** Run `tests/integration/test_desktop_layer_view.py` to confirm nothing regressed.
- [ ] **Step 5: Commit** `feat: composition preview builds the layered GPU scene`.

### Task 4: Viewport shows the layered scene and switches layer views as a uniform

**Files:**
- Modify: `src/astromosaic/ui/preview_gl.py` (`OpenGLPreview._paint_scene`, `_scene_ready`; add `set_layer_view(view: LayerView) -> None`)
- Modify: `src/astromosaic/ui/sky_viewport.py` (`SkyViewport.set_layer_view(view: LayerView) -> None`, forwards to the GL canvas; no-op on the raster canvas)
- Modify: `src/astromosaic/ui/project_window.py` (`_layer_view_changed`, ~line 1227: when `viewport.gpu_scene_enabled` and the displayed frame has a layered `gpu_scene`, call `viewport.set_layer_view(self.layer_view_bar.view)` and skip the preview job; otherwise request the CPU job as today)
- Test: `tests/integration/test_desktop_layer_view.py`, `tests/numerical/test_gpu_layer_scene.py` (GPU offscreen, skipped without OpenGL, like existing GPU tests)

**Interfaces:**
- Consumes: `GpuMosaicCompositor.render(..., view: LayerView, alpha_sigma)` with the layered path `_render_layers`.
- Produces: `OpenGLPreview.set_layer_view(view)` stores the view; the next `paintGL` passes it to `_render_layers`; the `α` view is shown as gray.

- [ ] **Step 1: Write the failing tests:** (a) `test_switching_view_with_a_scene_does_not_request_a_job`: window with `use_gpu=True` stubbed canvas reporting `scene_active`, select `"ground"`, assert no `MosaicPreviewJob` was created and `viewport` view is `"ground"`; (b) GPU test `test_viewport_paint_matches_offscreen_layer_render` rendering each of the four views through `OpenGLPreview` grab vs `GpuMosaicCompositor.render` within 1e-3.
- [ ] **Step 2: Run; expect FAIL.**
- [ ] **Step 3: Implement** `set_layer_view` on both widgets and the `project_window` branch; `_paint_scene` calls `compositor.render(..., view=self._layer_view)` for scenes with ground panels.
- [ ] **Step 4: Run both test files; PASS (GPU test skips only when no OpenGL).**
- [ ] **Step 5: Commit** `feat: GPU viewport shows layered scenes and layer views`.

### Task 5: Alpha export reachable from the desktop and the photo CLI

**Files:**
- Modify: `src/astromosaic/cli/project.py` (`export-photo`: add `--alpha-output PATH`, same help text as `export`)
- Modify: `src/astromosaic/ui/project_window.py` and `src/astromosaic/ui/export_review.py` (checkbox *Also write the ground blend weight*, enabled for composition in Sky + Ground mode; passes `alpha_destination` through the existing `ExportRequest`)
- Test: `tests/integration/test_composition_export.py`, `tests/integration/test_desktop_sky_ground.py`

**Interfaces:**
- Consumes: `render_project_composition_photo(..., alpha_destination: Path | None)` (already used at `cli/project.py:751`).
- Produces: `astromosaic project export-photo P -o out.tif --layer composition --alpha-output a.tif` writes both TIFFs.

- [ ] **Step 1: Failing tests:** `test_export_photo_writes_the_alpha_raster` (CLI `main([...])` on `scene_project`, assert `a.tif` exists, is single-channel float, values in [0, 1]); `test_export_dialog_alpha_option_only_for_composition`.
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement** the flag and checkbox. **Step 4: Run; PASS.**
- [ ] **Step 5: Commit** `feat: alpha export option in desktop and export-photo`.

### Task 6: S4a acceptance run and record

**Files:** `progression.md`, `questions_open_topics.md` (Q-060), `docs/core_base_update.md` (SG S3/S4 status).

- [ ] **Step 1: Run the checks:** `.venv\Scripts\pytest.exe`, `.venv\Scripts\ruff.exe check src tests`, `.venv\Scripts\mypy.exe`; all pass.
- [ ] **Step 2: Measure on `pano16-denoise`:** composition/sky ratio ≤ 2.0 (Task 1 harness); preview vs export agreement within 0.05 px in TAN, ZEA, CAR (existing agreement test, extended to composition views if missing); Simple-mode export byte-identical to the last build.
- [ ] **Step 3: Run the desktop on the second monitor with GPU on:** all four layer views show without a preview job; record screenshots paths or a short note.
- [ ] **Step 4: Update records:** `progression.md` entry (what changed, measured numbers, what is next), Q-060 closure items 2 and 4 with evidence, status line in `core_base_update.md`.
- [ ] **Step 5: Commit** `docs: S4a results and Q-060 update`.

---

## Stage S4b — Adjustment controls

### Task 7: Offset model and its composition with automatic `G`

**Files:**
- Create: `src/astromosaic/alignment/ground_offset.py`
- Test: `tests/numerical/test_ground_offset.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True, slots=True) class GroundOffset: yaw: float = 0.0; pitch: float = 0.0; roll: float = 0.0; ev: float = 0.0` (degrees and EV; `is_zero` property).
  - `def offset_matrix(offset: GroundOffset) -> NDArray[np.float64]`: 3×3 rotation, yaw about the render up axis, pitch about the render right axis, roll about the view axis (the same axis convention as `pipeline/sky_pose.py`, so the numbers match the R4c yaw/pitch/roll fields).
  - `def apply_offset(placement: GroundLayerPlacement, offset: GroundOffset) -> GroundLayerPlacement`: every rotation vector becomes `rotvec(offset_matrix @ matrix(rotvec))`; `references`, `fallback_groups`, `drift_deg` unchanged.
  - `def ev_gain(ev: float) -> float` = `2.0 ** ev`.
- Consumes: `GroundLayerPlacement` from `alignment/ground_placement.py`.

- [ ] **Step 1: Write failing tests:** `test_zero_offset_returns_the_same_rotations` (exact equality); `test_yaw_only_turns_the_view_direction_by_that_angle` (angle between camera axis before/after equals the typed yaw within 1e-9°); `test_roll_180_and_yaw_360_normalize` (offset (360, 0, 180) gives a valid rotation and `apply_offset` is deterministic); `test_ev_gain_is_a_power_of_two` (`ev_gain(1) == 2.0`, `ev_gain(-1) == 0.5`); `test_dragged_and_typed_offsets_agree` (building the offset from a sequence of small drag increments via `offset_matrix` composition equals the typed total within 1e-6°; this pins acceptance).
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement** with SciPy `Rotation` in float64. **Step 4: Run; PASS.** **Step 5: Commit** `feat: ground offset model`.

### Task 8: Store the offset (manifest 18), render with it, and history

**Files:**
- Modify: `src/astromosaic/storage/project.py` (`MosaicProject.ground_offset: GroundOffset = GroundOffset()`; `_GROUND_OFFSET_SCHEMA_VERSION = 18` chosen when the offset is not zero; encode `"ground_offset": {yaw, pitch, roll, ev}`; decode with default zero for versions < 18; in `_verified_ground_inputs` replace the `placement` by `apply_offset(placement, project.ground_offset)`; the ground set's panel `correction` gain gets `ev_gain(ev)` through `_share_tone`)
- Modify: `src/astromosaic/ui/edit_history.py` users: the project history already versions whole `MosaicProject` values, so no change is expected; verify with a test.
- Test: `tests/integration/test_project.py`, `tests/integration/test_ground_render_inputs.py`, `tests/integration/test_desktop_project_history.py`

**Interfaces:**
- Consumes: `GroundOffset`, `apply_offset`, `ev_gain` (Task 7).
- Produces: `MosaicProject.ground_offset`; `replace(project, ground_offset=GroundOffset(...))` renders the shifted ground in CPU export and preview.

- [ ] **Step 1: Failing tests:** `test_zero_offset_composition_is_byte_identical_to_s3` (render `scene_project` composition TIFF with default offset and compare the pixels with the render of a project object that never had the field; equal); `test_offset_round_trips_through_save_and_reopen` (values equal within 1e-12, version 18 only when non-zero, 17 otherwise); `test_nonzero_offset_moves_the_ridge` (render composition, the ground-only view shifts by ≥ the expected pixels); `test_ev_scales_ground_only_view` (ground-only mean ratio equals `2**ev` within 1e-3); `test_history_undoes_an_offset_edit` (commit offset change on the draft history, undo restores the saved offset).
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement** the field, schema, decode, and the two render hooks. **Step 4: Run these tests plus `tests/integration/test_project.py`; PASS.**
- [ ] **Step 5: Commit** `feat: saved ground offset and exposure (manifest 18)`.

### Task 9: CLI `set-ground-offset`

**Files:**
- Modify: `src/astromosaic/cli/project.py` (new subcommand; follow `set-mode`/`set-role`: writes a project copy with `-o`)
- Test: `tests/integration/test_composition_export.py` (or `tests/integration/test_cli_ground_offset.py`)

**Interfaces:**
- Produces: `astromosaic project set-ground-offset PATH -o COPY [--yaw D] [--pitch D] [--roll D] [--ev EV] [--reset]`; unspecified values keep the saved ones; `--reset` zeroes all four; errors (exit code 2, message names the cause) for Simple mode or a missing ground solution; JSON summary of the saved offset printed to stdout.

- [ ] **Step 1: Failing tests:** `test_set_ground_offset_saves_a_copy_with_the_values`; `test_reset_restores_automatic`; `test_refused_in_simple_mode_with_a_clear_message`; `test_cli_export_matches_render_with_the_same_offset` (CLI-saved copy exported with `export --layer composition` equals the in-process render with `replace(project, ground_offset=…)`, pixel-equal).
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement.** **Step 4: Run; PASS.** **Step 5: Commit** `feat: project set-ground-offset command`.

### Task 10: Typed controls in Mosaic Settings → Layers

**Files:**
- Modify: `src/astromosaic/ui/project_settings.py` (a *Layers* group: yaw, pitch, roll `QDoubleSpinBox` 0.01° steps, range ±180, *Ground exposure* EV spinbox 0.01 steps range ±6, *Reset to automatic*; enabled only for Sky + Ground with a current ground solution), `src/astromosaic/ui/project_window.py` (apply → `replace(project, ground_offset=…)`, one history step labelled "Adjust ground layer")
- Test: `tests/integration/test_desktop_sky_ground.py`

**Interfaces:**
- Consumes: `GroundOffset`.
- Produces: `ProjectSettingsDialog.ground_offset() -> GroundOffset`; the window applies it live in the preview and saves it with the project.

- [ ] **Step 1: Failing tests:** `test_layers_fields_hold_the_saved_offset`; `test_typing_an_offset_creates_one_history_step_and_requests_a_preview`; `test_reset_to_automatic_zeroes_the_fields`; `test_layers_group_disabled_without_a_ground_solution`.
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement.** **Step 4: Run; PASS.** **Step 5: Commit** `feat: ground offset fields in Mosaic Settings`.

### Task 11: Drag target and live GPU ground drag

**Files:**
- Create: `src/astromosaic/pipeline/ground_drag.py` (Qt-free, modeled on `sky_drag.py`)
- Modify: `src/astromosaic/ui/sky_viewport.py` (drag target state, `set_drag_target(target: Literal["panorama", "ground"])`, route left drag to yaw/pitch and right drag to roll of the offset, Shift axis hold, Esc cancel), `src/astromosaic/ui/preview_gl.py` (uniforms for `ΔG` matrix and EV gain applied to the ground pass; `set_ground_adjust(matrix, gain)`), `src/astromosaic/ui/gpu_mosaic.py` (the layered pass reads the uniforms; no texture rebuild), `src/astromosaic/ui/project_window.py` (target switch *Drag: Panorama | Ground layer* beside the layer view bar, visible only for the composition layer; on release commit one history step)
- Test: `tests/numerical/test_ground_drag.py`, `tests/numerical/test_gpu_layer_scene.py`, `tests/integration/test_desktop_sky_ground.py`

**Interfaces:**
- Produces:
  - `class GroundDrag` with `begin(offset: GroundOffset, mode: Literal["move","roll"], point: tuple[float, float], spec: RenderSpec) -> GroundDrag | None`, `update(point, *, lock: bool = False) -> GroundOffset`, `finish() -> GroundOffset` (same shape as `SkyDrag` in `pipeline/sky_drag.py`).
  - `OpenGLPreview.set_ground_adjust(matrix: NDArray[np.float64], gain: float) -> None`.
- Consumes: `offset_matrix`, `ev_gain` (Task 7), `GpuMosaicCompositor` layered path.

- [ ] **Step 1: Failing tests:** `test_ground_drag_matches_typed_offset` (a drag from p0 to p1 returns an offset equal to the typed offset that moves the same ground point, within 1e-6°; pins acceptance); `test_shift_holds_one_axis`; `test_gpu_uniform_matches_cpu_render` (GPU composite with `set_ground_adjust` equals the CPU composition of the same offset within 1e-3, skipped without OpenGL); `test_target_switch_routes_drag_to_ground_not_view` (window-level: with target "ground" a left drag leaves `project.render` unchanged and changes `ground_offset` on release); `test_escape_cancels_a_ground_drag` (offset equals the saved one).
- [ ] **Step 2: Run; FAIL.** **Step 3: Implement** `ground_drag.py` first (pure numeric), then the uniforms, then the widgets. **Step 4: Run; PASS.**
- [ ] **Step 5: Frame-time check:** add `tools/ground_drag_frame_time.py` that scripts 200 drag steps on a project through the offscreen viewport and prints P50/P95 frame time; run on `pano16-denoise` with GPU; P95 must be ≤ 33 ms. Re-run the R4c panorama drag measurement (same script mode `--target panorama`) to prove it did not slow down.
- [ ] **Step 6: Commit** `feat: drag the ground layer live on the GPU`.

### Task 12: S4b acceptance, packaged beta and records

**Files:** `progression.md`, `questions_open_topics.md`, `docs/core_base_update.md`, `docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md` (S4 result paragraph), `pyproject.toml` (next beta), `docs/windows-release.md` follow-up as the skill requires.

- [ ] **Step 1: Full checks:** pytest, Ruff, mypy, `poetry check --lock`; all pass.
- [ ] **Step 2: Acceptance numbers** on `pano16-denoise`: P95 drag frame time ≤ 33 ms; typed vs dragged within 1e-6°; CLI and desktop exports of the same offset match; save/reopen keeps offset and EV; *Reset to automatic* gives S3's bytes; undo/redo cover drag, typed edit, reset, EV.
- [ ] **Step 3: Build and verify the packaged beta** with the `windows-beta-handoff` skill (version advance, `BUILD-INFO.json`, packaged check of the changed workflow).
- [ ] **Step 4: Owner check** on `pano16-denoise`: drag, typed offset, EV. Record the outcome.
- [ ] **Step 5: Update records:** `progression.md` entry and Current State, Q-060 closure (or the remaining items), `core_base_update.md` SG status (S4 done, next S5), ADR not needed (no architecture change).
- [ ] **Step 6: Commit** `docs: S4 results`.
