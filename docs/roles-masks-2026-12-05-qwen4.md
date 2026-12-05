# S1 (roles, modes, two-label automatic masks) code review

- **Date:** 2026-12-05
- **Reviewer:** qwen4 (agent review, no code changes)
- **Scope:** the S1 section of the Sky + Ground workflow, commits `37275c3`..`52de6b0` (merge of
  `sg1-roles-masks`, "sky and ground S1: modes, roles, two-label automatic masks"):
  - [`core/masks.py`](../src/astromosaic/core/masks.py) — `PanelRole`, `MaskState`, `MaskStatus`,
    `Workflow`, `shift_boundary`
  - [`storage/project.py`](../src/astromosaic/storage/project.py) — manifest 16 (`workflow`,
    `mask_state`), derived `ProjectPanel.role`, `with_role`, `mask_status`
  - [`pipeline/sky_ground_mask.py`](../src/astromosaic/pipeline/sky_ground_mask.py) — two-label
    automatic mask estimate (ground reaches the frame edge, grown into dark cells; horizon
    cross-check)
  - [`pipeline/tonal_sky.py`](../src/astromosaic/pipeline/tonal_sky.py) — `foreground_cells` /
    `star_peaks` split, glint exclusion, contrast floor
  - [`pipeline/peak_shape.py`](../src/astromosaic/pipeline/peak_shape.py) — glint detection: peak
    width on the source pixels, cluster rule
  - [`pipeline/sky_ground.py`](../src/astromosaic/pipeline/sky_ground.py) — mode detection,
    `needs_auto_mask`, `estimate_panel_masks`, `apply_mask_estimates`
  - [`pipeline/masking.py`](../src/astromosaic/pipeline/masking.py) — `horizon_labels` extraction
  - [`pipeline/mask_preview.py`](../src/astromosaic/pipeline/mask_preview.py) — Qt-free RGBA preview
  - [`cli/project.py`](../src/astromosaic/cli/project.py) — `set-mode`, `set-role`, `auto-masks`
  - UI: `project_window.py` (+493), `panel_table.py`, `mask_editor.py` (Grow Sky/Ground),
    `role_colors.py`, `mosaic_job.py` (`AutoMaskJob`, `MaskThumbnailJob`)
  - Tests: `test_peak_shape.py`, `test_sky_ground_mask.py`, `test_mask_preview.py`,
    `test_sky_ground_project.py`, `test_desktop_sky_ground.py` (18 desktop tests).

## Verdict

S1 is the stronger section of the two in its numerical core: the glint discriminator is a careful,
well-documented idea with real-data calibration, the role model is derived rather than stored, and
the manifest stays backward compatible. Tests pass (63 S1-specific tests passed in this review).
The findings are maintainability and clarity items; none blocks the merged stage.

## Strengths

1. **The glint rule is principled.** `peak_shape` measures peak width on the *source* pixels, not
   the thumbnail, re-centers the window onto the brightest pixel within `_RECENTER` so a glint split
   across cells is not cut narrow, keeps only the connected core so a neighbour does not widen the
   moments, and applies a cluster rule (a lone wide peak among stars still counts as a star) that
   directly protects sparse star windows from being emptied. Every constant carries its rationale and
   the tuning datasets.
2. **Roles are derived, not stored.** `ProjectPanel.role` is computed from `include_sky` and the
   override/tag, so there is no second state to keep in sync; `with_role("sky")` cleans automatic
   masks exactly when the role changes, and `mask_status` gives the UI one place to read.
3. **Manifest 16 is backward compatible.** The version bumps only when `workflow != "simple"` or a
   mask state exists; loading rejects `mask_state`/`workflow` in older manifests with clear errors,
   and `ProjectPanel.__post_init__` validates the state.
4. **Shared policy between CLI and desktop.** Both `auto-masks` and the desktop's `AutoMaskJob`
   go through `estimate_panel_masks` + `apply_mask_estimates`, so the CLI JSON and the UI table
   cannot drift. Unreadable panels become problem lines instead of failing the stage.
5. **Qt-free numerics.** `mask_preview`, `sky_ground_mask` and `peak_shape` have no Qt imports,
   matching the plan; `horizon_labels` removed the duplicated horizon labelling from `propose_mask`.
6. **Test coverage matches the risk.** Synthetic star/glint scenes with known ground truth, coarse
   cells, cancellation, the lone-wide-peak regression, and 18 desktop tests covering role column,
   mode banner, undo of a role change, mask previews, edited-state marking and the ground stage
   trigger from align.

## Findings

Ordered by importance. None blocks; F1 and F2 are worth a small follow-up.

### F1 — `ui/project_window.py` keeps growing (3310 lines)

S1 added ~493 lines to it (role column, mode banner, auto-mask launch/finish, mask previews,
double-click handling). The file was already the largest in the package; AGENTS.md §4 asks to keep
structure understandable. A split along the seams S1 created — e.g. the mask-preview cell rendering
and the auto-mask job coordination into separate widgets/controllers — would keep future stages
(S2 UI, S3 precise edges) from stacking further onto one file. Not urgent, but each stage that adds
to it makes the split harder.

### F2 — The disagreement computation reads like agreement (clarity)

`sky_ground_mask.estimate_mask`:

```python
disagreement = float(np.mean((horizon[confident] == SKY) == ground[confident]))
```

This is correct — `(horizon == SKY) == ground` is True exactly where the horizon's sky label and
the ground label disagree — but the double equality invites a misreading (it looks like it counts
agreement). A one-line comment or a rename (`mismatch = ...`) would remove the trap. The same
expression appears in the `MaskEstimate.disagreement` docstring, so the fix is local.

### F3 — `_tile_step` can exceed the budget at the floor (robustness)

`peak_shape._tile_step` halves `step` down to 64 and returns 64 even if a step-64 tile still does
not fit the budget (the loop exits without a final check). With a very small working budget the
halo-padded tile would silently exceed it. Either document that 64 is the floor regardless of the
budget or raise when even the floor does not fit. The same pattern exists in S2's `_view`, which at
least raises; here it does not.

### F4 — Glint suppression fails silently when few peaks are measurable (observability)

`wide_peaks` returns all-False when fewer than `_MIN_STARS` (20) peaks are measurable. That is the
right fallback, but it is indistinguishable downstream from "there are no glints": a frame with
sparse measurable peaks gets no glint protection, which is exactly the failure mode S1 fixed for
lit foliage. A count or flag on `MaskEstimate` (or a problem line when the fallback triggers on a
panel that `tonal_sky` otherwise judged mixed) would make mask tuning on real data faster. Same
family as the S2 report's F6 (silent empty results).

### F5 — The estimate policy lives in three places (maintainability)

Which panels get an automatic mask is decided by `sky_ground.needs_auto_mask`, filtered again in
`cli/project.py::_sky_ground_copy` (`not (panel.role == "sky" and panel.role_manual)`) and in the
desktop window. The CLI filter and the pipeline predicate agree today, but the rule "manual Sky
panels keep no mask, auto/review are replaced, edited stays" is restated rather than referenced.
A single exported predicate (e.g. `sky_ground.skip_manual_sky(panel)`) used by both entry points
would keep them honest when S3 changes the policy.

### F6 — Minor style items

- `peak_shape.WIDE_FACTOR` is public while every other constant in the module is private; either
  make it `_WIDE_FACTOR` or document why it is exported (tests do not use it).
- `sky_ground_mask.estimate_mask` computes `np.mean(ground)` twice on the same array in the two
  adjacent branches' guards; negligible, but `ground_fraction` would read better.
- `peak_shape._width` hard-codes `2.3548` (the Gaussian FWHM factor) — a named constant or a
  one-line comment would tie it to its definition `2·sqrt(2·ln 2)`.
- `tonal_sky._stars` gained two optional parameters (`floor`, `glints`) with defaults that keep the
  old call sites working; `sky_estimate` calls `foreground_cells(pixels, valid)` without them, so
  the tonal path never sees glints. That is intentional (the tonal sky estimate wants stars as
  stars), but a word in the `foreground_cells` docstring saying the glint filter is a mask-estimate
  choice, not a general property, would stop a future caller from assuming otherwise.

## Checks performed

- `poetry run pytest tests/numerical/test_peak_shape.py tests/numerical/test_sky_ground_mask.py tests/numerical/test_mask_preview.py tests/integration/test_sky_ground_project.py tests/integration/test_desktop_sky_ground.py`: **63 passed**.
- `poetry run ruff check` on the S1-touched modules: clean.
- Manifest 16 load/save path read: version gating of `workflow` and `mask_state` is consistent
  between `save_project`, the panel decoder and `MosaicProject.validate`.
- No code changes were made for this review.

## Suggested next steps

1. Small follow-up commit for F2 (comment) and F3 (budget floor); they are one-line fixes.
2. Fold F4 into the next mask-tuning pass if real data shows sparse-peak panels mislabeling.
3. Plan the `project_window.py` split (F1) before S3 adds more to it.
4. Track F1–F6 under the register entry added in `questions_open_topics.md`.