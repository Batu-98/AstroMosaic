# Sky Projection Report

- **Date:** 2026-12-27
- **Status:** Investigation. Sections [4.1](#41-limit-the-auto-frame-grid-defect-q-086) (limit 3, the owner's choice) and [4.7](#47-show-the-frame-limit-in-the-preview) are implemented since 2026-12-27; the other improvements wait for the owner ([Section 6](#6-owner-decisions)). The measurements describe the state before.
- **Scope:** The seven sky projections of preview and export: how they frame a panorama, how they sample it, and what is missing.
- **Topics:** [Q-086](../questions_open_topics.md#q-086---auto-frame-makes-very-large-panini-and-mercator-grids) (size of the Auto Frame grid) and [Q-087](../questions_open_topics.md#q-087---exports-shrink-panels-without-a-filter) (shrinking exports). Related: [Q-084](../questions_open_topics.md#q-084---output-limit-of-very-large-photo-exports) and [Q-066](../questions_open_topics.md#q-066---adaptive-interface-modes-for-nightscape-vs-deep-sky-workflows).

## 1. Summary

- No fault was found in the projection mathematics. The gaps are in framing, composition tools and sampling.
- **Auto Frame makes grids that are far too large** in Panini, and in Mercator when the panorama reaches the zenith. Panini gives 687 megapixels for `pano16` and 4,042 for `panaroma1`. The default photo TIFF stops at 268.
- **Two planned tools are missing:** *Straighten* and the perspective shift. The CLI has no yaw, pitch and roll for the sky.
- **Exports shrink panels without a filter,** while the preview does filter. The effect on real stars is not yet known.
- **Recommended order:** the Auto Frame limit, then the missing tools, then the check of shrinking exports, then new projections. A new projection touches many parts of the program, so it comes after the fixes that help all of them.

## 2. Today

| Name | Projection | Good for | What Auto Frame does | FITS WCS |
| --- | --- | --- | --- | --- |
| TAN | Gnomonic (rectilinear) | Narrow and medium fields, straight lines | Changes to ZEA from 75° off the center, unless TAN is locked | Yes |
| ZEA | Zenithal equal area | Wide fields and domes, equal sky area | Takes the whole disk from 170° | Yes |
| STG | Stereographic | Wide fields and domes, true local shapes | Refuses fields from 160° off the center | Yes |
| CAR | Equirectangular | Horizontal panoramas up to 360° | Puts the horizon level, seam in the thinnest coverage | Yes |
| CEA | Cylindrical equal area | Equal sky area in a band | Same as CAR | Yes |
| MER | Mercator | Horizontal panoramas, true local shapes | Same as CAR, **no latitude limit** | Yes |
| PANINI | General Panini, eye distance 0 to 4 | Wide scenes with straight verticals | Same as CAR, up to 150° to each side or 99% of its own limit, and 75° up or down | No |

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

These are already in the [plan](core_base_update.md#r4c--perspective-and-composition-controls) with acceptance criteria, and a search of the source found none of them:

- **Straighten:** mark a tree or the horizon, and the program turns the view until the line is upright or level.
- **Perspective shift:** move the frame up or down without tilting the view, so the horizon stays level and trees stay parallel.
- **CLI options for yaw, pitch and roll of the sky.** The present options move the ground layer only.

Size of the work: medium. The shift needs a new project manifest version.

### 4.3 Check and filter shrinking exports (Q-087)

- **Cause:** The preview reads the reduced picture that fits its scale. An export always reads the original pixels with a bilinear kernel, so a smaller export can look different from its preview. Small stars may become brighter or weaker by chance.
- **First step:** Compare a half-size export of `pano16-denoise` with an averaged full-size export. If the stars look the same, nothing needs to change.
- **If they differ:** Offer a filter for photo exports. Scientific exports keep the float64 reference that the owner chose on 2026-11-29.
- **Separate topic:** Bicubic and Lanczos-4 are planned but not enabled. They make the picture sharper and do not solve the shrinking.

### 4.4 Fit the grid after a projection change

Offer to fit the size again when a projection change cuts off part of the panorama, instead of only keeping the old size ([Section 3.4](#34-projection-change-with-a-fixed-grid)). Center, roll and scale stay. Size of the work: small. It should follow 4.1, because it uses the same framing.

### 4.5 Add the classic cylindrical projection

- The plan names "cylindrical", but the program only has the equal-area version (CEA), which flattens everything high above the horizon. The classic version keeps vertical lines straight and heights natural, as panorama programs do.
- FITS supports it as `CYP`. A trial with the program's own axis convention agreed with the formula to 1e-12 degrees.
- It becomes infinite at the zenith like Mercator, only faster, so it needs the limit of 4.1 first.

### 4.6 Make the choice easier

- **Plain names:** *Natural*, *Panorama* or *Dome* beside the codes TAN, MER and ZEA ([Q-066](../questions_open_topics.md#q-066---adaptive-interface-modes-for-nightscape-vs-deep-sky-workflows)).
- **A recommendation** from the width and height of the panorama, for example Mercator for a level row, and ZEA or stereographic for a dome. It would also warn that Panini does not suit 360°.
- **One control:** The cards and the list below them choose the same thing. One is enough.
- **Outdated texts:** The [workflow guide](workflows.md) names only TAN and ZEA for *Mosaic Settings*, and the README calls CEA "cylindrical".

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

| Step | Work | Size | Depends on |
| --- | --- | --- | --- |
| 1 | Auto Frame limit (4.1) and its frame in the preview (4.7) | Small to medium | The owner's limit |
| 2 | Fit after a projection change (4.4) | Small | Step 1 |
| 3 | Straighten, perspective shift, CLI (4.2) | Medium | - |
| 4 | Comparison of a shrunken export (4.3) | Small; a filter would be medium | - |
| 5 | Classic cylindrical (4.5) | Medium | Step 1 |
| 6 | Names and recommendation (4.6) | Small | Better after step 5 |
| 7 | Optional items (4.8) | Medium each | The owner's wish |

**Cost of any new projection.** It has to be added to the output geometry, Auto Frame, the panel footprints, the float32 model, the shader, the CLI, the picker and the project manifest, with tests that preview and export agree within 0.05 px. This is why the fixes come first.

**Checks for step 1.** Auto Frame of both sets in Mercator and Panini, an unchanged result in the other projections, a saved project that keeps its grid, and an export that equals its preview.

## 6. Owner decisions

1. Is the order in Section 5 right?
2. How much stretch may Auto Frame allow? Recommended: 3, which the [sample frames](#35-sample-frames) support.
3. Should the classic cylindrical projection stand beside CEA or replace it in the picker? Recommended: beside it, because saved projects use CEA.
4. Which optional items are wanted?

## 7. Not checked

- The sample frames are reduced previews with a simple stretch. The lead looked at them; the owner has not judged them yet.
- No real export was compared for damage from shrinking.
- The sizes with sky masks and a ground layer were not measured.
- Panini has no quick test for which panels touch a tile, so its exports probably take longer. This comes from reading the code and was not timed.
