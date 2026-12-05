# Sky and Ground S1: Modes, Roles and Masks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver stage S1 of the sky and ground workflow:
- the *Simple* and *Sky + Ground* working modes;
- a colored role for each panel;
- an automatic mask with a review flag;
- mask thumbnails in the panel list;
- CLI parity for all of the above.

No change to stitching or rendering.

**Architecture:**
- Roles are a view over the existing panel fields (`include_sky`, `foreground_override`), so *Simple* mode keeps today's meaning and output.
- The mask state and the project mode are the only new stored data (manifest version 16).
- A Qt-free module combines the two existing sky estimators into one mask estimate. The desktop and the CLI both call it.

**Tech Stack:** Python 3.13, NumPy, SciPy, PySide6, pytest. Run tools from `.venv\Scripts\`.

**Spec:** [docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md](../specs/2026-12-04-sky-ground-workflow-design.md), Sections 4, 5, 6.1, 6.3, 10 (CLI) and 11 (S1).

**Deviation from the spec, decided here:**
- The spec asks for an explicit `role` and `role_source` field. This plan instead derives `role` from `include_sky` and `foreground_override`, and treats "manual" as "an override is set".
- Reason: two stored truths for the same meaning would drift, and *Simple* mode already reads those fields.
- Section 5 of the spec is updated in Task 1 to match.

## Global Constraints

- Use `.venv\Scripts\python.exe`, `pytest.exe`, `ruff.exe check src tests` and `mypy.exe`. The mypy baseline is 22 errors; do not add any.
- Processing and CLI code stays free of Qt (AGENTS.md §4). The new pipeline modules import no PySide6.
- *Simple* mode output must stay byte-identical to beta 42 (`0.1.0b42`, commit `3152936`) on the regression sets.
- A project saved without any S1 data keeps its current manifest version. Version 16 is written only when `workflow != "simple"` or any panel has a `mask_state`.
- A user's mask edit is never replaced by an automatic estimate without asking (spec §2, anti-goals).
- The mode never changes without the user seeing it. Detection sets the mode only for a project that had no panels before the add; otherwise it shows a banner (spec §4).
- **Role colors:**

  | Role | Color | Hex |
  | --- | --- | --- |
  | Sky | blue | `#3D7DD8` |
  | Sky + Ground | amber | `#D99A2B` |
  | Ground | green | `#4E9F5A` |
  | Review flag | red | `#D0453A` |

  Each color comes with a text label.
- English UI text: role labels "Sky", "Sky + Ground", "Ground"; mask states "Auto", "Review", "Edited", "Missing".
- Files in this repo are often CRLF. Keep each file's existing line endings.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `sg1-roles-masks`, merged into `main` with `--no-ff`.

## Review Focus

1. **A panel with an attached FITS sky mask (`sky_mask`) in *Sky + Ground* mode.** Expected: treated as an edited mask, never replaced, shown as *Edited*. Test in Task 3.
2. **Re-running automatic masks after the user edited one panel.** Expected: only unedited panels change, and the edited one keeps its labels byte for byte. Test in Task 3.
3. **A *Sky* panel switched to *Ground* and back.** Expected: `include_sky` and `foreground_override` return to their earlier meaning, and the sky alignment inputs (`sky_indices()`) follow. Test in Task 1.
4. **A beta 42 project (manifest 15) opened and saved without edits.** Expected: identical bytes apart from `application_version`. Test in Task 1.
5. **A panel whose thumbnail cannot be read (moved file) during automatic masks.** Expected: the panel is reported as a problem, the other panels still get masks, and the panel shows *Missing*. Test in Task 3.

---

### Task 1: Roles, mask state and mode in the project model

**Files:**
- Modify: `src/astromosaic/core/masks.py` (types)
- Modify: `src/astromosaic/storage/project.py` (`ProjectPanel`, `MosaicProject`, encode and decode, `_WORKFLOW_SCHEMA_VERSION = 16`)
- Modify: `docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md` §5 "Storage": derived role (see the deviation above)
- Test: `tests/integration/test_project.py`

**Interfaces:**
- Produces in `core/masks.py`:
  - `PanelRole = Literal["sky", "sky-ground", "ground"]`
  - `MaskState = Literal["auto", "review", "edited"]`
  - `MaskStatus = Literal["auto", "review", "edited", "missing"]`
  - `Workflow = Literal["simple", "sky-ground"]`
- Produces on `ProjectPanel`:
  - field `mask_state: MaskState | None = None`, added last.
  - `role -> PanelRole` (property):
    - `"ground"` when `not include_sky`;
    - otherwise `"sky"` when `foreground_tag in (None, "sky-only")`;
    - otherwise `"sky-ground"`.
  - `role_manual -> bool` (property): `foreground_override is not None or not include_sky`.
  - `with_role(role: PanelRole) -> ProjectPanel`:

    | Role | `include_sky` | `foreground_override` |
    | --- | --- | --- |
    | sky | `True` | `"sky-only"` |
    | sky-ground | `True` | `"mixed"` |
    | ground | `False` | `"mixed"` |

  - `mask_status -> MaskStatus | None` (property):
    - `None` for role `sky`;
    - `"missing"` when neither `source_mask` nor `sky_mask` is set;
    - `"edited"` when `sky_mask` is set or `mask_state is None`;
    - otherwise `mask_state`.
- Produces on `MosaicProject`: field `workflow: Workflow = "simple"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_panel_role_follows_sky_flag_and_override(tmp_path: Path) -> None:
    panel = ProjectPanel(FileReference.capture(_tiff(tmp_path)))
    assert panel.role == "sky" and not panel.role_manual
    assert replace(panel, foreground_suggestion="uncertain").role == "sky-ground"
    ground = panel.with_role("ground")
    assert (ground.include_sky, ground.foreground_override, ground.role) == (False, "mixed", "ground")
    back = ground.with_role("sky")
    assert (back.include_sky, back.foreground_override, back.role_manual) == (True, "sky-only", True)

def test_mask_status_reports_missing_auto_and_edited(tmp_path: Path) -> None:
    panel = ProjectPanel(FileReference.capture(_tiff(tmp_path))).with_role("sky-ground")
    assert panel.mask_status == "missing"
    mask = SourceMask((4, 2), bytes([1, 1, 1, 1, 2, 2, 2, 2]))
    assert replace(panel, source_mask=mask, mask_state="review").mask_status == "review"
    assert replace(panel, source_mask=mask).mask_status == "edited"
    assert panel.with_role("sky").mask_status is None

def test_ground_role_leaves_the_sky_inputs(tmp_path: Path) -> None:
    project = _two_panel_project(tmp_path)
    changed = replace(project, panels=(project.panels[0].with_role("ground"), project.panels[1]))
    assert changed.sky_indices() == (1,)

def test_workflow_and_mask_state_round_trip_in_manifest_16(tmp_path: Path) -> None:
    # workflow "sky-ground" and mask_state "review" survive save_project/load_project;
    # the saved JSON has "version": 16, "workflow": "sky-ground", panel "mask_state": "review".

def test_default_project_keeps_its_manifest_version(tmp_path: Path) -> None:
    # A project with workflow "simple" and no mask_state saves with version <= 15,
    # and a beta 42 manifest 15 file loads with workflow "simple" and mask_state None.

def test_unknown_workflow_or_mask_state_is_refused(tmp_path: Path) -> None:
    # "workflow": "both" and "mask_state": "guessed" each raise ValueError on load.
```

Use the existing helpers in `test_project.py` for `_tiff` and two-panel projects. Name any new helper after what it builds.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/integration/test_project.py -k "role or mask_status or workflow or manifest_version" -v`

Expected: FAIL with `AttributeError` on `role`, `with_role`, `mask_status` or `workflow`.

- [ ] **Step 3: Implement the types, properties and storage**

Follow the existing schema pattern:
- `_WORKFLOW_SCHEMA_VERSION = 16`, checked last in the version cascade.
- `"workflow"` is written only at version 16. The panel's `"mask_state"` is written only when it is not `None`.
- The decoder accepts `1 <= version <= 16`. It refuses `workflow` and `mask_state` keys in older versions, as `_decode_panel` does for `band_override`.

Update spec §5 "Storage" to the derived role.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\pytest.exe tests/integration/test_project.py -v`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/core/masks.py src/astromosaic/storage/project.py tests/integration/test_project.py docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md
git commit -m "Add panel roles, mask state and workflow mode (manifest 16)"
```

### Task 2: Combined automatic mask estimate

**Files:**
- Modify: `src/astromosaic/pipeline/masking.py`: expose `horizon_labels`
- Modify: `src/astromosaic/pipeline/tonal_sky.py`: expose `foreground_cells`
- Create: `src/astromosaic/pipeline/sky_ground_mask.py`
- Test: `tests/numerical/test_sky_ground_mask.py`

**Interfaces:**
- Produces `horizon_labels(thumb: Tile) -> tuple[ForegroundSuggestion, NDArray[np.uint8]]` in `masking.py`.
  - The labels are the same grid `propose_mask` builds today: `SKY`, `FOREGROUND` or `UNCLASSIFIED` per thumbnail pixel.
  - `propose_mask` is rewritten to call it; its behavior is unchanged.
- Produces `foreground_cells(pixels: NDArray[np.floating], valid: NDArray[np.bool_]) -> NDArray[np.bool_] | None` in `tonal_sky.py`: the public name of `_foreground`.
- Produces in `sky_ground_mask.py`:
  - ```python
    @dataclass(frozen=True, slots=True)
    class MaskEstimate:
        suggestion: ForegroundSuggestion
        mask: SourceMask | None          # None when suggestion == "sky-only"
        state: Literal["auto", "review"] # "auto" also for sky-only
        disagreement: float              # 0–1, share of classified cells the estimators label oppositely
        open_columns: float              # 0–1, share of columns lacking either a SKY or a FOREGROUND cell
    ```
  - `estimate_mask(thumb: Tile, source_size: tuple[int, int], context: JobContext) -> MaskEstimate`
  - Constants `REVIEW_DISAGREEMENT = 0.05` and `REVIEW_OPEN_COLUMNS = 0.10`. These are starting values; Task 7 tunes them on real data.
- **Combination rule (spec §6.1):**
  - `SKY` where `horizon_labels` says `SKY` and `foreground_cells` says sky.
  - `FOREGROUND` where both say foreground.
  - Otherwise `UNCLASSIFIED`.
  - When `foreground_cells` returns `None` (no structure found), only the horizon labels are used.
  - `state` is `"review"` when any of these hold:
    - `suggestion == "uncertain"`;
    - `disagreement > REVIEW_DISAGREEMENT`;
    - `open_columns > REVIEW_OPEN_COLUMNS`.

- [ ] **Step 1: Write the failing tests**

Build scenes in the style of `_scene` in `tests/numerical/test_tonal_sky.py`, as a `Tile` of 384 × 250 with stars, a sky gradient and noise.

```python
def test_clean_horizon_gives_an_auto_mask_without_crossings() -> None:
    # dark ground below y = 190 + 10 sin(x/25)
    estimate = estimate_mask(thumb, (7362, 4920), JobContext())
    assert estimate.suggestion == "mixed" and estimate.state == "auto"
    labels = _labels(estimate.mask)          # resampled to the scene grid
    assert not np.any((labels == SKY) & ground)
    assert not np.any((labels == FOREGROUND) & ~ground)
    assert np.mean(labels[~ground] == SKY) > 0.8 and np.mean(labels[ground] == FOREGROUND) > 0.8

def test_lit_tree_above_the_horizon_is_flagged_for_review() -> None:
    # same scene plus the lit tree ellipse of _scene reaching above the horizon line
    estimate = estimate_mask(thumb, size, JobContext())
    assert estimate.state == "review" and estimate.disagreement > REVIEW_DISAGREEMENT
    assert not np.any(_labels(estimate.mask)[tree] == SKY)

def test_sky_only_frame_gives_no_mask() -> None:
    estimate = estimate_mask(starry_sky_tile, size, JobContext())
    assert (estimate.suggestion, estimate.mask, estimate.state) == ("sky-only", None, "auto")

def test_propose_mask_is_unchanged_by_the_refactor() -> None:
    # the existing test_proposed_mask_excludes_irregular_low_contrast_ground still passes;
    # also assert propose_mask(thumb).labels == SourceMask from horizon_labels(thumb)[1].
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/numerical/test_sky_ground_mask.py tests/numerical/test_masking.py -v`

Expected: the new tests fail with `ImportError`, and the existing masking tests pass.

- [ ] **Step 3: Implement**

- Implement `horizon_labels` and `foreground_cells` as renames of the existing code: no behavior change.
- Implement `estimate_mask`. It calls `context.check_cancelled()` before each estimator.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\pytest.exe tests/numerical/test_sky_ground_mask.py tests/numerical/test_masking.py tests/numerical/test_tonal_sky.py -v`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/pipeline/masking.py src/astromosaic/pipeline/tonal_sky.py src/astromosaic/pipeline/sky_ground_mask.py tests/numerical/test_sky_ground_mask.py
git commit -m "Combine the horizon and structure estimates into one sky mask estimate"
```

### Task 3: Mode detection and applying automatic masks

**Files:**
- Create: `src/astromosaic/pipeline/sky_ground.py`
- Test: `tests/integration/test_sky_ground_project.py`

**Interfaces:**
- Consumes:
  - `ProjectPanel.role`, `mask_status` and `with_role` (Task 1);
  - `MaskEstimate` and `estimate_mask` (Task 2);
  - `read_thumbnail` and `DETECTION_EDGE` from `pipeline/masking.py`;
  - `MASK_EDGE` from `core/masks.py`.
- Produces in `sky_ground.py`:
  - `detect_workflow(project: MosaicProject) -> Workflow`: `"sky-ground"` when any panel's role is not `"sky"`, else `"simple"`.
  - `needs_auto_mask(panel: ProjectPanel) -> bool`. True only when all of these hold:
    - the role is not `"sky"`;
    - `sky_mask is None`;
    - `source_mask is None` or `mask_state in ("auto", "review")`.
  - `estimate_panel_masks(project: MosaicProject, indices: Sequence[int], context: JobContext) -> tuple[dict[int, MaskEstimate], tuple[str, ...]]`
    - It reads a `MASK_EDGE` thumbnail per panel inside the project's working budget and calls `estimate_mask`.
    - It returns the estimates and one problem string per unreadable panel, in the format `"<file name>: <error>"`, as `ForegroundJob` uses.
    - It reports progress through `context.on_progress(done, total)`.
  - `apply_mask_estimates(project: MosaicProject, estimates: Mapping[int, MaskEstimate]) -> MosaicProject`
    - It sets `foreground_suggestion` from each estimate.
    - It sets `source_mask` and `mask_state` only where `needs_auto_mask(panel)` holds.
    - It never changes `include_sky` or `foreground_override`.

- [ ] **Step 1: Write the failing tests**

Use real files written with `tifffile` in `tmp_path`, as `test_masking.py` does.

```python
def test_detect_workflow_follows_roles(tmp_path) -> None: ...
    # all sky -> "simple"; one panel with foreground_suggestion "mixed" -> "sky-ground";
    # one panel with_role("ground") -> "sky-ground"

def test_auto_masks_fill_mixed_panels_and_keep_edited_ones(tmp_path) -> None:
    # panels: mixed (no mask), mixed with source_mask + mask_state None (edited), sky-only
    estimates, problems = estimate_panel_masks(project, range(3), JobContext())
    updated = apply_mask_estimates(project, estimates)
    assert updated.panels[0].mask_status in ("auto", "review")
    assert updated.panels[1].source_mask == project.panels[1].source_mask   # byte for byte
    assert updated.panels[2].source_mask is None and problems == ()

def test_attached_fits_mask_is_never_replaced(tmp_path) -> None:
    # panel with sky_mask set and role sky-ground -> needs_auto_mask False, mask_status "edited"

def test_unreadable_panel_is_reported_and_others_continue(tmp_path) -> None:
    # delete one panel file after building the project
    estimates, problems = estimate_panel_masks(project, range(2), JobContext())
    assert list(estimates) == [1] and problems[0].startswith(missing_name + ":")
    assert apply_mask_estimates(project, estimates).panels[0].mask_status == "missing"
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/integration/test_sky_ground_project.py -v`

Expected: FAIL with `ImportError`.

- [ ] **Step 3: Implement `sky_ground.py`**

Only `(OSError, ValueError)` become problem strings. Cancellation propagates.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\pytest.exe tests/integration/test_sky_ground_project.py -v`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/pipeline/sky_ground.py tests/integration/test_sky_ground_project.py
git commit -m "Detect the workflow mode and apply automatic masks to unedited panels"
```

### Task 4: CLI commands `set-mode`, `set-role` and `auto-masks`

**Files:**
- Modify: `src/astromosaic/cli/project.py` (parsers in `add_project_commands`, actions where `align-foreground` is handled)
- Test: `tests/integration/test_project.py` (CLI tests via `main([...])`, as the `set-photo` tests do)

**Interfaces:**
- Consumes from Task 3: `detect_workflow`, `estimate_panel_masks`, `apply_mask_estimates`.
- Produces these commands. All take `path -o OUTPUT [--json]`, write a new project copy, and refuse an existing output, as `set-photo` does.
  - `astromosaic project set-mode PATH -o OUT simple|sky-ground`
  - `astromosaic project set-role PATH -o OUT --panel N=sky|sky-ground|ground`
    - `--panel` may repeat. N is one-based. Out of range → exit 2 with "Panel N does not exist."
  - `astromosaic project auto-masks PATH -o OUT [--progress]`
    - First runs the foreground check on panels whose `foreground_suggestion` is `None`, with a `DETECTION_EDGE` thumbnail and `suggest_foreground`.
    - Then estimates masks for every panel where `needs_auto_mask` holds.
    - Prints one line per panel: `Panel N: <Role> · mask <Status>`.
    - In JSON: `{"panels": [{"panel": N, "role": ..., "mask": ...}], "problems": [...]}`.
    - Exit 0 even with problems, which are listed. Exit 1 if every panel failed.

- [ ] **Step 1: Write the failing tests**

```python
def test_cli_set_role_and_mode_save_manifest_16(tmp_path) -> None:
    assert main(["project", "set-role", str(path), "-o", str(a), "--panel", "2=ground"]) == 0
    assert load_project(a).panels[1].role == "ground"
    assert main(["project", "set-mode", str(a), "-o", str(b), "sky-ground"]) == 0
    assert load_project(b).workflow == "sky-ground"

def test_cli_auto_masks_reports_roles_and_states(tmp_path, capsys) -> None:
    assert main(["project", "auto-masks", str(path), "-o", str(out), "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["panels"][0] == {"panel": 1, "role": "sky-ground", "mask": "auto"}

def test_cli_set_role_rejects_a_missing_panel(tmp_path) -> None:
    assert main(["project", "set-role", str(path), "-o", str(out), "--panel", "9=sky"]) == 2
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/integration/test_project.py -k cli_ -v`

Expected: the new tests fail with an argparse error (exit 2 for the wrong reason, or `SystemExit`).

- [ ] **Step 3: Implement the parsers and actions**

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\pytest.exe tests/integration/test_project.py -v`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/cli/project.py tests/integration/test_project.py
git commit -m "Add project set-mode, set-role and auto-masks commands"
```

### Task 5: Desktop mode, banner and role column

**Files:**
- Create: `src/astromosaic/ui/role_colors.py`
- Modify: `src/astromosaic/ui/panel_table.py`:
  - a `"Role"` column after `"Panel"` in the Overview view, painted as a colored chip by `_PanelDelegate`;
  - `"Sky mask"` shows `mask_status` text.
- Modify: `src/astromosaic/ui/project_window.py`:
  - a mode combo beside the layer box;
  - the banner;
  - the role submenu in the panel context menu;
  - an `AutoMaskJob` run after `ForegroundJob` in *Sky + Ground* mode.
- Modify: `src/astromosaic/ui/mosaic_job.py`: `AutoMaskJob`, which calls `estimate_panel_masks`.
- Test: `tests/integration/test_panel_table.py`, `tests/integration/test_desktop_project.py`

**Interfaces:**
- Consumes: Tasks 1 and 3.
- Produces:
  - `ROLE_COLORS: dict[PanelRole, str]` and `REVIEW_COLOR = "#D0453A"` (hex values from Global Constraints).
  - `ROLE_LABELS = {"sky": "Sky", "sky-ground": "Sky + Ground", "ground": "Ground"}`.
  - `MASK_LABELS = {"auto": "Auto", "review": "Review", "edited": "Edited", "missing": "Missing"}`.
  - `class AutoMaskJob(_ProjectJob[tuple[MosaicProject, tuple[str, ...]]])`, with `__init__(project, indices, parent)`.
- **Window behavior:**
  - **Mode combo** ("Simple", "Sky + Ground"):
    - A change commits `replace(project, workflow=...)` as the undo step "Change Mode".
    - Switching to *Sky + Ground* starts `AutoMaskJob` for the panels where `needs_auto_mask` holds.
  - **After `ForegroundJob(after_add=True)`:**
    - If the project had no panels before the add, the mode is set to `detect_workflow(project)` in the same undo step as the add.
    - Otherwise, when `project.workflow == "simple"` and `detect_workflow(project) == "sky-ground"`, a banner appears above the panel table:
      - Text: "Ground found in N panels. Use Sky + Ground mode?"
      - Buttons: "Use Sky + Ground" and "Dismiss".
      - Dismissing it lasts for the session.
  - **Context menu** "Role ▸ Sky / Sky + Ground / Ground": commits `with_role` for the selected panels as the undo step "Set Panel Role". In *Sky + Ground* mode it then starts `AutoMaskJob` for those panels.
  - **In *Simple* mode** the Role column is still shown, so the user sees what detection found. No `AutoMaskJob` runs.
  - **Preview outlines:** in *Sky + Ground* mode the panel outlines in the preview (`ui/sky_viewport.py`) use `ROLE_COLORS[panel.role]`. *Simple* mode keeps today's outline color.
  - **Deferred to S3:** the editor's refined-edge overlay (spec §6.3), because the edge refinement it shows is built in S3.

- [ ] **Step 1: Write the failing tests**

```python
def test_role_column_shows_label_and_color(qtbot) -> None:
    # panel_row for a with_role("ground") panel: model.data(cell(row, "Role")) == "Ground",
    # model.data(..., Qt.ItemDataRole.DecorationRole) is a QColor equal to QColor(ROLE_COLORS["ground"])

def test_sky_mask_column_shows_review_state(qtbot) -> None:
    # sky-ground panel with mask_state "review" -> "Sky mask" cell text "Review"

def test_new_project_takes_the_detected_mode(qtbot, tmp_path) -> None:
    # add a mixed TIFF to an empty window -> project.workflow == "sky-ground", undo restores empty project

def test_banner_offers_the_mode_for_an_existing_simple_project(qtbot, tmp_path) -> None:
    # simple project with one sky panel, add a mixed panel -> banner visible, workflow still "simple";
    # click "Use Sky + Ground" -> workflow "sky-ground" and AutoMaskJob launched

def test_set_role_from_the_context_menu_is_one_undo_step(qtbot, tmp_path) -> None: ...
```

Use the existing window fixtures and job-wait helpers of `test_desktop_project.py`. Windows open on the second monitor when one is available (AGENTS.md §7).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/integration/test_panel_table.py tests/integration/test_desktop_project.py -k "role or mode or banner or review" -v`

Expected: FAIL.

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run the desktop test files**

Run: `.venv\Scripts\pytest.exe tests/integration/test_panel_table.py tests/integration/test_desktop_project.py tests/integration/test_desktop_project_history.py -v`

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/ui/role_colors.py src/astromosaic/ui/panel_table.py src/astromosaic/ui/project_window.py src/astromosaic/ui/mosaic_job.py tests/integration/test_panel_table.py tests/integration/test_desktop_project.py
git commit -m "Show panel roles in color and choose the workflow mode in the desktop"
```

### Task 6: Mask thumbnails in the panel list and boundary grow/shrink

**Files:**
- Create: `src/astromosaic/pipeline/mask_preview.py` (Qt-free)
- Modify: `src/astromosaic/core/masks.py`: `shift_boundary`
- Modify: `src/astromosaic/ui/panel_table.py`:
  - a `"Mask"` thumbnail column after `"Role"` in Overview;
  - rows are 68 px tall in Overview.
- Modify: `src/astromosaic/ui/mosaic_job.py`: `ForegroundJob` and `AutoMaskJob` also return previews.
- Modify: `src/astromosaic/ui/project_window.py`:
  - the preview cache;
  - double-click on the Mask cell opens the editor;
  - Apply in the editor sets `mask_state=None` (edited).
- Modify: `src/astromosaic/ui/mask_editor.py`: "Grow sky" and "Grow ground" buttons.
- Test: `tests/numerical/test_mask_preview.py`, `tests/integration/test_panel_table.py`, `tests/integration/test_desktop_project.py`

**Interfaces:**
- Produces `mask_preview(display: NDArray[np.uint8], labels: NDArray[np.uint8] | None, size: tuple[int, int] = (96, 64)) -> NDArray[np.uint8]`.
  - Input: a grayscale display image (H×W) and the mask labels on the same grid, or `None`.
  - Output: an RGBA image letter-boxed into `size`.
  - Tints at 35% opacity: sky with `ROLE_COLORS["sky"]`, foreground with `ROLE_COLORS["ground"]`.
  - *(Superseded 2026-12-05: automatic masks have only sky and ground, and the preview tints sky blue and everything else green; see Q-056.)* Unclassified cells get diagonal hatching: every 4th diagonal pixel set to `REVIEW_COLOR`.
  - The hex values are passed in as constants, so the module stays Qt-free. Define `SKY_TINT`, `GROUND_TINT` and `HATCH` in `mask_preview.py` and import them into `role_colors.py`, so there is one source.
- Produces `shift_boundary(mask: SourceMask, grow: Literal["sky", "ground"]) -> SourceMask` in `core/masks.py`.
  - Converts the cells of the other label and unclassified cells that are 4-adjacent to the grown label into the grown label.
- `PanelRow` gains `preview: tuple[bytes, int, int] | None`: RGBA bytes, width and height. The delegate draws it into the Mask cell.
- **Preview cache:**
  - Kept in `ProjectWindow._mask_previews: dict[tuple[str, str], tuple[bytes, int, int]]`.
  - Keyed by the source fingerprint and `sha256(mask.labels)`, or `"none"` when there is no mask.
  - The display images come from the `MASK_EDGE` thumbnails the jobs already read; no extra file reads.

- [ ] **Step 1: Write the failing tests**

```python
def test_mask_preview_tints_sky_and_ground_and_hatches_unclassified() -> None:
    display = np.full((40, 60), 128, np.uint8); labels = np.zeros((40, 60), np.uint8)
    labels[:15] = SKY; labels[25:] = FOREGROUND
    rgba = mask_preview(display, labels, (60, 40))
    assert rgba.shape == (40, 60, 4)
    assert _closer_to(rgba[5, 5, :3], SKY_TINT) and _closer_to(rgba[35, 5, :3], GROUND_TINT)
    assert np.any(np.all(rgba[16:24, :, :3] == _rgb(HATCH), axis=-1))

def test_shift_boundary_moves_the_edge_by_one_cell() -> None:
    column = [SKY, SKY, UNCLASSIFIED, FOREGROUND, FOREGROUND]   # a 1 x 5 SourceMask
    assert _column(shift_boundary(mask, "sky")) == [SKY, SKY, SKY, FOREGROUND, FOREGROUND]
    assert _column(shift_boundary(mask, "ground")) == [SKY, SKY, FOREGROUND, FOREGROUND, FOREGROUND]
    # one pass, 4-adjacent: growing sky twice also turns the first FOREGROUND cell into SKY

def test_mask_cell_shows_the_preview_and_opens_the_editor(qtbot, tmp_path) -> None:
    # after AutoMaskJob the Mask cell has a DecorationRole QImage of 96x64;
    # double-click on it launches MaskEditorJob for that row

def test_applying_an_edit_marks_the_mask_edited(qtbot, tmp_path) -> None:
    # auto mask -> open editor -> Grow sky -> Apply -> panel.mask_status == "edited", one undo step
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\pytest.exe tests/numerical/test_mask_preview.py tests/integration/test_panel_table.py tests/integration/test_desktop_project.py -k "preview or shift_boundary or mask_cell or marks_the_mask" -v`

Expected: FAIL.

- [ ] **Step 3: Implement**

- [ ] **Step 4: Run the tests to verify they pass**

Run the same command.

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/astromosaic/pipeline/mask_preview.py src/astromosaic/core/masks.py src/astromosaic/ui/ tests/
git commit -m "Show mask thumbnails in the panel list and grow or shrink the mask boundary"
```

### Task 7: Real-data acceptance, byte identity and records

**Files:**
- Modify: `src/astromosaic/pipeline/sky_ground_mask.py`: tuned `REVIEW_*` constants, only if the real data needs it
- Modify: `progression.md`, `docs/core_base_update.md` (S1 progress), `questions_open_topics.md` (Q-055 next action)

- [ ] **Step 1: Run the full checks**

Run, in order:
- `.venv\Scripts\pytest.exe`
- `.venv\Scripts\ruff.exe check src tests`
- `.venv\Scripts\mypy.exe`

Expected:
- pytest: all pass, with the skip count as before (40).
- ruff: clean.
- mypy: 22 errors (the baseline).

- [ ] **Step 2: Run automatic masks on the real sets**

Run `astromosaic project auto-masks` with `--json` on these projects:
- `data/pano16_denoise/pano16_denoise.astromosaic`
- `data/pano16/pano16.astromosaic`
- the `panaroma1` project

Expected:
- `pano16-denoise` and `pano16`: all five panels are `sky-ground`, and their masks are `auto`.
- `panaroma1`: roles and review flags are listed for the owner's review.

Save mask previews of every panel (from `mask_preview`) as PNGs in the scratchpad. Send them to the owner.

If a `pano16` mask is flagged *Review* only because of the starting thresholds, tune `REVIEW_*` on these sets. Record the values and why they were chosen.

- [ ] **Step 3: Check Simple-mode byte identity**

For each regression set:
- Export with the beta 42 packaged CLI (`dist\astromosaic-cli-0.1.0b42-windows-x64\astromosaic-cli.exe project export-photo`).
- Export with the branch from source.
- Compare the SHA-256 of the two outputs.

Expected: equal.

- [ ] **Step 4: Update the records and commit**

- `progression.md`: an entry above "## Entry Template", with the S1 changes, the checks and their numbers, and the next step (S2).
- The S1 progress line in `docs/core_base_update.md`.
- The Q-055 next action.

```bash
git add progression.md docs/core_base_update.md questions_open_topics.md src/astromosaic/pipeline/sky_ground_mask.py
git commit -m "Record sky and ground S1 acceptance"
```

- [ ] **Step 5: Merge**

Merge `sg1-roles-masks` into `main` with `--no-ff` after the owner has looked at the mask previews.
