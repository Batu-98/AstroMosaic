# Acceleration Infrastructure Report

- **Date:** 2026-12-25
- **Status:** The owner chose approach B on 2026-12-25. Stages 1 to 3 are implemented and merged into the local `main`. The owner closed stage 4 without GPU compute on 2026-12-26 ([ADR-0050](adr/0050-no-gpu-compute-for-export.md)) and asked on the same day to complete stages 2 and 4 after all. Both are done and merged into the local `main` (`a76c39f`); the GPU export is off by default ([ADR-0051](adr/0051-optional-gpu-export.md), [results](#completion-of-stages-2-and-4-2026-12-26)). Section 7 keeps the limits and the test plan as they were proposed. [Results](#results-of-stages-2-to-4-2026-12-26)
- **Scope (owner, 2026-12-25):** Preview, Align and export.
- **Topic:** [Q-082](../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export). It follows from the slow preview in [Q-081](../questions_open_topics.md#q-081---zooming-and-panning-the-preview-is-slow).

## 1. Summary

- The longest wait in the preview is repeated CPU work, not a slow GPU. Turning the sky recomputes results that did not change.
- **Chosen: approach B.** First stop the repeated work and keep heavy jobs away from the window. Then renew the viewer and speed up Align. Add GPU compute last, and only where a measurement shows a gain.
- **The program must run without interruption on a PC that does not support the acceleration.** Every approach has to meet this requirement ([Section 2](#2-requirement-uninterrupted-operation-on-the-cpu)).
- The benefit of GPU compute for Align and export is not proven. Stage 4 therefore starts with a trial that may end in "no".
- OpenCL and `wgpu` are both possible. The trial decides between them ([Section 6](#6-opencl-and-wgpu)).

## 2. Requirement: uninterrupted operation on the CPU

The owner set this requirement on 2026-12-25: on a PC that does not support the acceleration system, the program keeps working on the CPU without interruption.

### 2.1 Rules

1. **Same features.** Every feature works on the CPU: preview, Align, masks, export and the CLI. Only the speed differs.
2. **Safe start.** A missing GPU, a missing or old driver, or a missing or broken compute library never stops the program from starting. The library is loaded only when first needed.
3. **Automatic choice.** The program tests the GPU with a small known calculation and compares the result with the CPU. If the test fails, it uses the CPU. The user does nothing.
4. **Failure during a job.** If the GPU is lost, runs out of memory or reports an error, the job continues on the CPU. The user sees a short note in the status line, not an error dialog.
5. **No damaged output.** A failed GPU job never leaves an incomplete export that looks finished.
6. **No false GPU.** Software renderers and CPU devices that present themselves as a GPU are refused, because the program's own CPU path is the intended one.
7. **User control.** The existing **GPU Acceleration** setting and `--cpu-preview` stay. The CLI gets an equivalent option.
8. **CPU users gain too.** Stages 1 and 3 must make the program faster on a PC without a GPU.

### 2.2 Today

| Situation | Today |
| --- | --- |
| Export, Align, masks | CPU only, so no GPU is needed |
| No OpenGL context, or the setting is off | The viewport uses the CPU preview |
| Shader, texture or drawing failure in the viewer | The viewer switches to the CPU preview and logs the reason |
| GPU failure while a layer view needs the GPU scene | The CPU preview is computed again, so the user waits |
| Software OpenGL renderer | Refused by name. Never checked with a real one ([ADR-0039](adr/0039-gpu-mosaic-viewer.md)) |

The base is sound. Two gaps remain: the wait after a failure, and the missing check on a PC without a usable GPU.

### 2.3 How it is checked

- The test suite runs with acceleration off and gives the same results.
- Tests force each failure: library missing, no device, wrong test result, out of memory, and device lost in the middle of a preview and an export.
- One package check runs on a real PC or virtual machine without a usable GPU: open a project, turn the view, Align and export.

## 3. What is slow

### 3.1 Preview, measured on 2026-12-25

Conditions: `panaroma1` (23 RAW panels, *Sky + Ground*, *Composition* view), RTX 4070, i5-14600K, canvas of 1513 × 721 pixels, source build before any Q-081 change.

| Action | Result | Main cause |
| --- | --- | --- |
| Release the sky after turning it, CAR | View blank for 33–35 s, complete after 43–46 s | The whole preview is rebuilt |
| Switch from ZEA to CAR | 42 s | Same |
| Open the project until the preview is ready | 86–143 s | Same work plus decoding |
| Pan and zoom, ZEA | About 20–50 ms of CPU work per frame at close zoom | Panel positions are recalculated on the CPU for every frame |
| Pan and zoom, CAR | P50/P95: 12/15 ms for a fitted pan, 25/43 ms for zooming in | Same |
| Pan at 1:1, CAR | 40/89 ms with the CPU detail job, 17/17 ms without it | Python work competes with the window |
| Zoom to 4.6×, CAR | Up to 55 ms | The cost of the blend edge grows with the square of its radius |

The target is a P95 of 33 ms or less.

**Inside the 43–46 s rebuild:** about 24 s goes to the edge correction of the panel masks, one panel after another, and about 2 s to the gap fit. Neither depends on the projection or the view direction. The remaining 17–20 s is opening, decoding and drawing tiles. Saving the masks alone is therefore not enough: the old view must also stay visible until the new one is ready.

### 3.2 Align and export, from older records

These runs are older and used other inputs. They do not describe today's RAW *Sky + Ground* project.

| Job | Recorded | Conditions |
| --- | --- | --- |
| Align, 23 panels | 4 min 6 s | Early R3 build, linear TIFF, a slowdown of the PC was noted. Detection and linking dominated |
| Align, 12 panels | 1 min 57 s | Linear TIFF, target 3 min |
| Export, 12 panels, 14,276 × 12,647 | 27.6 s | Linear TIFF, target 3 min |
| Export, 23 panels, 2,625 × 2,630 | 33 s | Decoded images already in the cache. The first run took 4 min because it built the cache |

Star detection (SEP) holds Python's global lock, so threads do not make it faster. Separate processes can.

### 3.3 Not known

- Where the time goes in Align and export of a current RAW *Sky + Ground* project.
- Why one ZEA run showed 221/343 ms frames at zoom 0.12.
- The *Sky* view on its own, and frame times on a 2560 × 1440 screen.
- The effect of the parked Q-081 changes ([Section 9](#9-parked-q-081-work)).

## 4. Which work suits a GPU

| Work | GPU fit | Reason |
| --- | --- | --- |
| Drawing, panning, tone | High | Already on the GPU. It needs a better design, not a new library |
| Mask edge filters | Possible | Many equal pixel operations. Saving the result may remove most of the need |
| Lens mapping and sampling for export | Possible | Equal work per pixel, but the data must travel to the GPU and back |
| Blending for export | Possible | Pays off only if sampling runs on the GPU too |
| Photo decoding, file reading and writing | Low | Limited by the decoder and the disk |
| Star detection (SEP) | Low | Would need a new algorithm. Processes are the simpler step |
| Star matching and the final fit | Low | Small data, many decisions |

**A warning from this project:** the earlier GPU sampler took 43.7 ms per tile, while the CPU with `cv2.remap` took 12.3 ms ([ADR-0038](adr/0038-retire-gpu-preview-compute-sampler.md)). It moved only one small step to the GPU and paid for the transfers. GPU compute helps only when several steps in a row stay on the GPU.

## 5. Approaches

### A. Engine only

- Save the result of each step and rerun only the steps whose input changed.
- Run heavy Python work in separate processes, so it no longer slows the window.
- Move small slow loops to Numba or Rust where a measurement supports it.
- Keep OpenGL and renew the viewer.

**For:** lowest risk, one calculation path, and every PC gains. **Against:** pixel-heavy work stays limited by the CPU.

### B. Engine first, then GPU compute (chosen)

- Everything in A.
- Then a GPU trial for mask filters, mapping, sampling and blending. A step moves to the GPU only if it passes the gate in [Section 7](#stage-4--gpu-compute-and-export).
- The CPU path stays as the reference and the fallback.

**For:** the certain gains come first, and the GPU is used only where it helps. **Against:** two calculation paths to maintain and test.

### C. One new GPU platform

- Rewrite the viewer, the compute work and the export on `wgpu`.

**For:** one modern base for drawing and compute. **Against:** the largest work and the highest risk. It replaces a viewer that already passed acceptance, still needs the full CPU path of Section 2, and does not by itself stop the repeated work.

### Comparison

| | A | B | C |
| --- | --- | --- | --- |
| Removes the long wait after turning the sky | Yes | Yes | Only with the engine work of A |
| Smooth pan and zoom | Yes | Yes | Yes |
| Faster Align | Yes, with processes | Yes, with processes | Only with the engine work of A |
| Faster export | Limited | Possible, to be proven | Possible, to be proven |
| Gain on a PC without a GPU | Full | Stages 1 and 3 | Small |
| Work and risk | Medium | Medium, then optional | High |

## 6. OpenCL and wgpu

OpenCL can be used in two ways that differ a lot, so the table lists them separately.

| | OpenCL through OpenCV | OpenCL through PyOpenCL | `wgpu` |
| --- | --- | --- | --- |
| New dependency | None, OpenCV is installed | Yes, MIT, 0.7 MB wheel | Yes, BSD 2-Clause, 3.5 MB wheel |
| Python 3.13 on Windows | Yes | Yes, 2026.1.5 | Yes, 0.33.0 |
| Own GPU programs | No. The installed Python module has no class for them | Yes, in OpenCL C | Yes, in WGSL |
| Useful for | Built-in filters and `remap` | Any calculation | Any calculation, and drawing |
| Drawing in the window | No | No | Yes, with PySide6 |
| Works through | The OpenCL driver | The OpenCL driver | Vulkan or Direct3D 12 |
| 64-bit floats | Depends on the operation and device | Optional, depends on the GPU | No |
| Sharing images with the OpenGL viewer | Not checked | Only if built with OpenGL support. Not checked for the ready-made Windows wheel | No route found. Assume a copy through main memory |
| API stability | Stable | Mature | Changes with each release, so the version must be pinned |
| CPU fallback | OpenCV switches to its own CPU code | Ours to write | Ours to write |

### 6.1 OpenCL

**Advantages**
- The first trial needs no new dependency. The installed OpenCV already reports the RTX 4070 as an OpenCL 3.0 device.
- The standard is mature and made for calculation.
- 64-bit floats are available on GPUs that support them, including the RTX 4070.

**Disadvantages**
- It depends on the OpenCL driver from the GPU vendor. Quality and features differ between vendors.
- It cannot draw, so OpenGL stays beside it.
- 64-bit floats are not guaranteed, for example on some Intel GPUs.
- OpenCV can switch to its CPU code silently. This is safe, but a speed test must confirm that the GPU was used.

### 6.2 wgpu

**Advantages**
- It uses Vulkan or Direct3D 12, which Windows graphics drivers normally provide.
- One library covers calculation and drawing, so the viewer could move to it later.
- It ships with its native library and a PyInstaller hook, which helps the Windows package.

**Disadvantages**
- The Python API changes with each release.
- It has no 64-bit floats.
- Without a GPU, Windows can offer a software Direct3D 12 device. The program must recognize and refuse it.
- While the viewer stays on OpenGL, results have to be copied between the two.

### 6.3 Points for both

- **Precision.** Positions stay in 64-bit on the CPU. The GPU receives the position grids that the viewer already uses, and works on 32-bit pixels.
- **Long GPU jobs.** Windows resets a GPU that does not respond for a few seconds. Work must be split into short steps.
- **Other options.** CUDA works only on NVIDIA cards. Qt's own layer (QRhi) has limited compatibility guarantees. Neither is recommended.

### 6.4 Assessment

- **If the gate passes for filters or `remap` only:** use OpenCV with OpenCL. It is the smallest step.
- **If own GPU programs are needed:** compare PyOpenCL and `wgpu` on the same task. `wgpu` has the advantage if the viewer may move to a new base later. PyOpenCL has the advantage if the GPU is used only for calculation.
- **Decide after the trial,** not now. Stages 1–3 do not depend on this choice.

## 7. Stages of approach B

Each stage gets its own design, acceptance and release. Stage numbers for the main plan are assigned after approval.

### Stage 1 — Saved results and separate processes

- **Scope**
  - Record what each step depends on: source, white balance, mask, enhancement, lens, projection, view.
  - Reuse the masks and gap fits when only the projection or view changes. Keep them on disk, so reopening a project gains as well.
  - Compute the masks of several panels at the same time on the first run.
  - Keep the old view on screen until the new one is ready, then refine it step by step.
  - Move heavy Python work to separate processes with one shared limit for CPU and memory.
- **Design:** [saved steps and preview worker](superpowers/specs/2026-12-25-saved-steps-and-preview-worker-design.md), approved on 2026-12-26, with its [implementation plan](superpowers/plans/2026-12-26-saved-steps-and-preview-worker.md). It moves preview work to a separate process. Align and export follow in stages 3 and 4.
- **Acceptance** (proposed)
  - After turning the sky on `panaroma1`, the view is never blank and stays where the drag put it. It is complete within 20 s. The first proposal of 10 s had no support in the measured steps ([design](superpowers/specs/2026-12-25-saved-steps-and-preview-worker-design.md#7-acceptance)).
  - Saved and freshly computed results are identical.
  - A changed input never shows an old result.
  - Cancelling or closing leaves no process or temporary file behind.
- **Costs to plan for:** starting processes on Windows, shared memory for images, and the packaged EXE. The Command Panel already runs such a process in the package.

### Stage 2 — Viewer

- **Scope**
  - Take over from the preview proposal: cached screen tiles, a separate fast tone step, a two-pass blend edge, one image path instead of a CPU patch on top, and no recalculation of panel positions while panning.
  - Its speed figures are proposals, not measurements. It does not cover the rebuild after turning the sky, which belongs to stage 1.
  - On a PC without a supported GPU, the CPU prepares the same kind of screen tiles and keeps them in memory. Pan and stretch reuse them; new areas and sharp zoom levels arrive later than with a GPU.
- **Acceptance** (proposed)
  - Pan and zoom stay at a P95 of 33 ms or less on `panaroma1` in the *Sky* and *Composition* views, up to 1:1 and beyond, in ZEA and CAR.
  - The existing comparison tests between GPU and CPU pass.
  - The CPU viewport stays usable, and a GPU failure keeps the last image visible while the CPU preview is computed.

### Stage 3 — Align

- **Scope:** Measure a current RAW project first. Then run star detection per panel in separate processes, and save the star lists so that a second Align reuses them.
- **Acceptance** (proposed): the existing targets of 3 min for 12 panels, a target for 23 panels set after the measurement, and the same placements as before.

### Stage 4 — GPU compute and export

- **Scope:** Measure a current RAW *Sky + Ground* export first. Then try the slowest suitable chain of steps on the GPU, as in Section 6.4.
- **Gate:** GPU compute is added only if all of these hold. Otherwise the stage closes with the result recorded.
  - The whole job, transfers included, is at least 1.5 times faster on the owner's PC than the CPU version after stages 1–3.
  - The result stays within the agreed tolerance of the CPU result.
  - All rules of Section 2 pass.
- **Acceptance:** the gate, plus a check on at least one AMD or Intel GPU before support is stated ([R10](core_base_update.md#r10--gpu-viewer-on-other-graphics-cards)).

### Results of stages 2 to 4 (2026-12-26)

The owner asked on 2026-12-26 to complete the remaining stages without further questions. All times come from the owner's PC. Runs beside heavy work of other programs are marked.

| Measured | Before | Now |
| --- | --- | --- |
| **Stage 2.** Overview without a GPU, `s4_sg` (5 panels), panels read before | 186 s | 2.9 s; 0.9 s with saved steps |
| The same with empty caches | Not measured | 33.6 s |
| Overview without a GPU, `panaroma1` (23 RAW), panels developed | About 257 s | 13.8 s |
| Pan and zoom with a GPU, `panaroma1`, 2593 x 1133, slowest P95 | 47.9 ms (ZEA) | 23.1 ms in ZEA, 25.8 ms in CAR; all 32 movements within 33 ms |
| After a lost GPU, `panaroma1`, first picture | 83 s | 2.6 s |
| **Stage 3.** Align of `panaroma1`, sky and ground, without the star catalog | 183 s and 207 s, both beside other work | 48.4 s |
| The same again | As the first time | 28.0 s |
| The same with the star catalog, whole command | 200 s | 70 s, again 50 s |
| Align of `s4_sg`, sky and ground | 38.9 s | 20.1 s, again 8.1 s |
| **Stage 4.** Export of `panaroma1`, 273 megapixels | 246 s | Unchanged; at best about 175 s with a GPU that costs nothing |

- **Stage 2** did not need the planned tile cache. Without a GPU the slow part was reading full-size panels for an overview. The CPU picture is now the same as the one beside the GPU scene, so it differs slightly from the former CPU picture.
- **Stage 3** met its target, set after the first measurement: 60 s the first time and 40 s again. The placements are identical to the old code on both sets. These times leave out the star catalog. With it, as in the desktop, Align takes 70 s instead of 200 s, and 50 s when it runs again; the catalog steps still use one process.
- **Stage 4** misses the gate of 1.5 before any GPU work is done ([ADR-0050](adr/0050-no-gpu-compute-for-export.md)). Reading takes more than half of the calculation time of an export: RAW conversion, mask refinement and gap fill. A faster export has to start there, on the CPU.

### Completion of stages 2 and 4 (2026-12-26)

The table above is the state before this work. Where the two differ, this section holds. RTX 4070 and i5-14600K, prepared caches.

| Measured on `panaroma1` | Before | Now |
| --- | --- | --- |
| Export, 273 megapixels, CPU | 246 s | 83 s |
| Export with the GPU, chosen in the settings | - | 35 s |
| Close view with a GPU | A CPU patch over the 2x level | Native pixels on the GPU, without a patch |
| Close view without a GPU, preparation of a request | 3.0 s | 0.55 s; the view keeps its tiles, a stretch does not read them again |
| Pan, zoom and stretch, slowest P95 of 126 cases on two sets | - | 30.9 ms, all within 33 ms |

- **Stage 2:** the statement that the tile cache was not needed was wrong for close views without a GPU. It exists now (`ui/detail_tiles.py`). The blend edge in two passes was already in the program.
- **Stage 4:** reading no longer dominates, because refined masks and gap fill are kept once per panel. The GPU then passes the gate with 2.3 times.
- **Corrected with it:** exports fitted the ground tone on single pixels and the preview on averaged ones, so the ground of an export could differ from its preview by up to about 15 % in red on `panaroma1`. Both now use the averaged pixels. Exports of *Sky + Ground* projects therefore change.

### Test plan

The owner asked on 2026-12-25 for a reliable test scenario that does not take long. The time limits below are goals. They are not measured yet.

**Principle: count the work, then measure the time.** Times change with the PC and its load. The number of repeated steps does not. The quick tests therefore check counts, for example "turning the sky computes 0 masks". Such a test gives the same answer on every PC.

| Level | When | Data | Checks | Goal |
| --- | --- | --- | --- | --- |
| 1. Quick | After every change | Small test images | Counts, and saved results equal to fresh ones | 30 s |
| 2. Scenario | After every finished step | A copy of `s4_sg`: the five real panels of `pano16-denoise`, aligned, *Sky + Ground* | The fixed scenario below, with GPU and with CPU only | 2 min |
| 3. Acceptance | Once per stage | `panaroma1`, 23 panels | Time limits of the stage, and the full test suite | 10 min |

The full suite ran in about 200 s in five parallel parts for the last beta, so it fits in level 3.

**Scenario of level 2.** One script drives the real window, always with the same steps and the same window size:

1. Open the project and wait for the preview.
2. Pan, zoom to 1:1 and back, and change the stretch.
3. Turn the sky and release it. Switch from ZEA to CAR.
4. Change one mask.
5. Force a GPU failure and continue.
6. Repeat steps 1–4 with acceleration off.

| Step | Must hold |
| --- | --- |
| Pan inside the prepared area | 0 panels drawn again |
| Stretch | 0 panels drawn again |
| Turn the sky, change the projection | 0 masks and 0 gap fits computed, and the view is never blank |
| Change one mask | Only the results that depend on this mask are computed again |
| GPU failure | The last image stays, and the CPU preview follows without user action |
| Every step | The picture equals a freshly computed one within the existing GPU and CPU tolerances |

**What makes it reliable**
- **The test has to fail first.** It runs once on the current version, where turning the sky must fail. Each check is also tried once with the saved results switched off.
- **Correct pictures count as much as speed.** A fast but outdated picture is a failure.
- **Time is a warning in level 2 and a limit only in level 3.** Level 3 repeats each movement and uses P50 and P95.
- **Fixed conditions.** The project copy, the settings and a prepared cache belong to the test. Opening with an empty cache is checked once, in level 3.
- **Every wait has a limit.** A hanging step ends the test with the name of the step.

**Limits.** Five TIFF panels do not show how the program behaves with 23 RAW panels, so level 3 stays necessary. The check on a PC without a usable GPU ([Section 2.3](#23-how-it-is-checked)) is separate and runs once per release.

### Effect on the project

- **Finished panorama as a reference (R11, Q-079)** and **stacking (Q-080)** add many more frames. They gain most from stages 1 and 3.
- **Project files** need no change in stages 1 and 2. Saved results are a cache that can be rebuilt.
- **Records to change after approval:** the main plan, and new decision records for the process split and for GPU compute if it is added.

### Possible improvements

- Show which step is running and what was reused, to make slow steps visible.
- Prepare masks in the background right after panels are added.
- Keep a small speed test on `panaroma1` that runs before each beta.

## 8. Risks

| Risk | Response |
| --- | --- |
| An old saved result is shown after a change | Each result carries all its inputs. Tests change every input once |
| Processes use too much memory | One shared limit, images in shared memory |
| A GPU driver crashes the program | Run GPU compute in a separate process, so a crash ends only that process and the job continues on the CPU |
| Exports differ between PCs | Owner decision 3 below |
| Two calculation paths drift apart | The same tests run on both |
| The work grows too large | Stages are separate. Each one is useful on its own |

## 9. Parked Q-081 work

The branch `q-081-preview-speed` holds first fixes from before this report. `main` is unchanged.

- **Committed (`e2aed39`):** masks and gap fits are kept in memory between renders. Targeted tests pass. The speed gain is not measured. It is an early form of stage 1, but its memory is not shared between processes or kept on disk.
- **Not committed:** stored panel positions and a two-pass blend edge in the viewer, and keeping the dragged view during the rebuild. These are not reviewed, and their tests have not been completed.

Decide what to keep when the design of stages 1 and 2 is written.

## 10. Owner decisions

1. **Approach:** Decided on 2026-12-25: B.
2. **Export on the GPU:** on 2026-11-29 the owner decided that export stays on the CPU. Stage 4 would change this. It can wait until the gate result.
3. **Equal exports:** exports are currently bit-identical in the project's acceptance checks. With a GPU, small differences between PCs are possible. Options for stage 4:
   - Accept a small tolerance.
   - Keep GPU export optional and off by default, with the CPU as the standard (recommended).

   In both cases, restart the export on the CPU if the GPU fails midway, so that one file never mixes both.

## 11. Sources

**Project:** [main plan](../astro_mosaic_python_first_architecture_en.md), [reorientation plan](core_base_update.md), [ADR-0038](adr/0038-retire-gpu-preview-compute-sampler.md), [ADR-0039](adr/0039-gpu-mosaic-viewer.md), [progress journal](../progression.md), preview proposal (author not recorded).

**External, read on 2026-12-25:**
- [`wgpu` package](https://pypi.org/project/wgpu/) and [installation notes](https://wgpu-py.readthedocs.io/en/stable/start.html)
- [PyOpenCL package](https://pypi.org/project/pyopencl/) and [OpenGL sharing](https://documen.tician.de/pyopencl/runtime_gl.html)
- [OpenCV and OpenCL](https://github.com/opencv/opencv/wiki/OpenCL-optimizations) (last edited in 2017)
- [WGSL number types](https://www.w3.org/TR/WGSL/)
- [Intel on 64-bit floats](https://community.intel.com/t5/GPU-Compute-Software/Double-precision-floating-point-on-Iris-Xe-MAX/m-p/1397771) (forum thread)
- [Qt QRhi](https://doc.qt.io/qtforpython-6/PySide6/QtGui/QRhi.html)

**Not verified:** OpenGL sharing in the PyOpenCL Windows wheel, behavior on AMD and Intel GPUs, either library inside the packaged EXE, and the rounding rules of 32-bit floats in WGSL.
