# Questions and Open Topics

This register tracks unresolved decisions, problems, and risks. It is not a work log. Read it at the start of each development session and update it when evidence changes.

## Tracking Rules

- IDs are stable and increasing: `Q-001`, `Q-002`, and so on. Never reuse an ID.
- Status: `Open`, `Investigating`, `Blocked`, `Deferred`, or `Resolved`.
- Priority: `P0` = immediate correctness/data-loss blocker; `P1` = required before an identified gate; `P2` = planned improvement or later decision.
- Record the affected action or phase. Priority alone does not block all development.
- The agent resolves technical questions through investigation. Ask the owner only when a product preference or missing authority is actually needed.
- Keep resolved entries with a dated resolution and evidence. A deferred entry must name its revisit trigger.
- Use the fields below for new entries; omit no closure condition. Keep details concise and link larger evidence separately.

## Active Topics

### Q-090 - Starless copies of H-alpha frames

- **Status / priority:** Open / P3; one network tried, no overall gain: better on bright stars, loses nebula cores
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** The H-alpha blend, stage R11.2a or after it.
- **Impact and evidence:** The owner asked whether the stars could be removed from the H-alpha frame with a program such as StarNet2 before the blend. By reasoning (one network was then measured, see below):
  - It should leave fewer red stars than the planned star step.
  - It does not replace the fit. Sky glow, lens falloff and the unresolved star light of the bulge and M24 stay in a starless frame.
  - Align needs the stars, so the original frame has to stay in the project and the starless file can only be a second source for the light.
  - The color red in the formula still has stars. Taken off a starless frame it would leave dark holes, so it has to be starless or smoothed too.
  - A star remover can take small bright knots of a nebula for stars.
- **License:** The StarNet2 agreement (revision 2026-09-07) lets other applications run the installed CLI as a separate process, if they name it, show its terms and get the user's acceptance. It forbids bundling. Section 5 also forbids using the program or its output to develop, test or improve other software. The lead ran it once on a copy of an H-alpha frame before reading this, then deleted the output without measuring or viewing it. StarXTerminator of the RC Astro CLI is not licensed on the owner's workstation, and its terms were not checked for this use.
- **DeepStarRemoval (read on 2026-12-27, not installed or tried):** A free [PixInsight process](https://www.deepskycolors.com/pixinsight/deepstarremoval/) by Deep Sky Colors. It takes linear and stretched data, color and mono, and writes the starless picture and the stars. It has an option for more tile overlap and repairs dark or gray fills around large stars. The page gives no software license, so neither a permission nor a ban on tests was found; the site's general terms limit commercial and competing use. The same tool is part of [DSPX](https://www.deepskycolors.com/apps/dspx/), a separate paid program in beta (US$39.95, 30-day trial) that can run Python scripts without a window. Its pages say nothing about being called by other software.
- **starreduction and Starrem2k13 (code read on 2026-12-27):** The owner named [starreduction](https://github.com/code2k13/starreduction), which is archived; its author points to [Starrem2k13](https://github.com/code2k13/starrem2k13). Both have the MIT license, which allows tests, changes and redistribution with the notice. The programs themselves do not fit: they reduce every channel to 8 bits, resize each tile several times, which softens it, and join tiles of 512 px without overlap. One 8-bit step at the sky level of the owner's frame is about 0.0007 in linear light, as large as the noise of the trial and a seventh of the brightness of Sh2-27. The model was trained on three base images. The model file of Starrem2k13 is a 2.6 MB ONNX network that takes float values, so it can be run without these losses.
- **Trial of the Starrem2k13 network (2026-12-27, throwaway code, float values, tiles with 64 px overlap):** On the author's own sample the result agrees with the author's output (correlation 0.999 on one tile). On the two trial fields of the Bolu set at 24 arcsec/px the red and green of the H-alpha frame and the red of the color picture were all made starless; `k` and `g` stayed as fitted before. Star residue is the share of a star's H-alpha frame light that is left in the layer (90% of the stars are within the value). Empty sky measured the same way gives 0.53 to 0.57 in frame 1 and 0.45 to 0.48 in frame 2, so the normal stars of frame 1 are a tie. Nebula light is the mean of the layer over the surroundings, as a share of the layer without a star step.

  | | No step | Planned star step | Network, normal tones | Network, tones x0.6 |
  | --- | --- | --- | --- | --- |
  | Frame 1, 7,706 normal stars | 1.51 | 0.84 | 0.82 | 0.86 |
  | Frame 1, 753 bright stars | 1.85 | 0.70 | 0.32 | 0.38 |
  | Frame 2, 2,606 normal stars | 0.79 | 0.57 | 0.80 | 0.76 |
  | Frame 2, 132 bright stars | 0.85 | 0.14 | 0.06 | 0.04 |
  | M8 light | 1 | 1.02 | 0.99 | 1.11 |
  | M20 light | 1 | 0.98 | 0.26 | 0.60 |
  | M17 light | 1 | 0.99 | 0.43 | 0.65 |
  | M16 light | 1 | 0.99 | 0.78 | 1.03 |
  | Sh2-27 light (frame 2, field 54% covered) | 1 | 0.94 | 1.08 | 1.10 |

  The network is better on bright stars only. It dims the bright cores of M20 and M17, and how much depends on the tones it is given; x0.6 was the best of five tones tried on these same nebulae, not an optimum. The loss in the layer is larger than in the frame: the red alone keeps a median of 0.43 (M20) and 0.60 (M17) with normal tones, and 0.93 and 0.92 with x0.6. The layer also takes off `k` times the green, here with the `k` of 1.30 from the crop fit; with the 0.93 of the whole frame the loss is probably smaller. With the color red left as it is, dark holes appear at the stars, as expected (median residue -0.46 and -0.24). One plain core of the processor needs about 1 s for a tile of 512 px, and six processes together are about twice as fast. This says nothing about StarNet2 or other networks.
- **Current assumption:** The first version uses the planned star step, which needs no other program. A starless copy that the user makes comes later as an option.
- **Next action / responsibility:** Owner: decide after the first beta whether red stars, mainly the bright ones, are still a problem. Lead: before any test with the output of a star remover, get its author's written permission or find terms that allow it. The option itself should take any starless file of the same size, whatever program made it.
- **Closure condition:** The owner declines, or the option is planned with a program whose terms allow the tests.

### Q-094 - Later improvements of the H-alpha blend

- **Status / priority:** Deferred / P2; the owner asked on 2026-12-27 to keep this list. Revisit after the owner has judged the first beta with the blend.
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** After stage R11.2a. Nothing here is approved for implementation.
- **Impact and evidence:** A comparison with the usual ways in PixInsight showed what those can do and this blend cannot. It rests on published pages and general knowledge; the same data were not processed in PixInsight. In the order that the lead suggests:
  1. **Sharper match of the stars.** A small lens correction of its own for H-alpha frames, against the faint red dots near their edges ([Q-092](#q-092---h-alpha-frames-drift-from-the-color-frames-toward-their-edges)).
  2. **Less loss of nebula red with a duoband filter.** The green of the frame also holds O III, and taking it off costs M8 and M17 up to a quarter of their red on a test field. Idea: take the share of green from starlight only, or leave the green out where a nebula is found. The same work can give O III to green and blue ([Q-089](#q-089---o-iii-light-of-a-duoband-filter)).
  3. **Mono H-alpha frames.** They are refused today. The design has a formula for them (color red, with a radial falloff added to the plane). A real mono frame is needed for the test.
  4. **Second estimate of the starlight share.** PixInsight users often take the factor from the stars, this blend takes it from the whole sky. Measuring both on the same frame would show a wrong fit and could set *Star light* better.
  5. **Starless copy as a second source.** The user makes it with a program of their choice ([Q-090](#q-090---starless-copies-of-h-alpha-frames)).
  6. **H-alpha as brightness.** An optional share for the lightness of the nebulae, not only for red. Risk: it changes the color of stars and of the Milky Way, so it needs a trial first.
  7. **A little H-alpha in blue.** Hydrogen also shines in H-beta, so a small share in blue gives a pink instead of a pure red. Optional, 0 % by default.
  8. **Blurred trees at the frame edge.** *Auto Sky Mask* misses them on both kinds of H-alpha frames of the Bolu set.
  9. **GPU.** A shader with the same result, for smooth panning and faster exports. Today these projects use the CPU.
- **Current assumption:** The present blend is good enough for wide Milky Way panoramas. Green and blue stay untouched by default in every later version.
- **Next action / responsibility:** Owner: judge the beta and choose from the list. Lead: then measure the chosen point on real data before a plan. A comparison with a PixInsight result of the same frames would help with points 1, 2 and 4; the owner would have to agree to it.
- **Closure condition:** Each point is planned in a stage of its own or declined by the owner.

### Q-093 - Small open points of the H-alpha blend

- **Status / priority:** Open / P3
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** The H-alpha blend, stage R11.2a, and Align of turned frames. Found by the review of the branch.
- **Impact and evidence:**
  1. A missing H-alpha file stops exports that never read it: linear, single-band and photo exports at 0 %. The message does not say that the file is a marked panel, and `project validate` lists it as left out.
  2. A project keeps manifest version 26 after the last mark is removed, when its H-alpha settings differ from the defaults. Older versions then cannot open it.
  3. The export window counts marked panels, also those that the layer leaves out.
  4. The note in the section *H-alpha* says "Measured with the next preview." for previews of the ground or of a single band, which never have the light.
  5. Align tries the other direction for all turned panels together. When one frame was turned left and another right, one keeps an offset of up to twice the lens's center offset.
- **Current assumption:** None of them changes a finished picture without a message, except point 5, for which no real set is known.
- **Next action / responsibility:** Lead: fix 1 to 4 with the next change of the H-alpha code. Measure 5 when a set with both directions is available.
- **Closure condition:** Each point is fixed or declined by the owner.

### Q-092 - H-alpha frames drift from the color frames toward their edges

- **Status / priority:** Open / P3
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** The H-alpha blend, stage R11.2a, and Align of frames taken through a filter.
- **Impact and evidence:** Stars left out of Align show an offset between stack 1 of the Bolu set and its H-alpha frames of 0.67 to 1.03 px median and 3.6 to 4.3 px P95. The limits are 1 and 3 px. It is near zero in the middle and grows to 4 px at the lower and right edges of the RAW frame. The two color stacks agree with each other within 1.1 to 1.2 px P95. At 100 % a few stars there get faint red dots. [Entry](progression.md#2026-12-27-acceptance-of-the-h-alpha-blend-task-9-of-r112a)
- **Current assumption:** All frames share one lens model. Light through a narrow red filter is imaged slightly differently, and refraction near the horizon may add to it. Neither was separated.
- **Next action / responsibility:** Owner: say in the beta whether the dots disturb. Lead: if so, measure a small lens correction of its own for H-alpha frames.
- **Closure condition:** The held-out stars are within the limits, or the owner accepts the present result.

### Q-089 - O III light of a duoband filter

- **Status / priority:** Open / P3
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** The H-alpha blend, stage R11.2a, and a possible later stage.
- **Impact and evidence:** The owner's filter passes H-alpha and O III. The blend uses the green of the filtered frame only to take other light off its red, so O III is not used, and nebulae lose some red: up to a quarter in M8 and M17 and an eighth in M16 and M20 on a test field, probably less with the fit on the whole frame. How much of that green is O III was not separated. [Measurement](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27)
- **Current assumption:** The first version adds H-alpha to red only. It is a picture, not a measurement.
- **Next action / responsibility:** Owner: say after the first beta whether O III should go into green and blue. Lead: then measure it on a target rich in O III.
- **Closure condition:** The owner declines, or a stage for O III is planned.

### Q-087 - Exports shrink panels without a filter

- **Status / priority:** Open, waits for the owner's check / P3
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected workflow:** Every export whose grid is coarser than the panels, by its scale or by its projection.
- **Impact and evidence:** Previews read the cache level that fits the output spacing. Exports always read the original pixels with a bilinear kernel (`pyramid=intent == "preview"` in `pipeline/mosaic.py`), so an export that shrinks the panels skips source pixels, and small stars can change in brightness while the preview looks clean. At the automatic scale the shrink is small in CAR and MER (P95 1.0 to 1.3 source pixels per output pixel) and larger in ZEA (up to 1.8) and CEA (up to 3.8). A coarser output scale adds to it. No export has been compared for visible damage yet. [Report](docs/projection-report.md#33-shrinking-in-an-export)
- **Current assumption:** Exports keep the float64 reference that the owner chose on 2026-11-29. A filter for shrinking is separate from the bicubic and Lanczos kernels, which only change sharpness.
- **Done (2026-12-27):** Measured on `pano16-denoise`: the brightness of stars changes by 14% at half the size and by 35% at a quarter. *Smooth downsizing* in the export window (`--smooth` in the CLI) brings this to 2 to 3%. The size is a choice there too. [Report](docs/projection-report.md#43-check-and-filter-shrinking-exports-q-087), [ADR-0055](docs/adr/0055-smooth-downsizing.md)
- **Next action / responsibility:** Owner: compare a reduced photo with and without the filter in the next beta, and decide whether it should be on by default.
- **Closure condition:** A shrunken photo export matches the averaged reference, or the owner accepts the present result.

### Q-086 - Auto Frame makes very large Panini and Mercator grids

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected workflow:** Auto Frame with the PANINI and MER sky grids.
- **Impact and evidence:** Measured on the saved alignments with full frames and no sky masks. Panini at distance 1 gives 687 megapixels for `pano16` and 4,042 for `panaroma1`, about half of them empty; at distance 0.5 `pano16` becomes 305,554 px wide. Mercator gives 1,155 megapixels for `panaroma1`, which reaches the zenith, against 392 in CAR. The default photo TIFF stops at 268 megapixels (2 GiB, [Q-084](#q-084---output-limit-of-very-large-photo-exports)). Panini is limited to 150 degrees of longitude and 75 degrees of latitude, or 99% of its longitude limit, where it is already stretched many times; Mercator has no latitude limit in `pipeline/framing.py`. [Report](docs/projection-report.md#31-size-of-the-auto-frame-grid)
- **Done (2026-12-27):** Auto Frame crops both grids where the sky is stretched more than 3 times, the owner's choice, and the preview shows the export frame. `panaroma1` falls from 1,155 to 442 megapixels in Mercator and from 4,042 to 360 in Panini, `pano16` from 687 to 219 in Panini.
- **Current assumption:** One limit on the local stretch against the grid center can replace the fixed angles of both grids. [Effect of a limit](docs/projection-report.md#32-effect-of-a-limit-on-the-stretch)
- **Next action / responsibility:** Owner: judge the new frames in the next beta. Still to run: a native-size export and the GPU preview with these grids.
- **Closure condition:** Auto Frame of `pano16` and `panaroma1` in MER and PANINI gives a grid without strongly stretched or mostly empty areas.

### Q-095 - Auto color leaves a bright sky green

- **Status / priority:** Open / P2; reported by the owner's word on 2026-12-27
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected workflow:** *Auto color* in previews and photo exports ([Q-085](#q-085---color-of-the-whole-panorama), [ADR-0054](docs/adr/0054-panorama-color.md)). Not caused by the H-alpha blend; the picture without H-alpha shows it too.
- **Impact and evidence:** Two color frames of the Bolu set (`SHZ_3694.NEF` and `SHZ_3673.NEF`, 60 s, f/2.8, ISO 3200, Nikon Z6 II) under a bright sky. *Auto color* used 924 stars, called the picture 0.61 stop too red and 0.10 stop too blue, and set gains of 1.00, 1.52 and 1.42. The estimated errors are below 0.02 stop. The sky then looks yellow-green. Its median values, each divided by green:

  | Part of the picture | Auto color off: red, blue | Auto color on: red, blue |
  | --- | --- | --- |
  | Top | 1.41, 0.77 | 0.93, 0.72 |
  | Middle | 1.41, 0.74 | 0.93, 0.69 |
  | Low | 1.47, 0.70 | 0.97, 0.65 |

  With *Auto color* on, *Tint* at +25 and +40 did not remove the green in the preview. The trial pictures therefore use *Auto color* off, *Temperature* -70 and *Tint* +10, chosen by eye.
- **Current assumption:** The gains fit the stars, and the color that is left belongs to the sky itself: airglow and artificial light. *Auto color* only multiplies, so it cannot take off a colored background. Not proven: the star colors after the gains were not checked, and neither were the color matrix of the camera and other frames of the set.
- **Next action / responsibility:** Lead: check the stars after the gains against the catalog, then try to take a neutral background off before or together with the gains, on this set, `pano16` and `panaroma1`. The red light on the trees of `panaroma1` and faint nebulae must stay. Owner: say whether the sky should become neutral gray or keep a part of its color.
- **Closure condition:** *Auto color* gives a sky without a green cast on the three sets, or the owner accepts a separate control for it.

### Q-085 - Color of the whole panorama

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected workflow:** Preview and photo export.
- **Impact and evidence:** The desktop has no color control for the finished panorama; only RAW panels have a project-wide white balance.
- **Owner decision (2026-12-27):** Manual color exists only for the whole panorama, never per panel. An automatic calibration is wanted beside it, as simple and light as possible.
- **Measured (2026-12-27):** Against Gaia star colors, `panaroma1` is 1.75 stops and `pano16-denoise` 0.77 stops too red (0.88 before only stars of magnitude 6.5 to 7.5 were used). The measurement takes 0.3 s and 0.1 s and agrees with the raw sensor values of `panaroma1` within about 0.1 stop.
- **Owner information (2026-12-27):** The Nikon D5300 of `panaroma1` is astro-modified, and the red of its trees is light from a fire and a headlamp. Its stock white balance is therefore expected to be too red, and the red of the trees must stay.
- **Done (2026-12-27):** *Neutral shadows*, *Auto color*, *Temperature* and *Tint* are merged into the local `main`. At the owner's word *Auto color* is on in new projects and *Neutral shadows* in the window and the CLI. [ADR-0054](docs/adr/0054-panorama-color.md)
- **Current assumption:** One switch measures three gains from Gaia stars. Two relative sliders act on top in the tone step. Both act after the panels are blended. Long lenses, where the chosen stars may be saturated, are not measured. [Design](docs/superpowers/specs/2026-12-27-panorama-color-design.md)
- **Star colors between panels (2026-12-27):** A correction per panel was planned at the owner's request and rejected after measurement. The panels of both sets have the same color; the color of a star changes with its place in the frame instead. [Measurements](docs/superpowers/specs/2026-12-27-star-color-matching-design.md#why-it-was-rejected)
- **Unexplained (2026-12-27):** On `pano16` that change is more than half a stop in red from center to edge, in the TIFFs and in the camera files. One suspect is the vignetting curve per channel, which is fitted on the sky in sRGB. It shifts *Auto color* by up to 0.3 stop, depending on the stars used.
- **Next action / responsibility:** Owner: judge the look and the slider range in the next beta.
- **Closure condition:** The owner accepts the look.

### Q-084 - Output limit of very large photo exports

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** Photo export ([ADR-0052](docs/adr/0052-photo-export-formats.md)).
- **Impact and evidence:** The output limit of a project is 2 GiB by default. `panaroma1` at full size (273 megapixels) needs 2.2 GB as the default TIFF and 6.6 GB as FITS, so the desktop refuses both. PNG (1.5 GB), JPEG, the 8-bit TIFF and the 16-bit TIFF without alpha fit. The desktop has no control for the limit; `--output-limit-mib` exists only on `project create` and `mosaic`.
- **Current assumption:** The limit stays, with a message in the export window that names the ways around it.
- **Next action / responsibility:** Owner: decide whether the window should offer to raise the limit, or whether free disk space is the only limit of a photo.
- **Closure condition:** `panaroma1` exports as FITS from the desktop, or the owner keeps the limit.

### Q-083 - GPU export tolerance and default

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-26 / 2026-12-26
- **Affected phase:** [R12](docs/core_base_update.md#r12--acceleration-infrastructure) stage 4, export of *Sky + Ground* photos.
- **Impact and evidence:** The GPU draws an export of `panaroma1` in 35 s instead of 83 s. With *Preserve Tone* 0.008 % of the pixels differ by more than one 8-bit step from the CPU export, with the default stretch 0.95 % and with a strong one 2.2 %. The averages agree within 0.002 of a step in the checked areas, so there is no shift of color or brightness, only noise from pixel to pixel. Single pixels at mask edges differ strongly. While a game used the same graphics card, the GPU export took 240 s and the CPU export 226 s (0.5.0b10), so the gain needs a free GPU. [ADR-0051](docs/adr/0051-optional-gpu-export.md)
- **Current assumption:** The switch is off, so exports stay on the CPU.
- **Also changed, for every export:** the ground tone of an export now equals the one of the preview. Before, they differed by up to about 15 % in red on `panaroma1`. Exports of *Sky + Ground* projects look slightly different from those of 0.5.0b9 and earlier.
- **Next action / responsibility:** Owner: accept or refuse these differences, and decide whether the switch starts on. Lead: check an AMD or Intel GPU before support is stated.
- **Closure condition:** The owner's decision is recorded and the default follows it.

### Q-082 - Acceleration infrastructure for preview, Align and export

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-25 / 2026-12-26
- **Affected phase:** Possible new stages; the export decision of 2026-11-29 and [ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md).
- **Impact and evidence:** The owner wants a larger infrastructure update for the preview, Align and export instead of single fixes, with OpenCL and `wgpu` compared. The [report](docs/acceleration-infrastructure-report.md) holds the measurements, three approaches and the comparison. The benefit of GPU compute for Align and export is not proven.
- **Owner requirement (2026-12-25):** On a PC that does not support the acceleration, the program keeps working on the CPU without interruption.
- **Current assumption:** The owner chose approach B on 2026-12-25: saved results and separate processes, then the viewer, then Align, then GPU compute only if it passes a measured gate.
- **Owner decision (2026-12-26):** Where the user looks must not change the data. The ground tone is fitted once on a fixed sampling grid and saved, instead of on the current view. Ground gains, and exports with them, may differ slightly from earlier versions.
- **State (2026-12-26):** Stages 1 to 3 of [R12](docs/core_base_update.md#r12--acceleration-infrastructure) are implemented and merged into the local `main` ([ADR-0048](docs/adr/0048-saved-steps-and-preview-worker.md), [ADR-0049](docs/adr/0049-align-in-processes.md)). Stage 4 misses its gate before any GPU work and is closed ([ADR-0050](docs/adr/0050-no-gpu-compute-for-export.md)). [Results](progression.md#2026-12-26---acceleration-stages-2-to-4-q-081-q-082)
- **Next action / responsibility:** None. If exports are too slow later, the lead measures reading on the CPU first, that is RAW conversion, mask refinement and gap fill.
- **Closure condition:** The stages are in the main plan, or the owner drops the update.
- **Reopened and completed (2026-12-26):** The owner asked for the skipped parts of stage 2 and for stage 4. Both are done and merged into the local `main` (`a76c39f`). ADR-0050 is superseded by [ADR-0051](docs/adr/0051-optional-gpu-export.md); what is left to decide is in Q-083. [Results](docs/acceleration-infrastructure-report.md#completion-of-stages-2-and-4-2026-12-26)
- **Earlier resolution (2026-12-26):** Stages 1 to 3 are in the plan and in the local `main`. The owner agreed to close stage 4 without GPU compute: even a GPU that costs no time makes the export only about 1.4 times faster, and the gate is 1.5.

### Q-081 - Zooming and panning the preview is slow

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-25 / 2026-12-26
- **Affected workflow:** Desktop preview. Reported by the owner on 2026-12-25: zooming in and out and moving around is very slow. For later, by the owner's choice.
- **Impact and evidence:** Measured on 2026-12-25 on `panaroma1` (23 RAW panels, *Composition*, RTX 4070). Releasing the sky after turning it left the CAR view blank for 33–35 s and took 43–46 s to complete; about 24 s of that is the mask correction, which does not depend on the projection. Panning and zooming recalculate panel positions on the CPU for every frame, and the CPU detail job raised the 1:1 pan from 17/17 to 40/89 ms (P50/P95). [Report](docs/acceleration-infrastructure-report.md#3-what-is-slow) The R4a criterion is a P95 frame time of 33 ms or less for pan and zoom ([plan](docs/core_base_update.md)), and the source build met it on 2026-12-01 ([ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md)); layered Sky + Ground scenes, overlays and rulers came later.
- **After stage 1 (2026-12-26):** On `panaroma1` with OpenGL the picture no longer goes blank, turning the sky takes 8.6 s, and panning during a rebuild has a P95 frame time of 8.0 ms. [Results](progression.md#2026-12-26---ground-tone-preview-process-and-acceptance-of-stage-1-q-081-q-082)
- **Current assumption:** The slow preview ran on OpenGL, not on the CPU fallback (owner, 2026-12-25), so the GPU path itself is slow.
- **After stage 2 (2026-12-26):** All 32 measured movements of `panaroma1` have a P95 of 26 ms or less: pan, zoom up to 4:1 and stretch, in *Sky* and *Composition*, in ZEA and CAR, on a window of 2593 x 1133. [Results](progression.md#2026-12-26---acceleration-stages-2-to-4-q-081-q-082)
- **After the rest of stage 2 (2026-12-26):** 126 cases on `panaroma1` and `s4_sg`, with and without a GPU, all have a P95 within 33 ms; the slowest is 30.9 ms.
- **Next action / responsibility:** Owner: try the pan and zoom of beta 0.5.0b10. The first fixes parked on the branch `q-081-preview-speed` are not needed any more; the lead deletes the branch when the owner agrees.
- **Closure condition:** Pan and zoom hold a P95 frame time of 33 ms or less on `panaroma1` in both layers, or the owner accepts a measured limit.

### Q-080 - Stacking support

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-25 / 2026-12-25
- **Affected phase:** A possible new stage; scope of the plan.
- **Impact and evidence:** The owner said on 2026-12-25 that stacking support will probably come to AstroMosaic. This is a direction, not yet a decision. It would change the scope: the architecture plan ([Section 3.1](astro_mosaic_python_first_architecture_en.md#31-first-end-to-end-slice)) leaves out calibration and stacking of single exposures, and the [RAW import design](docs/superpowers/specs/2026-12-23-raw-import-design.md) lists stacking as a non-goal.
- **Current assumption:** No stacking work starts. Users stack elsewhere and add the result as one panel. The draft of [Q-079](#q-079---align-frames-to-a-finished-panorama) keeps the placement of each frame in a form that a stacker could use.
- **Next action / responsibility:** Owner decides, in this order:
  1. What is stacked: several exposures of each mosaic panel, many frames onto one finished panorama, or both.
  2. Tracked, untracked or both. Untracked frames need separate stacks for the sky and the ground, because the sky moves between exposures.
  3. Whether darks, flats and bias frames are in scope.
  4. Whether stacking comes before or after Q-079.

  The lead then writes a design, with the method for rejecting satellites and aircraft as one of its topics.
- **Owner decision (2026-12-27):** Stacking is the next plan. Sigma rejection is the default, many frames must be fast, the design must be light and accurate, and darks, flats and bias frames are in scope (point 3). The owner then chose one stack per direction before the mosaic (point 1). The [design](docs/superpowers/specs/2026-12-27-stacking-design.md) was approved on 2026-12-27; it covers tracked frames first (point 2). The owner asked not to start coding yet.
- **Measured (2026-12-27, throwaway code, 20 threads):** 16 tracked frames of 24 MP (`SHZ_3686` to `SHZ_3701` of the Bolu set).
  - Decoding with AHD 5.0 s, warp with Lanczos 7.4 s, matching below 0.1 s, 0.18 px median and 0.53 px P95 at the worst frame. SEP star detection as called in the trial took 135 s; a detector of local maxima took 1.7 s (tried on the warped frames only).
  - Combining: mean 3.9 s, median 6.7 s, sigma with a robust start 25.3 s, not optimized. The warped frames take 2.4 GB on disk.
  - The trail of a satellite in `SHZ_3689` stands 859 above the sky in the mean, 35 with sigma and 53 in the median (noise of one frame about 410). Star peaks keep their brightness with sigma (median ratio 1.000, 5th percentile 1.000).
  - **Few frames:** the usual test against mean and standard deviation cannot reach 3 sigma with 10 frames or fewer, because a single outlier is at most (N-1)/sqrt(N) sigma away. With 8 frames it left the trail as the mean does (1,604). A limit around the median with the known noise of a frame left 138 with 3 frames and 46 with 8.
  - **Correction (same day):** the known noise alone also cuts sharp stars. On the calibrated Rho set the peaks fell to 0.83 (16 frames) and 0.70 (3 frames) of the mean at the 5th percentile. The earlier star check used another form of the rule and did not show it. An allowance of half the local range of a guide picture keeps them at 1.00, with the trail at 49 (16 frames) and 204 (3 frames).
  - One offset per frame does not match the sky of the Rho set: its slope changed by about 230 counts between corners in two hours. The design uses a fitted smooth surface, which also stays clean beside moving trees.
  - The chosen method, alone, from RAW to the written picture: 41 s for 16 calibrated Rho frames, 52 s for 16 Bolu frames without masters. The goal in the design is 45 s for 16 and 4 min for 84 frames; the latter is an estimate.
  - The detector of Align takes 8.1 s for one 24 MP frame.
  - Today's Align as a replacement is too slow: 4 frames took under a minute, 12 were not done after 12 minutes and 28 not after 18, when they were stopped. The reason was not looked for.
- **Test data:** The owner's Rho Ophiuchi folder of 2026-06-11 has 84 lights, 7 darks (60 s), 15 flats (1/60 s) and 15 bias frames, all at ISO 3200, and a master of the same lights made in PixInsight for comparison.
- **Closure condition:** An approved design with a stage in the plan, or the owner drops the idea.

### Q-079 - Align frames to a finished panorama

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-25 / 2026-12-27
- **Affected phase:** Stage [R11](docs/core_base_update.md#r11--finished-panorama-as-a-reference).
- **Impact and evidence:** AstroMosaic cannot place a frame, such as an H-alpha frame, on a panorama made by another program. Starligner sells this as its main feature. [Review](docs/starligner-review.md) The code also has two limits for such frames: star detection reads only the green channel of RGB files, and PNG, JPG and 8-bit TIFF are not accepted.
- **Current assumption:** The owner approved the [design](docs/superpowers/specs/2026-12-25-panorama-reference-design.md) on 2026-12-25. It starts by finding the panorama's place on the sky with the star catalog, then placing the frames with the existing Align. The spike R11.0 supports it: eight of ten exports of `pano16` and `panaroma1` were placed from their stars alone, with the fitted projection within 0.5 px median and 0.9 px P95 of the true mapping; a wide Panini and a pole-reaching Mercator image were not solved. A panorama from another program is untested. [Result](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#61-spike-result-2026-12-25) On 2026-12-25 the owner added a goal: H-alpha is blended into the panorama's red channel with an adjustable percentage ([Section 5.5](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#55-h-alpha-blend)).
- **H-alpha set (2026-12-27):** The owner supplied color and H-alpha frames of one lens. They align in one ordinary project, and a trial blend works. The owner approved the H-alpha blend in ordinary projects as the first step (R11.2a). It takes each frame's own green and the color picture's red off its red. Some star light stays, most visibly in the bulge. [Result](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27)
- **Next action / responsibility:** The H-alpha blend in ordinary projects (R11.2a) is in the local `main` since 2026-12-27 and not in a beta yet. [Entry](progression.md#2026-12-27-acceptance-of-the-h-alpha-blend-task-9-of-r112a) Owner: judge it in a beta, and supply a PTGui panorama of `pano16` or `panaroma1` (for R11.3). Lead: then plan R11.1, panoramas with a WCS.
- **Closure condition:** R11 meets its acceptance in a packaged beta, or the owner drops the idea.

### Q-078 - Ghosted trees on panaroma1

- **Status / priority:** Open / P1
- **Opened / updated:** 2026-12-24 / 2026-12-25
- **Affected workflow:** Mosaics of large sets with ground, in previews and exports. Reported by the owner on `panaroma1` with 0.5.0b3.
- **Impact and evidence:** The owner's view matches a *Simple* render: panels are placed by their stars, the ground drifts by up to 4.5 degrees over 18 minutes, and the trees double (as in Q-055). *Sky + Ground* is the remedy, but it did not work on this set: the preview stopped with an error in the horizon gap fit, the ground fell into two groups, panel 6 left a hole, and the first preview took minutes. [Entry](progression.md#2026-12-24---ghosted-trees-on-panaroma1-q-078)
- **Current assumption:** Fixed in beta 0.5.0b5 ([ADR-0047](docs/adr/0047-ground-drift-axis.md)). The sky patches and colored smudges above the crowns are fixed there too. [Entry](progression.md#2026-12-24---sky-patches-above-the-crowns-q-078) What stays: very faint halos at two crowns and two small gray-blue spots beside the lit trees; panel 16 has too little ground to link (panel 23 shows sky only); near trees can stay 10-20 px apart at full resolution.
- **Still visible (owner's screenshot, 2026-12-25):** Some ghosting remains in a preview: pale second crowns above the left group of trees, beside the tall conifer and at the left edge of the tallest tree. The set, the version and the mode of the screenshot are not confirmed; it looks like `panaroma1`.
- **Next action / responsibility:** Lead: reproduce the view on `panaroma1` in *Sky + Ground* mode, find which panels draw the second crowns (ground placement, mask edge or a panel without enough ground such as 16), then decide on a fix.
- **Closure condition:** The owner sees single trees on `panaroma1` in *Sky + Ground* mode in a packaged beta.

### Q-077 - An OpenGL layer view test misses its limit slightly

- **Status / priority:** Resolved / P3
- **Opened / updated:** 2026-12-24 / 2026-12-25
- **Affected phase:** Desktop OpenGL preview of Sky + Ground mosaics (test only so far).
- **Problem:** `test_viewport_paints_each_layer_view_of_a_layered_scene[composite]` in `tests/numerical/test_gpu_mosaic.py` fails with `ASTROMOSAIC_TEST_OPENGL=1`: 227 of 21,298 screen pixels differ by more than 6 steps; the limit is 1% (212).
- **Evidence:** The same count on `9d2094a`, before the tonal change of Q-075, so that change is not the cause. The normal suite and CI skip this test. `test_desktop_viewport_composites_the_scene_and_falls_back` also failed once on that commit and passed on the repeat.
- **Next action / responsibility:** Lead: find where the differing pixels lie before changing the limit.
- **Closure condition:** The test passes on the owner's computer, with a known cause.
- **Resolution (2026-12-25, branch `q077-layer-view-test`):** The limit of the test was the defect; the GPU blend is correct. All differing pixels lie within two raster pixels of the ridge, a full black-to-white step in this scene. Two causes add up. The GPU scene starts at the 2x cache level, while a CPU preview this close to full size reads the original, so the ridge can lie one raster pixel apart; when the CPU reads the 2x level too, both agree within 0.0001 of a 10-unit step on the same grid. The screen also samples between CPU pixel centers. The count was 90 before `74ec410` (2026-12-12, no full-size cache level), 200 after it and 227 since the merges of 2026-12-22. Each screen pixel must now lie within the CPU values of its 3 x 3 neighborhood. [Entry](progression.md#2026-12-25---opengl-layer-view-test-fixed-q-077)

### Q-076 - A desktop test fails after another test file

- **Status / priority:** Resolved / P3
- **Opened / updated:** 2026-12-23 / 2026-12-23
- **Affected phase:** Panel selection in the desktop.
- **Problem:** `test_actual_size_and_detector_selection_share_the_preview_geometry` in `tests/integration/test_phase10_workspace.py` fails when `test_desktop_project_history.py` runs before it in the same process. Filtering the table by the other panel's name then moves the selection to that panel, where the test expects the hidden panel to stay selected.
- **Evidence:** Repeated twice with this order; the file passes alone and after `test_ui_redesign.py` or `test_raw_source.py`. It fails the same way with the source of `main` at `72ebb85`, so camera RAW import did not cause it.
- **Resolution (2026-12-23, branch `ui-raw-reads-q076`):** A defect in the application, not only in the test. The filter selected the pinned panel with `selectRow()`, which follows the keyboard: with Ctrl or Shift held, Qt added the row to the selection instead of replacing it, and the next filter change then moved to the panel that stayed selected. The earlier test file left Ctrl held in Qt (`QTest` keeps the modifier of the last key event). The panel is now selected through the selection model, independent of the keyboard. The two files pass in either order, and a new test on synthetic panels covers Ctrl and Shift.

### Q-074 - Sky and rock mislabelled beyond the refinement band

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-22 / 2026-12-22
- **Affected phase:** Automatic Sky + Ground masks and edge refinement (export and preview).
- **Problem:** The refinement moves the sky/ground edge by at most two mask cells (about 38 source pixels). Rock that the saved mask labels sky farther than that stays sky: some source panels of `pano16` and `s4_sg` keep flat-cut summit caps. The cell correction only returns ground to sky, not the reverse. One small pale patch also remains at the top right of the enhanced `pano16` crop at x5300 y4450.
- **Current assumption:** Rare and small; the mask editor can correct it by hand.
- **Resolution (2026-12-22, branch `q074-sky-to-ground`):** The caps were sky in the saved masks. `cell_corrected_mask` (before: `sky_corrected_mask`) in [`edge_refine.py`](src/astromosaic/pipeline/edge_refine.py) now also turns sky cells within 6 cells of the ground into ground when their color medians and high brightness percentile are near the ground level and they join the ground. It decides only where the ground is darker than the sky in every color; sky references start beyond the candidates. The pale patch was a bright star that kept its cells labelled ground; patches of up to 6 cells that share no side with other ground now ignore the high percentile. Saved masks stay as they are, and sky cells of a mask the user edited are never turned into ground.
- **Evidence:** `output/q074/before_after.png` (not versioned); crops of every changed cell group in `pano16` and `s4_sg` show rock or branches. On the automatic masks of `panaroma1` (lit trees) 21 cells became ground, all on trees; of 322 patches returned by the star rule 321 are plainly sky and one cell lies at the edge of a crown. Regression tests in `test_edge_sky_cells.py`, including dark and bright clouds.
- **Known limits:** No real panel with a dark cloud on the ridge was available; that case is tested on synthetic images with very dark ground only. A cloud that touches the ground and lies less than halfway from the ground level to the sky level would become ground, which is most likely where the two differ little; painting it as sky in the mask editor prevents that. Summits brighter than the sky, and thin branches and twigs, still need the mask editor.
- **Closure condition:** The summit caps are ground without a manual edit, with a regression test, or the owner accepts the manual edit. **Met.**

### Q-073 - Pale rim along the ridge at the sky-ground stitch edge

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-18 / 2026-12-22
- **Affected phase:** Sky + Ground composition and seam blending (export and preview). Found during the [R9](docs/core_base_update.md#r9--rc-astro-panel-enhancement) R9.6 halo check.
- **Problem:** On the `pano16` Sky + Ground export, a pale rim and light patches run along the rock ridges just above the sky-ground mask edge (`output/r9-acceptance/halo_check.png`, 1:1 crops at x5300 y4450 and x9300 y4700; not versioned). They are easiest to see in the enhanced export, where the noise is lower. The owner judged on 2026-12-18 that the edge comes from stitching, not from BXT or NXT. Ground was placed only for panels 4 and 5 in that composition. Cause unknown; candidates to check are the seam feather or blend weights at the mask edge, sky pixels from a neighbour panel showing through near the ridge, and sky-mask dilation or erosion.
- **Current assumption:** Not caused by R9 enhancement; it does not block R9.
- **Resolution (2026-12-22, branch `q073-ridge-rim`):** The rim was sky that the mask labels ground, drawn from the ground layer with the ground tone (no additive sky terms). Two causes: the guided filter follows the saved labels, so a label edge one or two cells above the ridge kept a strip of sky as ground; and the cell correction measured its tolerance in noise spreads, so noise reduction made it refuse plain sky (the large patch in the enhanced export only). The band is now reassigned from the local sky and ground levels beyond it, the cell tolerance has a floor of 8% of the sky-ground difference, and the sky layer drops the three pixels of ridge blur beside the ground ([`edge_refine.py`](src/astromosaic/pipeline/edge_refine.py), [`horizon_gap.py`](src/astromosaic/pipeline/horizon_gap.py)).
- **Evidence:** Before and after crops of both windows, plain and enhanced: `output/r9-acceptance/q073/before_after.png`; bushes and branches of `s4_sg`: `s4_look.png` (not versioned). Regression tests in `test_edge_refine.py` and `test_horizon_gap.py`. What is left is tracked in [Q-074](#q-074---sky-and-rock-mislabelled-beyond-the-refinement-band).
- **Closure condition:** The rim is gone or explained on `pano16`, with before and after crops and a regression test. **Met.**

### Q-070 - Gaia DR4 and bright-star data license for a bundled catalog

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-12 / 2026-12-25
- **Affected phase:** [R8](docs/core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors) catalog delivery; Windows packages and release notes.
- **Impact and evidence:** The owner wants the R8 star catalog installed with the application. Gaia data are distributed under CC BY-NC 3.0 IGO with the credit "ESA, Gaia DPAC"; commercial use needs a licence request to data.licences@esa.int ([Gaia license](https://www.cosmos.esa.int/web/gaia-users/license), [ESDC terms](https://www.cosmos.esa.int/web/esdc/terms-and-conditions)). The application is GPL-3.0-only, and until now catalogs were obtained by users under their upstream terms ([Q-005](#q-005---application-licensing-and-distribution-model)). A derived subset stays under the same license. The bright-star supplement (Hipparcos new reduction is also an ESA archive; the Yale Bright Star Catalogue's terms were not found) needs the same check.
- **Current assumption:** Size is not the obstacle (expected under 50 MB); the non-commercial condition is. Free distribution of the application is non-commercial, but recipients would inherit the NC condition for the data file, which the GPL does not impose on the code.
- **Options:** (a) ship the catalog as a separately licensed data component inside or beside the Windows package, with its license text and credit in `THIRD_PARTY_NOTICES.md`; (b) ask ESA (data.licences@esa.int) for written permission first; (c) download it on first use from the project's GitHub release.
- **Decision (2026-12-12, owner):** Option (a): a separately licensed data component, installed with the application. The component carries its own license text (CC BY-NC 3.0 IGO), the credit "ESA, Gaia DPAC" and its manifest; `THIRD_PARTY_NOTICES.md` and the release notes state that the GPL covers the code and not the catalog. The bright-star supplement is taken from the Hipparcos new reduction table hosted in the ESA Gaia archive ([data model](https://gea.esac.esa.int/archive/documentation/GDR1/datamodel/Ch4/hipparcos_newreduction.html)), queried by the same TAP builder, so the ESA archive terms cover both sources; the general CDS and Springer terms of the Hipparcos catalogue were not found and are not relied on.
- **Next action / responsibility:** Lead: add the component's license text, credit lines and notices with the R8 package. **Progress (2026-12-13):** the builder writes `LICENSE-DATA.txt` (CC BY-NC 3.0 IGO, credit "ESA, Gaia DPAC", GPL scope note) and a manifest with the archive, ADQL queries, row counts, epochs and input SHA-256 for both tables; packaging and notices remain ([Q-071](#q-071---r8-follow-up-items) item 1).
- **Resolution (2026-12-25):** Option (a) is delivered since release 0.3.0. Checked in the desktop and console folders of 0.5.0b5: `catalog/LICENSE-DATA.txt` and `THIRD_PARTY_NOTICES.md` are present; the release notes carry the license and credit.
- **Closure condition:** A recorded delivery decision with the license texts, credit lines and notices for every shipped catalog file.

### Q-069 - Cold Sky + Ground composition preview takes about 9 minutes

- **Status / priority:** Resolved / P2 (about 35 s; was 579 s)
- **Opened / updated:** 2026-12-12 / 2026-12-23
- **Affected phase:** SG composition previews after Align; R7 real-data acceptance.
- **Impact and evidence:** On `pano16-denoise` (`s4_sg.astromosaic`, 5 panels, overview 2048, empty decode cache) the first composition preview took 515 s before the 2026-12-12 decode cache change and 579 s after it; warm runs take 15.8 s and 15.0 s. The sky-only cold preview of the same panels takes 16 s, so the time is in first-run Sky + Ground work (ground sets, plain sky twins, masks or edge refinement), not in the sky cache. Not profiled yet; the 64 s difference between the two runs is not explained.
- **Profile (2026-12-12, cProfile, 715 s total, empty cache):** 651 s in `_write_levels` for 15 decode cache entries (5 panels x gap-filled sky, plain sky twin, ground); 2,560 strips, about 170 per entry. `_strip_rows` divides the budget by `tile_bytes(width, 1)`, which already includes the 2 x margin halo rows of `GapFilledSource` (edge refiner halo + gap band + smoothing halo), so strips are a few rows tall and each reads hundreds of halo rows again. Inside: `EdgeRefiner.refine` 353 s, TIFF reads 186 s (3.3 M row-by-row `_copy` calls), gap `_fill` 108 s. `_apply_tonal` 46 s: star cutouts read full resolution through `GapFilledSource`, each padded by its margin (the +64 s after `74ec410`). A Neon read-only review (`.claude/agy-team/runs/20261212-180719.log`) found the same causes. Its proposed split into an unmasked pixel pyramid plus label pyramid is not equivalent: 2 x 2 averaging across the horizon mixes ground into sky and loses the gap fill.
- **Current assumption:** The owner sees this wait after every Align of a Sky + Ground project whose cache entries are new.
- **Progress (2026-12-12):** Strip sizing from the halo, per-panel refiner fill, tonal cutouts on a `coarse` view, span reads of uncompressed TIFF rows and three parallel panel builds: cold composition 579 s to 53.3 s, warm 14.2 s; sky-only cold 16.3 s to 9.0 s. [Entry](progression.md#2026-12-12---cold-sky--ground-preview-579-s-to-53-s-q-069)
- **Progress (2026-12-12, later):** Single-pass build of the sky, twin and ground entries: cold composition 57 s to 37.6 s against `16652da`, identical cache entries. [Entry](progression.md#2026-12-12---single-pass-decode-cache-build-of-sky--ground-views-q-069)
- **Review (2026-12-23):** Last measured with the Q-073 ridge fix (2026-12-22): about 35 s cold, 6 s warm. The Q-074 correction adds up to 1.3 s per panel to a cold run; the total was not measured again.
- **Next action / responsibility:** Owner: accept about 35 s cold (6 s warm) or ask for further work (gap fill and averaging cost, warm preview time).
- **Resolution (2026-12-23):** The owner accepted the current times.
- **Closure condition:** The stage that dominates is known, and the cold composition preview is fixed or its cost is recorded as accepted by the owner.

### Q-068 - Split `ProjectWindow` (`project_window.py`, about 4,360 lines)

- **Status / priority:** Deferred / P2
- **Opened / updated:** 2026-12-12 / 2026-12-12
- **Affected phase:** Desktop UI maintenance after `ui-redesign`.
- **Impact and evidence:** The [2026-12-11 code review](docs/code-review-2026-12-11-from-32ddaa8.md) flags Divergent Change: `ProjectWindow` holds window chrome, the guided workflow, the inline mask and control-point editors, dock and inspector sync and theme icons. Measured 2026-12-12: the inline editor hosting (`_open_mask_editor` through `_close_inline_editor`, `_finish_mask_editor`, `_commit_inline_mask`, about 300 lines) reads or calls about 15 window members (`project`, `_revision`, `_commit_project`, `_refresh`, `_report_operation`, `_error`, `_is_running`, `_launch_job`, `_mask_job_status`, `navigation`, `pages`, `status`, `progress`, `_refresh_history_actions`, `_close_after_job`). Moving it now would hand the whole window to a controller and leave the coupling as it is. Tests call none of these methods and patch only `load_plate_solve_settings` and `panel_facts` on `project_window`.
- **Current assumption:** No behavior problem. The file stays whole; new desktop features keep their logic out of the window where they can.
- **Next action / responsibility:** Lead. First define a narrow host protocol (project snapshot, commit with undo label, report, launch job, show page), then move the inline editors into an `InlineEditors` controller behind it, then the workflow chrome (`_workflow_facts`, `_refresh_workflow_chrome`, `_refresh_align_highlight`, `_advance_workflow`, solve info) the same way. Revisit when a desktop change next touches either area.
- **Closure condition:** Both pieces live in their own modules behind the protocol, `ProjectWindow` delegates to them, and the desktop integration suite passes unchanged.

### Q-066 - Adaptive interface modes for Nightscape vs. Deep-Sky workflows

- **Status / priority:** Deferred / P2
- **Opened / updated:** 2026-12-11 / 2026-12-11
- **Affected phase:** Desktop UI/UX follow-on after `ui-redesign`.
- **Impact and evidence:** AstroMosaic serves both nightscape photographers (camera TIFFs, Sky + Ground layers, Panini projection, sRGB photo exports) and deep-sky scientific users (linear FITS, spectral bands, surface-brightness units, mono refinement, XISF). Exposing scientific terminology (`ICRS`, `RA/Dec`, `arcsec/px`, `BUNIT`, `WCS sidecar`, `Mono refinement`) by default increases cognitive load for nightscape users.
- **Current assumption:** A lightweight workspace profile toggle (`Nightscape` vs. `Deep-Sky`) can adapt visible labels, default inspector sections, and export presets without changing any underlying project manifest or numerical pipeline behavior.
- **Next action / responsibility:** Revisit after the `ui-redesign` layout, inline editors, and visual controls are reviewed and merged. Define the exact field visibility map and terminology mapping for both profiles before implementation.
- **Closure condition:** Both profiles are implemented, tested across `Simple` and `Sky + Ground` projects, and verified to preserve full access to scientific controls when switching profiles.

### Q-065 - Smart App Control blocks the unsigned Windows launchers

- **Status / priority:** Deferred / P1
- **Opened / updated:** 2026-12-11 / 2026-12-25
- **Affected phase:** Windows distribution of release 0.1.0 and later ([clean-machine procedure](docs/phase-3f.md#clean-machine-procedure)); related to [Q-005](#q-005---application-licensing-and-distribution-model).
- **Impact and evidence:** The 2026-12-11 recheck of the published `v0.1.0` ZIPs in Windows Sandbox (build 26100.10248, `VerifiedAndReputablePolicyState` = 1) could not start `astromosaic-cli.exe`, `AstroMosaic.exe` or the desktop probe: Code Integrity events 3033 and 3077 under policy `{0283ac0f-fff1-49ae-ada1-8a933130cad6}` with event 3118 "Smart App Control Block Details". The block held with networking on and off and with the GPU passed through or not. Users on a fresh Windows 11 with Smart App Control on cannot run 0.1.0 at all, and Smart App Control has no per-app override. [Recheck result](docs/phase-3f.md#010-published-release-recheck-2026-12-11-blocked-by-smart-app-control)
- **Current assumption:** Smart App Control allows a file that is signed with a trusted code-signing certificate or has cloud reputation; an unsigned PyInstaller launcher with its unsigned `_internal` DLLs has neither.
- **Recommended fix:** Sign the Windows launchers and the bundled unsigned binaries through SignPath Foundation (free code signing for open-source projects) or Azure Trusted Signing if the owner is eligible. Until signed builds ship, state in the release notes and the user guide that Smart App Control blocks the unsigned builds.
- **Options checked 2026-12-23:** In the 0.4.0 desktop package 174 of 222 EXE, DLL and PYD files are unsigned, most of them from upstream packages.
  - *SignPath Foundation* (free): its [terms](https://signpath.org/terms) do not allow signing upstream binaries with the project's certificate, so those DLLs would stay unsigned. They also exclude non-open-source components, which the bundled CC BY-NC star catalog may be.
  - *Azure Artifact Signing* (about USD 10 a month): individuals only in the USA and Canada ([Microsoft](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/code-signing-options)).
  - *Certum Open Source Code Signing in the Cloud* ([shop](https://shop.certum.eu/open-source-code-signing-on-simplysign.html), EUR 49 net listed, up to 5000 signatures a month): issued to a person, whose name appears in the certificate. **Recommended**, signing the unsigned files too. Confirm with Certum before buying that this use and the catalog license are accepted. Not tested against Smart App Control. SmartScreen can still warn until reputation builds up.
- **Decision 2026-12-25 (owner):** No Certum certificate for now; the builds stay unsigned. **Revisit** when the owner wants signed builds or users report blocked launchers.
- **Next action / responsibility:** Owner: none until the revisit. Lead: the Smart App Control note is in the user guide (2026-12-11); add it to the release notes. A rerun with Smart App Control off was tried on 2026-12-11 and was not possible: the Windows Security app does not open inside the sandbox, and the scripted change was not run. Rerun the clean-machine check on the first signed build, with vGPU disabled to cover the software OpenGL path.
- **Closure condition:** Signed launchers start in a sandbox with Smart App Control on, or the owner accepts the documented limitation and the check passes with Smart App Control off.

### Q-059 - S1 roles/masks review findings (code quality)

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-05 / 2026-12-05
- **Affected phase:** S1 of the nightscape reorientation (modes, roles, two-label automatic masks) and later S stages.
- **Impact and evidence:** The [review report](docs/roles-masks-2026-12-05-qwen4.md) at `52de6b0` found no correctness defects in the tested paths; the findings are maintainability and clarity items: `ui/project_window.py` has grown to 3310 lines (S1 added ~493), the `disagreement` double equality in `sky_ground_mask.estimate_mask` reads like agreement, `peak_shape._tile_step` can exceed the working budget at its 64-pixel floor, glint suppression falls back silently below 20 measurable peaks, and the automatic-mask policy is restated in the CLI, the desktop window and the pipeline predicate.
- **Current assumption:** The S1 glint rule and manifest 16 are sound; the findings do not block the merged stage.
- **Next action / responsibility:** F2-F6 are fixed (2026-12-05); only F1 (the window split) remains. Plan the `project_window.py` split before S3 adds more to it.
- **Closure condition:** F2/F3 fixed or documented; the window split done before S3 lands; the policy predicate unified when S3 changes the mask policy.

### Q-058 - Ground-stitch review findings (S2 code quality)

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-12-05 / 2026-12-05
- **Affected phase:** S2 ground stitch (nightscape reorientation, stage S2) and later ground stages.
- **Impact and evidence:** The [review report](docs/ground-stitch-2026-12-05-qwen4.md) at `a557a35` found no correctness defects in the tested paths; the findings are maintainability and clarity items: private cross-module imports (`_batch_rotations`, `_spread` from `links.py`), undocumented magic numbers (the 272 bytes-per-view-pixel reserve, `contrastThreshold=0.018`), `GroundPlacement.matches` counting inliers instead of fit matches, mixed-size projects being unable to ground-stitch at all, silent empty feature results, and an O(n^2) ground pair candidate set.
- **Current assumption:** The S2 gates are calibrated on pano16-denoise and the held-out residual design is sound; the findings do not block the merged stage.
- **Next action / responsibility:** F1 (public `batch_rotations`, `coverage_spread`), F2 (SIFT reserve and contrast threshold documented), F3 (`GroundPlacement.matches` documented as accepted inliers including held-out) and F6 (empty results name their cause in the unplaced reason) are done (2026-12-06). F4 (mixed-size limitation) is documented in the workflow reference; solving one size group at a time stays a later-phase decision. Remaining: F5, F7 and F8 are notes only.
- **Closure condition:** F1–F4 and F6 addressed (done 2026-12-06); F5, F7 and F8 stay recorded as notes. Close when the owner accepts the notes.

### Q-003 - Reference datasets and frozen acceptance thresholds

- **Status / priority:** Investigating / P1
- **Opened / updated:** 2026-11-15 / 2026-11-21
- **Affected phase:** Phase 0 fixture design and the numerical gates in phases 1, 2, 3.5, 3.6, 4, 6 and 7.
- **Impact and evidence:** The [Phase 1 fixtures](docs/phase-1.md) verify independent FITS export truth. [Phase 2](docs/phase-2.md#acceptance-fixtures) fixes and verifies held-out alignment, stellar flux and profile, injected extended signal, masks, and weak or disconnected inputs. [Phase 3A fixtures](docs/phase-3a.md#acceptance-fixtures) fix sample, channel, coverage, and WCS tolerances for linear TIFF. [Phase 3C](docs/phase-3c.md#windows-verification) confirms preview and export agreement at coincident sample positions. [Phase 3.5A](docs/phase-35.md#frozen-supplementary-fixtures) reran the baseline and froze cases for narrow support, saturation, and explicit DSS crops. The [sidecar check](docs/phase-35.md#masked-wcs-sidecar-reuse) uses the existing bilinear and WCS bounds.
- **Current assumption:** Phases 6 and 7 use real observations with recorded provenance and independent measurements. The [3.6A manifest](tests/fixtures/plate_solve_v36.json) identifies the established catalog-quality and timing contracts.
- **Next action / responsibility:** Repeat the ALPACA translation, Oxford similarity, La Silla nightscape and real rejection controls on the fresh Windows candidate. The local 7F review and exports passed. A new camera-rotation reference should supply a controlled lens entrance-pupil pivot and independent near/far landmarks before reopening model admission. [Reference cases](docs/phase-7.md#frozen-7a-references) · [7F results](docs/phase-7.md#7f-local-windows-results)
- **Closure condition:** Record dataset-specific tolerances and reference results before algorithm tuning. Include the applicable Phase 4 large-mosaic, RGB photometry and mixed-scene measurements. Link the Phase 6 and 7 reference inventories and independent measurements of the real cases.

### Q-005 - Application licensing and distribution model

- **Status / priority:** Closed / P1
- **Opened / updated:** 2026-11-15 / 2026-12-09
- **Affected phase:** Public source publication and Windows binary distribution.
- **Impact and evidence:** AstroMosaic source uses `GPL-3.0-only`. The portable builder collects wheel notices, the CPython runtime license, upstream supplements for selected dependencies and the native file inventory. The local 6E candidate recorded 223 desktop and 178 CLI native files and the exact source and binary archive hashes. [License decision](docs/adr/0009-gpl-v3-application-license.md) · [Windows release preparation](docs/windows-release.md) · [6E candidate evidence](docs/phase-6.md#local-windows-lifecycle-and-package-results)
- **Current assumption:** Publish the source on GitHub. Keep portable ZIP builds local until the remaining binary distribution review passes. Obtain external ASTAP binaries, solver catalogs and archive FITS references from upstream.
- **Progress** 2026-12-08. A review of the local beta 45 bundles found that OpenCV is now a main dependency and shipped the LGPL FFmpeg video plugin. The builder now removes that plugin and excludes `tkinter` with Tcl/Tk. The owner decided to keep the Visual C++ runtime DLLs app-local in the ZIPs under the owner's Visual Studio license. `THIRD_PARTY_NOTICES.md` now lists those files and links the LGPL Qt sources. A public build must come from a pushed tag; the beta 45 commit is not yet on GitHub.
- **Next action / responsibility:** Match the binary inventory, including Little CMS 2.20.0 in the locked imagecodecs wheel, to the exact corresponding sources. Confirm Microsoft runtime redistribution terms before publishing Windows downloads. Before adopting the optional 7C wheel for distribution, review the pinned OpenCV and FFmpeg native contents, corresponding sources and notices, and verify that exact package on clean Windows. [7C wheel inventory](docs/phase-7.md#7c-real-observation-results) · [8C Windows probe](docs/phase-8.md#color-patches-and-profile-assignment)
- **Resolution (2026-12-09, lead decision under the owner's delegation):** The locked imagecodecs 2026.11.11 Windows wheel ships 68 upstream license texts in `imagecodecs/licenses/`, including `LICENSE-lcms2` (Little CMS, MIT); none of its bundled libraries is GPL or LGPL, so the preserved wheel notices satisfy them and no corresponding-source offer is needed. The remaining LGPL code is Qt and PySide6/Shiboken 6.12.0, dynamically linked, with source links in `THIRD_PARTY_NOTICES.md`; the Qt software OpenGL DLL is Mesa (MIT) and LLVM (permissive). The FFmpeg plugin and Tcl/Tk are removed. The Visual C++ runtime ships app-local under the owner's decision of 2026-12-08. The application's corresponding source is the source ZIP attached to the same GitHub release (GPLv3 §6). The 0.1.0 release candidate (`7931fff`) has these notices. The optional 7C OpenCV wheel item no longer applies: OpenCV is a main dependency whose only LGPL part, the FFmpeg plugin, is removed.
- **Follow-up (2026-12-12):** A bundled R8 star catalog would be the first shipped data file under a non-GPL license; its delivery is tracked in [Q-070](#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog).
- **Closure condition:** Record the applicable notices, matching source and redistribution terms for publicly distributed artifacts. Keep separately obtained data subject to its upstream terms.

### Q-008 - Linux and macOS support

- **Status / priority:** Deferred / P2
- **Opened / updated:** 2026-11-15 / 2026-11-15
- **Affected phase:** Future platform expansion.
- **Impact and evidence:** Candidate wheels matched the historical Ubuntu x86-64 and macOS arm64 targets. Native operation and packaging are unverified.
- **Current assumption:** Preserve portable engine code and isolate platform-specific behavior in adapters.
- **Next action / responsibility:** Revisit when the owner requests another platform and native test resources are available.
- **Closure condition:** Select the added OS and CPU targets and verify native installation, jobs, viewport, solver, and packaging on each added target.

### Q-009 - Dual FITS and TIFF workflows and camera RAW import

- **Status / priority:** Open / P2 (was P1; only camera RAW import is left)
- **Opened / updated:** 2026-11-15 / 2026-12-23
- **Affected phase:** Dual FITS and TIFF workflows throughout phases 1-4, Phase 5C band-local channels, and optional camera RAW import after a future scope decision.
- **Impact and evidence:** The [Phase 3A Windows fixtures](docs/phase-3a.md#windows-evidence) verified mono and RGB TIFF import and export, including samples, channel order, WCS, and coverage. The [Phase 3B desktop workflow](docs/phase-3b.md#verification) reopens a mixed FITS/TIFF project and renders it to TIFF. [Phase 4B](docs/phase-4b.md#windows-baseline-results) independently verified all samples and coverage in full-size mono FITS, RGB TIFF and mixed exports. [Phase 5C](docs/phase-5c.md#local-windows-results) verified band-local units and channel order with mixed mono and RGB membership. Camera RAW is deferred as an import-only feature.
- **Local preparation evidence** The public Nikon captures reproduce as seven linear RGB UInt16 TIFFs using isolated RawPy tooling. Four Nocturne RGB FITS cubes use Float32 TIFF derivatives under the current monochrome FITS input contract. Every covered sample and binary coverage code matched. [Public preparation and checks](docs/public-test-data.md#local-verification)
- **MOANA reference:** Four signed Float32 RGB TIFFs reopened with matching binary masks and sampled values. The offline diagnostic reads the calibrated scale directly. Production photo profile resolution requires UInt16 RGB TIFF. The source and preparation data are in `output/phase8d-public-validation-20261123/moana/`.
- **M33 follow-up:** Five new signed Float32 RGB TIFFs reopened with the original-size binary masks and verified sampled values. The legacy FITS omit row order. A detector hot-pixel comparison confirmed identity orientation between the lights and the supplied master dark. [M33 preparation and results](docs/phase-8d.md#moana-standard-replay-and-independent-m33-observations)
- **Current assumption:** Provide first-class support for both scientific FITS panels and linear TIFF panels across the pipeline. If camera RAW is requested later, use an open-source linear decoder and preserve relevant sensor and color metadata.
- **Progress** 2026-11-28. Camera RAW import is activated for stage R1 of the nightscape reorientation because the primary owner set is NEF. The plan uses `rawpy` with linear output and EXIF metadata. [R1 scope](docs/core_base_update.md#r1--fast-render-core)
- **Progress** 2026-11-29. The owner deferred RAW import until the other R1 items are done, because they do not depend on it. NEF sets stay developed outside the application until then.
- **Review (2026-12-23):** The FITS and TIFF part is verified in source and packages. The clean-machine run is tracked in Q-065. Camera RAW import is not implemented (no `rawpy` dependency), and the R1 items it waited for are done.
- **Progress (2026-12-23):** Camera RAW import is implemented on branch `raw-import` for the CLI and the desktop, with a project-wide white balance (manifest version 22) and package notices. Both owner sets run from RAW to export. [ADR-0045](docs/adr/0045-camera-raw-import.md) · [User guide](docs/guide.md#camera-raw-panels)
- **Next action / responsibility:** Published in beta 0.5.0b1, with the review fixes in 0.5.0b2 (2026-12-23) and with the background relink in 0.5.0b3 (2026-12-24). Owner: compare the RAW and TIFF exports of both sets by eye. Lead: Relink checks a RAW file in the background since 2026-12-23. OK in Mosaic Settings uses the values that the panel inspection already read; it opens the file on the UI thread only when chosen before the inspection has reached that panel; other camera models stay marked *not tested* until a real file was checked. [Design](docs/superpowers/specs/2026-12-23-raw-import-design.md) · [Implementation plan](docs/superpowers/plans/2026-12-23-raw-import.md). Earlier list: Repeat the [packaged Windows exports](docs/phase-3f.md#windows-evidence) on a clean Windows installation. Define and verify channel-specific calibration before enabling RGB photometric refinement.
- **Closure condition:** Validate FITS and TIFF sample integrity, metadata, memory, and reproducible import-to-mosaic workflows on Windows. If camera RAW is activated, establish separate acceptance criteria for the selected models.

### Q-010 - Foreground recognition, masks, and composition

- **Status / priority:** Investigating / P1
- **Opened / updated:** 2026-11-15 / 2026-11-21
- **Affected phase:** Phase 2 masked sky processing, Phase 3D mask editing, Phase 3E foreground alignment and composition, Phase 3F packaged acceptance, Phase 4 resource validation, Phase 6B real-scene validation, and Phase 7 panorama registration.
- **Impact and evidence:** [Phase 3D](docs/phase-3d.md#windows-verification) verifies local suggestions, manual overrides and masks, and exclusion of foreground from sky fitting. [Phase 3E](docs/phase-3e.md#windows-verification) verifies WCS-free alignment and exports, shared-reference placement, saved edits, and seams with partial and zero common coverage. [Phase 4A](docs/phase-4a.md#local-windows-results) reproduced all three desktop layers from a saved mixed project in the portable CLI. Small, rotated, and ambiguous terrain still needs manual review.
- **Current assumption:** The saved three-label mask selects the foreground support. Legacy correlation assumes the same raster size and scale. Version 7 control-point fits support anchored translation and similarity. Composition uses similarity placement and blends within valid common coverage.
- **Next action / responsibility:** Repeat the desktop review and exports on a fresh Windows installation. The local 7F PA4 replay retains six singleton groups. The reviewed overlaps have missing or insufficient saved ground support. The PA4 metadata and PASSTA rotation trials also exceed the frozen residual tolerance. Revisit calibration, viewpoint shift and omitted ground support before admitting these models or links. [7F results](docs/phase-7.md#7f-local-windows-results) · [PA4 pair review](docs/phase-7.md#initial-7a-measurements) · [7D results](docs/phase-7.md#7d-real-observation-results)
- **Closure condition:** Verify separate layer exports, saved edits and measured resource limits. Pass the Phase 6B diagnostics and the Phase 7 positive, held-out, negative and legacy checks on real captures. Account for the PA4 pair outcomes and document unsupported geometry.

### Q-011 - Optional generative fill for a visual seam

- **Status / priority:** Deferred / P2
- **Opened / updated:** 2026-11-15 / 2026-11-15
- **Affected phase:** Optional follow-on to the Phase 3 composition workflow.
- **Impact and evidence:** Uncovered regions may remain after aligning and cropping the sky and foreground layers. The baseline composite exposes the gaps.
- **Current assumption:** Evaluate fill as an opt-in local visual operation restricted to uncovered seam gaps. Keep its synthetic pixels and provenance separately identifiable.
- **Next action / responsibility:** Revisit after the crop and overlap controls are tested and the owner wants fill for remaining gaps. Evaluate open-source software, model weights, licenses, and local resource use then.
- **Closure condition:** If selected, verify that fill is confined to the selected gaps and its synthetic mask and provenance survive export. Scientific layer exports retain observed samples.

### Q-016 - Plate solve quality, incorrect-scale recovery and distortion

- **Status / priority:** Investigating / P1
- **Opened / updated:** 2026-11-17 / 2026-11-23
- **Affected phase:** Phase 3.6A quality/fixture freeze, 3.6D bad-scale recovery, 3.6E SIP/edge validation, 3.6F acceptance, 6C masked solve recovery, and 8D wide-field geometry.
- **Impact and evidence:** The [Mosaic Master comparison](docs/plate-solve-comparison.md) verified that the Seiza wrapper retains a supplied scale within 0.8–1.2 on blind retry and does not request SIP (`sip_order=0` in installed Seiza 0.48.2). The earlier ASTAP wrapper retained the supplied vertical FOV on blind retry. Geometry checks alone leave catalog accuracy at the edges unmeasured. Q-015 records the measured 40′ M42 blind limit.
- **Current assumption:** The source uses the common 15-match and RMS gate, Gaia's confidence check, unrestricted Gaia 0.1–120 arcsec/pixel recovery and a spatial holdout for application SIP promotion. The rerun of the original D05 and Gaia cases met their archive envelopes. ASTAP-only local FOV recovery retains pointing when both hints were supplied. [Measurements](docs/phase-36-results.md)
- **Phase 8D Nightscape evidence:** Direction estimates from masked sky windows recovered Gaia candidates on all three 35 mm and four 20 mm TIFFs. All seven failed the full-field held-out gate (2.58–6.87 px overall and 2.62–8.39 px at the edge). One 35 mm crop passed. Nine provisional same-series pair scores ranged from 2.91 to 4.73 nominal native px at P95. The per-panel reports are in `output/phase8d-public-validation-20261123/nightscape/`.
- **35 mm follow-up:** Regional Gaia matches and regularized SIP yielded three accepted masked-sky WCS solutions. Primary final P95 was 0.490–0.591 px overall and 0.489–0.537 px at the edge. All three fits also passed the larger disjoint Gaia audit. The primary overlap P95 was 0.482–0.611 native px. All three extra-sample overlaps missed 0.5 px at 0.888–1.046 px. The Lensfun rectification trial exceeded the per-frame catalog limits. [35 mm Nightscape results](docs/phase-8d.md#35-mm-nightscape-field-wide-gaia-refit)
- **35 mm overlap audit:** Preserve the WCS and the disjoint Gaia sample. The more elongated stratum had 0.976–1.056 px P95 versus 0.592–0.820 px in the next axis-ratio stratum. The outer radius gave 1.045–1.349 px versus 0.692–0.876 px at intermediate radii. Raw green flux had weak negative rank association with error. Gaia magnitude and FWHM did not explain the tails consistently. [35 mm held-out residuals](docs/phase-8d.md#35-mm-overlap-tails-on-independent-gaia-stars)
- **20 mm follow-up:** Regional Gaia fits accepted all four frames on two disjoint samples. Extra-sample whole-mask P95 was 0.676–0.962 px and edge P95 was 0.677–1.395 px. All six primary native overlaps missed 0.5 px at 0.606–0.896 px. The larger disjoint overlap sample reached 0.742–0.966 px. [20 mm results](docs/phase-8d.md#20-mm-nightscape-regional-gaia-validation)
- **Centroid validation:** The elliptical moment blend improved mean 35 mm selection pair P95 by 0.01987 px. With the same WCS and Gaia identities the larger independent sample worsened by 0.05054 px on average. Its refits exceeded 1.0 px overall on 35 mm frames 1 and 3 and 20 mm frames 008 and 009. All refit edge P95 values met 1.5 px. Only the SEP control on primary 35 mm pair 2–3 passed 0.5 native px. The larger sample gave 0.930 px on the published WCS for that pair. The held-out result excludes the alternative. [Centroid study](docs/phase-8d.md#nightscape-validation-of-elongated-star-centers)
- **Re-scoped** 2026-11-29. Under [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md) per-panel solves become anchor candidates. Wide-field distortion moves to the shared lens model and bundle adjustment of R2–R3. The R0 baseline solved 10 of 23 `panaroma1` panels and 0 of 7 public wide-angle panels; five `panaroma1` solves failed held-out P95 at 2.9–3.5 px.
- **Next action / responsibility:** In R3, measure the anchored bundle-adjustment residuals on the regression set. The research follow-ups below are deferred: obtain independent faint and elongated star support to distinguish centroid repeatability from geometric residuals. Evaluate a measured calibration on a matched Nikon body and lens if available. Keep independent edge and two-direction overlap checks for both focal lengths. The 6C D50 replay moved all three resource-limited candidates to association at 17.69–23.92 MiB. The shifted-control, held-out and edge-support failures still exclude those frames. Reuse those diagnostics when stronger PA4 sky support is available. Review the D80 Orion candidate's 1.02 px held-out whole-field P95 and the D20 M13 archive comparison of 0.452″ against the 0.451″ reference envelope. Assess Automatic recovery and additional real sparse fields within the existing budgets. [Phase 6C measurements](docs/phase-6.md#local-masked-solve-results) · [Dense catalog results](docs/phase-36-results.md#dense-astap-catalog-verification)
- **Closure condition:** The implemented match/RMS boundaries, bad-hint recovery, supported SIP/edge cases, legacy reuse and Windows source/portable regressions meet the frozen 3.6 gates with independently recorded errors. Planning alone does not resolve this topic.

### Q-020 - Additional XISF variants

- **Status / priority:** Deferred / P2
- **Opened / updated:** 2026-11-18 / 2026-11-18
- **Affected phase:** Phase 5A interchange and future XISF expansion.
- **Impact and evidence:** XISF permits block compression, non-attached storage, checksums and private astrometric metadata. The [Phase 5A checks](docs/phase-5a.md#local-windows-results) independently reopened raw attachments with FITS-compatible metadata. A compressed attachment produced a conversion diagnostic.
- **Current assumption:** Use a compatible XISF attachment or a supported FITS/TIFF file for interchange. Solve or attach a sidecar when the XISF panel needs celestial WCS.
- **Next action / responsibility:** Revisit when a representative workflow requires broader support. Check codec block sizes and bounded decode or staging, checksum cost, and native WCS agreement before extending the adapter.
- **Closure condition:** Reopen representative files from named external writers and verify data integrity, WCS, channel order, resources and packaging for each variant added.

### Q-029 - Configurable color photometry and optics

- **Status / priority** Deferred / P2
- **Opened / updated** 2026-11-21 / 2026-11-26
- **Affected phase** Phase 8 photo export and configurable corrections.
- **Impact and evidence** The owner opened `GHGH.tiff` from the original `20.TIF` and `21.TIF` pair in Photoshop at 100% layer opacity with the RGB channels. The screenshot shows black outside the panel footprints, a lifted sky background and visible overlap boundaries. On the same WCS grid and coverage, sampled median code values were 33,410 DN with `Use Preview Tone` and 7,878 DN with `Preserve Tone`. [Initial investigation](docs/phase-8-photo-mosaic-findings-and-recommendations.md) · [8B package evidence](docs/phase-8.md#8b-local-windows-package-results)
- **Current assumption** The linear-light SIP-3 refit reduced the reserved Gaia P95 on all four panels. The independent overlap P95 was 0.700 px for `20.TIF`–`21.TIF` and 1.200 px for PA4 `10.TIF`–`11.TIF`, above the 0.5 px target. The controlled 8C fits recovered the known exposure changes. The unchanged owner pair selected brightness Off after overlap validation. [Gaia holdout](docs/phase-8.md#8b-gaia-holdout-for-wcs-candidates) · [8C source results](docs/phase-8.md#8c-local-source-results)
- **8D evidence** The chain selected Standard and the cycle selected a global plane on the frozen crop. Both preserved the disconnected group and reproduced the same result after reordering. PA4 frames 19–22 retained Off after both global models exceeded coefficient bounds. The inspected DNGs yielded level mapping opcodes. Visible-band flat qualification and a measured lens calibration remain open. [8D reference and intake](docs/phase-8d.md)
- **Independent candidate** The public Nocturne M31 test yielded a three-frame raw Bayer network with two links below 0.5 px. Color interpolation moved the native-size RGB measurements above the target, and the frozen fit retained Off with weak rank. The separate PA4 full sky screen found no qualified network. [Independent M31 measurements](docs/phase-8d.md#independent-m31-candidate)
- **Stacked control** Three M31 pointing stacks passed the geometry gate on all three edges. Standard's 4.95% reduction on the selection regions fell short of the frozen gate, and both global fits lacked support. The stack-to-anchor aperture comparison recorded median differences of 1.28%–5.71% in magnitude. [M31 pointing-stack results](docs/phase-8d.md#separate-m31-pointing-stacks)
- **Calibrated control** SDSS M2 passed all three geometry checks. A 5.36% Advanced improvement in the final RGB residual came with median stellar flux ratios up to 38.30% below peer apertures. Fixed-gain backgrounds preserved the ratios but selected Off. The source CLI Standard workflow assigned gain 0.636 to one calibrated panel. [Independent calibrated SDSS panels](docs/phase-8d.md#independent-calibrated-sdss-panels)
- **Stellar gain control** The offline guard rejected the SDSS M2 Standard and Advanced gain candidates and accepted the injected gains on the wider owner crop. M31 retained Off. A positive Advanced result on an independently exposed network is still needed. [Independent stellar gain qualification](docs/phase-8d.md#independent-stellar-gain-qualification)
- **Production Standard** Beta 15 rejected M2's 0.636 gain on 147 independent stars and applied only offsets. The same source, desktop and console workflow retained the known 1.25 gain on the mixed-ICC control. The masked crop also passed the console check. [8D Standard results](docs/phase-8d.md#standard-local-windows-results)
- **Restored sky control** The SDSS M2 and M77 archives supplied the actual sky models removed from each scan. M2's unity-gain global plane improved final mean RGB P95 by only 0.036% over Standard. It preserved sampled coverage and kept the worst per-panel aperture-error P95 at 0.741%. The relative sky color leaves a measurable residual under any linked scalar correction at unity gain. [Restored sky results](docs/phase-8d.md#restored-sdss-sky-backgrounds)
- **Origin controls** M51 and M37 provide 14 catalog-validated exposures and a measured M37 detector flat. Both triplets missed the native overlap and Advanced improvement gates. M37 verified flat normalization, detector samples, binary coverage and WCS. Its archived flat pedestal is unresolved and only two to three final stars per edge moved across at least 1% flat response. Aperture repeatability was mixed. [Origin controls](docs/phase-8d.md#origin-broadband-exposures-and-detector-flat)
- **NIRCam flat reference** Three additive-calibrated dithered exposures replayed 12,327,893 detector samples, their binary masks and both propagated variance planes exactly against independent archive products. All three overlap P95 values were below 0.5 px. Aperture repeatability was mixed despite 340–680 px detector shifts. The edge with eight final stars crossing at least a 1% response change reduced that subset's P95 from 7.70% to 5.54%, while the final median error was −2.50%. [NIRCam flat results](docs/phase-8d.md#nircam-dithered-detector-flat-reference)
- **Wide NIRCam dithers** Six NRCB4 F200W exposures replayed 24,940,290 valid detector samples and matched all six masks and both variance planes. Ten overlaps passed geometry. Four supported a high-signal exposure comparison. One flat application reduced all four full-sample P95 values to 0.82%–2.58%, with three to seven final apertures per overlap. Only two scored pairs had a final star crossing at least 2% response difference. [Wide NIRCam dither results](docs/phase-8d.md#nircam-f200w-large-dither-flat-reference)
- **Calibrated M8–M20 sequence** Three independent five-exposure stacks reached 0.079–0.110 px native overlap P95. The unity-gain plane's final P95 was 0.19% higher than Standard. Selection-block color floors and spatial spans were comparable. [M8–M20 comparison](docs/phase-8d.md#calibrated-m8m20-exposure-sequence)
- **Expanded SDSS M2 screen** The best of 216 RGB sky-only cycles improved the global offset by 4.15%, below the 15% plane margin. A separate r-band run passed the sky-only check on 217 cycles. Its strongest cycle yielded only 1.27% final improvement relative to Standard after restoring the celestial signal. [Expanded SDSS screen](docs/phase-8d.md#expanded-sdss-m2-sky-screen)
- **Linked offset bound and M51 intake** The pooled RGB lower bound ruled out the frozen unity-gain plane margin on 125 of the 216 M2 sky-only cycles. The Bath M51 intake validated 13 of 24 red and green exposures. The three accepted red exposures missed the 0.5 px native overlap gate at 1.036–1.243 px P95. [Linked offset results](docs/phase-8d.md#linked-additive-correction-limits) · [M51 geometry intake](docs/phase-8d.md#bath-m51-geometry-intake)
- **Public library** The library adds 202 separate M8 exposures from the MOANA mosaic and the accompanying master darks and flats. Seven prepared wide-angle TIFFs from two nightscape sequences passed input reads. The first unmasked strict Gaia check yielded one rejected candidate and six timeouts. Documented, independently processed panels qualify for brightness testing when the processing preserves the measured sky variation and relative linear scale. [Public library](docs/public-test-data.md) · [Reference preparation](docs/phase-8d.md#reference-input-preparation)
- **MOANA four-night reference** Four disjoint 120 s RGB stacks passed all six native geometry checks (0.193–0.408 px P95). Standard passed the stellar guard and reduced final mean RGB P95 by 10.06% versus Off. The global plane improved by 0.085% over Standard in final blocks and fell short in selection. Sampled coverage was identical for all models. The measured diffuse comparison is relative to peer exposures. The source flat pedestal and absolute flux and diffuse references remain unverified. See `output/phase8d-public-validation-20261123/moana/comparison/photometry.json`.
- **Independent M33 follow-up** Three same-pointing nights reached 0.196–0.237 native px on 103–116 high-signal final stars per edge. The unscreened samples exceeded 0.5 px. The selection-block linked offset bound admitted unity-gain candidates. The free-gain offset lowered final RGB P95 by 13.74% relative to Standard, but its 0.695–0.697 gains shifted the two final reference-edge stellar medians to −23.13% and −27.05%. The unity-gain plane improved final P95 by 0.0043% versus Standard. The guarded choice was Off. The sparse cross-pointing chain also retained Off. Both comparisons retained their binary coverage and measured relative diffuse and aperture results on final blocks. [M33 brightness and reserved audits](docs/phase-8d.md#m33-brightness-and-reserved-block-audits)
- **Independent Pleiades follow-up** Three disjoint time stacks passed reserved native geometry at 0.135–0.149 px. The unscreened stellar P95 also passed. The linked spatial span was 0.98–1.48 times the RGB color floor across five candidate groups. The fixed-gain pre-screen admitted both fits. The free-gain rank ratios were below 0.00945 against 0.015. The unity-gain plane improved selection by 0.56% versus Off, below 15%, with unchanged final coverage. The final aperture and diffuse audits reproduced. The guarded choice was Off. [Pleiades measurements](docs/phase-8d.md#independent-pleiades-spatial-background-screen)
- **Stripe 82 gradient intake** Fourteen separately archived sky models around NGC 1087 supplied 91 pairs. The greatest selection spatial-span to RGB color-floor ratio was 0.260 against a priority of 2. The replay supplied no sufficiently coherent sky-only candidate for the scene test. [Stripe 82 intake](docs/phase-8d.md#stripe-82-gradient-intake)
- **Independent Lagoon 300 s follow-up** Four stacks use 35 new admitted lights. The chosen triplet passes native geometry at 0.137–0.250 px. One edge has a linked span 2.282 times the RGB color floor. All Advanced designs pass the rank check. Standard reduces final RGB P95 by 13.80% versus Off with stellar support, and all Advanced variants score higher than Standard. The final coverage is identical across variants. The new reports and earlier Lagoon 120 s control reproduce. [Long-exposure Lagoon results](docs/phase-8d.md#separate-300-s-lagoon-observations)
- **Visible flat checks** MOANA confirmed detector orientation and matched the RGB filter labels. Its flat bias history is unresolved and the recorded electrons per DN differ from the 120 s lights. The documented HST F606W flat comparison retained every native and sampled coverage mask. Two pairs met geometry and support at 0.072 and 0.106 px. Once-applied aperture P95 was 2.784% and 4.484%. One supported test star crossed at least 2% response and fell to 0.559% error with one application. [Visible-band flat-field results](docs/phase-8d.md#visible-band-flat-field-validation)
- **F438W RAW follow-up** The 47 Tuc wide-dither triplet supplies 44 and 15 distinct reserved stars crossing 2% and 3% measured response. Its CALWF3 bias- and dark-corrected RAW replay matches all 50,225,160 valid Once samples within the archive tolerance. All three pairs pass native geometry at 0.054–0.086 px P95 and all masks agree. Once reaches 3.887%–7.062% aperture P95 on complete reserved samples against the 1% target. On the strongest link, the five S/N ≥ 300 reserved stars crossing 3% improve from 1.293% Off to 0.666% Once and 1.263% Twice. Diffuse peer P95 improves versus Off on two pairs, with a persistent sky offset of about 0.015 e⁻/s on the third exposure. [F438W RAW and held-out results](docs/phase-8d.md#f438w-wide-dithers-from-raw)
- **F438W CTE follow-up** The three CALWF3 FLCs match the RAW-derived Once output on all 50,187,153 valid pixels within tolerance. Native geometry stays below 0.110 px P95 with the corrected centroids. With all 122 test memberships on shared valid support, pooled Once P95 moves from 6.664% to 6.619%. The three CTE pair scores are 3.956%, 6.580% and 12.062%, all above 1%. The CTE changes are larger for fainter stars. Residual errors have weak rank relationships with detector transfer distance. A shared core mask increases one error, and the clear-core sample still misses the target. The replay matches the coverage, diffuse and detector results. [F438W pixel CTE results](docs/phase-8d.md#f438w-pixel-cte-follow-up)
- **Independent F606W flat replay** The 11444 LMC series and same-configuration 47 Tuc repeat match all 100,351,695 valid FLC samples with one flat application. All six LMC overlaps meet native geometry at 0.052–0.093 px P95. All miss the complete held-out 1% flux target with Once P95 of 1.464%–7.792%. Four also miss the 15-star support floor. The largest dither has 21 and seven common stars crossing 2% and 3% response, with two and zero in the test blocks. The 40.61 px repeat gives 1.871% Once P95 and 0.699% robust scatter with a 0.166% median response change. Native and sampled coverage agree across modes. The F438W CTE regression reproduced all results and masks. [Independent LMC and repeat results](docs/phase-8d.md#independent-lmc-f606w-flat-replay)
- **Independent F606W repeatability** The original 47 Tuc 14-star test reproduces three errors above 1% and Once P95 of 1.871%. Three separate 348 s GO-12379 FLCs in the same hardware configuration supply 95–102 frozen test stars per pair in 42–43 blocks. Both geometry directions reach 0.019–0.035 px P95. The selected 10 px annulus median reaches 3.952%–5.107% full-sample flux P95, with 22–30 stars above 1% per link. A robust sky plane loses on the selection sample and also misses the test gate. The S/N ≥ 300 diagnostic still exceeds 1%. The earlier F606W and F438W numerical references reproduce. [Independent repeat and per-star evidence](docs/phase-8d.md#independent-f606w-repeatability-control)
- **F606W aperture-profile repeat** On the shared 3, 5, 7 and 10 px support, the original 47 Tuc pair and the opened GO-12379 triangle supply 19 distinct stars with a significant 5/10 profile change by the diagnostic rule. A separate three-exposure Visit 07 holdout excludes previously opened test stars and passes both native geometry directions at 0.017–0.026 px on 78–92 stars per link. Selection retained the 10 px aperture after the spatial 5-to-10 px correction raised P95 on one selection link. The complete 10 px test reaches 2.350%–4.337% P95, against a 1% target. Changes in the neighbor-axis wing asymmetry have the strongest association with the 10 px errors (Spearman ρ 0.539, 95% sky-block interval 0.408–0.644). A repeated localized contribution on `obq` leaves blending, profile change and detector artifacts to distinguish. The new and earlier numerical references replay. [Profile and independent holdout results](docs/phase-8d.md#f606w-aperture-profile-repeatability)
- **F606W native residual follow-up** The opened `obq` impulse is confined to that exposure at the observed amplitude. Three separate no-injection F606W exposures place its sky counterpart on UVIS1 and permit a separate probe of the original UVIS2 pixel. Neither location repeats the excess. All three independent links pass both native geometry directions at 0.049–0.063 px P95 and miss the 1% flux gate at 4.680%–6.049% on 30–34 stars per link. No fresh star meets the frozen compact-wing rule. One fresh star shows distributed wing residuals as well as an exposure-local peak in a post-score check. The origin of the remaining wing signal is unresolved. [Native results and replay](docs/phase-8d.md#native-residual-follow-up)
- **Independent local F606W PSF test** Three unscored 30 s no-injection exposures supply 117 frozen test memberships. The train-only local PSF predicts the 3–5 px direction and magnitude on `hrq–c0q` and `hrq–hgq`. The improvements outside the native 3 × 3 peaks are uncertain. Every 5–10 px link has higher magnitude error than the zero-change reference, with two to six well-signed changes per link. No overlap supports both rings. Both geometry directions pass on every link, with unchanged 10 px photometry at 1.752%–2.403% P95. [PSF measurements and replay](docs/phase-8d.md#independent-local-f606w-psf-test)
- **Independent within-pixel F606W PSF** Four 348 s Visit 07 exposures supply 357 fresh test memberships. The explicit x/y slopes raise outer-ring MAE against both the previous local PSF and zero on all six pairs. All paired intervals favor the comparisons and only 4–8 stars per pair have well-signed outer changes. All six links pass geometry and miss the 1% full-sample aperture limit at 2.455%–6.828% P95. [Within-pixel PSF results](docs/phase-8d.md#independent-f606w-within-pixel-psf-test)
- **F606W two-axis half-pixel screen** GO-11680 Visit 02 confirms the commanded half-pixel phase on both axes in a fresh 610 s pair. The six matches have median fractions of 0.570 px in x and 0.543 px in y. One of two test stars survives common pixels and zero survive same-chip donor support. PSF and 10 px photometry remain unevaluated. [Archive screen and reproducible evidence](output/phase8d-f606w-half-pixel-20261124/README.md)
- **Richer-field F606W follow-up** The registered extension measures 109 fresh links. None of the 34 nominal half-pixel links realizes the two-axis majority. M5 has 206 matched stars and seven jointly in range. Relative field rotation is about 0.90°. A common archived IDC WCS recovers eight matches for the Omega Centauri pair and two are jointly in range. [Richer-field result and replay](docs/phase-8d.md#richer-field-f606w-follow-up)
- **Compact same-visit F606W screen** Eighteen new configuration-matched links have documented compact diagonals. Two GO-16361 pairs realize both centroid phase limits with verified guiding. Each has a single fresh UVIS1 match, zero qualified test stars and inadequate donor support. The held-out PSF and 10 px tests remain open. [Compact dither archive screen](docs/phase-8d.md#compact-same-visit-f606w-dither-screen)
- **Same-orbit F606W stellar field preflight** The targeted intake checks 348 roots across 99 visits. Seven fresh configuration-matched links lack a two-axis half-pixel command. The nominal NGC 1835 diagonal is on shutter B. Its same-acquisition shutter-A pair yields zero reciprocal matches and no test sample. [Stellar field preflight](docs/phase-8d.md#same-orbit-f606w-stellar-field-preflight)
- **M5 F606W acquisition** Public MAST supplies 12 FLCs in the targeted field and no long shutter-A pair within one acquisition. GO-12517 Visit 13 confirms the realized two-axis shift for pointing only, with 138/270 matches from a B/A pair. A dedicated four-exposure worksheet is ready for an allocated visit and APT validation. [M5 acquisition and worksheet](docs/phase-8d.md#m5-f606w-acquisition-check)
- **M5 APT feasibility** The four-exposure local visit fits one orbit in APT 2026.5.1 with one modeled acquisition and zero overruns. Visit Planner gives three potential visibility windows. Actual guide-star selection and observing allocation remain pending. [APT feasibility](docs/phase-8d.md#m5-apt-feasibility-check)
- **Bat and Wing selection screen** Five fresh 60 s stacks from 45 disjoint MOANA lights pass all ten selection geometry checks at 0.104–0.162 native px P95. The strongest shared variation is 1.064 times the color floor and the strongest cross-pointing link has R–B correlation −0.327. No triplet passes intake. The best rejected triplet retains Off on selection. The final reserve stays sealed. Both Lagoon controls and the M33 gain veto replay exactly. [Bat and Wing decision and replay](docs/phase-8d.md#independent-bat-and-wing-selection-screen)
- **ZTF and M51 archive intake** North America fields 730 and 768 supply 18 frozen ZTF observations. Repeated HTTP 503 leaves five of 36 products. The HST M51 fallback gives four calibrated panels, 5–96 selection samples per link, and zero usable native geometry links. The final blocks remain reserved and the separate reversed-order replay matches. [Archive and M51 results](docs/phase-8d.md#ztf-archive-intake-and-hst-m51-fallback)
- **Recovered ZTF network** All 36 products for the 18 frozen exposures verify. Retaining source annotations restores all 15 native geometry links at 0.051–0.088 px P95. The strongest shared variation is only 0.180 times the RGB color floor and no triplet qualifies. The best rejected triplet retains Standard on selection. The final reserve stays sealed. [ZTF selection and replay](docs/phase-8d.md#recovered-ztf-north-america-nebula-network)
- **Orion OSC screen** The independently exposed 2 × 2 broadband mosaic qualifies four links after strict catalog solving. The largest qualified shared span is 0.620 times the RGB color floor. It reaches 0.708 in the flat-bias sensitivity run. The leading rejected triplet retains Standard on selection, and final blocks remain reserved. [Orion measurements](docs/phase-8d.md#orion-simultaneous-broadband-rgb-screen)
- **Elephant Trunk intake** The publisher confirms a broadband OSC mosaic with four pointings. The audit checks all 240 short calibration headers. The closest flat and short dark are 9.1 °C apart, leaving the additive flat correction unverified. The candidate stays at intake, and both the selection and final reserves remain closed. The receipts and downloaded bytes match a separate retrieval. [Calibration audit](docs/phase-8d.md#elephant-trunk-broadband-and-calibration-intake)
- **Public broadband archive search** Six 3AM and three MILAN observing ZIPs expose 4,677 science FITS and zero named calibration companions. The 3AM North America and Pelican samples use the LP dual-band mode. The MILAN sessions lack native flat provenance. Both scoring reserves stay closed, and the independent retrieval reproduces the nine sample FITS checksums and the archive receipt. [Archive results](docs/phase-8d.md#public-broadband-calibration-archive-search)
- **GROND matched-flat source** Same-night optical flats and darks calibrate two candidate triplets. J1016+0419 falls short of the geometry support threshold. The independently exposed 2XMMJ1745-2902 field retains 10, 10 and 11 flats across g′, r′ and i′. Its three r′ links qualify at 0.1029–0.1315 native px P95 on 49–56 selection stars. The same-night archive frames and reversed replay verify. [GROND source and geometry](docs/phase-8d.md#grond-observations-with-same-night-optical-flats)
- **GROND RGB selection** The common training and selection geometry qualifies all three links. The linked spatial spans reach 0.609, 0.374 and 0.491 times the color floor, with a negative channel-pair correlation on each link. Zero links meet network admission. Standard is the selection diagnostic result. Fixed-gain alternatives miss the improvement gates and free-gain fits lack rank. The final reserve stays sealed. The source receipts, binary masks and reversed comparison verify. [GROND selection and repeat commands](docs/phase-8d.md#grond-rgb-coherence-and-selection)
- **Canon Whirlpool OSC selection** The same-session ISO 800 triplet passes three relative links at 0.429–0.479 native px P95. All nine channel-pair correlations are positive. The shared span tops out at 0.999 times the color floor. The rejected network retains Standard on selection with the final reserve sealed. The independent replay matches samples, masks and reports. The 19 °C flats use their own shielded pedestal with the remaining warm spatial additive term unverified. [Whirlpool results](docs/phase-8d.md#same-session-canon-whirlpool-osc-screen)
- **Jellyfish ISO 100 calibration** All 45 Jellyfish calibration headers verify. Its 17 ISO 100 flats are 2.5 s at 21–22 °C. All 28 named additive exposures are ISO 800 at 11 °C. Five companion archives share the same flat identities and add 87 ISO 1600 additive identities. The 132-header audit finds zero ISO 100 bias or dark matches. The candidate remains at calibration intake and its RGB reserves stay sealed. [Header results and repeat command](docs/phase-8d.md#jellyfish-iso-100-calibration-audit)
- **Jellyfish shielded pedestal** All 17 ISO 100 flats verify. The two masked strips agree to 0.386 DN P95. The same-frame phase estimator reaches 0.959 DN P95 on the held strips' 64-row bands, ahead of the other-frame, scalar and row-band estimates. Frame-to-frame variation is 1.021 DN in G1 and at most 0.156 DN in the other phases. The active-area additive term remains unverified. The independent replay matches and RGB reserves stay sealed. [Pedestal measurements and rerun](docs/phase-8d.md#jellyfish-shielded-pedestal-repeatability)
- **Jellyfish active-area additive fit** A free intercept improves reserved calibration prediction by 22.6% in mean P95. Independent training-half maps disagree by 492–920 DN P95. The full-training and reserve fits share spatial structure and differ by 105–200 DN. The illumination zero remains unconstrained, and RGB scoring stays sealed. The reverse replay matches both receipts and 17 source hashes. [Identifiability evidence](docs/phase-8d.md#jellyfish-active-area-additive-identifiability)
- **Jellyfish zero-light search** All 677 remaining CR2 headers from the six archives match the reference camera body. Zero have ISO 100. The only matches to the full capture settings among 809 distinct CR2s are the 17 illuminated flats. The local inventory yields no verified zero-light sequence. The archive replay matches and the RGB reserves stay sealed. [Search results](docs/phase-8d.md#jellyfish-same-detector-zero-light-search)
- **SkyMapper DR4 Rho Ophiuchi** Nine new g/r/i exposures supply three independent linear RGB panels. Zero overlaps qualify on native stellar geometry. The largest common spatial span is 0.0400 times the RGB color floor. Free-gain candidates miss the rank gate on every link. Independent replay matches the decoded source data and selection measurements. Final blocks stay sealed. [Alternate source results](docs/phase-8d.md#skymapper-rho-ophiuchi-selection-screen)
- **CFHT MegaCam M13** Nine short Elixir exposures on CCD 12 supply independent g/r/i panels. An affine refinement fit on training blocks qualifies three links at 0.270–0.331 native px P95. The strongest common spatial span reaches 1.712 times the color floor. The unity-gain Advanced offset improves selection mean P95 by 1.202% and `5.034e-7`, below both limits. Off ties Standard, and final samples stay sealed. Both sets of data, masks and comparison measurements replay. [Results and repeat commands](docs/phase-8d.md#cfht-megacam-m13-short-exposure-selection)
- **CFHT detector extension and visible flat** The seeded CCD 13 triplet qualifies all native links at 0.303–0.402 px. The best shared spatial-to-color ratio is 1.546. Both full five-dither screens reject every triplet. Their native geometry qualifies 19 of 20 links. The archive's exact red flat yields seven selection memberships at 2% response across both CCDs and zero at 3%. Replays agree, with the RGB and optical reserves sealed. [Detector and optical results](docs/phase-8d.md#cfht-adjacent-detector-and-five-dither-screen)
- **Revisit trigger** Owner request (Phases 8D–8F frozen by [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md) on 2026-11-29). R5 implements visual vignetting, gain and gradient matching without these research gates. Resume a candidate when a qualifying observation or calibration becomes available, or the owner schedules the feature. Advanced and optical candidates require production preview and export verification after qualification. Additional optical fits, joint exposure and illumination fitting, seam methods, bracket response and HDR remain deferred. [Phase 8 closure](docs/phase-8.md#phase-8-closure)
- **Next action on revisit** Obtain a calibrated independent RGB network with coherent spatial variation on two or more overlaps. Keep the Lagoon and M33 controls. For visible optics, use a reference with stronger measured flat response leverage. For the locally checked F606W M5 path, obtain observing time and confirm guide stars through the allocated program. Require at least 15 precision-qualified test stars in three blocks after common-pixel and donor screening. Run the wider-dither screen after every geometry-qualified link reaches full-test flux P95 at or below 1%. Arrange a separate Windows 11 x64 environment for portable acceptance. Jellyfish remains at calibration intake pending matching original capped CR2s. Track wide-field lens calibration and overlap under Q-016. Retain the NIRCam, MOANA and visible HST references. Prepare stable exposure brackets and separate lookup-table, rendering-intent and black point controls. [Delivery stages](docs/phase-8.md#delivery-stages)
- **Closure condition** Each shipped method exposes its data requirements, effective settings and fit diagnostics. Verify source preservation, desktop/CLI parity, reproducible tagged photo export and scientific output parity on the frozen cases.

### Q-035 - Desktop panel import and sky preview latency

- **Status / priority** Open / P2
- **Opened / updated** 2026-11-26
- **Affected workflow** Add Panels, first sky preview, and repeated previews on large TIFF inputs.
- **Impact and evidence** Two real 6000 × 4000 RGB TIFFs took about 2.5 s to add while foreground detection scanned 48 million source pixels. Each CPU overview requested 232 million source pixel positions across 240 TIFF windows. The first proxy arrived in 3.0–9.1 s and the overview took 11.1–18.3 s. [Source measurements](progression.md#2026-11-26---desktop-diagnosis---measured-panel-import-and-sky-preview-latency)
- **Current assumption** The R1 decode cache, warp grids and parallel CPU tiles replace the earlier GPU compute sampler, which was retired on 2026-11-29 ([ADR-0038](docs/adr/0038-retire-gpu-preview-compute-sampler.md)). The R4a GPU mosaic viewer is the planned interactive path.
- **Progress** 2026-11-28. A saved two-panel M31 merge exported in 3.68 s. A 91.5 MP sRGB TIFF grid took 16.3–34.0 s for an overview, with sRGB decode and TIFF window reads dominating. A rotated panel expanded a 128 × 128 tile into a 1243 × 2093 source window and split it 86 times. Saved source masks keep the GPU path off. [Merged-mosaic measurements](progression.md#2026-11-28---diagnosed-merged-mosaic-render-latency)
- **Re-scoped** 2026-11-29. R1 (decode cache, warp maps, parallel tiles) addresses this topic. The R0 baseline rendered the 10-panel `panaroma1` export (16995 × 18323 RGB) in 492 s on the CPU with a 104 MiB peak.
- **Progress** 2026-11-29. R1 decode cache and pyramid wired into photo preview and export. Saved `t2` project (8917 × 10259, two sRGB TIFFs): overview 13.1 s → 1.8 s at a 512 edge and 15.6 s → 3.8 s at 1024 once cached; the first, cache-building run took 7.8 s.
- **Progress** 2026-11-29. Photo panels sample with `cv2.remap` and float32 accumulation. Warm `dsfsf` preview 0.93 s → 0.63 s at a 512 edge; `t2` 1.62 s → 1.34 s at 1024, with identical coverage.
- **Progress** 2026-11-29. Parallel tiles with an ordered writer and scaled budgets: warm 4096² photo exports 12.7 s → 1.7 s against the previous commit; `t2` preview at a 1024 edge 1.40 s → 0.42 s.
- **Progress** 2026-11-29. Warp interpolation through BLAS weight matrices halves the one-worker map stage; eight-worker 4096² photo exports 1.76 s → 1.41 s (`t2`) with identical pixels.
- **Progress** 2026-12-01. R4a acceptance from source: warm `t2` desktop previews show the first frame after 0.19–0.23 s and the GPU view after 0.35–0.39 s, and complete in 0.56–0.61 s; the coarse proxy now comes before the GPU scene. [R4a acceptance](progression.md#2026-12-01---r4a-t2-acceptance-run-and-the-coarse-proxy-before-the-scene)
- **Progress** 2026-12-02. The owner checked the packaged beta 39 GPU view on `t2`, and R4a is closed. [R4a closure](progression.md#2026-12-02---r4a-closed-after-the-owner-check-of-beta-39)
- **Next action / responsibility** Close with the R1 preview and export targets. Measure first-frame latency with cold files on representative local and external storage. Track foreground import scanning separately from sky preview. The first original TIFF preview took 14.45 s while the repeat took 2.35 s on this workstation.
- **Closure condition** Verify improvement on representative real projects with cold and warm measurements, documented peak memory, responsive cancellation, and unchanged reference WCS, coverage, and export results.

### Q-041 - Slow project storage can block desktop input

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-28 / 2026-12-25
- **Affected workflow** Open Project, Recent Projects, project-file drops and Remove Unavailable Projects.
- **Impact and evidence** Project loading and recent-path checks run on the GUI thread. During an M17 replay, injected file access latency of 300 ms delayed a 10 ms GUI timer until 306 ms.
- **Next action / responsibility** Move the file work into cancellable desktop jobs and preserve the existing save or discard choice. Check input response and availability feedback with delayed and disconnected storage. [Workspace intake](docs/phase-10.md#10c-workspace-restore-and-project-start)
- **Resolution (2026-12-25, branch `small-items`)** Open Project, recent projects, project drops and Remove Unavailable Projects read files in cancellable background jobs. The jobs also check the panel files, so the window thread reads none of them while a project opens. A cancelled or failed opening keeps the project. With 400 ms added to loading, the longest gap of a 10 ms window timer stayed below 200 ms in the test. Not tried on a disconnected network drive. Still on the window thread: the panel file checks after later edits, and the look for the star catalog folder, which can stall if that folder is on a slow drive. [Entry](progression.md#2026-12-25---small-open-items-q-041-q-042-q-057-q-071)
- **Closure condition** Project opening and recent-path verification stay responsive during slow or unavailable file access and never replace a project after cancellation.

### Q-042 - Export review checks the output byte limit after confirmation

- **Status / priority** Resolved / P3
- **Opened / updated** 2026-11-28 / 2026-12-25
- **Affected workflow** Desktop export review when the estimated output exceeds the project byte limit.
- **Impact and evidence** M17 review offered scientific output formats with a one-byte limit. The FITS writer rejected the confirmed export before creating a file.
- **Next action / responsibility** Share destination-independent output-size limits with export review and keep exact format and destination checks in the writers. [Export review](docs/phase-10.md#10g-export-review)
- **Resolution (2026-12-25, branch `small-items`)** The review and the writers compute the smallest file size with one function ([`output_size.py`](src/astromosaic/io/output_size.py)). The review disables formats over the project's limit and names the size and the limit; with no format left, Export stays disabled. The writers keep their exact checks, because headers add a few KiB. The desktop has no setting for the limit (2 GiB by default; the CLI sets it when it creates a project), so the message suggests a crop or a coarser scale. [Entry](progression.md#2026-12-25---small-open-items-q-041-q-042-q-057-q-071)
- **Closure condition** Review reports options that cannot fit before the file picker opens. Changing the budget or format yields consistent decisions in the review and actual export.

### Q-045 - Nightscape reorientation inputs and targets

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-28
- **Affected workflow** Stage R0 of the [nightscape reorientation plan](docs/core_base_update.md#r0--reorientation-records) and every later stage gate.
- **Impact and evidence** The owner chose wide-angle nightscape mosaics as the primary use case, moved scientific mode fully to the background and required multi-anchor placement instead of a single solved panel. The regression set lacks a multi-panel owner nightscape and a fisheye or ultra-wide set. The speed and quality targets are initial proposals that have not been measured on the current build. [Decisions](docs/core_base_update.md#23-owner-decisions-recorded-2026-11-28) · [Targets](docs/core_base_update.md#22-success-measures)
- **Current assumption** Test1 is the primary gate. The public 20 mm and 35 mm TIFFs stand in for short focal lengths. OpenCV is the preferred resampling dependency pending the R1 packaging check.
- **Progress** 2026-11-28. The owner supplied `panaroma1`: 23 Nikon D5300 NEF panels at 24 mm, f/4, 10 s and ISO 6400, untracked, in three rows captured over 18 minutes. The upper row is almost sky-only. The files stay local under the ignored `data/` folder. Because the set is NEF, camera RAW import moves into R1 and Q-009 is activated. [Regression set](docs/core_base_update.md#10-validation-approach)
- **Progress** 2026-11-29. Baseline on the current build: `panaroma1` solves 10 of 23 panels; the 10-panel export needs an 8 GiB output limit and an explicit surface-brightness flag, then takes 492 s. Test1 cannot merge (Panel 2 fails). The public 20 mm and 35 mm sets solve 0 of 7. No fisheye set or M31 control was measured. [Baseline entry](progression.md)
- **Progress** 2026-11-29. Recorded [ADR-0034](docs/adr/0034-nightscape-product-reorientation.md), architecture plan revision 4.0 and the [regression manifest](docs/regression-set.md) with file hashes. Phase 11 and ADR-0033 are superseded; Phases 8D–8F are frozen; Q-016, Q-035 and Q-044 are re-scoped.
- **Progress** 2026-11-29. The owner confirmed the Section 2.2 targets and started R1.
- **Review (2026-12-23)** The regression manifest exists, the owner accepted the targets (2026-11-29) and nightscape releases have shipped since 0.1.0. Two planned items are not in the code: camera RAW import (R1, Q-009) and multiband blending with optimized seams (R5b; panels blend with feathering). Only two sets are missing: a fisheye or ultra-wide set and the M31 FITS control. The owner can close this topic by dropping both.
- **Next action / responsibility** The owner reviews the baseline mosaic visually and optionally supplies a fisheye or ultra-wide set. The agent locates or recreates the M31 FITS control.
- **Resolution (2026-12-23)** The owner dropped the fisheye or ultra-wide set and the M31 control from the regression set.
- **Closure condition** The regression manifest with hashes exists, baseline metrics are recorded for every set and the owner accepts the R1–R7 targets.

### Q-046 - GPU mosaic viewer scope and the compute sampler

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-29 / 2026-12-23
- **Affected workflow** Desktop sky preview; stage R1 (masked-panel GPU item) and the new [R4a GPU mosaic viewer](docs/core_base_update.md#r4a--gpu-mosaic-viewer).
- **Impact and evidence**
  - The [ADR-0031](docs/adr/0031-gpu-sky-preview-sampling.md) compute shader puts only the four-neighbor weighted sum on the GPU. Mapping, neighbor gathering, blending and toning stay on the CPU.
  - On one synthetic 512 × 512 three-channel tile it took 43.7 ms, against 12.3 ms for `cv2.remap` and 33.9 ms for the float64 reference.
  - It also forces previews onto one worker.
  - Masked panels were not excluded from it. They read through the tile reader and then use the shader.
  - The native parity test (`ASTROMOSAIC_TEST_OPENGL=1`) fails on the PA4 photo pair, where tone levels differ at the 5th digit (0.0100474 vs 0.0100479). The cause is that CPU photo previews have used `cv2.remap` since the R1 sampling change, while the shader computes exact float64 bilinear values. M17 still passes.
  - [Viewer design](docs/core_base_update.md#61-gpu-mosaic-viewer)
- **Current assumption** The PTGui-style viewer (Section 6.1) replaces the sampler in R4a. R4a starts after R1 and runs alongside R2 and R3. Testing covers the owner's NVIDIA RTX 4070, while other GPUs use the CPU fallback whenever a check fails. While the view is settling, the viewer shows a feather blend, then switches to CPU final-blend tiles.
- **Progress** 2026-11-30. R4a started after R3 (owner decision 5). The offscreen compositor core matches the CPU warp and visual sampling on the RTX 4070 and needs only OpenGL 3.3 ([ADR-0039](docs/adr/0039-gpu-mosaic-viewer.md)). 2026-11-29. The owner chose to retire the compute sampler now. It was removed together with the `PreviewInterpolator` hook, the TIFF point reads and the one-worker preview restriction. The native parity test that compared the two paths was deleted. [ADR-0038](docs/adr/0038-retire-gpu-preview-compute-sampler.md)
- **Review (2026-12-23)** The viewer is complete and the owner accepted it on 2026-12-02 (beta 39, `t2`); the compute sampler is gone. Only items 2 and 3 below are open. Proposal: support is reported for the tested NVIDIA GPU only, with the CPU fallback elsewhere; the settled view follows the blend that the export uses.
- **Next action / responsibility** The owner decides (item 1 is settled: R4a follows R3):
  1. ~~Start R4a right after R1, or after R3.~~ After R3.
  2. Which GPU families must be supported.
  3. Whether the settled view must show the final multiband blend.
- **Resolution (2026-12-23)** The owner accepted the proposal: support is reported for the tested NVIDIA GPU, other cards fall back to the CPU, and the settled view follows the export's blend. Testing on other cards is a planned goal, [R10](docs/core_base_update.md#r10--gpu-viewer-on-other-graphics-cards).
- **Closure condition** The owner's remaining choices are recorded in the plan.

### Q-047 - R2 link acceptance margin and agreement with plate solves

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-29 / 2026-12-23
- **Affected workflow** R2 panel graph (`astromosaic align --links-only`) and the R3 anchor consistency check that will use its links.
- **Impact and evidence**
  - Synthetic controls without true overlap reach 14–21 inliers against acceptance thresholds of 28–32 computed from star density. Refinement gathers chance matches, so the margin is thinner than the expected-chance count alone suggests. True links have 439–653 inliers.
  - On the `dsfsf` pair, the link's fitted focal length (5,960 px) matches the Gaia solves (5,963 px). With the link's focal length and k1, the solves fit the camera model at 85–87″ RMS, against 225″ with an undistorted lens. The relative rotation still differs from the solve-derived rotation by 6.0′ (about 10 px at 34.6″/px), above the link residual P95 of 3.3 px.
  - `panaroma1` has not been run, because its TIFF derivatives are in `output/`, which this environment cannot read.
  - Real control, 2026-11-29: Test1 and `dsfsf` star lists are matched across projects after quarter turns (`tools/link_control.py`). That gives 64 pairs of real but unrelated star fields, with 0 false links. The strongest result reached 57% of its threshold (20 inliers against 35 needed).
  - `panaroma1`, 2026-11-29: all 23 panels link into one component (72 links). With the shared group lens, loop closures are median 9.5′, P95 66′ and max 104′ (on 4–5, with 48 inliers). Against Test1 stars, 368 cross pairs give 0 false links, and the strongest reached 73% of its threshold.
  - Not a false-link control: `dsfsf` shares sky with `panaroma1` (its panel 1 center equals `panaroma1` panel 20 at RA 345.8°, Dec +38.2°). Its 114 "control" links are true overlaps. Quarter turns are camera roll, so the control only works for unrelated sky.
  - The R0 baseline Gaia solves of panels 6 and 7 (Dec −36° and −25°) disagree with their star-linked neighbors. With the fitted lens, the solves fit the camera model at 590–1,530″ RMS.
  - R3 anchors, 2026-11-29: against the bundle-adjusted frame, all 10 R0 solves (panels 6 and 7 included) fit the lens model at 0.4–3.1 px RMS on their central 20° crop and agree on one frame orientation within 0.12° (0.006–0.067° from the combined orientation). The earlier 590–1,530″ came from fitting the whole field, where the TAN models depart from the lens by about 28 px RMS; panels 6 and 7 are not wrong solves. With panel 6 moved by 3° and panel 7 rolled by 2°, both still fit the lens at 1.7 and 3.0 px, and the consistency check rejects them.
  - Test1 detection took 7.1 s in the morning and 13–17 s later, for both the committed and the current code. A SEP microbenchmark stayed unchanged and CPU load read 0%, so the 10 s target depends on the host state.
  - R3 relative bundle adjustment, 2026-11-29: on `panaroma1` the spanning-tree loop closures drop from a median of 9.0 to 0.35 px, and the overlap residual reaches P50 0.34 and P95 0.81 px once the principal point (+30, −36 px) and k2 are fitted. The 4–5 link drops from 116 to 0.7 px, so it was a lens-model error, not a false link. Without the principal point, P50 stays at 2.4 px.
- **Current assumption** Links are accepted on the density-based count test. The 6′ difference comes from the single-k1 lens model and the solves' SIP terms, and the R3 bundle adjustment resolves it.
- **Product-first update (2026-11-29)** By [ADR-0034 decision 9](docs/adr/0034-nightscape-product-reorientation.md), a panel with a verified star link to the placed network is placed (*linked*) without its own catalog match. A false link would now place a panel wrongly rather than only mislead a hinted solve, so the link acceptance margin carries more weight. R3 adds loop-closure and bundle-residual checks that flag a collapsed link.
- **Next action / responsibility** Agent: add a residual-based check (for example a false link's P95 near the final radius) if a real shuffled-pair control produces a false link. Owner: run `astromosaic align <panaroma1 project> --links-only` and share the JSON report. R3: done for orientation (0.12° agreement); the remaining few-pixel differences between individual solves and the frame wait for whole-field catalog matching (Section 5.3 step 5).
- **Resolution (2026-12-23 review)** The closure condition is met by the 2026-11-29 and later runs: all 23 `panaroma1` panels link, 0 false links in 368 + 64 cross pairs, overlap residual P50/P95 0.34/0.81 px against the 0.5/1.0 px target. In the central third the derived WCS agree with the three SIP-3 Gaia solves within a 0.30-0.43 px median; the TAN-only solves differ by 0.75-3.0 px because they have no distortion terms. A residual-based check is added only if a false link ever appears.
- **Closure condition** The `panaroma1` adjacent pairs link with no false link in a shuffled-pair control, and the R3 rotations agree with verified solves within the overlap residual target.

### Q-048 - Extended lens terms fitted from few links

- **Status / priority** Open / P2
- **Opened / updated** 2026-11-29
- **Affected workflow** R3 relative bundle adjustment (`astromosaic align`) and every later render that uses its lens.
- **Impact and evidence**
  - The adjustment fits the focal length and k1, then tries k2 and the principal point with at least 400 matches. It keeps them when the P95 residual drops by at least 10%.
  - Test1 has one link (439 matches). The extended terms lower P50/P95 from 1.07/2.99 to 0.19/0.52 px, but give k1 +0.12, k2 −0.29 and a principal point of (+26, +16) px. These values are fitted only on the overlap and may bend the parts of the frame outside it.
  - `panaroma1` (72 links, 20,075 matches) gives k1 −0.080, k2 +0.022 and (+30, −36) px, spread over whole frames.
  - Catalog matches, 2026-11-30: on `panaroma1`, 36,981 catalog matches over whole frames keep the lens near the relative fit (focal 6,020 px, k1 −0.080); the extended terms did not pass the 10% rule again and keep their relative-fit values. The catalog residual P95 is 1.60, 1.13 and 1.47 px from the center out, so the edges do not bend.
- **Current assumption** The overlap residual is the product target, and the 10% gain rule keeps the extra terms out when they do not help. Catalog matches over the whole frame (R3 step 5) constrain the lens outside the overlap for anchored frames.
- **Next action / responsibility** Agent: once camera-model rendering exists, render Test1 and compare frame edges with the default-term lens. Add a held-back match test or a minimum spread over the frame if the extended lens bends the edges. Owner: review the Test1 render.
- **Closure condition** The extended lens is kept only when held-back matches or catalog matches confirm it, or the owner accepts the Test1 render.

### Q-049 - Catalog residual by altitude needs time and location

- **Status / priority** Open / P3
- **Opened / updated** 2026-11-30
- **Affected workflow** R3 catalog matching (`astromosaic align --astap-catalog`) and the refraction handling of [Section 5.1](docs/core_base_update.md#51-camera-model).
- **Impact and evidence** The plan leaves catalog matches below 15° altitude out of the fit and reports the catalog residual by altitude. Both need the capture time and the site location, which projects do not record yet. On `panaroma1` the catalog residual is P95 1.35 px overall without the cut, and no band from the center out exceeds 1.6 px.
- **Current assumption** As the plan allows without time and location, the robust loss and the 0.3 catalog weight limit the pull of low stars. The report gives the residual by distance from the principal point instead.
- **Next action / responsibility** Agent: read the capture time from EXIF and add a project location field, then apply the cut and report by altitude. Owner: say whether star doubling appears near the horizon in the aligned export.
- **Closure condition** The report gives the catalog residual by altitude, or the owner accepts the export without it.

### Q-050 - Native GPU settings test crashes during garbage collection

- **Status / priority** Resolved / P2 (cause not proven)
- **Opened / updated** 2026-11-30 / 2026-12-25
- **Affected workflow** The native desktop tests (`ASTROMOSAIC_TEST_OPENGL=1`), in particular `test_gpu_preference_switches_preview_and_falls_back`, and possibly closing preview windows in the desktop.
- **Impact and evidence** The process stops with a Windows access violation in `wait_idle`. At that point the main thread is collecting garbage, while an inspection job reads panel file status on a worker thread. The crash happened in 2 of 15 runs of `test_sky_viewport.py` and `test_gpu_settings.py` at commit `352ec1f` without the R4a paging change, and in 1 of 20 runs with it. Another native run once failed the keyboard focus check in `test_sky_viewport.py`.
- **Current assumption** A Qt OpenGL or widget wrapper is freed by the cyclic collector after its context or parent was destroyed. The R4a compositor destroys its textures explicitly, so it is not the first suspect.
- **Next action / responsibility** Agent: run the test with `faulthandler` and Qt debug output, and find which object the collector frees, then release it explicitly with its context current.
- **Closure condition** 30 consecutive native runs pass without a crash.
- **Investigation (2026-12-25)** The recorded trace shows automatic collection on the main thread inside `processEvents()`, with no Python event handler below it, while the third test opened its project. The garbage was therefore left by windows of earlier tests. The earlier assumption is not supported: that garbage holds no valid OpenGL object or widget, only `QImage`, `QPointF`, `QSettings` and `QFont`. The crash did not come back in about 200 runs of the old commit `352ec1f` with the same package versions, including forced collection at that moment, random collection points and Python's debug allocator. The object that crashed is unknown.
- **Resolution (2026-12-25)** The closure condition is met: 32 consecutive native runs on `ee317ed` passed. Commit `52cfcb2` (2026-12-09) is the likely remedy, because the desktop and the tests no longer collect automatically inside Qt's event handling, only from a timer on the GUI thread or between tests. This is not proven, because the old code no longer crashes here either. Reopen with the full trace if an access violation under `Garbage-collecting` appears again. [Entry](progression.md#2026-12-25---gpu-test-crash-investigated-q-050)

### Q-057 - Ground solution staleness does not follow the sky solution

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-12-05 / 2026-12-25
- **Affected workflow** *Sky + Ground* projects with a saved ground solution (manifest version 17), from S2 onward.
- **Impact and evidence** `MosaicProject.ground_sources_key()` covers the panel sources, roles and masks. It does not cover the sky alignment, even though the ground stage takes its lens and candidate pairs from it. Two paths are guarded instead. `align --save` and the desktop store the new ground result with every new sky alignment, or clear the ground solution when there is none (commit `83c3ded`). `save_project` drops a ground solution that is stale. Code that sets `alignment` on its own, without one of these paths, keeps an old ground solution marked current.
- **Current assumption** Every path that stores a sky alignment today goes through `align` or the desktop Align job, so a stale ground solution cannot be saved.
- **Next action / responsibility** Agent: in S3, when the ground layer is rendered with the sky lens, add the sky solution's sources key and lens to the ground key, or store the lens in the ground solution, and add a staleness test.
- **Resolution (2026-12-25, branch `small-items`)** The ground solution stores a key of the sky alignment it was solved with (lens, sky rotation and panel rotations). Another alignment or lens makes it stale; new residuals alone do not. A ground solution without a key, saved by an earlier version, is bound to the alignment in its file when the project opens; the manifest version is unchanged. Tests cover both. On real data (`pano16`), the old file keeps its ground, a new `align --save` gives the same alignment and ground as before, and the earlier code reads the new file. [Entry](progression.md#2026-12-25---small-open-items-q-041-q-042-q-057-q-071)
- **Closure condition** Changing the sky alignment or its lens makes the saved ground solution stale, and a test covers it.

### Q-056 - Automatic sky masks miss lit foreground and leave open columns unclassified

- **Status / priority** Closed / P2
- **Opened / updated** 2026-12-05
- **Affected workflow** *Sky + Ground* mode: automatic masks from `project auto-masks` and the desktop.
- **Impact and evidence** On `panaroma1`, panels 1 and 8 (trees lit from below, brighter than the sky) and 12 (trees in one corner) are estimated *Sky*, so they get no mask and their foreground would enter the sky stitch. Columns where no horizon is found stay unclassified over their full height, even where they are open sky down to the frame edge (`pano16` panels 2 and 5, `panaroma1` panels 9, 10, 11 and 13); those panels are flagged *Review*, and the structure cue also marks bright Milky Way patches as unclassified. [S1 entry](progression.md#2026-12-05---sg-s1---built-modes-panel-roles-and-automatic-sky-masks)
- **Current assumption** *Review* flags and manual roles cover these cases in S1: the user sets the role from the context menu and edits the mask.
- **Next action / responsibility** Agent: after the owner's review, decide with the owner whether open sky columns should become sky and whether a brightness-independent foreground cue is needed, before S3 depends on the masks.
- **Closure condition** On `pano16-denoise`, `pano16` and `panaroma1`, every panel with visible foreground is estimated *Sky + Ground*, and open-sky columns are labeled sky.
- **Resolution (2026-12-05)** The owner chose two labels: find the sky, and the rest is ground, with no *unclassified* cells. The estimator now keeps the starry region that reaches the top of the frame as sky; structure and dark cells joined to the bottom edge are ground, and texture below 7% of the sky level (the Milky Way) stays sky. On the three sets every panel with foreground is *Sky + Ground*, including `panaroma1` panels 1, 8, 12 and 16; only `panaroma1` panel 2 (large lit pines the horizon misses) is *Review*. [Entry](progression.md#2026-12-05---sg-s1---changed-two-label-automatic-masks)

### Q-054 - Linear PixInsight TIFFs tagged sRGB

- **Status / priority** Open / P3
- **Opened / updated** 2026-12-04 / 2026-12-25
- **Affected workflow** Linear sky exports (`astromosaic project export`) and previews of TIFFs written by PixInsight, such as the master set `pano16-denoise`.
- **Impact and evidence** PixInsight 1.9.6 wrote the denoised `pano16` TIFFs with an embedded sRGB ICC profile, but their values are linear: the median matches the RawPy development (ratio 0.92) and the correlation with it is 0.93, while sRGB-encoded values would sit far higher. The application reads the tag as sRGB-encoded samples, so the linear export stops with "uses sRGB-encoded samples". The photo path works once `linear-srgb` is assigned to the project.
- **Current assumption** The photo profile assignment (`linear-srgb`) is the user's statement that the samples are linear, so the linear sky path could accept panels whose assigned profile is linear, while keeping the refusal for files only tagged sRGB.
- **Next action / responsibility** **Confirmed by the owner 2026-12-25:** the PixInsight TIFFs were saved linear. Agent: let a linear profile assignment admit such panels to the linear sky path, with a test.
- **Closure condition** `pano16-denoise` exports as a linear sky layer with its assignment, or the owner decides the master set stays photo-only.

## Resolved Topics

### Q-091 - The catalog adjustment can stop before it has converged

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** Align with a star catalog; the H-alpha blend, stage R11.2a, is tuned on such an alignment.
- **Impact and evidence:** `catalog_adjust_frame` in `alignment/catalog_match.py` matches and adjusts twice (`_PASSES`). On the two color stacks of the Bolu set with `SHZ_3630.NEF` the second pass still matches with the widest final radius (6 px) and 3.6 to 4.1 px RMS. A third pass keeps 4,115 instead of 2,959 stars, and the residual falls from 1.27 to 1.06 px median and from 4.57 to 3.28 px P95. The residual between the panels stays the same (0.42 px). `pano16` matches with 0.84 to 1.09 px RMS after two passes, so it is probably not affected; not tested with three.
- **Closure condition:** Another pass changes no measured set noticeably, and converged sets keep their result.
- **Resolution (2026-12-27, branch `halpha-blend`):** Passes go on, up to four, while an accepted panel matches with the widest final radius. The reference set takes three passes, now with 1.06 px median and 3.28 px P95. `pano16`, `panaroma1` and the four Bolu stacks stay at two passes, because their radii are below 4.2 px. [Entry](progression.md#2026-12-27---more-passes-of-the-catalog-adjustment-where-it-had-not-converged-q-091)

### Q-088 - Landscape and portrait frames of one lens do not link

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-27 / 2026-12-27
- **Affected phase:** Align; blocks stage R11.2a of the [H-alpha design](docs/superpowers/specs/2026-12-25-panorama-reference-design.md#6-stages).
- **Impact and evidence:** A set that mixes landscape and portrait frames of one lens falls into two lens groups, because a group needs the same width and height (`lens_groups` and `_same_group` in `alignment/graph.py`). Naming the group does not help. No star links are tried between the two, and a panel alone in its group is never placed (`place_unplaced_panels`). On the owner's Bolu set `Halpha_50mm_p1.tif` stayed unplaced, although the focal length search matched 141 catalog stars on it. A copy turned by 90° linked with 689 and 1,123 stars to the color frames.
- **Current assumption:** The turned frame has the same lens with its center offset turned as well, so one lens can serve both. The direction of the turn matters: the wrong one raised the median residual from 0.58 to 1.04 px. *Auto masks* found no mask for the trees in the turned copy; the original frame was not tried.
- **Closure condition:** The four original Bolu frames align in one project, and sets with one orientation give the same results as before.
- **Resolution (2026-12-27, branch `halpha-blend`):** Align now reads the frames in the minority as if their file were turned (`turn_minority` in `alignment/graph.py`, `alignment/turns.py`), also in named groups. The solution saves the turns, and `camera()` still describes the pixels of the file. The decentering of the lens shows which way the camera was turned: with the RAW frame the right direction gives 0.37 px, the wrong one 0.88 px. The four original Bolu frames align together at 0.58 px, the two color frames with `SHZ_3630.NEF` at 0.37 px, and the report of `pano16` is unchanged. [Entry](progression.md#2026-12-27---landscape-and-portrait-frames-of-one-lens-q-088)
- **Known limits:** The direction is tested only with at least 400 linked stars. A turned panel with fewer links, or one placed by its own solve, keeps one turn, which can cost up to twice the lens's center offset where the offset is fitted. The ground stitch still takes one image size and leaves the other orientation out.

### Q-072 - R9 RC Astro enhancement open items

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-15 / 2026-12-25
- **Affected phase:** [R9](docs/core_base_update.md#r9--rc-astro-panel-enhancement) design and acceptance ([design](docs/superpowers/specs/2026-12-15-r9-rc-astro-enhancement-design.md), [ADR-0044](docs/adr/0044-external-rc-astro-enhancement.md)).
- **Impact and evidence:** The RC Astro CLI 2.7.0 runs on the owner workstation (BXT ML5 and NXT ML3 licensed, RTX 4070 through DirectML). A 1024 px crop took 3.5 s (NXT) and 2.8 s (BXT correct-only). Open points:
  1. Full-panel time and memory are unmeasured. The 20 s per product target in the design is an estimate. **Measured 2026-12-15 (R9.2):** one 7362 × 4920 `pano16` panel took 61–70 s (BXT 36–40 s, NXT 16–20 s). AstroMosaic's peak working set was 0.94 GiB, and the entry 0.44 GiB. BXT misses the 20 s estimate, so the time is reported and not gating.
  2. It is undecided whether NXT should also be offered on the finished export (stretched photo output) as well as on panels before Align. The design runs it on panels only. **Resolved 2026-12-23:** the owner decided against NXT on the export; it stays on panels before Align.
  3. The default NXT strengths (0.75) and BXT correct-only on the sky are a starting point. They should be checked against the owner's PixInsight result on `pano16`. **Strengths confirmed 2026-12-23 (owner):** NXT 0.6 with a separate color strength of 0.9, BXT 0.25; these are the defaults since 2026-12-19. **Resolved 2026-12-23:** the owner chose to start BXT with *Correct only* off, so the 0.25 strengths apply by default. Projects with enhancement turned on keep their saved settings. **Measured 2026-12-25 (source, CLI, `pano16`, Sky + Ground):** Align placed 5 of 5 panels plain, with *Correct only* and with the default. The adjusted edge P95 of the default is no worse than plain + 0.1 px on the four links both runs share (largest rise 0.009 px, 3-4; the others fall by 0.11-0.15 px). Link 1-2 (P95 1.061 px plain) is missing in both BXT modes of this run, and link 2-3 (0.510 px) is new. The R9 run with *Correct only* and the earlier strengths kept 1-2 (1.130 px), so the switch alone is not the cause; the cause is not isolated. Panel 3 also gets a ground link (15 matches, P95 10.18 px). Building the five entries took 206 s. The picture was not judged by eye.
  4. It is unchecked whether BXT correct-only before Align helps star links on wide-angle corners, or only changes them. Deferred to R9.3, where Align reads enhanced panels. **Measured 2026-12-15 (R9.3):** on `pano16` with BXT correct-only (sky only) and NXT 0.75, Align (no anchors) placed 5 of 5 in both runs. Accepted links rose from 6 to 7 (new 4–5 link), and the inliers from 604 to 681. The largest link P95 fell from 4.99 to 4.67 px; five links improved, but 1–3 rose by 0.19 px and 2–4 by 0.33 px. R9.6 should state whether the acceptance's "P95 no worse + 0.1 px" applies per link or to the largest link. **Measured 2026-12-18 (R9.6), reading open:** on the Sky + Ground `pano16` run (6 links against 5, overall adjusted P95 0.457 against 0.607 px) the result depends on the metric, chosen after the run. Adjusted edge P95 passes per link (largest rise 0.083 px, 3-4). The pre-adjustment link residual P95 used above fails per link on 1-3 (4.418 to 4.525 px, +0.107) and passes for the largest link (4.585 to 4.525 px). **Resolved 2026-12-19:** the owner chose the adjusted edge P95 per link, so the P95 criterion passes. Building the five entries took 215 s (BXT 18–22 s, NXT 16–19 s per panel, faster than the 36–40 s BXT of R9.2); a second run reused all entries in 0.3 s.
  5. The value map assumes the CLI is linear in the input scale within [0, 1]. A run at two scales should confirm that the inverted results agree. **Measured 2026-12-15:** NXT on a 1024 px crop at scale 1 and 0.5 agrees after inversion within 0.03 % of the sky level (median) and 0.5 % (P99), so the map is sound. On that crop, BXT + NXT lowered the sky noise by 74 %.
  6. The desktop shows *Enhanced* and *Missing* panel badges but no per-panel *Stale* badge ([design](docs/superpowers/specs/2026-12-15-r9-rc-astro-enhancement-design.md) section 3): staleness is project-wide, through the saved alignment's sources key, and the guided flow already offers Align again. Decide after the first beta whether a per-panel badge is needed. Also, the Enhance Panels menu item is disabled without a CLI only when the project's enhancement is off, so a project opened on another computer can still turn it off. **2026-12-19:** the dialog was replaced by an Enhance tab in the inspector dock with table multi-selection (owner request). **2026-12-22:** the tab shows the cache size estimate and why BXT skips a selected panel.
  7. Design acceptance check 3 says a sky mask edit makes the alignment stale. The R9.3 rule rebuilds only the edited panel's entry and leaves the alignment current, because the alignment sources key does not include the masks for plain panels either. Measured 2026-12-18: a mask edit on `pano16` panel 3 rebuilt only that entry (36 s) and kept the alignment current. **Resolved 2026-12-19:** the owner keeps the R9.3 rule; a mask edit rebuilds the entry and leaves the alignment current. The design's check 3 now says so, as section 7 already did.
  8. R9.6 left open: the owner's ground halo check (`output/r9-acceptance/halo_check.png`; the enhanced crops show a pale rim and light patches along the ridge at the mask edge; **closed for R9 2026-12-18:** the owner judged it a stitching edge, not BXT or NXT, moved to [Q-073](#q-073---pale-rim-along-the-ridge-at-the-sky-ground-stitch-edge)), and desktop against CLI export (acceptance check 5; the CLI `mosaic` flow with enhancement passed on real data on 2026-12-18). The packaged run (check 7) passed in beta 0.4.0b1 on 2026-12-18. `THIRD_PARTY_NOTICES.md` and the 0.4.0 release notes must name RC Astro as an optional, separately licensed tool before the release. **Resolved 2026-12-22:** the package notices and the [0.4.0 draft notes](docs/releases/0.4.0.md) name it, and desktop and CLI exports of `pano16` are bit-identical when both use the same ASTAP options. The desktop passes the ASTAP catalog saved in Plate Solve Settings to Align; the CLI uses one only when given `--astap-catalog`, and without it the alignment differs slightly.
- **Current assumption:** Enhancement is off by default and runs per panel, serially, before Align. BXT runs only inside the sky mask and only on linear-valued panels. NXT runs on the whole frame. RC Astro is never distributed.
- **Next action / responsibility:** None.
- **Closure condition:** R9 acceptance passes on `pano16`, with measured full-panel times, chosen defaults and a recorded decision on export-time NXT.
- **Resolution (2026-12-25):** The owner decided that no per-panel *Stale* badge is needed (item 6), the last open item. *Enhanced* and *Missing* stay, and the guided flow offers Align again when needed.

### Q-067 - Preview display controls: viewport bar (R6a §6.4) or side panel (ui-redesign)

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-12 / 2026-12-25
- **Affected phase:** Desktop UI after the `ui-redesign` merge; R6a guided workflow spec.
- **Impact and evidence:** R6a spec §6.4 keeps Midtones and the display tone in the viewport bar. `ui-redesign` hides that bar while the preview side panel is open, moves both controls into `PreviewSettingsPanel` and hides the side-panel footer buttons (`src/astromosaic/ui/project_window.py`, `src/astromosaic/ui/preview_settings_panel.py`). Found in [the 2026-12-11 code review](docs/code-review-2026-12-11-from-32ddaa8.md), Spec (c) item 3.
- **Current assumption:** The `ui-redesign` layout stays as shipped; nothing is lost, the controls are only in a different place.
- **Next action / responsibility:** Owner decides: keep the redesign layout and update R6a §6.4 (with a short ui-redesign spec or ADR), or restore the controls to the viewport bar.
- **Closure condition:** The spec and the desktop agree on where Midtones and the display tone live, with a test for that placement.
- **Resolution (2026-12-25, branch `preview-window-thumbnails`):** The owner keeps Midtones and the display tone in the side panel. R6a §6.4 says so, and `test_display_controls_live_in_the_side_panel_while_it_is_open` checks both places.

### Q-071 - R8 follow-up items

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-13 / 2026-12-25
- **Affected phase:** [R8](docs/core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors) delivery.
- **Problem:** R8 passes its real-data acceptance from source (5/5, 23/23, 7/7, no false anchors in 1,000 random fields). Left open:
  1. The Windows build does not yet copy the catalog component into `catalog/` beside the executable, and `THIRD_PARTY_NOTICES.md` and the release notes do not yet carry its license and credit ([Q-070](#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog)). The component is built locally in `.tooling/r8-catalog/catalog` (not versioned). **Done 2026-12-13 (beta 0.3.0b1):** the build copies and checks the component and `THIRD_PARTY_NOTICES.md` names it; the packaged flow anchored `pano16-denoise` 5/5 without ASTAP. Release notes follow with the next release. **Closed 2026-12-14:** the [0.3.0 release](https://github.com/Batu-98/AstroMosaic/releases/tag/v0.3.0) notes carry the catalog license, credit and GPL scope.
  2. Plate Solve settings do not show the catalog version and location or let the user set a folder (the CLI has `--star-catalog` and the `ASTROMOSAIC_STAR_CATALOG` variable). **Done 2026-12-25 (branch `small-items`):** Plate Solve Settings has a catalog folder; Check Paths verifies the catalog and shows the version and folder Align uses, also when the chosen folder has none. The CLI does not read this setting.
  3. Capture time (EXIF `DateTimeOriginal`) is not read: proper motion uses the catalog epoch 2017.5 and bright planets are not excluded; the verification absorbs them so far. **Deferred by the owner 2026-12-25:** from 2017.5 to the end of 2026 only 39 of the 474,790 stars move more than half a pixel at 6,020 px focal length (34 arcsec per pixel), 189 more than a quarter. Revisit if a planet or a much longer focal length causes a wrong anchor.
  4. The design allowed a focal length error of 10 %; rotation-only verification supports about 5 % (Neon review). Projects whose focal length is off by more need a focal search in the pattern solver. **Done 2026-12-25 (branch `q071-focal-search`):** Align checks the focal length of each lens group on the catalog and corrects it up to a factor of 2.2. A missing focal length is still asked for in the optics dialog.
  5. `panaroma1` panels 1 and 8 do not solve blind (log-odds 15 and 18); they are anchored through the frame in Align.
  6. A sky panel that Align leaves unplaced is not tried by the pattern solver (it needs a frame camera), and with the catalog installed the guided flow no longer plate solves it per panel. Projects with one sky panel keep the per-panel solve. The flow reports unplaced panels in its Align line; a per-panel fallback solve is not implemented. **Done 2026-12-25 (branch `q071-focal-search`):** such a panel joins the anchored frame by its saved plate solve or its star pattern (Align does not run ASTAP for it: plate solve the panel, then Align again); see [ADR-0043](docs/adr/0043-wide-field-pattern-anchors.md). A panel without a usable star pattern stays unplaced (`panaroma1` panel 1, Milky Way Tree panel 1). Two anchored groups of several panels are still not merged; only the larger one is drawn.
  7. The owner wants the built-in catalog presented as a headline feature (2026-12-13), added to `README.md` with release 0.3.0 (minor: new feature and project manifest version 20), the first release that ships the catalog, not before. Changes: the intro sentence (stars aligned with a built-in catalog, no external plate solver for wide fields); a "Built-in wide-field star catalog" item second in "What it does" (Gaia DR4 + Hipparcos, 474,790 stars to G 10, four-star pattern index, panels 8° and wider in under a second, no ASTAP needed); Install step 3 (ASTAP only for narrow deep-sky fields); "Astrometric Plate Solving" (pattern match first, then ASTAP); a bundled-catalog entry under "Astronomical Reference Data" (reproducible build, manifest hashes, "ESA, Gaia DPAC"). The release notes carry the measured gains (`panaroma1` 10/23 to 23/23, public wide-field sets 0/7 to 7/7, guided flow 407 s to 44 s). **Closed 2026-12-14:** README and release 0.3.0 published.
- **Next action:** None. Item 3 is deferred by the owner; item 5 is looked at only if it recurs.
- **Closure condition:** A packaged build that aligns `pano16-denoise` with a sky WCS on a machine without ASTAP, with the component's notices; items 2-4 done or deferred by the owner.
- **Resolution (2026-12-25, branch `q071-focal-search`):** The owner approved the merge of items 4 and 6 into `main`. Items 1 and 7 closed with release 0.3.0, whose first beta anchored `pano16-denoise` 5/5 from the package without ASTAP. Items 4 and 6 are verified from source only; the next beta carries them.

### Q-075 - R5b multiband against the remaining panel pattern

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-12-23 / 2026-12-24
- **Affected phase:** [R5](docs/core_base_update.md#r5--seams-multiband-blending-and-brightness) (R5a tonal solve, R5b blending).
- **Impact and evidence:** The multiband spike shows no seam gain over Feather. Taking the detail from one panel gives higher star peaks but 1.3-1.7 times the noise in the overlaps. `panaroma1` keeps a dark pattern along the panel borders with every blending method, faintly visible in a strong nightscape stretch. The residual depends on radius and color; clipping at zero in the external RAW development explains about half of the blue part on the one NEF tested, and a vignetting curve per channel alone does not remove the pattern. [Measurement](progression.md#2026-12-23---panel-pattern-measured-against-frame-position-q-075) · [Spike](progression.md#2026-12-23---r5b-multiband-spike-no-seam-gain-over-feather)
- **Repeated on RAW panels (2026-12-23):** Corner residual relative to the frame center, RAW against TIFF: `panaroma1` red -8% / -8%, green -13% / -13%, blue +7% / +12%; `pano16` red -4% / 0%, green -14% / -19%, blue +7% / +10%. Without the clipping at zero the blue excess is smaller, but the red and green residuals stay. The held-out median differences do not improve (`panaroma1` blue 8.1% against 7.2%), and the tail of the `panaroma1` seam steps is larger (P95 6.2% against 5.0%). [Entry](progression.md#2026-12-23---camera-raw-panels-work-from-the-cli-both-real-sets-run-tasks-2-5)
- **Cause (2026-12-24):** Two errors in the tonal solve, on RAW and TIFF alike. It compares the panels by their absolute difference, so noisy samples pull the vignetting curve toward no correction. It also uses one curve for all channels, while the samples need a weaker correction in blue than in green. The offsets then absorb the difference and tint whole panels: blue against green at the panel centers moves by 12-25% (median), against 2-3% with a curve per channel and a noise-weighted difference. [Entry](progression.md#2026-12-24---cause-of-the-corner-residual-found-q-075)
- **Change (2026-12-24, owner approved, branch `q075-tonal-curves`):** The tonal solve divides each difference by the local level and fits a curve per channel ([ADR-0046](docs/adr/0046-vignetting-per-channel.md)). In new exports of both real sets the purple tint at the panorama ends and in the trees is gone, and the RAW and TIFF exports agree better in color. [Entry](progression.md#2026-12-24---tonal-solve-with-a-curve-per-channel-q-075)
- **Current assumption:** The weaker blue correction acts like a lens property; star colors do not confirm it clearly.
- **Dark columns explained (2026-12-24):** They were corners that the former solve left 9-11% too dark. Two neighbours of a panel ring meet at equal radius, so both are equally dark there and their difference does not show it. The released solve (0.5.0b3) removes them: the ripple at the panel spacing near the horizon of `panaroma1` falls from 3% to 0.5% or less in green, below the 0.7% of other spacings. The note that they stay came from an earlier trial with the former difference. [Entry](progression.md#2026-12-24---dark-columns-explained-q-075)
- **Next action / responsibility:** None. Multiband stays shelved (owner, 2026-12-23).
- **Closure condition:** The cause of the pattern is known and it is reduced or accepted, and the plan states what happens to R5b multiband.
- **Resolution:** Closed 2026-12-24. The owner looked at `panaroma1` in 0.5.0b3 and accepted the columns for now. [Cause entry](progression.md#2026-12-24---dark-columns-explained-q-075)

### Q-055 - Ground ghosting from the sidereal drift between panels

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-12-05
- **Affected workflow** Every nightscape mosaic with terrain, in previews and exports. Seen on the ridge of the master set `pano16-denoise`.
- **Impact and evidence** Panels are placed by their stars, so the terrain moves against them by the Earth's rotation between captures. `pano16` panels were taken 77–97 s apart (04:56:15 to 05:01:54), which is 0.32°–0.79° from the reference panel. With a focal length of 5068 px the terrain of overlapping panels lands 15–32 px apart (SIFT ground matches, pairs 1-2, 2-3, 3-4 and 4-5), and the feathered overlap shows a doubled ridge. A two-parameter model with the ground rotated from the sky about one fixed pole axis by the sidereal angle of each capture time removes the doubled ridge in a 1/4-scale render; free per-panel ground rotations leave part of it. [Measurement entry](progression.md#2026-12-04---ground-ghosting-measured-on-pano16-denoise)
- **Current assumption** The owner ruled out capture times (2026-12-04). The ground is stitched on its own from masked ground matches and placed over the sky with one fine-tunable layer rotation, in a *Sky + Ground* working mode. [Design](docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md)
- **Next action / responsibility** S2 (ground stitch) is built on branch `sg2-ground-stitch` (2026-12-05). On `pano16-denoise` every adjacent pair links on ground, and the ground rotations differ from the sky rotations by 0.25–0.41°, which matches the sidereal drift. The held-out residual misses the 1.5 px target: 11.6 px P95 pooled (7.5–14.9 px per link), against 15–32 px under the sky rotations. The likely cause, not yet proven, is feature precision. Features come from the 768 px matching view, where one view pixel is about 9.6 px at full resolution. Under a loose rotation, the candidate matches scatter by up to about 20 px; the link gate keeps those within 10 px. The 1/4-scale scratch fit reached 3.4 px P95, which would scale to about 8 px at this view; links 1-2, 2-3 and 4-5 measure 7.5–8.0 px. Link 3-4 at 14.9 px is unexplained. Three caveats apply. The held-out matches are drawn from inliers already accepted within the 10 px radius, so the gate partly bounds the held-out P95. The links hold out 3, 4, 6 and 13 matches (26 pooled), so each per-link P95 is close to that link's maximum. Each residual includes the localization noise of both features, so it is a noise floor, not the stitch error itself. The gates were tuned on `pano16-denoise` itself, so these figures are not an independent measurement. The S3 render is the real test of the ridge. [S2 entry](progression.md#2026-12-05---sg-s2---built-ground-stitch) Owner: review the numbers and approve the merge. Agent: in S3, render the two layers and check the ridge. If it still doubles, refine the ground matches at full resolution before the fit, for example with local patch correlation around each match.
- **Closure condition** The `pano16-denoise` ridge shows no doubled edge in the preview and the export, with the stars still single.
- **Resolution** Closed 2026-12-06 on the owner's decision. The owner accepted the S3 two-layer render of `pano16-denoise` (2026-12-05), which is the real ridge test, so the closure condition holds. The 1.5 px held-out target is dropped as a gate and kept as a reported number: 11.6 px P95 pooled (7.5–14.9 px per link) is a noise floor from the 768 px matching view (about 9.6 px per view pixel) and from feature localization, not the stitch error. Link 3-4 (14.9 px) stays unexplained. Refining ground matches at full resolution (local patch correlation) is optional and only worth doing if a later scene shows a visible double edge.

### Q-053 - Tonal sky terms on the foreground

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-12-04
- **Affected workflow** R5a tonal correction of aligned projects with *Standard* brightness, in previews and exports.
- **Impact and evidence** Offsets and gradients are fitted on sky samples only (estimated sky mask, `pipeline/tonal_sky.py`) but apply to every pixel of a panel. On `panaroma1`, gradients allowed at a corner uncertainty of 2% lower the held-out seam steps from P50/P95 3.4%/10.0% to 2.0%/5.0%, but they extrapolate into the tree-filled corners: the median foreground blue rises from 200 to 540 (raw units; 293 with the gradients dropped) and the trees near the rim turn blue. The solver therefore keeps the strict limit (0.5%), which drops every `panaroma1` gradient. [Sky-only samples entry](progression.md#2026-12-04---r5a-sky-only-overlap-samples)
- **Current assumption** Additive sky terms should follow the sky: weight offsets and gradients by a feathered sky mask in the CPU renderer and the GPU shader, or leave them out of the foreground layer once it exists (Section 9 of the reorientation plan).
- **Next action / responsibility** Agent: carry the estimated or saved sky mask to the renderers as a reduced texture, weight the additive terms by it, then relax the gradient limit and compare the seams and the foreground color on `panaroma1`.
- **Closure condition** `panaroma1` keeps its gradients (held-out seam P95 near 5%) while the foreground color stays within a few percent of the uncorrected panels.
- **Resolution** The sky estimate also gives a feathered render weight (dilation 1, Gaussian σ 1.5 reduced pixels), carried as `SkyWeight` on `TonalTerms`; the CPU renderer and the GPU shader multiply offsets and gradients by it, so the foreground keeps only the gain and the vignetting correction. The gradient limit is 2% again, with a gradient prior of 2% of the sky level. On `panaroma1` the held-out seam steps fall from P50/P95/max 3.4%/10.0%/28% to 2.0%/5.0%/19.7%, and the median foreground color is (1022, 133, 257) against (1036, 141, 249) with strict gradients and (1060, 21, 540) without the weight. A few blue patches remain in dark trees on the left rim, where the estimate takes foliage for sky. Panels with a saved sky mask need no weight, because their foreground is invalid in the sky source. [Weighting entry](progression.md#2026-12-04---r5a-sky-terms-follow-the-sky)

### Q-052 - Sky grid rows are shown and saved top-down

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-12-02
- **Affected workflow** The desktop preview, photo and TIFF exports of every sky grid; FITS exports are not affected.
- **Impact and evidence** Sky grids follow FITS: rows grow toward native north (`CDELT2 > 0`) and columns toward the west. FITS readers show row 0 at the bottom, but the desktop viewer and TIFF files show row 0 at the top. Against the source photos the preview is therefore a vertical mirror: on `panaroma1` every panel maps with a negative determinant (photo right → grid right, photo down → grid up), and the axis-framed CAR band shows the trees above the sky. The behavior predates R4b. [R4b drag entry](progression.md#2026-12-02---r4b-viewer-drags-of-the-sky-center-and-roll)
- **Current assumption** Show and save sky grids north-up: flip rows in the viewer (GPU view mapping, CPU raster, overlays, crop and outline coordinates) and in TIFF writing, or give sky grids a negative `CDELT2` so row 0 is the top. FITS exports must keep a correct WCS either way.
- **Next action / responsibility** Owner: confirm that the preview and photo exports should match the photos (north and the zenith up). Agent: then choose between the display flip and the grid convention, with tests for the preview, TIFF and FITS orientation.
- **Closure condition** The preview and TIFF exports of `panaroma1` show the trees below the sky, and FITS exports keep their WCS.
- **Resolution** The owner confirmed that outputs must match the photos. Sky grids now store rows top-down (`CDELT2 < 0`, the zenithal roll matrix conjugated so a roll keeps its meaning), so the viewer, crop, overlays, TIFF and XISF show north and the zenith up with no display flip. FITS exports reverse the rows and the WCS keywords and are unchanged on disk. Manifest version 13 marks crops in the new row order; older crops are mirrored on load to keep their sky. [Orientation entry](progression.md#2026-12-02---q-052-sky-grids-north-up-like-the-photos)

### Q-051 - Cylindrical framing of all-around panoramas

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-12-02
- **Affected workflow** Auto Frame with the CAR, CEA and MER sky grids.
- **Impact and evidence** Auto Frame centers every grid on the mean panel direction. On `panaroma1`, a dome whose mean direction is near the zenith, the cylindrical grids therefore put a native pole on the horizon, which stretches the trees across the top band. The render has no wrap or domain errors. [R4b first slice](progression.md#2026-12-02---r4b-stereographic-and-cylindrical-sky-grids)
- **Current assumption** For a field that reaches 90 degrees from its mean direction, a cylindrical grid should put its native pole on the mean direction and its longitude seam in the largest coverage gap, so the horizon runs along the grid equator.
- **Next action / responsibility** Agent: add that framing rule with a test. Owner: say whether the horizon or the Milky Way arch should set the default axis.
- **Closure condition** `panaroma1` frames as a horizontal 360-degree band in CAR without a manual center or roll.
- **Resolution (2026-12-02)** The owner chose the horizon axis. Auto Frame puts a cylindrical grid's native pole on the panels' pan axis, estimated from the detector axes, and the seam in the thinnest coverage. `panaroma1` frames in CAR as a horizontal 360-degree band. [Progress entry](progression.md#2026-12-02---r4b-cylindrical-grids-frame-on-the-pan-axis-q-051)

### Q-043 - Automatic sky masks on complex terrain

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-11-28 / 2026-11-28
- **Affected workflow:** Phase 3D desktop sky mask proposal.
- **Impact and evidence:** Test1 now retains 98.0% and 100.0% of the saved reference sky. The Paranal A and B proposals still select 6.9% and 1.7% of reference foreground as sky. Some brightly lit PA4 tree silhouettes produce gaps or no proposal. [Replay details](docs/phase-3d.md#beta-34-sky-mask-replay)
- **Current assumption:** The bounded luminance detector proposes a sky boundary for review. The editor permits manual correction of gaps and false detections.
- **Next action / responsibility:** Evaluate more representative labeled horizons and compare revised candidates on independently marked sky and foreground, including narrow-field sky-only controls.
- **Closure condition:** Verified improvement on withheld complex horizons with measured false sky and retained sky, alongside preserved sky-only behavior.

### Q-044 - Test1 masked panels time out in blind search

- **Status / priority:** Open / P2
- **Opened / updated:** 2026-11-28 / 2026-11-29
- **Affected workflow:** Plate solving wide-field TIFF panels with a saved sky mask.
- **Impact and evidence:** Both saved panels passed mask preparation. ASTAP D20 and Seiza/Gaia reached their 25-second and 30-second blind search limits on both panels. The TIFFs provide 50 mm focal length. Pointing and effective image scale are unavailable. [Test1 input and replay](docs/phase-3d.md#test1-plate-solve-input)
- **Follow-up evidence:** A nominal 5.94 µm override produced a 39.62° ASTAP height hint. Panel 1 yielded 185 matches and failed strict edge support. Panel 2 yielded no hinted candidate. The saved project and both TIFFs matched their prior checksums. [Optical hint trial](docs/phase-3d.md#test1-optical-hint-trial)
- **Catalog follow-up:** Beta 36 supplies the same nominal pitch automatically on both Test1 panels. The copied desktop verified the manual override and reset. The astrometric recovery remains open. [Camera catalog](docs/camera-pixel-sizes.md)
- **Edge-support control:** The first panel gives a provisional TAN fit under the standard policy, with 1.684 px held-out P95 and outer support in two sectors. The same fit's center and the catalog pitch did not qualify a hinted Gaia candidate. [Edge-support controls](docs/phase-3d.md#test1-edge-support-controls)
- **Nine-tile control:** The independent center tile passed edge support. A separate fit initialized from the full-panel TAN passed in three tiles. The other six failed association or held-out accuracy in the initialized fit. [Nine-tile results](docs/phase-3d.md#test1-panel-1-nine-tile-solve)
- **Current assumption:** The nominal pitch narrows the ASTAP scale search. Effective pitch and pointing for the processed TIFFs remain unverified.
- **Re-scoped** 2026-11-29. Phase 11 is superseded by R2–R4 ([ADR-0034](docs/adr/0034-nightscape-product-reorientation.md)). The R0 baseline reproduced the failure: Panel 1 solved hinted in 17 s, Panel 2 failed, 91 s total. R3's graph propagation supplies the hint for a catalog solve of Panel 2 in place of a blind search. The owner rule recorded the same day (no panel placed without a catalog solve) was withdrawn later on 2026-11-29.
- **Product-first update (2026-11-29):** By [ADR-0034 decision 9](docs/adr/0034-nightscape-product-reorientation.md), Panel 2 is placed through its verified star link to Panel 1 (439 inliers) and needs no catalog solve of its own. Anchor solves use a central crop of about 20° and a correctness check instead of the ADR-0017 edge-support and held-out gates. Assumption: a central crop solves where the full panel fails, as the nine-tile control suggests.
- **Next action / responsibility:** Agent, R3: merge Test1 with Panel 2 placed through the link and without a blind search, and record whether Panel 1's central-crop anchor and Panel 2's catalog match from the predicted pose succeed. The previous Phase 11 plan was: freeze Test1 and audit regions in Phase 11A, then compare overlapping solve windows against the disjoint baseline. Qualify the two original panel WCS solutions and measure a sky merge on the intended footprint. [Phase 11 delivery](docs/phase-11.md#delivery-and-acceptance)
- **Closure condition:** R3 merges both Test1 panels without a blind search, with Panel 1 anchored or the pair labelled *unanchored*, and the central-crop result recorded.

### Q-040 - Desktop shortcut opens the legacy panel list

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-28
- **Affected workflow** Opening AstroMosaic from the Windows desktop shortcut.
- **Impact and evidence** The shortcut targeted `dist/windows/AstroMosaic/AstroMosaic.exe`. That package carried `0.1.0` metadata, and its launch exposed the **Project panels** list. The beta 32 package opened M17 and exposed the **Panel control table** with two rows.
- **Resolution** Pointed the desktop shortcut and its working directory to the versioned beta 32 package. Launched the saved shortcut and verified the executable path and window title. Matched the launcher checksum and source commit to the build record. [Portable build workflow](docs/windows-release.md#build-portable-windows-packages)

### Q-039 - Desktop density at 100% Windows scaling

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-28
- **Affected workflow** Desktop text and control density in Panels and Preview.
- **Impact and evidence** Both displays reported a device pixel ratio of 1.0 and 96 logical DPI. Windows supplied 9 pt Segoe UI in this session, while beta 31 applied the beta 26 minimum of 12 pt across widgets. On the copied launcher, Plate Solve measured 31 px high and the filename filter 29 px. A source-only replay using the Windows font measured 26 and 24 px respectively. The panel row stayed at its 32 px minimum. [Theme font and padding](src/astromosaic/ui/appearance.py) · [Panel row sizing](src/astromosaic/ui/panel_table.py)
- **Resolution** Beta 32 uses the system font and reduces control padding and the panel row minimum. At 100%, the default Plate Solve button is 24 px high and panel rows are 26 px high. The source replay with a 14 pt system font grew the rows to 34 px. Compact native replays passed with the standard and enlarged fonts. [Workspace baseline](docs/phase-10a-baseline.md#workspace-measurements)

### Q-038 - Plate solve summary omits the missing sky mask

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-27 / 2026-11-28
- **Affected phase** Phase 10D desktop Plate Solve summary.
- **Impact and evidence** Beta 28 showed only the failed-panel count when mixed panels lacked masks. The individual outcomes carried the prerequisite.
- **Resolution** Beta 31 reports the mask requirement in the batch summary and main status and keeps each outcome accessible from Plate Solve Details. The two real Test1 panels replayed without masks reported two failures and displayed the mask guidance. Both source hashes matched after replay. [Windows evidence](docs/phase-10.md#10h-local-windows-results) · [Mask workflow](docs/phase-3d.md#desktop-workflow)

### Q-037 - Sky panel outline accuracy and resource bounds

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-27 / 2026-11-28
- **Affected phase** Phase 10A reference checks and Phase 10F sky panel outlines and selection.
- **Impact and evidence** Detector outlines need the resolved preview mapping, including distortion, fitted shifts and crop. 10A froze the comparison inputs and limits. [Outline baseline](docs/phase-10a-baseline.md#outline-accuracy-and-resource-limits)
- **Resolution** Beta 31 uses the prepared WCS, fitted shift and crop for bounded outlines. The largest measured error was 0.034657 output px. The replay of 20 real mappings peaked at 13.50 ms and 91,155 Python-traced bytes. Native CPU and OpenGL showed the same placement and hit order, and the guard checks covered unsafe geometry and stale results. [Windows evidence](docs/phase-10.md#10h-local-windows-results)

### Q-036 - Desktop keyboard access and compact layout

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-27
- **Affected workflow** Panel selection and editing, preview navigation and crop, settings dialogs, and compact Windows workspaces.
- **Impact and evidence** The baseline audit found a Tab loop in the populated panel table, pointer-only preview navigation, and three kinds of settings path fields without accessible names. With enlarged text and the Command Panel open, the main window required 761 logical px of height in the tested layout. [Desktop UI audit](docs/desktop-ui-audit.md)
- **Progress** Beta 21 verified bidirectional table traversal, cell keyboard editing and keyboard preview navigation with both CPU and OpenGL. [Windows keyboard verification](progression.md#2026-11-27---windows-handoff---verified-beta-21-keyboard-navigation)
- **Progress** Beta 22 verified the accessible settings names and bidirectional Plate Solve Settings tab order in the Windows runtime. [Windows settings verification](progression.md#2026-11-27---windows-handoff---verified-beta-22-settings-accessibility)
- **Progress** Beta 23 verified keyboard crop movement, resize, pan, cancel and apply with native CPU and OpenGL. [Windows crop verification](progression.md#2026-11-27---windows-handoff---verified-beta-23-keyboard-crop)
- **Progress** Beta 24 fit the M17 workspace into 800 × 650 logical px with the dock open, 14 pt text and 150% simulated Qt scaling. The command entry, transcript, preview and job controls remained visible in the copied package. [Compact layout verification](progression.md#2026-11-27---windows-handoff---verified-beta-24-compact-workspace)
- **Progress** Beta 25 verified dashed disabled borders, a two-line row selection marker and a three-mark divider grip in the Windows build. Both themes passed at 100% and 150% simulated scaling. [Appearance verification](progression.md#2026-11-27---windows-handoff---verified-beta-25-workspace-appearance)
- **Progress** Beta 26 verified a 12 pt text floor, scalable headings and six priority columns with a complete M17 panel row in the 630 × 650 standard and 800 × 650 enlarged layouts. [Typography verification](progression.md#2026-11-27---windows-handoff---verified-beta-26-desktop-typography)
- **Resolution** Beta 27 verified localized decimal input and next-step preview guidance in the Windows bundle. Windows Narrator spoke the panel table selection, preview name, attachment controls and ICC controls. Forward and reverse traversal through the Plate Solve Settings groups was announced in order. All three settings dialogs closed with Escape. [Beta 27 verification](progression.md#2026-11-27---windows-handoff---verified-beta-27-desktop-audit-workflows) · [Narrator walkthrough](docs/desktop-ui-audit.md#windows-narrator-walkthrough)

### Q-032 - Desktop edit history budget

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-26
- **Affected phase** Phase 9C resource limits.
- **Resolution** Each project or draft history keeps up to 100 steps or 8 MiB of accounted immutable values. Shared values count once. An oversized edit remains applied and the Undo control reports the limit.
- **Evidence** Measured a six-panel session and full-sized mask histories on Windows. The regressions cover both eviction limits, branching, oversized edits, saved-state reporting and release on close. [9C measurements](docs/phase-9.md#9c-worker-and-retention-verification)

### Q-001 - Python, dependency, and platform compatibility matrix

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-15 / 2026-11-15
- **Affected phase:** 0.
- **Impact and evidence:** CPython 3.13 and the Poetry lock passed native imports, CLI and worker startup, ASTAP, PySide6, and two local bundle runs on Windows 11 x64.
- **Current assumption:** Use CPython 3.13 and the optional PySide6 Essentials extra for the initial Windows target.
- **Next action / responsibility:** Repeat the [copied-bundle workflow](docs/phase-3f.md#pending-clean-machine-check) on a fresh Windows 11 x64 installation. Revisit additional platforms under Q-008.
- **Closure condition:** Record the locked stack and successful checks for the initial Phase 0 target.
- **Resolution:** 2026-11-15. The Windows-only development gate is met. See [Phase 0 evidence](docs/phase-0.md) and [ADR-0003](docs/adr/0003-windows-first-platform-scope.md).

### Q-002 - Pixel-unit and pixel-area contract

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-15 / 2026-11-15
- **Affected phase:** 0 contracts and 1 reprojection.
- **Impact and evidence:** Pixel-area handling determines whether output samples preserve field brightness or represent integrated flux per pixel.
- **Current assumption:** Read source scaling and retain the unit label. Reproject declared surface brightness and include output pixel solid angles when integrating its aperture flux.
- **Next action / responsibility:** Apply the contract to Phase 1 reprojection and export. Add an area-aware conversion and dedicated tests when integrated-flux inputs enter scope.
- **Closure condition:** Document the convention and check its scale-change behavior against independently calculated values.
- **Resolution:** 2026-11-15. [ADR-0002](docs/adr/0002-surface-brightness-reference.md) records the convention. The uniform-field and Gaussian scale-change fixtures passed on Windows.

### Q-004 - Resource budgets and representative workload

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-15 / 2026-11-18
- **Affected phase:** Phase 0 scheduling, Phase 1 rendering, Phase 2 solvers, Phase 3 preview, Phase 3.6 deadlines, and Phase 4B large-job scaling.
- **Impact and evidence:** The renderer has one synchronous worker and no queued tiles. The optimized full Windows runs peaked at 20.215 MiB reservation, 140.68 MiB working set and 146.06 MiB commit across the three jobs. Separate evidence covers two-panel rendering, native catalog mappings and desktop preview memory. [Phase 4B results](docs/phase-4b.md#footprint-selection-results) · [Phase 1 measurements](docs/phase-1.md#working-set-and-cancellation) · [Phase 2 solver measurements](docs/phase-2.md#windows-solver-evidence) · [Phase 3C preview measurements](docs/phase-3c.md#resource-check)
- **Current assumption:** Default to 128-pixel render tiles, a 64 MiB working reservation and a 2048 MiB output limit. Reserve the preview raster and cap its longest edge at 512 pixels. Account for display, GPU and native catalog allocations separately. [TIFF decode reservation](docs/phase-3a.md#sample-and-metadata-contract) · [Solver staging limit](docs/phase-2.md#offline-solvers)
- **Next action / responsibility:** Measure any future blend buffers, parallel scheduler or extended workload against the named reference.
- **Closure condition:** Document defaults and over-budget behavior, and verify bounded queues, reservations, cancellation and measured peak usage at the Phase 4B scale.
- **Resolution:** 2026-11-18. The three full 12-panel exports, the 6 MiB forced split, the 2048 MiB output refusal and cancellation/retry passed. The benchmark's full RGB job uses a saved 3072 MiB limit. [Phase 4B reference and comparison](docs/phase-4b.md)

### Q-007 - FITS metadata, coverage, and independent export validation

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-15 / 2026-11-15
- **Affected phase:** 0 I/O contracts and 1 FITS export gate.
- **Impact and evidence:** The FITS reader applies source scaling and validity. The exporter writes float32 brightness, NaN for uncovered samples, and an unscaled binary `COVERAGE` image. The reader recognizes this coverage extension on reimport.
- **Current assumption:** Derive output WCS from the render grid and record shared `BUNIT`/`FILTER` and source fingerprints in the header.
- **Next action / responsibility:** Apply independent reopen checks to future formats and channel layouts when their contracts are implemented.
- **Closure condition:** Document and verify pixels, scaling, coverage, WCS, crop/rotation, and SIP removal with small fixtures and independent evidence.
- **Resolution:** 2026-11-15. CFITSIO reopened the exact two-panel result, and the cropped and rotated export matched analytic TAN and SIP checks. [Phase 1 FITS validation](docs/phase-1.md#numerical-and-windows-checks)

### Q-006 - Offline solver and catalog deployment

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-15 / 2026-11-17
- **Affected phase:** Phase 0 adapter experiment, Phase 2 offline astrometry, Phase 3.1 desktop solver settings and jobs, and Phase 3.5 revalidation.
- **Impact and evidence:** The Windows M13 reference passed both hinted and blind Gaia DR3 and ASTAP, ordered fallback, real ASTAP cancellation, missing-catalog diagnostics, and unchanged-source checks. The catalog and index were verified against the versioned manifest.
- **Current assumption:** Install explicit local Gaia and ASTAP files separately, keep the Gaia catalog and index version paired, and save solved WCS in a source-bound sidecar.
- **Next action / responsibility:** Recheck the solver matrix on catalog updates and during release packaging. Track the 40′ M42 coverage result under Q-015 and release notices and data terms under Q-005.
- **Closure condition:** Record a tested solver/version/catalog matrix and deployment/update policy, including ordered fallbacks, cancellation, missing-catalog diagnostics, exhausted-chain behavior, and unchanged-source checks.
- **Resolution:** 2026-11-15. The backend decision and Phase 2 evidence record results, catalog provenance, and the update procedure. The 3.5C Windows rerun verified the M13 matrix, new M42 fields, solver cleanup, and the Documents XPSD format diagnostics. [ADR-0010](docs/adr/0010-seiza-gaia-backend.md) · [Phase 2 setup](docs/phase-2.md#offline-solvers) · [Phase 3.1C desktop checks](docs/phase-3b.md#desktop-plate-solving) · [Phase 3.5C solver results](docs/phase-35.md#m42-offline-astrometry-and-documents-catalogs)

### Q-012 - Desktop terminal scope

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-11-16 / 2026-11-18
- **Affected phase:** 4C desktop command panel.
- **Impact and evidence:** The desktop panel reuses the Phase 4A CLI arguments, report formats, render limits, and cancellation. [CLI contract](docs/phase-4a.md#result-contract) · [Worker decision](docs/adr/0019-desktop-command-worker.md)
- **Current assumption:** Keep the panel scoped to AstroMosaic commands, with session history, output, progress, and cancellation.
- **Next action / responsibility:** Retain the source and packaged command-panel checks for future CLI changes.
- **Closure condition:** Record the selected desktop terminal scope and verify its agreed workflows on Windows 11 x64.
- **Resolution:** 2026-11-18. Windows source and copied CPU/OpenGL desktop checks passed. The windowed executable and console CLI produced the same validation JSON and FITS bytes. The panel's progress, session history, cancellation, cleanup and retry passed. [Windows evidence](docs/phase-4c.md#local-windows-results)

### Q-013 - Optical metadata conventions for solve hints

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-16 / 2026-11-18
- **Affected phase:** 3.1A panel metadata and the 3.6A TIFF EXIF/XMP extension.
- **Impact and evidence:** FITS writers may report native or effective pixel pitch. The reader supports numeric FITS-style optical fields in FITS and AstroMosaic TIFF. Binned fixtures verify native and effective pitch, while a conventional TIFF resolution tag leaves the optical values unset. [Optics tests](tests/integration/test_panel_inspection.py)
- **Current assumption:** Interpret the documented field conventions and use panel overrides or a compatible blind solve when the image has no reliable scale hint.
- **Next action / responsibility:** Evaluate additional metadata mappings when a representative acquisition export establishes its field meaning and units.
- **Closure condition:** Document supported conventions and verify the derived scale and missing-metadata behavior with representative fixtures, including a binned case.
- **Resolution:** 2026-11-16. Synthetic FITS and TIFF cases passed, including stale masked WCS and ambiguous binning. Local Gaia and ASTAP solved M13 using embedded optical hints. [Supported metadata and Windows evidence](docs/phase-3b.md#panel-wcs-and-plate-solve-hints)

- **Extension:** 2026-11-18. [3.6A](docs/phase-36a.md#tiff-metadata-at-panel-import) verified standard EXIF/XMP physical focal length, focal-plane inch/centimeter units and camera display, including both owner TIFFs. Print DPI, 35 mm equivalents and ambiguous/invalid resampling or zoom metadata do not create sensor-scale hints. Explicit source fields and user overrides retain precedence; absent reference dimensions leave nominal pitch labeled as a hint.

- **Follow-up:** 2026-11-18. The panel dialog now fills its optical fields from background inspection. Standard TIFF tags and XISF image properties enter the same solve-hint path as FITS optical fields. FITS fixtures verify already-binned pitch from N.I.N.A. and MaxIm DL. A saved panel edit still overrides its corresponding optical measurement. [Updated import behavior](docs/phase-3b.md#panel-wcs-and-plate-solve-hints) · [Cross-format checks](tests/integration/test_panel_inspection.py)

### Q-014 - Regression coverage for narrow overlaps, saturation, and WCS reuse

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-17 / 2026-11-17
- **Affected phase:** 3.5B revision and 3.5C verification.
- **Impact and evidence:** Three automated regressions verify offset selection with a four-pixel overlap, exclusion of saturated stars from gain measurements, and masked WCS reuse. [Review and reproduction](docs/phase-35.md#supplementary-results-and-follow-up) · [3.5B results](docs/phase-35.md#phase-35b-regression-results)
- **Current assumption:** Use deterministic synthetic fixtures for the suite and the recorded M13 and M31 recipes for real-field checks.
- **Next action / responsibility:** Rerun the recorded cases when changing refinement, masks, or WCS reuse.
- **Closure condition:** The added regressions protect the frozen sample, geometry, and fitting criteria. The Windows source and bundled checks meet the recorded thresholds.
- **Resolution:** 2026-11-17. The 88 source tests, identical masked CLI exports for common WCS inputs, and the real-field checks met their thresholds in 3.5C. [Windows verification](docs/phase-35.md#phase-35c-windows-verification)

### Q-015 - Offline solver coverage on the 40′ Orion field

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-11-17 / 2026-11-18
- **Affected phase:** Phase 3.6A fixtures and 3.6F real-field verification, following the coverage finding in 3.5C.
- **Impact and evidence:** Portable Seiza 0.48.2 solved the 40′ ESO M42 cutout with hints. Its blind index exhausted 400 hypotheses. ASTAP CLI-2026.11.01 with D05 failed hinted solving and timed out blind. Seiza solved the 55′ M42 cutout blind. [M42 inputs and results](docs/phase-35.md#m42-offline-astrometry-and-documents-catalogs)
- **Current assumption:** The verified 40′ ASTAP-only Orion workflow uses CLI-2026.11.01, D20 or D50, and pointing and scale. The policy can recover locally from a wrong scale when pointing is usable.
- **Next action / responsibility:** Retain the dense catalog matrix when checking future recovery policy changes. Q-016 tracks catalog-dependent quality and broader field coverage.
- **Closure condition:** Record validated solutions and elapsed times across a named subdegree sample, or document the supported hint requirements for those fields.
- **Resolution:** 2026-11-18. D20 and D50 qualified the 40′ Orion fixture with both hints. The three dense catalogs reached the 60-second cap in blind Orion trials. The named M31 40′ and M13 55′ controls recorded validated solutions and times. [Dense catalog results](docs/phase-36-results.md#dense-astap-catalog-verification)

### Q-017 - Automatic ASTAP catalog selection and ASTAP-only quality evidence

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-17 / 2026-11-18
- **Affected phase:** Phase 3.6A capabilities, 3.6B catalog automation, 3.6D candidate validation and 3.6F settings/migration.
- **Impact and evidence:** Earlier ASTAP silently substituted D05 for a missing manual D20. AstroMosaic now inventories tiles, checks the actual native catalog identity and verifies the selected catalog's solution. Verified D05 Auto and Unicode path coverage preceded the dense-catalog matrix. [Implementation results](docs/phase-36-results.md)
- **Current assumption:** Fresh settings use Automatic. Use verified native selection or explicitly pass a complete supported D-series set. Keep manual choices pinned and qualify ASTAP-only results with independent local catalog matches under the common quality thresholds.
- **Next action / responsibility:** Rerun selection and missing-tile controls on CLI or data updates. Q-016 tracks the Orion D80 quality rejection. Q-005 retains catalog redistribution review.
- **Closure condition:** Automatic/manual modes, actual catalog provenance and the ASTAP-only quality path pass real Windows native cases, including missing/partial catalogs and unknown/bad FOV. Preserve user ASTAP settings and original images, and report unsupported cases.
- **Resolution:** 2026-11-18. Real single and mixed D-series sets verified native Automatic and manual pinning. Automatic bypassed incomplete D80 and qualified with D50. Pinned incomplete and missing D80 produced diagnostics without sidecars. The alternate CLI used explicit D20. Source, copied console and native desktop checks verified catalog provenance, supported recovery, saved settings and unchanged source hashes. [Dense catalog results](docs/phase-36-results.md#dense-astap-catalog-verification)

### Q-018 - End-to-end solve deadlines and compatibility

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-17 / 2026-11-18
- **Affected phase:** Phase 3.6A budget freeze, 3.6C orchestration/cleanup, 3.6F CLI/desktop/report compatibility and Phase 4 automation.
- **Impact and evidence:** The implementation keeps `--timeout` per native attempt and shares a default 120-second panel deadline through source opening, staging, searches, validation, and sidecar publication. Gaia catalog/native work uses reaped spawn workers. Source tests pass late-candidate, late-publication and nonresponsive-worker cases. Version 1 reading and version 2 publication are covered. [Deadline contract](docs/phase-36.md#7-total-deadline-cancellation-and-reporting) · [Results](docs/phase-36-results.md#deadlines-and-compatibility)
- **Current assumption:** Local Windows samples support the stated deadlines at checkpoints. Filesystem and OS stalls can add a reported overrun. Neither the validation reserve nor worker cleanup restarts the panel timer.
- **Next action / responsibility:** Carry the panel and batch report into Phase 4 automation. Keep clean-machine and storage-dependent timings separate.
- **Closure condition:** Deterministic boundary tests and real source/portable jobs meet the frozen whole-pipeline, cancellation and cleanup limits, reject late success, retain earlier panels, and read old settings/projects/sidecars without silent semantic changes.
- **Resolution:** 2026-11-18. The source and portable local Windows gates passed. A real ASTAP cancellation reaped the process and cleared scratch in about 0.025 seconds. Portable exhaustion and timeout published no sidecars. [Deadline evidence](docs/phase-36-results.md#deadlines-and-compatibility)

### Q-019 - Owner wide-field TIFF solve and regional validation coverage

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-17 / 2026-11-18
- **Affected phase:** Phase 3.6A real fixtures, 3.6D scale recovery, 3.6E regional/SIP accuracy and 3.6F acceptance.
- **Impact and evidence:** The two 6000 × 4000 RGB owner TIFFs contain Nikon D5300 EXIF with 24 mm focal length and nominal 3.9083 micrometer pixels (33.59 arcsec/pixel). The load path now imports these hints; local Gaia TAN solves found 890/894 matches at about 54 arcsec RMS. [3.6A broad blind/SIP probes](docs/phase-36a.md#owner-wide-field-results) found 992/1009 native matches at about 10 arcsec RMS; independent D05 checks found 1425/1461 matches at about 13 arcsec RMS. The 21.TIF fine support map contains insufficient-star cells, so this is not an entire-frame accuracy certificate. Correct wide-field ASTAP hints recommend missing W08 and fail after D05 fallback/cropping.
- **Current assumption:** Keep source TIFFs ignored, immutable and offline. Use native EXIF focal-plane units rather than print DPI or 35 mm equivalent focal length. Distinguish approximate optical hints, native fit statistics and independent regional evidence. Keep supported ASTAP catalog domains and broad Gaia recovery ranges explicit.
- **Next action / responsibility:** Retain the private files as optional local regression inputs and continue to show insufficient regional support. Wide-field ASTAP catalog validation is a separate format and deployment follow-up.
- **Closure condition:** The owner cases have reproducible source/portable outcomes under the finalized quality/budget policy, with unchanged image hashes, explicit supported catalog/scale ranges and independent spatial accuracy or documented support limitations. Native solve success alone does not close this topic.
- **Resolution:** 2026-11-18. Both source and portable runs qualified SIP-3 after recovery. The independent D05 edge P95 values were 0.895 and 0.985 px. The original files matched their initial SHA-256 values, and each new sidecar drove an independently reopened RGB export. [Windows evidence](docs/phase-36-results.md#portable-windows-verification)

### Q-021 - ZEA antipode and exported crop validation

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-18 / 2026-11-18
- **Affected phase:** Phase 5B sky geometry and format reimport.
- **Impact and evidence:** The antipode is non-unique on the ZEA rim. With the installed WCSLIB, a polar rim coordinate could round-trip, and FITS header rounding could place a nominal rim sample just inside the domain.
- **Current assumption:** Apply a native-latitude guard around the antipode and keep the bounded full mapper. Allow a cropped source with valid support to validate at a nearby in-frame reference position.
- **Next action / responsibility:** Carry the fixture into future geometry changes and verify the domain of each added projection.
- **Closure condition:** The rim and exterior are uncovered, the valid crop reopens with its WCS, and an entirely invalid crop leaves the destination free.
- **Resolution:** 2026-11-18. The polar fixture passed with serialized WCS and a shifted panel. The rim-centered crop reopened with 12 valid positions. The fully outside crop removed its temporary output. [Windows results](docs/phase-5b.md#local-windows-results)

### Q-022 - Native desktop test automation process exits

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-11-19 / 2026-11-19
- **Affected phase:** Local Windows desktop application test automation and Phase 6E native acceptance.
- **Impact and evidence:** An earlier multi-window run timed out and exited with `0xc0000409` on both renderers. The reduced real M17 and ALPACA replay reproduced the exit when it dropped the old window during deferred cancellation. Qt reported destruction of a running `QThread`. The initial local report is `output/application-tests/20261119-110157-116/test-report.md`. [Recorded lifecycle findings](docs/application-test-findings.md#native-desktop-lifecycle-and-release-acceptance)
- **Current assumption:** Retain the window through accepted close and worker teardown. Release OpenGL preview resources on the UI thread while their context is usable.
- **Next action / responsibility:** Retain the real replay and repeat the lifecycle checks on the clean-machine candidate selected for release.
- **Closure condition:** Identify the cause of the process exits and record a repeatable native run of the affected window transition on both renderers.
- **Resolution:** 2026-11-19. Eight orderly source and frozen desktop sequences passed across CPU and OpenGL. They verified idle reopen, close during preview and export, temporary-file cleanup and same-destination retry. The normal OpenGL teardown warning was traced to deferred texture destruction and fixed. [6E lifecycle evidence](docs/phase-6.md#local-windows-lifecycle-and-package-results)

### Q-023 - Wide ZEA preview coordinate warnings and runtime

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-11-19 / 2026-11-19
- **Affected phase:** Shared sky coordinate mapping and Windows preview performance in phases 3C, 4B, 5B and 6D.
- **Impact and evidence:** Both desktop backends and the 6A source CLI emitted the Astropy all-NaN-slice warning on the PA4 ZEA mosaic. The PA4-10 replay located 16,384 finite sky directions outside the panel's TAN projection in the first 128 × 128 tile. [Original findings](docs/application-test-findings.md#wide-zea-diagnostics-and-preview-performance) · [6D replay](docs/phase-6.md#local-zea-geometry-and-performance-results)
- **Current assumption:** Send only finite core inverse seeds to the distortion solver. Use all-panel mapping wherever a conservative ZEA footprint is unavailable.
- **Next action / responsibility:** Retain the real PA4 replay and timing baseline for future geometry and scheduler changes. Carry the qualified outputs into 6E.
- **Closure condition:** Explain or handle the warning's confirmed cause, retain geometry and coverage checks, and record a repeatable timing comparison on a fixed project.
- **Resolution:** 2026-11-19. The real replay, native previews and full source export no longer emit the warning. The 6A reference and both guarded full ZEA paths match for samples, coverage and WCS. Candidate selection reduced the full-render mapping count from 4,335 to 1,086. TIFF reads account for the largest remaining preview cost. [6D measurements](docs/phase-6.md#local-zea-geometry-and-performance-results) · [ADR-0024](docs/adr/0024-conservative-zea-footprints.md)

### Q-024 - Preview of solved RGB TIFF panels

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-21 / 2026-11-21
- **Affected phase:** Phase 3C desktop preview and export setup.
- **Impact and evidence:** Two verified WCS sidecars reopened successfully. The saved project lacked filter and brightness declarations, and its default sky grid sampled only one panel. The original desktop failure gave a CLI flag instead of the corresponding setting.
- **Current assumption:** Use a grid that covers both panels and supply a common label and scale for compatible linear samples. Linearized sRGB derivatives can be used for a relative visual preview. [Desktop workflow](docs/phase-3c.md#desktop-workflow)
- **Next action / responsibility:** Retain the desktop calibration diagnostic regression when verifying the next Windows build.
- **Closure condition:** Explain the failure in the desktop log and verify a reopened preview that includes each panel and their common coverage.
- **Resolution:** 2026-11-21. The Command Panel identifies the missing settings. A separate project with linear-light visual copies and a fitted grid previewed both panels on native CPU and OpenGL. The source and portable CLI validated the project. The original file hashes matched.
- **Follow-up:** 2026-11-21. Beta 4 assigns `Unspecified` to unlabeled panels. The original project reaches brightness validation, and the packaged CPU and OpenGL backends previewed both real linear TIFF panels with their filter labels removed. [Per-band workflow](docs/phase-5c.md)
- **Follow-up:** 2026-11-21. The latest saved project still referenced the sRGB input TIFFs and the default output grid. A separate visual preview project reused the validated linear-light copies after checking their WCS against the latest sidecars and their sampled values against the sRGB transfer. The beta 6 CLI and native OpenGL checks passed with both panels represented.
- **Follow-up** 2026-11-21. Beta 7 previews the original TIFFs directly with automatic framing. See Q-028 for the packaged verification.

### Q-025 - Identify the local Windows build after source changes

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-21 / 2026-11-21
- **Affected phase:** Local Windows desktop builds and handoff.
- **Impact and evidence:** The earlier `0.1.0b2` executable came from a snapshot that preceded the Command Panel startup and sky preview diagnostic fixes. The merged source still reported the same version.
- **Current assumption:** Use the desktop title, versioned runtime folder and recorded source commit to identify a local beta. [Windows build workflow](docs/windows-release.md#build-portable-windows-packages)
- **Next action / responsibility:** Verify the title and the affected workflows on each successor build used for handoff.
- **Closure condition:** Provide a separately identified executable from the merged source and verify both desktop changes in the packaged runtime.
- **Resolution:** 2026-11-21. Local beta 3 reports its own title and carries the source revision and launcher hash. The Command Panel and preview checks passed on native Windows CPU and OpenGL.

### Q-026 - Plate Solve activity before the first panel finishes

- **Status / priority:** Resolved / P2
- **Opened / updated:** 2026-11-21 / 2026-11-21
- **Affected phase:** Phase 3.1C desktop plate solving.
- **Impact and evidence:** The desktop bar showed 0% until the first panel produced an outcome. A single-panel solve could look idle throughout its search. The desktop regression reproduced this display while the worker was active.
- **Current assumption:** Show percentages at completed solve steps and update elapsed time while the native solver searches. Display the active panel, backend and phase beside the job controls.
- **Next action / responsibility:** Retain the stage progression, narrow-window layout and real M13 Windows checks in later builds.
- **Closure condition:** Single-panel and batch solves report increasing percentage milestones. The status advances with the active work, and cancellation retains completed outcomes and reports partial progress.
- **Resolution:** 2026-11-21. Beta 5 rendered distinct animation frames during real single-panel and batch M13 solves in the packaged runtime. Cancellation preserved the first WCS, retry solved the remaining panel, and revalidation animated with CPU and OpenGL previews active. [Windows build verification](docs/windows-release.md#verification-status)
- **Follow-up:** 2026-11-21. Beta 10 adds the step-based percentage in a wider strip. The real ASTAP D05 and Gaia DR3 M13 runs verified the displayed stages, elapsed timer and cancellation in source and both packaged preview modes. The Command Panel shows its own progress during its commands. [Beta 10 progress verification](docs/phase-3b.md#beta-10-progress-verification)

### Q-027 - Dialog-free project lifecycle and headless preparation

- **Status / priority:** Resolved / P1
- **Opened / updated:** 2026-11-21 / 2026-11-21
- **Affected phase:** Phase 4A headless automation and Phase 4C desktop commands.
- **Impact and evidence:** The Command Panel could run CLI jobs against saved files. First save, open, relink and closing a dirty desktop project required GUI input. The standalone solver could produce a sidecar for one panel, and batch scripts needed a separate way to attach results to an existing project.
- **Current assumption:** Use explicit session paths and write new manifests for file-based preparation. Accept supplied label masks and numeric placement with the existing geometry validators. Phase 7E tracks saving and rendering terrain control-point geometry.
- **Next action / responsibility:** Keep the session and project preparation regressions in Windows verification for later builds.
- **Closure condition:** The live project can be saved, reopened and exported without dialogs. The standalone CLI can relink, solve and prepare mixed-layer projects from supplied paths, and failures preserve the inputs and permit retry.
- **Resolution:** 2026-11-21. The beta 6 desktop exercised the M13 lifecycle with zero modal dialogs, and the console attached WCS and exported M13 after a deadline retry. The real Paranal run imported label masks, aligned the two ground panels, verified proposed and numeric placement, and reopened the composition. [Windows evidence](docs/windows-release.md#verification-status)

### Q-028 - Automatic sky preview for solved panels

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-21
- **Affected phase** Phase 3C desktop sky preview and export setup.
- **Impact and evidence** The beta 6 workflow for the owner TIFFs required a manually framed grid and separate linear-light copies. The original images carry standard sRGB profiles and have usable WCS after offline solving.
- **Current assumption** Fit new sky previews from the selected WCS footprints. Decode recognized unsigned 16-bit RGB sRGB TIFFs in the visual preview. Keep the fitted grid temporary until the user explicitly adopts it. [ADR-0025](docs/adr/0025-automatic-sky-preview.md)
- **Next action / responsibility** Keep the automatic grid, sRGB and science validation regressions in Windows verification.
- **Closure condition** Both original panels solve and appear in the preview with measurable overlap. The saved grid changes only on explicit adoption and scientific export still rejects the encoded panels.
- **Resolution** 2026-11-21. Source OpenGL and bundled CPU and OpenGL each solved both originals and built the preview. The bundled runs matched 109,331 valid samples and 23,020 common samples. Explicit grid adoption and scientific rejection passed, and the inputs retained their hashes. [Windows workflow verification](docs/phase-3c.md#windows-verification)

### Q-030 - Adaptive framing and interactive preview verification

- **Status / priority** Resolved / P1
- **Opened / updated** 2026-11-22
- **Affected phase** Phase 8B desktop preview and saved crop follow-up.
- **Impact and evidence** The fixed point overview could drop fine structures and enlarge aliasing at high zoom. The adaptive overview, 1:1 detail and crop editor must share the saved output geometry and retain fixed photo tone across view changes. [ADR-0027](docs/adr/0027-adaptive-sky-preview.md)
- **Current assumption** Use bounded linear-light area samples for the overview and exact full-resolution samples for a visible bounded detail window. Preserve user locks and adopt a dragged crop explicitly.
- **Next action / responsibility** Retain the real crop and zoom replay for future native releases. Include the adaptive workflow in the clean-machine acceptance matrix.
- **Closure condition** Verify crop editing and reopening, independent output WCS and samples, stable tone, native redraw, resource limits, cancellation and retry in source and portable Windows.
- **Resolution** 2026-11-22. Beta 12 verified the visible crop handles and 1:1 detail on native CPU and OpenGL. The copied CLI and both desktop paths exported identical crops. Independent WCS, exact RGB and coverage matched the full-resolution reference region. [Beta 12 results](docs/phase-8.md#8b-adaptive-preview-follow-up)

### Q-031 - Architecture review follow-up

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-26 / 2026-11-26
- **Affected scope** Post-Phase-8 project plate solving.
- **Impact and evidence** The desktop and CLI duplicated the batch stop rules. CLI WCS reuse checks ran on the entire sky selection before filtering the requested panels, so an unselected panel could exhaust the job budget.
- **Resolution** The Qt-free [project module](src/astromosaic/storage/project.py) runs the ordered batch and stops on cancellation or job exhaustion. The desktop retains completed outcomes and the CLI publishes a complete copy atomically. [CLI reuse checks](docs/phase-4a.md#prepare-a-project-without-the-desktop) inspect just the panels selected for the job.
- **Verification** A selected-panel regression reproduced the old failure. All 36 focused Windows source tests passed after the fix, including native-solver diagnostics and CLI budget, cancellation and publication checks. The full offscreen source suite passed 261 tests with six documented skips.

### Q-033 - Composition overlap highlight at detail zoom

- **Status / priority** Resolved / P3
- **Opened / updated** 2026-11-26 / 2026-11-26
- **Affected scope** Desktop composition preview presentation.
- **Impact and evidence** Toggling Highlight Overlap changed the overview but left the displayed 1:1 detail in its previous colors. The detail worker applied the highlight once, and later redraws reused that choice.
- **Resolution** The viewport uses the active highlight setting for both views. It retains the original detail frame so the toggle can update color immediately in either direction while preserving the detail region, tone, coverage and 1:1 indicator. [Composition workflow](docs/phase-3e.md#desktop-workflow)
- **Verification** The framebuffer regression reproduced the mismatch on CPU and OpenGL before the fix. Native Paranal tests passed on both. They checked both toggle directions and a new 1:1 result delivered while Highlight Overlap was enabled.

### Q-034 - Sky preflight output suffix

- **Status / priority** Resolved / P2
- **Opened / updated** 2026-11-26 / 2026-11-26
- **Affected scope** Phase 4A scientific sky preflight.
- **Impact and evidence** A mono project could pass validation with a proposed `.bin` file and fail export because the FITS writer rejected the suffix.
- **Resolution** Scientific sky preflight and rendering now use the writer's suffix check. Existing FITS aliases remain case-insensitive. [CLI validation workflow](docs/phase-4a.md#create-and-validate)
- **Verification** The CLI regression reproduces the earlier mismatch and checks matching diagnostics, rejection without a part file, and acceptance of an uppercase `.FIT` destination.

## New Entry Template

```markdown
### Q-NNN - Short descriptive title

- **Status / priority:** Open / P1
- **Opened / updated:** YYYY-MM-DD / YYYY-MM-DD
- **Affected phase:** Phase and the specific action or gate affected.
- **Impact and evidence:** What is uncertain or failing; reproduction or evidence link.
- **Current assumption:** Safe temporary behavior or workaround, including limitations.
- **Next action / responsibility:** Concrete investigation or decision and who can resolve it.
- **Closure condition:** Observable evidence needed to close the topic.
- **Resolution:** Add the date, outcome, and evidence/ADR when resolved.
```

### Q-060 - S3 open items (composition)

- **Status / priority** Closed (2026-12-06): items 2–6 resolved in S4; item 1 closed by owner decision
- **Opened / updated** 2026-12-05 / 2026-12-06
- **Affected workflow** Sky + Ground composition exports and previews.
- **S4 update (2026-12-06, branch `sg-s4-fine-adjustment`):**
  - (2) Time: the photo composition export of `pano16-denoise` went from 3.39× to 2.59× the sky export (sky 3.15 s, composition 8.18 s; target 2.0×).
    - Ground panels are skipped for tiles their masks cannot reach.
    - The plain render is coverage-only.
    - Gap models are fitted in parallel.
    - What remains: the gap fit reads the raw TIFFs (about 1.2 s), and the write phase alone is 2.07×.
    - **Owner decision (2026-12-06):** 2.59× is accepted; no gap-model cache. Item 2 is resolved.
  - (4) Resolved: the desktop viewport draws the layered GPU scene and switches the layer views without a job.
  - (5) Resolved: `export-photo --alpha-output`, and an alpha checkbox for linear composition exports in the desktop.
  - (6) Resolved: `G` stays derived, and the user's offset is saved (manifest 18).
  - (1) Closed without a flag (owner decision 2026-12-06). On 2026-12-06 automatic masks had boundary-less columns in pano16-denoise and pano16 panel 4 (17% all sky) and in 9 of 16 masked panaroma1 panels (3-7% all ground in 3, 23-90% all sky in 6), all correct masks the owner accepted. Two-label masks label every cell, so these columns render with their labels and no hole, and an all-sky or all-ground column has no edge to refine. A flag would mark good panels for review.
- **Impact and evidence** (1) Columns without a sky/ground boundary keep the hard labels; flagging such masks *Review* (spec 6.2) is not built. (2) The composition took 7x (166 s against 24 s) to 58x (rerun with a cache rebuild) the sky export time on `pano16-denoise`, against a 1.6x target. The 2026-12-06 review pass cut the gap-fill compute 3-5x on synthetic panels with identical output; the real-data time is not re-measured. (3) Resolved 2026-12-06: `LayerReport.filled_px`, `max_gap_px` and the fit fallback count now read correctly in photo and preview modes (the plain sky render is kept beside the wrapped source). (4) The interactive GPU viewport does not show layered scenes; the GPU compositor is verified offscreen only, and the desktop preview uses the CPU path. (5) The alpha export has no desktop checkbox and the CLI has no flag for a photo composition export. (6) `G` is derived at render time and not saved (manifest unchanged).
- **Current assumption** Product first (owner decision: product over scientific gates): the owner accepted the visual result; speed and the items above follow.
- **S4 final review minors (resolved 2026-12-06, branch `sg-s4-minors`):** the ground EV is limited to ±16 (the CLI refuses `--ev 1100`); a loaded offset is normalized; a GPU failure after a layer-view switch rebuilds the CPU frame and clears the report; an existing alpha file is refused before the export job starts; the GPU scene preview's composition statistics are tested against the CPU preview. Original list: EV has no upper bound (`--ev 1100` saves, then the export fails with "Result too large"); a hand-edited manifest offset such as yaw 360 is not normalized on load; a GPU layer-view switch can leave a stale CPU frame and layer report if the GPU later falls back; an existing `<file>-alpha.tif` fails the desktop export only after review; composition statistics in the GPU path (S4a item 3) have no test.
- **Next action / responsibility** None. The deferred minors are fixed on `sg-s4-minors`, awaiting merge approval.
- **Closure condition** Met: items 2–6 resolved, item 1 closed by owner decision. (The 2x time target was relaxed to the accepted 2.59x.)


### Q-061 - Automatic masks label sky domes above ridges and bushes as ground

- **Status / priority** Open; medium (the render now corrects it, the saved masks still carry it)
- **Opened / updated** 2026-12-06
- **Affected workflow** Sky + Ground masks, composition edges.
- **Problem:** The automatic estimate labels domes of plain sky 3-4 cells (about 50-70 px) above a ridge, a bush or a crown as ground, taller than the 2-cell band of the pixel edge refinement. With the beta 45 ground tone (gains and vignetting only) the ground layer drew that sky brighter than the sky layer: pale halos along the `s4_sg` cliff (owner report).
- **Mitigation (branch `sg-sky-cells`):** `cell_corrected_mask` (then `sky_corrected_mask`) in [`edge_refine.py`](src/astromosaic/pipeline/edge_refine.py) returns ground cells within 6 cells of the sky to the sky when their low and high brightness percentiles and median color match the nearest sky references and not the ground ones, and they join the sky. It runs at render time, so saved masks and the ground solution stay as they are.
- **Also open (2026-12-22):** The return to the sky also applies to masks the user edited, so painted ground that looks like sky can be drawn as sky. Skipping it for a whole edited mask would bring back the domes the user did not touch; it needs a record of the edited cells.
- **Next action:** Decide whether the estimator itself should stop growing these domes (would change saved masks and need a re-Align), and measure the one-time decode cache rebuild that a changed mask causes.

### Q-062 - S5 real set with separate ground frames

- **Status / priority** Open; low (deferred by the owner on 2026-12-07)
- **Opened / updated** 2026-12-07
- **Affected workflow** Sky + Ground composition with *Ground*-only panels.
- **Problem:** S5 acceptance asks that a real set with separate ground-only exposures composes without manual mask edits beyond review. `pano16`, `pano16-denoise` and `panaroma1` contain only mixed (*Sky + Ground*) or sky frames, and Phase 6 and 7 rules require real observations.
- **Decision:** The owner deferred this item; S5 closes without it.
- **Next action:** When the owner supplies such a set, run the composition and the ground gain solve on it and record the result.

### Q-063 - R6a guided workflow open items

- **Status / priority** Open; low
- **Opened / updated** 2026-12-08 / 2026-12-09
- **Affected workflow** Guided desktop flow and `astromosaic mosaic <project>`.
- **Problem:** Items left after the R6a acceptance run:
  1. Failed plate solves cost time. On `pano16-denoise` (24 mm) ASTAP solved 0 of 5 panels, as in earlier runs; the whole CLI flow took 412 s, while the desktop preview and export of the saved flow project took 28 s and 49 s. The share of the failed solves was not measured. **Measured 2026-12-09 (R7, beta 47 source):** 407 s in total, solve phase about 320 s (79 %), ASTAP 0 of 5; `--progress` reports nothing during the solve.
  2. Camera TIFFs without a units tag need a photo profile (`project set-photo --photo-profile linear-srgb`, or the desktop photo setting) before the flow can export; the guided flow does not ask for it. Related: [Q-054](#q-054---linear-pixinsight-tiffs-tagged-srgb).
  3. Review (low): `solve_project_selection` counts progress from the start of a pre-filled `outcomes` list. **Fixed 2026-12-09** (counts this call's outcomes; `test_solve_selection_progress.py`).
- **Next action:** Item 1 decided by the lead (2026-12-09, owner delegated decisions): the CLI flow keeps solving, but when every panel to solve has a focal length under 35 mm and the per-panel budget is the default, it uses 30 s per panel; `--progress` now reports solve progress per panel. Measure the new flow time in the next workstation run. Item 2 (photo profile in the missing-information dialog) remains open, low. Item 1 is to be replaced by the `wide-pattern` anchors of [R8](docs/core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors) (2026-12-12). **2026-12-13:** with the catalog installed the guided flow skips per-panel ASTAP solves for wide panels; `pano16-denoise` anchors 5/5 in 0.4 s from source. Item 1 closes with the packaged check of [Q-071](#q-071---r8-follow-up-items).

### Q-064 - Packaged desktop check drives the removed 2D foreground workflow

- **Status / priority** Closed; medium
- **Opened / updated** 2026-12-09
- **Affected workflow** Windows beta handoff: [`packaging/check-windows-desktop.py`](packaging/check-windows-desktop.py).
- **Problem:** Since `58d564f` (Phase 3E 2D foreground workflow removed from the desktop) the check fails on import (`CompositionSettings`) and still drives Align Foreground, Propose Placement, Composition Settings and the `foreground` layer. It also predates the R6a guided Align and one-step export dialog. Beta 46 could not run it; the check passed CPU and OpenGL on `12db722` with the beta 46 packaging files and the same `poetry.lock` instead.
- **Resolution (2026-12-09):** Closed. The rewritten check passed on the frozen 0.1.0 release candidate (`7931fff`) on CPU and OpenGL on the owner workstation.
- **Former next action:** Run the rewritten check (branch `claude/project-thread-4yblov`) on the next beta, CPU and OpenGL, then close.
- **Progress (2026-12-09):** The check now drives the R6 desktop (Simple and Sky + Ground projects, guided Align with the real ground stage, preview side panel, one-step export dialog with alpha, command panel). `--in-process` runs it from source; it passed on CPU offscreen (Linux, source). Not yet run against a frozen bundle or on OpenGL.
