# R6a Guided Workflow Implementation Plan

> **For agentic workers:** Executed with the project's `agy-team` skill (owner choice, 2026-12-07). The lead writes Task 1 and the grid helpers in Tasks 4–5; agy codes the rest from briefs built on these tasks. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From Add Panels to an exported photo in at most five actions, with automatic plate solving, a missing-information dialog, a preview side panel and a CLI flow.

**Architecture:** A Qt-free module `pipeline/workflow.py` turns the project and per-panel facts into a `WorkflowState` (project step, per-panel step, panels to solve). The desktop window, the panel status column and the CLI `mosaic` command all read that state. The side panel and the missing-information dialog are new widget modules, keeping `project_window.py` from growing.

**Tech Stack:** Python 3.13, PySide6, pytest (+ pytest-qt offscreen), existing pipeline.

**Spec:** [docs/superpowers/specs/2026-12-07-r6a-guided-workflow-design.md](../specs/2026-12-07-r6a-guided-workflow-design.md)

## Global Constraints

- Processing and CLI code stay Qt-free; `workflow.py` imports nothing from `astromosaic.ui`.
- Long work stays off the UI thread with progress and *Cancel Job*.
- Manual choices win: manual roles, masks, typed optics, the chosen layer and the chosen projection are never overwritten by an automatic step.
- No manifest version change in R6a. The projection-change behavior is an application preference (`QSettings` key `preview/projectionKeepsGrid`, default `True`), recorded in ADR-0041.
- Only sky panels (roles `sky`, `sky-ground`) are solved; panels with `Embedded` or `Sidecar` WCS are not solved again.
- Solve outcomes and *Skip* live for the session only.
- No new dependencies. Run tools from `.venv\Scripts\`; tests with `.venv\Scripts\python.exe -m pytest`.

## Review Focus

1. **A project opened from disk** (not freshly added): no automatic solve starts, no dialog opens; status shows *Not solved*; Align is highlighted if alignment is missing or outdated. → Task 2, `test_open_project_starts_nothing`.
2. **Adding panels to a project that already has panels:** only the new sky panels are solved; existing sidecars are kept; alignment becomes outdated and Align is highlighted. → Task 2, `test_add_more_panels_solves_only_new`.
3. **Cancelling the automatic solve:** panels that were not solved go back to *Waiting to solve*, nothing is half-written, Align stays usable. → Task 2, `test_cancel_auto_solve`.
4. **A side-panel change while a preview is rendering:** the running preview is cancelled and one new preview starts after the pause; rapid changes start exactly one render. → Task 4, `test_rapid_changes_start_one_preview`.
5. **Export destination already exists:** the single dialog refuses with a message and starts nothing, as today. → Task 5, `test_export_dialog_refuses_existing_file`.

---

### Task 0: Records

**Files:**
- Modify: `docs/core_base_update.md` (R6 section → R6a / R6b)
- Create: `docs/adr/0041-shared-workflow-state.md`
- Modify: `progression.md` (new entry, Current State line)

- [ ] **Step 1:** Split R6 into R6a (link the spec, scope = spec Section 3) and R6b (control-point editor, lens group editor; acceptance items about manual star pairs move there).
- [ ] **Step 2:** ADR-0041: shared Qt-free workflow state used by desktop, status column and CLI; projection-change preference stored in QSettings; no manifest change.
- [ ] **Step 3:** progression entry "R6a design approved, implementation started". Commit `docs: R6a start, R6 split, ADR-0041`.

### Task 1: Workflow state module (lead)

**Files:**
- Create: `src/astromosaic/pipeline/workflow.py`
- Test: `tests/integration/test_workflow.py`

**Interfaces — Produces:**

```python
SolveState = Literal["none", "running", "solved", "failed", "skipped"]
PanelStep = Literal[
    "checking", "needs-focal", "needs-pixel", "waiting", "solving", "solved",
    "wcs-in-file", "solve-failed", "not-solved", "ground-panel",
]
ProjectStep = Literal["add-panels", "complete-optics", "solve", "align", "ready"]

@dataclass(frozen=True, slots=True)
class PanelFacts:
    wcs: Literal["Embedded", "Sidecar", "Missing", "Invalid", "Unavailable"] | None  # None: not inspected yet
    focal_mm: float | None
    pixel_um: float | None          # a camera-catalog estimate counts
    pixel_estimated: bool
    camera: str | None
    solve: SolveState = "none"

@dataclass(frozen=True, slots=True)
class WorkflowFacts:
    panels: tuple[PanelFacts, ...]
    solver_ready: bool
    auto_solve: bool                # True only in the session chain after Add Panels

@dataclass(frozen=True, slots=True)
class WorkflowState:
    step: ProjectStep
    panels: tuple[PanelStep, ...]
    to_solve: tuple[int, ...]       # sky panels, no WCS, optics complete, solve == "none"
    missing_optics: tuple[int, ...] # sky panels, no WCS, focal or pixel missing
    def status_text(self, index: int) -> str: ...

def panel_facts(panel: ProjectPanel, info: PanelInspection | None, solve: SolveState = "none") -> PanelFacts
def solver_ready(options: SolveOptions) -> bool   # ASTAP+catalog, or Gaia catalog+index
def workflow_state(project: MosaicProject, facts: WorkflowFacts) -> WorkflowState
```

Rules (spec 6.1, 9): optics = `info.embedded_optics.with_overrides(panel.optics)`; `step` is `add-panels` with no panels; `complete-optics` when `missing_optics` is non-empty or (`to_solve` non-empty and not `solver_ready`) and `auto_solve`; `solve` when `to_solve` non-empty and `auto_solve`; `align` when `project.current_alignment()` is None, or in `sky-ground` when `current_ground_solution()` is None; else `ready`. Status texts per spec 6.5 (`"Needs focal length"`, `"Needs pixel size"`, `"Waiting to solve"`, `"Solving…"`, `"Solved"`, `"WCS in file"`, `"Solve failed"`, `"Not solved"`, `"Ground panel"`, `"Checking…"`).

- [ ] **Step 1: Failing tests** in `tests/integration/test_workflow.py`:
  - `test_empty_project_is_add_panels`
  - `test_missing_focal_blocks_and_lists_panel` → `step == "complete-optics"`, `missing_optics == (0,)`, `panels[0] == "needs-focal"`
  - `test_catalog_pixel_estimate_counts_as_known` → `to_solve == (0,)`
  - `test_no_solver_is_complete_optics`
  - `test_embedded_and_sidecar_wcs_not_solved` → `to_solve == ()`, texts `"WCS in file"` / `"Solved"`
  - `test_ground_panels_never_solved` → `"ground-panel"`, not in `to_solve`
  - `test_failed_or_skipped_does_not_block_align` → `step == "align"`
  - `test_opened_project_does_not_auto_solve` (`auto_solve=False`, panels lacking WCS) → `step == "align"`, text `"Not solved"`
  - `test_sky_ground_without_ground_solution_is_align`
  - `test_current_alignment_is_ready`
- [ ] **Step 2:** `.venv\Scripts\python.exe -m pytest tests/integration/test_workflow.py -q` → FAIL (module missing).
- [ ] **Step 3:** Implement `workflow.py`.
- [ ] **Step 4:** Tests pass; `ruff check`, `mypy src/astromosaic/pipeline/workflow.py` clean.
- [ ] **Step 5:** Commit `feat(workflow): shared workflow state for R6a`.

### Task 2: Desktop chain, missing-information dialog, Align highlight (agy)

**Files:**
- Create: `src/astromosaic/ui/solve_info_dialog.py` (`SolveInfoDialog`)
- Modify: `src/astromosaic/ui/project_window.py` (`_finish_foreground_check`, `_finish_auto_masks`, plate solve finisher, `_finish_align`, main row buttons ~L372–395)
- Test: `tests/integration/test_guided_workflow.py`, `tests/integration/test_solve_info_dialog.py`

**Interfaces — Consumes:** Task 1. **Produces:** `ProjectWindow._workflow_state() -> WorkflowState`; `ProjectWindow._advance_workflow() -> None` (called at the end of each finisher listed above).

- `SolveInfoDialog(rows: Sequence[CameraRow], solve_options: SolveOptions, parent)` where `CameraRow(camera: str | None, panels: tuple[int, ...], focal_mm: float | None, pixel_um: float | None, pixel_estimated: bool)`; `.optics() -> dict[int, PanelOptics]` (one entry per panel of each camera row), `.solve_options() -> SolveOptions | None` (None when the ASTAP/Gaia fields were not shown); buttons **Solve** (accept) and **Skip** (reject → session `skipped` for those panels). ASTAP/Gaia fields shown only when `solver_ready` is False; saved through the existing plate-solve settings save function.
- Chain: after auto masks (Sky + Ground) or the foreground check (Simple) of an *Add Panels* edit, `_advance_workflow` with `auto_solve=True`: `complete-optics` → open dialog once; `solve` → start `PlateSolveJob` over `to_solve` (existing job; the after-add flag stays session state). Optics from the dialog are one undoable edit "Complete Plate Solve Info".
- `plate_solve_button` moves to the *More* menu as "Plate Solve"; *More* also gets "Complete Plate Solve Info…" (opens the dialog for the current state).
- Align highlight: when `step == "align"`, `align_button.setDefault(True)` and the object name/property `primary=true` (styled in `appearance.py`); status line "Next: Align". Cleared otherwise.
- After a successful Align: `navigation.setCurrentRow(_PREVIEW)` and `_start_preview()`.

- [ ] **Step 1: Failing tests** (offscreen, stub jobs as existing UI tests do):
  - `test_add_with_known_optics_starts_solve_for_sky_only`
  - `test_add_with_missing_focal_opens_dialog_once`
  - `test_dialog_applies_optics_per_camera` (two panels, one camera → both get `focal_length_mm=14.0`)
  - `test_dialog_skip_marks_skipped_and_highlights_align`
  - `test_align_highlight_follows_step`
  - `test_align_success_opens_preview`
  - Review Focus 1–3: `test_open_project_starts_nothing`, `test_add_more_panels_solves_only_new`, `test_cancel_auto_solve`
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run the two new files plus `tests/integration -k "plate_solve or align or add"` → PASS; ruff clean.
- [ ] **Step 5:** Lead commits `feat(ui): guided solve chain and Align highlight`.

### Task 3: Status column and Composition default (agy)

**Files:**
- Modify: `src/astromosaic/ui/panel_table.py` (`VIEWS["Overview"]`, `_WIDTHS`, row properties), `src/astromosaic/ui/project_window.py` (`_refresh_mode` layer default)
- Test: `tests/integration/test_panel_status_column.py`, extend `tests/integration/test_guided_workflow.py`

- Column `"Status"` second after `"Panel"` in the Overview view; text from `WorkflowState.status_text(index)`; for aligned projects the existing *Alignment*/*Ground* columns keep their texts.
- `_refresh_mode`: in `sky-ground` with a current ground solution, the default layer is `composition` unless the user picked a layer in this session.

- [ ] Tests: `test_status_column_texts` (one row per `PanelStep`), `test_sky_ground_opens_on_composition`, `test_user_layer_choice_is_kept`. Run → FAIL → implement → PASS. Lead commits `feat(ui): status column and composition default`.

### Task 4: Preview side panel (agy; lead writes the grid helper)

**Files:**
- Create: `src/astromosaic/ui/preview_settings_panel.py` (`PreviewSettingsPanel(QWidget)`)
- Modify: `src/astromosaic/ui/project_settings.py` (remove moved fields; add the projection-change preference checkbox next to Auto Frame), `src/astromosaic/ui/project_window.py` (place the panel on the Preview page; wire commits)
- Modify (lead): `src/astromosaic/pipeline/mosaic.py` — `def reprojected_grid(spec: RenderSpec, projection: SkyProjection, panini_distance: float = 1.0) -> RenderSpec` = same center, scale, size, rotation; `crop=None`.
- Test: `tests/integration/test_preview_settings_panel.py`, `tests/integration/test_reprojected_grid.py`

**Interfaces — Produces:** `PreviewSettingsPanel.changed = Signal(object)` emitting the new `MosaicProject`; `.set_project(project: MosaicProject) -> None`.

- Sections: Projection (projection, Panini distance), Light (Exposure, Brightness matching, Vignetting, Sky gradient), Ground (EV, offset; only in `sky-ground`), buttons *Mosaic Settings…* and *Export Mosaic…*. Collapsible; hidden in Preview Focus Mode.
- Projection change: Auto Frame on → set projection, keep auto frame; Auto Frame off → preference `preview/projectionKeepsGrid` True: `render = reprojected_grid(...)`; False: `auto_frame_preview=True`.
- Each change = one `_commit_project` edit; a 400 ms single-shot timer restarts on each change and then cancels a running preview and starts one (reuse the `_pending_grid` pattern).

- [ ] Tests: `test_projection_change_rebuilds_after_pause`, `test_fixed_grid_keeps_center_and_scale`, `test_preference_off_turns_auto_frame_on`, `test_light_change_is_undoable`, `test_ground_section_hidden_in_simple`, `test_moved_fields_absent_from_mosaic_settings`, Review Focus 4 `test_rapid_changes_start_one_preview`; unit `test_reprojected_grid_keeps_center_scale_size`. FAIL → implement → PASS. Lead commits `feat(ui): preview side panel`.

### Task 5: Single export dialog and export-what-you-see (agy; lead reviews the grid path)

**Files:**
- Modify: `src/astromosaic/ui/export_review.py` (destination field + *Browse…*, **Export** button), `src/astromosaic/ui/project_window.py` (`_finish_export_review`: drop `QFileDialog.getSaveFileName`; `_export_request`: composition uses the preview's fitted grid when `auto_frame_preview`)
- Modify (lead): `src/astromosaic/storage/project.py` `render_project_composition_photo(..., grid: RenderSpec | None = None)` → `_layer_sets` uses `grid or project.render`.
  - As built: no `grid` parameter. `_layer_sets` passes `auto_frame_preview` and `frame_locks` to the sky stage, so the composition frames like the sky preview (`2384586`), and an automatic grid in a relative frame fits the native scale (`d19b157`). Desktop and CLI composition exports of `pano16-denoise` match pixel for pixel.
- Test: `tests/integration/test_export_review.py` (extend), `tests/integration/test_composition_export_grid.py`

- [ ] Tests: `test_single_dialog_exports_to_typed_path`, Review Focus 5 `test_export_dialog_refuses_existing_file`, `test_alpha_choice_in_same_dialog`; integration `test_composition_export_uses_preview_grid` (auto-framed project: exported size and center equal the preview's fitted grid). FAIL → implement → PASS. Lead commits `feat(ui): one-step export dialog`.

### Task 6: CLI flow (agy)

**Files:**
- Modify: `src/astromosaic/cli/project.py` (`create`: `--center/--scale/--size` optional → `auto_frame_preview=True`; new `set-optics`), `src/astromosaic/cli/__init__.py` (`mosaic` with one `.astromosaic` argument → project flow)
- Create: `src/astromosaic/cli/flow.py` (`run_flow(project_path: Path, output: Path, options: SolveOptions, *, json: bool) -> int`)
- Test: `tests/integration/test_cli_flow.py`

- `project set-optics PROJECT -o OUT (--camera MODEL | --panel N) --focal MM [--pixel-size UM]`.
- `mosaic PROJECT -o OUT [--astap P --astap-catalog P --gaia-catalog P --gaia-index P] [--json]`: uses `workflow_state` with `auto_solve=True`; `complete-optics` → exit 2 with a message naming the panels and `set-optics`; then solve, `align_project` (ground in `sky-ground`), export photo (composition in `sky-ground`); saves `<project>.flow.astromosaic` beside the input (a copy, like other project commands); prints one line per step.
- `mosaic` with panel paths: unchanged.

- [ ] Tests: `test_create_without_grid_sets_auto_frame`, `test_set_optics_by_camera`, `test_mosaic_flow_stops_on_missing_optics` (exit 2, names panel), `test_mosaic_flow_runs_steps_in_order` (stubbed solve/align/export record order), `test_mosaic_with_panel_paths_unchanged`. FAIL → implement → PASS. Lead commits `feat(cli): guided mosaic flow`.

### Task 7: Acceptance and records (lead)

- [x] `tests/integration/test_five_actions.py::test_pano16_style_project_in_four_actions` (synthetic Sky + Ground project with known optics: Add → Align → Export → dialog Export; count user actions = 4).
- [x] Real-data checks: `pano16-denoise` desktop flow from source and `astromosaic mosaic` on it; desktop and CLI outputs match (same size, values within existing tolerance).
- [ ] Full suite, ruff, mypy (no new errors over 26). progression entry; Q-entries for anything left. Beta via `windows-beta-handoff` after owner review.
