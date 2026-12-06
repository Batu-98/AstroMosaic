# SG S4 — Fine adjustment, with the layered GPU viewport first

Status: draft for owner approval (2026-12-06). Parent design: [Sky and ground workflow](2026-12-04-sky-ground-workflow-design.md) (Sections 8.4, 8.5, 9, S4). Open items carried in: [Q-060](../../../questions_open_topics.md#q-060---s3-open-items-composition).

## 1. Intent

The owner accepted the S3 composition of `pano16-denoise` but wants to nudge the ground layer by hand when the automatic placement `G` is a little off, and to match its brightness to the sky. Dragging must feel live, which the S3 build cannot give: the desktop preview composes on the CPU, the GPU viewport does not show layered scenes, and the composition export takes 7x to 58x the sky export time (Q-060).

S4 therefore has two stages. S4a makes the layered scene fast and live on the GPU. S4b adds the adjustment controls on top of it.

## 2. Goals, non-goals, anti-goals

- **Goals:** drag the ground layer in the viewport; type yaw, pitch, roll and EV; reset to automatic; undo; the same result from the CLI; composition export time within 2x of the sky export (Q-060 closure).
- **Non-goals:** the ground tonal solve, separate ground-only frames and the retirement of the 2D path (S5); automatic *Review* flagging of masks without a boundary (stays in Q-060 item 1); per-panel ground offsets.
- **Anti-goals:** a drag that re-runs any solve; an overlay or adjustment that reaches an export except through the saved offset; a changed Simple-mode export (must stay byte-identical apart from the version stamp).

## 3. Constraints

- Python with PySide6; the processing layer stays Qt-free; the CPU path stays available and is the reference. AGENTS.md sections 4 to 6 apply.
- `G` is derived at render time and not stored today. S4 stores only the user's offset relative to automatic (manifest version 18, because version 17 already stores the ground solution; older manifests open with zero offset and zero EV).
- Real observations only for acceptance numbers where Phase 6/7 rules apply; `pano16-denoise` is the master set, `pano16` and `panaroma1` the controls.
- Test windows open on the second monitor when available.

## 4. Approaches considered

1. **Chosen: GPU first, then controls (two stages).** Wire the layered scene into the viewport and fix the composition time in S4a, then build the drag, fields, CLI and EV in S4b with `G` and EV as shader uniforms. Trade-off: S4 grows, but the 33 ms drag target is reachable and Q-060 closes.
2. CPU preview first, controls second. Faster to a first adjustable build, but the CPU composition takes minutes on the real set, so a live drag is impossible and the work would be redone. Rejected.
3. Controls only, with a "Preview" button that re-renders on release. Smallest change, but the owner asked for live dragging in the viewport (parent design 8.4). Rejected.

The owner chose approach 1 on 2026-12-06.

## 5. S4a — Layered GPU viewport and composition speed

- **Scope:**
  1. Feed the layered scene (sky pass, ground pass, `α` blend, layer views Composite, Sky only, Ground only, Horizon check) to the interactive `GpuMosaicCompositor` in the desktop viewport. The CPU path remains the fallback and reference.
  2. Profile the composition on `pano16-denoise` and remove the dominant cost. Likely areas, to be measured first, not assumed: the horizon gap fill, the per-tile layer preparation, and repeated cache rebuilds. The CPU 2026-12-06 review pass already cut the fill compute 3x to 5x on synthetic panels.
  3. Make composition statistics read correctly in the GPU path as they now do in photo and preview modes.
  4. Give the `α` export a desktop checkbox and the CLI a flag for photo composition exports (Q-060 item 5), since both touch the export controls S4b extends.
- **Acceptance:**
  - On `pano16-denoise` the GPU viewport shows all four layer views and matches the CPU composition within the existing offscreen tolerance.
  - Composition export time is at most 2x the sky-only export time, warm cache, measured on the owner's machine class and recorded with the numbers.
  - Preview and export agree within 0.05 px in TAN, ZEA and CAR.
  - Simple-mode exports are unchanged.

## 6. S4b — Adjustment controls

- **Drag target:** a switch *Drag: Panorama | Ground layer*. With *Ground layer*, left drag moves yaw and pitch of the offset, right drag rolls it, Shift holds one axis, Esc cancels, and each finished drag is one undo step. Panorama dragging keeps R4c behavior.
- **Typed values:** Mosaic Settings → *Layers*: yaw, pitch, roll in 0.01° steps relative to automatic, *Reset to automatic*, and *Ground exposure* in EV. The values apply live in the preview.
- **Mechanism:** offset rotation `ΔG = Rz(roll)·Ry(pitch)·Rx(yaw)` composed onto the automatic `G`; `ΔG` and the EV gain are shader uniforms, so a drag frame re-composites without any solve or texture rebuild. The CPU renderer applies the same `ΔG` and EV, so export matches the preview. Offset and EV are saved in the manifest (version 18) and in undo history.
- **CLI:** `project set-ground-offset --yaw --pitch --roll --ev [--reset]` and the same values reflected in `project export` JSON reports.
- **Acceptance:**
  - P95 frame time of at most 33 ms while dragging the ground layer on `pano16-denoise` with the GPU viewport.
  - A typed offset and the same offset reached by dragging agree within 1e-6°.
  - CLI and desktop exports of the same offset match.
  - Save and reopen keep the offset and EV; *Reset to automatic* restores the S3 result byte for byte.
  - Undo and redo cover drag, typed edits, reset and EV.
  - The owner checks the drag and EV controls on `pano16-denoise`.

## 7. Impact on the rest of the project

- **S5** inherits a cheap composition and a stored offset; its ground tonal solve then replaces the manual EV as the starting level.
- **R5b** seams apply within each layer and are unaffected.
- **R4c** drags share the gesture code, so the target switch must not change panorama-drag timing (re-run the R4c frame-time check).
- **Manifest 18** needs a migration test, and the beta handoff for S4 follows the Windows build procedure with the version advanced.

## 8. Possible improvements noticed while drafting

- Show the numeric offset in the status row during a ground drag, as R4c does for yaw, pitch and roll.
- A *Snap to automatic* tolerance so small drags near zero do not leave a 0.02° offset.
- Q-060 item 1 (flag columns without a sky/ground boundary as *Review*) could be folded into S4a if profiling shows it is cheap; otherwise it stays open.

## 9. Left to the builder

Profiling method and the fix chosen for the composition time; GPU texture layout for the layered pass; frame-time measurement harness; exact widget layout; offset step sizes beyond 0.01°.
