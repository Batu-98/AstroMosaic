# Panorama color: auto calibration, temperature and tint

- **Date** 2026-12-27
- **Status** Approved by the owner and implemented on 2026-12-27 on the branch `panorama-color`, not merged. [ADR-0054](../../adr/0054-panorama-color.md)

## Intent

One switch gives the finished panorama a measured starting color, taken from its own stars. Two sliders then change it to taste. Panels stay matched automatically. The owner ruled out manual color per panel, because it is too much work for users.

## What the user sees

At the top of *Light & Color* in the preview settings panel:

```text
Light & Color
  Auto color    [on]   From 8,357 stars.
  Temperature   blue    ------o------  amber     0
  Tint          green   ------o------  magenta   0
                                    [Reset color]
  Exposure      Exposure metadata
  Brightness    Standard
  ...
```

- *Auto color* has no settings. When it cannot measure, the picture stays as it is and the line gives the reason, for example *Run Align again to place the panels on the star catalog*, *Star catalog not found* or *Needs Standard brightness*.
- The sliders work on top of *Auto color*, or without it.
- *Auto color* is off in existing projects. It also starts off in new ones until the owner has judged it in a beta.
- Both sliders run from -100 to +100 and start at 0. The value can also be typed.
- Turning *Auto color* on runs a normal preview update. The picture follows a slider at once. No panel is rendered or matched again.
- The setting belongs to the project: it is saved, it can be undone, and one slider drag is one undo step.
- It covers sky and ground together, in *Use Preview Tone* and in *Preserve Tone*.
- The sliders are hidden for mono and scientific previews.
- The values are relative and carry no Kelvin number. Panels can be RAW, TIFF or edited pictures, so the true color temperature of the panorama is unknown.

## Auto color

One set of three gains for the whole panorama, measured against the Gaia colors of the bundled star catalog. The alignment already gives the sky position of every pixel, so no star detection and no pattern matching is needed.

1. In each panel that is anchored to the catalog, project the catalog stars of magnitude 6.5 to 7.5 into the panel.
2. Add up red, green and blue in 3 x 3 pixels of the 8x reduced level, minus the median of a ring around them. This level is already in memory for the tonal solve, so no original file is read. Skip masked and weak stars.
3. Correct the fitted vignetting and panel gain, and scale each star to one magnitude. Drop stars whose light is more than three times off the median: they are saturated, blended or wrong.
4. Split the stars at their median catalog color and add up the light of each half. The line through the two halves gives red/green and blue/green for a star like the Sun (BP-RP 0.82).
5. The gains make that star neutral gray. They are scaled so that the smallest gain is 1, so clipped highlights stay white.

- The light is added up before the ratios are taken. Stars cover one or two pixels and fall on random colors of the Bayer pattern, so the ratio of a single star scatters by 0.5 to 1.5 stops and an average of ratios is biased.
- The gains apply to the blended linear picture, before the black and white points, which are then taken from the calibrated picture. They are the same everywhere, so they add no seam.
- *Preserve Tone* gets brighter, because no gain is below 1. On `panaroma1` the median code goes from 66/32/25 to 66/56/49 with gains near the final ones. The share of clipped pixels stays at 0.2%.
- It needs at least 100 different stars and an error of 0.1 stop or less in both ratios. Otherwise nothing changes. A star in several panels counts once, also in the error, which comes from resampling whole stars.
- It needs the tonal solution, for the vignetting per channel. Without it the line gives the reason.
- The sky background is not forced to gray. Its own color, such as light pollution or airglow, stays.
- Average reddening by the air is corrected with the rest. The change with altitude is not.

### Measured on 2026-12-27

The implemented step on the two real sets. Values are in stops above neutral.

| | `panaroma1` (23 RAW) | `pano16-denoise` (5 TIFF) |
|---|---|---|
| Different stars | 8,357 | 4,518 |
| Red / green | +1.75 ± 0.01 | +0.77 ± 0.01 |
| Blue / green | -0.16 ± 0.01 | -0.05 ± 0.01 |
| Star measurement, first time | 0.27 s | 0.13 s |

The first version used magnitude 4.5 to 7.5 and gave +0.88 for red on `pano16-denoise`. Its TIFFs are denoised, and there the bright stars have another color than in the camera files, while broad light agrees within 0.05 stop:

| Stars of `pano16` | Denoised TIFF | Camera file |
|---|---|---|
| Magnitude 4.5 to 7.5 | +0.88 / -0.03 | +0.73 / +0.11 |
| Magnitude 4.5 to 6 | +1.59 / +0.10 | +0.70 / +0.12 |
| Magnitude 6.5 to 7.5 (chosen) | +0.76 / -0.04 | +0.74 / +0.10 |

A difference of 0.14 stop in blue remains. On `panaroma1` the change of the range moves the result by 0.01 stop. The color of a star also changes with its place in the frame, by up to half a stop in red on `pano16` ([measurements](2026-12-27-star-color-matching-design.md#why-it-was-rejected)); the result is the average over the frame.

The errors cover only the scatter. The accuracy was checked against the undemosaiced sensor values, with the same 1114 stars in eight frames of `panaroma1`:

| Source | Red / green | Blue / green |
|---|---|---|
| Sensor, 7 px aperture | +1.68 | -0.20 |
| Sensor, 13.5 px aperture | +1.79 | -0.12 |
| Developed pixels, 7 px | +1.72 | -0.13 |
| Reduced level (chosen) | +1.79 | -0.10 |

- The reduced level agrees with the sensor within about 0.1 stop. Reading full-resolution cutouts would not be better.
- The camera's own white balance on `panaroma1` has a red factor of 1.09 instead of 2.39 for daylight. The owner confirmed that this Nikon D5300 is modified for red light, and that the red of the trees comes from a fire and a headlamp.
- **A cut on the peak brightness is a trap.** It removed red-bright stars first and gave +1.43 instead of +1.73. The light against the catalog magnitude decides instead.
- **Not measured:** long lenses and long exposures, where stars of magnitude 7.5 may be saturated. The catalog reaches magnitude 10, so the range can move to fainter stars.
- Rendered previews of both sets lose their red cast. The ground of `panaroma1` keeps a cast, for two reasons seen in the raw files:
  - *Trees stay red.* Their red is real light, far above the noise: 138/45/24 above black in R/G/B, against 191/197/114 for the sky. Gains that suit starlight cannot suit them.
  - *Dark ground turns purple.* It is only 22/17/18 above black, with a noise of about 45 per pixel. The three channels are nearly equal before the white balance, which points to a small sensor floor instead of light. The white balance then multiplies red by 2.39 and blue by 1.22. `pano16` shows the same at 6/8/7. No dark frame was available to prove the floor.
- **Panels differ a little:** 0.09 to 0.16 stop around the mean. Each set is one camera and one night, so the cause may be the air or the vignetting. The calibration does not correct single panels.

### Approaches for the measurement

1. **Gaia colors of known stars (chosen).** One light pass over data in memory, no tuning. It needs an alignment with the catalog, which the packages contain.
2. **Average starlight without a catalog.** The mean star color varies little over the sky (BP-RP 1.13 ± 0.09 in 15 degree fields), and the tonal solve already measures these stars. But it missed the Gaia result by 0.2 to 0.3 stop in red and blue on both sets, and `pano16-denoise` stayed yellow.
3. **Gray sky background.** The simplest, but it removes the real color of the sky and follows light pollution.
4. **Spectral calibration as in SPCC.** More exact, but it needs sensor and filter curves and a spectral catalog.

## Temperature and tint: color rule

With temperature `t` and tint `n`, both divided by 100, each channel gets a strength:

| Channel | Strength |
|---|---|
| red | `g = 2 ^ (0.5 t + 0.25 n)` |
| green | `g = 2 ^ (-0.5 n)` |
| blue | `g = 2 ^ (-0.5 t + 0.25 n)` |

It is applied to the unit-range linear value `x` of the channel, after *Auto color* and the linked black and white points, and before the stretch:

`x' = g x / (1 + (g - 1) x)`

- `x` is clipped to 0-1 first, also in *Preserve Tone*, where the CPU code clips only during the sRGB encoding today. Without the clip, the weakest strength (`2 ^ -0.75`) has a pole at 2.47, and a very bright sample beyond it would turn black in that channel.

- Black stays black and white stays white, so clipped star cores do not take a tint. Dark values, which hold most of the sky, change by the full factor `g`.
- Nothing new is clipped, and equal input always gives equal output. The rule runs on the blended picture, so it cannot add a seam.
- The stretch already has this form with `k = (1 - m) / m` for midtones `m`. Color and stretch therefore combine into one curve per channel with `k_c = k g_c`, or midtones `m_c = 1 / (1 + k g_c)`. *Preserve Tone* is `k = 1`. The two forms agree within 6e-15 in a check over the full slider ranges.
- At ±100 of temperature, red and blue move apart by one stop. This is about the step from 6500 K to 4500 K on one side and to 13,000 K on the other.
- At 0 / 0 the present code path runs unchanged, so existing pictures stay bit-identical.

These sliders are a control for the look, not a calibration. Bright colors change less than a true white balance would change them. The exact white balance of RAW panels stays the *Daylight* / *As shot* choice in the project settings.

## Approaches for the sliders

1. **One curve per channel in the tone step (chosen).** Instant in the preview, the same formula on the CPU, in the GPU viewer and in the export, and safe for stars.
2. **Plain channel gains before the black point.** This is a true white balance of the linear data, but the black point is close to the sky level. In a calculation with black 0.045, white 0.10 and 25% midtones, a 10% gain moves a dark sky sample of 0.046 from display code 65 to 138. The chosen rule moves it only to about 68. The sliders would be too coarse to use.
3. **Color in the photo settings, before blending.** It would reuse the RAW white balance path, but every change would render the preview again and could start a new tonal solve.

## Data flow

Auto color:

- `photometry/star_color.py`: the estimate from fluxes, magnitudes and catalog colors. Pure NumPy.
- A pipeline step beside the tonal fit opens the stars and saves its result in the step store, like the tonal solution. Its key holds the panel pixels, the geometry, the tonal terms and the catalog version, so a changed panel or white balance is measured again and an export reuses the result of the preview.
- The project saves only the switch, in `photo_settings`. It stays part of the preview comparison, because turning it on needs a measurement; only the two slider values are left out.
- *Sky*, *Ground* and *Composition* use the same gains, measured on the sky.
- `PhotoExport` carries the gains. `PreviewFrame` and the render report carry the gains, the number of stars, the error, or the reason why nothing was measured.
- `DisplayFrame` takes its levels from the calibrated samples. The scene shader (`_RESOLVE`) gets one `vec3` before the levels, in both tone modes. The picture shader (`_FRAGMENT`) does not, because its frame is already calibrated. `encode_photo_tile` multiplies before `normalize_levels`. The two places in `mosaic.py` that take levels from a preview use calibrated samples, and 1:1 tiles use the gains of the overview.
- Tonal and ground solutions do not see the gains.

Temperature and tint:

- `PhotoColor(temperature, tint)` in `photometry/photo.py`: validation, `is_neutral`, and the three channel strengths. No Qt, no GPU.
- `stretch_midtones` takes one midtones value per channel. `encode_photo_tile`, `stretch_rgba`, `TonedPicture` and both shaders of `preview_gl.py` use it. The overlap highlight keeps its own color.
- `TonedPicture` keeps its codes and builds three lookup tables in place of one.
- `MosaicProject.photo_color` holds the two values, separate from `photo_settings`. It must not count as a render input: the preview, the photo overview, the tonal and ground solutions and the enhancement previews stay valid when only the color changes. An open export review does become outdated.
  Today `PreviewSelection` compares the whole project, so any project change makes the preview outdated and blocks *Export Photo*. Only the preview comparison leaves the color out. Full project equality keeps it, because undo, unsaved changes and the export review depend on it. This is the main risk of the change.
- The export takes the color from the current project. The desktop builds the photo job from the project of the last preview, which can hold an older color.
- The tone key of the 1:1 tiles (`detail_tiles.py`) and the check of the GPU export (`scene_render._difference`) include the color.
- The viewer ignores a saved color when the frame is not a photo.
- `PhotoTone` carries the gains and the color. *Preserve Tone* with a color is a `PhotoTone` without midtones.
- Manifest version 23 holds the switch and the two values, written only when *Auto color* is on or the sliders are not neutral. Older versions of the application refuse such a project, as with earlier version steps.

## Export

| Output | Color applied |
|---|---|
| Photo TIFF, PNG, JPEG | yes |
| Photo FITS, `DISPLAY` extension | yes |
| Photo FITS, linear primary cube | no |
| Scientific FITS, TIFF, XISF | no |

- The CPU and GPU export share `encode_photo_tile`, so both get it.
- The header records `PHOTOTMP` and `PHOTOTNT` when the sliders are not neutral, and the three gains as `PHOTOGR`, `PHOTOGG` and `PHOTOGB` with *Auto color*. The linear FITS cube stays uncalibrated; the gains in its header let the user apply them.
- The export review shows *Color* with the switch and the two values, and its thumbnail uses them.
- CLI: `project set-photo --auto-color / --no-auto-color`, `--temperature N` and `--tint N` save the settings. The JSON result reports the gains. `project export-photo` and the `mosaic` flow use the saved values.

## Neutral shadows (implemented apart from the rest)

At the owner's request this part was built first.

- **Setting.** A switch beside *Tone*, off by default. Like *Stretch* and *Tone* it belongs to the view and is not saved in the project. The CLI option is `--neutral-shadows`.
- **Rule.** Linear color fades to its own luminance where the mean of the three channels is far below the picture's bright level (the 75th percentile of that mean, normally the sky). Below 15% of the level a pixel is gray, from 45% on it keeps its exact value, with a smooth step between.
- **Why the mean.** Luminance counts red with 21% only, so trees in the light of a fire passed for dark. The brightest channel keeps more of their red but leaves colored noise in the dark ground.
- **Where.** After blending and before the black and white levels, with one level for the whole panorama, so it adds no seam. The levels are measured without it, so the switch does not change the exposure. Linear FITS pixels and scientific exports are untouched.
- **Limits.** The dimmest lit branches lose part of their red. At full scale, noise lifts single dark pixels over the limit, so an export keeps slightly more color there than the reduced preview shows.

## Not in this change

- Manual or automatic color per panel. The measurement can later show whether panels of mixed cameras need it.
- Saturation, curves, and separate color for sky and ground.
- A neutral-point picker, or a forced neutral sky background.
- Automatic matching of star color between panels.
- A fallback for projects without a catalog alignment.

## Acceptance

1. With *Auto color* off and at 0 / 0 the exports and preview pictures are bit-identical to the present ones.
2. For several slider positions, midtones and both tone modes, the CPU preview, the CPU export and `TonedPicture` agree within one 8-bit code. The GPU viewer stays within the tolerance of its present tests.
3. Black and white stay neutral at every slider position, and the curve rises everywhere. Samples below 0 and above 2.5 in *Preserve Tone* give 0 and full scale in every path.
4. A slider change, its undo and its redo start no render job and keep the tonal and ground solutions. *Export Photo* directly after a change writes the new color, and 1:1 tiles show it.
5. Save, reopen, undo and redo keep the values. Projects of versions 4 to 22 open with neutral color, and a neutral project is written as before.
6. The linear FITS cube and the scientific exports do not change with the color.
7. *Auto color* on `panaroma1` agrees with the undemosaiced sensor values of the same stars within 0.15 stop. After red and blue are multiplied by known factors, the result changes by the same factors within 0.02 stop.
8. On both real sets the step adds at most 5 s to the first preview and nothing measurable to the next. The preview and the export use the same gains.
9. Without a catalog alignment, with too few stars or with mono panels, the picture stays bit-identical and the reason is shown.
10. On `panaroma1` in *Sky + Ground*, the owner checks by eye that the range is useful and that no seam appears.

## Order of work

1. `star_color.py`, the pipeline step, and the gains in the CPU tone path and the export, with tests on the real sets.
2. `PhotoColor`, the channel curve and the remaining CPU paths, with numerical tests.
3. Project fields, manifest version 23, CLI and headers.
4. Switch, sliders, shaders, live drag, undo and export review.
5. Check on `panaroma1` and `pano16-denoise`, the user documentation, an ADR and the records.
