# Align frames to a finished panorama

**Status: approved by the owner on 2026-12-25** as stage [R11](../../core_base_update.md#r11--finished-panorama-as-a-reference). The spike of [Section 6.1](#61-spike-result-2026-12-25) supports the approach; a panorama from another program is still untested. The owner asked for this design after the [Starligner review](../../starligner-review.md). Tracked in [Q-079](../../../questions_open_topics.md#q-079---align-frames-to-a-finished-panorama).

**Revision of the H-alpha blend, 2026-12-27.** A trial on the owner's first H-alpha set changed [Section 5.5](#55-h-alpha-blend). The measurements are in [Section 6.2](#62-h-alpha-trial-2026-12-27). The owner approved that the blend comes first in ordinary mosaic projects (R11.2a). The decisions for the code are in [ADR-0056](../../adr/0056-halpha-layer.md) and the steps in the [implementation plan](../plans/2026-12-27-halpha-blend.md), which waits for the owner's review.

## 1. Intent

A nightscape photographer often has a finished panorama, stitched in PTGui or another program and already edited. Later they want to add frames to it: H-alpha frames of the same sky, or a deeper exposure of one region. Moving and rotating a layer by hand fails, because every lens bends the sky differently and the panorama has a projection of its own.

AstroMosaic would place each frame on that panorama by the stars. It would then add H-alpha to the panorama's red channel with an adjustable percentage, or write each frame as a layer of exactly the same size for a photo editor.

**Goals**

- Use a finished panorama as a fixed reference. It is never changed.
- Place each frame by its stars, and measure the result on stars that the fit did not use.
- Add H-alpha to the red channel with an adjustable strength and a live preview.
- Write the blended panorama, each frame as a transparent layer with the panorama's pixel size, or both.
- Do the same H-alpha blend in an ordinary mosaic project, with H-alpha panels beside the color panels (approved 2026-12-27, first in order).
- Work in the desktop and the CLI.

**Non-goals for the first version**

- Blending other filters, or adding H-alpha to the blue channel. The O III light of a duoband filter is not used either ([Q-089](../../../questions_open_topics.md#q-089---o-iii-light-of-a-duoband-filter)).
- Matching the brightness of ordinary color frames to the panorama. An edited panorama has no known tone curve. The H-alpha blend does not need it, except in its [fallback](#55-h-alpha-blend).
- Aligning the ground.
- Following stitching errors at the panorama's seams.
- Showing the part of a frame that lies outside the panorama.
- Meteor detection.
- Stacking ([Section 8](#8-connection-to-stacking)).

**This fails if** a frame is reported as aligned while its stars miss the panorama's stars, if the blend changes anything but the red channel of the sky, or if existing mosaic projects change in any way.

## 2. Findings in the current code

- **The frame side mostly exists.** Align already gives each frame a lens model and a rotation to the sky ([camera model](../../core_base_update.md#51-camera-model)). The built-in catalog places frames 8° and wider. Narrower frames need ASTAP.
- **The panorama side is missing.** The lens model covers rectilinear and fisheye lenses (`geometry/camera.py`). A cylindrical, Mercator or equirectangular panorama is none of these.
- **A new output grid has a precedent.** The Panini projection is a known grid plus an extra mapping of the plane (`PanelGeometry` in `geometry/__init__.py`). A panorama could be described in the same way: a known projection plus a small measured displacement. The CPU renderer and the GPU viewer take their target through this class. Neither has been tried with a measured displacement.
- **Matching against the panorama's own stars fits an existing interface.** Catalog matching takes its stars from a query function (`CatalogQuery` in `alignment/catalog_match.py`). Once the panorama is on the sky, its detected stars have sky positions and can be served through that function. The matcher corrects only the rotation of a frame, so a local correction would be new code.
- **AstroMosaic exports already carry their sky position.** Photo TIFFs store the WCS ([ADR-0028](../../adr/0028-transparent-photo-tiff.md)). Such a panorama needs no solving while that metadata survives. Editing in another program may remove it, and Panini has no FITS WCS.
- **Star detection reads green only** in RGB files (`astrometry_pixels` in `astrometry/stars.py`). This is enough for a color camera behind an H-alpha filter that lets some green through: both frames of the trial reached the limit of 2,000 stars and matched about 1,560 catalog stars each. A filter that passes only H-alpha leaves nothing in green and needs red.
- **Input formats.** Panels must be FITS, XISF, camera RAW, or TIFF with 16-bit integer or float32 samples. Photos are written as TIFF, PNG, JPEG and FITS since [ADR-0052](../../adr/0052-photo-export-formats.md), but there is still no PNG or JPG reader, and 8-bit TIFF is refused.

**Checked again on 2026-12-27**, for H-alpha panels in an ordinary project:

- **Align takes color and H-alpha panels together.** They share one lens group and one sky ([Section 6.2](#62-h-alpha-trial-2026-12-27)).
- **Bands already separate the panels.** A panel has a *Sky band* label, and a render takes one band ([Phase 5C](../../phase-5c.md)). Two bands on one saved grid give pictures that fit pixel by pixel. A render of mixed bands is refused. Files without a `FILTER` entry, such as TIFFs from Sequator, all get the label *Unspecified*. Unless the user labels them, H-alpha and color panels would be blended as one picture.
- **A landscape frame does not join portrait frames.** A lens group needs the same width and height (`lens_groups` in `alignment/graph.py`), also when the user names the group. A panel that is alone in its group is never placed, although the catalog search finds it. This blocks one of the two real H-alpha frames ([Q-088](../../../questions_open_topics.md#q-088---landscape-and-portrait-frames-of-one-lens-do-not-link)). Solved on 2026-12-27 with Task 1 of the plan.
- **The tone has more steps now.** [ADR-0054](../../adr/0054-panorama-color.md) sets the order: *Auto color*, *Neutral shadows*, levels, stretch. *Neutral shadows* removes color from dark areas, so H-alpha has to come after it.

## 3. Approaches

| | How it works | Trade-off |
| --- | --- | --- |
| **A. Put the panorama on the sky (recommended)** | Find the sky position of every part of the panorama with the star catalog. Place each frame on the sky with the existing Align, then refine it on the panorama's own stars. | Reuses the lens model, the catalog and the renderer. Works for many frames at once and gives stacking a common grid. Solving an unknown panorama is new and is the main risk. |
| B. Warp each frame directly onto the panorama | Match star patterns between the frame and the panorama, then fit a flexible 2D warp. | Needs no catalog. Uses little of the existing code. Weak where few stars are shared, which is common for H-alpha. The warp can bend freely where it has no stars. |
| C. Build everything in AstroMosaic | Add the H-alpha frames to the project of the original panels and export each band on the same grid. | Close to what [per-band output](../../phase-5c.md) does today. Does not help with a panorama from another program or with one that is already edited. |

**Recommendation: A.** B stays the fallback if the spike in [Section 6](#6-stages) fails. C was checked on 2026-12-27. It works on the owner's set and needs neither R11.1 nor a solver, so it is now proposed as the first place for the H-alpha blend ([Section 6](#6-stages)). A remains the way for panoramas that are already finished.

## 4. What the user sees

1. **New project from a panorama.** The user picks the finished panorama. AstroMosaic finds its place on the sky and shows a summary, for example *Panorama placed: 214° × 62°, cylindrical, 1,840 stars checked, median 0.6 px*.
2. **Add frames.** As today, with drag and drop and camera RAW. H-alpha frames are marked as such, by their filter tag or by the user.
3. **Align.** Each frame gets a status and a reason:

| Status | Meaning | Written on export |
| --- | --- | --- |
| **Aligned** | The check stars land on the panorama's stars. | Yes |
| **Check** | Placed, but one part needs a look, for example few check stars at one edge. | Yes, named in the summary |
| **Not aligned** | No position could be confirmed. | No |

4. **Review.** The frame lies over the panorama with *Opacity* and *Blink*. The check stars can be shown with their offsets.
5. **Blend H-alpha.** Frames marked as H-alpha get a panel with a live preview. *Blink* compares the result with the original panorama.

```text
H-alpha
  Strength         [=======|-----]  55 %
  Noise threshold  [==|----------]  low
  Star light       [=====|-------]  auto
  [ ] Show H-alpha only
```

*Star light* corrects how much of the other light is taken off ([Section 5.5](#55-h-alpha-blend)). *Show H-alpha only* shows the layer that would be added, which makes gradients and leftover stars easy to see.

**In an ordinary project** the user marks panels as *H-alpha*. The program suggests it from the `FILTER` entry or the file name and never decides alone. Marked panels take part in Align and are left out of the color picture. The same controls appear as soon as one panel is marked.

6. **Export.** *Blended panorama*, *Layers* or both. The blended panorama is a new 16-bit TIFF with the size and color profile of the original. Layers are one transparent 16-bit TIFF per frame, with the panorama's exact width and height, so they stack in a photo editor without moving.

```text
astromosaic panorama create Panorama.tif Ha_*.tif -o MilkyWay-Ha.astromosaic
astromosaic align MilkyWay-Ha.astromosaic --save
astromosaic panorama export MilkyWay-Ha.astromosaic --halpha-strength 55 -o MilkyWay-Ha.tif
astromosaic panorama export-layers MilkyWay-Ha.astromosaic -o layers/

# In an ordinary project (R11.2a)
astromosaic project set-halpha MilkyWay.astromosaic --panel 3 --panel 4 --strength 55 -o MilkyWay-Ha.astromosaic
astromosaic project export-photo MilkyWay-Ha.astromosaic -o MilkyWay-Ha.tif
```

The command names are a proposal.

## 5. How it works

### 5.1 Placing the panorama on the sky

1. **With a WCS:** use it and check it against the catalog.
2. **Without one:**
   1. Mask the ground, automatically or with the mask editor.
   2. Detect stars in overlapping patches. A patch is small enough that a simple lens model describes it approximately.
   3. Solve the patches with the existing pattern search. Each solved patch says where a part of the panorama lies on the sky.
   4. Fit the known projections to all solved patches (rectilinear, stereographic, cylindrical, equirectangular, Mercator, Panini) and keep the best.
   5. Match catalog stars over the whole panorama and fit a smooth displacement for what the projection does not explain: lens errors, refraction and small stitching errors.
3. **Place by geometry only.** The panorama's brightness is edited, so it plays no part in the placement.

Three rules keep the result honest:

- The displacement is held out and tested like any other fit. It is kept only when it improves stars that it did not see.
- Areas without enough stars are marked as unsupported. The displacement is not extended into them without a warning.
- A large local residual, such as at a stitching seam, is reported. The smooth displacement cannot follow a jump.

A full 360° panorama needs care where its left and right edges meet. Toward the poles of an equirectangular image, stars are stretched and harder to detect.

### 5.2 Placing the frames

1. Detect stars in the best channel: green as today, or red when the signal is there.
2. Align as today: links between frames, catalog anchors and one lens model per lens group.
3. Match each frame to the panorama's own stars. This is the step that matters to the eye, because the panorama can deviate from the true sky.
4. Correct the frame locally only when held-out stars show an improvement.
5. Measure the held-out stars and set the status.

The mapping is composed once, from the panorama pixel to the sky to the frame pixel. The original frame is therefore resampled once, as the [plan](../../../astro_mosaic_python_first_architecture_en.md#32-invariants) requires.

### 5.3 Acceptance limits

Offsets are measured in panorama pixels, between held-out frame stars and the panorama's own stars. A small catalog residual is not enough, because it does not prove that the frame lands on the panorama.

Starting values: *Aligned* at a median of at most 1 px and a P95 of at most 3 px, with check stars spread over the covered area. The spike measured the panorama only, so frames of R11.1 have to confirm them.

### 5.4 Output

- The first version reuses the transparent 16-bit photo TIFF of [ADR-0028](../../adr/0028-transparent-photo-tiff.md), at the panorama's size.
- Each frame keeps its own tone setting. A linear frame needs one, or its layer looks black in a photo editor.
- One layered file is a later step. `psdtags` is a candidate ([review](../../starligner-review.md#what-to-take-from-it)).

### 5.5 H-alpha blend

The owner asked for this on 2026-12-25: H-alpha goes into the red channel with an adjustable percentage. This section was rewritten on 2026-12-27 after the [trial](#62-h-alpha-trial-2026-12-27). The first version compared the red of the H-alpha frame with the red of the panorama.

**Step 1: get the H-alpha light out of each frame.** A color camera behind an H-alpha filter also records stars, the Milky Way and sky glow. Two pictures show that other light: the green of the same frame, with the same sky glow and lens falloff, and the red of the color picture, with the color of the stars. Both are taken off, in linear light:

```text
E = H_red - k * H_green - g * R - (offset + plane)
```

- `R` is the red of the blended color picture, before the tone.
- `k`, `g`, the offset and the plane are fitted per frame on its sky, with bright red areas left out of the fit. `k` was 0.93 and 0.61 in the two frames of the trial, so it cannot be a constant.
- The fit uses the whole H-alpha frame, never the visible part. On a crop of the same frames `k` came out as 1.30 and 0.05, so a fit per view would change the picture with every pan.
- With a duoband filter (H-alpha and O III), as in the trial, green also holds nebula light. Taking it off costs red, unevenly between nebulae ([Section 6.2](#62-h-alpha-trial-2026-12-27)). The formula still gives the best ratio of nebula to noise. The result is a picture, not a measurement of H-alpha.
- The plane is the most flexible surface allowed. A freer one could remove large faint nebulae such as Barnard's Loop.

**Other cases**

| Case | What is taken off | Limit |
| --- | --- | --- |
| Color frame, ordinary project | Own green and color red | The normal case |
| Color frame on a finished panorama | Own green only, because the panorama's red has an unknown tone curve | Leaves about half of the red of the stars, and more red in dense star clouds |
| Mono frame, or a filter without green light | Color red, with a radial falloff added to the plane | On a finished panorama this needs the level control of the first version |

**Step 2: join the frames.** Each frame goes through step 1 first. Then the layers are brought to one brightness and merged with soft edges into a single H-alpha layer.

- The brightness ratio comes from the area that the H-alpha frames share. The exposure times do not give it: the trial measured about 1.0 (0.86 to 1.12, depending on the fit) for exposures of 1,200 and 900 s. The stacking program has probably changed the brightness.
- Without a shared area the ratio starts at 1, and the user can change it with the panel's photo EV.
- The present *Standard* brightness match is not a substitute. It matches the sky, not the H-alpha light.

**Step 3: add it to red.**

```text
x  = gain * strength * w * max(0, E - threshold)
R' = R + (white - R) * (1 - exp(-x))      where R < white
G' = G
B' = B
```

- `strength` is the percentage, from 0 to 100%. At 0% the output equals the input exactly.
- `gain` turns the percentage into a useful range. It is fixed when the layer is made, from the brightness of the layer itself, and does not depend on the view.
- `white` is the white level of the tone, or 1 for stored values. Red approaches it but never passes it, and it never falls. A plain sum clipped in the cores of M8 and M17.
- `threshold` keeps faint noise out. It is measured on a slightly smoothed layer.
- `w` runs from 0 to 1. It is zero on the ground, in the masked parts of the H-alpha frames and outside them, and fades in at their edges. In *Sky + Ground* it also follows the ground weight.

**Where it happens**

| Case | Values | Place |
| --- | --- | --- |
| Ordinary project | Linear light | After *Auto color* and *Neutral shadows*, before levels and stretch. The levels are measured without H-alpha, so moving *Strength* does not change the rest of the picture. |
| Finished panorama | The stored values of the file | On the finished picture. A pixel without H-alpha keeps its exact value. |

The linear cube of a FITS photo stays free of H-alpha. The layer can be stored as its own extension.

**Stars.** The stars of the picture come from the color frames. Nothing removes, shrinks or replaces them, and their green and blue never change. The only question is how much star light is left in the H-alpha layer, because that would turn stars red.

- Step 1 brings the typical star close to zero in one frame of the trial and leaves about 40% in the other. Single stars scatter widely around that.
- A star step therefore cleans the layer: a pixel that stands out from the median of its surroundings by more than 3 sigma takes that median. It acts only where the color picture has a star as well, so small bright knots of a nebula stay.
- The window is 7 pixels of the H-alpha frame (2.8' at 50 mm), turned into output pixels by the scale of the grid. A window fixed in output pixels would treat the preview and the export differently.
- Lowering `w` on stars, as in the first version, cut holes into the nebulae and was dropped.

**Masks.** An H-alpha frame needs its own sky mask. Both frames of the trial contain blurred trees that the color panorama does not have.

**Preview.** The merged layer is kept ready, so moving a control changes only step 3. The layer goes through the preview process of [ADR-0048](../../adr/0048-saved-steps-and-preview-worker.md) and is saved like other steps. The CPU result is the reference. The GPU viewer must show the same formula; the GPU export of [ADR-0051](../../adr/0051-optional-gpu-export.md) stays off for projects with H-alpha until it is checked against the CPU.

## 6. Stages

| Stage | Content | Result |
| --- | --- | --- |
| **R11.0 Spike** | Throwaway code. Export a mosaic of `pano16` and `panaroma1`, remove its WCS and recover the position from the stars alone. The true mapping is known, so the error can be measured everywhere. Then try one panorama from PTGui. | Go or no-go for approach A, and measured limits |
| **R11.2a H-alpha in a mosaic project** (approved as the next stage) | Panels marked as H-alpha, landscape and portrait frames in one lens group ([Q-088](../../../questions_open_topics.md#q-088---landscape-and-portrait-frames-of-one-lens-do-not-link)), the blend of [Section 5.5](#55-h-alpha-blend) with its controls, preview, CLI and export. | H-alpha in the red channel without a photo editor, from the original frames |
| **R11.1 Known panorama** | Reference with a WCS, frames placed on it, layer export, CLI and desktop. | Useful for panoramas exported by AstroMosaic |
| **R11.2b H-alpha on a finished panorama** | The same blend on a panorama of R11.1 or R11.3, in stored values. | H-alpha on an edited picture |
| **R11.3 Any panorama** | The solving of [Section 5.1](#51-placing-the-panorama-on-the-sky), PNG, JPG and 8-bit TIFF for the reference only. | The Starligner use case |
| **R11.4 Review** | Blink, check star offsets, status table. | Useful for ordinary mosaics too |
| **R11.5 Layered file** | One file with named layers, if the trial of the format succeeds. | Optional |

The spike comes first because it decides whether approach A holds. R11.1, R11.2 and R11.4 would be useful even if it fails.

**Why R11.2a comes first (approved by the owner on 2026-12-27):** the owner has a real set for it, the present Align already places the frames, and it needs no new output grid and no solver. R11.2b then reuses its formula. The earlier order had R11.1 before any H-alpha.

### 6.1 Spike result (2026-12-25)

**Go for approach A**, with the limits below. The code was throwaway; it and its test panoramas were deleted after the measurement.

**Method.** `pano16` (5 panels) and `panaroma1` (23 panels) were anchored and exported in several projections. The solver got only the detected stars, without projection, scale, position or lens. It searched star patterns in patches at many scales, extended the first good patch over the sky with a local map, and fitted eight projections. The true mapping came from the WCS of the export.

**Recovered mapping against the true one**, projection only, in panorama pixels over the supported sky. All figures come from one run of the final code.

| Panorama | Size | Projection found | Median / P95 | Supported sky |
| --- | --- | --- | --- | --- |
| `pano16` Mercator, 41″/px | 21507 × 6617 | Mercator | 0.48 / 0.89 | 100% |
| `pano16` Mercator, 80″/px | 10959 × 3374 | Mercator | 0.22 / 0.34 | 99% |
| The same with ground, as 8-bit JPEG | 10959 × 3374 | Mercator | 0.26 / 0.40 | 91% |
| `pano16` equirectangular, 80″/px | 10959 × 2672 | Equirectangular | 0.13 / 0.20 | 82% |
| `pano16` equal-area zenithal, 80″/px | 5213 × 7234 | Equal-area zenithal | 0.20 / 0.64 | 76% |
| `panaroma1` equal-area zenithal, 34″/px | 16294 × 16766 | Equal-area zenithal | 0.18 / 0.41 | 98% |
| `panaroma1` stereographic, 68″/px | 11045 × 11600 | Stereographic | 0.16 / 0.37 | 82% |
| `panaroma1` equirectangular, 68″/px, 360° wide | 19057 × 4822 | Equirectangular | 0.20 / 0.29 | 58% |
| `pano16` Panini, 80″/px | 17517 × 9663 | not solved | | |
| `panaroma1` Mercator, 68″/px, 360° wide | 19057 × 14974 | not solved | | |

The second-best projection missed by 14 to 161 px in the median, so the choice was clear each time. A solution took 9 to 33 s, plus 12 to 82 s for the star detection. The search depends on timing: an earlier run found other first patches, with the same projections and errors of the same size, but the supported sky of the stereographic image was 98% instead of 82%.

**Displacement.** On stars that the fit did not see, the smooth displacement lowered the median from 0.20-0.61 to 0.13-0.32 px and the P95 from 0.7-2.0 to 0.4-1.0 px. Against the true grid it was worse than the projection alone: P95 0.7-3.1 px, and on the full-size `pano16` 3.06 px, over the 3 px limit. Two effects add up. The real panels lie up to 2 px (P95) from their own grid, and the displacement follows them, as it should. It also overshoots where stars are sparse:

| Ten matched stars within | P95 against the true grid |
| --- | --- |
| 0.04 rad (2.3°) | 0.4-1.7 px |
| 0.06-0.12 rad (3.4-6.9°) | 1.1-8.3 px |

The spike counted sky as supported up to 0.12 rad, which is too generous for the displacement.

**Stitching errors.** The real star positions of both full-size exports were shifted by a known smooth error of up to 12 px and a 7 px step at a seam. Both were solved. Held-out stars went from 6.9 / 14.1 px to 0.39 / 1.14 px on `pano16`, and from 7.4 / 12.7 px to 0.26 / 0.96 px on `panaroma1`. The mapping missed the shifted grid by 0.75 / 2.55 and 0.49 / 1.80 px. An earlier run gave 3.11 px P95 on `pano16`, so this case sits at the limit.

**Wrong input.** One mirrored and one random star field of each set gave no solution, in 1,500 to 2,100 patch searches each.

**What R11.3 has to add**

- A wide Panini image and a Mercator image that reaches the pole were not solved. On Mercator the patterns were found, but the solution did not spread over a scale that changes 16 times. On Panini no pattern was found. Choosing stars by local noise instead of brightness did not help; the cause is not established.
- One good first patch is not enough: several of them did not spread. The solver must try the next one, and also undo a horizontal stretch for equirectangular images (needed on `panaroma1`).
- Use the displacement only close to matched stars, and fade it to the projection beyond about 2.3°. In sparse areas it missed by up to 12 px.
- Join the left and right edge of a 360° image. The spike solved one such image but treated its edges as unrelated.

**Not tested:** a panorama from another program, noise or star reduction, any other set, and placing a frame on the solved panorama. The search was tuned on the same two sets, so these figures are not an independent test. The panels and the solver use the same star catalog.

### 6.2 H-alpha trial (2026-12-27)

**Data.** The owner's set from Bolu, one camera (Nikon Z6 II) and one 50 mm lens: two color stacks and two stacks through a duoband filter for H-alpha and O III (1,200 and 900 s), all 16-bit TIFFs from Sequator. This document calls the filtered frames H-alpha frames. The owner later added one camera RAW frame of 120 s through the same filter, probably one of the exposures in the first stack. The file dates put the first H-alpha frame in the same night as the color frames and the second one in the next night. The folder also holds a panorama of the color frames joined in Photoshop and later edits of it.

**Method.** Throwaway scripts on the present code. The four frames were aligned in one project. Each band was drawn on the same grid at 60″/px in linear light, and the blend was tried outside the program. Nothing in the program changed. The first H-alpha frame is a landscape frame, so a copy turned by 90° was used ([Q-088](../../../questions_open_topics.md#q-088---landscape-and-portrait-frames-of-one-lens-do-not-link)). Its trees were cut off by hand, because *Auto masks* found none in the copy.

**Alignment.** All four frames landed in one anchored sky. The links between color and H-alpha frames left 0.45 to 0.85 px in the median and 1.4 to 2.4 px at P95, in frame pixels. These stars were used by the fit, so this is not yet the test of [Section 5.3](#53-acceptance-limits). Without the turned copy, the landscape frame stayed unplaced.

**Getting H-alpha out of the frame.** Values are red in linear light, times 10,000, on the sky that the color picture also covers. *Leftover* is the range of the median residual away from the Milky Way, from the center to the corner of the frame; zero is ideal. The bulge of the Milky Way and the star cloud M24 are controls: they are mostly star light.

| Method, frame 1 | Noise | Leftover | M17 | Bulge | M24 |
| --- | --- | --- | --- | --- | --- |
| Color red + plane (first version) | 23.3 | -14 to +18 | 1803 | -37 | 223 |
| Color red + plane + radial falloff | 11.1 | -11 to +1 | 1796 | 124 | 235 |
| Own green + plane | 8.1 | -9 to +1 | 1599 | 242 | 198 |
| **Own green + color red + plane** | 8.3 | -9 to +2 | 1612 | 145 | 183 |

| Method, frame 2 | Noise | Leftover | Sh2-27 | Star field in Ophiuchus |
| --- | --- | --- | --- | --- |
| Color red + plane (first version) | 21.2 | -19 to +14 | 43 | 11 |
| Color red + plane + radial falloff | 6.5 | -1 to +4 | 42 | 15 |
| Own green + plane | 7.7 | -7 to +3 | 52 | 16 |
| **Own green + color red + plane** | 7.5 | -6 to +3 | 51 | 14 |

Median share of a star's red that stays in the layer, for stars that are not bright enough to clip:

| Method | Frame 1 (4,712 stars) | Frame 2 (1,705 stars) |
| --- | --- | --- |
| Color red + plane (first version) | -85% | 27% |
| Color red + plane + radial falloff | 9% | 79% |
| Own green + plane | 45% | 63% |
| **Own green + color red + plane** | **-4%** | 38% |

- With the first version, leftover falloff reaches almost half the brightness of the large faint nebula Sh2-27. In frame 1 it takes off too much from stars and turns the dark dust lanes red.
- Own green removes glow and falloff but too little star light. With color red added, the nebulae keep their brightness, and the bulge and the stars lose a good part of the false red.
- The result is not free of star light: the bulge is still pinker than before, and frame 2 keeps 38% of its star red. How much of the red in the bulge and in M24 is real H-alpha is not established.

**Full resolution.** Two fields of 20° × 20° at 24″/px, close to the pixel scale of the frames, with a fit on each field. *Star red left* is the share of a star's red in the frame that stays in the layer.

| Star step | Frame 1: median, 90% within | Frame 2: median, 90% within | Nebula light kept (M8, M20, M17, M16) |
| --- | --- | --- | --- |
| None | -0.06, 1.51 | 0.42, 0.79 | 1.00, 1.00, 1.00, 1.00 |
| 2.8', everywhere | -0.04, 0.82 | 0.18, 0.56 | 1.00, 0.95, 0.96, 0.98 |
| **2.8', only on stars of the color picture** | -0.04, 0.84 | 0.19, 0.57 | 1.01, 1.00, 0.99, 0.99 |
| 5.2', only on stars of the color picture | -0.03, 0.64 | 0.13, 0.52 | 1.01, 0.91, 0.94, 0.98 |

The step at 2.8' halves the scatter of frame 1 and costs almost no nebula light. Larger windows gain little and start to eat small nebulae. The typical star counts for little here; single stars can still keep a visible part of their red.

**Camera RAW and the duoband filter.** The RAW frame linked with the first stack at 0.14 px median and 0.34 px P95 (1,750 stars, used by the fit), without any special handling. Both files are landscape frames. One 120 s exposure already shows M8, M17, M20 and M16 clearly. In its camera channels green is 0.34 to 0.52 of red in the nebulae, 0.84 in M24 and about 1.05 in stars. Nebula over noise, with the sRGB path of the program:

| Taken off the red | M8 | M20 | M17 | M16 | Share of nebula red kept |
| --- | --- | --- | --- | --- | --- |
| Stack: color red only | 133 | 64 | 90 | 56 | 0.87 to 0.94 |
| **Stack: own green + color red** | 150 | 87 | 101 | 71 | 0.77 to 0.87 |
| Stack: own blue + color red | 86 | 66 | 61 | 48 | 0.48 to 0.72 |
| **RAW, 120 s: own green + color red** | 98 | 59 | 72 | 46 | 0.76 to 0.90 |

- The formula stays the best choice, for RAW as well. RAW needs no way of its own: `k` was 1.70 for RAW and 1.30 for the stack on the same field, and the fit finds it.
- The price is nebula red: M8 and M17 lose about a quarter, M16 and M20 about an eighth. These figures come from the fit on this field, with `k` = 1.30. The fit on the whole frame gave 0.93, so the loss in the program should be smaller; it was not measured. Targets rich in O III may lose more; none was tried.
- How much of the green in the nebulae is O III and how much is leakage or other light was not separated.

**By eye** (lead session only): M8, M16, M17, M20, the nebulae near Antares and Sh2-27 appear clearly, without visible frame edges. The dust lanes stay dark with the revised formula and turn red with the first one. An earlier picture with a mask on the stars had visible holes in the nebulae.

**Not tested:** the Photoshop panorama, a mono H-alpha frame, a filter for H-alpha alone, a target rich in O III, the full frames at full resolution, *Sky + Ground*, *Neutral shadows* together with the blend, held-out stars, and any second set. The strength in the pictures was chosen by hand.

## 7. Acceptance and impact

**Acceptance (real data only)**

- *Known truth:* on the stripped exports of `pano16` and `panaroma1`, the recovered mapping differs from the true one by at most 1 px median and 3 px P95 over the supported sky.
- *External panorama:* original panels placed on a PTGui panorama of the same set meet the limits of [Section 5.3](#53-acceptance-limits).
- *H-alpha:* one real H-alpha set lands on its color panorama, confirmed by the owner with Blink.
- *H-alpha in a mosaic project:* the four original Bolu frames, including the landscape one, align in one project without a turned copy, and held-out stars between color and H-alpha frames meet the limits of [Section 5.3](#53-acceptance-limits).
- *Color picture untouched:* marking a panel as H-alpha does not change the color render, its brightness match or *Auto color*.
- *Blend, exact:* at 0% the output has the exact values of the picture without H-alpha. At any strength, green, blue and the ground keep theirs before the tone, and red never falls or passes white because of the blend.
- *Blend, by eye:* on the same set the owner sees no frame edges, no holes or rings around stars and no red cast in empty sky.
- *Wrong pairs:* frames of another sky area are never reported as *Aligned* or *Check*.
- *No regression:* existing projects give identical alignment reports and exports.
- *Resources:* a large panorama stays within the working memory budget and can be cancelled.

**Data.** The Bolu set (2026-12-27) serves R11.2a. Its Photoshop panorama is a candidate for R11.2b and for the external panorama of R11.3; it was not tried yet. Its projection is unknown, and it covers only two frames. A PTGui panorama of `pano16` or `panaroma1` is still needed for the acceptance above, and a mono H-alpha frame for the fallback.

**Impact on the project**

| Area | Change |
| --- | --- |
| Project file | A new manifest version for H-alpha panels and settings, and another for a reference panorama. The newest version is 25 today. Projects without them stay as they are. |
| Geometry | A new kind of output grid. The GPU viewer must show the same mapping as the CPU, or use the CPU preview for these projects. |
| Photometry | The H-alpha blend is a new step used only by projects with H-alpha frames. These frames stay out of the brightness match and of *Auto color*. |
| Alignment | Landscape and portrait frames of one lens link together. Results of projects with one orientation must not change. |
| Star detection | A channel choice, only needed for filters without green light. The default stays green, so existing results do not change. |
| Export and preview | The blend has to give the same file from the ordinary export, the export in four processes ([ADR-0053](../../adr/0053-export-in-processes.md)) and the preview. The FITS photo keeps its linear cube. |
| Sky + Ground | Not used with a finished panorama. In an ordinary project H-alpha goes into the sky only. |
| Records | [ADR-0056](../../adr/0056-halpha-layer.md) for the H-alpha layer. An ADR for the reference panorama comes with R11.1. |

**Risks**

| Risk | Answer |
| --- | --- |
| An edited panorama has too few or distorted stars: noise reduction, star reduction, saturation | The spike solved an 8-bit JPEG with ground, not a panorama with noise or star reduction; R11.3 tests that. If the panorama cannot be placed, say so and stop. |
| H-alpha frames show few stars | Place the frame through its lens group and the catalog, then check on the shared stars. Too few check stars give *Check* or *Not aligned*. |
| Sky glow of another color than the stars leaves stars or a gradient in the H-alpha layer | `k`, `g` and the plane per frame, the *Star light* control, a noise threshold and *Show H-alpha only*. |
| Own green holds O III with a duoband filter, so O III-rich nebulae lose red | Recorded with the measured loss. A set with such a target decides whether *Star light* is enough. |
| The H-alpha set of one owner and one filter shapes the defaults | Defaults are named as such, and a second set is asked for before the feature leaves beta. |
| Untracked panels stitched by the ground, so the sky itself is broken at the seams | Reported through the local residuals. Following seams is a later decision. |
| Telephoto frames under 8° | Need ASTAP, as today. |

## 8. Connection to stacking

The owner expects stacking support to come ([Q-080](../../../questions_open_topics.md#q-080---stacking-support)). This draft does not design it. It keeps one connection open.

The result of placing a frame is a self-contained record: the mapping from the output grid to the frame, the valid area and the measured quality. This feature writes each record as its own layer. A stacker would read several records on the same grid and combine them.

The order matters in practice, because H-alpha frames are usually stacked before they are placed. Until AstroMosaic stacks, the user stacks elsewhere and adds the result as one frame. Stacking software may warp the frames in a way that no lens model describes; the [plan](../../core_base_update.md#13-risks) already lists that risk.

## 9. Open questions for the owner

1. Is approach A right, starting with the spike?
2. Which comes first, this feature or stacking?
3. Can you supply a PTGui panorama of `pano16` or `panaroma1`? The H-alpha set arrived on 2026-12-27.
4. Are the blended panorama and separate TIFF layers enough for the first version, or is one layered file a must?
5. Should the H-alpha blend come first in ordinary mosaic projects, with H-alpha panels beside the color panels (R11.2a)? **Answered: yes (2026-12-27).**
