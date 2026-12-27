# ADR-0055 Smooth downsizing averages samples inside each output pixel

- **Date** 2026-12-27
- **Status** Implemented, off by default. Requested by the owner (Q-087).

## Context

An export reads four source pixels around one point for each output pixel. When the grid is coarser than the panels, the source pixels between those points are not read, and a small star changes its brightness by where it falls. On `pano16-denoise` the flux of stars spreads by 14% at half the size and by 35% at a quarter.

## Decision

- **Average.** A photo export may render N x N points in each output pixel and store their mean in linear light. A pixel is valid when one of its samples is valid. Layer codes are joined, and the ground weight is averaged.
- **One N for the export.** The samples lie at most 1.5 source pixels apart in the panel that the grid shrinks most (95th percentile), up to N = 16. Each sample reads two source pixels in a row, so none is left out. A choice for each tile would show at the tile borders. N is 1 when nothing shrinks, and the file is then the same as without the filter.
- **Averaged levels for strong reductions.** A panel is read from the 2, 4, 8 or 16 times reduced level of the decode cache when a pixel of that level stays below half an output pixel, or below a quarter for a panel with a mask. The level is chosen once for each panel. A masked level pixel is valid when one of its source pixels is, which moves the horizon outward; the finer limit keeps it in place.
- **Panels are matched on the full grid.** The brightness fit and the stellar refinement do not see the size, so a smaller picture has the same corrections.
- **Around the tile renderer.** The filter wraps the renderer of a tile (`pipeline/downsizing.py`). Sky, *Sky + Ground*, the export processes and the memory limits work as before. Tiles are smaller by N.
- **The tone stays.** Photo levels are measured without the filter, so it does not change the tone.
- **CPU only.** The GPU export draws one sample per pixel, so the CPU draws an export with N above 1.
- **Size.** The size of the photo is applied after Auto Frame has fitted the grid. It changes the scale, crop and shift together and is not saved in the project.
- **Scientific exports** keep the float64 reference without a filter.

## Alternatives

- **Only the reduced levels of the decode cache,** as in the preview. They start at a factor of 2, so they do nothing for most grids, and each tile picks its own level.
- **Samples one source pixel apart.** The stars spread by 1.4% instead of 2.3% at half the size, with more than twice the samples.
- **No reduced levels at all.** `panaroma1` at 25% took 168 s instead of 21 s.
- **Bicubic or Lanczos-4.** They change the sharpness and still skip source pixels.

## Consequences

- Stars of `pano16-denoise` spread by 2.3% at half the size and by 3.0% at a quarter, where their peak is 4% lower.
- The export takes longer: 25 s instead of 8 s to draw a *Sky + Ground* picture of `pano16-denoise` at half of 240 arcsec/px. All of `panaroma1` at 25% took about as long as without the filter (21 s against 26 s, the latter beside other work).
- Without a decode cache the filter reads native pixels only and is slower.
