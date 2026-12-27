# ADR-0054 One color setting for the whole panorama, after blending

- **Date** 2026-12-27
- **Status** Implemented and merged. Requested by the owner. On by default since 2026-12-27 at the owner's word: *Auto color* in new projects, *Neutral shadows* in the window.

## Context

A photo panorama had no color control. Modified cameras and TIFF panels start with a strong cast: against star colors `panaroma1` is 1.74 stops and `pano16-denoise` 0.77 stops too red. The owner ruled out manual color per panel and asked for an automatic calibration that is simple and light.

## Decision

- **After blending.** Color is the same for every pixel of the finished linear picture, so it cannot add a seam. Tonal and ground solutions, linear FITS cubes and scientific exports never see it.
- **Order.** Auto color gains, neutral shadows, black and white levels, color curve with the stretch, sRGB.
- **Auto color.** The bundled Gaia catalog gives the color of the stars and the alignment gives their pixels. Only stars of magnitude 6.5 to 7.5 count, because denoised pictures change the color of brighter ones. The light is read on the reduced level that the tonal solve holds, added up, and compared at the color of a star like the Sun. The result is three gains, the smallest is 1. It is kept in the step store. When it cannot be measured the picture keeps its color and the reason is shown.
- **Temperature and tint.** Each channel gets the curve `g x / (1 + (g - 1) x)`. It keeps black and white and has the form of the stretch, so both are one curve with its own midtones per channel. This is a control for the look, not a white balance.
- **Who applies the gains.** A preview frame is multiplied once, so its levels are measured on calibrated samples. The scene shader and the export start from raw light and multiply themselves.
- **Preview comparison.** `PreviewSelection` leaves out only `photo_color`. A slider therefore starts no job, and an export must take the color from the current project, never from the project of the preview.
- **Project.** Manifest version 23, written only when a color setting is used. New projects use *Auto color* (`NEW_PROJECT_PHOTO`), so older versions cannot open them. A manifest that does not mention it means off, so older projects keep their picture.
- **Defaults.** *Auto color* and *Neutral shadows* together gave the best picture on both real sets. *Temperature* and *Tint* are a matter of taste and start at 0. The CLI follows the window, so both write the same file from one project; `--no-neutral-shadows` turns it off.

## Alternatives

- Average starlight without a catalog missed the result by 0.2 to 0.3 stop. A gray sky background removes the real color of the sky.
- Plain gains for the sliders are too coarse, because the black level is close to the sky.
- Star color gains per panel were planned and rejected: the panels of both real sets have the same color, and the gains made stars outside the overlaps differ more. [Measurements](../superpowers/specs/2026-12-27-star-color-matching-design.md#why-it-was-rejected)
- Color before blending would render the preview again for every change.

## Consequences

- *Auto color* needs an alignment on the star catalog, *Standard* brightness and at least 100 stars.
- *Preserve Tone* gets brighter with *Auto color*, because no gain is below 1.
- Long lenses, where the chosen stars may be saturated, are not measured yet.

The measurements and limits are in the [design](../superpowers/specs/2026-12-27-panorama-color-design.md).
