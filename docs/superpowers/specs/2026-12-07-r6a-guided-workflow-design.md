# R6a: guided workflow from import to export

Requested by the owner on 2026-12-07. Owner-approved scope; the approach (B, a shared next-step layer) was chosen by the owner the same day.

## 1. Intent

Today a Sky + Ground mosaic takes about eight required desktop actions after the panels are added, and some of them are not obvious: the layer box opens on *Sky*, the preview does not build after Align, projection and light settings sit in a modal dialog, and export opens two dialogs in a row. The CLI cannot create a project without typing the output grid by hand.

R6a makes the application lead the user: everything that can run on its own runs, the user is asked only for what is really missing, and the next useful action is visible. The R6 target applies: **from Add Panels to export in at most five actions** on `pano16-denoise`, Test1 and `panaroma1`.

The owner reported the same friction points as the survey of the current flow (owner, 2026-12-07).

## 2. Split of R6

- **R6a (this document):** guided flow, preview side panel, single export dialog, status column, CLI flow.
- **R6b (later, own design):** manual sky and ground control-point editor (recovery of unlinked panels and *Ground unplaced* panels) and the lens group editor. R6b touches the numerical solve and stays in the lead session.

## 3. Goals

1. **Automatic plate solve after import (owner).** After the existing automatic steps (foreground check, mode detection, automatic sky masks), the sky panels are plate solved in the background, as the last automatic step, when focal length and pixel size are known for them and ASTAP is configured.
2. **Missing information is completed by the user (owner).** When focal length or pixel size is missing, the user is asked for it, then the solve starts.
3. **Align is highlighted after the solve (owner).**
4. **Composition opens by default in Sky + Ground (owner).** The preview layer box selects *Composition* when the project is in Sky + Ground mode and a ground solution exists.
5. **Projection on the preview page with automatic refresh (owner).** The projection choice moves from Mosaic Settings to the preview page; changing it rebuilds the preview automatically.
6. **Light settings on the preview page (owner).** Exposure and the other important look settings move from Mosaic Settings to the preview page and refresh it automatically (list in Section 6.4).
7. **One missing-information dialog.** One window lists the panels that block the solve, grouped by camera, and asks for the missing values once per camera; it also asks for the ASTAP setup when ASTAP is not configured.
8. **No double solving.** Automatic plate solves write WCS sidecars as today; Align already checks saved sidecars first (`collect_anchors`, method `wcs-sidecar`), so it reuses them as anchors.
9. **Plate Solve moves out of the main row** into the *More* menu (it stays available, also for single panels).
10. **Align opens the preview.** After a successful Align the window switches to the Preview page and builds the preview.
11. **Export in one dialog.** Format, alpha and destination path (with *Browse…*) are chosen in one dialog instead of the export review followed by a save dialog.
12. **Export gives what the user sees.** An export uses the grid of the preview the user is looking at, including the composition layer, without pressing *Use Preview Grid* first.
13. **A status column that says the next step** per panel (Section 6.5).
14. **CLI flow.** `project create` no longer requires `--center`, `--scale` and `--size`; `astromosaic mosaic <project.astromosaic>` runs the whole flow (solve, align, export).

## 4. Non-goals

- The control-point editor and the lens group editor (R6b).
- A wizard window (approach C, rejected).
- New numerical behavior: the plate solve, Align, ground stitch, tonal solve and renderers keep their algorithms. R6a only orders, starts and presents them.
- Camera RAW import (still the deferred R1 item).
- Autosave. *Save Project* stays an explicit action and is not counted in the five actions.

**Anti-goals** (a failure even if it technically works):

- The user is interrupted by a dialog when nothing is missing.
- An automatic step blocks the window or cannot be cancelled.
- An automatic step overwrites a choice the user made by hand (a manual role, a manual mask, a typed optical value, a chosen layer, a chosen projection).
- The export differs from what the preview shows.

## 5. Approaches

- **A. Chained jobs in the window.** Each `_finish_*` handler in `project_window.py` starts the next job. Smallest change, but the "what comes next" logic is spread over a ~3300-line window, and the CLI and the status column would have to repeat it.
- **B. A shared next-step layer (chosen by the owner).** A small Qt-free module reads the project and per-panel facts and returns the workflow state: what is blocked, what can run now, what the user should do next. The desktop uses it to start automatic steps and highlight Align, the status column uses it for its text, and the CLI `mosaic` command uses it to run the same sequence. The logic lives in one place and is tested without Qt.
- **C. A wizard dialog.** Rejected: the owner wants guidance in place, in the main window.

## 6. Design

### 6.1 Workflow state module

New module `src/astromosaic/pipeline/workflow.py` (Qt-free, no I/O of its own).

- **Input:** the `MosaicProject` and a `WorkflowFacts` value with what the caller already knows per panel:
  - WCS status (embedded, sidecar, none);
  - optics: focal length and pixel size, each present or missing;
  - camera identity (EXIF model) for grouping;
  - last solve outcome (none, running, solved, failed);
  - whether ASTAP is configured.
  
  The module never inspects files itself; the desktop fills the facts from its panel inspections and the CLI from the same inspection functions.
- **Output:** a `WorkflowState` with
  - per panel: one `PanelStep` (Section 6.5) and the reason text;
  - the project step, in order: `add-panels` → `complete-optics` (some sky panel lacks focal length or pixel size, or ASTAP is missing) → `solve` (sky panels without WCS whose optics are complete) → `align` (no alignment, or an outdated one) → `preview` → `export`;
  - the list of panels to solve automatically.
- **Rules:**
  - Only sky panels (roles *Sky* and *Sky + Ground*) are solved; *Ground* panels never are.
  - A panel that already has an embedded or sidecar WCS is not solved again.
  - A failed automatic solve does not block Align: Align can still place the panel by its stars and anchor the frame through other panels or its own crop solves. The step moves on to `align` once every solvable panel was tried.
  - The `align` step does not wait for the solve: the user may press Align at any time; it uses whatever sidecars exist.
  - `export` is offered once an alignment exists (and, in Sky + Ground, a ground solution or the user's choice to export the sky only).

### 6.2 Automatic chain in the desktop

After *Add Panels* (dialog or drop), the existing chain continues: foreground check → mode detection → automatic sky masks (Sky + Ground) → **new:** workflow state → automatic plate solve or the missing-information dialog.

- The automatic solve is the existing plate solve job run over `WorkflowState`'s solve list, in the background, with progress and *Cancel Job*. Its sidecars are written as today.
- If the state is `complete-optics`, the missing-information dialog (6.3) opens once, after the masks finish. If the user closes it, nothing is solved and the status column shows what is missing; the dialog can be reopened from the status line link or from *More → Complete Plate Solve Info…*.
- When the solve finishes (or is skipped), the **Align button is highlighted**: it becomes the default/primary button style and the status line says "Next: Align". Highlighting follows the workflow step, so it also appears when a project is opened that needs alignment.
- After a successful Align: switch to the Preview page and build the preview (the composition layer in Sky + Ground).
- Every automatic edit goes through the existing undo history as today (the after-add edit merges with *Add Panels*).

### 6.3 Missing-information dialog

- Lists the sky panels that block the solve, **grouped by camera model** (EXIF). One row per camera: camera name, number of panels, focal length (mm), pixel size (µm). Known values are filled and editable; a camera-catalog pixel-size estimate is shown as such, as in Panel Settings today.
- Values entered for a camera apply to all panels of that camera, as the same per-panel optics override Panel Settings writes (`PanelOptics`).
- When ASTAP is not configured, the dialog shows the ASTAP executable and catalog fields from Plate Solve Settings in the same window.
- Buttons: **Solve** (saves the values and starts the automatic solve) and **Skip** (no solve; Align then aligns by stars and anchors only if ASTAP is set).

### 6.4 Preview side panel

A collapsible panel on the right of the Preview page, beside the viewport (sketch approved in conversation):

```
┌──────────────────────────────────┬────────────────────┐
│                                  │ ▾ Projection       │
│        mosaic preview            │ ▾ Light            │
│                                  │ ▾ Ground           │
│                                  │ [Mosaic Settings…] │
├──────────────────────────────────┤ [Export Mosaic…]   │
│ Layer [Composition▾]             │ ▾ Display          │
└──────────────────────────────────┴────────────────────┘
```

- **Projection:** the sky projection (and the Panini distance when Panini is chosen). Changing it reframes with Auto Frame and rebuilds the preview.
- **Light:** Exposure (Off / Manual EV / Exposure metadata), Brightness matching (Off / Sky Offset / Standard), Vignetting, Sky gradient.
- **Ground** (Sky + Ground only): ground EV and the typed ground offset (the same fields as Mosaic Settings today).
- **View angles** (yaw, pitch, roll, field of view) stay where R4c put them; they are not duplicated.
- **Stays in Mosaic Settings:** Auto Frame and its locks, band and filter settings, the surface-brightness declaration, the mono refinement background, and anything scientific. The moved fields are removed from Mosaic Settings, so there is one place for each setting.
- Each change is one undoable edit and **rebuilds the preview automatically after a short pause** (debounce, so dragging through values does not start a render per value). A running preview is cancelled and restarted, as ground drags do today.
- Midtones and the display tone are in the side panel while it is open (display only, no rebuild). The viewport bar shows them only while the panel is closed. Decided by the owner on 2026-12-25 ([Q-067](../../../questions_open_topics.md#q-067---preview-display-controls-viewport-bar-r6a-64-or-side-panel-ui-redesign)); the first version of this spec kept them in the bar.

### 6.5 Status column

A *Status* column in the default panel table view, one short text per panel from `PanelStep`:

| Step | Text |
|---|---|
| missing optics | Needs focal length / Needs pixel size |
| waiting | Waiting to solve |
| solving | Solving… |
| solved | Solved (or *WCS in file* for embedded solutions) |
| failed | Solve failed (tooltip: reason) |
| aligned | Aligned |
| ground | Ground placed / Ground unplaced / Ground stale (Sky + Ground) |
| ground only | Ground panel (not solved) |

The existing *Alignment* and *Ground* columns stay in their views.

### 6.6 Export

- **One dialog:** the export review dialog gets a destination field with *Browse…*; format and alpha are chosen in the same window, and **Export** starts the job. The separate save dialog is removed. Overwrite rules stay as today (an existing file or alpha file stops the export with a clear message).
- **What you see is what you export:** when the preview is automatically framed, the export (sky photo and composition) uses the preview's fitted grid; *Use Preview Grid* stays only as a way to lock that grid into the project.

### 6.7 CLI

- `astromosaic project create` makes `--center`, `--scale` and `--size` optional. Without them the project is created with automatic framing (`auto_frame_preview`), as a new desktop project is. With them, behavior is unchanged.
- `astromosaic mosaic <project.astromosaic> -o <output>` (when its single positional argument is a project file) runs the flow from the workflow state: detect mode and masks if not done, solve the solvable sky panels, align (with ground in Sky + Ground), and export the photo (composition in Sky + Ground). It saves the updated project next to the input as a copy (same rule as the other project commands), prints the steps and their results, and supports `--json`. Missing optics stop it with a clear message naming the panels and the `set-optics` command.
- New `astromosaic project set-optics <project> --camera MODEL|--panel N --focal MM --pixel-size UM` writes the same optics overrides as the dialog.
- `astromosaic mosaic` with panel paths keeps today's resolved-WCS behavior.

## 7. Constraints

- Project rules apply: processing and CLI code stay Qt-free; long work stays off the UI thread with progress and cancellation; manifest changes, if any, get a new manifest version and migration.
- Manual choices win over automatic ones (roles, masks, optics, layer, projection).
- No new dependencies.
- Records: ADR for the shared workflow layer; `progression.md`, `questions_open_topics.md` and the R6 section of `core_base_update.md` (split into R6a and R6b).

## 8. Acceptance

- **Five actions:** from an empty window to an exported photo, counted in a scripted desktop test and by hand in the packaged build:
  - `pano16-denoise` (Sky + Ground): Add Panels → Align → Export → (dialog) Export = 4 actions when optics are known; +1 with the missing-information dialog.
  - Test1 and `panaroma1` (developed TIFFs): the same count.
- The automatic solve does not run for panels that already have WCS, for *Ground* panels, or when the user pressed Skip; Align reuses the sidecars (anchor method `wcs-sidecar` in its report).
- Changing projection or a light setting on the preview page rebuilds the preview without another click and is undoable.
- The exported photo matches the preview's grid and look (same grid; values within the existing preview/export tolerance).
- CLI: `project create` without a grid plus `astromosaic mosaic <project>` produce an export from `pano16-denoise`; desktop and CLI outputs match.
- Undo/redo covers the new edits (optics from the dialog, side-panel settings).
- Existing tests pass; new tests for `workflow.py` (pure), the dialog, the side panel and the CLI commands. Packaged beta verified.

## 9. Decisions from the builder check

Calls made by the lead (the owner may override them):

- **Catalog pixel size counts as known.** A camera-catalog pixel-size estimate (the solver's `camera catalog estimate` scale origin) makes the optics complete; the dialog shows it as an estimate when it opens for another reason. Only a missing focal length or a pitch with neither a value nor an estimate blocks the solve.
- **A plate-solve setup is any setup the solver accepts:** ASTAP with its catalog, or the Gaia DR3 catalog and index. The dialog asks for a setup only when none is configured. Align's crop anchors still need ASTAP, as today.
- **Solve outcomes and *Skip* last for the session only.** No manifest change. The automatic chain runs after *Add Panels*, not when a project is opened. After reopening, a panel without WCS shows *Not solved* and the user can solve from *More → Plate Solve*; the Align highlight still follows the workflow step.
- **Projection change with a fixed grid (owner, 2026-12-07): both behaviors, chosen in the settings.** When Auto Frame is off (the user fixed the grid with *Use Preview Grid* or Mosaic Settings), a projection change on the preview page either **keeps the grid's center and scale** under the new projection (**default**) or **turns Auto Frame back on** and reframes. The choice is a setting in Mosaic Settings, next to Auto Frame; it is saved with the project if the manifest gains a field for it, otherwise as an application preference (builder's call, recorded in the ADR). When Auto Frame is on, a projection change always reframes. Either way the change is one undoable edit.
- **CLI solver paths come from flags.** `astromosaic mosaic <project>` takes `--astap`, `--astap-catalog` and the Gaia flags, like `align` and `project solve`; it does not read the desktop's Qt settings.

## 10. Left to the builder

- Widget layout details, debounce length, wording of status texts and tooltips.
- How the side panel is split from `project_window.py` (a new widget module is expected).
- The exact shape of `WorkflowFacts` and how inspections feed it.
- Whether the automatic solve runs panels in parallel (follow the existing plate solve job and the anchor solve's concurrency).
