# S3 (two-layer composition) code review

- **Date:** 2026-12-06
- **Reviewer:** agent review (no code changes)
- **Scope:** the S3 two-layer composition section on branch `sg3-composition`, merged at `c50978f` (`0124c9e..5d012e8`, 35 files changed, +3194 / -71 lines):
  - [`alignment/ground_placement.py`](../src/astromosaic/alignment/ground_placement.py) — automatic `G` placement (`place_ground_layer`, `gap_band_px`) and pan-axis-leveled fallback (`_level`)
  - [`pipeline/composition.py`](../src/astromosaic/pipeline/composition.py) — two-layer tiled composition (`layered_raster`, `ground_alpha`, `blend_layers`, `LayerView`)
  - [`pipeline/horizon_gap.py`](../src/astromosaic/pipeline/horizon_gap.py) — star-masked gap surface fit (`fit_gap_model`) and position-hashed fill source (`GapFilledSource`)
  - [`pipeline/edge_refine.py`](../src/astromosaic/pipeline/edge_refine.py) — guided-filter label refinement (`refine_labels`, `EdgeRefiner`, `refinement_halo`)
  - [`pipeline/mosaic.py`](../src/astromosaic/pipeline/mosaic.py), [`pipeline/gpu_scene.py`](../src/astromosaic/pipeline/gpu_scene.py), [`io/__init__.py`](../src/astromosaic/io/__init__.py), [`pipeline/photo_color.py`](../src/astromosaic/pipeline/photo_color.py), [`core/masks.py`](../src/astromosaic/core/masks.py) — layered render hooks, `LayerReport`, `GAP_FILL_CODE`, `select_content`, cache keys (`foreground_fingerprint`, `content_key`), and layered `GpuScene`
  - [`storage/project.py`](../src/astromosaic/storage/project.py), [`cli/project.py`](../src/astromosaic/cli/project.py) — `_verified_ground_inputs`, `_layer_sets`, `_share_tone`, `render_project_layer`, `render_project_composition_photo`, `--layer ground`, `--alpha-output`
  - [`ui/gpu_mosaic.py`](../src/astromosaic/ui/gpu_mosaic.py), [`ui/layer_view.py`](../src/astromosaic/ui/layer_view.py), [`ui/project_window.py`](../src/astromosaic/ui/project_window.py), [`ui/export_review.py`](../src/astromosaic/ui/export_review.py), [`ui/command_panel.py`](../src/astromosaic/ui/command_panel.py), [`ui/mosaic_job.py`](../src/astromosaic/ui/mosaic_job.py), [`ui/preview_state.py`](../src/astromosaic/ui/preview_state.py) — GPU two-layer blend shader, `LayerViewBar` widget, preview state, and UI wiring
  - Tests: `test_ground_placement.py`, `test_composition.py`, `test_horizon_gap.py`, `test_edge_refine.py`, `test_gpu_mosaic.py`, `test_gpu_scene.py`, `test_ground_render_inputs.py`, `test_composition_export.py`, `test_desktop_layer_view.py`, `test_real_composition.py`.

## Verdict

S3 delivers a clean, Qt-free CPU composition pipeline, deterministic position-hashed gap fill, tiling-independent guided-filter edge refinement, offscreen GPU parity, and a restrained UI footprint (`ui/project_window.py` grew by only 23 lines because the switch and report live in `ui/layer_view.py`). All 57 synthetic unit/integration tests pass (1 skipped) and Ruff is clean on the S3 modules.

Unlike S1 and S2, however, S3 has **two concrete correctness bugs** in the cached and edge-case paths (`F1`, where `CachedPanelSource` / `PhotoTileSource` hides `GapFilledSource` so `plain=True` stops working, zeroing gap/fallback reports while still running a redundant sky tile render on every horizon tile; and `F2`, where `spread == 0` falsely triggers `fallback=True`), **a major hot-path bottleneck** (`F3`, full-tile padded `distance_transform_edt` and float64 Gaussian passes inside `GapFilledSource`) that directly explains much of the Q-060 slowdown, and **several spec gaps** (`S1`–`S5`).

## Strengths

1. **Clean architectural boundaries and restrained UI diff.** `ground_placement`, `composition`, `horizon_gap`, and `edge_refine` stay completely free of Qt and OpenGL, matching `AGENTS.md` §4. Extracting `LayerViewBar` into [`ui/layer_view.py`](../src/astromosaic/ui/layer_view.py) kept [`ui/project_window.py`](../src/astromosaic/ui/project_window.py) to +23 lines, directly honoring S1 finding F1.
2. **Tiling-independent, deterministic rendering.** Position-hashed Box-Muller noise (`_hash_normal`), explicit `refinement_halo`, halo-grown `ground_alpha`, and explicit decode-cache provenance keys (`edge-refine-v1`, `horizon-gap-v2-{band}`, `foreground_fingerprint`) ensure previews, exports, and arbitrary tile grids agree and invalidate safely.
3. **Principled ground-layer geometry.** `place_ground_layer` computes `G = R_sky(k) · R_ground(k)^T` at the central *Sky + Ground* reference panel, tracks pairwise drift across candidates, and falls back to pan-axis-leveled alignment (`_level`) for *Ground*-only groups.
4. **Targeted test suite.** 57 unit, integration, GPU offscreen, and desktop tests cover placement, alpha blending, ridge continuity, tiling invariance, gap-fill statistics, stale-solution rejection, mixed channels, and preview/export isolation.

---

## Standards

Findings below are evaluated against `AGENTS.md`, `docs/core_base_update.md`, and the Fowler smell baseline (hard violations and bugs first, judgement calls after).

### F1 — `CachedPanelSource` / `PhotoTileSource` hides `GapFilledSource`, breaking gap reporting and duplicating horizon-tile work (hard bug)

In [`pipeline/mosaic.py`](../src/astromosaic/pipeline/mosaic.py#L1514-L1563), `_prepare_mosaic` replaces each panel's `source` with `CachedPanelSource` (when `photo_panels or intent == "preview"` at L1517) or `PhotoTileSource` (inside `_apply_tonal` at L1534), and only afterward inspects `getattr(p.source, "fit_fallback", False)` at L1563. Meanwhile, `_PreparedMosaic.try_tile` ([`pipeline/mosaic.py`](../src/astromosaic/pipeline/mosaic.py#L1054-L1060)) checks `isinstance(panel.source, GapFilledSource)` to switch to `panel.source.plain`.

Once `GapFilledSource` is wrapped:
1. `gap_fit_fallback` silently becomes `0` in all previews, photo exports, and tonal-solved exports.
2. `isinstance(panel.source, GapFilledSource)` is `False`, so `sky.try_tile(..., plain=True)` in [`pipeline/composition.py`](../src/astromosaic/pipeline/composition.py#L166-L175) **re-renders the exact same cached tile as `above`**, producing `above.tile.valid & ~plain.tile.valid == False` everywhere. As a result, `filled_px` and `max_gap_px` silently read `0` not only in photo mode (already noted in Q-060 item 3), but in **all cached previews and tonal-solved scientific renders**, while still paying the cost of rendering every horizon tile twice.

**Suggested fix:** Record `gap_fit_fallback` before `_decoded_panels` / `_apply_tonal` wraps `source`, and propagate/mark gap pixels explicitly (or preserve a `plain` / un-filled cache key) instead of relying on `isinstance(panel.source, GapFilledSource)` after wrapping.

### F2 — `spread == 0` drops all samples and triggers false gap-fit fallback (hard bug)

In [`pipeline/horizon_gap.py`](../src/astromosaic/pipeline/horizon_gap.py#L118-L122):

```python
centre = np.median(residual[keep])
spread = 1.4826 * np.median(np.abs(residual[keep] - centre))
keep = (residual - centre < 3 * spread) & (residual - centre > -4 * spread)
```

When a synthetic or flat/quantized sky strip has zero MAD (`spread == 0.0`), `0 < 0` and `0 > 0` are both `False`, so `keep.sum()` drops to `0 < MIN_SAMPLES` on the first iteration and `fit_gap_model` falsely returns `GapModel(..., fallback=True)`.

**Suggested fix:** Guard `spread <= 0` (e.g., break out of the sigma-clip loop or require a positive floor before strict inequality filtering).

### F3 — Full-tile padded `distance_transform_edt` and float64 Gaussian passes on every tile needing fill (performance hotspot)

In [`pipeline/horizon_gap.py`](../src/astromosaic/pipeline/horizon_gap.py#L206-L271), every `GapFilledSource.read_tile` pads the request by `_margin = halo + band_px + _SMOOTH_HALO` (`+36` px) on all four sides, runs `distance_transform_edt(~sky)` over the entire padded `reach` tile, and whenever any single pixel needs fill (`_fill`), evaluates the 5-term polynomial surface and runs four float64 `gaussian_filter(..., sigma=12.0)` passes over the **entire** `reach` tile (not just the narrow strip around the boundary). Together with the redundant `plain=True` render in `F1` and calling `EdgeRefiner.for_panel` twice in `_layer_sets`, this directly contributes to the 7×–58× runtime regression recorded in Q-060 item 2.

### F4 — Missing `gap_band_px` cap, uncancellable strip loop, and ignored `budget` (robustness)

- [`storage/project.py`](../src/astromosaic/storage/project.py#L1253): `band = gap_band_px(ground.placement, ground.focal_px)` is passed directly without capping at a quarter of frame height (unlike S3 Plan Task 4 Step 3). Large `drift_deg` can blow up `_margin` in `GapFilledSource.tile_bytes` and exceed `working_bytes`.
- [`pipeline/edge_refine.py`](../src/astromosaic/pipeline/edge_refine.py#L96-L111): `EdgeRefiner.for_panel` reads 16 full-width strips from disk with no `JobContext` / `check_cancelled()` check, and `_layer_sets` runs it separately for both the sky set and the ground set on the same *Sky + Ground* panels (doubling I/O).
- [`pipeline/horizon_gap.py`](../src/astromosaic/pipeline/horizon_gap.py#L73-L77): `fit_gap_model` accepts `budget: int` and immediately discards it (`del budget`).

### F5 — `max_gap_px` measures per-tile column sum rather than widest contiguous gap, and preview counts use preview pixels (correctness)

In [`pipeline/mosaic.py`](../src/astromosaic/pipeline/mosaic.py#L1700-L1703) (`_write_raster`) and [L1765–L1768](../src/astromosaic/pipeline/mosaic.py#L1765-L1768) (`_preview_frame`):

```python
gap_filled += int(np.count_nonzero(gap))
gap_widest = max(gap_widest, int(gap.sum(axis=0).max(initial=0)))
```

`gap.sum(axis=0).max()` counts total bit-4 pixels per column within each individual tile rather than the longest contiguous gap run, and cannot accumulate a gap split across a horizontal tile boundary. In `_preview_frame`, `// samples**2` and `// samples` also divide per tile (truncating small fills to `0`) and report gap dimensions in downscaled preview pixels rather than output pixels.

### F6 — Brittle exception matching, unsafe `strict=True` zip, and non-atomic dual export (robustness / standards)

- [`storage/project.py`](../src/astromosaic/storage/project.py#L1380-L1396): `preview_project_layer` retries with `photo=True` by checking `"sRGB-encoded" not in str(error)` on `ValueError`, coupling control flow to an error string.
- [`storage/project.py`](../src/astromosaic/storage/project.py#L1291-L1292): `_share_tone` zips `sky_indices` with `sky.panels` using `strict=True`. If any sky panel failed to open or was dropped during `_open_sky_mosaic`, `zip(..., strict=True)` raises `ValueError` instead of matching by panel index/path.
- [`storage/project.py`](../src/astromosaic/storage/project.py#L1419-L1423): `render_project_layer` writes and commits `destination` before rendering `alpha_destination`. If rendering or writing `alpha_destination` fails or is cancelled, `destination` remains on disk as an incomplete export (`AGENTS.md` §6).

### F7 — Non-separable 2D Gaussian loop and per-render FBO allocation in GPU compositor (performance / S4 readiness)

In [`ui/gpu_mosaic.py`](../src/astromosaic/ui/gpu_mosaic.py#L96-L108), `_BLEND` evaluates a 2D `(2*radius + 1)^2` kernel per fragment (121 texture fetches per pixel at `radius = 5`, scaling quadratically with `sigma`). In addition, `_render_layers` ([L1197–L1272](../src/astromosaic/ui/gpu_mosaic.py#L1197-L1272)) creates and destroys 3 `QOpenGLFramebufferObject`s on every call. While acceptable for offscreen parity checks in S3, a separable 2-pass blur and cached FBOs will help hit S4's ≤ 33 ms interactive drag target.

### F8 — Minor style items and Fowler smells (judgement calls)

- **Wasted computation:** [`pipeline/composition.py`](../src/astromosaic/pipeline/composition.py#L148-L162) computes `alpha = ground_alpha(below.tile.valid, sigma)` unconditionally for `view == "horizon-check"` (`composite` is True, though `need_alpha` at L123 is False), only to discard `alpha` and use `np.full_like(alpha, 0.5)` at L162.
- **Stale FITS HISTORY comment:** [`pipeline/composition.py`](../src/astromosaic/pipeline/composition.py#L115) writes `"Layer codes 0 uncovered, 1 sky, 2 ground, 3 both."` without mentioning bit `4` (`GAP_FILL_CODE`).
- **Private cross-module imports (Smell — Feature Envy / coupling, same pattern as S2 F1):** `pipeline/composition.py` imports `_add_seconds`, `_PreparedMosaic`, `_RasterPlan`, `_RenderedTile`, `_Scale`, `_WorkingBudget` from `pipeline/mosaic.py`; `storage/project.py` imports `_PreparedMosaic`, `_RasterPlan`, `_resolve_photo`, `_write_raster`, etc.
- **Zero-norm guard:** `_unit` in [`alignment/ground_placement.py`](../src/astromosaic/alignment/ground_placement.py#L38-L39) divides by `np.linalg.norm(vector)` without checking for zero vector (e.g., if panel boresights ever sum to zero).
- **UI command panel drift:** [`ui/command_panel.py`](../src/astromosaic/ui/command_panel.py#L70-L73) adds `--layer ground` to `export`, but omits `--alpha-output` on `export` and `--layer` on `export-photo` compared to [`cli/project.py`](../src/astromosaic/cli/project.py#L111-L139).

---

## Spec

Compared against [`docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md`](superpowers/specs/2026-12-04-sky-ground-workflow-design.md) (§6.2, §8.1–8.5, §9, §10, §11 S3) and [`docs/superpowers/plans/2026-12-05-sky-ground-s3-composition.md`](superpowers/plans/2026-12-05-sky-ground-s3-composition.md).

### S1 — `Horizon check` omits the boundary line and gap-fill tint (partial)

> Spec §8.4: *"Horizon check: Ground at 50% over the sky, with the refined boundary drawn as a line and the gap fill tinted"*

Both [`pipeline/composition.py`](../src/astromosaic/pipeline/composition.py#L162) (`weight = np.full_like(alpha, 0.5)`) and [`ui/gpu_mosaic.py`](../src/astromosaic/ui/gpu_mosaic.py#L95-L130) (`alpha = 0.5`) render a plain 50/50 blend without drawing the refined boundary line or tinting the gap-fill pixels.

### S2 — Interactive GPU viewport, 1.6× export speed target, and *Review* flag on boundaryless columns (missing / deferred in Q-060)

> Spec §9: *"GPU viewer (`ui/gpu_mosaic.py`, `pipeline/gpu_scene.py`): ... The compositor draws the sky pass and the ground pass into two accumulation targets and blends them with `α` in a final pass."*
> Spec §11 S3: *"Export time stays within 1.6× of the sky-only export."*
> Spec §6.2: *"Columns without a boundary: a column with no labeled cells on one side cannot be refined. The mask is then flagged *Review* rather than rendered with a hole."*

All three remain open and are tracked in [Q-060](../questions_open_topics.md#q-060---s3-open-items-composition): the interactive viewport still uses CPU fallback for layered views (`gpu_mosaic.py` is verified offscreen only), `pano16-denoise` composition took 7× (166 s vs 24 s) to 58× on cold cache rebuild, and columns without a boundary keep hard labels without setting *Review*.

### S3 — `α` export missing from photo export and desktop UI (partial)

> Spec §9: *"Separate layer exports remain available: `--layer sky|ground|composition` and the matching desktop choice, plus the `α` mask as an extra TIFF for editing in other software"*

`--alpha-output` is supported on `project export` (scientific), but `project export-photo` / `render_project_composition_photo` has no `--alpha-output` option and the desktop export dialog has no checkbox for exporting `α` (partially noted in Q-060 item 5).

### S4 — Plan parameter deviations (minor)

- **Gap band cap:** S3 Plan Task 4 Step 3 states *"The default band comes from `gap_band_px(placement, focal_px)` (Task 1) and is capped at a quarter of the frame height"*, which is missing in [`storage/project.py`](../src/astromosaic/storage/project.py#L1253).
- **Guided filter radius:** S3 Plan Task 5 Step 3 states `radius = source pixels per cell // 2`, whereas [`pipeline/edge_refine.py`](../src/astromosaic/pipeline/edge_refine.py#L111) uses `max(2, cell)`.

### S5 — Ground tonal solve interim copy (documented interim deviation)

> Spec §8.5: *"The ground layer gets its own tonal solve on ground overlaps: gains and the lens group's vignetting only, with no additive sky terms (Q-053)."*

S3 copies the sky layer's full `PanelCorrection` onto ground panels in [`storage/project.py`](../src/astromosaic/storage/project.py#L1278-L1303) (`_share_tone`) as an explicit interim measure until S5 implements the dedicated ground tonal solve.

---

## Summary

- **Standards:** 8 findings (`F1`–`F8`); worst: **F1** (`CachedPanelSource` / `PhotoTileSource` hides `GapFilledSource`, silently zeroing `gap_fit_fallback`, `filled_px`, and `max_gap_px` while duplicating horizon-tile renders).
- **Spec:** 5 findings (`S1`–`S5`); worst: **S2 / S1** (interactive GPU layered viewport, 1.6× speed gate, and boundaryless *Review* flag remain open in Q-060; `Horizon check` lacks the boundary line and gap-fill tint).

## Checks performed

- `poetry run pytest tests/numerical/test_ground_placement.py tests/numerical/test_composition.py tests/numerical/test_horizon_gap.py tests/numerical/test_edge_refine.py tests/numerical/test_gpu_mosaic.py tests/numerical/test_gpu_scene.py tests/integration/test_ground_render_inputs.py tests/integration/test_composition_export.py tests/integration/test_desktop_layer_view.py -q`: **57 passed, 1 skipped** (26.17s).
- `poetry run ruff check` on the 9 S3 source modules (`ground_placement.py`, `composition.py`, `edge_refine.py`, `horizon_gap.py`, `layer_view.py`, `gpu_mosaic.py`, `mosaic.py`, `project.py`, `cli/project.py`): **All checks passed**.
- Note: `tests/integration/test_real_composition.py` (real `pano16-denoise` run) was not run to completion during this review.
