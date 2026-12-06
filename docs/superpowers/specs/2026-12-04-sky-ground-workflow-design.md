# Sky and Ground Workflow — Design

Status: draft for owner review, 2026-12-04. Approach A was chosen by the owner.

## 1. Intent

Nightscape panoramas have two subjects that do not move together. The sky turns between exposures and the ground stays put. A single alignment that follows the stars doubles the terrain. On `pano16-denoise` the doubling is 15–32 px along the ridge ([Q-055](../../../questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels)).

The owner wants the application to handle this by itself:

1. Recognize the frames that contain both sky and ground.
2. Build a sky mask for them automatically, and let the user review and correct it.
3. Stitch the sky and the ground separately.
4. Lay the ground over the sky with an automatic first placement and fine adjustment by the user.

Panoramas without ground keep today's behavior, which aligns everything by the stars.

## 2. Goals, non-goals and anti-goals

**Goals**

- **Two working modes per project:**
  - *Simple*: today's star-only alignment.
  - *Sky + Ground*: two stitched layers and their composition.
- **A role for every panel, shown with a color in the panel list:**
  - *Sky*.
  - *Sky + Ground*.
  - *Ground*: a frame used only for the ground, for example a longer or blue-hour exposure. It still contains some sky, which its mask removes.
- **Masks:**
  - An automatic mask for every *Sky + Ground* and *Ground* panel.
  - A small thumbnail of each mask in the panel list, with a clear flag when the mask needs review.
  - Editing in the existing mask editor.
- **Ground stitching:**
  - Done independently of the sky.
  - On the same sphere, with the same lens model.
  - Without capture times.
- **Final placement:**
  - Automatic first placement.
  - Fine adjustment by direct drag and by typed values.
  - A view that shows how the two layers meet at the horizon.
- **Rendering:**
  - Preview and export draw the same composition in every projection, framing and crop.
  - The CLI can do everything the desktop does.

**Non-goals (this design)**

- **Capture times and the sidereal model of Q-055:** the owner ruled them out.
- **Local warping of the ground for parallax (approach C):** a possible later step.
- **Different lenses or focal lengths for ground frames:** the owner does not shoot that way, so one lens group serves both layers.
- **Learned (AI) sky segmentation.**

**Anti-goals (failure even if it technically works)**

- A doubled ridge, doubled stars or a visible gap between the layers along the horizon.
- *Simple* mode becoming slower or producing different output than today.
- The mode or a role changing without the user seeing it, or a user's mask edit being overwritten by a new automatic estimate.
- A layout that hides the mask state, so that a wrong mask is only found in the export.

## 3. Approaches considered

**A. One sphere, two sets of rotations (chosen)**

- Every panel can have a sky rotation and a ground rotation in the same camera model.
- The ground rotations come from ground feature matches through the existing bundle adjustment, with the lens held from the sky solution.
- Both layers are drawn by the same renderer in the same output grid. A feathered mask decides per pixel which layer shows.
- Placing the ground over the sky is one rotation of the whole ground layer.
- *Why chosen:* the placement survives projection, framing and crop changes, and it reuses R2–R4c.
- *Cost:* the CPU renderer and the GPU viewer must draw two layers.

**B. Two flat images composed in 2D**

- The sky and the ground are rendered separately, and the ground image is moved, rotated and scaled over the sky image. This is the Phase 3E composition.
- *Rejected because:*
  - The two layers bend differently in a wide panorama, so the edges do not meet.
  - Any projection change breaks the placement.

**C. Mesh warp of the ground on top of A**

- Also corrects parallax when the tripod was not at the no-parallax point.
- *Deferred:* much heavier. It can be added to A later.

## 4. Modes

- **Storage:** the project stores `workflow: "simple" | "sky-ground"`.
- **Choosing the mode on import (my call):**
  - A new project starts in the mode the automatic detection suggests: *Sky + Ground* when any panel is detected as containing ground, otherwise *Simple*.
  - When the suggestion changes while the project is open (panels added), a banner offers the switch; the application does not switch silently.
  - Once the user chooses a mode, detection never changes it again.
- **Simple mode:**
  - Keeps today's meaning exactly:
    - Masks still limit where stars are used.
    - A *Ground* panel is left out of the sky (today's `include_sky = False`).
    - Mixed panels without a mask are refused, as `sky_input()` does now.
  - There is no ground stitch and no composition. Byte-identical output to the current build is part of acceptance.
- **Existing projects (my call):**
  - They open in *Simple*, so the regression projects keep their output and the byte-identity check runs on them.
  - If detection finds ground, the banner offers *Sky + Ground*.
  - The exception is Phase 3E projects with a saved foreground or composition, which open in *Sky + Ground* (Section 10).
- **Sky + Ground mode:**
  - Enables the roles, the ground stitch, the composition and the layer controls described below.
- **Switching modes:**
  - Switching back to *Simple* keeps the roles, masks and ground solution in the project, unused.
  - Switching back to *Sky + Ground* restores them.

## 5. Panel roles

| Role | Color | Sky stitch | Ground stitch | Mask |
| --- | --- | --- | --- | --- |
| Sky | blue | whole frame | — | none |
| Sky + Ground | amber | sky part | ground part | required |
| Ground | green | — | ground part | required (removes its sky) |

**How roles are assigned**

- The existing detector already labels every panel *sky-only*, *mixed* or *uncertain* (`pipeline/masking.py`):
  - *sky-only* → **Sky**.
  - *mixed* → **Sky + Ground**.
  - *uncertain* → **Sky + Ground**, with the mask flagged for review.
- *Ground* is set only by the user. A ground-only exposure cannot be told apart from a mixed frame reliably.
  - A later heuristic may suggest it: too few stars for the sky graph while the panel overlaps ground.
- A role chosen by the user is marked *(manual)* and is never changed by detection.

**Storage**

- The role is derived from the existing panel fields rather than stored twice (decided in the S1 plan):
  - `include_sky = False` → *Ground*.
  - Otherwise, a sky-only or unchecked tag → *Sky*.
  - Otherwise → *Sky + Ground*.
- A role is *manual* when the user set an override (`foreground_override`) or turned the panel into *Ground*. Choosing a role writes those two fields, so *Simple* mode reads the same meaning it reads today.
- The only new panel field is the mask state (`auto`, `review`, or none for edited and legacy masks), together with the project's `workflow`. Both are saved in manifest version 16.

**Colors**

- The role chip uses the same three colors everywhere:
  - panel list;
  - panel outlines in the preview;
  - mask thumbnail tint;
  - layer legend.
- Colors are taken from a small palette module so the light and dark themes stay consistent, and each color has a text label for accessibility.

## 6. Masks

### 6.1 Automatic estimate

- **Two estimators already exist:**
  - The horizon column detector (`masking._horizon`) finds one sky/ground boundary per column.
  - The R5a sky estimate (`pipeline/tonal_sky.py`) finds star-free structure and dark ground, including trees and enclosed shapes.
- **Combining them (owner decision 2026-12-05: two labels only):**
  - The structure estimate finds the sky: the starry part that reaches the top of the frame. Everything else is ground, so an automatic mask has no *unclassified* cells.
  - The horizon detector is a cross-check: where the two disagree on too large a share of its confident cells, the mask is flagged *Review*.
  - **Glints (2026-12-05):** on the thumbnail, a glint on lit foliage is a single bright cell like a star. Each peak is measured on the source pixels. A peak wider than 1.6 times the frame's typical star width is a glint and does not count as a star, but only where wide peaks are at least half of the peaks, and at least three, in the 31-cell star window. A lone wide peak among stars, such as a sky patch between dark branches, still counts. [`peak_shape.py`](../../../src/astromosaic/pipeline/peak_shape.py)
- **Mask states:**

  | State | Meaning |
  | --- | --- |
  | Auto ✓ | Confident estimate |
  | Review ⚠ | Low confidence |
  | Edited ✎ | Changed by the user |
  | Missing | Role needs a mask and has none |

- **Review rule:** a mask is flagged *Review* when any of these hold:
  - The two estimators disagree on more than a set share of the horizon's confident cells.
  - The panel was detected *uncertain*.
  - *(Exact thresholds are left to the builder and are tuned on the regression sets.)*
- **When it runs:** automatically after import in *Sky + Ground* mode, as a background job with progress. A user edit is never replaced: re-running the estimate on an edited mask asks first.

### 6.2 Resolution and the ridge edge

- The editor grid is at most 384 cells on the long side, about 19 source pixels per cell on `pano16`. That is enough to choose features, but too coarse for the composed edge along a ridge or trees.
- **The edge band:** the automatic mask has only sky and ground cells (Section 6.1). The refinement band is the few cells on each side of the sky/ground boundary; the ground label already reaches one cell past the structure it found.
- **Edge refinement (my call):** the render-time step is a small classifier, not only an edge filter. Inside the band it assigns every pixel to sky or ground on the decode-cache level the renderer reads anyway:
  - It uses an edge-aware fit seeded by the labeled cells on both sides: a guided filter, or a per-column brightness split, with the image's own brightness as the guide.
  - It runs only inside the band.
  - It has its own synthetic and real-data tests: a known ridge and tree line, compared with a hand-drawn reference on `pano16-denoise`.
- **Columns without a boundary:** a column with no labeled cells on one side cannot be refined; it renders with its labels. *(Owner decision 2026-12-06: no Review flag. Two-label automatic masks leave no hole, and such columns are common in correct masks: the ground covers only part of the frame width, or a tree fills the height. See [Q-060](../../../questions_open_topics.md#q-060---s3-open-items-composition).)*
- **Storage:** the editor grid stays the saved, user-editable truth. The refined mask is a rebuildable cache.

### 6.3 Thumbnail and editing

- **Thumbnail:** each panel row shows a thumbnail of about 96 × 64 px from the existing reduced cache, stretched for display.
  - The mask is drawn over it: sky tinted blue, everything else tinted green. A *Sky* panel is all blue and a *Ground* panel all green.
  - The state icon sits beside it.
- **Opening the editor:** double-clicking the thumbnail opens the existing mask editor.
- **Editor additions:**
  - "Use automatic estimate" (already present as the proposal).
  - Grow and shrink of the boundary by one cell.
  - An overlay showing the refined edge, so the user sees what the render will use.
- **After applying:** the state becomes *Edited* and the ground solution is marked stale.

## 7. Stitching

### 7.1 Sky layer

- Unchanged from R2–R5, with two inputs:
  - *Sky* panels, whole frame.
  - The sky label of *Sky + Ground* panels. Star detection is limited to sky cells, which removes star-like false matches on lit terrain.
- *Unclassified* cells, which only older or hand-edited masks can hold, give no features to either stitch. In rendering they are not a hole, as Section 6.2 describes.

### 7.2 Ground layer

- **Inputs:** the ground label of *Sky + Ground* and *Ground* panels.
- **Features:**
  - OpenCV SIFT, already a main dependency and used by `pipeline/ground_features.py`, on a reduced cache level.
  - Contrast is equalized locally (CLAHE) for dark terrain.
  - Features are detected only inside the ground label, shrunk by a margin from the boundary, so the ridge silhouette against a moving sky does not pull the fit.
- **Pair matching:**
  - Candidate pairs come from predicted overlap: the sky rotations give a first guess for *Sky + Ground* panels, and for *Ground* panels all pairs are tried within the panel budget.
  - Matching uses the ratio test, then RANSAC on a pure rotation between the two panels' rays, with the lens from the sky solution.
  - A pair is accepted only above a minimum inlier count and spread, following the existing pair gates.
  - Final values, measured on `pano16-denoise` in the S2 run (`alignment/ground_links.py`, `pipeline/ground_stitch_features.py`):
    - Ratio test 0.85.
    - Inlier radius 10 px at full resolution. Features come from the 768 px matching view, where one view pixel is about 9.6 px. Under a loose rotation the candidate matches scatter by up to about 20 px; the 10 px radius keeps the tighter part of that cluster as inliers.
    - At least 12 inliers.
    - Spread of at least 0.05 of the whole predicted overlap. Ground covers only its lower part, and true adjacent links measured 0.09–0.19.
    - At most 32 features per cell of the 12 × 8 spread grid and 2,000 per panel.
    - 20% of each link's inliers held out of the fit.
- **Bundle adjustment:**
  - The existing adjuster (`alignment/bundle.py`) runs on ground matches, with the lens held fixed.
  - One ground panel is the gauge reference.
  - Disconnected ground groups are reported and placed separately.
- **Result and storage:**
  - A *ground solution*: a rotation per ground-contributing panel, link statistics, and a sources key that includes the masks. It is saved beside the sky alignment.
  - A mask edit or a role change makes it stale.
- **Measured input (Q-055 scratch run):**
  - With unmasked whole-frame SIFT, only about 21% of the ground candidates were consistent.
  - Free rotations fitted on 54 inliers left part of the doubling between panels 1 and 2.
  - Masked detection, more features per panel and finer levels are therefore required. The acceptance target in Section 11 is set on the full-resolution residual.
- **Recovery:** a panel whose ground does not link is shown as *Ground unplaced* in the panel list. The manual control-point editor planned in R6 adds ground point pairs as its recovery path.

## 8. Composition and final placement

### 8.1 Layer placement

- The ground layer is placed in the sky frame by one rotation `G`, saved in the project.
- **Automatic first placement:**
  - Take the *Sky + Ground* panel nearest the middle of the panorama, panel k. In that frame the ground and the sky were captured together, so `G = R_sky(k) · R_ground(k)⁻¹` puts the ridge exactly where panel k saw it under its own sky.
  - Without any *Sky + Ground* panel, the ground layer is centered on the sky view and leveled by its own pan axis (the R4c level pose computed on ground rotations). The user then places it.
- **Why one rotation is enough:**
  - The sky turns between exposures, so the other *Sky + Ground* panels would each suggest a slightly different `G` (up to about 0.8° on `pano16`).
  - This does not double anything, because each layer is internally consistent and the mask decides which one shows.
  - Its only effects are where the stars sit above the ridge, and the gap described next.

### 8.2 The horizon gap

- At a panel other than k, the sky layer was cut by that panel's own mask, at a ridge position that differs from the ground layer's ridge by the panel's drift. Above the ground layer's ridge there can then be a band where neither layer has data.
- **The sky layer is extended below its mask (my call):**
  - Each sky contributor is filled into a band under its sky boundary with a new smooth background fit. It is a low-order surface fitted to that panel's own star-masked sky samples next to the boundary, independent of the tonal gradient toggle. Noise matched to the local sky noise is added, so the strip does not read as a flat, starless band at 100% (my call).
  - The band is wide enough to cover the largest drift. Its default is derived from the largest pairwise difference between the automatic `G` candidates, plus a margin.
  - The fill is used only where the ground layer does not cover it.
- **Reporting:** the largest gap width and the filled area appear in the export report and in the layer view, so a large fill is visible.

### 8.3 Blending the layers

- `output = α · ground + (1 − α) · sky`, where `α` is the feathered, edge-refined ground coverage in the output grid.
- Within each layer, seams follow R5: tonal solve and Feather or multiband blending.

### 8.4 Fine adjustment (owner requirement)

- **Drag target:** the preview gets a target switch, *Drag: Panorama | Ground layer*.
  - With *Ground layer* selected, the R4c gestures move `G` instead of the view: left drag for yaw and pitch, right drag for roll, Shift to hold one axis.
  - Each finished drag is one undo step. Esc cancels.
- **Typed values:** Mosaic Settings → *Layers* has ground offset fields:
  - Yaw, pitch and roll in 0.01° steps, relative to the automatic placement.
  - *Reset to automatic*.
  - *Ground exposure* (EV).
- **Layer view switch:**

  | View | Shows |
  | --- | --- |
  | Composite | Both layers |
  | Sky only | Sky layer |
  | Ground only | Ground layer |
  | Horizon check | Ground at 50% over the sky, with the refined boundary drawn as a line and the gap fill tinted |

  It is a preview aid and never reaches an export.
- **Frame time:** the GPU viewer re-composites on each drag frame without re-running any solve. The R4c target of a P95 frame time ≤ 33 ms applies.

### 8.5 Brightness between the layers

- The ground layer gets its own tonal solve on ground overlaps: gains and the lens group's vignetting only, with no additive sky terms (Q-053).
- The relative level of the two layers starts from exposure metadata (the existing photo exposure normalization), and the user changes it with *Ground exposure*.

## 9. Rendering

- **CPU renderer (`pipeline/mosaic.py`):** prepares two panel sets from one decode cache:
  - sky contributors with sky rotations and sky-valid masks;
  - ground contributors with `G · R_ground` and ground-valid masks.
  - It renders both per tile and composes them with `α`, so tiling, memory limits, cancellation and progress stay as they are.
  - Buffers are per tile. No full output-sized buffer per layer.
- **GPU viewer (`ui/gpu_mosaic.py`, `pipeline/gpu_scene.py`):**
  - Each panel entry carries a layer id and a valid-mask texture.
  - The compositor draws the sky pass and the ground pass into two accumulation targets and blends them with `α` in a final pass.
  - `G` and the ground exposure are shader uniforms, so fine adjustment needs no rebuild.
- **Exports:**
  - The composition is the default export in *Sky + Ground* mode.
  - Separate layer exports remain available: `--layer sky|ground|composition` and the matching desktop choice, plus the `α` mask as an extra TIFF for editing in other software (my call).

## 10. Storage, CLI and retirement of the 2D path

- **Manifest version 16:**
  - `workflow`;
  - per-panel `role` and `role_source`;
  - mask state;
  - the ground solution;
  - `G` and the ground exposure.
- **Migration:**
  - From older manifests, as in Section 5.
  - A project with a Phase 3E `SavedForeground` or `CompositionSpec` opens in *Sky + Ground* mode with its masks. Its 2D alignment and placement are dropped with a notice, because they cannot be converted to rotations.
- **CLI parity:**
  - `project set-mode simple|sky-ground`
  - `project set-role PANEL=sky|sky-ground|ground`
  - `project auto-masks`
  - `project align`: sky, then ground in *Sky + Ground* mode
  - `project set-ground-offset --yaw --pitch --roll --ev`
  - `project export --layer composition`
  - The JSON reports carry the ground link statistics and the gap report.
- **Retirement:**
  - The *Layers* menu items of the 2D path (Align Foreground, Propose Placement, Composition) and the commands `align-foreground`, `propose-placement`, `set-placement` and `fit-foreground` are removed from the desktop, then from the CLI.
  - An ADR records the change and the migration.

## 11. Delivery stages and acceptance

These become stages of the reorientation plan. Section 8 of that plan, which still describes the capture-time model, is rewritten to follow this design. Each stage ends with source checks; the last one ends with a packaged beta.

### S1 — Modes, roles, masks in the panel list

- **Scope:**
  - Workflow mode with detection and the banner.
  - Roles and colors.
  - The combined automatic mask with states.
  - Thumbnails in the panel list.
  - Editor additions.
  - Manifest 16 for mode, roles and mask state.
  - CLI `set-mode`, `set-role` and `auto-masks`.
- **Acceptance:**
  - On `pano16-denoise` and `pano16`, all five panels are detected as *Sky + Ground* with masks not flagged for review, and the owner judges them usable.
  - On `panaroma1`, roles match the owner's review, and frames with trees are flagged where the estimate is unsure.
  - *Simple* mode output is byte-identical to beta 42 on the regression sets.
  - Masks and roles survive save and reopen.
  - Undo covers role and mask edits.

### S2 — Ground stitch

- **Scope:**
  - Masked ground features.
  - Pair matching.
  - Ground bundle adjustment.
  - The ground solution and its staleness.
  - The *Ground unplaced* state.
  - The CLI align report.
- **Acceptance:**
  - On `pano16-denoise`, every adjacent pair links on ground.
  - Ground residual target (my call; a reported target, not a hard gate, following the owner's product-first preference):
    - 20% of each pair's inlier matches are held out of the fit.
    - On those, the residual is ≤ 1.5 px P95 at full resolution, against 15–32 px under the sky rotations today.
  - The stage passes when the owner sees no doubled terrain in the S3 composition. A missed number is recorded with its cause, for example parallax for approach C.
  - The sky solution is unchanged by the ground stitch.
  - A mask edit makes the ground solution stale.
- **Result (2026-12-05):**
  - On `pano16-denoise` all four adjacent pairs link on ground, and the sky solution is unchanged.
  - The held-out P95 is 11.6 px against the 1.5 px reported target, so the target is missed. Q-055 closed on 2026-12-06 with the target dropped; the number stays reported.
  - The likely cause is the matching view resolution: one view pixel is about 9.6 px. The held-out matches also come from inliers accepted within the 10 px radius.
  - The gates were tuned on this set. S3 will show whether the ridge still doubles. [Q-055](../../../questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels)

### S3 — Composition in CPU and GPU, automatic placement

- **Result (2026-12-05, branch `sg3-composition`):** Built. On `pano16-denoise` the composition renders with five ground panels, none left out, and the owner accepted the second render after two fixes (a gap at the tree: the fill is now omni-directional; a colour difference: the ground takes the sky's tone corrections). The GPU compositor matches the CPU composition offscreen, and the layer views (Composite, Sky only, Ground only, Horizon check) work in the desktop preview. Decisions: `G` is derived at each render and not stored (S4 stores the offset); one `G` per ground group; panels of other sky frames are left out and reported; `α` is the ground validity smoothed with sigma 1.5 px; gap noise is hashed from the source pixel position; photo (sRGB) projects render through the photo intent. Open: the composition takes far longer than the 1.6× sky target (Q-060 timing note), the interactive GPU viewport does not show layered scenes yet, the gap statistics read 0 in photo mode, and S4 adds the drag target, typed offset and *Ground exposure*.
- **Scope:**
  - Two-layer CPU rendering and the GPU compositor.
  - The edge-refined `α`.
  - The horizon gap fill and its report.
  - Automatic `G`.
  - The layer views.
  - The composition export and the `α` export.
- **Acceptance:**
  - On `pano16-denoise`, the owner sees no doubled ridge, no doubled stars and no gap at 100% along the whole horizon.
  - Preview and export agree within 0.05 px in TAN, ZEA and CAR.
  - Export time stays within 1.6× of the sky-only export.

### S4 — Fine adjustment

- **Scope:**
  - The drag target switch.
  - Typed ground offsets.
  - *Reset to automatic*.
  - *Ground exposure*.
  - Undo.
  - CLI `set-ground-offset`.
- **Acceptance:**
  - P95 frame time ≤ 33 ms while dragging the ground layer on `pano16-denoise`.
  - Typed and dragged offsets reproduce each other within 1e-6°.
  - CLI and desktop exports match.
- **Result (2026-12-06, branch `sg-s4-fine-adjustment`, beta 43):** Built; waiting for the owner's check.
  - The desktop viewport draws layered GPU scenes, and the four layer views switch without a new job.
  - The ground offset (yaw, pitch, roll, EV) is saved in manifest 18 and turns in the panorama's level frame.
  - On `pano16-denoise`:
    - Ground drag P95 5.7 ms (move) and 5.8 ms (roll); panorama drag 5.1 ms.
    - Typed and dragged offsets agree within 3.6e-14°.
    - CLI and in-process exports of one offset are byte-identical.
    - *Reset to automatic* gives the S3 bytes.
  - Open: the composition takes 2.6× the sky export (target 2.0×, [Q-060](../../../questions_open_topics.md#q-060---s3-open-items-composition)).

### S5 — Ground brightness, separate ground frames and the beta

- **Scope:**
  - The ground tonal solve.
  - A real set that includes *Ground* frames (see Section 12).
  - Retirement of the 2D path with its ADR.
  - Packaged beta.
- **Acceptance:**
  - The ground seam step is ≤ 1% of the local ground level on the test sets.
  - A set with separate ground frames composes without manual mask edits beyond review.
  - The owner checks the packaged build.

## 12. Constraints and open points

- **Real data:** Phase 6 and 7 rules require real observations.
  - `pano16-denoise` (master), `pano16` and `panaroma1` cover mixed frames.
  - A real set with separate ground-only exposures is still needed for S5.
- **Working limits:** as before. Tile-based work, explicit memory and worker limits, cancellation, CPU path always available.
- **Left to the builder:**
  - Estimator thresholds.
  - Feature counts and levels.
  - Pair gates.
  - Feather and refinement widths.
  - The default gap band.
  - Palette values.
  - Exact widget layout within the descriptions above.
