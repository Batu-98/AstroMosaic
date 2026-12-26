# Saved Steps and Preview Worker (Acceleration Stage 1)

- **Date:** 2026-12-25
- **Status:** Approved by the owner on 2026-12-26. Corrected while planning ([decisions](../plans/2026-12-26-saved-steps-and-preview-worker.md#decisions-made-while-planning)). No product code is written.
- **Topic:** [Q-082](../../../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export), approach B of the [infrastructure report](../../acceleration-infrastructure-report.md).

## 1. Intent

The owner reported a very slow preview and chose a larger infrastructure update over single fixes. This stage removes the longest wait: after the sky is turned, the view is blank for 33–35 s. It also stops preview work from slowing the window. Everything in this stage runs on the CPU, so a PC without a supported GPU gains as well.

**The user will notice**
- The picture stays on screen after the sky or ground is dragged. It is already in the right place, because the drag drew it there.
- Changing the projection, a mask or a setting keeps the old picture, marked as such, until the first new one is ready.
- A running preview no longer slows panning and zooming. Close views stay as slow as they are on their own until stage 2.
- Reopening a project does not repeat the mask work.

## 2. Findings

### 2.1 Where the time goes

`panaroma1`, *Composition*, CAR, sky turned and released. Two instrumented runs on 2026-12-25, before any change:

| Step | Time | Depends on the view? |
| --- | --- | --- |
| Gap fits | 1.9 s | No |
| Mask correction, one panel after another | 23.5 s | No |
| Open decoded panels, fit the frame | about 2.5 s | Partly |
| Ground tone fit | about 3.6 s | Yes, it samples on the output grid |
| First coarse picture | about 0.6 s | Yes |
| GPU scene (position grids) | about 4.5 s | Yes |
| Two finer CPU pictures | about 6.5 s | Yes |
| **Total** | **43–46 s** | |

### 2.2 What the code does today

- **Every preview job starts from nothing** and drops everything at its end (`_prepare_mosaic` in `pipeline/mosaic.py`, `_layer_sets` in `storage/project.py`).
- **The native detail of a close view is such a job too.** It repeats the mask correction before it draws a small window. An export repeats it as well.
- **The view is cleared on purpose** at every start (`_clear_preview_view` in `ui/project_window.py`). The viewer could already keep a finished drag in place: the comment of `set_analytic_view` in `ui/preview_gl.py` describes exactly that.
- **Jobs are threads of the window's process** (`BackgroundJob` in `ui/mosaic_job.py`). Camera and mask calculations hold Python's global lock, so the window waits for them.
- **A separate process already works in the packaged EXE.** The Command Panel runs the CLI in one, with progress and cancellation (`cli/worker.py`, `ui/command_panel.py`).
- **The decode cache deletes foreign folders first.** When it exceeds its limit, `trim` removes the stored tonal solutions in its `tonal` folder before any image entry. New results must not be stored there.

## 3. Scope

**Goals**
1. A result that does not depend on the view is computed once and reused, also after a restart.
2. A visible picture is not replaced by a blank view during a rebuild of the same project and layer.
3. Preview work runs outside the window's process.
4. Pictures and exports stay bit-identical to today's, except for the ground tone (owner decision of 2026-12-26, Section 6).

**Not in this stage**
- Pan, zoom and stretch inside the viewer, the native detail patch, and an instant picture after a projection change: stage 2.
- Align and automatic mask creation: stage 3.
- GPU compute and moving export to a process: stage 4. Exports already gain from the saved steps.
- Any change of the project file.

**Must not happen**
- An outdated result shown or exported as current.
- An export, crop or grid action that uses the kept old picture.
- A program that stops working because the worker or the store fails.

## 4. Approaches

| | A. Threads only | B. One preview worker (chosen) | C. Process pool per panel |
| --- | --- | --- | --- |
| Idea | Save results, keep jobs in the window's process | Save results, run all preview jobs in one lasting process with threads inside | Save results, send each panel to one of several processes |
| Window stays smooth | No, the lock is still shared | Yes | Partly, the drawing steps stay in the window |
| Speed of the first mask pass | Threads | Threads | Best for pure Python steps |
| Memory | Lowest | One extra process | One extra process per worker |
| Work and risk | Small | Medium | High: sharing images and budgets between many processes |

**Choice: B** (lead's call, open to change). It gives the smooth window that A cannot, and it needs one budget and one connection, which C does not. If threads turn out too slow for the first mask pass, a pool can be added inside the worker later.

## 5. Design

```text
Window process                          Preview worker process
--------------                          ----------------------
Viewer (keeps the last picture)         preview / native detail / detail grids
PreviewJob thread  -- request -->       pipeline as today, threads per panel
                   <-- pictures --        |            |
                   <-- progress --        v            v
                                       Step store   Decode cache
Export, CLI ------------------------->  (disk)        (disk)
```

### 5.1 Step store

New module `pipeline/step_store.py`. It replaces the in-memory `panel_memo.py` of the parked branch.

- **Location:** a folder `steps` beside the decode cache folder, not inside it. It follows the decode cache when `ASTROMOSAIC_DECODE_CACHE` names another folder. `ASTROMOSAIC_STEP_STORE` selects its own folder or `off`. Turning the decode cache off does not turn the store off. Tests use a folder of their own.
- **Contents**

| Step | Result | Inputs in the key |
| --- | --- | --- |
| `cell-mask` | Corrected mask cells | Pixels, mask, whether the user made the mask |
| `gap-model` | Fitted surface, or "no model" | Pixels, mask, gap width |
| `edge-strips` | Panel brightness variance and median | Pixels |
| `tonal` | Existing tonal solutions, moved from the decode cache | As today |

- **"Pixels"** means the source path, size, modification time and dimensions, the RC Astro entry, the white balance, and the ICC handling.
- **Key:** a hash of the step name, the step's version number, the application version and all inputs. A new application version therefore computes everything once more. This costs one slower first preview and rules out results of older releases. During development the application version stays the same, so a step's version number must be raised whenever its code changes.
- **Files:** one `.npz` per result, without pickled objects, written to a temporary name and then renamed. An unreadable file counts as missing and is computed again.
- **Memory:** the most recent results also stay in memory.
- **Size limit:** 1 GiB, oldest use first. One result takes at most a few hundred kilobytes.
- **Failure:** if the folder cannot be read or written, the step is computed and the job goes on.
- **Stored cancellations:** none. A cancelled or failed step stores nothing.
- **Users:** preview, native detail, export and the CLI use the same store through the pipeline.

The step functions stay as they are. Only their callers ask the store first.

### 5.2 First computation in parallel

`_open_sky_mosaic` corrects the masks in its panel loop. The correction moves into a step before the loop and runs for several panels at a time, like the gap fits do today. The correction reads one row of mask cells at a time, so the memory budget only limits the number of threads.

The refiner scope (`shared_refiners`) lives in a context variable that new threads do not see. Each task needs its own copy of the context, and the scope's two dictionaries must be safe for several threads.

### 5.3 Preview worker

New modules `pipeline/preview_worker.py` (worker side, without Qt) and `ui/preview_client.py` (window side).

- **Jobs:** `PreviewJob`, `PreviewDetailJob` and `SceneDetailJob`. Their `perform` sends a request and waits for messages. Signals, cancellation, revision checks and the rest of the window stay unchanged.
- **Start:** a spawned process, started in the background once the window is shown. It lives until the window closes.
- **Order of jobs:** as today, detail grids and the native detail can run at the same time, in two threads of the worker, and the short grid job does not wait for the native detail. A new preview cancels both. Today it cancels only the native detail; a grid job of the old scene has no use.
- **Messages to the worker:** job id, job type, project and plain view settings. The worker never imports the user interface. The window's process settings that affect results or limits are sent at the start.
- **Messages to the window:** stage, progress, pictures, result, or error. An error keeps its type, text and calibration requirement, so the window reacts as today.
- **Images:** preview pictures are small and are sent directly. The panel images of a GPU scene are not sent. The worker sends the cache entry and level, and the job thread opens the same files. Position grids are sent directly.
- **One scene object:** a preview sends up to three pictures with the same scene, and the viewer recognizes it by identity. The scene is therefore sent once with an id. The window builds one object and attaches it to every later picture and to returned detail grids. Otherwise each picture would load all textures again and stop a drag.
- **Scene memory:** the worker keeps the positions and grids of the last scene, not its pixels, so a detail request only names it. If the names do not match, the worker answers "unknown scene" and the window sends the parts needed to build it.
- **Cancellation:** a message per job. Some steps cannot be interrupted, such as developing one RAW file. The next job waits for them, as today. Only if the worker does not answer for 60 s does the window end it and start a new one.
- **Priority:** below normal, so that the window stays responsive on small CPUs.
- **Partial files:** partial cache folders carry the id of the process that writes them. After ending a worker, the window deletes only the partial folders of that worker.
- **Closing:** the window asks the worker to stop, waits up to 2 s, then ends it and removes its partial folders. The worker also ends by itself when the connection closes, for example after a crash of the window.
- **Fallback:** if the worker cannot start or dies during a job, the job runs again once in a new worker. If that fails too, it runs in the window's process as today, and the session stays that way. The status line says so. `ASTROMOSAIC_PREVIEW_WORKER=off` forces this path for tests.

### 5.4 The picture stays

When a preview starts, the viewer keeps its picture if the project and the shown layer are the same. The kept picture is for looking only: `PreviewState` is cleared as today, so export, crop, *Use Preview Grid* and the overlap view stay off until the new preview is ready. Outlines, the crop frame and the native detail patch are removed, and no new detail is requested.

| | After a sky or ground drag | After another change (projection, mask, settings, panels, Align) |
| --- | --- | --- |
| Kept picture | Right, the drag drew it | Old |
| Title | *Updating* | *Updating, previous settings shown* |
| Zoom and pan | Work, and are kept | Work. The new picture is fitted if its size differs, as today |
| Another sky or ground drag | Allowed. It cancels the running preview, as today | Blocked until the new scene is shown, so that no position from old settings is saved |
| First new picture | The one with the new scene. Coarse pictures without a scene are skipped, because they look worse | The first coarse one, because a coarse correct picture is better than an old one |

- **CPU viewport:** the first coarse picture always replaces the kept one. Without a GPU scene the sky cannot be dragged live, as today.
- **Still cleared:** another project opens, the user switches the layer, or no panel is left.
- **Error, cancellation or no new preview:** the kept picture has the title *Outdated*. After an error, the status line gives the reason. As today, *Composition* does not start a preview by itself after every change.
- **GPU failure:** the viewer shows the last CPU picture of the same preview. Every frame carries one. It counts as old if it shows another position or layer view.

### 5.5 Counters

Each preview result carries counts per step: computed, read from memory, read from disk. The tests use these counts. Export results and the CLI output do not contain them.

## 6. What stays the same

- The pictures and exports, bit for bit, apart from the ground tone.
- The order of pictures for a first preview.
- Project files, the CLI commands and their JSON output.

**Changed on 2026-12-26, ground tone.** The first design kept the ground tone fit in the user's view. The owner decided that where the user looks must not change the data. The fit now uses its own grid, which follows from the ground panels alone, and is a saved step. The ground brightness of existing *Sky + Ground* projects changes slightly once ([ADR-0048](../../adr/0048-saved-steps-and-preview-worker.md)).

## 7. Acceptance

Measured on the owner's PC with `panaroma1` in level 3 of the [test plan](../../acceleration-infrastructure-report.md#test-plan):

| Check | Today | Required |
| --- | --- | --- |
| View blank after turning the sky | 33–35 s | Never |
| Complete after turning the sky | 43–46 s | 20 s or less, tightened after step 2 |
| Masks and gap fits computed after turning the sky or changing the projection | All | 0 |
| Masks computed after one mask changed | All | 1 panel |
| Masks computed after closing and reopening the project | All | 0 |
| First mask pass, empty store | 23.5 s | 10 s or less |
| Pan at fit during a rebuild, P95 | Recorded in step 1 | 33 ms or less |
| Texture loads per preview | One per scene | One per scene |

**Changed target:** the report first proposed 10 s for a complete preview. The two runs leave about 18 and 21 s after the saved steps, and nothing in this stage shortens the rest directly. The user sees the right picture during that time. Going lower needs stage 2 or a view-independent ground tone.

**Also required**
- With the store and the worker on and off, previews and one *Sky + Ground* export are bit-identical.
- Closing the window, cancelling and killing the worker leave no process and no partial file behind.
- The packaged EXE passes the same scenario.
- Step 1 records today's peak memory for the same scenario. The limit for both processes together is set from it before step 5.

## 8. Tests

**Quick (every change)**
- Store: each input of a key is changed once and must lead to a new computation. A damaged file, a full or read-only folder, a cancelled step and two writers at once are covered.
- Parallel masks equal the sequential ones, also with a small budget.
- Every type that crosses the connection survives the trip unchanged, in particular position grids, pictures, outlines and reports. Only the project and the camera and output geometry were tried so far.
- Worker with a small job: progress, cancellation, error with its type, process killed in the middle, start impossible, stuck job.
- Viewer: both columns of the table in Section 5.4, including blocked drags, removed detail and one texture load per scene.

**Scenario (every finished step)**
- `tools/preview_scenario.py` drives the real window on a copy of `s4_sg` (`pano16-denoise`, five panels). It starts from `output/q081/serve.py`.
- This stage checks opening, turning the sky, ZEA to CAR, one mask change, a forced GPU failure and a killed worker, each with GPU and with CPU only. The counts for pan and stretch follow in stage 2.
- It is written first and has to fail on the current version.

**Acceptance (once, at the end)**
- `panaroma1` with Section 7, the full test suite, and the package.

## 9. Effect on other work

- **Stage 2** draws from the same scenes and gets the worker as its supplier of screen tiles.
- **Stage 3** can store star lists as another step.
- **Finished panorama (R11) and stacking (Q-080)** add more panels and gain from saved steps per panel.
- **Parked branch `q-081-preview-speed`:** the caller changes of `e2aed39` are reused with the new store. The uncommitted window edit is a reference for Section 5.4 and is rewritten. The uncommitted viewer edit belongs to stage 2. Implementation starts on a new branch from `main`.
- **Records:** an ADR for the step store and the worker process, the main plan, and the desktop guide.

**Possible improvements, not included:** prepare masks in the background right after Align or a mask change; show which steps were reused.

## 10. Risks

| Risk | Response |
| --- | --- |
| A key misses an input, so an old result is shown | One test per input, the application version in every key, and the bit-identical comparison |
| A file changes without a new size or time | Same limit as the decode cache today |
| The worker start delays the first preview | It starts right after the window appears; the fallback stays available |
| Opening the project takes 86–143 s today, and the masks explain only about 24 s of it | Step 1 records the other parts. This stage makes no promise for them |
| Cache files stay open in two processes, so trimming cannot delete them | Trimming already skips open entries and tries again later |
| Threads do not speed up the first mask pass enough | Measured in step 3, before the worker is built. Then decide on a process pool |

## 11. Delivery steps

1. Scenario tool and counters. Record the failing baseline.
2. Step store with the four steps. Compare exports.
3. Parallel first mask pass. Measure it.
4. Kept picture.
5. Preview worker with its fallback.
6. Acceptance, ADR, guide, and a beta for the owner.

Steps 2 and 4 already remove most of the wait. The work can pause after step 4 with a usable result.

## 12. Left to the implementation

The message format, the thread count of the mask pass, the exact label placement, and the names of internal functions.
