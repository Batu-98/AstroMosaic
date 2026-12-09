# ADR-0042 Manual control points recover rejected links

- **Date** 2026-12-09
- **Status** Accepted. Implements the [R6b design](../superpowers/specs/2026-12-09-r6b-control-points-design.md) for stage [R6b](../core_base_update.md#r6b--manual-control-points-and-lens-groups).

## Context

Align places panels only through automatic star links (sky) and SIFT links (ground). A panel with too few stars or too little ground texture in its overlap stays unlinked or *Ground unplaced*, and the user has no way to help the solver.

## Decision

- Control points are stored per panel pair and layer in the project (`MosaicProject.control_pairs`, manifest version 19) in source pixels. They are inputs to Align, not a separate placement: they seed a rotation, and the existing guided matching and bundle adjustment do the rest.
- An accepted automatic link always wins. Control points apply only to a pair whose automatic match was rejected or not tried.
- Sky points snap to detected stars, so a manual link uses the same star indices as an automatic one and the bundle adjuster needs no change. Ground points join the feature lists, because ground features are coarse and a clicked point is as precise as a feature.
- Manual links skip the chance-coincidence (sky) and coverage-spread (ground) gates, but every manual pair must agree with the fitted rotation, so a wrong click is rejected instead of distorting the mosaic.
- Lens groups are a per-panel name that overrides the automatic grouping only for named panels.

## Consequences

- Recovery needs a new Align run; the stored solutions do not change when points change.
- Manifest version 19 cannot be read by earlier builds.
- The Align report and CLI JSON mark manual links, so a reviewer can see which links the user asserted.
