# AstroMosaic

## Sky photo workflow

**Live sky preview**

The sky preview for the current project and selected band, refreshed as eligible inputs change. Its completed overview supplies the effective grid for full-resolution detail and photo export.

**Photo preparation**

The working RGB color, exposure scaling, and brightness corrections shared by the sky preview, close-up detail, and photo export. Overlap corrections refer to the full resolved sky grid.

## Sky mosaic validation

**Sky preflight**

The check of a saved sky selection, its WCS and calibration, and the proposed scientific export format and estimated size. The result gives the selected panel count, cropped dimensions, and number of channels.

## Wide-angle sky geometry

**Panel WCS**
The continuous mapping between an original panel's pixel coordinates and celestial coordinates.

**Panel distortion**
The nonlinear part of the **Panel WCS**, measured in the original panel's coordinate frame.

**Solve window**
A bounded region of one original panel used to find and verify catalog star correspondences for its **Panel WCS**.

**Sky mosaic warp**
The mapping from an output-grid sample to the original panel coordinate that contributes to that sample, using the **Panel WCS** and any accepted overlap correction.

**Validated sky footprint**
The source sky region for which an accepted **Panel WCS** has measured astrometric support under the applicable validation policy.
