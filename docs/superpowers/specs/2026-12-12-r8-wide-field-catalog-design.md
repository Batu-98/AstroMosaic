# R8: wide-field star catalog and pattern anchors

Planned stage [R8](../../core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors). The owner asked on 2026-12-12 for an own Gaia DR4 based catalog for wide-field solving, installed with the application. [ADR-0043](../../adr/0043-wide-field-pattern-anchors.md) records the decision. The catalog ships as a separately licensed data component installed with the application (owner decision, [Q-070](../../../questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog)).

## 1. Intent

A nightscape mosaic gets its sky WCS, and its lens gets calibrated against the catalog, only when at least one panel *anchors* ([plan, Section 5.3](../../core_base_update.md#53-multi-anchor-sky-placement)). Today anchors come from saved WCS sidecars or ASTAP solves of a central crop of about 20°. Wide lenses defeat that:

- `pano16-denoise` (24 mm): ASTAP solved 0 of 5 panels; the solve phase took 320 s (79 % of the CLI flow) before the 30 s cap of [Q-063](../../../questions_open_topics.md#q-063---r6a-guided-workflow-open-items).
- `panaroma1` (24 mm): 10 of 23 solved in the R0 baseline; the public wide-angle set: 0 of 7.
- The user must install ASTAP and its D catalogs to get any anchor.

The camera of a nightscape panel is already well known before any solve: the focal length and pixel size come from EXIF and the camera catalog, the projection from the lens. Detected stars can therefore be turned into **unit rays** in the camera frame. Matching rays against catalog directions is the star tracker problem ("lost in space"): angles between stars do not depend on where the camera points, so no TAN plate model, crop or scale search is needed. Wide fields help this method: they hold more bright stars.

R8 adds a third anchor source, `wide-pattern`, and a small bundled catalog that serves both this solver and the catalog matching of Section 5.3 step 5. The rest of the pipeline (anchor checks, guided catalog matching, bundle adjustment) stays as it is.

## 2. Scope

1. **Catalog builder** (`tools/build_star_catalog.py`, not shipped). Queries Gaia DR4 `gaia_source` from the ESA archive by TAP/ADQL down to a limiting G magnitude, merges a bright-star supplement for the stars Gaia lacks or saturates, and writes the catalog component (Section 4) with a manifest: queries, row counts, epochs, SHA-256 of every file, data licenses and credit lines. Re-running it with the same inputs gives the same files.
2. **Catalog reader** (`astromosaic.astrometry.star_catalog`). Memory-mapped, read-only cone queries by brightness; Qt-free, no new dependency.
3. **Pattern index** in the same component: precomputed four-star patterns of the catalog (Section 5).
4. **Pattern solver** (`astromosaic.alignment.pattern_anchor`): sky-mask stars → rays → pattern lookup → candidate rotation → verification → `AnchorCandidate(source="wide-pattern")`.
5. **Integration.** `anchor_solve` tries `wide-pattern` after WCS sidecars and before ASTAP crops for panels whose long side spans at least 8° and whose focal length is known; ASTAP crops remain for narrower fields and as a fallback. `catalog_match` gets a `bundled_catalog_query` used when no ASTAP catalog is configured, or by choice.
6. **Capture time (optional).** Read `DateTimeOriginal` from EXIF where present, so proper motion is applied for the capture epoch and bright planets can be excluded (Section 6). Without a time, the catalog epoch is used and planets are left to the verification.
7. **Reporting.** The Align report and CLI JSON name the anchor source, matched star count, log-odds and fit; Plate Solve settings show the catalog version and where it was found.
8. **Delivery.** The Windows package carries the component in `catalog/` beside the executable, with its own license text (CC BY-NC 3.0 IGO) and credit ("ESA, Gaia DPAC"); `THIRD_PARTY_NOTICES.md` and the release notes say that the GPL covers the code and not the catalog. The component can also be replaced or updated on its own (Section 4, location).

Out of scope: refraction modelling, photometric color calibration from Gaia XP spectra, star names or constellation overlays. Section 9 lists them as later improvements.

## 3. Numerical rules

- **Rays.** Detected stars come from the existing detector (`astrometry.stars`, SEP) on the decoded cache, limited to the sky mask. Pixels become rays through the lens group's model with the EXIF focal length and k₁ = k₂ = 0. Pattern stars are taken only from within 60 % of the half-diagonal from the principal point, where an unknown distortion of a typical 14–35 mm lens moves stars by under about 1 % of the radius. Verification later uses the whole field.
- **Away from the horizon.** Refraction lifts stars near the horizon by up to 35′. Pattern stars are drawn first from the part of the sky mask farthest from ground pixels, and stars within about 5° (in pixels at the seed focal length) of the mask's ground boundary are not used for patterns.
- **Pattern key.** A pattern is four stars. Its six pairwise angles, sorted and divided by the largest, give five ratios, quantized into bins; the largest angle is stored too. Ratios do not depend on the focal length; the largest angle is checked against the seed focal length within ±10 %, which also covers a wrong EXIF focal length of a zoom lens.
- **Candidates.** The detected stars are ranked by flux; patterns are formed from the brightest first (at most about 2,000 patterns per panel). Each matching key gives a candidate correspondence of four rays and four catalog directions, and a rotation by the existing `fit_rotation` (Kabsch). Mirror patterns are rejected by the sign of the determinant.
- **Verification.** For a candidate rotation, catalog stars down to the panel's detection depth are projected through the seed camera into the sky mask and matched to detected stars within a radius that grows from 1.5 % of the half-diagonal at the center to 3 % at the corners. The candidate is scored by the log-odds of the match count against the count expected by chance for that star density and radius (as in astrometry.net and SetiAstro's blind solver). It is accepted at log-odds ≥ ln(10⁹). Then the matched stars refit the rotation and the focal length (k₁ too when at least 40 matches span the field), and the existing `fit_px` correctness check and the frame's majority check in `anchor_frame` apply unchanged.
- **Hinted mode.** Once a frame has an orientation, a panel's predicted pose skips the pattern search and goes straight to verification, like the hinted ASTAP solve.
- **Budget.** A blind search stops at the first accepted candidate or after 10 s per panel; panels run in the existing worker pool.

## 4. Catalog component

- **Content.** Gaia DR4 `gaia_source` with `phot_g_mean_mag` below the limiting magnitude, plus the bright supplement. The limit is chosen in the first R8 step from the detection depth of the regression set (expected G 9–10, about 130,000–380,000 stars; to be measured). For DR4 non-single stars without a five-parameter solution (SetiAstro reports 5.7 % at G < 16), the position is kept and the proper motion is zero.
- **Bright supplement.** Gaia misses or saturates the brightest stars (G below about 3; Sirius and Vega are absent from DR3 XP data). These matter most for a wide field. The supplement comes from the Hipparcos new reduction table in the ESA Gaia archive, queried by the same builder, for stars brighter than the merge limit, cross-matched by position; the ESA archive terms cover it like the Gaia rows.
- **Columns per star.** Unit vector at the catalog epoch (3 × float32), G magnitude (int16, millimag), BP−RP (int8, 0.05 mag steps, missing flagged), proper motion in RA and Dec (2 × int16, mas/yr, clipped), source flag (Gaia or supplement). About 20 bytes per star.
- **Spatial index.** A fixed declination-band partition with equal-area RA cells; stars sorted by cell and, within a cell, by brightness. A cone query reads only the cells it touches and stops at a star count, like `query_astap_cone`.
- **Files.** `stars.bin`, `patterns.bin`, `manifest.json` (catalog version independent of the application version, Gaia release, epochs, limits, counts, hashes, licenses and credit lines) and the data license text. Expected total under 50 MB.
- **Location.** The application looks for the component next to the executable (`catalog/`), then in `%LOCALAPPDATA%\AstroMosaic\catalog`, then in a path set in Plate Solve settings. A missing or corrupt component (hash mismatch) is reported and Align continues with sidecars and ASTAP.

## 5. Pattern index

- Built from the catalog for the field range of nightscape lenses: long side from 8° (about 250 mm on full frame; 85 mm gives 24°) to 120° (fisheye). The range is split into scale bins of a factor of about 1.6; for each bin, patterns are formed from the brightest stars of each sky region of that bin's size, so every field of the bin holds enough indexed patterns.
- Keys are hashed into an open-addressing table of pattern records (four star indices and the largest angle). The table is part of the component and is memory-mapped.
- The builder reports the pattern count per bin and the fraction of simulated fields (random pointings, the seed focal lengths of the regression set) that contain at least ten indexed patterns among their 30 brightest stars.

## 6. Planets and the Moon

A bright planet is detected as a star that is not in the catalog. With a capture time, the positions of the Moon, Venus, Mars, Jupiter and Saturn from Astropy's built-in ephemeris are projected after the first accepted candidate and the detections within 1° of them are dropped before the refit. Without a time, the verification and the robust refit absorb one missing star.

## 7. Data model and compatibility

- `AnchorSource` gains `"wide-pattern"`; the solution records the catalog version and the log-odds for each such anchor. Older projects keep opening; a solution saved with `wide-pattern` anchors needs a new manifest version, because older builds do not know the source.
- No change to `AnchorCandidate`, `anchor_frame`, the bundle adjustment or the derived WCS.

## 8. Acceptance

Real observational data only ([AGENTS.md §7](../../../AGENTS.md#7-simple-completion-checks)); synthetic tests check correctness rules.

1. **Anchors.** `pano16-denoise`: 5 of 5 panels anchored (today 0 of 5). `panaroma1`: at least 20 of 23 anchored or linked to an anchored panel, with at least one `wide-pattern` anchor in each connected component (today 10 of 23 solved). Public wide-angle set: at least 6 of 7 (today 0 of 7). Test1 (50 mm): both panels anchored as today.
2. **No wrong anchors.** Every accepted `wide-pattern` anchor agrees within 0.5° with the frame's majority and with an independent check (a WCS sidecar, an ASTAP crop solve where one exists, or the bundle-adjusted catalog residuals). Synthetic: 1,000 fields of shuffled or randomly placed stars give no accepted candidate.
3. **Time.** Blind `wide-pattern` search at most 10 s per panel and median under 3 s on the workstation; the `pano16-denoise` solve phase under 30 s (today up to 150 s with the cap).
4. **Lens calibration.** On Test1 and `panaroma1`, catalog matching from the bundled catalog gives bundle-adjustment catalog and overlap P95 within 10 % of the ASTAP D50 result.
5. **Catalog.** The builder reproduces the same hashes on a second run; the component is under 50 MB; the reader rejects a corrupt file.
6. **No ASTAP.** On a machine without ASTAP, the guided flow aligns and exports `pano16-denoise` with a sky WCS.
7. **Records.** Notices name the data licenses and credit lines; the user guide explains the component and its license.

## 9. Impact and later improvements

- ASTAP becomes optional for nightscapes; the missing-information dialog and Plate Solve settings no longer need it for wide lenses. Q-063 item 1 is replaced by a faster blind solve.
- Release notes and `THIRD_PARTY_NOTICES.md` gain the data credit lines; the catalog component is versioned and checksummed like the archives.
- Later: an atmospheric refraction model from capture time and GPS (plan Section 5.1); star and constellation labels in the viewer from the same catalog; photometric color calibration from Gaia DR4 XP spectra (a separate stage; it needs a much deeper and larger catalog).

## 10. As implemented (2026-12-13)

- **Files.** NumPy arrays instead of `.bin` files: `stars.npy`, `cells.npy` (cell offsets), `quads-0.npy` to `quads-5.npy` (one per A-B arc band, 3.2-53.7 degrees), `manifest.json` and `LICENSE-DATA.txt`; 12.5 MB for G < 10.
- **Download.** The archive stops anonymous jobs after 60 s, and a magnitude cut scans the whole table, so Gaia is fetched in HEALPix level-2 `source_id` ranges (split further when one times out) and each range's row count is checked against a `COUNT(*)`.
- **Tolerances.** The A-B arc must agree with the frame focal length within 5 %, not 10 %: the verification fits a rotation only. The four quad stars do not count as evidence in the log-odds. `wide-pattern` candidates have an 8 px fit limit instead of 4 px.
- **Workflow.** With the catalog installed, wide sky panels skip the per-panel ASTAP solve ("Anchored at Align"). Project manifest version 20 records `wide-pattern` anchors.
- **Results and open items.** [Progression entry](../../../progression.md#2026-12-13---r8-implemented-bundled-star-catalog-and-wide-pattern-anchors) · [Q-071](../../../questions_open_topics.md#q-071---r8-follow-up-items)

## 11. Prior art and borrowed code

- The pattern method follows tetra3 (ESA, Apache-2.0) and its successor cedar-solve; the log-odds verification follows astrometry.net and SetiAstro Suite Pro's `gaia_blind_solver.py` (GPL-3). Both licenses allow reuse in this GPL-3.0-only project; any copied code keeps its notice, and the plan is an original implementation over the existing camera model.
- SetiAstro's DR4 libraries are not used: their astrometric tiers go to G < 17, far deeper than needed, and the shipped data should come from ESA directly so its provenance and license have one source.
