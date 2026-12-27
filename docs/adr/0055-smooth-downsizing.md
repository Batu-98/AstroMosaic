# ADR-0055 Smooth downsizing averages samples inside each output pixel

- **Date** 2026-12-27
- **Status** Implemented, off by default. Requested by the owner (Q-087).

## Context

An export reads four source pixels around one point for each output pixel. When the grid is coarser than the panels, the source pixels between those points are not read, and a small star changes its brightness by where it falls. On `pano16-denoise` the flux of stars spreads by 14% at half the size and by 37% at a quarter.

## Decision

- **Average.** A photo export may render N x N points in each output pixel and store their mean in linear light. A pixel is valid when one of its samples is valid. Layer codes are joined, and the ground weight is averaged.
- **One N for the export.** N follows the source pixels per output pixel of the panel that the grid shrinks most (its 95th percentile), up to 16. A choice for each tile would show at the tile borders. N is 1 when nothing shrinks, and the file is then the same as without the filter.
- **Around the tile renderer.** The filter wraps the renderer of a tile (`pipeline/downsizing.py`). Sky, *Sky + Ground*, the export processes and the memory limits work as before. Tiles are smaller by N.
- **The tone stays.** Photo levels are measured without the filter, so it does not change the tone.
- **CPU only.** The GPU export draws one sample per pixel, so the CPU draws an export with N above 1.
- **Size.** The size of the photo is applied after Auto Frame has fitted the grid. It changes the scale, crop and shift together and is not saved in the project.
- **Scientific exports** keep the float64 reference without a filter.

## Alternatives

- **The reduced levels of the decode cache,** as in the preview. They start at a factor of 2, so they do nothing for most grids, and each tile picks its own level.
- **Bicubic or Lanczos-4.** They change the sharpness and still skip source pixels.

## Consequences

- The export takes longer, about in proportion to N squared: 8.4 s instead of 2.9 s for 31 megapixels at N = 2.
- With a strong reduction the filter costs about as much as an export of the full size.
