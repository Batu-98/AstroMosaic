# ADR-0034 - Reorient AstroMosaic toward fast nightscape mosaics

- **Date** 2026-11-29
- **Status** Accepted by the owner on 2026-11-28. Applies from stage R0 of the [reorientation plan](../core_base_update.md). Amended on 2026-11-29 (decisions 8 and 9).
- **Supersedes** The science-first scope of architecture plan revision 3.12 and [ADR-0033](0033-wide-field-panel-wcs-and-sky-warp.md).

## Context

Revision 3.12 optimized for calibrated monochrome FITS, conservative relative photometry and independently qualified per-panel WCS. Its gates blocked visual merges: Test1 Panel 2 fails blind search, so the two-panel merge cannot proceed ([Q-044](../../questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search)). Phase 8D spent most of its effort on archive flat and PSF research unrelated to nightscapes.

The R0 baseline on the current build confirms the gap. The owner's 23-panel `panaroma1` NEF set solves 10 panels. Five more solve but fail the held-out per-panel check at 2.9–3.5 px P95. The 10-panel export needs non-default settings and takes 492 s. Test1 and the public 20 mm and 35 mm controls cannot merge. [Baseline entry](../../progression.md)

## Decision

1. The primary product is a **wide-angle nightscape and wide-field mosaic tool** with PTGui-level visual quality and speed. Astronomy features exist to place, merge and blend sky panels better than a general stitcher.
2. **Scientific mode moves to the background.** Linear FITS, XISF, ZEA, per-band output and the photometric paths stay readable and covered by regression tests. They receive no new research work and do not define acceptance of new stages.
3. **Sky geometry is a camera model.** A lens group shares the intrinsics. Each panel has one rotation to ICRS. Panels are placed by star links between panels plus catalog anchoring of every panel that can be anchored, then refined by a global bundle adjustment. No stage depends on a single solved panel. Per-panel TAN-SIP becomes a derived export representation.
4. **Visual quality is the default.** Multiband blending, seam selection, vignetting and gradient matching are the default visual path. The normalized weighted linear blend remains the scientific reference.
5. **Speed is a requirement.** A decode cache, warp maps, OpenCV sampling and a parallel tile renderer replace per-pixel `SkyCoord` and small single-threaded tiles.
6. **Validation uses a fixed regression set** and automatic metrics with owner visual review. Frozen audit splits, chance controls and new archive searches are dropped for the new stages. Real observations remain required for acceptance.
7. Camera RAW import (NEF first, through `rawpy`) moves into R1.
8. *Withdrawn later on 2026-11-29, see decision 9.* ~~Owner rule (2026-11-29): no panel is placed without a catalog solve.~~ A pose predicted from the panel graph was only a hint and never final placement; a panel that could not be verified against the catalog was reported as unplaced.
9. **Product first (owner, 2026-11-29).** The owner withdrew decision 8 and relaxed the gates that still forced scientific work:
   - **Placement.** The star-linked panel graph is the placement backbone. A panel joined to the placed network by a verified star link is placed (*linked*) without its own catalog match. A connected component without any anchor is still merged and exported in a relative frame (*unanchored*), without a sky WCS.
   - **Anchors.** An anchor solve must show the panel is at the right sky position: enough catalog matches well above chance, a scale consistent with the lens group, and agreement with the graph. Wide panels are solved on a central crop of about 20°. The ADR-0017 RMS, held-out and edge-support gates no longer apply to anchors; they remain for the legacy per-panel solve.
   - **Catalog role.** Catalog matches fix the absolute orientation, calibrate the lens and detect gross errors, with low weight against inter-panel matches. Refraction, proper motion and aberration are not modelled in R3; matches below 15° altitude are left out when time and location are known.
   - **Targets.** The overlap, catalog and seam targets are relaxed. The independent plate solve of a rendered crop is dropped from R3.
   - **Renderer and sequence.** R3 moves aligned projects from Astropy WCS to camera-model warp maps. R4a starts after R3. Visual exports may switch to `cv2.remap` if they miss the export target.

The principles kept, changed and dropped are listed in [Section 2.4](../core_base_update.md#24-principles-kept-changed-and-dropped). Original files stay immutable, validity masks stay separate from intensity, display stretch stays separate from processing, and preview and export share one geometry.

## Consequences

- Architecture plan revision 4.0 records the new scope and milestones. Revision 3.12 text that conflicts with this decision is historical.
- Phases 8D, 8E and 8F are frozen with their evidence in place. Phase 11 and ADR-0033 are superseded by stages R2–R4.
- Q-016, Q-035 and Q-044 are re-scoped to R1–R3. Q-009 (camera RAW) is active for R1.
- New decisions follow in their stages: ADR-0035 camera-model geometry and multi-anchor placement, ADR-0036 decode cache and parallel renderer, ADR-0037 visual blending and brightness.
- Existing projects keep opening and rendering through a legacy per-panel WCS adapter until they are realigned.
