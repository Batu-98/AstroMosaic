# Phase 11 — Wide-angle sky solving and mosaic merge

**Status** Superseded on 2026-11-29 by stages R2–R4 of the [reorientation plan](core_base_update.md) and [ADR-0034](adr/0034-nightscape-product-reorientation.md). Not pursued. The Test1 evidence below remains a control. [Architecture milestone](../astro_mosaic_python_first_architecture_en.md#109-phase-11-delivery-stages) · [Geometry decision](adr/0033-wide-field-panel-wcs-and-sky-warp.md)

## Goal

Open Test1 with its two original masked RGB TIFF panels, qualify a continuous WCS for each panel, and merge both into a single sky mosaic with a measurable, aligned overlap. The same persisted geometry drives the desktop preview and full-resolution export. Deliver a local, bounded workflow for wide-angle sky captures that can recover when a whole-frame search or fit fails.

The phase covers the sky layer of mixed images. Terrain registration and the final composition follow their independent pipelines. Test1 is the first delivery gate. A second real wide-field control tests recovery beyond this camera and processing combination. [Mixed-layer design](adr/0015-independent-layer-rendering.md) · [Wide-field observation controls](phase-8d.md#nightscape-validation-of-elongated-star-centers)

## Reference case and working hypotheses

Use the local `tests/test1.astromosaic` project with `tests/s50_p1.tif` and `tests/s50_p2.tif`. Both are 4040 × 6064 RGB TIFFs with saved sky masks. The catalog pitch from the Nikon Z 6II and the recorded 50 mm focal length give an initial scale of approximately 24.50 arcsec/pixel. Treat the scale as an optical search hint for these processed rasters. Keep the files local and retain their checksums. [Optical baseline](phase-3d.md#test1-optical-hint-trial)

| Existing Test1 control | Evidence to preserve |
| --- | --- |
| Full Panel 1 | ASTAP produced a TAN seed with 185 unique matches and held-out P95 of 1.684 source pixels. The ten outer held-out stars occupied two sectors. |
| Disjoint 3 × 3 search on Panel 1 | The center tile reached SIP-3 with 406 matches and held-out P95 of 0.300 px overall and 0.297 px at its own edges. The upper row retained valid sky and failed to establish verified solutions. |
| Regional refits from the Panel 1 seed | Center, middle-right and bottom-center passed their local edge checks. The remaining six regions failed association or held-out accuracy. |
| Full Panel 2 | ASTAP did not produce a candidate with the scale hint. The blind searches reached their configured limits. |

Preserve the reports and distinguish search localization, catalog association, model error and missing evidence. Test whether residual vectors vary coherently by source position and whether SIP improves out-of-fit accuracy. Evaluate image-side star shape, crowding, mask-edge coverage, scale and pointing as competing explanations. Processed stacks can carry geometry from alignment or resampling. A fitted panel distortion describes the saved raster and may include those effects. [Baseline replay](phase-3d.md#test1-panel-1-nine-tile-solve) · [Phase 3.6 distortion diagnostics](phase-36.md#61-full-field-skew-and-distortion-diagnostics)

## Geometry and persistence

| Item | Authoritative data and ownership |
| --- | --- |
| **Panel WCS** | One source-bound transform from original panel pixels to celestial coordinates. Save the accepted TAN or TAN-SIP header in the existing WCS sidecar with the source identity, dimensions, effective sky mask identity and calibration status. Treat the nominal camera catalog scale and the parent TAN as initial evidence. |
| **Panel distortion** | The nonlinear part of that panel transform. TAN-SIP stores it as coefficients in the same authoritative WCS, including the reference pixel and the applicable source frame. Store any adopted optical calibration with its identity and sampled domain. Apply each correction once. |
| **Sky mosaic warp** | The composition used by the renderer to map a sample on the selected output grid through world coordinates into the original panel. Persist the output projection, scale, rotation, crop, and any accepted overlap correction needed to reconstruct it. A sampled displacement map may be cached or displayed as a diagnostic. |
| **Fit evidence and coverage** | Keep a compact model, support and error summary with the WCS. A bounded associated report can retain catalog and algorithm versions, accepted/rejected matches, window bounds, holdout roles, fit metrics and the validated sky footprint. Keep source sky validity and measured geometry support distinct. |

The first implementation uses bounded low-order TAN/SIP and the existing full WCS path. The renderer evaluates the output-to-source transform with float64 geometry and samples original float32 image data once. The footprint path must remain conservative for distorted sources. [SIP convention](https://fits.gsfc.nasa.gov/registry/sip/) · [Astropy full inverse WCS](https://docs.astropy.org/en/stable/api/astropy.wcs.WCS.html) · [Shared preview and export grid](adr/0013-shared-preview-grid.md) · [Conservative bounds](adr/0018-conservative-panel-footprints.md)

Retain old project and sidecar readers. Reuse the current sidecar and its byte limit when it can express the accepted geometry. Version a separate evidence report if the evidence exceeds that contract. A required geometry or coverage field needs an explicit reader compatibility decision so older software cannot silently render an incomplete transform. Keep writes atomic, separate candidate and accepted states, and key derived results by source, mask, calibration, and fit configuration. Include the output grid in warp cache identity. Reopen saved geometry offline. Changing the output projection or crop rebuilds the warp while retaining the source WCS. A source or effective sky-selection change invalidates the applicable fit evidence and dependent caches. [Source-bound solve policy](adr/0017-astap-first-validated-solving.md) · [Source coordinate frame](adr/0026-configurable-color-photometry-and-optics.md)

## Delivery and acceptance

### 11A — Freeze Test1 and the controls

- Record the source hashes, saved mask identities, catalog versions, current application/build, input dimensions, optical hints, solver limits, and reproducible commands. Preserve the full-frame and disjoint cases above as comparison controls.
- Define the intended Test1 sky footprint and observed overlap before fitting. Record each panel's common and exclusive sky support. Freeze measurable support and retention criteria for the intended footprint and name any foreground exclusions. A smaller cropped demonstration has its own extent and evidence.
- Choose a real second wide-angle observation and a previously passing narrow-field FITS control. Keep a sparse or disconnected real case for confident-failure checks. Use actual observations for recovery, merge acceptance and performance claims. Analytic coordinate fixtures can supplement kernel and schema checks.
- Freeze spatial training, model-selection and final audit regions and catalog identity rules. Assign any star seen in both panels to the same split. Freeze metrics and resource limits before opening the final audit.

**Gate** Reproduce the existing Test1 outcomes within explicit bounds. Establish a repeatable fixture manifest, footprint, test split and controls without altering the original files. Unavailable coverage is a recorded issue.

### 11B — Recover regional matches with overlap

- Preserve the current local ASTAP/Gaia whole-frame route. Add bounded regional recovery for wide fields after a failed localization or validation. Seed from a plausible whole-panel candidate or from a successfully localized region. Process the center and supported neighbors before expansion to the remaining windows. Record the fallback order, actual catalog choice, deadlines and rejected regions.
- Begin with a deterministic 3 × 3 grid of source-resolution **overlapping solve windows**, targeting approximately **25% overlap** as a frozen first comparison. Keep the tested disjoint grid and match across the same source coordinates. Allow only a predeclared, bounded retry plan if the initial windows lack enough support. Measure each window's valid sky fraction and stellar distribution.
- Use local WCS and masks to locate catalog stars and verify associations. Transform crop centroids back to original zero-based source pixel-center coordinates. Preserve parity and the crop origin when writing an evidence report. Carry catalog identity and epoch, flux/centroid quality, positional uncertainty, source position and originating window.
- Collapse repeated observations of the same source/catalog star across windows to one panel correspondence. Prefer native measurements with clean support and stable rank. Reject conflicting associations and chance-control failures. Partition by sky identity and spatial region so two windows cannot put the same star in training and audit.

**Gate** Demonstrate added reliable coverage outside the original passing windows in Panel 1, including the previously unsupported upper sky where the intended footprint requires it. Show coverage per region, unique counts, chance controls and time used. Distinguish unsupported regions, exhausted budgets and true model failures. Record the source/mask checksums and prove the window-to-source mapping numerically.

### 11C — Fit one continuous WCS per panel

- Fit the pooled correspondences in original source coordinates. Use robust weights and outlier handling. Compare TAN, SIP-2 and SIP-3 under the existing Phase 3.6 requirements. Use training data for robust fit and selection data for model promotion. A provisional reference may seed association. Keep the final audit out of application-controlled association tuning, fitting and model selection. Record what is known about membership in native solver fits.
- Evaluate local displacement from a declared TAN reference, and report measured residuals and support separately. Check parity, invertibility, Jacobian behavior and whole-footprint round trips against the existing tolerances. Decline unsupported extrapolation when qualifying the intended merge footprint.
- Recover Panel 2 using its own verified regional matches. If it needs a seed, use shared sky stars in the overlap with Panel 1 to estimate its pointing and orientation. Require independent catalog and held-out support for Panel 2 in its own source coordinates.
- If a repeatable residual remains, compare a constrained optical profile or regularized fit on selection data. Specify its coordinate frame, profile identity, applicability and composition in advance. A shared profile requires independent evidence from the matching camera/lens workflow. Higher-order fits, unconstrained displacement meshes and disconnected-panel placement need a separate measured decision.

**Gate** Qualify one WCS for each of the two original Test1 panels over the intended sky footprint. Retain the existing unique-match, RMS, chance-match and model-promotion checks. On the independent final audit, require **P95 ≤ 1.0 source pixel overall** and **P95 ≤ 1.5 source pixels on supported edges**, with at least **10 held-out outer stars in three outer sectors** per qualified panel. Report unsupported regions and reject any unsafe or noninvertible transform. Reopen both accepted sidecars and verify the same mapping against independent WCS checks. [Frozen solve checks](phase-36.md#6-sip-and-field-edge-accuracy)

### 11D — Qualify the overlap and merge the sky

- Match shared stars across the two accepted WCS solutions. Reserve sky identities and spatial blocks for overlap audit before selecting a fit. Measure both directions in the corresponding native panel pixels. Keep absolute catalog residuals separate from between-panel residuals.
- Compare a WCS-only merge with an overlap refinement if held-out geometry calls for it. Evaluate the existing global small-shift path first. Qualify any wider affine or residual correction by independent tests of overlap improvement, catalog accuracy, continuity and full-field stability. Persist the basis and grid of an adopted refinement to recreate the effective warp later.
- Render both original panels through the same output grid and the composed, single-pass sampler. Verify valid sky from both panels, a real common overlap, their intended exclusive sky contributions, and coverage and seams at native detail. Check the preview and independently reopened full-resolution output. Keep data-type, mask, brightness, color and export-profile contracts from the existing renderer. Apply the scientific output requirements on an eligible linear control.

**Gate** Produce a reproducible two-panel Test1 sky mosaic over the intended frozen footprint, with measurable common coverage and contributions from each panel outside the overlap. The proposed Test1 relative geometry target is **held-out overlap P95 ≤ 0.5 native pixel in each direction**, subject to the support and spatial block floor frozen in 11A. If the evidence or footprint fails the gate, retain the case as open and report any separately qualified crop at its measured extent. [Weighted render and export](phase-3c.md) · [Independent overlap validation pattern](phase-8d.md)

### 11E — Persist, explain and verify the Windows workflow

- Expose the chosen solve path, accepted/rejected windows, residual/support map and panel WCS quality in the existing Plate Solve Details workflow. Keep any additional controls minimal and use a shared processing path for desktop and headless replay. Report an unsupported or disconnected panel before export promises a combined result.
- Reopen projects with accepted sidecars and any applied overlap correction, change the output projection or crop, and check that the warp rebuilds correctly. Verify stale source, mask, profile, and grid identities. Add cancellation and atomic publication checks around regional workers, sidecar acceptance and merge export. Preserve prior accepted geometry when a retry fails.
- Use the present working-byte and cancellation contracts. Freeze a separate regional recovery budget in 11A, including a window count, per-panel deadline, total working bytes and worker limit. Measure cold and warm runs, failed and canceled jobs, and peak working set on the named host. Keep the CPU path and avoid full-frame displacement buffers per panel.
- Replay Test1, the second real wide-angle control, the existing narrow-field controls and the negative case with the Qt-free CLI and desktop. Verify the copied Windows 11 x64 package, the saved project and WCS receipts, and preview/export coverage parity. Record hardware, catalog versions, dimensions, timings and the versioned build. Keep the existing clean-machine and redistribution gates for a public binary release.

**Gate** Deliver a verified local Windows workflow with parity between source and packaged runs, clear failure diagnostics, bounded resource use and crash-safe file handling. Close Phase 11 after the Test1 two-panel merge, geometry audits, regression matrix and packaging checks pass. [Local Windows packaging requirements](windows-release.md) · [Project tracking](../questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search)

## Project impact

| Existing area | Phase 11 integration |
| --- | --- |
| Plate solving and diagnostics | Extend the local adapter chain with regional recovery in the headless astrometry layer. Reuse catalog association, star measurement and the distortion validator. Display bounded evidence in Plate Solve Details and expose it through the shared report. |
| Project state and history | Candidate work stays isolated until acceptance. A replacement or rotation of the output grid remains a reversible edit. Accepted WCS, required overlap corrections and their identity survive save, reopen and revalidation. |
| Renderer and projection | Share the same effective inverse geometry across preview, native detail, export and panel outlines. Use conservative candidate bounds and the full CPU mapping path where acceleration cannot represent the transform. |
| Masks, photometry and composition | Preserve source sky and foreground selection. Recompute overlap-dependent photometry and composition placement when their geometry inputs change. Keep the foreground stitch independent and retain separate evidence for color and brightness behavior. |
| Compatibility and releases | Retain narrow-field, already solved, FITS/TIFF and existing project workflows. Use the current dependency set for the initial experiment. Publish a new Windows build only after the implementation gates pass. |
