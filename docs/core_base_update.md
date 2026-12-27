# Core Base Update: Nightscape Mosaic Reorientation Plan

- **Date:** 2026-11-28
- **Status:** Active plan. The owner approved the direction and the product decisions in [Section 2.3](#23-owner-decisions-recorded-2026-11-28). Decision 5 (2026-11-29) puts a working product ahead of the remaining scientific gates. R0 recorded them in [ADR-0034](adr/0034-nightscape-product-reorientation.md) and architecture plan [revision 4.0](../astro_mosaic_python_first_architecture_en.md). The regression set is in the [regression manifest](regression-set.md).
- **Supersedes:** The earlier version of this file, which covered only render performance. Those findings are retained and extended in [Appendix A](#appendix-a--render-performance-findings).
- **Acceptance projects:** `tests/test1.astromosaic` (two masked 4040 × 6064 RGB TIFF nightscape panels, Nikon Z 6II, 50 mm) and the owner's 23-panel `panaroma1` NEF set ([Section 10](#10-validation-approach)). Since 2026-12-04 the owner's denoised five-panel Sony set `pano16-denoise` is the master test set, with `pano16` as its raw source and `panaroma1` as the reserve ([regression set](regression-set.md)).

## 1. Why this update is needed

### 1.1 Intended product

AstroMosaic is a **nightscape and wide-field mosaic tool with PTGui-level quality and speed**. The astronomy-specific features exist to make sky mosaics easier and better than in a general panorama stitcher:

1. Mask the sky in each panel automatically and let the user correct it.
2. Use stars and plate solving to place sky panels accurately, including wide-angle lens distortion, without manual control points.
3. Merge the sky panels with invisible seams and matched brightness and color.
4. Stitch the foreground separately and composite it with the sky, because the sky moves between exposures while the foreground stays fixed.
5. Preview interactively and export full resolution quickly.

Comparable references are PTGui (global optimization, lens model, seam and multiband blending), Astro Pixel Processor's mosaic workflow (star registration with distortion correction, local normalization, multiband blending) and Seti Astro Suite Pro's Mosaic Master (plate solve per panel, WCS reprojection, star-based refinement, feathering and joint gain/background matching). [Appendix B](#appendix-b--reference-product-techniques) summarizes what each contributes.

### 1.2 What the current plan optimizes instead

The [Python-first plan](../astro_mosaic_python_first_architecture_en.md) (revision 3.12) defines the first slice as calibrated monochrome FITS with conservative relative photometry and linear float32 FITS export. Its invariants and gates target scientific defensibility rather than visual quality, speed or ease of use. Consequences visible in the repository:

| Symptom | Evidence |
| --- | --- |
| Research-grade work unrelated to nightscape mosaics | Phase 8D evaluated HST/CFHT/GROND/SkyMapper flats and PSFs and checked HST APT observing feasibility. [Phase 8D](phase-8d.md) |
| Per-panel absolute qualification blocks merging | Every panel must pass an independent whole-field WCS with held-out audits. Test1 Panel 2 fails blind search, so the two-panel merge cannot proceed. [Q-044](../questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search) · [Phase 11](phase-11.md) |
| Wide-angle distortion modelled per panel | Each panel is fitted as an independent TAN-SIP. A shared physical lens is never used, so the panel edges have no constraint where overlap or stars are sparse. |
| Inter-panel registration limited to shifts | `astrometry/registration.py` fits anchored relative translations and gains after WCS placement. It cannot correct rotation, scale or distortion mismatch. |
| Slow preview and export | No cached decoded source or warp map; per-pixel `SkyCoord` round trips; 128 px single-threaded tiles. A 91.5 MP TIFF overview took 16.3–34.0 s. [Q-035](../questions_open_topics.md#q-035---desktop-panel-import-and-sky-preview-latency) · [Appendix A](#appendix-a--render-performance-findings) |
| Visual blending deferred | Only a normalized weighted linear blend exists. Multiband blending waits for a photometric quality gate. |
| Validation cost exceeds feature cost | Frozen training/selection/audit splits and chance controls are required even for visual workflows. |

The working parts remain valuable: ingestion of TIFF/FITS/XISF, sky masks and the mask editor, the ASTAP and Gaia solver chain, project persistence and history, the Qt-free CLI, terrain control points (Phase 7), layer composition (Phase 3E), the desktop workspace and Windows packaging.

## 2. Product goal, scope and success measures

### 2.1 Scenarios

| Priority | Scenario | Typical input |
| --- | --- | --- |
| **Primary** | Wide-angle nightscape mosaics: sky plus foreground, one or more rows, 14–135 mm lenses, including fisheye | 2–40 panels of 20–60 MP camera RAW (NEF, CR2/CR3, ARW and others), RGB TIFF (single exposures or sky stacks) or JPEG, optional separate foreground exposures |
| Secondary | Sky-only wide-field mosaics (tracked or untracked Milky Way panels) | Same as primary without foreground |
| Maintained only | Deep-sky FITS/XISF mosaics and scientific linear export | Existing workflows keep working under regression tests. No new features or research gates. |

### 2.2 Success measures

Initial targets are measured on the owner workstation (20 logical cores; record CPU, RAM, storage and GPU in R0). The owner confirmed them on 2026-11-29 after the R0 baseline. Later the same day the owner relaxed the alignment, placement, catalog and seam targets so that a working product comes first; tighter targets can return as later improvements ([decision 5](#23-owner-decisions-recorded-2026-11-28)).

| Area | Measure | Initial target |
| --- | --- | --- |
| Alignment quality | Overlap star residual after global optimization, output pixels | P50 ≤ 0.5 px, P95 ≤ 1.0 px |
| Correct placement | Panels at the right sky position | No panel placed at a wrong position (anchor consistency check, [Section 5.3](#53-multi-anchor-sky-placement)). When the catalog is available, every connected component is anchored by at least one verified catalog match. |
| Catalog residual | Catalog residual on catalog-matched panels above 15° altitude, source pixels | P95 ≤ 3 px. Reported per panel; a miss does not block placement or merging. |
| Seams | Visible seam at 100% and in the full-image view | No visible star doubling, edge or brightness step in owner review, which is decisive; seam brightness step ≤ 1% of local sky level |
| Robustness | Panels linked automatically | All panels in the regression sets, including Test1 Panel 2, linked and placed without manual control points |
| Speed: align | Detection, matching, solving and optimization, 2 × 24.5 MP (Test1) | ≤ 30 s warm, ≤ 60 s cold |
| Speed: align, large | 12 × 24 MP, two rows | ≤ 3 min |
| Speed: preview | Fit-to-window preview after alignment | ≤ 1.5 s warm, ≤ 6 s cold; pan/zoom detail ≤ 0.5 s |
| Speed: export | Full-resolution 16-bit TIFF, Test1 | ≤ 20 s; 12 × 24 MP ≤ 3 min |
| Resources | Peak memory during export | Within the configured budget (default: the smaller of 40% of RAM and 8 GiB) |
| Workflow | Clicks from "Add panels" to export with defaults | ≤ 5 with all automatic steps succeeding |

### 2.3 Owner decisions recorded 2026-11-28

1. The primary use case is **wide-angle nightscape** mosaics.
2. **Scientific mode moves fully to the background.** Existing linear FITS and photometric paths stay readable and covered by regression tests. They do not constrain the new design, receive no new research work and do not define acceptance of the new stages.
3. **Do not depend on a single solved panel.** A multi-panel project uses every panel that can be solved, derives hints for the others from the panel network, and attempts catalog matching on every panel once its pose is approximately known ([Section 5.3](#53-multi-anchor-sky-placement)).
4. Seti Astro Suite Pro (`C:\Software\setiastrosuitepro-main`) is an architectural reference. Its code is GPL; AstroMosaic is GPL-3.0 ([ADR-0009](adr/0009-gpl-v3-application-license.md)). Any copied code is an explicit, recorded decision with attribution. The default is independent implementation.
5. **Product first (2026-11-29).** The owner withdrew the earlier same-day rule that no panel is placed without a catalog solve, and accepted these changes:
   - A panel joined to the placed network by a verified star link is placed, with the status *linked*, even without its own catalog match.
   - An anchor solve only has to prove the panel is at the right sky position. It no longer has to pass the precision gates of [ADR-0017](adr/0017-astap-first-validated-solving.md). Wide-angle panels are solved on a central crop.
   - Catalog matches serve the absolute orientation, the lens calibration and gross-error detection. Inter-panel star matches dominate the fit. Refraction, proper motion and aberration are not modelled in R3.
   - A network with no anchor is still merged and exported in a relative frame, labelled *unanchored*, without a sky WCS.
   - Targets in [Section 2.2](#22-success-measures) are relaxed where they forced scientific work. Visual exports may use `cv2.remap` if the export target is missed.
   - The renderer moves off Astropy WCS to the camera model in R3, and the GPU viewer (R4a) starts after R3.

### 2.4 Principles kept, changed and dropped

| Principle | Decision |
| --- | --- |
| Original files are never modified | **Keep** |
| Float32 pixels, explicit validity masks separate from intensity, no clipping during processing | **Keep.** They are cheap and prevent black borders, halos and false seams. |
| Display stretch separate from processing | **Keep** |
| Preview and export share one geometry | **Keep.** They share the same camera model, output projection and warp maps. |
| Single-pass sampling of the original data | **Keep** |
| Bounded memory, cancellation, CPU fallback, Windows 11 x64 | **Keep**, with larger default budgets and parallel workers |
| Each panel needs an independently qualified whole-field WCS | **Drop.** Panels are qualified jointly by the global optimization and catalog anchoring. |
| Plate-solve acceptance gates (15 matches, RMS ceiling, held-out and edge-support validation of a whole-field TAN-SIP) | **Change** for anchors (2026-11-29): a correctness check on a central crop. The full ADR-0017 gates stay for the legacy per-panel solve command. |
| Every placed panel needs its own catalog solve | **Drop** (2026-11-29). A verified star link to the placed network is enough. |
| Absolute catalog accuracy on every panel, including near the horizon | **Drop** (2026-11-29). Catalog residuals are a diagnostic; visible overlap quality decides. |
| Per-panel TAN-SIP as the authoritative sky geometry | **Change** to a shared lens model plus per-panel rotation. TAN-SIP becomes an exported, derived representation. |
| Photometric correctness before visual blending | **Change.** Visual quality is the default goal. Linear science export keeps the reference weighted blend. |
| Frozen audit splits, chance controls and held-out reserves as phase gates | **Drop** for the new stages. Use the regression set and the metrics in [Section 10](#10-validation-approach). |
| Real observations for acceptance | **Keep**, with a small fixed regression set instead of new archive searches |

## 3. Target pipeline

```text
Add panels ──► Decode cache ──► Sky / foreground masks (auto + editable)
                    │
                    ├── SKY LAYER
                    │     Star detection on sky mask
                    │     Pairwise asterism matching + RANSAC ──► panel graph
                    │     Parallel plate solve of every panel (central crop, blind or hinted)
                    │     Initial poses (solves + graph propagation)
                    │     Hinted re-solve of unsolved panels
                    │     Catalog projection + matching in every panel
                    │     Global bundle adjustment (shared lens, per-panel rotation)
                    │     Brightness, color, vignetting and gradient fit on sky overlaps
                    │     Seam selection + multiband blend ──► sky layer
                    │
                    ├── FOREGROUND LAYER (existing Phase 7 control points)
                    │     Terrain matching + optimization ──► foreground layer
                    │
                    └── COMPOSITION (existing Phase 3E)
                          Horizon seam, placement, crop ──► preview / export
```

The sky layer is solved only from stars in the celestial frame. The foreground layer is solved only from terrain features in the camera frame. Panels shot minutes apart have stars that moved relative to the ground (15″ per second of time), so a single joint solve of stars and ground produces either sky ghosting or foreground ghosting. Keeping them separate is AstroMosaic's main advantage over a general stitcher.

## 4. Data handling and caches

- **Camera RAW import.** Decode RAW files with `rawpy` (LibRaw) into linear camera RGB: the camera's daylight white balance by default, no gamma, no auto-brightening, AHD demosaicing. Clipped highlights stay valid and are reported separately, because invalid pixels would cut holes into bright stars ([ADR-0045](adr/0045-camera-raw-import.md)). Keep values below the black level instead of clipping them at zero, which tints dark corners ([Q-075](../questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern)). Keep the exposure data and focal length as panel metadata for hints and exposure matching. Capture time, lens name and GPS position are not read until a step needs them; GPS position is private and never goes to logs or reports. The original file is never modified.
- **Decode once.** On import, decode each source into a float32 linear working cache (RAW development, sRGB or ICC decoding, TIFF strips, channel order) stored as an `.npy` memory map in the project cache. All later steps read that cache. This removes the repeated sRGB decoding and TIFF window reads that dominated the measured 16–34 s previews. *R1 implementation:* the cache is per user (`%LOCALAPPDATA%\AstroMosaic\cache\decode`, or `ASTROMOSAIC_DECODE_CACHE`; `off` disables it) rather than per project, because entries are keyed by source path and fingerprint and project files may sit in version-controlled folders. It is trimmed least recently used to a 20 GiB default (`ASTROMOSAIC_DECODE_CACHE_GIB`). Photo (sRGB and ICC) panels use it for preview and photo export; linear FITS and XISF panels still read directly.
- **Pyramid.** Build 2×, 4×, 8× and 16× reduced levels with area averaging for preview, detection seeding and low-frequency blending bands.
- **Identity.** Key each cache by source fingerprint and decoding settings. Caches stay rebuildable and outside version control. Report and bound their disk use (project setting; default 3× the decoded source size).
- **Masks.** Store the sky mask in source coordinates (existing contract) and generate pyramid levels for it.
- **Colour.** Processing works in linear RGB. The display transform and the sRGB/ICC export transform remain separate (existing ADR-0028/0029 contracts).

## 5. Sky geometry: camera model and multi-anchor placement

### 5.1 Camera model

Each sky panel *i* has a rotation **R**ᵢ (three parameters, stored as a unit quaternion or rotation vector) from the camera frame to ICRS. A **lens group** shares the intrinsic parameters of panels taken with the same camera body, lens and focal length (from EXIF and the camera catalog, editable by the user):

| Parameter | Default treatment |
| --- | --- |
| Projection type | Rectilinear, or fisheye (equisolid, equidistant, stereographic) chosen from the lens metadata or by the user |
| Focal length in pixels *f* | Optimized; seeded from the focal length and pixel pitch (`camera_catalog.py`, `hints.py`) |
| Radial distortion k₁, k₂ (k₃ optional) | Optimized; k₃ only when supported by enough edge stars |
| Principal point offset (cx, cy) | Fixed at the image center initially; optimized only when the residual pattern shows a decentering signal. The R3 adjustment tries cx, cy and k2 with at least 400 matches and keeps them when the overlap P95 drops by at least 10%. `panaroma1` needed them (P50 2.4 → 0.34 px; [Q-048](../questions_open_topics.md#q-048---extended-lens-terms-fitted-from-few-links)) |
| Per-panel residual distortion | Off by default. A regularized low-order term per panel for sky stacks whose stacking software warped the frames. Enabled automatically only when it reduces held-back overlap residuals by a clear margin. |

Mapping a source pixel to the sky: undistort → unit ray in the camera frame → **R**ᵢ → RA/Dec. The inverse is closed form for the projection, with a short Newton iteration for distortion. Everything is vectorized NumPy in float64 and does not use `SkyCoord` per pixel.

**Atmospheric refraction.** Near the horizon, refraction lifts stars by up to about 35′ (about 60 px at 34″/px), and the effect differs between panels at different altitudes. A rotation plus a lens model cannot absorb this fully. R3 does not model refraction (decision 5). Instead it keeps refraction out of the fit. When the capture time and location are available (EXIF plus a project location field), catalog matches below 15° altitude are left out of the bundle adjustment. Otherwise the robust loss and the low catalog weight limit their pull. Inter-panel matches see nearly the same refraction in both panels, so they stay in the fit at every altitude. R3 reports the catalog residual by altitude. If owner review shows star doubling near the horizon, the per-panel residual term limited to the vertical axis is enabled; a refraction model is a later improvement.

### 5.2 Panel graph from stars

1. Detect stars in the sky mask of each panel with SEP on the decoded cache, with local background, a saturation flag, a shape measure and a flux estimate. Cap at about 2,000 stars per panel, distributed over a grid so that edges are represented.
2. For each candidate pair (overlap predicted by EXIF order, plate solves or, when there is no prior, every pair over the reduced level), match stars with similarity-invariant asterism hashing (triangles or quads). Estimate an initial transform with RANSAC on the projected rays, then refine it and keep the inliers. Use a matching radius that grows toward the image corners to allow for coma and distortion.
3. Build the graph: nodes are panels and edges are verified pair matches with inlier count, spread and residual. Report disconnected components.

### 5.3 Multi-anchor sky placement

A single solved panel is not enough for multi-panel projects: chains of pairwise links accumulate drift over many panels, and one wrong solve would corrupt the mosaic. Placement therefore uses every available absolute constraint. The star-linked panel graph is the placement backbone, and the catalog fixes its absolute orientation and calibrates the lens (decision 5 in [Section 2.3](#23-owner-decisions-recorded-2026-11-28)):

1. **Parallel solve attempt on every panel.** Run the existing ASTAP-first chain ([ADR-0017](adr/0017-astap-first-validated-solving.md)) on every sky panel within a shared deadline and worker limit. Use the sky mask, the focal-length scale hint and any EXIF/GPS/time pointing hint. When the panel's field is wider than about 20° on its long side, solve a central crop of about 20°, where a TAN model fits despite the lens distortion; the Test1 nine-tile control showed the center tile passing where the full panel failed ([Q-044](../questions_open_topics.md#q-044---test1-masked-panels-time-out-in-blind-search)). A candidate becomes an **anchor candidate**, not final geometry, when it passes a *correctness check*: enough unique catalog matches well above the expected chance count, and a fitted scale consistent with the lens group. The ADR-0017 RMS, held-out and edge-support gates do not apply to anchors; precision comes from the bundle adjustment.
2. **Consistency check of anchors.** Compare each anchor candidate with its graph neighbors: the relative rotation implied by two solves must agree with their pairwise star match. Reject solves that disagree with the network majority and record why. The R0 baseline had two such wrong solves on `panaroma1` (panels 6 and 7, [Q-047](../questions_open_topics.md#q-047---r2-link-acceptance-margin-and-agreement-with-plate-solves)).
3. **Initial poses.** Propagate rotations from the anchors along the strongest graph edges (maximum spanning tree weighted by inliers). If no panel in a connected component anchors, the component stays in a relative frame fixed to its most connected panel, is labelled *unanchored*, and is still merged and exported without a sky WCS.
4. **Hinted re-solve.** For each panel that failed in step 1 but now has a predicted pose, run a hinted solve using the predicted center, scale and rotation. A hinted solve is far faster and more robust than a blind one.
5. **Catalog matching on every panel.** Project Gaia (or the ASTAP catalog) stars through each panel's predicted camera model, match them within a tolerance that shrinks iteratively, and keep the verified matches. This step needs no blind solve. Matched panels gain catalog stars across their whole field, including edges without overlap, which constrains the lens. Use only catalog stars bright enough to be detected at the panel scale.
6. **Global bundle adjustment** ([Section 5.4](#54-global-bundle-adjustment)) uses the inter-panel star matches and the catalog matches together.
7. **Placement and recovery.** A panel is placed when it is anchored (steps 1, 4 or 5) or joined to a placed panel by a verified star link (status *linked*). A panel with neither is reported as *unplaced* and left out of the mosaic, with a suggested action: edit the mask, adjust the hints or add manual control points (R6).

### 5.4 Global bundle adjustment

- Unknowns: 3 × N rotation parameters plus the intrinsics of each lens group (and the optional terms above).
- Residuals:
  - inter-panel: for each matched star pair, the angular distance between the two observed rays, expressed in output pixels at the nominal scale;
  - catalog: for each catalog match, the distance between the observed ray and the catalog direction at the catalog epoch, with a weight well below the inter-panel terms. Proper motion, aberration and refraction are not modelled in R3; the robust loss and the 15° altitude cut (Section 5.1) keep them from distorting the overlap fit.
- Solver: `scipy.optimize.least_squares` with a sparse Jacobian pattern (`jac_sparsity`), a robust loss (`soft_l1` or `huber`) and iterative outlier rejection. The problem size is small: 40 panels × 3 + about 6 intrinsics.
- Gauge: when anchored, the catalog terms fix the absolute orientation. When unanchored, fix the rotation of the most connected panel.
- Diagnostics: residual P50/P95 per panel and per edge, a residual vector map, intrinsic parameter uncertainty, and links that are too weak or have collapsed.
- Typical runtime target: under 5 s for 12 panels.

### 5.5 Output projection and persistence

- **Projections.** Rectilinear (TAN) and ZEA exist. Add equirectangular, cylindrical, Mercator, stereographic and Panini/Vedutismo, which are standard for Milky Way arches. The output grid is defined by projection, center, rotation (roll), scale and crop; R4c adds a perspective shift and expresses center and roll as yaw, pitch and roll ([R4c](#r4c--perspective-and-composition-controls)). It is independent of the panel solutions. *R4b implementation (2026-12-02):* stereographic (STG), equirectangular (CAR), cylindrical equal-area (CEA) and Mercator (MER) grids are FITS WCS like TAN and ZEA. Zenithal grids roll the plane; cylindrical grids roll the sphere about the grid center by the same angle, so all grids agree near the center. A cylindrical grid stores the native pole as its reference point (`PV1_1 = 0`, `PV1_2 = 90`, `CRVAL` the native pole, `LONPOLE`), because a reference point at the center cannot describe a roll of 90° on the celestial equator. Points beyond the longitude seam or outside a projection's domain have no sky position. Manifest version 12 saves these grids. Auto Frame puts a cylindrical grid's native pole on the panels' pan axis, estimated from their detector axes, so the horizon is level and the seam falls in the thinnest coverage. Panini has no FITS equivalent: its plane maps in NumPy to the native longitude and latitude of the CAR grid with the same center and roll (the general Panini of Sharpless et al. 2010, whose eye distance from 0 to 4 also covers the vedutismo family; 1 is the classic Panini, saved as `panini_distance`), Auto Frame keeps it within 150° of longitude and 75° of latitude, and its exports carry no celestial WCS (`AMPROJ = 'PANINI'`).
- **Row order.** Output grids store rows top-down like photos: columns run west and rows south (`CDELT2 < 0`), so previews, TIFF and XISF are north-up as the camera saw the sky. FITS exports reverse the rows and the WCS keywords to the bottom-up FITS order. Manifest version 13 marks crops in this order; earlier crops are mirrored on load ([Q-052](../questions_open_topics.md#q-052---sky-grid-rows-are-shown-and-saved-top-down)).
- **Persisted alignment solution** (new manifest section, versioned): lens groups and intrinsics, per-panel rotations, anchor status (*solved*, *hinted*, *catalog-anchored*, *linked*, *unanchored*, *unplaced*), match and residual summaries, settings and solver/catalog versions. Large match lists go into a rebuildable cache.
- **Derived WCS.** For each panel of an anchored component, fit a TAN-SIP that approximates the camera model on its valid area and save it in the existing sidecar format for interoperability and for the existing exporters. For the mosaic, write the output-grid WCS where the projection has a FITS equivalent (TAN, ZEA, CAR, CEA, MER, STG).
- **Compatibility.** Projects with only per-panel WCS keep opening and rendering through a *legacy WCS geometry* adapter. Running Align converts them to the new solution. Phase 11's per-panel regional TAN-SIP fitting is superseded; its Test1 evidence remains as a control.

## 6. Rendering engine

The renderer keeps output-tile ownership and single-pass sampling and changes how coordinates and pixels are produced:

1. **Warp maps.** For each panel and output grid, evaluate the exact output → source mapping on a sparse node grid (every 16–32 output pixels), with float64 math and no `SkyCoord`. Interpolate it bicubically per tile into float32 maps relative to the tile origin. Check interpolation error at cell centers against exact evaluation and subdivide cells where it exceeds 0.02 px or where they touch the projection domain edge. Cache the node grid keyed by solution, panel and output grid. *R1 implementation:* [`geometry/warp.py`](../src/astromosaic/geometry/warp.py) uses 16 px Catmull-Rom cells and checks the center and two quarter points of each cell, because the cubic interpolation error vanishes at the center. Failed cells are evaluated exactly rather than subdivided. Nodes are anchored to the whole raster so different tilings agree. Interpolation multiplies the node grid by dense per-axis weight matrices (BLAS), which halved the map stage of a one-worker 4096² export (2.29 → 1.19 s). A cross-tile node cache is not added: after that change, exact WCS evaluation is about a third of the map stage, and tiles share only their border nodes, about 2% of the evaluated points at 1024 px tiles.
2. **Tight source windows.** Compute each tile's source window from its own map rather than a padded bounding box. This avoids the 1243 × 2093 source window measured for a single 128 × 128 tile.
3. **Resampling.** Sample all channels and the validity mask in one call with OpenCV `cv2.remap` on float32 data (bicubic or Lanczos-4 with an optional anti-ringing clamp near bright stars; bilinear for preview). OpenCV's Apache-2.0 license is compatible with GPL-3.0 distribution. Fallback: a Numba-parallel bilinear and bicubic kernel if OpenCV fails the R1 dtype, channel or packaging checks. *R1 implementation:* `resampling.sample_visual` samples photo (visual) panels for preview bilinearly with `cv2.remap` on one float32 stack of all channels plus the mask. OpenCV rounds sample positions to 1/32 source pixel (at most 1/64 px shift), so values differ from the float64 reference by the local gradient over that distance and coverage may grow by samples within 1/64 px of an invalid pixel. Windows or maps over OpenCV's 32767 px limit all scientific panels and, by owner choice (2026-11-29), all exports use the float64 `map_coordinates` reference. Bicubic and Lanczos-4 kernels are not yet enabled. *Owner decision 5 (2026-11-29):* if a visual (photo) export misses its time target, switch visual exports to `cv2.remap` first; the 1/64 px position rounding is invisible in a 16-bit TIFF. Scientific exports keep the float64 reference.
4. **Tiles and parallelism.** Use 512 × 512 default tiles (1024 for export when memory allows). Use a thread pool sized from the worker budget, because NumPy and OpenCV release the GIL. Process workers are used only if profiling shows GIL limits. Tiles go to the single writer in order through a bounded queue. *R1 implementation:* `_RasterPlan.tiles` submits tiles to a thread pool and yields them in submission order, with at most one queued or running tile per worker; each worker reserves within an equal share of the working budget. Exports use 1024 px tiles when that keeps the worker count; rasters with fewer tiles than workers use smaller tiles down to 128 px. Workers default to the usable CPUs up to 8 (`ASTROMOSAIC_RENDER_WORKERS` overrides), because mapping holds the GIL and a shared lock around astropy WCS calls, which gave wrong pixels without it; 14 workers were slower than 8. *Since 2026-12-27* the desktop can run exports from 24 megapixels in four processes on the performance cores when each gets at least three threads; the setting is off by default ([ADR-0053](adr/0053-export-in-processes.md)). Reads from file-backed sources are serialized per source; decode-cache memory maps are read concurrently. Exports are identical for any worker count; tile sizes change at most 1 LSB of a 16-bit photo export, and preview pixels within the OpenCV position rounding. `RenderProfile` reports the workers, tile size and per-stage time (map, read, sample, blend, write) on `MosaicResult` and `PreviewFrame`; it is not in the CLI JSON.
5. **Budgets.** Set the default working memory to the smaller of 40% of physical RAM and 8 GiB, with a user override and the existing explicit caps. Keep cancellation and cleanup. *R1 implementation:* `RenderSpec.tile_size` and `max_working_bytes` default to `None` (automatic), resolved through `core/resources.py`; `--tile-size` and `--memory-mib` remain explicit caps. Manifests keep the former defaults (128 px, 64 MiB) as the stored value for automatic, so every manifest version still opens; a project cannot save exactly those two values as explicit caps.
6. **Preview.** Choose the pyramid level matching the display scale. Render progressively (coarse full view first, then the visible detail). The interactive desktop view is the GPU mosaic viewer of [Section 6.1](#61-gpu-mosaic-viewer). It receives the same warp node grid as the CPU renderer, so GPU and CPU previews agree. Masks come from the pyramid as textures, so masked panels render on the GPU like any other panel. *R1 finding (2026-11-29):* the existing OpenGL 4.3 compute sampler ([ADR-0031](adr/0031-gpu-sky-preview-sampling.md)) moves only the four-neighbor weighted sum to the GPU. The CPU still maps, gathers, blends and tones every sample, and the shader adds an upload and a readback. On one 512 × 512 three-channel tile it took 43.7 ms, against 12.3 ms for `cv2.remap` and 33.9 ms for the float64 reference. It also forces previews onto one worker. Masked panels were never excluded from it: they read through the tile reader and then use the same shader. The native parity test also fails on the PA4 photo pair, because CPU photo previews now use `cv2.remap` position rounding. The owner retired it on 2026-11-29 ([ADR-0038](adr/0038-retire-gpu-preview-compute-sampler.md), [Q-046](../questions_open_topics.md#q-046---gpu-mosaic-viewer-scope-and-the-compute-sampler)). Until R4a lands, previews sample on the CPU workers, and OpenGL only displays the finished frame.
7. **Accumulation.** Use float32 accumulators for the visual path. The legacy scientific path keeps its float64 reference accumulation. *R1 implementation:* the weighted numerator is float32 for photo-panel previews; exports keep float64; per-pixel weights and their scale stay float64.

### 6.1 GPU mosaic viewer

**Goal.** Pan, zoom, crop and, from R4b, drag the projection center and roll at display frame rate, as in the PTGui panorama editor. The viewer must show the same geometry, coverage and corrections as the CPU renderer. PTGui 11 renders its editor and detail viewer with the stitching engine on the GPU, so the preview matches the stitch, and the GPU can be turned off in its settings ([PTGui 11 notes](https://ptgui.com/whatsnew/110000)). AstroMosaic follows the same model. Export stays on the CPU reference (owner decision, 2026-11-29), and the viewer is for display only.

**Principle.** Upload the source data once and let the GPU do the mapping, sampling, weighting and toning for each screen pixel. Pan and zoom change only uniforms. The CPU supplies geometry (node grids or camera parameters), corrections and pyramid pages; it does not touch per-pixel data on the display path.

1. **Panel residency.** Each panel's pyramid levels (Section 4) are uploaded from the decode cache as 2D textures: linear RGB in float32 plus a separate R8 validity texture. The validity texture combines source validity, the saved sky mask and the content selection, so masked panels need no special path. Levels wider than 4096 px are split into 2048 px pages. Per frame, each panel chooses the coarsest level whose source pixel spacing does not exceed the screen pixel spacing, the same rule the CPU preview uses. Only pages that intersect the visible footprint are made resident. The 16× level of every panel stays resident, so a full view draws at once; finer pages stream in and replace it, which gives progressive rendering. Residency is bounded by a VRAM budget: a share of the dedicated memory reported by `GL_NVX_gpu_memory_info` or `GL_ATI_meminfo` (90 % by default since 2026-12-14, set in Settings → GPU Acceleration; it was half, at most 4 GiB), or 1 GiB when neither extension exists. Pages are evicted least recently used. Uploads run through pixel buffer objects, at most about 8 ms of upload work per frame, or on a shared-context loader thread if measurement shows the GUI thread stalls. *Reference sizes:* a 24 MP RGB panel takes 275 MiB at level 0 in float32 (366 MiB if the driver pads RGB to RGBA), so 23 `panaroma1` panels do not fit at full resolution, while all 23 16× levels together take 26–35 MiB. The owner RTX 4070 reports 12 GiB, a 32768 px texture limit and 32 fragment texture units.
2. **Geometry from node grids.** For the camera-model geometry that R3 brings to the renderer, and for legacy per-panel WCS projects, the CPU computes the R1 warp node grid (Section 6, item 1) for each panel on the output raster at the displayed pyramid level and uploads it as an RG32F texture. A cell-state texture marks the cells the CPU check rejected. The fragment shader interpolates the nodes with the same Catmull-Rom weights. In rejected cells it reads exact coordinates that the CPU evaluated into a small per-panel override texture (these cells lie along domain edges and are few). Because the grid covers the output raster, panning and zooming within one level reuse it; zooming in past the level refines the grid for the visible window in a background job, as the detail preview does now. A change of output grid, solution or panel invalidates the panel's grid.
3. **Geometry from the camera model (R4b).** With the R3 camera model, the shader evaluates the analytic chain directly: output pixel → direction through the output projection inverse → panel rotation → lens projection and distortion → source pixel. Dragging the center or roll changes only a rotation uniform, so the view updates every frame without CPU work. Float32 math works relative to the view center and the panel principal point. A shader parity test renders source coordinates into an RG32F target, reads them back and compares them with the float64 CPU model; when the drag ends, the view switches back to verified node grids (item 2). Each projection type of [Section 5.5](#55-output-projection-and-persistence) gets one shader function mirroring the Python implementation; domain edges are tested in the shader as in the CPU code.
4. **Sampling and coverage.** Sampling uses four `texelFetch` reads with float32 weights, not hardware filtering, because hardware bilinear weights have only 8 fractional bits. A sample counts only with full support, as in `sample_visual`, so coverage matches the CPU path except along the one-pixel boundary band allowed in R1. Mono panels use one channel.
5. **Blending.** One pass per panel draws the panel's bounding quad into an RGBA32F accumulation target at view size, with additive blending of `weight × value` and `weight`. The number of panels is therefore not limited by texture units. Panel weight, feather weight (distance to the coverage edge from a coarse distance texture), per-channel gain, vignetting and gradient terms (Section 7.1) are uniforms or small textures. A resolve pass divides by the weight and applies the existing display stretch and sRGB encoding (`ui/preview_gl.py`). Outlines, crop and seams are drawn as GPU overlays. During interaction the viewer shows this feather blend. Once the view settles, the visible region is replaced by CPU tiles rendered with the export seam and multiband settings (R5), marked "final blend" in the status bar. A GPU multiband blend is a later option, not part of R4.
6. **Fallback and settings.** The CPU preview jobs remain the reference and the fallback. They are used when OpenGL 4.3 core is unavailable, the renderer is a software one, a shader or allocation fails, or the "GPU acceleration" setting is off. Failures switch to the CPU at run time, keep the preference and are logged without user data. The viewer is reported as supported only on tested GPU families, starting with the owner's NVIDIA workstation; PTGui's support history shows driver-specific GPU defects, so a driver blocklist entry and a forced-CPU option stay available.
7. **Resources and threads.** Rendering stays on the GUI thread and must hold a 16 ms frame. Node grids, override cells and CPU final tiles are computed in the existing cancellable job workers. Closing a project, switching projects or losing the context releases every texture and buffer. The texture budget and its current use are shown in the profile.

**Retired compute sampler.** The earlier compute sampler, `ui/preview_compute.py`, and its `PreviewInterpolator` hook were removed on 2026-11-29 ([ADR-0038](adr/0038-retire-gpu-preview-compute-sampler.md)). The viewer does not reuse them.

## 7. Seams, blending and brightness

### 7.1 Brightness, color, vignetting and gradients

Nightscape panels differ in exposure, white balance, lens vignetting and sky gradients (light pollution, airglow, Moon). AstroMosaic fits all of them in **one joint solve over every sky overlap**, as PTGui's photometric optimizer does, instead of matching each panel to one neighbor.

**Current state (R3).** `pipeline/photo_fit.py` matches panels in a chain: starting from the reference panel, each panel is fitted against one already matched neighbor, with one luminance gain and offset on spatially split overlap samples. A slow stellar flux check must confirm the gain, otherwise only the offset is used; the camera exposure metadata supplies a calibrated gain. This fit has four limits:
- Errors add up along the chain.
- A panel's other overlaps are ignored.
- There is no per-channel color.
- Vignetting and gradients are not modeled.

The 12-panel `panaroma1` set shows the result: the offsets barely change the overlap residual, and steps remain at the seams.

**Model.** For panel *i* in lens group *L*, channel *c*, and a source pixel at normalized panel coordinates (*u*, *v*) with radius *r* from the principal point, the corrected value is

`I' = g[i,c] · I / V[L,c](r) + o[i,c] + G[i,c](u, v)`

The terms are:
- **Vignetting `V[L,c](r) = 1 + a1·r² + a2·r⁴ + a3·r⁶`.** It is shared by every panel of a lens group, with one curve per channel ([ADR-0046](adr/0046-vignetting-per-channel.md)). It is turned off when the panels are already flat-corrected or the user supplies flats. When it is off and gradients are on, the gradients still come from a solve that fits the falloff, because a plane would take the falloff for a slope of the sky. The falloff itself then stays in the picture, and only the offsets are fitted to the uncorrected samples.
- **Per-panel, per-channel gain `g[i,c]`.** This covers exposure and white balance.
- **Per-panel, per-channel offset `o[i,c]`.** This covers the sky level.
- **Low-order relative gradient `G[i,c]`.** A plane by default; a second-order surface is used when the overlaps cover enough of the panel.

The correction is applied in source space before warping. The CPU renderer, the GPU viewer (Section 6.1, item 5) and export therefore evaluate the same cheap per-pixel function, and preview and export agree.

**Samples.**
- Samples are taken in output space, on a reduced pyramid level (8× by default), at block medians of a grid over each overlap. Both panels are read at the same sky point, and the source coordinates of each sample are kept so that vignetting and gradients are evaluated in panel space.
- Stars, saturated or clipped pixels, foreground, mask edges eroded by the blend width, and invalid pixels are excluded, so stars do not bias the sky terms.
- Every sample has a training or held-out role, assigned by spatial blocks (as now). The held-out samples measure the result and are never fitted.
- **Star flux pairs.** Stars matched in the overlap during alignment (R2/R3) give flux ratios that depend only on gain and vignetting, not on offset or gradient. They enter the solve as separate residuals and replace the slow per-pair stellar check. This needs the alignment detections to keep an aperture flux per star.

**Solve.**
- One robust nonlinear least-squares problem (`scipy.optimize.least_squares` with a soft-L1 or Cauchy loss and a sparse Jacobian) minimizes the differences between corrected values of both panels over all overlap samples and star flux pairs, per channel, with an observation weight for each. Each sample difference is divided by the local level ([ADR-0046](adr/0046-vignetting-per-channel.md)).
- Gains are solved as log-gains, so they stay positive and act symmetrically.
- The size is small. For 40 panels, 3 channels and a second-order gradient there are about 1,000 parameters against roughly 10⁵ samples. The solve must finish in seconds and add little to the export time.
- Robust loss and iteratively reweighted samples down-weight overlaps with clouds, airplanes, satellite trails or a moving foreground edge. An overlap whose robust residual stays high is reported and can be excluded by the user.
- **Gauge and priors** remove the model's degeneracies:
  - The reference panel has gain 1, offset 0 and no gradient. By default it is the panel with the most overlaps; the user can choose another.
  - Gradients are fitted relative only: the mean gradient over all panels is constrained to zero, so the global sky gradient stays in the image. An optional global background flattening step is separate and off by default.
  - Gains get a weak prior toward the metadata exposure gain when it is available, and toward 1 otherwise.
  - Vignetting coefficients get a weak prior toward zero, or toward a lens profile when one exists.
  - Gradient coefficients get a small ridge penalty.
  - Channel gain ratios get a weak prior toward the panel's mean ratio, so noisy channels do not shift the white balance.
- **Identifiability check.** Vignetting is identifiable only because each overlap sits at different radii in the two panels. The covariance or condition number of the vignetting and gradient blocks is checked after the solve. A poorly constrained term falls back to its prior value and is reported. A set with one panel or very thin overlaps therefore gets gains and offsets only.
- **Components.** Each connected overlap component is solved separately with its own reference panel. A panel without overlap keeps its metadata gain and is reported.
- **Initial values.** Metadata gains, a zero vignetting curve, sky-level offsets from the 20th percentile and zero gradients. A second pass on the 4× level refines the result when the first pass changes the gains by more than 1%.

**Persistence and cache.**
- The fitted terms are saved in the project as a photo solution.
- It is keyed by the alignment sources key, the alignment solution, the masks and the photo settings, and becomes stale when any of them changes, like the alignment solution.
- The in-process cache (`_cached_fit`) remains for repeated renders.
- The settings keep their names: *Exposure* (off, manual or metadata) now sets the gain prior; *Brightness* *Standard* becomes the joint solve; *sky-offset* remains as the offsets-only variant; *off* disables the correction.
- New toggles: *Vignetting* (default on) and *Gradient* (off, plane or quadratic; default plane).

**Diagnostics.** The photo report lists:
- for every seam, the brightness step before and after correction, per channel and as a percentage of the local sky level, on the held-out samples;
- each panel's gain, offset and gradient;
- each lens group's vignetting curve, with the corner falloff in percent;
- each overlap's robust residual and weight, with excluded overlaps marked;
- loop-closure consistency for overlap cycles;
- the solve time and sample counts.

Section 9 reuses these values for the seam badges.

### 7.2 Seam selection

- Baseline: distance-weighted (Voronoi-like) seams in output space, computed at a reduced pyramid level.
- Optimized seam: a minimum-cost path through each overlap (graph cut or dynamic programming at reduced resolution) with a cost from color difference, gradient and star presence. Paths avoid crossing bright stars and remain inside valid sky.
- Users can paint include/exclude areas per panel (for example, an airplane trail or a satellite streak), reusing the mask editor.

### 7.3 Multiband blending

- Laplacian pyramid blending in float32 with mask-aware smoothing, so invalid pixels never leak into valid data.
- Pyramid depth from the overlap width and output scale (typically 5–8 levels).
- Tiled implementation: compute the coarse bands at reduced resolution over the whole mosaic (small arrays) and the fine bands per tile with a halo matched to the kernel size. Stitch boundaries must be invisible when tiles are concatenated.
- Modes: *Multiband* (default for visual export), *Feather* (distance-weighted with adjustable sharpness, as in Mosaic Master) and *Linear weighted* (scientific reference, existing).

## 8. Foreground and composition

- Keep the Phase 7 terrain control-point registration and the Phase 3E layer composition.
- Run the foreground layer through the new renderer: decode cache, warp maps, parallel tiles and multiband blending between foreground panels.
- Improve the horizon transition: a feathered seam along the mask boundary, with edge-aware refinement of the mask near trees and mountain ridges as a later item.
- The foreground can use the same lens group intrinsics as the sky, because the lens is the same. This gives terrain alignment a better start.
- Stitch the ground on its own, as rotations on the same sphere fitted to masked ground matches, and place it over the sky with one layer rotation that the user can fine-tune. Capture times are not used (owner decision, 2026-12-04). [Sky and ground workflow design](superpowers/specs/2026-12-04-sky-ground-workflow-design.md) · [Q-055](../questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels)

## 9. Desktop workflow

- **Main flow:** Add panels → Masks (automatic, review optional) → **Align** → Preview → Adjust → Export. Add a **Create mosaic** action that runs all automatic steps with defaults.
- **Align view:** panel graph with link strength; per-panel status badges (*solved*, *hinted*, *catalog-anchored*, *linked*, *unanchored*, *unplaced*); residual overlay; lens group editor.
- **Adjust:** projection; yaw, pitch and roll by plain drag on the preview or typed values; perspective shift; rulers, guides and Straighten from marked lines ([R4c](#r4c--perspective-and-composition-controls)); crop, seam mode, brightness and vignetting toggles, panel include/exclude.
- **Manual control points (R6):** a sky control-point editor for the rare unlinked panel (click star pairs or pick a predicted match), feeding the same optimizer.
- **Long operations** stay in workers with progress, cancellation and history (existing Phase 9/10 infrastructure).

## 10. Validation approach

Replace research-grade gates with a fixed **regression set** and automatic metrics:

| Set | Content | Purpose |
| --- | --- | --- |
| Test1 | Two masked 50 mm RGB TIFF panels | Primary gate; Panel 2 is placed from Panel 1 through their star link, without a blind search, and its catalog match is attempted from the predicted pose |
| Owner `pano16-denoise` (master test set) | `pano16` denoised in PixInsight: linear 16-bit TIFFs with an sRGB tag in `data/pano16_denoise/` | Day-to-day development and owner checks with clean stars and sky |
| Owner `pano16` nightscape (raw source of the master set) | Five Sony A7R ARW panels in `data/pano16/` (local, not versioned): 24 mm full frame (about 42″/px), 8 s, ISO 2500, one row with mountains and a lone tree | Star links on a single row, tonal seams, feathering, terrain and parallax at the horizon, quick runs |
| Owner `panaroma1` nightscape (reserve) | 23 Nikon D5300 NEF panels in `data/panaroma1/nef-raw-files/` (local, not versioned): 24 mm on APS-C (about 33.7″/px, 56° × 37° per frame), f/4, 10 s, ISO 6400, untracked, captured over 18 minutes in three rows: horizon with lit trees, middle with partial tree line, and an almost sky-only upper row | Camera RAW import, multi-anchor placement, sky-only panels without terrain features, sky rotation of about 4.6° relative to the ground during capture, short star trails (up to about 4–5 px), vignetting and seams |
| Public wide-field controls | The native 20 mm and 35 mm linear TIFFs from the [public library](public-test-data.md) | Short focal length, strong distortion |
| Fisheye or ultra-wide set | One set at 14–20 mm or fisheye (owner or public) | Projection types and refraction |
| Legacy deep-sky control | The existing M31 two-panel FITS project | Maintained path regression only |

For every set, record the metrics from [Section 2.2](#22-success-measures) automatically into a small JSON report: residuals, anchor statuses, seam steps, timings, peak memory, a fit-to-window PNG and two 100% crops at the seams. The owner's visual review of these images is part of each stage gate. Analytic synthetic fixtures (a known camera model rendering a synthetic star field) support unit tests of the camera model, matching and optimizer. Acceptance claims use real observations only ([AGENTS.md §7](../AGENTS.md)).

## 11. Effect on the existing plan

| Item | Action |
| --- | --- |
| Architecture plan revision 3.12 | Revise to **4.0** in R0: Sections 1, 3 (scope and invariants), 4 (blend, reprojection, scheduling, dependencies rows), 6.3, 6.5, 6.6, 7, 10 and 11. Mark the science-first text as historical. |
| AGENTS.md | Update the plan revision reference in §1. The real-data requirement in §7 stays. Any further wording change is an owner decision. |
| Phase 8D, 8E, 8F | Frozen. Evidence stays in place. Close their open topics as *Deferred* with the revisit trigger "owner request". |
| Phase 11 and ADR-0033 | Superseded by R2–R4. Keep the Test1 controls as baselines. Mark ADR-0033 *Superseded*. |
| Q-016, Q-035, Q-044 | Re-scope to the new stages (geometry: R2–R3; latency: R1). |
| XISF, ZEA, per-band output | Maintained under regression tests; no new work. |
| Q-009 camera RAW | Activated: RAW import moves into R1 because the primary owner set is NEF. Deferred within R1 until the other R1 items are done (owner, 2026-11-29). Implemented 2026-12-23 ([ADR-0045](adr/0045-camera-raw-import.md), [design](superpowers/specs/2026-12-23-raw-import-design.md)). |
| Dependencies (RAW) | `rawpy` 0.28.0 added 2026-12-23 (rawpy MIT; LibRaw used under LGPL-2.1). The Windows packages name LibRaw, its source commit and the libraries in its DLL. [Notices](windows-release.md#third-party-source-and-runtime-materials) |
| Dependencies | Add `opencv-python-headless` in R1 after the packaging check. Numba only if R1 chooses the fallback kernel. |
| New ADRs | ADR-0034 product reorientation; ADR-0035 camera-model sky geometry and multi-anchor placement; ADR-0036 decode cache, warp maps and parallel renderer; ADR-0037 visual blending and brightness model. |

## 12. Delivery stages

R1 and R2 can proceed in parallel after R0. R3 follows R2 and brings the camera model into the renderer, so an aligned project merges and exports without Astropy WCS in the render path. R4a starts after R3 (owner decision 5, 2026-11-29), so the viewer is built and verified on the final geometry; R4b needs R3 and R4a. R4c (perspective and composition controls) needs R4b and can run beside R5. Every stage ends with source tests, the regression report, a Windows package build and owner review, following the local build handoff in [AGENTS.md §10](../AGENTS.md).

### R0 — Reorientation records

- **Scope:** Write ADR-0034. Revise the architecture plan to 4.0. Update `progression.md`, the phase table, `questions_open_topics.md` and the Phase 8/11 status lines. Record hashes and metadata for `panaroma1` and obtain a fisheye or ultra-wide set. Record the hardware. Run the current build on the regression set to produce baseline metrics (timings, memory, whether a merge is possible). The current build cannot read NEF: for the baseline only, develop `panaroma1` to linear 16-bit RGB TIFFs with isolated `rawpy` tooling outside the application, as done for the public Nikon captures, and keep those derivatives in the ignored output folder. [Preparation tool](../tools/prepare_owner_nef_baseline.py) (run with the RawPy install described in [public test data](public-test-data.md#prepare-the-wide-angle-tiffs)):

  ```powershell
  $env:PYTHONPATH = (Resolve-Path '.tooling/phase8d-wide-angle').Path
  $env:OMP_NUM_THREADS = '2'
  .\.venv\Scripts\python.exe -m tools.prepare_owner_nef_baseline data/panaroma1/nef-raw-files output/r0-baseline-panaroma1 --expect 23
  ```

- **Acceptance:** Documents are consistent and links pass. The regression manifest records file hashes. Baseline metrics exist for every set, including failures. Targets in [Section 2.2](#22-success-measures) are confirmed or adjusted with the owner.

### R1 — Fast render core

- **Scope:** Decode cache and pyramids; sparse warp node grids with verified interpolation; tight source windows; `cv2.remap` multi-channel sampling; 512/1024 tiles; thread-pool tile execution with an ordered writer; scaled budgets; per-stage profiling timers. First applied to the existing per-panel WCS geometry through the legacy adapter, so the gain is available before the new geometry lands. *Moved (2026-11-29):* GPU preview for masked panels moved to the R4a GPU mosaic viewer ([Section 6.1](#61-gpu-mosaic-viewer)), because the R1 compute sampler is slower than the CPU path (Section 6, item 6). Camera RAW import through `rawpy` with EXIF metadata follows as a later R1 item. *Deferred (owner, 2026-11-29):* camera RAW import is not required for the other R1 items and is done after them. Until it lands, NEF sets are developed outside the application as in the [R0 baseline](regression-set.md).
- **Acceptance:** Geometry parity with the current renderer: max mapping difference ≤ 0.02 px over the footprints. Pixel parity in interiors within interpolation-kernel tolerance; identical coverage except along a one-pixel boundary band. Test1 and the 91.5 MP TIFF project meet the preview and export targets. CPU usage scales to at least 8 workers. Peak memory stays within budget. Cancellation leaves no partial output that looks complete. Packaged build verified. When the deferred RAW item lands: all 23 `panaroma1` NEF files import with linear values, correct orientation and EXIF metadata, and decode once into the cache (record time per file); the packaged build includes LibRaw.
- **Impact:** Closes most of Q-035. Changes default budgets in `RenderSpec`. Adds the OpenCV dependency and a packaging check.

### R2 — Star features and the panel graph

- **Scope:** Sky-masked star detection on the decode cache; asterism matching with RANSAC; pair candidate selection; graph building and diagnostics; CLI command `astromosaic align --links-only` with a JSON report; desktop graph display (read only).
- **Status (2026-11-29):**
  - Done in source:
    - Detection, links and pair ordering in [`alignment/`](../src/astromosaic/alignment).
    - The command `astromosaic align PROJECT --links-only [--all-pairs] [--save-stars FOLDER]`.
    - The read-only Tools → Panel Links view.
  - Pair candidates: pairs are tried nearest in project order first. Within a linked component, pairs whose composed rotations predict less than 2% overlap are skipped.
  - Decode cache: detection reads the source directly. An alignment cache entry was slower on the first run (Test1 11.4 s against 7.1 s) and would duplicate about 400 MiB per panel, because preview entries are keyed by photo color settings.
  - Test1 passes the inlier, spread and time targets.
  - `panaroma1` (2026-11-29): all 23 panels form one component with 72 links, including the sky-only upper row. A second pass with the group's shared lens (5,964 px, k1 −0.067) brought the median loop closure from 31′ to 9.5′. The largest closure is 104′, on the weak 4–5 link. A Test1 star control gave 368 pairs and 0 false links.
  - Time: Test1 took 7–17 s on the same host (Q-047), within the 20 s target as relaxed on 2026-11-29.
  - Open: a packaged build.
- **Acceptance:** Test1 Panel 1–Panel 2 link with ≥ 50 inliers spread over at least 60% of the overlap. Every adjacent pair in `panaroma1` links, including the sky-only upper row, and the three rows form one connected component. No false link in a shuffled-pair control (panels that do not overlap). Detection plus matching for Test1 ≤ 20 s (relaxed from 10 s on 2026-11-29; the Section 2.2 align target of 30 s warm still holds).

### R3 — Multi-anchor placement and bundle adjustment

- **Scope:** Camera model and lens groups; parallel solve attempts on central crops with the anchor correctness check; anchor consistency check; pose propagation; hinted re-solve; catalog projection and matching per panel with the low-altitude cut; sparse robust bundle adjustment with low catalog weights; optional per-panel vertical residual term; *linked* and *unanchored* placement; persisted alignment solution with manifest migration; camera-model warp maps in the R1 renderer for the existing TAN and ZEA output grids, evaluated in NumPy without Astropy WCS (moved from R4b on 2026-11-29); derived per-panel TAN-SIP sidecars for anchored components.
- **Status (2026-11-29):** Done in source: the relative bundle adjustment ([`alignment/bundle.py`](../src/astromosaic/alignment/bundle.py)) and the persisted solution ([`alignment/solution.py`](../src/astromosaic/alignment/solution.py)). `astromosaic align PROJECT --save` writes manifest version 11 with one frame per linked component (lens, fitted terms, residuals) and each panel's status (*unanchored* or *unplaced*), rotation and residuals. The solution is bound to the ordered panel sources; a reordered, removed or changed panel makes it stale, and a stale solution is ignored and not saved again. Project renders now use the solution through camera-model geometry: an unanchored frame is leveled, framed at the saved scale and exported without a sky WCS (`AMFRAME = 'UNANCHORED'`). The output TAN/ZEA grid still uses wcslib; only the panel side is NumPy. Anchors ([`alignment/anchors.py`](../src/astromosaic/alignment/anchors.py), [`alignment/anchor_solve.py`](../src/astromosaic/alignment/anchor_solve.py)): `align` checks saved WCS sidecars and, with `--astap`, solves central 20° crops (blind until the frame has an orientation, then hinted). A candidate is the frame-to-sky rotation fitted on its crop. It passes the correctness check at ≤ 4 px RMS against the frame's lens, and the consistency check keeps the largest group agreeing within 0.5°; a tie leaves the frame unanchored. Solving stops at three agreeing anchors or the time budget. An anchored frame saves its sky rotation and anchor checks (solution format 2); its accepted panels are *anchored*, the others *linked*, and renders write a sky WCS. Whole-field catalog matching ([`alignment/catalog_match.py`](../src/astromosaic/alignment/catalog_match.py), steps 5–6): `align --astap-catalog` projects bright Gaia stars through each panel of an anchored frame, matches them to the detected stars with shrinking radii and a chance check, and adjusts the frame with catalog terms (weight 0.3, every panel free), in two passes. On `panaroma1` all 23 panels match (453–1,970 each); the catalog residual is P50/P95 0.40/1.35 px and the overlap P95 0.93 px. Verified panels are *anchored* (solution format 3). The altitude cut and the report by altitude need a capture time and location, which projects do not have yet ([Q-049](../questions_open_topics.md#q-049---catalog-residual-by-altitude-needs-time-and-location)); the residual is reported by distance from the principal point. Derived WCS ([`alignment/derived_wcs.py`](../src/astromosaic/alignment/derived_wcs.py)): `astromosaic project export-wcs` fits a TAN-SIP (order 3–6, tangent point at the principal point, inverse terms included) to each panel of an anchored frame and writes a `camera-model` sidecar and a FITS `.wcs` header per panel, not attached to the project; on `panaroma1` all 23 panels fit within 0.05 px. Export targets (2026-11-30): Test1 merges with both panels anchored (overlap P95 0.60 px, catalog P95 2.91 px) and exports at full resolution in 6.9 s warm and 16.1 s cold with a 0.99 GiB peak working set; 12 adjacent `panaroma1` panels in two rows export in 27.6 s at 3.94 GiB. Seams and brightness steps remain for R5. Desktop check (2026-11-30): the aligned Test1 preview renders through the camera model on the export grid, with single stars on the seam at 1:1, and the photo fit matches the CLI. Since then the desktop has an Align action and an alignment status column. Blind crop solves run in parallel and the first solve stops the others, so Test1 aligns in 25 s. An unanchored `panaroma1` run on real data places all 23 panels and renders without a sky WCS.
- **Acceptance:**
  - Test1 merges with both panels placed, without a blind search for Panel 2.
  - Every `panaroma1` panel is placed (anchored or *linked*), and the overlap residual targets are met on Test1 and `panaroma1`.
  - The catalog residual by altitude is reported for every catalog-matched panel and compared with the Section 2.2 diagnostic target; a miss is recorded, not a gate.
  - A deliberately corrupted anchor (wrong solve injected) is rejected by the consistency check, and no panel is placed at a wrong position.
  - An unanchored run (catalog disabled) still merges `panaroma1` in a relative frame, labels it *unanchored* and writes no sky WCS.
  - Exports of aligned projects render through the camera-model warp maps and meet the Section 2.2 export targets.
  - Old projects open unchanged; after Align they save and reopen through the new manifest version.
- **Impact:** Supersedes Phase 11 and ADR-0033. Re-scopes Q-016 and Q-044.

### R4a — GPU mosaic viewer

Technically needs only R1 (decode cache, pyramids, warp node grids), and its node-grid design works for any geometry. By owner decision 5 (2026-11-29) it starts after R3, so it is built and verified on the camera-model node grids rather than the legacy per-panel WCS, and a working merge comes first. R4b then adds the analytic camera-model shaders. Design: [Section 6.1](#61-gpu-mosaic-viewer).

- **Scope:** Pyramid page residency with a VRAM budget and LRU eviction; R8 validity textures carrying source validity and saved or attached sky masks; node-grid and override-cell geometry textures; four-tap sampling with full-support coverage; per-panel accumulation passes with panel weight, feather and the Section 7.1 corrections available at that time; resolve pass with the existing stretch and sRGB encoding; GPU overlays for outlines and crop; progressive coarse-to-fine display; CPU final tiles once the view settles; CPU fallback and the existing GPU setting; GPU resource figures in the render profile. Record the viewer design in an ADR.
- **Acceptance:** On the owner workstation with Test1, `t2` and the 10-panel `panaroma1` set (TIFF derivatives until RAW import lands):
  - Fit-to-window shows a coarse frame within 0.3 s and the full-quality visible view within the 1.5 s warm target.
  - Pan and zoom hold a P95 frame time of 33 ms or less.
  - A 100% detail view is complete within 0.5 s.
  - Masked panels render on the GPU, and coverage is identical to the CPU preview of the same grid except along a one-pixel boundary band.
  - GPU source coordinates, read back from an RG32F target, agree with the CPU warp within 0.05 px over every footprint.
  - Interior pixel values agree with the CPU visual path within its documented OpenCV tolerance.
  - Texture memory stays within the budget, and twenty project switches leave no growth in reported GPU memory.
  - A forced shader, allocation or context failure, a software renderer and the setting turned off each produce the CPU preview with the same image.
  - Native tests run behind `ASTROMOSAIC_TEST_OPENGL=1`, and the packaged build is verified.
- **Impact:** Changes the desktop viewport (`ui/sky_viewport.py`, `ui/preview_gl.py`) but not the pipeline or CLI. Closes the masked-panel GPU item from R1. Q-035 tracks the preview timings.
- **Progress (2026-11-30):** The compositor core (`geometry/node_grid.py`, `ui/gpu_mosaic.py`) renders node-grid geometry, full-support four-tap sampling, corrections and weighted accumulation on an offscreen context, and matches the CPU warp and visual path on the owner GPU. It needs only OpenGL 3.3 core. [ADR-0039](adr/0039-gpu-mosaic-viewer.md) The desktop viewport now composites sky photo previews from a `GpuScene` at screen resolution, with the CPU frame display as the fallback. On Test1 pan and zoom take 1.0–1.1 ms per frame at P95. Linear previews now read cached pyramid levels and get a scene. Finer levels page in within the VRAM budget. On `panaroma1` (23 panels), panning the fit view takes 1.4 ms at P95, zooming while pages load takes 31 ms at P95, and a 1:1 view completes in 0.31 s. Settled close views build detail node grids where exact overview cells reach a detector, which keeps GPU coordinates within 0.05 px at any zoom (2026-12-01). The renderer label shows the GPU texture memory against its budget, with a breakdown in its tooltip. The `t2` acceptance run (2026-12-01) met the time, coverage, coordinate, value and memory criteria from source: first frame 0.22–0.28 s, GPU view 0.66–0.74 s, zoom 3.0 ms and pan 0.6 ms at P95, 1:1 in 0.15 s, coordinates within 0.009 px, and no memory growth over twenty switches. Forced compositor, allocation, render and context failures fall back to the CPU frame in native tests. The packaged beta 39 desktop check passes with CPU and OpenGL and runs the sky preview on the GPU mosaic.
- **Closed (2026-12-02):** The owner checked the packaged beta 39 view on `t2` and accepted it. Outlines and crop are drawn with QPainter on the OpenGL widget after the resolve pass, and the settled CPU detail frame is the CPU final tile (it takes the export seam and multiband settings with R5). A real software OpenGL renderer was not available to exercise; it is refused by name and covered by a native test.

### R4b — Projections and renderer integration

- **Scope:** Camera-model warp maps for the new projections (the renderer integration itself moved to R3); equirectangular, cylindrical, Mercator, stereographic and Panini/Vedutismo projections; analytic camera-model shaders in the R4a viewer for live dragging of center and roll and for projection switching ([Section 6.1](#61-gpu-mosaic-viewer), item 3); interactive crop on the preview; FITS WCS for projections with a FITS equivalent; preview/export parity.
- **Acceptance:** CPU preview, GPU preview and export agree on geometry within 0.05 px, including the analytic shader once a drag ends. Dragging the center or roll on `panaroma1` holds a P95 frame time of 33 ms or less. Each projection renders `panaroma1` without wrap or domain artifacts. The projection and crop survive save and reopen. Timing targets still hold.
- **Progress (2026-12-02):** Stereographic, equirectangular, cylindrical equal-area and Mercator grids render, export and save (manifest version 12) on the CPU path, with FITS WCS ([Section 5.5](#55-output-projection-and-persistence)). On `panaroma1` every new grid renders without wrap or domain errors, and the viewer's node grids stay within 0.025 px of the exact warp. Auto Frame puts cylindrical grids on the panels' pan axis, so the horizon is level and the seam falls in the thinnest coverage ([Q-051](../questions_open_topics.md#q-051---cylindrical-framing-of-all-around-panoramas)). Panini, with an adjustable eye distance for the vedutismo family, renders and exports without a celestial WCS. The analytic chain exists as a float32 model and as GLSL, and the compositor draws with it on request: on `panaroma1` the shader matches the float64 warp within 0.009 px in every grid, and an offscreen drag of the center and roll over all 23 panels holds a P95 frame time of 8–18 ms. In the desktop, Shift+drag moves and Shift+right-drag rolls the sky grid through it, at a P95 frame time of 6–15 ms on `panaroma1`, and the release saves the grid and rebuilds the node grids. Sky grids store rows top-down, so the preview and TIFF exports are north-up like the photos and FITS exports keep their bottom-up order ([Q-052](../questions_open_topics.md#q-052---sky-grid-rows-are-shown-and-saved-top-down)). Still to come: the owner's check in a packaged build.

### R4c — Perspective and composition controls

Requested by the owner on 2026-12-04: after choosing a projection, the whole panorama is straightened and framed as in the PTGui panorama editor, by dragging the image directly, with rulers for lining up edges.

- **Scope:**
  1. **Direct drag.** In the sky preview of an aligned project, a plain left drag moves the projection center (yaw and pitch) and a plain right drag rolls the panorama about the view center; Shift is no longer needed. Shift during a drag holds it to one axis (yaw only or pitch only). Panning a zoomed view moves to the middle button and to Space + left drag; arrow keys, the wheel zoom and Home keep their meaning. Projects without a camera-model solution (legacy per-panel WCS) and the crop tool keep their current drags. Esc cancels a drag, and each finished drag is one undo step. The status bar shows yaw, pitch and roll while dragging.
  2. **Numeric yaw, pitch and roll.** Fields in degrees (0.01° steps) beside the projection settings update the view live and save with the grid. Zero is the Auto Frame pose (level horizon on the panels' pan axis). For an anchored frame the center's RA/Dec is shown as well. A *Reset to Auto Frame* action restores the default. CLI parity: `project set-view --yaw --pitch --roll`.
  3. **Rulers, guides and grid.** Rulers along the top and left edges of the viewport, with ticks in output pixels and in degrees from the projection center, following zoom and pan. Dragging out of a ruler creates a horizontal or vertical guide line; guides stay at fixed output positions while the panorama is dragged under them, can be moved or removed, and are saved with the project's view state. Optional overlays: an angular grid (spacing 5°, 10° or 15°), the center cross and the horizon line where the pan axis is known. All are GPU overlays and never appear in exports.
  4. **Straighten from lines.** A *Straighten* tool lets the user draw segments along features that should be vertical (tree trunks, buildings, poles) or horizontal (a sea or lake horizon). Segments are stored in panel source coordinates, so they survive projection and framing changes. A small least-squares fit solves yaw, pitch and roll (and, in rectilinear and Panini grids, the vertical shift of item 5) so the marked lines are vertical or horizontal in the output, and reports the remaining angle of each line. One vertical line fixes the roll; two or more fix the pitch as well. Leveling by the true zenith from capture time and location is a later option ([Q-049](../questions_open_topics.md#q-049---catalog-residual-by-altitude-needs-time-and-location)).
  5. **Perspective shift.** Vertical and horizontal shift move the framing on the projection plane without tilting it, so a level horizon and parallel verticals stay as they are (architectural shift). It is stored as an offset of the projection reference pixel, so TAN, STG, ZEA and cylindrical exports keep a valid FITS WCS. Fields and drag handles on the ruler; CLI `--shift-x --shift-y` in pixels of the output grid.
  6. **Persistence.** Yaw, pitch, roll and shift are part of the output grid (manifest version bump with migration from center and roll); guides and line segments are saved in the project. Undo and redo cover every edit.
- **Acceptance:**
  - On `pano16` and `panaroma1`, a plain drag moves and rolls the panorama at a P95 frame time of 33 ms or less, and a zoomed view can still be panned with the middle button and Space + drag. The crop tool and legacy projects behave as before.
  - Typed yaw, pitch and roll reproduce the dragged grid within 1e-6° and survive save and reopen; the CLI gives the same export as the desktop.
  - Ruler ticks and guides agree with the output geometry within 1 px at every zoom level and stay put while the panorama moves; no overlay is written to an export.
  - Straighten recovers a synthetic roll and pitch of 3° within 0.05°, mixed vertical and horizontal lines work, and on `pano16` a line drawn on the tree trunk is vertical within 0.1° after one Straighten. Lines keep their result after a projection change.
  - Shift keeps synthetic verticals parallel in a rectilinear grid, the FITS WCS of a shifted TAN export is valid, and preview and export agree within 0.05 px.
  - Packaged build verified, and the owner checks the drags, rulers and Straighten on `pano16`.
- **Progress (2026-12-04):** Item 1 is in source: in the sky preview of an aligned project a plain left drag moves the panorama and a right drag rolls it; Shift holds a move to the larger of its horizontal and vertical travel; the middle button and Space + left drag pan the view; a click without movement still selects a panel outline; the status row shows the center and roll while dragging. Not yet checked by the owner in the desktop. Item 2 is in source except the CLI options: the preview of an aligned project computes the level pose ([`level_pose`](../src/astromosaic/pipeline/framing.py)), which faces the middle of the panels on the horizon of their pan axis with the horizon level (without a pan axis: the mean direction, north up). Mosaic Settings shows Yaw, Pitch and Roll from that pose ([`pipeline/sky_pose.py`](../src/astromosaic/pipeline/sky_pose.py)) in step with RA, Dec and Rotation, and a *Level* button sets all three to zero; the values apply when the dialog is accepted rather than live. On `pano16` the Auto Frame ZEA grid sits at pitch 40.8°, and yaw 0, pitch 15 in a CAR grid gives a level horizon and an upright tree. The zero point is the level pose rather than the Auto Frame pose, because Auto Frame centers on the mean direction, which lies above the horizon for wide rows. Item 3 is in source: rulers along the top and left of the preview show output pixels of the shown raster and degrees from the grid center along the central row and column (right and up positive; [`pipeline/rulers.py`](../src/astromosaic/pipeline/rulers.py)). Dragging out of a ruler places a guide, dragging a guide moves it and dropping it outside the preview removes it; guides are kept at full-grid positions in the project (manifest version 15) and stay put while the panorama is dragged. *Rulers*, *Grid* (lines at the degree ticks and the center cross) and *Horizon* (the level pose's horizon) toggles sit under the preview. The overlays are painted with QPainter on both canvases rather than in the GPU compositor, which keeps them out of exports and needs no shader. Grid and horizon hide during a drag, because they belong to the preview grid.
- **Progress (2026-12-27):** The rest of items 2, 4, 5 and 6 is in source on branch `r4c-composition`. *Straighten* solves the scene's up direction from the lines ([`pipeline/straighten.py`](../src/astromosaic/pipeline/straighten.py)), so the result does not depend on the projection. Yaw stays, because no line determines it, and the shift is not part of the solve, because it changes no angle; a rectilinear or Panini grid of a fixed size gets the shift that keeps its framed sky in place. A level line means that both ends have the same altitude. The shift is stored in output pixels (`RenderSpec.shift`, right and down) and moves the reference pixel. Fields for it are in Mosaic Settings; the ruler drag handles are not built. `project set-view` sets yaw, pitch, roll and shift ([`storage/placement.py`](../src/astromosaic/storage/placement.py)). Center and roll stay the saved form of yaw, pitch and roll, so no migration is needed; shift and lines use manifest version 25. Open: the ruler handles, the packaged build, the P95 drag time and the owner's check.

### R5 — Seams, multiband blending and brightness

Delivered in two steps. The tonal solve comes first because it is independent of the seams, and it removes most of the steps already visible on `panaroma1`.

- **R5a status (2026-12-04):** In progress. The solver ([`photometry/tonal.py`](../src/astromosaic/photometry/tonal.py)) and its synthetic acceptance tests are done. Overlap samples are taken in panel space on the 8× cache level ([`pipeline/tonal_fit.py`](../src/astromosaic/pipeline/tonal_fit.py)), so a view drag or projection change reuses the solution. The terms are applied in source space by the CPU renderer and the GPU viewer for aligned (camera-model) projects with *Standard* brightness, in preview and export. Findings that change the design: a smooth night sky cannot separate a gain from an offset and a plane, and on real data a joint fit lets the sky pull the gains far from the stars, so the gains come first from green star flux pairs alone (achromatic per panel) and the sky solve holds them; a panel without enough pairs keeps its exposure prior. The vignetting curve needs bounds (0.3–1.05 on the detector) and a radial leverage of at least 0.3. Overlap samples come only from an estimated open sky when no sky mask is saved ([`pipeline/tonal_sky.py`](../src/astromosaic/pipeline/tonal_sky.py)). Offsets and gradients follow the estimated sky in both renderers through a feathered weight, so gradients are allowed again (Q-053). The *Vignetting* and *Sky gradient* toggles live in Mosaic Settings → Photo and in `project set-photo`/`export-photo` (`--[no-]vignetting`, `--[no-]gradient`); turning one off saves manifest version 14. CLI exports print the seam step report (P50, P95 and the largest held-out steps) and put it in the JSON `tonal` block. Photo (profile-managed) panels of aligned projects join the solve: the photo fit keeps color and exposure, and the exposure gains become the tonal gain priors. Solutions are kept as rebuildable cache files beside the decode cache, keyed by panels, masks, alignment and settings, so a reopened project reuses them and a change makes them stale (decision in the [progression entry](../progression.md#2026-12-04---r5a-stored-tonal-solutions)); with a stored solution the `panaroma1` photo export takes 1.16× the time without brightness matching (1.7× when it solves). Remaining: the seam step target on real data.
- **R5a scope, joint tonal solve ([Section 7.1](#71-brightness-color-vignetting-and-gradients)):**
  - Overlap samples on the 8× level, star-masked, with a spatial training and held-out split.
  - Star flux pairs from the alignment matches, with an aperture flux kept per detection.
  - The joint robust solve of vignetting per lens group, per-channel log-gain, offset and relative gradient, with gauge, priors and the identifiability check.
  - Separate solves for connected components.
  - The persisted photo solution and its staleness rule.
  - Application in source space in the CPU renderer, the preview and export.
  - The *Vignetting* and *Gradient* toggles, CLI flags and the seam step report.
  - The chain fit and the per-pair stellar check are retired, and *Standard* maps to the joint solve.
- **R5b scope, seams and blending:** *Multiband blending is shelved (owner, 2026-12-23): a comparison showed no seam gain over Feather ([Q-075](../questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern)).* Optimized seams with star avoidance; tiled multiband blending; Feather mode; per-panel include/exclude painting; seam diagnostics in the report.
- **R5a acceptance:**
  - **Synthetic recovery.** On a synthetic panel set rendered from one sky with known gains (±30%), per-channel white balance differences, a vignetting falloff of 40% at the corner and relative plane gradients, the solve recovers:
    - gains within 0.5%;
    - the vignetting curve within 1% of the sky level at every radius;
    - gradients within 0.2% of the sky level.
  - **Degenerate input.** With overlaps too thin for vignetting, the solve reports the term as unconstrained and keeps its prior.
  - **Seam steps.** On Test1, the 12-panel and the full 23-panel `panaroma1` sets, the held-out seam brightness step is at most 1% of the local sky level on every seam, per channel.
  - **Stability.** No panel's gain changes by more than 1% when any single other panel is removed.
  - **Outlier overlaps.** An overlap corrupted on purpose (an added cloud or offset patch) is down-weighted and reported, and the other seams still meet the step target.
  - **Time.** The tonal solve takes at most 10 s on the 23-panel set, and export with the solve stays within 1.25× of the export without it.
  - **Persistence.** The photo solution survives save and reopen, and becomes stale when a panel, the masks or the alignment change.
- **R5b acceptance:** In owner review, no visible seam at 100% or full view on all regression sets. Seam brightness step ≤ 1% of local sky (relaxed from 0.5% on 2026-11-29). No star doubling or cut stars on seams. Tile boundaries are invisible (byte comparison against a single-tile render of a test region within tolerance). Export time stays within 1.5× of the R4b time, tonal solve included.

### SG — Sky and ground layers (S1–S5)

Requested by the owner on 2026-12-04, design approved on 2026-12-05.

- **Goal:** the application recognizes frames with sky and ground and masks them automatically, with review and editing in the panel list. It stitches the sky and the ground separately on one sphere, then lays the ground over the sky with an automatic placement and fine adjustment by the user.
- **Modes:** a *Simple* mode keeps today's star-only behavior. Capture times are not used.
- **Design:** [Sky and ground workflow](superpowers/specs/2026-12-04-sky-ground-workflow-design.md) (scope and acceptance per stage in its Section 11).
- **S1 — Modes, roles and masks:**
  - The *Simple* and *Sky + Ground* modes.
  - Colored panel roles (*Sky*, *Sky + Ground*, *Ground*).
  - A combined automatic mask with *Auto*, *Review*, *Edited* and *Missing* states. Glints on lit foliage, peaks wider than the frame's stars, do not count as stars.
  - Mask thumbnails in the panel list.
  - Manifest 16.
  - CLI `set-mode`, `set-role` and `auto-masks`.
  - [Implementation plan](superpowers/plans/2026-12-05-sky-ground-s1-roles-and-masks.md)
  - **Status (2026-12-05):** Built on branch `sg1-roles-masks`; full suite, Ruff and mypy pass, and Simple-mode exports match beta 42 byte for byte apart from the version stamp. Automatic masks have two labels, sky and ground (owner decision; Q-056 closed): on `pano16-denoise`, `pano16` and `panaroma1` every panel with foreground is *Sky + Ground*, and only `panaroma1` panel 2 is *Review*. Waiting for the owner's merge approval.
- **S2 — Ground stitch:** masked SIFT matches, rotation-only pair checks and the bundle adjustment with the lens held from the sky. Target: held-out ground residual ≤ 1.5 px P95 on `pano16-denoise`, reported rather than gating. Dropped as a target on 2026-12-06 (Q-055 resolved): the measured 11.6 px P95 is a matching-view noise floor and the S3 render shows no doubled ridge.
- **S3 — Composition:** two-layer CPU and GPU composition with automatic `G`, the smoothed `α`, the horizon gap fill and layer views. Built on branch `sg3-composition` (2026-12-05); owner accepted the `pano16-denoise` render. Open items: [Q-060](../questions_open_topics.md#q-060---s3-open-items-composition).
  - **Status (2026-12-05):** Built on branch `sg2-ground-stitch`. On `pano16-denoise` all four adjacent pairs link on ground and all five panels form one ground group. The sky solution is unchanged. The held-out residual is 11.6 px P95, which misses the target. The likely cause, not yet proven, is feature precision from the 768 px matching view; link 3-4 at 14.9 px is unexplained ([Q-055](../questions_open_topics.md#q-055---ground-ghosting-from-the-sidereal-drift-between-panels)). Waiting for the owner's review of the numbers and merge approval.
- **S3 — Composition:**
  - Two-layer rendering in the CPU renderer and the GPU viewer.
  - An edge-refined layer mask.
  - The horizon gap fill and its report.
  - Automatic ground placement.
  - Layer views.
  - Composition and mask exports.
- **S4 — Fine adjustment:** dragging the ground layer, typed offsets, *Reset to automatic*, *Ground exposure*, and the CLI `set-ground-offset`.
  - **Status (2026-12-06):** Built on branch `sg-s4-fine-adjustment` (beta 43); waiting for the owner's check and merge approval.
  - The viewport draws the layered GPU scene; the drag runs at P95 5.7 ms on `pano16-denoise`.
  - The offset is saved in manifest 18.
  - The composition export is 2.6× the sky export, against the 2.0× target ([Q-060](../questions_open_topics.md#q-060---s3-open-items-composition)).
  - Next: S5.
- **S5 — Wrap-up:**
  - The ground tonal solve.
  - A real set with separate ground frames.
  - Retirement of the Phase 3E 2D foreground and composition path, with an ADR.
  - Packaged beta.
  - **Status (2026-12-07):** Built on branch `sg-s5` (full suite passes). Per-channel ground gains on ground overlaps, vignetting from the sky; on `s4_sg` the ground seam steps fall from 0.9-30.6% to 0.2-3.8% on the fitted pairs (≤ 1% not met on all; a small non-adjacent overlap keeps 18% in blue). The 2D path is retired ([ADR-0040](adr/0040-retire-2d-foreground-path.md)). The separate ground frame set is deferred by the owner ([Q-062](../questions_open_topics.md#q-062---s5-real-set-with-separate-ground-frames)). Waiting for the merge approval and the packaged beta.
- **Later note — mask training samples (owner idea, 2026-12-05, not scheduled):** Collect *Edited* masks as training data for a night-sky segmentation model ([research](sky-segmentation-research.md)).
  - A sample is the 384-cell grayscale thumbnail plus its sky/ground mask and a little metadata (camera model, focal length, whether the frame is denoised). It holds no file paths, GPS or capture times. It is about 50–100 KB compressed.
  - The sample needs the thumbnail: a mask alone cannot train a model.
  - Thumbnails come from plain panels, never from R9 RC Astro enhanced pixels, whose license forbids training use ([ADR-0044](adr/0044-external-rc-astro-enhancement.md)).
  - Nothing is collected or sent by default. The user turns on an *Export mask training samples* action. It writes a reviewable ZIP that the user may send to the developer on their own; the application uploads nothing ([AGENTS.md section 9](../AGENTS.md#9-workspace-care)).
  - Include frames the user confirmed as all-sky, so the model learns that stars mean sky.
  - Use: fine-tune the MIT U²-Net sky model once a few hundred samples exist; use it only as a second opinion on *Review* panels. Decide the redistribution under Q-005 before shipping a model.
- **Effect on other stages:** R6 no longer carries the foreground layer or the horizon feather. R5b seams apply within each layer.

### R6a — Guided workflow

Requested by the owner on 2026-12-07; design approved the same day. R6 is split into R6a and R6b.

- **Design:** [R6a guided workflow](superpowers/specs/2026-12-07-r6a-guided-workflow-design.md) · [Implementation plan](superpowers/plans/2026-12-07-r6a-guided-workflow.md) · [ADR-0041](adr/0041-shared-workflow-state.md)
- **Scope:** automatic plate solve after import when focal length and pixel size are known; a missing-information dialog grouped by camera; Align highlighted as the next step; the preview opens on *Composition* in Sky + Ground and builds after Align; a preview side panel with projection, light and ground settings that refreshes automatically; one export dialog that exports what the preview shows; a panel status column naming the next step; CLI `project create` without a typed grid, `project set-optics` and `astromosaic mosaic <project>` running the whole flow. The foreground layer and the horizon feather moved to [SG](#sg--sky-and-ground-layers-s1s5).
- **Acceptance:** From Add Panels to an exported photo takes ≤ 5 actions on `pano16-denoise`, Test1 and `panaroma1`. Align reuses the automatic solves (anchor method `wcs-sidecar`). CLI and desktop produce matching outputs. Undo/redo covers the new edits.

### R6b — Manual control points and lens groups

- **Design:** [R6b control points and lens groups](superpowers/specs/2026-12-09-r6b-control-points-design.md) · [ADR-0042](adr/0042-manual-control-points.md)
- **Scope:** sky and ground control-point editor on the sphere model (recovery of unlinked and *Ground unplaced* panels); lens group editor.
- **Acceptance:** A panel made unlinkable on purpose (mask reduced) can be recovered with ≤ 3 manual star pairs. Undo/redo covers the new edits.
- **Status (2026-12-09):** Implemented on branch `claude/project-thread-po4skt` (from `r6a`): control pairs and lens groups in manifest version 19, sky and ground recovery in Align, CLI `set-control-points`, `control-points`, `set-lens-group`, desktop *Control Points…* and *Lens Groups…* with undo. Synthetic acceptance passes (three star pairs recover a rejected link within 0.05°). The real-data check on `pano16-denoise` runs with R7 on the owner workstation.

### R7 — Nightscape acceptance and beta handoff

- **Scope:** Full regression run, documentation and user guide update, Windows package build and the release records required by [AGENTS.md §10](../AGENTS.md).
- **Acceptance:** All Section 2.2 targets met or exceptions recorded with owner approval. Packaged build verified on the owner workstation: version, workflows and timings. Clean-machine acceptance remains tracked separately under the existing release procedure.

### R8 — Wide-field star catalog and pattern anchors

Requested by the owner on 2026-12-12 after the Gaia DR4 release.

- **Design:** [R8 wide-field catalog](superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md) · [ADR-0043](adr/0043-wide-field-pattern-anchors.md) · data license and delivery: [Q-070](../questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog)
- **Scope:** a reproducible builder for a small Gaia DR4 catalog (G 9–10, with a bright-star supplement) and a four-star pattern index; a memory-mapped reader; a third anchor source `wide-pattern` that matches detected sky-mask rays to catalog directions and accepts a rotation above a log-odds threshold; the same catalog for catalog matching when ASTAP is not configured; optional EXIF capture time for proper motion and planet exclusion.
- **Acceptance:** `pano16-denoise` 5 of 5 anchored; `panaroma1` at least 20 of 23 anchored or linked; public wide-angle set at least 6 of 7; no wrong anchor on real data and none in 1,000 synthetic random fields; blind search at most 10 s per panel; lens calibration within 10 % of the ASTAP D50 result; catalog plus index under 50 MB; the guided flow aligns `pano16-denoise` with a sky WCS on a machine without ASTAP.
- **Impact:** ASTAP becomes optional for nightscapes; the catalog is a separately licensed data component (CC BY-NC 3.0 IGO) installed with the application in `catalog/` (owner decision 2026-12-12); a new manifest version records `wide-pattern` anchors.
- **Status (2026-12-13):** Implemented on branch `r8-wide-field` and accepted from source on real data: `pano16-denoise` 5/5 (anchor phase 0.4 s), `panaroma1` 23/23, public wide-angle set 7/7, Test1 2/2, no false anchor in 1,000 random fields, blind search median 0.2 s and at most 10 s, bundled catalog matching within 5 % of ASTAP D20 (D50 not installed), component 12.5 MB and reproducible, manifest version 20. The focal length tolerance is 5 %, not 10 %. Packaging, Plate Solve settings and capture time remain ([Q-071](../questions_open_topics.md#q-071---r8-follow-up-items)). [Progression](../progression.md#2026-12-13---r8-implemented-bundled-star-catalog-and-wide-pattern-anchors)

### R9 — RC Astro panel enhancement

Requested by the owner on 2026-12-15, for users who have installed the stand-alone RC Astro CLI.

- **Design:** [R9 RC Astro enhancement](superpowers/specs/2026-12-15-r9-rc-astro-enhancement-design.md) · [ADR-0044](adr/0044-external-rc-astro-enhancement.md) · open items: [Q-072](../questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items)
- **Scope:**
  - A Qt-free adapter to the user's `rc-astro` CLI: detection, license and device query, NDJSON progress, exit code 77, cancellation.
  - An optional per-project enhancement step on the decoded panel before Align, BXT then NXT. AstroMosaic writes its own input with an invertible [0, 1] value map and blends BXT through the sky mask.
  - A rebuildable per-user enhancement cache.
  - Manifest version 21 for the settings.
  - A desktop RC Astro preferences page, an *Enhance* tab beside the Panel Inspector and panel badges.
  - CLI `tools rc-astro`, `project set-enhancement` and `project enhance`.
- **Acceptance (on `pano16`, real CLI):**
  - 5 of 5 panels enhanced, with full-panel times recorded.
  - Align 5 of 5 with no fewer links and P95 no worse than plain plus 0.1 px.
  - Sky background noise at least 30 % lower.
  - Corner star FWHM not larger.
  - No BXT halos on the ground.
  - Cache hits on reopen.
  - A missing CLI gives a warned preview and a refused export.
  - CLI and desktop exports match.
  - Cancellation leaves no partial files.
  - The packaged beta finds the CLI.
- **Impact:**
  - Manifest version 21. Changing the enhancement makes the saved alignment stale.
  - RC Astro is never shipped or downloaded, so Q-005 is unaffected.
  - Enhanced frames are excluded from the mask training samples ([SG later note](#sg--sky-and-ground-layers-s1s5)).
  - CI uses a fake CLI.
- **Status (2026-12-22):** Implemented and accepted on `pano16`. The owner settled the defaults and kept NXT off the export on 2026-12-23 (Q-072 items 2 and 3).

### R10 — GPU viewer on other graphics cards

Goal added by the owner on 2026-12-23 (Q-046). It was planned to follow the R5b multiband blending, which is now shelved.

- **Goal:** The GPU mosaic viewer is tested and reported as supported on AMD and Intel graphics as well as NVIDIA.
- **Scope:**
  - Run the read-back parity tests against the CPU model on at least one AMD card, one Intel integrated GPU and one Intel Arc card where available.
  - Set the texture budget on drivers without `GL_NVX_gpu_memory_info` or `GL_ATI_meminfo`, and on GPUs that share system memory.
  - Add a blocklist entry or a workaround for each driver defect found.
  - A check the owner or a tester can run from the package, which writes a report without private data: renderer name, driver version, parity results and frame times.
- **Acceptance:** On each listed GPU the parity tests pass, `pano16` opens and pans without an error, and the texture use stays within the budget. A GPU that fails uses the CPU preview without a user action. The guide lists the tested GPUs and drivers.
- **Impact:** Display only; export and saved projects do not change. The testing needs hardware that the owner workstation does not have, so it depends on testers or borrowed machines. Until then only the NVIDIA RTX 4070 is reported as tested, and the CPU fallback covers other cards when a check fails.

### R11 — Finished panorama as a reference

Goal added by the owner on 2026-12-25 ([Q-079](../questions_open_topics.md#q-079---align-frames-to-a-finished-panorama)).

- **Goal:** Place frames, such as H-alpha frames, on a finished panorama by their stars, blend H-alpha into its red channel with an adjustable strength, and write layers of the panorama's size.
- **Design:** [Frames on a finished panorama](superpowers/specs/2026-12-25-panorama-reference-design.md), approved on 2026-12-25.
- **Scope:** R11.0 spike on real exports with a known mapping; R11.2a H-alpha blend in ordinary mosaic projects (implemented 2026-12-27 on branch `halpha-blend`, the owner's check in a beta is open, [plan](superpowers/plans/2026-12-27-halpha-blend.md)); R11.1 panoramas with a WCS; R11.2b the same blend on a finished panorama; R11.3 panoramas from other programs; R11.4 review tools; R11.5 one layered file (optional).
- **Acceptance:** [Section 7 of the design](superpowers/specs/2026-12-25-panorama-reference-design.md#7-acceptance-and-impact), on real data only. The Bolu set of the owner (2026-12-27) serves R11.2a. It also holds a Photoshop panorama, not tried yet; R11.3 still needs a PTGui panorama.
- **Spike R11.0 (2026-12-25):** Go. Eight of ten exports were placed from their stars alone, with the fitted projection within 0.5 px median and 0.9 px P95 of the true mapping. A wide Panini and a pole-reaching Mercator image were not solved, and no panorama from another program was available. [Result](superpowers/specs/2026-12-25-panorama-reference-design.md#61-spike-result-2026-12-25)
- **H-alpha trial (2026-12-27):** Color and H-alpha frames of one lens align in one project. Taking each H-alpha frame's own green and the color picture's red off its red separates H-alpha better than the first formula, but some star light stays. A landscape frame has to join the portrait frames first ([Q-088](../questions_open_topics.md#q-088---landscape-and-portrait-frames-of-one-lens-do-not-link)). [Result](superpowers/specs/2026-12-25-panorama-reference-design.md#62-h-alpha-trial-2026-12-27)
- **Impact:** New project manifest versions and a new kind of output grid. Existing projects keep their results. [ADR-0056](adr/0056-halpha-layer.md) covers R11.2a; another ADR comes with R11.1.

### R12 — Acceleration infrastructure

Goal added by the owner on 2026-12-25 ([Q-082](../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export)).

- **Goal:** Preview, Align and export are faster on large sets. A PC without a supported GPU keeps working on the CPU without interruption.
- **Stages:** ([report](acceleration-infrastructure-report.md))
  1. Saved results and a process for preview work: [design](superpowers/specs/2026-12-25-saved-steps-and-preview-worker-design.md), [plan](superpowers/plans/2026-12-26-saved-steps-and-preview-worker.md), [ADR-0048](adr/0048-saved-steps-and-preview-worker.md).
  2. Viewer: stored panel positions on the GPU, and reduced panel levels for the CPU preview. Close views draw native pixels on the GPU, or native tiles on the CPU that stay in memory.
  3. Align in separate processes, with saved stars and ground features: [ADR-0049](adr/0049-align-in-processes.md).
  4. Export: refined masks and gap fill are kept once per panel, and a checked GPU renderer may draw large *Sky + Ground* photos, off by default: [ADR-0051](adr/0051-optional-gpu-export.md). It supersedes [ADR-0050](adr/0050-no-gpu-compute-for-export.md).
- **Acceptance of stage 1:** [Section 7 of the design](superpowers/specs/2026-12-25-saved-steps-and-preview-worker-design.md#7-acceptance), measured on `panaroma1`. For stages 2 to 4 see the [results](acceleration-infrastructure-report.md#results-of-stages-2-to-4-2026-12-26).
- **Status (2026-12-26):** All four stages are in the local `main`. The owner still decides on the tolerance and default of the GPU export ([Q-083](../questions_open_topics.md#q-083---gpu-export-tolerance-and-default)). Not tested on AMD or Intel graphics.
- **Impact:** The ground brightness of existing *Sky + Ground* projects changes slightly once, because the ground tone no longer depends on the view (owner decision of 2026-12-26). The ground of an export changes once more, because it now has the tone of the preview. The other changes of this work keep a CPU export bit-identical (24 areas of `panaroma1` compared). An export drawn on the GPU differs slightly from one of the CPU. Project files and the CLI do not change.

## 13. Risks

| Risk | Mitigation |
| --- | --- |
| Sky stacks warped by their stacking software do not follow one lens model | Regularized per-panel residual term (Section 5.1); detect it from per-panel residual patterns |
| Refraction and atmospheric extinction near the horizon | Catalog matches below 15° altitude left out of the fit when time and location are known, robust loss and low catalog weight otherwise; inter-panel matches carry the overlap fit; optional per-panel vertical term if owner review shows doubling; a refraction model is a later improvement |
| A wrong star link places a panel that has no catalog match of its own (*linked* status) | Density-based link acceptance with zero false links in the real controls so far ([Q-047](../questions_open_topics.md#q-047---r2-link-acceptance-margin-and-agreement-with-plate-solves)); loop-closure checks in the graph; bundle adjustment residuals flag a collapsed link; panel exclusion in the Align view |
| Central-crop anchors calibrate the lens poorly at the field edges | Catalog matching on the whole field from the predicted pose (step 5); inter-panel matches cover overlaps at the edges |
| Sparse stars (moonlight, clouds, short exposures, light pollution) | Lower detection thresholds on a reduced level; catalog matching from predicted poses; manual control points |
| Trailed stars in untracked long exposures | Elongation-aware centroids and wider matching radii; report trail length |
| Clouds or trees inside the sky mask | Mask editing; robust losses; per-panel exclusion areas |
| OpenCV packaging or dtype limits | R1 packaging check first; Numba fallback kernel |
| GPU driver defects, smaller GPUs or float32 precision in the viewer | CPU preview stays the reference and the fallback; run-time switch to the CPU on failure; driver blocklist; VRAM budget with coarser levels; read-back parity tests against the float64 CPU model; support reported only for tested GPU families |
| Scope creep back into research validation | Section 10 metrics are the gates; new research requires an explicit owner request |

> **Side note — implementation language (2026-11-29).** Keep the core in Python with PySide6. The scientific stack (Astropy WCS/SIP, reproject, SEP, SciPy, OpenCV, tifffile) has no equivalent in other languages, Python is the language AI-assisted development handles best, and the project's tests and real-data evidence are built on it. Its known limits are the GIL (SEP detection and WCS mapping do not scale with threads; measured in R1 and R2), slow pure-Python loops and heavy Windows packaging. When something is slow, measure it first. If the bottleneck is real, first try process parallelism (for example per-panel star detection in a process pool), and then move only that small kernel to Rust through PyO3 (or Numba for array loops). Do not rewrite the application in another language.

## Appendix A — Render performance findings

Recorded 2026-11-28 from the current code. Line references refer to that commit.

### A.1 Observed bottlenecks

The bottleneck is **not** the `float32` working format. `float32` SIMD is faster and uses half the memory bandwidth of `float64`.

1. **Single-threaded tile loop.** `_RasterPlan.tiles()` in [`pipeline/mosaic.py`](../src/astromosaic/pipeline/mosaic.py#L499-L518) iterates output tiles sequentially (`_fit_tile` → `_try_tile`). No executor is used during export.
2. **Small tiles and budget.** `DEFAULT_TILE_SIZE = 128` and `DEFAULT_WORKING_BYTES = 64 MiB` ([`mosaic.py`](../src/astromosaic/pipeline/mosaic.py#L51-L53)) split large mosaics into tens of thousands of tiles and repeat `read_tile` calls.
3. **Per-pixel `SkyCoord` round trips.** `TileSky.from_pixels()` and `TileSky.in_panel()` ([`geometry/__init__.py`](../src/astromosaic/geometry/__init__.py#L176-L198)) evaluate `output.forward`, `panel.inverse`, `panel.forward` and `output.inverse` through `SkyCoord` for every pixel to enforce `ROUND_TRIP_TOLERANCE`.
4. **Per-channel float64 resampling.** `sample()` ([`resampling/__init__.py`](../src/astromosaic/resampling/__init__.py#L117-L139)) calls `scipy.ndimage.map_coordinates(..., order=1, output=np.float64)` once for validity and once per plane. Accumulators in [`_try_tile()`](../src/astromosaic/pipeline/mosaic.py#L387-L435) are float64.
5. **CPU-only export.** OpenGL is used only for preview (`ui/preview_gl.py`).

### A.2 Measurements

Recorded 2026-11-28 ([journal](../progression.md#2026-11-28---diagnosed-merged-mosaic-render-latency)):

- Saved M31 two-panel merge (2376 × 2381 linear FITS): preview 1.31 s, export 3.68 s.
- 8917 × 10259 two-panel sRGB TIFF project: preview 16.3 s at a 512-edge overview and 34.0 s at 1024; 512 × 512 full-resolution detail 0.5–1.0 s. The 25% overview spent about 6.0 s in sRGB decoding, 3.9 s in TIFF window reads, 1.9 s in WCS mapping and 0.9 s in sampling.
- On the rotated, disconnected TIFF pair, one 128 × 128 tile read a 1243 × 2093 source window and split 86 times.
- Saved project sky masks use the CPU tile reader, so the GPU preview path is unavailable. *Corrected 2026-11-29:* masked panels skip only the direct TIFF point reads; they still use the compute sampler after a tile read. That sampler is slower than the CPU path (Section 6, item 6).

Decoding and window reads dominate. The decode cache and pyramid (Section 4) are therefore the first R1 item, ahead of sampling optimizations.

### A.3 Related techniques in Seti Astro Suite Pro

From `C:\Software\setiastrosuitepro-main\src\setiastro\saspro\` (reference snapshot, GPL):

- **Sparse WCS grid with Catmull-Rom interpolation** (`star_alignment.py`, `mosaic_master.py`): `_wcs_grid_map()` solves the exact WCS chain on a node grid; `_wcs_grid_tile()` fills 512 × 512 tiles by separable interpolation and falls back to exact evaluation where validation fails.
- **OpenCV resampling:** `cv2.remap()` with float32 maps on contiguous channel planes; `cv2.warpPerspective()` fast path for small fields.
- **Process workers with shared memory**, auto-tuned worker counts and buffer pools (`stacking_worker_tune.py`, `memory_utils.py`).
- **Optional PyTorch GPU kernels and Numba `parallel=True` kernels** with CPU fallback.

## Appendix B — Reference product techniques

| Product | Relevant technique | Use in AstroMosaic |
| --- | --- | --- |
| PTGui | Control points between images; global optimization of per-image yaw/pitch/roll with shared lens parameters (focal length, a/b/c distortion, shift); seam optimization; multiband blending; exposure and vignetting correction; many output projections; since PTGui 11 the panorama editor and detail viewer render with the stitching engine on the GPU (OpenCL), with a setting to turn GPU use off | Camera model and global optimizer (5.1, 5.4); seams and multiband (7.2, 7.3); vignetting (7.1); projections (5.5); GPU mosaic viewer (6.1). Stars replace manual control points for the sky. |
| Astro Pixel Processor | Star-based registration with distortion correction; local normalization of brightness and gradients between overlapping frames; multiband blending; multi-threaded processing | Catalog-assisted distortion (5.3–5.4); joint gain and gradient model (7.1); parallel renderer (6) |
| Seti Astro Suite Pro, Mosaic Master | Plate solve per panel (ASTAP, in-house Gaia, Astrometry.net); WCS reprojection; overlap star matching with astroalign and homography/polynomial refinement; distance-transform feathering with adjustable sharpness; joint per-channel gain and background plane per panel from all overlaps (`solve_global_panel_match`) | Parallel solving of all panels (5.3); feather mode (7.3); joint gain and plane fit (7.1). AstroMosaic replaces sequential panel-to-mosaic refinement with a global optimization to avoid order dependence and drift. |
| Hugin / Panorama Tools (open source, GPL) | Documented lens and photometric models (vignetting, response) and optimizer formulation | Reference for model formulation; independent implementation |
