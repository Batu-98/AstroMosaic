# Align frames to a finished panorama

**Status: approved by the owner on 2026-12-25** as stage [R11](../../core_base_update.md#r11--finished-panorama-as-a-reference). The spike of [Section 6.1](#61-spike-result-2026-12-25) supports the approach; a panorama from another program is still untested. The owner asked for this design after the [Starligner review](../../starligner-review.md). Tracked in [Q-079](../../../questions_open_topics.md#q-079---align-frames-to-a-finished-panorama).

## 1. Intent

A nightscape photographer often has a finished panorama, stitched in PTGui or another program and already edited. Later they want to add frames to it: H-alpha frames of the same sky, or a deeper exposure of one region. Moving and rotating a layer by hand fails, because every lens bends the sky differently and the panorama has a projection of its own.

AstroMosaic would place each frame on that panorama by the stars. It would then add H-alpha to the panorama's red channel with an adjustable percentage, or write each frame as a layer of exactly the same size for a photo editor.

**Goals**

- Use a finished panorama as a fixed reference. It is never changed.
- Place each frame by its stars, and measure the result on stars that the fit did not use.
- Add H-alpha to the red channel with an adjustable strength and a live preview.
- Write the blended panorama, each frame as a transparent layer with the panorama's pixel size, or both.
- Work in the desktop and the CLI.

**Non-goals for the first version**

- Blending other filters, such as O III, or adding H-alpha to the blue channel.
- Matching the brightness of ordinary color frames to the panorama. An edited panorama has no known tone curve. Only the H-alpha blend matches a level, with a control for the user.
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
- **H-alpha in the red channel is not seen today.** Star detection uses only the green channel of RGB files (`astrometry_pixels` in `astrometry/stars.py`). A frame with its signal in red needs another choice of channel.
- **Input formats.** Panels must be FITS, XISF, camera RAW, or TIFF with 16-bit integer or float32 samples. There is no PNG or JPG reader, and 8-bit TIFF is refused.

## 3. Approaches

| | How it works | Trade-off |
| --- | --- | --- |
| **A. Put the panorama on the sky (recommended)** | Find the sky position of every part of the panorama with the star catalog. Place each frame on the sky with the existing Align, then refine it on the panorama's own stars. | Reuses the lens model, the catalog and the renderer. Works for many frames at once and gives stacking a common grid. Solving an unknown panorama is new and is the main risk. |
| B. Warp each frame directly onto the panorama | Match star patterns between the frame and the panorama, then fit a flexible 2D warp. | Needs no catalog. Uses little of the existing code. Weak where few stars are shared, which is common for H-alpha. The warp can bend freely where it has no stars. |
| C. Build everything in AstroMosaic | Add the H-alpha frames to the project of the original panels and export each band on the same grid. | Close to what [per-band output](../../phase-5c.md) does today. Does not help with a panorama from another program or with one that is already edited. |

**Recommendation: A.** B stays the fallback if the spike in [Section 6](#6-stages) fails. C needs no new stage; its use with aligned nightscape projects should be checked and described in the guide.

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
  Strength        [=======|-----]  55 %
  H-alpha level   [=====|-------]  auto
  Noise threshold [==|----------]  low
  [x] Protect stars
```

6. **Export.** *Blended panorama*, *Layers* or both. The blended panorama is a new 16-bit TIFF with the size and color profile of the original. Layers are one transparent 16-bit TIFF per frame, with the panorama's exact width and height, so they stack in a photo editor without moving.

```text
astromosaic panorama create Panorama.tif Ha_*.tif -o MilkyWay-Ha.astromosaic
astromosaic align MilkyWay-Ha.astromosaic --save
astromosaic panorama export MilkyWay-Ha.astromosaic --halpha-strength 55 -o MilkyWay-Ha.tif
astromosaic panorama export-layers MilkyWay-Ha.astromosaic -o layers/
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
3. **Place by geometry only.** The panorama's brightness is edited, so it plays no part in the placement. Only the H-alpha blend reads its red level ([Section 5.5](#55-h-alpha-blend)).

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

The owner asked for this on 2026-12-25: H-alpha goes into the red channel of the panorama with an adjustable percentage.

For each pixel of the panorama:

```text
R' = R + strength * w * max(0, H - R - threshold)
G' = G
B' = B
```

- `R`, `G`, `B` are the panorama's own stored values, not linear light. The result then matches what the user sees, and a pixel without added H-alpha keeps its exact value.
- `H` is the H-alpha signal after level matching: the red channel of a color frame, or the only channel of a mono frame.
- `strength` is the percentage, from 0 to 100%. At 0% the output equals the panorama. Even at 100% red never exceeds the brighter of `R` and `H`, so the blend cannot clip.
- `threshold` keeps faint noise out.
- `w` runs from 0 to 1. It is zero on the ground and outside the H-alpha frames, and fades in at the frame edges so that they do not show.

Only brighter H-alpha is added. Stars are often smaller in H-alpha, and a plain mix of the two images would darken a ring around them.

**Level matching.** The panorama is edited, so its red channel has an unknown tone curve, and H-alpha has its own sky brightness and gradient. The program proposes a start value from the sky they share: an offset, a gain and a plane for the gradient, fitted without the bright nebulae. A more flexible surface is avoided because it could remove large faint nebulae such as Barnard's Loop. The user corrects the result with *H-alpha level*. An automatic match will not be right for every edited panorama.

**Stars.** After the gain, bright stars in H-alpha can exceed the panorama's red and gain a red rim. *Protect stars* lowers `w` on the detected stars and is on by default.

**Several H-alpha frames.** They are first merged into one H-alpha layer on the panorama's grid and then blended once. Blending them one after another would show their overlaps.

**Preview.** The merged H-alpha layer and the panorama are kept ready, so moving a control changes only the formula. The CPU result is the reference for the export.

## 6. Stages

| Stage | Content | Result |
| --- | --- | --- |
| **R11.0 Spike** | Throwaway code. Export a mosaic of `pano16` and `panaroma1`, remove its WCS and recover the position from the stars alone. The true mapping is known, so the error can be measured everywhere. Then try one panorama from PTGui. | Go or no-go for approach A, and measured limits |
| **R11.1 Known panorama** | Reference with a WCS, frames placed on it, layer export, CLI and desktop. | Useful for panoramas exported by AstroMosaic |
| **R11.2 H-alpha blend** | The blend of [Section 5.5](#55-h-alpha-blend) with its controls, preview and export. Reads H-alpha from the red channel. | H-alpha in the red channel without a photo editor |
| **R11.3 Any panorama** | The solving of [Section 5.1](#51-placing-the-panorama-on-the-sky), PNG, JPG and 8-bit TIFF for the reference only. | The Starligner use case |
| **R11.4 Review** | Blink, check star offsets, status table. | Useful for ordinary mosaics too |
| **R11.5 Layered file** | One file with named layers, if the trial of the format succeeds. | Optional |

The spike comes first because it decides whether approach A holds. R11.1, R11.2 and R11.4 would be useful even if it fails.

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

## 7. Acceptance and impact

**Acceptance (real data only)**

- *Known truth:* on the stripped exports of `pano16` and `panaroma1`, the recovered mapping differs from the true one by at most 1 px median and 3 px P95 over the supported sky.
- *External panorama:* original panels placed on a PTGui panorama of the same set meet the limits of [Section 5.3](#53-acceptance-limits).
- *H-alpha:* one real H-alpha set lands on its color panorama, confirmed by the owner with Blink.
- *Blend, exact:* at 0% the output has the panorama's exact values. At any strength, green, blue and the ground keep theirs, and red never falls.
- *Blend, by eye:* on the same set the owner sees no frame edges, no dark or red rings around stars and no red cast in empty sky.
- *Wrong pairs:* frames of another sky area are never reported as *Aligned* or *Check*.
- *No regression:* existing projects give identical alignment reports and exports.
- *Resources:* a large panorama stays within the working memory budget and can be cancelled.

**Data that is missing.** The listed local sets hold no panorama from another program and no H-alpha frames. The H-alpha set with its color panorama is needed to tune and accept R11.2, and the external panorama to accept R11.3. The spike can start without them.

**Impact on the project**

| Area | Change |
| --- | --- |
| Project file | A new manifest version with a reference panorama. Projects without one stay as they are. |
| Geometry | A new kind of output grid. The GPU viewer must show the same mapping as the CPU, or use the CPU preview for these projects. |
| Photometry | The H-alpha blend is a new step used only by these projects. |
| Star detection | A channel choice. The default stays green, so existing results do not change. |
| Sky + Ground | Not used in these projects. |
| Records | An ADR for the reference panorama, and stage R11 in the plan, after approval. |

**Risks**

| Risk | Answer |
| --- | --- |
| An edited panorama has too few or distorted stars: noise reduction, star reduction, saturation | The spike solved an 8-bit JPEG with ground, not a panorama with noise or star reduction; R11.3 tests that. If the panorama cannot be placed, say so and stop. |
| H-alpha frames show few stars | Place the frame through its lens group and the catalog, then check on the shared stars. Too few check stars give *Check* or *Not aligned*. |
| The automatic H-alpha level does not suit an edited panorama, or its gradient turns empty sky red | A level control, a noise threshold and a live preview. Tested on the real set before the defaults are fixed. |
| Untracked panels stitched by the ground, so the sky itself is broken at the seams | Reported through the local residuals. Following seams is a later decision. |
| Telephoto frames under 8° | Need ASTAP, as today. |

## 8. Connection to stacking

The owner expects stacking support to come ([Q-080](../../../questions_open_topics.md#q-080---stacking-support)). This draft does not design it. It keeps one connection open.

The result of placing a frame is a self-contained record: the mapping from the output grid to the frame, the valid area and the measured quality. This feature writes each record as its own layer. A stacker would read several records on the same grid and combine them.

The order matters in practice, because H-alpha frames are usually stacked before they are placed. Until AstroMosaic stacks, the user stacks elsewhere and adds the result as one frame. Stacking software may warp the frames in a way that no lens model describes; the [plan](../../core_base_update.md#13-risks) already lists that risk.

## 9. Open questions for the owner

1. Is approach A right, starting with the spike?
2. Which comes first, this feature or stacking?
3. Can you supply a PTGui panorama of `pano16` or `panaroma1`, and one H-alpha set with its color panorama?
4. Are the blended panorama and separate TIFF layers enough for the first version, or is one layered file a must?
5. Should the same H-alpha blend later work in ordinary mosaic projects, with H-alpha panels beside the color panels?
