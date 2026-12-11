# Code Review Report: `32ddaa8` (inclusive) to `HEAD` (`1b90a51`)

- **Date:** 2026-12-11
- **Range:** `git diff 32ddaa8~1...HEAD` (`fb8fd883c1e02e3af408de6de1327d06e6f86161...1b90a51`)
- **Scope:** 84 files changed (`+12,496 / -1,176` lines)
- **Major merges included:**
  - `32ddaa8` — Release `0.1.0` (#5): R6a guided workflow, R6b manual control points & lens groups, R7 follow-ups, Windows packaging notices & rewritten desktop check, and 0.1.0 review fixes
  - `55e5284` / `6bc4cfd` — 0.1.0 release notes and Smart App Control clean-machine record (Q-065)
  - `e3839b0` (`78429a9`) — `.github/workflows/windows-build.yml`
  - `1b90a51` (`18c20c1`, `1380fad`, `336f5c5`, `0daa020`) — `ui-redesign` branch
- **Standards sources:** `AGENTS.md`, `CLAUDE.md`, `.claude/skills/agy-team/REVIEWER_RULES.md`, plus the Fowler (*Refactoring*, ch. 3) smell baseline.
- **Spec sources:** `docs/superpowers/plans/2026-12-07-r6a-guided-workflow.md`, `docs/superpowers/specs/2026-12-09-r6b-control-points-design.md`, `docs/adr/0041-shared-workflow-state.md`, `docs/adr/0042-manual-control-points.md`, `docs/core_base_update.md`, `progression.md`.

---

## Standards

Core architectural boundaries are clean:
- Zero Qt or GPU imports outside `src/astromosaic/ui/`.
- Float64 geometry and float32 image conventions are preserved in `alignment/` and `pipeline/`.
- `packaging/` and `.github/workflows/windows-build.yml` comply with `AGENTS.md` §10 (locked build, version check, FFmpeg/Tcl-Tk exclusions, SHA-256 sums).

### (a) Documented Standard Violations (Hard)

1. **Numerical code inside a widget**
   - **Rule:** `AGENTS.md` §4 (*"numerical algorithms do not belong in widgets"*); `REVIEWER_RULES.md` §2 (*"numerical code in widgets"*).
   - **Location:** `src/astromosaic/ui/widgets.py:376-400` (`StretchHistogram.set_frame`).
   - **Issue:** Computes Rec. 709 luminance, `np.histogram(..., bins=64)`, and `np.log1p` normalization directly inside a `QWidget`.
   - **Fix:** Move histogram binning and normalization into `astromosaic.display` and pass precomputed bin values to `StretchHistogram`.

2. **Swallowed exception and broken non-square pixel editing**
   - **Rule:** `AGENTS.md` §3 (*"Investigate errors instead of hiding them"*); `AGENTS.md` §4 (*"explicit error handling"*); `REVIEWER_RULES.md` §1 (*"exceptions swallowed"*, *"missed edge cases"*).
   - **Location:** `src/astromosaic/ui/panel_inspector.py:440-455` (`PanelInspector._commit_optics`).
   - **Issue:** Catches `ValueError` and silently returns without user feedback or reverting invalid text. In addition, for panels with non-square pixels, `set_panel` populates `pixel_edit` with the formatted `"X × Y"` string from `axis_value`; editing `focal_edit` alone then triggers `parse_decimal(pixel_text)` → `ValueError`, silently dropping the focal-length edit.
   - **Fix:** Preserve existing `(pixel_width_um, pixel_height_um)` when `pixel_edit` is unchanged (or support `X × Y` parsing explicitly), validate edits explicitly, and restore or highlight invalid input instead of swallowing `ValueError`.

### (b) Baseline Smells (Judgement Calls — Fowler, *Refactoring* ch. 3)

- **Divergent Change** — `src/astromosaic/ui/project_window.py` (`+1,368` lines → `4,294` lines): `ProjectWindow` combines main-window chrome, guided workflow state-machine orchestration, inline Mask/ControlPoints studio lifecycle, dock/inspector syncing, and theme-icon refreshing. Extract inline studio hosting and workflow chrome into dedicated controllers.
- **Duplicated Code:**
  - `src/astromosaic/ui/widgets.py:40-43` defines `_repolish(widget)`, while `src/astromosaic/ui/panel_inspector.py:341-349` and `src/astromosaic/ui/project_window.py:1624, 4020` repeat `style().unpolish()/polish()` inline.
  - Projection metadata is duplicated between `src/astromosaic/ui/preview_settings_panel.py:46-54` (`_PROJECTIONS`) and `src/astromosaic/ui/widgets.py:321-329` (`_PROJECTION_CARDS`).
  - `src/astromosaic/ui/solve_info_dialog.py:211-234` (`_path_row`) duplicates the file/folder browse row pattern from `src/astromosaic/ui/plate_solve_settings.py`.
- **Feature Envy** — `src/astromosaic/ui/preview_settings_panel.py:390-426` (`bind_viewport`): Reaches directly into `SkyViewport` child widgets (`midtones`, `tone_box`, `resolution_box`) instead of binding through a `SkyViewport` interface.
- **Middle Man** — `src/astromosaic/ui/control_points_dialog.py:375-425` (`ControlPointsDialog`): Forwards 10 attributes and private methods (`_pending`, `_pick`, `_undo`, `_redo`) to `ControlPointsView` (same pattern in `MaskEditor`). Keep wrapper forwarding narrow and public if retained only for tests.

---

## Spec

### (a) Missing or Partial Requirements

1. **Control Points missing from the panel context menu**
   - **Spec:** R6b Spec §2.5 (`docs/superpowers/specs/2026-12-09-r6b-control-points-design.md:15`): *"A Control Points dialog (More menu and the panel context menu)"*.
   - **Location:** `src/astromosaic/ui/project_window.py:671-688` (`_panel_context_menu`).
   - **Issue:** `control_points_action` is omitted from the panel table context menu (available only in `more_menu` and `PanelInspector`).

2. **Status-line guidance and `"Solve failed"` tooltip are partial**
   - **Spec:** R6a Spec §6.2: *"reopened from the status line link"*, *"the status line says 'Next: Align'"*; §6.5: *"Solve failed (tooltip: reason)"*.
   - **Location:** `src/astromosaic/ui/project_window.py:4007-4022`, `src/astromosaic/ui/panel_table.py:371-395`.
   - **Issue:** `ProjectWindow` updates the Align button style and tooltip only, with no status-line text or reopen link. `PanelTableModel.data` omits `"Status"` from `row.detail`, so `"Solve failed"` tooltips repeat `"Solve failed"` instead of showing the failure reason.

3. **CLI `mosaic` flow does not detect mode**
   - **Spec:** R6a Spec §6.7: *"detect mode and masks if not done"*.
   - **Location:** `src/astromosaic/cli/flow.py:74-84` (`run_flow`).
   - **Issue:** `run_flow` only estimates masks when `project.workflow == "sky-ground"` and never runs mode detection.

### (b) Unspecced Behaviour / Scope Creep

- **`ui-redesign` (`18c20c1..0daa020`, merged `1b90a51`, ~4,400 LoC across 27 files)** has no formal spec or ADR (tracked only in `progression.md` and deferred `Q-066`). Introduces a theme token system, top header dock, `ThemeSwitch`, `WorkflowStepper`, `PanelInspector` dock, inline `MaskEditorView`/`ControlPointsView` studio pages, floating canvas bar, `StretchHistogram`, `ProjectionCardPicker`, and `ExportReview` thumbnail/size/cards.
- **`.github/workflows/windows-build.yml` (`78429a9`, PR #8)** has no formal spec (added to prepare for Q-065 code signing).

### (c) Wrong Implementations / Regressions

1. **CLI `mosaic` flow overwrites a fixed user grid**
   - **Spec:** R6a Spec §4 (*"Manual choices win"*) and §6.7 (explicit `--center/--scale/--size` *"behavior is unchanged"*).
   - **Location:** `src/astromosaic/cli/flow.py:192`.
   - **Issue:** Unconditionally sets `export_project = replace(project, auto_frame_preview=True)`, discarding user-specified fixed grids.

2. **Inline Control Points silently discards unsaved edits and swaps canvas/header order (`ui-redesign`)**
   - **Spec:** R6b Spec §2.5 (`docs/superpowers/specs/2026-12-09-r6b-control-points-design.md:15`).
   - **Location:** `src/astromosaic/ui/project_window.py:2416-2466` (`_open_control_points_pair`, `_finish_control_points`).
   - **Issue:** Switching `other_box` or `layer_box` calls `_open_control_points_pair` → `_close_inline_editors`, silently dropping unsaved control points. When `first > other` (for example, opening Control Points from the last panel), sorting `(left, right)` reverses the left/right canvases relative to the header selectors (`first_index=first, second_index=other`).

3. **Preview bar and side panel deviate from R6a Spec §6.4 (`ui-redesign`)**
   - **Spec:** R6a Spec §6.4: *"Midtones and the display tone stay in the viewport bar"*.
   - **Location:** `src/astromosaic/ui/project_window.py:933, 2610`; `src/astromosaic/ui/preview_settings_panel.py:390-427`.
   - **Issue:** `ProjectWindow` hides the viewport display bar whenever the side panel is visible, moves Midtones/tone into `PreviewSettingsPanel`, and hides the side-panel footer buttons.

4. **Asymmetric pixel pitch breaks `PanelInspector._commit_optics`**
   - **Location:** `src/astromosaic/ui/panel_inspector.py:376-385, 449-453`.
   - **Issue:** Formatted `"X × Y"` pixel text fails `parse_decimal`, silently discarding focal-length edits as well.

---

## Summary

**Standards:** 2 hard violations, 4 smells (worst: swallowed `ValueError` in `PanelInspector._commit_optics` silently dropping edits on non-square-pixel panels, and numerical histogram computation inside `StretchHistogram.set_frame`) | **Spec:** 3 missing/partial requirements, 2 unspecced change blocks, 4 wrong implementations/regressions (worst: inline Control Points silently dropping unsaved edits and reversing canvas/header order when `first > other`, plus `cli/flow.py:192` unconditionally overriding fixed user grids).
