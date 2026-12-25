# Saved Steps and Preview Worker Implementation Plan

> **For agentic workers:** Executed with the project's lead and coder workflow ([CLAUDE.md](../../../CLAUDE.md)): the lead writes the tasks marked *(lead)*, agy codes the tasks marked *(agy)* from briefs built on them through the `agy-team` skill, and the lead reviews every diff. agy Neon High also reviews the lead's own tasks before each commit; the lead confirms each finding before acting on it. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After the sky is turned, the picture stays on screen and is complete within 20 s, masks and gap fits are never computed twice, and preview work no longer slows the window.

**Architecture:** A Qt-free step store keeps results that do not depend on the view, in memory and on disk, and the pipeline asks it first. The viewer keeps its last picture during a rebuild. One lasting process runs the preview, native detail and detail grid jobs; the job threads of the window talk to it and fall back to today's in-process path.

**Tech Stack:** Python 3.13, NumPy, `multiprocessing` (spawn), PySide6, pytest. No new dependency.

**Spec:** [2026-12-25-saved-steps-and-preview-worker-design.md](../specs/2026-12-25-saved-steps-and-preview-worker-design.md), approved by the owner on 2026-12-26.

## Global Constraints

- Pictures and exports stay bit-identical. Project files, CLI commands and their JSON output do not change.
- `core`, `io`, `pipeline` and `ui/preview_client.py` stay Qt-free. The worker never imports `astromosaic.ui`. Importing a module starts no process and creates no folder.
- Everything in this stage runs on the CPU. A failed worker, store or GPU never stops the program.
- Environment names: `ASTROMOSAIC_STEP_STORE` (a folder or `off`), `ASTROMOSAIC_PREVIEW_WORKER` (`off`).
- Values: store limit 1 GiB; worker ends 60 s after an unanswered cancellation, 2 s after closing; one retry in a new worker.
- Titles of a kept picture, exactly: `Updating` and `Updating, previous settings shown` while a preview runs or is queued, otherwise `Outdated`.
- Raise a step's version number whenever its code changes.
- Work on branch `acceleration-stage-1` from `main`. Tools run from `.venv\Scripts\`. Scoped tests per task, the full suite once in Task 10. Do not push or merge without the owner's OK.
- Test windows open on the second monitor. Scripts never save a project of the owner.

## Decisions made while planning

These settle points that the spec leaves open or that the code answers differently:

1. **Store folder:** `steps` beside the default decode cache. For a decode cache at `D:\x`, it is `D:\x-steps`, so nothing unexpected appears in the parent folder.
2. **Store `off`** also turns off its memory. This gives the comparison runs truly fresh results.
3. **No budget share for masks:** the correction reads one row of mask cells at a time and takes no budget. The number of threads is limited by the bytes of those reads instead, so no second try is needed.
4. **Cancellation:** a message over the connection, not a shared signal, because a signal object cannot be sent to a running process.
5. **Scene files:** the worker waits until the window has opened a scene's cache files. Otherwise trimming could delete them in between.
6. **GPU failure:** every frame already carries a CPU picture, so the viewer always has one to show. It counts as old only if it shows another position or layer view than the scene did.
7. **Pictures during a drag:** a picture that arrives while the user is dragging waits until the drag ends. If the drag moved something, that picture is dropped, because it shows the old position. Today this cannot happen, because the view is blank during a rebuild.
8. **Where the counts appear:** in `PreviewFrame` and `PreviewResult`, not in `RenderProfile`. The CLI prints the whole export result as JSON, so a new field there would change its output.
9. **No automatic rebuild is added.** In *Composition* the desktop starts a new preview after a drag, but not after every other change. That stays. The kept picture is then titled `Outdated` until the user refreshes.

The spec is corrected where points 3, 4, 6 and 8 differ from its first version.

## Review Focus

1. **The user drags the sky again and a picture arrives before the mouse button is released:** the drag goes on. Task 6, `test_picture_waits_for_the_end_of_a_drag`.
2. **The window is closed while the worker computes:** the window closes and no process remains. Task 9, `test_closing_during_a_preview_leaves_no_process`.
3. **Undo or redo during a rebuild:** the picture that appears last belongs to the current settings. Task 6, `test_undo_during_a_rebuild_shows_the_current_settings`.
4. **Two AstroMosaic windows or a CLI export run at the same time:** both use the store, and neither reads a half-written file. Task 2, `test_two_processes_share_the_store`.
5. **A panel file is replaced while the project is open:** no saved result of the old file is used. Task 3, `test_replaced_file_is_computed_again`.

## File Structure

| File | Responsibility |
| --- | --- |
| `core/step_counts.py` (new) | Thread-safe counts of computed and reused steps |
| `pipeline/step_store.py` (new) | Keys, memory, files, limit. Knows nothing about masks or gaps |
| `pipeline/panel_steps.py` (new) | The steps `cell-mask`, `gap-model`, `edge-strips`: versions, encoding, "pixels" inputs |
| `pipeline/preview_request.py` (new) | Plain requests, and `run_request`, used by the worker and the fallback |
| `pipeline/preview_worker.py` (new) | Worker process: messages, job threads, scene transfer |
| `ui/preview_client.py` (new) | Window side: process life, messages, retry, fallback signal |
| `io/partials.py` (new) | Names and cleanup of partial cache files and folders |
| `tools/preview_scenario.py` (new) | Level 2 scenario and level 3 measurements |
| `pipeline/mosaic.py`, `edge_refine.py`, `tonal_fit.py`, `gpu_scene.py`, `storage/project.py` | Callers of the store, parallel mask pass, scene ids |
| `ui/sky_viewport.py`, `ui/project_window.py`, `ui/mosaic_job.py` | Kept picture, worker use |

---

### Task 1: Counters, scenario and baseline *(lead: counters, baseline run; agy: tool)*

**Files:** Create `src/astromosaic/core/step_counts.py`, `tools/preview_scenario.py`, `tests/numerical/test_step_counts.py`. Modify `pipeline/edge_refine.py`, `pipeline/horizon_gap.py`, `pipeline/tonal_fit.py`, `pipeline/mosaic.py` (`PreviewFrame`), `storage/project.py`, `ui/preview_state.py`, `ui/mosaic_job.py`.

**Interfaces, produces:**

```python
# core/step_counts.py
type StepOrigin = Literal["computed", "memory", "disk"]
@dataclass(frozen=True, slots=True)
class StepCounts:
    counts: tuple[tuple[str, StepOrigin, int], ...] = ()   # sorted, zero counts left out
    def of(self, step: str, origin: StepOrigin) -> int: ...
    def since(self, earlier: StepCounts) -> StepCounts: ...
def record_step(step: str, origin: StepOrigin) -> None: ...
def step_counts() -> StepCounts: ...                       # totals of this process
```

`PreviewFrame` and `PreviewResult` gain the last field `steps: StepCounts = StepCounts()`. The step functions record `computed`; the store of Task 2 records only `memory` and `disk`.

- [ ] **Step 1:** Commit the four parked code files on `q-081-preview-speed` as `Park unfinished view and compositor edits`, without review. Then `git switch -c acceleration-stage-1 main`; the changed documents come along. Commit the report, the design, this plan and the records. Leave `docs/agy-neon-preview-suggestion.md` untracked and turn the report's links to it into plain text. Before any code change, export the *Sky + Ground* composition of `s4_sg` with the CLI to `output/stage1/main.tif`, the reference of Tasks 3 and 4.
- [ ] **Step 2: Write the failing tests.**

```python
def test_counts_since_an_earlier_moment(): ...
    # two "cell-mask" computed, snapshot, one "memory": since(snapshot).of("cell-mask", "memory") == 1
    # and .of("cell-mask", "computed") == 0
def test_counts_from_many_threads_add_up(): ...       # 8 threads x 1000 records == 8000
def test_composition_preview_reports_its_steps(tmp_path): ...
    # scene_project(tmp_path): frame.steps.of("cell-mask", "computed") == panels with both labels
```

- [ ] **Step 3:** Run `pytest tests/numerical/test_step_counts.py`. Expected: FAIL, no module `step_counts`.
- [ ] **Step 4:** Implement. Record `computed` where the work starts: the body of `cell_corrected_mask` after its early returns, `fit_gap_model`, `_strip_statistics`, and the solve branch of `fit_tonal`. `preview_project` and `preview_project_layer` take `step_counts()` first and set `steps` to the difference at the end. Tests of exports compare `step_counts()` themselves. Run the tests. Expected: PASS. Commit `Count the panel steps of a render`.
- [ ] **Step 5 (agy):** Write `tools/preview_scenario.py`, starting from `output/q081/serve.py`:

```text
preview_scenario.py PROJECT [--cpu] [--worker off] [--store DIR] [--json FILE] [--acceptance]
```

  It copies the manifest to a new folder `output/preview_scenario/<time>-<pid>/`, uses an empty step store there, never saves, and closes the window at the end. Imports of Qt and the application stay under `if __name__ == "__main__"`, because a spawned worker imports the script again. Steps that change a setting start the preview themselves. Each check prints `PASS|FAIL name value limit`; the exit code is 1 when a check fails. A blank moment is any event loop turn with `viewport.frame is None` after the first picture.

| Step | Action | Checks |
| --- | --- | --- |
| open | Open, layer *Composition*, wait until idle | Every mask panel computed once |
| turn | Mouse drag on the canvas; with `--cpu`, `grid_dragged.emit` with the center moved by 5° | Blank 0 ms; `cell-mask`, `gap-model`, `edge-strips` computed 0 |
| projection | ZEA to CAR through `_commit_project` | The same |
| mask | Flip one boundary cell of one panel's mask | Blank 0 ms; `cell-mask` computed 1 |
| gpu | Switch the layer view to *Ground* on the scene, then `_disable_scene("scenario")`; skipped with `--cpu` | Blank 0 ms; a CPU preview of that layer view finishes |
| reopen | New window, same store | `cell-mask` and `gap-model` computed 0 |
| worker | Kill the worker process during a preview; skipped until Task 9 | The preview finishes; no process is left |

  `--acceptance` also prints the times of each step, the pan P95 at fit during the rebuild, texture loads per preview (calls of `GpuMosaicCompositor.set_panels`), and the peak working set of all own processes through `GetProcessMemoryInfo`.
- [ ] **Step 6 (lead):** Run it on `data/pano16_denoise/s4_sg.astromosaic`, once with and once without `--cpu`, both at the same time. Expected: exit code 1, with FAIL for blank time and computed steps on *turn*, *projection*, *mask* and *reopen*. Then run `--acceptance` once on the `panaroma1` project. Record both outputs and the split of the opening time in `progression.md`. Commit `Add the preview scenario and its baseline`.

### Task 2: Step store *(lead)*

**Files:** Create `src/astromosaic/pipeline/step_store.py`, `tests/numerical/test_step_store.py`. Modify `tests/conftest.py`.

**Interfaces, consumes:** `record_step`. **Produces:**

```python
type Inputs = tuple[str | int | float | bool | bytes | None | Inputs, ...]
@dataclass(frozen=True, slots=True)
class Step[T]:
    name: str
    version: int
    encode: Callable[[T], dict[str, NDArray[Any]]]
    decode: Callable[[Mapping[str, NDArray[Any]]], T]
@dataclass(frozen=True, slots=True)
class Found[T]:
    value: T
class StepStore:
    def __init__(self, root: Path | None, limit_bytes: int = 1024**3) -> None: ...  # None: off
    def load[T](self, step: Step[T], inputs: Inputs) -> Found[T] | None: ...
    def save[T](self, step: Step[T], inputs: Inputs, value: T) -> None: ...
    def get[T](self, step: Step[T], inputs: Inputs, compute: Callable[[], T]) -> T: ...
    def trim(self) -> None: ...
def default_step_store() -> StepStore: ...   # one object per folder and process
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_a_result_is_computed_once(): ...            # calls == 1; the second is "memory"
def test_a_new_store_reads_the_file(): ...           # a second StepStore(root): "disk", equal arrays
def test_each_part_of_the_key_counts(): ...          # step name, version, app version, each input
def test_other_input_types_are_refused(): ...        # an object or an array: TypeError
def test_a_failed_or_cancelled_step_stores_nothing(): ...  # MosaicCancelled passes through
def test_a_damaged_file_is_computed_again(): ...     # b"broken" and a truncated .npz
def test_a_folder_that_cannot_be_written_is_ignored(): ... # root is a file: value returned, no error
def test_trim_removes_the_oldest_use_first(): ...    # reading a file renews it
def test_two_processes_share_the_store(): ...        # two spawned writers and readers, 200 rounds
def test_off_keeps_nothing(monkeypatch): ...         # "off": compute runs every time
def test_default_folder(monkeypatch): ...            # default, cache at x -> x-steps, own folder,
                                                     # decode cache "off" -> default folder
```

- [ ] **Step 2:** Run them. Expected: FAIL, no module `step_store`.
- [ ] **Step 3:** Implement. The key is the SHA-256 of `repr((name, version, version("astromosaic"), inputs))`; refuse other types before hashing. Write `.<digest>.<pid>-<uuid>.npz` and `os.replace`, read with `allow_pickle=False`, renew the time on a read. Keep the 256 most recent results in memory. `save` trims after every 32 writes; `trim` also removes temporary files older than 24 hours. A failing read or write logs at info level only. `conftest.py` sets `ASTROMOSAIC_STEP_STORE` to a session folder, like the decode cache fixture.
- [ ] **Step 4:** Run the tests. Expected: PASS. Commit `Add a store for results that do not depend on the view`.

### Task 3: Use the store for the four steps *(lead)*

**Files:** Create `src/astromosaic/pipeline/panel_steps.py`, `tests/numerical/test_panel_steps.py`. Modify `pipeline/edge_refine.py`, `pipeline/mosaic.py`, `pipeline/tonal_fit.py`, `tests/numerical/test_tonal_stars.py`.

**Interfaces, consumes:** Task 2. **Produces:**

```python
# panel_steps.py
def pixels_inputs(path: Path, descriptor: PanelDescriptor, enhanced: EnhancedRaster | None,
                  raw_white_balance: RawWhiteBalance | None, keep_icc: bool) -> Inputs: ...
def mask_inputs(mask: SourceMask) -> Inputs: ...          # source size and SHA-256 of the labels
CELL_MASK: Step[bytes | None]                              # None: the mask stays as it is
GAP_MODEL: Step[GapModel | None]
EDGE_STRIPS: Step[tuple[float, float]]
# edge_refine.py: both gain the keyword  pixels: Inputs | None = None  (None: no store)
def cell_corrected_mask(source, mask, context=None, *, pixels=None) -> SourceMask: ...
EdgeRefiner.for_panel(source, mask, context=None, *, pixels=None) -> EdgeRefiner | None
# tonal_fit.py: fit_tonal(..., store: StepStore | None = None); TONAL: Step[TonalSolution], version 4
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_second_preview_computes_no_panel_step(tmp_path): ...   # moved center, then CAR: all 0
def test_a_changed_mask_computes_one_panel(tmp_path): ...       # cell-mask computed == 1
def test_replaced_file_is_computed_again(tmp_path): ...         # new pixels: result equals a fresh one
def test_each_pixels_input_counts(): ...       # path, size, time, enhancement, white balance, ICC
def test_a_hand_made_mask_has_its_own_result(tmp_path): ...     # same cells, hand mask or not
def test_gap_width_counts(tmp_path): ...
def test_stored_results_equal_computed_ones(tmp_path): ...      # all four steps, exact arrays, also
                                                                # a missing gap model and a fallback
def test_preview_and_export_equal_with_the_store_off(tmp_path): ...  # exact pixels and validity
def test_ground_drag_computes_no_panel_step(tmp_path): ...
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Reuse the caller changes of `e2aed39` as a reference, without `panel_memo.py`. The inputs of `cell-mask` are pixels, mask and whether the scope counts the mask as made by hand; of `gap-model` pixels, mask and width; of `edge-strips` pixels. Turn `save_solution` and `load_solution` into the encoder and decoder of `TONAL`, with today's key as one `repr` string, and pass `default_step_store()` instead of `cache.root / "tonal"`. The one-entry memory of `fit_tonal` stays, because it also keeps the sky estimates. Old files in the decode cache's `tonal` folder are left to its `trim`.
- [ ] **Step 4:** Run the new tests with `test_edge_refine.py`, `test_edge_sky_cells.py`, `test_horizon_gap.py`, `test_tonal_stars.py`, `test_decode_cache.py`. Expected: PASS.
- [ ] **Step 5:** Export the *Sky + Ground* composition of `s4_sg` with an empty store, a filled one and `off`. Expected: pixels and validity equal to `output/stage1/main.tif` in all three. Run the scenario. Expected: the computed counts pass, the blank checks still fail. Commit `Reuse masks, gap fits, edge settings and tonal solutions`.

### Task 4: First mask pass in parallel *(lead)*

**Files:** Modify `pipeline/mosaic.py` (`_open_sky_mosaic`), `pipeline/edge_refine.py` (`_RefinerScope`). Test `tests/numerical/test_panel_steps.py`.

**Interfaces, produces:**

```python
def _refine_panels(
    raws: Mapping[int, PanelSource], masks: Mapping[int, SourceMask], pixels: Mapping[int, Inputs],
    working_bytes: int, context: JobContext,
) -> dict[int, tuple[SourceMask, EdgeRefiner | None]]: ...   # keyed by panel index
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_parallel_masks_equal_sequential_ones(tmp_path, monkeypatch): ...   # workers 1 and 4
def test_masks_of_several_panels_run_together(tmp_path): ...  # a Barrier(2) in both corrections passes
def test_both_layers_share_one_correction(tmp_path): ...      # sky and ground set: computed once each
def test_an_error_names_the_panel(tmp_path): ...              # "Input panel 2: ..."
def test_cancelling_stops_every_thread(tmp_path): ...         # MosaicCancelled, no thread left
def test_a_small_budget_uses_one_worker(tmp_path): ...
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Open all refined panels first, as the gap fits do, and call `_refine_panels` before the panel loop. The workers are the smallest of `cpu_workers()` in `core/resources.py`, the number of panels, and `working_bytes` divided by `16 *` the largest `tile_bytes` of a full-width strip as high as one mask cell, but at least 1. Each task runs in its own `copy_context()`. A `Lock` in the scope guards both dictionaries, not the computation.
- [ ] **Step 4:** Run the tests and those of Task 3. Expected: PASS. Repeat the export comparison of Task 3 with an empty store. Expected: equal.
- [ ] **Step 5:** Measure the first mask pass on `panaroma1` with an empty store. Required: 10 s or less (23.5 s before). If it is slower, stop here and decide with the owner on a process pool, as the spec says. Commit `Correct the masks of several panels at once`.

### Task 5: The viewer keeps a picture *(agy)*

**Files:** Modify `ui/sky_viewport.py`. Test `tests/integration/test_preview_hold.py` (new on this branch).

**Interfaces, produces:**

```python
# sky_viewport.py
type HeldPicture = Literal["right", "old"]
SkyViewport.drag_ended = Signal(bool)                   # after any drag; True when it moved something
def hold_frame(self, kind: HeldPicture) -> None: ...    # no effect without a frame
@property
def held(self) -> HeldPicture | None: ...               # None again after set_frame
@property
def dragging(self) -> bool: ...                         # sky or ground
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_a_held_picture_keeps_zoom_pan_and_stretch(): ...    # frame object, zoom and pan unchanged
def test_a_held_picture_has_no_detail_outlines_or_crop(): ...
def test_a_held_picture_requests_no_detail(): ...  # visible_detail() and scene_detail_request() are None
def test_an_old_picture_cannot_be_dragged(): ...   # can_drag_sky and can_drag_ground are False
def test_a_right_picture_can_be_dragged(): ...     # both stay True with a layered scene
def test_a_new_frame_ends_the_hold(): ...
def test_a_lost_gpu_scene_holds_the_cpu_picture_as_old(): ...  # after a drag, or another layer view
def test_a_lost_gpu_scene_of_a_current_preview_holds_nothing(): ...
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. `hold_frame` leaves `_frame`, the scene, the analytic view and the ground adjustment as they are. It ends a sky or ground drag only when the kind is `old`. In `_fallback` and on `scene_lost`, hold as `old` before `layered_scene_lost` is emitted if a hold was active, or if the scene was drawn through an analytic view, with a ground adjustment or in another layer view than the CPU picture. Otherwise the CPU picture is current and nothing is held.
- [ ] **Step 4:** Run them with `tests/integration/test_gpu_settings.py`. Expected: PASS. Commit `Let the viewer keep its picture during a rebuild`.

### Task 6: The window keeps the picture *(agy)*

**Files:** Modify `ui/project_window.py`. Test `tests/integration/test_preview_hold.py`.

**Interfaces, consumes:** Task 5. **Produces:** `_clear_preview(self, *, keep: bool = True)` and `_clear_preview_view(self, *, keep: bool = True)`. The parked version of this file on `q-081-preview-speed` is a reference only.

| Caller of the clearing functions | Keep? |
| --- | --- |
| `_refresh`, `_start_preview`, `_start_crop`, `_apply_crop`, after building enhanced panels, failed or cancelled preview | Yes |
| `_set_project`, `_layer_changed` when the user or the band changed it, no panel left | No |
| `_layer_changed` from `_layered_scene_lost` | Yes, as old |
| `_restore_crop_preview` | Yes, until it paints the stored preview; without one the picture stays |

One field decides the kind, because `PreviewState` is already empty when a preview starts: `_picture_selection: PreviewSelection | None`. It is set when a picture is painted, and to the committed selection right after a sky or ground drag is committed, before `_refresh`. The kind is `right` exactly when it equals the current selection. This also covers undo, *Refresh* and a new resolution.

- [ ] **Step 1: Write the failing tests** with a small project and a fake GPU scene where needed.

```python
def test_no_blank_view_after(change): ...
    # parametrized: sky drag, ground drag, projection, mask, panel removed, undo, resolution
def test_blank_view_after(change): ...               # another project, another layer, last panel removed
def test_titles(): ...                               # the three exact titles; a mask change in
                                                     # Composition without a new preview: "Outdated"
def test_a_dragged_picture_skips_coarse_pictures(): ...   # proxies without a scene are not shown
def test_an_old_picture_takes_the_first_coarse_one(): ...
def test_the_cpu_viewport_takes_the_first_coarse_picture(): ...   # after a drag too
def test_export_crop_grid_and_overlap_stay_off_while_held(): ...
def test_failure_and_cancellation_keep_an_outdated_picture(): ... # the status line gives the reason
def test_picture_waits_for_the_end_of_a_drag(): ...  # drag_ended(False): shown; True: dropped, no jump back
def test_undo_during_a_rebuild_shows_the_current_settings(): ...
def test_a_second_drag_cancels_the_running_preview(): ...
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. `PreviewState` is cleared exactly as today. `_show_proxy` stores a skipped picture in the state but does not paint it. While `viewport.dragging`, the whole `_update_preview_view` waits for `drag_ended`, not only the painting, because it also sets outlines, crop and sky grid. Three places read `viewport.frame` as "there is a preview" (`git grep "viewport.frame\b" src/astromosaic/ui/project_window.py`); where they mean a current preview, use `_preview_state.current(...)`. After a drag, `set_sky_grid` gets the committed grid and the last level pose, so that the next drag starts from there.
- [ ] **Step 4:** Run the file with `test_desktop_project.py`, `test_desktop_project_history.py`, `test_desktop_sky_ground.py`, `test_preview_resolution.py`. Update tests that expect `frame is None` only where this table changes the behavior. Expected: PASS.
- [ ] **Step 5 (lead):** Run the scenario with GPU and with `--cpu`. Expected: exit code 0. Look at a real drag on `panaroma1` on the second monitor. Commit `Keep the picture on screen while a preview is rebuilt`.

**Pause point:** the spec allows stopping here with a usable result. Measure `--acceptance` on `panaroma1`, tighten the 20 s target if the result allows it, and tell the owner.

### Task 7: Requests and scenes that can leave the process *(lead)*

**Files:** Create `src/astromosaic/pipeline/preview_request.py`, `tests/numerical/test_preview_request.py`. Modify `pipeline/gpu_scene.py`, `pipeline/mosaic.py` (`_gpu_scene`, `SkyCalibrationError`), `ui/mosaic_job.py`, `tests/integration/test_desktop_project.py` (its patches of `mosaic_job.preview_project` move to `preview_request`).

**Interfaces, produces:**

```python
@dataclass(frozen=True, slots=True)
class LayerRequest:
    project: MosaicProject; layer: Layer; band: str | None; view: LayerView
    adaptive_edge: int | None; resolution_scale: int; grid: RenderSpec | None
    inspect_crop: bool; gpu_scene: bool; proxies: bool
@dataclass(frozen=True, slots=True)
class DetailRequest:
    project: MosaicProject; layer: Layer; band: str | None; view: LayerView
    grid: RenderSpec; window: Region
@dataclass(frozen=True, slots=True, eq=False)
class GridsRequest:
    scene_id: str; window: Region; step: int; scene: GpuScene | None   # None: the worker knows it
type Request = LayerRequest | DetailRequest | GridsRequest
type Picture = Callable[[PreviewFrame], None]
type Answer = PreviewFrame | GpuDetail      # a detail's scene has no pixels when it was sent
def run_request(request: Request, context: JobContext, on_picture: Picture | None = None) -> Answer: ...

# gpu_scene.py: GpuPanel gains  cache_key: str = "";  GpuScene gains  scene_id: str = ""
def without_pixels(scene: GpuScene) -> GpuScene: ...            # empty pixels, no finer levels
def open_scene(scene: GpuScene, root: Path) -> GpuScene: ...    # pixels again from the decode cache
```

- [ ] **Step 1: Write the failing tests.**

```python
def test_everything_that_is_sent_survives(value): ...   # pickle round trip, each field compared:
    # the three requests, PreviewFrame with outlines, reports, profile and steps, GpuDetail,
    # corrections with tonal terms, one panel with a WCS geometry
def test_calibration_error_keeps_its_requirement(): ... # type, text and requirement after pickling
def test_a_scene_without_pixels_is_small(): ...         # pickled size < 2 MiB for the test scene
def test_a_scene_opened_from_the_cache_is_equal(): ...  # pixels, validity, factor, finer levels
def test_a_missing_cache_entry_is_an_os_error(): ...
def test_grids_from_a_scene_without_pixels_are_equal(): ...
def test_requests_equal_the_direct_calls(): ...         # sky, ground, composition, detail window
```

- [ ] **Step 2:** Run them. Expected: FAIL. `SkyCalibrationError` fails because its constructor takes two arguments; give it `__reduce__`.
- [ ] **Step 3:** Implement, and let the three jobs build a request and call `run_request`. Their results, signals and progress stay the same. `_gpu_scene` fills `cache_key` from `CachedPanelSource.key`. The window does not use `PreviewFrame.output_wcs`, so the worker sends None instead.
- [ ] **Step 4:** Run them with `test_gpu_mosaic.py` and the desktop tests of Task 6. Expected: PASS. Commit `Describe preview jobs as plain requests`.

### Task 8: Worker process and client *(lead)*

**Files:** Create `src/astromosaic/pipeline/preview_worker.py`, `src/astromosaic/ui/preview_client.py`, `src/astromosaic/io/partials.py`, `tests/integration/test_preview_worker.py`. Modify `io/decode_cache.py`, `io/raw_source.py`, `core/resources.py`, `tests/conftest.py`.

**Interfaces, consumes:** Task 7. **Produces:**

```python
# io/partials.py
def partial_path(root: Path, name: str, suffix: str = ".part") -> Path: ...  # .<name>.<pid>-<uuid><suffix>
def remove_partials(root: Path, pid: int) -> None: ...        # files and folders of that process only
# core/resources.py
def lower_process_priority() -> None: ...                     # below normal; nice 5 elsewhere
# pipeline/preview_worker.py
def run_worker(connection: Connection) -> None: ...           # process entry point
# ui/preview_client.py
class WorkerUnavailable(RuntimeError): ...
class PreviewClient:
    def __init__(self, entry: Callable[[Connection], None] = run_worker) -> None: ...
    def start(self) -> None: ...                              # returns at once
    def run(self, request: Request, context: JobContext, on_picture: Picture | None = None) -> Answer: ...
    def begin_close(self) -> None: ...                        # open cancellations now wait 2 s
    def cancel_close(self) -> None: ...                       # 60 s again: the window stays open
    def close(self) -> None: ...
    @property
    def available(self) -> bool: ...                          # False after WorkerUnavailable, or "off"
    @property
    def pid(self) -> int | None: ...
```

Messages, as tuples:

| To the worker | To the window |
| --- | --- |
| `("run", job, request)`, `("cancel", job)`, `("opened", job)`, `("stop",)` | `("ready",)`, `("stage", job, text)`, `("progress", job, done, total)`, `("picture", job, frame, scene_id, scene or None)`, `("done", job, result)`, `("failed", job, error)`, `("cancelled", job)`, `("unknown-scene", job)` |

- [ ] **Step 1: Write the failing tests.** They use small jobs through `entry` functions of the test module, and the synthetic scene for the real ones.

```python
def test_worker_and_window_results_are_equal(): ...       # preview pictures, final frame, detail, grids
def test_one_scene_object_per_preview(): ...              # all pictures: the same gpu_scene object
def test_progress_and_stage_arrive(): ...                 # at most one progress message per 50 ms
def test_cancel_ends_only_that_job(): ...                 # the parallel grid job finishes
def test_grids_do_not_wait_for_native_detail(): ...
def test_a_known_scene_is_not_sent_again(): ...
def test_a_new_worker_gets_the_scene(): ...               # after "unknown-scene"
def test_errors_keep_type_text_and_requirement(): ...
def test_an_error_that_cannot_be_sent_keeps_its_text(): ...   # OSError or ValueError
def test_a_killed_worker_is_replaced_once(): ...          # the job finishes in the new worker
def test_two_jobs_that_lose_one_worker_count_once(): ...  # one new worker, both jobs finish
def test_a_second_death_makes_it_unavailable(): ...       # WorkerUnavailable, available is False
def test_a_worker_that_cannot_start(): ...
def test_a_stuck_job_is_ended(monkeypatch): ...           # limit set to 0.5 s; the next job runs
def test_close_leaves_no_process_and_no_partial(): ...
def test_partials_of_other_processes_stay(): ...
def test_the_worker_ends_when_the_window_dies(): ...      # a spawned parent that calls os._exit
def test_the_worker_does_not_import_the_ui(): ...         # no astromosaic.ui, no PySide6 in it
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3: Worker.** The main thread reads messages; each job has a thread and a `threading.Event`. A thread sends under one lock. A picture with a new scene gets a `uuid4` scene id, is sent `without_pixels`, and the job waits for `opened` or its cancellation. The worker keeps only the last scene, without pixels. On `stop` or a closed connection it cancels all jobs, waits up to 10 s, removes its own partials and leaves with `os._exit`. The environment is inherited, so settings need no message.
- [ ] **Step 4: Client.** One reader thread passes messages to a queue per job; `run` works on its queue in the calling thread and looks at `context.is_cancelled` every 50 ms. A lock guards sending, because several job threads use the same connection. It rebuilds the scene with `open_scene`, answers `opened`, and attaches that object to later pictures and the result. An `open_scene` that fails counts as a failed job, which is run again once with the same worker. A death during a job starts a new worker and runs the job again once. Deaths are counted per worker, not per job. Ending a worker after an unanswered cancellation is not counted. After ending a worker, `remove_partials` runs on the decode cache and the step store. The decode cache, its `evict`, the RAW entries and the step store take their temporary names from `partial_path`. The process is created with `daemon=True` in a spawn context.
- [ ] **Step 5:** Run the tests three times in a row. Expected: PASS each time, and no `python.exe` left from them. `conftest.py` sets `ASTROMOSAIC_PREVIEW_WORKER=off` for the session, and this file turns it on. Commit `Add a process for preview work`.

### Task 9: The window uses the worker *(agy)*

**Files:** Modify `ui/mosaic_job.py`, `ui/project_window.py`. Test `tests/integration/test_preview_worker_window.py`.

**Interfaces, consumes:** Task 8. The three jobs gain the keyword `client: PreviewClient | None = None`. `perform` calls `client.run` when the client is available. On `WorkerUnavailable` it calls `run_request`.

- [ ] **Step 1: Write the failing tests.**

```python
def test_the_worker_starts_after_the_window_is_shown(): ...   # not in __init__
def test_preview_detail_and_grids_run_in_the_worker(): ...
def test_a_new_preview_cancels_detail_and_grids(): ...
def test_an_unavailable_worker_falls_back(): ...
    # result as before; status: "The preview process stopped. Previews run in the window."
def test_off_starts_no_process(monkeypatch): ...
def test_closing_during_a_preview_leaves_no_process(): ...
def test_declining_to_close_keeps_the_worker_usable(): ...
def test_one_texture_load_per_preview(): ...                  # native OpenGL, skipped without it
def test_calibration_request_still_opens(): ...               # requirement reaches the window
```

- [ ] **Step 2:** Run them. Expected: FAIL.
- [ ] **Step 3:** Implement. Start the client from the first `showEvent` through `QTimer.singleShot(0, ...)`. `closeEvent` calls `begin_close()` before it cancels jobs, `close()` when it accepts, and `cancel_close()` when the user keeps the window open. `_launch_job` cancels a running grid job without waiting for it. The fallback message appears once per session.
- [ ] **Step 4:** Run them with the desktop tests of Task 6. Expected: PASS.
- [ ] **Step 5 (lead):** Run the scenario four times: GPU and `--cpu`, each with the worker on and off, two at a time. Expected: exit code 0, and equal final pictures for on and off. Commit `Prepare previews in their own process`.

### Task 10: Acceptance, records and beta *(lead)*

**Files:** Create `docs/adr/0048-saved-steps-and-preview-worker.md`. Modify `docs/guide.md`, `docs/core_base_update.md`, `astro_mosaic_python_first_architecture_en.md`, `packaging/check-windows-cli.py`, `pyproject.toml`, the records.

- [ ] **Step 1:** Run the full test suite split into parallel parts, `ruff check`, `ruff format --check` and `mypy`. Expected: no failure.
- [ ] **Step 2:** Run `--acceptance` on `panaroma1` and compare every row of spec Section 7. Set the memory limit from the baseline of Task 1 before looking at the new value. Export one *Sky + Ground* composition with the store and worker on and off. Expected: equal files.
- [ ] **Step 3:** Write the ADR, the acceleration stages in the main plan, and in the guide: the titles, the store folder with its two settings, and what happens when the process stops. Update Q-081, Q-082 and `progression.md`. Commit.
- [ ] **Step 4:** Build the next beta with the `windows-beta-handoff` skill. Run the scenario steps by hand in the EXE on `s4_sg`, end the preview process once in Task Manager, and check that no process is left after closing.
- [ ] **Step 5:** Give the owner the beta and the table of measured values. Ask before merging into `main` or pushing.
