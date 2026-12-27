# Sky Projection Report

- **Date:** 2026-12-27
- **Status:** Step 5 of the updated [order](#5-order-and-cost), plain names and a recommendation ([4.6](#46-make-the-choice-easier)), is done on the branch `projection-names`. Steps 1 to 4 of the updated [order](#5-order-and-cost) are in the local `main` since 2026-12-27: the fit after a projection change ([4.4](#44-fit-the-grid-after-a-projection-change)), the Auto Frame limit ([4.1](#41-limit-the-auto-frame-grid-defect-q-086), [4.7](#47-show-the-frame-limit-in-the-preview)), the composition tools ([4.2](#42-finish-the-composition-tools-r4c)) and the filter for shrinking exports ([4.3](#43-check-and-filter-shrinking-exports-q-087)). None of them is in a beta. The measurements in Section 3 describe the state before.
- **Scope:** The seven sky projections of preview and export: how they frame a panorama, how they sample it, and what is missing.
- **Topics:** [Q-086](../questions_open_topics.md#q-086---auto-frame-makes-very-large-panini-and-mercator-grids) (size of the Auto Frame grid) and [Q-087](../questions_open_topics.md#q-087---exports-shrink-panels-without-a-filter) (shrinking exports). Related: [Q-084](../questions_open_topics.md#q-084---output-limit-of-very-large-photo-exports) and [Q-066](../questions_open_topics.md#q-066---adaptive-interface-modes-for-nightscape-vs-deep-sky-workflows).

## 1. Summary

- No fault was found in the projection mathematics. The gaps are in framing, composition tools and sampling.
- **Done: the size of Auto Frame.** Panini gave 687 megapixels for `pano16` and 4,042 for `panaroma1`. With a stretch limit of 3 they are 219 and 360. Mercator falls from 1,155 to 442 for `panaroma1`.
- **Done: the missing tools.** *Straighten*, the perspective shift, and yaw, pitch and roll in the CLI.
- **Done: shrinking exports.** An export at half the size changed the brightness of stars by 14%, at a quarter by 35%. *Smooth downsizing* brings this to 2 to 3%. The export window has it as a choice, beside the size of the picture.
- **Done: the fixed grid.** When a new projection cuts off a part of the picture, the preview panel offers *Fit Size*.
- **Done: the choice.** The projections have plain names, and the panel suggests one from the size of the sky.
- **Next:** new projections, if the owner wants them.

## 2. Today

| Name | Projection | Good for | What Auto Frame does | FITS WCS |
| --- | --- | --- | --- | --- |
| TAN | Gnomonic (rectilinear) | Narrow and medium fields, straight lines | Changes to ZEA from 75° off the center, unless TAN is locked | Yes |
| ZEA | Zenithal equal area | Wide fields and domes, equal sky area | Takes the whole disk from 170° | Yes |
| STG | Stereographic | Wide fields and domes, true local shapes | Refuses fields from 160° off the center | Yes |
| CAR | Equirectangular | Horizontal panoramas up to 360° | Puts the horizon level, seam in the thinnest coverage | Yes |
| CEA | Cylindrical equal area | Equal sky area in a band | Same as CAR | Yes |
| MER | Mercator | Horizontal panoramas, true local shapes | Same as CAR, cropped where the sky is stretched more than 3 times | Yes |
| PANINI | General Panini, eye distance 0 to 4 | Wide scenes with straight verticals | Same as CAR, up to 150° to each side or 99% of its own limit, and 75° up or down, cropped where the sky is stretched more than 3 times | No |

- The first Align changes the default TAN to Mercator when the panels were panned along the horizon. Of the two saved alignments this applies to `pano16`, not to `panaroma1`.
- The live drag, yaw, pitch and roll fields, rulers, guides and the horizon line work in all seven.
- The code is in [`geometry/__init__.py`](../src/astromosaic/geometry/__init__.py), [`geometry/panini.py`](../src/astromosaic/geometry/panini.py), [`pipeline/framing.py`](../src/astromosaic/pipeline/framing.py) and [`geometry/analytic_warp.py`](../src/astromosaic/geometry/analytic_warp.py), with the same mathematics for the graphics card in [`ui/analytic_glsl.py`](../src/astromosaic/ui/analytic_glsl.py).

## 3. Measurements

**Conditions.** Throwaway read-only scripts on the saved alignments of `pano16` (5 panels) and `panaroma1` (23 panels), at the automatic scale. Full frames without sky masks, so the sizes differ from a *Sky + Ground* export of the same set. Sample frames were rendered later on the same day ([Section 3.5](#35-sample-frames)).

### 3.1 Size of the Auto Frame grid

| Projection | `pano16` | Filled | `panaroma1` | Filled |
| --- | --- | --- | --- | --- |
| ZEA | 136 MP | 56% | 338 MP | 72% |
| STG | 250 MP | 53% | 731 MP | 72% |
| CAR | 124 MP | 72% | 392 MP | 94% |
| CEA | 104 MP | 73% | 261 MP | 92% |
| MER | 154 MP | 71% | **1,155 MP** | 97% |
| Panini, distance 0.5 | **7,273 MP** | 15% | **39,007 MP** | 85% |
| Panini, distance 1 | **687 MP** | 47% | **4,042 MP** | 57% |
| Panini, distance 2 | 211 MP | 70% | 666 MP | 72% |

TAN is not listed because both sets are too wide for it and Auto Frame changes to ZEA. *Filled* is the share of the grid that at least one panel covers. A project's default limit of 2 GiB allows a photo TIFF of 268 megapixels.

### 3.2 Effect of a limit on the stretch

*Stretch* is how much larger the sky is drawn at a point than at the center of the grid. The table shows the grid when Auto Frame leaves out everything above the limit. *Kept* is the share of the panels' area inside the limit, with overlaps counted more than once.

| Grid | Now | Limit 2 | Limit 3 | Limit 4 | Limit 6 |
| --- | --- | --- | --- | --- | --- |
| `pano16`, MER | 154 MP | 142 MP, 100% | 142 MP, 100% | 142 MP, 100% | 142 MP, 100% |
| `pano16`, Panini 1 | 687 MP | 108 MP, 60% | 203 MP, 82% | 260 MP, 91% | 366 MP, 97% |
| `panaroma1`, MER | 1,155 MP | 323 MP, 84% | 425 MP, 94% | 493 MP, 97% | 587 MP, 99% |
| `panaroma1`, Panini 1 | 4,042 MP | 164 MP, 23% | 335 MP, 35% | 511 MP, 42% | 882 MP, 53% |

- The sizes under a limit leave out the 2% margin of Auto Frame, which explains the small difference for `pano16` in Mercator.
- For Mercator a limit costs little: at 3, `panaroma1` keeps 94% and the grid is 63% smaller.
- `panaroma1` covers 360°, which Panini cannot show at any useful stretch. A limit alone does not solve this; the program should recommend another projection.

### 3.3 Shrinking in an export

The number of source pixels that fall on one output pixel along the longer direction. Above 1 the export skips source pixels.

| Projection | `pano16`, median / P95 / highest | `panaroma1`, median / P95 / highest |
| --- | --- | --- |
| ZEA | 1.17 / 1.80 / 2.73 | 1.22 / 1.55 / 1.78 |
| STG | 0.83 / 1.08 / 1.49 | 0.66 / 0.96 / 1.05 |
| CAR | 1.07 / 1.31 / 1.80 | 1.02 / 1.09 / 1.27 |
| CEA | 1.21 / 1.84 / 2.35 | 1.19 / 3.84 / 8.63 |
| MER | 0.89 / 1.28 / 1.80 | 0.18 / 1.03 / 1.26 |
| Panini, distance 1 | 0.59 / 0.94 / 1.67 | 0.25 / 0.70 / 1.19 |
| Panini, distance 2 | 0.92 / 1.91 / 5.52 | 0.67 / 1.59 / 22.38 |

A smaller output scale adds to these values: at half the size they double. Part of the shrinking comes from the lens, because the corners of a rectilinear photo show less sky per pixel than its center.

### 3.4 Projection change with a fixed grid

With a fixed grid, a projection change keeps the center, scale and size in pixels and drops the crop. This is the default behavior. The same size does not suit every projection, so parts of the panorama fall outside:

| Change | `pano16`, still inside | `panaroma1`, still inside |
| --- | --- | --- |
| CAR to MER | 96% | 91% |
| CAR to ZEA | 98% | 89% |
| CAR to STG | 83% | 57% |
| CAR to Panini 1 | 71% | 43% |
| ZEA to STG | 92% | 87% |

This applies to panels with a place on the sky: plate-solved, or aligned with an anchor. An alignment without one fits its grid in every preview and export, unless it has a shift, so nothing is cut off there. The saved projects `pano16`, `panaroma1` and `pano16_denoise` in `data/` are of that kind; `tests4` in `data/pano16_denoise` has an anchor.

### 3.5 Sample frames

Rendered on 2026-12-27 through the preview, about 1,100 to 1,450 px wide, with the limits 2, 3, 4 and 6 drawn on the present Auto Frame result. The files are in `output/projection_limits/` (local, not versioned). `pano16` uses the denoised set with its own alignment, so its sizes differ a little from Section 3.2.

| Picture | Limit 3 | What it shows |
| --- | --- | --- |
| `pano16`, Panini | 179 MP, 93% filled | The mountains, the Milky Way and the tree stay. The long strip of sky at the upper left and most of the empty area go |
| `panaroma1`, Mercator | 425 MP, 99% filled | The upper half of the present picture is coarse, enlarged noise and goes. Limit 6 also removes most of it |
| `panaroma1`, Panini | 339 MP, 93% filled | Only the middle of the scene remains, so Panini does not suit this set |

The frames support 3 as the starting value. Limit 2 cuts the left mountain of `pano16`; limit 4 adds more empty corners.

## 4. Improvements

### 4.1 Limit the Auto Frame grid (defect, Q-086)

- **Cause:** Panini uses fixed angles that reach far into the stretched zone; for a distance below 1 the limit lies at 99% of the longitude where the plane becomes infinite. Mercator has no limit, so its height depends on how close a panel comes to the pole.
- **Proposal:** One rule for both: Auto Frame leaves out what is stretched more than a chosen limit. The user can still enlarge the grid by hand. CAR needs no limit, because its height is finite.
- **Recommended value:** Start with 3, which in Mercator is a latitude of about 70°, and judge it on sample frames.
- **Size of the work:** Small. It changes `pipeline/framing.py` and its tests. Saved grids stay as they are; automatic grids change.

### 4.2 Finish the composition tools (R4c)

Done on 2026-12-27. The [plan](core_base_update.md#r4c--perspective-and-composition-controls) has the acceptance criteria and the progress.

- **Straighten:** lines along trunks, walls or the horizon turn the view until they are upright or level.
- **Perspective shift:** *Shift (px)* in *Mosaic Settings* moves the picture in the frame without tilting the view.
- **CLI:** `project set-view` sets yaw, pitch, roll and shift.
- **Open:** drag handles for the shift on the rulers, the packaged build and the owner's check.
- **Idea from the test:** one line cannot tell a tilted view from a leaning tree. On `pano16` the trunk moved the view away from the level pose. The program could say so when the result is far from that pose. Size of the work: small.

### 4.3 Check and filter shrinking exports (Q-087)

- **Cause:** The preview reads the reduced picture that fits its scale. An export always reads the original pixels with a bilinear kernel, so a smaller export can look different from its preview. Small stars may become brighter or weaker by chance.
- **Measured (2026-12-27):** Photo exports of `pano16-denoise` in ZEA, a sky area of 3200 x 2400 px, against a full-size export with 4 x 4 samples per pixel. The spread is half the distance between the 16th and the 84th percentile.

  | Size | Stars | Flux without / with the filter | Peak without / with the filter |
  | --- | --- | --- | --- |
  | 50% | 437 | ±14.4% / ±2.3% | +15% ±11.4% / +3% ±2.8% |
  | 25% | 157 | ±34.5% / ±3.0% | +32% ±30.9% / -4% ±4.4% |

  At the automatic scale the effect is small: the flux changes by 0.6% (MER) to 1.7% (CEA), the peak by 4 to 5%.
- **Done:** The export window of a photo has *Size*, from 5 to 100% of the grid, and *Smooth downsizing*. The CLI has `--size` and `--smooth`. The filter averages N x N samples in each output pixel, in linear light; N follows the number of source pixels under it, and a panel that shrinks by much is read from the averaged levels of the decode cache ([ADR-0055](adr/0055-smooth-downsizing.md)). It is off by default, because it takes longer and the GPU export cannot do it. Scientific exports are unchanged.
- **Separate topic:** Bicubic and Lanczos-4 are planned but not enabled. They make the picture sharper and do not solve the shrinking.

### 4.4 Fit the grid after a projection change

**Done on 2026-12-27.** After a projection change with *Auto Frame* off, the *Projection* section of the preview panel says how much of the picture is outside the grid and offers *Fit Size* with the size it would give. Center, rotation and pixel scale stay; the size and the crop change, and a shift returns to zero, because the crop frames the picture. It is one undo step, and nothing changes without the click.

- The offer compares with the last finished picture before the change, with its masks and its crop. A grid that shows only a part on purpose is fitted to that part and not to the whole panorama. Several changes in a row compare with the first picture.
- What Auto Frame leaves out does not count: beyond a stretch of 3 in Mercator and Panini, and beyond 75° in TAN and 160° in STG. There is no offer below 0.5%.
- There is no offer without a finished preview, and none for an alignment without a place on the sky and without a shift ([Section 3.4](#34-projection-change-with-a-fixed-grid)).
- In a *Sky + Ground* project the offer follows the *Composition* picture only. A fit to the sky alone left out 2 to 7% of that picture on `pano16-denoise`.

Measured in the real window from a fixed CAR grid at the panels' own scale, with anchored projects of both sets:

| Change | Outside | Grid before | Fitted grid |
| --- | --- | --- | --- |
| `pano16-denoise`, *Sky + Ground*, to STG | 26% | 21,585 × 10,723 | 26,883 × 10,862 |
| `pano16-denoise`, *Sky + Ground*, to Panini 1 | 17% | 21,585 × 10,723 | 26,922 × 7,294 |
| `panaroma1`, *Sky + Ground*, to STG | 53% | 37,823 × 19,083 | 141,699 × 70,407 |

The last grid has 9,977 megapixels, because STG grows fast far from the center and the scale stays. The offer shows the size, so that the user can choose another projection or scale.

### 4.5 Add the classic cylindrical projection

- The plan names "cylindrical", but the program only has the equal-area version (CEA), which flattens everything high above the horizon. The classic version keeps vertical lines straight and heights natural, as panorama programs do.
- FITS supports it as `CYP`. A trial with the program's own axis convention agreed with the formula to 1e-12 degrees.
- It becomes infinite at the zenith like Mercator, only faster, so it needs the limit of 4.1 first.

### 4.6 Make the choice easier

**Done on 2026-12-27** in the *Projection* section of the preview panel.

- **Plain names** on the cards, with the code below:

| Code | Name |
| --- | --- |
| TAN | Natural |
| ZEA | Dome |
| STG | Fisheye |
| CAR | Flat map |
| CEA | Equal area |
| MER | Panorama |
| PANINI | Panini |

- **A recommendation:** After a preview, a line gives the size of the sky and the projection that suits it, and a dot marks its card. The projection does not change by itself.

| Sky | Suggested |
| --- | --- |
| No corner farther than 40° from the middle, where TAN draws 1.7 times larger | Natural (TAN) |
| Wider, panned along the horizon, without the zenith | Panorama (MER) |
| Everything else, for example with the zenith | Dome (ZEA) |

- **Warnings:** Panini, when the sky is wider than what it shows within the largest stretch, which is 218° at a distance of 1 and a stretch of 3. TAN, from 75° off the middle.
- **One control:** The list below the cards is gone. A click on the chosen card changes nothing, so a crop stays.
- **Texts:** The workflow guide and the README name the present projections.

Measured from the alignments: `pano16` 234° × 62° gives Panorama, and `panaroma1` 360° × 96° with the zenith gives Dome. The first Align made the same choice for `pano16`. The names in the export window, in the grid line and in the CLI stay codes.

### 4.7 Show the frame limit in the preview

Idea of the owner on 2026-12-27. The preview already has *Panel Outlines*, which shows the edge of each photo, but nothing shows where the final picture ends or what Auto Frame left out.

- **Proposal:** One thin dashed frame around the area that is exported, with its size in megapixels in a corner. The area outside stays visible but darker. A switch in the *Overlays* menu turns it off, and it never appears in an export.
- **Simple way:** Auto Frame stores its limit as the automatic crop. The preview, the existing crop tool and the export then use the same rectangle, and the user can drag it to a different size.
- **Size of the work:** Small to medium. It belongs to step 1, because it shows the result of the new limit.

### 4.8 Optional

| Idea | Benefit | Limit |
| --- | --- | --- |
| Milky Way axis | The Milky Way becomes a straight, level band in one click | Bends the horizon, so it suits sky-only pictures. In CAR the grid grows by 40% (`pano16`) and 68% (`panaroma1`) |
| Vertical panoramas | A cylinder that lies on its side, for panels tilted from the horizon to the zenith | Needs a set of this kind for the check |
| Dome master (`ARC`) | The usual format of planetariums | Few users |
| 360° label for CAR | Picture viewers open the file as a panorama that can be turned | Useful only for full 360° sets |

### 4.9 Not recommended now

- **Little planet:** The two sets end 4° and 8° below the horizon, so the middle of the planet would be a hole.
- **All-sky maps (Aitoff, Mollweide):** FITS supports them, but neither set gains from them.

## 5. Order and cost

| Step | Work | Size | State |
| --- | --- | --- | --- |
| 1 | Auto Frame limit (4.1) and its frame in the preview (4.7) | Small to medium | Done |
| 2 | Straighten, perspective shift, CLI (4.2) | Medium | Done; the owner's check is open |
| 3 | Size and filter of a shrinking export (4.3) | Medium | Done; the owner's check is open |
| 4 | Fit after a projection change (4.4) | Small | Done; the owner's check is open |
| 5 | Names and recommendation (4.6) | Small | Done; the owner's check is open |
| 6 | Classic cylindrical (4.5) | Medium | Waits for the owner. A stretch of 3 is reached at about 55°, in Mercator at about 70°, so it cuts off more of a high sky |
| 7 | Optional items (4.8) | Medium each | Waits for the owner |

**Cost of any new projection.** It has to be added to the output geometry, Auto Frame, the panel footprints, the float32 model, the shader, the CLI, the picker and the project manifest, with tests that preview and export agree within 0.05 px. This is why the fixes come first.

**Checks for step 1.** Auto Frame of both sets in Mercator and Panini, an unchanged result in the other projections, a saved project that keeps its grid, and an export that equals its preview.

## 6. Owner decisions

Decided on 2026-12-27: a stretch limit of 3, and size and filter of a photo as choices in the export window.

1. Is the classic cylindrical projection still wanted? Recommended: only beside CEA, because saved projects use CEA.
2. Which optional items are wanted?

## 7. Not checked

- The sample frames are reduced previews with a simple stretch. The lead looked at them; the owner has not judged them yet.
- The stars of shrunken exports were measured on `pano16-denoise` in ZEA. `panaroma1` was exported at 25%, and its stars were not measured.
- *Fit Size* was used in an offscreen window without a GPU, not in a visible one. One fitted grid was exported, at 10% of its size; it covers the same part as its preview.
- The sizes with sky masks and a ground layer were not measured.
- Panini has no quick test for which panels touch a tile, so its exports probably take longer. This comes from reading the code and was not timed.
